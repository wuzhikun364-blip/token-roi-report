# 架构

```text
外部 runtime / 工程闭环显式证据
        ↓
provider-neutral collectors / adapters
        ↓
统一 normalized evidence + observation plan
        ↓
任务 Token 剖析（主层）
        ↓
ROI 汇报（证据门控的第二层）
        ↓
report_log / full / session_short + archive/suite verifier
```

任务 Token 剖析是权威基础层，保存 canonical Token、输入/缓存输入/输出、provider/runtime/model/version/effort、角色、阶段、类别、会话和 worktree 事实。ROI 层只读取基础层，不重新遍历原始事件，不绕过 canonical observation plan。

三种报告共享 `stable_task_id`、`report_family_id`、证据截止时间、source hashes 和可选 Token report hash。日志版绑定完整复盘的确定性文件名与 canonical SHA256；suite verifier 使用归档外 index SHA256 同时验证三者、JSON/Markdown 派生和 Token 绑定。

Worktree 快照由外部系统显式提供。collector 只选每个 provider/runtime/session 最新有效快照；冲突、陈旧、缺 allocation 或缺字段传播 unknown。`report_trigger` 只是记录，不触发渲染频率、调度或控制面动作。

相同 normalized input、语言和形式生成相同 canonical JSON 与 Markdown。动态时间只能由 CLI 显式传入。
