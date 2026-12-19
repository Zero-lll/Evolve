# V3.2 运行与回退

## 本机构建

从仓库根目录在现有虚拟环境依次运行以下命令。依赖来自原有锁文件与固定摘要的 Linux/amd64 基础层。旧版 2.0.0 归档保留。

```powershell
python deploy/evolve-coach/build.py
python deploy/evolve-coach/verify.py
docker load -i deploy/evolve-coach/evolve-coach-3.2.0.tar
docker compose -p evolve32local -f deploy/evolve-coach/compose.yml up -d
```

先从 [变量模板](../../deploy/evolve-coach/env.v32.example)在进程里配置独立高熵 EVOLVE_DB_PASSWORD（限字母数字）、EVOLVE_SECRET、只读 EVOLVE_MODELS_DIR。仅使用隔离本地库。Compose 默认启动时迁移，生产需在副本先单独执行 alembic upgrade head 并禁用自动迁移。旧卷不要混用。Docker 不可用时不得标记健康检查通过。

本机设置 COMPOSE_PROJECT_NAME=evolve32local 后运行 python deploy/evolve-coach/smoke32.py，验证 /health、/ready、数据库、向量、模型加载、四并发、docker stats、重启及私有卷哨兵。脚本只应作用于本地新建的演练环境。不要执行 down -v。卷验证不等于费用账本已获得跨实例一致性。无有效专用配置、同一份历史账本及单写者锁时，保持模型关闭。

[镜像回执](../../experiments/v3_2/deployment_benchmark/image.json)检查各层 SHA-256、非 root 用户、应用层文件与源码一致性和常见密钥特征。certifi 公共 CA 包单独核验，无私钥标记。模型通过受控只读挂载提供。禁止上传 .venv、模型、数据卷、录音和归档到公开仓库。

## 四种运行边界

- 本地合成实验只用独立演示库，商业请求只走原审批账本，禁止真实输入。
- 云端隔离测试使用独立 evolve-coach、独立测试库和凭证、私有入口、合成身份。关闭公开访问及所有外部推理。
- 私人微信试用需本人扫码、绑定测试 AppID、核准请求域名或云环境关联、服务端配置微信凭证和账号白名单。先验证本地规则，在数据处理条件与传输授权落实前不开放商业模型。
- 公开作品集仅展示合成回放，不接入真实账号、私有数据库和 CloseAI。不得向中国境内公众转供 CloseAI。

## 迁移与回退

授权后先导出加密的 pg_dump 自定义格式备份，恢复到新库，核对 vector、Alembic 版本、数据行数、用户隔离和抽样统计。创建专用最小权限角色、独立 JWT 密钥、日志目录及脱敏告警，设置最大实例数和消费告警。逐项核对 401/409、5xx、连接池、冷启动、内存和重复请求。失败先停 Evolve 写入，回切上个验证过的 Evolve 镜像与一致的数据库快照。禁止对原应用执行上述操作，禁止盲目降级数据库或重置预算。
