"""TaskQueue Protocol + Redis Streams Consumer Group & InMemory implementations.

Decouples producers (FastAPI API pods) from async workers (RAG, Eval, Traces) while
preserving a clean abstraction boundary for future migration to Kafka or NATS JetStream.
"""

import json
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import ResponseError


@dataclass(slots=True)
class TaskEnvelope:
    """Standardized message envelope carrying tenant identity and retry metadata."""

    tenant_id: UUID
    user_id: UUID
    task_type: str
    payload: dict[str, Any]
    retry_count: int = 0
    enqueued_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_fields(self) -> dict[str, str]:
        return {
            "tenant_id": str(self.tenant_id),
            "user_id": str(self.user_id),
            "task_type": self.task_type,
            "payload": json.dumps(self.payload, ensure_ascii=False),
            "retry_count": str(self.retry_count),
            "enqueued_at": self.enqueued_at,
        }

    @classmethod
    def from_fields(cls, fields: dict[str, Any]) -> "TaskEnvelope":
        raw_payload = fields.get("payload") or "{}"
        payload = json.loads(raw_payload) if isinstance(raw_payload, str) else dict(raw_payload)
        return cls(
            tenant_id=UUID(str(fields["tenant_id"])),
            user_id=UUID(str(fields["user_id"])),
            task_type=str(fields["task_type"]),
            payload=payload,
            retry_count=int(fields.get("retry_count", 0)),
            enqueued_at=str(fields.get("enqueued_at", "")),
        )


@dataclass(slots=True)
class QueuedMessage:
    """Message pulled from a stream with its broker-assigned ID."""

    stream: str
    message_id: str
    envelope: TaskEnvelope


class TaskQueue(Protocol):
    """Framework-agnostic async task queue abstraction."""

    async def publish(self, stream: str, envelope: TaskEnvelope) -> str: ...

    async def ensure_group(self, stream: str, group: str) -> None: ...

    async def read_batch(
        self,
        stream: str,
        group: str,
        consumer: str,
        count: int = 10,
        block_ms: int = 2000,
    ) -> list[QueuedMessage]: ...

    async def ack(self, stream: str, group: str, message_ids: list[str]) -> None: ...

    async def claim_stale(
        self,
        stream: str,
        group: str,
        consumer: str,
        min_idle_ms: int = 60_000,
        count: int = 10,
    ) -> list[QueuedMessage]: ...

    async def move_to_dlq(
        self,
        stream: str,
        group: str,
        msg: QueuedMessage,
        error_message: str,
    ) -> str: ...


class RedisStreamsQueue:
    """Production Redis Streams implementation using Consumer Groups, XAUTOCLAIM, and DLQ."""

    def __init__(self, redis_client: Redis, max_stream_len: int = 100_000) -> None:
        self._redis = redis_client
        self._max_len = max_stream_len

    async def publish(self, stream: str, envelope: TaskEnvelope) -> str:
        msg_id = await self._redis.xadd(
            stream,
            envelope.to_fields(),
            maxlen=self._max_len,
            approximate=True,
        )
        return str(msg_id)

    async def ensure_group(self, stream: str, group: str) -> None:
        try:
            await self._redis.xgroup_create(stream, group, id="0", mkstream=True)
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    async def read_batch(
        self,
        stream: str,
        group: str,
        consumer: str,
        count: int = 10,
        block_ms: int = 2000,
    ) -> list[QueuedMessage]:
        raw = await self._redis.xreadgroup(
            groupname=group,
            consumername=consumer,
            streams={stream: ">"},
            count=count,
            block=block_ms,
        )
        messages: list[QueuedMessage] = []
        for stream_name, entries in raw or []:
            for msg_id, fields in entries:
                messages.append(
                    QueuedMessage(
                        stream=str(stream_name),
                        message_id=str(msg_id),
                        envelope=TaskEnvelope.from_fields(fields),
                    )
                )
        return messages

    async def ack(self, stream: str, group: str, message_ids: list[str]) -> None:
        if message_ids:
            await self._redis.xack(stream, group, *message_ids)

    async def claim_stale(
        self,
        stream: str,
        group: str,
        consumer: str,
        min_idle_ms: int = 60_000,
        count: int = 10,
    ) -> list[QueuedMessage]:
        _next_id, entries, *_ = await self._redis.xautoclaim(
            name=stream,
            groupname=group,
            consumername=consumer,
            min_idle_time=min_idle_ms,
            start_id="0-0",
            count=count,
        )
        claimed: list[QueuedMessage] = []
        for msg_id, fields in entries or []:
            env = TaskEnvelope.from_fields(fields)
            env.retry_count += 1
            claimed.append(QueuedMessage(stream=stream, message_id=str(msg_id), envelope=env))
        return claimed

    async def move_to_dlq(
        self,
        stream: str,
        group: str,
        msg: QueuedMessage,
        error_message: str,
    ) -> str:
        dlq_stream = f"{stream}:dlq"
        fields = {
            **msg.envelope.to_fields(),
            "original_id": msg.message_id,
            "error_message": error_message[:1000],
        }
        dlq_id = await self._redis.xadd(dlq_stream, fields, maxlen=self._max_len, approximate=True)
        await self.ack(stream, group, [msg.message_id])
        return str(dlq_id)


class InMemoryTaskQueue:
    """In-memory TaskQueue mirroring Redis Streams Consumer Group, PEL, and DLQ semantics."""

    def __init__(self) -> None:
        self._seq = 0
        self._streams: dict[str, deque[QueuedMessage]] = {}
        self._pending: dict[tuple[str, str], dict[str, tuple[QueuedMessage, float]]] = {}
        self.dlq: dict[str, list[tuple[QueuedMessage, str]]] = {}

    async def publish(self, stream: str, envelope: TaskEnvelope) -> str:
        self._seq += 1
        msg_id = f"{self._seq}-0"
        self._streams.setdefault(stream, deque()).append(
            QueuedMessage(stream=stream, message_id=msg_id, envelope=envelope)
        )
        return msg_id

    async def ensure_group(self, stream: str, group: str) -> None:
        self._streams.setdefault(stream, deque())
        self._pending.setdefault((stream, group), {})

    async def read_batch(
        self,
        stream: str,
        group: str,
        consumer: str,
        count: int = 10,
        block_ms: int = 0,
    ) -> list[QueuedMessage]:
        del consumer, block_ms
        q = self._streams.setdefault(stream, deque())
        pel = self._pending.setdefault((stream, group), {})
        batch: list[QueuedMessage] = []
        now = time.monotonic()
        while q and len(batch) < count:
            msg = q.popleft()
            pel[msg.message_id] = (msg, now)
            batch.append(msg)
        return batch

    async def ack(self, stream: str, group: str, message_ids: list[str]) -> None:
        pel = self._pending.setdefault((stream, group), {})
        for mid in message_ids:
            pel.pop(mid, None)

    async def claim_stale(
        self,
        stream: str,
        group: str,
        consumer: str,
        min_idle_ms: int = 60_000,
        count: int = 10,
    ) -> list[QueuedMessage]:
        del consumer
        pel = self._pending.setdefault((stream, group), {})
        cutoff = time.monotonic() - (min_idle_ms / 1000.0)
        claimed: list[QueuedMessage] = []
        now = time.monotonic()
        for mid, (msg, delivered_at) in list(pel.items()):
            if delivered_at <= cutoff and len(claimed) < count:
                msg.envelope.retry_count += 1
                pel[mid] = (msg, now)
                claimed.append(msg)
        return claimed

    async def move_to_dlq(
        self,
        stream: str,
        group: str,
        msg: QueuedMessage,
        error_message: str,
    ) -> str:
        dlq_stream = f"{stream}:dlq"
        self.dlq.setdefault(dlq_stream, []).append((msg, error_message))
        await self.ack(stream, group, [msg.message_id])
        return f"dlq-{msg.message_id}"
