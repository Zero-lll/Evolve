# 微信体验版构建与验证

[返回项目首页](../../README.md) · [发布检查](../../docs/wechat-release/README.md) · [早期构建记录](../../docs/v4_0/wechat-build.md)

## 推荐验收入口

使用 Python 3.13、Node 24 和 npm 运行 `python tools/wechat/verify.py`。脚本在全新临时目录中打包，缺包、测试数量减少或跳过都会失败。可加 `--out` 指定全新的临时结果目录。若 npm 未加入 PATH，环境变量 `NPM_CLI` 可指向本机 npm-cli.js。无需云凭据。详见[本轮复验](../../docs/v4_2/acceptance.md)。

## 重建

在仓库根目录使用 PowerShell、Python 3.13 和 Node 24。以下步骤只生成本地文件。首次使用时运行 `py -3.13 -m venv .venv`。所有环境参数、模型和产物留在本地。客户端只需小程序 AppID 与 HTTPS 服务根地址，AppSecret 和模型密钥只配置在服务端。

```powershell
.venv/Scripts/python.exe -m pip install imageio-ffmpeg
New-Item -ItemType Directory -Force .venv/py4
Copy-Item services/coach/package*.json .venv/py4/
npm ci --prefix .venv/py4
.venv/Scripts/python.exe tools/wechat/package_coach.py
.venv/Scripts/python.exe -m zipfile -e .venv/ev4/bundle.zip .venv/verify41/evolve-v4
node --test tests/wechat/*.test.js
.venv/Scripts/python.exe tests/wechat/test_planning.py
```

先解压刚生成的教练包再跑测试。手工步骤请在干净副本运行，防止混入旧文件。缺包曾导致两项跳过，现在会直接失败。本轮应有 48 项 Node、23 项规划测试通过，另由推荐入口运行 4 项指标测试。

## 客户端

在当前终端设置好自己的环境变量，再运行以下命令。用微信开发者工具导入生成的 `.venv/wx-phone`。构建会覆盖该目录，业务修改请在 [apps/wechat](../../apps/wechat) 中完成。

```powershell
.venv/Scripts/python.exe tools/wechat/build_client.py $env:EV_APPID $env:EV_HTTPS_ORIGIN
```

## 语音服务

准备中文识别模型目录 `.venv/models/sherpa-onnx-paraformer-zh-small-2024-03-09`，其中须有 `model.int8.onnx` 与 `tokens.txt`。云函数使用 Linux x64 依赖，打包结果在 `.venv/asr9/asr.zip`。

```powershell
New-Item -ItemType Directory -Force .venv/asr9,.venv/asrCodec
Copy-Item services/speech/package*.json .venv/asr9/
Copy-Item services/speech/codec/package*.json .venv/asrCodec/
npm ci --prefix .venv/asr9 --os=linux --cpu=x64
npm ci --prefix .venv/asrCodec
.venv/Scripts/python.exe tools/wechat/package_speech.py
```

默认打包继续使用 Paraformer。可在独立输出目录[构建 SenseVoice 对照包并复验语音字段](../../experiments/v4_4/README.md)。两个包都要保留各自的 engine.json，旧包缺少该文件时识别为 Paraformer。

## 兼容性

旧版构建和测试命令保留在 [deploy/phone](../../deploy/phone)。云端路径仍使用 `/evolve-v4` 和原语音接口。不要因为源码目录变化重建数据库或更换用户标识。
