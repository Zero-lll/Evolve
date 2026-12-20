# 练完随手记 · Evolve

**练完了，随口记一笔。** Evolve 记下你练了什么，也记下你为什么没练。下次遇到同样的困难，AI教练会结合过去的记录，建议一个更合适的安排。

[观看 33 秒演示](#操作演示)　·　[微信界面](#微信界面)　·　[项目流程图](#项目流程图)　·　[代码地图](#代码地图)

<p align="center">
  <img src="docs/design/lilies.png" width="31%" alt="睡莲画作上的记一笔语音入口">
  <img src="docs/design/wheat.png" width="31%" alt="麦田画作上的今日计划和总计划">
  <img src="docs/design/sound.png" width="31%" alt="自然声与音乐选择和音量调节">
</p>

<p align="center"><sub>移动端设计展示 · 按住说话，松手记录，上滑取消。画作和自然声都可以自己选。</sub></p>

## 操作演示

**连续三个星期天都因为加班没练，第四周怎么办？** 从「记忆」找到这三条记录，看看改到明天是否合适。确认调期后，原来的三组目标保留，再记下实际完成的两组。

[![观看 H5 演示，从核对加班记录到确认调期和查看卧推完成量](docs/showcase/walkthrough.gif)](https://raw.githubusercontent.com/Zero-lll/Evolve/main/docs/showcase/evolve.mp4)

**[打开或下载高清 MP4](https://raw.githubusercontent.com/Zero-lll/Evolve/main/docs/showcase/evolve.mp4)** · [仓库内的视频文件](docs/showcase/evolve.mp4) · 33 秒 · 无声，含中文操作说明

视频取自 [H5 体验版](apps/interview/index.html) 的实际交互，使用合成数据和本地规则。画面中的圆点标示点击位置。演示未调用微信录音、云端同步或商业模型。

| 操作 | 可以看到什么 |
| --- | --- |
| 00:00　[打开首页](docs/showcase/home.png) → [核对记忆](docs/showcase/memory.png) | 三条明确写了「因为加班没练」的记录，每条都可以移除。 |
| 00:07　[查看建议](docs/showcase/today.png) → [确认调期](docs/showcase/moved.png) | 明天有空档，只移动这次卧推，保留训练量，也可以撤销。 |
| 00:14　记录训练 → [查看成长](docs/showcase/stats.png) | 卧推 60 公斤 × 8 次 × 2 组，累计 960 公斤，完成目标的 2/3。 |

## 微信界面

| 随手记录 | 查看调期依据 | 确认后的安排 |
| :---: | :---: | :---: |
| ![微信首页的语音和打字入口](docs/showcase/wechat-home.png) | ![教练展示三次加班记录并建议调期](docs/showcase/wechat-plan.png) | ![调期后今天休息，明天卧推](docs/showcase/wechat-moved.png) |

以上为早期 Taro 客户端在微信开发者工具中的合成示例。当前 V4.1.1 使用[原生微信客户端](apps/wechat)，界面细节和示例计划与上图有差异。

## 项目流程图

```mermaid
flowchart TD
    A["按住说话"] --> B["云端语音转写"]
    B --> D["保存日记，可更正"]
    C["打字记录"] --> D
    D --> E["提取训练量、可用时间与漏练原因"]
    E --> F["结合长期记忆和近期执行情况"]
    F --> G["规则检查时间冲突，生成候选安排"]
    G --> H{"已授权并开启个人 AI？"}
    H -->|是| I["模型从脱敏菜单中辅助选择"]
    H -->|否| J["按本地规则选择"]
    I --> K["校验方案，展示调整依据"]
    J --> K
    K --> L{"用户确认这次调期？"}
    L -->|确认| M["更新短期安排"]
    L -->|保留| N["沿用原计划"]
    M --> O["记录实际重量、次数和组数"]
    N --> O
    O --> F
```

图中展示私人空间里手动确认调期的路径。录音用于转写，第三方规划模型只接收脱敏选项和必要的计划信息。下一次建议会参考实际完成情况。

## 版本与开发

当前为 **V4.1.1 微信小程序体验版**。云函数已部署，微信后台已确认体验版本。小程序备案已提交，正在审核。正式版尚未提审。

[微信构建与测试](tools/wechat/README.md) · [上线准备与剩余问题](docs/wechat-release/README.md) · [本地开发](docs/getting-started.md) · [历史版本和模型实验](CHANGELOG.md)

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
