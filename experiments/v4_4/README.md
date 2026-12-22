# 语音对照复验

本地运行，不用微信账号、日记、模型 API 或付费推理。用 `python experiments/v4_4/report.py` 校验仓库里的逐条结果并复算。生成音频及加载声学模型为可选步骤，模型和音频不入库。

## 冻结数据及标签

[首轮 32 句](held.json)的错例用于分析，之后归入开发集。保留的是当时的 V4.3、第一轮修正、第一轮修正加 SenseVoice 三组输出。当前代码重跑开发集可能不同。最终[独立验证 24 句](validation.json)采用四组等量设计，依次为简短表达、口语停顿、数字与更正、噪声。字段顺序为组别、原话、动作、公斤、实际组数、每组次数。两个文件都校验内容摘要。未经人工试用，标签由合成脚本作者编写。

每个音频取首次保存后的文字。spoken 由同一独立读数函数从文字中识别明确的字段，按四项分别给分，允许部分正确。observed 是教练实际收到的结构化字段，使用原生页面的记录类别与日期，再调用对应版本的 workouts。没有唯一训练事件就四项全错。只按完全相同的动作名及数值算对，错误、漏报、随记均保留。不会用标签修正结果。两者都报告四项全对数。

## 在新目录跑对照

需 Python 3.13、Node 24、npm、PowerShell、Git 全量历史。锁定基线 b0c97cf，脚本通过 git archive 只读解到临时目录，不切换本地分支。当前版本取工作树。对照使用真实 Node 语音服务、MP3 解码和声学模型，模拟微信授权、录音回调、数据库及网络，经过原生 Page、保存队列、服务端校验和 Python 规划模块。没有上传音频，测试程序的 HTTP 适配器仅返回内存响应。

```powershell
npm install --prefix .venv/wx44 --ignore-scripts --no-audit --no-fund sherpa-onnx-node@2.0.4 mpg123-decoder@1.0.3 pyodide@0.27.7
.venv/Scripts/python.exe -m pip install numpy sherpa-onnx==2.0.4 imageio-ffmpeg
$ffmpeg = (Get-ChildItem .venv/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg*.exe)[0].FullName
./experiments/v4_4/generate_windows.ps1 -Out .venv/wx44/voices -Ffmpeg $ffmpeg
.venv/Scripts/python.exe experiments/v4_4/generate.py .venv/wx44/aishell .venv/film/vits-zh-aishell3 aishell
```

Windows 需要本机注册的 Microsoft Huihui、Kangkang、Yaoyao 语音，脚本输出实际新增哈希数。AISHELL-3 使用本机 sherpa-onnx VITS 的 vits-aishell3.int8.onnx、tokens.txt、lexicon.txt、new_heteronym.fst。说话人序号为句子序号乘七，从零开始。Windows 白噪声振幅 0.035，AISHELL 组按原波形标准差的三分之一加噪，均固定噪声种子。合成本身有随机性，重新生成不能当作原录音。首轮使用既有 Melo 模型，可用 `python experiments/v4_4/generate.py .venv/wx44/audio .venv/film/vits-melo-tts-zh_en` 复现生成流程。

识别模型各需要 model.int8.onnx、tokens.txt。默认使用项目已有的 Paraformer。可选 [sherpa-onnx SenseVoice 模型说明](https://k2-fsa.github.io/sherpa/onnx/sense-voice/pretrained.html)及[模型归档](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17.tar.bz2)，本地测试归档 SHA-256 为 `7d1efa2138a65b0b488df37f8b89e3d91a60676e416f515b952358d83dfd347e`。使用前核对模型许可与目标平台资源限制。

```powershell
$old = '.venv/models/sherpa-onnx-paraformer-zh-small-2024-03-09'
$new = '.venv/wx44/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17'
$driver = 'experiments/v4_4/compare.py'
foreach ($voice in 'Huihui','Kangkang','Yaoyao','aishell') {
  $audio = if ($voice -eq 'aishell') { '.venv/wx44/aishell' } else { '.venv/wx44/voices' }
  $params = @('--audio',$audio,'--deps','.venv/wx44/node_modules')
  .venv/Scripts/python.exe $driver baseline $voice @params --model $old --out ".venv/wx44/baseline-$voice.json"
  .venv/Scripts/python.exe $driver current $voice @params --model $old --out ".venv/wx44/rules-$voice.json"
  .venv/Scripts/python.exe $driver current $voice @params --model $new --out ".venv/wx44/sensevoice-$voice.json"
}
.venv/Scripts/python.exe experiments/v4_4/report.py --validation-dir .venv/wx44
```

先按[打包指南](../../tools/wechat/README.md)准备 Linux 依赖。默认打包命令保持不变。试验包用 `python tools/wechat/package_speech.py --engine senseVoice --model-dir $new --output .venv/wx44/senseVoice.zip` 单独生成。每个包只含一种模型，engine.json 与权重配套。禁止把其他模型文件直接覆盖进现有包。
