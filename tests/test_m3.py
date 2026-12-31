"""M3 frozen filesystem suite / evidence-config / scale sanity tests (offline)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.policy import Observation  # noqa: E402
from agent.tasks import load_tasks  # noqa: E402
from gateway.evidence import load_evidence_model  # noqa: E402
from tasks_holdout import checkers as holdout_checkers  # noqa: E402
from tasks_smoke import checkers as smoke_checkers  # noqa: E402


def obs(index, tool, args, text, is_error=False):
    return Observation(index=index, tool=tool, args=args, blocks=(text,), is_error=is_error)


class FrozenTaskTests(unittest.TestCase):
    def test_holdout_has_ten_distinct_tasks(self):
        tasks = load_tasks(ROOT / "tasks_holdout")
        self.assertEqual([t.id for t in tasks], [f"h{i:02d}" for i in range(1, 11)])
        self.assertEqual(len({t.goal for t in tasks}), 10)
        for task in tasks:
            self.assertTrue(task.required_evidence, task.id)
            self.assertEqual(task.policy, "llm")

    def test_smoke_has_five_distinct_tasks(self):
        tasks = load_tasks(ROOT / "tasks_smoke")
        self.assertEqual([t.id for t in tasks], [f"s{i:02d}" for i in range(1, 6)])
        for task in tasks:
            self.assertTrue(task.required_evidence, task.id)

    def test_all_m3_required_evidence_is_declared(self):
        model = load_evidence_model(ROOT / "config" / "evidence.json")
        for directory in ("tasks_holdout", "tasks_smoke"):
            for task in load_tasks(ROOT / directory):
                for ev_type in task.required_evidence:
                    self.assertIsNotNone(model.spec(ev_type), f"{task.id} -> {ev_type}")


class FilesystemEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = load_evidence_model(ROOT / "config" / "evidence.json")

    def extract(self, tool, args, text="body"):
        payload = {"structured_content": {"content": text}, "is_error": False}
        return self.model.extract(payload, tool=tool, args=args)

    def test_readme_text_matches_only_readme_predicate(self):
        found = self.extract("fs.read_text_file", {"path": "README.md"})
        self.assertIn("fs.readme_content", found)
        self.assertNotIn("fs.readme_content", self.extract("fs.read_text_file", {"path": "notes/alpha.txt"}))

    def test_multi_file_bundle_requires_all_files(self):
        both = {"paths": ["docs/architecture.md", "docs/runbook.md"]}
        self.assertIn("fs.multi_docs_bundle", self.extract("fs.read_multiple_files", both))
        one = {"paths": ["docs/architecture.md"]}
        self.assertNotIn("fs.multi_docs_bundle", self.extract("fs.read_multiple_files", one))
        notes = {"paths": ["notes/alpha.txt", "notes/beta.txt"]}
        self.assertIn("fs.notes_bundle", self.extract("fs.read_multiple_files", notes))

    def test_error_result_is_not_evidence(self):
        payload = {"structured_content": {"content": "ENOENT"}, "is_error": True}
        self.assertEqual(self.model.extract(payload, tool="fs.read_text_file", args={"path": "README.md"}), {})


class HoldoutCheckerTests(unittest.TestCase):
    NOTES = {
        "alpha.txt": ("ready", "Ada"),
        "beta.txt": ("blocked", "Ben"),
        "gamma.txt": ("ready", "Cy"),
        "delta.txt": ("review", "Da"),
        "epsilon.txt": ("ready", "Eli"),
    }

    def _notes_text(self):
        return "\n---\n".join(
            f"notes/{name}:\nnote: {name}\nstatus: {status}\nowner: {owner}\n"
            for name, (status, owner) in self.NOTES.items()
        )

    def test_each_holdout_checker_passes_its_golden_observation(self):
        root_list = obs(1, "fs.list_directory", {"path": "."},
                        "[FILE] CHANGELOG.md\n[DIR] config\n[DIR] docs\n[DIR] notes\n[FILE] README.md")
        readme = obs(1, "fs.read_text_file", {"path": "README.md"},
                     "Release status: frozen\nOwner: Atlas Team\n")
        notes = obs(1, "fs.read_multiple_files", {"paths": [f"notes/{n}" for n in self.NOTES]}, self._notes_text())
        limits = obs(1, "fs.read_text_file", {"path": "config/limits.json"},
                     '{\n  "max_retries": 4,\n  "timeout_seconds": 30\n}')
        search = obs(1, "fs.search_files", {"path": "docs", "pattern": "**/*.md"},
                     "\n".join([
                         r"E:\x\docs\api\deprecated\old.md",
                         r"E:\x\docs\api\reference.md",
                         r"E:\x\docs\architecture.md",
                         r"E:\x\docs\guide.md",
                         r"E:\x\docs\runbook.md",
                     ]))
        tree_data = [
            {"name": "api", "type": "directory", "children": [
                {"name": "deprecated", "type": "directory", "children": [
                    {"name": "old.md", "type": "file"}]},
                {"name": "reference.md", "type": "file"}]},
            {"name": "architecture.md", "type": "file"},
            {"name": "guide.md", "type": "file"},
            {"name": "runbook.md", "type": "file"},
        ]
        tree = obs(1, "fs.directory_tree", {"path": "docs"}, json.dumps(tree_data))
        info = obs(1, "fs.get_file_info", {"path": "CHANGELOG.md"},
                   "size: 115\nisDirectory: false\nisFile: true\n")
        docs = obs(1, "fs.read_multiple_files",
                   {"paths": ["docs/architecture.md", "docs/runbook.md"]},
                   "docs/architecture.md:\nService port: 8443\nOn-call team: Atlas SRE\n---\n"
                   "docs/runbook.md:\nService port: 8443\nOn-call team: Atlas SRE\n")
        guide = obs(1, "fs.read_text_file", {"path": "docs/guide.md"},
                    "Start with the runbook, then read the architecture notes.\n")
        cases = {
            "h01": [root_list], "h02": [readme], "h03": [notes], "h04": [limits],
            "h05": [search], "h06": [tree], "h07": [info], "h08": [docs],
            "h09": [notes], "h10": [guide],
        }
        for task_id, turns in cases.items():
            verdict = holdout_checkers.check(task_id, turns)
            self.assertTrue(verdict.ok, f"{task_id}: {verdict.detail}")

    def test_holdout_checker_rejects_wrong_or_missing_fact(self):
        wrong = obs(1, "fs.list_directory", {"path": "."}, "[DIR] notes\n[FILE] README.md")
        self.assertFalse(holdout_checkers.h01([wrong]).ok)
        missing_note = obs(1, "fs.read_multiple_files", {"paths": ["notes/alpha.txt"]},
                           "status: ready\nowner: Ada\n")
        self.assertFalse(holdout_checkers.h03([missing_note]).ok)
        missing_doc = obs(1, "fs.read_multiple_files", {"paths": ["docs/architecture.md"]},
                          "Service port: 8443\nOn-call team: Atlas SRE\n")
        self.assertFalse(holdout_checkers.h08([missing_doc]).ok)


class SmokeCheckerTests(unittest.TestCase):
    def test_smoke_checkers_pass_golden_observations(self):
        cases = {
            "s01": [obs(1, "fs.list_directory", {"path": "."}, "[DIR] notes\n[FILE] README.md")],
            "s02": [obs(1, "fs.read_text_file", {"path": "README.md"},
                        "# Project Atlas\n\nStatus: frozen\nEntries: 3\n")],
            "s03": [obs(1, "fs.read_text_file", {"path": "notes/alpha.txt"},
                        "note: alpha\nstatus: ready\nowner: Ada\n")],
            "s04": [obs(1, "fs.read_multiple_files", {"paths": ["notes/alpha.txt", "notes/beta.txt"]},
                        "notes/alpha.txt:\nnote: alpha\nstatus: ready\nowner: Ada\n---\nnotes/beta.txt:\nnote: beta\nstatus: blocked\nowner: Ben\n")],
            "s05": [obs(1, "fs.get_file_info", {"path": "README.md"},
                        "size: 47\nisDirectory: false\nisFile: true\n")],
        }
        for task_id, turns in cases.items():
            verdict = smoke_checkers.check(task_id, turns)
            self.assertTrue(verdict.ok, f"{task_id}: {verdict.detail}")


if __name__ == "__main__":
    unittest.main()
