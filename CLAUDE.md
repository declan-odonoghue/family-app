# CLAUDE.md

Small private web app (to-dos, shopping lists, recipes) for exactly two users,
shipped as a Home Assistant app on a Home Assistant Green (aarch64, 4 GB, shared
with home automation: keep it light). Read README.md for the release flow.

## Commands

All Python commands run from `family_app/`. uv is the only tool needed; it
fetches Python 3.14 itself. On this Windows machine uv is installed for the user
and is called as `python -m uv`.

```sh
cd family_app
uv sync                      # install deps (incl. dev) into .venv
uv run pytest                # tests
uv run ruff check .          # lint
uv run ruff format .         # format (CI runs --check)

# Run locally on http://localhost:8470 with a throwaway data dir
FAMILY_APP_DATA_DIR=.data uv run python -m family_app       # bash
$env:FAMILY_APP_DATA_DIR=".data"; uv run python -m family_app  # PowerShell
# optional: copy options.example.json to .data/options.json
# the setup token is printed in the log on first start

# Container (needs Docker; not installed on the dev machine, CI builds it)
docker build -t family-app:dev family_app
docker run --rm -p 8470:8470 -v "$PWD/.data:/data" family-app:dev
```

From the repo root:

```sh
python scripts/check_version.py show          # current version
python scripts/check_version.py pr origin/main  # same check CI runs on PRs
```

## Layout

- `family_app/config.yaml`: HA app definition. `version` is the single source of
  truth. `image` is `ghcr.io/declan-odonoghue/family-app` (no tag, no `{arch}`).
- `family_app/src/family_app/`: `main.py` (routes), `auth.py` (hashing, users,
  setup token), `db.py` (SQLite + migrations), `settings.py` (options.json/env).
- `family_app/src/family_app/migrations/NNNN_name.sql`: applied in order, tracked
  with `PRAGMA user_version`. Never edit a shipped migration; add a new one.
- `.github/workflows/ci.yaml`: lint, test, gitleaks, version check, per-arch
  image build + smoke test (no push).
- `.github/workflows/release.yaml`: on main, publish image → verify anonymous
  pull → tag `v<version>` → fast-forward `release` branch.

## Rules

- No secrets or real personal data in the repo. Fake samples only
  (`alice_example`, `bob_example`); local config in `*.example.*` files.
- Any change under `family_app/src`, `Dockerfile`, `pyproject.toml`, `uv.lock`
  needs a `version` bump in `config.yaml` and a CHANGELOG entry.
- Never overwrite an image tag or git tag; never force-push `release`.
- Work on a branch, open a PR; show diffs before commits and pushes.
- If a push or API call is rejected for permissions, stop and report the exact
  error. Don't work around it.
- URLs and redirects are relative (no leading `/`) so the app works behind a
  reverse proxy sub-path. There is a test for this.
- Auth: exactly two users, created only through `/setup` with the token from the
  log. No default credentials, no passwords in options.
- Stay light: single uvicorn worker, stdlib where reasonable, no new native
  dependencies without a reason.
- Keep this file current when commands or layout change.
