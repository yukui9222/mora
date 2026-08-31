import ast
from pathlib import Path
import unittest


class GraphTopologyTest(unittest.TestCase):
    def test_guardrail_is_the_only_path_from_fetch_user_info_to_primary_assistant(self):
        graph_path = Path(__file__).resolve().parents[1] / "customer_support_chat" / "app" / "graph.py"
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
            if isinstance(source, ast.Constant) and isinstance(target, ast.Constant):
                edges.add((source.value, target.value))

        self.assertIn(("fetch_user_info", "guardrail_check"), edges)
        self.assertIn(("guardrail_check", "primary_assistant"), edges)
        self.assertNotIn(("fetch_user_info", "primary_assistant"), edges)


if __name__ == "__main__":
    unittest.main()
