"""M3 tool-surface scale curve: 30 -> 100 -> 300 tools (synthetic distractors).

Synthetic distractors are generated deterministically and labelled ``synth.``;
they exist only to measure the admission selector's sensitivity to catalogue
size, not to model any real upstream. The base 30 tools are the shipped
``config/gateway.json`` catalogue.

Raw call stream comes from the 20 shipped deterministic tasks run once through
the gateway with gating enabled (zero paid LLM calls). Every turn is replayed
against each catalogue with the same enriched selector at K=5 (config.gating.k),
M=10. Schema size is reported in characters, UTF-8 bytes, and tokens from a real
tokenizer (tiktoken cl100k_base; package/version recorded in output).

    $env:PYTHONPATH = "E:\\mcp-gateway\\var\\m3-tokenizer-cp312"
    .venv\\Scripts\\python.exe scripts/m3_scale_curve.py --out results/llm-2026-12-31/m3/scale
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import uuid
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import gating_demo as gd  # noqa: E402
from agent import load_tasks, run_task_sync  # noqa: E402
from agent.tasks import TaskSpec  # noqa: E402
from gateway.config import load_config  # noqa: E402
from gateway.evidence import load_evidence_model  # noqa: E402
from gateway.registry import ToolEntry  # noqa: E402
from gateway.selector import COLD_START, DEFAULT_K, DEFAULT_M  # noqa: E402
from gateway.transport import result_head  # noqa: E402


SYNTH_DOMAINS = (
    "billing", "calendar", "contacts", "weather", "tickets", "inventory",
    "maps", "mail", "metrics", "alerts", "projects", "storage",
    "hr", "docs", "crm", "payroll", "shipping", "catalog",
)
SYNTH_OPS = (
    "get", "list", "search", "update", "export", "summarize", "reconcile",
    "archive", "schedule", "assign", "tag", "cancel",
)


def build_synthetic_entries(count: int) -> List[ToolEntry]:
    """Deterministic labelled distractors, independent of any task/checker."""
    rng = random.Random(20261231)
    out: List[ToolEntry] = []
    for i in range(count):
        domain = SYNTH_DOMAINS[i % len(SYNTH_DOMAINS)]
        op = SYNTH_OPS[(i // len(SYNTH_DOMAINS)) % len(SYNTH_OPS)]
        name = f"synth.{domain}_{op}_{i:03d}"
        description = (
            f"Synthetic distractor tool #{i:03d}: {op} a {domain} record. "
            "Generated for M3 catalogue-size sensitivity only; no real upstream exists."
        )
        props: Dict[str, Any] = {
            "record_id": {"type": "string", "description": f"{domain} record id"},
        }
        required = ["record_id"]
        if op in ("list", "search"):
            props = {
                "query": {"type": "string", "description": f"filter text for {domain} {op}"},
                "limit": {"type": "integer", "description": "maximum records to return"},
            }
            required = []
        elif op == "update":
            props = {
                "record_id": {"type": "string", "description": f"{domain} record id"},
                "patch": {"type": "object", "description": "fields to change"},
            }
            required = ["record_id", "patch"]
        elif op == "schedule":
            props = {
                "record_id": {"type": "string", "description": f"{domain} record id"},
                "when": {"type": "string", "description": "ISO timestamp"},
            }
        elif op == "assign":
            props = {
                "record_id": {"type": "string", "description": f"{domain} record id"},
                "owner": {"type": "string", "description": "owner handle"},
            }
        input_schema = {
            "type": "object",
            "properties": props,
            "required": required,
            "additionalProperties": False,
        }
        # A stable pseudo-hash is enough for ToolEntry metadata; selector uses
        # description/schema, never schema_hash.
        digest = hashlib.sha256(
            (name + description + json.dumps(input_schema, sort_keys=True)).encode()
        ).hexdigest()
        out.append(
            ToolEntry(
                upstream="synthetic",
                original_name=name,
                exposed_name=name,
                description=description,
                input_schema=input_schema,
                schema_hash=digest,
            )
        )
    rng.shuffle(out)
    # Re-sort by generated index for stable order after shuffle is unnecessary;
    # shuffle above is seeded and preserved as the frozen synthetic order.
    return out


def schema_blob(entry: Any) -> str:
    return json.dumps(entry.to_mcp().model_dump(mode="json"), ensure_ascii=False)


def schema_sizes(entries: Sequence[Any], enc: Any) -> Dict[str, Dict[str, int]]:
    sizes: Dict[str, Dict[str, int]] = {}
    for entry in entries:
        blob = schema_blob(entry)
        sizes[entry.exposed_name] = {
            "chars": len(blob),
            "bytes": len(blob.encode("utf-8")),
            "tokens": len(enc.encode(blob)),
        }
    return sizes


def run_stream(tasks: Sequence[TaskSpec], trace_dir: Path) -> List[gd.Run]:
    runs: List[gd.Run] = []
    for task in tasks:
        run_id = f"scale-{task.id}-{uuid.uuid4().hex[:6]}"
        result = run_task_sync(task, run_id=run_id, trace_dir=trace_dir)
        records = gd._records(result.trace_path)
        runs.append(
            gd.Run(task, result.turns, records, result.trace_path, result.visible)
        )
        print(f"  stream {task.id}: {len(result.turns)} calls, {result.stop_reason}", flush=True)
    return runs


def percentile(sorted_values: Sequence[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    pos = (len(sorted_values) - 1) * p
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--trace-dir", default="")
    parser.add_argument("--only", default="")
    args = parser.parse_args(argv)

    try:
        import tiktoken
        import importlib.metadata as _md
        tiktoken_version = _md.version("tiktoken")
    except Exception as exc:  # pragma: no cover - explicit environment failure
        print(f"tiktoken is required for the real-tokenizer count: {exc}", file=sys.stderr)
        return 2
    enc = tiktoken.get_encoding("cl100k_base")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    trace_dir = Path(args.trace_dir) if args.trace_dir else out / "deterministic-traces"
    trace_dir.mkdir(parents=True, exist_ok=True)

    config = load_config()
    model = load_evidence_model(config.evidence_model)
    gd._MODEL = model
    gd._SUBJECTS = {}
    for ev_type in model.types:
        for producer in model.producers(ev_type):
            gd._SUBJECTS.setdefault(producer, []).append(ev_type)

    tasks = load_tasks()
    if args.only:
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        tasks = [t for t in tasks if t.id in wanted]
    if not tasks:
        print("no tasks", file=sys.stderr)
        return 2

    import anyio

    registry = anyio.run(gd.collect_registry, config)
    base_entries = list(registry.offered)
    if len(base_entries) != 30:
        print(f"expected 30 base tools, got {len(base_entries)}", file=sys.stderr)
        return 2
    synthetic_all = build_synthetic_entries(270)
    catalogs = {
        30: list(base_entries),
        100: list(base_entries) + synthetic_all[:70],
        300: list(base_entries) + synthetic_all,
    }

    runs = run_stream(tasks, trace_dir)
    total_calls = sum(len(r.turns) for r in runs)
    raw_runs_path = out / "scale-runs.jsonl"
    with raw_runs_path.open("w", encoding="utf-8", newline="\n") as fh:
        for run in runs:
            row = {
                "task_id": run.task.id,
                "goal": run.task.goal,
                "required_evidence": list(run.task.required_evidence),
                "turns": [
                    {
                        "tool": obs.tool,
                        "args": dict(obs.args),
                        "is_error": bool(obs.is_error),
                        "result_head": "" if obs.is_error or not obs.blocks else result_head(obs.blocks[0]),
                        "evidence_added": list(record.get("evidence_added") or ()),
                        "live_offered": list(record.get("offered") or ()),
                    }
                    for obs, record in zip(run.turns, run.records)
                ],
            }
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    turns_path = out / "scale-turns.jsonl"
    catalog_sizes_path = out / "catalog-sizes.json"
    results = {
        "tokenizer": {
            "name": "tiktoken cl100k_base (OpenAI BPE encoding, real tokenizer)",
            "package": "tiktoken",
            "version": tiktoken_version,
            "note": "Not DeepSeek's tokenizer; used only for schema size token counts, clearly labelled.",
        },
        "definition": {
            "k": DEFAULT_K,
            "m": DEFAULT_M,
            "index": "enriched",
            "accuracy_at_k": "share of turns in the recorded 20-task deterministic call stream whose chosen tool is inside the K=5 offered window",
            "schema_serialization": "json.dumps(entry.to_mcp().model_dump(mode='json'), ensure_ascii=False) (default separators)",
            "chars": "Python len of that serialized JSON string",
            "bytes": "UTF-8 byte length of that serialized JSON string",
            "tokens": "len(cl100k_base.encode(serialized JSON))",
            "cold_start": "turn 1 of each task shows the full catalogue (Selector cold_start=True)",
            "amortized_total": "sum of offered schema tokens/chars/bytes over all turns (including cold start), divided by number of tasks and number of turns",
            "synthetic_label": "all tools named synth.* with description 'Synthetic distractor tool ... no real upstream exists'; base 30 tools are real config/gateway.json catalogue",
        },
        "base_tool_count": len(base_entries),
        "tasks": [t.id for t in tasks],
        "recorded_calls": total_calls,
        "catalogs": {},
    }

    catalog_dump: Dict[str, Any] = {}
    all_turn_rows: List[Dict[str, Any]] = []
    with catalog_sizes_path.open("w", encoding="utf-8", newline="\n") as _:
        pass

    for size in (30, 100, 300):
        entries = catalogs[size]
        sizes = schema_sizes(entries, enc)
        catalog_dump[str(size)] = [
            {
                "name": e.exposed_name,
                "synthetic": e.exposed_name.startswith("synth."),
                "upstream": e.upstream,
                "description": e.description,
                "input_schema": dict(e.input_schema),
                **sizes[e.exposed_name],
            }
            for e in entries
        ]
        hits = warm_hits = warm = 0
        total_chars = total_bytes = total_tokens = 0
        warm_chars = warm_bytes = warm_tokens = 0
        cold_chars = cold_bytes = cold_tokens = 0
        cold_turns = 0
        window_lengths: List[int] = []
        hit_rates_by_task: Dict[str, Dict[str, int]] = {}
        for run in runs:
            windows = gd.replay(
                run, entries, k=DEFAULT_K, m=DEFAULT_M,
                variant=config.gating.index, subjects=gd._SUBJECTS,
            )
            task_hit = task_n = 0
            for index, (window, obs, record) in enumerate(zip(windows, run.turns, run.records)):
                names = list(window.names)
                inside = obs.tool in names
                hits += 1 if inside else 0
                task_hit += 1 if inside else 0
                task_n += 1
                is_cold = index == 0 and window.reason == COLD_START
                if is_cold:
                    cold_turns += 1
                elif index > 0:
                    warm += 1
                    warm_hits += 1 if inside else 0
                chars = sum(sizes[n]["chars"] for n in names)
                bts = sum(sizes[n]["bytes"] for n in names)
                toks = sum(sizes[n]["tokens"] for n in names)
                total_chars += chars
                total_bytes += bts
                total_tokens += toks
                if is_cold:
                    cold_chars += chars
                    cold_bytes += bts
                    cold_tokens += toks
                else:
                    warm_chars += chars
                    warm_bytes += bts
                    warm_tokens += toks
                    window_lengths.append(len(names))
                all_turn_rows.append({
                    "catalog_size": size,
                    "task_id": run.task.id,
                    "turn_index": index,
                    "chosen": obs.tool,
                    "hit": inside,
                    "cold_start": is_cold,
                    "window_reason": window.reason,
                    "window_len": len(names),
                    "offered": names,
                    "schema_chars": chars,
                    "schema_bytes": bts,
                    "schema_tokens": toks,
                })
            hit_rates_by_task[run.task.id] = {"hits": task_hit, "calls": task_n}
        warm_sorted = sorted(window_lengths)
        cold_per = cold_tokens / cold_turns if cold_turns else 0
        results["catalogs"][str(size)] = {
            "tool_count": len(entries),
            "synthetic_count": len(entries) - len(base_entries),
            "real_count": len(base_entries),
            "accuracy_at_5": {"hits": hits, "calls": total_calls, "value": hits / total_calls if total_calls else 0.0},
            "warm_accuracy_at_5": {"hits": warm_hits, "warm_calls": warm, "value": warm_hits / warm if warm else 0.0},
            "per_task": hit_rates_by_task,
            "window_size": {
                "k": DEFAULT_K,
                "mean_warm": sum(window_lengths) / len(window_lengths) if window_lengths else 0.0,
                "median_warm": percentile(warm_sorted, 0.5),
                "iqr_warm": [percentile(warm_sorted, 0.25), percentile(warm_sorted, 0.75)],
                "min_warm": min(window_lengths) if window_lengths else 0,
                "max_warm": max(window_lengths) if window_lengths else 0,
            },
            "schema_full_catalog": {
                "chars": sum(s["chars"] for s in sizes.values()),
                "bytes": sum(s["bytes"] for s in sizes.values()),
                "tokens": sum(s["tokens"] for s in sizes.values()),
            },
            "offered_schema": {
                "cold_start_turns": cold_turns,
                "cold_start_mean": {
                    "chars": cold_chars / cold_turns if cold_turns else 0,
                    "bytes": cold_bytes / cold_turns if cold_turns else 0,
                    "tokens": cold_tokens / cold_turns if cold_turns else 0,
                },
                "warm_turns": warm,
                "warm_mean_per_turn": {
                    "chars": warm_chars / warm if warm else 0,
                    "bytes": warm_bytes / warm if warm else 0,
                    "tokens": warm_tokens / warm if warm else 0,
                },
                "total_all_turns": {
                    "turns": total_calls,
                    "chars": total_chars,
                    "bytes": total_bytes,
                    "tokens": total_tokens,
                },
                "amortized_total": {
                    "per_task_chars": total_chars / len(runs),
                    "per_task_bytes": total_bytes / len(runs),
                    "per_task_tokens": total_tokens / len(runs),
                    "per_turn_chars": total_chars / total_calls,
                    "per_turn_bytes": total_bytes / total_calls,
                    "per_turn_tokens": total_tokens / total_calls,
                },
                "cold_start_plus_warm_identity": {
                    "cold_total_chars": cold_chars,
                    "cold_total_bytes": cold_bytes,
                    "cold_total_tokens": cold_tokens,
                    "warm_total_chars": warm_chars,
                    "warm_total_bytes": warm_bytes,
                    "warm_total_tokens": warm_tokens,
                },
            },
        }
        print(
            f"catalog={size} Accuracy@5={hits}/{total_calls}={hits/total_calls:.3f} "
            f"warm={warm_hits}/{warm}={warm_hits/warm if warm else 1:.3f} "
            f"warm_mean_tokens={warm_tokens/warm if warm else 0:.1f} "
            f"total_schema_tokens={total_tokens} amortized_per_task={total_tokens/len(runs):.1f}"
        )

    (out / "scale-results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    with turns_path.open("w", encoding="utf-8", newline="\n") as fh:
        for row in all_turn_rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    with catalog_sizes_path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(catalog_dump, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print(f"wrote {out / 'scale-results.json'}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
