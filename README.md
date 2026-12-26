<p align="center">
  <img src="docs/figures/logo-horizontal.svg" width="430" alt="XGrammar Issue Extractor">
</p>

<h1 align="center">自适应掩码缓存与 Issue 证据抽取</h1>

<p align="center">
  《大模型技术基础》课程项目 · 复现 XGrammar §3.1
</p>

| 姓名 | 学号 | 负责模块 |
| --- | --- | --- |
| **何翌闻（组长）** | 241051011 | 主导系统设计、字节级语法匹配与核心解码器开发<br>统筹实验与集成，负责项目网站设计与开发（筹备中） |
| 陈旭枫 | 241276025 | 掩码缓存、消融实验与性能测量 |
| 陈泽昊 | 241051006 | Qwen 模型接入、本地命令行工具与集成测试 |
| 李承垚 | 241098131 | 样本整理、抽取质量评估与复现文档 |

<p align="center">
  <a href="#快速开始">快速开始</a> · <a href="#方法">方法</a> · <a href="#实验结果">实验结果</a> · <a href="docs/REPRODUCTION.md">复现实验</a> · <a href="docs/DESIGN.md">技术设计</a>
</p>

## 从一个乱码文件名说起

把名为 `München` 的报告导出为 CSV，下载的文件却叫 `MÃ¼nchen.csv`。我们请 Qwen 从[这份自编 Issue](examples/issues.jsonl) 里找出复现步骤。它给了两条，其中一条是“下载时应保留报告名”。

![导出文件名乱码的例子。模型把预期结果选进了复现步骤，显式章节能找回两条操作。](docs/figures/issue-example.svg)

我们给原文分块编号，让 Qwen 只输出**实际行为、预期行为、复现步骤**三组编号，再由程序回填原文和字符位置。上例中，模型返回的 `[2, 3]` 符合 JSON 语法，但第 3 段写的是预期结果。加上 `--refine-steps` 后，程序从明确的步骤章节取回 `[1, 2]`，无需再次调用模型。

生成时，我们用语法约束下一步能写什么。为降低每一步的计算开销，我们独立实现了 [XGrammar 论文](https://arxiv.org/abs/2411.15100) §3.1 的自适应 token 掩码缓存，并在 120 份带人工标注的 Docker 报告上分别检查输出结构和证据质量。

## 快速开始

准备 Git、[uv](https://github.com/astral-sh/uv)、C++17 编译器和 CMake 3.18 或更高版本。以下命令适用于 macOS 或 Linux，使用 Python 3.12。先安装核心和测试依赖，**无需模型或外部数据**。

```bash
git clone https://github.com/HEYWEEN/XGrammar-Issue-Extractor.git
cd XGrammar-Issue-Extractor
uv venv --python 3.12
uv pip install '.[test]'
.venv/bin/python -m pytest -q
```

### 试跑两条示例

安装推理依赖，下载并校验约 1 GB 的 Qwen2.5-0.5B-Instruct 权重。已有相同版本的本地模型时，可以跳过下载并替换 `--model-dir`。

```bash
uv pip install 'torch==2.10.0' '.[inference,test,benchmark]'
.venv/bin/python scripts/fetch_qwen.py models/Qwen2.5-0.5B-Instruct
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input examples/issues.jsonl --output results/raw/example.jsonl --device auto
cat results/raw/example.jsonl
```

第一条样例的 `reproduction_steps` 包含下面这段引文。按 Unicode 字符计数，从 0 开始，右端点不含在内。用原始正文切片 `body[59:79]` 就能核对这条引文。

```json
{"id": 2, "start": 59, "end": 79, "text": "2. Export it as CSV."}
```

要复现漫画中的校正，可以单独运行下面的命令。成功记录里的 `step_source` 会标明步骤来自显式章节、模型原选或过滤后的模型选择。校正仅改动复现步骤，命令和日志混排时可能漏掉操作。

```bash
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input examples/issues.jsonl --output results/raw/refined.jsonl \
  --device cpu --cache-policy lazy --refine-steps
```

<details>
<summary><strong>换用自己的 Issue、选择设备与处理失败记录</strong></summary>

输入是 UTF-8 JSONL。每个非空行提供 `id`（非空字符串或整数）、`body`（原始正文），还可附上 `url`。输出保留输入 ID 和行号，三个证据字段分别为 `observed_behavior`、`expected_behavior` 和 `reproduction_steps`。空列表表示没有选出证据。

- `status: ok` 表示结构和引文通过校验，字段归类仍需核对。`needs_review` 记录保留 `line_number` 与 `errors`，后续输入继续处理。退出码 `0` 表示批处理完成，自动化调用仍需检查每条记录。
- `--device auto` 优先使用 CUDA，否则使用 CPU。`--max-input-tokens` 默认为 8192，超出预算的报告整条进入复核。`--max-new-tokens` 默认为 192。
- `--mode` 支持 `adaptive`（默认）、`fixed`、`scan` 和 `prompt`。前两种模式默认用 `--cache-policy eager` 预建缓存。少量输入可用 `lazy` 按需建表。

也可以下载一份公开的 Astropy 报告。最后一行启用真实模型集成测试，检查遇到坏行后能否继续处理下一条输入。

```bash
.venv/bin/python scripts/fetch_example_issue.py data/example.jsonl
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input data/example.jsonl --output results/raw/astropy.jsonl --device cpu
XGRAMMAR_MODEL_DIR=models/Qwen2.5-0.5B-Instruct .venv/bin/python -m pytest -q
```

</details>

## 方法

生成每个 token 前，C++ 匹配器给出当前语法允许的候选集合。Python 将不合法候选的分数置为 `−∞`，Qwen 在剩余候选中贪心选择。会话接受所选 token 后才推进解析状态，单独查询掩码不会改变状态。

![从原文编号到证据回填。缓存与完整栈复查产生逐步掩码，掩码作用于 Qwen logits，接受 token 后更新会话。](docs/figures/method-overview.svg)

### 一个语法节点要存哪些 token？

在本项目的 Qwen 词表上，全扫描每一步都要尝试 151,643 个普通 token。我们把能在当前规则内判定的结果按节点缓存。[缓存编译器](src/native/token_decoder.cpp) 比较接受列表、拒绝列表和位图的字节数，每个节点只存占用最少的一种。需要知道上层规则的 token 单独保存，生成时再查。

![三个示例节点共享 96 个普通 token。允许项少时存接受列表，拒绝项少时存拒绝列表，二者接近时存位图。蓝色键始终进入未决列表。](docs/figures/cache-mechanism.svg)

每把键盘展示 96 个普通 token，位图还要为结束符留一位。左图只需记住两个接受项，两个 32 位编号占 8 字节，少于存储 97 位所需的 13 字节。图中每个节点还要为两个蓝色未决编号另存 8 字节。**自适应的是存储表示**，全量建表和按需建表则决定何时付出构建成本。

### 为什么同一个 token 有时能通过，有时会被拒绝？

Qwen 的一个 token 可以同时写出 `]` 和 `}`。第一个字符结束数组，第二个字符是否合法，取决于[调用这个数组的规则](src/native/grammar.cpp)。在 `observed_behavior` 后还要写逗号和下一个字段。在最后的 `reproduction_steps` 后，右花括号就可以结束整个对象。

![复查 Qwen token 13989。关闭第一个数组后不能立即关闭对象，关闭最后一个数组后可以。](docs/figures/stack-recheck.svg)

运行时，[匹配器](src/native/matcher.cpp) 用完整栈复查未决项，解码器将各活跃路径允许的候选取并集。[模型接口](src/xgrammar_issue/inference.py) 应用掩码，[证据模块](src/xgrammar_issue/evidence.py) 再检查输出编号能否回指原文。完整接口和边界条件见[技术设计](docs/DESIGN.md)。

## 实验结果

`0.3.0.dev2` 在 Apple M4 Max 上使用 Qwen2.5-0.5B-Instruct，CPU FP32、5 线程、单条贪心解码。以下是用 Qwen 词表进行的组件复现，原论文表 3 使用 Llama 词表。详见[实验方案](docs/EXPERIMENTS.md)与[冻结配置](results/course/freeze.json)。

### 缓存节省了多少空间？

在 6,814 个 JSON 前缀和 477 个 Issue 前缀上，固定与自适应缓存各配合两种建表时机，掩码均与全扫描逐位一致，下一 token 和终止状态也一致。

![全量建表时，相对固定表示，JSON 和 Issue 自适应缓存载荷分别减少 70.5% 和 84.8%，两种缓存的热态掩码时间接近。](docs/figures/cache-results.svg)

- **扫描与缓存。** JSON 的平均掩码耗时从 146.184 ms 降至 1.083 ms。这个计时只覆盖掩码计算，模型前向计算另计。
- **固定与自适应。** 两者热态平均耗时接近。自适应表示把 JSON 和 Issue 的缓存有效载荷分别压缩了 **70.5%** 和 **84.8%**，未计入对象和分配器开销。
- **全量与按需。** 权重和词表就绪后，五次冷启动中首条完成时间的中位数从 2.87 秒降到 1.17 秒。60 条批处理只测了一对，分别耗时 85.93 秒和 84.46 秒，暂时保留全量默认值。

### 输出合法，证据就选对了吗？

我们从 BEE 的人工标注中重建了 120 份 Docker 报告，用来评估抽取质量。结构通过要求输出符合三字段格式，完整通过还要求编号和引文有效。步骤指标按原文字符区间的重叠计算，汇总全部报告，保留失败记录。

| 方法 | 结构通过 | 完整通过 | 步骤精确率 | 步骤召回率 | 步骤 micro F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 仅提示 | 36/120 | 33/120 | 8.82% | 20.21% | 0.1228 |
| 约束单轮（默认） | 119/120 | 115/120 | 7.06% | **78.02%** | 0.1294 |
| 约束单轮 + 步骤校正 | 119/120 | 115/120 | 9.49% | 68.72% | 0.1667 |
| 仅按步骤标题提取 | 120/120 | 120/120 | **31.51%** | 23.60% | **0.2698** |

约束解码让更多输出通过结构检查，但默认方案在 47 份没有步骤标注的报告中仍有 45 份误报。校正减少了多选，召回率却下降 9.30 个百分点，因此需要显式开启。仅提取明确步骤章节的规则在这组比较中 F1 最高，却只在 21 份报告中找到了步骤。当前工具适合提供**可回到原文复核的候选证据**。

[完整结果与失败案例](docs/COURSE_RESULTS.md) · [系统计时](results/course/system.json) · [应用指标和配对区间](results/course/test.json) · [历史实验](docs/RESULTS.md)

## 复现与开发

安装测试依赖后，以下命令从归档的计时记录重算系统表，无需下载模型。最后一行没有输出且退出码为 0，表示与仓库保存的结果逐字节一致。应用指标复算、数据准备和重新推理的命令见[复现说明](docs/REPRODUCTION.md)。

```bash
saved=results/course
.venv/bin/python benchmarks/verify_system.py \
  --json "$saved/json.json.gz" --issue "$saved/issue.json.gz" \
  --capture "$saved/cold.json.gz" | cmp - "$saved/system.json"
```

<details>
<summary><strong>代码结构、测试与 C++ 独立构建</strong></summary>

- [src/native](src/native) 实现字节级语法图、解析栈、缓存与 Python 绑定。
- [src/xgrammar_issue](src/xgrammar_issue) 处理原文分块、约束推理、引文校验和 CLI。
- [tests](tests) 和 [benchmarks](benchmarks) 中的测试由 pytest 自动发现。公开样例与模型获取脚本在 [scripts](scripts)。
- 该版本的[干净环境验收](docs/COURSE_RESULTS.md#本次工程验收)记录了仅测试依赖下 69 项通过、3 项跳过，补齐推理和基准依赖并启用模型后 78 项通过。另有独立的 C++ 并发测试。

```bash
uv pip install '.[style]'
.venv/bin/ruff check .
.venv/bin/ruff format --check src/xgrammar_issue tests scripts benchmarks
.venv/bin/clang-format --dry-run --Werror src/native/*.cpp src/native/*.hpp tests/native/*.cpp
cmake -S . -B build -DXGRAMMAR_BUILD_PYTHON=OFF -DXGRAMMAR_BUILD_TESTS=ON
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

</details>

## 参考资料与许可

- Dong 等人的 [XGrammar: Flexible and Efficient Structured Generation Engine for Large Language Models](https://arxiv.org/abs/2411.15100)（MLSys 2025）。项目独立实现其 §3.1，参考的[官方实现](https://github.com/mlc-ai/xgrammar)采用 Apache-2.0。
- 按需编译参考 [XGrammar-2](https://arxiv.org/abs/2601.04426)。开发集试验参考 [DCCD](https://proceedings.mlr.press/v306/reddy26a.html) 的草稿条件解码与 [ImproBR](https://arxiv.org/abs/2604.26142) 的字段检查思路。以上扩展为本项目自行实现。
- 参考评测使用 [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct)。模型卡标注 Apache-2.0。
- [BEE](https://github.com/sea-lab-wm/bee-tool) 提供 Bug 报告结构化方法和[评测标注](https://github.com/sea-lab-wm/bee-tool/tree/master/fse20-evaluation/data)。BEE 代码采用 GPL-3.0，本项目使用作者发布的标注进行评估。
- JSON 重放使用 [NousResearch/json-mode-eval](https://huggingface.co/datasets/NousResearch/json-mode-eval)。数据集版本、样本来源及获取方式见[实验方案](docs/EXPERIMENTS.md)。模型权重和数据正文从各自来源下载。
