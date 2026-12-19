# V3.2 验收记录

本地分支 evolve/v3.2 从 ce235f4 分出。v3.1-adaptive-checkpoint 保留。当前可做本地合成试用，暂不放行真实云端长期试用。

| 范围 | 通过或实测 | 未闭合 |
|---|---|---|
| [历史归因](01_planning_error_analysis.md) | 54 个存档决策，按旧口径分析 42 个错误 | 缺失原文未恢复，因果归类有不确定性 |
| [商业模型](02_agent_optimization.md) | 38 次真实请求，全部合成输入。单轮 29/30 格式可用，低于目标 98%。只读工具参数 4/4，最终 2/4 | 预算限制，仅小菜单对照，不能推断线上准确率 |
| [本地挑战](03_planning_evaluation.md) | 102 题中留出 68，时间字段 35/36，保持题无多余修改 0/32 | 原本地首选 57/68，未达到 85%。新排序更差，未替换原首选。部分指标缺标注 |
| [训练记录](04_training_data_consistency.md) | 后端 tests/evolve、test_release_contract.py、test_workout_router.py 合计 171 项通过，917 条警告。H5 合成身份先记卧推 60 kg 三组，再录 65 kg 三组，出现四种处理选项。选择替换后仅显示 65 kg 三组 | 未做真实多手机弱网或生产历史修复 |
| [微信](05_wechat_device_test.md) | TypeScript 通过，Node 372 项通过，H5 及微信编译成功。H5 两项体积警告 | 未安装微信开发者工具，模拟器、本人扫码、真机均未通过验收 |
| [镜像和迁移](07_deployment_runbook.md) | 567685120 字节 Linux/amd64 镜像，211 个应用文件核对一致。新建本机隔离库从空库迁移到 0035，pgvector 0.8.6 正交向量距离 1 | 本机无 Docker CLI、引擎管道或可用 WSL 发行版。容器启动、CPU、内存、容器并发、重启和账本恢复均未验证 |
| [CloudBase](06_cloudbase_feasibility.md) | 只读核对当前环境、资源点、服务及共享 PG。实际当前库没有安装 vector | 额度与第二服务实际创建权限、持久挂载、独立连接、备份恢复、微信关联和费用仍需确认 |

[宿主机样本](../../experiments/v3_2/deployment_benchmark/host.json)是在 Windows 回环预览服务上，四并发各 24 次。健康与就绪均 24/24，延迟 P50/P95 各为 6.47/46.18 和 11.985/221.94 ms。独立进程加载 BGE 并编码 512 维耗时 532 ms，语音识别器加载 2656 ms，未测真人语音准确率。该脚本另读本地开发库版本 0034，未原地升级。空库迁移使用单独的 evolve_v32_smoke。不可把宿主测量当作容器性能。

## 复核及回滚

运行 compare.py 不加实时参数只读取存档，score.py 检查冻结摘要。后端须使用独立 PostgreSQL 测试库，不能指向真实库。前端运行 tsc --noEmit、node --test tests/*.test.mjs、Taro H5 及 scripts/build-weapp.mjs。初次构建发现重复变量名，修复后又发现空 resolution 字段改变旧请求契约，已改为仅明确核对时发送并重新验证。旧镜像、旧实验和原标签均保留。本阶段未部署或购买资源，未推送 GitHub。

见[求职表述](09_resume_material.md)。
