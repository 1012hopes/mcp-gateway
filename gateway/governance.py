"""D2.1 generic governance for the daily Doubao proxy (R1/R2/R3).

This layer is independent from the task-bound stop-controller rules used by
the benchmark gateway: the daily proxy has no task boundary or required
evidence, so R4/R6 are not enabled here.  The three generic rules are:

* R1 duplicate replay: identical read-only call in a sliding window is served
  from the proxy's in-memory replay cache (never persisted) and annotated with
  the first call time and a "file may have changed" warning.
* R2 no-progress: the M2.5 exploration fingerprint (seen result digests +
  tried tools + offered tools) staying unchanged for ``window`` consecutive
  calls (default 4) trips a plateau; the next call using an already-tried tool
  is blocked, while a first-time tool resets the plateau.
* R3 budget: sliding per-minute / per-hour request limits; exceeding them
  returns remaining wait seconds and does not forward upstream.

Everything persisted (trace extras, status snapshot) contains only hashes,
counters, timestamps and rule metadata -- never arguments or result payload
bytes.  The only place a previous result is kept is an in-memory copy used
for R1 replay; it is discarded when the process exits or the window expires.
"""
from __future__ import annotations

import json
import os
import time as _time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Mapping, Optional, Sequence, Tuple

from mcp import types

from .session import digest_result
from .trace.canonical import digest_of
from .write_governance import R5Config

__all__ = [
    "DEFAULT_R1_WINDOW_SIZE",
    "DEFAULT_R1_TTL_S",
    "DEFAULT_R2_WINDOW",
    "DEFAULT_R3_MAX_CALLS_PER_HOUR",
    "DEFAULT_R3_MAX_CALLS_PER_MINUTE",
    "GOVERNANCE_MODES",
    "GOVERNANCE_STATUS_SCHEMA",
    "CallPlan",
    "GovernanceConfig",
    "GovernanceEngine",
    "R1Config",
    "R2Config",
    "R3Config",
    "R5Config",
]

DEFAULT_R1_WINDOW_SIZE = 16
DEFAULT_R1_TTL_S = 300.0
DEFAULT_R2_WINDOW = 4
DEFAULT_R3_MAX_CALLS_PER_MINUTE = 120
DEFAULT_R3_MAX_CALLS_PER_HOUR = 1800
GOVERNANCE_MODES = frozenset({"enforce", "observe-only", "off"})
GOVERNANCE_STATUS_SCHEMA = "d2-governance-status-v1"
CST = timezone(timedelta(hours=8))


def _as_int(value: Any, name: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {value!r}")
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _as_number(value: Any, name: str, *, minimum: float, strict: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number, got {value!r}")
    number = float(value)
    if strict and number <= minimum:
        raise ValueError(f"{name} must be > {minimum}, got {value}")
    if not strict and number < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return number


def _as_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a JSON boolean, got {value!r}")
    return value


@dataclass(frozen=True)
class R1Config:
    enabled: bool = True
    window_size: int = DEFAULT_R1_WINDOW_SIZE
    ttl_s: float = DEFAULT_R1_TTL_S

    def __post_init__(self) -> None:
        _as_bool(self.enabled, "rules.R1.enabled")
        _as_int(self.window_size, "rules.R1.window_size", minimum=1)
        _as_number(self.ttl_s, "rules.R1.ttl_s", minimum=0.0, strict=True)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "window_size": self.window_size,
            "ttl_s": self.ttl_s,
        }


@dataclass(frozen=True)
class R2Config:
    enabled: bool = True
    window: int = DEFAULT_R2_WINDOW

    def __post_init__(self) -> None:
        _as_bool(self.enabled, "rules.R2.enabled")
        _as_int(self.window, "rules.R2.window", minimum=2)

    def to_dict(self) -> Dict[str, Any]:
        return {"enabled": self.enabled, "window": self.window}


@dataclass(frozen=True)
class R3Config:
    enabled: bool = True
    max_calls_per_minute: int = DEFAULT_R3_MAX_CALLS_PER_MINUTE
    max_calls_per_hour: int = DEFAULT_R3_MAX_CALLS_PER_HOUR

    def __post_init__(self) -> None:
        _as_bool(self.enabled, "rules.R3.enabled")
        _as_int(self.max_calls_per_minute, "rules.R3.max_calls_per_minute", minimum=1)
        _as_int(self.max_calls_per_hour, "rules.R3.max_calls_per_hour", minimum=1)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "max_calls_per_minute": self.max_calls_per_minute,
            "max_calls_per_hour": self.max_calls_per_hour,
        }


@dataclass(frozen=True)
class GovernanceConfig:
    mode: str = "enforce"
    r1: R1Config = field(default_factory=R1Config)
    r2: R2Config = field(default_factory=R2Config)
    r3: R3Config = field(default_factory=R3Config)
    #: D2.2 R5 write governance (tiered exposure + out-of-band approval).
    r5: R5Config = field(default_factory=R5Config)

    def __post_init__(self) -> None:
        if self.mode not in GOVERNANCE_MODES:
            raise ValueError(
                f"governance.mode must be one of {sorted(GOVERNANCE_MODES)}, got {self.mode!r}"
            )

    @classmethod
    def from_dict(cls, raw: Any) -> "GovernanceConfig":
        if raw is None:
            return cls()
        if not isinstance(raw, dict):
            raise ValueError("governance must be an object")
        mode = str(raw.get("mode", "enforce"))
        raw_rules = raw.get("rules") or {}
        if not isinstance(raw_rules, dict):
            raise ValueError("governance.rules must be an object")
        unknown = set(raw_rules) - {"R1", "R2", "R3", "R5"}
        if unknown:
            raise ValueError(
                f"unknown governance rule(s): {', '.join(sorted(str(x) for x in unknown))}"
            )
        r1_raw = raw_rules.get("R1") or {}
        r2_raw = raw_rules.get("R2") or {}
        r3_raw = raw_rules.get("R3") or {}
        r5_raw = raw_rules.get("R5") or {}
        if (
            not isinstance(r1_raw, dict)
            or not isinstance(r2_raw, dict)
            or not isinstance(r3_raw, dict)
            or not isinstance(r5_raw, dict)
        ):
            raise ValueError("each governance rule config must be an object")
        return cls(
            mode=mode,
            r1=R1Config(
                enabled=r1_raw.get("enabled", True),
                window_size=r1_raw.get("window_size", DEFAULT_R1_WINDOW_SIZE),
                ttl_s=r1_raw.get("ttl_s", DEFAULT_R1_TTL_S),
            ),
            r2=R2Config(
                enabled=r2_raw.get("enabled", True),
                window=r2_raw.get("window", DEFAULT_R2_WINDOW),
            ),
            r3=R3Config(
                enabled=r3_raw.get("enabled", True),
                max_calls_per_minute=r3_raw.get(
                    "max_calls_per_minute", DEFAULT_R3_MAX_CALLS_PER_MINUTE
                ),
                max_calls_per_hour=r3_raw.get(
                    "max_calls_per_hour", DEFAULT_R3_MAX_CALLS_PER_HOUR
                ),
            ),
            r5=R5Config.from_dict(r5_raw),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "rules": {
                "R1": self.r1.to_dict(),
                "R2": self.r2.to_dict(),
                "R3": self.r3.to_dict(),
                "R5": self.r5.to_dict(),
            },
        }


def _iso(ts: float) -> str:
    return (
        datetime.fromtimestamp(float(ts), timezone.utc)
        .astimezone(CST)
        .isoformat(timespec="seconds")
    )


def _error_result(text: str) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)], is_error=True
    )


def _dump_result(result: types.CallToolResult) -> Dict[str, Any]:
    return result.model_dump(mode="json", exclude_none=True)


@dataclass
class CallPlan:
    """Decision produced by :class:`GovernanceEngine`.

    ``action`` is the actual action the proxy should take:
    ``forward`` / ``cache`` / ``block``.  In observe-only mode a hit rule is
    recorded in ``rule`` + ``would_action`` while actual ``action`` stays
    ``forward`` and ``enforced`` is False.
    """

    action: str = "forward"
    rule: Optional[str] = None
    enforced: bool = True
    decision: str = "forward"
    outcome: str = "success"
    result: Optional[types.CallToolResult] = None
    trace_payload: Optional[Dict[str, Any]] = None
    reason: str = ""
    would_action: Optional[str] = None
    blocked: bool = False
    attempted: List[str] = field(default_factory=list)
    window_summary: Dict[str, Any] = field(default_factory=dict)


@dataclass
class _WindowEntry:
    seq: int
    first_seq: int
    tool: str
    args_hash: str
    result_digest: str
    first_ts: float
    last_ts: float
    cacheable: bool
    #: In-memory only; never serialized into trace/status.
    result: types.CallToolResult


class GovernanceEngine:
    """In-memory R1/R2/R3 state + status snapshot writer for one proxy run."""

    def __init__(
        self,
        config: GovernanceConfig,
        offered_tools: Sequence[str],
        *,
        status_file: Optional[Path] = None,
        clock: Optional[Callable[[], float]] = None,
        r5_status: Optional[Callable[[], Optional[Dict[str, Any]]]] = None,
    ) -> None:
        self.config = config
        self.offered_tools = sorted(set(str(t) for t in offered_tools))
        self.status_file = Path(status_file) if status_file else None
        self._clock = clock or _time.time
        self._r5_status = r5_status
        self._window: Deque[_WindowEntry] = deque(maxlen=config.r1.window_size)
        self._entry_seq = 0
        self._seen_result_digests: set[str] = set()
        self._explored_tools: set[str] = set()
        self._r2_last_state: Optional[str] = None
        self._r2_consecutive = 0
        self._r2_tripped = False
        self._rate_timestamps: Deque[float] = deque()
        self.rule_hits: Dict[str, int] = {"R1": 0, "R2": 0, "R3": 0}
        self.action_counts: Dict[str, int] = {"forward": 0, "cache": 0, "block": 0}
        self._recent_events: Deque[Dict[str, Any]] = deque(maxlen=20)
        self._write_status(self._now())

    # -- public API ---------------------------------------------------------

    def refresh_status(self) -> Dict[str, Any]:
        now = self._now()
        self._write_status(now)
        return self.status_payload(now)

    def pre_call(self, tool: str, args_hash: str) -> CallPlan:
        now = self._now()
        self._prune(now)
        mode = self.config.mode
        if mode == "off":
            return CallPlan(
                action="forward",
                enforced=False,
                decision="forward",
                attempted=[],
                window_summary=self.window_summary(now),
            )

        enabled = {
            "R1": self.config.r1.enabled,
            "R2": self.config.r2.enabled,
            "R3": self.config.r3.enabled,
        }
        attempted = [name for name in ("R1", "R2", "R3") if enabled[name]]
        would_rule: Optional[str] = None
        would_action: Optional[str] = None
        would_reason = ""

        # R2 plateau pre-block: once tripped, a call using an already-tried
        # tool is withheld; a tool never tried before is exploration and may
        # reset the plateau after it runs.
        if enabled["R2"] and self._r2_tripped and tool in self._explored_tools:
            reason = (
                f"R2 无进展：连续 {self.config.r2.window} 次调用的结果指纹与已尝试工具集合未变化；"
                f"工具 {tool} 已在本次窗口内尝试过，后续同类调用已被拦截。"
            )
            if mode == "enforce":
                self.rule_hits["R2"] += 1
                self.action_counts["block"] += 1
                text = (
                    f"[gateway] block | rule=R2 | action=block | decision=halt_no_progress | "
                    f"retry=no | window={self.config.r2.window} | reason={reason} "
                    f"网关已拦截本次调用，未转发上游。请不要重试同一调用，也不要继续用相同工具重复尝试；"
                    f"请换一种工具或方法，或者停下向用户汇报当前已知结果与卡住的地方。"
                )
                result = _error_result(text)
                self._add_event(now, "block", "R2", tool, args_hash, "halt_no_progress", reason)
                plan = CallPlan(
                    action="block",
                    rule="R2",
                    enforced=True,
                    decision="halt_no_progress",
                    outcome="error",
                    result=result,
                    trace_payload=_dump_result(result),
                    reason=reason,
                    blocked=True,
                    attempted=attempted,
                    window_summary=self.window_summary(now),
                )
                self._write_status(now)
                return plan
            would_rule, would_action, would_reason = "R2", "block", reason

        # R3 budget: sliding one-minute and one-hour request counts.
        if enabled["R3"]:
            wait_s, budget_reason = self._budget_breach(now)
            if budget_reason is not None:
                if mode == "enforce":
                    self.rule_hits["R3"] += 1
                    self.action_counts["block"] += 1
                    text = (
                        f"[gateway] block | rule=R3 | action=block | decision=halt_budget | "
                        f"retry=no | wait_seconds={wait_s} | reason={budget_reason} "
                        f"请等待约 {wait_s} 秒后再试；不要立即重试同一调用，也可以停下向用户汇报当前进展。"
                    )
                    result = _error_result(text)
                    self._add_event(now, "block", "R3", tool, args_hash, "halt_budget", budget_reason)
                    plan = CallPlan(
                        action="block",
                        rule="R3",
                        enforced=True,
                        decision="halt_budget",
                        outcome="error",
                        result=result,
                        trace_payload=_dump_result(result),
                        reason=budget_reason,
                        blocked=True,
                        attempted=attempted,
                        window_summary=self.window_summary(now),
                    )
                    self._write_status(now)
                    return plan
                if would_rule is None:
                    would_rule, would_action = "R3", "block"
                    would_reason = budget_reason
                if mode == "observe-only":
                    # An observed call would still have reached upstream; keep
                    # the rate clock honest for what actually happened.
                    self._rate_timestamps.append(now)
            else:
                self._rate_timestamps.append(now)
        # Note: when R3 is disabled no rate timestamps are tracked.

        # R1 duplicate replay: successful in-window result for the exact
        # (tool, args_hash) pair.
        if enabled["R1"]:
            entry = self._lookup_cache(tool, args_hash, now)
            if entry is not None:
                if mode == "enforce":
                    self.rule_hits["R1"] += 1
                    self.action_counts["cache"] += 1
                    reason = (
                        f"R1 重复回填：窗口内命中相同工具 {tool} 与参数哈希；"
                        f"文件可能已变化（首次调用时间 {_iso(entry.first_ts)}），本次来自网关缓存。"
                    )
                    result = self._cache_result(entry, now)
                    self._append_window(
                        tool=tool,
                        args_hash=args_hash,
                        result_digest=entry.result_digest,
                        first_ts=entry.first_ts,
                        first_seq=entry.first_seq,
                        now=now,
                        result=entry.result,
                        cacheable=True,
                    )
                    self._update_r2_after_result(tool, entry.result_digest, now)
                    self._add_event(now, "cache", "R1", tool, args_hash, "halt_duplicate", reason)
                    plan = CallPlan(
                        action="cache",
                        rule="R1",
                        enforced=True,
                        decision="halt_duplicate",
                        outcome="success",
                        result=result,
                        trace_payload=_dump_result(entry.result),
                        reason=reason,
                        attempted=attempted,
                        window_summary=self.window_summary(now),
                    )
                    self._write_status(now)
                    return plan
                if would_rule is None:
                    would_rule, would_action = "R1", "cache"
                    would_reason = (
                        f"R1 重复回填（仅观察）：窗口内命中相同工具 {tool} 与参数哈希；"
                        f"文件可能已变化（首次调用时间 {_iso(entry.first_ts)}）"
                    )

        if would_rule is not None:
            self.rule_hits[would_rule] += 1
        return CallPlan(
            action="forward",
            rule=would_rule,
            enforced=False if would_rule is not None else True,
            decision="forward",
            outcome="success",
            reason=would_reason,
            would_action=would_action,
            attempted=attempted,
            window_summary=self.window_summary(now),
        )

    def finish_forward(
        self,
        plan: CallPlan,
        *,
        tool: str,
        args_hash: str,
        result_payload: Mapping[str, Any],
        result: types.CallToolResult,
    ) -> CallPlan:
        """Record the upstream result and return the completed forward plan."""
        now = self._now()
        self._prune(now)
        result_digest = digest_result(dict(result_payload))
        outcome = "error" if result.is_error else "success"
        if self.config.mode != "off":
            if self.config.r1.enabled:
                self._append_window(
                    tool=tool,
                    args_hash=args_hash,
                    result_digest=result_digest,
                    first_ts=now,
                    first_seq=None,
                    now=now,
                    result=result,
                    cacheable=not result.is_error,
                )
            if self.config.r2.enabled:
                self._update_r2_after_result(tool, result_digest, now)
        plan.action = "forward"
        plan.outcome = outcome
        plan.decision = "forward"
        plan.window_summary = self.window_summary(now)
        self.action_counts["forward"] += 1
        self._write_status(now)
        return plan

    def window_summary(self, now: Optional[float] = None) -> Dict[str, Any]:
        """Compact, plaintext-free window/rule summary stored in trace extras."""
        ts = self._now() if now is None else float(now)
        self._prune_deques(ts)
        return {
            "mode": self.config.mode,
            "window_size": len(self._window),
            "window_max": self.config.r1.window_size,
            "ttl_s": self.config.r1.ttl_s,
            "r2_window": self.config.r2.window,
            "r2_consecutive": self._r2_consecutive,
            "r2_tripped": self._r2_tripped,
            "r2_state_hash": self._r2_last_state,
            "r2_explored_tools": len(self._explored_tools),
            "r2_seen_results": len(self._seen_result_digests),
            "r3_minute_calls": self._minute_count(ts),
            "r3_hour_calls": len(self._rate_timestamps),
            "rule_hits": dict(self.rule_hits),
            "action_counts": dict(self.action_counts),
        }

    def status_payload(self, now: Optional[float] = None) -> Dict[str, Any]:
        """Detailed plaintext-free status snapshot for the status viewer."""
        ts = self._now() if now is None else float(now)
        self._prune_deques(ts)
        minute_wait, hour_wait = self._current_waits(ts)
        entries = [
            {
                "seq": entry.seq,
                "first_seq": entry.first_seq,
                "tool": entry.tool,
                "args_hash": entry.args_hash,
                "result_digest": entry.result_digest,
                "first_called_at": _iso(entry.first_ts),
                "last_called_at": _iso(entry.last_ts),
                "age_s": round(max(0.0, ts - entry.first_ts), 3),
                "expires_in_s": round(max(0.0, entry.first_ts + self.config.r1.ttl_s - ts), 3),
            }
            for entry in self._window
        ]
        recent = list(self._recent_events)
        payload: Dict[str, Any] = {
            "schema": GOVERNANCE_STATUS_SCHEMA,
            "generated_at": _iso(ts),
            "mode": self.config.mode,
            "rules": self.config.to_dict()["rules"],
            "rule_hits": dict(self.rule_hits),
            "action_counts": dict(self.action_counts),
            "current_window": {
                "size": len(entries),
                "max_size": self.config.r1.window_size,
                "ttl_s": self.config.r1.ttl_s,
                "entries": entries,
                "r2": {
                    "window": self.config.r2.window,
                    "consecutive_unchanged": self._r2_consecutive,
                    "tripped": self._r2_tripped,
                    "state_hash": self._r2_last_state,
                    "explored_tools": sorted(self._explored_tools),
                    "seen_result_count": len(self._seen_result_digests),
                },
                "r3": {
                    "max_calls_per_minute": self.config.r3.max_calls_per_minute,
                    "max_calls_per_hour": self.config.r3.max_calls_per_hour,
                    "minute_calls": self._minute_count(ts),
                    "hour_calls": len(self._rate_timestamps),
                    "minute_wait_s": minute_wait,
                    "hour_wait_s": hour_wait,
                },
            },
            "recent_interceptions": recent,
            "recent_blocks": [event for event in recent if event.get("action") == "block"],
        }
        if self._r5_status is not None:
            try:
                r5_payload = self._r5_status()
            except Exception:  # noqa: BLE001 - status is an observability aid
                r5_payload = None
            if r5_payload is not None:
                payload["r5"] = r5_payload
        return payload

    # -- internals ----------------------------------------------------------

    def _now(self) -> float:
        return float(self._clock())

    def _prune_deques(self, now: float) -> None:
        ttl = self.config.r1.ttl_s
        if self._window:
            self._window = deque(
                (entry for entry in self._window if now - entry.first_ts <= ttl),
                maxlen=self.config.r1.window_size,
            )
        while self._rate_timestamps and now - self._rate_timestamps[0] >= 3600.0:
            self._rate_timestamps.popleft()

    def _prune(self, now: float) -> None:
        self._prune_deques(now)

    def _lookup_cache(self, tool: str, args_hash: str, now: float) -> Optional[_WindowEntry]:
        for entry in reversed(self._window):
            if entry.tool != tool or entry.args_hash != args_hash:
                continue
            if now - entry.first_ts > self.config.r1.ttl_s:
                continue
            if not entry.cacheable or entry.result is None or entry.result.is_error:
                continue
            return entry
        return None

    def _append_window(
        self,
        *,
        tool: str,
        args_hash: str,
        result_digest: str,
        first_ts: float,
        first_seq: Optional[int],
        now: float,
        result: types.CallToolResult,
        cacheable: bool,
    ) -> _WindowEntry:
        self._entry_seq += 1
        entry = _WindowEntry(
            seq=self._entry_seq,
            first_seq=first_seq if first_seq is not None else self._entry_seq,
            tool=tool,
            args_hash=args_hash,
            result_digest=result_digest,
            first_ts=first_ts,
            last_ts=now,
            cacheable=bool(cacheable),
            result=result.model_copy(deep=True),
        )
        self._window.append(entry)
        return entry

    def _cache_result(self, entry: _WindowEntry, now: float) -> types.CallToolResult:
        cached = entry.result.model_copy(deep=True)
        first_at = _iso(entry.first_ts)
        expires_at = _iso(entry.first_ts + self.config.r1.ttl_s)
        notice = (
            f"[gateway] cache | rule=R1 | action=cache | decision=halt_duplicate | "
            f"cached_from_upstream=false | first_called_at={first_at} | "
            f"cached_from_seq={entry.first_seq} | window_expires_at={expires_at} | "
            f"retry=no | reason=网关命中重复读取（R1）：窗口内已有相同工具和参数的成功结果，"
            f"本次未转发上游，直接回填上次结果。文件可能已变化（可能自首次调用后已发生变化；"
            f"首次调用时间 {first_at}）；如非必要不要重复同一调用，窗口过期后网关会重新转发上游。"
        )
        cached.content = list(cached.content) + [
            types.TextContent(type="text", text=notice)
        ]
        return cached

    def _update_r2_after_result(self, tool: str, result_digest: str, now: float) -> None:
        self._explored_tools.add(tool)
        self._seen_result_digests.add(result_digest)
        state = digest_of(
            {
                "results": sorted(self._seen_result_digests),
                "exploration": {
                    "offered": self.offered_tools,
                    "tried_producers": sorted(self._explored_tools),
                },
            }
        )
        if state == self._r2_last_state:
            self._r2_consecutive += 1
        else:
            self._r2_last_state = state
            self._r2_consecutive = 1
            self._r2_tripped = False
        if self._r2_consecutive >= self.config.r2.window:
            self._r2_tripped = True

    def _minute_count(self, now: float) -> int:
        return sum(1 for ts in self._rate_timestamps if now - ts < 60.0)

    def _budget_breach(self, now: float) -> Tuple[int, Optional[str]]:
        if self.config.mode == "off" or not self.config.r3.enabled:
            return 0, None
        minute_count = self._minute_count(now)
        hour_count = len(self._rate_timestamps)
        minute_reached = minute_count >= self.config.r3.max_calls_per_minute
        hour_reached = hour_count >= self.config.r3.max_calls_per_hour
        if not minute_reached and not hour_reached:
            return 0, None
        wait_minute = 0.0
        wait_hour = 0.0
        if minute_reached:
            recent = [ts for ts in self._rate_timestamps if now - ts < 60.0]
            if recent:
                wait_minute = max(0.0, recent[0] + 60.0 - now)
        if hour_reached:
            if self._rate_timestamps:
                wait_hour = max(0.0, self._rate_timestamps[0] + 3600.0 - now)
        # Ceiling on fractional remaining seconds so wait never undershoots.
        exact = max(
            wait_minute if minute_reached else 0.0,
            wait_hour if hour_reached else 0.0,
        )
        wait_s = max(1, int(exact + 0.999999))
        parts = []
        if minute_reached:
            parts.append(
                f"每分钟调用上限 {self.config.r3.max_calls_per_minute} 次已用完"
                f"（最近 60 秒已调用 {minute_count} 次）"
            )
        if hour_reached:
            parts.append(
                f"每小时调用上限 {self.config.r3.max_calls_per_hour} 次已用完"
                f"（最近 3600 秒已调用 {hour_count} 次）"
            )
        return wait_s, "R3 预算超限：" + "；".join(parts)

    def _current_waits(self, now: float) -> Tuple[int, int]:
        minute_recent = [ts for ts in self._rate_timestamps if now - ts < 60.0]
        minute_wait = 0
        if len(minute_recent) >= self.config.r3.max_calls_per_minute and minute_recent:
            minute_wait = max(1, int(minute_recent[0] + 60.0 - now + 0.999999))
        hour_wait = 0
        if len(self._rate_timestamps) >= self.config.r3.max_calls_per_hour and self._rate_timestamps:
            hour_wait = max(1, int(self._rate_timestamps[0] + 3600.0 - now + 0.999999))
        return minute_wait, hour_wait

    def _add_event(
        self,
        now: float,
        action: str,
        rule: str,
        tool: str,
        args_hash: str,
        decision: str,
        reason: str,
    ) -> None:
        self._recent_events.append(
            {
                "time": _iso(now),
                "action": action,
                "rule": rule,
                "tool": tool,
                "args_hash": args_hash,
                "decision": decision,
                "reason": reason,
            }
        )

    def _write_status(self, now: float) -> None:
        if self.status_file is None:
            return
        try:
            self.status_file.parent.mkdir(parents=True, exist_ok=True)
            temp = self.status_file.with_name(self.status_file.name + ".tmp")
            temp.write_text(
                json.dumps(self.status_payload(now), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            os.replace(temp, self.status_file)
        except OSError:
            # Status is an observability aid; trace recording remains the
            # fail-closed path and is handled by the caller.
            pass
