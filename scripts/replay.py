"""CLI scenario replay through the running API (same path the UI uses, so the live queue updates).

  code/backend/.venv/bin/python scripts/replay.py list
  code/backend/.venv/bin/python scripts/replay.py B            # ingest one batch: A B C D E INVALID
  code/backend/.venv/bin/python scripts/replay.py reset
  code/backend/.venv/bin/python scripts/replay.py ingest dma_metrics path/to/file.csv
"""
import json
import os
import sys

import httpx

API = os.getenv("API_URL", "http://localhost:8000")


def main(argv: list[str]) -> None:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd = argv[0]
    with httpx.Client(base_url=API, timeout=30) as c:
        if cmd == "list":
            r = c.get("/batches")
        elif cmd == "reset":
            r = c.post("/ops/reset")
        elif cmd == "ingest" and len(argv) == 3:
            with open(argv[2], "rb") as f:
                r = c.post(f"/ingest/{argv[1]}", files={"file": (os.path.basename(argv[2]), f)})
        else:
            r = c.post(f"/batches/{cmd.upper()}/ingest")
    if r.status_code >= 400:
        sys.exit(f"error {r.status_code}: {r.text}")
    data = r.json()
    if cmd == "reset":
        data = {"ranker_mode": data["ranker_mode"], "items": len(data["items"])}
    print(json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
