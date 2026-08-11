# 贡献指南

感谢参与 Token ROI Report。项目优先保证记账正确性、证据可追溯和 report-only 边界，不以增加自动化为默认方向。

## 接受的贡献

- runtime adapter 的显式字段映射；
- Schema、确定性 renderer、报告本地化和可复核样例；
- unknown 传播、计数器 reset、跨任务隔离、归档篡改和路径逃逸测试；
- 文档、兼容性和隐私边界修正。

不接受把项目改成 Agent 调度器、后台监控器、权限控制器或自动模型选择器的改动。

## 提交要求

1. 不提交真实凭证、本机绝对路径、真实会话 ID、私人仓库标识、owner/lease 引用或未经脱敏的 telemetry。
2. 新 provider 字段必须保留来源语义；不得把不同厂商的 cache、reasoning 或 tool token 强行等同。
3. 缺失证据必须保持 `unknown/null`，不得默认为 `0`。
4. 行为变化必须增加 focused test；Schema 变化必须版本化并说明迁移。
5. 不得削弱 `report_only=true`、`action_capabilities=[]`、`authorization_effect=none`。

## 本地验证

```bash
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
python3 -m py_compile scripts/*.py
python3 validation/validate_deliverables.py
```

Pull request 应说明：修改目的、输入证据口径、unknown 处理、测试结果、兼容影响和隐私检查结果。
