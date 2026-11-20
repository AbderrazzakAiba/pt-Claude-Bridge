"""Paths, port and token for the bridge."""
import os
import secrets
from pathlib import Path

RUNTIME_VERSION = "0.3.5"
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
    if path.exists():  # empty leftover file
        path.unlink()
    # 0o600 + O_EXCL: readable by this user only, never follow a pre-planted file
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(token)
    return token
