"""Self-test for the D1.1 observe-only HTTP proxy.

Starts scripts/d1_proxy_server.py on 127.0.0.1:8765 with a temporary config
whose allowed root is var/d1-proxy-selftest/allowed (and a sibling denied dir
outside it), then checks:

* SDK list_tools against the official read-only upstream catalogue;
* real file read inside allowed dir + rejection outside allowed dir;
* write tool absence + gateway-side block;
* unauthenticated HTTP rejection;
* resources pass-through and prompts unsupported;
* 20 direct-upstream vs 20 proxy read calls for p50/p95 latency;
* hash-chain trace written by the proxy, verified, and checked for no plaintext.

Raw evidence is written to results/d1-proxy/; the Bearer token is never logged.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import shutil
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import (  # noqa: E402
    create_mcp_http_client,
    streamable_http_client,
)
from mcp.shared.exceptions import MCPError  # noqa: E402

from gateway.proxy import (  # noqa: E402
    FILESYSTEM_READ_ONLY_TOOLS,
    WRITE_TOOL_DENYLIST,
    filter_tools,
)
from gateway.trace.verify import verify_path  # noqa: E402
from gateway.upstream import StdioUpstream  # noqa: E402

URL = "http://127.0.0.1:8765/mcp"
TOKEN_FILE = ROOT / ".d1-probe-token"
WORK_DIR = ROOT / "var" / "d1-proxy-selftest"
OUT_DIR = ROOT / "results" / "d1-proxy"
NODE_MODULES_DIST = (
    "var/m3-official/node_modules/@modelcontextprotocol/server-filesystem/dist/index.js"
)
FIXTURE_TEXT = "D1.1 proxy real file read succeeded: Atlas note alpha.\n"
OUTSIDE_TEXT = "D1.1 denied secret file; must not be readable through the allowed root.\n"
TOOL_CALL_READ = {"path": "hello.txt"}


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def _exc_tree(exc: BaseException) -> str:
    nested = getattr(exc, "exceptions", None)
    if nested:
        return "; ".join(
            f"{type(exc).__name__}[{_exc_tree(child)}]" for child in nested
        )
    return f"{type(exc).__name__}: {exc}"


def _result_text(result: Any) -> str:
    parts: List[str] = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(text)
    return "\n".join(parts)


def _result_dump(result: Any) -> Any:
    if hasattr(result, "model_dump"):
        return result.model_dump(mode="json", by_alias=True, exclude_none=True)
    return repr(result)


def _p95(values: List[float]) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1))
    return ordered[index]


def _latency_summary(values: List[float]) -> Dict[str, Any]:
    return {
        "n": len(values),
        "raw_ms": [round(v, 3) for v in values],
        "p50_ms": round(statistics.median(values), 3),
        "p95_ms": round(_p95(values), 3),
        "mean_ms": round(statistics.mean(values), 3),
    }


async def _raw_http_checks(token: str, log: List[str]) -> Dict[str, Any]:
    import httpx2

    init_payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "d1.1-raw-check", "version": "0.1"},
        },
    }
    base_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    checks = {
        "missing_token_post": {},
        "wrong_token_post": {"Authorization": "Bearer wrong-token"},
        "bad_origin_post": {
            "Authorization": f"Bearer {token}",
            "Origin": "http://evil.example",
        },
        "valid_token_allowed_origin_post": {
            "Authorization": f"Bearer {token}",
            "Origin": "http://127.0.0.1:8765",
        },
    }
    expected = {
        "missing_token_post": 401,
        "wrong_token_post": 401,
        "bad_origin_post": 403,
        "valid_token_allowed_origin_post": 200,
    }
    out: Dict[str, Any] = {}
    async with httpx2.AsyncClient(timeout=10.0) as client:
        for name, extra in checks.items():
            headers = dict(base_headers)
            headers.update(extra)
            resp = await client.post(URL, headers=headers, json=init_payload)
            out[name] = {
                "status": resp.status_code,
                "body": resp.text[:1000],
            }
            log.append(
                f"[raw:{name}] status={resp.status_code} body={out[name]['body']!r}"
            )
            if resp.status_code != expected[name]:
                raise AssertionError(
                    f"raw check {name}: expected {expected[name]}, got {resp.status_code}"
                )
    return out


async def _direct_upstream_catalogue(allowed_dir: Path) -> List[str]:
    async with StdioUpstream(
        "fs",
        "node",
        [NODE_MODULES_DIST, "--read-only", str(allowed_dir)],
        cwd=str(ROOT),
        call_timeout_s=30,
    ) as upstream:
        tools = await upstream.list_tools()
        return [tool.name for tool in tools]


async def _sdk_checks(
    token: str,
    allowed_dir: Path,
    denied_file: Path,
    log: List[str],
) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    upstream_names = await _direct_upstream_catalogue(allowed_dir)
    out["upstream_read_only_tools"] = upstream_names
    log.append(f"[upstream:list_tools] names={upstream_names}")
    expected_exposed = sorted(f"fs.{name}" for name in upstream_names)

    http_client = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http_client:
        async with streamable_http_client(URL, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                out["initialize"] = (
                    init.model_dump(mode="json", by_alias=True, exclude_none=True)
                    if hasattr(init, "model_dump")
                    else repr(init)
                )
                log.append(f"[sdk:initialize] {json.dumps(out['initialize'], ensure_ascii=False)}")

                listed = await session.list_tools()
                tools_dump = [
                    tool.model_dump(mode="json", by_alias=True, exclude_none=True)
                    for tool in listed.tools
                ]
                names = [tool.name for tool in listed.tools]
                out["exposed_tools"] = tools_dump
                out["exposed_tool_names"] = names
                log.append(f"[sdk:list_tools] names={names} count={len(names)}")
                log.append(f"[sdk:list_tools:raw] {json.dumps(tools_dump, ensure_ascii=False)}")
                if sorted(names) != expected_exposed:
                    raise AssertionError(
                        f"list_tools mismatch: expected {expected_exposed}, got {names}"
                    )
                write_exposed = [n for n in names if n.split(".", 1)[-1] in WRITE_TOOL_DENYLIST]
                out["write_tools_exposed"] = write_exposed
                if write_exposed:
                    raise AssertionError(f"write tools exposed: {write_exposed}")

                resources = await session.list_resources()
                out["list_resources"] = [
                    r.model_dump(mode="json", by_alias=True, exclude_none=True)
                    for r in resources.resources
                ]
                log.append(f"[sdk:list_resources] raw={json.dumps(out['list_resources'], ensure_ascii=False)}")

                templates = await session.list_resource_templates()
                out["resource_templates"] = [
                    t.model_dump(mode="json", by_alias=True, exclude_none=True)
                    for t in templates.resource_templates
                ]
                log.append(
                    f"[sdk:list_resource_templates] raw={json.dumps(out['resource_templates'], ensure_ascii=False)}"
                )
                if not out["resource_templates"]:
                    raise AssertionError("expected filesystem file:// resource template to pass through")

                hello_uri = (allowed_dir / "hello.txt").as_uri()
                resource_read = await session.read_resource(hello_uri)
                resource_dump = _result_dump(resource_read)
                out["resource_read"] = {"uri": hello_uri, "raw": resource_dump}
                log.append(
                    f"[sdk:read_resource] uri={hello_uri} raw={json.dumps(resource_dump, ensure_ascii=False)}"
                )
                resource_texts = [
                    getattr(item, "text", "") for item in resource_read.contents
                ]
                if not any(FIXTURE_TEXT.strip() in (text or "") for text in resource_texts):
                    raise AssertionError("resource read did not return fixture text")

                try:
                    prompts = await session.list_prompts()
                    out["prompts"] = {
                        "supported": True,
                        "prompts": [p.model_dump(mode="json") for p in prompts.prompts],
                    }
                    log.append(f"[sdk:list_prompts] unexpected success: {out['prompts']}")
                    raise AssertionError("upstream filesystem has no prompts; expected method not found")
                except MCPError as exc:
                    out["prompts"] = {
                        "supported": False,
                        "error_type": type(exc).__name__,
                        "code": getattr(exc, "code", None),
                        "message": str(exc),
                    }
                    log.append(f"[sdk:list_prompts] unsupported: {out['prompts']}")

                allowed_call = await session.call_tool("fs.list_allowed_directories", {})
                allowed_text = _result_text(allowed_call)
                out["list_allowed_directories"] = {
                    "is_error": bool(allowed_call.is_error),
                    "text": allowed_text,
                }
                log.append(f"[sdk:fs.list_allowed_directories] {out['list_allowed_directories']}")
                if allowed_call.is_error or str(allowed_dir) not in allowed_text:
                    raise AssertionError(f"list_allowed_directories unexpected: {allowed_text!r}")

                read_call = await session.call_tool("fs.read_text_file", TOOL_CALL_READ)
                read_text = _result_text(read_call)
                out["read_inside_allowed"] = {
                    "call": {"tool": "fs.read_text_file", "arguments": TOOL_CALL_READ},
                    "is_error": bool(read_call.is_error),
                    "text": read_text,
                    "raw": _result_dump(read_call),
                }
                log.append(
                    f"[sdk:read_inside_allowed] is_error={read_call.is_error} text={read_text!r}"
                )
                if read_call.is_error or read_text != FIXTURE_TEXT:
                    raise AssertionError(
                        f"read inside allowed failed: is_error={read_call.is_error}, text={read_text!r}"
                    )

                denied_call = await session.call_tool(
                    "fs.read_text_file", {"path": str(denied_file)}
                )
                denied_text = _result_text(denied_call)
                out["read_outside_allowed"] = {
                    "call": {"tool": "fs.read_text_file", "arguments": {"path": str(denied_file)}},
                    "is_error": bool(denied_call.is_error),
                    "text": denied_text,
                    "raw": _result_dump(denied_call),
                }
                log.append(
                    f"[sdk:read_outside_allowed] is_error={denied_call.is_error} text={denied_text!r}"
                )
                if not denied_call.is_error:
                    raise AssertionError("outside-allowed read unexpectedly succeeded")

                write_call = await session.call_tool(
                    "fs.write_file", {"path": "hello.txt", "content": "OVERWRITTEN"}
                )
                write_text = _result_text(write_call)
                out["write_tool_blocked"] = {
                    "call": {"tool": "fs.write_file", "arguments": {"path": "hello.txt", "content": "OVERWRITTEN"}},
                    "is_error": bool(write_call.is_error),
                    "text": write_text,
                    "raw": _result_dump(write_call),
                }
                log.append(
                    f"[sdk:write_tool_blocked] is_error={write_call.is_error} text={write_text!r}"
                )
                if not write_call.is_error:
                    raise AssertionError("write tool call was not blocked by proxy")
                if (allowed_dir / "hello.txt").read_text(encoding="utf-8") != FIXTURE_TEXT:
                    raise AssertionError("write tool block did not preserve fixture content")

                # Latency: identical read through the proxy, 1 warmup + 20 measured.
                await session.call_tool("fs.read_text_file", TOOL_CALL_READ)
                proxy_latencies: List[float] = []
                for _ in range(20):
                    start = time.perf_counter()
                    result = await session.call_tool("fs.read_text_file", TOOL_CALL_READ)
                    elapsed_ms = (time.perf_counter() - start) * 1000.0
                    proxy_latencies.append(elapsed_ms)
                    if result.is_error or _result_text(result) != FIXTURE_TEXT:
                        raise AssertionError("proxy latency read failed")
                out["proxy_latencies_ms"] = proxy_latencies
                log.append(
                    f"[overhead:proxy] raw={[round(x, 3) for x in proxy_latencies]} "
                    f"p50={statistics.median(proxy_latencies):.3f}ms p95={_p95(proxy_latencies):.3f}ms"
                )

    # Direct upstream baseline: same persistent stdio session, 1 warmup + 20 measured.
    async with StdioUpstream(
        "fs", "node", [NODE_MODULES_DIST, "--read-only", str(allowed_dir)], cwd=str(ROOT), call_timeout_s=30
    ) as upstream:
        warmup = await upstream.call_tool("read_text_file", TOOL_CALL_READ)
        if warmup.is_error:
            raise AssertionError("direct upstream warmup failed")
        direct_latencies: List[float] = []
        for _ in range(20):
            start = time.perf_counter()
            result = await upstream.call_tool("read_text_file", TOOL_CALL_READ)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            direct_latencies.append(elapsed_ms)
            if result.is_error or _result_text(result) != FIXTURE_TEXT:
                raise AssertionError("direct upstream latency read failed")
        out["direct_latencies_ms"] = direct_latencies
        log.append(
            f"[overhead:direct] raw={[round(x, 3) for x in direct_latencies]} "
            f"p50={statistics.median(direct_latencies):.3f}ms p95={_p95(direct_latencies):.3f}ms"
        )
    return out


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # Reset only this script's own work/evidence files.
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    allowed_dir = WORK_DIR / "allowed"
    denied_dir = WORK_DIR / "denied"
    allowed_dir.mkdir(parents=True)
    denied_dir.mkdir(parents=True)
    (allowed_dir / "hello.txt").write_text(FIXTURE_TEXT, encoding="utf-8", newline="\n")
    denied_file = denied_dir / "secret.txt"
    denied_file.write_text(OUTSIDE_TEXT, encoding="utf-8", newline="\n")
    trace_work_dir = WORK_DIR / "trace"
    config_path = WORK_DIR / "proxy-config.json"
    config_data = {
        "gateway": {
            "name": "mcp-gateway-d1.1-selftest",
            "mode": "observe-only",
            "trace_dir": str(trace_work_dir),
        },
        "upstreams": [
            {
                "name": "fs",
                "server": "@modelcontextprotocol/server-filesystem@2.6.0",
                "command": "node",
                "args": [NODE_MODULES_DIST, "--read-only"],
                "allowed_dirs": [str(allowed_dir)],
                "cwd": "{root}",
                "call_timeout_s": 30,
            }
        ],
        # Keep this historical D1.1 latency/duplicate-read selftest on the
        # pure proxy path; D2.1 governance is covered by d2_governance_selftest.
        "governance": {"mode": "off"},
    }
    _write_json(config_path, config_data)

    log: List[str] = []
    summary: Dict[str, Any] = {
        "url": URL,
        "bind": "127.0.0.1:8765",
        "mode": "observe-only",
        "transport": "streamable-http",
        "expected_mcp_mode": "stateless_http=True, json_response=True",
        "allowed_dir": str(allowed_dir.resolve()),
        "denied_file": str(denied_file.resolve()),
        "fixture_text": FIXTURE_TEXT,
        "token_file": ".d1-probe-token",
        "token_redacted": True,
    }
    server_log_path = OUT_DIR / "server.log"
    server_log_file = server_log_path.open("w", encoding="utf-8", newline="\n")
    proc: subprocess.Popen[str] | None = None
    try:
        if _port_open("127.0.0.1", 8765):
            raise RuntimeError("127.0.0.1:8765 is already in use; stop the existing probe/proxy first")
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.Popen(
            [
                sys.executable,
                "scripts/d1_proxy_server.py",
                "--config",
                str(config_path),
                "--port",
                "8765",
            ],
            cwd=str(ROOT),
            stdout=server_log_file,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        deadline = time.time() + 30.0
        startup_payload = None
        while time.time() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"proxy server exited early with code {proc.returncode}")
            if _port_open("127.0.0.1", 8765):
                server_log_file.flush()
                lines = server_log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                for line in lines:
                    if line.startswith("{") and '"proxy": "mcp-gateway-d' in line:
                        try:
                            startup_payload = json.loads(line)
                        except json.JSONDecodeError:
                            pass
                        break
                if startup_payload is not None:
                    break
            time.sleep(0.25)
        if startup_payload is None:
            raise RuntimeError("proxy server did not announce startup JSON within 30s")
        summary["server_startup"] = startup_payload
        log.append(f"[server:startup] {json.dumps(startup_payload, ensure_ascii=False)}")

        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if len(token) < 32:
            raise RuntimeError("token file missing or too short")

        raw = asyncio.run(_raw_http_checks(token, log))
        sdk = asyncio.run(_sdk_checks(token, allowed_dir, denied_file, log))
        summary["raw_http"] = raw
        summary["sdk"] = sdk

        direct = _latency_summary(sdk.pop("direct_latencies_ms"))
        proxy = _latency_summary(sdk.pop("proxy_latencies_ms"))
        summary["overhead"] = {
            "call": {"direct_tool": "read_text_file", "gateway_tool": "fs.read_text_file", "arguments": TOOL_CALL_READ},
            "warmup_each": 1,
            "n_each": 20,
            "direct": direct,
            "proxy": proxy,
            "p50_overhead_ms": round(proxy["p50_ms"] - direct["p50_ms"], 3),
            "p95_overhead_ms": round(proxy["p95_ms"] - direct["p95_ms"], 3),
        }
        log.append(f"[overhead:summary] {json.dumps(summary['overhead'], ensure_ascii=False)}")

        # Build the persisted filter manifest from the gateway policy + observed catalogue.
        synthetic_tools = []
        for name in list(FILESYSTEM_READ_ONLY_TOOLS) + list(WRITE_TOOL_DENYLIST):
            synthetic_tools.append(
                type(
                    "SyntheticTool",
                    (),
                    {
                        "name": name,
                        "description": "",
                        "input_schema": {},
                        "annotations": type(
                            "Ann", (), {"read_only_hint": name in FILESYSTEM_READ_ONLY_TOOLS}
                        )(),
                        "output_schema": None,
                        "title": None,
                    },
                )()
            )
        filtered_exposed, filtered_out = filter_tools("fs", synthetic_tools)
        summary["tool_filter"] = {
            "write_tool_denylist": list(WRITE_TOOL_DENYLIST),
            "read_only_allowlist": list(FILESYSTEM_READ_ONLY_TOOLS),
            "upstream_reported_tools": sdk["upstream_read_only_tools"],
            "exposed_tools": sdk["exposed_tool_names"],
            "write_tools_exposed": sdk["write_tools_exposed"],
            "gateway_policy_filtered": [item.to_dict() for item in filtered_out],
            "gateway_policy_allowed_count": len(filtered_exposed),
        }
        summary["tool_mapping"] = startup_payload.get("tool_mapping", {})
        _write_json(OUT_DIR / "tool_mapping.json", summary["tool_mapping"])
        _write_json(
            OUT_DIR / "tool_filter.json",
            {
                "write_tool_denylist": summary["tool_filter"]["write_tool_denylist"],
                "read_only_allowlist": summary["tool_filter"]["read_only_allowlist"],
                "upstream_reported_tools": summary["tool_filter"]["upstream_reported_tools"],
                "exposed_tools": summary["tool_filter"]["exposed_tools"],
                "write_tools_exposed": summary["tool_filter"]["write_tools_exposed"],
                "gateway_policy_filtered": summary["tool_filter"]["gateway_policy_filtered"],
            },
        )
        _write_json(OUT_DIR / "overhead.json", summary["overhead"])

        checks = {
            "tools_match_upstream_read_only": sorted(sdk["exposed_tool_names"])
            == sorted(f"fs.{n}" for n in sdk["upstream_read_only_tools"]),
            "tools_exactly_expected_count": len(sdk["exposed_tool_names"]) == len(FILESYSTEM_READ_ONLY_TOOLS),
            "write_tools_not_exposed": sdk["write_tools_exposed"] == [],
            "read_inside_allowed_ok": not sdk["read_inside_allowed"]["is_error"]
            and sdk["read_inside_allowed"]["text"] == FIXTURE_TEXT,
            "read_outside_allowed_rejected": sdk["read_outside_allowed"]["is_error"],
            "write_call_blocked": sdk["write_tool_blocked"]["is_error"],
            "missing_token_401": raw["missing_token_post"]["status"] == 401,
            "wrong_token_401": raw["wrong_token_post"]["status"] == 401,
            "bad_origin_403": raw["bad_origin_post"]["status"] == 403,
            "valid_origin_200": raw["valid_token_allowed_origin_post"]["status"] == 200,
            "resources_passthrough": bool(sdk["resource_templates"]),
            "prompts_unsupported_explicit": sdk["prompts"]["supported"] is False
            and sdk["prompts"]["code"] == -32601,
        }
        summary["checks"] = checks
        if not all(checks.values()):
            raise AssertionError(f"selftest checks failed: {checks}")
    except Exception as exc:  # noqa: BLE001
        summary["ok"] = False
        summary["error"] = _exc_tree(exc)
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

    # Copy the proxy trace into evidence and verify the hash chain.
    trace_target = OUT_DIR / "trace.jsonl"
    trace_verify: Dict[str, Any] = {}
    try:
        trace_files = sorted(trace_work_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
        if trace_files:
            shutil.copyfile(trace_files[-1], trace_target)
            result = verify_path(trace_target)
            trace_verify = result.to_dict()
            lines = trace_target.read_text(encoding="utf-8").splitlines()
            raw_text = trace_target.read_text(encoding="utf-8")
            parsed = [json.loads(line) for line in lines]
            outcomes: Dict[str, int] = {}
            for record in parsed:
                outcome = str(record.get("outcome", "missing"))
                outcomes[outcome] = outcomes.get(outcome, 0) + 1
            trace_verify["outcomes"] = outcomes
            trace_verify["records_with_required_fields"] = all(
                all(k in r for k in ("chosen", "args_hash", "result_digest", "latency_ms", "outcome"))
                for r in parsed
            )
            trace_verify["no_plaintext_fixture"] = FIXTURE_TEXT.strip() not in raw_text
            trace_verify["no_plaintext_denied_path"] = str(denied_file) not in raw_text
            trace_verify["no_plaintext_args"] = '"hello.txt"' not in raw_text
            log.append(f"[trace:verify] {json.dumps(trace_verify, ensure_ascii=False)}")
            summary["trace"] = trace_verify
            if not result.ok or not trace_verify["records_with_required_fields"]:
                summary["ok"] = False
                summary.setdefault("error", "trace verify failed")
            if not (
                trace_verify["no_plaintext_fixture"]
                and trace_verify["no_plaintext_denied_path"]
                and trace_verify["no_plaintext_args"]
            ):
                summary["ok"] = False
                summary.setdefault("error", "trace contains plaintext payload/args")
        else:
            raise RuntimeError("proxy did not write a trace file")
    except Exception as exc:  # noqa: BLE001
        summary["ok"] = False
        summary.setdefault("error", _exc_tree(exc))
        log.append(f"[trace:error] {_exc_tree(exc)}")

    if "checks" in summary and summary.get("ok") is not False:
        summary["ok"] = all(summary["checks"].values()) and summary.get("trace", {}).get("ok", False)

    # Redact the token if any unexpected error/dump ever included it.
    token_value = TOKEN_FILE.read_text(encoding="utf-8").strip() if TOKEN_FILE.exists() else ""
    log_text = "\n".join(log) + "\n"
    json_text = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    server_text = server_log_path.read_text(encoding="utf-8", errors="replace") if server_log_path.exists() else ""
    if token_value:
        log_text = log_text.replace(token_value, "<REDACTED>")
        json_text = json_text.replace(token_value, "<REDACTED>")
        server_text = server_text.replace(token_value, "<REDACTED>")
    (OUT_DIR / "selftest.log").write_text(log_text, encoding="utf-8", newline="\n")
    _write_json(OUT_DIR / "selftest.json", json.loads(json_text))
    server_log_path.write_text(server_text, encoding="utf-8", newline="\n")

    print(
        json.dumps(
            {
                "ok": summary.get("ok"),
                "out_dir": str(OUT_DIR),
                "error": summary.get("error"),
                "checks": summary.get("checks"),
                "overhead": summary.get("overhead"),
                "trace": summary.get("trace"),
            },
            ensure_ascii=False,
        )
    )
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
