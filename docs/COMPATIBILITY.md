# 兼容与依赖

| 项目 | 支持口径 |
|---|---|
| Python | 3.11+ |
| JSON Schema | Draft 2020-12 |
| 第三方依赖 | `jsonschema>=4.18`、`referencing>=0.30` |
| OS | macOS/Linux；仅本地文件操作 |
| Runtime/provider | generic contract；Codex、Claude Code、K3、MiMo、Multica、OpenHands 可由外部 adapter 映射 |
| Git | 只读取外部传入的 repo/worktree/HEAD/dirty 快照；不执行 Git 命令 |
| 报告语言 | `zh-CN`、`en`；JSON 稳定，Markdown 本地化 |
| v0.8 artifact | Token report/archive、worktree report/archive、三报告 suite |
| 回滚 | v0.7 候选独立保留；v0.4 历史 archive 不静默改写 |

列出 provider/runtime 不等于厂商认证的原生 adapter，也不代表维护全模型目录。统一契约可记录任意 provider 明确提供的模型 ID；缺少权威字段时保持 unknown。

`model_id`、`model_version`、`service_tier`、`reasoning_effort`、`inference_profile` 始终分开。例如 `gpt-5.6-luna` 与 `max` 不自动拼成新模型 ID。
