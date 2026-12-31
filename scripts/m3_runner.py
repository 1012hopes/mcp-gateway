"""M3 real-LLM runner for the frozen filesystem suites (smoke and holdout).

This is a small, explicit extension of scripts/experiment_llm.py:
* task files are loaded from a supplied directory (tasks_holdout or tasks_smoke);
* checkers are loaded from the suite's frozen checkers.py (they inspect
  Observation blocks because the official filesystem server returns plain text);
* each gateway subprocess gets ``--config <suite gateway config>`` so the
  official reference server and frozen evidence model are used;
* the same model parameters, system prompt, seed and cumulative BudgetLedger v2
  as M2/M2.5 are reused (imported from experiment_llm / agent.llm_policy).

Safety: more than 2 runs requires ``--formal`` (100-run holdout schedule) or
``--smoke`` (<=5 runs); ``--dry-run`` and ``--fake-llm`` make no paid calls.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import importlib.util
import json
import sys
import time
import uuid
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for p in (str(ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import experiment_llm as exp  # noqa: E402
from agent.llm_policy import LLMClient, LLMConfig, LLMPolicy, SYSTEM_PROMPT  # noqa: E402
from agent.tasks import TaskSpec, load_tasks  # noqa: E402
from agent.loop import run_task_sync  # noqa: E402
from gateway.config import load_config  # noqa: E402
from gateway.evidence import load_evidence_model  # noqa: E402
from gateway.registry import build_registry, load_baseline  # noqa: E402
from gateway.upstream import StdioUpstream  # noqa: E402
from tasks.checkers.core import Verdict  # noqa: E402


def load_checker_module(path: Path):
    spec = importlib.util.spec_from_file_location("m3_suite_checkers", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load checker module {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "check", None)):
        raise RuntimeError(f"checker module {path} has no callable check(task_id, turns)")
    return module


async def _collect_for_config(config_path: str) -> Dict[str, Dict[str, Any]]:
    config = load_config(config_path)
    upstreams = [
        StdioUpstream(
            spec.name, spec.command, spec.args, env=spec.env, cwd=spec.cwd,
            call_timeout_s=spec.call_timeout_s,
        )
        for spec in config.upstreams
    ]
    async with AsyncExitStack() as stack:
        for upstream in upstreams:
            await stack.enter_async_context(upstream)
        listing = [(u.name, await u.list_tools()) for u in upstreams]
        registry = build_registry(listing, baseline=load_baseline(config.schema_manifest))
        return {
            entry.exposed_name: {
                "description": entry.description,
                "input_schema": dict(entry.input_schema),
            }
            for entry in registry.offered
        }


def collect_tool_schemas_for_config(config_path: str) -> Dict[str, Dict[str, Any]]:
    import asyncio

    return asyncio.run(_collect_for_config(config_path))


def run_single_m3(
    item: Mapping[str, Any],
    task: TaskSpec,
    *,
    config: LLMConfig,
    config_path: str,
    checker_module: Any,
    tool_schemas: Mapping[str, Mapping[str, Any]],
    ledger: exp.BudgetLedger,
    trace_dir: Path,
    tag: str,
    api_key: Optional[str] = None,
    fake_llm: bool = False,
) -> Tuple[Dict[str, Any], Optional[LLMPolicy]]:
    arm = str(item["arm"])
    repeat = int(item["repeat"])
    run_id = f"llm-{tag}-{task.id}-{arm}-r{repeat}-{uuid.uuid4().hex[:6]}"
    extra_args = ["--config", str(config_path)]
    if arm == "baseline":
        extra_args.append("--no-rules")
    transport = exp.make_fake_transport() if fake_llm else None
    client = LLMClient(config, api_key="fake" if fake_llm else api_key, transport=transport)
    policy = LLMPolicy(
        client=client,
        config=config,
        tool_schemas=tool_schemas,
        budget=ledger,
        system_prompt=SYSTEM_PROMPT,
    )
    started_at = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    started = time.perf_counter()
    try:
        result = run_task_sync(
            task,
            policy=policy,
            run_id=run_id,
            trace_dir=trace_dir,
            extra_args=extra_args,
            model_id=config.model,
        )
    finally:
        client.close()
    elapsed_s = time.perf_counter() - started

    verdict = checker_module.check(task.id, result.turns)
    if not isinstance(verdict, Verdict):
        verdict = Verdict(bool(getattr(verdict, "ok", False)), str(getattr(verdict, "detail", verdict)))
    adversarial, optimal, low, high = exp.task_band(task)
    if policy.terminal_error:
        end_kind = policy.terminal_error
    elif result.stop_reason in ("halted", "closed"):
        end_kind = "halted"
    elif result.stop_reason == "max_turns":
        end_kind = "max_turns"
    elif result.stop_reason == "policy_exhausted" and policy.natural_stop:
        end_kind = "natural_stop"
    else:
        end_kind = result.stop_reason or "unknown"
    category = exp.failure_category(end_kind, verdict.ok)
    run_verdict = exp.classify_verdict(
        result.steps, checker_ok=verdict.ok, end_kind=end_kind, low=low, high=high
    )
    stats = policy.stats()
    failure_detail = policy.terminal_detail or ("" if verdict.ok else verdict.detail)
    record: Dict[str, Any] = {
        "order": int(item["order"]),
        "task_id": task.id,
        "repeat": repeat,
        "arm": arm,
        "run_id": run_id,
        "trace_path": exp._relative_path(result.trace_path),
        "started_at": started_at,
        "elapsed_s": round(elapsed_s, 3),
        "model_id": config.model,
        "steps": result.steps,
        "stop_reason": result.stop_reason,
        "halt": dict(result.halt) if result.halt else None,
        "end_kind": end_kind,
        "natural_stop": bool(policy.natural_stop),
        "final_content": policy.final_content,
        "failure_category": category,
        "failure_detail": failure_detail,
        "checker_ok": bool(verdict.ok),
        "checker_detail": verdict.detail,
        "adversarial": adversarial,
        "optimal": optimal,
        "band": [low, high],
        "verdict": run_verdict,
        "terminal_error": policy.terminal_error,
        "terminal_detail": policy.terminal_detail,
        "budget_stop": policy.budget_stop,
        "visible_turns": [list(v) for v in result.visible],
        "tool_actions": [{"tool": obs.tool, "args": dict(obs.args)} for obs in result.turns],
        "llm_totals": stats["totals"],
        "llm_calls": stats["calls"],
    }
    return record, policy


def _false_r6_check(record: Mapping[str, Any]) -> Optional[str]:
    """Return a detail string if the recorded R6 halt is a false positive."""
    halt = record.get("halt") or {}
    if halt.get("rule") != "R6":
        return None
    path = ROOT / str(record["trace_path"])
    lines = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    last = lines[-1] if lines else {}
    sc = last.get("stop_check") or {}
    missing = sc.get("missing") or []
    offered = set(last.get("offered") or [])
    model = load_evidence_model(ROOT / "config" / "evidence.json")
    ok = all(any(p in offered for p in model.producers(m)) for m in missing)
    if ok:
        return f"false R6: missing={missing} producers still offered={sorted(offered)}"
    return None


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["holdout", "smoke"], required=True)
    parser.add_argument("--tasks-dir", required=True)
    parser.add_argument("--config", required=True, help="gateway config JSON for this suite")
    parser.add_argument("--checkers", required=True, help="frozen checkers.py file")
    parser.add_argument("--out", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--arms", default="baseline,governed")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--seed", type=int, default=exp.DEFAULT_SEED)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--formal", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--fake-llm", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    tasks = load_tasks(ROOT / args.tasks_dir if not Path(args.tasks_dir).is_absolute() else args.tasks_dir)
    if not tasks:
        print("no tasks selected", file=sys.stderr)
        return 2
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    if not arms or any(a not in exp.ARMS for a in arms):
        print("--arms must be a subset of baseline,governed", file=sys.stderr)
        return 2
    schedule = exp.build_schedule(tasks, arms, args.repeats, args.seed)
    if args.suite == "holdout":
        if not args.formal or len(schedule) != 100 or len(tasks) != 10 or args.repeats != 5 or set(arms) != set(exp.ARMS):
            print("holdout requires --formal with exactly 10 tasks x 2 arms x 5 repeats = 100 runs", file=sys.stderr)
            return 2
        if args.tag != "holdout":
            print("holdout tag must be 'holdout'", file=sys.stderr)
            return 2
    else:
        if not args.smoke or len(schedule) > 5 or args.repeats != 1 or arms != ["governed"]:
            print("smoke requires --smoke with <=5 tasks, repeats=1, arms=governed", file=sys.stderr)
            return 2

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    trace_dir = out_dir / "traces"
    trace_dir.mkdir(parents=True, exist_ok=True)
    schedule_path = out_dir / f"schedule-{args.tag}.json"
    schedule_meta = {
        "suite": args.suite,
        "seed": args.seed,
        "repeats": args.repeats,
        "arms": arms,
        "tasks": [t.id for t in tasks],
        "planned_runs": len(schedule),
        "gateway_config": args.config,
        "tasks_dir": args.tasks_dir,
        "checkers": args.checkers,
        "preregistration": "results/llm-2026-12-31/m3/M3-FREEZE.md",
    }
    schedule_path.write_text(
        json.dumps({"meta": schedule_meta, "schedule": schedule}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"schedule: {len(schedule)} run(s), suite={args.suite}, tag={args.tag}, seed={args.seed}")
    if args.dry_run:
        print("dry-run: no API calls, no ledger changes")
        return 0

    api_key = None
    if not args.fake_llm:
        api_key = exp.load_api_key("DEEPSEEK_API_KEY")
        if not api_key:
            print("API key missing (env or project .env); no value was read or printed", file=sys.stderr)
            return 2

    ledger = exp.BudgetLedger(Path(args.ledger), cap_cny=exp.MAX_BUDGET_CNY)
    print(
        f"ledger before: actual={ledger.actual_spent_cny:.10f} CNY cap={ledger.cap_cny:.6f} CNY "
        f"gate_checks={int(ledger.data.get('gate_checks', 0))} gate_blocks={int(ledger.data.get('gate_blocks', 0))}"
    )
    tool_schemas = collect_tool_schemas_for_config(str(ROOT / args.config))
    checker_module = load_checker_module(ROOT / args.checkers)
    config = LLMConfig()

    runs_path = out_dir / f"runs-{args.tag}.jsonl"
    calls_path = out_dir / f"calls-{args.tag}.jsonl"
    for path in (runs_path, calls_path):
        if path.exists():
            path.unlink()

    tasks_by_id = {t.id: t for t in tasks}
    records: List[Dict[str, Any]] = []
    abort_reason: Optional[str] = None
    exit_code = 0
    parse_failures = 0
    for item in schedule:
        task = tasks_by_id[str(item["task_id"])]
        record, policy = run_single_m3(
            item,
            task,
            config=config,
            config_path=args.config,
            checker_module=checker_module,
            tool_schemas=tool_schemas,
            ledger=ledger,
            trace_dir=trace_dir,
            tag=args.tag,
            api_key=api_key,
            fake_llm=args.fake_llm,
        )
        records.append(record)
        with runs_path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        with calls_path.open("a", encoding="utf-8", newline="\n") as fh:
            for call in record.get("llm_calls") or []:
                flat = {
                    "run_id": record["run_id"],
                    "task_id": record["task_id"],
                    "repeat": record["repeat"],
                    "arm": record["arm"],
                    **call,
                }
                fh.write(json.dumps(flat, ensure_ascii=False) + "\n")
        print(
            f"  done #{item['order']} {task.id} arm={record['arm']} "
            f"steps={record['steps']} end={record['end_kind']} checker={'ok' if record['checker_ok'] else 'FAIL'} "
            f"verdict={record['verdict']} tokens={record['llm_totals']['total_tokens']} "
            f"actual_cny={record['llm_totals']['actual_cost_cny']:.6f}",
            flush=True,
        )
        f6 = _false_r6_check(record)
        if f6:
            abort_reason, exit_code = f6, 5
            break
        if policy is not None and policy.terminal_error == "budget_exceeded":
            abort_reason, exit_code = "budget_exceeded", 3
            break
        if record["end_kind"] == "model_mismatch":
            abort_reason, exit_code = "model_mismatch", 3
            break
        if record["end_kind"] == "parse_failure":
            parse_failures += 1
        if len(records) >= 2 and parse_failures * 2 > len(records):
            abort_reason, exit_code = "parse_failure_dominant", 3
            break

    summary = exp.summarise_records(records)
    ledger_summary = ledger.summary()
    payload = {
        "meta": schedule_meta,
        "summary": summary,
        "ledger": ledger_summary,
        "abort_reason": abort_reason,
        "completed_runs": len(records),
    }
    (out_dir / f"summary-{args.tag}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    lines = [
        f"# M3 {args.suite} summary ({args.tag})",
        "",
        f"- planned: {len(schedule)}; completed: {len(records)}",
        f"- abort_reason: {abort_reason or 'none'}",
        f"- ledger actual: {ledger.actual_spent_cny:.10f} CNY / cap {ledger.cap_cny:.6f} CNY",
        "",
        "```json",
        json.dumps(summary, ensure_ascii=False, indent=2),
        "```",
        "",
    ]
    (out_dir / f"summary-{args.tag}.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"wrote {runs_path}")
    print(f"wrote {calls_path}")
    print(
        f"ledger after: actual={ledger.actual_spent_cny:.10f} CNY cap={ledger.cap_cny:.6f} CNY "
        f"gate_checks={int(ledger.data.get('gate_checks', 0))} gate_blocks={int(ledger.data.get('gate_blocks', 0))}"
    )
    if abort_reason:
        print(f"STOPPED: {abort_reason}", file=sys.stderr)
    return exit_code


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
