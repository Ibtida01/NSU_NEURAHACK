# Upload integrated v4.1 from your Mac

This patch targets the exact supplied main snapshot (`11d3e07b37ae3e304d654dc26c9060d0f309ace2`). It does not replace Git history. Download `NeuraHack_v41_Git_Patch.zip`, extract it in Downloads, then use your existing Git clone (not a GitHub ZIP).

```bash
cd /path/to/NSU_NEURAHACK
git status --short
git fetch origin
git switch main
git pull --ff-only origin main
git switch -c integration/v41-final
unzip -o ~/Downloads/NeuraHack_v41_Git_Patch.zip -d ~/Downloads/neura-v41-patch
git apply --check --whitespace=nowarn ~/Downloads/neura-v41-patch/neura-v41-integration.patch
git apply --whitespace=nowarn ~/Downloads/neura-v41-patch/neura-v41-integration.patch
python3 intelligence/verify_engine.py intelligence
```

Stop if your worktree is dirty, if `git pull` fails, or if the patch check fails (the team may have changed main). Commit or stash your own work first. Do not force push, hard reset, or copy the ZIP over a dirty clone.

```bash
cd code/backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
cd ../frontend
npm ci
npm run build
cd ../..
```

If your Python 3.12 executable is called `python3` instead, use it after checking `python3 --version`. If an old venv exists, use a fresh Python 3.12 venv. Start two terminals `bash run-backend.sh` and `bash run-frontend.sh`; visit http://localhost:3000 and http://localhost:8000/health. Verify version 4.1.0, reset, run BC and FLOOD_C, check case controls and health page. Reset is destructive to demo state.

```bash
git status --short
git add -A
git diff --cached --stat
git diff --cached --name-only
# ensure no .env, database, secrets, venv, node_modules or .next are staged
git commit -m "Integrate locked v4.1 intelligence with backend and operator UI"
git push -u origin integration/v41-final
```

Open a pull request into main, let the CI pass, and merge after teammate review. Existing CI may trigger a Render deployment when main changes. If the team explicitly requires direct main and has approved the PR changes, merge through GitHub; do not force push. The full integrated ZIP is a standalone backup, not a substitute for preserving your Git clone.
