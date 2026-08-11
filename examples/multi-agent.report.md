# Token ROI 预算参考与复盘

- 任务：`roi-multi`（token-roi-candidate）
- 规模档位：medium
- 计划阶段：development、audit
- 计划模型席位：未提供
- 预算状态：**not_set**
- 证据置信度：**low**

## 实际成本

唯一汇总口径：input=unknown，cached input=unknown，output=unknown，total=unknown tokens。
真实账单成本：unknown currency（unknown）。
显式价格证据估算：unknown currency（unknown，不替代真实账单）。

分类成本是重叠诊断视图，不能彼此相加：

| 分类 | total tokens | 状态 |
|---|---:|---|
| manager | 110 | derived |
| worker | unknown | unknown |
| development | 286 | derived |
| testing | 330 | derived |
| audit | unknown | unknown |
| verification | 55 | estimated |
| rework | unknown | unknown |
| coordination | 110 | derived |
| context | unknown | unknown |
| handoff | unknown | unknown |
| bootstrap | unknown | unknown |
| artifact_reread | unknown | unknown |

## 模型维度分析

| provider | model_id | version | total tokens | 状态 |
|---|---|---|---:|---|
| claude | claude-example | 1 | 220 | derived |
| generic | generic-model | 1 | 110 | derived |
| k3 | k3-example | 1 | unknown | unknown |
| mimo | mimo-example | 1 | 55 | estimated |
| multica | multi-example | 1 | 330 | derived |
| openhands | oh-example | 1 | 66 | derived |

按模型 × Agent role：

| model_id | version | role | total tokens | 状态 |
|---|---|---|---:|---|
| claude-example | 1 | worker | 220 | derived |
| generic-model | 1 | manager | 110 | derived |
| k3-example | 1 | worker | unknown | unknown |
| mimo-example | 1 | worker | 55 | estimated |
| multi-example | 1 | worker | 330 | derived |
| oh-example | 1 | worker | 66 | derived |

按模型 × Stage：

| model_id | version | stage | total tokens | 状态 |
|---|---|---|---:|---|
| claude-example | 1 | development | 220 | derived |
| generic-model | 1 | coordination | 110 | derived |
| k3-example | 1 | audit | unknown | unknown |
| mimo-example | 1 | verification | 55 | estimated |
| multi-example | 1 | testing | 330 | derived |
| oh-example | 1 | development | 66 | derived |

unknown-model usage：unknown tokens（unknown）。

## 判断

- 未设置预算上限
- Accepted business slice：unknown；slice=unknown；依据：缺少显式 business_acceptance 证据。
- Counter reset：0；counter ambiguity：0；fork/subagent：False。
- Economic A/B eligible：false。原因：本报告只观察一个 stable_task_id，不能自行证明真实独立匹配 A/B；A/B 必须按 stable_task_id 与 accepted business slice 比较，不能按 session/reentry 数量比较；canonical telemetry 不完整；accepted business slice 未得到明确一致确认。

## 建议

- 补齐对应 provider/runtime 的 usage；缺失值继续保留 unknown。
- 如需货币 ROI，提供去重、非重叠且明确分配到 stable task 的真实账单。
- 人工指定 slice ID，并提供带时间、版本和 hash 的一致业务验收证据。
- 如需接入新的 runtime，先提供版本化 telemetry 样本并通过适配器回归。

## 边界声明

- 本报告工具没有管理权限，也不会自行安装或启用其他组件。
- provider、runtime、model 与 agent role 是不同维度；provider-specific token 不强行等同。
- cached input 与累计 input 不直接换算真实费用。
- 模型能力只展示显式、版本化 capability profile 注释，不评分、不调度、不建议自动替换。
- 换新会话是否节省总 Token 尚未证明；单任务数据不能作为经济 A/B。
- 报告不调度 Agent，不唤醒模型，不创建或切换任务，不改变 gate、权限、测试、审计或任务终止。
