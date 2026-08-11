# 指标定义

## 证据状态

- `measured`：provider/runtime 直接给出的计数，或可核验的真实账单。
- `derived`：仅由已知值做确定性计算，并保留推导语义。
- `estimated`：基于显式假设的估算。聚合后仍是 estimated，不能升级为 measured。
- `unknown`：缺失、冲突、陈旧、语义不明或不能安全合并。值为 `null`。

任何必需观测为 unknown，对应 aggregate 就是 unknown。报告可同时展示 `known_sum`，但它只是已知部分，不是总量，也不能用于宣布预算未超支。

## Token 指标与厂商扩展

统一核心只比较 `input_tokens`、`cached_input_tokens`、`output_tokens` 和派生的 `total_tokens`。provider-specific 字段保存在 `provider_specific_usage`，例如 cache creation、reasoning 或 tool token。除非适配器有版本化、可核验证据，不把不同厂商字段强行映射成同一个经济含义。

`total_tokens` 只在 input 与 output 都已知时计算。cached input 单独展示。`input_includes_cached` 时必须满足 `cached_input_tokens <= input_tokens`，否则整个 observation 为 unknown。货币估算必须由事件显式声明 `bucket_semantics=input_excludes_cached|input_includes_cached`、语义版本和来源；unknown 时不估价。

## 模型维度

每个 usage event 独立记录 provider、runtime、model_id、model_version、agent role、stage、session lineage、调用/来源事件 ID 和发生时间。报告提供 by_model、by_model × role、by_model × stage 三个非加总诊断视图；unknown model 单列。相同 session 内模型发生变化时，保留切换时间、前后模型和各自 usage，不能把多模型成本归成单模型。

## Usage semantics

- `event_delta`：该事件自身的增量，可直接进入 canonical aggregate。
- `cumulative_counter`：同一 `stable_task_id + provider + runtime + session_id + counter_domain_id + reset segment` 内，按显式 sequence 将首条作为基线、后续计算差值。计数下降或 reset ID 改变会开启新 segment。
- `terminal_total`：该 session/run 的终态总量。计数域由 `stable_task_id + provider + runtime + session_id + counter_domain_id` 确定；每条都必须有非空、唯一 snapshot ID 和整数 sequence，同域只取可证明最新的一条。即使只有一条，缺 identity/domain/order 也隔离为 unknown，绝不求和。
- 同一 session 出现多种 `usage_semantics` 时，除非未来版本增加并验证显式 disjoint coverage 关系，否则相关 observation 为 unknown。v0.4 不推测不同或缺失 domain ID 的 `event_delta` 是否已包含在 `terminal_total`。
- `usage_attribution_scope=event_dimensions` 才允许按 model/role/stage 分账。`counter_domain` 或 `unknown` 只支持其明确覆盖的维度；跨模型累计或终态总量缺少增量归属时，模型切片为 unknown。

缺少 counter domain 或 sequence 会记录 ambiguity、将该域 usage 置为 unknown 并降低 confidence。跨 provider、runtime、session 或 stable task 永远不做差；terminal snapshot 也不跨这些边界覆盖。

## 时间口径

`occurred_at`、账单区间、价格有效期、验收与四轴时间必须是 timezone-aware ISO 8601，并在归一层转为 UTC。naive/invalid 时间不可参与经济计算；future evidence 不在当前 `evidence_as_of` 生效，显式 `valid_until` 已过期则 stale。`evidence_as_of` 自身无效时，相关经济证据整体 fail-closed 为 unknown/rejected。

## Stable task 与 lineage

`stable_task_id` 是跨 session/run 的汇总键。`session_id`、`parent_session_id`、`forked_from_id` 和 `lineage_type` 只描述执行血缘。subagent/fork 可诊断，但不是独立经济样本。

A/B 按匹配的 stable task 和同一 accepted business slice 比较，不按某个工具的 session、turn、reentry 或 run 数量比较。

## 业务验收 tri-state

- `true`：人工指定的 slice 有显式、未过期且一致的 true 证据。
- `false`：人工指定的 slice 有显式、未过期且一致的 false 证据。
- `unknown`：accepted 缺失，slice 未指定或多义，证据时间/版本/hash 缺失，证据过期，或多份证据冲突。

验收证据至少带 `slice_id`、`evidence_at`、`evidence_version` 和 `evidence_hash`。陈旧性由显式 `valid_until` 与报告 `evidence_as_of` 比较，不凭主观阈值猜测。

## Confidence

- `high`：canonical telemetry、账单/预算、指定 slice 验收和四轴证据完整、新鲜且无冲突，并且没有 lineage/reset/terminal snapshot 歧义。
- `medium`：核心数值可计算，但账单 unknown、验收/四轴不完整，或存在已经显式处理的 lineage/reset。
- `low`：canonical usage、预算结论或存在货币预算时的账单为 unknown，或者 counter 顺序/reset segment 有歧义。

Confidence 是证据质量，不是业务 ROI 结论，也不授予任何执行权限。
