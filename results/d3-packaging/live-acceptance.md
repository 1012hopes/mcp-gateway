# D3 真实环境验收：旧令牌跨 stop/start 与 restart 继续可用

- 时间：2026-12-31 21:25（UTC+8）
- 环境：仓库根目录 `E:\mcp-gateway`，真实端口 `8765`，真实配置 `config/local.d1-proxy.json`，真实令牌文件 `.d1-probe-token`
- 方式：停止前读取旧令牌并仅在内存中持有（模拟豆包旧连接器不重建、不换 Header），随后依次执行 `mcpctl stop` → `mcpctl start` → 读 `hello.txt` → `mcpctl restart` → 再读 `hello.txt`。令牌值未写入日志或回报。
- 结果：**PASS（14/14 检查通过）**

## 步骤与实测结果

| 步骤 | 结果 |
|---|---|
| `mcpctl stop` | rc=0；停止旧方式代理 PID 38120，端口 `127.0.0.1:8765` 已释放，令牌文件未改动 |
| `mcpctl start` | rc=0；PID 34492（listener 1104）；沿用已有持久令牌，权限已收紧（仅当前用户，1 条 ACE） |
| 第一次读取（旧令牌） | `fs.read_text_file {"path":"hello.txt"}` 成功，`is_error=False`，内容：`D1.1 豆包真实读文件测试成功。` |
| `mcpctl restart` | rc=0；停止 PID 34492/1104，启动 PID 12960（listener 32664）；令牌仍沿用、未变更 |
| 第二次读取（同一旧令牌） | `fs.read_text_file {"path":"hello.txt"}` 成功，`is_error=False`，内容：`D1.1 豆包真实读文件测试成功。` |
| `mcpctl status` | rc=0；运行中（mcpctl 托管），健康检查通过，治理模式 enforce，R1/R2/R3/R5=on，待审批 0 条，令牌文件 mtime 保持 `2026-12-31T19:20:37+08:00`，权限已收紧 |
| `mcpctl verify` | rc=0；审批链 `records=11` 通过，最新代理轨迹 `proxy-20261231T132549Z-7f58fa22.jsonl records=1` 通过 |

## 令牌与安全

- 令牌长度 43，stop 前读取；stop 后、start 后、restart 后令牌文件内容均与旧值一致（`unchanged=True`），mtime 未变化。
- 日志中不含令牌值（`token_in_live_log=False`）。
- 最终服务状态：运行中（mcpctl 托管），真实 `8765` 已切换为 D3 入口。

## 证据

- `live-acceptance.log`：本次真实验收的完整原始输出（命令、退出码、MCP 读取内容、status、verify、14 项检查）。
