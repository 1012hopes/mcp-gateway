"""M1.5 regression: R6 must only consider still-missing evidence.

The real-LLM smoke exposed a false R6: after sql.schema and
sql.rows.incidents were obtained, the gated window dropped
sqlite.list_tables/sqlite.describe_table (the schema producers), and R6
reported sql.schema unreachable even though it was already satisfied.

(a) satisfied schema + missing repos whose producer sqlite.query is offered ->
    R6 must not fire and the sqlite.query action must be forwarded;
(b) truly missing evidence with no offered producer -> R6 DEGRADED, reason
    mentions only the missing evidence;
(c) complete evidence -> R6 silent, R4 still halts HALTED_COMPLETE.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    import mcp  # noqa: F401

    HAS_MCP = True
except ImportError:  # pragma: no cover
    HAS_MCP = False

if HAS_MCP:
    from agent import load_tasks, run_task_sync
    from agent.policy import Action, ScriptedPolicy
    from gateway.config import GatewayConfig, load_config
    from gateway.evidence import load_evidence_model
    from gateway.rules.evidence_complete import EvidenceComplete
    from gateway.rules.unreachable import EvidenceUnreachable
    from gateway.session import RunSession
    from gateway.trace.sink import JsonlSink
    from gateway.transport import Gateway
    from tasks.checkers import answers_from_turns, check

REQUIRED = {"sql.schema", "sql.rows.incidents", "sql.rows.repos"}


@unittest.skipUnless(HAS_MCP, "mcp SDK not installed (run inside .venv)")
class R6MissingScopeUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.config = load_config()
        self.model = load_evidence_model(self.config.evidence_model)
        sink = JsonlSink(Path(self._tmp.name) / "run.jsonl", run_id="r6-scope")
        self.addCleanup(sink.close)
        self.session = RunSession(
            sink=sink, run_id="r6-scope", required=set(REQUIRED)
        )
        self.gateway = Gateway(self.config, [], self.session, evidence=self.model)
        self.r6 = EvidenceUnreachable(self.model)
        self.r4 = EvidenceComplete()

    def _ctx(self, *, evidence, available):
        return self.gateway.stop_context(
            "sqlite.query",
            "args-hash",
            available=tuple(available),
            evidence=dict(evidence),
        )

    def test_a_satisfied_schema_not_unreachable_when_only_repos_missing(self):
        ctx = self._ctx(
            evidence={"sql.schema": "done", "sql.rows.incidents": "done"},
            available=("sqlite.query", "wiki.search"),
        )
        self.assertEqual(ctx.missing, frozenset({"sql.rows.repos"}))
        self.assertEqual(ctx.unreachable, frozenset())
        self.assertIsNone(self.r6.check(ctx))

    def test_b_really_unreachable_names_only_missing_evidence(self):
        ctx = self._ctx(
            evidence={"sql.schema": "done", "sql.rows.incidents": "done"},
            available=("wiki.search",),
        )
        self.assertEqual(ctx.unreachable, frozenset({"sql.rows.repos"}))
        verdict = self.r6.check(ctx)
        self.assertIsNotNone(verdict)
        self.assertEqual(verdict.state, "DEGRADED")
        self.assertEqual(verdict.decision, "halt_evidence_unreachable")
        self.assertIn("sql.rows.repos", verdict.reason)
        self.assertNotIn("sql.schema", verdict.reason)
        self.assertNotIn("sql.rows.incidents", verdict.reason)

    def test_c_complete_evidence_still_r4(self):
        full = {
            "sql.schema": "done",
            "sql.rows.incidents": "done",
            "sql.rows.repos": "done",
        }
        ctx = self._ctx(evidence=full, available=("wiki.search",))
        self.assertEqual(ctx.missing, frozenset())
        self.assertEqual(ctx.unreachable, frozenset())
        self.assertIsNone(self.r6.check(ctx))
        verdict = self.r4.check(ctx)
        self.assertIsNotNone(verdict)
        self.assertEqual(verdict.rule, "R4")
        self.assertEqual(verdict.state, "HALTED_COMPLETE")


@unittest.skipUnless(HAS_MCP, "mcp SDK not installed (run inside .venv)")
class R6SatisfiedSchemaActionForwardedE2E(unittest.TestCase):
    """Reproduces the M1 smoke seq4 shape against the real gateway subprocess."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.task = {task.id: task for task in load_tasks()}["t01"]
        script = [
            Action("sqlite.list_tables", {}),
            Action("wiki.list_spaces", {}),
            Action(
                "sqlite.query",
                {
                    "sql": "select id, repo, severity from incidents where resolved_at is null order by id",
                    "limit": 50,
                },
            ),
            Action(
                "sqlite.query",
                {"sql": "select name, stars from repos order by name", "limit": 50},
            ),
        ]
        cls.result = run_task_sync(
            cls.task,
            policy=ScriptedPolicy(script),
            run_id="r6-satisfied-schema-e2e",
            trace_dir=Path(cls._tmp.name),
            extra_args=[],
        )
        cls.records = [
            json.loads(line)
            for line in cls.result.trace_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_fourth_call_forwarded_not_false_r6(self):
        self.assertGreaterEqual(len(self.records), 4)
        fourth = self.records[3]
        self.assertIn("sqlite.query", fourth["offered"])
        self.assertNotIn("sqlite.list_tables", fourth["offered"])
        self.assertNotIn("sqlite.describe_table", fourth["offered"])
        self.assertEqual(fourth["chosen"], "sqlite.query")
        self.assertNotEqual(fourth["decision"], "halt_evidence_unreachable")
        self.assertEqual(fourth["evidence_added"], ["sql.rows.repos"])
        self.assertIn("sql.rows.repos", fourth["stop_check"]["evidence"])
        self.assertNotIn("sql.rows.repos", fourth["stop_check"]["missing"])
        self.assertIsNotNone(self.result.halt)
        self.assertEqual(self.result.halt["rule"], "R4")
        verdict = check(self.task.id, answers_from_turns(self.result.turns))
        self.assertTrue(verdict.ok, verdict.detail)


@unittest.skipUnless(HAS_MCP, "mcp SDK not installed (run inside .venv)")
class R4CompletePathStillWorksE2E(unittest.TestCase):
    """Deterministic t01 governed path still halts complete via R4."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.task = {task.id: task for task in load_tasks()}["t01"]
        cls.result = run_task_sync(
            cls.task,
            run_id="r4-complete-path-e2e",
            trace_dir=Path(cls._tmp.name),
            extra_args=[],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_r4_completes_with_good_answer(self):
        self.assertIsNotNone(self.result.halt)
        self.assertEqual(self.result.halt["rule"], "R4")
        self.assertEqual(self.result.halt["state"], "HALTED_COMPLETE")
        verdict = check(self.task.id, answers_from_turns(self.result.turns))
        self.assertTrue(verdict.ok, verdict.detail)


if __name__ == "__main__":
    unittest.main()
