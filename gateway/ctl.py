"""Local CLI for mcp-gateway: setup, lifecycle, approvals, console and uninstall.

The console script ``mcp-gateway`` (alias ``mcpctl``; also
``python -m gateway.ctl`` / ``scripts/mcpctl.py`` in a checkout) is the single
entry point:

* ``setup`` — interactive wizard: allowed directories (default: current
  project), governance mode, write tier; detects installed clients (豆包 /
  Codex / Cursor / Claude Code) and patches only the gateway entry into each
  config file (backup first, idempotent); starts the proxy, opens the local
  console and finishes with a connectivity + read-file self-check;
* ``start`` / ``stop`` / ``restart`` / ``status`` / ``list`` / ``approve`` /
  ``deny`` / ``verify`` / ``logs`` / ``rotate-token`` / ``console`` /
  ``autostart`` — everyday lifecycle (``start`` is idempotent, port conflicts
  produce a readable diagnosis, ``stop`` waits for the port to be released);
* ``uninstall`` — stop proxy and console, withdraw the gateway entries setup
  added to client configs, unregister autostart; local data stays on disk;
* persistent token: generated once, reused across restarts, never printed or
  written into logs/traces/state. Only an explicit ``rotate-token`` changes it.

Governance semantics (R1/R2/R3/R5) are untouched: this module only wraps the
existing proxy server, approval engine and trace verifier.
"""
from __future__ import annotations

import argparse
import contextlib
import http.client
import io
import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import traceback
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from . import __version__ as PACKAGE_VERSION
from . import clients as client_config
from . import home as gateway_home
from .client_tag import CLIENT_HEADER as CODEX_HEADER_NAME, DEFAULT_CLIENT, normalize_client
from .daily_metrics import (
    daily_rows,
    format_client_line,
    format_day_line,
    mark_false_positive,
    record_count,
)
from .proxy import (
    DEFAULT_TOKEN_FILE,
    generate_token,
    load_or_create_token,
    load_proxy_config,
    token_file_permission_summary,
)
from .secret_guard import default_secret_guard_document
from .selfcheck import format_selfcheck, run_selfcheck
from .trace.verify import verify_path
from .version import GATEWAY_VERSION
from .write_governance import WriteGovernanceEngine, format_summary_line, preview_root_for

ROOT = gateway_home.ROOT
DEFAULT_CONFIG = ROOT / "config" / "local.d1-proxy.json"
EXAMPLE_CONFIG = ROOT / "config" / "gateway-d1-proxy.example.json"
DEFAULT_STATE_DIR = ROOT / "var" / "mcpctl"
DEFAULT_PORT = 8765
PROXY_HOST = "127.0.0.1"
PROXY_PATH = "/mcp"
DEFAULT_CONSOLE_PORT = 8766
DEFAULT_TASK_NAME = "MCPGatewayDaily"
STATE_SCHEMA = "mcpctl-state-v1"
CONSOLE_STATE_SCHEMA = "mcpctl-console-v1"
TASK_RUNNER_SCRIPT = ROOT / "scripts" / "mcpctl.py"
CST = timezone(timedelta(hours=8))
GOVERNANCE_MODES = ("enforce", "observe-only", "off")
#: Upstream filesystem server: the same pinned version every earlier stage used.
FILESYSTEM_SERVER_PACKAGE = "@modelcontextprotocol/server-filesystem@2.6.0"


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def _now_iso(ts: Optional[float] = None) -> str:
    moment = datetime.now(timezone.utc) if ts is None else datetime.fromtimestamp(ts, timezone.utc)
    return moment.astimezone(CST).isoformat(timespec="seconds")


def _resolve(value: str | Path) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = ROOT / path
    return path.resolve()


def _tail_lines(path: Path, lines: int) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return f"(无法读取 {path})"
    content = text.splitlines()
    if not content:
        return "(空)"
    return "\n".join(content[-max(1, lines):])


def _redact_token(text: str, token_file: Path) -> str:
    """Defense-in-depth: never echo a persisted token value in CLI output."""
    try:
        token = token_file.read_text(encoding="utf-8").strip()
    except OSError:
        return text
    if token and len(token) >= 8:
        return text.replace(token, "<REDACTED>")
    return text


# ---------------------------------------------------------------------------
# state file (never contains the token value)
# ---------------------------------------------------------------------------


def state_path(state_dir: Path) -> Path:
    return Path(state_dir) / "state.json"


def load_state(state_dir: Path) -> Optional[Dict[str, Any]]:
    path = state_path(state_dir)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def save_state(state_dir: Path, state: Mapping[str, Any]) -> None:
    directory = Path(state_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = state_path(directory)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(
        json.dumps(dict(state), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(temp, path)


def clear_state(state_dir: Path) -> None:
    try:
        state_path(state_dir).unlink()
    except OSError:
        pass


# ---------------------------------------------------------------------------
# config wizard
# ---------------------------------------------------------------------------


class WizardCancelled(Exception):
    pass


def _default_upstream_kind() -> str:
    """Which filesystem upstream the generated config launches.

    In a repository checkout the documented example config launches the
    vendored official server under ``var/m3-official`` with ``node`` (the
    canonical document every D1-D6 selftest pinned). An installed wheel is not
    a checkout and has no ``var/`` directory, so it launches the same pinned
    package through ``npx`` (Node.js required).
    """
    return "node" if gateway_home.is_repo_checkout(gateway_home.PACKAGE_PARENT) else "npx"


def default_config_document(
    allowed_dirs: Sequence[str],
    mode: str = "enforce",
    tools: Optional[Mapping[str, str]] = None,
    *,
    upstream: Optional[str] = None,
) -> Dict[str, Any]:
    """Canonical local config document; must match gateway-d1-proxy.example.json.

    The example file is the same document with ``<ALLOWED_DIR>`` as the allowed
    directory placeholder (rejected by load_proxy_config on purpose).
    ``upstream`` selects ``"node"`` (vendored server in this repository) or
    ``"npx"`` (installed distribution: ``npx -y @modelcontextprotocol/server-filesystem@2.6.0``).
    """
    if mode not in GOVERNANCE_MODES:
        raise ValueError(f"governance mode must be one of {GOVERNANCE_MODES}, got {mode!r}")
    kind = upstream or _default_upstream_kind()
    if kind == "node":
        upstream_doc: Dict[str, Any] = {
            "name": "fs",
            "server": FILESYSTEM_SERVER_PACKAGE,
            "command": "node",
            "args": [
                "var/m3-official/node_modules/@modelcontextprotocol/server-filesystem/dist/index.js"
            ],
            "allowed_dirs": [str(item) for item in allowed_dirs],
            "cwd": "{root}",
            "call_timeout_s": 30,
        }
    elif kind == "npx":
        upstream_doc = {
            "name": "fs",
            "server": FILESYSTEM_SERVER_PACKAGE,
            "command": "npx",
            "args": ["-y", FILESYSTEM_SERVER_PACKAGE],
            "allowed_dirs": [str(item) for item in allowed_dirs],
            "cwd": "{root}",
            "call_timeout_s": 30,
        }
    else:
        raise ValueError(f"upstream must be 'node' or 'npx', got {kind!r}")
    return {
        "gateway": {
            "name": "mcp-gateway-d1-proxy",
            "mode": "observe-only",
            "trace_dir": "traces/d1-proxy",
        },
        "upstreams": [upstream_doc],
        "governance": {
            "mode": mode,
            "rules": {
                "R1": {"enabled": True, "window_size": 16, "ttl_s": 300},
                "R2": {"enabled": True, "window": 4},
                "R3": {"enabled": True, "max_calls_per_minute": 120, "max_calls_per_hour": 1800},
                "R5": {
                    "enabled": True,
                    "request_ttl_s": 300,
                    "approval_ttl_s": 120,
                    "denial_ttl_s": 600,
                    "max_pending": 20,
                    "tools": dict(tools or {}),
                },
            },
        },
        "secret_guard": default_secret_guard_document(),
    }


def _prompt(
    prompt: str,
    input_fn: Callable[[str], str],
    default: Optional[str] = None,
) -> str:
    suffix = f" [{default}]" if default is not None else ""
    try:
        answer = input_fn(f"{prompt}{suffix}: ").strip()
    except EOFError as exc:
        raise WizardCancelled("输入已结束，配置未写入。") from exc
    if not answer and default is not None:
        return default
    return answer


def _resolve_from(base: Path, value: str | Path) -> Path:
    path = Path(str(value)).expanduser()
    if not path.is_absolute():
        path = Path(base) / path
    return path.resolve()


def run_wizard(
    config_path: Path,
    *,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    assume_yes: bool = False,
    base_dir: Optional[Path] = None,
    default_dir: Optional[str] = None,
) -> int:
    """Interactive first-run config wizard. Existing config is never overwritten.

    The allowed-directory default is the project the user is standing in
    (``base_dir`` or the current working directory), not a directory inside the
    gateway's own installation. Relative answers resolve against the same base.
    """
    target = Path(config_path)
    base = Path(base_dir).resolve() if base_dir is not None else Path.cwd().resolve()
    output_fn("MCP Gateway 本地配置向导")
    output_fn(f"目标配置文件: {target}")
    if target.exists():
        output_fn("本地配置已存在，不覆盖（如需重建，请先手动备份并删除该文件后重新运行 setup）。")
        return 0

    default_dir_text = str(default_dir) if default_dir is not None else str(base)
    if assume_yes:
        resolved_dir = _resolve_from(base, default_dir_text)
        if not resolved_dir.is_dir():
            try:
                resolved_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                output_fn(f"创建默认允许目录失败: {exc}")
                return 2
        mode = "enforce"
        tighten = False
    else:
        try:
            while True:
                raw_dir = _prompt(
                    "允许目录（读写范围，必须存在；默认当前项目）", input_fn, default_dir_text
                )
                resolved_dir = _resolve_from(base, raw_dir)
                if resolved_dir.is_dir():
                    break
                output_fn(f"目录不存在: {resolved_dir}")
                create = _prompt("是否创建该目录? [y/N]", input_fn, "n").lower()
                if create in {"y", "yes"}:
                    try:
                        resolved_dir.mkdir(parents=True, exist_ok=True)
                        break
                    except OSError as exc:
                        output_fn(f"创建失败: {exc}")
            while True:
                mode = _prompt(
                    "治理模式 enforce / observe-only / off", input_fn, "enforce"
                ).lower()
                if mode in GOVERNANCE_MODES:
                    break
                output_fn("治理模式只能是 enforce、observe-only 或 off。")
            tighten_answer = _prompt(
                "写分级确认：低风险写工具 create_directory/copy_file 是否收紧为需本机确认(confirm)? [y/N]",
                input_fn,
                "n",
            ).lower()
            tighten = tighten_answer in {"y", "yes"}
        except WizardCancelled as exc:
            output_fn(str(exc))
            return 2

    tools = (
        {"create_directory": "confirm", "copy_file": "confirm"} if tighten else {}
    )
    document = default_config_document([str(resolved_dir)], mode=mode, tools=tools)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    try:
        load_proxy_config(temp)
    except Exception as exc:  # noqa: BLE001 - report validation error cleanly
        try:
            temp.unlink()
        except OSError:
            pass
        output_fn(f"配置校验失败: {exc}")
        return 2
    if target.exists():
        try:
            temp.unlink()
        except OSError:
            pass
        output_fn("本地配置已存在，不覆盖。")
        return 0
    os.replace(temp, target)
    output_fn(f"已生成本地配置: {target}")
    output_fn(f"  允许目录: {resolved_dir}")
    output_fn(f"  治理模式: {mode}")
    if tighten:
        output_fn("  写分级: 低风险也需本机确认 (create_directory/copy_file -> confirm)")
    else:
        output_fn("  写分级: 默认（低风险 allow / 中风险 confirm / 高风险 deny）")
    return 0


# ---------------------------------------------------------------------------
# OS / process helpers
# ---------------------------------------------------------------------------


def _port_open(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _http_ready(port: int) -> bool:
    """True when the authenticated proxy is accepting HTTP (unauthenticated -> 401)."""
    try:
        conn = http.client.HTTPConnection(PROXY_HOST, port, timeout=1.0)
        conn.request("GET", PROXY_PATH)
        response = conn.getresponse()
        response.read()
        conn.close()
        return response.status == 401
    except OSError:
        return False


def _pid_alive(pid: int) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _process_cmdline(pid: int) -> str:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return ""
    if pid <= 0:
        return ""
    if os.name == "nt":
        script = (
            f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"
        )
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=10,
                check=False,
            )
            return (proc.stdout or "").strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return ""
    return raw.replace(b"\x00", b" ").decode("utf-8", "replace").strip()


def _is_our_proxy_cmdline(cmdline: str) -> bool:
    lowered = (cmdline or "").lower()
    return "d1_proxy_server.py" in lowered or "gateway.proxy_server" in lowered


def _looks_like_our_proxy(pid: int) -> bool:
    return _is_our_proxy_cmdline(_process_cmdline(pid))


def _port_listener_pid(port: int) -> Optional[int]:
    """Best-effort lookup of the PID listening on ``port`` (None if unknown)."""
    if os.name == "nt":
        try:
            proc = subprocess.run(
                ["netstat", "-ano", "-p", "tcp"],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        for line in (proc.stdout or "").splitlines():
            parts = line.split()
            if len(parts) < 5 or parts[0].upper() != "TCP":
                continue
            local = parts[1]
            if not (local.endswith(f":{port}") or local.endswith(f"]:{port}")):
                continue
            state = parts[3].upper()
            if "LISTEN" not in state and "ABH" not in state:
                continue
            try:
                return int(parts[-1])
            except ValueError:
                continue
        return None
    for command in (
        ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"],
        ["ss", "-ltnp", f"sport = :{port}"],
    ):
        try:
            proc = subprocess.run(
                command,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        out = (proc.stdout or "").strip()
        if not out:
            continue
        if command[0] == "lsof":
            for token in out.splitlines():
                if token.strip().isdigit():
                    return int(token.strip())
        else:
            import re

            match = re.search(r"pid=(\d+)", out)
            if match:
                return int(match.group(1))
    return None


def _terminate_tree(pid: int) -> None:
    """Terminate a process and its children (taskkill /T on Windows, process group on POSIX)."""
    if not _pid_alive(pid):
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        return
    try:
        pgid = os.getpgid(pid)
        if pgid == pid:
            os.killpg(pgid, signal.SIGTERM)
        else:
            os.kill(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        return
    deadline = time.time() + 5.0
    while time.time() < deadline and _pid_alive(pid):
        time.sleep(0.1)
    if _pid_alive(pid):
        try:
            pgid = os.getpgid(pid)
            if pgid == pid:
                os.killpg(pgid, signal.SIGKILL)
            else:
                os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass


def _wait_port_closed(port: int, timeout: float = 10.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not _port_open(PROXY_HOST, port):
            return True
        time.sleep(0.2)
    return not _port_open(PROXY_HOST, port)


def _runtime_kind(state_dir: Path, port: int) -> Dict[str, Any]:
    """Classify the runtime for one state dir + port."""
    state = load_state(state_dir)
    port_open = _port_open(PROXY_HOST, port)
    listener = _port_listener_pid(port) if port_open else None
    state_pid = int(state.get("pid") or 0) if state else 0
    listen_pid = int(state.get("listen_pid") or 0) if state else 0
    state_alive = bool(state_pid and _pid_alive(state_pid))
    if port_open:
        if state and state_alive and (
            listener is None
            or listener in {state_pid, listen_pid}
            or _looks_like_our_proxy(listener)
        ):
            return {
                "kind": "running",
                "state": state,
                "state_pid": state_pid,
                "listen_pid": listener or listen_pid,
                "listener_pid": listener,
            }
        if listener is not None and _looks_like_our_proxy(listener):
            return {"kind": "running_legacy", "state": state, "listener_pid": listener}
        return {
            "kind": "port_conflict",
            "state": state,
            "listener_pid": listener,
            "listener_cmdline": _process_cmdline(listener) if listener else "",
        }
    if state and state_alive:
        return {"kind": "unhealthy", "state": state, "state_pid": state_pid}
    return {"kind": "stopped", "state": state}


# ---------------------------------------------------------------------------
# start / stop / restart
# ---------------------------------------------------------------------------


def _effective_trace_dir(cfg: Any, args: argparse.Namespace) -> Path:
    if getattr(args, "trace_dir", None):
        return _resolve(args.trace_dir)
    return Path(cfg.trace_dir)


def _daily_trace_dir_for_args(
    args: argparse.Namespace, state_dir: Optional[Path] = None
) -> Optional[Path]:
    if getattr(args, "trace_dir", None):
        return _resolve(args.trace_dir)
    config_path = _resolve(getattr(args, "config", DEFAULT_CONFIG))
    if config_path.exists():
        try:
            return Path(load_proxy_config(config_path).trace_dir)
        except (OSError, ValueError, KeyError):
            pass
    if state_dir is not None:
        state = load_state(state_dir) or {}
        trace_text = state.get("trace_dir")
        if isinstance(trace_text, str) and trace_text.strip():
            return _resolve(trace_text)
    return None


def _redact_connection(text: str, token_file: Path) -> str:
    return _redact_token(text, token_file)


def cmd_start(args: argparse.Namespace) -> int:
    config_path = _resolve(args.config)
    if not config_path.exists():
        interactive = sys.stdin.isatty() and not getattr(args, "no_wizard", False)
        if interactive:
            print("未找到本地配置，首次运行进入配置向导...")
            rc = run_wizard(config_path)
            if rc != 0:
                return rc
        else:
            print(f"未找到本地配置: {config_path}")
            print("请先运行配置向导: mcpctl setup（交互式，生成 config/local.d1-proxy.json）")
            return 2
    try:
        cfg = load_proxy_config(config_path)
    except (OSError, ValueError, KeyError) as exc:
        print(f"配置错误: {exc}")
        return 2

    port = int(args.port)
    state_dir = _resolve(args.state_dir)
    token_file = _resolve(args.token_file)
    trace_dir = _effective_trace_dir(cfg, args)
    runtime = _runtime_kind(state_dir, port)

    if runtime["kind"] == "running":
        state = runtime.get("state") or {}
        print("MCP Gateway 已在运行（幂等：不重复启动）。")
        print(f"  PID: {state.get('pid', runtime.get('state_pid'))} | 地址: http://{PROXY_HOST}:{port}{PROXY_PATH}")
        print(f"  启动时间: {state.get('started_at', '(未知)')}")
        print(f"  令牌文件: {state.get('token_file', str(token_file))}（持久化，重启不换）")
        return 0
    if runtime["kind"] == "port_conflict":
        listener = runtime.get("listener_pid")
        print(f"端口占用：{PROXY_HOST}:{port} 已被其他进程占用，未启动新实例。")
        if listener:
            print(f"  占用进程 PID: {listener}")
            cmdline = runtime.get("listener_cmdline") or "(无法读取命令行)"
            print(f"  命令行: {cmdline[:300]}")
        print("  处理方式:")
        print("    1) 若占用者是本仓库旧版代理（scripts/d1_proxy_server.py）: 先运行 mcpctl stop，再 mcpctl start")
        print("    2) 若是其他程序: 关闭占用进程，或换端口: mcpctl --port <其它端口> start")
        print("  可运行 mcpctl status 查看端口占用诊断。")
        return 1
    if runtime["kind"] == "running_legacy":
        listener = runtime.get("listener_pid")
        print(f"端口占用：{PROXY_HOST}:{port} 正被旧方式启动的代理占用（PID {listener}），未启动新实例。")
        print("  处理方式: 运行 mcpctl stop 停止旧代理（令牌文件保持不动），然后再 mcpctl start。")
        return 1
    if runtime["kind"] == "unhealthy":
        state = runtime.get("state") or {}
        print(
            f"状态文件中的代理进程 PID {state.get('pid')} 仍存在，但 {PROXY_HOST}:{port} 未在监听。"
        )
        print("  处理方式: 先运行 mcpctl stop 清理，再 mcpctl start。")
        return 1
    if runtime["kind"] == "stopped" and runtime.get("state") is not None:
        clear_state(state_dir)  # stale state from a dead process

    token, created = load_or_create_token(token_file)
    del token  # never keep/print the value in CLI output paths
    state_dir.mkdir(parents=True, exist_ok=True)
    logs_dir = state_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    stdout_log = logs_dir / "server-stdout.log"
    stderr_log = logs_dir / "server-stderr.log"

    ROOT.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "gateway.proxy_server",
        "--config",
        str(config_path),
        "--port",
        str(port),
        "--token-file",
        str(token_file),
    ]
    if getattr(args, "trace_dir", None):
        cmd += ["--trace-dir", str(trace_dir)]

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    out_handle = open(stdout_log, "a", encoding="utf-8", newline="\n")
    err_handle = open(stderr_log, "a", encoding="utf-8", newline="\n")
    try:
        out_handle.write(f"\n=== {_now_iso()} mcpctl start ===\n")
        err_handle.write(f"\n=== {_now_iso()} mcpctl start ===\n")
        out_handle.flush()
        err_handle.flush()
        popen_kwargs: Dict[str, Any] = dict(
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=out_handle,
            stderr=err_handle,
            env=env,
            close_fds=True,
        )
        if os.name == "nt":
            popen_kwargs["creationflags"] = (
                subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
            )
        else:
            popen_kwargs["start_new_session"] = True
        proc = subprocess.Popen(cmd, **popen_kwargs)
    finally:
        out_handle.close()
        err_handle.close()

    timeout = float(getattr(args, "start_timeout", None) or 120.0)
    deadline = time.time() + timeout
    ready = False
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        if _port_open(PROXY_HOST, port) and _http_ready(port):
            ready = True
            break
        time.sleep(0.2)
    if not ready:
        _terminate_tree(proc.pid)
        try:
            proc.wait(timeout=3)
        except Exception:  # noqa: BLE001 - best effort cleanup
            pass
        print(f"启动失败：代理未在 {timeout:g}s 内就绪（端口 {PROXY_HOST}:{port}）。")
        print(f"  退出码: {proc.poll()}")
        print(f"  stderr 日志: {stderr_log}")
        print("  --- stderr 末尾 ---")
        print(_redact_token(_tail_lines(stderr_log, 12), token_file))
        return 1

    listener_pid = _port_listener_pid(port) or proc.pid
    state = {
        "schema": STATE_SCHEMA,
        "pid": proc.pid,
        "listen_pid": listener_pid,
        "port": port,
        "host": PROXY_HOST,
        "url": f"http://{PROXY_HOST}:{port}{PROXY_PATH}",
        "config": str(config_path),
        "token_file": str(token_file),
        "trace_dir": str(trace_dir),
        "state_dir": str(state_dir),
        "stdout_log": str(stdout_log),
        "stderr_log": str(stderr_log),
        "started_at": _now_iso(),
        "started_epoch": time.time(),
        "governance_mode": cfg.governance.mode,
        "allowed_dirs": [d for spec in cfg.upstreams for d in spec.allowed_dirs],
    }
    save_state(state_dir, state)

    print("MCP Gateway 已启动")
    print(f"  PID: {proc.pid} (listener {listener_pid}) | 地址: http://{PROXY_HOST}:{port}{PROXY_PATH}")
    print(f"  配置: {config_path} | 治理模式: {cfg.governance.mode}")
    print(f"  允许目录: {', '.join(state['allowed_dirs'])}")
    print(
        f"  令牌: {'首次生成并保存到 ' if created else '沿用已有持久令牌 '}"
        f"{token_file}（权限: {token_file_permission_summary(token_file)}；重启不换）"
    )
    if created:
        print("  豆包连接器: 只需创建一次（URL + Authorization: Bearer <令牌>），以后重启无需重建。")
        print(
            "  复制到剪贴板: Set-Clipboard -Value "
            f"\"Bearer $((Get-Content -Raw '{token_file}').Trim())\""
        )
    else:
        print("  豆包连接器: 同令牌继续可用，无需重建。")
    print(f"  日志目录: {logs_dir}")
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    port = int(getattr(args, "port", DEFAULT_PORT))
    state_dir = _resolve(getattr(args, "state_dir", DEFAULT_STATE_DIR))
    runtime = _runtime_kind(state_dir, port)
    kind = runtime["kind"]

    if kind == "stopped":
        if runtime.get("state") is not None:
            clear_state(state_dir)
            print("MCP Gateway 未在运行（已清理陈旧状态文件）。")
        else:
            print("MCP Gateway 未在运行（幂等）。")
        return 0
    if kind == "port_conflict":
        listener = runtime.get("listener_pid")
        print(f"停止失败：{PROXY_HOST}:{port} 被非代理进程占用（PID {listener}），未触碰该进程。")
        if listener:
            print(f"  命令行: {(runtime.get('listener_cmdline') or '')[:300]}")
        return 1

    pids: List[int] = []
    source = "state"
    state = runtime.get("state") or {}
    if kind == "unhealthy":
        candidate = int(state.get("pid") or 0)
        if candidate and _pid_alive(candidate) and (
            not _process_cmdline(candidate) or _looks_like_our_proxy(candidate)
        ):
            pids.append(candidate)
    elif kind == "running":
        for key in ("pid", "listen_pid", "listener_pid"):
            pid = int(runtime.get(key) or state.get(key) or 0)
            if pid and pid not in pids and _pid_alive(pid):
                cmdline = _process_cmdline(pid)
                if not cmdline or _is_our_proxy_cmdline(cmdline):
                    pids.append(pid)
    elif kind == "running_legacy":
        listener = int(runtime.get("listener_pid") or 0)
        if listener and _pid_alive(listener) and _looks_like_our_proxy(listener):
            pids.append(listener)
        source = "legacy"

    if not pids:
        # Fall back to the loopback listener if it is one of our proxy processes.
        listener = _port_listener_pid(port) or 0
        if listener and _looks_like_our_proxy(listener):
            pids.append(listener)
            source = "port"
        else:
            clear_state(state_dir)
            print("MCP Gateway 未在运行（幂等）。")
            return 0

    for pid in pids:
        _terminate_tree(pid)
    closed = _wait_port_closed(port, timeout=10.0)
    if not closed:
        print(f"停止失败：已请求终止 PID {pids}，但端口 {PROXY_HOST}:{port} 仍被占用。")
        print("  请运行 mcpctl status 查看占用者，或查看 mcpctl logs。")
        return 1
    clear_state(state_dir)
    if not getattr(args, "_suppress_off_count", False):
        daily_dir = _daily_trace_dir_for_args(args, state_dir)
        if daily_dir is not None:
            try:
                record_count(daily_dir, "gateway_off")
            except Exception:  # noqa: BLE001 - daily counters never break stop
                pass
    if source == "legacy":
        print(
            f"已停止旧方式启动的代理（PID {', '.join(map(str, pids))}），"
            f"端口 {PROXY_HOST}:{port} 已释放；令牌文件未改动。"
        )
    else:
        print(
            f"MCP Gateway 已停止（PID {', '.join(map(str, pids))}），"
            f"端口 {PROXY_HOST}:{port} 已释放。"
        )
    return 0


def cmd_restart(args: argparse.Namespace) -> int:
    print("正在重启 MCP Gateway...")
    setattr(args, "_suppress_off_count", True)
    rc = cmd_stop(args)
    if rc != 0:
        return rc
    return cmd_start(args)


# ---------------------------------------------------------------------------
# token rotation
# ---------------------------------------------------------------------------


def print_connector_rebuild_reminder(port: int, token_file: Path) -> None:
    print("=" * 62)
    print("豆包连接器重建提醒")
    print("令牌已轮换：旧令牌立即失效（旧连接器会收到 401 unauthorized）。")
    print("豆包连接器没有“编辑 Header”入口，旧连接器无法原地改令牌：")
    print("  1) 在豆包中删除旧连接器")
    print("  2) 用下面固定参数重新创建一个连接器:")
    print(f"       URL: http://{PROXY_HOST}:{port}{PROXY_PATH}")
    print("       传输: Streamable HTTP")
    print("       Header: Authorization: Bearer <新令牌>")
    print(f"  新令牌只保存在本机文件: {token_file}（不会显示在屏幕/日志/轨迹里）")
    print("  复制到剪贴板（PowerShell）:")
    print(
        f"       Set-Clipboard -Value \"Bearer $((Get-Content -Raw '{token_file}').Trim())\""
    )
    print("保存后新开或回到「本地电脑」环境的对话再测试；旧对话绑定不会自动恢复。")
    print("=" * 62)


def cmd_rotate_token(args: argparse.Namespace) -> int:
    port = int(args.port)
    state_dir = _resolve(args.state_dir)
    token_file = _resolve(args.token_file)
    config_path = _resolve(args.config)
    runtime = _runtime_kind(state_dir, port)
    kind = runtime["kind"]
    if kind == "port_conflict":
        print(
            f"轮换中止：{PROXY_HOST}:{port} 被非代理进程占用（PID {runtime.get('listener_pid')}），"
            "无法确认运行状态，旧令牌未改动。"
        )
        return 1
    was_running = kind in {"running", "running_legacy", "unhealthy"}
    if was_running:
        setattr(args, "_suppress_off_count", True)
        rc = cmd_stop(args)
        if rc != 0:
            print("轮换中止：运行中的代理未能停止，旧令牌未改动。")
            return rc
    if not config_path.exists():
        # Rotation only needs the token file; config is checked when restarting.
        pass
    generate_token(token_file)  # value intentionally discarded / never printed
    print(f"令牌已轮换并写入: {token_file}（权限: {token_file_permission_summary(token_file)}；值不显示）")
    print_connector_rebuild_reminder(port, token_file)
    if was_running:
        if not config_path.exists():
            print("注意：代理原先在运行，但找不到本地配置，未自动重启；请先 mcpctl setup 再 mcpctl start。")
            return 2
        rc = cmd_start(args)
        if rc != 0:
            print("注意：新令牌已生成，但代理重启失败；请查看 mcpctl logs 后手动 mcpctl start。")
            return rc
    return 0


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------


def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _r5_paths(cfg: Any, trace_dir: Path) -> Tuple[Path, Path]:
    r5 = cfg.governance.r5
    approval_db = Path(r5.approval_db) if r5.approval_db else trace_dir / "r5-approvals.sqlite3"
    chain_file = Path(r5.chain_file) if r5.chain_file else trace_dir / "r5-approval-chain.jsonl"
    return approval_db, chain_file


def _r5_live_summary(db_path: Path) -> Optional[Dict[str, Any]]:
    if not db_path.exists():
        return None
    now = time.time()
    try:
        conn = sqlite3.connect(str(db_path), timeout=2.0)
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
                    "client": normalize_client(row["client"]) if "client" in row.keys() else DEFAULT_CLIENT,
                    "tool": row["tool"],
                    "tier": row["tier"],
                    "summary_line": format_summary_line(summary),
                    "expires_in_s": round(max(0.0, float(row["expires_at"]) - now), 1),
                }
            )
        approved = 0
        for row in conn.execute(
            "SELECT COUNT(*) AS n FROM approvals WHERE status = 'approved'"
        ):
            approved = int(row["n"])
        counts["approved_live"] = approved
        return {"counts": counts, "pending": pending}
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _latest_proxy_trace(trace_dir: Path) -> Optional[Path]:
    traces = sorted(trace_dir.glob("proxy-*.jsonl"), key=lambda p: p.stat().st_mtime)
    return traces[-1] if traces else None


def _verify_summary(path: Path) -> Tuple[bool, str]:
    result = verify_path(path)
    if result.ok:
        return True, f"PASS (records={result.records})"
    if result.reason == "empty":
        return True, "EMPTY（尚无调用记录，空轨迹）"
    return (
        False,
        f"FAIL reason={result.reason} line={result.first_bad_line} detail={result.detail}",
    )


def render_status(args: argparse.Namespace) -> Tuple[int, str]:
    """Build the one-screen status text. Returns (exit_code, text)."""
    config_path = _resolve(args.config)
    if not config_path.exists():
        return 2, (
            f"未找到本地配置: {config_path}\n"
            "请先运行: mcpctl setup（交互式配置向导）"
        )
    try:
        cfg = load_proxy_config(config_path)
    except (OSError, ValueError, KeyError) as exc:
        return 2, f"配置错误: {exc}"
    port = int(args.port)
    state_dir = _resolve(args.state_dir)
    token_file = _resolve(args.token_file)
    trace_dir = _effective_trace_dir(cfg, args)
    runtime = _runtime_kind(state_dir, port)
    kind = runtime["kind"]
    lines: List[str] = []
    lines.append("MCP Gateway 日常状态（D4）")

    if kind == "running":
        state = runtime.get("state") or {}
        lines.append(
            "运行状态: 运行中（mcpctl 托管）"
            f" | pid={state.get('pid', runtime.get('state_pid'))}"
            f" listen_pid={runtime.get('listen_pid')}"
            f" | 地址 http://{PROXY_HOST}:{port}{PROXY_PATH}"
            f" | 启动于 {state.get('started_at', '(未知)')}"
        )
        lines.append("          健康检查: 通过（端口可连）")
    elif kind == "running_legacy":
        lines.append(
            f"运行状态: 运行中（旧方式启动，非 mcpctl 托管）| listen_pid={runtime.get('listener_pid')}"
            f" | 地址 http://{PROXY_HOST}:{port}{PROXY_PATH}"
        )
        lines.append("          提示: 可运行 mcpctl stop 接管停止，再 mcpctl start 托管（令牌保持不变）")
    elif kind == "port_conflict":
        listener = runtime.get("listener_pid")
        lines.append(f"运行状态: 端口被其他进程占用（PID {listener}），未检测到本仓库代理。")
        lines.append(f"          命令行: {(runtime.get('listener_cmdline') or '')[:300]}")
    elif kind == "unhealthy":
        state = runtime.get("state") or {}
        lines.append(
            f"运行状态: 异常（状态文件 PID {state.get('pid')} 存活，但 {PROXY_HOST}:{port} 未监听）"
        )
    else:
        lines.append("运行状态: 已停止")

    enabled_rules = [
        name
        for name in ("R1", "R2", "R3", "R5")
        if getattr(cfg.governance, name.lower()).enabled
    ]
    allowed = [d for spec in cfg.upstreams for d in spec.allowed_dirs]
    lines.append(
        f"配置: {config_path} | 治理模式: {cfg.governance.mode} | "
        f"规则: {', '.join(f'{n}=on' for n in enabled_rules) or '(无)'}"
    )
    lines.append(f"允许目录: {', '.join(allowed)}")
    guard = cfg.secret_guard
    if guard.enabled:
        lines.append(
            f"密钥保护: 开启（{len(guard.effective_patterns)} 条模式）| "
            "默认拒绝读取、写入、搜索命中与列表展示（转发上游前拦截）"
        )
    else:
        lines.append("密钥保护: 关闭（secret_guard.enabled=false）")

    if token_file.exists():
        try:
            mtime = _now_iso(token_file.stat().st_mtime)
        except OSError:
            mtime = "(未知)"
        lines.append(
            f"令牌: 持久化文件 {token_file} | 存在 | 权限: {token_file_permission_summary(token_file)}"
            f" | 修改时间: {mtime}（重启复用不换，值不显示）"
        )
    else:
        lines.append(f"令牌: 持久化文件 {token_file} | 尚未生成（首次 start 时生成）")

    status_file = trace_dir / "governance-status.json"
    snapshot = _read_json(status_file)
    if snapshot:
        hits = snapshot.get("rule_hits") or {}
        actions = snapshot.get("action_counts") or {}
        lines.append(
            "规则命中: R1={} R2={} R3={} | 动作计数: forward={} cache={} block={} | 快照: {} ({})".format(
                hits.get("R1", 0),
                hits.get("R2", 0),
                hits.get("R3", 0),
                actions.get("forward", 0),
                actions.get("cache", 0),
                actions.get("block", 0),
                snapshot.get("generated_at", "(无时间)"),
                snapshot.get("mode", "?"),
            )
        )
    else:
        lines.append(
            f"规则命中: R1=0 R2=0 R3=0（尚无治理快照 {status_file}；代理启动后刷新）"
        )

    approval_db, chain_file = _r5_paths(cfg, trace_dir)
    live = _r5_live_summary(approval_db)
    if cfg.governance.r5.enabled and cfg.governance.mode != "off":
        if live is not None:
            counts = live["counts"]
            pending = live["pending"]
            lines.append(
                "待审批: {} 条 | 审批队列计数: pending={} approved={} denied={} consumed={} expired={} total={}".format(
                    len(pending),
                    counts.get("pending", 0),
                    counts.get("approved", 0),
                    counts.get("denied", 0),
                    counts.get("consumed", 0),
                    counts.get("expired", 0),
                    counts.get("total", 0),
                )
            )
            for item in pending[:8]:
                lines.append(
                    "  - {} client={} tool={} tier={} 剩余={}s 摘要: {}".format(
                        item["approval_id"],
                        item.get("client", DEFAULT_CLIENT),
                        item["tool"],
                        item["tier"],
                        item["expires_in_s"],
                        item["summary_line"] or "(无摘要)",
                    )
                )
            if len(pending) > 8:
                lines.append(f"  ... 另有 {len(pending) - 8} 条，运行 mcpctl list 查看全部")
        else:
            lines.append("待审批: 0 条（尚无审批库；首次写调用时创建）")
    else:
        lines.append("待审批: R5 未启用（写工具已过滤或治理模式为 off）")

    try:
        rows = daily_rows(trace_dir, days=7)
    except Exception:  # noqa: BLE001 - status is an observability aid
        rows = []
    lines.append("按日计数（最近7天，本地日期，口径固定；数据仅计数与哈希）:")
    if rows:
        for row in rows:
            lines.append(format_day_line(row["date"], row["counts"]))
        today_clients = rows[-1].get("by_client") or {}
        if isinstance(today_clients, dict) and today_clients:
            lines.append("按客户端（今日；缺省/历史未打标归 unknown）:")
            for client_key in sorted(
                today_clients,
                key=lambda key: (-int((today_clients.get(key) or {}).get("total_calls", 0)), str(key)),
            ):
                lines.append(format_client_line(client_key, today_clients.get(client_key) or {}))
        today_events = rows[-1].get("recent_interceptions") or []
        if today_events:
            lines.append(
                "  今日可标记误伤的拦截编号: "
                + " ".join(today_events)
                + '（mcpctl false-positive <编号> --reason "原因"）'
            )
    else:
        lines.append("  (计数文件不可读)")
    lines.append(
        "  口径: 总调用=全部 tools/call；转发=实际转发上游；R1缓存=R1重复回填；"
        "R2拦截/R3拦截=实际拦截；密钥拦截=密钥保护拒绝；密钥过滤=结果隐藏密钥条目；"
        "R5待审批=新建待审批；R5批准/R5拒绝=本机审批决定；删除拒绝=高风险删除类拒绝；"
        "误伤=用户标记；关网关=显式 stop 成功次数"
    )

    latest_trace = _latest_proxy_trace(trace_dir)
    if latest_trace is not None:
        ok, detail = _verify_summary(latest_trace)
        trace_text = f"{latest_trace.name} {detail}"
    else:
        ok = True
        trace_text = "尚无代理轨迹"
    if chain_file.exists():
        chain_ok, chain_detail = _verify_summary(chain_file)
        chain_text = f"{chain_file.name} {chain_detail}"
    else:
        chain_ok = True
        chain_text = "尚无审批链"
    lines.append(
        f"轨迹校验: 最新代理轨迹 {trace_text} | 审批链 {chain_text} | 轨迹目录: {trace_dir}"
    )

    registered, detail = query_autostart(args.task_name)
    if os.name != "nt":
        autostart_text = "仅 Windows 支持任务计划程序自启"
    elif registered:
        autostart_text = f"已注册（任务 {args.task_name}；显式注销用 mcpctl autostart uninstall）"
    else:
        autostart_text = (
            f"未注册（任务 {args.task_name}；默认不自动开启，仅显式运行 mcpctl autostart install 才注册）"
        )
    lines.append(f"开机自启: {autostart_text}")

    logs_dir = state_dir / "logs"
    lines.append(f"日志: {logs_dir}（mcpctl logs 查看 stdout/stderr/autostart 日志）")
    exit_code = 0 if (kind in {"stopped", "running", "running_legacy"} and ok and chain_ok) else 1
    return exit_code, "\n".join(lines)


def cmd_status(args: argparse.Namespace) -> int:
    rc, text = render_status(args)
    print(text)
    return rc


# ---------------------------------------------------------------------------
# approvals (R5) / verify / logs
# ---------------------------------------------------------------------------


def _load_cfg_or_error(args: argparse.Namespace) -> Tuple[Optional[Any], int]:
    config_path = _resolve(args.config)
    if not config_path.exists():
        print(f"未找到本地配置: {config_path}（先运行 mcpctl setup）")
        return None, 2
    try:
        return load_proxy_config(config_path), 0
    except (OSError, ValueError, KeyError) as exc:
        print(f"配置错误: {exc}")
        return None, 2


def _build_write_engine(cfg: Any, trace_dir: Path) -> WriteGovernanceEngine:
    r5 = cfg.governance.r5
    return WriteGovernanceEngine(
        r5,
        mode=cfg.governance.mode,
        trace_dir=trace_dir,
        preview_dir=preview_root_for(trace_dir),
    )


def _print_pending(payload: Dict[str, Any], as_json: bool = False) -> int:
    pending = payload["pending"]
    approved = payload.get("approved_awaiting_resend") or []
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print(f"待审批 ({len(pending)} 条):")
    if not pending:
        print("  (无)")
    for item in pending:
        print(
            "  {}  client={}  tool={} tier={} 创建={} 过期={} 剩余={}s 重发={} expired={}".format(
                item["approval_id"],
                item.get("client", DEFAULT_CLIENT),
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
    print(f"已批准待原客户端重发 ({len(approved)} 条，一次性凭据):")
    if not approved:
        print("  (无)")
    for item in approved:
        print(
            "  {}  client={}  tool={} 批准时间={} 有效期至={} 剩余={}s".format(
                item["approval_id"],
                item.get("client", DEFAULT_CLIENT),
                item["tool"],
                item["approved_at"],
                item["approval_expires_at"],
                item["expires_in_s"],
            )
        )
        print(f"    摘要: {item['summary_line'] or '(无)'}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    cfg, rc = _load_cfg_or_error(args)
    if cfg is None:
        return rc
    engine = _build_write_engine(cfg, _effective_trace_dir(cfg, args))
    return _print_pending(engine.status_payload(), as_json=bool(args.json))


def _decide(args: argparse.Namespace, approve: bool) -> int:
    cfg, rc = _load_cfg_or_error(args)
    if cfg is None:
        return rc
    engine = _build_write_engine(cfg, _effective_trace_dir(cfg, args))
    result = engine.decide_local(
        args.approval_id, approve=approve, note=getattr(args, "note", "") or ""
    )
    if not result.get("ok"):
        print(f"未生效: {result.get('error', 'unknown error')}")
        return 2
    trace_dir = _effective_trace_dir(cfg, args)
    try:
        decision_client = normalize_client(result.get("client"))
        if result["action"] == "approved":
            record_count(trace_dir, "r5_approved", client=decision_client)
        else:
            bare = str(result.get("tool") or "").split(".")[-1]
            record_count(
                trace_dir,
                "r5_delete_denied"
                if bare in {"delete_file", "delete_directory"}
                else "r5_denied",
                client=decision_client,
            )
    except Exception:  # noqa: BLE001 - approvals must not fail on counter write
        pass
    if result["action"] == "approved":
        print(
            "已批准 {id} (client={client}, tool={tool}, tier={tier})。批准有效期至 {exp}（{ttl:g}s），"
            "一次性使用：请让发起客户端重新发起同一条调用（工具名和参数必须完全一致），"
            "执行一次后凭据立即失效；改参数或换工具都需要重新审批。".format(
                id=result["approval_id"],
                client=normalize_client(result.get("client")),
                tool=result["tool"],
                tier=result["tier"],
                exp=result["approval_expires_at"],
                ttl=result["approval_ttl_s"],
            )
        )
    else:
        print(
            "已拒绝 {id} (client={client}, tool={tool}, tier={tier})。拒绝有效期至 {exp}（{ttl:g}s）："
            "发起客户端重发同一条调用仍会被拒绝；需要新审批请彻底停止该调用或换新路径。".format(
                id=result["approval_id"],
                client=normalize_client(result.get("client")),
                tool=result["tool"],
                tier=result["tier"],
                exp=result["deny_until"],
                ttl=result["denial_ttl_s"],
            )
        )
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    return _decide(args, approve=True)


def cmd_deny(args: argparse.Namespace) -> int:
    return _decide(args, approve=False)


def cmd_false_positive(args: argparse.Namespace) -> int:
    cfg, rc = _load_cfg_or_error(args)
    if cfg is None:
        return rc
    trace_dir = _effective_trace_dir(cfg, args)
    try:
        result = mark_false_positive(trace_dir, args.event_id, args.reason)
    except ValueError as exc:
        print(f"误伤标记失败: {exc}")
        return 2
    print(
        f"已标记误伤: {result['event_id']} | 日期 {result['day']} | "
        f"原因哈希 sha256:{result['reason_sha256'][:16]}…（原因原文不落盘） | "
        f"当日误伤数: {result['false_positives']}"
    )
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    cfg, rc = _load_cfg_or_error(args)
    if cfg is None:
        return rc
    trace_dir = _effective_trace_dir(cfg, args)
    approval_db, chain_file = _r5_paths(cfg, trace_dir)
    ok_all = True
    checked = 0
    if chain_file.exists():
        checked += 1
        result = verify_path(chain_file)
        if result.ok:
            print(f"审批链校验通过: {chain_file} records={result.records}")
        elif result.reason == "empty":
            print(f"审批链文件为空（尚无事件，跳过）: {chain_file}")
        else:
            ok_all = False
            print(
                f"审批链校验失败: {chain_file} reason={result.reason} "
                f"line={result.first_bad_line} detail={result.detail}"
            )
    else:
        print(f"审批链: 尚无文件（跳过）: {chain_file}")
    if getattr(args, "all", False):
        traces = sorted(trace_dir.glob("proxy-*.jsonl"), key=lambda p: p.stat().st_mtime)
    else:
        latest = _latest_proxy_trace(trace_dir)
        traces = [latest] if latest else []
    if not traces:
        print(f"代理轨迹: 尚无文件（跳过）: {trace_dir}")
    for trace in traces:
        checked += 1
        result = verify_path(trace)
        if result.ok:
            print(f"代理轨迹校验通过: {trace} records={result.records}")
        elif result.reason == "empty":
            print(f"代理轨迹为空（尚无调用记录，跳过）: {trace}")
        else:
            ok_all = False
            print(
                f"代理轨迹校验失败: {trace} reason={result.reason} "
                f"line={result.first_bad_line} detail={result.detail}"
            )
    if checked == 0:
        print("尚无轨迹或审批链可校验（代理产生调用后再运行 mcpctl verify）。")
        return 0
    if ok_all:
        print("全部校验通过。")
        return 0
    print("校验存在失败项。")
    return 1


def cmd_logs(args: argparse.Namespace) -> int:
    state_dir = _resolve(getattr(args, "state_dir", DEFAULT_STATE_DIR))
    token_file = _resolve(getattr(args, "token_file", DEFAULT_TOKEN_FILE))
    lines = int(getattr(args, "lines", 30) or 30)
    state = load_state(state_dir) or {}
    logs_dir = state_dir / "logs"
    stdout_log = Path(state.get("stdout_log") or logs_dir / "server-stdout.log")
    stderr_log = Path(state.get("stderr_log") or logs_dir / "server-stderr.log")
    print(f"日志目录: {logs_dir}")
    sections = [
        ("server-stdout.log", stdout_log),
        ("server-stderr.log", stderr_log),
        ("autostart-install.log", logs_dir / "autostart-install.log"),
        ("autostart-run.log", logs_dir / "autostart-run.log"),
    ]
    for title, path in sections:
        print(f"--- {title}: {path}（最后 {lines} 行）---")
        if path.exists():
            text = _redact_token(_tail_lines(path, lines), token_file)
            print(text)
        else:
            print("(暂无日志)")
    return 0


# ---------------------------------------------------------------------------
# Windows Task Scheduler autostart (opt-in only)
# ---------------------------------------------------------------------------


def _cli_runner_parts(python_exe: str) -> List[str]:
    """How a fresh process invokes this CLI: checkout script or installed module."""
    if TASK_RUNNER_SCRIPT.is_file():
        return [str(python_exe), str(TASK_RUNNER_SCRIPT)]
    return [str(python_exe), "-m", "gateway.ctl"]


def build_autostart_task_args(args: argparse.Namespace, python_exe: str) -> List[str]:
    """Arguments the scheduled task runs: mcp-gateway ... autostart-run."""
    parts = [
        *_cli_runner_parts(python_exe),
        "--config",
        str(_resolve(args.config)),
        "--port",
        str(int(args.port)),
        "--token-file",
        str(_resolve(args.token_file)),
        "--state-dir",
        str(_resolve(args.state_dir)),
    ]
    if getattr(args, "trace_dir", None):
        parts += ["--trace-dir", str(_resolve(args.trace_dir))]
    if getattr(args, "task_name", None):
        parts += ["--task-name", str(args.task_name)]
    parts += ["autostart-run"]
    return parts


def build_schtasks_create_command(task_name: str, python_exe: str, args: argparse.Namespace) -> List[str]:
    action = " ".join(
        f'"{part}"' for part in build_autostart_task_args(args, python_exe)
    )
    return [
        "schtasks",
        "/Create",
        "/TN",
        task_name,
        "/SC",
        "ONLOGON",
        "/RL",
        "LIMITED",
        "/F",
        "/TR",
        action,
    ]


def _default_runner(cmd: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, **kwargs)


def _append_autostart_log(state_dir: Path, name: str, text: str) -> Path:
    log_path = Path(state_dir) / "logs" / name
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        if not text.endswith("\n"):
            handle.write("\n")
    return log_path


def install_autostart(
    args: argparse.Namespace,
    *,
    python_exe: Optional[str] = None,
    runner: Callable[..., subprocess.CompletedProcess] = _default_runner,
    platform_name: Optional[str] = None,
) -> int:
    """Register a per-logon Task Scheduler task. Only runs on explicit install."""
    state_dir = _resolve(args.state_dir)
    platform_name = os.name if platform_name is None else platform_name
    if platform_name != "nt":
        print("开机自启仅支持 Windows 任务计划程序（当前系统不支持）。")
        return 1
    task_name = args.task_name
    command = build_schtasks_create_command(task_name, python_exe or sys.executable, args)
    try:
        proc = runner(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
            check=False,
        )
        rc = int(proc.returncode)
        output = (proc.stdout or "") + (proc.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        rc = 1
        output = f"{type(exc).__name__}: {exc}"
    log_entry = (
        f"=== {_now_iso()} autostart install ===\n"
        f"command: {command!r}\n"
        f"returncode: {rc}\n"
        f"output:\n{output}\n"
    )
    log_path = _append_autostart_log(state_dir, "autostart-install.log", log_entry)
    if rc != 0:
        print("开机自启注册失败（未修改现有任务？仅记录了本次失败）。")
        print(f"  详情日志: {log_path}")
        print("  常见原因：当前终端没有足够权限创建任务计划程序任务（请用管理员 PowerShell 重试）。")
        return 1
    print(f"开机自启已注册: 任务 {task_name}（登录时触发 ONLOGON，最低权限）。")
    print(f"  任务动作: {command[-1]}")
    print(f"  注册日志: {log_path}")
    print("  注销: mcpctl autostart uninstall")
    return 0


def uninstall_autostart(
    args: argparse.Namespace,
    *,
    runner: Callable[..., subprocess.CompletedProcess] = _default_runner,
    platform_name: Optional[str] = None,
) -> int:
    state_dir = _resolve(args.state_dir)
    platform_name = os.name if platform_name is None else platform_name
    if platform_name != "nt":
        print("开机自启仅支持 Windows 任务计划程序（当前系统不支持）。")
        return 1
    task_name = args.task_name
    query = runner(
        ["schtasks", "/Query", "/TN", task_name],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=30,
        check=False,
    )
    if int(query.returncode) != 0:
        print(f"开机自启任务 {task_name} 未注册（无需注销）。")
        return 0
    command = ["schtasks", "/Delete", "/TN", task_name, "/F"]
    try:
        proc = runner(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
            check=False,
        )
        rc = int(proc.returncode)
        output = (proc.stdout or "") + (proc.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        rc = 1
        output = f"{type(exc).__name__}: {exc}"
    log_entry = (
        f"=== {_now_iso()} autostart uninstall ===\n"
        f"command: {command!r}\n"
        f"returncode: {rc}\n"
        f"output:\n{output}\n"
    )
    log_path = _append_autostart_log(state_dir, "autostart-install.log", log_entry)
    if rc != 0:
        print(f"开机自启注销失败（任务 {task_name}）。详情日志: {log_path}")
        return 1
    print(f"开机自启已注销: 任务 {task_name}。注销日志: {log_path}")
    return 0


def query_autostart(
    task_name: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess] = _default_runner,
    platform_name: Optional[str] = None,
) -> Tuple[bool, str]:
    platform_name = os.name if platform_name is None else platform_name
    if platform_name != "nt":
        return False, "仅 Windows 支持"
    try:
        proc = runner(
            ["schtasks", "/Query", "/TN", task_name, "/FO", "LIST"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    if int(proc.returncode) == 0:
        return True, (proc.stdout or "").strip()
    return False, ((proc.stdout or "") + (proc.stderr or "")).strip()


def cmd_autostart(args: argparse.Namespace) -> int:
    action = getattr(args, "autostart_action", None)
    if action == "install":
        return install_autostart(args)
    if action == "uninstall":
        return uninstall_autostart(args)
    if action == "status":
        registered, detail = query_autostart(args.task_name)
        if os.name != "nt":
            print("开机自启状态: 仅 Windows 支持任务计划程序（当前系统不支持）。")
            return 0
        if registered:
            print(f"开机自启状态: 已注册（任务 {args.task_name}）")
            print(detail[:600])
        else:
            print(
                f"开机自启状态: 未注册（任务 {args.task_name}；默认不自动开启，"
                "仅显式运行 mcpctl autostart install 才注册）"
            )
        return 0
    print("用法: mcpctl autostart install | uninstall | status")
    return 2


def run_autostart_task(
    state_dir: Path, start_callable: Callable[[], int]
) -> int:
    """Run start under the scheduled task, appending all output to a log file."""
    log_path = Path(state_dir) / "logs" / "autostart-run.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with log_path.open("a", encoding="utf-8", newline="\n") as log:
            log.write(f"=== {_now_iso()} autostart-run begin ===\n")
            log.flush()
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                print(f"[{_now_iso()}] mcpctl autostart-run start")
                rc = 1
                try:
                    rc = int(start_callable())
                except SystemExit as exc:
                    code = exc.code
                    rc = int(code) if isinstance(code, int) else (1 if code else 0)
                except BaseException:  # noqa: BLE001 - log everything for postmortem
                    traceback.print_exc()
                    rc = 1
                print(f"[{_now_iso()}] mcpctl autostart-run exit={rc}")
            log.write("\n")
        return rc
    except OSError as exc:
        print(f"autostart-run: 无法写入日志 {log_path}: {exc}", file=sys.stderr)
        return 1


def cmd_autostart_run(args: argparse.Namespace) -> int:
    state_dir = _resolve(args.state_dir)
    return run_autostart_task(state_dir, lambda: cmd_start(args))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def cmd_console(args: argparse.Namespace) -> int:
    from .console import run_console

    return run_console(args)


# ---------------------------------------------------------------------------
# D6: client config generator (Codex / Streamable HTTP)
# ---------------------------------------------------------------------------

CODEX_SERVER_NAME = "mcp_gateway"
CODEX_ENV_VAR = "MCP_GATEWAY_TOKEN"
CODEX_CLIENT_NAME = "codex"


def _ps_literal(value: str) -> str:
    """Single-quoted PowerShell literal (escapes embedded single quotes)."""
    return "'" + str(value).replace("'", "''") + "'"


def render_codex_config(
    *,
    port: int = DEFAULT_PORT,
    token_file: str | Path = DEFAULT_TOKEN_FILE,
) -> Dict[str, Any]:
    """Render paste-ready Codex config and env commands WITHOUT reading the token.

    The token value is never loaded, printed, or embedded here: both the TOML
    snippet and the PowerShell commands reference the gitignored token file or
    the environment variable by name only.
    """
    token_path = _resolve(token_file)
    url = f"http://{PROXY_HOST}:{int(port)}{PROXY_PATH}"
    snippet = "\n".join(
        [
            f"[mcp_servers.{CODEX_SERVER_NAME}]",
            f'url = "{url}"',
            f'bearer_token_env_var = "{CODEX_ENV_VAR}"',
            f'http_headers = {{ "{CODEX_HEADER_NAME}" = "{CODEX_CLIENT_NAME}" }}',
        ]
    )
    ps_path = _ps_literal(str(token_path))
    session_command = (
        f"$env:{CODEX_ENV_VAR} = (Get-Content -Raw -LiteralPath {ps_path}).Trim()"
    )
    user_command = (
        f"[Environment]::SetEnvironmentVariable('{CODEX_ENV_VAR}', "
        f"(Get-Content -Raw -LiteralPath {ps_path}).Trim(), 'User')"
    )
    return {
        "client": CODEX_CLIENT_NAME,
        "server_name": CODEX_SERVER_NAME,
        "transport": "streamable-http",
        "url": url,
        "env_var": CODEX_ENV_VAR,
        "header_name": CODEX_HEADER_NAME,
        "header_value": CODEX_CLIENT_NAME,
        "token_file": str(token_path),
        "token_file_exists": token_path.exists(),
        "snippet": snippet,
        "powershell_session": session_command,
        "powershell_user": user_command,
    }


def format_codex_config(info: Mapping[str, Any]) -> str:
    lines = [
        "# Codex 配置片段（Streamable HTTP，共用现有本机网关 127.0.0.1）",
        "# 复制到 ~/.codex/config.toml（Windows: %USERPROFILE%\\.codex\\config.toml）；",
        "# mcpctl 只打印，不直接修改你的 config.toml；令牌值不写进配置，只经环境变量。",
        "",
        info["snippet"],
        "",
        "# 在当前 PowerShell 会话设置环境变量（从 gitignored 令牌文件读取，不打印值）:",
        info["powershell_session"],
        "",
        "# 可选：写入当前用户环境变量（新开终端生效；同样不把令牌值写进 config.toml）:",
        info["powershell_user"],
        "",
        "# 自查：四件事 = list_tools 与豆包一致 / 读真实 README / 写被拦批准后重发成功 / 删默认拒绝。",
        "# 终端里不要 echo $env:MCP_GATEWAY_TOKEN；不要提交 config.toml 或令牌文件。",
    ]
    if not info.get("token_file_exists"):
        lines.append(
            f"# 注意：令牌文件当前不存在（{info['token_file']}），先运行 mcpctl start 生成后再设置环境变量。"
        )
    lines.append(
        "# 未实测说明：本命令只生成配置；真实 Codex CLI/IDE/桌面端接入需在安装 Codex 后实测，"
        "当前只在仓库自测中模拟了 HTTP 客户端行为。"
    )
    return "\n".join(lines)


def cmd_config(args: argparse.Namespace) -> int:
    target = str(getattr(args, "target", "codex") or "codex").lower()
    if target != "codex":
        print(f"不支持的配置目标: {target}（当前仅支持 codex）", file=sys.stderr)
        return 2
    info = render_codex_config(port=int(getattr(args, "port", DEFAULT_PORT)), token_file=args.token_file)
    print(format_codex_config(info))
    return 0


# ---------------------------------------------------------------------------
# D7: setup orchestrator and uninstall
# ---------------------------------------------------------------------------


def _proxy_url(port: int) -> str:
    return f"http://{PROXY_HOST}:{int(port)}{PROXY_PATH}"


def parse_client_selection(
    raw: Optional[str], clients: Sequence[client_config.ClientInfo]
) -> Optional[List[client_config.ClientInfo]]:
    """Parse ``--clients`` / prompt answers into ClientInfo objects.

    Accepts ``all``, ``none``, keys (``codex,cursor,claude-code,doubao``) and
    the 1-based numbers printed by the interactive list. Returns ``None`` for
    ``raw is None`` (caller decides: prompt or default).
    """
    installed = [c for c in clients if c.installed]
    if raw is None:
        return None
    text = str(raw).strip().lower()
    if text in {"", "none", "skip"}:
        return []
    if text == "all":
        return list(installed)
    by_key = {c.key: c for c in clients}
    selected: List[client_config.ClientInfo] = []
    for token in [part.strip() for part in text.replace(" ", ",").split(",") if part.strip()]:
        if token.isdigit():
            index = int(token) - 1
            if index < 0 or index >= len(installed):
                raise ValueError(f"编号超出范围: {token}")
            client = installed[index]
        elif token in by_key:
            client = by_key[token]
            if not client.installed:
                raise ValueError(f"未检测到客户端: {token}")
        else:
            raise ValueError(f"未知客户端: {token}")
        if client not in selected:
            selected.append(client)
    return selected


def _print_detected_clients(clients: Sequence[client_config.ClientInfo], output_fn: Callable[[str], None]) -> None:
    installed = [c for c in clients if c.installed]
    if not installed:
        output_fn("未检测到已安装客户端（豆包 / Codex / Cursor / Claude Code），跳过客户端配置。")
        return
    output_fn("检测到已安装客户端:")
    for index, client in enumerate(installed, 1):
        mode = "写配置" if client.mode == "auto" else "需界面手动新建连接器（向导打印参数）"
        output_fn(f"  [{index}] {client.label} — {mode} — {client.config_path or '无本地配置文件'}")


def _choose_clients(
    args: argparse.Namespace,
    clients: Sequence[client_config.ClientInfo],
    *,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> Optional[List[client_config.ClientInfo]]:
    """Resolve which detected clients to configure.

    Explicit flags win: ``--no-clients`` → none; ``--clients ...`` → parsed.
    Interactive terminal → numbered checkbox prompt (default all detected).
    Non-interactive without ``--yes`` → skip (never patch user configs by
    accident); ``--yes`` → all detected clients.
    """
    installed = [c for c in clients if c.installed]
    if getattr(args, "no_clients", False):
        output_fn("客户端配置: 已跳过（--no-clients）。")
        return []
    if getattr(args, "clients", None) is not None:
        try:
            return parse_client_selection(str(args.clients), clients)
        except ValueError as exc:
            output_fn(f"客户端选择无效: {exc}")
            return None
    if not installed:
        _print_detected_clients(clients, output_fn)
        return []
    if getattr(args, "yes", False):
        return list(installed)
    if not sys.stdin.isatty():
        output_fn("检测到客户端但当前不是交互终端：未改动任何客户端配置（使用 --clients all 或 --yes 选择接入）。")
        return []
    _print_detected_clients(clients, output_fn)
    while True:
        try:
            answer = _prompt(
                "要接入的客户端（编号逗号分隔 / all / none；豆包需手动建连接器）",
                input_fn,
                "all",
            )
        except WizardCancelled:
            output_fn("未读取到客户端选择，跳过客户端配置。")
            return []
        try:
            return parse_client_selection(answer, clients)
        except ValueError as exc:
            output_fn(f"选择无效: {exc}")


def _http_get_local(port: int, path: str = "/", timeout: float = 1.0) -> Optional[Tuple[int, bytes]]:
    conn = http.client.HTTPConnection(PROXY_HOST, int(port), timeout=timeout)
    try:
        conn.request("GET", path, headers={"Host": f"{PROXY_HOST}:{int(port)}"})
        response = conn.getresponse()
        data = response.read(4096)
        return int(response.status), data
    except OSError:
        return None
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


def _is_our_console_on_port(port: int) -> bool:
    result = _http_get_local(int(port))
    return bool(result and result[0] == 200 and b"MCP Gateway" in result[1])


def console_state_path(state_dir: Path) -> Path:
    return Path(state_dir) / "console.json"


def load_console_state(state_dir: Path) -> Optional[Dict[str, Any]]:
    path = console_state_path(state_dir)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def save_console_state(state_dir: Path, state: Mapping[str, Any]) -> None:
    directory = Path(state_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = console_state_path(directory)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(
        json.dumps(dict(state), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(temp, path)


def clear_console_state(state_dir: Path) -> None:
    try:
        console_state_path(state_dir).unlink()
    except OSError:
        pass


def _console_cmdline_is_ours(pid: int) -> bool:
    cmdline = _process_cmdline(pid).lower()
    return ("gateway.ctl" in cmdline or "mcpctl.py" in cmdline) and "console" in cmdline


def start_console_background(
    args: argparse.Namespace,
    *,
    console_port: Optional[int] = None,
    open_browser: bool = True,
    output_fn: Callable[[str], None] = print,
) -> Optional[str]:
    """Ensure the local console is running (reuse or spawn detached) and optionally open it."""
    state_dir = _resolve(getattr(args, "state_dir", DEFAULT_STATE_DIR))
    config_path = _resolve(getattr(args, "config", DEFAULT_CONFIG))
    token_file = _resolve(getattr(args, "token_file", DEFAULT_TOKEN_FILE))
    requested = int(
        console_port
        if console_port is not None
        else getattr(args, "console_port", None) or DEFAULT_CONSOLE_PORT
    )
    recorded = load_console_state(state_dir) or {}
    if recorded.get("url") and recorded.get("port") and _is_our_console_on_port(int(recorded["port"])):
        url = str(recorded["url"])
        output_fn(f"控制台已在运行: {url}")
        if open_browser:
            try:
                webbrowser.open(url)
            except Exception:  # noqa: BLE001 - opening a browser is best effort
                pass
        return url
    chosen: Optional[int] = None
    for candidate in range(requested, requested + 20):
        if _is_our_console_on_port(candidate):
            url = f"http://{PROXY_HOST}:{candidate}/"
            listener = _port_listener_pid(candidate)
            save_console_state(
                state_dir,
                {
                    "schema": CONSOLE_STATE_SCHEMA,
                    "pid": listener,
                    "port": candidate,
                    "url": url,
                    "started_at": _now_iso(),
                    "reused": True,
                },
            )
            output_fn(f"控制台已在运行: {url}")
            if open_browser:
                try:
                    webbrowser.open(url)
                except Exception:  # noqa: BLE001
                    pass
            return url
        if not _port_open(PROXY_HOST, candidate):
            chosen = candidate
            break
    if chosen is None:
        output_fn(
            f"控制台未启动：{requested} 起连续端口都被占用；可稍后运行 mcp-gateway console --port <端口>。"
        )
        return None
    logs_dir = state_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    stdout_log = logs_dir / "console-stdout.log"
    stderr_log = logs_dir / "console-stderr.log"
    cmd = [
        sys.executable,
        "-m",
        "gateway.ctl",
        "--config",
        str(config_path),
        "--port",
        str(int(getattr(args, "port", DEFAULT_PORT))),
        "--token-file",
        str(token_file),
        "--state-dir",
        str(state_dir),
    ]
    if getattr(args, "trace_dir", None):
        cmd += ["--trace-dir", str(_resolve(args.trace_dir))]
    if getattr(args, "task_name", None):
        cmd += ["--task-name", str(args.task_name)]
    cmd += ["console", "--port", str(chosen), "--no-open"]
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        out_handle = open(stdout_log, "a", encoding="utf-8", newline="\n")
        err_handle = open(stderr_log, "a", encoding="utf-8", newline="\n")
    except OSError as exc:
        output_fn(f"控制台启动失败: {exc}")
        return None
    try:
        out_handle.write(f"\n=== {_now_iso()} mcp-gateway console (setup) ===\n")
        out_handle.flush()
        popen_kwargs: Dict[str, Any] = dict(
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=out_handle,
            stderr=err_handle,
            env=env,
            close_fds=True,
        )
        if os.name == "nt":
            popen_kwargs["creationflags"] = (
                subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
            )
        else:
            popen_kwargs["start_new_session"] = True
        proc = subprocess.Popen(cmd, **popen_kwargs)
    except OSError as exc:
        output_fn(f"控制台启动失败: {exc}")
        return None
    finally:
        out_handle.close()
        err_handle.close()
    deadline = time.time() + 15.0
    ready = False
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        if _is_our_console_on_port(chosen):
            ready = True
            break
        time.sleep(0.2)
    if not ready:
        _terminate_tree(proc.pid)
        output_fn(f"控制台启动失败：{PROXY_HOST}:{chosen} 未就绪（日志: {stderr_log}）")
        return None
    url = f"http://{PROXY_HOST}:{chosen}/"
    save_console_state(
        state_dir,
        {
            "schema": CONSOLE_STATE_SCHEMA,
            "pid": proc.pid,
            "port": chosen,
            "url": url,
            "started_at": _now_iso(),
            "config": str(config_path),
            "state_dir": str(state_dir),
            "stdout_log": str(stdout_log),
            "stderr_log": str(stderr_log),
        },
    )
    output_fn(f"控制台: {url}（后台运行；mcp-gateway uninstall 会一并停止）")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
    return url


def stop_console_background(
    state_dir: Path, *, output_fn: Callable[[str], None] = print
) -> bool:
    """Stop the console started by setup (only when its command line is ours)."""
    directory = _resolve(state_dir)
    state = load_console_state(directory) or {}
    pids: List[int] = []
    pid = int(state.get("pid") or 0)
    if pid and _pid_alive(pid) and _console_cmdline_is_ours(pid):
        pids.append(pid)
    elif state.get("port"):
        listener = _port_listener_pid(int(state["port"])) or 0
        if listener and _pid_alive(listener) and _console_cmdline_is_ours(listener):
            pids.append(listener)
    stopped = False
    for candidate in pids:
        _terminate_tree(candidate)
        stopped = True
    if stopped:
        port = int(state.get("port") or 0)
        if port:
            _wait_port_closed(port, timeout=5.0)
        output_fn("控制台已停止。")
    if console_state_path(directory).exists():
        clear_console_state(directory)
    return stopped


def cmd_setup(args: argparse.Namespace) -> int:
    """D7 one-shot setup: wizard → clients → start → console → self-check."""
    config_path = _resolve(args.config)
    rc = run_wizard(config_path, assume_yes=bool(getattr(args, "yes", False)))
    if rc != 0:
        return rc
    if getattr(args, "config_only", False):
        return 0
    try:
        cfg = load_proxy_config(config_path)
    except (OSError, ValueError, KeyError) as exc:
        print(f"配置错误: {exc}")
        return 2
    clients = client_config.detect_clients()
    selected = _choose_clients(args, clients)
    if selected is None:
        return 2
    rc = cmd_start(args)
    if rc != 0:
        return rc
    port = int(getattr(args, "port", DEFAULT_PORT))
    url = _proxy_url(port)
    token_file = _resolve(getattr(args, "token_file", DEFAULT_TOKEN_FILE))
    if selected:
        print("客户端配置:")
        for client in selected:
            if client.key == "doubao":
                info = client_config.connector_instructions(url, token_file, port=port)
                print("  豆包: 已检测到安装，但没有本地 MCP 配置文件（需在豆包界面新建连接器）:")
                print(f"    URL: {info['url']} | 传输: {info['transport']}")
                print(f"    Header: {info['header']}（令牌不显示，先复制到剪贴板）")
                print(f"    复制令牌: {info['clipboard_command']}")
                continue
            result = client_config.apply_client(
                client,
                url=url,
                token_file=token_file,
                persist_env=not bool(getattr(args, "no_env_write", False)),
            )
            if result["action"] == "error":
                print(f"  {client.label}: 写入失败 — {result['error']}（{result['config_path']}）")
                continue
            label = {
                "created": "已写入（新建）",
                "updated": "已更新",
                "unchanged": "已是最新（未改动，未新增备份）",
            }.get(result["action"], result["action"])
            backup_text = f"；写前备份: {result['backup']}" if result.get("backup") else ""
            print(f"  {client.label}: {label} {result['config_path']}{backup_text}")
            if client.key == "codex":
                if result.get("env_persisted"):
                    print(
                        f"    环境变量 {client_config.CODEX_ENV_VAR}: 已写入当前用户环境变量（新开终端或重启 Codex 后生效）"
                    )
                else:
                    hint = client_config.shell_env_hint(client_config.CODEX_ENV_VAR, token_file)
                    reason = "按 --no-env-write 跳过" if getattr(args, "no_env_write", False) else "未能自动写入"
                    print(f"    环境变量 {client_config.CODEX_ENV_VAR}: {reason}；可手动设置: {hint}")
    else:
        print("客户端配置: 未选择任何客户端（可再次运行 setup 选择）。")
    if not getattr(args, "no_console", False):
        start_console_background(
            args,
            console_port=getattr(args, "console_port", None),
            open_browser=not bool(getattr(args, "no_open", False)),
        )
    allowed_dirs = [d for spec in cfg.upstreams for d in spec.allowed_dirs]
    try:
        token = token_file.read_text(encoding="utf-8").strip()
    except OSError:
        token = ""
    if not token:
        print("自检失败：读取不到令牌文件。")
        return 1
    print("运行自检（连通性 + 读文件）...")
    result = run_selfcheck(url, token, allowed_dirs[0] if allowed_dirs else str(ROOT))
    for line in format_selfcheck(result):
        print(line)
    if result.ok:
        print(
            "完成：网关已启动，控制台在本机 127.0.0.1。写操作会先进入待审批，"
            "本机执行 mcp-gateway approve <approval_id> 后由客户端原样重发才会执行。"
        )
    else:
        print("setup 已完成配置，但自检未通过；请查看上方失败项与 mcp-gateway logs。")
    return 0 if result.ok else 1


def cmd_uninstall(args: argparse.Namespace) -> int:
    """Stop services, withdraw gateway entries from client configs; keep local data."""
    if not bool(getattr(args, "yes", False)) and sys.stdin.isatty():
        try:
            answer = input(
                "确认卸载 mcp-gateway？将停止网关/控制台并移除客户端配置里的网关条目"
                "（本地配置/令牌/轨迹保留）[y/N]: "
            ).strip().lower()
        except EOFError:
            answer = "n"
        if answer not in {"y", "yes"}:
            print("已取消卸载。")
            return 1
    print("卸载 mcp-gateway（撤回配置 + 停止服务）")
    state_dir = _resolve(getattr(args, "state_dir", DEFAULT_STATE_DIR))
    rc = 0
    stop_console_background(state_dir)
    rc_stop = cmd_stop(args)
    if rc_stop != 0:
        rc = rc_stop
    if os.name == "nt":
        registered, _detail = query_autostart(getattr(args, "task_name", DEFAULT_TASK_NAME))
        if registered:
            rc_auto = uninstall_autostart(args)
            if rc_auto != 0:
                rc = rc_auto
        else:
            print("开机自启: 未注册（跳过）")
    print("撤回客户端网关条目:")
    changed_any = False
    for client in client_config.detect_clients():
        if client.mode != "auto" or not client.config_path:
            continue
        result = client_config.revert_client(client)
        action = result.get("action")
        if action == "absent":
            if os.path.exists(client.config_path):
                print(f"  {client.label}: 无网关条目（未改动）")
            continue
        changed_any = True
        if action == "error":
            print(f"  {client.label}: 撤回失败 — {result.get('error')}")
            rc = 1
        else:
            backup_text = f"；撤回前备份: {result['backup']}" if result.get("backup") else ""
            print(f"  {client.label}: 已移除网关条目 {result['config_path']}{backup_text}")
    if not changed_any:
        print("  (没有需要撤回的客户端配置)")
    print("豆包: 没有本地配置文件可撤回；如界面里建过网关连接器，请在豆包中手动删除。")
    print(f"本地数据保留: {ROOT}（配置 / 令牌 / 轨迹；确认不再需要可手动删除该目录）")
    print("卸载完成。")
    return rc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp-gateway",
        description="mcp-gateway：本地 MCP 治理网关（安装向导 / 启停 / 审批 / 控制台 / 卸载）",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"mcp-gateway {PACKAGE_VERSION} (gateway {GATEWAY_VERSION})",
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="本地代理配置路径")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="监听端口（默认 8765）")
    parser.add_argument(
        "--token-file", default=str(DEFAULT_TOKEN_FILE), help="持久化令牌文件（gitignored）"
    )
    parser.add_argument(
        "--state-dir", default=str(DEFAULT_STATE_DIR), help="运行状态与日志目录（默认 var/mcpctl）"
    )
    parser.add_argument("--trace-dir", default=None, help="覆盖配置里的轨迹目录（测试/隔离用）")
    parser.add_argument("--task-name", default=DEFAULT_TASK_NAME, help="Windows 自启任务名")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser(
        "setup",
        aliases=["init"],
        help="首次运行向导：选允许目录 → 检测并写入客户端配置 → 起服务 → 打开控制台 → 自检",
    )
    p.add_argument("--yes", action="store_true", help="使用默认值非交互（允许目录=当前项目，接入全部已检测客户端）")
    p.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    p.add_argument("--no-console", action="store_true", help="不启动后台控制台")
    p.add_argument("--no-clients", action="store_true", help="不改动任何客户端配置")
    p.add_argument(
        "--clients",
        default=None,
        help="接入哪些客户端：all / none / 逗号分隔 codex,cursor,claude-code,doubao",
    )
    p.add_argument(
        "--console-port",
        type=int,
        default=None,
        help="控制台监听端口（默认 8766；被占用时自动顺延）",
    )
    p.add_argument(
        "--no-env-write",
        action="store_true",
        help="不写入用户级环境变量 MCP_GATEWAY_TOKEN（由调用方自行提供）",
    )
    p.add_argument(
        "--config-only",
        action="store_true",
        help="只生成配置文件后退出（不起服务、不写客户端配置）",
    )
    p.add_argument(
        "--start-timeout",
        type=float,
        default=120.0,
        help="等待代理就绪的秒数（默认 120：首次 npx 下载上游可能较慢）",
    )
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("start", help="启动代理（幂等；已在运行不重复起；端口占用给诊断）")
    p.add_argument("--no-wizard", action="store_true", help="配置缺失时不进入向导")
    p.add_argument(
        "--start-timeout",
        type=float,
        default=120.0,
        help="等待代理就绪的秒数（默认 120：首次 npx 下载上游可能较慢）",
    )
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("stop", help="干净停止代理并确认端口释放")
    p.set_defaults(func=cmd_stop)

    p = sub.add_parser("restart", help="停止后重新启动（令牌保持不变）")
    p.set_defaults(func=cmd_restart)

    p = sub.add_parser("status", help="一屏查看运行/模式/规则命中/待审批/允许目录/轨迹校验")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser(
        "console", help="启动本机控制台（仅 127.0.0.1；实时状态 / 审批队列 / 轨迹 / 按日计数）"
    )
    p.add_argument(
        "--console-port",
        "--port",
        dest="console_port",
        type=int,
        default=8766,
        help="控制台监听端口（默认 8766；始终只绑定 127.0.0.1）",
    )
    p.add_argument("--no-open", action="store_true", help="不自动打开系统默认浏览器")
    p.set_defaults(func=cmd_console)

    p = sub.add_parser("config", help="生成客户端接入配置片段（不直接修改用户配置，不输出令牌值）")
    p.add_argument("target", choices=["codex"], help="配置目标客户端（当前仅 codex）")
    p.set_defaults(func=cmd_config)

    p = sub.add_parser("list", help="列出待审批与已批准待重发的写调用")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("approve", help="批准一条待审批写调用（一次性、限时）")
    p.add_argument("approval_id")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_approve)

    p = sub.add_parser("deny", help="拒绝一条待审批写调用")
    p.add_argument("approval_id")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_deny)

    p = sub.add_parser(
        "false-positive",
        aliases=["fp"],
        help="把一次被拦截事件标记为误伤并写原因（仅保存计数与哈希）",
    )
    p.add_argument("event_id", help="拦截事件编号 evt-xxxxxxxxxxxx")
    p.add_argument("--reason", required=True, help="误伤原因（仅保存 SHA-256，不落原文）")
    p.set_defaults(func=cmd_false_positive)

    p = sub.add_parser("verify", help="校验代理轨迹与审批链哈希链")
    p.add_argument("--all", action="store_true", help="校验全部代理轨迹（默认最新一条）")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("logs", help="查看代理 stdout/stderr 与自启日志")
    p.add_argument("--lines", type=int, default=30)
    p.set_defaults(func=cmd_logs)

    p = sub.add_parser(
        "rotate-token", help="显式轮换令牌（旧令牌失效；打印豆包连接器重建提醒）"
    )
    p.set_defaults(func=cmd_rotate_token)

    p = sub.add_parser("autostart", help="Windows 任务计划程序开机自启（默认关闭，仅显式安装）")
    p.add_argument("autostart_action", choices=["install", "uninstall", "status"])
    p.set_defaults(func=cmd_autostart)

    p = sub.add_parser("autostart-run", help="内部入口：Windows 任务计划程序登录触发时调用")
    p.set_defaults(func=cmd_autostart_run)

    p = sub.add_parser(
        "uninstall",
        help="卸载：停止网关与控制台，撤回客户端配置里的网关条目（本地数据保留）",
    )
    p.add_argument("--yes", action="store_true", help="不询问确认，直接卸载")
    p.set_defaults(func=cmd_uninstall)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("已取消。", file=sys.stderr)
        return 130
    except BrokenPipeError:
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
