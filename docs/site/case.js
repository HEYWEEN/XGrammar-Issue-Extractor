"use strict";
(() => {
  const fields = ["observed_behavior", "expected_behavior", "reproduction_steps"];
  const reference = { observed_behavior: [4], expected_behavior: [3], reproduction_steps: [1, 2] };
  const { model, refined } = EXAMPLE.example;
  let field = 2;
  let sentence = null;

  const sourceRows = EXAMPLE.lines.map(([text], index) => {
    const heading = ["Steps to reproduce", "", "Expected behavior", "Actual behavior"][index];
    if (heading) $("#source").append(element("h4", heading));
    const row = element("button");
    row.append(element("b", index + 1), text);
    row.addEventListener("click", () => {
      sentence = index + 1;
      render();
    });
    $("#source").append(row);
    return row;
  });

  const fieldButtons = fields.map((name, index) => {
    const row = element("button");
    const label = element("span");
    label.append(element("small"), name);
    row.append(label, element("b"));
    row.addEventListener("click", () => {
      field = index;
      sentence = null;
      render();
    });
    $("#json").append(row);
    return row;
  });

  function render() {
    const mode = choiceIndex("#refine");
    const answer = [model, refined, reference][mode];
    const labels = t(["实际行为", "预期行为", "复现步骤"], ["Observed", "Expected", "Steps"]);
    const selected = sentence ? [sentence] : answer[fields[field]];
    const matches = [];
    fields.forEach((name, i) => {
      const row = fieldButtons[i];
      const ids = answer[name];
      const cited = ids.includes(sentence);
      if (cited) matches.push(labels[i]);
      row.setAttribute("aria-pressed", sentence ? cited : i === field);
      row.querySelector("small").textContent = labels[i];
      row.lastElementChild.textContent = "[" + ids.join(", ") + "]";
    });
    sourceRows.forEach((row, i) => {
      row.classList.toggle("mark", selected.includes(i + 1));
      row.setAttribute("aria-pressed", sentence === i + 1);
    });
    $("#case-title").textContent = t(
      ["Qwen 选了第 2、3 段", "按章节校正后，步骤变为第 1、2 段", "先创建报表，再导出 CSV"],
      [
        "Qwen picks passages 2 and 3",
        "Refinement picks passages 1 and 2",
        "Create a report, then export it",
      ],
    )[mode];
    const destination = matches.length ? matches.join(t("、", " / ")) : t("没有字段引用", "Unused");
    $("#reverse").textContent = sentence
      ? t(`第 ${sentence} 段 → ${destination}`, `Passage ${sentence} → ${destination}`)
      : t("点选一段原文，查看它被填到了哪一栏。", "Click a passage to see which fields use it.");
    $("#quotes").replaceChildren(...selected.map((id) => element("p", EXAMPLE.lines[id - 1][0])));
    const offsets = selected.map((id) => {
      const [, start, end] = EXAMPLE.lines[id - 1];
      return `[${start}, ${end})`;
    });
    $("#offsets").textContent = offsets.length
      ? t("原文字符区间　", "Offsets  ") + offsets.join(" · ")
      : t("未引用原文。", "No passage selected.");
    const facts = t(
      [
        "创建报表是第一步。",
        "导出 CSV 是第二步。",
        "下载时应保留报表名，这是用户的预期。",
        "下载后的文件名出现乱码，这是实际发生的问题。",
      ],
      [
        "Creating the report comes first.",
        "Exporting the CSV comes second.",
        "Keeping the report name is the expected outcome.",
        "The garbled name is the observed failure.",
      ],
    );
    const explanations = t(
      [
        "第 1 段说的是创建报表。实际发生的乱码写在第 4 段。",
        "第 3 段写了用户的预期，Qwen 漏掉了它。",
        mode === 0
          ? "第 3 段描述的是预期。切到步骤校正，看看章节标题能帮上什么忙。"
          : "程序取出步骤标题下的两段操作。实际行为和预期行为仍沿用模型输出。",
      ],
      [
        "Passage 1 creates the report. Passage 4 describes the failure.",
        "Qwen missed the expectation in passage 3.",
        mode === 0
          ? "Passage 3 describes an expectation. Try using the section heading to refine the steps."
          : "Refinement takes both actions under the steps heading. The other two fields keep the model output.",
      ],
    );
    $("#detail").textContent = sentence
      ? facts[sentence - 1]
      : mode === 2
        ? selected.map((id) => facts[id - 1]).join(t("", " "))
        : explanations[field];
  }
  choices("#refine", render);
  document.addEventListener("site-language", render);
  render();
})();
