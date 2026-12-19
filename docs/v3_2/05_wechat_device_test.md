# 微信真机初验

已核对微信官方[网络](https://developers.weixin.qq.com/miniprogram/dev/framework/ability/network.html)、[分包](https://developers.weixin.qq.com/miniprogram/dev/framework/subpackages.html)、[录音中断](https://developers.weixin.qq.com/miniprogram/dev/api/media/recorder/RecorderManager.html)和[隐私接入](https://developers.weixin.qq.com/miniprogram/dev/framework/user-privacy/PrivacyAuthorize.html)。主包及每个分包各不超过 2M，整体 30M，服务商代开发 20M。构建目录字节数只用于预检，以开发者工具上传分析为准。

本机未找到已安装的微信开发者工具。miniapp/project.config.json 由游客模板生成，仅供本地导入，开启域名校验。默认 API 回环地址不可用于手机。进入 miniapp，测试、正式分别配置独立的 TARO_APP_API_BASE_URL（带 /api/v1 的 HTTPS 地址）和本机 AppID，运行 node scripts/build-weapp.mjs 和 node scripts/check-device.mjs --device。未通过不可当作真机包。后台绑定请求、上传及下载域名，核对微信登录 code 换取会话及账号归属，密钥只存服务端。先填写隐私指引和录音用途，首次使用前确认授权，拒绝后从设置重开。游客模式不能验证登录和正式权限。

本轮 Taro 3.2.0 标记构建成功，27 个 JS 文件通过原契约检查。目录主包 707393 字节，evolve 分包 72115 字节，共 779508 字节。游客配置的 deviceReady 为 false。本人微信扫码、测试 AppID、合法后端与真机权限未验。构建标记表示产品版本。

## 25 分钟脚本

1. 0–4 分钟。本人扫码进入开发者工具，导入 miniapp，选测试 AppID。真机预览，第一次登录、创建计划，重开仍是同账号。
2. 4–9 分钟。拒绝麦克风后改打字，重新授权，用普通话、停顿和背景噪声各录一次。核对日期、组次和文字，切后台再回来，来电中断后检查可重试或保留已有文字。
3. 9–14 分钟。断网提交、切换移动网络、双击，杀进程后点继续草稿，先查状态。只增加一次记录，刷新无二次模型调用。切换账号看不到上一份草稿。
4. 14–19 分钟。今日计划开始逐组训练，锁屏重开并完成。语音重复录入选择取消，再追加两组，统计应只多两组。确认独立第二练后应多一场。
5. 19–25 分钟。检查明日限时、七天锁定、撤销及恢复，查询和删除记忆，核对 AI 授权、撤回和本地降级。用测试身份及模拟服务验证外发边界。跨日后另查一次日期、计划和未完成草稿。

每项记设备、基础库版本、网络、预期、实际、复现路径。未跑的保持未验证。H5、模拟器、真机分列。

## 14 天试用

每天记录首次录入耗时、有效场次和组数、建议原因是否准确、是否采纳、实际完成、是否撤销、误合并及恢复失败次数。第 1–3 天建立基线，第 4–7 天观察调整和补录，第 8–13 天复查上周建议，第 14 天对照周报、导出脱敏试用报告。不上传录音和个人记忆原文。
