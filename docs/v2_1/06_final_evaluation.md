# 06 · V2.1 本地验收

本次实验从 93702d5 开始。选用规则和受控工具，保留小模型作为离线候选。新测试严格命中从 108/180 提高到 129/180。决策类没有严格通过，当前版本不适合宣称开放域教练已经可靠。

![两套题的差距](figures/gap.svg)

| 指标 | [原版](../../experiments/v2_1/results/baseline_test.json) | [最终版](../../experiments/v2_1/results/final_test.json) |
|---|---:|---:|
| 严格通过 | 60.00% | 71.67% |
| 事实代理 P / R / F1 | 54.46 / 72.50 / 62.20% | 62.56 / 79.38 / 69.97% |
| 无关引用或输出 | 15.56% | 8.33% |
| 引用准确率 | 51.32% | 55.93% |
| 必需引用齐全 | 91.11% | 96.67% |
| 记忆误用代理 | 15.56% | 8.33% |
| 多轮成功 | 100% | 100% |
| 跨时推理 | 65% | 85% |
| 可检测无依据陈述 | 5.56% | 3.33% |
| 约束符合 | 83.33% | 85.56% |
| 澄清与拒答 | 83.33% | 90% |
| 平均查询毫秒 | 9.45 | 11.56 |

同一冻结测试提升 11.67 个百分点。旧模板和独立集相差 28.33 个百分点，同时包含评分差异。开发集到独立集相差 41/180，即 22.78 个百分点。原题 [旧判分与补充复核](../../experiments/v2_1/results/legacy_audit.json) 分列，无历史文件被替换。评审限制见 [评测定义](01_generalization_benchmark.md)，错误分解见 [迭代记录](05_badcase_iterations.md)。

## 交付验证

* PostgreSQL 临时 schema 的 [最终回放](../../experiments/v2_1/results/release_test.json) 与 [原 342 题](../../experiments/v2_1/results/release_legacy_test.json) 在补齐动作与周频反馈后再次核对，522 道回答文本、逐题通过标记与冻结方案一致。原集合事件操作 ADD 808、UPDATE 72、NONE 18、DELETE 36 全部通过。
* 后端 tests/evolve 共 60 项全通过，有 420 条警告。前端 Node 366 项全通过，TypeScript 无报错，H5 构建通过，资源和入口大小均超过 Webpack 推荐值。未进行微信真机验证或人工评审。
* [产品确认链](../../experiments/v2_1/results/product.json) 8 个合成账户全部符合预期。无付费请求，无真实数据上传，不变更云端。测试用 H5 构建未替换已有运行中的演示服务。

## 实验索引

1. [新题与严格评分](01_generalization_benchmark.md)
2. [模型筛选、成本和预算](02_llm_model_selection.md)
3. [产品学习机制](03_behavior_learning_design.md)
4. [配对消融](04_personalization_ablation.md)
5. [失败分析与两轮迭代](05_badcase_iterations.md)
6. [产品取舍](07_product_decisions.md)
7. [简历与面试](08_resume_material.md)

## 重放方法

只读检查可运行 `python experiments/v2_1/verify.py`，无需连接数据库或加载模型。

使用 [环境记录](../../experiments/v2_1/results/environment.json) 的本地 CPU 环境，启动独立 PostgreSQL 与 pgvector，设置本地 DATABASE_URL 和专用 TEST_DATABASE_URL，清除商业密钥。按仓库现有虚拟环境将根目录、backend、experiments 加入 PYTHONPATH。仅在实验副本中重跑固定输出名脚本，避免覆盖存档。在仓库根目录下依次执行以下命令。

```sh
python experiments/v2_1/generalization/run.py reproduction test
python experiments/v2_1/generalization/audit.py
python experiments/v2_1/behavior_learning/compare.py
python experiments/v2_1/behavior_learning/product.py
python experiments/v2_1/ablation/run.py
python experiments/v2_1/visualize.py
```

本地权重位于 .venv/models，文件名与哈希见环境记录。重跑选型依次执行 model_selection 下 trials.py、expand.py、architecture.py、report.py、judge.py。架构和评审脚本分别读取已冻结的开发集原版轨迹与独立集最终轨迹。图表只读取离线结果，不调用模型。旧回放通过导入 experiments/replay.py 后将 OUT 指向新的结果目录，再调用 run，禁止覆盖 V2 原始数据。
