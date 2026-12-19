# CloudBase 部署可行性

## 账号核查与公开规格分开看

2026-12-19 用 CloudBase 的环境详情、用量、云托管列表与 PostgreSQL 只读 SQL 核查。上海体验版状态正常，2027-06-18 到期，未自动续费。当前周期资源点仍有余量，实数在本机交付说明中列出，不向公开仓库提交环境标识、域名、账户余额或订单。只看到原应用一项服务。未创建、发布、关联、修改或停止服务。

[官方限制](https://docs.cloudbase.net/run/limitation)给出每环境 15 个服务、合计 28 个运行实例、请求 60 秒和 20M 限制。数量上有空间。账号返回环境级 500 QPS，不能当作单实例并发。官方限制页要求超限按量，当前账号的 EnableOverrun 为 false，且资源点口径与旧文档有差异。创建第二服务的实际权限、实例上限和计费须先由控制台确认，不能承诺免费。不要为测试修改原环境计费开关。

[弹性伸缩](https://docs.cloudbase.net/run/introduction)支持缩至零，冷启动成本待实测。[云托管部署规格](https://docs.cloudbase.net/ai/agent-development/deployment/cloud-run)提供 CPU 与内存 1:2 配置示例。建议先评估 1 核 2GB、单实例、单进程、并发 1–2，模型冷加载后再压测。没有给 Evolve 分配域名，默认 HTTPS、微信关联、外网出口及私有访问策略均未验证。[构建计费通知](https://docs.cloudbase.net/changelog/announcement/pipeline-build-billing)列明 2026-12-21 起构建 CPU 每核分钟 0.006 元，16 核一分钟约 0.096 元。实例、流量、镜像存储及数据库另计，实际以账号报价为准。

## 持久化选择

| 选项 | 已知条件 | 上线门槛 |
|---|---|---|
| 当前 CloudBase 共享 PG | 实测 PostgreSQL 17.11，pg_available_extensions 显示 vector 默认版本 0.8.2-tdb，installed_version 为空 | 先确认能隔离独立数据库、角色和连接串，支持扩展、DDL、TLS 和恢复。未授权不能在原库执行迁移或装插件 |
| 同地域腾讯云 PostgreSQL | [腾讯云向量扩展](https://cloud.tencent.com/document/product/409/132364)有托管路径 | 优先独立实例，确认版本、内网、备份窗口、SSL 及最低实例报价。成本可能高于体验额度 |
| Neon Free | [官方套餐](https://neon.com/docs/introduction/plans)提供免费试验额度和有限恢复窗口 | 仅建议合成测试。境内延迟、跨境处理条件、连接池、扩展及恢复能力未实测 |
| 自有持久主机 | 本机 PG16 和 vector 0.8.6 已跑通，迁移量小 | 自负主机、加密、备份、可用性。个人电脑关机后无法使用，不适合全天试用 |

建议先核实同地域 CloudBase 共享实例能否真正隔离，不能则评估独立托管库。无新增购买和探测性公网部署，未获取精确的账户报价或实际跨区时延。所有方案都须独立凭证、TLS 校验、限制连接池并预留迁移连接，先做恢复演练。单实例本地卷仅用于本地 Compose，不可把容器临时盘作为云端数据库或费用账本。
