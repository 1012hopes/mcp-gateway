"""D6: lightweight client tagging from the ``X-MCP-Client`` HTTP header.

Clients self-identify with a short ASCII label (for example ``codex``). The
header is optional and never grants any authority: a missing or malformed
value falls back to ``unknown`` so existing connectors keep working unchanged.
"""
from __future__ import annotations

import re
from typing import Any

CLIENT_HEADER = "X-MCP-Client"
DEFAULT_CLIENT = "unknown"
CLIENT_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,31}$")


def normalize_client(raw: Any) -> str:
    """Return a safe, lowercase client tag; invalid or missing -> ``unknown``."""
    if raw is None:
        return DEFAULT_CLIENT
    try:
        value = str(raw).strip().lower()
    except Exception:  # noqa: BLE001 - defensive: identity must never break a call
        return DEFAULT_CLIENT
    if CLIENT_RE.match(value):
        return value
    return DEFAULT_CLIENT


def client_label(client: Any) -> str:
    """Human-readable label for local UI / docs (raw key stays in the API)."""
    key = normalize_client(client)
    if key == "codex":
        return "Codex"
    if key == "doubao":
        return "豆包"
    if key == DEFAULT_CLIENT:
        return "未打标（unknown）"
    return key
