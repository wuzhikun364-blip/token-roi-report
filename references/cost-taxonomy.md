# 成本分类

报告提供两个可重叠视图。

## 角色视图

- `manager`：编排、判断、审理相关模型 usage。
- `worker`：实现、采集或执行证据工作的模型 usage。

## 活动视图

- `development`：实现与本地迭代。
- `testing`：自动或人工测试。
- `audit`：独立审计或复核。
- `verification`：读回和证据确认。
- `rework`：失败、拒收后的修正。
- `coordination`：路由、等待、交接沟通。
- `context`：有明确计量证据的上下文继承或压缩开销。
- `handoff`：交接材料的生成或消费。
- `bootstrap`：新 session/runtime 恢复任务状态。
- `artifact_reread`：再次读取已经处理过的 artifact。

同一 observation 可同时属于 worker 和 testing。因此分类值不能相加；canonical aggregate 会在事件去重和 counter reset 分段后，把每个 usage observation 只计一次。

## 货币成本

货币结论只接受真实账单，且必须包含：

- 唯一 `bill_id`；
- 明确的 `stable_task_id` allocation；
- `billing_source` 与 `pricing_version`；
- `currency`、有限且非负的 `amount`；
- `period_start` 与 `period_end`；
- 原始证据路径/URI、SHA256 和采集时间。

相同 bill ID 的完全重复记录只计一次；内容冲突则拒绝。相同 source、currency、stable task 的账期重叠不自动相加，货币成本保持 unknown，等待权威 allocation。NaN、Infinity、负数或空标识直接拒绝。

Token、cached input 比例、无版本/无生效时间的价目表或累计 input counter 都不能单独生成真实费用。money budget 只在同时提供币种时有效；账单与预算币种不一致时预算状态为 unknown。

人工显式提供的价格证据只有在 pricing ID、provider、model_id、pricing version、生效起止时间、币种、input/cache/output 单价及 `pricing_scope` 完整时，才能从对应历史 usage 派生 `estimated` 金额。scope 必须显式覆盖会影响费率的 model version、service tier、endpoint、batch mode、region 等维度；匹配维度缺失或多义即 unknown。usage 还必须有版本化的 input/cache bucket semantics，不能根据累计值猜测是否包含 cache。估算与真实账单的 `measured` 金额分栏展示，不参与货币预算判定，也不得冒充账单。
