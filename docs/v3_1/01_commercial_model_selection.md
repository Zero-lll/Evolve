# CloseAI Asia 接入核验

按用户后续要求，仅保留 DeepSeek。通过专用密钥只读访问 /v1/models 与 /dashboard/billing/credit_grants，均返回 HTTP 200。列出 115 项，余额大于零。[脱敏记录](../../experiments/v3_1/provider_validation/discovery.json)保留初筛清单，不含余额、请求头或用户标识。

| 平台模型 | 处理 | 原因 |
|---|---|---|
| deepseek-v4.1-flash | 未调用别名 | 账号可见，用户指定 DeepSeek |
| deepseek-v4.1-flash-1214 | H5 实测 | 工具调用 20/20，时间字段匹配 18/20 |
| deepseek-v4.1-flash-1017 | 仅实验 | 事件 F1 较高，工具调用 19/20，时间字段匹配 14/20 |
| qwen3.8-flash、gpt-4.1-nano、gpt-4o-mini | 排除 | 用户缩小范围，没有发起推理 |

[接入文档](https://doc.closeai-asia.com/tutorial/library.html)列出兼容入口 https://api.openai-proxy.org/v1 。[接口说明](https://doc.closeai-asia.com/tutorial/api/openai.html)列出余额查询。[平台介绍](https://doc.closeai-asia.com/tutorial/introduction.html)说明转发服务收费。[定价页](https://www.closeai-asia.com/pricing)公示商务、研发和大客户三档倍率 1.5、1.25 和 1.1，部分模型例外。已根据用户提供的账户截图核对美元单价，详见[成本](06_cost_and_latency.md)。模型列表不代表工具调用等能力已开通。

[服务条款](https://doc.closeai-asia.com/legal/terms-of-service.html)第 3、4 节要求遵循平台计费规则，禁止向中国境内公众提供公开服务。没有公开部署、充值、压测或接入其他项目密钥。不把同系列的两个日期版本当作两个供应商。

[探测脚本](../../experiments/v3_1/provider_validation/probe.py)依次检查普通中文、JSON、只读工具回传。通过后可运行[20 题筛选](../../experiments/v3_1/model_selection/screen.py)，复用 V3 哈希固定输入。没有对原始答案做改动。

## 同题筛选结果

每版用同一批 20 条合成输入，包含复用模板和不同用户历史。下表的事件指标按题取平均，时间统计包含两轮请求。最终解析通过不代表建议正确。

| 版本 | 事件精确率 / 召回率 / F1 | 意图 Macro-F1 | 工具调用 | 通过结构与证据检查 | 动作严格匹配 | P50 / P95 秒 |
|---|---|---:|---:|---:|---:|---:|
| [1214](../../experiments/v3_1/results/screen-deepseek-v4.1-flash-1214.json) | 53.3% / 60.0% / 55.7% | 62.8% | 20/20 | 18/20 | 3/20 | 6.11 / 11.69 |
| [1017](../../experiments/v3_1/results/screen-deepseek-v4.1-flash-1017.json) | 68.3% / 72.5% / 69.0% | 62.8% | 19/20 | 18/20 | 2/20 | 6.80 / 11.93 |

暂用 1214 做内部只读工具和候选解释，原因是本批工具成功率、分钟字段和中位耗时占优。1017 的事件提取更好。动作命中率都低，部分无须调整的输入输出 null 而标准为 keep。没有足够证据证明商业模型自主排程比规则更好。没有按缺失的安全和事实标签编造加权总分。
