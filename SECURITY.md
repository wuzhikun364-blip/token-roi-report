# 安全策略

当前候选为 `v0.8.x`。安全修复优先覆盖跨任务串账、证据错配、unknown 被当成 0、estimated 被升级、归档完整性、路径逃逸、凭证泄露和 report-only 边界绕过。

敏感漏洞请使用 GitHub Private vulnerability reporting，不要公开粘贴真实 telemetry、Authorization/Cookie、API token、密码、私钥或 `.env` 内容。普通问题请使用最小合成 fixture。

固定边界：

- 工具只读取显式输入并写入显式输出；不联网、不调用模型、不运行子进程、不调度 Agent；
- 不生成开发建议、继续/暂停、换模型或其他控制动作；
- 不复制原始 telemetry，也不提供通用密钥脱敏器；
- SHA256 与外部 manifest/index hash 证明完整性，不证明来源真实性；
- 报告不是授权、完成声明、业务验收、生产读回、原始账单或财务建议。

任何新增网络、模型、subprocess、Agent 调度、daemon、cron、watch、自动清理或生产写能力，都超出本项目安全模型。
