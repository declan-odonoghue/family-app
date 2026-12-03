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
- `family_app/src/family_app/`:
  - `main.py`: app factory, auth/setup routes. `home_routes.py`: home page
    tiles (`/`). `task_routes.py`: monthly to-do view (`month`), task list and
    forms; tiles are tinted by owner (`owner_slots`), button icons are macros
    in `templates/_task_icons.html`. `web.py`: render/redirect/CSRF/flash helpers, theme cookie
    (`data-theme` on `<html>`; CSS only switches `color-scheme`, so new styles
    should use `color-mix`/`currentColor` rather than fixed light or dark colours).
  - `auth.py` (hashing, users, setup token), `db.py` (SQLite, migrations,
    `transaction()`), `settings.py` (options.json/env).
  - `schedule.py`: pure date logic for when tasks come due (no DB, no clock).
    `tasks.py`: tasks and occurrences (each time a task comes due) on top of it.
  - `shopping.py` + `shopping_routes.py`: the shared shopping list. Categories
    are fixed keys in `shopping.CATEGORIES` (order = display order).
  - `meals.py` + `meal_routes.py`: recipe catalog (`recipes`) and dinner plan
    (`meals?week=YYYY-MM-DD`, weeks start Monday). Planning a new name creates
    the recipe. `recipes` alone is the category grid; with filter params
    (`meals.Filter`: `diet`, `meal`, `cuisine`, `quick`, `favourite`, `stale`,
    `regular`) or `all=1` it is the recipe list.
  - `baby.py` + `baby_routes.py`: baby log. Babies (name, date of birth, age),
    entries per day on a 15-minute grid (`baby?id=1&day=YYYY-MM-DD`), daycare
    days, `babies` to manage them. `baby-timeline?id=1` is the 24 hours up to now
    (`baby.timeline`; `view=chart|timeline`, remembered in a cookie; the
    vertical layout is `baby.vertical`), `baby-milk?id=1&days=7` is milk per
    day. Diapers, temperature and vomiting are "occasional": their lanes and
    summary chips only show when something was logged. A sleep is one entry
    (`slept` minutes, NULL while asleep); "woke up" is an action that ends the open sleep, not an entry. The current time of day comes from `app.state.clock()`
    (tests replace it), like `app.state.today()`. Its icons are macros in
    `templates/_baby_icons.html`. There is no menu row: pages are reached from
    the home page tiles.
- `family_app/src/family_app/static/htmx.min.js`: HTMX 2.0.11 (0BSD), vendored
  from the npm package `htmx.org` after checking its sha512 against the registry.
  To update: download the new tarball, verify it the same way, copy
  `package/dist/htmx.min.js`, and note the version here.
- `family_app/src/family_app/static/manifest.webmanifest` + `icon*.png`,
  `apple-touch-icon.png`, `icon.svg`: home-screen app. The icons are drawn by
  `scripts/make_icons.py` (dev-only, needs Pillow:
  `python -m uv run --no-project --with pillow python scripts/make_icons.py`).
  The manifest refers to icons by plain file name, so rename the files if the
  design changes.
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
  reverse proxy sub-path. There is a test for this. Keep every route at the top
  level (`task-edit?id=3`, not `tasks/3/edit`) so relative links resolve the same
  everywhere.
- Route handlers are `async def`: they run one at a time on the event loop, so
  the single SQLite connection is never used from two threads. Wrap multi-step
  writes in `db.transaction(conn)`.
- "Today" comes from `app.state.today()` and the time of day from
  `app.state.clock()` (tests replace both). Don't call `date.today()` or
  `datetime.now()` in code that tests need to control.
- Link static files with `{{ asset('name') }}`, never a bare `static/...` URL:
  packaged files are dated 1980, so browsers cache them for years without a
  content fingerprint in the URL. There is a test for this.
- Tests run with a low scrypt cost (autouse fixture in `tests/conftest.py`);
  the app itself keeps the full cost.
- Pages must work without JavaScript; HTMX attributes (`hx-boost` on a section
  with `hx-select`) only make them update in place. Such sections need
  `hx-push-url="false"` (set `hx-push-url="true"` back on real navigation links
  inside them), or every tap adds a history entry and Android's Back button
  can't close the home-screen app. There is a test for this.
- Auth: exactly two users, created only through `/setup` with the token from the
  log. No default credentials, no passwords in options.
- Stay light: single uvicorn worker, stdlib where reasonable, no new native
  dependencies without a reason.
- Keep this file current when commands or layout change.
