"use strict";

const $ = selector => document.querySelector(selector);
const all = selector => [...document.querySelectorAll(selector)];
function paint(group, index) {
  all(group + " button").forEach((button, i) => button.setAttribute("aria-pressed", i === index));
}
function choices(group, change) {
  all(group + " button").forEach((button, i) => {
    button.addEventListener("click", () => {
      paint(group, i);
      change(i);
    });
  });
}

const menu = $(".menu");
function toggleMenu(open) {
  menu.setAttribute("aria-expanded", open);
  $("#nav").classList.toggle("open", open);
}
menu.onclick = () => toggleMenu(!$("#nav").classList.contains("open"));
document.addEventListener("click", e => {
  if (!menu.contains(e.target)) toggleMenu(false);
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && $("#nav").classList.contains("open")) {
    toggleMenu(false);
    menu.focus();
  }
});
const links = all("#nav a");
const sections = links.map(link => $(link.hash));
function markSection() {
  const shortEnd = Math.ceil(scrollY + innerHeight) >= document.documentElement.scrollHeight;
  const active = shortEnd ? sections.length - 1 : sections.findLastIndex(el => el.getBoundingClientRect().top <= innerHeight * 0.34);
  links.forEach((link, i) => {
    if (i === active) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  });
}
window.addEventListener("scroll", markSection, {passive:true});
window.addEventListener("resize", markSection);
markSection();

let tip = 0, bubbleTimer;
$("#paw").onclick = () => {
  const tips = ["喵！找到隐藏的猫爪了。", "蓝色键先别按，等我查查栈！", "我的咖啡也要用 UTF-8 导出。", "再戳一下，就该你值班啦。"];
  clearTimeout(bubbleTimer);
  $("#bubble").textContent = tips[tip++ % tips.length];
  $("#bubble").hidden = false;
  bubbleTimer = setTimeout(() => $("#bubble").hidden = true, 3200);
};

choices("#lab .tools", index => {
  all("#lab article").forEach((panel, i) => panel.hidden = i !== index);
  $("#figure").href = "figures/" + ["cache-mechanism", "stack-recheck", "method-overview"][index] + ".svg";
  markSection();
});

// Only ordinary tokens have keycaps. The extra EOS bit counts toward bitmap size.
const cache = EXAMPLE.cache;
const names = ["拒绝", "接受", "未决"];
const prompts = [
  "数组的一项刚写完，只有少数分隔符能直接接上。试着换一个语法位置。",
  "字符串里可以接上大部分普通文本。这次只记录少量不能接上的 token 就够了。",
  "整数中途允许接数字，许多其他字符会被拒绝。逐个存编号要花更多空间。"
];
let preset, states;
let zoomed = false, half = 0;
const keys = cache.vocabulary.slice(0, cache.stop_token).map((token, i) => {
  const key = document.createElement("button");
  key.tabIndex = i === 0 ? 0 : -1;
  key.onclick = () => {
    states[i] = (states[i] + 1) % 3;
    drawKeyboard();
    inspect(i);
  };
  key.onmouseenter = () => inspect(i);
  key.onfocus = () => {
    keys.forEach(k => k.tabIndex = k === key ? 0 : -1);
    inspect(i);
  };
  key.onkeydown = e => {
    const columns = zoomed ? 6 : 12;
    const step = {ArrowLeft:-1, ArrowRight:1, ArrowDown:columns, ArrowUp:-columns}[e.key];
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
  $("#zoom span").textContent = zoomed ? "完整键盘" : "放大键帽";
  $("#half").hidden = !zoomed;
  paint("#half", half);
  keys.forEach((key, i) => {
    key.hidden = zoomed && Math.floor(i / 48) !== half;
    key.tabIndex = i === half * 48 ? 0 : -1;
  });
  hint();
}
$("#zoom").onclick = () => showKeys(!zoomed);
choices("#half", i => showKeys(true, i));
matchMedia("(max-width:920px)").addEventListener("change", () => showKeys(false));
function inspect(i) {
  $("#keyinfo").textContent = "键 #" + i + "  「" + cache.vocabulary[i] + "」 · " + names[states[i]] + "  · 点击切换判定";
}
function hint() {
  $("#keyinfo").textContent = zoomed ? "统计包含全部 96 个键，切换分区可检查其余键。" : "点击键帽改变判定，看看空间开销如何变化。";
}
$("#keys").onmouseleave = hint;
$("#keys").onfocusout = hint;
function selectPreset(i) {
  preset = i;
  states = [...cache.grammar_examples[i].states].map(c => c === "?" ? 2 : Number(c));
  drawKeyboard();
  hint();
}
function drawKeyboard() {
  const custom = states.map(v => v === 2 ? "?" : v).join("") !== cache.grammar_examples[preset].states;
  const [r,a,u] = [0,1,2].map(value => states.filter(s => s === value).length);
  keys.forEach((key, i) => {
    const state = states[i];
    const token = cache.vocabulary[i];
    const rare = state !== 2 && [r,a][state] <= 4 && token.length <= 2;
    key.className = ["block","allow","wait"][state] + (rare ? " rare" : "");
    key.textContent = rare || state === 2 && token.length <= 2 ? token : ["×","✓","?"][state];
    key.setAttribute("aria-label", "Token " + i + " " + token + "，" + names[state]);
  });
  $("#n1").textContent = a;
  $("#n0").textContent = r;
  $("#nu").textContent = u;
  $("#why").textContent = custom
    ? "已切换到自定义判定。每个编号占 4 字节，试试增减接受项或拒绝项。"
    : prompts[preset];

  // Match compile_entry: prefer bitmap on ties, then the accept list.
  const bytes = [a * cache.id_bytes, r * cache.id_bytes, cache.bitmap_bytes];
  const winner = Math.min(bytes[0], bytes[1]) < bytes[2] ? (a <= r ? 0 : 1) : 2;
  const parts = [a + " × 4 B", r + " × 4 B", "97 位取整"];
  const rows = all("#costs div");
  rows.forEach((row, i) => {
    row.classList.toggle("chosen", i === winner);
    row.querySelector("small").textContent = parts[i];
    row.querySelector("b").textContent = bytes[i] + " B";
  });
  const pending = u * cache.id_bytes;
  $("#formula").textContent = rows[winner].firstElementChild.textContent + " " + bytes[winner] + " B ＋ 未决 " + pending + " B";
  $("#total").textContent = (bytes[winner] + pending) + " B";
  $("#pending").textContent = "96 个普通 token 加一个结束符，共 97 位。蓝色未决键单独存编号，等到解码时再用完整栈复查。";
}
choices("#preset", selectPreset);
$("#reset").onclick = () => selectPreset(preset);
selectPreset(0);

// Same local array state, two different return points in the Issue grammar.
function prettyPrefix(last, appended) {
  return '{\n  "observed_behavior": [4' + (last ? '],\n  "expected_behavior": [3],\n  "reproduction_steps": [' + appended : "");
}
function prefixView(output, start, end) {
  const mark = document.createElement("em");
  mark.textContent = end;
  output.replaceChildren(start, mark);
}
function recheck(i) {
  prefixView($("#prefix"), prettyPrefix(i, "1,2"), "]}");
  $("#need").textContent = i ? "最后一个字段已经写完，允许用 } 结束对象。" : "后面还有预期行为字段，这里需要逗号。";
  $("#verdict").classList.toggle("pass", i === 1);
  $("#verdict").textContent = i ? "✓ 接受整个 token　掩码位为 1" : "× 拒绝整个 token　掩码位为 0";
}
choices("#caller", recheck);
recheck(0);

// The illustrative scores make an illegal candidate highest at each step.
const {tokens, frames} = EXAMPLE.trace;
let cursor = 0;
function decode() {
  const done = cursor === frames.length;
  const frame = frames[Math.min(cursor, frames.length - 1)];
  const output = frames.slice(0, cursor).map(f => tokens[f.pick]).filter(s => s !== "EOS").join("");
  prefixView($("#generated"), prettyPrefix(true, ""), output);
  $("#step").textContent = done ? "完成 · 最后一步" : "第 " + (cursor + 1) + " / " + frames.length + " 步";
  $("#accept").textContent = done ? "再演示一次" : "接受  " + tokens[frame.pick];
  $(".scores tbody").replaceChildren();
  tokens.forEach((token, i) => {
    const score = i === 4 ? 9.8 : i === frame.pick ? 8.6 : [5.1,3.2,4.8,5.8,9.8,6.6,4.1,5.5][i];
    const allowed = frame.allowed[i];
    const row = $(".scores tbody").insertRow();
    row.className = frame.pick === i ? "chosen" : allowed ? "" : "off";
    [token,score,allowed ? 1 : 0,allowed ? score : "−∞"].forEach(value => row.insertCell().textContent = value);
  });
  $("#status").textContent = done ? "会话已结束。EOS 不写入 JSON。" : cursor === 4
    ? "整个对象已闭合，此时才能接受结束符 EOS。"
    : "x 的分数最高，但语法不允许。接受黄色行的 token 后，会话才向前推进。";
}
$("#accept").onclick = () => {
  cursor = (cursor + 1) % (frames.length + 1);
  decode();
};
$("#rewind").onclick = () => { cursor = 0; decode(); };
decode();

// Archived export-utf8 output, with optional section-based step correction.
const fields = ["observed_behavior","expected_behavior","reproduction_steps"];
let refined = false, field = 2;
const sourceRows = EXAMPLE.lines.map(([line], i) => {
  const title = ["Steps to reproduce", "", "Expected behavior", "Actual behavior"][i];
  if (title) {
    const heading = document.createElement("h4");
    heading.textContent = title;
    $("#source").append(heading);
  }
  const row = document.createElement("div");
  const label = document.createElement("b");
  label.textContent = i + 1;
  row.append(label, document.createTextNode(line));
  $("#source").append(row);
  return row;
});
const fieldButtons = fields.map(name => {
  const button = document.createElement("button");
  button.append('"' + name + '":', document.createElement("b"));
  $("#json").append(button);
  return button;
});
function evidence() {
  const ids = [[1],[],refined ? [1,2] : [2,3]];
  paint("#json", field);
  fieldButtons.forEach((button, i) => {
    button.lastElementChild.textContent = "[" + ids[i].join(", ") + "]" + (i === 2 ? "" : ",");
  });
  sourceRows.forEach((line, i) => line.classList.toggle("mark", ids[field].includes(i + 1)));
  $("#quotes").replaceChildren(...ids[field].map(id => {
    const p = document.createElement("p");
    p.textContent = EXAMPLE.lines[id - 1][0];
    return p;
  }));
  $("#offsets").textContent = ids[field].length ? "原文字符区间　" + ids[field].map(id => {
    const [, start, end] = EXAMPLE.lines[id - 1];
    return "[" + start + ", " + end + ")";
  }).join("  ·  ") : "没有引用任何原文片段。";
  $("#detail").textContent = [
    "第 1 句是创建报告的操作。真正的乱码在第 4 句。步骤校正不会改动这个字段。",
    "模型漏掉了第 3 句。用户希望下载时保留原文件名。步骤校正也不会补上它。",
    refined ? "程序直接取步骤章节里的第 1、2 句，只改这个字段。它复用同一次模型输出，无需重新生成。"
      : "JSON 格式正确，编号也都存在。不过第 3 句是用户的预期。试试开启步骤校正。"
  ][field];
}
choices("#refine", i => { refined = i === 1; field = 2; evidence(); });
choices("#json", i => { field = i; evidence(); });
evidence();

function measurements(i) {
  const data = EXAMPLE.system[i ? "issue" : "json"];
  const saving = (100 * (1 - data.adaptive[0] / data.fixed[0])).toFixed(1);
  const percent = document.createElement("strong");
  percent.textContent = saving + "%";
  $("#saving").replaceChildren("与统一使用位图相比，自适应表示节省了 ", percent, " 的缓存载荷。");
  $("#replay").textContent = "重放 " + data.count.toLocaleString("en-US") + " 个前缀，两种缓存的掩码都与全词表扫描逐位一致。";
  $("#chart").replaceChildren();
  $("#timing").replaceChildren();
  for (const [mode, label] of [["scan","全词表扫描"],["fixed","固定位图"],["adaptive","自适应缓存"]]) {
    const [bytes, ms] = data[mode];
    function metric(value) {
      const line = document.createElement("div");
      const number = document.createElement("b");
      line.className = "row";
      number.textContent = value;
      line.append(label, number);
      return line;
    }
    $("#timing").append(metric(ms.toFixed(3) + " ms"));
    if (mode === "scan") continue;
    const bar = document.createElement("div");
    const track = document.createElement("div");
    track.className = "track";
    const fill = document.createElement("i");
    fill.style.width = (100 * bytes / data.fixed[0]) + "%";
    track.append(fill);
    bar.append(metric(bytes.toLocaleString("en-US") + " B"), track);
    $("#chart").append(bar);
  }
}
choices("#grammar", measurements);
measurements(0);
