# 版本迁移

v0.7 保留 v0.4 Token ROI input/report/archive schema 与脚本，也保留 v0.5 worktree snapshot/input schema和 v0.6 候选。worktree report、suite index 与 archive manifest 升为 v0.7，新增 `token_economics`、完整中文展示和会话 Token 效益摘要；没有修改 v0.4 旧 archive 的五个固定成员。

升级时无需迁移或重写 v0.4 Token archive；v0.5/v0.6 schema 继续保留供历史验证。v0.7 报告必须用 v0.7 renderer/schema 重新生成，不能原地改旧 archive。若需要关联两类报告，显式把同一 stable task 的 Token ROI `report.json` 传给 worktree renderer/archive/suite；不同 task 会 fail closed。未来若修改任一 archive/suite 成员或语义，必须发布新 schema/version 和对应 verifier。
