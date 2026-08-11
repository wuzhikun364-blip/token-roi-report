# 版本迁移

v0.8 是报告语义升级，不覆盖 v0.7 候选。Token normalized input 继续使用 `token-roi-input.v0.4`，worktree snapshot/input 继续使用 v0.5；新生成的 Token report、worktree report、suite index 和 worktree archive 分别使用 v0.8 Schema。

主要不兼容变化：

- Token report 删除 `recommendations`，新增 `report_contract`、`actual.cache_analysis`、`actual.task_shape` 和 `roi_summary`；
- worktree report 将 `token_economics` 替换为 `token_analysis_summary`；
- 不再输出预算效益指数和“经济/不经济”，只输出预算使用率、剩余、偏差和预算状态；
- v0.8 suite/archive 必须用 v0.8 renderer 重新生成，不能原地修改旧 artifact。

旧 v0.4 Token archive 与 v0.7 独立候选仍可作为历史证据保留。不要用 v0.8 verifier 伪称旧档已经迁移；需要比较时，以各自版本 verifier 的结果和外部 hash 信任锚为准。
