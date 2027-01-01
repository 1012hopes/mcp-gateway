"""D3 packaging layer tests: persistent token, unified CLI, wizard, status, autostart.

These tests are cross-platform and must never start a real proxy or register a
real Windows scheduled task. Process lifecycle is covered by the local
``scripts/d3_packaging_selftest.py`` evidence run under ``results/d3-packaging``.
"""
from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gateway import ctl  # noqa: E402
from gateway.proxy import (  # noqa: E402
    create_app,
    load_or_create_token,
    load_proxy_config,
    read_token,
)
from gateway.write_governance import (  # noqa: E402
    ApprovalChain,
    WriteGovernanceEngine,
    write_args_digest,
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _write_config(
    directory: Path,
    *,
    allowed: Path | None = None,
    mode: str = "enforce",
    tools: dict | None = None,
    trace_dir: Path | None = None,
) -> Path:
    allowed = allowed or (directory / "allowed")
    allowed.mkdir(parents=True, exist_ok=True)
    document = ctl.default_config_document([str(allowed)], mode=mode, tools=tools)
    if trace_dir is not None:
        document["gateway"]["trace_dir"] = str(trace_dir)
    path = directory / "local.config.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def _run_cli(args: list[str], *, stdin_text: str | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "mcpctl.py"), *args],
        cwd=str(ROOT),
        input=stdin_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=60,
        check=False,
    )


class TokenPersistenceTests(unittest.TestCase):
    def test_token_created_once_and_reused(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            token_file = Path(raw) / "nested" / "token"
            first, created_first = load_or_create_token(token_file)
            self.assertTrue(created_first)
            self.assertGreaterEqual(len(first), 32)
            self.assertEqual(Path(token_file).read_text(encoding="utf-8").strip(), first)

            second, created_second = load_or_create_token(token_file)
            self.assertFalse(created_second)
            self.assertEqual(second, first)
            self.assertEqual(read_token(token_file), first)

    def test_explicit_rotation_generates_new_token(self) -> None:
        from gateway.proxy import generate_token

        with tempfile.TemporaryDirectory() as raw:
            token_file = Path(raw) / "token"
            original, _ = load_or_create_token(token_file)
            rotated = generate_token(token_file)
            self.assertNotEqual(rotated, original)
            self.assertEqual(read_token(token_file), rotated)
            rotated_again = generate_token(token_file)
            self.assertNotEqual(rotated_again, rotated)

    def test_missing_or_short_token_file_is_regenerated(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            token_file = Path(raw) / "token"
            token_file.write_text("too-short\n", encoding="utf-8")
            self.assertIsNone(read_token(token_file))
            token, created = load_or_create_token(token_file)
            self.assertTrue(created)
            self.assertGreaterEqual(len(token), 32)
            self.assertEqual(read_token(token_file), token)

    @unittest.skipUnless(os.name != "nt", "POSIX mode bits only")
    def test_posix_token_file_mode_is_0600(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            token_file = Path(raw) / "token"
            load_or_create_token(token_file)
            mode = os.stat(token_file).st_mode & 0o777
            self.assertEqual(mode, 0o600)
            self.assertIn("已收紧", ctl.token_file_permission_summary(token_file))

    @unittest.skipUnless(os.name == "nt", "Windows ACL check only")
    def test_windows_token_acl_is_restricted_to_current_user(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            token_file = Path(raw) / "token"
            load_or_create_token(token_file)
            summary = ctl.token_file_permission_summary(token_file)
            self.assertIn("已收紧", summary)
            self.assertIn("1 条 ACE", summary)

    def test_create_app_reuses_persisted_token_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config = load_proxy_config(_write_config(base, trace_dir=base / "traces"))
            token_file = base / "token"
            _app1, runtime1 = create_app(config, port=19001, token_file=token_file)
            first = read_token(token_file)
            runtime1.trace.close()
            _app2, runtime2 = create_app(config, port=19001, token_file=token_file)
            second = read_token(token_file)
            runtime2.trace.close()
            self.assertIsNotNone(first)
            self.assertEqual(first, second)

    def test_new_runtime_files_are_gitignored(self) -> None:
        lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn(".d1-probe-token*", lines)
        self.assertIn("var/", lines)
        self.assertIn("config/local.*.json", lines)


class ConfigWizardTests(unittest.TestCase):
    def test_example_config_equals_canonical_document(self) -> None:
        example = json.loads(ctl.EXAMPLE_CONFIG.read_text(encoding="utf-8"))
        self.assertEqual(
            example, ctl.default_config_document(["<ALLOWED_DIR>"], mode="enforce", tools={})
        )

    def test_wizard_output_matches_example_document(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            allowed = base / "allowed"
            allowed.mkdir()
            target = base / "local.json"
            answers = iter([str(allowed), "enforce", "n"])
            lines: list[str] = []
            rc = ctl.run_wizard(
                target,
                input_fn=lambda _prompt: next(answers),
                output_fn=lines.append,
            )
            self.assertEqual(rc, 0)
            generated = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(
                generated, ctl.default_config_document([str(allowed.resolve())])
            )
            example = json.loads(ctl.EXAMPLE_CONFIG.read_text(encoding="utf-8"))
            example["upstreams"][0]["allowed_dirs"] = [str(allowed.resolve())]
            self.assertEqual(generated, example)
            loaded = load_proxy_config(target)
            self.assertEqual(loaded.governance.mode, "enforce")
            self.assertEqual(loaded.governance.r5.tools, {})

    def test_wizard_tightened_low_risk_and_observe_only(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            allowed = base / "allowed"
            allowed.mkdir()
            target = base / "local.json"
            answers = iter([str(allowed), "observe-only", "y"])
            rc = ctl.run_wizard(
                target,
                input_fn=lambda _prompt: next(answers),
                output_fn=lambda _line: None,
            )
            self.assertEqual(rc, 0)
            loaded = load_proxy_config(target)
            self.assertEqual(loaded.governance.mode, "observe-only")
            self.assertEqual(
                dict(loaded.governance.r5.tools),
                {"create_directory": "confirm", "copy_file": "confirm"},
            )

    def test_wizard_never_overwrites_existing_config(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            target = _write_config(base)
            before = target.read_bytes()
            output: list[str] = []
            rc = ctl.run_wizard(
                target,
                input_fn=lambda _prompt: "should-not-be-read",
                output_fn=output.append,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(target.read_bytes(), before)
            self.assertTrue(any("不覆盖" in line for line in output))

    def test_wizard_rejects_invalid_mode_then_accepts_valid(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            allowed = base / "allowed"
            allowed.mkdir()
            target = base / "local.json"
            answers = iter([str(allowed), "bogus", "enforce", "n"])
            output: list[str] = []
            rc = ctl.run_wizard(
                target,
                input_fn=lambda _prompt: next(answers),
                output_fn=output.append,
            )
            self.assertEqual(rc, 0)
            self.assertTrue(any("治理模式只能是" in line for line in output))
            self.assertEqual(load_proxy_config(target).governance.mode, "enforce")

    def test_wizard_eof_cancels_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            target = base / "local.json"
            output: list[str] = []

            def _eof(_prompt: str) -> str:
                raise EOFError

            rc = ctl.run_wizard(target, input_fn=_eof, output_fn=output.append)
            self.assertEqual(rc, 2)
            self.assertFalse(target.exists())
            self.assertTrue(any("未写入" in line for line in output))

    def test_cli_setup_subprocess_interactive_input(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            allowed = base / "allowed"
            allowed.mkdir()
            target = base / "local.json"
            proc = _run_cli(
                ["--config", str(target), "setup", "--config-only"],
                stdin_text=f"{allowed}\nenforce\nn\n",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(target.exists())
            self.assertIn("已生成本地配置", proc.stdout)
            self.assertEqual(load_proxy_config(target).governance.mode, "enforce")


class StatusAndLogsTests(unittest.TestCase):
    def _base_args(self, base: Path, config: Path, port: int) -> list[str]:
        return [
            "--config",
            str(config),
            "--port",
            str(port),
            "--token-file",
            str(base / "token"),
            "--state-dir",
            str(base / "state"),
            "--trace-dir",
            str(base / "traces"),
        ]

    def test_status_stopped_shows_all_required_sections_without_token_value(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            allowed = base / "allowed"
            config = _write_config(base, allowed=allowed)
            token, _ = load_or_create_token(base / "token")
            proc = _run_cli(self._base_args(base, config, _free_port()) + ["status"])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            out = proc.stdout
            for needle in (
                "运行状态: 已停止",
                "治理模式: enforce",
                "规则命中",
                "待审批",
                "允许目录: " + str(allowed.resolve()),
                "轨迹校验",
                "令牌: 持久化文件",
                "重启复用不换",
            ):
                self.assertIn(needle, out)
            self.assertNotIn(token, out)
            self.assertNotIn(token, proc.stderr)

    def test_status_shows_governance_snapshot_and_pending_approval(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config_path = _write_config(base)
            cfg = load_proxy_config(config_path)
            trace_dir = base / "traces"
            trace_dir.mkdir()
            (trace_dir / "governance-status.json").write_text(
                json.dumps(
                    {
                        "generated_at": "2026-12-31T10:00:00+08:00",
                        "mode": "enforce",
                        "rule_hits": {"R1": 2, "R2": 1, "R3": 3},
                        "action_counts": {"forward": 4, "cache": 2, "block": 1},
                    }
                ),
                encoding="utf-8",
            )
            engine = WriteGovernanceEngine(
                cfg.governance.r5, mode="enforce", trace_dir=trace_dir
            )
            arguments = {"path": "hello.txt", "content": "d3 pending"}
            decision = engine.evaluate_write(
                "fs.write_file",
                "write_file",
                arguments,
                write_args_digest("fs.write_file", arguments),
            )
            self.assertEqual(decision.action, "await_approval")
            self.assertIsNotNone(decision.approval_id)
            proc = _run_cli(self._base_args(base, config_path, _free_port()) + ["status"])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            out = proc.stdout
            self.assertIn("R1=2 R2=1 R3=3", out)
            self.assertIn("forward=4 cache=2 block=1", out)
            self.assertIn("待审批: 1 条", out)
            self.assertIn("fs.write_file", out)
            self.assertIn("tier=medium", out)

    def test_status_missing_config_returns_2(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            proc = _run_cli(
                ["--config", str(base / "missing.json"), "status"]
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("未找到本地配置", proc.stdout)

    def test_logs_shows_sections_and_redacts_token(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            token_file = base / "token"
            token, _ = load_or_create_token(token_file)
            logs = base / "state" / "logs"
            logs.mkdir(parents=True)
            (logs / "server-stdout.log").write_text(
                f"banner line\nleaked={token}\n", encoding="utf-8"
            )
            (logs / "autostart-run.log").write_text(
                "2026-12-31 autostart-run exit=1\n", encoding="utf-8"
            )
            proc = _run_cli(
                [
                    "--token-file",
                    str(token_file),
                    "--state-dir",
                    str(base / "state"),
                    "logs",
                    "--lines",
                    "5",
                ]
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("server-stdout.log", proc.stdout)
            self.assertIn("autostart-run.log", proc.stdout)
            self.assertIn("banner line", proc.stdout)
            self.assertIn("autostart-run exit=1", proc.stdout)
            self.assertIn("<REDACTED>", proc.stdout)
            self.assertNotIn(token, proc.stdout)


class StartStopDiagnosticsTests(unittest.TestCase):
    def test_start_already_running_is_idempotent_and_does_not_spawn(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config = _write_config(base)
            state_dir = base / "state"
            port = _free_port()
            ctl.save_state(
                state_dir,
                {
                    "schema": ctl.STATE_SCHEMA,
                    "pid": 4242,
                    "listen_pid": 4243,
                    "port": port,
                    "started_at": "2026-12-31T10:00:00+08:00",
                },
            )
            buf = io.StringIO()
            with mock.patch.object(ctl, "_port_open", return_value=True), mock.patch.object(
                ctl, "_pid_alive", return_value=True
            ), mock.patch.object(ctl, "_port_listener_pid", return_value=4243), mock.patch.object(
                ctl.subprocess, "Popen", side_effect=AssertionError("must not spawn a second proxy")
            ), redirect_stdout(buf):
                rc = ctl.main(
                    [
                        "--config",
                        str(config),
                        "--port",
                        str(port),
                        "--token-file",
                        str(base / "token"),
                        "--state-dir",
                        str(state_dir),
                        "start",
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertIn("已在运行", buf.getvalue())
            self.assertIn("不重复启动", buf.getvalue())
            self.assertFalse((base / "token").exists())  # early return before token touch

    def test_start_port_conflict_reports_readable_diagnosis_without_spawning(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config = _write_config(base)
            port = _free_port()
            buf = io.StringIO()
            with mock.patch.object(ctl, "_port_open", return_value=True), mock.patch.object(
                ctl, "_port_listener_pid", return_value=424242
            ), mock.patch.object(ctl, "_pid_alive", return_value=False), mock.patch.object(
                ctl, "_process_cmdline", return_value="C:\\other\\app.exe --serve"
            ), mock.patch.object(
                ctl.subprocess, "Popen", side_effect=AssertionError("must not spawn")
            ), redirect_stdout(buf):
                rc = ctl.main(
                    [
                        "--config",
                        str(config),
                        "--port",
                        str(port),
                        "--token-file",
                        str(base / "token"),
                        "--state-dir",
                        str(base / "state"),
                        "start",
                    ]
                )
            out = buf.getvalue()
            self.assertEqual(rc, 1)
            self.assertIn("端口占用", out)
            self.assertIn(f"127.0.0.1:{port}", out)
            self.assertIn("424242", out)
            self.assertIn("mcpctl stop", out)
            self.assertIn("其他程序", out)
            self.assertFalse((base / "token").exists())

    def test_stop_when_not_running_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            state_dir = Path(raw) / "state"
            buf = io.StringIO()
            with mock.patch.object(ctl, "_port_open", return_value=False), mock.patch.object(
                ctl, "_port_listener_pid", return_value=None
            ), mock.patch.object(
                ctl, "_terminate_tree", side_effect=AssertionError("must not kill anything")
            ), redirect_stdout(buf):
                rc = ctl.main(["--state-dir", str(state_dir), "--port", str(_free_port()), "stop"])
            self.assertEqual(rc, 0)
            self.assertIn("未在运行", buf.getvalue())

    def test_stop_clears_stale_state(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            state_dir = Path(raw) / "state"
            ctl.save_state(state_dir, {"pid": 999999, "port": 1})
            buf = io.StringIO()
            with mock.patch.object(ctl, "_port_open", return_value=False), mock.patch.object(
                ctl, "_pid_alive", return_value=False
            ), redirect_stdout(buf):
                rc = ctl.main(["--state-dir", str(state_dir), "--port", str(_free_port()), "stop"])
            self.assertEqual(rc, 0)
            self.assertIn("清理陈旧状态", buf.getvalue())
            self.assertFalse(ctl.state_path(state_dir).exists())

    def test_stop_does_not_kill_foreign_process_on_port(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            state_dir = Path(raw) / "state"
            buf = io.StringIO()
            with mock.patch.object(ctl, "_port_open", return_value=True), mock.patch.object(
                ctl, "_port_listener_pid", return_value=5555
            ), mock.patch.object(ctl, "_looks_like_our_proxy", return_value=False), mock.patch.object(
                ctl, "_process_cmdline", return_value="node unrelated.js"
            ), mock.patch.object(
                ctl, "_terminate_tree", side_effect=AssertionError("must not kill foreign process")
            ), redirect_stdout(buf):
                rc = ctl.main(["--state-dir", str(state_dir), "--port", str(_free_port()), "stop"])
            self.assertEqual(rc, 1)
            self.assertIn("停止失败", buf.getvalue())
            self.assertIn("5555", buf.getvalue())
            self.assertIn("未触碰", buf.getvalue())


class RotateTokenTests(unittest.TestCase):
    def test_rotate_token_cli_prints_reminder_and_never_leaks_value(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config = _write_config(base)
            token_file = base / "token"
            old_token, _ = load_or_create_token(token_file)
            port = _free_port()
            proc = _run_cli(
                [
                    "--config",
                    str(config),
                    "--port",
                    str(port),
                    "--token-file",
                    str(token_file),
                    "--state-dir",
                    str(base / "state"),
                    "rotate-token",
                ]
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            new_token = read_token(token_file)
            self.assertIsNotNone(new_token)
            self.assertNotEqual(new_token, old_token)
            combined = proc.stdout + proc.stderr
            self.assertNotIn(old_token, combined)
            self.assertNotIn(new_token, combined)
            self.assertIn("豆包连接器重建提醒", combined)
            self.assertIn("删除旧连接器", combined)
            self.assertIn("Authorization: Bearer", combined)
            self.assertIn("旧令牌立即失效", combined)

    def test_rotate_token_aborts_when_port_owned_by_foreign_process(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            token_file = base / "token"
            old_token, _ = load_or_create_token(token_file)
            buf = io.StringIO()
            with mock.patch.object(ctl, "_port_open", return_value=True), mock.patch.object(
                ctl, "_port_listener_pid", return_value=777
            ), mock.patch.object(ctl, "_looks_like_our_proxy", return_value=False), mock.patch.object(
                ctl, "_process_cmdline", return_value="other.exe"
            ), redirect_stdout(buf):
                rc = ctl.main(
                    [
                        "--config",
                        str(base / "missing.json"),
                        "--port",
                        str(_free_port()),
                        "--token-file",
                        str(token_file),
                        "--state-dir",
                        str(base / "state"),
                        "rotate-token",
                    ]
                )
            self.assertEqual(rc, 1)
            self.assertIn("轮换中止", buf.getvalue())
            self.assertEqual(read_token(token_file), old_token)


class VerifyAndApprovalCliTests(unittest.TestCase):
    def _base(self, base: Path, config: Path) -> list[str]:
        return [
            "--config",
            str(config),
            "--port",
            str(_free_port()),
            "--token-file",
            str(base / "token"),
            "--state-dir",
            str(base / "state"),
            "--trace-dir",
            str(base / "traces"),
        ]

    def test_verify_with_no_files_returns_0(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config = _write_config(base)
            (base / "traces").mkdir()
            proc = _run_cli(self._base(base, config) + ["verify"])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("尚无", proc.stdout)

    def test_verify_passes_valid_chain_and_detects_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config = _write_config(base)
            trace_dir = base / "traces"
            trace_dir.mkdir()
            chain_path = trace_dir / "r5-approval-chain.jsonl"
            chain = ApprovalChain(chain_path)
            chain.append(
                event={"approval_id": "apr-d3-test"},
                tool="fs.write_file",
                args_hash="0" * 64,
                decision="wait_for_approval",
                state="WAITING_APPROVAL",
            )
            proc = _run_cli(self._base(base, config) + ["verify"])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("审批链校验通过", proc.stdout)
            self.assertIn("全部校验通过", proc.stdout)

            text = chain_path.read_text(encoding="utf-8")
            self.assertIn("wait_for_approval", text)
            chain_path.write_text(
                text.replace("wait_for_approval", "auto_approved"), encoding="utf-8"
            )
            tampered = _run_cli(self._base(base, config) + ["verify"])
            self.assertEqual(tampered.returncode, 1)
            self.assertIn("审批链校验失败", tampered.stdout)

    def test_list_and_missing_approval_error_paths(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            config = _write_config(base)
            proc = _run_cli(self._base(base, config) + ["list"])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("待审批 (0 条)", proc.stdout)
            missing = _run_cli(self._base(base, config) + ["approve", "apr-does-not-exist"])
            self.assertEqual(missing.returncode, 2)
            self.assertIn("未生效", missing.stdout)


class AutostartTests(unittest.TestCase):
    class _Proc:
        def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def _namespace(self, base: Path) -> object:
        import argparse

        return argparse.Namespace(
            config=str(base / "local.json"),
            port=8765,
            token_file=str(base / ".d1-probe-token"),
            state_dir=str(base / "state"),
            trace_dir=None,
            task_name="MCPGatewayDaily",
        )

    def test_schtasks_create_command_is_per_logon_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            args = self._namespace(Path(raw))
            command = ctl.build_schtasks_create_command(
                "MCPGatewayDaily", r"C:\repo\.venv\Scripts\python.exe", args
            )
            self.assertEqual(command[0], "schtasks")
            self.assertIn("/Create", command)
            self.assertEqual(command[command.index("/TN") + 1], "MCPGatewayDaily")
            self.assertEqual(command[command.index("/SC") + 1], "ONLOGON")
            self.assertEqual(command[command.index("/RL") + 1], "LIMITED")
            action = command[command.index("/TR") + 1]
            self.assertIn("scripts", action)
            self.assertIn("mcpctl.py", action)
            self.assertIn('"autostart-run"', action)
            self.assertIn("--config", action)
            self.assertIn(str((Path(raw) / "local.json").resolve()), action)

    def test_install_success_runs_schtasks_and_writes_log(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            args = self._namespace(base)
            calls: list[list[str]] = []

            def runner(cmd, **kwargs):
                calls.append(list(cmd))
                return self._Proc(0, stdout="SUCCESS: The scheduled task created.", stderr="")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ctl.install_autostart(
                    args, python_exe=r"C:\Python\python.exe", runner=runner, platform_name="nt"
                )
            self.assertEqual(rc, 0)
            self.assertEqual(calls[0][0], "schtasks")
            self.assertIn("/Create", calls[0])
            log = base / "state" / "logs" / "autostart-install.log"
            self.assertTrue(log.exists())
            self.assertIn("/Create", log.read_text(encoding="utf-8"))
            self.assertIn("开机自启已注册", buf.getvalue())
            self.assertIn("MCPGatewayDaily", buf.getvalue())

    def test_install_failure_is_logged_and_readable(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            args = self._namespace(base)

            def failing_runner(cmd, **kwargs):
                return self._Proc(1, stdout="", stderr="ERROR: Access is denied.")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ctl.install_autostart(
                    args, python_exe=r"C:\Python\python.exe", runner=failing_runner, platform_name="nt"
                )
            self.assertEqual(rc, 1)
            self.assertIn("注册失败", buf.getvalue())
            self.assertIn("日志", buf.getvalue())
            log = base / "state" / "logs" / "autostart-install.log"
            self.assertTrue(log.exists())
            text = log.read_text(encoding="utf-8")
            self.assertIn("returncode: 1", text)
            self.assertIn("Access is denied", text)

    def test_install_on_non_windows_is_refused_without_side_effects(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            args = self._namespace(base)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ctl.install_autostart(
                    args, runner=mock.Mock(side_effect=AssertionError("must not run")), platform_name="posix"
                )
            self.assertEqual(rc, 1)
            self.assertIn("仅支持 Windows", buf.getvalue())
            self.assertFalse((base / "state").exists())

    def test_uninstall_not_registered_is_idempotent_and_unregister_existing(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            args = self._namespace(base)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ctl.uninstall_autostart(
                    args,
                    runner=lambda cmd, **kw: self._Proc(1, stderr="not found"),
                    platform_name="nt",
                )
            self.assertEqual(rc, 0)
            self.assertIn("未注册", buf.getvalue())

            calls: list[list[str]] = []

            def runner(cmd, **kwargs):
                calls.append(list(cmd))
                return self._Proc(0, stdout="SUCCESS", stderr="")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ctl.uninstall_autostart(args, runner=runner, platform_name="nt")
            self.assertEqual(rc, 0)
            self.assertEqual(calls[0][:3], ["schtasks", "/Query", "/TN"])
            self.assertEqual(calls[1][:2], ["schtasks", "/Delete"])
            self.assertIn("已注销", buf.getvalue())
            log_text = (base / "state" / "logs" / "autostart-install.log").read_text(
                encoding="utf-8"
            )
            self.assertIn("autostart uninstall", log_text)

    def test_query_autostart_status_and_non_windows(self) -> None:
        registered, _ = ctl.query_autostart(
            "T", runner=lambda cmd, **kw: self._Proc(0, stdout="TaskName: T"), platform_name="nt"
        )
        self.assertTrue(registered)
        registered, detail = ctl.query_autostart(
            "T", runner=lambda cmd, **kw: self._Proc(1, stderr="not found"), platform_name="nt"
        )
        self.assertFalse(registered)
        self.assertIn("not found", detail)
        registered, detail = ctl.query_autostart(
            "T", runner=mock.Mock(side_effect=AssertionError("no call")), platform_name="posix"
        )
        self.assertFalse(registered)
        self.assertIn("仅 Windows", detail)

    def test_autostart_run_logs_success_and_failure_tracebacks(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            state_dir = Path(raw) / "state"
            rc = ctl.run_autostart_task(state_dir, lambda: 0)
            self.assertEqual(rc, 0)
            log = state_dir / "logs" / "autostart-run.log"

            def _boom() -> int:
                raise RuntimeError("boom-d3")

            rc = ctl.run_autostart_task(state_dir, _boom)
            self.assertEqual(rc, 1)
            text = log.read_text(encoding="utf-8")
            self.assertIn("autostart-run begin", text)
            self.assertIn("autostart-run exit=0", text)
            self.assertIn("RuntimeError: boom-d3", text)
            self.assertIn("Traceback", text)
            self.assertIn("autostart-run exit=1", text)

    def test_run_autostart_task_logs_start_failure_output(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            state_dir = Path(raw) / "state"

            def failing_start() -> int:
                print("启动失败：端口占用")
                return 1

            rc = ctl.run_autostart_task(state_dir, failing_start)
            self.assertEqual(rc, 1)
            text = (state_dir / "logs" / "autostart-run.log").read_text(encoding="utf-8")
            self.assertIn("启动失败：端口占用", text)
            self.assertIn("autostart-run exit=1", text)


class CliSurfaceTests(unittest.TestCase):
    def test_help_lists_all_unified_commands(self) -> None:
        proc = _run_cli(["--help"])
        self.assertEqual(proc.returncode, 0)
        for command in (
            "setup",
            "start",
            "stop",
            "restart",
            "status",
            "list",
            "approve",
            "deny",
            "verify",
            "logs",
            "rotate-token",
            "autostart",
        ):
            self.assertIn(command, proc.stdout)

    def test_default_config_paths_are_the_daily_ones(self) -> None:
        self.assertEqual(ctl.DEFAULT_CONFIG, ROOT / "config" / "local.d1-proxy.json")
        self.assertEqual(ctl.EXAMPLE_CONFIG, ROOT / "config" / "gateway-d1-proxy.example.json")
        self.assertEqual(ctl.DEFAULT_STATE_DIR, ROOT / "var" / "mcpctl")


if __name__ == "__main__":
    unittest.main()
