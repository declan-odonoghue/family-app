#!/usr/bin/env python3
"""Version rules for family_app/config.yaml (stdlib only, runs in CI and locally).

  python scripts/check_version.py show
      Print the current version.
  python scripts/check_version.py pr <base-ref>
      Fail if the version is not valid SemVer, went down, or did not go up
      although files that end up in the image changed since <base-ref>.

Whether the image tag already exists in GHCR is checked by the workflows,
which can talk to the registry.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

CONFIG = "family_app/config.yaml"
# Changes under these paths change the published image, so they need a new version.
IMAGE_PATHS = (
    "family_app/Dockerfile",
    "family_app/.dockerignore",
    "family_app/.python-version",
    "family_app/pyproject.toml",
    "family_app/uv.lock",
    "family_app/src/",
)
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
VERSION_LINE = re.compile(r'^version:\s*["\']?([^"\'\s#]+)["\']?\s*(#.*)?$', re.MULTILINE)


def parse_version(config_text: str) -> str:
    match = VERSION_LINE.search(config_text)
    if not match:
        raise SystemExit(f"error: no top-level `version:` in {CONFIG}")
    return match.group(1)


def as_tuple(version: str) -> tuple[int, int, int]:
    match = SEMVER.match(version)
    if not match:
        raise SystemExit(f"error: version {version!r} is not MAJOR.MINOR.PATCH")
    return tuple(int(x) for x in match.groups())  # type: ignore[return-value]


def git(*args: str) -> str:
    # Fixed `git` command; arguments come from CI, not from users.
    cmd = ["git", *args]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout  # noqa: S603, S607


def main(argv: list[str]) -> int:
    current = parse_version(Path(CONFIG).read_text(encoding="utf-8"))
    as_tuple(current)

    if argv[:1] == ["show"]:
        print(current)
        return 0

    if len(argv) == 2 and argv[0] == "pr":
        base_ref = argv[1]
        try:
            base = parse_version(git("show", f"{base_ref}:{CONFIG}"))
        except subprocess.CalledProcessError:
            print(f"No {CONFIG} on {base_ref} yet; first release is {current}.")
            return 0
        changed = git("diff", "--name-only", f"{base_ref}...HEAD").split()
        image_changes = [f for f in changed if f.startswith(IMAGE_PATHS)]

        if as_tuple(current) < as_tuple(base):
            print(f"error: version went down: {base} -> {current}")
            return 1
        if image_changes and as_tuple(current) == as_tuple(base):
            print(f"error: these files change the image, so bump `version` in {CONFIG}:")
            print("\n".join(f"  {f}" for f in image_changes))
            return 1
        print(f"ok: {base} -> {current}")
        return 0

    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
