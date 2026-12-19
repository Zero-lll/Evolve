# CloseAI Asia 接入核验

按用户后续要求，仅保留 DeepSeek。通过专用密钥只读访问 /v1/models 与 /dashboard/billing/credit_grants，均返回 HTTP 200。列出 115 项，余额大于零。[脱敏记录](../../experiments/v3_1/provider_validation/discovery.json)保留初筛清单，不含余额、请求头或用户标识。

| 平台模型 | 处理 | 原因 |
|---|---|---|
| deepseek-v4.1-flash | 首选，未测推理 | 账号可见，用户指定 DeepSeek |
| deepseek-v4.1-flash-1214 | 可见，未测 | 同系列固定版本，不将别名视为独立对照 |
| qwen3.8-flash、gpt-4.1-nano、gpt-4o-mini | 排除 | 用户缩小范围，没有发起推理 |

[接入文档](https://doc.closeai-asia.com/tutorial/library.html)列出兼容入口 https://api.openai-proxy.org/v1 。[接口说明](https://doc.closeai-asia.com/tutorial/api/openai.html)列出余额查询。[平台介绍](https://doc.closeai-asia.com/tutorial/introduction.html)说明转发服务收费。[定价页](https://www.closeai-asia.com/pricing)公示商务、研发和大客户三档倍率 1.5、1.25 和 1.1，部分模型例外。未取得本账号该模型的结算币种、输入输出和缓存价。模型列表不代表工具调用等能力已开通。

[服务条款](https://doc.closeai-asia.com/legal/terms-of-service.html)第 3、4 节要求遵循平台计费规则，禁止向中国境内公众提供公开服务。没有公开部署、充值、压测或接入其他项目密钥。当前无法按实测质量、速度或单价排名。

[探测脚本](../../experiments/v3_1/provider_validation/probe.py)依次检查普通中文、JSON、只读工具回传。通过后可运行[20 题筛选](../../experiments/v3_1/model_selection/screen.py)，复用 V3 哈希固定输入。没有对原始答案做改动。
