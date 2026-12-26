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

A bug report might contain two commands. One starts a container and triggers the failure. The other fetches logs after the fact. A maintainer needs to know which command to repeat, what went wrong and what the user expected.

We treat this as **selecting evidence from the original report**. The program numbers paragraphs, list items and code blocks. A language model selects IDs for observed behavior, expected behavior and steps to reproduce. The program then retrieves the exact text and character offsets so a maintainer can check every quote.

To make the IDs machine-readable, we ask the model for JSON with a fixed set of fields and types. At each decoding step, a mask assigns 1 to tokens that can legally follow the current prefix and 0 to the rest. Scanning Qwen’s entire vocabulary would require checking 151,643 ordinary tokens at every step. Many of those decisions depend on grammar rules that recur across reports.

We reproduce the **adaptive token mask cache** from Section 3.1 of [XGrammar](https://arxiv.org/abs/2411.15100). A C++17 core matches bytes against the grammar and builds masks. Python integrates Qwen2.5-0.5B-Instruct and provides a [CLI for local JSONL files](#quick-start). We measure cache performance on fixed prefixes and evaluate output structure, source references and field accuracy separately on annotated Docker reports.

Across 7,291 prefixes and two grammars, cached masks matched the full scan bit for bit. Compared with fixed bitmaps, adaptive storage reduced cache payload by **70.5% for JSON** and **84.8% for the Issue grammar**. On 120 reports, constrained decoding raised the number of structurally valid outputs **from 36 to 119**. Character-level F1 for steps rose only slightly, from 0.1228 to 0.1294.

We then tested [two ways to help maintainers find steps](#ranking-and-abstention). With a budget of 300 characters per report on a separate set of 101 Docker reports, Qwen’s suggestions covered **65.01%** of annotated step characters. The best rule covered 48.85%, and TF-IDF with structural features covered 53.35%. On 20 new projects, adding a report-level check and scoring neighboring spans reduced false positives from 95 reports to 31, while recall fell from 48.88% to 44.63%. If missing an action would be costly, [start with the reading suggestions](#try-ranking-and-abstention) and check the source.

## Worked example

In `export-utf8`, the first [example issue](examples/issues.jsonl), a user creates a report named `München` and exports it as CSV. The downloaded file is named `MÃ¼nchen.csv`. Excluding the Markdown headings leaves four blocks. [Explore the example on the website ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#case)

| ID | Original text | Character range | Field |
| ---: | --- | --- | --- |
| 1 | 1. Create a report named ‘München’. | `[23, 58)` | Steps to reproduce |
| 2 | 2. Export it as CSV. | `[59, 79)` | Steps to reproduce |
| 3 | The download should preserve the report name. | `[103, 148)` | Expected behavior |
| 4 | The filename is MÃ¼nchen.csv. | `[170, 199)` | Observed behavior |

Offsets are zero-based and end-exclusive in the original body. Here are the IDs Qwen selected locally with the default constraints, before the program filled in the quotes and offsets.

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

The JSON passes the structural checks, and all three IDs exist. Yet Qwen treats the act of creating a report as observed behavior and the expected filename as a step.

This report has a clear `Steps to reproduce` heading. With `--refine-steps`, the program reuses the same generation and takes the two actions from that section, returning `[1, 2]`. **Only the steps change.** Observed behavior still points to block 1, and expected behavior is still empty. This is why we check structure, ID validity and agreement with human annotations separately.

## How it works

### Constrained decoding

The [grammar module](src/native/grammar.cpp) defines two grammars. The general JSON grammar covers objects, arrays, strings, numbers and other JSON values for replay. The Issue grammar also specifies field order, names and types. Arrays may be empty or contain nonnegative integers. The application knows how many blocks the report contains and checks ID bounds after generation. [Step through decoding in the interactive lab ↗](https://heyween.github.io/XGrammar-Issue-Extractor/#lab)

<p align="center">
  <img src="docs/figures/method-overview.svg" width="860" alt="A C++ decoder checks the grammar. Python masks Qwen’s scores, decodes block IDs and retrieves the excerpts.">
  <br>
  <strong>Figure 2.</strong> The mask limits what Qwen can generate. Each selected ID points back to the original report.
</p>

The [decoder](src/native/token_decoder.cpp) creates a separate parsing session for each report. Sessions can share a cache when they use the same grammar and vocabulary. At each step, the [inference module](src/xgrammar_issue/inference.py) requests a vocabulary-sized bitmask and sets disallowed token scores to `−∞`. Greedy decoding picks the highest remaining score. Querying a mask leaves the parser unchanged. The matcher consumes bytes only when the session accepts the chosen token. The end-of-sequence token becomes available once the grammar allows the object to end.

### Tokens that cross grammar rules

For a prefix `p` and a candidate token `t`, the mask bit is 1 if the bytes of `p + t` can still be completed into a valid output. A full vocabulary scan checks every candidate. To cache these decisions, we need to know which ones depend only on the current rule and which also depend on its caller.

Consider the single Qwen token `]}`. Its first byte, `]`, closes an array. Whether the next byte, `}`, is legal depends on which field owns the array.

<p align="center">
  <img src="docs/figures/stack-recheck.svg" width="860" alt="The first array must be followed by a comma. The final array can be followed by a closing brace.">
  <br>
  <strong>Figure 3.</strong> The parser stack tells us why <code>]}</code> is legal after the last array but fails after the first.
</p>

In the Issue grammar, `observed_behavior` and `reproduction_steps` share the same integer-array rule. Two more fields must follow the first array, so closing the object there would be premature. The steps array comes last and can close the object immediately. Caching a single answer at the array node would fail in one of those contexts.

The [matcher](src/native/matcher.cpp) represents each rule as a finite-state graph. A stack records where to resume when a subrule ends. At build time, the matcher tries the bytes of each token from the current node. It stores local decisions as accepted or rejected. If a token crosses a return to the caller and no local path establishes acceptance, the matcher **defers the decision**. At runtime, the decoder checks deferred tokens against the full stack and takes the union of allowed tokens across active paths.

### Adaptive cache storage

A grammar position just after an array element admits very few delimiters. Inside a JSON string, many ordinary text tokens are valid. The cheapest way to store a decision therefore varies from node to node.

<p align="center">
  <img src="docs/figures/cache-mechanism.svg" width="860" alt="Three positions over the same 96 tokens favor an accept list, a reject list and a bitmap. Blue keys need a stack check.">
  <br>
  <strong>Figure 4.</strong> Each keyboard shows which tokens a grammar rule allows and which encoding uses the fewest bytes.
</p>

Each keyboard shows the same 96 ordinary tokens. On the left, just two IDs are accepted locally. At 4 bytes each, the list costs 8 bytes. A bitmap needs 97 bits including the end-of-sequence slot, or 13 whole bytes. In the middle, only two IDs are rejected, so the reject list wins. On the right, both lists are long enough that the bitmap is smaller.

The [cache compiler](src/native/token_decoder.cpp) compares these three encodings at every node. Let `V` be the number of vocabulary slots. Of the ordinary tokens, let `A` be accepted locally, `R` rejected locally and `U` deferred. The payload per node is

$$
B = \min\left(4A,\;4R,\;\left\lceil V/8 \right\rceil\right) + 4U \quad \text{bytes}.
$$

Every encoding stores the same deferred list, so only the first three terms affect the choice. The two blue keys add 8 bytes in each case, bringing the three totals to 16, 16 and 21 bytes. When using a reject list, the decoder first removes rejected and deferred tokens from consideration, then restores deferred tokens that pass the full stack check.

### When to build and share the cache

Storage and construction time are independent choices. The default `eager` policy builds entries for all eligible nodes when the decoder starts. A short batch may never visit some of them. We added `lazy` construction to build each entry on its first use and share it across subsequent sessions. Both policies work with fixed and adaptive storage.

The reproduction covers local classification, deferred checks and the choice of encoding. We added on-demand construction, the Issue grammar and step refinement. The [design notes](docs/DESIGN.md) cover interfaces, concurrency and UTF-8 sequences split across tokens.

## Results

We tested version `0.3.0.dev2` on an Apple M4 Max with 64 GiB of memory and macOS 15.7.3. We ran Qwen2.5-0.5B-Instruct on the CPU in FP32 with 5 threads, using greedy decoding on one report at a time. Table 3 of the paper uses the Llama-3.1 8B vocabulary. We used Qwen’s vocabulary and added a fixed-bitmap baseline to separate the effects of precomputation and adaptive storage.

### Mask agreement and cache cost

We replayed the same prefixes through each decoder. For general JSON, 100 reference outputs yielded 6,814 prefixes. For the Issue grammar, generations from 15 development reports yielded 477 prefixes. Each grammar had one warm-up round followed by three timed rounds. At each step we compared every mask bit, acceptance of the next token and termination state against a full vocabulary scan.

Both fixed and adaptive caches matched the full scan on both traces under eager and lazy construction. The figure shows eager construction.

<p align="center">
  <img src="docs/figures/cache-results.svg" width="860" alt="Mask generation time and cache payload for vocabulary scans, fixed bitmaps and adaptive storage on both grammars.">
  <br>
  <strong>Figure 5.</strong> All three masks match bit for bit. Caching saves time, and adaptive encoding shrinks the payload.
</p>

**Precomputation reduces repeated matching.** On JSON, a full scan checks 151,643 ordinary tokens per step. The cache leaves about 1,659 to recheck on average. Mean mask generation time dropped from 146.184 ms to 1.083 ms. End-to-end inference also includes the model’s forward pass.

**Adaptive encoding saves space.** The two caches recheck the same tokens. Mean JSON mask times were 1.084 ms for fixed bitmaps and 1.083 ms for adaptive storage. Selecting the encoding per node cut the JSON payload from 1,152,756 to 339,940 bytes and the Issue payload from 1,643,304 to 249,348 bytes. These counts cover live array elements and exclude object and allocator overhead.

### First response and batch timing

With the model and vocabulary already loaded, we alternated the two construction policies across five cold starts per policy, using the same first report. The first run for each policy continued through all 60 reports. The other four stopped after the first report.

| Adaptive cache policy | Median time to first token | Median time to first report | Total for 60 reports |
| --- | ---: | ---: | ---: |
| Eager | 2.515 s | 2.870 s | 85.927 s |
| Lazy | 0.250 s | 1.170 s | 84.455 s |

Lazy construction reduced median time to the first completed report by about 59.2%. Both policies produced identical token sequences and errors on all 60 reports. The single paired batch run differed by about 1.47 seconds, too little evidence to establish a consistent throughput difference. The CLI defaults to eager construction. For occasional short runs, try `--cache-policy lazy`.

### Extraction quality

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

Constrained decoding raised structural passes from 36 to 119. Four of those 119 outputs referenced nonexistent blocks, leaving 115 fully validated records. Even a valid ID can point to the wrong field, as the filename example shows. Using unrounded scores, the steps F1 gain over prompting alone was 0.0067. With 2,000 paired bootstrap resamples of reports, the 95% interval was `[−0.0468, 0.0618]`. These data do not establish a reliable gain in step extraction quality.

### Where step refinement helps and fails

The default model selected 78.02% of annotated step characters, but only 7.06% of the characters it selected belonged to steps. It returned steps for 45 of the 47 reports without step annotations. The [refinement module](src/xgrammar_issue/step_policy.py) first looks for an explicit steps section. If none is usable, it removes diagnostic blocks such as stack traces, key-value tables and hex dumps from the model’s selections.

The filename example has a section that neatly contains both actions. Real reports may scatter actions across several paragraphs.

| Test report | Effect of refinement |
| --- | --- |
| `bee:docker:22581` | The quoted text shrank from 3,380 to 250 characters while retaining all 168 annotated characters. |
| `bee:docker:23138` | Actions spanned several paragraphs. Of the 983 annotated characters previously found, only 33 remained after refinement. |

Across the test set, refinement raised step precision to 9.49% and F1 to 0.1667. Recall fell from 78.02% to 68.72%. The 9.30 percentage point drop exceeded the [predefined limit of 5 percentage points](docs/PROGRESSION.md), so refinement remains optional. The section-only rule had the highest steps F1 in this comparison, but it returned steps for only 21 reports and reached 23.60% recall.

### What the first stage established

Caching removes much of the repeated vocabulary matching, and adaptive encoding reduces the space needed for the cached decisions. For issue extraction, the clearest gain was that more records could be parsed and traced back to the report. The model still confuses diagnostic output and expected behavior with actions, especially when the report contains no steps.

We therefore use the extractor to collect quotes for review. If it selects both the container startup command and the log command, a maintainer can inspect their surrounding text to decide which triggered the failure. This first evaluation covered Docker alone.

[Full results and paired intervals](docs/COURSE_RESULTS.md) · [System timings](results/course/system.json) · [Extraction metrics](results/course/test.json) · [Earlier experiments](docs/RESULTS.md)

## Ranking and abstention

In [Docker report 18469](docs/EVIDENCE_RESULTS.md#1-为什么两种用法的结论不同), the user described the triggering actions around character 5,454. Each method could show the maintainer only 300 characters. All five rules and TF-IDF missed the steps. Qwen’s suggestions covered all 190 annotated step characters. When asked to select quotes for the steps field automatically, the same ranker recovered only 62 of those characters.

**What should I read first?** That depends on relative scores. **What can I quote as a step?** That also requires enough evidence to justify the selection. The figure illustrates both tasks on a short report. We freeze Qwen and read its hidden states in a single forward pass per window. Neither path generates IDs. The mask cache is used only for constrained generation.

<p align="center">
  <img src="docs/figures/evidence-ranking.svg" width="860" alt="The upper path ranks excerpts within a 300-character budget. The lower path checks the report and scores spans in context.">
  <br>
  <strong>Figure 6.</strong> Ranking suggests what to read first. Extraction can leave the steps empty at either decision point.
</p>

### Stage 2. Which sentences should a maintainer read first?

We trained three linear classifiers on 823 annotated reports. On the development set, we selected Qwen layer 24 with structural features. We then evaluated two metrics on 301 held-out reports. **Steps F1** scores excerpts that meet the extraction threshold. **Reading coverage** ranks all candidates before thresholding, shows at most 300 characters per report and measures the fraction of all annotated step characters shown. For each metric, we report the strongest baseline within each comparison group.

| Held-out project | Best rule F1 | Qwen F1 | Rule coverage | Lightweight model coverage | Qwen coverage |
| --- | ---: | ---: | ---: | ---: | ---: |
| Docker, 101 reports | 0.3048 | 0.4463 | 48.85% | 53.35% | 65.01% |
| Firefox, 100 reports | 0.5916 | 0.6440 | 58.94% | 71.78% | 78.00% |
| WordPress Android, 100 reports | 0.5551 | 0.6357 | 86.57% | 82.35% | 88.53% |

On Docker, Qwen’s coverage exceeded the best rule by **16.16 percentage points** and the best lightweight model trained on the same annotations by **11.66 percentage points**. Both paired 95% intervals were entirely above zero. Automatic selection reached only 41.10% recall and produced false positives in 13 of 40 reports without annotated steps. Coverage measures what fits in a reading budget. We have yet to measure how much time human reviewers spend.

[Research and experimental design](docs/EVIDENCE_PLAN.md) · [Ranking results and counterexamples](docs/EVIDENCE_RESULTS.md) · [Usage and reproduction](docs/EVIDENCE_REPRODUCTION.md)

### Stage 3. When should the steps field stay empty?

A report containing only an error message can still be ranked, even if no sentence describes an action. A report-level classifier combines scores from layers 16 and 24 with evidence from headings, lists and nearby spans. If the evidence is weak, the system leaves the steps empty. Otherwise, it evaluates each span in context. Observed and expected behavior carry over unchanged from stage 2.

Each cell compares the original ranker on the left with the new selection method on the right. False positives are counted over reports without annotated steps. A multi-span report counts as fully recovered when predictions cover at least half of **each** annotated span.

| Evaluation set | Step precision | Step recall | Steps F1 | False positives | All spans recovered |
| --- | ---: | ---: | ---: | ---: | ---: |
| Docker, 101 reports revisited | 48.83% → 54.34% | 41.10% → 50.62% | 0.4463 → 0.5241 | 13/40 → 7/40 | 8/28 → 10/28 |
| 20 new projects, 785 reports | 58.51% → 61.47% | 48.88% → 44.63% | 0.5326 → 0.5171 | 95/333 → 31/333 | 52/219 → 64/219 |

On the 20 new projects, the false positive rate fell from 28.53% to **9.31%**. Estimated precision rose by 2.96 percentage points, though the paired 95% interval included zero. Recall dropped by 4.25 percentage points. Neither set reached the prespecified 60% recall target. Report-level abstention remains optional, and the default CLI still uses constrained generation.

**Which actions were missed?** The [recall analysis](docs/PROJECT_REVIEW.md) traced most of the net loss to reports with a single annotated span and no detected section or list. Turning off report-level abstention while keeping the span threshold fixed yielded only 55.14% recall. We then tested [retaining one high-scoring span](docs/RECALL_CHECK.md) on 530 previously unused reports from Firefox and WordPress Android. Recall rose by 1.74 percentage points and estimated precision fell by 0.16 percentage points. The change missed our requirement to preserve precision, so it remains in the evaluation scripts only.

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

This example runs with just the core installed. A small custom vocabulary stores two long byte strings as individual tokens. Two mask queries show how `]}` behaves after the observed behavior array and the steps array. These IDs are indices in the example vocabulary and are unrelated to Qwen’s token IDs.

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

The commands print `False` and then `True`. Replace `"adaptive"` with `"fixed"` or `"scan"` in the constructor to check the same example under all three implementations.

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

Successful records now include `step_source`. A value of `section` means the program used an explicit steps section. With `filtered_model`, it removed diagnostic blocks. With `model`, it kept the original selections. Compare `reproduction_steps` for `export-utf8` in both files to inspect the IDs and character ranges.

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

- `status: ok` means that the structure and references passed validation. Field assignments still need review. A `needs_review` record retains `line_number` and `errors`, and the batch continues. Exit code `0` means the batch completed. Check each record individually.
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

First [install the inference dependencies and download the model](#extract-example-issues-with-qwen). The commands below run on CPU. The repository includes [trained ranking heads](results/ranking) and [step selection parameters](results/steps/parameters.json), so you can skip training. The three [illustrative examples](examples/triage.jsonl) are excluded from evaluation.

**Read one report.** The following commands save the body of the first example as Markdown. You can also set `--input` to your own UTF-8 text file.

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

The first two excerpts in `reading_order` are `Click Export and choose CSV.` and `Open a saved report.` This is the suggested review order. Use the original offsets to reconstruct the action sequence. If the 300-character budget cuts the final excerpt short, the output marks it as `partial`.

**Compare automatic extraction on a batch.** Continue in the same shell. Both runs read the same JSONL file and write separate new files. The snippet prints only the steps. Each output file retains all three fields and the original offsets.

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

The other reason for an empty list is `below_span_threshold`. The report passed, but no single span scored high enough. You can still review the original text using the reading suggestions.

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

**Where to start reading the code**

- **Reproduce the paper.** Start with [matcher.cpp](src/native/matcher.cpp) to see when a token depends on the calling rule. Then follow [token_decoder.cpp](src/native/token_decoder.cpp) through storage selection, deferred checks and mask generation. [replay_masks.py](benchmarks/replay_masks.py) compares the masks with a full vocabulary scan.
- **Trace one issue.** [cli.py](src/xgrammar_issue/cli.py) reads each record and [extraction.py](src/xgrammar_issue/extraction.py) coordinates extraction. [evidence.py](src/xgrammar_issue/evidence.py) splits the source into blocks. Once [inference.py](src/xgrammar_issue/inference.py) generates IDs, the evidence module retrieves the original quotes and offsets.
- **Compare reading and abstention.** [ranking](src/xgrammar_issue/ranking) scores spans directly. [reading.py](src/xgrammar_issue/reading.py) shows the highest-ranked excerpts first, while [steps](src/xgrammar_issue/steps) decides which spans to quote as actions. Try both on the [same examples](examples/triage.jsonl).

[Examples](examples) · [Setup scripts](scripts) · [Benchmarks](benchmarks) · [Results](results) · [Tests](tests) · [Documentation](docs)

## Reproducing the experiments

With the test dependencies installed, recompute the system table directly from archived timing records. This requires no model download. If the final command prints nothing and exits with code 0, the output matches the stored file byte for byte.

```bash
saved=results/course
.venv/bin/python benchmarks/verify_system.py \
  --json "$saved/json.json.gz" --issue "$saved/issue.json.gz" \
  --capture "$saved/cold.json.gz" | cmp - "$saved/system.json"
```

To recompute extraction scores, rebuild the report bodies and character ranges from BEE annotations. Follow [data preparation and splitting](docs/EXPERIMENTS.md#数据划分和离线复算) to create both splits. Then use the [reproduction guide](docs/REPRODUCTION.md) to check input hashes, field scores and confidence intervals. The repository contains IDs, offsets and timings. The corresponding scripts and download instructions provide the original reports and model weights.

For new measurements, run [mask replay](benchmarks/replay_masks.py), [cold-start timing](benchmarks/capture_issues.py) and [extraction evaluation](benchmarks/study_issues.py). The guide specifies thread counts, execution order and output budgets. Two-pass draft generation is an experimental comparison. The standard CLI uses one generation pass.

You can recompute stages 2 and 3 from archived scores without running Qwen again. Follow the rows in order and reuse the same temporary directory. The detailed guides are in Chinese.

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
