# Evolve 3.0 · 练完了，随口记一笔

首页沿用画作、环境声和语音入口。今天的感受可以改变下一次建议，用户确认后才写入日期调整。总计划单独确认。保留 V2.1 的行为偏好、记忆管理、饮食、体重和个人档案。

## 三分钟体验

1. 本机打开 [选择合成身份](http://127.0.0.1:18130/try)，选「最近有点忙」。每次选择都会重新开始。仅使用虚构数据。
2. 在今日计划找到未来七天内有训练的一天。例如后天有卧推时，输入「后天只有10分钟」。检查日期，确认记录，在时间轴点后天。明天可能休息。
3. 对照建议和依据，接受后打开计划变化记录。在对应日期点临时修改，撤销上次调整。原安排恢复，时间限制仍在，精简建议重新待确认。
4. 打开 [连续七天](http://127.0.0.1:18130/week)，逐日查看正常训练、超额完成、加班、精简执行、取消、恢复和下周预览。页面播放真实服务处理合成输入产生的快照，支持前后翻页。也可单独打开 [week.html](week.html)。

## 复现

先按[环境说明](../getting-started.md#showcase)准备本机 PostgreSQL 和依赖。根目录使用 PowerShell，DATABASE_URL 指向本地专用 evolve_showcase。以下命令只启动演示。

~~~powershell
$env:EVOLVE_SHOWCASE_PORT='18130'
$env:TARO_APP_API_BASE_URL='http://127.0.0.1:18130/api/v1'
Push-Location miniapp
& .\node_modules\.bin\taro.cmd build --type h5
if ($LASTEXITCODE) { throw 'H5 build failed' }
New-Item -ItemType Directory -Force ../.venv/h5v3-local | Out-Null
Copy-Item -Path dist/* -Destination ../.venv/h5v3-local -Recurse -Force
Pop-Location
Remove-Item Env:TARO_APP_API_BASE_URL
.\scripts\showcase.ps1
~~~

[评测边界](07_evaluation_results.md) · [真实试用](09_personal_trial.md) · [商业模型进度](02_model_selection.md)
