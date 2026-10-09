from pathlib import Path
from types import SimpleNamespace
import unittest

from vectorizer.app.vectordb.faq_index import (
    FAQ_CHILD_TYPE,
    build_faq_parent_child_documents,
)
from vectorizer.app.vectordb.faq_retriever import (
    FAQHybridRetriever,
    bm25_rank,
    reciprocal_rank_fusion,
)


class FakeQdrantClient:
    def __init__(self, children, dense_results):
        self.children = children
        self.dense_results = dense_results
        self.scroll_calls = 0

    def scroll(self, **kwargs):
        self.scroll_calls += 1
        return self.children, None

    def search(self, **kwargs):
        return self.dense_results


class FAQParentChildIndexTest(unittest.TestCase):
    def test_markdown_headings_form_deterministic_parent_child_records(self):
        content = """# 旅行政策

## 退改签

### 自愿退票
起飞前可以申请退票，手续费按票价规则计算。

### 航变退票
航班取消时可以申请非自愿退票。
"""
        first = build_faq_parent_child_documents(
            [(Path("faq_documents/policy.md"), content)],
            parent_chunk_size=80,
            parent_chunk_overlap=10,
            child_chunk_size=45,
            child_chunk_overlap=5,
        )
        second = build_faq_parent_child_documents(
            [(Path("faq_documents/policy.md"), content)],
            parent_chunk_size=80,
            parent_chunk_overlap=10,
            child_chunk_size=45,
            child_chunk_overlap=5,
        )

        self.assertEqual(first, second)
        self.assertTrue(first)
        self.assertTrue(all(item["type"] == FAQ_CHILD_TYPE for item in first))
        self.assertTrue(all(item["parent_id"] for item in first))
        self.assertTrue(all(item["parent_content"] for item in first))
        self.assertEqual(
            {item["title"] for item in first},
            {"自愿退票", "航变退票"},
        )
        voluntary = next(item for item in first if item["title"] == "自愿退票")
        self.assertIn("# 旅行政策", voluntary["content"])
        self.assertIn("## 退改签", voluntary["content"])
        self.assertIn("### 自愿退票", voluntary["content"])


class FAQHybridRetrievalTest(unittest.TestCase):
    def test_bm25_supports_chinese_terms(self):
        ranked = bm25_rank(
            "退票手续费",
            [
                ("hotel", "酒店入住与早餐政策"),
                ("refund", "退票需要根据票价规则收取手续费"),
            ],
            limit=2,
        )

        self.assertEqual(ranked[0][0], "refund")

    def test_rrf_rewards_results_found_by_both_routes(self):
        fused, _ = reciprocal_rank_fusion(
            [["dense-only", "both"], ["both", "bm25-only"]],
            rrf_k=60,
        )

        self.assertEqual(fused[0][0], "both")

    def test_hybrid_search_fuses_children_and_returns_parent_context(self):
        dense_only = SimpleNamespace(
            id="dense-only",
            payload={
                "type": FAQ_CHILD_TYPE,
                "parent_id": "hotel-parent",
                "parent_content": "酒店父级完整上下文",
                "content": "酒店早餐",
                "title": "酒店",
            },
            score=0.99,
        )
        hybrid_match = SimpleNamespace(
            id="hybrid-match",
            payload={
                "type": FAQ_CHILD_TYPE,
                "parent_id": "refund-parent",
                "parent_content": "退票政策父级完整上下文：手续费按票价规则计算。",
                "content": "退票手续费",
                "title": "退票政策",
                "source": "faq_documents/policy.md",
            },
            score=0.80,
        )
        refund_sibling = SimpleNamespace(
            id="refund-sibling",
            payload={
                "type": FAQ_CHILD_TYPE,
                "parent_id": "refund-parent",
                "parent_content": "退票政策父级完整上下文：手续费按票价规则计算。",
                "content": "票价规则",
                "title": "退票政策",
            },
            score=0.70,
        )
        client = FakeQdrantClient(
            [dense_only, hybrid_match, refund_sibling],
            [dense_only, hybrid_match],
        )
        retriever = FAQHybridRetriever(
            client=client,
            collection_name="faq_collection",
            embedding_function=lambda query: [0.1, 0.2],
        )

        results = retriever.search("退票手续费", limit=2)
        retriever.search("退票手续费", limit=2)

        self.assertEqual(results[0].id, "refund-parent")
        self.assertEqual(
            results[0].payload["content"],
            "退票政策父级完整上下文：手续费按票价规则计算。",
        )
        self.assertEqual(
            results[0].payload["matched_child_content"],
            "退票手续费",
        )
        self.assertEqual(results[0].payload["retrieval"]["dense_rank"], 2)
        self.assertEqual(results[0].payload["retrieval"]["bm25_rank"], 1)
        self.assertEqual(len({result.id for result in results}), len(results))
        self.assertEqual(client.scroll_calls, 1)


if __name__ == "__main__":
    unittest.main()
