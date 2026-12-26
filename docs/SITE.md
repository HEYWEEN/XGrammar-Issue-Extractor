# 项目网站

[中文版](https://heyween.github.io/XGrammar-Issue-Extractor/) · [English](https://heyween.github.io/XGrammar-Issue-Extractor/?lang=en)

在仓库根目录运行 `python3 -m http.server 8000 --bind 127.0.0.1 --directory docs`，打开 [本地预览](http://127.0.0.1:8000/)。页面读取仓库中的静态文件，切换示例和拖动滑块都在浏览器内完成。

## 更新演示数据

按 [快速开始](../README.md#快速开始) 安装核心模块后，执行以下命令。导出时会重放解码器、读取归档，并核对样例文件的 SHA-256。

```bash
.venv/bin/python scripts/export_site_data.py
.venv/bin/python scripts/export_site_data.py --check
.venv/bin/python -m pytest -q tests/test_site_data.py
```

| 页面 | 数据来源 | 浏览器中的操作 |
| --- | --- | --- |
| [抽取案例](site/case.js) | [原始示例](../examples/issues.jsonl) 和 [模型输出编号](../results/site/examples.json) | 切换模型输出、步骤校正与按标题整理的参考答案，双向核对引文 |
| [解码实验](site/lab.js) | [C++ 解码器生成的掩码](../scripts/export_site_data.py) 和 [缓存示意图的词表](figures/cache-mechanism.svg) | 用示意分数逐步解码，修改键帽判定，切换数组所在字段 |
| [长报告与拒答](site/reading.js) | [Docker 候选分数](../results/ranking/docker.json.gz)、[标注位置和选段记录](../results/site/examples.json)、[三份导出案例](../examples/triage.jsonl) | 按原文或分数顺序分配字符数，查看自动抽取和拒答的结果 |
| [实验结果](site/results.js) | [掩码](../results/course/system.json)、[约束解码](../results/course/test.json)、[证据排名](../results/ranking/results.json)、[整篇判断](../results/steps/results.json) | 按语法、测试项目、指标和阅读长度比较结果 |

Docker 18469 的图按字符位置绘制。导出脚本检查三个标注区间均与完整候选片段重合，再按分数降序排列，遇到同分时保留原文顺序。阅读时只截断最后一个片段。自动抽取按分数阈值选整段。页面中的三句操作是概述，命中字符数按原始标注计算。网页数据不含这份报告的正文。

## 重新运行模型

修改输入样例或替换排名器后，先按[证据排名复现指南](EVIDENCE_REPRODUCTION.md)准备本地 Qwen、推理依赖和 `$work/split`。在同一终端运行下面的命令。脚本先核对 Docker 正文和标注文件的摘要，再用本地模型生成案例。复算已有页面只需上一节的命令。

```bash
OMP_NUM_THREADS=5 VECLIB_MAXIMUM_THREADS=5 .venv/bin/python scripts/capture_site_examples.py \
  --model-dir models/Qwen2.5-0.5B-Instruct --split "$work/split"
.venv/bin/python scripts/export_site_data.py
git diff -- results/site/examples.json docs/site/demo-data.js
```

[页面结构和双语文案](index.html)与[语言切换逻辑](site/ui.js)分开维护。发布前用中英文分别打开案例、实验室、长报告和结果页，核对选项与数字，并检查窄屏上的表头和引文。
