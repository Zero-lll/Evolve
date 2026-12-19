# 商业模型选型与数据边界

## 候选与成本

下表按调研时官方短上下文、人民币每百万 token 口径。实际权限、模型别名、时段、地域和账号配额以调用时控制台为准。两家均提供 JSON 与工具接口，实测兼容性待验证。

| 候选 | 输入 / 输出 | 限制参考 | 入口 |
|---|---|---|---|
| [qwen-flash](https://help.aliyun.com/zh/model-studio/qwen-flash) 北京 | 0.15 / 1.5 | 约 30,000 RPM，1,000 万 TPM | [百炼](https://bailian.console.aliyun.com/) |
| [deepseek-flash](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) | 未命中缓存按峰值 2 / 8 预留，低峰 1 / 4 | 并发参考 2,500 | [DeepSeek](https://platform.deepseek.com/api_keys) |

两者都适合进入中文成本对照。按约 350–500 次请求、60 万输入和 15 万输出估算，合计约 0.32–2.40 元。授权只涵盖合成数据，合计最高 10 元。无专用密钥，远端调用 0，实际外部 token 0，费用 0 元。无胜出者、真实延迟或月成本结论。

[百炼隐私说明](https://help.aliyun.com/zh/model-studio/privacy-notice)说明了训练用途和存储边界，不能据此承诺零留存。公开服务还需核对[百炼协议](https://terms.alicdn.com/legal-agreement/terms/common_platform_service/20230728213935489/20230728213935489.html)。DeepSeek 的数据处理和开发者责任见[隐私政策](https://cdn.deepseek.com/policies/zh-CN/deepseek-open-platform-privacy-policy.html)与[开放平台协议](https://cdn.deepseek.com/policies/zh-CN/deepseek-open-platform-terms-of-service.html)。本轮不对外提供服务，个人记录、真实语音和个人档案均不进入选型脚本。改变数据范围须另行授权。

## 执行方法

服务端进程变量 EVOLVE_V3_QWEN_KEY、EVOLVE_V3_DEEPSEEK_KEY 或本机忽略的 .venv/v3.env，每行一个变量。禁止传入前端。根目录配置 PYTHONPATH 为 backend、项目根目录、experiments。运行 python experiments/v3/model_selection/run.py 默认只做本地验证；已授权的专用合成实验使用 --authorized-synthetic。固定样本校验摘要，断点续跑共用 .venv/v3-budget.sqlite，严禁重置绕过预算。每次 HTTP 前事务预留 8192 输入和 512 输出，按用量结算，失败保留预留。重试和工具轮次计入 500 次总限额，可能提前截断。

先两家各 40 题，完整且失败率低于 20% 才可按事件 F1、意图 Macro-F1、操作及决策均分入围。优胜者追加 120 题，再以两条完整序列各 12 点比较 P2 当前反馈、P3 加历史、P4 加近期状态。A–F 使用相同前 30 题，依次为简化规则、直答、加记忆、加工具、加基础校验、按句长分流。P4 是近期摘要代理，E 只检查时长缺失和证据范围，F 是启发式基线。

[本地协议记录](../../experiments/v3/results/protocol.json)验证了模拟查询和第二轮输出。另在临时目录以 MockTransport 跑通 14 个报告分支。模拟用量不计入费用。基础规则代理 40 题事件 F1 为 0.40，意图 Macro-F1 为 0.14，不能代表完整教练。

样本以场景和历史组合计数。160 题共 52 种不同原句，筛选和扩展之间有 36 种原句重叠。扩展用于观察不同上下文下的一致性，不能作为独立措辞泛化测试。
