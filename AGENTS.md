**Repository integration note:** frozen engine root is `intelligence/`. Run `python intelligence/verify_engine.py intelligence` from the repository root. Do not edit any locked files.

## Release override — 4.1.0

This version supersedes the v4.0.0 handoff only after the team accepts it. Do not mix versions. If the backend already uses v4.0.0, upgrade by replacing the entire locked `neura_ai` package after verification, not by editing algorithms. Keep the old release for rollback. `recent_repairs` is additive; render it as a dated repair record, not an automatic case closure or proof against recurrence. Final peer source is under `evaluation/teammate_final/`, advisory/evaluation only. Original peer remains under `evaluation/teammate_original/` for reproducibility. `python verify_engine.py .` uses the v4.1 lock.

# Repository coding-agent instructions

Read `AI_ENGINE_CONTEXT.md` (or `handoff/AI_ENGINE_CONTEXT.md` if installed there) before editing. The v4 `ai_engine/neura_ai` and organizer `ai_engine/Data_Pack` are frozen. Do not edit them, override their decisions, or modify their tests to pass. Adapt only the surrounding backend, database, API, UI, deployment, and integration tests. Verify the SHA-256 manifest before and after changes. Escalate missing public engine functionality to the AI owner. Treat `TEAM_SYNC.md` from v4 as the authoritative intelligence contract, not the legacy nrw_engine UI documentation.
