import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from vectorizer.app.vectordb.chunkenizer import split_text_for_embedding
from vectorizer.app.vectordb.vectordb import VectorDB


class LazyQdrantConnectionTest(unittest.TestCase):
    def test_tool_initialization_does_not_contact_unavailable_qdrant(self):
        with patch("vectorizer.app.vectordb.vectordb.QdrantClient") as factory:
            factory.side_effect = ConnectionError("Qdrant unavailable")
            VectorDB(table_name="faq", collection_name="faq_collection")
            VectorDB(table_name="car_rentals", collection_name="car_rentals_collection")
            VectorDB(table_name="trip_recommendations", collection_name="excursions_collection")
            factory.assert_not_called()

    def test_failed_connection_can_recover_without_restarting_web_app(self):
        failed, recovered = MagicMock(), MagicMock()
        failed.get_collections.side_effect = ConnectionError("Qdrant unavailable")
        recovered.get_collections.return_value = SimpleNamespace(collections=[])
        with patch(
            "vectorizer.app.vectordb.vectordb.QdrantClient",
            side_effect=[failed, recovered],
        ) as factory:
            database = VectorDB(table_name="faq", collection_name="faq_collection")
            with self.assertRaises(ConnectionError):
                _ = database.client
            failed.close.assert_called_once()
            self.assertIs(database.client, recovered)
            self.assertIs(database.client, recovered)
            self.assertEqual(factory.call_count, 2)

    def test_index_building_still_connects_before_creating_collection(self):
        with patch("vectorizer.app.vectordb.vectordb.QdrantClient") as factory:
            factory.return_value.get_collections.return_value = SimpleNamespace(collections=[])
            with patch.object(VectorDB, "create_or_clear_collection") as create:
                VectorDB("faq", "faq_collection", create_collection=True)
            factory.return_value.get_collections.assert_called_once()
            create.assert_called_once()


class VectorizerChunkingTest(unittest.TestCase):
    def test_oversized_text_is_split_with_overlap_without_losing_the_tail(self):
        overlap = 100
        text = "甲" * 5044 + "TAIL_MARKER"

        chunks = split_text_for_embedding(
            text,
            chunk_size=1900,
            chunk_overlap=overlap,
        )

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 1900 for chunk in chunks))
        self.assertTrue(chunks[-1].endswith("TAIL_MARKER"))
        self.assertTrue(
            all(
                left[-overlap:] == right[:overlap]
                for left, right in zip(chunks, chunks[1:])
            )
        )

        reconstructed = chunks[0] + "".join(
            chunk[overlap:] for chunk in chunks[1:]
        )
        self.assertEqual(reconstructed, text)

    def test_process_chunk_rejects_oversized_input_instead_of_truncating(self):
        vectordb = VectorDB.__new__(VectorDB)

        with self.assertRaisesRegex(
            ValueError,
            "Split it into overlapping chunks",
        ):
            asyncio.run(
                vectordb.process_chunk(
                    "甲" * 2049,
                    metadata={"type": "faq"},
                    session=None,
                )
            )


if __name__ == "__main__":
    unittest.main()
