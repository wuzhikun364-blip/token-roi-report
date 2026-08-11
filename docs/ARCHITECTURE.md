# 架构

外部 runtime/工程闭环显式产生证据 → 本地 collector 归一化 → deterministic renderer 生成 JSON/中文或英文 Markdown → 可选 immutable archive 或三报告审计套件。Token ROI 与 worktree/session 共用 `stable_task_id`，但使用独立 schema 和 artifact，避免破坏 v0.4 旧档。

Renderer 在同一 canonical 数据上提供 `report_log`、`full`、`session_short` 三种阅读形式。由 stable task、证据截止时间、source evidence hashes 和可选 Token ROI report hash 派生共同的 `report_family_id`。日志版保存配套完整报告的确定性文件名和 canonical SHA256；suite verifier 在外部 index anchor 下同时校验 family ID、配套 hash、JSON/Markdown 派生和 Token ROI 绑定。

Worktree 快照不由 Skill 主动采集。collector 校验 task allocation、UTC 时间和 schema，去重冲突 snapshot ID，并只选每个 provider/runtime/session 的最新有效快照。renderer 只读取 normalized input 和可选 Token ROI JSON；archive verifier 重新渲染以验证派生关系。

所有动态时间必须由 CLI 显式传入。相同 normalized input 生成相同 canonical JSON 与 Markdown。

`report_trigger` 仅记录 `heartbeat|stage_exit|budget_alert|anomaly|manual`，不触发渲染、调度或控制面动作。外部心跳决定调用频率，本 Skill 只处理本次显式输入。
