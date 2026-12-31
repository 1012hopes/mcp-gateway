"""D4 tests: secret guard deny-list/filtering, daily counters, false-positive CLI."""
from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp import types  # noqa: E402

from gateway import ctl  # noqa: E402
from gateway.daily_metrics import (  # noqa: E402
    COUNTER_FIELDS,
    DAILY_FILE_NAME,
    DAILY_SCHEMA,
    add_counts,
    daily_counts_path,
    daily_rows,
    day_counts,
    event_id_for,
    format_day_line,
    load_daily,
    mark_false_positive,
    reason_digest,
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
from gateway.secret_guard import (  # noqa: E402
    DEFAULT_SECRET_PATTERNS,
    SecretFinding,
    SecretGuardConfig,
    default_secret_guard_document,
    filter_result_text,
    matches_secret_name,
    precheck_call,
    secret_rejection_text,
)
from gateway.write_governance import (  # noqa: E402
    R5Config,
    WriteGovernanceEngine,
    WritePolicy,
    write_args_digest,
)

APPROVAL_ID_RE = re.compile(r"approval_id=(apr-[0-9a-f]+)")
EVENT_ID_RE = re.compile(r"evt-[0-9a-f]{12}")


def _result(
    text: str, *, is_error: bool = False, structured_content: dict | None = None
) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content=structured_content,
        is_error=is_error,
    )


def _text(result: types.CallToolResult) -> str:
    return "\n".join(
        block.text for block in result.content if isinstance(block, types.TextContent)
    )


# ---------------------------------------------------------------------------
# secret guard configuration and name matching
# ---------------------------------------------------------------------------


class SecretGuardConfigTests(unittest.TestCase):
    def test_default_patterns_cover_required_secret_classes(self) -> None:
        joined = " ".join(DEFAULT_SECRET_PATTERNS)
        for pattern in (
            ".env",
            ".env.*",
            "*.pem",
            "*.key",
            "id_rsa*",
            "credentials*",
            "*secret*",
        ):
            self.assertIn(pattern, DEFAULT_SECRET_PATTERNS, pattern)
        self.assertIn("token", joined)
        doc = default_secret_guard_document()
        self.assertTrue(doc["enabled"])
        self.assertEqual(doc["patterns"], list(DEFAULT_SECRET_PATTERNS))
        self.assertEqual(doc["extra_patterns"], [])

    def test_config_roundtrip_and_extra_patterns(self) -> None:
        cfg = SecretGuardConfig.from_dict(
            {
                "enabled": True,
                "patterns": [".env", "*.pem"],
                "extra_patterns": ["*.vault", "custom/secret/*"],
            }
        )
        self.assertTrue(cfg.enabled)
        self.assertEqual(cfg.effective_patterns, (".env", "*.pem", "*.vault", "custom/secret/*"))
        self.assertEqual(SecretGuardConfig.from_dict(cfg.to_dict()), cfg)
        self.assertIsNotNone(matches_secret_name(cfg, "data/keys/prod.vault"))
        self.assertIsNotNone(matches_secret_name(cfg, "custom/secret/notes.txt"))
        self.assertIsNone(matches_secret_name(cfg, "data/readme.md"))

    def test_from_dict_rejects_invalid_shapes(self) -> None:
        with self.assertRaises(ValueError):
            SecretGuardConfig.from_dict("bad")
        with self.assertRaises(ValueError):
            SecretGuardConfig.from_dict({"enabled": "yes"})
        with self.assertRaises(ValueError):
            SecretGuardConfig.from_dict({"enabled": True, "patterns": []})
        with self.assertRaises(ValueError):
            SecretGuardConfig.from_dict({"enabled": True, "patterns": [""]})
        with self.assertRaises(ValueError):
            SecretGuardConfig.from_dict({"enabled": True, "patterns": ["  "]})
        disabled = SecretGuardConfig.from_dict({"enabled": False, "patterns": []})
        self.assertFalse(disabled.enabled)
        self.assertIsNone(matches_secret_name(disabled, ".env"))

    def test_matches_secret_name_matrix(self) -> None:
        cfg = SecretGuardConfig()
        blocked = [
            ".env",
            ".ENV",
            ".env.local",
            ".env.production",
            "prod.env",
            ".env.example",
            ".d1-probe-token",
            ".d1-probe-token.bak",
            "api-token.txt",
            "auth.token",
            "server.pem",
            "tls.key",
            "cert.p12",
            "cert.pfx",
            "store.jks",
            "app.keystore",
            "putty.ppk",
            "vault.kdbx",
            "id_rsa",
            "id_rsa.pub",
            "home/.ssh/id_ed25519",
            "credentials.json",
            "my_credential_store.txt",
            "client_secret.json",
            "db_password.txt",
            ".npmrc",
            ".pypirc",
            ".netrc",
            ".git-credentials",
            "config/.env",
            r"config\.env.local",
            "config/../.env",
            "E:\\Career Coaching\\.env",
        ]
        for sample in blocked:
            self.assertIsNotNone(matches_secret_name(cfg, sample), sample)
        allowed = [
            "README.md",
            "hello.txt",
            "notes.txt",
            "src/main.py",
            "docs/readme.rst",
            ".gitignore",
            "gateway/proxy.py",
        ]
        for sample in allowed:
            self.assertIsNone(matches_secret_name(cfg, sample), sample)


class SecretGuardPrecheckTests(unittest.TestCase):
    def test_precheck_blocks_reads_writes_and_multiple_files(self) -> None:
        cfg = SecretGuardConfig()
        cases = [
            ("read_file", {"path": ".env"}),
            ("read_text_file", {"path": "sub/.env.local"}),
            ("read_media_file", {"path": "E:\\Career Coaching\\.env"}),
            ("write_file", {"path": "config/.env", "content": "x"}),
            ("append_file", {"path": "server.key", "content": "x"}),
            ("edit_file", {"path": "id_rsa", "edits": []}),
            ("delete_file", {"path": ".env"}),
            ("get_file_info", {"path": "credentials.json"}),
            ("read_multiple_files", {"paths": ["README.md", ".env", "notes.txt"]}),
            ("list_directory", {"path": ".ssh/id_rsa"}),
            ("search_files", {"path": ".env", "pattern": "*"}),
        ]
        for tool, args in cases:
            finding = precheck_call(cfg, tool, args)
            self.assertIsNotNone(finding, tool)
            self.assertEqual(finding.tool, tool)
        finding = precheck_call(
            cfg, "read_multiple_files", {"paths": ["README.md", ".env"], "field": 1}
        )
        self.assertEqual(finding.field, "paths[1]")

    def test_precheck_blocks_rename_or_copy_from_or_to_secret(self) -> None:
        cfg = SecretGuardConfig()
        self.assertIsNotNone(
            precheck_call(cfg, "move_file", {"source": ".env", "destination": "notes.txt"})
        )
        self.assertIsNotNone(
            precheck_call(cfg, "move_file", {"source": "notes.txt", "destination": ".env"})
        )
        finding = precheck_call(
            cfg, "copy_file", {"source": "notes.txt", "destination": "backup/secret.json"}
        )
        self.assertIsNotNone(finding)
        self.assertEqual(finding.field, "destination")
        self.assertIsNone(
            precheck_call(cfg, "move_file", {"source": "a.txt", "destination": "b.txt"})
        )

    def test_precheck_allows_normal_paths_and_disabled_config(self) -> None:
        cfg = SecretGuardConfig()
        self.assertIsNone(precheck_call(cfg, "read_text_file", {"path": "README.md"}))
        self.assertIsNone(precheck_call(cfg, "write_file", {"path": "notes.txt", "content": "x"}))
        self.assertIsNone(
            precheck_call(SecretGuardConfig(enabled=False), "read_file", {"path": ".env"})
        )

    def test_symlink_to_secret_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            target = root / ".env"
            target.write_text("SECRET_VALUE=abc\n", encoding="utf-8")
            link = root / "safe-name.txt"
            try:
                os.symlink(target, link)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            finding = precheck_call(
                SecretGuardConfig(),
                "read_text_file",
                {"path": "safe-name.txt"},
                allowed_dirs=[str(root)],
            )
            self.assertIsNotNone(finding)

    def test_rejection_text_explains_protection_and_no_retries(self) -> None:
        finding = SecretFinding(tool="read_file", field="path", pattern=".env")
        text = secret_rejection_text(finding, "evt-0123456789ab")
        self.assertIn("block_secret", text)
        self.assertIn("密钥保护", text)
        self.assertIn("转发上游前被拒绝", text)
        self.assertIn("不要换路径", text)
        self.assertIn("改名", text)
        self.assertIn("evt-0123456789ab", text)
        self.assertIn("mcpctl false-positive evt-0123456789ab", text)
        self.assertNotIn("SECRET_VALUE", text)


class SecretGuardFilterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = SecretGuardConfig()

    def test_list_directory_hides_secret_entries(self) -> None:
        raw = "\n".join(
            [
                "[FILE] .env",
                "[FILE] .env.example",
                "[FILE] README.md",
                "[FILE] id_rsa",
                "[DIR] src",
            ]
        )
        filtered, hidden = filter_result_text(self.cfg, "list_directory", {"path": "."}, raw)
        self.assertEqual(hidden, 3)
        self.assertIn("[FILE] README.md", filtered)
        self.assertIn("[DIR] src", filtered)
        for needle in (".env", "id_rsa"):
            self.assertNotIn(needle, filtered)

    def test_list_directory_all_hidden_returns_protection_note(self) -> None:
        raw = "[FILE] .env\n[FILE] credentials.json\n"
        filtered, hidden = filter_result_text(self.cfg, "list_directory", {"path": "."}, raw)
        self.assertEqual(hidden, 2)
        self.assertIn("密钥保护", filtered)
        self.assertNotIn(".env", filtered)

    def test_list_directory_with_sizes_recomputes_totals(self) -> None:
        raw = "\n".join(
            [
                "[FILE] .env                    12 B",
                "[FILE] README.md                2 KB",
                "[FILE] server.key              500 B",
                "[FILE] notes.txt              100 B",
                "[DIR] src",
                "[DIR] .ssh",
                "",
                "Total: 4 files, 2 directories",
                "Combined size: 2.59 KB",
            ]
        )
        filtered, hidden = filter_result_text(
            self.cfg, "list_directory_with_sizes", {"path": "."}, raw
        )
        self.assertEqual(hidden, 2)
        self.assertIn("[FILE] README.md", filtered)
        self.assertIn("[FILE] notes.txt", filtered)
        self.assertIn("[DIR] src", filtered)
        self.assertNotIn(".env", filtered)
        self.assertNotIn("server.key", filtered)
        self.assertIn("Total: 2 files, 2 directories", filtered)
        self.assertIn("Combined size: 2.10 KB", filtered)

    def test_directory_tree_filters_nested_secret_nodes(self) -> None:
        tree = [
            {
                "name": "project",
                "type": "directory",
                "children": [
                    {"name": ".env", "type": "file"},
                    {"name": "token.json", "type": "file"},
                    {"name": "README.md", "type": "file"},
                    {
                        "name": "keys",
                        "type": "directory",
                        "children": [{"name": "id_rsa", "type": "file"}, {"name": "a.txt", "type": "file"}],
                    },
                ],
            }
        ]
        filtered, hidden = filter_result_text(
            self.cfg, "directory_tree", {"path": "."}, json.dumps(tree)
        )
        self.assertEqual(hidden, 3)
        names = [node.get("name") for node in json.loads(filtered)[0]["children"]]
        self.assertEqual(names, ["README.md", "keys"])
        self.assertNotIn(".env", filtered)
        self.assertNotIn("id_rsa", filtered)
        self.assertNotIn("token.json", filtered)

    def test_directory_tree_invalid_json_is_safely_hidden(self) -> None:
        filtered, hidden = filter_result_text(
            self.cfg, "directory_tree", {"path": "."}, "not-json"
        )
        self.assertEqual(hidden, 1)
        self.assertIn("密钥保护", filtered)

    def test_search_files_filters_secret_paths(self) -> None:
        raw = "\n".join(
            [
                "E:\\Career Coaching\\README.md",
                "E:\\Career Coaching\\.env",
                "E:\\Career Coaching\\.env.local",
                "E:\\Career Coaching\\config\\server.pem",
                "E:\\Career Coaching\\src\\main.py",
            ]
        )
        filtered, hidden = filter_result_text(
            self.cfg, "search_files", {"path": ".", "pattern": "*"}, raw
        )
        self.assertEqual(hidden, 3)
        self.assertIn("README.md", filtered)
        self.assertIn("main.py", filtered)
        self.assertNotIn(".env", filtered)
        self.assertNotIn("server.pem", filtered)

    def test_search_files_all_hidden_and_no_matches(self) -> None:
        raw = "E:\\Career Coaching\\.env\nE:\\Career Coaching\\.env.example\n"
        filtered, hidden = filter_result_text(
            self.cfg, "search_files", {"path": "."}, raw
        )
        self.assertEqual(hidden, 2)
        self.assertIn("未找到可展示的匹配项", filtered)
        self.assertNotIn(".env", filtered)
        no_match = "No matches found for pattern: xyz"
        same, hidden2 = filter_result_text(
            self.cfg, "search_files", {"path": "."}, no_match
        )
        self.assertEqual((same, hidden2), (no_match, 0))

    def test_disabled_guard_is_noop(self) -> None:
        cfg = SecretGuardConfig(enabled=False)
        raw = "[FILE] .env\n[FILE] README.md\n"
        self.assertEqual(
            filter_result_text(cfg, "list_directory", {"path": "."}, raw), (raw, 0)
        )


# ---------------------------------------------------------------------------
# daily counters / false-positive marking
# ---------------------------------------------------------------------------


class DailyMetricsTests(unittest.TestCase):
    def test_event_id_is_stable_short_hash(self) -> None:
        first = event_id_for("run-abc", 7)
        self.assertRegex(first, EVENT_ID_RE)
        self.assertEqual(first, event_id_for("run-abc", 7))
        self.assertNotEqual(first, event_id_for("run-abc", 8))
        self.assertNotIn("run-abc", first)

    def test_record_count_and_add_counts(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            trace = Path(raw) / "traces"
            event_id = event_id_for("run", 1)
            add_counts(trace, {"total_calls": 1})
            add_counts(
                trace,
                {"secret_blocks": 1, "forwarded": 0},
                intercept_event=event_id,
            )
            add_counts(trace, {"secret_blocks": 1}, intercept_event=event_id)
            record_count(trace, "gateway_off")
            counts = day_counts(load_daily(trace), __import__("datetime").datetime.now().astimezone().date().isoformat())
            self.assertEqual(counts["total_calls"], 1)
            self.assertEqual(counts["secret_blocks"], 2)
            self.assertEqual(counts["gateway_off"], 1)
            self.assertEqual(set(counts), set(COUNTER_FIELDS))
            doc = load_daily(trace)
            self.assertEqual(doc["schema"], DAILY_SCHEMA)
            today = list(doc["days"].values())[0]
            self.assertEqual(today["interception_hashes"], [event_id])
            # only counters and hashes are stored
            raw_text = daily_counts_path(trace).read_text(encoding="utf-8")
            self.assertNotIn("run", raw_text)

    def test_unknown_counter_and_bad_event_id_raise(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            with self.assertRaises(ValueError):
                add_counts(raw, {"not_a_counter": 1})
            with self.assertRaises(ValueError):
                add_counts(raw, {"secret_blocks": 1}, intercept_event=".env")
            self.assertFalse((Path(raw) / DAILY_FILE_NAME).exists())

    def test_stale_lock_is_recovered(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            trace = Path(raw)
            lock = trace / f"{DAILY_FILE_NAME}.lock"
            lock.write_text("999999\n", encoding="utf-8")
            old = 1_600_000_000
            os.utime(lock, (old, old))
            record_count(trace, "total_calls")
            self.assertFalse(lock.exists())
            self.assertEqual(
                day_counts(
                    load_daily(trace),
                    __import__("datetime").datetime.now().astimezone().date().isoformat(),
                )["total_calls"],
                1,
            )

    def test_mark_false_positive_stores_only_hash_and_rejects_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            trace = Path(raw)
            event_id = event_id_for("run-1", 1)
            add_counts(trace, {"r2_blocks": 1}, day="2026-12-30", intercept_event=event_id)
            reason = "docs 目录名含 secret 被误拦"
            result = mark_false_positive(trace, event_id, reason)
            self.assertEqual(result["day"], "2026-12-30")
            self.assertEqual(result["reason_sha256"], reason_digest(reason))
            self.assertEqual(result["false_positives"], 1)
            raw_text = daily_counts_path(trace).read_text(encoding="utf-8")
            self.assertNotIn(reason, raw_text)
            self.assertNotIn("目录名含", raw_text)
            self.assertIn(result["reason_sha256"], raw_text)
            self.assertEqual(
                day_counts(load_daily(trace), "2026-12-30")["false_positives"], 1
            )
            with self.assertRaises(ValueError):
                mark_false_positive(trace, event_id, reason)
            with self.assertRaises(ValueError):
                mark_false_positive(trace, "evt-000000000000", "unknown")
            with self.assertRaises(ValueError):
                mark_false_positive(trace, "not-an-id", "reason")
            with self.assertRaises(ValueError):
                mark_false_positive(trace, event_id, "   ")

    def test_daily_rows_and_format_line(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            trace = Path(raw)
            today = __import__("datetime").datetime.now().astimezone().date()
            record_count(trace, "total_calls", 3)
            rows = daily_rows(trace, days=7)
            self.assertEqual(len(rows), 7)
            self.assertEqual(rows[-1]["date"], today.isoformat())
            self.assertEqual(rows[-1]["counts"]["total_calls"], 3)
            self.assertEqual(rows[0]["date"], (today - __import__("datetime").timedelta(days=6)).isoformat())
            line = format_day_line(rows[-1]["date"], rows[-1]["counts"])
            for label in ("总调用=3", "转发=0", "R1缓存=0", "R2拦截=0", "R3拦截=0", "误伤=0", "关网关=0"):
                self.assertIn(label, line)

    def test_false_positive_invalid_event_is_not_counted(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            trace = Path(raw)
            event_id = event_id_for("run", 2)
            add_counts(trace, {"secret_blocks": 1}, intercept_event=event_id)
            with self.assertRaises(ValueError):
                mark_false_positive(trace, event_id_for("run", 3), "误伤")
            # first mark works, second rejects; count stays 1
            mark_false_positive(trace, event_id, "误伤")
            with self.assertRaises(ValueError):
                mark_false_positive(trace, event_id, "误伤")
            day = __import__("datetime").datetime.now().astimezone().date().isoformat()
            self.assertEqual(day_counts(load_daily(trace), day)["false_positives"], 1)


# ---------------------------------------------------------------------------
# proxy integration: pre-forward denial, result filtering, counters
# ---------------------------------------------------------------------------


class _FakeUpstream:
    name = "fs"

    def __init__(
        self,
        results: dict[str, str] | None = None,
        structured: dict[str, dict] | None = None,
    ) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.results = results or {}
        self.structured = structured or {}

    async def call_tool(self, original_name: str, arguments):
        self.calls.append((original_name, dict(arguments or {})))
        if original_name in self.results:
            return _result(
                self.results[original_name],
                structured_content=self.structured.get(original_name),
            )
        return _result(f"ok:{original_name}")


def _tool(name: str, *, read_only: bool = True) -> types.Tool:
    return types.Tool(
        name=name,
        description=f"{name} tool",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}}},
        annotations=types.ToolAnnotations(read_only_hint=read_only),
    )


class SecretGuardRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def _runtime(
        self,
        tmp: str,
        *,
        results: dict[str, str] | None = None,
        structured: dict[str, dict] | None = None,
        secret_guard: SecretGuardConfig | None = None,
    ):
        r5 = R5Config(enabled=True, request_ttl_s=300, approval_ttl_s=120)
        fake = _FakeUpstream(results, structured)
        spec = ProxyUpstreamSpec(
            name="fs", command="fake", args=(), allowed_dirs=(tmp,), cwd=tmp
        )
        config = ProxyConfig(
            name="test-proxy",
            mode="observe-only",
            trace_dir=Path(tmp),
            upstreams=(spec,),
            governance=GovernanceConfig(mode="enforce", r5=r5),
            secret_guard=secret_guard or SecretGuardConfig(),
        )
        runtime = ProxyRuntime(config, trace_dir=Path(tmp), upstreams=[fake])
        names = [
            "read_text_file",
            "list_directory",
            "list_directory_with_sizes",
            "directory_tree",
            "search_files",
            "write_file",
            "delete_file",
            "move_file",
        ]
        catalog_tools = [
            _tool(name, read_only=name not in {"write_file", "delete_file", "move_file"})
            for name in names
        ]
        exposed, filtered = filter_tools("fs", catalog_tools, write_policy=WritePolicy(r5))
        runtime.catalog = ProxyCatalog(tools=tuple(exposed), filtered=tuple(filtered))
        return runtime, fake

    def _today(self, trace: Path) -> dict:
        day = __import__("datetime").datetime.now().astimezone().date().isoformat()
        return day_counts(load_daily(trace), day)

    async def test_secret_read_blocked_before_upstream_and_counted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime, fake = self._runtime(tmp, results={"read_text_file": "SECRET_CONTENT_SHOULD_NOT_LEAK"})
            params = types.CallToolRequestParams(
                name="fs.read_text_file", arguments={"path": ".env"}
            )
            result = await runtime.handle_call_tool(None, params)
            self.assertTrue(result.is_error)
            text = _text(result)
            self.assertIn("block_secret", text)
            self.assertIn("密钥保护", text)
            self.assertIn("不要换路径", text)
            self.assertNotIn("SECRET_CONTENT_SHOULD_NOT_LEAK", text)
            match = EVENT_ID_RE.search(text)
            self.assertIsNotNone(match)
            event_id = match.group(0)
            self.assertEqual(fake.calls, [])

            trace_path = runtime.trace.path
            runtime.trace.close()
            records = [
                json.loads(line)
                for line in trace_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(records[0]["decision"], "block_secret")
            self.assertEqual(records[0]["action"], "block")
            self.assertEqual(records[0]["rule"], "SECRET")
            self.assertTrue(records[0]["blocked"])
            self.assertEqual(records[0]["event_id"], event_id)
            self.assertNotIn(".env", trace_path.read_text(encoding="utf-8"))
            self.assertNotIn("SECRET_CONTENT", trace_path.read_text(encoding="utf-8"))

            counts = self._today(Path(tmp))
            self.assertEqual(counts["total_calls"], 1)
            self.assertEqual(counts["secret_blocks"], 1)
            self.assertEqual(counts["forwarded"], 0)
            self.assertEqual(counts["r5_pending"], 0)
            daily_raw = (Path(tmp) / DAILY_FILE_NAME).read_text(encoding="utf-8")
            self.assertIn(event_id, daily_raw)
            self.assertNotIn(".env", daily_raw)

    async def test_secret_write_and_rename_blocked_before_r5(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime, fake = self._runtime(tmp)
            write = types.CallToolRequestParams(
                name="fs.write_file", arguments={"path": ".env", "content": "X=1"}
            )
            res = await runtime.handle_call_tool(None, write)
            self.assertTrue(res.is_error)
            self.assertIn("block_secret", _text(res))
            self.assertEqual(runtime._ensure_write_governance().store.counts()["total"], 0)

            move = types.CallToolRequestParams(
                name="fs.move_file",
                arguments={"source": ".env", "destination": "notes.txt"},
            )
            res2 = await runtime.handle_call_tool(None, move)
            self.assertTrue(res2.is_error)
            self.assertIn("block_secret", _text(res2))
            self.assertEqual(fake.calls, [])

            counts = self._today(Path(tmp))
            self.assertEqual(counts["total_calls"], 2)
            self.assertEqual(counts["secret_blocks"], 2)
            self.assertEqual(counts["forwarded"], 0)
            self.assertEqual(counts["r5_pending"], 0)
            runtime.trace.close()

    async def test_readme_read_succeeds_and_cache_hit_is_counted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime, fake = self._runtime(
                tmp, results={"read_text_file": "# Project README\nhello"}
            )
            params = types.CallToolRequestParams(
                name="fs.read_text_file", arguments={"path": "README.md"}
            )
            first = await runtime.handle_call_tool(None, params)
            second = await runtime.handle_call_tool(None, params)
            self.assertFalse(first.is_error)
            self.assertIn("# Project README", _text(first))
            self.assertFalse(second.is_error)
            self.assertIn("[gateway] cache", _text(second))
            self.assertEqual(len(fake.calls), 1)
            counts = self._today(Path(tmp))
            self.assertEqual(counts["total_calls"], 2)
            self.assertEqual(counts["forwarded"], 1)
            self.assertEqual(counts["r1_cache"], 1)
            self.assertEqual(counts["secret_blocks"], 0)
            runtime.trace.close()

    async def test_listing_and_search_results_filtered_before_cache_and_counted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            listing = "\n".join(
                ["[FILE] .env", "[FILE] README.md", "[DIR] src", "", "Total: 2 files, 1 directories", "Combined size: 10 B"]
            )
            runtime, fake = self._runtime(
                tmp,
                results={
                    "list_directory": "[FILE] .env\n[FILE] README.md\n[DIR] src",
                    "list_directory_with_sizes": listing,
                    "directory_tree": json.dumps(
                        [
                            {
                                "name": "root",
                                "type": "directory",
                                "children": [
                                    {"name": ".env", "type": "file"},
                                    {"name": "README.md", "type": "file"},
                                ],
                            }
                        ]
                    ),
                    "search_files": "E:\\proj\\.env\nE:\\proj\\README.md\n",
                },
            )
            for tool, args in (
                ("list_directory", {"path": "."}),
                ("list_directory_with_sizes", {"path": "."}),
                ("directory_tree", {"path": "."}),
                ("search_files", {"path": ".", "pattern": "*"}),
            ):
                res = await runtime.handle_call_tool(
                    None, types.CallToolRequestParams(name=f"fs.{tool}", arguments=args)
                )
                self.assertFalse(res.is_error, tool)
                text = _text(res)
                self.assertNotIn(".env", text, tool)
                self.assertIn("README.md", text, tool)
            # repeat list_directory to confirm the filtered result was cached
            again = await runtime.handle_call_tool(
                None,
                types.CallToolRequestParams(name="fs.list_directory", arguments={"path": "."}),
            )
            self.assertIn("[gateway] cache", _text(again))
            self.assertNotIn(".env", _text(again))
            counts = self._today(Path(tmp))
            self.assertEqual(counts["total_calls"], 5)
            self.assertEqual(counts["forwarded"], 4)
            self.assertEqual(counts["secret_filtered"], 4)
            self.assertEqual(counts["r1_cache"], 1)
            self.assertEqual(counts["secret_blocks"], 0)
            trace_text = runtime.trace.path.read_text(encoding="utf-8") if runtime.trace.path.exists() else ""
            self.assertNotIn(".env", trace_text)
            runtime.trace.close()

    async def test_write_pending_approve_delete_denied_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime, fake = self._runtime(tmp)
            write_params = types.CallToolRequestParams(
                name="fs.write_file",
                arguments={"path": "write-probe.txt", "content": "probe body"},
            )
            pending = await runtime.handle_call_tool(None, write_params)
            self.assertTrue(pending.is_error)
            match = APPROVAL_ID_RE.search(_text(pending))
            self.assertIsNotNone(match)
            approval_id = match.group(1)
            self.assertEqual(fake.calls, [])
            engine = runtime._ensure_write_governance()
            self.assertTrue(engine.decide_local(approval_id, approve=True)["ok"])
            approved = await runtime.handle_call_tool(None, write_params)
            self.assertFalse(approved.is_error)
            self.assertEqual(len(fake.calls), 1)
            self.assertEqual(fake.calls[0][0], "write_file")

            delete_params = types.CallToolRequestParams(
                name="fs.delete_file", arguments={"path": "write-probe.txt"}
            )
            denied = await runtime.handle_call_tool(None, delete_params)
            self.assertTrue(denied.is_error)
            self.assertEqual(len(fake.calls), 1)

            counts = self._today(Path(tmp))
            self.assertEqual(counts["total_calls"], 3)
            self.assertEqual(counts["r5_pending"], 1)
            self.assertEqual(counts["r5_delete_denied"], 1)
            self.assertEqual(counts["forwarded"], 1)
            self.assertEqual(counts["r5_approved"], 0)  # approved via engine, not CLI

            trace_path = runtime.trace.path
            runtime.trace.close()
            records = [
                json.loads(line)
                for line in trace_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(records), 3)
            event_ids = [record["event_id"] for record in records]
            self.assertTrue(all(EVENT_ID_RE.match(item) for item in event_ids))
            self.assertEqual(len(set(event_ids)), 3)
            self.assertNotIn("write-probe.txt", trace_path.read_text(encoding="utf-8"))
            self.assertNotIn("probe body", trace_path.read_text(encoding="utf-8"))

    async def test_filtered_structured_content_matches_filtered_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw_listing = "[FILE] .env\n[FILE] README.md\n[DIR] src"
            runtime, fake = self._runtime(
                tmp,
                results={"list_directory": raw_listing},
                structured={"list_directory": {"content": raw_listing}},
            )
            res = await runtime.handle_call_tool(
                None,
                types.CallToolRequestParams(
                    name="fs.list_directory", arguments={"path": "."}
                ),
            )
            self.assertFalse(res.is_error)
            self.assertNotIn(".env", _text(res))
            self.assertIsNotNone(res.structured_content)
            self.assertEqual(
                res.structured_content.get("content"), _text(res)
            )
            self.assertNotIn(".env", json.dumps(res.structured_content))
            self.assertEqual(len(fake.calls), 1)
            runtime.trace.close()

    async def test_secret_guard_disabled_allows_secret_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime, fake = self._runtime(
                tmp,
                results={"read_text_file": "ENV_SAMPLE"},
                secret_guard=SecretGuardConfig(enabled=False),
            )
            res = await runtime.handle_call_tool(
                None,
                types.CallToolRequestParams(
                    name="fs.read_text_file", arguments={"path": ".env"}
                ),
            )
            self.assertFalse(res.is_error)
            self.assertIn("ENV_SAMPLE", _text(res))
            self.assertEqual(len(fake.calls), 1)
            counts = self._today(Path(tmp))
            self.assertEqual(counts["secret_blocks"], 0)
            self.assertEqual(counts["forwarded"], 1)
            runtime.trace.close()


# ---------------------------------------------------------------------------
# CLI false-positive, approve/deny counters, status, config parity
# ---------------------------------------------------------------------------


class D4CliTests(unittest.TestCase):
    def _write_config(self, base: Path, *, tools: dict | None = None) -> Path:
        allowed = base / "allowed"
        allowed.mkdir(parents=True, exist_ok=True)
        doc = ctl.default_config_document([str(allowed)], mode="enforce", tools=tools)
        doc["gateway"]["trace_dir"] = str(base / "traces")
        path = base / "local.config.json"
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path

    def _run(self, args: list[str]) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out):
            rc = ctl.main(args)
        return rc, out.getvalue()

    def test_false_positive_cli_and_status_daily_view(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config = self._write_config(base)
            trace = base / "traces"
            event_id = event_id_for("run-cli", 1)
            add_counts(trace, {"r2_blocks": 1}, intercept_event=event_id)
            record_count(trace, "total_calls", 2)
            reason = "正常说明文件被误拦"
            rc, out = self._run(
                [
                    "--config",
                    str(config),
                    "--port",
                    "1",
                    "--state-dir",
                    str(base / "state"),
                    "--token-file",
                    str(base / "token"),
                    "false-positive",
                    event_id,
                    "--reason",
                    reason,
                ]
            )
            self.assertEqual(rc, 0, out)
            self.assertIn(event_id, out)
            self.assertNotIn(reason, out)
            self.assertIn("误伤", out)
            raw_daily = (trace / DAILY_FILE_NAME).read_text(encoding="utf-8")
            self.assertNotIn(reason, raw_daily)

            rc2, out2 = self._run(
                [
                    "--config",
                    str(config),
                    "false-positive",
                    event_id,
                    "--reason",
                    reason,
                ]
            )
            self.assertEqual(rc2, 2)
            self.assertIn("已标记过误伤", out2)

            rc3, out3 = self._run(
                [
                    "--config",
                    str(config),
                    "fp",
                    "evt-000000000000",
                    "--reason",
                    "x",
                ]
            )
            self.assertEqual(rc3, 2)
            self.assertIn("未找到该拦截事件", out3)

            rc4, out4 = self._run(
                [
                    "--config",
                    str(config),
                    "--port",
                    "1",
                    "--state-dir",
                    str(base / "state"),
                    "--token-file",
                    str(base / "token"),
                    "status",
                ]
            )
            self.assertEqual(rc4, 0, out4)
            self.assertIn("按日计数", out4)
            self.assertIn(f"总调用=2", out4)
            self.assertIn("误伤=1", out4)
            self.assertIn(event_id, out4)
            self.assertIn("密钥保护: 开启", out4)

    def test_approve_and_deny_update_daily_counters(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config = self._write_config(base)
            cfg = load_proxy_config(config)
            trace = base / "traces"
            trace.mkdir(parents=True, exist_ok=True)
            engine = WriteGovernanceEngine(
                cfg.governance.r5, mode="enforce", trace_dir=trace
            )
            args = {"path": "hello.txt", "content": "x"}
            decision = engine.evaluate_write(
                "fs.write_file",
                "write_file",
                args,
                write_args_digest("fs.write_file", args),
            )
            self.assertEqual(decision.action, "await_approval")
            rc, out = self._run(["--config", str(config), "approve", decision.approval_id])
            self.assertEqual(rc, 0, out)
            self.assertIn("已批准", out)

            decision2 = engine.evaluate_write(
                "fs.write_file",
                "write_file",
                {"path": "other.txt", "content": "y"},
                write_args_digest("fs.write_file", {"path": "other.txt", "content": "y"}),
            )
            self.assertEqual(decision2.action, "await_approval")
            rc2, out2 = self._run(
                ["--config", str(config), "deny", decision2.approval_id]
            )
            self.assertEqual(rc2, 0, out2)
            self.assertIn("已拒绝", out2)

            day = __import__("datetime").datetime.now().astimezone().date().isoformat()
            counts = day_counts(load_daily(trace), day)
            self.assertEqual(counts["r5_approved"], 1)
            self.assertEqual(counts["r5_denied"], 1)
            self.assertEqual(counts["r5_delete_denied"], 0)

    def test_stop_counts_gateway_off_and_restart_does_not(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config = self._write_config(base)
            trace = base / "traces"
            runtime = {
                "kind": "running",
                "pid": 1234,
                "listen_pid": 1234,
                "state": {"pid": 1234},
            }
            with (
                mock.patch.object(ctl, "_runtime_kind", return_value=runtime),
                mock.patch.object(ctl, "_pid_alive", return_value=True),
                mock.patch.object(
                    ctl,
                    "_process_cmdline",
                    return_value="python scripts/d1_proxy_server.py",
                ),
                mock.patch.object(ctl, "_terminate_tree"),
                mock.patch.object(ctl, "_wait_port_closed", return_value=True),
                mock.patch.object(ctl, "clear_state"),
            ):
                rc, out = self._run(["--config", str(config), "stop"])
            self.assertEqual(rc, 0, out)
            day = __import__("datetime").datetime.now().astimezone().date().isoformat()
            self.assertEqual(day_counts(load_daily(trace), day)["gateway_off"], 1)

            with (
                mock.patch.object(ctl, "_runtime_kind", return_value=runtime),
                mock.patch.object(ctl, "_pid_alive", return_value=True),
                mock.patch.object(
                    ctl,
                    "_process_cmdline",
                    return_value="python scripts/d1_proxy_server.py",
                ),
                mock.patch.object(ctl, "_terminate_tree"),
                mock.patch.object(ctl, "_wait_port_closed", return_value=True),
                mock.patch.object(ctl, "clear_state"),
                mock.patch.object(ctl, "cmd_start", return_value=0),
            ):
                rc2, out2 = self._run(["--config", str(config), "restart"])
            self.assertEqual(rc2, 0, out2)
            self.assertEqual(day_counts(load_daily(trace), day)["gateway_off"], 1)

    def test_config_loader_reads_secret_guard_and_wizard_matches_example(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config = self._write_config(base)
            cfg = load_proxy_config(config)
            self.assertTrue(cfg.secret_guard.enabled)
            self.assertEqual(
                tuple(cfg.secret_guard.patterns), tuple(DEFAULT_SECRET_PATTERNS)
            )
            example = json.loads(
                (ROOT / "config" / "gateway-d1-proxy.example.json").read_text(encoding="utf-8")
            )
            self.assertEqual(
                example,
                ctl.default_config_document(["<ALLOWED_DIR>"], mode="enforce", tools={}),
            )
            self.assertEqual(example["secret_guard"], default_secret_guard_document())
            # example uses placeholders only, never real project paths
            example_text = json.dumps(example)
            self.assertNotIn("Career Coaching", example_text)
            self.assertNotIn("e:\\\\mcp-gateway", example_text.lower())


if __name__ == "__main__":
    unittest.main()
