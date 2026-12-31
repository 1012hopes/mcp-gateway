# M0 基线快照（2026-12-31）

冻结对象是 M0 改动前的仓库状态。此后旧任务规格、checker 期望、判停规则与证据模型只作回归基线，不再修改。

## 1. 冻结 commit 与清单

- 仓库：`1012hopes/mcp-gateway`（branch `main`），远端 `https://github.com/1012hopes/mcp-gateway.git`
- 基线 commit（M0 改动前 HEAD）：`1cb6597a033baddf9596d1a80f29b95c8010ebba`
  - `docs(d19): the design doc moves with the code, not after it`（2026-11-11 13:51:26 +0800）
- 冻结清单：`results/m0/FREEZE.sha256`（35 个文件：`tasks/t01–t20*.json`、`tasks/checkers/*.py`、`gateway/rules/*.py`、`config/evidence.json`、`scripts/experiment.py`、`scripts/task_sweep.py`、`results/table.md`、`results/tasks.md`）
- 说明：M0 对 `tasks/checkers/productive.py` 只改了 docstring 中不存在的 `mcp_servers/seed.py` 引用（改为 `SEED` in `mcp_servers/sqlite_server.py`），**未改任何 checker 期望或逻辑**；`FREEZE.sha256` 记录的是 M0 工作树中这些文件的内容哈希。

## 2. 182→65 口径全文（冻结）

| 项 | 内容 |
|---|---|
| 数字 | 工具调用 **182→65（-64.3%）**，governed 20/20、误停 0/20 |
| 必须随行的口径 | **自制 20 条任务（14 生产型 + 6 对抗型，同一自写 SQLite 种子库）；确定性策略 Agent、无 LLM；baseline 是写死的「再验一遍」尾部构造策略且答案全对、只是停晚；任务集经 baseline ≥ optimal×3 筛选；optimal 人工计数** |
| 禁止说法 | 裸写「减少 64.3%」；写成真 LLM/线上效果；写成基线答错 |

配套口径：

- 脚本策略统一称「**确定性策略 Agent（无 LLM）**」，不许称「AI」。
- 无真实用户，不许写上线规模与未实现能力。
- 开源参考不等于集成；未真正依赖的项目不写「基于/集成了」。
- 182→65 是**确定性策略 Agent（无 LLM）**在**自制 20 条任务**上的对照结果，不是真 LLM 实验，也不是线上效果。

支撑数据：

- `results/table.md`（`scripts/experiment.py` 生成）：基线（`--no-rules`）vs 网关（R1/R2/R3/R4/R6），20 条任务各两遍；停对了 0/20 → 20/20，误停 0/20 → 0/20，停晚了 20/20 → 0/20，误停率 0.0% → 0.0%，调用数 182 → 65（省 64.3%），Accuracy@K 0.95 (n=182) → 1.00 (n=65)。
- `results/tasks.md`（`scripts/task_sweep.py` 生成）：20 条任务扫描，Totals: **182 -> 65 calls** across 20 tasks (36% of the baseline), 20/20 within the acceptance line。
- 复算命令：`python scripts/experiment.py`（写 `results/table.md`）；`python scripts/task_sweep.py`（写 `results/tasks.md`）。
- 人工最优步数计数方法：`docs/optimal-steps.md`。

## 3. 634 测试对账拆解（静态 → 实跑）

**静态对账：**

- AST 定义的 `test_*` 方法：**589** 个，分布在 30 个 `tests/test_*.py` 文件。
- `unittest` discovery 装载的用例：**634** 个。
- 差额 **+45** 全部来自 `tests/test_agent_e2e.py`：
  - `_RunMixin` 定义了 5 个 `test_*` 方法，计入 589 个定义；但它不是 `unittest.TestCase`，不会作为独立类被收集（**−5**）。
  - 这 5 个方法被 10 个 `unittest.TestCase` 子类继承：`BaselineRun`、`CompleteRun`、`BudgetRun`、`DuplicateRun`、`SpinBaselineRun`、`SpinGovernedRun`、`MultiFactBaselineRun`、`MultiFactRun`、`PagedSpinBaselineRun`、`PagedSpinRun`，合计 **10 × 5 = 50** 个运行时用例（**+50**）。
  - 公式：**589 − 5 + 50 = 634**。
- 逐文件静态定义/装载表：`results/m0/STATIC-RECONCILIATION.txt`。

**实跑（最终代码状态，2026-12-31）：**

- 命令：`.venv\Scripts\python.exe -m unittest discover -s tests -t . -v`
- 环境：Python 3.12.1（`tags/v3.12.1:2305ca5, Dec  7 2023, 22:03:25 [MSC v.1937 64 bit (AMD64)]`），mcp SDK 2.3.0，`Windows-11-10.0.26300-SP0`
- 退出码：0
- 结果：**Ran 634 tests in 230.939s — OK (skipped=1)** → **633 passed / 0 failed / 0 errors / 1 skipped**
- 唯一 skip：`tests.test_serve.ResolveTests.test_a_symlink_pointing_outside_is_refused`，原因 `'这台机器不允许创建符号链接'`（Windows 本机权限，平台相关，非失败）
- 墙钟耗时：232.95s（另一次 M0 内全量实跑同为 Ran 634 / OK (skipped=1)，耗时 287.940s，机器负载波动）
- 原始日志：`results/m0/unittest-full.log`；版本与摘要：`results/m0/VERSIONS.txt`

## 4. 确定性实验结果表路径

- 主表：**`results/table.md`**（生成脚本 `scripts/experiment.py`；20 条任务 × (baseline `--no-rules`, governed R1/R2/R3/R4/R6)；六项指标 + 每任务明细）
- 扫描表：**`results/tasks.md`**（生成脚本 `scripts/task_sweep.py`；20 条任务 182→65、20/20 达标）
- M0 复算全表：`results/m0/table-recheck.md`（2026-12-31 重跑 `scripts/experiment.py`，exit 0，墙钟 394.59s，20/20 停对、0/20 误停、调用 182→65、64.3% saved；日志 `results/m0/experiment-full-recheck.log`）。与 `results/table.md` **逐字节一致**，两者 SHA-256 同为 `73299ba1bb66b3aafb491d77ad39d5484c9d5c58b036bce367653a5090cbc576`（`git diff results/table.md` 为空）。
- M0 本地冒烟子集：`results/m0/table-smoke-local.md`（`--only t01,t02`，2/2 停对、0 误停、调用 20→7、65.0% saved，exit 0，45.04s；日志 `results/m0/experiment-smoke-local.log`）

## 5. 另两组数字的随行口径（冻结）

- **Schema 14578→1920（K=5，少约 87%）**：`len(json.dumps(...))` 的**字符数**口径，热轮 offered 窗口均值（冷启动全量轮排除）；30 工具目录由 4 个自写上游凑成（wiki/gh 本质是填充语料），Accuracy@5=1.00 是该语料口径。**不是字节、token 或传输量**。
- **协议与传输（如实）**：MCP 官方 Python SDK `mcp>=2.3,<3.0`（本次实测 2.3.0）；**仅 stdio 双向传输**（server 侧 `list_tools`/`call_tool`，client 侧以子进程连上游）；属于**握手时代形态**（客户端 `initialize()` 握手）。**尚未实现** MCP `2026-07-28` 无状态时代（`server/discover`、每请求 `_meta`）与 Streamable HTTP；无鉴权、无多租户、无高可用。

## 6. M0 实跑证据与 CI

- 全量测试原始日志：`results/m0/unittest-full.log`
- 版本/命令/耗时：`results/m0/VERSIONS.txt`
- 634 对账表：`results/m0/STATIC-RECONCILIATION.txt`
- 冻结哈希清单：`results/m0/FREEZE.sha256`
- 四处漂移 grep 自查：`results/m0/drift-grep.txt`
- CI 工作流：`.github/workflows/ci.yml`（unittest 全量 + `scripts/experiment.py --only t01,t02` 冒烟；非零退出即红）
- CI 实跑（绿）：**https://github.com/1012hopes/mcp-gateway/actions/runs/52883472916**（run 52883472916，head `1df8f90ddcb262bc3cbcb62884bc3adb81977ae1`，ubuntu-latest / Python 3.12.16 / mcp 2.3.0；全量 `Ran 634 tests in 88.717s — OK`（Linux 上 skipped=0，Windows 跳过的符号链接用例在此真跑通过）；冒烟 `2/2 right, 0/2 misstop, calls 20 -> 7 (65.0% saved), PASS`；job `test` 2m2s）。证据落盘：`results/m0/ci-run.txt`、`results/m0/ci-run-52883472916.json`、`results/m0/ci-artifact/unittest-ci.log`、`results/m0/ci-artifact/experiment-smoke-ci.log`、`results/m0/ci-job-163717625663.log`。
