"""D7: detect installed MCP clients and patch their config files for the setup wizard.

What gets written, per client:

* **Codex** — ``~/.codex/config.toml``: a ``[mcp_servers.mcp_gateway]`` table
  (Streamable HTTP URL, ``bearer_token_env_var = "MCP_GATEWAY_TOKEN"``,
  ``X-MCP-Client = "codex"``). The token value is **never** written into the
  TOML; the wizard persists the user-level environment variable separately.
* **Cursor** — ``~/.cursor/mcp.json``: ``mcpServers["mcp-gateway"]`` with
  ``url`` and ``headers`` (Bearer token + ``X-MCP-Client: cursor``).
* **Claude Code** — ``~/.claude.json``: ``mcpServers["mcp-gateway"]`` with
  ``type: "http"``, ``url`` and ``headers`` (Bearer + ``X-MCP-Client: claude-code``).
* **豆包 (Doubao desktop)** — there is no local MCP config file to patch (the
  connector is created in the app UI and has no header editor), so the wizard
  only prints the connector parameters and a clipboard command that reads the
  token file without echoing it.

Every writer is additive and idempotent: only the gateway entry is touched,
the original file is copied to ``<name>.mcp-gateway.bak-<timestamp>`` before
the first change, and running the same setup again leaves the file
byte-identical without creating another backup.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

SERVER_NAME = "mcp-gateway"
CODEX_SERVER_NAME = "mcp_gateway"
CODEX_ENV_VAR = "MCP_GATEWAY_TOKEN"
BACKUP_TAG = ".mcp-gateway.bak-"

CLIENT_KEYS: tuple[str, ...] = ("doubao", "codex", "cursor", "claude-code")
CLIENT_LABELS: Dict[str, str] = {
    "doubao": "豆包",
    "codex": "Codex",
    "cursor": "Cursor",
    "claude-code": "Claude Code",
}

_CODEX_HEADER_RE = re.compile(r"^\s*\[\s*mcp_servers\s*\.\s*mcp_gateway\s*\]\s*(?:#.*)?$")
_TABLE_HEADER_RE = re.compile(r"^\s*\[")


# ---------------------------------------------------------------------------
# paths and detection
# ---------------------------------------------------------------------------


def home_dir(env: Optional[Mapping[str, str]] = None) -> Path:
    """User home as seen through ``env`` (tests isolate by overriding it)."""
    env_map = os.environ if env is None else env
    if sys.platform.startswith("win"):
        raw = env_map.get("USERPROFILE") or env_map.get("HOME")
    else:
        raw = env_map.get("HOME") or env_map.get("USERPROFILE")
    return Path(raw) if raw else Path.home()


def _exists(path: Optional[Path]) -> bool:
    try:
        return bool(path) and Path(path).exists()
    except OSError:
        return False


@dataclass
class ClientInfo:
    key: str
    label: str
    installed: bool
    config_path: Optional[str]
    mode: str  # "auto" (config file patched) or "manual" (connector params printed)
    evidence: List[str] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "installed": self.installed,
            "config_path": self.config_path,
            "mode": self.mode,
            "evidence": list(self.evidence),
            "note": self.note,
        }


def _which(env: Mapping[str, str], name: str) -> Optional[str]:
    try:
        return shutil.which(name, path=env.get("PATH"))
    except Exception:  # noqa: BLE001 - detection must never crash the wizard
        return None


def detect_clients(
    env: Optional[Mapping[str, str]] = None,
    *,
    home: Optional[Path] = None,
    platform: Optional[str] = None,
) -> List[ClientInfo]:
    """Detect Doubao / Codex / Cursor / Claude Code from local evidence (read-only)."""
    env_map = dict(os.environ if env is None else env)
    platform_name = sys.platform if platform is None else platform
    home_path = Path(home) if home is not None else home_dir(env_map)
    is_win = platform_name.startswith("win")
    appdata = Path(env_map.get("APPDATA") or home_path / "AppData" / "Roaming")
    localappdata = Path(env_map.get("LOCALAPPDATA") or home_path / "AppData" / "Local")

    clients: List[ClientInfo] = []

    # --- 豆包 (Doubao desktop): detect only; connector is created in-app ---
    doubao_candidates: List[Path] = [home_path / ".doubao", home_path / "Doubao"]
    if is_win:
        doubao_candidates = [appdata / "Doubao", localappdata / "Doubao", *doubao_candidates]
    else:
        doubao_candidates += [home_path / ".config" / "Doubao", home_path / "Library" / "Application Support" / "Doubao"]
    doubao_evidence = [str(p) for p in doubao_candidates if _exists(p)]
    doubao_bin = _which(env_map, "doubao")
    if doubao_bin:
        doubao_evidence.append(doubao_bin)
    clients.append(
        ClientInfo(
            key="doubao",
            label=CLIENT_LABELS["doubao"],
            installed=bool(doubao_evidence),
            config_path=None,
            mode="manual",
            evidence=doubao_evidence,
            note="豆包没有本地 MCP 配置文件：向导打印连接器参数与复制令牌命令，需在豆包界面新建连接器。",
        )
    )

    # --- Codex ---
    codex_dir = home_path / ".codex"
    codex_config = codex_dir / "config.toml"
    codex_evidence: List[str] = []
    if _exists(codex_dir):
        codex_evidence.append(str(codex_dir))
    codex_bin = _which(env_map, "codex") or _which(env_map, "codex.cmd")
    if codex_bin:
        codex_evidence.append(codex_bin)
    clients.append(
        ClientInfo(
            key="codex",
            label=CLIENT_LABELS["codex"],
            installed=bool(codex_evidence),
            config_path=str(codex_config),
            mode="auto",
            evidence=codex_evidence,
            note="写入 [mcp_servers.mcp_gateway]；令牌只经环境变量 MCP_GATEWAY_TOKEN，不写进 config.toml。",
        )
    )

    # --- Cursor ---
    cursor_config = home_path / ".cursor" / "mcp.json"
    cursor_evidence: List[str] = []
    cursor_candidates: List[Path] = [home_path / ".cursor"]
    if is_win:
        cursor_candidates += [
            appdata / "Cursor",
            localappdata / "Programs" / "cursor",
            localappdata / "Cursor",
        ]
    elif platform_name == "darwin":
        cursor_candidates += [home_path / "Library" / "Application Support" / "Cursor"]
    else:
        cursor_candidates += [home_path / ".config" / "Cursor"]
    for candidate in cursor_candidates:
        if _exists(candidate):
            cursor_evidence.append(str(candidate))
    cursor_bin = _which(env_map, "cursor") or _which(env_map, "cursor.cmd")
    if cursor_bin:
        cursor_evidence.append(cursor_bin)
    clients.append(
        ClientInfo(
            key="cursor",
            label=CLIENT_LABELS["cursor"],
            installed=bool(cursor_evidence),
            config_path=str(cursor_config),
            mode="auto",
            evidence=cursor_evidence,
            note="写入 ~/.cursor/mcp.json 的 mcpServers.mcp-gateway（url + headers）。",
        )
    )

    # --- Claude Code ---
    claude_config = home_path / ".claude.json"
    claude_evidence: List[str] = []
    if _exists(claude_config):
        claude_evidence.append(str(claude_config))
    if _exists(home_path / ".claude"):
        claude_evidence.append(str(home_path / ".claude"))
    claude_bin = _which(env_map, "claude") or _which(env_map, "claude.cmd")
    if claude_bin:
        claude_evidence.append(claude_bin)
    clients.append(
        ClientInfo(
            key="claude-code",
            label=CLIENT_LABELS["claude-code"],
            installed=bool(claude_evidence),
            config_path=str(claude_config),
            mode="auto",
            evidence=claude_evidence,
            note="写入 ~/.claude.json 的 mcpServers.mcp-gateway（type=http + headers）。",
        )
    )
    return clients


def select_installed(clients: Sequence[ClientInfo]) -> List[ClientInfo]:
    return [client for client in clients if client.installed]


# ---------------------------------------------------------------------------
# backup + result helpers
# ---------------------------------------------------------------------------


def _now_stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def backup_path_for(path: Path, *, stamp: Optional[str] = None) -> Path:
    base = Path(path)
    stamp = stamp or _now_stamp()
    candidate = base.with_name(base.name + BACKUP_TAG + stamp)
    counter = 2
    while candidate.exists():
        candidate = base.with_name(base.name + BACKUP_TAG + f"{stamp}-{counter}")
        counter += 1
    return candidate


def backup_file(path: Path) -> Optional[Path]:
    """Copy ``path`` aside before modification; None when there is nothing to back up."""
    source = Path(path)
    if not source.exists():
        return None
    target = backup_path_for(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return target


def _result(
    client: str,
    config_path: Optional[Path],
    action: str,
    *,
    backup: Optional[Path] = None,
    error: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "client": client,
        "config_path": str(config_path) if config_path is not None else None,
        "action": action,
        "backup": str(backup) if backup is not None else None,
        "error": error,
    }


def _atomic_write(path: Path, text: str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".mcp-gateway.tmp")
    temp.write_text(text, encoding="utf-8", newline="")
    os.replace(temp, target)


# ---------------------------------------------------------------------------
# TOML: Codex
# ---------------------------------------------------------------------------


def render_codex_block(url: str) -> str:
    return "\n".join(
        [
            f"[mcp_servers.{CODEX_SERVER_NAME}]",
            f'url = "{url}"',
            f'bearer_token_env_var = "{CODEX_ENV_VAR}"',
            'http_headers = { "X-MCP-Client" = "codex" }',
        ]
    )


def _find_codex_section(lines: Sequence[str]) -> Optional[tuple[int, int]]:
    for index, line in enumerate(lines):
        if _CODEX_HEADER_RE.match(line):
            end = index + 1
            while end < len(lines) and not _TABLE_HEADER_RE.match(lines[end]):
                end += 1
            return index, end
    return None


def upsert_codex_config(path: Path, url: str) -> Dict[str, Any]:
    """Insert or refresh ``[mcp_servers.mcp_gateway]``; preserve every other line."""
    target = Path(path)
    block = render_codex_block(url)
    block_lines = block.split("\n")
    if target.exists():
        try:
            original = target.read_text(encoding="utf-8")
        except OSError as exc:
            return _result("codex", target, "error", error=f"读取失败: {exc}")
    else:
        original = ""
    newline = "\r\n" if "\r\n" in original else "\n"
    lines = original.splitlines()
    span = _find_codex_section(lines)
    if span is not None:
        start, end = span
        while end > start + 1 and lines[end - 1].strip() == "":
            end -= 1  # ignore trailing blank lines in the comparison
        if [line.rstrip() for line in lines[start:end]] == block_lines:
            return _result("codex", target, "unchanged")
        updated_lines = lines[:start] + block_lines + lines[end:]
        action = "updated"
    else:
        updated_lines = list(lines)
        if updated_lines and updated_lines[-1].strip() != "":
            updated_lines.append("")
        updated_lines += block_lines
        action = "created" if not target.exists() else "updated"
    backup = backup_file(target) if target.exists() else None
    _atomic_write(target, newline.join(updated_lines) + newline)
    return _result("codex", target, action, backup=backup)


def remove_codex_config(path: Path) -> Dict[str, Any]:
    target = Path(path)
    if not target.exists():
        return _result("codex", target, "absent")
    try:
        original = target.read_text(encoding="utf-8")
    except OSError as exc:
        return _result("codex", target, "error", error=f"读取失败: {exc}")
    newline = "\r\n" if "\r\n" in original else "\n"
    lines = original.splitlines()
    span = _find_codex_section(lines)
    if span is None:
        return _result("codex", target, "absent")
    start, end = span
    # also drop one blank separator line we may have added before the block
    updated_lines = lines[:start] + lines[end:]
    backup = backup_file(target)
    _atomic_write(target, newline.join(updated_lines) + newline)
    return _result("codex", target, "removed", backup=backup)


# ---------------------------------------------------------------------------
# JSON: Cursor / Claude Code
# ---------------------------------------------------------------------------


def _detect_indent(text: str) -> int:
    match = re.search(r"\n([ \t]+)\"", text)
    if match and match.group(1).startswith("\t"):
        return 2
    if match:
        width = len(match.group(1))
        if width in (2, 4):
            return width
    return 2


def _json_server_entry(client: str, url: str, token: str) -> Dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {token}",
        "X-MCP-Client": client,
    }
    if client == "claude-code":
        return {"type": "http", "url": url, "headers": headers}
    return {"url": url, "headers": headers}


def upsert_json_config(client: str, path: Path, url: str, token: str) -> Dict[str, Any]:
    """Add/replace only ``mcpServers["mcp-gateway"]`` in a JSON config file."""
    target = Path(path)
    original = ""
    data: Dict[str, Any] = {}
    if target.exists():
        try:
            original = target.read_text(encoding="utf-8")
        except OSError as exc:
            return _result(client, target, "error", error=f"读取失败: {exc}")
        if original.strip():
            try:
                loaded = json.loads(original)
            except json.JSONDecodeError as exc:
                return _result(
                    client, target, "error", error=f"现有配置不是合法 JSON，未修改: {exc}"
                )
            if not isinstance(loaded, dict):
                return _result(client, target, "error", error="现有配置顶层不是对象，未修改")
            data = loaded
    servers = data.get("mcpServers")
    if servers is None:
        servers = {}
    if not isinstance(servers, dict):
        return _result(client, target, "error", error="现有配置 mcpServers 不是对象，未修改")
    entry = _json_server_entry(client, url, token)
    if servers.get(SERVER_NAME) == entry:
        return _result(client, target, "unchanged")
    action = "updated" if SERVER_NAME in servers else ("created" if not target.exists() else "updated")
    servers[SERVER_NAME] = entry
    data["mcpServers"] = servers
    indent = _detect_indent(original) if original else 2
    rendered = json.dumps(data, ensure_ascii=False, indent=indent) + "\n"
    backup = backup_file(target) if target.exists() else None
    _atomic_write(target, rendered)
    return _result(client, target, action, backup=backup)


def remove_json_config(client: str, path: Path) -> Dict[str, Any]:
    target = Path(path)
    if not target.exists():
        return _result(client, target, "absent")
    try:
        original = target.read_text(encoding="utf-8")
        data = json.loads(original)
    except (OSError, json.JSONDecodeError) as exc:
        return _result(client, target, "error", error=f"读取或解析失败，未修改: {exc}")
    if not isinstance(data, dict):
        return _result(client, target, "error", error="顶层不是对象，未修改")
    servers = data.get("mcpServers")
    if not isinstance(servers, dict) or SERVER_NAME not in servers:
        return _result(client, target, "absent")
    del servers[SERVER_NAME]
    data["mcpServers"] = servers
    indent = _detect_indent(original)
    rendered = json.dumps(data, ensure_ascii=False, indent=indent) + "\n"
    backup = backup_file(target)
    _atomic_write(target, rendered)
    return _result(client, target, "removed", backup=backup)


# ---------------------------------------------------------------------------
# unified apply / revert
# ---------------------------------------------------------------------------


def apply_client(
    client: ClientInfo,
    *,
    url: str,
    token_file: Path,
    env: Optional[Mapping[str, str]] = None,
    persist_env: bool = True,
) -> Dict[str, Any]:
    """Write the gateway entry for one selected client; never prints the token."""
    token_file = Path(token_file)
    if client.key == "doubao":
        return _result("doubao", None, "manual", error=None)
    if client.key == "codex":
        result = upsert_codex_config(Path(str(client.config_path)), url)
        if result["action"] in {"created", "updated", "unchanged"}:
            result["env_var"] = CODEX_ENV_VAR
            if persist_env:
                token = token_file.read_text(encoding="utf-8").strip() if token_file.exists() else ""
                result["env_persisted"] = bool(token) and persist_user_env(CODEX_ENV_VAR, token)
            else:
                result["env_persisted"] = False
        return result
    token = token_file.read_text(encoding="utf-8").strip() if token_file.exists() else ""
    if not token:
        return _result(client.key, Path(str(client.config_path)), "error", error="令牌文件不存在")
    if client.key == "cursor":
        return upsert_json_config("cursor", Path(str(client.config_path)), url, token)
    if client.key == "claude-code":
        return upsert_json_config("claude-code", Path(str(client.config_path)), url, token)
    return _result(client.key, None, "error", error=f"未知客户端: {client.key}")


def revert_client(client: ClientInfo) -> Dict[str, Any]:
    """Remove only the gateway entry that setup added; other entries stay."""
    if client.key == "doubao":
        return _result("doubao", None, "manual")
    path = Path(str(client.config_path))
    if client.key == "codex":
        return remove_codex_config(path)
    if client.key in {"cursor", "claude-code"}:
        return remove_json_config(client.key, path)
    return _result(client.key, path, "error", error=f"未知客户端: {client.key}")


def connector_instructions(url: str, token_file: Path, port: int = 8765) -> Dict[str, Any]:
    """Doubao connector parameters + a clipboard command that never echoes the token."""
    token_path = Path(token_file)
    ps_path = "'" + str(token_path).replace("'", "''") + "'"
    return {
        "client": "doubao",
        "transport": "Streamable HTTP",
        "url": url,
        "header": "Authorization: Bearer <token>",
        "token_file": str(token_path),
        "clipboard_command": f"Set-Clipboard -Value \"Bearer $((Get-Content -Raw -LiteralPath {ps_path}).Trim())\"",
    }


# ---------------------------------------------------------------------------
# optional: persist the token env var for Codex (Windows user environment)
# ---------------------------------------------------------------------------


def persist_user_env(name: str, value: str) -> bool:
    """Persist an environment variable for the current user without putting it on a command line.

    Windows: writes ``HKCU\\Environment`` and broadcasts ``WM_SETTINGCHANGE``
    (new terminals see it; already-running processes do not). Other platforms
    return False — the wizard prints the export line instead of editing shell
    profiles behind the user's back.
    """
    if not sys.platform.startswith("win"):
        return False
    try:
        import ctypes
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        try:
            HWND_BROADCAST = 0xFFFF
            WM_SETTINGCHANGE = 0x001A
            SMTO_ABORTIFHUNG = 0x0002
            result = ctypes.c_ulong()
            ctypes.windll.user32.SendMessageTimeoutW(
                HWND_BROADCAST, WM_SETTINGCHANGE, 0, ctypes.c_wchar_p("Environment"), SMTO_ABORTIFHUNG, 2000, ctypes.byref(result)
            )
        except Exception:  # noqa: BLE001 - broadcast is best effort
            pass
        return True
    except Exception:  # noqa: BLE001 - never fail setup on env persistence
        return False


def shell_env_hint(name: str, token_file: Path) -> str:
    token_path = str(Path(token_file))
    if sys.platform.startswith("win"):
        ps_path = "'" + token_path.replace("'", "''") + "'"
        return f"$env:{name} = (Get-Content -Raw -LiteralPath {ps_path}).Trim()"
    quoted = "'" + token_path.replace("'", "'\"'\"'") + "'"
    return f"export {name}=\"$(cat {quoted})\""


__all__ = [
    "BACKUP_TAG",
    "CLIENT_KEYS",
    "CLIENT_LABELS",
    "CODEX_ENV_VAR",
    "CODEX_SERVER_NAME",
    "SERVER_NAME",
    "ClientInfo",
    "apply_client",
    "backup_file",
    "backup_path_for",
    "connector_instructions",
    "detect_clients",
    "home_dir",
    "persist_user_env",
    "remove_codex_config",
    "remove_json_config",
    "render_codex_block",
    "revert_client",
    "select_installed",
    "shell_env_hint",
    "upsert_codex_config",
    "upsert_json_config",
]
