---
name: token-roi-report
description: Normalize explicit local lifecycle, token, billing, acceptance, four-axis, session, Agent, and Git worktree evidence, then render deterministic report-only Token ROI and worktree-session retrospectives. Use when a human needs comparable stable-task accounting without invoking models, scheduling agents, or changing control-plane state.
---

# Token ROI Report v0.7

## 定位

根据已经存在的本地证据，生成可供人工审理的 Token 预算参考和阶段/项目复盘。本 Skill 是 report core，不是 Agent manager，也不是第二控制面。

固定能力边界：

- `report_only=true`
- `action_capabilities=[]`
- `authorization_effect=none`

脚本不调用模型，不唤醒、创建、恢复或切换任务，不调度 Agent，不改变 gate、权限、测试、审计、业务验收或任务终止。

## 架构

```text
Codex / Claude Code / K3 / MiMo / Multica / OpenHands / generic JSON
                              ↓ runtime adapters
                 token-roi-input.v0.4 统一证据
                              ↓ report core
                 JSON + 业务人话 Markdown
```

`provider`、`runtime`、`model_id`、`model_version` 和 `agent_role` 是不同维度，不互相代替。`model_id` 必须使用输入证据中的厂商标识；缺失时写 `unknown`，不会归到默认模型。各厂商的 cache、reasoning、tool token 原样放入 `provider_specific_usage`；没有明确语义时保留 unknown，不猜测、不强行等同。

适配器契约见 [runtime-adapters.md](references/runtime-adapters.md)。归一化结果必须符合 [token-roi-input.v0.4.json](schemas/token-roi-input.v0.4.json)，报告必须符合 [token-roi-report.v0.4.json](schemas/token-roi-report.v0.4.json)。当前所有 runtime 名称都表示统一 generic contract 的映射入口，成熟度为 `generic_contract`；不声称 K3、MiMo、OpenHands、Multica、Codex 或 Claude 已有经厂商验证的原生 telemetry adapter。

## 运行

所有输入和输出路径必须显式指定：

```bash
python3 scripts/collect-token-roi-inputs.py \
  --stable-task-id TASK-1 \
  --project PROJECT \
  --size-tier small \
  --planned-stage development \
  --planned-seat manager:gpt-example \
  --token-budget 100000 \
  --money-budget 20 \
  --money-budget-currency USD \
  --accepted-slice-id SLICE-1 \
  --input evidence.json \
  --output normalized.json

python3 scripts/render-token-roi-report.py \
  --input normalized.json \
  --output-json report.json \
  --output-markdown report.md

# 可选：显式创建最小证据归档。目标 run 目录已存在时拒绝覆盖。
ARCHIVE_RESULT="$(python3 scripts/archive-token-roi-report.py \
  --normalized-input normalized.json \
  --report-json report.json \
  --report-markdown report.md \
  --archive-dir ./archive \
  --report-run-id RUN-001)"

# 将创建时返回的 manifest SHA256 保存在归档目录之外，作为人工审理信任锚。
EXPECTED_MANIFEST_SHA256="$(printf '%s' "$ARCHIVE_RESULT" | python3 -c 'import json,sys; print(json.load(sys.stdin)["manifest_sha256"])')"

python3 scripts/verify-token-roi-archive.py \
  --archive ./archive/TASK-1/RUN-001 \
  --expected-manifest-sha256 "$EXPECTED_MANIFEST_SHA256"
```

四个脚本使用 Python 标准库与本地 `jsonschema` 做 Draft 2020-12 fail-closed 校验，不联网。输入只读；输出只写调用方显式指定的路径。归档固定为 `manifest.json`、`normalized-input.json`、`report.json`、`report.md` 和 `diagnostics.json`；默认不复制原始 telemetry，只保存来源引用和 SHA256。

## 记账规则

- 所有 economic evidence 必须显式携带 `task_allocation.stable_task_id`，再按目标任务过滤。provider/runtime 原生的 `task_id`、`stable_task_id` 或 Issue ID 只保留为来源字段，不自动提升为经济归属。缺显式 allocation 的 usage、账单、价格、验收、四轴或 capability evidence 会隔离到 diagnostics，绝不使用 CLI task ID 代填。
- 应观测模型 usage 的事件即使 telemetry 全缺，也保留为 unknown；纯 receipt 不进入 canonical usage。
- 证据状态严格保留为 `measured`、`derived`、`estimated` 或 `unknown`；unknown 向必需聚合传播，estimated 不升级为 measured。
- `cumulative_counter` 只能在相同 `stable_task_id + provider + runtime + session_id + counter_domain_id + reset segment` 内按显式 sequence 做差；缺 domain/sequence 或跨 provider/runtime/session 时不做差并传播 unknown。
- renderer 先且只先生成一次 `observation_plan`；canonical、预算、估价及 provider/runtime/model/role/stage 视图全部复用它。同一 session 混有 `event_delta`、`cumulative_counter` 或 `terminal_total` 而缺少显式 disjoint coverage 证明时，相关 observation 为 unknown，不能靠不同或缺失的 domain ID 绕过隔离。事件引用使用 `stable_task_id/provider/runtime/session/event_id` 复合身份。
- `terminal_total` 只能在相同 `stable_task_id + provider + runtime + session_id + counter_domain_id` 中，按非空且唯一 snapshot ID 与整数 sequence 证明最新快照；即使只有一条，缺 domain、ID 或 sequence 也必须隔离为 unknown，绝不把多个终态快照相加。
- model/role/stage 等分账只接受显式 `usage_attribution_scope=event_dimensions`。session/counter-domain 总量若跨模型或其他维度变化而没有可证明的增量分配，相应切片为 unknown；不会把整个终态总量归给最后一个模型。
- 所有事件、账期、价格与验收时间必须带时区并归一到 UTC。无效/naive、future、expired 或无法与 `evidence_as_of` 比较的证据降为 unknown 或 rejected。
- 真实货币成本只来自账单。估算货币还要求 usage 显式声明 `bucket_semantics` 及版本/来源，并要求价格证据用 `pricing_scope` 明确列出所有影响费率的维度；未知或不唯一时金额为 unknown。估算始终标为 estimated，与 measured 账单分开。
- 重复 `bill_id` 只计一次；冲突 ID 拒绝；同来源、同币种、同任务的时间范围重叠时，金额结论为 unknown，等待权威分配。
- checkpoint、handoff、bootstrap 或 artifact reread receipt 不等于 accepted business slice。
- 业务验收是 tri-state。必须明确 slice ID，并有未过期且一致的时间、版本和 hash；缺失、冲突、陈旧或多 slice 未选择均为 unknown。

## 解释边界

分类成本是重叠诊断视图，不能相加；canonical usage 才是 Token 预算比较口径。分类包括 manager、worker、development、testing、audit、verification、rework、coordination、context、handoff、bootstrap 和 artifact reread。

报告提供 `by_model`、`by_model × agent_role`、`by_model × stage`，单列 unknown model usage，并按 provider/runtime/session/time 展示模型切换。provider/runtime/model/model×role/model×stage 等互斥视图在全为已知时必须分别与 canonical 守恒；分类视图允许重叠，不能相加。它只陈述本证据中的分账结果，不做能力排名、模型替换或调度建议。

模型能力只接受显式、带 `profile_version`、生效时间、来源 hash 的 capability profile，并仅作为报告注释。缺失保持 unknown，不评分、不据此调度或换模型。

归档是显式 opt-in 的可验证报告快照，不是日志平台、业务验收、生产读回或授权凭证。创建与校验都会验证 normalized input、report JSON Schema、Markdown 与确定性 renderer 的派生关系；manifest 的成员必须精确等于四个 payload 文件。校验必须使用创建时另行保留的 manifest SHA256 信任锚；若归档和锚一起被替换，工具只能证明内部一致，不能证明原始证据真实性。它不启动 daemon/cron/watch，不自动清理历史，也不建立 append-only 控制链。

`economic_ab_eligible` 在当前 v0.4 报告中固定为 `false` 并输出原因。未来经济 A/B 需要人工确认真实独立、匹配的 stable task，按同一 accepted business slice 对齐，且 telemetry 与验收齐备、无 fork/subagent；不能由单任务、session 数或 reentry 数自行判定。

换新会话是否节省总 Token 尚未证明。本工具只为后续真实匹配 A/B 提供记账证据，不承担换会话决策。

## Worktree/session 统计与三种报告

v0.7 在 v0.6 三报告审计套件上增加完整中文展示和会话 Token 效益摘要，不改变 v0.4 Token ROI archive，也不覆盖 v0.6 候选。外部工程闭环心跳或阶段出口显式提供 `worktree_session_snapshot`；本 Skill 不自行发现、创建或切换会话/worktree。

```bash
# 轻量模式：只归一化最新快照，不生成完整报告。
python3 scripts/collect-worktree-session-snapshots.py \
  --stable-task-id TASK-1 \
  --observed-as-of 2026-08-10T02:30:00Z \
  --input snapshots.json \
  --output worktree-normalized.json

# 阶段出口、超预算或异常时，再显式生成完整报告；Token ROI 绑定可省略。
python3 scripts/render-worktree-session-report.py \
  --input worktree-normalized.json \
  --token-roi-report report.json \
  --report-form full \
  --language zh-CN \
  --report-trigger stage_exit \
  --output-json worktree-report.json \
  --output-markdown worktree-report.md

# 推荐审计交付：一次生成日志、完整复盘、会话短报及配套索引。
SUITE_RESULT="$(python3 scripts/render-worktree-report-suite.py \
  --normalized-input worktree-normalized.json \
  --token-roi-report report.json \
  --output-dir ./report-suite \
  --language zh-CN \
  --report-trigger stage_exit)"

# 将创建时返回的 index SHA256 保存在套件目录之外，作为人工审理信任锚。
EXPECTED_INDEX_SHA256="$(printf '%s' "$SUITE_RESULT" | \
  python3 -c 'import json,sys; print(json.load(sys.stdin)["audit_index_sha256"])')"

python3 scripts/verify-worktree-report-suite.py \
  --report-suite ./report-suite \
  --token-roi-report report.json \
  --expected-index-sha256 "$EXPECTED_INDEX_SHA256"
```

`--report-form` 有三种值：`report_log` 是轻量审计索引，`full` 是完整复盘，`session_short` 是会话 Token 效益简报。`--language` 支持 `zh-CN` 与 `en`；JSON 事实字段稳定，Markdown 文案完整本地化。三种形式共享 `report_family_id`；日志版记录同证据、同语言完整报告的确定性文件名与 canonical SHA256。单独的 hash 不是真实性凭证；只有 `verify-worktree-report-suite.py` 在外部 index SHA256 信任锚下验证通过，才证明三者配套且未被替换。

会话短报区分三个口径：Token 实际消耗、Token 预算使用率、Token 预算效益指数。预算效益指数以 100 为预算基准，仅在 canonical Token 总量、正数 Token 预算及明确实测的已验收业务切片都齐备时计算：`Token 预算 / Token 实际消耗 × 100`。它是非财务 ROI，只回答“同一已验收成果是否控制在 Token 预算内”。财务 ROI 必须有与同一任务、验收切片、时间范围和币种绑定的权威收益及账单；当前没有明确收益证据时固定为 unknown，不用验收布尔值、模型名称或估算价格代替收益。

`--report-trigger` 只记录人工触发原因，不驱动任何动作：`heartbeat`、`stage_exit`、`budget_alert`、`anomaly` 或 `manual`。心跳通常只产 `report_log` 或 `session_short`；完整报告通常留到阶段出口、预算告警、异常或人工复盘。脚本不自动追加日志、扫描归档或决定生成频率。

快照必须把 `model_id`、`model_version`、`service_tier`、`reasoning_effort`、`inference_profile` 分开记录。比如 `gpt-5.6-sol` 与 `gpt-5.6-luna` 是运行时提供的 model ID，而 `high`、`max` 属于 reasoning effort；`gpt-5.6-luna-max` 只有在 provider 明确把它作为权威 ID 时才可记录为 model ID。契约不限制厂商或模型清单，因此可记录任意 provider 明确给出的模型 ID，不是 Codex 专用；但它不会离线猜测或维护“全世界模型目录”。任何字段缺少权威运行时证据时，JSON 保持 `unknown`，中文报告显示“模型身份未记录”及缺证原因。

统计只选同一 `provider + runtime + session_id` 的最新有效快照。冲突 snapshot ID、并列最新时间、错误 task allocation 会隔离并诊断；缺 task state、dirty、owner、lease、freshness、HEAD、Agent 或 model 时传播 unknown，不记为 0。同一 worktree 的不同 HEAD 单列 divergence。Token ROI 绑定必须是同一 `stable_task_id`，并报告 Token 报告中有会话但没有 worktree 快照的覆盖缺口。

独立归档脚本为 `archive-worktree-session-report.py`，固定保存 manifest、normalized input、JSON、Markdown 和 diagnostics；目标目录存在即拒绝覆盖。`verify-worktree-session-archive.py` 需要创建时保存在归档外的 manifest SHA256，验证 schema、hash、确定性派生和可选 Token ROI 绑定。该 artifact 不是授权、完成声明、业务验收、生产读回或原始账单证据。
