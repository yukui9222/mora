"""FAQ retrieval evaluation for BM25, dense retrieval, and hybrid RRF."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tempfile
from typing import Any, Iterable

from .common import load_jsonl, mean, require_fields, round_metrics, safe_ratio


SUPPORTED_STRATEGIES = ("bm25", "dense", "hybrid")


@dataclass(frozen=True)
class RetrievedParent:
    parent_id: str
    payload: dict[str, Any]
    score: float


def _parent_from_child(point: Any, score: float) -> RetrievedParent | None:
    payload = dict(getattr(point, "payload", None) or {})
    parent_id = payload.get("parent_id")
    parent_content = payload.get("parent_content")
    if not parent_id or not parent_content:
        return None
    payload["content"] = parent_content
    return RetrievedParent(str(parent_id), payload, float(score))


def _collapse_children(
    ranked_children: Iterable[tuple[Any, float]], limit: int
) -> list[RetrievedParent]:
    parents: list[RetrievedParent] = []
    seen: set[str] = set()
    for point, score in ranked_children:
        parent = _parent_from_child(point, score)
        if parent is None or parent.parent_id in seen:
            continue
        seen.add(parent.parent_id)
        parents.append(parent)
        if len(parents) >= limit:
            break
    return parents


class QdrantFAQEvaluationBackend:
    """Use the production collection and embedding function for fair comparisons."""

    def __init__(self) -> None:
        # Imports are intentionally lazy: offline scorer tests need no Qdrant/API.
        from vectorizer.app.embeddings.embedding_generator import generate_embedding
        from vectorizer.app.vectordb.faq_retriever import FAQHybridRetriever
        from vectorizer.app.vectordb.vectordb import VectorDB

        self._generate_embedding = generate_embedding
        self._vector_db = VectorDB("faq", "faq_collection", create_collection=False)
        self._retriever = FAQHybridRetriever(
            client=self._vector_db.client,
            collection_name="faq_collection",
            embedding_function=generate_embedding,
        )

    def search(
        self,
        query: str,
        *,
        strategy: str,
        limit: int,
        candidate_limit: int,
        rrf_k: int,
    ) -> list[RetrievedParent]:
        if strategy not in SUPPORTED_STRATEGIES:
            raise ValueError(f"unsupported retrieval strategy: {strategy}")
        if strategy == "hybrid":
            results = self._retriever.search(
                query,
                limit=limit,
                dense_limit=candidate_limit,
                bm25_limit=candidate_limit,
                rrf_k=rrf_k,
            )
            return [
                RetrievedParent(
                    parent_id=str(result.id),
                    payload=dict(result.payload),
                    score=float(result.score),
                )
                for result in results
            ]

        child_points = self._retriever._load_child_points()
        points_by_id = {str(point.id): point for point in child_points}
        if strategy == "bm25":
            index = self._retriever._bm25_index
            ranked = index.rank(query, limit=candidate_limit) if index else []
            children = (
                (points_by_id[document_id], score)
                for document_id, score in ranked
                if document_id in points_by_id
            )
            return _collapse_children(children, limit)

        query_vector = self._generate_embedding(query)
        dense_points = self._vector_db.client.search(
            collection_name="faq_collection",
            query_vector=query_vector,
            query_filter=self._retriever._faq_filter(),
            limit=candidate_limit,
            with_payload=True,
        )
        return _collapse_children(
            ((point, float(point.score)) for point in dense_points),
            limit,
        )


class TemporaryFAQEvaluationBackend(QdrantFAQEvaluationBackend):
    """Build the current FAQ parent/child schema in an isolated local Qdrant."""

    def __init__(self, faq_directory: str | Path) -> None:
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, PointStruct, VectorParams
        from vectorizer.app.embeddings.embedding_generator import generate_embedding
        from vectorizer.app.vectordb.faq_index import build_faq_parent_child_documents
        from vectorizer.app.vectordb.faq_retriever import FAQHybridRetriever

        faq_path = Path(faq_directory).resolve()
        markdown_files = sorted(faq_path.glob("*.md"))
        sources = [
            (
                f"faq_documents/{source.name}",
                source.read_text(encoding="utf-8").strip(),
            )
            for source in markdown_files
            if source.read_text(encoding="utf-8").strip()
        ]
        records = build_faq_parent_child_documents(sources)
        if not records:
            raise ValueError(f"no FAQ child documents built from {faq_path}")

        vectors = generate_embedding([record["content"] for record in records])
        if not vectors or len(vectors) != len(records):
            raise ValueError("embedding backend returned an invalid FAQ vector batch")

        self._temporary_directory = tempfile.TemporaryDirectory(
            prefix="rag-faq-qdrant-"
        )
        client = QdrantClient(path=self._temporary_directory.name)
        client.create_collection(
            collection_name="faq_collection",
            vectors_config=VectorParams(size=len(vectors[0]), distance=Distance.COSINE),
        )
        points = []
        for record, vector in zip(records, vectors):
            payload = {key: value for key, value in record.items() if key != "id"}
            points.append(PointStruct(id=record["id"], vector=vector, payload=payload))
        client.upsert(collection_name="faq_collection", points=points, wait=True)

        self._generate_embedding = generate_embedding
        self._vector_db = type(
            "TemporaryVectorDB", (), {"client": client}
        )()
        self._retriever = FAQHybridRetriever(
            client=client,
            collection_name="faq_collection",
            embedding_function=generate_embedding,
        )

    def close(self) -> None:
        client = self._vector_db.client
        close = getattr(client, "close", None)
        if close:
            close()
        self._temporary_directory.cleanup()


def result_matches_selector(result: RetrievedParent, selector: dict[str, Any]) -> bool:
    payload = result.payload
    exact_fields = {
        "parent_id": result.parent_id,
        "source": payload.get("source"),
        "title": payload.get("title"),
    }
    for field, actual in exact_fields.items():
        if field in selector and str(actual) != str(selector[field]):
            return False

    searchable_text = "\n".join(
        str(payload.get(field, ""))
        for field in ("content", "parent_content", "matched_child_content")
    ).casefold()
    if any(
        str(term).casefold() not in searchable_text
        for term in selector.get("contains_all", [])
    ):
        return False
    contains_any = selector.get("contains_any", [])
    if contains_any and not any(
        str(term).casefold() in searchable_text for term in contains_any
    ):
        return False
    return bool(selector)


def score_ranking(
    results: list[RetrievedParent],
    gold_selectors: list[dict[str, Any]],
    k: int,
) -> dict[str, Any]:
    top_k = results[:k]
    matched = [
        any(result_matches_selector(result, selector) for result in top_k)
        for selector in gold_selectors
    ]
    first_relevant_rank = None
    for rank, result in enumerate(top_k, start=1):
        if any(result_matches_selector(result, selector) for selector in gold_selectors):
            first_relevant_rank = rank
            break
    return {
        "relevant_retrieved": sum(matched),
        "relevant_total": len(gold_selectors),
        "recall": safe_ratio(sum(matched), len(gold_selectors)),
        "hit": bool(first_relevant_rank),
        "reciprocal_rank": (
            1.0 / first_relevant_rank if first_relevant_rank else 0.0
        ),
        "first_relevant_rank": first_relevant_rank,
    }


def evaluate_rag(
    dataset_path: str,
    *,
    strategies: list[str],
    ks: list[int],
    candidate_limit: int = 12,
    rrf_k: int = 60,
    backend: Any | None = None,
) -> dict[str, Any]:
    cases = load_jsonl(dataset_path)
    for case in cases:
        require_fields(case, ("id", "query", "gold"), dataset="RAG dataset")
        if not isinstance(case["gold"], list) or not case["gold"]:
            raise ValueError(f"RAG case {case['id']}: gold must be a non-empty list")
    invalid = sorted(set(strategies) - set(SUPPORTED_STRATEGIES))
    if invalid:
        raise ValueError(f"unsupported retrieval strategies: {invalid}")
    if not ks or min(ks) <= 0:
        raise ValueError("K values must be positive")

    backend = backend or QdrantFAQEvaluationBackend()
    max_k = max(ks)
    strategy_reports: dict[str, Any] = {}

    try:
        for strategy in strategies:
            case_reports = []
            for case in cases:
                results = backend.search(
                    case["query"],
                    strategy=strategy,
                    limit=max_k,
                    candidate_limit=max(candidate_limit, max_k),
                    rrf_k=rrf_k,
                )
                scores = {
                    str(k): score_ranking(results, case["gold"], k)
                    for k in sorted(set(ks))
                }
                case_reports.append(
                    {
                        "id": case["id"],
                        "query": case["query"],
                        "tags": case.get("tags", []),
                        "scores": scores,
                        "retrieved": [
                            {
                                "rank": rank,
                                "parent_id": result.parent_id,
                                "title": result.payload.get("title"),
                                "source": result.payload.get("source"),
                                "score": result.score,
                            }
                            for rank, result in enumerate(results, start=1)
                        ],
                    }
                )

            metrics: dict[str, Any] = {}
            for k in sorted(set(ks)):
                key = str(k)
                relevant_retrieved = sum(
                    item["scores"][key]["relevant_retrieved"] for item in case_reports
                )
                relevant_total = sum(
                    item["scores"][key]["relevant_total"] for item in case_reports
                )
                metrics[f"recall@{k}"] = safe_ratio(relevant_retrieved, relevant_total)
                metrics[f"hit@{k}"] = mean(
                    float(item["scores"][key]["hit"]) for item in case_reports
                )
                metrics[f"mrr@{k}"] = mean(
                    item["scores"][key]["reciprocal_rank"] for item in case_reports
                )
            strategy_reports[strategy] = {
                "metrics": metrics,
                "cases": case_reports,
            }
    finally:
        if hasattr(backend, "close"):
            backend.close()

    return round_metrics(
        {
            "evaluation": "rag_retrieval",
            "dataset": str(dataset_path),
            "case_count": len(cases),
            "candidate_limit": candidate_limit,
            "rrf_k": rrf_k,
            "strategies": strategy_reports,
        }
    )
