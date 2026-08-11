# 更新记录

## 0.7.0-alpha - 2026-08-11

- 提供 `report_log`、`full`、`session_short` 三种互相配套的报告形式。
- 增加完整中文与英文 Markdown；机器 JSON 字段保持稳定。
- 会话短报增加 Token 消耗、预算使用率、非财务预算效益指数和财务 ROI 缺证边界。
- 分离 provider、runtime、model ID、model version、service tier、reasoning effort 和 inference profile。
- 增加任务—会话—Agent—Git worktree 快照统计、latest-wins、HEAD divergence 和覆盖缺口诊断。
- 增加固定成员归档、三报告审计套件、外部 hash 信任锚和篡改验证。
- 保留 Token ROI v0.4 archive 与 worktree v0.5/v0.6 Schema 的历史验证能力。

这是 alpha 候选，不代表厂商认证的原生 adapter，也不提供自动调度、模型推荐或财务判断。
