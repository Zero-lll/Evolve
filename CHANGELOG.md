# Evolve · 历史版本与实验记录

[返回项目首页](README.md) · 本文保留 4.1.0 及更早版本的设计、测试与使用记录。

<p align="center"><strong>练完了，随口记一笔。</strong></p>

<p align="center">
  一个有长期记忆的 AI 私人教练。记住你练了什么，也记住你为什么停下来。
</p>

## V4.1.0 · 微信云端体验版

云函数已部署，小程序代码已上传微信开发者后台，尚未提交公众审核。长期体验码当前指向的版本待核对。

**按住「记一笔」说话，松手保存，上滑取消。** 访客可以用合成日记试用。进入「记忆 → 私人空间」登录微信后，记录按账号同步。录音转写需要联网。已提交的文字在弱网下可暂存本机，恢复连接后重试，同一条记录有冲突时保留待核对内容。

教练会结合近期时间限制、训练规律和实际完成情况，预览未来七天的调期、精简或互换。用户可以采用或撤回建议。额外加练单独标记，补组按动作、重量和次数核对。个人 AI 默认关闭，授权空间可开启。模型只接收匿名候选菜单或周训练天数。

**验证结果**　20 项 Node 测试和 14 项 Python 测试全部通过。两轮云端合成测试通过。用户在本轮首个预览包验证了转写、单条保存和上滑取消。最终包的弱网恢复仍需跨设备真机复测。本轮未新增付费模型调用。

[验收记录与复测命令](docs/v4_1/acceptance.md) · [云端架构与发布条件](docs/v4_1/release.md) · [构建步骤](tools/wechat/README.md#重建) · [开发日志](docs/development-log.md)

## V4.0.2 · 历史存档

2026-12-20 已上传微信体验版，尚未提交公众发布审核。体验成员打开后可免注册试用。按住「记一笔」说话，松手后自动转写、保存，上滑取消。收到「已记住」后可直接修改原文。

- **访客**使用合成日记，改动只留在当前会话。语音转写需要联网。非体验成员可以使用独立的 [H5 合成演示](apps/interview/index.html)。
- **个人日记**从「记忆 → 私人空间」微信登录，按账号保存到云端。教练根据训练记录和时间冲突提出七天内的调整，支持预览、接受和撤回。
- **个人 AI** 默认关闭，仅限已获授权的空间。DeepSeek 接收脱敏候选菜单或周训练天数。语音由独立的中文识别服务处理。

本次本地回归通过 11 项 Node 测试和 5 项 Python 测试。模拟器用公开样本完成云端转写和保存。当时尚未验证真机采集，后续结果见上方 V4.1.0。云端移植范围、一次真实模型调用和已知限制详见 [阶段验收报告](docs/v4_0/acceptance.md)。

[原生小程序与构建步骤](tools/wechat/README.md) · [云端架构与数据库迁移](docs/v4_0/architecture.md) · [开发日志](docs/development-log.md)

以下为历史版本记录。V3.6 的本地功能与评测指标仅对应当时的实现。

## V3.6 阶段存档 · 个人 AI 盲测与训练记录一致性

「记一笔」可以区分补组与额外训练。额外训练保留在成长统计中，不会替原计划凑够组数。两台设备同时修改训练时，新版客户端会提示冲突并重新读取记录。教练拿不准调期时，会先问可用日期和时长。

**存档版本 `v3.6.0`，本地验证，个人外部调用默认关闭。** 两轮共 120 次真实 DeepSeek 调用，只使用合成脱敏菜单。每轮 36 个场景，其中 24 个另测一次候选倒序。两轮使用不同题目，命中率按请求计算。

| 策略判断 | 首轮 | 更新提示词后复测 |
|---|---:|---:|
| 模拟服务端筛选后的菜单 | 23/36（63.9%） | 36/36（100%） |
| 混入超时选项的压力题 | 11/24（45.8%） | 10/24（41.7%） |
| 其中无解题判断正确 | 1/8 | 0/8 |

复测的 36 次筛选后请求覆盖 24 个不同场景。模型仍会在无解时选择调期或精简，因此服务端继续核对时间、权限和写入版本。真实用户长期执行效果、双设备弱网恢复和生产部署尚待验证。

[验收报告、费用与限制](docs/v3_6/acceptance.md) · [盲测样本与结果](experiments/v3_6) · [数据一致性专项](backend/tests/evolve/test_reliability36.py)

## V3.5 阶段存档 · 个人 AI 调期与逐组反馈

**本地验证版，个人外部调用默认关闭。** 在「今日计划 → 计划变化记录」中，可以看到有几组同时达到目标重量和次数。记录不全时，教练会标出缺少的证据。更正重量或次数后，即使组数没变，系统也会重新核对并更新后续调期偏好。

个人 AI 已接入七日规划。原话和实际训练数据由项目服务端处理。本人授权后，外部模型只根据候选类型、相对日期和时长等脱敏信息参与选择。外部调用与自动调整分别授权，三天及以上的联动重排仍需本人确认。

| 验证范围 | 本次结果 |
|---|---|
| [逐组核对](experiments/v3_5/result.json) | 360/360 与穷举参考答案一致。旧规则只看组数，会把其中 202 例误判为完成 |
| [个人规划边界](experiments/v3_5/evaluate.py) | 96/96 符合预期。使用预设响应，验证互换、精简、待确认和不执行四种路径 |
| [历史模型响应回放](experiments/v3_4/final) | 12 条 V3.4 真实 DeepSeek 响应中，11 条进入预期路径，另 1 条被拦截。本版未新增付费请求 |

**尚待验证**　新脱敏菜单的真实模型表现、长期执行效果、同日额外训练归属、跨设备弱网恢复、微信真机和云端运行。

[**V3.5 验收报告与待办**](docs/v3_5/acceptance.md) · [冻结样本与复核脚本](experiments/v3_5) · [个人授权](docs/product/p0.md) · [调期规则](docs/autoplan.md) · [本地启动](docs/getting-started.md#showcase)

## V3.4 阶段存档 · 时间不够，先看看能不能换一天

**本地验证版，尚未开放云端服务。** 当几天的训练时间一起缩短，Evolve 可以在未来七天内调换整节训练。明确要求不减组、又不能调期时，如果找不到可行安排，教练会先追问。涉及三天及以上的联动重排仍需本人确认。

| 本轮验证 | 结果 |
|---|---|
| [真实 DeepSeek 对照](docs/v3_4/planning.md) | 64 道合成题，128 次真实请求。最终 12 道新题中，模型直接选方案命中 7 道，模型判断意图、服务端排程命中 11 道。剩余 1 次错误减组被拦截，按失败计 |
| [多日重排](experiments/v3_4/long_week.py) | 181 组多动作计划中，53 组存在保留全部训练的解，全部找到改动日期最少、同等条件下总位移最小的安排 |
| [近期行为学习](experiments/v3_4/learning.py) | 回放 512 种四周记录，18 种新近偏好获得优先，20 种陈旧或逆转的偏好退出。缺失记录不算失败 |

新意图判别仅在合成测试集成中验证。个人 AI 仍使用原有脱敏菜单。真实用户的长期执行效果、多设备数据一致性、微信真机和云端运行仍待验证。

[**V3.4 验收报告与待办**](docs/v3_4/acceptance.md) · [三轮实测与复现步骤](docs/v3_4/planning.md) · [实验记录](experiments/v3_4) · [自动调整权限](docs/autoplan.md) · [本地启动](docs/getting-started.md#showcase)

## V3.3 阶段存档 · 七日规划与执行反馈

**本地验证版，尚未开放云端服务。** 当几天的训练时间一起缩短，Evolve 会先尝试调换训练日，尽量保留整节训练。时间不确定时先追问。涉及三天及以上的联动重排需本人确认。

同样可行的延期或互换方案，会参考近四周本人确认调期后实际记录的动作和组数。明确指定的可用日期优先，缺少记录不算失败。关闭学习后不再使用这项偏好。

| 验证 | 实测结果 |
|---|---|
| [七日规划](docs/v3_3/planning.md) | 同一批 60 道合成题，V3.2 首选命中 23 道，V3.3 首轮命中 59 道。时间字段与方案同时命中 58 道。修复错题后回归 60/60 |
| [执行反馈](docs/v3_3/feedback.md) | 512 种四周记录组合中，74 种改变首选日期。真实用户的完成率变化尚未测量 |
| [DeepSeek 真实调用](docs/v3_3/feedback.md) | 两次请求均使用合成输入。第一批格式无效，第二批命中 8/12，四道需要调期的题都选了减组。服务端继续控制写入 |

[**V3.3 验收报告与未解决问题**](docs/v3_3/acceptance.md) · [实验数据与脚本](experiments/v3_3) · [自动调整权限](docs/autoplan.md) · [本地启动](docs/getting-started.md#showcase)

## V3.2 阶段存档

**当前适合本地合成数据试用，尚未开放云端服务。** 同一天再次记录相同动作时，Evolve 会让你核对已有组数，选择追加、更正、另一次训练或取消。自动调整也会检查未来七天其他可编辑训练日的时间限制。

| 验证范围 | 结果 | 对产品的影响 |
|---|---|---|
| [DeepSeek 真实调用](docs/v3_2/02_agent_optimization.md) | 38 次 API 请求，全部使用合成数据。30 次单轮请求中 29 次返回合法编号或保持指令。另 8 次请求用于 4 道双轮题，工具参数 4/4 正确，最终决策 2/4 正确 | 模型可以参与比较方案，服务端继续校验候选、权限和计划版本 |
| [本地规划回放](docs/v3_2/03_planning_evaluation.md) | 102 题中留出 68 题，原排序命中 57 题，新排序命中 55 题，均低于 85% 目标 | 保留原首选顺序，新排序在疲劳且限时的场景中更容易建议延期 |
| [跨入口核对](docs/v3_2/04_training_data_consistency.md) | 后端相关测试 171 项、前端测试 372 项通过。H5 验证卧推从 60 kg 更正到 65 kg 后仅保留三组 | 真实多设备并发和断网恢复仍需验证 |

**尚未解决的上线问题**包括微信登录与录音真机验收、Docker 容器实际启动与重启恢复、独立云数据库权限和费用。小样本规划结果不能代表真实用户的长期使用效果。

[验收报告与待办](docs/v3_2/08_acceptance_report.md) · [历史错误分析](docs/v3_2/01_planning_error_analysis.md) · [原始实验记录](experiments/v3_2/results) · [微信初验](docs/v3_2/05_wechat_device_test.md) · [云端评估](docs/v3_2/06_cloudbase_feasibility.md) · [部署与回退](docs/v3_2/07_deployment_runbook.md)

## 历史版本与功能说明

**V3.1 阶段存档 · 从记录到调期**　[阶段技术记录与验收结果](docs/product/adaptive-checkpoint.md) · [本地启动](docs/getting-started.md#showcase)

打开本机演示会直接进入首页。想看教练怎样从反复错过的训练中发现规律，可以点左上角 Evolve，选择「切换模拟账号 → 连续三周加班」。切换会创建新的合成身份。

**让计划跟着近况走**　说一句「后天只有 10 分钟」，确认记录后，教练会结合已有记忆和训练安排，尝试精简后天的训练。打开对应日期就能查看原因、原安排和撤销入口。调整只影响未来 7 天，总计划保持不变。

[产品审视报告与验收步骤](docs/product/journey-review.md) · [自动调整规则](docs/autoplan.md) · [规划优化与复测](docs/planning_revision.md) · [本地运行](docs/getting-started.md#showcase)

### 同一天总因加班没练，教练会怎么做？

[本机体验连续三周加班](http://127.0.0.1:18130/try?profile=rhythm) 后打开「今日计划」。教练会列出三次记录的日期，建议把这次训练移到合适的空档。你可以确认、跳过，或在「临时修改」里撤销。到了下周，教练会根据实际做过的动作和组数重新比较空档。没有记录时暂不判断效果。

这项建议由本地规则生成，仅影响单次训练，需要本人确认。使用合成演示链接会创建新的模拟账号。详见[调期依据与学习边界](docs/product/rhythm.md)。

### 我一般周几练？

直接问教练，或在「成长」里查看。过去四个完整周，同一个星期几至少有三周练过才会显示。同一天练两次只计一天。统计在本地完成，不会自动改计划。关闭行为学习后停止推断，重新开启后从下一个完整日开始积累。

昨天说累了，今天可以在「今日计划」里说说近况。已经记录疲劳、恢复或完成训练后，教练会停止当天的追问。

### 从今日计划开始训练

「开始训练」会带入当天确认后的动作、组数、次数和休息时间。离开页面后，可以从今日计划继续逐组记录。已经练完也可以直接选择「已练完，快捷记录」。

教练会核对实际记录的动作和组数。撤销自动调整后，同一份计划下的同类调整暂停自动执行 7 天，可提前恢复。详见[训练记录和反馈规则](docs/product/execution.md)。

### P0 · 个人 AI 与记录恢复

[授权范围、配置和验收结果](docs/product/p0.md) · [合成场景原始结果](experiments/p0)

「教练 → 外部 AI 与隐私」提供独立授权和撤回入口。个人外部调用默认关闭。服务端开放且本人授权后，DeepSeek 可根据结构化时长和候选方案参与短期规划，或在用户请求时选择周复盘重点。普通聊天、录音和记忆原文不通过这个接口发送。自动调整仍由「今日计划」单独控制。

文字输入可以保留为本机草稿。保存中断后，从首页进入「继续草稿」，先查原请求状态再决定是否重试。切换账号会清空本机草稿。

### 记录、计划和记忆管理

- **第一次使用**　没有计划也能直接记录或自由训练。从 Evolve 创建首份计划，选择「仅保存计划」即可回到首页。
- **记录后查看计划**　普通随记留在原页面，涉及日程的反馈会定位到相关日期。短期计划读取失败时会提示重试。
- **控制自动调整**　在「今日计划」里按账号开启或关闭，也可以在预览时只关闭本次。新的限时记录不会顺带批准之前待确认的精简建议。
- **找回旧记忆**　在「记忆」里用原文关键词搜索，按需包含过期记录。找到后可纠正或删除。

V3.1 阶段验收中，后端回归 162 项通过，补充后的调期专项 12 项通过，两组有重叠。前端 372 项通过，H5 和微信小程序构建成功。浏览器验收使用本机合成账号，微信真机和真实用户长期效果仍待验证。

### V3.1 存档与商业模型实测

当前体验默认使用本地规划，外部调用关闭。下表仅统计 v3.1.0 存档实验，后续复测另见[规划优化记录](docs/planning_revision.md)。

[页面验收](docs/v3_1/07_product_acceptance.md) · [多日规划](docs/v3_1/03_planning_agent.md) · [独立评测](docs/v3_1/04_dynamic_planning_evaluation.md) · [DeepSeek 接入状态](docs/v3_1/01_commercial_model_selection.md)

通过 CloseAI Asia 发起 202 次真实推理请求，全部使用合成数据。两个 DeepSeek Flash 版本各测相同的 20 题。

| 版本 | 事件提取 F1 | 工具调用成功 | 时间字段匹配 | 中位耗时 |
|---|---:|---:|---:|---:|
| 1214 | 55.7% | 20/20 | 18/20 | 6.11 秒 |
| 1017 | 69.0% | 19/20 | 14/20 | 6.80 秒 |

在另外 10 个规划场景中，1214 直接选择动作与日期命中 3 个，从本地候选中选择命中 2 个。后者有 5 个输出未通过解析或校验。存档版本保留服务端约束检查和用户逐次确认。小样本结果仅供开发参考。

[原始实验汇总](experiments/v3_1/results/commercial.json) · [费用与延迟](docs/v3_1/06_cost_and_latency.md) · [错误分析](docs/v3_1/05_badcase_iterations.md)

**V3.0 · 今天的反馈，明天的安排**　说一句「明天要加班，只有 20 分钟」，查看精简前后的动作和时间。接受后只调整当天，也可以撤销。长期总计划另行确认。

[本机体验](docs/v3/01_product_definition.md) · [七天回放](docs/v3/week.html) · [计划引擎](docs/v3/05_adaptive_planning.md) · [架构](docs/v3/06_agent_architecture.md) · [个人试用](docs/v3/09_personal_trial.md) · [验收与限制](docs/v3/07_evaluation_results.md)

本地规则版本在 192 个冻结合成决策点通过 176 个。该历史版本仅做过模拟验证。[模型选型](docs/v3/02_model_selection.md) · [原始记录](experiments/v3/results/)

**V2.1 · 由你确认的行为偏好**　如果最近几次训练都在晚上，教练会先问你是否喜欢晚练。采纳后，下一练建议才会优先考虑晚上。之后告诉它「我现在喜欢早上练」，新偏好就会优先。

[阶段验收](docs/v2_1/06_final_evaluation.md) · [行为学习](docs/v2_1/03_behavior_learning_design.md) · [模型选型](docs/v2_1/02_llm_model_selection.md) · [实验数据](experiments/v2_1/results/)

<p align="center">
  <a href="docs/screenshots/home.png"><img src="docs/screenshots/home.png" width="30%" alt="Evolve 首页，画作上的语音记一笔、今日计划和总计划"></a>
  <a href="docs/screenshots/capture.png"><img src="docs/screenshots/capture.png" width="30%" alt="确认前分开核对卧推、末组感受和前一晚的睡眠"></a>
  <a href="docs/screenshots/coach.png"><img src="docs/screenshots/coach.png" width="30%" alt="教练比较两次卧推，展开后可核对日期和组次"></a>
</p>

<p align="center">语音或文字记录　·　确认后保存　·　带着历史问教练</p>

<p align="center">
  <a href="docs/getting-started.md">本地运行</a>　·　
  <a href="miniapp/src/evolve">移动端</a>　·　
  <a href="backend/app/evolve">记忆与教练</a>　·　
  <a href="docs/development-log.md">开发记录</a>
</p>

上图来自正式客户端的 H5 构建，使用本地模拟账号和示例数据。该阶段在本地开发和验证，微信真机体验与长期效果仍待验证。

## 练得少了，教练会怎么回应？

假如你计划每周练五天，过去四周只练了 3、4、3、3 天。Evolve 会展示平均每周 3.25 天，按当前目标完成了 65%。它会问你要不要改成每周三练。你可以重新挑训练日，查看将移除的动作，也可以维持原计划。下次复盘会区分接受建议和实际执行。

<p align="center">
  <img src="docs/screenshots/weekly.png" width="30%" alt="完整四周复盘和下一周提案">
  <img src="docs/screenshots/about.png" width="30%" alt="可核对的个人记忆、版本和待确认的发现">
  <img src="docs/screenshots/timeline.png" width="30%" alt="成长时间线和教练观察">
</p>

[三分钟体验脚本](docs/product/README.md) · [正式 H5 的四套合成身份](docs/getting-started.md#showcase) · [长期记忆架构](docs/architecture/README.md) · [项目案例与面试素材](docs/portfolio/README.md)

## V2.1 阶段记录

在「每周复盘」或记忆页的「教练对我的了解」里打开「从行为中学习」，可以查看支持与反向证据，采纳、拒绝、纠正或关闭学习。教练区分建议已展示、主动确认、采纳和实际完成。计划变更仍需单独确认。

### 和 V2.0 相比，有哪些变化？

| 同一批合成数据上的评测 | V2.0 | V2.1 |
|---|---:|---:|
| [独立测试严格通过](docs/v2_1/01_generalization_benchmark.md) | 108/180 | **129/180** |
| 事实级 F1（规则估计） | 62.20% | 69.97% |
| 无关引用或输出率 | 15.56% | 8.33% |
| [旧题中时间和地点回答完全相同](experiments/v2_1/results/legacy_audit.json) | 18/18 组 | 0/18 组 |
| 旧题按原标准回归 | 342/342 | 342/342 |

新题共 360 道，开发集和独立测试集各 180 道。两套评测的题型和评分标准不同，结果仅适用于合成数据。[决策类仍有 20 题未通过](docs/v2_1/05_badcase_iterations.md)，其中 10 题没有直接回答计划周频，另外 10 题的建议或澄清与评分要求的回答类型不符。

- **模型选型**　比较两种本地量化模型、三种配置和六条架构路径后，保留规则、数据库查询与受控工具。商业模型仅做调研。
- **个性化验证**　[七组离线消融](docs/v2_1/04_personalization_ablation.md)覆盖 60 名模拟用户。[8 个合成账号的服务回放](experiments/v2_1/results/product.json)验证了确认前、采纳后和明确更正后的建议变化。真实用户效果尚待验证。
- **本地验收**　后端 Evolve 测试 60 项、前端测试 366 项均通过。TypeScript 检查与 H5 构建通过，构建仍有两条体积警告。使用 Python 3 在仓库根目录运行 `python experiments/v2_1/verify.py` 可离线核对冻结数据、回放结果和报告链接。

### V2.0 历史基线

- 在 24 个合成用户、1,241 次交互中按身份留出 18 人。冻结测试的 342 道问题中，[基线](experiments/results/baseline_test.json)通过 216 道，[V2](experiments/results/final_test.json)通过 342 道。这些问题共享 19 类模板，尚不能说明真实人群的准确率。
- [小模型生成对照](experiments/results/ablation_test.json)里表现最佳的两组只答对 21/126。正式版的私人教练用本地语音识别、结构化数据、可选向量检索和受控工具给出回答。具体数字和计划执行都要有可核对的依据。
- [审计](docs/research/audit.md) · [技术选型](docs/research/selection.md) · [评测与失败案例](docs/evaluation/README.md) · [复现](experiments/README.md) · [本地 Docker 部署包](deploy/evolve-coach/README.md)

## 一次记录，之后可以怎样用

> 今天卧推 60 公斤，做了 4 组，每组 8 次，最后一组特别吃力，昨天也没睡好。

**练完时**，点「记一笔」说出这句话。Evolve 会把卧推、末组感受和昨晚的睡眠分开，标出日期、有效期和可能被替换的内容。看一眼再确认，听错了可以改。只想说说心情，也能选「只作随记」。

**过几天**，问「上次卧推怎么样？」教练会从已完成的训练里查找记录，比较两次训练的变化。展开依据能看到具体日期和组次，还可以接着问「再上一次呢？」

**下次训练前**，打开「今日计划」或问[「下一练怎么安排？」](docs/screenshots/advice.png)教练会参考当前计划、近期状态和上次调整的结果。满足条件时可以预览少做一组的建议。你可以保留原计划，确认调整后才会生成新版本。

### 哪些事值得一直记住

- 「我喜欢晚上训练」可以作为长期偏好。「今天不想练腿」只表达当下的意愿。感受和睡眠等短期状态有自己的有效期。
- 在[记忆列表](docs/screenshots/memory.png)里可以查找、纠正或删除。关联的补记训练和体重会同步更新，已经批准的计划不会自动撤回。
- 可以从教练页进入完整 Agent 和会话历史。要逐组记录、查看饮食或编辑档案，点首页左上角的 Evolve。

<details>
<summary>看看今日计划、总计划和声音选择</summary>

<p align="center">
  <img src="docs/design/today.png" width="30%" alt="今日计划设计预览">
  <img src="docs/design/plan.png" width="30%" alt="总计划设计预览">
  <img src="docs/design/sound.png" width="30%" alt="音乐与自然声设计预览">
</p>

这里展示的是[独立交互预览](preview)，与上方正式客户端分开维护。首页可轮换九幅画。背景音乐从《晚霞》开始，每首播放 5 分钟，依次切换到《听海》《清泉流水》《风吹麦浪》《夏夜》，再回到《晚霞》。暂停和录音不计时。点右上角的音乐按钮可以选曲、暂停或切换单曲循环。浏览器限制自动播放时，可在音乐页点「播放」。

</details>

## 在本地运行

微信体验版请按 [V4 构建说明](tools/wechat/README.md#重建) 操作。下列步骤用于原有本地服务和 Taro 客户端。

先按[本地运行指南](docs/getting-started.md)准备 PostgreSQL、Python 环境和可选的本地语音模型。以下入口使用不同的身份和数据库。

| 想做什么 | 从哪里开始 |
| --- | --- |
| 体验复盘、提案与记忆 | [正式 H5](docs/getting-started.md#showcase)使用专用合成数据库，可切换四种身份，包括没有计划和历史记录的新账号 |
| 试一遍原版记录与提问 | [本机演示](docs/getting-started.md#demo)使用专用演示库和同一个模拟账号，请只填示例数据 |
| 开发微信小程序或 H5 | [正式客户端](docs/getting-started.md#client)连接需要登录的 FastAPI 服务 |
| 验证修改 | [回归测试](docs/getting-started.md#tests)使用可清空的测试库 |

## 从哪读代码

V4 从 [微信首页](apps/wechat/home.js)、[日记服务](services/coach/index.js)、[规划逻辑](services/coach/worker.py) 和 [语音服务](services/speech/index.js) 读起。

| 模块 | 入口 |
| --- | --- |
| 移动端 | [首页](miniapp/src/evolve/home) · [记一笔](miniapp/src/evolve/capture) · [教练](miniapp/src/evolve/coach) · [计划](miniapp/src/evolve/plans) · [成长](miniapp/src/evolve/growth) · [记忆](miniapp/src/evolve/memory) |
| 输入与记忆 | [API](backend/app/evolve/api.py) · [本地推理](backend/app/evolve/inference.py) · [信息提取](backend/app/evolve/extraction.py) · [记忆写入](backend/app/evolve/memory.py) · [召回](backend/app/evolve/recall.py) |
| 个性化教练 | [Agent 接入](backend/app/evolve/agent.py) · [教练问答](backend/app/evolve/coach.py) · [历史对比](backend/app/evolve/history.py) · [训练反馈](backend/app/evolve/feedback.py) · [建议](backend/app/evolve/planning.py) · [计划提案](backend/app/evolve/proposals.py) |
| 运行资源与验证 | [画作和音频](backend/app/evolve/media) · [后端测试](backend/tests/evolve) · [客户端测试](miniapp/tests/evolve.test.mjs) · [打包检查](backend/tests/test_release_contract.py) |

## 项目来源

Evolve 基于 [RepLoop 的 7d2315c 版本](https://github.com/ZeHleven/RepLoop/tree/7d2315ca6f3ee61b0ab7204d1c37d697abafc372) 二次开发，沿用账号与权限、训练和饮食数据、Agent 工具及计划执行机制。Evolve 新增的主要部分是以语音记录为中心的首页、带时间范围的个人记忆、可追溯的教练问答和后续训练反馈。

保留原作者 ZeHleven 的 [MIT 许可证](LICENSE)。[上游开发资料](docs/upstream) · [第三方声明](miniapp/THIRD-PARTY-NOTICES.md) · [画作、音频和模型来源](docs/development-log.md) · [安全说明](SECURITY.md)
