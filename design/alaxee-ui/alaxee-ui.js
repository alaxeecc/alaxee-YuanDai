/*!
 * Alaxee UI · 曦  v1.0 —— 可选的小脚本（不引也能用 CSS 部分）
 * - data-ax-theme="auto"：6–18 点曦·晨粉，其余暮·梅子；每分钟看一次时间
 * - AX.theme('dusk')        换主题（记在 localStorage，下次打开还是它；AX.theme('auto') 恢复跟随时间）
 * - AX.toast('已保存', { type: 'success' | 'danger', ms: 2600 })
 * - AX.open('#id') / AX.close('#id')，或在按钮上写 data-ax-open="#id"、弹窗里写 data-ax-close
 * - .ax-seg / .ax-tabs 里的按钮点了自动切换 is-active，并发出 'ax:change' 事件
 * - .ax-btn 点按时迸出几颗小星星（.ax-btn--quiet 不迸）
 * - .ax-range 拖动时更新已填充的那段颜色
 * - .ax-composer 里的 textarea 跟着内容长高
 */
(function () {
  "use strict";
  const root = document.documentElement;
  const KEY = "ax-theme";
  const reduce = () => matchMedia("(prefers-reduced-motion: reduce)").matches || root.dataset.axMotion === "reduce";

  // ---------------------------------------------------------------- 主题
  let wanted = localStorage.getItem(KEY) || root.dataset.axTheme || "xi";
  function skyTheme() { const h = new Date().getHours(); return h >= 6 && h < 18 ? "xi" : "dusk"; }
  function apply() {
    const t = wanted === "auto" ? skyTheme() : wanted;
    if (root.dataset.axTheme !== t) root.dataset.axTheme = t;
    root.dataset.axThemeChoice = wanted;
    document.querySelectorAll("[data-ax-icon-day]").forEach((img) => {   // 图标跟着白天 / 晚上换
      const night = t === "dusk" || t === "alaxee" || t === "glass";
      img.src = night ? img.dataset.axIconNight : img.dataset.axIconDay;
    });
  }
  function theme(name) {
    if (!name) return wanted;
    wanted = name;
    localStorage.setItem(KEY, name);
    apply();
    document.dispatchEvent(new CustomEvent("ax:theme", { detail: { choice: wanted, theme: root.dataset.axTheme } }));
    return wanted;
  }
  apply();
  setInterval(() => wanted === "auto" && apply(), 60 * 1000);

  // ---------------------------------------------------------------- 提示条
  let tray;
  function toast(text, opts = {}) {
    if (!tray) { tray = document.createElement("div"); tray.className = "ax-toasts ax"; tray.setAttribute("role", "status"); document.body.appendChild(tray); }
    const el = document.createElement("div");
    el.className = "ax-toast" + (opts.type ? " ax-toast--" + opts.type : "");
    el.innerHTML = '<span class="ax-star ax-star--twinkle"></span><span></span>';
    el.lastChild.textContent = text;
    tray.appendChild(el);
    setTimeout(() => { el.classList.add("is-leaving"); setTimeout(() => el.remove(), 260); }, opts.ms || 2600);
    return el;
  }

  // ---------------------------------------------------------------- 弹窗
  const $ = (sel) => (typeof sel === "string" ? document.querySelector(sel) : sel);
  function open(sel) { const d = $(sel); if (d && !d.open) d.showModal(); }
  function close(sel) { const d = $(sel); if (d && d.open) d.close(); }

  document.addEventListener("click", (e) => {
    const opener = e.target.closest("[data-ax-open]");
    if (opener) { open(opener.dataset.axOpen); return; }
    const closer = e.target.closest("[data-ax-close]");
    if (closer) { close(closer.closest("dialog")); return; }
    if (e.target.matches("dialog.ax-modal")) {                        // 点弹窗外面关掉
      const r = e.target.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) close(e.target);
    }
    const tab = e.target.closest(".ax-seg > button, .ax-tabs > button");
    if (tab) {
      tab.parentElement.querySelectorAll(":scope > button").forEach((b) => {
        const on = b === tab;
        b.classList.toggle("is-active", on);
        if (b.hasAttribute("aria-selected")) b.setAttribute("aria-selected", on);
        if (b.hasAttribute("aria-pressed")) b.setAttribute("aria-pressed", on);
      });
      tab.parentElement.dispatchEvent(new CustomEvent("ax:change", { bubbles: true, detail: { value: tab.dataset.value ?? tab.textContent.trim(), button: tab } }));
    }
  });

  // ---------------------------------------------------------------- 点按小星星
  document.addEventListener("pointerdown", (e) => {
    const btn = e.target.closest(".ax-btn");
    if (!btn || btn.classList.contains("ax-btn--quiet") || btn.disabled || reduce()) return;
    const r = btn.getBoundingClientRect();
    for (let i = 0; i < 5; i++) {
      const s = document.createElement("i");
      const a = (Math.PI * 2 * i) / 5 + Math.random() * 0.8;
      const d = 18 + Math.random() * 16;
      s.className = "ax-spark";
      s.style.left = e.clientX - r.left - 5 + "px";
      s.style.top = e.clientY - r.top - 5 + "px";
      s.style.setProperty("--dx", Math.cos(a) * d + "px");
      s.style.setProperty("--dy", Math.sin(a) * d + "px");
      s.style.width = s.style.height = 6 + Math.random() * 6 + "px";
      btn.appendChild(s);
      setTimeout(() => s.remove(), 700);
    }
  });

  // ---------------------------------------------------------------- 滑块、输入框
  function fillRange(el) { const min = +el.min || 0, max = +el.max || 100; el.style.setProperty("--v", ((el.value - min) / (max - min)) * 100 + "%"); }
  function grow(el) { el.style.height = "auto"; el.style.height = Math.min(el.scrollHeight, 160) + "px"; }
  document.addEventListener("input", (e) => {
    if (e.target.matches(".ax-range")) fillRange(e.target);
    if (e.target.matches(".ax-composer textarea")) grow(e.target);
  });
  function init(scope = document) { scope.querySelectorAll(".ax-range").forEach(fillRange); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => { init(); apply(); }); else init();

  window.AX = { theme, toast, open, close, init };
})();
