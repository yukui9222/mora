"""Dense + BM25 retrieval and RRF fusion for static FAQ child documents."""

from __future__ import annotations

import math
import re
import time
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from qdrant_client.models import FieldCondition, Filter, MatchValue

from .faq_index import FAQ_CHILD_TYPE


_TOKEN_PATTERN = re.compile(r"[a-zA-Z0-9]+|[\u3400-\u4dbf\u4e00-\u9fff]+")


@dataclass(frozen=True)
class FAQSearchResult:
    """Parent-level result compatible with the payload/score lookup contract."""

    id: str
    payload: dict
    score: float


def tokenize_for_bm25(text: str) -> list[str]:
    """Tokenize English words and Chinese character n-grams without extra deps."""
    tokens: list[str] = []
    for match in _TOKEN_PATTERN.finditer(text.lower()):
        value = match.group(0)
        if value.isascii():
            tokens.append(value)
            continue

        characters = list(value)
        tokens.extend(characters)
        tokens.extend(
            "".join(characters[index:index + 2])
            for index in range(len(characters) - 1)
        )
    return tokens


def bm25_rank(
    query: str,
    documents: Iterable[tuple[str, str]],
    *,
    limit: int,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[tuple[str, float]]:
    """Return document IDs ranked by Okapi BM25 score."""
    return BM25Index(documents, k1=k1, b=b).rank(query, limit=limit)


class BM25Index:
    """Small in-memory BM25 index built from static FAQ child payloads."""

    def __init__(
        self,
        documents: Iterable[tuple[str, str]],
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.documents = [
            (document_id, tokenize_for_bm25(text))
            for document_id, text in documents
        ]
        self.document_count = len(self.documents)
        self.average_length = (
            sum(len(tokens) for _, tokens in self.documents) / self.document_count
            if self.document_count else 1.0
        ) or 1.0
        self.document_frequency = Counter(
            term
            for _, tokens in self.documents
            for term in set(tokens)
        )

    def rank(self, query: str, *, limit: int) -> list[tuple[str, float]]:
        if not self.documents or limit <= 0:
            return []

        query_terms = set(tokenize_for_bm25(query))
        if not query_terms:
            return []

        ranked: list[tuple[str, float]] = []
        for document_id, tokens in self.documents:
            frequencies = Counter(tokens)
            document_length = len(tokens)
            score = 0.0
            for term in query_terms:
                frequency = frequencies.get(term, 0)
                if frequency == 0:
                    continue
                frequency_in_documents = self.document_frequency[term]
                inverse_document_frequency = math.log(
                    1 + (self.document_count - frequency_in_documents + 0.5)
                    / (frequency_in_documents + 0.5)
                )
                denominator = frequency + self.k1 * (
                    1 - self.b
                    + self.b * document_length / self.average_length
                )
                score += (
                    inverse_document_frequency
                    * frequency
                    * (self.k1 + 1)
                    / denominator
                )
            if score > 0:
                ranked.append((document_id, score))

        ranked.sort(key=lambda item: (-item[1], item[0]))
        return ranked[:limit]


def reciprocal_rank_fusion(
    ranked_lists: Iterable[Iterable[str]],
    *,
    rrf_k: int = 60,
) -> tuple[list[tuple[str, float]], dict[str, list[int]]]:
    """Fuse rankings by document ID using Reciprocal Rank Fusion."""
    if rrf_k < 0:
        raise ValueError("rrf_k must be non-negative")

    scores: Counter[str] = Counter()
    ranks: dict[str, list[int]] = {}
    for ranked_list in ranked_lists:
        seen: set[str] = set()
        for rank, document_id in enumerate(ranked_list, start=1):
            if document_id in seen:
                continue
            seen.add(document_id)
            scores[document_id] += 1.0 / (rrf_k + rank)
            ranks.setdefault(document_id, []).append(rank)

    ordered = sorted(
        scores.items(),
        key=lambda item: (-item[1], min(ranks[item[0]]), item[0]),
    )
    return ordered, ranks


class FAQHybridRetriever:
    """Search FAQ children by two routes, fuse them, then return parents."""

    def __init__(
        self,
        client: Any,
        collection_name: str,
        embedding_function: Callable[[str], list[float]],
        cache_ttl_seconds: float = 300.0,
    ) -> None:
        self.client = client
        self.collection_name = collection_name
        self.embedding_function = embedding_function
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cached_child_points: list[Any] | None = None
        self._bm25_index: BM25Index | None = None
        self._cache_expires_at = 0.0

    @staticmethod
    def _faq_filter() -> Filter:
        return Filter(
            must=[
                FieldCondition(
                    key="type",
                    match=MatchValue(value=FAQ_CHILD_TYPE),
                )
            ]
        )

    def _load_child_points(self, page_size: int = 256) -> list[Any]:
        now = time.monotonic()
        if (
            self._cached_child_points is not None
            and now < self._cache_expires_at
        ):
            return self._cached_child_points

        points: list[Any] = []
        offset = None
        while True:
            page, next_offset = self.client.scroll(
                collection_name=self.collection_name,
                scroll_filter=self._faq_filter(),
                limit=page_size,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            points.extend(page)
            if next_offset is None:
                self._cached_child_points = points
                self._bm25_index = BM25Index(
                    (
                        (str(point.id), (point.payload or {}).get("content", ""))
                        for point in points
                    )
                )
                self._cache_expires_at = now + self.cache_ttl_seconds
                return points
            offset = next_offset

    def invalidate_cache(self) -> None:
        self._cached_child_points = None
        self._bm25_index = None
        self._cache_expires_at = 0.0

    def search(
        self,
        query: str,
        *,
        limit: int = 2,
        dense_limit: int = 12,
        bm25_limit: int = 12,
        rrf_k: int = 60,
    ) -> list[FAQSearchResult]:
        if limit <= 0:
            return []

        child_points = self._load_child_points()
        if not child_points:
            return []

        query_vector = self.embedding_function(query)
        dense_points = self.client.search(
            collection_name=self.collection_name,
            query_vector=query_vector,
            query_filter=self._faq_filter(),
            limit=dense_limit,
            with_payload=True,
        )

        points_by_id = {str(point.id): point for point in child_points}
        points_by_id.update({str(point.id): point for point in dense_points})
        dense_ids = [str(point.id) for point in dense_points]
        lexical_ranking = (
            self._bm25_index.rank(query, limit=bm25_limit)
            if self._bm25_index else []
        )
        bm25_ids = [document_id for document_id, _ in lexical_ranking]
        fused, ranks = reciprocal_rank_fusion(
            [dense_ids, bm25_ids],
            rrf_k=rrf_k,
        )

        parent_results: list[FAQSearchResult] = []
        seen_parents: set[str] = set()
        for child_id, fused_score in fused:
            point = points_by_id.get(child_id)
            if point is None:
                continue
            child_payload = dict(point.payload or {})
            parent_id = child_payload.get("parent_id")
            parent_content = child_payload.get("parent_content")
            if not parent_id or not parent_content or parent_id in seen_parents:
                continue

            seen_parents.add(parent_id)
            payload = dict(child_payload)
            payload.update(
                {
                    "content": parent_content,
                    "matched_child_content": child_payload.get("content", ""),
                    "retrieval": {
                        "dense_rank": (
                            dense_ids.index(child_id) + 1
                            if child_id in dense_ids else None
                        ),
                        "bm25_rank": (
                            bm25_ids.index(child_id) + 1
                            if child_id in bm25_ids else None
                        ),
                        "rrf_ranks": ranks.get(child_id, []),
                    },
                }
            )
            parent_results.append(
                FAQSearchResult(
                    id=parent_id,
                    payload=payload,
                    score=fused_score,
                )
            )
            if len(parent_results) >= limit:
                break

        return parent_results
