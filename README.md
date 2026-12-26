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
  <a href="#项目概述">项目概述</a> ·
  <a href="#任务与示例">任务与示例</a> ·
  <a href="#方法与实现">方法与实现</a> ·
  <a href="#实验结果">实验结果</a> ·
  <a href="#证据排名与拒答">证据排名与拒答</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#项目结构">项目结构</a> ·
  <a href="#实验复现">实验复现</a>
</p>

## 项目概述

维护者收到一份 GitHub 缺陷报告，通常要先还原用户做过哪些操作、程序出现了什么异常，以及用户期望得到什么结果。这些信息常常穿插在环境配置、命令和运行日志之间。例如，报告中可能先后出现启动容器和查看日志的两条命令。前者触发了故障，后者只是为了排查原因。如果把两条命令都列为复现步骤，就会把排查过程也带进来。

我们把这项任务定义为**从原文中选择证据**。程序先给报告中的段落、列表项和代码块编号，由语言模型为实际行为、预期行为和复现步骤选择对应片段。程序根据选中的编号取回原文和字符位置。这样，抽取结果既可以交给下游程序处理，也可以逐条对照原报告核查。

要让程序直接读取这些编号，模型需要按约定的字段名和类型输出 JSON。约束解码在每一步生成前检查候选 token，把其中允许接在当前前缀后的候选标为 1，其余标为 0，得到一张随前缀变化的掩码。如果每一步都扫描本项目使用的 Qwen 词表，就要逐个检查 151,643 个普通 token。不同报告会反复用到相同的语法规则，这为复用已有判断提供了机会。

本项目复现了 [XGrammar](https://arxiv.org/abs/2411.15100) 论文第 3.1 节的**自适应 token 掩码缓存**。我们用 C++17 实现语法匹配和掩码生成，在 Python 中接入 Qwen2.5-0.5B-Instruct，并提供处理本地 JSONL 文件的[命令行工具](#快速开始)。系统实验固定模型词表和生成前缀，测量缓存节省的计算量与存储空间。应用实验使用带人工标注的 Docker 缺陷报告，分别评估输出格式、引用位置和字段归类。

我们在两套语法下共重放了 7,291 个前缀。缓存与全词表扫描给出了逐位相同的掩码。与固定位图相比，自适应表示在通用 JSON 和 Issue 两套语法下分别节省了 **70.5%** 和 **84.8%** 的缓存载荷。在 120 份测试报告上，约束解码使结构合格的输出从 **36 份增加到 119 份**，但复现步骤的字符级 F1 只从 0.1228 升到 0.1294。

为了让维护者更快找到复现步骤，我们又做了两组[应用实验](#证据排名与拒答)。在另留的 101 份 Docker 报告上，每份最多读 300 个字符，Qwen 推荐的片段覆盖了 **65.01%** 的步骤标注字符，最强规则覆盖 48.85%，TF-IDF 加结构特征覆盖 53.35%。在 20 个新项目上，我们又加入了整篇判断和邻段选择。误报从 95 份降到 31 份，召回率也从 48.88% 降到 44.63%。需要尽量找全线索时，建议[先看阅读建议](#试用证据排名与拒答)，再回到原文核对。

## 任务与示例

[示例文件](examples/issues.jsonl)中的第一份报告 `export-utf8` 描述了一个文件名编码问题。用户创建名为 `München` 的报告，将其导出为 CSV，下载的文件名变成了 `MÃ¼nchen.csv`。去掉 Markdown 章节标题后，正文可分成四个片段。 [在网站上逐段核对这个案例 ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#case)

| 片段编号 | 原文 | 字符区间 | 对应字段 |
| ---: | --- | --- | --- |
| 1 | 1. Create a report named ‘München’. | `[23, 58)` | 复现步骤 |
| 2 | 2. Export it as CSV. | `[59, 79)` | 复现步骤 |
| 3 | The download should preserve the report name. | `[103, 148)` | 预期行为 |
| 4 | The filename is MÃ¼nchen.csv. | `[170, 199)` | 实际行为 |

表中的字符区间以原始正文为准，从 0 开始计数，包含左端点、不包含右端点。下面列出本地 Qwen 在默认约束下实际选出的编号，省略了程序回填的引文和位置。

```json
{
  "observed_behavior": [1],
  "expected_behavior": [],
  "reproduction_steps": [2, 3]
}
```

<p align="center">
  <img src="docs/figures/issue-example.svg" width="860" alt="文件名乱码案例。模型选中了预期行为，显式步骤章节给出了两条实际操作。">
  <br>
  <strong>图 1</strong>　按章节校正后，步骤从第 2、3 段改为第 1、2 段，去掉了描述预期结果的句子。
</p>

这条结果通过了结构校验，三个编号也都能在原文中找到。问题出在字段归类上。模型把创建报告的操作当成了实际行为，又把保留文件名的要求当成了第二个复现步骤。

这份报告恰好有明确的 `Steps to reproduce` 标题。开启 `--refine-steps` 后，程序优先采用这个章节里的两条操作，将步骤改为 `[1, 2]`。它复用同一次生成的结果，**只校正步骤字段**。实际行为仍然错选了第 1 段，预期行为仍为空。这个例子也说明了为什么评测时需要把语法检查、编号校验和人工标注比较分开。

## 方法与实现

### 约束解码流程

[语法模块](src/native/grammar.cpp)内置两套语法。通用 JSON 语法描述对象、数组、字符串、数值等合法结构，供论文实验重放使用。Issue 语法进一步规定了三个字段的顺序、名称和值类型，允许空数组，数组元素为非负整数。每份报告实际有多少个片段由应用层掌握，生成结束后再检查编号是否存在。 [在交互实验室逐步查看掩码 ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#lab)

<p align="center">
  <img src="docs/figures/method-overview.svg" width="860" alt="从原文编号到证据回填。C++ 解码器构造掩码，Python 将掩码应用到 Qwen 的候选分数。">
  <br>
  <strong>图 2</strong>　掩码限定每一步可生成的 token。程序按 Qwen 输出的片段编号取回原文。
</p>

[解码器](src/native/token_decoder.cpp)为每份报告创建独立的解析会话。只要使用相同的语法和词表，会话之间就能共享缓存。模型给出下一步的候选分数后，[推理模块](src/xgrammar_issue/inference.py) 请求一张与词表等长的位掩码，把不允许的 token 分数设为 `−∞`。贪心解码从余下的候选中选择分数最高的一项。查询掩码不会改变解析状态，只有会话接受选中的 token 时，匹配器才读入它对应的字节。语法允许整个对象在当前位置结束时，掩码才会放行结束符。

### 语法状态与跨规则匹配

把一个已经生成的前缀记为 `p`。对于候选 token `t`，只要拼接后的字节串 `p + t` 还能补全为符合语法的输出，掩码中与 `t` 对应的位就应当为 1。全词表扫描直接按这个定义判断每个候选。要把结果缓存下来，关键是找出哪些判断只依赖当前规则，哪些还需要知道外层规则的状态。

以 Qwen 词表中的 `]}` 为例。它是一个 token，却包含两个结构符号。读到 `]` 时，匹配器可以确定当前数组已经结束。接下来能否读入 `}`，要看这个数组属于哪个字段。

<p align="center">
  <img src="docs/figures/stack-recheck.svg" width="860" alt="同一个 token 在不同的数组调用位置得到不同的判断。第一个字段后需要逗号，最后一个字段后可以结束对象。">
  <br>
  <strong>图 3</strong>　同一个 <code>]}</code> 在首个字段后会过早关闭对象，在最后一个字段后才能通过。
</p>

在 Issue 语法中，`observed_behavior` 和 `reproduction_steps` 都是整数数组，共用同一条数组规则。前者结束后还要生成另外两个字段，紧接着写 `}` 会提前结束对象。后者已经是最后一个字段，可以直接关闭对象。如果仅按数组内的位置缓存一份固定答案，无论存允许还是拒绝，都会在另一个字段上出错。

为此，[匹配器](src/native/matcher.cpp) 用有限状态图描述每条规则，用栈记录子规则结束后应当返回的位置。建表时，从当前节点出发试读 token 的字节。能够在局部确认的结果直接记为接受或拒绝。如果在 token 中途需要返回上层规则，且局部路径无法独立给出接受结论，就把它列为**未决项**。运行时，解码器用当前完整栈复查这些项，再对各条活跃路径允许的 token 取并集。

### 自适应缓存表示

不同语法位置允许的 token 数量相差很大。例如，在数组的一项写完之后，接下来的合法分隔符很少。在 JSON 字符串内部，大量普通文本都能直接接续。因此，即使两处使用相同的词表，存下局部判断所需的空间也可以相差很大。

<p align="center">
  <img src="docs/figures/cache-mechanism.svg" width="860" alt="同一组 96 个普通 token 在三个语法位置的局部判断。左侧保存接受列表，中间保存拒绝列表，右侧保存位图。蓝色键表示单独保存的未决项。">
  <br>
  <strong>图 4</strong>　每把键盘代表一个语法位置。按键的分布决定存接受列表、拒绝列表还是位图。
</p>

图中三把键盘代表三个语法位置，每把键盘上的 96 个按键对应同一组示例 token。以左图为例，只有两个 token 可以直接接受。每个编号占 4 字节，两个编号只需 8 字节。如果用位图，连同结束符位置一共需要 97 位，按整字节存储要占 13 字节。中图只有两个拒绝项，保存拒绝列表更省。右图中，接受和拒绝的数量都比较多，位图反而最小。

[缓存编译器](src/native/token_decoder.cpp) 对每个节点单独比较这三种表示。设词表共有 `V` 个位置，能直接接受、直接拒绝和需要复查的普通 token 数分别为 `A`、`R` 和 `U`，则一个节点的有效载荷为

$$
B = \min\left(4A,\;4R,\;\left\lceil V/8 \right\rceil\right) + 4U \quad \text{bytes}.
$$

三种表示都要保存同一份未决列表，所以选择表示时只比较前三项。图中的两个蓝色键额外占用 8 字节，三个节点最终分别占用 16、16 和 21 字节。实际运行时，拒绝列表模式会先从候选集合中移除拒绝项和未决项，再把通过完整栈复查的未决项加回来。

### 建表时机与会话共享

自适应表示决定每个节点存什么。另一项可以独立选择的策略是何时建表。默认的 `eager` 模式在创建解码器时遍历所有可建表节点。对于只处理一两份报告的请求，有些节点可能始终不会被访问。我们增加了 `lazy` 模式，在节点第一次参与掩码计算时才构建条目，之后不同会话可以共享它。两种建表时机都适用于固定和自适应表示。

论文复现的重点是局部分类、未决项复查和存储表示选择。按需建表、Issue 专用语法以及步骤校正属于本项目的扩展。更详细的接口、并发控制和跨 token 的 UTF-8 处理见[技术设计](docs/DESIGN.md)。

## 实验结果

实验使用 `0.3.0.dev2` 版本，运行环境为 Apple M4 Max、64 GiB 内存、macOS 15.7.3。模型推理采用 Qwen2.5-0.5B-Instruct、CPU FP32、5 线程和单条贪心解码。原论文表 3 使用 Llama-3.1 8B 的词表，本项目改用 Qwen 的词表，并增加了固定位图对照，以区分预计算和自适应存储各自带来的收益。

### 掩码一致性与缓存开销

我们先固定模型已经生成的内容，再用不同的解码器逐步重放相同的前缀。通用 JSON 语法使用 100 条参考输出，共 6,814 个前缀。Issue 语法使用 15 份开发报告的生成记录，共 477 个前缀。每套语法预热一轮，随后计时三轮。每一步都以全词表扫描为参照，比较整张掩码，并检查下一 token 的接受情况和序列终止状态。

在这两组轨迹上，固定缓存、自适应缓存及各自的按需建表版本均与全扫描一致。下图展示全量建表时的测量结果。

<p align="center">
  <img src="docs/figures/cache-results.svg" width="860" alt="固定缓存和自适应缓存的载荷、热态掩码耗时与全词表扫描对照。">
  <br>
  <strong>图 5</strong>　三种方法生成的掩码逐位一致。缓存缩短掩码生成时间，自适应表示进一步减小载荷。
</p>

**预计算减少了运行时需要匹配的 token 数。** 以 JSON 为例，全扫描每步检查 151,643 个普通 token，使用缓存后平均只需复查约 1,659 个。生成一张掩码的平均耗时从 146.184 ms 降到 1.083 ms。这里测量的是解码器生成掩码的时间，整次推理还要执行模型前向计算。

**自适应表示的主要收益是减少存储。** 固定与自适应缓存需要复查相同的 token，JSON 掩码平均耗时分别为 1.084 ms 和 1.083 ms。将存储方式从统一的位图改为逐节点选择后，JSON 的缓存载荷从 1,152,756 字节降至 339,940 字节，Issue 的缓存载荷从 1,643,304 字节降至 249,348 字节。这里统计数组中有效元素占用的空间，未计入对象和内存分配器开销。

### 首条响应与批处理

实际使用还要考虑构建缓存的时间。我们在模型和词表已经就绪的条件下，交替使用两种策略创建解码器，固定第一份报告，分别测量五次冷启动。第一轮继续处理完整的 60 份报告，另外四轮只处理第一份。

| 自适应缓存策略 | 首个 token 耗时中位数 | 首份报告完成时间中位数 | 60 份报告总耗时 |
| --- | ---: | ---: | ---: |
| 全量建表 | 2.515 s | 2.870 s | 85.927 s |
| 按需建表 | 0.250 s | 1.170 s | 84.455 s |

按需建表把首份报告的完成时间缩短了约 59.2%。两种策略在 60 份报告上生成的 token 序列和错误信息相同。完整批次只做了一次配对测量，两次总耗时相差约 1.47 秒，尚不足以判断批量吞吐量有稳定差异。命令行默认全量建表，偶尔处理少量报告时可以选择 `--cache-policy lazy`。

### Issue 信息抽取质量

我们根据 BEE 提供的人工标注重建 Docker 缺陷报告。排除早期开发和评测使用的样本后，另取 40 份开发报告和 120 份测试报告。在开发集上确定提示词、步骤校正规则和生成预算，再按[冻结配置](results/course/freeze.json)运行测试。120 份测试报告中，73 份标有复现步骤，47 份没有步骤标注。

对每份报告，先检查输出能否解析为具有指定字段和类型的 JSON，再检查各个编号能否映射回原文。两项都满足才计为完整通过。为了衡量模型是否选对了内容，我们分别合并每个字段内重叠的字符区间，计算预测区间与标注区间的交集，跨报告汇总后计算字符级 micro F1。全部 120 份报告都计入评估，部分失败记录中仍然有效的引文也参与评分。

| 方法 | 结构通过 | 完整通过 | 实际行为 F1 | 预期行为 F1 | 复现步骤 F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 各字段取正文首块 | 120 | 120 | 0.3646 | 0.0630 | 0.2050 |
| 仅提取明确的步骤章节 | 120 | 120 | 0.0000 | 0.0000 | 0.2698 |
| Qwen 仅提示 | 36 | 33 | 0.0893 | 0.0330 | 0.1228 |
| Qwen 约束解码（默认） | 119 | 115 | 0.1047 | 0.0474 | 0.1294 |
| Qwen 约束解码 + 步骤校正 | 119 | 115 | 0.1047 | 0.0474 | 0.1667 |

两种规则直接组装符合格式的记录。纯步骤章节规则只查找复现步骤，另外两个字段始终为空。各模型方案使用相同的基础提示和 192 个输出 token 的上限，最后两行复用同一份生成结果。

约束解码把结构通过数从 36 提高到 119。其中 4 份引用了不存在的片段编号，最终有 115 份完整通过。像文件名示例那样，模型即使引用了有效编号，仍可能把预期行为归为复现步骤。按未舍入的分数计算，约束解码相对仅提示的步骤 F1 提高了 0.0067。按报告进行 2,000 次配对重采样，差值的 95% 区间为 `[−0.0468, 0.0618]`，现有数据还不能说明约束解码能稳定提高步骤抽取质量。

### 步骤校正的效果与局限

默认模型倾向于多选。它覆盖了 78.02% 的标注步骤字符，但选出的字符中只有 7.06% 落在步骤标注内。47 份没有步骤标注的报告中，模型在 45 份里给出了步骤。为减少这类误选，[步骤校正模块](src/xgrammar_issue/step_policy.py) 先检查有没有明确的步骤章节。没有可用章节时，再从模型选择中排除成片的调用栈、键值表和十六进制转储。

在文件名示例中，章节边界正好划出了两条操作。实际报告里的章节边界与操作范围未必重合。

| 测试报告 | 校正前后的变化 |
| --- | --- |
| `bee:docker:22581` | 步骤引文从 3,380 个字符缩短到 250 个字符，仍覆盖全部 168 个标注字符。 |
| `bee:docker:23138` | 操作分散在多个段落。改用显式章节后，原本命中的 983 个标注字符只保留了 33 个。 |

在全部测试报告中，校正后的步骤精确率为 9.49%，F1 为 0.1667，召回率则从 78.02% 降至 68.72%。召回率下降了 9.30 个百分点，超过[预先设定的 5 个百分点上限](docs/PROGRESSION.md)，因此步骤校正保留为可选功能。纯步骤章节规则在这组比较中取得最高的步骤 F1，但只在 21 份报告里给出结果，召回率为 23.60%。

### 第一阶段小结

在相同的生成前缀上，缓存省去了大部分重复的词表匹配，自适应表示进一步减少了存储这些判断所需的空间。对于 Issue 抽取，最直接的收益是更多输出可以被程序解析并映射回原文。当前版本仍会把诊断输出和预期描述混入复现步骤，尤其容易在报告缺少步骤时给出错误候选。

因此，我们将工具用于整理待核对的候选引文。如果模型同时选中了开头提到的启动容器和查看日志两条命令，维护者可以根据字符位置回到原文，结合命令前后的描述判断哪一条触发了故障。首轮评估只覆盖 Docker 语料。

[完整结果与配对区间](docs/COURSE_RESULTS.md) · [系统计时](results/course/system.json) · [应用指标](results/course/test.json) · [历史实验](docs/RESULTS.md)

## 证据排名与拒答

在 [Docker 报告 18469](docs/EVIDENCE_RESULTS.md#1-为什么两种用法的结论不同) 中，用户把触发故障的操作写在第 5,454 个字符附近。每种方法都只能给维护者看 300 个字符。五种规则和 TF-IDF 都错过了这段，Qwen 找到了全部 190 个步骤标注字符。但要求模型直接选出可以填进步骤栏的原文时，它只命中了其中 62 个字符。

这让我们把任务拆成两个问题。**先读哪里**取决于片段的相对顺序，**能否引用**还需要判断证据是否充分。下图用一份简化的报告展示两种用法。两者都冻结 Qwen，每个窗口只做一次前向计算，直接读取隐藏层表示，无需生成编号。前面的掩码缓存只用于约束生成。

<p align="center">
  <img src="docs/figures/evidence-ranking.svg" width="860" alt="上方按分数推荐最多 300 个字符。下方先判断整篇报告，再结合邻段选出步骤，任一环节证据不足时都能留空。">
  <br>
  <strong>图 6</strong>　上方推荐先读哪些片段。下方判断哪些操作可以引用，证据不足时将步骤留空。
</p>

### 第二阶段，先读哪些句子

我们用 823 份报告的人工标注训练三个线性分类器，在开发集选定 Qwen 第 24 层表示和结构特征的组合。在另留的 301 份报告上，我们用两项指标衡量效果。**步骤 F1** 根据达到阈值的引文计算。**阅读覆盖率**按阈值筛选前的顺序，每份最多取 300 个字符，计算其中覆盖的步骤标注字符占全部步骤标注字符的比例。规则和轻量模型分别取各项得分最高的对照。

| 留出项目 | 最强规则的步骤 F1 | Qwen 步骤 F1 | 规则覆盖率 | 轻量模型覆盖率 | Qwen 覆盖率 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Docker，101 份 | 0.3048 | 0.4463 | 48.85% | 53.35% | 65.01% |
| Firefox，100 份 | 0.5916 | 0.6440 | 58.94% | 71.78% | 78.00% |
| WordPress Android，100 份 | 0.5551 | 0.6357 | 86.57% | 82.35% | 88.53% |

Docker 上，Qwen 的覆盖率比最强规则高 **16.16 个百分点**，比使用相同标注的最强轻量模型高 **11.66 个百分点**，两项差值的配对 95% 区间均高于零。自动选段的步骤召回率只有 41.10%，40 份无步骤标注的报告中有 13 份误报。阅读覆盖率衡量有限篇幅内能看到多少线索，真人核查耗时尚未测量。

[论文与实验设计](docs/EVIDENCE_PLAN.md) · [排名结果与反例](docs/EVIDENCE_RESULTS.md) · [使用与复算](docs/EVIDENCE_REPRODUCTION.md)

### 第三阶段，什么时候把步骤留空

如果整份报告只写了报错信息，即使能给所有句子排出先后，也可能没有一句适合填进步骤栏。报告分类器汇总第 16 层和第 24 层的打分，同时考虑章节、列表和相邻片段提供的线索。整篇证据不足时步骤留空，通过后再结合上下文逐段筛选。实际行为和预期行为沿用第二阶段的结果。

箭头左侧是原排名器，右侧是加入报告判断和邻段选择后的结果。误报的分母是没有步骤标注的报告数。对多段报告，每个标注区间至少覆盖一半才算全部找回。

| 数据 | 步骤精确率 | 步骤召回率 | 步骤 F1 | 无步骤误报 | 多段标注全部找回 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Docker，101 份回归 | 48.83% → 54.34% | 41.10% → 50.62% | 0.4463 → 0.5241 | 13/40 → 7/40 | 8/28 → 10/28 |
| 20 个新项目，785 份 | 58.51% → 61.47% | 48.88% → 44.63% | 0.5326 → 0.5171 | 95/333 → 31/333 | 52/219 → 64/219 |

在 20 个新项目上，无步骤误报率从 28.53% 降到 **9.31%**。精确率点估计提高了 2.96 个百分点，配对 95% 区间包含零。召回率下降了 4.25 个百分点，两组都未达到预设的 60% 召回线。报告级拒答因此保留为可选功能，默认命令继续使用约束生成。

**漏掉了哪些操作？** [召回诊断](docs/PROJECT_REVIEW.md)发现，净损失集中在只有一段步骤标注、又没识别到章节或列表的报告。即使关闭整篇拒答，保持片段阈值不变，召回率也只有 55.14%。我们又在 Firefox 和 WordPress Android 的 530 份未用报告上验证了[保留一条高分证据的方案](docs/RECALL_CHECK.md)。召回率提高 1.74 个百分点，精确率点估计下降 0.16 个百分点，未满足精确率不降的条件。这项实验只保留在评测脚本中。

[使用与复算](docs/STEP_REPRODUCTION.md) · [逐项目结果与失败案例](docs/STEP_RESULTS.md) · [验收标准](docs/STEP_PLAN.md)

## 快速开始

准备 Git、[uv](https://github.com/astral-sh/uv)、C++17 编译器和 CMake 3.18 或更高版本。以下命令适用于 macOS 或 Linux，使用 Python 3.12。先安装核心和测试依赖，**无需模型或外部数据**。

```bash
git clone https://github.com/HEYWEEN/XGrammar-Issue-Extractor.git
cd XGrammar-Issue-Extractor
uv venv --python 3.12
uv pip install '.[test]'
.venv/bin/python -m pytest -q
```

### 验证跨规则 token 的掩码

安装好核心模块后，下面的例子就可以直接运行。示例使用一个特制的小词表，把两段较长的字节串分别放进独立的词表项。这样只需要查询两次掩码，就能观察同一个 `]}` 在实际行为数组和复现步骤数组末尾的差别。这里的编号是示例词表下标，与 Qwen 的真实词表编号无关。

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

命令依次打印 `False` 和 `True`。把构造函数中的 `"adaptive"` 换为 `"fixed"` 或 `"scan"`，可以用同一段代码核对三种实现。

### 用 Qwen 抽取示例报告

安装推理依赖，下载并校验约 1 GB 的 Qwen2.5-0.5B-Instruct 权重。已有相同版本的本地模型时，可以跳过下载并替换 `--model-dir`。

```bash
uv pip install 'torch==2.10.0' 'numpy==2.5.5' '.[inference,test,benchmark]'
.venv/bin/python scripts/fetch_qwen.py models/Qwen2.5-0.5B-Instruct
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input examples/issues.jsonl --output results/raw/example.jsonl --device auto
cat results/raw/example.jsonl
```

第一条样例的 `reproduction_steps` 包含下面这段引文。按 Unicode 字符计数，从 0 开始，右端点不含在内。用原始正文切片 `body[59:79]` 就能核对这条引文。

```json
{"id": 2, "start": 59, "end": 79, "text": "2. Export it as CSV."}
```

在同一批输入上启用步骤校正，使用另一份文件保存结果。

```bash
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input examples/issues.jsonl --output results/raw/refined.jsonl \
  --device auto --refine-steps
```

成功记录会新增 `step_source` 字段。`section` 表示采用了明确的步骤章节，`filtered_model` 表示删除了模型选中的诊断块，`model` 表示沿用模型的选择。对于 `export-utf8`，可以对照两份输出中的 `reproduction_steps`，检查编号和字符区间。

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

### 试用证据排名与拒答

先完成[推理依赖安装与模型下载](#用-qwen-抽取示例报告)，后续命令在 CPU 上运行。仓库已提供[分类器参数](results/ranking)和[步骤选择参数](results/steps/parameters.json)，无需重新训练。下面三份[自编样例](examples/triage.jsonl)用于演示，未计入实验。

**先读一份报告。** 下面的命令把第一条样例的正文存成 Markdown。也可以把 `--input` 换成自己的 UTF-8 正文。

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

`reading_order` 最先列出 `Click Export and choose CSV.`，然后才是 `Open a saved report.`。这是核查顺序。要还原操作顺序，请看原文坐标。最后一段可能在 300 个字符处截断，输出会标记 `partial`。

**批量比较自动抽取。** 在同一个终端继续运行。两次推理共用 JSONL 输入，各自写入新文件。下面只打印步骤，完整结果保留三个字段和原文坐标。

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
| `export-blank` | 找到打开报告、导出 CSV 和打开下载文件三步 | `selected`，保留三步，按原文顺序返回 |
| `export-trace` | 把查看日志的命令当成了触发操作 | `below_report_threshold`，排除了这条误报 |
| `export-one` | 找到点击导出后窗口关闭的描述 | `below_report_threshold`，漏掉了这条操作 |

还有一种留空原因 `below_span_threshold`，表示整篇通过，但没有单个片段过线。遇到空结果，仍可用阅读建议回查原文。

## 项目结构

```text
XGrammar-Issue-Extractor/
├── src/
│   ├── native/             C++17 语法匹配、解析栈、掩码缓存与 Python 绑定
│   └── xgrammar_issue/     Python 包与命令行入口
│       ├── cli.py          命令行入口与批处理
│       ├── extraction.py   校验输入、切分原文并解析生成结果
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

**从哪里开始读源码**

- **论文复现。** 先看 [matcher.cpp](src/native/matcher.cpp) 如何判断一个 token 是否需要查看外层规则，再看 [token_decoder.cpp](src/native/token_decoder.cpp) 如何选择缓存表示、复查未决项并生成掩码。用 [replay_masks.py](benchmarks/replay_masks.py) 对照全词表扫描。
- **跟一份 Issue 走一遍。** [cli.py](src/xgrammar_issue/cli.py) 逐行读取输入，[extraction.py](src/xgrammar_issue/extraction.py) 组织抽取流程。[evidence.py](src/xgrammar_issue/evidence.py) 先给原文分块，等 [inference.py](src/xgrammar_issue/inference.py) 生成编号后，再按字符位置取回引文。
- **辅助阅读与拒答。** [ranking](src/xgrammar_issue/ranking) 直接给片段打分。[reading.py](src/xgrammar_issue/reading.py) 先展示排名靠前的片段，[steps](src/xgrammar_issue/steps) 判断哪些片段能作为步骤引用。可以用[同一组样例](examples/triage.jsonl)比较两个入口。

[样例](examples) · [准备脚本](scripts) · [实验与评测](benchmarks) · [结果归档](results) · [测试](tests) · [技术文档](docs)

## 实验复现

安装测试依赖后，以下命令从归档的计时记录重算系统表，无需下载模型。最后一行没有输出且退出码为 0，表示与仓库保存的结果逐字节一致。

```bash
saved=results/course
.venv/bin/python benchmarks/verify_system.py \
  --json "$saved/json.json.gz" --issue "$saved/issue.json.gz" \
  --capture "$saved/cold.json.gz" | cmp - "$saved/system.json"
```

复算抽取指标需要从 BEE 标注包重建正文和字符区间。先按[数据准备与划分](docs/EXPERIMENTS.md#数据划分和离线复算)生成两套划分，再按[实验复现说明](docs/REPRODUCTION.md)核对输入摘要、字段得分与置信区间。仓库保存了编号、区间和计时记录，原始报告正文和模型权重由对应脚本或下载命令获取。

重新测量性能时，可以分别运行[掩码重放](benchmarks/replay_masks.py)、[冷启动计时](benchmarks/capture_issues.py)和[应用评测](benchmarks/study_issues.py)。复现说明列出了线程设置、运行顺序和输出预算。两轮草稿生成仅作为研究对照，日常使用的 CLI 保持单轮生成。

后两阶段可直接用归档分数复算，无需重新运行 Qwen。按下表顺序准备数据，三个步骤共用同一临时目录。

| 复算范围 | 操作说明 | 归档 |
| --- | --- | --- |
| 301 份报告的三字段排名与阅读覆盖率 | [重建数据并复算排名](docs/EVIDENCE_REPRODUCTION.md#只复算指标无需模型) | [排名结果](results/ranking/results.json) |
| Docker 回归和 20 个新项目的拒答结果 | [生成新划分并复算](docs/STEP_REPRODUCTION.md#离线复算) | [步骤结果](results/steps/results.json) |
| 召回损失及 530 份报告的补救实验 | [重建保留集并核查](docs/PROJECT_REVIEW.md#四工程收尾与复算) | [诊断结果](results/diagnostics/diagnosis.json) |

<details>
<summary><strong>测试与 C++ 独立构建</strong></summary>

[第一阶段验收](docs/COURSE_RESULTS.md#本次工程验收)启用模型后 78 项通过。[当前完整验收](docs/PROJECT_REVIEW.md)包括排名、拒答和召回诊断，启用本地模型后 104 项通过，另有独立的 C++ 并发测试。完整测试需额外安装 `uv pip install -r requirements-rank.txt`，运行 `XGRAMMAR_MODEL_DIR=models/Qwen2.5-0.5B-Instruct .venv/bin/python -m pytest -q`。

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
