# Evolve V4.0.2 云端架构与迁移说明

[阶段验收](acceptance.md) · [客户端和函数构建](../../deploy/phone/README.md#重建)

## 入口和存储

| 入口 | 身份与持久化 | 能力 |
| --- | --- | --- |
| [微信原生客户端](../../deploy/phone/client/home.js)访客 | 启动即用，合成日记仅存内存 | 体验记录和计划。语音转写需联网和微信临时凭证 |
| 微信个人日记 | wx.login 换取服务端身份，签名会话仅存内存，有效期 24 小时 | 云端日记、记忆检索、计划和复盘 |
| 原私人空间 | 沿用原访问码和独立记录 | 可绑定一个微信账号的 AI 使用资格，日记保持分离 |
| [面试 H5](../../deploy/interview/index.html) | 独立合成演示 | 不连接私人日记。静态发布时一并复制 [媒体目录](../../backend/app/evolve/media) 中引用的图片和音频 |

微信客户端使用 WXML 和 WXSS。原 Taro、FastAPI 和本地 ORM 数据库继续保留。微信体验版没有自动导入历史数据库，也未整体移植向量检索和全部 Agent 工具。

## 日记与规划

腾讯云 CloudBase 上海环境使用同一 HTTPS 域名的独立路由。保留旧服务 /evolve-phone。新服务 [/evolve-v4](../../deploy/phone/v4/index.js) 由 Node 24 校验微信凭证，以服务端 HMAC 派生账号标识。PostgreSQL 通过受限 RPC 按账号读取日记。写入比较版本号，冲突返回 409，客户端需重新读取。更换 EV_SIGN 前必须安排身份映射迁移。

[打包脚本](../../deploy/phone/package_v4.py) 从后端提取训练解析、可用时间、实际完成、行为估计和排序逻辑。[工作进程](../../deploy/phone/v4/worker.py) 在 Pyodide 中运行 Python 3.12。偏好以最新记录为准。完成度匹配近 56 天内同日、同动作且明确完成的记录，无法可靠区分所有额外场次。按北京时间处理未来七天的冲突，保留已完成项目，优先寻找空闲日或按明确时间精简。用户可预览、接受或撤回。

个人 AI 由已授权空间单独开启。调期只发送重建的匿名选项，复盘只发送四周训练天数。CloseAI 转发给 deepseek-v4.1-flash-1214。模型不接收日记原文、身份、录音或实际重量。原私人空间和绑定账号共享 40 次调用上限，出站前原子计次，失败也计入。每次按 0.025 元预留，共 1 元，实际结算需另核对。

## 录音与转写

[录音控制](../../deploy/phone/client/voice.js) 请求单声道 16 kHz、48 kbps MP3，最长 30 秒。首页松手即转写，打字页追加语音保留手动确认。[/evolve-voice](../../deploy/phone/voice/index.js) 使用微信临时凭证校验请求，[音频处理](../../deploy/phone/voice/audio.js) 解码 MP3 或 WAV、混合声道并重采样。中文 Paraformer 在云函数内推理。录音不写入日记，转写文本进入当前会话或对应云端日记。

## 新环境准备

1. [迁移模板](../../cloudbase/migrations) 按文件名前缀排序。为旧服务和 V4 服务各生成独立高强度随机 DB_PASS。在受保护的本地目录复制模板，分别用相应 DB_PASS 的 UTF-8 字节计算 SHA-256 小写十六进制摘要，替换 `__PHONE_DB_PASS_SHA256__` 和 `__V4_DB_PASS_SHA256__`。核对占位符清空后移除 .in 后缀。只在新库按顺序执行，禁止在现有环境重置额度或覆盖身份。渲染文件不可提交。
2. 按[微信构建说明](../../deploy/phone/README.md#重建)安装 Pyodide 依赖并生成日记服务和客户端。服务端独立配置各自的 DB_PASS。客户端只注入 AppID 和 HTTPS 域名。不得分发服务端密钥或整个 .venv。
3. 语音服务使用 Linux x64 和 Node 24。将 deploy/phone/voice 和其 codec 子目录各自的 package.json、package-lock.json 分别复制到 .venv/asr9 和 .venv/asrCodec，在对应目标平台分别执行 npm ci。将 model.int8.onnx 和 tokens.txt 放入 .venv/models/sherpa-onnx-paraformer-zh-small-2024-03-09/。模型、原生库和生成包未入库。
4. 在项目根目录执行 `.venv/Scripts/python.exe deploy/phone/voice/pack.py`，将 .venv/asr9/asr.zip 部署为语音函数，入口 index.main，服务端配置 EV_APPID 和 EV_SECRET。核对微信合法请求和上传域名后再用体验成员验证。
