"""D5 local console selftest against the real 8765 gateway and 8766 console.

What it proves (raw outputs + screenshots under ``results/d5-dashboard/``):

* the console binds 127.0.0.1 only and rejects missing/wrong tokens, bad Host,
  cross-origin requests, POSTs without Origin and OPTIONS preflight;
* the page is an offline, real-data-only UI (no demo controls, no external
  fonts/scripts, no proxy token value);
* real MCP write calls create pending approvals; the approval card shows tool,
  risk tier, why, path, content length, preview (local-only preview file),
  args hash and countdown; sqlite/chain never contain the plaintext content;
* clicking 批准 plays the green check flash then the card extracts to the
  right and disappears from the DOM; re-sending the exact same MCP write
  succeeds and writes the file; the trace list shows both the approved event
  and the "批准→执行成功" forward row;
* clicking 拒绝 plays the red overlay then the card extracts to the left and
  disappears; the queue shows the quiet empty state; re-sending the denied
  write is refused and the file is not created;
* daily counters and approval queue counts shown by the console reconcile
  exactly with ``mcpctl status`` (and ``mcpctl verify`` is rc 0);
* tokens never appear in evidence files or logs.

Probe files live under ignored ``var/d5-console/`` and are cleaned up at the
end.  The selftest never prints or saves token values or real file contents.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import http.client
import json
import re
import shutil
import socket
import subprocess
import sys
import threading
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
    day_counts,
    load_daily,
)
from gateway.write_governance import preview_file_path, preview_root_for  # noqa: E402

URL = "http://127.0.0.1:8765/mcp"
CONSOLE_PORT = 8766
CONSOLE_URL = f"http://127.0.0.1:{CONSOLE_PORT}/"
ORIGIN = f"http://127.0.0.1:{CONSOLE_PORT}"
TOKEN_FILE = ROOT / ".d1-probe-token"
CONFIG_FILE = ROOT / "config" / "local.d1-proxy.json"
TRACE_DIR = ROOT / "traces" / "d1-proxy"
STATE_DIR = ROOT / "var" / "mcpctl"
RESULTS = ROOT / "results" / "d5-dashboard"
RAW = RESULTS / "raw"
PROBE_ROOT = ROOT / "var" / "d5-console"
WRITE_PROBE = PROBE_ROOT / "write-probe"
SECRET_PROBE = PROBE_ROOT / "secret-probe"
FILE_A = WRITE_PROBE / "d5-console-a.txt"
FILE_B = WRITE_PROBE / "d5-console-b.txt"
ENV_PROBE = SECRET_PROBE / ".env"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
MCPCTL = ROOT / "scripts" / "mcpctl.py"
NODE = "node"
CDP_SCRIPT = ROOT / "scripts" / "d5_cdp.mjs"
PROTOTYPE = Path(r"C:\Users\k'k\Desktop\MCP Gateway 控制台.html")
TODAY = datetime.now().astimezone().date().isoformat()
RUN_TAG = datetime.now().strftime("%H%M%S")
APPROVAL_RE = re.compile(r"apr-[0-9a-f]{6,32}")
EVENT_RE = re.compile(r"evt-[0-9a-f]{12}")
# Unique per run so a previous run's denial TTL (600s) cannot shadow this run's pending write.
MARKER_A = f"D5 console selftest write A {RUN_TAG}\n"
MARKER_B = f"D5 console selftest write B {RUN_TAG}\n"
PROBE_ENV_VALUE = "not-a-real-secret"

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
LOG: list[str] = []
CHECKS: dict[str, bool] = {}
DETAILS: dict[str, object] = {}
SCREENSHOTS: list[str] = []


def say(text: str = "") -> None:
    print(text)
    LOG.append(text)


def save_json(name: str, obj: object) -> None:
    path = RESULTS / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def save_raw(name: str, text: str) -> None:
    path = RAW / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def check(name: str, ok: bool, detail: object = None) -> bool:
    CHECKS[name] = bool(ok)
    if detail is not None:
        DETAILS[name] = detail
    say(f"{'PASS' if ok else 'FAIL'} {name}" + (f" | {detail}" if detail is not None else ""))
    return bool(ok)


def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def wait_port(port: int, want_open: bool, timeout: float = 25.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open(port) == want_open:
            return True
        time.sleep(0.25)
    return port_open(port) == want_open


def run_cli(args: list[str], timeout: float = 180.0) -> tuple[int, str, str]:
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
# MCP calls
# ---------------------------------------------------------------------------


def result_text(result) -> str:
    parts = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(text)
    return "\n".join(parts)


async def _call_tool(token: str, tool: str, arguments: dict) -> dict:
    http_client = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http_client:
        async with streamable_http_client(URL, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool, arguments)
                return {"is_error": bool(result.is_error), "text": result_text(result)}


def call_tool(token: str, tool: str, arguments: dict) -> dict:
    return asyncio.run(_call_tool(token, tool, arguments))


# ---------------------------------------------------------------------------
# console HTTP helpers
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


def get_state(console_token: str) -> dict:
    status, _headers, data = http_request(
        "GET", "/api/state", headers={"X-Console-Token": console_token}
    )
    if status != 200:
        raise RuntimeError(f"GET /api/state failed: HTTP {status}")
    return json.loads(data.decode("utf-8"))


def post_api(path: str, payload: dict, headers: dict) -> tuple[int, dict]:
    status, _h, data = http_request(
        "POST", path, headers=headers, body=json.dumps(payload or {}).encode("utf-8")
    )
    try:
        return status, json.loads(data.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return status, {"raw": data.decode("utf-8", "replace")}


# ---------------------------------------------------------------------------
# CDP driver
# ---------------------------------------------------------------------------


class Cdp:
    def __init__(self) -> None:
        env = dict(__import__("os").environ)
        env["PYTHONIOENCODING"] = "utf-8"
        self.proc = subprocess.Popen(
            [NODE, str(CDP_SCRIPT)],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        self._err_lines: list[str] = []
        threading.Thread(target=self._drain_stderr, daemon=True).start()
        ready_line = self.proc.stdout.readline()
        if not ready_line:
            raise RuntimeError("d5_cdp.mjs did not start: " + "".join(self._err_lines)[-500:])
        ready = json.loads(ready_line)
        if not ready.get("ready"):
            raise RuntimeError("d5_cdp.mjs not ready")
        self.counter = 0

    def _drain_stderr(self) -> None:
        try:
            for line in self.proc.stderr:
                self._err_lines.append(line)
        except Exception:  # noqa: BLE001
            pass

    def rpc(self, **payload):
        self.counter += 1
        msg = {"id": self.counter, **payload}
        self.proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError(
                    "d5_cdp.mjs closed unexpectedly: " + "".join(self._err_lines)[-400:]
                )
            resp = json.loads(line)
            if resp.get("id") == msg["id"]:
                if not resp.get("ok"):
                    raise RuntimeError("CDP error: " + str(resp.get("error")))
                return resp.get("result", {})

    def close(self) -> None:
        try:
            self.rpc(cmd="close")
        except Exception:  # noqa: BLE001
            pass
        try:
            self.proc.wait(timeout=8)
        except Exception:  # noqa: BLE001
            self.proc.kill()
        for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            try:
                stream.close()
            except Exception:  # noqa: BLE001
                pass


def shot(cdp: Cdp, name: str, *, full: bool = False, selector: str | None = None) -> dict:
    result = cdp.rpc(
        cmd="shot",
        path=str(RESULTS / name),
        full=full,
        selector=selector,
    )
    if name not in SCREENSHOTS:
        SCREENSHOTS.append(name)
    say(f"  screenshot {name} ({result.get('bytes')} bytes)")
    return result


def eval_js(cdp: Cdp, expr: str):
    return cdp.rpc(cmd="eval", expr=expr).get("value")


# ---------------------------------------------------------------------------
# probes / cleanup
# ---------------------------------------------------------------------------


def prepare_probes() -> str:
    if PROBE_ROOT.exists():
        shutil.rmtree(PROBE_ROOT, ignore_errors=True)
    WRITE_PROBE.mkdir(parents=True, exist_ok=True)
    SECRET_PROBE.mkdir(parents=True, exist_ok=True)
    ENV_PROBE.write_text(f"D5_CONSOLE_PROBE_VALUE={PROBE_ENV_VALUE}\n", encoding="utf-8")
    run_tag = datetime.now().strftime("%H%M%S")
    read_probe = PROBE_ROOT / f"read-probe-{run_tag}.txt"
    read_probe.write_text(f"D5 console selftest read probe {run_tag}\n", encoding="utf-8")
    for stale in (FILE_A, FILE_B):
        if stale.exists():
            stale.unlink()
    return str(read_probe)


def cleanup_probes() -> None:
    if PROBE_ROOT.exists():
        shutil.rmtree(PROBE_ROOT, ignore_errors=True)


def parse_status_day(status_out: str) -> dict:
    label_to_field = {label: field for field, label in COUNTER_LABELS}
    pattern = re.compile(rf"^\s*{re.escape(TODAY)}:\s+(.+)$", re.MULTILINE)
    match = pattern.search(status_out)
    counts = {}
    if match:
        for token in match.group(1).split():
            if "=" in token:
                label, value = token.split("=", 1)
                field = label_to_field.get(label)
                if field is not None:
                    try:
                        counts[field] = int(value)
                    except ValueError:
                        pass
    return counts


def parse_status_queue(status_out: str) -> dict:
    match = re.search(
        r"审批队列计数:\s*pending=(\d+)\s+approved=(\d+)\s+denied=(\d+)\s+consumed=(\d+)\s+expired=(\d+)\s+total=(\d+)",
        status_out,
    )
    if not match:
        return {}
    keys = ("pending", "approved", "denied", "consumed", "expired", "total")
    return {key: int(match.group(i + 1)) for i, key in enumerate(keys)}


def find_trace_row(rows: list[dict], **criteria):
    for row in rows:
        ok = True
        for key, value in criteria.items():
            if key.endswith("__contains"):
                field = key[: -len("__contains")]
                if value not in str(row.get(field) or ""):
                    ok = False
                    break
            elif row.get(key) != value:
                ok = False
                break
        if ok:
            return row
    return None


def trim_state_for_evidence(state: dict) -> dict:
    """Copy of state safe to persist as raw evidence (no preview text/plain path hashes)."""
    pending = []
    for item in state["approvals"]["pending"]:
        preview = item.get("preview")
        preview_summary = None
        if preview:
            if preview.get("kind") == "text":
                preview_summary = {
                    "kind": "text",
                    "label": preview.get("label"),
                    "text_length": len(preview.get("text") or ""),
                    "text_sha256": sha(preview.get("text") or ""),
                    "truncated": preview.get("truncated"),
                    "total_chars": preview.get("total_chars"),
                }
            else:
                preview_summary = {"kind": preview.get("kind"), "label": preview.get("label")}
        pending.append(
            {
                "approval_id": item["approval_id"],
                "tool": item["tool"],
                "tier": item["tier"],
                "tier_label": item["tier_label"],
                "path": item["path"],
                "summary_line": item["summary_line"],
                "facts": item["facts"],
                "why": item["why"],
                "args_hash": item["args_hash"],
                "expires_in_s": item["expires_in_s"],
                "ttl_s": item["ttl_s"],
                "client": item["client"],
                "preview_available": item["preview_available"],
                "preview": preview_summary,
            }
        )
    return {
        "schema": state["schema"],
        "today": state["today"],
        "governance": {
            "mode": state["governance"]["mode"],
            "rule_hits": state["governance"]["rule_hits"],
            "action_counts": state["governance"]["action_counts"],
            "r3": state["governance"]["r3"],
        },
        "approvals": {
            "counts": state["approvals"]["counts"],
            "raw_counts": state["approvals"]["raw_counts"],
            "pending": pending,
        },
        "traces": {"counts": state["traces"]["counts"], "row_count": len(state["traces"]["rows"])},
        "side": {
            "chain": state["side"]["chain"],
            "latency": state["side"]["latency"],
            "tools": state["side"]["tools"],
            "upstreams": state["side"]["upstreams"],
            "allowed_dirs": state["side"]["allowed_dirs"],
            "system": state["side"]["system"],
            "tiers": state["side"]["tiers"],
        },
    }


# ---------------------------------------------------------------------------
# main selftest
# ---------------------------------------------------------------------------


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    for old in RESULTS.glob("*.png"):
        old.unlink()
    for old in RAW.glob("*"):
        if old.is_file():
            old.unlink()

    say(f"=== D5 console selftest | {datetime.now().astimezone().isoformat(timespec='seconds')} ===")
    say(f"results_dir: {RESULTS}")
    read_probe = prepare_probes()

    proxy_token = read_proxy_token()
    token_mtime_before = TOKEN_FILE.stat().st_mtime
    check("token_present", len(proxy_token) >= 32, "length>=32 (value hidden)")

    # ---- 1. restart gateway (loads D5 preview hook) ----
    rc, out, err = run_cli(["restart"])
    save_raw("00-restart.txt", out + ("\n[stderr]\n" + err if err.strip() else ""))
    check("gateway_restart_rc0", rc == 0, f"rc={rc}")
    check("gateway_port_8765_open", wait_port(8765, True, 30), "port 8765 open")
    check(
        "token_unchanged_after_restart",
        read_proxy_token() == proxy_token and TOKEN_FILE.stat().st_mtime == token_mtime_before,
        "same token / same mtime (value hidden)",
    )
    check("restart_output_no_token", proxy_token not in out and proxy_token not in err, "token hidden")

    rc, status_before, status_err_before = run_cli(["status"])
    save_raw("01-status-before.txt", status_before + ("\n[stderr]\n" + status_err_before if status_err_before.strip() else ""))
    check("status_before_rc0", rc == 0, f"rc={rc}")
    check("status_before_no_token", proxy_token not in status_before and proxy_token not in status_err_before, "token hidden")

    before_counts = day_counts(load_daily(TRACE_DIR), TODAY)
    save_json("daily-counts-before.json", before_counts)
    say("daily counts before: " + " ".join(f"{k}={v}" for k, v in before_counts.items()))

    # ---- 2. start console subprocess ----
    console_lines: list[str] = []
    console_err: list[str] = []
    env = dict(__import__("os").environ)
    env["PYTHONIOENCODING"] = "utf-8"
    console_proc = subprocess.Popen(
        [str(PYTHON), str(MCPCTL), "console", "--no-open", "--port", str(CONSOLE_PORT)],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )

    def _read_stream(stream, bucket):
        try:
            for line in stream:
                bucket.append(line.rstrip("\n"))
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=_read_stream, args=(console_proc.stdout, console_lines), daemon=True).start()
    threading.Thread(target=_read_stream, args=(console_proc.stderr, console_err), daemon=True).start()

    cdp: Cdp | None = None
    try:
        deadline = time.time() + 20
        while time.time() < deadline:
            if any("地址:" in line for line in console_lines):
                break
            if console_proc.poll() is not None:
                break
            time.sleep(0.1)
        address_line = next((line for line in console_lines if "地址:" in line), "")
        save_raw("02-console-startup.txt", "\n".join(console_lines) + ("\n[stderr]\n" + "\n".join(console_err) if console_err else ""))
        check(
            "console_started_address_printed",
            address_line.strip().endswith(f"http://127.0.0.1:{CONSOLE_PORT}/") and port_open(CONSOLE_PORT),
            address_line.strip() or f"process_rc={console_proc.poll()}",
        )
        check(
            "console_startup_no_token",
            proxy_token not in "\n".join(console_lines) and proxy_token not in "\n".join(console_err),
            "token hidden",
        )
        if not port_open(CONSOLE_PORT):
            say("FATAL: console did not start; aborting")
            return 1

        # fetch page (as the local browser does) and read the per-process console token
        status, page_headers, page_bytes = http_request("GET", "/")
        page_html = page_bytes.decode("utf-8")
        match = re.search(r'<meta name="console-token" content="([^"]+)"', page_html)
        console_token = match.group(1) if match else ""
        check("console_page_served", status == 200 and len(page_html) > 5000, f"http={status} bytes={len(page_html)}")
        check("console_page_meta_token_present", bool(console_token) and len(console_token) >= 24, "meta token present (value hidden)")
        check("console_page_no_proxy_token", bool(proxy_token) and proxy_token not in page_html, "proxy token hidden")
        check(
            "console_page_offline_no_demo",
            all(x not in page_html for x in ("模拟一次豆包调用", "fonts.googleapis", "http://", "https://")),
            "no demo/simulate button, no external font/script",
        )
        check(
            "console_headers_csp_frame_deny",
            "default-src 'self'" in page_headers.get("Content-Security-Policy", "")
            and page_headers.get("X-Frame-Options") == "DENY",
            "CSP + X-Frame-Options DENY",
        )
        if not console_token:
            say("FATAL: console token not found in page; aborting")
            return 1

        # ---- 3. HTTP security guards ----
        sec: dict[str, dict] = {}
        s, _h, d = http_request("GET", "/api/state")
        sec["no_token"] = {"status": s, "code": json.loads(d).get("code")}
        s, _h, d = http_request("GET", "/api/state", headers={"X-Console-Token": "wrong-" + "0" * 16})
        sec["wrong_token"] = {"status": s, "code": json.loads(d).get("code")}
        s, _h, d = http_request("GET", "/api/state", headers={"X-Console-Token": console_token, "Host": "evil.example"})
        sec["bad_host"] = {"status": s, "code": json.loads(d).get("code")}
        s, _h, d = http_request(
            "GET", "/api/state", headers={"X-Console-Token": console_token, "Origin": "http://evil.example"}
        )
        sec["cross_origin_get"] = {"status": s, "code": json.loads(d).get("code")}
        s, _h, d = http_request(
            "POST",
            "/api/approvals/apr-deadbeef/approve",
            headers={"X-Console-Token": console_token, "Content-Type": "application/json"},
            body=b"{}",
        )
        sec["post_missing_origin"] = {"status": s, "code": json.loads(d).get("code")}
        s, _h, d = http_request(
            "POST",
            "/api/approvals/apr-deadbeef/approve",
            headers={"Origin": ORIGIN, "Content-Type": "application/json"},
            body=b"{}",
        )
        sec["post_missing_token"] = {"status": s, "code": json.loads(d).get("code")}
        s, _h, d = http_request("OPTIONS", "/api/state")
        sec["options_preflight"] = {"status": s, "code": json.loads(d).get("code")}
        save_raw("03-security.txt", json.dumps(sec, ensure_ascii=False, indent=2) + "\n")
        check(
            "security_guards_reject",
            sec["no_token"]["status"] == 401
            and sec["wrong_token"]["status"] == 401
            and sec["bad_host"]["status"] == 403
            and sec["cross_origin_get"]["status"] == 403
            and sec["post_missing_origin"]["status"] == 403
            and sec["post_missing_token"]["status"] == 401
            and sec["options_preflight"]["status"] == 403,
            "401/401/403/403/403/401/403",
        )

        # ---- 4. baseline state / pending must be empty before our test writes ----
        state0 = get_state(console_token)
        check("state_schema_v1", state0.get("schema") == "d5-console-state-v1", str(state0.get("schema")))
        check("state_service_running", state0["service"]["running"] is True, state0["service"].get("label"))
        check("baseline_pending_empty", state0["approvals"]["counts"]["pending"] == 0, f"pending={state0['approvals']['counts']['pending']}")
        check("baseline_chain_ok", state0["side"]["chain"]["ok"] is True, state0["side"]["chain"].get("label"))
        check(
            "baseline_state_matches_daily_before",
            state0["today"]["counts"] == before_counts,
            "today.counts == day_counts(before)",
        )
        save_raw("04-state-baseline.json", json.dumps(trim_state_for_evidence(state0), ensure_ascii=False, indent=2) + "\n")
        if state0["approvals"]["counts"]["pending"] != 0:
            say("FATAL: leftover pending approvals exist before test; refusing to touch them")
            return 1

        # ---- 5. CDP: prototype + console full page ----
        cdp = Cdp()
        cdp.rpc(cmd="navigate", url=PROTOTYPE.as_uri(), waitMs=1200)
        shot(cdp, "00-prototype.png", full=True)
        cdp.rpc(cmd="navigate", url=CONSOLE_URL, waitMs=1800)
        dom0 = eval_js(
            cdp,
            """(function(){
              function t(sel){ var el=document.querySelector(sel); return el ? el.textContent.trim() : null; }
              return {
                title: document.title,
                badge: t('#connBadge'),
                meta: t('#topMeta'),
                runLabel: t('#runLabel'),
                runDotClass: (document.querySelector('#runDot')||{}).className || '',
                clock: t('#clock'),
                uptime: t('#uptime'),
                kpi: {total:t('#kpiTotal'), forward:t('#kpiForward'), cache:t('#kpiCache'),
                      block:t('#kpiBlock'), pending:t('#kpiPending'), fp:t('#kpiFp')},
                pendingCount: t('#pendingCount'),
                emptyApprovals: t('.empty-approvals'),
                traceRows: document.querySelectorAll('#traceList .trace').length,
                chartCols: document.querySelectorAll('#chart .bar-col').length,
                chartHasToday: !!document.querySelector('#chart .bar-col.today'),
                foldCount: document.querySelectorAll('.fold').length,
                foldOpen: document.querySelectorAll('.fold.open').length,
                hasSimulateBtn: !!document.querySelector('#btnSimulate'),
                liveBtn: t('#btnLive'),
                liveNote: t('#liveNote'),
                dirsCount: t('#dirsCount'),
                tools: t('#kvTools'),
                upstream: t('#kvUpstream'),
                chainVerify: t('#chainVerify'),
                location: location.href
              };
            })()""",
        )
        save_raw("05-dom-baseline.json", json.dumps(dom0, ensure_ascii=False, indent=2) + "\n")
        check("dom_live_badge", "实时数据" in (dom0["badge"] or "") and "运行中" in (dom0["badge"] or ""), dom0["badge"])
        check("dom_run_label_running", (dom0["runLabel"] or "") == "运行中", dom0["runLabel"])
        check("dom_kpi_today_matches_state", dom0["kpi"]["total"] == str(state0["today"]["total"]) and dom0["kpi"]["forward"] == str(state0["today"]["forwarded"]), str(dom0["kpi"]))
        check("dom_empty_approvals_quiet_state", bool(dom0["emptyApprovals"]) and "暂无待审批" in (dom0["emptyApprovals"] or ""), dom0["emptyApprovals"])
        check("dom_trace_rows_and_chart", (dom0["traceRows"] or 0) >= 1 and dom0["chartCols"] == 7 and dom0["chartHasToday"], f"rows={dom0['traceRows']} cols={dom0['chartCols']}")
        check("dom_no_simulate_button", dom0["hasSimulateBtn"] is False, "simulate button absent")
        check("dom_folds_collapsed_default", dom0["foldCount"] == 2 and dom0["foldOpen"] == 0, f"folds={dom0['foldCount']} open={dom0['foldOpen']}")
        check("dom_url_has_no_token", console_token not in dom0["location"] and proxy_token not in dom0["location"], dom0["location"])
        shot(cdp, "10-console-full.png", full=True)

        # ---- 6. real MCP calls: forward, cache, secret block, pending A/B ----
        say("\n--- MCP: read probe (forward then R1 cache) ---")
        r_read1 = call_tool(proxy_token, "fs.read_text_file", {"path": read_probe})
        save_json("s1-read-forward.json", {"is_error": r_read1["is_error"], "text_length": len(r_read1["text"]), "text_sha256": sha(r_read1["text"])})
        check("mcp_read1_forward_ok", (not r_read1["is_error"]) and "read probe" in r_read1["text"], f"is_error={r_read1['is_error']} len={len(r_read1['text'])}")
        r_read2 = call_tool(proxy_token, "fs.read_text_file", {"path": read_probe})
        save_raw("06-read-cache-snippet.txt", r_read2["text"][:500])
        check(
            "mcp_read2_r1_cache",
            (not r_read2["is_error"]) and any(k in r_read2["text"] for k in ("R1", "缓存", "回填")),
            f"is_error={r_read2['is_error']} len={len(r_read2['text'])}",
        )

        say("\n--- MCP: secret probe .env blocked ---")
        r_secret = call_tool(proxy_token, "fs.read_text_file", {"path": str(ENV_PROBE)})
        save_raw("07-secret-block.txt", r_secret["text"])
        event_match = EVENT_RE.search(r_secret["text"])
        secret_event = event_match.group(0) if event_match else None
        check(
            "mcp_secret_env_blocked",
            r_secret["is_error"] and "block_secret" in r_secret["text"] and PROBE_ENV_VALUE not in r_secret["text"],
            f"is_error={r_secret['is_error']} event={secret_event} content_not_leaked={PROBE_ENV_VALUE not in r_secret['text']}",
        )
        check("mcp_secret_event_id", bool(secret_event), str(secret_event))

        say("\n--- MCP: write A and B enter R5 pending ---")
        args_a = {"path": str(FILE_A), "content": MARKER_A}
        args_b = {"path": str(FILE_B), "content": MARKER_B}
        r_wa = call_tool(proxy_token, "fs.write_file", args_a)
        save_raw("08-write-a-pending.txt", r_wa["text"])
        ma = APPROVAL_RE.search(r_wa["text"])
        aid_a = ma.group(0) if ma else None
        check(
            "mcp_write_a_pending",
            r_wa["is_error"] and bool(aid_a) and not FILE_A.exists(),
            f"is_error={r_wa['is_error']} approval_id={aid_a} file_exists={FILE_A.exists()}",
        )
        r_wb = call_tool(proxy_token, "fs.write_file", args_b)
        save_raw("09-write-b-pending.txt", r_wb["text"])
        mb = APPROVAL_RE.search(r_wb["text"])
        aid_b = mb.group(0) if mb else None
        check(
            "mcp_write_b_pending",
            r_wb["is_error"] and bool(aid_b) and not FILE_B.exists(),
            f"is_error={r_wb['is_error']} approval_id={aid_b} file_exists={FILE_B.exists()}",
        )
        if not (aid_a and aid_b):
            say("FATAL: missing approval ids; aborting before UI flow")
            return 1

        time.sleep(0.6)
        state_pending = get_state(console_token)
        save_raw("10-state-pending.json", json.dumps(trim_state_for_evidence(state_pending), ensure_ascii=False, indent=2) + "\n")
        pending = state_pending["approvals"]["pending"]
        pending_ids = [p["approval_id"] for p in pending]
        check("state_pending_two", pending_ids == [aid_a, aid_b], str(pending_ids))
        card = next((p for p in pending if p["approval_id"] == aid_a), None) or {}
        check(
            "pending_card_metadata",
            card.get("tool") == "fs.write_file"
            and card.get("tier") == "medium"
            and card.get("tier_label") == "中风险"
            and card.get("path", "").endswith("d5-console-a.txt")
            and bool(card.get("why"))
            and bool(card.get("args_hash"))
            and card.get("expires_in_s", 0) > 0
            and card.get("client") == "unknown"
            and card.get("client_label") == "未打标（unknown）",
            f"tool={card.get('tool')} tier={card.get('tier')} why_len={len(card.get('why') or '')} expires_in={card.get('expires_in_s')}",
        )
        fact_labels = [f[0] for f in card.get("facts") or []]
        check("pending_card_facts_len_hash", "内容长度" in fact_labels and "args_hash" in fact_labels, str(fact_labels))
        preview = card.get("preview") or {}
        check(
            "pending_card_preview_matches_content",
            preview.get("kind") == "text"
            and preview.get("text") == MARKER_A
            and preview.get("truncated") is False
            and card.get("preview_available") is True,
            f"kind={preview.get('kind')} len={len(preview.get('text') or '')} text_sha256={sha(preview.get('text') or '')[:12]}",
        )

        # preview file lives in the local user preview dir (outside trace/allowed dirs)
        preview_dir = preview_root_for(TRACE_DIR)
        pfile_a = preview_file_path(preview_dir, aid_a)
        pfile_b = preview_file_path(preview_dir, aid_b)
        check(
            "preview_files_exist_local_only",
            pfile_a.exists() and pfile_b.exists()
            and not str(preview_dir.resolve()).startswith(str(TRACE_DIR.resolve())),
            f"preview_dir_outside_trace=True a_exists={pfile_a.exists()} b_exists={pfile_b.exists()}",
        )
        check(
            "preview_file_has_content",
            pfile_a.exists()
            and json.loads(pfile_a.read_text(encoding="utf-8")).get("text") == MARKER_A,
            "preview file text == probe marker (local only)",
        )
        sqlite_text = (TRACE_DIR / "r5-approvals.sqlite3").read_bytes().decode("latin-1", "ignore")
        chain_text = (TRACE_DIR / "r5-approval-chain.jsonl").read_text(encoding="utf-8", errors="replace")
        check(
            "sqlite_and_chain_no_plaintext",
            MARKER_A not in sqlite_text and MARKER_B not in sqlite_text
            and MARKER_A not in chain_text and MARKER_B not in chain_text,
            "content plaintext absent from sqlite/chain",
        )
        check(
            "state_pending_counts",
            state_pending["approvals"]["counts"]["pending"] == 2
            and state_pending["today"]["pending_live"] == 2,
            f"counts.pending={state_pending['approvals']['counts']['pending']} pending_live={state_pending['today']['pending_live']}",
        )
        pending_row_a = find_trace_row(state_pending["traces"]["rows"], approval_id=aid_a, act="approval")
        check(
            "trace_pending_row_observed_time",
            pending_row_a is not None and re.match(r"^\d{2}:\d{2}:\d{2}$", pending_row_a.get("time_label") or "") is not None,
            f"row={'yes' if pending_row_a else 'no'} time={pending_row_a.get('time_label') if pending_row_a else None}",
        )
        secret_row = find_trace_row(state_pending["traces"]["rows"], event_id=secret_event and secret_event or "__none__")
        check(
            "trace_secret_row_markable",
            secret_row is not None and secret_row.get("act") == "block" and secret_row.get("markable") is True and secret_row.get("rule") == "密钥",
            f"row={'yes' if secret_row else 'no'} markable={secret_row.get('markable') if secret_row else None}",
        )

        # ---- 7. CDP: approval cards + expanded trace detail ----
        cdp.rpc(cmd="wait", ms=500)
        dom_cards = eval_js(
            cdp,
            """(function(){
              var cards=[].slice.call(document.querySelectorAll('#approvals .approval'));
              return {
                count: cards.length,
                ids: cards.map(function(c){return c.getAttribute('data-approval');}),
                hasCountdown: cards.every(function(c){return /\\d+:\\d{2} 后过期/.test(c.textContent);}),
                hasPreview: cards.every(function(c){return !!c.querySelector('.preview');}),
                height: Math.round((document.querySelector('#approvals')||{}).getBoundingClientRect().height || 0),
                emptyPresent: !!document.querySelector('.empty-approvals')
              };
            })()""",
        )
        save_raw("11-dom-cards-before.json", json.dumps(dom_cards, ensure_ascii=False, indent=2) + "\n")
        check(
            "dom_two_approval_cards",
            dom_cards["count"] == 2 and dom_cards["ids"] == [aid_a, aid_b] and dom_cards["hasCountdown"] and dom_cards["hasPreview"] and not dom_cards["emptyPresent"],
            f"count={dom_cards['count']} ids={dom_cards['ids']}",
        )
        shot(cdp, "12-approval-card.png", selector="#approvals")

        # expand the secret block row (markable) to show detail incl. 误伤
        if secret_row:
            key = secret_row["key"]
            toggle_sel = '[data-toggle="' + key + '"]'
            cdp.rpc(cmd="click", selector=toggle_sel)
            cdp.rpc(cmd="wait", ms=520)
            detail_info = eval_js(
                cdp,
                """(function(){
                  var wrap=document.querySelector('#traceList .trace-wrap.open');
                  if(!wrap) return null;
                  var d=wrap.querySelector('.trace-detail');
                  return {
                    text: d ? d.textContent.replace(/\\s+/g,' ').trim() : '',
                    hasFpButton: !!wrap.querySelector('.btn-fp'),
                    expanded: wrap.querySelector('.trace').getAttribute('aria-expanded')
                  };
                })()""",
            )
            save_raw("12-dom-trace-detail.json", json.dumps(detail_info or {}, ensure_ascii=False, indent=2) + "\n")
            dtype = (detail_info or {}).get("text", "")
            check(
                "trace_detail_expanded_fields",
                bool(detail_info)
                and "为什么" in dtype
                and "参数哈希" in dtype
                and "args_hash" in dtype
                and "结果" in dtype
                and "误伤" in dtype
                and (detail_info or {}).get("hasFpButton") is True
                and (detail_info or {}).get("expanded") == "true",
                f"has_fp_button={(detail_info or {}).get('hasFpButton')} text_len={len(dtype)}",
            )
            shot(cdp, "11-trace-detail.png", selector="#traceList .trace-wrap.open")
            cdp.rpc(cmd="click", selector=toggle_sel)
            cdp.rpc(cmd="wait", ms=420)
        else:
            check("trace_detail_expanded_fields", False, "no markable secret row found")

        # ---- 8. click 批准 on A: green check flash -> extract right -> gone ----
        say("\n--- UI: approve A (flash -> extract right -> re-send MCP write) ---")
        approve_sel = f'[data-approval="{aid_a}"] [data-approve]'
        probe_expr = (
            "(function(){var el=document.querySelector('[data-approval=\"" + aid_a + "\"]');"
            "var ov=el?el.querySelector('.ap-confirm'):null;"
            "return {exists:!!el, cls:el?el.className:null, overlay:ov?ov.className:null,"
            "cards:document.querySelectorAll('#approvals .approval').length,"
            "empty:!!document.querySelector('.empty-approvals'),"
            "bTop: (function(){var b=document.querySelector('[data-approval=\"" + aid_b + "\"]'); return b?Math.round(b.getBoundingClientRect().top):null;})()};})()"
        )
        timed = cdp.rpc(
            cmd="clickTimed",
            selector=approve_sel,
            waitSelector=".ap-confirm.ok",
            probeExpr=probe_expr,
            shots=[
                {"atMs": 30, "path": str(RESULTS / "13-approve-flash.png"), "selector": f'[data-approval="{aid_a}"]', "pad": 14},
                {"atMs": 450, "path": str(RESULTS / "14-approve-extract.png"), "selector": "#approvals", "pad": 14},
                {"atMs": 1500, "path": str(RESULTS / "15-after-approve.png"), "full": True},
            ],
        )
        for name in ("13-approve-flash.png", "14-approve-extract.png", "15-after-approve.png"):
            if name not in SCREENSHOTS:
                SCREENSHOTS.append(name)
        save_raw("13-approve-timed.json", json.dumps(timed, ensure_ascii=False, indent=2) + "\n")
        tshots = timed.get("shots", [])
        check(
            "approve_flash_overlay_visible",
            timed.get("overlayDetectedMs") is not None
            and len(tshots) == 3
            and "ap-confirm ok" in str((tshots[0].get("probe") or {}).get("overlay") or ""),
            f"overlay_at={timed.get('overlayDetectedMs')}ms shot_t={tshots[0].get('actualMs') if tshots else None}ms overlay={(tshots[0].get('probe') or {}).get('overlay') if tshots else None}",
        )
        check(
            "approve_extract_animation_active",
            len(tshots) == 3 and "leaving-right" in str((tshots[1].get("probe") or {}).get("cls") or ""),
            f"t={tshots[1].get('actualMs') if len(tshots) > 1 else None}ms cls={(tshots[1].get('probe') or {}).get('cls') if len(tshots) > 1 else None}",
        )
        after_dom = tshots[2].get("probe") if len(tshots) > 2 else {}
        check(
            "approve_card_removed_dom",
            len(tshots) == 3 and after_dom is not None and after_dom.get("exists") is False and after_dom.get("cards") == 1 and after_dom.get("empty") is False,
            f"cardA_exists={after_dom.get('exists') if after_dom else None} cards={after_dom.get('cards') if after_dom else None}",
        )
        # B should have moved up / resized after A's space collapsed (smooth reflow)
        before_b_top = (tshots[0].get("probe") or {}).get("bTop") if len(tshots) else None
        after_b_top = (after_dom or {}).get("bTop")
        check(
            "approve_queue_reflow_b_moved_up",
            before_b_top is not None
            and after_b_top is not None
            and after_b_top < before_b_top
            and (after_dom or {}).get("cards") == 1,
            f"B top {before_b_top} -> {after_b_top}",
        )
        save_raw("14-dom-after-approve.json", json.dumps(after_dom or {}, ensure_ascii=False, indent=2) + "\n")

        state_after_approve = get_state(console_token)
        save_raw("15-state-after-approve.json", json.dumps(trim_state_for_evidence(state_after_approve), ensure_ascii=False, indent=2) + "\n")
        check(
            "state_after_approve_pending_b_only",
            [p["approval_id"] for p in state_after_approve["approvals"]["pending"]] == [aid_b]
            and state_after_approve["approvals"]["counts"]["approved"] == 1,
            f"pending={[p['approval_id'] for p in state_after_approve['approvals']['pending']]} approved={state_after_approve['approvals']['counts']['approved']}",
        )
        check("preview_a_removed_after_approve", not pfile_a.exists() and pfile_b.exists(), f"a_exists={pfile_a.exists()} b_exists={pfile_b.exists()}")
        approved_row = find_trace_row(
            state_after_approve["traces"]["rows"], approval_id=aid_a, act="approval", desc__contains="已批准"
        )
        check(
            "trace_has_approved_event",
            approved_row is not None and approved_row.get("rule") == "R5",
            f"desc={approved_row.get('desc') if approved_row else None}",
        )
        counts_after_approve = day_counts(load_daily(TRACE_DIR), TODAY)
        check(
            "daily_r5_approved_incremented",
            counts_after_approve["r5_approved"] == before_counts["r5_approved"] + 1,
            f"{before_counts['r5_approved']} -> {counts_after_approve['r5_approved']}",
        )

        say("\n--- MCP: re-send exact same write A -> approved execute ---")
        time.sleep(0.3)
        r_wa2 = call_tool(proxy_token, "fs.write_file", args_a)
        save_raw("16-write-a-resend.txt", r_wa2["text"])
        content_a_ok = FILE_A.exists() and FILE_A.read_text(encoding="utf-8") == MARKER_A
        check(
            "mcp_resend_a_success_written",
            (not r_wa2["is_error"]) and content_a_ok,
            f"is_error={r_wa2['is_error']} file_exists={FILE_A.exists()} content_matches={content_a_ok}",
        )
        time.sleep(0.9)
        state_after_resend = get_state(console_token)
        save_raw("17-state-after-resend.json", json.dumps(trim_state_for_evidence(state_after_resend), ensure_ascii=False, indent=2) + "\n")
        exec_row = find_trace_row(
            state_after_resend["traces"]["rows"],
            act="forward",
            approval_id=aid_a,
            desc__contains="批准→执行成功",
        )
        check(
            "trace_has_approved_execute_row",
            exec_row is not None
            and exec_row.get("rule") == "R5"
            and exec_row.get("desc") == "批准→执行成功 d5-console-a.txt",
            f"desc={exec_row.get('desc') if exec_row else None} rule={exec_row.get('rule') if exec_row else None}",
        )
        consumed_before = state0["approvals"]["counts"]["consumed"]
        check(
            "state_after_resend_counts_approved_consumed",
            state_after_resend["approvals"]["counts"]["approved"] == 0
            and state_after_resend["approvals"]["counts"]["consumed"] == consumed_before + 1
            and [p["approval_id"] for p in state_after_resend["approvals"]["pending"]] == [aid_b],
            f"approved={state_after_resend['approvals']['counts']['approved']} consumed={state_after_resend['approvals']['counts']['consumed']} (before={consumed_before})",
        )

        # ---- 9. click 拒绝 on B: red overlay -> extract left -> empty state ----
        say("\n--- UI: deny B (overlay -> extract left -> quiet empty state) ---")
        deny_sel = f'[data-approval="{aid_b}"] [data-deny]'
        probe_expr_b = (
            "(function(){var el=document.querySelector('[data-approval=\"" + aid_b + "\"]');"
            "var ov=el?el.querySelector('.ap-confirm'):null;"
            "return {exists:!!el, cls:el?el.className:null, overlay:ov?ov.className:null,"
            "cards:document.querySelectorAll('#approvals .approval').length,"
            "emptyText:(document.querySelector('.empty-approvals')||{}).textContent||null};})()"
        )
        timed_b = cdp.rpc(
            cmd="clickTimed",
            selector=deny_sel,
            waitSelector=".ap-confirm.no",
            probeExpr=probe_expr_b,
            shots=[
                {"atMs": 30, "path": str(RESULTS / "16a-deny-confirm.png"), "selector": f'[data-approval="{aid_b}"]', "pad": 14},
                {"atMs": 450, "path": str(RESULTS / "16-deny-extract.png"), "selector": "#approvals", "pad": 14},
                {"atMs": 1500, "path": str(RESULTS / "17-queue-empty.png"), "full": True},
            ],
        )
        for name in ("16a-deny-confirm.png", "16-deny-extract.png", "17-queue-empty.png"):
            if name not in SCREENSHOTS:
                SCREENSHOTS.append(name)
        save_raw("18-deny-timed.json", json.dumps(timed_b, ensure_ascii=False, indent=2) + "\n")
        bshots = timed_b.get("shots", [])
        check(
            "deny_overlay_visible",
            timed_b.get("overlayDetectedMs") is not None
            and len(bshots) == 3
            and "ap-confirm no" in str((bshots[0].get("probe") or {}).get("overlay") or ""),
            f"overlay_at={timed_b.get('overlayDetectedMs')}ms shot_t={bshots[0].get('actualMs') if bshots else None}ms overlay={(bshots[0].get('probe') or {}).get('overlay') if bshots else None}",
        )
        check(
            "deny_extract_animation_active",
            len(bshots) == 3 and "leaving-left" in str((bshots[1].get("probe") or {}).get("cls") or ""),
            f"t={bshots[1].get('actualMs') if len(bshots) > 1 else None}ms cls={(bshots[1].get('probe') or {}).get('cls') if len(bshots) > 1 else None}",
        )
        after_b_dom = bshots[2].get("probe") if len(bshots) > 2 else {}
        check(
            "deny_card_removed_dom",
            len(bshots) == 3 and after_b_dom is not None and after_b_dom.get("exists") is False and after_b_dom.get("cards") == 0,
            f"cardB_exists={after_b_dom.get('exists') if after_b_dom else None} cards={after_b_dom.get('cards') if after_b_dom else None}",
        )
        empty_text = str((after_b_dom or {}).get("emptyText") or "")
        check("deny_queue_empty_state_shown", "暂无待审批" in empty_text, empty_text)
        save_raw("19-dom-after-deny.json", json.dumps(after_b_dom or {}, ensure_ascii=False, indent=2) + "\n")

        state_after_deny = get_state(console_token)
        save_raw("20-state-after-deny.json", json.dumps(trim_state_for_evidence(state_after_deny), ensure_ascii=False, indent=2) + "\n")
        base_queue = state0["approvals"]["counts"]
        check(
            "state_after_deny_pending_empty",
            state_after_deny["approvals"]["pending"] == []
            and state_after_deny["approvals"]["counts"]["pending"] == 0
            and state_after_deny["approvals"]["counts"]["denied"] == base_queue["denied"] + 1
            and state_after_deny["approvals"]["counts"]["consumed"] == base_queue["consumed"] + 1
            and state_after_deny["approvals"]["counts"]["approved"] == base_queue["approved"],
            f"pending={len(state_after_deny['approvals']['pending'])} denied {base_queue['denied']}->{state_after_deny['approvals']['counts']['denied']} consumed {base_queue['consumed']}->{state_after_deny['approvals']['counts']['consumed']}",
        )
        check("preview_b_removed_after_deny", not pfile_b.exists(), f"b_exists={pfile_b.exists()}")
        denied_row = find_trace_row(
            state_after_deny["traces"]["rows"], approval_id=aid_b, act="approval", desc__contains="已拒绝"
        )
        check(
            "trace_has_denied_event",
            denied_row is not None and denied_row.get("rule") == "R5",
            f"desc={denied_row.get('desc') if denied_row else None}",
        )
        counts_after_deny = day_counts(load_daily(TRACE_DIR), TODAY)
        check(
            "daily_r5_denied_incremented",
            counts_after_deny["r5_denied"] == before_counts["r5_denied"] + 1,
            f"{before_counts['r5_denied']} -> {counts_after_deny['r5_denied']}",
        )

        say("\n--- MCP: re-send denied write B -> refused, file untouched ---")
        r_wb2 = call_tool(proxy_token, "fs.write_file", args_b)
        save_raw("21-write-b-resend-denied.txt", r_wb2["text"])
        check(
            "mcp_resend_b_denied_file_absent",
            r_wb2["is_error"] and not FILE_B.exists() and ("拒绝" in r_wb2["text"] or "deny" in r_wb2["text"].lower()),
            f"is_error={r_wb2['is_error']} file_exists={FILE_B.exists()}",
        )
        time.sleep(0.8)

        # ---- 10. screenshots after resend + folds open + side-by-side ----
        state_final = get_state(console_token)
        save_raw("22-state-final.json", json.dumps(trim_state_for_evidence(state_final), ensure_ascii=False, indent=2) + "\n")
        dom_final = eval_js(
            cdp,
            """(function(){
              function t(sel){ var el=document.querySelector(sel); return el ? el.textContent.trim() : null; }
              var rows=[].slice.call(document.querySelectorAll('#traceList .trace'));
              return {
                kpiPending: t('#kpiPending'),
                emptyText: t('.empty-approvals'),
                traceTexts: rows.map(function(r){return r.textContent.replace(/\\s+/g,' ').trim();}).slice(0,8),
                traceCount: rows.length,
                liveNote: t('#liveNote')
              };
            })()""",
        )
        save_raw("23-dom-final.json", json.dumps(dom_final, ensure_ascii=False, indent=2) + "\n")
        joined_rows = "\n".join(dom_final.get("traceTexts") or [])
        check(
            "dom_final_shows_approved_and_executed_rows",
            ("已批准 " + aid_a) in joined_rows and "批准→执行成功 d5-console-a.txt" in joined_rows,
            f"trace_rows_dom={dom_final.get('traceCount')}",
        )
        check("dom_final_pending_zero", dom_final.get("kpiPending") == "0" and "暂无待审批" in (dom_final.get("emptyText") or ""), f"pending={dom_final.get('kpiPending')}")
        check(
            "dom_final_shows_denied_rows",
            ("已拒绝 " + aid_b) in joined_rows or "已拒绝，重发仍被拒" in joined_rows,
            "denied rows present in top trace rows",
        )
        shot(cdp, "18-trace-after-resend.png", full=True)

        # open both folds and capture the aside
        eval_js(
            cdp,
            "(function(){var hs=document.querySelectorAll('.fold-head'); for(var i=0;i<hs.length;i++){hs[i].click();} return hs.length;})()",
        )
        cdp.rpc(cmd="wait", ms=550)
        fold_info = eval_js(
            cdp,
            """(function(){
              var folds=document.querySelectorAll('.fold');
              return {
                open: document.querySelectorAll('.fold.open').length,
                dirs: document.querySelector('#dirsList') ? document.querySelector('#dirsList').textContent.replace(/\\s+/g,' ').trim() : '',
                sys: document.querySelectorAll('.fold')[1] ? document.querySelectorAll('.fold')[1].textContent.replace(/\\s+/g,' ').trim() : '',
                dirsExpanded: folds[0] ? folds[0].querySelector('.fold-head').getAttribute('aria-expanded') : null
              };
            })()""",
        )
        save_raw("24-dom-folds-open.json", json.dumps(fold_info, ensure_ascii=False, indent=2) + "\n")
        check(
            "folds_open_reveal_real_dirs_and_system",
            fold_info["open"] == 2
            and "E:\\mcp-gateway" in fold_info["dirs"]
            and "测试目录" in fold_info["dirs"]
            and "默认拒绝" in fold_info["sys"]
            and "traces/d1-proxy/" in fold_info["sys"],
            f"open={fold_info['open']} dirs={fold_info['dirs'][:90]}",
        )
        shot(cdp, "19-dirs-open.png", selector="aside.col")

        # side-by-side comparison image (prototype vs real console)
        proto_b64 = base64.b64encode((RESULTS / "00-prototype.png").read_bytes()).decode("ascii")
        real_b64 = base64.b64encode((RESULTS / "10-console-full.png").read_bytes()).decode("ascii")
        compare_html = PROBE_ROOT / "compare.html"
        compare_html.write_text(
            """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><style>
            body{margin:0;background:#eef0f3;font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;padding:20px}
            .row{display:grid;grid-template-columns:1fr 1fr;gap:20px;align-items:start}
            .col{background:#fff;border:1px solid #d4d4d4;border-radius:8px;overflow:hidden}
            .cap{font-size:14px;font-weight:600;color:#171717;padding:10px 14px;border-bottom:1px solid #e5e5e5;background:#fafafa}
            .cap span{font-weight:400;color:#8a8a8a;font-size:12px;margin-left:8px}
            img{display:block;width:100%;height:auto}
            </style></head><body><div class="row">
            <div class="col"><div class="cap">原型（桌面 HTML）<span>演示数据 · 静态原型</span></div><img src="data:image/png;base64,__PROTO__"></div>
            <div class="col"><div class="cap">真版（127.0.0.1:8766 真实数据）<span>无演示按钮 · 真实审批/轨迹/计数</span></div><img src="data:image/png;base64,__REAL__"></div>
            </div></body></html>"""
            .replace("__PROTO__", proto_b64)
            .replace("__REAL__", real_b64),
            encoding="utf-8",
        )
        cdp.rpc(cmd="navigate", url=compare_html.as_uri(), waitMs=1000)
        shot(cdp, "20-side-by-side.png", full=True)
        cdp.close()
        cdp = None

        # ---- 11. final reconciliation with mcpctl status / verify ----
        say("\n--- reconcile: console state vs mcpctl status ---")
        state_final = get_state(console_token)
        rc, status_final, status_err_final = run_cli(["status"])
        save_raw("30-status-final.txt", status_final + ("\n[stderr]\n" + status_err_final if status_err_final.strip() else ""))
        status_day = parse_status_day(status_final)
        status_queue = parse_status_queue(status_final)
        console_day = state_final["today"]["counts"]
        console_queue = state_final["approvals"]["counts"]
        compare_days = {field: {"console": console_day.get(field), "status": status_day.get(field)} for field in COUNTER_FIELDS}
        all_day_match = all(console_day.get(f) == status_day.get(f) for f in COUNTER_FIELDS) and set(status_day) == set(COUNTER_FIELDS)
        compare_queue = {k: {"console": console_queue.get(k), "status": status_queue.get(k)} for k in ("pending", "approved", "denied", "consumed", "expired", "total")}
        all_queue_match = all(console_queue.get(k) == status_queue.get(k) for k in compare_queue) and bool(status_queue)
        save_json("reconcile.json", {"date": TODAY, "daily": compare_days, "queue": compare_queue, "all_daily_match": all_day_match, "all_queue_match": all_queue_match})
        save_raw("31-reconcile.txt", json.dumps({"daily": compare_days, "queue": compare_queue}, ensure_ascii=False, indent=2) + "\n")
        check("reconcile_daily_all_13_fields_match_status", all_day_match, f"fields={len(COUNTER_FIELDS)}")
        check("reconcile_queue_counts_match_status", all_queue_match, f"status_queue={status_queue}")
        check(
            "reconcile_status_no_token",
            proxy_token not in status_final and proxy_token not in status_err_final,
            "token hidden",
        )

        after_counts = day_counts(load_daily(TRACE_DIR), TODAY)
        save_json("daily-counts-after.json", after_counts)
        save_json("daily-counts-delta.json", {f: after_counts[f] - before_counts[f] for f in COUNTER_FIELDS})
        delta = {f: after_counts[f] - before_counts[f] for f in COUNTER_FIELDS}
        check(
            "daily_delta_expected",
            delta["forwarded"] == 2
            and delta["r1_cache"] == 1
            and delta["secret_blocks"] == 1
            and delta["r5_pending"] == 2
            and delta["r5_approved"] == 1
            and delta["r5_denied"] == 1
            and delta["total_calls"] == 7,
            f"total={delta['total_calls']} fwd={delta['forwarded']} cache={delta['r1_cache']} secret={delta['secret_blocks']} pending={delta['r5_pending']} approved={delta['r5_approved']} denied={delta['r5_denied']}",
        )

        t = state_final["today"]
        c = console_day
        check(
            "kpi_formula_matches_counts",
            t["total"] == c["total_calls"]
            and t["forwarded"] == c["forwarded"]
            and t["cache"] == c["r1_cache"]
            and t["blocked"] == c["r2_blocks"] + c["r3_blocks"] + c["secret_blocks"] + c["r5_denied"] + c["r5_delete_denied"]
            and t["pending_live"] == console_queue["pending"]
            and t["fp"] == c["false_positives"],
            f"total={t['total']} forward={t['forwarded']} cache={t['cache']} blocked={t['blocked']} pending={t['pending_live']}",
        )
        base_queue = state0["approvals"]["counts"]
        check(
            "final_queue_state_relative_to_baseline",
            console_queue["pending"] == 0
            and console_queue["approved"] == base_queue["approved"]
            and console_queue["denied"] == base_queue["denied"] + 1
            and console_queue["consumed"] == base_queue["consumed"] + 1
            and state_final["approvals"]["pending"] == [],
            f"before={base_queue} after={console_queue}",
        )

        rc, verify_out, verify_err = run_cli(["verify"])
        save_raw("32-verify.txt", verify_out + ("\n[stderr]\n" + verify_err if verify_err.strip() else ""))
        check("verify_rc0_chain_ok", rc == 0 and state_final["side"]["chain"]["ok"] is True, f"rc={rc} label={state_final['side']['chain'].get('label')}")
        rc, list_out, list_err = run_cli(["list"])
        save_raw("33-list.txt", list_out + ("\n[stderr]\n" + list_err if list_err.strip() else ""))
        check("list_shows_no_pending", rc == 0 and ("暂无" in list_out or "待审批 0" in list_out or "没有" in list_out or "0 条" in list_out), f"rc={rc} out={list_out.strip()[:80]}")

        # screenshots exist and are non-trivial PNGs
        for name in (
            "00-prototype.png",
            "10-console-full.png",
            "11-trace-detail.png",
            "12-approval-card.png",
            "13-approve-flash.png",
            "14-approve-extract.png",
            "15-after-approve.png",
            "16a-deny-confirm.png",
            "16-deny-extract.png",
            "17-queue-empty.png",
            "18-trace-after-resend.png",
            "19-dirs-open.png",
            "20-side-by-side.png",
        ):
            path = RESULTS / name
            check(f"screenshot::{name}", path.exists() and path.stat().st_size > 4000, f"bytes={path.stat().st_size if path.exists() else 0}")

        # ---- 12. tokens absent from every evidence file ----
        leaked = []
        for path in RESULTS.rglob("*"):
            if not path.is_file():
                continue
            data = path.read_bytes()
            if proxy_token.encode() in data:
                leaked.append(path.name + ":proxy")
            if console_token.encode() in data:
                leaked.append(path.name + ":console")
        check("tokens_absent_from_evidence", not leaked, f"scanned_files={sum(1 for p in RESULTS.rglob('*') if p.is_file())} leaks={len(leaked)}")

        # summary
        passed = sum(1 for v in CHECKS.values() if v)
        failed = [k for k, v in CHECKS.items() if not v]
        summary_json = {
            "schema": "d5-console-selftest-v1",
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "today": TODAY,
            "checks_total": len(CHECKS),
            "checks_passed": passed,
            "checks_failed": failed,
            "approval_ids": [aid_a, aid_b],
            "secret_event_id": secret_event,
            "counts_before": before_counts,
            "counts_after": after_counts,
            "counts_delta": delta,
            "reconcile": {"daily": compare_days, "queue": compare_queue},
            "screenshots": SCREENSHOTS,
            "details": DETAILS,
        }
        save_json("summary.json", summary_json)
        lines = [
            "# D5 控制台自测摘要",
            "",
            f"- 时间: {summary_json['generated_at']}",
            f"- 结果: {passed}/{len(CHECKS)} 项通过" + (f"；失败: {failed}" if failed else "；0 失败"),
            f"- 控制台地址: {CONSOLE_URL}（仅 127.0.0.1；由 `mcpctl console --no-open --port {CONSOLE_PORT}` 启动）",
            f"- 审批编号: A=`{aid_a}`（批准→重发成功），B=`{aid_b}`（拒绝→重发被拒）",
            f"- 链校验: {state_final['side']['chain'].get('label')}；verify rc={rc}",
            "",
            "## 截图",
            "",
        ]
        for name in SCREENSHOTS:
            lines.append(f"- `results/d5-dashboard/{name}`")
        lines += [
            "",
            "## 今日计数对账（控制台 /api/state vs mcpctl status）",
            "",
            "| 字段 | 自测前 | 自测后 | 增量 | 控制台 | status | 一致 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for field in COUNTER_FIELDS:
            lines.append(
                f"| {field} | {before_counts[field]} | {after_counts[field]} | {delta[field]} | "
                f"{compare_days[field]['console']} | {compare_days[field]['status']} | "
                f"{'✓' if compare_days[field]['console'] == compare_days[field]['status'] else '✗'} |"
            )
        lines += [
            "",
            "## 审批队列计数对账",
            "",
            "| 计数 | 控制台 | status | 一致 |",
            "| --- | --- | --- | --- |",
        ]
        for key in ("pending", "approved", "denied", "consumed", "expired", "total"):
            lines.append(
                f"| {key} | {compare_queue[key]['console']} | {compare_queue[key]['status']} | "
                f"{'✓' if compare_queue[key]['console'] == compare_queue[key]['status'] else '✗'} |"
            )
        lines += ["", "## 检查项", ""]
        for key, ok in CHECKS.items():
            lines.append(f"- {'PASS' if ok else 'FAIL'} `{key}`")
        (RESULTS / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        save_raw("summary.md", "\n".join(lines) + "\n")
        (RESULTS / "selftest-run.log").write_text("\n".join(LOG) + "\n", encoding="utf-8", newline="\n")
        save_raw("selftest-run.log", "\n".join(LOG) + "\n")

        return 0 if not failed else 1
    finally:
        if cdp is not None:
            cdp.close()
        try:
            console_proc.terminate()
            console_proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            try:
                console_proc.kill()
            except Exception:  # noqa: BLE001
                pass
        try:
            if console_lines:
                save_raw("99-console-output.txt", "\n".join(console_lines) + ("\n[stderr]\n" + "\n".join(console_err) if console_err else ""))
        except Exception:  # noqa: BLE001
            pass
        for stream in (console_proc.stdout, console_proc.stderr):
            try:
                stream.close()
            except Exception:  # noqa: BLE001
                pass
        cleanup_probes()


if __name__ == "__main__":
    try:
        rc = main()
    except Exception as exc:  # noqa: BLE001
        say(f"FATAL: {type(exc).__name__}: {exc}")
        try:
            (RESULTS / "selftest-run.log").write_text(
                "\n".join(LOG) + f"\nFATAL: {type(exc).__name__}: {exc}\n", encoding="utf-8", newline="\n"
            )
            save_raw("selftest-run.log", "\n".join(LOG) + f"\nFATAL: {type(exc).__name__}: {exc}\n")
        except Exception:  # noqa: BLE001
            pass
        raise
    sys.exit(rc)
