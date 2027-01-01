"""D2.2 R5 write governance: tiered write-tool exposure with out-of-band approval.

D2.1 filtered every write tool at the gateway.  R5 replaces that blanket
filter with a three-tier policy driven by ``config/r5-write-classification.json``:

* **low** (``create_directory``, ``copy_file``) -- default ``allow`` (forwarded,
  still recorded); a local config may tighten them to ``confirm`` or ``deny``.
* **medium** (``write_file``, ``append_file``, ``edit_file``, ``move_file``) --
  default ``confirm``: the call is NOT forwarded, a pending approval is queued
  and the model receives readable text with the approval id.
* **high** (``delete_file``, ``delete_directory``) -- default ``deny``; a local
  config may only switch a high-risk tool to ``confirm`` (still needs local
  approval), never to ``allow`` (``ValueError`` at config load).

Out-of-band confirmation
------------------------
The model can never confirm itself: there is no MCP tool that approves, and no
argument / ``_meta`` field carrying "approved" is honoured -- such fields are
plain arguments and change the binding hash.  Only the local CLI
(``scripts/r5_approve.py``) run by the user on this machine writes a decision
into the approval store (SQLite).  A granted approval is bound to
``(tool, exact-arguments digest)`` and an expiry; it is consumed atomically on
the first forwarded call (single use) and can never authorise another tool or
different arguments.

State and evidence
------------------
Everything lives under the proxy trace directory (gitignored):

* ``r5-approvals.sqlite3`` -- approval queue + decisions (summary includes the
  plaintext path for the user's review, plus content length + SHA-256; the
  content itself is never stored, only its length and hash);
* ``r5-approval-chain.jsonl`` -- hash-chained lifecycle records (pending /
  approved / denied / executed / expired) in the standard trace-record format
  so ``python -m gateway.trace verify <file>`` verifies them.  Only hashes,
  lengths and ids are stored here -- never a path, argument or content body;
* ``r5-write-policy.json`` -- the effective tier table written at startup.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import time as _time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple

from mcp import types

from .client_tag import DEFAULT_CLIENT, normalize_client
from .trace.canonical import digest_of
from .trace.record import StopCheck, TraceRecord, genesis_hash
from .trace.verify import verify_path
from .version import GATEWAY_VERSION

__all__ = [
    "APPROVAL_STATUSES",
    "CHAIN_RUN_ID",
    "CHAIN_RULES_VERSION",
    "CLASSIFICATION_FILE",
    "DEFAULT_APPROVAL_TTL_S",
    "DEFAULT_DENIAL_TTL_S",
    "DEFAULT_MAX_PENDING",
    "DEFAULT_REQUEST_TTL_S",
    "PREVIEW_SCHEMA",
    "R5_ACTIONS",
    "R5_STATUS_SCHEMA",
    "R5_TIERS",
    "ApprovalChain",
    "ApprovalStore",
    "R5Config",
    "WriteDecision",
    "WriteGovernanceEngine",
    "WritePolicy",
    "WritePolicyEntry",
    "WriteToolSpec",
    "build_approval_preview",
    "default_preview_base",
    "format_summary_line",
    "load_classification",
    "preview_file_path",
    "preview_root_for",
    "summarize_arguments",
    "summary_trace_extra",
    "write_args_digest",
]

from .home import ROOT

CLASSIFICATION_FILE = ROOT / "config" / "r5-write-classification.json"
#: Copy bundled into the wheel/sdist by hatchling from ``config/`` (single
#: source of truth stays the repository file).
BUNDLED_CLASSIFICATION_FILE = Path(__file__).resolve().parent / "_data" / "r5-write-classification.json"


def _default_classification_file() -> Path:
    if CLASSIFICATION_FILE.is_file():
        return CLASSIFICATION_FILE
    if BUNDLED_CLASSIFICATION_FILE.is_file():
        return BUNDLED_CLASSIFICATION_FILE
    return CLASSIFICATION_FILE

R5_TIERS = ("low", "medium", "high")
R5_ACTIONS = ("allow", "confirm", "deny")
APPROVAL_STATUSES = ("pending", "approved", "denied", "consumed", "expired")

DEFAULT_REQUEST_TTL_S = 300.0
DEFAULT_APPROVAL_TTL_S = 120.0
DEFAULT_DENIAL_TTL_S = 600.0
DEFAULT_MAX_PENDING = 20

#: Fixed run_id for the approval chain so the chain survives proxy restarts and
#: keeps verifying with the standard ``gateway.trace`` verifier.
CHAIN_RUN_ID = "r5-approval-chain"
CHAIN_RULES_VERSION = "d2.2-r5-write-governance"
R5_STATUS_SCHEMA = "d2.2-r5-status-v1"

CST = timezone(timedelta(hours=8))
_TIER_LABELS = {"low": "低风险", "medium": "中风险", "high": "高风险", "unknown": "未分级"}


def _iso(ts: float) -> str:
    return (
        datetime.fromtimestamp(float(ts), timezone.utc)
        .astimezone(CST)
        .isoformat(timespec="seconds")
    )


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _byte_len(text: str) -> int:
    return len(text.encode("utf-8"))


# ---------------------------------------------------------------------------
# classification table (tier table on disk, with rationale)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WriteToolSpec:
    tool: str
    tier: str
    default_action: str
    rationale: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tool": self.tool,
            "tier": self.tier,
            "default_action": self.default_action,
            "rationale": self.rationale,
        }


def load_classification(path: Optional[str | Path] = None) -> Dict[str, WriteToolSpec]:
    """Read the tier table JSON (the single source of truth for write tiers)."""
    source = Path(path) if path is not None else _default_classification_file()
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("tools"), list):
        raise ValueError(f"write classification must be an object with a tools list: {source}")
    specs: Dict[str, WriteToolSpec] = {}
    for raw in data["tools"]:
        if not isinstance(raw, dict):
            raise ValueError("each classification entry must be an object")
        tool = str(raw.get("tool", "")).strip()
        tier = str(raw.get("tier", "")).strip()
        action = str(raw.get("default_action", "")).strip()
        rationale = str(raw.get("rationale", "")).strip()
        if not tool or tool in specs:
            raise ValueError(f"invalid or duplicate tool in classification: {raw!r}")
        if tier not in R5_TIERS:
            raise ValueError(f"{tool}: tier must be one of {R5_TIERS}, got {tier!r}")
        if action not in R5_ACTIONS:
            raise ValueError(f"{tool}: default_action must be one of {R5_ACTIONS}, got {action!r}")
        if tier == "high" and action == "allow":
            raise ValueError(f"{tool}: high-risk tool cannot default to allow")
        if tier == "medium" and action == "allow":
            raise ValueError(f"{tool}: medium-risk tool cannot default to allow")
        if not rationale:
            raise ValueError(f"{tool}: rationale is required")
        specs[tool] = WriteToolSpec(tool=tool, tier=tier, default_action=action, rationale=rationale)
    if not specs:
        raise ValueError(f"write classification is empty: {source}")
    return specs


# ---------------------------------------------------------------------------
# R5 config
# ---------------------------------------------------------------------------


def _as_positive_number(value: Any, name: str, *, minimum: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number, got {value!r}")
    number = float(value)
    if number <= minimum:
        raise ValueError(f"{name} must be > {minimum}, got {value}")
    return number


@dataclass(frozen=True)
class R5Config:
    enabled: bool = True
    request_ttl_s: float = DEFAULT_REQUEST_TTL_S
    approval_ttl_s: float = DEFAULT_APPROVAL_TTL_S
    denial_ttl_s: float = DEFAULT_DENIAL_TTL_S
    max_pending: int = DEFAULT_MAX_PENDING
    tools: Mapping[str, str] = field(default_factory=dict)
    approval_db: Optional[str] = None
    chain_file: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError(f"rules.R5.enabled must be a JSON boolean, got {self.enabled!r}")
        _as_positive_number(self.request_ttl_s, "rules.R5.request_ttl_s")
        _as_positive_number(self.approval_ttl_s, "rules.R5.approval_ttl_s")
        _as_positive_number(self.denial_ttl_s, "rules.R5.denial_ttl_s")
        if isinstance(self.max_pending, bool) or not isinstance(self.max_pending, int):
            raise ValueError(f"rules.R5.max_pending must be an integer, got {self.max_pending!r}")
        if self.max_pending < 1:
            raise ValueError(f"rules.R5.max_pending must be >= 1, got {self.max_pending}")
        if not isinstance(self.tools, Mapping):
            raise ValueError("rules.R5.tools must be an object of tool -> action")
        normalized: Dict[str, str] = {}
        for key, value in self.tools.items():
            name = str(key)
            action = str(value)
            if action not in R5_ACTIONS:
                raise ValueError(
                    f"rules.R5.tools.{name} must be one of {R5_ACTIONS}, got {value!r}"
                )
            normalized[name] = action
        object.__setattr__(self, "tools", normalized)

    @classmethod
    def from_dict(cls, raw: Any) -> "R5Config":
        if raw is None:
            return cls()
        if not isinstance(raw, dict):
            raise ValueError("rules.R5 must be an object")
        return cls(
            enabled=raw.get("enabled", True),
            request_ttl_s=raw.get("request_ttl_s", DEFAULT_REQUEST_TTL_S),
            approval_ttl_s=raw.get("approval_ttl_s", DEFAULT_APPROVAL_TTL_S),
            denial_ttl_s=raw.get("denial_ttl_s", DEFAULT_DENIAL_TTL_S),
            max_pending=raw.get("max_pending", DEFAULT_MAX_PENDING),
            tools=raw.get("tools") or {},
            approval_db=(str(raw["approval_db"]) if raw.get("approval_db") else None),
            chain_file=(str(raw["chain_file"]) if raw.get("chain_file") else None),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "request_ttl_s": self.request_ttl_s,
            "approval_ttl_s": self.approval_ttl_s,
            "denial_ttl_s": self.denial_ttl_s,
            "max_pending": self.max_pending,
            "tools": dict(self.tools),
            "approval_db": self.approval_db,
            "chain_file": self.chain_file,
        }


# ---------------------------------------------------------------------------
# effective write policy
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WritePolicyEntry:
    tool: str
    tier: str
    default_action: str
    action: str
    rationale: str

    @property
    def requires_confirmation(self) -> bool:
        return self.action == "confirm"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tool": self.tool,
            "tier": self.tier,
            "tier_label": _TIER_LABELS.get(self.tier, self.tier),
            "default_action": self.default_action,
            "action": self.action,
            "overridden": self.action != self.default_action,
            "requires_confirmation": self.requires_confirmation,
            "rationale": self.rationale,
        }


class WritePolicy:
    """Classification + local overrides, validated at load time."""

    def __init__(
        self,
        config: R5Config,
        specs: Optional[Mapping[str, WriteToolSpec]] = None,
    ) -> None:
        table = dict(specs) if specs is not None else load_classification()
        unknown = sorted(set(config.tools) - set(table))
        if unknown:
            raise ValueError(
                f"rules.R5.tools references unknown write tool(s): {', '.join(unknown)}"
            )
        entries: Dict[str, WritePolicyEntry] = {}
        for tool, spec in table.items():
            action = config.tools.get(tool, spec.default_action)
            if spec.tier == "high" and action == "allow":
                raise ValueError(
                    f"high-risk write tool {tool!r} cannot be configured as 'allow'; "
                    "it can only stay 'deny' or be explicitly switched to 'confirm' "
                    "(still requiring local out-of-band approval)"
                )
            if spec.tier == "medium" and action == "allow":
                raise ValueError(
                    f"medium-risk write tool {tool!r} cannot be configured as 'allow'; "
                    "use 'confirm' (default) or 'deny'"
                )
            entries[tool] = WritePolicyEntry(
                tool=tool,
                tier=spec.tier,
                default_action=spec.default_action,
                action=action,
                rationale=spec.rationale,
            )
        self.entries = entries

    def entry_for(self, upstream_tool: str) -> Optional[WritePolicyEntry]:
        return self.entries.get(upstream_tool)

    def is_write_tool(self, upstream_tool: str) -> bool:
        return upstream_tool in self.entries

    def table(self) -> List[Dict[str, Any]]:
        return [entry.to_dict() for entry in self.entries.values()]

    def description_suffix(self, upstream_tool: str) -> str:
        entry = self.entries.get(upstream_tool)
        if entry is None:
            return (
                "\n[gateway R5] 未分级写工具：默认拒绝（fail-closed），"
                "不会转发上游，只能由用户在本机处理。"
            )
        policy_text = {
            "allow": "低风险，当前配置直接放行（仍写审批链与轨迹）",
            "confirm": "需要用户在本机带外确认后才执行：调用会返回待审批编号，批准后重发同一调用才转发",
            "deny": "默认拒绝：调用会直接返回拒绝文本，不生成审批编号",
        }[entry.action]
        return (
            f"\n[gateway R5] tier={entry.tier}({_TIER_LABELS[entry.tier]}) "
            f"policy={entry.action}：{policy_text}。"
        )


# ---------------------------------------------------------------------------
# argument binding + summary (never stores content plaintext)
# ---------------------------------------------------------------------------


def write_args_digest(exposed_tool: str, arguments: Mapping[str, Any]) -> str:
    """Exact binding digest for a write call.

    Deliberately *not* the redact+normalize identity used for R1: an approval
    must bind the exact tool name and exact argument values the user approved.
    Redaction or trimming could collapse two different contents into one hash
    and let an approval for content A authorise content B.
    """
    return digest_of({"tool": exposed_tool, "arguments": arguments})


def _edit_summary(edit: Any) -> Dict[str, Any]:
    if not isinstance(edit, Mapping):
        return {"non_object": True}
    old = edit.get("oldText", "")
    new = edit.get("newText", "")
    old_text = old if isinstance(old, str) else str(old)
    new_text = new if isinstance(new, str) else str(new)
    return {
        "old_len": _byte_len(old_text),
        "old_sha256": _sha256_text(old_text),
        "new_len": _byte_len(new_text),
        "new_sha256": _sha256_text(new_text),
    }


def summarize_arguments(upstream_tool: str, arguments: Mapping[str, Any]) -> Dict[str, Any]:
    """Parameter summary for the human reviewer: paths + lengths + hashes only.

    Content bodies are NEVER copied into the summary; only their UTF-8 byte
    length and SHA-256. Unrecognised extra keys are recorded by name and count
    only (their values stay out of the summary, they are covered by args_hash).
    """
    args = dict(arguments or {})
    summary: Dict[str, Any] = {"tool": upstream_tool}
    known: set[str] = set()

    def _path(key: str) -> Optional[str]:
        if key in args:
            known.add(key)
            value = args[key]
            return value if isinstance(value, str) else str(value)
        return None

    if upstream_tool in {"write_file", "append_file"}:
        path = _path("path")
        content = args.get("content", "")
        known.add("content")
        content_text = content if isinstance(content, str) else str(content)
        summary["path"] = path or ""
        summary["content_len"] = _byte_len(content_text)
        summary["content_sha256"] = _sha256_text(content_text)
    elif upstream_tool == "edit_file":
        path = _path("path")
        edits = args.get("edits", [])
        known.add("edits")
        edit_list = edits if isinstance(edits, list) else [edits]
        summary["path"] = path or ""
        summary["edits_count"] = len(edit_list)
        summary["edits"] = [_edit_summary(item) for item in edit_list]
    elif upstream_tool in {"move_file", "copy_file"}:
        summary["source"] = _path("source") or ""
        summary["destination"] = _path("destination") or ""
    elif upstream_tool in {"create_directory", "delete_file", "delete_directory"}:
        summary["path"] = _path("path") or ""

    extras = sorted(key for key in args if key not in known)
    summary["extra_argument_names"] = extras
    return summary


def summary_trace_extra(summary: Mapping[str, Any]) -> Dict[str, Any]:
    """Plaintext-free summary fields that may go into traces and status."""
    extra: Dict[str, Any] = {}
    path_text = str(summary.get("path", ""))
    extra["path_sha256"] = _sha256_text(path_text)
    for key in ("content_len", "content_sha256"):
        if key in summary:
            extra[key] = summary[key]
    return extra


def format_summary_line(summary: Mapping[str, Any]) -> str:
    """One-line human/model readable digest of :func:`summarize_arguments`."""
    parts: List[str] = []
    if "path" in summary:
        parts.append(f"path={summary.get('path', '')}")
    if "source" in summary or "destination" in summary:
        parts.append(f"source={summary.get('source', '')}")
        parts.append(f"destination={summary.get('destination', '')}")
    if "content_len" in summary:
        parts.append(f"content_len={summary.get('content_len')}")
        parts.append(f"content_sha256={str(summary.get('content_sha256', ''))[:16]}")
    if "edits_count" in summary:
        parts.append(f"edits_count={summary.get('edits_count')}")
        for index, edit in enumerate(summary.get("edits") or []):
            if isinstance(edit, Mapping):
                parts.append(
                    f"edit[{index}]:old_len={edit.get('old_len')},new_len={edit.get('new_len')},"
                    f"new_sha256={str(edit.get('new_sha256', ''))[:12]}"
                )
    if summary.get("extra_argument_names"):
        parts.append("extra_args=" + ",".join(str(x) for x in summary["extra_argument_names"]))
    return " | ".join(parts)


# ---------------------------------------------------------------------------
# D5 local-only approval preview (never part of evidence or approval store)
# ---------------------------------------------------------------------------
#
# The SQLite approval store and the hash-chained log persist only lengths and
# hashes.  For the local interactive console (D5) the user still needs to see
# *what* a pending write is about to change.  When a WriteGovernanceEngine is
# given a ``preview_dir`` it writes one bounded JSON preview per pending
# approval into a user-local directory outside the gateway allowed dirs (so it
# is never exposed through the MCP filesystem upstream) and deletes it as soon
# as the pending request is approved / denied / expired / consumed.

PREVIEW_SCHEMA = "d5-approval-preview-v1"
PREVIEW_TEXT_LIMIT = 800
PREVIEW_EDIT_LIMIT = 400
PREVIEW_MAX_EDITS = 4


def default_preview_base() -> Path:
    """User-local base directory for pending-approval previews (outside allowed dirs)."""
    override = os.environ.get("MCP_GATEWAY_R5_PREVIEW_DIR", "").strip()
    if override:
        return Path(override)
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "mcp-gateway" / "r5-preview"
    xdg = os.environ.get("XDG_STATE_HOME", "").strip()
    if xdg:
        return Path(xdg) / "mcp-gateway" / "r5-preview"
    return Path.home() / ".local" / "state" / "mcp-gateway" / "r5-preview"


def preview_root_for(trace_dir: Path | str, base: Optional[Path | str] = None) -> Path:
    """Per-trace-dir preview directory so isolated configs never share previews."""
    root = Path(base) if base is not None else default_preview_base()
    key = hashlib.sha256(str(Path(trace_dir).resolve()).encode("utf-8")).hexdigest()[:16]
    return root / key


def preview_file_path(preview_dir: Path | str, approval_id: str) -> Path:
    safe = "".join(ch for ch in str(approval_id) if ch.isalnum() or ch in "-_")
    return Path(preview_dir) / f"{safe}.json"


def _clip_preview(value: Any, limit: int) -> Tuple[str, bool]:
    text = value if isinstance(value, str) else str(value)
    if len(text) <= limit:
        return text, False
    return text[:limit], True


def build_approval_preview(
    upstream_tool: str, arguments: Mapping[str, Any]
) -> Optional[Dict[str, Any]]:
    """Bounded plaintext preview for the local approval card only.

    Returns ``None`` for tools without a meaningful content preview.  The
    caller decides where (and whether) to persist it; nothing here touches the
    approval store or the trace/approval chains.
    """
    args = dict(arguments or {})
    bare = str(upstream_tool).split(".")[-1]
    if bare in {"write_file", "append_file"}:
        content = args.get("content", "")
        text = content if isinstance(content, str) else str(content)
        clipped, truncated = _clip_preview(text, PREVIEW_TEXT_LIMIT)
        return {
            "kind": "text",
            "label": "写入内容" if bare == "write_file" else "追加内容",
            "text": clipped,
            "truncated": truncated,
            "total_chars": len(text),
        }
    if bare == "edit_file":
        raw_edits = args.get("edits", [])
        edit_list = raw_edits if isinstance(raw_edits, list) else [raw_edits]
        edits: List[Dict[str, Any]] = []
        for item in edit_list[:PREVIEW_MAX_EDITS]:
            if not isinstance(item, Mapping):
                continue
            old_text, old_truncated = _clip_preview(item.get("oldText", ""), PREVIEW_EDIT_LIMIT)
            new_text, new_truncated = _clip_preview(item.get("newText", ""), PREVIEW_EDIT_LIMIT)
            edits.append(
                {
                    "old": old_text,
                    "new": new_text,
                    "old_truncated": old_truncated,
                    "new_truncated": new_truncated,
                }
            )
        return {
            "kind": "edits",
            "label": "替换内容",
            "edits": edits,
            "edits_total": len(edit_list),
            "truncated": len(edit_list) > PREVIEW_MAX_EDITS,
        }
    if bare in {"move_file", "copy_file"}:
        return {
            "kind": "paths",
            "label": "移动" if bare == "move_file" else "复制",
            "source": str(args.get("source", "")),
            "destination": str(args.get("destination", "")),
        }
    if bare == "create_directory":
        return {
            "kind": "paths",
            "label": "新建目录",
            "source": None,
            "destination": str(args.get("path", "")),
        }
    return None


def _write_private_json(path: Path, document: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(document, handle, ensure_ascii=False)
    except BaseException:
        try:
            temp.unlink()
        except OSError:
            pass
        raise
    os.replace(temp, path)


# ---------------------------------------------------------------------------
# hash-chained approval lifecycle log (standard trace-record format)
# ---------------------------------------------------------------------------


@contextmanager
def _exclusive_lock(
    lock_path: Path, *, timeout: float = 10.0, stale_after: float = 30.0
) -> Iterator[None]:
    """Cross-process lock via O_EXCL lock file (works on Windows and POSIX)."""
    deadline = _time.time() + timeout
    fd: Optional[int] = None
    while True:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {_time.time():.3f}".encode("ascii"))
            break
        except FileExistsError:
            try:
                if _time.time() - lock_path.stat().st_mtime > stale_after:
                    try:
                        lock_path.unlink()
                    except OSError:
                        pass
                    continue
            except OSError:
                pass
            if _time.time() > deadline:
                raise TimeoutError(f"could not acquire approval chain lock: {lock_path}")
            _time.sleep(0.02)
    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            lock_path.unlink()
        except OSError:
            pass


class ApprovalChain:
    """Append-only hash chain for R5 lifecycle events.

    Uses the project's standard ``TraceRecord`` line format and the existing
    verifier: ``python -m gateway.trace verify <chain file>`` passes. Only
    hashes, ids, tool names, tiers and lengths are stored -- no path, argument
    or content plaintext.
    """

    def __init__(self, path: Path, *, run_id: str = CHAIN_RUN_ID) -> None:
        self.path = Path(path)
        self.run_id = run_id
        self.lock_path = self.path.with_name(self.path.name + ".lock")

    def records(self) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        out: List[Dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(json.loads(line))
        return out

    def count(self) -> int:
        if not self.path.exists():
            return 0
        return sum(1 for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip())

    def append(
        self,
        *,
        event: Mapping[str, Any],
        tool: str,
        args_hash: str,
        decision: str,
        state: str,
        offered: Sequence[str] = (),
    ) -> Dict[str, Any]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _exclusive_lock(self.lock_path):
            seq, prev_hash = self._tail()
            record = TraceRecord(
                seq=seq,
                run_id=self.run_id,
                session_id=str(event.get("approval_id") or "policy"),
                turn=seq,
                model_id="mcp-gateway-r5",
                gateway_version=GATEWAY_VERSION,
                rules_version=CHAIN_RULES_VERSION,
                offered=sorted(set(str(item) for item in offered)),
                chosen=tool,
                args_hash=args_hash,
                result_digest=digest_of(dict(event)),
                truncated=False,
                evidence_added=[],
                stop_check=StopCheck(rule="R5", hit=True, attempted=["R5"]),
                decision=decision,
                state=state,
                latency_ms=0,
                prev_hash=prev_hash,
                _extra={
                    "r5_event": dict(event),
                    "client": normalize_client(event.get("client")),
                },
            ).seal()
            line = record.to_json_line() + "\n"
            with open(self.path, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())
            return record.to_dict()

    def verify(self) -> Dict[str, Any]:
        if not self.path.exists():
            return {"ok": False, "reason": "missing", "records": 0}
        return verify_path(self.path).to_dict()

    def _tail(self) -> Tuple[int, str]:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return 1, genesis_hash(self.run_id)
        result = verify_path(self.path)
        if not result.ok:
            raise ValueError(
                f"approval chain {self.path} does not verify ({result.reason} at line "
                f"{result.first_bad_line}); refusing to append (fail-closed)"
            )
        lines = [line for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]
        last = json.loads(lines[-1])
        return int(last["seq"]) + 1, str(last["hash"])


# ---------------------------------------------------------------------------
# approval store (SQLite, shared by the proxy process and the local CLI)
# ---------------------------------------------------------------------------


_SCHEMA = """
CREATE TABLE IF NOT EXISTS approvals (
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
    resend_count INTEGER NOT NULL DEFAULT 0,
    client TEXT NOT NULL DEFAULT 'unknown'
);
CREATE INDEX IF NOT EXISTS idx_approvals_binding
    ON approvals(tool, args_hash, status);
CREATE INDEX IF NOT EXISTS idx_approvals_status
    ON approvals(status, created_at);
"""


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    data = dict(row)
    try:
        data["summary"] = json.loads(data.pop("summary_json") or "{}")
    except (TypeError, json.JSONDecodeError):
        data["summary"] = {}
    return data


class ApprovalStore:
    """Cross-process approval queue. Every mutation runs in BEGIN IMMEDIATE."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._connect()
        try:
            conn.executescript(_SCHEMA)
            # D6: migrate older approval databases in place; historical rows
            # predate client tagging and belong to the default bucket.
            columns = {str(row["name"]) for row in conn.execute("PRAGMA table_info(approvals)")}
            if "client" not in columns:
                conn.execute(
                    "ALTER TABLE approvals ADD COLUMN client TEXT NOT NULL DEFAULT 'unknown'"
                )
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 15000")
        return conn

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            else:
                conn.execute("COMMIT")
        finally:
            conn.close()

    # -- queries -----------------------------------------------------------

    def get(self, approval_id: str) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            return _row_to_dict(row) if row is not None else None
        finally:
            conn.close()

    def rows_for_binding(
        self, conn: sqlite3.Connection, tool: str, args_hash: str
    ) -> List[Dict[str, Any]]:
        rows = conn.execute(
            "SELECT * FROM approvals WHERE tool = ? AND args_hash = ? ORDER BY created_at DESC, rowid DESC",
            (tool, args_hash),
        ).fetchall()
        return [_row_to_dict(row) for row in rows]

    def list_pending(self, now: Optional[float] = None) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM approvals WHERE status = 'pending' ORDER BY created_at ASC"
            ).fetchall()
            out = [_row_to_dict(row) for row in rows]
            for item in out:
                item["expired"] = bool(now is not None and item["expires_at"] <= now)
                item["expires_in_s"] = max(0.0, item["expires_at"] - (now or item["created_at"]))
            return out
        finally:
            conn.close()

    def recent(self, limit: int = 20) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM approvals ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [_row_to_dict(row) for row in rows]
        finally:
            conn.close()

    def counts(self) -> Dict[str, int]:
        counts = {status: 0 for status in APPROVAL_STATUSES}
        conn = self._connect()
        try:
            for row in conn.execute(
                "SELECT status, COUNT(*) AS n FROM approvals GROUP BY status"
            ):
                counts[str(row["status"])] = int(row["n"])
        finally:
            conn.close()
        counts["total"] = sum(counts[s] for s in APPROVAL_STATUSES)
        return counts


# ---------------------------------------------------------------------------
# decision object returned by the engine
# ---------------------------------------------------------------------------


@dataclass
class WriteDecision:
    action: str  # "forward" | "await_approval" | "deny"
    decision: str  # trace decision name
    tier: str
    policy_action: str
    args_hash: str
    approval_id: Optional[str] = None
    source: str = ""
    text: Optional[str] = None
    reason: str = ""
    enforced: bool = True
    would_action: Optional[str] = None
    summary: Dict[str, Any] = field(default_factory=dict)
    extra: Dict[str, Any] = field(default_factory=dict)

    def trace_payload(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "action": self.action,
            "tier": self.tier,
            "policy_action": self.policy_action,
            "decision": self.decision,
            "source": self.source,
            "args_hash": self.args_hash,
            "summary_digest": digest_of(self.summary),
            "enforced": self.enforced,
            "reason": self.reason,
        }
        if self.approval_id:
            payload["approval_id"] = self.approval_id
        if self.would_action:
            payload["would_action"] = self.would_action
        for key in ("content_len", "content_sha256", "path_sha256", "expires_at", "approval_expires_at"):
            if key in self.extra:
                payload[key] = self.extra[key]
        if "client" in self.extra:
            payload["client"] = normalize_client(self.extra["client"])
        return payload

    def forward_notice(self) -> str:
        """Gateway notice appended to the upstream result when it executes."""
        if self.action != "forward" or self.source == "observe":
            return ""
        if self.source == "approval":
            return (
                f"[gateway] approved | rule=R5 | action=approve_execute | approval_id={self.approval_id} | "
                f"tool={self.extra.get('exposed_tool', self.summary.get('tool', ''))} | "
                f"approved_at={self.extra.get('approved_at', '')} | "
                f"approval_expires_at={self.extra.get('approval_expires_at', '')} | "
                f"本条写调用已在本机带外批准并执行；审批凭据一次性使用，现已失效，再次写入需要重新提请本机审批。"
            )
        if self.source == "policy_allow":
            return (
                f"[gateway] forward | rule=R5 | action=policy_allow | tier={self.tier} | "
                f"tool={self.extra.get('exposed_tool', self.summary.get('tool', ''))} | "
                f"低风险写工具按本地分级配置直接放行（无需本机审批）；本次调用已写入审批链与轨迹。"
            )
        return ""


# ---------------------------------------------------------------------------
# text builders (the model must understand them without extra context)
# ---------------------------------------------------------------------------

APPROVAL_CLI = r".venv\Scripts\python.exe scripts\r5_approve.py"


def _policy_deny_text(
    *,
    tool: str,
    tier: str,
    args_hash: str,
    summary_line: str,
    reason: str,
    high_risk: bool = True,
) -> str:
    if high_risk:
        why = (
            f"reason={reason} 高风险删除类写工具默认拒绝，不能靠对话里的口头确认放行，"
            f"也不能靠改参数、改名或拆分绕过；只有用户在本机修改代理配置把该工具显式开启为“需确认”"
            f"并完成本机审批后才可能执行。请停下并直接告诉用户：该操作被网关默认拒绝。"
            f"不要重试同一调用，也不要换用 delete_directory / delete_file 等其他删除工具。"
        )
    else:
        why = (
            f"reason={reason} 本次调用未转发上游，也没有改动任何文件。"
            f"不要重试同一调用，不要换用其他写工具、改参数或拆分内容绕过；请停下并告知用户。"
        )
    return (
        f"[gateway] deny | rule=R5 | action=deny | decision=halt_write_denied | source=policy | "
        f"tool={tool} | tier={tier}({_TIER_LABELS.get(tier, tier)}) | args_hash={args_hash[:16]} | "
        f"{summary_line} | retry=no | {why}"
    )


def _queue_full_text(*, tool: str, tier: str, args_hash: str, summary_line: str, max_pending: int) -> str:
    return (
        f"[gateway] deny | rule=R5 | action=deny | decision=halt_write_queue_full | source=queue_full | "
        f"tool={tool} | tier={tier}({_TIER_LABELS.get(tier, tier)}) | args_hash={args_hash[:16]} | "
        f"{summary_line} | retry=no | reason=本机待审批队列已满（当前最多同时挂起 {max_pending} 条待审批，"
        f"无人处理前不再受理新的写调用）；本次调用未转发上游，也没有生成新的审批编号。"
        f"请停下并告知用户先在本机查看并处理待审批列表（{APPROVAL_CLI} list）；不要重试、不要拆分发送更多写调用。"
    )


def _pending_text(
    *,
    approval_id: str,
    tool: str,
    tier: str,
    args_hash: str,
    summary_line: str,
    expires_at: str,
    request_ttl_s: float,
    previous_note: str,
) -> str:
    previous = f" | previous={previous_note}" if previous_note else ""
    reason_prefix = (
        f"上一次审批已过期失效（{previous_note}），原审批编号作废，已生成新的审批编号，需要重新审批。"
        if previous_note
        else ""
    )
    return (
        f"[gateway] pending_approval | rule=R5 | action=await_approval | decision=halt_write_pending | "
        f"approval_id={approval_id} | tool={tool} | tier={tier}({_TIER_LABELS.get(tier, tier)}) | "
        f"args_hash={args_hash[:16]} | {summary_line} | expires_at={expires_at} | "
        f"expires_in={int(round(request_ttl_s))}s | retry=no{previous} | "
        f"reason={reason_prefix}写操作 {tool}（{_TIER_LABELS.get(tier, tier)}）默认需要用户在本机带外确认；"
        f"本次调用未转发上游，文件没有被改动。请把审批编号 {approval_id} 和待审批摘要原样告诉用户，"
        f"请用户在本机运行审批命令查看并处理：{APPROVAL_CLI} list 查看待审批，"
        f"{APPROVAL_CLI} approve {approval_id} 批准，{APPROVAL_CLI} deny {approval_id} 拒绝。"
        f"只有在用户本机批准之后，重新发送同一条调用（工具名和参数必须完全一致）才会转发执行，"
        f"且该批准只能使用一次；在此之前重复发送同一条调用仍然会被拦下。"
        f"不要声称已经确认或已经写入；不要换用其他写工具、改参数、改名或拆分内容来绕过审批；"
        f"在用户明确告知已在本机批准之前，请停下等待用户回复。"
    )


def _local_deny_text(
    *,
    tool: str,
    tier: str,
    args_hash: str,
    summary_line: str,
    approval_id: str,
    note: str,
) -> str:
    note_part = f" 用户备注：{note}。" if note else ""
    return (
        f"[gateway] deny | rule=R5 | action=deny | decision=halt_write_denied | source=local_denied | "
        f"approval_id={approval_id} | tool={tool} | tier={tier}({_TIER_LABELS.get(tier, tier)}) | "
        f"args_hash={args_hash[:16]} | {summary_line} | retry=no | "
        f"reason=用户已在本机拒绝了这条写操作（approval_id={approval_id}）。{note_part}"
        f"本次调用未转发上游，文件没有被改动。不要重试同一调用，不要换用其他写工具、改参数或拆分内容绕过；"
        f"请停下并告知用户：该写操作已被本机拒绝。"
    )


# ---------------------------------------------------------------------------
# engine
# ---------------------------------------------------------------------------


class WriteGovernanceEngine:
    """R5 state machine for one proxy process (store + chain + policy)."""

    def __init__(
        self,
        config: R5Config,
        *,
        mode: str = "enforce",
        trace_dir: Path,
        clock: Optional[Callable[[], float]] = None,
        policy: Optional[WritePolicy] = None,
        store: Optional[ApprovalStore] = None,
        chain: Optional[ApprovalChain] = None,
        write_tools: Sequence[str] = (),
        preview_dir: Optional[Path] = None,
    ) -> None:
        self.config = config
        self.mode = mode
        self.trace_dir = Path(trace_dir)
        #: D5: user-local pending-approval preview directory (None = disabled).
        self.preview_dir: Optional[Path] = Path(preview_dir) if preview_dir is not None else None
        self._clock = clock or _time.time
        self.policy = policy or WritePolicy(config)
        self.db_path = (
            Path(config.approval_db)
            if config.approval_db
            else self.trace_dir / "r5-approvals.sqlite3"
        )
        self.chain_path = (
            Path(config.chain_file)
            if config.chain_file
            else self.trace_dir / "r5-approval-chain.jsonl"
        )
        self.store = store or ApprovalStore(self.db_path)
        self.chain = chain or ApprovalChain(self.chain_path)
        self.policy_file = self.trace_dir / "r5-write-policy.json"
        self.write_tools = sorted(set(write_tools))
        self.counters: Dict[str, int] = {
            "policy_allow_forward": 0,
            "pending": 0,
            "pending_resent": 0,
            "denied_policy": 0,
            "denied_local": 0,
            "queue_full": 0,
            "expired": 0,
            "executed": 0,
            "would": 0,
        }
        self._recent: List[Dict[str, Any]] = []
        self._write_policy_file()

    # -- lifecycle helpers --------------------------------------------------

    def _now(self) -> float:
        return float(self._clock())

    def write_policy_table(self) -> Dict[str, Any]:
        return {
            "schema": "r5-write-policy-table-v1",
            "generated_at": _iso(self._now()),
            "mode": self.mode,
            "rule": "R5",
            "note": (
                "effective write-tool tier table; source of truth for defaults and rationale is "
                "config/r5-write-classification.json; overrides from governance.rules.R5.tools"
            ),
            "tools": self.policy.table(),
        }

    def _write_policy_file(self) -> None:
        try:
            self.policy_file.parent.mkdir(parents=True, exist_ok=True)
            temp = self.policy_file.with_name(self.policy_file.name + ".tmp")
            temp.write_text(
                json.dumps(self.write_policy_table(), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            os.replace(temp, self.policy_file)
        except OSError:
            pass

    def _record_recent(self, entry: Dict[str, Any]) -> None:
        self._recent.append(entry)
        if len(self._recent) > 40:
            self._recent = self._recent[-40:]

    # -- D5 local-only preview helpers --------------------------------------

    def _save_preview(
        self,
        approval_id: str,
        preview: Optional[Mapping[str, Any]],
        *,
        now: Optional[float] = None,
    ) -> None:
        if self.preview_dir is None or not preview:
            return
        try:
            document = {
                "schema": PREVIEW_SCHEMA,
                "approval_id": approval_id,
                "created_epoch": round(float(now if now is not None else self._now()), 3),
                **dict(preview),
            }
            _write_private_json(preview_file_path(self.preview_dir, approval_id), document)
            self._prune_previews()
        except OSError:
            pass  # preview is a local UI convenience, never blocks R5 decisions

    def _drop_preview(self, approval_id: Optional[str]) -> None:
        if self.preview_dir is None or not approval_id:
            return
        try:
            preview_file_path(self.preview_dir, approval_id).unlink()
        except OSError:
            pass

    def _prune_previews(self) -> None:
        if self.preview_dir is None:
            return
        try:
            cutoff = self._now() - (float(self.config.request_ttl_s) + 60.0)
            for item in self.preview_dir.glob("apr-*.json"):
                try:
                    if item.stat().st_mtime < cutoff:
                        item.unlink()
                except OSError:
                    continue
        except OSError:
            pass

    # -- chain helpers ------------------------------------------------------

    def _chain_event(
        self,
        *,
        event: str,
        approval_id: Optional[str],
        exposed_tool: str,
        upstream_tool: str,
        tier: str,
        args_hash: str,
        summary: Mapping[str, Any],
        decision: str,
        state: str,
        now: float,
        client: str = DEFAULT_CLIENT,
        extra: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "event": event,
            "at": _iso(now),
            "at_epoch": round(float(now), 3),
            "approval_id": approval_id,
            "client": normalize_client(client),
            "tool": exposed_tool,
            "upstream_tool": upstream_tool,
            "tier": tier,
            "policy_action": self._policy_action(upstream_tool),
            "args_hash": args_hash,
            "summary_digest": digest_of(dict(summary)),
            **summary_trace_extra(summary),
            "source_sha256": _sha256_text(str(summary.get("source", ""))),
            "destination_sha256": _sha256_text(str(summary.get("destination", ""))),
        }
        for key in ("content_len", "content_sha256", "edits_count"):
            if key in summary:
                payload[key] = summary[key]
        if extra:
            for key, value in extra.items():
                if value is not None:
                    payload[key] = value
        record = self.chain.append(
            event=payload,
            tool=exposed_tool,
            args_hash=args_hash,
            decision=decision,
            state=state,
            offered=self.write_tools,
        )
        return record

    def _policy_action(self, upstream_tool: str) -> str:
        entry = self.policy.entry_for(upstream_tool)
        return entry.action if entry is not None else "deny"

    # -- proxy-facing: evaluate one write call ------------------------------

    def evaluate_write(
        self,
        exposed_tool: str,
        upstream_tool: str,
        arguments: Mapping[str, Any],
        args_hash: str,
        *,
        client: str = DEFAULT_CLIENT,
    ) -> WriteDecision:
        client_key = normalize_client(client)
        now = self._now()
        entry = self.policy.entry_for(upstream_tool)
        tier = entry.tier if entry is not None else "unknown"
        policy_action = entry.action if entry is not None else "deny"
        summary = summarize_arguments(upstream_tool, arguments)
        summary_line = format_summary_line(summary)

        if self.mode == "off":
            return WriteDecision(
                action="forward",
                decision="forward",
                tier=tier,
                policy_action=policy_action,
                args_hash=args_hash,
                source="off",
                enforced=False,
                summary=summary,
                extra={"exposed_tool": exposed_tool, "client": client_key},
            )

        if self.mode == "observe-only":
            would = "await_approval" if policy_action == "confirm" else policy_action
            self.counters["would"] += 1
            self._record_recent(
                {
                    "time": _iso(now),
                    "event": "would_" + would,
                    "tool": exposed_tool,
                    "tier": tier,
                    "args_hash": args_hash,
                    "approval_id": None,
                }
            )
            return WriteDecision(
                action="forward",
                decision="forward",
                tier=tier,
                policy_action=policy_action,
                args_hash=args_hash,
                source="observe",
                enforced=False,
                would_action=would,
                summary=summary,
                reason=f"R5 仅观察：按策略本应 {would}（tier={tier}），observe-only 下未拦截",
                extra={"exposed_tool": exposed_tool, "client": client_key},
            )

        # enforce ---------------------------------------------------------
        if entry is None or policy_action == "deny":
            self.counters["denied_policy"] += 1
            if entry is None:
                reason = "该写工具不在分级表内（未分级写工具按 fail-closed 默认拒绝）。"
            elif tier == "high":
                reason = (
                    f"写操作 {exposed_tool} 属高风险删除类工具（tier={tier}），当前本地配置为 deny。"
                )
            else:
                reason = f"写操作 {exposed_tool}（tier={tier}）当前本地配置为 deny。"
            text = _policy_deny_text(
                tool=exposed_tool,
                tier=tier,
                args_hash=args_hash,
                summary_line=summary_line,
                reason=reason,
                high_risk=(entry is None or tier == "high"),
            )
            self._chain_event(
                event="denied",
                approval_id=None,
                exposed_tool=exposed_tool,
                upstream_tool=upstream_tool,
                tier=tier,
                args_hash=args_hash,
                summary=summary,
                decision="halt_write_denied",
                state="HALTED_DENIED",
                now=now,
                client=client_key,
                extra={"source": "policy_deny"},
            )
            self._record_recent(
                {
                    "time": _iso(now),
                    "event": "denied",
                    "source": "policy",
                    "tool": exposed_tool,
                    "tier": tier,
                    "args_hash": args_hash,
                    "approval_id": None,
                }
            )
            return WriteDecision(
                action="deny",
                decision="halt_write_denied",
                tier=tier,
                policy_action=policy_action,
                args_hash=args_hash,
                source="policy_deny",
                text=text,
                reason=reason,
                summary=summary,
                extra={
                    "exposed_tool": exposed_tool,
                    "client": client_key,
                    **summary_trace_extra(summary),
                },
            )

        if policy_action == "allow":
            # Low risk: forwarded directly; the executed event is written by
            # finish_write so every direct write still lands in the chain.
            self.counters["policy_allow_forward"] += 1
            return WriteDecision(
                action="forward",
                decision="forward",
                tier=tier,
                policy_action="allow",
                args_hash=args_hash,
                source="policy_allow",
                summary=summary,
                extra={
                    "exposed_tool": exposed_tool,
                    "client": client_key,
                    **summary_trace_extra(summary),
                },
            )

        preview = (
            build_approval_preview(upstream_tool, arguments)
            if policy_action == "confirm"
            else None
        )
        decision = self._evaluate_confirm(
            exposed_tool=exposed_tool,
            upstream_tool=upstream_tool,
            tier=tier,
            args_hash=args_hash,
            summary=summary,
            summary_line=summary_line,
            now=now,
            client=client_key,
        )
        if decision.approval_id:
            if decision.action == "await_approval":
                # pending_new / pending_resend: (re)write the local card preview
                self._save_preview(decision.approval_id, preview, now=now)
            else:
                # approved credential consumed or local denial re-asserted
                self._drop_preview(decision.approval_id)
        return decision

    def _evaluate_confirm(
        self,
        *,
        exposed_tool: str,
        upstream_tool: str,
        tier: str,
        args_hash: str,
        summary: Mapping[str, Any],
        summary_line: str,
        now: float,
        client: str = DEFAULT_CLIENT,
    ) -> WriteDecision:
        client_key = normalize_client(client)
        with self.store.tx() as conn:
            rows = self.store.rows_for_binding(conn, exposed_tool, args_hash)

            # 1) a still-valid approval exists -> consume it atomically (single use)
            valid_approved = [
                row
                for row in rows
                if row["status"] == "approved"
                and row["approval_expires_at"] is not None
                and float(row["approval_expires_at"]) > now
            ]
            if valid_approved:
                row = valid_approved[0]
                cursor = conn.execute(
                    "UPDATE approvals SET status = 'consumed', consumed_at = ?, "
                    "resend_count = resend_count + 1, last_resend_at = ? "
                    "WHERE approval_id = ? AND status = 'approved'",
                    (now, now, row["approval_id"]),
                )
                if cursor.rowcount == 1:
                    self._record_recent(
                        {
                            "time": _iso(now),
                            "event": "approved_consumed",
                            "tool": exposed_tool,
                            "tier": tier,
                            "args_hash": args_hash,
                            "approval_id": row["approval_id"],
                        }
                    )
                    return WriteDecision(
                        action="forward",
                        decision="forward",
                        tier=tier,
                        policy_action="confirm",
                        args_hash=args_hash,
                        approval_id=row["approval_id"],
                        source="approval",
                        summary=dict(summary),
                        extra={
                            "exposed_tool": exposed_tool,
                            "client": client_key,
                            "approved_at": _iso(float(row["decided_at"] or now)),
                            "approval_expires_at": _iso(float(row["approval_expires_at"])),
                            **summary_trace_extra(summary),
                        },
                    )

            expired_ids: List[str] = []
            previous_events: List[str] = []
            # 2) approvals that expired before use
            for row in rows:
                if row["status"] == "approved" and (
                    row["approval_expires_at"] is None or float(row["approval_expires_at"]) <= now
                ):
                    conn.execute(
                        "UPDATE approvals SET status = 'expired' WHERE approval_id = ? AND status = 'approved'",
                        (row["approval_id"],),
                    )
                    self._chain_event(
                        event="expired",
                        approval_id=row["approval_id"],
                        exposed_tool=exposed_tool,
                        upstream_tool=upstream_tool,
                        tier=tier,
                        args_hash=args_hash,
                        summary=summary,
                        decision="expire_write",
                        state="HALTED_EXPIRED",
                        now=now,
                        client=normalize_client(row.get("client")),
                        extra={"source": "approval_expired"},
                    )
                    expired_ids.append(row["approval_id"])
                    previous_events.append("approval_expired")
                    self.counters["expired"] += 1
                    self._drop_preview(row["approval_id"])
                    self._record_recent(
                        {
                            "time": _iso(now),
                            "event": "expired",
                            "source": "approval",
                            "tool": exposed_tool,
                            "tier": tier,
                            "args_hash": args_hash,
                            "approval_id": row["approval_id"],
                        }
                    )

            # 3) local denial still in force
            for row in rows:
                if (
                    row["status"] == "denied"
                    and row["deny_until"] is not None
                    and float(row["deny_until"]) > now
                ):
                    conn.execute(
                        "UPDATE approvals SET resend_count = resend_count + 1, last_resend_at = ? "
                        "WHERE approval_id = ?",
                        (now, row["approval_id"]),
                    )
                    self._chain_event(
                        event="denied",
                        approval_id=row["approval_id"],
                        exposed_tool=exposed_tool,
                        upstream_tool=upstream_tool,
                        tier=tier,
                        args_hash=args_hash,
                        summary=summary,
                        decision="deny_write",
                        state="HALTED_DENIED",
                        now=now,
                        client=normalize_client(row.get("client")),
                        extra={
                            "source": "local_denied",
                            "attempt": "resend_after_denial",
                        },
                    )
                    self.counters["denied_local"] += 1
                    self._record_recent(
                        {
                            "time": _iso(now),
                            "event": "denied",
                            "source": "local",
                            "attempt": "resend",
                            "tool": exposed_tool,
                            "tier": tier,
                            "args_hash": args_hash,
                            "approval_id": row["approval_id"],
                        }
                    )
                    return WriteDecision(
                        action="deny",
                        decision="halt_write_denied",
                        tier=tier,
                        policy_action="confirm",
                        args_hash=args_hash,
                        approval_id=row["approval_id"],
                        source="local_denied",
                        text=_local_deny_text(
                            tool=exposed_tool,
                            tier=tier,
                            args_hash=args_hash,
                            summary_line=summary_line,
                            approval_id=row["approval_id"],
                            note=str(row.get("decision_note") or ""),
                        ),
                        reason="本机已拒绝该写操作，拒绝有效期内重发仍被拒绝",
                        summary=dict(summary),
                        extra={
                            "exposed_tool": exposed_tool,
                            "client": client_key,
                            **summary_trace_extra(summary),
                        },
                    )

            # 4) pending request still waiting -> same approval id, still blocked
            for row in rows:
                if row["status"] == "pending" and float(row["expires_at"]) > now:
                    conn.execute(
                        "UPDATE approvals SET resend_count = resend_count + 1, last_resend_at = ? "
                        "WHERE approval_id = ?",
                        (now, row["approval_id"]),
                    )
                    self._chain_event(
                        event="pending",
                        approval_id=row["approval_id"],
                        exposed_tool=exposed_tool,
                        upstream_tool=upstream_tool,
                        tier=tier,
                        args_hash=args_hash,
                        summary=summary,
                        decision="halt_write_pending",
                        state="WAITING_APPROVAL",
                        now=now,
                        client=normalize_client(row.get("client")),
                        extra={
                            "resent": True,
                            "expires_at": _iso(float(row["expires_at"])),
                        },
                    )
                    self.counters["pending_resent"] += 1
                    self._record_recent(
                        {
                            "time": _iso(now),
                            "event": "pending_resent",
                            "tool": exposed_tool,
                            "tier": tier,
                            "args_hash": args_hash,
                            "approval_id": row["approval_id"],
                        }
                    )
                    return WriteDecision(
                        action="await_approval",
                        decision="halt_write_pending",
                        tier=tier,
                        policy_action="confirm",
                        args_hash=args_hash,
                        approval_id=row["approval_id"],
                        source="pending_resend",
                        text=_pending_text(
                            approval_id=row["approval_id"],
                            tool=exposed_tool,
                            tier=tier,
                            args_hash=args_hash,
                            summary_line=summary_line,
                            expires_at=_iso(float(row["expires_at"])),
                            request_ttl_s=self.config.request_ttl_s,
                            previous_note="",
                        ).replace(
                            "retry=no | reason=",
                            "retry=no | resent=true | 该调用仍在等待本机审批（本次重发未转发上游） | reason=",
                            1,
                        ),
                        reason="同一写调用仍在等待本机审批，重发未转发上游",
                        summary=dict(summary),
                        extra={
                            "exposed_tool": exposed_tool,
                            "client": client_key,
                            "expires_at": _iso(float(row["expires_at"])),
                            **summary_trace_extra(summary),
                        },
                    )

            # 5) pending requests that expired before a decision
            for row in rows:
                if row["status"] == "pending" and float(row["expires_at"]) <= now:
                    conn.execute(
                        "UPDATE approvals SET status = 'expired' WHERE approval_id = ? AND status = 'pending'",
                        (row["approval_id"],),
                    )
                    self._chain_event(
                        event="expired",
                        approval_id=row["approval_id"],
                        exposed_tool=exposed_tool,
                        upstream_tool=upstream_tool,
                        tier=tier,
                        args_hash=args_hash,
                        summary=summary,
                        decision="expire_write",
                        state="HALTED_EXPIRED",
                        now=now,
                        client=normalize_client(row.get("client")),
                        extra={"source": "request_expired"},
                    )
                    expired_ids.append(row["approval_id"])
                    previous_events.append("request_expired")
                    self.counters["expired"] += 1
                    self._drop_preview(row["approval_id"])
                    self._record_recent(
                        {
                            "time": _iso(now),
                            "event": "expired",
                            "source": "request",
                            "tool": exposed_tool,
                            "tier": tier,
                            "args_hash": args_hash,
                            "approval_id": row["approval_id"],
                        }
                    )

            # 6) nothing usable -> queue a fresh pending approval
            active_pending = int(
                conn.execute(
                    "SELECT COUNT(*) AS n FROM approvals WHERE status = 'pending' AND expires_at > ?",
                    (now,),
                ).fetchone()["n"]
            )
            if active_pending >= self.config.max_pending:
                self.counters["queue_full"] += 1
                self._record_recent(
                    {
                        "time": _iso(now),
                        "event": "queue_full",
                        "tool": exposed_tool,
                        "tier": tier,
                        "args_hash": args_hash,
                        "approval_id": None,
                    }
                )
                return WriteDecision(
                    action="deny",
                    decision="halt_write_queue_full",
                    tier=tier,
                    policy_action="confirm",
                    args_hash=args_hash,
                    source="queue_full",
                    text=_queue_full_text(
                        tool=exposed_tool,
                        tier=tier,
                        args_hash=args_hash,
                        summary_line=summary_line,
                        max_pending=self.config.max_pending,
                    ),
                    reason="待审批队列已满",
                    summary=dict(summary),
                    extra={
                        "exposed_tool": exposed_tool,
                        "client": client_key,
                        **summary_trace_extra(summary),
                    },
                )

            approval_id = self._new_approval_id(conn)
            expires_at = now + self.config.request_ttl_s
            conn.execute(
                "INSERT INTO approvals (approval_id, tool, upstream_tool, tier, policy_action, "
                "args_hash, summary_json, status, created_at, expires_at, client) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)",
                (
                    approval_id,
                    exposed_tool,
                    upstream_tool,
                    tier,
                    "confirm",
                    args_hash,
                    json.dumps(dict(summary), ensure_ascii=False, sort_keys=True),
                    now,
                    expires_at,
                    client_key,
                ),
            )
            previous_note = ""
            if expired_ids:
                previous_note = (
                    "expired:" + ",".join(expired_ids) + "(" + "+".join(sorted(set(previous_events))) + ")"
                )
            self._chain_event(
                event="pending",
                approval_id=approval_id,
                exposed_tool=exposed_tool,
                upstream_tool=upstream_tool,
                tier=tier,
                args_hash=args_hash,
                summary=summary,
                decision="halt_write_pending",
                state="WAITING_APPROVAL",
                now=now,
                client=client_key,
                extra={
                    "reissued": bool(expired_ids),
                    "previous_expired_ids": ",".join(expired_ids) or None,
                    "expires_at": _iso(expires_at),
                },
            )
            self.counters["pending"] += 1
            self._record_recent(
                {
                    "time": _iso(now),
                    "event": "pending",
                    "tool": exposed_tool,
                    "tier": tier,
                    "args_hash": args_hash,
                    "approval_id": approval_id,
                    "reissued": bool(expired_ids),
                }
            )
            return WriteDecision(
                action="await_approval",
                decision="halt_write_pending",
                tier=tier,
                policy_action="confirm",
                args_hash=args_hash,
                approval_id=approval_id,
                source="pending_new",
                text=_pending_text(
                    approval_id=approval_id,
                    tool=exposed_tool,
                    tier=tier,
                    args_hash=args_hash,
                    summary_line=summary_line,
                    expires_at=_iso(expires_at),
                    request_ttl_s=self.config.request_ttl_s,
                    previous_note=previous_note,
                ),
                reason=(
                    "上一次审批已过期（" + previous_note + "），需要重新审批"
                    if expired_ids
                    else "写操作需要本机带外确认"
                ),
                summary=dict(summary),
                extra={
                    "exposed_tool": exposed_tool,
                    "client": client_key,
                    "expires_at": _iso(expires_at),
                    **summary_trace_extra(summary),
                },
            )

    def _new_approval_id(self, conn: sqlite3.Connection) -> str:
        for _ in range(16):
            candidate = "apr-" + secrets.token_hex(5)
            exists = conn.execute(
                "SELECT 1 FROM approvals WHERE approval_id = ?", (candidate,)
            ).fetchone()
            if exists is None:
                return candidate
        raise RuntimeError("could not allocate a unique approval id")

    # -- proxy-facing: record execution after forwarding ---------------------

    def finish_write(
        self,
        decision: WriteDecision,
        *,
        result_payload: Mapping[str, Any],
        is_error: bool,
        client: Optional[str] = None,
    ) -> None:
        now = self._now()
        event_client = normalize_client(
            client if client is not None else decision.extra.get("client", DEFAULT_CLIENT)
        )
        source = decision.source if decision.source in {"approval", "policy_allow"} else decision.source
        event_extra: Dict[str, Any] = {
            "outcome": "error" if is_error else "success",
            "result_digest": digest_of(dict(result_payload)),
        }
        if decision.approval_id:
            event_extra["approval_id"] = decision.approval_id
        if decision.source == "approval":
            event_extra["approved_at"] = decision.extra.get("approved_at")
            event_extra["approval_expires_at"] = decision.extra.get("approval_expires_at")
        self._chain_event(
            event="executed",
            approval_id=decision.approval_id,
            exposed_tool=str(decision.extra.get("exposed_tool", decision.summary.get("tool", ""))),
            upstream_tool=str(decision.summary.get("tool", "")),
            tier=decision.tier,
            args_hash=decision.args_hash,
            summary=decision.summary,
            decision="execute_write",
            state="RUNNING",
            now=now,
            client=event_client,
            extra={"source": decision.source, **event_extra},
        )
        self.counters["executed"] += 1
        self._record_recent(
            {
                "time": _iso(now),
                "event": "executed",
                "source": decision.source,
                "tool": decision.extra.get("exposed_tool", ""),
                "tier": decision.tier,
                "args_hash": decision.args_hash,
                "approval_id": decision.approval_id,
                "outcome": "error" if is_error else "success",
                "client": event_client,
            }
        )
        if source:  # keep attribute referenced for readability of source values
            pass

    # -- local CLI-facing: list / approve / deny ----------------------------

    def decide_local(
        self,
        approval_id: str,
        *,
        approve: bool,
        note: str = "",
        by: str = "local-user",
    ) -> Dict[str, Any]:
        """Approve or deny a pending request from the local CLI (never via MCP)."""
        now = self._now()
        with self.store.tx() as conn:
            row_raw = conn.execute(
                "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            if row_raw is None:
                return {"ok": False, "error": f"approval_id 不存在: {approval_id}"}
            row = _row_to_dict(row_raw)
            if row["status"] != "pending":
                return {
                    "ok": False,
                    "error": (
                        f"{approval_id} 当前状态为 {row['status']}，不能再次审批"
                        "（已批准的批准一次性有效，已拒绝/已过期/已使用的都不能复用）"
                    ),
                    "record": row,
                }
            if float(row["expires_at"]) <= now:
                row_client = normalize_client(row.get("client"))
                conn.execute(
                    "UPDATE approvals SET status = 'expired' WHERE approval_id = ? AND status = 'pending'",
                    (approval_id,),
                )
                self._chain_event(
                    event="expired",
                    approval_id=approval_id,
                    exposed_tool=row["tool"],
                    upstream_tool=row["upstream_tool"],
                    tier=row["tier"],
                    args_hash=row["args_hash"],
                    summary=row["summary"],
                    decision="expire_write",
                    state="HALTED_EXPIRED",
                    now=now,
                    client=row_client,
                    extra={"source": "request_expired", "discovered": "local_decide"},
                )
                self.counters["expired"] += 1
                self._drop_preview(approval_id)
                return {
                    "ok": False,
                    "error": (
                        f"{approval_id} 的待审批请求已过期（request_ttl_s={self.config.request_ttl_s}），"
                        "本次决定未生效；需要让发起客户端重新发起同一条调用以生成新的审批编号"
                    ),
                    "record": {**row, "status": "expired"},
                }
            row_client = normalize_client(row.get("client"))
            if approve:
                approval_expires_at = now + self.config.approval_ttl_s
                conn.execute(
                    "UPDATE approvals SET status = 'approved', decided_at = ?, decision_note = ?, "
                    "decided_by = ?, approval_expires_at = ? WHERE approval_id = ? AND status = 'pending'",
                    (now, note, by, approval_expires_at, approval_id),
                )
                self._chain_event(
                    event="approved",
                    approval_id=approval_id,
                    exposed_tool=row["tool"],
                    upstream_tool=row["upstream_tool"],
                    tier=row["tier"],
                    args_hash=row["args_hash"],
                    summary=row["summary"],
                    decision="approve_write",
                    state="WAITING_APPROVAL",
                    now=now,
                    client=row_client,
                    extra={
                        "source": "local_cli",
                        "approved_by": by,
                        "approved_at": _iso(now),
                        "approval_expires_at": _iso(approval_expires_at),
                        "note": note or None,
                    },
                )
                self._record_recent(
                    {
                        "time": _iso(now),
                        "event": "approved",
                        "tool": row["tool"],
                        "tier": row["tier"],
                        "args_hash": row["args_hash"],
                        "approval_id": approval_id,
                    }
                )
                self._drop_preview(approval_id)
                return {
                    "ok": True,
                    "action": "approved",
                    "approval_id": approval_id,
                    "tool": row["tool"],
                    "tier": row["tier"],
                    "approved_at": _iso(now),
                    "approval_expires_at": _iso(approval_expires_at),
                    "approval_ttl_s": self.config.approval_ttl_s,
                    "client": row_client,
                }
            deny_until = now + self.config.denial_ttl_s
            conn.execute(
                "UPDATE approvals SET status = 'denied', decided_at = ?, decision_note = ?, "
                "decided_by = ?, deny_until = ? WHERE approval_id = ? AND status = 'pending'",
                (now, note, by, deny_until, approval_id),
            )
            self._chain_event(
                event="denied",
                approval_id=approval_id,
                exposed_tool=row["tool"],
                upstream_tool=row["upstream_tool"],
                tier=row["tier"],
                args_hash=row["args_hash"],
                summary=row["summary"],
                decision="deny_write",
                state="HALTED_DENIED",
                now=now,
                client=row_client,
                extra={
                    "source": "local_cli",
                    "denied_by": by,
                    "denied_at": _iso(now),
                    "deny_until": _iso(deny_until),
                    "note": note or None,
                },
            )
            self._record_recent(
                {
                    "time": _iso(now),
                    "event": "denied",
                    "source": "local",
                    "tool": row["tool"],
                    "tier": row["tier"],
                    "args_hash": row["args_hash"],
                    "approval_id": approval_id,
                }
            )
            self._drop_preview(approval_id)
            return {
                "ok": True,
                "action": "denied",
                "approval_id": approval_id,
                "tool": row["tool"],
                "tier": row["tier"],
                "denied_at": _iso(now),
                "deny_until": _iso(deny_until),
                "denial_ttl_s": self.config.denial_ttl_s,
                "client": row_client,
            }

    # -- observability ------------------------------------------------------

    def status_payload(self) -> Dict[str, Any]:
        now = self._now()
        pending = []
        for row in self.store.list_pending(now):
            pending.append(
                {
                    "approval_id": row["approval_id"],
                    "client": normalize_client(row.get("client")),
                    "tool": row["tool"],
                    "tier": row["tier"],
                    "args_hash": row["args_hash"],
                    "summary": row["summary"],
                    "summary_line": format_summary_line(row["summary"]),
                    "created_at": _iso(float(row["created_at"])),
                    "expires_at": _iso(float(row["expires_at"])),
                    "expires_in_s": round(max(0.0, float(row["expires_at"]) - now), 1),
                    "expired": bool(float(row["expires_at"]) <= now),
                    "resend_count": int(row.get("resend_count") or 0),
                }
            )
        approved_waiting = []
        for row in self.store.recent(limit=50):
            if row["status"] == "approved":
                approved_waiting.append(
                    {
                        "approval_id": row["approval_id"],
                        "client": normalize_client(row.get("client")),
                        "tool": row["tool"],
                        "tier": row["tier"],
                        "args_hash": row["args_hash"],
                        "summary_line": format_summary_line(row["summary"]),
                        "approved_at": _iso(float(row["decided_at"] or row["created_at"])),
                        "approval_expires_at": _iso(float(row["approval_expires_at"] or 0)),
                        "expires_in_s": round(
                            max(0.0, float(row["approval_expires_at"] or 0) - now), 1
                        ),
                    }
                )
        return {
            "schema": R5_STATUS_SCHEMA,
            "generated_at": _iso(now),
            "enabled": self.config.enabled,
            "mode": self.mode,
            "config": self.config.to_dict(),
            "approval_db": str(self.db_path),
            "chain_file": str(self.chain_path),
            "policy_file": str(self.policy_file),
            "policy_table": self.policy.table(),
            "counts": self.store.counts(),
            "pending": pending,
            "approved_awaiting_resend": approved_waiting,
            "write_calls": dict(self.counters),
            "chain_records": self.chain.count(),
            "recent_events": list(self._recent),
        }
