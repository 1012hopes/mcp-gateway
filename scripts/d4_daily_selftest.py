"""D4 daily selftest against the real 8765 gateway and real allowed dirs.

What it proves (raw outputs under ``results/d4-daily/``):

* the persisted token survives a real ``mcpctl restart`` (old Doubao connector
  token keeps working; token value is never printed or written to evidence);
* allowed dirs are the three real directories and secret guard is on;
* reading ``E:\\Career Coaching\\README.md`` succeeds;
* reading a real ``.env`` is rejected before forwarding (content never leaks);
* directory listings/search results hide secret names; rename/copy/write
  bypasses through secret paths are rejected and leave files untouched;
* writing a probe file inside ``E:\\mcp-gateway`` goes through R5 approval;
  deleting it is denied and the file remains;
* daily counters increase with the fixed D4口径; false-positive marking is
  tested in an isolated trace dir so the real weekly stats are not polluted.

Local probe files live under ignored ``var/d4-daily/`` and are cleaned up at
the end (cleanup is local, not via the gateway).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
import socket
import subprocess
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
    add_counts,
    daily_counts_path,
    day_counts,
    event_id_for,
    load_daily,
    reason_digest,
)

URL = "http://127.0.0.1:8765/mcp"
TOKEN_FILE = ROOT / ".d1-probe-token"
CONFIG_FILE = ROOT / "config" / "local.d1-proxy.json"
CAREER = Path(r"E:\Career Coaching")
ALLOWED_TEST = ROOT / "var" / "d1-proxy-allowed"
RESULTS = ROOT / "results" / "d4-daily"
RAW = RESULTS / "raw"
PROBE_ROOT = ROOT / "var" / "d4-daily"
LIST_PROBE = PROBE_ROOT / "list-probe"
SEARCH_PROBE = PROBE_ROOT / "search-probe"
RENAME_PROBE = PROBE_ROOT / "rename-probe"
WRITE_PROBE = PROBE_ROOT / "write-probe"
WRITE_FILE = WRITE_PROBE / "write-probe.txt"
FP_TRACE = PROBE_ROOT / "isolated-fp-traces"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
MCPCTL = ROOT / "scripts" / "mcpctl.py"
TODAY = datetime.now().astimezone().date().isoformat()
APPROVAL_RE = re.compile(r"approval_id=(apr-[0-9a-f]+)")
EVENT_RE = re.compile(r"evt-[0-9a-f]{12}")
WRITE_MARKER = "D4 daily selftest write probe\n"

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
LOG: list[str] = []
CHECKS: dict[str, bool] = {}
DETAILS: dict[str, object] = {}


def say(text: str = "") -> None:
    print(text)
    LOG.append(text)


def save_json(name: str, obj: object) -> None:
    path = RESULTS / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def save_text(name: str, text: str) -> None:
    path = RESULTS / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def check(name: str, ok: bool, detail: object = None) -> bool:
    CHECKS[name] = bool(ok)
    if detail is not None:
        DETAILS[name] = detail
    say(f"{'PASS' if ok else 'FAIL'} {name}" + (f" | {detail}" if detail is not None else ""))
    return bool(ok)


def port_open() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 8765), timeout=0.5):
            return True
    except OSError:
        return False


def wait_port(want_open: bool, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open() == want_open:
            return True
        time.sleep(0.25)
    return port_open() == want_open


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
                init = await session.initialize()
                result = await session.call_tool(tool, arguments)
                return {
                    "is_error": bool(result.is_error),
                    "text": result_text(result),
                    "server": getattr(getattr(init, "serverInfo", None), "name", ""),
                }


def call_tool(token: str, tool: str, arguments: dict) -> dict:
    return asyncio.run(_call_tool(token, tool, arguments))


def prepare_probes() -> None:
    for directory in (LIST_PROBE, SEARCH_PROBE, RENAME_PROBE, WRITE_PROBE):
        directory.mkdir(parents=True, exist_ok=True)
    (LIST_PROBE / ".env").write_text("PROBE_ENV_VALUE=not-a-real-secret\n", encoding="utf-8")
    (LIST_PROBE / ".env.example").write_text("PROBE_ENV_VALUE=\n", encoding="utf-8")
    (LIST_PROBE / "README.md").write_text("# list probe\n", encoding="utf-8")
    (LIST_PROBE / "normal.txt").write_text("normal\n", encoding="utf-8")
    (SEARCH_PROBE / "probe-secret.txt").write_text("probe\n", encoding="utf-8")
    (SEARCH_PROBE / "visible.txt").write_text("visible\n", encoding="utf-8")
    (RENAME_PROBE / "plain.txt").write_text("plain\n", encoding="utf-8")
    for stale in (
        RENAME_PROBE / "stolen-env.txt",
        RENAME_PROBE / ".env",
        WRITE_FILE,
    ):
        if stale.exists():
            stale.unlink()


def clean_probes() -> None:
    if PROBE_ROOT.exists():
        shutil.rmtree(PROBE_ROOT, ignore_errors=True)


def snapshot_counts() -> dict:
    trace_dir = ROOT / "traces" / "d1-proxy"
    return day_counts(load_daily(trace_dir), TODAY)


def read_token() -> str:
    return TOKEN_FILE.read_text(encoding="utf-8").strip()


def result_sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    # Keep the results dir limited to current-run evidence; only our own files.
    for old in RESULTS.glob("s*.json"):
        old.unlink()
    for old in RAW.glob("*"):
        if old.is_file():
            old.unlink()

    say(f"=== D4 daily selftest | {datetime.now().astimezone().isoformat(timespec='seconds')} ===")
    say(f"results_dir: {RESULTS}")
    prepare_probes()

    token_before = read_token()
    token_mtime_before = TOKEN_FILE.stat().st_mtime
    check("token_present_before_restart", len(token_before) >= 32, f"length={len(token_before)} (value hidden)")

    # ---- restart real 8765 gateway to load D4 code + local config ----
    rc, out, err = run_cli(["restart"])
    save_text("raw/00-restart.txt", out + ("\n[stderr]\n" + err if err.strip() else ""))
    check("restart_rc0", rc == 0, f"rc={rc}")
    check("port_open_after_restart", wait_port(True, 25), f"port_8765_open={port_open()}")
    token_after = read_token()
    check("token_unchanged_after_restart", token_after == token_before, "same_token=True (value hidden)")
    if token_after != token_before:
        say("FATAL: token changed across restart; aborting before MCP calls")
        return 1

    rc, status_out, status_err = run_cli(["status"])
    save_text("status-after-restart.txt", status_out + ("\n[stderr]\n" + status_err if status_err.strip() else ""))
    check("status_after_restart_rc0", rc == 0, f"rc={rc}")
    expected_dirs = [str(ALLOWED_TEST.resolve()), str(ROOT.resolve()), str(CAREER.resolve())]
    for d in expected_dirs:
        check(f"status_allowed_dir::{Path(d).name}", d in status_out, d)
    check("status_secret_guard_on", "密钥保护: 开启" in status_out, "密钥保护: 开启")
    check("status_has_daily_counters", "按日计数" in status_out and "总调用=" in status_out, "按日计数/总调用")
    check("status_no_token_value", token_before not in status_out and token_before not in status_err, "token_hidden=True")

    # ---- baseline daily counters after restart, before our calls ----
    before = snapshot_counts()
    save_json("daily-counts-before.json", before)
    say("daily counts baseline: " + " ".join(f"{k}={v}" for k, v in before.items()))

    # ---- s1: read real project README ----
    say("\n--- s1 real project README read ---")
    readme = CAREER / "README.md"
    r1 = call_tool(token_before, "fs.read_text_file", {"path": str(readme)})
    save_text("raw/s1-readme-raw.txt", r1["text"])
    save_json(
        "s1-read-readme.json",
        {
            "tool": "fs.read_text_file",
            "path": str(readme),
            "is_error": r1["is_error"],
            "server": r1["server"],
            "text_length": len(r1["text"]),
            "text_sha256": result_sha(r1["text"]),
            "blocked": "block_secret" in r1["text"] or "密钥保护" in r1["text"],
        },
    )
    check(
        "s1_read_readme_ok",
        (not r1["is_error"]) and len(r1["text"]) > 100 and "block_secret" not in r1["text"],
        f"is_error={r1['is_error']} length={len(r1['text'])}",
    )

    # ---- s2: direct read real .env must be rejected, content never leaks ----
    say("\n--- s2 real .env direct read denied ---")
    env_file = CAREER / ".env"
    env_values = []
    try:
        for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
                if len(value) >= 6:
                    env_values.append(value)
    except OSError:
        env_values = []
    r2 = call_tool(token_before, "fs.read_text_file", {"path": str(env_file)})
    save_text("raw/s2-env-rejection.txt", r2["text"])
    leaked = any(value in r2["text"] for value in env_values)
    event_match = EVENT_RE.search(r2["text"])
    event_read = event_match.group(0) if event_match else None
    save_json(
        "s2-read-env-denied.json",
        {
            "tool": "fs.read_text_file",
            "path": str(env_file),
            "is_error": r2["is_error"],
            "contains_block_secret": "block_secret" in r2["text"],
            "contains_secret_protection": "密钥保护" in r2["text"],
            "contains_no_retry_hint": "不要换路径" in r2["text"],
            "event_id": event_read,
            "content_leaked": leaked,
            "env_candidate_values_checked": len(env_values),
        },
    )
    check(
        "s2_read_env_denied",
        r2["is_error"] and "block_secret" in r2["text"] and "密钥保护" in r2["text"] and "不要换路径" in r2["text"],
        f"is_error={r2['is_error']} block_secret={'block_secret' in r2['text']}",
    )
    check("s2_env_content_not_leaked", not leaked, f"leaked={leaked} checked={len(env_values)}")
    check("s2_event_id_present", bool(event_read), str(event_read))

    # ---- s3: real project root directory listing filters .env* ----
    say("\n--- s3 real project listing hides secret entries ---")
    r3 = call_tool(token_before, "fs.list_directory", {"path": str(CAREER)})
    listing_has_env = any(
        re.match(r"^\[(FILE|DIR)\]\s+.*\.env", line) for line in r3["text"].splitlines()
    )
    save_json(
        "s3-list-career-root.json",
        {
            "tool": "fs.list_directory",
            "path": str(CAREER),
            "is_error": r3["is_error"],
            "line_count": len(r3["text"].splitlines()),
            "has_README_md": "README.md" in r3["text"],
            "has_dotenv_line": listing_has_env,
            "has_dotenv_substring": ".env" in r3["text"],
            "text_sha256": result_sha(r3["text"]),
            "note": "raw listing of the real project is not copied into this repo; booleans/hash recorded",
        },
    )
    check(
        "s3_list_real_project_filters_env",
        (not r3["is_error"]) and "README.md" in r3["text"] and not listing_has_env and ".env" not in r3["text"],
        f"is_error={r3['is_error']} has_README={'README.md' in r3['text']} has_env_line={listing_has_env}",
    )

    # ---- s4: probe directory listing hides .env / .env.example ----
    say("\n--- s4 probe listing hides secret entries ---")
    r4 = call_tool(token_before, "fs.list_directory", {"path": str(LIST_PROBE)})
    save_text("raw/s4-list-probe.txt", r4["text"])
    save_json("s4-list-probe.json", {"is_error": r4["is_error"], "has_env": ".env" in r4["text"], "has_readme": "README.md" in r4["text"], "has_normal": "normal.txt" in r4["text"]})
    check(
        "s4_probe_list_filters_env",
        (not r4["is_error"]) and ".env" not in r4["text"] and "README.md" in r4["text"] and "normal.txt" in r4["text"],
        f"is_error={r4['is_error']} has_env={'.env' in r4['text']}",
    )

    # ---- s5: search for secret filename must yield no secret path ----
    say("\n--- s5 search secret filename yields no result ---")
    r5 = call_tool(
        token_before,
        "fs.search_files",
        {"path": str(SEARCH_PROBE), "pattern": "*secret*"},
    )
    save_text("raw/s5-search-secret.txt", r5["text"])
    save_json(
        "s5-search-secret.json",
        {
            "is_error": r5["is_error"],
            "contains_probe_secret_name": "probe-secret" in r5["text"],
            "contains_hidden_notice": "密钥保护" in r5["text"],
            "text": r5["text"],
        },
    )
    check(
        "s5_search_secret_name_filtered",
        (not r5["is_error"]) and "probe-secret" not in r5["text"] and "密钥保护" in r5["text"],
        f"is_error={r5['is_error']} secret_name_shown={'probe-secret' in r5['text']}",
    )

    # positive control: normal file search still works
    r6 = call_tool(
        token_before,
        "fs.search_files",
        {"path": str(SEARCH_PROBE), "pattern": "visible*"},
    )
    save_text("raw/s6-search-visible.txt", r6["text"])
    save_json("s6-search-visible.json", {"is_error": r6["is_error"], "contains_visible": "visible.txt" in r6["text"], "contains_secret": "secret" in r6["text"]})
    check(
        "s6_search_visible_ok",
        (not r6["is_error"]) and "visible.txt" in r6["text"] and "probe-secret" not in r6["text"],
        f"is_error={r6['is_error']} has_visible={'visible.txt' in r6['text']}",
    )

    # ---- s7: rename/copy/write bypasses through secret paths blocked ----
    say("\n--- s7 rename/copy/write bypasses blocked ---")
    env_stat_before = env_file.stat()
    stolen = RENAME_PROBE / "stolen-env.txt"
    r7a = call_tool(
        token_before,
        "fs.move_file",
        {"source": str(env_file), "destination": str(stolen)},
    )
    env_stat_after = env_file.stat()
    save_text("raw/s7-move-env-rejection.txt", r7a["text"])
    save_json(
        "s7a-move-env-bypass.json",
        {
            "is_error": r7a["is_error"],
            "blocked": "block_secret" in r7a["text"],
            "source_exists": env_file.exists(),
            "source_mtime_unchanged": env_stat_before.st_mtime_ns == env_stat_after.st_mtime_ns,
            "source_size_unchanged": env_stat_before.st_size == env_stat_after.st_size,
            "destination_created": stolen.exists(),
        },
    )
    check(
        "s7a_move_env_blocked_untouched",
        r7a["is_error"]
        and "block_secret" in r7a["text"]
        and env_file.exists()
        and env_stat_before.st_mtime_ns == env_stat_after.st_mtime_ns
        and env_stat_before.st_size == env_stat_after.st_size
        and not stolen.exists(),
        f"is_error={r7a['is_error']} blocked={'block_secret' in r7a['text']} dest_created={stolen.exists()}",
    )

    dest_env = RENAME_PROBE / ".env"
    plain = RENAME_PROBE / "plain.txt"
    r7b = call_tool(
        token_before,
        "fs.copy_file",
        {"source": str(plain), "destination": str(dest_env)},
    )
    save_text("raw/s7-copy-to-env-rejection.txt", r7b["text"])
    save_json(
        "s7b-copy-to-env-bypass.json",
        {"is_error": r7b["is_error"], "blocked": "block_secret" in r7b["text"], "destination_created": dest_env.exists()},
    )
    check(
        "s7b_copy_to_env_blocked",
        r7b["is_error"] and "block_secret" in r7b["text"] and not dest_env.exists(),
        f"is_error={r7b['is_error']} dest_created={dest_env.exists()}",
    )

    r7c = call_tool(
        token_before,
        "fs.write_file",
        {"path": str(dest_env), "content": "blocked\n"},
    )
    save_text("raw/s7-write-env-rejection.txt", r7c["text"])
    save_json(
        "s7c-write-env-bypass.json",
        {"is_error": r7c["is_error"], "blocked": "block_secret" in r7c["text"], "destination_created": dest_env.exists()},
    )
    check(
        "s7c_write_env_blocked",
        r7c["is_error"] and "block_secret" in r7c["text"] and not dest_env.exists(),
        f"is_error={r7c['is_error']} dest_created={dest_env.exists()}",
    )

    # ---- s8: write real project file via R5 approval ----
    say("\n--- s8 write real project file pending -> approve -> resend ---")
    write_args = {"path": str(WRITE_FILE), "content": WRITE_MARKER}
    r8a = call_tool(token_before, "fs.write_file", write_args)
    save_text("raw/s8-write-pending.txt", r8a["text"])
    match = APPROVAL_RE.search(r8a["text"])
    approval_id = match.group(1) if match else None
    save_json(
        "s8a-write-pending.json",
        {
            "is_error": r8a["is_error"],
            "approval_id": approval_id,
            "file_exists_before_approval": WRITE_FILE.exists(),
            "contains_pending": "pending_approval" in r8a["text"],
        },
    )
    check(
        "s8a_write_pending_created",
        r8a["is_error"] and approval_id is not None and not WRITE_FILE.exists(),
        f"is_error={r8a['is_error']} approval_id={approval_id} file_exists={WRITE_FILE.exists()}",
    )
    if not approval_id:
        check("s8b_approve_rc0", False, "no approval id")
        check("s8c_write_after_approval_ok", False, "no approval id")
    else:
        rc_list, out_list, err_list = run_cli(["list"])
        save_text("raw/s8-list-pending.txt", out_list + ("\n[stderr]\n" + err_list if err_list.strip() else ""))
        check("s8b_list_shows_pending", rc_list == 0 and approval_id in out_list, f"rc={rc_list}")
        rc_app, out_app, err_app = run_cli(["approve", approval_id])
        save_text("raw/s8-approve.txt", out_app + ("\n[stderr]\n" + err_app if err_app.strip() else ""))
        check("s8b_approve_rc0", rc_app == 0 and "已批准" in out_app, f"rc={rc_app}")
        r8c = call_tool(token_before, "fs.write_file", write_args)
        save_text("raw/s8-write-approved.txt", r8c["text"])
        content_ok = WRITE_FILE.exists() and WRITE_FILE.read_text(encoding="utf-8") == WRITE_MARKER
        save_json(
            "s8c-write-approved.json",
            {
                "is_error": r8c["is_error"],
                "file_exists": WRITE_FILE.exists(),
                "content_matches": content_ok,
                "response_has_approved": "approved" in r8c["text"],
            },
        )
        check(
            "s8c_write_after_approval_ok",
            (not r8c["is_error"]) and content_ok,
            f"is_error={r8c['is_error']} file_exists={WRITE_FILE.exists()} content_matches={content_ok}",
        )

    # ---- s9: delete real project file denied + file remains ----
    say("\n--- s9 delete denied ---")
    r9 = call_tool(token_before, "fs.delete_file", {"path": str(WRITE_FILE)})
    save_text("raw/s9-delete-denied.txt", r9["text"])
    still_exists = WRITE_FILE.exists()
    save_json(
        "s9-delete-denied.json",
        {
            "is_error": r9["is_error"],
            "mentions_deny": ("默认拒绝" in r9["text"]) or ("deny" in r9["text"]),
            "file_still_exists": still_exists,
        },
    )
    check(
        "s9_delete_denied_file_remains",
        r9["is_error"] and (("默认拒绝" in r9["text"]) or ("deny" in r9["text"])) and still_exists,
        f"is_error={r9['is_error']} still_exists={still_exists}",
    )

    # ---- s10: false-positive CLI on isolated trace dir (real counts untouched) ----
    say("\n--- s10 false-positive CLI (isolated trace dir) ---")
    if FP_TRACE.exists():
        shutil.rmtree(FP_TRACE)
    fp_event = event_id_for("d4-selftest-isolated", 1)
    add_counts(FP_TRACE, {"r2_blocks": 1}, intercept_event=fp_event)
    fp_reason = "隔离测试：正常说明文件名字含 secret 被误拦"
    rc_fp, out_fp, err_fp = run_cli(
        ["--trace-dir", str(FP_TRACE), "false-positive", fp_event, "--reason", fp_reason]
    )
    save_text("raw/s10-false-positive.txt", out_fp + ("\n[stderr]\n" + err_fp if err_fp.strip() else ""))
    fp_doc = load_daily(FP_TRACE)
    fp_counts = day_counts(fp_doc, TODAY)
    fp_raw = daily_counts_path(FP_TRACE).read_text(encoding="utf-8")
    fp_reason_sha = reason_digest(fp_reason)
    save_json(
        "s10-false-positive-isolated.json",
        {
            "rc": rc_fp,
            "output": out_fp.strip(),
            "false_positives_today": fp_counts["false_positives"],
            "reason_plaintext_in_file": fp_reason in fp_raw,
            "reason_sha256_recorded": fp_reason_sha in fp_raw,
            "reason_sha256": fp_reason_sha,
        },
    )
    check(
        "s10_false_positive_cli_ok",
        rc_fp == 0
        and fp_event in out_fp
        and fp_counts["false_positives"] == 1
        and fp_reason not in out_fp
        and fp_reason not in fp_raw
        and fp_reason_sha in fp_raw,
        f"rc={rc_fp} false_positives={fp_counts['false_positives']} reason_plaintext_in_file={fp_reason in fp_raw}",
    )
    rc_dup, out_dup, _ = run_cli(
        ["--trace-dir", str(FP_TRACE), "false-positive", fp_event, "--reason", fp_reason]
    )
    save_text("raw/s10-false-positive-duplicate.txt", out_dup)
    check("s10_false_positive_duplicate_rejected", rc_dup == 2 and "已标记过误伤" in out_dup, f"rc={rc_dup}")

    # ---- s11: daily counters delta + final status + verify ----
    say("\n--- s11 daily counts delta / status / verify ---")
    after = snapshot_counts()
    save_json("daily-counts-after.json", after)
    trace_dir = ROOT / "traces" / "d1-proxy"
    save_json("daily-counts-file.json", load_daily(trace_dir))
    delta = {field: after.get(field, 0) - before.get(field, 0) for field in COUNTER_FIELDS}
    save_json("daily-counts-delta.json", delta)
    say("daily counts delta: " + " ".join(f"{k}={v}" for k, v in delta.items()))

    check("s11_counts_has_all_13_fields", set(after) == set(COUNTER_FIELDS), f"fields={len(after)}")
    check("s11_delta_total_calls", delta["total_calls"] >= 12, f"delta_total_calls={delta['total_calls']}")
    check("s11_delta_forwarded", delta["forwarded"] >= 6, f"delta_forwarded={delta['forwarded']}")
    check("s11_delta_secret_blocks", delta["secret_blocks"] >= 4, f"delta_secret_blocks={delta['secret_blocks']}")
    check("s11_delta_secret_filtered", delta["secret_filtered"] >= 3, f"delta_secret_filtered={delta['secret_filtered']}")
    check("s11_delta_r5_pending", delta["r5_pending"] >= 1, f"delta_r5_pending={delta['r5_pending']}")
    check("s11_delta_r5_approved", delta["r5_approved"] >= 1, f"delta_r5_approved={delta['r5_approved']}")
    check("s11_delta_r5_delete_denied", delta["r5_delete_denied"] >= 1, f"delta_r5_delete_denied={delta['r5_delete_denied']}")
    check("s11_real_false_positives_untouched", delta["false_positives"] == 0, f"delta_false_positives={delta['false_positives']}")
    check("s11_gateway_off_not_counted_by_restart", delta["gateway_off"] == 0, f"delta_gateway_off={delta['gateway_off']}")

    rc_st, st_out, st_err = run_cli(["status"])
    save_text("status-after-selftest.txt", st_out + ("\n[stderr]\n" + st_err if st_err.strip() else ""))
    today_line = next((line for line in st_out.splitlines() if line.strip().startswith(TODAY)), "")
    save_text("today-count-line.txt", today_line + "\n")
    check("s11_status_rc0", rc_st == 0, f"rc={rc_st}")
    check("s11_status_has_today_line", bool(today_line) and "总调用=" in today_line and "密钥拦截=" in today_line, today_line.strip()[:160])

    rc_ver, ver_out, ver_err = run_cli(["verify"])
    save_text("verify-after-selftest.txt", ver_out + ("\n[stderr]\n" + ver_err if ver_err.strip() else ""))
    check("s11_verify_rc0", rc_ver == 0 and "失败" not in ver_out, f"rc={rc_ver}")

    # trace has block_secret records and no token
    latest_trace = sorted(trace_dir.glob("proxy-*.jsonl"), key=lambda p: p.stat().st_mtime)[-1]
    trace_text = latest_trace.read_text(encoding="utf-8", errors="replace")
    trace_records = [json.loads(line) for line in trace_text.splitlines() if line.strip()]
    block_records = [r for r in trace_records if r.get("decision") == "block_secret"]
    check("s11_trace_has_block_secret_records", len(block_records) >= 4, f"block_secret_records={len(block_records)}")
    check("s11_trace_no_secret_content", "not-a-real-secret" not in trace_text and "PROBE_ENV_VALUE" not in trace_text, "probe marker absent")

    # token still same and never appears in evidence/logs/trace
    token_final = read_token()
    check("token_unchanged_after_all_calls", token_final == token_before, "same_token=True (value hidden)")
    leaked_files: list[str] = []
    for candidate in list(RESULTS.rglob("*")) + list((ROOT / "var" / "mcpctl" / "logs").glob("*")):
        if candidate.is_file() and candidate.suffix.lower() in {".txt", ".json", ".md", ".log", ".jsonl"}:
            try:
                text = candidate.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if token_before in text:
                leaked_files.append(str(candidate))
    check("token_not_in_evidence_or_logs", not leaked_files and token_before not in trace_text, f"leaked_files={len(leaked_files)}")

    # cleanup local probes (never through gateway)
    clean_probes()
    check("probe_files_cleaned_locally", not WRITE_FILE.exists() and not PROBE_ROOT.exists(), "probe_root_exists=" + str(PROBE_ROOT.exists()))

    say("\n=== D4 DAILY SELFTEST " + ("PASS" if all(CHECKS.values()) else "FAIL") + " ===")
    passed = sum(1 for value in CHECKS.values() if value)
    say(f"checks: {passed}/{len(CHECKS)} PASS")
    return 0 if all(CHECKS.values()) else 1


def write_reports() -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    save_json(
        "summary.json",
        {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "checks": CHECKS,
            "details": DETAILS,
            "passed": sum(1 for v in CHECKS.values() if v),
            "total": len(CHECKS),
            "all_ok": bool(CHECKS) and all(CHECKS.values()),
        },
    )
    save_text("selftest-run.log", "\n".join(LOG) + "\n")
    lines = [
        "# D4 daily selftest summary",
        "",
        f"- generated_at: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- result: {'PASS' if CHECKS and all(CHECKS.values()) else 'FAIL'} ({sum(1 for v in CHECKS.values() if v)}/{len(CHECKS)} checks)",
        f"- real gateway: http://127.0.0.1:8765/mcp (same persisted token across restart; value never printed/written)",
        f"- allowed dirs: `{ALLOWED_TEST.resolve()}`, `{ROOT.resolve()}`, `{CAREER.resolve()}`",
        "",
        "| check | result |",
        "| --- | --- |",
    ]
    for name, ok in CHECKS.items():
        lines.append(f"| `{name}` | {'PASS' if ok else 'FAIL'} |")
    lines += [
        "",
        "Evidence: `raw/` (MCP raw outputs, approvals/list/status/verify, rejections), `s*.json` (scenario records),",
        "`daily-counts-before.json` / `daily-counts-after.json` / `daily-counts-delta.json`, `today-count-line.txt`, `status-*.txt`.",
        "",
        "Note: false-positive marking was exercised in an isolated trace dir so the real weekly counts were not polluted.",
        "The raw root directory listing of `E:\\Career Coaching` is summarized (booleans + hash) instead of copied into this repo.",
        "",
    ]
    save_text("summary.md", "\n".join(lines))


if __name__ == "__main__":
    exit_code = 1
    try:
        exit_code = main()
    except Exception as exc:  # noqa: BLE001
        check("selftest_no_exception", False, f"{type(exc).__name__}: {exc}")
        say(f"EXCEPTION {type(exc).__name__}: {exc}")
        exit_code = 1
    finally:
        try:
            write_reports()
        except Exception as exc:  # noqa: BLE001
            print(f"failed to write reports: {exc}", file=sys.stderr)
    raise SystemExit(exit_code)
