"""Local CLI configuration persistence (~/.quantloom/config.json)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_API_URL = "http://127.0.0.1:8000"


@dataclass
class CliConfig:
    url: str = DEFAULT_API_URL
    token: str = ""
    user_email: str = ""
    default_project_id: str = ""


def get_config_path() -> Path:
    override = os.environ.get("QUANTLOOM_CLI_CONFIG", "").strip()
    if override:
        return Path(override)
    return Path.home() / ".quantloom" / "config.json"


def load_cli_config() -> CliConfig:
    path = get_config_path()
    if not path.exists():
        return CliConfig()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return CliConfig()
    if not isinstance(raw, dict):
        return CliConfig()
    return CliConfig(
        url=str(raw.get("url") or DEFAULT_API_URL).rstrip("/"),
        token=str(raw.get("token") or ""),
        user_email=str(raw.get("user_email") or ""),
        default_project_id=str(raw.get("default_project_id") or ""),
    )


def save_cli_config(cfg: CliConfig) -> Path:
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")
    return path
