"""Runtime settings.

Inside Home Assistant the Supervisor writes the app's options to /data/options.json
on every start. Locally, point FAMILY_APP_DATA_DIR at a scratch folder (e.g. ./.data)
and optionally copy options.example.json there as options.json.

Options never hold secrets: user passwords are set through the first-run setup page
and stored only as scrypt hashes in the database.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PORT = 8470
LOG_LEVELS = ("debug", "info", "warning", "error")


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    log_level: str = "info"
    secure_cookies: bool = False
    port: int = DEFAULT_PORT
    root_path: str = ""
    forwarded_allow_ips: str = "127.0.0.1"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "family_app.db"

    @property
    def secret_key_path(self) -> Path:
        return self.data_dir / "secret_key"


def load_settings(data_dir: str | os.PathLike[str] | None = None) -> Settings:
    base = Path(data_dir or os.environ.get("FAMILY_APP_DATA_DIR", "/data"))
    options: dict[str, object] = {}
    options_file = base / "options.json"
    if options_file.is_file():
        options = json.loads(options_file.read_text(encoding="utf-8"))

    log_level = str(options.get("log_level", "info")).lower()
    if log_level not in LOG_LEVELS:
        log_level = "info"

    return Settings(
        data_dir=base,
        log_level=log_level,
        secure_cookies=bool(options.get("secure_cookies", False)),
        port=int(os.environ.get("FAMILY_APP_PORT", DEFAULT_PORT)),
        root_path=str(options.get("root_path", "") or ""),
        forwarded_allow_ips=os.environ.get("FAMILY_APP_FORWARDED_ALLOW_IPS", "127.0.0.1"),
    )
