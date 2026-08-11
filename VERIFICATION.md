# Candidate v0.7 verification

该目录是 Token ROI Report v0.7 的可验证候选源。验证命令：

```bash
python3 -m unittest discover -s tests -v
python3 -m py_compile scripts/*.py
python3 validation/validate_deliverables.py
python3 "${CODEX_HOME:-$HOME/.codex}/skills/.system/skill-creator/scripts/quick_validate.py" .
```

2026-08-11 当前候选实测：84/84 unittest 通过，`py_compile` 通过，全部交付样例 Schema VALID，Skill 校验结果为 `Skill is valid!`。

回归覆盖 Token ROI v0.4 的 task allocation、unknown 传播、counter/terminal snapshot、货币/验收/模型分账与 archive 边界，以及 worktree/session 的 latest-wins、冲突 snapshot、task 过滤、unknown、HEAD divergence、Token ROI 绑定、错 task 拒绝、三种报告、完整中文/英文、精确模型身份、未知模型人话展示、Token 预算效益指数、财务 ROI 缺证边界、报告族索引、三报告套件、日志索引与实际完整报告文件名绑定、篡改、重复目录和 symlink/path 逃逸。精确项数以本次 unittest 输出为准，避免文档计数漂移。

静态边界测试检查生产脚本不存在网络、模型 SDK、子进程、任务控制、后台监控或自动删除代码路径。CLI 测试确认普通报告只写显式输出并拒绝 symlink 路径越界。Token 与 worktree archive 均固定五个成员并要求外部 manifest SHA256；三报告套件固定八个成员并要求外部 index SHA256。校验器执行 JSON Schema、文件 hash、normalized→JSON/Markdown 确定性重渲染、report family、日志→完整报告配对和可选 Token ROI 绑定；删除、替换、额外成员、畸形 JSON或重算 bundle 都会失败。

归档/套件外部信任锚是必要边界：若攻击者同时替换 artifact 和调用方保存的 expected SHA256，本工具只能验证 bundle 内部一致性，不能提供签名或原始来源真实性担保。

这些验证只证明本地报告工具的实现边界，不构成业务验收、生产权限或调度授权。

公开发布前还要检查仓库中不存在本机绝对路径、真实会话或私人仓库标识、owner/lease 引用和凭证值。GitHub CI 在 Python 3.11、3.12、3.13 上重跑 unittest、脚本编译和全部交付样例 Schema 校验。

唯一独立反方出口审计首次指出字面值 `unknown` 的 provider/runtime 仍可能泄漏到中文 Markdown。修复后，同一反方只做一次 delta 复核：字面 `unknown` 已显示为“未记录/模型身份未记录”；中文三报告套件通过外部 index SHA256 校验；日志到完整报告的文件名与 canonical SHA256 配对、篡改和重命名拒绝均通过。最终 verdict 为 `PASS`，无 P0/P1/P2 阻断。
