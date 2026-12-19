# 错误分析和两轮解析优化

固定 [12 条开发样例](../../experiments/v3_1/planning_agent/dev_errors.py)，每条检查目标事件、日期及分钟值。三轮均为本机离线重放，没有商业账单。

| 迭代 | 命中 | 变化 |
|---|---:|---|
| [起点](../../experiments/v3_1/results/errors_r0.json) | 4/12 | 对「没能去」「不太想动弹」等表达漏提 |
| [第一轮](../../experiments/v3_1/results/errors_r1.json) | 8/12 | 分离意愿与实际缺席；仍漏掉明晚、一刻钟和抽得出半小时 |
| [第二轮](../../experiments/v3_1/results/errors_r2.json) | 12/12 | 扩展时间词、中文分钟数和跨日空闲表达 |

连续回放发现「周六下午」会被数字标准化转换成「周6下午」，导致追问落到周四。[修复前](../../experiments/v3_1/results/sequence_before.json)和[修复后](../../experiments/v3_1/results/sequence.json)均保留。新增测试断言对应周六日期。

独立自由表达另有四条失败，涉及「过两天」「腾出来半个小时」「健身没去成」「就想瘫着」。保留错误，未反复用同一批样本调参。
