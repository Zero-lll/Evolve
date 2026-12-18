# 如何复核 V2 实验

先阅读 [方法与实际数据](../docs/evaluation/README.md)。本目录只含合成语料、程序与原始结果。基线代码为 8f755c8，评测集在 e499f65 冻结。所有实验从仓库根目录启动。部分脚本使用固定结果文件名，请在本机单独检出或副本中复现，避免覆盖第一次运行数据。不要把标准答案或用户数据放入服务镜像。

## 环境和权重

使用 [本地环境](../docs/getting-started.md) 的 Python 3.13、PostgreSQL 16 与 vector。准备仅用于合成实验的 `evolve_lab` 并在 public 安装 vector。回放会新建随机 schema 并在结束后删除。用户变量需替换，模型密钥留空，不启用远程模型。

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt -r backend/requirements-evolve.txt
python -m pip install --only-binary=:all: --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu -r experiments/requirements.txt
$env:PYTHONUTF8='1'
$env:PYTHONPATH="$PWD\backend;$PWD"
$env:DATABASE_URL='postgresql+asyncpg://USER:PASSWORD@127.0.0.1:5432/evolve_lab'
$env:SECRET_KEY=python -c "import secrets; print(secrets.token_hex(32))"
$env:DEEPSEEK_API_KEY=''
$env:EMBEDDING_API_KEY=''
$env:EVOLVE_PLAN_PROPOSALS='true'
$env:AGENT_ASYNC_WORKER_ENABLED='false'
python scripts/fetch_evolve_models.py
python experiments/generate.py
```

没有适配 CPU 的 llama-cpp wheel 时，可在另一个环境编译相同版本或只跑回放和检索，后者不依赖生成模型。BGE 与 Paraformer 使用仓库[下载和校验脚本](../scripts/fetch_evolve_models.py)。生成与多语言对照额外使用以下本地文件。下载后用 `Get-FileHash -Algorithm SHA256` 核验。模型文件不随 Git、镜像和源码包分发。

| 放在 .venv/models 下的文件 | 固定来源 | SHA-256 |
|---|---|---|
| qwen.gguf | [Qwen2.5 0.5B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf) | `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` |
| multi.json | [MiniLM tokenizer](https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/2c4055b12046f11709e9df2c122e59ffbdc2f900/tokenizer.json) | `b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441` |
| multi.onnx | [MiniLM 量化权重](https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/2c4055b12046f11709e9df2c122e59ffbdc2f900/onnx/model_quantized.onnx) | `66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc` |

## 复跑顺序

[生成器](generate.py)核对既有内容，[指纹](data/freeze.json)由所有回放入口复核。每个 split 的 events 与 gold 分文件，身份不同。运行时以服务源码位置控制比较版本。先用历史快照，后恢复当前代码的 PYTHONPATH。

```powershell
git archive --format=zip -o .venv/reference.zip 8f755c8 backend
Expand-Archive .venv/reference.zip .venv/v2-base -Force
$env:PYTHONPATH="$PWD\.venv\v2-base\backend;$PWD"
python experiments/replay.py baseline pilot
python experiments/replay.py baseline dev
python experiments/replay.py baseline test
python experiments/extract_eval.py baseline
python experiments/extract_eval.py extract_llm --llm
python experiments/extract_eval.py extract_tuned --llm --tune
python experiments/transfer.py base

$env:PYTHONPATH="$PWD\backend;$PWD"
python experiments/replay.py verified test
python experiments/extract_eval.py local
python experiments/transfer.py local
python experiments/retrieval.py dev
python experiments/retrieval.py test
python experiments/ablate.py dev
python experiments/ablate.py test
python experiments/focus.py
python experiments/report.py
```

使用相同归档方法，把 8f755c8 分别替换为 3e041cd、41e1b04、2dff5fc，可运行 `replay.py round1 dev`、`round2 dev`、`round3 dev`。R1 抽取用 `extract_eval.py round1`。原始 R3 验收使用 2dff5fc 版脚本与模块，结果为 `final_test.json`。其周报引用未映射到动作，后补的映射只用于 verified，原文件仍保留。封存题只用于报告，附加提示实验仅读 dev。比较跨运行耗时时，需注明模型缓存、线程、后台进程和数据库表统计。

## 语音、资源与重启

Windows PowerShell 的 System.Speech 使用本机中文合成音色。先生成 WAV，再运行分析。在没有语音包的系统上，可以直接查阅离线结果。带 `--idle` 的文件标记停止并发生成后的复测，不能据此推断 CPU 完全空闲。所有 ANALYZE 仅作用于本次实验 schema。

```powershell
powershell.exe -NoProfile -File experiments/speech.ps1
python experiments/profile_lab.py
python experiments/profile_lab.py --idle
python experiments/profile_lab.py --analyze
python experiments/profile_lab.py --analyze --repeat
```

启动 [合成 H5](../docs/getting-started.md#showcase) 后可运行 `python experiments/smoke.py`。进程持久性检查在第二个终端配置同一专用 `evolve_showcase` 数据库、`EVOLVE_SYNTHETIC=true`、`EVOLVE_H5_DIR` 指向本地 H5 静态目录，设置独立的 SECRET_KEY，清空外部服务凭证并运行 `python experiments/restart.py`。它只在两个本地测试进程间传递一次性合成账号的 ID，不存储登录凭证。

[审计](audit.py)读取基线 Git 对象。[候选元数据](results/sources.json)由可选联网脚本 [sources.py](sources.py) 读取公开资料，HEAD 及分发版本会随时间变化。离线复现无需执行。结果按阶段保存在 [results](results)，完整自动化验证命令见[运行指南](../docs/getting-started.md#tests)。
