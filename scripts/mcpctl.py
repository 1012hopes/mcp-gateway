#!/usr/bin/env python3
"""D3 unified CLI entry point for the daily Doubao MCP proxy.

Usage (repo root, PowerShell):
    .venv\\Scripts\\python.exe scripts\\mcpctl.py start
    .venv\\Scripts\\python.exe scripts\\mcpctl.py status
    .venv\\Scripts\\python.exe scripts\\mcpctl.py approve apr-xxxxxxxxxx
    .venv\\Scripts\\python.exe scripts\\mcpctl.py --help

All implementation lives in ``gateway/ctl.py`` so it is unit-testable; this
wrapper only makes the command available from a fresh checkout without an
editable install. ``python -m gateway.ctl`` is equivalent.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gateway.ctl import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
