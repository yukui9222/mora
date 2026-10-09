"""Command-line interface for the three project evaluation metrics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .common import DEFAULT_DATA_DIR, DEFAULT_REPORT_DIR, round_metrics, write_report


DEFAULT_DB = "customer_support_chat/data/travel2.sqlite"


def _rag_command(args: argparse.Namespace) -> dict[str, Any]:
    from .rag import TemporaryFAQEvaluationBackend, evaluate_rag

    backend = (
        TemporaryFAQEvaluationBackend(args.faq_directory)
        if args.index_source == "temporary"
        else None
    )

    return evaluate_rag(
        args.dataset,
        strategies=args.strategies,
        ks=args.k,
        candidate_limit=args.candidate_limit,
        rrf_k=args.rrf_k,
        backend=backend,
    )


def _dynamic_command(args: argparse.Namespace) -> dict[str, Any]:
    from .dynamic import evaluate_dynamic_state

    return evaluate_dynamic_state(args.dataset, source_db=args.db)


def _e2e_command(args: argparse.Namespace) -> dict[str, Any]:
    from .e2e import evaluate_e2e

    return evaluate_e2e(
        args.dataset,
        source_db=args.db,
        passenger_id=args.passenger_id,
        repeats=args.repeats,
        graph_spec=args.graph,
        case_delay_seconds=args.case_delay,
    )


def _all_command(args: argparse.Namespace) -> dict[str, Any]:
    from .dynamic import evaluate_dynamic_state
    from .e2e import evaluate_e2e
    from .rag import evaluate_rag

    rag_report = evaluate_rag(
        args.rag_dataset,
        strategies=[args.rag_strategy],
        ks=[args.k],
        candidate_limit=args.candidate_limit,
        rrf_k=args.rrf_k,
    )
    dynamic_report = evaluate_dynamic_state(args.dynamic_dataset, source_db=args.db)
    e2e_report = evaluate_e2e(
        args.e2e_dataset,
        source_db=args.db,
        passenger_id=args.passenger_id,
        repeats=args.repeats,
        graph_spec=args.graph,
        case_delay_seconds=args.case_delay,
    )
    rag_metrics = rag_report["strategies"][args.rag_strategy]["metrics"]
    return round_metrics(
        {
            "evaluation": "project_summary",
            "metrics": {
                "task_success_rate": e2e_report["metrics"]["task_success_rate"],
                f"rag_recall@{args.k}": rag_metrics[f"recall@{args.k}"],
                "dynamic_state_consistency": dynamic_report["metrics"][
                    "dynamic_state_consistency"
                ],
            },
            "rag": rag_report,
            "dynamic_state": dynamic_report,
            "end_to_end": e2e_report,
        }
    )


def _compare_command(args: argparse.Namespace) -> dict[str, Any]:
    baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    candidate = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
    baseline_metrics = baseline.get("metrics", {})
    candidate_metrics = candidate.get("metrics", {})
    common = sorted(set(baseline_metrics) & set(candidate_metrics))
    if not common:
        raise ValueError("reports have no common top-level metrics")
    metrics = {}
    for name in common:
        before = baseline_metrics[name]
        after = candidate_metrics[name]
        if not isinstance(before, (int, float)) or not isinstance(after, (int, float)):
            continue
        absolute = after - before
        metrics[name] = {
            "baseline": before,
            "candidate": after,
            "absolute_change": absolute,
            "relative_change": absolute / before if before else None,
        }
        if 0 <= before <= 1 and 0 <= after <= 1:
            metrics[name]["percentage_point_change"] = absolute * 100
    return round_metrics(
        {
            "evaluation": "report_comparison",
            "baseline": str(args.baseline),
            "candidate": str(args.candidate),
            "metrics": metrics,
        }
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evaluation",
        description="Evaluate task success, RAG Recall@K, and dynamic-state consistency.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    rag = subparsers.add_parser("rag", help="Evaluate FAQ retrieval")
    rag.add_argument(
        "--dataset", default=str(DEFAULT_DATA_DIR / "rag_recall.jsonl")
    )
    rag.add_argument(
        "--strategies", nargs="+", default=["bm25", "dense", "hybrid"]
    )
    rag.add_argument("--k", nargs="+", type=int, default=[1, 2, 5])
    rag.add_argument("--candidate-limit", type=int, default=12)
    rag.add_argument("--rrf-k", type=int, default=60)
    rag.add_argument(
        "--index-source",
        choices=("remote", "temporary"),
        default="remote",
        help="Use the configured collection or build an isolated local collection",
    )
    rag.add_argument("--faq-directory", default="faq_documents")
    rag.add_argument("--output", default=str(DEFAULT_REPORT_DIR / "rag.json"))
    rag.set_defaults(handler=_rag_command)

    dynamic = subparsers.add_parser(
        "dynamic", help="Evaluate Qdrant-to-SQLite state consistency"
    )
    dynamic.add_argument(
        "--dataset", default=str(DEFAULT_DATA_DIR / "dynamic_state.jsonl")
    )
    dynamic.add_argument("--db", default=DEFAULT_DB)
    dynamic.add_argument(
        "--output", default=str(DEFAULT_REPORT_DIR / "dynamic_state.json")
    )
    dynamic.set_defaults(handler=_dynamic_command)

    e2e = subparsers.add_parser("e2e", help="Evaluate end-to-end task success")
    e2e.add_argument(
        "--dataset", default=str(DEFAULT_DATA_DIR / "e2e_tasks.jsonl")
    )
    e2e.add_argument("--db", default=DEFAULT_DB)
    e2e.add_argument("--passenger-id", default="5102 899977")
    e2e.add_argument("--repeats", type=int, default=1)
    e2e.add_argument("--case-delay", type=float, default=0.0)
    e2e.add_argument(
        "--graph",
        default="customer_support_chat.app.graph:multi_agentic_graph",
        help="Compiled graph as module.path:attribute",
    )
    e2e.add_argument("--output", default=str(DEFAULT_REPORT_DIR / "e2e.json"))
    e2e.set_defaults(handler=_e2e_command)

    all_command = subparsers.add_parser("all", help="Run and aggregate all metrics")
    all_command.add_argument(
        "--rag-dataset", default=str(DEFAULT_DATA_DIR / "rag_recall.jsonl")
    )
    all_command.add_argument(
        "--dynamic-dataset", default=str(DEFAULT_DATA_DIR / "dynamic_state.jsonl")
    )
    all_command.add_argument(
        "--e2e-dataset", default=str(DEFAULT_DATA_DIR / "e2e_tasks.jsonl")
    )
    all_command.add_argument("--rag-strategy", default="hybrid")
    all_command.add_argument("--k", type=int, default=2)
    all_command.add_argument("--candidate-limit", type=int, default=12)
    all_command.add_argument("--rrf-k", type=int, default=60)
    all_command.add_argument("--db", default=DEFAULT_DB)
    all_command.add_argument("--passenger-id", default="5102 899977")
    all_command.add_argument("--repeats", type=int, default=1)
    all_command.add_argument("--case-delay", type=float, default=0.0)
    all_command.add_argument(
        "--graph",
        default="customer_support_chat.app.graph:multi_agentic_graph",
        help="Compiled graph as module.path:attribute",
    )
    all_command.add_argument(
        "--output", default=str(DEFAULT_REPORT_DIR / "summary.json")
    )
    all_command.set_defaults(handler=_all_command)

    compare = subparsers.add_parser(
        "compare", help="Compare top-level metrics from two summary reports"
    )
    compare.add_argument("baseline")
    compare.add_argument("candidate")
    compare.add_argument("--output")
    compare.set_defaults(handler=_compare_command)
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    report = args.handler(args)
    write_report(report, args.output)
