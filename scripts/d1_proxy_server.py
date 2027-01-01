"""Compatibility wrapper for the D1.1 local proxy server.

D7 moved the implementation into the package (``gateway.proxy_server``) so the
installed wheel can start the proxy with ``python -m gateway.proxy_server``.
This script stays so older commands and selftests keep working, and so
``mcp-gateway stop`` still recognises processes started the pre-D7 way.

Usage:
    .venv\\Scripts\\python.exe scripts\\d1_proxy_server.py
    .venv\\Scripts\\python.exe scripts\\d1_proxy_server.py --config config/local.d1-proxy.json
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gateway.proxy_server import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
