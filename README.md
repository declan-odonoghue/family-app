# Family app

A small private web app for two people: to-do lists, shopping lists and recipes.
It runs as a Home Assistant app (formerly "add-on") on its own port, with its own
login. **Status:** recurring to-do tasks with a monthly view, a shared shopping
list, a weekly dinner planner with a recipe catalog (names only so far), and a
baby log (feeds, sleep, diapers, daycare days).

## Install on Home Assistant

1. Settings → Apps → App store → ⋮ → Repositories, and add:

   ```
   https://github.com/declan-odonoghue/family-app#release
   ```

   The `#release` suffix matters: CI only moves the `release` branch after the
   image for that version is published and pullable, so HA never offers an
   update it can't download.
2. Install **Family app**, start it, and open the **Log** tab. Copy the one-time
   setup token.
3. Open `http://<home-assistant-host>:8470/`, paste the token and create the two
   accounts. Setup then closes for good.

See [family_app/DOCS.md](family_app/DOCS.md) for options, backups and remote
access.

## How it is built

| Part | Choice |
|---|---|
| App | Python 3.14, FastAPI, Jinja2 templates, SQLite (stdlib `sqlite3`) |
| Auth | Two accounts, scrypt-hashed passwords, signed session cookie, CSRF tokens |
| Image | `ghcr.io/declan-odonoghue/family-app:<version>`, multi-arch (aarch64, amd64), on `ghcr.io/home-assistant/base-python` |
| CI | GitHub Actions with `home-assistant/builder` `build-image` + `publish-multi-arch-manifest` (pinned to `2026.09.0`) |

```
repository.yaml          HA app repository definition
family_app/              the app (folder name = slug)
  config.yaml            HA app config; `version` is the single source of truth
  Dockerfile
  src/family_app/        Python package
  tests/
scripts/                 version and image checks used by CI
.github/workflows/       ci.yaml (every PR/push), release.yaml (main)
```

## Release flow

1. Open a PR that bumps `version` in `family_app/config.yaml` (SemVer). CI fails
   if image files changed without a bump, if the version went down, or if the
   tag already exists in GHCR.
2. Merge to `main`. `release.yaml`:
   1. builds and pushes `aarch64-family-app` and `amd64-family-app`, then the
      multi-arch `family-app:<version>` (and `latest`). Existing tags are skipped,
      never overwritten;
   2. checks **anonymously** that `family-app:<version>` can be pulled for both
      architectures;
   3. only then creates tag `v<version>` and fast-forwards the `release` branch
      (never force-pushed).
3. HA sees the new version on `#release` and offers the update.

**Package visibility:** GHCR gives the `family-app` package the same visibility
as this public repo, so the image is public from the first release (it was for
0.1.0). If the anonymous-pull check ever fails, the package is not public: make
it public (GitHub → your profile → Packages → family-app → Package settings →
Change visibility), then re-run the Release workflow (Actions → Release → Run
workflow). The re-run does not rebuild; it verifies, tags and moves `release`.
A re-run for a version that is already tagged does nothing.

Rolling back means releasing a higher version with the old code. Tags are never
reused.

## Development

See [CLAUDE.md](CLAUDE.md) for run, test and build commands.

## Rules for this repo

- No secrets and no real personal data, ever. Samples are obviously fake
  (`alice_example`). Local config goes in `.example` files. CI runs gitleaks
  over the full history.
- Changes go through PRs to `main`.

## Licence

MIT
