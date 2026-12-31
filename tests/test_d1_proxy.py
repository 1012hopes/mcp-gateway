"""D1.1 proxy layer tests: config, tool filtering, namespace mapping, trace."""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from mcp import types

from gateway.proxy import (
    FILESYSTEM_READ_ONLY_TOOLS,
    WRITE_TOOL_DENYLIST,
    ProxyCatalog,
    ProxyConfig,
    ProxyRuntime,
    ProxyTraceWriter,
    ProxyUpstreamSpec,
    build_catalog,
    filter_tools,
    load_proxy_config,
    resolve_exposed_name,
)
from gateway.trace.verify import verify_path

ALL_FS_TOOLS = (
    "read_file",
    "read_text_file",
    "read_media_file",
    "read_multiple_files",
    "write_file",
    "append_file",
    "edit_file",
    "create_directory",
    "list_directory",
    "list_directory_with_sizes",
    "directory_tree",
    "move_file",
    "copy_file",
    "delete_file",
    "delete_directory",
    "search_files",
    "get_file_info",
    "list_allowed_directories",
)


def _tool(name: str, *, read_only: bool | None) -> types.Tool:
    annotations = None
    if read_only is not None:
        annotations = types.ToolAnnotations(read_only_hint=read_only)
    return types.Tool(
        name=name,
        description=f"desc {name}",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}}},
        annotations=annotations,
    )


class ProxyConfigTests(unittest.TestCase):
    def test_example_config_has_placeholder_and_is_rejected(self):
        example = Path(__file__).resolve().parents[1] / "config" / "gateway-d1-proxy.example.json"
        with self.assertRaises(ValueError) as ctx:
            load_proxy_config(example)
        self.assertIn("placeholder", str(ctx.exception))

    def test_valid_config_appends_allowed_dirs_to_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            allowed = Path(tmp) / "allowed"
            allowed.mkdir()
            cfg_path = Path(tmp) / "local.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "gateway": {
                            "name": "test-proxy",
                            "mode": "observe-only",
                            "trace_dir": str(Path(tmp) / "traces"),
                        },
                        "upstreams": [
                            {
                                "name": "fs",
                                "command": "node",
                                "args": ["server.js", "--read-only"],
                                "allowed_dirs": [str(allowed)],
                                "cwd": "{root}",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_proxy_config(cfg_path)
            self.assertEqual(cfg.mode, "observe-only")
            self.assertEqual(cfg.upstreams[0].final_args(), ["server.js", "--read-only", str(allowed.resolve())])
            self.assertEqual(cfg.upstreams[0].allowed_dirs, (str(allowed.resolve()),))

    def test_missing_allowed_dir_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "bad.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "upstreams": [
                            {
                                "name": "fs",
                                "command": "node",
                                "allowed_dirs": [str(Path(tmp) / "does-not-exist")],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_proxy_config(cfg_path)


class ToolFilterAndMappingTests(unittest.TestCase):
    def test_full_filesystem_catalogue_exposes_only_read_only_tools(self):
        tools = [
            _tool(name, read_only=name in FILESYSTEM_READ_ONLY_TOOLS)
            for name in ALL_FS_TOOLS
        ]
        exposed, filtered = filter_tools("fs", tools)
        self.assertEqual(len(exposed), 10)
        self.assertEqual(
            [t.exposed_name for t in exposed],
            [f"fs.{name}" for name in FILESYSTEM_READ_ONLY_TOOLS],
        )
        self.assertEqual(len(filtered), len(WRITE_TOOL_DENYLIST))
        self.assertEqual(
            [f.upstream_name for f in filtered],
            list(WRITE_TOOL_DENYLIST),
        )
        self.assertTrue(all(f.reason == "write_tool_denylist" for f in filtered))

    def test_write_denylist_wins_over_wrong_read_only_annotation(self):
        exposed, filtered = filter_tools(
            "fs", [_tool("write_file", read_only=True)]
        )
        self.assertEqual(exposed, [])
        self.assertEqual(filtered[0].upstream_name, "write_file")
        self.assertEqual(filtered[0].reason, "write_tool_denylist")

    def test_unknown_tool_without_read_only_hint_is_filtered_closed(self):
        exposed, filtered = filter_tools("fs", [_tool("unknown_tool", read_only=None)])
        self.assertEqual(exposed, [])
        self.assertEqual(filtered[0].reason, "not_read_only")

    def test_namespace_mapping_round_trip(self):
        exposed, _ = filter_tools("fs", [_tool("read_text_file", read_only=True)])
        entry = exposed[0]
        self.assertEqual(entry.exposed_name, resolve_exposed_name("fs", "read_text_file"))
        self.assertEqual(entry.exposed_name, "fs.read_text_file")
        self.assertEqual(entry.upstream_name, "read_text_file")
        catalog = build_catalog("fs", [_tool("read_text_file", read_only=True)])
        self.assertIn("fs.read_text_file", catalog.by_exposed())
        self.assertEqual(
            catalog.mapping(),
            {"fs.read_text_file": {"upstream": "fs", "upstream_tool": "read_text_file"}},
        )


class ProxyTraceTests(unittest.TestCase):
    def test_trace_chain_verifies_and_stores_hashes_not_plaintext(self):
        with tempfile.TemporaryDirectory() as tmp:
            writer = ProxyTraceWriter(Path(tmp), run_id="proxy-test-run")
            writer.record(
                offered=["fs.read_text_file"],
                chosen="fs.read_text_file",
                arguments={"path": "very-secret-argument-path.txt"},
                result_payload={
                    "content": [{"type": "text", "text": "PLAINTEXT_RESULT_BODY"}]
                },
                latency_ms=12,
                decision="forward",
                outcome="success",
                upstream="fs",
                upstream_tool="read_text_file",
            )
            writer.record(
                offered=["fs.read_text_file"],
                chosen="fs.write_file",
                arguments={"path": "blocked.txt", "content": "BLOCKED_BODY"},
                result_payload={
                    "content": [{"type": "text", "text": "not exposed"}],
                    "isError": True,
                },
                latency_ms=0,
                decision="block_unknown_tool",
                outcome="error",
                upstream="fs",
                upstream_tool="write_file",
                blocked=True,
            )
            trace_path = writer.path
            writer.close()

            result = verify_path(trace_path)
            self.assertTrue(result.ok, result.summary())
            self.assertEqual(result.records, 2)

            raw = trace_path.read_text(encoding="utf-8")
            for plaintext in (
                "very-secret-argument-path.txt",
                "PLAINTEXT_RESULT_BODY",
                "blocked.txt",
                "BLOCKED_BODY",
            ):
                self.assertNotIn(plaintext, raw)

            records = [json.loads(line) for line in raw.splitlines()]
            self.assertEqual(records[0]["chosen"], "fs.read_text_file")
            self.assertRegex(records[0]["args_hash"], r"^[0-9a-f]{64}$")
            self.assertRegex(records[0]["result_digest"], r"^[0-9a-f]{64}$")
            self.assertEqual(records[0]["latency_ms"], 12)
            self.assertEqual(records[0]["outcome"], "success")
            self.assertEqual(records[0]["decision"], "forward")
            self.assertEqual(records[1]["decision"], "block_unknown_tool")
            self.assertEqual(records[1]["outcome"], "error")
            self.assertTrue(records[1]["blocked"])


class _FakeUpstream:
    name = "fs"

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def call_tool(self, original_name: str, arguments):
        self.calls.append((original_name, dict(arguments or {})))
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="fake-result-body")],
            is_error=False,
        )


class ProxyRuntimeCallTests(unittest.IsolatedAsyncioTestCase):
    async def test_call_tool_maps_namespace_forwards_and_records_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = _FakeUpstream()
            spec = ProxyUpstreamSpec(
                name="fs",
                command="fake",
                args=(),
                allowed_dirs=(tmp,),
                cwd=tmp,
            )
            config = ProxyConfig(
                name="test-proxy", mode="observe-only", trace_dir=Path(tmp), upstreams=(spec,)
            )
            runtime = ProxyRuntime(config, trace_dir=Path(tmp), upstreams=[fake])
            runtime.catalog = ProxyCatalog(
                tools=tuple(
                    filter_tools(
                        "fs",
                        [
                            _tool("read_text_file", read_only=True),
                            _tool("write_file", read_only=False),
                        ],
                    )[0]
                ),
                filtered=tuple(
                    filter_tools(
                        "fs",
                        [
                            _tool("read_text_file", read_only=True),
                            _tool("write_file", read_only=False),
                        ],
                    )[1]
                ),
            )
            runtime._trace_broken = False

            result = await runtime.handle_call_tool(
                None,
                types.CallToolRequestParams(
                    name="fs.read_text_file", arguments={"path": "fake-arg.txt"}
                ),
            )
            self.assertFalse(result.is_error)
            self.assertEqual(fake.calls, [("read_text_file", {"path": "fake-arg.txt"})])

            blocked = await runtime.handle_call_tool(
                None,
                types.CallToolRequestParams(
                    name="fs.write_file",
                    arguments={"path": "x.txt", "content": "nope"},
                ),
            )
            self.assertTrue(blocked.is_error)
            self.assertEqual(len(fake.calls), 1)
            trace_path = runtime.trace.path
            runtime.trace.close()

            verify = verify_path(trace_path)
            self.assertTrue(verify.ok, verify.summary())
            raw = trace_path.read_text(encoding="utf-8")
            self.assertNotIn("fake-arg.txt", raw)
            self.assertNotIn("fake-result-body", raw)
            records = [json.loads(line) for line in raw.splitlines()]
            self.assertEqual(records[0]["chosen"], "fs.read_text_file")
            self.assertEqual(records[0]["decision"], "forward")
            self.assertEqual(records[0]["outcome"], "success")
            self.assertEqual(records[1]["chosen"], "fs.write_file")
            self.assertEqual(records[1]["decision"], "block_unknown_tool")
            self.assertEqual(records[1]["outcome"], "error")


if __name__ == "__main__":
    unittest.main()
