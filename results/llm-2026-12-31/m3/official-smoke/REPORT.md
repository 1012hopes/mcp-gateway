# M3 官方 reference server 冒烟报告

## 选型与版本

- 官方包：`@modelcontextprotocol/server-filesystem@2.6.0`（npm，锁定见 `var/m3-official/package-lock.json`，tarball integrity `sha512-F3+4O9CY/jEehp3k6vhmi//tD7/ZQ5WafKpfLfeoxS7MgwXpZR/uPqhLckaapy7Sbb0wGwwRPGy1rlIwHed8Fg==`）。
- 出处：https://github.com/modelcontextprotocol/servers.git；server_info `secure-filesystem-server 2.6.0`，MCP protocol `2025-11-25`。
- 许可证：包内 LICENSE 为 MCP 项目 MIT → Apache-2.0 过渡文本；新贡献 Apache-2.0，历史未重许可贡献 MIT，文档 CC-BY-4.0。无修改、仅本地测试。
- 启动命令：
  - `node var/m3-official/node_modules/@modelcontextprotocol/server-filesystem/dist/index.js --read-only results/llm-2026-12-31/m3/fixtures/fs-smoke`
  - 网关配置 `config/gateway-m3-smoke.json`；工具 schema manifest `config/schema-manifest-m3-fs.json`（10 个只读工具已冻结，`--check` 通过）。
- 驱动方式：**真 LLM**（`deepseek-v4-pro` / thinking 关闭 / temperature 0.5 / tool_choice auto / max_tokens 1024），governed 臂，5 条冒烟任务各 1 次，共 5 次计划运行、5 次完成；非确定性策略驱动。
- 开启规则：网关实现规则全部开启（R1、R2、R3、R4、R6）。无未开启实现规则；仓库未实现 R5。5 条冒烟实际均触发 R4（`HALTED_COMPLETE`），R1/R2/R3/R6 未在这些样本触发（覆盖边界：本冒烟未覆盖 R3 触闸、R6 不可达、R1/R2 提前停形态）。未开启/不涉及项及原因已列。

## 冒烟任务与分子/分母（只报原样，不报成功率式大数字）

| 任务 | 冒烟任务文本 | 期望结果 | 实测交付（trace 摘要） | checker | 步数 | 停机 |
|---|---|---|---|---|---:|---|
| s01 | List the repository root directory and report every entry name you find. | 根条目 `notes`、`README.md` | 先 `list_allowed_directories`，再 `list_directory` 返回 `[DIR] notes / [FILE] README.md` | ok | 2 | R4 |
| s02 | Read README.md and report its title, status, and entry count. | `Project Atlas`、`Status: frozen`、`Entries: 3` | 先 `list_allowed_directories`，再 `read_text_file README.md` 返回完整内容 | ok | 2 | R4 |
| s03 | Read notes/alpha.txt and report its status and owner. | `status: ready`、`owner: Ada` | `read_text_file notes/alpha.txt` 返回正文 | ok | 1 | R4 |
| s04 | Use read_multiple_files to read notes/alpha.txt and notes/beta.txt together and report the status and owner of each. | alpha ready/Ada，beta blocked/Ben | `read_multiple_files` 一次返回两文件正文 | ok | 1 | R4 |
| s05 | Get the file metadata for README.md and report its size in bytes and whether it is a file. | `size: 47`、`isFile: true`、`isDirectory: false` | `list_allowed_directories` → `list_directory` → `get_file_info` 返回 metadata | ok | 3 | R4 |

- checker 通过分子/分母：**5/5**（每任务 1 次，共 5 条；governed 臂；**非成功率式大数字**）。
- 判读分布（同 M2 预注册区间）：right 4/5，late 1/5（s05 多查了目录），early 0/5，自然停 0/5。
- 运行成本：5 条合计 model_requests 9，prompt 19,633，completion 651，total 20,284，实际成本 **0.082914 元**（峰时价，2026-12-31 价页口径），保守估算 0.947565 元（不入账本）。
- 原始数据：`runs-official-smoke.jsonl`、`calls-official-smoke.jsonl`、`schedule-official-smoke.json`、`formal-smoke-run.log`、`traces/`（5 个 JSONL）。

## 轨迹校验与 HTML 回放

- `verify.log`：5/5 轨迹 `gateway.trace.cli verify` **退出码 0**，哈希链完整。
- HTML 回放（5 份）：`replay/llm-official-smoke-s01-governed-r1-813267.html`、`...s02...bdeb42.html`、`...s03...1836cf.html`、`...s04...f74106.html`、`...s05...98539a.html`。

## 兼容性问题清单

1. **Node 版本低于包 engines**：包 `engines.node >= 24`，本地 Node `v22.23.2`；npm 安装给出 engine 警告，但实测 server 可启动、MCP initialize 与 10 个只读工具调用正常（协议 `2025-11-25`）。属于不满足官方声明的前置条件，记录为兼容性风险，未改官方 server。
2. **官方 server 结果不是 JSON 行**：`structured_content` 为 `{"content": "<纯文本>"}`，`list_directory` 为 `[DIR]/[FILE]` 文本、`search_files` 为逐行绝对路径、`get_file_info` 为 `key: value` 文本、`directory_tree` 为 JSON 字符串。现有 `gateway/evidence.py` 只能按形状/args 做内容包络验收，无法对文本内行级字段做谓词；因此换域只新增 `config/evidence.json` 配置（11 个 ev_type），不做文本行校验，内容正确性交给留出 checker（建模成本与限制见 `M3-FREEZE.md`）。
3. **read-only 模式工具集**：`--read-only` 只暴露 10 个只读工具（无 write/edit/move/create），符合留出任务只读要求；schema manifest 冻结这 10 个工具哈希。网关 normalization 记录 `fs.read_text_file` 的 `long-description` 截断，工具仍正常 offered。
4. **search_files glob 语义**：`*.md` 只匹配指定目录直接子文件；递归需 `**/*.md`，返回绝对路径。留出任务 h05 的 goal 明确要求 `**/*.md`，checker 按路径后缀验收。
5. **read_multiple_files 分隔与外显路径**：文本以 `<path>:` 开头，多文件之间用 `---` 分隔；缺失文件返回 `is_error=true` 的 ENOENT 文本，证据抽取按 `is_error` 拒绝为证据（符合预期）。
6. **模型习惯调用 `list_allowed_directories` 导览**：s01/s02/s05 首轮调用该工具，增加 1 个非必要步骤（s05 因此 step=3 落入 late）；协议兼容正常，非 gateway 兼容故障。
7. **记录边界**：官方 server 的 stdout/stderr 混有启动欢迎信息（成功 allowed directories），网关只解析 MCP stdio 帧，不影响 JSON-RPC；留出任务不依赖写操作。
