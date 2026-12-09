import ast
from pathlib import Path
import unittest


class GraphTopologyTest(unittest.TestCase):
    def graph_edges(self, relative_path):
        graph_path = Path(__file__).resolve().parents[1] / relative_path
        graph_ast = ast.parse(graph_path.read_text())

        edges = set()
        for node in ast.walk(graph_ast):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr != "add_edge":
                continue
            if len(node.args) < 2:
                continue
            source, target = node.args[:2]
            if isinstance(target, ast.Constant):
                if isinstance(source, ast.Constant):
                    edges.add((source.value, target.value))
                elif isinstance(source, ast.Name) and source.id == "START":
                    edges.add(("__start__", target.value))
        return edges

    def test_entry_runs_guardrail_without_preloading_flight_information(self):
        edges = self.graph_edges("customer_support_chat/app/graph.py")
        self.assertEqual(
            {edge for edge in edges if edge[0] == "__start__"},
            {("__start__", "guardrail_check")},
        )
        self.assertIn(("guardrail_check", "memory_recall"), edges)
        self.assertIn(("memory_recall", "primary_assistant"), edges)
        self.assertFalse(any("fetch_user_info" in edge for edge in edges))

    def test_single_agent_baseline_also_queries_personal_flights_on_demand(self):
        edges = self.graph_edges("evaluation/baselines/single_agent.py")
        self.assertEqual(
            {edge for edge in edges if edge[0] == "__start__"},
            {("__start__", "assistant")},
        )
        self.assertFalse(any("fetch_user_info" in edge for edge in edges))

    def test_all_domain_entries_require_skill_preparation_before_business_execution(self):
        edges = self.graph_edges("customer_support_chat/app/graph.py")
        entries = {"enter_update_flight", "enter_book_hotel", "enter_book_car_rental", "enter_book_excursion",
                   "enter_woocommerce", "enter_form_submission", "enter_blog_search"}
        self.assertEqual({edge for edge in edges if edge[0] in entries},
                         {(entry, "prepare_skill") for entry in entries})


if __name__ == "__main__":
    unittest.main()
