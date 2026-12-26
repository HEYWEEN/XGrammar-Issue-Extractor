# 实验方案

0.3.0.dev2 的[复跑说明](REPRODUCTION.md)和[正式结果](COURSE_RESULTS.md)覆盖新增的步骤校正、五种掩码配置和 120 条新测试报告。下文保留历史实验与公用数据准备流程。旧 60 条只用于诊断和复测。

## 缓存消融

要回答的问题是：在同样的语法和输出前缀下，预计算能减少多少运行时匹配，自适应表示又能节省多少缓存空间？

- 用论文采用的 [NousResearch/json-mode-eval](https://huggingface.co/datasets/NousResearch/json-mode-eval) 的 `completion` 作为真实重放序列，固定数据和 tokenizer 版本，并记录有效样本数。
- 三种版本共用同一套语法、词表、匹配器、前缀和测试机器。性能计时前验证允许 token 集合和结束状态逐步相同。缓存构建时间单独计量，预热后重复测量并保留原始记录。
- 报告每 token 掩码生成耗时、构建时间、缓存载荷字节数和运行时复查的 token 数。说明计时是否包含应用掩码，以及 CPU、编译选项和重复次数。
- 原文表 3 使用 Llama-3.1 8B 的词表和通用 JSON 语法，在启用节点合并后加入缓存，平均掩码生成时间从 38.280 ms 降到 0.154 ms。本项目在共享语法图上用 Qwen 词表重放参考输出，并增加固定表示缓存作为空间对照。见 [XGrammar §4.3](https://arxiv.org/html/2411.15100#S4.SS3)。

正确性门槛是覆盖测试内掩码逐位一致、结束符在合法位置放行、已完成的请求通过独立 JSON 校验。遇到分歧时定位到具体前缀和 token，再报告性能结果。

## Issue 抽取评估

- 以 BEE 作者发布的 [FSE 2020 标注压缩包](https://github.com/sea-lab-wm/bee-tool/tree/master/fse20-evaluation/data)作为语义参考。同一归档的 SHA-256 为 `3c318f2347634200d3d27b8f562a5305a7417c744d9c2ca109d3f55ac8330123`。筛掉标为非 Bug 的 Docker 报告，按已标注的句子和段落重构正文，投影 `ob`、`eb`、`sr` 标签到字符区间。根据种子 `20261201` 从 336 个可用报告中选 15 条开发、60 条测试。结果适用于这批带标注的重构文本。
- [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) 的 `problem_statement` 和 GitHub API 的 Issue 正文用于 CLI 运行与原文定位核对。原计划评估的 [Bruno 等人的标注包](https://arxiv.org/html/2607.09553) 在服务器请求时返回 HTTP 403，因此使用上面已验证可用的人工标注作为替代。
- 比较 Markdown 标题提取、同一 Qwen 的仅提示词输出和同一 Qwen 加约束解码。两种模型方式使用同一输入、提示、输出预算和后处理。记录单条与批处理耗时、格式通过率、证据可定位率，以及实际行为、预期行为、复现步骤各自的精确率与召回率。超长、截断与失败纳入总数。
- 标题基线匹配预设的英文标签，覆盖纯文本、粗体及 Markdown 标题，并跳过代码块内的标签。字段存在指标按记录统计有无候选和有无标注。字符重叠指标先合并同一字段内重叠区间，再跨报告汇总预测字符、人工标注字符及交集字符。分母为零时指标为 `null`。引用未知 ID 单独计数，格式指标仍按字段和数据类型计算。
- 本轮比较程序的处理时间和抽取质量。人工复核能否省时留待单独的受试实验。

## 复跑材料

保留实验命令、软件和模型版本、样本清单、机器信息及逐条原始测量。提交仓库保留小型样例、下载脚本和必要结果表，模型及数据缓存放在 Git 忽略目录。

## 实验入口

按 README 建立环境。仅复核应用指标时安装 `.[test]` 并下载 BEE 文件即可。真实推理与词表重放需要安装对应依赖和模型。下面是两个评估源文件的获取方式。若 Hugging Face 下载超时，可将数据地址中的 `huggingface.co` 换为 `hf-mirror.com`，并核对同一文件摘要。

```bash
mkdir -p data
curl -fL --retry 3 -o data/json-mode-eval.parquet \
  https://huggingface.co/datasets/NousResearch/json-mode-eval/resolve/312078d/data/train-00000-of-00001.parquet
curl -fL --retry 3 -o data/bee-labels.zip \
  https://raw.githubusercontent.com/sea-lab-wm/bee-tool/master/fse20-evaluation/data/1_data_nimbus_labeled_with_desc.zip
shasum -a 256 data/json-mode-eval.parquet data/bee-labels.zip
```

### 从存档复核应用结果

```bash
.venv/bin/python benchmarks/prepare_bee.py \
  --archive data/bee-labels.zip --output-dir data/bee-splits
.venv/bin/python benchmarks/verify_reference.py --data-dir data/bee-splits
```

校验程序先核对测试正文与标注的摘要，再按 ID 和区间重建引文，重跑标题规则，并将三种方法的计数和全部字段指标与存档比较。发现不匹配即报错。模型预测来自归档，复核不生成新的模型输出。

### 重放和重新推理

以下命令使用上一步生成的划分。仅跑标题规则时可以移除 `--model-dir` 并指定 `--modes headings`。CPU 评估使用 `--device cpu`。

```bash
.venv/bin/python benchmarks/replay_masks.py \
  --model-dir models/Qwen2.5-0.5B-Instruct \
  --traces data/json-mode-eval.parquet --repeats 3 \
  --output results/raw/mask-replay.json
.venv/bin/python benchmarks/evaluate_issues.py \
  --model-dir models/Qwen2.5-0.5B-Instruct \
  --input data/bee-splits/test-issues.jsonl \
  --gold data/bee-splits/test-gold.jsonl \
  --device cuda --output-dir results/raw/bee-test
```

论文重放文件的 SHA-256 为 `094f4b6f4ed497786720efd41bfeadf2f87cdc916ec0858376a475ea349732c5`。基准先预热一遍，再按轮次轮换各方法的计时顺序。每一步比较全词表位掩码并核对实际参考 token 可被接收，两项检查都在计时区间外。应用脚本保留三个方法的逐条输出和聚合指标。0.2.0 的应用计时覆盖内存中的单条抽取，排除 JSONL 读写与序列化。服务器旧版的模型路径包含 JSONL 往返转换，比较新旧耗时需要在相同计时边界下重测。

全量重放需要对 6,814 个前缀执行预热和三轮计时。快速检查可加 `--limit 3 --repeats 1`，对前三条参考输出比较 280 个前缀。

## 0.3.0.dev1 本机复验

以下命令从仓库根目录运行，沿用上面的模型和数据下载步骤。新建目录保存结果，保留旧归档。环境变量 `OMP_NUM_THREADS=5` 和 `VECLIB_MAXIMUM_THREADS=5` 用于本轮 CPU 试验。记录硬件和本机负载，做正式计时时请单独运行各个实验。

### 数据划分和离线复算

原始 15 条开发、60 条测试用于回归。新划分先排除这 75 条，按 NFKC、大小写归一和空白切词构造连续五词集合，Jaccard 相似度至少 0.85 时只保留先出现者。336 条 Docker 报告中，本次未额外剔除近重复项。新种子先抽取 120 条测试，再抽取 40 条开发，其余留作备用。原文与字符坐标保持原样。样本编号和文件摘要见[划分清单](../results/local/split.json)。

```bash
.venv/bin/python benchmarks/prepare_bee.py --archive data/bee-labels.zip \
  --output-dir data/bee-splits
.venv/bin/python benchmarks/prepare_bee.py --archive data/bee-labels.zip \
  --exclude-dir data/bee-splits --output-dir data/bee-frozen \
  --seed 20261225 --development 40 --test 120
.venv/bin/python benchmarks/verify_local.py \
  --previous data/bee-splits --frozen data/bee-frozen
```

`verify_local.py` 从两份压缩的逐前缀记录重算掩码时间、复查次数与载荷汇总，从开发集原文、标注和预测区间重算模型的结构计数、引文位置、字段存在和字符重叠指标。只需安装测试依赖。它不调用模型，也不评分新测试集。

### 真实轨迹、建表与预热

先安装 README 中的推理和基准依赖。捕获程序用同一个模型分别为两种策略建立新解码器，首次运行完整批次，后续交替顺序仅重复第一条。每次都比较生成的原始 token 和错误信息。使用可进入生成的报告，避免把预处理失败计为首条结果。首条延迟从模型和词表就绪、准备构造解码器时开始，包含流式观测开销。预热实验从开发轨迹中选取实际访问且构建最慢的 K 个节点，测量另一批轨迹上的同步建表和掩码查询。

```bash
export OMP_NUM_THREADS=5 VECLIB_MAXIMUM_THREADS=5
model=models/Qwen2.5-0.5B-Instruct
out=results/raw/local
mkdir -p "$out"
.venv/bin/python benchmarks/capture_issues.py --model-dir "$model" --device cpu \
  --input data/bee-splits/development-issues.jsonl --repeats 1 --output "$out/dev.json"
.venv/bin/python benchmarks/capture_issues.py --model-dir "$model" --device cpu \
  --input data/bee-splits/test-issues.jsonl --repeats 5 --output "$out/old60.json"
.venv/bin/python benchmarks/prewarm.py --model-dir "$model" --profile "$out/dev.json" \
  --traces "$out/old60.json" --counts 0 5 10 --repeats 3 --output "$out/prewarm.json"
.venv/bin/python benchmarks/replay_masks.py --model-dir "$model" --grammar issue \
  --traces results/local/dev-traces.json --include-lazy --repeats 3 --output "$out/issue.json"
.venv/bin/python benchmarks/replay_masks.py --model-dir "$model" --grammar json \
  --traces data/json-mode-eval.parquet --include-lazy --repeats 3 --output "$out/json.json"
```

最后两条会逐位比较全扫描与四种缓存配置，完整扫描耗时较长。快速检查加 `--limit 3 --repeats 1`。完整重放的 `scan_mask_and_state_sha256` 应与[汇总表](../results/local/mask-summary.json)相应语法一致。摘要按样本和 token 顺序，依次写入掩码原始字节、接受该 token 后的 `can_end` 与 `terminated` 两个布尔字节。Issue 轨迹保留真实停止符，达到长度上限不会人为补 EOS。

### 单轮与草稿对照

每次为 `study_issues.py` 指定新输出目录。下例使用上面的 shell 变量。每个目录包含具体提示配置、逐条结果、草稿、失败原因、耗时和汇总。原始文字只留在本地。

```bash
.venv/bin/python benchmarks/study_issues.py --model-dir "$model" --device cpu \
  --input data/bee-splits/development-issues.jsonl --gold data/bee-splits/development-gold.jsonl \
  --output-dir "$out/single" --variants original plain guided guided_sections sections replace_example relabel prompt prompt_plain
.venv/bin/python benchmarks/study_issues.py --model-dir "$model" --device cpu \
  --input data/bee-splits/development-issues.jsonl --gold data/bee-splits/development-gold.jsonl \
  --output-dir "$out/draft" --base plain --variants plain presence evidence free budget
.venv/bin/python benchmarks/study_issues.py --model-dir "$model" --device cpu \
  --input data/bee-frozen/development-issues.jsonl --gold data/bee-frozen/development-gold.jsonl \
  --output-dir "$out/extra" --variants original plain
```

`original` 对应 CLI 默认提示。以不含示例的 `plain` 为基础，`guided` 加字段判据，`sections` 加标题，`guided_sections` 同时加两者。`replace_example` 替换示例数字，`relabel` 反转相同十进制位数的编号并在评分前映回原编号。`prompt` 和 `prompt_plain` 关闭掩码。两轮方案共享指定的 `--base`，`free`、`presence`、`evidence` 分别生成自由摘要、字段存在判断和字段证据草稿。单轮使用 192 token，草稿另给 96，`budget` 为总上限相同的 288 token 单轮对照。每组同时报告首块和标题规则。失败保留在总数内。
