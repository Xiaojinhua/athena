"""High-concurrency async SSE load test generator for Athena Runtime.

Usage:
    python scripts/load_test.py \
        --base-url http://localhost:8000 \
        --api-key ath_xxx \
        --agent-id <uuid> \
        --concurrency 50 \
        --requests 200
"""

import argparse
import asyncio
import time
from dataclasses import dataclass

import httpx


@dataclass(slots=True)
class SampleResult:
    status_code: int
    ttft_ms: float | None
    total_ms: float
    error: str | None = None


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


async def _run_one(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    message: str,
    sem: asyncio.Semaphore,
) -> SampleResult:
    async with sem:
        started = time.perf_counter()
        ttft_ms: float | None = None
        try:
            async with client.stream(
                "POST",
                url,
                headers=headers,
                json={"message": message, "stream": True},
            ) as resp:
                if resp.status_code != 200:
                    await resp.aread()
                    return SampleResult(
                        status_code=resp.status_code,
                        ttft_ms=None,
                        total_ms=(time.perf_counter() - started) * 1000,
                    )
                async for line in resp.aiter_lines():
                    if line.startswith("event: token") and ttft_ms is None:
                        ttft_ms = (time.perf_counter() - started) * 1000
                return SampleResult(
                    status_code=200,
                    ttft_ms=ttft_ms,
                    total_ms=(time.perf_counter() - started) * 1000,
                )
        except Exception as exc:
            return SampleResult(
                status_code=0,
                ttft_ms=None,
                total_ms=(time.perf_counter() - started) * 1000,
                error=str(exc),
            )


async def main() -> None:
    parser = argparse.ArgumentParser(description="Athena SSE concurrency load tester")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--agent-id", required=True)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--message", default="Hello, summarize Athena in one sentence.")
    args = parser.parse_args()

    url = f"{args.base_url.rstrip('/')}/api/v1/runtime/agents/{args.agent_id}/chat"
    headers = {"Authorization": f"Bearer {args.api_key}"}
    sem = asyncio.Semaphore(args.concurrency)

    wall_start = time.perf_counter()
    limits = httpx.Limits(
        max_connections=args.concurrency + 10, max_keepalive_connections=args.concurrency
    )
    async with httpx.AsyncClient(timeout=120.0, limits=limits) as client:
        results = await asyncio.gather(
            *(_run_one(client, url, headers, args.message, sem) for _ in range(args.requests))
        )
    wall_s = time.perf_counter() - wall_start

    ok = [r for r in results if r.status_code == 200]
    throttled = [r for r in results if r.status_code == 429]
    failed = [r for r in results if r.status_code not in (200, 429)]
    ttfts = [r.ttft_ms for r in ok if r.ttft_ms is not None]
    totals = [r.total_ms for r in ok]

    print(f"Completed {len(results)} requests in {wall_s:.2f}s (QPS={len(results) / wall_s:.2f})")
    print(f"  200 OK: {len(ok)} | 429 Rate-Limited: {len(throttled)} | Errors: {len(failed)}")
    if ttfts:
        print(
            f"  TTFT (ms)    P50={_percentile(ttfts, 50):.1f}  "
            f"P95={_percentile(ttfts, 95):.1f}  P99={_percentile(ttfts, 99):.1f}"
        )
    if totals:
        print(
            f"  Total (ms)   P50={_percentile(totals, 50):.1f}  "
            f"P95={_percentile(totals, 95):.1f}  P99={_percentile(totals, 99):.1f}"
        )


if __name__ == "__main__":
    asyncio.run(main())
