# 兼容与依赖

| 项目 | 支持口径 |
|---|---|
| Python | 3.11+ |
| JSON Schema | Draft 2020-12 |
| 第三方依赖 | `jsonschema>=4.18`、`referencing>=0.30` |
| OS | macOS/Linux；仅本地文件操作 |
| Runtime/provider | generic contract；Codex、Claude Code、K3、MiMo、Multica、OpenHands 可由外部 adapter 映射 |
| Git | 只接收外部传入的 repo/worktree/HEAD/dirty 快照；脚本不执行 Git 命令 |
| 报告语言 | `zh-CN`、`en`；JSON 事实字段稳定，Markdown 本地化 |
| Artifact | Token ROI v0.4 archive、worktree v0.7 archive、worktree v0.7 三报告 suite；v0.6 候选独立保留 |

列出 provider/runtime 名称不等于厂商认证的原生 adapter。统一契约可承载任意 provider 明确提供的模型 ID，但未知字段保持 unknown，不推测厂商语义，也不承诺维护全模型目录。

模型身份按 provider/runtime 原样证据记录。`model_id`、`model_version`、`service_tier`、`reasoning_effort`、`inference_profile` 是不同字段；例如 `gpt-5.6-luna` 与 `max` 不拼接成新模型 ID。
