"""Async load test for one API path. Writes docs/loadtest/results.json (shown on System Health) and results.md.

Usage (backend must be running):
  code/backend/.venv/bin/python scripts/loadtest.py --url http://localhost:8000 --path /queue --users 50 --seconds 30
"""
import argparse
import asyncio
import json
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

OUT = Path(__file__).resolve().parents[1] / "docs/loadtest"


stamps: list[float] = []  # request start times, same order as latencies (for the per-second timeline)


async def worker(client: httpx.AsyncClient, path: str, deadline: float, latencies: list, errors: list):
    while time.perf_counter() < deadline:
        start = time.perf_counter()
        try:
            r = await client.get(path)
            if r.status_code >= 400:
                errors.append(r.status_code)
        except httpx.HTTPError as exc:
            errors.append(type(exc).__name__)
        latencies.append((time.perf_counter() - start) * 1000)
        stamps.append(start)


def timeline(latencies: list, t0: float, seconds: int) -> list[dict]:
    """Per-second p50/p95/p99 and request count, for the System Health latency chart."""
    buckets: dict[int, list] = {}
    for ms, st in zip(latencies, stamps):
        buckets.setdefault(min(int(st - t0), seconds - 1), []).append(ms)
    return [{"s": s, "n": len(v), "p50": pct(sorted(v), .5), "p95": pct(sorted(v), .95), "p99": pct(sorted(v), .99)}
            for s, v in sorted(buckets.items())]


def pct(sorted_ms: list, p: float) -> float:
    return round(sorted_ms[min(len(sorted_ms) - 1, int(len(sorted_ms) * p))], 1)


async def main(url: str, path: str, users: int, seconds: int):
    latencies: list[float] = []
    errors: list = []
    limits = httpx.Limits(max_connections=users)
    async with httpx.AsyncClient(base_url=url, timeout=10, limits=limits) as client:
        t0 = time.perf_counter()
        deadline = t0 + seconds
        await asyncio.gather(*(worker(client, path, deadline, latencies, errors) for _ in range(users)))
    ms = sorted(latencies)
    result = {
        "path": f"GET {path}", "users": users, "duration_s": seconds, "requests": len(ms),
        "rps": round(len(ms) / seconds, 1), "p50_ms": pct(ms, 0.50), "p95_ms": pct(ms, 0.95), "p99_ms": pct(ms, 0.99),
        "mean_ms": round(statistics.mean(ms), 1), "max_ms": round(ms[-1], 1),
        "errors": len(errors), "error_rate": round(len(errors) / max(len(ms), 1), 4),
        "error_kinds": sorted({str(e) for e in errors}), "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tool": "scripts/loadtest.py (httpx asyncio)",
        "timeline": timeline(latencies, t0, seconds),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(result, indent=2))
    (OUT / "results.md").write_text(
        f"# Load test — {result['path']}\n\n"
        f"- Run: {result['ran_at']} · {users} concurrent users · {seconds} s · tool: {result['tool']}\n"
        f"- Requests: {result['requests']} ({result['rps']} req/s)\n"
        f"- Latency: p50 {result['p50_ms']} ms · p95 {result['p95_ms']} ms · p99 {result['p99_ms']} ms · max {result['max_ms']} ms\n"
        f"- Errors: {result['errors']} ({result['error_rate'] * 100:.2f}%) {result['error_kinds']}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--path", default="/queue")
    ap.add_argument("--users", type=int, default=50)
    ap.add_argument("--seconds", type=int, default=30)
    a = ap.parse_args()
    asyncio.run(main(a.url, a.path, a.users, a.seconds))
