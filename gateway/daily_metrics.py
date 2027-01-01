"""D4 local daily counters: fixed-口径 counts plus hash-only metadata.

Only counters and hashes are persisted (never raw paths, arguments, file
contents, tokens, or false-positive reason text).  The JSON file lives inside
the effective trace directory so isolated tests/configs get isolated counters.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional

from .client_tag import DEFAULT_CLIENT, normalize_client

DAILY_SCHEMA = "d4-daily-counts-v1"
DAILY_FILE_NAME = "d4-daily-counts.json"
MAX_INTERCEPTION_HASHES_PER_DAY = 2000

COUNTER_FIELDS: tuple[str, ...] = (
    "total_calls",
    "forwarded",
    "r1_cache",
    "r2_blocks",
    "r3_blocks",
    "secret_blocks",
    "secret_filtered",
    "r5_pending",
    "r5_approved",
    "r5_denied",
    "r5_delete_denied",
    "false_positives",
    "gateway_off",
)

COUNTER_LABELS: tuple[tuple[str, str], ...] = (
    ("total_calls", "总调用"),
    ("forwarded", "转发"),
    ("r1_cache", "R1缓存"),
    ("r2_blocks", "R2拦截"),
    ("r3_blocks", "R3拦截"),
    ("secret_blocks", "密钥拦截"),
    ("secret_filtered", "密钥过滤"),
    ("r5_pending", "R5待审批"),
    ("r5_approved", "R5批准"),
    ("r5_denied", "R5拒绝"),
    ("r5_delete_denied", "删除拒绝"),
    ("false_positives", "误伤"),
    ("gateway_off", "关网关"),
)

EVENT_ID_RE = re.compile(r"^evt-[0-9a-f]{12}$")
RECENT_INTERCEPTION_DISPLAY_LIMIT = 5


def event_id_for(run_id: str, seq: int) -> str:
    """Deterministic hash-based event id for a trace record (no plaintext)."""
    digest = hashlib.sha256(f"{run_id}:{int(seq)}".encode("utf-8")).hexdigest()
    return f"evt-{digest[:12]}"


def reason_digest(reason: str) -> str:
    return hashlib.sha256(reason.encode("utf-8")).hexdigest()


def daily_counts_path(trace_dir: Path | str) -> Path:
    return Path(trace_dir) / DAILY_FILE_NAME


def _empty_doc() -> dict[str, Any]:
    return {"schema": DAILY_SCHEMA, "timezone": "local", "days": {}}


def _zero_counts() -> dict[str, int]:
    return {field: 0 for field in COUNTER_FIELDS}


def _normalize_counter_values(raw: Any) -> dict[str, int]:
    out = _zero_counts()
    if not isinstance(raw, dict):
        return out
    for field in COUNTER_FIELDS:
        try:
            out[field] = max(0, int(raw.get(field, 0)))
        except (TypeError, ValueError):
            out[field] = 0
    return out


def _empty_day() -> dict[str, Any]:
    return {
        "counts": _zero_counts(),
        "by_client": {},
        "interception_hashes": [],
        "false_positive_marks": {},
    }


def local_day(when: Optional[float] = None) -> str:
    if when is None:
        return datetime.now().astimezone().date().isoformat()
    return datetime.fromtimestamp(float(when)).astimezone().date().isoformat()


def load_daily(trace_dir: Path | str) -> dict[str, Any]:
    path = daily_counts_path(trace_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty_doc()
    if not isinstance(data, dict) or data.get("schema") != DAILY_SCHEMA:
        return _empty_doc()
    if not isinstance(data.get("days"), dict):
        data["days"] = {}
    return data


def _normalize_day(entry: Any) -> dict[str, Any]:
    day = _empty_day()
    if not isinstance(entry, dict):
        return day
    counts = entry.get("counts")
    if isinstance(counts, dict):
        day["counts"] = _normalize_counter_values(counts)
    # D6: older count files predate client tagging. Treat their counters as
    # ``unknown`` (the same label a missing X-MCP-Client header gets today) so
    # historical totals stay reconcilable with the per-client breakdown.
    if isinstance(entry.get("by_client"), dict):
        for raw_client, raw_counts in entry["by_client"].items():
            if not isinstance(raw_counts, dict):
                continue
            client = normalize_client(raw_client)
            bucket = day["by_client"].setdefault(client, _zero_counts())
            parsed = _normalize_counter_values(raw_counts)
            for field in COUNTER_FIELDS:
                bucket[field] = max(0, bucket[field] + parsed[field])
    else:
        day["by_client"] = {DEFAULT_CLIENT: dict(day["counts"])}
    hashes = entry.get("interception_hashes")
    if isinstance(hashes, list):
        day["interception_hashes"] = [
            str(item) for item in hashes if isinstance(item, str) and EVENT_ID_RE.match(item)
        ]
    marks = entry.get("false_positive_marks")
    if isinstance(marks, dict):
        for key, value in marks.items():
            if (
                isinstance(key, str)
                and EVENT_ID_RE.match(key)
                and isinstance(value, str)
                and re.match(r"^[0-9a-f]{64}$", value)
            ):
                day["false_positive_marks"][key] = value
    return day


def _day_entry(doc: dict[str, Any], day: str) -> dict[str, Any]:
    existing = _normalize_day(doc["days"].get(day))
    doc["days"][day] = existing
    return existing


@contextlib.contextmanager
def _exclusive_lock(trace_dir: Path | str, timeout: float = 5.0) -> Iterator[None]:
    directory = Path(trace_dir)
    directory.mkdir(parents=True, exist_ok=True)
    lock_path = directory / f"{DAILY_FILE_NAME}.lock"
    deadline = time.time() + timeout
    fd: Optional[int] = None
    while fd is None:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            except OSError:
                pass
        except FileExistsError:
            try:
                if time.time() - lock_path.stat().st_mtime > 30.0:
                    lock_path.unlink()
                    continue
            except OSError:
                pass
            if time.time() >= deadline:
                raise TimeoutError(f"daily counts lock timeout: {lock_path}")
            time.sleep(0.01)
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


def _write_doc(directory: Path, doc: dict[str, Any]) -> None:
    target = daily_counts_path(directory)
    temp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    temp.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(temp, target)


def add_counts(
    trace_dir: Path | str,
    increments: Mapping[str, int],
    *,
    day: Optional[str] = None,
    intercept_event: Optional[str] = None,
    client: str = DEFAULT_CLIENT,
    now: Optional[float] = None,
) -> Optional[dict[str, Any]]:
    """Atomically add counter increments for one local day.

    ``intercept_event`` is an ``evt-...`` hash id recorded in the day's
    interception list so it can later be marked as a false positive. ``client``
    is the sanitized X-MCP-Client tag (``unknown`` when the header was absent).
    """
    directory = Path(trace_dir)
    target_day = day or local_day(now)
    unknown = sorted(set(increments) - set(COUNTER_FIELDS))
    if unknown:
        raise ValueError(f"unknown daily counter fields: {unknown}")
    if intercept_event is not None and not EVENT_ID_RE.match(intercept_event):
        raise ValueError(f"invalid event id: {intercept_event!r}")
    client_key = normalize_client(client)
    with _exclusive_lock(directory):
        doc = load_daily(directory)
        entry = _day_entry(doc, target_day)
        for field, amount in increments.items():
            entry["counts"][field] = max(
                0, int(entry["counts"].get(field, 0)) + int(amount)
            )
        bucket = entry["by_client"].setdefault(client_key, _zero_counts())
        for field, amount in increments.items():
            bucket[field] = max(0, int(bucket.get(field, 0)) + int(amount))
        if intercept_event is not None:
            hashes = entry["interception_hashes"]
            if intercept_event not in hashes:
                hashes.append(intercept_event)
            if len(hashes) > MAX_INTERCEPTION_HASHES_PER_DAY:
                del hashes[:-MAX_INTERCEPTION_HASHES_PER_DAY]
        _write_doc(directory, doc)
        return entry


def record_count(
    trace_dir: Path | str,
    field: str,
    amount: int = 1,
    *,
    day: Optional[str] = None,
    intercept_event: Optional[str] = None,
    client: str = DEFAULT_CLIENT,
    now: Optional[float] = None,
) -> Optional[dict[str, Any]]:
    return add_counts(
        trace_dir,
        {field: amount},
        day=day,
        intercept_event=intercept_event,
        client=client,
        now=now,
    )


def mark_false_positive(
    trace_dir: Path | str,
    event_id: str,
    reason: str,
    *,
    now: Optional[float] = None,
) -> dict[str, Any]:
    """Mark one recorded interception as a false positive (hash-only reason)."""
    selected = str(event_id or "").strip()
    if not EVENT_ID_RE.match(selected):
        raise ValueError("事件编号格式应为 evt-xxxxxxxxxxxx（见拦截文本或 mcpctl status）")
    cleaned_reason = str(reason or "").strip()
    if not cleaned_reason:
        raise ValueError("必须提供误伤原因（--reason）")
    digest = reason_digest(cleaned_reason)
    directory = Path(trace_dir)
    with _exclusive_lock(directory):
        doc = load_daily(directory)
        event_day: Optional[str] = None
        for day_key, raw_entry in doc["days"].items():
            entry = _normalize_day(raw_entry)
            doc["days"][day_key] = entry
            if selected in entry["interception_hashes"]:
                event_day = day_key
                break
        if event_day is None:
            raise ValueError(
                "未找到该拦截事件（请使用拦截文本或 mcpctl status 中的事件编号）"
            )
        for day_key, raw_entry in doc["days"].items():
            entry = _normalize_day(raw_entry)
            if selected in entry["false_positive_marks"]:
                raise ValueError(f"事件 {selected} 已标记过误伤，不重复计数（日期 {day_key}）")
        entry = doc["days"][event_day]
        entry["counts"]["false_positives"] = (
            int(entry["counts"].get("false_positives", 0)) + 1
        )
        fp_bucket = entry["by_client"].setdefault(DEFAULT_CLIENT, _zero_counts())
        fp_bucket["false_positives"] = int(fp_bucket.get("false_positives", 0)) + 1
        entry["false_positive_marks"][selected] = digest
        _write_doc(directory, doc)
        return {
            "day": event_day,
            "event_id": selected,
            "reason_sha256": digest,
            "false_positives": entry["counts"]["false_positives"],
        }


def day_counts(doc: Mapping[str, Any], day: str) -> dict[str, int]:
    entry = _normalize_day((doc.get("days") or {}).get(day))
    return dict(entry["counts"])


def day_client_counts(doc: Mapping[str, Any], day: str) -> dict[str, dict[str, int]]:
    entry = _normalize_day((doc.get("days") or {}).get(day))
    return {client: dict(counts) for client, counts in entry["by_client"].items()}


def daily_rows(
    trace_dir: Path | str,
    *,
    days: int = 7,
    today: Optional[date] = None,
) -> list[dict[str, Any]]:
    doc = load_daily(trace_dir)
    anchor = today or datetime.now().astimezone().date()
    rows: list[dict[str, Any]] = []
    for offset in range(days - 1, -1, -1):
        day = anchor - timedelta(days=offset)
        key = day.isoformat()
        entry = _normalize_day(doc["days"].get(key))
        rows.append(
            {
                "date": key,
                "counts": dict(entry["counts"]),
                "by_client": {
                    client: dict(counts) for client, counts in entry["by_client"].items()
                },
                "recent_interceptions": list(entry["interception_hashes"][-RECENT_INTERCEPTION_DISPLAY_LIMIT:]),
                "false_positive_marks": len(entry["false_positive_marks"]),
            }
        )
    return rows


def _format_counter_parts(counts: Mapping[str, int]) -> str:
    return " ".join(f"{label}={int(counts.get(field, 0))}" for field, label in COUNTER_LABELS)


def format_day_line(date_text: str, counts: Mapping[str, int]) -> str:
    return f"  {date_text}: " + _format_counter_parts(counts)


def format_client_line(client: str, counts: Mapping[str, int]) -> str:
    return f"  {normalize_client(client)}: " + _format_counter_parts(counts)
