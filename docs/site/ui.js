"use strict";

const $ = (selector) => document.querySelector(selector);
const all = (selector) => [...document.querySelectorAll(selector)];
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
document.addEventListener("click", (e) => {
  if (!menu.contains(e.target)) toggleMenu(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("#nav").classList.contains("open")) {
    toggleMenu(false);
    menu.focus();
  }
});
const links = all("#nav a");
const sections = links.map((link) => $(link.hash));
function markSection() {
  const shortEnd = Math.ceil(scrollY + innerHeight) >= document.documentElement.scrollHeight;
  const active = shortEnd
    ? sections.length - 1
    : sections.findLastIndex((el) => el.getBoundingClientRect().top <= innerHeight * 0.34);
  links.forEach((link, i) => {
    if (i === active) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  });
}
window.addEventListener("scroll", markSection, { passive: true });
window.addEventListener("resize", markSection);
markSection();

function choiceIndex(group) {
  return all(group + " button").findIndex((button) => button.getAttribute("aria-pressed") === "true");
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

const repo = "https://github.com/HEYWEEN/XGrammar-Issue-Extractor";
const languageButton = $("#language");
let english = new URL(location.href).searchParams.get("lang") === "en";

function t(zh, en) {
  return english ? en : zh;
}

// Keep controls, active selections and scroll position when changing languages.
const captions = all("[data-en]").map((node) => [node, node.textContent]);
const ariaLabels = all("[data-en-label]").map((node) => [node, node.getAttribute("aria-label")]);
const readme = all("[data-readme]").map((node) => [node, node.href]);

function translate() {
  document.documentElement.lang = t("zh-CN", "en");
  document.title = "XGrammar Issue Extractor · " + t("交互实验室", "Interactive Lab");
  languageButton.textContent = t("EN", "中文");
  languageButton.lang = t("en", "zh-CN");
  languageButton.setAttribute("aria-label", t("Switch to English", "切换至中文"));
  captions.forEach(([node, zh]) => {
    node.textContent = t(zh, node.dataset.en);
  });
  ariaLabels.forEach(([node, zh]) => {
    node.setAttribute("aria-label", t(zh, node.dataset.enLabel));
  });
  readme.forEach(([link, zh]) => {
    link.href = t(zh, repo + "/blob/main/README.en.md#" + link.dataset.readme);
  });
  document.dispatchEvent(new Event("site-language"));
  markSection();
}
languageButton.addEventListener("click", () => {
  const current = sections.findLast(
    (section) => section.getBoundingClientRect().top <= innerHeight * 0.34,
  );
  const top = current?.getBoundingClientRect().top;
  english = !english;
  const url = new URL(location.href);
  if (english) url.searchParams.set("lang", "en");
  else url.searchParams.delete("lang");
  if (url.protocol !== "file:") history.replaceState(null, "", url);
  translate();
  if (current) window.scrollBy({ top: current.getBoundingClientRect().top - top, behavior: "instant" });
});
translate();

// A back or forward navigation can restore an earlier language along with the hash.
window.addEventListener("popstate", () => {
  const requested = new URL(location.href).searchParams.get("lang") === "en";
  if (english !== requested) {
    english = requested;
    translate();
  }
});
