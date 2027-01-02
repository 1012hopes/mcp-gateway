"""D7 open-source distribution tests: packaging metadata, setup wizard client
config writers (backup + idempotency), uninstall revert, home resolution and
self-check failure reporting. Everything runs on temporary directories; no
test touches the real user profile, the real gateway port, or the network."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from gateway import __version__ as GATEWAY_PACKAGE_VERSION
from gateway import clients as client_cfg
from gateway import ctl
from gateway import home as gateway_home
from gateway.selfcheck import SelfCheckResult, format_selfcheck, run_selfcheck

REPO_ROOT = Path(__file__).resolve().parents[1]


def _run_cli(args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "gateway.ctl", *args],
        cwd=str(cwd or REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def _fake_home(base: Path) -> tuple[Path, dict[str, str]]:
    home = base / "home"
    (home / ".codex").mkdir(parents=True, exist_ok=True)
    (home / ".cursor").mkdir(parents=True, exist_ok=True)
    (home / ".claude").mkdir(parents=True, exist_ok=True)
    (home / "AppData" / "Roaming" / "Cursor").mkdir(parents=True, exist_ok=True)
    (home / "AppData" / "Roaming" / "Doubao").mkdir(parents=True, exist_ok=True)
    (home / "AppData" / "Local" / "Doubao").mkdir(parents=True, exist_ok=True)
    env = {
        "USERPROFILE": str(home),
        "HOME": str(home),
        "APPDATA": str(home / "AppData" / "Roaming"),
        "LOCALAPPDATA": str(home / "AppData" / "Local"),
        "PATH": "",
    }
    return home, env


class PackagingMetadataTests(unittest.TestCase):
    def test_pyproject_finalized_metadata(self) -> None:
        data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        project = data["project"]
        self.assertEqual(project["name"], "mcp-gateway-cli")
        self.assertEqual(project["dynamic"], ["version"])
        self.assertEqual(data["tool"]["hatch"]["version"]["path"], "gateway/__init__.py")
        self.assertIn("MIT", project["license"])
        self.assertIn("LICENSE", project["license-files"])
        self.assertIn("mcp-gateway", project["scripts"])
        self.assertIn("mcpctl", project["scripts"])
        self.assertIn("mcp-gateway-cli", project["scripts"])
        for command in ("mcp-gateway", "mcp-gateway-cli", "mcpctl"):
            self.assertEqual(project["scripts"][command], "gateway.ctl:main")
        self.assertIn("mcp>=2.3,<3.0", project["dependencies"])
        # packaged data copies exist at build time (single source under config/)
        force = data["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
        for source in force:
            self.assertTrue((REPO_ROOT / source).is_file(), source)
        self.assertEqual(len(GATEWAY_PACKAGE_VERSION.split(".")), 3)

    def test_license_is_mit(self) -> None:
        text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", text)
        self.assertIn("Permission is hereby granted, free of charge", text)

    def test_cli_exposes_required_entry_commands(self) -> None:
        parser = ctl.build_parser()
        self.assertEqual(parser.prog, "mcp-gateway")
        text = parser.format_help()
        for command in ("setup", "start", "stop", "status", "console", "approve", "uninstall"):
            self.assertIn(command, text)
            self.assertIn(command, parser._subparsers._group_actions[0].choices)
        proc = _run_cli(["--version"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(f"mcp-gateway {GATEWAY_PACKAGE_VERSION}", proc.stdout)

    def test_uninstall_and_setup_flags_parse(self) -> None:
        args = ctl.build_parser().parse_args(
            ["--port", "18765", "setup", "--yes", "--no-open", "--no-env-write", "--clients", "all"]
        )
        self.assertEqual(args.command, "setup")
        self.assertTrue(args.yes)
        self.assertEqual(args.clients, "all")
        args = ctl.build_parser().parse_args(["--port", "18765", "uninstall", "--yes"])
        self.assertEqual(args.command, "uninstall")
        self.assertTrue(args.yes)

    def test_server_json_manifest_draft_matches_package(self) -> None:
        manifest = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
        project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertEqual(manifest["version"], GATEWAY_PACKAGE_VERSION)
        self.assertTrue(manifest["name"].startswith("io.github."))
        self.assertEqual(manifest["repository"]["source"], "github")
        self.assertIn("1012hopes/mcp-gateway", manifest["repository"]["url"])
        self.assertIn("$schema", manifest)
        package = manifest["packages"][0]
        self.assertEqual(package["registryType"], "pypi")
        self.assertEqual(package["identifier"], project["name"])
        self.assertEqual(package["version"], GATEWAY_PACKAGE_VERSION)
        self.assertEqual(package["transport"]["type"], "streamable-http")
        self.assertEqual(package["transport"]["url"], "http://127.0.0.1:8765/mcp")
        self.assertEqual(package["runtimeHint"], "uvx")

    def test_proxy_server_module_exists_for_installed_launch(self) -> None:
        from gateway import proxy_server

        self.assertTrue(callable(proxy_server.main))
        parser = proxy_server._build_parser()
        args = parser.parse_args([])
        self.assertEqual(args.port, 8765)
        self.assertTrue(ctl._is_our_proxy_cmdline("python -m gateway.proxy_server --port 8765"))
        self.assertTrue(ctl._is_our_proxy_cmdline("python scripts/d1_proxy_server.py"))
        self.assertFalse(ctl._is_our_proxy_cmdline("python -m http.server"))


class HomeResolutionTests(unittest.TestCase):
    def test_repo_checkout_detection(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.assertFalse(gateway_home.is_repo_checkout(root))
            (root / "pyproject.toml").write_text("", encoding="utf-8")
            (root / "config").mkdir()
            (root / "gateway").mkdir()
            self.assertTrue(gateway_home.is_repo_checkout(root))

    def test_env_override_wins_everywhere(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            override = base / "data"
            self.assertEqual(
                gateway_home.data_root(REPO_ROOT, {"MCP_GATEWAY_HOME": str(override)}),
                override.resolve(),
            )
            site = base / "site-packages"
            site.mkdir()
            self.assertEqual(
                gateway_home.data_root(site, {"MCP_GATEWAY_HOME": str(override)}),
                override.resolve(),
            )

    def test_repo_checkout_keeps_repository_root(self) -> None:
        self.assertEqual(gateway_home.data_root(REPO_ROOT, {}), REPO_ROOT.resolve())

    def test_installed_mode_uses_per_user_data_dir(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            site = base / "site-packages"
            site.mkdir()
            win_env = {"LOCALAPPDATA": str(base / "LocalAppData"), "USERPROFILE": str(base / "user")}
            self.assertEqual(
                gateway_home.data_root(site, win_env, platform="win32"),
                (base / "LocalAppData" / "mcp-gateway").resolve(),
            )
            mac = gateway_home.user_data_home({}, platform="darwin", home=base / "user")
            self.assertEqual(mac, (base / "user" / "Library" / "Application Support" / "mcp-gateway").resolve())
            linux = gateway_home.user_data_home({"XDG_DATA_HOME": str(base / "xdg")}, platform="linux", home=base / "user")
            self.assertEqual(linux, (base / "xdg" / "mcp-gateway").resolve())
            default_linux = gateway_home.user_data_home({}, platform="linux", home=base / "user")
            self.assertEqual(default_linux, (base / "user" / ".local" / "share" / "mcp-gateway").resolve())


class ClientDetectionTests(unittest.TestCase):
    def test_empty_home_detects_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            home = base / "home"
            home.mkdir()
            env = {"USERPROFILE": str(home), "HOME": str(home), "APPDATA": str(home / "AppData/Roaming"), "LOCALAPPDATA": str(home / "AppData/Local"), "PATH": ""}
            clients = client_cfg.detect_clients(env=env, home=home, platform="win32")
            self.assertEqual([c.key for c in clients], ["doubao", "codex", "cursor", "claude-code"])
            self.assertEqual(client_cfg.select_installed(clients), [])
            self.assertTrue(all(c.evidence == [] for c in clients))
            self.assertTrue(all(c.installed is False for c in clients))

    def test_populated_home_detects_all_four(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, env = _fake_home(Path(raw))
            (home / ".claude.json").write_text("{}", encoding="utf-8")
            clients = client_cfg.detect_clients(env=env, home=home, platform="win32")
            by_key = {c.key: c for c in clients}
            self.assertTrue(all(c.installed for c in clients))
            self.assertEqual(by_key["doubao"].mode, "manual")
            self.assertIsNone(by_key["doubao"].config_path)
            self.assertEqual(by_key["codex"].config_path, str(home / ".codex" / "config.toml"))
            self.assertEqual(by_key["cursor"].config_path, str(home / ".cursor" / "mcp.json"))
            self.assertEqual(by_key["claude-code"].config_path, str(home / ".claude.json"))
            self.assertTrue(all(c.mode == "auto" for c in clients if c.key != "doubao"))

    def test_posix_home_detection(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            (home / ".claude").mkdir(parents=True)
            (home / ".config" / "Cursor").mkdir(parents=True)
            (home / ".doubao").mkdir(parents=True)
            env = {"HOME": str(home), "PATH": ""}
            clients = client_cfg.detect_clients(env=env, home=home, platform="linux")
            installed = {c.key for c in clients if c.installed}
            self.assertEqual(installed, {"doubao", "cursor", "claude-code"})

    def test_parse_client_selection(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, env = _fake_home(Path(raw))
            (home / ".claude.json").write_text("{}", encoding="utf-8")
            clients = client_cfg.detect_clients(env=env, home=home, platform="win32")
            self.assertEqual([c.key for c in client_cfg.select_installed(clients)], ["doubao", "codex", "cursor", "claude-code"])
            selected = ctl.parse_client_selection("all", clients)
            self.assertEqual(len(selected), 4)
            self.assertEqual(ctl.parse_client_selection("none", clients), [])
            self.assertEqual(
                [c.key for c in ctl.parse_client_selection("codex, claude-code", clients)],
                ["codex", "claude-code"],
            )
            self.assertEqual([c.key for c in ctl.parse_client_selection("2", clients)], ["codex"])
            with self.assertRaises(ValueError):
                ctl.parse_client_selection("unknown-client", clients)
            with self.assertRaises(ValueError):
                ctl.parse_client_selection("9", clients)


class CodexTomlWriterTests(unittest.TestCase):
    def test_create_contains_no_token_value(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / ".codex" / "config.toml"
            result = client_cfg.upsert_codex_config(target, "http://127.0.0.1:8765/mcp")
            self.assertEqual(result["action"], "created")
            self.assertIsNone(result["backup"])
            text = target.read_text(encoding="utf-8")
            self.assertIn("[mcp_servers.mcp_gateway]", text)
            self.assertIn('url = "http://127.0.0.1:8765/mcp"', text)
            self.assertIn('bearer_token_env_var = "MCP_GATEWAY_TOKEN"', text)
            self.assertIn('http_headers = { "X-MCP-Client" = "codex" }', text)
            self.assertNotIn("Authorization", text)
            self.assertNotIn("Bearer", text)

    def test_update_preserves_other_content_backs_up_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / "config.toml"
            original = (
                '# user comment\nmodel = "gpt-x"\n\n'
                '[mcp_servers.other]\ncommand = "echo"\nargs = ["hi"]\n'
            )
            target.write_text(original, encoding="utf-8")
            first = client_cfg.upsert_codex_config(target, "http://127.0.0.1:8765/mcp")
            self.assertEqual(first["action"], "updated")
            backup = Path(first["backup"])
            self.assertTrue(backup.is_file())
            self.assertTrue(backup.name.startswith("config.toml.mcp-gateway.bak-"))
            self.assertEqual(backup.read_text(encoding="utf-8"), original)
            after_first = target.read_text(encoding="utf-8")
            self.assertIn("# user comment", after_first)
            self.assertIn('[mcp_servers.other]\ncommand = "echo"\nargs = ["hi"]', after_first)
            self.assertEqual(after_first.count("[mcp_servers.mcp_gateway]"), 1)

            second = client_cfg.upsert_codex_config(target, "http://127.0.0.1:8765/mcp")
            self.assertEqual(second["action"], "unchanged")
            self.assertIsNone(second["backup"])
            self.assertEqual(target.read_text(encoding="utf-8"), after_first)
            backups = sorted(Path(raw).glob("config.toml.mcp-gateway.bak-*"))
            self.assertEqual(len(backups), 1)

            # URL change updates in place (no duplicate table), keeps one table total
            third = client_cfg.upsert_codex_config(target, "http://127.0.0.1:19999/mcp")
            self.assertEqual(third["action"], "updated")
            text = target.read_text(encoding="utf-8")
            self.assertEqual(text.count("[mcp_servers.mcp_gateway]"), 1)
            self.assertIn("19999", text)
            self.assertNotIn("8765", text)
            self.assertEqual(len(list(Path(raw).glob("config.toml.mcp-gateway.bak-*"))), 2)

            removed = client_cfg.remove_codex_config(target)
            self.assertEqual(removed["action"], "removed")
            final = target.read_text(encoding="utf-8")
            self.assertNotIn("mcp_gateway", final)
            self.assertIn('[mcp_servers.other]\ncommand = "echo"\nargs = ["hi"]', final)
            self.assertEqual(client_cfg.remove_codex_config(target)["action"], "absent")

    def test_existing_block_updated_without_touching_neighbours(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / "config.toml"
            original = (
                '[mcp_servers.first]\ncommand = "a"\n\n'
                '[mcp_servers.mcp_gateway]\nurl = "http://old/mcp"\n\n'
                '[mcp_servers.last]\ncommand = "z"\n'
            )
            target.write_text(original, encoding="utf-8")
            result = client_cfg.upsert_codex_config(target, "http://127.0.0.1:8765/mcp")
            self.assertEqual(result["action"], "updated")
            text = target.read_text(encoding="utf-8")
            self.assertIn('[mcp_servers.first]\ncommand = "a"', text)
            self.assertIn('[mcp_servers.last]\ncommand = "z"', text)
            self.assertEqual(text.count("[mcp_servers.mcp_gateway]"), 1)
            self.assertNotIn("http://old/mcp", text)


class JsonWriterTests(unittest.TestCase):
    def test_cursor_create_preserve_backup_idempotent_and_revert(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / ".cursor" / "mcp.json"
            token = "tok-cursor-secret"
            created = client_cfg.upsert_json_config("cursor", target, "http://127.0.0.1:8765/mcp", token)
            self.assertEqual(created["action"], "created")
            data = json.loads(target.read_text(encoding="utf-8"))
            entry = data["mcpServers"]["mcp-gateway"]
            self.assertEqual(entry["url"], "http://127.0.0.1:8765/mcp")
            self.assertEqual(entry["headers"]["Authorization"], f"Bearer {token}")
            self.assertEqual(entry["headers"]["X-MCP-Client"], "cursor")

            unchanged = client_cfg.upsert_json_config("cursor", target, "http://127.0.0.1:8765/mcp", token)
            self.assertEqual(unchanged["action"], "unchanged")
            self.assertIsNone(unchanged["backup"])

            # add a second server, then update only our entry
            data["mcpServers"]["other"] = {"url": "http://127.0.0.1:1/mcp"}
            data["theme"] = "dark"
            target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            updated = client_cfg.upsert_json_config("cursor", target, "http://127.0.0.1:8765/mcp", "tok-2")
            self.assertEqual(updated["action"], "updated")
            self.assertTrue(Path(updated["backup"]).is_file())
            data2 = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(data2["mcpServers"]["other"], {"url": "http://127.0.0.1:1/mcp"})
            self.assertEqual(data2["theme"], "dark")
            self.assertEqual(data2["mcpServers"]["mcp-gateway"]["headers"]["Authorization"], "Bearer tok-2")

            removed = client_cfg.remove_json_config("cursor", target)
            self.assertEqual(removed["action"], "removed")
            data3 = json.loads(target.read_text(encoding="utf-8"))
            self.assertNotIn("mcp-gateway", data3["mcpServers"])
            self.assertIn("other", data3["mcpServers"])
            self.assertEqual(data3["theme"], "dark")
            self.assertEqual(client_cfg.remove_json_config("cursor", target)["action"], "absent")

    def test_claude_entry_shape_and_other_keys_kept(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / ".claude.json"
            original = {
                "numStartups": 42,
                "mcpServers": {"pencil": {"type": "stdio", "command": "pencil"}},
                "projects": {"E:/x": {"allowedTools": []}},
            }
            target.write_text(json.dumps(original, indent=2) + "\n", encoding="utf-8")
            before = target.read_text(encoding="utf-8")
            result = client_cfg.upsert_json_config("claude-code", target, "http://127.0.0.1:8765/mcp", "tok-claude")
            self.assertEqual(result["action"], "updated")
            self.assertEqual(Path(result["backup"]).read_text(encoding="utf-8"), before)
            data = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(data["numStartups"], 42)
            self.assertEqual(data["projects"], original["projects"])
            self.assertEqual(data["mcpServers"]["pencil"], original["mcpServers"]["pencil"])
            entry = data["mcpServers"]["mcp-gateway"]
            self.assertEqual(entry["type"], "http")
            self.assertEqual(entry["url"], "http://127.0.0.1:8765/mcp")
            self.assertEqual(entry["headers"]["X-MCP-Client"], "claude-code")
            self.assertEqual(entry["headers"]["Authorization"], "Bearer tok-claude")
            unchanged = client_cfg.upsert_json_config("claude-code", target, "http://127.0.0.1:8765/mcp", "tok-claude")
            self.assertEqual(unchanged["action"], "unchanged")
            self.assertEqual(len(list(Path(raw).glob(".claude.json.mcp-gateway.bak-*"))), 1)

    def test_invalid_existing_json_is_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / "mcp.json"
            target.write_text("{ not json", encoding="utf-8")
            result = client_cfg.upsert_json_config("cursor", target, "http://127.0.0.1:8765/mcp", "tok")
            self.assertEqual(result["action"], "error")
            self.assertIn("不是合法 JSON", result["error"])
            self.assertEqual(target.read_text(encoding="utf-8"), "{ not json")
            self.assertEqual(list(Path(raw).glob("*.bak-*")), [])

    def test_mcp_servers_wrong_type_is_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / ".claude.json"
            target.write_text('{"mcpServers": []}', encoding="utf-8")
            result = client_cfg.upsert_json_config("claude-code", target, "http://127.0.0.1:8765/mcp", "tok")
            self.assertEqual(result["action"], "error")
            self.assertEqual(target.read_text(encoding="utf-8"), '{"mcpServers": []}')


class ApplyRevertTests(unittest.TestCase):
    def _clients(self, raw: str):
        home, env = _fake_home(Path(raw))
        (home / ".claude.json").write_text(json.dumps({"mcpServers": {}}, indent=2) + "\n", encoding="utf-8")
        token_file = Path(raw) / "token"
        token_file.write_text("tok-unified-secret\n", encoding="utf-8")
        clients = client_cfg.detect_clients(env=env, home=home, platform="win32")
        return home, token_file, clients

    def test_apply_then_revert_all_auto_clients(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, token_file, clients = self._clients(raw)
            url = "http://127.0.0.1:8765/mcp"
            by_key = {c.key: c for c in clients}
            results = {
                key: client_cfg.apply_client(by_key[key], url=url, token_file=token_file, persist_env=False)
                for key in ("doubao", "codex", "cursor", "claude-code")
            }
            self.assertEqual(results["doubao"]["action"], "manual")
            self.assertEqual(results["codex"]["action"], "created")
            self.assertFalse(results["codex"]["env_persisted"])
            self.assertEqual(results["cursor"]["action"], "created")
            self.assertEqual(results["claude-code"]["action"], "updated")
            codex_text = (home / ".codex" / "config.toml").read_text(encoding="utf-8")
            self.assertNotIn("tok-unified-secret", codex_text)
            cursor_text = (home / ".cursor" / "mcp.json").read_text(encoding="utf-8")
            claude_text = (home / ".claude.json").read_text(encoding="utf-8")
            self.assertIn("Bearer tok-unified-secret", cursor_text)
            self.assertIn("Bearer tok-unified-secret", claude_text)

            # second pass: nothing changes, no extra backups
            again = {
                key: client_cfg.apply_client(by_key[key], url=url, token_file=token_file, persist_env=False)
                for key in ("codex", "cursor", "claude-code")
            }
            self.assertEqual({r["action"] for r in again.values()}, {"unchanged"})
            self.assertTrue(all(r["backup"] is None for r in again.values()))

            # revert: gateway entries gone, user content intact
            self.assertEqual(client_cfg.revert_client(by_key["codex"])["action"], "removed")
            self.assertEqual(client_cfg.revert_client(by_key["cursor"])["action"], "removed")
            self.assertEqual(client_cfg.revert_client(by_key["claude-code"])["action"], "removed")
            self.assertEqual(client_cfg.revert_client(by_key["doubao"])["action"], "manual")
            self.assertNotIn("mcp_gateway", (home / ".codex" / "config.toml").read_text(encoding="utf-8"))
            cursor_after = json.loads((home / ".cursor" / "mcp.json").read_text(encoding="utf-8"))
            self.assertEqual(cursor_after["mcpServers"], {})
            claude_after = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
            self.assertEqual(claude_after["mcpServers"], {})
            self.assertEqual(client_cfg.revert_client(by_key["codex"])["action"], "absent")

    def test_connector_instructions_never_embed_token(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            token_file = Path(raw) / "tok file.txt"
            token_file.write_text("tok-doubao-secret\n", encoding="utf-8")
            info = client_cfg.connector_instructions("http://127.0.0.1:8765/mcp", token_file)
            self.assertEqual(info["url"], "http://127.0.0.1:8765/mcp")
            self.assertIn("Set-Clipboard", info["clipboard_command"])
            self.assertIn("Get-Content", info["clipboard_command"])
            self.assertIn(token_file.name, info["clipboard_command"])
            self.assertNotIn("tok-doubao-secret", json.dumps(info))
            spaced = client_cfg.connector_instructions("http://127.0.0.1:8765/mcp", Path(raw) / "it's.txt")
            self.assertIn("it''s.txt", spaced["clipboard_command"])


class WizardAndSelfCheckTests(unittest.TestCase):
    def test_wizard_defaults_to_current_project(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            project = base / "my-project"
            project.mkdir()
            target = base / "config" / "local.json"
            answers = iter(["", "enforce", "n"])
            output: list[str] = []
            rc = ctl.run_wizard(
                target,
                input_fn=lambda _prompt: next(answers),
                output_fn=output.append,
                base_dir=project,
            )
            self.assertEqual(rc, 0, "\n".join(output))
            doc = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(doc["upstreams"][0]["allowed_dirs"], [str(project.resolve())])

    def test_wizard_relative_answer_resolves_against_base_dir(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            project = base / "proj"
            (project / "sub").mkdir(parents=True)
            target = base / "local.json"
            answers = iter(["sub", "observe-only", "y"])
            rc = ctl.run_wizard(target, input_fn=lambda _p: next(answers), output_fn=lambda _l: None, base_dir=project)
            self.assertEqual(rc, 0)
            doc = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(doc["upstreams"][0]["allowed_dirs"], [str((project / "sub").resolve())])
            self.assertEqual(doc["governance"]["mode"], "observe-only")
            self.assertEqual(doc["governance"]["rules"]["R5"]["tools"], {"create_directory": "confirm", "copy_file": "confirm"})

    def test_default_config_document_npx_upstream(self) -> None:
        doc = ctl.default_config_document(["/tmp/x"], upstream="npx")
        upstream = doc["upstreams"][0]
        self.assertEqual(upstream["command"], "npx")
        self.assertEqual(upstream["args"], ["-y", "@modelcontextprotocol/server-filesystem@2.6.0"])
        self.assertEqual(upstream["allowed_dirs"], ["/tmp/x"])
        with self.assertRaises(ValueError):
            ctl.default_config_document(["/tmp/x"], upstream="bogus")

    def test_example_config_matches_canonical_repo_document(self) -> None:
        example = json.loads((REPO_ROOT / "config" / "gateway-d1-proxy.example.json").read_text(encoding="utf-8"))
        canonical = ctl.default_config_document(["<ALLOWED_DIR>"])
        self.assertEqual(example, canonical)

    def test_selfcheck_formats_failures_and_redacts_token(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            result = run_selfcheck("http://127.0.0.1:9/mcp", "super-secret-token-value", raw, timeout=2.0)
            self.assertFalse(result.ok)
            lines = "\n".join(format_selfcheck(result))
            self.assertIn("FAIL", lines)
            self.assertNotIn("super-secret-token-value", lines)
            self.assertEqual(list(Path(raw).glob(".mcp-gateway-selftest-*")), [])
            manual = SelfCheckResult(
                ok=True,
                steps=[{"name": "a", "ok": True, "detail": "d"}],
            )
            self.assertIn("全部通过", "\n".join(format_selfcheck(manual)))


class ClientSelectionPromptTests(unittest.TestCase):
    """The interactive setup checkbox list: numbered multi-select, default all,
    non-tty safety (never patch configs without an explicit choice)."""

    def _clients(self) -> list[client_cfg.ClientInfo]:
        return [
            client_cfg.ClientInfo("doubao", "豆包", True, None, "manual", ["dir"], ""),
            client_cfg.ClientInfo("codex", "Codex", True, "C:/home/.codex/config.toml", "auto", ["dir"], ""),
            client_cfg.ClientInfo("cursor", "Cursor", False, None, "auto", [], ""),
            client_cfg.ClientInfo("claude-code", "Claude Code", True, "C:/home/.claude.json", "auto", ["dir"], ""),
        ]

    def test_prompt_lists_detected_clients_and_parses_numbers(self) -> None:
        import argparse
        import types
        from unittest import mock

        args = argparse.Namespace(no_clients=False, clients=None, yes=False)
        out: list[str] = []
        prompts: list[str] = []

        def fake_input(prompt: str) -> str:
            prompts.append(prompt)
            return "1,3"

        with mock.patch.object(ctl.sys, "stdin", types.SimpleNamespace(isatty=lambda: True)):
            selected = ctl._choose_clients(args, self._clients(), input_fn=fake_input, output_fn=out.append)
        self.assertIsNotNone(selected)
        self.assertEqual([c.key for c in selected], ["doubao", "claude-code"])
        listing = "\n".join(out)
        self.assertIn("检测到已安装客户端", listing)
        self.assertIn("[1] 豆包", listing)
        self.assertIn("[2] Codex", listing)
        self.assertIn("[3] Claude Code", listing)
        self.assertNotIn("[4]", listing)  # only installed clients are offered
        self.assertEqual(len(prompts), 1)

    def test_prompt_default_all_and_blank_answer(self) -> None:
        import argparse
        import types
        from unittest import mock

        args = argparse.Namespace(no_clients=False, clients=None, yes=False)
        with mock.patch.object(ctl.sys, "stdin", types.SimpleNamespace(isatty=lambda: True)):
            selected = ctl._choose_clients(
                args, self._clients(), input_fn=lambda _p: "", output_fn=lambda _l: None
            )
        self.assertEqual([c.key for c in selected], ["doubao", "codex", "claude-code"])

    def test_prompt_cancelled_on_eof_skips_without_changes(self) -> None:
        import argparse
        import types
        from unittest import mock

        args = argparse.Namespace(no_clients=False, clients=None, yes=False)
        out: list[str] = []

        def eof(_p: str) -> str:
            raise EOFError

        with mock.patch.object(ctl.sys, "stdin", types.SimpleNamespace(isatty=lambda: True)):
            selected = ctl._choose_clients(args, self._clients(), input_fn=eof, output_fn=out.append)
        self.assertEqual(selected, [])
        self.assertIn("跳过客户端配置", "\n".join(out))

    def test_non_interactive_without_yes_skips_and_yes_selects_all(self) -> None:
        import argparse
        import types
        from unittest import mock

        clients = self._clients()
        non_tty = types.SimpleNamespace(isatty=lambda: False)
        with mock.patch.object(ctl.sys, "stdin", non_tty):
            out: list[str] = []
            skipped = ctl._choose_clients(
                argparse.Namespace(no_clients=False, clients=None, yes=False), clients, output_fn=out.append
            )
            self.assertEqual(skipped, [])
            self.assertIn("未改动任何客户端配置", "\n".join(out))
            selected = ctl._choose_clients(
                argparse.Namespace(no_clients=False, clients=None, yes=True), clients, output_fn=lambda _l: None
            )
        self.assertEqual([c.key for c in selected], ["doubao", "codex", "claude-code"])
        messages: list[str] = []
        explicit = ctl._choose_clients(
            argparse.Namespace(no_clients=False, clients="codex,claude-code", yes=False),
            clients,
            output_fn=messages.append,
        )
        self.assertEqual([c.key for c in explicit], ["codex", "claude-code"])
        invalid = ctl._choose_clients(
            argparse.Namespace(no_clients=False, clients="cursor", yes=False),
            clients,
            output_fn=messages.append,
        )
        self.assertIsNone(invalid)
        self.assertIn("未检测到客户端: cursor", "\n".join(messages))
