#!/usr/bin/env python3
"""D2.1 governance end-to-end selftest through the real proxy + filesystem upstream.

Starts the proxy on 127.0.0.1:8765 with per-scenario configs and uses the MCP
SDK client to simulate Doubao call sequences for four scenarios:

1. ``r1-duplicate``: repeated read is served from the R1 cache without a second
   upstream call, and the replay text warns that the file may have changed;
   after sliding-window eviction the same read is forwarded upstream again.
2. ``r2-no-progress``: four unchanged result fingerprints trip the plateau and
   the next already-tried-tool call is blocked with readable stop text; a new
   tool call is allowed and resets the plateau.
3. ``r3-budget``: per-minute budget breach is blocked with remaining wait time.
4. ``normal-multifile``: normal distinct reads + directory listing are not
   false-positived by any rule.

Raw evidence (events with tool result dumps, traces, status snapshots, server
logs) is written under results/d2-governance/.  The Bearer token is never
logged or written into evidence.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import (  # noqa: E402
    create_mcp_http_client,
    streamable_http_client,
)

from gateway.trace.verify import verify_path  # noqa: E402

URL = "http://127.0.0.1:8765/mcp"
TOKEN_FILE = ROOT / ".d1-probe-token"
WORK_DIR = ROOT / "var" / "d2-governance-selftest"
OUT_DIR = ROOT / "results" / "d2-governance"
NODE_MODULES_DIST = (
    "var/m3-official/node_modules/@modelcontextprotocol/server-filesystem/dist/index.js"
)

FIXTURES = {
    "a.txt": "D2 R1 file A alpha.\n",
    "b.txt": "D2 R1 file B beta.\n",
    "c.txt": "D2 R1 file C gamma.\n",
    "dup1.txt": "D2 R2 identical content plateau.\n",
    "dup2.txt": "D2 R2 identical content plateau.\n",
    "dup3.txt": "D2 R2 identical content plateau.\n",
    "dup4.txt": "D2 R2 identical content plateau.\n",
    "dup5.txt": "D2 R2 identical content plateau.\n",
    "n1.txt": "D2 normal file one.\n",
    "n2.txt": "D2 normal file two.\n",
    "n3.txt": "D2 normal file three.\n",
    "n4.txt": "D2 normal file four.\n",
}

DEFAULT_GOVERNANCE = {
    "mode": "enforce",
    "rules": {
        "R1": {"enabled": True, "window_size": 16, "ttl_s": 300},
        "R2": {"enabled": True, "window": 4},
        "R3": {"enabled": True, "max_calls_per_minute": 120, "max_calls_per_hour": 1800},
    },
}


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def _wait_port_closed(host: str, port: int, timeout: float = 8.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not _port_open(host, port):
            return
        time.sleep(0.2)


def _exc_tree(exc: BaseException) -> str:
    nested = getattr(exc, "exceptions", None)
    if nested:
        return "; ".join(f"{type(exc).__name__}[{_exc_tree(child)}]" for child in nested)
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


def _scenario_config(allowed_dir: Path, trace_dir: Path, governance: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "gateway": {
            "name": "mcp-gateway-d2.1-selftest",
            "mode": "observe-only",
            "trace_dir": str(trace_dir),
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
        "governance": governance,
    }


def _governance_variant(base: Optional[Dict[str, Any]] = None, **rule_overrides: Dict[str, Any]) -> Dict[str, Any]:
    cfg = json.loads(json.dumps(base or DEFAULT_GOVERNANCE))
    for rule_name, override in rule_overrides.items():
        cfg["rules"][rule_name].update(override)
    return cfg


def _run_server(config_path: Path, log_path: Path) -> subprocess.Popen[str]:
    if _port_open("127.0.0.1", 8765):
        raise RuntimeError("127.0.0.1:8765 is already in use; stop the existing proxy first")
    log_file = log_path.open("w", encoding="utf-8", newline="\n")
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
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )
    proc._d2_log_file = log_file  # type: ignore[attr-defined]
    deadline = time.time() + 30.0
    while time.time() < deadline:
        if proc.poll() is not None:
            log_file.close()
            raise RuntimeError(f"proxy server exited early with code {proc.returncode}")
        if _port_open("127.0.0.1", 8765):
            log_file.flush()
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            if any(line.startswith("{") and '"proxy": "mcp-gateway-d2.1"' in line for line in lines):
                return proc
        time.sleep(0.2)
    proc.terminate()
    log_file.close()
    raise RuntimeError("proxy server did not announce d2.1 startup JSON within 30s")


def _stop_server(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    log_file = getattr(proc, "_d2_log_file", None)
    if log_file is not None:
        try:
            log_file.close()
        except Exception:
            pass
    _wait_port_closed("127.0.0.1", 8765)


async def _call_sequence(
    token: str,
    calls: List[Dict[str, Any]],
    log: List[str],
    scenario: str,
) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    http_client = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http_client:
        async with streamable_http_client(URL, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                log.append(
                    f"[{scenario}:initialize] server="
                    f"{getattr(init.serverInfo, 'name', '') if getattr(init, 'serverInfo', None) else ''}"
                )
                listed = await session.list_tools()
                log.append(
                    f"[{scenario}:list_tools] names={[tool.name for tool in listed.tools]}"
                )
                for index, spec in enumerate(calls, start=1):
                    start = time.perf_counter()
                    result = await session.call_tool(spec["tool"], spec["arguments"])
                    latency_ms = round((time.perf_counter() - start) * 1000.0, 3)
                    text = _result_text(result)
                    event = {
                        "index": index,
                        "label": spec.get("label", f"call-{index}"),
                        "tool": spec["tool"],
                        "arguments": spec["arguments"],
                        "is_error": bool(result.is_error),
                        "text": text,
                        "latency_ms": latency_ms,
                        "raw": _result_dump(result),
                    }
                    events.append(event)
                    log.append(
                        f"[{scenario}:{index}:{event['label']}] tool={spec['tool']} "
                        f"is_error={event['is_error']} latency_ms={latency_ms} "
                        f"text={text!r}"
                    )
    return events


def _read_trace(trace_file: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for line in trace_file.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def _run_status_view(status_file: Path) -> str:
    result = subprocess.run(
        [
            sys.executable,
            "scripts/d2_governance_status.py",
            "--status-file",
            str(status_file),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(f"status viewer failed: {result.stderr or result.stdout}")
    return result.stdout


def _run_scenario(
    scenario: str,
    governance: Dict[str, Any],
    calls: List[Dict[str, Any]],
    allowed_dir: Path,
    log: List[str],
) -> Dict[str, Any]:
    run_dir = WORK_DIR / "runs" / scenario
    if run_dir.exists():
        shutil.rmtree(run_dir)
    trace_dir = run_dir / "trace"
    trace_dir.mkdir(parents=True)
    config_path = run_dir / "config.json"
    server_log_path = run_dir / "server.log"
    _write_json(config_path, _scenario_config(allowed_dir, trace_dir, governance))

    proc: Optional[subprocess.Popen[str]] = None
    events: List[Dict[str, Any]] = []
    error: Optional[str] = None
    try:
        proc = _run_server(config_path, server_log_path)
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if len(token) < 32:
            raise RuntimeError("token file missing or too short")
        events = asyncio.run(_call_sequence(token, calls, log, scenario))
    except Exception as exc:  # noqa: BLE001
        error = _exc_tree(exc)
        log.append(f"[{scenario}:error] {error}")
    finally:
        if proc is not None:
            _stop_server(proc)
    _wait_port_closed("127.0.0.1", 8765)

    trace_files = sorted(trace_dir.glob("proxy-*.jsonl"), key=lambda p: p.stat().st_mtime)
    if not trace_files:
        raise RuntimeError(f"{scenario}: proxy did not write a trace file")
    trace_src = trace_files[-1]
    trace_dst = OUT_DIR / f"{scenario}-trace.jsonl"
    shutil.copyfile(trace_src, trace_dst)
    trace_verify = verify_path(trace_dst)
    records = _read_trace(trace_dst)
    status_src = trace_dir / "governance-status.json"
    status_dst = OUT_DIR / f"{scenario}-status.json"
    status = None
    if status_src.exists():
        shutil.copyfile(status_src, status_dst)
        status = json.loads(status_dst.read_text(encoding="utf-8"))
    else:
        raise RuntimeError(f"{scenario}: governance-status.json missing")

    server_dst = OUT_DIR / f"{scenario}-server.log"
    if server_log_path.exists():
        shutil.copyfile(server_log_path, server_dst)
    events_dst = OUT_DIR / f"{scenario}-events.json"
    _write_json(
        events_dst,
        {
            "scenario": scenario,
            "governance": governance,
            "calls": events,
            "trace_file": str(trace_dst.relative_to(ROOT)).replace("\\", "/"),
            "trace_records": records,
            "status_file": str(status_dst.relative_to(ROOT)).replace("\\", "/"),
            "status": status,
            "trace_verify": trace_verify.to_dict(),
            "error": error,
        },
    )
    status_view = _run_status_view(status_dst)
    (OUT_DIR / f"{scenario}-status-view.txt").write_text(status_view, encoding="utf-8", newline="\n")
    return {
        "scenario": scenario,
        "error": error,
        "calls": events,
        "trace_records": records,
        "trace_verify": trace_verify.to_dict(),
        "status": status,
        "status_view": status_view,
        "files": {
            "events": str(events_dst.relative_to(ROOT)).replace("\\", "/"),
            "trace": str(trace_dst.relative_to(ROOT)).replace("\\", "/"),
            "status": str(status_dst.relative_to(ROOT)).replace("\\", "/"),
            "server_log": str(server_dst.relative_to(ROOT)).replace("\\", "/"),
            "status_view": str((OUT_DIR / f"{scenario}-status-view.txt").relative_to(ROOT)).replace("\\", "/"),
        },
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    allowed_dir = WORK_DIR / "allowed"
    allowed_dir.mkdir(parents=True)
    for name, content in FIXTURES.items():
        (allowed_dir / name).write_text(content, encoding="utf-8", newline="\n")

    log: List[str] = []
    summary: Dict[str, Any] = {
        "url": URL,
        "bind": "127.0.0.1:8765",
        "transport": "streamable-http",
        "governance_defaults": DEFAULT_GOVERNANCE,
        "allowed_dir": str(allowed_dir.resolve()),
        "token_file": ".d1-probe-token",
        "token_redacted": True,
        "scenarios": {},
    }
    try:
        # 1. R1 duplicate + sliding window eviction.
        r1_gov = _governance_variant(R1={"window_size": 2, "ttl_s": 300})
        r1_calls = [
            {"label": "first-read", "tool": "fs.read_text_file", "arguments": {"path": "a.txt"}},
            {"label": "duplicate-read", "tool": "fs.read_text_file", "arguments": {"path": "a.txt"}},
            {"label": "other-file-b", "tool": "fs.read_text_file", "arguments": {"path": "b.txt"}},
            {"label": "other-file-c", "tool": "fs.read_text_file", "arguments": {"path": "c.txt"}},
            {"label": "a-evicted-read", "tool": "fs.read_text_file", "arguments": {"path": "a.txt"}},
        ]
        r1 = _run_scenario("r1-duplicate", r1_gov, r1_calls, allowed_dir, log)
        summary["scenarios"]["r1_duplicate"] = r1
        e1 = r1["calls"]
        rec1 = r1["trace_records"]
        r1_checks = {
            "first_forward_ok": not e1[0]["is_error"] and FIXTURES["a.txt"].strip() in e1[0]["text"],
            "second_cache_hit_not_error": not e1[1]["is_error"],
            "second_has_original_text": FIXTURES["a.txt"].strip() in e1[1]["text"],
            "second_has_gateway_cache_marker": "[gateway] cache" in e1[1]["text"] and "rule=R1" in e1[1]["text"],
            "second_warns_file_may_have_changed": "文件可能已变化" in e1[1]["text"] and "首次调用时间" in e1[1]["text"],
            "duplicate_pair_actions_forward_then_cache": [r["action"] for r in rec1[:2]] == ["forward", "cache"],
            "duplicate_pair_rule_R1_on_cache": rec1[1]["rule"] == "R1",
            "duplicate_pair_upstream_forward_count_1": sum(1 for r in rec1[:2] if r["action"] == "forward") == 1,
            "duplicate_result_digest_equal": rec1[0]["result_digest"] == rec1[1]["result_digest"],
            "evicted_read_forwarded_again": not e1[4]["is_error"]
            and FIXTURES["a.txt"].strip() in e1[4]["text"]
            and "[gateway] cache" not in e1[4]["text"]
            and rec1[4]["action"] == "forward",
            "trace_actions_expected": [r["action"] for r in rec1]
            == ["forward", "cache", "forward", "forward", "forward"],
            "trace_verify_ok": bool(r1["trace_verify"].get("ok")),
            "status_rule_hits_R1": (r1["status"].get("rule_hits") or {}).get("R1") == 1,
            "status_cache_events_recorded": any(
                ev.get("action") == "cache" and ev.get("rule") == "R1"
                for ev in (r1["status"].get("recent_interceptions") or [])
            ),
        }
        r1["checks"] = r1_checks
        summary["scenarios"]["r1_duplicate_checks"] = r1_checks

        # 2. R2 no-progress plateau block + exploration reset.
        r2_gov = _governance_variant()
        r2_calls = [
            {"label": "dup1", "tool": "fs.read_text_file", "arguments": {"path": "dup1.txt"}},
            {"label": "dup2", "tool": "fs.read_text_file", "arguments": {"path": "dup2.txt"}},
            {"label": "dup3", "tool": "fs.read_text_file", "arguments": {"path": "dup3.txt"}},
            {"label": "dup4", "tool": "fs.read_text_file", "arguments": {"path": "dup4.txt"}},
            {"label": "dup5-should-block", "tool": "fs.read_text_file", "arguments": {"path": "dup5.txt"}},
            {"label": "new-tool-list-dir", "tool": "fs.list_directory", "arguments": {"path": "."}},
            {"label": "after-reset-dup5", "tool": "fs.read_text_file", "arguments": {"path": "dup5.txt"}},
        ]
        r2 = _run_scenario("r2-no-progress", r2_gov, r2_calls, allowed_dir, log)
        summary["scenarios"]["r2_no_progress"] = r2
        e2 = r2["calls"]
        rec2 = r2["trace_records"]
        r2_checks = {
            "first_four_forward_ok": all(not e2[i]["is_error"] for i in range(4)),
            "fifth_blocked_error": bool(e2[4]["is_error"]),
            "fifth_blocked_rule_R2": "rule=R2" in e2[4]["text"] and "block" in e2[4]["text"],
            "fifth_blocked_readable_text": all(
                needle in e2[4]["text"] for needle in ("不要重试同一调用", "停下", "换一种")
            ),
            "fifth_decision_halt_no_progress": rec2[4]["action"] == "block"
            and rec2[4]["rule"] == "R2"
            and rec2[4]["decision"] == "halt_no_progress",
            "blocked_call_not_forwarded": sum(1 for r in rec2[:5] if r["action"] == "forward") == 4,
            "new_tool_exploration_allowed": not e2[5]["is_error"] and rec2[5]["action"] == "forward",
            "plateau_reset_after_new_tool": (r2["status"].get("current_window") or {}).get("r2", {}).get("tripped") is False,
            "call_after_reset_allowed": not e2[6]["is_error"] and rec2[6]["action"] == "forward",
            "trace_actions_expected": [r["action"] for r in rec2]
            == ["forward", "forward", "forward", "forward", "block", "forward", "forward"],
            "trace_verify_ok": bool(r2["trace_verify"].get("ok")),
            "status_rule_hits_R2": (r2["status"].get("rule_hits") or {}).get("R2") == 1,
        }
        r2["checks"] = r2_checks
        summary["scenarios"]["r2_no_progress_checks"] = r2_checks

        # 3. R3 budget block with remaining wait seconds.
        r3_gov = _governance_variant(R3={"max_calls_per_minute": 2, "max_calls_per_hour": 100})
        r3_calls = [
            {"label": "read-n1", "tool": "fs.read_text_file", "arguments": {"path": "n1.txt"}},
            {"label": "read-n2", "tool": "fs.read_text_file", "arguments": {"path": "n2.txt"}},
            {"label": "read-n3-over-budget", "tool": "fs.read_text_file", "arguments": {"path": "n3.txt"}},
        ]
        r3 = _run_scenario("r3-budget", r3_gov, r3_calls, allowed_dir, log)
        summary["scenarios"]["r3_budget"] = r3
        e3 = r3["calls"]
        rec3 = r3["trace_records"]
        wait_value = None
        if "wait_seconds=" in e3[2]["text"]:
            try:
                wait_value = int(e3[2]["text"].split("wait_seconds=", 1)[1].split()[0])
            except (ValueError, IndexError):
                wait_value = None
        r3_checks = {
            "first_two_forward_ok": not e3[0]["is_error"] and not e3[1]["is_error"],
            "third_blocked_error": bool(e3[2]["is_error"]),
            "third_blocked_rule_R3": "rule=R3" in e3[2]["text"] and "block" in e3[2]["text"],
            "third_has_wait_seconds": wait_value is not None and 1 <= wait_value <= 60,
            "third_has_minute_limit_reason": "每分钟调用上限 2 次" in e3[2]["text"],
            "third_has_no_retry_instruction": "不要立即重试同一调用" in e3[2]["text"],
            "third_decision_halt_budget": rec3[2]["action"] == "block"
            and rec3[2]["rule"] == "R3"
            and rec3[2]["decision"] == "halt_budget",
            "trace_actions_expected": [r["action"] for r in rec3] == ["forward", "forward", "block"],
            "trace_verify_ok": bool(r3["trace_verify"].get("ok")),
            "status_rule_hits_R3": (r3["status"].get("rule_hits") or {}).get("R3") == 1,
        }
        r3["checks"] = r3_checks
        r3["wait_seconds"] = wait_value
        summary["scenarios"]["r3_budget_checks"] = r3_checks

        # 4. Normal distinct multi-file reads are not false-positived.
        normal_gov = json.loads(json.dumps(DEFAULT_GOVERNANCE))
        normal_calls = [
            {"label": "read-n1", "tool": "fs.read_text_file", "arguments": {"path": "n1.txt"}},
            {"label": "read-n2", "tool": "fs.read_text_file", "arguments": {"path": "n2.txt"}},
            {"label": "read-n3", "tool": "fs.read_text_file", "arguments": {"path": "n3.txt"}},
            {"label": "read-n4", "tool": "fs.read_text_file", "arguments": {"path": "n4.txt"}},
            {"label": "list-dir", "tool": "fs.list_directory", "arguments": {"path": "."}},
        ]
        normal = _run_scenario("normal-multifile", normal_gov, normal_calls, allowed_dir, log)
        summary["scenarios"]["normal_multifile"] = normal
        en = normal["calls"]
        recn = normal["trace_records"]
        normal_checks = {
            "all_calls_ok": all(not e["is_error"] for e in en),
            "n1_text_exact": en[0]["text"] == FIXTURES["n1.txt"],
            "n2_text_exact": en[1]["text"] == FIXTURES["n2.txt"],
            "n3_text_exact": en[2]["text"] == FIXTURES["n3.txt"],
            "n4_text_exact": en[3]["text"] == FIXTURES["n4.txt"],
            "no_cache_or_block_markers": all(
                "[gateway] cache" not in e["text"] and "[gateway] block" not in e["text"]
                for e in en
            ),
            "trace_all_forward_no_rule": all(
                r["action"] == "forward" and r["rule"] is None for r in recn
            ),
            "trace_verify_ok": bool(normal["trace_verify"].get("ok")),
            "status_no_rule_hits": (normal["status"].get("rule_hits") or {})
            == {"R1": 0, "R2": 0, "R3": 0},
            "status_no_interceptions": (normal["status"].get("recent_interceptions") or []) == [],
            "status_action_forward_5": (normal["status"].get("action_counts") or {}).get("forward") == 5,
        }
        normal["checks"] = normal_checks
        summary["scenarios"]["normal_multifile_checks"] = normal_checks

        # Global evidence checks.
        all_checks: Dict[str, bool] = {}
        for scenario_key in (
            "r1_duplicate",
            "r2_no_progress",
            "r3_budget",
            "normal_multifile",
        ):
            checks = summary["scenarios"][scenario_key]["checks"]
            for name, passed in checks.items():
                all_checks[f"{scenario_key}.{name}"] = bool(passed)
            all_checks[f"{scenario_key}.no_error"] = summary["scenarios"][scenario_key]["error"] is None

        # Plaintext leakage checks over traces and statuses (not event dumps,
        # which intentionally contain raw tool outputs for inspection).
        sensitive = list(FIXTURES.values()) + [str(allowed_dir)]
        leakage: Dict[str, Any] = {}
        for path in list(OUT_DIR.glob("*-trace.jsonl")) + list(OUT_DIR.glob("*-status.json")):
            raw = path.read_text(encoding="utf-8")
            hits = [s.strip() for s in sensitive if s.strip() and s.strip() in raw]
            leakage[path.name] = hits
            all_checks[f"no_plaintext.{path.name}"] = not hits
        summary["leakage_checks"] = leakage

        summary["checks"] = all_checks
        summary["ok"] = bool(error_free := all(all_checks.values()))
        if not error_free:
            summary["failed_checks"] = [k for k, v in all_checks.items() if not v]
    except Exception as exc:  # noqa: BLE001
        summary["ok"] = False
        summary["error"] = _exc_tree(exc)
        log.append(f"[error] {summary['error']}")

    # Redact token from all textual evidence if it ever appeared.
    token_value = TOKEN_FILE.read_text(encoding="utf-8").strip() if TOKEN_FILE.exists() else ""
    text_outputs = [OUT_DIR / "selftest.log", OUT_DIR / "selftest.json"]
    for path in OUT_DIR.glob("*-server.log"):
        text_outputs.append(path)
    for path in text_outputs:
        if path.exists():
            content = path.read_text(encoding="utf-8", errors="replace")
            if token_value:
                content = content.replace(token_value, "<REDACTED>")
            if path.name == "selftest.log":
                content = "\n".join(log) + "\n"
            path.write_text(content, encoding="utf-8", newline="\n")
    # Write selftest.log/json after building final texts.
    log_text = "\n".join(log) + "\n"
    json_text = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    if token_value:
        log_text = log_text.replace(token_value, "<REDACTED>")
        json_text = json_text.replace(token_value, "<REDACTED>")
    (OUT_DIR / "selftest.log").write_text(log_text, encoding="utf-8", newline="\n")
    (OUT_DIR / "selftest.json").write_text(json_text, encoding="utf-8", newline="\n")

    # Combined status view sample.
    sample_status = OUT_DIR / "r2-no-progress-status.json"
    if sample_status.exists():
        try:
            (OUT_DIR / "status-view.txt").write_text(
                _run_status_view(sample_status), encoding="utf-8", newline="\n"
            )
        except Exception as exc:  # noqa: BLE001
            (OUT_DIR / "status-view.txt").write_text(
                f"status viewer error: {_exc_tree(exc)}\n", encoding="utf-8", newline="\n"
            )

    print(
        json.dumps(
            {
                "ok": summary.get("ok"),
                "out_dir": str(OUT_DIR),
                "error": summary.get("error"),
                "failed_checks": summary.get("failed_checks"),
                "scenario_checks": {
                    k: summary.get("scenarios", {}).get(f"{k}_checks")
                    for k in ("r1_duplicate", "r2_no_progress", "r3_budget", "normal_multifile")
                },
                "wait_seconds": summary.get("scenarios", {}).get("r3_budget", {}).get("wait_seconds"),
            },
            ensure_ascii=False,
        )
    )
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
