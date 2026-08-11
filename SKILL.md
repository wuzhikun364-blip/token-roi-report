---
name: token-roi-report
description: Normalize explicit local lifecycle, Token usage, cache, billing, acceptance, session, Agent, runtime, model, stage, category, and Git worktree evidence; then generate deterministic task Token analysis, linked audit/full/session reports, and a strictly evidence-gated ROI summary. Use when auditing short or long AI development tasks without model calls, recommendations, scheduling, or control-plane changes.
---

# Token ROI Report v0.8

## 定位

先生成“任务 Token 剖析”，再基于同一份事实证据生成 ROI 汇报层。

- 主层回答：任务消耗了多少 Token，输入/缓存输入/输出如何构成，消耗发生在哪些会话、模型、角色、阶段和类别，哪些数据无法归属。
- ROI 层回答：Token 预算使用率、剩余和偏差；财务 ROI 只有同任务、同验收切片、同期间和币种的已实现收益与权威成本齐备时才计算。
- 三种报告：`report_log` 审计日志、`full` 完整复盘、`session_short` 会话短报。三者共享 `report_family_id`，由外部 hash 信任锚校验配套关系。

固定边界：

- `report_only=true`
- `action_capabilities=[]`
- `authorization_effect=none`
- `model_calls=0`
- `network_calls=0`

不得生成开发建议、`next_step`、`next_check`、继续/暂停、换模型或调度动作。生产 AI 可另行读取报告并给出建议，但该过程不属于本 Skill，且应单独记账。

## 架构

```text
Codex / Claude Code / K3 / MiMo / Multica / OpenHands / generic JSON
                              ↓ runtime adapters
                 token-roi-input.v0.4 统一证据
                              ↓ report core
       task Token analysis → ROI summary → linked JSON/Markdown reports
```

`provider`、`runtime`、`model_id`、`model_version`、`reasoning_effort` 和 `agent_role` 是不同维度。只记录输入证据中的权威模型标识；缺失时保持 `unknown`，不猜测默认模型。比如 `gpt-5.6-sol` 与 `gpt-5.6-luna` 可以是 model ID，而 `high`、`max` 属于 reasoning effort，除非 provider 明确给出组合后的权威 ID。

读取 [runtime-adapters.md](references/runtime-adapters.md) 了解适配器证据口径，读取 [metric-definitions.md](references/metric-definitions.md) 了解聚合和 unknown 传播，读取 [cost-taxonomy.md](references/cost-taxonomy.md) 了解分类边界。

## 生成 Token 剖析与 ROI 汇报

所有路径必须显式指定：

```bash
python3 scripts/collect-token-roi-inputs.py \
  --stable-task-id TASK-1 \
  --project PROJECT \
  --size-tier small \
  --planned-stage development \
  --planned-seat manager:gpt-example \
  --token-budget 100000 \
  --input evidence.json \
  --output normalized.json

python3 scripts/render-token-roi-report.py \
  --input normalized.json \
  --output-json report.json \
  --output-markdown report.md
```

归一化结果遵循 [token-roi-input.v0.4.json](schemas/token-roi-input.v0.4.json)，新报告遵循 [token-roi-report.v0.8.json](schemas/token-roi-report.v0.8.json)。

## 生成三种会话/工作树报告

由外部工程闭环心跳或阶段出口显式传入 `worktree_session_snapshot`。本 Skill 不自行扫描、创建或切换会话/worktree。

```bash
python3 scripts/collect-worktree-session-snapshots.py \
  --stable-task-id TASK-1 \
  --observed-as-of 2026-08-10T02:30:00Z \
  --input snapshots.json \
  --output worktree-normalized.json

SUITE_RESULT="$(python3 scripts/render-worktree-report-suite.py \
  --normalized-input worktree-normalized.json \
  --token-roi-report report.json \
  --output-dir ./report-suite \
  --language zh-CN \
  --report-trigger stage_exit)"

EXPECTED_INDEX_SHA256="$(printf '%s' "$SUITE_RESULT" | \
  python3 -c 'import json,sys; print(json.load(sys.stdin)["audit_index_sha256"])')"

python3 scripts/verify-worktree-report-suite.py \
  --report-suite ./report-suite \
  --token-roi-report report.json \
  --expected-index-sha256 "$EXPECTED_INDEX_SHA256"
```

- `report_log`：最短审计索引，快速定位同报告族的完整复盘。
- `full`：完整 Token、会话、模型、阶段、类别、worktree 与证据复盘。
- `session_short`：可嵌入 AI 任务报告的短摘要，首屏显示 Token 构成、缓存、预算执行、验收和财务 ROI 证据状态。

Markdown 支持 `zh-CN` 与 `en`；JSON key 和 enum 保持稳定。中文层翻译证据状态和工程术语，但原始模型 ID、任务 ID、SHA256 等机器标识保持原样。

## 记账硬规则

- 所有 usage、账单、价格、验收和四轴证据必须显式携带 `task_allocation.stable_task_id`。来源中的普通 `task_id` 或 Issue ID 不自动升级为经济归属。
- 应观测 usage 的事件即使 telemetry 全缺失也保留为 unknown；纯 receipt 不进入 canonical usage。
- 严格保留 `measured|derived|estimated|unknown`；unknown 向必需聚合传播，estimated 不升级为 measured。
- canonical total 采用互斥 Token bucket；cached input 单列，不与 input 重复加总。bucket 语义不明时金额估算为 unknown。
- `cumulative_counter` 只在相同 task/provider/runtime/session/counter domain/reset segment 内按唯一 sequence 做差。
- `terminal_total` 必须有 domain、snapshot ID 和 sequence；混合语义没有显式覆盖证明时相关 observation 为 unknown。
- canonical、预算、估价、provider/runtime/model/role/stage 视图必须复用同一个 `observation_plan`。
- model/role/stage 分账只接受显式 attribution scope；不能把 session 总量归给最后一个模型。
- 时间必须带时区并归一 UTC。invalid、naive、future、expired 或冲突证据降为 unknown 或 rejected。
- 真实货币成本只来自权威账单。估算价格必须有版本、生效时间、币种、完整 pricing scope，并与 measured 成本分开。
- checkpoint、handoff、bootstrap、artifact reread receipt 不等于 accepted business slice。验收保持 tri-state。
- 分类可能重叠，不能相加冒充 canonical total；unknown model 和未分配 Token 必须单列。

## ROI 边界

Token 预算层只显示：使用率、剩余、偏差和 `within|over|unknown|not_configured`。它不是利润、价值、生产力或模型排名。

财务 ROI 只有在同一 stable task、同一 accepted slice、同一期间和币种的已实现收益与权威账单成本齐备时才允许计算。缺任一证据时输出 `null/unknown`，不能用验收布尔值、会话数、模型名、Token 预算或估算价格代替收益。

单任务数据不能自行证明经济 A/B。比较必须由人工确认任务、验收切片、范围和证据语义可比；本 Skill 不推荐模型，也不决定开发方式。

## 归档

Token 报告归档使用 `token-roi-archive-manifest.v0.8`；三报告/worktree 归档使用 `worktree-session-archive-manifest.v0.8`。归档只保存显式输出、来源引用和 hash，不复制原始 telemetry，不启动 daemon/cron/watch，不自动清理。

归档 verifier 证明确定性派生和 bundle 完整性；真实性还依赖创建时保存在归档外的 SHA256 信任锚。归档不是授权、完成声明、业务验收、生产读回或原始账单凭证。
