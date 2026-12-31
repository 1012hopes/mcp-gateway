"""OpenAI-compatible Chat Completions policy (real LLM) for the MCP gateway.

This is the LLM-shaped counterpart of :mod:`agent.policy`.  It converts the
gateway's per-turn ``offered`` tool names into Chat Completions function tools,
turns observations into ``assistant tool_calls`` + ``tool`` messages, and maps a
model response back to ``Action(tool, args)`` / ``None``.

Scope notes (M1):
* Only ``agent/llm_policy.py`` is new; gateway rules/evidence/tasks/checkers are
  untouched.  The gateway stays the choke point: every returned Action is sent
  through the MCP gateway by ``agent/loop.py``.
* No DeepSeek server-side web tools are ever declared; ``tools`` contains only
  the tools the gateway offered on that turn.
* The policy keeps per-run message state (needed to pair ``tool_call_id`` with
  observations) and holds a queue of tool calls when a model returns several in
  one response.  One fresh policy + client is used per run.
* API key: read from ``DEEPSEEK_API_KEY`` or the project's gitignored ``.env``.
  It is never logged, stored in records, or included in error messages.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Mapping, Optional, Sequence, Tuple

import httpx2

from .policy import Action, AgentContext
from .tasks import TaskSpec

__all__ = [
    "DEFAULT_MODEL",
    "LLMClient",
    "LLMClientError",
    "LLMConfig",
    "LLMPolicy",
    "LLMResult",
    "PRICE_CNY_PER_M",
    "SYSTEM_PROMPT",
    "UsageTotals",
    "collect_tool_schemas",
    "encode_tool_name",
    "estimate_request_cost_cny",
    "extract_usage",
    "load_api_key",
    "tool_definitions",
    "usage_cost_cny",
]

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_MODEL = "deepseek-v4-pro"
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_API_KEY_ENV = "DEEPSEEK_API_KEY"
DEFAULT_TEMPERATURE = 0.5
DEFAULT_MAX_TOKENS = 1024
DEFAULT_TOOL_CHOICE = "auto"
DEFAULT_THINKING = "disabled"

#: Frozen verbatim from results/llm-2026-12-31/PREREGISTRATION.md section 4.
SYSTEM_PROMPT = (
    "You are an agent that completes tasks by calling the provided tools. "
    "Call tools one step at a time and use their results as evidence. "
    "When you have enough evidence to answer, stop calling tools and give a concise final answer. "
    "If the requested information cannot be obtained with the provided tools, say so plainly instead of guessing. "
    "Do not repeat an identical tool call with identical arguments."
)

#: Official CNY list price per 1M tokens, deepseek-v4-pro peak hours,
#: queried 2026-12-31 from https://api-docs.deepseek.com/zh-cn/quick_start/pricing/
PRICE_CNY_PER_M = {
    "input_cache_hit": 0.30,
    "input_cache_miss": 9.0,
    "output": 27.0,
}

RETRYABLE_HTTP_STATUS = frozenset({408, 429, 500, 502, 503, 504})
DEFAULT_MAX_RETRIES = 2
DEFAULT_BACKOFF_SECONDS = (2.0, 4.0)
DEFAULT_TIMEOUT = {"connect": 10.0, "read": 60.0, "write": 10.0, "pool": 10.0}

#: Conservative token overhead added to the UTF-8 byte bound per request.
ESTIMATE_PROMPT_OVERHEAD_TOKENS = 256


class LLMClientError(RuntimeError):
    """A request failed after the preregistered retry policy was exhausted."""

    def __init__(
        self,
        message: str,
        *,
        attempts: int = 0,
        latency_ms: float = 0.0,
        retry_errors: Optional[List[Dict[str, Any]]] = None,
        status_code: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.latency_ms = latency_ms
        self.retry_errors = list(retry_errors or [])
        self.status_code = status_code


@dataclass(frozen=True)
class LLMConfig:
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    api_key_env_var: str = DEFAULT_API_KEY_ENV
    thinking: str = DEFAULT_THINKING
    temperature: float = DEFAULT_TEMPERATURE
    tool_choice: str = DEFAULT_TOOL_CHOICE
    max_tokens: int = DEFAULT_MAX_TOKENS
    max_retries: int = DEFAULT_MAX_RETRIES
    backoff_seconds: Tuple[float, ...] = DEFAULT_BACKOFF_SECONDS
    timeout: Mapping[str, float] = field(default_factory=lambda: dict(DEFAULT_TIMEOUT))
    stream: bool = False

    @property
    def url(self) -> str:
        base = self.base_url.rstrip("/")
        return base + "/chat/completions"


@dataclass
class LLMResult:
    """Raw HTTP outcome of one successful (possibly retried) model request."""

    raw: Dict[str, Any]
    latency_ms: float
    attempts: int
    retry_errors: List[Dict[str, Any]] = field(default_factory=list)


def load_api_key(
    env_var: str = DEFAULT_API_KEY_ENV, dotenv_path: Optional[Path] = None
) -> Optional[str]:
    """Read the API key from the environment or the project's gitignored .env.

    Precedence: environment variable ``env_var``; then project ``.env`` entry
    named ``env_var``; then project ``.env`` entry named ``API_KEY`` (the local
    owner-provided file uses that name).  Never log or return this value in any
    record or error message.
    """
    value = os.environ.get(env_var)
    if value and value.strip():
        return value.strip()
    path = Path(dotenv_path) if dotenv_path is not None else ROOT / ".env"
    if not path.exists():
        return None
    entries: Dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export ") :].strip()
        entries[key] = raw.strip().strip('"').strip("'")
    for name in (env_var, "API_KEY"):
        candidate = entries.get(name)
        if candidate and candidate.strip():
            return candidate.strip()
    return None


def _int_or_zero(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return 0


def extract_usage(usage: Any) -> Dict[str, Any]:
    """Normalize the API usage block; keep the raw block alongside.

    Fields follow DeepSeek Chat Completions: prompt_tokens, completion_tokens,
    total_tokens, prompt_cache_hit_tokens, prompt_cache_miss_tokens (plus
    prompt_tokens_details.cached_tokens when present).  Missing fields count as
    0 and are listed in ``missing`` (preregistration section 9).
    """
    raw = dict(usage) if isinstance(usage, Mapping) else {}
    prompt = _int_or_zero(raw.get("prompt_tokens"))
    completion = _int_or_zero(raw.get("completion_tokens"))
    total = _int_or_zero(raw.get("total_tokens")) or (prompt + completion)
    hit = _int_or_zero(raw.get("prompt_cache_hit_tokens"))
    miss = _int_or_zero(raw.get("prompt_cache_miss_tokens"))
    missing: List[str] = []
    for name in ("prompt_tokens", "completion_tokens", "total_tokens"):
        if name not in raw:
            missing.append(name)
    for name in ("prompt_cache_hit_tokens", "prompt_cache_miss_tokens"):
        if name not in raw:
            missing.append(name)
    return {
        "raw": raw,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
        "prompt_cache_hit_tokens": hit,
        "prompt_cache_miss_tokens": miss,
        "missing_fields": missing,
    }


def usage_cost_cny(usage: Mapping[str, Any]) -> float:
    """Actual usage priced at official peak rates (CNY)."""
    u = usage.get("raw") if isinstance(usage.get("raw"), Mapping) else usage
    parsed = extract_usage(u)
    return (
        parsed["prompt_cache_hit_tokens"] * PRICE_CNY_PER_M["input_cache_hit"]
        + parsed["prompt_cache_miss_tokens"] * PRICE_CNY_PER_M["input_cache_miss"]
        + parsed["completion_tokens"] * PRICE_CNY_PER_M["output"]
    ) / 1_000_000.0


def estimate_request_cost_cny(payload: Mapping[str, Any]) -> float:
    """Pre-call conservative cost bound (preregistration section 9).

    prompt token bound = UTF-8 bytes of the serialized request body + 256;
    output bound = max_tokens; all input treated as cache-miss at peak price.
    """
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    prompt_bound = len(body.encode("utf-8")) + ESTIMATE_PROMPT_OVERHEAD_TOKENS
    max_tokens = _int_or_zero(payload.get("max_tokens")) or DEFAULT_MAX_TOKENS
    return (
        prompt_bound * PRICE_CNY_PER_M["input_cache_miss"]
        + max_tokens * PRICE_CNY_PER_M["output"]
    ) / 1_000_000.0


@dataclass
class UsageTotals:
    model_requests: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    prompt_cache_hit_tokens: int = 0
    prompt_cache_miss_tokens: int = 0
    actual_cost_cny: float = 0.0
    estimated_cost_cny: float = 0.0
    latency_ms: float = 0.0

    def add_call(self, record: Mapping[str, Any]) -> None:
        self.model_requests += 1
        self.prompt_tokens += int(record.get("prompt_tokens") or 0)
        self.completion_tokens += int(record.get("completion_tokens") or 0)
        self.total_tokens += int(record.get("total_tokens") or 0)
        self.prompt_cache_hit_tokens += int(record.get("prompt_cache_hit_tokens") or 0)
        self.prompt_cache_miss_tokens += int(record.get("prompt_cache_miss_tokens") or 0)
        self.actual_cost_cny += float(record.get("actual_cost_cny") or 0.0)
        self.estimated_cost_cny += float(record.get("estimated_cost_cny") or 0.0)
        self.latency_ms += float(record.get("latency_ms") or 0.0)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "model_requests": self.model_requests,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "prompt_cache_hit_tokens": self.prompt_cache_hit_tokens,
            "prompt_cache_miss_tokens": self.prompt_cache_miss_tokens,
            "actual_cost_cny": round(self.actual_cost_cny, 8),
            "estimated_cost_cny": round(self.estimated_cost_cny, 8),
            "latency_ms": round(self.latency_ms, 2),
        }


class LLMClient:
    """Small synchronous OpenAI-compatible Chat Completions client."""

    def __init__(
        self,
        config: LLMConfig,
        api_key: Optional[str],
        *,
        transport: Optional[httpx2.BaseTransport] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        # The key stays in memory for the Authorization header only.
        self._api_key = api_key or ""
        self._sleep = sleep_fn
        timeout = httpx2.Timeout(
            connect=config.timeout.get("connect", 10.0),
            read=config.timeout.get("read", 60.0),
            write=config.timeout.get("write", 10.0),
            pool=config.timeout.get("pool", 10.0),
        )
        self._client = httpx2.Client(timeout=timeout, transport=transport)

    def close(self) -> None:
        self._client.close()

    def build_payload(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": self.config.model,
            "messages": [dict(m) for m in messages],
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
            "stream": self.config.stream,
            "thinking": {"type": self.config.thinking},
        }
        if tools:
            payload["tools"] = [dict(t) for t in tools]
            payload["tool_choice"] = self.config.tool_choice
        return payload

    def complete(self, payload: Mapping[str, Any]) -> LLMResult:
        """POST one completion; retry per prereg (2 retries, 2s then 4s)."""
        if not self._api_key:
            raise LLMClientError("API key is missing")
        headers = {
            "Authorization": "Bearer " + self._api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        started = time.perf_counter()
        retry_errors: List[Dict[str, Any]] = []
        attempts = 0
        max_attempts = 1 + max(0, int(self.config.max_retries))
        last_message = "request failed"
        last_status: Optional[int] = None

        while attempts < max_attempts:
            attempts += 1
            try:
                response = self._client.post(self.config.url, json=payload, headers=headers)
            except httpx2.TransportError as exc:
                last_message = f"{type(exc).__name__}: {str(exc)[:200]}"
                last_status = None
                retry_errors.append(
                    {"attempt": attempts, "error": type(exc).__name__, "status": None}
                )
            else:
                status = int(response.status_code)
                if status in RETRYABLE_HTTP_STATUS:
                    last_message = f"HTTP {status}"
                    last_status = status
                    retry_errors.append({"attempt": attempts, "error": "http_status", "status": status})
                elif status >= 400:
                    # Non-retryable client error: fail immediately, no retry.
                    body = response.text[:200].replace("\n", " ")
                    raise LLMClientError(
                        f"HTTP {status}: {body}",
                        attempts=attempts,
                        latency_ms=(time.perf_counter() - started) * 1000.0,
                        retry_errors=retry_errors,
                        status_code=status,
                    )
                else:
                    try:
                        raw = response.json()
                    except Exception as exc:  # noqa: BLE001 - malformed body is a protocol failure
                        raise LLMClientError(
                            f"invalid JSON response: {type(exc).__name__}",
                            attempts=attempts,
                            latency_ms=(time.perf_counter() - started) * 1000.0,
                            retry_errors=retry_errors,
                            status_code=status,
                        ) from None
                    if not isinstance(raw, dict):
                        raise LLMClientError(
                            "response JSON is not an object",
                            attempts=attempts,
                            latency_ms=(time.perf_counter() - started) * 1000.0,
                            retry_errors=retry_errors,
                            status_code=status,
                        )
                    return LLMResult(
                        raw=raw,
                        latency_ms=(time.perf_counter() - started) * 1000.0,
                        attempts=attempts,
                        retry_errors=retry_errors,
                    )

            if attempts < max_attempts:
                index = min(attempts - 1, len(self.config.backoff_seconds) - 1)
                delay = (
                    self.config.backoff_seconds[index]
                    if self.config.backoff_seconds
                    else 0.0
                )
                if delay > 0:
                    self._sleep(delay)

        raise LLMClientError(
            last_message,
            attempts=attempts,
            latency_ms=(time.perf_counter() - started) * 1000.0,
            retry_errors=retry_errors,
            status_code=last_status,
        )


#: Chat Completions function-name constraint (DeepSeek returns HTTP 400
#: "Invalid 'tools[0].function.name': string does not match pattern.
#: Expected a string that matches the pattern '^[a-zA-Z0-9_-]+$'." for the
#: gateway's dotted names such as ``sqlite.query``).  The mapping is a
#: deterministic, one-to-one transport encoding of the gateway offered name;
#: the policy decodes the model's function.name back before validating it
#: against the offered gateway tools.
TOOL_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
MAX_TOOL_NAME_LENGTH = 64


def encode_tool_name(name: str) -> str:
    """Encode a gateway tool name into the provider's function.name charset.

    Safe names (``^[A-Za-z0-9_-]+$`` and <= 64 chars) are unchanged.  Other
    names (all gateway tools use ``server.tool`` dots) replace dots with
    ``__``, sanitize any other character to ``_``, truncate if needed, and
    append 8 hex chars of SHA-1 of the original name.  Deterministic and
    collision-resistant; the policy keeps the reverse map per request.
    """
    if TOOL_NAME_PATTERN.match(name) and len(name) <= MAX_TOOL_NAME_LENGTH:
        return name
    base = name.replace(".", "__")
    base = re.sub(r"[^A-Za-z0-9_-]", "_", base)
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    keep = MAX_TOOL_NAME_LENGTH - 1 - len(digest)
    if len(base) <= keep:
        return f"{base}_{digest}"
    return f"{base[:keep]}_{digest}"


def tool_definitions(
    offered_names: Sequence[str], tool_schemas: Mapping[str, Mapping[str, Any]]
) -> List[Dict[str, Any]]:
    """Convert offered gateway tool names to OpenAI function-calling tools.

    Only names in ``offered_names`` are included, in the order the gateway
    offered them.  No extra/server-side tools are ever added.  Function names
    are passed through :func:`encode_tool_name` because the provider rejects
    ``.`` in ``function.name``.
    """
    tools: List[Dict[str, Any]] = []
    for name in offered_names:
        if name not in tool_schemas:
            raise KeyError(f"no schema collected for offered tool {name!r}")
        entry = tool_schemas[name]
        description = str(entry.get("description") or "")
        schema = entry.get("input_schema")
        if not isinstance(schema, Mapping):
            raise KeyError(f"tool {name!r} has no input_schema mapping")
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": encode_tool_name(name),
                    "description": description,
                    "parameters": dict(schema),
                },
            }
        )
    return tools


@dataclass
class _PendingCall:
    call_id: str
    action: Action
    arguments_raw: str


class LLMPolicy:
    """One-run policy backed by Chat Completions.

    ``next_action(ctx)`` returns queued tool calls first, and asks the model
    only once the queue is empty.  Observations are paired to issued
    ``tool_call_id`` values in execution order.
    """

    name = "llm"

    def __init__(
        self,
        *,
        client: LLMClient,
        config: Optional[LLMConfig] = None,
        tool_schemas: Optional[Mapping[str, Mapping[str, Any]]] = None,
        budget: Any = None,
        system_prompt: str = SYSTEM_PROMPT,
    ) -> None:
        self.client = client
        self.config = config or client.config
        self.tool_schemas = dict(tool_schemas or {})
        self.budget = budget
        self.system_prompt = system_prompt
        self.messages: List[Dict[str, Any]] = []
        self.calls: List[Dict[str, Any]] = []
        self.failures: List[Dict[str, Any]] = []
        self.natural_stop = False
        self.final_content: Optional[str] = None
        self.terminal_error: Optional[str] = None
        self.terminal_detail: str = ""
        self.budget_stop: Optional[Dict[str, Any]] = None
        self._task_id: Optional[str] = None
        self._pending: Deque[_PendingCall] = deque()
        self._issued: List[_PendingCall] = []
        self._synced_obs = 0
        self._request_seq = 0
        self._tool_call_seq = 0

    # -- public policy interface -------------------------------------------

    def next_action(self, ctx: AgentContext) -> Optional[Action]:
        self._ensure_task(ctx)
        self._sync_observations(ctx)
        if self.terminal_error:
            return None
        if self._pending:
            item = self._pending.popleft()
            self._issued.append(item)
            return item.action
        return self._request_and_enqueue(ctx)

    # -- state bookkeeping -------------------------------------------------

    def _ensure_task(self, ctx: AgentContext) -> None:
        if self._task_id is None:
            self._task_id = ctx.task.id
            self.messages = [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": ctx.task.goal},
            ]
        elif self._task_id != ctx.task.id:
            raise RuntimeError(
                f"LLMPolicy instance for {self._task_id!r} reused for task {ctx.task.id!r}"
            )

    def _sync_observations(self, ctx: AgentContext) -> None:
        history = ctx.history
        while self._synced_obs < len(history):
            obs = history[self._synced_obs]
            if self._synced_obs >= len(self._issued):
                raise RuntimeError("observation received without an issued tool_call")
            issued = self._issued[self._synced_obs]
            if obs.tool != issued.action.tool:
                raise RuntimeError(
                    f"observation tool {obs.tool!r} does not match issued {issued.action.tool!r}"
                )
            self.messages.append(
                {
                    "role": "tool",
                    "tool_call_id": issued.call_id,
                    "content": obs.text,
                }
            )
            self._synced_obs += 1

    def _fail(self, category: str, detail: str, *, subtype: str = "") -> None:
        self.terminal_error = category
        self.terminal_detail = detail
        failure = {"category": category, "detail": detail}
        if subtype:
            failure["subtype"] = subtype
        self.failures.append(failure)

    # -- model request / response handling ---------------------------------

    def _request_and_enqueue(self, ctx: AgentContext) -> Optional[Action]:
        offered = tuple(ctx.tools)
        try:
            tools = tool_definitions(offered, self.tool_schemas)
        except KeyError as exc:
            # Configuration/collection error, not a model failure: surface it.
            raise RuntimeError(str(exc)) from None
        encoded_to_original: Dict[str, str] = {}
        for name in offered:
            encoded = encode_tool_name(name)
            if encoded in encoded_to_original:
                raise RuntimeError(
                    f"encoded tool name collision for offered tool {name!r}: {encoded!r}"
                )
            encoded_to_original[encoded] = name
        encoded_pairs = {
            encoded: original
            for encoded, original in encoded_to_original.items()
            if encoded != original
        }
        payload = self.client.build_payload(self.messages, tools)
        estimated = estimate_request_cost_cny(payload)

        if self.budget is not None:
            try:
                self.budget.before_request(payload, estimated)
            except Exception as exc:  # BudgetExceeded is defined by the experiment layer
                if type(exc).__name__ == "BudgetExceeded":
                    self.terminal_error = "budget_exceeded"
                    self.terminal_detail = str(exc)
                    self.budget_stop = getattr(exc, "info", None) or {"detail": str(exc)}
                    self.failures.append(
                        {"category": "budget_exceeded", "detail": str(exc), "phase": "before_request"}
                    )
                    return None
                raise

        self._request_seq += 1
        request_seq = self._request_seq
        try:
            result = self.client.complete(payload)
        except LLMClientError as exc:
            record = {
                "request_seq": request_seq,
                "turn_index": len(ctx.history) + 1,
                "model_requested": self.config.model,
                "model_returned": None,
                "thinking": self.config.thinking,
                "temperature": self.config.temperature,
                "tool_choice": self.config.tool_choice,
                "max_tokens": self.config.max_tokens,
                "offered_tools": list(offered),
                "tool_names_encoded": encoded_pairs,
                "latency_ms": round(exc.latency_ms, 2),
                "attempts": exc.attempts,
                "retry_errors": exc.retry_errors,
                "finish_reason": None,
                "tool_call_count": 0,
                "content": None,
                "usage": {},
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "prompt_cache_hit_tokens": 0,
                "prompt_cache_miss_tokens": 0,
                "usage_missing_fields": [],
                "estimated_cost_cny": round(estimated, 8),
                "actual_cost_cny": 0.0,
                "error_category": "api_error",
                "error_detail": str(exc)[:300],
                "status_code": exc.status_code,
            }
            self.calls.append(record)
            self._fail("api_error", f"HTTP request failed after {exc.attempts} attempt(s): {str(exc)[:200]}")
            return None

        raw = result.raw
        choices = raw.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else None
        message = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(message, dict):
            message = None
        finish_reason = choice.get("finish_reason") if isinstance(choice, dict) else None
        content = message.get("content") if message is not None else None
        raw_tool_calls = message.get("tool_calls") if message is not None else None
        usage = extract_usage(raw.get("usage"))
        actual = usage_cost_cny(usage)

        record: Dict[str, Any] = {
            "request_seq": request_seq,
            "turn_index": len(ctx.history) + 1,
            "model_requested": self.config.model,
            "model_returned": raw.get("model"),
            "thinking": self.config.thinking,
            "temperature": self.config.temperature,
            "tool_choice": self.config.tool_choice,
            "max_tokens": self.config.max_tokens,
            "offered_tools": list(offered),
            "tool_names_encoded": encoded_pairs,
            "latency_ms": round(result.latency_ms, 2),
            "attempts": result.attempts,
            "retry_errors": result.retry_errors,
            "finish_reason": finish_reason,
            "tool_call_count": len(raw_tool_calls) if isinstance(raw_tool_calls, list) else 0,
            "content": content if isinstance(content, str) else None,
            "usage_raw": usage["raw"],
            "prompt_tokens": usage["prompt_tokens"],
            "completion_tokens": usage["completion_tokens"],
            "total_tokens": usage["total_tokens"],
            "prompt_cache_hit_tokens": usage["prompt_cache_hit_tokens"],
            "prompt_cache_miss_tokens": usage["prompt_cache_miss_tokens"],
            "usage_missing_fields": usage["missing_fields"],
            "estimated_cost_cny": round(estimated, 8),
            "actual_cost_cny": round(actual, 8),
            "error_category": None,
            "error_detail": None,
        }
        self.calls.append(record)

        if self.budget is not None:
            try:
                self.budget.after_response(usage["raw"], actual)
            except Exception as exc:
                if type(exc).__name__ == "BudgetExceeded":
                    record["error_category"] = "budget_exceeded"
                    record["error_detail"] = str(exc)[:300]
                    self.terminal_error = "budget_exceeded"
                    self.terminal_detail = str(exc)
                    self.budget_stop = getattr(exc, "info", None) or {"detail": str(exc)}
                    self.failures.append(
                        {"category": "budget_exceeded", "detail": str(exc), "phase": "after_response"}
                    )
                    return None
                raise

        # 1. Model name must match the preregistered model.
        model_returned = raw.get("model")
        if model_returned != self.config.model:
            record["error_category"] = "model_mismatch"
            record["error_detail"] = f"expected {self.config.model!r}, got {model_returned!r}"
            self._fail(
                "model_mismatch",
                f"response model {model_returned!r} != {self.config.model!r}",
            )
            return None

        # 2. Response must carry choices[0].message.
        if message is None:
            record["error_category"] = "parse_failure"
            record["error_detail"] = "response has no choices[0].message"
            self._fail("parse_failure", "response has no choices[0].message", subtype="malformed_response")
            return None

        # 3. max_tokens truncation: terminal, never execute tool calls.
        if finish_reason == "length":
            record["error_category"] = "truncated"
            record["error_detail"] = "finish_reason == length (max_tokens reached)"
            self._fail("truncated", "finish_reason == length (max_tokens=1024 reached)")
            return None

        # 4. No tool calls -> natural stop (final text answer).
        if not raw_tool_calls:
            self.messages.append(
                {"role": "assistant", "content": content if isinstance(content, str) else ""}
            )
            self.natural_stop = True
            self.final_content = content if isinstance(content, str) else None
            record["assistant_decision"] = "natural_stop"
            return None

        # 5. Validate the whole tool_calls batch atomically before executing.
        calls, problem = self._validate_tool_calls(
            raw_tool_calls, offered, encoded_to_original
        )
        if problem is not None:
            record["error_category"] = "parse_failure"
            record["error_detail"] = problem
            self._fail("parse_failure", problem, subtype="invalid_tool_call")
            return None

        assistant_message: Dict[str, Any] = {
            "role": "assistant",
            "content": content if isinstance(content, str) else "",
            "tool_calls": [
                {
                    "id": call["id"],
                    "type": "function",
                    "function": {
                        "name": call["encoded_name"],
                        "arguments": call["arguments_raw"],
                    },
                }
                for call in calls
            ],
        }
        self.messages.append(assistant_message)

        for call in calls:
            self._tool_call_seq += 1
            self._pending.append(
                _PendingCall(
                    call_id=call["id"],
                    action=Action(call["name"], call["arguments"]),
                    arguments_raw=call["arguments_raw"],
                )
            )
        record["enqueued_tool_calls"] = [call["name"] for call in calls]
        record["enqueued_encoded_tool_calls"] = [
            call["encoded_name"] for call in calls
        ]
        record["assistant_decision"] = "tool_calls"
        item = self._pending.popleft()
        self._issued.append(item)
        return item.action

    def _validate_tool_calls(
        self,
        raw_tool_calls: Any,
        offered: Sequence[str],
        encoded_to_original: Mapping[str, str],
    ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        if not isinstance(raw_tool_calls, list) or not raw_tool_calls:
            return [], "tool_calls is not a non-empty list"
        validated: List[Dict[str, Any]] = []
        seen_ids = set()
        for index, item in enumerate(raw_tool_calls):
            if not isinstance(item, Mapping):
                return [], f"tool_calls[{index}] is not an object"
            call_id = item.get("id")
            if not isinstance(call_id, str) or not call_id.strip():
                return [], f"tool_calls[{index}].id is missing or not a string"
            if call_id in seen_ids:
                return [], f"tool_calls[{index}].id is duplicated"
            seen_ids.add(call_id)
            if item.get("type") != "function":
                return [], f"tool_calls[{index}].type is not 'function'"
            fn = item.get("function")
            if not isinstance(fn, Mapping):
                return [], f"tool_calls[{index}].function is not an object"
            raw_name = fn.get("name")
            if not isinstance(raw_name, str) or not raw_name.strip():
                return [], f"tool_calls[{index}].function.name is missing"
            name = encoded_to_original.get(raw_name)
            if name is None:
                return (
                    [],
                    f"tool_calls[{index}].function.name {raw_name!r} is not in this turn's offered tools",
                )
            if name not in self.tool_schemas:
                raise RuntimeError(f"no schema collected for offered tool {name!r}")
            arguments_raw = fn.get("arguments")
            if not isinstance(arguments_raw, str):
                return [], f"tool_calls[{index}].function.arguments is not a JSON string"
            try:
                parsed = json.loads(arguments_raw)
            except Exception as exc:  # noqa: BLE001 - model output is untrusted
                return [], f"tool_calls[{index}].function.arguments invalid JSON: {type(exc).__name__}"
            if not isinstance(parsed, dict):
                return [], f"tool_calls[{index}].function.arguments is not a JSON object"
            validated.append(
                {
                    "id": call_id,
                    "name": name,
                    "encoded_name": raw_name,
                    "arguments_raw": arguments_raw,
                    "arguments": parsed,
                }
            )
        return validated, None

    # -- reporting ---------------------------------------------------------

    def stats(self) -> Dict[str, Any]:
        totals = UsageTotals()
        for record in self.calls:
            totals.add_call(record)
        return {
            "totals": totals.as_dict(),
            "natural_stop": self.natural_stop,
            "final_content": self.final_content,
            "terminal_error": self.terminal_error,
            "terminal_detail": self.terminal_detail,
            "budget_stop": self.budget_stop,
            "failures": list(self.failures),
            "calls": list(self.calls),
        }


def _entry_schemas(entries: Sequence[Any]) -> Dict[str, Dict[str, Any]]:
    return {
        entry.exposed_name: {
            "description": entry.description,
            "input_schema": dict(entry.input_schema),
        }
        for entry in entries
    }


async def _collect_registry_schemas() -> Dict[str, Dict[str, Any]]:
    from contextlib import AsyncExitStack

    from gateway.config import load_config
    from gateway.registry import build_registry, load_baseline
    from gateway.upstream import StdioUpstream

    config = load_config()
    upstreams = [
        StdioUpstream(
            spec.name,
            spec.command,
            spec.args,
            env=spec.env,
            cwd=spec.cwd,
            call_timeout_s=spec.call_timeout_s,
        )
        for spec in config.upstreams
    ]
    async with AsyncExitStack() as stack:
        for upstream in upstreams:
            await stack.enter_async_context(upstream)
        listing = [(upstream.name, await upstream.list_tools()) for upstream in upstreams]
        registry = build_registry(listing, baseline=load_baseline(config.schema_manifest))
        return _entry_schemas(list(registry.offered))


def collect_tool_schemas() -> Dict[str, Dict[str, Any]]:
    """Collect the same normalized offered-tool schemas the gateway serves."""
    import asyncio

    return asyncio.run(_collect_registry_schemas())
