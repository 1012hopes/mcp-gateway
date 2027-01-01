# D7 开源分发自测证据（摘要）

- 时间：2027-01-01T13:51:29+08:00
- 分发名（待确认）：`mcp-gateway-cli`；入口命令：`mcp-gateway`；版本：`0.1.0`
- 结果：65 项通过 / 0 项失败
- 发布状态：**未发布**（PyPI / MCP 注册表 / 任何目录均未执行，等待确认）

## 包名占用（PyPI）

见 `raw/pypi-name-check.json`：`mcp-gateway` 已被占用；候选可用名见该文件。

## 证据文件

- `raw/pypi-name-check.json`：PyPI 包名查询原始结果
- `raw/build.log`、`raw/build.json`：本地构建 wheel/sdist 与 wheel 内容校验
- `raw/01-setup-first.log`、`raw/first-setup.json`：干净环境首次 setup（uvx wheel）
- `raw/02-setup-second.log`、`raw/idempotency.json`：重复 setup 的幂等与备份证明
- `raw/client-flows.json`、`raw/approve-*.log`：按写入配置连网关读文件、写审批、删除拒绝
- `raw/real-codex.json`：真实 Codex CLI app-server 读取向导写入的 config.toml 完成同样流程
- `raw/README-screenshot.json`、`screenshots/console-quickstart.png`：README 截图
- `raw/03-uninstall.log`、`raw/uninstall.json`：卸载撤配置并停服务
- `raw/secret-scan.json`：令牌未落盘扫描

逐项 PASS/FAIL 与原始输出见 `raw/*.log` 与 `summary.json`。
