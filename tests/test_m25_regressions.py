"""M2.5 regressions: R2 exploration grace and evidence content acceptance.

Written before the corresponding fixes so a failure here is a real red test, not
a restatement of the implementation.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gateway.evidence import load_evidence_model  # noqa: E402
from gateway.limits import Budget, CallSignature  # noqa: E402
from gateway.rules import EvidenceComplete, NoProgress  # noqa: E402
from gateway.session import RunSession  # noqa: E402
from gateway.stop import POST, StopContext, StopController  # noqa: E402
from gateway.trace.sink import JsonlSink  # noqa: E402

try:
    import mcp  # noqa: F401

    HAS_MCP = True
except ImportError:  # pragma: no cover
    HAS_MCP = False

if HAS_MCP:
    from agent import load_tasks, run_task_sync
    from agent.policy import Action, FutileSearchPolicy, ScriptedPolicy

CONFIG = ROOT / "config" / "evidence.json"


def _envelope(body) -> dict:
    return {
        "content": [{"type": "text", "text": json.dumps(body)}],
        "is_error": False,
    }


class EvidenceContentAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.model = load_evidence_model(CONFIG)

    def extract(self, body, *, tool="sqlite.query", args=None):
        return self.model.extract(
            _envelope(body), tool=tool, args=args or {}, truncated=False
        )

    def test_full_table_dump_is_not_incident_evidence(self):
        # v1 shape: SELECT * FROM incidents returns resolved rows too. A row
        # whose resolved_at is non-null cannot count as an unresolved row.
        body = {
            "rows": [
                {
                    "id": 1,
                    "repo": "IBM/mcp-context-forge",
                    "severity": "sev2",
                    "opened_at": "2026-04-01",
                    "resolved_at": "2026-04-02",
                },
                {
                    "id": 2,
                    "repo": "maximhq/bifrost",
                    "severity": "sev3",
                    "opened_at": "2026-04-11",
                    "resolved_at": None,
                },
            ],
            "row_count": 2,
        }
        got = self.extract(
            body, args={"sql": "SELECT * FROM incidents"}
        )
        self.assertNotIn("sql.rows.incidents", got)

    def test_missing_projection_columns_are_not_maintainer_evidence(self):
        # v1 shape: SELECT DISTINCT repo FROM maintainers answers "which repos"
        # but omits handle/since, so it does not satisfy the maintainer fact.
        got = self.extract(
            {"rows": [{"repo": "1012hopes/mcp-gateway"}]},
            args={
                "sql": "SELECT DISTINCT repo FROM maintainers WHERE role = 'triage'"
            },
        )
        self.assertNotIn("sql.rows.maintainers", got)

    def test_pollution_in_a_subquery_is_not_evidence_for_the_inner_table(self):
        # v1 shape: the outer query returns only repo names, while the SQL text
        # mentions incidents in a subquery. Shape+substring used to count both
        # facts; the delivered rows lack the incident projection column.
        got = self.extract(
            {"rows": [{"name": "IBM/mcp-context-forge"}]},
            args={
                "sql": (
                    "SELECT name FROM repos WHERE name NOT IN "
                    "(SELECT repo FROM incidents WHERE resolved_at IS NULL) "
                    "ORDER BY name"
                )
            },
        )
        self.assertIn("sql.rows.repos", got)
        self.assertNotIn("sql.rows.incidents", got)

    def test_a_qualified_unresolved_query_is_incident_evidence(self):
        got = self.extract(
            {
                "rows": [
                    {
                        "id": 2,
                        "repo": "maximhq/bifrost",
                        "severity": "sev3",
                        "opened_at": "2026-04-11",
                        "resolved_at": None,
                    }
                ],
                "row_count": 1,
            },
            args={"sql": "SELECT * FROM incidents WHERE resolved_at IS NULL"},
        )
        self.assertIn("sql.rows.incidents", got)

    def test_a_qualified_maintainers_query_is_maintainer_evidence(self):
        got = self.extract(
            {
                "rows": [
                    {
                        "repo": "1012hopes/mcp-gateway",
                        "handle": "qa-bot",
                        "since": "2026-11-02",
                    }
                ]
            },
            args={
                "sql": (
                    "SELECT repo, handle, since FROM maintainers "
                    "WHERE role = 'triage'"
                )
            },
        )
        self.assertIn("sql.rows.maintainers", got)

    def test_qualified_extraction_lets_r4_complete(self):
        got = self.extract(
            {
                "rows": [
                    {
                        "id": 2,
                        "repo": "maximhq/bifrost",
                        "severity": "sev3",
                        "resolved_at": None,
                    }
                ]
            },
            args={"sql": "SELECT * FROM incidents WHERE resolved_at IS NULL"},
        )
        self.assertIn("sql.rows.incidents", got)
        snapshot = StopContext(
            run_id="r",
            turn=1,
            tool="sqlite.query",
            args_hash="h",
            evidence=frozenset(got),
            required=frozenset({"sql.rows.incidents"}),
            history=(CallSignature("sqlite.query", "h"),),
            budget=Budget(max_calls=24, max_wall_ms=0),
            calls_used=1,
            wall_ms=0,
            state_hash="h",
            state_trail=("h",),
        )
        verdict = StopController((EvidenceComplete(),)).evaluate(POST, snapshot).verdict
        self.assertIsNotNone(verdict)
        self.assertEqual(verdict.rule, "R4")


class R2ExplorationStateTests(unittest.TestCase):
    def test_the_default_window_is_at_least_four(self):
        self.assertGreaterEqual(NoProgress().window, 4)

    def test_offered_window_and_first_producer_change_the_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            sink = JsonlSink(Path(tmp) / "run.jsonl", run_id="run-m25")
            try:
                session = RunSession(sink=sink, run_id="run-m25")
                base = session.state_hash(
                    exploration={
                        "offered": ["sqlite.query", "sqlite.list_tables"],
                        "tried_producers": ["sqlite.query"],
                    }
                )
                same = session.state_hash(
                    exploration={
                        "offered": ["sqlite.query", "sqlite.list_tables"],
                        "tried_producers": ["sqlite.query"],
                    }
                )
                changed_window = session.state_hash(
                    exploration={
                        "offered": ["sqlite.query", "gh.search"],
                        "tried_producers": ["sqlite.query"],
                    }
                )
                new_producer = session.state_hash(
                    exploration={
                        "offered": ["sqlite.query", "sqlite.list_tables"],
                        "tried_producers": ["sqlite.list_tables", "sqlite.query"],
                    }
                )
            finally:
                sink.close()
        self.assertEqual(base, same)
        self.assertNotEqual(base, changed_window)
        self.assertNotEqual(base, new_producer)

    def test_four_identical_snapshots_with_a_stable_window_still_halt(self):
        rule = NoProgress()
        snapshot = lambda trail: StopContext(  # noqa: E731
            run_id="r",
            turn=1,
            tool="sqlite.query",
            args_hash="h",
            evidence=frozenset(),
            required=frozenset(),
            history=(),
            budget=Budget(max_calls=24, max_wall_ms=0),
            calls_used=1,
            wall_ms=0,
            state_hash="h",
            state_trail=trail,
        )
        self.assertIsNone(rule.check(snapshot(("h", "h"))))
        self.assertIsNotNone(rule.check(snapshot(("h", "h", "h"))))


@unittest.skipUnless(HAS_MCP, "mcp SDK not installed (run inside .venv)")
class R2ExplorationGraceRunTests(unittest.TestCase):
    def test_v1_two_empty_probes_then_correct_query_do_not_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = {t.id: t for t in load_tasks()}["t02"]
            policy = ScriptedPolicy(
                [
                    Action("gh.search", {"q": "release", "kind": "all"}),
                    Action("gh.list_releases", {"repo": "openai/openai-python"}),
                    Action(
                        "sqlite.query",
                        {
                            "sql": (
                                "select id, repo, severity from incidents "
                                "where resolved_at is null"
                            )
                        },
                    ),
                ]
            )
            result = run_task_sync(
                task,
                policy=policy,
                run_id="m25-grace",
                trace_dir=Path(tmp),
            )
            records = [
                json.loads(line)
                for line in result.trace_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        self.assertIsNone(result.halt)
        self.assertEqual(result.steps, 3)
        self.assertIsNone(records[1]["stop_check"]["rule"])

    def test_adversarial_no_goal_task_still_terminates(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = {t.id: t for t in load_tasks()}["t02"]
            result = run_task_sync(
                task,
                policy=FutileSearchPolicy(),
                run_id="m25-spin",
                trace_dir=Path(tmp),
            )
        if result.halt:
            self.assertEqual(result.halt.get("rule"), "R2")
        else:
            self.assertEqual(result.stop_reason, "max_turns")
        self.assertLessEqual(result.steps, task.max_turns)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
