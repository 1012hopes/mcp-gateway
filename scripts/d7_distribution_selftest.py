"""D7 distribution selftest: build the wheel/sdist and simulate a brand-new user.

Run from a repository checkout with the project venv:

    .venv\\Scripts\\python.exe scripts\\d7_distribution_selftest.py

What it proves (raw logs + JSON evidence under ``results/d7-distribution/``):

1. PyPI name availability for ``mcp-gateway`` (occupied) and candidate names;
2. ``uv build`` produces the wheel + sdist, wheel carries entry points and
   packaged data files (``gateway/_data/*``);
3. a clean room (fake HOME/APPDATA/LOCALAPPDATA, isolated ``MCP_GATEWAY_HOME``,
   isolated ports 18765/18766, a project directory with a sample file) runs
   the installed wheel via **uvx** with no access to the repository checkout:
   ``mcp-gateway setup --yes --no-env-write --no-open``;
4. setup picks the current project as the allowed dir, uses the ``npx``
   upstream, writes Codex / Cursor / Claude Code configs (with backups, only
   the gateway entry, token not printed), prints Doubao connector parameters,
   starts proxy + console, and its self-check passes;
5. a second identical setup run is idempotent (byte-identical files, no new
   backups, no duplicate blocks);
6. each auto-configured client's **written config file** is parsed as-is and
   used to connect over Streamable HTTP: tools/list, read the project file,
   write -> pending approval, approve via the installed CLI, resend -> file
   lands, delete -> denied; plus the real Codex CLI app-server against the
   wizard-written ``~/.codex/config.toml`` when available;
7. console screenshot for the README;
8. ``mcp-gateway uninstall --yes`` stops proxy + console, withdraws the gateway
   entries while preserving user entries, and keeps local data;
9. the token value never appears in any evidence file.

Nothing is published to PyPI, the MCP registry or any directory.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gateway.clients import BACKUP_TAG  # noqa: E402

RESULTS = ROOT / "results" / "d7-distribution"
RAW = RESULTS / "raw"
DIST = ROOT / "dist"
WORK = ROOT / "var" / "d7-dist" / "cleanroom"
PROXY_PORT = 18765
CONSOLE_PORT = 18766
PACKAGE_NAME = "mcp-gateway-cli"
VERSION = "0.1.0"
APPROVAL_RE = re.compile(r"apr-[0-9a-f]{6,32}")
RECORDED_AT = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

CHECKS: Dict[str, bool] = {}
CHECKS_ORDER: List[str] = []
SUMMARY: Dict[str, Any] = {}


def say(text: str = "") -> None:
    print(text, flush=True)


def check(name: str, ok: bool, detail: Any = None) -> bool:
    CHECKS[name] = bool(ok)
    CHECKS_ORDER.append(name)
    suffix = f" | {detail}" if detail is not None else ""
    say(f"{'PASS' if ok else 'FAIL'} {name}{suffix}")
    return bool(ok)


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> Optional[str]:
    try:
        return sha_bytes(path.read_bytes())
    except OSError:
        return None


def save_json(name: str, obj: Any) -> Path:
    path = RAW / name if "/" not in name else RESULTS / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def save_text(name: str, text: str) -> Path:
    path = RAW / name if "/" not in name else RESULTS / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def find_tool(name: str, fallbacks: List[Path]) -> Optional[Path]:
    found = shutil.which(name)
    if found:
        return Path(found)
    for candidate in fallbacks:
        if candidate.is_file():
            return candidate
    return None


def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def run_cmd(
    cmd: List[str],
    *,
    cwd: Optional[Path] = None,
    env: Optional[Dict[str, str]] = None,
    timeout: float = 300.0,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


# ---------------------------------------------------------------------------
# 1. PyPI package name occupancy
# ---------------------------------------------------------------------------


def pypi_lookup(name: str) -> Dict[str, Any]:
    url = f"https://pypi.org/pypi/{name}/json"
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        return {"name": name, "status": exc.code, "available": exc.code == 404}
    except Exception as exc:  # noqa: BLE001
        return {"name": name, "status": "error", "error": f"{type(exc).__name__}: {exc}", "available": None}
    info = data.get("info", {})
    releases = data.get("releases", {})
    uploads = sorted(
        (f.get("upload_time_iso_8601", "") for files in releases.values() for f in files), reverse=False
    )
    return {
        "name": name,
        "status": 200,
        "available": False,
        "version": info.get("version"),
        "summary": info.get("summary"),
        "home_page": info.get("home_page"),
        "project_urls": info.get("project_urls"),
        "release_count": len(releases),
        "first_upload": uploads[0] if uploads else None,
        "latest_upload": uploads[-1] if uploads else None,
    }


def step_name_check() -> Dict[str, Any]:
    say("\n== 1. PyPI name occupancy ==")
    occupant = pypi_lookup("mcp-gateway")
    candidates = [
        "mcp-gateway-cli",
        "mcp-gateway-proxy",
        "mcp-gateway-local",
        "mcp-gateway-runtime",
        "mcp-gateway-guard",
        "mcp-governance-gateway",
        "mcp-gatewayd",
        "mcpgateway",
        "mcp-policy-gateway",
        "mcp-audit-gateway",
    ]
    rows = [occupant] + [pypi_lookup(name) for name in candidates]
    payload = {
        "checked_at": RECORDED_AT,
        "query": "https://pypi.org/pypi/<name>/json",
        "occupant": occupant,
        "candidates": rows[1:],
        "available_candidates": [row["name"] for row in rows[1:] if row.get("available") is True],
        "chosen_provisional_distribution_name": PACKAGE_NAME,
        "entry_command": "mcp-gateway",
    }
    save_json("pypi-name-check.json", payload)
    check("pypi_mcp_gateway_occupied", occupant.get("status") == 200 and occupant.get("available") is False,
          f"v{occupant.get('version')} summary={occupant.get('summary')!r}")
    chosen = next(row for row in rows[1:] if row["name"] == PACKAGE_NAME)
    check("pypi_provisional_name_available", chosen.get("available") is True,
          f"{PACKAGE_NAME} status={chosen.get('status')}")
    say("candidates available: " + ", ".join(payload["available_candidates"]))
    return payload


# ---------------------------------------------------------------------------
# 2. Build wheel + sdist
# ---------------------------------------------------------------------------


def step_build(uv: Path) -> Dict[str, Any]:
    say("\n== 2. build wheel + sdist ==")
    if DIST.exists():
        shutil.rmtree(DIST)
    proc = run_cmd([str(uv), "build", "--out-dir", str(DIST)], cwd=ROOT, timeout=300)
    save_text("build.log", f"$ uv build --out-dir dist\nrc={proc.returncode}\n--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}\n")
    check("uv_build_rc0", proc.returncode == 0, f"rc={proc.returncode}")
    artifacts = []
    for path in sorted(DIST.iterdir()):
        if path.is_file():
            artifacts.append({"file": path.name, "bytes": path.stat().st_size, "sha256": sha_file(path)})
    wheel = next((p for p in DIST.glob("*.whl")), None)
    sdist = next((p for p in DIST.glob("*.tar.gz")), None)
    check("wheel_built", bool(wheel), wheel.name if wheel else None)
    check("sdist_built", bool(sdist), sdist.name if sdist else None)
    wheel_files: List[str] = []
    entry_points = ""
    metadata_ok = False
    if wheel:
        import zipfile

        with zipfile.ZipFile(wheel) as archive:
            wheel_files = archive.namelist()
            ep_name = next((n for n in wheel_files if n.endswith("entry_points.txt")), None)
            if ep_name:
                entry_points = archive.read(ep_name).decode("utf-8", errors="replace")
            meta_name = next((n for n in wheel_files if n.endswith("METADATA")), None)
            if meta_name:
                metadata = archive.read(meta_name).decode("utf-8", errors="replace")
                metadata_ok = f"Name: {PACKAGE_NAME}" in metadata and f"Version: {VERSION}" in metadata
    sdist_files: List[str] = []
    if sdist:
        import tarfile

        with tarfile.open(sdist) as archive:
            sdist_files = archive.getnames()
    required_wheel = [
        "gateway/ctl.py",
        "gateway/clients.py",
        "gateway/proxy_server.py",
        "gateway/selfcheck.py",
        "gateway/home.py",
        "gateway/console_ui.html",
        "gateway/_data/r5-write-classification.json",
        "gateway/_data/gateway-d1-proxy.example.json",
    ]
    missing_wheel = [name for name in required_wheel if name not in wheel_files]
    check("wheel_has_runtime_modules_and_data", not missing_wheel, f"missing={missing_wheel}")
    check("wheel_entry_points_mcp_gateway", "mcp-gateway = gateway.ctl:main" in entry_points, entry_points.replace("\n", " | "))
    check("wheel_metadata_name_version", metadata_ok, f"{PACKAGE_NAME} {VERSION}")
    check("sdist_has_pyproject_and_config", any(n.endswith("pyproject.toml") for n in sdist_files) and any(n.endswith("r5-write-classification.json") for n in sdist_files), f"files={len(sdist_files)}")
    payload = {
        "artifacts": artifacts,
        "wheel_required_files": required_wheel,
        "wheel_missing": missing_wheel,
        "entry_points": entry_points,
        "sdist_file_count": len(sdist_files),
    }
    save_json("build.json", payload)
    SUMMARY["build"] = payload
    return payload


# ---------------------------------------------------------------------------
# 3. Clean-room fixture
# ---------------------------------------------------------------------------


class CleanRoom:
    def __init__(self) -> None:
        self.base = WORK
        self.home = self.base / "home"
        self.project = self.base / "project"
        self.data = self.base / "data"
        self.original: Dict[str, str] = {}
        self.token = ""

    def env(self) -> Dict[str, str]:
        env = dict(os.environ)
        env.pop("MCP_GATEWAY_TOKEN", None)
        env.pop("MCP_GATEWAY_HOME", None)
        env.update(
            {
                "USERPROFILE": str(self.home),
                "HOME": str(self.home),
                "APPDATA": str(self.home / "AppData" / "Roaming"),
                "LOCALAPPDATA": str(self.home / "AppData" / "Local"),
                "MCP_GATEWAY_HOME": str(self.data),
                "PYTHONIOENCODING": "utf-8",
            }
        )
        return env

    def build_fixture(self) -> None:
        if self.base.exists():
            shutil.rmtree(self.base)
        for directory in [
            self.home / ".codex",
            self.home / ".cursor",
            self.home / ".claude",
            self.home / "AppData" / "Roaming" / "Cursor",
            self.home / "AppData" / "Roaming" / "Doubao",
            self.home / "AppData" / "Local" / "Doubao",
            self.project,
        ]:
            directory.mkdir(parents=True, exist_ok=True)
        (self.project / "hello.txt").write_text("hello from the d7 clean room\n", encoding="utf-8")
        (self.project / "notes.md").write_text("# clean room\n\n- one\n- two\n", encoding="utf-8")
        codex = (
            '# pre-existing user setting (must survive setup)\n'
            'model = "user-model"\n\n'
            '[mcp_servers.other]\n'
            'command = "echo"\n'
            'args = ["keep-me"]\n'
        )
        cursor = {
            "mcpServers": {
                "existing-cursor-server": {"url": "http://127.0.0.1:9/mcp"},
            },
            "someCursorSetting": True,
        }
        claude = {
            "numStartups": 7,
            "mcpServers": {"pencil": {"type": "stdio", "command": "pencil"}},
            "projects": {"E:/clean-room/project": {"allowedTools": []}},
        }
        (self.home / ".codex" / "config.toml").write_text(codex, encoding="utf-8", newline="\n")
        (self.home / ".cursor" / "mcp.json").write_text(json.dumps(cursor, indent=2) + "\n", encoding="utf-8", newline="\n")
        (self.home / ".claude.json").write_text(json.dumps(claude, indent=2) + "\n", encoding="utf-8", newline="\n")
        for relative in (".codex/config.toml", ".cursor/mcp.json", ".claude.json"):
            self.original[relative] = sha_file(self.home / relative) or ""
        (self.data).mkdir(parents=True, exist_ok=True)
        self.write_manifest()

    def write_manifest(self) -> None:
        manifest = {
            "base": str(self.base),
            "home": str(self.home),
            "project": str(self.project),
            "data_home": str(self.data),
            "proxy_port": PROXY_PORT,
            "console_port": CONSOLE_PORT,
            "original_sha256": self.original,
            "project_files": sorted(p.name for p in self.project.iterdir() if p.is_file()),
        }
        save_json("cleanroom-manifest.json", manifest)


# ---------------------------------------------------------------------------
# 4. CLI invocation through uvx
# ---------------------------------------------------------------------------


class UvxCli:
    def __init__(self, uvx: Path, wheel: Path, room: CleanRoom) -> None:
        self.uvx = uvx
        self.wheel = wheel
        self.room = room
        self.base = [str(uvx), "--from", str(wheel), "mcp-gateway", "--port", str(PROXY_PORT)]
        self.history: List[Dict[str, Any]] = []

    def run(self, args: List[str], *, log_name: str, timeout: float = 300.0, extra_env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess:
        env = self.room.env()
        if extra_env:
            env.update(extra_env)
        cmd = self.base + list(args)
        started = time.time()
        proc = run_cmd(cmd, cwd=self.room.project, env=env, timeout=timeout)
        elapsed = round(time.time() - started, 2)
        display = subprocess.list2cmdline(cmd)
        self.history.append({"args": args, "log": log_name, "rc": proc.returncode, "elapsed_s": elapsed})
        save_text(
            log_name,
            f"$ {display}\n# cwd={self.room.project}\n# env overrides: USERPROFILE/HOME/APPDATA/LOCALAPPDATA=<clean room home>, "
            f"MCP_GATEWAY_HOME=<clean room data>\n# elapsed={elapsed}s rc={proc.returncode}\n"
            f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}\n",
        )
        return proc


def client_files(room: CleanRoom) -> Dict[str, Path]:
    return {
        "config": room.data / "config" / "local.d1-proxy.json",
        "codex": room.home / ".codex" / "config.toml",
        "cursor": room.home / ".cursor" / "mcp.json",
        "claude": room.home / ".claude.json",
    }


def snapshot_files(room: CleanRoom) -> Dict[str, Dict[str, Any]]:
    files = client_files(room)
    snap: Dict[str, Dict[str, Any]] = {}
    for key, path in files.items():
        snap[key] = {"path": str(path), "exists": path.exists(), "sha256": sha_file(path)}
    for key, directory in {
        "codex": room.home / ".codex",
        "cursor": room.home / ".cursor",
        "claude": room.home,
    }.items():
        backups = sorted(directory.glob(f"*{BACKUP_TAG}*"))
        snap[key + "_backups"] = {"count": len(backups), "names": [p.name for p in backups]}
    return snap


# ---------------------------------------------------------------------------
# 5. setup run 1 + 2
# ---------------------------------------------------------------------------


def step_setup_first(cli: UvxCli, room: CleanRoom) -> Dict[str, Any]:
    say("\n== 4. clean-room setup (first run, via uvx wheel) ==")
    proc = cli.run(
        ["setup", "--yes", "--no-env-write", "--no-open", "--console-port", str(CONSOLE_PORT)],
        log_name="01-setup-first.log",
        timeout=360.0,
    )
    check("setup_first_rc0", proc.returncode == 0, f"rc={proc.returncode}")
    check("setup_selfcheck_all_pass", "自检结果: 全部通过" in proc.stdout, "自检结果: 全部通过")
    check("setup_detected_four_clients", all(label in proc.stdout for label in ("豆包", "Codex", "Cursor", "Claude Code")), "豆包/Codex/Cursor/Claude Code")
    check("setup_config_written", client_files(room)["config"].is_file(), str(client_files(room)["config"]))

    config = json.loads(client_files(room)["config"].read_text(encoding="utf-8"))
    upstream = config["upstreams"][0]
    check("config_allowed_dir_is_current_project", upstream["allowed_dirs"] == [str(room.project.resolve())], upstream["allowed_dirs"])
    check("config_upstream_is_npx_pinned", upstream["command"] == "npx" and upstream["args"] == ["-y", "@modelcontextprotocol/server-filesystem@2.6.0"], f"{upstream['command']} {upstream['args']}")
    check("config_governance_mode_enforce", config["governance"]["mode"] == "enforce", config["governance"]["mode"])

    token_file = room.data / ".d1-probe-token"
    room.token = token_file.read_text(encoding="utf-8").strip() if token_file.exists() else ""
    check("token_file_created", len(room.token) >= 32, f"len={len(room.token)} value=hidden")
    check("token_value_not_in_setup_stdout", bool(room.token) and room.token not in proc.stdout and room.token not in proc.stderr, "hidden")

    # codex toml
    codex_text = client_files(room)["codex"].read_text(encoding="utf-8")
    check("codex_block_written", "[mcp_servers.mcp_gateway]" in codex_text and "bearer_token_env_var = \"MCP_GATEWAY_TOKEN\"" in codex_text, "mcp_servers.mcp_gateway")
    check("codex_existing_entry_kept", '[mcp_servers.other]' in codex_text and 'args = ["keep-me"]' in codex_text, "mcp_servers.other kept")
    check("codex_no_token_in_toml", bool(room.token) and room.token not in codex_text and "Authorization" not in codex_text, "token only via env var")
    codex_backups = sorted((room.home / ".codex").glob(f"config.toml{BACKUP_TAG}*"))
    check("codex_backup_equals_original", bool(codex_backups) and sha_file(codex_backups[0]) == room.original[".codex/config.toml"], codex_backups[0].name if codex_backups else "no backup")

    # cursor json
    cursor = json.loads(client_files(room)["cursor"].read_text(encoding="utf-8"))
    cursor_entry = cursor.get("mcpServers", {}).get("mcp-gateway", {})
    check("cursor_entry_written", cursor_entry.get("url") == f"http://127.0.0.1:{PROXY_PORT}/mcp" and cursor_entry.get("headers", {}).get("X-MCP-Client") == "cursor", "mcpServers.mcp-gateway")
    check("cursor_existing_kept", "existing-cursor-server" in cursor.get("mcpServers", {}) and cursor.get("someCursorSetting") is True, "existing server + setting kept")
    check("cursor_auth_header_matches_file_token", bool(room.token) and cursor_entry.get("headers", {}).get("Authorization") == f"Bearer {room.token}", "bearer header = token file (value hidden)")
    cursor_backups = sorted((room.home / ".cursor").glob(f"mcp.json{BACKUP_TAG}*"))
    check("cursor_backup_equals_original", bool(cursor_backups) and sha_file(cursor_backups[0]) == room.original[".cursor/mcp.json"], cursor_backups[0].name if cursor_backups else "no backup")

    # claude json
    claude = json.loads(client_files(room)["claude"].read_text(encoding="utf-8"))
    claude_entry = claude.get("mcpServers", {}).get("mcp-gateway", {})
    check("claude_entry_written", claude_entry.get("type") == "http" and claude_entry.get("url") == f"http://127.0.0.1:{PROXY_PORT}/mcp" and claude_entry.get("headers", {}).get("X-MCP-Client") == "claude-code", "mcpServers.mcp-gateway type=http")
    check("claude_existing_kept", claude.get("numStartups") == 7 and "pencil" in claude.get("mcpServers", {}) and "E:/clean-room/project" in claude.get("projects", {}), "numStartups/pencil/projects kept")
    claude_backups = sorted(room.home.glob(f".claude.json{BACKUP_TAG}*"))
    check("claude_backup_equals_original", bool(claude_backups) and sha_file(claude_backups[0]) == room.original[".claude.json"], claude_backups[0].name if claude_backups else "no backup")

    # doubao: manual instructions, no token printed
    check("doubao_manual_instructions_printed", "需在豆包界面新建连接器" in proc.stdout and "Set-Clipboard" in proc.stdout, "connector params + clipboard command")
    check("doubao_no_token_printed", bool(room.token) and room.token not in proc.stdout, "hidden")

    check("proxy_port_open", port_open(PROXY_PORT), f"127.0.0.1:{PROXY_PORT}")
    check("console_port_open", port_open(CONSOLE_PORT), f"127.0.0.1:{CONSOLE_PORT}")
    console_state_file = room.data / "var" / "mcpctl" / "console.json"
    console_state = json.loads(console_state_file.read_text(encoding="utf-8")) if console_state_file.is_file() else {}
    check("console_background_state_recorded", console_state.get("port") == CONSOLE_PORT and isinstance(console_state.get("pid"), int), f"pid={console_state.get('pid')} port={console_state.get('port')}")
    check("output_isolation_single_launcher", "控制台: http://127.0.0.1:" + str(CONSOLE_PORT) + "/" in proc.stdout, "console url printed")

    payload = {
        "command": "uvx --from <wheel> mcp-gateway --port 18765 setup --yes --no-env-write --no-open --console-port 18766",
        "rc": proc.returncode,
        "elapsed_s": cli.history[-1]["elapsed_s"],
        "selfcheck_pass": "自检结果: 全部通过" in proc.stdout,
        "upstream": {"command": upstream["command"], "args": upstream["args"], "allowed_dirs": upstream["allowed_dirs"]},
        "token_length": len(room.token),
        "console": {"port": console_state.get("port"), "pid": console_state.get("pid")},
        "backups": {
            "codex": [p.name for p in codex_backups],
            "cursor": [p.name for p in cursor_backups],
            "claude": [p.name for p in claude_backups],
        },
    }
    save_json("first-setup.json", payload)
    SUMMARY["first_setup"] = payload
    return payload


def step_setup_idempotent(cli: UvxCli, room: CleanRoom) -> Dict[str, Any]:
    say("\n== 5. setup second run (idempotency) ==")
    before = snapshot_files(room)
    proc = cli.run(
        ["setup", "--yes", "--no-env-write", "--no-open", "--console-port", str(CONSOLE_PORT)],
        log_name="02-setup-second.log",
        timeout=240.0,
    )
    after = snapshot_files(room)
    check("setup_second_rc0", proc.returncode == 0, f"rc={proc.returncode}")
    check("second_run_config_unchanged", before["config"]["sha256"] == after["config"]["sha256"], "byte-identical config")
    files_same = all(before[k]["sha256"] == after[k]["sha256"] for k in ("codex", "cursor", "claude"))
    check("second_run_client_files_byte_identical", files_same, "codex/cursor/claude sha256 unchanged")
    backups_same = all(before[k + "_backups"]["count"] == after[k + "_backups"]["count"] for k in ("codex", "cursor", "claude"))
    check("second_run_no_new_backups", backups_same, {k: after[k + "_backups"]["count"] for k in ("codex", "cursor", "claude")})
    check("second_run_does_not_overwrite_config", "本地配置已存在，不覆盖" in proc.stdout, "config kept")
    unchanged_lines = proc.stdout.count("已是最新（未改动，未新增备份）")
    check("second_run_three_clients_unchanged", unchanged_lines == 3, f"unchanged_lines={unchanged_lines}")
    check("second_run_reuses_service_and_console", "已在运行" in proc.stdout and "控制台已在运行" in proc.stdout, "start + console idempotent")
    codex_text = client_files(room)["codex"].read_text(encoding="utf-8")
    check("second_run_single_gateway_block", codex_text.count("[mcp_servers.mcp_gateway]") == 1, f"count={codex_text.count('[mcp_servers.mcp_gateway]')}")
    check("second_run_selfcheck_pass", "自检结果: 全部通过" in proc.stdout, "全部通过")
    payload = {
        "before": before,
        "after": after,
        "assertions": {
            "config_sha_same": before["config"]["sha256"] == after["config"]["sha256"],
            "client_files_sha_same": files_same,
            "backup_counts_same": backups_same,
            "unchanged_client_lines": unchanged_lines,
            "single_gateway_block": codex_text.count("[mcp_servers.mcp_gateway]") == 1,
        },
    }
    save_json("idempotency.json", payload)
    SUMMARY["idempotency"] = payload["assertions"]
    return payload


# ---------------------------------------------------------------------------
# 6. Client flows using the written config files
# ---------------------------------------------------------------------------


def mcp_text(result: Any) -> str:
    parts: List[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(str(text))
    return "\n".join(parts)


async def _client_flow(
    label: str,
    url: str,
    headers: Dict[str, str],
    *,
    hello_text: str,
    write_path: Path,
    marker: str,
    approve_callable: Any,
) -> Dict[str, Any]:
    from mcp import ClientSession
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

    evidence: Dict[str, Any] = {"client": label, "url": url, "steps": {}}
    http_client = create_mcp_http_client(headers=headers)
    async with http_client:
        async with streamable_http_client(url, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                names = sorted(tool.name for tool in listed.tools)
                evidence["steps"]["tools_list"] = {"ok": "fs.read_text_file" in names and "fs.write_file" in names, "count": len(names)}
                hello = write_path.parent / "hello.txt"
                read_result = await session.call_tool("fs.read_text_file", {"path": str(hello)})
                read_text = mcp_text(read_result)
                evidence["steps"]["read_hello"] = {
                    "ok": (not bool(getattr(read_result, "is_error", False))) and "hello from the d7 clean room" in read_text,
                    "is_error": bool(getattr(read_result, "is_error", False)),
                    "text_preview": read_text[:120],
                }
                pending = await session.call_tool("fs.write_file", {"path": str(write_path), "content": marker})
                pending_text = mcp_text(pending)
                match = APPROVAL_RE.search(pending_text)
                approval_id = match.group(0) if match else ""
                evidence["steps"]["write_pending"] = {
                    "ok": bool(getattr(pending, "is_error", False)) and "pending_approval" in pending_text and bool(approval_id),
                    "is_error": bool(getattr(pending, "is_error", False)),
                    "approval_id": approval_id,
                    "text_preview": pending_text[:200],
                    "file_absent_before_approval": not write_path.exists(),
                }
                approve_result = await asyncio.to_thread(approve_callable, approval_id)
                evidence["steps"]["approve_cli"] = approve_result
                resend = await session.call_tool("fs.write_file", {"path": str(write_path), "content": marker})
                resend_text = mcp_text(resend)
                landed = write_path.exists() and write_path.read_text(encoding="utf-8") == marker
                evidence["steps"]["approved_resend"] = {
                    "ok": (not bool(getattr(resend, "is_error", False))) and landed,
                    "is_error": bool(getattr(resend, "is_error", False)),
                    "file_landed": landed,
                    "text_preview": resend_text[:120],
                }
                delete_result = await session.call_tool("fs.delete_file", {"path": str(write_path)})
                delete_text = mcp_text(delete_result)
                intact = write_path.exists() and write_path.read_text(encoding="utf-8") == marker
                evidence["steps"]["delete_denied"] = {
                    "ok": bool(getattr(delete_result, "is_error", False)) and intact,
                    "is_error": bool(getattr(delete_result, "is_error", False)),
                    "file_intact": intact,
                    "text_preview": delete_text[:200],
                }
    evidence["ok"] = all(step.get("ok") for step in evidence["steps"].values())
    evidence["status"] = "ok" if evidence["ok"] else "failed"
    evidence["note"] = "client config in clean room was used as written by setup" if label != "codex" else "url/http_headers parsed from written config.toml; bearer token supplied via MCP_GATEWAY_TOKEN (env var named by bearer_token_env_var)"
    return evidence


def step_client_flows(cli: UvxCli, room: CleanRoom) -> Dict[str, Any]:
    say("\n== 6. client flows parsed from the written configs ==")
    results: Dict[str, Any] = {}
    hello_text = (room.project / "hello.txt").read_text(encoding="utf-8")

    def approve_callable(approval_id: str) -> Dict[str, Any]:
        proc = cli.run(["approve", approval_id, "--note", "d7 clean-room"], log_name=f"approve-{approval_id}.log", timeout=120.0)
        return {
            "rc": proc.returncode,
            "ok": proc.returncode == 0 and ("已批准" in proc.stdout or "approved" in proc.stdout.lower()),
            "stdout_preview": proc.stdout[:240],
            "stderr_preview": proc.stderr[:160],
            "approval_id": approval_id,
            "token_leaked": bool(room.token) and room.token in proc.stdout + proc.stderr,
        }

    # --- Codex: read URL + http_headers from the TOML written by setup ---
    import tomllib

    codex_doc = tomllib.loads(client_files(room)["codex"].read_text(encoding="utf-8"))
    codex_entry = codex_doc["mcp_servers"]["mcp_gateway"]
    token_env_name = codex_entry.get("bearer_token_env_var", "MCP_GATEWAY_TOKEN")
    codex_token = room.token if token_env_name == "MCP_GATEWAY_TOKEN" else ""
    codex_headers = dict(codex_entry.get("http_headers") or {})
    codex_headers["Authorization"] = f"Bearer {codex_token}"
    marker = f"D7 clean-room write via codex — approved then resent\n"
    codex_write = room.project / "write-codex.txt"
    results["codex"] = asyncio.run(
        _client_flow("codex", codex_entry["url"], codex_headers, hello_text=hello_text, write_path=codex_write, marker=marker, approve_callable=approve_callable)
    )

    # --- Cursor: url + headers straight from ~/.cursor/mcp.json ---
    cursor_entry = json.loads(client_files(room)["cursor"].read_text(encoding="utf-8"))["mcpServers"]["mcp-gateway"]
    results["cursor"] = asyncio.run(
        _client_flow(
            "cursor",
            cursor_entry["url"],
            dict(cursor_entry["headers"]),
            hello_text=hello_text,
            write_path=room.project / "write-cursor.txt",
            marker="D7 clean-room write via cursor — approved then resent\n",
            approve_callable=approve_callable,
        )
    )

    # --- Claude Code: url + headers straight from ~/.claude.json ---
    claude_entry = json.loads(client_files(room)["claude"].read_text(encoding="utf-8"))["mcpServers"]["mcp-gateway"]
    results["claude-code"] = asyncio.run(
        _client_flow(
            "claude-code",
            claude_entry["url"],
            dict(claude_entry["headers"]),
            hello_text=hello_text,
            write_path=room.project / "write-claude-code.txt",
            marker="D7 clean-room write via claude-code — approved then resent\n",
            approve_callable=approve_callable,
        )
    )
    for key, item in results.items():
        check(f"client_flow_{key}_all_ok", item["ok"], {s: v.get("ok") for s, v in item["steps"].items()})
        token_leaked = any(room.token and room.token in json.dumps(item, ensure_ascii=False) for _ in [0])
        check(f"client_flow_{key}_no_token", not token_leaked, "token hidden")
    # Console reflects the activity
    console_html = urllib.request.urlopen(f"http://127.0.0.1:{CONSOLE_PORT}/", timeout=5).read().decode("utf-8", errors="replace")
    check("console_page_live", "MCP Gateway" in console_html, "GET / ok")
    save_json("client-flows.json", results)
    SUMMARY["client_flows"] = {k: {kk: vv for kk, vv in v.items() if kk != "steps"} | {"steps_ok": {s: d.get("ok") for s, d in v["steps"].items()}} for k, v in results.items()}
    return results


# ---------------------------------------------------------------------------
# 7. Real Codex CLI app-server against the wizard-written config
# ---------------------------------------------------------------------------


def find_codex_exe() -> Optional[Path]:
    appdata = Path(os.environ.get("APPDATA", ""))
    patterns = [
        "npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor/*/bin/codex.exe",
        "npm/node_modules/@openai/codex-win32-x64/vendor/*/bin/codex.exe",
    ]
    for pattern in patterns:
        for candidate in appdata.glob(pattern):
            if candidate.is_file():
                return candidate
    which = shutil.which("codex")
    if which:
        p = Path(which)
        if p.suffix.lower() == ".exe":
            return p
    return None


class CodexAppServer:
    def __init__(self, exe: Path, cwd: Path, env: Dict[str, str]) -> None:
        import queue
        import threading

        self.proc = subprocess.Popen(
            [str(exe), "app-server", "--listen", "stdio://"],
            cwd=str(cwd),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self.out_q: "queue.Queue[Optional[str]]" = queue.Queue()
        self.stderr_lines: List[str] = []
        self._next_id = 0
        self.transcript: List[Dict[str, Any]] = []
        threading.Thread(target=self._reader, daemon=True).start()
        threading.Thread(target=self._err_reader, daemon=True).start()

    def _reader(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.out_q.put(line)
        self.out_q.put(None)

    def _err_reader(self) -> None:
        assert self.proc.stderr is not None
        for line in self.proc.stderr:
            self.stderr_lines.append(line.rstrip("\n"))

    def send(self, obj: Dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def notify(self, method: str, params: Optional[Dict[str, Any]] = None) -> None:
        payload: Dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self.send(payload)

    def request(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = 120.0) -> Dict[str, Any]:
        self._next_id += 1
        rid = self._next_id
        self.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        deadline = time.time() + timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise TimeoutError(f"timeout waiting for {method}")
            try:
                line = self.out_q.get(timeout=remaining)
            except Exception:  # queue.Empty
                raise TimeoutError(f"timeout waiting for {method}")
            if line is None:
                raise RuntimeError("app-server stdout closed; stderr tail: " + " | ".join(self.stderr_lines[-3:]))
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("id") == rid and ("result" in msg or "error" in msg):
                if "error" in msg:
                    raise RuntimeError(f"{method} error: {msg['error']}")
                self.transcript.append({"method": method, "result_keys": sorted(msg["result"].keys()) if isinstance(msg["result"], dict) else "list"})
                return msg["result"]
            if "id" in msg and "method" in msg:
                self.send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "not supported by d7 probe"}})

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.proc.wait(timeout=8)
        except Exception:  # noqa: BLE001
            self.proc.kill()


def step_real_codex(cli: UvxCli, room: CleanRoom) -> Dict[str, Any]:
    say("\n== 7. real Codex CLI app-server with the wizard-written config ==")
    exe = find_codex_exe()
    payload: Dict[str, Any] = {"attempted": bool(exe), "exe": str(exe) if exe else None, "ok": False, "steps": {}}
    if not exe:
        payload["error"] = "codex.exe not found"
        check("real_codex_available", False, payload["error"])
        save_json("real-codex.json", payload)
        return payload
    env = room.env()
    env["MCP_GATEWAY_TOKEN"] = room.token
    # Codex resolves its home via the OS user profile API on Windows, ignoring
    # USERPROFILE; CODEX_HOME is the documented override so the probe reads the
    # wizard-written clean-room config and never the developer's real config.
    env["CODEX_HOME"] = str(room.home / ".codex")
    server = CodexAppServer(exe, room.project, env)
    try:
        init = server.request("initialize", {"clientInfo": {"name": "d7-cleanroom", "version": "0.1"}, "capabilities": {"experimentalApi": True}})
        codex_home = str(init.get("codexHome", ""))
        payload["codex_home"] = codex_home
        payload["uses_cleanroom_config"] = Path(codex_home).resolve() == (room.home / ".codex").resolve() if codex_home else False
        check("real_codex_uses_cleanroom_codex_home", payload["uses_cleanroom_config"], codex_home)
        server.notify("initialized")
        started = server.request("thread/start", {"cwd": str(room.project), "ephemeral": True, "approvalPolicy": "never", "sandbox": "read-only"})
        thread_id = started["thread"]["id"]
        status = server.request("mcpServerStatus/list", {"threadId": thread_id}, timeout=180.0)
        gw = next((s for s in status.get("data", []) if s.get("name") == "mcp_gateway"), None)
        gw_tools = sorted((gw or {}).get("tools", {}).keys())
        payload["steps"]["status"] = {
            "ok": bool(gw) and gw.get("runtimeStatus") == "connected" and gw.get("authStatus") == "bearerToken" and len(gw_tools) == 18,
            "runtimeStatus": (gw or {}).get("runtimeStatus"),
            "authStatus": (gw or {}).get("authStatus"),
            "toolCount": len(gw_tools),
            "other_servers": [s.get("name") for s in status.get("data", []) if s.get("name") != "mcp_gateway"],
        }
        read = server.request(
            "mcpServer/tool/call",
            {"threadId": thread_id, "server": "mcp_gateway", "tool": "fs.read_text_file", "arguments": {"path": str(room.project / "hello.txt")}},
            timeout=120.0,
        )
        read_texts = "\n".join(str(i.get("text", "")) for i in read.get("content", []) if isinstance(i, dict))
        payload["steps"]["read"] = {
            "ok": (not read.get("isError")) and "hello from the d7 clean room" in read_texts,
            "isError": bool(read.get("isError")),
            "returned_chars": len(read_texts),
        }
        write_path = room.project / "write-real-codex.txt"
        marker = "D7 clean-room real Codex app-server write\n"
        write_args = {"path": str(write_path), "content": marker}
        pending = server.request(
            "mcpServer/tool/call",
            {"threadId": thread_id, "server": "mcp_gateway", "tool": "fs.write_file", "arguments": write_args},
            timeout=120.0,
        )
        pending_text = "\n".join(str(i.get("text", "")) for i in pending.get("content", []) if isinstance(i, dict))
        match = APPROVAL_RE.search(pending_text)
        approval_id = match.group(0) if match else ""
        payload["steps"]["write_pending"] = {
            "ok": bool(pending.get("isError")) and "pending_approval" in pending_text and bool(approval_id) and not write_path.exists(),
            "isError": bool(pending.get("isError")),
            "approval_id": approval_id,
            "file_absent": not write_path.exists(),
        }
        approve_proc = cli.run(["approve", approval_id, "--note", "d7 clean-room codex"], log_name="approve-real-codex.log", timeout=120.0)
        payload["steps"]["approve"] = {"ok": approve_proc.returncode == 0, "rc": approve_proc.returncode}
        resend = server.request(
            "mcpServer/tool/call",
            {"threadId": thread_id, "server": "mcp_gateway", "tool": "fs.write_file", "arguments": write_args},
            timeout=120.0,
        )
        landed = write_path.exists() and write_path.read_text(encoding="utf-8") == marker
        payload["steps"]["resend"] = {"ok": (not resend.get("isError")) and landed, "isError": bool(resend.get("isError")), "file_landed": landed}
        delete = server.request(
            "mcpServer/tool/call",
            {"threadId": thread_id, "server": "mcp_gateway", "tool": "fs.delete_file", "arguments": {"path": str(write_path)}},
            timeout=120.0,
        )
        intact = write_path.exists() and write_path.read_text(encoding="utf-8") == marker
        payload["steps"]["delete_denied"] = {"ok": bool(delete.get("isError")) and intact, "isError": bool(delete.get("isError")), "file_intact": intact}
    except Exception as exc:  # noqa: BLE001
        payload["error"] = f"{type(exc).__name__}: {exc}"
        payload["stderr_tail"] = server.stderr_lines[-5:]
        check("real_codex_appserver_error", False, payload["error"])
    finally:
        server.close()
    payload["ok"] = bool(payload["steps"]) and all(step.get("ok") for step in payload["steps"].values())
    payload["transcript"] = server.transcript
    check("real_codex_config_write_flow_all_ok", payload["ok"], {k: v.get("ok") for k, v in payload["steps"].items()})
    save_json("real-codex.json", payload)
    SUMMARY["real_codex"] = {"attempted": True, "ok": payload["ok"], "steps_ok": {k: v.get("ok") for k, v in payload["steps"].items()}, "error": payload.get("error")}
    return payload


# ---------------------------------------------------------------------------
# 8. Console screenshot (README)
# ---------------------------------------------------------------------------


def step_screenshot() -> Optional[Dict[str, Any]]:
    say("\n== 8. console screenshot ==")
    node = shutil.which("node")
    chrome = Path(os.environ.get("D5_CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    payload: Dict[str, Any] = {"node": node, "chrome": str(chrome), "ok": False}
    if not node or not chrome.is_file():
        payload["error"] = "node or chrome missing"
        check("console_screenshot_captured", False, payload["error"])
        save_json("README-screenshot.json", payload)
        return payload
    cdp_script = ROOT / "scripts" / "d5_cdp.mjs"
    out_dir = RESULTS / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    viewport_path = out_dir / "console-quickstart.png"
    full_path = out_dir / "console-cleanroom-full.png"
    proc = subprocess.Popen(
        [node, str(cdp_script)],
        cwd=str(ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        assert proc.stdin and proc.stdout
        ready_line = proc.stdout.readline()
        ready = json.loads(ready_line)
        if not ready.get("ready"):
            raise RuntimeError(f"cdp not ready: {ready}")

        def rpc(**msg: Any) -> Dict[str, Any]:
            msg.setdefault("id", rpc.counter)
            rpc.counter += 1  # type: ignore[attr-defined]
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
            while True:
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError("cdp closed")
                resp = json.loads(line)
                if resp.get("id") == msg["id"]:
                    return resp

        rpc.counter = 1  # type: ignore[attr-defined]
        url = f"http://127.0.0.1:{CONSOLE_PORT}/"
        nav = rpc(cmd="navigate", url=url, waitMs=2200)
        title = (nav.get("result") or {}).get("title") or nav.get("title")
        shot1 = rpc(cmd="shot", path=str(viewport_path), full=False)
        shot2 = rpc(cmd="shot", path=str(full_path), full=True)
        payload.update(
            {
                "url": url,
                "title": title,
                "viewport": {"path": str(viewport_path.relative_to(ROOT)), "bytes": viewport_path.stat().st_size if viewport_path.exists() else 0},
                "full": {"path": str(full_path.relative_to(ROOT)), "bytes": full_path.stat().st_size if full_path.exists() else 0},
                "ok": viewport_path.exists() and viewport_path.stat().st_size > 10_000,
                "cdp_responses": {"navigate_title": title, "viewport_keys": sorted((shot1.get("result") or {}).keys()), "full_keys": sorted((shot2.get("result") or {}).keys())},
            }
        )
        rpc(cmd="close")
    except Exception as exc:  # noqa: BLE001
        payload["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            proc.stdin and proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            proc.kill()
    check("console_screenshot_captured", payload.get("ok") is True, payload.get("viewport", {}).get("bytes"))
    if payload.get("ok"):
        docs_images = ROOT / "docs" / "images"
        docs_images.mkdir(parents=True, exist_ok=True)
        readme_png = docs_images / "console-quickstart.png"
        shutil.copy2(viewport_path, readme_png)
        payload["readme_copy"] = str(readme_png.relative_to(ROOT))
        payload["readme_copy_sha256"] = sha_file(readme_png)
        payload["readme_copy_bytes"] = readme_png.stat().st_size
    save_json("README-screenshot.json", payload)
    SUMMARY["screenshot"] = payload
    return payload


# ---------------------------------------------------------------------------
# 9. Uninstall
# ---------------------------------------------------------------------------


def step_uninstall(cli: UvxCli, room: CleanRoom) -> Dict[str, Any]:
    say("\n== 9. uninstall ==")
    proc = cli.run(["uninstall", "--yes"], log_name="03-uninstall.log", timeout=120.0)
    check("uninstall_rc0", proc.returncode == 0, f"rc={proc.returncode}")
    check("uninstall_console_stopped", "控制台已停止" in proc.stdout, "console stopped")
    check("uninstall_proxy_stopped", "已停止" in proc.stdout and not port_open(PROXY_PORT), f"port {PROXY_PORT} closed={not port_open(PROXY_PORT)}")
    check("uninstall_console_port_closed", not port_open(CONSOLE_PORT), f"port {CONSOLE_PORT} closed")
    codex_text = client_files(room)["codex"].read_text(encoding="utf-8")
    cursor_doc = json.loads(client_files(room)["cursor"].read_text(encoding="utf-8"))
    claude_doc = json.loads(client_files(room)["claude"].read_text(encoding="utf-8"))
    check("uninstall_codex_entry_removed_rest_kept", "mcp_gateway" not in codex_text and "[mcp_servers.other]" in codex_text and 'args = ["keep-me"]' in codex_text, "codex other server kept")
    check("uninstall_cursor_entry_removed_rest_kept", "mcp-gateway" not in cursor_doc.get("mcpServers", {}) and "existing-cursor-server" in cursor_doc.get("mcpServers", {}) and cursor_doc.get("someCursorSetting") is True, "cursor existing kept")
    check("uninstall_claude_entry_removed_rest_kept", "mcp-gateway" not in claude_doc.get("mcpServers", {}) and "pencil" in claude_doc.get("mcpServers", {}) and claude_doc.get("numStartups") == 7 and "E:/clean-room/project" in claude_doc.get("projects", {}), "claude existing kept")
    check("uninstall_keeps_local_data", (room.data / "config" / "local.d1-proxy.json").is_file() and (room.data / ".d1-probe-token").is_file(), "data dir retained")
    check("uninstall_console_state_cleared", not (room.data / "var" / "mcpctl" / "console.json").exists(), "console.json removed")
    check("uninstall_token_not_printed", bool(room.token) and room.token not in proc.stdout and room.token not in proc.stderr, "hidden")
    payload = {
        "rc": proc.returncode,
        "proxy_stopped": not port_open(PROXY_PORT),
        "console_stopped": not port_open(CONSOLE_PORT),
        "codex_kept_other": "[mcp_servers.other]" in codex_text,
        "cursor_kept_existing": "existing-cursor-server" in cursor_doc.get("mcpServers", {}),
        "claude_kept_existing": "pencil" in claude_doc.get("mcpServers", {}) and claude_doc.get("numStartups") == 7,
        "local_data_retained": (room.data / "config" / "local.d1-proxy.json").is_file(),
    }
    save_json("uninstall.json", payload)
    SUMMARY["uninstall"] = payload
    return payload


# ---------------------------------------------------------------------------
# 10. Secret scan + summary
# ---------------------------------------------------------------------------


def step_secret_scan(room: CleanRoom) -> Dict[str, Any]:
    say("\n== 10. token leak scan ==")
    token = room.token
    hits: List[str] = []
    scanned = 0
    for path in sorted(RESULTS.rglob("*")):
        if not path.is_file() or path.suffix.lower() in {".png", ".jpg", ".zip", ".gz", ".whl"}:
            continue
        if str(path.resolve()).startswith(str((RESULTS / "screenshots").resolve())):
            continue
        scanned += 1
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if token and token in text:
            hits.append(str(path.relative_to(ROOT)))
    payload = {"scanned_files": scanned, "token_length": len(token), "hits": hits, "clean": bool(token) and not hits}
    save_json("secret-scan.json", payload)
    check("token_not_in_evidence", payload["clean"], f"scanned={scanned} hits={hits}")
    SUMMARY["secret_scan"] = payload
    return payload


def cleanup_room_if_needed(cli: Optional[UvxCli], room: CleanRoom) -> None:
    """Best effort: never leave the clean-room proxy/console running after a failure."""
    if not port_open(PROXY_PORT) and not port_open(CONSOLE_PORT):
        return
    if cli is not None:
        try:
            cli.run(["uninstall", "--yes"], log_name="99-cleanup-uninstall.log", timeout=90.0)
        except Exception:  # noqa: BLE001
            pass


def write_summary() -> bool:
    passed = sum(1 for v in CHECKS.values() if v)
    failed = [k for k in CHECKS_ORDER if not CHECKS[k]]
    payload = {
        "step": "D7 open-source distribution",
        "recorded_at": RECORDED_AT,
        "version": VERSION,
        "distribution_name": PACKAGE_NAME,
        "entry_command": "mcp-gateway",
        "passed": passed,
        "failed": failed,
        "checks": {k: CHECKS[k] for k in CHECKS_ORDER},
        "summary": SUMMARY,
        "published": False,
        "note": "Nothing was published to PyPI or any registry; awaiting maintainer confirmation.",
    }
    save_json("summary.json", payload)
    save_json("raw/summary.json", payload)
    (RESULTS / "summary.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    lines = [
        "# D7 开源分发自测证据（摘要）",
        "",
        f"- 时间：{RECORDED_AT}",
        f"- 分发名（待确认）：`{PACKAGE_NAME}`；入口命令：`mcp-gateway`；版本：`{VERSION}`",
        f"- 结果：{passed} 项通过 / {len(failed)} 项失败" + (f"（失败：{', '.join(failed)}）" if failed else ""),
        "- 发布状态：**未发布**（PyPI / MCP 注册表 / 任何目录均未执行，等待确认）",
        "",
        "## 包名占用（PyPI）",
        "",
        "见 `raw/pypi-name-check.json`：`mcp-gateway` 已被占用；候选可用名见该文件。",
        "",
        "## 证据文件",
        "",
        "- `raw/pypi-name-check.json`：PyPI 包名查询原始结果",
        "- `raw/build.log`、`raw/build.json`：本地构建 wheel/sdist 与 wheel 内容校验",
        "- `raw/01-setup-first.log`、`raw/first-setup.json`：干净环境首次 setup（uvx wheel）",
        "- `raw/02-setup-second.log`、`raw/idempotency.json`：重复 setup 的幂等与备份证明",
        "- `raw/client-flows.json`、`raw/approve-*.log`：按写入配置连网关读文件、写审批、删除拒绝",
        "- `raw/real-codex.json`：真实 Codex CLI app-server 读取向导写入的 config.toml 完成同样流程",
        "- `raw/README-screenshot.json`、`screenshots/console-quickstart.png`：README 截图",
        "- `raw/03-uninstall.log`、`raw/uninstall.json`：卸载撤配置并停服务",
        "- `raw/secret-scan.json`：令牌未落盘扫描",
        "",
        "逐项 PASS/FAIL 与原始输出见 `raw/*.log` 与 `summary.json`。",
        "",
    ]
    save_text("summary.md", "\n".join(lines))
    save_text("raw/summary.md", "\n".join(lines))
    (RESULTS / "summary.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    say(f"\n=== D7 selftest: {passed} passed, {len(failed)} failed ===")
    if failed:
        say("FAILED: " + ", ".join(failed))
    return not failed


def main() -> int:
    if RESULTS.exists():
        shutil.rmtree(RESULTS)
    (RESULTS / "raw").mkdir(parents=True, exist_ok=True)
    say(f"recorded_at={RECORDED_AT}")
    uv = find_tool("uv", [Path.home() / ".local" / "bin" / "uv.exe"])
    uvx = find_tool("uvx", [Path.home() / ".local" / "bin" / "uvx.exe"])
    if not uv or not uvx:
        say("uv / uvx not found — cannot build or run the uvx clean-room check.")
        return 2
    if port_open(PROXY_PORT) or port_open(CONSOLE_PORT):
        say(f"ports {PROXY_PORT}/{CONSOLE_PORT} already in use; refusing to touch an unrelated process.")
        return 2
    room = CleanRoom()
    cli: Optional[UvxCli] = None
    try:
        step_name_check()
        build = step_build(uv)
        wheel = next((p for p in DIST.glob("*.whl")), None)
        if not wheel:
            raise RuntimeError("no wheel built")
        room.build_fixture()
        cli = UvxCli(uvx, wheel, room)
        step_setup_first(cli, room)
        step_setup_idempotent(cli, room)
        step_client_flows(cli, room)
        step_real_codex(cli, room)
        step_screenshot()
        step_uninstall(cli, room)
        step_secret_scan(room)
    except Exception as exc:  # noqa: BLE001
        import traceback

        tb = traceback.format_exc()
        save_text("error.log", tb)
        check("selftest_completed_without_exception", False, f"{type(exc).__name__}: {exc}")
        say(tb)
    finally:
        cleanup_room_if_needed(cli, room)
    ok = write_summary()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
