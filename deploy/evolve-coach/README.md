## V3.2 增量包

当前构建脚本生成 evolve-coach-3.2.0.tar。请按[运行与回退](../../docs/v3_2/07_deployment_runbook.md)在独立项目名下运行，新版校验器默认只验镜像。下文保留旧版本历史说明。

# evolve-coach 独立部署包

本次交付为本地 Linux amd64 镜像归档和源码包，未发布。Windows 开发机无可用 Docker 守护进程。归档已做内容校验，尚待实际 docker load、容器启动、容器重启及 CloudBase 联调。[文件大小、校验值及 Git 版本](../../experiments/results/artifacts.json)对应本机交付物，二进制包不提交 Git。

## 在仓库根目录重建

```powershell
python deploy/evolve-coach/build.py
.\scripts\package_cloudbase_backend.ps1 -Version 2.0.0
```

Python 3.13、Git、curl 与 pip 即可完成免守护进程组装。[基础镜像](base.py)从官方 Python 镜像的公开镜像站读取固定的 [amd64 manifest](base-digest.txt)，逐层校验压缩摘要和解压摘要。[构建器](build.py)安装锁定哈希的 Linux wheels，加入白名单应用、迁移、动作与食物初始化脚本，写出同时含 Docker manifest 与 OCI index 的 tar。`.venv/evolve-image` 用于已下载依赖的本地缓存。非特权 UID 10001，默认单 worker，监听 PORT。没有打包本机配置、用户记录、实验模型、测试音频及 /try 入口。依赖中的示例权重与测试目录也已排除。

有 Docker 引擎也可以从 [Dockerfile](../../backend/Dockerfile) 独立执行 `docker build --platform linux/amd64 -t evolve-coach:2.0.0 backend`。该路径由 pip 按 requirements 解析，镜像摘要可能与本地组装包不同。源码部署包在 `deploy/cloudbase/evolve-backend-2.0.0.zip`，与小程序同时从干净的 b7065ac 构建。H5、微信和源码包均生成后运行 `python deploy/evolve-coach/verify.py`，校验三个 ZIP 的 CRC、版本、镜像五层以及镜像内业务文件与当前源码的一致性。

## 独立本地环境

以下为有 Docker Engine 的机器准备。使用专用目录中的 CPU 模型，`zh.onnx`、`tokenizer.json` 以及 `sherpa-onnx-paraformer-zh-small-2024-03-09/{model.int8.onnx,tokens.txt}` 合计约 106.35 MB。可先用 [下载脚本](../../scripts/fetch_evolve_models.py)获取。模型目录仅只读挂载。建议只放推理所需文件。单独、安全地保存新分配的随机数据库密码和 JWT 密钥，重复启动同一个数据卷时保持不变。

```powershell
Set-Location deploy/evolve-coach
docker load -i evolve-coach-2.0.0.tar
$env:EVOLVE_DB_PASSWORD = python -c "import secrets; print(secrets.token_hex(24))"
$env:EVOLVE_SECRET = python -c "import secrets; print(secrets.token_hex(32))"
docker compose up -d
docker compose exec evolve-coach python -m alembic current
docker compose exec evolve-coach python scripts/seed_exercises.py
docker compose exec evolve-coach python scripts/seed_foods.py
Invoke-RestMethod http://127.0.0.1:8000/health
```

[Compose](compose.yml)使用独立项目、单独的 pgvector/pgvector:pg16 数据库、私有网络和命名卷。只在回环地址开放 API。迁移 0002 创建 vector，当前 head 为 0035。先授权数据库扩展和迁移权限。平台持久性验收应在隔离账号确认一条训练、保存周报摘要、重启 API 与数据库后再次读取并核对。不删除数据卷。[本地跨进程实测](../../experiments/results/restart.json)使用两个全新的 FastAPI TestClient 进程和同一个独立 PostgreSQL 库，包含导入、请求与退出耗时，不能代表容器冷启动。

如果一次性导入数千条历史记忆，导入事务结束后由目标库维护者对专用表执行 `ANALYZE agent_memories`，随后核对执行计划和延迟。见[导入实验](../../docs/evaluation/README.md)。不需要把维护语句加入每笔写入。

## CloudBase 约束与成本

- 保留独立名称 `evolve-coach`、独立数据库与角色、独立密钥和模型目录。没有读取或更改 Insight Copilot 的配置。托管环境需要先核实独立数据库的 pgvector、私网连通性、持久化和模型挂载条件。不能将数据文件放在实例临时文件系统。多实例部署由单一迁移任务先升级，服务实例关闭启动迁移。
- 单进程 CPU 推理。实测应用进程峰值约 440–442 MiB，另需预留框架、数据库和并发余量。初步容量假设为 1–2 vCPU、1–2 GiB 的单应用实例和独立数据库，实际能否选用以目标平台为准。并发压测仅覆盖召回，未测并发语音服务。语音单进程串行，忙时返回 429。
- 本轮新增支出 0 元。实际费用应按实例 CPU 时间、内存时间、数据库、持久化、请求和出网逐项核算，未取得该账号配额与报价，未假设常驻免费。参考腾讯 [计费说明](https://docs.cloudbase.net/run/faq/fee)、[运行限制](https://docs.cloudbase.net/run/limitation)及 [CPU 分配](https://docs.cloudbase.net/run/deploy/configuring/resources/cpu-limits)。通用在线模型和微信登录密钥尚未配置。
- 正式上线前另行复核生产密钥、服务域名、HTTPS、数据库备份恢复、模型许可、第三方依赖漏洞与真人设备体验。[上游部署兼容说明](../cloudbase/README.md)保留旧队列协议与回退风险。
