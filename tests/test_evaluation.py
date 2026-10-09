import json
import asyncio
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

from evaluation.common import load_jsonl
from evaluation.dynamic import _apply_updates, _read_expected_row
from evaluation.e2e import (
    _apply_case_setup,
    _database_checks,
    _invoke_with_retry,
    _response_checks,
)
from evaluation.rag import RetrievedParent, evaluate_rag, score_ranking


class FakeRetrievalBackend:
    def search(self, query, *, strategy, limit, candidate_limit, rrf_k):
        relevant = RetrievedParent(
            parent_id="parent-relevant",
            payload={
                "source": "faq_documents/policy.md",
                "title": "退改签",
                "content": "退票手续费按票价规则计算。",
            },
            score=0.8,
        )
        distractor = RetrievedParent(
            parent_id="parent-other",
            payload={"title": "酒店", "content": "酒店早餐政策。"},
            score=0.9,
        )
        return [distractor, relevant][:limit]


class RetrievalMetricTest(unittest.TestCase):
    def test_recall_and_rank_are_computed_at_parent_level(self):
        results = FakeRetrievalBackend().search(
            "退票手续费",
            strategy="hybrid",
            limit=2,
            candidate_limit=12,
            rrf_k=60,
        )
        score_at_one = score_ranking(
            results, [{"title": "退改签", "contains_all": ["手续费"]}], 1
        )
        score_at_two = score_ranking(
            results, [{"title": "退改签", "contains_all": ["手续费"]}], 2
        )

        self.assertEqual(score_at_one["recall"], 0.0)
        self.assertEqual(score_at_two["recall"], 1.0)
        self.assertEqual(score_at_two["first_relevant_rank"], 2)
        self.assertEqual(score_at_two["reciprocal_rank"], 0.5)

    def test_rag_evaluator_accepts_an_injected_backend(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dataset = Path(tmpdir) / "rag.jsonl"
            dataset.write_text(
                json.dumps(
                    {
                        "id": "case-1",
                        "query": "退票手续费",
                        "gold": [{"parent_id": "parent-relevant"}],
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )
            report = evaluate_rag(
                str(dataset),
                strategies=["hybrid"],
                ks=[1, 2],
                backend=FakeRetrievalBackend(),
            )

        self.assertEqual(report["strategies"]["hybrid"]["metrics"]["recall@1"], 0.0)
        self.assertEqual(report["strategies"]["hybrid"]["metrics"]["recall@2"], 1.0)


class DynamicStateMetricTest(unittest.TestCase):
    def make_database(self) -> Path:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        db_path = Path(self.tmpdir.name) / "travel.sqlite"
        with sqlite3.connect(db_path) as connection:
            connection.execute(
                "CREATE TABLE hotels (id INTEGER PRIMARY KEY, room_capacity INTEGER, booked INTEGER)"
            )
            connection.execute("INSERT INTO hotels VALUES (1, 10, 0)")
        return db_path

    def test_sql_mutation_and_expected_state_are_exact(self):
        db_path = self.make_database()
        _apply_updates(
            db_path,
            table="hotels",
            id_column="id",
            entity_id=1,
            updates={"room_capacity": 4, "booked": 1},
        )
        row = _read_expected_row(
            db_path,
            table="hotels",
            id_column="id",
            entity_id=1,
            fields=["room_capacity", "booked"],
        )
        self.assertEqual(row, {"room_capacity": 4, "booked": 1})

    def test_end_to_end_db_assertion_helper(self):
        db_path = self.make_database()
        checks = _database_checks(
            db_path,
            [
                {
                    "table": "hotels",
                    "where": {"id": 1},
                    "equals": {"room_capacity": 10, "booked": 0},
                }
            ],
        )
        self.assertTrue(all(checks.values()))

    def test_end_to_end_case_setup_makes_mutable_fixture_reproducible(self):
        db_path = self.make_database()
        _apply_case_setup(
            db_path,
            [
                {
                    "table": "hotels",
                    "where": {"id": 1},
                    "set": {"room_capacity": 3, "booked": 1},
                }
            ],
        )
        checks = _database_checks(
            db_path,
            [
                {
                    "table": "hotels",
                    "where": {"id": 1},
                    "equals": {"room_capacity": 3, "booked": 1},
                }
            ],
        )
        self.assertTrue(all(checks.values()))

    def test_case_setup_can_insert_user_owned_hotel_reservation(self):
        db_path = self.make_database()
        with sqlite3.connect(db_path) as connection:
            connection.execute("CREATE TABLE hotel_bookings (booking_id INTEGER PRIMARY KEY, hotel_id INTEGER, passenger_id TEXT, status TEXT)")
        _apply_case_setup(db_path, [{"table": "hotel_bookings", "insert": {
            "booking_id": 9000, "hotel_id": 1, "passenger_id": "test-user", "status": "confirmed",
        }}])
        checks = _database_checks(db_path, [{"table": "hotel_bookings", "where": {"booking_id": 9000},
            "equals": {"hotel_id": 1, "passenger_id": "test-user", "status": "confirmed"}}])
        self.assertTrue(all(checks.values()))


class EndToEndScorerTest(unittest.TestCase):
    def test_response_checks_support_all_any_and_regex(self):
        checks = _response_checks(
            "Ticket EV0001 is scheduled from PEK to SHA.",
            {
                "response_contains_all": ["EV0001"],
                "response_contains_any": [["PEK", "北京"], ["SHA", "上海"]],
                "response_regex": [r"scheduled\s+from"],
            },
        )
        self.assertTrue(all(checks.values()))

    def test_rate_limit_is_retried(self):
        class RateLimitError(Exception):
            pass

        class FakeGraph:
            calls = 0

            def invoke(self, graph_input, config):
                self.calls += 1
                if self.calls == 1:
                    raise RateLimitError("Error code: 429 - rate limit reached")
                return {"ok": True}

        graph = FakeGraph()
        graph.ainvoke = graph.invoke
        async def async_invoke(graph_input, config):
            return graph.invoke(graph_input, config)
        graph.ainvoke = async_invoke
        with patch("evaluation.e2e.asyncio.sleep") as sleep:
            result = asyncio.run(_invoke_with_retry(graph, None, {}))

        self.assertEqual(result, {"ok": True})
        self.assertEqual(graph.calls, 2)
        sleep.assert_called_once()


class DatasetSmokeTest(unittest.TestCase):
    def test_repository_evaluation_datasets_are_valid_jsonl(self):
        root = Path(__file__).resolve().parents[1]
        expected_minimums = {
            "rag_recall.jsonl": 30,
            "dynamic_state.jsonl": 12,
            "e2e_tasks.jsonl": 9,
        }
        for filename, minimum in expected_minimums.items():
            records = load_jsonl(root / "evaluation" / "datasets" / filename)
            self.assertGreaterEqual(len(records), minimum)
            self.assertEqual(len({record["id"] for record in records}), len(records))


if __name__ == "__main__":
    unittest.main()
