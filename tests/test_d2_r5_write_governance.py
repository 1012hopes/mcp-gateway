"""D2.2 R5 write governance tests: tier table, approval binding, anti-reuse, chain."""
from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from mcp import types

from gateway.governance import GovernanceConfig
from gateway.proxy import (
    ProxyCatalog,
    ProxyConfig,
    ProxyRuntime,
    ProxyUpstreamSpec,
    filter_tools,
)
from gateway.trace.verify import verify_path
from gateway.write_governance import (
    R5Config,
    WriteGovernanceEngine,
    WritePolicy,
    format_summary_line,
    load_classification,
    summarize_arguments,
    write_args_digest,
)

APPROVAL_ID_RE = re.compile(r"approval_id=(apr-[0-9a-f]+)")
CONTENT = "R5 测试写入内容 secret-body-12345\n"


class FakeClock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _result(text: str, *, is_error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)], is_error=is_error
    )


def _text(result: types.CallToolResult) -> str:
    return "\n".join(
        block.text for block in result.content if isinstance(block, types.TextContent)
    )


def _engine(tmp: str, clock: FakeClock, mode: str = "enforce", **r5_kwargs):
    kwargs = {"enabled": True}
    kwargs.update(r5_kwargs)
    r5 = R5Config(**kwargs)
    return WriteGovernanceEngine(
        r5,
        mode=mode,
        trace_dir=Path(tmp),
        clock=clock,
        write_tools=["fs.write_file", "fs.append_file", "fs.delete_file"],
    )


def _write(
    engine: WriteGovernanceEngine,
    *,
    exposed: str = "fs.write_file",
    upstream: str = "write_file",
    arguments: dict | None = None,
):
    args = arguments if arguments is not None else {"path": "note.txt", "content": CONTENT}
    args_hash = write_args_digest(exposed, args)
    return engine.evaluate_write(exposed, upstream, args, args_hash), args_hash


def _chain_events(engine: WriteGovernanceEngine):
    return [
        rec["r5_event"]
        for rec in engine.chain.records()
        if isinstance(rec.get("r5_event"), dict)
    ]


# ---------------------------------------------------------------------------
# tier table
# ---------------------------------------------------------------------------


class WriteClassificationTests(unittest.TestCase):
    def test_table_has_three_tiers_with_expected_defaults_and_rationale(self):
        table = load_classification()
        self.assertEqual(
            set(table),
            {
                "create_directory",
                "copy_file",
                "write_file",
                "append_file",
                "edit_file",
                "move_file",
                "delete_file",
                "delete_directory",
            },
        )
        for tool in ("create_directory", "copy_file"):
            self.assertEqual(table[tool].tier, "low")
            self.assertEqual(table[tool].default_action, "allow")
        for tool in ("write_file", "append_file", "edit_file", "move_file"):
            self.assertEqual(table[tool].tier, "medium")
            self.assertEqual(table[tool].default_action, "confirm")
        for tool in ("delete_file", "delete_directory"):
            self.assertEqual(table[tool].tier, "high")
            self.assertEqual(table[tool].default_action, "deny")
        for spec in table.values():
            self.assertTrue(spec.rationale.strip(), f"{spec.tool} missing rationale")

    def test_high_risk_cannot_be_configured_allow(self):
        with self.assertRaises(ValueError) as ctx:
            WritePolicy(R5Config(enabled=True, tools={"delete_file": "allow"}))
        self.assertIn("high-risk", str(ctx.exception))
        with self.assertRaises(ValueError):
            WritePolicy(R5Config(enabled=True, tools={"delete_directory": "allow"}))

    def test_medium_risk_cannot_be_configured_allow_but_can_deny(self):
        with self.assertRaises(ValueError):
            WritePolicy(R5Config(enabled=True, tools={"write_file": "allow"}))
        policy = WritePolicy(R5Config(enabled=True, tools={"write_file": "deny"}))
        self.assertEqual(policy.entry_for("write_file").action, "deny")

    def test_high_risk_confirmed_enable_still_requires_confirmation(self):
        policy = WritePolicy(R5Config(enabled=True, tools={"delete_file": "confirm"}))
        entry = policy.entry_for("delete_file")
        self.assertEqual(entry.action, "confirm")
        self.assertTrue(entry.requires_confirmation)
        self.assertEqual(policy.entry_for("delete_directory").action, "deny")

    def test_low_risk_can_be_tightened_to_confirm_or_deny(self):
        policy = WritePolicy(
            R5Config(
                enabled=True,
                tools={"create_directory": "confirm", "copy_file": "deny"},
            )
        )
        self.assertEqual(policy.entry_for("create_directory").action, "confirm")
        self.assertTrue(policy.entry_for("create_directory").requires_confirmation)
        self.assertEqual(policy.entry_for("copy_file").action, "deny")

    def test_unknown_tool_override_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            WritePolicy(R5Config(enabled=True, tools={"chmod_file": "confirm"}))
        self.assertIn("chmod_file", str(ctx.exception))

    def test_classification_file_requires_rationale_and_valid_tier(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text(
                json.dumps({"tools": [{"tool": "x", "tier": "high", "default_action": "deny", "rationale": ""}]}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_classification(bad)
            bad.write_text(
                json.dumps(
                    {
                        "tools": [
                            {"tool": "x", "tier": "medium", "default_action": "allow", "rationale": "r"}
                        ]
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_classification(bad)

    def test_governance_config_parses_r5_section_and_keeps_defaults(self):
        cfg = GovernanceConfig.from_dict(
            {"mode": "enforce", "rules": {"R5": {"enabled": True, "approval_ttl_s": 30}}}
        )
        self.assertTrue(cfg.r5.enabled)
        self.assertEqual(cfg.r5.approval_ttl_s, 30.0)
        self.assertEqual(cfg.r5.request_ttl_s, 300.0)
        self.assertIn("R5", cfg.to_dict()["rules"])
        with self.assertRaises(ValueError):
            GovernanceConfig.from_dict({"rules": {"R5": {"request_ttl_s": -1}}})

    def test_description_suffix_mentions_tier_and_policy(self):
        policy = WritePolicy(R5Config())
        suffix = policy.description_suffix("write_file")
        self.assertIn("tier=medium", suffix)
        self.assertIn("policy=confirm", suffix)
        self.assertIn("本机带外确认", suffix)
        self.assertIn("policy=deny", policy.description_suffix("delete_file"))
        self.assertIn("fail-closed", policy.description_suffix("unknown_tool"))


# ---------------------------------------------------------------------------
# argument binding + summary
# ---------------------------------------------------------------------------


class ArgumentBindingTests(unittest.TestCase):
    def test_digest_binds_exact_content_without_trimming(self):
        a = write_args_digest("fs.write_file", {"path": "a.txt", "content": "abc"})
        b = write_args_digest("fs.write_file", {"path": "a.txt", "content": "abc "})
        self.assertNotEqual(a, b)
        self.assertEqual(
            a, write_args_digest("fs.write_file", {"content": "abc", "path": "a.txt"})
        )

    def test_digest_binds_tool_name(self):
        args = {"path": "a.txt", "content": "abc"}
        self.assertNotEqual(
            write_args_digest("fs.write_file", args),
            write_args_digest("fs.append_file", args),
        )

    def test_digest_distinguishes_secret_like_substrings(self):
        # The R1 read identity redacts credential-shaped text; the R5 binding
        # must NOT, otherwise an approved content could authorise a different one.
        a = write_args_digest("fs.write_file", {"path": "a.txt", "content": "key sk-aaaaaaaaaaaa"})
        b = write_args_digest("fs.write_file", {"path": "a.txt", "content": "key sk-bbbbbbbbbbbb"})
        self.assertNotEqual(a, b)

    def test_summary_write_file_has_length_hash_but_no_content(self):
        summary = summarize_arguments("write_file", {"path": "note.txt", "content": CONTENT, "mode": "x"})
        self.assertEqual(summary["path"], "note.txt")
        self.assertEqual(summary["content_len"], len(CONTENT.encode("utf-8")))
        self.assertEqual(len(summary["content_sha256"]), 64)
        self.assertEqual(summary["extra_argument_names"], ["mode"])
        dumped = json.dumps(summary, ensure_ascii=False)
        self.assertNotIn(CONTENT.strip(), dumped)
        self.assertIn("content_len=", format_summary_line(summary))
        self.assertIn("path=note.txt", format_summary_line(summary))

    def test_summary_edit_move_and_paths_have_no_text_bodies(self):
        edit = summarize_arguments(
            "edit_file",
            {"path": "doc.md", "edits": [{"oldText": "OLD_BODY", "newText": "NEW_BODY"}]},
        )
        self.assertEqual(edit["edits_count"], 1)
        self.assertEqual(edit["edits"][0]["old_len"], len("OLD_BODY"))
        dumped = json.dumps(edit, ensure_ascii=False)
        self.assertNotIn("OLD_BODY", dumped)
        self.assertNotIn("NEW_BODY", dumped)
        moved = summarize_arguments("move_file", {"source": "a.txt", "destination": "b.txt"})
        self.assertEqual((moved["source"], moved["destination"]), ("a.txt", "b.txt"))


# ---------------------------------------------------------------------------
# engine: approval lifecycle
# ---------------------------------------------------------------------------


class EngineApprovalFlowTests(unittest.TestCase):
    def test_pending_resend_approve_execute_single_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock)
            d1, args_hash = _write(engine)
            self.assertEqual(d1.action, "await_approval")
            self.assertEqual(d1.decision, "halt_write_pending")
            self.assertRegex(d1.approval_id or "", r"^apr-[0-9a-f]{10}$")
            self.assertIn("pending_approval", d1.text or "")
            self.assertIn("请用户在本机", d1.text or "")
            self.assertIn("不要", d1.text or "")
            self.assertIn("path=note.txt", d1.text or "")
            self.assertEqual(engine.store.counts()["pending"], 1)

            # resend while pending: same id, still blocked, no new row
            clock.advance(5)
            d2, _ = _write(engine)
            self.assertEqual(d2.action, "await_approval")
            self.assertEqual(d2.approval_id, d1.approval_id)
            self.assertIn("resent=true", d2.text or "")
            self.assertEqual(engine.store.counts()["total"], 1)

            # local approval by the user (never through the model)
            res = engine.decide_local(d1.approval_id, approve=True, note="ok")
            self.assertTrue(res["ok"])
            self.assertEqual(res["action"], "approved")

            # resend after approval -> forwarded once, credential consumed
            d3, _ = _write(engine)
            self.assertEqual(d3.action, "forward")
            self.assertEqual(d3.source, "approval")
            self.assertEqual(d3.approval_id, d1.approval_id)
            self.assertEqual(d3.args_hash, args_hash)
            self.assertIn("approve_execute", d3.forward_notice())
            engine.finish_write(d3, result_payload={"text": "Successfully wrote"}, is_error=False)
            self.assertEqual(engine.store.get(d1.approval_id)["status"], "consumed")

            # replay after consumption -> fresh pending (single use)
            d4, _ = _write(engine)
            self.assertEqual(d4.action, "await_approval")
            self.assertNotEqual(d4.approval_id, d1.approval_id)
            self.assertEqual(engine.store.counts()["consumed"], 1)

            # approving the consumed id again is rejected
            again = engine.decide_local(d1.approval_id, approve=True)
            self.assertFalse(again["ok"])
            self.assertIn("consumed", again["error"])

            events = [e["event"] for e in _chain_events(engine)]
            self.assertEqual(
                events,
                ["pending", "pending", "approved", "executed", "pending"],
            )
            self.assertTrue(verify_path(engine.chain_path).ok)
            self.assertEqual(engine.counters["executed"], 1)
            self.assertEqual(engine.counters["pending"], 2)
            self.assertEqual(engine.counters["pending_resent"], 1)

    def test_local_deny_is_sticky_and_changed_args_start_new_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock)
            d1, _ = _write(engine)
            res = engine.decide_local(d1.approval_id, approve=False, note="用途不明")
            self.assertTrue(res["ok"])
            self.assertEqual(res["action"], "denied")

            d2, _ = _write(engine)
            self.assertEqual(d2.action, "deny")
            self.assertEqual(d2.decision, "halt_write_denied")
            self.assertEqual(d2.source, "local_denied")
            self.assertEqual(d2.approval_id, d1.approval_id)
            self.assertIn("用户已在本机拒绝", d2.text or "")
            self.assertIn("用途不明", d2.text or "")
            self.assertEqual(engine.counters["denied_local"], 1)

            # approving a denied row is rejected
            self.assertFalse(engine.decide_local(d1.approval_id, approve=True)["ok"])

            # changed content -> args hash differs -> new pending, not denied
            d3, _ = _write(
                engine, arguments={"path": "note.txt", "content": CONTENT + "changed"}
            )
            self.assertEqual(d3.action, "await_approval")
            self.assertNotEqual(d3.approval_id, d1.approval_id)

            # after denial_ttl the same call becomes pending again
            clock.advance(engine.config.denial_ttl_s + 1)
            d4, _ = _write(engine)
            self.assertEqual(d4.action, "await_approval")
            self.assertNotIn(d4.approval_id, {d1.approval_id, d3.approval_id})

    def test_approval_expiry_forces_reapproval(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock, approval_ttl_s=10)
            d1, _ = _write(engine)
            self.assertTrue(engine.decide_local(d1.approval_id, approve=True)["ok"])
            clock.advance(11)
            d2, _ = _write(engine)
            self.assertEqual(d2.action, "await_approval")
            self.assertNotEqual(d2.approval_id, d1.approval_id)
            self.assertIn("previous=expired:", d2.text or "")
            self.assertIn(d1.approval_id, d2.text or "")
            self.assertIn("approval_expired", d2.text or "")
            self.assertIn("上一次审批已过期", d2.text or "")
            self.assertEqual(engine.store.get(d1.approval_id)["status"], "expired")
            self.assertEqual(engine.counters["expired"], 1)
            # the fresh pending can be approved and used
            self.assertTrue(engine.decide_local(d2.approval_id, approve=True)["ok"])
            d3, _ = _write(engine)
            self.assertEqual(d3.action, "forward")
            engine.finish_write(d3, result_payload={"text": "ok"}, is_error=False)
            events = [e["event"] for e in _chain_events(engine)]
            self.assertEqual(
                events, ["pending", "approved", "expired", "pending", "approved", "executed"]
            )

    def test_request_expiry_forces_new_pending_and_cli_rejects_stale_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock, request_ttl_s=30)
            d1, _ = _write(engine)
            clock.advance(31)
            d2, _ = _write(engine)
            self.assertEqual(d2.action, "await_approval")
            self.assertNotEqual(d2.approval_id, d1.approval_id)
            self.assertIn("request_expired", d2.text or "")
            self.assertEqual(engine.store.get(d1.approval_id)["status"], "expired")
            stale = engine.decide_local(d1.approval_id, approve=True)
            self.assertFalse(stale["ok"])
            self.assertIn("非 pending", stale["error"].replace("当前状态为 expired", "非 pending"))
            events = [e["event"] for e in _chain_events(engine)]
            self.assertEqual(events, ["pending", "expired", "pending"])

    def test_decide_local_on_expired_pending_reports_expired(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock, request_ttl_s=30)
            d1, _ = _write(engine)
            clock.advance(31)
            res = engine.decide_local(d1.approval_id, approve=True)
            self.assertFalse(res["ok"])
            self.assertIn("已过期", res["error"])
            self.assertEqual(engine.store.get(d1.approval_id)["status"], "expired")

    def test_cross_tool_approval_is_not_reusable(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock)
            args = {"path": "note.txt", "content": CONTENT}
            d_write, _ = _write(engine, exposed="fs.write_file", upstream="write_file", arguments=args)
            self.assertTrue(engine.decide_local(d_write.approval_id, approve=True)["ok"])
            # same arguments, different tool -> NOT covered by the write_file approval
            d_append, _ = _write(
                engine, exposed="fs.append_file", upstream="append_file", arguments=args
            )
            self.assertEqual(d_append.action, "await_approval")
            self.assertNotEqual(d_append.approval_id, d_write.approval_id)
            # the write_file approval is still unconsumed and still works
            d_exec, _ = _write(engine, exposed="fs.write_file", upstream="write_file", arguments=args)
            self.assertEqual(d_exec.action, "forward")
            self.assertEqual(d_exec.approval_id, d_write.approval_id)

    def test_queue_full_blocks_new_pending_but_not_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock, max_pending=2)
            d1, _ = _write(engine, arguments={"path": "a.txt", "content": "1"})
            d2, _ = _write(engine, arguments={"path": "b.txt", "content": "2"})
            self.assertEqual(d1.action, "await_approval")
            self.assertEqual(d2.action, "await_approval")
            d3, _ = _write(engine, arguments={"path": "c.txt", "content": "3"})
            self.assertEqual(d3.action, "deny")
            self.assertEqual(d3.decision, "halt_write_queue_full")
            self.assertIsNone(d3.approval_id)
            self.assertIn("待审批队列已满", d3.text or "")
            self.assertEqual(engine.counters["queue_full"], 1)
            # resend of an already pending call still works (same id)
            d1b, _ = _write(engine, arguments={"path": "a.txt", "content": "1"})
            self.assertEqual(d1b.approval_id, d1.approval_id)

    def test_high_risk_delete_default_deny_without_queue_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock)
            d, _ = _write(
                engine,
                exposed="fs.delete_file",
                upstream="delete_file",
                arguments={"path": "victim.txt"},
            )
            self.assertEqual(d.action, "deny")
            self.assertEqual(d.decision, "halt_write_denied")
            self.assertEqual(d.source, "policy_deny")
            self.assertEqual(d.tier, "high")
            self.assertIn("默认拒绝", d.text or "")
            self.assertIn("不要重试", d.text or "")
            self.assertIsNone(d.approval_id)
            self.assertEqual(engine.store.counts()["total"], 0)
            events = _chain_events(engine)
            self.assertEqual([e["event"] for e in events], ["denied"])
            self.assertEqual(events[0]["source"], "policy_deny")
            self.assertEqual(engine.counters["denied_policy"], 1)

    def test_high_risk_confirm_enable_uses_approval_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock, tools={"delete_file": "confirm"})
            d1, _ = _write(
                engine,
                exposed="fs.delete_file",
                upstream="delete_file",
                arguments={"path": "victim.txt"},
            )
            self.assertEqual(d1.action, "await_approval")
            self.assertEqual(d1.tier, "high")
            self.assertTrue(engine.decide_local(d1.approval_id, approve=True)["ok"])
            d2, _ = _write(
                engine,
                exposed="fs.delete_file",
                upstream="delete_file",
                arguments={"path": "victim.txt"},
            )
            self.assertEqual(d2.action, "forward")
            # delete_directory (still deny) is untouched by the delete_file override
            d3, _ = _write(
                engine,
                exposed="fs.delete_directory",
                upstream="delete_directory",
                arguments={"path": "victim_dir"},
            )
            self.assertEqual(d3.action, "deny")

    def test_low_risk_default_allow_still_records_executed_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock)
            d, _ = _write(
                engine,
                exposed="fs.create_directory",
                upstream="create_directory",
                arguments={"path": "newdir"},
            )
            self.assertEqual(d.action, "forward")
            self.assertEqual(d.source, "policy_allow")
            self.assertEqual(d.tier, "low")
            self.assertIn("policy_allow", d.forward_notice())
            engine.finish_write(d, result_payload={"text": "created"}, is_error=False)
            events = _chain_events(engine)
            self.assertEqual([e["event"] for e in events], ["executed"])
            self.assertEqual(events[0]["source"], "policy_allow")
            self.assertEqual(engine.store.counts()["total"], 0)
            self.assertEqual(engine.counters["policy_allow_forward"], 1)

    def test_observe_only_records_would_but_does_not_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock, mode="observe-only")
            d, _ = _write(engine)
            self.assertEqual(d.action, "forward")
            self.assertEqual(d.source, "observe")
            self.assertFalse(d.enforced)
            self.assertEqual(d.would_action, "await_approval")
            self.assertEqual(engine.store.counts()["total"], 0)
            self.assertEqual(engine.counters["would"], 1)

    def test_unknown_upstream_write_tool_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock)
            d, _ = _write(
                engine, exposed="fs.chmod_file", upstream="chmod_file", arguments={"path": "a"}
            )
            self.assertEqual(d.action, "deny")
            self.assertEqual(d.tier, "unknown")
            self.assertIn("默认拒绝", d.text or "")

    def test_status_payload_reports_pending_counts_and_policy_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock)
            d1, _ = _write(engine)
            payload = engine.status_payload()
            self.assertEqual(payload["schema"], "d2.2-r5-status-v1")
            self.assertEqual(payload["counts"]["pending"], 1)
            self.assertEqual(len(payload["pending"]), 1)
            self.assertEqual(payload["pending"][0]["approval_id"], d1.approval_id)
            self.assertEqual(payload["pending"][0]["summary"]["path"], "note.txt")
            self.assertEqual(payload["write_calls"]["pending"], 1)
            self.assertTrue(payload["policy_table"])
            self.assertTrue(Path(payload["policy_file"]).exists())
            policy_on_disk = json.loads(
                Path(payload["policy_file"]).read_text(encoding="utf-8")
            )
            self.assertEqual(
                {item["tool"]: item["action"] for item in policy_on_disk["tools"]},
                {item["tool"]: item["action"] for item in payload["policy_table"]},
            )


# ---------------------------------------------------------------------------
# hash chain + no plaintext
# ---------------------------------------------------------------------------


class ChainIntegrityTests(unittest.TestCase):
    def test_chain_verifies_and_never_stores_content_or_path_plaintext(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock)
            d1, _ = _write(engine, arguments={"path": "secret-dir/note.txt", "content": CONTENT})
            self.assertTrue(engine.decide_local(d1.approval_id, approve=True)["ok"])
            d2, _ = _write(engine, arguments={"path": "secret-dir/note.txt", "content": CONTENT})
            engine.finish_write(d2, result_payload={"text": CONTENT}, is_error=False)
            d3, _ = _write(
                engine,
                exposed="fs.delete_file",
                upstream="delete_file",
                arguments={"path": "secret-dir/note.txt"},
            )
            self.assertEqual(d3.action, "deny")

            chain_text = engine.chain_path.read_text(encoding="utf-8")
            self.assertNotIn(CONTENT.strip(), chain_text)
            self.assertNotIn("secret-dir", chain_text)
            self.assertNotIn("note.txt", chain_text)
            verify = verify_path(engine.chain_path)
            self.assertTrue(verify.ok, verify.summary())
            decisions = [rec["decision"] for rec in engine.chain.records()]
            self.assertEqual(
                decisions,
                ["halt_write_pending", "approve_write", "execute_write", "halt_write_denied"],
            )
            # the queue summary may hold the path for the human reviewer, never the content
            raw_db = engine.db_path.read_bytes()
            self.assertNotIn(CONTENT.strip().encode("utf-8"), raw_db)
            row = engine.store.get(d1.approval_id)
            self.assertEqual(row["summary"]["path"], "secret-dir/note.txt")
            self.assertNotIn(CONTENT.strip(), json.dumps(row["summary"], ensure_ascii=False))

    def test_tampered_chain_blocks_further_appends_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            engine = _engine(tmp, clock)
            d1, _ = _write(engine, arguments={"path": "a.txt", "content": "one"})
            # tamper with the first record's decision field
            lines = engine.chain_path.read_text(encoding="utf-8").splitlines()
            record = json.loads(lines[0])
            record["decision"] = "forward"
            lines[0] = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
            engine.chain_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertFalse(verify_path(engine.chain_path).ok)
            before = engine.store.counts()["total"]
            with self.assertRaises(ValueError):
                _write(engine, arguments={"path": "b.txt", "content": "two"})
            # DB transaction rolled back together with the refused chain append
            self.assertEqual(engine.store.counts()["total"], before)


# ---------------------------------------------------------------------------
# proxy integration (exposure, pending -> approve -> forward, trace, chain)
# ---------------------------------------------------------------------------


class _FakeUpstream:
    name = "fs"

    def __init__(self, result_text: str = "fake-write-ok") -> None:
        self.calls: list[tuple[str, dict]] = []
        self.result_text = result_text

    async def call_tool(self, original_name: str, arguments):
        self.calls.append((original_name, dict(arguments or {})))
        return _result(self.result_text)


def _tool(name: str, *, read_only: bool = True) -> types.Tool:
    return types.Tool(
        name=name,
        description=f"{name} tool",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}}},
        annotations=types.ToolAnnotations(read_only_hint=read_only),
    )


class FilterWriteToolExposureTests(unittest.TestCase):
    def test_without_policy_write_tools_are_filtered_as_before(self):
        exposed, filtered = filter_tools("fs", [_tool("read_text_file"), _tool("write_file", read_only=False)])
        self.assertEqual([t.exposed_name for t in exposed], ["fs.read_text_file"])
        self.assertEqual([f.reason for f in filtered], ["write_tool_denylist"])

    def test_with_policy_write_tools_are_exposed_with_tier_suffix(self):
        policy = WritePolicy(R5Config())
        exposed, filtered = filter_tools(
            "fs",
            [
                _tool("read_text_file"),
                _tool("write_file", read_only=True),  # broken hint must not matter
                _tool("delete_file", read_only=False),
            ],
            write_policy=policy,
        )
        self.assertEqual(
            [t.exposed_name for t in exposed],
            ["fs.read_text_file", "fs.write_file", "fs.delete_file"],
        )
        self.assertEqual(filtered, [])
        by_name = {t.exposed_name: t for t in exposed}
        write = by_name["fs.write_file"]
        self.assertEqual(write.write_tier, "medium")
        self.assertEqual(write.write_policy, "confirm")
        self.assertFalse(write.annotations.read_only_hint)
        self.assertIn("tier=medium", write.description)
        delete = by_name["fs.delete_file"]
        self.assertEqual(delete.write_tier, "high")
        self.assertEqual(delete.write_policy, "deny")
        self.assertIsNone(by_name["fs.read_text_file"].write_tier)


class ProxyWriteGovernanceTests(unittest.IsolatedAsyncioTestCase):
    def _runtime(self, tmp: str, *, r5: R5Config | None = None, tools: list[str] | None = None):
        r5 = r5 or R5Config(enabled=True, request_ttl_s=300, approval_ttl_s=120)
        fake = _FakeUpstream()
        spec = ProxyUpstreamSpec(
            name="fs", command="fake", args=(), allowed_dirs=(tmp,), cwd=tmp
        )
        config = ProxyConfig(
            name="test-proxy",
            mode="observe-only",
            trace_dir=Path(tmp),
            upstreams=(spec,),
            governance=GovernanceConfig(mode="enforce", r5=r5),
        )
        runtime = ProxyRuntime(config, trace_dir=Path(tmp), upstreams=[fake])
        catalog_tools = [
            _tool(name, read_only=(name == "read_text_file"))
            for name in (tools or ["read_text_file", "write_file", "delete_file", "create_directory"])
        ]
        exposed, filtered = filter_tools(
            "fs", catalog_tools, write_policy=WritePolicy(r5)
        )
        runtime.catalog = ProxyCatalog(tools=tuple(exposed), filtered=tuple(filtered))
        return runtime, fake

    async def test_write_pending_approve_forward_once_and_trace_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime, fake = self._runtime(tmp)
            params = types.CallToolRequestParams(
                name="fs.write_file",
                arguments={"path": "note.txt", "content": "SUPER_SECRET_BODY"},
            )
            first = await runtime.handle_call_tool(None, params)
            self.assertTrue(first.is_error)
            self.assertIn("pending_approval", _text(first))
            self.assertIn("本机", _text(first))
            self.assertIn("不要", _text(first))
            self.assertEqual(fake.calls, [])
            match = APPROVAL_ID_RE.search(_text(first))
            self.assertIsNotNone(match)
            approval_id = match.group(1)

            r5_engine = runtime._ensure_write_governance()
            self.assertTrue(r5_engine.decide_local(approval_id, approve=True)["ok"])

            second = await runtime.handle_call_tool(None, params)
            self.assertFalse(second.is_error)
            self.assertIn("fake-write-ok", _text(second))
            self.assertIn("[gateway] approved", _text(second))
            self.assertEqual(len(fake.calls), 1)
            self.assertEqual(fake.calls[0][0], "write_file")

            # replay after consumption is a fresh pending (credential single use)
            third = await runtime.handle_call_tool(None, params)
            self.assertTrue(third.is_error)
            self.assertIn("pending_approval", _text(third))
            self.assertEqual(len(fake.calls), 1)
            new_id = APPROVAL_ID_RE.search(_text(third)).group(1)
            self.assertNotEqual(new_id, approval_id)

            trace_path = runtime.trace.path
            runtime.trace.close()
            verify = verify_path(trace_path)
            self.assertTrue(verify.ok, verify.summary())
            records = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["decision"] for r in records], ["halt_write_pending", "forward", "halt_write_pending"])
            self.assertEqual([r["action"] for r in records], ["await_approval", "forward", "await_approval"])
            self.assertTrue(all(r["rule"] == "R5" for r in records))
            self.assertTrue(records[0]["blocked"])
            self.assertEqual(records[1]["r5"]["approval_id"], approval_id)
            self.assertEqual(records[1]["r5"]["source"], "approval")
            trace_text = trace_path.read_text(encoding="utf-8")
            self.assertNotIn("SUPER_SECRET_BODY", trace_text)
            self.assertNotIn("note.txt", trace_text)

            chain = verify_path(r5_engine.chain_path)
            self.assertTrue(chain.ok, chain.summary())
            events = [rec["r5_event"]["event"] for rec in r5_engine.chain.records()]
            self.assertEqual(events, ["pending", "approved", "executed", "pending"])
            self.assertNotIn("SUPER_SECRET_BODY", r5_engine.chain_path.read_text(encoding="utf-8"))

            # status snapshot written by the proxy carries the r5 section
            status = json.loads(runtime.status_file.read_text(encoding="utf-8"))
            self.assertIn("r5", status)
            self.assertEqual(status["r5"]["counts"]["pending"], 1)
            self.assertEqual(status["r5"]["counts"]["consumed"], 1)

    async def test_delete_is_denied_by_default_and_not_forwarded(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime, fake = self._runtime(tmp)
            params = types.CallToolRequestParams(
                name="fs.delete_file", arguments={"path": "victim.txt"}
            )
            result = await runtime.handle_call_tool(None, params)
            self.assertTrue(result.is_error)
            text = _text(result)
            self.assertIn("默认拒绝", text)
            self.assertIn("tool=fs.delete_file", text)
            self.assertNotIn("approval_id=", text)
            self.assertEqual(fake.calls, [])
            trace_path = runtime.trace.path
            runtime.trace.close()
            records = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(records[0]["decision"], "halt_write_denied")
            self.assertEqual(records[0]["action"], "deny")
            self.assertTrue(records[0]["blocked"])
            self.assertEqual(records[0]["rule"], "R5")
            self.assertEqual(runtime._ensure_write_governance().store.counts()["total"], 0)

    async def test_low_risk_write_is_forwarded_without_approval_and_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime, fake = self._runtime(tmp)
            params = types.CallToolRequestParams(
                name="fs.create_directory", arguments={"path": "newdir"}
            )
            first = await runtime.handle_call_tool(None, params)
            second = await runtime.handle_call_tool(None, params)
            self.assertFalse(first.is_error)
            self.assertFalse(second.is_error)
            self.assertIn("policy_allow", _text(first))
            self.assertNotIn("[gateway] cache", _text(second))
            self.assertEqual(len(fake.calls), 2)
            trace_path = runtime.trace.path
            runtime.trace.close()
            records = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["action"] for r in records], ["forward", "forward"])
            self.assertTrue(all(r["rule"] == "R5" for r in records))
            self.assertEqual(records[0]["r5"]["source"], "policy_allow")
            # R1 window stays empty: write calls never enter the read cache
            self.assertEqual(records[-1]["window_summary"]["window_size"], 0)
            self.assertEqual(records[-1]["window_summary"]["action_counts"]["cache"], 0)
            self.assertEqual(records[-1]["window_summary"]["rule_hits"]["R1"], 0)


if __name__ == "__main__":
    unittest.main()
