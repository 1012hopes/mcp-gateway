## 5.1 v1 → v2 关键变化

- **主终点 checker 成功率**：baseline 40/100 → 40/100（不变）；governed 27/100 → 40/100（+13 个百分点，追平 baseline，未超过）。配对差中位数两版均为 0.00（IQR v1 1.00 → v2 1.25，n=20），无变化；不报 p 值、不宣称显著。
- **调用与成本**：全实验总工具调用（steps 求和）888 → 1060（baseline 485→558，governed 403→502）；模型请求 709 → 800（baseline 409→432，governed 300→368）。总 prompt tokens 1,289,793 → 1,437,486（hit 1,018,240→1,132,032，miss 271,553→305,454），总 completion tokens 68,821 → 78,779；总 actual usage 成本 4.607616 → 5.215728 元（baseline 2.795201→2.963962，governed 1.812415→2.251766）。保守估算口径（不入账本、不参与预算闸）合计 63.683595 → 71.055783 元。governed 成本 +24.2% 主要与 R2 不再提前停机后多跑步骤一致（governed 总工具调用 +99、模型请求 +68、natural stop 29→55、max_turns 0→5）；baseline 配置完全未变也出现 +6.0% 成本、工具调用 +73、模型请求 +23，属于采样随机波动。
- **误停构成**：baseline early 60/100 不变（自然停 98→90、max_turns 1→9、parse_failure 1→1，全部模型问题）；governed early 73/100 → 60/100。governed halt 构成：v1 R2=34（其中12条规则问题）、R4=34（其中10条证据模型问题）、R1=3、none=29；v2 R2=0、R4=38（其中4条早停 checker 失败归证据模型问题）、R1=2、none=60。v2 三分类：baseline 60/60 模型问题；governed 规则问题 0、证据模型问题 4、模型问题 56。未再出现 R2 规则误停，但 R2 在 v2 全程 0 命中。
- **最终文本答对但 checker 不过**：baseline 34 条、governed 30 条（v1 为 37/13），继续单列标注、不改判；口径同 v1：只看最终文本语义是否答对，与 checker 证据/列/投影失败分开。

## 5.2 哪些变化可与两处修复对应

同任务同重复号对比（跨 v1/v2 对照，仅作机制验证，不当作因果唯一证明）：

- **R2 修复对应变化**：v1 归因的 12 条 governed R2 规则早停中，v2 有 11/12 在相同 task-repeat 对上 checker 通过（t02 r3/r4、t03 r2、t05 r3、t09 r2、t10 r1/r3/r4/r5、t11 r2、t13 r1，其中 t02 r4 为 right，其余 10 条为 late）；t02 r1 在 v2 为自然停但仍 early（checker 失败，模型未问 SQLite incidents 主题）。v1 governed 的 R2 命中 34 次 → v2 0 次，governed 早停 73→60；这是 R2 探索期宽限与探索状态指纹直接起作用的形态。代价是 R2 在 v2 真模型运行中完全没有触发，窗口/探索指纹较宽；对抗型无目标任务现在更多依赖自然停或 max_turns 收尾（governed max_turns 0→5，baseline 1→9）。
- **R4 证据内容验收对应变化**：v1 归因的 10 条 governed R4 证据模型误停中，v2 有 6/10 在相同 task-repeat 对上 checker 通过（t11 r3/r4/r5、t15 r2/r3/r4，均 late）；t01 r2、t11 r1 在 v2 变为合法证据下的自然停但最终文本/答案仍 early，t15 r5 自然停仍 early；t15 r1 仍被 R4 早停（incidents 未解决行 + repos 全表后派生集合未交付）。v1 的 R4 证据误停形态（incidents 全表 SELECT * 暴露已解决行、maintainers 只投影 repo、repos 结果被子查询里的 incidents 文本污染并集）在 v2 不再被计为证据；t11 与 t15 的 R4 通过率较 v1 明显恢复。
- **修复未覆盖的证据模型残留**：v2 的 4 条 R4 checker 失败早停（t03 r1、t08 r4、t13 r3、t15 r1）仍属证据模型问题：t03/t08/t13 分别是 releases/labels/commits 的全表或 LIMIT 截断结果，只靠「必需列集合 + 简单行谓词」无法证明行集合完整或过滤正确；t15 r1 是只验基础表行、不验派生集合（无 open incident 的 repos）。这说明本轮 R4 修复解决了 v1 已归因的三个具体形态，但 rows 证据的内容验收仍是列/行级谓词，不是完整 SQL 语义/派生集合校验，不能把 v2 failure 归为已全部解决。该限制已在 v2 结果中如实呈现，不改判。

## 5.3 哪些变化不能归因于修复（采样波动）

- baseline 臂两版配置、提示词、任务、模型参数、种子完全相同，v1 与 v2 的 checker 成功同为 40/100，但自然停 98→90、max_turns 1→9、成本 2.795201→2.963962、工具调用 485→558、模型请求 409→432、部分任务单次结果翻转；这直接证明在 temperature=0.5 下存在不可忽略的 run-to-run 波动。
- 因此 v2 governed 的净 +13 不能全部拆成「修复带来的确定收益」：除上述 17 个 v1 误停 task-repeat 在 v2 转通过（11 R2 + 6 R4）外，也有部分 v1 governed 通过的任务-重复对在 v2 由于采样/模型自然停或 max_turns 而失败；同时 v2 governed 新增的早停多数是无规则触发的自然停/max_turns 模型问题（54 条 none 早停），以及 4 条残余证据模型问题。
- R2/R4 修复后的统计量均只基于 100 条/臂计划运行，不报 p 值、不宣称显著；v1 与 v2 是两次独立 200 次运行，不合并、不互相覆盖。旧确定性 M0 口径（182→65、20/20、0/20 early）与真 LLM 口径分开，M2.5 确定性复算（182→89、14/20、0/20 early、6/20 late）已在勘误 4 披露并归因于 R2 窗口 2→4。
