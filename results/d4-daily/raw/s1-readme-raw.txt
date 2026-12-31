# 面试宝 · Career Coaching

[![CI](https://github.com/1012hopes/career-coaching/actions/workflows/ci.yml/badge.svg)](https://github.com/1012hopes/career-coaching/actions/workflows/ci.yml)

**一套让"练一次"真正产生下一次进步的 AI 面试训练系统。**

不是"给你打 72 分"那种评分器。它把你的每段经历变成一个可反复打磨的**故事**，
每次作答都记进账本，七维拆开告诉你哪一句讲虚了，并按间隔复习把你推回来再讲一遍。

---

## 主线：四步闭环

```
01 目标岗位  →  02 简历/差距分析  →  03 模拟面试  →  04 复盘
                                                     │
              ┌──── 下一轮计划回流到 03 ←────────────┘
```

| 步 | 目标形态 | 当前入口（阶段 C 后） | 现状 |
| --- | --- | --- | --- |
| 01 目标岗位 | 岗位卡片墙（9 张自拟演示卡 + 粘贴我的 JD 固定第一张） | `/app/practice/jobs`（顶栏「练一次」） | 职级分段（实习/初级/中级）+ 搜索；点卡弹 560px 配置弹层；选岗到开练 2 步（点卡 → 开始面试）；匹配度无真实分析显示「待分析」 |
| 02 简历/差距分析 | Bento 总览（匹配度环/三档计数/下一步 CTA）+ 左「岗位要求」右「你的现状与建议」双栏 + 底部差距清单汇总 | `/app/practice/gap`（简历上传/解析在 `/app/resume`） | 建议标注对照 JD 原句（`requirementCitation.quote` + `fieldPath`），支持采纳/忽略/恢复；保留「规则级差距矩阵，不是模型理解」与「规则模板句」标注；分数仅来自真实 `capabilityAnalysis`（无分析显示「—」） |
| 03 模拟面试 | 01 配置层（轮次/风格/带简历/带差距报告）→ `/app/practice/setup` 只读确认 → 深色 `/app/practice/session` | 选岗墙点卡弹 01 配置层可直接开练（2 步）；或走 `/app/practice/setup` 只读确认页（不重选）进 session | session 为 `data-theme="session"` 深色作用域；顶栏 Stepper compact + 岗位/轮次/风格胶囊 + 「围绕 N 个差距」；提问/作答气泡 + 定性点评卡（不计分）；开场差距焦点仅作元数据标注；逐轮仍携带 `capabilityAnalysis` + `analysisId` |
| 04 复盘 | 复盘 Bento（总分环/维度柱/改进清单）+ 逐题折叠复盘 + 记录列表统计/筛选/趋势 + 场次档案详情 | `/app/practice/review`、`/app/records`、`/app/records/:id`、`/app/plan` | 分工写死：列表=回看、详情=档案、复盘=行动；三处再练入口统一跳 01 配置弹层预填岗位/轮次/风格/focus，自定义 JD 保留原文；映射分标注「前端估算，非后端实测评分」；训练计划唯一源 `trainingPlanService`，展示只读 |

**双入口现状标注（主线 vs advanced）**

- **主线入口**：四步进度骨架常驻（当前步高亮、下一步 CTA 常驻）。01 `/app/practice/jobs` → 02 `/app/practice/gap` → 03 配置层/`/app/practice/setup` → `/app/practice/session` → 04 `/app/practice/review` / `/app/records` / `/app/plan`。四步副标题与编号统一从 `client/src/lib/mainline.ts` 取。
- **advanced 深度入口**：`/app/practice/advanced`（`InterviewWorkflowPage`）已降级为「深度入口」（逐条改写、量化建议、岗位画像），页面顶部明确标注并给回主线 01/02 的入口；它与主线共用 `coachingAnalysisInputs` 输入签名与 `coachingLifecycle.analysis`。
- 故事库 `/app/practice/stories` 保留为「同一个故事讲第二遍」的另一种练法，不再是「练一次」的默认落点。
- 说明：`client/e2e/mainline-four-step.spec.ts` 是 API 边界 Mock 的前端四步走通测试（覆盖选岗→配置层→session 传参、差距双栏采纳/忽略、复盘薄弱项回流、记录薄弱项标签）；主线真实后端链由 `server/test/integration/mainlineGapToAdaptiveDecision.test.js` 覆盖（真实 analyses 矩阵 + opening/reply 决策 + 评测/训练计划，仅外部模型调用走边界桩）。四步走通截图见 [`docs/screenshots/`](./docs/screenshots/)。

---

## 核心功能

| 能力 | 一句话 |
| --- | --- |
| **故事库** | 把你的经历整理成结构化故事（STAR + 反思），从简历一键生成骨架 |
| **同题重答** | 同一个故事讲第 N 遍，每次都有完整记录，可逐次对照"我比上次好在哪" |
| **七维诊断** | 答到点上 / 故事线完整 / 个人贡献 / 结果量化 / 技术正确 / 前后不矛盾 / 表达节奏 |
| **间隔复习** | 按"讲清楚没有"决定复习档位，不是按天数硬推 |
| **工作台"今天"** | 该复习哪条、上次卡在哪一维，一次请求说清 |
| **实时面试** | 场景化追问 + 流式回复 + 语音输入 + 数字人口型 |
| **简历匹配** | 简历 × JD 的能力差距分析、纠正反馈闭环 |
| **社区（冻结）** | 独立数据域的帖子/评论/通知（`community-api` 已冻结，不在默认启动/构建/测试链） |

## 技术亮点

- **三进程拆分**：`server`（网关，唯一对外）/ `ai_scene_service`（模型，Python）/ `client`（React）。挂掉一个不影响其余；`community-api`（社区，数据物理隔离）已冻结，不再属于默认启动链。
- **同题重答的账本模型**：`Attempt` / `Evaluation` / `CapabilityPoint` **只追加不修改**。这是产品护城河，也是所有"第几遍"语义的来源。
- **七维 rubric + 版本化评测口径**：`RUBRIC_VERSION` / `EVALUATOR_VERSION` 分离，口径变更不会污染历史结论，可批量标陈旧后重算。
- **诚实降级**：模型超时明确标记 `degraded: true` / `replyProvider: "local-fallback"`；数字人不可用就写"本地动画模式"，绝不假装在播语音。
- **无状态匿名试讲**：落地页"当场讲一段"不落库、不要 userId，从签名上就杜绝了"匿名写账本"。
- **全链路追踪**：`x-trace-id` 贯穿网关 → FastAPI → SSE 帧。

---

## 快速启动

### 前置依赖

- Node.js **≥ 20**（推荐 22 LTS）
- PostgreSQL **15**
- Python **≥ 3.9**（仅 `ai_scene_service` 需要）
- Redis 可选（没有会降级到内存实现，单机开发够用）

### 一键启动

首次拉代码按下面四步走（前两步只需做一次）：

```bash
# 1. 安装 Node 依赖并构建 shared 契约包（packages/shared/lib 不入仓，需本地生成）
npm install
npm run build:shared

# 2. 创建 Python 虚拟环境并安装 ai_scene_service 依赖
cd ai_scene_service
python -m venv .venv
.venv\Scripts\activate                  # Windows（PowerShell / CMD）
# source .venv/bin/activate             # macOS / Linux（Git Bash 用 source .venv/Scripts/activate）
pip install -r requirements.txt
cd ..

# 3. 初始化数据库（主库必须；社区库仅启用冻结的 community-api 时需要，详见下方「数据库初始化」）
# 4. 配环境并拉起三个进程
node scripts/validate-env.js --scaffold   # 按模板生成 server/.env 等四份，已存在的跳过
node scripts/start-all.mjs
```

脚本会先确认 5432 通不通，然后依次拉起三个进程（server / ai_scene_service / client），探活全绿后打印访问表。
`start-all.mjs` 固定使用 `ai_scene_service/.venv` 里的 Python（Windows 是 `.venv\Scripts\python.exe`，macOS/Linux 是 `.venv/bin/python`），所以第 2 步的虚拟环境必须建在 `ai_scene_service/.venv`。

#### 数据库初始化（前置，必须）

PostgreSQL 15 起来后，先建主库并推 schema（缺了主库 server 起不来）；社区库与社区 schema 仅启用冻结的 `community-api` 时才需要：

```bash
# 1. 建库（主库必须；社区库可选）
psql -U postgres -c "CREATE DATABASE career_coaching;"
psql -U postgres -c "CREATE DATABASE career_coaching_community;"   # 仅启用冻结的 community-api 时需要

# 2. 主库 schema（server，必须）
cd server
npx prisma generate
npx prisma db push          # 开发用；生产用 npx prisma migrate deploy
cd ..

# 3. 社区库 schema（community-api，冻结可选）
cd community-api
npx prisma generate
npx prisma migrate deploy
cd ..
```

> 完整部署/排错口径见 [`docs/DEPLOYMENT.md` §2.3](./docs/DEPLOYMENT.md#23-数据库初始化)。

### 五分钟看到完整闭环

起完服务之后**别急着点页面**——先跑这一条命令，它会把产品想让人走的那条路真走一遍：

```bash
node scripts/walkthrough-seed.mjs
```

它做的事（幂等，重复跑只会复用已有数据）：

| 步骤 | 发生了什么 |
| --- | --- |
| 1 | 登录 `walkthrough@example.com`，没有就注册 |
| 2 | 建一个故事：**把慢查询从 3.2 秒压到 180 毫秒**（STAR + 反思 + 能力标签） |
| 3 | 讲**第一遍**——只有结论、没有过程和数字，这是大多数人第一次讲的真实状态 |
| 4 | 讲**第二遍**——补上定位手段、具体动作、量化结果 |
| 5 | 生成两遍之间的对照，并打印工作台首屏（`GET /api/coaching/today`） |

跑完打开 <http://localhost:5173>，用 `walkthrough@example.com` / `Walkthrough123!` 登录：
故事库里有这条故事，工作台首屏会直接把它摆成"今天练这个"，点进去就能看到两遍之间的逐维对照。

这条闭环是整套系统的立论：**同一个故事讲第 N 遍，每一次都有账本，能逐维对照"我比上次好在哪"**。
想换个身份从零走一遍，跑之前设一个别的 `DEMO_EMAIL` 即可。

#### 点完六步，你应该看到什么

上面那条命令灌的是数据；下面这六步才是产品本身。每一步都给出**实测抓到的原文**，对不上说明环境有问题。

| # | 操作 | 你应该看到（实测原文） |
| --- | --- | --- |
| 1 | 打开 <http://localhost:5173> | 首页大标题：**不是多做几道题，<br>而是把一次练习真正走完。** |
| 2 | 点「登录」，用 `walkthrough@example.com` / `Walkthrough123!` | 登录页大标题：**继续这个故事，而不是重新开始**；主按钮「登录并进入工作台」 |
| 3 | 自动进入工作台 | 首屏把刚灌的那条故事摆成"今天练这个"，带进度与上次结论 |
| 4 | 点「练一次」 | 练习设置页大标题就是场景名：**技术面试**；主按钮「开始练习」（岗位、轮次、麦克风都收进「更多设置」） |
| 5 | 开始练习，讲一段再点「发送回答」 | 作答页大标题：**我们先从最相关的一段经历开始。你直接讲你做过什么、为什么这么做，最后拿到了什么结果。** 提交后同一位置换成面试官的追问 |
| 6 | 点「结束练习」（确认框：**确认现在结束本场面试吗？系统会立即收尾，并开始生成正式复盘。**） | 自动跳到 `/app/practice/review?sessionId=…`，顶上是**这一遍的复盘**与「你这次讲「技术面试」，得了 **N** 分」——分数由七维评测折算，**不会再是 0**，页面文案全中文 |

> 第 6 步是本轮修过的两个真实缺陷：复盘一度恒为 404（`deps.store` 是 Proxy、对象展开拿到零个键，静默退回 legacy），
> 修好后又发现分数恒为 0（评分只读 `textMetrics`，而库里只有 `answerEvaluation`）。两处都已补回归测试。

### 用 make（可选，但推荐）

装了 GNU make 的话，上面这些命令都有短名字，`make help` 能列出全部：

```bash
make install     # npm install
make env         # 生成缺失的服务级 .env
make dev         # 起整套开发环境（= node scripts/start-all.mjs）
make seed        # 灌一份演示数据（= node scripts/walkthrough-seed.mjs）
make test        # 全量后端测试
make verify      # 提交前：类型 + 测试 + 构建
make clean       # 删构建产物与缓存
```

没装 make 不影响使用：每个目标都对应 [Makefile](./Makefile) 里的一条 `npm`/`node` 命令，
直接跑那条等价。Windows 装 make 最省事的办法是 `winget install ezwinports.make` 或走 Git Bash 的 MSYS2。

### 环境变量放哪里

这套系统默认三个进程（外加冻结、默认不启动的 `community-api`），**每个读自己目录下的 `.env`**；根目录的 `.env` 只被 docker compose 用来做变量替换。所以配置要分别落到：

| 进程 | 文件 |
| --- | --- |
| Node 网关 / worker | `server/.env` |
| community-api（冻结，可选） | `community-api/.env` |
| 前端（只认 `VITE_` 前缀） | `client/.env` |
| Python AI 服务 | `ai_scene_service/.env` |

| 模板 | 用途 |
| --- | --- |
| [`.env.development.example`](./.env.development.example) | 开发最小集（29 行），带 `#@file` 标记，`--scaffold` 靠它分发 |
| [`.env.production.example`](./.env.production.example) | 生产必需项 + 安全基线 |
| [`.env.full.example`](./.env.full.example) | 248 行全量清单，当字典查 |

```bash
node scripts/validate-env.js                        # 校验当前配置
node scripts/validate-env.js --mode production      # 生产口径（更严）
node scripts/validate-env.js --file X --mode production --allow-placeholders
```

### 访问地址

| 入口 | 地址 |
| --- | --- |
| 前端 | http://localhost:5173 |
| API 网关 | http://localhost:4000/api |
| **API 文档（Swagger）** | http://localhost:4000/api-docs |
| FastAPI | http://localhost:8000 |
| **FastAPI 文档** | http://localhost:8000/docs |
| 社区 API（冻结，默认不启动） | http://localhost:4300/api/v1 |

> 浏览器里一律用 `localhost`，别写成 `127.0.0.1`（前端与本地服务的 CORS/回调按 `localhost:5173` 配置；
> 命令行里 `127.0.0.1:4000` 是通的，服务端不挑）。

### 分开起

```bash
npm run dev -w server         # 网关 4000
npm run dev -w client         # 前端 5173
cd ai_scene_service && .venv\Scripts\python -m uvicorn main:app --reload --port 8000
# 以下仅冻结的社区服务需要时显式启用：
# npm run build -w community-api && npm run dev -w community-api
```

各模块的细节看自己的 README（见下方导航）。

---

## 项目结构

```
Career Coaching/
├── client/                 React 18 + TS + Vite 前端（51k 行）
│   ├── src/
│   │   ├── pages/          37 个页面（工作台/面试/故事库/社区…）
│   │   ├── components/     108 个组件，28 个子目录
│   │   ├── hooks/          语音输入、播放管理、实时反馈
│   │   ├── store/          Zustand slices
│   │   ├── lib/            API 客户端、协议解析、数字人适配
│   │   └── context/ themes/ styles/
│   └── e2e/                Playwright 用例（5 个 spec）
│
├── server/                 Node/Express 网关（57k 行 JS，109 个接口）
│   ├── src/
│   │   ├── routes/         10 个路由文件
│   │   ├── services/       ai / coaching / interview / knowledge / voice / emotion / governance
│   │   ├── middleware/     鉴权、限流、错误处理、请求日志
│   │   ├── ws/             实时面试 WebSocket（/ws/scenes）
│   │   ├── workers/        知识库入库、复习提醒
│   │   └── utils/          日志、追踪、校验
│   ├── prisma/             schema + 11 个迁移
│   └── test/               167 个测试文件（node:test）
│
├── ai_scene_service/       FastAPI 模型服务（10k 行 Python）
│   ├── main.py             app 组装 + 中间件
│   ├── interviewer_agent.py 面试官人格引擎（6k 行）
│   ├── scene_api.py        场景 CRUD / 模拟
│   ├── evaluation_api.py   评测
│   ├── auth_api.py         内部认证
│   └── coaching_contracts.py 契约导出
│
├── community-api/          NestJS 社区服务（已冻结，独立库 + BullMQ，不在默认链）
├── packages/shared/        @mianshibao/shared —— 前后端共用契约类型
├── deploy/                 阿里云 / 公网 / Caddy 部署资产
├── scripts/                一键启动、演示数据、体检脚本
├── docs/                   架构、接口、部署、评测口径等文档
└── artifacts/              构建与验收产物
```

---

## 核心模块导航

| 模块 | 一句话职责 | 文档 |
| --- | --- | --- |
| `client` | 全部 UI 与交互，只跟网关说话 | [client/README.md](./client/README.md) |
| `server` | 唯一公网入口：鉴权、限流、编排、落库 | [server/README.md](./server/README.md) |
| `ai_scene_service` | 面试官人格、场景生成、评测、流式回复 | [ai_scene_service/README.md](./ai_scene_service/README.md) |
| `community-api` | 社区数据域，独立数据库与队列（**已冻结**，默认 dev/build/test 链不包含） | [community-api/README.md](./community-api/README.md) |
| `packages/shared` | 前后端共享的契约类型与归一化函数 | [packages/shared/README.md](./packages/shared/README.md) |
| 整体架构 | 为什么这样切、一次请求怎么流 | [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) |
| 接口契约 | 109 + 24 + 25 条接口、错误码 | [docs/API_CONTRACTS.md](./docs/API_CONTRACTS.md) |
| 日志 | 三个进程同一种行格式、traceId 怎么串起来 | [docs/LOGGING.md](./docs/LOGGING.md) |

**依赖方向（不可逆转）**

```
client ──HTTP──> server ──HTTP──> ai_scene_service
community-api <──HTTP── client   （冻结，默认不启动）
                     └── 共享类型: packages/shared
```

`client` 里出现 `localhost:8000`（直连 FastAPI）一律是 bug。
`ai_scene_service` 不碰主库写入，`community-api` 不碰主库。
默认 dev/build/test 链不包含 `community-api`：需要时用 `npm run dev:community-api`、`npm run build:community-api`、`npm run test:community-api`、`npm run verify:community-api` 显式调用。

---

## 开发指南

### 加一个后端接口

1. 在 `server/src/routes/<域>Routes.js` 加路由，**必须**挂 `authGuard` 与 `validate*`；
2. 业务逻辑放 `server/src/services/<域>/`，不要在路由里写；
3. Zod schema 统一放 `server/src/utils/validators/`；
4. 补测试到 `server/test/routes/` 或 `server/test/services/`；
5. 更新 [`docs/API_CONTRACTS.md`](./docs/API_CONTRACTS.md) —— schema 变了就是契约变了。

错误一律 `throw createHttpError(status, "中文人话")`，不要自己 `res.status().json()`。

### 加一个前端页面

1. `client/src/pages/` 新建，路由在 `client/src/lib/routes.ts` 注册；
2. 数据请求走 `client/src/lib/api.ts`（或 `coachingApi.ts`），不要裸 `fetch`；三个 API 客户端的分层见 [`client/src/lib/api-modules.md`](./client/src/lib/api-modules.md)；
3. 状态放 `client/src/store/` 的 slice；
4. 组件放 `client/src/components/<域>/`。

### 跑测试

```bash
npm run verify                # 类型 + 全量测试 + 全量构建（提交前必跑）

npm run typecheck             # shared + client 两个包类型检查
npm run test:all              # server 全量 + 评测脚本（不含冻结的 community-api）
npm run test:coaching -w server      # 只跑教练闭环
npm run test:unit -w client          # 前端单测（Vitest + jsdom）
npm run test:e2e -w client           # Playwright
npm run build:all             # shared + client
npm run verify:community-api  # 冻结社区服务单独校验（typecheck + test + build）
```

前端单测的配置在 `client/vitest.config.ts`（**独立于** `vite.config.ts`，免得为了跑测试动到生产构建）：
jsdom 环境、`src/**/*.test.{ts,tsx}`、排除 `e2e/` 与 `scripts/`，并加载 `client/src/testSetup.ts`
打开 React 18 的 `IS_REACT_ACT_ENVIRONMENT`。测试文件统一放在同级 `__tests__/` 目录下。

> 本仓库不用 `@testing-library`，沿用既有的 `createRoot` + `act` + `node:assert/strict` 风格；
> 新增测试直接写文件即可，不用再往脚本里加白名单。

### 提交规范

提交信息由 `commitlint` + `husky` 在 `git commit` 时校验（配置在
[`commitlint.config.cjs`](./commitlint.config.cjs)，钩子在 `.husky/commit-msg`）：

```
<type>(<scope>): <subject>

feat(server): 统一三端日志格式并让 traceId 贯穿请求链路
fix(client): 修复断线重连后录音按钮卡在禁用态
algo: 补齐竞赛子项目的复现脚本
```

| type | 什么时候用 |
| --- | --- |
| `feat` | 新增功能 |
| `fix` | 修 bug |
| `docs` | 只改文档 |
| `style` | 只改格式（空格、分号、排版），不改行为 |
| `refactor` | 重构，行为不变 |
| `test` | 只改测试 |
| `chore` | 构建、依赖、脚手架 |
| `algo` | 算法模块的实验与产出 |
| `ui` | 纯视觉调整（与 `style` 的区别：`style` 不动观感） |

规范由钩子强制，绕不过去也没必要绕：标题写清楚，三个月后查 `git log --grep` 才有用。
确实需要跳过（例如修冲突时的中转提交）用 `git commit --no-verify`，但别养成习惯。

### 代码规范

- **提交信息**：见上节，type 白名单在 `commitlint.config.cjs`。
- **注释**：写"为什么这么做"，不写"这行做了什么"。删掉注释会让后人踩坑的地方才值得写。
- **禁止**静默降级：降级必须显式标记（`degraded: true`）并在 UI 上说出来。
- **禁止**为了通过测试而放宽断言；测试写死数据版本号的，改成引用常量。
- 不新增依赖前先问：能不能用现有的？`client` 的依赖有契约校验（`verify:dependencies`）。

---

## 部署

- 本地/容器/生产三条路 + 排错手册：[`docs/DEPLOYMENT.md`](./docs/DEPLOYMENT.md)
- 阿里云专用资产：[`deploy/alicloud/`](./deploy/alicloud/)
- 公网版编排：[`deploy/public/`](./deploy/public/)

一句提醒：`docker compose` 里 `server` 映射 **3000**，本地是 4000；Compose 三份（主/变体/可选）、端口双口径与 env 对齐清单见 [`docs/CONFIG-MAP.md`](./docs/CONFIG-MAP.md)。

---

## 文档地图

| 想知道 | 看 |
| --- | --- |
| 系统怎么切的、数据怎么流 | [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) |
| 某个接口收什么、返什么、错什么码 | [docs/API_CONTRACTS.md](./docs/API_CONTRACTS.md) |
| 怎么部署、怎么排错 | [docs/DEPLOYMENT.md](./docs/DEPLOYMENT.md) |
| 配置地图（Compose/端口/env 对齐清单） | [docs/CONFIG-MAP.md](./docs/CONFIG-MAP.md) |
| 七维评分怎么设计的 | [docs/coaching-evaluation.md](./docs/coaching-evaluation.md) |
| RAG 怎么搭（40 KB 全流程） | [docs/rag-deployment-runbook.md](./docs/rag-deployment-runbook.md) |
| Swagger / OpenAPI 入口 | [docs/API_REFERENCE.md](./docs/API_REFERENCE.md) |
| 2026-12 瘦身移出的材料与归档去向 | [docs/slimming-moved-manifest.md](./docs/slimming-moved-manifest.md) |
| 全部文档怎么分类、旧文档在哪 | [docs/README.md](./docs/README.md) |
| 2026-11-07 这轮工程化改造做了什么 | [docs/archive/IMPROVEMENTS-2026-11-07.md](./docs/archive/IMPROVEMENTS-2026-11-07.md) |

---

## 许可证

内部项目，未开源。
