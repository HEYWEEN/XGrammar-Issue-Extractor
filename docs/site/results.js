"use strict";
(() => {
  const { system, extraction, ranking, decisions } = EXAMPLE;
  const percent = (value) => (value * 100).toFixed(2) + "%";
  const number = (value) => value.toLocaleString("en-US");

  function line(label, value) {
    const row = element("div", undefined, "row");
    row.append(label, element("b", value));
    return row;
  }
  function plot(target, entries, maximum, format) {
    const rows = entries.map(([label, value]) => {
      const bar = element("div");
      const track = element("div", undefined, "track");
      const fill = element("i");
      fill.style.width = (100 * value) / maximum + "%";
      track.append(fill);
      bar.append(line(label, format(value)), track);
      return bar;
    });
    $(target).replaceChildren(...rows);
  }
  function table(target, headings, rows) {
    const grid = element("table", undefined, "quality");
    const header = grid.createTHead().insertRow();
    for (const label of headings) {
      const cell = element("th", label);
      cell.scope = "col";
      header.append(cell);
    }
    const body = grid.createTBody();
    for (const [label, ...values] of rows) {
      const row = body.insertRow();
      const title = element("th", label);
      title.scope = "row";
      row.append(title, ...values.map((value) => element("td", value)));
    }
    $(target).replaceChildren(grid);
  }

  function coldStart() {
    const { eager, lazy } = system.cold;
    const field = ["median_first_token_s", "median_first_s", "batch"][choiceIndex("#cold")];
    const entries = [
      [t("预先建表", "Eager"), eager[field]],
      [t("按需建表", "Lazy"), lazy[field]],
    ];
    plot(
      "#cold-plot",
      entries,
      Math.max(eager[field], lazy[field]),
      (value) => value.toFixed(field === "batch" ? 2 : 3) + " s",
    );
    $("#cold-tip").textContent =
      field === "batch"
        ? t(
            `同一批 ${eager.batch_size} 份报告，各跑一次。两种策略生成的 token 序列和错误信息完全一致。`,
            `One run each on the same ${eager.batch_size} reports. Both policies produced identical token sequences and errors.`,
          )
        : t(
            "模型和词表加载后，用同一份报告各测五次，取中位数。按需建表只计算生成时遇到的语法位置。",
            "Median of five cold starts per policy with the model and vocabulary loaded. Lazy caching builds entries as decoding reaches them.",
          );
  }
  function masks() {
    const row = system[choiceIndex("#grammar") === 0 ? "json" : "issue"];
    const total = number(system.json.count + system.issue.count);
    $("#prefixes").textContent = t(
      `${total} 个前缀，掩码逐位一致`,
      `Bitwise agreement on ${total} prefixes`,
    );
    const fixed = t("固定位图", "Fixed bitmap");
    const adaptive = t("自适应缓存", "Adaptive cache");
    const saving = element("strong", (100 * (1 - row.adaptive[0] / row.fixed[0])).toFixed(1) + "%");
    $("#saving").replaceChildren(
      t("相比固定位图，自适应缓存节省了 ", "Adaptive caching saves "),
      saving,
      t(" 的存储空间。", " of the bitmap payload."),
    );
    plot(
      "#chart",
      [
        [fixed, row.fixed[0]],
        [adaptive, row.adaptive[0]],
      ],
      row.fixed[0],
      (value) => number(value) + " B",
    );
    const count = number(row.count);
    $("#replay").textContent = t(
      `重放这套语法的 ${count} 个前缀，比较每张掩码的平均耗时。`,
      `Mean time per mask over ${count} prefixes for this grammar.`,
    );
    const methods = [
      [t("全词表扫描", "Full scan"), row.scan],
      [fixed, row.fixed],
      [adaptive, row.adaptive],
    ];
    $("#timing").replaceChildren(
      ...methods.map(([label, values]) => line(label, values[1].toFixed(3) + " ms")),
    );
  }

  function formats() {
    const { reports, methods } = extraction;
    const labels = t(
      ["仅提示词", "约束解码", "约束解码 + 步骤校正", "章节规则"],
      ["Prompt only", "Constrained", "Refined steps", "Section rule"],
    );
    $("#extraction-title").textContent = t(
      `${reports} 份 Docker 报告中，有多少份能按编号取回原文？`,
      `How many of the ${reports} Docker reports cite valid passages?`,
    );
    table(
      "#format-table",
      t(["方法", "结构正确", "编号也有效", "步骤 F1"], ["Method", "Schema", "Valid IDs", "Step F1"]),
      ["prompt", "original", "refined", "section_only"].map((name, i) => {
        const row = methods[name];
        return [labels[i], row.structured, row.valid, row.f1.toFixed(4)];
      }),
    );
    const wrong = methods.original.structured - methods.original.valid;
    const truncated = reports - methods.original.structured;
    $("#format-note").textContent = t(
      `启用约束后，${truncated} 份输出被截断，${wrong} 份引用了不存在的编号。按章节取步骤的规则在这组报告上取得了最高的步骤 F1。`,
      `Constrained decoding left ${truncated} truncated output and ${wrong} reports citing nonexistent IDs. The section rule had the highest step F1 on this set.`,
    );
  }
  function ranks() {
    const project = choiceIndex("#projects");
    const { reports, methods } = ranking[["docker", "firefox", "wordpress-android"][project]];
    const coverage = choiceIndex("#metric") === 1;
    const limit = all("#budgets button")[choiceIndex("#budgets")].textContent;
    $("#budgets").hidden = !coverage;
    $("#rank-size").textContent =
      project === 0
        ? t(
            `另取 ${reports} 份 Docker 报告，在相同原文上比较直接生成编号和给片段打分。`,
            `A separate set of ${reports} Docker reports compares direct ID generation with passage ranking.`,
          )
        : t(
            `测试集有 ${reports} 份报告。该项目未参与训练和选参。`,
            `${reports} reports from a project held out of training and tuning.`,
          );
    const score = (name) => (coverage ? methods[name].coverage[limit] : methods[name].f1);
    const rules = ["first_block", "headings", "section_only", "section_else_first", "actions"];
    const entries = [
      [t("最佳规则", "Best rule"), Math.max(...rules.map(score))],
      [t("最佳轻量模型", "Best lightweight model"), Math.max(score("structure"), score("tfidf"))],
      [t("Qwen 排名器", "Qwen ranker"), score("qwen24_structure")],
    ];
    if (methods.original)
      entries.unshift([t("Qwen 直接生成编号", "Qwen ID generation"), score("original")]);
    plot("#rank-plot", entries, 1, coverage ? percent : (value) => value.toFixed(4));
    $("#rank-key").textContent = t(
      "每项指标分别取五种规则和两种轻量模型中的最高分。轻量模型使用结构特征，或在此基础上加入 TF-IDF。",
      "Each metric uses the best of five rules and the best of two lightweight models, with structural features alone or with TF-IDF.",
    );
    $("#rank-note").textContent = coverage
      ? t(
          `每份报告最多展示 ${limit} 个字符。阅读覆盖率是所有步骤标注字符中，出现在推荐片段里的比例。`,
          `Show up to ${limit} characters per report. Coverage measures the share of all annotated step characters visible in those passages.`,
        )
      : t(
          "自动抽取时，排名器只保留达到阈值的片段。步骤 F1 同时考虑选错和漏掉的字符。",
          "Automatic extraction keeps passages at or above the cutoff. Step F1 accounts for both extra and missing characters.",
        );
  }
  function gates() {
    const fresh = choiceIndex("#cohorts") === 1;
    const { reports, negative, multiple, methods } = fresh ? decisions.fresh : decisions.docker;
    const pair = [methods.qwen24_structure, methods.context];
    $("#cohort-size").textContent = t(
      `${reports} 份报告中，${negative} 份没有步骤标注，${multiple} 份标注了多段操作。`,
      `Of ${reports} reports, ${negative} have no labeled steps and ${multiple} have multiple labeled passages.`,
    );
    table(
      "#gate-table",
      t(["指标", "原排名器", "加入拒答与邻段选择"], ["Metric", "Ranker", "With gate and context"]),
      [
        [t("步骤精确率", "Precision"), ...pair.map((m) => percent(m.precision))],
        [t("步骤召回率", "Recall"), ...pair.map((m) => percent(m.recall))],
        [t("步骤 F1", "Step F1"), ...pair.map((m) => m.f1.toFixed(4))],
        [t("无步骤误报", "False alarms"), ...pair.map((m) => `${m.fp}/${negative}`)],
        [t("多段全部找回", "All passages found"), ...pair.map((m) => `${m.complete}/${multiple}`)],
      ],
    );
    $("#gate-note").textContent = fresh
      ? t(
          "在新项目上，误报减少，找全多段操作的报告也更多了。按字符统计，漏掉的操作内容有所增加。",
          "On new projects, false alarms fell and more reports had all passages found. The filter also missed more labeled characters overall.",
        )
      : t(
          "在这组 Docker 报告上，误报减少，步骤的精确率和召回率都提高了。",
          "On Docker, false alarms fell while both precision and recall improved.",
        );
  }

  const panels = ["system", "extraction", "ranking", "decisions"];
  const sources = ["course/system", "course/test", "ranking/results", "steps/results"];
  const guides = ["REPRODUCTION", "REPRODUCTION", "EVIDENCE_REPRODUCTION", "STEP_REPRODUCTION"];
  function showResults(index) {
    panels.forEach((name, i) => ($("#" + name).hidden = index !== i));
    $("#result-guide").href = repo + "/blob/main/docs/" + guides[index] + ".md";
    $("#result-source").href = repo + "/blob/main/results/" + sources[index] + ".json";
    markSection();
  }
  choices("#grammar", masks);
  choices("#cold", coldStart);
  choices("#projects", ranks);
  choices("#metric", ranks);
  choices("#budgets", ranks);
  choices("#cohorts", gates);
  choices("#modes", showResults);
  function refresh() {
    masks();
    coldStart();
    formats();
    ranks();
    gates();
    showResults(choiceIndex("#modes"));
  }
  document.addEventListener("site-language", refresh);
  refresh();
})();
