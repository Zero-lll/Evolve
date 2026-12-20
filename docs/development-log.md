# Evolve · 本地开发与设计评审

## V4.1.1 练完随手记

[微信授权、清空保护和发布进度](wechat-release/README.md) · [新目录和构建命令](../tools/wechat/README.md)

2026-12-18 · 基线 [RepLoop 7d2315c](https://github.com/ZeHleven/RepLoop/tree/7d2315ca6f3ee61b0ab7204d1c37d697abafc372)。原项目版权归 ZeHleven，MIT 及第三方声明随仓库保留。项目在原有训练模型、权限、Agent 和提案执行器上增量开发。第五稿首页已接入 Taro，当前以本地验证为主。

## V4.1.0 · 微信语音、弱网同步与行为学习

微信端增加录音超时恢复、分账号待同步队列与同条记录冲突保护。云端把加练和补组分开统计，结合近期明确的时间限制和已采纳调整的执行结果生成七天建议。部署沿用现有数据库与身份映射。

[验收与未决项](../docs/v4_1/acceptance.md) · [架构变更和发布条件](v4_1/release.md)

## 2026-12-20 · V4.0.2 微信云端体验版

V4.0.0 接入独立云函数、微信身份及版本化日记。V4.0.1 加入录音转写，降低音乐音量，调整键盘遮挡。V4.0.2 将主入口改为按住说话、松手保存，兼容 MP3 和 WAV，补充失败重试和原记录修改。

[架构与迁移](v4_0/architecture.md) · [测试、故障和未决项](v4_0/acceptance.md)

## 2026-12-19 · 首页与背景音乐微调

两张计划卡片的标题从 42 调到 34，说明从 26 调到 24，保留点击区域。背景音乐音量上限下调 30%，正式客户端固定音量从 0.32 调到 0.224，独立预览的滑杆最大输出从 1 调到 0.7。设备音量与麦克风设置不变。

音频片段短于五分钟，播放器按实际音频进度累计，跨片段循环继续计时。录音、暂停和缓冲不占用播放时间。默认每五分钟顺序换曲，手动换曲从头计时。单曲循环持续到用户切回顺序模式。[回归用例](../miniapp/tests/evolve.test.mjs)覆盖完整五首轮换、暂停、选曲和单曲循环。

## 2026-12-19 · V2 交付记录

| 阶段 | Git 记录 | 决策和验证 |
|---|---|---|
| P0 | 8f755c8 → e499f65 | 保留 baseline/v2-8f755c8，扫描基线文件与提交，冻结时间、身份、事件和证据。原版后端离线 2,124 项、前端 362 项通过 |
| P1 | ffe8548 | 审阅七条路线，实测 LangGraph、SQL、BGE、MiniLM 和本地 Qwen。未引入在线记忆服务。[选择依据](research/selection.md) |
| P2 | 3e041cd → 41e1b04 → 2dff5fc | 先做口语纠正和动作状态，再修历史检索与证据失效，最后实现四周决策。开发集 72 → 84 → 102 → 114，分母 114 |
| P3 | 3124715、05a0fb6 | 冻结 18 人通过 342/342。额外措辞测试有遗漏。首次周报引用使用动作 ID，评测脚本只认场次，补齐映射并再次跑通 342 道。保留[失败与负面结果](evaluation/README.md) |
| P4 | b7065ac、33e2a9b | H5 与微信接入画像、时间线和复盘。演示库每次生成新身份。修复普通减组误读训练天数字段导致的 5 个提案失败。新增埋点和独立镜像，验证 [WAV 确认、更正和撤销](../experiments/results/smoke.json) |
| P5 | 本次说明及各目录 README | 汇总 [PRD](product/README.md)、[系统架构](architecture/README.md)、[复现实验](../experiments/README.md)、[求职案例](portfolio/README.md)。本地分支 evolve/v2，未推送、未发布 |

**交付检查**　[原始结果](../experiments/results/tests.json)保留了失败和复测。备用库名缺少下划线后缀，100 个测试夹具拒绝该配置。回到专用 evolve_test 后同一套离线回归全部 2,145 项通过，1,277 条警告。排除仓库持续集成同样排除的三个外部任务文件。前端 362 项通过，TypeScript 零错误，H5 有两条体积警告，微信构建检查 27 个脚本。浏览器以 390 × 844 核对周报、采纳和拒绝、换账号及画像。H5 的内部动作 ID 已从变更说明隐藏。

**资源检查**　模拟批量写入后查询有长尾，更新表统计后再测两次。低参数模型加长上下文未稳定提高得分。三份 ZIP、Linux 镜像归档和 [SHA-256 清单](../experiments/results/artifacts.json)已核验。归档从校验过的 Linux 基础层和 wheels 本地组装。无 Docker 引擎，容器启动和容器重启、微信真机与 CloudBase 环境均未验证。没有新增付费或真实用户运营数据。

下文为历史阶段记录。该阶段使用 [V2 运行说明](getting-started.md#showcase)。

## 2026-12-19 · 目录调整

正式客户端位于 [miniapp/src/evolve](../miniapp/src/evolve)，业务模块位于 [backend/app/evolve](../backend/app/evolve)。[独立预览](../preview) 只使用模拟账号。下文按开发阶段记录当时的验证情况和素材来源。当前启动步骤见[本地运行](getting-started.md)。

本轮目录调整后，Evolve 后端与打包检查共 195 项通过，客户端 362 项通过。TypeScript、H5、微信小程序构建通过。H5 有两条包体积提示。新增[记录核对](screenshots/capture.png)和[个性化建议及依据](screenshots/advice.png)两张正式前端示例，使用本机模拟数据。

## 2026-12-19 · 正式端接入

登录完成且已填写档案的用户进入 Evolve 首页。首次使用仍需完成引导。点左上角 Evolve 可回到训练、饮食、Agent、个人档案。在原训练和我的页面可返回新首页。主页保留九幅画和五段音乐。素材通过受限文件列表读取，运行后端时需保留仓库里的 backend/app/evolve/media。微信开发工具使用本机可达的 API 地址，真机无法通过 127.0.0.1 访问开发电脑。

- 记一笔支持本地转写、补充文字、只作随记、预览替换及确认。完成的训练和体重按原数据模型写入。单次口述可以包含多个动作和不同日期。临时意愿不覆盖长期偏好。
- 教练能查原版训练、饮食、体重记录和当前计划。提问“上次卧推怎么样”，接着问“再上一次呢”。客户端只传上条记录的两个标识，后端重新检查所属账号、完成状态与动作。原 Agent 的私有问答按会话隔离。
- 计划变更先核对再决定。教练对同一计划和动作检查近期决策，还会核对调整后的实际完成组数。纠正和删除直接反映在下次查询中。已完成训练的难度与疼痛反馈参与判断，反馈变化后旧提案需要重新生成。
- 正式端的成长统计读取 RepLoop 完成记录。演示页共用一个模拟身份，只展示模拟数据。重启沿用旧版本最近的模拟身份。演示角色查饮食仅需对演示库 meal_logs、meal_items 的 SELECT 权限。
- 校验使用本地隔离的 TEST_DATABASE_URL 和 AGENT_QUERY_EVAL_DATABASE_URL，后者为队列测试创建临时 schema。两者都指向可清空的本机 evolve_test。未执行依赖在线模型的评测文件。

### 正式前端本地走查

[登录后首页](screenshots/home.png) · [历史比较与依据](screenshots/coach.png) · [记忆列表](screenshots/memory.png)

使用独立 H5 测试进程、模拟身份和合成声音在 Chrome 390 × 844 下走查。通过原版邮箱登录进入首页，核对提案前后的组数，两次确认后进入训练页。语音识别出的 60 kg、4 组、每组 8 次在刷新后可查询。纠正为 62.5 kg、3 组、每组 8 次后，教练再次查询返回 24 次。截图为合成数据的交互过程。真实设备的微信录音权限、网络和音频兼容性仍需另验。

本轮离线回归运行了 1,967 项后端测试，1,963 项首次全程通过，4 项失败涉及测试库动作状态、全局任务队列和历史回放基准日期。修复后重新运行包含这四项及新增用例的 132 项定向测试，全部通过。未在最后修改后重跑整套。前端 362 项通过，TypeScript、H5 和微信构建均通过。H5 构建有两个包体积提示。以上数据不代表真实用户长期体验或模型对照评测。

## 从示例开始

本机在仓库根目录运行 `.venv\Scripts\python.exe scripts\preview_local.py`，打开 [本机交互预览](http://127.0.0.1:18126/)。启动器只适配已配置的这台 Windows 电脑，读取本机专用目录 EvolveLocal16，关闭电脑后可再运行。页面重载会保留已确认的模拟数据。仅本机回环可用，所有浏览器共用同一模拟账号，请勿填写真实健康信息。设计页与正式小程序独立。

1. 首页 → 记一笔，授权麦克风后直接说，点「说好了」核对文字。也可以走「打字记录 → 填入示例」。
2. 点「整理一下」，核对卧推 60 kg × 4 组 × 8 次、末组吃力和前一晚睡眠，核对将替换的内容。关闭即取消。
3. 只想聊感受时可改选「只记原话」，不要求组数或重量。确认后查看成长和记忆。趋势图来自模拟卧推记录，训练量按每组重量乘次数求和，示例为 1920 kg。
4. 教练 → 下一练怎么安排？查看依据和待验证的假设。单独预览调整。确认会生成新的活动计划版本，影响后续训练，保留原计划则记录拒绝。
5. 在「记忆」中按类型筛选、纠正或删除。关联的补记训练或体重记录会同步变化，已批准的计划不会被自动撤销。

[打开本地交互预览](http://127.0.0.1:18126/?v=6) · [手机首页](design/mobile.png) · [画廊](design/gallery.png) · [自然声与音乐](design/sound.png) · [今日计划](design/today.png) · [总计划](design/plan.png) · [页面源码](../preview/index.html)

## 第五稿 · 音乐和画廊

打开页面会从《晚霞》开始，接着播放《听海》《清泉流水》《风吹麦浪》《夏夜》，默认按此顺序循环。点音符可以换曲、暂停或切换到单曲循环。保留浏览器中上次设置的音量。浏览器如限制自动播放，会在用户首次轻点时重试。若第一步是录音，会先保持安静。切到后台或录音时暂停，回来或结束录音时再继续。手动暂停后不会自行恢复，重新加载后从第一首开始。

[《夏夜》](../backend/app/evolve/media/summer-night.mp3) 采用 Lisa Redfern 的 Summer night 虫鸣录音，见 [Blanket 音频授权表](https://github.com/rafaelmardojai/blanket/blob/master/SOUNDS_LICENSING.md)。源文件标记为 Public Domain，已调整音量、处理循环衔接并转为 MP3。

九幅画随机轮换。每次打开或刷新抽取一幅没看过的画，应用内导航保持画面。手动选画会计入本轮。新一轮自动抽取时避开上一轮的末幅。跨次去重依赖当前浏览器允许本地存储。

新增的六幅画从以下 WikiArt 公有领域作品页面取得，均在本机加载。

- 莫奈 [《吉维尼花园》](https://www.wikiart.org/en/claude-monet/the-artists-garden-at-giverny-1900) 和 [《埃特勒塔日落》](https://www.wikiart.org/en/claude-monet/etretat-sunset)。
- 梵高 [《罗讷河上的星夜》](https://www.wikiart.org/en/vincent-van-gogh/the-starry-night-1888-2) 和 [《盛开的杏树》](https://www.wikiart.org/en/vincent-van-gogh/almond-tree-in-blossom-1888)。
- 克里姆特 [《白桦林》](https://www.wikiart.org/en/gustav-klimt/farmhouse-with-birch-trees-1903) 和克罗斯 [《暮色风景》](https://www.wikiart.org/en/henri-edmond-cross/landscape-with-sunset)。

## 决策记录

| 范围 | 本次做法 | 待确认或待验证 |
|---|---|---|
| 架构 | 用户已确认保留 FastAPI、SQLAlchemy、PostgreSQL、pgvector、Taro。Windows 本机原生 PG16.15，独立 dev / test / demo 库。 | 暂不部署或修改 CloudBase。Redis、容器冷启动及队列恢复另验。 |
| 输入 | 本地 Paraformer 转写，规则拆分、日期和单位校验。预览保存在 AgentProposal，15 分钟有效，新预览使旧预览失效，拒绝、应用、失效时清除草稿正文。 | 暂不支持任意自由表述。遇到缺单位、模糊日期、不同重量混写等情况需要澄清。饮食为备注，体重写入历史且不改档案。 |
| 记忆 | 复用 AgentMemory，按用户、确认、状态、有效期过滤。结构化查每类最近 6 条，独立 512 维 BGE 向量余弦检索最多 8 条，按相关性、时间和可信度筛选。旧内容和向量清空，保留版本关系。 | 工作记忆沿用会话。反思按证据即时生成，不作为事实保存。临时意愿当日有效，睡眠与疲劳含发生日共 3 个自然日，按 UTC+8 计。候选阈值未通过正式评测校准。 |
| Agent | 原 Agent 中可直接询问个人偏好和习惯，也可用 `/教练 ` 前缀进入本地只读问答，私有轮次不进入外部模型历史。专用教练接口还支持生成 V2 提案。确认时再次检查所有权、版本、健康条件及记忆依据。 | 保守的本地策略支持历史对比、偏好、目标和近期恢复状态，当前可生成减少一组的提案。未授权外部 LLM，未进行 M0–M4 实验。原有普通聊天路径仍沿用上游配置。 |
| 视觉 | 首页铺满油画，中间直接进入语音，下面并排展示两个计划入口。右上角可换画、选音乐和自然声。内页沿用画作局部与白底。 | 首页和新功能位于独立分包，原训练、饮食、Agent、我的四个主入口保留。微信真机授权与真实账号仍待验证。 |

## 接口与复现

正式 API 使用原 Bearer 登录。预览单独启动，脚本只允许连接 127.0.0.1 的 evolve_demo，替换认证为模拟身份，不可公网使用。录音只在内存处理，限制为单声道 16 kHz 16 位 PCM WAV、30 秒、每账号每分钟 6 次，限流为单进程。示例库保留确认后的内容及反馈。预览分页导出有效模拟记忆。正式端可选择导出包括过期项的记忆，网页下载 JSON，小程序经用户确认后复制到剪贴板。范围仅含记忆。

| 接口（相对 /api/v1） | 行为 |
|---|---|
| GET /evolve/dashboard | 当前用户活动计划、训练日与待确认的教练提案 |
| GET /evolve/media/{name} | 仅公开内置的画作与音乐 |
| POST /evolve/transcribe | audio/wav 原始请求体，返回可编辑文本 |
| POST /evolve/preview | text、source、可选 replace_id 或 as_note。只产生待确认草稿或澄清 |
| POST /evolve/preview/{id}/decision | action 取 confirm 或 reject，传 expected_version。同一决策可安全重试 |
| GET /evolve/memories | 支持 include_expired、limit 和 offset |
| DELETE /evolve/memories/{id}?version=1 | 按用户和版本删除，并清除对应历史与索引内容 |
| POST /evolve/coach | question，propose 默认为 false。true 仅创建待确认提案。追问可携带 reference_session_id 和 reference_exercise_id |
| POST /proposals/{id}/confirm 或 /reject | 沿用 RepLoop 计划版本、健康校验及决策幂等 |

其他机器需自行准备独立本地 PG16 与 vector 扩展。安装 backend/requirements.txt 和 backend/requirements-evolve.txt。仓库根目录执行 `python scripts/fetch_evolve_models.py` 校验并安装模型到 .venv/models，设置 EVOLVE_MODELS 为该目录绝对路径。未配置模型时结构化检索仍可用。模型未提交到 Git，来源为 [BGE-small-zh-v1.5 ONNX](https://huggingface.co/Xenova/bge-small-zh-v1.5) 和 [sherpa-onnx Paraformer 中文包](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models)，发布前需复核模型和样例授权。

仅在服务端设置 DATABASE_URL、SECRET_KEY 等，调整提案需显式启用 EVOLVE_PLAN_PROPOSALS。后端目录执行 `python -m alembic upgrade head`、`python scripts/seed_exercises.py`、`python scripts/seed_foods.py`。0034 采用向前迁移，回退应用保留新列。测试须单独指定可清空的 TEST_DATABASE_URL，原 conftest 会清空表。切勿指向开发库、演示库或云端。在 backend 运行 `python -m pytest -q tests/evolve`。

## 本地实验记录

- 全部为合成示例及自动测试，无真实用户效果数据。第一轮 9/17，错误包括末组吃力被当成独立训练、返回字段重名。修复后 17/17。
- 第二轮增加跨会话、事务回滚、明确日期、重复减量、跨用户向量召回与纠错测试。修复日期连字符被当作重量区间、同日纠正拆散训练和缺少指定动作时误引其他动作的问题。
- 重启独立 PostgreSQL，重启前后的验收账号共 16 条有效模拟记忆、15 个向量，决策反馈只走结构化通道。未测试云容器重启。
- 本机中文合成语音 8.83 秒，转写后正确拆成 3 条待确认事件，随后取消。另用模型自带样例验证接口。未计算真实语音成功率。
- Chrome 390 × 844 走查补记、确认、成长、建议、预览调整与确认。计划卧推由 4 组变为 3 组。体验入口已切换到未执行该调整的模拟账号。
- 本阶段没有付费模型、ASR、云服务调用和公开发布，新增采购 0 元。
- 最终后端定向回归 115/115，通过 26 个 Evolve 用例和 89 个上游用例。另有 python-jose 的 utcnow 弃用警告。前端 358/358，TypeScript 和微信构建通过。此数字不代表完整后端测试覆盖率，也不属于 M0–M4 人工标注评测。
- 实验执行时间约 28 分钟（按本机 22:33–23:01 估算，含环境准备与工具等待）。该轮测试发生在接入正式小程序首页之前。


### 视觉评审第二稿

语音入口直接请求录音，结束后先核对转写。原话随记按记录当日计 3 天有效，不推算训练量或长期偏好。使用本地独立浏览器和模拟麦克风播放合成中文样例，验证到三条待确认记录并取消。单测 27/27 通过。首次真实使用仍需浏览器麦克风授权。

湖畔插画由图像生成工具为本次预览创作。标题使用本地 [Long Cang 字体子集](design/long-cang-OFL.txt)，字体和图片均从本机加载。

### 视觉评审第三稿

第三稿的首幅画为《鸢尾花》，后续按顺序轮换。第五稿改为随机轮换。

《晚霞》和《听海》是为预览合成的原创曲目。第三稿默认静音，第五稿已改为默认播放。

画作来源如下，原作页面均标为公有领域。页面按屏幕比例显示局部。

- 梵高 [《鸢尾花》](https://www.wikiart.org/en/vincent-van-gogh/the-iris-1889)，1889，WikiArt。
- 莫奈 [《睡莲》](https://commons.wikimedia.org/wiki/File:Monet_-_Seerosen_1906.jpg)，1906，芝加哥艺术博物馆藏。
- 梵高 [《麦田与柏树》](https://www.metmuseum.org/art/collection/search/436535)，1889，大都会艺术博物馆藏。[数字图像](https://commons.wikimedia.org/wiki/File:Vincent_van_Gogh_-_Wheat_Field_with_Cypresses_-_Google_Art_Project.jpg)来自 Wikimedia Commons。

在本地独立 Chromium 浏览器检查了小屏和桌面布局、换画和页面导航。用模拟麦克风验证了两首音乐的切换、音量调节、录音和恢复播放。中文样例转写得到三条待确认记录，已取消。浏览器对既有录音代码的 ScriptProcessorNode 提示弃用，后续正式接入需单独验证微信真机录音。

### 视觉评审第四稿

[本地交互预览](http://127.0.0.1:18126/?v=4) 使用原有的活动计划查询。今日页按北京时间匹配星期。休息日可看到下一练，点「今天练这套」可临时打开动作和计时器，只影响本次浏览。总计划展示周期、频率、每周组数和按星期安排的动作。确认后的补记按实际训练日期保存，不改排期。教练页等用户主动提问，成长页可在已有记录的动作间切换，记忆页增加分类。

自然声经过音量处理、首尾交叠和 MP3 转码，单曲循环，沿用原有的录音暂停逻辑。素材来源和授权见 [Blanket 音频清单](https://github.com/rafaelmardojai/blanket/blob/master/SOUNDS_LICENSING.md) 和 [Noisekun 音频清单](https://github.com/mateusfg7/Noisekun/blob/main/README.md#sounds)。

- [风吹麦浪](../backend/app/evolve/media/meadow.mp3) 混合 felix.blume 的 Wind（Porrumentzio 编辑）与 Stek59 的 Leaves（Mateus Felipe 编辑）。两段素材均为 CC0，麦浪感来自混音。
- [清泉流水](../backend/app/evolve/media/spring.mp3) 使用 gluckose 的 Stream（CC0）。

在本机 320 × 568、390 × 844 和 1280 × 750 预览。验证了休息日、切换星期、临时训练、计时、手动记录核对、教练提问、记忆筛选和三段自然声切换。播放清泉流水时以模拟麦克风输入中文样例，录音中暂停、结束后恢复。测试草稿已取消。
