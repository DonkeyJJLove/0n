"""Read the operator's private deployment coordinates; source checkouts also run offline."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re

_FIELDS = {
    "project_url": ("LION_PROJECT_URL", r"https://chatgpt\.com/g/g-p-[A-Za-z0-9_-]+/project"),
    "linux_host": ("LION_SENTINELX_LINUX_HOST_ID", r"host_[A-Za-z0-9_-]+"),
    "windows_host": ("LION_SENTINELX_WINDOWS_HOST_ID", r"host_[A-Za-z0-9_-]+"),
    "owner_sid": ("LION_STUDIO_OWNER_SID", r"S-1-5-21-(?:[0-9]+-){3}[0-9]+"),
    "windows_hostname": ("LION_STUDIO_WINDOWS_HOSTNAME", r"[A-Za-z0-9][A-Za-z0-9.-]*"),
    "repositories_root": ("LION_STUDIO_REPOSITORIES_ROOT", None),
    "electron_path": ("LION_STUDIO_ELECTRON_PATH", None),
}


def binding(key: str, *, required: bool = False) -> str:
    """Prefer an explicit environment value to the source checkout's private JSON."""
    env, pattern = _FIELDS[key]
    value = os.environ.get(env)
    if value is None:
        override = os.environ.get("LION_STUDIO_BINDINGS_FILE")
        path = Path(override) if override else Path(__file__).resolve().parents[2] / "configs" / "deployment-bindings.local.json"
        try:
            config = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            if override:
                raise ValueError("LION_STUDIO_BINDINGS_FILE_MISSING") from None
            config = {}
        if not isinstance(config, dict):
            raise ValueError("LION_STUDIO_BINDINGS_FORMAT_INVALID")
        value = config.get(key, "")
    if not isinstance(value, str) or len(value) > 4096 or any(ord(c) < 32 for c in value):
        raise ValueError("LION_STUDIO_BINDING_INVALID: " + key)
    if value and (not re.fullmatch(pattern, value) if pattern else not Path(value).is_absolute()):
        raise ValueError("LION_STUDIO_BINDING_INVALID: " + key)
    if required and not value:
        raise ValueError("LION_STUDIO_BINDING_REQUIRED: " + key)
    return value


def electron_path() -> Path:
    explicit = binding("electron_path")
    if explicit:
        return Path(explicit)
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return local_app_data / "LION/desktop/release-pr432-9fb08233-r1/browser_broker/node_modules/electron/dist/electron.exe"
