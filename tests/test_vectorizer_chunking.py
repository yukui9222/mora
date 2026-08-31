import asyncio
import unittest

from vectorizer.app.vectordb.chunkenizer import split_text_for_embedding
from vectorizer.app.vectordb.vectordb import VectorDB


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
