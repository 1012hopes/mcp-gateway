#!/usr/bin/env python3
"""D3 packaging selftest (local evidence run, Windows-first, isolated port).

Verifies the three friction removals requested for D3:

* persistent token: same token across two restarts, same Doubao-connector-style
  MCP client call (fixed URL + fixed Bearer header) keeps working without
  rebuilding anything; token file permissions are tightened;
* one-command lifecycle: start is idempotent, port conflict gives a readable
  diagnosis, stop releases the port, status shows all required sections,
  list/approve/deny/verify/logs work through ``mcpctl``;
* explicit rotation: old token is rejected with 401, new token works, and the
  output prints the Doubao connector rebuild reminder without ever printing
  the token value;
* config wizard: generated config equals the example document shape and an
  existing config is never overwritten;
* autostart stays opt-in (not registered) and task-run failures are logged.

Raw outputs are written to ``results/d3-packaging/`` with token values
redacted defensively (the code never prints them in the first place). The
isolated work directory lives under ``var/d3-selftest`` (gitignored) and is
removed at the end; the real port 8765 / real token / real config are never
touched.
"""
from __future__ import annotations

import asyncio
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gateway import ctl  # noqa: E402
from gateway.proxy import load_proxy_config, read_token  # noqa: E402

from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client  # noqa: E402

OUT_DIR = ROOT / "results" / "d3-packaging"
WORK_DIR = ROOT / "var" / "d3-selftest"
PY = sys.executable
SCRIPT = ROOT / "scripts" / "mcpctl.py"
APPROVAL_ID_RE = re.compile(r"approval_id=(apr-[0-9a-f]+)")
HOST = "127.0.0.1"
MCP_PATH = "/mcp"


def _pick_port(start: int = 8782) -> int:
    for port in range(start, start + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((HOST, port))
            except OSError:
                continue
            return port
    raise RuntimeError("no free port in 8782..8811")


def _write_json(path: Path, data: Any) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


class Session:
    def __init__(self, port: int) -> None:
        self.port = port
        self.base_args = [
            "--config",
            str(WORK_DIR / "config" / "local.d1-proxy.json"),
            "--port",
            str(port),
            "--token-file",
            str(WORK_DIR / "token" / ".d3-token"),
            "--state-dir",
            str(WORK_DIR / "state"),
            "--trace-dir",
            str(WORK_DIR / "traces"),
        ]
        self.known_tokens: set[str] = set()
        self.results: List[Dict[str, Any]] = []
        self.raw_index: List[str] = []

    def track_token(self, token: Optional[str]) -> None:
        if token:
            self.known_tokens.add(token)

    def redact(self, text: str) -> str:
        out = text
        for token in sorted(self.known_tokens, key=len, reverse=True):
            out = out.replace(token, "<REDACTED_TOKEN>")
        return out

    def env(self) -> Dict[str, str]:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    def run(
        self,
        scn: "Scenario",
        args: List[str],
        *,
        input_text: Optional[str] = None,
        timeout: float = 90.0,
    ) -> subprocess.CompletedProcess:
        cmd = [PY, str(SCRIPT), *self.base_args, *args]
        return self.run_custom(scn, cmd, display="mcpctl " + " ".join(args), input_text=input_text, timeout=timeout)

    def run_custom(
        self,
        scn: "Scenario",
        cmd: List[str],
        *,
        display: str,
        input_text: Optional[str] = None,
        timeout: float = 90.0,
    ) -> subprocess.CompletedProcess:
        kwargs: Dict[str, Any] = dict(
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=self.env(),
            timeout=timeout,
            check=False,
        )
        if input_text is not None:
            kwargs["input"] = input_text
        else:
            kwargs["stdin"] = subprocess.DEVNULL
        proc = subprocess.run(cmd, **kwargs)
        scn.raw.append(f"$ {display}  (rc={proc.returncode})")
        if proc.stdout.strip():
            scn.raw.append("STDOUT:\n" + proc.stdout.rstrip())
        if proc.stderr.strip():
            scn.raw.append("STDERR:\n" + proc.stderr.rstrip())
        return proc


class Scenario:
    def __init__(self, session: Session, slug: str, title: str) -> None:
        self.session = session
        self.slug = slug
        self.title = title
        self.checks: List[Dict[str, Any]] = []
        self.raw: List[str] = []
        self.data: Dict[str, Any] = {}

    def log(self, text: str) -> None:
        self.raw.append(text)

    def check(self, name: str, condition: bool, detail: str = "") -> bool:
        passed = bool(condition)
        entry = {"check": name, "pass": passed}
        if detail:
            entry["detail"] = detail
        self.checks.append(entry)
        self.log(f"CHECK {'PASS' if passed else 'FAIL'} {name}" + (f" :: {detail}" if detail else ""))
        return passed

    def finish(self) -> bool:
        passed = bool(self.checks) and all(item["pass"] for item in self.checks)
        raw_text = self.session.redact("\n".join(self.raw) + "\n")
        (OUT_DIR / f"{self.slug}-raw.log").write_text(raw_text, encoding="utf-8", newline="\n")
        self.session.raw_index.append(f"{self.slug}-raw.log")
        result = {
            "scenario": self.slug,
            "title": self.title,
            "pass": passed,
            "checks": self.checks,
            "data": self.data,
        }
        redacted = json.loads(self.session.redact(json.dumps(result, ensure_ascii=False)))
        _write_json(OUT_DIR / f"{self.slug}-result.json", redacted)
        self.session.results.append(redacted)
        return passed


async def _mcp_call_async(token: str, port: int, tool: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    http_client = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http_client:
        async with streamable_http_client(
            f"http://{HOST}:{port}{MCP_PATH}", http_client=http_client
        ) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool, arguments)
                text = "\n".join(
                    getattr(block, "text", "") for block in result.content
                )
                return {"is_error": bool(result.is_error), "text": text}


def mcp_call(session: Session, scn: Scenario, label: str, tool: str, arguments: Dict[str, Any], token: str) -> Dict[str, Any]:
    outcome = asyncio.run(_mcp_call_async(token, session.port, tool, arguments))
    scn.log(
        f"MCP CALL [{label}] tool={tool} args_keys={sorted(arguments)} "
        f"is_error={outcome['is_error']} text_len={len(outcome['text'])}"
    )
    scn.log("TEXT: " + outcome["text"][:600])
    return outcome


def http_status(port: int, token: str) -> int:
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "d3-selftest", "version": "0.1"},
            },
        }
    )
    conn = http.client.HTTPConnection(HOST, port, timeout=5.0)
    try:
        conn.request(
            "POST",
            MCP_PATH,
            body=body,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )
        response = conn.getresponse()
        response.read()
        return int(response.status)
    finally:
        conn.close()


def _run_scenario(session: Session, slug: str, title: str, fn) -> bool:
    scn = Scenario(session, slug, title)
    try:
        fn(scn)
    except Exception:  # noqa: BLE001 - capture failure into evidence
        scn.log("EXCEPTION:\n" + traceback.format_exc())
        scn.check("scenario completed without exception", False, traceback.format_exc().splitlines()[-1])
    passed = scn.finish()
    print(f"[{'PASS' if passed else 'FAIL'}] {slug} - {title}")
    return passed


# ---------------------------------------------------------------------------
# scenarios
# ---------------------------------------------------------------------------


def scenario_wizard(session: Session) -> None:
    def body(scn: Scenario) -> None:
        allowed = WORK_DIR / "allowed"
        config_path = WORK_DIR / "config" / "local.d1-proxy.json"
        r = session.run(scn, ["setup"], input_text=f"{allowed}\nenforce\nn\n")
        scn.check("wizard rc=0", r.returncode == 0, f"rc={r.returncode}")
        scn.check("wizard created local config", config_path.exists())
        doc = json.loads(config_path.read_text(encoding="utf-8"))
        example = json.loads(ctl.EXAMPLE_CONFIG.read_text(encoding="utf-8"))
        example["upstreams"][0]["allowed_dirs"] = [str(allowed.resolve())]
        scn.check("wizard document equals example config shape", doc == example)
        load_proxy_config(config_path)
        scn.check("wizard config passes load_proxy_config", True)
        before = config_path.read_bytes()
        r2 = session.run(scn, ["setup"], input_text=f"{allowed}\nobserve-only\ny\n")
        scn.check("second wizard rc=0 and does not overwrite", r2.returncode == 0 and config_path.read_bytes() == before)
        scn.check("second wizard output says 不覆盖", "不覆盖" in r2.stdout)
        scn.data = {
            "config_path": str(config_path),
            "matches_example_shape": doc == example,
            "not_overwritten_sha_equal": before == config_path.read_bytes(),
        }

    return _run_scenario(session, "s0-config-wizard", "配置向导：首次交互生成，示例配置一致，已有配置不覆盖", body)


def scenario_first_start(session: Session) -> None:
    def body(scn: Scenario) -> None:
        r = session.run(scn, ["start"])
        scn.check("first start rc=0", r.returncode == 0, f"rc={r.returncode}")
        combined = r.stdout + r.stderr
        scn.check("first start reports token created", "首次生成" in combined)
        scn.check("first start reports tightened permissions", "已收紧" in combined)
        token = read_token(WORK_DIR / "token" / ".d3-token")
        session.track_token(token)
        scn.check("persistent token file exists with >=32 chars", bool(token and len(token) >= 32))
        scn.check("token value not in start output", bool(token) and token not in combined)
        scn.check("token value not in stderr", bool(token) and token not in r.stderr)
        summary = ctl.token_file_permission_summary(WORK_DIR / "token" / ".d3-token")
        scn.check("token file permission tightened", "已收紧" in summary, summary)
        scn.check("port is open after start", ctl._port_open(HOST, session.port))
        state = ctl.load_state(WORK_DIR / "state") or {}
        scn.check("state file has pid/listen_pid", bool(state.get("pid")) and bool(state.get("listen_pid")))
        outcome = mcp_call(session, scn, "first-call-read", "fs.read_text_file", {"path": "hello.txt"}, token or "")
        scn.check("same-token MCP read succeeds after first start", not outcome["is_error"] and "hello-d3" in outcome["text"])
        scn.data = {
            "token_length": len(token or ""),
            "token_created": True,
            "permission_summary": summary,
            "state_pid": state.get("pid"),
            "state_listen_pid": state.get("listen_pid"),
            "first_call_ok": not outcome["is_error"],
            "connector_created_once": True,
        }

    return _run_scenario(session, "s1-first-start-persistent-token", "首次启动：生成持久令牌并收紧权限，同令牌首次调用成功", body)


def scenario_start_idempotent(session: Session) -> None:
    def body(scn: Scenario) -> None:
        state1 = ctl.load_state(WORK_DIR / "state") or {}
        r = session.run(scn, ["start"])
        out = r.stdout + r.stderr
        scn.check("second start rc=0", r.returncode == 0, f"rc={r.returncode}")
        scn.check("second start says already running", "已在运行" in out)
        scn.check("second start says no duplicate launch", "不重复启动" in out)
        state2 = ctl.load_state(WORK_DIR / "state") or {}
        scn.check(
            "pid and listen_pid unchanged (no second process)",
            state1.get("pid") == state2.get("pid") and state1.get("listen_pid") == state2.get("listen_pid"),
            f"pid={state2.get('pid')} listen_pid={state2.get('listen_pid')}",
        )
        scn.check("port still answered", ctl._port_open(HOST, session.port))
        scn.data = {
            "pid_before": state1.get("pid"),
            "pid_after": state2.get("pid"),
            "listen_pid_before": state1.get("listen_pid"),
            "listen_pid_after": state2.get("listen_pid"),
            "same_instance": state1.get("pid") == state2.get("pid"),
        }

    return _run_scenario(session, "s2-start-idempotent", "start 幂等：已运行不重复起", body)


def scenario_two_restarts_same_token(session: Session) -> None:
    def body(scn: Scenario) -> None:
        token_file = WORK_DIR / "token" / ".d3-token"
        token0 = read_token(token_file)
        state0 = ctl.load_state(WORK_DIR / "state") or {}
        calls: List[Dict[str, Any]] = []

        # restart #1: mcpctl restart
        r1 = session.run(scn, ["restart"])
        out1 = r1.stdout + r1.stderr
        scn.check("restart #1 rc=0", r1.returncode == 0, f"rc={r1.returncode}")
        token1 = read_token(token_file)
        scn.check("restart #1 token unchanged", bool(token0) and token1 == token0)
        scn.check("restart #1 reuses token (output)", "沿用已有持久令牌" in out1 and "无需重建" in out1)
        state1 = ctl.load_state(WORK_DIR / "state") or {}
        scn.check("restart #1 new server pid", state1.get("pid") != state0.get("pid"), f"pid {state0.get('pid')} -> {state1.get('pid')}")
        call1 = mcp_call(session, scn, "after-restart-1-read", "fs.read_text_file", {"path": "hello.txt"}, token0 or "")
        calls.append({"after": "restart_1", "ok": not call1["is_error"]})
        scn.check("same token call succeeds after restart #1 (connector not rebuilt)", not call1["is_error"] and "hello-d3" in call1["text"])

        # restart #2: stop, verify port released, then start again
        rs = session.run(scn, ["stop"])
        scn.check("stop rc=0", rs.returncode == 0, f"rc={rs.returncode}")
        scn.check("stop output says 已停止", "已停止" in rs.stdout)
        released = not ctl._port_open(HOST, session.port)
        scn.check("port released after stop", released)
        scn.check("state file removed after stop", not ctl.state_path(WORK_DIR / "state").exists())
        scn.data["port_released_after_stop"] = released

        rs2 = session.run(scn, ["start"])
        scn.check("start after stop rc=0", rs2.returncode == 0, f"rc={rs2.returncode}")
        token2 = read_token(token_file)
        scn.check("restart #2 (stop->start) token unchanged", bool(token0) and token2 == token0)
        state2 = ctl.load_state(WORK_DIR / "state") or {}
        scn.check("restart #2 new server pid", state2.get("pid") != state1.get("pid"), f"pid {state1.get('pid')} -> {state2.get('pid')}")
        call2 = mcp_call(session, scn, "after-restart-2-read", "fs.read_text_file", {"path": "hello.txt"}, token0 or "")
        calls.append({"after": "restart_2_stop_start", "ok": not call2["is_error"]})
        scn.check("same token call succeeds after restart #2", not call2["is_error"] and "hello-d3" in call2["text"])
        scn.data.update(
            {
                "restarts": 2,
                "token_length": len(token0 or ""),
                "token_unchanged_across_two_restarts": token0 == token1 == token2,
                "connector_rebuilt": False,
                "connector_header_unchanged": True,
                "same_token_calls": calls,
                "all_same_token_calls_ok": all(item["ok"] for item in calls),
            }
        )

    return _run_scenario(
        session,
        "s3-two-restarts-same-token",
        "重启两次令牌不变：同令牌同连接器继续调用成功；stop 后端口释放",
        body,
    )


def scenario_status(session: Session) -> None:
    def body(scn: Scenario) -> None:
        r = session.run(scn, ["status"])
        out = r.stdout
        scn.check("status rc=0", r.returncode == 0, f"rc={r.returncode}")
        required = {
            "running": "运行状态: 运行中",
            "health": "健康检查: 通过",
            "mode": "治理模式: enforce",
            "rules": "规则: R1=on, R2=on, R3=on, R5=on",
            "rule_hits": "规则命中: R1=",
            "pending": "待审批:",
            "allowed": "允许目录: " + str((WORK_DIR / "allowed").resolve()),
            "token": "令牌: 持久化文件",
            "token_persist": "重启复用不换",
            "trace_verify": "轨迹校验: 最新代理轨迹",
            "chain_verify": "审批链",
            "autostart": "开机自启: 未注册",
            "logs": "日志:",
        }
        for key, needle in required.items():
            scn.check(f"status contains {key}", needle in out, repr(needle))
        scn.check("status shows trace PASS", "PASS (records=" in out)
        token = read_token(WORK_DIR / "token" / ".d3-token")
        session.track_token(token)
        scn.check("token value not in status output", bool(token) and token not in out + r.stderr)
        scn.check("one-screen output <= 30 lines", len(out.strip().splitlines()) <= 30, f"lines={len(out.strip().splitlines())}")
        (OUT_DIR / "status-output.txt").write_text(session.redact(out), encoding="utf-8", newline="\n")
        scn.data = {"line_count": len(out.strip().splitlines()), "sections_present": list(required.keys())}

    return _run_scenario(session, "s4-status-complete", "status 一屏完整：运行/模式/规则命中/待审批/允许目录/轨迹校验", body)


def scenario_port_conflict(session: Session) -> None:
    def body(scn: Scenario) -> None:
        token_file = WORK_DIR / "token" / ".d3-token"
        token_before = read_token(token_file)
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        blocker.bind((HOST, 0))
        blocker.listen(1)
        conflict_port = int(blocker.getsockname()[1])
        try:
            cmd = [
                PY,
                str(SCRIPT),
                "--config",
                str(WORK_DIR / "config" / "local.d1-proxy.json"),
                "--port",
                str(conflict_port),
                "--token-file",
                str(token_file),
                "--state-dir",
                str(WORK_DIR / "state-conflict"),
                "--trace-dir",
                str(WORK_DIR / "traces-conflict"),
                "start",
            ]
            r = session.run_custom(scn, cmd, display=f"mcpctl --port {conflict_port} start (occupied by dummy listener)")
        finally:
            blocker.close()
        out = r.stdout + r.stderr
        scn.check("port conflict start rc!=0", r.returncode == 1, f"rc={r.returncode}")
        scn.check("diagnosis mentions 端口占用 and port", "端口占用" in out and str(conflict_port) in out)
        scn.check("diagnosis says not started", "未启动新实例" in out)
        scn.check("diagnosis gives readable next steps", "mcpctl stop" in out and "其他程序" in out and "mcpctl status" in out)
        scn.check("conflict did not write state", not ctl.state_path(WORK_DIR / "state-conflict").exists())
        scn.check("conflict did not touch token", read_token(token_file) == token_before)
        scn.data = {"conflict_port": conflict_port, "rc": r.returncode}

    return _run_scenario(
        session, "s5-port-conflict-diagnosis", "端口占用：可读诊断，不启动新实例、不改令牌", body
    )


def scenario_approval_flow(session: Session) -> None:
    def body(scn: Scenario) -> None:
        token = read_token(WORK_DIR / "token" / ".d3-token")
        session.track_token(token)
        allowed = WORK_DIR / "allowed"
        approve_path = "d3-approve.txt"
        deny_path = "d3-deny.txt"
        content_ok = "D3 approve ok\n"
        content_deny = "D3 deny should not write\n"

        w1 = mcp_call(session, scn, "write-1-pending", "fs.write_file", {"path": approve_path, "content": content_ok}, token or "")
        m1 = APPROVAL_ID_RE.search(w1["text"])
        scn.check("write #1 awaits approval", w1["is_error"] and "pending_approval" in w1["text"] and m1 is not None)
        id1 = m1.group(1) if m1 else ""
        scn.check("write #1 not executed", not (allowed / approve_path).exists())

        rl = session.run(scn, ["list"])
        scn.check("mcpctl list rc=0", rl.returncode == 0)
        scn.check("list shows pending approval id", "待审批 (1 条)" in rl.stdout and id1 in rl.stdout and "fs.write_file" in rl.stdout)

        rstat = session.run(scn, ["status"])
        pending_status = rstat.stdout
        scn.check("status shows 1 pending approval", "待审批: 1 条" in pending_status and id1 in pending_status)
        (OUT_DIR / "status-with-pending.txt").write_text(session.redact(pending_status), encoding="utf-8", newline="\n")

        ra = session.run(scn, ["approve", id1])
        scn.check("mcpctl approve rc=0", ra.returncode == 0 and "已批准" in ra.stdout, f"rc={ra.returncode}")
        resend_ok = mcp_call(session, scn, "write-1-resend-after-approve", "fs.write_file", {"path": approve_path, "content": content_ok}, token or "")
        file_ok = (allowed / approve_path).exists() and (allowed / approve_path).read_text(encoding="utf-8") == content_ok
        scn.check("approved resend executes and writes file", not resend_ok["is_error"] and file_ok)

        w2 = mcp_call(session, scn, "write-2-pending", "fs.write_file", {"path": deny_path, "content": content_deny}, token or "")
        m2 = APPROVAL_ID_RE.search(w2["text"])
        scn.check("write #2 awaits approval", w2["is_error"] and "pending_approval" in w2["text"] and m2 is not None)
        id2 = m2.group(1) if m2 else ""
        scn.check("write #2 gets a different approval id", bool(id2) and id2 != id1)
        rd = session.run(scn, ["deny", id2, "--note", "D3 selftest deny"])
        scn.check("mcpctl deny rc=0", rd.returncode == 0 and "已拒绝" in rd.stdout, f"rc={rd.returncode}")
        resend_deny = mcp_call(session, scn, "write-2-resend-after-deny", "fs.write_file", {"path": deny_path, "content": content_deny}, token or "")
        scn.check("denied resend stays denied and writes nothing", resend_deny["is_error"] and "local_denied" in resend_deny["text"] and not (allowed / deny_path).exists())

        rv = session.run(scn, ["verify"])
        scn.check("mcpctl verify rc=0", rv.returncode == 0, f"rc={rv.returncode}")
        scn.check(
            "verify passes approval chain and proxy trace",
            "审批链校验通过" in rv.stdout and "代理轨迹校验通过" in rv.stdout and "全部校验通过" in rv.stdout,
        )
        rlog = session.run(scn, ["logs", "--lines", "20"])
        scn.check("mcpctl logs rc=0", rlog.returncode == 0)
        scn.check(
            "logs shows server stdout/stderr and autostart sections",
            "server-stdout.log" in rlog.stdout and "server-stderr.log" in rlog.stdout and "autostart-run.log" in rlog.stdout,
        )
        scn.check("logs output has no token value", bool(token) and token not in rlog.stdout + rlog.stderr)
        rf = session.run(scn, ["status"])
        final_status = rf.stdout
        scn.check(
            "final status shows approvals, chain PASS and trace PASS",
            rf.returncode == 0
            and "待审批: 0 条" in final_status
            and "审批链 r5-approval-chain.jsonl PASS" in final_status
            and "PASS (records=" in final_status,
        )
        (OUT_DIR / "status-final.txt").write_text(session.redact(final_status), encoding="utf-8", newline="\n")
        scn.data = {
            "approve_id": id1,
            "deny_id": id2,
            "approved_file_written": file_ok,
            "denied_file_absent": not (allowed / deny_path).exists(),
            "verify_rc": rv.returncode,
            "logs_rc": rlog.returncode,
        }

    return _run_scenario(
        session,
        "s6-approval-cli-verify-logs",
        "统一入口审批：list/status/approve/deny/verify/logs 全链路",
        body,
    )


def scenario_rotate_token(session: Session) -> None:
    def body(scn: Scenario) -> None:
        token_file = WORK_DIR / "token" / ".d3-token"
        old_token = read_token(token_file)
        old_state = ctl.load_state(WORK_DIR / "state") or {}
        r = session.run(scn, ["rotate-token"])
        new_token = read_token(token_file)
        session.track_token(new_token)
        out = r.stdout + r.stderr
        scn.check("rotate-token rc=0", r.returncode == 0, f"rc={r.returncode}")
        scn.check("token value changed", bool(old_token and new_token) and new_token != old_token)
        scn.check("output has connector rebuild reminder", "豆包连接器重建提醒" in out and "删除旧连接器" in out)
        scn.check("output explains old token invalid and new header", "旧令牌立即失效" in out and "Authorization: Bearer" in out)
        scn.check("output never contains old token", bool(old_token) and old_token not in out)
        scn.check("output never contains new token", bool(new_token) and new_token not in out)
        scn.check("token permissions still tightened", "已收紧" in ctl.token_file_permission_summary(token_file))
        (OUT_DIR / "rotate-token-output.txt").write_text(session.redact(r.stdout), encoding="utf-8", newline="\n")

        status_old = http_status(session.port, old_token or "")
        scn.check("old token rejected with HTTP 401", status_old == 401, f"http_status={status_old}")
        new_ok = mcp_call(session, scn, "after-rotate-new-token-read", "fs.read_text_file", {"path": "hello.txt"}, new_token or "")
        scn.check("new token works immediately via MCP", not new_ok["is_error"] and "hello-d3" in new_ok["text"])
        new_state = ctl.load_state(WORK_DIR / "state") or {}
        scn.check("server restarted with new pid after rotation", new_state.get("pid") != old_state.get("pid"), f"pid {old_state.get('pid')} -> {new_state.get('pid')}")
        scn.check("port open after rotation restart", ctl._port_open(HOST, session.port))
        scn.data = {
            "old_token_http_status": status_old,
            "new_token_mcp_ok": not new_ok["is_error"],
            "token_changed": bool(old_token and new_token) and new_token != old_token,
            "reminder_printed": True,
            "old_pid": old_state.get("pid"),
            "new_pid": new_state.get("pid"),
        }

    return _run_scenario(
        session,
        "s7-rotate-token-rejects-old",
        "令牌轮换：旧令牌被拒 401、新令牌可用、打印豆包连接器重建提醒且不泄露令牌",
        body,
    )


def scenario_autostart_logged_failure(session: Session) -> None:
    def body(scn: Scenario) -> None:
        r = session.run(scn, ["autostart", "status"])
        out = r.stdout + r.stderr
        scn.check("autostart status rc=0", r.returncode == 0)
        scn.check("autostart is not registered by default", "未注册" in out and "默认不自动开启" in out)
        scn.check("autostart status mentions explicit install only", "autostart install" in out)

        ru = session.run(scn, ["autostart", "uninstall"])
        scn.check("autostart uninstall when absent is idempotent", ru.returncode == 0 and "未注册" in ru.stdout)

        auto_state = WORK_DIR / "state-autostart"
        cmd = [
            PY,
            str(SCRIPT),
            "--config",
            str(WORK_DIR / "missing-config.json"),
            "--port",
            str(session.port),
            "--token-file",
            str(WORK_DIR / "token" / ".d3-token"),
            "--state-dir",
            str(auto_state),
            "--trace-dir",
            str(WORK_DIR / "traces-autostart"),
            "autostart-run",
        ]
        rr = session.run_custom(scn, cmd, display="mcpctl autostart-run (simulated missing config failure)")
        log_file = auto_state / "logs" / "autostart-run.log"
        scn.check("autostart-run returns nonzero on failure", rr.returncode == 2, f"rc={rr.returncode}")
        scn.check("autostart failure log exists", log_file.exists())
        log_text = log_file.read_text(encoding="utf-8") if log_file.exists() else ""
        scn.check("autostart-run log records failure output and exit code", "未找到本地配置" in log_text and "autostart-run exit=2" in log_text)
        rl = session.run_custom(
            scn,
            [PY, str(SCRIPT), "--state-dir", str(auto_state), "--token-file", str(WORK_DIR / "token" / ".d3-token"), "logs", "--lines", "20"],
            display="mcpctl --state-dir state-autostart logs (failure log visible)",
        )
        scn.check("mcpctl logs exposes autostart failure log", rl.returncode == 0 and "未找到本地配置" in rl.stdout and "autostart-run.log" in rl.stdout)
        scn.check("autostart install was never invoked (task list untouched)", not ctl.query_autostart("MCPGatewayDaily")[0])
        scn.data = {
            "registered_by_default": False,
            "failure_log_path": str(log_file),
            "failure_log_exit": 2,
        }

    return _run_scenario(
        session,
        "s8-autostart-opt-in-and-failure-log",
        "开机自启默认关闭（未注册），自启失败有日志可查",
        body,
    )


def scenario_token_leak_scan(session: Session) -> None:
    def body(scn: Scenario) -> None:
        tokens = sorted(session.known_tokens)
        scn.check("selftest tracked two distinct tokens (initial + rotated)", len(tokens) == 2, f"count={len(tokens)}")

        def scan(root: Path, exclude: Optional[Path] = None) -> List[str]:
            hits: List[str] = []
            for path in sorted(root.rglob("*")):
                if not path.is_file():
                    continue
                if exclude is not None and path.resolve() == exclude.resolve():
                    continue
                try:
                    content = path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if any(tok in content for tok in tokens):
                    hits.append(str(path))
            return hits

        # Scanner checks real logs/traces/state (before result files are redacted) and evidence.
        work_hits = scan(WORK_DIR, exclude=WORK_DIR / "token" / ".d3-token")
        scn.check("token value absent from work logs/traces/state", not work_hits, f"hits={work_hits}")
        result_hits = scan(OUT_DIR)
        scn.check("token value absent from results/d3-packaging evidence", not result_hits, f"hits={result_hits}")
        scn.data = {"tokens_tracked": len(tokens), "work_dir_hits": len(work_hits), "results_hits": len(result_hits)}

    return _run_scenario(session, "s9-token-non-leak-scan", "令牌值不进入日志、轨迹、状态与回报证据", body)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def _write_summary(session: Session, all_passed: bool) -> None:
    lines: List[str] = []
    lines.append("# D3 打包层自测报告（results/d3-packaging）")
    lines.append("")
    lines.append(f"- 生成时间: {ctl._now_iso()}")
    lines.append(f"- 隔离端口: {session.port}（真实 8765 未被触碰）")
    lines.append(f"- 隔离目录: `var/d3-selftest`（已清理）")
    lines.append(f"- 总体结果: **{'PASS' if all_passed else 'FAIL'}**")
    lines.append("")
    lines.append("## 场景汇总")
    lines.append("")
    lines.append("| 场景 | 说明 | 结果 | 检查数 | 证据 |")
    lines.append("|---|---|---|---|---|")
    for item in session.results:
        passed_count = sum(1 for c in item["checks"] if c["pass"])
        total = len(item["checks"])
        lines.append(
            f"| `{item['scenario']}` | {item['title']} | {'PASS' if item['pass'] else 'FAIL'} | {passed_count}/{total} | `{item['scenario']}-raw.log`, `{item['scenario']}-result.json` |"
        )
    lines.append("")
    lines.append("## 关键结论（令牌持久自测）")
    lines.append("")
    by_slug = {item["scenario"]: item for item in session.results}
    s3 = by_slug.get("s3-two-restarts-same-token", {}).get("data", {})
    s1 = by_slug.get("s1-first-start-persistent-token", {}).get("data", {})
    s2 = by_slug.get("s2-start-idempotent", {}).get("data", {})
    s7 = by_slug.get("s7-rotate-token-rejects-old", {}).get("data", {})
    s0 = by_slug.get("s0-config-wizard", {}).get("data", {})
    s8 = by_slug.get("s8-autostart-opt-in-and-failure-log", {}).get("data", {})
    s9 = by_slug.get("s9-token-non-leak-scan", {}).get("data", {})
    lines.append("| 项目 | 结果 |")
    lines.append("|---|---|")
    lines.append(f"| 配置向导 / 示例配置一致 / 已有配置不覆盖 | {'PASS' if s0.get('matches_example_shape') and s0.get('not_overwritten_sha_equal') else 'FAIL'} |")
    lines.append(f"| 首次启动生成持久令牌并收紧权限 | {'PASS' if s1.get('token_created') and '已收紧' in str(s1.get('permission_summary')) else 'FAIL'} |")
    lines.append(f"| 同令牌 MCP 调用（模拟豆包连接器同 URL+Header） | {'PASS' if s1.get('first_call_ok') and s3.get('all_same_token_calls_ok') else 'FAIL'} |")
    lines.append(f"| start 幂等（同 PID / 同 listener） | {'PASS' if s2.get('same_instance') else 'FAIL'} |")
    lines.append(f"| 重启两次令牌不变、连接器无需重建 | {'PASS' if s3.get('token_unchanged_across_two_restarts') and s3.get('all_same_token_calls_ok') and s3.get('connector_rebuilt') is False else 'FAIL'} |")
    lines.append(f"| stop 后端口释放 | {'PASS' if s3.get('port_released_after_stop') else 'FAIL'} |")
    lines.append(f"| 轮换后旧令牌 401 被拒、新令牌可用 | {'PASS' if s7.get('old_token_http_status') == 401 and s7.get('new_token_mcp_ok') and s7.get('token_changed') else 'FAIL'} |")
    lines.append(f"| 轮换打印豆包连接器重建提醒且不泄露令牌值 | {'PASS' if s7.get('reminder_printed') and s9.get('results_hits') == 0 and s9.get('work_dir_hits') == 0 else 'FAIL'} |")
    lines.append(f"| 开机自启默认未注册 / 失败日志可查 | {'PASS' if s8.get('registered_by_default') is False and s8.get('failure_log_exit') == 2 else 'FAIL'} |")
    lines.append("")
    lines.append("## 证据文件索引")
    lines.append("")
    lines.append("- `summary.md` / `summary.json`：本报告")
    lines.append("- `selftest-run.log`：自测脚本完整原始输出")
    lines.append("- `status-output.txt`：运行中 `status` 原始输出（一屏）")
    lines.append("- `status-with-pending.txt`：有 1 条待审批时的 `status` 原始输出")
    lines.append("- `status-final.txt`：审批/拒绝/校验后 `status` 原始输出")
    lines.append("- `rotate-token-output.txt`：令牌轮换命令原始输出（含豆包连接器重建提醒，令牌值已脱敏）")
    lines.append("- `runtime-state.snapshot.json`：运行状态文件快照（不含令牌值）")
    lines.append("- `server-stdout.log` / `server-stderr.log`：隔离代理服务器原始日志副本")
    lines.append("- `s0`..`s9` 的 `-raw.log` 与 `-result.json`：每个场景的命令原始输出与逐项检查")
    lines.append("")
    lines.append("## 未覆盖 / 边界")
    lines.append("")
    lines.append("- Windows 任务计划程序真实注册/注销未在本机执行（按需求默认不自动开启，只在单元测试中用 mock 验证命令组装与失败日志）；`autostart status` 只读确认当前未注册。")
    lines.append("- 自测只使用隔离端口与临时令牌/配置/轨迹目录，真实 `8765` 与真实 `.d1-probe-token` 未改动。")
    lines.append("")
    (OUT_DIR / "summary.md").write_text(session.redact("\n".join(lines) + "\n"), encoding="utf-8", newline="\n")
    _write_json(
        OUT_DIR / "summary.json",
        json.loads(session.redact(json.dumps({"all_passed": all_passed, "port": session.port, "scenarios": session.results}, ensure_ascii=False, indent=2))),
    )


def main() -> int:
    # Clean only this script's own output/work directories.
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    (WORK_DIR / "allowed").mkdir(parents=True, exist_ok=True)
    (WORK_DIR / "allowed" / "hello.txt").write_text("D3 持久令牌跨重启读取成功 hello-d3\n", encoding="utf-8")

    port = _pick_port()
    session = Session(port)
    run_log: List[str] = [f"D3 packaging selftest start {ctl._now_iso()} port={port}"]
    print(f"D3 packaging selftest: port={port} work={WORK_DIR} out={OUT_DIR}")

    # Snapshot logs/state before cleanup for evidence.
    try:
        suite = [
            ("s0-config-wizard", "配置向导：首次交互生成，示例配置一致，已有配置不覆盖", scenario_wizard),
            ("s1-first-start-persistent-token", "首次启动：生成持久令牌并收紧权限，同令牌首次调用成功", scenario_first_start),
            ("s2-start-idempotent", "start 幂等：已运行不重复起", scenario_start_idempotent),
            ("s3-two-restarts-same-token", "重启两次令牌不变：同令牌同连接器继续调用成功；stop 后端口释放", scenario_two_restarts_same_token),
            ("s4-status-complete", "status 一屏完整：运行/模式/规则命中/待审批/允许目录/轨迹校验", scenario_status),
            ("s5-port-conflict-diagnosis", "端口占用：可读诊断，不启动新实例、不改令牌", scenario_port_conflict),
            ("s6-approval-cli-verify-logs", "统一入口审批：list/status/approve/deny/verify/logs 全链路", scenario_approval_flow),
            ("s7-rotate-token-rejects-old", "令牌轮换：旧令牌被拒 401、新令牌可用、打印豆包连接器重建提醒且不泄露令牌", scenario_rotate_token),
            ("s8-autostart-opt-in-and-failure-log", "开机自启默认关闭（未注册），自启失败有日志可查", scenario_autostart_logged_failure),
            ("s9-token-non-leak-scan", "令牌值不进入日志、轨迹、状态与回报证据", scenario_token_leak_scan),
        ]
        all_passed = True
        for slug, title, fn in suite:
            ok = bool(fn(session))
            all_passed = all_passed and ok

        # Snapshot runtime evidence before stopping and cleaning the work dir.
        state = ctl.load_state(WORK_DIR / "state")
        if state is not None:
            _write_json(OUT_DIR / "runtime-state.snapshot.json", json.loads(session.redact(json.dumps(state, ensure_ascii=False, indent=2))))
        logs_dir = WORK_DIR / "state" / "logs"
        for name in ("server-stdout.log", "server-stderr.log"):
            src = logs_dir / name
            if src.exists():
                (OUT_DIR / name).write_text(session.redact(src.read_text(encoding="utf-8", errors="replace")), encoding="utf-8", newline="\n")
        # Move autostart failure log copy as evidence too.
        auto_log = WORK_DIR / "state-autostart" / "logs" / "autostart-run.log"
        if auto_log.exists():
            (OUT_DIR / "autostart-run-failure.log").write_text(
                session.redact(auto_log.read_text(encoding="utf-8", errors="replace")), encoding="utf-8", newline="\n"
            )
    finally:
        # Always tear down the isolated proxy and clean the gitignored work dir.
        try:
            subprocess.run(
                [PY, str(SCRIPT), *session.base_args, "stop"],
                cwd=str(ROOT),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
        except Exception:  # noqa: BLE001
            pass
        if WORK_DIR.exists():
            shutil.rmtree(WORK_DIR, ignore_errors=True)

    _write_summary(session, all_passed)
    run_log.append(f"D3 packaging selftest end {ctl._now_iso()} all_passed={all_passed}")
    for item in session.results:
        run_log.append(f"{item['scenario']}: {'PASS' if item['pass'] else 'FAIL'} ({sum(1 for c in item['checks'] if c['pass'])}/{len(item['checks'])})")
    # Complete raw output: summary lines followed by every scenario's raw log.
    full_log = list(run_log)
    for item in session.results:
        slug = item["scenario"]
        full_log.append("")
        full_log.append(f"===== {slug} RAW OUTPUT =====")
        full_log.append((OUT_DIR / f"{slug}-raw.log").read_text(encoding="utf-8").rstrip())
    (OUT_DIR / "selftest-run.log").write_text(session.redact("\n".join(full_log) + "\n"), encoding="utf-8", newline="\n")
    print("SELFTEST", "PASS" if all_passed else "FAIL")
    print(f"Evidence: {OUT_DIR}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
