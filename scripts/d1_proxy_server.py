"""D1.1 local observe-only proxy server (Streamable HTTP, 127.0.0.1 only).

Usage:
    .venv\\Scripts\\python.exe scripts\\d1_proxy_server.py
    .venv\\Scripts\\python.exe scripts\\d1_proxy_server.py --config config/local.d1-proxy.json

The endpoint is the same local MCP endpoint as the D1 probe:
``http://127.0.0.1:8765/mcp`` with a persistent Bearer token stored in the
gitignored ``.d1-probe-token`` file (D3: generated on first run and reused
across restarts; rotate explicitly with ``mcpctl rotate-token``). Only
read-only tools from the configured upstream are exposed; every tools/call is
written to a hash-chained trace.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gateway.proxy import (  # noqa: E402
    DEFAULT_PROXY_CONFIG,
    DEFAULT_TOKEN_FILE,
    PROXY_HOST,
    PROXY_PATH,
    PROXY_PORT,
    create_app,
    load_or_create_token,
    load_proxy_config,
)

EXIT_USAGE = 2


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="D1.1 local observe-only MCP proxy")
    parser.add_argument(
        "--config",
        default=str(DEFAULT_PROXY_CONFIG),
        help="local proxy config JSON (default config/local.d1-proxy.json)",
    )
    parser.add_argument("--port", type=int, default=PROXY_PORT)
    parser.add_argument(
        "--token-file",
        default=str(DEFAULT_TOKEN_FILE),
        help="local gitignored persistent token file (reused across restarts)",
    )
    parser.add_argument("--trace-dir", default=None, help="override trace directory")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = ROOT / config_path
    try:
        config = load_proxy_config(config_path)
    except (OSError, ValueError, KeyError) as exc:
        print(f"proxy config error: {exc}", file=sys.stderr, flush=True)
        return EXIT_USAGE

    token_file = Path(args.token_file)
    if not token_file.is_absolute():
        token_file = ROOT / token_file
    token, token_created = load_or_create_token(token_file)
    trace_dir = Path(args.trace_dir) if args.trace_dir else None
    if trace_dir is not None and not trace_dir.is_absolute():
        trace_dir = ROOT / trace_dir

    def _announce(payload: dict[str, Any]) -> None:
        startup = {
            "binding": {
                "host": PROXY_HOST,
                "port": args.port,
                "url": f"http://{PROXY_HOST}:{args.port}{PROXY_PATH}",
                "transport": "streamable-http",
                "mode": "stateless_http=True, json_response=True",
            },
            "auth": {
                "scheme": "Authorization: Bearer <token>",
                "token_file": str(token_file),
                "token_persistence": "persistent (D3: reused across restarts)",
                "token_state": "created" if token_created else "reused",
            },
            "dns_rebinding_protection": {
                "enabled": True,
                "allowed_hosts": [f"{PROXY_HOST}:{args.port}", f"localhost:{args.port}"],
                "allowed_origins": [
                    f"http://{PROXY_HOST}:{args.port}",
                    f"http://localhost:{args.port}",
                ],
            },
            **payload,
        }
        print(json.dumps(startup, ensure_ascii=False), flush=True)

    try:
        app, runtime = create_app(
            config,
            port=args.port,
            token=token,
            token_file=token_file,
            trace_dir=trace_dir,
            on_startup=_announce,
        )
    except (OSError, ValueError) as exc:
        print(f"proxy startup error: {exc}", file=sys.stderr, flush=True)
        return EXIT_USAGE

    import uvicorn

    uvicorn_config = uvicorn.Config(
        app, host=PROXY_HOST, port=args.port, log_level="info"
    )
    uvicorn.Server(uvicorn_config).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
