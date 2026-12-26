# 0.3.0.dev2 复跑说明

从项目根目录执行。[README](../README.md) 介绍安装步骤，[实验方案](EXPERIMENTS.md) 说明数据来源和两次划分。输入和标注文件需要保持原字节，复算程序会核对摘要。每次使用新输出目录。

## 不加载语言模型，核对提交的结果

安装 `.[test]` 即可。系统表只依赖项目自带的计时记录。应用表还需要按实验方案下载 BEE 标注包，重建 `data/bee-splits` 和 `data/bee-frozen`。这里用 Python 重算各字段指标和差值区间，用 `cmp` 和存档逐字节核对。

```bash
set -e
python_bin=.venv/bin/python
saved=results/course
out=$(mktemp -d)
shasum -a 256 -c "$saved/source.sha256"

"$python_bin" benchmarks/verify_system.py --json "$saved/json.json.gz" \
  --issue "$saved/issue.json.gz" --capture "$saved/cold.json.gz" > "$out/system.json"
cmp "$out/system.json" "$saved/system.json"

"$python_bin" benchmarks/step_errors.py --previous data/bee-splits \
  --frozen data/bee-frozen --output "$out/development-errors.json"
cmp "$out/development-errors.json" "$saved/development-errors.json"

for group in dev-original dev-frozen test; do
  case "$group" in
    dev-original) prefix=data/bee-splits/development ;;
    dev-frozen)   prefix=data/bee-frozen/development ;;
    test)         prefix=data/bee-frozen/test ;;
  esac
  "$python_bin" benchmarks/score_study.py --input "$prefix-issues.jsonl" \
    --gold "$prefix-gold.jsonl" --archive "$saved/$group.json.gz" \
    --output "$out/$group.json"
  cmp "$out/$group.json" "$saved/$group.json"
done
```

`verify_system.py` 校验掩码与终止状态摘要、配置和计时样本数，再重算分位数。完整的逐位检查需要重新执行重放。应用归档只保留编号、区间、错误码、计时、生成计数和实验设置。复算时从原文按编号重建引文，核对字符位置，再运行规则。不要分享推理目录中的原始引文和草稿。

## 用本地模型重做比较

使用与 [README](../README.md) 一致的推理、测试和基准依赖。计时实验依次运行，绑定相同的 CPU 线程设置。以下重放参数与[前版命令](EXPERIMENTS.md)相同，修复了 `--include-lazy` 在汇总中漏写两种按需策略的问题。

```bash
set -e
export OMP_NUM_THREADS=5 VECLIB_MAXIMUM_THREADS=5 TOKENIZERS_PARALLELISM=false
model=models/Qwen2.5-0.5B-Instruct
python_bin=.venv/bin/python
mkdir -p results/raw
out=$(mktemp -d results/raw/study.XXXXXX)
"$python_bin" benchmarks/replay_masks.py --model-dir "$model" --grammar issue \
  --traces results/local/dev-traces.json --include-lazy --repeats 3 --output "$out/issue.json"
"$python_bin" benchmarks/replay_masks.py --model-dir "$model" --grammar json \
  --traces data/json-mode-eval.parquet --include-lazy --repeats 3 --output "$out/json.json"
"$python_bin" benchmarks/capture_issues.py --model-dir "$model" --device cpu \
  --input data/bee-splits/test-issues.jsonl --repeats 5 --output "$out/cold.json"
"$python_bin" benchmarks/verify_system.py --issue "$out/issue.json" \
  --json "$out/json.json" --capture "$out/cold.json" > "$out/system.json"
```

应用对照统一以原提示为基础。开发集的原提示预测沿用同版本模型的既有输出。下面给出重新生成全部方法的命令，生成时间会随机器和负载变化。新测试集只运行已冻结的方案。请勿根据测试分数更改候选。

```bash
for group in dev-original dev-frozen test; do
  case "$group" in
    dev-original) prefix=data/bee-splits/development ;;
    dev-frozen)   prefix=data/bee-frozen/development ;;
    test)         prefix=data/bee-frozen/test ;;
  esac
  if [ "$group" = test ]; then
    set -- prompt original budget evidence
  else
    set -- original free presence evidence
  fi
  "$python_bin" benchmarks/study_issues.py --model-dir "$model" --device cpu \
    --input "$prefix-issues.jsonl" --gold "$prefix-gold.jsonl" \
    --output-dir "$out/$group" --base original --variants "$@"
  "$python_bin" benchmarks/study_archive.py --input "$prefix-issues.jsonl" \
    --gold "$prefix-gold.jsonl" --runs "$out/$group" --variants "$@" \
    --output "$out/$group.json.gz"
  "$python_bin" benchmarks/score_study.py --input "$prefix-issues.jsonl" \
    --gold "$prefix-gold.jsonl" --archive "$out/$group.json.gz" \
    --output "$out/$group.json"
done
```

## 读表与复核

- `first_block` 给三个字段各选首块。`headings` 是原三字段标题规则。`section_only` 只提取明确的步骤章节，另外两字段始终为空。两种标题规则覆盖范围不同。
- `prompt` 为无约束原提示。`original` 为约束原提示。`section_first` 在校验通过后优先采用显式步骤章节。`refined` 还过滤章节外的成片诊断输出。后三者共享一次生成，校正耗时逐条单独测量后加回。其他字段和失败状态不变。
- `budget` 使用 288 个输出 token 的单轮上限。草稿最多生成 96 个 token，终稿最多 192 个。两者都做相同步骤校正。草稿回退记入耗时与 token 数。无结束符的调用数、未闭合的约束输出数和 JSON 解析失败分别记录。未执行生成的超长输入保留在总数内，已生成 token 数为零。
- `modes` 给出全部输入的结果。`subgroups` 分列完整通过子集、按正文字符长度排序后前后两半和去掉最长一条的结果。纯规则不计模型请求时间。耗时包括逐条准备、生成和解析，不含模型加载和预建缓存。
- `paired` 按报告成对有放回抽样 2,000 次，种子 20261226。每次汇总交集、预测与标注字符数，重新计算两个 micro F1 后相减。95% 区间取有效差值的 2.5% 与 97.5% 最近秩分位数，报告有效次数。逐条留一法另列去掉哪份报告后差值最小和最大。开发集区间只用于诊断。
