# 动态规划评测

[冻结输入](../../experiments/v3_1/planning_agent/held.json)含 80 个检查点。每类八例，使用固定情景、不同日期、负荷和背景表达。验证预期动作是否存在于正确日期的候选集合，候选是否通过本地约束检查，生成时是否保持原安排。延期、交换、三日重排要求相应类型出现。多个可选方案并存时，命中一项即可。未衡量排序第一的质量。

| 组别 | 候选命中与校验联合通过 | 说明 |
|---|---:|---|
| [A](../../experiments/v3_1/results/A_held.json) | 24/80 | 归档 6bf9781 的 signals 与 daily.recommend，使用相同状态投影 |
| [本地多候选](../../experiments/v3_1/results/F_local_held.json) | 80/80 | 纯策略检查，无数据库、网络与商业模型 |
| B 直答、C 加记忆、D 加状态、E 受控工具、F 工具与候选 | 未测 | [同题脚本](../../experiments/v3_1/planning_agent/paired.py)已准备 10 点，每次选一个动作，不能与集合命中直接比较 |

两组原安排在生成前后均保持不变。旧版通过多日期限时、完成后保持和锁定三类。新方案对开发集模板有明显先验，不能据此推算真实效果。[额外自由口语](../../experiments/v3_1/results/unseen.json)20 条中 16 条命中目标类型、日期和指定字段，仅测 signals，不代表完整 Agent 准确率。

[复核脚本](../../experiments/v3_1/longitudinal_evaluation/audit.py)对旧系统已存回答检查单位等价、数字边界、日期、否定和操作类别。V2.1 的 180 条中动作一致 154 条，有目标值的 120 条中 97 条匹配全部所需值。该检查不能替代语义评审。V3 原分 176/192 保留，16 个多日期输入缺少另一日的输出，未做补分。没有独立模型或人工裁决结果。

复现时先将 git archive 6bf9781 backend/app/evolve/fragments.py backend/app/evolve/daily.py 导出至 .venv/ev31-base，保留目录结构。根目录 PYTHONPATH 包含 backend、项目根和 experiments。运行 python experiments/v3_1/planning_agent/challenge.py held。连续回放使用本机专用实验库，运行 longitudinal_evaluation/sequence.py。
