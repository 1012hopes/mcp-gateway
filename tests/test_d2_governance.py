"""D2.1 governance layer tests: R1/R2/R3 rules, switches, trace and status."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from mcp import types

from gateway.governance import (
    DEFAULT_R1_TTL_S,
    DEFAULT_R1_WINDOW_SIZE,
    DEFAULT_R2_WINDOW,
    DEFAULT_R3_MAX_CALLS_PER_HOUR,
    DEFAULT_R3_MAX_CALLS_PER_MINUTE,
    GovernanceConfig,
    GovernanceEngine,
)
from gateway.proxy import (
    ProxyCatalog,
    ProxyConfig,
    ProxyRuntime,
    ProxyTraceWriter,
    ProxyUpstreamSpec,
    filter_tools,
    load_proxy_config,
)
from gateway.session import digest_result
from gateway.trace.verify import verify_path


class FakeClock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += float(seconds)


def _result(text: str, *, is_error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)], is_error=is_error
    )


def _payload(result: types.CallToolResult) -> dict:
    return result.model_dump(mode="json", exclude_none=True)


def _text(result: types.CallToolResult) -> str:
    return "\n".join(getattr(item, "text", "") for item in result.content)


def _engine(
    config: GovernanceConfig,
    clock: FakeClock,
    *,
    offered=("fs.read_text_file", "fs.list_directory"),
    status_file: Path | None = None,
) -> GovernanceEngine:
    return GovernanceEngine(config, offered, status_file=status_file, clock=clock)


def _forward(
    engine: GovernanceEngine,
    tool: str,
    args_hash: str,
    text: str,
    *,
    is_error: bool = False,
) -> tuple[types.CallToolResult, object]:
    plan = engine.pre_call(tool, args_hash)
    if plan.action != "forward":
        assert plan.result is not None
        return plan.result, plan
    result = _result(text, is_error=is_error)
    plan = engine.finish_forward(
        plan,
        tool=tool,
        args_hash=args_hash,
        result_payload=_payload(result),
        result=result,
    )
    return result, plan


class GovernanceConfigTests(unittest.TestCase):
    def test_defaults_are_enforce_with_documented_thresholds(self):
        cfg = GovernanceConfig.from_dict(None)
        self.assertEqual(cfg.mode, "enforce")
        self.assertEqual(cfg.r1.window_size, DEFAULT_R1_WINDOW_SIZE)
        self.assertEqual(cfg.r1.ttl_s, DEFAULT_R1_TTL_S)
        self.assertEqual(cfg.r2.window, DEFAULT_R2_WINDOW)
        self.assertEqual(cfg.r3.max_calls_per_minute, DEFAULT_R3_MAX_CALLS_PER_MINUTE)
        self.assertEqual(cfg.r3.max_calls_per_hour, DEFAULT_R3_MAX_CALLS_PER_HOUR)

    def test_partial_overrides_and_validation(self):
        cfg = GovernanceConfig.from_dict(
            {
                "mode": "observe-only",
                "rules": {
                    "R1": {"enabled": False, "window_size": 3, "ttl_s": 1.5},
                    "R2": {"window": 2},
                    "R3": {"enabled": False, "max_calls_per_minute": 5},
                },
            }
        )
        self.assertEqual(cfg.mode, "observe-only")
        self.assertFalse(cfg.r1.enabled)
        self.assertEqual(cfg.r1.window_size, 3)
        self.assertEqual(cfg.r2.window, 2)
        self.assertEqual(cfg.r3.max_calls_per_minute, 5)
        for raw in (
            {"mode": "bogus"},
            {"rules": {"R1": {"window_size": 0}}},
            {"rules": {"R1": {"ttl_s": 0}}},
            {"rules": {"R2": {"window": 1}}},
            {"rules": {"R3": {"max_calls_per_minute": 0}}},
            {"rules": {"R9": {"enabled": True}}},
            {"rules": {"R1": {"enabled": "yes"}}},
        ):
            with self.assertRaises(ValueError):
                GovernanceConfig.from_dict(raw)

    def test_load_proxy_config_reads_governance_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            allowed = Path(tmp) / "allowed"
            allowed.mkdir()
            cfg_path = Path(tmp) / "local.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "gateway": {"name": "p", "mode": "observe-only"},
                        "upstreams": [
                            {
                                "name": "fs",
                                "command": "node",
                                "args": ["server.js"],
                                "allowed_dirs": [str(allowed)],
                            }
                        ],
                        "governance": {
                            "mode": "observe-only",
                            "rules": {"R2": {"window": 3}},
                        },
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_proxy_config(cfg_path)
            self.assertEqual(cfg.governance.mode, "observe-only")
            self.assertEqual(cfg.governance.r2.window, 3)
            self.assertEqual(cfg.governance.r1.window_size, DEFAULT_R1_WINDOW_SIZE)


class R1DuplicateTests(unittest.TestCase):
    def _r1_config(self, **r1_extra) -> GovernanceConfig:
        return GovernanceConfig.from_dict(
            {
                "mode": "enforce",
                "rules": {
                    "R1": {"enabled": True, **r1_extra},
                    "R2": {"enabled": False},
                    "R3": {"enabled": False},
                },
            }
        )

    def test_duplicate_read_returns_cached_result_with_warning(self):
        clock = FakeClock()
        engine = _engine(self._r1_config(), clock)
        first_result, first_plan = _forward(engine, "fs.read_text_file", "h1", "alpha")
        self.assertEqual(first_plan.action, "forward")
        self.assertEqual(engine.rule_hits["R1"], 0)

        plan = engine.pre_call("fs.read_text_file", "h1")
        self.assertEqual(plan.action, "cache")
        self.assertEqual(plan.rule, "R1")
        self.assertEqual(plan.decision, "halt_duplicate")
        self.assertFalse(plan.result.is_error)
        text = _text(plan.result)
        self.assertIn("alpha", text)
        self.assertIn("[gateway] cache", text)
        self.assertIn("rule=R1", text)
        self.assertIn("文件可能已变化", text)
        self.assertIn("首次调用时间", text)
        self.assertIn("first_called_at=", text)
        self.assertEqual(plan.trace_payload, _payload(first_result))
        self.assertEqual(digest_result(plan.trace_payload), digest_result(_payload(first_result)))
        self.assertEqual(engine.rule_hits["R1"], 1)
        self.assertEqual(engine.action_counts, {"forward": 1, "cache": 1, "block": 0})

    def test_sliding_window_eviction_forces_upstream_forward(self):
        clock = FakeClock()
        engine = _engine(self._r1_config(window_size=2), clock)
        _forward(engine, "fs.read_text_file", "ha", "A")
        _forward(engine, "fs.read_text_file", "hb", "B")
        _forward(engine, "fs.read_text_file", "hc", "C")
        plan = engine.pre_call("fs.read_text_file", "ha")
        self.assertEqual(plan.action, "forward")
        self.assertNotIn("cache", plan.decision)

    def test_ttl_expiry_forces_upstream_forward(self):
        clock = FakeClock()
        engine = _engine(self._r1_config(ttl_s=10), clock)
        _forward(engine, "fs.read_text_file", "h1", "alpha")
        clock.advance(5)
        self.assertEqual(engine.pre_call("fs.read_text_file", "h1").action, "cache")
        clock.advance(6)
        plan = engine.pre_call("fs.read_text_file", "h1")
        self.assertEqual(plan.action, "forward")
        self.assertIsNone(plan.rule)

    def test_error_result_is_not_cached(self):
        clock = FakeClock()
        engine = _engine(self._r1_config(), clock)
        _forward(engine, "fs.read_text_file", "h1", "boom", is_error=True)
        plan = engine.pre_call("fs.read_text_file", "h1")
        self.assertEqual(plan.action, "forward")

    def test_status_file_has_hashes_only_no_plaintext(self):
        with tempfile.TemporaryDirectory() as tmp:
            status_path = Path(tmp) / "governance-status.json"
            clock = FakeClock()
            engine = _engine(
                self._r1_config(), clock, status_file=status_path
            )
            args_hash = "a" * 64
            _forward(engine, "fs.read_text_file", args_hash, "SECRET_RESULT_BODY")
            engine.pre_call("fs.read_text_file", args_hash)
            raw = status_path.read_text(encoding="utf-8")
            self.assertNotIn("SECRET_RESULT_BODY", raw)
            data = json.loads(raw)
            self.assertEqual(data["schema"], "d2-governance-status-v1")
            self.assertEqual(data["rule_hits"]["R1"], 1)
            self.assertEqual(data["current_window"]["size"], 2)
            self.assertEqual(
                data["current_window"]["entries"][0]["args_hash"], args_hash
            )
            self.assertEqual(len(data["recent_interceptions"]), 1)
            self.assertEqual(data["recent_interceptions"][0]["action"], "cache")


class R2NoProgressTests(unittest.TestCase):
    def _r2_config(self, window: int = 4, **extra) -> GovernanceConfig:
        rules = {
            "R1": {"enabled": False},
            "R2": {"enabled": True, "window": window},
            "R3": {"enabled": False},
        }
        rules.update(extra)
        return GovernanceConfig.from_dict({"mode": "enforce", "rules": rules})

    def test_plateau_after_four_identical_fingerprints_blocks_next_call(self):
        clock = FakeClock()
        engine = _engine(self._r2_config(), clock)
        for idx in range(4):
            plan = engine.pre_call("fs.read_text_file", f"h{idx}")
            self.assertEqual(plan.action, "forward")
            result = _result("same")
            engine.finish_forward(
                plan,
                tool="fs.read_text_file",
                args_hash=f"h{idx}",
                result_payload=_payload(result),
                result=result,
            )
        summary = engine.window_summary()
        self.assertTrue(summary["r2_tripped"])
        self.assertEqual(summary["r2_consecutive"], 4)

        blocked = engine.pre_call("fs.read_text_file", "h4")
        self.assertEqual(blocked.action, "block")
        self.assertEqual(blocked.rule, "R2")
        self.assertEqual(blocked.decision, "halt_no_progress")
        self.assertTrue(blocked.blocked)
        self.assertTrue(blocked.result.is_error)
        text = _text(blocked.result)
        for needle in ("[gateway] block", "rule=R2", "不要重试同一调用", "停下", "换一种"):
            self.assertIn(needle, text)
        self.assertEqual(engine.rule_hits["R2"], 1)
        self.assertEqual(engine.action_counts["block"], 1)

    def test_new_tool_exploration_resets_plateau(self):
        clock = FakeClock()
        engine = _engine(self._r2_config(), clock)
        for idx in range(4):
            plan = engine.pre_call("fs.read_text_file", f"h{idx}")
            result = _result("same")
            engine.finish_forward(
                plan,
                tool="fs.read_text_file",
                args_hash=f"h{idx}",
                result_payload=_payload(result),
                result=result,
            )
        self.assertTrue(engine.window_summary()["r2_tripped"])
        explore = engine.pre_call("fs.list_directory", "hd")
        self.assertEqual(explore.action, "forward")
        self.assertIsNone(explore.rule)
        result = _result("dir-listing-changed")
        engine.finish_forward(
            explore,
            tool="fs.list_directory",
            args_hash="hd",
            result_payload=_payload(result),
            result=result,
        )
        summary = engine.window_summary()
        self.assertFalse(summary["r2_tripped"])
        self.assertEqual(summary["r2_consecutive"], 1)
        allowed = engine.pre_call("fs.read_text_file", "h9")
        self.assertEqual(allowed.action, "forward")

    def test_window_minimum_is_two(self):
        with self.assertRaises(ValueError):
            GovernanceConfig.from_dict(
                {"mode": "enforce", "rules": {"R2": {"window": 1}}}
            )


class R3BudgetTests(unittest.TestCase):
    def _r3_config(self, *, minute: int, hour: int, **extra) -> GovernanceConfig:
        rules = {
            "R1": {"enabled": False},
            "R2": {"enabled": False},
            "R3": {"enabled": True, "max_calls_per_minute": minute, "max_calls_per_hour": hour},
        }
        rules.update(extra)
        return GovernanceConfig.from_dict({"mode": "enforce", "rules": rules})

    def test_minute_budget_blocks_and_reports_remaining_wait(self):
        clock = FakeClock()
        engine = _engine(self._r3_config(minute=2, hour=100), clock)
        _forward(engine, "fs.read_text_file", "h1", "one")
        _forward(engine, "fs.read_text_file", "h2", "two")
        blocked = engine.pre_call("fs.read_text_file", "h3")
        self.assertEqual(blocked.action, "block")
        self.assertEqual(blocked.rule, "R3")
        self.assertEqual(blocked.decision, "halt_budget")
        text = _text(blocked.result)
        self.assertIn("rule=R3", text)
        self.assertIn("每分钟调用上限 2 次", text)
        self.assertIn("wait_seconds=60", text)
        self.assertIn("不要立即重试同一调用", text)
        clock.advance(30)
        blocked_30 = engine.pre_call("fs.read_text_file", "h4")
        self.assertEqual(blocked_30.rule, "R3")
        self.assertIn("wait_seconds=30", _text(blocked_30.result))
        clock.advance(31)
        allowed = engine.pre_call("fs.read_text_file", "h5")
        self.assertEqual(allowed.action, "forward")

    def test_hour_budget_blocks_with_long_wait(self):
        clock = FakeClock()
        engine = _engine(self._r3_config(minute=100, hour=2), clock)
        _forward(engine, "fs.read_text_file", "h1", "one")
        clock.advance(61)
        _forward(engine, "fs.read_text_file", "h2", "two")
        clock.advance(61)
        blocked = engine.pre_call("fs.read_text_file", "h3")
        self.assertEqual(blocked.action, "block")
        self.assertEqual(blocked.rule, "R3")
        text = _text(blocked.result)
        self.assertIn("每小时调用上限 2 次", text)
        self.assertRegex(text, r"wait_seconds=\d+")
        wait = int(text.split("wait_seconds=")[1].split()[0])
        self.assertGreater(wait, 3000)
        self.assertLessEqual(wait, 3600)


class GovernanceSwitchTests(unittest.TestCase):
    def test_mode_off_disables_every_rule(self):
        clock = FakeClock()
        cfg = GovernanceConfig.from_dict({"mode": "off"})
        engine = _engine(cfg, clock)
        for idx in range(5):
            result, plan = _forward(engine, "fs.read_text_file", "h1", "same")
            self.assertEqual(plan.action, "forward")
            self.assertIsNone(plan.rule)
            self.assertNotIn("[gateway] cache", _text(result))
        self.assertEqual(engine.rule_hits, {"R1": 0, "R2": 0, "R3": 0})
        self.assertEqual(engine.window_summary()["mode"], "off")

    def test_observe_only_records_would_hit_without_blocking_or_caching(self):
        clock = FakeClock()
        cfg = GovernanceConfig.from_dict(
            {
                "mode": "observe-only",
                "rules": {
                    "R1": {"enabled": True, "window_size": 2, "ttl_s": 300},
                    "R2": {"enabled": True, "window": 4},
                    "R3": {"enabled": True, "max_calls_per_minute": 1, "max_calls_per_hour": 100},
                },
            }
        )
        engine = _engine(cfg, clock)
        first, p1 = _forward(engine, "fs.read_text_file", "h1", "alpha")
        self.assertEqual(p1.action, "forward")
        self.assertNotIn("[gateway] cache", _text(first))
        # Second call hits both R3 would-budget and R1 would-cache; priority R3 first.
        second, p2 = _forward(engine, "fs.read_text_file", "h1", "alpha")
        self.assertEqual(p2.action, "forward")
        self.assertEqual(p2.rule, "R3")
        self.assertEqual(p2.would_action, "block")
        self.assertFalse(p2.enforced)
        self.assertNotIn("[gateway] block", _text(second))
        self.assertEqual(engine.rule_hits["R3"], 1)
        self.assertEqual(engine.action_counts["cache"], 0)
        self.assertEqual(engine.action_counts["block"], 0)

    def test_observe_only_r1_and_r2_would_behaviours(self):
        clock = FakeClock()
        cfg = GovernanceConfig.from_dict(
            {
                "mode": "observe-only",
                "rules": {
                    "R1": {"enabled": True},
                    "R2": {"enabled": True, "window": 4},
                    "R3": {"enabled": False},
                },
            }
        )
        engine = _engine(cfg, clock)
        _forward(engine, "fs.read_text_file", "h1", "alpha")
        second, p2 = _forward(engine, "fs.read_text_file", "h1", "alpha")
        self.assertEqual(p2.action, "forward")
        self.assertEqual(p2.rule, "R1")
        self.assertEqual(p2.would_action, "cache")
        self.assertIn("alpha", _text(second))
        self.assertNotIn("[gateway] cache", _text(second))
        for idx in range(4):
            _forward(engine, "fs.read_text_file", f"r2-{idx}", "same")
        self.assertTrue(engine.window_summary()["r2_tripped"])
        fifth, p5 = _forward(engine, "fs.read_text_file", "r2-x", "same")
        self.assertEqual(p5.action, "forward")
        self.assertEqual(p5.rule, "R2")
        self.assertEqual(p5.would_action, "block")
        self.assertFalse(p5.enforced)
        self.assertNotIn("[gateway] block", _text(fifth))

    def test_disabling_individual_rule_keeps_others_working(self):
        clock = FakeClock()
        cfg = GovernanceConfig.from_dict(
            {
                "mode": "enforce",
                "rules": {
                    "R1": {"enabled": True},
                    "R2": {"enabled": False},
                    "R3": {"enabled": False},
                },
            }
        )
        engine = _engine(cfg, clock)
        _forward(engine, "fs.read_text_file", "h1", "alpha")
        plan = engine.pre_call("fs.read_text_file", "h1")
        self.assertEqual(plan.action, "cache")
        self.assertEqual(plan.rule, "R1")
        # R2/R3 disabled means plateau and budget cannot block.
        for idx in range(6):
            _forward(engine, "fs.read_text_file", f"x{idx}", "same")
        self.assertFalse(engine.window_summary()["r2_tripped"])


class ProxyTraceAndStatusTests(unittest.TestCase):
    def test_governance_trace_fields_verify_and_no_plaintext(self):
        with tempfile.TemporaryDirectory() as tmp:
            writer = ProxyTraceWriter(Path(tmp), run_id="d2-trace-test")
            writer.record(
                offered=["fs.read_text_file"],
                chosen="fs.read_text_file",
                arguments={"path": "SECRET_PATH.txt"},
                result_payload={"content": [{"type": "text", "text": "SECRET_BODY"}]},
                latency_ms=3,
                decision="halt_duplicate",
                outcome="success",
                upstream="fs",
                upstream_tool="read_text_file",
                action="cache",
                rule="R1",
                window_summary={"window_size": 2, "r2_consecutive": 2, "r2_state_hash": "abc"},
                attempted=["R1", "R2", "R3"],
                rules_version="d2.1-governance(enforce)",
            )
            writer.record(
                offered=["fs.read_text_file"],
                chosen="fs.read_text_file",
                arguments={"path": "SECRET_PATH_2.txt"},
                result_payload={
                    "content": [{"type": "text", "text": "[gateway] block | rule=R2 | SECRET_BLOCK_BODY"}],
                    "isError": True,
                },
                latency_ms=1,
                decision="halt_no_progress",
                outcome="error",
                upstream="fs",
                upstream_tool="read_text_file",
                action="block",
                rule="R2",
                window_summary={"window_size": 2, "r2_consecutive": 4, "r2_state_hash": "abc"},
                attempted=["R1", "R2", "R3"],
                blocked=True,
                rules_version="d2.1-governance(enforce)",
            )
            writer.close()
            verify = verify_path(writer.path)
            self.assertTrue(verify.ok, verify.summary())
            raw = writer.path.read_text(encoding="utf-8")
            for secret in ("SECRET_PATH.txt", "SECRET_BODY", "SECRET_PATH_2.txt", "SECRET_BLOCK_BODY"):
                self.assertNotIn(secret, raw)
            records = [json.loads(line) for line in raw.splitlines()]
            self.assertEqual(records[0]["action"], "cache")
            self.assertEqual(records[0]["rule"], "R1")
            self.assertEqual(records[0]["window_summary"]["window_size"], 2)
            self.assertEqual(records[1]["action"], "block")
            self.assertEqual(records[1]["rule"], "R2")
            self.assertTrue(records[1]["stop_check"]["hit"])
            self.assertTrue(records[1]["blocked"])


class _FakeUpstream:
    name = "fs"

    def __init__(self, result_text: str = "fake-result-body") -> None:
        self.calls: list[tuple[str, dict]] = []
        self.result_text = result_text

    async def call_tool(self, original_name: str, arguments):
        self.calls.append((original_name, dict(arguments or {})))
        return _result(self.result_text)


class ProxyGovernanceIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_proxy_runtime_caches_duplicate_and_records_action_rule_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = _FakeUpstream("CACHEABLE_BODY")
            spec = ProxyUpstreamSpec(
                name="fs",
                command="fake",
                args=(),
                allowed_dirs=(tmp,),
                cwd=tmp,
            )
            config = ProxyConfig(
                name="test-proxy",
                mode="observe-only",
                trace_dir=Path(tmp),
                upstreams=(spec,),
            )
            runtime = ProxyRuntime(config, trace_dir=Path(tmp), upstreams=[fake])
            tools = filter_tools(
                "fs",
                [
                    types.Tool(
                        name="read_text_file",
                        description="read",
                        input_schema={"type": "object", "properties": {"path": {"type": "string"}}},
                        annotations=types.ToolAnnotations(read_only_hint=True),
                    ),
                    types.Tool(
                        name="write_file",
                        description="write",
                        input_schema={"type": "object", "properties": {"path": {"type": "string"}}},
                        annotations=types.ToolAnnotations(read_only_hint=True),
                    ),
                ],
            )
            runtime.catalog = ProxyCatalog(tools=tuple(tools[0]), filtered=tuple(tools[1]))
            params = types.CallToolRequestParams(
                name="fs.read_text_file", arguments={"path": "same.txt"}
            )
            first = await runtime.handle_call_tool(None, params)
            self.assertFalse(first.is_error)
            self.assertIn("CACHEABLE_BODY", _text(first))
            second = await runtime.handle_call_tool(None, params)
            self.assertFalse(second.is_error)
            self.assertIn("[gateway] cache", _text(second))
            self.assertIn("文件可能已变化", _text(second))
            self.assertEqual(len(fake.calls), 1)
            trace_path = runtime.trace.path
            runtime.trace.close()
            verify = verify_path(trace_path)
            self.assertTrue(verify.ok, verify.summary())
            records = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["action"] for r in records], ["forward", "cache"])
            self.assertEqual(records[1]["rule"], "R1")
            self.assertIn("window_summary", records[1])
            self.assertNotIn("same.txt", trace_path.read_text(encoding="utf-8"))
            self.assertNotIn("CACHEABLE_BODY", trace_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
