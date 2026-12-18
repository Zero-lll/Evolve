# Evolve 移动端

微信小程序和 H5 共用 Taro 4.2.1、React 18 和 TypeScript。需要先搭建服务时，请从[本地运行指南](../docs/getting-started.md)开始。三套模拟数据使用[V2 正式 H5](../docs/getting-started.md#showcase)。[旧版预览](../preview)单独保留。

## 从启动到第一笔记录

[启动页](src/pages/index)检查登录与档案状态。新用户登录后先完成引导，已完成档案的用户直接进入 [Evolve 首页](src/evolve/home)。点击首页中央的「记一笔」启动语音记录，也可以打字。预览确认后再写入，取消会放弃本次草稿。

| 要修改的功能 | 代码位置 |
| --- | --- |
| 四周出勤、训练日选择、时间线和教练画像 | [Review.tsx](src/evolve/growth/Review.tsx) |
| 首页、画作、音乐和面板切换 | [home](src/evolve/home) · [navigation.ts](src/evolve/navigation.ts) |
| 语音、文字、预览与确认 | [capture](src/evolve/capture) |
| 教练问答、依据和建议 | [coach](src/evolve/coach) |
| 今日计划与总计划 | [plans](src/evolve/plans) |
| 成长统计与记忆管理 | [growth](src/evolve/growth) · [memory](src/evolve/memory) |
| 请求与展示格式 | [api.ts](src/evolve/api.ts) · [format.ts](src/evolve/format.ts) |

首页左上角的 Evolve 可以进入[训练、饮食、Agent 和个人档案](src/pages)。逐组训练、营养记录、首次计划和完整会话共用原有账号和服务。登录支持已有邮箱账号或配置后的微信身份。

## 本地运行

1. 在独立开发库上[启动 FastAPI](../docs/getting-started.md#client)。
2. 若需微信登录，在后端的本地环境变量或 `backend/.env` 中配置微信身份。AppSecret 仅保留在服务端。

```dotenv
WECHAT_APP_ID="你的测试小程序 AppID"
WECHAT_APP_SECRET="你的测试小程序 AppSecret"
```

3. 在客户端本地环境中设置 `TARO_APP_API_BASE_URL=http://127.0.0.1:8000/api/v1`。
4. 创建本地微信项目配置。公开模板使用 `touristappid`，真实 AppID 只保留在被忽略的本地文件：

```powershell
if (!(Test-Path project.config.json)) { Copy-Item project.config.example.json project.config.json }
```

5. 安装依赖并启动监听构建：

```powershell
pnpm.cmd install --frozen-lockfile
pnpm.cmd dev:weapp
```

6. 在微信开发者工具中导入本目录。开发工具读取 `project.config.json`，小程序源码目录为 `dist`。

模板使用 `touristappid`，只用于本地预览。需要真机调试时，在不提交版本库的 `.env.development.local` 中设置：

```dotenv
TARO_APP_ID="你的测试小程序 AppID"
TARO_APP_API_BASE_URL="https://你的测试接口域名/api/v1"
```

开发配置暂时关闭域名校验以访问本机 API；正式发布必须使用已在微信公众平台配置的 HTTPS 域名。

## H5

在本目录执行 `pnpm build:h5`。参见[同源代理和构建目录说明](../docs/getting-started.md#client)。

## 验证

```powershell
pnpm typecheck
pnpm test:evolve
pnpm test:build-contract
pnpm build:weapp
```

`build:weapp` 会在 Taro 编译后校验产物：小程序 JavaScript 不得残留
`process.env`，Proposal 详情路由必须存在，正式项目配置必须以产物目录为根且
不得开启热重载。构建同时生成 `dist/build-info.json`，并把版本号、完整 Git
提交和源码 dirty 状态注入运行时；登录页底部和开发者工具控制台均可核对简短标识。
已登录用户也可在 Agent 页标题下直接核对该标识。

## 微信登录数据边界

- 小程序只把 `wx.login` 返回的一次性 code 交给 Evolve 后端。
- AppSecret 只配置在后端；微信返回的 `session_key` 不下发给小程序，也不写入业务令牌。
- 数据库按 `AppID + OpenID` 保存微信身份；有 UnionID 时可自动关联同一开放平台下的多个小程序身份。
- 当前不会读取微信头像、昵称、手机号或通讯录。
- 健康筛查草稿只保存在当前页面内，提交前不会写入小程序本地存储。
- 个性化计划草稿不会直接落库；用户确认时，后端会再次校验动作状态、地点器械与伤病限制。

## 自建部署清单

- 在微信公众平台申请自己的 AppID，并只在后端托管平台保存 AppSecret。
- 复制 `.env.production.example` 为 `.env.production`（或使用优先级更高的
  `.env.production.local`），填写自己的 CloudBase 环境和服务名。
- 配置微信平台允许的 HTTPS 域名，完成真机网络、弱网、前后台切换和授权失败测试。
- 根据实际主体和类目准备隐私协议、用户信息处理说明与平台审核材料。
- 生产发布前重新运行类型检查、微信构建和完整手机验收。
- 使用仓库根目录 `scripts/upload_experience.ps1` 上传时，脚本会将微信版本号
  注入构建，并拒绝提交不匹配或源码未提交的产物。
