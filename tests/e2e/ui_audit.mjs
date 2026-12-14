// 界面体检：每个页面 × 三种窗口宽度，自动查成熟产品不该有的毛病，写一份报告和截图。
// 由 run_ui_audit.py 启动（临时目录、假模型，不碰你的数据）。和 ui_check.mjs 的分工：
//   ui_check 查“功能能不能用”，ui_audit 查“看起来、用起来精不精致”。
// 规则（问题分三级：错 = 必须改，提醒 = 要看一眼，信息 = 统计）：
//   横向溢出、字被截掉（没有省略号）、滚动框套滚动框、按钮太小、按钮叠在一起、按钮超出窗口、
//   字和背景对比度不够、字号种类太多、同一个信息在屏幕上出现好几次、空卡片、面板开关没有过渡、
//   同一组列表的时间顺序不一致。
import fs from "node:fs";
import assert from "node:assert/strict";
import path from "node:path";
import puppeteer from "puppeteer-core";

const { BASE, MODEL_BASE, OUT } = process.env;
fs.mkdirSync(OUT, { recursive: true });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// 沙盒/服务器上常常没有中文字体，截图会变成方框、字宽也量不准：有 @fontsource 的思源黑体就借来用（只在体检的浏览器里）
const FONT_DIRS = [process.env.CJK_FONT_DIR, "node_modules/@fontsource/noto-sans-sc/files", "../../.arena/shot/node_modules/@fontsource/noto-sans-sc/files"]
  .filter(Boolean).map((d) => path.resolve(path.dirname(new URL(import.meta.url).pathname), d));
const FONT_DIR = FONT_DIRS.find((d) => fs.existsSync(path.join(d, "noto-sans-sc-chinese-simplified-400-normal.woff2")));
async function newPage(vp) {
  const p = await browser.newPage();
  // 常规三尺寸固定同一天色，避免按执行机器的时钟随机改变截图基准。四时切换见 flowPreview。
  await p.evaluateOnNewDocument(() => { if (!localStorage.getItem('yuandai-theme')) localStorage.setItem('yuandai-theme','night'); });
  if (vp) await p.setViewport(vp);
  if (FONT_DIR) {
    await p.setRequestInterception(true);
    p.on("request", (r) => {
      if (!r.url().includes("/__audit_font/")) return r.continue();
      const w = r.url().includes("600") ? "500" : "400";
      r.respond({ status: 200, contentType: "font/woff2", body: fs.readFileSync(path.join(FONT_DIR, `noto-sans-sc-chinese-simplified-${w}-normal.woff2`)) });
    });
    await p.evaluateOnNewDocument(() => {
      const css = ["400", "600"].map((w) => ["Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC"].map((f) =>
        `@font-face{font-family:"${f}";font-weight:${w};src:url(/__audit_font/${w}.woff2)}`).join("")).join("");
      document.addEventListener("DOMContentLoaded", () => { const s = document.createElement("style"); s.textContent = css; document.head.appendChild(s); });
    });
  }
  return p;
}

async function launchBrowser() {
  if (process.env.CHROME_PATH) return puppeteer.launch({ executablePath: process.env.CHROME_PATH, headless: true });
  const chromium = (await import("@sparticuz/chromium")).default;
  return puppeteer.launch({ args: chromium.args, executablePath: await chromium.executablePath(), headless: true });
}

// ---------------------------------------------------------------- 在页面里跑的检查
function pageAudit(opts) {
  const out = [];
  const W = innerWidth, H = innerHeight, mobile = W <= 760;
  const add = (level, rule, el, detail) => out.push({ level, rule, where: el ? describe(el) : "", detail });
  function describe(el) {
    const parts = [];
    for (let e = el, k = 0; e && e !== document.body && k < 3; e = e.parentElement, k++) {
      let s = e.tagName.toLowerCase();
      if (e.id) { s += "#" + e.id; parts.unshift(s); break; }
      const cls = [...e.classList].slice(0, 2).join(".");
      if (cls) s += "." + cls;
      parts.unshift(s);
    }
    const t = (el.innerText || el.value || el.getAttribute("aria-label") || el.title || "").trim().replace(/\s+/g, " ").slice(0, 24);
    return parts.join(" > ") + (t ? ` 「${t}」` : "");
  }
  // 真正看得见的那一块：被外面会滚动/裁剪的框挡住的部分不算（比如滚到面板外面的内容、横向滑动条里没滑到的分栏）
  const visRect = new Map();
  function clipped(el) {
    if (visRect.has(el)) return visRect.get(el);
    const r0 = el.getBoundingClientRect();
    let r = { left: r0.left, top: r0.top, right: r0.right, bottom: r0.bottom };
    for (let p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      const cs = getComputedStyle(p);
      if (cs.overflowX === "visible" && cs.overflowY === "visible") continue;
      const q = p.getBoundingClientRect();
      if (cs.overflowX !== "visible") { r.left = Math.max(r.left, q.left); r.right = Math.min(r.right, q.right); }
      if (cs.overflowY !== "visible") { r.top = Math.max(r.top, q.top); r.bottom = Math.min(r.bottom, q.bottom); }
    }
    r.width = r.right - r.left; r.height = r.bottom - r.top;
    visRect.set(el, r);
    return r;
  }
  function shown(el) {
    const r0 = el.getBoundingClientRect();
    if (r0.width <= 2 || r0.height <= 2) return false;               // 读屏用的隐藏文字（1 像素宽）不算
    if (el.closest("details:not([open]) > :not(summary)")) return false;  // 收起来的“更多”里面的东西
    for (let e = el; e; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.display === "none" || cs.visibility === "hidden" || +cs.opacity === 0) return false;
    }
    const r = clipped(el);
    if (r.width < 1 || r.height < 1) return false;
    return r.bottom > 0 && r.top < H && r.right > 0 && r.left < W;
  }
  // 点击范围：元素本身，加上用 ::after / ::before 撑大的透明点击区
  function hitRect(el) {
    const r = el.getBoundingClientRect();
    let { left, top, right, bottom } = r;
    for (const pe of ["::after", "::before"]) {
      const cs = getComputedStyle(el, pe);
      if (cs.content === "none" || cs.position !== "absolute") continue;
      const n = (v) => (/px$/.test(v) ? parseFloat(v) : 0);
      left = Math.min(left, r.left + n(cs.left)); right = Math.max(right, r.right - n(cs.right));
      top = Math.min(top, r.top + n(cs.top)); bottom = Math.max(bottom, r.bottom - n(cs.bottom));
    }
    return { width: right - left, height: bottom - top };
  }
  const all = [...document.body.querySelectorAll("*")].filter((e) => !["SCRIPT", "STYLE", "svg", "path", "BR"].includes(e.tagName));
  const vis = all.filter(shown);
  const ownText = (e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());

  // 1. 横向溢出
  const ov = document.documentElement.scrollWidth - W;
  if (ov > 1) {
    // 找出是谁撑出去的：自己超出窗口、而它的上一层没有超出的那个
    const out = all.filter((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.right > W + 1; });
    const culprits = out.filter((e) => !out.includes(e.parentElement)).slice(0, 3);
    add("错", "页面横向溢出", culprits[0] || null, `${ov}px` + (culprits.length > 1 ? `；还有 ${culprits.slice(1).map(describe).join("；")}` : ""));
  }

  // 2. 字被截掉（没有省略号、也不是故意的几行截断）
  for (const e of vis) {
    if (!ownText(e)) continue;
    const cs = getComputedStyle(e);
    const clipX = /(hidden|clip)/.test(cs.overflowX) && e.scrollWidth > e.clientWidth + 1;
    const clipY = /(hidden|clip)/.test(cs.overflowY) && e.scrollHeight > e.clientHeight + 2;
    if (!clipX && !clipY) continue;
    const ell = cs.textOverflow === "ellipsis" || cs.webkitLineClamp !== "none" && cs.webkitLineClamp !== "";
    add(ell ? "信息" : "错", ell ? "文字用省略号截断" : "字被截掉", e, clipX ? `宽 ${e.clientWidth}，字要 ${e.scrollWidth}` : `高 ${e.clientHeight}，字要 ${e.scrollHeight}`);
  }

  // 3. 滚动框套滚动框（代码、日志这类本来就该单独滚的除外）
  const scrollable = (e) => {
    const cs = getComputedStyle(e);
    return /(auto|scroll)/.test(cs.overflowY) && e.scrollHeight > e.clientHeight + 2;
  };
  for (const e of vis) {
    if (!scrollable(e) || e.matches("pre, pre *, textarea, .r-body, .skill-body, .voice-install-log, .switch-body, .model-list")) continue;
    for (let p = e.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      if (scrollable(p)) { add("提醒", "滚动框套滚动框", e, `外面是 ${describe(p)}`); break; }
    }
  }

  // 4. 按钮太小 / 超出窗口 / 叠在一起
  const minSide = mobile ? 36 : 28;
  const btns = vis.filter((e) => e.matches("button, a[href], [role=button], [role=tab], select, input:not([type=hidden]):not([type=checkbox]):not([type=radio]), label.switch, .chip"));
  for (const b of btns) {
    const r = clipped(b), hit = hitRect(b);
    if (b.closest("p, li .m-content, .answer, .msg .bubble") && b.tagName === "A") continue;     // 正文里的链接
    if (Math.min(hit.width, hit.height) < minSide - 0.5) add("提醒", "按钮太小、不好点", b, `${Math.round(hit.width)}×${Math.round(hit.height)}（至少 ${minSide}）`);
    if (r.right > W + 1 || r.left < -1) add("错", "按钮超出窗口", b, `左 ${Math.round(r.left)} 右 ${Math.round(r.right)}`);
  }
  const top = btns.filter((b) => !btns.some((o) => o !== b && o.contains(b)));
  for (let i = 0; i < top.length; i++) {
    const a = clipped(top[i]);
    for (let j = i + 1; j < top.length; j++) {
      if (top[i].contains(top[j]) || top[j].contains(top[i])) continue;
      const b = clipped(top[j]);
      const ix = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
      const iy = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
      const small = Math.min(a.width * a.height, b.width * b.height);
      if (ix * iy > 0.25 * small) add("错", "按钮叠在一起", top[i], `和 ${describe(top[j])}`);
    }
  }

  // 5. 对比度：房间、照片和浮层直接取浏览器渲染的背景；其余逐层叠加。
  const parse = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const v = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return { r: v[0], g: v[1], b: v[2], a: v.length > 3 ? v[3] : 1 }; };
  const lum = ({ r, g, b }) => { const f = (x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const over = (top, bot) => ({ r: top.r * top.a + bot.r * (1 - top.a), g: top.g * top.a + bot.g * (1 - top.a), b: top.b * top.a + bot.b * (1 - top.a), a: 1 });
  // 玻璃现在画在功能栏与页面的共同底板上，按当时天色取样。
  const panel = parse(getComputedStyle(document.querySelector('#flow-dock'), '::before').backgroundColor);
  let lowContrast = 0;
  for (const e of vis) {
    if (!ownText(e) || e.closest(".stage, #stage")) continue;
    const cs = getComputedStyle(e);
    const layers = [];
    let base = null;
    for (let p = e; p; p = p.parentElement) {
      const bg = parse(getComputedStyle(p).backgroundColor);
      if (bg && bg.a > 0) { layers.push(bg); if (bg.a >= 0.99) { base = bg; break; } }
      if (p.matches(".views")) { base = panel; break; }
    }
    const sample = opts.samples.find(s => s.selector && e.matches(s.selector));
    if (!base && !sample) continue;
    let bg = base;
    if (sample) bg = sample.color;
    else for (let k = layers.length - 1; k >= 0; k--) if (layers[k] !== base) bg = over(layers[k], bg);
    const fg0 = parse(cs.color); if (!fg0) continue;
    const fg = over({ ...fg0, a: fg0.a * +cs.opacity }, bg);
    const L1 = lum(fg), L2 = lum(bg);
    const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    const big = parseFloat(cs.fontSize) >= 18 || (parseFloat(cs.fontSize) >= 14 && +cs.fontWeight >= 600);
    const need = e.matches(":disabled, [disabled] *") ? 0 : big ? 3 : 4.5;
    if (ratio < need - 0.05) { lowContrast++; if (lowContrast <= 12) add("提醒", "字和背景对比度不够", e, `${ratio.toFixed(1)}（至少 ${need}）`); }
  }
  if (lowContrast > 12) add("提醒", "字和背景对比度不够", null, `还有 ${lowContrast - 12} 处`);

  // 6. 字号种类（太多显得乱）
  const sizes = {};
  for (const e of vis) if (ownText(e)) { const s = Math.round(parseFloat(getComputedStyle(e).fontSize) * 2) / 2; sizes[s] = (sizes[s] || 0) + 1; }
  const kinds = Object.keys(sizes).map(Number).sort((a, b) => a - b);
  add("信息", "字号", null, kinds.map((k) => `${k}px×${sizes[k]}`).join(" "));
  if (kinds.length > 8) add("提醒", "字号种类太多", null, `${kinds.length} 种：${kinds.join(" / ")}`);

  // 7. 同一个信息出现好几次（现在查：模型名）
  const model = (document.querySelector("#model-name")?.textContent || "").trim();
  if (model && model.length > 3 && !/未设置/.test(model)) {
    const leaves = vis.filter((e) => ownText(e) && e.textContent.includes(model) && !e.closest(".messages, .switch-body, .model-list, #view-settings, #stage-sub"));
    if (leaves.length > 1) add("提醒", "同一个信息在屏幕上出现好几次", null, `模型名「${model}」：${leaves.map(describe).join("；")}`);
  }

  // 8. 空卡片
  for (const e of vis.filter((x) => x.matches(".card, .panel, section"))) {
    if (!e.innerText.trim() && !e.querySelector("img, canvas, video, input, svg")) add("提醒", "空卡片", e, "");
  }

  // 9. 列表的时间顺序（同一页上不同列表方向不一样会让人困惑）
  const orders = [];
  for (const list of vis.filter((x) => x.matches("ul, ol, .history-list, .mem-rows"))) {
    const times = [...list.querySelectorAll(":scope > * time, :scope > * .h-time")].map((t) => t.textContent.trim()).filter((t) => /^\d{1,2}:\d{2}$/.test(t));
    if (times.length < 3) continue;
    const mins = times.map((t) => +t.split(":")[0] * 60 + +t.split(":")[1]);
    const up = mins.every((m, i) => !i || m >= mins[i - 1]), down = mins.every((m, i) => !i || m <= mins[i - 1]);
    if (up || down) orders.push([describe(list), up ? "早→晚" : "晚→早"]);
  }
  if (new Set(orders.map((o) => o[1])).size > 1) add("提醒", "同一页上列表的时间顺序不一致", null, orders.map((o) => o.join("：")).join("；"));
  return out;
}

// ---------------------------------------------------------------- 走一遍
const browser = await launchBrowser();
const report = [];
let page;

// 隐去文字后截图；按文字框中部的 9 个点取最不利值（浅色字取最亮底色）。
async function sampleBackgrounds() {
  const selectors = ['#presence b','#presence-where','#self-place','#v8-self-doing'];
  const style = await page.addStyleTag({content:`${selectors.join(',')} { -webkit-text-fill-color:transparent; text-shadow:none; }`});
  let pixels;
  try { pixels = await page.screenshot({encoding:'base64'}); }
  finally { await style.evaluate(e => e.remove()); }
  return page.evaluate(async (selectors, pixels) => {
    const image = new Image();
    image.src = 'data:image/png;base64,' + pixels;
    await image.decode();
    const canvas = document.createElement('canvas');
    canvas.width = innerWidth; canvas.height = innerHeight;
    const ctx = canvas.getContext('2d', {willReadFrequently:true});
    ctx.drawImage(image, 0, 0, innerWidth, innerHeight);
    const samples = [];
    for (const selector of selectors) {
      const e = document.querySelector(selector), rect = e.getBoundingClientRect();
      if (!rect.width || !rect.height || rect.bottom < 0 || rect.top >= innerHeight) continue;
      const light = Number(getComputedStyle(e).color.match(/\d+/)[0]) > 128;
      const colors = [];
      for (const x of [.1,.5,.9]) for (const y of [.3,.5,.7]) {
        const [r,g,b] = ctx.getImageData(rect.x + rect.width*x,rect.y + rect.height*y,1,1).data;
        colors.push({r,g,b,brightness:.2126*r+.7152*g+.0722*b});
      }
      colors.sort((a,b) => a.brightness-b.brightness);
      samples.push({selector,color:light ? colors.at(-1) : colors[0]});
    }
    return samples;
  }, selectors, pixels);
}

async function check(view, label) {
  await sleep(700);
  const samples = await sampleBackgrounds();
  const items = await page.evaluate(pageAudit, {samples});
  const file = `${label}-${view}.png`;
  await page.screenshot({ path: path.join(OUT, file) });
  // 面板里的页面很长时，再截一张滚到另一头的（任务页打开时停在最下面，就截最上面），人看截图时不漏掉下半页
  const other = await page.evaluate(() => {
    const v = document.querySelector(".view.active");
    if (!v || v.id === "view-chat" || v.scrollHeight <= v.clientHeight + 80) return null;
    const atTop = v.scrollTop < 10;
    v.scrollTop = atTop ? v.scrollHeight : 0;
    return atTop ? "下半页" : "上半页";
  });
  if (other) {
    await sleep(250);
    await page.screenshot({ path: path.join(OUT, `${label}-${view}-${other}.png`) });
    await page.evaluate(() => { const v = document.querySelector(".view.active"); v.scrollTop = 0; });
  }
  for (const it of items) report.push({ page: view, size: label, ...it });
  const n = (l) => items.filter((i) => i.level === l).length;
  console.log(`[${label}] ${view}：错 ${n("错")}，提醒 ${n("提醒")}`);
}

async function transitionCheck(label) {
  // 面板打开、关上有没有过渡（动画）：开始的那一刻面板应该还没完全出现
  await page.click("#panel-close").catch(() => {});
  await sleep(500);
  await page.click('.nav[data-view="tasks"]');
  const t = await page.evaluate(() => {
    const v = document.querySelector(".views");
    const cs = getComputedStyle(v);
    const dur = Math.max(...cs.transitionDuration.split(",").map(parseFloat), ...cs.animationDuration.split(",").map(parseFloat));
    return { dur, op: +cs.opacity };
  });
  if (!(t.dur > 0.05)) report.push({ page: "面板开关", size: label, level: "提醒", rule: "面板打开没有过渡，一下子出现", where: ".views", detail: `过渡 ${t.dur}s` });
  await sleep(600);
}

async function send(msg) {
  const before = await page.$$eval('#messages .msg.user', rows => rows.length);
  await page.type("#input", msg);
  await page.click("#send");
  await page.waitForFunction(n => document.querySelectorAll('#messages .msg.user').length === n + 1 &&
    document.querySelector('#stop').hidden && document.querySelector('#messages .msg.assistant:last-child .answer'), {timeout:20000}, before);
}

async function setup() {
  // 第一次打开（还没选模型）：用户看到的第一眼
  for (const [label, vp] of [["桌面", { width: 1280, height: 800 }], ["手机", { width: 390, height: 844 }]]) {
    page = await newPage(vp);
    await openApp();
    await check("第一次打开", label);
    await page.click('.nav[data-view="memory"]');
    await check("她记得的-空", label);
    await page.close();
  }
  page = await newPage({ width: 1280, height: 800 });
  await openApp();
  // 设好假模型
  await page.locator('#providers-custom .provider.add').setTimeout(8000).click().catch(async error => {
    await page.screenshot({path:path.join(OUT,'模型配置失败.png')});
    console.error(await page.evaluate(() => ({view:document.body.dataset.view, mode:document.body.className,
      active:document.querySelector('.set-pane.active')?.dataset.pane, configured:state?.configured,
      count:document.querySelectorAll('#providers-custom .provider.add').length})));
    throw error;
  });
  await page.waitForSelector('#name-field', {visible:true, timeout:8000});
  await page.locator('#f-base-url').fill(MODEL_BASE);
  await page.locator('#fetch-models:enabled').setTimeout(8000).click();
  await page.waitForSelector('#settings-model-list .model-item', {visible:true, timeout:10000});
  await page.locator('#settings-model-search').fill('deepseek-chat');
  await page.locator('#settings-model-list .model-item').setTimeout(8000).click();
  assert.equal(await page.$eval('#f-model', e => e.value), 'deepseek-chat');
  await page.locator('#save-btn:enabled').setTimeout(8000).click();
  await page.waitForSelector('#messages', {visible:true});
  // 一段有内容的对话：普通回答、读文件、分步任务
  for (const msg of ["你好远黛", "帮我读文件 hello.txt", "分步任务：读 hello.txt 告诉我里面写了什么"]) await send(msg);
  // 一些记忆：各个类别、很长的一条、带标签的、被否定的（记忆页有内容时才看得出排版问题）
  await page.evaluate(async () => {
    const add = async (content, kind, tags = []) => (await (await fetch("/api/memories", { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ content, kind, tags }) })).json()).memory;
    await add("我家的猫叫团子，三岁，橘色，很黏人", "fact", ["猫"]);
    await add("我喜欢简洁的回答，先说结论", "preference");
    await add("早上一般喝美式，不加糖", "preference", ["咖啡"]);
    await add("下个月 12 号要去东京出差三天，住新宿附近，需要提前订酒店和换日元；回来那天晚上还要和朋友吃饭", "plan", ["出差", "东京"]);
    await add("上周第一次在 UE5 里把角色的走路动画接上了", "event", ["UE5"]);
    await add("生日是 3 月 14 日", "fact");
    const wrong = await add("喜欢喝拿铁", "preference");
    await fetch(`/api/memories/${wrong.id}/forget`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: "其实是美式" }) });
  });
  // 第二段对话：很长的回答（标题、列表、表格、代码、很长的网址）和一次出错
  await page.locator('#letter-new').setTimeout(8000).click();
  await page.waitForSelector('#messages .msg', {hidden:true});
  for (const msg of ["帮我做个长回答：周末去釜山的安排", "模拟出错一次看看"]) await send(msg);
  await page.close();
}

async function openApp() {
  await page.goto(BASE, { waitUntil: "networkidle0" });
  assert.equal(await page.evaluate(() => window.yuandaiRoomReady), true, '首张房间图未能解码');
}

// 与 v8/preview.jpg 的四格同构图。只操作正式入口，使用隔离副本里的对话、任务和设置。
async function flowPreview() {
  page = await newPage({width:1110, height:766});
  await openApp();
  await page.click('.nav[data-view=settings]');
  await page.click('.set-group[data-group=voice]');
  await page.click('.set-tab[data-tab=voice-chat]');
  await page.waitForSelector('#v-chat-voice option[value=sometimes]');
  await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === '/api/voice/settings' && r.ok()),
    page.select('#v-chat-voice','sometimes'),
  ]);
  await page.click('.nav[data-view=chat]');
  await page.locator('#letter-new').setTimeout(8000).click();
  await page.waitForSelector('#messages .msg', {hidden:true});
  await send('周报已经写好了。');
  await page.click('#panel-close');
  await page.waitForSelector('body.mode-her[data-view=chat]');
  const display = async tab => {
    if (!await page.$('body[data-view=settings]')) await page.click('.nav[data-view=settings]');
    await page.locator('.set-group[data-group=look]').click();
    await page.locator(`.set-tab[data-tab="${tab}"]`).click();
  };
  const period = async key => {
    await display('appearance');
    await page.locator(`.theme-opt:has(input[name=ui-theme][value="${key}"])`).click();
    if (key !== 'auto') assert.equal(await page.$eval('html', e => e.dataset.p), key);
  };
  const dock = async left => {
    if (await page.$eval('body', b => b.classList.contains('letter-left')) !== left) {
      await page.click('#dock-side');
      await page.waitForFunction(l => document.body.classList.contains('letter-left') === l &&
        !document.getAnimations().some(a => a.id === 'cross'), {}, left);
    }
    await page.mouse.move(555, 36);
  };
  await period('night');
  for (const motion of ['dew','gravity','dawn']) {
    await display('room-display');
    await page.locator(`.theme-opt:has(input[name=ui-motion][value="${motion}"])`).click();
    await page.click('#panel-close');
    await page.waitForSelector('body.mode-her[data-view=chat]');
    await page.mouse.move(555, 720);
    await page.waitForFunction(key => {
      const form = document.querySelector('#composer');
      return form.parentElement.dataset.motion === key && !form.inert && +getComputedStyle(form).opacity === 1;
    }, {timeout:3000}, motion);
  }
  await page.type('#input', '周报的标题用哪一个？');
  await page.mouse.move(555, 36);
  await check('房间-输入', '流光');
  assert.ok(await page.evaluate(() => document.querySelector('#stage-sub').getBoundingClientRect().bottom <=
    document.querySelector('#composer').getBoundingClientRect().top), '房间字幕被输入框遮挡');
  await page.click('#open-letter');
  await dock(true);
  assert.equal(await page.$eval('#input', e => e.value), '周报的标题用哪一个？');
  await page.keyboard.press('Enter');
  await page.waitForSelector('#stop[hidden]');
  await page.waitForFunction(() => document.querySelector('#messages .msg.assistant:last-child .answer')?.textContent.includes('周报的标题'), {timeout:15000});
  await check('对话', '流光');
  for (const [view, key, left, label] of [['settings','morning',false,'设置'],['tasks','day',true,'她的事'],['room','noon',false,'她自己']]) {
    await period(key);
    if (view !== 'settings') await page.click(`.nav[data-view="${view}"]`);
    await dock(left);
    if (view === 'settings') {
      await page.click('.set-group[data-group=models]');
      await page.locator('.set-tab[data-tab=model]').click();
    }
    if (view === 'tasks') await page.locator('#task-history summary').setTimeout(8000).click();
    await page.waitForSelector(`body[data-view=${view}] #view-${view}.active`, {visible:true});
    await check(label, '流光');
  }
  await period('auto');
  await dock(true);
  await page.close();
}
await setup();
for (const [label, vp] of [["桌面", { width: 1280, height: 800 }], ["小窗口", { width: 900, height: 700 }], ["手机", { width: 390, height: 844 }]]) {
  page = await newPage(vp);
  await openApp();
  await sleep(800);
  await page.click("#panel-close").catch(() => {});
  await check("房间", label);
  for (const v of ["chat", "tasks", "room", "memory"]) {
    await page.click(`.nav[data-view="${v}"]`);
    await check({ chat: "对话", tasks: "她在做的事", room:"她自己", memory: "她记得的" }[v], label);
    if (v === 'memory') { await page.click('#sky-close'); await check('记忆列表', label); }
    if (v !== "chat") continue;
    // 往上滚到长回答那里看一眼；再开一个新对话（空白页）；再打开前一段（工具调用、分步任务）
    await page.evaluate(() => { const m = document.querySelector("#messages"); m.scrollTop = Math.max(0, m.scrollHeight - m.clientHeight * 2); });
    await check("对话-往上翻", label);
    await page.locator(vp.width <= 760 ? '#new-chat' : '#letter-new').setTimeout(8000).click();
    await check("对话-新对话", label);
    const openHistory = async (title, answer) => {
      await page.click(vp.width <= 760 ? "#mobile-history-toggle" : "#history-toggle");
      const selector = `.history-item .h-open[title*="${title}"]:enabled`;
      // 展开历史会异步重建列表；定位器在点击前重新检查目标仍挂在页面上。
      await page.locator(selector).setTimeout(8000).click();
      await page.waitForFunction(s => !document.body.classList.contains("history-open") &&
        document.querySelector("#messages").textContent.includes(s), {timeout:8000}, answer);
    };
    await openHistory("你好远黛", "分步任务完成");
    await check("对话-工具和分步", label);
    // 回到有长回答和出错的那段（下一种窗口宽度也从这段开始看）
    await openHistory("长回答", "模拟出错一次看看");
    await page.reload({ waitUntil: "networkidle0" });
    await sleep(600);
    await page.waitForSelector('#messages', {visible:true});
  }
  await page.click('.nav[data-view="settings"]');
  for (const g of await page.$$eval(".set-group", (xs) => xs.map((x) => [x.dataset.group, x.textContent.trim()]))) {
    await page.locator(`.set-group[data-group="${g[0]}"]`).click();
    const tabs = await page.$$eval('.set-tab:not([hidden])', items => items.map(b => [b.dataset.tab, b.textContent.trim()]));
    for (const [i, [tab, title]] of tabs.entries()) {
      if (tabs.length > 1) await page.locator(`.set-tab[data-tab="${tab}"]`).setTimeout(5000).click();
      await page.waitForSelector(`.set-pane.active[data-pane="${tab}"]`, {visible:true, timeout:5000});
      await page.mouse.move(vp.width / 2, 30);
      await check(i ? `设置-${g[1]}-${title}` : `设置-${g[1]}`, label);
    }
  }
  await transitionCheck(label);
  await page.close();
}
await flowPreview();
await browser.close();

// ---------------------------------------------------------------- 报告
const order = { "错": 0, "提醒": 1, "信息": 2 };
report.sort((a, b) => order[a.level] - order[b.level] || a.rule.localeCompare(b.rule) || a.page.localeCompare(b.page));
const lines = ["# 界面体检报告", "", `时间：${new Date().toLocaleString("zh-CN")}`, ""];
for (const lvl of ["错", "提醒"]) {
  const items = report.filter((r) => r.level === lvl);
  lines.push(`## ${lvl}（${items.length}）`, "");
  for (const r of items) lines.push(`- **${r.rule}** · ${r.size} · ${r.page} · \`${r.where}\` ${r.detail}`);
  lines.push("");
}
lines.push("## 统计", "");
for (const r of report.filter((r) => r.level === "信息" && r.rule === "字号")) lines.push(`- ${r.size} · ${r.page}：${r.detail}`);
fs.writeFileSync(path.join(OUT, "report.md"), lines.join("\n"), "utf-8");
fs.writeFileSync(path.join(OUT, "report.json"), JSON.stringify(report, null, 1), "utf-8");
const errs = report.filter((r) => r.level === "错").length, warns = report.filter((r) => r.level === "提醒").length;
console.log(`体检完成：错 ${errs}，提醒 ${warns}。报告：${path.join(OUT, "report.md")}`);
process.exit(errs ? 1 : 0);
