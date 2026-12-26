# 证据排名的使用与复验

这条可选路径读取 Qwen 的隐藏层，用三个线性分类器找出原报告中的实际行为、预期行为和复现步骤。原来的 `xgrammar-issue` 仍然运行带语法约束的生成程序。两条路径在[同一批报告](EVIDENCE_RESULTS.md)上比较。新路径不生成 JSON token，输出由程序组装，因此不需要掩码缓存。

## 先用两份样例

在本项目根目录运行，使用 Python 3.12、CMake 3.18 或更高版本及 C++17。复用已有环境时跳过创建环境和下载模型的步骤。下载脚本和[模型来源](../README.md#模型与数据)固定了模型版本。

```bash
uv venv --python 3.12
uv pip install 'torch==2.10.0' '.[inference,test]' 'numpy==2.5.5'
model=models/Qwen2.5-0.5B-Instruct
.venv/bin/python scripts/fetch_qwen.py "$model"
out=$(mktemp -d)
OMP_NUM_THREADS=5 VECLIB_MAXIMUM_THREADS=5 .venv/bin/python -m xgrammar_issue.ranking \
  --model-dir "$model" --head results/ranking/qwen24_structure.npz \
  --input examples/issues.jsonl --output "$out/ranked.jsonl"
cat "$out/ranked.jsonl"
```

输入每行一份 JSON 对象，含非空字符串或整数 `id` 和非空正文 `body`。可带字符串 `url`。模型在本机 CPU 上运行，原文不会作为命令执行。提供一个新的输出文件名，整批处理成功后才创建输出文件。数据格式错误的行带 `needs_review` 和错误码，后续行继续。运行成功退出码为 0，参数错误为 2，模型加载、文件或计算错误会终止执行并返回非零。

成功记录中，三个字段各含若干 `{id,start,end,text}`，按原文顺序排列，`body[start:end]` 必须等于 `text`。编号仅对当前报告和当前切分方式有效，不能拿去索引旧生成器的粗块。`ranking.reproduction_steps` 是已选片段的建议阅读顺序。分数都不足时此字段为空。留空并不保证用户没写步骤。正式实验计算的 300 字覆盖率使用阈值前的全排序，因此与这个日常输出有区别。

## 只想看一份报告时

把一份 UTF-8 正文存为 `issue.md`，无需 JSON 包装。沿用上一节安装的环境、模型路径和分类器，运行下列命令。

```bash
.venv/bin/python -m xgrammar_issue.reading --input issue.md --budget 300 \
  --model-dir "$model" --head results/ranking/qwen24_structure.npz
```

`reading_order` 按推荐阅读顺序给出原文和半开区间。程序按步骤分数排序，在总计 300 个正文字符处停止，最后一段可能只展示前半部分，此时 `partial` 为真。`above_threshold` 表示完整片段是否达到自动抽取阈值。即使没有任何片段达到阈值，程序仍会建议先读哪些句子，此时 `abstained` 为真。阅读建议只用于核查。区间包括原始 CRLF 中的两个字符，读取原文件核对时应保留换行格式。

此[阅读入口](../src/xgrammar_issue/reading.py)在正式比较结束后单独接入，复用已冻结的模型和排序逻辑。已核对全部 301 份归档在三种预算下的引文和长度。用干净环境的 CLI 对 `bee:docker:18469` 重做了一次真实推理，300 字内容、顺序和坐标与归档重建一致。运行下文「只复算指标」中的数据准备命令后，可用已安装推理依赖的环境复查这个案例。

```bash
"$py" - "$work" <<'PY'
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
source = root / "split/docker-issues.jsonl"
with source.open(encoding="utf-8") as stream:
    issue = next(row for row in map(json.loads, stream) if row["id"] == "bee:docker:18469")
(root / "issue.md").write_bytes(issue["body"].encode("utf-8"))
PY
"$py" -m xgrammar_issue.reading --input "$work/issue.md" --budget 300 \
  --model-dir "$model" --head results/ranking/qwen24_structure.npz
```

## 方法对应到代码

| 位置 | 做什么 |
| --- | --- |
| [切分](../src/xgrammar_issue/ranking/candidates.py) | 保留原行、自然句和围栏内代码的坐标。每段最多 240 个 Python 字符，长行优先按空格切分。保留标题作为候选，因此可能误把标题选作步骤。 |
| [编码](../src/xgrammar_issue/ranking/encoder.py) | 各段单独分词，用换行 token 连接，依次装入不超过 1,024 token 的窗口。窗口间清空上下文，窗口内共享因果前向计算。拼接每段的均值向量和末 token 向量，得到 1,792 维表示。第 24 层取模型返回的最终归一化状态。 |
| [结构](../src/xgrammar_issue/ranking/signals.py) | 15 个共享特征表示章节、列表、命令、操作动词、触发描述、报错、位置、上下文等。英语线索占主导。 |
| [训练与选阈值](../benchmarks/rank_fit.py) | 每段至少一半字符落在该字段的标注并集内即为正类。一段可有多个正标签。训练集逐维标准化，截到 ±8，逐行归一化为长度 3，可再拼接结构特征。三组二元逻辑回归均用平衡类别权重、L2 正则和 L-BFGS。开发集按不同分数间隙扫描阈值，相同分数不可拆开。 |
| [对照](../benchmarks/rank_metrics.py) | 操作规则为章节加 5 分，动作和命令各加 3 分，列表和触发线索各加 2 分，日志减 3 分，预期语气减 1 分。至少 2 分才选中。另有首块、标题、纯章节和章节回退首块四种规则。轻量监督模型共用同一组标签、结构特征及阈值算法。TF-IDF 叠加词 1–2 元组和词内字符 3–5 元组，分别最多 30,000 维，各乘 2。 |
| [输出](../src/xgrammar_issue/ranking/model.py) | 使用同一套原文回指及记录协议。NPZ 仅含训练得到的线性参数、标准化统计量、阈值和格式标识等，不启用 pickle。核对本地 Qwen 文件指纹。 |

最终使用的模型有人工标注监督。删除结构特征可以测量单独使用 Qwen 表示的效果。去掉隐藏层、保留词和字符特征，用于检验同样的监督数据能解释多少增益。方法依据及判据见[预先约定的方案](EVIDENCE_PLAN.md)。

## 只复算指标，无需模型

以下命令从项目根目录启动，复用已有环境时略过第一行。需要上游的 [BEE 标注包](https://github.com/sea-lab-wm/bee-tool/tree/master/fse20-evaluation/data)。已有文件可直接复制到 `"$work/data/bee-labels.zip"` 并跳过下载。脚本会核对压缩包、数据划分、源码、分类器和开发记录的摘要。

```bash
uv venv --python 3.12
uv pip install '.[test]' 'numpy==2.5.5'
set -e
py=.venv/bin/python
work=$(mktemp -d)
mkdir -p "$work/data"
curl -fL --retry 3 -o "$work/data/bee-labels.zip" \
  https://raw.githubusercontent.com/sea-lab-wm/bee-tool/master/fse20-evaluation/data/1_data_nimbus_labeled_with_desc.zip
"$py" benchmarks/prepare_bee.py --archive "$work/data/bee-labels.zip" \
  --output-dir "$work/data/original"
"$py" benchmarks/prepare_bee.py --archive "$work/data/bee-labels.zip" \
  --exclude-dir "$work/data/original" --output-dir "$work/data/frozen" \
  --seed 20261225 --development 40 --test 120
"$py" benchmarks/rank_data.py "$work/data" "$work/split"
"$py" benchmarks/rank_study.py verify "$work/split" results/ranking
```

核对成功时会打印主模型和验收结果，退出码为 0。复算从分数和原文坐标重建选段、重跑规则、核查引文、计算全部分组与配对区间，并与 `results.json` 比较。输入标注和原文不会写进仓库。需要重做模型推理才能检验分数本身。跨机器重训的浮点数可能有细小差别。

## 从头训练和推理

接着上面的 `work`、`py` 变量，先按开头的命令准备模型。这里使用新的结果目录。开发、冻结、推理、计分各自有独立入口。开发特征约数百 MB，保留在临时目录。

```bash
uv pip install 'torch==2.10.0' '.[inference,test,benchmark,style]' -r requirements-rank.txt
export OMP_NUM_THREADS=5 VECLIB_MAXIMUM_THREADS=5 OPENBLAS_NUM_THREADS=1
export TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1
model=models/Qwen2.5-0.5B-Instruct
"$py" benchmarks/rank_features.py "$model" "$work/split" "$work/check" --smoke
"$py" benchmarks/rank_features.py "$model" "$work/split" "$work/features"
"$py" benchmarks/rank_fit.py "$work/split" "$work/features" "$work/fit"
study=benchmarks/rank_study.py
dest="$work/study"
"$py" "$study" freeze "$work/split" "$dest" --fit "$work/fit"
"$py" "$study" smoke "$work/split" "$dest" --model "$model"
"$py" "$study" run "$work/split" "$dest" --model "$model" > "$dest/run.log"
"$py" "$study" score "$work/split" "$dest"
"$py" "$study" verify "$work/split" "$dest"
XGRAMMAR_MODEL_DIR="$model" "$py" -m pytest -q
```

`freeze` 要求目标目录不存在。正式推理时重新拟合轻量模型并核对参数摘要，再处理三个确认项目。每份报告保留片段坐标、候选分数和耗时。原约束生成仅用于 Docker，归档保留生成的引用与错误码。详细计时口径见[配置](../results/ranking/freeze.json)。课程第一阶段使用的文件和[原源码校验清单](../results/course/source.sha256)仍然保留，排名入口只增加模块。
