# 公开说明 / Public Notice

## 中文

Token ROI Report 是一个本地、确定性、只生成报告的证据记账工具。它接收调用方显式提供的 Token、账单、验收、会话、Agent、模型和 Git worktree 证据，输出可供人工审计的 JSON 与中文/英文 Markdown。

项目可以记录任意 provider 明确提供的权威模型 ID，不只支持 Codex。列出 Codex、Claude Code、K3、MiMo、Multica 或 OpenHands 只表示统一 contract 可承载这些来源，不表示已经获得厂商认证或拥有完整原生 telemetry adapter。缺少模型证据时，工具保留 `unknown`，不会猜测或归入默认模型。

Token 预算效益指数只衡量已验收成果相对 Token 预算的执行情况，不是财务 ROI。没有同一任务、验收切片、币种和时间范围下的权威收益与成本证据时，财务 ROI 必须是 unknown。

本项目不是 Agent 管理器，不唤醒或调度模型，不创建或切换任务、会话、分支或 worktree，不修改权限、gate、测试、审计、业务验收或任务终止。报告、日志、归档和 hash 都不是授权凭证、完成声明、生产读回或原始账单。

## English

Token ROI Report is a local, deterministic, report-only evidence accounting tool. It consumes explicit token, billing, acceptance, session, agent, model, and Git worktree evidence and produces auditable JSON plus Chinese or English Markdown.

The contract can preserve any authoritative model ID supplied by a provider. It is not Codex-only. Compatibility names do not imply vendor certification or a complete native telemetry adapter. Missing model evidence remains unknown and is never assigned to a default model.

The Token budget efficiency index is a non-financial execution indicator, not financial ROI. Financial ROI stays unknown without authoritative benefit and cost evidence aligned to the same task, accepted slice, currency, and time range.

This project is not an agent manager. It does not invoke or schedule models, create or switch tasks, sessions, branches, or worktrees, or change permissions, gates, tests, audits, business acceptance, or task termination. Reports, logs, archives, and hashes are not authorization credentials, completion claims, production readback, or original invoices.
