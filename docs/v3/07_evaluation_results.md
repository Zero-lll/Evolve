# V3 阶段验收

![冻结测试联合通过率](comparison.svg)

[原始结果](../../experiments/v3/results/) · [冻结输入](../../experiments/v3/longitudinal_evaluation/frozen.json) · [逐日回放](week.html)

## 实验设计

24 个合成用户，每人 12 个决策点，合计 288 个。模拟日期每次推进 3–5 天，纠错与被纠正输入同日。8 人开发、16 人冻结，用户与表述分开，但情景模板共享，偏好和负重变化有限。使用本机 PostgreSQL 独立临时 schema、模拟训练时钟、按顺序输入。先出建议，再按合成标志模拟决策和部分训练记录。没有把未来反馈提供给规划器。

| 冻结测试 | 联合通过 | 需要调整判断 | 超时 | 平均 / P95 毫秒 |
|---|---:|---:|---:|---:|
| P0 固定 | 48/192 | 25% | 32 | 无计时 |
| P1 V2.1 接口映射 | 48/192 | 25% | 32 | 28.04 / 42.05 |
| P5 V3 本地规则 | 176/192 | 91.67% | 0 | 45.36 / 64.86 |

P1 来自 82d4e59 的「下一练怎么安排」接口，仅将 change 映射为缩短，其余保持。旧版没有同等日期接口，结果不能外推为旧版整体能力。P5 的 P50 为 44.80 ms，计时包括预览、确认、重新读取，不含后续接受与网络传输。P2–P4 未跑商业实测，未给分。

## 分项与限制

- [独立复核](../../experiments/v3/results/semantic.json)按日期、动作、时限和长期稳定性计算。预期事件类型出现 192/192，日期与动作各 176/192，层级粗分类 176/192。允许延期替代跳过，支持半小时、分钟、相对日和年月日归一。该类型命中指标不检查所有多余字段。
- 限时 32/32 满足，纠错样例保持原安排 16/16。16 次漏调、0 次无必要调整。16 次全部涉及同句包含今天取消和明天可练，见[错误分析](08_badcase_iterations.md)。
- 没有观察到未确认改写、基础计划变化或接受/保持后立即重复建议。每次重复读取都检查版本一致。冲突率仅统计超时，相邻重复由写入校验另行保护。没有独立量化所有跨日冲突和大范围改动。
- 非空解释与引用范围检查均通过，保持原案默认通过。偏好可检索 192/192，独立复测时段显示正确 16/16。这些不能证明解释质量、真实个性化收益或计划执行率。辅助本地模型与规则仅 4/12 一致，未纳入主分，未做人工双盲评审。
- 七天演示中，周四精简后和周六延期后均有对应动作训练记录。随机 actual 同时用于模拟决策和记录，不适合估算用户采纳率、逐组匹配率或因果改善。
- 历史回归集 V2 为 342/342，V2.1 泛化集为 129/180。后者纠错 35%、决策 0%、口语 55%，仍是重要缺口。两套评分任务与动态规划不同。

## 复现与构建

在本机实验库配置 DATABASE_URL，PYTHONPATH 包含 backend、项目根和 experiments，禁用外部模型。根目录依次运行以下命令。回放会覆盖同名本地实验输出，原记录由 Git 保留。P1 需改用归档版本后端并给 run.py 追加 legacy 参数。

~~~text
python experiments/v3/longitudinal_evaluation/run.py dev
python experiments/v3/longitudinal_evaluation/run.py test
python experiments/v3/longitudinal_evaluation/score.py
python experiments/v3/feedback_understanding/iterations.py
python experiments/v3/feedback_understanding/audit.py
python experiments/v3/adaptive_planning/week.py
python experiments/v3/adaptive_planning/render.py
python experiments/v3/report.py
~~~

本轮 pytest tests/evolve tests/test_release_contract.py 通过 72 项，493 条警告。前端 TypeScript 检查通过，Node 测试通过 366 项。H5 构建通过，有 2 条包体警告。微信构建契约通过，检查 27 个 JS 文件。浏览器合成账号验证了记一笔、确认、查看后天、接受、撤销与记录。未运行全仓其他后端测试、微信真机、真实麦克风或长期真人试用。
