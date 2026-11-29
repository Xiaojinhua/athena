"""Unified async worker entrypoint for Redis Streams (RAG, Eval, Traces).

Run via:
    PYTHONPATH=backend python -m app.workers.runner
"""

import asyncio
import logging

from app.core.redis import (
    STREAM_EVAL_RUNS,
    STREAM_KNOWLEDGE_INGEST,
    STREAM_TRACES,
    close_redis,
)

logger = logging.getLogger("athena.worker")


async def run_worker() -> None:
    """Start async consumer loops for platform background streams."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logger.info(
        "Athena async worker initialized for streams: %s, %s, %s",
        STREAM_KNOWLEDGE_INGEST,
        STREAM_EVAL_RUNS,
        STREAM_TRACES,
    )
    try:
        # Phase 1/2/3 will attach Redis Streams Consumer Group handlers here.
        await asyncio.Event().wait()
    finally:
        await close_redis()


if __name__ == "__main__":
    asyncio.run(run_worker())
