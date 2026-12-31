#!/usr/bin/env python3
"""View D2.2 governance status: R1/R2/R3 rule hits + R5 write approvals.

Default status file is written by the running proxy as
``traces/d1-proxy/governance-status.json``.  If it is missing, the script can
fall back to summarizing the newest ``traces/d1-proxy/proxy-*.jsonl`` trace.
For R5 the approval queue (``r5-approvals.sqlite3``) is queried live when it
exists, so pending approvals and write counts are current even between proxy
calls.  No token or payload plaintext is read or printed (R5 summaries hold
path + length + content hash only, never content bodies).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_STATUS_FILE = Path("traces/d1-proxy/governance-status.json")
DEFAULT_TRACE_DIR = Path("traces/d1-proxy")
CST = timezone(timedelta(hours=8))


def _iso(ts: float) -> str:
    return (
        datetime.fromtimestamp(float(ts), timezone.utc)
        .astimezone(CST)
        .isoformat(timespec="seconds")
    )


def _latest_trace(trace_dir: Path) -> Optional[Path]:
    traces = sorted(trace_dir.glob("proxy-*.jsonl"), key=lambda p: p.stat().st_mtime)
    return traces[-1] if traces else None


def _status_from_trace(trace_file: Path) -> Dict[str, Any]:
    rule_hits = {"R1": 0, "R2": 0, "R3": 0}
    action_counts = {"forward": 0, "cache": 0, "block": 0}
    recent: List[Dict[str, Any]] = []
    rules: Dict[str, Any] = {}
    mode = "unknown"
    total = 0
    for line in trace_file.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        total += 1
        mode = str(record.get("rules_version", mode))
        for key, value in (record.get("window_summary") or {}).items():
            if key == "mode":
                mode = str(value)
            if key == "rule_hits" and isinstance(value, dict):
                rule_hits = {k: int(value.get(k, 0)) for k in ("R1", "R2", "R3")}
            if key == "action_counts" and isinstance(value, dict):
                action_counts = {k: int(value.get(k, 0)) for k in ("forward", "cache", "block")}
            if key == "r2_window":
                rules.setdefault("R2", {})["window"] = value
            if key == "window_max":
                rules.setdefault("R1", {})["window_size"] = value
            if key == "ttl_s":
                rules.setdefault("R1", {})["ttl_s"] = value
        action = record.get("action", "forward")
        rule = record.get("rule")
        if action in {"cache", "block", "await_approval", "deny"}:
            event = {
                "time": record.get("ts", ""),
                "action": action,
                "rule": rule,
                "tool": record.get("chosen", ""),
                "args_hash": record.get("args_hash", ""),
                "decision": record.get("decision", ""),
                "reason": "(from trace; start proxy to populate status snapshot)",
            }
            recent.append(event)
    return {
        "schema": "d2-governance-status-v1 (derived from trace)",
        "generated_at": "",
        "source_trace": str(trace_file),
        "trace_records": total,
        "mode": mode,
        "rules": rules,
        "rule_hits": rule_hits,
        "action_counts": action_counts,
        "current_window": {},
        "recent_interceptions": recent[-20:],
        "recent_blocks": [e for e in recent[-20:] if e.get("action") == "block"],
    }


# ---------------------------------------------------------------------------
# R5 live view (approval queue is the source of truth for pending decisions)
# ---------------------------------------------------------------------------


def _live_r5(db_path: Path, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Read pending approvals and lifecycle counts straight from the store."""
    if not db_path.exists():
        return None
    now = time.time() if now is None else now
    try:
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return None
    try:
        counts = {"pending": 0, "approved": 0, "denied": 0, "consumed": 0, "expired": 0}
        for row in conn.execute("SELECT status, COUNT(*) AS n FROM approvals GROUP BY status"):
            counts[str(row["status"])] = int(row["n"])
        counts["total"] = sum(counts.values())
        pending: List[Dict[str, Any]] = []
        for row in conn.execute(
            "SELECT * FROM approvals WHERE status = 'pending' ORDER BY created_at ASC"
        ):
            summary = json.loads(row["summary_json"] or "{}")
            pending.append(
                {
                    "approval_id": row["approval_id"],
                    "tool": row["tool"],
                    "tier": row["tier"],
                    "args_hash": row["args_hash"],
                    "summary": summary,
                    "created_at": _iso(row["created_at"]),
                    "expires_at": _iso(row["expires_at"]),
                    "expires_in_s": round(max(0.0, float(row["expires_at"]) - now), 1),
                    "expired": bool(float(row["expires_at"]) <= now),
                    "resend_count": int(row["resend_count"] or 0),
                }
            )
        approved: List[Dict[str, Any]] = []
        for row in conn.execute(
            "SELECT * FROM approvals WHERE status = 'approved' ORDER BY created_at ASC"
        ):
            approved.append(
                {
                    "approval_id": row["approval_id"],
                    "tool": row["tool"],
                    "tier": row["tier"],
                    "args_hash": row["args_hash"],
                    "summary": json.loads(row["summary_json"] or "{}"),
                    "approved_at": _iso(row["decided_at"]) if row["decided_at"] else "",
                    "approval_expires_at": (
                        _iso(row["approval_expires_at"]) if row["approval_expires_at"] else ""
                    ),
                    "expires_in_s": (
                        round(max(0.0, float(row["approval_expires_at"]) - now), 1)
                        if row["approval_expires_at"]
                        else 0.0
                    ),
                }
            )
        return {"counts": counts, "pending": pending, "approved_awaiting_resend": approved}
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _render_r5(status: Dict[str, Any], r5: Dict[str, Any], live: Optional[Dict[str, Any]]) -> List[str]:
    lines: List[str] = []
    counts = (live or {}).get("counts") or r5.get("counts") or {}
    pending = (live or {}).get("pending") if live is not None else r5.get("pending")
    pending = pending or []
    approved = (live or {}).get("approved_awaiting_resend") or r5.get("approved_awaiting_resend") or []
    write_calls = r5.get("write_calls") or {}

    lines.append(
        "R5 写治理: enabled={} mode={} | 审批队列计数: pending={} approved={} denied={} consumed={} expired={} total={}".format(
            r5.get("enabled"),
            r5.get("mode", status.get("mode", "?")),
            counts.get("pending", 0),
            counts.get("approved", 0),
            counts.get("denied", 0),
            counts.get("consumed", 0),
            counts.get("expired", 0),
            counts.get("total", 0),
        )
    )
    if write_calls:
        lines.append(
            "写调用计数: executed={} pending_new={} pending_resent={} denied_policy={} denied_local={} "
            "queue_full={} expired={} low_risk_allow={} would={}".format(
                write_calls.get("executed", 0),
                write_calls.get("pending", 0),
                write_calls.get("pending_resent", 0),
                write_calls.get("denied_policy", 0),
                write_calls.get("denied_local", 0),
                write_calls.get("queue_full", 0),
                write_calls.get("expired", 0),
                write_calls.get("policy_allow_forward", 0),
                write_calls.get("would", 0),
            )
        )
    table = r5.get("policy_table") or []
    if table:
        lines.append("写工具分级表（生效值）:")
        for item in table:
            lines.append(
                "  {:<17} tier={:<6} default={:<7} action={:<7} requires_confirmation={}".format(
                    str(item.get("tool", "")),
                    str(item.get("tier", "")),
                    str(item.get("default_action", "")),
                    str(item.get("action", "")),
                    item.get("requires_confirmation"),
                )
            )
    lines.append(f"待审批 ({len(pending)} 条):")
    if not pending:
        lines.append("  (无)")
    for item in pending:
        summary = item.get("summary") or {}
        parts = []
        if "path" in summary:
            parts.append(f"path={summary.get('path')}")
        if "source" in summary or "destination" in summary:
            parts.append(f"source={summary.get('source')}")
            parts.append(f"destination={summary.get('destination')}")
        if "content_len" in summary:
            parts.append(f"content_len={summary.get('content_len')}")
            parts.append(f"content_sha256={str(summary.get('content_sha256', ''))[:16]}")
        if "edits_count" in summary:
            parts.append(f"edits_count={summary.get('edits_count')}")
        lines.append(
            "  {} tool={} tier={} 创建={} 过期={} 剩余={}s 重发={} 摘要: {}".format(
                item.get("approval_id", ""),
                item.get("tool", ""),
                item.get("tier", ""),
                item.get("created_at", ""),
                item.get("expires_at", ""),
                item.get("expires_in_s", 0),
                item.get("resend_count", 0),
                " | ".join(parts) if parts else "(无摘要)",
            )
        )
    if approved:
        lines.append(f"已批准待重发 ({len(approved)} 条，一次性凭据):")
        for item in approved:
            lines.append(
                "  {} tool={} approved_at={} approval_expires_at={} 剩余={}s".format(
                    item.get("approval_id", ""),
                    item.get("tool", ""),
                    item.get("approved_at", ""),
                    item.get("approval_expires_at", ""),
                    item.get("expires_in_s", 0),
                )
            )
    if r5.get("chain_file"):
        lines.append(
            "审批链: {} (records={}) | 审批库: {} | 生效分级表: {}".format(
                r5.get("chain_file"),
                r5.get("chain_records", 0),
                r5.get("approval_db", ""),
                r5.get("policy_file", ""),
            )
        )
    recent = r5.get("recent_events") or []
    if recent:
        lines.append("最近 R5 事件:")
        for event in recent[-12:]:
            lines.append(
                "  [{}] event={} source={} tool={} tier={} args_hash={} approval_id={} {}".format(
                    event.get("time", ""),
                    event.get("event", ""),
                    event.get("source", ""),
                    event.get("tool", ""),
                    event.get("tier", ""),
                    str(event.get("args_hash", ""))[:12],
                    event.get("approval_id") or "-",
                    f"outcome={event.get('outcome')}" if event.get("outcome") else "",
                ).rstrip()
            )
    return lines


def render_status(status: Dict[str, Any], live_r5: Optional[Dict[str, Any]] = None) -> str:
    lines: List[str] = []
    lines.append(
        f"D2.2 治理状态  mode={status.get('mode', '?')}  generated_at={status.get('generated_at', '')}"
    )
    hits = status.get("rule_hits") or {}
    actions = status.get("action_counts") or {}
    lines.append(
        "规则命中计数: R1={} R2={} R3={} | 动作计数: forward={} cache={} block={}".format(
            hits.get("R1", 0),
            hits.get("R2", 0),
            hits.get("R3", 0),
            actions.get("forward", 0),
            actions.get("cache", 0),
            actions.get("block", 0),
        )
    )
    window = status.get("current_window") or {}
    if window:
        lines.append(
            "当前窗口: {}/{} 条，TTL={}s".format(
                window.get("size", 0),
                window.get("max_size", 0),
                window.get("ttl_s", 0),
            )
        )
        entries = window.get("entries") or []
        if entries:
            for entry in entries:
                lines.append(
                    "  #{} tool={} args_hash={} result_digest={} first={} expires_in={}s".format(
                        entry.get("seq"),
                        entry.get("tool"),
                        str(entry.get("args_hash", ""))[:12],
                        str(entry.get("result_digest", ""))[:12],
                        entry.get("first_called_at"),
                        entry.get("expires_in_s"),
                    )
                )
        else:
            lines.append("  (窗口为空)")
        r2 = window.get("r2") or {}
        r3 = window.get("r3") or {}
        lines.append(
            "  R2: 连续无变化={} 阈值={} tripped={} state_hash={}".format(
                r2.get("consecutive_unchanged", 0),
                r2.get("window", 0),
                r2.get("tripped", False),
                str(r2.get("state_hash") or "")[:12],
            )
        )
        lines.append(
            "  R3: 最近60秒={}/{}次 最近3600秒={}/{}次 等待(分/时)={}s/{}s".format(
                r3.get("minute_calls", 0),
                r3.get("max_calls_per_minute", 0),
                r3.get("hour_calls", 0),
                r3.get("max_calls_per_hour", 0),
                r3.get("minute_wait_s", 0),
                r3.get("hour_wait_s", 0),
            )
        )
    else:
        lines.append("当前窗口: 无法从状态文件读取（可能服务尚未启动或使用了 trace 回退）")
    recent = status.get("recent_interceptions") or []
    lines.append(f"最近拦截/回填 ({len(recent)} 条):")
    if not recent:
        lines.append("  (无)")
    else:
        for event in recent:
            lines.append(
                "  [{}] action={} rule={} tool={} args_hash={} decision={} reason={}".format(
                    event.get("time", ""),
                    event.get("action", ""),
                    event.get("rule", ""),
                    event.get("tool", ""),
                    str(event.get("args_hash", ""))[:12],
                    event.get("decision", ""),
                    event.get("reason", ""),
                )
            )
    r5 = status.get("r5")
    if isinstance(r5, dict):
        lines.extend(_render_r5(status, r5, live_r5))
    else:
        lines.append("R5 写治理: 状态快照中没有 r5 段（代理可能以 D2.1 旧版或 R5 关闭启动）")
    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="查看 D2.2 治理状态（R1/R2/R3 规则命中与窗口、R5 待审批与写操作计数）"
    )
    parser.add_argument(
        "--status-file",
        type=Path,
        default=DEFAULT_STATUS_FILE,
        help="治理状态快照路径（默认 traces/d1-proxy/governance-status.json）",
    )
    parser.add_argument(
        "--trace-dir",
        type=Path,
        default=DEFAULT_TRACE_DIR,
        help="状态文件缺失时回退读取最新 trace 的目录（默认 traces/d1-proxy）",
    )
    parser.add_argument(
        "--approval-db",
        type=Path,
        default=None,
        help="可选：直接指定 R5 审批库路径做实时查询（默认用状态快照里的 r5.approval_db）",
    )
    parser.add_argument("--json", action="store_true", help="输出原始 JSON")
    args = parser.parse_args(argv)

    status: Optional[Dict[str, Any]] = None
    if args.status_file.exists():
        try:
            status = json.loads(args.status_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"读取状态文件失败: {exc}")
    if status is None:
        trace_file = _latest_trace(args.trace_dir)
        if trace_file is None:
            print(f"未找到状态文件 {args.status_file}，也未找到 trace {args.trace_dir}/proxy-*.jsonl")
            return 1
        status = _status_from_trace(trace_file)
    live_r5: Optional[Dict[str, Any]] = None
    db_path = args.approval_db
    if db_path is None and isinstance(status.get("r5"), dict):
        candidate = status["r5"].get("approval_db")
        if candidate:
            db_path = Path(candidate)
    if db_path is not None:
        live_r5 = _live_r5(db_path)
    if args.json:
        payload = dict(status)
        if live_r5 is not None:
            payload["r5_live"] = live_r5
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render_status(status, live_r5), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
