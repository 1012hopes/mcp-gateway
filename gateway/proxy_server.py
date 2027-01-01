"""D7 packaged entry point for the local Streamable HTTP proxy process.

``mcp-gateway start`` spawns ``python -m gateway.proxy_server`` so the proxy
starts from the installed wheel as well as from a repository checkout. The
thin script ``scripts/d1_proxy_server.py`` (kept for earlier selftests and for
stopping pre-D7 processes) calls :func:`main` here.

Endpoint: ``http://127.0.0.1:8765/mcp`` (loopback only) with a persistent
Bearer token. Relative paths resolve against :data:`gateway.home.ROOT` — the
repository root in a checkout, the per-user data directory when installed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, List, Optional

from .home import ROOT
from .proxy import (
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
    parser = argparse.ArgumentParser(
        prog="mcp-gateway-proxy", description="Local MCP proxy (Streamable HTTP, 127.0.0.1 only)"
    )
    parser.add_argument(
        "--config",
        default=str(DEFAULT_PROXY_CONFIG),
        help="local proxy config JSON (default <home>/config/local.d1-proxy.json)",
    )
    parser.add_argument("--port", type=int, default=PROXY_PORT)
    parser.add_argument(
        "--token-file",
        default=str(DEFAULT_TOKEN_FILE),
        help="local persistent token file (reused across restarts)",
    )
    parser.add_argument("--trace-dir", default=None, help="override trace directory")
    return parser


def _absolute(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = ROOT / path
    return path


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    config_path = _absolute(args.config)
    try:
        config = load_proxy_config(config_path)
    except (OSError, ValueError, KeyError) as exc:
        print(f"proxy config error: {exc}", file=sys.stderr, flush=True)
        return EXIT_USAGE

    token_file = _absolute(args.token_file)
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token, token_created = load_or_create_token(token_file)
    trace_dir = _absolute(args.trace_dir) if args.trace_dir else None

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
                "token_persistence": "persistent (reused across restarts)",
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

    uvicorn_config = uvicorn.Config(app, host=PROXY_HOST, port=args.port, log_level="info")
    uvicorn.Server(uvicorn_config).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
