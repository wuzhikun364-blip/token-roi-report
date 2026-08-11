# 安全策略

## 支持范围

当前公开候选为 `v0.7.x`。安全修复优先覆盖跨任务串账、证据伪造或错配、归档完整性、路径逃逸、凭证泄露和 report-only 边界绕过。

## 报告漏洞

涉及凭证、私人路径、可利用的路径逃逸或证据完整性绕过时，请使用 GitHub 仓库的 **Private vulnerability reporting**，不要在公开 Issue 中粘贴利用细节或真实数据。

普通非敏感问题可提交公开 Issue，并提供最小合成 fixture、预期结果和实际结果。不要上传真实 telemetry、Authorization/Cookie、API token、密码、私钥或 `.env` 内容。

## 安全边界

- SHA256 和外部 manifest/index hash 证明给定信任锚下的完整性，不证明原始证据真实性。
- 本工具不复制原始 telemetry，也不提供通用密钥脱敏器。
- 报告不是授权、业务验收、生产读回、原始账单或财务建议。
- 任何新增网络、模型、子进程、Agent 调度、daemon、cron、watch 或自动清理能力都属于超出当前安全模型的架构变更。
