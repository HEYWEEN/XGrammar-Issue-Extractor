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

我们用 C++17 复现了 [XGrammar](https://arxiv.org/abs/2411.15100) 论文第 3.1 节的**自适应 token 掩码缓存**，并在 Python 中接入 Qwen2.5-0.5B-Instruct。[命令行工具](#快速开始)从 GitHub Issue 中提取复现步骤、实际行为和预期行为，每段引文都附有它在原文中的起止位置。

生成 JSON 时，解码器每一步都要判断哪些 token 符合当前语法。我们把能由单条规则确定的结果缓存起来，只在解码时复查依赖外层语法的候选。重放 7,291 个前缀时，缓存生成的掩码与全词表扫描逐位一致。相比固定位图，自适应表示将通用 JSON 和 Issue 两套语法的缓存载荷分别减少了 **70.5%** 和 **84.8%**。

抽取一份 Issue 时，程序先给原文片段编号，再由 Qwen 把编号填入三个 JSON 字段。在 120 份 Docker 报告中，仅用提示词时有 36 份输出符合规定的 JSON 结构，启用约束解码后增至 **119 份**。

同一份报告里，启动容器的命令可能触发故障，查看日志的命令则用于排查原因。为了区分这些操作，我们用冻结的 Qwen 编码原文，结合章节和列表等特征训练了[证据排名器](#证据排名与拒答)。在另外 101 份 Docker 报告上，排名器提取复现步骤的字符级 F1 为 **0.4463**，同一批报告上五种规则的最高值为 **0.3048**。

## 任务与示例

用户创建了一份名为 `München` 的报告，导出为 CSV 后，下载的文件名却变成了 `MÃ¼nchen.csv`。这是[示例文件](examples/issues.jsonl)中的第一条 Issue，编号为 `export-utf8`。去掉 Markdown 标题后，正文分成四段。[查看交互案例 ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#case)

| 片段编号 | 原文 | 字符区间 | 对应字段 |
| ---: | --- | --- | --- |
| 1 | 1. Create a report named ‘München’. | `[23, 58)` | 复现步骤 |
| 2 | 2. Export it as CSV. | `[59, 79)` | 复现步骤 |
| 3 | The download should preserve the report name. | `[103, 148)` | 预期行为 |
| 4 | The filename is MÃ¼nchen.csv. | `[170, 199)` | 实际行为 |

字符位置从原始正文的第 0 个字符算起，区间包含左端点，不含右端点。Qwen 在默认约束下生成了下面这组编号。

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
  <strong>图 1</strong>　模型把第 3 段的预期结果当成了操作。按章节校正后，步骤栏保留第 1、2 段。
</p>

复现这个问题要先创建报告，再导出 CSV，对应第 1、2 段。模型把第 1 段填进了实际行为，把第 3 段“文件名应当保持不变”当作第二步，漏掉了第 4 段里的乱码文件名。

这份报告有明确的 `Steps to reproduce` 标题。启用 `--refine-steps` 后，程序直接从该章节取回两条操作，将 `reproduction_steps` 改为 `[1, 2]`。这一步只改步骤栏，另外两个字段沿用原来的结果。

## 方法与实现

### 约束解码流程

[语法模块](src/native/grammar.cpp)内置两套语法。通用 JSON 语法用于重放论文实验中的参考输出。Issue 语法还规定了三个字段的名称、顺序和值类型，每个字段都是非负整数数组，也允许留空。片段编号的上限随报告变化，程序在生成结束后对照原文检查每个编号。[在交互实验室逐步查看掩码 ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#lab)

<p align="center">
  <img src="docs/figures/method-overview.svg" width="860" alt="从原文编号到证据回填。C++ 解码器构造掩码，Python 将掩码应用到 Qwen 的候选分数。">
  <br>
  <strong>图 2</strong>　解码器逐步筛选合法的 token。JSON 生成完毕后，程序按编号取回原文。
</p>

[解码器](src/native/token_decoder.cpp)为每份报告创建独立的解析会话。Qwen 给出下一个 token 的分数时，[推理模块](src/xgrammar_issue/inference.py)向会话查询一张与词表等长的位掩码。允许接续的 token 对应 1，其余对应 0。程序把掩码为 0 的候选分数设为 `−∞`，选出剩余候选中分数最高的一项。会话接受该 token 后，匹配器才读入它的字节、推进解析状态。整个对象可以合法结束时，解码器才放行结束符。

### 语法状态与跨规则匹配

设已生成的前缀为 `p`。如果在后面接上候选 token `t`，所得字节串 `p + t` 仍能补全为合法输出，掩码中 `t` 对应的位就取 1。全词表扫描要对每个候选做一次这样的判断。要复用判断结果，先要弄清它依赖哪一层语法规则。

Qwen 词表里的 `]}` 是一个 token。读到第一个字节 `]` 时，匹配器可以关闭当前数组。能否继续读入 `}` 来关闭外层对象，取决于这个数组属于哪个字段。

<p align="center">
  <img src="docs/figures/stack-recheck.svg" width="860" alt="同一个 token 在不同的数组调用位置得到不同的判断。第一个字段后需要逗号，最后一个字段后可以结束对象。">
  <br>
  <strong>图 3</strong>　首个数组后面还需要逗号，最后一个数组后面才允许出现 <code>}</code>。
</p>

`observed_behavior` 和 `reproduction_steps` 共用同一条整数数组规则。前者后面还有两个字段，后者已经是最后一个字段。若只按数组内部的位置缓存 `]}` 的判断，两处就会拿到相同的答案。

[匹配器](src/native/matcher.cpp)用有限状态图表示每条规则，用栈记录子规则结束后应返回的位置。建表时，匹配器从当前节点试读 token 的字节，能在本条规则内确定的结果直接记为接受或拒绝。像 `]}` 这样读到一半需要返回上层、又找不到局部接受路径的 token，会进入**未决列表**。解码时只需用当前完整栈复查这些 token，再把各条活跃解析路径允许的 token 合并起来。

### 自适应缓存表示

在数组里写完一个数值后，可用的分隔符很少。在 JSON 字符串内部，大量普通文本都能接在后面。前一种位置适合记下允许的 token，后一种位置往往只需记下被拒绝的 token。

<p align="center">
  <img src="docs/figures/cache-mechanism.svg" width="860" alt="同一组 96 个普通 token 在三个语法位置的局部判断。左侧保存接受列表，中间保存拒绝列表，右侧保存位图。蓝色键表示单独保存的未决项。">
  <br>
  <strong>图 4</strong>　同一组 96 个 token 在三个语法位置上的判断结果。蓝色按键对应需要查栈的未决项。
</p>

左图只有两个 token 可以直接接受。每个编号占 4 字节，接受列表共占 8 字节。若改用位图，算上结束符需要 97 位，按整字节存储要占 13 字节。中图只有两个拒绝项，拒绝列表最省空间。右图两种列表都比位图长。

[缓存编译器](src/native/token_decoder.cpp)为每个节点选用字节数最少的表示。设词表共有 `V` 个位置，直接接受、直接拒绝和需要复查的普通 token 数分别为 `A`、`R` 和 `U`，单个节点的缓存载荷为

$$
B = \min\left(4A,\;4R,\;\left\lceil V/8 \right\rceil\right) + 4U \quad \text{bytes}.
$$

三种表示都要另存未决列表。图中两个蓝色按键各占 4 字节，因此三个节点的总载荷依次为 16、16 和 21 字节。用拒绝列表生成掩码时，解码器先剔除拒绝项和未决项，再把通过查栈的未决项加回来。

### 建表时机与会话共享

默认的 `eager` 模式在创建解码器时为所有可建表节点生成缓存。只处理一两份报告时，许多节点可能一次也用不到。我们增加了 `lazy` 模式，等到第一次访问节点才建表。固定表示和自适应表示都支持这两种模式。只要语法和词表相同，不同报告的解析会话就能共享已经建好的条目。

论文第 3.1 节给出了局部分类、未决项复查和自适应存储方法。我们在此基础上实现了按需建表、Issue 语法和步骤校正。[技术设计](docs/DESIGN.md)还介绍了并发访问和跨 token 的 UTF-8 处理。

## 实验结果

原论文表 3 使用 Llama-3.1 8B 的词表。我们换用 Qwen2.5-0.5B-Instruct 的词表，并在全词表扫描和自适应缓存之间加入固定位图对照，分别测量预计算节省的时间和自适应存储节省的空间。

实验版本为 `0.3.0.dev2`，运行环境为 Apple M4 Max、64 GiB 内存和 macOS 15.7.3。Qwen 在 CPU 上使用 FP32 和 5 个线程，每次处理一份报告，按贪心策略解码。

### 掩码生成时间与缓存载荷

我们让各个解码器重放相同的前缀。通用 JSON 语法使用 100 条参考输出，共 6,814 个前缀。Issue 语法使用 15 份开发报告的生成记录，共 477 个前缀。每套语法预热一轮，随后计时三轮。

每一步都对照全词表扫描，逐位比较掩码，再检查解码器能否接受下一个 token，以及序列是否结束。固定缓存和自适应缓存采用全量或按需建表时，这三项检查的结果都与全扫描一致。

<p align="center">
  <img src="docs/figures/cache-results.svg" width="860" alt="固定缓存和自适应缓存的载荷、热态掩码耗时与全词表扫描对照。">
  <br>
  <strong>图 5</strong>　全量建表后的掩码生成时间与缓存载荷。载荷按有效数组元素所占的字节数计算。
</p>

在通用 JSON 语法下，全扫描每步要检查 151,643 个普通 token，使用缓存后平均只需复查约 1,659 个。生成一张掩码平均用时 146.184 ms，改用固定位图后为 1.084 ms，改用自适应缓存后为 1.083 ms。两种缓存复查的 token 相同，耗时也很接近。

两种缓存的差别主要在空间。逐节点选择表示后，JSON 语法的缓存载荷从 1,152,756 字节降至 339,940 字节，Issue 语法从 1,643,304 字节降至 249,348 字节。

### 首次响应与批处理耗时

处理第一份报告时，解码器还要花时间建表。我们先加载模型和词表，再交替使用两种策略创建解码器。每种策略用同一份报告测五次冷启动，其中第一次继续跑完全部 60 份报告。

| 自适应缓存策略 | 首个 token 耗时中位数 | 首份报告完成时间中位数 | 60 份报告总耗时 |
| --- | ---: | ---: | ---: |
| 全量建表 | 2.515 s | 2.870 s | 85.927 s |
| 按需建表 | 0.250 s | 1.170 s | 84.455 s |

按需建表把首份报告的完成时间中位数从 2.870 秒缩短到 1.170 秒，降幅约为 59.2%。整批 60 份报告中，两种策略生成的 token 序列和错误信息完全相同，这一次批处理的总耗时相差 1.47 秒。偶尔处理几份报告时，可以用 `--cache-policy lazy` 缩短首次等待。

### 输出格式与字段准确性

在文件名乱码的例子里，第 3 段能在原文中找到，却被填错了字段。因此我们分别检查 JSON 格式、片段编号和引文内容。

我们从 BEE 标注中重建 Docker 报告，排除早期实验用过的样本，另取 40 份开发报告和 120 份测试报告。提示词、校正规则和生成预算在开发集上确定，测试时沿用[固定配置](results/course/freeze.json)。测试集中有 73 份报告标注了复现步骤，另有 47 份没有。

表中的“结构通过”要求输出可以解析为字段和类型正确的 JSON。“完整通过”还要求每个编号都能定位到原文。各字段的 F1 按字符计算。我们先合并同一字段内重叠的区间，再汇总全部 120 份报告中预测、标注和两者重叠的字符数，计算 micro F1。未完整通过的记录中，能定位的引文也参与评分。

| 方法 | 结构通过 | 完整通过 | 实际行为 F1 | 预期行为 F1 | 复现步骤 F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 各字段取正文首块 | 120 | 120 | 0.3646 | 0.0630 | 0.2050 |
| 仅提取明确的步骤章节 | 120 | 120 | 0.0000 | 0.0000 | 0.2698 |
| Qwen 仅提示 | 36 | 33 | 0.0893 | 0.0330 | 0.1228 |
| Qwen 约束解码（默认） | 119 | 115 | 0.1047 | 0.0474 | 0.1294 |
| Qwen 约束解码 + 步骤校正 | 119 | 115 | 0.1047 | 0.0474 | 0.1667 |

两个规则基线直接组装 JSON。章节规则只抽取复现步骤，另外两个字段始终为空。三行 Qwen 结果使用相同的提示词和 192 个输出 token 的上限，最后两行共用一次生成的结果。

约束解码让 119 份报告通过了结构检查，其中 4 份引用了不存在的编号。余下 115 份的引文都能在原文中找到。步骤 F1 比仅用提示词时高 0.0067（按未舍入值计算）。按报告做 2,000 次配对重采样，差值的 95% 置信区间为 `[−0.0468, 0.0618]`。

### 用章节标题校正复现步骤

默认模型找到了 78.02% 的步骤标注字符，但它选出的文字里只有 7.06% 属于复现步骤。47 份没有步骤标注的报告中，模型给 45 份填了步骤。

[步骤校正模块](src/xgrammar_issue/step_policy.py)优先提取明确的步骤章节。没有可用章节时，它从模型选中的片段里剔除调用栈、键值表和十六进制转储。两份 Docker 报告展示了章节边界对抽取结果的影响。

| 测试报告 | 校正前后的变化 |
| --- | --- |
| `bee:docker:22581` | 步骤引文从 3,380 个字符缩短到 250 个字符，仍覆盖全部 168 个标注字符。 |
| `bee:docker:23138` | 操作分散在多个段落。改用显式章节后，原本命中的 983 个标注字符只保留了 33 个。 |

校正后，步骤精确率从 7.06% 升至 9.49%，F1 从 0.1294 升至 0.1667。召回率从 78.02% 降到 68.72%，降幅为 9.30 个百分点，超过[预设的 5 个百分点上限](docs/PROGRESSION.md)。因此只有启用 `--refine-steps` 才会执行校正。

只按章节标题提取，步骤 F1 在这组实验中最高（0.2698），召回率却只有 23.60%。120 份报告里，这条规则只给 21 份返回了结果。我们回看余下的 99 份报告，发现[其中 53 份标有复现步骤](docs/EVIDENCE_PLAN.md#1-怎么判断项目值得用)。

[完整结果与配对区间](docs/COURSE_RESULTS.md) · [系统计时](results/course/system.json) · [应用指标](results/course/test.json) · [历史实验](docs/RESULTS.md)

## 证据排名与拒答

[Docker 报告 18469](docs/EVIDENCE_RESULTS.md#1-为什么两种用法的结论不同) 接近文末才写到复现步骤。用户先把镜像仓库部署在 Nginx 后面，再配置 Nginx，让仓库可以通过 443 端口访问。最后，用户在推送镜像时省略了端口号，推送随即失败。

这三步从第 5,454 个字符附近才开始。为了把相关句子排到前面，我们按行和句子把正文切成短片段，固定 Qwen 的参数，读取隐藏层表示来给片段打分。每个输入窗口只需一次前向计算。排名器直接从原文选段，不再生成编号，也不调用语法掩码。

<p align="center">
  <img src="docs/figures/evidence-ranking.svg" width="860" alt="上方按分数推荐最多 300 个字符。下方先判断整篇报告，再结合邻段选出步骤，任一环节证据不足时都能留空。">
  <br>
  <strong>图 6</strong>　上方按分数排列阅读顺序。下方筛选可以填进步骤栏的片段，再按原文顺序返回。
</p>

### 每份报告先读 300 个字符

我们用 823 份带标注的报告训练三个线性分类器，分别识别实际行为、预期行为和复现步骤。根据开发集上的表现，我们选用 Qwen 第 24 层的表示和结构特征，在另外 301 份报告上做比较。

同一组分数可以用来推荐阅读顺序，也可以用来自动填写步骤栏。

- **推荐阅读**按步骤分数从高到低展示片段，每份报告最多展示 300 个字符。阅读覆盖率表示这些片段覆盖了全部步骤标注字符的百分之几。
- **自动抽取**只保留分数达到阈值的片段。表中的步骤 F1 按这些引文计算。

表中规则和轻量模型的各项指标分别取同组最高分。

| 测试集 | 规则步骤 F1 | Qwen 步骤 F1 | 规则覆盖率 | 轻量模型覆盖率 | Qwen 覆盖率 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Docker，101 份 | 0.3048 | 0.4463 | 48.85% | 53.35% | 65.01% |
| Firefox，100 份 | 0.5916 | 0.6440 | 58.94% | 71.78% | 78.00% |
| WordPress Android，100 份 | 0.5551 | 0.6357 | 86.57% | 82.35% | 88.53% |

101 份 Docker 报告共有 9,811 个字符被标为复现步骤。每份最多展示 300 个字符，Qwen 推荐的片段覆盖了其中 6,378 个，覆盖率为 **65.01%**。相比按章节、列表和操作动词等线索排序的规则，覆盖率提高了 16.16 个百分点。与使用相同标注训练的 TF-IDF 加结构特征模型相比，覆盖率提高了 11.66 个百分点。两项差值的[配对 95% 置信区间](docs/EVIDENCE_RESULTS.md#相对最强对照的差值)都高于零。

这批报告中有 83 份无法按标题提取步骤。单看这 83 份，Qwen 覆盖了 **65.60%** 的步骤标注字符，表现最好的规则覆盖了 48.12%。

回到全部 101 份报告，按阈值自动抽取的引文命中了 4,032 个字符，召回率为 **41.10%**。报告 18469 就能解释这个差别。五种规则和 TF-IDF 推荐的前 300 个字符都没覆盖那三步操作，Qwen 推荐的片段包含了全部 190 个步骤字符。其中有些片段虽然排名靠前，分数却低于抽取阈值，最后写进步骤栏的只剩 62 个标注字符。

[论文与实验设计](docs/EVIDENCE_PLAN.md) · [排名结果与反例](docs/EVIDENCE_RESULTS.md) · [使用与复算](docs/EVIDENCE_REPRODUCTION.md)

### 根据整份报告判断是否有复现步骤

同一批 Docker 报告中，有 40 份没有步骤标注，排名器却给其中 13 份填了步骤。在[示例报告 `export-trace`](examples/triage.jsonl) 中，用户为了排查故障才执行 `docker logs exporter`，排名器却把这条命令选作了复现步骤。

我们在逐段筛选前加了一次报告级判断。分类器汇总 Qwen 第 16 层和第 24 层的分数，结合章节、列表和相邻片段判断报告里有没有复现步骤。整篇得分低于阈值时，程序把步骤栏留空，这就是报告级拒答。通过判断后，另一个分类器再结合上下文逐段选择操作。实际行为和预期行为沿用原排名器的结果。

箭头左侧是原排名器的结果，右侧是加入报告级判断和邻段选择后的结果。误报只统计没有步骤标注的报告。一份报告有多段标注时，每一段都至少命中一半字符，才算全部找回。

| 数据 | 步骤精确率 | 步骤召回率 | 步骤 F1 | 无步骤误报 | 多段标注全部找回 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Docker，原 101 份 | 48.83% → 54.34% | 41.10% → 50.62% | 0.4463 → 0.5241 | 13/40 → 7/40 | 8/28 → 10/28 |
| 20 个新项目，785 份 | 58.51% → 61.47% | 48.88% → 44.63% | 0.5326 → 0.5171 | 95/333 → 31/333 | 52/219 → 64/219 |

在 20 个新项目上，误报从 95 份降至 31 份（28.53% → 9.31%）。精确率提高了 2.96 个百分点，配对 95% 置信区间为 `[−1.13, 7.09]` 个百分点。多段步骤全部找回的报告从 52 份增至 64 份，整体字符召回率却下降了 4.25 个百分点。

### 只有一句话的复现步骤

[逐份对照](docs/PROJECT_REVIEW.md)发现，召回率下降主要来自只有一段步骤标注、程序又没识别到章节或列表的报告。在这类报告里，片段分类器单独使用时，能在 125 份报告中找到至少一部分步骤。加上整篇判断后，其中 45 份的步骤栏变成了空白。

`HBASE-187` 全文只有两句话。用户先说运行 `ant test` 或 `ant test-contrib` 会超时，接着说日志没有提供线索。片段分类器选中了第一句，但整篇得分低于阈值，步骤栏最终留空。

在 20 个新项目上，保持片段阈值不变，关闭整篇判断，召回率回升到 55.14%，误报也回升到 79 份。我们又从 Firefox 和 WordPress Android 另取 530 份报告，尝试在整篇得分不足时[保留一段高分引文](docs/RECALL_CHECK.md)。召回率提高了 1.74 个百分点，精确率下降了 0.16 个百分点。我们把精确率不下降作为采用条件，因此这条规则只保留在评测脚本中。

Docker 和 20 个新项目的召回率都低于预设的 60%，默认命令仍使用约束解码。核查长报告时，可以先看[按分数排序的原文](#试用证据排名与拒答)。若希望减少误填，可以用 `xgrammar_issue.steps`，再单独核查只有一句操作描述的报告。

[使用与复算](docs/STEP_REPRODUCTION.md) · [逐项目结果与失败案例](docs/STEP_RESULTS.md) · [验收标准](docs/STEP_PLAN.md)

## 快速开始

以下命令适用于 macOS 和 Linux。准备好 Git、[uv](https://github.com/astral-sh/uv)、C++17 编译器和 CMake 3.18 或更高版本，然后用 Python 3.12 安装核心模块和测试依赖。核心测试无需模型权重和外部数据。

```bash
git clone https://github.com/HEYWEEN/XGrammar-Issue-Extractor.git
cd XGrammar-Issue-Extractor
uv venv --python 3.12
uv pip install '.[test]'
.venv/bin/python -m pytest -q
```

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

第一条结果的 `reproduction_steps` 包含下面这段引文。用原文切片 `body[59:79]` 就能核对。`start` 和 `end` 按 Unicode 字符计数，从 0 开始，右端点不计入引文。

```json
{"id": 2, "start": 59, "end": 79, "text": "2. Export it as CSV."}
```

对同一批输入启用 `--refine-steps`，把结果另存为 `refined.jsonl`。

```bash
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input examples/issues.jsonl --output results/raw/refined.jsonl \
  --device auto --refine-steps
```

对照两份文件里的 `export-utf8`，可以看到步骤编号从 `[2, 3]` 变为 `[1, 2]`。校正后的记录多了一个 `step_source` 字段。`section` 表示按章节提取，`filtered_model` 表示从模型选段中剔除了诊断信息，`model` 表示沿用模型的选择。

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
- `--device auto` 优先使用 CUDA，否则使用 CPU。`--max-input-tokens` 默认为 8192，超出预算的报告整条进入复核。`--max-new-tokens` 默认为 192。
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

完成[推理依赖安装与模型下载](#用-qwen-抽取示例报告)后，即可在 CPU 上运行这三个模块。命令会加载仓库里的[分类器参数](results/ranking)和[步骤选择参数](results/steps/parameters.json)。[示例文件](examples/triage.jsonl)包含三份围绕 CSV 导出编写的报告。

先把第一份报告的正文保存为 Markdown，查看程序建议先读的 300 个字符。换用自己的报告时，给 `--input` 传入 UTF-8 文本文件即可。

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

用户先打开报告，再导出 CSV。`reading_order` 却把 `Click Export and choose CSV.` 排在 `Open a saved report.` 前面，因为它按步骤分数排序。要还原操作顺序，按 `start` 从小到大读即可。最后一段如果在 300 个字符处截断，`partial` 为真。

在同一个终端运行下面的命令，比较两种方法给三份报告填写的复现步骤。两份 JSONL 输出都保留了三个字段和原文坐标。最后一段 Python 代码只打印步骤，便于逐条比较。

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

如果 `step_decision` 为 `below_span_threshold`，说明报告通过了整篇判断，但没有一个片段达到引用阈值。两种留空情况都可以用 `reading` 查看原文。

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

**源码阅读顺序**

- [matcher.cpp](src/native/matcher.cpp) 判断哪些 token 需要查栈，[token_decoder.cpp](src/native/token_decoder.cpp) 选择缓存表示、复查未决项并生成掩码。[replay_masks.py](benchmarks/replay_masks.py) 逐位比对缓存与全扫描的结果。
- [cli.py](src/xgrammar_issue/cli.py) 逐行读取 Issue，交给 [extraction.py](src/xgrammar_issue/extraction.py) 处理。[evidence.py](src/xgrammar_issue/evidence.py) 给原文分块，等 [inference.py](src/xgrammar_issue/inference.py) 生成编号后再取回引文。
- [ranking](src/xgrammar_issue/ranking) 给候选片段打分，[reading.py](src/xgrammar_issue/reading.py) 按分数排列引文，[steps](src/xgrammar_issue/steps) 结合整篇报告和相邻片段筛选步骤。[这组示例](examples/triage.jsonl)可以用来比较两种选段方法。

[样例](examples) · [准备脚本](scripts) · [实验与评测](benchmarks) · [结果归档](results) · [测试](tests) · [技术文档](docs)

## 实验复现

安装测试依赖后，运行下面的命令，从归档计时记录重算系统实验表。`cmp` 逐字节比较两份结果。文件相同时，命令静默退出，退出码为 0。

```bash
saved=results/course
.venv/bin/python benchmarks/verify_system.py \
  --json "$saved/json.json.gz" --issue "$saved/issue.json.gz" \
  --capture "$saved/cold.json.gz" | cmp - "$saved/system.json"
```

复算抽取指标时，先按[数据准备与划分](docs/EXPERIMENTS.md#数据划分和离线复算)从 BEE 标注包重建报告正文和字符区间，生成两套划分。然后按[实验复现说明](docs/REPRODUCTION.md)核对输入摘要、字段得分与置信区间。

重新测量性能可分别运行[掩码重放](benchmarks/replay_masks.py)、[冷启动计时](benchmarks/capture_issues.py)和[应用评测](benchmarks/study_issues.py)。复现说明列出了线程设置、运行顺序和输出预算。默认 CLI 只生成一轮，应用评测另有两轮草稿生成的对照。

复算排名、拒答和召回诊断时，可以直接使用归档分数。按表格顺序准备数据，三次复算共用同一个临时目录。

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
