"""D2.2 HTTP proxy for a real stdio MCP upstream with generic governance (R1/R2/R3/R5).

Scope stays isolated from the task-bound termination-control gateway:

* one local Streamable HTTP endpoint (``127.0.0.1:8765/mcp``) with the same
  persistent Bearer token (D3: generated once into a gitignored file and
  reused across restarts; rotate explicitly with ``mcpctl rotate-token``) /
  Origin / Host checks as the D1 probe;
* upstream servers are declared in a local JSON config; the filesystem upstream
  is the official ``@modelcontextprotocol/server-filesystem@2.6.0`` (without
  ``--read-only`` since D2.2: write tools are governed by R5 instead of hidden);
* read-only tools are exposed under ``<upstream>.<tool>`` names; when R5 is
  active the write tools are exposed too and classified into tiers
  (low ``allow`` / medium ``confirm`` / high ``deny``) by
  :class:`gateway.write_governance.WritePolicy`;
* every ``tools/call`` appends to a hash-chained trace (hashes, latency,
  action/rule/window summary and outcome only -- never argument/result bytes);
* R1 duplicate replay, R2 no-progress plateau and R3 per-minute/hour budget
  are enforced through :class:`gateway.governance.GovernanceEngine` (default
  ``enforce``, configurable to ``observe-only`` or ``off`` per rule);
* R5 write calls never reach R1/R2/R3: they go through
  :class:`gateway.write_governance.WriteGovernanceEngine` (pending approval
  queue + local CLI decisions + single-use credentials bound to tool and exact
  arguments; lifecycle events go to a separate hash-chained approval log).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import uuid
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from starlette.responses import JSONResponse

from .client_tag import CLIENT_HEADER, DEFAULT_CLIENT, normalize_client
from .daily_metrics import add_counts as add_daily_counts
from .daily_metrics import event_id_for
from .governance import GovernanceConfig, GovernanceEngine
from .policy import redact
from .secret_guard import (
    SecretGuardConfig,
    filter_result_text as filter_secret_result_text,
    precheck_call as precheck_secret_call,
    secret_rejection_text,
)
from .session import MAX_RESULT_BYTES, digest_result, result_size_bytes
from .stop.normalize import normalize_args, spec_for
from .trace.canonical import digest_of
from .trace.record import StopCheck, TraceRecord
from .trace.sink import JsonlSink
from .upstream import StdioUpstream, UpstreamFailure, tail_of_exception
from .version import GATEWAY_VERSION
from .write_governance import (
    WriteGovernanceEngine,
    WritePolicy,
    preview_root_for,
    summary_trace_extra,
    write_args_digest,
)

__all__ = [
    "DEFAULT_PROXY_CONFIG",
    "DEFAULT_TOKEN_FILE",
    "EXAMPLE_PROXY_CONFIG",
    "FILESYSTEM_READ_ONLY_TOOLS",
    "PROXY_HOST",
    "PROXY_PATH",
    "PROXY_PORT",
    "WRITE_TOOL_DENYLIST",
    "BearerAuthMiddleware",
    "ExposedTool",
    "FilteredTool",
    "ProxyCatalog",
    "ProxyConfig",
    "ProxyRuntime",
    "ProxyTraceWriter",
    "ProxyUpstreamSpec",
    "SecretGuardConfig",
    "build_catalog",
    "create_app",
    "filter_tools",
    "generate_token",
    "load_or_create_token",
    "load_proxy_config",
    "read_token",
    "resolve_exposed_name",
    "tighten_token_permissions",
    "token_file_permission_summary",
    "write_token",
]

from .home import ROOT as HOME_ROOT  # noqa: E402  (data root: checkout or per-user dir)

ROOT = HOME_ROOT
PROXY_HOST = "127.0.0.1"
PROXY_PORT = 8765
PROXY_PATH = "/mcp"
DEFAULT_TOKEN_FILE = ROOT / ".d1-probe-token"
DEFAULT_PROXY_CONFIG = ROOT / "config" / "local.d1-proxy.json"
EXAMPLE_PROXY_CONFIG = ROOT / "config" / "gateway-d1-proxy.example.json"
PROXY_MODE = "observe-only"

#: All tools the official filesystem server 2.6.0 registers that are NOT
#: read-only. The gateway denies these by name before consulting annotations.
WRITE_TOOL_DENYLIST: Tuple[str, ...] = (
    "write_file",
    "append_file",
    "edit_file",
    "create_directory",
    "move_file",
    "copy_file",
    "delete_file",
    "delete_directory",
)

#: Official filesystem 2.6.0 read-only tool names (the --read-only catalogue).
FILESYSTEM_READ_ONLY_TOOLS: Tuple[str, ...] = (
    "read_file",
    "read_text_file",
    "read_media_file",
    "read_multiple_files",
    "list_directory",
    "list_directory_with_sizes",
    "directory_tree",
    "search_files",
    "get_file_info",
    "list_allowed_directories",
)

_UPSTREAM_NAME = re.compile(r"^[A-Za-z0-9_-]+$")
_INVALID_PLACEHOLDER = re.compile(r"^<[^>]+>$")


# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------


def _resolve_value(value: str) -> str:
    return value.replace("{python}", sys.executable).replace("{root}", str(ROOT))


def resolve_local_command(command: str) -> str:
    """Resolve a bare command for the local platform.

    On Windows ``npx`` / ``npm`` are ``.cmd`` shims: CreateProcess will not run
    a bare ``npx`` from PATH, so resolve it to the full ``.cmd`` path (the
    command embedded in the generated config stays portable across systems).
    """
    if os.name != "nt" or not command:
        return command
    if Path(command).is_absolute() or any(sep in command for sep in ("\\", "/")):
        return command
    found = shutil.which(command)
    if found and found.lower().endswith((".cmd", ".bat")):
        return found
    return command


def _resolve_path(value: str, *, base: Optional[Path] = None) -> Path:
    candidate = Path(_resolve_value(value))
    if not candidate.is_absolute():
        candidate = (base or ROOT) / candidate
    return candidate.resolve()


@dataclass(frozen=True)
class ProxyUpstreamSpec:
    name: str
    command: str
    args: Tuple[str, ...]
    allowed_dirs: Tuple[str, ...]
    cwd: str
    env: Mapping[str, str] = field(default_factory=dict)
    call_timeout_s: float = 30.0
    server: str = ""

    def final_args(self) -> List[str]:
        return list(self.args) + list(self.allowed_dirs)


@dataclass(frozen=True)
class ProxyConfig:
    name: str
    mode: str
    trace_dir: Path
    upstreams: Tuple[ProxyUpstreamSpec, ...]
    governance: GovernanceConfig = field(default_factory=GovernanceConfig)
    secret_guard: SecretGuardConfig = field(default_factory=SecretGuardConfig)


def load_proxy_config(path: Optional[str | Path] = None) -> ProxyConfig:
    """Load and validate a local proxy config JSON.

    ``allowed_dirs`` is appended to ``args`` so the official filesystem server
    receives its allow-list. Placeholder values like ``<ALLOWED_DIR>`` are
    rejected at startup: a ge user must put a real directory in the local file.
    """
    config_path = Path(path) if path is not None else DEFAULT_PROXY_CONFIG
    if not config_path.is_absolute():
        config_path = ROOT / config_path
    data = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"proxy config must be a JSON object: {config_path}")

    gateway = data.get("gateway") or {}
    if not isinstance(gateway, dict):
        raise ValueError("gateway must be an object")
    mode = str(gateway.get("mode", PROXY_MODE))
    if mode != PROXY_MODE:
        raise ValueError(f"only gateway.mode={PROXY_MODE!r} is supported, got {mode!r}")
    name = str(gateway.get("name", "mcp-gateway-d1-proxy"))
    trace_dir = _resolve_path(str(gateway.get("trace_dir", "traces/d1-proxy")))

    raw_upstreams = data.get("upstreams")
    if not isinstance(raw_upstreams, list) or not raw_upstreams:
        raise ValueError("proxy config needs a non-empty upstreams list")
    specs: List[ProxyUpstreamSpec] = []
    seen: set[str] = set()
    for raw in raw_upstreams:
        if not isinstance(raw, dict):
            raise ValueError("each upstream must be an object")
        upstream_name = str(raw.get("name", ""))
        if not _UPSTREAM_NAME.match(upstream_name):
            raise ValueError(
                f"upstream name must match {_UPSTREAM_NAME.pattern!r}, got {upstream_name!r}"
            )
        if upstream_name in seen:
            raise ValueError(f"duplicate upstream name: {upstream_name!r}")
        seen.add(upstream_name)
        command = resolve_local_command(_resolve_value(str(raw["command"])))
        raw_args = raw.get("args") or []
        if not isinstance(raw_args, list):
            raise ValueError(f"upstream {upstream_name}: args must be a list")
        raw_dirs = raw.get("allowed_dirs")
        if not isinstance(raw_dirs, list) or not raw_dirs:
            raise ValueError(
                f"upstream {upstream_name}: allowed_dirs must be a non-empty list"
            )
        dirs: List[str] = []
        for item in raw_dirs:
            text = str(item)
            if _INVALID_PLACEHOLDER.match(text.strip()):
                raise ValueError(
                    f"upstream {upstream_name}: allowed_dirs contains placeholder "
                    f"{text!r}; edit the local config with a real directory"
                )
            resolved = _resolve_path(text)
            if not resolved.is_dir():
                raise ValueError(
                    f"upstream {upstream_name}: allowed dir does not exist: {resolved}"
                )
            dirs.append(str(resolved))
        cwd = _resolve_path(str(raw.get("cwd", "{root}")))
        env = {
            str(k): _resolve_value(str(v))
            for k, v in (raw.get("env") or {}).items()
        }
        specs.append(
            ProxyUpstreamSpec(
                name=upstream_name,
                command=command,
                args=tuple(_resolve_value(str(a)) for a in raw_args),
                allowed_dirs=tuple(dirs),
                cwd=str(cwd),
                env=env,
                call_timeout_s=float(raw.get("call_timeout_s", 30.0)),
                server=str(raw.get("server", "")),
            )
        )
    raw_governance = data.get("governance")
    if raw_governance is None:
        raw_governance = gateway.get("governance")
    governance = GovernanceConfig.from_dict(raw_governance)
    # R5 approval store / chain paths may be given as repo-relative paths.
    r5 = governance.r5
    r5_db = str(_resolve_path(r5.approval_db)) if r5.approval_db else None
    r5_chain = str(_resolve_path(r5.chain_file)) if r5.chain_file else None
    if r5_db != r5.approval_db or r5_chain != r5.chain_file:
        governance = replace(
            governance, r5=replace(r5, approval_db=r5_db, chain_file=r5_chain)
        )
    secret_guard = SecretGuardConfig.from_dict(data.get("secret_guard"))
    return ProxyConfig(
        name=name,
        mode=mode,
        trace_dir=trace_dir,
        upstreams=tuple(specs),
        governance=governance,
        secret_guard=secret_guard,
    )


# ---------------------------------------------------------------------------
# tool filtering + namespace mapping
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FilteredTool:
    upstream: str
    upstream_name: str
    reason: str

    def to_dict(self) -> Dict[str, str]:
        return {
            "upstream": self.upstream,
            "upstream_tool": self.upstream_name,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class ExposedTool:
    upstream: str
    upstream_name: str
    exposed_name: str
    description: str
    input_schema: Mapping[str, Any]
    annotations: Any = None
    output_schema: Any = None
    title: Optional[str] = None
    #: D2.2 R5: set for write tools exposed under tiered governance.
    write_tier: Optional[str] = None
    write_policy: Optional[str] = None

    def to_mcp(self) -> types.Tool:
        return types.Tool(
            name=self.exposed_name,
            title=self.title,
            description=self.description or None,
            input_schema=dict(self.input_schema or {}),
            annotations=self.annotations,
            output_schema=self.output_schema,
        )

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "exposed": self.exposed_name,
            "upstream": self.upstream,
            "upstream_tool": self.upstream_name,
        }


@dataclass(frozen=True)
class ProxyCatalog:
    tools: Tuple[ExposedTool, ...]
    filtered: Tuple[FilteredTool, ...]

    def by_exposed(self) -> Dict[str, ExposedTool]:
        return {tool.exposed_name: tool for tool in self.tools}

    def mapping(self) -> Dict[str, Dict[str, str]]:
        return {
            tool.exposed_name: {
                "upstream": tool.upstream,
                "upstream_tool": tool.upstream_name,
            }
            for tool in self.tools
        }

    def filtered_dicts(self) -> List[Dict[str, str]]:
        return [tool.to_dict() for tool in self.filtered]


def resolve_exposed_name(upstream: str, original_name: str) -> str:
    """Canonical namespace mapping: ``<upstream>.<original_tool>``."""
    return f"{upstream}.{original_name}"


def _is_read_only(tool: Any) -> bool:
    annotations = getattr(tool, "annotations", None)
    return bool(getattr(annotations, "read_only_hint", False))


def filter_tools(
    upstream: str,
    tools: Sequence[Any],
    *,
    write_policy: Optional[WritePolicy] = None,
) -> Tuple[List[ExposedTool], List[FilteredTool]]:
    """Gateway-side fail-closed tool filter with D2.2 R5 tiered write exposure.

    Without ``write_policy`` the D1.1 behaviour is kept: every write tool is
    filtered out (``write_tool_denylist``). With a :class:`WritePolicy` the
    write tools are exposed too, each annotated with its tier and current
    policy in the description; enforcement happens per call in
    :class:`ProxyRuntime`, so exposure never means "allowed".

    Order matters for read tools: the explicit write denylist wins even if a
    broken upstream sets ``readOnlyHint=true`` on a write tool.
    """
    exposed: List[ExposedTool] = []
    filtered: List[FilteredTool] = []
    for tool in tools:
        original_name = str(tool.name)
        if original_name in WRITE_TOOL_DENYLIST:
            if write_policy is None:
                filtered.append(FilteredTool(upstream, original_name, "write_tool_denylist"))
                continue
            exposed_name = resolve_exposed_name(upstream, original_name)
            if len(exposed_name) > 64:
                filtered.append(FilteredTool(upstream, original_name, "exposed_name_too_long"))
                continue
            entry = write_policy.entry_for(original_name)
            annotations = getattr(tool, "annotations", None)
            if annotations is not None:
                # A write tool must never advertise itself as read-only.
                annotations = annotations.model_copy(update={"read_only_hint": False})
            exposed.append(
                ExposedTool(
                    upstream=upstream,
                    upstream_name=original_name,
                    exposed_name=exposed_name,
                    description=str(getattr(tool, "description", "") or "")
                    + write_policy.description_suffix(original_name),
                    input_schema=dict(getattr(tool, "input_schema", {}) or {}),
                    annotations=annotations,
                    output_schema=getattr(tool, "output_schema", None),
                    title=getattr(tool, "title", None),
                    write_tier=(entry.tier if entry is not None else "unknown"),
                    write_policy=(entry.action if entry is not None else "deny"),
                )
            )
            continue
        if original_name not in FILESYSTEM_READ_ONLY_TOOLS and not _is_read_only(tool):
            filtered.append(FilteredTool(upstream, original_name, "not_read_only"))
            continue
        exposed_name = resolve_exposed_name(upstream, original_name)
        if len(exposed_name) > 64:
            filtered.append(FilteredTool(upstream, original_name, "exposed_name_too_long"))
            continue
        annotations = getattr(tool, "annotations", None)
        if annotations is None:
            annotations = types.ToolAnnotations(read_only_hint=True)
        elif not getattr(annotations, "read_only_hint", False):
            # Allowlist entries still advertise the read-only hint to callers.
            annotations = annotations.model_copy(update={"read_only_hint": True})
        exposed.append(
            ExposedTool(
                upstream=upstream,
                upstream_name=original_name,
                exposed_name=exposed_name,
                description=str(getattr(tool, "description", "") or ""),
                input_schema=dict(getattr(tool, "input_schema", {}) or {}),
                annotations=annotations,
                output_schema=getattr(tool, "output_schema", None),
                title=getattr(tool, "title", None),
            )
        )
    return exposed, filtered


def build_catalog(
    upstream: str,
    tools: Sequence[Any],
    *,
    write_policy: Optional[WritePolicy] = None,
) -> ProxyCatalog:
    exposed, filtered = filter_tools(upstream, tools, write_policy=write_policy)
    return ProxyCatalog(tools=tuple(exposed), filtered=tuple(filtered))


# ---------------------------------------------------------------------------
# trace
# ---------------------------------------------------------------------------


def call_args_hash(chosen: str, arguments: Mapping[str, Any]) -> str:
    """Shared redact -> normalize -> digest call identity used by R1 + trace."""
    return digest_of(normalize_args(redact(dict(arguments)), spec_for(chosen)))


class ProxyTraceWriter:
    """Append-only hash chain for the proxy (no payload/argument plaintext)."""

    def __init__(
        self,
        trace_dir: Path,
        *,
        run_id: Optional[str] = None,
        model_id: str = "doubao-work-proxy",
        session_id: Optional[str] = None,
    ) -> None:
        self.trace_dir = Path(trace_dir)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.run_id = run_id or f"proxy-{stamp}-{uuid.uuid4().hex[:8]}"
        self.session_id = session_id or f"sess-{uuid.uuid4().hex[:8]}"
        self.model_id = model_id
        self.path = self.trace_dir / f"{self.run_id}.jsonl"
        self.sink = JsonlSink(self.path, run_id=self.run_id)

    def record(
        self,
        *,
        offered: Sequence[str],
        chosen: str,
        arguments: Mapping[str, Any],
        result_payload: Mapping[str, Any],
        latency_ms: int,
        decision: str,
        outcome: str,
        upstream: str = "",
        upstream_tool: str = "",
        blocked: bool = False,
        action: str = "forward",
        rule: Optional[str] = None,
        window_summary: Optional[Mapping[str, Any]] = None,
        enforced: bool = True,
        would_action: Optional[str] = None,
        attempted: Optional[Sequence[str]] = None,
        args_hash: Optional[str] = None,
        rules_version: str = "observe-only",
        r5: Optional[Mapping[str, Any]] = None,
        event_id: Optional[str] = None,
        client: str = DEFAULT_CLIENT,
    ) -> TraceRecord:
        seq, prev_hash = self.sink.expected_next()
        if args_hash is None:
            args_hash = call_args_hash(chosen, arguments)
        extra: Dict[str, Any] = {
            "outcome": outcome,
            "upstream": upstream,
            "upstream_tool": upstream_tool,
            "action": action,
            "rule": rule,
            "window_summary": dict(window_summary or {}),
            "enforced": bool(enforced),
            "client": normalize_client(client),
        }
        if event_id is not None:
            extra["event_id"] = event_id
        if would_action is not None:
            extra["would_action"] = would_action
        if blocked:
            extra["blocked"] = True
        if r5 is not None:
            extra["r5"] = dict(r5)
        summary = dict(window_summary or {})
        stop_hit = rule is not None and (
            action in {"cache", "block", "await_approval", "deny"} or not enforced
        )
        stop_check = StopCheck(
            rule=rule,
            hit=bool(stop_hit),
            attempted=list(attempted or []),
            state_hash=summary.get("r2_state_hash") if isinstance(summary.get("r2_state_hash"), str) else None,
        )
        record = TraceRecord(
            seq=seq,
            run_id=self.run_id,
            session_id=self.session_id,
            turn=seq,
            model_id=self.model_id,
            gateway_version=GATEWAY_VERSION,
            rules_version=rules_version,
            offered=list(offered),
            chosen=chosen,
            args_hash=args_hash,
            result_digest=digest_result(dict(result_payload)),
            truncated=result_size_bytes(dict(result_payload)) > MAX_RESULT_BYTES,
            evidence_added=[],
            stop_check=stop_check,
            decision=decision,
            state="RUNNING",
            latency_ms=max(0, int(latency_ms)),
            prev_hash=prev_hash,
            _extra=extra,
        ).seal()
        self.sink.append(record)
        return record

    def close(self) -> None:
        self.sink.close()


# ---------------------------------------------------------------------------
# auth + runtime
# ---------------------------------------------------------------------------


TOKEN_MIN_LENGTH = 32


def _token_user_account() -> str:
    domain = os.environ.get("USERDOMAIN", "").strip()
    user = os.environ.get("USERNAME", "").strip()
    if user and domain:
        return f"{domain}\\{user}"
    if user:
        return user
    try:
        return os.getlogin()
    except OSError:
        return ""


def tighten_token_permissions(token_file: Path) -> bool:
    """Restrict the token file to the current user.

    POSIX: mode 0600. Windows: replace inherited ACLs with one grant for the
    current user (``icacls /inheritance:r /grant:r``). Returns True only when
    the platform-specific check confirms the file is restricted.
    """
    path = Path(token_file)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    if os.name == "nt":
        account = _token_user_account()
        if not account:
            return False
        try:
            proc = subprocess.run(
                [
                    "icacls",
                    str(path),
                    "/inheritance:r",
                    "/grant:r",
                    f"{account}:F",
                ],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return proc.returncode == 0
    try:
        return (os.stat(path).st_mode & 0o077) == 0
    except OSError:
        return False


def token_file_permission_summary(token_file: Path) -> str:
    """Human-readable permission status; never reads or prints the token value."""
    path = Path(token_file)
    if not path.exists():
        return "缺失"
    if os.name == "nt":
        try:
            proc = subprocess.run(
                ["icacls", str(path)],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=15,
                check=False,
            )
            aces = (proc.stdout or "").count(":(")
            if proc.returncode == 0 and aces == 1:
                return "已收紧（仅当前用户，1 条 ACE）"
            if proc.returncode == 0 and aces > 1:
                return f"偏宽松（{aces} 条 ACE，含继承/其他用户）"
        except (OSError, subprocess.SubprocessError):
            pass
        return "权限未知（无法查询 ACL）"
    try:
        mode = os.stat(path).st_mode & 0o777
    except OSError:
        return "权限未知"
    if (mode & 0o077) == 0:
        return "0600 已收紧"
    return f"{oct(mode)} 偏宽松"


def read_token(token_file: Path) -> Optional[str]:
    """Return the persisted token, or None if missing/too short/unreadable."""
    try:
        token = Path(token_file).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if len(token) < TOKEN_MIN_LENGTH:
        return None
    return token


def write_token(token_file: Path, token: str) -> None:
    """Atomically write a token with restricted permissions; never logs the value."""
    path = Path(token_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.unlink()
    except OSError:
        pass
    if os.name != "nt":
        fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(token + "\n")
    else:
        temp.write_text(token + "\n", encoding="utf-8", newline="\n")
    tighten_token_permissions(temp)
    os.replace(temp, path)
    tighten_token_permissions(path)


def load_or_create_token(token_file: Path = DEFAULT_TOKEN_FILE) -> Tuple[str, bool]:
    """Reuse the persisted token across restarts; generate only when missing/invalid.

    Returns ``(token, created)``. The token value is never printed or logged.
    """
    path = Path(token_file)
    token = read_token(path)
    if token is not None:
        tighten_token_permissions(path)
        return token, False
    token = secrets.token_urlsafe(32)
    write_token(path, token)
    return token, True


def generate_token(token_file: Path = DEFAULT_TOKEN_FILE) -> str:
    """Explicitly rotate the persisted token (fresh random value); never print it."""
    token = secrets.token_urlsafe(32)
    write_token(token_file, token)
    return token


class BearerAuthMiddleware:
    """Require ``Authorization: Bearer <token>`` on every HTTP request."""

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self._expected = f"Bearer {token}".encode("utf-8")

    async def __call__(self, scope: Dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        auth = None
        for key, value in scope.get("headers", []):
            if key.lower() == b"authorization":
                auth = value
                break
        if auth is None or not secrets.compare_digest(auth, self._expected):
            response = JSONResponse(
                {"error": "unauthorized", "detail": "Missing or invalid bearer token"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def _tool_result_payload(result: types.CallToolResult) -> Dict[str, Any]:
    return result.model_dump(mode="json", exclude_none=True)


def _proxy_error_result(message: str) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=message)], is_error=True
    )


class ProxyRuntime:
    """Holds the long-lived upstream subprocesses, catalog and trace sink."""

    def __init__(
        self,
        config: ProxyConfig,
        *,
        trace_dir: Optional[Path] = None,
        run_id: Optional[str] = None,
        upstreams: Optional[Sequence[StdioUpstream]] = None,
    ) -> None:
        self.config = config
        self.trace = ProxyTraceWriter(
            trace_dir or config.trace_dir, run_id=run_id
        )
        if upstreams is not None:
            self.upstreams = list(upstreams)
        else:
            self.upstreams = [
                StdioUpstream(
                    spec.name,
                    spec.command,
                    spec.final_args(),
                    env=spec.env,
                    cwd=spec.cwd,
                    call_timeout_s=spec.call_timeout_s,
                )
                for spec in config.upstreams
            ]
        self._by_name: Dict[str, StdioUpstream] = {
            upstream.name: upstream for upstream in self.upstreams
        }
        self._stack: Optional[AsyncExitStack] = None
        self.catalog: Optional[ProxyCatalog] = None
        self.capabilities: Dict[str, Dict[str, Any]] = {}
        self.resources_supported = False
        self.prompts_supported = False
        self._lock = anyio.Lock()
        self._trace_broken = False
        self.governance: Optional[GovernanceEngine] = None
        self.write_governance: Optional[WriteGovernanceEngine] = None
        self.status_file = self.trace.path.parent / "governance-status.json"

    # -- governance engines -------------------------------------------------

    def _write_governance_active(self) -> bool:
        return (
            bool(self.config.governance.r5.enabled)
            and self.config.governance.mode != "off"
        )

    def _write_policy(self) -> Optional[WritePolicy]:
        if not self._write_governance_active():
            return None
        return WritePolicy(self.config.governance.r5)

    def _ensure_write_governance(self) -> WriteGovernanceEngine:
        if self.write_governance is None:
            catalog = self.catalog or ProxyCatalog((), ())
            write_tools = [
                tool.exposed_name for tool in catalog.tools if self._is_write_tool(tool)
            ]
            self.write_governance = WriteGovernanceEngine(
                self.config.governance.r5,
                mode=self.config.governance.mode,
                trace_dir=self.trace.path.parent,
                write_tools=write_tools,
                preview_dir=preview_root_for(self.trace.path.parent),
            )
        return self.write_governance

    def _is_write_tool(self, entry: ExposedTool) -> bool:
        return entry.upstream_name in WRITE_TOOL_DENYLIST or (
            entry.write_tier is not None and entry.write_tier != ""
        )

    def _ensure_governance(self) -> GovernanceEngine:
        if self.governance is None:
            catalog = self.catalog or ProxyCatalog((), ())
            r5_status = None
            if self._write_governance_active():
                r5_status = lambda: self._ensure_write_governance().status_payload()  # noqa: E731
            self.governance = GovernanceEngine(
                self.config.governance,
                [tool.exposed_name for tool in catalog.tools],
                status_file=self.status_file,
                r5_status=r5_status,
            )
        return self.governance

    def _rules_version(self) -> str:
        return f"d2.2-governance({self.config.governance.mode})"

    # -- D4 secret guard + daily counters ----------------------------------

    def _allowed_dirs(self) -> Tuple[str, ...]:
        dirs: List[str] = []
        for spec in self.config.upstreams:
            for item in spec.allowed_dirs:
                if item not in dirs:
                    dirs.append(item)
        return tuple(dirs)

    def _daily(
        self,
        increments: Mapping[str, int],
        *,
        event_id: Optional[str] = None,
        intercept: bool = False,
        client: str = DEFAULT_CLIENT,
    ) -> None:
        try:
            add_daily_counts(
                self.trace.path.parent,
                increments,
                intercept_event=event_id if intercept else None,
                client=client,
            )
        except Exception:  # noqa: BLE001 - counters are observability, never block calls
            pass

    def _filter_secret_result(
        self,
        upstream_tool: str,
        arguments: Mapping[str, Any],
        result: types.CallToolResult,
    ) -> Tuple[types.CallToolResult, int]:
        if not self.config.secret_guard.enabled or getattr(result, "is_error", False):
            return result, 0
        content = getattr(result, "content", None) or []
        new_content: List[Any] = []
        total_hidden = 0
        for block in content:
            text = getattr(block, "text", None)
            if isinstance(text, str):
                new_text, hidden = filter_secret_result_text(
                    self.config.secret_guard, upstream_tool, arguments, text
                )
                if hidden:
                    total_hidden += hidden
                    new_content.append(types.TextContent(type="text", text=new_text))
                    continue
            new_content.append(block)
        if total_hidden == 0:
            return result, 0
        try:
            result.content = new_content
            structured = getattr(result, "structured_content", None)
            if structured is not None:
                def _scrub(value: Any) -> Any:
                    if isinstance(value, str):
                        cleaned, _ = filter_secret_result_text(
                            self.config.secret_guard, upstream_tool, arguments, value
                        )
                        return cleaned
                    if isinstance(value, list):
                        return [_scrub(item) for item in value]
                    if isinstance(value, dict):
                        return {key: _scrub(item) for key, item in value.items()}
                    return value

                result.structured_content = _scrub(structured)
        except Exception:  # noqa: BLE001 - Pydantic model is mutable in practice
            pass
        return result, total_hidden

    async def start(self) -> None:
        stack = AsyncExitStack()
        try:
            for upstream in self.upstreams:
                await stack.enter_async_context(upstream)
            exposed_all: List[ExposedTool] = []
            filtered_all: List[FilteredTool] = []
            write_policy = self._write_policy()
            for upstream in self.upstreams:
                listed = await upstream.session.list_tools()
                exposed, filtered = filter_tools(
                    upstream.name, listed.tools, write_policy=write_policy
                )
                exposed_all.extend(exposed)
                filtered_all.extend(filtered)
                cap = upstream.session.server_capabilities
                self.capabilities[upstream.name] = {
                    "resources": getattr(cap, "resources", None) is not None,
                    "prompts": getattr(cap, "prompts", None) is not None,
                    "tools": getattr(cap, "tools", None) is not None,
                }
                self.resources_supported = self.resources_supported or (
                    getattr(cap, "resources", None) is not None
                )
                self.prompts_supported = self.prompts_supported or (
                    getattr(cap, "prompts", None) is not None
                )
            self.catalog = ProxyCatalog(
                tools=tuple(exposed_all), filtered=tuple(filtered_all)
            )
            self.governance = None
            self.write_governance = None
            if self._write_governance_active():
                self._ensure_write_governance()
            self._ensure_governance()
            self._stack = stack
        except BaseException:
            await stack.aclose()
            raise

    async def stop(self) -> None:
        stack, self._stack = self._stack, None
        if stack is not None:
            await stack.aclose()
        self.trace.close()

    def startup_payload(self) -> Dict[str, Any]:
        catalog = self.catalog or ProxyCatalog((), ())
        governance = self._ensure_governance()
        r5_payload: Optional[Dict[str, Any]] = None
        if self._write_governance_active():
            r5 = self._ensure_write_governance()
            r5_payload = {
                "enabled": True,
                "mode": self.config.governance.mode,
                "policy_table": r5.policy.table(),
                "policy_file": str(r5.policy_file),
                "approval_db": str(r5.db_path),
                "chain_file": str(r5.chain_path),
            }
        payload = {
            "proxy": "mcp-gateway-d2.2",
            "mode": self.config.mode,
            "governance_mode": self.config.governance.mode,
            "governance": self.config.governance.to_dict(),
            "governance_status_file": str(self.status_file),
            "secret_guard": {
                "enabled": self.config.secret_guard.enabled,
                "pattern_count": len(self.config.secret_guard.effective_patterns),
                "patterns": list(self.config.secret_guard.effective_patterns),
                "policy": "拒绝读取/写入/改名/搜索命中/目录列表展示（转发上游之前拦截）",
            },
            "r5": r5_payload,
            "upstreams": [
                {
                    "name": spec.name,
                    "server": spec.server,
                    "command": spec.command,
                    "args": list(spec.args),
                    "allowed_dirs": list(spec.allowed_dirs),
                }
                for spec in self.config.upstreams
            ],
            "tools": [t.exposed_name for t in catalog.tools],
            "tool_mapping": catalog.mapping(),
            "filtered_tools": catalog.filtered_dicts(),
            "resource_support": {
                "upstream_supports": self.resources_supported,
                "passed_through": bool(self.resources_supported),
            },
            "prompt_support": {
                "upstream_supports": self.prompts_supported,
                "passed_through": False,
                "detail": "upstream prompts capability is null; proxy does not advertise prompts (method not found)",
            },
            "capabilities": self.capabilities,
            "trace_file": str(self.trace.path),
            "trace_dir": str(self.trace.path.parent),
            "run_id": self.trace.run_id,
            "rules": (
                f"governance mode={self.config.governance.mode}: R1/R2/R3 generic read rules; "
                + (
                    "R5 write governance enabled (tiered exposure + local out-of-band approval); "
                    if self._write_governance_active()
                    else "R5 write governance disabled (write tools filtered); "
                )
                + "R4/R6 task-bound rules not enabled"
                + (
                    f"; secret guard on ({len(self.config.secret_guard.effective_patterns)} patterns)"
                    if self.config.secret_guard.enabled
                    else "; secret guard off"
                )
            ),
        }
        # Keep the governance engine status snapshot fresh on startup.
        governance.refresh_status()
        return payload

    async def handle_list_tools(self, ctx: Any, params: Any) -> types.ListToolsResult:
        catalog = self.catalog or ProxyCatalog((), ())
        return types.ListToolsResult(tools=[tool.to_mcp() for tool in catalog.tools])

    @staticmethod
    def _request_client(ctx: Any) -> str:
        """Read X-MCP-Client from the per-request HTTP metadata; default unknown."""
        if ctx is None:
            return DEFAULT_CLIENT
        try:
            request = getattr(ctx, "request", None)
            headers = getattr(request, "headers", None)
            if headers is None:
                return DEFAULT_CLIENT
            return normalize_client(headers.get(CLIENT_HEADER))
        except Exception:  # noqa: BLE001 - tagging must never break a tool call
            return DEFAULT_CLIENT

    async def handle_call_tool(
        self, ctx: Any, params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        async with self._lock:
            client = self._request_client(ctx)
            exposed_name = str(params.name)
            arguments = dict(params.arguments or {})
            catalog = self.catalog or ProxyCatalog((), ())
            offered = [tool.exposed_name for tool in catalog.tools]
            by_exposed = catalog.by_exposed()
            entry = by_exposed.get(exposed_name)
            governance = self._ensure_governance()
            args_hash = call_args_hash(exposed_name, arguments)
            start = time.monotonic()
            if self._trace_broken:
                self._daily({"total_calls": 1}, client=client)
                return _proxy_error_result(
                    "[gateway] trace is broken; refusing call (fail-closed); "
                    "请停下并告知用户网关轨迹写入失败，不要重试同一调用"
                )
            next_seq, _next_prev = self.trace.sink.expected_next()
            event_id = event_id_for(self.trace.run_id, next_seq)
            self._daily({"total_calls": 1}, client=client)
            if entry is None:
                filtered_reasons = {
                    resolve_exposed_name(item.upstream, item.upstream_name): item.reason
                    for item in catalog.filtered
                }
                reason = filtered_reasons.get(exposed_name, "not_in_exposed_catalog")
                if self._write_governance_active():
                    scope_text = (
                        "写工具已纳入 R5 分级治理，但只暴露已登记的文件系统工具；该名称不在工具清单内。"
                    )
                else:
                    scope_text = "R5 写治理未开启，本代理只暴露只读工具。"
                result = _proxy_error_result(
                    f"[gateway] tool {exposed_name!r} is not exposed "
                    f"({reason}); {scope_text}请停下，不要重试同一调用或换个名字绕过。"
                )
                await self._record_or_fail(
                    offered=offered,
                    chosen=exposed_name,
                    client=client,
                    arguments=arguments,
                    result=result,
                    latency_ms=int(round((time.monotonic() - start) * 1000)),
                    decision="block_unknown_tool",
                    outcome="error",
                    upstream=exposed_name.split(".", 1)[0] if "." in exposed_name else "",
                    upstream_tool=exposed_name.split(".", 1)[1] if "." in exposed_name else exposed_name,
                    blocked=True,
                    action="block",
                    rule=None,
                    window_summary=governance.window_summary(),
                    attempted=[],
                    args_hash=args_hash,
                    rules_version=self._rules_version(),
                    event_id=event_id,
                )
                return result

            secret_finding = precheck_secret_call(
                self.config.secret_guard,
                entry.upstream_name,
                arguments,
                allowed_dirs=self._allowed_dirs(),
            )
            if secret_finding is not None:
                result = _proxy_error_result(
                    secret_rejection_text(secret_finding, event_id)
                )
                await self._record_or_fail(
                    offered=offered,
                    chosen=exposed_name,
                    client=client,
                    arguments=arguments,
                    result=result,
                    latency_ms=int(round((time.monotonic() - start) * 1000)),
                    decision="block_secret",
                    outcome="error",
                    upstream=entry.upstream,
                    upstream_tool=entry.upstream_name,
                    blocked=True,
                    action="block",
                    rule="SECRET",
                    window_summary=governance.window_summary(),
                    attempted=[],
                    args_hash=args_hash,
                    rules_version=self._rules_version(),
                    event_id=event_id,
                )
                self._daily(
                    {"secret_blocks": 1}, event_id=event_id, intercept=True, client=client
                )
                return result

            if self._is_write_tool(entry):
                return await self._handle_write_call(
                    entry=entry,
                    exposed_name=exposed_name,
                    arguments=arguments,
                    offered=offered,
                    start=start,
                    event_id=event_id,
                    client=client,
                )

            plan = governance.pre_call(exposed_name, args_hash)
            if plan.action in {"cache", "block"} and plan.result is not None:
                result = plan.result
                await self._record_or_fail(
                    offered=offered,
                    chosen=exposed_name,
                    client=client,
                    arguments=arguments,
                    result=result,
                    latency_ms=int(round((time.monotonic() - start) * 1000)),
                    decision=plan.decision,
                    outcome=plan.outcome,
                    upstream=entry.upstream,
                    upstream_tool=entry.upstream_name,
                    blocked=plan.blocked,
                    action=plan.action,
                    rule=plan.rule,
                    window_summary=plan.window_summary,
                    enforced=plan.enforced,
                    would_action=plan.would_action,
                    attempted=plan.attempted,
                    args_hash=args_hash,
                    rules_version=self._rules_version(),
                    trace_payload=plan.trace_payload,
                    event_id=event_id,
                )
                increments: Dict[str, int] = {}
                intercept = False
                if plan.action == "cache" and plan.rule == "R1":
                    increments["r1_cache"] = 1
                    intercept = True
                elif plan.action == "block" and plan.rule == "R2":
                    increments["r2_blocks"] = 1
                    intercept = True
                elif plan.action == "block" and plan.rule == "R3":
                    increments["r3_blocks"] = 1
                    intercept = True
                if increments:
                    self._daily(
                        increments, event_id=event_id, intercept=intercept, client=client
                    )
                return result

            upstream = self._by_name.get(entry.upstream)
            if upstream is None:
                result = _proxy_error_result(
                    f"[gateway] upstream {entry.upstream!r} is not running; "
                    f"请停止调用并向用户汇报网关上游未启动。"
                )
                await self._record_or_fail(
                    offered=offered,
                    chosen=exposed_name,
                    client=client,
                    arguments=arguments,
                    result=result,
                    latency_ms=int(round((time.monotonic() - start) * 1000)),
                    decision="forward",
                    outcome="error",
                    upstream=entry.upstream,
                    upstream_tool=entry.upstream_name,
                    action="forward",
                    rule=plan.rule,
                    window_summary=governance.window_summary(),
                    enforced=plan.enforced,
                    would_action=plan.would_action,
                    attempted=plan.attempted,
                    args_hash=args_hash,
                    rules_version=self._rules_version(),
                    event_id=event_id,
                )
                return result

            self._daily({"forwarded": 1}, client=client)
            try:
                result = await upstream.call_tool(entry.upstream_name, arguments)
            except UpstreamFailure as exc:
                result = _proxy_error_result(
                    f"[gateway] upstream {entry.upstream}.{entry.upstream_name} failed: "
                    f"{tail_of_exception(exc)}"
                )
            result, secret_hidden = self._filter_secret_result(
                entry.upstream_name, arguments, result
            )
            if secret_hidden:
                self._daily({"secret_filtered": 1}, client=client)
            result_payload = _tool_result_payload(result)
            plan = governance.finish_forward(
                plan,
                tool=exposed_name,
                args_hash=args_hash,
                result_payload=result_payload,
                result=result,
            )
            latency_ms = int(round((time.monotonic() - start) * 1000))
            await self._record_or_fail(
                offered=offered,
                chosen=exposed_name,
                client=client,
                arguments=arguments,
                result=result,
                latency_ms=latency_ms,
                decision=plan.decision,
                outcome=plan.outcome,
                upstream=entry.upstream,
                upstream_tool=entry.upstream_name,
                blocked=False,
                action=plan.action,
                rule=plan.rule,
                window_summary=plan.window_summary,
                enforced=plan.enforced,
                would_action=plan.would_action,
                attempted=plan.attempted,
                args_hash=args_hash,
                rules_version=self._rules_version(),
                event_id=event_id,
            )
            return result

    async def _handle_write_call(
        self,
        *,
        entry: ExposedTool,
        exposed_name: str,
        arguments: Mapping[str, Any],
        offered: Sequence[str],
        start: float,
        event_id: str,
        client: str = DEFAULT_CLIENT,
    ) -> types.CallToolResult:
        """D2.2 R5: write calls go through tiered policy + out-of-band approval.

        R1/R2/R3 are read-path rules and are not consulted here: a write result
        must never be cached/replayed, and a pending/denied write must never be
        forwarded.  Every decision lands in the proxy trace (rule=R5) and, for
        approval lifecycle events, in the hash-chained approval log.
        """
        governance = self._ensure_governance()
        r5 = self._ensure_write_governance()
        # Exact binding digest (tool + raw arguments), NOT the redact+normalize
        # read identity: approvals bind the exact bytes the user approved.
        args_hash = write_args_digest(exposed_name, arguments)
        decision = r5.evaluate_write(
            exposed_name, entry.upstream_name, arguments, args_hash, client=client
        )
        r5_payload = decision.trace_payload()
        if decision.action in {"await_approval", "deny"}:
            result = _proxy_error_result(
                decision.text or "[gateway] R5 写操作未放行；请停下并告知用户。"
            )
            await self._record_or_fail(
                offered=offered,
                chosen=exposed_name,
                client=client,
                arguments=arguments,
                result=result,
                latency_ms=int(round((time.monotonic() - start) * 1000)),
                decision=decision.decision,
                outcome="error",
                upstream=entry.upstream,
                upstream_tool=entry.upstream_name,
                blocked=True,
                action=decision.action,
                rule="R5",
                window_summary=governance.window_summary(),
                enforced=decision.enforced,
                would_action=decision.would_action,
                attempted=["R5"],
                args_hash=args_hash,
                rules_version=self._rules_version(),
                r5=r5_payload,
                event_id=event_id,
            )
            increments: Dict[str, int] = {}
            intercept = False
            if decision.action == "await_approval":
                if r5_payload.get("source") == "pending_new":
                    increments["r5_pending"] = 1
            else:
                source = str(r5_payload.get("source") or "")
                if source in {"policy_deny", "queue_full"}:
                    if entry.upstream_name in {"delete_file", "delete_directory"}:
                        increments["r5_delete_denied"] = 1
                    else:
                        increments["r5_denied"] = 1
                    intercept = True
            if increments:
                self._daily(
                    increments, event_id=event_id, intercept=intercept, client=client
                )
            governance.refresh_status()
            return result

        upstream = self._by_name.get(entry.upstream)
        if upstream is None:
            result = _proxy_error_result(
                f"[gateway] upstream {entry.upstream!r} is not running; "
                f"请停止调用并向用户汇报网关上游未启动。"
            )
            r5.finish_write(
                decision,
                result_payload=_tool_result_payload(result),
                is_error=True,
                client=client,
            )
            await self._record_or_fail(
                offered=offered,
                chosen=exposed_name,
                client=client,
                arguments=arguments,
                result=result,
                latency_ms=int(round((time.monotonic() - start) * 1000)),
                decision="forward",
                outcome="error",
                upstream=entry.upstream,
                upstream_tool=entry.upstream_name,
                blocked=False,
                action="forward",
                rule="R5",
                window_summary=governance.window_summary(),
                enforced=decision.enforced,
                would_action=decision.would_action,
                attempted=["R5"],
                args_hash=args_hash,
                rules_version=self._rules_version(),
                r5=r5_payload,
                event_id=event_id,
            )
            governance.refresh_status()
            return result

        self._daily({"forwarded": 1}, client=client)
        try:
            result = await upstream.call_tool(entry.upstream_name, arguments)
        except UpstreamFailure as exc:
            result = _proxy_error_result(
                f"[gateway] upstream {entry.upstream}.{entry.upstream_name} failed: "
                f"{tail_of_exception(exc)}"
            )
        r5.finish_write(
            decision,
            result_payload=_tool_result_payload(result),
            is_error=result.is_error,
            client=client,
        )
        notice = decision.forward_notice()
        if notice:
            result.content = list(result.content) + [
                types.TextContent(type="text", text=notice)
            ]
        latency_ms = int(round((time.monotonic() - start) * 1000))
        await self._record_or_fail(
            offered=offered,
            chosen=exposed_name,
            client=client,
            arguments=arguments,
            result=result,
            latency_ms=latency_ms,
            decision="forward",
            outcome="error" if result.is_error else "success",
            upstream=entry.upstream,
            upstream_tool=entry.upstream_name,
            blocked=False,
            action="forward",
            rule="R5",
            window_summary=governance.window_summary(),
            enforced=decision.enforced,
            would_action=decision.would_action,
            attempted=["R5"],
            args_hash=args_hash,
            rules_version=self._rules_version(),
            r5=r5_payload,
            event_id=event_id,
        )
        governance.refresh_status()
        return result

    async def _record_or_fail(
        self,
        *,
        offered: Sequence[str],
        chosen: str,
        arguments: Mapping[str, Any],
        result: types.CallToolResult,
        latency_ms: int,
        decision: str,
        outcome: str,
        upstream: str,
        upstream_tool: str,
        blocked: bool = False,
        action: str = "forward",
        rule: Optional[str] = None,
        window_summary: Optional[Mapping[str, Any]] = None,
        enforced: bool = True,
        would_action: Optional[str] = None,
        attempted: Optional[Sequence[str]] = None,
        args_hash: Optional[str] = None,
        rules_version: Optional[str] = None,
        trace_payload: Optional[Mapping[str, Any]] = None,
        r5: Optional[Mapping[str, Any]] = None,
        event_id: Optional[str] = None,
        client: str = DEFAULT_CLIENT,
    ) -> None:
        try:
            self.trace.record(
                offered=offered,
                chosen=chosen,
                client=client,
                arguments=arguments,
                result_payload=(
                    trace_payload
                    if trace_payload is not None
                    else _tool_result_payload(result)
                ),
                latency_ms=latency_ms,
                decision=decision,
                outcome=outcome,
                upstream=upstream,
                upstream_tool=upstream_tool,
                blocked=blocked,
                action=action,
                rule=rule,
                window_summary=window_summary,
                enforced=enforced,
                would_action=would_action,
                attempted=attempted,
                args_hash=args_hash,
                rules_version=rules_version or self._rules_version(),
                r5=r5,
                event_id=event_id,
            )
        except Exception as exc:  # noqa: BLE001 - fail closed on any trace failure
            self._trace_broken = True
            raise TraceWriteFailure(str(exc)) from exc

    async def _require_resources(self) -> StdioUpstream:
        if not self.resources_supported:
            raise MCPError(
                types.METHOD_NOT_FOUND,
                "resources not supported by configured upstream",
            )
        for upstream in self.upstreams:
            if self.capabilities.get(upstream.name, {}).get("resources"):
                return upstream
        raise MCPError(
            types.METHOD_NOT_FOUND, "resources not supported by configured upstream"
        )

    async def handle_list_resources(self, ctx: Any, params: Any) -> Any:
        upstream = await self._require_resources()
        return await upstream.session.list_resources(params=params)

    async def handle_list_resource_templates(self, ctx: Any, params: Any) -> Any:
        upstream = await self._require_resources()
        return await upstream.session.list_resource_templates(params=params)

    async def handle_read_resource(self, ctx: Any, params: Any) -> Any:
        upstream = await self._require_resources()
        return await upstream.session.read_resource(params.uri)


class TraceWriteFailure(RuntimeError):
    """Trace persistence failed; the failed call must not deliver its result."""


def create_app(
    config: ProxyConfig,
    *,
    port: int = PROXY_PORT,
    token: Optional[str] = None,
    token_file: Path = DEFAULT_TOKEN_FILE,
    trace_dir: Optional[Path] = None,
    run_id: Optional[str] = None,
    on_startup: Optional[Any] = None,
) -> Tuple[Any, ProxyRuntime]:
    """Build the authenticated stateless HTTP app and its runtime."""
    active_token = (
        token if token is not None else load_or_create_token(token_file)[0]
    )
    runtime = ProxyRuntime(config, trace_dir=trace_dir, run_id=run_id)

    @asynccontextmanager
    async def _lifespan(_server: Any):
        await runtime.start()
        if on_startup is not None:
            on_startup(runtime.startup_payload())
        try:
            yield {"runtime": runtime}
        finally:
            await runtime.stop()

    server = Server(
        config.name,
        version=GATEWAY_VERSION,
        instructions=(
            "D2.2 local filesystem proxy with generic governance: namespaced "
            "read-only tools, tiered write tools under R5 (low allow / medium "
            "confirm with local out-of-band approval / high deny), hash-chained "
            "trace, R1 duplicate cache replay, R2 no-progress plateau block, "
            "R3 per-minute/per-hour budget block."
        ),
        lifespan=_lifespan,
        on_list_tools=runtime.handle_list_tools,
        on_call_tool=runtime.handle_call_tool,
        on_list_resources=runtime.handle_list_resources,
        on_list_resource_templates=runtime.handle_list_resource_templates,
        on_read_resource=runtime.handle_read_resource,
    )
    allowed_hosts = [f"{PROXY_HOST}:{port}", f"localhost:{port}"]
    allowed_origins = [f"http://{PROXY_HOST}:{port}", f"http://localhost:{port}"]
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )
    app = server.streamable_http_app(
        streamable_http_path=PROXY_PATH,
        json_response=True,
        stateless_http=True,
        transport_security=security,
        host=PROXY_HOST,
    )
    return BearerAuthMiddleware(app, active_token), runtime
