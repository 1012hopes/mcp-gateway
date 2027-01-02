# D7 0.1.1 发布证据（2027-01-02）

`0.1.1` 是 `0.1.0` 的功能等价元数据补丁：补齐官方 MCP Registry 要求的 PyPI 所有权标记 `mcp-name: io.github.1012hopes/mcp-gateway`，去掉“分发名暂定”措辞，加 PyPI 徽章，`server.json` 版本同步为 `0.1.1`。`0.1.0` 的发布证据保留在 `results/d7-publish/summary.md`。

## 1. 代码、测试与 CI

- 改动：`README.md`（标题后 `<!-- mcp-name: io.github.1012hopes/mcp-gateway -->`、PyPI 徽章、分发名正式措辞）、`gateway/__init__.py`（`__version__ = "0.1.1"`）、`server.json`（两处 version `0.1.1`，description 97 字符）、`pyproject.toml`（分发名注释 confirmed）、`tests/test_d7_distribution.py`（版本断言读 `gateway.__version__`）
- 本地全量测试：`Ran 893 tests in 346.903s — OK (skipped=3)`（日志 `var/d7-publish-011/unittest.log`，gitignored）
- 提交：`360ae17dddfa65a4f41d48bab9a00b6203633cc2`（`D7: bump to 0.1.1 with mcp-name marker, PyPI badge and finalized distribution name`）
- CI：run `53296229719` success（https://github.com/1012hopes/mcp-gateway/actions/runs/53296229719）

## 2. PyPI

- 包名：`mcp-gateway-cli`，版本：`0.1.1`
- 页面：https://pypi.org/project/mcp-gateway-cli/0.1.1/
- 上传：`uv publish --publish-url https://upload.pypi.org/legacy/ dist/mcp_gateway_cli-0.1.1-py3-none-any.whl dist/mcp_gateway_cli-0.1.1.tar.gz`（令牌只从用户环境变量 `UV_PUBLISH_TOKEN` 读入进程，未回显、未写入任何文件）
- 索引可见后核对（`raw/pypi-release.json`，2027-01-02T20:23:09+08:00）：`version=0.1.1`、`releases=[0.1.0, 0.1.1]`、`description_has_mcp_name=true`、`description_has_provisional_wording=false`

| 文件 | 大小 | sha256 | 上传时间（UTC） |
| --- | --- | --- | --- |
| `mcp_gateway_cli-0.1.1-py3-none-any.whl` | 308189 | `7a00016c5a568c429b591a97778842d7e580fa8cacc306aaa0c7052e401f0af8` | 2027-01-02T12:19:48Z |
| `mcp_gateway_cli-0.1.1.tar.gz` | 308967 | `81f4329b67edeff18d9d772a9039d0b545c992d8f1a76532705f3be146dd235e` | 2027-01-02T12:19:52Z |

- 与本地 `dist/` 产物 sha256 一致；`raw/smoke-summary.json`：干净环境（隔离 HOME/APPDATA/LOCALAPPDATA/MCP_GATEWAY_HOME、全新 uv 缓存、`UV_DEFAULT_INDEX=https://pypi.org/simple`、隔离端口 18865/18866）用 `uvx --from mcp-gateway-cli` 从 PyPI 安装并冒烟，21/21 项通过（20:23:22–20:27:54 +08:00）：
  - `mcp-gateway --version` → `mcp-gateway 0.1.1 (gateway 0.11.0)`
  - `uvx --from mcp-gateway-cli mcp-gateway setup` → 自检全部通过（未鉴权 401、MCP 工具目录 18 tools、经网关读探针文件并比对）；写入 Codex / Cursor / Claude 三个客户端条目；令牌文件创建且未打印
  - `uvx --from mcp-gateway-cli mcp-gateway start` → 幂等提示已在运行
  - `status` 可用；`mcp-gateway-cli` 别名入口 `start` 可用；`uninstall --yes` 后 18865/18866 端口关闭
  - 首次运行时 PyPI 索引仍在传播，uvx 解析到 `0.1.0`，仅 `version_is_0_1_1` 失败（20/21）；索引确认 `0.1.1` 后整轮重跑 21/21，已覆盖该次结果
- 原始日志：`raw/00-uvx-version.log` … `raw/05-uvx-uninstall.log`

## 3. GitHub Release

- Tag：`v0.1.1`（指向 `360ae17dddfa65a4f41d48bab9a00b6203633cc2`）
- Release：https://github.com/1012hopes/mcp-gateway/releases/tag/v0.1.1
- 附件：`mcp_gateway_cli-0.1.1-py3-none-any.whl`（308189）、`mcp_gateway_cli-0.1.1.tar.gz`（308967）、`SHA256SUMS.txt`（202）；`gh release view` 确认非草稿、非 prerelease、上传 digest 与本地 sha256 一致
- Release notes 含 0.1.1 改动、安装与快速开始、能力边界与兼容矩阵（与当前 README 一致）、测试/CI/冒烟证据
- 仓库 About / topics 在 0.1.0 阶段已更新，本阶段未改仓库设置

## 4. 官方 MCP Registry（0.1.1 发布成功）

- 工具：`mcp-publisher` v1.8.70（官方 release 资产，sha256 与官方 checksums 一致）；在云主机直连 `registry.modelcontextprotocol.io` 与 `github.com` 执行（本机直连 github.com 会被重置）
- `login github`（GitHub 设备授权，账号 1012hopes）成功；registry token 有效期约 5 分钟（JWT `nbf`/`iat` 到 `exp` 为 300 秒）
- 首次 `validate --online` 因等待授权回复超时遇到 `Error: validation failed: registry token expired. Run 'mcp-publisher login' again immediately before publishing`；重新登录后立即执行：
  - `mcp-publisher validate server.json --online` → 退出码 0：

```
Validating against https://registry.modelcontextprotocol.io...
✅ server.json is valid
```

  - `mcp-publisher publish server.json` → 退出码 0（`raw/registry-publish.txt`）：

```
Publishing io.github.1012hopes/mcp-gateway@0.1.1 to https://registry.modelcontextprotocol.io...
1. [inconclusive] repository.url (online)
   Repository check deferred. Retry later.
   Reference: probe-busy

✓ Successfully published
✓ Server io.github.1012hopes/mcp-gateway version 0.1.1
```

  说明：`repository.url` 在线检查返回 `inconclusive`（注册表侧 `probe-busy`，延后重试），不影响本次发布成功。
- 注册表查询核对（`raw/registry-get.json`，`GET https://registry.modelcontextprotocol.io/v0/servers?search=io.github.1012hopes/mcp-gateway`，HTTP 200，2027-01-02T20:46:46+08:00）：`count=1`，条目 `io.github.1012hopes/mcp-gateway` version `0.1.1`，`status=active`、`isLatest=true`、`publishedAt=2027-01-02T12:46:42.412274Z`；`packages[0]` 为 PyPI `mcp-gateway-cli@0.1.1`、`runtimeHint=uvx`、`transport.type=streamable-http`、`url=http://127.0.0.1:8765/mcp`、必填 `Authorization` 头（`isSecret: true`）
- 未伪造 stdio 入口：清单保持 `transport.type: streamable-http`；注册表接受了该形态，与 README 兼容矩阵中“豆包桌面端 / Codex 等均走 Streamable HTTP”一致
- 0.1.0 的拒绝记录保留在 `results/d7-publish/raw/registry-publish.txt`（所有权校验失败：PyPI README 缺 `mcp-name`）；0.1.1 补齐标记后通过，无需改动传输形态
