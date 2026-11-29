"""Unified async worker consuming Redis Streams (Traces micro-batch, RAG, Eval).

Run via:
    PYTHONPATH=backend python -m app.workers.runner
"""

import asyncio
import logging
import signal
import socket
from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import dispose_engine, get_session_factory
from app.core.queue import QueuedMessage, RedisStreamsQueue, TaskQueue
from app.core.redis import (
    STREAM_EVAL_RUNS,
    STREAM_KNOWLEDGE_INGEST,
    STREAM_TRACES,
    close_redis,
    get_redis,
)
from app.core.tenant import TenantContext, clear_tenant_context, set_tenant_context
from app.modules.observability.models import Trace, TraceSpan
from app.modules.observability.pii import redact_pii

logger = logging.getLogger("athena.worker")

DEFAULT_CONSUMER_GROUP = "athena-workers"

MessageHandler = Callable[[QueuedMessage, AsyncSession], Awaitable[None]]


async def persist_trace_batch(messages: list[QueuedMessage], db: AsyncSession) -> None:
    """Micro-batch persist trace + span payloads in a single PostgreSQL transaction."""
    for msg in messages:
        env = msg.envelope
        p = env.payload
        trace = Trace(
            id=UUID(str(p["trace_id"])),
            tenant_id=env.tenant_id,
            agent_id=UUID(str(p["agent_id"])),
            release_id=UUID(str(p["release_id"])) if p.get("release_id") else None,
            session_id=UUID(str(p["session_id"])) if p.get("session_id") else None,
            source=str(p.get("source", "api")),
            status=str(p.get("status", "ok")),
            ttft_ms=p.get("ttft_ms"),
            total_latency_ms=int(p.get("total_latency_ms", 0)),
            prompt_tokens=int(p.get("prompt_tokens", 0)),
            completion_tokens=int(p.get("completion_tokens", 0)),
            input_preview=redact_pii(str(p.get("input_preview", ""))[:500]),
            output_preview=redact_pii(str(p.get("output_preview", ""))[:500]),
            error_message=p.get("error_message"),
        )
        db.add(trace)
        for s in p.get("spans") or []:
            db.add(
                TraceSpan(
                    tenant_id=env.tenant_id,
                    trace_id=trace.id,
                    span_type=str(s.get("span_type", "llm")),
                    name=str(s.get("name", "span")),
                    status=str(s.get("status", "ok")),
                    latency_ms=int(s.get("latency_ms", 0)),
                    attributes=s.get("attributes") or {},
                    input_data=s.get("input_data") or {},
                    output_data=s.get("output_data") or {},
                )
            )
    await db.commit()


class StreamWorker:
    """Reliable async worker with Consumer Groups, micro-batching, XAUTOCLAIM, and DLQ."""

    def __init__(
        self,
        queue: TaskQueue,
        session_factory: async_sessionmaker[AsyncSession],
        consumer_name: str | None = None,
        group_name: str = DEFAULT_CONSUMER_GROUP,
        max_retries: int = 3,
    ) -> None:
        self._queue = queue
        self._session_factory = session_factory
        self._consumer = consumer_name or f"worker-{socket.gethostname()}"
        self._group = group_name
        self._max_retries = max_retries
        self._stop_event = asyncio.Event()
        self._handlers: dict[str, MessageHandler] = {}

    def register_handler(self, stream: str, handler: MessageHandler) -> None:
        self._handlers[stream] = handler

    def request_shutdown(self) -> None:
        self._stop_event.set()

    async def process_trace_batch_once(self, count: int = 100, block_ms: int = 1000) -> int:
        """Read and micro-batch persist one batch of Trace events."""
        await self._queue.ensure_group(STREAM_TRACES, self._group)
        messages = await self._queue.read_batch(
            STREAM_TRACES, self._group, self._consumer, count=count, block_ms=block_ms
        )
        if not messages:
            return 0
        try:
            async with self._session_factory() as db:
                await persist_trace_batch(messages, db)
            await self._queue.ack(STREAM_TRACES, self._group, [m.message_id for m in messages])
            return len(messages)
        except Exception as exc:
            logger.exception("Trace micro-batch failed: %s", exc)
            for msg in messages:
                if msg.envelope.retry_count >= self._max_retries:
                    await self._queue.move_to_dlq(STREAM_TRACES, self._group, msg, str(exc))
            return 0

    async def process_stream_once(self, stream: str, count: int = 10, block_ms: int = 1000) -> int:
        """Process one batch from a registered task stream with TenantContext & DLQ."""
        handler = self._handlers.get(stream)
        if handler is None:
            return 0
        await self._queue.ensure_group(stream, self._group)
        messages = await self._queue.read_batch(
            stream, self._group, self._consumer, count=count, block_ms=block_ms
        )
        return await self._handle_messages(stream, handler, messages)

    async def reclaim_stale_once(self, stream: str, min_idle_ms: int = 60_000) -> int:
        """Reclaim and reprocess stale PEL messages left behind by crashed workers."""
        handler = self._handlers.get(stream)
        if handler is None:
            return 0
        await self._queue.ensure_group(stream, self._group)
        claimed = await self._queue.claim_stale(
            stream, self._group, self._consumer, min_idle_ms=min_idle_ms
        )
        return await self._handle_messages(stream, handler, claimed)

    async def _handle_messages(
        self,
        stream: str,
        handler: MessageHandler,
        messages: list[QueuedMessage],
    ) -> int:
        processed = 0
        for msg in messages:
            ctx = TenantContext(
                tenant_id=msg.envelope.tenant_id,
                user_id=msg.envelope.user_id,
                auth_type="worker",
            )
            set_tenant_context(ctx)
            try:
                async with self._session_factory() as db:
                    await handler(msg, db)
                await self._queue.ack(stream, self._group, [msg.message_id])
                processed += 1
            except Exception as exc:
                logger.warning(
                    "Task %s on %s failed (retry=%d): %s",
                    msg.message_id,
                    stream,
                    msg.envelope.retry_count,
                    exc,
                )
                if msg.envelope.retry_count >= self._max_retries:
                    await self._queue.move_to_dlq(stream, self._group, msg, str(exc))
            finally:
                clear_tenant_context()
        return processed

    async def run_forever(self) -> None:
        """Run concurrent consumer loops until graceful shutdown is signaled."""
        for stream in (STREAM_TRACES, STREAM_KNOWLEDGE_INGEST, STREAM_EVAL_RUNS):
            await self._queue.ensure_group(stream, self._group)

        logger.info("StreamWorker '%s' started on group '%s'", self._consumer, self._group)
        while not self._stop_event.is_set():
            await self.process_trace_batch_once(count=100, block_ms=1000)
            for stream in list(self._handlers):
                await self.process_stream_once(stream, count=5, block_ms=200)
                await self.reclaim_stale_once(stream, min_idle_ms=60_000)
        logger.info("StreamWorker '%s' shut down cleanly.", self._consumer)


async def run_worker() -> None:
    """CLI entrypoint launching StreamWorker backed by Redis Streams and PostgreSQL."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    queue = RedisStreamsQueue(get_redis())
    worker = StreamWorker(queue=queue, session_factory=get_session_factory())

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, worker.request_shutdown)

    try:
        await worker.run_forever()
    finally:
        await close_redis()
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(run_worker())
