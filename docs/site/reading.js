"use strict";
(() => {
  const { report, triage } = EXAMPLE;
  const { spans, gold, orders } = report;
  const methods = [spans.map((_, id) => id), orders.tfidf, orders.qwen24_structure];
  const size = (id) => spans[id][1] - spans[id][0];
  const total = gold.reduce((sum, id) => sum + size(id), 0);
  const budget = $("#budget");
  const automatic = $("#auto-steps");

  // The evaluation counts characters in ranked order. Only the final span can be partial.
  function readSpans(order, limit) {
    const visible = new Map();
    for (const id of order) {
      const used = Math.min(limit, size(id));
      visible.set(id, used);
      limit -= used;
      if (limit === 0) break;
    }
    return visible;
  }

  // Wrap the report at fixed character offsets so changing rank never moves the text.
  const columns = Math.ceil(report.length / 12);
  function drawSpan(layer, start, end, kind) {
    while (start < end) {
      const line = Math.floor(start / columns);
      const next = Math.min(end, (line + 1) * columns);
      const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      rect.setAttribute("x", 4 + (432 * (start % columns)) / columns);
      rect.setAttribute("y", 4 + 17 * line);
      rect.setAttribute("width", Math.max(0.8, (432 * (next - start)) / columns - 1.2));
      rect.setAttribute("height", 10);
      rect.setAttribute("rx", 2);
      rect.setAttribute("class", kind);
      layer.append(rect);
      start = next;
    }
  }
  const svg = $("#document-map");
  spans.forEach(([start, end], id) => drawSpan(svg, start, end, gold.includes(id) ? "gold" : "text"));
  const layer = document.createElementNS(svg.namespaceURI, "g");
  svg.append(layer);

  function renderReport() {
    const useThreshold = automatic.checked;
    const order = methods[choiceIndex("#order")];
    const visible = useThreshold
      ? new Map(report.selected.map((id) => [id, size(id)]))
      : readSpans(order, Number(budget.value));
    const chars = Array.from(visible.values()).reduce((sum, n) => sum + n, 0);
    budget.disabled = useThreshold;
    $("#budget-label").textContent = useThreshold ? t("自动抽取", "Auto") : budget.value;
    $("#length").textContent = report.length.toLocaleString("en-US") + t(" 字符", " characters");
    const offset = spans[gold[0]][0].toLocaleString("en-US");
    $("#map-caption").textContent = t(
      `全文分成 ${spans.length} 个片段。三步操作藏在文末，第一步从位置 ${offset} 开始。`,
      `The report has ${spans.length} spans. The three steps start near the end, at offset ${offset}.`,
    );
    layer.replaceChildren();
    for (const [id, used] of visible) {
      drawSpan(layer, spans[id][0], spans[id][0] + used, gold.includes(id) ? "overlap" : "shown");
    }
    const actions = t(
      ["将镜像仓库部署在 Nginx 后面", "配置 Nginx，通过 443 端口访问仓库", "推送镜像时省略端口号"],
      [
        "Put the registry behind Nginx",
        "Expose it on port 443 through Nginx",
        "Push an image without the port number",
      ],
    );
    const covered = gold.map((id) => visible.get(id) || 0);
    const hits = covered.reduce((sum, n) => sum + n, 0);
    $("#hit-count").textContent = t(
      `展示 ${chars} 个字符，覆盖标注 ${hits} / ${total}`,
      `${chars} characters shown · ${hits} / ${total} labeled characters covered`,
    );
    $("#hits").replaceChildren(
      ...gold.map((id, i) => {
        const full = covered[i] === size(id);
        const item = element("li", undefined, full ? "complete" : covered[i] ? "partial" : "");
        item.append(
          element("b", full ? "✓" : covered[i] ? "◐" : "–"),
          element("span", actions[i]),
          element("em", "#" + (order.indexOf(id) + 1), "rank-tag"),
          element("small", `${covered[i]}/${size(id)}`),
        );
        return item;
      }),
    );
    $("#annotation").textContent = useThreshold
      ? t(
          "按分数筛选后，只留下第二步和两段未标注的文字。",
          "Only the second step and two unlabeled passages clear the cutoff.",
        )
      : t(
          "拖动滑块改变阅读长度。最后一段超出限额时，只展示能放下的部分。",
          "Drag to change how much you read. The last passage stops at the limit.",
        );
  }

  choices("#order", () => {
    automatic.checked = false;
    renderReport();
  });
  automatic.addEventListener("change", () => {
    if (automatic.checked) paint("#order", 2);
    renderReport();
  });
  budget.addEventListener("input", renderReport);

  const sampleIds = ["export-trace", "export-blank", "export-one"];
  function renderDecision() {
    const index = choiceIndex("#samples");
    const id = sampleIds[index];
    const { body, ranked, filtered, decision } = triage[id];
    $("#sample-name").textContent = id;
    const source = $("#sample-body");
    const chars = Array.from(body);
    const excerpt = ([start, end]) => chars.slice(start, end).join("");
    source.replaceChildren();
    let position = 0;
    for (const range of ranked) {
      source.append(excerpt([position, range[0]]), element("mark", excerpt(range)));
      position = range[1];
    }
    source.append(excerpt([position, chars.length]));
    source.scrollTop = 0;
    const quotes = (ranges) => ranges.map(excerpt).join(" ");
    $("#ranked").textContent = quotes(ranked);
    const abstained = decision === "below_report_threshold";
    $("#filtered").textContent = abstained ? t("留空", "No steps returned") : quotes(filtered);
    $("#filtered").lang = abstained ? document.documentElement.lang : "en";
    $("#decision-note").textContent = t(
      [
        "这条命令用于查看日志。执行它之前，导出就已经失败了。",
        "打开报表、导出 CSV、打开下载的文件。两种方法都找全了三步。",
        "点击导出就是触发故障的操作。整篇得分偏低，这一步也被漏掉了。",
      ],
      [
        "The export already failed before anyone ran this log command.",
        "Open the report, export a CSV, then open the file. Both methods find all three steps.",
        "Clicking Export triggers the failure. The report scores too low, so the filter drops a real step.",
      ],
    )[index];
  }

  choices("#reading-tabs", (i) => {
    $("#reader").hidden = i !== 0;
    $("#abstain").hidden = i !== 1;
    markSection();
  });
  choices("#samples", renderDecision);
  $("#show-comparison").addEventListener("click", () => {
    all("#modes button")[choiceIndex("#reading-tabs") === 0 ? 2 : 3].click();
  });
  document.addEventListener("site-language", () => {
    renderReport();
    renderDecision();
  });
  renderReport();
  renderDecision();
})();
