# D3 打包层自测报告（results/d3-packaging）

- 生成时间: 2026-12-31T20:59:17+08:00
- 隔离端口: 8782（真实 8765 未被触碰）
- 隔离目录: `var/d3-selftest`（已清理）
- 总体结果: **PASS**

## 场景汇总

| 场景 | 说明 | 结果 | 检查数 | 证据 |
|---|---|---|---|---|
| `s0-config-wizard` | 配置向导：首次交互生成，示例配置一致，已有配置不覆盖 | PASS | 6/6 | `s0-config-wizard-raw.log`, `s0-config-wizard-result.json` |
| `s1-first-start-persistent-token` | 首次启动：生成持久令牌并收紧权限，同令牌首次调用成功 | PASS | 10/10 | `s1-first-start-persistent-token-raw.log`, `s1-first-start-persistent-token-result.json` |
| `s2-start-idempotent` | start 幂等：已运行不重复起 | PASS | 5/5 | `s2-start-idempotent-raw.log`, `s2-start-idempotent-result.json` |
| `s3-two-restarts-same-token` | 重启两次令牌不变：同令牌同连接器继续调用成功；stop 后端口释放 | PASS | 13/13 | `s3-two-restarts-same-token-raw.log`, `s3-two-restarts-same-token-result.json` |
| `s4-status-complete` | status 一屏完整：运行/模式/规则命中/待审批/允许目录/轨迹校验 | PASS | 17/17 | `s4-status-complete-raw.log`, `s4-status-complete-result.json` |
| `s5-port-conflict-diagnosis` | 端口占用：可读诊断，不启动新实例、不改令牌 | PASS | 6/6 | `s5-port-conflict-diagnosis-raw.log`, `s5-port-conflict-diagnosis-result.json` |
| `s6-approval-cli-verify-logs` | 统一入口审批：list/status/approve/deny/verify/logs 全链路 | PASS | 17/17 | `s6-approval-cli-verify-logs-raw.log`, `s6-approval-cli-verify-logs-result.json` |
| `s7-rotate-token-rejects-old` | 令牌轮换：旧令牌被拒 401、新令牌可用、打印豆包连接器重建提醒且不泄露令牌 | PASS | 11/11 | `s7-rotate-token-rejects-old-raw.log`, `s7-rotate-token-rejects-old-result.json` |
| `s8-autostart-opt-in-and-failure-log` | 开机自启默认关闭（未注册），自启失败有日志可查 | PASS | 9/9 | `s8-autostart-opt-in-and-failure-log-raw.log`, `s8-autostart-opt-in-and-failure-log-result.json` |
| `s9-token-non-leak-scan` | 令牌值不进入日志、轨迹、状态与回报证据 | PASS | 3/3 | `s9-token-non-leak-scan-raw.log`, `s9-token-non-leak-scan-result.json` |

## 关键结论（令牌持久自测）

| 项目 | 结果 |
|---|---|
| 配置向导 / 示例配置一致 / 已有配置不覆盖 | PASS |
| 首次启动生成持久令牌并收紧权限 | PASS |
| 同令牌 MCP 调用（模拟豆包连接器同 URL+Header） | PASS |
| start 幂等（同 PID / 同 listener） | PASS |
| 重启两次令牌不变、连接器无需重建 | PASS |
| stop 后端口释放 | PASS |
| 轮换后旧令牌 401 被拒、新令牌可用 | PASS |
| 轮换打印豆包连接器重建提醒且不泄露令牌值 | PASS |
| 开机自启默认未注册 / 失败日志可查 | PASS |

## 证据文件索引

- `summary.md` / `summary.json`：本报告
- `selftest-run.log`：自测脚本完整原始输出
- `status-output.txt`：运行中 `status` 原始输出（一屏）
- `status-with-pending.txt`：有 1 条待审批时的 `status` 原始输出
- `status-final.txt`：审批/拒绝/校验后 `status` 原始输出
- `rotate-token-output.txt`：令牌轮换命令原始输出（含豆包连接器重建提醒，令牌值已脱敏）
- `runtime-state.snapshot.json`：运行状态文件快照（不含令牌值）
- `server-stdout.log` / `server-stderr.log`：隔离代理服务器原始日志副本
- `s0`..`s9` 的 `-raw.log` 与 `-result.json`：每个场景的命令原始输出与逐项检查

## 未覆盖 / 边界

- Windows 任务计划程序真实注册/注销未在本机执行（按需求默认不自动开启，只在单元测试中用 mock 验证命令组装与失败日志）；`autostart status` 只读确认当前未注册。
- 自测只使用隔离端口与临时令牌/配置/轨迹目录，真实 `8765` 与真实 `.d1-probe-token` 未改动。

