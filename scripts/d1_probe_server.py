"""D1 Doubao connectivity probe: minimal local Streamable HTTP MCP server.

This script is intentionally isolated from the gateway core. It binds only to
127.0.0.1, exposes two harmless tools, requires a per-startup random Bearer
token, and enables the MCP SDK's DNS-rebinding protection (Host + Origin).

Usage:
    .venv\\Scripts\\python.exe scripts\\d1_probe_server.py

The token is written locally to `.d1-probe-token` (gitignored) and is never
printed to stdout/stderr.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starlette.responses import JSONResponse  # noqa: E402

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402

PROBE_HOST = "127.0.0.1"
PROBE_PORT = 8765
PROBE_PATH = "/mcp"
DEFAULT_TOKEN_FILE = ROOT / ".d1-probe-token"


def generate_token(token_file: Path) -> str:
    """Generate a new random token on every startup and persist it locally."""
    token = secrets.token_urlsafe(32)
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(token + "\n", encoding="utf-8")
    try:
        os.chmod(token_file, 0o600)
    except OSError:
        # Windows ACLs may ignore POSIX mode bits; the file is still gitignored.
        pass
    return token


class BearerAuthMiddleware:
    """Require `Authorization: Bearer <token>` on every HTTP request."""

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self._expected = f"Bearer {token}".encode("utf-8")

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        # Pass lifespan/websocket scopes through unchanged; this probe is HTTP-only.
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        auth = None
        for key, value in scope.get("headers", []):
            if key.lower() == b"authorization":
                auth = value
                break

        if auth is None or not secrets.compare_digest(auth, self._expected):
            response = JSONResponse(
                {"error": "unauthorized", "detail": "Missing or invalid bearer token"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


def build_server() -> MCPServer:
    server = MCPServer(
        name="d1-probe",
        instructions=(
            "Local D1 probe for Doubao connectivity only. "
            "Two harmless tools: gateway_ping and gateway_echo."
        ),
    )

    @server.tool(
        name="gateway_ping",
        description="Return a fixed probe message plus the current server time (UTC and local CST).",
    )
    def gateway_ping() -> str:
        now_utc = datetime.now(timezone.utc)
        # Explicit Asia/Shanghai offset without adding a dependency.
        now_cst = now_utc.astimezone(timezone(timedelta(hours=8)))
        return (
            "D1 probe pong: mcp-gateway Streamable HTTP local probe is reachable; "
            f"server_time_utc={now_utc.isoformat(timespec='seconds')}; "
            f"server_time_cst={now_cst.isoformat(timespec='seconds')}"
        )

    @server.tool(
        name="gateway_echo",
        description="Echo the provided text back unchanged. Does not read or write files or run commands.",
    )
    def gateway_echo(text: str) -> str:
        return text

    return server


def create_app(*, port: int = PROBE_PORT, token: str | None = None, token_file: Path = DEFAULT_TOKEN_FILE) -> Any:
    """Create the authenticated Streamable HTTP ASGI app (stateless mode)."""
    active_token = token if token is not None else generate_token(token_file)
    server = build_server()
    allowed_hosts = [f"{PROBE_HOST}:{port}", f"localhost:{port}"]
    allowed_origins = [f"http://{PROBE_HOST}:{port}", f"http://localhost:{port}"]
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )
    # SDK 2.x supports stateless_http; this is the preferred mode for the probe.
    app = server.streamable_http_app(
        streamable_http_path=PROBE_PATH,
        json_response=True,
        stateless_http=True,
        transport_security=transport_security,
        host=PROBE_HOST,
    )
    return BearerAuthMiddleware(app, active_token)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="D1 local Streamable HTTP MCP probe")
    parser.add_argument("--port", type=int, default=PROBE_PORT, help="port on 127.0.0.1 (default 8765)")
    parser.add_argument(
        "--token-file",
        default=str(DEFAULT_TOKEN_FILE),
        help="local gitignored file for the per-startup token",
    )
    args = parser.parse_args(argv)

    token_file = Path(args.token_file)
    if not token_file.is_absolute():
        token_file = ROOT / token_file
    token = generate_token(token_file)
    app = create_app(port=args.port, token=token, token_file=token_file)

    startup = {
        "probe": "d1-doubao-connectivity",
        "bind": f"{PROBE_HOST}:{args.port}",
        "url": f"http://{PROBE_HOST}:{args.port}{PROBE_PATH}",
        "transport": "streamable-http",
        "mode": "stateless_http=True, json_response=True",
        "tools": ["gateway_ping", "gateway_echo"],
        "auth": "Authorization: Bearer <token> required",
        "token_file": str(token_file),
        "token_generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dns_rebinding_protection": True,
        "allowed_hosts": [f"{PROBE_HOST}:{args.port}", f"localhost:{args.port}"],
        "allowed_origins": [f"http://{PROBE_HOST}:{args.port}", f"http://localhost:{args.port}"],
    }
    print(json.dumps(startup, ensure_ascii=False), flush=True)

    import uvicorn

    config = uvicorn.Config(app, host=PROBE_HOST, port=args.port, log_level="info")
    uvicorn.Server(config).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
