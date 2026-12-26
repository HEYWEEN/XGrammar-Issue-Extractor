"use strict";

// The illustration stays a standalone SVG. Its local coordinate system is
// 680 × 500 and the face is tilted by -5 degrees around the neck.
(() => {
  const art = document.getElementById("portrait");
  const toggle = document.getElementById("motion");
  const bubble = document.getElementById("bubble");
  const media = matchMedia("(prefers-reduced-motion: reduce)");
  const replies = {
    pet: ["Hey, my hat!", "One more pat and we’ll tackle the next issue.", "A little purr before we crack the case."],
    wink: ["You found my paw print!", "Blue key? Let me check the stack.", "Your turn on call!"],
    sip: ["Extra foam, please.", "One latte per stack!"]
  };
  const sayings = {
    pet: ["喵呜，帽子要掉啦！", "再摸一下，就陪你查下一条 Issue。", "破案之前，先呼噜一会儿。"],
    wink: ["喵！找到隐藏的猫爪了。", "蓝色键先别急，等我查查栈！", "再戳一下，就该你值班啦。"],
    sip: ["猫爪拿铁，今天也要加双份奶泡。", "这杯咖啡，刚好够查完一个栈。"]
  };
  const count = { pet: 0, wink: 0, sip: 0 };
  let tipTimer, scene;

  function react(kind) {
    const lines = t(sayings,replies)[kind];
    bubble.textContent = lines[count[kind]++ % lines.length];
    bubble.hidden = false;
    clearTimeout(tipTimer);
    tipTimer = setTimeout(() => bubble.hidden = true, 2600);
    scene?.express(kind);
  }
  document.getElementById("paw").onclick = () => react("wink");
  document.getElementById("hat").onclick = () => react("pet");
  document.getElementById("coffee").onclick = () => react("sip");

  function mount() {
    if (scene) return;
    const svg = art.contentDocument?.documentElement;
    if (!svg || !svg.querySelector("#detective")) return;
    const find = id => svg.querySelector("#" + id);
    const face = find("detective");
    const eyes = ["left", "right"].map((id, i) => ({
      pupil: find(id + "-pupil"), shine: find(id + "-shine"),
      opening: find(id + "-lids"), lash: find(id + "-lash"),
      radius: i ? 24 : 22
    }));
    const idle = { x: -.27, y: .27 };
    let target = idle;
    const gaze = { ...idle };
    let motion = !media.matches, inView = true;
    let frame = 0, last = 0, blinkTimer, touchTimer, clearPose, blink;
    let box;
    const active = () => motion && inView && !document.hidden;

    function track() {
      // Keep a little white visible, even beyond the edges of the window.
      const x = gaze.x, y = gaze.y;
      const move = (node, dx, dy) => node.setAttribute("transform",
        "translate(" + dx.toFixed(2) + " " + dy.toFixed(2) + ")");
      move(eyes[0].pupil, 2 + x * 6.7, -2 + y * 5.5);
      move(eyes[1].pupil, 1 + x * 7.6, -1 + y * 6.3);
      // Small corneal highlights lag behind the pupil. Glass glints stay fixed.
      eyes.forEach(eye => move(eye.shine, -1.45 * x, -1.25 * y));
      face.setAttribute("transform", "translate(" + (x * 1.35).toFixed(2) + " " +
        (y * 1.3).toFixed(2) + ") rotate(" + (x * 1.6).toFixed(2) + " 0 44)");
    }

    function lids(eye, closed, happy) {
      const r = eye.radius, h = r * (1 - closed);
      const edge = (happy ? 5 : -1) * closed;
      const arc = (happy ? -16 : 10) * closed;
      // The upper and lower lids meet on a curve without squashing the pupil.
      eye.opening.setAttribute("d",
        'M' + -r + ' ' + (edge-h) + ' Q0 ' + (arc-h) + ' ' + r + ' ' + (edge-h) +
        'V' + (edge+h) + ' Q0 ' + (arc+h) + ' ' + -r + ' ' + (edge+h) + 'Z');
      eye.lash.setAttribute("d", 'M' + (-r*.76) + ' ' + edge + ' Q0 ' + arc + ' ' + (r*.76) + ' ' + edge);
      eye.lash.setAttribute("opacity", Math.max(0, closed * 5 - 4));
    }

    function request() {
      if (!frame && active()) frame = requestAnimationFrame(update);
    }
    function planBlink(double = false) {
      clearTimeout(blinkTimer);
      if (!active()) return;
      blinkTimer = setTimeout(() => {
        blink = { start: performance.now(), kind: "blink", hold: 38, double };
        request();
      }, double ? 155 : 2800 + Math.random() * 3600);
    }
    function update(now) {
      frame = 0;
      if (!active()) return;
      const dt = Math.max(1, Math.min(34, now - last));
      last = now;
      const factor = 1 - Math.exp(-dt / 74);
      gaze.x += (target.x - gaze.x) * factor;
      gaze.y += (target.y - gaze.y) * factor;
      const moving = Math.hypot(target.x - gaze.x, target.y - gaze.y) > .004;
      track();
      if (blink) {
        const { start, kind, hold, double } = blink;
        const elapsed = Math.max(0, now - start);
        const amount = Math.max(0, Math.min(elapsed / 82, 1, (224 + hold - elapsed) / 142));
        const eased = amount * amount * (3 - 2 * amount);
        lids(eyes[0], kind === "wink" ? 0 : eased, kind !== "blink");
        lids(eyes[1], eased, kind !== "blink");
        if (elapsed >= 224 + hold) {
          blink = null;
          planBlink(kind === "blink" && !double && Math.random() < .18);
        }
      }
      if (moving || blink) request();
    }

    function express(kind) {
      if (!active()) return;
      clearTimeout(blinkTimer);
      clearTimeout(clearPose);
      svg.classList.remove("pet", "wink", "sip");
      // Restart a short gesture even on repeated taps.
      void svg.getBoundingClientRect();
      svg.classList.add(kind);
      clearPose = setTimeout(() => svg.classList.remove(kind), 1250);
      blink = { start: performance.now(), kind, hold: kind === "pet" ? 500 : 285 };
      request();
    }
    function look(event) {
      if (!active()) return;
      box ??= art.getBoundingClientRect();
      if (!box.width || !box.height) return;
      const x = (event.clientX - box.left) * 680 / box.width - 353;
      const y = (event.clientY - box.top) * 500 / box.height - 200;
      // Inverse face rotation and smooth saturation near the nose.
      const d = Math.hypot(x, y, 105);
      target = { x: (.9962*x - .0872*y) / d, y: (.0872*x + .9962*y) / d };
      clearTimeout(touchTimer);
      if (event.pointerType !== "mouse") touchTimer = setTimeout(rest, 1550);
      request();
    }
    function rest() {
      target = idle;
      request();
    }
    document.addEventListener("site-language", () => {
      bubble.hidden = true;
      sync();
    });
    function sync() {
      const label = motion ? t("暂停小猫动画","Pause cat animation") : t("播放小猫动画","Play cat animation");
      toggle.title = label;
      toggle.setAttribute("aria-label", label);
      toggle.classList.toggle("paused", !motion);
      svg.classList.toggle("still", !motion);
      svg.classList.toggle("active", motion);
      svg.classList.toggle("away", !inView || document.hidden);
      clearTimeout(blinkTimer);
      clearTimeout(touchTimer);
      clearTimeout(clearPose);
      svg.classList.remove("pet", "wink", "sip");
      invalidateBox();
      cancelAnimationFrame(frame);
      frame = 0;
      blink = null;
      eyes.forEach(e => lids(e, 0, false));
      target = idle;
      Object.assign(gaze, idle);
      track();
      if (active()) planBlink();
    }
    function invalidateBox() { box = null; }
    window.addEventListener("scroll", invalidateBox, { passive: true });
    window.addEventListener("resize", invalidateBox);
    window.addEventListener("pointermove", look, { passive: true });
    window.addEventListener("pointerdown", look, { passive: true });
    document.documentElement.addEventListener("pointerleave", rest);
    window.addEventListener("blur", rest);
    document.addEventListener("visibilitychange", sync);
    new IntersectionObserver(([entry]) => {
      if (inView === entry.isIntersecting) return;
      inView = entry.isIntersecting;
      sync();
    }).observe(art);
    media.addEventListener("change", () => { motion = !media.matches; sync(); });
    toggle.onclick = () => { motion = !motion; sync(); };
    toggle.hidden = false;
    scene = { express };
    sync();
  }

  art.addEventListener("load", mount);
  mount();
})();
