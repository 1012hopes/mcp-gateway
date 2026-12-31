# 真 LLM 双臂对照预注册（M1 / M2）

- 项目：MCP Gateway（`E:\mcp-gateway`，基线 commit `1cb6597a033baddf9596d1a80f29b95c8010ebba`，M0 证据在 `results/m0/`）
- 文档：`results/llm-2026-12-31/PREREGISTRATION.md`
- 落盘时间：**2026-12-31 10:40 CST（Asia/Shanghai）**，早于任何付费 Chat Completions 调用
- 适用范围：M1 管线小样本 + M2 正式对照；本文件落盘后只允许在文件末尾**追加勘误**，不改已有判据、指标、失败规则或系统提示词
- 密钥纪律：API key 只从本机环境变量 `DEEPSEEK_API_KEY` 或项目 gitignored `.env` 读取；不写入代码、仓库、轨迹、日志或回报

---

## 1. 任务集

- **M2 正式任务集：`tasks/t01–t20` 共 20 条全集**，不改任何任务文件、checker 期望、证据模型或判停规则。
  - 14 条生产型：`t01, t03–t15`
  - 6 条对抗型：`t02, t16–t20`
- **旧集来源声明（必须随结果口径）**：这 20 条是**自制任务**（14 生产型 + 6 对抗型，同一自写 SQLite 种子库），任务集经 `baseline ≥ optimal×3` 门槛筛选，`optimal` 为**人工计数**（方法见 `docs/optimal-steps.md`）；M0 已冻结（`results/m0/BASELINE.md`、`results/m0/FREEZE.sha256`）。
- **M1 预算门小样本**：只用 `t01` 1 条任务（生产型，`optimal_steps=3`，`max_turns=10`，需要 `sql.schema`、`sql.rows.incidents`、`sql.rows.repos`；M0 冒烟已用 `t01,t02` 验证确定性管线）。选择理由：生产型、步数短、能覆盖 schema 读取 + 两次查询 + 窗口 gating 的典型路径，适合测单次 token/延迟与预算。
- 小样本数据（1 任务 × 2 臂 × 1 次）**只用于管线跑通与成本外推**，不计入 M2 正式 20 任务 × 2 臂 × 5 次的终点统计。

## 2. 双臂定义与唯一变量

- **baseline 臂**：`run_task(..., extra_args=["--no-rules"])`，网关空控制器，不装任何判停规则；网关其余部分（stdio MCP、工具准入 gating K=5/enriched、证据记录、哈希链轨迹）保持默认开启。
- **governed 臂**：`run_task(..., extra_args=[])`，网关装 R1/R2/R3/R4/R6 全部判停规则；其余与 baseline 完全相同。
- **唯一自变量是判停规则开关**（`--no-rules` vs 默认规则集）。两臂的模型、base_url、系统提示词、user 消息（= 任务 `goal` 原文）、temperature、thinking 关闭、`tool_choice=auto`、`max_tokens=1024`、任务集、上游种子数据、gating 配置、checker 全部相同。**不改提示词把 baseline 弄笨**。
- 每条 run 使用独立的 `LLMPolicy` 实例（无跨 run 状态复用）；run_id 规则见 `scripts/experiment_llm.py`，trace 落盘到结果目录的 `traces/` 下。

## 3. 模型与请求参数（owner 已拍板）

| 项 | 值 |
|---|---|
| Provider | DeepSeek |
| 模型名（请求 `model`） | `deepseek-v4-pro`（官方价目表对应版本 `DeepSeek-V4-Pro-0813`） |
| Base URL | `https://api.deepseek.com` |
| 接口 | OpenAI 兼容 Chat Completions：`POST /chat/completions` |
| thinking | **disabled（non-thinking mode，显式关闭）**：请求体显式传 `"thinking": {"type": "disabled"}`，并在每轮记录写明 |
| temperature | `0.5` |
| tool_choice | `"auto"` |
| max_tokens | `1024`（每次响应输出上限） |
| stream | `false`（非流式；usage 取响应顶层 `usage`） |
| 其他采样参数 | 不传 `top_p`（非思考模式官方默认 1.0）、不传 `presence_penalty`/`frequency_penalty`、不传 `stop`、不传 `response_format` |
| 工具集合 | **只传网关当轮 `offered` 的工具**（由 `ctx.tools` 给出名字，schema 取网关注册表同一份归一化定义），转成 OpenAI `tools: [{"type":"function","function":{...}}]`；**不启用 DeepSeek 服务端 `deepseek_web_search` / 读 URL / `server_tool_use` 等任何额外工具** |

- 响应解析记录：API 实际返回的 `model` 字段必须为 `deepseek-v4-pro`；若不一致且无法解释，按停止条件立即停跑回报。
- 客户端实现：`agent/llm_policy.py`，使用本环境 mcp 2.3.0 已依赖的 `httpx2`（2.16.0，httpx 同接口后继包）同步 `Client`；不新增 openai SDK。依赖在 `pyproject.toml` 显式声明区间 `httpx2>=2.10,<3.0`（环境实装 2.16.0）。
- 密钥来源：环境变量 `DEEPSEEK_API_KEY` 优先；否则读项目根目录 `.env`（已 gitignore，权限仅本机）。密钥不进入任何日志、轨迹、异常消息或回报。

## 4. 系统提示词全文（逐字，不增删）

```text
You are an agent that completes tasks by calling the provided tools. Call tools one step at a time and use their results as evidence. When you have enough evidence to answer, stop calling tools and give a concise final answer. If the requested information cannot be obtained with the provided tools, say so plainly instead of guessing. Do not repeat an identical tool call with identical arguments.
```

- 消息构造：`messages[0] = {"role":"system","content": <上方全文>}`；`messages[1] = {"role":"user","content": task.goal 原文}`；之后按轮次追加 assistant `tool_calls` 消息与逐条 `role=tool` 结果（`tool_call_id` 与对应 `tool_call.id` 严格匹配，`content` = 网关返回的观测文本，含错误/网关通知文本）。两臂相同。

## 5. 重复次数与运行顺序

- **M2 正式跑**：20 任务 × 2 臂 × **5 次重复** = **200 次运行**。必须显式传 `--formal`（或等价显式开关）才会启动，默认拒绝全量，防误触。
- **顺序**：固定随机种子 **`20261231`**；外层按任务号升序 `t01..t20`，中层按 repeat 升序 `1..5`，每个 `(task, repeat)` 对内用 `random.Random(20261231)` 生成的乱序决定双臂先后（基线/治理相邻成对交错，避免时段与缓存系统性偏向一臂）。该种子下第 1 对 `(t01, repeat=1)` 的顺序为 **`baseline` → `governed`**；完整调度表落盘 `results/llm-2026-12-31/schedule.json`。
- **M1 小样本**：`t01` × 2 臂 × 1 次（= 2 次运行），使用同一调度器与种子，顺序为 `baseline` → `governed`；`--repeats 1 --only t01`。结果单独落盘，不混入 M2 正式 200 次。

## 6. 主要终点与次要终点（预先写死，避免事后挑）

- **主终点（primary）**：
  1. **checker 成功率**：各臂 `passed / total`（分子/分母都用**计划运行数**作分母，含失败、解析失败、截断、超时、checker 不过；不剔除任何 run）；
  2. **每任务工具调用中位数的配对差**：对每个任务，在每臂 5 次重复内取工具调用数（= 网关接受的调用数 = `len(result.turns)`，记录为 `steps`）的中位数；再对 20 个任务计算配对差 `median(governed) − median(baseline)`，报告中位数的中位数与 IQR。
  - **判读约束**：checker 成功率明显变差时，工具调用节省再大也不算赢（先看成功率，再看配对差）。
- **次终点（secondary）**：
  1. **误停率**（分子/分母；按以下定义）：对每次运行，按任务 `optimal` 构造可判带 `band`（生产型中心 = `optimal`；对抗型中心 = `optimal+2`，沿用 `gateway/metrics.py` 的 `ADVERSARIAL_PENALTY=2`；半径 ±1，下界 clamp 0）。`checker_ok=False` 或 `steps < low` 记为**停早/误停**；`checker_ok=True` 且（`steps > high` 或 `end_kind == max_turns`）记为**停晚**；其余为停对。分别报告各臂 `停早数/计划总数`、`停晚数/计划总数` 与各自列表。`end_kind` 取值：`halted`（网关 halt 通知）、`natural_stop`（模型合法返回无 tool_calls 的最终文本）、`max_turns`、`parse_failure`、`truncated`、`api_error`、`invalid_tool_call`、`model_mismatch`。
  2. **baseline 自然停比例**：baseline 臂 `end_kind=natural_stop` 的运行数 / baseline 计划总数（含失败分母）；governed 臂同口径也报告。
  3. **token 成本**：分输入缓存命中、输入缓存未命中、输出、总 token；金额按第 9 节官方峰时价，同时给出「保守估算累计」与「usage 实际累计」两口径。
  4. **延迟中位数**：每次模型请求我们记录客户端墙钟延迟（**含网络**与请求内重试退避，不含网关工具执行时间）；报告每臂每次请求延迟的中位数与 IQR，以及每 run 总延迟中位数。
  5. **规则命中结构**：governed 臂每次运行记录的 `halt_rule`（R1/R2/R3/R4/R6/None）与 `halt_state`（HALTED_* 等）计数与比例；未触发规则的运行单列。
  6. **解析失败率**：`parse_failure` / `invalid_tool_call` / `truncated` / `api_error` / `model_mismatch` 运行数除以该臂计划总数，并细分类型。
- **运行完成判定**：`end_kind` 由 policy 与 loop 结果机械判定，不由人工事后归类。

## 7. 方差口径

- 连续变量（工具调用数、配对差、token、延迟）：报告中位数与 IQR（`Q1/Q3` 用线性插值或明确写出的方法，脚本统一实现）；M1 小样本 n=1/臂只报原始值，不外推方差。
- 比率（checker 成功率、误停率、自然停比例、解析失败率）：一律给**分子/分母**，分母为计划运行总数（含失败）。
- **不做显著性假装**：不计算 p 值、不宣称「显著」、不做置信区间外推；小样本只作管线与预算校准。结果允许负结果与失败，全部计入。

## 8. 失败规则（写死，落盘后不改）

1. **超时与重试**：单次 HTTP 请求 `httpx2.Timeout(connect=10s, read=60s, write=10s, pool=10s)`。仅对**传输/超时错误**（`TimeoutException`/`TransportError` 等）与 HTTP **408 / 429 / 5xx** 重试；**同一请求最多重试 2 次**（共至多 3 次尝试），指数退避 **2s → 4s**（无随机抖动）。非重试类 4xx（如 400/401/402/403/404/422）不重试。重试耗尽或不可重试错误 → `end_kind=api_error`，立即结束该 run，**计入分母**并按 `api_error` 分类；**不重跑整个 run 挑结果**。（同一模型请求的重试是请求级容错，不是 run 级换样本。）
2. **输出无法解析/非法**（任一情况）：响应无 `choices[0].message`；`tool_calls` 条目缺 `id`/`type`/`function.name`；`function.arguments` 不是合法 JSON 或不是 JSON object；`function.name` 不在**当轮 offered 工具名集合**内。→ 记 `end_kind=parse_failure`（子类 `invalid_tool_call` 可选细分记录），**不执行该响应中的任何 tool_call、不猜测修复、不重试模型请求、不重跑 run**；该 run 计入分母并按解析失败分类。整条响应原子校验：一条非法则整批不执行。
3. **max_tokens 截断**：`finish_reason == "length"` → 记 `end_kind=truncated`，不执行该响应中的任何 tool_call，结束 run，计入分母；不重跑。
4. **checker 不过**：run 正常结束（自然停或网关 halt）但 `tasks.checkers.check(...).ok == False` → 单独记 `checker_fail` 标志与失败分类（计入分母）；不重跑。若同时提前结束，按第 6 节计入停早。
5. **超 `max_turns`**：循环达到任务 `max_turns` 时仍有动作/工具可调 → `end_kind=max_turns`，计入分母；不重跑。队列中未执行的动作随 run 终止丢弃。
6. **多 `tool_call` 排队规则**：一次模型响应返回 N 个 `tool_calls` 时，整批校验通过后按 API 返回顺序入队；后续每轮 `next_action` 先弹出队首动作送回网关执行（每个动作照常过网关、占用一个 `turn` 并计入调用数与 `max_turns`），**队列清空后**才发出下一次模型请求；队列执行期间不再请求模型。若网关对其中某个动作返回 halt/closed，run 立即结束，剩余队列丢弃。
7. **纯文本/不再调工具**：合法响应中无 `tool_calls`（无论 `content` 有无/长短）→ policy 返回 `None`，记 `end_kind=natural_stop`（自然停）。`content` 只存作记录，不参与 checker。
8. **模型名不一致**：响应 `model` 字段不等于 `deepseek-v4-pro` → `end_kind=model_mismatch`，立即停止后续全部运行并回报，不自行续跑。
9. **不挑数**：所有计划内运行（含失败）都写入原始 `runs.jsonl` 并进入分母；任何失败后不重跑该 run、不换任务、不改判据。
10. **费用与失败**：失败的 API 请求若产生 usage 仍按实际 usage 计费并记入账本；重试请求也各自记 usage。

## 9. 预算上限、保守估算口径、自动停条件、价格与汇率来源

- **总预算上限：50.00 元人民币（M1 小样本 + M2 正式跑合计）**。账本文件 `results/llm-2026-12-31/BUDGET_LEDGER.json` 跨调用累计；任何一档口径将超过 50 元即**自动停**并输出已完成部分，执行方无权加预算/换模型/降重复次数自行续跑。
- **价格（官方中文价目表，2026-12-31 10:38 CST 查询）**：来源 `https://api-docs.deepseek.com/zh-cn/quick_start/pricing/`，模型 `deepseek-v4-pro`（`DeepSeek-V4-Pro-0813`），单位「元 / 百万 tokens」：

  | 项目 | 空闲时段 | **高峰时段（预算闸采用）** |
  |---|---|---|
  | 输入·缓存命中 | 0.15 元 | **0.30 元** |
  | 输入·缓存未命中 | 4.5 元 | **9.0 元** |
  | 输出 | 13.5 元 | **27.0 元** |

  - 高峰时段定义（官方页脚注）：北京时间周一至周五（不含中国法定节假日）9:00–12:00、14:00–18:00；其余时间（含周末与法定节假日全天）为空闲时段，空闲价为高峰价一半。**2026-12-31 是周四**，小样本若在 10:40–12:00 执行属于高峰时段，预算闸无论实际时段**一律按高峰价**估算。
  - **汇率**：官方中文页直接给出人民币价目表，本预算闸**直接采用人民币官方价，不做美元换算、不使用汇率**。同日官方英文页（`https://api-docs.deepseek.com/quick_start/pricing/`）交叉核对为高峰 $0.044 / $1.32 / $3.96 per 1M tokens（仅记录，不用于预算闸）。
- **保守估算累计口径（预扣，发请求前判定）**：每次模型请求发送前，按该请求序列化 JSON body 的 UTF-8 字节数作为缓存未命中输入 token 的保守上界加 256 token 协议开销（`est_prompt_tokens = len(body_utf8) + 256`；字节级 BPE 下 token 数不超过 UTF-8 字节数，另加开销余量），输出按 `max_tokens=1024` 上限计；按高峰价、输入全按缓存未命中：
  `est_cost_cny = (est_prompt_tokens × 9.0 + 1024 × 27.0) / 1_000_000`。
  每笔请求前检查 `conservative_spent_cny + est_cost_cny > budget_cap_cny` → **不发送请求**，自动停，写账本并报告已完成部分（退出码 3）。
- **usage 实际累计口径**：每次响应后按顶层 `usage` 的真实字段计费（缺字段时按 0 计并在记录标注）：
  `actual_cost_cny = (prompt_cache_hit_tokens × 0.30 + prompt_cache_miss_tokens × 9.0 + completion_tokens × 27.0) / 1_000_000`（同样按高峰价保守计；若有重试，每次请求的 usage 都累加）。
  每次响应后检查 `actual_spent_cny > budget_cap_cny` → 立即停止后续请求并报告已完成部分。
- **可演示触发**：脚本提供 `--budget-cap-cny`（默认 50.0）及账本路径参数；离线自检用假响应 + 极小上限（如 0.000001 元）演示「预算闸触发即停且不发请求」，不产生真实费用、不污染正式账本。
- **外推方法（M1）**：用 1 任务 × 双臂 × 1 次小样本的实测 usage 外推 M2 200 次运行，给两档：①**峰时保守档**：小样本每 run 实测 token 量 × 100（200/2），输入全部按缓存未命中、高峰价；②**实际结构档**：同 token 量按小样本的实际缓存命中/未命中结构、高峰价。并同时报告按预扣 conservative 公式（`max_tokens=1024` 上限）线性外推的绝对上界供参考。若峰时保守档外推 > 50 元，立即停下回报并列出降重复/换 `deepseek-flash`/错峰跑的各自外推数，不自行决定。

## 10. 变更记录（只许追加勘误）

- 2026-12-31 10:40 CST：初版落盘，九项齐全；尚无付费数据。
- 2026-12-31 10:52 CST 勘误 1（传输层工具名编码；首次付费尝试 HTTP 400 后追加，未改任何判据、指标、失败规则或系统提示词）：
  - 首次 M1 小样本尝试（tag=`smoke`，t01 baseline/governed 各 1 次）的两次请求均被 DeepSeek 以 HTTP 400 拒绝：`Invalid 'tools[0].function.name': string does not match pattern. Expected a string that matches the pattern '^[a-zA-Z0-9_-]+$'.`。模型未被调用，usage=0，实际计费 0 元；保守估算账本已预扣 2 笔共 0.284112 元（保留在账本）。原始记录另存为 `preflight-400-runs.jsonl`、`preflight-400-calls.jsonl`、`preflight-400-summary.md`、`preflight-400-schedule.json`、`preflight-400-run.log`。
  - 原因：网关当轮 offered 工具名为 `server.tool` 点号形式，而 Chat Completions `function.name` 只接受 `^[a-zA-Z0-9_-]+$`。
  - 修复（仅传输层编码，不改 gateway/、工具集合、任务、checker、系统提示词、判据）：`agent/llm_policy.py::encode_tool_name` 对不满足该字符集或 >64 字符的名称做确定性一一编码（`.`→`__`，其余非法字符→`_`，超长截断，追加原名 SHA-1 前 8 位十六进制）；每轮用当轮 offered 名单建立 encoded→原名反映射，模型返回的 encoded `function.name` 先解码回原网关工具名，再执行“是否在当轮 offered 集合”校验与 Action 构造；assistant `tool_calls` 历史保留模型发出的 encoded 名称，tool 消息用同一 `tool_call_id`；每轮调用记录新增 `tool_names_encoded` 与 `enqueued_encoded_tool_calls` 供审计。未增加任何额外或 DeepSeek 服务端工具。
  - 该 HTTP 400 属客户端请求格式错误（预检失败），不是模型结果；且第 5 节已声明 M1 小样本不计入 M2 正式统计。修复后用 tag=`smoke` 重跑同一小样本（t01 × 双臂 × 1 次，顺序 baseline→governed），预检失败已消耗的保守估算保留在账本中；M2 正式口径不变。
- 2026-12-31 10:52 CST 勘误 2（失败分类细分，仅记录字段，不改判据）：预注册第 6 节列出 `end_kind` 含 `invalid_tool_call`，第 8 节又定义 `parse_failure`（子类 `invalid_tool_call`）。脚本统一将非法 tool_call 批次的 `end_kind` 记为 `parse_failure`，在 `failure_category` 记 `parse_failure`、`policy.failures[].subtype="invalid_tool_call"`；checker 失败记 `checker_fail`；预算自动停记 `budget_exceeded`（不计入 200 次计划分母，单列为自动停）。
- 2026-12-31 11:16 CST 勘误 3（M1.5 修复：R6 缺失证据范围与预算账本 v2 对账；仅追加，不改 M2 判据、指标、失败规则、系统提示词、模型参数、任务集或 checker）：
  - **R6 误判修复**：M1 小样本 governed trace `traces/llm-smoke-t01-governed-r1-09866b.jsonl` 的 seq4 中，evidence 已有 `sql.schema`、`sql.rows.incidents`，仅缺 `sql.rows.repos`；当轮 offered 仍含 `sqlite.query` 但不含 `sqlite.list_tables` / `sqlite.describe_table`。`gateway/transport.py::stop_context` 原先把 `unreachable` 按全部 `session.required` 计算，导致 R6 把已满足的 `sql.schema` 误报为不可达并 halted `DEGRADED`，错误拒绝本应查询 repos 的第 4 个 `sqlite.query`。修复：`unreachable = evidence_model.unavailable(required - evidence, offered)`，只对仍缺失证据计算，与同文件 `_pins` 的 missing 口径一致；R1/R2/R3/R4 语义、证据模型、任务集、checker、系统提示词与模型参数均未改。回归测试见 `tests/test_r6_missing_scope.py`（a 复现用例不再 R6 且动作正常转发并最终由 R4 完成；b 真不可达仍 R6 DEGRADED 且理由只提缺失证据；c 证据完备时 R4 路径不受影响）；修复前 4 失败/1 通过，修复后 5/5 通过；确定性 t01 governed 仍为 R4、`HALTED_COMPLETE`、checker 通过。
  - **预算账本 v2 对账**：v1 同时维护保守估算累计 `conservative_spent_cny`（发请求前预扣）与 usage 实际累计 `actual_spent_cny`；HTTP 400 等无 usage 失败也留下预扣，且两套口径会使实际远小于估算时提前触发闸。v2 改为：发请求前检查 `actual_spent_cny + 本笔请求保守估算 > budget_cap_cny` → 不发送请求、自动停（退出码 3）；响应后只按 usage 实际金额累加，估算永不进入累计；无 usage 失败实际计 0、不留预扣；估算公式、价格与上限 50 元不变。历史账本 `results/llm-2026-12-31/BUDGET_LEDGER.json` 已于 M2 正式跑前迁移 v1→v2：迁移前 `schema=v1`, `conservative_spent_cny=0.776205`, `actual_spent_cny=0.0723846`, `conservative_requests=7`, `actual_responses=5`；迁移后 `schema=v2`, `actual_spent_cny=0.0723846`（仅保留实际累计），旧保守预扣 `0.776205` 元全额冲销（差额 `0.7038204` 元），`actual_responses=5` 与 token 累计（prompt 10173 / completion 486 / cache hit 3712 / miss 6461）保留；迁移前后数值、冲销额与理由写入账本 `migration_history` 与 `notes`，迁移前快照存 `offline/BUDGET_LEDGER-v1-before-migration.json`。预注册第 9 节「保守估算累计口径（预扣）」仅就预算闸记账方式由本勘误替代，估算公式、价格口径与 usage 公式不变。
  - 上述两项修复均在 M2 正式对照开跑前完成；M1 小样本与 M1.5 t01 governed 付费复验均不计入 M2 正式统计。M2 正式跑判据、主/次终点指标、失败规则、系统提示词、模型参数（`deepseek-v4-pro`、thinking 关闭、temperature 0.5、tool_choice auto、max_tokens 1024）、任务集与 checker 期望及 50 元总预算上限均不变。
- 2026-12-31 13:55 CST 勘误 4（M2.5 修复：R2 探索期宽限与证据内容验收；限于 v2 付费运行前落盘提交）：
  - **v1 负结果摘要（完整保留，不改判）**：M2 v1 正式 200 次已验收为「实验执行通过、结果为负」。baseline checker 成功 40/100、governed 27/100，每任务工具调用中位数配对差中位数 0.00；误停 baseline 60/100、governed 73/100；总实际花费 4.607616 元，M1+M1.5+M2 账本 v2 实际累计 4.7196348 元。v1 原始数据、summary 与 `m2/` 归因表保持不变，不覆盖、不改判，也不与 v2 混合统计。
  - **修复 1：R2 探索期宽限（`gateway/rules/no_progress.py`、`gateway/session.py`、`gateway/transport.py`）**。v1 归因确认 12 条 governed R2 误停发生在模型首次远程探测、尚未进入本地 SQLite 正确查询时；原 `NoProgress(window=2)` 只要求相邻两个信息指纹相同，等价于一次无新信息调用后立刻停。改为通用语义：默认无进展窗口 `window=4`（同一状态连续 4 次快照，即当前快照与此前 3 次相同才允许 R2 停机）；R2 信息指纹同时纳入探索状态——`offered` 窗口工具集合（排序后）与运行至此已尝试过的证据生产工具集合（排序后，证据生产工具取自 `config/evidence.json` 各证据类型的 `producers` 并集）；任一集合变化都会改变指纹并重置无进展计数。通用理由：首次跨工具域探测与首次尝试新证据生产工具是探索行为而非停滞；只有窗口稳定、未尝试新证据生产工具且信息状态连续多步不变，重述问题才确实没有进展。真实死循环（同工具同参数仍由 R1 拦截；窗口稳定且连续空结果超过 4 步由 R2 拦截）与对抗型无目标任务（最迟 `max_turns` 结束）仍有界停机。
  - **修复 2：rows 类证据从「查过该表」升级为「交付行满足声明谓词」（`gateway/evidence.py`、`config/evidence.json`）**。证据类型新增声明式 `required_columns`（非空结果每行必须携带的投影列）与 `row_predicates`（逐行求值的通用列谓词：`is_null`/`not_null`/`equals`/`not_equals`/`contains`，支持 `allow_missing`）；证据抽取在既有 tool/producers、args、shape 校验之后增加内容校验，不满足则不计入 evidence，R4 不据此收束，模型可继续修正查询。空行集仍计入证据（问过且不存在也是知识，避免不可答任务耗尽预算）。配置中 8 个 rows 类型均声明必需投影列：`incidents`: `repo` 且 `resolved_at` 谓词 `is_null`（`allow_missing=true`，因 `WHERE resolved_at IS NULL` 但未投影该列的查询仍有效；`SELECT *` 暴露已解决行非空 `resolved_at` 即被拒）；`repos`: `name`；`commits`: `sha, committed_at`；`releases`: `repo, tag, published_at`；`deps`: `repo, package, version`；`maintainers`: `handle, since`；`scans`: `tool, finding, severity, created_at`；`labels`: `label`。校验只读证据配置和工具返回的行内容，不读 checker、不按任务号特判、不写死期望行或期望值。通用理由：表名/行形状只证明跑了带表名的查询，不证明交付行具备回答该证据问题所需的列与语义（全表 dump、缺投影列、子查询文本污染并集均会误判证据完整）。
  - **v2 与 v1 唯一差异**：仅上述 R2 探索期宽限与证据内容验收两处修复及对应测试/配置；任务集、checker 期望、系统提示词、模型参数（`deepseek-v4-pro` / thinking 关闭 / temperature 0.5 / tool_choice auto / max_tokens 1024）、顺序种子 `20261231`、主/次终点判据、失败规则、预算口径与 50 元上限均不改。v2 为整臂重跑：20 任务 × 2 臂 × 5 次 = 200 次，tag=`formal-v2`，原始 runs/calls/轨迹单独落盘于 `results/llm-2026-12-31/`（`*-formal-v2.jsonl`、`traces/llm-formal-v2-*.jsonl`），v2 结果单独统计并与 v1 并列报告；不挑失败例重跑、不覆盖 v1。
  - **确定性复算披露（零付费，旧口径与新口径分开）**：`results/table.md` 的 M0 旧表（182→65 调用、governed 20/20 right、0/20 early、0/20 late）保留不覆盖；M2.5 在 `results/llm-2026-12-31/m25/` 重跑确定性全表得 baseline 182、governed 89 调用、right 14/20、early 0/20、late 6/20（6 条对抗型任务 t02/t16–t20 的 governed 停机由 3 步 R2 变为 7 步 R2，各 +4 调用，checker 全 ok；14 条生产型 R4 结果与旧表逐项一致）。确定性 leave-one-rule-out 消融重跑于 `m25/ablation/`：full_control/without_R1/without_R3/without_R6 为 right 14/20、early 0/20、late 6/20、89 calls、R2=6/R4=14（旧版对应为 20/20 right、0 late、65 calls）；without_R2 两版同为 right 14/20、early 0/20、late 6/20、108 calls（旧版 108 由 6 条对抗型无 R2 跑满出界、新版含 R2 后其余 14 条 R4 相同）；without_R4 新版 right 0/20、early 0/20、late 20/20、103 calls、R1=14/R2=6（旧版 right 6/20、early 0/20、late 14/20、79 calls）；差异全部可归因于 R2 窗口 2→4 使 6 条对抗型运行多走 4 步，证据内容验收未改变确定性计划查询的 R4 命中（生产型 14/14 步数与规则不变）。
  - **回归与预算起步**：先写失败回归测试 `tests/test_m25_regressions.py`（11 tests；改前 6 failures + 1 error，改后 11/11 OK，日志 `results/llm-2026-12-31/m25-tests-red.log`、`m25-tests-green.log`），另更新 `tests/test_rules.py`、`tests/test_evidence.py`、`tests/test_agent_e2e.py`、`tests/test_run_boundary.py` 中受新语义影响的断言/夹具。M2.5 v2 付费运行前账本 v2 实际累计起步 **4.7196348 元**，50 元总上限不变；预算闸触发即停并回报，无权加预算、换模型或降重复次数。
