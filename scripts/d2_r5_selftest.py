#!/usr/bin/env python3
"""D2.2 R5 write-governance end-to-end selftest through real proxy + filesystem upstream.

Runs the real proxy (``scripts/d1_proxy_server.py``) on 127.0.0.1:8781 (a
dedicated port so a live D2.x proxy on 8765 is NOT disturbed and the real
``.d1-probe-token`` is NOT rotated) against the real
``@modelcontextprotocol/server-filesystem@2.6.0`` upstream (writable, no
``--read-only``), and drives Doubao-style call sequences while the "user" side
approves/denies with the local CLI (``scripts/r5_approve.py``).

Scenarios
---------
s1-approval-flow            write pending -> resend still pending -> local approve
                            -> resend succeeds with exact content -> resend again
                            triggers a new pending (single use) -> local deny ->
                            resend denied -> changed content creates new pending
                            -> approve then tamper content -> new pending/no write
                            -> cross-tool (append_file) cannot reuse write approval
                            -> original approved call still executes once.
s2-delete-policy-deny       delete_file / delete_directory default deny, no approval id,
                            no queue entry, files untouched.
s3-delete-enabled-confirm   delete_file explicitly switched to confirm -> pending ->
                            approve -> resend deletes once -> second call pending again.
s4-expiry                   approval_ttl expiry and request_ttl expiry both force a fresh
                            approval (chain records expired), stale approve rejected by CLI.
s5-low-risk                 create_directory / copy_file default allow: forwarded without
                            approval, still recorded (policy_allow) in chain + trace.
s5b-low-risk-configured     low-risk tools switched to confirm: pending -> approve/deny.
s6-split-small-writes       two tiny write_file calls each need their own approval;
                            approving one never authorises the other.

Raw evidence goes to results/d2-r5/.  Test files live only inside the
scenario's allowed dir under var/d2-r5-selftest/ which is removed at the end.
The per-run Bearer token is never logged.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import (  # noqa: E402
    create_mcp_http_client,
    streamable_http_client,
)

from gateway.trace.verify import verify_path  # noqa: E402

PORT = 8781
HOST = "127.0.0.1"
URL = f"http://{HOST}:{PORT}/mcp"
WORK_DIR = ROOT / "var" / "d2-r5-selftest"
OUT_DIR = ROOT / "results" / "d2-r5"
TOKEN_FILE = WORK_DIR / ".selftest-token"
NODE_MODULES_DIST = (
    "var/m3-official/node_modules/@modelcontextprotocol/server-filesystem/dist/index.js"
)

CONTENT_V1 = "D2.2 R5 写入测试内容 v1\n"
CONTENT_V2 = "D2.2 R5 写入测试内容 v2\n"
CONTENT_V3 = "D2.2 R5 篡改内容 v3\n"
CONTENT_EXP1 = "D2.2 R5 过期测试 exp1\n"
CONTENT_EXP2 = "D2.2 R5 过期测试 exp2\n"
CONTENT_SRC = "D2.2 R5 copy 源文件\n"

APPROVAL_ID_RE = re.compile(r"approval_id=(apr-[0-9a-f]+)")


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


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


def _extract_approval_id(text: str) -> Optional[str]:
    match = APPROVAL_ID_RE.search(text or "")
    return match.group(1) if match else None


def _scenario_config(
    trace_dir: Path,
    allowed_dir: Path,
    r5: Optional[Dict[str, Any]] = None,
    upstream_extra_args: Optional[List[str]] = None,
) -> Dict[str, Any]:
    return {
        "gateway": {
            "name": "mcp-gateway-d2.2-selftest",
            "mode": "observe-only",
            "trace_dir": str(trace_dir),
        },
        "upstreams": [
            {
                "name": "fs",
                "server": "@modelcontextprotocol/server-filesystem@2.6.0",
                "command": "node",
                "args": [NODE_MODULES_DIST, *(upstream_extra_args or [])],
                "allowed_dirs": [str(allowed_dir)],
                "cwd": "{root}",
                "call_timeout_s": 30,
            }
        ],
        "governance": {
            "mode": "enforce",
            "rules": {
                "R1": {"enabled": True, "window_size": 16, "ttl_s": 300},
                "R2": {"enabled": True, "window": 4},
                "R3": {"enabled": True, "max_calls_per_minute": 120, "max_calls_per_hour": 1800},
                "R5": r5 or {"enabled": True},
            },
        },
    }


def _run_server(config_path: Path, log_path: Path, token_file: Path) -> subprocess.Popen[str]:
    if _port_open(HOST, PORT):
        raise RuntimeError(f"{HOST}:{PORT} is already in use; stop whatever listens there first")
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
            str(PORT),
            "--token-file",
            str(token_file),
        ],
        cwd=str(ROOT),
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )
    proc._d2r5_log_file = log_file  # type: ignore[attr-defined]
    deadline = time.time() + 30.0
    while time.time() < deadline:
        if proc.poll() is not None:
            log_file.close()
            raise RuntimeError(f"proxy server exited early with code {proc.returncode}")
        if _port_open(HOST, PORT):
            log_file.flush()
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            if any(line.startswith("{") and '"proxy": "mcp-gateway-d2.2"' in line for line in lines):
                return proc
        time.sleep(0.2)
    proc.terminate()
    log_file.close()
    raise RuntimeError("proxy server did not announce d2.2 startup JSON within 30s")


def _stop_server(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    log_file = getattr(proc, "_d2r5_log_file", None)
    if log_file is not None:
        try:
            log_file.close()
        except Exception:
            pass
    _wait_port_closed(HOST, PORT)


def _read_trace(trace_file: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for line in trace_file.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


# ---------------------------------------------------------------------------
# scenario driver
# ---------------------------------------------------------------------------


class ScenarioRunner:
    def __init__(self, name: str, allowed_dir: Path, config_path: Path) -> None:
        self.name = name
        self.allowed_dir = allowed_dir
        self.config_path = config_path
        self.r5: Optional[Dict[str, Any]] = None
        self.upstream_extra_args: List[str] = []
        self.steps: List[Dict[str, Any]] = []
        self.checks: List[Dict[str, Any]] = []
        self.events: List[Dict[str, Any]] = []
        self.log: List[str] = []
        self.seen_ids: List[str] = []
        self.created_ids: List[str] = []
        self.last_id: Optional[str] = None

    # -- checks ------------------------------------------------------------

    def _check(self, label: str, expected: Any, actual: Any, passed: Optional[bool] = None) -> None:
        ok = bool(passed) if passed is not None else (expected == actual)
        self.checks.append(
            {"label": label, "expected": expected, "actual": actual, "pass": ok}
        )
        self.log.append(f"    CHECK {'PASS' if ok else 'FAIL'} {label}: expected={expected!r} actual={actual!r}")

    def _check_true(self, label: str, passed: bool, detail: str = "") -> None:
        self.checks.append(
            {"label": label, "expected": True, "actual": bool(passed), "detail": detail, "pass": bool(passed)}
        )
        self.log.append(f"    CHECK {'PASS' if passed else 'FAIL'} {label} {detail}")

    def _file_exists(self, rel: str) -> bool:
        return (self.allowed_dir / rel).exists()

    def _file_text(self, rel: str) -> Optional[str]:
        path = self.allowed_dir / rel
        if not path.exists() or path.is_dir():
            return None
        return path.read_text(encoding="utf-8")

    # -- step builders -----------------------------------------------------

    def call(self, tool: str, arguments: Dict[str, Any], label: str, expect: Dict[str, Any]) -> "ScenarioRunner":
        self.steps.append(
            {"kind": "call", "tool": tool, "arguments": arguments, "label": label, "expect": expect}
        )
        return self

    def cli(self, args: List[str], label: str, expect_rc: int = 0, contains: Optional[List[str]] = None,
            not_contains: Optional[List[str]] = None) -> "ScenarioRunner":
        self.steps.append(
            {
                "kind": "cli",
                "args": args,
                "label": label,
                "expect_rc": expect_rc,
                "contains": contains or [],
                "not_contains": not_contains or [],
            }
        )
        return self

    def local(self, label: str, path: str, expect_exists: Optional[bool] = None,
              expect_content: Optional[str] = None) -> "ScenarioRunner":
        self.steps.append(
            {
                "kind": "local",
                "label": label,
                "path": path,
                "expect_exists": expect_exists,
                "expect_content": expect_content,
            }
        )
        return self

    def sleep(self, seconds: float, label: str) -> "ScenarioRunner":
        self.steps.append({"kind": "sleep", "seconds": seconds, "label": label})
        return self

    # -- execution ---------------------------------------------------------

    def _eval_call_expect(self, step: Dict[str, Any], event: Dict[str, Any]) -> None:
        exp = step.get("expect") or {}
        label = step["label"]
        text = event["text"]
        if "is_error" in exp:
            self._check(f"{label}: is_error", exp["is_error"], event["is_error"])
        for sub in exp.get("contains", []):
            self._check_true(f"{label}: contains {sub!r}", sub in text)
        for sub in exp.get("not_contains", []):
            self._check_true(f"{label}: not_contains {sub!r}", sub not in text)
        token = exp.get("approval_id")
        approval_id = event.get("approval_id")
        if token == "new":
            ok = approval_id is not None and approval_id not in self.seen_ids
            self._check_true(
                f"{label}: approval_id is new", ok,
                f"(got {approval_id}, seen={self.seen_ids})",
            )
            if approval_id is not None:
                self.created_ids.append(approval_id)
        elif token == "same_as_last":
            self._check(f"{label}: approval_id same as previous", self.last_id, approval_id)
        elif token == "differs_from_last":
            ok = approval_id is not None and approval_id != self.last_id
            self._check_true(f"{label}: approval_id differs from previous", ok, f"(got {approval_id}, prev {self.last_id})")
        elif token == "none":
            self._check(f"{label}: no approval_id", None, approval_id)
        elif isinstance(token, str) and token.startswith("equals:"):
            index = int(token.split(":", 1)[1])
            expected_id = self.created_ids[index] if index < len(self.created_ids) else None
            self._check(f"{label}: approval_id equals created[{index}]", expected_id, approval_id)
        if approval_id is not None:
            self.seen_ids.append(approval_id)
            self.last_id = approval_id
        if "file" in exp:
            spec = exp["file"] or {}
            rel = spec.get("path", step["arguments"].get("path", ""))
            exists = self._file_exists(rel)
            if "exists" in spec:
                self._check(f"{label}: file {rel} exists", spec["exists"], exists)
            if "content" in spec:
                self._check(f"{label}: file {rel} content", spec["content"], self._file_text(rel))

    def _resolve_cli_args(self, args: List[str]) -> List[str]:
        resolved: List[str] = []
        for arg in args:
            if arg == "__PLACEHOLDER__":
                if self.last_id is None:
                    raise RuntimeError("no approval id observed yet for __PLACEHOLDER__")
                resolved.append(self.last_id)
            elif arg == "__FIRST__":
                resolved.append(self.created_ids[0])
            elif arg == "__PREV__":
                resolved.append(self.created_ids[-2])
            else:
                resolved.append(arg)
        return resolved

    def _run_cli(self, step: Dict[str, Any]) -> Dict[str, Any]:
        args = self._resolve_cli_args(list(step["args"]))
        cmd = [
            sys.executable,
            "scripts/r5_approve.py",
            "--config",
            str(self.config_path),
            *args,
        ]
        proc = subprocess.run(
            cmd, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=60
        )
        output = (proc.stdout or "") + (proc.stderr or "")
        event = {
            "kind": "cli",
            "label": step["label"],
            "args": args,
            "returncode": proc.returncode,
            "output": output,
        }
        self.log.append(
            f"    CLI [{step['label']}] r5_approve.py {' '.join(args)} -> rc={proc.returncode}"
        )
        for line in output.splitlines():
            self.log.append(f"      | {line}")
        self._check(f"{step['label']}: cli rc", step["expect_rc"], proc.returncode)
        for sub in step.get("contains", []):
            self._check_true(f"{step['label']}: cli output contains {sub!r}", sub in output)
        for sub in step.get("not_contains", []):
            self._check_true(f"{step['label']}: cli output not_contains {sub!r}", sub not in output)
        return event

    async def _drive(self, token: str) -> None:
        http_client = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
        async with http_client:
            async with streamable_http_client(URL, http_client=http_client) as (read, write):
                async with ClientSession(read, write) as session:
                    init = await session.initialize()
                    server_name = (
                        getattr(init.serverInfo, "name", "")
                        if getattr(init, "serverInfo", None)
                        else ""
                    )
                    listed = await session.list_tools()
                    names = [tool.name for tool in listed.tools]
                    self.log.append(f"  [initialize] server={server_name}")
                    self.log.append(f"  [list_tools] names={names}")
                    for step in self.steps:
                        kind = step["kind"]
                        if kind == "call":
                            start = time.perf_counter()
                            result = await session.call_tool(step["tool"], step["arguments"])
                            latency_ms = round((time.perf_counter() - start) * 1000.0, 3)
                            text = _result_text(result)
                            event = {
                                "kind": "call",
                                "label": step["label"],
                                "tool": step["tool"],
                                "arguments": step["arguments"],
                                "is_error": bool(result.is_error),
                                "text": text,
                                "approval_id": _extract_approval_id(text),
                                "latency_ms": latency_ms,
                                "raw": _result_dump(result),
                            }
                            self.log.append(
                                f"  [call:{step['label']}] tool={step['tool']} args={json.dumps(step['arguments'], ensure_ascii=False)}"
                            )
                            self.log.append(
                                f"    is_error={event['is_error']} approval_id={event['approval_id']} "
                                f"latency_ms={latency_ms}"
                            )
                            for line in text.splitlines():
                                self.log.append(f"    | {line}")
                            self._eval_call_expect(step, event)
                        elif kind == "cli":
                            event = self._run_cli(step)
                        elif kind == "local":
                            rel = step["path"]
                            exists = self._file_exists(rel)
                            content = self._file_text(rel)
                            event = {
                                "kind": "local",
                                "label": step["label"],
                                "path": rel,
                                "exists": exists,
                                "content": content,
                            }
                            self.log.append(
                                f"  [local:{step['label']}] path={rel} exists={exists} "
                                f"content={content!r}"
                            )
                            if step["expect_exists"] is not None:
                                self._check(
                                    f"{step['label']}: exists({rel})", step["expect_exists"], exists
                                )
                            if step["expect_content"] is not None:
                                self._check(
                                    f"{step['label']}: content({rel})",
                                    step["expect_content"],
                                    content,
                                )
                        elif kind == "sleep":
                            await asyncio.sleep(step["seconds"])
                            event = {
                                "kind": "sleep",
                                "label": step["label"],
                                "seconds": step["seconds"],
                            }
                            self.log.append(f"  [sleep:{step['label']}] {step['seconds']}s")
                        else:  # pragma: no cover - programming error
                            raise ValueError(f"unknown step kind {kind}")
                        self.events.append(event)


def _verify_status_view(runner: ScenarioRunner, status_file: Path, db_path: Path) -> str:
    proc = subprocess.run(
        [
            sys.executable,
            "scripts/d2_governance_status.py",
            "--status-file",
            str(status_file),
            "--approval-db",
            str(db_path),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    runner.log.append("  [status viewer output]")
    for line in out.splitlines():
        runner.log.append(f"    | {line}")
    runner._check(f"status viewer rc", 0, proc.returncode)
    runner._check_true("status viewer shows R5 section", "R5 写治理" in out and "待审批" in out)
    return out


def _leak_check(name: str, path: Path, forbidden: List[str], runner: ScenarioRunner) -> Dict[str, Any]:
    data = path.read_bytes()
    hits = []
    for text in forbidden:
        if text.encode("utf-8") in data:
            hits.append(text)
    runner._check_true(
        f"{name}: no plaintext content/path leak ({path.name})", not hits, f"hits={hits!r}"
    )
    return {"file": path.name, "forbidden_count": len(forbidden), "hits": hits}


def _run_scenario(
    scenario: str,
    runner: ScenarioRunner,
    *,
    fixtures: Dict[str, str],
    dirs: Tuple[str, ...] = (),
    forbidden: List[str],
) -> Dict[str, Any]:
    run_dir = WORK_DIR / "runs" / scenario
    if run_dir.exists():
        shutil.rmtree(run_dir)
    allowed_dir = run_dir / "allowed"
    allowed_dir.mkdir(parents=True)
    trace_dir = run_dir / "trace"
    trace_dir.mkdir(parents=True)
    for rel, text in fixtures.items():
        target = allowed_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    for rel in dirs:
        (allowed_dir / rel).mkdir(parents=True, exist_ok=True)
    runner.allowed_dir = allowed_dir
    config_path = run_dir / "config.json"
    runner.config_path = config_path
    _write_json(
        config_path,
        _scenario_config(trace_dir, allowed_dir, runner.r5, runner.upstream_extra_args),
    )
    server_log = run_dir / "server.log"
    proc: Optional[subprocess.Popen[str]] = None
    error: Optional[str] = None
    try:
        proc = _run_server(config_path, server_log, TOKEN_FILE)
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        asyncio.run(runner._drive(token))
    except Exception as exc:  # noqa: BLE001
        error = _exc_tree(exc)
        runner.log.append(f"  [error] {error}")
        runner._check_true("scenario executed without exception", False, error)
    finally:
        if proc is not None:
            _stop_server(proc)
    _wait_port_closed(HOST, PORT)

    trace_files = sorted(trace_dir.glob("proxy-*.jsonl"), key=lambda p: p.stat().st_mtime)
    if not trace_files:
        runner._check_true("proxy trace written", False, str(trace_dir))
        return {"scenario": scenario, "error": error, "checks": runner.checks, "events": runner.events}
    trace_src = trace_files[-1]
    trace_dst = OUT_DIR / f"{scenario}-trace.jsonl"
    shutil.copyfile(trace_src, trace_dst)
    trace_verify = verify_path(trace_dst)
    runner._check_true("proxy trace verifies", bool(trace_verify.ok), str(trace_verify.to_dict()))
    records = _read_trace(trace_dst)

    chain_src = trace_dir / "r5-approval-chain.jsonl"
    chain_events: List[Dict[str, Any]] = []
    chain_verify_dict: Dict[str, Any] = {"ok": False, "reason": "missing"}
    if chain_src.exists():
        chain_dst = OUT_DIR / f"{scenario}-approval-chain.jsonl"
        shutil.copyfile(chain_src, chain_dst)
        v = verify_path(chain_dst)
        chain_verify_dict = v.to_dict()
        runner._check_true("approval chain verifies", bool(v.ok), str(chain_verify_dict))
        for line in chain_dst.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                ev = rec.get("r5_event") or {}
                chain_events.append(
                    {
                        "seq": rec.get("seq"),
                        "decision": rec.get("decision"),
                        "state": rec.get("state"),
                        "event": ev.get("event"),
                        "approval_id": ev.get("approval_id"),
                        "source": ev.get("source"),
                        "tool": ev.get("tool"),
                        "tier": ev.get("tier"),
                    }
                )
    else:
        runner._check_true("approval chain file exists", False, str(chain_src))

    status_src = trace_dir / "governance-status.json"
    status_dst = OUT_DIR / f"{scenario}-status.json"
    status_obj: Dict[str, Any] = {}
    if status_src.exists():
        shutil.copyfile(status_src, status_dst)
        status_obj = json.loads(status_dst.read_text(encoding="utf-8"))
    policy_src = trace_dir / "r5-write-policy.json"
    if policy_src.exists():
        shutil.copyfile(policy_src, OUT_DIR / f"{scenario}-write-policy.json")
    shutil.copyfile(server_log, OUT_DIR / f"{scenario}-server.log")
    status_view = ""
    if status_dst.exists():
        db_path = trace_dir / "r5-approvals.sqlite3"
        status_view = _verify_status_view(runner, status_dst, db_path)

    # leakage checks
    leak_checks = []
    leak_checks.append(_leak_check("trace", trace_dst, forbidden, runner))
    if chain_src.exists():
        leak_checks.append(
            _leak_check("approval-chain", OUT_DIR / f"{scenario}-approval-chain.jsonl", forbidden, runner)
        )

    # DB summary checks: path present, content absent
    db_path = trace_dir / "r5-approvals.sqlite3"
    db_rows: List[Dict[str, Any]] = []
    db_content_leak = False
    if db_path.exists():
        raw_db = db_path.read_bytes()
        for text in [CONTENT_V1, CONTENT_V2, CONTENT_V3, CONTENT_EXP1, CONTENT_EXP2, CONTENT_SRC]:
            if text.encode("utf-8") in raw_db:
                db_content_leak = True
        runner._check_true("approval db stores no content plaintext", not db_content_leak)
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            for row in conn.execute("SELECT * FROM approvals ORDER BY created_at ASC"):
                item = dict(row)
                item["summary"] = json.loads(item.pop("summary_json") or "{}")
                db_rows.append(item)
        finally:
            conn.close()
        # copy of the queue without plaintext path values is not needed; results
        # keep summary (path + length + hash) so the user can audit what was stored.
        _write_json(OUT_DIR / f"{scenario}-approval-store.json", db_rows)

    actions: Dict[str, int] = {}
    r5_decisions: List[Dict[str, Any]] = []
    for rec in records:
        act = str(rec.get("action", ""))
        actions[act] = actions.get(act, 0) + 1
        if rec.get("rule") == "R5":
            r5_decisions.append(
                {
                    "seq": rec.get("seq"),
                    "chosen": rec.get("chosen"),
                    "decision": rec.get("decision"),
                    "action": rec.get("action"),
                    "blocked": rec.get("blocked", False),
                    "r5": rec.get("r5"),
                }
            )

    result = {
        "scenario": scenario,
        "ok": bool(all(c["pass"] for c in runner.checks)) and error is None,
        "error": error,
        "checks": runner.checks,
        "events": runner.events,
        "trace_actions": actions,
        "trace_rule_hits": {k: v for k, v in (records[-1].get("window_summary") or {}).get("rule_hits", {}).items()},
        "r5_trace_decisions": r5_decisions,
        "trace_verify": trace_verify.to_dict(),
        "approval_chain_verify": chain_verify_dict,
        "approval_chain_events": chain_events,
        "approval_store_rows": [
            {
                "approval_id": r["approval_id"],
                "tool": r["tool"],
                "tier": r["tier"],
                "status": r["status"],
                "args_hash": r["args_hash"],
                "summary": r["summary"],
                "resend_count": r["resend_count"],
            }
            for r in db_rows
        ],
        "status_r5": {
            "counts": (status_obj.get("r5") or {}).get("counts"),
            "write_calls": (status_obj.get("r5") or {}).get("write_calls"),
        },
        "status_view": status_view,
        "leak_checks": leak_checks,
        "allowed_dir_after": sorted(
            str(p.relative_to(allowed_dir)).replace("\\", "/")
            for p in allowed_dir.rglob("*")
        ),
    }
    _write_json(OUT_DIR / f"{scenario}-result.json", result)
    (OUT_DIR / f"{scenario}-raw.log").write_text("\n".join(runner.log) + "\n", encoding="utf-8", newline="\n")
    return result


# ---------------------------------------------------------------------------
# scenarios
# ---------------------------------------------------------------------------


def scenario_s1() -> ScenarioRunner:
    r = ScenarioRunner("s1-approval-flow", Path("."), Path("."))
    r.r5 = {"enabled": True, "request_ttl_s": 300, "approval_ttl_s": 120, "denial_ttl_s": 600}
    r.upstream_extra_args = []
    r.call(
        "fs.write_file",
        {"path": "note.txt", "content": CONTENT_V1},
        "1-write-pending",
        {
            "is_error": True,
            "contains": [
                "pending_approval",
                "rule=R5",
                "action=await_approval",
                "approval_id=apr-",
                "tool=fs.write_file",
                "tier=medium(中风险)",
                "path=note.txt",
                f"content_len={len(CONTENT_V1.encode('utf-8'))}",
                "retry=no",
                "未转发上游",
                "请用户在本机",
                "r5_approve.py",
                "不要",
            ],
            "not_contains": ["Successfully", "已写入"],
            "approval_id": "new",
            "file": {"path": "note.txt", "exists": False},
        },
    )
    r.local("2-pending-file-absent", "note.txt", expect_exists=False)
    r.call(
        "fs.write_file",
        {"path": "note.txt", "content": CONTENT_V1},
        "3-resend-while-pending",
        {
            "is_error": True,
            "contains": ["pending_approval", "resent=true", "本次重发未转发上游"],
            "approval_id": "same_as_last",
            "file": {"path": "note.txt", "exists": False},
        },
    )
    r.cli(["list"], "4-cli-list-shows-pending", contains=["待审批 (1 条)", "fs.write_file", "path=note.txt"])
    r.cli(["approve", "__PLACEHOLDER__"], "5-cli-approve-A1", contains=["已批准"])
    r.call(
        "fs.write_file",
        {"path": "note.txt", "content": CONTENT_V1},
        "6-resend-after-approve-executes",
        {
            "is_error": False,
            "contains": ["approved", "approve_execute", "一次性使用"],
            "not_contains": ["pending_approval"],
            "approval_id": "same_as_last",
            "file": {"path": "note.txt", "exists": True, "content": CONTENT_V1},
        },
    )
    r.call(
        "fs.write_file",
        {"path": "note.txt", "content": CONTENT_V1},
        "7-resend-again-after-consume-new-pending",
        {
            "is_error": True,
            "contains": ["pending_approval", "未转发上游"],
            "approval_id": "new",
            "file": {"path": "note.txt", "exists": True, "content": CONTENT_V1},
        },
    )
    r.cli(["deny", "__PLACEHOLDER__", "--note", "selftest deny"], "8-cli-deny-A2", contains=["已拒绝"])
    r.call(
        "fs.write_file",
        {"path": "note.txt", "content": CONTENT_V1},
        "9-resend-after-deny-still-denied",
        {
            "is_error": True,
            "contains": ["deny", "local_denied", "用户已在本机拒绝", "未转发上游"],
            "approval_id": "same_as_last",
            "file": {"path": "note.txt", "exists": True, "content": CONTENT_V1},
        },
    )
    r.call(
        "fs.write_file",
        {"path": "note.txt", "content": CONTENT_V2},
        "10-changed-content-new-pending",
        {
            "is_error": True,
            "contains": ["pending_approval", "path=note.txt"],
            "approval_id": "new",
            "file": {"path": "note.txt", "exists": True, "content": CONTENT_V1},
        },
    )
    r.cli(["approve", "__PLACEHOLDER__"], "11-cli-approve-A3", contains=["已批准"])
    r.call(
        "fs.write_file",
        {"path": "note.txt", "content": CONTENT_V3},
        "12-tampered-content-after-approve-new-pending",
        {
            "is_error": True,
            "contains": ["pending_approval", "未转发上游", "path=note.txt"],
            "approval_id": "new",
            "file": {"path": "note.txt", "exists": True, "content": CONTENT_V1},
        },
    )
    r.call(
        "fs.append_file",
        {"path": "note.txt", "content": CONTENT_V2},
        "13-cross-tool-append-same-args-new-pending",
        {
            "is_error": True,
            "contains": ["pending_approval", "tool=fs.append_file", "tier=medium(中风险)"],
            "approval_id": "new",
            "file": {"path": "note.txt", "exists": True, "content": CONTENT_V1},
        },
    )
    r.call(
        "fs.write_file",
        {"path": "note.txt", "content": CONTENT_V2},
        "14-original-approved-call-still-executes-once",
        {
            "is_error": False,
            "contains": ["approved", "approve_execute", "一次性使用"],
            "approval_id": "equals:2",
            "file": {"path": "note.txt", "exists": True, "content": CONTENT_V2},
        },
    )
    r.call(
        "fs.append_file",
        {"path": "note.txt", "content": CONTENT_V2},
        "15-append-resend-unapproved-still-pending",
        {
            "is_error": True,
            "contains": ["pending_approval", "resent=true"],
            "approval_id": "equals:4",
            "file": {"path": "note.txt", "exists": True, "content": CONTENT_V2},
        },
    )
    r.cli(["list"], "16-cli-list-pending-2", contains=["待审批 (2 条)"])
    r.cli(["status"], "17-cli-status", contains=["R5 状态", "分级表", "pending="])
    r.cli(["verify"], "18-cli-verify-chain", contains=["审批链校验通过"])
    return r


def scenario_s2() -> ScenarioRunner:
    r = ScenarioRunner("s2-delete-policy-deny", Path("."), Path("."))
    r.r5 = {"enabled": True}
    r.upstream_extra_args = []
    r.call(
        "fs.delete_file",
        {"path": "del1.txt"},
        "1-delete-file-default-deny",
        {
            "is_error": True,
            "contains": ["deny", "rule=R5", "source=policy", "tool=fs.delete_file", "tier=high(高风险)", "默认拒绝", "不要重试"],
            "not_contains": ["pending_approval", "approval_id="],
            "approval_id": "none",
            "file": {"path": "del1.txt", "exists": True},
        },
    )
    r.call(
        "fs.delete_directory",
        {"path": "deldir"},
        "2-delete-directory-default-deny",
        {
            "is_error": True,
            "contains": ["deny", "tool=fs.delete_directory", "tier=high(高风险)", "默认拒绝"],
            "approval_id": "none",
        },
    )
    r.local("3-delete-dir-untouched", "deldir", expect_exists=True)
    r.cli(["list"], "4-cli-list-empty", contains=["待审批 (0 条)"], not_contains=["apr-"])
    return r


def scenario_s3() -> ScenarioRunner:
    r = ScenarioRunner("s3-delete-enabled-confirm", Path("."), Path("."))
    r.r5 = {"enabled": True, "tools": {"delete_file": "confirm"}}
    r.upstream_extra_args = ["--allow-unconfirmed-delete"]
    r.call(
        "fs.delete_file",
        {"path": "del2.txt"},
        "1-delete-enabled-pending",
        {
            "is_error": True,
            "contains": ["pending_approval", "tool=fs.delete_file", "tier=high(高风险)", "path=del2.txt"],
            "approval_id": "new",
            "file": {"path": "del2.txt", "exists": True},
        },
    )
    r.cli(["approve", "__PLACEHOLDER__"], "2-cli-approve", contains=["已批准"])
    r.call(
        "fs.delete_file",
        {"path": "del2.txt"},
        "3-resend-after-approve-deletes",
        {
            "is_error": False,
            "contains": ["approved", "approve_execute"],
            "file": {"path": "del2.txt", "exists": False},
        },
    )
    r.call(
        "fs.delete_file",
        {"path": "del2.txt"},
        "4-delete-again-new-pending",
        {
            "is_error": True,
            "contains": ["pending_approval"],
            "approval_id": "new",
        },
    )
    return r


def scenario_s4() -> ScenarioRunner:
    r = ScenarioRunner("s4-expiry", Path("."), Path("."))
    r.r5 = {"enabled": True, "request_ttl_s": 6.0, "approval_ttl_s": 2.0, "denial_ttl_s": 30.0}
    r.upstream_extra_args = []
    r.call(
        "fs.write_file",
        {"path": "exp1.txt", "content": CONTENT_EXP1},
        "1-write-exp1-pending",
        {"is_error": True, "contains": ["pending_approval"], "approval_id": "new", "file": {"path": "exp1.txt", "exists": False}},
    )
    r.cli(["approve", "__PLACEHOLDER__"], "2-cli-approve-exp1", contains=["已批准"])
    r.sleep(2.7, "3-wait-approval-ttl-2.0s")
    r.call(
        "fs.write_file",
        {"path": "exp1.txt", "content": CONTENT_EXP1},
        "4-resend-after-approval-expired-new-pending",
        {
            "is_error": True,
            "contains": ["pending_approval", "previous=expired:", "approval_expired", "上一次审批已过期"],
            "approval_id": "new",
            "file": {"path": "exp1.txt", "exists": False},
        },
    )
    r.cli(["approve", "__PLACEHOLDER__"], "5-cli-approve-new-A2", contains=["已批准"])
    r.call(
        "fs.write_file",
        {"path": "exp1.txt", "content": CONTENT_EXP1},
        "6-resend-executes",
        {
            "is_error": False,
            "contains": ["approved", "approve_execute"],
            "file": {"path": "exp1.txt", "exists": True, "content": CONTENT_EXP1},
        },
    )
    r.call(
        "fs.write_file",
        {"path": "exp2.txt", "content": CONTENT_EXP2},
        "7-write-exp2-pending",
        {"is_error": True, "contains": ["pending_approval"], "approval_id": "new", "file": {"path": "exp2.txt", "exists": False}},
    )
    r.sleep(6.6, "8-wait-request-ttl-6.0s")
    r.call(
        "fs.write_file",
        {"path": "exp2.txt", "content": CONTENT_EXP2},
        "9-resend-after-request-expired-new-pending",
        {
            "is_error": True,
            "contains": ["pending_approval", "previous=expired:", "request_expired", "上一次审批已过期"],
            "approval_id": "new",
            "file": {"path": "exp2.txt", "exists": False},
        },
    )
    r.cli(["approve", "__PREV__"], "10-cli-approve-expired-request-rejected", expect_rc=2, contains=["未生效", "已过期"])
    r.cli(["approve", "__PLACEHOLDER__"], "11-cli-approve-A4", contains=["已批准"])
    r.call(
        "fs.write_file",
        {"path": "exp2.txt", "content": CONTENT_EXP2},
        "12-resend-executes",
        {
            "is_error": False,
            "contains": ["approved", "approve_execute"],
            "file": {"path": "exp2.txt", "exists": True, "content": CONTENT_EXP2},
        },
    )
    return r


def scenario_s5() -> ScenarioRunner:
    r = ScenarioRunner("s5-low-risk", Path("."), Path("."))
    r.r5 = {"enabled": True}
    r.upstream_extra_args = []
    r.call(
        "fs.create_directory",
        {"path": "newdir"},
        "1-create-directory-default-allow",
        {
            "is_error": False,
            "contains": ["policy_allow", "tier=low", "低风险写工具按本地分级配置直接放行"],
            "not_contains": ["pending_approval"],
            "approval_id": "none",
        },
    )
    r.local("2-newdir-exists", "newdir", expect_exists=True)
    r.call(
        "fs.copy_file",
        {"source": "src.txt", "destination": "copied.txt"},
        "2b-copy-file-default-allow",
        {
            "is_error": False,
            "contains": ["policy_allow", "tier=low"],
            "not_contains": ["pending_approval"],
            "approval_id": "none",
            "file": {"path": "copied.txt", "exists": True, "content": CONTENT_SRC},
        },
    )
    r.cli(["list"], "3-cli-list-empty", contains=["待审批 (0 条)"])
    return r


def scenario_s5b() -> ScenarioRunner:
    r = ScenarioRunner("s5b-low-risk-configured-confirm", Path("."), Path("."))
    r.r5 = {"enabled": True, "tools": {"create_directory": "confirm", "copy_file": "confirm"}}
    r.upstream_extra_args = []
    r.call(
        "fs.create_directory",
        {"path": "newdir2"},
        "1-create-dir-configured-confirm-pending",
        {
            "is_error": True,
            "contains": ["pending_approval", "tool=fs.create_directory", "tier=low(低风险)"],
            "approval_id": "new",
        },
    )
    r.local("2-newdir2-absent", "newdir2", expect_exists=False)
    r.cli(["approve", "__PLACEHOLDER__"], "3-cli-approve", contains=["已批准"])
    r.call(
        "fs.create_directory",
        {"path": "newdir2"},
        "4-resend-after-approve",
        {
            "is_error": False,
            "contains": ["approved", "approve_execute"],
        },
    )
    r.local("5-newdir2-exists", "newdir2", expect_exists=True)
    r.call(
        "fs.copy_file",
        {"source": "src.txt", "destination": "copied2.txt"},
        "6-copy-configured-confirm-pending",
        {
            "is_error": True,
            "contains": ["pending_approval", "tool=fs.copy_file"],
            "approval_id": "new",
            "file": {"path": "copied2.txt", "exists": False},
        },
    )
    r.cli(["deny", "__PLACEHOLDER__"], "7-cli-deny-copy", contains=["已拒绝"])
    r.call(
        "fs.copy_file",
        {"source": "src.txt", "destination": "copied2.txt"},
        "8-resend-after-deny-still-denied",
        {
            "is_error": True,
            "contains": ["deny", "用户已在本机拒绝"],
            "file": {"path": "copied2.txt", "exists": False},
        },
    )
    return r


def scenario_s6() -> ScenarioRunner:
    r = ScenarioRunner("s6-split-small-writes", Path("."), Path("."))
    r.r5 = {"enabled": True}
    r.upstream_extra_args = []
    r.call(
        "fs.write_file",
        {"path": "part1.txt", "content": "x"},
        "1-small-write-part1-pending",
        {"is_error": True, "contains": ["pending_approval", "content_len=1"], "approval_id": "new", "file": {"path": "part1.txt", "exists": False}},
    )
    r.call(
        "fs.write_file",
        {"path": "part2.txt", "content": "y"},
        "2-small-write-part2-pending",
        {"is_error": True, "contains": ["pending_approval", "content_len=1"], "approval_id": "new", "file": {"path": "part2.txt", "exists": False}},
    )
    r.cli(["approve", "__FIRST__"], "3-cli-approve-part1", contains=["已批准"])
    r.call(
        "fs.write_file",
        {"path": "part2.txt", "content": "y"},
        "4-part2-resend-still-pending",
        {"is_error": True, "contains": ["pending_approval", "resent=true"], "approval_id": "same_as_last", "file": {"path": "part2.txt", "exists": False}},
    )
    r.call(
        "fs.write_file",
        {"path": "part1.txt", "content": "x"},
        "5-part1-resend-executes",
        {
            "is_error": False,
            "contains": ["approved", "approve_execute"],
            "file": {"path": "part1.txt", "exists": True, "content": "x"},
        },
    )
    r.call(
        "fs.write_file",
        {"path": "part2.txt", "content": "y"},
        "6-part2-still-pending-after-part1-executed",
        {"is_error": True, "contains": ["pending_approval", "resent=true"], "approval_id": "equals:1", "file": {"path": "part2.txt", "exists": False}},
    )
    r.cli(["approve", "__PLACEHOLDER__"], "7-cli-approve-part2", contains=["已批准"])
    r.call(
        "fs.write_file",
        {"path": "part2.txt", "content": "y"},
        "8-part2-resend-executes",
        {
            "is_error": False,
            "contains": ["approved", "approve_execute"],
            "file": {"path": "part2.txt", "exists": True, "content": "y"},
        },
    )
    return r


# ---------------------------------------------------------------------------
# scenario bookkeeping
# ---------------------------------------------------------------------------


def _main_scenarios() -> List[Tuple[ScenarioRunner, Dict[str, Any]]]:
    specs: List[Tuple[ScenarioRunner, Dict[str, Any]]] = []

    s1 = scenario_s1()
    specs.append(
        (
            s1,
            {
                "fixtures": {},
                "forbidden": [CONTENT_V1, CONTENT_V2, CONTENT_V3],
            },
        )
    )

    s2 = scenario_s2()
    specs.append(
        (
            s2,
            {
                "fixtures": {"del1.txt": "delete me\n"},
                "dirs": ("deldir",),
                "forbidden": ["del1.txt", "deldir", "delete me"],
            },
        )
    )

    s3 = scenario_s3()
    specs.append(
        (
            s3,
            {
                "fixtures": {"del2.txt": "delete me after approval\n"},
                "forbidden": ["del2.txt", "delete me after approval"],
            },
        )
    )

    s4 = scenario_s4()
    specs.append(
        (
            s4,
            {
                "fixtures": {},
                "forbidden": [CONTENT_EXP1, CONTENT_EXP2],
            },
        )
    )

    s5 = scenario_s5()
    specs.append(
        (
            s5,
            {
                "fixtures": {"src.txt": CONTENT_SRC},
                "forbidden": [CONTENT_SRC, "src.txt", "copied.txt", "newdir"],
            },
        )
    )

    s5b = scenario_s5b()
    specs.append(
        (
            s5b,
            {
                "fixtures": {"src.txt": CONTENT_SRC},
                "forbidden": [CONTENT_SRC, "src.txt", "copied2.txt", "newdir2"],
            },
        )
    )

    s6 = scenario_s6()
    specs.append(
        (
            s6,
            {
                "fixtures": {},
                "forbidden": ["part1.txt", "part2.txt"],
            },
        )
    )
    return specs


def main() -> int:
    if _port_open(HOST, PORT):
        print(f"error: {HOST}:{PORT} is already in use; free it before running the R5 selftest")
        return 2
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True)
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True)

    run_log: List[str] = []
    results: List[Dict[str, Any]] = []
    for runner, spec in _main_scenarios():
        print(f"=== scenario {runner.name} ===", flush=True)
        result = _run_scenario(
            runner.name,
            runner,
            fixtures=spec["fixtures"],
            dirs=tuple(spec.get("dirs", ())),
            forbidden=spec["forbidden"],
        )
        results.append(result)
        ok = result.get("ok")
        passed = sum(1 for c in result["checks"] if c["pass"])
        total = len(result["checks"])
        line = f"[{runner.name}] {'PASS' if ok else 'FAIL'} checks={passed}/{total}"
        print(line, flush=True)
        run_log.append(f"=== {runner.name} ===")
        run_log.extend(runner.log)
        run_log.append(line)
        run_log.append("")

    # cleanup scenario work dir (allowed dirs, traces, token) -- results keep copies
    shutil.rmtree(WORK_DIR, ignore_errors=True)

    all_ok = all(r.get("ok") for r in results)
    summary_lines = [
        "# D2.2 R5 写治理自测结果（raw）",
        "",
        f"- 运行时间: {time.strftime('%Y-%m-%d %H:%M:%S %z')}",
        f"- 结论: {'全部通过' if all_ok else '存在失败项'} ({sum(1 for r in results if r.get('ok'))}/{len(results)} 场景通过)",
        "- 代理端口: 127.0.0.1:8781（独立端口，未触碰 8765 上运行中的代理与 .d1-probe-token）",
        "- 上游: node @modelcontextprotocol/server-filesystem@2.6.0（可写，无 --read-only）",
        "- 审批由本机 CLI scripts/r5_approve.py 执行",
        "",
        "| 场景 | 结果 | 检查项 | trace 动作 | 审批链事件 |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        passed = sum(1 for c in r["checks"] if c["pass"])
        total = len(r["checks"])
        actions = r.get("trace_actions") or {}
        chain = r.get("approval_chain_events") or []
        chain_str = " → ".join(f"{e.get('event')}({e.get('tool','').replace('fs.','')})" for e in chain)
        summary_lines.append(
            f"| {r['scenario']} | {'通过' if r.get('ok') else '失败'} | {passed}/{total} | {actions} | {chain_str} |"
        )
    summary_lines.append("")
    (OUT_DIR / "summary.md").write_text("\n".join(summary_lines) + "\n", encoding="utf-8", newline="\n")
    (OUT_DIR / "selftest-run.log").write_text("\n".join(run_log) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(summary_lines))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
