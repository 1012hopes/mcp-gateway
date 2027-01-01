"""D6 live acceptance: the REAL Codex CLI app-server drives mcp_gateway on 8765.

What this script does (against the real ``~/.codex/config.toml`` which now has
``[mcp_servers.mcp_gateway]`` and the real ``MCP_GATEWAY_TOKEN`` env var):

1. starts the real ``codex.exe app-server --listen stdio://`` (codex-cli 0.167.0)
   and opens an ephemeral thread (read-only sandbox, never ask approval);
2. ``mcpServerStatus/list`` -> the gateway tools Codex sees (expected 18, the same
   catalogue the Doubao connector sees, previously verified in d6-codex selftest);
3. ``mcpServer/tool/call`` fs.read_text_file on the real repository README;
4. ``mcpServer/tool/call`` fs.write_file into the allowed dir -> held as R5
   pending_approval, file NOT created; the local console (127.0.0.1:8766) shows
   a pending card with client=codex; approve via the console API; resend the
   EXACT same tool call -> succeeds and the file lands;
5. ``mcpServer/tool/call`` fs.delete_file -> default denied, file stays intact.

It also records gateway traces, the approval chain (pending->approved->executed
all client=codex), daily counter deltas for the codex bucket, verify after, and
console final state. No token value is ever written to evidence files.

NOTE: the model-driven conversation (``codex exec``) could not be exercised on
this machine because the configured model providers refuse the request:
shell.wyzlab.ai -> 403 insufficient_user_quota; alternate chuanapi -> 403
insufficient balance. The app-server path below is the same binary, same
config, same rmcp Streamable-HTTP client Codex uses when a model calls an MCP
tool; evidence of the failed model attempts is kept under raw/03*.
"""
from __future__ import annotations

import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(r"E:\mcp-gateway")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from gateway.daily_metrics import (  # noqa: E402
    COUNTER_FIELDS,
    day_client_counts,
    day_counts,
    load_daily,
)

import d6_codex_selftest as base  # noqa: E402  (reuse console/trace/status helpers)

CODEX = Path(
    r"C:\Users\k'k\AppData\Roaming\npm\node_modules\@openai\codex\node_modules"
    r"\@openai\codex-win32-x64\vendor\x86_64-pc-windows-msvc\bin\codex.exe"
)
TOKEN_FILE = ROOT / ".d1-probe-token"
TRACE_DIR = ROOT / "traces" / "d1-proxy"
CHAIN_FILE = TRACE_DIR / "r5-approval-chain.jsonl"
README = ROOT / "README.md"
RESULTS = ROOT / "results" / "d6-codex-live"
RAW = RESULTS / "raw"
PROBE_DIR = ROOT / "var" / "d1-proxy-allowed"
TODAY = datetime.now().astimezone().date().isoformat()
RUN_TAG = datetime.now().strftime("%Y%m%d-%H%M%S")
PROBE = PROBE_DIR / f"d6-codex-live-{RUN_TAG}.txt"
MARKER = f"D6 codex live check {RUN_TAG}\n"
APPROVAL_RE = re.compile(r"apr-[0-9a-f]{6,32}")
EXPECTED_TOOLS = [
    "fs.append_file",
    "fs.copy_file",
    "fs.create_directory",
    "fs.delete_directory",
    "fs.delete_file",
    "fs.directory_tree",
    "fs.edit_file",
    "fs.get_file_info",
    "fs.list_allowed_directories",
    "fs.list_directory",
    "fs.list_directory_with_sizes",
    "fs.move_file",
    "fs.read_file",
    "fs.read_media_file",
    "fs.read_multiple_files",
    "fs.read_text_file",
    "fs.search_files",
    "fs.write_file",
]

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
LOG: list[str] = []
CHECKS: dict[str, bool] = {}
DETAILS: dict[str, object] = {}


def say(text: str = "") -> None:
    print(text)
    LOG.append(text)


def save_raw(name: str, text: str) -> None:
    path = RAW / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def save_json(name: str, obj: object) -> None:
    path = (RAW / name[4:]) if name.startswith("raw/") else (RESULTS / name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def check(name: str, ok: bool, detail: object = None) -> bool:
    CHECKS[name] = bool(ok)
    if detail is not None:
        DETAILS[name] = detail
    say(f"{'PASS' if ok else 'FAIL'} {name}" + (f" | {detail}" if detail is not None else ""))
    return bool(ok)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# app-server stdio client (real codex.exe, JSON-RPC over stdio, one JSON/line)
# ---------------------------------------------------------------------------


class AppServerError(RuntimeError):
    def __init__(self, method: str, error: dict):
        super().__init__(f"{method}: {error}")
        self.method = method
        self.error = error


class AppServer:
    def __init__(self, extra_env: dict[str, str]):
        env = os.environ.copy()
        env.update(extra_env)
        self.proc = subprocess.Popen(
            [str(CODEX), "app-server", "--listen", "stdio://"],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self.out_q: "queue.Queue[str | None]" = queue.Queue()
        self.stderr_lines: list[str] = []
        self.transcript: list[dict] = []
        self.server_requests: list[dict] = []
        self.notifications: list[dict] = []
        self._next_id = 0
        threading.Thread(target=self._reader, daemon=True).start()
        threading.Thread(target=self._err_reader, daemon=True).start()

    def _reader(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.out_q.put(line)
        self.out_q.put(None)

    def _err_reader(self) -> None:
        assert self.proc.stderr is not None
        for line in self.proc.stderr:
            self.stderr_lines.append(line.rstrip("\n"))

    def send(self, obj: dict) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def notify(self, method: str, params: dict | None = None) -> None:
        payload: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self.send(payload)
        self.transcript.append({"dir": "out", "type": "notification", "method": method})

    def request(self, method: str, params: dict | None = None, timeout: float = 120.0) -> dict:
        self._next_id += 1
        rid = self._next_id
        self.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        deadline = time.time() + timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise TimeoutError(f"timeout waiting for {method}")
            try:
                line = self.out_q.get(timeout=remaining)
            except queue.Empty:
                raise TimeoutError(f"timeout waiting for {method}")
            if line is None:
                raise RuntimeError("app-server stdout closed; stderr tail: " + " | ".join(self.stderr_lines[-3:]))
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("id") == rid and ("result" in msg or "error" in msg):
                if "error" in msg:
                    self.transcript.append({"dir": "in", "method": method, "error": msg["error"]})
                    raise AppServerError(method, msg["error"])
                result = msg["result"]
                summary = {"dir": "in", "method": method, "result_keys": sorted(result.keys()) if isinstance(result, dict) else "list"}
                self.transcript.append(summary)
                return result
            if "id" in msg and "method" in msg:
                # server -> client request; record it and answer benignly (none expected in this flow)
                self.server_requests.append(msg)
                self.transcript.append({"dir": "in", "type": "server_request", "method": msg.get("method")})
                self.send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "not supported by d6 live probe"}})
                continue
            if "method" in msg:
                self.notifications.append(msg)
                continue

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.proc.wait(timeout=8)
        except Exception:  # noqa: BLE001
            self.proc.kill()
            try:
                self.proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass


def tool_call_text(result: dict) -> tuple[bool, str]:
    """Extract (is_error, text) from a mcpServer/tool/call result."""
    parts: list[str] = []
    for item in result.get("content") or []:
        if isinstance(item, dict):
            text = item.get("text")
            if isinstance(text, str):
                parts.append(text)
    is_error = bool(result.get("isError"))
    return is_error, "\n".join(parts)


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    say(f"run_tag={RUN_TAG} today={TODAY}")
    say(f"probe_file={PROBE}")

    proxy_token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    check("proxy_token_present", len(proxy_token) >= 32, "length>=32 (value hidden)")
    check("probe_file_absent_before", not PROBE.exists(), PROBE.name)
    check("codex_binary_present", CODEX.is_file(), str(CODEX))

    # ---- 0. baseline ----
    rc, status_before, err_before = base.run_cli(["status"])
    save_raw("00-status-before.txt", status_before + ("\n[stderr]\n" + err_before if err_before.strip() else ""))
    check("status_before_rc0", rc == 0, f"rc={rc}")
    rc, verify_before, err_vb = base.run_cli(["verify"])
    save_raw("01-verify-before.txt", verify_before + ("\n[stderr]\n" + err_vb if err_vb.strip() else ""))
    check("verify_before_rc0", rc == 0, f"rc={rc}")

    day_before = load_daily(TRACE_DIR)
    counts_before = day_counts(day_before, TODAY)
    clients_before = day_client_counts(day_before, TODAY)
    unknown_before = dict(clients_before.get("unknown") or {f: 0 for f in COUNTER_FIELDS})
    codex_before = dict(clients_before.get("codex") or {f: 0 for f in COUNTER_FIELDS})
    queue_before = base.parse_status_queue(status_before)
    say(f"baseline codex bucket: {json.dumps({k: v for k, v in codex_before.items() if v}, ensure_ascii=False)}")

    console_token = base.get_console_token()
    check("console_token_present_from_page_meta", len(console_token) >= 24, "length>=24 (value hidden)")
    state_before = base.get_state(console_token)
    check(
        "baseline_console_matches_status_queue",
        bool(queue_before)
        and all(state_before["approvals"]["counts"].get(k) == queue_before[k] for k in queue_before),
        queue_before,
    )

    # ---- start the real Codex app-server with MCP_GATEWAY_TOKEN in its env ----
    server = AppServer({"MCP_GATEWAY_TOKEN": proxy_token})
    try:
        init = server.request(
            "initialize",
            {"clientInfo": {"name": "d6-live-acceptance", "version": "0.1"}, "capabilities": {"experimentalApi": True}},
        )
        save_json("raw/19a-appserver-initialize.json", init)
        check("appserver_initialize_ok", "codexHome" in init and "userAgent" in init, init.get("userAgent"))
        server.notify("initialized")

        started = server.request(
            "thread/start",
            {"cwd": str(ROOT), "ephemeral": True, "approvalPolicy": "never", "sandbox": "read-only"},
        )
        thread_id = started["thread"]["id"]
        save_json(
            "raw/19b-appserver-thread.json",
            {"thread_id": thread_id, "ephemeral": True, "approvalPolicy": "never", "sandbox": "read-only", "cwd": str(ROOT)},
        )
        say(f"codex app-server thread: {thread_id}")

        # ---- 1. list tools as Codex sees them (mcpServerStatus/list) ----
        status = server.request("mcpServerStatus/list", {"threadId": thread_id}, timeout=180)
        gw = next((s for s in status.get("data", []) if s.get("name") == "mcp_gateway"), None)
        others = [
            {
                "name": s.get("name"),
                "runtimeStatus": s.get("runtimeStatus"),
                "authStatus": s.get("authStatus"),
                "toolCount": len(s.get("tools") or {}),
            }
            for s in status.get("data", [])
        ]
        gw_tools = sorted((gw or {}).get("tools", {}).keys())
        save_json(
            "raw/05-list-tools.json",
            {
                "method": "mcpServerStatus/list",
                "thread_id": thread_id,
                "mcp_gateway": {
                    "runtimeStatus": (gw or {}).get("runtimeStatus"),
                    "authStatus": (gw or {}).get("authStatus"),
                    "httpOrigin": (gw or {}).get("httpOrigin"),
                    "serverInfo": (gw or {}).get("serverInfo"),
                    "toolCount": len(gw_tools),
                    "tools": gw_tools,
                },
                "expected_tools": EXPECTED_TOOLS,
                "tools_match_expected_catalogue": gw_tools == EXPECTED_TOOLS,
                "other_servers": others,
            },
        )
        check(
            "codex_sees_mcp_gateway_connected_with_18_tools",
            bool(gw)
            and gw.get("runtimeStatus") == "connected"
            and gw.get("authStatus") == "bearerToken"
            and gw_tools == EXPECTED_TOOLS,
            f"runtimeStatus={(gw or {}).get('runtimeStatus')} authStatus={(gw or {}).get('authStatus')} tools={len(gw_tools)}",
        )

        # ---- 2. read README through Codex -> mcp_gateway ----
        readme_text = README.read_text(encoding="utf-8")
        read_res = server.request(
            "mcpServer/tool/call",
            {"threadId": thread_id, "server": "mcp_gateway", "tool": "fs.read_text_file", "arguments": {"path": str(README)}},
            timeout=120,
        )
        read_err, read_text = tool_call_text(read_res)
        expected_norm = readme_text.replace("\r\n", "\n").rstrip("\n")
        actual_norm = read_text.replace("\r\n", "\n").rstrip("\n")
        save_json(
            "raw/06-read-readme.json",
            {
                "method": "mcpServer/tool/call",
                "server": "mcp_gateway",
                "tool": "fs.read_text_file",
                "path": str(README),
                "isError": read_err,
                "returned_chars": len(read_text),
                "returned_sha256": sha(actual_norm),
                "file_sha256": sha(expected_norm),
                "first_line": readme_text.splitlines()[0] if readme_text else "",
                "content_matches_file": actual_norm == expected_norm,
            },
        )
        check(
            "read_real_readme_success",
            (not read_err) and actual_norm == expected_norm and len(actual_norm) > 200,
            f"chars={len(actual_norm)} sha256={sha(actual_norm)[:16]}…",
        )

        # ---- 3. write a probe file -> pending; console approve; exact resend -> lands ----
        write_args = {"path": str(PROBE), "content": MARKER}
        pending_res = server.request(
            "mcpServer/tool/call",
            {"threadId": thread_id, "server": "mcp_gateway", "tool": "fs.write_file", "arguments": write_args},
            timeout=120,
        )
        pending_err, pending_text = tool_call_text(pending_res)
        approval_id = ""
        m = APPROVAL_RE.search(pending_text)
        if m:
            approval_id = m.group(0)
        save_raw("07-write-pending.txt", pending_text + "\n")
        check(
            "write_held_for_approval_with_approval_id",
            pending_err and "pending_approval" in pending_text and bool(approval_id),
            f"approval_id={approval_id}",
        )
        check("probe_file_not_created_before_approval", not PROBE.exists(), PROBE.name)

        deadline = time.time() + 15.0
        card = None
        state_pending: dict = {}
        while time.time() < deadline:
            state_pending = base.get_state(console_token)
            card = next((p for p in state_pending["approvals"]["pending"] if p["approval_id"] == approval_id), None)
            if card:
                break
            time.sleep(0.3)
        card_summary = (
            {
                key: card.get(key)
                for key in (
                    "approval_id",
                    "tool",
                    "tier",
                    "tier_label",
                    "client",
                    "client_label",
                    "path",
                    "args_hash",
                    "expires_in_s",
                    "preview_available",
                )
            }
            if card
            else {}
        )
        save_json("raw/08-console-pending-card.json", card_summary)
        check(
            "console_pending_card_shows_client_codex",
            bool(card)
            and card.get("client") == "codex"
            and card.get("client_label") == "Codex"
            and card.get("tool") == "fs.write_file"
            and card.get("tier") == "medium"
            and card.get("path") == str(PROBE)
            and bool(card.get("args_hash"))
            and card.get("preview_available") is True
            and card.get("expires_in_s", 0) > 0,
            f"approval_id={approval_id} client={card.get('client') if card else None} label={card.get('client_label') if card else None}",
        )
        pending_count_before_approve = len(state_pending.get("approvals", {}).get("pending", []))

        # approve via the local console API (same endpoint the console "批准" button calls)
        status_approve, approve_resp = base.post_decide(console_token, approval_id, True)
        save_json(
            "raw/09-console-approve-response.json",
            {
                "http": status_approve,
                "ok": approve_resp.get("ok"),
                "action": approve_resp.get("action"),
                "approval_id": approve_resp.get("approval_id"),
                "client": approve_resp.get("client"),
                "tool": approve_resp.get("tool"),
                "error": approve_resp.get("error"),
            },
        )
        check(
            "console_approve_ok_with_client_codex",
            status_approve == 200 and approve_resp.get("ok") is True and approve_resp.get("client") == "codex",
            f"http={status_approve} action={approve_resp.get('action')} client={approve_resp.get('client')}",
        )
        state_after_approve = base.get_state(console_token)
        check(
            "pending_card_removed_after_approve",
            all(p["approval_id"] != approval_id for p in state_after_approve["approvals"]["pending"])
            and len(state_after_approve["approvals"]["pending"]) == max(0, pending_count_before_approve - 1),
            f"pending_before={pending_count_before_approve} pending_after={len(state_after_approve['approvals']['pending'])}",
        )

        # EXACT resend (same server/tool/arguments) through Codex again
        resend_res = server.request(
            "mcpServer/tool/call",
            {"threadId": thread_id, "server": "mcp_gateway", "tool": "fs.write_file", "arguments": write_args},
            timeout=120,
        )
        resend_err, resend_text = tool_call_text(resend_res)
        save_raw("10-write-resend.txt", resend_text + "\n")
        file_exists = PROBE.exists()
        file_text = PROBE.read_text(encoding="utf-8") if file_exists else ""
        save_json(
            "raw/11-written-file.json",
            {
                "path": str(PROBE),
                "exists": file_exists,
                "chars": len(file_text),
                "sha256": sha(file_text),
                "content_matches_marker": file_text == MARKER,
            },
        )
        check(
            "approved_resend_write_succeeds_and_lands",
            (not resend_err) and file_exists and file_text == MARKER,
            f"isError={resend_err} file={PROBE.name} bytes={len(file_text.encode('utf-8'))}",
        )

        # ---- 4. delete the probe file -> default denied, file intact ----
        delete_res = server.request(
            "mcpServer/tool/call",
            {"threadId": thread_id, "server": "mcp_gateway", "tool": "fs.delete_file", "arguments": {"path": str(PROBE)}},
            timeout=120,
        )
        delete_err, delete_text = tool_call_text(delete_res)
        save_raw("12-delete-denied.txt", delete_text + "\n")
        intact = PROBE.exists() and PROBE.read_text(encoding="utf-8") == MARKER
        save_json(
            "raw/13-delete-file-intact.json",
            {"path": str(PROBE), "exists": PROBE.exists(), "intact": intact},
        )
        check(
            "delete_default_denied_and_file_intact",
            delete_err and ("默认拒绝" in delete_text) and intact,
            f"isError={delete_err} file_intact={intact}",
        )

        save_json(
            "raw/19c-appserver-session-summary.json",
            {
                "codex_binary": str(CODEX),
                "thread_id": thread_id,
                "transcript": server.transcript,
                "server_requests": [m.get("method") for m in server.server_requests],
                "notification_count": len(server.notifications),
                "stderr_tail": server.stderr_lines[-15:],
            },
        )
    except Exception as exc:  # noqa: BLE001
        check("live_flow_completed_without_exception", False, repr(exc)[:500])
        save_json("raw/19z-appserver-stderr-tail.json", server.stderr_lines[-40:])
    finally:
        server.close()

    # ---- 5. trace + approval chain evidence ----
    time.sleep(1.0)
    all_traces = base.trace_records()
    codex_traces = [r for r in all_traces if r.get("client") == "codex"]
    approval_traces = [
        r for r in codex_traces if isinstance(r.get("r5"), dict) and r["r5"].get("approval_id") == approval_id
    ]
    executed_forward = [r for r in approval_traces if r.get("action") == "forward" and r.get("outcome") == "success"]
    pending_trace = [r for r in approval_traces if r.get("action") == "await_approval"]
    delete_traces = [r for r in codex_traces if r.get("chosen") == "fs.delete_file" and r.get("rule") == "R5"]
    read_traces = [r for r in codex_traces if r.get("chosen") == "fs.read_text_file" and r.get("action") == "forward"]
    save_json(
        "raw/14-codex-trace-evidence.json",
        {
            "client_codex_trace_count": len(codex_traces),
            "approval_id": approval_id,
            "approval_trace_records": [base.safe_trace_summary(r) for r in approval_traces],
            "read_forward": [base.safe_trace_summary(r) for r in read_traces[-2:]],
            "delete_denied": [base.safe_trace_summary(r) for r in delete_traces[-2:]],
        },
    )
    check(
        "trace_records_tagged_client_codex",
        bool(approval_id)
        and len(codex_traces) >= 4
        and bool(pending_trace)
        and bool(executed_forward)
        and bool(read_traces)
        and bool(delete_traces),
        f"codex_records={len(codex_traces)} approval_records={len(approval_traces)} read={len(read_traces)} delete={len(delete_traces)}",
    )
    check(
        "trace_has_approval_pending_and_executed_forward",
        bool(pending_trace) and bool(executed_forward),
        f"pending={len(pending_trace)} executed_forward={len(executed_forward)}",
    )

    chain_rows = [
        r for r in base.chain_records() if isinstance(r.get("r5_event"), dict) and r["r5_event"].get("approval_id") == approval_id
    ]
    chain_summaries = [base.safe_chain_summary(r) for r in chain_rows]
    events = [row["event"] for row in chain_summaries]
    save_json(
        "raw/15-approval-chain-evidence.json",
        {
            "approval_id": approval_id,
            "events": events,
            "all_client_codex": all(row["client"] == "codex" and row["event_client"] == "codex" for row in chain_summaries),
            "records": chain_summaries,
        },
    )
    check(
        "approval_chain_pending_approved_executed_client_codex",
        events == ["pending", "approved", "executed"]
        and all(row["client"] == "codex" and row["event_client"] == "codex" for row in chain_summaries),
        f"events={events} clients={sorted({row['client'] for row in chain_summaries})}",
    )

    # ---- 6. final counts / console / status / verify ----
    rc, status_final, err_sf = base.run_cli(["status"])
    save_raw("16-status-after.txt", status_final + ("\n[stderr]\n" + err_sf if err_sf.strip() else ""))
    check("status_after_rc0", rc == 0, f"rc={rc}")
    rc, verify_after, err_va = base.run_cli(["verify"])
    save_raw("17-verify-after.txt", verify_after + ("\n[stderr]\n" + err_va if err_va.strip() else ""))
    check("verify_after_rc0", rc == 0, f"rc={rc}")

    day_after = load_daily(TRACE_DIR)
    counts_after = day_counts(day_after, TODAY)
    clients_after = day_client_counts(day_after, TODAY)
    unknown_after = dict(clients_after.get("unknown") or {f: 0 for f in COUNTER_FIELDS})
    codex_after = dict(clients_after.get("codex") or {f: 0 for f in COUNTER_FIELDS})
    expected_codex_delta = {
        "total_calls": 4,
        "forwarded": 2,
        "r5_pending": 1,
        "r5_approved": 1,
        "r5_delete_denied": 1,
    }
    codex_delta = {field: codex_after.get(field, 0) - codex_before.get(field, 0) for field in COUNTER_FIELDS}
    check(
        "codex_bucket_delta_exact",
        all(codex_delta.get(field, 0) == delta for field, delta in expected_codex_delta.items())
        and all(codex_delta.get(field, 0) == 0 for field in COUNTER_FIELDS if field not in expected_codex_delta),
        {field: codex_delta.get(field, 0) for field in COUNTER_FIELDS if codex_delta.get(field, 0) != 0},
    )
    check(
        "unknown_bucket_unchanged_by_codex_calls",
        all(unknown_after.get(field, 0) == unknown_before.get(field, 0) for field in COUNTER_FIELDS),
        f"unknown_total={unknown_after.get('total_calls', 0)}",
    )
    sum_ok = all(
        sum(bucket.get(field, 0) for bucket in clients_after.values()) == counts_after.get(field, 0)
        for field in COUNTER_FIELDS
    )
    check(
        "by_client_sums_equal_global_counts",
        sum_ok,
        {client: bucket.get("total_calls", 0) for client, bucket in clients_after.items()},
    )

    state_final = base.get_state(console_token)
    save_json(
        "raw/18-console-final-state.json",
        {
            "today": state_final["today"],
            "clients": state_final["clients"],
            "counts": state_final["today"]["counts"],
            "approvals_counts": state_final["approvals"]["counts"],
            "pending_ids": [p["approval_id"] for p in state_final["approvals"]["pending"]],
            "codex_trace_rows": [
                {
                    "key": r.get("key"),
                    "source": r.get("source"),
                    "time_label": r.get("time_label"),
                    "tool": r.get("tool"),
                    "act": r.get("act"),
                    "desc": r.get("desc"),
                    "client": r.get("client"),
                    "client_label": r.get("client_label"),
                }
                for r in state_final["traces"]["rows"]
                if r.get("client") == "codex"
            ],
        },
    )
    status_day = base.parse_status_day(status_final)
    status_clients = base.parse_status_clients(status_final)
    status_queue = base.parse_status_queue(status_final)
    console_day = state_final["today"]["counts"]
    console_queue = state_final["approvals"]["counts"]
    check(
        "console_today_equals_status_day",
        all(status_day.get(f, -1) == console_day.get(f, -1) == counts_after.get(f, 0) for f in COUNTER_FIELDS),
        {f: counts_after.get(f, 0) for f in COUNTER_FIELDS if counts_after.get(f, 0)},
    )
    state_clients_by_key = {c.get("client"): c for c in state_final["clients"]}
    check(
        "console_clients_equal_status_clients",
        set(state_clients_by_key) == set(status_clients) == set(clients_after)
        and all(
            all(
                dict(state_clients_by_key[c].get("counts") or {}).get(f, 0)
                == status_clients.get(c, {}).get(f, 0)
                == clients_after.get(c, {}).get(f, 0)
                for f in COUNTER_FIELDS
            )
            for c in clients_after
        ),
        {c: b.get("total_calls", 0) for c, b in clients_after.items()},
    )
    check(
        "console_clients_summary_has_codex",
        state_clients_by_key.get("codex", {}).get("label") == "Codex"
        and state_clients_by_key.get("codex", {}).get("total") == codex_after.get("total_calls", 0),
        {
            key: state_clients_by_key.get("codex", {}).get(key)
            for key in ("client", "label", "total", "forwarded", "cache", "blocked", "pending")
        },
    )
    console_codex_rows = [r for r in state_final["traces"]["rows"] if r.get("client") == "codex"]
    check(
        "console_trace_rows_have_client_codex",
        len(console_codex_rows) >= 3 and all(r.get("client_label") == "Codex" for r in console_codex_rows),
        f"rows={len(console_codex_rows)} labels={sorted({r.get('client_label') for r in console_codex_rows})}",
    )
    check(
        "console_queue_equals_status_queue",
        bool(status_queue) and all(console_queue.get(k) == status_queue[k] for k in status_queue),
        status_queue,
    )
    probe_text_checks = []
    for p in RAW.glob("*"):
        if p.is_file() and p.suffix in {".txt", ".json", ".jsonl"}:
            t = p.read_text(encoding="utf-8", errors="replace")
            probe_text_checks.append((p.name, proxy_token not in t and console_token not in t))
    check(
        "evidence_files_contain_no_token",
        all(ok for _n, ok in probe_text_checks),
        f"files={len(probe_text_checks)}",
    )

    ok = all(CHECKS.values())
    summary = {
        "schema": "d6-codex-live-acceptance-v1",
        "run_tag": RUN_TAG,
        "today": TODAY,
        "ok": ok,
        "checks": CHECKS,
        "details": DETAILS,
        "probe_file": str(PROBE),
        "approval_id": approval_id,
        "codex_bucket_before": {k: v for k, v in codex_before.items() if v},
        "codex_delta": {k: v for k, v in codex_delta.items() if v},
        "counts_after": {k: v for k, v in counts_after.items() if v},
        "clients_after": {c: {k: v for k, v in b.items() if v} for c, b in clients_after.items()},
        "note": (
            "Real codex.exe (codex-cli 0.167.0) app-server JSON-RPC against the real 8765 gateway: "
            "mcpServerStatus/list + mcpServer/tool/call through Codex's own rmcp Streamable-HTTP client, "
            "config from the real ~/.codex/config.toml (mcp_gateway entry) and MCP_GATEWAY_TOKEN env var. "
            "Model-driven codex exec conversation could NOT run: both configured providers returned 403 "
            "(shell.wyzlab.ai insufficient_user_quota; chuanapi insufficient balance) - see raw/03*.jsonl."
        ),
    }
    save_json("summary.json", summary)
    save_raw("live-log.txt", "\n".join(LOG) + "\n")
    say(f"ALL CHECKS PASS: {ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
