# 隐私与公开 fixture

默认只记录源引用、size 和 SHA256，不复制原始 telemetry。公开 fixture 必须使用虚构 stable task、session、thread、Agent、worktree、branch、HEAD、owner/lease 和 repo 标识；worktree path 使用相对路径或 `fixture://` 占位 URI。

发布前应扫描并拒绝：本机绝对路径、真实用户名、私人仓库名、真实会话 ID、owner/lease 引用、Authorization/Cookie、API token、密码、私钥和 `.env` 内容。源 SHA256 也可能成为关联标识；公开样例只应对合成源生成 hash。工具不会自动脱敏调用方自己的输入，因此公开前仍需人工审查。
