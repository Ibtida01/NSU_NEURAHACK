# NRW Command — NeuraHack 2026 integrated release

Water Loss & Leak Prioritization Command Platform. The authoritative intelligence is the locked NeuraHack v4.1.0 under `intelligence/`. Saif's FastAPI/SQLite and Next.js application is retained; the original peer `engine/nrw_engine` and `model/` remain for historical/evaluation use, not production ranking. See `docs/FINAL_INTEGRATION.md`, `AGENTS.md` and `AI_ENGINE_CONTEXT.md`.

## Quick start (Mac)

From this repository root, with Python 3.12 and Node 22 installed:

```bash
python3 intelligence/verify_engine.py intelligence
./run-backend.sh
```

In a second terminal:

```bash
./run-frontend.sh
```

Open http://localhost:3000. API: http://localhost:8000/docs. If scripts are not executable, use `bash run-backend.sh` and `bash run-frontend.sh`. `USE_MOCK=0` is the real engine. For a clean v4.1 database use the default `code/backend/app-v41.db`; do not point it at the prior peer-engine DB. A local SQLite database is durable across restarts. Use one worker only. `docker compose up --build` is the alternative (not executed in the integration environment).

## Verify

```bash
cd code/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
cd ../frontend
npm ci
npm run build
```

The local environment passed 2 backend pytest tests (one mock legacy smoke test and one multi-step v4.1 integration test), including all A–E scenarios, BC, invalid inputs, human assignment, case closure, 10,000 report upload, revision conflicts, role failures, database outage, and restart restoration. TypeScript syntax was checked; full frontend dependency installation/build and browser validation remain required on the user's laptop.

## Demo

Use **Ops controls** at the bottom right. Reset baseline before each independent demonstration; reset destroys the demo database's existing cases, audit records, uploads and scenarios. A–E are official scenarios, BC is combined B+C, FLOOD_C is a real 10,000-report flood plus B+C, MASS_INVALID uses 5,000 malformed records. Use the custom scenario section to upload CSV/JSON files and advance the UTC replay clock. See `docs/custom_scenarios/` and `docs/FINAL_INTEGRATION.md`.

## Interpretation and safety

Priority (0–100) is investigation urgency, not leak probability. Confidence (0–1) is an uncalibrated evidence reliability index. All field assignments require explicit human review. No auto-dispatch, excavation or billing actions. Evidence is time-aware; the replay clock starts in December 2025 and must advance explicitly for future records. Do not introduce live timestamps into the demo by accident. Synthetic baseline and evaluation are not field accuracy.

## Deployment

Use a single backend process and persistent SQLite storage. For public deployments set a strong `OPERATOR_WRITE_TOKEN` secret in the backend environment, not the frontend bundle or Git. In Ops controls select Set operator token and enter it in your browser. This is a shared demo write gate, not identity authentication/RBAC. Only synthetic data may be used. Render's free filesystem may be ephemeral; use persistent storage or local Docker for a durable demonstration. Existing CI deploy hooks remain; verify them with your team before merging to main. Do not force push.

## Evidence

- `intelligence/evidence/`: locked-engine evaluation and adversarial inputs
- `docs/integration_http_adversarial.json`: real HTTP adversarial demo outcomes
- `docs/loadtest/results.json`: real local HTTP load test of integrated queue (not cloud performance)
- `docs/FINAL_INTEGRATION.md`: mapping, constraints, testing and Git instructions
- `docs/LEGACY_MAIN_README.md`: original application notes, historical only
