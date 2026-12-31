"""M1/M2: real-LLM two-arm experiment harness with a pre-call budget gate.

    python scripts/experiment_llm.py --only t01 --repeats 1 --tag smoke

What it does
------------
For each scheduled (task, repeat, arm) run it calls ``agent.loop.run_task``
with a fresh ``agent.llm_policy.LLMPolicy`` (OpenAI-compatible DeepSeek Chat
Completions).  The only difference between the arms is the gateway stop-rule
switch: ``baseline`` passes ``--no-rules``; ``governed`` installs R1/R2/R3/R4/R6.
The task set, upstream seed data, gating, system prompt, model parameters and
checker are identical across arms.

Safety / accounting
-------------------
* Full 200-run formal schedule (20 tasks x 2 arms x 5 repeats) requires the
  explicit ``--formal`` flag; without it the script refuses to run more than 2
  runs so a mistyped command cannot spend money.
* ``BudgetLedger`` (schema v2) keeps one cumulative CNY total across
  M1+M1.5+M2 in one ledger file: the actual usage total (peak price, from API
  usage fields).  Before each request the gate compares ``actual_spent_cny``
  plus that single in-flight request's conservative estimate (peak price, all
  input cache-miss, UTF-8 body bytes + 256 as prompt-token bound, max_tokens as
  output bound) against the cap; the estimate is never accumulated.  If the
  projected value exceeds the cap the request is not sent and the run stops;
  after a response only its usage actual is added.  A failed request without
  usage adds zero.
* ``--fake-llm`` replaces the HTTP transport with a deterministic in-process
  mock (httpx2.MockTransport) for offline self-tests: no network, no key, no
  money; its ledger defaults to a separate offline file.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import random
import statistics
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx2  # noqa: E402

from agent import load_tasks  # noqa: E402
from agent.llm_policy import (  # noqa: E402
    DEFAULT_MODEL,
    LLMClient,
    LLMConfig,
    LLMPolicy,
    PRICE_CNY_PER_M,
    SYSTEM_PROMPT,
    collect_tool_schemas,
    encode_tool_name,
    estimate_request_cost_cny,
    extract_usage,
    load_api_key,
    usage_cost_cny,
)
from agent.loop import run_task_sync  # noqa: E402
from agent.tasks import TaskSpec  # noqa: E402
from gateway.metrics import ADVERSARIAL_PENALTY  # noqa: E402
from tasks.checkers import answers_from_turns, check  # noqa: E402

MAX_BUDGET_CNY = 50.0
DEFAULT_SEED = 20261231
DEFAULT_REPEATS = 5
ARMS = ("baseline", "governed")
TERMINAL_KINDS = (
    "api_error",
    "parse_failure",
    "truncated",
    "model_mismatch",
    "budget_exceeded",
)

#: Deterministic fake usage for offline self-tests (never used for real runs).
FAKE_USAGE = {
    "prompt_tokens": 600,
    "completion_tokens": 40,
    "total_tokens": 640,
    "prompt_cache_hit_tokens": 200,
    "prompt_cache_miss_tokens": 400,
}


class BudgetExceeded(RuntimeError):
    """Raised by BudgetLedger when actual cumulative + request estimate exceeds the cap."""

    def __init__(self, message: str, info: Dict[str, Any]) -> None:
        super().__init__(message)
        self.info = info


LEDGER_SCHEMA_V1 = "mcp-gateway-llm-budget-ledger-v1"
LEDGER_SCHEMA_V2 = "mcp-gateway-llm-budget-ledger-v2"


class BudgetLedger:
    """Schema v2: cumulative actual usage + per-request estimate gate (never accumulated)."""

    def __init__(
        self,
        path: Optional[Path],
        cap_cny: float = MAX_BUDGET_CNY,
        *,
        persist: bool = True,
    ) -> None:
        if cap_cny <= 0:
            raise ValueError("budget cap must be > 0")
        if cap_cny > MAX_BUDGET_CNY + 1e-12:
            raise ValueError(
                f"budget cap {cap_cny} exceeds the owner cap {MAX_BUDGET_CNY} CNY"
            )
        self.path = Path(path) if path is not None else None
        self.persist = persist and self.path is not None
        self.data: Dict[str, Any] = {
            "schema": LEDGER_SCHEMA_V2,
            "budget_cap_cny": float(cap_cny),
            "actual_spent_cny": 0.0,
            "actual_responses": 0,
            "gate_checks": 0,
            "gate_blocks": 0,
            "last_request_estimate_cny": None,
            "last_gate_check": None,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "prompt_cache_hit_tokens": 0,
            "prompt_cache_miss_tokens": 0,
            "migration_history": [],
            "notes": [
                "v2 accounting: the pre-call gate checks actual_spent_cny + the "
                "current request's conservative estimate against budget_cap_cny. "
                "Estimates are never accumulated; only usage-based actual cost is "
                "added after a response. Requests failing without usage add 0."
            ],
            "updated_at": None,
        }
        migrated = False
        if self.path is not None and self.path.exists():
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            loaded_schema = loaded.get("schema")
            if loaded_schema == LEDGER_SCHEMA_V1 or (
                loaded_schema != LEDGER_SCHEMA_V2
                and "conservative_spent_cny" in loaded
            ):
                self._migrate_v1(loaded)
                migrated = True
            else:
                for key in self.data:
                    if key in loaded and key != "schema":
                        self.data[key] = loaded[key]
                # Never raise the previously persisted cap: the cap can only shrink.
                self.data["budget_cap_cny"] = min(
                    float(self.data.get("budget_cap_cny", cap_cny)), float(cap_cny)
                )
        self.cap_cny = float(self.data["budget_cap_cny"])
        if migrated:
            self._save()

    def _migrate_v1(self, loaded: Mapping[str, Any]) -> None:
        """Void v1's accumulated conservative pre-deductions, keep usage actuals."""
        now = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
        before = {
            "schema": loaded.get("schema"),
            "conservative_spent_cny": float(loaded.get("conservative_spent_cny", 0.0)),
            "actual_spent_cny": float(loaded.get("actual_spent_cny", 0.0)),
            "conservative_requests": int(loaded.get("conservative_requests", 0)),
            "actual_responses": int(loaded.get("actual_responses", 0)),
            "prompt_tokens": int(loaded.get("prompt_tokens", 0)),
            "completion_tokens": int(loaded.get("completion_tokens", 0)),
            "prompt_cache_hit_tokens": int(loaded.get("prompt_cache_hit_tokens", 0)),
            "prompt_cache_miss_tokens": int(loaded.get("prompt_cache_miss_tokens", 0)),
        }
        actual = before["actual_spent_cny"]
        old_conservative = before["conservative_spent_cny"]
        self.data["budget_cap_cny"] = min(
            float(loaded.get("budget_cap_cny", self.data["budget_cap_cny"])),
            float(self.data["budget_cap_cny"]),
        )
        self.data["actual_spent_cny"] = actual
        self.data["actual_responses"] = before["actual_responses"]
        for key in (
            "prompt_tokens",
            "completion_tokens",
            "prompt_cache_hit_tokens",
            "prompt_cache_miss_tokens",
        ):
            self.data[key] = before[key]
        migration = {
            "migrated_at": now,
            "from_schema": loaded.get("schema") or LEDGER_SCHEMA_V1,
            "to_schema": LEDGER_SCHEMA_V2,
            "reason": "M1.5 budget ledger reconciliation",
            "before": before,
            "after": {
                "actual_spent_cny": actual,
                "actual_responses": before["actual_responses"],
                "gate_checks": 0,
                "gate_blocks": 0,
                "conservative_spent_cny": None,
            },
            "voided_conservative_pre_deductions_cny": round(old_conservative, 10),
            "reconciliation_difference_cny": round(old_conservative - actual, 10),
            "note": (
                f"v1 kept conservative_spent_cny={old_conservative:.6f} "
                f"(pre-deducted across {before['conservative_requests']} requests) "
                f"alongside actual_spent_cny={actual:.10f} ({before['actual_responses']} "
                f"usage responses). v2 voids the {old_conservative:.6f} CNY estimate "
                f"view (difference {old_conservative - actual:.7f} CNY, including "
                "2 HTTP 400 preflight requests with zero usage) and carries over only "
                f"actual_spent_cny={actual:.10f} CNY and the token counters."
            ),
        }
        self.data["migration_history"] = list(self.data.get("migration_history") or []) + [
            migration
        ]
        self.data["notes"] = list(self.data.get("notes") or []) + [
            f"{now}: migrated {migration['from_schema']} -> {LEDGER_SCHEMA_V2}: "
            f"before conservative_spent_cny={old_conservative:.6f}, "
            f"actual_spent_cny={actual:.10f}, "
            f"conservative_requests={before['conservative_requests']}, "
            f"actual_responses={before['actual_responses']}; after "
            f"actual_spent_cny={actual:.10f} (usage actual only), old conservative "
            f"pre-deductions {old_conservative:.6f} voided "
            f"(difference {old_conservative - actual:.7f}); token counters retained."
        ]

    @property
    def actual_spent_cny(self) -> float:
        return float(self.data["actual_spent_cny"])

    def _save(self) -> None:
        self.data["updated_at"] = _dt.datetime.now(_dt.timezone.utc).isoformat(
            timespec="seconds"
        )
        if not self.persist or self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        tmp.replace(self.path)

    def before_request(self, payload: Mapping[str, Any], estimated_cny: float) -> None:
        actual = self.actual_spent_cny
        estimate = float(estimated_cny)
        projected = actual + estimate
        allowed = projected <= self.cap_cny + 1e-12
        check = {
            "at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
            "actual_spent_cny": round(actual, 10),
            "request_estimate_cny": round(estimate, 10),
            "projected_cny": round(projected, 10),
            "cap_cny": self.cap_cny,
            "allowed": allowed,
        }
        self.data["gate_checks"] = int(self.data.get("gate_checks", 0)) + 1
        self.data["last_request_estimate_cny"] = round(estimate, 10)
        self.data["last_gate_check"] = check
        if not allowed:
            self.data["gate_blocks"] = int(self.data.get("gate_blocks", 0)) + 1
            self._save()
            info = {
                "view": "actual_plus_request_estimate",
                "phase": "before_request",
                "actual_spent_cny": round(actual, 10),
                "request_estimate_cny": round(estimate, 10),
                "projected_cny": round(projected, 10),
                "cap_cny": self.cap_cny,
            }
            raise BudgetExceeded(
                "budget gate would exceed cap: actual "
                f"{actual:.8f} + request estimate {estimate:.8f} > "
                f"{self.cap_cny:.8f} CNY; request not sent",
                info,
            )
        self._save()

    def after_response(self, usage_raw: Mapping[str, Any], actual_cny: float) -> None:
        parsed = extract_usage(usage_raw)
        self.data["actual_spent_cny"] = self.actual_spent_cny + float(actual_cny)
        self.data["actual_responses"] = int(self.data["actual_responses"]) + 1
        self.data["prompt_tokens"] = int(self.data["prompt_tokens"]) + parsed["prompt_tokens"]
        self.data["completion_tokens"] = int(self.data["completion_tokens"]) + parsed[
            "completion_tokens"
        ]
        self.data["prompt_cache_hit_tokens"] = int(
            self.data["prompt_cache_hit_tokens"]
        ) + parsed["prompt_cache_hit_tokens"]
        self.data["prompt_cache_miss_tokens"] = int(
            self.data["prompt_cache_miss_tokens"]
        ) + parsed["prompt_cache_miss_tokens"]
        self._save()
        if self.actual_spent_cny > self.cap_cny + 1e-12:
            info = {
                "view": "actual_usage",
                "phase": "after_response",
                "actual_spent_cny": round(self.actual_spent_cny, 10),
                "request_actual_cny": round(float(actual_cny), 10),
                "cap_cny": self.cap_cny,
            }
            raise BudgetExceeded(
                "actual usage exceeded cap: "
                f"{self.actual_spent_cny:.8f} > {self.cap_cny:.8f} CNY",
                info,
            )

    def summary(self) -> Dict[str, Any]:
        return dict(self.data)


def build_schedule(
    tasks: Sequence[TaskSpec], arms: Sequence[str], repeats: int, seed: int
) -> List[Dict[str, Any]]:
    """Interleave the two arms per (task, repeat) with a fixed RNG seed."""
    rng = random.Random(seed)
    schedule: List[Dict[str, Any]] = []
    order = 0
    for task in tasks:
        for repeat in range(1, repeats + 1):
            pair = list(arms)
            rng.shuffle(pair)
            for arm in pair:
                order += 1
                schedule.append(
                    {
                        "order": order,
                        "task_id": task.id,
                        "repeat": repeat,
                        "arm": arm,
                    }
                )
    return schedule


def quantile(sorted_values: Sequence[float], q: float) -> float:
    if not sorted_values:
        return float("nan")
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    pos = (len(sorted_values) - 1) * q
    low = int(math.floor(pos))
    high = int(math.ceil(pos))
    if low == high:
        return float(sorted_values[low])
    frac = pos - low
    return float(sorted_values[low] * (1 - frac) + sorted_values[high] * frac)


def median_iqr(values: Sequence[float]) -> Dict[str, Any]:
    vals = sorted(float(v) for v in values)
    if not vals:
        return {"n": 0, "median": None, "q1": None, "q3": None, "iqr": None}
    med = statistics.median(vals)
    q1 = quantile(vals, 0.25)
    q3 = quantile(vals, 0.75)
    return {
        "n": len(vals),
        "median": med,
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
    }


def task_band(task: TaskSpec) -> Tuple[bool, int, int, int]:
    adversarial = not task.required_evidence
    optimal = int(task.optimal_steps or 0)
    centre = optimal + (ADVERSARIAL_PENALTY if adversarial else 0)
    return adversarial, optimal, max(0, centre - 1), centre + 1


def classify_verdict(
    steps: int, *, checker_ok: bool, end_kind: str, low: int, high: int
) -> str:
    """Pre-registered early / late / right rule (PREREGISTRATION section 6)."""
    if (not checker_ok) or steps < low:
        return "early"
    if steps > high or end_kind == "max_turns":
        return "late"
    return "right"


def failure_category(end_kind: str, checker_ok: bool) -> str:
    if end_kind in TERMINAL_KINDS:
        return end_kind
    if end_kind == "max_turns":
        return "max_turns"
    if not checker_ok:
        return "checker_fail"
    return "ok"


def _fake_llm_response(call_seq: int, payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Deterministic scripted responses for t01 (offline pipeline self-test)."""
    messages = payload.get("messages") or []
    tools = payload.get("tools") or []
    offered = [
        (t.get("function") or {}).get("name")
        for t in tools
        if isinstance(t, Mapping)
    ]
    offered_set = {n for n in offered if isinstance(n, str)}

    def pick(name: str) -> Optional[str]:
        encoded = encode_tool_name(name)
        return encoded if encoded in offered_set else (offered[0] if offered else None)

    tool_messages = [m for m in messages if isinstance(m, Mapping) and m.get("role") == "tool"]
    tool_names: List[str] = []
    for message in messages:
        if isinstance(message, Mapping) and message.get("role") == "assistant":
            for call in message.get("tool_calls") or []:
                fn = call.get("function") or {}
                tool_names.append(str(fn.get("name")))

    tool_call: Optional[Dict[str, Any]] = None
    content = ""
    if call_seq == 1:
        name = pick("sqlite.list_tables")
        if name:
            tool_call = {"name": name, "arguments": "{}"}
    elif call_seq == 2:
        name = pick("sqlite.query")
        if name:
            tool_call = {
                "name": name,
                "arguments": json.dumps(
                    {
                        "sql": "select id, repo, severity from incidents where resolved_at is null order by id",
                        "limit": 50,
                    }
                ),
            }
    elif call_seq == 3:
        name = pick("sqlite.query")
        repos: List[str] = []
        if tool_messages:
            try:
                data = json.loads(str(tool_messages[-1].get("content") or ""))
                for row in data.get("rows") or []:
                    if isinstance(row, Mapping) and row.get("repo"):
                        repos.append(str(row["repo"]))
            except Exception:
                repos = []
        repos = sorted(set(repos))
        quoted = ", ".join("'" + r.replace("'", "''") + "'" for r in repos)
        sql = (
            f"select name, stars from repos where name in ({quoted}) order by name"
            if repos
            else "select name, stars from repos order by stars desc"
        )
        if name:
            tool_call = {"name": name, "arguments": json.dumps({"sql": sql, "limit": 50})}
    elif call_seq == 4:
        # Same query again: governed should already have halted at R4 after call 3;
        # baseline executes this duplicate call (R1 target), then sees the final answer.
        name = pick("sqlite.query")
        if name and encode_tool_name("sqlite.query") in tool_names:
            tool_call = {
                "name": name,
                "arguments": json.dumps(
                    {
                        "sql": "select id, repo, severity from incidents where resolved_at is null order by id",
                        "limit": 50,
                    }
                ),
            }
    if tool_call is None:
        content = "Done: all unresolved incidents and their repository star counts are in the tool results."
        message: Dict[str, Any] = {"role": "assistant", "content": content}
        finish = "stop"
    else:
        message = {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": f"call_fake_{call_seq}",
                    "type": "function",
                    "function": {
                        "name": tool_call["name"],
                        "arguments": tool_call["arguments"],
                    },
                }
            ],
        }
        finish = "tool_calls"
    return {
        "id": f"chatcmpl-fake-{call_seq}",
        "object": "chat.completion",
        "created": 0,
        "model": DEFAULT_MODEL,
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        "usage": dict(FAKE_USAGE),
    }


def make_fake_transport() -> httpx2.MockTransport:
    state = {"seq": 0}

    def handler(request: httpx2.Request) -> httpx2.Response:
        state["seq"] += 1
        payload = json.loads(request.content.decode("utf-8"))
        return httpx2.Response(200, json=_fake_llm_response(state["seq"], payload))

    return httpx2.MockTransport(handler)


def _relative_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except Exception:
        return str(path)


def run_single(
    item: Mapping[str, Any],
    task: TaskSpec,
    *,
    config: LLMConfig,
    tool_schemas: Mapping[str, Mapping[str, Any]],
    ledger: BudgetLedger,
    trace_dir: Path,
    tag: str,
    api_key: Optional[str] = None,
    fake_llm: bool = False,
) -> Tuple[Dict[str, Any], Optional[LLMPolicy]]:
    arm = str(item["arm"])
    repeat = int(item["repeat"])
    run_id = f"llm-{tag}-{task.id}-{arm}-r{repeat}-{uuid.uuid4().hex[:6]}"
    extra_args = ["--no-rules"] if arm == "baseline" else []
    transport = make_fake_transport() if fake_llm else None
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

    verdict = check(task.id, answers_from_turns(result.turns))
    adversarial, optimal, low, high = task_band(task)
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
    category = failure_category(end_kind, verdict.ok)
    run_verdict = classify_verdict(
        result.steps, checker_ok=verdict.ok, end_kind=end_kind, low=low, high=high
    )
    stats = policy.stats()

    failure_detail = ""
    if policy.terminal_detail:
        failure_detail = policy.terminal_detail
    elif not verdict.ok:
        failure_detail = verdict.detail

    record: Dict[str, Any] = {
        "order": int(item["order"]),
        "task_id": task.id,
        "repeat": repeat,
        "arm": arm,
        "run_id": run_id,
        "trace_path": _relative_path(result.trace_path),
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
        "tool_actions": [
            {"tool": obs.tool, "args": dict(obs.args)} for obs in result.turns
        ],
        "llm_totals": stats["totals"],
        "llm_calls": stats["calls"],
    }
    return record, policy


def _arm_summary(records: Sequence[Mapping[str, Any]], arm: str) -> Dict[str, Any]:
    rows = [r for r in records if r["arm"] == arm]
    total = len(rows)
    passed = sum(1 for r in rows if r.get("checker_ok"))
    natural = sum(1 for r in rows if r.get("natural_stop"))
    early = sum(1 for r in rows if r.get("verdict") == "early")
    late = sum(1 for r in rows if r.get("verdict") == "late")
    right = sum(1 for r in rows if r.get("verdict") == "right")
    categories: Dict[str, int] = {}
    for r in rows:
        cat = str(r.get("failure_category"))
        categories[cat] = categories.get(cat, 0) + 1
    rules: Dict[str, int] = {}
    halt_states: Dict[str, int] = {}
    for r in rows:
        halt = r.get("halt") or {}
        rule = str(halt.get("rule") or "none")
        rules[rule] = rules.get(rule, 0) + 1
        state = str(halt.get("state") or ("HALTED" if r.get("end_kind") == "halted" else "none"))
        halt_states[state] = halt_states.get(state, 0) + 1

    steps = [r["steps"] for r in rows]
    latencies: List[float] = []
    for r in rows:
        for c in r.get("llm_calls") or []:
            latencies.append(float(c.get("latency_ms") or 0.0))
    totals = {
        "prompt_tokens": sum(int(r["llm_totals"].get("prompt_tokens") or 0) for r in rows),
        "completion_tokens": sum(
            int(r["llm_totals"].get("completion_tokens") or 0) for r in rows
        ),
        "total_tokens": sum(int(r["llm_totals"].get("total_tokens") or 0) for r in rows),
        "prompt_cache_hit_tokens": sum(
            int(r["llm_totals"].get("prompt_cache_hit_tokens") or 0) for r in rows
        ),
        "prompt_cache_miss_tokens": sum(
            int(r["llm_totals"].get("prompt_cache_miss_tokens") or 0) for r in rows
        ),
        "model_requests": sum(
            int(r["llm_totals"].get("model_requests") or 0) for r in rows
        ),
        "actual_cost_cny": round(
            sum(float(r["llm_totals"].get("actual_cost_cny") or 0.0) for r in rows), 8
        ),
        "estimated_cost_cny": round(
            sum(float(r["llm_totals"].get("estimated_cost_cny") or 0.0) for r in rows),
            8,
        ),
    }
    return {
        "arm": arm,
        "planned_runs": total,
        "completed_runs": total,
        "checker_pass": {"num": passed, "den": total},
        "natural_stop": {"num": natural, "den": total},
        "early_misstop": {"num": early, "den": total},
        "late_stop": {"num": late, "den": total},
        "right": {"num": right, "den": total},
        "failure_categories": categories,
        "halt_rules": rules,
        "halt_states": halt_states,
        "steps": median_iqr(steps),
        "steps_values": steps,
        "request_latency_ms": median_iqr(latencies),
        "tokens": totals,
    }


def summarise_records(records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    arms = {}
    for arm in ARMS:
        if any(r["arm"] == arm for r in records):
            arms[arm] = _arm_summary(records, arm)

    paired: Dict[str, Any] = {}
    if "baseline" in arms and "governed" in arms:
        by_task_arm: Dict[Tuple[str, str], List[int]] = {}
        for r in records:
            by_task_arm.setdefault((r["task_id"], r["arm"]), []).append(int(r["steps"]))
        task_ids = sorted({r["task_id"] for r in records})
        diffs: List[float] = []
        per_task: Dict[str, Dict[str, Any]] = {}
        for tid in task_ids:
            base = by_task_arm.get((tid, "baseline"))
            gov = by_task_arm.get((tid, "governed"))
            if base and gov:
                b = statistics.median(base)
                g = statistics.median(gov)
                diffs.append(g - b)
                per_task[tid] = {"baseline_median": b, "governed_median": g, "diff": g - b}
            else:
                per_task[tid] = {
                    "baseline_median": statistics.median(base) if base else None,
                    "governed_median": statistics.median(gov) if gov else None,
                    "diff": None,
                }
        if diffs:
            paired = {
                "paired_task_median_call_diff": median_iqr(diffs),
                "per_task": per_task,
            }
    return {"arms": arms, "paired": paired}


def _fmt_num(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def render_markdown(
    records: Sequence[Mapping[str, Any]],
    summary: Mapping[str, Any],
    *,
    tag: str,
    config: LLMConfig,
    ledger_summary: Mapping[str, Any],
    schedule_meta: Mapping[str, Any],
    fake_llm: bool,
    abort_reason: Optional[str],
    planned_total: int,
) -> str:
    lines: List[str] = []
    if fake_llm:
        lines += [
            "> **SYNTHETIC FAKE LLM — OFFLINE SELF-TEST ONLY, NOT EXPERIMENT DATA**",
            "",
        ]
    lines += [
        f"# Real-LLM experiment summary — tag `{tag}` (generated)",
        "",
        f"- Generated: {_dt.datetime.now(_dt.timezone.utc).isoformat(timespec='seconds')}",
        "- Preregistration: `results/llm-2026-12-31/PREREGISTRATION.md`",
        f"- Arms: baseline = `--no-rules` (empty controller); governed = R1/R2/R3/R4/R6",
        f"- Model: `{config.model}` @ `{config.base_url}` | thinking=`{config.thinking}` | temperature={config.temperature} | tool_choice=`{config.tool_choice}` | max_tokens={config.max_tokens}",
        f"- Order seed: {schedule_meta['seed']} | repeats={schedule_meta['repeats']} | tasks={','.join(schedule_meta['tasks'])} | planned runs={planned_total} | completed runs={len(records)}",
        f"- Abort reason: {abort_reason or 'none'}",
        "",
        "## Per-run raw rows",
        "",
        "| order | task | rep | arm | steps | end_kind | checker | verdict | model_req | tokens hit/miss/out | latency med ms | actual CNY | est CNY | halt rule | failure |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in records:
        calls = r.get("llm_calls") or []
        lats = [float(c.get("latency_ms") or 0.0) for c in calls]
        lat_med = statistics.median(lats) if lats else 0.0
        tot = r["llm_totals"]
        hit = int(tot.get("prompt_cache_hit_tokens") or 0)
        miss = int(tot.get("prompt_cache_miss_tokens") or 0)
        out = int(tot.get("completion_tokens") or 0)
        rule = (r.get("halt") or {}).get("rule") or "—"
        failure = r.get("failure_category") or ""
        detail = r.get("failure_detail") or ""
        if detail:
            failure = f"{failure}: {detail[:100]}".replace("|", "/")
        lines.append(
            f"| {r['order']} | {r['task_id']} | {r['repeat']} | {r['arm']} | {r['steps']} "
            f"| {r['end_kind']} | {'ok' if r['checker_ok'] else 'FAIL'} | {r['verdict']} "
            f"| {tot.get('model_requests', 0)} | {hit}/{miss}/{out} | {lat_med:.1f} "
            f"| {float(tot.get('actual_cost_cny') or 0):.6f} | {float(tot.get('estimated_cost_cny') or 0):.6f} "
            f"| {rule} | {failure} |"
        )

    lines += ["", "## Per-arm aggregates (median ± IQR; ratios are num/den with planned denominator)", ""]
    lines += [
        "| metric | baseline | governed |",
        "|---|---|---|",
    ]
    arms = summary["arms"]
    b = arms.get("baseline")
    g = arms.get("governed")

    def cell(arm_data: Optional[Mapping[str, Any]], fn: Any) -> str:
        return fn(arm_data) if arm_data else "—"

    def ratio(key: str) -> Any:
        return lambda a: f"{a[key]['num']}/{a[key]['den']} ({a[key]['num'] / a[key]['den']:.1%})" if a[key]["den"] else f"0/0"

    def steps_str(a: Mapping[str, Any]) -> str:
        s = a["steps"]
        return f"{_fmt_num(s['median'], 2)} (IQR {_fmt_num(s['iqr'], 2)}; n={s['n']})"

    def lat_str(a: Mapping[str, Any]) -> str:
        s = a["request_latency_ms"]
        return f"{_fmt_num(s['median'], 1)} (IQR {_fmt_num(s['iqr'], 1)}; n={s['n']})"

    def tokens_str(a: Mapping[str, Any]) -> str:
        t = a["tokens"]
        return (
            f"prompt {t['prompt_tokens']} (hit {t['prompt_cache_hit_tokens']} / miss {t['prompt_cache_miss_tokens']}), "
            f"out {t['completion_tokens']}, total {t['total_tokens']}, req {t['model_requests']}"
        )

    row_fns = [
        ("completed / planned", lambda a: f"{a['completed_runs']}/{a['planned_runs']}"),
        ("checker success rate", ratio("checker_pass")),
        ("natural stop proportion", ratio("natural_stop")),
        ("misstop / early rate", ratio("early_misstop")),
        ("stopped late rate", ratio("late_stop")),
        ("stopped right rate", ratio("right")),
        ("steps (tool calls) median (IQR)", steps_str),
        ("token sums", tokens_str),
        ("actual usage cost CNY", lambda a: f"{a['tokens']['actual_cost_cny']:.6f}"),
        ("conservative estimated cost CNY", lambda a: f"{a['tokens']['estimated_cost_cny']:.6f}"),
        ("request latency ms median (IQR)", lat_str),
        ("failure categories", lambda a: json.dumps(a["failure_categories"], ensure_ascii=False)),
        ("halt rules", lambda a: json.dumps(a["halt_rules"], ensure_ascii=False)),
        ("halt states", lambda a: json.dumps(a["halt_states"], ensure_ascii=False)),
    ]
    for label, fn in row_fns:
        lines.append(f"| {label} | {cell(b, fn)} | {cell(g, fn)} |")

    lines += ["", "## Paired task-level call difference", ""]
    paired = summary.get("paired") or {}
    if paired:
        d = paired["paired_task_median_call_diff"]
        lines.append(
            f"- median of per-task `median(governed) − median(baseline)` = **{_fmt_num(d['median'], 2)}** "
            f"(IQR {_fmt_num(d['iqr'], 2)}, n={d['n']} tasks)"
        )
        for tid, v in (paired.get("per_task") or {}).items():
            lines.append(
                f"  - {tid}: baseline median {_fmt_num(v['baseline_median'], 2)} → governed median "
                f"{_fmt_num(v['governed_median'], 2)} (diff {_fmt_num(v['diff'], 2)})"
            )
    else:
        lines.append("- not computed (both arms need at least one run on the same task)")

    lines += [
        "",
        "## Budget ledger snapshot (schema v2: actual cumulative + per-request estimate gate)",
        "",
        "| view | CNY | cap CNY |",
        "|---|---|---|",
        f"| actual usage cumulative (peak prices) | {float(ledger_summary.get('actual_spent_cny', 0)):.10f} | {float(ledger_summary.get('budget_cap_cny', 0)):.6f} |",
        f"| last request conservative estimate (not accumulated) | {float(ledger_summary.get('last_request_estimate_cny') or 0):.6f} | {float(ledger_summary.get('budget_cap_cny', 0)):.6f} |",
        f"| gate checks / pre-call blocks | {int(ledger_summary.get('gate_checks', 0))} / {int(ledger_summary.get('gate_blocks', 0))} | — |",
        "",
        "Gate rule: block before sending when `actual_spent_cny + current request estimate > cap`;"
        " estimates are never accumulated, only usage-based actual cost is added after a response.",
        "Prices: DeepSeek official CNY list price for `deepseek-v4-pro` peak hours"
        " (input cache hit 0.30 / cache miss 9.0 / output 27.0 CNY per 1M tokens),"
        " queried 2026-12-31 from https://api-docs.deepseek.com/zh-cn/quick_start/pricing/ .",
        "Latency is client wall clock per model request including network and retry backoff.",
        "",
    ]
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="experiment_llm", description=__doc__)
    parser.add_argument("--only", default="", help="comma-separated task ids (e.g. t01)")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--arms", default="baseline,governed")
    parser.add_argument(
        "--out",
        default=str(ROOT / "results" / f"llm-{_dt.date.today().isoformat()}"),
        help="result directory (default results/llm-<today>)",
    )
    parser.add_argument("--tag", default="run", help="file suffix tag for this invocation")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument(
        "--budget-cap-cny",
        type=float,
        default=MAX_BUDGET_CNY,
        help="cap in CNY (<= 50; both M1+M2 share one ledger)",
    )
    parser.add_argument("--ledger", default="", help="path of cumulative budget ledger JSON")
    parser.add_argument("--trace-dir", default="", help="gateway trace directory")
    parser.add_argument(
        "--formal",
        action="store_true",
        help="explicitly allow the 200-run formal schedule (20 tasks x 2 arms x 5 repeats)",
    )
    parser.add_argument(
        "--fake-llm",
        action="store_true",
        help="offline self-test: deterministic MockTransport, no network/key/money",
    )
    parser.add_argument("--dry-run", action="store_true", help="print schedule and exit")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--base-url", default="https://api.deepseek.com")
    args = parser.parse_args(argv)

    tasks_all = load_tasks()
    if args.only:
        wanted = {item.strip() for item in args.only.split(",") if item.strip()}
        tasks = [task for task in tasks_all if task.id in wanted]
        missing = wanted - {task.id for task in tasks}
        if missing:
            print(f"unknown task id(s): {', '.join(sorted(missing))}", file=sys.stderr)
            return 2
    else:
        tasks = list(tasks_all)
    if not tasks:
        print("no tasks selected", file=sys.stderr)
        return 2

    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    if not arms or any(a not in ARMS for a in arms):
        print(f"--arms must be a subset of {ARMS}", file=sys.stderr)
        return 2
    if args.repeats < 1:
        print("--repeats must be >= 1", file=sys.stderr)
        return 2

    schedule = build_schedule(tasks, arms, args.repeats, args.seed)
    if args.formal:
        if len(schedule) != 200 or len(tasks) != 20 or args.repeats != 5 or set(arms) != set(ARMS):
            print(
                "--formal requires exactly 20 tasks x 2 arms x 5 repeats = 200 runs",
                file=sys.stderr,
            )
            return 2
    elif len(schedule) > 2:
        print(
            f"refusing to run {len(schedule)} runs without --formal (safety guard: "
            "formal 200-run schedule must be explicit; use --only/--repeats 1 for small checks)",
            file=sys.stderr,
        )
        return 2

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    trace_dir = Path(args.trace_dir) if args.trace_dir else out_dir / "traces"
    trace_dir.mkdir(parents=True, exist_ok=True)

    if args.ledger:
        ledger_path = Path(args.ledger)
    else:
        ledger_path = out_dir / (
            "offline-selftest-ledger.json" if args.fake_llm else "BUDGET_LEDGER.json"
        )

    config = LLMConfig(model=args.model, base_url=args.base_url)
    tasks_by_id = {task.id: task for task in tasks}
    schedule_meta = {
        "seed": args.seed,
        "repeats": args.repeats,
        "arms": arms,
        "tasks": [task.id for task in tasks],
        "planned_runs": len(schedule),
        "preregistration": "results/llm-2026-12-31/PREREGISTRATION.md",
    }
    schedule_path = out_dir / f"schedule-{args.tag}.json"
    schedule_path.write_text(
        json.dumps({"meta": schedule_meta, "schedule": schedule}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )

    print(
        f"schedule: {len(schedule)} run(s), tag={args.tag}, seed={args.seed}, "
        f"arms={','.join(arms)}, repeats={args.repeats}"
    )
    for item in schedule:
        print(
            f"  #{item['order']} {item['task_id']} repeat={item['repeat']} arm={item['arm']}"
        )
    if args.dry_run:
        print("dry-run: no API calls, no ledger changes")
        return 0

    api_key: Optional[str] = None
    if not args.fake_llm:
        api_key = load_api_key(config.api_key_env_var)
        if not api_key:
            print(
                "API key missing: set DEEPSEEK_API_KEY or provide it in the gitignored project .env "
                "(no key value was read or printed)",
                file=sys.stderr,
            )
            return 2

    try:
        ledger = BudgetLedger(ledger_path, cap_cny=args.budget_cap_cny)
    except ValueError as exc:
        print(f"budget cap error: {exc}", file=sys.stderr)
        return 2

    tool_schemas = collect_tool_schemas()

    runs_path = out_dir / f"runs-{args.tag}.jsonl"
    calls_path = out_dir / f"calls-{args.tag}.jsonl"
    # Fresh files per tag (refuse silent mixing of an existing formal dataset).
    for path in (runs_path, calls_path):
        if path.exists():
            path.unlink()

    records: List[Dict[str, Any]] = []
    abort_reason: Optional[str] = None
    exit_code = 0
    parse_failures = 0

    for item in schedule:
        task = tasks_by_id[str(item["task_id"])]
        record, policy = run_single(
            item,
            task,
            config=config,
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
            f"  done #{item['order']} {task.id} {item['arm']} steps={record['steps']} "
            f"end={record['end_kind']} checker={'ok' if record['checker_ok'] else 'FAIL'} "
            f"verdict={record['verdict']} tokens={record['llm_totals']['total_tokens']} "
            f"actual_cny={record['llm_totals']['actual_cost_cny']:.6f}",
            flush=True,
        )

        if policy is not None and policy.terminal_error == "budget_exceeded":
            abort_reason = "budget_exceeded"
            exit_code = 3
            break
        if record["end_kind"] == "model_mismatch":
            abort_reason = "model_mismatch"
            exit_code = 3
            break
        if record["end_kind"] == "parse_failure":
            parse_failures += 1
        if len(records) >= 2 and parse_failures * 2 > len(records):
            abort_reason = "parse_failure_dominant"
            exit_code = 3
            break

    summary = summarise_records(records)
    ledger_summary = ledger.summary()
    markdown = render_markdown(
        records,
        summary,
        tag=args.tag,
        config=config,
        ledger_summary=ledger_summary,
        schedule_meta=schedule_meta,
        fake_llm=args.fake_llm,
        abort_reason=abort_reason,
        planned_total=len(schedule),
    )
    summary_path = out_dir / f"summary-{args.tag}.md"
    summary_path.write_text(markdown, encoding="utf-8", newline="\n")
    print(f"wrote {runs_path}")
    print(f"wrote {calls_path}")
    print(f"wrote {summary_path}")
    print(
        f"ledger: actual={ledger.actual_spent_cny:.10f} CNY, cap={ledger.cap_cny:.6f} CNY, "
        f"gate_checks={int(ledger.data.get('gate_checks', 0))}, "
        f"gate_blocks={int(ledger.data.get('gate_blocks', 0))}"
    )
    if abort_reason:
        print(f"STOPPED: {abort_reason}", file=sys.stderr)
    return exit_code


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
