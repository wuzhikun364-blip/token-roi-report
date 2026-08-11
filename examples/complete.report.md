# Token ROI 预算参考与复盘

- 任务：`roi-demo`（token-roi-candidate）
- 规模档位：small
- 计划阶段：development、testing
- 计划模型席位：manager:gpt-example、worker:gpt-worker
- 预算状态：**within**
- 证据置信度：**high**

## 实际成本

唯一汇总口径：input=2,500，cached input=1,600，output=270，total=2,770 tokens。
真实账单成本：1.25 USD（measured）。
显式价格证据估算：unknown currency（unknown，不替代真实账单）。

分类成本是重叠诊断视图，不能彼此相加：

| 分类 | total tokens | 状态 |
|---|---:|---|
| manager | unknown | unknown |
| worker | 790 | derived |
| development | unknown | unknown |
| testing | 790 | derived |
| audit | unknown | unknown |
| verification | unknown | unknown |
| rework | unknown | unknown |
| coordination | unknown | unknown |
| context | unknown | unknown |
| handoff | unknown | unknown |
| bootstrap | unknown | unknown |
| artifact_reread | unknown | unknown |

## 模型维度分析

| provider | model_id | version | total tokens | 状态 |
|---|---|---|---:|---|
| codex | gpt-worker | 2026-08 | 790 | derived |
| codex | unknown | unknown | unknown | unknown |

按模型 × Agent role：

| model_id | version | role | total tokens | 状态 |
|---|---|---|---:|---|
| gpt-worker | 2026-08 | worker | 790 | derived |
| unknown | unknown | unknown | unknown | unknown |

按模型 × Stage：

| model_id | version | stage | total tokens | 状态 |
|---|---|---|---:|---|
| gpt-worker | 2026-08 | testing | 790 | derived |
| unknown | unknown | unknown | unknown | unknown |

unknown-model usage：unknown tokens（unknown）。

## 判断

- 实际 2770 tokens 未超过预算 10000
- 真实账单 1.25 USD 未超过预算 2 USD
- Accepted business slice：true；slice=slice-1；依据：指定 slice 的显式、未过期且一致的验收证据。
- Counter reset：0；counter ambiguity：0；fork/subagent：False。
- Economic A/B eligible：false。原因：本报告只观察一个 stable_task_id，不能自行证明真实独立匹配 A/B；A/B 必须按 stable_task_id 与 accepted business slice 比较，不能按 session/reentry 数量比较。

## 建议

- 如需接入新的 runtime，先提供版本化 telemetry 样本并通过适配器回归。

## 边界声明

- 本报告工具没有管理权限，也不会自行安装或启用其他组件。
- provider、runtime、model 与 agent role 是不同维度；provider-specific token 不强行等同。
- cached input 与累计 input 不直接换算真实费用。
- 模型能力只展示显式、版本化 capability profile 注释，不评分、不调度、不建议自动替换。
- 换新会话是否节省总 Token 尚未证明；单任务数据不能作为经济 A/B。
- 报告不调度 Agent，不唤醒模型，不创建或切换任务，不改变 gate、权限、测试、审计或任务终止。
