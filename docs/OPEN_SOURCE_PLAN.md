# 开源方案

## 发布定位

`v0.8.0-alpha` 是本地、0 模型 Token 的任务 Token 剖析与 ROI 汇报工具。它为个人开发者和团队复核短任务、长任务、多 Agent、多模型、多会话和 Git worktree 的真实消耗提供基础数据，不建设 AI 总管或第二控制面。

## 仓库组成

- `SKILL.md`：最小使用规范；
- `scripts/`：确定性 collector、renderer、archive 和 verifier；
- `schemas/`：版本化 JSON Schema；
- `references/`：指标、成本分类和 adapter 口径；
- `examples/`、`fixtures/`：合成公开证据和中英文报告；
- `docs/`：架构、隐私、威胁、兼容、迁移和公开说明；
- `tests/`、`validation/`：单元、对抗和交付校验。

## 发布门

1. unittest、脚本编译、Schema、Skill quick validation 全部通过；
2. 公开目录无凭证、本机绝对路径、真实会话、私人仓库或 owner/lease 标识；
3. 三报告 suite 和两类 archive 的篡改、改名、额外成员和路径逃逸测试通过；
4. 主报告以 Token 剖析为主，ROI 仅来自已确认事实；
5. v0.8 产物不含建议或动作字段；
6. `report_only=true`、`action_capabilities=[]`、`authorization_effect=none` 保持；
7. 版本、迁移、兼容、hash 和 review packet 同步。

## 维护边界

接受报告正确性、adapter 映射、Schema、本地化、隐私和完整性改进。暂不建设联网模型目录、价格抓取、能力排名、自动选模、建议生成、Agent 调度、daemon/watch/cron、自动 retention 或原始 telemetry 复制平台。

公开说明不得使用“全模型自动识别”“自动节省 Token”“自动优化开发”或“无收益证据也可计算财务 ROI”等表述。
