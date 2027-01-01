"""D5 tests: local interactive console (Loopback only, token/Origin guards, real data, actions)."""
from __future__ import annotations

import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gateway import console, ctl  # noqa: E402
from gateway.daily_metrics import (  # noqa: E402
    DAILY_FILE_NAME,
    add_counts,
    daily_counts_path,
    day_counts,
    event_id_for,
    load_daily,
    mark_false_positive,
    record_count,
)
from gateway.proxy import ProxyTraceWriter, load_or_create_token, load_proxy_config  # noqa: E402
from gateway.write_governance import (  # noqa: E402
    PREVIEW_EDIT_LIMIT,
    PREVIEW_TEXT_LIMIT,
    WriteGovernanceEngine,
    build_approval_preview,
    preview_file_path,
    preview_root_for,
    write_args_digest,
)

SECRET_MARKER = "D5-秘密正文内容-marker-123"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _write_config(base: Path, *, trace_dir: Path | None = None, tools: dict | None = None) -> Path:
    allowed = base / "allowed"
    allowed.mkdir(parents=True, exist_ok=True)
    document = ctl.default_config_document([str(allowed)], mode="enforce", tools=tools)
    document["gateway"]["trace_dir"] = str(trace_dir or (base / "traces"))
    path = base / "local.config.json"
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _make_engine(cfg, trace: Path, *, preview_base: Path | None = None) -> WriteGovernanceEngine:
    preview_dir = preview_root_for(trace, base=preview_base) if preview_base is not None else preview_root_for(trace)
    return WriteGovernanceEngine(cfg.governance.r5, mode="enforce", trace_dir=trace, preview_dir=preview_dir)


def _pending(engine: WriteGovernanceEngine, path: str, content: str, *, tool: str = "fs.write_file"):
    arguments = {"path": path, "content": content}
    decision = engine.evaluate_write(
        tool, "write_file", arguments, write_args_digest(tool, arguments)
    )
    return decision


# ---------------------------------------------------------------------------
# preview storage for pending approvals (D5 本机待审批预览)
# ---------------------------------------------------------------------------


class ApprovalPreviewTests(unittest.TestCase):
    def test_build_preview_variants_and_truncation(self) -> None:
        long_text = "A" * (PREVIEW_TEXT_LIMIT + 50)
        write_preview = build_approval_preview("fs.write_file", {"path": "a.txt", "content": long_text})
        self.assertEqual(write_preview["kind"], "text")
        self.assertEqual(len(write_preview["text"]), PREVIEW_TEXT_LIMIT)
        self.assertTrue(write_preview["truncated"])
        self.assertEqual(write_preview["total_chars"], len(long_text))

        append_preview = build_approval_preview("fs.append_file", {"path": "a.txt", "content": "更多"})
        self.assertEqual(append_preview["kind"], "text")
        self.assertFalse(append_preview["truncated"])

        edits = [{"oldText": "old-" + "x" * 10, "newText": "new"}]
        edit_preview = build_approval_preview("fs.edit_file", {"path": "a.txt", "edits": edits})
        self.assertEqual(edit_preview["kind"], "edits")
        self.assertEqual(len(edit_preview["edits"]), 1)
        self.assertIn("old-", edit_preview["edits"][0]["old"])
        self.assertEqual(edit_preview["edits"][0]["new"], "new")

        long_edits = [{"oldText": "o" * (PREVIEW_EDIT_LIMIT + 5), "newText": "n"} for _ in range(6)]
        edit_trunc = build_approval_preview("fs.edit_file", {"path": "a.txt", "edits": long_edits})
        self.assertEqual(len(edit_trunc["edits"]), 4)
        self.assertEqual(edit_trunc["edits_total"], 6)
        self.assertTrue(edit_trunc["truncated"])
        self.assertTrue(edit_trunc["edits"][0]["old_truncated"])
        self.assertEqual(len(edit_trunc["edits"][0]["old"]), PREVIEW_EDIT_LIMIT)

        move_preview = build_approval_preview("fs.move_file", {"source": "a.txt", "destination": "b.txt"})
        self.assertEqual(move_preview, {"kind": "paths", "label": "移动", "source": "a.txt", "destination": "b.txt"})
        copy_preview = build_approval_preview("fs.copy_file", {"source": "a.txt", "destination": "c.txt"})
        self.assertEqual(copy_preview["label"], "复制")
        mkdir_preview = build_approval_preview("fs.create_directory", {"path": "sub/dir"})
        self.assertEqual(mkdir_preview, {"kind": "paths", "label": "新建目录", "source": None, "destination": "sub/dir"})
        self.assertIsNone(build_approval_preview("fs.read_text_file", {"path": "a.txt"}))

    def test_preview_dir_is_outside_trace_dir_and_content_not_in_sqlite_or_chain(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            trace = base / "traces"
            trace.mkdir()
            preview_base = base / "previewbase"
            config = _write_config(base, trace_dir=trace)
            cfg = load_proxy_config(config)
            engine = _make_engine(cfg, trace, preview_base=preview_base)
            decision = _pending(engine, "note.txt", SECRET_MARKER)
            self.assertEqual(decision.action, "await_approval")
            self.assertIsNotNone(decision.approval_id)

            preview_dir = preview_root_for(trace, base=preview_base)
            self.assertFalse(str(preview_dir.resolve()).startswith(str(trace.resolve())))
            preview_file = preview_file_path(preview_dir, decision.approval_id)
            self.assertTrue(preview_file.exists())
            data = json.loads(preview_file.read_text(encoding="utf-8"))
            self.assertEqual(data["schema"], "d5-approval-preview-v1")
            self.assertEqual(data["approval_id"], decision.approval_id)
            self.assertEqual(data["kind"], "text")
            self.assertEqual(data["text"], SECRET_MARKER)

            for artifact in (
                trace / "r5-approvals.sqlite3",
                trace / "r5-approval-chain.jsonl",
            ):
                self.assertTrue(artifact.exists(), str(artifact))
                self.assertNotIn(SECRET_MARKER, artifact.read_text(encoding="utf-8", errors="replace"))

    def test_preview_dropped_on_approve_deny_and_expire(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            trace = base / "traces"
            trace.mkdir()
            preview_base = base / "previewbase"
            config = _write_config(base, trace_dir=trace)
            cfg = load_proxy_config(config)
            engine = _make_engine(cfg, trace, preview_base=preview_base)
            preview_dir = preview_root_for(trace, base=preview_base)

            d1 = _pending(engine, "one.txt", "first-body")
            p1 = preview_file_path(preview_dir, d1.approval_id)
            self.assertTrue(p1.exists())
            result = engine.decide_local(d1.approval_id, approve=True, by="test")
            self.assertTrue(result["ok"], result)
            self.assertFalse(p1.exists())

            d2 = _pending(engine, "two.txt", "second-body")
            p2 = preview_file_path(preview_dir, d2.approval_id)
            self.assertTrue(p2.exists())
            result = engine.decide_local(d2.approval_id, approve=False, by="test")
            self.assertTrue(result["ok"], result)
            self.assertFalse(p2.exists())

            # Pending reissued for the same args after deny? denial_ttl blocks it; use a new path.
            d3 = _pending(engine, "three.txt", "third-body")
            p3 = preview_file_path(preview_dir, d3.approval_id)
            self.assertTrue(p3.exists())
            # Force the pending request to look expired, then a local decision expires it.
            import sqlite3

            conn = sqlite3.connect(str(trace / "r5-approvals.sqlite3"))
            try:
                conn.execute(
                    "UPDATE approvals SET expires_at = ? WHERE approval_id = ?",
                    (time.time() - 5.0, d3.approval_id),
                )
                conn.commit()
            finally:
                conn.close()
            expired = engine.decide_local(d3.approval_id, approve=True, by="test")
            self.assertFalse(expired["ok"])
            self.assertIn("已过期", expired["error"])
            self.assertFalse(p3.exists())

    def test_preview_mtime_pruned_after_retention(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            trace = base / "traces"
            trace.mkdir()
            preview_base = base / "previewbase"
            config = _write_config(base, trace_dir=trace)
            cfg = load_proxy_config(config)
            engine = _make_engine(cfg, trace, preview_base=preview_base)
            preview_dir = preview_root_for(trace, base=preview_base)
            d1 = _pending(engine, "old.txt", "old-body")
            p1 = preview_file_path(preview_dir, d1.approval_id)
            self.assertTrue(p1.exists())
            old = time.time() - (float(cfg.governance.r5.request_ttl_s) + 600.0)
            os.utime(p1, (old, old))
            # A different pending write triggers pruning of stale preview files.
            d2 = _pending(engine, "new.txt", "new-body")
            self.assertFalse(p1.exists())
            self.assertTrue(preview_file_path(preview_dir, d2.approval_id).exists())


# ---------------------------------------------------------------------------
# HTTP console: security guards + real data + actions
# ---------------------------------------------------------------------------


class ConsoleHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.preview_base = self.base / "previewbase"
        self._env = mock.patch.dict(
            os.environ, {"MCP_GATEWAY_R5_PREVIEW_DIR": str(self.preview_base)}
        )
        self._env.start()
        self.trace_dir = self.base / "traces"
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.state_dir = self.base / "state"
        self.token_file = self.base / "probe-token"
        self.proxy_token, _ = load_or_create_token(self.token_file)
        self.config_path = _write_config(self.base, trace_dir=self.trace_dir)
        self.cfg = load_proxy_config(self.config_path)
        self.engine = WriteGovernanceEngine(
            self.cfg.governance.r5,
            mode="enforce",
            trace_dir=self.trace_dir,
            preview_dir=preview_root_for(self.trace_dir),
        )
        self.app = console.ConsoleApp(
            config_path=self.config_path,
            cfg=self.cfg,
            trace_dir=self.trace_dir,
            state_dir=self.state_dir,
            token_file=self.token_file,
            proxy_port=8765,
            console_port=0,
        )
        self.app._autostart_cache = (time.time() + 3600, "未注册（测试）")
        self.server = console.create_console_server(self.app, port=0)
        self.port = int(self.server.server_address[1])
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self._env.stop()
        self._tmp.cleanup()

    # -- helpers -----------------------------------------------------------

    def _req(self, method: str, path: str, *, headers: dict | None = None, body: bytes | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, dict(resp.getheaders()), data
        finally:
            conn.close()

    def _api_headers(self, **extra) -> dict:
        headers = {
            "X-Console-Token": self.app.token,
            "Origin": self.origin,
            "Content-Type": "application/json",
        }
        headers.update(extra)
        return headers

    def _get_state(self) -> dict:
        status, headers, data = self._req("GET", "/api/state", headers={"X-Console-Token": self.app.token})
        self.assertEqual(status, 200, data[:300])
        return json.loads(data.decode("utf-8"))

    def _post(self, path: str, payload: dict | None = None, *, headers: dict | None = None):
        raw = json.dumps(payload or {}).encode("utf-8")
        status, hdrs, data = self._req(
            "POST", path, headers=headers if headers is not None else self._api_headers(), body=raw
        )
        try:
            parsed = json.loads(data.decode("utf-8"))
        except Exception:  # noqa: BLE001
            parsed = {"raw": data.decode("utf-8", "replace")}
        return status, hdrs, parsed

    # -- security ----------------------------------------------------------

    def test_state_requires_token_and_checks_host_origin(self) -> None:
        status, _h, data = self._req("GET", "/api/state")
        self.assertEqual(status, 401)
        self.assertEqual(json.loads(data.decode())["code"], "unauthorized")

        status, _h, data = self._req("GET", "/api/state", headers={"X-Console-Token": "wrong"})
        self.assertEqual(status, 401)

        status, _h, data = self._req(
            "GET", "/api/state", headers={"X-Console-Token": self.app.token, "Host": "evil.example:80"}
        )
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(data.decode())["code"], "forbidden_host")

        status, _h, data = self._req(
            "GET",
            "/api/state",
            headers={"X-Console-Token": self.app.token, "Origin": "http://evil.example"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(data.decode())["code"], "forbidden_origin")

        status, _h, data = self._req("OPTIONS", "/api/state")
        self.assertEqual(status, 403)

    def test_post_requires_token_origin_and_json_content_type(self) -> None:
        aid = "apr-deadbeef"
        # Missing Origin
        status, _h, out = self._post(
            f"/api/approvals/{aid}/approve", {}, headers={"X-Console-Token": self.app.token, "Content-Type": "application/json"}
        )
        self.assertEqual(status, 403)
        self.assertEqual(out["code"], "forbidden_origin")
        # Cross origin
        status, _h, out = self._post(
            f"/api/approvals/{aid}/approve",
            {},
            headers={
                "X-Console-Token": self.app.token,
                "Origin": "http://evil.example",
                "Content-Type": "application/json",
            },
        )
        self.assertEqual(status, 403)
        # Missing token
        status, _h, out = self._post(
            f"/api/approvals/{aid}/approve",
            {},
            headers={"Origin": self.origin, "Content-Type": "application/json"},
        )
        self.assertEqual(status, 401)
        # Non-JSON content type with body
        status, _h, out = self._post(
            f"/api/approvals/{aid}/approve",
            {"x": 1},
            headers={
                "X-Console-Token": self.app.token,
                "Origin": self.origin,
                "Content-Type": "text/plain",
            },
        )
        self.assertEqual(status, 415)
        # Unknown path with valid auth
        status, _h, out = self._post("/api/unknown", {})
        self.assertEqual(status, 404)

    def test_page_is_offline_ui_without_demo_controls(self) -> None:
        status, headers, data = self._req("GET", "/")
        self.assertEqual(status, 200)
        html = data.decode("utf-8")
        self.assertIn('meta name="console-token" content="' + self.app.token + '"', html)
        self.assertIn("default-src 'self'", headers.get("Content-Security-Policy", ""))
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertNotIn("__CONSOLE_TOKEN__", html)
        self.assertNotIn(self.proxy_token, html)
        for forbidden in ("模拟一次豆包调用", "fonts.googleapis", "fonts.gstatic", "cdn.", "http://", "https://"):
            self.assertNotIn(forbidden, html, forbidden)
        # The page reads real data only; no demo-only controls.
        self.assertIn("暂停刷新", html)
        self.assertIn("标记误伤", html)

        status, _h, data = self._req("GET", "/", headers={"Host": "evil.example"})
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(data.decode())["code"], "forbidden_host")

    # -- real data ---------------------------------------------------------

    def test_state_reflects_daily_governance_approvals_and_traces(self) -> None:
        today = time.strftime("%Y-%m-%d")
        record_count(self.trace_dir, "total_calls", 3)
        record_count(self.trace_dir, "forwarded", 2)
        event_id = event_id_for("run-d5-state", 1)
        add_counts(
            self.trace_dir,
            {"r1_cache": 1, "r2_blocks": 1},
            intercept_event=event_id,
        )
        (self.trace_dir / "governance-status.json").write_text(
            json.dumps(
                {
                    "generated_at": "2027-01-01T10:00:00+08:00",
                    "mode": "enforce",
                    "rule_hits": {"R1": 4, "R2": 2, "R3": 1},
                    "action_counts": {"forward": 6, "cache": 4, "block": 2},
                    "current_window": {
                        "r3": {
                            "max_calls_per_minute": 120,
                            "max_calls_per_hour": 1800,
                            "minute_calls": 5,
                            "hour_calls": 42,
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        writer = ProxyTraceWriter(self.trace_dir, run_id="proxy-d5-state")
        writer.record(
            offered=["fs.read_text_file", "fs.write_file"],
            chosen="fs.read_text_file",
            arguments={"path": "README.md"},
            result_payload={"content": [{"type": "text", "text": "hello"}]},
            latency_ms=12,
            decision="halt_duplicate",
            outcome="success",
            upstream="fs",
            upstream_tool="read_text_file",
            action="cache",
            rule="R1",
            window_summary={"window_size": 16},
            event_id=event_id,
        )
        writer.close()
        decision = _pending(self.engine, "report.txt", SECRET_MARKER)

        state = self._get_state()
        self.assertEqual(state["schema"], "d5-console-state-v1")
        self.assertEqual(state["meta"]["today_date"], today)
        self.assertEqual(state["today"]["counts"], day_counts(load_daily(self.trace_dir), today))
        self.assertEqual(state["today"]["total"], 3)
        self.assertEqual(state["today"]["forwarded"], 2)
        self.assertEqual(state["today"]["cache"], 1)
        self.assertEqual(state["today"]["blocked"], 1)
        self.assertEqual(state["today"]["pending_live"], 1)
        self.assertEqual(len(state["daily"]), 7)
        self.assertTrue(state["daily"][-1]["is_today"])
        self.assertEqual(state["daily"][-1]["total"], 3)

        self.assertEqual(state["governance"]["mode"], "enforce")
        self.assertEqual(state["governance"]["rule_hits"], {"R1": 4, "R2": 2, "R3": 1})
        self.assertEqual(state["governance"]["r3"]["minute_calls"], 5)
        self.assertEqual(state["governance"]["r3"]["max_minute"], 120)
        self.assertEqual(state["rules"]["R5"]["approval_ttl_s"], float(self.cfg.governance.r5.approval_ttl_s))

        pending = state["approvals"]["pending"]
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["approval_id"], decision.approval_id)
        self.assertEqual(pending[0]["tool"], "fs.write_file")
        self.assertEqual(pending[0]["tier"], "medium")
        self.assertEqual(pending[0]["tier_label"], "中风险")
        self.assertFalse(pending[0]["preview"]["truncated"])
        self.assertEqual(pending[0]["preview"]["kind"], "text")
        self.assertEqual(pending[0]["preview"]["text"], SECRET_MARKER)
        self.assertTrue(pending[0]["preview_available"])
        self.assertIn("report.txt", pending[0]["path"])
        labels = [fact[0] for fact in pending[0]["facts"]]
        self.assertIn("内容长度", labels)
        self.assertIn("args_hash", labels)
        self.assertTrue(pending[0]["why"])
        self.assertGreater(pending[0]["expires_in_s"], 0)
        self.assertEqual(state["approvals"]["counts"]["pending"], 1)

        rows = state["traces"]["rows"]
        cache_rows = [r for r in rows if r["act"] == "cache" and r["tool"].endswith("read_text_file")]
        self.assertTrue(cache_rows, rows[:3])
        cache_row = cache_rows[0]
        self.assertTrue(cache_row["markable"])
        self.assertEqual(cache_row["event_id"], event_id)
        self.assertTrue(cache_row["args_hash"])
        self.assertIn("R1", cache_row["rule"] or "")
        self.assertEqual(cache_row["latency_label"], "12 ms")
        # Pending approval shows up in traces as an approval row via chain (or proxy record absent).
        self.assertGreaterEqual(state["traces"]["counts"]["all"], 1)
        self.assertTrue(state["side"]["chain"]["ok"], state["side"]["chain"])
        self.assertEqual(state["side"]["tools"]["exposed_total"], 2)
        self.assertEqual(state["side"]["tools"]["write_tiered"], 1)
        self.assertIn(str(self.base / "allowed"), [d["path"] for d in state["side"]["allowed_dirs"]])
        self.assertEqual(state["side"]["system"]["delete_default"], "默认拒绝")
        self.assertTrue(state["side"]["system"]["trace_rel"])
        self.assertEqual(state["side"]["tiers"]["write"], "需批准")
        self.assertEqual(state["side"]["tiers"]["delete"], "拒绝")
        # Real proxy token value never appears in the state payload.
        self.assertNotIn(self.proxy_token, json.dumps(state, ensure_ascii=False))

        # False-positive marking needs a reason and only stores SHA-256.
        status, _h, out = self._post("/api/false-positive", {"event_id": event_id, "reason": "  "})
        self.assertEqual(status, 400)
        self.assertFalse(out["ok"])
        reason = "正常说明文件被 R1 回填误判"
        status, _h, out = self._post("/api/false-positive", {"event_id": event_id, "reason": reason})
        self.assertEqual(status, 200, out)
        self.assertTrue(out["ok"])
        raw_daily = (self.trace_dir / DAILY_FILE_NAME).read_text(encoding="utf-8")
        self.assertNotIn(reason, raw_daily)
        # Second call is rejected as already marked.
        status, _h, out = self._post("/api/false-positive", {"event_id": event_id, "reason": reason})
        self.assertEqual(status, 400)
        self.assertIn("已标记过误伤", out["error"])

        state2 = self._get_state()
        marked_row = next(r for r in state2["traces"]["rows"] if r["key"] == cache_row["key"])
        self.assertTrue(marked_row["marked_fp"])
        self.assertEqual(state2["today"]["fp"], state2["today"]["counts"]["false_positives"])
        self.assertGreaterEqual(state2["today"]["fp"], 1)

    # -- approve / deny ----------------------------------------------------

    def test_history_trace_rows_stay_below_new_observed_calls(self) -> None:
        common = dict(
            offered=["fs.read_text_file"],
            chosen="fs.read_text_file",
            arguments={"path": "README.md"},
            result_payload={"content": [{"type": "text", "text": "hello"}]},
            latency_ms=5,
            decision="forward",
            outcome="success",
            upstream="fs",
            upstream_tool="read_text_file",
            action="forward",
        )
        writer = ProxyTraceWriter(self.trace_dir, run_id="proxy-d5-order")
        writer.record(**common)
        writer.close()
        state1 = self._get_state()
        old1 = next(r for r in state1["traces"]["rows"] if r["key"] == "px:proxy-d5-order:1")
        self.assertEqual(old1["time_label"], "#1")
        old_sort = old1["sort_epoch"]

        writer2 = ProxyTraceWriter(self.trace_dir, run_id="proxy-d5-order")
        writer2.record(**common)
        writer2.close()
        # Simulate a long-lived live proxy file whose mtime jumps forward on append.
        future = time.time() + 30
        os.utime(writer2.path, (future, future))
        state2 = self._get_state()
        rows = state2["traces"]["rows"]
        keys = [r["key"] for r in rows]
        self.assertLess(
            keys.index("px:proxy-d5-order:2"),
            keys.index("px:proxy-d5-order:1"),
            keys,
        )
        new_row = next(r for r in rows if r["key"] == "px:proxy-d5-order:2")
        old2 = next(r for r in rows if r["key"] == "px:proxy-d5-order:1")
        self.assertNotEqual(new_row["time_label"], "#2")
        self.assertEqual(old2["time_label"], "#1")
        self.assertEqual(old2["sort_epoch"], old_sort)
        self.assertTrue(state2["side"]["chain"]["ok"], state2["side"]["chain"])

    def test_approve_and_deny_flow_through_engine_and_counters(self) -> None:
        today = time.strftime("%Y-%m-%d")
        d1 = _pending(self.engine, "approve-me.txt", SECRET_MARKER)
        d2 = _pending(self.engine, "deny-me.txt", "deny-body")
        preview_dir = preview_root_for(self.trace_dir)
        p1 = preview_file_path(preview_dir, d1.approval_id)
        p2 = preview_file_path(preview_dir, d2.approval_id)
        self.assertTrue(p1.exists() and p2.exists())

        # Bad id format -> 400; unknown id -> 404; not-yet-decided actions are guarded.
        status, _h, out = self._post("/api/approvals/not-an-approval/approve", {})
        self.assertEqual(status, 400)
        status, _h, out = self._post("/api/approvals/apr-deadbeef/approve", {})
        self.assertEqual(status, 404)

        # Approve A through the HTTP console (same out-of-band engine as mcpctl).
        status, _h, out = self._post(f"/api/approvals/{d1.approval_id}/approve", {"note": "ok via console"})
        self.assertEqual(status, 200, out)
        self.assertTrue(out["ok"])
        self.assertEqual(out["action"], "approved")
        self.assertFalse(p1.exists())

        # Re-deciding A is a conflict.
        status, _h, out = self._post(f"/api/approvals/{d1.approval_id}/approve", {})
        self.assertEqual(status, 409)
        self.assertFalse(out["ok"])

        # Deny B.
        status, _h, out = self._post(f"/api/approvals/{d2.approval_id}/deny", {})
        self.assertEqual(status, 200, out)
        self.assertTrue(out["ok"])
        self.assertEqual(out["action"], "denied")
        self.assertFalse(p2.exists())

        # Approve A again after deny -> 409 for B as well.
        status, _h, out = self._post(f"/api/approvals/{d2.approval_id}/approve", {})
        self.assertEqual(status, 409)

        state = self._get_state()
        self.assertEqual(state["approvals"]["pending"], [])
        counts = state["approvals"]["counts"]
        self.assertEqual(counts["pending"], 0)
        self.assertEqual(counts["approved"], 1)
        self.assertEqual(counts["denied"], 1)
        today_counts = day_counts(load_daily(self.trace_dir), today)
        self.assertEqual(today_counts["r5_approved"], 1)
        self.assertEqual(today_counts["r5_denied"], 1)
        self.assertEqual(state["today"]["counts"]["r5_approved"], today_counts["r5_approved"])
        self.assertEqual(state["today"]["counts"]["r5_denied"], today_counts["r5_denied"])

        # Trace list contains local approval decisions (approved + denied rows).
        approval_rows = [r for r in state["traces"]["rows"] if r["act"] == "approval"]
        descs = " | ".join(r["desc"] for r in approval_rows)
        self.assertIn(d1.approval_id, descs)
        self.assertIn(d2.approval_id, descs)
        approved_row = next(r for r in approval_rows if r["approval_id"] == d1.approval_id and "批准" in r["desc"])
        self.assertEqual(approved_row["rule"], "R5")
        self.assertTrue(approved_row["args_hash"])

    def test_service_action_validation_only(self) -> None:
        result = self.app.service_action("bogus")
        self.assertFalse(result["ok"])
        self.assertEqual(result["rc"], 2)

    def test_service_post_redacts_token_and_reports_rc(self) -> None:
        fake = {"ok": True, "rc": 0, "output": "ok"}

        def fake_start(ns):
            print("started; leaked token should be redacted:")
            print(self.proxy_token)
            return 0

        with mock.patch.object(ctl, "cmd_start", side_effect=fake_start):
            status, _h, out = self._post("/api/service/start", {})
        self.assertEqual(status, 200)
        self.assertTrue(out["ok"])
        self.assertNotIn(self.proxy_token, out["output"])
        self.assertIn("REDACTED", out["output"])

    # -- snapshot consistency ---------------------------------------------

    def test_kpi_formula_and_pending_counts_match_daily_and_status(self) -> None:
        record_count(self.trace_dir, "total_calls", 4)
        record_count(self.trace_dir, "forwarded", 1)
        add_counts(
            self.trace_dir,
            {"r2_blocks": 1, "r3_blocks": 1, "secret_blocks": 1, "r5_denied": 1, "r5_delete_denied": 1, "r1_cache": 1},
        )
        state = self._get_state()
        t = state["today"]
        c = t["counts"]
        self.assertEqual(t["total"], c["total_calls"])
        self.assertEqual(t["forwarded"], c["forwarded"])
        self.assertEqual(t["cache"], c["r1_cache"])
        self.assertEqual(
            t["blocked"],
            c["r2_blocks"] + c["r3_blocks"] + c["secret_blocks"] + c["r5_denied"] + c["r5_delete_denied"],
        )
        self.assertEqual(t["pending_live"], state["approvals"]["counts"]["pending"])
        today = time.strftime("%Y-%m-%d")
        self.assertEqual(c, day_counts(load_daily(self.trace_dir), today))


# ---------------------------------------------------------------------------
# CLI surface: mcpctl console
# ---------------------------------------------------------------------------


class D5CliTests(unittest.TestCase):
    def test_help_lists_console_subcommand(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "mcpctl.py"), "--help"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("console", proc.stdout)
        self.assertIn("控制台", proc.stdout)

    def test_console_cli_prints_address_without_token(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            trace_dir = base / "traces"
            trace_dir.mkdir()
            config = _write_config(base, trace_dir=trace_dir)
            token_file = base / "probe-token"
            token, _ = load_or_create_token(token_file)
            port = _free_port()
            env = dict(os.environ)
            env["PYTHONIOENCODING"] = "utf-8"
            env["MCP_GATEWAY_R5_PREVIEW_DIR"] = str(base / "previewbase")
            proc = subprocess.Popen(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "mcpctl.py"),
                    "--config",
                    str(config),
                    "--port",
                    str(_free_port()),
                    "--state-dir",
                    str(base / "state"),
                    "--trace-dir",
                    str(trace_dir),
                    "--token-file",
                    str(token_file),
                    "console",
                    "--no-open",
                    "--port",
                    str(port),
                ],
                cwd=str(ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
            lines: list[str] = []
            try:
                deadline = time.time() + 25
                while time.time() < deadline:
                    line = proc.stdout.readline()
                    if not line:
                        if proc.poll() is not None:
                            break
                        continue
                    lines.append(line.rstrip("\n"))
                    if "地址:" in line:
                        break
                self.assertTrue(any("地址: http://127.0.0.1:" + str(port) + "/" in ln for ln in lines), lines)
                joined = "\n".join(lines)
                self.assertNotIn(token, joined)
                self.assertNotIn(token, proc.stderr.read() if proc.poll() is not None else "")
                self.assertIn("仅本机", joined)
                # Page must be reachable on loopback.
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    conn.request("GET", "/")
                    resp = conn.getresponse()
                    body = resp.read().decode("utf-8")
                    self.assertEqual(resp.status, 200)
                    self.assertIn('meta name="console-token"', body)
                    self.assertNotIn(token, body)
                finally:
                    conn.close()
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
                for stream in (proc.stdout, proc.stderr):
                    try:
                        stream.close()
                    except Exception:  # noqa: BLE001
                        pass

    def test_run_console_missing_config_returns_2(self) -> None:
        import io
        from contextlib import redirect_stdout

        out = io.StringIO()
        with redirect_stdout(out):
            rc = console.run_console(
                type(
                    "Args",
                    (),
                    {
                        "config": str(ROOT / "no-such-config-d5.json"),
                        "trace_dir": None,
                        "state_dir": None,
                        "token_file": None,
                        "console_port": 8766,
                        "port": 8765,
                        "task_name": "MCPGatewayDaily",
                        "no_open": True,
                    },
                )()
            )
        self.assertEqual(rc, 2)
        self.assertIn("未找到本地配置", out.getvalue())


if __name__ == "__main__":
    unittest.main()
