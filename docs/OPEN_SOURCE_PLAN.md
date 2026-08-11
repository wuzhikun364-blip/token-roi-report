# 开源方案

## 发布定位

首个公开版本标记为 `v0.7.0-alpha`。目标是让个人开发者和团队复核多 Agent、多模型、多会话与 Git worktree 的 Token 预算证据，不建设新的调度、监控或权限控制面。

## 仓库组成

- `SKILL.md`：Agent 使用时的最小执行规范；
- `scripts/`：只读输入、显式输出的确定性 collector、renderer、archive 和 verifier；
- `schemas/`：版本化 JSON Schema；
- `references/`：指标、成本分类和 runtime adapter 口径；
- `examples/`、`fixtures/`：合成公开证据与中英文报告；
- `docs/`：架构、隐私、威胁模型、兼容、迁移和公开能力说明；
- `tests/`、`validation/`：单元、对抗和交付校验。

## 发布门

每次 release 必须同时满足：

1. 全部 unittest 和对抗回归通过；
2. 生产脚本通过 Python 编译；
3. 所有 checked-in 样例通过对应 Schema；
4. 公开目录无凭证、本机绝对路径、真实会话 ID、私人仓库或 owner/lease 标识；
5. 三报告套件和 archive 的篡改、改名、额外成员、symlink/path 逃逸测试通过；
6. `report_only=true`、`action_capabilities=[]`、`authorization_effect=none` 保持不变；
7. 版本、更新记录、兼容和迁移说明同步。

## 版本策略

- Schema 或 artifact 成员变化：升级对应 Schema 版本，保留旧 verifier；
- 仅文案或向后兼容修复：补丁版本；
- 记账语义或公共 CLI 不兼容变化：次版本或主版本，并提供迁移说明；
- alpha 阶段不承诺稳定 API，但不允许静默改写旧 archive。

## 维护边界

短期只接受报告正确性、adapter 映射、Schema、本地化、隐私和完整性改进。暂不建设联网模型目录、价格抓取、能力排名、自动选模、Agent 调度、daemon/watch/cron、自动 retention 或原始 telemetry 复制平台。

真实经济 A/B 必须以稳定任务和已验收业务切片对齐，并由人确认任务匹配性。单个会话、fork 数、模型名称或估算价格不能证明经济性。

## 公开沟通

README 首屏说明用途、三种报告、非目标和快速验证；`PUBLIC_NOTICE.md` 提供中英文能力边界；安全问题走私密漏洞报告；普通功能建议走公开 Issue。发布说明不得使用“已认证全模型适配”“自动节省 Token”或“可计算财务 ROI”等无证据表述。
