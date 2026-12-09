"""Persistent Chroma summaries and directly-addressed user profiles."""

import hashlib
import json
import threading
from datetime import datetime, timezone


def memory_id(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


class ChromaMemoryStore:
    def __init__(self, settings, *, client=None, embeddings=None):
        self.settings = settings
        self._client = client
        self._embeddings = embeddings
        self._lock = threading.RLock()
        self._summaries = self._profiles = None

    def _collections(self):
        with self._lock:
            if self._summaries is None:
                if self._client is None:
                    import chromadb
                    from chromadb.config import Settings
                    self._client = chromadb.PersistentClient(
                        path=self.settings.CHROMA_MEMORY_PATH,
                        settings=Settings(anonymized_telemetry=False),
                    )
                summaries = self._client.get_or_create_collection(
                    "travel_session_summaries", embedding_function=None,
                    metadata={"hnsw:space": "cosine"},
                )
                profiles = self._client.get_or_create_collection(
                    "travel_user_profiles", embedding_function=None,
                )
                self._summaries, self._profiles = summaries, profiles
        return self._summaries, self._profiles

    def _embedder(self):
        with self._lock:
            if self._embeddings is None:
                from langchain_openai import OpenAIEmbeddings
                self._embeddings = OpenAIEmbeddings(
                    model=self.settings.MEMORY_EMBEDDING_MODEL,
                    api_key=self.settings.EMBEDDING_API_KEY or self.settings.OPENAI_API_KEY,
                    base_url=self.settings.EMBEDDING_BASE_URL or self.settings.OPENAI_BASE_URL or None,
                    check_embedding_ctx_length=False,
                    request_timeout=20, max_retries=1,
                )
        return self._embeddings

    def get_profile(self, user_id):
        _, profiles = self._collections()
        result = profiles.get(ids=[memory_id("profile", user_id)], include=["documents"])
        return json.loads(result["documents"][0]) if result["documents"] else {}

    def recall(self, user_id, thread_id, query, limit=3):
        summaries, _ = self._collections()
        profile = self.get_profile(user_id)
        # Avoid an embedding API call when no other conversations exist.
        where = {"$and": [{"user_id": {"$eq": user_id}}, {"thread_id": {"$ne": thread_id}}]}
        available = summaries.get(where=where, limit=1, include=[])
        if not available["ids"] or not query.strip():
            return [], profile
        result = summaries.query(
            query_embeddings=[self._embedder().embed_query(query)],
            where=where, n_results=limit, include=["documents"],
        )
        return result["documents"][0], profile

    def save_session(self, user_id, thread_id, summary):
        summaries, _ = self._collections()
        vector = self._embedder().embed_documents([summary])[0]
        summaries.upsert(
            ids=[memory_id("session", user_id, thread_id)], documents=[summary],
            embeddings=[vector], metadatas=[{
                "user_id": user_id, "thread_id": thread_id,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }],
        )

    def merge_profile(self, user_id, facts):
        if not facts:
            return
        with self._lock:
            _, profiles = self._collections()
            profile = self.get_profile(user_id)
            for fact in facts:
                profile[fact["key"]] = {
                    "value": fact["value"], "evidence": fact["evidence"],
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            # Profiles are fetched by ID, not vector similarity. A fixed 1-D
            # embedding avoids unnecessary remote embedding calls for profiles.
            profiles.upsert(
                ids=[memory_id("profile", user_id)],
                documents=[json.dumps(profile, ensure_ascii=False)],
                embeddings=[[1.0]], metadatas=[{"user_id": user_id}],
            )
