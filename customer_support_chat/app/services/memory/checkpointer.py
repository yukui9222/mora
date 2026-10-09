"""Redis checkpoints for the project's LangGraph 0.2 checkpoint interface.

One Redis hash holds a thread/namespace's checkpoints and pending writes. Its
single TTL renews every component together, including interrupted tool tasks.
Only ordinary Redis commands are required (no RedisJSON/RediSearch modules).
"""

import asyncio
import hashlib
import json
from collections.abc import Iterator, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver, CheckpointTuple, WRITES_IDX_MAP,
    get_checkpoint_id, get_checkpoint_metadata,
)


class RedisCheckpointSaver(BaseCheckpointSaver):
    def __init__(self, client, *, ttl_seconds=86400, prefix="travel:checkpoint:", history_limit=64):
        super().__init__()
        if ttl_seconds <= 0:
            raise ValueError("Redis checkpoint TTL must be positive")
        if history_limit < 2:
            raise ValueError("Keep at least two checkpoints for pending task recovery")
        self.client = client
        self.ttl_seconds = ttl_seconds
        self.prefix = prefix
        self.history_limit = history_limit

    def _key(self, config):
        values = config["configurable"]
        identity = json.dumps([str(values["thread_id"]), values.get("checkpoint_ns", "")])
        return self.prefix + hashlib.sha256(identity.encode()).hexdigest()

    def _dump(self, value):
        kind, payload = self.serde.dumps_typed(value)
        return kind.encode() + b"\0" + payload

    def _load(self, value):
        kind, payload = value.split(b"\0", 1)
        return self.serde.loads_typed((kind.decode(), payload))

    def _read(self, key, *, refresh=True):
        # EXPIRE does not recreate an absent hash. Background maintenance can
        # explicitly disable renewal; normal graph reads renew active threads.
        with self.client.pipeline() as pipe:
            pipe.hgetall(key)
            if refresh:
                pipe.expire(key, self.ttl_seconds)
            return pipe.execute()[0]

    def _tuple(self, data, checkpoint_id):
        record = self._load(data[b"checkpoint:" + checkpoint_id.encode()])
        pending = []
        prefix = b"write:" + checkpoint_id.encode() + b":"
        for field, payload in sorted(data.items()):
            if field.startswith(prefix):
                task_id, channel, value = self._load(payload)
                pending.append((task_id, channel, value))
        return CheckpointTuple(
            config=record["config"], checkpoint=record["checkpoint"],
            metadata=record["metadata"], parent_config=record["parent_config"],
            pending_writes=pending,
        )

    def _prune(self, key):
        fields = self.client.hkeys(key)
        ids = sorted(field[len(b"checkpoint:"):] for field in fields if field.startswith(b"checkpoint:"))
        obsolete = ids[:-self.history_limit]
        if not obsolete:
            return
        checkpoint_fields = {b"checkpoint:" + identifier for identifier in obsolete}
        write_prefixes = tuple(b"write:" + identifier + b":" for identifier in obsolete)
        expired = [field for field in fields if field in checkpoint_fields or field.startswith(write_prefixes)]
        if expired:
            self.client.hdel(key, *expired)

    def get_tuple(self, config):
        data = self._read(self._key(config))
        checkpoint_id = get_checkpoint_id(config)
        if not checkpoint_id:
            ids = [field[len(b"checkpoint:"):].decode() for field in data
                   if field.startswith(b"checkpoint:")]
            checkpoint_id = max(ids) if ids else None
        if not checkpoint_id or b"checkpoint:" + checkpoint_id.encode() not in data:
            return None
        return self._tuple(data, checkpoint_id)

    def put(self, config, checkpoint, metadata, new_versions):
        values = config["configurable"]
        next_config = {"configurable": {
            "thread_id": str(values["thread_id"]),
            "checkpoint_ns": values.get("checkpoint_ns", ""),
            "checkpoint_id": checkpoint["id"],
        }}
        parent_id = get_checkpoint_id(config)
        parent = {"configurable": {**next_config["configurable"], "checkpoint_id": parent_id}} if parent_id else None
        record = {
            "config": next_config, "checkpoint": checkpoint,
            "metadata": get_checkpoint_metadata(config, metadata),
            "parent_config": parent,
        }
        key = self._key(config)
        with self.client.pipeline() as pipe:
            pipe.hset(key, "checkpoint:" + checkpoint["id"], self._dump(record))
            pipe.expire(key, self.ttl_seconds)
            pipe.execute()
        self._prune(key)
        return next_config

    def put_writes(self, config, writes: Sequence[tuple[str, Any]], task_id, task_path=""):
        checkpoint_id = get_checkpoint_id(config)
        if not checkpoint_id:
            raise ValueError("Pending writes require a checkpoint_id")
        key = self._key(config)
        with self.client.pipeline() as pipe:
            for index, (channel, value) in enumerate(writes):
                write_index = WRITES_IDX_MAP.get(channel, index)
                field = f"write:{checkpoint_id}:{task_id}:{write_index}"
                payload = self._dump((task_id, channel, value))
                # Regular writes are idempotent; error/interrupt writes may be
                # replaced when LangGraph retries a task.
                if write_index >= 0:
                    pipe.hsetnx(key, field, payload)
                else:
                    pipe.hset(key, field, payload)
            pipe.expire(key, self.ttl_seconds)
            pipe.execute()

    def list(self, config, *, filter=None, before=None, limit=None) -> Iterator[CheckpointTuple]:
        if config and "checkpoint_ns" in config.get("configurable", {}):
            keys = [self._key(config)]
        else:
            keys = self.client.scan_iter(match=self.prefix + "*")
        records = []
        for key in keys:
            data = self._read(key)
            for field in data:
                if not field.startswith(b"checkpoint:"):
                    continue
                item = self._tuple(data, field[len(b"checkpoint:"):].decode())
                values = item.config["configurable"]
                if config and values["thread_id"] != str(config["configurable"]["thread_id"]):
                    continue
                if config and get_checkpoint_id(config) and values["checkpoint_id"] != get_checkpoint_id(config):
                    continue
                if before and get_checkpoint_id(before) and values["checkpoint_id"] >= get_checkpoint_id(before):
                    continue
                if filter and any(item.metadata.get(k) != v for k, v in filter.items()):
                    continue
                records.append(item)
        records.sort(key=lambda item: item.config["configurable"]["checkpoint_id"], reverse=True)
        yield from records if limit is None else records[:max(0, limit)]

    async def aget_tuple(self, config):
        return await asyncio.to_thread(self.get_tuple, config)

    async def aput(self, config, checkpoint, metadata, new_versions):
        return await asyncio.to_thread(self.put, config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config, writes, task_id, task_path=""):
        await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)

    async def alist(self, config, *, filter=None, before=None, limit=None):
        records = await asyncio.to_thread(lambda: list(self.list(config, filter=filter, before=before, limit=limit)))
        for record in records:
            yield record


def create_checkpointer(settings):
    if settings.MEMORY_CHECKPOINT_BACKEND == "memory":
        from langgraph.checkpoint.memory import MemorySaver
        return MemorySaver()
    if settings.MEMORY_CHECKPOINT_BACKEND != "redis":
        raise ValueError("MEMORY_CHECKPOINT_BACKEND must be redis or memory")
    from redis import Redis
    client = Redis.from_url(
        settings.REDIS_URL, decode_responses=False,
        socket_connect_timeout=5, socket_timeout=5,
    )
    return RedisCheckpointSaver(
        client, ttl_seconds=settings.MEMORY_TTL_SECONDS,
        history_limit=settings.MEMORY_CHECKPOINT_HISTORY_LIMIT,
    )
