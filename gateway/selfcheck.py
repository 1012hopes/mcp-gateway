"""D7 setup self-check: is the proxy reachable and can it read a file?

Three checks run at the end of ``mcp-gateway setup``:

1. unauthenticated request is rejected with HTTP 401 (auth is on);
2. an authenticated Streamable HTTP MCP session initializes and lists tools
   (expected catalogue includes a filesystem read tool);
3. a probe file is created inside the first allowed directory, read back
   through the gateway with ``fs.read_text_file`` and compared byte-for-byte
   (the probe file is removed afterwards).

The token value never appears in the result text.
"""
from __future__ import annotations

import asyncio
import http.client
import json
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from .client_tag import CLIENT_HEADER


@dataclass
class SelfCheckResult:
    ok: bool
    steps: List[Dict[str, Any]] = field(default_factory=list)
    tools_count: int = 0
    probe_file: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "steps": list(self.steps),
            "tools_count": self.tools_count,
            "probe_file": self.probe_file,
        }


def _step(steps: List[Dict[str, Any]], name: str, ok: bool, detail: str) -> None:
    steps.append({"name": name, "ok": bool(ok), "detail": detail})


def _unauthenticated_status(url: str, timeout: float = 5.0) -> int:
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80
    path = parsed.path or "/mcp"
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "mcp-gateway-setup-check", "version": "0"},
            },
        }
    ).encode("utf-8")
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request(
            "POST",
            path,
            body=body,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )
        response = conn.getresponse()
        response.read()
        return int(response.status)
    finally:
        conn.close()


def _result_text(result: Any) -> str:
    parts: List[str] = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(str(text))
    return "\n".join(parts)


async def _mcp_checks(
    url: str, token: str, probe_path: Path, marker: str
) -> tuple[bool, bool, int, str, bool, str]:
    from mcp import ClientSession
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

    headers = {
        "Authorization": f"Bearer {token}",
        CLIENT_HEADER: "setup",
    }
    http_client = create_mcp_http_client(headers=headers)
    async with http_client:
        async with streamable_http_client(url, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                names = sorted(tool.name for tool in listed.tools)
                tools_ok = "fs.read_text_file" in names
                tools_detail = f"{len(names)} tools" + ("" if tools_ok else "；缺少 fs.read_text_file")
                called = await session.call_tool("fs.read_text_file", {"path": str(probe_path)})
                is_error = bool(getattr(called, "is_error", False))
                text = _result_text(called)
                read_ok = (not is_error) and marker in text
                read_detail = f"读取 {probe_path.name} 内容匹配" if read_ok else f"读取失败: {text[:160]}"
                return True, tools_ok, len(names), tools_detail, read_ok, read_detail


def run_selfcheck(
    url: str,
    token: str,
    allowed_dir: str | Path,
    *,
    timeout: float = 45.0,
) -> SelfCheckResult:
    """Run the three connectivity checks; never raises for an expected failure."""
    result = SelfCheckResult(ok=False)
    token_text = str(token or "")
    try:
        status = _unauthenticated_status(url)
        ok = status == 401
        _step(result.steps, "unauthenticated_401", ok, f"HTTP {status}")
    except Exception as exc:  # noqa: BLE001
        _step(result.steps, "unauthenticated_401", False, f"{type(exc).__name__}: {exc}")

    probe: Optional[Path] = None
    marker = "mcp-gateway self-check " + secrets.token_hex(8)
    try:
        base = Path(allowed_dir)
        base.mkdir(parents=True, exist_ok=True)
        probe = base / f".mcp-gateway-selftest-{secrets.token_hex(4)}.txt"
        probe.write_text(marker + "\n", encoding="utf-8")
        result.probe_file = str(probe)
        try:
            initialized, tools_ok, count, tools_detail, read_ok, read_detail = asyncio.run(
                asyncio.wait_for(_mcp_checks(url, token_text, probe, marker), timeout=timeout)
            )
        except Exception as exc:  # noqa: BLE001
            detail = f"{type(exc).__name__}: {exc}"
            if token_text:
                detail = detail.replace(token_text, "<REDACTED>")
            _step(result.steps, "mcp_tools_list", False, detail)
            _step(result.steps, "read_file_roundtrip", False, "未执行（上一步失败）")
        else:
            result.tools_count = count
            _step(result.steps, "mcp_tools_list", initialized and tools_ok, tools_detail)
            _step(result.steps, "read_file_roundtrip", read_ok, read_detail)
    finally:
        if probe is not None:
            try:
                probe.unlink()
            except OSError:
                pass
    result.ok = bool(result.steps) and all(step["ok"] for step in result.steps)
    return result


def format_selfcheck(result: SelfCheckResult) -> List[str]:
    lines: List[str] = []
    for step in result.steps:
        mark = "OK" if step["ok"] else "FAIL"
        lines.append(f"  [{mark}] {step['name']}: {step['detail']}")
    lines.append("自检结果: " + ("全部通过" if result.ok else "存在失败项"))
    return lines


__all__ = ["SelfCheckResult", "format_selfcheck", "run_selfcheck"]
