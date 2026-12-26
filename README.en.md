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
  <a href="#overview">Overview</a> ·
  <a href="#worked-example">Example</a> ·
  <a href="#how-it-works">Method</a> ·
  <a href="#results">Results</a> ·
  <a href="#ranking-and-abstention">Ranking and abstention</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#project-structure">Project structure</a> ·
  <a href="#reproducing-the-experiments">Reproduction</a>
</p>

## Overview

We reproduced the **adaptive token mask cache** from Section 3.1 of [XGrammar](https://arxiv.org/abs/2411.15100) in C++17 and integrated Qwen2.5-0.5B-Instruct in Python. The [command-line tool](#quick-start) extracts steps to reproduce, observed behavior and expected behavior from GitHub issues. Each excerpt includes its character offsets in the original report.

At each step of JSON generation, the decoder checks which tokens the grammar allows. It caches decisions that a single rule can settle and rechecks only the candidates that depend on the surrounding rules. Across 7,291 replayed prefixes, the cached masks matched a full vocabulary scan bit for bit. Compared with fixed bitmaps, adaptive storage cut cache payload by **70.5% for JSON** and **84.8% for the Issue grammar**.

For each issue, the program numbers the source blocks and asks Qwen to assign their IDs to three JSON fields. On 120 Docker reports, 36 outputs matched the required JSON structure with prompting alone. Constrained decoding raised that count to **119**.

A command that starts a container may trigger a failure, while a command that retrieves logs helps diagnose it. To distinguish these actions, we trained an [evidence ranker](#ranking-and-abstention) on frozen Qwen representations and structural features such as section headings and lists. On a separate set of 101 Docker reports, the ranker achieved a character-level F1 of **0.4463** for steps to reproduce. The best of five rules scored **0.3048** on the same reports.

## Worked example

In `export-utf8`, the first [example issue](examples/issues.jsonl), a user creates a report named `München` and exports it as CSV. The downloaded file is named `MÃ¼nchen.csv`. Excluding the Markdown headings leaves four blocks. [Explore the example on the website ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#case)

| ID | Original text | Character range | Field |
| ---: | --- | --- | --- |
| 1 | 1. Create a report named ‘München’. | `[23, 58)` | Steps to reproduce |
| 2 | 2. Export it as CSV. | `[59, 79)` | Steps to reproduce |
| 3 | The download should preserve the report name. | `[103, 148)` | Expected behavior |
| 4 | The filename is MÃ¼nchen.csv. | `[170, 199)` | Observed behavior |

Offsets count characters from zero in the original body and exclude the right endpoint. With the default constraints, Qwen selected the following block IDs.

```json
{
  "observed_behavior": [1],
  "expected_behavior": [],
  "reproduction_steps": [2, 3]
}
```

<p align="center">
  <img src="docs/figures/issue-example.svg" width="860" alt="Qwen selects blocks 2 and 3 for the CSV export. The second selection describes the expected filename.">
  <br>
  <strong>Figure 1.</strong> Section headings recover actions 1 and 2 and exclude the expected outcome in block 3.
</p>

To reproduce the bug, the user creates a report and exports it as CSV, blocks 1 and 2. Qwen put block 1 under observed behavior, treated the expected filename in block 3 as a second action and missed the actual filename in block 4.

The report has a `Steps to reproduce` heading. With `--refine-steps`, the program takes both actions from that section and changes `reproduction_steps` to `[1, 2]`. It leaves the other two fields as Qwen generated them.

## How it works

### Constrained decoding

The [grammar module](src/native/grammar.cpp) defines two grammars. The general JSON grammar covers objects, arrays, strings, numbers and other JSON values for replay. The Issue grammar also specifies field order, names and types. Arrays may be empty or contain nonnegative integers. The application knows how many blocks the report contains and checks ID bounds after generation. [Step through decoding in the interactive lab ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#lab)

<p align="center">
  <img src="docs/figures/method-overview.svg" width="860" alt="A C++ decoder checks the grammar. Python masks Qwen’s scores, decodes block IDs and retrieves the excerpts.">
  <br>
  <strong>Figure 2.</strong> A mask restricts each decoding step. The program looks up the quoted text by ID once the JSON is complete.
</p>

The [decoder](src/native/token_decoder.cpp) creates a parsing session for each report. When Qwen produces the next set of scores, the [inference module](src/xgrammar_issue/inference.py) queries a bitmask with one bit per vocabulary entry. A 1 allows the token. A 0 sets its score to `−∞`. Greedy decoding selects the highest remaining score. The matcher consumes the token’s bytes and advances the parser only when the session accepts that token. It allows the end-of-sequence token once the object can legally end.

### Tokens that cross grammar rules

For a prefix `p` and a candidate token `t`, the mask bit is 1 if the bytes of `p + t` can still be completed into a valid output. A full vocabulary scan checks every candidate. To cache these decisions, we need to know which ones depend only on the current rule and which also depend on its caller.

Consider the single Qwen token `]}`. Its first byte, `]`, closes an array. Whether the next byte, `}`, is legal depends on which field owns the array.

<p align="center">
  <img src="docs/figures/stack-recheck.svg" width="860" alt="The first array must be followed by a comma. The final array can be followed by a closing brace.">
  <br>
  <strong>Figure 3.</strong> The first array must be followed by a comma. Only the last array can be followed by <code>}</code>.
</p>

In the Issue grammar, `observed_behavior` and `reproduction_steps` share the same integer-array rule. Two more fields must follow the first array, so closing the object there would be premature. The steps array comes last and can close the object immediately. Caching a single answer at the array node would fail in one of those contexts.

The [matcher](src/native/matcher.cpp) represents each rule as a finite-state graph. A stack records where to resume when a subrule ends. At build time, the matcher tries the bytes of each token from the current node. It stores local decisions as accepted or rejected. If a token crosses a return to the caller and no local path establishes acceptance, the matcher **defers the decision**. At runtime, the decoder checks deferred tokens against the full stack and takes the union of allowed tokens across active paths.

### Adaptive cache storage

Few delimiters can follow a number in an array. Inside a JSON string, most ordinary text tokens can appear. An accept list can be short in the first case and a reject list short in the second.

<p align="center">
  <img src="docs/figures/cache-mechanism.svg" width="860" alt="Three positions over the same 96 tokens favor an accept list, a reject list and a bitmap. Blue keys need a stack check.">
  <br>
  <strong>Figure 4.</strong> The same 96 tokens at three grammar positions. Blue keys need a stack check.
</p>

On the left, just two IDs are accepted locally. At 4 bytes each, the list costs 8 bytes. A bitmap needs 97 bits including the end-of-sequence slot, or 13 whole bytes. In the middle, only two IDs are rejected, so the reject list wins. On the right, both lists are long enough that the bitmap is smaller.

The [cache compiler](src/native/token_decoder.cpp) compares these three encodings at every node. Let `V` be the number of vocabulary slots. Of the ordinary tokens, let `A` be accepted locally, `R` rejected locally and `U` deferred. The payload per node is

$$
B = \min\left(4A,\;4R,\;\left\lceil V/8 \right\rceil\right) + 4U \quad \text{bytes}.
$$

Every encoding stores the same deferred list, so only the first three terms affect the choice. The two blue keys add 8 bytes in each case, bringing the three totals to 16, 16 and 21 bytes. When using a reject list, the decoder first removes rejected and deferred tokens from consideration, then restores deferred tokens that pass the full stack check.

### When to build and share the cache

The default `eager` policy builds entries for all eligible nodes when the decoder starts. A short batch may visit only a fraction of those nodes. We added `lazy` construction to build each entry on its first use. Both policies work with fixed and adaptive storage. Sessions that use the same grammar and vocabulary can share the cache.

The reproduction covers local classification, deferred checks and the choice of encoding. We added on-demand construction, the Issue grammar and step refinement. The [design notes](docs/DESIGN.md) cover interfaces, concurrency and UTF-8 sequences split across tokens.

## Results

Table 3 of the paper uses the Llama-3.1 8B vocabulary. We used Qwen2.5-0.5B-Instruct and added a fixed-bitmap baseline to separate the time saved by precomputation from the space saved by adaptive storage.

We tested version `0.3.0.dev2` on an Apple M4 Max with 64 GiB of memory and macOS 15.7.3. We ran Qwen on the CPU in FP32 with 5 threads, using greedy decoding on one report at a time.

### Mask generation time and cache payload

We replayed the same prefixes through each decoder. For general JSON, 100 reference outputs yielded 6,814 prefixes. For the Issue grammar, generations from 15 development reports yielded 477 prefixes. Each grammar had one warm-up round followed by three timed rounds. At each step we compared every mask bit, acceptance of the next token and termination state against a full vocabulary scan.

Both fixed and adaptive caches matched the full scan on both traces under eager and lazy construction. The figure shows eager construction.

<p align="center">
  <img src="docs/figures/cache-results.svg" width="860" alt="Mask generation time and cache payload for vocabulary scans, fixed bitmaps and adaptive storage on both grammars.">
  <br>
  <strong>Figure 5.</strong> Mask generation time after eager construction. Payload counts the bytes occupied by live array elements.
</p>

On JSON, a full scan checks 151,643 ordinary tokens per step. Each cache leaves about 1,659 for the matcher to recheck. Mean time to build a mask fell from 146.184 ms for a full scan to 1.084 ms with fixed bitmaps and 1.083 ms with adaptive storage. The two caches recheck the same tokens.

The larger difference between the two caches was in storage. Choosing the encoding per node reduced the JSON payload from 1,152,756 to 339,940 bytes and the Issue payload from 1,643,304 to 249,348 bytes.

### First response and batch timing

With the model and vocabulary already loaded, we alternated the two construction policies across five cold starts per policy, using the same first report. The first run for each policy continued through all 60 reports. The other four stopped after the first report.

| Adaptive cache policy | Median time to first token | Median time to first report | Total for 60 reports |
| --- | ---: | ---: | ---: |
| Eager | 2.515 s | 2.870 s | 85.927 s |
| Lazy | 0.250 s | 1.170 s | 84.455 s |

Lazy construction cut median time to the first completed report from 2.870 to 1.170 seconds, a reduction of about 59.2%. The two policies produced identical token sequences and errors across all 60 reports. Total runtime differed by 1.47 seconds in the single paired batch run. For short runs, use `--cache-policy lazy` to reduce startup time.

### Output structure and field accuracy

In the filename example, block 3 exists and contains the user’s expectation. A valid ID can still point to the wrong field. We scored structure, references and agreement with the human annotations separately.

We reconstructed Docker reports from BEE annotations. After excluding reports used in earlier development and evaluation, we selected 40 development reports and 120 test reports. We chose the prompt, step refinement rules and generation budget on the development set, then [froze the configuration](results/course/freeze.json). Of the 120 test reports, 73 had annotated steps and 47 had none.

A structural pass requires parseable JSON with the required fields and types. A full pass also requires every ID to resolve to the original text. To score field accuracy, we merge overlapping character ranges per field, intersect predictions with annotations and pool counts across reports for character-level micro F1. All 120 reports count, including any usable quotes from partially failed records.

| Method | Structure passed | Fully validated | Observed F1 | Expected F1 | Steps F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| First block for each field | 120 | 120 | 0.3646 | 0.0630 | 0.2050 |
| Explicit steps section only | 120 | 120 | 0.0000 | 0.0000 | 0.2698 |
| Qwen, prompt only | 36 | 33 | 0.0893 | 0.0330 | 0.1228 |
| Qwen, constrained (default) | 119 | 115 | 0.1047 | 0.0474 | 0.1294 |
| Qwen, constrained with step refinement | 119 | 115 | 0.1047 | 0.0474 | 0.1667 |

Both rules construct valid records directly. The section rule leaves the other two fields empty. All model variants use the same base prompt and a limit of 192 output tokens. The last two rows share the same generations.

Of the 119 structurally valid outputs from constrained decoding, 4 cited nonexistent IDs. All references in the remaining 115 resolved to source text. Using unrounded scores, steps F1 increased by 0.0067 over prompting alone. The 95% confidence interval for the difference was `[−0.0468, 0.0618]` across 2,000 paired bootstrap resamples of reports.

### Refining steps with section headings

The default model recovered 78.02% of annotated step characters, but only 7.06% of the characters it selected belonged to steps. It returned steps for 45 of the 47 reports without step annotations.

The [refinement module](src/xgrammar_issue/step_policy.py) uses an explicit steps section when available. Otherwise, it removes stack traces, key-value tables and hex dumps from the selected blocks. Both examples below yielded shorter quotes, with very different effects on recall.

| Test report | Effect of refinement |
| --- | --- |
| `bee:docker:22581` | The quoted text shrank from 3,380 to 250 characters while retaining all 168 annotated characters. |
| `bee:docker:23138` | Actions spanned several paragraphs. Of the 983 annotated characters previously found, only 33 remained after refinement. |

Refinement raised step precision from 7.06% to 9.49% and F1 from 0.1294 to 0.1667. Recall fell from 78.02% to 68.72%. The drop of 9.30 percentage points exceeded the [preset limit of 5 percentage points](docs/PROGRESSION.md), so refinement remains optional via `--refine-steps`.

The section-only rule achieved the highest steps F1 in this comparison (0.2698), with 23.60% recall. It returned steps for just 21 of 120 reports. Of the other 99, [53 contained annotated steps](docs/EVIDENCE_PLAN.md#1-怎么判断项目值得用). These cases led us to look for actions in the body of the report.

[Full results and paired intervals](docs/COURSE_RESULTS.md) · [System timings](results/course/system.json) · [Extraction metrics](results/course/test.json) · [Earlier experiments](docs/RESULTS.md)

## Ranking and abstention

Near the end of [Docker report 18469](docs/EVIDENCE_RESULTS.md#1-为什么两种用法的结论不同), the user describes setting up a registry behind Nginx and configuring Nginx to expose it on port 443. The failure occurred on the last step, when the user pushed an image without specifying the port.

The three steps start around character 5,454. To bring passages like this to the top, we split each report into short spans along line and sentence boundaries. We keep Qwen’s weights fixed and score the spans using hidden states from one forward pass per window. This path selects text directly, without generating IDs or applying grammar masks.

<p align="center">
  <img src="docs/figures/evidence-ranking.svg" width="860" alt="The upper path ranks excerpts within a 300-character budget. The lower path checks the report and scores spans in context.">
  <br>
  <strong>Figure 6.</strong> The upper path ranks excerpts for review. The lower path filters actions and returns them in source order.
</p>

### Reading up to 300 characters per report

We trained three linear classifiers on 823 annotated reports, one each for observed behavior, expected behavior and steps to reproduce. Based on development results, we chose Qwen layer 24 with structural features and evaluated that combination on 301 held-out reports.

The same scores support two tasks.

- **Reading suggestions** show at most 300 characters per report in descending order of step score. Reading coverage is the fraction of all annotated step characters that appear in those excerpts.
- **Automatic extraction** keeps only spans that reach the score threshold. We compute steps F1 on those quotes.

For each metric, the table reports the best result among the rules and among the lightweight models.

| Held-out project | Best rule F1 | Qwen F1 | Rule coverage | Lightweight model coverage | Qwen coverage |
| --- | ---: | ---: | ---: | ---: | ---: |
| Docker, 101 reports | 0.3048 | 0.4463 | 48.85% | 53.35% | 65.01% |
| Firefox, 100 reports | 0.5916 | 0.6440 | 58.94% | 71.78% | 78.00% |
| WordPress Android, 100 reports | 0.5551 | 0.6357 | 86.57% | 82.35% | 88.53% |

Across 101 Docker reports, annotators marked 9,811 characters as steps. Qwen’s reading order surfaced 6,378 of them, or **65.01%**. This exceeded the best rule by 16.16 percentage points and the TF-IDF model with structural features trained on the same annotations by 11.66 points. Both [paired 95% confidence intervals](docs/EVIDENCE_RESULTS.md#相对最强对照的差值) were above zero.

The section-only rule returned no steps for 83 of these reports. On that subset, Qwen covered **65.60%** of annotated step characters under the same reading budget. The best rule covered 48.12%.

Across all 101 reports, automatic extraction recovered 4,032 of those 9,811 characters, for **41.10% recall**. Report 18469 illustrates the difference. All five rules and TF-IDF missed the three steps in their first 300 characters. Qwen’s first 300 characters included all 190 annotated step characters. Some of the highest-ranked spans still scored below the extraction threshold. The final quotes retained only 62 of the 190 characters.

[Research and experimental design](docs/EVIDENCE_PLAN.md) · [Ranking results and counterexamples](docs/EVIDENCE_RESULTS.md) · [Usage and reproduction](docs/EVIDENCE_REPRODUCTION.md)

### Deciding when to leave steps empty

Of the 40 Docker reports without annotated steps, the ranker returned steps for 13. The [sample report `export-trace`](examples/triage.jsonl) illustrates this error. The user ran `docker logs exporter` to investigate an earlier failure, but the ranker listed the command as a step to reproduce it.

We added a report-level classifier that combines scores from layers 16 and 24 with signals from headings, lists and neighboring spans. When the report score falls below the threshold, the classifier abstains and the steps field stays empty. Otherwise, a second classifier evaluates individual spans in context. Observed and expected behavior carry over from the original ranker.

Each cell compares the original ranker on the left with the new method on the right. The false positive rate uses only reports without annotated steps. A multi-span report counts as fully recovered when predictions cover at least half of each annotated span.

| Evaluation set | Step precision | Step recall | Steps F1 | False positives | All spans recovered |
| --- | ---: | ---: | ---: | ---: | ---: |
| Docker, 101 reports revisited | 48.83% → 54.34% | 41.10% → 50.62% | 0.4463 → 0.5241 | 13/40 → 7/40 | 8/28 → 10/28 |
| 20 new projects, 785 reports | 58.51% → 61.47% | 48.88% → 44.63% | 0.5326 → 0.5171 | 95/333 → 31/333 | 52/219 → 64/219 |

On 20 new projects, false positives fell from 95 reports to 31 (28.53% to 9.31%). Precision rose by 2.96 percentage points, with a paired 95% confidence interval of `[−1.13, 7.09]` percentage points. The number of multi-span reports with every span recovered increased from 52 to 64, while overall character recall dropped by 4.25 percentage points.

### When a single sentence contains the steps

The [recall analysis](docs/PROJECT_REVIEW.md) traced most of the lost characters to reports with a single annotated span and no detected section or list. On its own, the span classifier found at least part of the steps in 125 such reports. The report-level check rejected 45 of them.

`HBASE-187` consists of just two sentences. The first says that running `ant test` or `ant test-contrib` times out. The second says the logs offer no clues. The span classifier selected the first sentence, but the report score fell below the threshold and the steps field stayed empty.

Disabling the report check while keeping the span threshold fixed brought recall to 55.14% and false positives to 79 reports on the 20 projects. On 530 additional reports from Firefox and WordPress Android, we tested [keeping one high-scoring span](docs/RECALL_CHECK.md) when the report check failed. Recall rose by 1.74 percentage points and precision fell by 0.16 points. We had required precision to hold steady or improve, so the rule remains in the evaluation scripts.

Recall fell short of the 60% target on both Docker and the 20 new projects. The default CLI still uses constrained generation. For long reports, [review the ranked excerpts](#try-ranking-and-abstention). To reduce false positives, try `xgrammar_issue.steps` and check short reports where a single sentence may contain the entire procedure.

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

The first result includes the following quote in `reproduction_steps`. Offsets count Unicode characters from zero, excluding the right endpoint. Check the quote against `body[59:79]` in the original report.

```json
{"id": 2, "start": 59, "end": 79, "text": "2. Export it as CSV."}
```

Run the same inputs with step refinement and save the results to a separate file.

```bash
.venv/bin/xgrammar-issue --model-dir models/Qwen2.5-0.5B-Instruct \
  --input examples/issues.jsonl --output results/raw/refined.jsonl \
  --device auto --refine-steps
```

Compare `export-utf8` in the two files. Its step IDs change from `[2, 3]` to `[1, 2]`. The new `step_source` field records how the program chose the quotes. `section` uses an explicit steps section, `filtered_model` removes diagnostic blocks, and `model` keeps the original selections.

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
- `--device auto` uses CUDA if available and falls back to CPU. The default `--max-input-tokens` is 8192. Reports over the limit go to review in full. The default `--max-new-tokens` is 192.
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

After [installing the inference dependencies and downloading the model](#extract-example-issues-with-qwen), you can run all three modules on CPU. They load the [trained ranking heads](results/ranking) and [step selection parameters](results/steps/parameters.json) from the repository. The [example file](examples/triage.jsonl) contains three reports about CSV exports.

Save the first report as Markdown to see the 300 characters the ranker recommends reading first. To use your own report, pass a UTF-8 text file to `--input`.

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

The user opens the report before exporting it. In `reading_order`, `Click Export and choose CSV.` comes before `Open a saved report.` because it scored higher. Sort by `start` to restore the original order. The final excerpt has `partial` set to true if it was cut short at 300 characters.

Continue in the same shell to compare both methods on the three reports. Both JSONL outputs retain the three fields and the original offsets. The last snippet prints just the steps for each record.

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

A `step_decision` of `below_span_threshold` means the report passed the check but no span reached the extraction threshold. In either case, the `reading` module can show the ranked excerpts.

## Project structure

```text
XGrammar-Issue-Extractor/
├── src/
│   ├── native/             C++17 matcher, parser stack, mask cache and Python bindings
│   └── xgrammar_issue/     Python package and CLI
│       ├── cli.py          CLI and batch processing
│       ├── extraction.py   Validate input, segment text and resolve generated IDs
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
- [cli.py](src/xgrammar_issue/cli.py) passes each issue to [extraction.py](src/xgrammar_issue/extraction.py). [evidence.py](src/xgrammar_issue/evidence.py) splits the body into blocks and retrieves the quotes once [inference.py](src/xgrammar_issue/inference.py) has generated the IDs.
- [ranking](src/xgrammar_issue/ranking) scores spans. [reading.py](src/xgrammar_issue/reading.py) orders excerpts by score, while [steps](src/xgrammar_issue/steps) selects actions in context. Compare the two on the [same examples](examples/triage.jsonl).

[Examples](examples) · [Setup scripts](scripts) · [Benchmarks](benchmarks) · [Results](results) · [Tests](tests) · [Documentation](docs)

## Reproducing the experiments

With the test dependencies installed, recompute the system table directly from archived timing records. This requires no model download. If the final command prints nothing and exits with code 0, the output matches the stored file byte for byte.

```bash
saved=results/course
.venv/bin/python benchmarks/verify_system.py \
  --json "$saved/json.json.gz" --issue "$saved/issue.json.gz" \
  --capture "$saved/cold.json.gz" | cmp - "$saved/system.json"
```

Rebuild the report bodies and character ranges from BEE annotations by following the [data preparation and split instructions](docs/EXPERIMENTS.md#数据划分和离线复算). Once both splits are ready, use the [reproduction guide](docs/REPRODUCTION.md) to check input hashes, field scores and confidence intervals.

For new measurements, run [mask replay](benchmarks/replay_masks.py), [cold-start timing](benchmarks/capture_issues.py) and [extraction evaluation](benchmarks/study_issues.py). The guide specifies thread counts, execution order and output budgets. Two-pass draft generation is an experimental comparison. The standard CLI uses one generation pass.

For ranking, abstention and recall analysis, reuse the archived scores. Prepare the data in the order below, using the same temporary directory throughout. The detailed guides are in Chinese.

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
