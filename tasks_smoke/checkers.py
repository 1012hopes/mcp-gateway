"""Frozen checkers for the M3 official filesystem server smoke (5 tasks)."""
from __future__ import annotations

import json
import re
from typing import Any, Sequence

from tasks.checkers.core import Verdict

READ_TOOLS = {"fs.read_text_file", "fs.read_file", "fs.read_multiple_files"}


def _ok(turn: Any) -> bool:
    return not bool(getattr(turn, "is_error", False))


def _text(turn: Any) -> str:
    return "\n".join(str(b) for b in getattr(turn, "blocks", ())).replace("\r\n", "\n")


def _norm(value: Any) -> str:
    return str(value).replace("\\", "/").casefold()


def _args(turn: Any) -> str:
    return _norm(json.dumps(getattr(turn, "args", {}) or {}, ensure_ascii=False))


def _read_covers(turns: Sequence[Any], filename: str):
    for turn in turns:
        if _ok(turn) and getattr(turn, "tool", "") in READ_TOOLS and _norm(filename) in _args(turn):
            yield turn


def s01(turns: Sequence[Any]) -> Verdict:
    expected = {"notes", "readme.md"}
    for turn in turns:
        if not _ok(turn) or getattr(turn, "tool", "") != "fs.list_directory":
            continue
        names = set()
        for line in _text(turn).splitlines():
            m = re.match(r"^\[(DIR|FILE)\]\s+(.+?)\s*$", line)
            if m:
                names.add(m.group(2).casefold())
        if names == expected:
            return Verdict(True, "root entries match notes + README.md")
    return Verdict(False, "no successful root listing matched smoke fixture entries")


def s02(turns: Sequence[Any]) -> Verdict:
    for turn in _read_covers(turns, "README.md"):
        text = _norm(_text(turn))
        if "project atlas" in text and "status: frozen" in text and "entries: 3" in text:
            return Verdict(True, "README.md delivered title/status/entries")
    return Verdict(False, "README.md title/status/entries not delivered")


def s03(turns: Sequence[Any]) -> Verdict:
    for turn in _read_covers(turns, "alpha.txt"):
        text = _norm(_text(turn))
        if "status: ready" in text and "owner: ada" in text:
            return Verdict(True, "alpha.txt delivered status=ready owner=Ada")
    return Verdict(False, "alpha.txt status/owner not delivered")


def s04(turns: Sequence[Any]) -> Verdict:
    for turn in turns:
        if not _ok(turn) or getattr(turn, "tool", "") != "fs.read_multiple_files":
            continue
        args = _args(turn)
        if "alpha.txt" not in args or "beta.txt" not in args:
            continue
        text = _norm(_text(turn))
        if "status: ready" in text and "owner: ada" in text and "status: blocked" in text and "owner: ben" in text:
            return Verdict(True, "multi-file read delivered alpha ready/Ada and beta blocked/Ben")
    return Verdict(False, "multi-file alpha/beta status/owner not delivered")


def s05(turns: Sequence[Any]) -> Verdict:
    for turn in turns:
        if not _ok(turn) or getattr(turn, "tool", "") != "fs.get_file_info":
            continue
        if "readme.md" not in _args(turn):
            continue
        text = _norm(_text(turn))
        if "size: 47" in text and "isfile: true" in text and "isdirectory: false" in text:
            return Verdict(True, "README.md metadata size=47, isFile=true")
    return Verdict(False, "README.md metadata size/type not delivered")


CHECKS = {"s01": s01, "s02": s02, "s03": s03, "s04": s04, "s05": s05}


def check(task_id: str, turns: Sequence[Any]) -> Verdict:
    fn = CHECKS.get(str(task_id))
    if fn is None:
        return Verdict(False, f"no frozen smoke checker for {task_id!r}")
    return fn(turns)
