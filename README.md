# Token ROI Report

[English](README.en.md) · 中文

> 当前版本：`v0.7.0-alpha`。这是可运行、可测试的开源候选，不是 Agent 管理器、财务系统或业务验收系统。

一个本地、确定性、report-only 的多 Agent 记账候选工具。它把显式提供的生命周期、Token、账单、业务验收、会话和 Git worktree 快照归一化为 JSON，并生成中文或英文业务 Markdown。

它不会调用模型或网络，不会发现或调度 Agent，不会创建/切换会话或 worktree，也不会改变权限、gate、测试、审计、业务验收或任务终止。所有输出路径由调用者显式指定。

## 三种阅读形式

- `report_log`：最短审计索引。记录 task、证据截止时间、诊断数、`report_family_id` 和配套完整报告 canonical SHA256。
- `full`：完整复盘。包含 Token 投入产出、会话、执行角色、运行环境、精确模型证据、Git 工作树、未提交改动、负责人/租约、新鲜度和提交版本分叉。
- `session_short`：会话 Token 效益简报。首屏显示 Token 消耗、预算使用率、非财务预算效益指数、经济性和财务 ROI 证据边界，再显示最新会话与异常。

三种形式共用同一 canonical 数据口径。日志版和完整复盘版由同一个 `report_family_id` 关联，日志版保存完整报告的确定性文件名与 canonical SHA256。推荐用三报告套件一次生成并校验三者；单独一个哈希只能做索引，不能充当真实性凭证。报告日志是一次一条的不可变 artifact；脚本不会自动追加、轮转或清理日志。

`--language zh-CN|en` 控制 Markdown 语言，JSON 字段名保持稳定，便于跨语言审计。公开样例见 `examples/worktree-session.*.zh-CN.md` 与 `examples/worktree-session.*.en.md`。输入 fixture 使用虚构标识和占位路径，不包含本机绝对路径、真实会话 ID、owner/lease 或私人仓库名。

## 适合谁

- 需要比较多个 Agent、模型、会话和 Git worktree 投入的研发负责人；
- 需要保留可复核 Token 预算证据的个人开发者或团队；
- 需要中文/英文三种报告，但不希望引入新的调度或监控控制面的项目。

## 安装与运行

要求 Python 3.11+，依赖 `jsonschema>=4.18` 与 `referencing>=0.30`。本项目无需网络服务或后台进程。

```bash
git clone https://github.com/wuzhikun364-blip/token-roi-report.git
cd token-roi-report
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
```

如果要作为 Agent Skill 使用，再由使用者人工复制或链接到对应运行时的 Skill 目录。仓库本身不会自动安装、启用或修改任何 Agent 配置。

```bash
python3 scripts/collect-worktree-session-snapshots.py \
  --stable-task-id roi-demo \
  --observed-as-of 2026-08-10T02:30:00Z \
  --input fixtures/worktree-session-snapshots.json \
  --output /explicit/output/worktree.normalized.json

python3 scripts/render-worktree-session-report.py \
  --input /explicit/output/worktree.normalized.json \
  --token-roi-report examples/complete.report.json \
  --report-form full \
  --language zh-CN \
  --report-trigger stage_exit \
  --output-json /explicit/output/worktree.report.json \
  --output-markdown /explicit/output/worktree.report.md

SUITE_RESULT="$(python3 scripts/render-worktree-report-suite.py \
  --normalized-input /explicit/output/worktree.normalized.json \
  --token-roi-report examples/complete.report.json \
  --output-dir /explicit/output/report-suite \
  --language zh-CN \
  --report-trigger stage_exit)"

EXPECTED_INDEX_SHA256="$(printf '%s' "$SUITE_RESULT" | \
  python3 -c 'import json,sys; print(json.load(sys.stdin)["audit_index_sha256"])')"

python3 scripts/verify-worktree-report-suite.py \
  --report-suite /explicit/output/report-suite \
  --token-roi-report examples/complete.report.json \
  --expected-index-sha256 "$EXPECTED_INDEX_SHA256"
```

将 `--report-form` 改为 `report_log` 或 `session_short` 即可生成另外两种形式；将 `--language` 改为 `en` 生成英文版。

模型不会被拼成一个含糊展示名。每条快照分别保存 `provider`、`runtime`、`model_id`、`model_version`、`service_tier`、`reasoning_effort` 与 `inference_profile`。例如可明确表达 `model_id=gpt-5.6-luna` 且 `reasoning_effort=max`；不能自行改写成 `gpt-5.6-luna-max`。契约可接收任意 provider 的权威模型 ID，因此不只支持 Codex；但它不是联网模型目录，无法从缺失 telemetry 猜出模型。JSON 的缺失值仍为 `unknown`，中文报告会改写为“模型身份未记录”，不会显示成一整行 `unknown`。

Token 预算效益指数以 100 为预算基准，计算式为 `Token 预算 / Token 实际消耗 × 100`，且只在 Token 总量、正数预算和明确实测的已验收成果都存在时计算。它是预算执行指标，不是财务收益率。真正财务 ROI 需要同一任务和验收成果的明确收益证据与权威成本；缺任一项就显示“无法计算”。

只需低成本心跳时运行 collector 即可；完整 renderer/archive 由外部流程在阶段出口、超预算或异常时显式调用。统计本身消耗 0 模型 Token。

## 开源与安全

代码采用 [MIT License](LICENSE)。架构、安全、隐私、兼容与迁移说明见 `docs/`；公开能力与限制见 [公开说明](docs/PUBLIC_NOTICE.md)；开源维护方案见 [开源方案](docs/OPEN_SOURCE_PLAN.md)。提交修改前请阅读 [贡献指南](CONTRIBUTING.md) 和 [安全策略](SECURITY.md)。

中文与英文完整三报告样例分别位于 `examples/report-suites/zh-CN/` 和 `examples/report-suites/en/`。所有公开 fixture 使用合成标识和占位路径，不应包含本机路径、真实会话 ID、私人仓库信息或凭证值。
