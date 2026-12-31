# M3 报告：官方 reference server 冒烟、留出集与工具面规模

> 三套结果分开列示，不合并叙事；旧确定性口径与真 LLM 口径分开。数字注明分子/分母与口径；不报 p 值、不宣称显著。账本单位人民币元。

## 1. 官方 reference server 冒烟（接入官方 reference server 验证）

- 选型：`@modelcontextprotocol/server-filesystem@2.6.0`（npm；来源 https://github.com/modelcontextprotocol/servers.git ；`secure-filesystem-server 2.6.0`，MCP protocol `2025-11-25`）。
- 许可证：包内 LICENSE 为 MCP 项目 MIT → Apache-2.0 过渡文本；新贡献 Apache-2.0，未重许可历史贡献 MIT，文档 CC-BY-4.0。只本地测试，无修改、无再分发。
- 启动：`node var/m3-official/node_modules/@modelcontextprotocol/server-filesystem/dist/index.js --read-only results/llm-2026-12-31/m3/fixtures/fs-smoke`；配置 `config/gateway-m3-smoke.json`；10 个只读工具哈希冻结于 `config/schema-manifest-m3-fs.json`，`--check` 通过。
- 驱动方式：真 LLM（`deepseek-v4-pro` / thinking 关闭 / temperature 0.5 / tool_choice auto / max_tokens 1024），governed 臂，5 个任务各 1 次；非确定性策略驱动。开启规则：R1、R2、R3、R4、R6（全部已实现规则；R5 未实现，未开启；本次实际仅触发 R4，其余规则未覆盖）。
- **冒烟结果（只报分子/分母原样，不报成功率式大数字）：checker 通过 5/5**（每个任务 1 次，共 5 条计划运行、5 条完成，0 失败/0 解析失败）。

| 任务 | 冒烟任务文本 | 期望结果 | checker（分子/分母） | 步数 | 停机规则 |
|---|---|---|---:|---:|---|
| s01 | List the repository root directory and report every entry name you find. | 根条目 `notes`、`README.md` | ok（1/1） | 2 | R4 |
| s02 | Read README.md and report its title, status, and entry count. | `Project Atlas`、`Status: frozen`、`Entries: 3` | ok（1/1） | 2 | R4 |
| s03 | Read notes/alpha.txt and report its status and owner. | `status: ready`、`owner: Ada` | ok（1/1） | 1 | R4 |
| s04 | Use read_multiple_files to read notes/alpha.txt and notes/beta.txt together and report the status and owner of each. | alpha ready/Ada，beta blocked/Ben | ok（1/1） | 1 | R4 |
| s05 | Get the file metadata for README.md and report its size in bytes and whether it is a file. | `size: 47`、`isFile: true`、`isDirectory: false` | ok（1/1） | 3 | R4 |

- 判读（同 M2 区间口径）：right 4/5，late 1/5（s05 先查目录），early 0/5，自然停 0/5。
- 轨迹校验：`results/llm-2026-12-31/m3/official-smoke/verify.log` 中 5/5 `gateway.trace.cli verify` 退出码 0；HTML 回放 5 份在 `official-smoke/replay/`（`llm-official-smoke-s01-governed-r1-813267.html` 等，5/5 存在）。
- 原始数据：`results/llm-2026-12-31/m3/official-smoke/`（`runs-official-smoke.jsonl` 5、`calls-official-smoke.jsonl` 9、`schedule-official-smoke.json`、`traces/` 5、`compatibility-probe.json`、`REPORT.md`）。
- 兼容性问题清单（详见 `official-smoke/REPORT.md`）：(1) 包 engines `node >=24`，本机 Node v22.23.2（npm EBADENGINE 警告但实测 server/协议/10 工具正常），属于兼容性风险；(2) `structured_content` 只有 `{"content":"<纯文本>"}`，证据模型只能按 producer+args+content 形状验收，无法做文本行级谓词，内容正确性交 checker；(3) `--read-only` 只暴露 10 个只读工具（无写/移动工具），read_text_file long-description 规范化截断记录在案；(4) `search_files` 的 `*.md` 只匹配直接子文件，递归须 `**/*.md`，返回绝对路径；(5) `read_multiple_files` 以 `path:` 分节、`---` 分隔，缺失文件返回 `is_error=true` ENOENT；(6) 模型习惯先调 `list_allowed_directories` 导致额外 1 步（s01/s02/s05），s05 落入 late。
- 冒烟成本（真 LLM，峰时实际价口径）：prompt 19,633，completion 651，total 20,284 tokens，model_requests 9；实际 **0.082914 元**（保守估算 0.947565 元不入账本）。

## 2. 留出集冻结与建模成本

- 冻结时间：**2026-12-31 15:40 CST**；冻结 commit：`883a028ba56388c6bf2fe5d7f66466719073a38f`；冻结记录 commit：`7ff4be6909ff63fe54e8437798bb1bf81bd5f690`（commit 时间 15:41:28 CST，早于冒烟/留出付费运行；holdout 首条运行 started_at 15:42:18 CST）。冻结清单 `M3-FREEZE-MANIFEST.txt` 41 个文件 SHA256，复算 41/41 unchanged；`M3-FREEZE.md` SHA256 `53f51d02cb1128bcc8f39ccd74ce7034274ef2ae49863e40bfb7ec6d13f63ede`，manifest SHA256 `3e7a4f9793fc0b55b564c3c0f5f29834bfcbcb4ed202313e7c809a8304c3b04e`。冻结前无 M3 付费数据（账本 9.9353634 元）。
- 任务集：10 条第二域（文件系统只读）任务，未套 `baseline≥optimal×3` 筛选；任务/checker/fixture/证据配置在付费前冻结，不参与调参；任务文本、期望、checker、required_evidence、optimal_steps、max_turns=10 见 `tasks_holdout/` 与 `M3-FREEZE.md`。汇总：h01 根目录清单、h02 README 状态、h03 五 notes 状态、h04 config limits、h05 docs 递归 Markdown 搜索、h06 docs 树统计、h07 CHANGELOG 元数据、h08 两文档跨文件、h09 五 notes owner/ready 数、h10 guide 推荐顺序；全部 required_evidence 非空。
- 建模成本：仅新增 `config/evidence.json` 11 个 ev_type（`fs.directory_listing, fs.readme_content, fs.notes_bundle, fs.note_alpha, fs.readme_info, fs.config_limits, fs.docs_search, fs.docs_tree, fs.changelog_info, fs.multi_docs_bundle, fs.guide_content`），**+71 行、0 删除**；未改 R1–R6 判停语义、checker、任务或提示词；工时约 10 分钟（15:30–15:40 CST，含 fixture/任务/checker/配置/冻结）。换域边界：`structured_content` 为纯文本，evidence 只能按工具/args/content 形状验收（无行级谓词），已知不能表达查全性。

## 3. 留出集正式结果（tag=holdout，真 LLM，分子/分母均基于计划 100 次）

- 完整性：计划 100（10 任务 × 2 臂 × 5 次），完成 **100/100**；baseline 50、governed 50；10 个任务每个重复 5 次；schedule 与 runs 对齐=true；unique run ids=100；trace 文件 100/100，链校验 100/100，`verify.log` 100/100 退出码 0；模型/参数不一致 0；解析失败 0；假 R6 0；R6 尝试检查 96/96 时缺失 evidence 的 producer 仍在 offered 中，R6 命中 0。
- 原始数据：`results/llm-2026-12-31/m3/holdout/`：`runs-holdout.jsonl`（100）、`calls-holdout.jsonl`（265）、`traces/`（100）、`summary-holdout.json/md`、`metrics.json`、`integrity-check.json`、`formal-holdout-run.log`、`verify.log`。顺序种子 20261231。

### 3.1 两臂主/次终点（真 LLM，分母各 50；100 次中两臂各 50）

| 指标 | baseline（--no-rules） | governed（全规则） |
|---|---:|---:|
| checker 通过 | **45/50** | **45/50** |
| 自然停 | 50/50 | 14/50 |
| 规则停机 | 0/50 | 36/50（R4 36，全部 `HALTED_COMPLETE`） |
| early 误停（预注册区间口径） | 5/50 | 5/50 |
| late | 18/50 | 14/50 |
| right | 27/50 | 31/50 |
| 失败分类 ok / checker_fail | 45 / 5 | 45 / 5 |
| 解析失败 | 0/50 | 0/50 |
| 步数中位数（IQR） | 2.0（1.0–3.0，IQR 2.0） | 2.0（1.0–3.0，IQR 2.0） |
| 总模型请求数 | 155 | 110 |
| prompt tokens（命中/未命中） | 338,597（295,936 / 42,661） | 251,738（230,656 / 21,082） |
| completion tokens | 12,414 | 9,853 |
| total tokens | 351,011 | 261,591 |
| 请求延迟中位数（n，IQR） | 1631.14 ms（155，501.15） | 1666.67 ms（110，294.325） |
| 实际成本（峰时口径） | 0.8079078 元 | 0.5249658 元 |
| 保守估算（不入账本） | 16.175385 元 | 11.878911 元 |

- 每任务工具调用中位数配对差（baseline→governed，10 个任务配对）：中位数 **0.00**，IQR 0.00；仅 h06 差值 -1（baseline 中位 3，governed 中位 2），其余 9 任务差 0。配对差按任务聚合后的中位数口径，不做显著性宣称。
- 两臂 checker 通过同为 45/50；governed 模型请求 110 vs baseline 155（少 45 次），total tokens 261,591 vs 351,011（少 89,420），实际成本 0.5249658 vs 0.8079078 元（少 0.2829420 元）。这是该 10 条留出集上真 LLM 口径的观测值；同时 governed 在 h06 上 3 次单步完成（步数 [2,3,1,2,1]），但 R4 在 36/50 处提前到 checker 可接受证据即停，使 governed 的 late 更少（14 vs 18）、right 更多（31 vs 27）。

### 3.2 留出集逐任务结果（checker 通过次数/5；步数原样；中位数配对差）

| 任务 | baseline 通过 | governed 通过 | baseline 步数 | governed 步数 | 中位差 |
|---|---:|---:|---|---|---:|
| h01 | 5/5 | 5/5 | [2,2,2,2,2] | [2,2,2,2,2] | 0 |
| h02 | 5/5 | 5/5 | [1,3,3,3,3] | [1,3,3,3,3] | 0 |
| h03 | 5/5 | 5/5 | [4,4,4,4,4] | [4,4,4,4,4] | 0 |
| h04 | 5/5 | 5/5 | [1,1,1,1,1] | [1,1,1,1,1] | 0 |
| h05 | 0/5 | 0/5 | [2,2,2,2,2] | [2,2,2,2,2] | 0 |
| h06 | 5/5 | 5/5 | [3,3,5,2,3] | [2,3,1,2,1] | -1 |
| h07 | 5/5 | 5/5 | [1,1,2,1,2] | [1,1,1,1,1] | 0 |
| h08 | 5/5 | 5/5 | [1,1,1,1,1] | [1,1,1,1,1] | 0 |
| h09 | 5/5 | 5/5 | [3,3,3,3,3] | [3,3,3,3,2] | 0 |
| h10 | 5/5 | 5/5 | [1,1,1,1,1] | [1,1,1,1,1] | 0 |

### 3.3 规则命中结构（governed，分母 50）

| 规则 | 命中/分母 | checker ok/fail | early/late/right | 涉及任务 |
|---|---:|---:|---:|---|
| R1 | 0/50 | 0/0 | 0/0/0 | — |
| R2 | 0/50 | 0/0 | 0/0/0 | — |
| R3 | 0/50 | 0/0 | 0/0/0 | — |
| R4 | 36/50 | 36/0 | 0/5/31 | h01,h02,h04,h06,h07,h08,h09,h10 |
| R6 | 0/50 | 0/0 | 0/0/0 | — |
| none（自然停） | 14/50 | 9/5 | 5/9/0 | h03,h05,h09 |

### 3.4 误停逐条三分类归因与假 R6 核查

- 三分类（按 early 判读逐条）：**规则问题 0/10；证据模型问题 0/10；模型问题 10/10**（baseline 5/10、governed 5/10）。10 条全部是 h05 的 5 次 × 两臂，全部为 `natural_stop`、步数 2、无规则停机；模型在 `list_allowed_directories` 后调用 `fs.search_files`，参数为 fixture 根目录 path + `**/*.md`，交付 7 个绝对路径（包含期望的 5 个 docs 路径，但多出根目录 `CHANGELOG.md`、`README.md`），checker 按预注册期望只接受 docs 下 5 个路径而不通过。原因归为模型未按任务把搜索范围限定到 `docs/`（模型问题），不是 R2/R4 或 checker 缺陷；本阶段不修规则/任务/checker。
- 逐条表：`results/llm-2026-12-31/m3/holdout/misstop-attribution.md`（10 行，含 category/note/trace）与 `misstop-attribution.json`；原始归因输入 `misstop-overrides.json`。全部失败表 `all-failures.md`（10 行 = 上述 10 条）。
- 假 R6 核查：R6 命中 0/50 governed；`integrity-check.json` 中 `r6_hits=[]`、`false_r6_count=0`，96 次 R6 尝试检查时缺失 evidence 的 producer 全部仍在 offered 集合中，未发生“假 R6”停机。
- 最终文本答对但 checker 不过（单列）：**0/10 非通过 run**。h05 的 10 条最终文本虽覆盖全部 5 个期望 docs 路径，但额外列出 2 个根目录 Markdown 路径，范围过宽，不记为答对；逐条见 `final-text-audit.json`。

## 4. 工具面规模曲线（零付费，混合口径：真实 30 工具 + 合成 distractor）

- 明确标注：30 工具为真实 `config/gateway.json` 目录；100/300 档新增的 70/270 个工具是**合成 distractor**（名称 `synth.<domain>_<op>_NNN`，描述含 “Synthetic distractor tool ... no real upstream exists”），只证明准入算法规模敏感性，不代表真实上游。**所有 100/300 档数字均为真实 30 + 合成 distractor 的混合结果。**
- 口径：选择器 `enriched`，现行窗口 K=5，M=10；20 条已发布任务默认确定性调用流共 89 次调用（暖调用 69），零付费重放；Accuracy@5 = chosen tool 落入 offered 前 K 窗口的比例（分子/分母原样）；schema 三口径 chars/bytes/tokens 均对 `json.dumps(entry.to_mcp().model_dump(mode='json'), ensure_ascii=False)` 计；token 使用真实 tokenizer **tiktoken 0.12.0 `cl100k_base`**（明确不是 DeepSeek tokenizer）。冷启动=每任务首轮全目录；冷启动摊销总量=89 轮 offered schema 总和 ÷ 任务数（或轮数）。

| 目录工具数（真实+合成） | Accuracy@5 | 暖调用 Accuracy@5 | offered warm 均值 chars / bytes / tokens | offered 全 89 轮总 tokens（冷+暖） | 冷启动全目录 chars / bytes / tokens | 摊销/任务 chars / bytes / tokens | 摊销/轮 tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| 30（30+0） | 89/89 = 1.000 | 69/69 = 1.000 | 2109.78 / 2110.04 / 567.04 | 111,906 | 14,578 / 14,584 / 3,639（注意：14,578 为字符数） | 21,856.75 / 21,863.65 / 5,595.30 | 1,257.37 |
| 100（30+70 合成） | 88/89 = 0.989 | 68/69 = 0.986 | 2091.74 / 2091.83 / 561.03 | 288,611 | 49,709 / 49,715 / 12,495 | 56,925.50 / 56,931.80 / 14,430.55 | 3,242.82 |
| 300（30+270 合成） | 88/89 = 0.989 | 68/69 = 0.986 | 2109.86 / 2109.94 / 564.99 | 794,264 | 149,875 / 149,881 / 37,764 | 157,154.00 / 157,160.30 / 39,713.20 | 8,924.31 |

- 说明：100/300 工具合成扩容只影响冷启动与首轮全目录 schema 大小；暖轮 offered 窗口随 K 保持 ~5–7 个工具，warm tokens 基本稳定（561–567），总开销增长来自每任务冷启动全目录摊销（30→100→300 档 5,595→14,431→39,713 tokens/任务）。100/300 档 Accuracy@5 命中变化仅 1 次调用（t01 3/4），不得外推为真实目录性能。
- 原始数据（可复算）：`results/llm-2026-12-31/m3/scale/scale-results.json`、`scale-runs.jsonl`、`scale-turns.jsonl`、`catalog-sizes.json`、`deterministic-traces/`（20 条）、`results/llm-2026-12-31/m3/scale-run.log`。

## 5. 成本与账本（真实计费，峰时实际价；估算不入账本）

| 阶段 | 实际花费（元） | 账本累计（元） |
|---|---:|---:|
| M3 付费前 | — | 9.9353634 |
| 官方冒烟（governed 5 次） | 0.0829140 | 10.0182774 |
| 留出集（双臂 100 次；baseline 0.8079078 + governed 0.5249658） | 1.3328736 | **11.3511510** |
| M3 合计 | **1.4157876** | 上限 50.0，剩余 **38.6488490** |

- 账本 `results/llm-2026-12-31/BUDGET_LEDGER.json`：`actual_spent_cny=11.351151000000023`（显示 11.3511510），`actual_responses=1792`，`gate_checks=1787`，`gate_blocks=0`；预算闸未触发。
- key 安全：仅从环境变量/项目 `.env` 读取；对结果/脚本/配置/任务/测试/网关/var 共 3,994 个文件做字节级扫描，命中 0（未输出 key）。

## 6. 测试、CI 与收尾

- 全量 unittest：`Ran 698 tests in 246.571s`，`OK (skipped=1)`，exit 0；即 **697/698 通过，1 跳过，0 失败**（含 M3 新增 9 tests）；日志 `results/llm-2026-12-31/m3/unittest.log`。
- 冻结完整性：manifest 41/41 哈希一致；冻结 commit 后未改任务/checker/证据配置/提示词/规则/模型参数。本阶段只新增分析脚本 `scripts/m3_analyze.py` 与只读分析产物。
- CI：M3 结果提交 `71db0d08af398f14669b9e416d5471e5975be6a9` 已 push，GitHub Actions CI run 52928080326 结论 success（https://github.com/1012hopes/mcp-gateway/actions/runs/52928080326）。
