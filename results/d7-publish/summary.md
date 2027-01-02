# D7 发布证据（2027-01-02）

## 1. PyPI

- 包名：`mcp-gateway-cli`，版本：`0.1.0`
- 页面：https://pypi.org/project/mcp-gateway-cli/0.1.0/
- 上传：`uv publish --publish-url https://upload.pypi.org/legacy/`（令牌只从环境变量 `UV_PUBLISH_TOKEN` 读取，未回显、未写入任何文件）
- 索引可见后核对（`raw/pypi-release.json`）：

| 文件 | 大小 | sha256 |
| --- | --- | --- |
| `mcp_gateway_cli-0.1.0-py3-none-any.whl` | 308137 | `37674d12797672e8d8e1eab60c20248aa45602cd103c811db896eaac76b0d283` |
| `mcp_gateway_cli-0.1.0.tar.gz` | 308878 | `ef22cad9d4a8fc8904413c200f949da1c100985d44529e8a843bfd6381f0d4bd` |

- 与本地 `dist/` 构建产物 sha256 一致；`raw/smoke-summary.json`：干净环境（隔离 HOME/APPDATA/MCP_GATEWAY_HOME、全新 uv 缓存、官方 PyPI 索引、隔离端口 18865/18866）用 `uvx --from mcp-gateway-cli` 从 PyPI 安装并冒烟，21/21 项通过：
  - `mcp-gateway --version` → `mcp-gateway 0.1.0 (gateway 0.11.0)`
  - `uvx --from mcp-gateway-cli mcp-gateway setup` → 自检 `[OK] unauthenticated_401`、`[OK] mcp_tools_list: 18 tools`、`[OK] read_file_roundtrip`，`自检结果: 全部通过`
  - `uvx --from mcp-gateway-cli mcp-gateway start` → 幂等提示「MCP Gateway 已在运行（幂等：不重复启动）」
  - `status` 可用；`mcp-gateway-cli` 别名入口 `start` 可用；`uninstall --yes` 后 18865/18866 端口关闭
  - 令牌值未出现在输出与任何证据文件
- 原始日志：`raw/00-uvx-version.log` … `raw/05-uvx-uninstall.log`

## 2. GitHub Release

- Tag：`v0.1.0`（指向 `ea5c3d95931cb62dc042c3c858f866d929452325`）
- Release：https://github.com/1012hopes/mcp-gateway/releases/tag/v0.1.0
- 附件：`mcp_gateway_cli-0.1.0-py3-none-any.whl`（308137）、`mcp_gateway_cli-0.1.0.tar.gz`（308878）、`SHA256SUMS.txt`（202）
- Release notes 含能力边界（治理危险动作与审计、不检测恶意意图、仅回环单机、上游固定 filesystem server 2.6.0、alpha）与兼容矩阵
- 仓库 About 改为 D7 定位，homepage 指向 README，topics 增加 `governance` / `approvals` / `audit` / `mcp-gateway` / `model-context-protocol` / `python` / `uv` / `windows` / `security`
- CI：push run `53122626279` 成功（commit `ea5c3d9`）；本次文档提交后的 CI 结果见后续 `gh run list`

## 3. 官方 MCP Registry（未发布成功，所有权校验被拒）

- 工具：`mcp-publisher` v1.8.70（官方 release 资产，sha256 与官方 checksums 一致）
- `mcp-publisher login github` 成功（GitHub 设备授权，账号 1012hopes）
- `mcp-publisher validate server.json --offline` 首次失败：`description` 长度 129 超过 schema `maxLength: 100`；把 `server.json` 的 description 缩短为 97 字符后通过（默认 validate 通过）
- `validate --online` 与 `publish` 均被所有权校验拒绝，原文见 `raw/registry-validate.txt` 与 `raw/registry-publish.txt`：

```
Error: publish failed: server returned status 400: Failed to publish server
  packages[0]: PyPI package 'mcp-gateway-cli' ownership validation failed. The server name 'io.github.1012hopes/mcp-gateway' must appear as 'mcp-name: io.github.1012hopes/mcp-gateway' in the package README
   registry validation failed for package 0 (mcp-gateway-cli): PyPI package 'mcp-gateway-cli' ownership validation failed. The server name 'io.github.1012hopes/mcp-gateway' must appear as 'mcp-name: io.github.1012hopes/mcp-gateway' in the package README
```

- 原因：PyPI 0.1.0 的包描述（由构建时的 README.md 生成）不含 `mcp-name: io.github.1012hopes/mcp-gateway`；PyPI 同版本元数据不可修改，需发布新版本（如 0.1.1，README 加该字符串、`server.json` version 同步）后才能重试
- 未伪造 stdio 入口：`server.json` 仍为 `transport.type: streamable-http` + `http://127.0.0.1:8765/mcp`
- 未创建任何目录提交
