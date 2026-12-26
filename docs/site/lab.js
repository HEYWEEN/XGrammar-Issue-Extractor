"use strict";
(() => {
  const quiet = matchMedia("(prefers-reduced-motion: reduce)");
  function animate(node, keys, duration, delay = 0) {
    if (quiet.matches || !node.animate) return;
    node.getAnimations().forEach((anim) => anim.cancel());
    node.animate(keys, { duration, delay, easing: "ease-out" });
  }
  function openPanel(index) {
    stopPlayback();
    all("#lab article").forEach((panel, i) => (panel.hidden = i !== index));
    $("#figure").href =
      "figures/" + ["method-overview", "cache-mechanism", "stack-recheck"][index] + ".svg";
    if (index === 2) traceStack();
    markSection();
  }
  choices("#lab .tools", openPanel);
  function follow(index) {
    paint("#lab .tools", index);
    openPanel(index);
    all("#lab .tools button")[index].focus({ preventScroll: true });
    $("#lab").scrollIntoView({ block: "start" });
  }
  $("#to-cache").onclick = () => follow(1);
  $("#to-stack").onclick = () => {
    paint("#caller", 0);
    recheck(0);
    follow(2);
  };
  $("#to-decode").onclick = () => {
    cursor = frames.findIndex((frame) => tokens[frame.pick] === "]}");
    decode();
    follow(0);
  };

  // Only ordinary tokens have keycaps. The extra EOS bit counts toward bitmap size.
  const cache = EXAMPLE.cache;
  const names = () => [t("拒绝", "Reject"), t("接受", "Accept"), t("未决", "Pending")];
  const prompts = () => [
    t(
      "Qwen 词表有 151,643 个普通 token。这里用 96 个键演示。这个位置只有少数键能直接接受，存下黄色键的编号最省空间。",
      "Qwen has 151,643 ordinary tokens. Here we use 96 keys. Only a few are immediately valid, so storing the yellow IDs costs the least.",
    ),
    t(
      "在字符串内，绝大多数普通文本都能接上。只有两个键能直接判定为拒绝，存这两个编号就够了。蓝色键留到生成时再判断。",
      "Most text can follow inside a string. Store the two rejected IDs and recheck the blue keys at generation time.",
    ),
    t(
      "整数可以接数字，却不能接许多其他字符。两种列表都很长，这时给每个 token 分配一个二进制位更省空间。",
      "An integer can take more digits. Both lists are long here, so a bitmap saves space.",
    ),
  ];
  let preset, states;
  let zoomed = false,
    half = 0;
  const keys = cache.vocabulary.slice(0, cache.stop_token).map((token, i) => {
    const key = document.createElement("button");
    key.tabIndex = i === 0 ? 0 : -1;
    key.onclick = () => {
      states[i] = (states[i] + 1) % 3;
      drawKeyboard();
      reactKey(key, states[i]);
      inspect(i);
    };
    key.onmouseenter = () => inspect(i);
    key.onfocus = () => {
      keys.forEach((k) => (k.tabIndex = k === key ? 0 : -1));
      inspect(i);
    };
    key.onkeydown = (e) => {
      const columns = zoomed ? 6 : 12;
      const step = { ArrowLeft: -1, ArrowRight: 1, ArrowDown: columns, ArrowUp: -columns }[e.key];
      if (!step) return;
      e.preventDefault();
      const target = (i + step + keys.length) % keys.length;
      if (zoomed && keys[target].hidden) showKeys(true, Math.floor(target / 48));
      keys[target].focus();
    };
    $("#keys").append(key);
    return key;
  });
  function showKeys(large, page = 0) {
    zoomed = large;
    half = page;
    $(".machine").classList.toggle("zoomed", zoomed);
    $("#zoom").setAttribute("aria-pressed", zoomed);
    $("#zoom span").textContent = zoomed ? t("完整键盘", "Full keyboard") : t("放大键帽", "Zoom in");
    $("#half").hidden = !zoomed;
    paint("#half", half);
    keys.forEach((key, i) => {
      key.hidden = zoomed && Math.floor(i / 48) !== half;
      key.tabIndex = i === half * 48 ? 0 : -1;
    });
    hint();
  }
  $("#zoom").onclick = () => showKeys(!zoomed);
  choices("#half", (i) => showKeys(true, i));
  matchMedia("(max-width:920px)").addEventListener("change", () => showKeys(false));
  let faceTimer;
  function reactKey(key, state) {
    const face = $(".hardware b");
    clearTimeout(faceTimer);
    face.textContent = ["× ω ×", "^ ω ^", "• ᴥ •"][state];
    faceTimer = setTimeout(() => (face.textContent = "•  ω  •"), 760);
    animate(key, [{ translate: "0 3px" }, { translate: "0 -2px" }, { translate: "0 0" }], 200);
    animate($("#total"), [{ scale: 1 }, { scale: 1.14 }, { scale: 1 }], 250);
  }
  function inspect(i) {
    $("#keyinfo").textContent =
      t("键 #", "Key #") +
      i +
      "  「" +
      cache.vocabulary[i] +
      "」 · " +
      names()[states[i]] +
      t("  · 点击切换判定", "  · click to change");
  }
  function hint() {
    $("#keyinfo").textContent = zoomed
      ? t(
          "统计包含全部 96 个键，切换分区可检查其余键。",
          "Totals count all 96 keys. Switch halves to inspect the other keys.",
        )
      : t(
          "点击键帽改变判定，看看空间开销如何变化。",
          "Click a key to change its verdict and compare storage costs.",
        );
  }
  $("#keys").onmouseleave = hint;
  $("#keys").onfocusout = hint;
  function selectPreset(i) {
    const replay = states !== undefined;
    preset = i;
    states = [...cache.grammar_examples[i].states].map((c) => (c === "?" ? 2 : Number(c)));
    drawKeyboard();
    if (replay) {
      keys.forEach((key, index) => {
        if (!key.hidden)
          animate(
            key,
            [{ translate: "0 0" }, { translate: "0 -2.5px" }, { translate: "0 0" }],
            190,
            12 * (index % (zoomed ? 6 : 12)) + 8 * Math.floor(index / 12),
          );
      });
    }
    hint();
  }
  function drawKeyboard() {
    const custom =
      states.map((v) => (v === 2 ? "?" : v)).join("") !== cache.grammar_examples[preset].states;
    const [r, a, u] = [0, 1, 2].map((value) => states.filter((s) => s === value).length);
    keys.forEach((key, i) => {
      const state = states[i];
      const token = cache.vocabulary[i];
      const rare = state !== 2 && [r, a][state] <= 4 && token.length <= 2;
      key.className = ["block", "allow", "wait"][state] + (rare ? " rare" : "");
      key.textContent = rare || (state === 2 && token.length <= 2) ? token : ["×", "✓", "?"][state];
      key.setAttribute("aria-label", "Token " + i + " " + token + t("，", ", ") + names()[state]);
    });
    $("#n1").textContent = a;
    $("#n0").textContent = r;
    $("#nu").textContent = u;
    $("#why").textContent = custom
      ? t(
          "已切换到自定义判定。每个编号占 4 字节，试试增减接受项或拒绝项。",
          "Each ID takes 4 bytes. Try adding or removing accepted keys.",
        )
      : prompts()[preset];

    // Match compile_entry: prefer bitmap on ties, then the accept list.
    const bytes = [a * cache.id_bytes, r * cache.id_bytes, cache.bitmap_bytes];
    const winner = Math.min(bytes[0], bytes[1]) < bytes[2] ? (a <= r ? 0 : 1) : 2;
    const parts = [a + " × 4 B", r + " × 4 B", t("97 位取整", "97 bits rounded up")];
    const rows = all("#costs div");
    rows.forEach((row, i) => {
      if (i === winner && !row.classList.contains("chosen")) {
        animate(row, [{ translate: "-5px 0" }, { translate: "0 0" }], 210);
      }
      row.classList.toggle("chosen", i === winner);
      row.querySelector("small").textContent = parts[i];
      row.querySelector("b").textContent = bytes[i] + " B";
    });
    const pending = u * cache.id_bytes;
    $("#formula").textContent =
      rows[winner].firstElementChild.textContent +
      " " +
      bytes[winner] +
      t(" B ＋ 未决 ", " B + pending ") +
      pending +
      " B";
    $("#total").textContent = bytes[winner] + pending + " B";
    $("#pending").textContent = t(
      "每个编号占 4 字节。位图连同结束符共 97 位，占 13 字节。三种表示都要另存蓝色未决键的编号。",
      "Each ID takes 4 bytes. The bitmap needs 13 bytes for 97 bits including EOS. All formats store the blue IDs separately.",
    );
  }
  choices("#preset", selectPreset);
  $("#reset").onclick = () => selectPreset(preset);
  selectPreset(0);

  // Same local array state, two different return points in the Issue grammar.
  function prettyPrefix(last, appended) {
    return (
      '{\n  "observed_behavior": [4' +
      (last ? '],\n  "expected_behavior": [3],\n  "reproduction_steps": [' + appended : "")
    );
  }
  function prefixView(output, start, end) {
    const mark = document.createElement("em");
    mark.textContent = end;
    output.replaceChildren(start, mark);
  }
  function traceStack() {
    for (const [index, el] of all(".frame kbd, #verdict").entries()) {
      animate(el, [{ scale: 1 }, { scale: index < 2 ? 1.16 : 1.035 }, { scale: 1 }], 320, index * 180);
    }
  }
  function recheck(i) {
    prefixView($("#prefix"), prettyPrefix(i, "1,2"), "]}");
    $("#prefix").classList.toggle("reject", !i);
    $("#return").classList.toggle("reject", !i);
    $("#context").textContent = i
      ? t(
          "前两个字段已经写完，当前数组属于复现步骤。",
          "The first two fields are complete. This array holds the steps.",
        )
      : t(
          "粉色部分是待检查的候选。切换字段，看看同一个 token 的判断会不会变。",
          "The pink text is the candidate. Switch fields to try the same token in a different context.",
        );
    if (!$("#stack").hidden) traceStack();
    $("#need").textContent = i
      ? t(
          "最后一个字段已经写完，允许用 } 结束对象。",
          "The last field is complete. The object can close with }.",
        )
      : t("后面还有预期行为字段，这里需要逗号。", "Another field follows. The object needs a comma.");
    $("#verdict").classList.toggle("pass", i === 1);
    $("#verdict").textContent = i
      ? t("✓ 接受整个 token　掩码位为 1", "✓ Accept token · mask bit 1")
      : t("× 拒绝整个 token　掩码位为 0", "× Reject token · mask bit 0");
  }
  choices("#caller", recheck);
  recheck(0);

  // The illustrative scores make an illegal candidate highest at each step.
  const { tokens, frames } = EXAMPLE.trace;
  let cursor = 0,
    playback;
  const progress = frames.map((frame) => {
    const part = document.createElement("span");
    part.textContent = tokens[frame.pick];
    $("#progress").append(part);
    return part;
  });
  function decode() {
    const done = cursor === frames.length;
    const frame = frames[Math.min(cursor, frames.length - 1)];
    const output = frames
      .slice(0, cursor)
      .map((f) => tokens[f.pick])
      .filter((s) => s !== "EOS")
      .join("");
    prefixView($("#generated"), prettyPrefix(true, ""), output);
    $("#generated").classList.toggle("done", done);
    progress.forEach((part, i) => {
      part.className = i === cursor ? "current" : i < cursor ? "done" : "";
      if (i === cursor - 1)
        animate(part, [{ translate: "0 3px" }, { translate: "0 -2px" }, { translate: "0 0" }], 240);
    });
    $("#step").textContent = done
      ? t("完成 · 最后一步", "Done · final step")
      : t("第 ", "Step ") + (cursor + 1) + " / " + frames.length + t(" 步", "");
    $("#accept").textContent = done
      ? t("再演示一次", "Replay")
      : t("接受  ", "Accept  ") + tokens[frame.pick];
    $(".scores tbody").replaceChildren();
    tokens.forEach((token, i) => {
      const score = i === 4 ? 9.8 : i === frame.pick ? 8.6 : [5.1, 3.2, 4.8, 5.8, 9.8, 6.6, 4.1, 5.5][i];
      const allowed = frame.allowed[i];
      const row = $(".scores tbody").insertRow();
      row.className = frame.pick === i ? "chosen" : allowed ? "" : "off";
      [token, score, allowed ? 1 : 0, allowed ? score : "−∞"].forEach(
        (value) => (row.insertCell().textContent = value),
      );
    });
    $("#status").textContent = done
      ? t("会话已结束。EOS 不写入 JSON。", "Done. EOS stays out of the JSON.")
      : cursor === 4
        ? t(
            "整个对象已闭合，此时才能接受结束符 EOS。",
            "The object is complete. EOS can now end the output.",
          )
        : cursor === 3
          ? t(
              "复现步骤是最后一个字段，]} 通过完整栈复查。屏蔽 x 后，它的分数最高。",
              "Steps come last, so ]} passes the stack check and wins once x is masked.",
            )
          : t(
              "掩码把 x 的分数改为 −∞，它就不会被选中。模型从允许的候选中选分数最高的一个，标在黄色行。",
              "The mask sets the score of x to −∞. The highest remaining score wins, shown in yellow.",
            );
  }
  function stopPlayback() {
    clearInterval(playback);
    playback = null;
    $("#auto span").textContent = t("自动播放", "Autoplay");
    $("#auto").classList.remove("running");
  }
  function advance() {
    cursor = (cursor + 1) % (frames.length + 1);
    decode();
    if (cursor === frames.length) stopPlayback();
  }
  $("#accept").onclick = () => {
    stopPlayback();
    advance();
  };
  $("#auto").onclick = () => {
    if (playback) return stopPlayback();
    if (cursor === frames.length) advance();
    $("#auto span").textContent = t("暂停播放", "Pause");
    $("#auto").classList.add("running");
    playback = setInterval(advance, 1550);
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stopPlayback();
  });
  new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) stopPlayback();
  }).observe($("#decode"));
  $("#rewind").onclick = () => {
    stopPlayback();
    cursor = 0;
    decode();
  };
  decode();

  $("#show-decoder").addEventListener("click", () => {
    paint("#lab .tools", 0);
    openPanel(0);
    cursor = 0;
    decode();
  });
  function refreshLabels() {
    stopPlayback();
    showKeys(zoomed, half);
    drawKeyboard();
    recheck(choiceIndex("#caller"));
    decode();
  }
  document.addEventListener("site-language", refreshLabels);
  refreshLabels();
})();
