#!/usr/bin/env python3
"""D2.2 R5 local out-of-band approval CLI (run by the user on this machine).

This script is the ONLY way to approve or deny a pending write call.  It is a
local command-line tool: it is not exposed through MCP, so the model can never
confirm its own write call.  Decisions are written into the approval store
(``traces/d1-proxy/r5-approvals.sqlite3`` or the path configured under
``governance.rules.R5``) and appended to the hash-chained approval log.

Usage (repo root, PowerShell):
  .venv\\Scripts\\python.exe scripts\\r5_approve.py list
  .venv\\Scripts\\python.exe scripts\\r5_approve.py show apr-xxxxxxxxxx
  .venv\\Scripts\\python.exe scripts\\r5_approve.py approve apr-xxxxxxxxxx
  .venv\\Scripts\\python.exe scripts\\r5_approve.py deny apr-xxxxxxxxxx --note "用途不明"
  .venv\\Scripts\\python.exe scripts\\r5_approve.py status
  .venv\\Scripts\\python.exe scripts\\r5_approve.py verify

An approval is bound to the exact exposed tool name + exact argument bytes
(``args_hash``) and to a validity window (``approval_ttl_s``).  It is consumed
by the first forwarded resend of exactly that call; afterwards, or if the
arguments change, a new pending approval is required.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gateway.proxy import DEFAULT_PROXY_CONFIG, load_proxy_config  # noqa: E402
from gateway.write_governance import (  # noqa: E402
    WriteGovernanceEngine,
    format_summary_line,
)


def _build_engine(config_path: Path) -> WriteGovernanceEngine:
    config = load_proxy_config(config_path)
    r5 = config.governance.r5
    return WriteGovernanceEngine(
        r5,
        mode=config.governance.mode,
        trace_dir=config.trace_dir,
    )


def _print_pending(engine: WriteGovernanceEngine, as_json: bool = False) -> int:
    payload = engine.status_payload()
    pending = payload["pending"]
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print(f"待审批 ({len(pending)} 条):")
    if not pending:
        print("  (无)")
    for item in pending:
        print(
            "  {}  tool={} tier={} 创建={} 过期={} 剩余={}s 重发={} expired={}".format(
                item["approval_id"],
                item["tool"],
                item["tier"],
                item["created_at"],
                item["expires_at"],
                item["expires_in_s"],
                item["resend_count"],
                item["expired"],
            )
        )
        print(f"    摘要: {item['summary_line'] or '(无)'}")
        print(f"    args_hash: {item['args_hash']}")
    approved = payload.get("approved_awaiting_resend") or []
    print(f"已批准待豆包重发 ({len(approved)} 条，一次性凭据):")
    if not approved:
        print("  (无)")
    for item in approved:
        print(
            "  {}  tool={} 批准时间={} 有效期至={} 剩余={}s".format(
                item["approval_id"],
                item["tool"],
                item["approved_at"],
                item["approval_expires_at"],
                item["expires_in_s"],
            )
        )
        print(f"    摘要: {item['summary_line'] or '(无)'}")
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    engine = _build_engine(args.config)
    return _print_pending(engine, as_json=args.json)


def _cmd_show(args: argparse.Namespace) -> int:
    engine = _build_engine(args.config)
    row = engine.store.get(args.approval_id)
    if row is None:
        print(f"未找到审批编号: {args.approval_id}")
        return 2
    view = {
        "approval_id": row["approval_id"],
        "tool": row["tool"],
        "tier": row["tier"],
        "status": row["status"],
        "args_hash": row["args_hash"],
        "summary": row["summary"],
        "summary_line": format_summary_line(row["summary"]),
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "decided_at": row["decided_at"],
        "decision_note": row["decision_note"],
        "decided_by": row["decided_by"],
        "approval_expires_at": row["approval_expires_at"],
        "consumed_at": row["consumed_at"],
        "deny_until": row["deny_until"],
        "resend_count": row["resend_count"],
    }
    print(json.dumps(view, ensure_ascii=False, indent=2))
    return 0


def _cmd_decide(args: argparse.Namespace, approve: bool) -> int:
    engine = _build_engine(args.config)
    result = engine.decide_local(args.approval_id, approve=approve, note=args.note or "")
    if not result.get("ok"):
        print(f"未生效: {result.get('error', 'unknown error')}")
        return 2
    if result["action"] == "approved":
        print(
            "已批准 {id} (tool={tool}, tier={tier})。批准有效期至 {exp}（{ttl:g}s），"
            "一次性使用：请让豆包重新发起同一条调用（工具名和参数必须完全一致），"
            "执行一次后凭据立即失效；改参数或换工具都需要重新审批。".format(
                id=result["approval_id"],
                tool=result["tool"],
                tier=result["tier"],
                exp=result["approval_expires_at"],
                ttl=result["approval_ttl_s"],
            )
        )
    else:
        print(
            "已拒绝 {id} (tool={tool}, tier={tier})。拒绝有效期至 {exp}（{ttl:g}s）："
            "豆包重发同一条调用仍会被拒绝；需要新审批请彻底停止该调用或换新路径。".format(
                id=result["approval_id"],
                tool=result["tool"],
                tier=result["tier"],
                exp=result["deny_until"],
                ttl=result["denial_ttl_s"],
            )
        )
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    engine = _build_engine(args.config)
    payload = engine.status_payload()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    counts = payload["counts"]
    calls = payload["write_calls"]
    print(f"R5 状态 mode={payload['mode']} enabled={payload['enabled']}")
    print(
        "审批队列: pending={pending} approved={approved} denied={denied} consumed={consumed} "
        "expired={expired} total={total}".format(**counts)
    )
    print(
        "写调用: executed={executed} pending_new={pending} pending_resent={pending_resent} "
        "denied_policy={denied_policy} denied_local={denied_local} queue_full={queue_full} "
        "expired={expired} low_risk_allow={policy_allow_forward} would={would}".format(**calls)
    )
    print("分级表（生效值）:")
    for item in payload["policy_table"]:
        print(
            "  {tool:<17} tier={tier:<6} default={default_action:<7} action={action:<7} "
            "requires_confirmation={requires_confirmation}".format(**item)
        )
    print(f"审批库: {payload['approval_db']}")
    print(f"审批链: {payload['chain_file']} (records={payload['chain_records']})")
    print(f"生效分级表: {payload['policy_file']}")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    engine = _build_engine(args.config)
    result = engine.chain.verify()
    print(json.dumps(result, ensure_ascii=False))
    if result.get("ok"):
        print(f"审批链校验通过: {engine.chain_path} records={result.get('records')}")
        return 0
    print(f"审批链校验失败: {engine.chain_path} reason={result.get('reason')}")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="D2.2 R5 本机带外审批命令：查看待审批写操作、批准或拒绝"
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_PROXY_CONFIG,
        help=f"代理配置路径（默认 {DEFAULT_PROXY_CONFIG}）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="列出待审批与已批准待重发的写调用")
    p_list.add_argument("--json", action="store_true", help="输出原始 JSON")
    p_list.set_defaults(func=_cmd_list)

    p_show = sub.add_parser("show", help="查看某条审批的完整摘要（不含内容明文）")
    p_show.add_argument("approval_id")
    p_show.set_defaults(func=_cmd_show)

    p_approve = sub.add_parser("approve", help="批准一条待审批写调用（一次性、限时）")
    p_approve.add_argument("approval_id")
    p_approve.add_argument("--note", default="", help="备注（可选）")
    p_approve.set_defaults(func=lambda a: _cmd_decide(a, approve=True))

    p_deny = sub.add_parser("deny", help="拒绝一条待审批写调用")
    p_deny.add_argument("approval_id")
    p_deny.add_argument("--note", default="", help="备注（可选）")
    p_deny.set_defaults(func=lambda a: _cmd_decide(a, approve=False))

    p_status = sub.add_parser("status", help="查看 R5 计数、分级表与审批链信息")
    p_status.add_argument("--json", action="store_true", help="输出原始 JSON")
    p_status.set_defaults(func=_cmd_status)

    p_verify = sub.add_parser("verify", help="校验审批链哈希链")
    p_verify.set_defaults(func=_cmd_verify)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    func: Any = args.func
    return int(func(args))


if __name__ == "__main__":
    raise SystemExit(main())
