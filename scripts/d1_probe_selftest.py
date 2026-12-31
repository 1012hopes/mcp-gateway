"""Self-test for the D1 local Streamable HTTP MCP probe.

Starts `scripts/d1_probe_server.py` on 127.0.0.1:8765, reads the generated
token from the gitignored local token file, runs raw HTTP auth/Origin checks
and an MCP SDK client session, and writes raw evidence to `results/d1-probe/`.
The token value is never printed or written to any output file.
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp.client.session import ClientSession  # noqa: E402
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client  # noqa: E402

URL = "http://127.0.0.1:8765/mcp"
TOKEN_FILE = ROOT / ".d1-probe-token"
OUT_DIR = ROOT / "results" / "d1-probe"


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def _result_text(result: Any) -> str:
    parts = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(text)
    return "\n".join(parts)


def _result_dump(result: Any) -> Any:
    if hasattr(result, "model_dump"):
        return result.model_dump(mode="json")
    return repr(result)


async def _raw_checks(token: str, log: list[str]) -> dict[str, Any]:
    import httpx2

    init_payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "d1-raw-check", "version": "0.1"},
        },
    }
    base_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    results: dict[str, Any] = {}
    async with httpx2.AsyncClient(timeout=10.0) as client:
        checks = [
            ("missing_token_post", "POST", {}, {}),
            ("missing_token_get", "GET", {}, None),
            ("wrong_token_post", "POST", {"Authorization": "Bearer wrong-token"}, {}),
            (
                "bad_origin_post",
                "POST",
                {"Authorization": f"Bearer {token}", "Origin": "http://evil.example"},
                {},
            ),
            (
                "bad_host_post",
                "POST",
                {"Authorization": f"Bearer {token}", "Host": "evil.example:8765"},
                {},
            ),
            (
                "valid_token_allowed_origin_post",
                "POST",
                {"Authorization": f"Bearer {token}", "Origin": "http://127.0.0.1:8765"},
                {},
            ),
        ]
        for name, method, extra_headers, _ in checks:
            headers = dict(base_headers)
            headers.update(extra_headers)
            if method == "POST":
                resp = await client.post(URL, headers=headers, json=init_payload)
            else:
                resp = await client.get(URL, headers=headers)
            record = {
                "status": resp.status_code,
                "content_type": resp.headers.get("content-type"),
                "body": resp.text[:1000],
            }
            results[name] = record
            log.append(f"[raw:{name}] status={resp.status_code} content_type={record['content_type']} body={record['body']!r}")
    expected = {
        "missing_token_post": 401,
        "missing_token_get": 401,
        "wrong_token_post": 401,
        "bad_origin_post": 403,
        "bad_host_post": 421,
        "valid_token_allowed_origin_post": 200,
    }
    for name, code in expected.items():
        actual = results[name]["status"]
        if actual != code:
            raise AssertionError(f"raw check {name}: expected {code}, got {actual}")
    return results


async def _sdk_checks(token: str, log: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    http_client = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http_client:
        async with streamable_http_client(URL, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                out["initialize"] = init.model_dump(mode="json") if hasattr(init, "model_dump") else repr(init)
                log.append(f"[sdk:initialize] {json.dumps(out['initialize'], ensure_ascii=False)}")

                tools = await session.list_tools()
                tool_names = [t.name for t in tools.tools]
                out["tools"] = [
                    {
                        "name": t.name,
                        "description": t.description,
                        "input_schema": t.input_schema,
                    }
                    for t in tools.tools
                ]
                out["tool_names"] = tool_names
                log.append(f"[sdk:list_tools] names={tool_names} count={len(tool_names)}")
                log.append(f"[sdk:list_tools:raw] {json.dumps(out['tools'], ensure_ascii=False)}")
                if sorted(tool_names) != ["gateway_echo", "gateway_ping"]:
                    raise AssertionError(f"unexpected tools: {tool_names}")

                ping = await session.call_tool("gateway_ping", {})
                ping_text = _result_text(ping)
                out["gateway_ping"] = {"text": ping_text, "raw": _result_dump(ping)}
                log.append(f"[sdk:gateway_ping] text={ping_text!r}")
                log.append(f"[sdk:gateway_ping:raw] {json.dumps(_result_dump(ping), ensure_ascii=False)}")
                if "D1 probe pong" not in ping_text or "server_time" not in ping_text:
                    raise AssertionError(f"unexpected gateway_ping result: {ping_text!r}")
                if getattr(ping, "isError", False):
                    raise AssertionError("gateway_ping returned isError=true")

                echo_input = "豆包 D1 探针 hello"
                echo = await session.call_tool("gateway_echo", {"text": echo_input})
                echo_text = _result_text(echo)
                out["gateway_echo"] = {"input": echo_input, "text": echo_text, "raw": _result_dump(echo)}
                log.append(f"[sdk:gateway_echo] input={echo_input!r} text={echo_text!r}")
                log.append(f"[sdk:gateway_echo:raw] {json.dumps(_result_dump(echo), ensure_ascii=False)}")
                if echo_text != echo_input:
                    raise AssertionError(f"gateway_echo mismatch: expected {echo_input!r}, got {echo_text!r}")
                if getattr(echo, "isError", False):
                    raise AssertionError("gateway_echo returned isError=true")
    return out


def _exception_tree(exc: BaseException) -> str:
    """Render nested ExceptionGroup leaves so selftest failures are diagnosable."""
    nested = getattr(exc, "exceptions", None)
    if nested:
        return "; ".join(f"{type(exc).__name__}[{_exception_tree(e)}]" for e in nested)
    return f"{type(exc).__name__}: {exc}"


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    server_log_path = OUT_DIR / "server.log"
    selftest_log_path = OUT_DIR / "selftest.log"
    selftest_json_path = OUT_DIR / "selftest.json"
    log: list[str] = []
    summary: dict[str, Any] = {
        "url": URL,
        "bind": "127.0.0.1:8765",
        "transport": "streamable-http",
        "expected_mode": "stateless_http=True, json_response=True",
        "token_file": ".d1-probe-token",
        "token_redacted": True,
    }
    proc: subprocess.Popen[str] | None = None
    server_log_file = server_log_path.open("w", encoding="utf-8", newline="\n")
    try:
        if _port_open("127.0.0.1", 8765):
            raise RuntimeError("127.0.0.1:8765 is already in use; stop the existing process first")
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.Popen(
            [sys.executable, "scripts/d1_probe_server.py"],
            cwd=str(ROOT),
            stdout=server_log_file,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        deadline = time.time() + 20.0
        while time.time() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"server exited early with code {proc.returncode}")
            if _port_open("127.0.0.1", 8765):
                break
            time.sleep(0.25)
        else:
            raise RuntimeError("server did not open 127.0.0.1:8765 within 20s")
        if not TOKEN_FILE.exists():
            raise RuntimeError("server did not write the local token file")
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if len(token) < 32:
            raise RuntimeError("local token file is unexpectedly short")

        # Capture the server's startup JSON line for evidence (contains no token).
        time.sleep(0.4)
        server_log_file.flush()
        server_lines = server_log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        startup_lines = [line for line in server_lines if line.startswith("{")]
        if startup_lines:
            try:
                summary["server_startup"] = json.loads(startup_lines[0])
            except json.JSONDecodeError:
                summary["server_startup"] = {"raw": startup_lines[0]}
        log.append(f"[server:startup] {json.dumps(summary.get('server_startup', {}), ensure_ascii=False)}")

        raw = asyncio.run(_raw_checks(token, log))
        sdk = asyncio.run(_sdk_checks(token, log))
        summary["raw_http"] = raw
        summary["sdk"] = sdk
        summary["checks"] = {
            "tools_exactly_two": sdk["tool_names"] == ["gateway_ping", "gateway_echo"] or sorted(sdk["tool_names"]) == ["gateway_echo", "gateway_ping"],
            "gateway_ping_ok": "D1 probe pong" in sdk["gateway_ping"]["text"],
            "gateway_echo_ok": sdk["gateway_echo"]["text"] == sdk["gateway_echo"]["input"],
            "missing_token_401": raw["missing_token_post"]["status"] == 401 and raw["missing_token_get"]["status"] == 401,
            "wrong_token_401": raw["wrong_token_post"]["status"] == 401,
            "bad_origin_403": raw["bad_origin_post"]["status"] == 403,
            "bad_host_421": raw["bad_host_post"]["status"] == 421,
            "allowed_origin_200": raw["valid_token_allowed_origin_post"]["status"] == 200,
        }
        summary["ok"] = all(summary["checks"].values())
        if not summary["ok"]:
            raise AssertionError(f"selftest checks failed: {summary['checks']}")
        log.append("[summary] " + json.dumps({"ok": True, "checks": summary["checks"]}, ensure_ascii=False))
    except Exception as exc:  # noqa: BLE001 - selftest must record any failure
        summary["ok"] = False
        summary["error"] = _exception_tree(exc)
        log.append(f"[error] {summary['error']}")
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        server_log_file.close()

    selftest_log_path.write_text("\n".join(log) + "\n", encoding="utf-8", newline="\n")
    # Never persist the token even if an unexpected error string included it.
    token_value = TOKEN_FILE.read_text(encoding="utf-8").strip() if TOKEN_FILE.exists() else ""
    for path in (selftest_log_path, selftest_json_path, server_log_path):
        if path.exists():
            text = path.read_text(encoding="utf-8", errors="replace")
            if token_value and token_value in text:
                path.write_text(text.replace(token_value, "<REDACTED>"), encoding="utf-8", newline="\n")
    selftest_json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"ok": summary.get("ok"), "out_dir": str(OUT_DIR), "checks": summary.get("checks"), "error": summary.get("error")}, ensure_ascii=False))
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
