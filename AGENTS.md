# 投资研究 Harness — Agent 指南

## 工作边界

[仓库入口](README.md)汇总目录、安装、诊断和组合命令。研究由 Agent 自主判断，程序只处理确定性事务与计算。
[工作提示和模板](playbook/README.md)可以组合、跳过或改写。测试与校验用于诊断，不作为研究发布门禁。

- 上下文用于扩展思考。没有字符、事实或文件数量预算。用 `rg`、索引、tags 和链接寻找线索，必要时分批阅读完整 thesis、归档、其他公司案例、复盘和原始来源。摘要不能代替原文。
- 围绕决定价值的问题组织研究，追随意外证据，允许跨领域推理和新框架，保留不确定性。Markdown 为主，不强制结构化或程序评分。
- 独立量化研究、回测数据与模拟账本归同级 `../Quant-Research/`，从其 README 进入，不套用主观多头框架。

## 阅读与核验

- 公司研究可从 [研究思想](research/context.md)、私有 `research/INDEX.md`、公司摘要和 `current.md` 开始。宏观观察见[工作提示](playbook/workflows/macro-observation.md)。
- 组合复盘与仓位决策可读 [组合原则](portfolio/principles.md)与私有 `portfolio/LOG.md`。参考[组合状态契约](playbook/contracts/portfolio-state.md)。
- 公共估值数据、预期与情景假设归 Research。个人数量、成本、盈亏、权重和交易规模归 Portfolio。纯公司研究通常先独立判断以减少锚定，仓位决策可以结合两个事实域并分述理由。
- 重要事实保留来源、时点、期间和定位，区分报告、guidance、consensus、假设和推断。旧观点、历史输出和组合行情不能单独证明当前研究事实。缺失或冲突要说明，不能凭记忆补齐。
- [冻结的 facts/sources](playbook/contracts/research-facts.md) 可直接阅读。新研究无需补录，来源写入正文或 `source_docs/`。原始来源不静默覆盖，修正时保留原因和新来源。

## 写入与记录

| 产物 | 位置 |
|---|---|
| 公司 thesis 新版本 | `research/coverage/{SYMBOL}/vN_YYYY-MM-DD.md`，并改写 `current.md` |
| 被替代的旧版本 | 该公司 `archive/versions/`；已完成的单次报告放 `archive/notes/` |
| 公司专属补充分析、跟踪笔记 | 该公司 `research_notes/`；持续验证点写 `tracking.md` |
| 跨公司想法、框架、类比 | `research/topics/`，并在 `research/INDEX.md` 专题表补一行 |
| 宏观观察 | `research/macro/`，并更新其 `current.md` |
| 组合复盘、对账 | `portfolio/reviews/YYYY/` |
| 决策 / 成交说明 | `portfolio/decisions/` / `portfolio/executions/` |
| 重要组合或研究活动 | 在 `portfolio/LOG.md` 追加一行 |

- 同一事实只手工维护一处。按 [Research 约定](research/README.md)维护唯一版本指针 `current.md`，同步变化的摘要。新增公司在索引补行，升版无需改索引。版本、截至日、估值状态等易过期信息留在正文。
- 通过 `harness.portfolio` 记录成交、现金流和期权状态，不用临时 SQL 修改。报价只用 `scripts/refresh_quotes.py` 刷新。改记账、费用归属或已实现盈亏报表后按[账本回归](playbook/workflows/ledger-regression.md)在真实账本副本验证。
- 没有用户明确确认和外部执行证据，不能下单或暗示交易已经执行。

## 默认写作语言

面向用户的回答，以及新生成或更新的研究、摘要、状态说明、事实、来源说明、复盘和组合报告，默认使用简体中文。Ticker、ID、字段名、文件名、原始指标和必要专业术语可以保留英文。只有用户明确要求时才切换主要语言。
