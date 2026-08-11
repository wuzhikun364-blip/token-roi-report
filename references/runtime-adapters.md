# Runtime adapter contract

## 统一输出

每个应观测 usage 的运行事件都输出一条 normalized event，至少包含：

- 任务与执行：输入须有 `task_allocation.stable_task_id` 作为唯一经济归属证据；归一化后记录 `stable_task_id`、`provider`、`runtime`、`agent_role`。provider 原生 task/Issue 字段不能自动代替显式 allocation；
- 模型：厂商权威 `model_id`、`model_version`/snapshot，及运行时明确提供的 `service_tier`、`reasoning_effort`、`inference_profile`；
- 血缘：`session_id`、`parent_session_id`、`forked_from_id`、`lineage_type`；
- 计数：`model_call_id`、`source_event_id`、timezone-aware `occurred_at`、`usage_semantics`、`usage_attribution_scope`、`bucket_semantics` 及版本/来源、三项核心 token observation、事件 `evidence_state` 和 `provider_specific_usage`；
- 分类：角色/活动 categories；
- 适配器：`adapter_name`、`adapter_version`；
- 来源：本地 path/URI、SHA256、`collected_at` 和 record index。

核心 observation 为 `{value, state}`。完整 telemetry 缺失时仍输出三项 `{value: null, state: unknown}`，不能用 0 占位。

## 适配范围

| 输入 | adapter_name | 映射口径 |
|---|---|---|
| 权威 generic JSON/JSONL | `generic-json-contract` | `token-roi-lifecycle-evidence.v0.4`；支持每字段 `{value,state}` |
| Codex session-token-report / lifecycle | `codex-lifecycle-contract` | 使用明确的 session/lifecycle 计数与 lineage；不推断账单 |
| Claude Code | `claude-code-contract` | 映射明确的 message usage；Claude 特有 cache 字段留在扩展区 |
| Multica Issue/Task/run | `multica-contract` | Issue 只作来源身份，须由显式 allocation 关联 stable task；Task/run 作为 session/run；只读，不控制 Issue/Task |
| K3 | `k3-explicit-contract` | 只接收明确字段；缺 telemetry 为 unknown |
| MiMo | `mimo-explicit-contract` | 只接收明确字段；estimated 保持 estimated |
| OpenHands | `openhands-explicit-contract` | 只接收明确字段；缺 telemetry 为 unknown |

Provider 和 runtime 必须分别记录。例如 `provider=claude` 不等于 `runtime=claude-code`。Multica 的映射只是报告身份映射，不会让本候选成为 Multica 或其他系统的控制面。

v0.4 的上述名称是 provider/runtime-neutral generic contract 入口，统一标记 `adapter_maturity=generic_contract`。它们尚不是经各厂商 telemetry 样本和版本契约验证的原生 adapter；缺字段保留 unknown。

## Generic JSON 示例

```json
{
  "schema_version": "token-roi-lifecycle-evidence.v0.4",
  "type": "model_usage",
  "task_allocation": {"stable_task_id": "TASK-1", "method": "explicit"},
  "stable_task_id": "TASK-1",
  "provider": "generic",
  "runtime": "local-runner",
  "agent_role": "worker",
  "model_id": "model-a",
  "model_version": "2026-08",
  "session_id": "run-1",
  "lineage_type": "root",
  "usage_semantics": "event_delta",
  "usage_attribution_scope": "event_dimensions",
  "bucket_semantics": "unknown",
  "bucket_semantics_version": "unknown",
  "bucket_semantics_source": "unknown",
  "occurred_at": "2026-08-11T00:00:00Z",
  "usage": {
    "input_tokens": {"value": 100, "state": "measured"},
    "cached_input_tokens": {"value": null, "state": "unknown"},
    "output_tokens": {"value": 20, "state": "measured"}
  }
}
```

厂商字段没有版本化语义时，不得编造 aliases。适配器版本变化需要重新跑回归并由人工审理。
