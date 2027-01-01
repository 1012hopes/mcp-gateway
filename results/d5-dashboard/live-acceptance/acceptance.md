# D5 控制台本机人工验收（2027-01-01）

环境：Windows 本机；网关 `http://127.0.0.1:8765/mcp`（enforce，未重启）；控制台 `http://127.0.0.1:8766/`。
写入均经真实 MCP Streamable HTTP 端点与持久令牌发起（脚本不打印令牌），只写 `var/d1-proxy-allowed/`，未调用付费模型，未改 R1/R2/R3/R5 与密钥保护语义。

## 1. 验收发现并修复的两处问题

### 1.1 轨迹历史行在长生命周期 proxy 文件上跳到新记录上方

真实网关运行中，控制台重启后先给旧行做 prime，旧行没有观测时间，原逻辑按当前 proxy 文件 mtime 作为 `sort_epoch`。同一 proxy 文件追加新调用后文件 mtime 变成最新，旧行 `#11..#1` 整体跳到新观测到的「已批准 / 批准→执行成功」之上（见 `42-after-resend-wide.png`）。

修复：`gateway/console.py` 在 prime 时冻结历史行的排序时间（`_history_sort`），后续追加不再改写旧行排序；历史行仍显示 `#seq` 标签。新增回归测试 `test_history_trace_rows_stay_below_new_observed_calls`，模拟追加后把文件 mtime 拨到未来 30s，旧行仍排在新调用下方。

### 1.2 批准后「抽出」阶段卡片被自身高度塌缩提前裁切

原 CSS：`.approval` 自身 `overflow:hidden`，`leaving` 高度/内外边距从 0.3s 后以 0.34s 收起（飞行 0.62s）。固定框采样显示：

| 点击后实测 | 卡片状态 |
|---|---|
| 523 ms | 完整卡片，tx≈28，h=281，opacity≈0.995 |
| 626 ms | tx≈73 时高度已塌到 108（容器 87），卡片下半被裁成一条 |
| 713 ms | h=41 / boxH=16，基本只剩细条 |
| 829 ms | tx≈483，opacity≈0.37 |

调整：`gateway/console_ui.html` 将 `.approval.leaving` 的高度/边距收起改为延迟 0.58s、时长 0.26s；JS 移除卡片定时从 680ms 调到 900ms（淡出仍 560ms）。飞行全程保持完整卡片，飞出并淡出后列表再平滑补位。

## 2. 修复后真实验收（最终版）

审批：`apr-985e1272f6`；文件 `E:\mcp-gateway\var\d1-proxy-allowed\d5-live-fix-20270101-115259.txt`（76 B，内容一致）。

| 点击后实测 | 探针结果 |
|---|---|
| 118 ms | `enter`，确认浮层 opacity≈0.93，卡片 h=260 |
| 220 ms | 进入 `leaving leaving-right`（已批准绿勾满层） |
| 424 ms | 上抬倾斜：scale 1.0158 / shear 0.0095 / ty −7.2，h=271 |
| 515 ms | 完整卡片飞行：tx 28.3 / ty −12.2 / opacity 0.995 / h=281，绿勾淡出中 |
| 632 ms | 完整卡片：tx 86.8 / ty −16.1 / opacity 0.85 / h=284 |
| 751 ms | 完整加速飞出：tx 269.4 / ty −28.6 / opacity 0.52 / h=291（容器仍 260） |
| 861 ms | 飞行末段：tx 764.4 / ty −62.2 / opacity 0.04 / h=175（开始收起布局，视觉已淡出） |
| 949 ms | tx 790.6 / ty −64 / opacity 0，h=70 收起中 |
| 1174 ms | 卡片已移除，队列回到安静空状态 |

固定框帧：`fix2/frames/h280.png`（绿勾）、`h340.png`（上抬倾斜）、`h400.png`（完整卡片飞行）、`h520.png`、`h640.png`（完整卡片右侧加速淡出）、`h700.png`（已消失、轨迹补位）。
全页：`fix2/50-card-wide-before.png`、`fix2/51-wide-after-approve.png`、`fix2/54-full-final.png`。

批准后立即通过同一 MCP 端点重发同一条写调用：`is_error=false`，返回 `Successfully wrote ...` + `[gateway] approved | rule=R5 | action=approve_execute | approval_id=apr-985e1272f6 | approved_at=2027-01-01T11:53:03+08:00`；文件存在且 76 B 内容逐字节一致，审批凭据一次性消费。

## 3. 轨迹顺序与计数对账（最终）

最终页面（`fix2/54-full-final.png` / `final-ui.json`）与 `/api/state`、`mcpctl status` 一致：

- 今日：总调用 35 / 转发 12 / 缓存回填 4 / 拦截 7 / 待审批 0 / 误伤 0
- 审批队列：pending 0 / approved 0 / denied 3 / consumed 10 / expired 3 / total 16
- 轨迹顶部顺序：`11:53:03 转发 批准→执行成功 d5-live-fix-20270101-115259.txt` → `11:53:03 审批 已批准 apr-985e1272f6` → `11:53:00 审批 待审批 apr-985e1272f6` → 其后才是 `#13..#1` 历史行，旧记录不再浮到新记录上方。
- 现场鉴权：无令牌 `/api/state` → 401；带有效页面令牌 + 外来 Origin → 403；同源 Origin → 200。

## 4. 证据索引

- 修复前两轮：`summary.json`、`summary2.json`、`frames/`、`frames2/`、`40-card-wide-before.png`、`42-after-resend-wide.png`
- 中间时序（延迟 0.4s，仍偏早，未采用）：`fix1/summary3.json`、`fix1/frames/`
- 最终修复后：`fix2/summary3.json`、`fix2/final-ui.json`、`fix2/frames/`、`fix2/50..54*.png`
