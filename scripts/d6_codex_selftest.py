"""D6 Codex simulation selftest against the real 8765 gateway + 8766 console.

The script emulates what Codex does over Streamable HTTP with
``X-MCP-Client: codex`` and verifies four things plus client-tagging evidence:

1. ``list_tools`` with and without ``X-MCP-Client`` returns the same catalogue;
2. reading the real repository README succeeds;
3. writing a probe file is held for approval, appears as a Codex card in the
   local console, and after local approval an identical resend succeeds;
4. deleting that file is denied by default and the file stays intact.

It also checks that unauthorised requests still get HTTP 401, that traces,
the approval chain, daily ``by_client`` counters and console state carry
``client=codex`` without changing the ``unknown`` bucket, and reconciles the
counts against ``mcpctl status``. Evidence lives under ``results/d6-codex/``;
token values and file contents (aside from the harmless probe marker) are
never printed or saved. Real Codex CLI/IDE/desktop UI is NOT exercised here.
"""
from __future__ import annotations

import asyncio
import hashlib
import http.client
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(r"E:\mcp-gateway")
sys.path.insert(0, str(ROOT))

from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import (  # noqa: E402
    create_mcp_http_client,
    streamable_http_client,
)

from gateway.daily_metrics import (  # noqa: E402
    COUNTER_FIELDS,
    COUNTER_LABELS,
    day_client_counts,
    day_counts,
    load_daily,
)

URL = "http://127.0.0.1:8765/mcp"
CONSOLE_PORT = 8766
CONSOLE_ORIGIN = f"http://127.0.0.1:{CONSOLE_PORT}"
TOKEN_FILE = ROOT / ".d1-probe-token"
TRACE_DIR = ROOT / "traces" / "d1-proxy"
CHAIN_FILE = TRACE_DIR / "r5-approval-chain.jsonl"
README = ROOT / "README.md"
RESULTS = ROOT / "results" / "d6-codex"
RAW = RESULTS / "raw"
TODAY = datetime.now().astimezone().date().isoformat()
RUN_TAG = datetime.now().strftime("%Y%m%d-%H%M%S")
PROBE = ROOT / "var" / "d1-proxy-allowed" / f"d6-codex-{RUN_TAG}.txt"
MARKER = f"D6 Codex selftest write {RUN_TAG}\n"
APPROVAL_RE = re.compile(r"apr-[0-9a-f]{6,32}")
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
MCPCTL = ROOT / "scripts" / "mcpctl.py"

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
LOG: list[str] = []
CHECKS: dict[str, bool] = {}
DETAILS: dict[str, object] = {}


def say(text: str = "") -> None:
    print(text)
    LOG.append(text)


def save_raw(name: str, text: str) -> None:
    rel = name[4:] if name.startswith("raw/") else name
    path = RAW / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def save_json(name: str, obj: object) -> None:
    path = RESULTS / name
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


def run_cli(args: list[str], timeout: float = 120.0) -> tuple[int, str, str]:
    import subprocess

    say("$ .venv\\Scripts\\python.exe scripts\\mcpctl.py " + " ".join(args))
    proc = subprocess.run(
        [str(PYTHON), str(MCPCTL), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr


def read_proxy_token() -> str:
    return TOKEN_FILE.read_text(encoding="utf-8").strip()


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# MCP HTTP helpers (simulated Codex client / untagged baseline client)
# ---------------------------------------------------------------------------


def result_text(result) -> str:
    parts = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(text)
    return "\n".join(parts)


def _headers(token: str, client: str | None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if client is not None:
        headers["X-MCP-Client"] = client
    return headers


async def _list_tools(token: str, client: str | None) -> list[dict]:
    http_client = create_mcp_http_client(headers=_headers(token, client))
    async with http_client:
        async with streamable_http_client(URL, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.list_tools()
                return [
                    {
                        "name": tool.name,
                        "description": tool.description or "",
                        "input_schema": tool.input_schema,
                    }
                    for tool in result.tools
                ]


def list_tools(token: str, client: str | None) -> list[dict]:
    return asyncio.run(_list_tools(token, client))


async def _call_tool(token: str, tool: str, arguments: dict, client: str | None) -> dict:
    http_client = create_mcp_http_client(headers=_headers(token, client))
    async with http_client:
        async with streamable_http_client(URL, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool, arguments)
                return {"is_error": bool(result.is_error), "text": result_text(result)}


def call_tool(token: str, tool: str, arguments: dict, client: str | None) -> dict:
    return asyncio.run(_call_tool(token, tool, arguments, client))


def unauthenticated_status() -> tuple[int, str]:
    """POST /mcp with no Authorization header (must be HTTP 401, never 200)."""
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "d6-no-token-probe", "version": "0"},
            },
        }
    ).encode("utf-8")
    conn = http.client.HTTPConnection("127.0.0.1", 8765, timeout=10)
    try:
        conn.request(
            "POST",
            "/mcp",
            body=body,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, data.decode("utf-8", "replace")[:200]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# console HTTP helpers (local-only console token from page meta; never logged)
# ---------------------------------------------------------------------------


def http_request(method: str, path: str, *, headers: dict | None = None, body: bytes | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", CONSOLE_PORT, timeout=15)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, dict(resp.getheaders()), data
    finally:
        conn.close()


def get_console_token() -> str:
    status, _headers, data = http_request("GET", "/")
    if status != 200:
        raise RuntimeError(f"console page HTTP {status}")
    match = re.search(r'<meta name="console-token" content="([^"]+)"', data.decode("utf-8", "replace"))
    if not match:
        raise RuntimeError("console page missing console-token meta")
    return match.group(1)


def get_state(console_token: str) -> dict:
    status, _headers, data = http_request(
        "GET", "/api/state", headers={"X-Console-Token": console_token}
    )
    if status != 200:
        raise RuntimeError(f"GET /api/state HTTP {status}")
    return json.loads(data.decode("utf-8"))


def post_decide(console_token: str, approval_id: str, approve: bool) -> tuple[int, dict]:
    path = f"/api/approvals/{approval_id}/{'approve' if approve else 'deny'}"
    headers = {
        "X-Console-Token": console_token,
        "Origin": CONSOLE_ORIGIN,
        "Content-Type": "application/json",
    }
    status, _h, data = http_request("POST", path, headers=headers, body=b"{}")
    try:
        return status, json.loads(data.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return status, {"raw": data.decode("utf-8", "replace")[:200]}


# ---------------------------------------------------------------------------
# status / trace / chain evidence helpers
# ---------------------------------------------------------------------------


def parse_status_day(status_out: str) -> dict[str, int]:
    label_to_field = {label: field for field, label in COUNTER_LABELS}
    pattern = re.compile(rf"^\s*{re.escape(TODAY)}:\s+(.+)$", re.MULTILINE)
    match = pattern.search(status_out)
    counts: dict[str, int] = {}
    if match:
        for token in match.group(1).split():
            key, _sep, value = token.partition("=")
            field = label_to_field.get(key)
            if field and value.isdigit():
                counts[field] = int(value)
    return counts


def parse_status_clients(status_out: str) -> dict[str, dict[str, int]]:
    label_to_field = {label: field for field, label in COUNTER_LABELS}
    lines = status_out.splitlines()
    out: dict[str, dict[str, int]] = {}
    in_block = False
    for line in lines:
        if line.startswith("按客户端（今日"):
            in_block = True
            continue
        if not in_block:
            continue
        if line.strip().startswith("口径:"):
            break
        match = re.match(r"^\s{2}([a-z0-9][a-z0-9._-]*):\s+(.+)$", line)
        if not match:
            if line.strip() == "":
                continue
            break
        counts: dict[str, int] = {}
        for token in match.group(2).split():
            key, _sep, value = token.partition("=")
            field = label_to_field.get(key)
            if field and value.isdigit():
                counts[field] = int(value)
        out[match.group(1)] = counts
    return out


def parse_status_queue(status_out: str) -> dict[str, int]:
    match = re.search(
        r"审批队列计数:\s*pending=(\d+)\s+approved=(\d+)\s+denied=(\d+)\s+consumed=(\d+)\s+expired=(\d+)\s+total=(\d+)",
        status_out,
    )
    if not match:
        return {}
    keys = ("pending", "approved", "denied", "consumed", "expired", "total")
    return {key: int(value) for key, value in zip(keys, match.groups())}


def trace_records() -> list[dict]:
    records: list[dict] = []
    for path in sorted(TRACE_DIR.glob("*.jsonl"), key=lambda p: p.stat().st_mtime):
        if path.name == CHAIN_FILE.name:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict) and "seq" in rec:
                records.append(rec)
    return records


def chain_records() -> list[dict]:
    out: list[dict] = []
    if not CHAIN_FILE.exists():
        return out
    for line in CHAIN_FILE.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def safe_trace_summary(rec: dict) -> dict:
    r5 = rec.get("r5") if isinstance(rec.get("r5"), dict) else {}
    return {
        "seq": rec.get("seq"),
        "client": rec.get("client"),
        "chosen": rec.get("chosen"),
        "action": rec.get("action"),
        "decision": rec.get("decision"),
        "outcome": rec.get("outcome"),
        "rule": rec.get("rule"),
        "args_hash": rec.get("args_hash"),
        "approval_id": r5.get("approval_id"),
        "r5_source": r5.get("source"),
        "r5_tier": r5.get("tier"),
    }


def safe_chain_summary(rec: dict) -> dict:
    ev = rec.get("r5_event") if isinstance(rec.get("r5_event"), dict) else {}
    return {
        "seq": rec.get("seq"),
        "client": rec.get("client"),
        "event": ev.get("event"),
        "approval_id": ev.get("approval_id"),
        "tool": ev.get("tool"),
        "tier": ev.get("tier"),
        "outcome": ev.get("outcome"),
        "event_client": ev.get("client"),
    }


def check_no_secrets(paths: list[Path], secrets: list[str]) -> bool:
    for path in paths:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for secret in secrets:
            if secret and secret in text:
                return False
    return True


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    for old in RAW.glob("*"):
        if old.is_file():
            old.unlink()
    for old in (RESULTS / "summary.json", RESULTS / "selftest-log.txt"):
        if old.exists():
            old.unlink()

    proxy_token = read_proxy_token()
    check("proxy_token_present", len(proxy_token) >= 32, "length>=32 (value hidden)")
    console_token = get_console_token()
    check("console_token_present_from_page_meta", len(console_token) >= 24, "length>=24 (value hidden)")
    check("probe_file_absent_before", not PROBE.exists(), str(PROBE.name))

    # ---- 0. baseline: status, daily counters, queue, chain verification ----
    rc, status_before, status_err_before = run_cli(["status"])
    save_raw("00-status-before.txt", status_before + ("\n[stderr]\n" + status_err_before if status_err_before.strip() else ""))
    check("status_before_rc0", rc == 0, f"rc={rc}")
    day_before = load_daily(TRACE_DIR)
    counts_before = day_counts(day_before, TODAY)
    clients_before = day_client_counts(day_before, TODAY)
    unknown_before = dict(clients_before.get("unknown") or {field: 0 for field in COUNTER_FIELDS})
    codex_before = dict(clients_before.get("codex") or {field: 0 for field in COUNTER_FIELDS})
    queue_before = parse_status_queue(status_before)
    state_before = get_state(console_token)
    check(
        "baseline_console_matches_status_queue",
        bool(queue_before)
        and all(state_before["approvals"]["counts"].get(k) == queue_before[k] for k in queue_before),
        queue_before,
    )
    check(
        "baseline_daily_matches_status_day",
        bool(counts_before)
        and all(parse_status_day(status_before).get(f, -1) == counts_before.get(f, 0) for f in COUNTER_FIELDS),
        {f: counts_before.get(f, 0) for f in COUNTER_FIELDS},
    )

    rc, verify_before, verify_err_before = run_cli(["verify"])
    save_raw("01-verify-before.txt", verify_before + ("\n[stderr]\n" + verify_err_before if verify_err_before.strip() else ""))
    check("verify_before_rc0", rc == 0, f"rc={rc}")

    # ---- 1. config generator output (no token value) ----
    rc_cfg, cfg_out, cfg_err = run_cli(["config", "codex"])
    save_raw("02-mcpctl-config-codex.txt", cfg_out + ("\n[stderr]\n" + cfg_err if cfg_err.strip() else ""))
    snippet = "\n".join(cfg_out.splitlines()[4:8]) if len(cfg_out.splitlines()) >= 8 else ""
    check(
        "config_codex_rc0_and_snippet",
        rc_cfg == 0
        and '[mcp_servers.mcp_gateway]' in cfg_out
        and 'url = "http://127.0.0.1:8765/mcp"' in cfg_out
        and 'bearer_token_env_var = "MCP_GATEWAY_TOKEN"' in cfg_out
        and 'http_headers = { "X-MCP-Client" = "codex" }' in cfg_out,
        "TOML fields present",
    )
    check("config_output_has_no_token_value", proxy_token not in cfg_out and proxy_token not in cfg_err, "token hidden")

    # ---- 2. no token is still rejected with 401 ----
    noauth_status, noauth_snippet = unauthenticated_status()
    save_raw("03-no-token-response.txt", f"HTTP {noauth_status}\n{noauth_snippet}\n")
    check("no_token_request_401", noauth_status == 401, f"HTTP {noauth_status}")

    # ---- 3. list_tools consistency: codex header vs untagged ----
    codex_tools = list_tools(proxy_token, "codex")
    plain_tools = list_tools(proxy_token, None)
    codex_names = sorted(t["name"] for t in codex_tools)
    plain_names = sorted(t["name"] for t in plain_tools)
    save_json(
        "raw/04-list-tools.json",
        {
            "codex_count": len(codex_tools),
            "plain_count": len(plain_tools),
            "same_catalogue": codex_tools == plain_tools,
            "codex_names": codex_names,
            "plain_names": plain_names,
        },
    )
    check(
        "list_tools_identical_with_and_without_client_header",
        codex_tools == plain_tools and len(codex_tools) > 0,
        f"tools={len(codex_tools)} ({', '.join(codex_names)})",
    )

    # ---- 4. read real README with X-MCP-Client: codex ----
    readme_text = README.read_text(encoding="utf-8")
    read_result = call_tool(
        proxy_token, "fs.read_text_file", {"path": str(README)}, "codex"
    )
    expected_norm = readme_text.replace("\r\n", "\n").rstrip("\n")
    actual_norm = read_result["text"].replace("\r\n", "\n").rstrip("\n")
    save_json(
        "raw/05-read-readme.json",
        {
            "tool": "fs.read_text_file",
            "path": str(README),
            "is_error": read_result["is_error"],
            "returned_chars": len(read_result["text"]),
            "returned_sha256": sha(actual_norm),
            "file_sha256": sha(expected_norm),
            "first_line": readme_text.splitlines()[0] if readme_text else "",
            "content_matches_file": actual_norm == expected_norm,
        },
    )
    check(
        "read_real_readme_success",
        (not read_result["is_error"]) and actual_norm == expected_norm and len(actual_norm) > 200,
        f"chars={len(actual_norm)} sha256={sha(actual_norm)[:16]}…",
    )

    # ---- 5. write held for approval; console card shows codex ----
    write_args = {"path": str(PROBE), "content": MARKER}
    write_pending = call_tool(proxy_token, "fs.write_file", write_args, "codex")
    match = APPROVAL_RE.search(write_pending["text"])
    approval_id = match.group(0) if match else ""
    save_raw(
        "raw/06-write-pending.txt",
        write_pending["text"].replace(MARKER, "<probe marker omitted>") + "\n",
    )
    check(
        "write_pending_created",
        write_pending["is_error"] and "pending_approval" in write_pending["text"] and bool(approval_id),
        f"approval_id={approval_id}",
    )
    check("probe_file_not_created_before_approval", not PROBE.exists(), str(PROBE.name))

    deadline = time.time() + 10.0
    card = None
    state_pending = {}
    while time.time() < deadline:
        state_pending = get_state(console_token)
        card = next(
            (p for p in state_pending["approvals"]["pending"] if p["approval_id"] == approval_id),
            None,
        )
        if card:
            break
        time.sleep(0.25)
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
    save_json("raw/07-console-pending-card.json", card_summary)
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

    # ---- 6. approve in console, resend exact write -> succeeds ----
    status_approve, approve_resp = post_decide(console_token, approval_id, True)
    save_json(
        "raw/08-approve-response.json",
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
    state_after_approve = get_state(console_token)
    check(
        "pending_card_removed_after_approve",
        all(p["approval_id"] != approval_id for p in state_after_approve["approvals"]["pending"])
        and len(state_after_approve["approvals"]["pending"]) == max(0, pending_count_before_approve - 1),
        f"pending_before={pending_count_before_approve} pending_after={len(state_after_approve['approvals']['pending'])}",
    )

    write_resend = call_tool(proxy_token, "fs.write_file", write_args, "codex")
    save_raw("raw/09-write-resend.txt", write_resend["text"].replace(MARKER, "<probe marker omitted>") + "\n")
    file_exists = PROBE.exists()
    file_text = PROBE.read_text(encoding="utf-8") if file_exists else ""
    save_json(
        "raw/10-written-file.json",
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
        (not write_resend["is_error"]) and file_exists and file_text == MARKER,
        f"is_error={write_resend['is_error']} file={PROBE.name} bytes={len(file_text.encode('utf-8'))}",
    )

    # ---- 7. delete default-deny and file intact ----
    delete_result = call_tool(proxy_token, "fs.delete_file", {"path": str(PROBE)}, "codex")
    save_raw("raw/11-delete-denied.txt", delete_result["text"] + "\n")
    intact = PROBE.exists() and PROBE.read_text(encoding="utf-8") == MARKER
    check(
        "delete_default_denied_and_file_intact",
        delete_result["is_error"] and ("默认拒绝" in delete_result["text"]) and intact,
        f"is_error={delete_result['is_error']} file_intact={intact}",
    )

    # ---- 8. trace + approval chain evidence (client=codex, approved -> executed) ----
    time.sleep(0.6)
    all_traces = trace_records()
    codex_traces = [r for r in all_traces if r.get("client") == "codex"]
    approval_traces = [
        r
        for r in codex_traces
        if isinstance(r.get("r5"), dict) and r["r5"].get("approval_id") == approval_id
    ]
    approval_trace_summaries = [safe_trace_summary(r) for r in approval_traces]
    executed_forward = [
        r
        for r in approval_traces
        if r.get("action") == "forward" and r.get("outcome") == "success"
    ]
    pending_trace = [r for r in approval_traces if r.get("action") == "await_approval"]
    delete_traces = [
        r
        for r in codex_traces
        if r.get("chosen") == "fs.delete_file" and r.get("rule") == "R5"
    ]
    read_traces = [
        r
        for r in codex_traces
        if r.get("chosen") == "fs.read_text_file" and r.get("action") == "forward"
    ]
    save_json(
        "raw/12-codex-trace-evidence.json",
        {
            "client_codex_trace_count": len(codex_traces),
            "approval_id": approval_id,
            "approval_trace_records": approval_trace_summaries,
            "read_forward": [safe_trace_summary(r) for r in read_traces[-2:]],
            "delete_denied": [safe_trace_summary(r) for r in delete_traces[-2:]],
        },
    )
    check(
        "trace_records_tagged_client_codex",
        len(codex_traces) >= 4
        and bool(pending_trace)
        and bool(executed_forward)
        and bool(read_traces)
        and bool(delete_traces)
        and all(r.get("client") == "codex" for r in pending_trace + executed_forward + delete_traces),
        f"codex_records={len(codex_traces)} approval_records={len(approval_traces)} read={len(read_traces)} delete={len(delete_traces)}",
    )
    check(
        "trace_has_approval_pending_and_executed_forward",
        any(r.get("decision") != "forward" for r in pending_trace)
        and len(executed_forward) >= 1,
        f"pending={len(pending_trace)} executed_forward={len(executed_forward)}",
    )

    chain_rows = [
        r
        for r in chain_records()
        if isinstance(r.get("r5_event"), dict) and r["r5_event"].get("approval_id") == approval_id
    ]
    chain_summaries = [safe_chain_summary(r) for r in chain_rows]
    events = [row["event"] for row in chain_summaries]
    save_json(
        "raw/13-approval-chain-evidence.json",
        {
            "approval_id": approval_id,
            "events": events,
            "all_client_codex": all(
                row["client"] == "codex" and row["event_client"] == "codex" for row in chain_summaries
            ),
            "records": chain_summaries,
        },
    )
    check(
        "approval_chain_pending_approved_executed_client_codex",
        events == ["pending", "approved", "executed"]
        and all(row["client"] == "codex" and row["event_client"] == "codex" for row in chain_summaries),
        f"events={events} clients={sorted({row['client'] for row in chain_summaries})}",
    )

    # ---- 9. final counts / console state / status reconciliation ----
    rc_status, status_final, status_err_final = run_cli(["status"])
    save_raw("14-status-after.txt", status_final + ("\n[stderr]\n" + status_err_final if status_err_final.strip() else ""))
    check("status_after_rc0", rc_status == 0, f"rc={rc_status}")
    rc_verify, verify_after, verify_err_after = run_cli(["verify"])
    save_raw("15-verify-after.txt", verify_after + ("\n[stderr]\n" + verify_err_after if verify_err_after.strip() else ""))
    check("verify_after_rc0", rc_verify == 0, f"rc={rc_verify}")

    day_after = load_daily(TRACE_DIR)
    counts_after = day_counts(day_after, TODAY)
    clients_after = day_client_counts(day_after, TODAY)
    unknown_after = dict(clients_after.get("unknown") or {field: 0 for field in COUNTER_FIELDS})
    codex_after = dict(clients_after.get("codex") or {field: 0 for field in COUNTER_FIELDS})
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
        and all(
            codex_delta.get(field, 0) == 0
            for field in COUNTER_FIELDS
            if field not in expected_codex_delta
        ),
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

    state_final = get_state(console_token)
    save_json(
        "raw/16-console-final-state.json",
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
    status_day = parse_status_day(status_final)
    status_clients = parse_status_clients(status_final)
    status_queue = parse_status_queue(status_final)
    console_day = state_final["today"]["counts"]
    console_queue = state_final["approvals"]["counts"]
    check(
        "console_today_equals_status_day_and_daily_file",
        bool(status_day)
        and all(console_day.get(f) == status_day.get(f) == counts_after.get(f, 0) for f in COUNTER_FIELDS),
        {f: counts_after.get(f, 0) for f in COUNTER_FIELDS},
    )
    check(
        "console_clients_equal_status_clients_and_daily_by_client",
        set(status_clients) == set(clients_after)
        and all(
            all(
                status_clients.get(client, {}).get(field) == clients_after.get(client, {}).get(field, 0)
                for field in COUNTER_FIELDS
            )
            for client in clients_after
        )
        and all(
            all(
                (dict(c.get("counts") or {})).get(field, 0) == clients_after.get(c["client"], {}).get(field, 0)
                for field in COUNTER_FIELDS
            )
            for c in state_final["clients"]
        ),
        {c: b.get("total_calls", 0) for c, b in clients_after.items()},
    )
    check(
        "console_queue_equals_status_queue",
        bool(status_queue)
        and all(console_queue.get(k) == status_queue[k] for k in status_queue),
        {k: console_queue.get(k) for k in ("pending", "approved", "denied", "consumed", "expired", "total")},
    )
    codex_state_clients = {c["client"]: c for c in state_final["clients"]}
    check(
        "console_clients_summary_has_codex",
        "codex" in codex_state_clients
        and codex_state_clients["codex"].get("label") == "Codex"
        and codex_state_clients["codex"].get("total") == codex_after.get("total_calls", 0),
        {
            key: codex_state_clients.get("codex", {}).get(key)
            for key in ("client", "label", "total", "forwarded", "cache", "blocked", "pending")
        },
    )
    console_codex_rows = [
        r for r in state_final["traces"]["rows"] if r.get("client") == "codex"
    ]
    check(
        "console_trace_rows_have_client_codex",
        len(console_codex_rows) >= 3
        and all(r.get("client_label") == "Codex" for r in console_codex_rows)
        and any(r.get("source") == "chain" for r in console_codex_rows),
        f"rows={len(console_codex_rows)} labels={sorted({r.get('client_label') for r in console_codex_rows})}",
    )
    check(
        "approved_card_gone_and_queue_no_longer_pending_for_id",
        state_final["approvals"]["counts"].get("pending") == 0
        and all(p["approval_id"] != approval_id for p in state_final["approvals"]["pending"]),
        f"pending={state_final['approvals']['counts'].get('pending')} approved={state_final['approvals']['counts'].get('approved')} consumed={state_final['approvals']['counts'].get('consumed')}",
    )

    # ---- 10. evidence contains no token values ----
    evidence_files = list(RESULTS.rglob("*")) + [RAW]
    evidence_files = [p for p in evidence_files if p.is_file()]
    # summary/log not written yet; scan all raw/evidence written so far
    secrets = [proxy_token, console_token]
    no_secrets_in_raw = check_no_secrets(
        [p for p in evidence_files if p not in {RESULTS / "summary.json", RESULTS / "selftest-log.txt"}],
        secrets,
    )
    check("evidence_files_contain_no_token_values", no_secrets_in_raw, f"files={len(evidence_files)}")

    summary = {
        "schema": "d6-codex-selftest-v1",
        "run_tag": RUN_TAG,
        "today": TODAY,
        "ok": all(CHECKS.values()),
        "checks": CHECKS,
        "details": DETAILS,
        "probe_file": str(PROBE),
        "approval_id": approval_id,
        "codex_trace_count": len(codex_traces),
        "codex_delta": {k: v for k, v in codex_delta.items() if v},
        "counts_after": counts_after,
        "clients_after": {
            c: {f: b.get(f, 0) for f in ("total_calls", "forwarded", "r1_cache", "r5_pending", "r5_approved", "r5_delete_denied")}
            for c, b in clients_after.items()
        },
        "note": "Simulated Codex HTTP client with X-MCP-Client: codex; real Codex UI not exercised.",
    }
    save_json("summary.json", summary)
    log_text = "\n".join(LOG) + f"\n\nRESULT: {'PASS' if summary['ok'] else 'FAIL'} ({sum(CHECKS.values())}/{len(CHECKS)} checks)\n"
    save_raw("selftest-log.txt", log_text)
    save_json("selftest-log.json", {"schema": "d6-codex-selftest-log-v1", "checks": CHECKS, "details": DETAILS})
    # final scan includes summary + logs
    all_final_files = [p for p in RESULTS.rglob("*") if p.is_file()]
    final_no_secrets = check_no_secrets(all_final_files, secrets)
    if not final_no_secrets:
        summary["ok"] = False
        summary["checks"]["evidence_files_contain_no_token_values"] = False
        save_json("summary.json", summary)
    say(f"\nRESULT: {'PASS' if summary['ok'] else 'FAIL'} ({sum(CHECKS.values())}/{len(CHECKS)} checks)")
    say(f"evidence: {RESULTS}")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
