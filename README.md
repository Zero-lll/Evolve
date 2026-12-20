# 练完随手记 · Evolve

**练完了，随口记一笔。** 按住说「今天深蹲四十公斤，做了三组，每组八次，赶时间就先走了」。松手后，日记会保存转写文字。你可以改正数字，也可以在说话时上滑取消。

当前为 **V4.1.1 微信小程序体验版**。云函数已部署，微信后台已确认体验版本。小程序备案已提交，正在审核。正式版尚未提审。

[微信构建与测试](tools/wechat/README.md) · [上线准备与剩余问题](docs/wechat-release/README.md) · [本地开发](docs/getting-started.md) · [历史版本和模型实验](CHANGELOG.md)

## 从记录到下一次训练

1. **随手记**　访客可从合成日记开始，进入「记忆 → 私人空间」后可用微信登录同步。首次语音输入需要同意用途并授权麦克风，拒绝后仍可打字。
2. **回看规律**　教练结合训练重量、次数、组数、可用时间和过去的执行情况，区分偶尔提前结束和反复出现的安排冲突。
3. **调整计划**　查看今日和总计划。系统生成受约束的调整选项，获授权并开启个人 AI 后，第三方模型可根据脱敏菜单辅助选择。模型不接收录音和日记原文。用户确认调整后，后续训练会用于评估执行效果。

## V4.1.1 的变化

- 语音和私人空间分别征得同意，记忆页提供权限管理、反馈和清空日记入口。
- 清空前核对云端版本，清空后拦截旧设备积压的写入。清空日记会保留账号绑定与额度记录。其他设备上的缓存需单独处理。
- 服务端可用 `EV_MODEL_DISABLED=1` 暂停第三方模型调用，规则规划、记忆和复盘仍可用。

## 代码地图

| 要改的功能 | 代码位置 |
| --- | --- |
| 微信首页、录音、隐私授权和待同步队列 | [apps/wechat](apps/wechat) |
| 登录、日记存储、版本冲突和云端规划 | [services/coach](services/coach) |
| 音频解码与中文识别 | [services/speech](services/speech) |
| 记忆、行为学习与计划算法 | [backend/app/evolve](backend/app/evolve)，构建时选取模块供云端使用 |
| 打包工具和回归用例 | [tools/wechat](tools/wechat) · [tests/wechat](tests/wechat) |
| 独立 H5 演示与 Taro 客户端 | [apps/interview](apps/interview) · [miniapp](miniapp) |
| 早期日记服务和旧命令入口 | [services/legacy-journal](services/legacy-journal) · [deploy/phone](deploy/phone) |

## 验证范围

重组前后的本地构建逐文件比对一致，覆盖微信工程 21 个文件、教练包 33 个文件、语音包 65 个文件。新旧入口各通过同一组 26 项 Node 和 14 项 Python 测试，另有 13 项 Taro 测试通过。打包测试模拟商业模型响应。正式提审前还需用最终包在手机上复核授权、跨设备同步和数据清空。

## 来源与许可

Evolve 基于 ZeHleven 的 [RepLoop 7d2315c](https://github.com/ZeHleven/RepLoop/tree/7d2315ca6f3ee61b0ab7204d1c37d697abafc372) 二次开发，保留原作者的 [MIT 许可证](LICENSE)。

[上游资料](docs/upstream) · [第三方声明](miniapp/THIRD-PARTY-NOTICES.md) · [画作、音频和模型来源](docs/development-log.md) · [安全说明](SECURITY.md)
