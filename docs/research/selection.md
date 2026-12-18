# P1 · 记忆系统选型记录

## 决策

复用 PostgreSQL + pgvector，以事务型记忆管理、结构化历史和按需统计补上生命周期。小程序只传意图和待核对的指针。已确认的数字永远从训练和体重原表读取。保留本地 BGE 做语义召回。先做证据过滤，再做简单排序。暂不引入图数据库、外部托管记忆和无人确认的生成式写入。

## 候选与来源

[源码快照索引](../../experiments/results/sources.json)记录公开源文件 URL、内容 SHA-256、许可证和抓取时 Python 包索引版本。HEAD 与 PyPI 发行版可能不同。只有标为实测的组件进入了实验。

| 方案 | 可借鉴设计与来源 | 代价及结论 |
|---|---|---|
| Mem0，Apache-2.0 | [源码](https://github.com/mem0ai/mem0)与[论文](https://arxiv.org/abs/2504.19413)讨论自动提取及更新 | 选取增删改语义，现阶段不能让生成结果绕过领域校验。未运行整套框架 |
| Zep / Graphiti，Apache-2.0 指开源 Graphiti | [时序图项目](https://github.com/getzep/graphiti)保留事件与关系演化 | 适合复杂关系，目前按账号、日期、动作即可精确关联。额外图服务、删除链和迁移成本尚无实测收益 |
| Letta，Apache-2.0 | [Letta](https://github.com/letta-ai/letta)与 [MemGPT](https://arxiv.org/abs/2310.08560)的工作上下文与外存分工 | 采用受限工作记忆指针。自主改写档案需要额外权限设计 |
| LangGraph Store，MIT | [文档](https://docs.langchain.com/oss/python/langgraph/memory)与[实现](https://github.com/langchain-ai/langgraph)。实测 1.2.25，checkpoint 4.4.1 | 用户 namespace 易用，InMemoryStore 只做原型。持久化、删除传播和提案原子性仍需设计 |
| PostgreSQL 16.15 + [pgvector](https://github.com/pgvector/pgvector) 0.8.6，PostgreSQL License | 原系统实测。单库 SQL 事务和向量检索 | 已有行锁、所有者与权限边界。保留数据库，修复失效范围和时间语义 |
| [SQLite](https://www.sqlite.org/copyright.html) 公有领域 + [FAISS](https://github.com/facebookresearch/faiss) MIT | 实测 SQLite SQL 子项，未部署 FAISS | 单机轻量，但索引与主库需要双写、恢复与同步擦除，多用户已有 PostgreSQL |
| 自研混合记忆管理，沿用仓库 MIT | 实测时间过滤、重要性、相关性与轻量重排。候选只读合成语料 | 业务可解释性好，需持续补充难例与迁移测试 |

审查门槛独立于总分。所有者过滤必须在检索前执行，删除后不得返回旧值，外部模型不能收到真实记录，许可证需可复核。候选的源码审查没有替代运行验证。未经真实隔离与删除验收的外接系统不接入生产。许可证针对公开代码，托管服务条款、权重和评测语料须分别审查。

## 权重与取舍

下表是工程决策打分，1 到 5 分，越高越适合现有项目。未测的候选只作审阅，成本分代表新增基础设施复杂度，不代表报价。依次为准确、冲突、个性、时间、检索、接入、运行成本、维护、解释。权重为 20、15、15、10、10、10、10、5、5。

| 方案 | 准 | 冲 | 个 | 时 | 检 | 接 | 成 | 维 | 解 | 加权 / 5 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Mem0 |4|4|3|3|3|2|2|3|3|3.15|
| Graphiti |4|4|4|5|3|1|1|2|5|3.35|
| Letta |3|3|4|3|3|2|2|3|3|2.95|
| LangGraph |4|3|3|3|4|4|4|4|3|3.55|
| 原有 PostgreSQL |3|3|3|3|4|5|5|4|4|3.60|
| SQLite + FAISS |3|2|2|3|4|2|5|3|3|2.90|
| PostgreSQL 加自研管理 |4|5|4|5|4|4|5|4|5|4.40|

## 对照依据

- [真实应用回放](../../experiments/results/baseline_dev.json)使用事务、规则、原版教练与本地模型，在开发集 114 题中答对 72 题。证据召回均值 0.750。真实服务的延迟包含数据库和模型调用。
- [同语料检索](../../experiments/results/retrieval_dev.json)共 78 个有证据且非整周聚合的问题。SQLite 结构化检索 0.9615，LangGraph 原生向量 0.8141、扩召到 20 条再做业务过滤 0.9006，带时间过滤的混合排序 0.9679，附加词面重排 0.9712。这个层次预编码向量，计时不含编码。混合原型的表现不能当作正式服务验收。多语言 MiniLM 384 维的纯向量 0.7949 低于 [BGE](https://huggingface.co/BAAI/bge-small-zh-v1.5) 512 维。候选 [MiniLM 量化版](https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2) 只用于实验。
- [抽取第一轮](../../experiments/results/extract_llm.json)本地 [Qwen2.5 0.5B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF)（Apache-2.0），通过 [llama.cpp](https://github.com/ggml-org/llama.cpp) 的 Python 绑定运行。常见失败是返回空对象。[加入五个示例和严格 JSON Schema 后](../../experiments/results/extract_tuned.json)，B 的 F1 从 0.0444 提升到 0.3590。D 达到 0.6207，但误报 20 个字段，规则仅 1 个。E 仅计校验后交给人确认的内容，不虚拟用户决定。确定性规则优先，遇到不清楚的输入请求核对。不能把小模型结果推广到未测的商业模型。

## 封存复核与上线选择

[测试用户的检索对照](../../experiments/results/retrieval_test.json)覆盖 233 道证据题。SQL Recall@5 为 95.71%，BGE 与 LangGraph 原生检索均为 80.47%，加时间和状态管理后为 96.57%，轻量重排为 97.32%。比较的共同输入为合成记忆文本，SQL 是 SQLite 原型，正式 PostgreSQL 在另一路端到端回放验证。重排多出的 0.75 个百分点依赖少量动作词，先保留为候选。

[同模型对照](../../experiments/results/ablation_test.json)共 1,008 次生成。M5 仅通过 16/126，弱于 M2 和 Framework 的 21/126。复核发现无关训练建议干扰了事实问答。[只向相关意图提供统计信息](../../experiments/results/focus_dev.json)在开发集有所改善，仍不能支撑无监督写入。因此正式私人路径保留原业务工具和 PostgreSQL，把 Qwen 与 LangGraph 留在可复现实验中。商业大模型暂未验证。需要重新评估的条件包括真人多轮表达出现大量规则漏识别、查询涉及多实体关系或独立评测证实重排收益稳定。

性能诊断还发现新库批量写入后可能有慢查询。对大批量导入的运维建议是导入结束后更新目标表统计，见[四次实测](../evaluation/README.md)。日常不对每次写入执行 ANALYZE。
