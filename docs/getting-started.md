# 在本地运行 Evolve

V4.1.0 微信云端体验版请看[原生客户端构建说明](../deploy/phone/README.md)。本页介绍本地后端和 Taro 客户端。

[返回项目首页](../README.md) · [小程序配置](../miniapp/README.md) · [开发与验证记录](development-log.md)

先体验 V2 的周报、记忆和建议，用[正式 H5 合成账号](#showcase)。原[独立演示](#demo)保留用于视觉对照。常规登录见[正式客户端](#client)。三种入口各自使用独立的数据库。

## 第一次准备环境

下面的命令从仓库根目录开始，使用 Windows PowerShell、Python 3.13 和带 pgvector 的 PostgreSQL 16。客户端开发还需要 Node.js 和 pnpm，本文使用 Node.js 24 和 pnpm 11.19.0。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
```

可以先试文字记录。要使用普通话转写和语义检索，在根目录执行以下命令。下载脚本会校验模型文件，默认放在 `.venv/models`。语音和向量推理运行在后端机器上，缺少模型时不会自动转到在线服务。

```powershell
python -m pip install -r backend/requirements-evolve.txt
python scripts/fetch_evolve_models.py
$env:EVOLVE_MODELS = (Resolve-Path .venv/models).Path
```

在本机 PostgreSQL 中新建要使用的空库，在该库中执行 `CREATE EXTENSION IF NOT EXISTS vector;`。为应用账号授予建表和迁移权限。数据库名按用途分开。

| 用途 | 数据库 | 身份 |
| --- | --- | --- |
| V2 正式 H5 演示 | `evolve_showcase` | 每次选场景新建一个模拟身份 |
| 交互演示 | `evolve_demo` | 自动创建并复用一个模拟身份 |
| 客户端开发 | `evolve_dev` | 微信登录或已有邮箱账号 |
| 自动化测试 | `evolve_test` | 仅供测试，表内数据会被清空 |

在当前终端设置连接并初始化。把连接串中的 `USER` 和 `PASSWORD` 换成本机数据库账号和密码。体验 V2 时先将示例中的库名 `evolve_demo` 改为 `evolve_showcase`。使用客户端时，把库名换为 `evolve_dev`，在该库上单独执行一次。不要提交本地凭据。

```powershell
$env:DATABASE_URL = 'postgresql+asyncpg://USER:PASSWORD@127.0.0.1:5432/evolve_demo'
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
$env:EVOLVE_PLAN_PROPOSALS = 'true'
Set-Location backend
python -m alembic upgrade head
python scripts/seed_exercises.py
python scripts/seed_foods.py
```

后续后端命令在 `backend` 中执行。切换终端后需要重新激活虚拟环境、设置环境变量。开发账号需要保持登录时，保留同一个本地 `SECRET_KEY`，重新生成会让旧令牌失效。也可以使用已忽略的 `backend/.env`。计划提案默认关闭，上面的开关用于试用确认流程。

<a id="showcase"></a>

## V2 正式 H5 演示

确保已在专用 `evolve_showcase` 库完成上面的迁移和两个 seed 脚本。运行时必须为 `127.0.0.1`，不要放到公网。下面从仓库根目录、同一虚拟环境开始。客户端依赖已安装可省略 install。

```powershell
Set-Location miniapp
pnpm install --frozen-lockfile
$env:TARO_APP_API_BASE_URL = 'http://127.0.0.1:18128/api/v1'
pnpm build:h5
if ($LASTEXITCODE) { throw 'H5 build failed' }
New-Item -ItemType Directory -Path ../.venv/showcase -Force | Out-Null
Copy-Item -Path 'dist/*' -Destination '../.venv/showcase' -Recurse -Force
Set-Location ..
.\scripts\showcase.ps1
```

如果已有 `deploy/evolve-coach/evolve-h5-2.0.0.zip`，可在根目录用 `Expand-Archive deploy/evolve-coach/evolve-h5-2.0.0.zip .venv/showcase -Force` 代替前端构建和复制，再运行 `.\scripts\showcase.ps1`。访问 [127.0.0.1:18128/try](http://127.0.0.1:18128/try)，直接进入带有四周合成训练记录的首页。重复打开 `/try` 会创建新的演示身份，继续当前体验请直接刷新首页。其他测试场景可在 `/try` 后追加 `?profile=early`（清晨训练）、`?profile=empty`（首次使用）或 `?profile=start`（只有一次记录）。重启服务后请重新打开 `/try`。转写依赖已校验的本地模型，浏览器需要允许麦克风权限。

演示开关为 `EVOLVE_SYNTHETIC=true`、`EVOLVE_ANALYTICS=true` 和 `EVOLVE_PLAN_PROPOSALS=true`。运营表只做本机合成验证。设置其他应用真实密钥的环境不要用于演示。正式服务和 Docker 不加载这个演示入口。

<a id="demo"></a>

## 独立演示

```powershell
python -m scripts.evolve_demo
```

打开 [127.0.0.1:18126](http://127.0.0.1:18126/)。服务会检查数据库主机是 `127.0.0.1` 且库名为 `evolve_demo`。所有浏览器共用一个模拟账号，刷新或重启后保留已确认的数据。仅限本机试用，请勿输入真实健康信息或对外转发端口。

1. 点「打字记录」，输入「今天卧推 60 公斤，做了 4 组，每组 8 次，最后一组特别吃力，昨天也没睡好」。
2. 核对动作、组数和两条短期状态，选择确认。进入「记忆」查看或纠正。
3. 问教练「上次卧推怎么样？」再问「再上一次呢？」。展开依据，核对日期。
4. 问「下一练怎么安排？」。有可执行建议时可预览差异，保留原计划或确认调整。

[演示页面](../preview)包含独立的 HTML、样式和脚本。`scripts/preview_local.py` 依赖原开发机已有的 `EvolveLocal16` 本地目录，其他机器请用上面的通用启动方式。

<a id="client"></a>

## 正式客户端

确认当前连接的是已迁移的 `evolve_dev`，然后启动有身份校验的 API。

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

在另一个终端从仓库根目录执行以下命令。

```powershell
Set-Location miniapp
pnpm install --frozen-lockfile
if (!(Test-Path project.config.json)) { Copy-Item project.config.example.json project.config.json }
$env:TARO_APP_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
pnpm typecheck
pnpm test:evolve
pnpm build:weapp
```

用微信开发者工具导入 `miniapp`。模板使用游客 AppID，微信登录需要自行配置测试身份，见[客户端说明](../miniapp/README.md)。登录后，未完成档案的用户先进入引导。真机需要使用手机可访问的后端域名。

构建 H5 时，将 `TARO_APP_API_BASE_URL` 设为浏览器可访问的同源 API 地址，执行 `pnpm build:h5`。静态服务器以 `miniapp/dist` 为根目录，把 `/api/v1` 原样代理到后端。H5 和小程序共用输出目录，切换平台时请重新构建。完整 Agent 的在线模型配置独立于本地记忆和语音演示，参见[环境变量模板](../.env.example)。

<a id="tests"></a>

## 回归测试

**测试夹具会清空数据表。** 仅在已创建的专用空库 `evolve_test` 上执行，勿指向演示库、开发库或线上环境。以下在已激活虚拟环境的 `backend` 目录执行。

```powershell
$env:TEST_DATABASE_URL = 'postgresql+asyncpg://USER:PASSWORD@127.0.0.1:5432/evolve_test'
$env:DATABASE_URL = $env:TEST_DATABASE_URL
$env:AGENT_QUERY_EVAL_DATABASE_URL = $env:TEST_DATABASE_URL
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
$env:DEEPSEEK_API_KEY = ''
python -m pytest -q tests/evolve tests/test_release_contract.py
# 与仓库离线持续集成一致，排除三组外部服务任务
python -m pytest -q --tb=short --ignore=evals/tests/test_agent_tasks.py --ignore=evals/tests/test_multiturn_tasks.py --ignore=evals/tests/test_revision_tasks.py
```

前端在 `miniapp` 下执行 `pnpm test:evolve` 检查核心路径，`node --test tests/*.test.mjs` 运行客户端测试。微信构建完成后还会检查产物配置和路由。模拟数据与合成音频走查无法覆盖真实设备的麦克风授权、弱网表现或长期训练效果。
