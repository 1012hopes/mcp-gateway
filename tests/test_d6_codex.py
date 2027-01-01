"""D6 tests: X-MCP-Client tagging, Codex config generator, per-client metrics/UI."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp import types  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from gateway import client_tag, console, ctl  # noqa: E402
from gateway.daily_metrics import (  # noqa: E402
    COUNTER_FIELDS,
    DAILY_SCHEMA,
    add_counts,
    daily_counts_path,
    daily_rows,
    day_client_counts,
    day_counts,
    format_client_line,
    load_daily,
    record_count,
)
from gateway.governance import GovernanceConfig  # noqa: E402
from gateway.proxy import (  # noqa: E402
    ProxyCatalog,
    ProxyConfig,
    ProxyRuntime,
    ProxyUpstreamSpec,
    filter_tools,
    load_proxy_config,
)
from gateway.secret_guard import SecretGuardConfig  # noqa: E402
from gateway.write_governance import (  # noqa: E402
    R5Config,
    ApprovalStore,
    WriteGovernanceEngine,
    WritePolicy,
    preview_root_for,
    write_args_digest,
)

APPROVAL_ID_RE = __import__("re").compile(r"approval_id=(apr-[0-9a-f]+)")


def _result(text: str, *, is_error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content=None,
        is_error=is_error,
    )


def _text(result: types.CallToolResult) -> str:
    return "\n".join(
        block.text for block in result.content if isinstance(block, types.TextContent)
    )


class _FakeUpstream:
    name = "fs"

    def __init__(self, results: dict[str, str] | None = None) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.results = results or {}

    async def call_tool(self, original_name: str, arguments):
        self.calls.append((original_name, dict(arguments or {})))
        return _result(self.results.get(original_name, f"ok:{original_name}"))


def _tool(name: str, *, read_only: bool = True) -> types.Tool:
    return types.Tool(
        name=name,
        description=f"{name} tool",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}}},
        annotations=types.ToolAnnotations(read_only_hint=read_only),
    )


def _ctx(client: str | None):
    if client is None:
        return SimpleNamespace(request=SimpleNamespace(headers={}))
    return SimpleNamespace(
        request=SimpleNamespace(headers={"X-MCP-Client": client})
    )


class ClientTagTests(unittest.TestCase):
    def test_normalize_client_accepts_valid_and_falls_back_unknown(self) -> None:
        self.assertEqual(client_tag.normalize_client(None), "unknown")
        self.assertEqual(client_tag.normalize_client(""), "unknown")
        self.assertEqual(client_tag.normalize_client("   "), "unknown")
        self.assertEqual(client_tag.normalize_client("Codex"), "codex")
        self.assertEqual(client_tag.normalize_client("  DOUBAO  "), "doubao")
        self.assertEqual(client_tag.normalize_client("my-client_1.2"), "my-client_1.2")
        for bad in ("bad client", "<script>", "a" * 33, "-lead", "中文", object()):
            self.assertEqual(client_tag.normalize_client(bad), "unknown", repr(bad))

    def test_client_labels(self) -> None:
        self.assertEqual(client_tag.client_label("codex"), "Codex")
        self.assertEqual(client_tag.client_label("doubao"), "豆包")
        self.assertEqual(client_tag.client_label(None), "未打标（unknown）")
        self.assertEqual(client_tag.client_label("custom"), "custom")


class DailyByClientTests(unittest.TestCase):
    def test_add_counts_tracks_by_client_and_reconciles_totals(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            trace = Path(raw)
            add_counts(trace, {"total_calls": 1, "forwarded": 1}, client="codex")
            add_counts(trace, {"total_calls": 1, "r5_pending": 1}, client="Codex")
            add_counts(trace, {"total_calls": 1, "r2_blocks": 1}, client="doubao")
            add_counts(trace, {"total_calls": 1}, client="bad client")
            day = __import__("datetime").datetime.now().astimezone().date().isoformat()
            doc = load_daily(trace)
            counts = day_counts(doc, day)
            by_client = day_client_counts(doc, day)
            self.assertEqual(counts["total_calls"], 4)
            self.assertEqual(by_client["codex"]["total_calls"], 2)
            self.assertEqual(by_client["codex"]["r5_pending"], 1)
            self.assertEqual(by_client["doubao"]["r2_blocks"], 1)
            self.assertEqual(by_client["unknown"]["total_calls"], 1)
            for field in COUNTER_FIELDS:
                self.assertEqual(
                    sum(bucket.get(field, 0) for bucket in by_client.values()),
                    counts.get(field, 0),
                    field,
                )
            rows = daily_rows(trace, days=1)
            self.assertEqual(rows[-1]["by_client"]["codex"]["total_calls"], 2)
            line = format_client_line("codex", by_client["codex"])
            self.assertIn("codex:", line)
            self.assertIn("总调用=2", line)

    def test_legacy_daily_file_without_by_client_loads_as_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            trace = Path(raw)
            day = "2027-01-01"
            legacy = {
                "schema": DAILY_SCHEMA,
                "timezone": "local",
                "days": {
                    day: {
                        "counts": {
                            "total_calls": 5,
                            "forwarded": 3,
                            "r1_cache": 1,
                            "r2_blocks": 1,
                        },
                        "interception_hashes": [],
                        "false_positive_marks": {},
                    }
                },
            }
            daily_counts_path(trace).write_text(
                json.dumps(legacy, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            doc = load_daily(trace)
            by_client = day_client_counts(doc, day)
            self.assertEqual(set(by_client), {"unknown"})
            self.assertEqual(by_client["unknown"]["total_calls"], 5)
            # new codex calls only touch the codex bucket; legacy counts stay unknown
            add_counts(trace, {"total_calls": 2, "forwarded": 2}, day=day, client="codex")
            by_client = day_client_counts(load_daily(trace), day)
            self.assertEqual(by_client["unknown"]["total_calls"], 5)
            self.assertEqual(by_client["codex"]["total_calls"], 2)
            self.assertEqual(day_counts(load_daily(trace), day)["total_calls"], 7)

    def test_false_positive_counts_in_unknown_bucket(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            trace = Path(raw)
            day = "2027-01-01"
            add_counts(
                trace,
                {"total_calls": 1, "r2_blocks": 1},
                day=day,
                client="codex",
                intercept_event="evt-0123456789ab",
            )
            from gateway.daily_metrics import mark_false_positive

            mark_false_positive(trace, "evt-0123456789ab", "正常读取被误判")
            by_client = day_client_counts(load_daily(trace), day)
            self.assertEqual(by_client["codex"]["r2_blocks"], 1)
            self.assertEqual(by_client["codex"].get("false_positives", 0), 0)
            self.assertEqual(by_client["unknown"]["false_positives"], 1)


class ApprovalClientTests(unittest.TestCase):
    def test_old_sqlite_approvals_table_migrates_with_unknown_client(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            db = Path(raw) / "r5-approvals.sqlite3"
            conn = sqlite3.connect(str(db))
            conn.executescript(
                """
CREATE TABLE approvals (
    approval_id TEXT PRIMARY KEY,
    tool TEXT NOT NULL,
    upstream_tool TEXT NOT NULL,
    tier TEXT NOT NULL,
    policy_action TEXT NOT NULL,
    args_hash TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    decided_at REAL,
    decision_note TEXT NOT NULL DEFAULT '',
    decided_by TEXT NOT NULL DEFAULT '',
    approval_expires_at REAL,
    consumed_at REAL,
    deny_until REAL,
    last_resend_at REAL,
    resend_count INTEGER NOT NULL DEFAULT 0
);
"""
            )
            now = time.time()
            conn.execute(
                "INSERT INTO approvals (approval_id, tool, upstream_tool, tier, policy_action, "
                "args_hash, summary_json, status, created_at, expires_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    "apr-aaaaaaaaaaaa",
                    "fs.write_file",
                    "write_file",
                    "medium",
                    "confirm",
                    "0" * 64,
                    "{}",
                    "pending",
                    now,
                    now + 300,
                ),
            )
            conn.commit()
            conn.close()
            store = ApprovalStore(db)
            row = store.get("apr-aaaaaaaaaaaa")
            self.assertIsNotNone(row)
            self.assertEqual(row["client"], "unknown")
            self.assertEqual(store.list_pending(now)[0]["client"], "unknown")
            conn = sqlite3.connect(str(db))
            columns = {r[1] for r in conn.execute("PRAGMA table_info(approvals)")}
            conn.close()
            self.assertIn("client", columns)


class CodexConfigTests(unittest.TestCase):
    def test_render_codex_config_has_required_fields_and_no_token_value(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            token = Path(raw) / "probe-token"
            secret = "secret-token-value-should-never-appear-9f8e7d"
            token.write_text(secret + "\n", encoding="utf-8")
            info = ctl.render_codex_config(port=8765, token_file=token)
            expected_snippet = (
                "[mcp_servers.mcp_gateway]\n"
                'url = "http://127.0.0.1:8765/mcp"\n'
                'bearer_token_env_var = "MCP_GATEWAY_TOKEN"\n'
                'http_headers = { "X-MCP-Client" = "codex" }'
            )
            self.assertEqual(info["snippet"], expected_snippet)
            self.assertEqual(info["transport"], "streamable-http")
            self.assertEqual(info["env_var"], "MCP_GATEWAY_TOKEN")
            self.assertEqual(info["header_value"], "codex")
            self.assertIn("Get-Content -Raw -LiteralPath", info["powershell_session"])
            self.assertIn("$env:MCP_GATEWAY_TOKEN", info["powershell_session"])
            rendered = ctl.format_codex_config(info)
            self.assertIn(expected_snippet, rendered)
            self.assertIn("$env:MCP_GATEWAY_TOKEN", rendered)
            self.assertIn("[Environment]::SetEnvironmentVariable", rendered)
            self.assertNotIn(secret, rendered)
            self.assertNotIn(secret, json.dumps(info, ensure_ascii=False))

    def test_cli_config_codex_does_not_read_token_or_touch_config(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            token = Path(raw) / "probe-token"
            secret = "secret-token-value-cli-0a1b2c"
            token.write_text(secret + "\n", encoding="utf-8")
            out = io.StringIO()
            with mock.patch.object(
                Path, "read_text", side_effect=AssertionError("token/config must not be read")
            ):
                with contextlib.redirect_stdout(out):
                    rc = ctl.main(["--token-file", str(token), "config", "codex"])
            self.assertEqual(rc, 0)
            text = out.getvalue()
            self.assertIn("[mcp_servers.mcp_gateway]", text)
            self.assertIn('http_headers = { "X-MCP-Client" = "codex" }', text)
            self.assertNotIn(secret, text)
            self.assertIn("Get-Content -Raw -LiteralPath", text)
            self.assertIn(token.name, text)

    def test_cli_help_lists_config_subcommand(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as cm:
                ctl.main(["config", "--help"])
        self.assertEqual(cm.exception.code, 0)
        self.assertIn("codex", out.getvalue())

    def test_cli_status_and_list_show_client_fields(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            allowed = base / "allowed"
            allowed.mkdir(parents=True, exist_ok=True)
            document = ctl.default_config_document([str(allowed)], mode="enforce")
            trace = base / "traces"
            trace.mkdir(parents=True, exist_ok=True)
            document["gateway"]["trace_dir"] = str(trace)
            config = base / "local.config.json"
            config.write_text(
                json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            cfg = load_proxy_config(config)
            engine = WriteGovernanceEngine(cfg.governance.r5, mode="enforce", trace_dir=trace)
            args = {"path": str(allowed / "note.txt"), "content": "hello"}
            decision = engine.evaluate_write(
                "fs.write_file",
                "write_file",
                args,
                write_args_digest("fs.write_file", args),
                client="codex",
            )
            self.assertEqual(decision.action, "await_approval")
            record_count(trace, "total_calls", 2, client="codex")
            record_count(trace, "total_calls", 1, client="doubao")

            command = [
                "--config",
                str(config),
                "--port",
                "1",
                "--state-dir",
                str(base / "state"),
                "--token-file",
                str(base / "token"),
            ]
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = ctl.main(command + ["status"])
            self.assertEqual(rc, 0, out.getvalue())
            status_text = out.getvalue()
            self.assertIn("按客户端（今日", status_text)
            self.assertIn("codex:", status_text)
            self.assertIn("client=codex", status_text)
            self.assertIn("待审批: 1 条", status_text)

            out2 = io.StringIO()
            with contextlib.redirect_stdout(out2):
                rc2 = ctl.main(command + ["list"])
            self.assertEqual(rc2, 0, out2.getvalue())
            self.assertIn("client=codex", out2.getvalue())


class ProxyClientTaggingTests(unittest.IsolatedAsyncioTestCase):
    def _runtime(self, tmp: str):
        r5 = R5Config(enabled=True, request_ttl_s=300, approval_ttl_s=120)
        fake = _FakeUpstream(
            {
                "read_text_file": "# README\nhello",
                "write_file": "fake-write-ok",
            }
        )
        spec = ProxyUpstreamSpec(
            name="fs", command="fake", args=(), allowed_dirs=(tmp,), cwd=tmp
        )
        config = ProxyConfig(
            name="test-proxy",
            mode="observe-only",
            trace_dir=Path(tmp),
            upstreams=(spec,),
            governance=GovernanceConfig(mode="enforce", r5=r5),
            secret_guard=SecretGuardConfig(),
        )
        runtime = ProxyRuntime(config, trace_dir=Path(tmp), upstreams=[fake])
        catalog_tools = [
            _tool(name, read_only=name not in {"write_file", "delete_file"})
            for name in ("read_text_file", "write_file", "delete_file")
        ]
        exposed, filtered = filter_tools("fs", catalog_tools, write_policy=WritePolicy(r5))
        runtime.catalog = ProxyCatalog(tools=tuple(exposed), filtered=tuple(filtered))
        return runtime, fake

    async def test_codex_header_tagging_across_read_write_delete_and_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime, fake = self._runtime(tmp)

            read_unknown = types.CallToolRequestParams(
                name="fs.read_text_file", arguments={"path": "OTHER.md"}
            )
            res_unknown = await runtime.handle_call_tool(None, read_unknown)
            self.assertFalse(res_unknown.is_error)

            codex = _ctx("Codex")
            read_codex = types.CallToolRequestParams(
                name="fs.read_text_file", arguments={"path": "README.md"}
            )
            res_read = await runtime.handle_call_tool(codex, read_codex)
            self.assertFalse(res_read.is_error)
            self.assertIn("# README", _text(res_read))

            write_params = types.CallToolRequestParams(
                name="fs.write_file",
                arguments={"path": "note.txt", "content": "D6 hello"},
            )
            pending = await runtime.handle_call_tool(codex, write_params)
            self.assertTrue(pending.is_error)
            self.assertIn("pending_approval", _text(pending))
            match = APPROVAL_ID_RE.search(_text(pending))
            self.assertIsNotNone(match, _text(pending))
            approval_id = match.group(1)
            self.assertEqual(fake.calls, [("read_text_file", {"path": "OTHER.md"}),
                                          ("read_text_file", {"path": "README.md"})])

            engine = runtime._ensure_write_governance()
            status = engine.status_payload()
            self.assertEqual(status["pending"][0]["approval_id"], approval_id)
            self.assertEqual(status["pending"][0]["client"], "codex")
            row = engine.store.get(approval_id)
            self.assertEqual(row["client"], "codex")

            decided = engine.decide_local(approval_id, approve=True)
            self.assertTrue(decided["ok"], decided)
            self.assertEqual(decided["client"], "codex")
            self.assertEqual(engine.status_payload()["approved_awaiting_resend"][0]["client"], "codex")

            # console/ctl decision counter path keeps the client bucket
            app = console.ConsoleApp(
                config_path=Path(tmp) / "unused.json",
                cfg=runtime.config,
                trace_dir=Path(tmp),
                state_dir=Path(tmp) / "state",
                token_file=Path(tmp) / "token",
                proxy_port=1,
                console_port=0,
            )
            app._record_decision_count(decided)

            resend = await runtime.handle_call_tool(codex, write_params)
            self.assertFalse(resend.is_error, _text(resend))
            self.assertIn("fake-write-ok", _text(resend))
            self.assertEqual(fake.calls[-1], ("write_file", {"path": "note.txt", "content": "D6 hello"}))

            delete_params = types.CallToolRequestParams(
                name="fs.delete_file", arguments={"path": "note.txt"}
            )
            res_delete = await runtime.handle_call_tool(codex, delete_params)
            self.assertTrue(res_delete.is_error)
            self.assertIn("默认拒绝", _text(res_delete))

            # invalid header falls back to unknown
            res_bad = await runtime.handle_call_tool(_ctx("bad client!"), read_unknown)
            self.assertFalse(res_bad.is_error)

            trace_path = runtime.trace.path
            runtime.trace.close()
            records = [
                json.loads(line)
                for line in trace_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(records[0]["client"], "unknown")
            # read_codex, pending, forward(resend), denied delete, unknown cache/read
            codex_records = [r for r in records if r.get("client") == "codex"]
            self.assertGreaterEqual(len(codex_records), 4)
            self.assertTrue(any(r["action"] == "forward" and r["outcome"] == "success" for r in codex_records))
            self.assertTrue(any(r["action"] == "await_approval" for r in codex_records))
            self.assertTrue(any(r["action"] == "deny" for r in codex_records))
            self.assertEqual(records[-1]["client"], "unknown")

            from gateway.trace.verify import verify_path

            self.assertTrue(verify_path(trace_path).ok)

            chain_records = engine.chain.records()
            events = [rec["r5_event"]["event"] for rec in chain_records]
            self.assertIn("pending", events)
            self.assertIn("approved", events)
            self.assertIn("executed", events)
            self.assertTrue(all(rec["r5_event"].get("client") == "codex" for rec in chain_records))

            day = __import__("datetime").datetime.now().astimezone().date().isoformat()
            doc = load_daily(Path(tmp))
            counts = day_counts(doc, day)
            by_client = day_client_counts(doc, day)
            self.assertEqual(by_client["unknown"]["total_calls"], 2)
            self.assertEqual(by_client["codex"]["total_calls"], 4)
            self.assertEqual(by_client["codex"]["r5_approved"], 1)
            self.assertEqual(counts["total_calls"], 6)
            for field in COUNTER_FIELDS:
                self.assertEqual(
                    sum(bucket.get(field, 0) for bucket in by_client.values()),
                    counts.get(field, 0),
                    field,
                )

    async def test_request_client_reads_header_without_breaking_none_ctx(self) -> None:
        self.assertEqual(ProxyRuntime._request_client(None), "unknown")
        self.assertEqual(ProxyRuntime._request_client(_ctx("codex")), "codex")
        self.assertEqual(ProxyRuntime._request_client(_ctx(" Codex ")), "codex")
        self.assertEqual(ProxyRuntime._request_client(_ctx("bad client")), "unknown")
        self.assertEqual(ProxyRuntime._request_client(object()), "unknown")


class ConsoleClientSnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.preview_base = self.base / "previewbase"
        self._env = mock.patch.dict(
            os.environ, {"MCP_GATEWAY_R5_PREVIEW_DIR": str(self.preview_base)}
        )
        self._env.start()

    def tearDown(self) -> None:
        self._env.stop()
        self._tmp.cleanup()

    def _config(self, allowed: Path) -> tuple[Path, object]:
        document = ctl.default_config_document([str(allowed)], mode="enforce")
        trace = self.base / "traces"
        trace.mkdir(parents=True, exist_ok=True)
        document["gateway"]["trace_dir"] = str(trace)
        path = self.base / "local.config.json"
        path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return path, load_proxy_config(path)

    def test_snapshot_clients_pending_card_chain_and_ui_markup(self) -> None:
        allowed = self.base / "allowed"
        allowed.mkdir(parents=True, exist_ok=True)
        config_path, cfg = self._config(allowed)
        trace = self.base / "traces"
        engine = WriteGovernanceEngine(
            cfg.governance.r5,
            mode="enforce",
            trace_dir=trace,
            preview_dir=preview_root_for(trace),
        )
        arguments = {"path": str(allowed / "d6-card.txt"), "content": "card body"}
        decision = engine.evaluate_write(
            "fs.write_file",
            "write_file",
            arguments,
            write_args_digest("fs.write_file", arguments),
            client="codex",
        )
        self.assertEqual(decision.action, "await_approval")
        add_counts(trace, {"total_calls": 3, "forwarded": 2}, client="codex")
        add_counts(trace, {"total_calls": 2, "forwarded": 1}, client="doubao")
        add_counts(trace, {"total_calls": 1}, client="unknown")

        app = console.ConsoleApp(
            config_path=config_path,
            cfg=cfg,
            trace_dir=trace,
            state_dir=self.base / "state",
            token_file=self.base / "token",
            proxy_port=1,
            console_port=0,
        )
        app._autostart_cache = (time.time() + 3600, "未注册（测试）")
        state = app.snapshot()

        clients = {item["client"]: item for item in state["clients"]}
        self.assertEqual(clients["codex"]["label"], "Codex")
        self.assertEqual(clients["codex"]["total"], 3)
        self.assertEqual(clients["codex"]["forwarded"], 2)
        self.assertEqual(clients["doubao"]["label"], "豆包")
        self.assertEqual(clients["unknown"]["label"], "未打标（unknown）")
        self.assertEqual(state["today"]["by_client"]["codex"]["total_calls"], 3)
        self.assertEqual(state["daily"][-1]["by_client"]["codex"]["total_calls"], 3)

        pending = state["approvals"]["pending"]
        self.assertEqual(len(pending), 1)
        card = pending[0]
        self.assertEqual(card["client"], "codex")
        self.assertEqual(card["client_label"], "Codex")
        self.assertEqual(card["approval_id"], decision.approval_id)

        rows = state["traces"]["rows"]
        chain_rows = [r for r in rows if r.get("source") == "chain"]
        self.assertTrue(chain_rows)
        self.assertTrue(all(r.get("client") == "codex" for r in chain_rows))
        self.assertTrue(all(r.get("client_label") == "Codex" for r in chain_rows))

        # console action counter keeps client bucket and does not touch unknown
        before = day_client_counts(load_daily(trace), state["today"]["date"])
        app._record_decision_count(
            {"action": "approved", "client": "codex", "tool": "fs.write_file"}
        )
        after = day_client_counts(load_daily(trace), state["today"]["date"])
        self.assertEqual(
            after["codex"]["r5_approved"], before["codex"].get("r5_approved", 0) + 1
        )
        self.assertEqual(after["unknown"], before["unknown"])

        ui = (ROOT / "gateway" / "console_ui.html").read_text(encoding="utf-8")
        for marker in (
            'id="clientFilter"',
            'id="clientSummary"',
            "data-client-filter",
            "client_label",
            "clientDisplayLabel",
            "按客户端",
            "回原客户端重发同一条",
        ):
            self.assertIn(marker, ui)


if __name__ == "__main__":
    unittest.main()
