#!/usr/bin/env python3
"""View D2.1 governance status: rule hits, current window, recent interceptions.

Default status file is written by the running proxy as
``traces/d1-proxy/governance-status.json``.  If it is missing, the script can
fall back to summarizing the newest ``traces/d1-proxy/proxy-*.jsonl`` trace.
No token or payload plaintext is read or printed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_STATUS_FILE = Path("traces/d1-proxy/governance-status.json")
DEFAULT_TRACE_DIR = Path("traces/d1-proxy")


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
        if action in action_counts:
            # action_counts in trace is cumulative snapshot, so trust the
            # last record's snapshot instead of incrementing twice.
            pass
        rule = record.get("rule")
        if rule in rule_hits and record.get("stop_check", {}).get("hit"):
            # rule_hits is cumulative too; keep snapshot value.
            pass
        if action in {"cache", "block"}:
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


def render_status(status: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append(f"D2.1 治理状态  mode={status.get('mode', '?')}  generated_at={status.get('generated_at', '')}")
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
    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="查看 D2.1 治理状态（规则命中、当前窗口、最近拦截）")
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
    if args.json:
        print(json.dumps(status, ensure_ascii=False, indent=2))
    else:
        print(render_status(status), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
