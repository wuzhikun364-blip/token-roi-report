# Threat model

主要风险是跨任务串账、缺证据被记为 0、历史快照重复计数、冲突快照静默回退、路径 symlink 逃逸、归档被篡改、日志索引错配完整报告，以及把报告误称为授权或验收。

控制措施：显式 `task_allocation.stable_task_id`、unknown 传播、latest-wins、冲突隔离、输出路径逐组件拒绝 symlink、固定 artifact 成员、JSON Schema、payload SHA256、归档外 manifest/index hash 信任锚、normalized→report/Markdown 确定性重算，以及 report family/配套完整报告 hash 校验。

SHA256 只能证明给定信任锚下的完整性，不能证明源证据真实性；若 artifact 和外部锚同时被替换，仍需上游签名或人工可信渠道。本工具不复制原始 telemetry、不提供密钥脱敏器，也不提供权限、完成、验收或账单权威性。
