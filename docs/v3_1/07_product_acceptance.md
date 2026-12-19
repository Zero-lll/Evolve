# 产品验收记录

[本地入口](http://127.0.0.1:18130/try)使用独立合成账号。构建方法沿用 [V3 H5](../v3/01_product_definition.md)，仅限本机。切换演示账号时重建合成身份，勿输入真实资料。

在 412 × 915 的 H5 浏览器选「最近有点忙」，输入「后天只有10分钟」。核对后天训练，确认精简，刷新页面后重新打开同一天。再输入「刚才说错了，后天的会取消了，我有时间正常练」。原调整仍保留，确认恢复后计划回到四组。明天始终是休息日。

| 精简或休息 | 刷新后仍为两组 | 纠错待确认 | 确认后恢复四组 |
|---|---|---|---|
| ![候选](../../output/playwright/v31/options.png) | ![持久化](../../output/playwright/v31/persisted.png) | ![更正](../../output/playwright/v31/correction.png) | ![恢复](../../output/playwright/v31/restored.png) |

以上为真实页面操作，使用本地规则。以下另列真实商业模型验收。语音未真机验证，微信仅验证构建。

TypeScript 检查和 366 项前端测试通过，H5 构建有两条包体警告，微信构建通过 27 个 JS 文件契约检查。后端 pytest tests/evolve tests/test_release_contract.py 通过 96 项，512 条警告。覆盖 Evolve 与发布契约，含超时、断网、非法 JSON、错误工具权限、余额不足、计费竞争、重复提交和过期版本。模拟 HTTP 仅测试协议。未进行真实 API 压力测试。

## CloseAI · 1214 实测

[脱敏工具和执行记录](../../experiments/v3_1/results/integrated.json)保留每轮 ID、任务、提示版本、令牌、费用估算、时长、回退标记和独立提交状态。只在受限的本地合成入口打开调用开关，验证完恢复为 0。本次是文字输入，未上传音频。

| 真实模型给出候选 | 确认后刷新 | 纠错后等待恢复 | 确认后四组 |
|---|---|---|---|
| ![两组建议](../../output/playwright/v31/model-options.png) | ![两组](../../output/playwright/v31/model-persisted.png) | ![待确认](../../output/playwright/v31/model-restore.png) | ![恢复](../../output/playwright/v31/model-restored.png) |

初版[预览](../../output/playwright/v31/model-preview.png)出现「记下了」，[纠错](../../output/playwright/v31/model-correct.png)中也有提前暗示已恢复的措辞。实际写入仍等到确认。后续已增加预览措辞处理和恢复时的确定性提示。未重复跑完整纠错流程。教练和复盘曾因数字及结构校验失败回退。切换只读结构后，首轮周复盘推测了休息原因，进一步改为只传聚合结果。重测周均 3.25 次及卧推从 48 到 59 公斤与数据库一致。中文数字与定性描述仍需人工复核，不能用协议通过率替代事实正确率。

| 教练对话 | 限制证据后的每周复盘 |
|---|---|
| ![教练](../../output/playwright/v31/coach-final.png) | ![复盘](../../output/playwright/v31/review-verified.png) |
