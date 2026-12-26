<p align="center">
  <a href="https://heyween.github.io/XGrammar-Issue-Extractor/"><img src="docs/figures/logo-horizontal.svg" width="430" alt="XGrammar Issue Extractor"></a>
</p>

<h1 align="center">XGrammar 自适应掩码缓存的复现<br>及其在 GitHub Issue 信息抽取中的应用</h1>

<p align="center">《大模型技术基础》课程项目</p>

<p align="center">
  <a href="README.en.md"><img src="docs/badges/read-in-english.svg" alt="Switch to English" height="22"></a>
  <a href="https://heyween.github.io/XGrammar-Issue-Extractor/"><img src="docs/badges/website-zh.svg" alt="项目网站与在线演示" height="22"></a>
</p>

| 组员与学号 | 论文调研与方案设计 | 工程实现与实验分工 |
| --- | --- | --- |
| **何翌闻**<br>（组长）<br>241051011 | 组织选题调研与候选论文筛选，主导 XGrammar 原论文研读，确定核心复现范围、应用场景和实验方案。 | 主导系统架构设计，实现字节级语法匹配与解析栈，统筹模块集成、实验分析及项目交付。负责项目网站设计与开发。 |
| **陈旭枫**<br>241276025 | 筛选结构化生成与掩码缓存相关论文，梳理 XGrammar 的消融实验，设计固定表示、自适应表示和按需建表的对照。 | 实现缓存条目构建与未决 token 复查，编写前缀重放基准，逐位核对掩码，测量缓存载荷、建表时间与逐步解码开销。 |
| **陈泽昊**<br>241051006 | 整理约束解码与草稿辅助生成文献，比较模型接入方案，梳理 Qwen 分词规则及跨 token 的字节处理方式。 | 负责 Qwen 和 Transformers 接入、词表映射及逐步掩码应用，开发本地批处理工具，测试生成截断、异常输入和多条报告的连续处理。 |
| **李承垚**<br>241098131 | 检索并整理缺陷报告信息抽取与质量评估文献，比较公开数据集和标注规范，确定三个字段的含义、规则基线与评价指标。 | 负责 BEE 报告重建、标注区间映射和数据划分，计算各字段指标与配对置信区间，整理误选、漏选案例和复现实验文档。 |

<p align="center">
  <a href="#项目动机">动机</a> ·
  <a href="#项目概述">项目概述</a> ·
  <a href="#任务与示例">任务与示例</a> ·
  <a href="#方法与实现">方法与实现</a> ·
  <a href="#实验结果">实验结果</a> ·
  <a href="#证据排名与拒答">证据排名与拒答</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#项目结构">项目结构</a> ·
  <a href="#实验复现">实验复现</a>
</p>

## 项目动机

用户在 GitHub Issue 里常把触发故障的操作和事后的排查过程写在一起。我们希望大模型能分清两者，把相关原文整理成结构固定的 JSON，方便程序批量处理，也方便维护者逐句核对。我们选择复现 XGrammar 的自适应掩码缓存，研究如何在约束输出格式的同时减少反复扫描词表的开销。

## 项目概述

我们用 C++17 复现了 [XGrammar](https://arxiv.org/abs/2411.15100) 论文第 3.1 节的**自适应 token 掩码缓存**，在 Python 中接入 Qwen2.5-0.5B-Instruct，开发了一个 [GitHub Issue 抽取工具](#快速开始)。给定一份缺陷报告，工具会摘出复现步骤、实际行为和预期行为，并标出每段引文在正文中的位置。

生成 JSON 时，解码器用一张掩码标出当前语法允许的 token。如果每一步都扫描 Qwen 词表里的 15 万多个候选，就会反复做相同的判断。我们缓存单条规则能确定的结果，只复查依赖外层规则的候选。重放 7,291 个前缀时，缓存与全词表扫描给出的掩码逐位一致。在 Issue 语法下，生成一张掩码的平均用时从 **22.748 ms 降至 0.748 ms**。与固定位图相比，自适应存储将通用 JSON 和 Issue 两套语法的缓存载荷分别减少了 **70.5%** 和 **84.8%**。

抽取时，程序给原文片段编号，Qwen 将选中的编号填入三个字段，程序再按编号取回引文。在 120 份 Docker 报告中，仅用提示词时有 36 份输出符合规定的 JSON 结构，启用约束解码后增至 **119 份**。

对于没有单列复现步骤的报告，我们还希望从正文里找出触发故障的操作。我们用冻结的 Qwen 编码原文，结合章节和列表等特征训练了[证据排名器](#证据排名与拒答)。在另一组 101 份 Docker 报告上，排名器抽取复现步骤的字符级 F1 为 **0.4463**，五种规则中最高为 **0.3048**。

## 任务与示例

要复现一条 Issue 里描述的故障，维护者需要知道用户做了什么、程序实际出现了什么现象，以及用户原本期望什么结果。抽取工具从正文里选出能回答这三个问题的原文片段。报告没提到的内容用空列表 `[]` 表示。

[示例文件](examples/issues.jsonl)的每一行是一条 Issue。第一条的 `id` 为 `export-utf8`，下面是它的 `body` 原文。

```markdown
### Steps to reproduce
1. Create a report named ‘München’.
2. Export it as CSV.

### Expected behavior
The download should preserve the report name.

### Actual behavior
The filename is MÃ¼nchen.csv.
```

用户创建了一份名为 `München` 的报表，导出 CSV 后，文件名变成了 `MÃ¼nchen.csv`。默认模式下，程序跳过三个 Markdown 标题，只把四段正文和编号交给 Qwen。第 1、2 段是两条操作，第 3 段写预期结果，第 4 段写实际结果。

| 字段 | 原文含义 | 应选编号 | 默认结果 | 启用 `--refine-steps` |
| --- | --- | --- | --- | --- |
| 实际行为 `observed_behavior` | 文件名变成 `MÃ¼nchen.csv` | `[4]` | `[1]` | `[1]` |
| 预期行为 `expected_behavior` | 下载后保留原报表名 | `[3]` | `[]` | `[]` |
| 复现步骤 `reproduction_steps` | 创建报表，再导出 CSV | `[1, 2]` | `[2, 3]` | `[1, 2]` |

[命令行工具](#用-qwen-抽取示例报告)按编号取回原文。下方是两种模式都选中的第 2 段。用 `body[59:79]` 就能从原始正文中取出同一句话，标题和换行都计入字符位置。

```json
{"id": 2, "start": 59, "end": 79, "text": "2. Export it as CSV."}
```

<p align="center">
  <img src="docs/figures/issue-example.svg" width="860" alt="文件名乱码案例。默认输出把导出操作和预期结果列为步骤，章节校正后选中创建报表和导出 CSV。">
  <br>
  <strong>图 1</strong>　默认结果把第 3 段的预期行为列为操作。启用章节校正后，程序从 <code>Steps to reproduce</code> 标题下取回第 1、2 段。
</p>

这条输出的 `status` 是 `ok`，说明 JSON 结构正确，引用的编号也都存在。第 1 段写的是创建报表，模型却把它填进了实际行为。`--refine-steps` 只校正复现步骤，另外两栏仍保留模型的选择。[在网页中对照原文和输出 ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#case)

## 方法与实现

### 约束解码流程

上例的三个字段都用数组存放编号。解码器读到字段名后，就能根据语法决定接下来能出现哪些符号。[Issue 语法](src/native/grammar.cpp)规定了字段名称、顺序和值类型，每个数组可以为空，也可以包含若干非负整数。每份报告的片段数不同，程序在生成结束后核对编号范围。[逐步查看掩码变化 ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#lab)

<p align="center">
  <img src="docs/figures/method-overview.svg" width="860" alt="从原文编号到证据回填。C++ 解码器构造掩码，Python 将掩码应用到 Qwen 的候选分数。">
  <br>
  <strong>图 2</strong>　解码器逐步筛选合法的 token。JSON 生成完毕后，程序按编号取回原文。
</p>

[解码器](src/native/token_decoder.cpp)为每份报告创建独立的解析会话。Qwen 给出下一个 token 的分数时，[推理模块](src/xgrammar_issue/inference.py)向会话查询一张与词表等长的位掩码。允许接续的 token 对应 1，其余对应 0。程序把掩码为 0 的候选分数设为 `−∞`，选出剩余候选中分数最高的一项。会话接受该 token 后，匹配器才读入它的字节、推进解析状态。整个对象可以合法结束时，解码器才放行结束符。

### 语法状态与跨规则匹配

把已经生成的内容记为前缀 `p`。对于普通 token `t`，如果拼接后的字节串 `p + t` 仍能补全为合法输出，掩码中对应的位就取 1。全词表扫描要对每个候选做一次判断。三个字段共用一条数组规则，哪些判断可以在它们之间复用？

Qwen 词表里的 `]}` 是一个 token。读到第一个字节 `]` 时，匹配器可以关闭当前数组。能否继续读入 `}` 来关闭外层对象，取决于这个数组属于哪个字段。

<p align="center">
  <img src="docs/figures/stack-recheck.svg" width="860" alt="同一个 token 在不同的数组调用位置得到不同的判断。第一个字段后需要逗号，最后一个字段后可以结束对象。">
  <br>
  <strong>图 3</strong>　首个数组后面还需要逗号，最后一个数组后面才允许出现 <code>}</code>。
</p>

在 `observed_behavior` 数组内，如果缓存把 `]}` 记为拒绝，那么生成到最后的 `reproduction_steps` 数组时，就会错过一个合法的结尾。

[匹配器](src/native/matcher.cpp)用有限状态图表示每条规则，用栈记录子规则结束后应返回的位置。建表时，匹配器从当前节点试读 token 的字节，把能在本条规则内确定的结果记为接受或拒绝。若读到一半需要返回上层，且没有其他局部路径能接受这个 token，就把它放进**未决列表**。解码时，匹配器用当前完整的栈复查未决项，再合并各条活跃解析路径允许的 token。

### 自适应缓存表示

在数组里写完一个数值后，可用的分隔符很少。在 JSON 字符串内部，大量普通文本都能接在后面。前一种位置适合记下允许的 token，后一种位置往往只需记下被拒绝的 token。

<p align="center">
  <img src="docs/figures/cache-mechanism.svg" width="860" alt="同一组 96 个普通 token 在三个语法位置的局部判断。左侧保存接受列表，中间保存拒绝列表，右侧保存位图。蓝色键表示单独保存的未决项。">
  <br>
  <strong>图 4</strong>　同一组 96 个 token 在三个语法位置上的判断结果。蓝色按键对应需要查栈的未决项。
</p>

左图只有两个 token 可以直接接受。每个编号占 4 字节，接受列表共占 8 字节。若改用位图，算上结束符需要 97 位，按整字节存储要占 13 字节。中图只有两个拒绝项，拒绝列表最省空间。右图两种列表都比位图长。

论文用接受列表、拒绝列表和位图存储不同分布的判断结果。我们的[缓存编译器](src/native/token_decoder.cpp)按实际字节数为每个节点选择最小的表示。设 `V` 为包含结束符在内的词表大小，`A`、`R` 和 `U` 分别为直接接受、直接拒绝和需要复查的普通 token 数。单个节点的缓存载荷为

$$
B = \min\left(4A,\;4R,\;\left\lceil V/8 \right\rceil\right) + 4U \quad \text{bytes}.
$$

三种表示都要另存未决列表。图中两个蓝色按键各占 4 字节，因此三个节点的总载荷依次为 16、16 和 21 字节。用拒绝列表生成掩码时，解码器先剔除拒绝项和未决项，再把通过查栈的未决项加回来。

### 建表时机与会话共享

默认的 `eager` 模式在创建解码器时为所有可建表节点生成缓存。只处理一两份报告时，许多节点可能一次也用不到。我们增加了 `lazy` 模式，等到第一次访问节点才建表。固定表示和自适应表示都支持这两种模式。只要语法和词表相同，不同报告的解析会话就能共享已经建好的条目。

论文第 3.1 节的复现包括局部分类、未决项复查和自适应存储。我们在此基础上增加了按需建表，并为 Issue 抽取设计了专用语法和步骤校正规则。[技术设计](docs/DESIGN.md)介绍了缓存的并发访问和跨 token 的 UTF-8 处理。

## 实验结果

[原论文表 3](https://arxiv.org/html/2411.15100#S4.SS3) 在通用 JSON 语法和 Llama-3.1 8B 词表上逐项加入优化。在完成节点合并的基础上加入自适应缓存后，生成一张掩码的平均用时从 38.280 ms 降至 0.154 ms。

我们用 Qwen2.5-0.5B-Instruct 的词表重放两套语法，增加了固定位图缓存作为对照。将它与全词表扫描比较，可以测量预计算节省的时间。再保持复查的 token 不变，比较固定位图和自适应表示占用的空间。

实验版本为 `0.3.0.dev2`，运行环境为 Apple M4 Max、64 GiB 内存和 macOS 15.7.3。Qwen 在 CPU 上使用 FP32 和 5 个线程，每次处理一份报告，按贪心策略解码。

### 掩码生成时间与缓存载荷

我们让各个解码器重放相同的前缀。通用 JSON 语法使用 `json-mode-eval` 的 100 条参考输出，共 6,814 个前缀。Issue 语法使用 15 份开发报告的生成记录，共 477 个前缀。每套语法预热一轮，随后计时三轮。图 5 的计时只包括生成掩码的过程。

每一步都对照全词表扫描，逐位比较掩码，再检查解码器能否接受下一个 token，以及序列是否结束。固定缓存和自适应缓存采用全量或按需建表时，这三项检查的结果都与全扫描一致。

<p align="center">
  <img src="docs/figures/cache-results.svg" width="860" alt="固定缓存和自适应缓存的载荷、热态掩码耗时与全词表扫描对照。">
  <br>
  <strong>图 5</strong>　全量建表后的掩码生成时间与缓存载荷。载荷按有效数组元素所占的字节数计算。
</p>

在通用 JSON 语法下，全扫描每步检查 151,643 个普通 token，两种缓存平均只需复查约 1,659 个。生成一张掩码平均用时 146.184 ms，使用固定位图后为 1.084 ms，使用自适应缓存后为 1.083 ms。在 Issue 语法下，三者分别为 22.748 ms、0.753 ms 和 0.748 ms。

两种缓存的耗时接近，差别主要在空间。逐节点选择表示后，通用 JSON 语法的缓存载荷从 1,152,756 字节降至 339,940 字节，Issue 语法从 1,643,304 字节降至 249,348 字节。

### 首次响应与批处理耗时

处理第一份报告时，解码器还要花时间建表。我们先加载模型和词表，再交替使用两种策略创建解码器。每种策略用同一份报告测五次冷启动，其中第一次继续跑完全部 60 份报告。

| 自适应缓存策略 | 首个 token 耗时中位数 | 首份报告完成时间中位数 | 60 份报告总耗时 |
| --- | ---: | ---: | ---: |
| 全量建表 | 2.515 s | 2.870 s | 85.927 s |
| 按需建表 | 0.250 s | 1.170 s | 84.455 s |

按需建表把首份报告的完成时间中位数从 2.870 秒缩短到 1.170 秒，降幅约为 59.2%。整批 60 份报告中，两种策略生成的 token 序列和错误信息完全相同，这一次批处理的总耗时相差 1.47 秒。偶尔处理几份报告时，可以用 `--cache-policy lazy` 缩短首次等待。

### 输出格式与字段准确性

图 1 中，第 3 段能在原文中找到，但它描述的是预期结果。评测时，我们分别检查程序能否读出三个字段、编号能否定位到原文，以及每个字段的引文与人工标注重合多少。

我们从 BEE 标注中重建 Docker 报告，排除早期实验用过的样本，另取 40 份开发报告和 120 份测试报告。提示词、校正规则和生成预算在开发集上确定，测试时沿用[固定配置](results/course/freeze.json)。测试集中有 73 份报告标注了复现步骤，另有 47 份没有。

第一项检查输出能否解析成 JSON，字段名和类型是否符合要求。第二项在此基础上核对每个编号能否定位到原文。各字段按字符计算 micro F1。我们先合并每份报告同一字段内重叠的区间，再汇总 120 份报告的字符数。F1 等于命中字符数的两倍除以预测字符数与标注字符数之和。部分编号无效时，仍计入能定位的引文。

| 方法 | 结构正确 | 结构和编号均正确 | 实际行为 F1 | 预期行为 F1 | 复现步骤 F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 各字段取正文首块 | 120 | 120 | 0.3646 | 0.0630 | 0.2050 |
| 仅提取明确的步骤章节 | 120 | 120 | 0.0000 | 0.0000 | 0.2698 |
| Qwen 仅提示 | 36 | 33 | 0.0893 | 0.0330 | 0.1228 |
| Qwen 约束解码（默认） | 119 | 115 | 0.1047 | 0.0474 | 0.1294 |
| Qwen 约束解码 + 步骤校正 | 119 | 115 | 0.1047 | 0.0474 | 0.1667 |

前两种规则直接组装 JSON。章节规则只提取复现步骤，另外两个字段始终为空。三行 Qwen 结果使用相同的提示词，最多生成 192 个 token。最后两行共用同一次生成的结果。

启用约束解码后，1 份输出达到长度上限时还没写完 JSON，4 份引用了不存在的编号，其余 115 份通过了两项检查。相比仅用提示词，步骤 F1 的差值为 +0.0067（按未舍入值计算）。按报告配对重采样 2,000 次，差值的 95% 置信区间为 `[−0.0468, 0.0618]`。

### 用章节标题校正复现步骤

默认解码器选中了 78.02% 的步骤标注字符，但选出的文字里只有 7.06% 属于复现步骤。47 份没有步骤标注的报告中，模型给 45 份填了步骤。

[步骤校正模块](src/xgrammar_issue/step_policy.py)优先提取明确的步骤章节。没有可用章节时，它从模型选中的片段里剔除调用栈、键值表和十六进制转储。两份 Docker 报告展示了章节边界对抽取结果的影响。

| 测试报告 | 校正前后的变化 |
| --- | --- |
| `bee:docker:22581` | 步骤引文从 3,380 个字符缩短到 250 个字符，仍覆盖全部 168 个标注字符。 |
| `bee:docker:23138` | 操作分散在多个段落。改用显式章节后，原本命中的 983 个标注字符只保留了 33 个。 |

校正后，步骤精确率从 7.06% 升至 9.49%，F1 从 0.1294 升至 0.1667。召回率从 78.02% 降到 68.72%，降幅为 9.30 个百分点，超过[预设的 5 个百分点上限](docs/PROGRESSION.md)。因此只有启用 `--refine-steps` 才会执行校正。

单看步骤 F1，这组实验中得分最高的是只取步骤章节的规则（0.2698）。它在 120 份报告里只给 21 份返回了结果，召回率为 23.60%。余下的 99 份报告中，[有 53 份标注了复现步骤](docs/EVIDENCE_PLAN.md#1-怎么判断项目值得用)。

[完整结果与配对区间](docs/COURSE_RESULTS.md) · [系统计时](results/course/system.json) · [应用指标](results/course/test.json) · [历史实验](docs/RESULTS.md)

## 证据排名与拒答

[Docker 报告 18469](docs/EVIDENCE_RESULTS.md#1-为什么两种用法的结论不同) 的复现步骤藏在文末，从第 5,454 个字符附近才开始。用户先把镜像仓库部署在 Nginx 后面，再配置 Nginx，让仓库可以通过 443 端口访问。最后，用户在推送镜像时省略了端口号，推送随即失败。

为了让维护者先看到这类操作，我们按行和句子把正文切成短片段，交给 Qwen 编码。每个窗口最多容纳 1,024 个 token，只需一次前向计算。我们把每段的平均隐藏向量和末尾 token 的隐藏向量拼在一起，结合章节、列表等特征给片段打分。排名器直接从原文选段，不生成编号，也不调用语法掩码。

<p align="center">
  <img src="docs/figures/evidence-ranking.svg" width="860" alt="上方按分数推荐最多 300 个字符。下方先判断整篇报告，再结合邻段选出步骤，任一环节证据不足时都能留空。">
  <br>
  <strong>图 6</strong>　上方按分数排列阅读顺序。下方筛选可以填进步骤栏的片段，再按原文顺序返回。
</p>

### 在同一批报告上比较抽取方法

我们固定 Qwen 的参数，用 823 份带标注的报告训练三个线性分类器，分别识别实际行为、预期行为和复现步骤。根据开发集表现，我们选用第 24 层的表示和结构特征，确定各字段的抽取阈值。一个片段可以同时入选多个字段。

本轮测试共 301 份报告。其中 101 份 Docker 报告与前面 120 份测试报告互不重叠。为了直接比较，我们在这 101 份报告上重新运行了默认约束解码器。TF-IDF 和 Qwen 两个排名器使用相同的训练标注和结构特征。

| 方法 | 实际行为 F1 | 预期行为 F1 | 复现步骤 F1 |
| --- | ---: | ---: | ---: |
| Qwen 约束解码 | 0.1562 | 0.0097 | 0.1103 |
| 操作规则（章节、列表、动作词等） | 0.2910 | 0.4515 | 0.3048 |
| TF-IDF + 结构特征 | 0.6711 | **0.5524** | 0.3559 |
| Qwen 第 24 层 + 结构特征 | **0.7375** | 0.4820 | **0.4463** |

在这四种方法中，Qwen 排名器的实际行为和复现步骤 F1 最高，TF-IDF 的预期行为 F1 最高。步骤 F1 相对五种规则中的最高分提高了 0.1415，配对 95% 置信区间为 `[0.0269, 0.2357]`。相对两种轻量模型中的最高分提高了 0.0904，区间为 `[−0.0220, 0.1832]`。

### 每份报告先读 300 个字符

自动抽取只保留分数达到阈值的片段。维护者核查原文时，还可以按分数从高到低阅读候选。以报告 18469 为例，五种规则和 TF-IDF 推荐的前 300 个字符都没覆盖那三步操作。Qwen 推荐的片段覆盖了全部 190 个步骤标注字符，按阈值筛选后，留下的引文覆盖了其中 62 个。

**阅读覆盖率**衡量每份报告最多展示 300 个字符时，推荐片段覆盖了多少步骤标注。101 份 Docker 报告共有 9,811 个步骤标注字符。Qwen 推荐的片段覆盖了 6,378 个，覆盖率为 **65.01%**。按阈值自动抽取时命中 4,032 个，召回率为 **41.10%**。

下表每格依次列出**自动抽取的步骤 F1 / 阅读覆盖率**。规则列的两项指标各取五种规则中的最高分。轻量模型列比较只用结构特征和加入 TF-IDF 的两种模型，同样逐项取最高分。Firefox 和 WordPress Android 均未参与训练和选参。

| 测试集 | 规则 | 轻量模型 | Qwen 排名器 |
| --- | ---: | ---: | ---: |
| Docker，101 份 | 0.3048 / 48.85% | 0.3559 / 53.35% | 0.4463 / 65.01% |
| Firefox，100 份 | 0.5916 / 58.94% | 0.5114 / 71.78% | 0.6440 / 78.00% |
| WordPress Android，100 份 | 0.5551 / 86.57% | 0.4372 / 82.35% | 0.6357 / 88.53% |

在 Docker 上，Qwen 的阅读覆盖率比最强规则高 16.16 个百分点，比 TF-IDF 加结构特征高 11.66 个百分点。两项差值的[配对 95% 置信区间](docs/EVIDENCE_RESULTS.md#相对最强对照的差值)都高于零。单看章节规则没有返回步骤的 83 份报告，Qwen 覆盖了 **65.60%** 的步骤标注字符，最强规则覆盖了 48.12%。在 WordPress Android 上，规则已覆盖 86.57%，Qwen 比它高 1.96 个百分点。

[论文与实验设计](docs/EVIDENCE_PLAN.md) · [排名结果与反例](docs/EVIDENCE_RESULTS.md) · [使用与复算](docs/EVIDENCE_REPRODUCTION.md)

### 根据整份报告判断是否有复现步骤

101 份 Docker 报告里，有 40 份没有步骤标注，排名器给其中 13 份填了步骤。[示例报告 `export-trace`](examples/triage.jsonl) 展示了这类误报。用户已经遇到导出失败，执行 `docker logs exporter` 是为了排查原因。排名器把查看日志的命令选成了触发故障的操作。

我们在同一批 823 份报告上训练了两个分类器。第一个汇总 Qwen 第 16 层和第 24 层的片段分数，结合章节和列表等信息判断整份报告里有没有复现步骤。整篇得分低于阈值时，步骤栏留空，这就是报告级拒答。通过判断后，第二个分类器再结合相邻片段筛选操作。实际行为和预期行为沿用原排名器的结果。

箭头左侧是原排名器，右侧是加入整篇判断和邻段选择后的结果。我们在原来的 101 份 Docker 报告上检查改动，再用 20 个新项目的 785 份报告检验跨项目表现。误报只统计没有步骤标注的报告。有多段标注时，每一段都至少命中一半字符，才算全部找回。

| 数据 | 步骤精确率 | 步骤召回率 | 步骤 F1 | 无步骤误报 | 多段标注全部找回 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Docker，原 101 份 | 48.83% → 54.34% | 41.10% → 50.62% | 0.4463 → 0.5241 | 13/40 → 7/40 | 8/28 → 10/28 |
| 20 个新项目，785 份 | 58.51% → 61.47% | 48.88% → 44.63% | 0.5326 → 0.5171 | 95/333 → 31/333 | 52/219 → 64/219 |

在 20 个新项目上，误报从 95 份降至 31 份（28.53% → 9.31%）。精确率提高了 2.96 个百分点，配对 95% 置信区间为 `[−1.13, 7.09]` 个百分点。多段步骤全部找回的报告从 52 份增至 64 份，整体字符召回率却下降了 4.25 个百分点。前一项按报告计数，后者按字符计数，还包括只有一段步骤标注的报告。

### 哪些步骤被整篇判断漏掉了？

[逐份对照](docs/PROJECT_REVIEW.md)发现，召回率下降主要来自只有一段步骤标注、程序又没识别到章节或列表的报告。在这类报告里，片段分类器单独使用时，能在 125 份报告中找到至少一部分步骤。加上整篇判断后，其中 45 份的步骤栏变成了空白。

`HBASE-187` 全文只有两句话。用户先说运行 `ant test` 或 `ant test-contrib` 会超时，接着说日志没有提供线索。片段分类器选中了第一句，但整篇得分低于阈值，步骤栏最终留空。

为了单独测量整篇判断的影响，我们固定片段分数和阈值，只切换整篇判断。在 20 个新项目上，启用这项判断后，误报从 79 份降至 31 份，召回率从 55.14% 降到 44.63%。

我们又从 Firefox 和 WordPress Android 另取 530 份报告，尝试在整篇得分不足时[保留一段高分引文](docs/RECALL_CHECK.md)。召回率提高了 1.74 个百分点，精确率下降了 0.16 个百分点。我们把精确率不下降作为采用条件，因此这条规则只保留在评测脚本中。

带拒答的抽取方法在两组报告上的召回率均低于预设的 60%。核查长报告时，可以先看[按分数排序的原文](#试用证据排名与拒答)。用 `xgrammar_issue.steps` 减少误填时，尤其需要复核只有一句操作描述的报告。

[使用与复算](docs/STEP_REPRODUCTION.md) · [逐项目结果与失败案例](docs/STEP_RESULTS.md) · [验收标准](docs/STEP_PLAN.md)

## 快速开始

在 macOS 或 Linux 上准备 Git、[uv](https://github.com/astral-sh/uv)、C++17 编译器和 CMake 3.18 或更高版本。以下命令用 Python 3.12 安装核心模块和测试依赖。运行核心测试无需下载模型或数据集。

```bash
git clone https://github.com/HEYWEEN/XGrammar-Issue-Extractor.git
cd XGrammar-Issue-Extractor
uv venv --python 3.12
uv pip install '.[test]'
.venv/bin/python -m pytest -q
```

安装后可以直接[验证跨规则 token 的掩码](#验证跨规则-token-的掩码)，或用归档记录[复算系统实验](#实验复现)。要运行图 1 的抽取案例，请从[安装推理依赖](#用-qwen-抽取示例报告)开始。

### 验证跨规则 token 的掩码

这个例子把两段 JSON 前缀分别存成一个词表项，用两次掩码查询复现图 3。示例词表把 `]}` 编为 2，结束符编为 3。

```bash
.venv/bin/python - <<'PY'
from xgrammar_issue import CompiledDecoder

vocab = [
    b'{"observed_behavior":[1',
    b'],"expected_behavior":[],"reproduction_steps":[1',
    b']}',
    None,  # 结束符
]
decoder = CompiledDecoder("issue", vocab, [3], "adaptive")
session = decoder.new_session()

def can_close():
    token_id = 2  # 这个示例词表中 ]} 的编号
    byte, bit = divmod(token_id, 8)
    return bool(session.mask().bits[byte] & (1 << bit))

session.accept(0)
print(can_close())  # False
session.accept(1)
print(can_close())  # True
session.accept(2)
session.accept(3)
assert session.terminated
PY
```

输出依次为 `False`、`True`。在第一个字段后，`}` 会过早关闭对象。在最后一个字段后，`]}` 恰好结束整个 JSON。把 `"adaptive"` 换成 `"fixed"` 或 `"scan"`，可以核对另外两种实现。

### 用 Qwen 抽取示例报告

安装推理依赖，再用脚本下载并校验约 1 GB 的 Qwen2.5-0.5B-Instruct 权重。如果本地已有相同版本，跳过下载，把 `--model-dir` 指向模型目录。

```bash
uv pip install 'torch==2.10.0' 'numpy==2.5.5' '.[inference,test,benchmark]'
.venv/bin/python scripts/fetch_qwen.py models/Qwen2.5-0.5B-Instruct
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input examples/issues.jsonl --output results/raw/example.jsonl --device auto
cat results/raw/example.jsonl
```

输出文件每行对应一条 Issue。第一条记录的 `id` 是 `export-utf8`，其中 `reproduction_steps` 选中了第 2、3 段。每段[引文](#任务与示例)也有一个 `id`，表示片段编号。`start` 和 `end` 是从 0 开始的 Unicode 字符位置，区间包含左端点，不含右端点。

对同一批输入启用 `--refine-steps`，把结果另存为 `refined.jsonl`。

```bash
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input examples/issues.jsonl --output results/raw/refined.jsonl \
  --device auto --refine-steps
```

对照两份文件里的 `export-utf8`，步骤编号从 `[2, 3]` 变为 `[1, 2]`。启用校正后，通过校验的记录会多出 `step_source` 字段。`section` 表示直接从步骤章节提取，`filtered_model` 表示从模型选段中剔除了诊断信息，`model` 表示沿用模型的选择。

<details>
<summary><strong>核对两份输出中的步骤和原文位置</strong></summary>

```bash
.venv/bin/python - <<'PY'
import json
from pathlib import Path

def first_record(path):
    with Path(path).open(encoding="utf-8") as stream:
        return json.loads(next(stream))

issue = first_record("examples/issues.jsonl")
for name in ("example", "refined"):
    result = first_record(f"results/raw/{name}.jsonl")
    assert result["id"] == issue["id"]
    print(name, result["status"], result.get("step_source", "model"))
    for span in result["reproduction_steps"]:
        start, end = span["start"], span["end"]
        assert issue["body"][start:end] == span["text"]
        print(span["id"], start, end, span["text"])
PY
```

</details>

<details>
<summary><strong>换用自己的 Issue、选择设备与处理失败记录</strong></summary>

从仓库根目录运行命令时，把 `--input` 换成自己的文件路径，`--output` 指向另一份文件。输入格式为 UTF-8 JSONL。每个非空行提供 `id`（非空字符串或整数）、`body`（原始正文），还可附上 `url`。输出保留输入 ID 和行号，三个证据字段分别为 `observed_behavior`、`expected_behavior` 和 `reproduction_steps`。空列表表示没有选出证据。

- `status: ok` 表示结构和引文校验通过。单条记录出错时，程序标记 `needs_review`，保留 `line_number` 和 `errors`，然后继续处理下一条。退出码 `0` 表示批处理完成，检查单条结果请看 `status`。
- `--device auto` 优先使用 CUDA，否则使用 CPU。`--max-input-tokens` 默认为 8192，计入任务说明和编号后的正文。超出预算时，整条记录标记为 `needs_review`。`--max-new-tokens` 默认为 192。
- `--mode` 支持 `adaptive`（默认）、`fixed`、`scan` 和 `prompt`。前两种模式默认用 `--cache-policy eager` 预建缓存。少量输入可用 `lazy` 按需建表。

下面的命令下载一份公开的 Astropy 报告并在 CPU 上运行抽取。最后一行启用真实模型集成测试，其中一项会检查程序遇到格式错误的输入行后能否继续处理下一条。

```bash
.venv/bin/python scripts/fetch_example_issue.py data/example.jsonl
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input data/example.jsonl --output results/raw/astropy.jsonl --device cpu
XGRAMMAR_MODEL_DIR=models/Qwen2.5-0.5B-Instruct .venv/bin/python -m pytest -q
```

</details>

### 试用证据排名与拒答

完成[推理依赖安装与模型下载](#用-qwen-抽取示例报告)后，即可在 CPU 上使用仓库提供的[分类器参数](results/ranking)和[步骤选择参数](results/steps/parameters.json)。下列三个入口独立读取原文。由于分段更细，同一句话在不同方法中可能有不同编号。例如，`export-utf8` 中的 `2. Export it as CSV.` 在默认抽取中是第 2 段，排名器把序号和操作分为第 4、5 段。对照结果时请用 `start` 和 `end` 定位原文。

**查看推荐阅读顺序。** `xgrammar_issue.reading` 接收一份 UTF-8 文本文件。这里取[三份 CSV 导出示例](examples/triage.jsonl)中的第一份，把正文保存为 Markdown，查看排名靠前的 300 个字符。

```bash
model=models/Qwen2.5-0.5B-Instruct
out=$(mktemp -d)
.venv/bin/python - <<'PY' > "$out/issue.md"
import json

with open("examples/triage.jsonl", encoding="utf-8") as stream:
    print(json.loads(next(stream))["body"], end="")
PY
.venv/bin/python -m xgrammar_issue.reading --input "$out/issue.md" --budget 300 \
  --model-dir "$model" --head results/ranking/qwen24_structure.npz
```

用户先打开报表，再导出 CSV。`reading_order` 把 `Click Export and choose CSV.` 排在 `Open a saved report.` 前面，因为它按步骤分数排序。按 `start` 升序可还原原文顺序。`above_threshold` 标明整段是否达到自动抽取阈值，`partial` 标明展示的引文是否在 300 个字符处截断。

**批量抽取三个字段。** 在同一个终端继续运行以下命令，给 `xgrammar_issue.ranking` 和 `xgrammar_issue.steps` 传入同一份 JSONL 文件。前者按各字段的分数阈值选段，后者对复现步骤增加整篇判断和邻段选择。最后一段 Python 代码只打印步骤，便于逐条比较。

```bash
.venv/bin/python -m xgrammar_issue.ranking --model-dir "$model" \
  --head results/ranking/qwen24_structure.npz \
  --input examples/triage.jsonl --output "$out/ranked.jsonl"
.venv/bin/python -m xgrammar_issue.steps --model-dir "$model" \
  --base results/ranking --parameters results/steps/parameters.json \
  --input examples/triage.jsonl --output "$out/steps.jsonl"

.venv/bin/python - "$out/ranked.jsonl" "$out/steps.jsonl" <<'PY'
import json
import sys

for path in sys.argv[1:]:
    with open(path, encoding="utf-8") as stream:
        for row in map(json.loads, stream):
            quotes = [span["text"] for span in row["reproduction_steps"]]
            print(row["id"], row.get("step_decision", "ranking"), quotes)
PY
```

| 样例 | 原排名器 | 加入报告判断和邻段选择后 |
| --- | --- | --- |
| `export-blank` | 找到打开报表、导出 CSV 和打开下载文件三步 | `selected`，保留三步，按原文顺序返回 |
| `export-trace` | 把查看日志的命令当成了触发操作 | `below_report_threshold`，排除了这条误报 |
| `export-one` | 找到点击导出后窗口关闭的描述 | `below_report_threshold`，漏掉了这条操作 |

`step_decision` 记录程序如何处理步骤栏。`below_report_threshold` 表示整份报告得分不足，`below_span_threshold` 表示报告通过了整篇判断，但没有片段达到抽取阈值。两种情况下都可以用 `reading` 查看原文。

## 项目结构

```text
XGrammar-Issue-Extractor/
├── src/
│   ├── native/             C++17 语法匹配、解析栈、掩码缓存与 Python 绑定
│   └── xgrammar_issue/     Python 包与命令行入口
│       ├── cli.py          命令行入口与批处理
│       ├── extraction.py   校验输入，调用分段、模型生成和引文解析
│       ├── inference.py    将语法掩码应用到 Qwen 的候选分数
│       ├── ranking/        用冻结的 Qwen 给原文片段打分
│       ├── reading.py      按字符预算返回建议阅读的引文
│       └── steps/          判断整篇是否有步骤，再结合前后文选段
├── examples/               本地可运行的 JSONL 样例
├── scripts/                下载模型和示例报告，导出网站演示数据
├── benchmarks/             数据划分、掩码重放、分类器训练与评测
├── results/                运行记录、分类器参数、校验清单与评测结果
├── tests/                  Python 测试与 C++ 并发测试
├── docs/                   技术设计、复现实验说明、插图与项目网站
├── CMakeLists.txt          C++ 核心、Python 绑定与独立测试的构建配置
└── pyproject.toml          Python 依赖、打包配置与命令行注册
```

**源码阅读顺序**

- [matcher.cpp](src/native/matcher.cpp) 判断哪些 token 需要查栈，[token_decoder.cpp](src/native/token_decoder.cpp) 选择缓存表示、复查未决项并生成掩码。[replay_masks.py](benchmarks/replay_masks.py) 逐位比对缓存与全扫描的结果。
- [cli.py](src/xgrammar_issue/cli.py) 逐行读取 Issue，交给 [extraction.py](src/xgrammar_issue/extraction.py) 处理。[evidence.py](src/xgrammar_issue/evidence.py) 给原文分块，等 [inference.py](src/xgrammar_issue/inference.py) 生成编号后再取回引文。可选的[步骤校正](src/xgrammar_issue/step_policy.py)在引文校验通过后执行。
- [ranking](src/xgrammar_issue/ranking) 给候选片段打分，[reading.py](src/xgrammar_issue/reading.py) 按分数排列引文，[steps](src/xgrammar_issue/steps) 结合整篇报告和相邻片段筛选步骤。[这组示例](examples/triage.jsonl)可以用来比较两种选段方法。

[样例](examples) · [准备脚本](scripts) · [实验与评测](benchmarks) · [结果归档](results) · [测试](tests) · [技术文档](docs)

## 实验复现

安装测试依赖后，可以直接用仓库内的计时记录复算图 5 和首份报告的延迟。下面的命令把复算结果与 `system.json` 逐字节比较。文件相同时，`cmp` 静默退出，退出码为 0。

```bash
saved=results/course
.venv/bin/python benchmarks/verify_system.py \
  --json "$saved/json.json.gz" --issue "$saved/issue.json.gz" \
  --capture "$saved/cold.json.gz" | cmp - "$saved/system.json"
```

复算 120 份 Docker 报告的抽取指标时，先按[数据准备与划分](docs/EXPERIMENTS.md#数据划分和离线复算)从 BEE 标注包重建报告正文和字符区间，生成 `data/bee-splits` 和 `data/bee-frozen`。然后按[实验复现说明](docs/REPRODUCTION.md)核对输入摘要、字段得分与置信区间。

要逐位核对掩码或重新计时，请按上述说明准备模型和数据，再运行[掩码重放](benchmarks/replay_masks.py)、[冷启动计时](benchmarks/capture_issues.py)和[应用评测](benchmarks/study_issues.py)。默认 CLI 每份报告生成一次，应用评测另有先生成草稿再生成终稿的对照。

排名、拒答和召回诊断可以用归档分数复算，无需重新运行 Qwen。按表格顺序重建各自的数据划分，三次复算共用同一个临时目录。

| 复算范围 | 操作说明 | 归档 |
| --- | --- | --- |
| 301 份报告的三字段排名与阅读覆盖率 | [重建数据并复算排名](docs/EVIDENCE_REPRODUCTION.md#只复算指标无需模型) | [排名结果](results/ranking/results.json) |
| Docker 回归和 20 个新项目的拒答结果 | [生成新划分并复算](docs/STEP_REPRODUCTION.md#离线复算) | [步骤结果](results/steps/results.json) |
| 召回损失及 530 份报告的补救实验 | [重建保留集并核查](docs/PROJECT_REVIEW.md#四工程收尾与复算) | [诊断结果](results/diagnostics/diagnosis.json) |

<details>
<summary><strong>测试与 C++ 独立构建</strong></summary>

[首轮测试](docs/COURSE_RESULTS.md#本次工程验收)通过了 78 项。加入排名、拒答和召回诊断后，[完整测试](docs/PROJECT_REVIEW.md)使用本地 Qwen 通过了 104 项，另有一项独立的 C++ 并发测试。复跑完整测试需安装 `uv pip install -r requirements-rank.txt`，然后运行 `XGRAMMAR_MODEL_DIR=models/Qwen2.5-0.5B-Instruct .venv/bin/python -m pytest -q`。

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

### 论文与相关工作

- Dong 等，[XGrammar: Flexible and Efficient Structured Generation Engine for Large Language Models](https://arxiv.org/abs/2411.15100)，MLSys 2025。本项目独立实现第 3.1 节的缓存机制，参照表 3 设计消融实验。[官方实现](https://github.com/mlc-ai/xgrammar)采用 Apache-2.0 许可。
- [XGrammar-2: Dynamic and Efficient Structured Generation Engine for Agentic LLMs](https://arxiv.org/abs/2601.04426)。按需建表实验参考了其中的动态编译思路。
- [The Hidden Cost of Structured Generation in LLMs: Draft-Conditioned Constrained Decoding](https://proceedings.mlr.press/v306/reddy26a.html) 和 [ImproBR: Bug Report Improver Using LLMs](https://arxiv.org/abs/2604.26142)。前者为草稿辅助解码提供了实验思路，后者用于设计缺陷报告的字段检查对照。

### 模型与数据

- [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct) 提供本项目的模型和分词器，模型卡标注 Apache-2.0 许可。[下载脚本](scripts/fetch_qwen.py)固定文件版本并核对 SHA-256。
- [NousResearch/json-mode-eval](https://huggingface.co/datasets/NousResearch/json-mode-eval) 提供通用 JSON 语法重放使用的参考输出。
- [BEE](https://github.com/sea-lab-wm/bee-tool) 提供缺陷报告信息识别方法与 [FSE 2020 评测标注](https://github.com/sea-lab-wm/bee-tool/tree/master/fse20-evaluation/data)。BEE 代码采用 GPL-3.0 许可。本项目使用其公开标注重建报告文本和字段区间，数据版本与筛选方法见[实验方案](docs/EXPERIMENTS.md)。
