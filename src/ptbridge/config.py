"""Paths, port and token for the bridge."""
import os
import secrets
from pathlib import Path

RUNTIME_VERSION = "0.1.0"
DEFAULT_PORT = 54321


def port() -> int:
    return int(os.environ.get("PTB_PORT", str(DEFAULT_PORT)))


def data_dir() -> Path:
    # Not %APPDATA%: MSIX-packaged apps (Claude desktop) get AppData writes redirected
    # into their package folder, so other processes would see a different token.
    d = Path.home() / ".pt-claude-bridge"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_or_create_token(path: Path | None = None) -> str:
    path = path or data_dir() / "token"
    if path.exists():
        existing = path.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    token = secrets.token_urlsafe(24)
    path.write_text(token, encoding="utf-8")
    return token
