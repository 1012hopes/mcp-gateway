"""D5 local interactive console for the MCP Gateway (127.0.0.1 only).

The console is a **separate** loopback HTTP server used by the operator on
this machine.  It is not mounted on the MCP endpoint and exposes no MCP tools:
Doubao (or any MCP client) cannot approve or deny anything through it.

Security model
--------------
* bind address is hard-coded to ``127.0.0.1`` (never ``0.0.0.0``);
* every request must carry the console's per-process random token in
  ``X-Console-Token`` (or ``Authorization: Bearer``); the token is generated
  at startup, embedded only in the HTML page served to the local browser and
  is never printed, logged or placed in a URL;
* the ``Host`` header must be ``127.0.0.1:<port>`` / ``localhost:<port>``
  (DNS-rebinding guard); every ``POST`` must carry a matching ``Origin`` and a
  JSON content type (CSRF guard; cross-site pages cannot read the token nor
  send custom headers without a preflight that this server rejects);
* responses never contain the proxy token value; file contents appear only in
  the bounded preview of a *pending* approval card (served from the user-local
  preview directory written by :mod:`gateway.write_governance`, never from
  trace/chain/sqlite evidence).

Data sources (all real, same as ``mcpctl status``): ``d4-daily-counts.json``,
``governance-status.json``, the R5 SQLite approval queue, proxy trace files,
``r5-approval-chain.jsonl`` and hash-chain verification.
"""
from __future__ import annotations

import argparse
import contextlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import statistics
import threading
import time
import webbrowser
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from . import ctl
from .client_tag import client_label, normalize_client
from .daily_metrics import COUNTER_FIELDS, daily_rows, load_daily, mark_false_positive
from .trace.verify import verify_path
from .write_governance import (
    WritePolicy,
    format_summary_line,
    preview_file_path,
    preview_root_for,
)

CONSOLE_HOST = "127.0.0.1"
CONSOLE_PORT = 8766
CONSOLE_SCHEMA = "d5-console-v1"
STATE_SCHEMA = "d5-console-state-v1"
UI_FILE = Path(__file__).with_name("console_ui.html")
MAX_TRACE_ROWS = 120
MAX_PROXY_FILES = 8
MAX_PROXY_RECORDS = 240
MAX_BODY_BYTES = 64 * 1024

CST = timezone(timedelta(hours=8))
TIER_LABELS = {"low": "低风险", "medium": "中风险", "high": "高风险", "unknown": "未分级"}
WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")

WHY_BY_TOOL = {
    "write_file": "新建/覆盖写文件会改动磁盘内容，确认内容无误再放行",
    "append_file": "在文件尾部追加内容会改动文件，确认内容无误再放行",
    "edit_file": "修改已有文件的一段内容，确认替换没改对地方再放行",
    "move_file": "移动/改名会让文件从原路径消失，确认源和目标路径再放行",
    "copy_file": "复制会用已有文件覆盖目标路径，确认源和目标路径再放行",
    "create_directory": "只在允许目录内新建空目录，不写入文件内容",
    "delete_file": "不可逆删除文件，默认拒绝，没有批准入口",
    "delete_directory": "不可逆删除目录，默认拒绝，没有批准入口",
}

REASON_SECRET = (
    "路径命中密钥拒绝清单（.env / *.key / token 文件），在转发上游前拒绝，"
    "文件内容没有被读取但也没有发给云端模型。"
)
REASON_R1 = (
    "与窗口内上次相同参数的读取重复，直接回填缓存结果，省一次上游调用；"
    "文件若已变化需等 TTL 过期或换参数。"
)
REASON_R2 = (
    "窗口内重复同类调用且没有带来新信息，判定为无进展循环，判停拦截，避免空转烧预算。"
)
REASON_R5_PENDING = (
    "写操作进入 R5 本机带外审批队列：你批准且发起客户端原样重发同一参数（哈希一致）后才转发上游；"
    "批准一次一用，过期作废。"
)
REASON_R5_DENIED = "写操作被 R5 写治理拒绝，未转发上游，文件未改动。"
REASON_R5_FORWARD = (
    "发起客户端重发的参数哈希与批准凭据一致，放行转发上游，写操作落盘完成，凭据随即作废（一次性）。"
)
REASON_R5_ALLOW = "低风险写工具按策略直接放行，同时写入审批链 executed 记录。"
REASON_FORWARD = "只读或低风险操作，未命中拦截规则，正常转发上游 {upstream}。"
REASON_APPROVED = (
    "你已批准该写操作，凭据绑定精确参数哈希、一次一用；发起客户端原样重发且哈希一致才放行执行。"
)
REASON_DENIED_LOCAL = "你拒绝了该写操作，网关未转发上游，文件未改动，发起客户端会收到拒绝回执。"
REASON_EXPIRED = "审批在有效期内无人处理，编号自动作废；若再发同一写操作会生成新编号重新等你确认。"

APPROVAL_ID_RE = re.compile(r"^apr-[0-9a-f]{6,32}$")
EVENT_ID_RE = re.compile(r"^evt-[0-9a-f]{12}$")


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def _short_hash(value: str, head: int = 8, tail: int = 4) -> str:
    text = str(value or "")
    if len(text) <= head + tail + 1:
        return text
    return f"{text[:head]}…{text[-tail:]}"


def _fmt_time(epoch: Optional[float], *, with_seconds: bool = True) -> str:
    if epoch is None:
        return "—"
    try:
        dt = datetime.fromtimestamp(float(epoch)).astimezone()
    except (OverflowError, OSError, ValueError):
        return "—"
    return dt.strftime("%H:%M:%S" if with_seconds else "%H:%M")


def _iso_local(epoch: float) -> str:
    return datetime.fromtimestamp(float(epoch)).astimezone().isoformat(timespec="seconds")


def _parse_iso_epoch(value: Any) -> Optional[float]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip()).timestamp()
    except ValueError:
        return None


def _base_name(path: str) -> str:
    text = str(path or "")
    cut = max(text.rfind("\\"), text.rfind("/"))
    return text[cut + 1 :] if cut >= 0 else text


def _split_path(path: str) -> Tuple[str, str]:
    text = str(path or "")
    cut = max(text.rfind("\\"), text.rfind("/"))
    if cut < 0:
        return "", text
    return text[: cut + 1], text[cut + 1 :]


def _bare_tool(tool: Any) -> str:
    return str(tool or "").split(".")[-1]


def _tier_label(tier: Any) -> str:
    key = str(tier or "unknown")
    return TIER_LABELS.get(key, key)


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _load_json_dict(path: Path) -> Dict[str, Any]:
    data = ctl._read_json(path)
    return data if isinstance(data, dict) else {}


# ---------------------------------------------------------------------------
# reading evidence (daily / approvals / traces / chains)
# ---------------------------------------------------------------------------


def _read_proxy_records(trace_dir: Path) -> List[Dict[str, Any]]:
    """Read the newest proxy trace files; returns records with file metadata."""
    try:
        files = sorted(
            trace_dir.glob("proxy-*.jsonl"), key=lambda p: (p.stat().st_mtime_ns, p.name)
        )
    except OSError:
        return []
    selected = files[-MAX_PROXY_FILES:]
    collected: List[Dict[str, Any]] = []
    for path in selected:
        try:
            mtime = path.stat().st_mtime
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        records: List[Dict[str, Any]] = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                records.append(rec)
        for rec in records:
            seq = _int(rec.get("seq"), 0)
            collected.append(
                {
                    "record": rec,
                    "file": path.name,
                    "mtime": mtime,
                    "seq": seq,
                    "run_id": str(rec.get("run_id") or ""),
                }
            )
    collected.sort(key=lambda item: (item["mtime"], item["seq"]))
    return collected[-MAX_PROXY_RECORDS:]


def _read_chain_events(chain_file: Path) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    try:
        lines = chain_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return events
    for index, line in enumerate(lines):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        event = obj.get("r5_event")
        if not isinstance(event, dict):
            continue
        at_epoch = event.get("at_epoch")
        if at_epoch is None:
            at_epoch = _parse_iso_epoch(event.get("at"))
        events.append(
            {
                "index": index,
                "record": obj,
                "event": event,
                "event_name": str(event.get("event") or ""),
                "approval_id": str(event.get("approval_id") or ""),
                "at_epoch": float(at_epoch) if at_epoch is not None else None,
            }
        )
    return events


def _read_approval_rows(db_path: Path) -> List[Dict[str, Any]]:
    if not db_path.exists():
        return []
    try:
        conn = sqlite3.connect(str(db_path), timeout=2.0)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return []
    try:
        rows: List[Dict[str, Any]] = []
        for row in conn.execute("SELECT * FROM approvals ORDER BY created_at ASC"):
            item = dict(row)
            try:
                summary = json.loads(item.get("summary_json") or "{}")
            except (TypeError, json.JSONDecodeError):
                summary = {}
            item["summary"] = summary if isinstance(summary, dict) else {}
            rows.append(item)
        return rows
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def _read_preview(preview_root: Path, approval_id: str) -> Optional[Dict[str, Any]]:
    path = preview_file_path(preview_root, approval_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("approval_id") != approval_id:
        return None
    if data.get("schema") != "d5-approval-preview-v1":
        return None
    kind = data.get("kind")
    if kind == "text":
        return {
            "kind": "text",
            "label": str(data.get("label") or "写入内容"),
            "text": str(data.get("text") or ""),
            "truncated": bool(data.get("truncated")),
            "total_chars": _int(data.get("total_chars"), len(str(data.get("text") or ""))),
        }
    if kind == "edits":
        edits = []
        for item in data.get("edits") or []:
            if isinstance(item, dict):
                edits.append(
                    {
                        "old": str(item.get("old") or ""),
                        "new": str(item.get("new") or ""),
                        "old_truncated": bool(item.get("old_truncated")),
                        "new_truncated": bool(item.get("new_truncated")),
                    }
                )
        return {
            "kind": "edits",
            "label": str(data.get("label") or "替换内容"),
            "edits": edits,
            "edits_total": _int(data.get("edits_total"), len(edits)),
            "truncated": bool(data.get("truncated")),
        }
    if kind == "paths":
        return {
            "kind": "paths",
            "label": str(data.get("label") or ""),
            "source": data.get("source"),
            "destination": data.get("destination"),
        }
    return None


# ---------------------------------------------------------------------------
# trace row derivation
# ---------------------------------------------------------------------------


def _success_desc(tool: str, source: Optional[str], path: str) -> str:
    bare = _bare_tool(tool)
    base = _base_name(path)
    if source == "approval":
        return f"批准→执行成功 {base}".strip()
    if source == "policy_allow":
        return f"低风险写放行 {base}".strip()
    mapping = {
        "read_text_file": "读取成功",
        "read_file": "读取成功",
        "read_media_file": "读取成功",
        "read_multiple_files": "批量读取成功",
        "list_directory": "列目录成功",
        "list_directory_with_sizes": "列目录成功",
        "directory_tree": "目录树成功",
        "search_files": "搜索成功",
        "get_file_info": "文件信息成功",
        "list_allowed_directories": "允许目录查询成功",
    }
    return mapping.get(bare, "转发成功")


def _secret_desc(tool: str) -> str:
    bare = _bare_tool(tool)
    if bare.startswith("read_"):
        return "密钥文件，拒绝读取"
    if bare in {"write_file", "append_file", "edit_file", "move_file", "copy_file", "create_directory"}:
        return "密钥路径，拒绝写入"
    return "密钥路径，拒绝访问"


def _proxy_row(
    meta: Mapping[str, Any],
    *,
    observed_epoch: Optional[float],
    history_epoch: Optional[float] = None,
    approval_paths: Mapping[str, Mapping[str, Any]],
    interception_events: set,
    fp_marked: set,
    r3_max_minute: int,
) -> Dict[str, Any]:
    rec = meta["record"]
    action = str(rec.get("action") or "")
    decision = str(rec.get("decision") or "")
    rule = rec.get("rule")
    rule = str(rule) if rule else None
    r5_raw = rec.get("r5")
    r5: Dict[str, Any] = r5_raw if isinstance(r5_raw, dict) else {}
    tool = str(rec.get("chosen") or rec.get("upstream_tool") or "")
    bare = _bare_tool(tool)
    outcome = str(rec.get("outcome") or ("success" if action in {"forward", "cache"} else "error"))
    args_hash = str(rec.get("args_hash") or r5.get("args_hash") or "")
    latency = rec.get("latency_ms")
    try:
        latency_val: Optional[int] = int(latency) if latency is not None else None
    except (TypeError, ValueError):
        latency_val = None
    upstream = str(rec.get("upstream") or tool.split(".")[0] or "upstream")
    approval_id = str(r5.get("approval_id") or "")
    path_info = approval_paths.get(approval_id) or {}
    path = str(path_info.get("path") or "")
    window = rec.get("window_summary") if isinstance(rec.get("window_summary"), dict) else {}
    tier = str(r5.get("tier") or "")
    source = str(r5.get("source") or "")
    client = normalize_client(rec.get("client") or r5.get("client"))

    act = "forward"
    rule_label: Optional[str] = rule
    desc = ""
    reason = ""
    result = ""
    if action == "cache":
        act = "cache"
        rule_label = "R1"
        desc = "重复列目录，回填缓存" if bare.startswith("list_") else "重复读取，回填上次结果"
        reason = REASON_R1
        result = "命中 R1 缓存，未调用上游"
    elif action in {"block", "deny"}:
        act = "block"
        if rule == "SECRET":
            rule_label = "密钥"
            desc = _secret_desc(tool)
            reason = REASON_SECRET
            result = "密钥保护拒绝，未转发上游"
        elif rule == "R2":
            rule_label = "R2"
            desc = "连续无进展，判停拦截"
            reason = REASON_R2
            result = "命中 R2 判停，未转发上游"
        elif rule == "R3":
            rule_label = "R3"
            desc = "超出调用预算，拦截"
            minute_calls = window.get("r3_minute_calls")
            if minute_calls is not None and r3_max_minute:
                reason = (
                    f"超过本分钟调用预算（{minute_calls}/{r3_max_minute}），"
                    "拦截以防失控刷量，下一分钟自动恢复。"
                )
            else:
                reason = "超过本分钟调用预算，拦截以防失控刷量，下一分钟自动恢复。"
            result = "命中 R3 预算，未转发上游"
        elif rule == "R5":
            rule_label = "R5"
            if decision == "halt_write_denied":
                if source == "policy_deny":
                    desc = "高风险删除，默认拒绝" if tier == "high" else "策略拒绝写操作"
                elif source == "local_denied":
                    desc = "已拒绝，重发仍被拒"
                else:
                    desc = "写操作被拒绝"
                reason = str(r5.get("reason") or REASON_R5_DENIED)
                result = "写治理拒绝，未转发上游"
            elif decision == "halt_write_queue_full":
                desc = "待审批队列已满，拒绝"
                reason = str(r5.get("reason") or "待审批队列已满，本次写操作被拒绝，未生成审批编号。")
                result = "队列已满，未转发上游"
            else:
                desc = "写操作被拒绝"
                reason = str(r5.get("reason") or REASON_R5_DENIED)
                result = "写治理拒绝，未转发上游"
        else:
            rule_label = rule or "规则"
            desc = "命中治理规则，拦截"
            reason = "命中治理规则，在转发上游前拦截。"
            result = "已拦截，未转发上游"
    elif action == "await_approval":
        act = "approval"
        rule_label = "R5"
        suffix = "（重发）" if source == "pending_resend" else ""
        desc = f"待审批 {approval_id}{suffix}" if approval_id else "待审批"
        reason = REASON_R5_PENDING + (f" 本次调用属{_tier_label(tier)}（tier={tier}）。" if tier else "")
        if r5.get("expires_at"):
            reason += f" 请求有效期至 {r5.get('expires_at')}。"
        result = "已进入审批队列，未转发上游"
    elif action == "forward":
        act = "forward"
        if rule == "R5":
            rule_label = "R5"
            if source == "approval":
                if outcome == "error":
                    desc = f"批准→执行失败 {_base_name(path)}".strip()
                    result = "执行失败（上游返回错误）"
                else:
                    desc = _success_desc(tool, "approval", path)
                    result = f"执行成功 · {path}" if path else "执行成功"
                reason = REASON_R5_FORWARD
                if path:
                    reason = reason.replace("写操作落盘完成", f"写操作落盘完成（{path}）")
            elif source == "policy_allow":
                if outcome == "error":
                    desc = f"低风险写放行失败 {_base_name(path)}".strip()
                    result = "执行失败（上游返回错误）"
                else:
                    desc = _success_desc(tool, "policy_allow", path)
                    result = f"执行成功 · {path}" if path else "执行成功"
                reason = REASON_R5_ALLOW
            else:
                desc = "写操作放行"
                reason = "R5 写操作放行。"
                result = "转发成功" if outcome != "error" else "转发失败（上游返回错误）"
        elif rule and rec.get("enforced") is False:
            rule_label = rule
            desc = f"仅观察：命中 {rule}，未拦截"
            reason = "observe-only 模式：规则命中只记录不拦截，本次调用已转发上游。"
            result = "仅观察，已转发上游"
        else:
            rule_label = None
            if outcome == "error":
                desc = "上游返回错误"
                result = "转发失败（上游返回错误）"
            else:
                desc = _success_desc(tool, None, path)
                result = "转发成功"
            reason = REASON_FORWARD.format(upstream=upstream)
    else:
        act = "block" if action in {"block", "deny"} else "forward"
        desc = decision or action or "未知动作"
        reason = "轨迹记录的动作类型不在已知集合内，按原始 decision 展示。"
        result = decision or action or ""

    event_id = rec.get("event_id") if isinstance(rec.get("event_id"), str) else None
    markable = bool(event_id and event_id in interception_events)
    marked = bool(event_id and event_id in fp_marked)
    if observed_epoch is not None:
        sort_epoch = observed_epoch
    elif history_epoch is not None:
        # Rows that predate the console keep the ordering they had when the
        # console first saw them; later appends update the shared file mtime
        # and must not float old "#seq" rows above newly observed calls.
        sort_epoch = history_epoch
    else:
        sort_epoch = float(meta["mtime"]) + (meta["seq"] % 100000) * 1e-6
    time_label = _fmt_time(observed_epoch) if observed_epoch is not None else f"#{meta['seq']}"
    key = f"px:{meta['run_id']}:{meta['seq']}"
    return {
        "key": key,
        "source": "trace",
        "time_label": time_label,
        "sort_epoch": sort_epoch,
        "act": act,
        "act_label": {"forward": "转发", "cache": "缓存", "block": "拦截", "approval": "审批"}[act],
        "tool": tool,
        "rule": rule_label,
        "desc": desc,
        "latency_ms": latency_val,
        "latency_label": f"{latency_val} ms" if latency_val is not None else "—",
        "decision": decision,
        "state": str(rec.get("state") or ""),
        "args_hash": args_hash,
        "reason": reason,
        "result": result,
        "event_id": event_id,
        "markable": markable and act in {"cache", "block"},
        "marked_fp": marked,
        "approval_id": approval_id or None,
        "client": client,
        "client_label": client_label(client),
    }


def _chain_row(
    item: Mapping[str, Any],
    *,
    approval_paths: Mapping[str, Mapping[str, Any]],
) -> Optional[Dict[str, Any]]:
    ev = item["event"]
    name = item["event_name"]
    aid = item["approval_id"]
    source = str(ev.get("source") or "")
    tool = str(ev.get("tool") or item["record"].get("chosen") or "")
    args_hash = str(ev.get("args_hash") or item["record"].get("args_hash") or "")
    at_epoch = item.get("at_epoch")
    at_label = _fmt_time(at_epoch)
    sort_epoch = float(at_epoch) if at_epoch is not None else float(item["index"])
    path_info = approval_paths.get(aid) or {}
    path = str(path_info.get("path") or "")
    decision = str(item["record"].get("decision") or "")
    state = str(item["record"].get("state") or "")
    client = normalize_client(
        item["record"].get("client") or ev.get("client")
    )
    base = {
        "key": f"ch:{name}:{aid}:{item['index']}",
        "source": "chain",
        "time_label": at_label,
        "sort_epoch": sort_epoch,
        "tool": tool,
        "rule": "R5",
        "latency_ms": None,
        "latency_label": "—",
        "decision": decision,
        "state": state,
        "args_hash": args_hash,
        "event_id": None,
        "markable": False,
        "marked_fp": False,
        "approval_id": aid or None,
        "client": client,
        "client_label": client_label(client),
    }
    if name == "approved":
        return {
            **base,
            "act": "approval",
            "act_label": "审批",
            "desc": f"已批准 {aid}，等待原客户端重发",
            "reason": REASON_APPROVED,
            "result": "已批准，未执行（等重发）",
        }
    if name == "denied" and source == "local_cli":
        return {
            **base,
            "act": "approval",
            "act_label": "审批",
            "desc": f"已拒绝 {aid}",
            "reason": REASON_DENIED_LOCAL,
            "result": "已拒绝 · 文件未改动",
        }
    if name == "expired":
        return {
            **base,
            "act": "approval",
            "act_label": "审批",
            "desc": f"审批过期 {aid}",
            "reason": REASON_EXPIRED,
            "result": "已过期 · 未执行",
        }
    if name == "pending":
        return {
            **base,
            "act": "approval",
            "act_label": "审批",
            "desc": f"待审批 {aid}",
            "reason": REASON_R5_PENDING,
            "result": "已进入审批队列，未转发上游",
        }
    if name == "executed":
        outcome = str(ev.get("outcome") or "success")
        ok = outcome != "error"
        desc = (
            _success_desc(tool, str(ev.get("source") or "approval"), path)
            if ok
            else f"批准→执行失败 {_base_name(path)}".strip()
        )
        return {
            **base,
            "act": "forward",
            "act_label": "转发",
            "desc": desc,
            "reason": REASON_R5_FORWARD,
            "result": (f"执行成功 · {path}" if path else "执行成功") if ok else "执行失败（上游返回错误）",
        }
    return None


# ---------------------------------------------------------------------------
# console application state
# ---------------------------------------------------------------------------


class ConsoleApp:
    """Builds the real-data state payload and performs protected local actions."""

    def __init__(
        self,
        *,
        config_path: Path,
        cfg: Any,
        trace_dir: Path,
        state_dir: Path,
        token_file: Path,
        proxy_port: int,
        task_name: str = ctl.DEFAULT_TASK_NAME,
        console_port: int = CONSOLE_PORT,
    ) -> None:
        self.config_path = Path(config_path)
        self.cfg = cfg
        self.trace_dir = Path(trace_dir)
        self.state_dir = Path(state_dir)
        self.token_file = Path(token_file)
        self.proxy_port = int(proxy_port)
        self.console_port = int(console_port)
        self.task_name = str(task_name)
        self.token = secrets.token_urlsafe(32)
        self._lock = threading.RLock()
        self._decision_lock = threading.Lock()
        self._service_lock = threading.Lock()
        self._seen: Dict[str, Optional[float]] = {}
        self._history_sort: Dict[str, float] = {}
        self._primed = False
        self._verify_cache: Dict[str, Tuple[int, int, bool, int, str, str, float]] = {}
        self._autostart_cache: Tuple[float, str] = (0.0, "")
        self._ui_template: Optional[str] = None

    # -- helpers -----------------------------------------------------------

    def _approval_db_path(self) -> Path:
        r5 = self.cfg.governance.r5
        return Path(r5.approval_db) if r5.approval_db else self.trace_dir / "r5-approvals.sqlite3"

    def _chain_path(self) -> Path:
        r5 = self.cfg.governance.r5
        return Path(r5.chain_file) if r5.chain_file else self.trace_dir / "r5-approval-chain.jsonl"

    def _preview_root(self) -> Path:
        return preview_root_for(self.trace_dir)

    def _autostart_text(self) -> str:
        now = time.time()
        cached_at, cached = self._autostart_cache
        if cached and now - cached_at < 30.0:
            return cached
        try:
            registered, _detail = ctl.query_autostart(self.task_name)
        except Exception:  # noqa: BLE001 - observability only
            text = "未知（查询失败）"
        else:
            if os.name != "nt":
                text = "仅 Windows 支持"
            elif registered:
                text = f"已注册（任务 {self.task_name}）"
            else:
                text = f"未注册（任务 {self.task_name}，手动启动）"
        self._autostart_cache = (now, text)
        return text

    def _verify_cached(self, path: Path) -> Tuple[bool, int, str, str, float]:
        try:
            stat = path.stat()
        except OSError:
            return True, 0, "empty", "", time.time()
        key = str(path)
        cached = self._verify_cache.get(key)
        if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
            return cached[2], cached[3], cached[4], cached[5], cached[6]
        result = verify_path(path)
        ok = result.ok or result.reason == "empty"
        records = int(getattr(result, "records", 0) or 0)
        reason = "" if result.ok else str(getattr(result, "reason", "") or "")
        detail = (
            ""
            if result.ok
            else f"reason={getattr(result, 'reason', '')} line={getattr(result, 'first_bad_line', '')} "
            f"detail={getattr(result, 'detail', '')}"
        )
        checked = time.time()
        self._verify_cache[key] = (stat.st_mtime_ns, stat.st_size, ok, records, reason, detail, checked)
        return ok, records, reason, detail, checked

    # -- snapshot ----------------------------------------------------------

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            now = time.time()
            cfg = self.cfg
            trace_dir = self.trace_dir
            state_dir = self.state_dir

            # ---- service runtime ----
            runtime = ctl._runtime_kind(state_dir, self.proxy_port)
            kind = str(runtime.get("kind") or "stopped")
            state = runtime.get("state") or {}
            running = kind in {"running", "running_legacy"}
            started_epoch: Optional[float] = None
            if kind == "running" and state.get("started_epoch") is not None:
                try:
                    started_epoch = float(state["started_epoch"])
                except (TypeError, ValueError):
                    started_epoch = None
            uptime_s = max(0, int(now - started_epoch)) if running and started_epoch else None
            token_persisted = self.token_file.exists()
            permission = None
            if token_persisted:
                try:
                    permission = ctl.token_file_permission_summary(self.token_file)
                except Exception:  # noqa: BLE001
                    permission = None
            labels = {
                "running": "运行中",
                "running_legacy": "运行中（旧方式）",
                "stopped": "已停止",
                "unhealthy": "异常",
                "port_conflict": "端口冲突",
            }
            service = {
                "kind": kind,
                "running": running,
                "label": labels.get(kind, kind),
                "pid": state.get("pid") or runtime.get("state_pid"),
                "listen_pid": runtime.get("listen_pid") or runtime.get("listener_pid"),
                "port": self.proxy_port,
                "url": f"http://{CONSOLE_HOST}:{self.proxy_port}/mcp",
                "mode": cfg.governance.mode,
                "governance_mode": cfg.governance.mode,
                "started_at": state.get("started_at") if running else None,
                "started_epoch": started_epoch,
                "uptime_s": uptime_s,
                "token_persisted": bool(token_persisted),
                "token_permission": permission,
            }

            # ---- governance snapshot + policy table ----
            snapshot = _load_json_dict(trace_dir / "governance-status.json")
            rule_hits = snapshot.get("rule_hits") if isinstance(snapshot.get("rule_hits"), dict) else {}
            action_counts = (
                snapshot.get("action_counts") if isinstance(snapshot.get("action_counts"), dict) else {}
            )
            current_window = (
                snapshot.get("current_window") if isinstance(snapshot.get("current_window"), dict) else {}
            )
            r3_snapshot = current_window.get("r3") if isinstance(current_window.get("r3"), dict) else {}
            r5_snapshot = snapshot.get("r5") if isinstance(snapshot.get("r5"), dict) else {}
            policy_table_raw = r5_snapshot.get("policy_table")
            if not isinstance(policy_table_raw, list) or not policy_table_raw:
                try:
                    policy_table_raw = WritePolicy(cfg.governance.r5).table()
                except Exception:  # noqa: BLE001
                    policy_table_raw = []
            policy_table = [item for item in policy_table_raw if isinstance(item, dict)]
            policy_by_bare = {str(item.get("tool") or ""): item for item in policy_table}
            generated_at = snapshot.get("generated_at")
            snapshot_age = None
            gen_epoch = _parse_iso_epoch(generated_at)
            if gen_epoch is not None:
                snapshot_age = round(max(0.0, now - gen_epoch), 1)

            r1 = cfg.governance.r1
            r2 = cfg.governance.r2
            r3 = cfg.governance.r3
            r5 = cfg.governance.r5
            guard = cfg.secret_guard
            rules = {
                "R1": {"enabled": bool(r1.enabled), "window_size": int(r1.window_size), "ttl_s": int(r1.ttl_s)},
                "R2": {"enabled": bool(r2.enabled), "window": int(r2.window)},
                "R3": {
                    "enabled": bool(r3.enabled),
                    "max_calls_per_minute": int(r3.max_calls_per_minute),
                    "max_calls_per_hour": int(r3.max_calls_per_hour),
                },
                "R5": {
                    "enabled": bool(r5.enabled),
                    "request_ttl_s": float(r5.request_ttl_s),
                    "approval_ttl_s": float(r5.approval_ttl_s),
                    "denial_ttl_s": float(r5.denial_ttl_s),
                    "max_pending": int(r5.max_pending),
                },
                "secret": {
                    "enabled": bool(guard.enabled),
                    "pattern_count": len(guard.effective_patterns),
                },
            }
            governance = {
                "generated_at": generated_at if isinstance(generated_at, str) else None,
                "age_s": snapshot_age,
                "mode": str(snapshot.get("mode") or cfg.governance.mode),
                "rule_hits": {key: _int(rule_hits.get(key), 0) for key in ("R1", "R2", "R3")},
                "action_counts": {
                    key: _int(action_counts.get(key), 0) for key in ("forward", "cache", "block")
                },
                "r3": {
                    "minute_calls": _int(
                        r3_snapshot.get("minute_calls", current_window.get("minute_calls")), 0
                    ),
                    "max_minute": _int(
                        r3_snapshot.get("max_calls_per_minute", current_window.get("max_calls_per_minute")),
                        int(r3.max_calls_per_minute),
                    ),
                    "hour_calls": _int(
                        r3_snapshot.get("hour_calls", current_window.get("hour_calls")), 0
                    ),
                    "max_hour": _int(
                        r3_snapshot.get("max_calls_per_hour", current_window.get("max_calls_per_hour")),
                        int(r3.max_calls_per_hour),
                    ),
                },
            }

            # ---- daily counts ----
            today_iso = datetime.now().astimezone().date().isoformat()
            try:
                day_rows = daily_rows(trace_dir, days=7)
            except Exception:  # noqa: BLE001
                day_rows = []
            daily_entries: List[Dict[str, Any]] = []
            for row in day_rows:
                counts = row.get("counts") or {}
                total = _int(counts.get("total_calls"), 0)
                forwarded = _int(counts.get("forwarded"), 0)
                try:
                    day_obj = date.fromisoformat(str(row.get("date")))
                    weekday = WEEKDAYS[day_obj.weekday()]
                except ValueError:
                    day_obj = None
                    weekday = ""
                is_today = str(row.get("date")) == today_iso
                if is_today:
                    label = "今天"
                elif day_obj is not None:
                    label = f"{day_obj.day}日"
                else:
                    label = str(row.get("date"))[-2:]
                counts_for_client = {
                    field: _int(counts.get(field), 0) for field in COUNTER_FIELDS
                }
                by_client_for_day = {}
                raw_by_client = row.get("by_client") if isinstance(row.get("by_client"), dict) else {}
                for raw_client, raw_counts in raw_by_client.items():
                    if not isinstance(raw_counts, dict):
                        continue
                    key_client = normalize_client(raw_client)
                    by_client_for_day[key_client] = {
                        field: _int(raw_counts.get(field), 0) for field in COUNTER_FIELDS
                    }
                daily_entries.append(
                    {
                        "date": str(row.get("date")),
                        "label": label,
                        "weekday": weekday,
                        "is_today": is_today,
                        "total": total,
                        "forwarded": forwarded,
                        "other": max(0, total - forwarded),
                        "counts": counts_for_client,
                        "by_client": by_client_for_day,
                    }
                )
            today_counts_raw = daily_entries[-1]["counts"] if daily_entries else {
                field: 0 for field in COUNTER_FIELDS
            }
            doc = load_daily(trace_dir)
            interception_events: set = set()
            fp_marked: set = set()
            for entry in (doc.get("days") or {}).values():
                if not isinstance(entry, dict):
                    continue
                for item in entry.get("interception_hashes") or []:
                    if isinstance(item, str):
                        interception_events.add(item)
                marks = entry.get("false_positive_marks")
                if isinstance(marks, dict):
                    fp_marked.update(key for key in marks if isinstance(key, str))

            # ---- approvals ----
            approval_rows = _read_approval_rows(self._approval_db_path())
            raw_counts = {"pending": 0, "approved": 0, "denied": 0, "consumed": 0, "expired": 0}
            for row in approval_rows:
                status_key = str(row.get("status") or "")
                if status_key in raw_counts:
                    raw_counts[status_key] += 1
            raw_counts["total"] = len(approval_rows)
            pending_active: List[Dict[str, Any]] = []
            stale_pending = 0
            approval_paths: Dict[str, Dict[str, Any]] = {}
            for row in approval_rows:
                aid = str(row.get("approval_id") or "")
                summary = row.get("summary") or {}
                path_value = summary.get("path")
                if not path_value and (summary.get("source") or summary.get("destination")):
                    src = str(summary.get("source") or "")
                    dst = str(summary.get("destination") or "")
                    path_value = f"{src} → {dst}" if src else dst
                approval_paths[aid] = {
                    "path": str(path_value or ""),
                    "tool": str(row.get("tool") or ""),
                }
                if row.get("status") != "pending":
                    continue
                try:
                    expires_at = float(row.get("expires_at") or 0)
                except (TypeError, ValueError):
                    expires_at = 0.0
                if expires_at > now:
                    pending_active.append(row)
                else:
                    stale_pending += 1
            effective_counts = {
                "pending": len(pending_active),
                "approved": raw_counts["approved"],
                "denied": raw_counts["denied"],
                "consumed": raw_counts["consumed"],
                "expired": raw_counts["expired"] + stale_pending,
                "total": raw_counts["total"],
            }
            preview_root = self._preview_root()
            pending_payload: List[Dict[str, Any]] = []
            for row in sorted(pending_active, key=lambda r: float(r.get("created_at") or 0)):
                aid = str(row.get("approval_id") or "")
                summary = row.get("summary") or {}
                tool = str(row.get("tool") or "")
                tier = str(row.get("tier") or "unknown")
                try:
                    created_epoch = float(row.get("created_at") or 0)
                except (TypeError, ValueError):
                    created_epoch = 0.0
                try:
                    expires_epoch = float(row.get("expires_at") or 0)
                except (TypeError, ValueError):
                    expires_epoch = 0.0
                path_text = approval_paths.get(aid, {}).get("path", "")
                bare = _bare_tool(tool)
                entry = policy_by_bare.get(bare) or {}
                why = WHY_BY_TOOL.get(bare) or str(entry.get("rationale") or "写操作需要本机带外确认")
                facts: List[List[str]] = []
                if "content_len" in summary:
                    facts.append(["内容长度", f"{_int(summary.get('content_len'), 0)} 字节"])
                    sha = str(summary.get("content_sha256") or "")
                    if sha:
                        facts.append(["content_sha256", _short_hash(sha)])
                elif "edits_count" in summary:
                    facts.append(["替换", f"{_int(summary.get('edits_count'), 0)} 处"])
                facts.append(["args_hash", _short_hash(str(row.get("args_hash") or ""))])
                preview = _read_preview(preview_root, aid)
                client = normalize_client(row.get("client"))
                pending_payload.append(
                    {
                        "approval_id": aid,
                        "tool": tool,
                        "tier": tier,
                        "tier_label": _tier_label(tier),
                        "created_at": _iso_local(created_epoch),
                        "created_epoch": created_epoch,
                        "expires_at": _iso_local(expires_epoch),
                        "expires_epoch": expires_epoch,
                        "ttl_s": max(1.0, expires_epoch - created_epoch),
                        "expires_in_s": round(max(0.0, expires_epoch - now), 1),
                        "args_hash": str(row.get("args_hash") or ""),
                        "path": path_text,
                        "summary_line": format_summary_line(summary),
                        "facts": facts,
                        "why": why,
                        "rationale": str(entry.get("rationale") or ""),
                        "client": client,
                        "client_label": client_label(client),
                        "preview": preview,
                        "preview_available": preview is not None,
                    }
                )
            approvals = {
                "counts": effective_counts,
                "raw_counts": raw_counts,
                "pending": pending_payload,
            }

            # ---- traces + chain ----
            proxy_metas = _read_proxy_records(trace_dir)
            observed: Dict[str, Optional[float]] = {}
            for meta in proxy_metas:
                key = f"px:{meta['run_id']}:{meta['seq']}"
                if key not in self._seen:
                    if self._primed:
                        self._seen[key] = now
                    else:
                        self._seen[key] = None
                        self._history_sort[key] = float(meta["mtime"]) + (meta["seq"] % 100000) * 1e-6
                observed[key] = self._seen[key]
            self._primed = True
            r3_max_minute = governance["r3"]["max_minute"]
            rows: List[Dict[str, Any]] = []
            proxy_pending_ids: set = set()
            proxy_executed_ids: set = set()
            for meta in proxy_metas:
                rec = meta["record"]
                r5_rec = rec.get("r5") if isinstance(rec.get("r5"), dict) else {}
                aid = str(r5_rec.get("approval_id") or "")
                if aid:
                    if rec.get("action") == "await_approval":
                        proxy_pending_ids.add(aid)
                    elif rec.get("action") == "forward" and rec.get("rule") == "R5":
                        proxy_executed_ids.add(aid)
                key = f"px:{meta['run_id']}:{meta['seq']}"
                rows.append(
                    _proxy_row(
                        meta,
                        observed_epoch=observed.get(key),
                        history_epoch=self._history_sort.get(key),
                        approval_paths=approval_paths,
                        interception_events=interception_events,
                        fp_marked=fp_marked,
                        r3_max_minute=r3_max_minute,
                    )
                )
            chain_file = self._chain_path()
            for item in _read_chain_events(chain_file):
                name = item["event_name"]
                aid = item["approval_id"]
                if name == "executed" and aid and aid in proxy_executed_ids:
                    continue
                if name == "pending" and aid and aid in proxy_pending_ids:
                    continue
                if name == "denied":
                    if str(item["event"].get("source") or "") != "local_cli":
                        continue
                row = _chain_row(item, approval_paths=approval_paths)
                if row is not None:
                    rows.append(row)
            rows.sort(key=lambda r: (float(r.get("sort_epoch") or 0.0), str(r.get("key"))), reverse=True)
            rows = rows[:MAX_TRACE_ROWS]
            act_counts = {"all": len(rows), "forward": 0, "cache": 0, "block": 0, "approval": 0}
            for row in rows:
                if row["act"] in act_counts:
                    act_counts[row["act"]] += 1
            traces = {"rows": rows, "counts": act_counts}

            # ---- side metrics ----
            latest_proxy_file: Optional[Path] = None
            try:
                proxy_files = sorted(
                    trace_dir.glob("proxy-*.jsonl"), key=lambda p: (p.stat().st_mtime_ns, p.name)
                )
                latest_proxy_file = proxy_files[-1] if proxy_files else None
            except OSError:
                latest_proxy_file = None
            proxy_ok, proxy_records_n, _pr, _pd, proxy_checked = (
                self._verify_cached(latest_proxy_file)
                if latest_proxy_file is not None
                else (True, 0, "empty", "", now)
            )
            chain_exists = chain_file.exists()
            chain_ok, chain_records_n, _cr, chain_detail, chain_checked = (
                self._verify_cached(chain_file)
                if chain_exists
                else (True, 0, "empty", "", now)
            )
            overall_ok = bool(proxy_ok and chain_ok)
            checked_at = max(proxy_checked, chain_checked) if (latest_proxy_file or chain_exists) else now
            if overall_ok:
                chain_label = f"{_fmt_time(checked_at, with_seconds=False)} 校验通过 · 链完整"
            else:
                chain_label = "校验失败：" + (chain_detail or _pd or "哈希链断链")
            latency_samples = [
                int(meta["record"]["latency_ms"])
                for meta in proxy_metas
                if meta["record"].get("action") == "forward"
                and meta["record"].get("rule") != "R5"
                and isinstance(meta["record"].get("latency_ms"), (int, float))
            ][-200:]
            p50 = round(float(statistics.median(latency_samples)), 1) if latency_samples else None
            write_names = set(policy_by_bare)
            offered_latest: List[str] = []
            for meta in reversed(proxy_metas):
                offered = meta["record"].get("offered")
                if isinstance(offered, list) and offered:
                    offered_latest = [str(x) for x in offered]
                    break
            if offered_latest:
                exposed_total = len(offered_latest)
                write_count = sum(1 for name in offered_latest if _bare_tool(name) in write_names)
                tools_info = {
                    "exposed_total": exposed_total,
                    "read_only": max(0, exposed_total - write_count),
                    "write_tiered": write_count,
                }
            else:
                tools_info = {
                    "exposed_total": None,
                    "read_only": None,
                    "write_tiered": len(write_names) or None,
                }
            upstreams = []
            allowed_dirs: List[Dict[str, Any]] = []
            seen_dirs: set = set()
            for spec in cfg.upstreams:
                upstreams.append(
                    {
                        "name": spec.name,
                        "server": spec.server,
                        "connected": running,
                    }
                )
                for item in spec.allowed_dirs:
                    if item in seen_dirs:
                        continue
                    seen_dirs.add(item)
                    is_test = Path(item).name == "d1-proxy-allowed"
                    allowed_dirs.append(
                        {
                            "path": item,
                            "label": "测试目录" if is_test else "读写（写需审批）",
                            "test": is_test,
                        }
                    )
            delete_entries = [policy_by_bare.get(name) for name in ("delete_file", "delete_directory")]
            delete_denied = bool(delete_entries) and all(
                entry is not None and entry.get("action") == "deny" for entry in delete_entries
            )
            try:
                trace_rel = str(trace_dir.resolve().relative_to(ctl.ROOT.resolve()))
                trace_rel = trace_rel.replace("\\", "/") + "/"
            except ValueError:
                trace_rel = str(trace_dir)
            system = {
                "delete_default": "默认拒绝" if delete_denied else "按本地配置",
                "autostart": self._autostart_text(),
                "trace_rel": trace_rel,
            }
            tiers = {
                "read": "放行",
                "write": "需批准" if (r5.enabled and cfg.governance.mode == "enforce") else "仅记录",
                "delete": "拒绝" if delete_denied else "需批准",
            }
            side = {
                "chain": {
                    "ok": overall_ok,
                    "label": chain_label,
                    "checked_at": _iso_local(checked_at),
                    "proxy_records": proxy_records_n,
                    "chain_records": chain_records_n,
                    "proxy_file": latest_proxy_file.name if latest_proxy_file else None,
                    "chain_file": chain_file.name if chain_exists else None,
                    "error": None if overall_ok else (chain_detail or _pd or "verify failed"),
                },
                "latency": {"p50_ms": p50, "samples": len(latency_samples)},
                "tools": tools_info,
                "upstreams": upstreams,
                "allowed_dirs": allowed_dirs,
                "system": system,
                "tiers": tiers,
            }

            # ---- per-client summary (today) ----
            today_by_client = (
                dict(daily_entries[-1].get("by_client") or {}) if daily_entries else {}
            )
            clients_payload: List[Dict[str, Any]] = []
            for client_key, client_counts in today_by_client.items():
                cc = {field: _int(client_counts.get(field), 0) for field in COUNTER_FIELDS}
                client_blocked = (
                    cc.get("r2_blocks", 0)
                    + cc.get("r3_blocks", 0)
                    + cc.get("secret_blocks", 0)
                    + cc.get("r5_denied", 0)
                    + cc.get("r5_delete_denied", 0)
                )
                clients_payload.append(
                    {
                        "client": client_key,
                        "label": client_label(client_key),
                        "counts": cc,
                        "total": cc.get("total_calls", 0),
                        "forwarded": cc.get("forwarded", 0),
                        "cache": cc.get("r1_cache", 0),
                        "blocked": client_blocked,
                        "pending": cc.get("r5_pending", 0),
                        "approved": cc.get("r5_approved", 0),
                        "denied": cc.get("r5_denied", 0) + cc.get("r5_delete_denied", 0),
                    }
                )
            clients_payload.sort(key=lambda item: (-int(item["total"]), str(item["client"])))

            # ---- today block ----
            blocked = (
                today_counts_raw.get("r2_blocks", 0)
                + today_counts_raw.get("r3_blocks", 0)
                + today_counts_raw.get("secret_blocks", 0)
                + today_counts_raw.get("r5_denied", 0)
                + today_counts_raw.get("r5_delete_denied", 0)
            )
            today = {
                "date": today_iso,
                "counts": today_counts_raw,
                "total": today_counts_raw.get("total_calls", 0),
                "forwarded": today_counts_raw.get("forwarded", 0),
                "cache": today_counts_raw.get("r1_cache", 0),
                "blocked": blocked,
                "pending_live": len(pending_payload),
                "fp": today_counts_raw.get("false_positives", 0),
                "by_client": today_by_client,
            }

            return {
                "schema": STATE_SCHEMA,
                "server_epoch": now,
                "server_time": _iso_local(now),
                "service": service,
                "today": today,
                "clients": clients_payload,
                "daily": daily_entries,
                "governance": governance,
                "rules": rules,
                "approvals": approvals,
                "traces": traces,
                "side": side,
                "meta": {
                    "config": str(self.config_path),
                    "trace_dir": str(trace_dir),
                    "state_dir": str(state_dir),
                    "today_date": today_iso,
                    "console": CONSOLE_SCHEMA,
                },
            }

    # -- local actions -----------------------------------------------------

    def _record_decision_count(self, result: Mapping[str, Any]) -> None:
        try:
            client = normalize_client(result.get("client"))
            if result.get("action") == "approved":
                from .daily_metrics import record_count

                record_count(self.trace_dir, "r5_approved", client=client)
            else:
                bare = _bare_tool(result.get("tool"))
                from .daily_metrics import record_count

                record_count(
                    self.trace_dir,
                    "r5_delete_denied" if bare in {"delete_file", "delete_directory"} else "r5_denied",
                    client=client,
                )
        except Exception:  # noqa: BLE001 - counters must not fail a decision
            pass

    def decide(self, approval_id: str, *, approve: bool, note: str = "") -> Dict[str, Any]:
        """Approve/deny through the same out-of-band engine as ``mcpctl``."""
        if not APPROVAL_ID_RE.match(str(approval_id or "")):
            return {"ok": False, "error": "approval_id 格式不正确", "status": 400}
        with self._decision_lock:
            engine = ctl._build_write_engine(self.cfg, self.trace_dir)
            try:
                result = engine.decide_local(
                    approval_id, approve=approve, note=str(note or "")[:200], by="local-console"
                )
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": f"审批引擎异常: {exc}", "status": 500}
            if result.get("ok"):
                self._record_decision_count(result)
                return {**result, "status": 200}
            error = str(result.get("error") or "unknown error")
            code = 404 if "不存在" in error else 409
            return {**result, "status": code}

    def mark_fp(self, event_id: str, reason: str) -> Dict[str, Any]:
        selected = str(event_id or "").strip()
        if not EVENT_ID_RE.match(selected):
            return {"ok": False, "error": "事件编号格式应为 evt-xxxxxxxxxxxx"}
        try:
            result = mark_false_positive(self.trace_dir, selected, str(reason or "").strip())
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"误伤标记失败: {exc}"}
        return {"ok": True, **result}

    def service_action(self, action: str) -> Dict[str, Any]:
        if action not in {"start", "stop", "restart"}:
            return {"ok": False, "rc": 2, "output": f"unknown service action: {action}"}
        if not self._service_lock.acquire(blocking=False):
            return {"ok": False, "rc": 1, "output": "另一项服务操作正在进行，请稍候"}
        buffer = io.StringIO()
        try:
            ns = argparse.Namespace(
                config=str(self.config_path),
                port=self.proxy_port,
                token_file=str(self.token_file),
                state_dir=str(self.state_dir),
                trace_dir=None,
                task_name=self.task_name,
                no_wizard=True,
                start_timeout=30.0,
            )
            func = {"start": ctl.cmd_start, "stop": ctl.cmd_stop, "restart": ctl.cmd_restart}[action]
            with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
                try:
                    rc = int(func(ns))
                except Exception as exc:  # noqa: BLE001
                    rc = 1
                    print(f"服务操作异常: {exc}")
            output = ctl._redact_token(buffer.getvalue(), self.token_file)
            output = output.strip()
            if len(output) > 3000:
                output = output[-3000:]
            return {"ok": rc == 0, "rc": rc, "output": output}
        finally:
            self._service_lock.release()

    # -- page --------------------------------------------------------------

    def page_html(self) -> str:
        if self._ui_template is None:
            self._ui_template = UI_FILE.read_text(encoding="utf-8")
        return self._ui_template.replace("__CONSOLE_TOKEN__", self.token)


# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------


class ConsoleServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: Tuple[str, int], app: ConsoleApp) -> None:
        super().__init__(server_address, ConsoleHandler)
        self.app = app

    def server_bind(self) -> None:  # noqa: D401
        # Loopback-only server: skip HTTPServer's reverse-DNS getfqdn() lookup,
        # which can stall for seconds on machines without PTR records.
        import socketserver

        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)


class ConsoleHandler(BaseHTTPRequestHandler):
    server_version = "mcp-gateway-console/1.0"
    sys_version = ""

    # Never log request lines: tokens must not leak into logs (they are header
    # only, but keep the surface minimal anyway).
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        return

    # -- response helpers --------------------------------------------------

    def _security_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'none'",
        )

    def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self._security_headers()
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, status: int, payload: Mapping[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _send_error_json(self, status: int, code: str, detail: str = "") -> None:
        payload: Dict[str, Any] = {"ok": False, "error": detail or code, "code": code}
        self._send_json(status, payload)

    # -- guards ------------------------------------------------------------

    def _host_allowed(self) -> bool:
        port = self.server.server_address[1]
        host = str(self.headers.get("Host") or "").strip().lower()
        return host in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _origin_allowed(self) -> bool:
        port = self.server.server_address[1]
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        return origin.strip().lower() in {
            f"http://127.0.0.1:{port}",
            f"http://localhost:{port}",
        }

    def _token_ok(self) -> bool:
        app: ConsoleApp = self.server.app  # type: ignore[attr-defined]
        supplied = self.headers.get("X-Console-Token")
        if not supplied:
            auth = str(self.headers.get("Authorization") or "")
            if auth.lower().startswith("bearer "):
                supplied = auth[7:].strip()
        if not supplied:
            return False
        return hmac.compare_digest(str(supplied), app.token)

    def _guard(self, *, require_origin: bool) -> bool:
        if not self._host_allowed():
            self._send_error_json(403, "forbidden_host", "Host 必须是本机回环地址")
            return False
        if not self._token_ok():
            self._send_error_json(401, "unauthorized", "缺少或无效的控制台令牌")
            return False
        origin = self.headers.get("Origin")
        if origin is None:
            if require_origin:
                self._send_error_json(403, "forbidden_origin", "写操作必须带同源 Origin")
                return False
        elif not self._origin_allowed():
            self._send_error_json(403, "forbidden_origin", "Origin 不是本控制台地址")
            return False
        return True

    def _read_json_body(self) -> Optional[Dict[str, Any]]:
        ctype = str(self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        length_raw = self.headers.get("Content-Length")
        try:
            length = int(length_raw) if length_raw is not None else 0
        except ValueError:
            self._send_error_json(400, "bad_request", "Content-Length 无效")
            return None
        if length > MAX_BODY_BYTES:
            self._send_error_json(413, "too_large", "请求体过大")
            return None
        if length == 0:
            return {}
        if ctype != "application/json":
            self._send_error_json(415, "unsupported_media_type", "写操作必须使用 application/json")
            return None
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_error_json(400, "bad_json", "请求体不是合法 JSON")
            return None
        if not isinstance(data, dict):
            self._send_error_json(400, "bad_json", "请求体必须是 JSON 对象")
            return None
        return data

    # -- routes ------------------------------------------------------------

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send_error_json(403, "forbidden", "跨源预检被拒绝")

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path in {"/", "/index.html"}:
            if not self._host_allowed():
                self._send_error_json(403, "forbidden_host", "Host 必须是本机回环地址")
                return
            app: ConsoleApp = self.server.app  # type: ignore[attr-defined]
            body = app.page_html().encode("utf-8")
            self._send_bytes(200, body, "text/html; charset=utf-8")
            return
        if path == "/api/state":
            if not self._guard(require_origin=False):
                return
            app = self.server.app  # type: ignore[attr-defined]
            try:
                payload = app.snapshot()
            except Exception as exc:  # noqa: BLE001
                self._send_error_json(500, "snapshot_failed", f"读取状态失败: {exc}")
                return
            self._send_json(200, payload)
            return
        self._send_error_json(404, "not_found", "未知路径")

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if not self._guard(require_origin=True):
            return
        app: ConsoleApp = self.server.app  # type: ignore[attr-defined]
        body = self._read_json_body()
        if body is None:
            return
        match = re.match(r"^/api/approvals/([^/]+)/(approve|deny)$", path)
        if match:
            approval_id = match.group(1)
            approve = match.group(2) == "approve"
            result = app.decide(approval_id, approve=approve, note=str(body.get("note") or ""))
            status = int(result.pop("status", 200 if result.get("ok") else 400))
            self._send_json(status, result)
            return
        if path == "/api/false-positive":
            result = app.mark_fp(str(body.get("event_id") or ""), str(body.get("reason") or ""))
            self._send_json(200 if result.get("ok") else 400, result)
            return
        if path in {"/api/service/start", "/api/service/stop", "/api/service/restart"}:
            action = path.rsplit("/", 1)[-1]
            result = app.service_action(action)
            self._send_json(200, result)
            return
        self._send_error_json(404, "not_found", "未知路径")


# ---------------------------------------------------------------------------
# CLI / lifecycle
# ---------------------------------------------------------------------------


def build_console_app(args: argparse.Namespace) -> Tuple[Optional[ConsoleApp], Optional[str]]:
    config_path = ctl._resolve(getattr(args, "config", ctl.DEFAULT_CONFIG))
    if not config_path.exists():
        return None, f"未找到本地配置: {config_path}（先运行 mcpctl setup）"
    try:
        cfg = ctl.load_proxy_config(config_path)
    except (OSError, ValueError, KeyError) as exc:
        return None, f"配置错误: {exc}"
    trace_dir = ctl._resolve(args.trace_dir) if getattr(args, "trace_dir", None) else Path(cfg.trace_dir)
    state_dir = ctl._resolve(getattr(args, "state_dir", ctl.DEFAULT_STATE_DIR))
    token_file = ctl._resolve(getattr(args, "token_file", ctl.DEFAULT_TOKEN_FILE))
    console_port = int(getattr(args, "console_port", CONSOLE_PORT) or CONSOLE_PORT)
    app = ConsoleApp(
        config_path=config_path,
        cfg=cfg,
        trace_dir=trace_dir,
        state_dir=state_dir,
        token_file=token_file,
        proxy_port=int(getattr(args, "port", ctl.DEFAULT_PORT)),
        task_name=str(getattr(args, "task_name", ctl.DEFAULT_TASK_NAME)),
        console_port=console_port,
    )
    return app, None


def create_console_server(
    app: ConsoleApp, *, host: str = CONSOLE_HOST, port: int = CONSOLE_PORT
) -> ConsoleServer:
    server = ConsoleServer((host, int(port)), app)
    app.console_port = int(server.server_address[1])
    return server


def run_console(args: argparse.Namespace) -> int:
    app, error = build_console_app(args)
    if app is None:
        print(error or "控制台初始化失败")
        return 2
    requested_port = int(getattr(args, "console_port", CONSOLE_PORT) or CONSOLE_PORT)
    try:
        server = create_console_server(app, host=CONSOLE_HOST, port=requested_port)
    except OSError as exc:
        print(f"控制台启动失败：{CONSOLE_HOST}:{requested_port} 无法监听（{exc}）。")
        print("  处理方式：换端口 mcpctl console --port <其它端口>，或先释放该端口。")
        return 1
    url = f"http://{CONSOLE_HOST}:{app.console_port}/"
    runtime = ctl._runtime_kind(app.state_dir, app.proxy_port)
    print("MCP Gateway 控制台已启动（仅本机，按 Ctrl+C 停止）")
    print(f"  地址: {url}")
    print("  绑定: 127.0.0.1（不暴露公网；令牌只在页面内使用，不出现在 URL 或日志）")
    print(
        f"  网关: http://{CONSOLE_HOST}:{app.proxy_port}/mcp"
        f" | 模式: {app.cfg.governance.mode} | 运行状态: {runtime.get('kind')}"
    )
    print(f"  数据: {app.trace_dir}")
    print("  打开方式: 浏览器访问上面的地址（首次需在本机打开；批准/拒绝走 mcpctl 同一套带外引擎）")
    import sys

    sys.stdout.flush()
    if not getattr(args, "no_open", False):
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 - opening a browser is best effort
            pass
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\n控制台已停止。")
    finally:
        server.server_close()
    return 0


def cmd_console(args: argparse.Namespace) -> int:
    return run_console(args)


__all__ = [
    "CONSOLE_HOST",
    "CONSOLE_PORT",
    "ConsoleApp",
    "ConsoleHandler",
    "ConsoleServer",
    "STATE_SCHEMA",
    "build_console_app",
    "create_console_server",
    "run_console",
]
