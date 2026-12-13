"""
Minimal .env loader shared by the simulator and the bridge.

Kept dependency-free on purpose: the only third-party packages this project needs
are `pycryptodome` (LoRaWAN crypto) and `paho-mqtt` (both MQTT hops).

Secrets live in a `.env` file at the repository root, which is git-ignored. Never
put an AppKey, an API key or a private key in a file that git tracks.
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
ENV_FILE = REPO_ROOT / ".env"


def load_env(path: Path | str | None = None) -> dict[str, str]:
    """Read KEY=VALUE lines into os.environ (existing variables win) and return them."""
    env_path = Path(path) if path else ENV_FILE
    values: dict[str, str] = {}

    if not env_path.exists():
        return values

    for raw_line in env_path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        values[key] = value
        os.environ.setdefault(key, value)

    return values


def require(name: str, hint: str = "") -> str:
    """Fetch a required setting, failing with a message that says how to fix it."""
    value = os.environ.get(name, "").strip()
    if not value:
        suffix = f"\n  {hint}" if hint else ""
        raise SystemExit(
            f"Missing setting {name}.\n"
            f"  Add it to {ENV_FILE} (copy .env.example to .env first).{suffix}"
        )
    return value


def get(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip() or default
