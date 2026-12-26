# 复现步骤的报告级判断与上下文选择

从项目根目录运行。本阶段沿用[原排名器](EVIDENCE_REPRODUCTION.md)的切分、Qwen 权重、分类头和引用协议。安装包中添加了可选模块 `xgrammar_issue.steps`。更新源码后重新安装到环境，不会改变 `xgrammar-issue`、`xgrammar_issue.ranking` 或 `xgrammar_issue.reading` 的用法。

[预先约定的验收规则](STEP_PLAN.md) · [完整结果](STEP_RESULTS.md) · [冻结配置](../results/steps/freeze.json)

## 运行自己的 Issue

使用 Python 3.12、CMake 和 C++17。已有虚拟环境和本地模型时跳过创建和下载，使用自己的模型路径。只做推理时无需 scikit-learn。

```bash
uv venv --python 3.12
uv pip install 'torch==2.10.0' 'numpy==2.5.5' '.[inference]'
py=.venv/bin/python
model=models/Qwen2.5-0.5B-Instruct
"$py" scripts/fetch_qwen.py "$model"
export OMP_NUM_THREADS=5 VECLIB_MAXIMUM_THREADS=5 TOKENIZERS_PARALLELISM=false
work=$(mktemp -d)
"$py" -m xgrammar_issue.steps --model-dir "$model" \
  --base results/ranking --parameters results/steps/parameters.json \
  --input examples/issues.jsonl --output "$work/decisions.jsonl"
cat "$work/decisions.jsonl"
```

输入是 UTF-8 JSONL，每行含字符串或整数 `id`、正文 `body` 和可选的 `url`。替换 `--input` 即可处理自己的报告。输出路径必须是新文件。成功退出码为 0，参数错误为 2，模型或 I/O 故障导致整批失败且退出码非零。输入行有问题时单独标为 `needs_review`，保留错误码并继续处理后续行。成功记录中保留三个字段、每段在原文的半开区间、原文和阅读顺序。数值编号仅在本条报告的本次切分内有效。

| 成功记录中的 `step_decision` | 如何处理 |
| --- | --- |
| `selected` | 至少一个片段过线。逐条查看 `reproduction_steps`，将 `body[start:end]` 和 `text` 对照。 |
| `below_report_threshold` | 整篇缺少足够证据，步骤留空。仍可核查其余两字段，必要时按[阅读顺序](EVIDENCE_REPRODUCTION.md#只想看一份报告时)人工复查。 |
| `below_span_threshold` | 整篇通过，但没有单段达到阈值。此时也不要断言用户未写复现步骤。 |

无论有无步骤，实际行为与预期行为沿用原排名器。输出只引用原文，程序不会执行其中的命令。不要把建议阅读的前 300 个字符自动复制到步骤字段。

## 实现与边界

- [折外分数](../benchmarks/step_folds.py)把 11 个训练项目分成五组。每次用其余组训练基分类器，再给本组打分。Qwen 的标准化和轻量模型的词表在各自训练折内拟合。这样训练第二层时不会看到基分类器在自己训练样本上的回代分数。
- [上下文](../src/xgrammar_issue/steps/context.py)读取第 16 层及第 24 层各三个原始分数。报告信号包括前几名的分数、相邻高分、长度、操作及日志线索。片段信号还包括前后一两段的分数和段落边界。报告间不传递上下文，邻段只是线索，不会无条件拼入引文。
- [训练](../benchmarks/step_fit.py)用折外结果分别拟合报告和片段分类器。前者预测是否存在步骤标注，后者以覆盖至少一半片段字符为正例，用字符长度平方根加权。两个阈值在开发集联合选择。主模型采用两个正则化逻辑回归，训练脚本还评估了小型单隐层分类器。训练过程会将导出的 NumPy 推理结果与 scikit-learn 输出逐项比对。
- [线上决策](../src/xgrammar_issue/steps/extractor.py)每个窗口只对基础模型做一次前向。先用原头打分，再用[报告和片段分类器](../src/xgrammar_issue/steps/decision.py)决定是否保留步骤。分类器参数保存为 JSON，基础模型文件和两套分类头校验摘要。阈值对应未校准的分数，不能解释为成功概率。
- [复算](../benchmarks/step_report.py)从原始分数重建新旧预测，检查另外两字段完全相同，并按原文坐标复核。评测用到标签，推理入口不读取标签。一次正式比较还会计算额外对照和消融，执行日志中的项目耗时不能代替单个用户的响应时间。

## 离线复算

先按[排名实验的数据准备](EVIDENCE_REPRODUCTION.md#只复算指标无需模型)生成 `$work/data` 和 `$work/split`。这里的 `$work` 是该节创建的临时目录。复算无需下载 Qwen。保留上一轮原始拆分及模型头。请在当前项目版本执行，冻结清单中的源码变化会触发校验失败。

```bash
set -e
uv pip install '.[test]' -r requirements-rank.txt
py=.venv/bin/python
"$py" benchmarks/step_data.py "$work/data" "$work/split" "$work/fresh"
"$py" benchmarks/step_study.py verify "$work/split" results/steps --split "$work/fresh"
```

正常完成会打印各项判定，并以 0 退出。`accepted` 为整体采用判据，和复算成功与否是两个问题。Docker 的基础分数复用[旧归档](../results/ranking/docker.json.gz)。新项目的压缩文件只存坐标、分数、运行计数和报告 ID，不含正文。脚本核对文件摘要、重建标注、计算各项目及汇总指标，并检查与[存档表](../results/steps/results.json)一致。

## 从头训练与评测

从上文数据准备之后继续，使用与首节相同的模型和线程配置，目录均用新路径。已有完全相同的原始训练和开发特征时，复用 `$work/features` 即可。正式验证应在选择模型、锁定参数后进行，不得用新项目选阈值。

```bash
set -e
uv pip install 'torch==2.10.0' '.[inference,test,style,benchmark]' -r requirements-rank.txt
export OMP_NUM_THREADS=5 VECLIB_MAXIMUM_THREADS=5 OPENBLAS_NUM_THREADS=1
export TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1 PYTHONHASHSEED=0
model=models/Qwen2.5-0.5B-Instruct
"$py" benchmarks/rank_features.py "$model" "$work/split" "$work/features"
"$py" benchmarks/step_folds.py "$work/split" "$work/features" "$work/folds"
"$py" benchmarks/step_fit.py "$work/split" "$work/folds" "$work/parameters.json"
study=benchmarks/step_study.py
dest="$work/new-study"
"$py" "$study" freeze "$work/split" "$dest" --parameters "$work/parameters.json"
"$py" benchmarks/step_data.py "$work/data" "$work/split" "$work/new-projects"
"$py" "$study" capture "$work/split" "$dest" --model "$model" --split "$work/new-projects"
"$py" "$study" score "$work/split" "$dest" --split "$work/new-projects"
"$py" "$study" verify "$work/split" "$dest" --split "$work/new-projects"
XGRAMMAR_MODEL_DIR="$model" "$py" -m pytest -q
```

`capture` 只读取新项目正文，每项目写入一个临时文件，完成后改名。中断后原命令跳过已完成的项目，最后统一复算。重做推理的计时、压缩包摘要和不同数值库下的浮点结果可能变化。训练数据和模型保存在仓库外或本地忽略目录。不要将含真实问题描述的临时文件提交到公开仓库。
