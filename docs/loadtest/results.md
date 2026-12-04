# Load test — GET /queue

- Run: 2026-12-04T05:36:36+00:00 · 50 concurrent users · 30 s · tool: scripts/loadtest.py (httpx asyncio)
- Requests: 7432 (247.7 req/s)
- Latency: p50 139.2 ms · p95 569.6 ms · p99 1103.7 ms · max 2914.0 ms
- Errors: 0 (0.00%) []

Server-side mean processing time for `/queue` (Prometheus histogram): ~4 ms. Client latency under 50 closed-loop users is dominated by queueing on a single CPU-saturated worker.
