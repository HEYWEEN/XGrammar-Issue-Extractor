<p align="center">
  <a href="https://heyween.github.io/XGrammar-Issue-Extractor/"><img src="docs/figures/logo-horizontal.svg" width="430" alt="XGrammar Issue Extractor"></a>
</p>

<h1 align="center">Reproducing XGrammar’s Adaptive Mask Cache<br>for Evidence Extraction from GitHub Issues</h1>

<p align="center">Course project · Foundations of Large Language Models</p>

<p align="center">
  <a href="README.md"><img src="docs/badges/read-in-chinese.svg" alt="切换到简体中文" height="22"></a>
  <a href="https://heyween.github.io/XGrammar-Issue-Extractor/"><img src="docs/badges/website-en.svg" alt="Project website and live demo (in Chinese)" height="22"></a>
</p>

| Team member and student ID | Research and design | Implementation and evaluation |
| --- | --- | --- |
| **Yiwen He**<br>Team lead<br>241051011 | Led paper selection and the study of XGrammar. Defined the reproduction scope, application and experiments. | Designed the architecture and implemented byte-level matching and the parser stack. Led integration, analysis and delivery. Built the project website. |
| **Xufeng Chen**<br>241276025 | Reviewed structured generation and mask caching. Designed comparisons of fixed and adaptive storage, including on-demand construction. | Implemented cache entries and checks for deferred tokens. Built the replay benchmark, compared masks bit by bit and measured payload, build time and per-step cost. |
| **Zehao Chen**<br>241051006 | Studied constrained decoding, draft-assisted generation, model integration and how Qwen tokens encode byte sequences. | Integrated Qwen and Transformers, mapped vocabulary entries and applied masks. Built the batch CLI and tested truncation, malformed input and recovery across reports. |
| **Chengyao Li**<br>241098131 | Reviewed bug report extraction and quality assessment. Compared datasets and annotations, then defined the three fields, rule baselines and metrics. | Reconstructed BEE reports, mapped character spans and split the data. Computed field scores and paired confidence intervals. Documented errors and reproduction steps. |

<p align="center">
  <a href="#motivation">Motivation</a> ·
  <a href="#overview">Overview</a> ·
  <a href="#worked-example">Example</a> ·
  <a href="#how-it-works">Method</a> ·
  <a href="#results">Results</a> ·
  <a href="#ranking-and-abstention">Ranking and abstention</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#project-structure">Project structure</a> ·
  <a href="#reproducing-the-experiments">Reproduction</a>
</p>

## Motivation

GitHub issues often mix the actions that triggered a bug with the steps the reporter took to investigate it. We wanted a language model to distinguish the two and organize the original passages into JSON for batch processing and manual review. We chose to reproduce XGrammar’s adaptive token mask cache to study how to enforce that structure while reducing the cost of repeated vocabulary scans.

## Overview

We reproduced the **adaptive token mask cache** from Section 3.1 of [XGrammar](https://arxiv.org/abs/2411.15100) in C++17 and integrated Qwen2.5-0.5B-Instruct in Python. The [command-line tool](#quick-start) extracts steps to reproduce, observed behavior and expected behavior from GitHub issues. Each excerpt includes its character offsets in the original report.

At every step of JSON generation, the decoder must determine which tokens the grammar allows. Scanning over 150,000 Qwen tokens repeats many of the same checks. We cache decisions that a single rule can settle and recheck only the candidates that depend on surrounding rules. Across 7,291 replayed prefixes, the cached masks matched a full vocabulary scan bit for bit. For the Issue grammar, mean time per mask fell from **22.748 ms to 0.748 ms**. Compared with fixed bitmaps, adaptive storage cut cache payload by **70.5% for JSON** and **84.8% for the Issue grammar**.

The program numbers the source blocks, asks Qwen to assign their IDs to three fields and retrieves the corresponding text. On 120 Docker reports, 36 outputs matched the required structure with prompting alone. Constrained decoding raised that count to **119**.

Steps to reproduce can be scattered throughout a report. To locate these actions, we trained an [evidence ranker](#ranking-and-abstention) on frozen Qwen representations and structural features such as headings and lists. On a separate set of 101 Docker reports, the ranker achieved a character-level F1 of **0.4463** for steps to reproduce. The best of five rules scored **0.3048** on the same reports.

## Worked example

To reproduce a bug, a maintainer needs to know what the user did, what happened and what the user expected. The extractor selects passages that directly answer each question. A field without supporting text should contain an empty list `[]`.

Each line in the [example file](examples/issues.jsonl) contains one issue. The first issue, `export-utf8`, has the following `body`.

```markdown
### Steps to reproduce
1. Create a report named ‘München’.
2. Export it as CSV.

### Expected behavior
The download should preserve the report name.

### Actual behavior
The filename is MÃ¼nchen.csv.
```

The user exports a report named `München` as CSV and gets a file named `MÃ¼nchen.csv`. The default extractor skips the three Markdown headings and numbers the two actions, the expected outcome and the actual outcome from 1 to 4 in source order. Qwen sees the four blocks and their IDs.

| Field | What the issue says | Correct IDs | Default | With `--refine-steps` |
| --- | --- | --- | --- | --- |
| `observed_behavior` | The filename is `MÃ¼nchen.csv` | `[4]` | `[1]` | `[1]` |
| `expected_behavior` | The download should keep the report name | `[3]` | `[]` | `[]` |
| `reproduction_steps` | Create the report, then export it as CSV | `[1, 2]` | `[2, 3]` | `[1, 2]` |

The [command-line tool](#extract-example-issues-with-qwen) looks up each ID in the source. Both modes selected block 2, shown below. The slice `body[59:79]` retrieves the same text from the original body. Offsets count headings and line breaks.

```json
{"id": 2, "start": 59, "end": 79, "text": "2. Export it as CSV."}
```

<p align="center">
  <img src="docs/figures/issue-example.svg" width="860" alt="The default output lists the export action and expected result as steps. Section refinement selects the create and export actions.">
  <br>
  <strong>Figure 1.</strong> Qwen treats the expected outcome in block 3 as an action. Section refinement retrieves blocks 1 and 2 under <code>Steps to reproduce</code>.
</p>

The record has `status` set to `ok` because the structure is valid and every ID resolves to text. Qwen still assigned block 1, the action of creating a report, to observed behavior. The `--refine-steps` option changes only the steps field and leaves both behavior fields as Qwen generated them. [Compare the source and output online ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#case)

## How it works

### Constrained decoding

All three fields in the example store block IDs in arrays. Once the decoder reads a field name, the grammar determines which symbols can follow. The [Issue grammar](src/native/grammar.cpp) specifies field names, order and value types. Each array may be empty or contain nonnegative integers. Since the number of blocks varies by report, the application checks ID bounds after generation. [Step through decoding in the interactive lab ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#lab)

<p align="center">
  <img src="docs/figures/method-overview.svg" width="860" alt="A C++ decoder checks the grammar. Python masks Qwen’s scores, decodes block IDs and retrieves the excerpts.">
  <br>
  <strong>Figure 2.</strong> A mask restricts each decoding step. The program looks up the quoted text by ID once the JSON is complete.
</p>

The [decoder](src/native/token_decoder.cpp) creates a parsing session for each report. When Qwen produces the next set of scores, the [inference module](src/xgrammar_issue/inference.py) queries a bitmask with one bit per vocabulary entry. A 1 allows the token. A 0 sets its score to `−∞`. Greedy decoding selects the highest remaining score. The matcher consumes the token’s bytes and advances the parser only when the session accepts that token. It allows the end-of-sequence token once the object can legally end.

### Tokens that cross grammar rules

For a prefix `p` and an ordinary token `t`, the mask bit is 1 if the bytes of `p + t` can still be completed into a valid output. A full vocabulary scan checks each candidate. All three fields share the same array rule. Which checks can the decoder reuse across fields?

Consider the single Qwen token `]}`. Its first byte, `]`, closes an array. Whether the next byte, `}`, is legal depends on which field owns the array.

<p align="center">
  <img src="docs/figures/stack-recheck.svg" width="860" alt="The first array must be followed by a comma. The final array can be followed by a closing brace.">
  <br>
  <strong>Figure 3.</strong> The first array must be followed by a comma. Only the last array can be followed by <code>}</code>.
</p>

Suppose the decoder cached a rejection of `]}` inside the `observed_behavior` array. Reusing it in the final `reproduction_steps` array would block a valid ending.

The [matcher](src/native/matcher.cpp) represents each rule as a finite-state graph. A stack records where to resume when a subrule ends. At build time, the matcher tries the bytes of each token from the current node. It stores local decisions as accepted or rejected. If a token crosses a return to the caller and no local path establishes acceptance, the matcher **defers the decision**. At runtime, the decoder checks deferred tokens against the full stack and takes the union of allowed tokens across active paths.

### Adaptive cache storage

Few delimiters can follow a number in an array. Inside a JSON string, most ordinary text tokens can appear. An accept list can be short in the first case and a reject list short in the second.

<p align="center">
  <img src="docs/figures/cache-mechanism.svg" width="860" alt="Three positions over the same 96 tokens favor an accept list, a reject list and a bitmap. Blue keys need a stack check.">
  <br>
  <strong>Figure 4.</strong> The same 96 tokens at three grammar positions. Blue keys need a stack check.
</p>

On the left, just two IDs are accepted locally. At 4 bytes each, the list costs 8 bytes. A bitmap needs 97 bits including the end-of-sequence slot, or 13 whole bytes. In the middle, only two IDs are rejected, so the reject list wins. On the right, both lists are long enough that the bitmap is smaller.

The paper uses accept lists, reject lists and bitmaps for different distributions of local decisions. Our [cache compiler](src/native/token_decoder.cpp) picks the smallest encoding in bytes for each node. Let `V` be the number of vocabulary slots, including end-of-sequence tokens. Of the ordinary tokens, let `A` be accepted locally, `R` rejected locally and `U` deferred. The payload per node is

$$
B = \min\left(4A,\;4R,\;\left\lceil V/8 \right\rceil\right) + 4U \quad \text{bytes}.
$$

Every encoding stores the same deferred list, so only the first three terms affect the choice. The two blue keys add 8 bytes in each case, bringing the three totals to 16, 16 and 21 bytes. When using a reject list, the decoder first removes rejected and deferred tokens from consideration, then restores deferred tokens that pass the full stack check.

### When to build and share the cache

The default `eager` policy builds entries for all eligible nodes when the decoder starts. A short batch may visit only a fraction of those nodes. We added `lazy` construction to build each entry on its first use. Both policies work with fixed and adaptive storage. Sessions that use the same grammar and vocabulary can share the cache.

Section 3.1 of the paper describes local classification, deferred checks and adaptive storage. We implemented those mechanisms and added on-demand construction, the Issue grammar and step refinement. The [design notes](docs/DESIGN.md) cover concurrent cache access and UTF-8 sequences split across tokens.

## Results

[Table 3 of the paper](https://arxiv.org/html/2411.15100#S4.SS3) adds optimizations one at a time using the general JSON grammar and the Llama-3.1 8B vocabulary. Adding the adaptive cache after node merging reduced mean mask generation time from 38.280 ms to 0.154 ms.

We replayed two grammars with the Qwen2.5-0.5B-Instruct vocabulary and added a fixed-bitmap baseline. Comparing that baseline with a full scan measures the time saved by precomputation. Comparing the two caches holds the rechecked tokens constant and isolates the storage cost of each encoding.

We tested version `0.3.0.dev2` on an Apple M4 Max with 64 GiB of memory and macOS 15.7.3. We ran Qwen on the CPU in FP32 with 5 threads, using greedy decoding on one report at a time.

### Mask generation time and cache payload

We replayed the same prefixes through each decoder. For general JSON, 100 reference outputs from `json-mode-eval` yielded 6,814 prefixes. For the Issue grammar, generations from 15 development reports yielded 477 prefixes. Each grammar had one warm-up round followed by three timed rounds. The timings in Figure 5 cover mask generation alone.

At each step we compared every mask bit, acceptance of the next token and termination state against a full vocabulary scan. Both fixed and adaptive caches matched the scan on both traces under eager and lazy construction.

<p align="center">
  <img src="docs/figures/cache-results.svg" width="860" alt="Mask generation time and cache payload for vocabulary scans, fixed bitmaps and adaptive storage on both grammars.">
  <br>
  <strong>Figure 5.</strong> Mask generation time after eager construction. Payload counts the bytes occupied by live array elements.
</p>

On general JSON, a full scan checks 151,643 ordinary tokens per step. Each cache leaves about 1,659 for the matcher to recheck. Mean time per mask was 146.184 ms for a full scan, 1.084 ms with fixed bitmaps and 1.083 ms with adaptive storage. For the Issue grammar, the corresponding times were 22.748 ms, 0.753 ms and 0.748 ms.

The larger difference between the two caches was in storage. Choosing the encoding per node reduced the JSON payload from 1,152,756 to 339,940 bytes and the Issue payload from 1,643,304 to 249,348 bytes.

### First response and batch timing

With the model and vocabulary already loaded, we alternated the two construction policies across five cold starts per policy, using the same first report. The first run for each policy continued through all 60 reports. The other four stopped after the first report.

| Adaptive cache policy | Median time to first token | Median time to first report | Total for 60 reports |
| --- | ---: | ---: | ---: |
| Eager | 2.515 s | 2.870 s | 85.927 s |
| Lazy | 0.250 s | 1.170 s | 84.455 s |

Lazy construction cut median time to the first completed report from 2.870 to 1.170 seconds, a reduction of about 59.2%. The two policies produced identical token sequences and errors across all 60 reports. Total runtime differed by 1.47 seconds in the single paired batch run. For short runs, use `--cache-policy lazy` to reduce startup time.

### Output structure and field accuracy

In Figure 1, block 3 exists but describes the expected outcome. We checked whether the program could parse the three fields, whether every ID pointed to a source block and how closely the quotes matched human annotations for each field.

We reconstructed Docker reports from BEE annotations. After excluding reports used in earlier development and evaluation, we selected 40 development reports and 120 test reports. We chose the prompt, step refinement rules and generation budget on the development set, then [froze the configuration](results/course/freeze.json). Of the 120 test reports, 73 had annotated steps and 47 had none.

The first two counts measure reports with valid JSON fields and types, then reports that also have valid IDs. We merge overlapping ranges within each field of each report and pool character counts across all 120 reports. Character-level micro F1 is twice the number of matching characters divided by the sum of predicted and annotated characters. Usable quotes still count when other IDs fail to resolve.

| Method | Valid structure | Valid structure and IDs | Observed F1 | Expected F1 | Steps F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| First block for each field | 120 | 120 | 0.3646 | 0.0630 | 0.2050 |
| Explicit steps section only | 120 | 120 | 0.0000 | 0.0000 | 0.2698 |
| Qwen, prompt only | 36 | 33 | 0.0893 | 0.0330 | 0.1228 |
| Qwen, constrained (default) | 119 | 115 | 0.1047 | 0.0474 | 0.1294 |
| Qwen, constrained with step refinement | 119 | 115 | 0.1047 | 0.0474 | 0.1667 |

Both rules construct valid records directly. The section rule leaves the other two fields empty. All model variants use the same base prompt and a limit of 192 output tokens. The last two rows share the same generations.

One constrained output reached the length limit before closing the JSON object. Four others cited nonexistent IDs. The remaining 115 passed both checks. Compared with prompting alone, the difference in steps F1 was +0.0067 using unrounded scores. The 95% confidence interval was `[−0.0468, 0.0618]` across 2,000 paired bootstrap resamples of reports.

### Refining steps with section headings

The default model recovered 78.02% of annotated step characters, but only 7.06% of the characters it selected belonged to steps. It returned steps for 45 of the 47 reports without step annotations.

The [refinement module](src/xgrammar_issue/step_policy.py) uses an explicit steps section when available. Otherwise, it removes stack traces, key-value tables and hex dumps from the selected blocks. Both examples below yielded shorter quotes, with very different effects on recall.

| Test report | Effect of refinement |
| --- | --- |
| `bee:docker:22581` | The quoted text shrank from 3,380 to 250 characters while retaining all 168 annotated characters. |
| `bee:docker:23138` | Actions spanned several paragraphs. Of the 983 annotated characters previously found, only 33 remained after refinement. |

Refinement raised step precision from 7.06% to 9.49% and F1 from 0.1294 to 0.1667. Recall fell from 78.02% to 68.72%. The drop of 9.30 percentage points exceeded the [preset limit of 5 percentage points](docs/PROGRESSION.md), so refinement remains optional via `--refine-steps`.

The section-only rule achieved the highest steps F1 in this comparison (0.2698), with 23.60% recall. It returned steps for just 21 of 120 reports. Of the other 99, [53 contained annotated steps](docs/EVIDENCE_PLAN.md#1-怎么判断项目值得用).

[Full results and paired intervals](docs/COURSE_RESULTS.md) · [System timings](results/course/system.json) · [Extraction metrics](results/course/test.json) · [Earlier experiments](docs/RESULTS.md)

## Ranking and abstention

The three actions in [Docker report 18469](docs/EVIDENCE_RESULTS.md#1-为什么两种用法的结论不同) begin around character 5,454, near the end of the report. The user set up a registry behind Nginx, configured Nginx to expose it on port 443 and pushed an image without specifying the port. The push failed.

To bring passages like this to the top, we split each report into short spans along line and sentence boundaries. Qwen encodes each window of up to 1,024 tokens in one forward pass. For each span, we concatenate its mean hidden state and the hidden state of its last token, then combine them with features such as headings and lists. The ranker scores the source spans directly, without generating IDs or applying grammar masks.

<p align="center">
  <img src="docs/figures/evidence-ranking.svg" width="860" alt="The upper path ranks excerpts within a 300-character budget. The lower path checks the report and scores spans in context.">
  <br>
  <strong>Figure 6.</strong> The upper path ranks excerpts for review. The lower path filters actions and returns them in source order.
</p>

### Comparing extractors on the same reports

We froze Qwen and trained three linear classifiers on 823 annotated reports, one each for observed behavior, expected behavior and steps to reproduce. We chose layer 24 with structural features and set the extraction threshold for each field on the development set. A span can qualify for more than one field.

We evaluated the ranker on 301 held-out reports. The 101 Docker reports below are separate from the 120 used in the previous experiment. We reran the default constrained decoder on these 101 reports. The TF-IDF and Qwen rankers share the same training annotations and structural features.

| Method | Observed F1 | Expected F1 | Steps F1 |
| --- | ---: | ---: | ---: |
| Qwen with constrained decoding | 0.1562 | 0.0097 | 0.1103 |
| Rule using headings, lists and action cues | 0.2910 | 0.4515 | 0.3048 |
| TF-IDF + structural features | 0.6711 | **0.5524** | 0.3559 |
| Qwen layer 24 + structural features | **0.7375** | 0.4820 | **0.4463** |

Among these four methods, the Qwen ranker scored highest on observed behavior and steps. TF-IDF scored highest on expected behavior. For steps, the Qwen ranker beat the best of five rules by 0.1415 F1, with a paired 95% confidence interval of `[0.0269, 0.2357]`. The difference from the better of two lightweight models was +0.0904, with an interval of `[−0.0220, 0.1832]`.

### Reading up to 300 characters per report

Automatic extraction keeps only spans that meet the score threshold. A maintainer can also read candidate spans in descending score order. For report 18469, all five rules and TF-IDF missed the three actions in their first 300 characters. Qwen’s first 300 characters covered all 190 annotated step characters. The automatic extractor retained 62 of them.

**Reading coverage** is the fraction of annotated step characters shown under a budget of 300 characters per report. Across 101 Docker reports, Qwen’s suggested excerpts covered 6,378 of 9,811 annotated characters, or **65.01%**. Automatic extraction recovered 4,032 of them, for **41.10% recall**.

Each cell shows **steps F1 for automatic extraction / reading coverage**. For each metric, we report the best of five rules and the better of two lightweight models, one with structural features alone and one with TF-IDF added. We held Firefox and WordPress Android out of training and model selection.

| Test set | Rules | Lightweight models | Qwen ranker |
| --- | ---: | ---: | ---: |
| Docker, 101 reports | 0.3048 / 48.85% | 0.3559 / 53.35% | 0.4463 / 65.01% |
| Firefox, 100 reports | 0.5916 / 58.94% | 0.5114 / 71.78% | 0.6440 / 78.00% |
| WordPress Android, 100 reports | 0.5551 / 86.57% | 0.4372 / 82.35% | 0.6357 / 88.53% |

On Docker, Qwen’s reading coverage exceeded the best rule by 16.16 percentage points and TF-IDF with structural features by 11.66 points. Both [paired 95% confidence intervals](docs/EVIDENCE_RESULTS.md#相对最强对照的差值) were above zero. On the 83 reports where the section rule returned no steps, Qwen covered **65.60%** of annotated step characters and the best rule covered 48.12%. On WordPress Android the best rule already covered 86.57%, leaving a gap of 1.96 points in Qwen’s favor.

[Research and experimental design](docs/EVIDENCE_PLAN.md) · [Ranking results and counterexamples](docs/EVIDENCE_RESULTS.md) · [Usage and reproduction](docs/EVIDENCE_REPRODUCTION.md)

### Deciding when to leave steps empty

Of the 40 Docker reports without annotated steps, the ranker returned steps for 13. The [sample report `export-trace`](examples/triage.jsonl) illustrates this error. The user ran `docker logs exporter` to investigate an earlier failure, but the ranker listed the command as a step to reproduce it.

Using the original 823 training reports, we trained two classifiers. The first combines span scores from Qwen layers 16 and 24 with signals from headings and lists to decide whether the report contains steps. When the report score falls below the threshold, the classifier abstains and the steps field stays empty. Otherwise, a second classifier evaluates spans in the context of their neighbors. Observed and expected behavior carry over from the original ranker.

The arrows compare the original ranker with the version that adds report and neighboring span checks. We revisited the 101 Docker reports and evaluated transfer on 785 reports from 20 new projects. False positives count only reports without annotated steps. A multi-span report counts as fully recovered when predictions cover at least half of each annotated span.

| Evaluation set | Step precision | Step recall | Steps F1 | False positives | All spans recovered |
| --- | ---: | ---: | ---: | ---: | ---: |
| Docker, 101 reports revisited | 48.83% → 54.34% | 41.10% → 50.62% | 0.4463 → 0.5241 | 13/40 → 7/40 | 8/28 → 10/28 |
| 20 new projects, 785 reports | 58.51% → 61.47% | 48.88% → 44.63% | 0.5326 → 0.5171 | 95/333 → 31/333 | 52/219 → 64/219 |

On the 20 new projects, false positives fell from 95 reports to 31 (28.53% to 9.31%). Precision rose by 2.96 percentage points, with a paired 95% confidence interval of `[−1.13, 7.09]` points. The number of multi-span reports with every span recovered increased from 52 to 64, while overall recall dropped by 4.25 points. The first metric counts reports. Recall counts characters and includes reports with only one annotated span.

### Which steps did the report check miss?

The [recall analysis](docs/PROJECT_REVIEW.md) traced most of the lost characters to reports with a single annotated span and no detected section or list. On its own, the span classifier found at least part of the steps in 125 such reports. The report-level check rejected 45 of them.

`HBASE-187` consists of just two sentences. The first says that running `ant test` or `ant test-contrib` times out. The second says the logs offer no clues. The span classifier selected the first sentence, but the report score fell below the threshold and the steps field stayed empty.

To isolate the effect of the report check, we kept span scores and their threshold fixed. On the 20 new projects, turning on the report check reduced false positives from 79 to 31 and lowered recall from 55.14% to 44.63%.

On 530 additional reports from Firefox and WordPress Android, we tested [keeping one high-scoring span](docs/RECALL_CHECK.md) when the report check failed. Recall rose by 1.74 percentage points and precision fell by 0.16 points. We had required precision to hold steady or improve, so the rule remains in the evaluation scripts.

With abstention enabled, recall fell short of the 60% target on both sets. For long reports, [review the ranked excerpts](#try-ranking-and-abstention). When using `xgrammar_issue.steps` to reduce false positives, check reports where a single sentence may contain the entire procedure.

[Usage and reproduction](docs/STEP_REPRODUCTION.md) · [Per-project results and failures](docs/STEP_RESULTS.md) · [Acceptance criteria](docs/STEP_PLAN.md)

## Quick start

Install Git, [uv](https://github.com/astral-sh/uv), a C++17 compiler and CMake 3.18 or later. These commands target macOS or Linux with Python 3.12. Start with the core and tests. **No model or external dataset is required.**

```bash
git clone https://github.com/HEYWEEN/XGrammar-Issue-Extractor.git
cd XGrammar-Issue-Extractor
uv venv --python 3.12
uv pip install '.[test]'
.venv/bin/python -m pytest -q
```

After installation you can [check a token that crosses grammar rules](#check-a-token-that-crosses-grammar-rules) or [recompute the system results](#reproducing-the-experiments) from archived records. To run the example in Figure 1, start with the [inference dependencies](#extract-example-issues-with-qwen).

### Check a token that crosses grammar rules

This example reproduces Figure 3 with two mask queries. Two long JSON fragments each occupy a single vocabulary slot. In this vocabulary, `]}` has ID 2 and the end-of-sequence token has ID 3.

```bash
.venv/bin/python - <<'PY'
from xgrammar_issue import CompiledDecoder

vocab = [
    b'{"observed_behavior":[1',
    b'],"expected_behavior":[],"reproduction_steps":[1',
    b']}',
    None,  # end of sequence
]
decoder = CompiledDecoder("issue", vocab, [3], "adaptive")
session = decoder.new_session()

def can_close():
    token_id = 2  # ID of ]} in this example vocabulary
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

The example prints `False` and then `True`. After the first field, `}` would end the object too early. After the last field, `]}` completes the JSON. Replace `"adaptive"` with `"fixed"` or `"scan"` to check the other implementations.

### Extract example issues with Qwen

Install the inference dependencies, then download and verify about 1 GB of Qwen2.5-0.5B-Instruct weights. If you already have the pinned model revision, skip the download and point `--model-dir` to your local copy.

```bash
uv pip install 'torch==2.10.0' 'numpy==2.5.5' '.[inference,test,benchmark]'
.venv/bin/python scripts/fetch_qwen.py models/Qwen2.5-0.5B-Instruct
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input examples/issues.jsonl --output results/raw/example.jsonl --device auto
cat results/raw/example.jsonl
```

Each output line corresponds to an issue. In the first record, `id` identifies the issue `export-utf8` and `reproduction_steps` contains blocks 2 and 3. Inside each [quote](#worked-example), `id` identifies the source block. The offsets `start` and `end` count Unicode characters from zero and exclude the right endpoint.

Run the same inputs with step refinement and save the results to a separate file.

```bash
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input examples/issues.jsonl --output results/raw/refined.jsonl \
  --device auto --refine-steps
```

Compare `export-utf8` in the two files. Its step IDs change from `[2, 3]` to `[1, 2]`. With refinement enabled, records that pass validation include `step_source`. The value `section` indicates an explicit steps section, `filtered_model` indicates that the program removed diagnostic blocks and `model` indicates that it kept the original selections.

<details>
<summary><strong>Check the step quotes and offsets in both outputs</strong></summary>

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
<summary><strong>Use your own issues, select a device and handle failed records</strong></summary>

Run from the repository root, set `--input` to your UTF-8 JSONL file and choose a different file for `--output`. Each nonempty line needs an `id` (a nonempty string or integer) and a `body` (the original text). The `url` is optional. The output retains the ID and line number. The three fields are `observed_behavior`, `expected_behavior` and `reproduction_steps`. An empty list means no evidence was selected for that field.

- `status: ok` means the structure and references passed validation. If a record fails, the program marks it `needs_review`, retains `line_number` and `errors`, and continues. Exit code `0` indicates batch completion. Check `status` for individual records.
- `--device auto` uses CUDA if available and falls back to CPU. The default `--max-input-tokens` is 8192, including the task instructions and numbered blocks. Longer inputs receive `needs_review`. The default `--max-new-tokens` is 192.
- `--mode` supports `adaptive` (default), `fixed`, `scan` and `prompt`. The first two use `--cache-policy eager` by default. Use `lazy` to build entries on demand for short runs.

You can also fetch a public Astropy report. The last command enables integration tests with a real model, including recovery after a malformed line.

```bash
.venv/bin/python scripts/fetch_example_issue.py data/example.jsonl
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input data/example.jsonl --output results/raw/astropy.jsonl --device cpu
XGRAMMAR_MODEL_DIR=models/Qwen2.5-0.5B-Instruct .venv/bin/python -m pytest -q
```

</details>

### Try ranking and abstention

After [installing the inference dependencies and downloading the model](#extract-example-issues-with-qwen), use the [trained ranking heads](results/ranking) and [step selection parameters](results/steps/parameters.json) on CPU. Each of the following three modules reads the original text independently. They split text into smaller spans. In `export-utf8`, the default decoder sees `2. Export it as CSV.` as block 2. The ranker separates the list number and action into spans 4 and 5. Use `start` and `end` to align excerpts across methods.

**Review suggested excerpts.** The `xgrammar_issue.reading` module takes a single UTF-8 text file. Save the first of the [three CSV export examples](examples/triage.jsonl) as Markdown and inspect the top 300 characters.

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

The user opens the report before exporting it. In `reading_order`, `Click Export and choose CSV.` comes before `Open a saved report.` because it scored higher. Sort by `start` to restore source order. The flag `above_threshold` indicates whether the full span qualified for automatic extraction. The flag `partial` indicates whether the excerpt was cut short at 300 characters.

**Extract all three fields in a batch.** Continue in the same shell and pass the same JSONL file to `xgrammar_issue.ranking` and `xgrammar_issue.steps`. The first applies a separate threshold for each field. The second adds report and neighboring span checks for steps. The last snippet prints just the steps for comparison.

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

| Example | Original ranker | With report and neighboring span checks |
| --- | --- | --- |
| `export-blank` | Finds all three actions, including the final check of the downloaded file | `selected` retains all three in source order |
| `export-trace` | Treats a log inspection command as a trigger | `below_report_threshold` removes the false positive |
| `export-one` | Finds the sentence describing how clicking Export closes the window | `below_report_threshold` misses that action |

The `step_decision` field records how the module handled steps. A value of `below_report_threshold` means the report score was too low. A value of `below_span_threshold` means the report passed but no span reached the extraction threshold. In either case, the `reading` module can show the ranked excerpts.

## Project structure

```text
XGrammar-Issue-Extractor/
├── src/
│   ├── native/             C++17 matcher, parser stack, mask cache and Python bindings
│   └── xgrammar_issue/     Python package and CLI
│       ├── cli.py          CLI and batch processing
│       ├── extraction.py   Validate inputs and coordinate segmentation, generation and lookup
│       ├── inference.py    Apply grammar masks to Qwen scores
│       ├── ranking/        Score source spans with frozen Qwen features
│       ├── reading.py      Return excerpts within a character budget
│       └── steps/          Check the report and select steps in context
├── examples/               JSONL inputs for local runs
├── scripts/                Fetch models and reports, export website demo data
├── benchmarks/             Data splits, mask replay, classifier training and evaluation
├── results/                Run records, classifier parameters, checksums and metrics
├── tests/                  Python tests and a C++ concurrency test
├── docs/                   Design notes, reproduction guides, figures and project site
├── CMakeLists.txt          Build the C++ core, Python bindings and standalone tests
└── pyproject.toml          Python dependencies, packaging and CLI registration
```

**Reading the source**

- [matcher.cpp](src/native/matcher.cpp) identifies tokens that need a stack check. [token_decoder.cpp](src/native/token_decoder.cpp) chooses the cache encoding, rechecks deferred tokens and builds the mask. [replay_masks.py](benchmarks/replay_masks.py) compares the result with a full scan bit by bit.
- [cli.py](src/xgrammar_issue/cli.py) passes each issue to [extraction.py](src/xgrammar_issue/extraction.py). [evidence.py](src/xgrammar_issue/evidence.py) splits the body into blocks and retrieves the quotes once [inference.py](src/xgrammar_issue/inference.py) has generated the IDs. Optional [step refinement](src/xgrammar_issue/step_policy.py) runs after validation.
- [ranking](src/xgrammar_issue/ranking) scores spans. [reading.py](src/xgrammar_issue/reading.py) orders excerpts by score, while [steps](src/xgrammar_issue/steps) selects actions in context. Compare the two on the [same examples](examples/triage.jsonl).

[Examples](examples) · [Setup scripts](scripts) · [Benchmarks](benchmarks) · [Results](results) · [Tests](tests) · [Documentation](docs)

## Reproducing the experiments

With the test dependencies installed, recompute Figure 5 and first-report latency from archived timings. If the final command prints nothing and exits with code 0, the output matches `system.json` byte for byte.

```bash
saved=results/course
.venv/bin/python benchmarks/verify_system.py \
  --json "$saved/json.json.gz" --issue "$saved/issue.json.gz" \
  --capture "$saved/cold.json.gz" | cmp - "$saved/system.json"
```

To verify extraction scores for the 120 Docker reports, follow the [data preparation and split instructions](docs/EXPERIMENTS.md#数据划分和离线复算) to rebuild the report text and character ranges from BEE annotations in `data/bee-splits` and `data/bee-frozen`. Then use the [reproduction guide](docs/REPRODUCTION.md) to check input hashes, field scores and confidence intervals.

To compare every mask bit or collect fresh timings, prepare the model and data as described in the guide, then run [mask replay](benchmarks/replay_masks.py), [cold-start timing](benchmarks/capture_issues.py) and [extraction evaluation](benchmarks/study_issues.py). The default CLI makes one generation pass per report. The evaluation also tests a method that generates a draft before the final output.

Ranking, abstention and recall analysis use archived scores, so you can recompute the metrics without running Qwen. Prepare each data split in the order below and use the same temporary directory throughout. The detailed guides are in Chinese.

| Scope | Instructions | Archive |
| --- | --- | --- |
| Three-field ranking and reading coverage for 301 reports | [Rebuild data and score rankings](docs/EVIDENCE_REPRODUCTION.md#只复算指标无需模型) | [Ranking results](results/ranking/results.json) |
| Docker regression and abstention on 20 new projects | [Build the new split and recompute metrics](docs/STEP_REPRODUCTION.md#离线复算) | [Step results](results/steps/results.json) |
| Recall loss and the follow-up on 530 reports | [Rebuild and verify the held-out set](docs/PROJECT_REVIEW.md#四工程收尾与复算) | [Diagnostics](results/diagnostics/diagnosis.json) |

<details>
<summary><strong>Tests and standalone C++ build</strong></summary>

The [first-stage checks](docs/COURSE_RESULTS.md#本次工程验收) passed 78 tests with the model enabled. The [full suite](docs/PROJECT_REVIEW.md) includes ranking, abstention and recall diagnostics. All 104 tests passed with a local Qwen model, along with a separate C++ concurrency test. For the full suite, also run `uv pip install -r requirements-rank.txt` and then `XGRAMMAR_MODEL_DIR=models/Qwen2.5-0.5B-Instruct .venv/bin/python -m pytest -q`.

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

## References and licenses

### Papers and related work

- Dong et al., [XGrammar: Flexible and Efficient Structured Generation Engine for Large Language Models](https://arxiv.org/abs/2411.15100), MLSys 2025. We independently implemented the caching mechanism in Section 3.1 and based our ablations on Table 3. The [official implementation](https://github.com/mlc-ai/xgrammar) uses the Apache-2.0 license.
- [XGrammar-2: Dynamic and Efficient Structured Generation Engine for Agentic LLMs](https://arxiv.org/abs/2601.04426) inspired the experiment with on-demand cache construction.
- [The Hidden Cost of Structured Generation in LLMs: Draft-Conditioned Constrained Decoding](https://proceedings.mlr.press/v306/reddy26a.html) informed the draft-assisted decoding experiment. [ImproBR: Bug Report Improver Using LLMs](https://arxiv.org/abs/2604.26142) informed the field checks for bug reports.

### Models and data

- [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct) supplies the model and tokenizer. Its model card lists Apache-2.0. The [download script](scripts/fetch_qwen.py) pins file revisions and checks SHA-256 digests.
- [NousResearch/json-mode-eval](https://huggingface.co/datasets/NousResearch/json-mode-eval) supplies the reference outputs used to replay the general JSON grammar.
- [BEE](https://github.com/sea-lab-wm/bee-tool) provides a bug report extraction method and [FSE 2020 evaluation annotations](https://github.com/sea-lab-wm/bee-tool/tree/master/fse20-evaluation/data). The BEE code uses GPL-3.0. We reconstructed report text and field spans from the public annotations. The [experiment protocol](docs/EXPERIMENTS.md) documents versions and selection criteria.
