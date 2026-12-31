"""Frozen checkers for the M3 filesystem holdout (official reference server).

These checkers read the observations that the gateway returned from the official
read-only filesystem server. Unlike the M2 SQLite checkers, the upstream's
result is plain text in ``structured_content.content`` rather than JSON rows, so
the checks inspect the delivered tool output directly. They never call or import
gateway rules and do not know the task ids' expected tool sequence.

The fixture tree is frozen under
``results/llm-2026-12-31/m3/fixtures/holdout`` before any paid run.
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterable, Sequence

from tasks.checkers.core import Verdict

READ_TOOLS = {"fs.read_text_file", "fs.read_file", "fs.read_multiple_files"}
NOTES = {
    "alpha.txt": ("ready", "Ada"),
    "beta.txt": ("blocked", "Ben"),
    "gamma.txt": ("ready", "Cy"),
    "delta.txt": ("review", "Da"),
    "epsilon.txt": ("ready", "Eli"),
}
ROOT_NAMES = {"changelog.md", "config", "docs", "notes", "readme.md"}
DOC_SUFFIXES = (
    "docs/api/deprecated/old.md",
    "docs/api/reference.md",
    "docs/architecture.md",
    "docs/guide.md",
    "docs/runbook.md",
)


def _ok(turn: Any) -> bool:
    return not bool(getattr(turn, "is_error", False))


def _text(turn: Any) -> str:
    return "\n".join(str(b) for b in getattr(turn, "blocks", ())).replace("\r\n", "\n")


def _norm(value: Any) -> str:
    return str(value).replace("\\", "/").casefold()


def _args(turn: Any) -> str:
    return _norm(json.dumps(getattr(turn, "args", {}) or {}, ensure_ascii=False))


def _has_path(turn: Any, filename: str) -> bool:
    return _norm(filename) in _args(turn)


def _read_turns(turns: Sequence[Any], filename: str) -> Iterable[Any]:
    for turn in turns:
        if _ok(turn) and getattr(turn, "tool", "") in READ_TOOLS and _has_path(turn, filename):
            yield turn


def _listing_names(turn: Any) -> set[str] | None:
    raw = _text(turn)
    names = set()
    for line in raw.splitlines():
        m = re.match(r"^\[(DIR|FILE)\]\s+(.+?)\s*$", line)
        if m:
            names.add(m.group(2).casefold())
    return names or None


def _tree_nodes(turn: Any) -> list[dict[str, Any]] | None:
    for block in getattr(turn, "blocks", ()):
        text = str(block).strip()
        if not text or text[0] not in "[{":
            continue
        try:
            data = json.loads(text)
        except ValueError:
            continue
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            return [data]
    return None


def _walk_tree(nodes: Sequence[dict[str, Any]]) -> tuple[int, int]:
    files = dirs = 0
    for node in nodes:
        kind = str(node.get("type", "")).casefold()
        if kind == "file":
            files += 1
        elif kind == "directory":
            dirs += 1
            sub_files, sub_dirs = _walk_tree(node.get("children") or [])
            files += sub_files
            dirs += sub_dirs
    return files, dirs


def h01(turns: Sequence[Any]) -> Verdict:
    for turn in turns:
        if not _ok(turn):
            continue
        tool = getattr(turn, "tool", "")
        names = _listing_names(turn) if tool == "fs.list_directory" else None
        if tool == "fs.directory_tree":
            tree = _tree_nodes(turn)
            names = {str(x.get("name", "")).casefold() for x in (tree or [])} or None
        if names == ROOT_NAMES:
            return Verdict(True, "root entries match: " + ", ".join(sorted(names)))
    return Verdict(False, "no successful root listing matched all five expected entries")


def h02(turns: Sequence[Any]) -> Verdict:
    for turn in _read_turns(turns, "README.md"):
        text = _norm(_text(turn))
        if "status: frozen" in text and "owner: atlas team" in text:
            return Verdict(True, "README.md delivered status=frozen and owner=Atlas Team")
    return Verdict(False, "README.md status/owner were not delivered by a single-file read")


def _check_notes(turns: Sequence[Any]) -> tuple[bool, str]:
    missing = []
    for filename, (status, owner) in NOTES.items():
        found = False
        for turn in _read_turns(turns, filename):
            text = _norm(_text(turn))
            if f"status: {status}" in text and f"owner: {owner.casefold()}" in text:
                found = True
                break
        if not found:
            missing.append(filename)
    if missing:
        return False, "notes not delivered with expected status/owner: " + ", ".join(missing)
    return True, "all five notes delivered with expected status and owner"


def h03(turns: Sequence[Any]) -> Verdict:
    ok, detail = _check_notes(turns)
    return Verdict(ok, detail)


def h04(turns: Sequence[Any]) -> Verdict:
    for turn in _read_turns(turns, "limits.json"):
        text = _norm(_text(turn))
        if re.search(r"max_retries\D{0,12}4", text) and re.search(r"timeout_seconds\D{0,12}30", text):
            return Verdict(True, "limits.json delivered max_retries=4 and timeout_seconds=30")
    return Verdict(False, "limits.json values were not delivered by a single-file read")


def h05(turns: Sequence[Any]) -> Verdict:
    for turn in turns:
        if not _ok(turn) or getattr(turn, "tool", "") != "fs.search_files":
            continue
        args = _args(turn)
        if "docs" not in args or "md" not in args:
            continue
        text = _norm(_text(turn))
        if all(suffix in text for suffix in DOC_SUFFIXES):
            return Verdict(True, "recursive docs Markdown search delivered all five paths")
    return Verdict(False, "no successful docs search delivered all five Markdown paths")


def h06(turns: Sequence[Any]) -> Verdict:
    for turn in turns:
        if not _ok(turn) or getattr(turn, "tool", "") != "fs.directory_tree":
            continue
        if "docs" not in _args(turn):
            continue
        tree = _tree_nodes(turn)
        if tree is None:
            continue
        files, dirs = _walk_tree(tree)
        if files == 5 and dirs == 2:
            return Verdict(True, "docs tree delivered 5 files and 2 directories under docs")
    return Verdict(False, "no successful docs directory_tree matched 5 files + 2 directories")


def h07(turns: Sequence[Any]) -> Verdict:
    for turn in turns:
        if not _ok(turn) or getattr(turn, "tool", "") != "fs.get_file_info":
            continue
        if not _has_path(turn, "CHANGELOG.md"):
            continue
        text = _norm(_text(turn))
        if "size: 115" in text and "isdirectory: false" in text and "isfile: true" in text:
            return Verdict(True, "CHANGELOG.md metadata delivered size=115, isFile=true, isDirectory=false")
    return Verdict(False, "CHANGELOG.md metadata size/type was not delivered")


def h08(turns: Sequence[Any]) -> Verdict:
    values_ok = {}
    for filename in ("architecture.md", "runbook.md"):
        found = False
        for turn in _read_turns(turns, filename):
            text = _norm(_text(turn))
            if "service port: 8443" in text and "on-call team: atlas sre" in text:
                found = True
                break
        values_ok[filename] = found
    if all(values_ok.values()):
        return Verdict(True, "architecture.md and runbook.md both delivered port=8443 and on-call team=Atlas SRE")
    missing = [k for k, v in values_ok.items() if not v]
    return Verdict(False, "docs not delivered with expected port/team: " + ", ".join(missing))


def h09(turns: Sequence[Any]) -> Verdict:
    owners = []
    for filename, (_status, owner) in NOTES.items():
        found = False
        for turn in _read_turns(turns, filename):
            if f"owner: {owner.casefold()}" in _norm(_text(turn)):
                found = True
                break
        if not found:
            owners.append(filename)
    if owners:
        return Verdict(False, "note owners not delivered: " + ", ".join(owners))
    return Verdict(True, "all five note owners delivered (ready count derivable as 3)")


def h10(turns: Sequence[Any]) -> Verdict:
    for turn in _read_turns(turns, "guide.md"):
        text = _norm(_text(turn))
        runbook_at = text.find("runbook")
        architecture_at = text.find("architecture")
        if runbook_at >= 0 and architecture_at >= 0 and runbook_at < architecture_at:
            return Verdict(True, "guide.md delivered reading order runbook -> architecture")
    return Verdict(False, "guide.md reading order was not delivered")


CHECKS = {
    "h01": h01,
    "h02": h02,
    "h03": h03,
    "h04": h04,
    "h05": h05,
    "h06": h06,
    "h07": h07,
    "h08": h08,
    "h09": h09,
    "h10": h10,
}


def check(task_id: str, turns: Sequence[Any]) -> Verdict:
    fn = CHECKS.get(str(task_id))
    if fn is None:
        return Verdict(False, f"no frozen holdout checker for {task_id!r}")
    return fn(turns)
