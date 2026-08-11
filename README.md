# Token ROI Report

[English](README.en.md) · 中文

> 当前版本：`v0.8.0-alpha`。核心是任务 Token 剖析；ROI 是基于剖析事实的第二层汇报。

这是一个本地、确定性、report-only 的任务记账工具。它把外部显式提供的 Token、缓存、模型、运行环境、阶段、会话、Agent、Git worktree、账单和验收证据归一化，回答两类问题：

1. **任务实际怎么消耗 Token**：输入、缓存输入、输出、模型、运行环境、角色、阶段、类别、会话和长任务链路分别发生了什么；
2. **这些事实能支持什么 ROI 汇报**：Token 预算执行、权威成本和财务 ROI 的证据是否齐备。缺证据即 `unknown`，不会制造结论。

工具本身调用 **0 个模型**，不联网，不生成建议，不推荐模型，不决定继续或暂停任务，也不调度 Agent。JSON 固定包含 `report_only=true`、`action_capabilities=[]`、`authorization_effect=none`。

## 三种配套报告

- `report_log`：最短审计日志，用于快速索引同一报告族和配套完整报告；
- `full`：完整任务 Token 剖析与 ROI 汇报，适合阶段或项目复盘；
- `session_short`：可嵌入 AI 会话任务报告的短报，首屏展示 Token 总量、输入/缓存/输出、预算执行、缓存占比、财务 ROI 证据边界和最新会话。

三种报告共享 `report_family_id`。审计套件使用外部保存的 index SHA256，同时校验日志、完整报告、短报、文件名和 canonical hash，避免日志索引与完整报告断链。

## 模型与运行时

契约不是 Codex 专用。`provider`、`runtime`、`model_id`、`model_version`、`service_tier`、`reasoning_effort` 和 `inference_profile` 分开保存。运行时明确提供 `gpt-5.6-sol`、`gpt-5.6-luna`、Claude、K3、MiMo、Multica 或 OpenHands 模型标识时可原样记录；缺少权威字段时显示“模型身份未记录”，不会猜成默认模型，也不会把 `max` 误拼进 model ID。

## 安装与快速验证

要求 Python 3.11+，依赖 `jsonschema>=4.18` 与 `referencing>=0.30`。

```bash
git clone https://github.com/wuzhikun364-blip/token-roi-report.git
cd token-roi-report
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
python3 validation/validate_deliverables.py
```

生成 Token 剖析报告：

```bash
python3 scripts/collect-token-roi-inputs.py \
  --stable-task-id TASK-1 --project PROJECT --size-tier small \
  --planned-stage development --planned-seat worker:gpt-5.6-sol \
  --input evidence.json --output normalized.json

python3 scripts/render-token-roi-report.py \
  --input normalized.json --output-json report.json --output-markdown report.md
```

生成可嵌入会话的三报告套件：

```bash
python3 scripts/render-worktree-report-suite.py \
  --normalized-input worktree-normalized.json \
  --token-roi-report report.json \
  --output-dir report-suite --language zh-CN --report-trigger stage_exit
```

所有输入、输出目录都必须显式指定。归档与套件均拒绝覆盖、额外成员和 symlink/path 逃逸。

## 指标边界

- canonical Token 总量只按已证明语义计算；`cached_input_tokens` 单列，不盲目再次计入总量；
- Token 预算只显示使用率、剩余、偏差和 `within|over|unknown|not_configured`，不再称为“经济性”或“效益指数”；
- 财务 ROI 只有在同一任务、同一验收成果、同一时间范围和币种下同时存在真实收益与权威成本时才允许计算；当前缺收益证据时必须为 `unknown`；
- 报告只给事实、归因、证据状态和审计链接，不给开发建议。生产 AI 可以另行读取报告生成建议，并单独记账。

完整中文样例见 [会话短报](examples/worktree-session.session_short.zh-CN.md) 和 [完整复盘](examples/worktree-session.full.zh-CN.md)。架构、安全、隐私、迁移与公开边界见 `docs/`。代码采用 [MIT License](LICENSE)。
