# Candidate v0.8 verification

验证候选源：

```bash
python3 -m unittest discover -s tests -v
python3 -m py_compile scripts/*.py
python3 validation/validate_deliverables.py
python3 "${CODEX_HOME:-$HOME/.codex}/skills/.system/skill-creator/scripts/quick_validate.py" .
```

验收范围：task allocation、unknown 传播、counter/terminal snapshot、互斥 Token bucket、缓存语义、账单/价格/验收、模型与阶段分账、latest-wins、冲突 snapshot、HEAD divergence、三种中英文报告、未知模型人话展示、报告族和日志→完整复盘互链、归档与套件篡改、改名、额外成员、重复目录和 symlink/path 逃逸。

额外断言：

- 主报告必须包含 `actual.cache_analysis`、`actual.task_shape` 和 `roi_summary`；
- 会话短报首屏必须包含 Token 输入/缓存输入/输出/总量及预算执行；
- `recommendations`、`next_step`、`next_check`、继续/暂停和模型替换字段必须被 v0.8 Schema 拒绝；
- estimated/unknown canonical total 不得产生已知预算状态；
- 生产脚本不得引入网络、模型 SDK、子进程、任务控制、后台监控或自动删除代码路径；
- Token archive、worktree archive 和三报告 suite 必须使用外部 SHA256 信任锚验证。

外部 hash 只能证明给定锚下的 bundle 完整性，不能证明原始证据真实性。验证结果不构成业务验收、生产权限、财务建议或调度授权。
