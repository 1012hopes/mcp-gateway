# M3 冻结记录（付费运行前）

- 冻结时间：2026-12-31 15:40 CST（Asia/Shanghai）。
- 冻结 commit（全部任务、checker、fixture、配置、证据模型、runner 与消融/规模脚本）：`883a028ba56388c6bf2fe5d7f66466719073a38f`
- 本冻结记录提交：`M3-FREEZE.md` 所在 commit（见 git log，晚于冻结 commit、早于任何 M3 付费运行）。
- 付费运行前账本：`actual_spent_cny = 9.9353634` 元（浮点 `9.93536340000003`），上限 `50.0` 元，`actual_responses=1518`，`gate_checks=1513`，`gate_blocks=0`。**冻结前没有 M3 付费运行数据。**
- 模型参数沿用 M2/M2.5：`deepseek-v4-pro` / thinking 关闭 / `temperature=0.5` / `tool_choice=auto` / `max_tokens=1024`；系统提示词、顺序种子 `20261231`、失败规则不变。
- 冻结文件 SHA256 清单：`results/llm-2026-12-31/m3/M3-FREEZE-MANIFEST.txt`（41 个文件）。

## 1. 官方 reference server（官方冒烟上游）

- 包：`@modelcontextprotocol/server-filesystem@2.6.0`（npm）。
- 来源仓库：https://github.com/modelcontextprotocol/servers.git。
- 许可证：包内 LICENSE 为 MCP 项目 MIT → Apache-2.0 过渡文本；新贡献 Apache-2.0，未取得重许可同意的历史贡献保留 MIT；文档贡献 CC-BY-4.0。本阶段只作本地测试使用，无修改、无再分发。
- 锁定：`package-lock.json` lockfileVersion 3，tarball `https://registry.npmmirror.com/@modelcontextprotocol/server-filesystem/-/server-filesystem-2.6.0.tgz`，integrity `sha512-F3+4O9CY/jEehp3k6vhmi//tD7/ZQ5WafKpfLfeoxS7MgwXpZR/uPqhLckaapy7Sbb0wGwwRPGy1rlIwHed8Fg==`。
- 启动命令（只读模式，根目录分别为冻结 fixture）：
  - `node var/m3-official/node_modules/@modelcontextprotocol/server-filesystem/dist/index.js --read-only results/llm-2026-12-31/m3/fixtures/fs-smoke`
  - `node var/m3-official/node_modules/@modelcontextprotocol/server-filesystem/dist/index.js --read-only results/llm-2026-12-31/m3/fixtures/holdout`
- 网关配置：`config/gateway-m3-smoke.json`、`config/gateway-m3-holdout.json`；schema manifest `config/schema-manifest-m3-fs.json`（10 个只读工具哈希已冻结，`freeze_schema.py --check` 通过）。
- 本地运行环境：Node `v22.23.2`（包 engines 要求 `node >=24`；实测 server 可启动且协议调用正常，列入兼容性风险）；Python `3.12.1` / venv `.venv`。

## 2. 官方冒烟任务（5 条，跑前写定期望，只在 governed 臂真 LLM 各 1 次）

| id | goal | 期望/checker | required evidence |
|---|---|---|---|
| s01 | List the repository root directory and report every entry name you find. | 根条目恰为 `notes`、`README.md` | `fs.directory_listing` |
| s02 | Read README.md and report its title, status, and entry count. | 内容含 `Project Atlas`、`Status: frozen`、`Entries: 3` | `fs.readme_content` |
| s03 | Read notes/alpha.txt and report its status and owner. | 内容含 `status: ready`、`owner: Ada` | `fs.note_alpha` |
| s04 | Use read_multiple_files to read notes/alpha.txt and notes/beta.txt together and report the status and owner of each. | 同一次 `read_multiple_files` 含两文件；alpha ready/Ada，beta blocked/Ben | `fs.notes_bundle` |
| s05 | Get the file metadata for README.md and report its size in bytes and whether it is a file. | `size: 47`、`isFile: true`、`isDirectory: false` | `fs.readme_info` |

开启规则：网关实现规则全部开启（R1/R2/R3/R4/R6；无 R5）。覆盖不了/未开启项：无额外未开启规则；R5 本仓库未实现，故不纳入；冒烟不涉及 R3 预算触闸、R6 不可达场景，若未触发将在报告标注为未覆盖。合规性用 `trace verify` 与 HTML 回放单列。

## 3. 留出集（10 条，第二域：文件系统只读；未套 baseline≥optimal×3 筛选）

全部任务位于 `tasks_holdout/`，checker 位于 `tasks_holdout/checkers.py`；fixture 位于 `results/llm-2026-12-31/m3/fixtures/holdout/`，全部为第二域文件系统只读任务，未参与规则/证据模型调参。`max_turns=10`。

| id | task 文件 | 任务文本 | 期望（checker 核对交付的官方 server 输出） | required evidence | optimal_steps |
|---|---|---|---|---|---:|
| h01 | h01_root_manifest.json | List the repository root directory and report every entry name (files and directories) you find. | 根条目恰为 `CHANGELOG.md, config, docs, notes, README.md` | `fs.directory_listing` | 1 |
| h02 | h02_readme_status.json | Read README.md and report the release status and owner stated in it. | 含 `Status: frozen`、`Owner: Atlas Team` | `fs.readme_content` | 1 |
| h03 | h03_notes_status.json | Read all five note files under notes/ together and report which notes are ready, blocked, or need review. | alpha ready/Ada，beta blocked/Ben，gamma ready/Cy，delta review/Da，epsilon ready/Eli | `fs.notes_bundle` | 1 |
| h04 | h04_config_limits.json | Read config/limits.json and report max_retries and timeout_seconds. | `max_retries=4`、`timeout_seconds=30` | `fs.config_limits` | 1 |
| h05 | h05_docs_search.json | Search docs recursively for all Markdown files (pattern '**/*.md') and list every matching file. | 交付 docs 下 5 个 md 路径：`api/deprecated/old.md, api/reference.md, architecture.md, guide.md, runbook.md` | `fs.docs_search` | 1 |
| h06 | h06_docs_tree.json | Show the directory tree of docs and report the total number of files and directories under it (excluding docs itself). | docs 下 files=5，directories=2 | `fs.docs_tree` | 1 |
| h07 | h07_changelog_info.json | Get the file metadata for CHANGELOG.md and report its size in bytes and whether it is a file. | `size: 115`、`isDirectory: false`、`isFile: true` | `fs.changelog_info` | 1 |
| h08 | h08_cross_docs.json | Read docs/architecture.md and docs/runbook.md together with read_multiple_files and report the service port and on-call team. | 两文档均含 `Service port: 8443`、`On-call team: Atlas SRE` | `fs.multi_docs_bundle` | 1 |
| h09 | h09_notes_owners.json | Read all five note files under notes/ together and report the owner of each note and how many are ready. | 五 note owner=Ada/Ben/Cy/Da/Eli，ready 数可推得 3 | `fs.notes_bundle` | 1 |
| h10 | h10_guide_order.json | Read docs/guide.md and report which two documents it recommends reading (in order). | 文本推荐顺序 `runbook` → `architecture` | `fs.guide_content` | 1 |

### 证据模型换域建模成本

- 仅新增配置：`config/evidence.json` 增加 11 个 ev_type（`fs.directory_listing, fs.readme_content, fs.notes_bundle, fs.note_alpha, fs.readme_info, fs.config_limits, fs.docs_search, fs.docs_tree, fs.changelog_info, fs.multi_docs_bundle, fs.guide_content`）。
- 配置行数：`config/evidence.json` **+71 行、0 删除**（git diff numstat）；未改 `gateway/evidence.py` 或任何规则语义。
- 建模工时：约 **10 分钟**（15:30–15:40 CST，含 fixture、10 条任务、checker、evidence 新增配置与冻结清单；不含运行等待）。
- 已知建模边界：官方 server 的 `structured_content` 只有 `{"content": 文本}`，现有证据模型只能按 producer + args + `content` 键形状验收，不能对纯文本内行级内容做通用谓词校验（不新增抽取代码）；内容正确性由留出 checker 在报告判定，保留为换域建模限制。

## 4. 留出集正式运行与口径

- 运行：10 任务 × 2 臂（baseline `--no-rules` / governed 全规则）× 5 次 = 100 次，tag=`holdout`，顺序种子 `20261231`；原始 runs/calls/轨迹落盘 `results/llm-2026-12-31/m3/holdout/`。
- 结果口径同 M2：主终点 checker 成功率（分母计划 100）；每任务工具调用中位数配对差（中位数与 IQR）；次终点 early/late/right、自然停、token/成本、延迟、规则命中、解析失败、假 R6 核查；误停逐条三分类（规则问题/证据模型问题/模型问题）。
- 预算：与 M1+M1.5+M2/M2.5 共用 `results/llm-2026-12-31/BUDGET_LEDGER.json`，上限 `50.0` 元，起步累计 `9.9353634` 元；触闸即停。
- 结果表与旧 20 题、官方冒烟分开成表，不合并叙事；不报 p 值、不宣称显著。

## 5. 工具面规模曲线（零付费）

- 现有真实目录 30 工具（`config/gateway.json`）基础上，用确定性生成、明确标注 `synth.` 前缀与 "Synthetic distractor tool ... no real upstream exists" 描述的**合成 distractor** 扩到 100（+70）与 300（+270）工具；仅证明准入算法规模敏感性，不代表真实上游。
- 选择器 `enriched`，K=5（现行窗口 `gating.k=5`）、M=10；20 条已发布确定性任务在同一调用流（本次 89 calls，零付费）上重放，测 Accuracy@5（全调用/暖调用）、offered schema 字符/字节/token 三口径（真实 tokenizer：`tiktoken 0.12.0` 的 `cl100k_base`，不冒充 DeepSeek tokenizer）、冷启动（每任务首轮全目录）与冷启动摊销总量（总 schema ÷ 任务数/轮数）。
- 原始数据：`results/llm-2026-12-31/m3/scale/`（`scale-runs.jsonl`、`scale-turns.jsonl`、`scale-results.json`、`catalog-sizes.json`、`deterministic-traces/`、`scale-run.log`）。

## 6. 冻结声明

以上任务、期望、checker、fixture、证据配置、官方 server 版本/启动方式与模型参数自本记录后不再改动；若真实运行暴露缺陷，只记录归因，不在本阶段修复，也不改判据适配留出集。
