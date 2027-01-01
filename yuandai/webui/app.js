"use strict";

// ================================================================ 小工具
const $ = (sel) => document.querySelector(sel);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
};

async function api(path, body, method, timeoutMs) {
  const ac = timeoutMs ? new AbortController() : null;
  const timer = ac ? setTimeout(() => ac.abort(), timeoutMs) : null;
  try {
    const extra = ac ? { signal: ac.signal } : {};
    // 显式请求既可传方法名，也可传带请求头的配置（拨号 GET）；超时仍由这里控制。
    const request = typeof method === "string" ? { method } : method;
    const opts = request ? { ...request, ...extra } : body === undefined ? { ...extra } : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), ...extra,
    };
    const r = await fetch(path, opts);
    let data = {};
    try { data = await r.json(); } catch (_) { /* 非 JSON */ }
    if (!r.ok) {
      const err = new Error(typeof data.detail === "string" ? data.detail : (data.detail ? JSON.stringify(data.detail) : `请求失败（${r.status}）`));
      err.status = r.status;
      err.catalogRejected = r.status === 400 && r.headers.get("X-Catalog-Result") === "rejected";
      throw err;
    }
    return data;
  } catch (e) {
    if (e && e.name === "AbortError") {
      const err = new Error(`请求超时（${Math.round(timeoutMs / 1000)} 秒），可在“设置 → 账号 → 网络”检查连接。`);
      err.unknown = true;
      throw err;
    }
    if (e && typeof e === "object" && typeof e.status !== "number") e.unknown = true;
    throw e;
  } finally { if (timer) clearTimeout(timer); }
}

// ---------- 网页出错自动记下（发到远黛的程序出错记录，开发者在云端看得到，不用他截图报） ----------
let problemsSent = 0;
function reportProblem(where, message, stack) {
  if (problemsSent >= 30) return;          // 一页最多报 30 条，坏在循环里也不刷屏
  problemsSent += 1;
  try {
    fetch("/api/problem", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ where: String(where || ""), message: String(message || ""), stack: String(stack || "") }),
    }).catch(() => {});
  } catch (_) { /* 报错本身失败就算了 */ }
}
window.addEventListener("error", (e) => {
  reportProblem(`脚本 ${(e.filename || "").split("/").pop()}:${e.lineno || 0}`, e.message, e.error && e.error.stack);
});
window.addEventListener("unhandledrejection", (e) => {
  const r = e.reason || {};
  reportProblem("脚本（没接住的出错）", r.message || String(r), r.stack);
});

// 她回答时改的设置：已经存好，这一轮说完就换上（服务端 apply_settings 返回 applied=false）
const AFTER_TURN = "当前回复结束后生效";
const laterNote = (r) => (r && r.applied === false ? `（${AFTER_TURN}）` : "");

let toastTimer;
function toast(text, isErr = false) { toastShow(text, isErr, isErr); }
// 写给他的说明和拦一下的话（“先选一个模型吧”“手上有别的事”）：红着显示，但不算程序出错、不上报——
// 12-07 每日体检把这类提示框算成“新的程序出错”，天天误报（详见 docs/decisions/0003）
function hintToast(text) { toastShow(text, true, false); }
function toastShow(text, isErr, report) {
  if (report) reportProblem("提示框", text, new Error().stack);
  const t = $("#toast");
  t.textContent = text;
  t.className = "toast" + (isErr ? " err" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, isErr ? 6000 : 2800);
}

// ---------- Markdown：escapeHtml / inlineMd / renderMarkdown / cleanDraft 在 markdown.js（先于本文件加载）
// 只在表格实际超出容器时提示横向滚动；容器变宽或切回对话时重新测量。
let tableHintFrame = 0;
function scheduleTableScrollHints() {
  if (tableHintFrame) return;
  tableHintFrame = requestAnimationFrame(() => {
    tableHintFrame = 0;
    document.querySelectorAll('.answer .table-frame').forEach((frame) => {
      const table = frame.querySelector('.table-wrap'), hint = frame.querySelector('.table-scroll-hint');
      if (!table || !hint || !table.clientWidth) return;
      const overflow = table.scrollWidth > table.clientWidth + 1;
      hint.hidden = !overflow;
      table.setAttribute('aria-label', overflow ? '表格，可使用方向键横向滚动' : '表格');
    });
  });
}
window.addEventListener('resize', scheduleTableScrollHints);
if (window.ResizeObserver) new ResizeObserver(scheduleTableScrollHints).observe($('.views'));
if (document.fonts && document.fonts.ready) {
  document.fonts.ready.then(scheduleTableScrollHints);
  document.fonts.addEventListener('loadingdone', scheduleTableScrollHints);
}

// 回答里的路径、文件卡片：点一下打开，小按钮在文件夹里显示（12-07 他：给个路径还得自己复制去找）；代码块的“复制”
async function openPath(path, reveal) {
  try {
    const r = await api("/api/open-path", { path, reveal: !!reveal });
    if (r.why) toast(r.why);
  } catch (e) {
    toast(e.message, true);
  }
}
document.addEventListener("click", (e) => {
  const link = e.target.closest && e.target.closest(".path-link, .path-reveal, .file-open, .file-reveal");
  if (link && link.dataset.path) {
    e.preventDefault();
    openPath(link.dataset.path, link.matches(".path-reveal, .file-reveal"));
    return;
  }
  const wrap = e.target.closest && e.target.closest(".code-wrap");
  if (wrap) {
    e.preventDefault();
    e.stopPropagation();
    const block = wrap.closest(".code-block");
    const enabled = block.classList.toggle("wrap-code");
    wrap.setAttribute("aria-pressed", String(enabled));
    return;
  }
  const copy = e.target.closest && e.target.closest(".code-copy");
  if (copy) {
    e.preventDefault();                          // 在折起来的代码块标题上：只复制，不展开
    e.stopPropagation();
    const code = copy.closest(".code-block").querySelector("pre code");
    const done = () => { copy.textContent = "已复制"; setTimeout(() => { copy.textContent = "复制"; }, 1500); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(code.textContent).then(done, () => toast("复制没成功，可以点开后手动选中复制", true));
    else toast("这个窗口不让直接复制，可以点开后手动选中复制", true);
  }
});

// 她这一句做出来的文件：回答下面一张张卡片，点名字打开，旁边“在文件夹里显示”
const FILE_KIND = { html: "网页", htm: "网页", docx: "Word", xlsx: "Excel", pptx: "PPT", pdf: "PDF", md: "文档", txt: "文本",
  py: "Python", js: "脚本", css: "样式", json: "数据", csv: "表格", png: "图片", jpg: "图片", jpeg: "图片", svg: "图片", mp3: "音频", wav: "音频", mp4: "视频" };
function fileSize(n) {
  return n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : n >= 1024 ? Math.round(n / 1024) + " KB" : n + " 字节";
}
// 以前那几句（对话记录里只记了路径）：名字、文件夹从路径里拆
function cardOf(path) {
  const cut = Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/"));
  const name = path.slice(cut + 1);
  const dot = name.lastIndexOf(".");
  return { path, name, folder: path.slice(0, Math.max(cut, 0)), ext: dot > 0 ? name.slice(dot + 1).toLowerCase() : "" };
}
function fileCards(files) {
  const box = el("div", "file-cards");
  for (const f of files) {
    const card = el("div", "file-card");
    const open = el("a", "file-open");
    open.href = "#"; open.dataset.path = f.path; open.title = "打开：" + f.path;
    open.append(el("span", "file-kind", FILE_KIND[f.ext] || (f.ext || "文件").toUpperCase()), el("span", "file-name", f.name));
    const meta = el("div", "file-meta", (f.size !== undefined ? fileSize(f.size) + " · " : "") + f.folder);
    meta.title = f.folder;
    const reveal = el("button", "ghost small file-reveal", "在文件夹里显示");
    reveal.type = "button"; reveal.dataset.path = f.path;
    const main = el("div", "file-main");
    main.append(open, meta);
    card.append(main, reveal);
    box.append(card);
  }
  return box;
}

// ================================================================ 视图切换
// 设置页两层分栏：上面一排是大类（模型与花费、声音……），下面是这一类里的几页；一次只看一页，不用长长地往下翻。
// 记住上次看的是哪一页
const SET_TAB_KEY = "yuandai-settings-tab";
const TAB_LOADERS = { perm: () => loadWorkspace(), paint: () => loadPaint(), ext: () => loadCatalog(), skills: () => { loadExtensions(true); loadPlatforms(); }, health: () => { loadHealth(); loadRepairs(); }, evals: () => loadEvals(), brain: () => loadBrain(), network: () => loadNetwork(), groups: () => loadGroups(), 'model-usage': () => loadModelUsage() };
const lastTabOf = {};
function showSettingsTab(tab) {
  const tabs = [...document.querySelectorAll(".set-tab")];
  if (!tabs.some((b) => b.dataset.tab === tab)) tab = "model";
  const group = tabs.find((b) => b.dataset.tab === tab).dataset.group;
  lastTabOf[group] = tab; // 点击、搜索、跨页跳转和恢复使用同一份记录。
  document.querySelectorAll(".set-group").forEach((b) => {
    b.classList.toggle("active", b.dataset.group === group); b.setAttribute("aria-selected", b.dataset.group === group);
  });
  const inGroup = tabs.filter((b) => b.dataset.group === group);
  tabs.forEach((b) => {
    b.hidden = b.dataset.group !== group;
    b.classList.toggle("active", b.dataset.tab === tab); b.setAttribute("aria-selected", b.dataset.tab === tab);
  });
  $("#set-tabs").hidden = inGroup.length < 2;   // 这一类只有一页：不用第二排
  document.querySelectorAll(".set-pane").forEach((p) => p.classList.toggle("active", p.dataset.pane === tab));
  $("#voice-notices").hidden = group !== "voice";
  try { localStorage.setItem(SET_TAB_KEY, tab); } catch (_) { /* 无痕模式等存不了就算了 */ }
  $("#view-settings").scrollTop = 0;
  if (TAB_LOADERS[tab]) TAB_LOADERS[tab]();
  if (tab === "appearance" || tab === "room-display") fillAppearance();
  if (tab === "model") showModelSummary();
  placeSetTabPill();
  placeSetGroupPill();
  // 切换或恢复设置页时，窄窗口里的选中项必须在滚动区域内完整可见。
  for (const [selector, item] of [["#set-groups", ".set-group.active"], ["#set-tabs", ".set-tab.active"]]) {
    const bar = $(selector), active = bar.querySelector(item);
    if (!active || bar.hidden) continue;
    const b = bar.getBoundingClientRect(), a = active.getBoundingClientRect();
    if (a.left < b.left) bar.scrollLeft -= b.left - a.left + 4;
    else if (a.right > b.right) bar.scrollLeft += a.right - b.right + 4;
  }
}
document.querySelectorAll(".set-tab").forEach((b) => b.addEventListener("click", () => showSettingsTab(b.dataset.tab)));
// 点大类：打开这一类上次看的那页（没看过就第一页）
document.querySelectorAll(".set-group").forEach((g) => g.addEventListener("click", () => {
  const first = document.querySelector(`.set-tab[data-group="${g.dataset.group}"]`);
  showSettingsTab(lastTabOf[g.dataset.group] || first.dataset.tab);
}));
$("#version-link").addEventListener("click", () => {
  $("#update-card").scrollIntoView({block:"center"});
  $("#update-check").focus({preventScroll:true});
});
$("#camera-to-hello").addEventListener("click", () => {
  showSettingsTab("perm");
  $("#hello-heading").focus({ preventScroll: true });
  $("#hello-card").scrollIntoView({ block: "center", behavior: "auto" });
});

function showView(name, tab) {
  cancelClosing();
  if (name === "ext") { name = "settings"; tab = "skills"; }           // 以前的“Skills / MCP”页现在在 设置 → 能力
  if (name === "evals" || name === "improve") { tab = "evals"; name = "settings"; }   // 以前的“自我改进”页：现在她自己做，看结果在能力评估
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
  document.querySelectorAll(".nav").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  if (name !== "memory" && document.body.dataset.view === "memory") { closeMemoryUsage(); skyOpen(false); }
  if (name !== "tasks" && document.body.dataset.view === "tasks") {
    document.querySelectorAll("#view-tasks details.turn-evidence[open]").forEach(fold => { fold.open = false; });
  }
  document.body.dataset.view = name;
  $("#flow-head h1").textContent = $(`.nav[data-view="${name}"] span`)?.textContent || "";
  const slot = name === "tasks" ? $("#decision-slot") : document.body;
  if ($("#needs-card").parentElement !== slot) slot.append($("#needs-card"));
  if (name === "memory") { loadMemories(); loadMeaning(); }
  if (name === "tasks") { loadTasks(); loadMoney(); }
  if (name === "room") { renderRoomSheet(); loadSelfLearning(); }
  if (name === "settings") {
    let saved = null;
    try { saved = localStorage.getItem(SET_TAB_KEY); } catch (_) { /* 存不了 */ }
    showSettingsTab(tab || (state && !state.configured ? "model" : saved) || "model");
    loadVoice(); loadPI(); loadAvatar(); loadEyes();
  }
  if (name === "chat" && !atHome()) resumeReading();
  if (name !== "chat") showHistory(false);
}
// 再点已选页收起玻璃；星图退出时回到来处。
document.querySelectorAll(".nav").forEach((b) => b.addEventListener("click", () => {
  if (voice.on) return;
  if (!atHome() && b.dataset.view === document.body.dataset.view && !closingTimer) return closePanel();
  cancelClosing();
  if (b.dataset.view === "memory") {
    seaReturn = {view:document.body.dataset.view, mode, tab:$(".set-tab.active")?.dataset.tab};
    skyOpen(true);
  }
  showView(b.dataset.view);
  if (b.dataset.view === "chat") setMode("chat");
}));
// 关面板：正文淡出，玻璃收回功能栏；中途选页取消收起。
let closingTimer = 0;
function cancelClosing() {
  if (!closingTimer) return;
  clearTimeout(closingTimer);
  closingTimer = 0;
  document.body.classList.remove("panel-closing");
}
function closePanel() {
  if (document.body.dataset.view === "memory" && skyRoot.dataset.open === "1") return leaveSea();
  if (document.body.dataset.view === "chat" && document.body.classList.contains("mode-her")) return;
  const done = () => { closingTimer = 0; document.body.classList.remove("panel-closing"); showView("chat"); setMode("her"); };
  if (closingTimer) return;
  if (document.documentElement.classList.contains("calm") || matchMedia("(prefers-reduced-motion: reduce)").matches) return done();
  document.body.classList.add("panel-closing");
  closingTimer = setTimeout(done, 350);
}
$("#panel-close").addEventListener("click", closePanel);
// 12-04 他说：点屏幕空白的地方，对话（信笺）应该自己收回去。空白 = 后面的房间（#stage）；
// 在信笺里按下、拖到外面松开（选字）不算——那种 click 不会落在 #stage 上，pointerdown 也要在房间里
// 12-04 他说点线上面那行字打开对话时，对话闪一下就没了：那行字（#stage-sub）也在 #stage 里，
// 点它先打开对话、同一下点击冒泡到这里又收回去。现在按下时对话本来就开着、点的也不是那行字，才算“点空白”
let stageDown = false;
const SHEETS = ["tasks", "memory", "settings", "room"];
$("#stage").addEventListener("pointerdown", (e) => {
  const sheet = SHEETS.includes(document.body.dataset.view);      // 界面 F / G：她在做的事、她记得的、设置也是房间一边的一张，点房间同样收回
  stageDown = e.button === 0 && (mode === "chat" || sheet) && !(e.target.closest && e.target.closest("#stage-sub"));
});
$("#stage").addEventListener("click", (e) => {
  const was = stageDown; stageDown = false;
  const sheet = SHEETS.includes(document.body.dataset.view);
  if (!was || e.button !== 0 || !(sheet || (mode === "chat" && document.body.dataset.view === "chat"))) return;
  if (!$("#switch-panel").hidden || document.querySelector("dialog[open]")) return;
  if (document.body.classList.contains("history-open")) showHistory(false);
  closePanel();
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || e.defaultPrevented || voice.on || e.isComposing) return;
  if (document.body.dataset.view === "memory" && skyRoot.dataset.open === "1") return;
  if (!$("#switch-panel").hidden || document.querySelector("dialog[open]")) return;   // 先关掉弹出来的那个
  const t = e.target;
  if (t && t.id !== "input" && (t.tagName === "TEXTAREA" || t.tagName === "INPUT" || t.tagName === "SELECT")) return;
  if (document.body.dataset.view === "chat" && document.body.classList.contains("mode-her")) return;
  if (document.body.classList.contains("history-open")) { showHistory(false); return; }   // 先收起“以前的对话”
  closePanel();
}, true);
$("#model-status").addEventListener("click", () => showView("settings", "model"));

// ================================================================ 状态 & 设置
let state = null;
let modelSwitchPending = false, modelSwitchUncertain = false, modelSwitchRevision = 0;
let brainNow = null;       // 后端说的“现在”：{model, name, status, write}
function brainLabel() { return brainNow?.name || brainNow?.model || ""; }
let selectedProvider = null;

function providerById(id) { return state.providers.find((p) => p.id === id); }

function updateSidebar() {
  const s = state.settings;
  $("#model-name").textContent = state.configured ? (s.model === "yuandai-brain" ? brainLabel() || "本地模型" : s.model) : "选择模型";
  refreshCostLine();
  $("#model-dot").classList.toggle("ok", state.configured);
  updateSwitcher();
  if (!$("#model-summary").hidden) fillModelSummary();
}

function fillModelSummary() {
  const s = state.settings;
  $("#edit-service span").textContent = providerName(s.provider) + " ﹀";
  $("#select-model span").textContent = (state.group?.name || (s.model === "yuandai-brain" ? brainLabel() || "本地模型" : s.model)) + " ﹀";
  $("#brain-summary").textContent = brainLabel() || "查看设置 ↗";
  $("#speech-summary").textContent = voiceInfo?.tts_now || "查看设置 ↗";
}
function showModelSummary(edit = false) {
  const overview = !!state?.configured && !edit && !modelSettingsDirty() && !modelSettingsPending && !modelSettingsUncertain;
  $("#model-summary").hidden = !overview;
  $("#model-back").hidden = overview || !state?.configured || modelSettingsUncertain;
  $("#view-settings").scrollTop = 0;
  if (overview) {
    fillModelSummary();
    $("#probe-result").textContent = "";
    loadRouteLog();
  }
}
$("#edit-service").onclick = () => {
  showModelSummary(true);
  placeSetTabPill();
  $("#model-back").focus({preventScroll:true});
};
$("#model-back").onclick = () => {
  if (modelSettingsDirty()) return hintToast("请先保存修改，或切换服务并确认放弃修改。");
  showModelSummary();
};
$("#select-model").onclick = e => { e.stopPropagation(); openSwitcher(); };
$("#probe-service").onclick = async e => {
  if (selectedProvider !== state.settings.provider || modelSettingsDirty() || $("#f-model").value !== state.settings.model) {
    showModelSummary(true); return hintToast("请核对要测试的连接信息。");
  }
  const button = e.currentTarget;
  button.disabled = true;
  $("#probe-result").textContent = "正在测试…";
  try { await testConnection(); $("#probe-result").textContent = $("#test-result").textContent; }
  finally { button.disabled = false; }
};
document.querySelectorAll("[data-settings]").forEach(button => button.onclick = () => showSettingsTab(button.dataset.settings));

let runningLocal = {};   // 查找本机程序的结果：id → 模型数
let quietScanned = false;
// 打开设置时悄悄找一次：本机程序和 magpie 开着的话，直接标出来（连不上的本机端口马上就返回，不慢）
async function quietScan() {
  quietScanned = true;
  try {
    const r = await api("/api/local/scan", {});
    runningLocal = Object.fromEntries(r.found.map((f) => [f.id, f.models]));
    renderProviders();
  } catch (_) { /* 找不到就算了 */ }
}

function hostOf(url) { try { return new URL(url).host; } catch (_) { return url; } }

function renderProviders() {
  const boxes = { cloud: $("#providers-cloud"), local: $("#providers-local"), custom: $("#providers-custom") };
  Object.values(boxes).forEach((b) => { b.innerHTML = ""; });
  // 填过 Key 的排前面（常用的一眼就看到）；其余保持原来的顺序
  const ready = (p) => (p.group === "local" || p.gateway ? p.id in runningLocal : !!p.key_saved);
  if (!quietScanned) quietScan();
  const list = state.providers.map((p, i) => [p, i]).sort((a, b) => (ready(b[0]) - ready(a[0])) || (a[1] - b[1])).map((x) => x[0]);
  for (const p of list) {
    const b = el("button", "provider" + (p.id === selectedProvider ? " active" : "") + (p.id === "custom" ? " add" : ""));
    b.type = "button";
    b.dataset.id = p.id;
    let sub;
    if (p.id === "custom") sub = "任何 OpenAI 兼容地址";
    else if (p.group === "local") sub = p.id in runningLocal ? `正在运行 · ${runningLocal[p.id]} 个模型` : "不需要 Key";
    else if (p.gateway) sub = p.id in runningLocal ? `正在运行 · ${runningLocal[p.id]} 个模型（各家的 API 都在里面）` : "没打开（或没装）";
    else if (p.user) sub = hostOf(p.base_url) + (p.key_saved ? " · 已保存 Key" : "");
    else sub = p.key_saved ? `已保存 Key ${p.key_masked}` : "需要 Key";
    if (ready(p)) b.append(el("span", "dot"));
    b.append(el("b", "", p.id === "custom" ? "＋ 添加自定义接口" : p.name.replace("（本机）", "")));
    if (p.id in runningLocal) b.append(el("small", "saved", `${runningLocal[p.id]} 个模型`));
    b.title = sub;
    b.addEventListener("click", () => selectProvider(p.id, true));
    boxes[p.group].append(b);
  }
  const locals = state.providers.filter((p) => p.group === "local");
  const running = locals.filter((p) => p.id in runningLocal).length;
  $("#local-count").textContent = running ? `${running} 个正在运行` : `支持 ${locals.length} 个程序`;
  const sel = providerById(selectedProvider);
  if ((sel && sel.group === "local") || running) $("#local-fold").open = true;
}

$("#scan-local").addEventListener("click", async () => {
  const out = $("#scan-result");
  out.textContent = "正在查找…"; out.className = "hint";
  $("#scan-local").disabled = true;
  try {
    const r = await api("/api/local/scan", {});
    runningLocal = Object.fromEntries(r.found.map((f) => [f.id, f.models]));
    out.textContent = r.found.length
      ? `检测到 ${r.found.map((f) => f.name.replace("（本机）", "")).join("、")}。`
      : "没有找到正在运行的本机模型程序。请先打开程序并加载模型，或用“添加自定义接口”填入地址。";
    renderProviders();
  } catch (e) {
    out.textContent = e.message; out.className = "hint err";
  } finally {
    $("#scan-local").disabled = false;
  }
});

let modelListRequest = 0, modelTestRequest = 0, modelNameRevision = 0;
let modelProviderBaseline = null, modelSharedBaseline = null, modelSettingsPending = false;
let modelSettingsUncertain = false, modelSettingsChecked = false, modelSettingsOperation = "", modelSettingsPreviousProviders = new Set();
function modelProviderForm() {
  return { provider: selectedProvider, name: $("#f-name").value, base: $("#f-base-url").value,
    model: $("#f-model").value, key: $("#f-api-key").value };
}
function modelSharedForm() {
  return Object.fromEntries(["f-temperature", "f-reasoning-intensity", "p-shell", "p-skill-scripts", "p-verify", "p-stall", "p-evolve", "p-read-out", "p-write-out"]
    .map((id) => { const e = $("#" + id); return [id, e.type === "checkbox" ? e.checked : e.value]; }));
}
function modelProviderDirty() { return modelProviderBaseline !== null && JSON.stringify(modelProviderForm()) !== modelProviderBaseline; }
function modelSharedDirty() { return modelSharedBaseline !== null && JSON.stringify(modelSharedForm()) !== modelSharedBaseline; }
function modelSettingsDirty() { return modelProviderDirty() || modelSharedDirty(); }
function invalidateModelTest() {
  modelTestRequest++;
  $("#test-btn").disabled = false;
  setTest("", "");
}
function invalidateModelList() {
  modelListRequest++;
  $("#fetch-models").disabled = false;
  settingsModels = [];
  $("#settings-models").hidden = true;
  $("#models-hint").textContent = "";
  $("#models-hint").className = "hint";
}
for (const id of ["f-base-url", "f-api-key"]) $("#" + id).addEventListener("input", () => {
  invalidateModelList(); invalidateModelTest();
  if (id === "f-base-url") refreshReasoningIntensityStatus();
});
$("#f-name").addEventListener("input", invalidateModelTest);
$("#f-model").addEventListener("input", () => {
  modelNameRevision++; invalidateModelTest(); refreshReasoningIntensityStatus();
});

function renderReasoningIntensityStatus(status) {
  const intensity = status || {};
  const supported = (intensity.supported || []).map((x) => ({quick: "快速", standard: "标准", deep: "深度"}[x] || x));
  $("#reasoning-intensity-status").textContent = intensity.capability
    ? (intensity.fallback ? `${intensity.reason}；支持：${supported.join("、")}` : `当前生效：${({quick: "快速", standard: "标准", deep: "深度"}[intensity.effective] || intensity.effective)}；支持：${supported.join("、")}`)
    : intensity.reason || "未读取当前模型能力";
}

function refreshReasoningIntensityStatus() {
  const current = $("#f-base-url").value.trim().replace(/\/+$/, "");
  const model = $("#f-model").value.trim();
  const saved = state.settings || {};
  const savedBase = String(saved.base_url || "").trim().replace(/\/+$/, "");
  if (current !== savedBase || model !== String(saved.model || "").trim()) {
    $("#reasoning-intensity-status").textContent = "";
    return;
  }
  renderReasoningIntensityStatus(saved.reasoning_intensity_status);
}

function selectProvider(id, userClicked) {
  if (userClicked && id === selectedProvider) return;
  if (userClicked && modelProviderDirty() && !confirm("切换模型服务会丢弃当前服务尚未保存的连接信息。确定切换吗？")) return;
  invalidateModelList(); invalidateModelTest(); modelNameRevision++;
  selectedProvider = id;
  const p = providerById(id);
  renderProviders();
  const sameAsSaved = id === state.settings.provider;
  // 换到以前用过的服务：带出上次在它上面用的模型，而不是清空
  const last = (state.recent || []).find((r) => r.provider === id);
  $("#f-base-url").value = sameAsSaved ? state.settings.base_url : (p.base_url || (last ? last.base_url : ""));
  // 自定义接口：可以起名字；已添加的可以删除
  $("#name-field").hidden = p.group !== "custom";
  $("#f-name").value = p.user ? p.name : "";
  $("#delete-provider").hidden = !p.user;
  $("#f-model").value = sameAsSaved ? state.settings.model : (last ? last.model : p.default_model);
  $("#f-api-key").value = "";
  settingsModels = [];
  $("#settings-models").hidden = true;
  $("#settings-model-search").value = "";
  $("#models-hint").textContent = ""; $("#models-hint").className = "hint";
  setTest("", "");
  const link = $("#key-link");
  link.hidden = !p.key_url;
  if (p.key_url) link.href = p.key_url;
  const usage = $("#usage-link");
  usage.hidden = !(p.usage_url && p.key_saved);       // 填了 Key 才有账单可看
  if (p.usage_url) usage.href = p.usage_url;
  const keyHint = $("#key-hint");
  if (p.key_saved) {
    $("#f-api-key").placeholder = `已保存 ${p.key_masked}，留空表示不修改`;
    keyHint.textContent = "Key 存在本机；登录云端账号后同步到你的账号。";
  } else if (p.needs_key) {
    $("#f-api-key").placeholder = "把 Key 粘贴到这里";
    keyHint.textContent = "Key 存在本机；登录云端账号后同步到你的账号。";
  } else if (p.gateway) {
    $("#f-api-key").placeholder = "不用填（只有在 magpie 里设了网关 Key 才填）";
    keyHint.textContent = p.id in runningLocal ? "Key 和额度由 magpie 管理，这里只选模型。"
      : "请先打开 magpie（它管着你加的那些 API）。各家的 Key 都在 magpie 里填，这里不用。";
  } else {
    $("#f-api-key").placeholder = "服务不要求 Key 时留空";
    keyHint.textContent = p.group === "local" ? `请先在电脑上打开 ${p.name.replace("（本机）", "")} 并加载一个模型。` : "";
  }
  refreshReasoningIntensityStatus();
  modelProviderBaseline = JSON.stringify(modelProviderForm());
  if (userClicked && (p.key_saved || !p.needs_key) && $("#f-base-url").value) fetchModels(true);
}

function fillSettings(force = false) {
  if (!force && (modelSettingsPending || modelSettingsUncertain || modelSettingsDirty())) return;
  const s = state.settings;
  $("#f-temperature").value = s.temperature;
  $("#temp-value").textContent = s.temperature;
  $("#f-reasoning-intensity").value = s.reasoning_intensity || "standard";
  $("#p-shell").checked = s.permissions.allow_shell;
  $("#p-skill-scripts").checked = !!s.permissions.allow_skill_scripts;
  $("#p-verify").checked = s.verify !== false;
  $("#p-stall").value = s.stall_minutes || 10;
  $("#p-evolve").value = s.evolve_rate || "fast";
  $("#p-read-out").checked = s.permissions.allow_read_outside_root;
  $("#p-write-out").checked = s.permissions.allow_write_outside_root;
  selectProvider(s.provider, false);
  modelSharedBaseline = JSON.stringify(modelSharedForm());
}

async function loadState() {
  const revision = modelSwitchRevision;
  const incoming = await api("/api/state");
  if (revision !== modelSwitchRevision || modelSwitchPending || modelSwitchUncertain || modelSettingsPending || modelSettingsUncertain) return state;
  state = incoming;
  applyBrainNow(state.brain);
  if (state.busy) setTimeout(watchBusy, 0);
  if (state.notice) {                    // 刚从备份找回了设置 / 聊天（切 git 分支把 data 清空了）：多显示一会儿
    toast(state.notice);
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { $("#toast").hidden = true; }, 15000);
  }
  updateSidebar();
  fillSettings();
  $("#welcome").hidden = state.configured;
  return state;
}

function probeBody() {
  return {
    provider: selectedProvider,
    name: $("#f-name").value.trim(),
    base_url: $("#f-base-url").value.trim(),
    model: $("#f-model").value.trim(),
    api_key: $("#f-api-key").value.trim(),
  };
}

async function fetchModels(quiet) {
  const hint = $("#models-hint");
  const body = probeBody(), request = ++modelListRequest, modelRevision = modelNameRevision;
  if (!body.base_url) { hint.textContent = "请先填写接口地址"; hint.className = "hint err"; return; }
  hint.textContent = "正在获取模型列表…"; hint.className = "hint";
  $("#fetch-models").disabled = true;
  try {
    const r = await api("/api/models", body);
    if (request !== modelListRequest) return;
    if (!r.ok) { hint.textContent = quiet ? "没能自动获取模型列表，可以直接输入模型名。" : r.error; hint.className = quiet ? "hint" : "hint err"; return; }
    settingsModels = normalizeModels(r.models);
    r.models = settingsModels;
    const chat = r.models.filter((m) => m.kind === "chat");
    const nFree = chat.filter((m) => m.free === "free" || m.free === "tier").length;
    hint.textContent = r.models.length
      ? `找到 ${chat.length} 个能聊天的模型${nFree ? `，其中 ${nFree} 个免费` : ""}${r.models.length > chat.length ? `（另有 ${r.models.length - chat.length} 个画图、向量等放在最下面）` : ""}，点一个即可选中。`
      : "这个服务没有返回模型列表，请直接输入模型名。";
    if (modelRevision === modelNameRevision && !$("#f-model").value) { const first = r.models.find((m) => m.kind === "chat"); if (first) $("#f-model").value = first.id; }
    renderSettingsModels();
  } catch (e) {
    if (request === modelListRequest) { hint.textContent = e.message; hint.className = "hint err"; }
  } finally {
    if (request === modelListRequest) $("#fetch-models").disabled = false;
  }
}

// ---------- 模型列表（设置页和对话页共用） ----------
// 12-06 他：每个接口几十上百个模型，哪些免费、哪些能用完全找不到。每个模型标上：
// 免费 / 免费档（有限额）/ 收费，能用（几秒）/ 用不了（为什么）/ 没试过；收藏的、能用的、免费的排前面。
let settingsModels = [];

// 统一成 {id, kind, tools, name, free, status…}：旧版后台返回的是纯字符串列表，也能正常显示
function normalizeModels(list) {
  return (list || []).map((m) => (typeof m === "string" ? { id: m, kind: "chat", tools: null } : m))
    .filter((m) => m && typeof m.id === "string" && m.id)
    .map((m) => ({ ...m, kind: m.kind || "chat" }));
}
const FREE_TEXT = { free: ["免费", "free"], tier: ["免费档", "tier"], paid: ["收费", "paid"] };
// 排序：收藏 → 能用 → 免费 → 没试过 → 用不了；同一档按名字
function modelRank(m) {
  const st = { ok: 0, warn: 1, "": 2, wait: 3, bad: 4 }[m.status || ""] ?? 2;
  const fr = { free: 0, tier: 1, "": 2, paid: 3 }[m.free || ""] ?? 2;
  return [m.fav ? 0 : 1, st, fr, m.id.toLowerCase()];
}
function byRank(a, b) {
  const x = modelRank(a), y = modelRank(b);
  for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] < y[i] ? -1 : 1;
  return 0;
}

function modelItem(m, current, onPick, sub, onStar) {
  const b = el("div", "model-item" + (m.id === current ? " current" : "") + (m.status === "bad" ? " dim" : ""));
  if (onStar) {
    const star = el("button", "mi-star" + (m.fav ? " on" : ""), m.fav ? "★" : "☆");
    star.type = "button"; star.title = m.fav ? "取消收藏" : "收藏到常用";
    star.setAttribute("aria-label", `收藏 ${m.id}`);
    star.setAttribute("aria-pressed", String(!!m.fav));
    star.dataset.provider = m.provider || ""; star.dataset.model = m.id;
    star.disabled = !favoriteKnown || favoriteBusy || favoriteUncertain;
    star.addEventListener("click", (e) => { e.stopPropagation(); onStar(m, star); });
    b.append(star);
  }
  const pick = el("button", "mi-pick");
  pick.type = "button"; pick.dataset.provider = m.provider || ""; pick.dataset.model = m.id;
  if (onStar) pick.disabled = modelSwitchPending || modelSwitchUncertain || modelSettingsPending || modelSettingsUncertain;
  const main = el("span", "mi-main", m.id);
  if (sub || m.name) main.append(el("span", "mi-sub", sub || m.name));
  pick.append(main);
  const tags = el("span", "mi-tags");
  const fr = FREE_TEXT[m.free];
  if (fr) { const t = el("span", "mi-free " + fr[1], fr[0]); if (m.free_note) t.title = m.free_note; tags.append(t); }
  if (m.status && m.status_text) {                 // 没试过的不标（几百个“没试过”只会添乱）
    const t = el("span", "mi-state " + (m.status || "none"), m.status_text);
    if (m.why) t.title = m.why;
    tags.append(t);
  } else if (m.tools === false) tags.append(el("span", "mi-state warn", "不支持工具"));
  pick.append(tags);
  if (m.id === current) pick.append(el("span", "mi-check", "✓"));
  pick.addEventListener("click", (e) => { e.stopPropagation(); onPick(m); });
  b.addEventListener("click", (e) => { if (e.target === b) onPick(m); });
  b.append(pick);
  return b;
}

const MODEL_CHIPS = [["all", "全部"], ["free", "免费"], ["ok", "能用"]];
function modelFilter(chip) {
  return chip === "free" ? (m) => m.free === "free" || m.free === "tier"
    : chip === "ok" ? (m) => m.status === "ok" || m.status === "warn"
    : chip === "fav" ? (m) => m.fav : () => true;
}
function renderChips(box, chips, current, models, onPick) {
  box.innerHTML = "";
  for (const [id, label] of chips) {
    const n = models.filter(modelFilter(id)).length;
    if (!n && id !== current) continue;                // 一个都没有的筛选不摆出来
    const c = el("button", "mchip" + (id === current ? " active" : ""));
    c.type = "button"; c.dataset.chip = id;
    c.append(el("span", "", label), el("b", "", String(n)));
    c.addEventListener("click", () => onPick(id));
    box.append(c);
  }
  if (box.children.length < 2) box.innerHTML = "";
}

function renderModelList(container, models, { current, filter, onPick, emptyText, chip = "all", onStar }) {
  container.innerHTML = "";
  const q = (filter || "").trim().toLowerCase();
  const match = (m) => !q || m.id.toLowerCase().includes(q) || (m.name || "").toLowerCase().includes(q);
  const keep = modelFilter(chip);
  const chat = models.filter((m) => m.kind === "chat" && match(m) && keep(m)).sort(byRank);
  const other = models.filter((m) => m.kind !== "chat" && match(m) && chip === "all");
  if (!chat.length && !other.length) {
    container.append(el("div", "list-note", q ? `未找到与“${filter.trim()}”匹配的模型` : chip === "ok" ? "暂无通过检测的模型。"
      : chip === "free" ? "暂无标为免费的模型。" : (emptyText || "暂无模型")));
    return;
  }
  chat.forEach((m) => container.append(modelItem(m, current, onPick, "", onStar)));
  if (other.length) {
    const d = el("details", "other-models");
    if (!chat.length || q) d.open = true;
    d.append(el("summary", "", `其他（${other.length}）：画图、向量、语音，不能用于对话`));
    other.forEach((m) => d.append(modelItem(m, current, onPick)));
    container.append(d);
  }
}

let settingsChip = "all";
function renderSettingsModels() {
  const box = $("#settings-models");
  box.hidden = !settingsModels.length;
  if (!settingsModels.length) return;
  renderChips($("#settings-model-chips"), MODEL_CHIPS, settingsChip, settingsModels.filter((m) => m.kind === "chat"),
    (c) => { settingsChip = c; renderSettingsModels(); });
  renderModelList($("#settings-model-list"), settingsModels, {
    current: $("#f-model").value.trim(),
    filter: $("#settings-model-search").value,
    chip: settingsChip,
    onPick: (m) => { $("#f-model").value = m.id; modelNameRevision++; invalidateModelTest(); refreshReasoningIntensityStatus(); renderSettingsModels(); },
  });
}
$("#settings-model-search").addEventListener("input", renderSettingsModels);
$("#f-model").addEventListener("input", () => { if (settingsModels.length) renderSettingsModels(); });

// ---------- 对话页：换模型（所有填过 Key 的服务放在一起）----------
let lib = null;              // /api/models/all：{providers, models, current, check}
let libAt = 0, libError = "", libPoll = null, libRequest = 0, libCheckRevision = 0;
let libCheckPending = false, libCheckUncertain = false, libCheckChecking = false, libCheckChecked = false;
// 上次拉到的模型列表先存起来：他一点开就是上次的、立即可看可搜，后台再去刷（不刷成就显示原因）
const LIB_CACHE_KEY = "yuandai-models-all";
function readLibCache() {
  try { const c = JSON.parse(localStorage.getItem(LIB_CACHE_KEY) || "null"); if (c && Date.now() - (c.at || 0) < 48 * 3600 * 1000) return c; } catch (_) { }
  return null;
}
function writeLibCache(l) {
  try {
    const slim = { at: Date.now(), providers: l.providers, models: l.models, current: l.current, pool: l.pool, check: l.check ? { at: l.check.at } : null };
    const s = JSON.stringify(slim);
    if (s.length < 800000) localStorage.setItem(LIB_CACHE_KEY, s);
  } catch (_) { /* 无痕模式 / 超容量就算了 */ }
}
let switchChip = localStorage.getItem("yd-switch-chip") || "";
const SWITCH_CHIPS = [["fav", "常用"], ["free", "免费"], ["ok", "能用"], ["pool", "备用"], ["all", "全部"]];

// 免费模型池（free_pool.py）：她自己从各家列表里挑出来、试过的免费模型，你选的用不了时按这个顺序接上
let poolKnown = false, poolPending = false, poolUncertain = false, poolRevision = 0;
// 备用列表刷新与可用性检测可能同时完成；旧的模型列表响应不能覆盖较新的查找结果。
let poolListRevision = 0, poolSearching = false;
function acceptPoolList(pool) {
  if (!lib || !Array.isArray(pool.models) || (pool.at || 0) < (lib.pool?.at || 0)) return;
  poolListRevision++;
  lib.pool = pool;
  renderPoolBar();
  if (pool.refreshing) scheduleLibraryUpdate();
}
function poolControls() {
  $("#pool-on").disabled = !poolKnown || poolPending || poolUncertain;
  $("#pool-check").hidden = poolKnown && !poolUncertain;
  $("#pool-check").disabled = poolPending;
  renderSwitchRules();
}
async function loadPoolSwitch(recover = false) {
  if (poolPending || (poolUncertain && !recover)) return;
  const revision = ++poolRevision;
  const listRevision = poolListRevision;
  if (recover) { poolPending = true; poolControls(); $("#pool-status").textContent = "正在读取…"; }
  try {
    const r = await api("/api/free_pool");
    if (revision !== poolRevision || (!recover && (poolPending || poolUncertain))) return;
    if (typeof r.enabled !== "boolean") throw new Error("没有返回状态");
    poolKnown = true; poolUncertain = false; $("#pool-on").checked = r.enabled;
    if (listRevision === poolListRevision) acceptPoolList(r);
    if (recover) $("#pool-status").textContent = "已读取此刻的状态；之前的请求若仍在处理中，状态可能再次变化。";
    else $("#pool-feedback").hidden = true;
  } catch (_) {
    if (revision !== poolRevision) return;
    poolKnown = false; $("#pool-feedback").hidden = false;
    $("#pool-status").textContent = "读取失败，开关状态未确认，请重新读取。";
  } finally { if (recover) poolPending = false; poolControls(); }
}
function poolModels() {
  const pool = (lib && lib.pool) || {};
  return (pool.models || []).map((p) => libFind(p.provider, p.model) || { id: p.model, provider: p.provider, kind: "chat", free: "free" });
}
function renderPoolBar() {
  const pool = (lib && lib.pool) || null;
  const bar = $("#switch-pool");
  bar.hidden = !pool;
  if (!pool) { renderSwitchRules(); return; }
  poolControls();
  const n = (pool.models || []).length;
  const btn = $("#pool-show");
  const errs = (pool.errors || []).map((e) => `${e.provider}：${e.error}`).join("\n");
  btn.disabled = poolSearching || !!pool.refreshing;
  btn.textContent = btn.disabled ? "正在查找…" : n ? `备用 ${n} 个 ›` : pool.at ? "未找到，重新查找" : "查找免费模型";
  btn.title = (pool.at ? `上次查找：${agoText(pool.at)}` : "尚未查找") + (errs ? "\n连接失败：\n" + errs : "");
}
$("#pool-on").addEventListener("change", async (e) => {
  if (!poolKnown || poolPending || poolUncertain) return;
  const enabled = e.target.checked;
  poolPending = true; poolRevision++; poolControls(); $("#pool-feedback").hidden = false; $("#pool-status").textContent = "正在保存…";
  try {
    const r = await api("/api/free_pool", { enabled });
    if (typeof r.enabled !== "boolean") throw new Error("没有返回状态");
    $("#pool-on").checked = r.enabled; $("#pool-status").textContent = "开关状态已保存。";
    acceptPoolList(r);
  } catch (_) {
    poolUncertain = true;
    $("#pool-status").textContent = "保存结果未确认，当前显示不一定是实际状态。请重新读取。";
  } finally { poolPending = false; poolControls(); }
});
$("#pool-check").addEventListener("click", () => loadPoolSwitch(true));
// 复杂的事要不要换更强的模型（12-06 他：“要不要换应该可以自己选择”）
let strongerKnown = false, strongerPending = false, strongerUncertain = false, strongerRevision = 0;
function renderSwitchRules() {
  const pool = !$("#switch-pool").hidden;
  const uncertain = strongerUncertain || poolUncertain || (!strongerKnown && !$("#stronger-feedback").hidden)
    || (!poolKnown && !$("#pool-feedback").hidden);
  const active = [];
  if (pool && $("#pool-on").checked) active.push("免费备用");
  if ($("#stronger-on").checked) active.push("复杂任务");
  $("#switch-rule-state").textContent = strongerPending || poolPending ? "处理中…" : uncertain ? "状态未确认"
    : !strongerKnown || (pool && !poolKnown) ? "读取中…" : active.join("、") || "已关闭";
  if (uncertain) $("#switch-rules").open = true;
}
function strongerControls() {
  $("#stronger-on").disabled = !strongerKnown || strongerPending || strongerUncertain;
  $("#stronger-check").hidden = strongerKnown && !strongerUncertain;
  $("#stronger-check").disabled = strongerPending;
  renderSwitchRules();
}
async function loadStronger() {
  const revision = ++strongerRevision;
  try {
    const r = await api("/api/model/auto-stronger");
    if (revision !== strongerRevision || strongerPending || strongerUncertain) return;
    if (typeof r.on !== "boolean") throw new Error("没有返回状态");
    strongerKnown = true; $("#stronger-on").checked = r.on; strongerControls();
    $("#stronger-feedback").hidden = true;
  } catch (_) {
    if (revision !== strongerRevision || strongerPending || strongerUncertain) return;
    strongerKnown = false;
    $("#stronger-feedback").hidden = false; $("#stronger-status").textContent = "读取失败，开关状态未确认，请重新读取。"; strongerControls();
  }
}
$("#stronger-on").addEventListener("change", async (e) => {
  if (!strongerKnown || strongerPending || strongerUncertain) return;
  const on = e.target.checked;
  strongerPending = true; strongerRevision++; strongerControls();
  $("#stronger-feedback").hidden = false; $("#stronger-status").textContent = "正在保存…";
  try {
    const r = await api("/api/model/auto-stronger", { on });
    if (typeof r.on !== "boolean") throw new Error("没有返回状态");
    $("#stronger-on").checked = r.on; $("#stronger-status").textContent = "开关状态已保存。";
  } catch (_) {
    strongerUncertain = true;
    $("#stronger-status").textContent = "保存结果未确认，当前显示不一定是实际状态。请重新读取。";
  } finally { strongerPending = false; strongerControls(); }
});
$("#stronger-check").addEventListener("click", async () => {
  if (strongerPending || (strongerKnown && !strongerUncertain)) return;
  const wasUncertain = strongerUncertain;
  strongerPending = true; strongerRevision++; strongerControls(); $("#stronger-status").textContent = "正在读取…";
  try {
    const r = await api("/api/model/auto-stronger");
    if (typeof r.on !== "boolean") throw new Error("没有返回状态");
    strongerKnown = true; strongerUncertain = false; $("#stronger-on").checked = r.on;
    $("#stronger-status").textContent = wasUncertain ? "已读取此刻的状态；之前的请求若仍在处理中，状态可能再次变化。" : "开关状态已读取。";
  } catch (_) { $("#stronger-status").textContent = "读取失败，状态仍未确认，请稍后重试。"; }
  finally { strongerPending = false; strongerControls(); }
});
$("#pool-show").addEventListener("click", async () => {
  const pool = (lib && lib.pool) || {};
  if (poolSearching || pool.refreshing) return;
  if ((pool.models || []).length) {
    switchChip = "pool"; $("#switch-search").value = ""; renderSwitchPanel(); return;
  }
  poolSearching = true; poolListRevision++; renderPoolBar();
  try {
    const r = await api("/api/free_pool", { refresh: true }, undefined, 15000);
    acceptPoolList(r);
  } catch (err) { toast(err.message, true); }
  finally { poolSearching = false; renderPoolBar(); }
});

function providerName(id) {
  const p = state && providerById(id);
  if (p) return p.name.replace("（本机）", "");
  const q = lib && lib.providers.find((x) => x.id === id);
  return q ? q.name : (id || "自定义");
}

// 对话里识别系列、版本、规模；服务商、量化与构建号在切换菜单核对。
function chatModelName(id) {
  const name = String(id || "").split("/").pop() || "模型";
  const stem = name.replace(/(?:-\d{5}-of-\d{5})?\.gguf$/i, "")
    .replace(/[-_.](?:UD-)?(?:I?Q\d(?:_\w+)?|MXFP4|BF16|F16|F32)(?:[-_.].*)?$/i, "")
    .replace(/[-_]\d{4}[-_]\d{2}[-_]\d{2}$/, "");
  // 仅缩减常见的发布后缀，保留 Mini、Pro、Coder、Thinking 等区别版本的名称。
  return stem.replace(/(\dB)(?:-A\d+(?:\.\d+)?B)?(?:-Instruct|-IT|-Chat)?$/i, "$1") || name;
}

function updateSwitcher() {
  const s = state.settings;
  // 远黛自己运行的本地模型：显示实际在用的那个（以前写的是 yuandai-brain，看不出是哪个）
  // 12-09：她关了本地模型，顶栏还写上一句的模型名——以 /api/brain/now 的 status 为准
  const own = !state.group && s.model === "yuandai-brain";
  const ownOn = own && (!brainNow || ((brainNow.status || "") !== "off" && (brainNow.status || "") !== "failed"));   // 还没问到先不自称“没开”
  const g = state.configured && state.group;     // 日常对话用的是模型组：写组名（悄悄换了哪个，在 设置 → 模型组 里看）
  const label = $("#switch-label");
  const current = g ? g.name : own ? brainLabel() || "本地模型" : s.model;
  const limited = !state.configured || (own && !ownOn);
  label.textContent = !state.configured ? "选择模型" : limited ? "本地未运行"
    : !showModelName() ? "模型" : g ? g.name : chatModelName(current);
  const full = g ? `模型组 · ${g.name}` : own ? current : `${current} · ${providerName(s.provider)}`;
  $("#switch-btn").title = limited ? "选择模型" : `切换模型：${full}`;
  $("#switch-btn").setAttribute("aria-label", limited ? label.textContent : `切换模型：${full}`);
  $("#switch-dot").classList.toggle("ok", !limited);
}

// “常用”：收藏的 + 最近用过的（最近用过的标在模型库里找到的那条上，免费 / 能不能用跟着显示）
function libFind(provider, id) { return (lib && lib.models.find((m) => m.provider === provider && m.id === id)) || null; }
let favoriteKnown = false, favoriteBusy = false, favoriteUncertain = false, favoriteRevision = 0;
let favoriteValues = new Set();
const favoriteKey = (provider, model) => JSON.stringify([provider, model]);
function favoriteParse(data) {
  if (!Array.isArray(data.favorites) || !data.favorites.every(f => f && typeof f.provider === "string" && typeof f.model === "string")) throw new Error("收藏状态不完整");
  return new Set(data.favorites.map(f => favoriteKey(f.provider, f.model)));
}
function favoriteApply() {
  if (lib && favoriteKnown) lib.models.forEach(m => { m.fav = favoriteValues.has(favoriteKey(m.provider, m.id)); });
}
function favoriteControls() {
  document.querySelectorAll("#switch-body .mi-star").forEach(b => { b.disabled = !favoriteKnown || favoriteBusy || favoriteUncertain; });
  $("#favorite-check").hidden = favoriteKnown && !favoriteUncertain;
  $("#favorite-check").disabled = favoriteBusy;
}
function favoriteRender(focusKey = "") {
  favoriteApply();
  if (!$("#switch-panel").hidden && lib) {
    renderSwitchPanel();
    if (focusKey) {
      const star = [...document.querySelectorAll("#switch-body .mi-star")].find(b => favoriteKey(b.dataset.provider, b.dataset.model) === focusKey);
      if (star && !star.disabled) star.focus({ preventScroll: true });
    }
  }
  favoriteControls();
}
async function loadFavorites(recover = false) {
  if (favoriteBusy || (favoriteUncertain && !recover)) return;
  const revision = ++favoriteRevision, wasUncertain = favoriteUncertain;
  if (recover) { favoriteBusy = true; favoriteControls(); $("#favorite-status").textContent = "正在读取…"; }
  try {
    const values = favoriteParse(await api("/api/models/favorites"));
    if (revision !== favoriteRevision || (!recover && (favoriteBusy || favoriteUncertain))) return;
    favoriteKnown = true; favoriteUncertain = false; favoriteValues = values;
    if (recover) $("#favorite-status").textContent = wasUncertain ? "已读取此刻的收藏；之前的请求若仍在处理中，结果可能再次变化。" : "已读取收藏。";
    else $("#favorite-feedback").hidden = true;
  } catch (_) {
    if (revision !== favoriteRevision) return;
    if (recover || !favoriteKnown) {
      if (!favoriteUncertain) favoriteKnown = false;
      $("#favorite-feedback").hidden = false; $("#favorite-status").textContent = "读取失败，收藏状态未确认，请重新读取。";
    }
  } finally { if (recover) favoriteBusy = false; favoriteRender(); }
}
function recentModels() {
  const s = state.settings;
  return (state.recent || []).map((r) => {
    const hit = libFind(r.provider, r.model);
    // 清单已经读到了、里面却没有这个模型：说明它被删了（例如 Magpie 里删掉的组），不再造一个空壳挂在这里
    if (!hit && lib) return null;
    return hit || { id: r.model, provider: r.provider, kind: "chat", base_url: r.base_url,
      fav: favoriteKnown && favoriteValues.has(favoriteKey(r.provider, r.model)) };
  }).filter(Boolean)
    .filter((m, i, xs) => xs.findIndex((x) => x.provider === m.provider && x.id === m.id) === i)
    .filter((m) => !(m.provider === s.provider && m.id === s.model) || (state.recent || []).length > 1);
}
async function toggleStar(m, btn) {
  if (!favoriteKnown || favoriteBusy || favoriteUncertain) return;
  const key = favoriteKey(m.provider, m.id), on = !favoriteValues.has(key);
  favoriteBusy = true; favoriteRevision++; favoriteControls(); $("#favorite-feedback").hidden = false; $("#favorite-status").textContent = "正在保存收藏…";
  try {
    const values = favoriteParse(await api("/api/models/favorite", { provider: m.provider, model: m.id, on }));
    favoriteValues = values; $("#favorite-status").textContent = "收藏状态已保存。";
  } catch (_) {
    favoriteUncertain = true; $("#favorite-status").textContent = "保存结果未确认，显示不一定是实际收藏。请重新读取。";
  } finally { favoriteBusy = false; favoriteRender(key); }
}
$("#favorite-check").addEventListener("click", () => loadFavorites(true));

function switchVisible() {
  // 现在列着的那些（检测可用性就试这些）
  if (!lib) return [];
  const q = $("#switch-search").value.trim().toLowerCase();
  const match = (m) => !q || m.id.toLowerCase().includes(q) || (m.name || "").toLowerCase().includes(q);
  if (q) return lib.models.filter(match);
  if (switchChip === "pool") return poolModels();
  if (switchChip === "fav") {
    const favs = lib.models.filter((m) => m.fav);
    return favs.concat(recentModels().filter((r) => !favs.some((f) => f.provider === r.provider && f.id === r.id)));
  }
  return lib.models.filter(modelFilter(switchChip));
}

function renderSwitchPanel() {
  favoriteApply();
  const body = $("#switch-body"), active = document.activeElement;
  const kind = active && body.contains(active) && (active.matches(".mi-star") ? "mi-star" : active.matches(".mi-pick") ? "mi-pick" : "");
  const same = kind ? [...body.querySelectorAll("." + kind)].filter(b => b.dataset.provider === active.dataset.provider && b.dataset.model === active.dataset.model) : [];
  const focusModel = kind ? { kind, provider: active.dataset.provider, model: active.dataset.model, index: same.indexOf(active) } : null;
  const focusChip = $("#switch-chips").contains(active) && active.dataset.chip;
  const s = state.settings;
  body.innerHTML = "";
  if (!lib) {
    body.append(el("div", "list-note", libError || "正在获取模型列表…"));
    $("#switch-chips").innerHTML = "";
    if (focusModel || focusChip) $("#switch-search").focus({ preventScroll: true });
    return;
  }
  if (lib.cached) {
    // 模型列表的本地缓存用 Date.now()（毫秒），服务端的检测时间用秒。
    const updated = agoText(lib.at / 1000);
    body.append(el("div", "list-note", libError ? `${libError}（列表更新于 ${updated}）` : `正在刷新 · 上次更新 ${updated}`));
  }
  const notices = body.childElementCount;
  const q = $("#switch-search").value.trim();
  const favs = lib.models.filter((m) => m.fav);
  if (!switchChip) switchChip = favs.length ? "fav" : "all";
  const counts = { fav: favs.length + recentModels().filter((r) => !r.fav).length };
  $("#switch-chips").innerHTML = "";
  for (const [id, label] of SWITCH_CHIPS) {
    const n = id === "fav" ? counts.fav : id === "pool" ? poolModels().length : lib.models.filter(modelFilter(id)).length;
    if (!n && id !== switchChip && id !== "all") continue;
    const c = el("button", "mchip" + (!q && id === switchChip ? " active" : ""));
    c.type = "button"; c.dataset.chip = id;
    c.append(el("span", "", label), el("b", "", String(n)));
    c.addEventListener("click", () => {
      switchChip = id; localStorage.setItem("yd-switch-chip", id);
      $("#switch-search").value = ""; renderSwitchPanel();
    });
    $("#switch-chips").append(c);
  }
  const isCur = (m) => !state.group && m.provider === s.provider && m.id === s.model;
  const pick = (m) => switchTo({ model: m.id, provider: m.provider, base_url: (lib.providers.find((p) => p.id === m.provider) || {}).base_url || m.base_url });
  const row = (m, sub) => modelItem(m, isCur(m) ? m.id : "", pick, sub, toggleStar);
  const flat = (title, items) => {
    if (!items.length) return;
    body.append(el("div", "group-title", title));
    items.forEach((m) => body.append(row(m, providerName(m.provider))));
  };
  if (!q && switchChip === "pool") {
    const pool = lib.pool || {};
    body.append(el("div", "list-note", pool.enabled
      ? "所选模型不可用时，按这个顺序换用。列表每 6 小时更新。"
      : "未开启。"));
    flat("免费备用（按顺序）", poolModels());
  } else if (!q && switchChip === "fav") {
    flat("收藏", favs.sort(byRank));
    flat("最近使用", recentModels().filter((r) => !r.fav));
    if (body.childElementCount === notices) body.append(el("div", "list-note", "点击 ☆ 收藏模型。"));
  } else {
    if (!q && switchChip === "all") flat("最近使用", recentModels().slice(0, 4));
    // 按服务分组；一组最多先列 60 个
    const keep = q ? (m) => m.id.toLowerCase().includes(q.toLowerCase()) || (m.name || "").toLowerCase().includes(q.toLowerCase()) : modelFilter(switchChip);
    for (const p of lib.providers) {
      const items = lib.models.filter((m) => m.provider === p.id && keep(m)).sort(byRank);
      if (!items.length && !p.error) continue;
      const head = el("div", "group-title", `${p.name}（${items.length}）`);
      if (p.error) { head.append(el("span", "mi-state bad", "列表读取失败")); head.title = p.error; }
      body.append(head);
      const LIMIT = 60;
      items.slice(0, LIMIT).forEach((m) => body.append(row(m)));
      if (items.length > LIMIT) {
        const more = el("button", "mem-more", `再列 ${items.length - LIMIT} 个`);
        more.type = "button";
        more.addEventListener("click", () => { items.slice(LIMIT).forEach((m) => more.before(row(m))); more.remove(); });
        body.append(more);
      }
    }
    if (body.childElementCount === notices) body.append(el("div", "list-note", q ? `未找到与“${q}”匹配的模型`
      : switchChip === "ok" ? "暂无通过检测的模型。" : switchChip === "free" ? "暂无标为免费的模型。" : "暂无模型。"));
  }
  renderCheckBar();
  renderPoolBar();
  modelSwitchControls();
  if (focusModel) {
    const candidates = [...body.querySelectorAll("." + focusModel.kind)].filter(b => b.dataset.provider === focusModel.provider && b.dataset.model === focusModel.model && !b.disabled);
    (candidates[focusModel.index] || candidates[0] || $("#switch-search")).focus({ preventScroll: true });
  } else if (focusChip) {
    ([...$("#switch-chips").querySelectorAll(".mchip")].find(b => b.dataset.chip === focusChip) || $("#switch-search")).focus({ preventScroll: true });
  }
}
function renderCheckBar() {
  const ck = (lib && lib.check) || {};
  const btn = $("#switch-check"), note = $("#switch-check-state");
  $("#switch-check-review").hidden = !libCheckUncertain;
  $("#switch-check-review").disabled = libCheckPending || libCheckChecking;
  $("#switch-check-ack").hidden = !libCheckUncertain || !libCheckChecked;
  $("#switch-check-ack").disabled = libCheckPending || libCheckChecking || !!ck.running;
  if (libCheckPending || libCheckChecking || libCheckUncertain) {
    btn.disabled = true;
    btn.textContent = libCheckPending ? "正在提交…" : "检测可用性";
    if (libCheckPending) note.textContent = "正在提交检测请求…";
    else if (libCheckChecking) note.textContent = "正在读取检测状态…";
    else if (!note.textContent || !note.textContent.includes("未确认")) note.textContent = "检测结果未确认，请先读取状态并核对；旧请求可能迟到。";
    return;
  }
  if (ck.running) {
    btn.disabled = true; btn.textContent = "正在检测…";
    note.textContent = `${ck.done} / ${ck.total}`;
    return;
  }
  const vis = switchVisible().filter((m) => m.kind !== "other");
  const n = Math.min(40, vis.length);
  btn.disabled = !n;
  btn.textContent = n ? `检测 ${n} 个模型` : "检测可用性";
  btn.title = "每个模型发一条短消息，确认能否对话和调用工具。每个消耗一次额度。";
  note.textContent = n ? "每个模型请求一次" : "";
  if (ck.at) note.textContent += `${n ? " · " : ""}上次检测 ${agoText(ck.at)}`;
}

function scheduleLibraryUpdate() {
  clearTimeout(libPoll);
  libPoll = setTimeout(() => loadLibrary(false), 2000);
}
async function loadLibrary(refresh) {
  const request = ++libRequest, checkRevision = libCheckRevision;
  const listRevision = poolListRevision;
  if (refresh && !libCheckPending && !libCheckUncertain && !libCheckChecking) { lib = null; if (!$("#switch-panel").hidden) renderSwitchPanel(); }
  libError = "";
  let fresh = false;
  try {
    const next = await api("/api/models/all" + (refresh ? "?refresh=1" : ""), undefined, undefined, 15000);
    if (request !== libRequest) return;
    if (checkRevision !== libCheckRevision && lib) next.check = lib.check;
    if (lib?.pool && (listRevision !== poolListRevision || (next.pool?.at || 0) < (lib.pool.at || 0))) next.pool = lib.pool;
    lib = next; libAt = Date.now(); fresh = true; writeLibCache(lib);
  } catch (e) {
    if (request !== libRequest) return;
    libError = "获取模型列表失败：" + e.message;
    const c = readLibCache();
    if (c) {
      if (checkRevision !== libCheckRevision && lib) c.check = lib.check;
      if (lib?.pool) c.pool = lib.pool;
      lib = { ...c, cached: true };
    }
  }
  if (!$("#switch-panel").hidden) renderSwitchPanel();
  clearTimeout(libPoll);
  if (fresh && (lib.check?.running || lib.pool?.refreshing)) scheduleLibraryUpdate();
}

$("#switch-check").addEventListener("click", async () => {
  if (!lib || libCheckPending || libCheckUncertain || libCheckChecking || lib.check?.running) return;
  const vis = switchVisible().filter((m) => m.kind !== "other");
  const order = { "": 0, bad: 1, wait: 2, warn: 3, ok: 4 };
  const items = [...vis].sort((a, b) => (order[a.status || ""] ?? 0) - (order[b.status || ""] ?? 0)).slice(0, 40)
    .map((m) => ({ provider: m.provider, model: m.id }));
  if (!items.length) return;
  libCheckPending = true; libCheckRevision++; renderCheckBar();
  try {
    const r = await api("/api/models/check", { items }, undefined, 15000);
    if (!r || !r.check || typeof r.check.running !== "boolean" || !r.check.run_id) throw new Error("状态不完整");
    libCheckRevision++;
    if (lib) lib.check = r.check;
    clearTimeout(libPoll); libPoll = setTimeout(() => loadLibrary(false), 1500);
  } catch (_) {
    libCheckUncertain = true; libCheckChecked = false;
    $("#switch-check-state").textContent = "检测结果未确认，可能已经消耗额度；请先读取状态并核对，旧请求可能迟到。";
  } finally { libCheckPending = false; renderCheckBar(); }
});
$("#switch-check-review").addEventListener("click", async () => {
  if (!libCheckUncertain || libCheckPending || libCheckChecking) return;
  libCheckChecking = true; libCheckChecked = false; libCheckRevision++; renderCheckBar();
  try {
    const check = await api("/api/models/check/status", undefined, undefined, 15000);
    if (!check || typeof check.running !== "boolean") throw new Error("状态不完整");
    libCheckRevision++;
    if (lib) lib.check = check;
    libCheckChecked = !check.running;
    $("#switch-check-state").textContent = check.running
      ? `检测仍在进行（${check.done} / ${check.total}），结果未确认。`
      : "检测结果未确认；当前没有运行中的检测。请核对记录和额度，旧请求可能迟到。";
  } catch (_) { $("#switch-check-state").textContent = "检测结果未确认，读取状态失败，请重试。"; }
  finally { libCheckChecking = false; renderCheckBar(); }
});
$("#switch-check-ack").addEventListener("click", () => {
  if (!libCheckUncertain || !libCheckChecked || libCheckPending || libCheckChecking || lib?.check?.running) return;
  libCheckUncertain = false; libCheckChecked = false; renderCheckBar();
  $("#switch-check-state").textContent = "已核对；旧请求仍可能迟到。";
});
// 换模型的面板：从按钮下面到窗口底边留 12px，放不下时中间的模型列表变短、自己滚（12-06 他：下面超出屏幕了）
function fitSwitcher() {
  const p = $("#switch-panel");
  if (!p || p.hidden) return;
  const top = p.getBoundingClientRect().top;
  p.style.maxHeight = `${Math.max(240, window.innerHeight - top - 12)}px`;
}
window.addEventListener("resize", fitSwitcher);
function openSwitcher() {
  if (!state.configured) { showView("settings"); return; }
  $("#switch-panel").hidden = false;
  $("#switch-rules").open = false;
  renderSwitchRules();
  $("#switch-panel").scrollTop = 0;
  $("#switch-body").scrollTop = 0;
  $("#switch-btn").setAttribute("aria-expanded", "true");
  $("#select-model").setAttribute("aria-expanded", "true");
  fitSwitcher();
  renderRunCard(); runCardTick(); loadStronger(); loadPoolSwitch(); loadFavorites(); loadSwitchGroups();
  $("#switch-search").value = "";
  if (!lib) { const c = readLibCache(); if (c) { lib = { ...c, cached: true }; libAt = c.at || 0; } }
  renderSwitchPanel();
  if (!lib || lib.cached || libError || Date.now() - libAt > 60000) loadLibrary(false);
  // 触屏先浏览，主动点搜索框时才弹出软键盘。
  $(matchMedia("(pointer:coarse)").matches ? "#switch-close" : "#switch-search").focus({preventScroll:true});
}
function closeSwitcher() {
  $("#switch-panel").hidden = true;
  $("#switch-btn").setAttribute("aria-expanded", "false");
  $("#select-model").setAttribute("aria-expanded", "false");
  clearTimeout(runCardTimer);
}

function modelSwitchControls() {
  document.querySelectorAll("#switch-body .mi-pick, #switch-groups button.mchip").forEach(b => { b.disabled = modelSwitchPending || modelSwitchUncertain || modelSettingsPending || modelSettingsUncertain; });
  $("#model-switch-check").hidden = !modelSwitchUncertain;
  $("#model-switch-check").disabled = modelSwitchPending;
}
function modelSwitchAccept(next) {
  if (!next || !next.settings || typeof next.settings.model !== "string" || typeof next.settings.provider !== "string") throw new Error("模型状态不完整");
  state = next;
  applyBrainNow(next.brain);
  if (lib) lib.current = { provider: state.settings.provider, model: state.settings.model };
  updateSidebar(); updateSwitcher(); fillSettings();
}
async function switchTo(target) {
  if (modelSwitchPending || modelSwitchUncertain || modelSettingsPending || modelSettingsUncertain || mgBusy || mgSaveUncertain) {
    $("#model-switch-feedback").hidden = false;
    $("#model-switch-status").textContent = modelSwitchUncertain ? "上次切换结果未确认，请先重新读取模型状态。" : "正在处理模型设置，请稍后再试。";
    modelSwitchControls(); return;
  }
  const s = state.settings;
  const changingService = target.provider && (target.provider !== s.provider || (target.base_url && target.base_url !== s.base_url));
  modelSwitchPending = true; modelSwitchRevision++; modelSwitchControls();
  $("#model-switch-feedback").hidden = false; $("#model-switch-status").textContent = "正在切换模型…";
  closeSwitcher();
  try {
    const r = await api("/api/switch", { model: target.model, provider: changingService ? target.provider : "", base_url: changingService ? (target.base_url || "") : "" }, undefined, 15000);
    modelSwitchAccept(r.state);
    $("#model-switch-feedback").hidden = true;
    const selected = target.model === "yuandai-brain" ? "本地模型" : chatModelName(target.model);
    toast(r.applied === false ? `已保存，${AFTER_TURN}` : `已切换到 ${selected}`);
  } catch (_) {
    modelSwitchUncertain = true;
    $("#model-switch-status").textContent = "切换结果未确认，请重新读取模型状态；之前的请求可能稍后生效。";
    toast("模型切换结果未确认，请打开模型面板重新读取。", true);
  } finally { modelSwitchPending = false; modelSwitchControls(); }
}
$("#model-switch-check").addEventListener("click", async () => {
  if (modelSwitchPending || !modelSwitchUncertain) return;
  modelSwitchPending = true; modelSwitchRevision++; modelSwitchControls(); $("#model-switch-status").textContent = "正在读取模型状态…";
  try {
    modelSwitchAccept(await api("/api/state", undefined, undefined, 15000));
    modelSwitchUncertain = false;
    $("#model-switch-status").textContent = "已读取此刻的设置；之前的请求若仍在处理中，模型可能再次变化。";
    if (!$("#switch-panel").hidden) { renderSwitchPanel(); loadSwitchGroups(); }
  } catch (e) {
    $("#model-switch-status").textContent = `读取失败：${e.message}；模型状态仍未确认，请稍后重试。`;
    toast(e.message, true);
  }
  finally { modelSwitchPending = false; modelSwitchControls(); }
});

$("#switch-btn").addEventListener("click", (e) => { e.stopPropagation(); $("#switch-panel").hidden ? openSwitcher() : closeSwitcher(); });
$("#switch-search").addEventListener("input", renderSwitchPanel);
$("#switch-refresh").addEventListener("click", () => loadLibrary(true));
$("#switch-manage").addEventListener("click", () => { closeSwitcher(); showView("settings", "model"); showModelSummary(true); placeSetTabPill(); });
// 用 composedPath：点了筛选按钮后面板会重画，被点的那个按钮已经不在页面上了，closest 找不到 .switcher
document.addEventListener("click", (e) => { if (!$("#switch-panel").hidden && !e.composedPath().includes($("#switch-panel")) && !e.composedPath().includes($(".switcher"))) closeSwitcher(); });
function dismissSwitcher() {
  closeSwitcher();
  (document.body.dataset.view === "settings" ? $("#select-model") : $("#switch-btn")).focus({preventScroll:true});
}
$("#switch-close").addEventListener("click", dismissSwitcher);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !e.isComposing && !$("#switch-panel").hidden) dismissSwitcher();
});

function setTest(text, cls) { const t = $("#test-result"); t.textContent = text; t.className = "test-result " + cls; }

async function testConnection() {
  const body = probeBody(), request = ++modelTestRequest;
  if (!body.base_url) return setTest("请先填写接口地址", "err");
  if (!body.model) return setTest("请先选择或填写模型名", "err");
  setTest("正在测试…", "");
  $("#test-btn").disabled = true;
  try {
    const r = await api("/api/test", body);
    if (request !== modelTestRequest) return;
    if (r.ok) setTest(`✓ 连接成功（${(r.ms / 1000).toFixed(1)} 秒）：${r.reply}`, "ok");
    else setTest("✗ " + r.error, "err");
    return r.ok;
  } catch (e) {
    if (request === modelTestRequest) {
      const uncertain = e && (e.unknown === true || (typeof e.status === "number" && e.status >= 500));
      if (uncertain) setTest("未确认：" + e.message, "");
      else setTest("✗ " + e.message, "err");
    }
    return false;
  } finally {
    if (request === modelTestRequest) $("#test-btn").disabled = false;
  }
}

// 鼠标停在数字框上滚动页面时，别顺手把数字改了
$("#p-stall").addEventListener("wheel", (e) => { if (document.activeElement === e.target) e.target.blur(); }, { passive: true });

function modelSettingsStatus(text) {
  for (const id of ["model-save-status", "perm-save-status"]) $("#" + id).textContent = text;
}
function modelSettingsControls() {
  for (const id of ["save-btn", "perm-save", "save-only-btn", "delete-provider"]) $("#" + id).disabled = modelSettingsPending || modelSettingsUncertain;
  for (const id of ["model-save-feedback", "perm-save-feedback"]) $("#" + id).hidden = !modelSettingsUncertain;
  for (const id of ["model-save-check", "perm-save-check"]) $("#" + id).disabled = modelSettingsPending;
  for (const id of ["model-save-reviewed", "perm-save-reviewed"]) { $("#" + id).hidden = !modelSettingsChecked; $("#" + id).disabled = modelSettingsPending; }
  modelSwitchControls();
}
function modelSettingsMarkUncertain() {
  modelSettingsUncertain = true; modelSettingsChecked = false;
  modelSettingsStatus(modelSettingsOperation === "permissions"
    ? "权限和任务设置的保存结果未确认。草稿已保留，请重新读取并核对，不要直接重复提交。"
    : "操作结果未确认。草稿已保留，请重新读取并核对当前模型、接口和密钥状态；不要直接重复提交。");
  modelSettingsControls();
}
async function checkModelSettings() {
  if (!modelSettingsUncertain || modelSettingsPending || modelSwitchPending) return;
  modelSettingsPending = true; modelSwitchRevision++; modelSettingsControls(); modelSettingsStatus("正在读取模型设置，保留当前草稿…");
  try {
    const fresh = await api("/api/state", undefined, undefined, 15000);
    if (!fresh || !fresh.settings || typeof fresh.settings.model !== "string" || !fresh.settings.permissions || !Array.isArray(fresh.providers)) throw new Error("状态不完整");
    if (modelSettingsOperation === "permissions" && (
      ["allow_shell", "allow_skill_scripts", "allow_read_outside_root", "allow_write_outside_root"].some(k => typeof fresh.settings.permissions[k] !== "boolean") ||
      typeof fresh.settings.verify !== "boolean" || typeof fresh.settings.stall_minutes !== "number" || typeof fresh.settings.evolve_rate !== "string")) throw new Error("权限状态不完整");
    state = fresh; updateSidebar(); updateSwitcher(); renderProviders();
    const added = fresh.providers.filter(p => p.user && !modelSettingsPreviousProviders.has(p.id)).map(p => p.name || p.id);
    const possible = modelSettingsOperation === "custom" ? (added.length ? ` 新出现的自定义接口：${added.join("、")}；请先核对，避免重复创建。` : " 如果刚才创建接口，请确认列表后再操作。") : "";
    modelSettingsChecked = true;
    if (modelSettingsOperation === "permissions") {
      const p = fresh.settings.permissions;
      const on = (value) => value ? "开" : "关";
      modelSettingsStatus(`当前权限：命令${on(p.allow_shell)}、技能脚本${on(p.allow_skill_scripts)}、目录外读取${on(p.allow_read_outside_root)}、目录外写入${on(p.allow_write_outside_root)}；结果检查${on(fresh.settings.verify)}，停顿 ${fresh.settings.stall_minutes} 分钟，进化频率 ${fresh.settings.evolve_rate}。草稿未改；之前的请求若仍在处理中，设置可能再次变化。`);
    } else {
      modelSettingsStatus(`此刻日常模型：${fresh.settings.model || "未设置"}。表单草稿未改；密钥只能核对是否已保存。${possible}之前的请求若仍在处理中，设置可能再次变化。`);
    }
  } catch (_) { modelSettingsChecked = false; modelSettingsStatus("读取失败，结果仍未确认；草稿已保留，请稍后重试。"); }
  finally { modelSettingsPending = false; modelSettingsControls(); }
}
function confirmModelSettingsChecked() {
  if (modelSettingsPending || !modelSettingsUncertain || !modelSettingsChecked) return;
  modelSettingsUncertain = false; modelSettingsChecked = false; modelSettingsControls();
  toast("请根据刚才核对的状态决定下一步；未确认的请求仍可能稍后生效。", true);
}
for (const id of ["model-save-check", "perm-save-check"]) $("#" + id).addEventListener("click", checkModelSettings);
for (const id of ["model-save-reviewed", "perm-save-reviewed"]) $("#" + id).addEventListener("click", confirmModelSettingsChecked);

async function saveSettings(stay = false, use = true) {
  if (modelSettingsPending || modelSettingsUncertain || modelSwitchPending || modelSwitchUncertain || mgBusy || mgSaveUncertain) return;
  const p = providerById(selectedProvider);
  if (!p) return hintToast("当前服务已不存在，请重新选择服务。");
  const providerSnapshot = modelProviderForm(), sharedSnapshot = modelSharedForm();
  const sharedWasDirty = modelSharedDirty();
  const body = {
    ...probeBody(),
    temperature: parseFloat($("#f-temperature").value),
    reasoning_intensity: $("#f-reasoning-intensity").value,
    verify: $("#p-verify").checked,
    stall_minutes: Math.max(3, Math.min(60, parseInt($("#p-stall").value, 10) || 10)),
    evolve_rate: ["fast", "normal", "slow", "off"].includes($("#p-evolve").value) ? $("#p-evolve").value : "fast",
    permissions: {
      allow_shell: $("#p-shell").checked,
      allow_skill_scripts: $("#p-skill-scripts").checked,
      allow_read_outside_root: $("#p-read-out").checked,
      allow_write_outside_root: $("#p-write-out").checked,
    },
  };
  if (!body.base_url) return hintToast("请先填写接口地址");
  if (use && !body.model) return hintToast("请先选择或填写模型名");
  if (p.needs_key && !body.api_key && !p.key_saved) return hintToast(`${p.name} 需要 API Key，请先粘贴 Key`);
  body.use = use;
  modelSettingsOperation = providerSnapshot.provider === "custom" ? "custom" : "save";
  modelSettingsPreviousProviders = new Set(state.providers.map(p => p.id));
  modelSettingsPending = true; modelSwitchRevision++; modelSettingsControls();
  try {
    const r = await api("/api/settings", body, undefined, 15000);
    if (!r || !r.state || !r.state.settings || !r.state.settings.permissions || !Array.isArray(r.state.providers)) throw new Error("状态不完整");
    state = r.state;
    lib = null;
    const providerUnchanged = JSON.stringify(modelProviderForm()) === JSON.stringify(providerSnapshot);
    const sharedUnchanged = JSON.stringify(modelSharedForm()) === JSON.stringify(sharedSnapshot);
    if (!providerUnchanged || !sharedUnchanged || (r.saved_only && sharedWasDirty)) {
      // 新建自定义接口已分配 ID；继续编辑时必须指向它，避免下一次保存再创建一个。
      if (providerSnapshot.provider === "custom" && selectedProvider === "custom" && r.provider && providerById(r.provider)) {
        selectedProvider = r.provider; renderProviders();
        $("#delete-provider").hidden = !providerById(r.provider).user;
      }
      const savedProvider = { ...providerSnapshot, provider: selectedProvider === r.provider ? r.provider : providerSnapshot.provider, key: "" };
      if (providerUnchanged) $("#f-api-key").value = "";
      modelProviderBaseline = JSON.stringify(savedProvider);
      if (!r.saved_only) modelSharedBaseline = JSON.stringify(sharedSnapshot);
      updateSidebar();
      (r.warnings || []).forEach((w) => toast(w, true));
      toast(r.saved_only && sharedWasDirty && sharedUnchanged && providerUnchanged
        ? "接口已保存；权限和高级设置还未保存。" : "已保存提交的设置；新的修改仍在表单中，尚未保存。", true);
      return;
    }
    if (r.saved_only) {
      // 只保存：现在用的不变，留在设置页（新加的接口这时才有正式的 id）
      updateSidebar();
      fillSettings(true);
      if (r.provider && providerById(r.provider)) selectProvider(r.provider, true);
      (r.warnings || []).forEach((w) => toast(w, true));
      toast(`已保存“${providerName(r.provider)}”。当前仍在使用 ${state.settings.model}。`);
      return;
    }
    updateSidebar();
    fillSettings(true);
    $("#welcome").hidden = true;
    (r.warnings || []).forEach((w) => toast(w, true));
    if (!(r.warnings || []).length) toast((stay ? "已保存" : "已保存，可以开始对话了") + laterNote(r));
    if (!stay) { showView("chat"); setMode("chat"); }
  } catch (e) {
    const definite = e && typeof e.status === "number" && e.status >= 400 && e.status < 500;
    if (definite) {
      modelSettingsUncertain = false; modelSettingsChecked = false;
      modelSettingsStatus(`保存失败：${e.message}；请核对后直接重试。`);
      toast(`保存失败：${e.message}`, true);
    } else {
      modelSettingsMarkUncertain();
      toast(`模型设置结果未确认：${e.message}；请核对后再操作。`, true);
    }
  } finally {
    modelSettingsPending = false; modelSettingsControls();
  }
}

$("#fetch-models").addEventListener("click", () => fetchModels(false));
$("#delete-provider").addEventListener("click", async () => {
  if (modelSettingsPending || modelSettingsUncertain || modelSwitchPending || modelSwitchUncertain || mgBusy || mgSaveUncertain) return;
  const p = providerById(selectedProvider);
  if (!p || !p.user || !confirm(`删除“${p.name}”？未被其他接口或当前模型使用的 Key 也会删除。${modelSettingsDirty() ? "未保存的模型和权限设置也会丢弃。" : ""}`)) return;
  modelSettingsOperation = "delete"; modelSettingsPreviousProviders = new Set(state.providers.map(p => p.id));
  modelSettingsPending = true; modelSwitchRevision++; modelSettingsControls();
  try {
    const r = await api(`/api/providers/${encodeURIComponent(p.id)}`, null, "DELETE", 15000);
    if (!r || !r.state || !r.state.settings || !r.state.settings.permissions || !Array.isArray(r.state.providers)) throw new Error("状态不完整");
    state = r.state; lib = null; updateSidebar(); fillSettings(true); toast(`已删除“${p.name}”`);
  } catch (e) {
    if (e.status === 409) toast(e.message, true);
    else { modelSettingsMarkUncertain(); toast("删除结果未确认，请核对后再操作。", true); }
  } finally { modelSettingsPending = false; modelSettingsControls(); }
});

$("#test-btn").addEventListener("click", testConnection);
$("#save-btn").addEventListener("click", () => saveSettings());
$("#save-only-btn").addEventListener("click", () => saveSettings(true, false));
async function savePermissionsSettings() {
  if (modelSettingsPending || modelSettingsUncertain || modelSwitchPending || modelSwitchUncertain || mgBusy || mgSaveUncertain) return;
  const snapshot = modelSharedForm();
  const stall = Math.max(3, Math.min(60, parseInt(snapshot["p-stall"], 10) || 10));
  const rate = ["fast", "normal", "slow", "off"].includes(snapshot["p-evolve"]) ? snapshot["p-evolve"] : "fast";
  const body = {
    permissions: { allow_shell: snapshot["p-shell"], allow_skill_scripts: snapshot["p-skill-scripts"],
      allow_read_outside_root: snapshot["p-read-out"], allow_write_outside_root: snapshot["p-write-out"] },
    verify: snapshot["p-verify"], stall_minutes: stall, evolve_rate: rate,
  };
  modelSettingsOperation = "permissions";
  modelSettingsPending = true; modelSwitchRevision++; modelSettingsControls();
  try {
    const result = await api("/api/permissions/settings", body, undefined, 15000);
    if (!result || result.ok !== true || !result.state?.settings?.permissions || !Array.isArray(result.state.providers)) throw new Error("状态不完整");
    state = result.state; updateSidebar(); updateSwitcher();
    // 只更新此次提交字段的基准：模型、Key、温度及提交后新编辑均保留。
    const baseline = modelSharedBaseline === null ? snapshot : JSON.parse(modelSharedBaseline);
    for (const id of ["p-shell", "p-skill-scripts", "p-read-out", "p-write-out", "p-verify"]) baseline[id] = snapshot[id];
    baseline["p-stall"] = String(stall); baseline["p-evolve"] = rate;
    if ($("#p-stall").value === snapshot["p-stall"]) $("#p-stall").value = String(stall);
    if ($("#p-evolve").value === snapshot["p-evolve"]) $("#p-evolve").value = rate;
    modelSharedBaseline = JSON.stringify(baseline);
    toast("权限和任务设置已保存" + laterNote(result));
  } catch (_) {
    modelSettingsMarkUncertain();
    toast("权限和任务设置结果未确认，请核对后再操作。", true);
  } finally {
    modelSettingsPending = false; modelSettingsControls();
  }
}
$("#perm-save").addEventListener("click", savePermissionsSettings);

// ---------- 画画（硅基流动 Kolors） ----------
// ---------- 工作文件夹（12-06 他：“工作区是默认的改不了，所有文件都混在一起”）----------
// 选文件夹：远黛自己的窗口里用它的选择框（pywebview），浏览器 / Edge 应用窗口里让程序弹系统的；都不行就直接填路径
let wsNow = null, wsPathDirty = false, wsPathRevision = 0, wsTidyRevision = 0, wsTidyDirty = false;
let wsPending = 0, wsPicking = false, wsTidying = false, wsOpening = false, wsLoadRevision = 0, wsQueue = Promise.resolve();
let wsUncertain = false, wsChecking = false, wsTidyUncertain = false;
function wsTidyControls(busy) {
  const blocked = busy || wsUncertain || wsChecking;
  for (const id of ["ws-save", "ws-pick", "ws-reset", "ws-tidy", "ws-open"]) $("#" + id).disabled = blocked;
  $("#ws-open").disabled = blocked || wsOpening;
  $("#ws-pick").disabled = blocked || wsPicking;
  $("#ws-tidy-now").disabled = blocked || wsTidyUncertain;
  $("#ws-check").hidden = !wsUncertain; $("#ws-check").disabled = wsChecking || !!wsPending || wsTidying;
  $("#ws-tidy-reviewed").hidden = !wsTidyUncertain; $("#ws-tidy-reviewed").disabled = busy || wsChecking || wsUncertain;
}
function wsShow(w, acceptPath = false, acceptTidy = false) {
  wsNow = w;
  const input = $("#ws-path");
  if (!wsPathDirty || acceptPath) input.value = w.path;
  wsPathDirty = input.value.trim() !== w.path;
  $("#ws-save").hidden = !wsPathDirty;
  $("#ws-reset").hidden = !!w.is_default;
  if (!wsTidyDirty || acceptTidy) { $("#ws-tidy").checked = !!w.tidy; wsTidyDirty = false; }
  const where = w.is_default ? "当前使用默认位置。"
                             : `默认位置是 ${w.default}。`;
  $("#ws-note").textContent = w.project
    ? "这是 Git 仓库，文件按项目结构存放。" + (w.is_default ? "" : ` 默认位置：${w.default}。`)
    : where + (w.folders ? `里面有 ${w.folders} 个文件夹。` : "");
  const box = $("#ws-loose");
  box.hidden = !(w.loose > 0);
  if (w.loose > 0) {
    const names = (w.loose_names || []).join("、");
    $("#ws-loose-text").textContent = `最外层散着 ${w.loose} 个文件（${names}${w.loose > (w.loose_names || []).length ? "……" : ""}）。` +
      "可以按修改日期收进“之前散放的文件”，会留一份整理记录写明每个文件搬到了哪。";
  }
}
async function loadWorkspace() {
  const revision = ++wsLoadRevision;
  try {
    const w = await api("/api/workspace");
    if (revision === wsLoadRevision && !wsPending && !wsTidying && !wsUncertain && !wsChecking) wsShow(w);
  } catch (_) { /* 老程序没有这个接口 */ }
}
function wsSave(body, done) {
  if (wsUncertain || wsChecking) { $("#ws-msg").textContent = "上次保存结果未确认，请先重新读取文件夹设置。"; return Promise.resolve(); }
  if (wsTidying) {
    if ("tidy" in body && wsNow) { $("#ws-tidy").checked = !!wsNow.tidy; wsTidyDirty = false; }
    $("#ws-msg").textContent = "正在整理文件，请等完成后再更改工作文件夹。";
    return Promise.resolve();
  }
  const pathRevision = wsPathRevision, tidyRevision = wsTidyRevision, hadPathDraft = wsPathDirty;
  wsPending++; wsLoadRevision++;
  const operation = wsQueue.then(async () => {
    const msg = $("#ws-msg");
    if (wsUncertain) { msg.textContent = "之前的保存结果未确认，排队的修改没有发送；请重新读取后检查草稿。"; return; }
    msg.textContent = "正在保存…"; msg.className = "test-result";
    try {
      const r = await api("/api/workspace", body, undefined, 15000);
      if (!r || typeof r.path !== "string" || typeof r.tidy !== "boolean") throw new Error("返回的文件夹状态不完整");
      const pathAccepted = pathRevision === wsPathRevision && ("path" in body || (body.reset && !hadPathDraft));
      const tidyAccepted = "tidy" in body && tidyRevision === wsTidyRevision;
      wsShow(r, pathAccepted, tidyAccepted);
      if (state && state.settings) state.settings.working_dir = r.path;
      msg.textContent = (done ? done + (r.applied === false ? `（${AFTER_TURN}）` : "") : "") +
        (wsPathDirty ? " 输入的新路径还未使用。" : "");
      msg.className = "test-result ok";
    } catch (_) {
      wsUncertain = true; msg.textContent = "保存结果未确认，输入和开关状态已保留；请重新读取并核对。"; msg.className = "test-result err";
      wsTidyControls(false);
    }
  }).finally(() => { wsPending--; wsTidyControls(wsTidying); });
  wsQueue = operation.catch(() => {});
  return operation;
}
async function wsPick() {
  if (wsUncertain || wsChecking) { $("#ws-msg").textContent = "上次保存结果未确认，请先重新读取文件夹设置。"; return; }
  if (wsTidying) { $("#ws-msg").textContent = "正在整理文件，请等完成后再选择文件夹。"; return; }
  const start = $("#ws-path").value.trim() || (wsNow && wsNow.path) || "";
  const btn = $("#ws-pick"), revision = wsPathRevision;
  btn.disabled = true; wsPicking = true;
  try {
    let path = null;
    const win = window.pywebview && window.pywebview.api;
    if (win && typeof win.pick_folder === "function") {
      try { path = await win.pick_folder(start); } catch (_) { path = null; }
    }
    if (path === null) {
      const r = await api("/api/workspace/pick", { start });
      if (r.why) {
        hintToast(r.why);
        $("#ws-path").focus();
        return;
      }
      path = r.path;
    }
    if (!path) return;                        // 点了取消
    if (revision !== wsPathRevision) { $("#ws-msg").textContent = "选择期间路径已修改，保留了新的输入；所选文件夹未使用。"; return; }
    if (wsPathDirty && !confirm("使用所选文件夹会替换尚未使用的路径，确定吗？")) return;
    $("#ws-path").value = path; wsPathRevision++; wsPathDirty = !wsNow || path.trim() !== wsNow.path;
    $("#ws-save").hidden = !wsPathDirty;
    await wsSave({ path }, "工作文件夹已保存");
  } catch (e) {
    toast(e.message, true);
  } finally {
    wsPicking = false; wsTidyControls(wsTidying);
  }
}
$("#ws-check").addEventListener("click", async () => {
  if (!wsUncertain || wsChecking || wsPending || wsTidying) return;
  wsChecking = true; wsLoadRevision++; wsTidyControls(false); $("#ws-msg").textContent = "正在读取文件夹设置…";
  try {
    const w = await api("/api/workspace", undefined, undefined, 15000);
    if (!w || typeof w.path !== "string" || typeof w.tidy !== "boolean") throw new Error("状态不完整");
    wsShow(w); if (state && state.settings) state.settings.working_dir = w.path;
    wsUncertain = false;
    $("#ws-msg").textContent = `此刻使用的文件夹：${w.path}；输入和未确认的开关修改仍保留。之前的请求若仍在处理中，设置可能再次变化。`;
  } catch (e) {
    $("#ws-msg").textContent = `读取失败：${e.message}；文件夹状态仍未确认，请稍后重试。`;
    toast(e.message, true);
  }
  finally { wsChecking = false; wsTidyControls(false); }
});
$("#ws-tidy-reviewed").addEventListener("click", () => {
  if (wsTidying || wsUncertain || wsChecking) return;
  wsTidyUncertain = false; wsTidyControls(false);
  $("#ws-msg").textContent = "请根据检查到的文件状态决定是否再次整理；之前的请求仍可能继续。";
  $("#ws-tidy-now").focus();
});
$("#ws-pick").addEventListener("click", wsPick);
$("#ws-path").addEventListener("input", () => {
  wsPathRevision++;
  wsPathDirty = !wsNow || $("#ws-path").value.trim() !== wsNow.path;
  $("#ws-save").hidden = !wsPathDirty;
});
$("#ws-path").addEventListener("keydown", (e) => { if (e.key === "Enter" && !$("#ws-save").hidden) $("#ws-save").click(); });
$("#ws-save").addEventListener("click", () => wsSave({ path: $("#ws-path").value.trim() }, "工作文件夹已保存"));
$("#ws-reset").addEventListener("click", () => {
  if (!wsNow || !confirm(`换回默认位置 ${wsNow.default}？现在这个文件夹里的文件不会动。`)) return;
  wsSave({ reset: true }, "换回默认位置了");
});
$("#ws-tidy").addEventListener("change", (e) => {
  wsTidyRevision++; wsTidyDirty = true;
  wsSave({ tidy: e.target.checked }, e.target.checked ? "以后每件事一个文件夹" : "关掉了");
});
$("#ws-open").addEventListener("click", async () => {
  if (wsOpening || wsTidying || wsUncertain || wsChecking) return;
  wsOpening = true; wsTidyControls(wsTidying);
  try {
    const r = await api("/api/workspace/open", {});
    if (!r.ok) toast(`打不开，位置是：${r.path}`, true);
  } catch (e) { toast(e.message, true); }
  finally { wsOpening = false; wsTidyControls(wsTidying); }
});
$("#ws-tidy-now").addEventListener("click", async () => {
  if (!wsNow || wsTidying || wsUncertain || wsChecking || wsTidyUncertain) return;
  if (wsPending || wsPicking) { $("#ws-msg").textContent = "请等文件夹设置或选择完成后再整理。"; return; }
  const path = wsNow.path;
  const draftNote = wsPathDirty ? "\n输入框中的新路径尚未使用，本次不会整理那里。" : "";
  if (!confirm(`整理当前工作文件夹：${path}\n把最外层散着的 ${wsNow.loose} 个文件按修改日期收进“之前散放的文件”？\n会留一份“整理记录.txt”写明每个文件搬到了哪。${draftNote}`)) return;
  wsTidying = true; wsLoadRevision++; wsTidyControls(true);
  $("#ws-msg").textContent = "正在整理当前工作文件夹…";
  try {
    const r = await api("/api/workspace/tidy", { expected_path: path });
    wsShow(r.state);
    if (r.why) { $("#ws-msg").textContent = r.why; hintToast(r.why); }
    else {
      const text = `已整理 ${r.moved} 个文件` + (r.skipped ? `；跳过 ${r.skipped} 个使用中的文件（${(r.skipped_names || []).join("、")}）` : "");
      $("#ws-msg").textContent = text; toast(text);
    }
  } catch (e) {
    if (e.status !== 409) wsTidyUncertain = true;
    const text = e.status === 409 ? e.message : `整理结果未能确认：${e.message}。请先检查文件夹，再决定是否重试；之前的请求可能仍在处理。`;
    $("#ws-msg").textContent = text; toast(text, true);
  } finally { wsTidying = false; wsTidyControls(false); }
});

let paintReady = false, paintKeyPending = false, paintTestPending = false, paintTestUncertain = false, paintLoadRevision = 0, paintEditRevision = 0, paintPromptBaseline = "";
const paintDrafts = new Map(), paintUncertain = new Set(), paintNotices = new Map(), paintKnown = new Map();
function paintControls() {
  document.querySelectorAll("#paint-services .paint-key-save").forEach((b) => {
    b.disabled = paintKeyPending || paintTestPending || paintUncertain.has(b.dataset.service) || b.dataset.unavailable === "1";
  });
  $("#paint-test").disabled = !paintReady || paintKeyPending || paintTestPending || paintDrafts.size > 0 || paintUncertain.size > 0 || paintTestUncertain;
  $("#paint-test-reviewed").hidden = !paintTestUncertain;
}
async function loadPaint() {
  const request = ++paintLoadRevision;
  try {
    const info = await api("/api/paint");
    if (request === paintLoadRevision && !paintKeyPending && !paintTestPending) showPaint(info);
  } catch (e) { if (request === paintLoadRevision) $("#paint-status").textContent = "看不了：" + e.message; }
}
function showPaint(p) {
  const box = $("#paint-services"), active = document.activeElement;
  const focusId = box.contains(active) && active.matches("input[data-service]") ? active.dataset.service : null;
  const start = focusId ? active.selectionStart : null, end = focusId ? active.selectionEnd : null;
  const services = [...(p.services || [])];
  for (const s of services) paintKnown.set(s.id, s);
  for (const id of new Set([...paintDrafts.keys(), ...paintUncertain])) if (!services.some((s) => s.id === id) && paintKnown.has(id)) services.push({ ...paintKnown.get(id), unavailable: true });
  box.innerHTML = "";
  for (const s of services) {
    const row = el("div", "field paint-service");
    const head = el("span"); head.textContent = s.name + " ";
    const state = el("small", "test-result " + (s.problem || s.unavailable ? "err" : s.has_key ? "ok" : ""));
    state.textContent = s.unavailable ? "服务暂未列出" : s.problem ? "暂时不能用" : s.has_key ? "已填 Key" : "没填 Key";
    head.append(state);
    const link = el("a"); link.href = s.key_url; link.target = "_blank"; link.rel = "noopener"; link.textContent = "去拿 Key";
    head.append(link);
    const note = el("small", "hint"); note.textContent = s.unavailable ? "请复制保管未保存的 Key，重新读取服务状态后再操作。" : (s.problem || s.note);
    const line = el("div", "test-row");
    const input = el("input"); input.type = "password"; input.autocomplete = "off"; input.dataset.service = s.id;
    input.placeholder = s.has_key ? "已填好；要换就粘贴新的" : `粘贴${s.name.split(" ")[0]}的 Key`;
    input.setAttribute("aria-label", s.name + " 的 Key"); input.value = paintDrafts.get(s.id) || "";
    input.addEventListener("input", () => { if (input.value) paintDrafts.set(s.id, input.value); else paintDrafts.delete(s.id); paintEditRevision++; paintControls(); });
    const save = el("button", "ghost small paint-key-save", "保存"); save.type = "button"; save.dataset.service = s.id; save.dataset.unavailable = s.unavailable ? "1" : "0";
    const review = el("button", "ghost small", "已检查设置，继续编辑"); review.type = "button"; review.hidden = !paintUncertain.has(s.id);
    const feedback = el("small", "hint paint-key-status", paintNotices.get(s.id) || ""); feedback.setAttribute("role", "status"); feedback.setAttribute("aria-live", "polite");
    review.addEventListener("click", () => {
      paintUncertain.delete(s.id); paintNotices.set(s.id, "请检查已保存的 Key 后，再决定是否保存当前编辑。");
      feedback.textContent = paintNotices.get(s.id); review.hidden = true; paintControls(); input.focus();
    });
    save.addEventListener("click", async () => {
      if (paintKeyPending || paintTestPending || paintUncertain.has(s.id) || s.unavailable) return;
      const raw = input.value, key = raw.trim();
      if (!key) { hintToast("先粘贴 Key"); return; }
      paintKeyPending = true; paintLoadRevision++; paintControls(); feedback.textContent = "正在保存…";
      try {
        const info = await api("/api/paint/key", { service: s.id, api_key: key });
        if (paintDrafts.get(s.id) === raw) paintDrafts.delete(s.id);
        paintNotices.set(s.id, paintDrafts.has(s.id) ? "之前的 Key 已保存，当前编辑尚未保存。" : "已保存。");
        showPaint(info);
      } catch (e) {
        paintUncertain.add(s.id); paintNotices.set(s.id, "保存结果未确认，当前编辑仍保留。请先检查设置后再决定是否重试。");
        feedback.textContent = paintNotices.get(s.id); review.hidden = false;
      } finally { paintKeyPending = false; paintControls(); }
    });
    line.append(input, save, review); row.append(head, note, line, feedback); box.append(row);
    if (focusId === s.id) { input.focus({ preventScroll: true }); if (start !== null) input.setSelectionRange(start, end); }
  }
  const usable = (p.services || []).filter((s) => s.has_key && !s.problem);
  $("#paint-status").textContent = usable.length ? `已配置${usable[0].name}，实际可用性请通过试画确认${p.drawn ? `；本次已画 ${p.drawn} 张` : ""}。`
    : p.ready ? "已填 Key 的服务暂时不能用，请查看上方原因。" : "尚未配置图像服务，请至少填写一个 Key。";
  paintReady = !!p.ready; paintControls();
}
for (const id of ["paint-prompt", "paint-size"]) {
  $("#" + id).addEventListener("input", () => { paintEditRevision++; });
  $("#" + id).addEventListener("change", () => { paintEditRevision++; });
}
$("#paint-test-reviewed").addEventListener("click", () => {
  paintTestUncertain = false; paintControls();
  $("#paint-msg").textContent = "请检查已生成的图片和服务账单后，再决定是否重试。";
});
$("#paint-test").addEventListener("click", async () => {
  if (!paintReady || paintKeyPending || paintTestPending || paintTestUncertain || paintDrafts.size || paintUncertain.size) return;
  const msg = $("#paint-msg"), revision = paintEditRevision;
  const body = { prompt: $("#paint-prompt").value, size: $("#paint-size").value };
  const say = (text, cls = "") => { msg.textContent = text; msg.className = "test-result " + cls; };
  paintTestPending = true; paintLoadRevision++; paintControls(); $("#paint-out").hidden = true; say("正在画，十几秒…");
  try {
    const r = await api("/api/paint/test", body);
    if (!r.ok) { say(r.error, "err"); return; }
    paintPromptBaseline = body.prompt;
    const earlier = revision !== paintEditRevision ? "图片已生成，使用的是修改前的设置和描述。" : "图片已生成";
    say(`${earlier}（${r.service_name}，${r.size}，${r.seconds} 秒${r.switched ? "；硅基流动不能用，换了魔搭" : ""}）`, "ok");
    $("#paint-out").href = $("#paint-img").src = "/api/media/" + r.file; $("#paint-out").hidden = false;
  } catch (e) { paintTestUncertain = true; say("试画结果未确认，可能已经生成或产生费用。请检查后再决定是否重试。", "err"); }
  finally { paintTestPending = false; paintControls(); loadPaint(); }
});
$("#f-temperature").addEventListener("input", (e) => { $("#temp-value").textContent = e.target.value; });
$("#toggle-key").addEventListener("click", () => {
  const i = $("#f-api-key");
  i.type = i.type === "password" ? "text" : "password";
  $("#toggle-key").textContent = i.type === "password" ? "显示" : "隐藏";
});
$("#p-shell").addEventListener("change", (e) => {
  if (e.target.checked && !confirm("允许远黛在工作目录下执行系统命令？")) e.target.checked = false;
});

// ================================================================ 对话
const TOOL_LABELS = {
  read_file: "读取文件", write_file: "写入文件", make_document: "生成文档", list_files: "查看目录", search_files: "搜索文件",
  run_command: "执行命令", start_command: "后台运行命令", check_command: "看后台命令", stop_command: "结束后台命令", web_search: "联网搜索", web_fetch: "打开网页", research: "派出去查",
  load_skill: "使用 Skill", read_skill_file: "读取 Skill 资料", save_skill: "保存新 Skill",
  look_at_image: "看图",
  list_ventures: "看自己的项目", start_venture: "开始自己的项目", venture_control: "处理项目",
  remember: "记住", correct_memory: "更正记忆", update_plan: "更新计划", record_check: "记下验收结果",
  workbench_finish: "检查并合并副本", workbench_discard: "扔掉副本",
};
// 验收（planning.py）：她定的验收条件和验的结果
const CHECK_MARK = { pending: "○", pass: "✓", fail: "✗", cant: "？", unverified: "○" };
const CHECK_TEXT = { pending: "待验证", pass: "通过", fail: "未通过", cant: "无法验证", unverified: "修改后未复验" };
const PLAN_MARK = { pending: "○", in_progress: "▶", done: "✓", dropped: "✗" };
const PLAN_TEXT = { pending: "待做", in_progress: "进行中", done: "完成", dropped: "放弃" };

// 她的计划（多步骤任务时才有）：每次更新都换成最新的一份，放在当前进度的位置
// 界面 F（曦光 v5）：每一步前面一颗星——做完的是主色、在做的慢慢转、没做的很淡；底下一条进度条，末端一颗星，
// 她还在做的时候进度条呼吸、流光（live），做完就静下来
function planBox(p, live) {
  const box = el("div", "plan x-plan" + (live ? " live" : ""));
  const kept = (p.steps || []).filter((s) => s.status !== "dropped");
  const done = kept.filter((s) => s.status === "done").length;
  const head = el("div", "p-title", "任务计划");
  if ((p.version || 1) > 1) head.append(el("small", "p-ver", `第 ${p.version} 版`));
  if (kept.length) head.append(el("span", "p-count", `${done} / ${kept.length}`));
  box.append(head);
  if (p.reason) box.append(el("div", "p-reason", "调整原因：" + p.reason));
  if ((p.requirements || []).length) {
    box.append(el("div", "p-label", "要求"));
    const ul = el("ul");
    p.requirements.forEach((r) => ul.append(el("li", "", r)));
    box.append(ul);
  }
  if ((p.steps || []).length) {                    // 一颗颗星就是步骤，不再写“步骤：”
    const ul = el("ul");
    p.steps.forEach((s) => {
      const li = el("li", "p-step " + s.status);
      li.append(el("span", "p-mark"), el("span", "p-text", s.text));
      li.title = PLAN_TEXT[s.status] || "";
      li.dataset.mark = PLAN_MARK[s.status] || "○";          // 读屏 / 复制时还看得出状态
      ul.append(li);
    });
    box.append(ul);
  }
  if ((p.checks || []).length) {
    box.append(el("div", "p-label", "验收条件"));
    const ul = el("ul");
    p.checks.forEach((c) => {
      const st = c.status === "pass" && c.stale ? "unverified" : c.status;
      const li = el("li", "check " + st, `${CHECK_MARK[st] || "○"} ${c.text}`);
      li.title = (CHECK_TEXT[st] || "") + (c.how ? " · 验证方式：" + c.how : "") + (c.evidence ? " · 依据：" + c.evidence : "");
      ul.append(li);
    });
    box.append(ul);
  }
  if (kept.length) box.append(taskBar({ done, total: kept.length, now: kept.some((s) => s.status === "in_progress") }, live));
  return box;
}
// 进度条（界面 F）：一条地平线颜色的细线，末端一颗星；live = 她正在做（呼吸 + 流光），否则静止、淡一点
function taskBar(st, live) {
  const bar = el("div", "x-bar" + (live ? " live" : ""));
  const part = st.total ? (st.done + (live && st.now ? 0.5 : 0)) / st.total : 0;
  const fill = el("b");
  fill.style.width = `${Math.max(3, Math.min(100, Math.round(part * 100)))}%`;
  bar.append(fill);
  bar.setAttribute("role", "progressbar");
  bar.setAttribute("aria-valuemin", "0"); bar.setAttribute("aria-valuemax", String(st.total)); bar.setAttribute("aria-valuenow", String(st.done));
  bar.setAttribute("aria-label", `做完 ${st.done} 步，共 ${st.total} 步`);
  return bar;
}

// 验收单：跟在回答下面，每条 ✓/✗ + 她看到的原文（和截图），点开看。2026-12-03 他要“像 Antigravity 那样能反复验证的一整套”
function checksCard(checks) {
  const d = el("details", "checks-card");
  const n = checks.length, ok = checks.filter((c) => c.status === "pass").length;
  d.append(el("summary", "", `验收通过 ${ok}/${n} 项`));
  if (ok < n) d.open = true;                       // 有没过 / 没验成的：直接摊开给他看
  const ul = el("ul");
  for (const c of checks) {
    const li = el("li", "check " + c.status);
    li.append(el("span", "c-mark", CHECK_MARK[c.status] || "○"));
    if (c.auto) li.append(el("span", "c-auto", "自动检查"));
    li.append(el("span", "c-text", c.text), el("span", "c-state", CHECK_TEXT[c.status] || ""));
    if (c.ran) li.append(el("div", "c-ran", `${c.ran.command} · ` + (c.ran.exit == null ? "未返回退出码" : `退出码 ${c.ran.exit}`)));
    if (c.evidence) li.append(el("div", "c-evidence", c.evidence));
    if (c.image) {
      const a = el("a", "tool-shot"); a.href = "/api/media/" + c.image; a.target = "_blank"; a.rel = "noopener";
      const img = el("img"); img.src = a.href; img.alt = "验收截图"; img.loading = "lazy";
      a.append(img); li.append(a);
    }
    ul.append(li);
  }
  d.append(ul);
  return d;
}
let running = false;

function hideEmpty() { $("#empty").hidden = true; }
// 跟着最新的走（12-04 他说：往上翻着看的时候，新的输出 / 步骤一来就被拽回底部）。
// 同一段对话切页沿用阅读位置；发消息、换对话和点“回到最新”才主动跟到底。
let followLatest = true;
function resumeReading() {
  $("#input").focus({preventScroll:true});
  if (followLatest) scrollDown();
  scheduleTableScrollHints();
}
function nearBottom(m) { return m.scrollHeight - m.scrollTop - m.clientHeight < 80; }
function scrollDown(force) {
  const m = $("#messages");
  if (force !== true && !followLatest) { showToLatest(true); return; }
  m.scrollTop = m.scrollHeight;
  followLatest = true;
  showToLatest(false);
}
function showToLatest(on) {
  const b = $("#to-latest");
  if (b) b.hidden = !on;
}
$("#messages").addEventListener("scroll", () => {
  if (!$("#messages").clientHeight) return;
  followLatest = nearBottom($("#messages"));
  if (followLatest) showToLatest(false);
}, { passive: true });
$("#to-latest").addEventListener("click", () => scrollDown(true));

function fileRel(f) {
  // 存好的文件路径 → /api/files/ 后面那段（日期/文件名）
  const parts = String((f && (f.rel || f.path)) || "").split(/[\\/]/);
  return parts.slice(-2).map(encodeURIComponent).join("/");
}
function fileChip(f, tag) {
  const a = el(tag || "a", "msg-file" + (f.error ? " neg" : ""));
  if (!tag) { a.href = "/api/files/" + fileRel(f); a.target = "_blank"; a.rel = "noopener"; }
  a.append(el("span", "msg-file-ico", (String(f.name).split(".").pop() || "").slice(0, 4).toUpperCase() || "FILE"));
  const t = el("span", "msg-file-text");
  t.append(el("span", "msg-file-name", f.name), el("small", "", f.error ? "读不了" : (f.summary || f.size_text || "")));
  a.append(t);
  if (f.error) a.title = f.error;
  return a;
}

function addUser(text, isVoice, images, files) {
  hideEmpty();
  const row = el("div", "msg user");
  if (files && files.length) {
    // 他发的文件：文件名卡片排在话的上面，点开是原文件
    const box = el("div", "msg-images msg-files");
    for (const f of files) box.append(fileChip(f));
    row.append(box);
  }
  if (images && images.length) {
    // 他发的图：小图排在话的上面，点开看大图
    const box = el("div", "msg-images");
    for (const im of images) {
      const name = typeof im === "string" ? im : im.name;
      const a = el("a", "msg-image"); a.href = "/api/media/" + name; a.target = "_blank"; a.rel = "noopener";
      const img = el("img"); img.src = a.href; img.alt = "发给远黛的图片"; img.loading = "lazy";
      if (im && im.seen) a.title = "识别结果：" + im.seen;
      a.append(img); box.append(a);
    }
    row.append(box);
  }
  row.append(el("div", "bubble" + (isVoice ? " voice" : ""), text));
  $("#messages").append(row);
  scrollDown(true);                       // 他刚说的话：回到最新
  return row;
}

// 电话里那句按上下文听懂过（hearing.py）：气泡里是听懂的，下面小字留着识别原样转出来的
function markHeard(row, raw) {
  if (!row || !raw) return;
  let note = row.querySelector(".heard-raw");
  if (!note) { note = el("div", "meta heard-raw"); row.append(note); }
  note.textContent = "识别原文：" + raw;
  note.title = "识别原文；上面是按上下文修正后的";
}

function addAssistant(answerText, isErr, media) {
  hideEmpty();
  const row = el("div", "msg assistant");
  row.append(el("div", "who", "远黛"));
  const steps = el("div", "steps");
  row.append(steps);
  $("#messages").append(row);
  const turn = { row, steps, tools: {} };
  if (answerText !== undefined) setAnswer(turn, answerText, isErr, media);
  return turn;
}

// 她在想的时候：小曦（图标里的小精灵）在打字的位置晃，旁边一句“远黛正在想…”
function setThinking(turn, on) {
  // 已经在最后显示着：不重建（每来一个事件都重建，小曦的动画每次从头来，等得久时一抽一抽的）
  if (on && turn.thinking && turn.row.lastElementChild === turn.thinking) { stageThinking(true); return; }
  if (turn.thinking) { turn.thinking.remove(); turn.thinking = null; }
  if (on) {
    turn.thinking = el("div", "thinking");
    const xi = el("img", "xi"); xi.src = xiIcon(); xi.alt = "";
    turn.thinking.append(xi, el("span", "", turn.draft && !turn.draft.frozen ? "远黛正在写…" : "远黛正在想…"));
    turn.row.append(turn.thinking);
  }
  stageThinking(on);
}

// 没做成时：一句人话的原因 + 能做什么；接口原样返回的英文 / JSON 收进“原始信息”，需要时再点开
function renderError(box, text) {
  const src = (text || "").trim();
  const cut = src.indexOf("\n\n");
  let head = cut >= 0 ? src.slice(0, cut) : src;
  const rest = cut >= 0 ? src.slice(cut + 2).trim() : "";
  let raw = "";
  const k = head.indexOf("原始信息：");
  if (k >= 0) { raw = head.slice(k + 5).trim(); head = head.slice(0, k).trim(); }
  const title = el("div", "err-title", /停止|停下/.test(head) ? "已停止" : "未完成");
  box.append(title, el("div", "err-why", head || "未提供错误原因"));
  if (rest) {
    const r = el("div", "err-rest");
    r.innerHTML = renderMarkdown(rest);
    box.append(r);
  }
  if (raw) {
    const d = el("details", "err-raw");
    d.append(el("summary", "", "原始信息"), el("code", "", raw));
    box.append(d);
  }
  if (/Key|模型|接口/.test(head) && !/停止|停下/.test(head)) {
    const go = el("button", "ghost small err-go", "打开模型设置");
    go.type = "button";
    go.addEventListener("click", () => showView("settings", "model"));
    errActs(box).append(go);
  }
}
// 没做成那张卡片底部的一排按钮（“继续这个任务”“打开模型设置”放在一起，不要一个在卡里一个在卡外）
function errActs(box) {
  let row = box.querySelector(":scope > .err-acts");
  if (!row) { row = el("div", "err-acts"); box.append(row); }
  return row;
}
function addResumeButton(turn, status, taskId, goal) {
  const b = el("button", "primary small resume-btn", status === "partial" ? "继续未完成的步骤" : "继续任务");
  b.type = "button"; b.disabled = taskResumePending || taskResumeUncertain;
  b.addEventListener("click", () => resumeTask(taskId, goal));
  const card = [...turn.row.querySelectorAll(":scope > .answer.err")].pop();
  if (card) errActs(card).prepend(b); else turn.row.append(b);
}
function setAnswer(turn, text, isErr, media) {
  media = (!isErr && media) || {};
  const part = !!(media.voice && media.voice.file && media.voice.part);
  if (media.voice && media.voice.file) {
    // 她发的语音条：像聊天软件里那样一条能点开听的语音，下面“转文字”能看她说了什么。
    // part：办事的长回答，语音只说了开头的结论，全文照常显示在下面
    turn.row.append(voiceNote(media.voice, part ? (media.voice.said || "") : text));
  }
  if (part || (!(media.voice && media.voice.file) && (isErr || text || !(media.sticker || media.image || media.song)))) {
    const a = el("div", "answer" + (isErr ? " err" : ""));
    if (isErr) renderError(a, text || "（没有回答）");
    else a.innerHTML = renderMarkdown(text || "（没有回答）");
    turn.row.append(a);
    scheduleTableScrollHints();
  }
  if (media.voice_failed) {
    const why = el("details", "voice-failure");
    why.append(el("summary", "", "语音生成失败，已改用文字"), el("div", "", media.voice_failed));
    turn.row.append(why);
  }
  if (media.song && media.song.file) {
    // 她唱的歌（singer.py）：带伴奏、几十秒，用能拖进度的播放器（语音条那种点一下从头放的不合适）
    const box = el("div", "song-card");
    box.append(el("div", "song-title", "♪ 远黛唱的歌" + (media.song.seconds ? " · " + Math.round(media.song.seconds) + " 秒" : "")));
    const audio = el("audio"); audio.controls = true; audio.preload = "metadata"; audio.src = "/api/media/" + media.song.file;
    audio.addEventListener("play", () => { if (playingNote && playingNote !== audio) playingNote.pause(); playingNote = audio; });
    box.append(audio); turn.row.append(box);
  }
  if (media.image && media.image.file) {
    const box = el("div", "msg-images her-images");
    const link = el("a", "msg-image"); link.href = "/api/media/" + media.image.file; link.target = "_blank"; link.rel = "noopener";
    const img = el("img"); img.src = link.href; img.alt = "远黛发的图片"; img.loading = "lazy";
    img.addEventListener("load", () => scrollDown(), { once: true });
    link.append(img); box.append(link); turn.row.append(box);
  }
  if (media.sticker && media.sticker.file) {
    const img = el("img", "sticker"); img.src = "/api/stickers/" + encodeURIComponent(media.sticker.file);
    img.alt = media.sticker.desc || "表情包"; img.title = media.sticker.desc || "";
    img.addEventListener("load", () => scrollDown(), { once: true });
    turn.row.append(img);
  }
  if (!isErr && text) setSubtitle(text, media);
  scrollDown();
}

// 语音条：点一下播放 / 停，长度跟着秒数变；“转文字”展开她说的话
let playingNote = null;
function voiceNote(v, text) {
  const box = el("div", "voice-note");
  const btn = el("button", "vn-play");
  btn.type = "button";
  const secs = Math.max(1, Math.round(v.seconds || 0));
  btn.style.width = Math.min(260, 90 + secs * 6) + "px";
  const wave = el("span", "vn-wave", "))) ");
  btn.append(wave, el("span", "vn-secs", secs + "″"));
  const audio = new Audio("/api/media/" + v.file);
  audio.preload = "none";
  const stop = () => { box.classList.remove("playing"); if (playingNote === audio) playingNote = null; };
  audio.addEventListener("ended", stop);
  audio.addEventListener("pause", stop);
  btn.addEventListener("click", () => {
    if (!audio.paused) { audio.pause(); audio.currentTime = 0; return; }
    if (playingNote && playingNote !== audio) playingNote.pause();
    playingNote = audio;
    box.classList.add("playing");
    audio.play().catch(() => { stop(); toast("语音条已失效，可点“转文字”查看", true); });
  });
  box.append(btn);
  box.autoPlay = () => {                     // 自动放：放不出来（浏览器不让自动出声等）就算了，不弹提示，点一下照样能放
    if (playingNote && playingNote !== audio) playingNote.pause();
    playingNote = audio; box.classList.add("playing");
    audio.play().catch(stop);
  };
  if (text) {
    const more = el("button", "vn-text-btn", "转文字");
    more.type = "button";
    const said = el("div", "vn-text hidden", text);
    more.addEventListener("click", () => { said.classList.toggle("hidden"); more.textContent = said.classList.contains("hidden") ? "转文字" : "收起"; });
    box.append(more, said);
  }
  return box;
}

function toolIcon() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "t-ico");
  const p = document.createElementNS(ns, "path");
  p.setAttribute("d", "M14.7 6.3a4 4 0 0 0-5.4 5.1L3.5 17.2a1.8 1.8 0 0 0 2.5 2.5l5.8-5.8a4 4 0 0 0 5.1-5.4l-2.6 2.6-2.2-.6-.6-2.2z");
  svg.append(p);
  return svg;
}

function briefArgs(args) {
  const v = args && (args.path || args.query || args.url || args.command || args.pattern);
  if (v) return String(v);
  const keys = Object.keys(args || {});
  return keys.length ? keys.map((k) => `${k}=${String(args[k]).slice(0, 40)}`).join(", ") : "";
}

const VERDICT = { pass: ["✓ 已检查：通过", "ok"], fail: ["✗ 检查发现问题", "neg"], unsure: ["? 检查：无法确认", "warn"] };
function verifyLine(v) {
  const [label, cls] = VERDICT[v.verdict] || VERDICT.unsure;
  const reason = v.verdict === "pass" ? "" : (v.problems && v.problems.length ? v.problems.join("；") : v.reason || "");
  const d = el("div", "verdict " + cls, label + (reason ? "：" + reason : ""));
  d.title = (v.checks || []).map((c) => `${c.ok === true ? "✓" : c.ok === false ? "✗" : "·"} ${c.name}：${c.detail}`).join("\n") || (v.reason || "");
  return d;
}

// 思考过程默认折叠；标题持续显示进度，点开后保留用户的展开选择。
function addReasoning(turn, text) {
  if (!turn.reasoning) {
    const d = el("details", "reasoning");
    const s = el("summary");
    const label = el("span", "r-label", "正在思考");
    const spin = el("span", "spinner");
    s.append(spin, label);
    const body = el("div", "r-body");
    d.append(s, body);
    turn.steps.append(d);
    turn.reasoning = { d, label, spin, body, t0: Date.now() };
  }
  // 想得慢的时候也看得出在动：已经想了多少字、多少秒
  const r = turn.reasoning;
  const n = r.body.textContent.length + text.length;
  r.label.textContent = `正在思考（${n} 字 · ${Math.round((Date.now() - r.t0) / 1000)} 秒）`;
  const b = turn.reasoning.body;
  const follow = b.scrollHeight - b.scrollTop - b.clientHeight < 40;
  b.append(document.createTextNode(text));
  if (follow) b.scrollTop = b.scrollHeight;
}

function endReasoning(turn, ev) {
  const r = turn.reasoning;
  if (!r) return;
  r.spin.remove();
  const secs = ev && ev.seconds >= 1 ? ` · ${Math.round(ev.seconds)} 秒` : "";
  r.label.textContent = `思考过程（${ev && ev.chars ? ev.chars : r.body.textContent.length} 字${secs}）`;
  turn.reasoning = null;
}

// 回答边写边显示（12-07 他：看不到她写的过程，像卡住了）：后台每写一小段发一次 answer_draft，
// 这里攒着、最多每 0.1 秒排一次版；写完以后正式的回答（done）替换掉草稿。
// 写了一半去用工具（开场白）：那段话后台会作为 thought 再发一次，草稿就拿掉
function showDraft(turn, ev) {
  if (ev.reset) { dropDraft(turn); return; }
  let d = turn.draft;
  if (!d || d.frozen) {
    if (d) dropDraft(turn);
    const box = el("div", "answer draft live");
    turn.row.append(box);
    d = turn.draft = { el: box, text: "", timer: 0 };
    const say = turn.thinking && turn.thinking.querySelector("span");
    if (say) say.textContent = "远黛正在写…";
  }
  d.text += ev.text || "";
  if (!d.timer) d.timer = setTimeout(() => paintDraft(turn, d), 100);
}
function paintDraft(turn, d) {
  d.timer = 0;
  if (turn.draft !== d) return;
  const codeState = [...d.el.querySelectorAll('.code-block')].map(block => ({
    open: block.open, wrap: block.classList.contains('wrap-code'),
    top: block.querySelector('pre')?.scrollTop || 0, left: block.querySelector('pre')?.scrollLeft || 0,
    focus: block.contains(document.activeElement) ? (document.activeElement.matches('.code-wrap') ? '.code-wrap' : document.activeElement.matches('.code-copy') ? '.code-copy' : document.activeElement.matches('pre') ? 'pre' : document.activeElement.matches('summary') ? 'summary' : null) : null,
  }));
  const html = renderMarkdown(cleanDraft(d.text));
  d.el.innerHTML = d.frozen ? html
    : html.replace(/(<\/(?:p|li|h\d|td|code)>)((?:<\/[a-z0-9]+>)*)$/, '<span class="caret">▍</span>$1$2') || '<span class="caret">▍</span>';
  d.el.querySelectorAll('.code-block').forEach((block, i) => {
    const saved = codeState[i];
    if (!saved) return;
    if (block.tagName === 'DETAILS' && saved.open !== undefined) block.open = saved.open;
    block.classList.toggle('wrap-code', saved.wrap);
    block.querySelector('.code-wrap')?.setAttribute('aria-pressed', String(saved.wrap));
    const pre = block.querySelector('pre');
    if (pre) { pre.scrollTop = saved.top; pre.scrollLeft = saved.left; }
    if (saved.focus) block.querySelector(saved.focus)?.focus({preventScroll: true});
  });
  scheduleTableScrollHints();
  scrollDown();
}
// 这段草稿不再往下写了（去检查、去用工具……）：停在那里，等正式回答
function freezeDraft(turn) {
  const d = turn.draft;
  if (!d || d.frozen) return;
  d.frozen = true;
  clearTimeout(d.timer);
  paintDraft(turn, d);
  d.el.classList.remove("live");
}
function dropDraft(turn) {
  const d = turn.draft;
  if (!d) return;
  clearTimeout(d.timer);
  d.el.remove();
  turn.draft = null;
}
// 没写完就停了（出错、他按了停止、断线）：写出来的留着给他看，标一下没写完
function keepCutDraft(turn) {
  const d = turn.draft;
  if (!d) return;
  if (!cleanDraft(d.text).trim()) { dropDraft(turn); return; }
  freezeDraft(turn);
  d.el.classList.add("cut");
  turn.draft = null;
}

// ---------- 运行数据：性能页做速度分档，对话固定显示用量、用时、速度
// 写速度四档：<10 慢（红）· 10–25 能用（橙）· 25–50 流畅（绿）· ≥50 快（蓝）。中文看字大约每秒 6~8 个 token，
// 低于 10 字蹦得比看得还慢；50 以上和常见云端模型差不多。（“等第一个字多久”12-06 他说看不懂、也不在乎，不再单独显示）
function speedTier(tps) {
  if (!(tps > 0)) return null;
  return tps < 10 ? ["slow", "慢"] : tps < 25 ? ["mid", "能用"] : tps < 50 ? ["ok", "流畅"] : ["fast", "快"];
}
function fmtTps(n) { return n >= 100 ? String(Math.round(n)) : n.toFixed(1); }
function fmtWait(n) { return n < 0.1 ? "不足 0.1 秒" : n < 10 ? `${n.toFixed(1)} 秒` : fmtSecs(n); }
function fmtTok(n) { return n >= 10000 ? `${(n / 10000).toFixed(n >= 1000000 ? 0 : 1)}万` : n.toLocaleString(); }
function fmtK(n) { return n >= 1024 ? `${Math.round(n / 1024)}K` : String(n); }   // 上下文按 1024 算（引擎写的 48K 就是 49152）
const FINISH_CUT = new Set(["length", "max_tokens"]);
// 用量来自各次调用报告，不代表账单。
// 旧记录：兼容接口（approx）报告的输入已含缓存，原生引擎分开报告。
function inputTok(st) { return st.input_total ?? ((st.in || 0) + (st.approx ? 0 : st.reused || 0)); }
function totalTok(st) { return st.total_tokens ?? (inputTok(st) + (st.out || 0)); }
function runStats(st, seconds) {
  const box = el("div", "run-stats");
  const line = el("div", "rs-line");
  const tok = totalTok(st);
  const total = st.total ?? seconds;
  const time = !Number.isFinite(total) || total < 0 ? "" : total < 0.1 ? "<0.1 秒"
    : total >= 60 ? fmtSecs(total).replaceAll(" ", "") : `${+total.toFixed(1)} 秒`;
  const speed = Number.isFinite(st.tps) && st.tps > 0 ? `${st.approx ? "约" : ""}${fmtTps(st.tps)} tok/s` : "";
  if (Number.isFinite(tok) && tok > 0) line.append(el("span", "rs-tok", `${fmtTok(tok)} token`));
  if (time) line.append(el("span", "rs-total", time));
  if (speed) line.append(el("span", "rs-tps", speed));
  if (line.childElementCount) box.append(line);
  const warns = [];
  if (FINISH_CUT.has(st.finish)) warns.push("已达输出上限，回复可能不完整");
  if (st.used && st.ctx && st.used / st.ctx >= 0.85) warns.push(`上下文峰值已达 ${Math.round(st.used / st.ctx * 100)}%`);
  if (st.swap) warns.push(st.swap);   // 本地太慢、开不起来，或者选的模型用不了：这句是换的模型答的（agent._swap）
  for (const w of warns) box.append(el("div", "rs-warn", w));
  return box;
}
// 顶部模型名以后台当前状态为准，不从历史回复推断。
function applyBrainNow(b) {
  if (!b) return;
  const changed = b.name !== brainNow?.name || b.model !== brainNow?.model || b.status !== brainNow?.status;
  brainNow = b;
  if (state && changed) updateSwitcher();
}
let brainNowTimer = 0;
async function brainNowTick() {
  clearTimeout(brainNowTimer);
  if (state && state.settings.model === "yuandai-brain" && !document.hidden) {
    try { applyBrainNow(await api("/api/brain/now")); } catch (_) { /* 下次再查 */ }
  }
  brainNowTimer = setTimeout(brainNowTick, 30000);
}
brainNowTimer = setTimeout(brainNowTick, 30000);

// 显卡、内存两条（12-06 他：分开写，一共多少、用了多少）：模型 · 别的程序 · 空。顶栏小面板（compact：不列程序，放在鼠标提示里）和本地模型页共用
function gpuShort(n) { return String(n || "").replace(/^(AMD |NVIDIA |Intel\(R\) )/i, "").replace(/^(Radeon|GeForce) /i, "").trim(); }
function hwBars(box, m, compact) {
  box.innerHTML = "";
  const part = (key, title, h) => {
    if (!h || !h.total) return;
    const wrap = el("div", "hw-row");
    const t = el("div", "hw-t");
    t.append(el("span", "", title), el("span", "hw-used", `用了 ${h.used} / ${h.total} GB`));
    const bar = el("div", "hw-bar");
    const seg = (v, cls) => { const i = el("i", cls); i.style.width = `${Math.min(100, Math.max(0, (v / h.total) * 100))}%`; return i; };
    bar.append(seg(h.model, "m-" + key), seg(h.others, "o"));
    const lg = el("div", "hw-lg");
    const dot = (cls, text) => { const s = el("span"); s.append(el("b", cls), document.createTextNode(text)); return s; };
    lg.append(dot("m-" + key, h.model ? `模型 ${h.model}` : "模型没开"), dot("o", `别的程序 ${h.others}`), dot("f", `空 ${h.free}`));
    wrap.append(t, bar, lg);
    const apps = (h.apps || []).map((a) => `${a.name} ${a.gb} GB`);
    if (apps.length) {
      if (compact) wrap.title = "别的程序：\n" + apps.join("\n");
      else wrap.append(el("div", "hw-apps", "别的程序：" + apps.join(" · ")));
    }
    // 内存不够：模型有一部分被挤回硬盘，用到时再读（12-06 他问“多出来的放到哪去了，是不是爆了”）
    // 只说发生了什么（12-06 他：内存不够又不是他故意的，叫他关程序是多余的）
    if (h.disk) wrap.append(el("div", "hw-apps hw-disk", compact ? `内存不够，模型约 ${h.disk} GB 暂时放在硬盘上`
      : `内存不够，模型约 ${h.disk} GB 暂时放在硬盘上，用到时再读回来，所以写字会忽快忽慢`));
    box.append(wrap);
  };
  const gname = m.gpu && m.gpu.name ? (compact ? gpuShort(m.gpu.name) : m.gpu.name) : "";
  part("gpu", `显卡${gname ? " " + gname : ""}`, m.gpu);
  part("ram", "内存", m.ram);
  return box.childElementCount > 0;
}
// 选择器只描述当前配置，不能把旧对话的模型或速度标给当前模型。
let runCardTimer = 0, runMachine = null;
function renderRunCard() {
  const card = $("#run-card"), own = !state.group && state.settings.model === "yuandai-brain", m = runMachine;
  // 12-09：关了本机大脑，面板还冒充“在运行”+ 上一句的 token——以 brainNow.status 为准
  const ownOff = own && brainNow && ((brainNow.status || "") === "off" || (brainNow.status || "") === "failed");
  if (!card) return;
  card.hidden = false;
  card.innerHTML = "";
  const head = el("div", "rc-head");
  const name = el("div", "rc-name");
  const okish = !ownOff && m?.status === "ready";
  name.append(el("b", "", own ? "本地模型" : state.group ? "模型组" : providerName(state.settings.provider)));
  if (ownOff) name.append(el("span", "rc-state", brainNow.status === "failed" ? "启动失败" : "未运行"));
  else if (own) name.append(el("span", "rc-state" + (okish ? " on" : ""), m ? m.status_text : "…"));
  const current = brainLabel() || m?.local || m?.model;
  if (!ownOff && own && current) name.append(el("span", "rc-model", current));
  else if (!own) name.append(el("span", "rc-model", state.group?.name || state.settings.model));
  head.append(name);
  if (own) {
    const more = el("button", "link rc-more", "设置 ›");
    more.type = "button";
    more.title = "本地模型设置与运行记录";
    more.addEventListener("click", () => { closeSwitcher(); showView("settings", "brain"); });
    head.append(more);
  }
  card.append(head);
  if (ownOff) {
    card.append(el("div", "rc-note", "可在设置中启动本地模型，或从下方选择其他模型。"));
    return;
  }
  if (own && m) { const hw = el("div", "rc-hw"); if (hwBars(hw, m, true)) card.append(hw); }
}
async function runCardTick() {
  clearTimeout(runCardTimer);
  if ($("#switch-panel").hidden) return;
  if (state && !state.group && state.settings.model === "yuandai-brain" && !(brainNow && ((brainNow.status || "") === "off" || (brainNow.status || "") === "failed"))) {
    try {
      runMachine = await api("/api/brain/machine");
      if (runMachine && (runMachine.local || runMachine.model) !== brainLabel()) brainNowTick();
    } catch (_) { /* 下次再查 */ }
    if ($("#switch-panel").hidden) return;
    runCardTimer = setTimeout(runCardTick, 5000);
  }
  renderRunCard();
}

function showReading(turn, ev) {
  if (!turn.readingEl) {
    turn.readingEl = el("div", "reading-progress");
    turn.readingText = el("span", "rp-text");
    turn.readingLeft = el("span", "rp-left");
    turn.readingBar = el("i");
    const bar = el("div", "rp-bar"); bar.append(turn.readingBar);
    const head = el("div", "rp-head"); head.append(turn.readingText, turn.readingLeft);
    turn.readingEl.append(head, bar);
    turn.steps.append(turn.readingEl);
  }
  const pct = Math.min(100, Math.round((ev.done / Math.max(ev.total, 1)) * 100));
  // 12-06 他：最想知道的是还要等多久——直接写在右边（以前藏在鼠标提示里）。单位是 token；前面上次读过的直接接着用，只算这次要新读的
  const reused = ev.reused > 0 ? `复用缓存 ${ev.reused} token，` : "";
  const finished = ev.done >= ev.total;
  turn.readingText.textContent = finished ? "读取完成" : `正在读取上下文 ${pct}%`;
  turn.readingLeft.textContent = finished ? fmtWait(ev.seconds || 0) : ev.left != null ? `还要约 ${fmtSecs(ev.left)}` : "";
  turn.readingBar.style.width = pct + "%";
  turn.readingEl.title = finished
    ? `${reused}新读 ${ev.total} 个 token，用了 ${Math.round(ev.seconds)} 秒`
    : `${reused}这次要读 ${ev.total} 个 token，读了 ${ev.done}`;
}

// ---------- 在跑还是卡住了（12-04 他说：总停在一个命令上，看不出是卡住了还是还在跑） ----------
function fmtSecs(n) {
  n = Math.max(0, Math.round(n));
  return n < 60 ? `${n} 秒` : `${Math.floor(n / 60)} 分 ${String(n % 60).padStart(2, "0")} 秒`;
}
function tickTool(t) {
  const n = (Date.now() - t.t0) / 1000;
  if (n >= 3) t.secs.textContent = fmtSecs(n);
}
function endTool(t) {
  if (!t || !t.timer) return;
  clearInterval(t.timer); t.timer = null;
  if (t.live) { t.live.remove(); t.live = null; }
  t.d.classList.remove("slow", "stuck");
}
// 后台报来的脉搏：命令的最新一行输出、几秒前出的、CPU 动没动；很久没动静就说可能卡住了，给一个“停止这一步”
function showPulse(turn, ev) {
  if (ev.model) { showModelPulse(turn, ev); return; }
  const t = turn.tools[ev.id || ev.name];
  if (!t || !t.timer) return;
  t.t0 = Date.now() - ev.secs * 1000;           // 以后台为准（网页晚开、切走过都不会差）
  tickTool(t);
  if (!t.live) {
    t.live = el("div", "t-live");
    t.liveText = el("span", "t-live-text");
    const stop = el("button", "t-stop", "停止这一步");
    stop.type = "button";
    stop.title = "仅停止当前步骤，任务继续";
    stop.addEventListener("click", async (e) => {
      e.preventDefault(); e.stopPropagation();
      stop.disabled = true; stop.textContent = "正在停…";
      try { await api("/api/stop-step", {}); } catch (_) { stop.disabled = false; stop.textContent = "停止这一步"; }
    });
    t.live.append(t.liveText, stop);
    t.d.querySelector("summary").append(t.live);   // 收着也看得见（放在 details 里面的话，不点开看不到）
  }
  let text;
  if (!ev.watched) {
    text = `已等 ${fmtSecs(ev.secs)}，最多等 ${fmtSecs(ev.limit)}`;
  } else if (ev.stuck) {
    text = `${fmtSecs(ev.quiet)}无输出，CPU 空闲，可能已卡住`;
  } else if (ev.line) {
    text = (ev.quiet >= 5 ? `${fmtSecs(ev.quiet)}前：` : "") + ev.line;
  } else {
    text = ev.cpu ? "还没有输出，CPU 在忙，像是在计算" : "还没有输出";
  }
  if (ev.watched && !ev.stuck && ev.line && ev.quiet >= 20 && ev.cpu) text += "（CPU 在忙）";
  t.liveText.textContent = text;
  t.liveText.title = ev.line || "";
  if (ev.steps) showSubSteps(t, ev.steps);
  t.d.classList.toggle("stuck", !!ev.stuck);
  t.d.classList.toggle("slow", !ev.stuck && ev.secs >= 20);
}
// 一步里面还分好几步的（派出去查）：每一步一行，实时列在这一步下面；第一次有内容时自动展开（12-07 他：过程要看得到）
function showSubSteps(t, steps) {
  if (!t.sub) {
    t.sub = el("ol", "t-steps");
    t.d.querySelector("summary").after(t.sub);
    t.d.open = true;
  }
  if (t.subShown === steps.length && t.sub.lastChild && t.sub.lastChild.textContent === steps[steps.length - 1]) return;
  t.sub.replaceChildren(...steps.map((s) => el("li", /^(\[[^\]]*\] )?↳/.test(s) ? "sub" : "", s)));
  t.subShown = steps.length;
}
// 模型半天没回话：在“远黛正在想…”后面写上等了多久；很久没动静时说清楚多久没动静、多久会停下
function showModelPulse(turn, ev) {
  const say = turn.thinking && turn.thinking.querySelector("span");
  if (!say) return;
  const base = say.dataset.base || (say.dataset.base = say.textContent.replace(/….*$/, "…"));
  if (ev.quiet >= 30) {
    say.textContent = `已 ${fmtSecs(ev.quiet)} 无响应，超时限制 ${fmtSecs(ev.limit)}`;
    turn.thinking.classList.add("quiet");
    return;
  }
  turn.thinking.classList.remove("quiet");
  if (ev.writing?.tps > 0) {
    // 实时速度留在生成中的消息旁，不改变工具栏宽度。
    say.textContent = "正在生成…";
    say.append(el("span", "live-rate", ` ${fmtTps(ev.writing.tps)} tok/s`));
  } else {
    say.textContent = ev.secs < 5 ? base : `${base} ${fmtSecs(ev.secs)}`;
  }
}
// 贴顶的计划：能收起成一行（标题、进度、正在做的那步），收起 / 展开这一轮记着
function pinPlan(turn, box) {
  box.classList.add("pinned");
  const head = box.querySelector(".p-title");
  if (!head) return;
  const now = box.querySelector(".p-step.in_progress .p-text");
  if (now) head.append(el("span", "p-now", now.textContent));
  head.setAttribute("role", "button");
  head.tabIndex = 0;
  head.title = "收起 / 展开计划";
  const flip = () => { turn.planFolded = !turn.planFolded; box.classList.toggle("folded", turn.planFolded); };
  head.addEventListener("click", flip);
  head.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); flip(); } });
  if (turn.planFolded) box.classList.add("folded");
  // 标题和进度条不动，中间的要求、步骤、验收条件放进一个自己能滚的区域（12-04 第一版整张卡一起滚，标题滚没了）
  const body = el("div", "p-body");
  [...box.children].forEach((c) => { if (c !== head && !c.classList.contains("x-bar")) body.append(c); });
  head.after(body);
  // 步骤多的时候：正在做的那步滚到看得见的地方
  requestAnimationFrame(() => {
    const cur = body.querySelector(".p-step.in_progress");
    if (cur && body.scrollHeight > body.clientHeight) body.scrollTop = Math.max(0, cur.offsetTop - body.offsetTop - body.clientHeight / 3);
  });
}
// 计划放在对话上面单独的一格（不在滚动区里）：后面的思考、工具在它下面滚，不会从它上边漏出来。
// 12-04 第一版用 sticky 贴在滚动区里，卡片上边总露出一截后面滚过的字（滚动区顶上那段渐隐盖不住）
let dockedTurn = null;
function dockPlan(turn, ev) {
  if (dockedTurn && dockedTurn !== turn) unpinPlan(dockedTurn);
  const box = planBox(ev, true);
  pinPlan(turn, box);
  const dock = $("#plan-dock");
  dock.replaceChildren(box);
  dock.hidden = false;
  turn.plan = box; turn.planData = ev; turn.planDocked = true;
  dockedTurn = turn;
}
// 做完 / 停下：计划回到这一轮的开头（静下来的那种），上面那一格收起
function unpinPlan(turn) {
  if (!turn || !turn.planDocked) return;
  turn.planDocked = false;
  if (dockedTurn === turn) { dockedTurn = null; clearDock(); }
  const box = planBox(turn.planData, false);
  turn.steps.prepend(box);
  turn.plan = box;
}
function clearDock() {
  const dock = $("#plan-dock");
  dock.replaceChildren();
  dock.hidden = true;
}

function handleEvent(turn, ev) {
  if (ev.type === "task" && ev.resumed) turn.resumedTask = ev.task_id;
  if (ev.type === "reading") { showReading(turn, ev); return; }
  if (ev.type === "added") { markAdded(ev.text); return; }
  if (ev.type === "pulse") { showPulse(turn, ev); return; }   // 读着的时候也会来：别把“还要多久”那条拿掉
  if (turn.readingEl) { turn.readingEl.remove(); turn.readingEl = null; }
  if (ev.type === "reasoning") {
    addReasoning(turn, ev.text || "");
    scrollDown();                           // 你往上翻着看别的时，不把你拉回底部（scrollDown 自己看）
    return;
  }
  if (ev.type === "reasoning_end") { endReasoning(turn, ev); return; }
  if (turn.reasoning && ev.type !== "answer_delta") endReasoning(turn, null);
  if (ev.type === "answer_draft") { showDraft(turn, ev); return; }
  if (ev.type === "thought" || ev.type === "tool_call") dropDraft(turn);   // 写的是开场白：下面那行 thought 就是它
  else if (ev.type !== "done" && ev.type !== "answer") freezeDraft(turn);
  if ((ev.type === "tool_call" || ev.type === "tool_result") && ev.name === "update_plan") {
    // 计划工具不单独显示一行，计划本身见下面的 plan
  } else if (ev.type === "plan") {
    // 12-04 他要计划一直看得到：她做着的时候放在对话上面那一格（dockPlan），每次更新原地换掉；
    // 收起 / 展开跟着这一轮记着；做完回到这一轮的开头
    dockPlan(turn, ev);
  } else if (ev.type === "thought" && ev.content) {
    turn.steps.append(el("div", "thought", ev.content));
  } else if (ev.type === "tool_call") {
    const d = el("details", "tool");
    const s = el("summary");
    const status = el("span", "t-state");
    status.append(el("span", "spinner"));
    const secs = el("span", "t-secs");
    status.append(secs);
    s.append(toolIcon(), el("span", "t-name", TOOL_LABELS[ev.name] || ev.name), el("span", "t-arg", briefArgs(ev.arguments)), status);
    d.append(s);
    turn.steps.append(d);
    // 做着的时候秒数一直走（网页自己数，不靠后台），后台每两秒报一次最新输出、CPU 动没动（pulse）
    const t = { d, state: status, secs, t0: Date.now() };
    t.timer = setInterval(() => tickTool(t), 1000);
    turn.tools[ev.id || ev.name] = t;
  } else if (ev.type === "tool_result") {
    const t = turn.tools[ev.id || ev.name];
    if (t) {
      endTool(t);
      const failed = /^错误/.test(ev.result_preview || "");
      const unknown = /^【结果不明】/.test(ev.result_preview || "");
      t.state.className = "t-state " + (failed ? "err" : unknown ? "warn" : "ok");
      t.state.textContent = (failed ? "✗ 失败" : unknown ? "? 不确定" : "✓") + ` ${ev.ms} ms`;
      t.d.append(el("pre", "", ev.result_preview || "（无输出）"));
      // 工具返回的图片（例如 UE 视口截图）：直接显示出来，并把这条记录展开
      const shots = ev.images || [];
      for (const name of shots) {
        const a = el("a", "tool-shot"); a.href = "/api/media/" + name; a.target = "_blank"; a.rel = "noopener";
        const img = el("img"); img.src = a.href; img.alt = "工具返回的图片"; img.loading = "lazy";
        a.append(img); t.d.append(a);
      }
      if (shots.length) t.d.open = true;
    }
  } else if (ev.type === "attach") {
    // 她在读你发的文件
    if (ev.state === "reading") {
      turn.reading = el("div", "thought look-note", `正在读 ${ev.name}…`);
      turn.steps.append(turn.reading);
    } else if (turn.reading) {
      turn.reading.textContent = `读了 ${ev.name}` + (ev.summary ? `（${ev.summary}）` : "");
      turn.reading = null;
    }
  } else if (ev.type === "look") {
    // 她在看你发的图
    if (ev.state === "looking") {
      turn.looking = el("div", "thought look-note", "正在看图…");
      turn.steps.append(turn.looking);
    } else if (turn.looking) {
      const failed = /^（没看成/.test(ev.seen || "");
      turn.looking.textContent = failed ? ev.seen : "看了图：" + (ev.seen || "").slice(0, 80) + ((ev.seen || "").length > 80 ? "…" : "");
      turn.looking.classList.toggle("neg", failed);
      turn.looking = null;
    }
  } else if (ev.type === "model") {
    turn.steps.append(el("div", "thought model-note", "⇄ " + ev.text));
  } else if (ev.type === "recording") {
    const say = turn.thinking && turn.thinking.querySelector("span");
    if (say) say.textContent = "正在生成语音…";
  } else if (ev.type === "checking") {
    turn.steps.append(el("div", "thought", ev.n > 1 ? `正在复验（第 ${ev.n} 次）` : "正在核对验收条件…"));
  } else if (ev.type === "checks") {
    turn.checks = ev.checks || [];
  } else if (ev.type === "verifying") {
    turn.verifying = el("div", "thought", "正在检查结果…");
    turn.steps.append(turn.verifying);
  } else if (ev.type === "verify") {
    if (turn.verifying) { turn.verifying.remove(); turn.verifying = null; }
    const line = verifyLine(ev);
    if (ev.repairing) {
      line.textContent += "，正在修正";
      turn.steps.append(line);
    } else if (ev.verdict === "pass") {
      turn.verdict = line;  // 放在最终回答下面
    }
    // 修正过还没过的：不挂在回答下面（12-03 他问“这是要干嘛”）。没核实的她自己在回答里说；检查结论在任务记录里
  } else if (ev.type === "done") {
    Object.values(turn.tools).forEach(endTool);
    unpinPlan(turn);
    setThinking(turn, false);
    const files = ev.ok ? ev.files : ev.files?.filter(f => ev.progress?.delivered_documents?.includes(f.path));
    // done 没有轮次或时间。只在本对话内比较同一任务的回执，续办由请求或 task.resumed 标明。
    const id = ev.task_id;
    let offerResume = !!(ev.resumable && id);
    if (typeof id === "string" && id && ev.status) {
      const row = turn.row;
      if (row.dataset.receiptId === id && row.dataset.receiptStatus === "completed" && ev.status === "paused") return;
      const rows = [...$("#messages").querySelectorAll(".msg.assistant")];
      const prior = rows.filter(r => r.dataset.receiptId === id);
      const resumed = turn.resumedTask === id && rows.indexOf(row) > rows.indexOf(prior.at(-1));
      const removeEmpty = r => {
        if ([...r.children].every(c => c.classList.contains("who") || (c.classList.contains("steps") && !c.childElementCount))) r.remove();
      };
      // 明确续办可再次得到相同结果。重开后只有早于当前暂停的历史完成才参与比对。
      const receipt = JSON.stringify(ev);
      let replay = prior.some(r => r.receipts?.has(receipt));
      const latest = prior.at(-1);
      if (!resumed && ev.ok && ev.status === "completed" && latest?.dataset.receiptStatus === "paused") {
        const result = JSON.stringify([ev.answer, (files || []).map(f => f.path), ev.media || {}]);
        replay ||= prior.some(r => r.historyResult === result &&
          (latest.resumedPause || latest.historyTime > r.historyTime));
      }
      const stalePause = ev.status === "paused" && prior.some(r => r.dataset.receiptStatus === "completed");
      if (!resumed && (replay || stalePause)) {
        removeEmpty(row);
        return;
      }
      if (offerResume && ev.status === "paused" && !resumed) {
        // 同一请求只保留首个暂停入口和原因。跨请求若缺轮次，保留不同回执，共用已有入口。
        const active = prior.find(r => r.dataset.receiptStatus === "paused" && r.querySelector(".resume-btn"));
        if (active === row) {
          row.receipts.add(receipt);
          const shown = new Set([...row.querySelectorAll(".file-open")].map(link => link.dataset.path));
          const added = files?.filter(f => !shown.has(f.path));
          if (added?.length) row.append(fileCards(added));
          return;
        }
        offerResume = !active;
      }
      row.receipts ??= new Set();
      row.resumedPause = ev.status === "paused" && resumed;
      if ((ev.ok && ev.status === "completed") || row.resumedPause) {
        for (const old of prior) {
          if (old.dataset.receiptStatus !== "paused") continue;
          // 旧行可能随按钮一起移除，保留已见回执，防止迟到旧原因再次出现。
          if (row.resumedPause && old.receipts) {
            for (const seen of old.receipts) row.receipts.add(seen);
          }
          old.querySelector(":scope > .answer.err")?.remove();
          const cards = old.querySelector(":scope > .file-cards");
          if (cards) {
            for (const card of cards.querySelectorAll(".file-card")) {
              if (files?.some(f => f.path === card.querySelector(".file-open").dataset.path)) card.remove();
            }
            if (!cards.childElementCount) cards.remove();
          }
          if (old !== row) removeEmpty(old);
        }
      }
      row.dataset.receiptId = id;
      row.dataset.receiptStatus = ev.status;
      row.receipts.add(receipt);
    }
    turn.unread = ev.unread || [];
    turn.endedOk = !!ev.ok;
    if (ev.ok) dropDraft(turn); else keepCutDraft(turn);
    setAnswer(turn, ev.answer || ev.error, !ev.ok, ev.media);
    if (ev.ok && ev.media && ev.media.voice && ev.media.voice.autoplay) {     // 刚发来的语音条：自动放（以前的不放）
      const note = [...turn.row.querySelectorAll(".voice-note")].pop();
      if (note && note.autoPlay) note.autoPlay();
    }
    if (files?.length) turn.row.append(fileCards(files));
    if (ev.ok && turn.checks && turn.checks.length) turn.row.append(checksCard(turn.checks));
    if (turn.verdict) turn.row.append(turn.verdict);
    if (ev.ok && (ev.stats || ev.seconds != null)) {
      turn.row.append(runStats(ev.stats || {}, ev.seconds));
      if (ev.stats?.local && ev.stats.model !== brainLabel()) brainNowTick();
    }
    if (offerResume) {
      addResumeButton(turn, ev.status, ev.task_id, turn.goal);
    }
  }
  scrollDown();
}

// 停止键：这页正在收她回答的时候有；挂了电话她还在做、或者刚打开页面时她正在做（电话里交代的事），也要有——
// 12-04 他说：挂了电话她接着做，我却没有办法让她停下来了
let busyAway = false;
function showStop() { $("#stop").hidden = !(running || busyAway); }
function setBusyAway(on) { busyAway = !!on; showStop(); }
// 打开页面时她正在做别的地方交代的事：停止键先亮着，隔几秒看一次，做完把回答接上
async function watchBusy() {
  if (running || voice.on || away.turn) return;
  setBusyAway(true);
  try {
    const s = await api("/api/state");
    if (s.busy) { setTimeout(watchBusy, 4000); return; }
  } catch (_) { setTimeout(watchBusy, 6000); return; }
  setBusyAway(false);
  if (!running && !chatTransitionPending && !chatTransitionUncertain) loadHistory().catch(() => {});
}

function setRunning(on) {
  running = on;
  applyIcon(themeNow());
  $("#switch-btn").disabled = on;
  $("#select-model").disabled = on;
  if (on) closeSwitcher();
  showStop();
  // 她回答的时候也能接着打字：发出去的是“补充”，不打断她（她在做好几步的事，下一步就看到；只是回一句话的，答完接着回）
  $("#send").title = on ? "发送补充（Enter）" : "发送（Enter）";
  $("#input").placeholder = on ? "补充消息，不中断当前回复" : "输入消息";
}

// 她回答时他补充的话：[{text, note}]；done 里的 unread（她没来得及看的）和发晚了的（她刚好答完）答完一起接着发
let addedNotes = [];
let addedLater = [];
const addedRequests = new Set();
// 页面离开后草稿、附件和未确认的补充可能无法恢复；是否显示提示由浏览器决定。
window.addEventListener("beforeunload", (e) => {
  const draft = $("#input").value || pendingImages.length || pendingFiles.length || hasKnownFormDraft();
  if (!draft && !addedRequests.size && !document.querySelector("#messages .added-note[data-state=uncertain]")) return;
  e.preventDefault(); e.returnValue = "";
});
function markAdded(text) {
  const a = addedNotes.find((x) => x.text === text && !x.done);
  if (!a) return;
  a.note.textContent = "已收到补充";
  a.done = true; delete a.note.dataset.state; a.note.parentElement.querySelector(".added-copy")?.remove();
}
function markAddedUncertain(added, message) {
  const { note, text } = added;
  note.dataset.state = "uncertain"; note.textContent = message;
  if (!note.parentElement || note.parentElement.querySelector(".added-copy")) return;
  const copy = el("button", "added-copy", "复制补充"); copy.type = "button";
  copy.setAttribute("aria-label", "复制发送状态不明的补充");
  copy.addEventListener("click", async () => {
    try {
      if (!navigator.clipboard || !navigator.clipboard.writeText) throw new Error("clipboard unavailable");
      await navigator.clipboard.writeText(text); hintToast("已复制补充，请先确认是否需要重发");
    } catch (_) { hintToast("无法自动复制，请选中上面的文字复制"); }
  });
  note.parentElement.append(copy);
}
async function sendAdded(text) {
  if (pendingImages.length || pendingFiles.length) return hintToast("当前回复结束后才能发送附件");
  addUser(text, false);
  const rows = document.querySelectorAll("#messages .msg.user");
  const note = el("div", "added-note", "正在发送补充…");
  note.setAttribute("role", "status"); note.setAttribute("aria-live", "polite");
  rows[rows.length - 1].classList.add("has-added");
  rows[rows.length - 1].append(note);
  const added = { text, note, done: false }; addedNotes.push(added);
  $("#input").value = ""; autoGrow();
  const request = api("/api/chat/add", { message: text }, undefined, 15000).catch((e) => {
    if (added.done) return;                // 已收到明确的“看到了”，不用再发
    if (e.status === 409) {
      addedLater.push(text);               // 服务端明确没收：答完接着发
      note.textContent = "补充将在当前回复结束后发送";
    } else {
      // 断网或超时无法判断服务端是否收到；自动重发可能重复执行。
      markAddedUncertain(added, "补充 · 发送状态不明，请确认后重新发送");
      hintToast("补充发送状态不明，请确认后重新发送");
    }
  });
  addedRequests.add(request);
  try { await request; } finally { addedRequests.delete(request); }
}

async function streamTurn(url, body, turn) {
  setThinking(turn, true);
  setRunning(true);
  let gotDone = false, rejected = false;
  try {
    const r = await fetch(url, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!r.ok) {
      rejected = turn.isResume && [400, 404, 409].includes(r.status);
      let msg = `请求失败（${r.status}）`;
      try { msg = (await r.json()).detail || msg; } catch (_) { /* ignore */ }
      throw new Error(msg);
    }
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
        for (const line of chunk.split("\n")) {
          if (!line.startsWith("data: ")) continue;
          const ev = JSON.parse(line.slice(6));
          if (ev.type === "done") gotDone = true;
          else if (gotDone) {
            if (ev.type === "added") markAdded(ev.text);
            continue;  // 同一请求结束后的迟到进度不能重新点亮“正在想”
          }
          setThinking(turn, ev.type !== "done");
          handleEvent(turn, ev);
        }
      }
    }
    if (!gotDone) { setThinking(turn, false); keepCutDraft(turn); setAnswer(turn, "连接已中断，任务可能仍在进行。请检查任务状态和实际结果后，再决定是否继续。", true); }
  } catch (e) {
    setThinking(turn, false);
    keepCutDraft(turn);
    setAnswer(turn, turn.isResume && !rejected ? "连接或请求结果未确认，任务可能仍在进行。请先检查任务状态和实际结果。" : e.message, true);
  } finally {
    // 收尾前等已发出的补充请求落定，否则迟来的 409 会在队列清空后才到。
    while (addedRequests.size) await Promise.all([...addedRequests]);
    setRunning(false);
    unpinPlan(turn);
    if (turn.plan) turn.plan.classList.remove("live");
    Object.values(turn.tools).forEach(endTool);
    turn.row.querySelectorAll(".x-bar.live").forEach((b) => b.classList.remove("live"));
    if (document.body.dataset.view === "chat" && document.activeElement === $("#send")) $("#input").focus();
    loadChats(); refreshCostLine(); loadTaskBadge(); loadPlatforms();
    // 她回话时他补充的、她还没来得及看的：接着发给她（被停下 / 没答成的，连原来那句一起，不然她不知道在补充什么）
    let more = [...(turn.unread || []), ...addedLater];
    addedLater = [];
    if (!gotDone) {
      for (const a of addedNotes) if (!a.done) markAddedUncertain(a, "补充 · 上一轮状态不明，请先检查后再决定是否重发");
      more = [];
    } else for (const a of addedNotes) if (!a.done && more.includes(a.text)) a.note.textContent = "正在处理补充…";
    addedNotes = [];
    if (more.length) {
      const text = (turn.endedOk || !turn.goal ? "" : turn.goal + "\n") + more.join("\n");
      const next = addAssistant();
      next.goal = text;
      streamTurn("/api/chat", { message: text, images: [], files: [] }, next);
    }
  }
  return { gotDone, rejected };
}

async function send(text) {
  if (chatTransitionPending || chatTransitionUncertain) { hintToast("对话状态尚未确认，请先重新读取当前对话。"); return; }
  text = text.trim();
  if (running) {
    if (pendingImages.length || pendingFiles.length) return hintToast("当前回复结束后才能发送附件");
    if (text) sendAdded(text);
    return;
  }
  if (pendingImages.some((p) => !p.name) || pendingFiles.some((p) => !p.path)) return hintToast("附件上传完成后才能发送");
  const images = pendingImages.map((p) => p.name);
  const files = pendingFiles.map((p) => p.path);
  if (!text && !images.length && !files.length) return;
  if (!state.configured) { hintToast("请先选择模型"); showView("settings", "model"); return; }
  const shown = text || (images.length ? (images.length > 1 ? `（发来 ${images.length} 张图片）` : "（发来一张图片）")
    : `（发来文件：${pendingFiles.map((p) => p.name).join("、")}）`);
  chatViewRevision++;
  addUser(shown, false, images, pendingFiles.map((p) => ({ name: p.name, rel: p.path, size_text: p.size_text })));
  $("#input").value = ""; autoGrow();
  clearPendingImages();
  const turn = addAssistant();
  turn.goal = text;
  await streamTurn("/api/chat", { message: text, images, files }, turn);
}

// ---------------------------------------------------------------- 发图片：选、粘贴、拖进来
const MAX_IMAGES = 6;
let pendingImages = [];          // [{name, url, box}]：name 是传好以后服务给的文件名
let pendingFiles = [];           // [{name, path, size_text}]：path 是传好以后服务给的相对路径（日期/文件名）
const MAX_FILES = 6;
function clearPendingImages() {
  for (const p of pendingImages) URL.revokeObjectURL(p.url);
  pendingImages = [];
  pendingFiles = [];
  renderPendingImages();
}
function renderPendingImages() {
  const tray = $("#pending-images");
  const focusedItem = tray.contains(document.activeElement) ? document.activeElement._pendingItem : null;
  const focusedIndex = focusedItem ? [...tray.querySelectorAll(".pending-remove")].findIndex((x) => x._pendingItem === focusedItem) : -1;
  tray.innerHTML = "";
  tray.hidden = !pendingImages.length && !pendingFiles.length;
  const remaining = pendingImages.filter((p) => !p.name).length + pendingFiles.filter((p) => !p.path).length;
  tray.setAttribute("aria-busy", String(remaining > 0));
  $("#pending-status").textContent = remaining ? `${remaining} 个附件等待或正在上传` : tray.hidden ? "" : "附件已准备好";
  for (const [i, p] of pendingImages.entries()) {
    const box = el("div", "pending-image" + (p.name ? "" : " uploading"));
    const img = el("img"); img.src = p.url; img.alt = p.originalName || `待发送图片 ${i + 1}`;
    const x = el("button", "pending-remove", "×"); x.type = "button"; x.title = "不发这张";
    x.setAttribute("aria-label", "移除图片：" + (p.originalName || `图片 ${i + 1}`)); x._pendingItem = p;
    x.addEventListener("click", () => removePending(p, true));
    box.append(img, x);
    tray.append(box);
  }
  for (const p of pendingFiles) {
    const box = el("div", "pending-file" + (p.path ? "" : " uploading"));
    box.append(fileChip(p, "div"));
    const x = el("button", "pending-remove", "×"); x.type = "button"; x.title = "不发这个文件";
    x.setAttribute("aria-label", "移除文件：" + p.name); x._pendingItem = p;
    x.addEventListener("click", () => removePending(p, false));
    box.append(x);
    tray.append(box);
  }
  if (focusedItem) {
    const controls = [...tray.querySelectorAll(".pending-remove")];
    const target = controls.find((x) => x._pendingItem === focusedItem) || controls[Math.min(focusedIndex, controls.length - 1)] || $("#input");
    target.focus({ preventScroll: true });
  }
}
function removePending(p, image) {
  const tray = $("#pending-images");
  const controls = [...tray.querySelectorAll(".pending-remove")];
  const index = controls.findIndex((x) => x._pendingItem === p);
  if (image) { pendingImages = pendingImages.filter((q) => q !== p); URL.revokeObjectURL(p.url); }
  else pendingFiles = pendingFiles.filter((q) => q !== p);
  renderPendingImages();
  const remaining = tray.querySelectorAll(".pending-remove");
  (remaining[Math.min(index, remaining.length - 1)] || $("#input")).focus();
}
async function addAnyFiles(files) {
  // 先登记整批附件，避免队列中的文件尚未出现时就允许发送。
  files = [...files];
  if (files.length) $("#input").focus();
  const isImg = (f) => /^image\/(png|jpe?g|webp|gif)$/.test(f.type);
  const jobs = [];
  for (const image of [true, false]) {
    for (const f of files.filter((f) => isImg(f) === image)) {
      const list = image ? pendingImages : pendingFiles;
      const max = image ? MAX_IMAGES : MAX_FILES;
      if (list.length >= max) { hintToast(image ? `一次最多发 ${max} 张` : `一次最多发 ${max} 个文件`); break; }
      if (f.size > (image ? 15 : 50) * 1024 * 1024) {
        hintToast(image ? "这张图片太大了（最大 15 MB）" : `${f.name} 太大了（最大 50 MB）`); continue;
      }
      const p = image ? { name: "", originalName: f.name, url: URL.createObjectURL(f) }
        : { name: f.name, path: "", size_text: "等待上传…" };
      list.push(p); jobs.push({ f, p, image });
    }
  }
  renderPendingImages();
  for (const { f, p, image } of jobs) {
    const stillPending = () => (image ? pendingImages : pendingFiles).includes(p);
    if (!stillPending()) continue;
    if (!image) { p.size_text = "上传中…"; renderPendingImages(); }
    try {
      const data = await readAsDataURL(f);
      if (!stillPending()) continue;
      const r = await api(image ? "/api/images" : "/api/files", image ? { data } : { name: f.name, data });
      if (image) p.name = r.name;
      else Object.assign(p, { path: r.path, name: r.name, size_text: r.size_text });
    } catch (e) {
      if (stillPending()) {
        toast(image ? "图片没传上：" + e.message : `${f.name} 没传上：` + e.message, true);
        if (image) { pendingImages = pendingImages.filter((q) => q !== p); URL.revokeObjectURL(p.url); }
        else pendingFiles = pendingFiles.filter((q) => q !== p);
      }
    }
    renderPendingImages();
  }
}
function readAsDataURL(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result); r.onerror = () => reject(r.error || new Error("读不出来"));
    r.readAsDataURL(file);
  });
}
$("#image-btn").addEventListener("click", () => $("#image-file").click());
$("#image-file").addEventListener("change", async (e) => { const fs = [...e.target.files]; e.target.value = ""; await addAnyFiles(fs); });
$("#input").addEventListener("paste", (e) => {
  const files = [...(e.clipboardData ? e.clipboardData.files : [])];
  if (files.length) { e.preventDefault(); addAnyFiles(files); }
});
for (const target of ["#messages", "#composer"]) {
  const t = $(target);
  t.addEventListener("dragover", (e) => {
    if (e.dataTransfer && [...e.dataTransfer.items].some((i) => i.kind === "file")) { e.preventDefault(); $("#composer").classList.add("dropping"); }
  });
  t.addEventListener("dragleave", () => $("#composer").classList.remove("dropping"));
  t.addEventListener("drop", (e) => {
    $("#composer").classList.remove("dropping");
    if (e.dataTransfer && e.dataTransfer.files.length) { e.preventDefault(); addAnyFiles(e.dataTransfer.files); }
  });
}

// 她在回答时点“新对话”“打开以前的对话”“继续任务”：不再让他先去点“停止”，直接让她停下再做
async function stopFirst() {
  if (!running) return true;
  try { await api("/api/stop", {}); } catch (_) { /* 停不了就等她自己答完 */ }
  const end = Date.now() + 15000;
  while (running && Date.now() < end) await new Promise((r) => setTimeout(r, 150));
  if (running) { hintToast("任务尚未停止，请稍后重试"); return false; }
  return true;
}

let taskResumePending = false, taskResumeUncertain = false;
function taskResumeControls() {
  document.querySelectorAll(".resume-btn, .task-resume").forEach((b) => { b.disabled = taskResumePending || taskResumeUncertain; });
  $("#task-resume-reviewed").hidden = !taskResumeUncertain;
}
$("#task-resume-reviewed").addEventListener("click", () => {
  taskResumeUncertain = false; taskResumeControls();
  $("#task-resume-status").textContent = "请确认任务状态和实际结果后，再决定是否继续。";
});
async function resumeTask(taskId, goal) {
  if (chatTransitionPending || chatTransitionUncertain) { hintToast("对话状态尚未确认，请先重新读取当前对话。"); return; }
  if (taskResumePending || taskResumeUncertain) return;
  taskResumePending = true; taskResumeControls();
  let sent = false;
  try {
    if (!await stopFirst()) return;
    chatViewRevision++;
    showView("chat");
    addUser("继续任务" + (goal ? "：" + goal : ""));
    const turn = addAssistant();
    turn.goal = goal; turn.isResume = true; turn.resumedTask = taskId;
    sent = true;
    const result = await streamTurn(`/api/tasks/${encodeURIComponent(taskId)}/resume`, {}, turn);
    if (!result.gotDone && !result.rejected) {
      taskResumeUncertain = true;
      $("#task-resume-feedback").hidden = false;
      $("#task-resume-status").textContent = "继续任务的结果未确认，任务可能仍在进行。请检查任务状态和实际结果后再决定是否重试。";
      hintToast("继续任务结果不明，请先到任务页检查");
    }
  } catch (e) {
    if (sent) {
      taskResumeUncertain = true; $("#task-resume-feedback").hidden = false;
      $("#task-resume-status").textContent = "继续任务的结果未确认，请检查任务状态和实际结果后再决定是否重试。";
    }
    hintToast(sent ? "任务结果不明，请先检查" : "未能开始继续任务，请重试");
  } finally { taskResumePending = false; taskResumeControls(); }
}

function autoGrow() { const t = $("#input"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 220) + "px"; }
$("#input").addEventListener("input", autoGrow);
$("#input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send($("#input").value); }
});
$("#composer").addEventListener("submit", (e) => { e.preventDefault(); if ($("#input").value.trim()) starBurst($("#send")); send($("#input").value); });
// 点发送：从按钮上迸出几颗小四角星（系统“减少动态效果”或设置里“安静一点”时不放）
function starBurst(btn) {
  if (document.documentElement.classList.contains("calm") || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const r = btn.getBoundingClientRect();
  for (let i = 0; i < 6; i++) {
    const b = el("i", "burst"), a = (Math.PI * 2 * i) / 6 + Math.random() * .5, d = 22 + Math.random() * 16;
    b.style.left = r.left + r.width / 2 - 5 + "px"; b.style.top = r.top + r.height / 2 - 5 + "px";
    b.style.setProperty("--dx", Math.cos(a) * d + "px"); b.style.setProperty("--dy", Math.sin(a) * d + "px");
    document.body.append(b);
    setTimeout(() => b.remove(), 800);
  }
}
// 守夜时窗外的几颗星（位置固定，不随机：每次打开都一样）
$("#stage-stars").append(...Array.from({ length: 9 }, (_, i) => {
  const st = el("i");
  st.style.cssText = `left:${(i * 37 + 11) % 96}%;top:${(i * 23 + 7) % 90}%;animation-delay:${((i * .37) % 4).toFixed(2)}s;--s:${.5 + (i % 3) * .3}`;
  return st;
}));
// 右上角的圆按钮只有图标：鼠标放上去显示名字
document.querySelectorAll(".nav").forEach((b) => { if (!b.title) b.title = b.querySelector("span")?.textContent || ""; });
$("#stop").addEventListener("click", () => api("/api/stop", {}).catch(() => {}));
document.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => send(c.dataset.prompt)));

// 切换对话不会清空输入框：先说明草稿和附件会跟着过去，避免发错对象。
function confirmDraftCarry() {
  const parts = [];
  if ($("#input").value) parts.push("文字");
  if (pendingImages.length || pendingFiles.length) parts.push("附件");
  const notes = [];
  if (parts.length) notes.push(`还有未发送的${parts.join("和")}。切换后会保留在输入框中，可能发到另一段对话。`);
  if (document.querySelector("#messages .added-note[data-state=uncertain]"))
    notes.push("有发送状态不明的补充，切换后提示可能不再显示，请先记录或复制内容。");
  return !notes.length || confirm(notes.join("\n") + "\n\n要继续切换吗？");
}
$("#new-chat").addEventListener("click", async () => {
  if (!chatTransitionBegin()) return;
  let sent = false;
  try {
    if (!confirmDraftCarry() || !await stopFirst()) return;
    chatListRevision++; sent = true;
    const result = await api("/api/reset", { expected_chat_id: currentChat }, undefined, 15000);
    if (!result || typeof result.chat_id !== "string" || !result.chat_id) throw new Error("对话状态不完整");
    currentChat = result.chat_id;
    showHistory(false);
    clearMessages();
    showView("chat");
    loadChats();
  } catch (e) { if (sent) chatTransitionFailed("新对话结果未确认。"); else toast(e.message, true); }
  finally { chatTransitionEnd(); }
});

function clearMessages() {
  document.querySelectorAll("#messages .msg").forEach((m) => m.remove());
  followLatest = true;
  dockedTurn = null; clearDock();
  $("#empty").hidden = false;
  setSubtitle("");
}

async function loadHistory(snapshot = null) {
  const request = ++historyReq;
  const revision = chatViewRevision;
  const r = snapshot || await api("/api/history");
  if (!r || !Array.isArray(r.messages) || typeof r.chat_id !== "string") throw new Error("对话记录不完整");
  if (!snapshot) {
    if (request !== historyReq || revision !== chatViewRevision || chatTransitionPending || chatTransitionUncertain || running || voice.on || voiceStarting) return false;
    clearMessages();
  }
  if (currentChat !== r.chat_id) closeMemoryUsage();
  chatViewRevision++; chatListRevision++;
  currentChat = r.chat_id || "";
  // 历史成功回复通常省略 status。只有同任务且时间严格更新的成功记录才能取代暂停。
  const completedAt = new Map();
  for (const m of r.messages) {
    if (m.role !== "assistant" || m.proactive || !m.task_id || m.error || m.resumable || (m.status && m.status !== "completed")) continue;
    if (Number.isFinite(m.t)) completedAt.set(m.task_id, Math.max(completedAt.get(m.task_id) ?? -Infinity, m.t));
  }
  // 先确定可见记录，末条续办入口及其前一句都以过滤后的同一序列为准。
  const seen = new Set();
  const messages = r.messages.filter(m => {
    if (m.role !== "assistant" || m.proactive || !m.task_id || !Number.isFinite(m.t)) return true;
    if (m.error && m.status === "paused" && completedAt.get(m.task_id) > m.t) return false;
    const receipt = JSON.stringify(m);
    if (seen.has(receipt)) return false;
    seen.add(receipt);
    return true;
  });
  messages.forEach((m, i) => {
    if (m.role === "user") { const row = addUser(m.content, !!m.voice, m.images, m.files); if (m.heard) markHeard(row, m.heard); }
    else if (m.role === "assistant" && m.proactive) addProactive(m.content, m.proactive.id, !!m.proactive.reminder);
    else if (m.role === "assistant" && m.error) {
      // 没做成的那一轮：照样显示你说的话和原因；是这段对话的最后一条时，还能接着做
      const turn = addAssistant(m.content, true);
      if (m.task_id && m.status === "paused") {
        turn.row.dataset.receiptId = m.task_id;
        turn.row.dataset.receiptStatus = m.status;
        if (Number.isFinite(m.t)) turn.row.historyTime = m.t;
      }
      if (m.files?.length) turn.row.append(fileCards(m.files.map(cardOf)));
      if (m.resumable && m.task_id && i === messages.length - 1) {
        addResumeButton(turn, m.status, m.task_id, messages[i - 1]?.content || "");
      }
    } else if (m.role === "assistant") {
      const turn = addAssistant(m.content, false, m.media);
      if (m.task_id && !m.resumable && (!m.status || m.status === "completed")) {
        turn.row.dataset.receiptId = m.task_id;
        turn.row.dataset.receiptStatus = "completed";
        if (Number.isFinite(m.t)) {
          turn.row.historyTime = m.t;
          turn.row.historyResult = JSON.stringify([m.content,
            (m.files || []).map(f => typeof f === "string" ? f : f.path), m.media || {}]);
        }
      }
      if (m.files && m.files.length) turn.row.append(fileCards(m.files.map(cardOf)));
      if (m.checks && m.checks.length) turn.row.append(checksCard(m.checks));
      if (m.stats) turn.row.append(runStats(m.stats));
    }
  });
  feedAfter = Math.max(feedAfter, r.share_last || 0);
}

// ---------------------------------------------------------------- 她主动说的话
// 每 15 秒问一次后台：她有没有主动找你说话；顺便告诉后台这个页面开着、在不在前台（她只在你看得到时主动说）。
let feedAfter = 0, feedBusy = false;
const feedTab = Math.random().toString(36).slice(2, 10);
function addProactive(text, id, reminder) {
  if (id && document.querySelector(`#messages [data-share="${id}"]`)) return;
  const turn = addAssistant(text);
  if (id) turn.row.dataset.share = id;
  turn.row.classList.add("proactive");
  turn.row.insertBefore(el("div", "meta note", reminder ? "定时提醒" : "主动消息"), turn.row.firstChild);
}
async function pollFeed() {
  if (feedBusy || chatTransitionPending || chatTransitionUncertain) return;
  const revision = chatViewRevision;
  feedBusy = true;
  try {
    const visible = document.visibilityState === "visible" ? 1 : 0;
    const r = await api(`/api/feed?after=${feedAfter}&visible=${visible}&tab=${feedTab}`);
    if (revision !== chatViewRevision || chatTransitionPending || chatTransitionUncertain) return;
    if (r.items.length) chatViewRevision++;
    for (const it of r.items) addProactive(it.text, it.id, it.reminder);
    feedAfter = Math.max(feedAfter, r.last || 0);
  } catch (_) { /* 后台关了：下次再试 */ } finally { feedBusy = false; }
}
setInterval(pollFeed, 15000);
document.addEventListener("visibilitychange", pollFeed);

// 当轮依据只读任务账本。记忆卡的 evidence 是那条记忆的来历，不是当轮正文快照。
const TURN_STATES = { active: "在用", corrected: "已更正", denied: "已否定", merged: "已合并", missing: "找不到原编号" };
const TURN_SOURCES = { user_stated: "你说的", agent_inferred: "远黛推测", system: "系统" };
const TURN_USES = {
  requirement: "要求", preference: "偏好", reference: "参考", history: "历史记录", background: "背景",
  exception: "本轮例外", verify: "待核实",
};
const TURN_REASONS = {
  inactive: "当时已失效", episode: "对话摘要", event: "过去的经历", past_plan: "过去的计划", lesson: "经验",
  knowledge: "资料", self: "关于远黛", stated: "你说过的事", default: "默认偏好", indexed: "相关要求",
  inferred: "推测", other_source: "其他来源", unverified: "未经核实", other_person: "关于他人", plan: "计划",
  proposal: "建议", conflict: "要求有冲突", scope_unknown: "适用范围不明", format_override: "本轮格式不同",
  scope_temporary: "原话只限当次", scope_excluded: "本轮明确排除",
  semantic_depth: "本轮可能需要展开", semantic_layout: "本轮排版可能不同", soft_length: "篇幅偏好",
  current: "本轮另有要求", exception: "本轮另有要求", fallback: "本轮未能核实适用性，只作背景",
  uncertain: "本轮字数或篇幅要求不明确",
};
function evidenceTaskId(id) {
  // /api/tasks/overview 是另一条路由，不能拿它查询旧消息。
  return typeof id === "string" && id !== "overview" && /^[A-Za-z0-9_-][A-Za-z0-9_.:-]*$/.test(id);
}
function evidenceButton(text, click) {
  const b = el("button", "ghost small", text);
  b.type = "button"; b.addEventListener("click", click);
  return b;
}
function renderTurnEvidence(box, detail, inMemory) {
  const {status, items} = detail.turn_memory;
  const notice = {
    empty: "这一轮没有选入记忆。", missing: "没有可核对的当轮依据记录。",
    failed: "这一轮读取记忆失败。", unavailable: "当轮记录还在，暂时无法核对现在的状态。",
    recorded: "当轮选入的记忆不一定影响了回答。",
  };
  const hasRefs = status === "recorded" || status === "unavailable";
  if (!Object.hasOwn(notice, status) || !Array.isArray(items) || hasRefs !== !!items.length ||
      items.some(r => !r || typeof r.id !== "string" || !r.id || !["state", "version", "source", "use"].every(k => Object.hasOwn(r, k)) ||
        (status === "recorded" && !Object.hasOwn(r, "now")))) throw new Error("当轮依据不完整");
  box.replaceChildren(el("p", "hint", notice[status]));
  if (status !== "missing" && detail.events.some(e => e.type === "task.resumed")) {
    box.append(el("p", "hint", "这是原轮的记录。继续任务时没有重新挑选记忆。"));
  }
  if (!hasRefs) return;
  const label = (map, key, fallback) => typeof key === "string" && Object.hasOwn(map, key) ? map[key] : fallback;
  const version = t => Number.isFinite(t) && t > 0 ? ` · 版本时间 ${fmtTime(t)}` : "";
  const list = el("ol");
  for (const r of items) {
    const row = el("li"), historical = r.use === "history" || r.reason === "inactive" || ["corrected", "denied"].includes(r.state);
    const use = historical ? "仅作历史记录，不是指令" : label(TURN_USES, r.use, "用途未注明");
    const reason = label(TURN_REASONS, r.reason, "");
    row.append(el("b", "", `记忆 ${r.id}`),
      el("div", "", `当时：${label(TURN_STATES, r.state, "状态不明")} · ${label(TURN_SOURCES, r.source, "来源不明")}${version(r.version)}`),
      el("div", "hint", reason ? `${use} · ${reason}` : use));
    if (status === "unavailable") row.append(el("div", "", "现在：暂时无法核对"));
    else if (r.now === "missing") row.append(el("div", "", "现在：找不到原编号。从最近删除找回会生成新编号，不能据此关联。"));
    else {
      row.append(el("div", "", `现在：${label(TURN_STATES, r.now, "状态不明")}${version(r.now_version)}`));
      if (inMemory && Object.hasOwn(TURN_STATES, r.now)) {
        const note = el("div", "hint"); note.setAttribute("role", "status");
        row.append(evidenceButton("在记忆列表中定位", () => locateEvidenceMemory(r.id, note)), note);
      }
    }
    list.append(row);
  }
  box.append(list, el("p", "hint", "记录不含当时的原话。可在记忆列表搜索编号，已更正、否定或合并的条目在“已更正与已否定”中。"));
}

// 每次选择、重读都换一个结果节点；关页或换轮后，旧请求连错误提示也不能写回。
async function readTurnEvidence(host, id, isCurrent, inMemory = false) {
  const result = el("div", "turn-evidence"); result.setAttribute("role", "status");
  host.replaceChildren(result);
  if (!evidenceTaskId(id)) { result.textContent = "这条记录没有可用的任务编号，无法核对。"; return; }
  result.setAttribute("aria-busy", "true"); result.textContent = "正在读取当轮依据…";
  const current = () => result.isConnected && isCurrent();
  let retry = false;
  try {
    const detail = await api(`/api/tasks/${encodeURIComponent(id)}?evidence=true`, undefined, "GET", 15000);
    if (!current()) return;
    if (detail?.task?.task_id !== id || !Array.isArray(detail.events)) throw new Error("任务记录不匹配");
    renderTurnEvidence(result, detail, inMemory);
    retry = detail.turn_memory.status === "unavailable";
  } catch (e) {
    if (!current()) return;
    retry = true;
    result.textContent = e?.status === 404 ? "找不到这个任务，无法核对当轮依据。" : "当轮依据读取失败，请重新读取。";
  } finally { result.removeAttribute("aria-busy"); }
  host.append(evidenceButton(retry ? "重新读取依据" : "刷新依据", () => {
    if (!current()) return;
    host.focus({preventScroll: true});
    readTurnEvidence(host, id, isCurrent, inMemory);
  }));
}
function taskEvidenceFold(card, detail, id) {
  const fold = el("details", "turn-evidence"), host = el("div");
  host.tabIndex = -1;
  fold.append(el("summary", "", "当轮依据"), host);
  const current = () => fold.isConnected && detail.open && fold.open && card.dataset.taskId === id;
  fold.addEventListener("toggle", () => {
    if (fold.isConnected && current()) readTurnEvidence(host, id, current);
    else host.replaceChildren();
  });
  return fold;
}

function locateEvidenceMemory(id, note) {
  // 只在已读列表中按原编号定位，不追随更正链、不以相同正文猜测找回后的编号。
  const m = memAll.find(item => item.id === id);
  if (!m || memoryActionPending || memoryActionUncertain || !$("#memory-read-feedback").hidden) {
    note.textContent = "当前列表暂时无法核对原编号，请在记忆读取成功后重试。"; return;
  }
  clearTimeout(memSearchTimer);
  const active = memState_(m) === "active";
  memState.targetId = active ? id : null; memState.guesses = false; memState.shown = 0;
  memState.query = id; $("#mem-search").value = id;
  $("#mem-listview").open = true;
  if (!active) { $("#mem-history").open = true; oldMemoryQuery = id; oldMemoryPage = 0; }
  renderMemoryPage();
  if (!active) {
    const page = Math.floor(oldMemoryItems.findIndex(item => item.id === id) / MEMORY_ARCHIVE_PAGE);
    if (page > 0) { oldMemoryPage = page; renderMemoryPage(); }
  }
  const root = $(active ? "#memory-list" : "#memory-old");
  const card = [...root.querySelectorAll(".memory")].find(node => node.dataset.id === id);
  const target = card?.querySelector(".m-content");
  if (target) target.focus();
  else note.textContent = "当前列表无法定位原编号，请重新读取记忆后核对。";
}

const usageFold = $("#mem-usage"), usageBody = $("#mem-usage-body");
function closeMemoryUsage() {
  usageFold.open = false; usageBody.replaceChildren();
}
async function readMemoryUsage() {
  const chat = currentChat, revision = chatViewRevision;
  const panel = el("div"), status = el("p", "hint", "正在读取当前对话…");
  status.setAttribute("role", "status"); panel.append(status); usageBody.replaceChildren(panel);
  const reload = evidenceButton("重新读取对话记录", () => {
    usageFold.querySelector("summary").focus({preventScroll: true}); readMemoryUsage();
  });
  usageBody.append(reload); reload.disabled = true;
  const current = () => {
    if (!panel.isConnected || !usageFold.open) return false;
    if (chat === currentChat && revision === chatViewRevision && !chatTransitionPending && !chatTransitionUncertain) return true;
    panel.replaceChildren(status); status.textContent = "当前对话已变化或尚未确认，请重新读取。";
    return false;
  };
  if (!current()) { reload.disabled = false; return; }
  try {
    const history = await api("/api/history", undefined, "GET", 15000);
    if (!current()) return;
    if (!history?.chat_id || history.chat_id !== chat || !Array.isArray(history.messages)) throw new Error("对话记录不匹配");
    const replies = history.messages.filter(m => m?.role === "assistant" && !m.proactive && !m.error);
    if (!replies.length) { status.textContent = "当前对话还没有可核对的回复。"; return; }
    const select = el("select"), host = el("div"); host.tabIndex = -1;
    select.setAttribute("aria-label", "选择当前对话中的回复");
    const placeholder = el("option", "", "请选择一条回复"); placeholder.value = "";
    select.append(placeholder);
    const ids = [];
    for (let i = replies.length - 1; i >= 0; --i) {
      const m = replies[i], id = evidenceTaskId(m.task_id) ? m.task_id : "";
      const preview = typeof m.content === "string" ? m.content.replace(/\s+/g, " ").trim().slice(0, 48) : "";
      const option = el("option", "", `第 ${i + 1} 条${id ? "" : "（无任务编号）"} · ${preview || fmtTime(m.t) || "回复"}`);
      option.value = String(i); select.append(option); ids[i] = id;
    }
    const view = evidenceButton("查看当轮依据", () => {
      if (!current() || !view.isConnected || host.querySelector('[aria-busy="true"]')) return;
      const id = ids[select.value];
      readTurnEvidence(host, id, () => current() && ids[select.value] === id, true);
    });
    view.disabled = true;
    select.addEventListener("change", () => {
      if (!current()) return;
      host.replaceChildren(); view.disabled = !ids[select.value];
      if (select.selectedIndex > 0 && view.disabled) host.textContent = "旧记录没有可用的任务编号，无法核对。";
    });
    status.textContent = "只列出当前对话的回复。选择后查看这一轮选入的记忆。";
    host.className = "usage-result";
    panel.append(select, view, host);
  } catch (_) {
    if (current()) status.textContent = "当前对话记录读取失败，请重新读取。";
  } finally { reload.disabled = false; }
}
usageFold.addEventListener("toggle", () => {
  if (usageFold.open) readMemoryUsage();
  else usageBody.replaceChildren();
});

// ================================================================ 记忆
let memoryReq = 0, deletedReq = 0;
let memoryActionPending = false, memoryActionUncertain = false;
function memoryActionControls() {
  document.querySelectorAll(".memory-record-action").forEach((b) => { b.disabled = memoryActionPending || memoryActionUncertain; });
  $("#memory-action-refresh").hidden = !memoryActionUncertain;
  $("#memory-action-refresh").disabled = memoryActionPending;
}
let memoryAutoKnown = false, memoryAutoPending = false, memoryAutoUncertain = false, memoryAutoRevision = 0;
function memoryAutoControls() {
  $("#memory-auto").disabled = !memoryAutoKnown || memoryAutoPending || memoryAutoUncertain;
  $("#memory-auto-check").hidden = !memoryAutoUncertain;
  $("#memory-auto-check").disabled = memoryAutoPending;
}
let memAll = [];                 // 全部记忆（新的在前），每条带 info：来龙去脉
const memState = { tab: "about", shown: 0, query: "", targetId: null, guesses: false };
const MEMORY_ARCHIVE_PAGE = 10;
let deletedItems = [], deletedPage = 0, oldMemoryItems = [], oldMemoryPage = 0, oldMemoryQuery = null, oldMemoryById = {};
function memoryArchive(box, items, page, renderItem, setPage, label) {
  const focused = document.activeElement?.closest(`#${box.id} [data-archive-page]`)?.dataset.archivePage;
  page = Math.max(0, Math.min(page, Math.max(0, Math.ceil(items.length / MEMORY_ARCHIVE_PAGE) - 1)));
  setPage(page);
  box.innerHTML = "";
  const start = page * MEMORY_ARCHIVE_PAGE, end = Math.min(start + MEMORY_ARCHIVE_PAGE, items.length);
  if (items.length > MEMORY_ARCHIVE_PAGE) {
    const nav = el("nav", "mem-pages"); nav.setAttribute("aria-label", label);
    const button = (direction, text, unavailable, delta) => {
      const b = el("button", "ghost small", text); b.type = "button"; b.dataset.archivePage = direction;
      b.setAttribute("aria-disabled", String(unavailable));
      b.addEventListener("click", () => {
        if (b.getAttribute("aria-disabled") === "true") return;
        memoryArchive(box, items, page + delta, renderItem, setPage, label);
        box.querySelector(`[data-archive-page="${direction}"]`)?.focus({ preventScroll: true });
      });
      return b;
    };
    const position = el("span", "hint", `${start + 1}–${end} / ${items.length}`);
    position.setAttribute("role", "status"); position.setAttribute("aria-live", "polite");
    nav.append(button("older", "更早", end >= items.length, 1), position, button("newer", "更新", page === 0, -1));
    box.append(nav);
  }
  for (const item of items.slice(start, end)) box.append(renderItem(item));
  if (focused) box.querySelector(`[data-archive-page="${focused}"]`)?.focus({ preventScroll: true });
}
let memoryReadKnown = false, deletedReadKnown = false;
function memoryReadStatus(part, text, retry) {
  $(`#memory-${part}-feedback`).hidden = !text;
  $(`#memory-${part}-status`).textContent = text;
  $(`#memory-${part}-retry`).hidden = !retry;
}
async function loadMemories() {
  // 恢复、撤回、找回等都会重读列表。不要把前一次核对的现状留在新列表旁边。
  const previous = usageBody.querySelector(".usage-result");
  if (previous?.childElementCount) previous.replaceChildren(el("p", "hint", "记忆列表正在更新，请重新查看当轮依据。"));
  const my = ++memoryReq, autoRevision = memoryAutoRevision; // 忽略旧列表及旧开关状态
  ++deletedReq; // 主列表刷新开始后，之前的最近删除请求也不能覆盖新状态
  memoryReadStatus("read", memoryReadKnown ? "正在读取记忆，当前显示的是上次结果。" : "正在读取记忆…", false);
  memoryReadStatus("deleted", deletedReadKnown ? "正在读取最近删除，当前显示的是上次结果。" : "等待读取最近删除…", false);
  try {
    const r = await api("/api/memories");
    if (my !== memoryReq) return false;
    if (!r || !Array.isArray(r.memories) || !r.keeper || typeof r.keeper !== "object") throw new Error("返回数据格式不正确");
    renderKeeper(r.keeper, autoRevision === memoryAutoRevision && !memoryAutoPending && !memoryAutoUncertain);
    memAll = r.memories;
    renderMemoryPage();
    memoryReadKnown = true; memoryReadStatus("read", "", false);
    return await loadDeleted();
  } catch (e) {
    if (my !== memoryReq) return false;
    memoryReadStatus("read", memoryReadKnown ? "记忆读取失败，当前显示上次结果，可能已过期。" : "记忆读取失败，尚未取得列表。", true);
    memoryReadStatus("deleted", deletedReadKnown ? "最近删除未刷新，当前显示上次结果，可能已过期。" : "最近删除尚未读取。", false);
    return false;
  }
}
$("#memory-read-retry").addEventListener("click", () => { loadMemories(); });

// 最近删除（12-05 他定的：本机删掉的留 30 天，能找回，过了 30 天彻底删掉；不上云端）
async function loadDeleted() {
  const my = ++deletedReq;
  memoryReadStatus("deleted", deletedReadKnown ? "正在读取最近删除，当前显示的是上次结果。" : "正在读取最近删除…", false);
  try {
    const r = await api("/api/memories/recently-deleted");
    if (my !== deletedReq) return false;
    if (!r || !Array.isArray(r.items)) throw new Error("返回数据格式不正确");
    deletedItems = r.items;
    renderDeleted();
    deletedReadKnown = true; memoryReadStatus("deleted", "", false);
    return true;
  } catch (_) {
    if (my !== deletedReq) return false;
    memoryReadStatus("deleted", deletedReadKnown ? "最近删除读取失败，当前显示上次结果，可能已过期。" : "最近删除读取失败，尚未取得列表。", true);
    return false;
  }
}
$("#memory-deleted-retry").addEventListener("click", () => { loadDeleted(); });
function renderDeleted() {
  $("#mem-deleted").hidden = !deletedItems.length;
  $("#mem-deleted-count").textContent = deletedItems.length ? `${deletedItems.length} 条` : "";
  memoryArchive($("#memory-deleted"), deletedItems, deletedPage, (d) => {
    const row = el("div", "mem-deleted-row");
    const body = el("div", "");
    body.append(el("span", "", d.content));
    body.append(el("small", "hint", `${fmtTime(d.at)} 删除${d.why ? `（${d.why}）` : ""} · ${d.days_left} 天后彻底删除`));
    const btn = el("button", "small memory-record-action", "找回");
    btn.type = "button"; btn.disabled = memoryActionPending || memoryActionUncertain;
    btn.addEventListener("click", () => memoryRecordAction("找回", async () => {
      await postJson(`/api/memories/recently-deleted/${encodeURIComponent(d.id)}/take-back`, {});
      toast("已找回，记忆里又有这一条了");
    }));
    row.append(body, btn);
    return row;
  }, (page) => { deletedPage = page; }, "最近删除翻页");
}

async function memoryRecordAction(label, fn) {
  if (memoryActionPending || memoryActionUncertain) return;
  memoryActionPending = true; memoryReq++; deletedReq++; memoryActionControls();
  memoryReadStatus("read", memoryReadKnown ? "记忆状态可能变化，请重新读取。" : "记忆尚未读取，请重新读取。", true);
  memoryReadStatus("deleted", deletedReadKnown ? "最近删除状态可能变化，请重新读取。" : "最近删除尚未读取。", false);
  const feedback = $("#memory-action-feedback"), status = $("#memory-action-status");
  feedback.hidden = false; status.textContent = `正在${label}…`;
  let completed = false;
  try {
    const result = await fn();
    if (result === false) { feedback.hidden = true; return; }
    completed = true;
    if (!await loadMemories()) throw new Error("刷新失败");
    status.textContent = `“${label}”已完成，记忆列表已更新。`;
  } catch (e) {
    const definite = e && typeof e.status === "number" && e.status >= 400 && e.status < 500;
    if (definite) {
      memoryActionUncertain = false;
      status.textContent = `“${label}”失败：${e.message}。记忆列表可能未更新，请核对后再操作。`;
      toast(`“${label}”失败：${e.message}`, true);
    } else {
      memoryActionUncertain = true;
      status.textContent = completed ? `“${label}”已完成，但列表未能更新：${e.message}。请重新读取。` : `“${label}”结果未确认：${e.message}。可能已执行或仍在进行，请先重新读取并检查，再决定是否重试。`;
      toast(`“${label}”结果未确认：${e.message}`, true);
    }
  } finally { memoryActionPending = false; memoryActionControls(); }
}
$("#memory-action-refresh").addEventListener("click", async () => {
  if (memoryActionPending || !memoryActionUncertain) return;
  memoryActionPending = true; memoryActionControls(); $("#memory-action-status").textContent = "正在重新读取…";
  const loaded = await loadMemories();
  if (loaded) {
    memoryActionUncertain = false;
    $("#memory-action-status").textContent = "已读取此刻的记忆状态；若之前的请求仍在处理中，状态可能再次变化，请稍后再检查。";
  } else $("#memory-action-status").textContent = "读取失败，状态仍未确认，请稍后重试。";
  memoryActionPending = false; memoryActionControls();
});

// 一条记忆现在是什么情况：active 在用 / merged 被合并 / corrected 被更正（newer：有更新的说法）/ denied 你否定的
function memState_(m) { return (m.info && m.info.state) || (m.status === "active" ? "active" : "denied"); }
const KIND_ORDER = ["fact", "preference", "plan", "event", "episode", "self", "lesson", "knowledge", "other"];
// 一次只看一类（12-06：八类摞在一页、每类五条、每条一个“否定”，他说乱）。
// “关于你”是她对他的认识，最该他看一眼、不对就改；“聊过的事”是她自己回想用的流水账，放最后。
const MEM_TABS = [   // [id, 名字, 包含的类别, 一句话说明]
  ["about", "关于你", ["fact", "preference", "plan", "event", "other"], "关于你的事实、喜好和计划"],
  ["lesson", "经验", ["lesson"], "从纠正、练习和工具使用中总结的方法"],
  ["self", "关于远黛", ["self"], "远黛的喜好、看法和承诺"],
  ["knowledge", "网络资料", ["knowledge"], "自主上网时整理的资料和来源"],
  ["episode", "对话摘要", ["episode"], "对话中的要点和结论"],
];
const MEM_PAGE = 10;
function kindOf(m) { return KIND_ORDER.includes(m.kind) ? m.kind : "other"; }
function tabOf(m) { return (MEM_TABS.find((t) => t[2].includes(kindOf(m))) || MEM_TABS[0])[0]; }
function isMemoryGuess(m) { return m.source === "agent_inferred" && tabOf(m) === "about"; }
function memMatches(m, q) {
  if (!q) return true;
  const hay = [m.content, m.evidence, m.id, ...(m.tags || [])].join(" ").toLowerCase();
  return q.toLowerCase().split(/\s+/).filter(Boolean).every((w) => hay.includes(w));
}

// 只跟随已经记录的更正、合并关系；历史内容本身不回到生效栏。
function memorySuccessors(history, byId) {
  const found = new Set(), visited = new Set();
  for (let m of history) {
    while (m && !visited.has(m.id)) {
      visited.add(m.id);
      if (memState_(m) === "active") { found.add(m.id); break; }
      m = m.info?.into && byId[m.info.into];
    }
  }
  return found;
}

// ----- 记忆星图（starmap.js）：默认收着，只露一线星空；展开看全部。点星 → 下面这张卡（和列表里同一张：原话、来历、否定）
const skyRoot = $("#mem-sky");
let skyMounted = false, seaReturn = null;
function leaveSea() {
  const previous = seaReturn;
  seaReturn = null;
  skyOpen(false);
  if (!previous) return;
  showView(previous.view, previous.tab);
  if (previous.view === "chat") setMode(previous.mode);
}
function skyOpen(open) {
  skyRoot.dataset.open = open ? "1" : "0";
  for (const node of document.querySelectorAll("#view-memory .page > :not(.memory-layout), .memory-main, .memory-tools")) node.inert = open;
  if (open) $("#view-memory").scrollTop = 0;
  if (!open) skyHide();
}
function skyHide() {
  $("#sky-card").hidden = true;
  $("#sky-card-body").innerHTML = "";
  if (window.MemSky) MemSky.unpick();
}
function skyShow(m) {
  const box = $("#sky-card-body");
  box.innerHTML = "";
  const byId = Object.fromEntries(memAll.map((x) => [x.id, x]));
  const card = renderMemory(m, byId, true);
  card.classList.add("open");
  card.querySelector(".m-content").setAttribute("aria-expanded", "true");
  box.append(card);
  $("#sky-card").hidden = false;
  skyNav();
}
// 12-09 他反馈记忆页点开卡一会儿：来回切视图、搜星星、刷新列表时，renderSky 每次都把整片星海重算一遍（bigrams+布局+突触）。
// 只有“在用的记忆集合”或搜索词真的变了才重算（id 列表拼一个签名比对），否则只更新计数和卡片，星星原地不动。
let skySig = null;
function skySignature(active, q) {
  let d = "";
  for (const m of active) d += m.id + ",";
  return active.length + "|" + q + "|" + d;
}
// 卡片上那一行：“关于你 · 3 / 31”，到头了按钮变灰
function skyNav() {
  const w = window.MemSky && MemSky.where ? MemSky.where() : null;
  $("#sky-pos").textContent = w ? `${w.name} · ${w.at} / ${w.total}` : "";
  $("#sky-prev").disabled = !w || w.at <= 1;
  $("#sky-next").disabled = !w || w.at >= w.total;
}
function skyFold(on) {
  $("#sky-card").classList.toggle("folded", on);
  $("#sky-fold").textContent = on ? "展开" : "收起";
  try { localStorage.setItem("yuandai-sky-fold", on ? "1" : "0"); } catch (_) { /* 无痕模式 */ }
}
try { skyFold(localStorage.getItem("yuandai-sky-fold") === "1"); } catch (_) { /* 无痕模式 */ }
$("#sky-prev").addEventListener("click", () => { if (window.MemSky) MemSky.step(-1); });
$("#sky-next").addEventListener("click", () => { if (window.MemSky) MemSky.step(1); });
$("#sky-fold").addEventListener("click", () => skyFold(!$("#sky-card").classList.contains("folded")));
function renderSky() {
  if (!window.MemSky) return;
  if (!skyMounted) {
    skyMounted = true;
    MemSky.mount(skyRoot, {
      onOpen: (m) => { if (skyRoot.dataset.open === "1") skyShow(m); else skyOpen(true); },
      // 点开一颗星、或飞到某片星域后出现“← 回到星海”（星海上唯一一个“回去”的按钮：卡片上不再另放 ×）
      onMode: ({ picked, away }) => { $("#sky-back").hidden = !(picked || away); },
    });
  }
  const active = memAll.filter((m) => memState_(m) === "active");
  const q = $("#sky-search").value;
  const sig = skySignature(active, q);
  if (sig !== skySig) { skySig = sig; MemSky.set(active, q); }   // 集合/搜索没变就别重算星海
  $("#sky-count").textContent = active.length ? `${active.length} 颗星` : "还没有星星";
  // 12-05 修：只刷新开着的那张卡。原来回到星海以后卡片的内容还留着，记忆一刷新又把卡片弹出来——
  // 星海是全景、哪颗都没点开，卡片却挂在那里，上一颗 / 下一颗都是灰的（他的截图就是这样）
  const shown = $("#sky-card").hidden ? null : $("#sky-card-body .memory");
  if (shown && !active.some((m) => m.id === shown.dataset.id)) skyHide();
  else if (shown) { const m = active.find((x) => x.id === shown.dataset.id); if (m) skyShow(m); }
}
$("#sky-open").addEventListener("click", () => { seaReturn = null; skyOpen(true); });
$("#sky-close").addEventListener("click", () => {
  skyOpen(false); $("#mem-listview").open = true; $("#mem-listview summary").focus();
});
$("#sea-exit").addEventListener("click", leaveSea);
$("#sky-back").addEventListener("click", () => skyHide());
// 搜星星同样加防抖（原来每敲一个字就重算整片星海）
let skySearchTimer = 0;
$("#sky-search").addEventListener("input", () => { clearTimeout(skySearchTimer); skySearchTimer = setTimeout(renderSky, 180); });
document.addEventListener("keydown", (e) => {
  if (skyRoot.dataset.open !== "1" || !skyRoot.offsetParent) return;
  if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && !$("#sky-card").hidden && !e.target.closest("input, textarea, [contenteditable]")) {
    if (MemSky.step(e.key === "ArrowLeft" ? -1 : 1)) e.preventDefault();   // 同一片里按时间走到上一颗 / 下一颗
    return;
  }
  if (e.key !== "Escape" || e.isComposing || $("dialog[open]")) return;
  if (!$("#sky-back").hidden || !$("#sky-card").hidden) $("#sky-back").click(); else leaveSea();
});

function renderMemoryPage() {
  const focusedPage = document.activeElement?.closest("#memory-list [data-mem-page]")?.dataset.memPage;
  renderSky();
  const active = memAll.filter((m) => memState_(m) === "active");
  const old = memAll.filter((m) => memState_(m) !== "active");
  const byId = Object.fromEntries(memAll.map((m) => [m.id, m]));
  const q = memState.query.trim();
  const guesses = active.filter(isMemoryGuess);
  if (!guesses.length || memState.targetId !== null) memState.guesses = false;
  $("#mem-overview-count").textContent = active.length ? `生效 ${active.length} 条` + (guesses.length ? ` · 推测 ${guesses.length} 条` : "") : "查找、添加和更正";
  const filter = $("#mem-guesses");
  filter.setAttribute("aria-pressed", String(memState.guesses));
  filter.textContent = memState.guesses ? "显示全部" : `只看推测 · ${guesses.length}`;
  // 顺序和别处统一（ced15dc）：按时间从上往下，最新的在最下面；“更早的”按钮在列表上头
  const oldest = (xs) => [...xs].sort((a, b) => (a.created_at || 0) - (b.created_at || 0));
  // 类别
  const counts = {};
  for (const m of active) counts[tabOf(m)] = (counts[tabOf(m)] || 0) + 1;
  if (!counts[memState.tab] && active.length) memState.tab = (MEM_TABS.find((t) => counts[t[0]]) || MEM_TABS[0])[0];
  filter.hidden = !guesses.length || memState.targetId !== null || (!q && memState.tab !== "about");
  const kinds = $("#mem-kinds");
  const focusedKind = kinds.contains(document.activeElement) ? document.activeElement.dataset.tab : null;
  kinds.innerHTML = "";
  for (const [id, label] of MEM_TABS) {
    if (!counts[id]) continue;
    const b = el("button", "mem-kind" + (!q && memState.tab === id ? " active" : ""));
    b.type = "button"; b.setAttribute("aria-pressed", String(!q && memState.tab === id)); b.dataset.tab = id;
    b.append(el("span", "", label), el("b", "", String(counts[id])));
    b.addEventListener("click", () => {
      clearTimeout(memSearchTimer);
      memState.tab = id; memState.shown = 0; memState.query = ""; memState.targetId = null; memState.guesses = false; $("#mem-search").value = "";
      renderMemoryPage();
    });
    kinds.append(b);
    if (id === focusedKind) b.focus({ preventScroll: true });
  }
  // 这一类一句话说明 + 要紧的数字（她猜的有几条：最该他看一眼的）
  const tab = MEM_TABS.find((t) => t[0] === memState.tab) || MEM_TABS[0];
  const inTab = active.filter((m) => tabOf(m) === tab[0]);
  $("#mem-sub").textContent = memState.guesses ? "推测仅供参考，点开可核对依据。" : tab[3];
  $("#mem-sub").hidden = (!!q && !memState.guesses) || !active.length;
  filter.parentElement.hidden = filter.hidden && $("#mem-sub").hidden;
  document.querySelector(".mem-overview").hidden = !memAll.length;
  // 列表
  const list = $("#memory-list");
  list.innerHTML = "";
  oldMemoryItems = oldest(old.filter((m) => memMatches(m, q))).reverse();
  const successors = q ? memorySuccessors(oldMemoryItems, byId) : new Set();
  const pool = memState.guesses ? guesses : q ? active : inTab;
  const items = oldest(memState.targetId !== null ? active.filter((m) => m.id === memState.targetId)
    : pool.filter((m) => successors.has(m.id) || memMatches(m, q)));
  if (!active.length && !old.length) {
    const e = el("div", "card empty-list mem-empty");
    e.append(el("b", "", "暂无记忆"),
      el("span", "", "聊天时说“记住……”，或在上方直接添加。"));
    list.append(e);
  } else if (!active.length) {
    list.append(el("div", "card empty-list", "现在没有生效的记忆。已更正与已否定的在下面。"));
  } else if (!items.length) {
    list.append(el("div", "card empty-list", oldMemoryItems.length ? `下方有 ${oldMemoryItems.length} 条匹配的历史记录。` : `没有找到和“${q}”有关的记忆`));
  } else {
    const sec = el("section", "card mem-group");
    sec.dataset.kind = q ? "search" : tab[0];
    if (q) {
      const head = el("header", "mem-group-head");
      head.append(el("h3", "", memState.targetId !== null ? "选中的记忆" : `找到 ${items.length} 条`));
      sec.append(head);
    }
    // 每页从较旧到较新排列，初始页显示最新的十条；翻页不让列表无限增长。
    memState.shown = Math.min(memState.shown, Math.floor((items.length - 1) / MEM_PAGE) * MEM_PAGE);
    const end = items.length - memState.shown, start = Math.max(0, end - MEM_PAGE);
    if (items.length > MEM_PAGE) {
      const nav = el("nav", "mem-pages");
      nav.setAttribute("aria-label", "记忆列表翻页");
      const pageButton = (direction, label, unavailable, offset) => {
        const b = el("button", "ghost small", label);
        b.type = "button"; b.dataset.memPage = direction;
        b.setAttribute("aria-disabled", String(unavailable));
        b.addEventListener("click", () => {
          if (b.getAttribute("aria-disabled") === "true") return;
          memState.shown += offset; renderMemoryPage();
          $(`#memory-list [data-mem-page="${direction}"]`)?.focus({ preventScroll: true });
        });
        return b;
      };
      const position = el("span", "hint", `${start + 1}–${end} / ${items.length}`);
      position.setAttribute("role", "status"); position.setAttribute("aria-live", "polite");
      nav.append(pageButton("older", "更早", start === 0, MEM_PAGE), position,
        pageButton("newer", "更新", memState.shown === 0, -MEM_PAGE));
      sec.append(nav);
    }
    const box = el("div", "mem-rows");
    for (const m of items.slice(start, end)) {
      const card = renderMemory(m, byId, !!q);
      if (successors.has(m.id) && !memMatches(m, q)) card.querySelector(".m-meta").append(el("span", "tag", "匹配旧说法"));
      box.append(card);
    }
    sec.append(box);
    list.append(sec);
    if (focusedPage) list.querySelector(`[data-mem-page="${focusedPage}"]`)?.focus({ preventScroll: true });
  }
  // 改过的和否定的
  $("#mem-history").hidden = !old.length;
  if (q !== oldMemoryQuery) { oldMemoryQuery = q; oldMemoryPage = 0; }
  $("#mem-history-count").textContent = q ? `匹配 ${oldMemoryItems.length} / ${old.length} 条` : `${old.length} 条`;
  oldMemoryById = byId;
  memoryArchive($("#memory-old"), oldMemoryItems, oldMemoryPage, (m) => renderMemory(m, oldMemoryById, true),
    (page) => { oldMemoryPage = page; }, "已更正与已否定翻页");
  if (q && old.length && !oldMemoryItems.length) $("#memory-old").append(el("p", "hint", "没有匹配的历史记忆。"));
}
let memSearchTimer = null;
$("#mem-guesses").addEventListener("click", () => {
  clearTimeout(memSearchTimer);
  memState.query = $("#mem-search").value;
  memState.guesses = !memState.guesses; memState.shown = 0;
  if (memState.guesses) memState.tab = "about";
  renderMemoryPage();
});
$("#mem-search").addEventListener("input", (e) => {
  clearTimeout(memSearchTimer);
  memState.targetId = null;
  memSearchTimer = setTimeout(() => { memState.query = e.target.value; memState.shown = 0; renderMemoryPage(); }, 120);
});

const MEMORY_KINDS = { preference: "喜好习惯", fact: "关于你", event: "经历", plan: "计划", other: "其他", lesson: "经验", episode: "对话摘要", self: "关于远黛", knowledge: "网络资料" };
const SELF_RETIRED = ["做到了或不用了：", "她后来说："];        // 她自己收起来的“她自己”（selfhood.py）
const MEMORY_VIA = { agent: "对话记录", auto: "自动整理", manual: "手动添加", evolve: "练习", outing: "自主上网" };

function renderKeeper(k, updateAuto = false) {
  if (!k) return;
  if (updateAuto && typeof k.enabled === "boolean") {
    $("#memory-auto").checked = k.enabled; memoryAutoKnown = true; memoryAutoControls();
  }
  const s = $("#memory-auto-status");
  s.classList.toggle("neg", !!k.last_error);
  if (k.running) s.textContent = "正在整理…";
  else if (k.last_error) s.textContent = `上次整理失败：${k.last_error}`;
  else if (k.pending) s.textContent = `${k.pending} 段对话待整理` + (k.enabled ? "，空闲时自动处理" : "");
  else if (k.last_run) s.textContent = "上次整理：" + fmtTime(k.last_run);
  else s.textContent = "";
  if (k.merge_error && !k.running) s.textContent += `${s.textContent ? " · " : ""}上次合并失败：${k.merge_error}`;
}

let memoryWorkPending = false, memoryWorkUncertain = false;
function memoryWorkControls() {
  for (const id of ["memory-organize", "memory-organize-old", "memory-merge"]) $("#" + id).disabled = memoryWorkPending || memoryWorkUncertain;
  $("#memory-work-reviewed").hidden = !memoryWorkUncertain;
}
$("#memory-work-reviewed").addEventListener("click", () => {
  memoryWorkUncertain = false; memoryWorkControls();
  $("#memory-work-notice").textContent = "请检查整理结果后，再决定是否操作。";
  $("#memory-organize").focus();
});
async function memoryWork(mode) {
  if (memoryWorkPending || memoryWorkUncertain) return;
  memoryWorkPending = true; memoryWorkControls();
  const notice = $("#memory-work-notice");
  notice.textContent = mode === "merge" ? "正在查找重复…" : "正在整理…";
  try {
    const r = await api(mode === "merge" ? "/api/memories/merge" : "/api/memories/organize", mode === "merge" ? {} : { include_old: mode === "old" });
    if (!r.ok) {
      memoryWorkUncertain = true;
      notice.textContent = "操作未完成，可能已有部分结果。请检查记忆和整理状态后再决定是否重试：" + (r.error || "原因不明");
    } else if (mode === "merge") {
      notice.textContent = r.merged.length ? `已合并 ${r.merged.length} 组，可拆开恢复原记录。` : "未发现重复记忆。";
    } else {
      const learned = r.added.filter((a) => a.kind === "lesson").length;
      notice.textContent = r.added.length || r.corrected.length
        ? `新增 ${r.added.length - learned} 条，更正 ${r.corrected.length} 条` + (learned ? `，新增经验 ${learned} 条` : "")
        : (r.turns ? "没有新增或更正的记忆。" : "没有待整理的对话。");
    }
  } catch (err) {
    memoryWorkUncertain = true;
    notice.textContent = "结果未确认，任务可能仍在进行或已有部分结果。请检查记忆和整理状态后再决定是否重试。";
  } finally {
    memoryWorkPending = false; memoryWorkControls(); loadMemories();
  }
}
$("#memory-organize").addEventListener("click", () => memoryWork("recent"));
$("#memory-organize-old").addEventListener("click", () => memoryWork("old"));
$("#memory-merge").addEventListener("click", () => memoryWork("merge"));
// ----- 按意思找记忆（向量服务）
let meaningInfo = null, meaningDirty = false, meaningPending = false, meaningRevision = 0, meaningLoadRevision = 0, meaningSelected = "";
function setMeaningResult(text, cls) { const r = $("#mn-result"); r.textContent = text; r.className = "test-result " + (cls || ""); r.title = ""; }
function meaningButtons() { $("#mn-save").disabled = $("#mn-test").disabled = meaningPending || !meaningInfo; }
function meaningEdited() { meaningDirty = true; meaningRevision++; setMeaningResult("有未保存的编辑。", "warn"); }

function meaningStatusText(m) {
  if (!m.enabled) return [m.problem ? `只按关键词检索：${m.problem}` : "只按关键词检索", "warn"];
  if (m.error) return [`语义检索失败，暂时只按关键词检索：${m.error}`, "neg"];
  return [`已开启${m.cached ? `（已缓存 ${m.cached} 条记忆）` : ""}`, "ok"];
}
function renderMeaning(keepSelection) {
  const m = meaningInfo;
  if (!m) return;
  const sel = $("#mn-provider");
  const current = keepSelection ? sel.value : m.provider;
  sel.innerHTML = "";
  for (const p of m.providers) { const o = document.createElement("option"); o.value = p.id; o.textContent = p.name; sel.append(o); }
  sel.value = current || m.provider;
  if (!keepSelection) { $("#mn-url").value = m.base_url || ""; $("#mn-model").value = m.model || ""; $("#mn-key").value = ""; meaningSelected = sel.value; }
  updateMeaningForm();
  if (!keepSelection) { const [t, c] = meaningStatusText(m); setMeaningResult(t, c); }
}
function updateMeaningForm() {
  const p = meaningInfo.providers.find((x) => x.id === $("#mn-provider").value) || meaningInfo.providers[0];
  $("#mn-custom").hidden = p.id !== "custom";
  const showKey = !!p.key_env && p.id !== "off";
  $("#mn-key-field").hidden = !showKey;
  const link = $("#mn-key-link");
  link.hidden = !p.key_url; if (p.key_url) link.href = p.key_url;
  const shared = { SILICONFLOW_API_KEY: "语音、聊天模型里填过硅基流动的 Key 也算", OPENAI_API_KEY: "聊天模型里填过 OpenAI 的 Key 也算" }[p.key_env] || "";
  $("#mn-key").placeholder = p.key_saved ? "已保存，不改就留空" : (p.needs_key ? "粘贴 Key" : "没有就留空");
  $("#mn-key-hint").textContent = p.key_saved ? `已保存 ${p.key_masked}（${shared || "不改就留空"}）` : (shared ? `还没有 Key。${shared}` : "");
}
async function loadMeaning() {
  const request = ++meaningLoadRevision, revision = meaningRevision;
  try {
    const info = await api("/api/memory/meaning");
    if (request !== meaningLoadRevision || revision !== meaningRevision || meaningDirty || meaningPending) return;
    meaningInfo = info; renderMeaning(false); meaningButtons();
  } catch (e) { if (request === meaningLoadRevision && !meaningDirty && !meaningPending) setMeaningResult("读取设置失败：" + e.message, "neg"); }
}
for (const id of ["mn-url", "mn-model", "mn-key"]) $("#" + id).addEventListener("input", meaningEdited);
$("#mn-provider").addEventListener("change", () => {
  if ($("#mn-key").value && !confirm("切换服务会清除尚未保存的 Key。确定切换吗？")) { $("#mn-provider").value = meaningSelected; return; }
  $("#mn-key").value = ""; meaningSelected = $("#mn-provider").value; meaningEdited(); updateMeaningForm();
});
async function meaningAction(test) {
  if (meaningPending || !meaningInfo) return;
  const revision = meaningRevision;
  const body = { provider: $("#mn-provider").value, base_url: $("#mn-url").value.trim(),
    model: $("#mn-model").value.trim(), api_key: $("#mn-key").value.trim() };
  meaningPending = true; meaningLoadRevision++; meaningButtons(); setMeaningResult(test ? "正在保存并测试…" : "正在保存…", "");
  let saved = false;
  try {
    const r = await api("/api/memory/meaning", body);
    saved = true; meaningInfo = r.meaning;
    if (meaningRevision !== revision) { meaningDirty = true; setMeaningResult("之前的设置已保存，当前编辑尚未保存。", "warn"); return; }
    meaningDirty = false; renderMeaning(false);
    const m = r.meaning;
    if (!test) { setMeaningResult(m.enabled ? "已保存" : "已保存。" + (m.provider === "off" ? "只按关键词检索。" : "语义检索未开启：" + m.problem), m.enabled ? "ok" : "warn"); return; }
    if (!m.enabled) { setMeaningResult("还不能测试：" + m.problem, "warn"); return; }
    const result = await api("/api/memory/meaning/test", {});
    if (meaningRevision !== revision) { setMeaningResult("设置已变化，之前的测试结果不适用于当前编辑。", "warn"); return; }
    if (!result.ok) { setMeaningResult("测试没成功：" + result.error, "neg"); return; }
    const [a, b] = result.pairs;
    setMeaningResult(`可用（${result.ms} 毫秒）`, a.score > b.score ? "ok" : "warn");
    $("#mn-result").title = `“${result.query}”和“${a.text}”相近度 ${a.score}，和“${b.text}”只有 ${b.score}——意思相近的分数更高`;
  } catch (e) {
    if (saved) setMeaningResult("设置已保存，但测试未完成。" + (meaningDirty ? "当前编辑尚未保存。" : "") + e.message, "neg");
    else if (meaningDirty || meaningRevision !== revision) setMeaningResult("保存结果未确认，当前编辑仍保留。请检查已保存设置后再操作：" + e.message, "neg");
    else setMeaningResult("保存结果未确认，请检查已保存设置后再操作：" + e.message, "neg");
  } finally { meaningPending = false; meaningButtons(); }
}
$("#mn-save").addEventListener("click", () => meaningAction(false));
$("#mn-test").addEventListener("click", () => meaningAction(true));
meaningButtons();

$("#memory-auto").addEventListener("change", async (e) => {
  if (memoryAutoPending || memoryAutoUncertain || !memoryAutoKnown) return;
  const enabled = e.target.checked;
  memoryAutoPending = true; memoryAutoRevision++; memoryReq++; memoryAutoControls();
  $("#memory-auto-notice").textContent = "正在保存开关状态…";
  try {
    const r = await api("/api/memory/auto", { enabled });
    if (!r.keeper || typeof r.keeper.enabled !== "boolean") throw new Error("没有返回开关状态");
    renderKeeper(r.keeper, true); $("#memory-auto-notice").textContent = "开关状态已保存。";
  } catch (err) {
    memoryAutoUncertain = true;
    $("#memory-auto-notice").textContent = "保存结果未确认，当前显示不一定是实际状态。请重新读取后再操作。";
  } finally { memoryAutoPending = false; memoryAutoControls(); }
});
$("#memory-auto-check").addEventListener("click", async () => {
  if (memoryAutoPending || !memoryAutoUncertain) return;
  memoryAutoPending = true; memoryAutoRevision++; memoryReq++; memoryAutoControls();
  $("#memory-auto-notice").textContent = "正在读取开关状态…";
  try {
    const r = await api("/api/memories");
    if (!r.keeper || typeof r.keeper.enabled !== "boolean") throw new Error("没有返回开关状态");
    memoryAutoUncertain = false; renderKeeper(r.keeper, true);
    $("#memory-auto-notice").textContent = "已读取此刻的开关状态。若之前的请求仍在处理中，状态可能再次变化，请稍后再检查。";
  } catch (err) { $("#memory-auto-notice").textContent = "读取失败，状态仍未确认。请稍后重试。"; }
  finally { memoryAutoPending = false; memoryAutoControls(); }
});

function memWho(m) {
  if (m.kind === "lesson" && (m.tags || []).some((t) => t.startsWith("tool:"))) return "工具使用经验";
  if (m.kind === "lesson" && m.via === "evolve") return "练习总结";
  if (m.kind === "self" && m.source === "agent_inferred") return "远黛自述";
  if (m.kind === "knowledge") return "网络资料";
  return m.kind === "lesson" ? "来自你的纠正" : m.kind === "episode" ? "对话摘要" : m.source === "agent_inferred" ? "推测" : m.source === "system" ? "系统" : "你说的";
}
// 记忆的日子：最近的说“今天 / 昨天 / 3 天前”，更早的说几月几日（不是今年再带上年份）
function memDate(t) {
  if (!t) return "";
  const d = new Date(t * 1000), now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000;
  if (t >= start) return "今天";
  if (t >= start - 86400) return "昨天";
  const days = Math.ceil((start - t) / 86400);
  if (days <= 6) return `${days} 天前`;
  return (d.getFullYear() === now.getFullYear() ? "" : `${d.getFullYear()} 年 `) + `${d.getMonth() + 1} 月 ${d.getDate()} 日`;
}

function draftMemoryCorrection(m) {
  const input = $("#input");
  if (running || voice.on || chatTransitionPending || chatTransitionUncertain) return hintToast("请等当前对话结束后再更正。");
  if (input.value || pendingFiles.length || pendingImages.length) return hintToast("对话中还有草稿或附件，请先处理后再更正。");
  const replacement = prompt(`更正这条记忆：\n${m.content}\n\n输入新的说法。会先放进对话框，发送后再由远黛处理。`, "");
  if (!replacement?.trim()) return;
  if (replacement.trim().length > 300) return hintToast("新的说法请控制在 300 字以内。");
  cancelClosing(); showView("chat"); setMode("chat");
  input.value = `请更正记忆 [${m.id}]，以这条新说法为准：${replacement.trim()}`;
  input.dispatchEvent(new Event("input", { bubbles: true })); input.focus();
}

function renderMemory(m, byId = {}, showKind = false) {
  const state = memState_(m);
  const info = m.info || {};
  const card = el("div", "memory" + (state !== "active" ? " negated " + state : ""));
  card.dataset.id = m.id;
  const body = el("div", "m-body");
  const content = el("button", "m-content", m.content);
  content.type = "button";
  content.setAttribute("aria-expanded", "false");
  body.append(content);
  const meta = el("div", "m-meta");
  // 一行里只摆要紧的：是不是她猜的（不对就该否定）、什么时候记的、合并 / 更正过；“你说的 · 自动整理”这类来历点开再看
  const guess = isMemoryGuess(m);
  if (guess) meta.append(el("span", "who guess", "推测"));
  else if (m.via === "manual" && memWho(m) === "你说的") meta.append(el("span", "who", "你写的"));
  if (m.created_at) meta.append(el("span", "", memDate(m.created_at)));
  if ((showKind || state !== "active") && MEMORY_KINDS[m.kind]) meta.append(el("span", "tag", MEMORY_KINDS[m.kind]));
  if ((info.parts || []).length) meta.append(el("span", "tag", `合并了 ${info.parts.length} 条`));
  if (m.replaces && state === "active") meta.append(el("span", "", "更正过"));
  if (m.core && state === "active") meta.append(el("span", "tag", "常记着"));   // 不管聊什么她都记着（memory_core）
  (m.tags || []).filter((t) => t.startsWith("tool:")).forEach((t) => meta.append(el("span", "tag", `用 ${t.slice(5)} 的经验`)));
  if (state === "merged") meta.append(el("span", "badge", "已合并进新的一条"));
  else if (state === "corrected") meta.append(el("span", "badge warn", info.newer ? "有更新的说法" : "已更正"));
  else if (state === "denied") {
    const last = (m.events || []).filter((e) => e.action === "negated").pop();
    const why = (last && last.reason) || "";
    const retired = m.kind === "self" && SELF_RETIRED.find((p) => why.startsWith(p));
    if (retired) meta.append(el("span", "badge", (retired === SELF_RETIRED[0] ? "收起来了：" : "改了主意：") + why.slice(retired.length)));
    else meta.append(el("span", "badge neg", "已否定" + (why ? `：${why}` : "")));
  }
  // 展开看：依据、合并来历、被谁替代
  const toolNote = (m.tags || []).some((t) => t.startsWith("tool:"));     // 她做事时自己摸索的工具经验（detours.py）
  body.append(meta);
  // 点这一行展开：依据、来历、否定（以前每行都摆着“否定”和“依据和来历”）
  body.addEventListener("click", (e) => {
    if ((e.target === content || !e.target.closest("a, button")) && !getSelection().toString()) {
      card.classList.toggle("open");
      content.setAttribute("aria-expanded", String(card.classList.contains("open")));
    }
  });
  const more = body;
  const inner = el("div", "m-more-body m-more");
  if (m.evidence) inner.append(el("div", "m-evidence", toolNote || m.via === "evolve" ? `依据：${m.evidence}` : m.kind === "lesson" ? `纠正原文：“${m.evidence}”`
    : m.kind === "episode" ? `对话开头：“${m.evidence}”` : m.kind === "self" && m.source === "agent_inferred" ? `远黛原话：“${m.evidence}”`
    : `依据：“${m.evidence}”`));
  if ((info.parts || []).length) {
    inner.append(el("div", "m-sub", "由这几条合成："));
    const ul = el("ul", "m-parts");
    for (const id of info.parts) ul.append(el("li", "", (byId[id] && byId[id].content) || id));
    inner.append(ul);
  }
  if (info.into && byId[info.into]) {
    const next = byId[info.into];
    const label = state === "merged" ? "合并进了：" : memState_(next) === "active" ? "现在的说法：" : "后来改为：";
    inner.append(el("div", "m-sub", label + next.content));
  }
  if (m.replaces && byId[m.replaces]) inner.append(el("div", "m-sub", "以前记的是：" + byId[m.replaces].content));
  if (!inner.children.length) inner.append(el("div", "m-sub", "没有记下原话"));
  inner.append(el("div", "m-sub m-origin", [memWho(m), MEMORY_VIA[m.via] && m.kind !== "episode" ? MEMORY_VIA[m.via] : "",
    m.created_at ? fmtTime(m.created_at) : ""].filter(Boolean).join(" · ")));
  more.append(inner);
  card.append(body);

  const acts = el("div", "m-acts");
  const act = (label, title, fn) => {
    const b = el("button", "ghost small memory-record-action", label);
    b.type = "button"; b.title = title; b.disabled = memoryActionPending || memoryActionUncertain;
    b.addEventListener("click", () => memoryRecordAction(label, fn));
    acts.append(b);
  };
  if (state === "active") {
    act("否定", "不再作为依据（原文保留，可撤回）", async () => {
      const reason = prompt("为什么这条不再适用？（可以不填）", "");
      if (reason === null) return false;
      await api(`/api/memories/${encodeURIComponent(m.id)}/forget`, { reason });
    });
    if ((info.parts || []).length) act("拆开", "恢复成原来的几条", async () => {
      const r = await api(`/api/memories/${encodeURIComponent(m.id)}/split`, {});
      toast(`已拆开，恢复了 ${r.restored.length} 条`);
    });
  } else if (state === "corrected") {   // 用回这条后，同一更正链的别的说法失效
    act("用回这个说法", "以这条为准，现在的说法留着、标成被替代", () => api(`/api/memories/${encodeURIComponent(m.id)}/restore`, {}));
  } else if (state === "denied") {
    act("撤回否定", "让这条记忆重新生效", () => api(`/api/memories/${encodeURIComponent(m.id)}/restore`, {}));
  }
  // 12-05 他说：语音转错、误输入的不是真的记忆，可以清掉。真的记忆用“否定”（原文保留）
  if (["active", "denied", "corrected"].includes(state) && !(info.parts || []).length) {
    // 删掉的进“最近删除”，30 天内能找回：不再弹确认框（他要手动操作越少越好）
    act("删除", "只用于识别错误、误输入等不是记忆的内容。30 天内可以在“最近删除”找回", async () => {
      await api(`/api/memories/${encodeURIComponent(m.id)}/purge`, {});
      toast("已删除。30 天内可以在“最近删除”找回");
    });
  }
  if (state === "active" && tabOf(m) === "about" && !(info.parts || []).length && m.id && /^[A-Za-z0-9._:-]{1,80}$/.test(m.id)) {
    const edit = el("button", "ghost small memory-record-action mem-correct", "在对话中更正");
    edit.type = "button"; edit.disabled = memoryActionPending || memoryActionUncertain;
    edit.addEventListener("click", () => draftMemoryCorrection(m));
    acts.append(edit);
  }
  if (acts.children.length) inner.append(acts);
  return card;
}

let memoryAddPending = false, memoryAddUncertain = false, memoryAddRevision = 0;
for (const id of ["memory-content", "memory-kind"]) {
  $("#" + id).addEventListener("input", () => { memoryAddRevision++; });
  $("#" + id).addEventListener("change", () => { memoryAddRevision++; });
}
function memoryAddControls() {
  $("#memory-submit").disabled = memoryAddPending || memoryAddUncertain;
  $("#memory-add-reviewed").hidden = !memoryAddUncertain;
}
$("#memory-add-reviewed").addEventListener("click", () => {
  memoryAddUncertain = false; memoryAddControls();
  $("#memory-add-status").textContent = "请核对内容后再决定是否提交，避免重复记住。";
  $("#memory-content").focus();
});
$("#memory-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (memoryAddPending || memoryAddUncertain) return;
  const raw = $("#memory-content").value, content = raw.trim(), kind = $("#memory-kind").value;
  if (!content) return;
  const revision = memoryAddRevision, search = $("#mem-search").value, tab = memState.tab;
  memoryAddPending = true; memoryAddControls(); $("#memory-add-status").textContent = "正在记住…";
  try {
    await api("/api/memories", { content, tags: [], kind });
    const unchanged = revision === memoryAddRevision && $("#memory-content").value === raw && $("#memory-kind").value === kind;
    if (unchanged) $("#memory-content").value = "";
    if (unchanged && $("#mem-search").value === search && memState.tab === tab) {
      clearTimeout(memSearchTimer); memState.query = ""; memState.targetId = null; memState.guesses = false; $("#mem-search").value = "";
      memState.tab = tabOf({ kind }); memState.shown = 0;
    }
    $("#memory-add-status").textContent = unchanged ? "已记住。" : "之前的内容已记住，当前编辑尚未提交。";
    loadMemories();
  } catch (err) {
    const definite = err && typeof err.status === "number" && err.status >= 400 && err.status < 500;
    if (definite) {
      memoryAddUncertain = false;
      $("#memory-add-status").textContent = `记忆提交失败：${err.message}。上次提交：${content}`;
      toast("记忆提交失败：" + err.message, true);
    } else {
      memoryAddUncertain = true;
      $("#memory-add-status").textContent = `结果未确认，可能已经记住。请先检查记忆列表，再决定是否重新提交。上次提交：${content}（${err.message}）`;
      toast("记忆提交结果未确认，请先检查列表：" + err.message, true);
    }
    loadMemories();
  } finally { memoryAddPending = false; memoryAddControls(); }
});

// ================================================================ Skills / MCP
const SKILL_STATUS = { enabled: ["已启用", "ok"], disabled: ["已停用", ""], pending: ["已停用", ""] };
const skillOpen = new Set();        // 展开了“详情”的 Skill
const MCP_STATUS = { connected: ["已连接", "ok"], connecting: ["连接中", "warn"], error: ["连接失败", "neg"], disabled: ["已停用", ""],
  login: ["要登录", "warn"] };
// 网页登录（OAuth）的“去登录 ↗”：在浏览器里打开平台的授权页，他点“允许”后平台跳回远黛
function externalLink(a, url) {
  try { const u = new URL(url); if (!["http:", "https:"].includes(u.protocol)) throw new Error("不支持的链接"); a.href = u.href; a.removeAttribute("aria-disabled"); a.removeAttribute("title"); return true; }
  catch (_) { a.removeAttribute("href"); a.setAttribute("aria-disabled", "true"); a.title = "链接无效或不受支持"; return false; }
}
function loginLink(url, name) {
  const a = el("a", "primary small login-link", `去登录${name ? " " + name : ""} ↗`);
  externalLink(a, url); a.target = "_blank"; a.rel = "noopener noreferrer";
  return a;
}

var mcpBase = null;          // 保存时带上读取过的版本，避免覆盖其他地方的修改
var mcpDirty = false;
var mcpSaving = false, mcpReconnectPending = false, mcpQueued = false, mcpConflict = false, mcpLoadRevision = 0, mcpInspectedText = null;
var extPoll = 0;
function mcpConflictControls(show) {
  $("#mcp-show-disk").hidden = !show; $("#mcp-read-disk").hidden = !show; $("#mcp-keep-edit").hidden = !show;
  if (!show) { mcpInspectedText = null; $("#mcp-disk-box").hidden = true; $("#mcp-disk-text").value = ""; }
}
function mcpNeedsReview(message) {
  mcpConflict = true; mcpQueued = false; mcpConflictControls(true);
  $("#mcp-path").textContent = message;
}
async function loadMcpConfig() {
  const revision = ++mcpLoadRevision;
  const c = await api("/api/mcp/config");
  if (revision !== mcpLoadRevision || mcpSaving || mcpReconnectPending) return;
  if (!mcpDirty && !mcpConflict) {
    $("#mcp-config").value = c.text; mcpBase = c.text; mcpDirty = false;
    $("#mcp-path").textContent = "保存在 " + c.path;
  } else if (mcpBase === null && mcpDirty) {
    mcpNeedsReview("读取前已有编辑，请先核对磁盘版本；当前编辑仍保留。若确认已合并，可选择保留编辑。");
  }
}
let skillInfo = null;
const mcpDetailsOpen = new Set();
let skillKnown = false, skillReadStale = false, skillPending = false, skillUncertain = false, skillChecking = false, skillChecked = false, skillRevision = 0;
function skillControls() {
  const blocked = !skillKnown || skillReadStale || skillPending || skillUncertain || skillChecking;
  $("#skill-install").disabled = blocked;
  document.querySelectorAll(".skill-action").forEach((b) => { b.disabled = blocked; });
  $("#skill-check").hidden = !skillUncertain;
  $("#skill-check").disabled = skillPending || skillChecking;
  $("#skill-reviewed").hidden = !skillUncertain;
  $("#skill-reviewed").disabled = !skillChecked || skillPending || skillChecking;
}
function extensionsValid(info) { return info && Array.isArray(info.skills) && info.mcp && Array.isArray(info.mcp.servers); }
async function loadExtensions(withConfig, recover = false) {
  if (withConfig) loadMcpConfig().catch((e) => toast(e.message, true));
  if (skillPending || skillChecking || (skillUncertain && !recover)) return;
  const revision = ++skillRevision;
  if (recover) { skillChecking = true; skillChecked = false; skillControls(); }
  try {
    const info = await api("/api/extensions", undefined, undefined, 15000);
    if (revision !== skillRevision || skillPending) return;
    if (!extensionsValid(info)) throw new Error("技能和工具状态不完整");
    skillKnown = true; skillReadStale = false; $("#skill-read-feedback").hidden = true; renderExtensions(info);
    if (recover) { skillChecked = true; $("#skill-status").textContent = "已读取当前列表，请检查技能、历史版本及工具登录状态；先前操作可能仍在处理。"; }
  } catch (e) {
    if (revision === skillRevision) {
      if (!skillKnown || recover) { skillUncertain = true; $("#skill-status").textContent = "读取失败，状态未确认；请重新读取。"; }
      else { skillReadStale = true; $("#skill-read-feedback").hidden = false; $("#skill-read-status").textContent = "刷新失败，以下为上次读取的工具和技能；请重新读取后再操作。"; }
    }
  } finally { if (recover) skillChecking = false; skillControls(); }
}
function renderExternalExtensions(info) {
  if (!skillPending && !skillUncertain && !skillChecking && extensionsValid(info)) {
    skillRevision++; skillKnown = true; skillReadStale = false; $("#skill-read-feedback").hidden = true; renderExtensions(info); skillControls();
  }
}
$("#skill-read-retry").addEventListener("click", () => loadExtensions(false));
$("#skill-check").addEventListener("click", () => loadExtensions(false, true));
$("#skill-reviewed").addEventListener("click", () => {
  if (!skillUncertain || !skillChecked || skillPending || skillChecking) return;
  skillUncertain = false; skillChecked = false; skillControls();
  $("#skill-status").textContent = "请核对后再操作；先前的请求仍可能稍后完成。";
});
$("#mcp-config").addEventListener("input", () => { mcpDirty = true; });

function extensionEmpty(label) {
  const box = el("div", "empty-list extension-empty");
  box.append(el("span", "", `还没有${label}。`));
  const browse = el("button", "ghost small", "浏览扩展");
  browse.type = "button";
  browse.setAttribute("aria-label", `浏览扩展以添加${label}`);
  browse.addEventListener("click", () => {
    showSettingsTab("ext");
    setCatalogFilter(label === "工具" ? "mcp" : "skill");
    $("#catalog-search").focus();
  });
  box.append(browse);
  return box;
}

// 只筛选当前安装的条目；删除记录、遮盖警告和读取错误始终保留。
const INSTALLED_PAGE_SIZE = 8, SKILL_REMOVED_PAGE_SIZE = 5;
const installedPage = {skill: 0, mcp: 0};
let skillRemovedPage = 0, skillRemovedOpen = false;
function filterInstalled(kind) {
  const input = $(`#${kind}-search`), list = $(`#${kind}-list`), nav = $(`#${kind}-pages`);
  const query = input.value.trim().toLocaleLowerCase();
  const items = [...list.querySelectorAll(':scope > [data-installed-search]')];
  const matches = items.filter(item => !query || item.dataset.installedSearch.includes(query));
  installedPage[kind] = Math.min(installedPage[kind], Math.max(0, Math.ceil(matches.length / INSTALLED_PAGE_SIZE) - 1));
  const start = installedPage[kind] * INSTALLED_PAGE_SIZE, end = Math.min(start + INSTALLED_PAGE_SIZE, matches.length);
  const visible = new Set(matches.slice(start, end));
  for (const item of items) item.hidden = !visible.has(item);
  $(`#${kind}-search-box`).hidden = items.length === 0 && !input.value;
  $(`#${kind}-no-match`).hidden = !query || matches.length > 0;
  nav.hidden = matches.length <= INSTALLED_PAGE_SIZE;
  nav.querySelector('[role=status]').textContent = matches.length ? `${start + 1}–${end} / ${matches.length}` : '';
  nav.querySelector('[data-page=previous]').setAttribute('aria-disabled', String(start === 0));
  nav.querySelector('[data-page=next]').setAttribute('aria-disabled', String(end >= matches.length));
}
for (const kind of ['skill', 'mcp']) {
  $(`#${kind}-search`).addEventListener('input', () => { installedPage[kind] = 0; filterInstalled(kind); });
  $(`#${kind}-pages`).addEventListener('click', (e) => {
    const button = e.target.closest('button[data-page]');
    if (!button || button.getAttribute('aria-disabled') === 'true') return;
    installedPage[kind] += button.dataset.page === 'next' ? 1 : -1;
    filterInstalled(kind);
  });
}

function renderExtensions(info) {
  skillInfo = info;
  const sl = $("#skill-list");
  const oldRemoved = sl.querySelector('.skill-removed-history');
  if (oldRemoved) skillRemovedOpen = oldRemoved.open;
  const focusedRemoved = document.activeElement?.closest('.skill-removed-pages button')?.dataset.page;
  sl.innerHTML = "";
  $("#skill-count").textContent = info.skills.length ? `${info.skills.length} 个` : "";
  if (!info.skills.length) sl.append(extensionEmpty("技能"));
  for (const s of info.skills) {
    const wrap = el("div", "skill-wrap" + (skillOpen.has(s.name) ? " open" : ""));
    wrap.dataset.installedSearch = [s.name, s.description, s.source_text, ...(s.warnings || [])].filter(Boolean).join(' ').toLocaleLowerCase();
    const card = el("div", "memory");
    const body = el("div", "m-body");
    body.append(el("div", "m-content", s.name));
    const desc = el("div", "tool-names", s.description);
    desc.title = s.description;
    body.append(desc);
    // 一行只说要紧的：关着的写“已停用”，她自己写的写出来，有毛病的标出来；来源、版本、评估用例放进“详情”
    const on = s.status === "enabled";
    const open = skillOpen.has(s.name);
    const meta = el("div", "m-meta");
    if (!on) meta.append(el("span", "badge", (SKILL_STATUS[s.status] || [s.status])[0]));
    if (s.created_by === "yuandai") meta.append(el("span", "", "远黛写的"));
    (s.warnings || []).forEach((w) => meta.append(el("span", "badge warn", w)));
    if (open) {
      if (s.created_by !== "yuandai" && s.source_text) meta.append(el("span", "", s.source_text));
      if (s.version) meta.append(el("span", "", "版本 " + s.version));
      if (s.has_evals) meta.append(el("span", "badge", "有评估用例"));
    }
    if (meta.childNodes.length) body.append(meta);
    if (!on) card.classList.add("off");
    const btns = el("div", "skill-btns");
    const btn = el("button", on ? "ghost small" : "primary small", on ? "停用" : "启用");
    btn.classList.add("skill-action");
    btn.addEventListener("click", () => skillAction(`/api/skills/${encodeURIComponent(s.name)}`, { enabled: !on }, btn, on ? "已停用" : "已启用"));
    const more = el("button", "ghost small skill-more", skillOpen.has(s.name) ? "收起" : "详情");
    more.type = "button"; more.setAttribute("aria-expanded", String(open));
    more.setAttribute("aria-label", `${open ? "收起" : "查看"} ${s.name} 的详情`);
    more.addEventListener("click", () => {
      if (skillOpen.has(s.name)) skillOpen.delete(s.name); else skillOpen.add(s.name);
      renderExtensions(skillInfo);
      // 重绘详情会替换按钮；把焦点送回同一个技能，键盘用户才能继续操作。
      const replacement = [...$("#skill-list").querySelectorAll(".skill-more")]
        .find((button) => button.dataset.skillName === s.name);
      if (replacement) replacement.focus();
    });
    more.dataset.skillName = s.name;
    btns.append(btn, more);
    if (open && s.installed_from) {
      const up = el("button", "ghost small", "更新");
      up.classList.add("skill-action");
      up.title = "从 " + s.installed_from + " 下载最新版（旧版本保留在历史里）";
      up.addEventListener("click", () => skillAction(`/api/skills/${encodeURIComponent(s.name)}/update`, {}, up, "检查更新"));
      btns.append(up);
    }
    if (open && !s.read_only) {
      const del = el("button", "ghost small danger skill-action", "删除");
      del.addEventListener("click", () => {
        if (!confirm(`删除“${s.name}”？可以在历史版本中恢复。`)) return;
        skillAction(`/api/skills/${encodeURIComponent(s.name)}/delete`, {}, del, "已删除");
      });
      btns.append(del);
    }
    card.append(body, btns);
    wrap.append(card);
    if (skillOpen.has(s.name)) {
      const panel = el("div", "skill-detail", "读取中…");
      wrap.append(panel);
      loadSkillDetail(s.name, panel);
    }
    sl.append(wrap);
  }
  for (const sh of info.skill_shadowed || []) sl.append(el("div", "hint", `${sh.path} 里也有一个 ${sh.name}，被同名的盖住了，没有使用。`));
  const removed = info.skill_removed || [];
  if (removed.length) {
    skillRemovedPage = Math.min(skillRemovedPage, Math.max(0, Math.ceil(removed.length / SKILL_REMOVED_PAGE_SIZE) - 1));
    const history = el('details', 'skill-removed-history'); history.open = skillRemovedOpen;
    history.append(el('summary', '', `已删除的技能（${removed.length}）`));
    history.addEventListener('toggle', () => { if (history.isConnected) skillRemovedOpen = history.open; });
    const nav = el('nav', 'mem-pages skill-removed-pages'); nav.setAttribute('aria-label', '已删除的技能翻页');
    const previous = el('button', 'ghost small', '上一页'), position = el('span', 'hint'), next = el('button', 'ghost small', '下一页');
    previous.type = next.type = 'button'; previous.dataset.page = 'previous'; next.dataset.page = 'next';
    position.setAttribute('role', 'status'); position.setAttribute('aria-live', 'polite'); nav.append(previous, position, next);
    nav.hidden = removed.length <= SKILL_REMOVED_PAGE_SIZE; history.append(nav);
    const rows = removed.map(r => {
      const row = el('div', 'skill-fact skill-removed');
      row.append(el('span', 'hint', `${r.name}（${r.at}${r.version ? '，版本 ' + r.version : ''}）` + (r.note ? ` · 删除说明：${r.note}` : '')));
      const b = el('button', 'ghost small skill-action', '恢复'); b.type = 'button';
      b.setAttribute('aria-label', `恢复 ${r.name}`);
      b.addEventListener('click', () => skillAction(`/api/skills/${encodeURIComponent(r.name)}/restore`, {id:r.id}, b, '已恢复'));
      row.append(b); history.append(row); return row;
    });
    const update = () => {
      const start = skillRemovedPage * SKILL_REMOVED_PAGE_SIZE, end = Math.min(start + SKILL_REMOVED_PAGE_SIZE, rows.length);
      rows.forEach((row, index) => { row.hidden = index < start || index >= end; });
      position.textContent = `${start + 1}–${end} / ${rows.length}`;
      previous.setAttribute('aria-disabled', String(start === 0)); next.setAttribute('aria-disabled', String(end >= rows.length));
    };
    nav.addEventListener('click', event => {
      const button = event.target.closest('button[data-page]');
      if (!button || button.getAttribute('aria-disabled') === 'true') return;
      skillRemovedPage += button.dataset.page === 'next' ? 1 : -1; update();
    });
    update(); sl.append(history);
    if (focusedRemoved) nav.querySelector(`[data-page="${focusedRemoved}"]`)?.focus({preventScroll:true});
  } else { skillRemovedPage = 0; skillRemovedOpen = false; }
  for (const e of info.skill_errors || []) sl.append(el("div", "hint err", `无法读取 ${e.path}：${e.error}`));

  const ml = $("#mcp-list");
  ml.innerHTML = "";
  if (info.mcp.config_error) ml.append(el("div", "hint err", "配置有问题：" + info.mcp.config_error));
  if (!info.mcp.servers.length && !info.mcp.config_error) ml.append(extensionEmpty("工具"));
  if (info.mcp.config_error) $("#mcp-own").open = true;      // 配置写坏了：把框打开给他看
  for (const s of info.mcp.servers) {
    const card = el("div", "memory");
    card.dataset.installedSearch = [s.name, s.status, ...(s.tools || []).map(t => t.name)].filter(Boolean).join(' ').toLocaleLowerCase();
    const body = el("div", "m-body");
    body.append(el("div", "m-content", s.name));
    const meta = el("div", "m-meta");
    const [label, cls] = MCP_STATUS[s.status] || [s.status, ""];
    const tip = el("span", "badge " + cls, label + (s.status === "connected" ? ` · ${s.tools.length} 个功能` : ""));
    meta.append(tip);
    body.append(meta);
    if (s.tools.length) {
      const details = el("details", "mcp-tools"); details.open = mcpDetailsOpen.has(s.name);
      details.append(el("summary", "", `查看功能（${s.tools.length}）`));
      const tools = el("ul", "mcp-tool-list" + (s.tools.length > 8 ? " scrollable" : ""));
      if (s.tools.length > 8) tools.tabIndex = 0;
      tools.setAttribute("aria-label", `${s.name} 的功能列表`);
      for (const tool of s.tools) tools.append(el("li", "", tool.name));
      details.append(tools);
      details.addEventListener("toggle", () => {
        if (!details.isConnected) return;
        if (details.open) mcpDetailsOpen.add(s.name); else mcpDetailsOpen.delete(s.name);
      });
      body.append(details);
    }
    if (s.error) body.append(el("div", "hint err", s.error));
    if (s.login_url) {
      body.append(el("div", "hint", "需要在网页上登录授权。"));
      body.append(loginLink(s.login_url, s.name));
    }
    card.append(body);
    if (s.oauth && s.status === "connected") {
      const out = el("button", "ghost small", "退出登录");
      out.type = "button"; out.classList.add("skill-action");
      out.addEventListener("click", () => {
        if (!confirm(`退出 ${s.name} 的登录？之后要用得重新登录。`)) return;
        skillAction(`/api/mcp/oauth/${encodeURIComponent(s.name)}/logout`, {}, out, "已退出登录");
      });
      card.append(out);
    }
    ml.append(card);
  }
  filterInstalled('skill'); filterInstalled('mcp');
  // 连接中的勤一点看；断开的远黛会自己重连，隔一会儿看一眼（只在这一页开着时）
  skillControls();
  clearTimeout(extPoll);
  const wait = info.mcp.servers.some((s) => s.status === "connecting" || s.status === "login") ? 2000
    : info.mcp.servers.some((s) => s.status === "error") ? 8000 : 0;
  // “加本事”和“Skills / MCP”分成两页了：哪一页开着都要接着看（刚在“加本事”里加的服务正在连）
  if (wait) extPoll = setTimeout(() => { if (ml.offsetParent || $("#catalog-list").offsetParent) { loadExtensions(false); loadCatalog(); } }, wait);
}

$("#refresh-ext").addEventListener("click", () => loadExtensions(false));

// ---------- 给她加本事（精选的 Skills / MCP）----------
const CAT_STATE = { connected: ["已连接", "ok"], connecting: ["连接中…", "warn"], error: ["连接失败", "neg"], disabled: ["已停用", ""],
  login: ["需登录", "warn"],
  on: ["已添加", "ok"], off: ["已停用", ""] };
const catalogDrafts = new Map();
let catalogPending = false, catalogUncertain = false, catalogChecking = false, catalogChecked = false, catalogRevision = 0, catalogLoaded = false, catalogReadStale = false;
function catalogControls() {
  document.querySelectorAll("#catalog-list .catalog-action, #catalog-runtime .catalog-action").forEach((b) => {
    b.disabled = !!b.dataset.blocked || catalogReadStale || catalogPending || catalogUncertain || catalogChecking;
  });
  $("#catalog-check").hidden = !catalogUncertain;
  $("#catalog-check").disabled = catalogPending || catalogChecking;
  $("#catalog-reviewed").hidden = !catalogUncertain;
  $("#catalog-reviewed").disabled = !catalogChecked || catalogPending || catalogChecking;
}
function renderCatalog(c) {
  catalogLoaded = true; catalogReadStale = false; $("#catalog-read-feedback").hidden = true;
  const focused = document.activeElement?.closest(".cat-item")?.dataset.id;
  const activeInput = focused && document.activeElement.matches("input[data-catalog-secret]");
  const selection = activeInput ? [document.activeElement.selectionStart, document.activeElement.selectionEnd] : null;
  const list = $("#catalog-list");
  list.innerHTML = "";
  const rt = $("#catalog-runtime");
  const missing = Object.entries(c.runtimes).filter(([, v]) => !v.path).map(([k, v]) => [k, v.name]);
  rt.hidden = !missing.length;
  rt.innerHTML = "";
  if (missing.length) {
    rt.append(el("span", "", `部分扩展需要 ${missing.map((m) => m[1]).join("、")}。下载约 30–60 MB，安装在远黛目录内，不修改系统设置。`));
    for (const [k, name] of missing) {
      const b = el("button", "ghost small go", "准备 " + name);
      b.type = "button"; b.classList.add("catalog-action");
      b.addEventListener("click", () => catalogCall(`/api/ext/runtime/${k}`, b, "正在下载安装…"));
      rt.append(b);
    }
  }
  for (const it of c.items) {
    // 一行一项：类型、名字、一句话说明、加上 / 拿掉；点这一行展开细节（试试怎么说、注意、Token、来源）
    const card = el("div", "cat-item" + (it.added ? " added" : "") + (it.advanced ? " advanced" : ""));
    card.dataset.id = it.id;
    card.dataset.type = it.type;
    card.dataset.search = [it.name, it.type, it.gives].filter(Boolean).join(" ").toLocaleLowerCase();
    const top = el("button", "cat-top");
    top.type = "button";
    top.append(el("span", "cat-type " + it.type, it.type === "skill" ? "Skill" : "MCP"), el("b", "", it.name));
    if (it.advanced) top.append(el("span", "badge warn", "进阶"));
    const st = it.added ? CAT_STATE[it.state] : null;
    if (st) top.append(el("span", "badge " + st[1], st[0] + (it.state === "connected" && it.tools ? ` · ${it.tools} 个功能` : "")));
    const blockedNow = it.blocked && (!it.added || it.type === "skill");
    if (blockedNow) { const b = el("span", "badge warn", "待配置"); b.title = it.blocked; top.append(b); }
    top.append(el("span", "cat-gives", it.gives));
    top.title = "扩展详情";
    const more = el("div", "cat-more");
    if (it.try) more.append(el("p", "cat-try", `示例：“${it.try}”`));
    if (it.warn) more.append(el("p", "cat-warn", it.warn));
    if (it.added && it.error) more.append(el("p", "hint err", it.error));
    // 平台账号：粘贴 Token（只存在这台电脑的 .env 里）
    let secretInput = null;
    const btnRef = { el: null };   // 下面的“加上”按钮：没加过时在 Token 框里按回车 = 点它
    if (it.secret) {
      const box = el("div", "cat-secret");
      const fresh = !it.added || !it.secret.saved;
      const row = el("div", "cat-secret-row");
      secretInput = el("input");
      secretInput.type = "password"; secretInput.autocomplete = "off"; secretInput.spellcheck = false;
      secretInput.dataset.catalogSecret = it.id; secretInput.value = catalogDrafts.get(it.id) || "";
      secretInput.addEventListener("input", () => { if (secretInput.value) catalogDrafts.set(it.id, secretInput.value); else catalogDrafts.delete(it.id); });
      secretInput.placeholder = it.secret.saved ? `已保存 ${it.secret.label}，留空不变` : `粘贴 ${it.secret.label}`;
      const link = el("a", "ghost small", `获取 ${it.secret.label} ↗`);
      link.href = it.secret.url; link.target = "_blank"; link.rel = "noopener";
      row.append(secretInput, link);
      // 已经加上的：不管 Token 在不在都要有“保存”（12-03 他：Token 丢了时框在、没有保存按钮，贴了新的没用，一直重连）
      let save = null;
      if (it.added) {
        save = el("button", "primary small", "保存");
        save.type = "button"; save.classList.add("catalog-action");
        save.addEventListener("click", () => {
          if (!secretInput.value.trim()) { secretInput.focus(); hintToast(`先粘贴${it.secret.label}`); return; }
          catalogCall(`/api/ext/catalog/${it.id}/add`, save, "正在核对…", { secret: secretInput.value });
        });
        row.append(save);
      }
      secretInput.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); (save || btnRef.el)?.click(); } });
      if (fresh || catalogDrafts.has(it.id)) box.append(el("p", "cat-steps", it.secret.steps), row);
      else {
        const chg = el("button", "link", `${it.secret.label} 已保存 · 换一个`);
        chg.type = "button";
        const steps = el("p", "cat-steps", it.secret.steps);
        row.hidden = steps.hidden = true;
        chg.addEventListener("click", () => { row.hidden = steps.hidden = !row.hidden; if (!row.hidden) secretInput.focus(); });
        box.append(chg, steps, row);
      }
      more.append(box);
    }
    if (it.conflict) more.append(el("p", "hint err", "mcp.json 中已有同名服务，原配置未被覆盖。"));
    if (blockedNow) {
      const note = el("p", "cat-blocked", it.blocked);
      if (it.type === "skill") {
        const go = el("button", "link", "去打开");
        go.type = "button";
        go.addEventListener("click", () => showView("settings", "perm"));
        note.append(go);
      }
      more.append(note);
    }
    more.append(el("small", "hint cat-source", it.source));
    const setOpen = (on) => { card.classList.toggle("open", on); top.setAttribute("aria-expanded", String(on)); if (on) catOpen.add(it.id); else catOpen.delete(it.id); };
    setOpen(catOpen.has(it.id) || !!(it.added && it.error) || !!it.conflict);
    top.addEventListener("click", () => setOpen(!card.classList.contains("open")));
    const foot = el("div", "cat-foot");
    const btn = el("button", it.added ? "ghost small" : "primary small", it.added ? "移除" : "添加");
    btn.type = "button"; btn.classList.add("catalog-action");
    if (!it.added) btnRef.el = btn;
    if (!it.added && it.type === "mcp" && !!it.blocked) btn.dataset.blocked = "1";
    btn.addEventListener("click", () => {
      if (!it.added && it.advanced && !confirm(`${it.name}：${it.warn}\n\n确定添加吗？`)) return;
      if (!it.added && it.secret && !it.secret.saved && !secretInput.value.trim()) {
        setOpen(true);
        secretInput.focus();
        hintToast(`请先粘贴 ${it.secret.label}`);
        return;
      }
      if (it.added && it.secret && !confirm(`移除 ${it.name} 及其 ${it.secret.label}？`)) return;
      const busy = it.added ? "正在移除…" : it.secret ? "正在核对并连接…" : it.type === "mcp" ? "正在连接，首次使用可能需要下载…" : "正在下载…";
      catalogCall(`/api/ext/catalog/${it.id}/${it.added ? "remove" : "add"}`, btn, busy,
        !it.added && secretInput ? { secret: secretInput.value } : {});
    });
    foot.append(btn);
    card.append(top, foot, more);
    list.append(card);
  }
  for (const [id, value] of catalogDrafts) {
    if (c.items.some((item) => item.id === id && item.secret)) continue;
    const row = el("div", "cat-item open"); row.dataset.id = id;
    row.append(el("p", "hint", `“${id}”暂时不在列表中，未提交的 Token 草稿仍保留。`));
    const input = el("input"); input.type = "password"; input.autocomplete = "off"; input.dataset.catalogSecret = id; input.value = value;
    input.setAttribute("aria-label", `${id} 的 Token 草稿`);
    input.addEventListener("input", () => { if (input.value) catalogDrafts.set(id, input.value); else catalogDrafts.delete(id); });
    const discard = el("button", "ghost small", "丢弃草稿"); discard.type = "button";
    discard.addEventListener("click", () => { catalogDrafts.delete(id); row.remove(); }); row.append(input, discard); list.append(row);
  }
  catalogControls();
  filterCatalog();
  if (activeInput) {
    const input = [...list.querySelectorAll("input[data-catalog-secret]")].find((node) => node.dataset.catalogSecret === focused);
    if (input && input.offsetParent) { input.focus(); if (selection) input.setSelectionRange(...selection); }
  }
}
let catalogFilter = "all", catalogPage = 0;
const CATALOG_PAGE_SIZE = 6;
function setCatalogFilter(type) {
  catalogFilter = ["all", "skill", "mcp"].includes(type) ? type : "all";
  catalogPage = 0;
  document.querySelectorAll("[data-catalog-filter]").forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.catalogFilter === catalogFilter)));
  filterCatalog();
}
function filterCatalog() {
  const query = $("#catalog-search").value.trim().toLocaleLowerCase();
  const rows = [...$("#catalog-list").querySelectorAll(".cat-item")];
  const matches = rows.filter(row => row.dataset.type && (catalogFilter === "all" || row.dataset.type === catalogFilter) && (!query || (row.dataset.search || "").includes(query)));
  catalogPage = Math.min(catalogPage, Math.max(0, Math.ceil(matches.length / CATALOG_PAGE_SIZE) - 1));
  const start = catalogPage * CATALOG_PAGE_SIZE, end = Math.min(start + CATALOG_PAGE_SIZE, matches.length);
  const visible = new Set(matches.slice(start, end));
  let drafts = 0;
  for (const row of rows) {
    const extraDraft = !visible.has(row) && catalogDrafts.has(row.dataset.id);
    row.hidden = !visible.has(row) && !extraDraft;
    if (extraDraft) drafts++;
  }
  const status = $("#catalog-filter-status");
  const filtered = !!query || catalogFilter !== "all";
  status.hidden = !filtered && !drafts;
  status.textContent = (filtered ? `找到 ${matches.length} 项` : "") + (drafts ? `${filtered ? '；另' : ''}保留 ${drafts} 项未提交的草稿` : "");
  const nav = $("#catalog-pages");
  nav.hidden = matches.length <= CATALOG_PAGE_SIZE;
  nav.querySelector('[role=status]').textContent = matches.length ? `${start + 1}–${end} / ${matches.length}` : "";
  nav.querySelector('[data-page=previous]').setAttribute('aria-disabled', String(start === 0));
  nav.querySelector('[data-page=next]').setAttribute('aria-disabled', String(end >= matches.length));
}
$("#catalog-search").addEventListener("input", () => { catalogPage = 0; filterCatalog(); });
$("#catalog-pages").addEventListener("click", (event) => {
  const button = event.target.closest('button[data-page]');
  if (!button || button.getAttribute('aria-disabled') === 'true') return;
  catalogPage += button.dataset.page === 'next' ? 1 : -1;
  filterCatalog();
});
document.querySelectorAll("[data-catalog-filter]").forEach((button) => button.addEventListener("click", () => setCatalogFilter(button.dataset.catalogFilter)));
const catOpen = new Set();   // 展开着的推荐项（重新列出来时保持展开）
// ---------- 她请你接入的平台（platforms.py）：对话框下面的卡片 + 设置里的列表 ----------
function hostOf(url) { try { return new URL(url).host; } catch (_) { return url; } }
const platformDrafts = new Map();
let platformPending = false, platformUncertain = false, platformChecking = false, platformChecked = false, platformRevision = 0, platformReadKnown = false;
function platformKey(id, env) { return JSON.stringify([id, env]); }
function platformControls() {
  document.querySelectorAll(".platform-action").forEach((b) => { b.disabled = platformPending || platformUncertain || platformChecking; });
  document.querySelectorAll(".platform-recovery").forEach((node) => {
    node.hidden = !platformUncertain;
    node.querySelector(".platform-check").disabled = platformPending || platformChecking;
    node.querySelector(".platform-reviewed").disabled = !platformChecked || platformPending || platformChecking;
  });
}
function platformNotice(text) { document.querySelectorAll(".platform-recovery-status").forEach((node) => { node.textContent = text; }); }
const PLATFORM_OWNED_PAGE_SIZE = 5;
let platformOwnedPage = 0, platformOwned = [];
$("#platform-owned-pages").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-page]");
  if (!button || button.getAttribute("aria-disabled") === "true") return;
  platformOwnedPage += button.dataset.page === "next" ? 1 : -1;
  renderPlatformOwned(platformOwned);
  platformControls();
});
function renderPlatforms(p) {
  platformReadKnown = true;
  const readStatus = $("#platform-read-status"), retry = $("#platform-read-retry");
  const retryFocused = document.activeElement === retry;
  readStatus.hidden = true; readStatus.textContent = ""; retry.hidden = true;
  if (retryFocused) $("#platforms-heading").focus({preventScroll:true});
  const box = $("#platform-asks");
  const oldInput = document.activeElement?.matches("input[data-platform-key]") ? document.activeElement : null;
  const focusKey = oldInput?.dataset.platformKey, selection = oldInput ? [oldInput.selectionStart, oldInput.selectionEnd] : null;
  const doneCards = [...box.querySelectorAll(".platform-local-done")];
  box.replaceChildren(...doneCards);
  for (const a of p.asks) {
    const card = el("div", "platform-ask");
    card.dataset.id = a.id;
    const top = el("div", "pa-top");
    top.append(el("b", "", `申请${a.update ? "重新" : ""}接入 ${a.title}`));
    if (a.source) {
      const src = el("a", "pa-src", "来源说明 ↗");
      externalLink(src, a.source); src.target = "_blank"; src.rel = "noopener noreferrer";
      top.append(src);
    }
    card.append(top);
    if (a.gives) card.append(el("p", "pa-gives", a.gives));
    card.append(el("p", "pa-what", a.url ? `会连到：${hostOf(a.url)}` : `会在你电脑上运行：${a.command}`));
    if (a.reasons && a.reasons.length) card.append(el("p", "pa-why", `需确认：${a.reasons.join("；")}`));
    if (a.trust && a.trust.length) card.append(el("p", "pa-trust", `来源信息：${a.trust.join(" · ")}`));
    if (a.changes) card.append(el("p", "pa-trust", `版本变更：${a.changes}`));
    if (a.oauth) card.append(el("p", "pa-gives", `请在 ${a.title} 网页上登录并授权，无需粘贴 Token。`));
    const inputs = {};
    for (const s of a.secrets) {
      const row = el("div", "pa-secret");
      const head = el("div", "pa-secret-head");
      head.append(el("span", "", s.label));
      if (s.url) {
        const go = el("a", "ghost small", `去拿 ${s.label} ↗`);
        externalLink(go, s.url); go.target = "_blank"; go.rel = "noopener noreferrer";
        head.append(go);
      }
      row.append(head);
      if (s.steps) row.append(el("p", "cat-steps", s.steps));
      const inp = el("input");
      inp.type = "password"; inp.autocomplete = "off"; inp.spellcheck = false;
      const key = platformKey(a.id, s.env); inp.dataset.platformKey = key; inp.value = platformDrafts.get(key) || "";
      inp.setAttribute("aria-label", `${a.title} 的 ${s.label}`);
      inp.addEventListener("input", () => { if (inp.value) platformDrafts.set(key, inp.value); else platformDrafts.delete(key); });
      inp.placeholder = s.saved ? "已保存，留空不变" : `粘贴 ${s.label}（仅保存到本机，不向模型展示）`;
      inputs[s.env] = inp;
      row.append(inp);
      card.append(row);
    }
    const foot = el("div", "pa-foot");
    const no = el("button", "ghost small", "不要");
    no.type = "button"; no.classList.add("platform-action");
    no.addEventListener("click", () => platformCall(`/api/platforms/${encodeURIComponent(a.id)}/reject`, {}, no, "…"));
    const yes = el("button", "primary small", a.oauth ? "同意，去登录" : "同意并接入");
    yes.type = "button"; yes.classList.add("platform-action");
    yes.addEventListener("click", () => {
      const missing = a.secrets.find((s) => !s.saved && !inputs[s.env].value.trim());
      if (missing) { inputs[missing.env].focus(); return hintToast(`先粘贴 ${missing.label}`); }
      const secrets = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value.trim()]).filter(([, v]) => v));
      platformCall(`/api/platforms/${encodeURIComponent(a.id)}/approve`, { secrets }, yes, a.oauth ? "正在准备登录…" : "正在接入…", a.title);
    });
    foot.append(no, yes);
    card.append(foot);
    box.append(card);
  }
  // 她自己装好的：告诉你一声（知道了 / 拿掉）
  for (const n of p.notices || []) {
    const card = el("div", "platform-ask done");
    card.dataset.id = n.id;
    card.append(el("b", "", `已自动接入 ${n.title}`));
    if (n.gives) card.append(el("p", "pa-gives", `为什么：${n.gives}`));
    card.append(el("p", "pa-what", n.url ? `远程服务：${hostOf(n.url)}。无需本机安装，服务方可查看发给它的内容。`
      : `${n.package} ${n.version}，安装在远黛目录内，不自动更新。`));
    if (n.trust && n.trust.length) card.append(el("p", "pa-trust", `来源信息：${n.trust.join(" · ")}`));
    const foot = el("div", "pa-foot");
    const rm = el("button", "ghost small", "移除");
    rm.type = "button"; rm.classList.add("platform-action");
    rm.addEventListener("click", () => platformCall(`/api/platforms/owned/${encodeURIComponent(n.name)}/remove`, {}, rm, "正在移除…"));
    const ok = el("button", "primary small", "知道了");
    ok.type = "button"; ok.classList.add("platform-action");
    ok.addEventListener("click", () => platformCall(`/api/platforms/${encodeURIComponent(n.id)}/seen`, {}, ok, "…"));
    foot.append(rm, ok);
    card.append(foot);
    box.append(card);
  }
  for (const [key, value] of platformDrafts) {
    const [id, env] = JSON.parse(key);
    if (p.asks.some((ask) => ask.id === id && ask.secrets.some((secret) => secret.env === env))) continue;
    const card = el("div", "platform-ask");
    card.append(el("p", "hint", `接入请求 ${id} 暂时不在列表中；${env} 的未提交草稿仍保留。`));
    const inp = el("input"); inp.type = "password"; inp.autocomplete = "off"; inp.dataset.platformKey = key; inp.value = value;
    inp.setAttribute("aria-label", `${env} 的 Token 草稿`);
    inp.addEventListener("input", () => { if (inp.value) platformDrafts.set(key, inp.value); else platformDrafts.delete(key); });
    const discard = el("button", "ghost small", "丢弃草稿"); discard.type = "button";
    discard.addEventListener("click", () => { platformDrafts.delete(key); card.remove(); box.hidden = !box.children.length; });
    card.append(inp, discard); box.append(card);
  }
  box.hidden = !box.children.length;
  renderPlatformOwned(p.owned);
  platformControls();
  if (focusKey) {
    const input = [...box.querySelectorAll("input[data-platform-key]")].find((node) => node.dataset.platformKey === focusKey);
    if (input && input.offsetParent) { input.focus(); input.setSelectionRange(...selection); }
  }
}
function renderPlatformOwned(owned) {
  platformOwned = owned;
  const list = $("#platform-owned"), nav = $("#platform-owned-pages");
  const focused = document.activeElement?.matches('#platform-owned button.platform-action') ? document.activeElement.closest('.memory')?.dataset.platformName : null;
  list.innerHTML = "";
  platformOwnedPage = Math.min(platformOwnedPage, Math.max(0, Math.ceil(owned.length / PLATFORM_OWNED_PAGE_SIZE) - 1));
  const start = platformOwnedPage * PLATFORM_OWNED_PAGE_SIZE, end = Math.min(start + PLATFORM_OWNED_PAGE_SIZE, owned.length);
  nav.hidden = owned.length <= PLATFORM_OWNED_PAGE_SIZE;
  nav.querySelector('[role="status"]').textContent = owned.length ? `${start + 1}–${end} / ${owned.length}` : "";
  nav.querySelector('[data-page="previous"]').setAttribute("aria-disabled", String(start === 0));
  nav.querySelector('[data-page="next"]').setAttribute("aria-disabled", String(end >= owned.length));
  if (!owned.length) list.append(el("p", "hint", "还没有。"));
  for (const o of owned.slice(start, end)) {
    const row = el("div", "memory"); row.dataset.platformName = o.name;
    const body = el("div", "m-body");
    body.append(el("div", "m-content", `${o.title}（${o.name}）`));
    const [label, cls] = MCP_STATUS[o.status] || ["不在配置里", ""];
    const meta = el("div", "m-meta");
    meta.append(el("span", "badge " + cls, label));
    if (o.status === "connected") meta.append(el("span", "", `${o.tools} 个工具`));
    meta.append(el("span", "", o.auto ? "自动接入" : "经你同意接入"));
    if (o.package) meta.append(el("span", "", `${o.package} ${o.version}`));
    meta.append(el("span", "", o.used ? `用过 ${o.used} 次` : "还没用过"));
    body.append(meta);
    if (o.gives) body.append(el("div", "hint", `为什么：${o.gives}`));
    if (o.trust && o.trust.length) body.append(el("div", "hint", `来源：${o.trust.join(" · ")}`));
    if (o.error) body.append(el("div", "hint err", o.error));
    if (o.login_url) body.append(loginLink(o.login_url, o.title));
    row.append(body);
    const rm = el("button", "ghost small", "移除");
    rm.type = "button"; rm.classList.add("platform-action");
    rm.addEventListener("click", () => {
      if (!confirm(`移除 ${o.title} 及其 Token？`)) return;
      platformCall(`/api/platforms/owned/${encodeURIComponent(o.name)}/remove`, {}, rm, "正在移除…");
    });
    row.append(rm);
    list.append(row);
  }
  if (focused) {
    const row = [...list.querySelectorAll('.memory')].find((item) => item.dataset.platformName === focused);
    const button = row?.querySelector('button');
    if (button && !platformPending && !platformUncertain && !platformChecking && button.getClientRects().length) button.focus({preventScroll:true});
  }
}
// 同意之后：接好了 → “让她接着做”；要网页登录 → “去登录 ↗”，等他登录好了再变成“让她接着做”
function platformDone(title, r) {
  const box = $("#platform-asks");
  const prior = [...box.querySelectorAll(".platform-local-done")].find((node) => node.dataset.name === r.name);
  if (prior) { clearInterval(prior.poll); prior.remove(); }
  const done = el("div", "platform-ask done platform-local-done");
  done.dataset.name = r.name;
  const msg = el("p", "", r.message);
  done.append(msg);
  const foot = el("div", "pa-foot");
  const close = () => { clearInterval(done.poll); done.remove(); box.hidden = !box.children.length; };
  const x = el("button", "ghost small", "知道了");
  x.type = "button";
  x.addEventListener("click", close);
  const go = el("button", "primary small", "继续任务");
  go.type = "button";
  go.addEventListener("click", () => { close(); if (!running) send(`${title} 接好了，你接着做吧`); });
  foot.append(x);
  if (r.login_url) {
    const link = loginLink(r.login_url, title);
    foot.append(link);
    done.poll = setInterval(async () => {
      let p;
      try { p = await api("/api/platforms"); } catch (_) { return; }
      const o = p.owned.find((it) => it.name === r.name);
      if (!o) return close();
      if (o.login_url && o.login_url !== link.href) externalLink(link, o.login_url);      // 过期重给的新链接
      if (o.status === "connected") {
        clearInterval(done.poll);
        msg.textContent = `${title} 已登录并连接（${o.tools} 个功能）`;
        link.replaceWith(go);
        toast(msg.textContent);
        loadExtensions(false);
      } else if (o.status === "error") {
        msg.textContent = o.error;
        msg.className = "hint err";
      }
    }, 2000);
  } else if (r.ok) {
    foot.append(go);
  }
  done.append(foot);
  box.append(done); box.hidden = false;
}
function platformViewValid(p) { return p && Array.isArray(p.asks) && Array.isArray(p.owned) && Array.isArray(p.notices); }
async function loadPlatforms(recover = false) {
  if (platformPending || platformChecking || (platformUncertain && !recover)) return;
  const revision = ++platformRevision, status = $("#platform-read-status"), retry = $("#platform-read-retry");
  if (!platformReadKnown) { status.hidden = false; status.classList.remove("err"); status.textContent = "正在读取平台列表…"; }
  retry.disabled = true;
  if (recover) { platformChecking = true; platformChecked = false; platformControls(); }
  try {
    const p = await api("/api/platforms", undefined, undefined, 15000);
    if (revision !== platformRevision || platformPending) return;
    if (!platformViewValid(p)) throw new Error("接入状态不完整");
    renderPlatforms(p);
    if (recover) { platformChecked = true; platformNotice("已读取当前状态，请核对卡片、已接入列表及登录状态。之前的请求可能仍在处理。"); }
  } catch (_) {
    if (revision === platformRevision && !platformPending) {
      status.hidden = false; status.classList.add("err");
      status.textContent = platformReadKnown ? "平台列表读取失败，下方是上次读取的内容。" : "平台列表读取失败。";
      retry.hidden = false;
      if (recover) platformNotice("读取失败，结果仍未确认，请稍后重试。");
    }
  } finally {
    if (revision === platformRevision) retry.disabled = false;
    if (recover) platformChecking = false; platformControls();
  }
}
$("#platform-read-retry").addEventListener("click", () => loadPlatforms(platformUncertain));
document.querySelectorAll(".platform-check").forEach((b) => b.addEventListener("click", () => loadPlatforms(true)));
document.querySelectorAll(".platform-reviewed").forEach((b) => b.addEventListener("click", () => {
  if (!platformUncertain || !platformChecked || platformChecking || platformPending) return;
  platformUncertain = false; platformChecked = false; platformControls();
  $("#platform-result").textContent = "请核对后再操作；之前的请求仍可能稍后完成。";
}));
async function platformCall(url, body, btn, busyText, title) {
  if (platformPending || platformUncertain || platformChecking) return;
  const label = btn.textContent, cardId = btn.closest(".platform-ask")?.dataset.id;
  const submitted = new Map();
  if (cardId && body.secrets) for (const env of Object.keys(body.secrets)) {
    const key = platformKey(cardId, env); if (platformDrafts.has(key)) submitted.set(key, platformDrafts.get(key));
  }
  platformPending = true; platformRevision++; platformControls(); btn.textContent = busyText;
  try {
    const r = await api(url, body);
    if (!platformViewValid(r) || typeof r.ok !== "boolean") throw new Error("返回状态不完整");
    if (r.ok) for (const [key, value] of submitted) if (platformDrafts.get(key) === value) platformDrafts.delete(key);
    renderPlatforms(r);
    const out = $("#platform-result");
    if (out) { out.textContent = r.message || ""; out.className = "hint " + (r.ok ? "ok" : "err"); }
    toast(r.message || (r.ok === false ? "操作失败" : "操作完成"), r.ok === false);
    if (title) platformDone(title, r);
    loadExtensions(false);
  } catch (_) {
    platformUncertain = true; platformChecked = false;
    if (!platformReadKnown) { $("#platform-read-status").hidden = true; $("#platform-read-status").textContent = ""; }
    platformNotice("操作结果未确认，可能仍在后台处理；请读取并核对状态，Token 草稿仍保留。");
    toast("接入操作结果未确认，请先核对。", true);
  } finally { platformPending = false; $("#platform-read-retry").disabled = false; if (btn.isConnected) btn.textContent = label; platformControls(); }
}

async function loadCatalog(recover = false) {
  if (catalogPending || catalogChecking || (catalogUncertain && !recover)) return;
  const revision = ++catalogRevision;
  if (recover) { catalogChecking = true; catalogChecked = false; catalogControls(); }
  try {
    const r = await api("/api/ext/catalog", undefined, undefined, 15000);
    if (revision !== catalogRevision || catalogPending) return;
    if (!r || !Array.isArray(r.items) || !r.runtimes) throw new Error("扩展状态不完整");
    renderCatalog(r);
    if (recover) { catalogChecked = true; $("#catalog-result").textContent = "已读取当前状态，请核对扩展、Token 和运行环境；之前的操作可能仍在后台完成。"; }
  } catch (e) {
    if (revision === catalogRevision) {
      if (recover) $("#catalog-result").textContent = "读取失败，结果仍未确认，请重试。";
      else {
        catalogReadStale = true; $("#catalog-read-feedback").hidden = false;
        $("#catalog-read-status").textContent = catalogLoaded ? "刷新失败，显示上次读取的扩展；请重新读取后再操作。" : "扩展读取失败，请重试。";
      }
    }
  } finally { if (recover) catalogChecking = false; catalogControls(); }
}
$("#catalog-read-retry").addEventListener("click", () => loadCatalog());
$("#catalog-check").addEventListener("click", () => loadCatalog(true));
$("#catalog-reviewed").addEventListener("click", () => {
  if (!catalogUncertain || !catalogChecked || catalogChecking || catalogPending) return;
  catalogUncertain = false; catalogChecked = false; catalogControls();
  $("#catalog-result").textContent = "请核对后再操作；之前的请求仍可能稍后完成。";
});
async function catalogCall(url, btn, busyText, body = {}) {
  if (catalogReadStale || catalogPending || catalogUncertain || catalogChecking) return;
  const label = btn.textContent, cardId = btn.closest(".cat-item")?.dataset.id;
  catalogPending = true; catalogRevision++; catalogControls(); btn.textContent = busyText;
  const out = $("#catalog-result"); out.className = "hint"; out.textContent = busyText;
  try {
    const r = await api(url, body);
    if (!r || !Array.isArray(r.items) || !r.runtimes || typeof r.ok !== "boolean") throw new Error("返回状态不完整");
    if (r.ok && cardId && body.secret && catalogDrafts.get(cardId) === body.secret) catalogDrafts.delete(cardId);
    renderCatalog(r);
    out.textContent = r.message || ""; out.className = "hint " + (r.ok ? "ok" : "err");
    toast(r.message || (r.ok ? "操作完成" : "操作失败"), !r.ok);
    loadExtensions(false); loadMcpConfig(false).catch(() => {});
  } catch (e) {
    if (e.catalogRejected) {
      out.textContent = e.message; out.className = "hint err";
      toast(e.message, true);
      return;
    }
    catalogUncertain = true; catalogChecked = false;
    out.textContent = "操作结果未确认，可能仍在后台进行；请先读取并核对状态，Token 草稿仍保留。"; out.className = "hint err";
    toast(out.textContent, true);
  } finally { catalogPending = false; if (btn.isConnected) btn.textContent = label; catalogControls(); }
}

async function skillAction(path, body, button, doneText) {
  if (!skillKnown || skillReadStale || skillPending || skillUncertain || skillChecking) return;
  skillPending = true; skillRevision++; skillControls();
  $("#skill-status").textContent = "正在处理，请稍候…";
  try {
    const r = await api(path, body);
    if (!extensionsValid(r)) throw new Error("返回状态不完整");
    renderExtensions(r);
    if (r.result) {
      const inst = r.result.installed || [];
      const words = { new: "新装", updated: "已更新", same: "已经是最新" };
      const lines = inst.map((i) => `${i.name}（${words[i.action] || i.action}）`);
      const skipped = (r.result.skipped || []).map((x) => `${x.path}：${x.reason}`);
      const msg = (lines.length ? lines.join("、") : "没有装上任何 Skill") + (skipped.length ? "；跳过 " + skipped.join("；") : "");
      $("#skill-status").textContent = msg; toast(msg, !lines.length);
    } else { $("#skill-status").textContent = r.message || doneText || "已完成。"; if (r.message || doneText) toast(r.message || doneText); }
  } catch (_) {
    skillUncertain = true; skillChecked = false;
    $("#skill-status").textContent = "操作结果未确认，可能仍在后台处理；请重新读取并核对，安装地址仍保留。";
    toast("技能或工具操作结果未确认，请先核对。", true);
  } finally { skillPending = false; skillControls(); }
}

$("#skill-install").addEventListener("click", async () => {
  const url = $("#skill-url").value.trim();
  if (!url) return hintToast("请粘贴技能的 GitHub 地址");
  const b = $("#skill-install");
  b.textContent = "下载中…";
  await skillAction("/api/skills-install", { url }, b);
  b.textContent = "安装";
});

let skillEvalTimer = null, skillEvalStatus = null, skillEvalPending = "", skillEvalUncertain = false, skillEvalChecked = false, skillEvalChecking = false, skillEvalRevision = 0;
async function loadSkillDetail(name, panel) {
  let d;
  try { d = await api(`/api/skills/${encodeURIComponent(name)}`); } catch (e) { panel.textContent = e.message; return; }
  panel.innerHTML = "";
  const facts = [["位置", d.path]];
  if (d.installed_from) facts.push(["装自", d.installed_from]);
  if (d.compatibility) facts.push(["运行环境", d.compatibility]);
  if (d.license) facts.push(["许可", d.license]);
  facts.push(["指纹", d.fingerprint + "（内容改过一个字就会变）"]);
  if (d.allowed_tools.length) facts.push(["要用的工具", d.allowed_tools.join(" ") + (d.maps_to.length ? `（对应远黛的 ${d.maps_to.join("、")}）` : "")]);
  if (d.needs_shell) facts.push(["注意", "这个 Skill 要运行脚本：需要在“设置”里开启“执行系统命令”"]);
  for (const [k, v] of facts) {
    const row = el("div", "skill-fact");
    row.append(el("b", "", k + "："), el("span", "", v));
    panel.append(row);
  }
  if (d.criteria.length) {
    panel.append(el("div", "skill-sub", "验收标准"));
    const ul = el("ul", "");
    d.criteria.forEach((c) => ul.append(el("li", "", c)));
    panel.append(ul);
  }
  const det = el("details", "");
  det.append(el("summary", "", `说明全文（附带 ${d.file_list.length} 个文件）`));
  det.append(el("pre", "skill-body", d.body));
  if (d.file_list.length) det.append(el("div", "tool-names", d.file_list.join("、")));
  panel.append(det);

  // 历史版本
  if (d.history.length) {
    panel.append(el("div", "skill-sub", "历史版本（更新、换回、删除前自动保存的）"));
    const reasons = { updated: "更新前", rollback: "换回旧版前", removed: "删除前" };
    for (const h of d.history.slice(0, 10)) {
      const row = el("div", "skill-fact");
      row.append(el("span", "", `${h.at}　${reasons[h.reason] || h.reason}${h.version ? "　版本 " + h.version : ""}　指纹 ${h.fingerprint}`));
      const b = el("button", "ghost small skill-action", "换回这一版");
      b.addEventListener("click", () => {
        if (!confirm("换回这一版？现在这份会先保存进历史，可以再换回来。")) return;
        skillAction(`/api/skills/${encodeURIComponent(name)}/restore`, { id: h.id }, b, "已换回");
      });
      row.append(b);
      panel.append(row);
    }
    skillControls();
  }

  // 评估
  panel.append(el("div", "skill-sub", "技能评估"));
  if (!d.has_evals) {
    panel.append(el("div", "hint", "缺少评估用例（evals/evals.json）。"));
    return;
  }
  if (d.evals.error) { panel.append(el("div", "hint err", "评估用例有问题：" + d.evals.error)); return; }
  panel.append(el("div", "hint", `${d.evals.count} 个用例，分别在安装与未安装技能时运行，共 ${d.evals.count * 2} 次。安装后由模型决定是否调用。评估使用临时目录，不写入记忆，会消耗模型额度。`));
  const view = el("div", "skill-eval-view"); view.dataset.skill = name;
  const row = el("div", "ext-actions");
  const run = el("button", "primary small skill-eval-run", "一键评估");
  const stop = el("button", "ghost small skill-eval-stop", "停止");
  const check = el("button", "ghost small skill-eval-check", "检查评估状态");
  const reviewed = el("button", "ghost small skill-eval-reviewed", "已核对，允许操作");
  for (const b of [run, stop, check, reviewed]) b.type = "button";
  const status = el("span", "hint skill-eval-status", ""); status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
  row.append(run, stop, check, reviewed, status); view.append(row);
  const out = el("div", "skill-eval-result"); view.append(out); panel.append(view);
  if (d.eval_reports.length) { out.dataset.report = d.eval_reports[0].id; showSkillReport(name, d.eval_reports[0].id, out); }
  run.addEventListener("click", () => skillEvalAction(name, false));
  stop.addEventListener("click", () => skillEvalAction(name, true));
  check.addEventListener("click", () => pollSkillEval(true));
  reviewed.addEventListener("click", () => {
    if (!skillEvalUncertain || !skillEvalChecked || skillEvalPending || skillEvalChecking) return;
    skillEvalUncertain = false; skillEvalChecked = false; skillEvalRender("请核对后再操作；之前的请求仍可能稍后完成。");
    pollSkillEval();
  });
  skillEvalRender(); pollSkillEval();
}
function skillEvalRender(note = "") {
  const st = skillEvalStatus;
  for (const view of document.querySelectorAll(".skill-eval-view")) {
    const name = view.dataset.skill, running = !!st?.running, same = running && st.skill === name;
    const blocked = !!skillEvalPending || skillEvalUncertain || skillEvalChecking || !st;
    view.querySelector(".skill-eval-run").disabled = blocked || running;
    view.querySelector(".skill-eval-stop").disabled = blocked || !same || !st.run_id;
    const check = view.querySelector(".skill-eval-check"), reviewed = view.querySelector(".skill-eval-reviewed");
    check.hidden = !!st && !skillEvalUncertain; check.disabled = !!skillEvalPending || skillEvalChecking;
    reviewed.hidden = !skillEvalUncertain; reviewed.disabled = !skillEvalChecked || !!skillEvalPending || skillEvalChecking;
    const status = view.querySelector(".skill-eval-status");
    status.textContent = note || (skillEvalPending ? "请求处理中…" : skillEvalUncertain ? (skillEvalChecked ? "已读取状态，请核对；先前请求仍可能稍后完成。" : "请求结果未确认，请检查状态与报告。")
      : !st ? "评估状态未读到，请检查。" : running ? (same ? `评估中 ${st.index}/${st.total}：${st.current || "准备中"}` : `正在评估 ${st.skill}，等它结束`)
      : st.skill === name && st.error ? "评估出错：" + st.error : st.skill === name ? (st.aborted ? `评估停止了（${st.aborted}）` : "评估完成") : "");
    const out = view.querySelector(".skill-eval-result");
    if (st && !running && st.skill === name && st.report_id && out.dataset.report !== st.report_id) { out.dataset.report = st.report_id; showSkillReport(name, st.report_id, out); }
  }
}
async function pollSkillEval(recover = false) {
  clearTimeout(skillEvalTimer);
  if (!document.querySelector(".skill-eval-view") || skillEvalPending || skillEvalChecking || (skillEvalUncertain && !recover)) return;
  const revision = ++skillEvalRevision;
  if (recover) { skillEvalChecking = true; skillEvalChecked = false; skillEvalRender(); }
  try {
    const st = await api("/api/skill-evals/status", undefined, undefined, 15000);
    if (revision !== skillEvalRevision || skillEvalPending) return;
    if (!st || typeof st.running !== "boolean" || (st.running && (typeof st.skill !== "string" || typeof st.run_id !== "string" || !st.run_id))) throw new Error("状态不完整");
    skillEvalStatus = st; if (recover && skillEvalUncertain) skillEvalChecked = true;
  } catch (_) { if (revision === skillEvalRevision) { skillEvalStatus = null; skillEvalChecked = false; } }
  finally {
    if (recover) skillEvalChecking = false;
    skillEvalRender();
    if (!skillEvalUncertain && skillEvalStatus?.running && document.querySelector(".skill-eval-view")) skillEvalTimer = setTimeout(() => pollSkillEval(), 1500);
  }
}
async function skillEvalAction(name, stop) {
  const st = skillEvalStatus;
  if (!st || skillEvalPending || skillEvalUncertain || skillEvalChecking || (stop ? !st.running || st.skill !== name || !st.run_id : st.running)) return;
  skillEvalPending = stop ? "stop" : "start"; skillEvalRevision++; clearTimeout(skillEvalTimer); skillEvalRender();
  try {
    const r = await api(stop ? "/api/skill-evals/stop" : `/api/skills/${encodeURIComponent(name)}/evals/run`, stop ? {expected_run_id: st.run_id} : {});
    if (!r || r.ok !== true || (!stop && (typeof r.run_id !== "string" || !r.run_id))) throw new Error("返回状态不完整");
    skillEvalStatus = null;
  } catch (_) { skillEvalUncertain = true; skillEvalChecked = false; }
  finally { skillEvalPending = ""; skillEvalRender(); if (!skillEvalUncertain) pollSkillEval(); }
}

async function showSkillReport(name, id, out) {
  let r;
  try { r = await api(`/api/skills/${encodeURIComponent(name)}/evals/${encodeURIComponent(id)}`); } catch (e) { out.textContent = e.message; return; }
  out.innerHTML = "";
  const s = r.summary;
  const pct = (x) => Math.round(x * 100) + "%";
  out.append(el("div", "skill-verdict", `${r.started}（版本 ${r.version || "未标"}，指纹 ${r.fingerprint}，模型 ${r.model}）：${s.verdict}`));
  const t = el("table", "skill-table");
  const tok = (x) => (x == null ? "接口没报告" : x);
  const rows = [["", "装了这个 Skill", "没装"],
    ["检查条件通过", `${s.with_skill.passed}/${s.with_skill.total}（${pct(s.with_skill.pass_rate)}）`, `${s.without_skill.passed}/${s.without_skill.total}（${pct(s.without_skill.pass_rate)}）`],
    ["平均用时", s.with_skill.seconds + " 秒", s.without_skill.seconds + " 秒"],
    ["平均 token", tok(s.with_skill.tokens), tok(s.without_skill.tokens)],
    ["平均模型调用", s.with_skill.model_calls + " 次", s.without_skill.model_calls + " 次"],
    ["实际使用技能", `${s.with_skill.used_skill ?? "-"}/${s.with_skill.runs ?? "-"} 次`, "—"]];
  rows.forEach((cells, i) => {
    const tr = el("tr", "");
    cells.forEach((c) => tr.append(el(i ? "td" : "th", "", String(c))));
    t.append(tr);
  });
  out.append(t);
  for (const c of r.cases) {
    const det = el("details", "skill-case");
    const w = c.with_skill.grading, wo = c.without_skill.grading;
    det.append(el("summary", "", `用例 ${c.id}：已安装 ${w.passed}/${w.total}${c.with_skill.skills_used.length ? "" : "（未调用）"}，未安装 ${wo.passed}/${wo.total}　${c.prompt.slice(0, 60)}`));
    for (const [side, run] of [["装了这个 Skill", c.with_skill], ["没装", c.without_skill]]) {
      const usedNote = run.with_skill ? (run.skills_used.length ? "，已调用" : "，未调用") : "";
      det.append(el("div", "skill-sub", `${side}（${run.seconds} 秒${usedNote}${run.error ? "，出错：" + run.error : ""}）`));
      for (const a of run.grading.assertions) det.append(el("div", "skill-fact", `${a.passed ? "✓" : "✗"} ${a.text} —— ${a.evidence}`));
      det.append(el("div", "tool-names", `${run.model_calls} 次模型调用（含完成检查）；用过的工具：${run.tools.length ? run.tools.join("、") : "没有"}${run.tokens != null ? "；" + run.tokens + " token" : ""}`));
      det.append(el("pre", "skill-body", run.answer || "（没有回答）"));
    }
    out.append(det);
  }
}
$("#open-skills").addEventListener("click", async () => {
  try {
    const r = await api("/api/skills-folder", {});
    if (!r.ok) toast("没能自动打开，请手动打开：" + r.path, true);
  } catch (e) { toast(e.message, true); }
});
async function mcpAction(path, body, btn, doneText) {
  if (mcpSaving || mcpReconnectPending) { $("#mcp-path").textContent = "请等当前 MCP 操作完成。"; return; }
  mcpReconnectPending = true; mcpLoadRevision++;
  btn.disabled = true;
  const old = btn.textContent;
  btn.textContent = "连接中…首次需下载，约 1 分钟";
  try {
    renderExternalExtensions(await api(path, body));
    toast(doneText);
    loadCatalog();
  } catch (e) { toast("连接结果未确认，请先查看服务状态：" + e.message, true); }
  finally {
    mcpReconnectPending = false; btn.disabled = false; btn.textContent = old;
    if (mcpQueued && !mcpConflict) { mcpQueued = false; mcpAutoSave(); }
    else if (!mcpDirty && !mcpConflict) loadMcpConfig().catch(() => {});
  }
}
// 改完点到别处自动保存；连接期间的后续修改排队，冲突时保留文本而不是强制重读覆盖。
async function mcpAutoSave() {
  const box = $("#mcp-config"), note = $("#mcp-path");
  const text = box.value;
  if (!mcpDirty) return;
  if (mcpConflict) { note.textContent = "配置需要先核对磁盘版本；当前编辑仍保留。"; return; }
  if (mcpSaving || mcpReconnectPending) { mcpQueued = true; note.textContent = "当前操作完成后会保存新的编辑。"; return; }
  if (mcpBase === null) { mcpNeedsReview("还没有可靠的磁盘基准，请先核对磁盘版本；当前编辑仍保留。"); return; }
  if (text.trim() === mcpBase.trim()) { mcpDirty = false; note.textContent = "没有未保存的修改。"; return; }
  if (text.trim()) {
    try { JSON.parse(text); } catch (e) { note.textContent = "JSON 格式错误，未保存：" + e.message; return; }
  }
  const base = mcpBase;
  mcpSaving = true; mcpLoadRevision++;
  note.textContent = "正在保存并连接…首次需下载，约 1 分钟";
  try {
    const info = await api("/api/mcp/config", { text, base });
    mcpBase = text.trim();
    mcpDirty = box.value.trim() !== mcpBase;
    renderExternalExtensions(info);
    note.textContent = mcpDirty ? "提交的配置已保存；新的编辑尚未保存。连接状态见上方工具列表。" : "配置已保存，连接状态见上方工具列表。";
    toast("配置已保存");
    loadCatalog();
  } catch (e) {
    if (e.status === 409) mcpNeedsReview("配置在别处改过，本次未保存；当前编辑仍保留，请先核对磁盘版本。");
    else if (!e.status || e.status >= 500) mcpNeedsReview("保存结果未确认，可能已经写入；当前编辑仍保留，请先核对磁盘版本再操作。");
    else { mcpQueued = false; note.textContent = "没有保存：" + e.message; }
  } finally {
    mcpSaving = false;
    if (mcpQueued && !mcpConflict) { mcpQueued = false; mcpAutoSave(); }
  }
}
function mcpDisplayDisk(disk) {
  mcpInspectedText = disk.text; $("#mcp-disk-text").value = disk.text; $("#mcp-disk-box").hidden = false;
  $("#mcp-path").textContent = "磁盘版本在下方只读框中；当前编辑仍保留，请自行核对并合并。";
}
async function mcpInspectDisk() {
  if (mcpSaving || mcpReconnectPending || !mcpConflict) return;
  const revision = ++mcpLoadRevision;
  try {
    const disk = await api("/api/mcp/config");
    if (revision === mcpLoadRevision && !mcpSaving && !mcpReconnectPending && mcpConflict) mcpDisplayDisk(disk);
  } catch (e) { $("#mcp-path").textContent = "读取磁盘版本失败，当前编辑仍保留：" + e.message; }
}
async function mcpReviewDisk(keepEdit) {
  if (mcpSaving || mcpReconnectPending) return;
  const note = $("#mcp-path"), revision = ++mcpLoadRevision;
  try {
    const disk = await api("/api/mcp/config");
    if (revision !== mcpLoadRevision || mcpSaving || mcpReconnectPending) return;
    if (keepEdit && (mcpInspectedText === null || mcpInspectedText.trim() !== disk.text.trim())) {
      mcpDisplayDisk(disk); note.textContent = "请先查看下方最新磁盘版本并自行合并，再点“核对后保留编辑”。"; return;
    }
    const question = keepEdit ? "请先自行合并磁盘上的变化。确认后会保留当前文本作为编辑，下一次保存将用它替换磁盘版本。确定已核对吗？"
      : "读取磁盘版本会丢弃当前编辑。确定已经备份或不需要这些修改吗？";
    if (!confirm(question)) return;
    mcpBase = disk.text; mcpConflict = false; mcpConflictControls(false);
    if (keepEdit) {
      mcpDirty = $("#mcp-config").value.trim() !== mcpBase.trim();
      note.textContent = mcpDirty ? "已保留编辑；确认内容后点“保存当前编辑”。" : "当前编辑与磁盘版本一致。";
    } else {
      $("#mcp-config").value = disk.text; mcpDirty = false;
      note.textContent = "已读取磁盘版本。保存在 " + disk.path;
    }
  } catch (e) { note.textContent = "读取磁盘版本失败，当前编辑仍保留：" + e.message; }
}
$("#mcp-config").addEventListener("change", mcpAutoSave);
$("#mcp-save").addEventListener("click", mcpAutoSave);
$("#mcp-show-disk").addEventListener("click", mcpInspectDisk);
$("#mcp-read-disk").addEventListener("click", () => mcpReviewDisk(false));
$("#mcp-keep-edit").addEventListener("click", () => mcpReviewDisk(true));
$("#mcp-reload").addEventListener("click", (e) => mcpAction("/api/mcp/reload", {}, e.currentTarget, "已重新连接"));

// ================================================================ 任务
const TASK_STATUS = {
  completed: "ok", running: "warn", failed: "neg", stopped: "", paused: "warn", interrupted: "warn",
  timed_out: "warn", partial: "warn",
};
const EVENT_LABELS = {
  "task.started": "开始", "task.resumed": "继续", "task.interrupted": "已中断", "task.completed": "完成", "task.dismissed": "已归档",
  "task.failed": "出错", "task.stopped": "停止", "task.paused": "暂停", "task.repair_requested": "要求修正",
  "model.responded": "模型回复", "model.failed": "模型出错", "tool.called": "调用工具", "tool.finished": "工具结果",
  "tool.unknown_outcome": "结果不明", "verification.finished": "完成检查",
  "plan.updated": "更新计划", "plan.unfinished": "计划未完成", "loop.hint": "执行提示",
  "model.escalated": "切换至复杂任务模型", "model.fallback": "切换至备用模型",
  "task.timed_out": "超时", "task.partial": "部分完成", "task.time_limit": "达到时间上限", "task.spinning": "重复执行，已停止", "task.resume_note": "继续前的进度",
  "tool.abandoned": "停止等待工具", "model.abandoned": "停止等待模型", "skill.loaded": "使用技能",
  "stepback.done": "复核完成", "stepback.failed": "复核失败", "task.stepback_stop": "复核后停止",
  "workbench.copy": "创建副本", "workbench.check": "运行检查", "workbench.merged": "合并回项目",
  "workbench.merge_failed": "合并失败", "workbench.discarded": "丢弃副本", "workbench.unmerged": "副本未合并",
  "workbench.undone": "已撤回改动", "cap.memory": "挑选记忆",
};
// 时间说人话：今天 11:23、昨天 09:10、11 月 2 日 10:00（不是今年再带上年份），不写到秒
function fmtTime(t) {
  if (!t) return "";
  const d = new Date(t * 1000), now = new Date();
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000;
  if (t >= start) return "今天 " + hm;
  if (t >= start - 86400) return "昨天 " + hm;
  return (d.getFullYear() === now.getFullYear() ? "" : `${d.getFullYear()} 年 `) + `${d.getMonth() + 1} 月 ${d.getDate()} 日 ${hm}`;
}

function eventText(e) {
  const d = e.data || {};
  if (e.type === "tool.called") return `${TOOL_LABELS[d.name] || d.name} ${briefArgs(d.arguments || {})}`;
  if (e.type === "tool.finished") return `${d.ok ? "✓" : d.unknown ? "?" : "✗"} ${(d.result_preview || "").slice(0, 160)}`;
  if (e.type === "tool.abandoned" || e.type === "model.abandoned") return `${d.name || ""} ${d.why === "stopped" ? "手动停止" : "等待超时"}（${d.after_s} 秒）`;
  if (e.type === "model.responded") return d.tool_calls && d.tool_calls.length ? "要调用：" + d.tool_calls.join("、") : (d.content || "").slice(0, 160);
  if (e.type === "verification.finished") return `${(VERDICT[d.verdict] || VERDICT.unsure)[0]} ${d.reason || ""}`;
  if (e.type === "task.started") return d.goal || "";
  if (e.type === "plan.updated") {
    const steps = d.steps || [];
    const done = steps.filter((s) => s.status === "done").length;
    return `第 ${d.version} 版：完成 ${done}/${steps.length} 步` + (d.reason ? `；${d.reason}` : "");
  }
  if (e.type === "plan.unfinished") return "还没做完：" + (d.steps || []).join("、");
  if (e.type === "loop.hint") return (d.hint || "").slice(0, 160);
  if (e.type === "model.escalated") return `${d.reason || ""}，换成 ${d.model || ""}`;
  if (e.type === "stepback.done") return `${d.model || ""}：${(d.text || "").slice(0, 300)}`;
  if (e.type === "workbench.copy") return `${d.repo}：这次在副本里改`;
  if (e.type === "workbench.check") return `${d.ok ? "✓" : "✗"} ${d.command || ""}`;
  if (e.type === "workbench.merged") return `${d.repo}：${d.files} 个文件` + (d.checked ? "（检查过了）" : "（没有自动检查）");
  if (e.type === "workbench.undone") return (d.done || []).concat(d.problems || []).join("；");
  if (e.type === "skill.loaded") return `${d.name}${d.version ? " 版本 " + d.version : ""}（指纹 ${d.fingerprint}）`;
  return d.error || d.reason || (d.answer || "").slice(0, 160) || "";
}

// 一件事一行：说了什么（最多两行）、状态（做完的不写）、时间、动手几步；过程点“过程”再看
// 界面 F（曦光 v5）：每件事一颗星（在做的呼吸、等你的主色、做完的淡）+ 说了什么；列过计划的多一行
// “第几步 / 共几步 · 眼下这一步”和一条进度条（在做的呼吸、流光；停着的静止）
let taskDetailId = 0;
// Keep expanded process records and their page when the task list refreshes or changes page.
const taskOpenDetails = new Map();
function renderTask(t) {
  const live = t.status === "running";
  const card = el("div", "memory task x-task" + (live ? " live" : t.resumable && t.status !== "dismissed" ? " waiting" : ""));
  card.dataset.taskId = t.task_id;
  const body = el("div", "m-body");
  const goal = el("div", "m-content task-goal");
  goal.append(el("span", "xstar"), el("span", "task-goal-text", t.goal || "（空）"));
  goal.title = t.goal || "";
  body.append(goal);
  const steps = t.steps && t.steps.total && !["completed", "dismissed"].includes(t.status) ? t.steps : null;
  if (steps) {
    const at = Math.min(steps.total, steps.done + 1);
    body.append(el("div", "task-step", `第 ${at} 步 / 共 ${steps.total} 步` + (steps.now ? ` · ${steps.now}` : "")));
  }
  const meta = el("div", "m-meta");
  if (t.status !== "completed") meta.append(el("span", "badge " + (TASK_STATUS[t.status] || ""), t.status === "dismissed" ? "已归档" : t.status_text));
  // 检查员的结论不挂在任务卡上（12-03）：过程记录里有“完成检查”那一条
  meta.append(el("span", "", taskTime(t.created)));
  const counts = [t.tool_calls ? `工具调用 ${t.tool_calls} 次` : "", t.runs > 1 ? `运行 ${t.runs} 次` : ""].filter(Boolean);
  if (counts.length) meta.append(el("span", "", counts.join(" · ")));
  const detail = el("details", "task-events");
  const sum = el("summary", "", "执行记录");
  detail.append(sum);
  meta.append(detail);
  body.append(meta);
  if (t.error && !["completed", "partial", "dismissed"].includes(t.status)) {
    // 和对话里一样：一句人话的原因，做到哪一步，接口原话收起来
    const err = el("div", "answer err task-error");
    renderError(err, t.error);
    err.querySelector(".err-title")?.remove();          // 上面已经有“出错 / 已停止”的标签
    err.querySelector(".err-go")?.remove();
    body.append(err);
  }
  if (t.workbench) body.append(benchLine(t));
  const events = el("div", "task-event-box");
  events.id = `task-events-${++taskDetailId}`; events.hidden = true;
  sum.setAttribute("aria-controls", events.id);
  body.append(events);
  let detailState = "idle", detailPage = taskOpenDetails.get(t.task_id) || 0;
  async function readTaskEvents() {
    if (detailState === "loading" || detailState === "loaded") return;
    detailState = "loading"; events.setAttribute("aria-busy", "true");
    events.replaceChildren();
    const status = el("div", "hint", "正在读取过程…"); status.setAttribute("role", "status"); events.append(status);
    try {
      const d = await api(`/api/tasks/${encodeURIComponent(t.task_id)}`);
      if (!card.isConnected) return;
      if (!Array.isArray(d.events) || !Array.isArray(d.sequence_problems)) throw new Error("过程记录不完整");
      events.replaceChildren();
      events.append(taskEvidenceFold(card, detail, t.task_id));
      if (d.sequence_problems.length) {
        const warning = el("div", "hint err task-event-warning", "记录不完整：" + d.sequence_problems.join("；"));
        warning.setAttribute("role", "status"); events.append(warning);
      }
      if (!d.events.length) events.append(el("div", "hint", "暂无过程记录。"));
      else {
        const pageSize = 8, ol = el("ol", "event-list"), nav = el("nav", "mem-pages task-event-pages");
        nav.setAttribute("aria-label", "任务过程翻页");
        const first = el("button", "ghost small", "最早"), previous = el("button", "ghost small", "上一页"),
          next = el("button", "ghost small", "下一页"), last = el("button", "ghost small", "最新");
        for (const [button, direction] of [[first, "first"], [previous, "previous"], [next, "next"], [last, "last"]]) {
          button.type = "button"; button.dataset.eventPage = direction;
        }
        first.hidden = last.hidden = d.events.length <= pageSize * 2;
        const position = el("span", "hint"); position.setAttribute("role", "status"); position.setAttribute("aria-live", "polite");
        nav.append(first, previous, position, next, last); nav.hidden = d.events.length <= pageSize;
        let page = Math.min(detailPage, Math.max(0, Math.ceil(d.events.length / pageSize) - 1));
        const renderPage = () => {
          detailPage = page;
          if (detail.open) taskOpenDetails.set(t.task_id, page);
          const start = page * pageSize, end = Math.min(start + pageSize, d.events.length);
          ol.replaceChildren(); ol.start = start + 1;
          for (const e of d.events.slice(start, end)) {
            const li = el("li");
            li.append(el("b", "", EVENT_LABELS[e.type] || e.type), el("span", "", " " + eventText(e)));
            ol.append(li);
          }
          position.textContent = `${start + 1}–${end} / ${d.events.length}`;
          first.setAttribute("aria-disabled", String(start === 0)); previous.setAttribute("aria-disabled", String(start === 0));
          next.setAttribute("aria-disabled", String(end >= d.events.length)); last.setAttribute("aria-disabled", String(end >= d.events.length));
        };
        const turnPage = (button, target) => { if (button.getAttribute("aria-disabled") !== "true") { page = target(); renderPage(); } };
        first.addEventListener("click", () => turnPage(first, () => 0));
        previous.addEventListener("click", () => turnPage(previous, () => page - 1));
        next.addEventListener("click", () => turnPage(next, () => page + 1));
        last.addEventListener("click", () => turnPage(last, () => Math.ceil(d.events.length / pageSize) - 1));
        events.append(el("div", "hint task-event-note", "按记录顺序显示；部分内容是摘要。"), nav, ol);
        renderPage();
      }
      detailState = "loaded";
    } catch (e) {
      if (!card.isConnected) return;
      detailState = "error"; events.replaceChildren();
      const message = el("div", "hint err", "过程读取失败：" + e.message); message.setAttribute("role", "status");
      const retry = el("button", "ghost small", "重新读取过程"); retry.type = "button";
      retry.addEventListener("click", () => { sum.focus({ preventScroll: true }); readTaskEvents(); });
      events.append(message, retry);
    } finally { events.removeAttribute("aria-busy"); }
  }
  detail.addEventListener("toggle", () => {
    if (!card.isConnected) return;
    events.hidden = !detail.open;
    if (detail.open) {
      if (!taskOpenDetails.has(t.task_id)) taskOpenDetails.set(t.task_id, detailPage);
      if (detailState === "idle") readTaskEvents();
    } else {
      taskOpenDetails.delete(t.task_id);
      const fold = events.querySelector("details.turn-evidence");
      if (fold) fold.open = false;
    }
  });
  if (taskOpenDetails.has(t.task_id)) detail.open = true;
  card.append(body);
  const acts = el("div", "task-acts");
  if (t.resumable && t.status !== "dismissed") {
    const b = el("button", "ghost small go task-resume", "继续");
    b.disabled = taskResumePending || taskResumeUncertain;
    b.addEventListener("click", () => resumeTask(t.task_id, t.goal));
    const drop = el("button", "ghost small task-dismiss", "归档");
    drop.disabled = taskDismissPending || taskDismissUncertain;
    drop.title = "从未完成列表移除，保留任务记录";
    drop.addEventListener("click", () => dismissTask(`/api/tasks/${encodeURIComponent(t.task_id)}/dismiss`, drop));
    acts.append(b, drop);
  } else if (t.status === "running") {
    const b = el("button", "ghost small task-stop", "停止");
    b.disabled = taskStopPending || taskStopUncertain;
    b.addEventListener("click", () => stopTask(t.task_id));
    acts.append(b);
  }
  if (acts.children.length) card.append(acts);
  if (steps) card.append(taskBar({ done: steps.done, total: steps.total, now: !!steps.now }, live));   // 单独一行、整张卡那么宽
  return card;
}
// 她这次改了他的项目（workbench.py）：git 项目在副本里改、过了检查才合并；别的文件改之前留了底。一键撤回
function benchLine(t) {
  const w = t.workbench, box = el("div", "task-bench");
  const parts = [];
  for (const c of w.copies || []) {
    const n = (c.files || []).length;
    if (c.status === "merged") parts.push(`${c.repo}：已合并 ${n} 个文件` + (c.check ? (c.check_ok ? `（${c.check} 通过）` : "") : "（未执行自动检查）"));
    else if (c.status === "open") parts.push(`${c.repo}：副本未合并` + (c.check_ok === false ? `（${c.check} 未通过）` : "") + (c.merge_error ? "（合并失败）" : ""));
    else if (c.status === "undone") parts.push(`${c.repo}：已撤回`);
    else if (c.status === "discarded") parts.push(`${c.repo}：已丢弃副本，未合并到项目`);
  }
  const saved = (w.saved || []).filter(x => !x.restored);
  if (saved.length) parts.push(`改了 ${saved.length} 个文件（改之前留了底）：` + saved.slice(0, 4).map(x => x.name + (x.new ? "（新建）" : "")).join("、") + (saved.length > 4 ? "…" : ""));
  else if ((w.saved || []).length) parts.push("改过的文件已经放回原样");
  box.append(el("span", "", parts.join("；") || "动过你的项目"));
  if (w.undoable && t.status !== "running") {
    const b = el("button", "ghost small task-undo", "撤回改动");
    b.title = "撤销这次修改，文件恢复原状";
    b.disabled = taskUndoPending || taskUndoUncertain;
    b.addEventListener("click", () => taskUndo(t));
    box.append(b);
  }
  return box;
}

let taskStopPending = false, taskStopUncertain = false;
function taskStopControls() {
  document.querySelectorAll(".task-stop").forEach((b) => { b.disabled = taskStopPending || taskStopUncertain; });
  $("#task-stop-reviewed").hidden = !taskStopUncertain;
}
$("#task-stop-reviewed").addEventListener("click", () => {
  taskStopUncertain = false; taskStopControls();
  $("#task-stop-status").textContent = "请检查任务状态后再决定是否操作。";
});
async function stopTask(taskId) {
  if (taskStopPending || taskStopUncertain) return;
  taskStopPending = true; taskReq++; taskStopControls();
  $("#task-stop-feedback").hidden = false; const status = $("#task-stop-status");
  status.textContent = "正在请求停止这项任务…";
  try {
    await api(`/api/tasks/${encodeURIComponent(taskId)}/stop`, {});
    status.textContent = "停止请求已发出，任务可能需要一些时间才能停下；请刷新查看状态。";
    loadTasks();
  } catch (e) {
    if (e.status === 409) {
      status.textContent = "未发送停止请求：无法确认这项任务仍在前台运行，请刷新查看。";
      loadTasks();
    } else {
      taskStopUncertain = true;
      status.textContent = "停止请求结果未确认，任务可能仍在运行。请先检查任务状态再决定是否重试。";
    }
  } finally { taskStopPending = false; taskStopControls(); }
}

let taskUndoPending = false, taskUndoUncertain = false;
function taskUndoControls() {
  document.querySelectorAll(".task-undo").forEach((b) => { b.disabled = taskUndoPending || taskUndoUncertain; });
  $("#task-undo-reviewed").hidden = !taskUndoUncertain;
}
$("#task-undo-reviewed").addEventListener("click", () => {
  taskUndoUncertain = false; taskUndoControls();
  $("#task-undo-status").textContent = "请确认项目文件和任务记录后，再决定是否撤回。";
});
async function taskUndo(t) {
  if (taskUndoPending || taskUndoUncertain) return;
  if (!confirm("撤回她这次对你项目的改动？")) return;
  taskUndoPending = true; taskReq++; taskUndoControls();
  const feedback = $("#task-undo-feedback"), status = $("#task-undo-status");
  feedback.hidden = false; status.textContent = `正在撤回：${t.goal || "这项任务"}…`;
  let completed = false;
  try {
    const r = await api(`/api/tasks/${encodeURIComponent(t.task_id)}/workbench/undo`, {});
    if (!r.ok) {
      taskUndoUncertain = true;
      status.textContent = `撤回可能只完成了一部分。请检查项目文件和任务记录：${(r.problems || []).join("；")}`;
      loadTasks(); return;
    }
    completed = true;
    if (!await loadTasks()) throw new Error("刷新失败");
    status.textContent = "撤回已完成，任务列表已更新。";
  } catch (_) {
    taskUndoUncertain = true;
    status.textContent = completed ? "撤回已完成，但任务列表未能更新。请检查项目文件和任务记录。" : "撤回结果未确认，操作可能已执行或仍在进行。请检查项目文件和任务记录后再决定是否重试。";
  } finally { taskUndoPending = false; taskUndoControls(); }
}

let taskDismissPending = false, taskDismissUncertain = false;
function taskDismissControls() {
  document.querySelectorAll(".task-dismiss").forEach((b) => { b.disabled = taskDismissPending || taskDismissUncertain; });
  $("#task-dismiss-reviewed").hidden = !taskDismissUncertain;
}
$("#task-dismiss-reviewed").addEventListener("click", () => {
  taskDismissUncertain = false; taskDismissControls();
  $("#task-dismiss-status").textContent = "请检查任务记录后再决定是否操作。";
});
async function dismissTask(url, btn, ids = null) {
  if (taskDismissPending || taskDismissUncertain) return;
  taskDismissPending = true; taskReq++; taskDismissControls();
  const feedback = $("#task-dismiss-feedback"), status = $("#task-dismiss-status");
  feedback.hidden = false; status.textContent = "正在归档…";
  let completed = false;
  try {
    const r = await api(url, ids === null ? {} : { task_ids: ids });
    completed = true;
    if (!await loadTasks()) throw new Error("刷新失败");
    status.textContent = r.dismissed !== undefined ? `已归档 ${r.dismissed} 项` + (r.skipped ? `；${r.skipped} 项已不在待处理列表中。` : "。") : "已归档，可在任务记录中查看。";
    loadTaskBadge();
  } catch (_) {
    taskDismissUncertain = true;
    status.textContent = completed ? "操作已完成，但任务列表未能更新，请先检查任务记录。" : "归档结果未确认，可能已有部分任务归档。请核对任务记录后再重试。";
  } finally { taskDismissPending = false; taskDismissControls(); }
}

// 做完的按日子分组：今天 / 昨天 / 这周 / 某年某月
// 任务卡片上的时间：今天、昨天只写几点（上面的分组已经写了哪天），更早的写日期
function taskTime(t) {
  if (!t) return "";
  const d = new Date(t * 1000), now = new Date();
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000;
  if (t >= start) return hm;
  if (t >= start - 86400) return "昨天 " + hm;
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日 ${hm}`;
}
function weekStart(now = new Date()) {
  return new Date(now.getFullYear(), now.getMonth(), now.getDate() - (now.getDay() + 6) % 7);
}
function dayLabel(t, now = new Date()) {
  const d = new Date(t * 1000);
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  if (d >= start) return "今天";
  start.setDate(start.getDate() - 1);
  if (d >= start) return "昨天";
  if (d >= weekStart(now)) return "本周";
  return `${d.getFullYear()} 年 ${d.getMonth() + 1} 月`;
}
const UNFINISHED_PREVIEW = 3, TASK_HISTORY_PAGE = 5;
let taskReq = 0, taskDone = [], taskDoneTotal = 0, taskDoneOffset = 0, taskMorePending = false, runningOffset = 0, unfinishedOffset = 0, taskHistoryPage = 0;
let taskData = null;
// 她在做的事：① 正在做 ② 等你决定（没做完、可以继续的）③ 赚钱（另一张卡）④ 做过的事（收起来，按日子分）
// 顺序和别处统一（ced15dc）：按时间从上往下，最新的在最下面；“更早的”按钮放在列表上头
function renderTaskGroups() {
  const r = taskData;
  $("#v8-task-count").textContent = Number.isInteger(r.week_completed) ? String(r.week_completed) : "—";
  $("#v8-task-sub").textContent = [r.unfinished.length && `${r.unfinished.length} 项未完成`, r.running.length && `${r.running.length} 项进行中`].filter(Boolean).join(" · ");
  const now = $("#task-now");
  const focusedPage = document.activeElement?.closest("#task-now [data-task-page]")?.dataset.taskPage;
  const focusedRunningPage = document.activeElement?.closest("#task-now [data-running-page]")?.dataset.runningPage;
  now.innerHTML = "";
  const oldest = (xs) => [...xs].sort((a, b) => (a.created || 0) - (b.created || 0));
  if (!r.running.length) runningOffset = 0;
  if (r.running.length) {
    const sec = el("section", "card task-group running");
    const head = el("header", "mem-group-head");
    head.append(el("h3", "", "进行中"), el("span", "count", String(r.running.length)));
    sec.append(head);
    const items = oldest(r.running);
    runningOffset = Math.min(runningOffset, Math.floor((items.length - 1) / UNFINISHED_PREVIEW) * UNFINISHED_PREVIEW);
    const end = items.length - runningOffset, start = Math.max(0, end - UNFINISHED_PREVIEW);
    if (items.length > UNFINISHED_PREVIEW) {
      const nav = el("nav", "task-pages"); nav.setAttribute("aria-label", "进行中任务翻页");
      const pageButton = (direction, label, unavailable, change) => {
        const button = el("button", "ghost small", label); button.type = "button"; button.dataset.runningPage = direction;
        button.setAttribute("aria-disabled", String(unavailable));
        button.addEventListener("click", () => {
          if (button.getAttribute("aria-disabled") === "true") return;
          runningOffset += change; renderTaskGroups();
          $(`#task-now [data-running-page="${direction}"]`)?.focus({preventScroll:true});
        });
        return button;
      };
      const position = el("span", "hint", `${start + 1}–${end} / ${items.length}`);
      position.setAttribute("role", "status"); position.setAttribute("aria-live", "polite");
      nav.append(pageButton("older", "更早", start === 0, UNFINISHED_PREVIEW), position,
        pageButton("newer", "更新", runningOffset === 0, -UNFINISHED_PREVIEW));
      sec.append(nav);
    }
    const box = el("div", "mem-rows");
    items.slice(start, end).forEach((t) => box.append(renderTask(t)));
    sec.append(box);
    now.append(sec);
    if (focusedRunningPage) now.querySelector(`[data-running-page="${focusedRunningPage}"]`)?.focus({preventScroll:true});
  }
  if (!r.unfinished.length) unfinishedOffset = 0;
  if (r.unfinished.length) {
    const sec = el("section", "card task-group attention");
    const head = el("header", "mem-group-head");
    head.append(el("h3", "", "未完成"), el("span", "count", String(r.unfinished.length)));
    if (r.unfinished.length > 1) {
      const all = el("button", "ghost small task-dismiss", "全部归档");
      all.type = "button"; all.disabled = taskDismissPending || taskDismissUncertain;
      all.addEventListener("click", () => {
        if (taskDismissPending || taskDismissUncertain) return;
        const ids = r.unfinished.map((t) => t.task_id);
        if (confirm(`归档这 ${ids.length} 项未完成的任务？归档后将从未完成列表移除，保留任务记录。`)) dismissTask("/api/tasks/dismiss-unfinished", all, ids);
      });
      head.append(all);
    }
    sec.append(head);
    const items = oldest(r.unfinished);
    unfinishedOffset = Math.min(unfinishedOffset, Math.floor((items.length - 1) / UNFINISHED_PREVIEW) * UNFINISHED_PREVIEW);
    const end = items.length - unfinishedOffset, start = Math.max(0, end - UNFINISHED_PREVIEW);
    if (items.length > UNFINISHED_PREVIEW) {
      const nav = el("nav", "task-pages"); nav.setAttribute("aria-label", "未完成任务翻页");
      const pageButton = (direction, label, unavailable, change) => {
        const button = el("button", "ghost small", label);
        button.type = "button"; button.dataset.taskPage = direction;
        button.setAttribute("aria-disabled", String(unavailable));
        button.addEventListener("click", () => {
          if (button.getAttribute("aria-disabled") === "true") return;
          unfinishedOffset += change; renderTaskGroups();
          $(`#task-now [data-task-page="${direction}"]`)?.focus({ preventScroll: true });
        });
        return button;
      };
      const position = el("span", "hint", `${start + 1}–${end} / ${items.length}`);
      position.setAttribute("role", "status"); position.setAttribute("aria-live", "polite");
      nav.append(pageButton("older", "更早", start === 0, UNFINISHED_PREVIEW), position,
        pageButton("newer", "更新", unfinishedOffset === 0, -UNFINISHED_PREVIEW));
      sec.append(nav);
    }
    const box = el("div", "mem-rows");
    items.slice(start, end).forEach((t) => box.append(renderTask(t)));
    sec.append(box);
    now.prepend(sec);
    if (focusedPage) now.querySelector(`[data-task-page="${focusedPage}"]`)?.focus({ preventScroll: true });
  }
  if (!r.running.length && !r.unfinished.length) {
    const idle = el("div", "card empty-list task-idle");
    idle.append(el("p", "", taskDoneTotal ? "暂无进行中的任务。" : "暂无任务。可在对话中发起任务。"));
    const go = el("button", "ghost small", "去对话");
    go.type = "button";
    go.addEventListener("click", () => document.querySelector('.nav[data-view="chat"]').click());
    idle.append(go); now.append(idle);
  }
  // 做过的事：按日子分，早的在上
  const list = $("#task-list");
  list.innerHTML = "";
  $("#task-history").hidden = !taskDoneTotal;
  $("#task-history-count").textContent = taskDoneTotal ? `${taskDoneTotal} 项` : "";
  const sortedDone = oldest(taskDone);
  taskHistoryPage = Math.min(taskHistoryPage, Math.max(0, Math.ceil(sortedDone.length / TASK_HISTORY_PAGE) - 1));
  const end = sortedDone.length - taskHistoryPage * TASK_HISTORY_PAGE, start = Math.max(0, end - TASK_HISTORY_PAGE);
  let day = "";
  for (const t of sortedDone.slice(start, end)) {
    const k = dayLabel(t.created || 0);
    if (k !== day) { list.append(el("div", "task-day", k)); day = k; }
    list.append(renderTask(t));
  }
  taskHistoryControls(start, end);
  scheduleTableScrollHints();
}
function taskHistoryControls(start = Math.max(0, taskDone.length - (taskHistoryPage + 1) * TASK_HISTORY_PAGE), end = taskDone.length - taskHistoryPage * TASK_HISTORY_PAGE) {
  const hasOlder = start > 0 || taskDoneOffset < taskDoneTotal;
  $("#task-history-pages").hidden = taskDone.length <= TASK_HISTORY_PAGE && !hasOlder;
  $("#tasks-more").setAttribute("aria-disabled", String(taskMorePending || !hasOlder));
  $("#tasks-newer").setAttribute("aria-disabled", String(taskMorePending || taskHistoryPage === 0));
  $("#task-history-position").textContent = taskDone.length ? `已加载 ${taskDone.length} 项 · 本页 ${start + 1}–${end}` : "";
}
async function loadTasks(append = false) {
  if (append && taskMorePending) return false;
  const my = ++taskReq, offset = append ? taskDoneOffset : 0;
  const more = $("#tasks-more"), status = $("#tasks-load-status"), overview = $("#task-overview-status");
  if (append) { taskMorePending = true; taskHistoryControls(); status.textContent = "正在读取更早的任务…"; }
  else { overview.hidden = false; overview.classList.remove("err"); overview.textContent = taskData ? "正在刷新任务…" : "正在读取任务…"; }
  try {
    const r = await api(`/api/tasks/overview?offset=${offset}&limit=20&work=1`);
    if (my !== taskReq) return false;
    if (!r || !Array.isArray(r.running) || !Array.isArray(r.unfinished) || !Array.isArray(r.done) || !Number.isInteger(r.done_total) || r.done_total < 0) throw new Error("任务数据不完整");
    const focusedMore = append && document.activeElement === more;
    const seen = new Set(append ? taskDone.map((t) => t.task_id) : []);
    const fresh = r.done.filter((t) => { if (seen.has(t.task_id)) return false; seen.add(t.task_id); return true; });
    taskData = r;
    taskDone = append ? taskDone.concat(fresh) : fresh;
    taskDoneOffset = offset + r.done.length;
    taskDoneTotal = r.done_total;
    if (append && fresh.length) taskHistoryPage++;
    else if (!append) taskHistoryPage = 0;
    renderTaskGroups();
    overview.hidden = true; overview.textContent = "";
    if (append) {
      status.textContent = fresh.length ? `已读取 ${fresh.length} 项更早的任务。` : "没有更多新记录。任务列表可能已变化，请刷新。";
      if (focusedMore && $("#task-history-pages").hidden) {
        const first = [...document.querySelectorAll("#task-list .task")].find((c) => fresh.some((t) => t.task_id === c.dataset.taskId));
        const goal = first?.querySelector(".task-goal");
        if (goal) { goal.tabIndex = -1; goal.focus({ preventScroll: true }); }
        else $("#task-history > summary").focus({ preventScroll: true });
      }
    } else { status.textContent = ""; overview.hidden = true; overview.textContent = ""; }
    return true;
  } catch (e) {
    if (my === taskReq) {
      if (append) status.textContent = "读取失败，请重试。";
      if (!append || (!overview.hidden && overview.textContent.startsWith("正在"))) {
        overview.hidden = false; overview.classList.add("err"); overview.textContent = taskData ? "任务读取失败，以下是上次读取的内容；请刷新重试。" : "任务读取失败，请点刷新重试。";
      }
      toast(e.message, true);
    }
    return false;
  } finally {
    if (append) { taskMorePending = false; taskHistoryControls(); }
  }
}
$("#tasks-more").addEventListener("click", () => {
  if (taskMorePending) return;
  const olderCached = taskDone.length - (taskHistoryPage + 1) * TASK_HISTORY_PAGE > 0;
  if (olderCached) { taskHistoryPage++; renderTaskGroups(); }
  else if (taskDoneOffset < taskDoneTotal) loadTasks(true);
});
$("#tasks-newer").addEventListener("click", () => {
  if (!taskMorePending && taskHistoryPage > 0) { taskHistoryPage--; renderTaskGroups(); }
});
$("#tasks-refresh").addEventListener("click", () => { loadTasks(); loadMoney(); });

// ---------- 赚钱面板（阶段 1 第 3 项）----------
// 每条路子一行：做到哪了、在等你什么、收入（附证据）、这个月模型费、你花的时间、截止
function moneyYuan(x) { return `¥${(Math.round(x * 100) / 100).toLocaleString("zh-CN")}`; }
function moneyLeft(t) {
  const s = t - Date.now() / 1000;
  if (s <= 0) return "已经过了";
  if (s < 3600) return `还剩 ${Math.max(1, Math.round(s / 60))} 分钟`;
  if (s < 172800) return `还剩 ${Math.round(s / 3600)} 小时`;
  return `还剩 ${Math.round(s / 86400)} 天`;
}
function moneyWhen(t) {        // 截止时间（多半在以后）：今天 / 明天 / 几月几日
  const d = new Date(t * 1000), now = new Date();
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  const day = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / 86400000);
  return (["昨天 ", "今天 ", "明天 ", "后天 "][day + 1] || `${d.getMonth() + 1} 月 ${d.getDate()} 日 `) + hm;
}
function moneyAgo(t) {
  const s = Date.now() / 1000 - t;
  if (s < 90) return "刚才";
  if (s < 5400) return `${Math.round(s / 60)} 分钟前`;
  if (s < 129600) return `${Math.round(s / 3600)} 小时前`;
  return `${Math.round(s / 86400)} 天前`;
}
function moneyIn(t) {
  const s = t - Date.now() / 1000;
  if (s <= 60) return "马上";
  if (s < 5400) return `${Math.round(s / 60)} 分钟后`;
  return `${Math.round(s / 3600)} 小时后`;
}
// 项目记录：正在进行和本月结束的项目分开翻页，不把记账数额当作已核实到账。
const MONEY_PAGE_SIZE = 3, moneyPages = {live: 0, ended: 0};
let moneyRequest = 0, moneyLoaded = false;
function showMoneyPage(kind) {
  const box = $(`#money-${kind}-rows`), nav = $(`#money-${kind}-pages`);
  if (!box || !nav) return;
  const rows = [...box.querySelectorAll(':scope > .money-row')];
  moneyPages[kind] = Math.min(moneyPages[kind], Math.max(0, Math.ceil(rows.length / MONEY_PAGE_SIZE) - 1));
  const start = moneyPages[kind] * MONEY_PAGE_SIZE, end = Math.min(start + MONEY_PAGE_SIZE, rows.length);
  rows.forEach((row, i) => { row.hidden = i < start || i >= end; });
  nav.hidden = rows.length <= MONEY_PAGE_SIZE;
  nav.querySelector('[role=status]').textContent = rows.length ? `${start + 1}–${end} / ${rows.length}` : '';
  nav.querySelector('[data-page=previous]').setAttribute('aria-disabled', String(start === 0));
  nav.querySelector('[data-page=next]').setAttribute('aria-disabled', String(end >= rows.length));
}
$("#money-rows").addEventListener('click', (event) => {
  const button = event.target.closest('button[data-money-page]');
  if (!button || button.getAttribute('aria-disabled') === 'true') return;
  const kind = button.dataset.moneyPage;
  moneyPages[kind] += button.dataset.page === 'next' ? 1 : -1;
  showMoneyPage(kind);
});
async function loadMoney() {
  const request = ++moneyRequest, status = $("#money-load-status");
  let r;
  try {
    r = await api("/api/ventures/board");
    if (request !== moneyRequest) return;
    if (!r || !Array.isArray(r.rows) || !r.totals || !['income', 'expense', 'his_minutes'].every(k => Number.isFinite(r.totals[k])) ||
        !r.rows.every(x => x && Array.isArray(x.waiting) && Array.isArray(x.incomes))) throw new Error('项目记录不完整');
  } catch (_) {
    if (request === moneyRequest) {
      status.textContent = !moneyLoaded ? '项目与收入读取失败，请刷新重试。' : $("#money-board").hidden ? '项目与收入读取失败；上次读取时没有项目，请刷新重试。' : '项目与收入读取失败，显示的是上次读取的内容；请刷新重试。';
      status.hidden = false;
    }
    return;
  }
  moneyLoaded = true; status.hidden = true; status.textContent = '';
  const rows = r.rows;
  $("#money-board").hidden = !rows.length;
  if (!rows.length) return;
  const T = r.totals;
  $("#money-month").textContent = `${r.month} 这个月`;
  const rate = Number.isFinite(r.usd_cny) ? `美元按 1 美元 ≈ ${r.usd_cny} 元折算；` : "美元按固定汇率折算；";
  $("#money-note").textContent = `金额和用时来自项目记录，非到账或账单；用时可能含估算。${rate}其他币种按原数计为人民币。仅列未结束及本月结束的项目。`;
  $("#money-sums").innerHTML = [
    ["记录收入（估算）", moneyYuan(T.income), T.income > 0 ? "ok" : ""],
    T.expense ? ["记录花费（估算）", moneyYuan(T.expense), ""] : null,
    ["记录用时（可能估算）", `${Math.round(T.his_minutes)} 分钟`, ""],
  ].filter(Boolean).map(([k, v, c]) => `<div class="money-sum ${c}"><small>${k}</small><b>${escapeHtml(v)}</b></div>`).join("");
  const box = $("#money-rows"), endedOpen = !!box.querySelector('.money-ended')?.open;
  const progressScroll = new Map([...box.querySelectorAll('.money-row')].map(item => [item.dataset.id, item.querySelector('.money-doing-scroll')?.scrollTop || 0]));
  const focusedProgress = document.activeElement?.matches('.money-doing-scroll') ? document.activeElement.closest('.money-row')?.dataset.id : null;
  const progress = (value) => {
    const text = String(value || '');
    const long = text.length > 100 || (text.match(/\n/g) || []).length >= 3;
    return long
      ? `<div class="money-doing money-doing-scroll" tabindex="0" aria-label="项目进展，可滚动查看完整内容">${escapeHtml(text)}</div><small class="money-progress-hint">进展较长，可滚动查看</small>`
      : `<div class="money-doing">${escapeHtml(text)}</div>`;
  };
  const row = (x) => {
    const now = r.running_id === x.id;
    const st = now ? "正在做" : x.status_text;
    const cls = now || x.status === "running" ? "ok" : x.status === "waiting" ? "warn" : x.status === "stopped" ? "neg" : "";
    const lines = [];
    if (x.waiting.length) lines.push(`<div class="money-wait">在等你：${x.waiting.map((n) => escapeHtml(n.what)).join("；")}</div>`);
    if (x.doing) lines.push(progress(x.doing.summary));
    else if (x.why) lines.push(progress(x.why));
    if (x.deadline && x.deadline - Date.now() / 1000 < 3 * 86400) lines.push(`<small class="money-wait">截止：${escapeHtml(x.deadline_what || "")} ${moneyWhen(x.deadline)}（${moneyLeft(x.deadline)}）</small>`);
    x.incomes.forEach((i) => lines.push(`<small class="money-in">记录 +${escapeHtml(String(i.amount))} ${escapeHtml(i.currency || "")} ${escapeHtml(i.what || "")}${i.evidence ? ` · 凭据记录：${escapeHtml(i.evidence)}` : ""}</small>`));
    const stop = x.stop_days && !x.income_total && !["stopped", "done"].includes(x.status) && x.work_days >= x.stop_days * 0.6
      ? `<span class="money-warn" title="只计她实际工作的天数，到期无收入自动停止">接近止损：${x.work_days} / ${x.stop_days} 天</span>` : "";
    const meta = [`<span>第 ${x.day} 天</span>`, x.income_total ? `<span>累计记录（估算）${moneyYuan(x.income_total)}</span>` : "", stop,
      x.doing ? `<span>${moneyAgo(x.doing.t)}</span>` : ""].filter(Boolean).join("");
    const tip = [x.route, x.doing && x.doing.next ? "下一步：" + x.doing.next : "", x.next_at && !now ? "下次：" + moneyIn(x.next_at) : "",
      `你在这个项目上花了 ${Math.round(x.his_minutes_month)} 分钟`].filter(Boolean).join("\n");
    return `<div class="money-row${x.waiting.length ? " waiting" : ""}" data-id="${escapeHtml(x.id)}" title="${escapeHtml(tip)}">
      <div class="money-title"><b>${escapeHtml(x.title)}</b><span class="badge ${cls}">${escapeHtml(st)}</span><span class="money-meta">${meta}</span></div>${lines.join("")}</div>`;
  };
  const live = rows.filter((x) => !["stopped", "done"].includes(x.status));
  const ended = rows.filter((x) => ["stopped", "done"].includes(x.status));
  const focused = document.activeElement?.closest('[data-money-page]');
  const focusKind = focused?.dataset.moneyPage, focusDirection = focused?.dataset.page;
  const nav = (kind, label) => `<nav class="mem-pages money-pages" id="money-${kind}-pages" aria-label="${label}" hidden><button type="button" class="ghost small" data-money-page="${kind}" data-page="previous">上一页</button><span class="hint" role="status" aria-live="polite"></span><button type="button" class="ghost small" data-money-page="${kind}" data-page="next">下一页</button></nav>`;
  box.innerHTML = nav('live', '未结束的项目翻页') + `<div id="money-live-rows">${live.map(row).join("")}</div>`
    + (ended.length ? `<details class="money-ended"${endedOpen ? ' open' : ''}><summary>本月停了 / 做完的 ${ended.length} 个</summary>${nav('ended', '本月结束的项目翻页')}<div id="money-ended-rows">${ended.map(row).join("")}</div></details>` : "");
  showMoneyPage('live'); showMoneyPage('ended');
  for (const item of box.querySelectorAll('.money-row')) {
    const text = item.querySelector('.money-doing-scroll');
    if (!text) continue;
    text.scrollTop = progressScroll.get(item.dataset.id) || 0;
    if (focusedProgress === item.dataset.id && !item.hidden && text.getClientRects().length) text.focus({preventScroll:true});
  }
  if (!ended.length) moneyPages.ended = 0;
  if (focusKind && focusDirection) box.querySelector(`[data-money-page="${focusKind}"][data-page="${focusDirection}"]`)?.focus({preventScroll:true});
}

// ---------- 能力评估 ----------
let evalReadStale = false;
let evalTimer = null, evalActionState = null, evalActionPending = "", evalActionUncertain = false, evalActionChecking = false, evalActionChecked = false, evalActionRevision = 0, evalOwnAvailable = false;
const evalStartIds = ["eval-run", "eval-memory", "eval-memory-big", "eval-talk", "eval-browser", "eval-own"];
const evalPages = {results: 0, history: 0}, EVAL_PAGE_SIZE = 5;
let evalResultsRunId = null;
function showEvalPage(kind) {
  const rows = [...$(`#eval-${kind}`).children], nav = $(`#eval-${kind}-pages`);
  evalPages[kind] = Math.min(evalPages[kind], Math.max(0, Math.ceil(rows.length / EVAL_PAGE_SIZE) - 1));
  const start = evalPages[kind] * EVAL_PAGE_SIZE, end = Math.min(start + EVAL_PAGE_SIZE, rows.length);
  rows.forEach((row, i) => { row.hidden = i < start || i >= end; });
  nav.hidden = rows.length <= EVAL_PAGE_SIZE;
  nav.querySelector('[role=status]').textContent = rows.length ? `${start + 1}–${end} / ${rows.length}` : '';
  nav.querySelector('[data-page=previous]').setAttribute('aria-disabled', String(start === 0));
  nav.querySelector('[data-page=next]').setAttribute('aria-disabled', String(end >= rows.length));
}
for (const kind of ['results', 'history']) $(`#eval-${kind}-pages`).addEventListener('click', (event) => {
  const button = event.target.closest('button[data-page]');
  if (!button || button.getAttribute('aria-disabled') === 'true') return;
  evalPages[kind] += button.dataset.page === 'next' ? 1 : -1;
  showEvalPage(kind);
});
function evalActionControls() {
  const blocked = evalReadStale || !evalActionState || !!evalActionPending || evalActionUncertain || evalActionChecking || !!evalActionState.running;
  for (const id of evalStartIds) $("#" + id).disabled = blocked || (id === "eval-own" && !evalOwnAvailable);
  $("#eval-stop").disabled = evalReadStale || !evalActionState?.running || !evalActionState.run_id || !!evalActionPending || evalActionUncertain || evalActionChecking;
  $("#eval-action-check").hidden = !evalActionUncertain;
  $("#eval-action-check").disabled = !!evalActionPending || evalActionChecking;
  $("#eval-action-reviewed").hidden = !evalActionUncertain;
  $("#eval-action-reviewed").disabled = !evalActionChecked || !!evalActionPending || evalActionChecking;
}
function evalResultRow(r) {
  const card = el("div", "memory eval-row");
  const body = el("div", "m-body");
  body.append(el("div", "m-content", r.title));
  const meta = el("div", "m-meta");
  const [label, cls] = r.passed ? ["通过", "ok"] : r.model_error ? ["模型调用出错", "warn"] : ["没通过", "neg"];
  meta.append(el("span", "badge " + cls, label), el("span", "", r.category), el("span", "", `${r.seconds} 秒`));
  if (r.retried) meta.append(el("span", "", "被限流后补做"));
  body.append(meta);
  if (!r.passed && r.failed && r.failed.length) body.append(el("div", "hint err", r.failed.join("；")));
  if (!r.passed && r.answer) body.append(el("div", "hint eval-answer", "远黛的回答：" + r.answer));
  card.append(body);
  return card;
}

function renderEvalStatus(st) {
  const runId = st?.run_id || null;
  if (runId !== evalResultsRunId) { evalPages.results = 0; evalResultsRunId = runId; }
  const running = !!(st && st.running);
  $("#eval-run").hidden = running;
  $("#eval-memory").hidden = running;
  $("#eval-memory-big").hidden = running;
  $("#eval-talk").hidden = running;
  $("#eval-browser").hidden = running;
  $("#eval-own").hidden = running;
  $("#eval-stop").hidden = !running;
  const box = $("#eval-results");
  box.innerHTML = "";
  $("#eval-alert").hidden = true;
  const hasSession = !!st && (running || !!st.report_id || !!st.error || !!st.aborted);
  $("#eval-session").hidden = !hasSession;
  if (!hasSession) { $("#eval-progress").textContent = ""; return; }
  const done = (st.results || []).length;
  const passed = (st.results || []).filter((r) => r.passed).length;
  const modelErrors = (st.results || []).filter((r) => r.model_error).length;
  if (running) {
    const label = st.suite === "memory" ? (st.crowd ? "大量记忆测试：" : st.auto ? "记忆考试（新版本自己考，你一说话就停）：" : "记忆考试：") : st.suite === "own" ? "经验练习题：" : st.suite === "talk" ? "对话问题复查：" : st.suite === "browser" ? "浏览器操作测试：" : st.planning === false ? "（关掉计划对比）" : "";
    const noSelf = st.self_check === false ? "（关掉回答前自查）" : "";
    $("#eval-progress").textContent = label + noSelf + (st.current === "检查模型连接" ? "正在检查模型连接…"
      : (st.current || "").startsWith("整理聊天") ? `先把聊天交给她整理：${st.current.replace(/^整理聊天/, "")}`
      : (st.current || "").startsWith("混进") ? `${st.current}…`
      : `正在进行 ${Math.min(done + 1, st.total)}/${st.total}：${st.current || ""}`);
  } else if (st.error) {
    $("#eval-progress").textContent = "评估出错：" + st.error;
  } else {
    let t = (st.suite === "memory" ? (st.crowd ? "大量记忆测试" : "记忆考试") : st.suite === "own" ? "经验练习题" : st.suite === "talk" ? "对话问题复查" : st.suite === "browser" ? "浏览器操作测试" : "评估") + (done ? `完成：通过 ${passed}/${done - modelErrors}` : "没有完成任何任务");
    if (modelErrors) t += `（另有 ${modelErrors} 个是模型调用出错，不算进成绩）`;
    else if (done < st.total && !st.aborted) t += `（停止时还有 ${st.total - done} 个没做）`;
    $("#eval-progress").textContent = t;
  }
  // 出错原因单独醒目地显示，而不是藏在每一行里
  if (!running && st.aborted) {
    $("#eval-alert").textContent = st.aborted;
    $("#eval-alert").hidden = false;
  }
  (st.results || []).forEach((r) => box.append(evalResultRow(r)));
  showEvalPage('results');
}

// 她改的程序（self_repair.py）：要他点头的（测试过了、等“同意”）摆在上面；正在修 / 排队的一行说明；
// 以前的（换上了 / 不要了 / 撤回了）收进“以前的”。测试记录保留服务端返回的末尾，不推断测试结果。
let repairPending = false, repairUncertain = false, repairChecking = false, repairChecked = false, repairRevision = 0, repairDiffLoading = 0;
const repairPages = {current: 0, old: 0}, REPAIR_PAGE_SIZE = 3;
function showRepairPage(kind) {
  const list = $(kind === 'current' ? '#repair-list' : '#repair-old');
  const nav = $(`#repair-${kind}-pages`), rows = [...list.querySelectorAll(':scope > .repair-item')];
  repairPages[kind] = Math.min(repairPages[kind], Math.max(0, Math.ceil(rows.length / REPAIR_PAGE_SIZE) - 1));
  const start = repairPages[kind] * REPAIR_PAGE_SIZE, end = Math.min(start + REPAIR_PAGE_SIZE, rows.length);
  rows.forEach((row, i) => { row.hidden = i < start || i >= end; });
  nav.hidden = rows.length <= REPAIR_PAGE_SIZE;
  nav.querySelector('[role=status]').textContent = rows.length ? `${start + 1}–${end} / ${rows.length}` : '';
  nav.querySelector('[data-page=previous]').setAttribute('aria-disabled', String(start === 0));
  nav.querySelector('[data-page=next]').setAttribute('aria-disabled', String(end >= rows.length));
}
for (const kind of ['current', 'old']) $(`#repair-${kind}-pages`).addEventListener('click', (event) => {
  const button = event.target.closest('button[data-page]');
  if (!button || button.getAttribute('aria-disabled') === 'true') return;
  repairPages[kind] += button.dataset.page === 'next' ? 1 : -1;
  showRepairPage(kind);
});
function repairControls() {
  document.querySelectorAll(".repair-action").forEach((b) => { b.disabled = repairPending || repairUncertain || repairChecking; });
  $("#repair-check").hidden = !repairUncertain; $("#repair-check").disabled = repairPending || repairChecking;
  $("#repair-reviewed").hidden = !repairUncertain; $("#repair-reviewed").disabled = !repairChecked || repairPending || repairChecking;
  if (repairUncertain) $("#repair-card").hidden = false;
}
async function loadRepairs(recover = false) {
  if (repairPending || repairChecking || (repairUncertain && !recover) || (repairDiffLoading && !recover)) return;
  const revision = ++repairRevision;
  if (recover) { repairChecking = true; repairChecked = false; repairControls(); }
  let r;
  try {
    r = await api("/api/self_repair", undefined, undefined, 15000);
    if (revision !== repairRevision || repairPending || (repairDiffLoading && !recover)) return;
    if (!r || !Array.isArray(r.items)) throw new Error("修复状态不完整");
    if (recover) { repairChecked = true; $("#repair-action-status").textContent = "已读取当前记录，请核对项目文件、Git 状态和修复记录；之前请求可能仍在处理。"; }
  } catch (_) {
    if (recover) { $("#repair-action-status").textContent = "读取失败，结果仍未确认；请检查项目文件和 Git 状态后重试。"; }
    return;
  } finally { if (recover) repairChecking = false; repairControls(); }
  const openDiffs = new Map([...document.querySelectorAll("#repair-card .repair-item")].filter((card) => !card.querySelector(".repair-diff").hidden).map((card) => [card.dataset.repairKey, card.querySelector(".repair-diff").textContent]));
  const openTests = new Set([...document.querySelectorAll('#repair-card .repair-item')].filter(card => card.querySelector('.repair-tests')?.open).map(card => card.dataset.repairKey));
  const focused = document.activeElement?.closest(".repair-item"), focusKey = focused?.dataset.repairKey, focusLabel = focused ? document.activeElement.textContent : "";
  const focusTest = focused && document.activeElement.matches('.repair-tests summary, .repair-test-output') ? (document.activeElement.matches('summary') ? '.repair-tests summary' : '.repair-test-output') : null;
  const items = r.items;
  const waiting = items.filter((x) => x.status === "proposed");
  const queued = items.filter((x) => ["queued", "working"].includes(x.status));
  const old = items.filter((x) => !["proposed", "queued", "working"].includes(x.status));
  // 什么都没有、也没在修：整张卡不摆（12-04 只摆有内容的东西）
  $("#repair-card").hidden = !repairUncertain && !items.length && !r.running && !r.unavailable;
  $("#repair-count").hidden = !waiting.length;
  $("#repair-count").textContent = waiting.length ? `最近记录中 ${waiting.length} 个待确认` : "";
  $("#repair-hint").hidden = !waiting.length;
  $("#repair-state").textContent = r.unavailable ? "自动修复不可用：" + r.unavailable
    : r.running ? "正在修复：" + (r.progress || "…")
    : queued.length ? `最近记录中 ${queued.length} 个问题在排队或处理中` : (!waiting.length ? "最近记录中没有待确认的改动。" : "");
  const row = (x) => {
    const gone = ["discarded", "undone", "failed"].includes(x.status);
    const card = el("div", "memory repair-item" + (gone ? " negated" : ""));
    card.dataset.repairKey = JSON.stringify([x.id, x.updated, x.status]);
    const body = el("div", "m-body");
    body.append(el("div", "m-content", x.problem));
    if (x.answer) body.append(el("div", "hint", x.answer));
    if (x.error && x.status !== "proposed") body.append(el("div", "hint", (x.status === "queued" ? "上次没修完：" : "") + x.error));
    const meta = el("div", "m-meta");
    meta.append(el("span", "", memDate(x.t)), el("span", "", x.source === "him" ? "用户反馈" : "自动检测"));
    if (x.status !== "proposed") meta.append(el("span", "badge " + (["applied", "merged"].includes(x.status) ? "ok" : gone ? "neg" : ""), x.status_text));
    if (x.files && x.files.length) meta.append(el("span", "", `涉及 ${x.files.length} 个文件`));
    body.append(meta);
    if (x.tests) {
      const tests = el("details", "repair-tests"); tests.open = openTests.has(card.dataset.repairKey);
      tests.append(el("summary", "hint", "查看测试记录末尾"));
      const output = el("pre", "repair-test-output", x.tests); output.tabIndex = 0;
      output.setAttribute("role", "region"); output.setAttribute("aria-label", "测试记录末尾，可滚动");
      tests.append(output); body.append(tests);
    }
    const diff = el("pre", "repair-diff");
    diff.hidden = !openDiffs.has(card.dataset.repairKey);
    if (!diff.hidden) diff.textContent = openDiffs.get(card.dataset.repairKey);
    diff.tabIndex = 0; diff.setAttribute("role", "region"); diff.setAttribute("aria-label", "程序改动内容，可横向滚动");
    body.append(diff);
    card.append(body);
    const acts = el("div", "task-acts");
    const act = (label, cls, path, ok) => {
      const b = el("button", cls + " repair-action", label); b.type = "button";
      b.addEventListener("click", () => repairAction(path, x.id, ok));
      acts.append(b);
    };
    if (x.files && x.files.length) {
      const see = el("button", "ghost small", "看改动");
      see.type = "button"; see.textContent = diff.hidden ? "看改动" : "收起改动"; see.setAttribute("aria-expanded", String(!diff.hidden));
      see.addEventListener("click", async () => {
        if (!diff.hidden) { diff.hidden = true; see.textContent = "看改动"; see.setAttribute("aria-expanded", "false"); return; }
        see.disabled = true; repairDiffLoading++;
        try {
          diff.textContent = (await api("/api/self_repair/" + encodeURIComponent(x.id))).patch || "（没有）";
          diff.hidden = false; see.textContent = "收起改动"; see.setAttribute("aria-expanded", "true");
        } catch (e) { toast(e.message, true); }
        finally { repairDiffLoading--; see.disabled = false; }
      });
      acts.append(see);
    }
    if (x.status === "proposed") {
      act("同意", "primary small", "/api/self_repair/apply", "改进了，重启后生效");
      act("不要", "ghost small", "/api/self_repair/discard", "扔掉了");
    } else if (x.status === "queued") act("不用修了", "ghost small", "/api/self_repair/discard", "不修了");
    else if (x.status === "applied") act("撤回", "ghost small", "/api/self_repair/undo", "撤回了，重启后生效");
    if (acts.children.length) card.append(acts);
    return card;
  };
  const box = $("#repair-list");
  box.innerHTML = "";
  waiting.concat(queued).forEach((x) => box.append(row(x)));
  const ob = $("#repair-old");
  ob.innerHTML = "";
  $("#repair-old-box").hidden = !old.length;
  $("#repair-old-count").textContent = old.length ? `${old.length} 个` : "";
  old.forEach((x) => ob.append(row(x)));
  showRepairPage('current'); showRepairPage('old');
  repairControls();
  if (focusKey) {
    const card = [...document.querySelectorAll("#repair-card .repair-item")].find((node) => node.dataset.repairKey === focusKey);
    if (focusTest) card?.querySelector(focusTest)?.focus({preventScroll: true});
    else [...(card?.querySelectorAll("button") || [])].find((b) => b.textContent === focusLabel && !b.disabled)?.focus();
  }
}
$("#repair-check").addEventListener("click", () => loadRepairs(true));
$("#repair-reviewed").addEventListener("click", () => {
  if (!repairUncertain || !repairChecked || repairPending || repairChecking) return;
  repairUncertain = false; repairChecked = false; repairControls();
  $("#repair-action-status").textContent = "请核对项目文件和 Git 状态后再操作；之前的请求仍可能稍后完成。";
});
async function repairAction(path, id, ok) {
  if (repairPending || repairUncertain || repairChecking) return;
  repairPending = true; repairRevision++; repairControls(); $("#repair-action-status").textContent = "正在处理程序改动…";
  try {
    const res = await api(path, {id}, undefined, 30000);
    if (!res || res.ok !== true || !res.item || res.item.id !== id) throw new Error("返回状态不完整");
    $("#repair-action-status").textContent = ok; toast(ok);
    if (res.restart) { staleDismissed = false; checkStale(); }
  } catch (_) {
    repairUncertain = true; repairChecked = false;
    $("#repair-action-status").textContent = "操作结果未确认，可能已修改程序或 Git 状态。请先检查项目文件、Git 和修复记录；之前请求可能仍在处理。";
    toast("程序改动结果未确认，请先核对。", true);
  } finally { repairPending = false; repairControls(); if (!repairUncertain) loadRepairs(); }
}

// 每日体检（checkup.py）：有问题的排前面；每项一句话说明查的是什么（点开看）
function renderHealth(r) {
  const list = $("#health-list");
  if (!list || !r || !Array.isArray(r.items)) return;
  const open = new Set([...list.querySelectorAll("details[open]")].map((row) => row.dataset.healthKey));
  const focus = document.activeElement?.closest(".health-row")?.dataset.healthKey;
  $("#health-overall").textContent = r.label + (r.counts && (r.counts.bad || r.counts.warn)
    ? `：${r.counts.bad ? r.counts.bad + " 项出问题" : ""}${r.counts.bad && r.counts.warn ? "，" : ""}${r.counts.warn ? r.counts.warn + " 项要注意" : ""}` : "");
  $("#health-overall").className = "health-" + r.overall;
  $("#health-when").textContent = `${fmtTime(r.at)} 查的，最近一天 ${r.tasks} 件事`;
  list.innerHTML = "";
  const order = { bad: 0, warn: 1, ok: 2, idle: 3 };
  for (const it of [...r.items].sort((x, y) => order[x.status] - order[y.status])) {
    const row = el("details", "health-row health-" + it.status); row.dataset.healthKey = String(it.key); row.open = open.has(row.dataset.healthKey);
    const sum = el("summary");
    sum.append(el("span", "health-dot"), el("span", "health-title", it.title), el("span", "health-value", it.value),
      el("span", "badge" + (it.status === "bad" ? " err" : it.status === "warn" ? " warn" : ""), it.label));
    row.append(sum);
    if (it.detail) row.append(el("div", "hint", it.detail));
    row.append(el("div", "hint", "查什么：" + it.why));
    list.append(row);
  }
  if (focus) [...list.querySelectorAll(".health-row")].find((row) => row.dataset.healthKey === focus)?.querySelector("summary")?.focus();
}
let healthKnown = false, healthPending = false, healthUncertain = false, healthChecking = false, healthChecked = false, healthRevision = 0;
function healthControls() {
  $("#health-run").disabled = !healthKnown || healthPending || healthUncertain || healthChecking;
  $("#health-check").hidden = !healthUncertain; $("#health-check").disabled = healthPending || healthChecking;
  $("#health-reviewed").hidden = !healthUncertain; $("#health-reviewed").disabled = !healthChecked || healthPending || healthChecking;
}
function healthValid(r) { return r && Array.isArray(r.items) && typeof r.at === "number"; }
async function loadHealth(recover = false) {
  if (healthPending || healthChecking || (healthUncertain && !recover)) return;
  const revision = ++healthRevision;
  if (recover) { healthChecking = true; healthChecked = false; healthControls(); }
  try {
    const r = await api("/api/checkup", undefined, undefined, 15000);
    if (revision !== healthRevision || healthPending) return;
    if (!healthValid(r)) throw new Error("体检结果不完整");
    healthKnown = true; renderHealth(r);
    $("#health-read-feedback").hidden = true; $("#health-read-status").textContent = "";
    if (recover) { healthChecked = true; $("#health-action-status").textContent = "已读取最新体检。请核对时间和内容；之前的检查可能稍后完成。"; }
  } catch (_) {
    if (revision === healthRevision) {
      if (!healthKnown || recover) { healthUncertain = true; $("#health-action-status").textContent = "读取体检失败，状态未确认，请重新读取。"; }
      else { $("#health-read-feedback").hidden = false; $("#health-read-status").textContent = "刷新失败，下方为上次读取的体检结果。"; }
    }
  } finally { if (recover) healthChecking = false; healthControls(); }
}
$("#health-read-retry").addEventListener("click", () => loadHealth());
$("#health-check").addEventListener("click", () => loadHealth(true));
$("#health-reviewed").addEventListener("click", () => {
  if (!healthUncertain || !healthChecked || healthPending || healthChecking) return;
  healthUncertain = false; healthChecked = false; healthControls();
  $("#health-action-status").textContent = "请核对时间后再查；之前的检查仍可能稍后完成。";
});
$("#health-run").addEventListener("click", async () => {
  if (!healthKnown || healthPending || healthUncertain || healthChecking) return;
  healthPending = true; healthRevision++; healthControls(); $("#health-action-status").textContent = "正在体检…";
  try {
    const r = await api("/api/checkup/run", {}, undefined, 30000);
    if (!healthValid(r)) throw new Error("体检结果不完整");
    renderHealth(r); $("#health-read-feedback").hidden = true; $("#health-read-status").textContent = "";
    $("#health-action-status").textContent = "体检完成。"; toast("查完了");
  } catch (_) {
    healthUncertain = true; healthChecked = false; $("#health-action-status").textContent = "体检结果未确认，请先读取并核对；之前的检查可能仍在处理。";
  } finally { healthPending = false; healthControls(); }
});

async function loadEvals(recover = false) {
  if (evalActionPending || evalActionChecking || (evalActionUncertain && !recover)) return;
  const revision = ++evalActionRevision, learnRevision = learnUndoRevision;
  if (recover) { evalActionChecking = true; evalActionChecked = false; evalActionControls(); }
  let r;
  try {
    r = await api("/api/evals", undefined, undefined, 15000);
    if (revision !== evalActionRevision || evalActionPending) return;
    if (!r || !r.suite || !Array.isArray(r.reports) || !r.status || typeof r.status.running !== "boolean" || (r.status.running && !r.status.run_id)) throw new Error("评估状态不完整");
    evalActionState = r.status;
    evalReadStale = false; $("#eval-read-feedback").hidden = true; learnUndoControls();
    if (recover) { evalActionChecked = true; $("#eval-action-status").textContent = "已读取当前状态，请核对进度和历史报告；先前请求可能仍在处理。"; }
  } catch (e) {
    if (revision === evalActionRevision && !evalActionPending) {
      if (!evalActionState || recover) { evalActionUncertain = true; $("#eval-action-status").textContent = "读取失败，评估状态仍未确认，请重试。"; }
      else { evalReadStale = true; $("#eval-read-feedback").hidden = false; clearTimeout(evalTimer); clearTimeout(evolveTimer); learnUndoControls(); }
    }
    return;
  } finally { if (recover) evalActionChecking = false; evalActionControls(); }
  $("#eval-count").textContent = r.suite.count ? `（${r.suite.count} 个任务）` : "";
  if (learnRevision === learnUndoRevision) renderEvolve(r.evolve);
  const suiteError = $("#eval-suite-error");
  suiteError.hidden = !r.suite.error; suiteError.textContent = r.suite.error || "";
  renderEvalStatus(r.status);
  const hist = $("#eval-history");
  hist.innerHTML = "";
  $("#eval-history-box").hidden = !r.reports.length;
  for (const rep of r.reports) {
    const s = rep.summary || {};
    const row = el("div", "memory");
    const body = el("div", "m-body");
    body.append(el("div", "m-content", (rep.suite === "memory" ? (rep.crowd ? "大量记忆测试 · " : rep.auto ? "记忆考试（自己考的）· " : "记忆考试 · ") : rep.suite === "own" ? "经验练习题 · " : rep.suite === "talk" ? "对话问题复查 · " : rep.suite === "browser" ? "浏览器操作测试 · " : "")
      + `通过 ${s.passed}/${s.valid ?? s.total}（${Math.round((s.rate || 0) * 100)}%）· ${rep.model}`
      + (rep.suite === "memory" && rep.keeper_model && rep.keeper_model !== rep.model ? `（整理：${rep.keeper_model}）` : "")
      + (s.model_errors ? ` · ${s.model_errors} 个模型调用出错` : "")));
    const meta = el("div", "m-meta");
    meta.append(el("span", "", fmtTime(rep.started)), el("span", "", `模型调用 ${s.model_calls} 次`), el("span", "", `${s.seconds} 秒`),
      el("span", "", `版本 ${rep.runtime}`));
    if (rep.suite_version && rep.suite !== "own") meta.append(el("span", "", `题目第 ${rep.suite_version} 版`));   // 题目改过：分数和以前的不直接可比
    if (rep.purpose) meta.append(el("span", "badge", rep.purpose === "improve-before" ? "自我改进·改进前" : "自我改进·改进后"));
    if (rep.planning === false) meta.append(el("span", "badge warn", "关掉计划（对比用）"));
    if (rep.self_check === false) meta.append(el("span", "badge warn", "关掉回答前自查（对比用）"));
    if (rep.crowd) meta.append(el("span", "", `混进 ${rep.crowd} 条琐事 · 常记着 ${rep.core_count || 0} 条`
      + (rep.noise_core ? `（${rep.noise_core} 条琐事被当成了常记着）` : "")));
    if (!rep.complete) meta.append(el("span", "badge warn", rep.aborted ? "中途停止" : "没做完"));
    body.append(meta);
    row.append(body);
    hist.append(row);
  }
  showEvalPage('history');
  evalActionControls();
  clearTimeout(evalTimer);
  if (r.status && r.status.running && !evalActionUncertain) evalTimer = setTimeout(() => loadEvals(), 1500);
}

async function evalAction(stop, body = {}) {
  const st = evalActionState;
  if (evalReadStale || !st || evalActionPending || evalActionUncertain || evalActionChecking || (stop ? !st.running || !st.run_id : st.running)) return;
  if (!stop && !state.configured) { hintToast("请先选择模型"); showView("settings", "model"); return; }
  evalActionPending = stop ? "stop" : "start"; evalActionRevision++; clearTimeout(evalTimer); evalActionControls();
  $("#eval-action-status").textContent = stop ? "正在请求停止…" : "正在请求开始评估…";
  try {
    const r = await api(stop ? "/api/evals/stop" : "/api/evals/run", stop ? {expected_run_id: st.run_id} : body, undefined, 15000);
    if (!r || r.ok !== true || (!stop && (typeof r.run_id !== "string" || !r.run_id))) throw new Error("返回状态不完整");
    evalActionState = null; $("#eval-action-status").textContent = stop ? "已请求停止，正在读取状态。" : "已请求评估，正在读取状态。";
  } catch (e) {
    if (e.status >= 400 && e.status < 500 && e.status !== 408 && e.status !== 409) {
      $("#eval-action-status").textContent = e.message; evalActionState = null;
    } else {
      evalActionUncertain = true; evalActionChecked = false;
      $("#eval-action-status").textContent = "评估请求结果未确认，请先读取并核对状态；之前的请求可能仍在处理。";
    }
  } finally { evalActionPending = ""; evalActionControls(); if (!evalActionUncertain) loadEvals(); }
}
$("#eval-read-retry").addEventListener("click", () => loadEvals());
$("#eval-action-check").addEventListener("click", () => loadEvals(true));
$("#eval-action-reviewed").addEventListener("click", () => {
  if (!evalActionUncertain || !evalActionChecked || evalActionPending || evalActionChecking) return;
  evalActionUncertain = false; evalActionChecked = false; evalActionControls();
  $("#eval-action-status").textContent = "请核对后再操作；之前的请求仍可能稍后完成。";
  if (evalActionState?.running) { clearTimeout(evalTimer); evalTimer = setTimeout(() => loadEvals(), 1500); }
});
$("#eval-run").addEventListener("click", () => evalAction(false, {planning: !$("#eval-noplan").checked}));
// 她平时做得怎么样（evolve.py）：真实成绩 + 她自己出的题
let trialUndoPending = false, trialUndoUncertain = false;
let learnUndoPending = false, learnUndoUncertain = false, learnUndoChecking = false, learnUndoChecked = false, learnUndoRevision = 0;
function learnUndoControls() {
  const blocked = evalReadStale || learnUndoPending || learnUndoUncertain || learnUndoChecking || trialUndoPending || trialUndoUncertain;
  document.querySelectorAll(".learn-undo-action").forEach((b) => { b.disabled = blocked; });
  document.querySelectorAll(".trial-undo-action").forEach((b) => { b.disabled = blocked; });
  $("#learn-undo-check").hidden = !learnUndoUncertain; $("#learn-undo-check").disabled = learnUndoPending || learnUndoChecking;
  $("#learn-undo-reviewed").hidden = !learnUndoUncertain; $("#learn-undo-reviewed").disabled = !learnUndoChecked || learnUndoPending || learnUndoChecking;
  if (learnUndoUncertain) $("#evolve-learned-box").hidden = false;
}
const MODEL_TRIAL_PAGE_SIZE = 3;
let modelTrialPage = 0, modelTrialRecords = [];
$("#model-trial-pages").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-page]");
  if (!button || button.getAttribute("aria-disabled") === "true") return;
  modelTrialPage += button.dataset.page === "next" ? 1 : -1;
  renderModelTrials(modelTrialRecords);
});
function renderModelTrials(records) {
  modelTrialRecords = records;
  const box = $("#model-trial-list"), nav = $("#model-trial-pages"), trials = [...records].reverse();
  $("#model-trial-card").hidden = !trials.length;
  $("#model-trial-count").textContent = trials.length ? `最近 ${trials.length} 条` : "";
  modelTrialPage = Math.min(modelTrialPage, Math.max(0, Math.ceil(trials.length / MODEL_TRIAL_PAGE_SIZE) - 1));
  const start = modelTrialPage * MODEL_TRIAL_PAGE_SIZE, end = Math.min(start + MODEL_TRIAL_PAGE_SIZE, trials.length);
  nav.hidden = trials.length <= MODEL_TRIAL_PAGE_SIZE;
  nav.querySelector('[role="status"]').textContent = trials.length ? `${start + 1}–${end} / ${trials.length}` : "";
  nav.querySelector('[data-page="previous"]').setAttribute("aria-disabled", String(start === 0));
  nav.querySelector('[data-page="next"]').setAttribute("aria-disabled", String(end >= trials.length));
  box.replaceChildren();
  for (const tr of trials.slice(start, end)) {
    const ab = tr.ab;
    const head = `${memDate(tr.at)} · ${ab ? "同题 A/B" : "新模型试用"}：${tr.model} `
      + (ab ? `和现任 ${ab.incumbent} 各跑 ${tr.n} 道同题（只按程序判分）：它对 ${ab.cand} 道、现任对 ${ab.inc} 道`
        : `试了 ${tr.n} 道旧题（现在模型都做对过），通过 ${tr.passed} 道`);
    const tail = tr.switch_error ? `——${tr.switch_error}` : tr.switch_pending ? "——切换结果尚未确认，请检查实际模型" : tr.switched ? "——已保存切换，可能要等当前回答结束后生效" : tr.worse ? "——比现在差，配置没动" : "——不比现在差；换不换你定";
    const row = el("div", "memory"), body = el("div", "m-body");
    body.append(el("div", "hint", head + tail)); row.append(body); box.append(row);
  }
}
function renderEvolve(ev) {
  if (!ev || trialUndoPending || trialUndoUncertain || learnUndoPending || learnUndoUncertain || learnUndoChecking) return;
  const w = ev.week, score = $("#evolve-score");
  score.innerHTML = "";
  // 一句话结果；细的（没做完几件、出错几件、复盘）收成一行小字
  if (!w || !w.total) {
    score.append(el("div", "hint", "最近 7 天暂无记录。"));
  } else {
    const c = w.counts;
    const big = el("div", "evolve-big");
    big.append(el("b", "", w.rate == null ? "—" : `${Math.round(w.rate * 100)}%`),
      el("span", "", w.valid ? `计入 ${w.valid} 项，通过 ${c.ok} 项` : "暂无可计分记录"));
    score.append(big);
    const m = ev.month;
    const bits = [c.corrected ? `用户纠正 ${c.corrected} 项` : "", c.unfinished ? `未完成 ${c.unfinished} 项` : "",
      w.doubt ? `检查存疑 ${w.doubt} 项` : "", c.unverified ? `未核实 ${c.unverified} 项，不计分` : "",
      c.failed ? `失败 ${c.failed} 项` : "", c.stopped ? `手动停止 ${c.stopped} 项` : "",
      w.ai_tells ? `疑似套话 ${w.ai_tells} 次` : "",
      m && m.valid > w.valid && m.rate != null ? `近 30 天通过率 ${Math.round(m.rate * 100)}%` : ""].filter(Boolean);
    if (bits.length) score.append(el("div", "hint", bits.join(" · ")));
    if (c.model_error) score.append(el("div", "hint", `模型调用失败 ${c.model_error} 次，未计入通过率`));
  }
  // 按模型看成绩 + 有依据的推荐（进化④：只提醒，换不换他定）
  const bm = ev.by_model;
  if (bm && (bm.real || []).length) {
    const line = bm.real.slice(0, 4)
      .map(r => `${r.model || "（没记下）"} ${Math.round((r.rate || 0) * 100)}% · ${r.n} 次`).join("；");
    score.append(el("div", "hint", `按模型（最近 30 天）：${line}`));
    const sm = (bm.study || []).filter(r => r.model && r.n);
    if (sm.length) {
      score.append(el("div", "hint", "经验练习题：" + sm.slice(0, 3)
        .map(r => `${r.model} 练过 ${r.n} 道、直接做对 ${r.passed} 道`).join("；")));
    }
  }
  for (const tip of (ev.model_tips || [])) score.append(el("div", "hint", "💡 " + tip));
  // 历史试用单独分页，未确认的切换仍在周概览中提示。
  const trials = ev.trials || [];
  const pendingSwitches = trials.filter(tr => tr.switch_pending).length;
  if (pendingSwitches) score.append(el("div", "hint err", `${pendingSwitches} 条模型切换结果尚未确认，请检查实际模型和试用记录。`));
  renderModelTrials(trials);
  if (ev.trial_undo) {
    const row = el("div", "hint", `↩️ 刚自动换过模型：${ev.trial_undo.model}（${memDate(ev.trial_undo.at)}）`);
    const undo = el("button", "ghost small", "撤回这次换模型");
    undo.type = "button"; undo.classList.add("trial-undo-action");
    const status = el("span", "hint", ""); status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
    const review = el("button", "ghost small", "已检查，允许再次操作"); review.type = "button"; review.hidden = true;
    review.onclick = () => {
      if (trialUndoPending) return;
      trialUndoUncertain = false; review.hidden = true; undo.disabled = false; learnUndoControls();
      status.textContent = "请根据实际模型和撤回记录决定是否再操作。"; undo.focus();
    };
    undo.onclick = async () => {
      if (evalReadStale || trialUndoPending || trialUndoUncertain || learnUndoPending || learnUndoUncertain || learnUndoChecking) return;
      trialUndoPending = true; undo.disabled = true; learnUndoControls(); status.textContent = "正在撤回…";
      try {
        const r = await api("/api/evolve/undo", { id: "trial-switch" }, undefined, 15000);
        const result = r && r.switch;
        if (result && result.uncertain) {
          trialUndoUncertain = true; status.textContent = result.message || "撤回结果未确认，请先检查当前模型。";
        } else if (result && result.conflict) {
          status.textContent = result.message || "模型设置已变化，未撤回。";
        } else if (result && "restored" in result) {
          toast(result.applied === false ? `已保存恢复成 ${result.restored || "原来的设置"}，将在当前回答结束后生效` : `已恢复成 ${result.restored || "原来的设置"}`); trialUndoPending = false; await loadEvals();
        } else {
          status.textContent = "没有可撤回的记录。"; trialUndoPending = false; await loadEvals();
        }
      } catch (_) {
        trialUndoUncertain = true; status.textContent = "撤回结果未确认，请检查当前模型；之前的请求可能稍后生效。";
      } finally {
        trialUndoPending = false; undo.disabled = trialUndoUncertain; review.hidden = !trialUndoUncertain; learnUndoControls();
      }
    };
    row.append(undo, review, status);
    score.append(row);
  }
  if ((ev.trial_pending || []).length) {
    score.append(el("div", "hint", `等待空闲时测试：${ev.trial_pending.join("、")}`));
  }
  const stt = ev.status || {};
  evalOwnAvailable = !!ev.count; evalActionControls();
  $("#evolve-actions").hidden = !ev.count;
  $("#evolve-cases-box").hidden = !ev.count && !stt.pending;
  const passed = (ev.cases || []).filter((c) => c.runs && c.last_passed).length;
  $("#evolve-count").textContent = (ev.count ? `${ev.count} 道 · 最近一次过了 ${passed} 道` : "")
    + (stt.running ? " · 练习中" : stt.to_study ? ` · ${stt.to_study} 道待练习` : "");
  const rv = stt.review;
  if (rv && (rv.self_made || (rv.regressed && rv.regressed.length))) {
    const bits = [rv.self_made ? `自己发现 ${rv.self_made} 处说得不好` : "",
      rv.regressed && rv.regressed.length ? `${rv.regressed.length} 道退步了，会重新练` : ""].filter(Boolean);
    score.append(el("div", "hint", `${memDate(rv.at)}复盘：` + bits.join("，")));
  }
  const prog = $("#evolve-progress");
  const progText = stt.progress || (stt.study_error ? "上次练习停下了：" + stt.study_error : "");
  prog.hidden = !progText;
  prog.textContent = progText;
  renderLearned(ev.changes || []);
  if (stt.running) { clearTimeout(evolveTimer); evolveTimer = setTimeout(loadEvals, 2000); }
  renderEvolveCases(ev, stt);
}
const EVOLVE_CASE_PAGE = 5;
let evolveCasesPage = 0;
function renderEvolveCases(ev, stt) {
  const box = $("#evolve-cases");
  const focus = document.activeElement?.closest("#evolve-cases [data-case-page]")?.dataset.casePage;
  box.innerHTML = "";
  if (!ev.count) {
    evolveCasesPage = 0;
    box.append(el("div", "hint", "还没有练习题。" + (stt.pending ? `（有 ${stt.pending} 次正在出题）` : "")));
    return;
  }
  // 没过的在上（要练的），过了的在下。
  const cases = [...ev.cases].sort((a, b) => (a.runs && a.last_passed ? 1 : 0) - (b.runs && b.last_passed ? 1 : 0));
  evolveCasesPage = Math.min(evolveCasesPage, Math.max(0, Math.ceil(cases.length / EVOLVE_CASE_PAGE) - 1));
  const start = evolveCasesPage * EVOLVE_CASE_PAGE, end = Math.min(start + EVOLVE_CASE_PAGE, cases.length);
  if (cases.length > EVOLVE_CASE_PAGE) {
    const nav = el("nav", "mem-pages"); nav.setAttribute("aria-label", "经验练习题翻页");
    const pageButton = (direction, text, unavailable, change) => {
      const b = el("button", "ghost small", text); b.type = "button"; b.dataset.casePage = direction;
      b.setAttribute("aria-disabled", String(unavailable));
      b.addEventListener("click", () => {
        if (b.getAttribute("aria-disabled") === "true") return;
        evolveCasesPage += change; renderEvolveCases(ev, stt);
        box.querySelector(`[data-case-page="${direction}"]`)?.focus({ preventScroll: true });
      });
      return b;
    };
    const position = el("span", "hint", `${start + 1}–${end} / ${cases.length}`);
    position.setAttribute("role", "status"); position.setAttribute("aria-live", "polite");
    nav.append(pageButton("previous", "上一页", start === 0, -1), position,
      pageButton("next", "下一页", end >= cases.length, 1));
    box.append(nav);
  }
  for (const c of cases.slice(start, end)) {
    const row = el("div", "memory");
    const body = el("div", "m-body");
    const title = el("div", "m-content", c.title);
    body.append(title);
    if (c.problem) body.append(el("div", "hint evolve-reason", (c.source === "self" ? "她回看时发现：" : "那次的问题：") + c.problem));
    const meta = el("div", "m-meta");
    if (!c.runs) meta.append(el("span", "", "还没考过"));
    else meta.append(el("span", "badge " + (c.last_passed ? "ok" : "neg"), c.last_passed ? "过了" : "没过"),
      el("span", "", `考过 ${c.runs} 次`));
    if (c.study && STUDY_TEXT[c.study.result]) meta.append(el("span", "", STUDY_TEXT[c.study.result]));
    meta.append(el("span", "", memDate(c.created)));
    body.append(meta);
    if (c.study && c.study.result === "not_learned" && c.study.note) body.append(el("div", "hint", "没练会：" + c.study.note));
    row.append(body);
    box.append(row);
  }
  if (focus) box.querySelector(`[data-case-page="${focus}"]`)?.focus({ preventScroll: true });
}
const STUDY_TEXT = { learned: "练过，学会了", already: "练过，已经会了", not_learned: "练过，还没学会", error: "练习时出错了" };
let evolveTimer = null;
const LEARNED_SHOWN = 5;
let learnedPage = 0, learnedChanges = [];
$("#evolve-learned-pages").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-page]");
  if (!button || button.getAttribute("aria-disabled") === "true") return;
  learnedPage += button.dataset.page === "next" ? 1 : -1;
  renderLearned(learnedChanges);
});
function renderLearned(changes) {
  learnedChanges = changes;
  const focused = document.activeElement?.closest(".learned-row")?.dataset.changeId;
  const box = $("#evolve-learned"), oldBox = $("#evolve-learned-old"), nav = $("#evolve-learned-pages");
  box.innerHTML = ""; oldBox.innerHTML = "";
  $("#evolve-learned-box").hidden = !changes.length && !learnUndoUncertain;
  if (!changes.length) { learnedPage = 0; nav.hidden = true; $("#evolve-learned-more").hidden = true; return; }
  // 还在用的、最近的几条摆出来；更早的和已经撤回 / 改掉的收进“更早的”
  const byTime = [...changes].sort((a, b) => (b.at || 0) - (a.at || 0));
  const live = byTime.filter((c) => !c.undone && !c.retired);
  const top = live.slice(0, LEARNED_SHOWN);
  const rest = byTime.filter((c) => !top.includes(c));
  $("#evolve-learned-more").hidden = !rest.length;
  $("#evolve-learned-more-count").textContent = rest.length ? `${rest.length} 条` : "";
  learnedPage = Math.min(learnedPage, Math.max(0, Math.ceil(rest.length / LEARNED_SHOWN) - 1));
  const start = learnedPage * LEARNED_SHOWN, end = Math.min(start + LEARNED_SHOWN, rest.length);
  nav.hidden = rest.length <= LEARNED_SHOWN;
  nav.querySelector('[role="status"]').textContent = rest.length ? `${start + 1}–${end} / ${rest.length}` : "";
  nav.querySelector('[data-page="previous"]').setAttribute("aria-disabled", String(start === 0));
  nav.querySelector('[data-page="next"]').setAttribute("aria-disabled", String(end >= rest.length));
  for (const c of top.concat(rest.slice(start, end))) {
    const target = top.includes(c) ? box : oldBox;
    const gone = c.undone || c.retired;
    const row = el("div", "memory learned-row" + (gone ? " negated" : "")); row.dataset.changeId = c.id;
    const body = el("div", "m-body");
    if (c.kind === "retire") body.append(el("div", "m-content", "改掉了：" + c.dropped.join("；")));
    else if (c.kind === "skill") body.append(el("div", "m-content", `写了一个技能 ${c.skill}：${c.content}`));
    else body.append(el("div", "m-content", c.content));
    if (c.kind === "revise" && c.dropped.length) body.append(el("div", "hint", "换掉了以前学的：" + c.dropped.join("；")));
    if (c.why) body.append(el("div", "hint evolve-reason", (c.kind === "retire" ? "为什么：" : "那次错在：") + c.why));
    const meta = el("div", "m-meta");
    meta.append(el("span", "", memDate(c.at)));
    if (c.case_title) meta.append(el("span", "", `从“${c.case_title}”${c.kind === "retire" ? "发现的" : "学的"}`));
    const activity = c.kind === "skill" ? "调用" : "入选";
    if (c.last_used) meta.append(el("span", "", `最近 30 天${activity} ${c.uses} 次` + (c.corrected ? `，其中 ${c.corrected} 轮有纠正` : "")
      + `，上次${activity}：${memDate(c.last_used)}`));
    else if (c.kind !== "retire") meta.append(el("span", "", `暂无${activity}记录`));
    if (c.undone) meta.append(el("span", "badge neg", "你撤回了"));
    else if (c.retired) meta.append(el("span", "badge neg", c.kind === "skill" ? "已停用" : "已失效"));
    body.append(meta);
    row.append(body);
    if (!gone) {
      const undo = el("button", "ghost small learn-undo-action", "撤回"); undo.type = "button";
      undo.title = "撤回这条学习记录";
      undo.addEventListener("click", () => learnUndo(c.id));
      row.append(undo);
    }
    target.append(row);
  }
  learnUndoControls();
  if (focused) [...document.querySelectorAll(".learned-row")].find((row) => row.dataset.changeId === focused)?.querySelector("button:not(:disabled)")?.focus();
}
async function readLearned(expectId = null) {
  if (learnUndoChecking || (learnUndoPending && !expectId)) return;
  const revision = ++learnUndoRevision; learnUndoChecking = true; learnUndoChecked = false; learnUndoControls();
  try {
    const r = await api("/api/evolve", undefined, undefined, 15000);
    if (revision !== learnUndoRevision || !r || !Array.isArray(r.changes)) throw new Error("学习记录不完整");
    renderLearned(r.changes);
    if (expectId && r.changes.some((c) => c.id === expectId && c.undone)) {
      learnUndoUncertain = false; $("#learn-undo-status").textContent = "已撤回并读取学习记录。";
    } else {
      learnUndoUncertain = true; learnUndoChecked = true;
      $("#learn-undo-status").textContent = "已读取最近的学习记录。请同时核对记忆、技能状态；记录只显示最近 20 条，之前请求仍可能稍后生效。";
    }
  } catch (_) {
    learnUndoUncertain = true; learnUndoChecked = false;
    $("#learn-undo-status").textContent = "读取失败，撤回状态仍未确认。请检查记忆与技能，稍后重试。";
  } finally { learnUndoChecking = false; learnUndoControls(); }
}
$("#learn-undo-check").addEventListener("click", () => readLearned());
$("#learn-undo-reviewed").addEventListener("click", () => {
  if (!learnUndoUncertain || !learnUndoChecked || learnUndoPending || learnUndoChecking) return;
  learnUndoUncertain = false; learnUndoChecked = false; learnUndoControls();
  $("#learn-undo-status").textContent = "请核对记忆与技能后再操作；之前的请求仍可能稍后生效。";
});
async function learnUndo(id) {
  if (evalReadStale || learnUndoPending || learnUndoUncertain || learnUndoChecking || trialUndoPending || trialUndoUncertain) return;
  learnUndoPending = true; learnUndoRevision++; learnUndoControls(); $("#learn-undo-status").textContent = "正在撤回…";
  try {
    const r = await api("/api/evolve/undo", {id}, undefined, 15000);
    if (!r || r.ok !== true || !r.change || r.change.id !== id || !r.change.undone) throw new Error("返回状态不完整");
    await readLearned(id);
  } catch (e) {
    learnUndoUncertain = true; learnUndoChecked = false;
    $("#learn-undo-status").textContent = e.status === 409 ? e.message : "撤回结果未确认，部分记忆或技能可能已变化；请先核对，之前请求仍可能稍后完成。";
  } finally { learnUndoPending = false; learnUndoControls(); }
}
for (const [id, suite] of [["eval-own", "own"], ["eval-memory", "memory"], ["eval-talk", "talk"], ["eval-browser", "browser"], ["eval-memory-big", "memory_big"]]) {
  $("#" + id).addEventListener("click", () => evalAction(false, {suite}));
}
$("#eval-stop").addEventListener("click", () => evalAction(true));

// ================================================================ 启动
// 检查后台是不是旧版本（例如拉取更新后没关掉之前的黑色窗口）
let staleDismissed = false, restartPending = false, restartUncertain = false, restartChecking = false;
let restartPid = 0, restartTimer = 0, restartPolls = 0, restartReady = false, restartReviewed = false;
async function checkStale() {
  if (restartPending || restartUncertain || restartChecking || restartReady) return;
  try {
    const r = await api("/api/ping");
    if (restartPending || restartUncertain || restartChecking || restartReady) return;
    const stale = (!r.version || r.stale) && !staleDismissed;
    $("#stale-banner").hidden = !stale;
    if (!stale) return;
    $("#stale-files").textContent = r.version
      ? (r.changed && r.changed.length ? "有变化的文件：" + r.changed.join("、") : "")
      : "无法确认后台版本";
    $("#stale-restart").hidden = !r.can_restart;
    $("#stale-how").textContent = r.can_restart
      ? "请先保存未提交的内容，再重启远黛。"
      : "请关闭远黛后重新打开。";
  } catch (_) { /* 后台关了：不提示 */ }
}
window.addEventListener("focus", checkStale);

// 开发者改好的新版本（updates.py）：后台隔几个小时 git fetch 一次；有新的在顶上说一声，他点了才更新
async function postYd(path, timeoutMs = 0) {
  const ac = timeoutMs ? new AbortController() : null, timer = ac ? setTimeout(() => ac.abort(), timeoutMs) : null;
  try {
    const r = await fetch(path, { method: "POST", headers: { "X-Yuandai": "1" }, ...(ac ? {signal: ac.signal} : {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(typeof d.detail === "string" ? d.detail : `请求失败（${r.status}）`); e.status = r.status; throw e; }
    return d;
  } finally { if (timer) clearTimeout(timer); }
}
let updatePending = false, updateUncertain = false, updateChecking = false, updateChecked = false, updateWaiting = false, updateRevision = 0, updateJobId = "", updatePid = 0, updateTimer = null, updateExpectRestart = false, updatePolls = 0;
function updateControls() {
  const blocked = updatePending || updateUncertain || updateChecking || updateWaiting;
  $("#update-now").disabled = blocked; $("#update-pill").disabled = blocked;
  $("#update-check").disabled = blocked;
  $("#update-action-check").hidden = !updateUncertain && !updateWaiting;
  $("#update-action-check").disabled = updatePending || updateChecking;
  $("#update-action-reviewed").hidden = !updateUncertain;
  $("#update-action-reviewed").disabled = !updateChecked || updatePending || updateChecking || updateWaiting;
}
function updateNotice(text) { $("#update-action-status").textContent = text; if (updateUncertain || updateWaiting) $("#update-tip-how").textContent = text + " 请在设置中核对。"; }
function renderUpdates(r) {
  const st = $("#update-state");
  if (!r.ok) { st.textContent = r.why || ""; $("#update-pill").hidden = true; $("#update-now").hidden = true; return; }
  const when = r.checked ? `上次检查：${new Date(r.checked * 1000).toLocaleString()}` : "尚未检查";
  // 装好的程序（mode=release）：新版是一个安装包，改进有几条看 news
  const count = r.mode === "release" ? (r.news || []).length : r.behind;
  const newer = r.mode === "release" ? `，有新版本 ${r.target}` + (count ? `：${count} 个改进` : "") : `，有新版本：${r.behind} 个改进`;
  st.textContent = `${r.version}` + (r.build ? `（构建 ${r.build}）` : "") + (r.behind ? newer : r.checked && !r.error ? "，已是最新版本" : "") + ` · ${when}`
    + (r.hers ? `。更新将保留已确认的 ${r.hers} 处本机修改` : "") + (r.error ? `。${r.error}` : "");
  $("#update-now").hidden = !(r.behind > 0);
  // 顶上中间的圆按钮（12-03：以前是底下弹出一条“一键更新”，他说太违和）：有新版就一直在，不打扰、不用关
  const show = r.behind > 0;
  if (show && $("#update-pill").hidden && atHome()) revealTop(6000);   // 新版本刚出来：顶上亮一会儿让他看到，然后照常收起
  if (!$("#update-pill").classList.contains("busy")) $("#update-pill").hidden = !show;
  if (show) {
    $("#update-tip-title").textContent = r.mode === "release" ? `有新版本 ${r.target}` + (count ? `：${count} 个改进` : "") : `有新版本：${r.behind} 个改进`;
    const news = (r.news || []).slice(0, 4).map((n) => n.title);
    $("#update-tip-news").textContent = news.join("；") + ((r.news || []).length > 4 ? "……" : "");
    $("#update-tip-news").hidden = !news.length;
  }
}
async function checkUpdates(fetchNew = false) {
  if (updatePending || updateUncertain || updateWaiting || updateChecking) return null;
  const revision = ++updateRevision;
  try { const r = fetchNew ? await postYd("/api/updates/check", 120000) : await api("/api/updates", undefined, undefined, 15000); if (revision !== updateRevision || updatePending) return null; renderUpdates(r); return r; }
  catch (e) { if (fetchNew) toast(e.message, true); return null; }
}
// 12-02：以前每次窗口拿到焦点都查一次——Windows 上 git 弹黑框抢走焦点、黑框关掉焦点回来又查，弹了几百个。
// 现在打开时查一次，之后 10 分钟看一次（只读后台记下的结果，后台自己隔半小时 fetch）
setInterval(() => checkUpdates(), 10 * 60 * 1000);
$("#update-check").addEventListener("click", async () => {
  const btn = $("#update-check");
  btn.disabled = true; btn.textContent = "正在检查…";
  // 12-03 他：“我检查更新了没反应”——其实已经是最新的，只是旁边那行小字变了。点了就明明白白说一句
  try {
    const r = await checkUpdates(true);
    if (r && r.ok && !r.error) toast(r.behind > 0 ? `有新版本 ${r.target || ""}` : `已经是最新版本（${r.version}）`);
    else if (r && r.error) toast(r.error, true);
  } finally { btn.disabled = false; btn.textContent = "检查更新"; }
});
// 一键更新：顶上中间的圆按钮和设置最上面的“一键更新”是同一个。
// 圆按钮没有字：“正在更新…”这些写在它的悬停说明里，按钮自己转圈
function updateLabel(btn) {
  if (btn.id !== "update-pill") return { get: () => btn.textContent, set: (t) => { btn.textContent = t; } };
  const how = $("#update-tip-how"), orig = how.textContent;
  return { get: () => orig, set: (t) => { how.textContent = t; btn.classList.toggle("busy", t !== orig); } };
}
async function updateInspect() {
  if (updatePending || updateChecking) return;
  clearTimeout(updateTimer); updateChecking = true; updateChecked = false; updateControls();
  try {
    const p = await api("/api/ping", undefined, undefined, 15000);
    if (!p || !p.pid || !("update_activity" in p)) throw new Error("状态不完整");
    const job = p.update_activity, active = job && ["queued", "running"].includes(job.phase);
    if (updateJobId && (!job || job.id !== updateJobId) && (!updatePid || p.pid === updatePid)) updateUncertain = true;
    if (updateExpectRestart && updatePid && p.pid !== updatePid) {
      updateWaiting = false; updateUncertain = true; updateExpectRestart = false;
      updateNotice("检测到远黛已重启，请核对版本；刷新页面前先复制未保存的内容。");
    }
    if (active) {
      updateWaiting = true;
      updateNotice(job.phase === "queued" ? "更新已排队，等当前回答结束。" : "更新仍在处理，请勿再次操作。");
      updateTimer = setTimeout(updateInspect, 3000);
    } else if (updateExpectRestart && updatePid === p.pid && ++updatePolls < 20) {
      updateWaiting = true; updateNotice("更新已完成，正在等待进程重启；请勿再次更新。");
      updateTimer = setTimeout(updateInspect, 3000);
    } else {
      if (updateExpectRestart) { updateUncertain = true; updateExpectRestart = false; }
      updateWaiting = false;
      const version = await api("/api/updates", undefined, undefined, 15000);
      if (!version || typeof version.ok !== "boolean") throw new Error("版本状态不完整");
      renderUpdates(version);
      if (updateUncertain) {
        updateChecked = true;
        updateNotice(`${job ? `当前记录：${job.phase === "done" ? "已结束" : "未完成"}${job.message ? "，" + job.message : ""}。` : "当前进程没有更新记录。"}请核对版本、程序文件及安装状态；先前请求可能稍后生效。`);
      } else {
        updateNotice(job?.message || "更新操作已结束，请核对版本和重启状态。");
      }
    }
  } catch (_) {
    updateWaiting = false; updateUncertain = true; updateChecked = false;
    updateNotice("读取更新状态失败；请检查版本、程序文件和安装状态后重试。先前请求可能仍在处理。");
  } finally { updateChecking = false; updateControls(); }
}
$("#update-action-check").addEventListener("click", updateInspect);
$("#update-action-reviewed").addEventListener("click", () => {
  if (!updateUncertain || !updateChecked || updatePending || updateChecking || updateWaiting) return;
  updateUncertain = false; updateChecked = false; updateControls();
  $("#update-action-status").textContent = "请核对版本和安装状态后再操作；之前的请求仍可能稍后生效。";
  $("#update-tip-how").textContent = "更新后将重启。也可等待空闲时自动更新。";
});
async function applyUpdate(btn) {
  if (updatePending || updateUncertain || updateChecking || updateWaiting) return;
  const lab = updateLabel(btn), label = lab.get();
  updatePending = true; updateJobId = ""; updatePid = 0; updateExpectRestart = false; updateRevision++; updateControls(); lab.set("正在更新…"); updateNotice("正在请求更新…");
  try {
    const r = await postYd("/api/updates/apply", 60000);
    if (!r || r.ok !== true || typeof r.job_id !== "string" || !r.job_id) throw new Error("更新结果不完整");
    updateJobId = r.job_id; updatePid = r.pid || 0;
    updatePolls = 0;
    if (r.later) {
      toast(r.message); updateWaiting = true; updateExpectRestart = !!r.restart;
      updateNotice("更新已排队，等当前回答结束。");
    } else if (r.restart) {
      const restart = await postYd("/api/restart", 15000);
      if (!restart || restart.ok !== true) throw new Error("重启结果不完整");
      updateWaiting = true; updateExpectRestart = true; updateNotice("已请求重启，正在检查进程；请保留未保存的内容。");
    } else {
      toast(r.message || "更新好了"); $("#update-pill").hidden = true;
      updateNotice(r.message || "更新已完成，请核对当前版本。"); staleDismissed = false; checkStale();
    }
  } catch (_) {
    updateUncertain = true; updateChecked = false;
    updateNotice("更新结果未确认，可能仍在处理或已经改变程序；请检查版本、安装和 Git 状态。");
    toast("更新结果未确认，请先核对。", true);
  } finally {
    updatePending = false; lab.set(label); updateControls();
    if (updateUncertain || updateWaiting) updateNotice($("#update-action-status").textContent);
    if (updateWaiting && !updateUncertain) updateTimer = setTimeout(updateInspect, 1000);
    else if (!updateUncertain) checkUpdates();
  }
}
$("#update-pill").addEventListener("click", () => applyUpdate($("#update-pill")));

$("#update-now").addEventListener("click", () => applyUpdate($("#update-now")));

$("#stale-close").addEventListener("click", () => { staleDismissed = true; $("#stale-banner").hidden = true; });

// 重启结果不明时不能立即重发；等待期间不得自动刷新掉草稿。
function restartNotice(text) {
  $("#stale-banner").hidden = false;
  $("#stale-how").textContent = text;
  $("#stale-restart").hidden = restartPending || restartUncertain || restartReady;
  $("#stale-restart").disabled = restartChecking;
  $("#stale-check").hidden = !(restartUncertain || restartPending);
  $("#stale-check").disabled = restartChecking;
  $("#stale-reviewed").hidden = !restartReviewed || restartReady;
  $("#stale-reviewed").disabled = restartChecking;
  $("#stale-reload").hidden = !restartReady;
}
async function inspectRestart(auto = false) {
  if (restartChecking || !restartPid || restartReady) return;
  clearTimeout(restartTimer); restartChecking = true;
  restartNotice("正在检查重启状态；请保留未保存的内容。");
  try {
    const p = await api("/api/ping", undefined, undefined, 10000);
    if (!p || !p.pid) throw new Error("状态不完整");
    if (p.pid !== restartPid) {
      restartPending = false; restartUncertain = false; restartReady = true;
      restartNotice("检测到进程已重启。请先保存草稿并核对未确认的操作，再手动刷新页面。");
    } else {
      restartPending = true; restartUncertain = true; restartReviewed = true;
      restartNotice("仍是原来的进程；重启请求可能还在排队或未生效。请核对后再决定，旧请求仍可能迟到。");
    }
  } catch (_) {
    restartPending = true; restartUncertain = true; restartReviewed = false;
    restartNotice("暂时读不到进程状态，重启可能仍在进行；请保留草稿并稍后检查。");
  } finally {
    restartChecking = false; $("#stale-check").disabled = false; $("#stale-reviewed").disabled = false;
    if (auto && !restartReady && ++restartPolls < 120) restartTimer = setTimeout(() => inspectRestart(true), 3000);
  }
}
async function restartNow() {
  if (restartPending || restartUncertain || restartChecking || restartReady) return;
  restartChecking = true; restartNotice("正在读取当前进程…");
  try {
    const before = await api("/api/ping", undefined, undefined, 10000);
    if (!before || !before.pid) throw new Error("进程状态不完整，尚未请求重启");
    restartPid = before.pid; restartPending = true; restartUncertain = true; restartReviewed = false; restartPolls = 0;
    restartNotice("正在请求重启；请保留未保存的内容。");
    try {
      const result = await postYd("/api/restart", 15000);
      if (!result || result.ok !== true) throw new Error("结果不完整");
      restartNotice(result.later ? "已请求说完后重启，正在检查进程。" : "已请求重启，正在检查进程。");
    } catch (_) {
      restartNotice("重启结果未确认，可能已经排队或正在进行；请勿重复请求。");
    }
  } catch (e) {
    restartNotice(e.message || "读取失败，尚未请求重启。");
  } finally {
    restartChecking = false;
    if (restartPid && restartUncertain) restartTimer = setTimeout(() => inspectRestart(true), 1000);
    else restartNotice($("#stale-how").textContent);
  }
}
$("#stale-restart").addEventListener("click", restartNow);
$("#stale-check").addEventListener("click", () => inspectRestart(false));
$("#stale-reviewed").addEventListener("click", () => {
  if (!restartReviewed || restartChecking || restartReady || !confirm("旧重启请求仍可能稍后生效。确认已核对并允许再次请求吗？")) return;
  clearTimeout(restartTimer); restartPending = false; restartUncertain = false; restartReviewed = false; restartPid = 0;
  restartNotice("请谨慎操作：之前的重启请求仍可能稍后生效。");
});
$("#stale-reload").addEventListener("click", () => {
  if (!restartReady) return;
  if (uiPrefsReloadBlocked()) {
    restartNotice("仍有草稿、进行中或未确认的操作。请先保存并核对，再刷新页面。"); return;
  }
  location.reload();
});


// ================================================================ 语音对话
// 浏览器 ⇄ 远黛 之间用 WebRTC 传声音（浏览器会对它做回声消除，外放时远黛不会被自己的声音打断），
// 对话记录通过同一连接里的数据通道推过来，格式和打字聊天一样。
let voiceInfo = null;
const voice = { pc: null, dc: null, stream: null, ping: null, turn: null, on: false, rows: {} };   // rows：电话里说完的回答（等着换成语音条）
let voiceStarting = false;
let voiceCallRevision = 0;   // 挂断立即作废旧拨号；重拨后 voice.on 又为真，不能靠它认出上一通。
const VOICE_STATES = {
  connecting: "正在连接…", listening: "正在听，请说话", hearing: "正在听你说…",
  thinking: "远黛在想…", speaking: "远黛在说话（你开口可以打断她）",
};

function setVoiceState(st) {
  $("#voice-state").textContent = VOICE_STATES[st] || st;
  $("#voice-dot").className = "voice-dot " + st;
  lineState(st);
}

function setVoiceUi(on) {
  voice.on = on;
  if (on) { voice.previousMode = mode; showView("chat"); setMode("her"); }
  else if (voice.previousMode) { setMode(voice.previousMode); voice.previousMode = null; }
  $("#voice-btn").classList.toggle("on", on);
  $("#voice-label").textContent = on ? "挂断" : "语音";
  $("#voice-btn").title = on ? "结束语音对话" : "语音通话（在房间里按空格也可以）";
  $("#voice-bar").hidden = true;                   // 以前的“正在听，请说话”+一大段说明：换成一条线（12-03）
  document.body.classList.toggle("in-call", on);
  $("#voice-line").hidden = !on;
  if (on) { lineStart(); setVoiceState("connecting"); } else lineStop();
}

// 边说边认出的字：“你：”后面先是这一轮已经认定的几段，再是正在说的这段（淡一点）。交给她以后、或者 6 秒没新字就收起
const heard = { done: [], now: "", timer: null };
function showHeard(ev) {
  const box = $("#voice-heard");
  clearTimeout(heard.timer);
  if (!ev) { heard.done = []; heard.now = ""; box.hidden = true; box.textContent = ""; return; }
  if (ev.final) { heard.done.push(ev.text); heard.now = ""; } else heard.now = ev.text;
  // 只留最后 40 个字左右（说了很长一段时，看得到正在说的）
  let done = heard.done.join(" "), now = heard.now ? (done ? " " : "") + heard.now : "";
  const over = done.length + now.length - 40;
  if (over > 0) {
    if (over >= done.length) { now = now.slice(over - done.length); done = ""; } else done = done.slice(over);
    done = "…" + done;
  }
  box.textContent = "你：" + done;
  if (now) box.append(el("span", "now", now));
  box.hidden = false;
  lineSub(box.textContent.replace(/^你：/, ""), false);
  heard.timer = setTimeout(() => showHeard(null), 6000);
}

function onVoiceEvent(ev) {
  if (ev.type === "voice_state") { setVoiceState(ev.state); return; }
  if (ev.type === "voice_heard") { showHeard(ev); return; }
  if (ev.type === "voice_error") { toast(ev.text, true); return; }
  // 他说了挂电话的口令（设置里能改）：挂断。她不出声应，手上的事也不停（回应要克制）；线自己收起来就是回应
  if (ev.type === "voice_hangup_word") { hangUpByUser("word"); return; }
  if (ev.type === "voice_cut") line.cut = performance.now();
  if (ev.type === "voice_cut" || ev.type === "voice_resume") {
    // 她说话被你打断 / 打断后你没说什么，她接着说：标在最近一条回答下面
    const rows = document.querySelectorAll("#messages .msg.assistant");
    const row = rows[rows.length - 1];
    if (row) row.append(el("div", "meta voice-note", ev.type === "voice_cut"
      ? (ev.heard ? `语音在“${ev.heard.slice(-12)}”处中断` : "语音已中断")
      : "已恢复播放"));
    scrollDown();
    return;
  }
  // 接下来的 done（interjected）和新一句会显示；more = 你是接着刚才那段话说下去（她还没回答），接在同一个气泡里
  if (ev.type === "voice_interject") { voice.more = !!ev.more; return; }
  if (ev.type === "voice_timing") return;  // 通话诊断不插入对话正文
  if (ev.type === "done" && ev.interjected) {
    if (voice.more && voice.turn) return;       // 你接着说：还是这一轮，她接着听
    if (voice.turn) {
      setThinking(voice.turn, false);
      unpinPlan(voice.turn);
      voice.turn.steps.append(el("div", "thought model-note", "已暂停回复，正在收音…"));
    }
    voice.turn = null;
    return;
  }
  if (ev.type === "user_understood") {
    const bubbles = document.querySelectorAll("#messages .msg.user .bubble.voice");
    const last = bubbles[bubbles.length - 1];
    if (!last) return;
    const now = last.textContent;
    last.textContent = ev.raw && now.endsWith(ev.raw) ? now.slice(0, now.length - ev.raw.length) + ev.text : ev.text;
    if (voice.turn) voice.turn.goal = last.textContent;
    markHeard(last.closest(".msg"), ev.raw);
    return;
  }
  if (ev.type === "user") {
    showHeard(null);
    const bubbles = document.querySelectorAll("#messages .msg.user .bubble.voice");
    const last = bubbles[bubbles.length - 1];
    if (ev.more && voice.more && voice.turn && last) {
      // 一段话中间停了一下：接在同一个气泡后面，“她在想”也还是那一个
      voice.more = false;
      last.textContent += "，" + ev.text;
      voice.turn.goal = last.textContent;
      setThinking(voice.turn, true);
      scrollDown();
      return;
    }
    voice.more = false;
    addUser(ev.text, true);
    voice.turn = addAssistant();
    voice.turn.goal = ev.text;
    setThinking(voice.turn, true);
    return;
  }
  if (ev.type === "voice_note") {
    // 电话里她这一轮说完了，说出去的声音存成了语音条（voice_pipeline.CallRecorder）：这句回答换成一条语音（“转文字”看字），
    // 和打字时她发的语音条一样。他已经在电话里听过了，不自动放
    const t = typeof ev.task_id === "string" && voice.rows[ev.task_id];
    if (t && t.callId === voice.callId && t.chatId === currentChat && ev.voice?.file) {
      const a = [...t.row.querySelectorAll(":scope > .answer:not(.err)")].pop();
      const note = voiceNote(ev.voice, t.text);
      if (a) a.replaceWith(note); else t.row.append(note);
      delete voice.rows[ev.task_id];
      scrollDown();
    }
    return;
  }
  if (!voice.turn) voice.turn = addAssistant();
  if (ev.type === "task") voice.turn.taskId = ev.task_id;
  setThinking(voice.turn, ev.type !== "done");
  handleEvent(voice.turn, ev);
  if (ev.type === "done") {
    if (ev.ok && typeof ev.task_id === "string" && ev.task_id.trim() && ev.answer &&
        (!voice.turn.taskId || voice.turn.taskId === ev.task_id)) {
      voice.rows[ev.task_id] = { row: voice.turn.row, text: ev.answer, callId: voice.callId, chatId: currentChat };
    }
    voice.turn = null; loadPlatforms();
  }
}

// 声音通道没连上：浏览器这边试了哪些地址对、各是什么结果（局域网地址照写，公网地址只写“公网”）
async function reportIce(pc) {
  try {
    const stats = await pc.getStats();
    const cand = {}, pairs = [];
    const where = (c) => {
      if (!c) return "?";
      const a = c.address || c.ip || "";
      const pub = a && !/^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|127\.|169\.254\.|198\.1[89]\.|f[cde]|::1|.*\.local$)/i.test(a);
      return `${c.protocol || ""} ${pub ? "公网" : a}:${c.port || ""} ${c.candidateType || ""}`;
    };
    stats.forEach((r) => { if (r.type === "local-candidate" || r.type === "remote-candidate") cand[r.id] = r; });
    stats.forEach((r) => {
      if (r.type === "candidate-pair") {
        pairs.push(`${where(cand[r.localCandidateId])} → ${where(cand[r.remoteCandidateId])} ${r.state}` +
          `（发 ${r.requestsSent || 0} 收 ${r.responsesReceived || 0}）`);
      }
    });
    const locals = Object.values(cand).filter((c) => c.type === "local-candidate").map(where);
    // 远黛回过来的地址（直接从它的回答里读：浏览器没用上的地址不会出现在上面的统计里）
    const theirs = ((pc.remoteDescription && pc.remoteDescription.sdp) || "").split(/\r?\n/)
      .filter((l) => l.startsWith("a=candidate:")).map((l) => {
        const f = l.slice(12).split(" ");
        return where({ protocol: (f[2] || "").toLowerCase(), address: f[4], port: f[5], candidateType: f[7] });
      });
    reportProblem("语音通道（浏览器这边看到的）", "声音通道没连上",
      `浏览器的地址：${locals.join("；") || "一个也没有"}\n远黛给的地址：${theirs.join("；") || "一个也没有"}\n` +
      `试连（${pairs.length} 对）：${pairs.join("；") || "一对也没试"}\n${navigator.userAgent}`);
  } catch (_) { /* 记录用的，拿不到就算了 */ }
}

function waitIceGathering(pc, ms) {
  if (pc.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    const t = setTimeout(resolve, ms);
    pc.addEventListener("icegatheringstatechange", () => {
      if (pc.iceGatheringState === "complete") { clearTimeout(t); resolve(); }
    });
  });
}

// 浏览器缺少语音通话需要的功能时，说清楚缺的是什么、为什么、怎么办（返回 Markdown；都有则返回 null）
function voiceSupportProblem() {
  const PC = window.RTCPeerConnection || window.webkitRTCPeerConnection;
  const hasMic = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  if (hasMic && PC) return null;
  const local = "http://127.0.0.1:" + (location.port || "80");
  const m = navigator.userAgent.match(/Edg\/([\d.]+)/) || navigator.userAgent.match(/Chrome\/([\d.]+)/);
  const detail = `（检测结果：地址 \`${location.origin}\`；安全地址 ${window.isSecureContext ? "是" : "否"}；` +
    `麦克风功能 ${hasMic ? "有" : "没有"}；网页通话功能（WebRTC） ${PC ? "有" : "没有"}；` +
    `浏览器 ${m ? (m[0].startsWith("Edg") ? "Edge " : "Chrome ") + m[1] : navigator.userAgent}）`;
  if (!window.isSecureContext) {
    return `**当前地址不支持麦克风访问。** 请在运行远黛的电脑上打开 \`${local}\` 后重试。\n\n` + detail;
  }
  const what = !hasMic && !PC ? "麦克风功能和网页通话功能（WebRTC）" : !hasMic ? "麦克风功能" : "网页通话功能（WebRTC）";
  return `**浏览器未提供${what}。** 请检查浏览器权限、扩展或设备管理策略。也可在隐私窗口中重新打开页面测试。\n\n` + detail;
}

async function startVoice(first = "", how = "button", t0 = performance.now()) {
  if (voice.on || voiceStarting) return;
  if (chatTransitionPending || chatTransitionUncertain || voiceOperationUncertain || voiceSettingsChecking) {
    if (how !== "always") hintToast("对话或语音设置尚未确认，请先重新读取并核对。");
    return;
  }
  chatViewRevision++;
  const revision = ++voiceCallRevision;
  const isCurrent = () => revision === voiceCallRevision;
  voiceStarting = true;
  try { await startVoiceConnection(first, how, t0, isCurrent); }
  finally { if (isCurrent()) voiceStarting = false; }
}
async function startVoiceConnection(first, how, t0, isCurrent) {
  voice.timing = { how, first: !!first, t0, ms: {}, sent: false };
  stopWake();                                       // 通话时麦克风给通话用
  if (!state || !state.configured) { hintToast("请先选择模型"); showView("settings", "model"); return; }
  let info;
  try { info = await api("/api/voice", undefined, { method: "GET", headers: { "X-Voice-Dial": "1" } }, 15000); }
  catch (e) { if (isCurrent()) toast(e.message, true); return; }
  if (!isCurrent()) return;
  const { call_id, ...settings } = info;
  voiceInfo = settings;
  callMark("info");
  if (!info.installed) {
    hintToast("语音组件未就绪，请在“设置 → 声音”中检查安装状态。");
    showView("settings", "voice"); return;
  }
  if (info.problems.length) {
    hintToast(info.problems[0]);
    showView("settings", info.problems[0].includes("语音识别") ? "voice-stt" : "voice"); return;
  }
  const unsupported = voiceSupportProblem();
  if (unsupported) {
    hintToast("语音通话不可用，详情见对话。");
    addAssistant(unsupported, true);
    return;
  }
  if (typeof call_id !== "string" || !call_id.trim()) {
    hintToast("未取得通话编号，请重新拨打。"); return;
  }
  // 刷新设置也会重写 voiceInfo，通话编号只跟本次拨号走。
  voice.callId = call_id;
  setVoiceUi(true);
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (e) {
    if (!isCurrent()) return;
    stopVoice(false);
    hintToast("无法访问麦克风，请检查设备和麦克风权限（" + e.name + "）。");
    return;
  }
  // 浏览器的授权弹窗不能由页面取消。迟到的流只停自己的音轨，不能写入新通话。
  if (!isCurrent()) { stream.getTracks().forEach((t) => t.stop()); return; }
  voice.stream = stream;
  callMark("mic");
  lineAudio();
  try {
    const pc = voice.pc = new (window.RTCPeerConnection || window.webkitRTCPeerConnection)();
    pc.addTransceiver(stream.getAudioTracks()[0], { direction: "sendrecv" });
    const dc = voice.dc = pc.createDataChannel("chat", { ordered: true });
    dc.onopen = () => {
      if (!isCurrent()) return;
      voice.ping = setInterval(() => { if (dc.readyState === "open") dc.send("ping: " + Date.now()); }, 1000);
    };
    dc.onmessage = (e) => {
      if (!isCurrent()) return;
      let m; try { m = JSON.parse(e.data); } catch (_) { return; }
      if (m && m.type === "yuandai" && m.event) onVoiceEvent(m.event);
    };
    pc.ontrack = (e) => {
      if (!isCurrent()) return;
      const audio = $("#voice-audio");
      audio.srcObject = (e.streams && e.streams[0]) || new MediaStream([e.track]);
      audio.play().catch(() => {});
      lineAudio();
    };
    pc.onconnectionstatechange = () => {
      if (!isCurrent()) return;
      if (pc.connectionState === "failed") {
        // 先记下浏览器这边试连的结果（关掉连接以后就拿不到了；开发者在云端看，不用他描述）
        reportIce(pc).finally(() => {
          if (!isCurrent()) return;
          stopVoice();
          toast("语音连接失败，请重新发起通话。", true);
        });
      }
    };
    const offer = await pc.createOffer();
    if (!isCurrent()) return;
    await pc.setLocalDescription(offer);
    if (!isCurrent()) return;
    await waitIceGathering(pc, 2000);
    if (!isCurrent()) return;
    const answer = await api("/api/voice/offer", { sdp: pc.localDescription.sdp, type: pc.localDescription.type, first, call_id });
    if (!isCurrent()) return;
    callMark("answer");
    await pc.setRemoteDescription({ sdp: answer.sdp, type: answer.type });
  } catch (e) {
    if (!isCurrent()) return;
    stopVoice();
    toast("开始语音对话失败：" + e.message, true);
  }
}

function stopVoice(tellServer = true, by = "") {
  voiceCallRevision++;
  voiceStarting = false;
  sendCallTiming();
  if (voice.ping) clearInterval(voice.ping);
  if (voice.pc) { try { voice.pc.close(); } catch (_) { /* ignore */ } }
  if (voice.stream) voice.stream.getTracks().forEach((t) => t.stop());
  const kept = voice.turn;                          // 挂的时候她正在想 / 做事：挂电话不停她（12-04 他说的），做完接在这一条里
  const call_id = voice.callId;
  Object.assign(voice, { pc: null, dc: null, stream: null, ping: null, turn: null, callId: null });
  $("#voice-audio").srcObject = null;
  setVoiceUi(false);
  showHeard(null);
  if (kept) awayWatch(kept);
  if (tellServer) api("/api/voice/hangup", { by: by || "page", call_id }).catch(() => {});
  setTimeout(syncWake, 1500);                       // 挂了电话：接着听名字（开着的话）
  setTimeout(lateVoiceNotes, 4000);
}

// 挂了电话她还在做（挂电话只是不用嘴说了，不是让她停）：这一条显示“她接着在做”，隔几秒问一次她做完没有，
// 做完从聊天记录里把回答接上（不念出来：电话已经挂了）。又打过来了：电话里接着说，这里就不等了
const away = { turn: null, timer: 0, chatId: "", revision: 0 };
async function awayWatch(turn) {
  clearTimeout(away.timer);
  away.turn = turn; away.chatId = currentChat; away.revision = chatViewRevision;
  setBusyAway(true);
  setThinking(turn, true);
  const lab = turn.thinking && turn.thinking.querySelector("span");
  if (lab) lab.textContent = "通话已结束，任务仍在进行。";
  away.timer = setTimeout(awayPoll, 3000);
}
async function awayPoll() {
  const turn = away.turn;
  if (!turn) return;
  if (voice.on) {                                    // 又接通了：她在电话里接着说
    setThinking(turn, false);
    turn.steps.append(el("div", "thought model-note", "通话已恢复"));
    away.turn = null; setBusyAway(false); return;
  }
  try {
    const s = await api("/api/state");
    if (away.turn !== turn) return;
    if (s.busy) { away.timer = setTimeout(awayPoll, 4000); return; }
    const r = await api("/api/history");
    if (away.turn !== turn) return;
    away.turn = null;
    setBusyAway(false);
    if (voice.on || currentChat !== away.chatId || r.chat_id !== away.chatId) {
      setThinking(turn, false); return;
    }
    // 刚说完就挂断，可能还没收到任务号。只在原视图重绘已保存的对话，不按同文猜气泡。
    if (!turn.taskId) {
      setThinking(turn, false);
      if (away.revision === chatViewRevision && !running && !voiceStarting && Array.isArray(r.messages)) {
        clearMessages(); await loadHistory(r);
      }
      return;
    }
    const m = r.messages.findLast(x => x.role === "assistant" && !x.proactive && x.task_id === turn.taskId);
    if (m) {
      handleEvent(turn, { type: "done", ok: !m.error, answer: m.error ? "" : m.content, error: m.error ? m.content : "",
        media: m.media, stats: m.stats, resumable: !!m.resumable, task_id: m.task_id, status: m.status });
    } else setThinking(turn, false);
  } catch (_) { if (away.turn === turn) away.timer = setTimeout(awayPoll, 6000); }
}

// 挂断时最后一句还在存成语音条（存好时电话已经断了，网页收不到 voice_note）：过一会儿从聊天记录里找到换上
async function lateVoiceNotes() {
  const left = Object.entries(voice.rows);
  if (!left.length || voice.on) return;
  try {
    const r = await api("/api/history");
    for (const [taskId, t] of left) {
      const m = r.messages.findLast(x => x.role === "assistant" && x.task_id === taskId);
      if (voice.rows[taskId] !== t || t.chatId !== currentChat || r.chat_id !== t.chatId ||
          m?.error || !m?.media?.voice?.file) continue;
      const a = [...t.row.querySelectorAll(":scope > .answer:not(.err)")].pop();
      const note = voiceNote(m.media.voice, t.text);
      if (a) a.replaceWith(note); else t.row.append(note);
    }
  } catch (_) { /* 下次打开聊天时也会是语音条 */ }
  for (const [taskId, t] of left) if (voice.rows[taskId] === t) delete voice.rows[taskId];
}

$("#voice-btn").addEventListener("click", () => (voice.on ? hangUpByUser("button") : (voice.userHung = false, startVoice())));
$("#vl-hang").addEventListener("click", () => hangUpByUser("button"));
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || !voice.on) return;
  const t = e.target;
  if (t && (t.tagName === "TEXTAREA" || t.tagName === "INPUT") && t.value) return;
  hangUpByUser();
});

// ---------- 接通用了多久（开发者在云端看：叫醒 / 按键到她出声，每一段各花多少毫秒） ----------
function callMark(name, at) {
  const t = voice.timing;
  if (t && t.ms[name] === undefined) t.ms[name] = Math.round((at || performance.now()) - t.t0);
}
function sendCallTiming() {
  const t = voice.timing;
  if (!t || t.sent || !Object.keys(t.ms).length) return;
  t.sent = true;
  fetch("/api/voice/timing", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ how: t.how, first: t.first, ms: t.ms }) }).catch(() => {});
}

// ---------- 打电话时的那条线（12-03 他说：语音时整个屏幕只留一条线，像放音乐的软件那样跟着声音律动） ----------
// 起伏是真实的音量：她说话时取她的声音（远端那路），你说话时取麦克风；三条平滑的波叠在一起，
// 低、中、高三段频率各推一条，两头淡出。只有她说话时起伏；等你说、你在说、她在想时线是平的，靠微光分辨（12-04）；被打断：轻轻一顿。
const line = { st: "connecting", ctx: null, me: null, her: null, meSrc: null, herSrc: null, meStream: null, herStream: null,
  raf: 0, b: [0, 0, 0], amp: 0, glow: 0, since: 0, cut: 0, subTimer: 0, buf: null, idleTimer: 0 };
const LINE_IDLE_MS = 120000;                     // 两分钟没人开口：慢慢收起，回到等你叫她
function lineAudio() {
  try {
    if (!line.ctx) line.ctx = new (window.AudioContext || window.webkitAudioContext)();
    if (line.ctx.state === "suspended") line.ctx.resume().catch(() => {});
    const mk = () => { const a = line.ctx.createAnalyser(); a.fftSize = 512; a.smoothingTimeConstant = 0.55; return a; };
    const hook = (stream, who) => {
      if (!stream || !stream.getAudioTracks || !stream.getAudioTracks().length || line[who + "Stream"] === stream) return;
      if (line[who + "Src"]) { try { line[who + "Src"].disconnect(); } catch (_) { /* */ } }
      line[who] = line[who] || mk();
      line[who + "Src"] = line.ctx.createMediaStreamSource(stream);
      line[who + "Src"].connect(line[who]);
      line[who + "Stream"] = stream;
    };
    hook(voice.stream, "me");
    hook($("#voice-audio").srcObject, "her");
  } catch (_) { /* 拿不到声音：线照样呼吸 */ }
}
function lineStart() {
  line.st = "connecting"; line.since = performance.now(); line.b = [0, 0, 0]; line.amp = 0;
  cancelAnimationFrame(line.raf);
  line.raf = requestAnimationFrame(drawLine);
}
function lineStop() {
  cancelAnimationFrame(line.raf); line.raf = 0;
  clearTimeout(line.idleTimer);
  for (const who of ["me", "her"]) {
    if (line[who + "Src"]) { try { line[who + "Src"].disconnect(); } catch (_) { /* */ } }
    line[who + "Src"] = null; line[who + "Stream"] = null;
  }
  lineSub("", false);
}
function lineState(st) {
  if (st !== line.st) { line.st = st; line.since = performance.now(); }
  $("#vl-state").textContent = VOICE_STATES[st] || "";
  if (st === "listening") { callMark("connected"); alwaysFails = 0; }
  if (st === "speaking") { callMark("speaking"); sendCallTiming(); }
  clearTimeout(line.idleTimer);
  if (st === "listening" && startMode() !== "always") line.idleTimer = setTimeout(() => {
    if (voice.on && line.st === "listening") { stopVoice(true, "idle"); toast("两分钟无人说话，已挂断。叫她名字或按空格可再接通。"); }
  }, LINE_IDLE_MS);
}
function lineSub(text, her) {
  const box = $("#vl-sub");
  clearTimeout(line.subTimer);
  box.textContent = text || "";
  box.classList.toggle("her", !!her);
  box.classList.toggle("on", !!text);
  if (text) line.subTimer = setTimeout(() => box.classList.remove("on"), Math.min(9000, 2500 + text.length * 160));
}
function lineBands(an) {
  if (!an) return [0, 0, 0];
  const f = line.buf && line.buf.length === an.frequencyBinCount ? line.buf : (line.buf = new Uint8Array(an.frequencyBinCount));
  an.getByteFrequencyData(f);
  const hz = (line.ctx ? line.ctx.sampleRate : 48000) / an.fftSize;
  const avg = (lo, hi) => { let s = 0, n = 0; for (let i = Math.max(1, Math.round(lo / hz)); i <= Math.round(hi / hz) && i < f.length; i++) { s += f[i]; n++; } return n ? s / n / 255 : 0; };
  const k = (v) => Math.min(1, Math.max(0, (v - 0.08) * 1.9));      // 底噪去掉、放大一点
  return [k(avg(90, 500)), k(avg(500, 2000)), k(avg(2000, 6000))];
}
function lineColor(name, fallback) {
  return getComputedStyle(document.body).getPropertyValue(name).trim() || fallback;
}
function drawLine(ts) {
  if (!voice.on) return;
  line.raf = requestAnimationFrame(drawLine);
  const c = $("#vl-canvas"), dpr = window.devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
  if (!w || !h) return;
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
  const g = c.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  const t = ts / 1000, st = line.st, calm = document.documentElement.classList.contains("calm");
  const herTalk = st === "speaking", meTalk = st === "hearing" || st === "listening";
  const raw = lineBands(herTalk ? line.her : meTalk ? line.me : null);
  // 12-04 他说线跳得太大、要克制：原来她说话时上下摆到 ±42 像素（线高 84，几乎顶满），小声也有 ±31。
  // 现在大声也只到 ±10 像素上下；起来得慢一点（不一下窜上去），音量再压一压（大声和小声差得没那么多）
  for (let i = 0; i < 3; i++) line.b[i] += (raw[i] - line.b[i]) * (raw[i] > line.b[i] ? 0.22 : 0.08);
  const lvl = Math.sqrt(Math.min(1, Math.max(line.b[0], line.b[1] * 1.1, line.b[2] * 1.3)));
  const breath = 0.5 + 0.5 * Math.sin((2 * Math.PI * t) / 3.6);
  // 12-04 他又说：听他说话、在想的时候线要是也微微动，就和她小声说话分不清了——那两种时候“微微发光”，有点反应就好。
  // 所以只有她说话时线才起伏；等你说 / 你在说 / 她在想 / 接通中都是平的，靠光：你说话时光跟着你的音量亮一点，
  // 她在想时光慢慢地一明一暗（比呼吸慢一点），等你说时只是淡淡地亮着
  // 12-04 他说幅度可以再大一些（±8 像素太收了）：大声到 ±17 像素左右，还是克制、不顶满
  let amp = herTalk ? 1.4 + breath * 1.2 + lvl * h * 0.2 : 0;
  if (line.cut) { const d = (performance.now() - line.cut) / 1000; amp *= d < 1.2 ? 1 - 0.75 * Math.exp(-d * 4) : 1; }
  line.amp += (amp - line.amp) * 0.14;
  // 光有多亮（0～1）：等你说淡淡亮着、跟着呼吸；你说话时跟着你的音量亮起来；她在想慢慢一明一暗；她说话时一层底光
  const slow = 0.5 + 0.5 * Math.sin((2 * Math.PI * t) / 2.6);
  const glowTo = st === "hearing" || st === "listening" ? 0.22 + 0.12 * breath + lvl * 0.7
    : st === "thinking" ? 0.2 + 0.6 * slow : st === "connecting" ? 0.1 : 0.32;
  line.glow = (line.glow || 0) + (glowTo - (line.glow || 0)) * (glowTo > (line.glow || 0) ? 0.18 : 0.06);
  const gl = Math.min(1, line.glow);
  // 颜色跟着时段走（12-03 他说线的样子要跟主界面一致）：用输入框下那条地平线的三段颜色（--x-wave-a/b/c，每个时段一套），
  // 她说话 / 在想：左→右正着排；你说话 / 在听：反过来排、稍淡一点，看得出是谁的声音
  const accent = lineColor("--x-accent", "#E2A8B2");
  const wa = lineColor("--x-wave-a", accent), wb = lineColor("--x-wave-b", accent), wc = lineColor("--x-wave-c", accent);
  const hers = herTalk || st === "thinking", stops = hers ? [wa, wb, wc] : [wc, wb, wa];
  const alpha = (st === "connecting" ? 0.35 + 0.25 * breath : 1) * (hers ? 1 : 0.88);
  const env = (x) => Math.pow(Math.sin(Math.PI * x), 2.2);
  const waves = [[1.5, 1.2, 1, 1.9, 0.95], [2.6, -1.7, 0.7, 1.3, 0.55], [4.2, 2.4, 0.5, 1, 0.4]];   // 频率、速度、幅度、线宽、透明度
  const clear = (c) => (/^#[0-9a-f]{6}$/i.test(c) ? c + "00" : "rgba(0,0,0,0)");      // 两头淡出到同一个颜色的透明，不发灰
  const grad = g.createLinearGradient(0, 0, w, 0);
  grad.addColorStop(0, clear(stops[0])); grad.addColorStop(0.2, stops[0]); grad.addColorStop(0.5, stops[1]); grad.addColorStop(0.8, stops[2]); grad.addColorStop(1, clear(stops[2]));
  const path = (k) => {
    const [fq, sp, a] = waves[k];
    const band = herTalk ? 0.75 + line.b[k] * 0.35 : 1;
    const A = line.amp * a * band;
    g.beginPath();
    for (let i = 0; i <= 120; i++) {
      const x = i / 120, ph = calm ? 0 : sp * t + k * 1.7;
      const y = h / 2 + env(x) * A * Math.sin(2 * Math.PI * fq * x + ph);
      if (i) g.lineTo(x * w, y); else g.moveTo(x * w, y);
    }
  };
  g.lineCap = "round"; g.shadowBlur = 0; g.strokeStyle = grad;
  // 12-04 他说上一版“不是发光，是加宽”：线本身一点都不变粗；光是线后面晕开的一层——同一条线用它自己的颜色
  // 模糊开、叠加（lighter）上去：近处一层紧的、远处一层散的，像灯管的光晕。亮暗只改这层光，不改线
  if (gl > 0.02 && st !== "connecting") {
    g.save();
    g.globalCompositeOperation = "lighter";
    for (const [blur, lw, op] of [[18, 12, 0.7], [8, 6, 0.85], [3, 3, 0.9]]) {   // 散的、中间的、贴着线的三层（线高 84，散的不会被切边）
      g.filter = `blur(${blur}px)`;
      g.lineWidth = lw; g.globalAlpha = op * gl * alpha;
      path(0); g.stroke();
    }
    g.restore();
  }
  waves.forEach(([, , , lw, op], k) => {
    g.lineWidth = lw; g.globalAlpha = op * alpha;
    path(k); g.stroke();
  });
  if (st === "thinking") {                         // 她在想：除了慢慢明暗，还有一个光点沿着线来回走（他说留着也好）
    const x = w * (0.5 + 0.38 * Math.sin(t * 1.5)), r = 14;
    const rg = g.createRadialGradient(x, h / 2, 0, x, h / 2, r);
    rg.addColorStop(0, "#FFFFFF"); rg.addColorStop(0.25, accent); rg.addColorStop(1, "transparent");
    g.globalAlpha = 0.85; g.fillStyle = rg;
    g.beginPath(); g.arc(x, h / 2, r, 0, Math.PI * 2); g.fill();
  }
  g.globalAlpha = 1; g.shadowBlur = 0;
}

// ---------- 喊名字叫醒她（wake.py）----------
// 开着时网页一直听麦克风：音量明显高过环境声的一小段（0.3～5 秒）交给本机识别，认出是在叫她就开始通话。
// 只认本机识别（声音不出这台电脑）。通话时不听（麦克风给通话用），挂了接着听。
const WAKE = { frame: 1024, preroll: 5, endQuiet: 9, maxFrames: 78, minFrames: 5 };   // 16 kHz：一帧 64 毫秒
const wake = { on: false, stream: null, ctx: null, node: null, floor: 0.01, frames: [], pre: [], talking: false,
  quiet: 0, sending: false, unlocked: false };

function wakeWanted() {
  return !!(voiceInfo && voiceInfo.settings && voiceInfo.settings.wake && !voiceInfo.wake_why) && !voice.on && !voiceOperationUncertain && !voiceSettingsChecking;
}

let wakePrepTimer = 0;
function updateWakeHint() {
  const h = $("#v-wake-hint");
  if (!h || !voiceInfo) return;
  const why = voiceInfo.wake_why;
  h.textContent = startMode() !== "wake" ? "" : why ? "现在还听不了：" + why + "。" :
    wake.on ? (wake.ctx && wake.ctx.state === "running" ? "正在等待唤醒词" : "点击页面开始收音") : "";
  // 听名字的小模型在下载：隔一会儿再看，下好了就开始听
  clearTimeout(wakePrepTimer);
  if (startMode() === "wake" && why && voiceInfo.wake_preparing) wakePrepTimer = setTimeout(async () => {
    if (voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking) return;
    const revision = voiceSettingsRevision;
    try {
      const info = await api("/api/voice");
      if (revision !== voiceSettingsRevision || voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking) return;
      voiceInfo = info;
    } catch (_) { /* 下次再看 */ }
    updateWakeHint();
    syncWake();
  }, 1500);
}

async function wakeUnlock() {
  wake.unlocked = true;
  if (wake.ctx && wake.ctx.state === "suspended") { try { await wake.ctx.resume(); } catch (_) { /* ignore */ } }
  updateWakeHint();
}
["pointerdown", "keydown"].forEach((t) => window.addEventListener(t, () => {
  if (!wake.unlocked || (wake.ctx && wake.ctx.state === "suspended")) wakeUnlock();      // 有过一次点击：以后开的也能直接出声
}, true));

async function startWake() {
  if (wake.on || !wakeWanted() || voiceSupportProblem()) return;
  wake.on = true;
  try {
    wake.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  } catch (e) {
    wake.on = false;
    const h = $("#v-wake-hint");
    if (h) h.textContent = "没有拿到麦克风，听不了名字（" + e.name + "）。";
    return;
  }
  if (!wake.on) { wake.stream.getTracks().forEach((t) => t.stop()); wake.stream = null; return; }   // 等麦克风时被关掉了
  const ctx = wake.ctx = new AudioContext({ sampleRate: 16000 });
  const src = ctx.createMediaStreamSource(wake.stream);
  const node = wake.node = ctx.createScriptProcessor(WAKE.frame, 1, 1);
  node.onaudioprocess = (e) => wakeFrame(new Float32Array(e.inputBuffer.getChannelData(0)));
  src.connect(node);
  node.connect(ctx.destination);                    // 不接到输出上 Chromium 不会调 onaudioprocess（输出是静音）
  Object.assign(wake, { frames: [], pre: [], talking: false, quiet: 0 });
  if (ctx.state === "suspended" && wake.unlocked) { try { await ctx.resume(); } catch (_) { /* ignore */ } }
  updateWakeHint();
}

function stopWake() {
  if (!wake.on) return;
  wake.on = false;
  if (wake.node) { try { wake.node.disconnect(); } catch (_) { /* ignore */ } }
  if (wake.ctx) wake.ctx.close().catch(() => {});
  if (wake.stream) wake.stream.getTracks().forEach((t) => t.stop());
  Object.assign(wake, { stream: null, ctx: null, node: null, frames: [], pre: [], talking: false });
  updateWakeHint();
}

function syncWake() { if (wakeWanted()) startWake(); else stopWake(); }

// ---------- 怎么叫她接电话（12-03：喊名字 / 一直在线 / 只用快捷键，可以换） ----------
function startMode() {
  const sel = $("#v-start");
  if (sel && sel.value) return sel.value;
  const s = voiceInfo && voiceInfo.settings;
  return (s && (s.start || (s.wake ? "wake" : ""))) || "hotkey";
}
function updateStartHints() {
  const info = voiceInfo || {};
  const pick = (list, id) => (list || []).find((m) => m.id === id);
  const st = pick(info.start_modes, startMode()), rd = pick(info.ready_modes, $("#v-ready").value);
  $("#v-start-hint").textContent = st ? st.hint : "";
  let extra = "";
  if (startMode() === "always" && info.settings) {
    if (info.settings.stt !== "local") extra = " 一直在线时语音会发给所选识别服务，可能产生费用。";
    else extra = " 本机识别未就绪时，若配置了硅基流动 Key，可能回退云端并产生费用。";
  }
  $("#v-start-hint").textContent += extra;
  $("#v-ready-hint").textContent = rd ? rd.hint : "";
}
// 一直在线：窗口开着、她闲着就自动接通；你自己挂了就不再自动接（换设置或者重新打开窗口后才接）
let alwaysTry = 0, alwaysFails = 0;
function syncAlways() {
  if (startMode() !== "always" || voice.on || voiceStarting || chatTransitionPending || chatTransitionUncertain || voiceOperationUncertain || voiceSettingsChecking || voice.userHung || voiceSupportProblem()) return;
  const info = voiceInfo;                          // 接不通的情况（没选模型、语音组件没好）不自动试：不然每次都弹提示、跳到设置
  if (!state || !state.configured || !info || !info.installed || (info.problems || []).length) return;
  if (alwaysFails >= 3) return;                    // 连着三次没接通（麦克风被占……）：先不试了，按“语音”或者换设置再来
  if (Date.now() - alwaysTry < 30000) return;
  alwaysTry = Date.now();
  alwaysFails++;
  startVoice("", "always");
}
setInterval(syncAlways, 10000);
// 你自己挂断（按钮、Esc、空格、快捷键）
function hangUpByUser(by = "key") { voice.userHung = true; stopVoice(true, by); }
// 全局快捷键（hotkey.py）：窗口那边按下 Ctrl+Alt+空格 时调这里
window.yuandaiCall = (how) => {
  if (voice.on) { hangUpByUser(); return "hung"; }
  voice.userHung = false;
  showView("chat");
  startVoice("", how || "hotkey");
  return "call";
};
const HOTKEY = { on: false, why: "" };
function hotkeySetup() {
  const api = window.pywebview && window.pywebview.api;
  if (HOTKEY.on || !api || typeof api.hotkey !== "function") return;
  api.hotkey(true).then((r) => { Object.assign(HOTKEY, r || {}); }).catch(() => {});
}
window.addEventListener("pywebviewready", hotkeySetup);
setTimeout(hotkeySetup, 1500);

function wakeFrame(f) {
  if (!wake.on || voice.on) return;
  let sum = 0;
  for (let i = 0; i < f.length; i++) sum += f[i] * f[i];
  const rms = Math.sqrt(sum / f.length);
  if (!wake.talking) {
    wake.floor = Math.max(0.002, wake.floor * 0.95 + Math.min(rms, wake.floor * 3) * 0.05);   // 环境声慢慢跟上
    wake.pre.push(f);
    if (wake.pre.length > WAKE.preroll) wake.pre.shift();
    if (rms > Math.max(wake.floor * 3, 0.012)) {
      Object.assign(wake, { talking: true, quiet: 0, frames: wake.pre.slice() });
      wake.pre = [];
    }
    return;
  }
  wake.frames.push(f);
  wake.quiet = rms < Math.max(wake.floor * 2, 0.008) ? wake.quiet + 1 : 0;
  if (wake.frames.length > WAKE.maxFrames) {        // 说了很久：在跟别人说话、电视，等安静了再听
    wake.frames = [];
    if (wake.quiet >= WAKE.endQuiet) wake.talking = false;
    return;
  }
  if (wake.quiet < WAKE.endQuiet) return;
  const frames = wake.frames;
  Object.assign(wake, { talking: false, frames: [], quiet: 0 });
  if (frames.length - WAKE.endQuiet - WAKE.preroll >= WAKE.minFrames && !wake.sending) wakeSend(frames);
}

async function wakeSend(frames) {
  const n = frames.reduce((a, f) => a + f.length, 0);
  const pcm = new Int16Array(n);
  let k = 0;
  for (const f of frames) for (let i = 0; i < f.length; i++) pcm[k++] = Math.max(-32768, Math.min(32767, Math.round(f[i] * 32767)));
  wake.sending = true;
  const heardAt = performance.now();               // 喊完名字、安静了一会儿：从这一刻算她多久接起来
  try {
    const r = await fetch("/api/voice/wake", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: pcm.buffer });
    const got = r.ok ? await r.json() : null;
    if (got && got.off) { voiceInfo = await api("/api/voice"); syncWake(); return; }
    if (got && got.wake && wake.on && !voice.on) {
      startVoice(got.rest || "", "wake", heardAt);
      callMark("spotted", performance.now());
      voice.timing.ms.quiet = WAKE.endQuiet * 64;     // 说完以后等了这么久的安静才认（这段不在上面的计时里）
    }
  } catch (_) { /* 网络抖一下：这段不认了 */ }
  finally { wake.sending = false; }
}

setTimeout(async () => {                            // 打开页面一会儿后：开着“喊名字叫醒她”就开始听；一直在线就接通
  if (!voiceInfo) { try { voiceInfo = await api("/api/voice"); } catch (_) { return; } }
  syncWake();
  syncAlways();
}, 3000);
window.addEventListener("pagehide", () => {
  if (!voice.on && !voiceStarting) return;
  const { on, callId: call_id } = voice;
  stopVoice(false);
  if (on) navigator.sendBeacon("/api/voice/hangup", new Blob([JSON.stringify({ by: "page", call_id })], { type: "application/json" }));
});

// ---------- 设置 → 语音对话 ----------
function fillSelect(sel, items, value) {
  sel.innerHTML = "";
  for (const it of items) {
    const o = el("option", "", it.name); o.value = it.id; sel.append(o);
  }
  if (value !== undefined && items.some((it) => it.id === value)) sel.value = value;
}

function keyHint(env) {
  const masked = voiceInfo && voiceInfo.keys[env];
  return masked ? `已保存（${masked}），不改就留空。` + (/SILICONFLOW|GROQ|OPENAI/.test(env) ? "和模型服务里同一家的 Key 是共用的。" : "") : "";
}

// 保存中的字段按编辑版本分别保护：识别和朗读互不清空对方的草稿。
const VOICE_STT_FIELDS = ["v-stt", "v-stt-url", "v-stt-model", "v-stt-key"];
const VOICE_TTS_FIELDS = ["v-tts", "v-tts-url", "v-tts-model", "v-tts-voice-text", "v-tts-key"];
const VOICE_BASIC_FIELDS = ["v-turn-wait", "v-chat-voice", "v-autoplay", "v-start", "v-ready", "v-quality"];
const voiceDraftFields = new Map(); let voiceDraftRevision = 0;
for (const id of [...VOICE_STT_FIELDS, ...VOICE_TTS_FIELDS, ...VOICE_BASIC_FIELDS]) {
  const mark = () => voiceDraftFields.set(id, ++voiceDraftRevision);
  $("#" + id).addEventListener("input", mark);
  $("#" + id).addEventListener("change", mark);
}
function voiceDraftSnapshot(ids) { return new Map(ids.map((id) => [id, voiceDraftFields.get(id)])); }
function clearSavedVoiceDraft(snapshot) {
  for (const [id, revision] of snapshot) if (voiceDraftFields.get(id) === revision) voiceDraftFields.delete(id);
}
function hasVoiceDraft(ids) { return ids.some((id) => voiceDraftFields.has(id)); }
function renderVoiceForm() {
  const info = voiceInfo, s = info.settings;
  if (!voiceInstalling && !voiceInstallUncertain) {
    $("#voice-install").hidden = info.installed;
    $("#voice-install-text").textContent = info.installed ? "" :
      "缺少语音组件：" + info.missing.join("、") + "。安装需下载约 80 MB。";
  }
  if (!voiceDraftFields.has("v-stt")) fillSelect($("#v-stt"), info.stt_providers, s.stt);
  if (!voiceDraftFields.has("v-tts")) fillSelect($("#v-tts"), info.tts_providers, s.tts);
  if (!voiceDraftFields.has("v-stt-url")) $("#v-stt-url").value = s.stt_base_url || "";
  if (!voiceDraftFields.has("v-stt-model")) $("#v-stt-model").value = s.stt_model || "";
  if (!voiceDraftFields.has("v-tts-url")) $("#v-tts-url").value = s.tts_base_url || "";
  if (!voiceDraftFields.has("v-tts-model")) $("#v-tts-model").value = s.tts_model || "";
  if (!voiceDraftFields.has("v-tts-voice-text")) $("#v-tts-voice-text").value = s.tts === "custom" ? (s.tts_voice || "") : "";
  if (!voiceDraftFields.has("v-stt-key")) $("#v-stt-key").value = "";
  if (!voiceDraftFields.has("v-tts-key")) $("#v-tts-key").value = "";
  const waits = info.turn_waits || [];
  if (!voiceDraftFields.has("v-turn-wait")) fillSelect($("#v-turn-wait"), waits, s.turn_wait);
  updateTurnWaitHint();
  if (!voiceDraftFields.has("v-chat-voice")) fillSelect($("#v-chat-voice"), info.chat_voices || [], s.chat_voice);
  updateChatVoiceHint();
  if (!voiceDraftFields.has("v-autoplay")) $("#v-autoplay").checked = s.autoplay !== false;
  if (!voiceDraftFields.has("v-start")) fillSelect($("#v-start"), info.start_modes || [], s.start || (s.wake ? "wake" : "hotkey"));
  if (!voiceDraftFields.has("v-ready")) fillSelect($("#v-ready"), info.ready_modes || [], s.ready || "warm");
  if (!voiceDraftFields.has("v-hangup") && document.activeElement !== $("#v-hangup")) $("#v-hangup").value = (s.hangup_words || []).join("，");
  updateStartHints();
  updateWakeHint();
  const nr = $("#v-note-result");
  if (!nr.dataset.busy) { nr.textContent = info.note_why ? "语音回复不可用：" + info.note_why : ""; nr.className = "test-result " + (info.note_why ? "neg" : ""); }
  if (info.design_example) $("#vd-desc").placeholder = "例如：" + info.design_example;
  if (info.design_line_example) $("#vd-line").placeholder = "例如：" + info.design_line_example;
  if (info.design_count) $("#vd-count").textContent = info.design_count;
  if (!voiceDraftFields.has("v-quality")) fillSelect($("#v-quality"), info.qualities || [], s.tts_quality);
  updateQualityHint();
  $("#v-stt-now").textContent = info.stt_now && info.stt_now !== $("#v-stt").selectedOptions[0]?.textContent ? "当前：" + info.stt_now : "";
  updateVoiceForm();
  updateDesign();
}

function updateQualityHint() {
  const q = ((voiceInfo && voiceInfo.qualities) || []).find((x) => x.id === $("#v-quality").value);
  $("#v-quality-hint").textContent = q && $("#v-tts").value === "local" ? q.hint : "";
}

function updateChatVoiceHint() {
  const w = ((voiceInfo && voiceInfo.chat_voices) || []).find((x) => x.id === $("#v-chat-voice").value);
  $("#v-chat-voice-hint").textContent = w ? w.hint : "";
}
function updateTurnWaitHint() {
  const w = ((voiceInfo && voiceInfo.turn_waits) || []).find((x) => x.id === $("#v-turn-wait").value);
  $("#v-turn-wait-hint").textContent = w ? w.hint : "";
}

// ---------- 挑声音：每个声音点 ▶ 试听（不改设置），喜欢就“用这个” ----------
const PICK_TTS = ["local", "siliconflow", "edge"];          // 更像真人的放前面（本机朗读免费又像真人，放最前）
let pickAudio = null;

function stopPickAudio() {
  if (pickAudio) { pickAudio.pause(); URL.revokeObjectURL(pickAudio.src); pickAudio = null; }
}

async function playPreviewAudio(audio) {
  try {
    const pending = audio.play();
    if (!pending || typeof pending.then !== "function") {
      const err = new Error("播放结果未确认");
      err.unknown = true;
      throw err;
    }
    await pending;
  } catch (e) {
    if (e && e.unknown) throw e;
    const err = new Error(e && e.message ? e.message : "播放未开始");
    err.playback = true;
    throw err;
  }
}

async function playVoice(tts, voiceId, btn, result) {
  stopPickAudio();
  const old = btn.textContent;
  btn.disabled = true; btn.textContent = "…";
  try {
    const r = await fetch("/api/voice/preview", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tts, voice: voiceId }) });
    if (!r.ok) {
      let msg = `试听失败（${r.status}）`;
      try { msg = (await r.json()).detail || msg; } catch (_) { /* ignore */ }
      throw new Error(msg);
    }
    pickAudio = new Audio(URL.createObjectURL(await r.blob()));
    await playPreviewAudio(pickAudio);
    if (result) { result.textContent = ""; result.className = "test-result"; }
  } catch (e) {
    if (result) {
      result.textContent = e.unknown ? `试听结果未确认：${e.message}` : e.playback ? `试听失败：${e.message}` : e.message;
      result.className = `test-result${e.unknown ? "" : " neg"}`;
    }
  } finally { btn.disabled = false; btn.textContent = old; }
}

async function playReferenceAudio(refId) {
  stopPickAudio();
  try {
    const r = await fetch(`/api/voice/design/ref/${encodeURIComponent(refId)}`);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `放不了（${r.status}）`);
    pickAudio = new Audio(URL.createObjectURL(await r.blob()));
    await playPreviewAudio(pickAudio);
  } catch (e) {
    setVoiceResult(e.unknown ? `参考录音结果未确认：${e.message}` : e.playback ? `参考录音播放失败：${e.message}` : e.message,
      e.unknown ? "" : "neg");
  }
}

let localTtsNode = null, remoteHostBaseline = "", remoteHostDirty = false, remoteHostRevision = 0, remoteTtsPending = false, remoteTtsUncertain = false, remoteTtsChecked = false;
const voiceRenameDrafts = new Map(), voiceRenameOrphans = new Set(); let voiceRenameRevision = 0;
const VOICE_PAGE_SIZE = 5, voicePages = new Map();
function updateVoicePages(pid) {
  const box = $("#voice-pick"), rows = [...box.querySelectorAll('.voice-list > .voice-row')], nav = box.querySelector('.voice-pages');
  if (!nav) return;
  const page = Math.min(voicePages.get(pid) || 0, Math.max(0, Math.ceil(rows.length / VOICE_PAGE_SIZE) - 1));
  voicePages.set(pid, page);
  const start = page * VOICE_PAGE_SIZE, end = Math.min(start + VOICE_PAGE_SIZE, rows.length);
  rows.forEach((row, i) => { row.hidden = i < start || i >= end; });
  nav.hidden = rows.length <= VOICE_PAGE_SIZE;
  const drafts = rows.filter(row => row.dataset.draftKey && voiceRenameDrafts.has(row.dataset.draftKey)).length;
  nav.querySelector('[role="status"]').textContent = `${start + 1}–${end} / ${rows.length}` + (drafts ? ` · ${drafts} 个未保存的名称` : '');
  nav.querySelector('[data-page="previous"]').setAttribute('aria-disabled', String(start === 0));
  nav.querySelector('[data-page="next"]').setAttribute('aria-disabled', String(end >= rows.length));
}
const voiceRenameKey = (provider, id) => JSON.stringify([provider, id]);
function renderVoicePick() {
  // 只列上面选中的朗读模型的声音（2026-12-01 他说页面太长：以前三家的声音全摊开）；改名、参考录音、删掉收在“⋯”里
  const info = voiceInfo, box = $("#voice-pick");
  if (!box || !info) return;
  const focused = document.activeElement?.classList?.contains("voice-rename") && box.contains(document.activeElement) ? document.activeElement : null;
  const focusKey = focused?.dataset.draftKey, selection = focused ? [focused.selectionStart, focused.selectionEnd] : null;
  box.innerHTML = "";
  const s = info.settings, pid = $("#v-tts").value;
  const slot = $("#voice-local-slot");
  if (pid === "local") {
    if (!localTtsNode) localTtsNode = localTtsBox();
    if (localTtsNode.parentNode !== slot) slot.append(localTtsNode);
    setTimeout(updateLocalTts, 0);
  } else if (localTtsNode && localTtsNode.parentNode === slot) localTtsNode.remove();
  const voices = info.voices[pid] || [];
  if (!voices.length) return;
  if (!voicePages.has(pid)) {
    const current = s.tts === pid ? voices.findIndex(v => v.id === info.voice_now) : -1;
    voicePages.set(pid, current < 0 ? 0 : Math.floor(current / VOICE_PAGE_SIZE));
  }
  const list = el("div", "voice-list");
  for (const v of voices) {
    const using = s.tts === pid && info.voice_now === v.id;
    const mine = !!(v.custom || v.designed);
    const row = el("div", "voice-row" + (using ? " using" : ""));
    const nameEl = el("span", "voice-name", v.name);
    if (mine) nameEl.append(el("span", "voice-tag", "自定义"));
    if (v.designed && v.line) nameEl.append(el("small", "hint voice-sample-line", `参考文本：${v.line}`));
    row.append(nameEl);
    const play = el("button", "ghost small", "▶"); play.type = "button";
    play.title = v.designed && v.line ? "试听自定义文本" : "试听音色";
    play.setAttribute("aria-label", `试听 ${v.name}`);
    play.addEventListener("click", () => playVoice(pid, v.id, play, $("#v-result")));
    const actions = el("div", "voice-actions");
    actions.append(play);
    row.append(actions);
    if (using) actions.append(el("span", "voice-using", "当前使用"));
    else {
      const use = el("button", "primary small", "使用"); use.type = "button";
      use.addEventListener("click", async () => {
        const snapshot = voiceDraftSnapshot(["v-tts"]);
        try {
          const r = await queueVoiceOperation(async () => {
            const result = await api("/api/voice/use", { tts: pid, voice: v.id });
            voiceInfo = result.voice;
            return result;
          });
          clearSavedVoiceDraft(snapshot);
          renderVoiceForm();
          setVoiceResult(`已切换为 ${v.name}。` + (r.voice.problems[0] || ""),
            r.voice.problems.length ? "warn" : "ok");
        } catch (e) { setVoiceResult(e.message, "neg"); }
      });
      actions.append(use);
    }
    if (mine) {
      const draftKey = voiceRenameKey(pid, v.id);
      row.dataset.draftKey = draftKey;
      const moreBtn = el("button", "ghost small", "⋯"); moreBtn.type = "button"; moreBtn.title = "改名、删掉"; moreBtn.setAttribute("aria-label", `${v.name}的更多操作`);
      const more = el("div", "voice-more"); more.hidden = !voiceRenameDrafts.has(draftKey) && focusKey !== draftKey;
      moreBtn.addEventListener("click", () => { more.hidden = !more.hidden; });
      actions.append(moreBtn);
      const input = el("input", "voice-rename"); input.value = voiceRenameDrafts.get(draftKey)?.value ?? v.name; input.maxLength = 30; input.placeholder = "新名字"; input.dataset.draftKey = draftKey; input.disabled = !!voiceSavesPending;
      input.addEventListener("input", () => {
        if (input.value === v.name) voiceRenameDrafts.delete(draftKey);
        else voiceRenameDrafts.set(draftKey, { value: input.value, revision: ++voiceRenameRevision });
        updateVoicePages(pid);
      });
      const ren = el("button", "small voice-rename-action", "改名"); ren.type = "button";
      ren.disabled = !!voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking;
      const doRename = async () => {
        const name = input.value.trim();
        if (!name || name === v.name || voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking || voiceDesignPending || voiceClonePending) return;
        const revision = voiceRenameDrafts.get(draftKey)?.revision;
        try {
          const r = await queueVoiceOperation(async () => {
            const result = await api("/api/voice/rename", { tts: pid, voice: v.id, name }, undefined, 15000);
            if (!result || !result.voice || !result.voice.settings || !result.voice.voices) throw new Error("状态不完整");
            voiceInfo = result.voice; return result;
          });
          if (voiceRenameDrafts.get(draftKey)?.revision === revision) voiceRenameDrafts.delete(draftKey);
          renderVoiceForm(); setVoiceResult(voiceRenameDrafts.has(draftKey) ? `已改为“${name}”；新的名称草稿还未保存。` : `已改为“${name}”。`, "ok");
        } catch (e) { setVoiceResult(e.message, "neg"); }
      };
      ren.addEventListener("click", doRename);
      input.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); doRename(); } });
      more.append(input, ren);
      if (v.designed) {
        // 参考录音原样放：VoxCPM2 照你的描述、念你写的那句话录的就是这一段（她每句话都照着它的声音说）
        const raw = el("button", "ghost small", "▶ 参考录音"); raw.type = "button";
        raw.addEventListener("click", () => playReferenceAudio(v.id.split(":")[1]));
        more.append(raw);
      }
      const del = el("button", "ghost small voice-delete-action", "删掉"); del.type = "button";
      del.disabled = !!voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking;
      del.addEventListener("click", async () => {
        if (voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking || voiceDesignPending || voiceClonePending) return;
        if (!confirm(`删掉“${v.name}”这个声音？${voiceRenameDrafts.has(draftKey) ? "尚未保存的名称草稿也会丢弃。" : ""}`)) return;
        try {
          await queueVoiceOperation(async () => {
            const result = await api(v.designed ? "/api/voice/design/delete" : "/api/voice/clone/delete", { tts: pid, voice: v.id }, undefined, 120000);
            if (!result || !result.voice || !result.voice.settings || !result.voice.voices) throw new Error("状态不完整");
            voiceInfo = result.voice; return result;
          });
          voiceRenameDrafts.delete(draftKey); renderVoiceForm(); setVoiceResult(`删掉了“${v.name}”。`, "ok");
        } catch (e) { setVoiceResult(e.message, "neg"); }
      });
      more.append(del);
      if (v.designed) more.append(el("small", "hint", "你的描述：" + v.desc + (v.style ? "；每句话的语气：" + v.style : "")));
      row.append(more);
    }
    list.append(row);
  }
  const nav = el('nav', 'mem-pages voice-pages'); nav.setAttribute('aria-label', '声音列表翻页');
  const previous = el('button', 'ghost small', '上一页'), next = el('button', 'ghost small', '下一页'), status = el('span', 'hint');
  previous.type = next.type = 'button'; previous.dataset.page = 'previous'; next.dataset.page = 'next';
  status.setAttribute('role', 'status'); status.setAttribute('aria-live', 'polite');
  nav.append(previous, status, next);
  nav.addEventListener('click', event => {
    const button = event.target.closest('button[data-page]');
    if (!button || button.getAttribute('aria-disabled') === 'true') return;
    voicePages.set(pid, (voicePages.get(pid) || 0) + (button.dataset.page === 'next' ? 1 : -1));
    updateVoicePages(pid);
  });
  box.append(nav, list);
  if (focusKey) {
    const index = [...list.children].findIndex(row => row.dataset.draftKey === focusKey);
    if (index >= 0) voicePages.set(pid, Math.floor(index / VOICE_PAGE_SIZE));
  }
  updateVoicePages(pid);
  if (focusKey) {
    const restored = [...box.querySelectorAll(".voice-rename")].find(e => e.dataset.draftKey === focusKey);
    if (restored) { restored.focus({ preventScroll: true }); restored.setSelectionRange(...selection); }
  }
}

// 本机朗读（VoxCPM2，在这台电脑的显卡上跑）：第一次要下载模型、做她的声音，这里显示进度
let localTtsTimer = null;
function localTtsText(info) {
  const t = info.local_tts || {}, job = t.job || {}, models = t.models || {};
  // 装好没有由后端判断（引擎够新、模型下完、至少一个能用的声音）：以前按“预设声音有 3 个”，12-03 预设只剩一个，装好了也一直让准备
  const all = t.ready !== undefined ? !!t.ready : Object.values(models).every((m) => m.downloaded) && (t.voices || []).length >= 1;
  const rm = t.remote || {};
  if (rm.on && !job.running) {
    if (!rm.ok) return { msg: "朗读服务器不可用，暂用 Edge 朗读。" + (rm.error || "") };
    if (!all) return { msg: "已连接朗读服务器，还需生成参考声音。", btn: true };
    return { msg: "✓ 朗读在服务器 " + rm.host + " 上（本机不占显存）。" + (rm.call_ok ? "" : rm.call_why + "。") };
  }
  if (job.running) return { msg: (job.progress || "正在准备…") + "（准备好之前，打电话先用 Edge 朗读）", busy: true };
  if (!all) {
    const step = !t.engine_ok ? "需要下载朗读引擎" + (t.models_ok ? "。" : "和模型。")
      : t.models_ok ? "模型已下载，还需生成参考声音。" : "首次使用需下载模型并生成参考声音。";
    return {msg:[job.error, t.engine_why, step].filter(Boolean).join(" "), btn:true};
  }
  if (t.running && info.settings.tts === "local" && info.tts_instead) return { msg: "正在加载声音…", busy: true };
  if (info.settings.tts === "local" && info.tts_instead) return { msg: "暂用 Edge 朗读：" + info.tts_instead + (t.error ? "（" + t.error + "）" : "") };
  return { msg: t.running ? "本机朗读已就绪。" : "首次试听需要加载模型，约需半分钟。" };
}
function localTtsBox() {
  const box = el("div", "voice-local"), text = el("small", "hint"), btn = el("button", "small", "");
  box.id = "v-tts-local"; text.id = "v-tts-local-text"; btn.type = "button"; btn.id = "v-tts-local-btn";
  box.append(text, btn, remoteTtsBox());
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try { const r = await api("/api/voice/local-tts", {}); voiceInfo = r.voice; updateLocalTts(); }
    catch (e) { text.textContent = e.message; }
    finally { btn.disabled = false; }
  });
  setTimeout(updateLocalTts, 0);
  return box;
}
function updateLocalTts() {
  const text = $("#v-tts-local-text"), btn = $("#v-tts-local-btn");
  clearTimeout(localTtsTimer);
  if (!text || !voiceInfo) return;
  const t = voiceInfo.local_tts || {}, job = t.job || {}, r = localTtsText(voiceInfo);
  text.textContent = r.msg;
  btn.hidden = !r.btn;
  btn.textContent = job.error ? "重试" : t.remote?.on ? "在服务器生成声音" : t.models_ok ? (t.engine_ok ? "生成参考声音" : "准备朗读引擎") : `准备本机朗读（约 ${t.size_gb || 4} GB）`;
  updateRemoteTts(t.remote || {});
  if (r.busy) localTtsTimer = setTimeout(async () => {
    const was = !!job.running;
    try { voiceInfo = await api("/api/voice"); } catch (_e) { /* 下次再看 */ }
    if (was && !((voiceInfo.local_tts || {}).job || {}).running) renderVoiceForm();   // 准备完了：整个列表刷新
    else updateLocalTts();
  }, 2000);
}

// 远程朗读使用自备服务器；网络、费用和声音数据由用户核对。
function remoteTtsBox() {
  const box = el("details", "voice-remote"), sum = el("summary", "", "远程朗读（使用自备服务器）");
  box.id = "v-tts-remote";
  const notice = el("p", "hint", "朗读文字和参考声音会发送到服务器。云服务的费用、免费额度与验证要求以服务商为准；请使用可信服务器并妥善保管脚本和密钥。");
  notice.id = "v-remote-notice";
  const steps = el("ol", "hint");
  for (const s of [
    "准备 Ubuntu 24.04 服务器。甲骨文云可尝试 Ampere 4 核、24 GB 配置；先核对当前价格、额度和可用性。",
    "点“生成安装脚本”，在创建实例时填入初始化脚本，或通过 SSH 使用 sudo bash 运行。脚本会下载引擎和约 3.6 GB 的模型，安装时间取决于网络和服务器。",
    "在服务器防火墙及云端安全列表中允许 TCP 8443 入站。若公网 IP 固定，优先只允许该地址；向所有地址（0.0.0.0/0）开放会增加暴露风险。",
    "填写服务器地址并连接。连接后会测速；太慢时通话改用 Edge，语音条仍可使用服务器。",
  ]) steps.append(el("li", "", s));
  const status = el("small", "hint"); status.id = "v-remote-status"; status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
  const mk = el("button", "small", "生成安装脚本"), cp = el("button", "small", "复制脚本"), renew = el("button", "small", "换一套密码");
  const script = document.createElement("textarea"); script.id = "v-remote-script"; script.readOnly = true; script.rows = 6; script.hidden = true;
  cp.hidden = true; renew.hidden = true;
  const host = document.createElement("input"); host.id = "v-remote-host"; host.placeholder = "服务器公网 IP，例如 140.238.1.2";
  host.setAttribute("aria-label", "朗读服务器公网 IP"); host.setAttribute("aria-describedby", "v-remote-notice");
  host.addEventListener("input", () => { remoteHostRevision++; remoteHostDirty = host.value !== remoteHostBaseline; });
  const go = el("button", "small", "连接"), speed = el("button", "small", "测速度"), off = el("button", "small", "不用服务器了");
  go.id = "v-remote-go"; speed.id = "v-remote-speed"; off.id = "v-remote-off"; mk.id = "v-remote-make";
  const row1 = el("div", "row"), row2 = el("div", "row");
  row1.append(mk, cp, renew); row2.append(host, go, speed, off);
  const check = el("button", "small", "重新读取服务器设置"), acknowledge = el("button", "small", "已核对，继续操作");
  check.type = acknowledge.type = "button"; check.id = "v-remote-check"; acknowledge.id = "v-remote-ack";
  box.append(sum, notice, steps, row1, script, row2, status, check, acknowledge);
  const syncControls = () => {
    for (const button of [mk, cp, renew, go, speed, off]) button.disabled = remoteTtsPending || remoteTtsUncertain;
    check.hidden = acknowledge.hidden = !remoteTtsUncertain;
    check.disabled = remoteTtsPending;
    acknowledge.disabled = remoteTtsPending || !remoteTtsChecked;
  };
  check.addEventListener("click", async () => {
    if (remoteTtsPending) return;
    remoteTtsPending = true; syncControls();
    try {
      const r = await api("/api/voice/remote");
      remoteTtsChecked = true;
      if (!remoteHostDirty) { remoteHostBaseline = r.host || ""; host.value = remoteHostBaseline; }
      status.textContent = `当前地址：${r.host || "未连接"}；脚本${r.made ? "已生成" : "未生成"}。请核对服务器上实际安装的密码及连接情况；旧请求仍可能迟到。`;
    } catch (e) { status.textContent = "读取失败：" + e.message; }
    finally { remoteTtsPending = false; syncControls(); }
  });
  acknowledge.addEventListener("click", () => {
    if (!remoteTtsChecked || remoteTtsPending) return;
    remoteTtsUncertain = false; remoteTtsChecked = false; status.textContent = "已核对，请按需重新显示脚本或操作。"; syncControls();
  });
  syncControls();
  const run = async (b, fn) => {
    if (remoteTtsPending || remoteTtsUncertain) return;
    remoteTtsPending = true;
    syncControls();
    status.textContent = "…";
    try { await fn(); } catch (e) {
      remoteTtsUncertain = true; remoteTtsChecked = false;
      script.value = ""; script.hidden = true; cp.hidden = true; renew.hidden = true;
      status.textContent = "结果未确认：" + e.message + "。请重新读取并核对；旧请求仍可能迟到。";
    } finally { remoteTtsPending = false; syncControls(); }
  };
  const getScript = async (fresh) => {
    if (fresh && !confirm("换一套密码后，服务器上要重新运行一次新脚本才能用。确定吗？")) return;
    const r = await api("/api/voice/remote/script", { new: !!fresh });
    script.value = r.script; script.hidden = false; cp.hidden = false; renew.hidden = false;
    status.textContent = "脚本里带着这台服务器专用的密码，只给自己用，别发给别人。";
  };
  const refresh = async (r) => {
    try { voiceInfo = await api("/api/voice"); } catch (_e) { /* 下次再看 */ }
    status.textContent = "";
    renderVoiceForm();
    updateLocalTts();
    if (r && r.speed_error) status.textContent = r.speed_error;
    box.open = true;
  };
  mk.addEventListener("click", () => run(mk, () => getScript(false)));
  renew.addEventListener("click", () => run(renew, () => getScript(true)));
  cp.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(script.value); status.textContent = "已复制"; }
    catch (_e) { script.select(); status.textContent = document.execCommand("copy") ? "已复制" : "请手动复制选中的内容"; }
  });
  go.addEventListener("click", () => run(go, async () => {
    const value = host.value, revision = remoteHostRevision;
    status.textContent = "正在连接、测速度（CPU 合成一句话要几秒到一分钟）…";
    const result = await api("/api/voice/remote/connect", { host: value });
    remoteHostBaseline = result.host || value;
    if (revision === remoteHostRevision) host.value = remoteHostBaseline;
    remoteHostDirty = host.value !== remoteHostBaseline;
    await refresh(result);
    if (remoteHostDirty) status.textContent += " 新输入的地址还未连接。";
  }));
  speed.addEventListener("click", () => run(speed, async () => {
    status.textContent = "正在测速度…";
    await refresh(await api("/api/voice/remote/speed", {}));
  }));
  off.addEventListener("click", () => run(off, async () => {
    const revision = remoteHostRevision;
    await api("/api/voice/remote/off", {});
    remoteHostBaseline = "";
    if (revision === remoteHostRevision && !remoteHostDirty) host.value = "";
    remoteHostDirty = host.value !== remoteHostBaseline;
    await refresh();
  }));
  return box;
}
function updateRemoteTts(rm) {
  const status = $("#v-remote-status"), host = $("#v-remote-host");
  if (!status) return;
  if (host && !remoteHostDirty && !remoteTtsPending) {
    remoteHostBaseline = rm.host || ""; host.value = remoteHostBaseline;
  }
  $("#v-remote-speed").hidden = !rm.on; $("#v-remote-off").hidden = !rm.on;
  $("#v-remote-make").textContent = rm.made ? "显示安装脚本" : "生成安装脚本";
  if (rm.on && !$("#v-tts-remote").open) $("#v-tts-remote").open = true;
  if (status.textContent && status.textContent !== "…") return;
  if (!rm.on) status.textContent = rm.made ? "脚本生成过了：服务器装好后把 IP 填上。" : "";
  else if (!rm.ok) status.textContent = rm.error || "连不上";
  else status.textContent = "✓ 已连上 " + rm.host + "。" +
    (rm.call_ok ? `说 1 秒话要合成 ${rm.rtf} 秒，打电话也用它。` : rm.call_why + "。");
}

// 生成表单不是设置：只保护尚未提交的输入和正在处理的录音，不把已接受的描述永久视为草稿。
function voiceDesignForm() {
  return { desc: $("#vd-desc").value, name: $("#vd-name").value, line: $("#vd-line").value,
    use_style: $("#vd-use-style").checked, style: $("#vd-style").value };
}
const emptyVoiceDesign = JSON.stringify({ desc: "", name: "", line: "", use_style: true, style: "" });
let submittedVoiceDesign = emptyVoiceDesign, voiceDesignPending = false, voiceClonePending = false;
let voiceDesignUncertain = false, voiceDesignChecking = false, voiceDesignChecked = false;
let voiceCloneUncertain = false, voiceCloneChecking = false, voiceCloneChecked = false;
const voiceCloneRevisions = { "vc-file": 0, "vc-name": 0, "vc-text": 0 };
for (const id of Object.keys(voiceCloneRevisions)) {
  const mark = () => { voiceCloneRevisions[id]++; };
  $("#" + id).addEventListener("input", mark);
  $("#" + id).addEventListener("change", mark);
}
function hasVoiceCreationDraft() {
  const design = JSON.stringify(voiceDesignForm());
  return voiceDesignPending || voiceClonePending || voiceDesignUncertain || voiceDesignChecking || voiceCloneUncertain || voiceCloneChecking || (design !== emptyVoiceDesign && design !== submittedVoiceDesign) ||
    !!($("#vc-file").files.length || $("#vc-name").value || $("#vc-text").value);
}

// 用一句话描述做她的声音（本机 VoxCPM2，免费）：后台做，做好了出现在上面的列表里
let designTimer = null, designWas = false;
function updateDesign() {
  const d = (voiceInfo && voiceInfo.design) || {}, res = $("#vd-result"), btn = $("#vd-make");
  clearTimeout(designTimer);
  btn.disabled = !!d.running || voiceDesignPending || voiceDesignUncertain || voiceDesignChecking;
  if (voiceDesignUncertain || voiceDesignChecking) return;
  if (d.running) {
    designWas = true;
    res.textContent = (d.progress || "正在做") + "（本机 VoxCPM2，每个半分钟到两分钟）…"; res.className = "test-result";
    designTimer = setTimeout(async () => {
      if (voiceDesignUncertain || voiceDesignPending || voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking) return;
      const revision = voiceSettingsRevision;
      try {
        const info = await api("/api/voice");
        if (voiceDesignUncertain || voiceDesignPending || voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking || revision !== voiceSettingsRevision) return;
        voiceInfo = info;
      } catch (_e) { /* 下次再看 */ }
      if (!(voiceInfo.design || {}).running) renderVoiceForm(); else updateDesign();
    }, 2000);
    return;
  }
  if (!designWas) return;
  designWas = false;
  if (d.done) {
    res.textContent = [`已生成 ${d.made || 1} 个声音，可在列表顶部试听。`, d.error, d.note].filter(Boolean).join(" ");
    res.className = "test-result ok";
  } else if (d.error) { res.textContent = d.error; res.className = "test-result neg"; }
}
function voiceCreationControls() {
  $("#vd-make").disabled = voiceDesignPending || voiceDesignUncertain || voiceDesignChecking || !!(voiceInfo && voiceInfo.design && voiceInfo.design.running);
  $("#vd-check").hidden = !voiceDesignUncertain;
  $("#vd-check").disabled = voiceDesignPending || voiceDesignChecking;
  $("#vd-reviewed").hidden = !voiceDesignUncertain;
  $("#vd-reviewed").disabled = !voiceDesignChecked || voiceDesignChecking || voiceDesignPending;
  $("#vc-make").disabled = voiceClonePending || voiceCloneUncertain || voiceCloneChecking;
  $("#vc-check").hidden = !voiceCloneUncertain;
  $("#vc-check").disabled = voiceClonePending || voiceCloneChecking;
  $("#vc-reviewed").hidden = !voiceCloneUncertain;
  $("#vc-reviewed").disabled = !voiceCloneChecked || voiceCloneChecking || voiceClonePending;
}
async function checkVoiceCreation(kind) {
  const design = kind === "design";
  if (design ? (!voiceDesignUncertain || voiceDesignPending || voiceDesignChecking) : (!voiceCloneUncertain || voiceClonePending || voiceCloneChecking)) return;
  if (design) voiceDesignChecking = true; else voiceCloneChecking = true;
  voiceCreationControls();
  const result = $(design ? "#vd-result" : "#vc-result");
  try {
    const info = await api("/api/voice", undefined, undefined, 15000);
    if (!info || !info.voices || !Array.isArray(info.voices[design ? "local" : "siliconflow"]) || (design && (!info.design || typeof info.design.running !== "boolean"))) throw new Error("状态不完整");
    const voices = info.voices[design ? "local" : "siliconflow"].filter(v => design ? v.designed : v.custom);
    const names = voices.map(v => v.name || v.id).join("、") || "无";
    if (design) { voiceDesignChecked = !info.design.running; if (voiceInfo) voiceInfo.design = info.design; }
    else voiceCloneChecked = true;
    result.textContent = `此刻${design && info.design.running ? "仍在制作；" : ""}声音列表：${names}。输入仍保留；之前的请求可能稍后完成，请核对后再决定是否重试。`;
  } catch (_) {
    if (design) voiceDesignChecked = false; else voiceCloneChecked = false;
    result.textContent = "读取失败，制作结果仍未确认，请稍后重试。";
  } finally {
    if (design) voiceDesignChecking = false; else voiceCloneChecking = false;
    voiceCreationControls();
  }
}
$("#vd-check").addEventListener("click", () => checkVoiceCreation("design"));
$("#vc-check").addEventListener("click", () => checkVoiceCreation("clone"));
$("#vd-reviewed").addEventListener("click", () => {
  if (!voiceDesignUncertain || !voiceDesignChecked || voiceDesignChecking || voiceDesignPending) return;
  voiceDesignUncertain = false; voiceDesignChecked = false; voiceCreationControls();
  $("#vd-result").textContent = "请根据已检查的状态决定是否再做；之前的请求仍可能继续。";
});
$("#vc-reviewed").addEventListener("click", () => {
  if (!voiceCloneUncertain || !voiceCloneChecked || voiceCloneChecking || voiceClonePending) return;
  voiceCloneUncertain = false; voiceCloneChecked = false; voiceCreationControls();
  $("#vc-result").textContent = "请根据已检查的声音列表决定是否再做；之前的请求仍可能继续。";
});
$("#vd-use-style").addEventListener("change", () => { $("#vd-style-field").hidden = !$("#vd-use-style").checked; });
$("#vd-make").addEventListener("click", async () => {
  if (voiceDesignPending || voiceDesignUncertain || voiceDesignChecking) return;
  if (voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking) { $("#vd-result").textContent = "请先确认语音设置操作后再制作声音。"; return; }
  const res = $("#vd-result"), desc = $("#vd-desc").value.trim();
  if (!desc) { res.textContent = "请输入音色描述"; res.className = "test-result warn"; return; }
  const submitted = voiceDesignForm();
  $("#vd-make").disabled = true; voiceDesignPending = true;
  try {
    const r = await api("/api/voice/design", {
      desc, name: submitted.name.trim(), line: submitted.line.trim(),
      use_style: submitted.use_style, style: submitted.style.trim(),
    }, undefined, 15000);
    if (!r || !r.voice || !r.voice.design || typeof r.voice.design.running !== "boolean") throw new Error("状态不完整");
    submittedVoiceDesign = JSON.stringify(submitted);
    voiceInfo = r.voice; designWas = true; updateDesign();
  } catch (_) {
    voiceDesignUncertain = true; voiceDesignChecked = false; clearTimeout(designTimer);
    res.textContent = "制作结果未确认，请先检查声音制作状态；之前的请求可能仍在处理。"; res.className = "test-result neg";
  } finally { voiceDesignPending = false; voiceCreationControls(); }
});
// 设置接口是整份覆盖，按用户操作顺序提交，并在发送时以最新已确认的服务配置为底。
let voiceSaveQueue = Promise.resolve(), voiceSavesPending = 0, voiceOperationUncertain = false, voiceSettingsChecking = false, voiceSettingsRevision = 0;
function voiceSettingsControls() {
  $("#voice-settings-feedback").hidden = !voiceOperationUncertain && !voiceRenameOrphans.size;
  $("#voice-orphan-discard").hidden = !voiceRenameOrphans.size;
  $("#voice-orphan-discard").disabled = !!voiceSavesPending || voiceSettingsChecking || voiceOperationUncertain;
  $("#voice-settings-check").hidden = !voiceOperationUncertain;
  $("#voice-settings-check").disabled = !!voiceSavesPending || voiceSettingsChecking;
  document.querySelectorAll(".voice-rename-action, .voice-delete-action").forEach(b => { b.disabled = !!voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking; });
  document.querySelectorAll(".voice-rename").forEach(input => { input.disabled = !!voiceSavesPending; });
}
function queueVoiceOperation(operation) {
  if (voiceOperationUncertain || voiceSettingsChecking) return Promise.reject(new Error("上次语音设置结果未确认，请先重新读取。"));
  voiceSavesPending++; voiceSettingsRevision++; voiceSettingsControls();
  const pending = voiceSaveQueue.then(async () => {
    if (voiceOperationUncertain) throw new Error("之前的操作结果未确认，排队的修改没有发送。请先重新读取。");
    try { return await operation(); }
    catch (_) {
      voiceOperationUncertain = true; stopWake();
      $("#voice-settings-status").textContent = "语音设置或声音操作结果未确认，输入仍保留。请重新读取并核对；先前请求可能稍后生效。";
      throw new Error("语音设置结果未确认，请先重新读取并核对。");
    }
  }).finally(() => { voiceSavesPending--; voiceSettingsControls(); });
  voiceSaveQueue = pending.catch(() => {});
  return pending;
}
$("#voice-settings-check").addEventListener("click", async () => {
  if (!voiceOperationUncertain || voiceSavesPending || voiceSettingsChecking) return;
  voiceSettingsChecking = true; voiceSettingsRevision++; voiceSettingsControls();
  try {
    const info = await api("/api/voice", undefined, undefined, 15000);
    if (!info || !info.settings || typeof info.settings.stt !== "string" || typeof info.settings.tts !== "string" || !info.keys || !info.voices || !Array.isArray(info.problems)) throw new Error("状态不完整");
    voiceInfo = info; voiceOperationUncertain = false;
    const s = info.settings;
    const mine = Object.values(info.voices || {}).flat().filter(v => v.custom || v.designed).map(v => v.name || v.id);
    voiceRenameOrphans.clear();
    for (const key of voiceRenameDrafts.keys()) {
      const [provider, id] = JSON.parse(key);
      if (!(info.voices[provider] || []).some(v => v.id === id)) voiceRenameOrphans.add(key);
    }
    const renameDrafts = [...voiceRenameDrafts.values()].map(d => d.value);
    $("#voice-settings-status").textContent = `此刻识别：${s.stt}，地址 ${s.stt_base_url || "默认"}，模型 ${s.stt_model || "默认"}；朗读：${s.tts}，地址 ${s.tts_base_url || "默认"}，模型 ${s.tts_model || "默认"}，声音 ${s.tts_voice || "默认"}；等待 ${s.turn_wait}，语音条 ${s.chat_voice}，自动播放 ${s.autoplay ? "开" : "关"}，接通 ${s.start}，就绪 ${s.ready}，细度 ${s.tts_quality}，挂断口令 ${(s.hangup_words || []).join("、") || "无"}。Key 只显示掩码，不能确认明文。自制声音：${mine.join("、") || "无"}。${renameDrafts.length ? `未提交的名称草稿：${renameDrafts.join("、")}。` : ""}输入仍保留；先前请求可能稍后生效，请核对后再操作。`;
    renderVoiceForm();
    $("#voice-settings-feedback").hidden = false;
  } catch (_) { voiceOperationUncertain = true; $("#voice-settings-status").textContent = "读取失败，语音设置仍未确认，请稍后重试。"; }
  finally {
    voiceSettingsChecking = false; voiceSettingsControls();
    if (!voiceOperationUncertain) $("#voice-settings-feedback").hidden = false;
  }
});
$("#voice-orphan-discard").addEventListener("click", () => {
  if (!voiceRenameOrphans.size || voiceSavesPending || voiceSettingsChecking || voiceOperationUncertain) return;
  if (!confirm("放弃已不存在声音的名称草稿？")) return;
  for (const key of voiceRenameOrphans) voiceRenameDrafts.delete(key);
  voiceRenameOrphans.clear(); voiceSettingsControls();
});
function queueVoiceSettings(body, providerFields = {}) {
  const basicSnapshot = voiceDraftSnapshot(VOICE_BASIC_FIELDS);
  const basicValues = { "v-turn-wait": body.turn_wait, "v-chat-voice": body.chat_voice, "v-autoplay": body.autoplay,
    "v-start": body.start, "v-ready": body.ready, "v-quality": body.tts_quality };
  for (const id of VOICE_BASIC_FIELDS) {
    const current = id === "v-autoplay" ? $("#" + id).checked : $("#" + id).value;
    if (basicValues[id] !== current) basicSnapshot.delete(id);
  }
  return queueVoiceOperation(async () => {
    const s = voiceInfo.settings;
    const r = await api("/api/voice/settings", { ...body,
      stt: s.stt, stt_base_url: s.stt_base_url || "", stt_model: s.stt_model || "",
      tts: s.tts, tts_voice: s.tts_voice || "", tts_base_url: s.tts_base_url || "", tts_model: s.tts_model || "",
      ...providerFields }, undefined, 15000);
    if (!r || !r.voice || !r.voice.settings) throw new Error("语音状态不完整");
    voiceInfo = r.voice; clearSavedVoiceDraft(basicSnapshot);
    return r;
  });
}
async function saveChatVoice(msg, over = {}, resultId = "v-chat-result") {
  try {
    await queueVoiceSettings(settingsBody(over));
    setVoiceResult(msg, "ok", resultId); return true;
  } catch (e) { setVoiceResult(e.message, "neg", resultId); return false; }
}
$("#v-note-test").addEventListener("click", async () => {
  const btn = $("#v-note-test"), res = $("#v-note-result");
  btn.disabled = true; res.dataset.busy = "1"; res.textContent = "正在生成试听语音…"; res.className = "test-result";
  try {
    const r = await api("/api/voice/note-test", {});
    if (!r.ok) { res.textContent = "没录成：" + r.error; res.className = "test-result neg"; return; }
    try { await playPreviewAudio(new Audio("/api/media/" + r.file)); }
    catch (e) {
      res.textContent = `已生成试听语音，但${e.unknown ? "播放结果未确认" : "播放失败"}：${e.message}`;
      res.className = e.unknown ? "test-result" : "test-result neg";
      return;
    }
    res.textContent = `已生成试听语音（${r.seconds} 秒）`; res.className = "test-result ok";
  } catch (e) { res.textContent = "没录成：" + e.message; res.className = "test-result neg"; }
  finally { btn.disabled = false; delete res.dataset.busy; }
});
$("#v-chat-voice").addEventListener("change", () => {
  updateChatVoiceHint();
  saveChatVoice("已保存，下次回复生效。");
});
$("#v-autoplay").addEventListener("change", () => saveChatVoice($("#v-autoplay").checked ? "已开启自动播放。" : "已关闭自动播放。", {}, "v-autoplay-result"));
$("#v-start").addEventListener("change", async () => {
  const m = startMode();
  if (m !== "hotkey") await wakeUnlock();           // 这次点击就是用户手势：声音处理可以马上开始
  updateStartHints();
  const saved = await saveChatVoice("启动方式已保存。", {}, "v-start-result");
  if (!saved) return;
  voice.userHung = false; alwaysFails = 0;
  syncWake();
  syncAlways();
});
$("#v-ready").addEventListener("change", () => {
  updateStartHints();
  saveChatVoice($("#v-ready").value === "free" ? "十分钟不用语音后卸载模型。" : "语音模型将保持驻留。", {}, "v-ready-result");
});
let hangupSavingRevision = null;
function hangupStatus(text, cls = "") {
  const result = $("#v-hangup-result");
  result.textContent = text; result.className = "test-result " + cls;
}
$("#v-hangup").addEventListener("input", () => {
  voiceDraftFields.set("v-hangup", ++voiceDraftRevision);
  $("#v-hangup-save").hidden = false;
  hangupStatus("口令尚未保存。", "warn");
});
async function saveHangupWords() {
  const revision = voiceDraftFields.get("v-hangup");
  if (revision === undefined || revision === hangupSavingRevision) return;
  const words = $("#v-hangup").value.split(/[,，、;；\s]+/).map((w) => w.trim()).filter(Boolean);
  const snapshot = voiceDraftSnapshot(["v-hangup"]);
  hangupSavingRevision = revision;
  hangupStatus("正在保存口令…");
  try {
    await queueVoiceSettings(settingsBody({ hangup_words: words }));
    clearSavedVoiceDraft(snapshot);
    if (!voiceDraftFields.has("v-hangup")) {
      $("#v-hangup-save").hidden = true;
      hangupStatus(words.length ? "挂断口令已保存。" : "已关闭挂断口令。", "ok");
    }
  } catch (e) {
    if (voiceDraftFields.get("v-hangup") === revision) hangupStatus("保存结果未确认，口令草稿已保留：" + e.message, "neg");
  } finally {
    if (hangupSavingRevision === revision) hangupSavingRevision = null;
  }
}
$("#v-hangup").addEventListener("change", saveHangupWords);
$("#v-hangup-save").addEventListener("click", saveHangupWords);
$("#v-quality").addEventListener("change", () => {
  updateQualityHint();
  saveChatVoice("朗读精度已保存，下次朗读生效。", {}, "v-result");
});
$("#v-turn-wait").addEventListener("change", async () => {
  updateTurnWaitHint();
  try {
    await queueVoiceSettings(settingsBody());
    setVoiceResult("已保存，下次通话生效。", "ok", "v-turn-wait-result");
  } catch (e) { setVoiceResult(e.message, "neg", "v-turn-wait-result"); }
});

$("#vc-make").addEventListener("click", async () => {
  if (voiceClonePending || voiceCloneUncertain || voiceCloneChecking) return;
  if (voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking) { $("#vc-result").textContent = "请先确认语音设置操作后再制作声音。"; return; }
  const file = $("#vc-file").files[0], res = $("#vc-result"), btn = $("#vc-make");
  if (!file) { res.textContent = "先选一个声音文件。"; res.className = "test-result warn"; return; }
  const revision = { ...voiceCloneRevisions }, name = $("#vc-name").value.trim(), text = $("#vc-text").value.trim();
  btn.disabled = true; voiceClonePending = true; res.textContent = "正在上传录音并创建音色…"; res.className = "test-result";
  let sent = false;
  try {
    const audio = await new Promise((ok, bad) => {
      const fr = new FileReader(); fr.onload = () => ok(fr.result); fr.onerror = () => bad(new Error("读不了这个文件")); fr.readAsDataURL(file);
    });
    sent = true;
    const r = await api("/api/voice/clone", { name, text, audio }, undefined, 120000);
    if (!r || !r.voice || typeof r.name !== "string" || typeof r.text !== "string") throw new Error("结果不完整");
    voiceInfo = r.voice; renderVoiceForm();
    res.textContent = `已创建音色“${r.name}”。${r.cut ? "录音已截取，" : ""}使用 ${r.secs} 秒。录音原文：${r.text}`;
    res.className = "test-result ok";
    for (const id of Object.keys(revision)) if (voiceCloneRevisions[id] === revision[id]) $("#" + id).value = "";
    if ($("#vc-file").files.length || $("#vc-name").value || $("#vc-text").value) res.textContent += " 新修改还保留在表单里。";
  } catch (e) {
    if (sent) { voiceCloneUncertain = true; voiceCloneChecked = false; }
    res.textContent = sent ? "制作结果未确认，请先检查声音列表；之前的请求可能仍在处理。" : e.message; res.className = "test-result neg";
  } finally { voiceClonePending = false; voiceCreationControls(); }
});

function updateVoiceForm() {
  const info = voiceInfo, s = info.settings;
  const sp = info.stt_providers.find((p) => p.id === $("#v-stt").value) || { id: "" };
  const tp = info.tts_providers.find((p) => p.id === $("#v-tts").value) || { id: "" };
  $("#v-stt-custom").hidden = sp.id !== "custom";
  $("#v-stt-key-field").hidden = sp.id === "local";
  $("#v-stt-note").textContent = sp.id === "local"
    ? "模型准备好后在本机识别；未准备好时，如已配置硅基流动 Key，可能改用云端并发送录音。"
    : sp.id === "custom" ? "录音会发送到所填接口；接口位于本机以外时，服务方可接收。费用以服务方为准。"
    : sp.id ? "录音会发送给所选服务商；额度和费用以服务商为准。" : "";
  renderLocalStt(sp.id === "local");
  $("#v-stt-key-hint").textContent = keyHint(sp.key_env) || (sp.needs_key ? "" : "不需要 Key 的接口可以留空。");
  const sl = $("#v-stt-key-link"); sl.hidden = !sp.key_url; if (sp.key_url) sl.href = sp.key_url;
  // 朗读模型：本机 VoxCPM2 才有“念得多细”和“做新声音”；硅基流动才有“用录音做声音”；要 Key / 自己填接口的才要“保存”
  const local = tp.id === "local", needsForm = tp.id === "custom" || !!(tp.key_env && !local && tp.id !== "edge");
  let note = (info.notes || {})[tp.id] || "";
  if (tp.key_env && tp.needs_key && !info.keys[tp.key_env]) note += " 请填写并保存 Key。";
  if (tp.id !== s.tts && !needsForm) note += " 选择声音后切换模型。";
  $("#v-tts-note").textContent = note.trim();
  $("#v-quality-field").hidden = !local;
  updateQualityHint();
  $("#v-tts-custom").hidden = tp.id !== "custom";
  $("#v-tts-key-field").hidden = !needsForm || !tp.key_env;
  $("#v-tts-key-hint").textContent = keyHint(tp.key_env) || (tp.needs_key ? "" : "不需要 Key 的接口可以留空。");
  const tl = $("#v-tts-key-link"); tl.hidden = !tp.key_url; if (tp.key_url) tl.href = tp.key_url;
  $("#v-tts-save-row").hidden = !needsForm;
  $("#vd-box").hidden = !local;
  $("#vc-box").hidden = tp.id !== "siliconflow";
  if (tp.id === "custom" && !voiceDraftFields.has("v-tts-voice-text")) $("#v-tts-voice-text").value = s.tts === "custom" ? (s.tts_voice || "") : "";
  renderVoicePick();
}

// 本机语音识别（SenseVoice，在这台电脑上跑）：第一次要下载模型，这里显示进度
let localSttTimer = null;
function renderLocalStt(chosen) {
  const box = $("#v-stt-local"), st = (voiceInfo && voiceInfo.local_stt) || {};
  box.hidden = !chosen;
  clearTimeout(localSttTimer);
  if (!chosen) return;
  const btn = $("#v-stt-local-btn"), text = $("#v-stt-local-text");
  let msg;
  if (st.ready) msg = "✓ 已准备好：识别在本机运行，速度取决于设备。";
  else if (st.running) msg = (st.progress || "正在准备…") + "（准备好之前，如果填了硅基流动的 Key，会先用云端识别顶着）";
  else msg = (st.error ? st.error + " " : "") + `首次准备需要联网下载识别模型（约 ${st.size_mb || 240} MB）。`
    + "点“准备本机识别”，或者保存设置时自动开始。";
  text.textContent = msg;
  btn.hidden = !!(st.ready || st.running);
  btn.textContent = st.error ? "再试一次" : `准备本机识别（约 ${st.size_mb || 240} MB）`;
  if (st.running) localSttTimer = setTimeout(async () => {
    try {
      const info = await api("/api/voice");
      voiceInfo.local_stt = info.local_stt; voiceInfo.problems = info.problems; voiceInfo.stt_now = info.stt_now;
    } catch (_e) { /* 下次再看 */ }
    renderLocalStt($("#v-stt").value === "local");
  }, 1500);
}

$("#v-stt-local-btn").addEventListener("click", async () => {
  const btn = $("#v-stt-local-btn");
  btn.disabled = true;
  try { const r = await api("/api/voice/local-stt", {}); voiceInfo.local_stt = r.voice.local_stt; renderLocalStt(true); }
  catch (e) { $("#v-stt-local-text").textContent = e.message; }
  finally { btn.disabled = false; }
});

// ---------------------------------------------------------------- UE5 形象（face.py）

const FACE_STATE = { idle: "看着你", away: "在做自己的事", sleep: "睡着了", listening: "等你说话", hearing: "在听你说",
  thinking: "在想", speaking: "在说话" };
const FACE_GESTURE = { laugh: "笑", shy: "害羞", pout: "嘟嘴", wave: "挥手", lean_in: "凑近" };
let avatarTimer = null, avatarDirty = false, avatarEditRevision = 0, avatarSavePending = 0, avatarReadRevision = 0, avatarTestPending = false;
let avatarSaveQueue = Promise.resolve(), avatarUncertain = false, avatarChecking = false, avatarTestUncertain = false;
["#av-enabled", "#av-host", "#av-port", "#av-subject", "#av-body-port", "#av-delay", "#av-head"].forEach((selector) => {
  const mark = () => { avatarDirty = true; avatarEditRevision++; };
  $(selector).addEventListener("input", mark);
  $(selector).addEventListener("change", mark);
});

function renderAvatar(info) {
  const a = info.settings;
  if (!avatarDirty && document.activeElement?.closest?.("#avatar-card") == null) {
    $("#av-enabled").checked = a.enabled;
    $("#av-host").value = a.host; $("#av-port").value = a.port; $("#av-subject").value = a.subject;
    $("#av-body-port").value = a.body_port;
    $("#av-delay").value = a.lip_delay_ms; $("#av-head").value = a.head_motion;
  }
  const s = info.sender, f = info.face;
  let text;
  if (!a.enabled) text = "没有打开。";
  else if (s.error) text = `发不出去：${s.error}`;
  else text = `正在发给 ${s.target}（UE 里的名字：${s.subject}），已发 ${s.sent} 帧。她现在：${FACE_STATE[f.state] || f.state}` +
    (f.gesture ? `，${FACE_GESTURE[f.gesture] || f.gesture}` : "") + "。UE 那边看不到动作的话，按 docs/UE5.md 的“排查”一节检查。";
  $("#av-status").textContent = text;
  $("#av-body").textContent = a.enabled ? bodyText(s.body || {}) : "";
}

const MOTION_NAME = { wave: "挥手", laugh: "笑", shy: "害羞", pout: "嘟嘴", lean_in: "凑近", greet: "打招呼",
  idle: "平时的小动作", talk: "说话时的手势", think: "在想" };

function bodyText(b) {
  if (!b.connected) return `身体动作：UE 那边还没回话（端口 ${b.port || ""}）。没装 yuandai_body.py 的话，按 docs/UE5.md“五点七”装一下；装了就看 UE 有没有开着。`;
  if (b.error) return `身体动作：UE 那边出错了：${b.error}`;
  if (!b.actor) return `身体动作：UE 连上了（${b.world}），但关卡里没找到叫 ${b.actor_name} 的角色。`;
  const m = Object.entries(b.motions || {}).map(([k, n]) => `${MOTION_NAME[k] || k} ${n}`).join("、");
  let t = `身体动作：UE 连上了（${b.world}），找到 ${b.actor_name}。` +
    (m ? `动画：${m}。` : `${b.folder} 里还没有动画，放进去就会用上。`);
  if (b.played) t += ` 刚播：${b.played}。`;
  if (b.slot === false) t += " 动画在播但看不到：动画蓝图里少了 Slot 'DefaultSlot' 节点。";
  for (const [n, why] of Object.entries(b.skipped || {})) t += ` 没播 ${n}：${why}。`;
  t += b.python ? " 远黛能在 UE 里运行 Python。" : " 远黛还不能在 UE 里运行 Python：重新运行一次安装命令（会写口令），再重启 UE。";
  return t;
}

async function refreshAvatar(reportError = false) {
  if (avatarSavePending || avatarTestPending || avatarUncertain || avatarChecking) return;
  const revision = ++avatarReadRevision;
  try { const info = await api("/api/avatar"); if (revision === avatarReadRevision && !avatarSavePending && !avatarTestPending) renderAvatar(info); }
  catch (e) { if (reportError && revision === avatarReadRevision && !avatarSavePending && !avatarTestPending) $("#av-status").textContent = "读取 UE5 形象设置失败：" + e.message; }
}
async function loadAvatar() {
  await refreshAvatar(true);
  clearInterval(avatarTimer);
  avatarTimer = setInterval(async () => {
    if (!$("#view-settings").classList.contains("active")) { clearInterval(avatarTimer); return; }
    await refreshAvatar();
  }, 2000);
}

function avatarBody() {
  const n = (sel) => { const v = $(sel).value.trim(); return v === "" ? null : Number(v); };
  return { enabled: $("#av-enabled").checked, host: $("#av-host").value.trim() || null, port: n("#av-port"),
    body_port: n("#av-body-port"),
    subject: $("#av-subject").value.trim() || null, lip_delay_ms: n("#av-delay"), head_motion: n("#av-head") };
}

function setAvatarResult(text, cls) { const r = $("#av-result"); r.textContent = text; r.className = "test-result " + cls; }

function avatarControls() {
  $("#av-save").disabled = avatarUncertain || avatarChecking;
  $("#av-enabled").disabled = avatarUncertain || avatarChecking;
  $("#av-test").disabled = avatarTestPending || avatarUncertain || avatarChecking || avatarTestUncertain;
  $("#av-test-reviewed").hidden = !avatarTestUncertain;
  $("#av-test-reviewed").disabled = avatarTestPending || avatarUncertain || avatarChecking;
  $("#av-check").hidden = !avatarUncertain;
  $("#av-check").disabled = !!avatarSavePending || avatarTestPending || avatarChecking;
}
function saveAvatar() {
  if (avatarUncertain || avatarChecking) return Promise.reject(new Error("保存结果未确认，请先重新读取形象设置。"));
  const revision = avatarEditRevision, body = avatarBody();
  avatarSavePending++; avatarReadRevision++;
  const pending = avatarSaveQueue.then(async () => {
    if (avatarUncertain) throw new Error("之前的保存结果未确认，排队的修改没有发送；请重新读取并检查草稿。");
    try {
      const info = await api("/api/avatar/settings", body, undefined, 15000);
      if (!info || !info.settings || typeof info.settings.enabled !== "boolean") throw new Error("状态不完整");
      if (revision === avatarEditRevision) avatarDirty = false;
      renderAvatar(info);
      return info;
    } catch (_) {
      avatarUncertain = true; avatarDirty = true;
      throw new Error("保存结果未确认，草稿已保留；请重新读取并核对。");
    }
  }).finally(() => { avatarSavePending--; avatarControls(); });
  avatarSaveQueue = pending.catch(() => {});
  return pending;
}

$("#av-enabled").addEventListener("change", async () => {
  const revision = avatarEditRevision;
  try { const info = await saveAvatar(); setAvatarResult(revision !== avatarEditRevision ? "已保存提交的设置；新的修改尚未保存。" : info.settings.enabled ? "已打开。" : "已关闭。", "ok"); }
  catch (e) { setAvatarResult(e.message, "neg"); }
});
$("#av-save").addEventListener("click", async () => {
  const revision = avatarEditRevision;
  try { await saveAvatar(); setAvatarResult(revision === avatarEditRevision ? "已保存。" : "已保存提交的设置；新的修改尚未保存。", "ok"); } catch (e) { setAvatarResult(e.message, "neg"); }
});
$("#av-test").addEventListener("click", async () => {
  if (avatarTestPending || avatarUncertain || avatarChecking || avatarTestUncertain) return;
  avatarTestPending = true; avatarReadRevision++; avatarControls();
  let testSent = false;
  try {
    if (!$("#av-enabled").checked) { $("#av-enabled").checked = true; avatarDirty = true; avatarEditRevision++; }
    const revision = avatarEditRevision;
    const saved = await saveAvatar();
    if (!saved.settings.enabled) { setAvatarResult("形象未打开，未发送测试；请检查设置。", "warn"); return; }
    if (revision !== avatarEditRevision || avatarSavePending) {
      setAvatarResult("设置已变化或仍在保存，未发送测试；请确认设置后再试。", "warn"); return;
    }
    testSent = true;
    const info = await api("/api/avatar/test", {}, undefined, 15000);
    if (revision === avatarEditRevision && !avatarSavePending) renderAvatar(info);
    setAvatarResult(revision === avatarEditRevision && !avatarSavePending ? "她正在 UE 里笑着说一句话（大约 6 秒）。" : "测试请求已发送；新的设置修改尚待确认。", "ok");
  } catch (e) {
    if (testSent) avatarTestUncertain = true;
    setAvatarResult(testSent ? "测试结果未确认，请先检查 UE 画面；之前的请求可能仍在处理。" : e.message, "neg");
  } finally { avatarTestPending = false; avatarControls(); }
});
$("#av-test-reviewed").addEventListener("click", () => {
  if (!avatarTestUncertain || avatarTestPending || avatarUncertain || avatarChecking) return;
  avatarTestUncertain = false; avatarControls();
  setAvatarResult("请根据 UE 画面决定是否再试；之前的请求可能仍在处理。", "warn");
});
$("#av-check").addEventListener("click", async () => {
  if (!avatarUncertain || avatarChecking || avatarSavePending || avatarTestPending) return;
  avatarChecking = true; avatarReadRevision++; avatarControls();
  try {
    const info = await api("/api/avatar", undefined, undefined, 15000);
    if (!info || !info.settings || typeof info.settings.enabled !== "boolean") throw new Error("状态不完整");
    renderAvatar(info); avatarUncertain = false;
    setAvatarResult(`此刻：${info.settings.enabled ? "打开" : "关闭"}，地址 ${info.settings.host || "默认"}，端口 ${info.settings.port}，身体端口 ${info.settings.body_port}，主体 ${info.settings.subject}，延迟 ${info.settings.lip_delay_ms}，头部幅度 ${info.settings.head_motion}。草稿仍保留；先前请求可能稍后生效。`, "warn");
  } catch (_) { setAvatarResult("读取失败，形象设置仍未确认，请稍后重试。", "neg"); }
  finally { avatarChecking = false; avatarControls(); }
});

// ---------------------------------------------------------------- 摄像头与 Windows Hello（camera.py、hello.py）

let camTimer = null, camInstalling = false, camInstallUncertain = false, camInstallChecked = false, camInstallChecking = false;
let camDirty = false, camEditRevision = 0, camSavePending = 0, camReadRevision = 0;
let camSaveQueue = Promise.resolve(), camPeekRevision = 0, camPeekLoading = false, camUncertain = false, camChecking = false;
// 轮询只更新状态，不能在用户离开输入框后覆盖尚未保存的表单。
["#cam-enabled", "#cam-source", "#cam-index", "#cam-mirror"].forEach((selector) => {
  const mark = () => { camDirty = true; camEditRevision++; };
  $(selector).addEventListener("input", mark);
  $(selector).addEventListener("change", mark);
});
const CAM_SOURCE = { rgb: "普通摄像头", ir: "红外摄像头" };

function minutesAgo(t) {
  const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60));
  return m < 1 ? "刚刚" : m < 60 ? `${m} 分钟前` : `${Math.round(m / 60)} 小时前`;
}

function renderCamera(info) {
  const c = info.settings, s = info.status, comp = info.components;
  if (!c.enabled && (camPeekLoading || !$("#cam-snap").hidden)) closeCameraPeek();
  if (!camDirty && document.activeElement?.closest?.("#eyes-card") == null) {
    $("#cam-enabled").checked = c.enabled;
    $("#cam-source").value = c.source; $("#cam-index").value = c.index; $("#cam-mirror").checked = c.mirror;
  }
  const missing = !comp.installed;
  $("#cam-install").hidden = !missing && !camInstalling && !camInstallUncertain;
  if (missing && !camInstalling && !camInstallUncertain) $("#cam-install-text").textContent = "要用摄像头，先装摄像头组件（约 50 MB，只装一次）：";
  let text;
  if (!c.enabled) text = "没有打开。";
  else if (s.error) text = `摄像头启动失败：${s.error}`;
  else if (!s.running) text = "正在打开摄像头……";
  else if (!s.frames) text = "正在打开摄像头……";
  else {
    text = `正在看（${CAM_SOURCE[s.source] || s.source}，每秒 ${s.fps} 帧，亮度 ${s.brightness}）：` +
      (s.present ? `你在电脑前（${minutesAgo(s.present_since)}来的）` + (s.looking ? "，正看着屏幕" : "") : (s.face ? "看到一张脸，再确认一下……" : "没看到你")) + "。";
    if (s.ir_error && c.source === "auto") text += ` 红外摄像头用不了：${s.ir_error}`;
    if (s.source === "ir" && s.detail) text += ` 红外画面：${s.detail}。`;
    if (s.note) text += ` ${s.note}。`;
    if (s.blind) text += " 画面太暗看不清：先不靠摄像头判断你在不在（按网页判断），亮了会接着看。";
    if (info.face && info.face.sees_you) text += " UE5 里的她正看着你。";
  }
  $("#cam-status").textContent = text;
}

let helloKnown = false, helloPending = false, helloUncertain = false, helloTestUncertain = false, helloRevision = 0;
function helloControls() {
  $("#hello-enabled").disabled = !helloKnown || helloPending || helloUncertain;
  $("#hello-test").disabled = helloPending || helloUncertain || helloTestUncertain;
  $("#hello-check").hidden = helloKnown && !helloUncertain;
  $("#hello-check").disabled = helloPending;
  $("#hello-test-reviewed").hidden = !helloTestUncertain;
  $("#hello-test-reviewed").disabled = helloPending || helloUncertain;
}
function helloValid(info) {
  if (!info || !info.settings || typeof info.settings.enabled !== "boolean" || typeof info.available !== "boolean" || typeof info.reason !== "string") throw new Error("状态不完整");
  return info;
}
function renderHello(info) {
  $("#hello-enabled").checked = info.settings.enabled;
  $("#hello-status").textContent = (info.available ? "Windows Hello：" : "Windows Hello 用不了：") + info.reason +
    (info.settings.enabled ? "。已打开：重要操作前会弹出确认。" : "。");
}

async function refreshCamera(reportError = false) {
  if (camSavePending || camUncertain || camChecking) return;
  const revision = ++camReadRevision;
  try { const info = await api("/api/camera"); if (revision === camReadRevision && !camSavePending) renderCamera(info); }
  catch (e) { if (reportError && revision === camReadRevision && !camSavePending) $("#cam-status").textContent = "读取摄像头设置失败：" + e.message; }
}
async function loadEyes() {
  const hello = loadHello();
  await refreshCamera(true);
  await hello;
  clearInterval(camTimer);
  camTimer = setInterval(async () => {
    if (!$("#view-settings").classList.contains("active")) { clearInterval(camTimer); return; }
    await refreshCamera();
    if (!$("#cam-snap").hidden && !camPeekLoading) peekCamera(true);
  }, 2000);
}

function camBody() {
  const idx = $("#cam-index").value.trim();
  return { enabled: $("#cam-enabled").checked, source: $("#cam-source").value, index: idx === "" ? null : Number(idx),
    mirror: $("#cam-mirror").checked };
}

function camResult(text, cls) { const r = $("#cam-result"); r.textContent = text; r.className = "test-result " + cls; }

function camControls() {
  $("#cam-save").disabled = camUncertain || camChecking;
  $("#cam-enabled").disabled = camUncertain || camChecking;
  $("#cam-peek").disabled = camUncertain || camChecking;
  $("#cam-check").hidden = !camUncertain;
  $("#cam-check").disabled = !!camSavePending || camChecking;
}
function saveCamera() {
  if (camUncertain || camChecking) return Promise.reject(new Error("保存结果未确认，请先重新读取摄像头设置。"));
  const revision = camEditRevision, body = camBody();
  camSavePending++; camReadRevision++;
  const pending = camSaveQueue.then(async () => {
    if (camUncertain) throw new Error("之前的保存结果未确认，排队的修改没有发送；请重新读取并检查草稿。");
    try {
      const info = await api("/api/camera/settings", body, undefined, 15000);
      if (!info || !info.settings || typeof info.settings.enabled !== "boolean") throw new Error("状态不完整");
      if (revision === camEditRevision) camDirty = false;
      renderCamera(info);
      return info;
    } catch (_) {
      camUncertain = true; camDirty = true; closeCameraPeek();
      throw new Error("保存结果未确认，草稿已保留；请重新读取并核对。");
    }
  }).finally(() => { camSavePending--; camControls(); });
  camSaveQueue = pending.catch(() => {});
  return pending;
}

function closeCameraPeek() {
  const img = $("#cam-snap");
  camPeekRevision++; camPeekLoading = false; img.hidden = true;
  if (img.src.startsWith("blob:")) URL.revokeObjectURL(img.src);
  img.removeAttribute("src");
}
async function peekCamera(quiet) {
  const img = $("#cam-snap"), revision = ++camPeekRevision;
  camPeekLoading = true;
  if (!quiet) camResult("正在获取画面…", "");
  try {
    const r = await fetch("/api/camera/snapshot?t=" + Date.now());
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `出错了（${r.status}）`);
    const blob = await r.blob();
    if (revision !== camPeekRevision) return;
    const url = URL.createObjectURL(blob);
    if (img.src.startsWith("blob:")) URL.revokeObjectURL(img.src);
    img.src = url; img.hidden = false;
    if (!quiet) camResult("绿框 = 找到你、正看着屏幕；橙框 = 找到你、没看屏幕。再点一次收起。", "ok");
  } catch (e) {
    if (revision === camPeekRevision) { closeCameraPeek(); if (!quiet) camResult(e.message, "neg"); }
  } finally { if (revision === camPeekRevision) camPeekLoading = false; }
}

$("#cam-enabled").addEventListener("change", async () => {
  const revision = camEditRevision;
  try {
    const info = await saveCamera();
    camResult(revision !== camEditRevision ? "已保存提交的设置；新的修改尚未保存。" : info.settings.enabled ? "已打开。" : "已关闭。", "ok");
    if (!info.settings.enabled) closeCameraPeek();
  } catch (e) { camResult(e.message, "neg"); }
});
$("#cam-save").addEventListener("click", async () => {
  const revision = camEditRevision;
  try { await saveCamera(); camResult(revision === camEditRevision ? "已保存。" : "已保存提交的设置；新的修改尚未保存。", "ok"); }
  catch (e) { camResult(e.message, "neg"); }
});
$("#cam-check").addEventListener("click", async () => {
  if (!camUncertain || camChecking || camSavePending) return;
  camChecking = true; camReadRevision++; camControls();
  try {
    const info = await api("/api/camera", undefined, undefined, 15000);
    if (!info || !info.settings || typeof info.settings.enabled !== "boolean") throw new Error("状态不完整");
    renderCamera(info); camUncertain = false;
    camResult(`此刻：摄像头${info.settings.enabled ? "已打开" : "已关闭"}，来源 ${CAM_SOURCE[info.settings.source] || info.settings.source}，编号 ${info.settings.index}，镜像${info.settings.mirror ? "打开" : "关闭"}。草稿仍保留；先前请求可能稍后生效。`, "warn");
  } catch (_) { camResult("读取失败，摄像头设置仍未确认，请稍后重试。", "neg"); }
  finally { camChecking = false; camControls(); }
});
$("#cam-peek").addEventListener("click", async () => {
  if (camUncertain || camChecking) return;
  if (camPeekLoading || !$("#cam-snap").hidden) { closeCameraPeek(); camResult("", ""); return; }
  await peekCamera(false);
});
function camInstallControls() {
  $("#cam-install-btn").disabled = camInstalling || camInstallUncertain || camInstallChecking;
  $("#cam-install-check").hidden = !camInstallUncertain;
  $("#cam-install-check").disabled = camInstallChecking;
  $("#cam-install-reviewed").hidden = !camInstallUncertain;
  $("#cam-install-reviewed").disabled = !camInstallChecked || camInstallChecking;
  if (camInstallUncertain) $("#cam-install").hidden = false;
}
$("#cam-install-check").addEventListener("click", async () => {
  if (!camInstallUncertain || camInstallChecking) return;
  camInstallChecking = true; camInstallControls();
  try {
    const info = await api("/api/camera", undefined, undefined, 15000);
    if (!info || !info.components || typeof info.components.installed !== "boolean") throw new Error("状态不完整");
    camInstallChecked = true;
    $("#cam-install-text").textContent = `此刻${info.components.installed ? "能找到" : "还找不到"}摄像头组件；之前的安装可能仍在运行，请确认安装已结束后再决定重试。`;
  } catch (_) { camInstallChecked = false; $("#cam-install-text").textContent = "读取组件状态失败，安装结果仍未确认。"; }
  finally { camInstallChecking = false; camInstallControls(); }
});
$("#cam-install-reviewed").addEventListener("click", () => {
  if (!camInstallUncertain || !camInstallChecked || camInstallChecking) return;
  camInstallUncertain = false; camInstallChecked = false; camInstallControls();
  $("#cam-install-text").textContent = "请确认之前的安装已结束再重试；之前的请求仍可能继续。";
});
$("#cam-install-btn").addEventListener("click", async () => {
  if (camInstalling || camInstallUncertain || camInstallChecking) return;
  camInstalling = true;
  const btn = $("#cam-install-btn"), logBox = $("#cam-install-log"), msg = $("#cam-install-text");
  btn.disabled = true; btn.textContent = "正在安装……";
  logBox.hidden = false; logBox.textContent = "";
  msg.textContent = "正在安装摄像头组件，请不要关闭远黛。"; msg.classList.remove("neg");
  let done = null;
  try {
    const r = await fetch("/api/camera/install", { method: "POST" });
    if (!r.ok) throw new Error(`安装请求失败（${r.status}）`);
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done: end } = await reader.read();
      if (end) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
        for (const line of chunk.split("\n")) {
          if (!line.startsWith("data: ")) continue;
          const ev = JSON.parse(line.slice(6));
          if (ev.type === "log") { logBox.textContent += ev.line + "\n"; logBox.scrollTop = logBox.scrollHeight; }
          if (ev.type === "done") done = ev;
        }
      }
    }
    if (!done || typeof done.ok !== "boolean" || typeof done.message !== "string") throw new Error("安装结果不完整");
  } catch (_) { camInstallUncertain = true; camInstallChecked = false; done = { ok: false, message: "安装结果未确认，后台可能仍在运行。请先检查组件状态和安装进程。" }; }
  camInstalling = false;
  btn.textContent = "安装摄像头组件"; camInstallControls();
  if (done.ok) { toast(done.message); await loadEyes(); }
  else { msg.textContent = done.message; msg.classList.add("neg"); }
});

function helloResult(text, cls) { const r = $("#hello-result"); r.textContent = text; r.className = "test-result " + cls; }
async function loadHello(recover = false) {
  if (helloPending || (helloUncertain && !recover)) return;
  const revision = ++helloRevision, wasUncertain = helloUncertain;
  helloPending = true; helloControls();
  try {
    const info = helloValid(await api("/api/hello", undefined, undefined, 15000));
    if (revision !== helloRevision) return;
    renderHello(info); helloKnown = true; helloUncertain = false;
    if (wasUncertain) helloResult(`此刻 Windows Hello 确认为${info.settings.enabled ? "打开" : "关闭"}；先前请求可能稍后生效，请核对后再操作。`, "warn");
    else if (recover) helloResult("已读取 Windows Hello 设置。", "ok");
  } catch (_) {
    if (revision === helloRevision) {
      if (!helloKnown) $("#hello-status").textContent = "读取 Windows Hello 状态失败。";
      helloResult("读取失败，Windows Hello 设置未确认，请稍后重试。", "neg");
      helloUncertain = true;
    }
  } finally { helloPending = false; helloControls(); }
}
$("#hello-check").addEventListener("click", () => loadHello(true));
$("#hello-test-reviewed").addEventListener("click", () => {
  if (!helloTestUncertain || helloPending || helloUncertain) return;
  helloTestUncertain = false; helloControls();
  helloResult("请先检查系统确认窗口；之前的测试可能仍在处理。", "warn");
});
$("#hello-test").addEventListener("click", async () => {
  if (helloPending || helloUncertain || helloTestUncertain) return;
  helloPending = true; helloRevision++; helloControls();
  helloResult("请看 Windows Hello 弹出的窗口……", "");
  try {
    const r = helloValid(await api("/api/hello/test", {}, undefined, 120000));
    if (typeof r.ok !== "boolean" || typeof r.message !== "string") throw new Error("结果不完整");
    renderHello(r); helloKnown = true; helloResult(r.ok ? "通过了：" + r.message : "没通过：" + r.message, r.ok ? "ok" : "neg");
  } catch (_) { helloTestUncertain = true; helloResult("测试结果未确认，请先检查系统确认窗口；之前的测试可能仍在处理。", "neg"); }
  finally { helloPending = false; helloControls(); }
});
$("#hello-enabled").addEventListener("change", async (ev) => {
  if (!helloKnown || helloPending || helloUncertain) return;
  const want = ev.target.checked;
  ev.target.checked = !want;          // 确认通过了才改
  helloPending = true; helloRevision++; helloControls();
  helloResult("请看 Windows Hello 弹出的窗口……", "");
  try {
    const info = helloValid(await api("/api/hello/settings", { enabled: want }, undefined, 120000));
    renderHello(info); helloResult(info.settings.enabled === want ? (want ? "已打开。" : "已关闭。") : "收到的状态与请求不同，请核对当前设置。", info.settings.enabled === want ? "ok" : "warn");
  } catch (_) { helloUncertain = true; helloResult("设置结果未确认，请重新读取并核对；之前的确认可能仍在处理。", "neg"); }
  finally { helloPending = false; helloControls(); }
});

async function loadVoice() {
  if (voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking) return;
  const revision = ++voiceSettingsRevision;
  try {
    const info = await api("/api/voice");
    if (revision !== voiceSettingsRevision || voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking) return;
    voiceInfo = info; renderVoiceForm();
    if (!$("#model-summary").hidden) fillModelSummary();
  } catch (e) { if (revision === voiceSettingsRevision) { $("#v-result").textContent = "读取语音设置失败：" + e.message; $("#v-result").className = "test-result neg"; } }
}

// 存设置：以现在保存着的为底，只改传进来的（换声音提醒、语音条这些开关不会把没保存的半截模型设置一起存了）
function settingsBody(over = {}) {
  const s = voiceInfo.settings;
  return {
    stt: s.stt, stt_base_url: s.stt_base_url || "", stt_model: s.stt_model || "",
    tts: s.tts, tts_voice: s.tts_voice || "", tts_base_url: s.tts_base_url || "", tts_model: s.tts_model || "",
    turn_wait: $("#v-turn-wait").value, chat_voice: $("#v-chat-voice").value, autoplay: $("#v-autoplay").checked,
    start: startMode(), wake: startMode() === "wake", ready: $("#v-ready").value || s.ready || "warm",
    tts_quality: $("#v-quality").value || s.tts_quality || "",
    ...over,
  };
}
function ttsFormBody() {
  const tts = $("#v-tts").value, s = voiceInfo.settings;
  return settingsBody({
    tts, tts_voice: tts === "custom" ? $("#v-tts-voice-text").value.trim() : (tts === s.tts ? s.tts_voice || "" : ""),
    tts_base_url: $("#v-tts-url").value.trim(), tts_model: $("#v-tts-model").value.trim(), tts_key: $("#v-tts-key").value.trim(),
  });
}

function setVoiceResult(text, cls, id = "v-result") { const r = $("#" + id); r.textContent = text; r.className = "test-result " + cls; }

async function saveVoice() {
  const snapshot = voiceDraftSnapshot(VOICE_TTS_FIELDS);
  const body = ttsFormBody();
  const r = await queueVoiceSettings(body, { tts: body.tts, tts_voice: body.tts_voice, tts_base_url: body.tts_base_url, tts_model: body.tts_model, tts_key: body.tts_key });
  clearSavedVoiceDraft(snapshot);
  renderVoiceForm();
  return r.voice;
}

$("#v-stt").addEventListener("change", () => updateVoiceForm());
$("#v-tts").addEventListener("change", () => updateVoiceForm());
$("#v-stt-save").addEventListener("click", async () => {
  const res = $("#v-stt-result"), snapshot = voiceDraftSnapshot(VOICE_STT_FIELDS);
  try {
    const fields = { stt: $("#v-stt").value, stt_base_url: $("#v-stt-url").value.trim(), stt_model: $("#v-stt-model").value.trim(),
      stt_key: $("#v-stt-key").value.trim() };
    const r = await queueVoiceSettings(settingsBody(), fields);
    clearSavedVoiceDraft(snapshot);
    voiceInfo = r.voice; renderVoiceForm();
    const p = r.voice.problems.find((x) => x.includes("识别"));
    res.textContent = hasVoiceDraft(VOICE_STT_FIELDS) ? "已保存提交的设置；新的修改尚未保存。" : "已保存。" + (p || ""); res.className = "test-result " + (p ? "warn" : "ok");
  } catch (e) { res.textContent = e.message; res.className = "test-result neg"; }
});
$("#v-save").addEventListener("click", async () => {
  try {
    const info = await saveVoice();
    if (hasVoiceDraft(VOICE_TTS_FIELDS)) setVoiceResult("已保存提交的设置；新的修改尚未保存。", "warn");
    else if (info.problems.length) setVoiceResult("已保存。" + info.problems[0], "warn");
    else setVoiceResult("已保存", "ok");
  } catch (e) { setVoiceResult(e.message, "neg"); }
});
$("#v-preview").addEventListener("click", async () => {
  const btn = $("#v-preview");
  btn.disabled = true; setVoiceResult("正在合成…", "");
  try {
    await saveVoice();
    const r = await fetch("/api/voice/preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    if (!r.ok) {
      let msg = `试听失败（${r.status}）`;
      try { msg = (await r.json()).detail || msg; } catch (_) { /* ignore */ }
      const err = new Error(msg); err.status = r.status; throw err;
    }
    const url = URL.createObjectURL(await r.blob());
    const a = new Audio(url);
    a.onended = () => URL.revokeObjectURL(url);
    await playPreviewAudio(a);
    setVoiceResult(hasVoiceDraft(VOICE_TTS_FIELDS) ? "正在播放试听（提交的设置已保存，新的修改尚未保存）。" : "正在播放试听（设置已保存）。", "ok");
  } catch (e) {
    const definite = e && (e.playback || (typeof e.status === "number" && e.status >= 400 && e.status < 500));
    if (definite) {
      setVoiceResult(`试听失败：${e.message}`, "neg");
      toast(`试听失败：${e.message}`, true);
    } else {
      setVoiceResult(`未确认：${e.message}`, "");
      toast(`试听结果未确认：${e.message}`, true);
    }
  }
  finally { btn.disabled = false; }
});
let voiceInstalling = false, voiceInstallUncertain = false, voiceInstallChecked = false, voiceInstallChecking = false;
function voiceInstallControls() {
  $("#voice-install-btn").disabled = voiceInstalling || voiceInstallUncertain || voiceInstallChecking;
  $("#voice-install-check").hidden = !voiceInstallUncertain;
  $("#voice-install-check").disabled = voiceInstallChecking;
  $("#voice-install-reviewed").hidden = !voiceInstallUncertain;
  $("#voice-install-reviewed").disabled = !voiceInstallChecked || voiceInstallChecking;
  if (voiceInstallUncertain) $("#voice-install").hidden = false;
}
$("#voice-install-check").addEventListener("click", async () => {
  if (!voiceInstallUncertain || voiceInstallChecking) return;
  voiceInstallChecking = true; voiceInstallControls();
  try {
    const info = await api("/api/voice", undefined, undefined, 15000);
    if (!info || typeof info.installed !== "boolean") throw new Error("状态不完整");
    voiceInstallChecked = true;
    $("#voice-install-text").textContent = `此刻${info.installed ? "能找到" : "还找不到"}语音组件；之前的安装可能仍在运行，请确认安装已结束后再决定重试。`;
  } catch (e) {
    voiceInstallChecked = false;
    $("#voice-install-text").textContent = `读取组件状态失败：${e.message}；安装结果仍未确认。`;
    toast(`读取组件状态失败：${e.message}`, true);
  }
  finally { voiceInstallChecking = false; voiceInstallControls(); }
});
$("#voice-install-reviewed").addEventListener("click", () => {
  if (!voiceInstallUncertain || !voiceInstallChecked || voiceInstallChecking) return;
  voiceInstallUncertain = false; voiceInstallChecked = false; voiceInstallControls();
  $("#voice-install-text").textContent = "请确认之前的安装已结束再重试；之前的请求仍可能继续。";
});
$("#voice-install-btn").addEventListener("click", async () => {
  if (voiceInstalling || voiceInstallUncertain || voiceInstallChecking) return;
  const btn = $("#voice-install-btn"), logBox = $("#voice-install-log"), msg = $("#voice-install-text");
  btn.disabled = true; btn.textContent = "正在安装…"; voiceInstalling = true;
  logBox.hidden = false; logBox.textContent = "";
  msg.textContent = "正在安装语音组件（约 80 MB），请不要关闭远黛。"; msg.classList.remove("neg");
  let done = null;
  try {
    const r = await fetch("/api/voice/install", { method: "POST" });
    if (!r.ok) throw new Error(`安装请求失败（${r.status}）`);
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done: end } = await reader.read();
      if (end) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
        for (const line of chunk.split("\n")) {
          if (!line.startsWith("data: ")) continue;
          const ev = JSON.parse(line.slice(6));
          if (ev.type === "log") { logBox.textContent += ev.line + "\n"; logBox.scrollTop = logBox.scrollHeight; }
          if (ev.type === "done") done = ev;
        }
      }
    }
    if (!done || typeof done.ok !== "boolean" || typeof done.message !== "string") throw new Error("安装结果不完整");
  } catch (_) { voiceInstallUncertain = true; voiceInstallChecked = false; done = { ok: false, message: "安装结果未确认，后台可能仍在运行。请先检查组件状态和安装进程。" }; }
  voiceInstalling = false;
  btn.textContent = "安装语音组件"; voiceInstallControls();
  if (done.ok) {
    toast(done.message);
    await loadVoice();
  } else {
    msg.textContent = done.message;
    msg.classList.add("neg");
  }
});

// ================================================================ 外观：晨粉 / 暮粉、图标、动效
// 跟着时间：6–18 点晨粉（A），其余暮粉（B）；设置 → 形象与房间 → 界面外观 可以固定一种。只存在这台电脑的浏览器里。
let presenceInfo = null, presenceBusy = false;   // 她此刻（下面“她此刻”一节用）
const MODEL_NAME_KEY = "yuandai-show-model";
function showModelName() { return lsGet(MODEL_NAME_KEY, "1") !== "0"; }
const THEME_KEY = "yuandai-theme", CALM_KEY = "yuandai-calm", HOME_KEY = "yuandai-home", MODE_KEY = "yuandai-mode";
function lsGet(k, d) { try { return localStorage.getItem(k) ?? d; } catch (_) { return d; } }
function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (_) { /* 存不了就算了 */ } saveUiPrefsSoon(); }
// 界面偏好也跟着账号走（12-04 他：“我设置过的所有设置都同步到我账号”）：浏览器里存的 yuandai-* / yd-* 也存一份到远黛的数据目录，
// 云端账号会带上它（cloud_settings.py 的“界面偏好”）。换电脑登录后这边发现服务器上的比浏览器里的新，就套上并刷新一次页面。
let uiPrefsTimer = 0, uiPrefsSeen = 0, uiPrefsRetryTimer = 0, uiPrefsDeferredBase = null;
function uiPrefsNow() {
  const out = {};
  try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (/^(yuandai-|yd-)/.test(k) && k !== "yd-prefs-at") out[k] = localStorage.getItem(k); } } catch (_) { /* 无痕模式 */ }
  return out;
}
function saveUiPrefsSoon() {
  clearTimeout(uiPrefsTimer);
  uiPrefsTimer = setTimeout(async () => {
    if (uiPrefsDeferredBase) { saveUiPrefsSoon(); return; } // 等较新的服务端偏好读取完，避免旧设置先覆盖它
    try {
      const r = await api("/api/ui-prefs", { prefs: uiPrefsNow() });
      if (r && r.at) localStorage.setItem("yd-prefs-at", String(r.at));
    } catch (_) { /* 下次再存 */ }
  }, 1500);
}
async function loadUiPrefs() {
  let d;
  try { d = await api("/api/ui-prefs"); } catch (_) { if (uiPrefsDeferredBase) deferUiPrefs(); return; }
  const mine = uiPrefsNow(), seen = Number(lsGet("yd-prefs-at", "0")) || 0;
  if (!d || !d.at || !d.prefs) {
    if (uiPrefsDeferredBase) { deferUiPrefs(); return; }
    if (Object.keys(mine).length) saveUiPrefsSoon(); return;
  }
  if (d.at <= seen) {
    uiPrefsDeferredBase = null;
    if (uiPrefsRetryTimer) { clearTimeout(uiPrefsRetryTimer); uiPrefsRetryTimer = 0; }
    if (JSON.stringify(mine) !== JSON.stringify(d.prefs)) saveUiPrefsSoon(); return;
  }   // 浏览器里的更新：存上去
  const prefs = { ...d.prefs }; let localEdits = false;
  if (uiPrefsDeferredBase) {
    // 等待期间用户主动更改的本机设置优先；下次启动会把差异同步回去。
    for (const [k, v] of Object.entries(mine)) if (uiPrefsDeferredBase[k] !== v) { prefs[k] = v; localEdits = true; }
  }
  let changed;
  try { changed = Object.entries(prefs).some(([k, v]) => localStorage.getItem(k) !== v); } catch (_) { return; }
  // 后台拉到偏好时不能靠浏览器弹窗保护草稿：没有用户激活时浏览器可能直接刷新。
  if (changed && uiPrefsReloadBlocked()) {
    if (!uiPrefsDeferredBase) uiPrefsDeferredBase = mine;
    deferUiPrefs(); return;
  }
  try {
    for (const [k, v] of Object.entries(prefs)) if (localStorage.getItem(k) !== v) localStorage.setItem(k, v);
    localStorage.setItem("yd-prefs-at", String(d.at));
  } catch (_) { return; }
  uiPrefsDeferredBase = null;
  if (uiPrefsRetryTimer) { clearTimeout(uiPrefsRetryTimer); uiPrefsRetryTimer = 0; }
  if (changed) refreshUiPrefsPage();           // 天色、首页、沉浸模式在页面一开始读
  else if (localEdits) saveUiPrefsSoon();
}
function hasKnownFormDraft() {
  return !!(libCheckPending || libCheckUncertain || libCheckChecking || restartPending || restartUncertain || restartChecking || healthPending || healthUncertain || healthChecking || updatePending || updateUncertain || updateWaiting || updateChecking || learnUndoPending || learnUndoUncertain || learnUndoChecking || repairPending || repairUncertain || repairChecking || evalActionPending || evalActionUncertain || evalActionChecking || skillEvalPending || skillEvalUncertain || skillEvalChecking || skillPending || skillUncertain || skillChecking || $("#skill-url").value.trim() || platformPending || platformUncertain || platformChecking || platformDrafts.size || catalogPending || catalogUncertain || catalogChecking || catalogDrafts.size || outingSettingPending || outingSettingUncertain || outingSettingChecking || outingGoPending || outingGoUncertain || outingGoChecking || chatTransitionPending || chatTransitionUncertain || modelSwitchPending || modelSwitchUncertain || favoriteBusy || favoriteUncertain || trialUndoPending || trialUndoUncertain || poolPending || poolUncertain || strongerPending || strongerUncertain || paintKeyPending || paintTestPending || paintTestUncertain || paintDrafts.size || paintUncertain.size || $("#paint-prompt").value !== paintPromptBaseline || needsRefreshBlocked() || taskStopPending || taskStopUncertain || taskResumePending || taskResumeUncertain || taskDismissPending || taskDismissUncertain || taskUndoPending || taskUndoUncertain || memoryActionPending || memoryActionUncertain || memoryWorkPending || memoryWorkUncertain || memoryAutoPending || memoryAutoUncertain || memoryAddPending || memoryAddUncertain || meaningDirty || meaningPending || mcpSaving || mcpReconnectPending || mcpConflict || netSavePending || netCheckPending || netUncertain || netChecking || avatarSavePending || avatarTestPending || avatarUncertain || avatarChecking || avatarTestUncertain || helloPending || helloUncertain || helloTestUncertain || voiceInstalling || voiceInstallUncertain || voiceInstallChecking || camInstalling || camInstallUncertain || camInstallChecking || camSavePending || camUncertain || camChecking || brainOperationPending || brainSavePending || brainDraftFields.size || mgBusy || mgSaveUncertain || mgHasInputDraft() || wsPathDirty || wsTidyDirty || wsPending || wsPicking || wsTidying || wsUncertain || wsChecking || wsTidyUncertain || modelSettingsPending || modelSettingsUncertain || modelSettingsDirty() || remoteHostDirty || remoteTtsPending || remoteTtsUncertain || hasVoiceCreationDraft() || voiceRenameDrafts.size || voiceSavesPending || voiceOperationUncertain || voiceSettingsChecking || voiceDraftFields.size || avatarDirty || camDirty || netDirty || $("#memory-content").value ||
    (mcpDirty && $("#mcp-config").value.trim() !== (mcpBase || "").trim()));
}
function uiPrefsReloadBlocked() {
  return !!($("#input").value || pendingImages.length || pendingFiles.length || hasKnownFormDraft() || addedRequests.size || running || voice.on
    || document.querySelector("#messages .added-note[data-state=uncertain]"));
}
function deferUiPrefs() {
  if (uiPrefsRetryTimer) return;
  uiPrefsRetryTimer = setTimeout(() => {
    uiPrefsRetryTimer = 0;
    if (uiPrefsReloadBlocked()) deferUiPrefs();
    else loadUiPrefs();                     // 重新读取，避免套用等待期间过期的设置
  }, 2000);
}
function refreshUiPrefsPage() { location.reload(); }
setTimeout(loadUiPrefs, 800);
// 天色（曦光 H）：跟着时间（auto），或固定成一天四时里的一个（night / day / morning / noon）。
// 以前的“一直白天 / 一直夜里”（a / b）第一次打开时换成“一直白昼 / 一直守夜”
const FIXED_PERIODS = ["night", "day", "morning", "noon"];
{ const old = lsGet(THEME_KEY, "auto"); if (old === "a") lsSet(THEME_KEY, "noon"); else if (old === "b") lsSet(THEME_KEY, "night"); }
function fixedPeriod() { const p = lsGet(THEME_KEY, "auto"); return FIXED_PERIODS.includes(p) ? p : ""; }
function themeNow() {
  const fixed = fixedPeriod();
  if (fixed) return fixed === "night" || fixed === "day" ? "b" : "a";
  const h = new Date().getHours();
  return h >= 6 && h < 18 ? "a" : "b";
}
function xiIcon() { return `/static/icons/xi-${document.documentElement.dataset.theme === "b" ? "night" : "day"}.svg`; }
// 图标跟着一天走：守夜（19–5 点）→ 破晓（5–7 点，傍晚 17–19 点也是它）→ 晨曦（7–10 点）→ 白昼（10–17 点）。
// 也跟着她：在想事情，晨星呼吸变快；睡着了，换成守夜里打盹的那颗星（冒着 z）；平常的夜里星最亮。
// 夜里过到早上、或者她睡醒，播一遍“破晓”：晨星从云海升起、涟漪推开，再接上平常的图标。
function iconPeriod(t, h = new Date().getHours()) {
  return fixedPeriod() || autoPeriod(h);                                 // 固定了一天四时里的一个，就一直是它
}
function autoPeriod(h = new Date().getHours()) {
  return h >= 19 || h < 5 ? "night" : (h < 7 || h >= 17) ? "day" : h < 10 ? "morning" : "noon";
}
function herState() {
  const s = presenceInfo && presenceInfo.state;
  if (s && s.activity && s.activity.pose === "lie_sleep" && s.phase === "living") return "sleep";
  if (running || (s && s.thinking)) return "think";
  return "";
}
let iconWas = null, riseUntil = 0;
function applyIcon(t) {
  const period = iconPeriod(t), state = herState();
  const look = state === "sleep" ? "night" : period;
  const was = iconWas;
  iconWas = look;
  if ((was === "night" && look !== "night") || (was === null && look === "day")) riseUntil = Date.now() + 3600;  // 天亮了 / 她醒了 / 清早打开
  const rising = Date.now() < riseUntil;
  const name = rising ? "day-rise" : state === "sleep" ? "night-sleep" : `${look}${state === "think" ? "-think" : ""}`;
  const icon = `/static/icons/icon-${name}-bare.svg`;     // 软件里用无框版（12-03：不要外框，融在界面里）
  if (!$("#brand-icon").src.endsWith(icon)) $("#brand-icon").src = icon;
  if (rising) setTimeout(() => applyIcon(themeNow()), riseUntil - Date.now() + 50);
  const fav = `/static/icons/icon-${state === "sleep" ? "night-sleep" : look}-small.svg`;   // 标签页只有 16 像素：用小图标版（小图标自己也在动）
  if (!$("#favicon").href.endsWith(fav)) $("#favicon").href = fav;
}
// 曦光 v5（design/ui/mockups/v5）：界面颜色跟着图标的一天四时走，写在 <html data-p>；左上角时段名很淡（12-03 他说不需要显眼）
const PERIOD_NAMES = { night: "守夜", day: "破晓", morning: "晨曦", noon: "白昼" };
function applyTheme() {
  const t = themeNow(), root = document.documentElement;
  if (root.dataset.theme !== t) root.dataset.theme = t;
  const p = iconPeriod(t);
  if (root.dataset.p !== p) root.dataset.p = p;
  $("#presence-period").textContent = PERIOD_NAMES[p] || "";
  applyIcon(t);
  document.querySelectorAll("img.xi").forEach((i) => { if (!i.src.endsWith(xiIcon())) i.src = xiIcon(); });
  root.classList.toggle("calm", lsGet(CALM_KEY, "0") === "1");
  if (presenceInfo) renderPresence(presenceInfo);    // 房间图也跟着白天 / 晚上换
}
setInterval(applyTheme, 60000);
applyTheme();

function fillAppearance() {
  const pick = (name, v) => document.querySelectorAll(`input[name="${name}"]`).forEach((i) => { i.checked = i.value === v; });
  pick("ui-theme", lsGet(THEME_KEY, "auto"));
  pick("ui-home", lsGet(HOME_KEY, "last"));
  $("#ui-calm").checked = lsGet(CALM_KEY, "0") === "1";
  $("#ui-model-name").checked = showModelName();
  pick("ui-composer", immPref("composer"));
  pick("ui-reply", immPref("reply"));
  pick("ui-callsub", immPref("callsub"));
  pick("ui-chrome", immPref("chrome"));
}
document.querySelectorAll('input[name="ui-theme"]').forEach((i) => i.addEventListener("change", () => setPeriodPref(i.value)));
function setPeriodPref(v) {
  lsSet(THEME_KEY, v);
  applyTheme();
  document.querySelectorAll('input[name="ui-theme"]').forEach((x) => { x.checked = x.value === v; });
  if (document.body.dataset.view === "room") renderRoomSheet();
}
document.querySelectorAll('input[name="ui-home"]').forEach((i) => i.addEventListener("change", () => lsSet(HOME_KEY, i.value)));
$("#ui-calm").addEventListener("change", (e) => { lsSet(CALM_KEY, e.target.checked ? "1" : "0"); applyTheme(); });
$("#ui-model-name").addEventListener("change", e => {
  lsSet(MODEL_NAME_KEY, e.target.checked ? "1" : "0");
  if (state) updateSwitcher();
});
["composer", "reply", "callsub", "chrome"].forEach((k) => document.querySelectorAll(`input[name="ui-${k}"]`).forEach((i) =>
  i.addEventListener("change", () => { lsSet(IMM[k][0], i.value); applyImm(); })));

// ================================================================ 主画面：聊天为主 / 陪伴（她为主）
// 陪伴：她的房间铺满窗口，她说的话变成字幕，输入框浮在下面；对话记录还在，切回“聊天”就看得到。
let mode = "chat";
// 房间图（setMode 在页面一打开就会用到，所以放在它前面：放在后面时，上次停在“陪伴”会让整页脚本中断）
const ROOM_SHOTS = { bedroom: true, living: true, kitchen: false, hall: false, closet: false, bath: false };
function roomImage(room) {
  if (!(room in ROOM_SHOTS)) room = "bedroom";
  if (!ROOM_SHOTS[room]) return `/static/rooms/${room}.jpg`;
  const fixed = fixedPeriod(), h = new Date().getHours();            // 天色可以固定成一天四时里的一个
  const when = fixed ? { night: "night", day: "dusk", morning: "day", noon: "day" }[fixed]
    : h >= 7 && h < 17 ? "day" : (h >= 17 && h < 19) || (h >= 5 && h < 7) ? "dusk" : "night";
  return `/static/rooms/${room}_${when}.jpg`;
}
const ROOM_NAMES = { bedroom: "卧室", living: "客厅", kitchen: "厨房", hall: "玄关", closet: "衣帽间", bath: "浴室" };
// 果冻指示条：选中按钮下面的“胶囊”滑过去（rect 量位置写进 CSS 变量，::before 负责画；位置相对 padding 框，所以要减掉左框线）
function placeSegPill() {
  const seg = document.querySelector(".seg"); if (!seg) return;
  const btn = seg.querySelector(".seg-btn.active") || seg.querySelector(".seg-btn");
  if (!btn) return;
  const r = btn.getBoundingClientRect(), pr = seg.getBoundingClientRect();
  const bw = parseFloat(getComputedStyle(seg).borderLeftWidth) || 0;
  seg.style.setProperty("--pill-x", (r.left - pr.left - bw) + "px");
  seg.style.setProperty("--pill-w", r.width + "px");
  seg.classList.add("has-pill");
}
function setMode(m) {
  mode = m === "her" ? "her" : "chat";
  document.body.classList.toggle("mode-her", mode === "her");
  document.querySelectorAll(".seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === mode); b.setAttribute("aria-selected", b.dataset.mode === mode);
  });
  lsSet(MODE_KEY, mode);
  placeSegPill();
  if (mode === "chat") { $("#composer").inert = false; resumeReading(); }
  if (presenceInfo) renderPresence(presenceInfo);
  else if (!$("#stage-img").dataset.src) {
    $("#stage-img").dataset.src = roomImage("bedroom");
    $("#stage-img").style.backgroundImage = `url("${roomImage("bedroom")}")`;
  }
}
document.querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", () => { showView("chat"); setMode(b.dataset.mode); }));
$("#presence").addEventListener("click", () => { showView("chat"); setMode("her"); });
{
  // 桌面版托盘里点“她的房间”：Edge 窗口带 ?mode=her 打开；远黛自己的窗口直接调 yuandaiOpen（不重新加载页面）
  const asked = new URLSearchParams(location.search).get("mode");
  const home = lsGet(HOME_KEY, "last");
  setMode(asked === "her" || asked === "chat" ? asked : home === "last" ? lsGet(MODE_KEY, "her") : home);
}
window.yuandaiOpen = (m) => { showView("chat"); setMode(m === "chat" ? "chat" : "her"); };
// 字体晚于首帧加载会改变按钮宽度：加载完再量一次指示条；窗口变大变小也量
if (document.fonts && document.fonts.ready) document.fonts.ready.then(placeSegPill);
window.addEventListener("resize", placeSegPill);

// 设置页第二排（.set-tab）：同一条弹簧滑动的胶囊（样式在 style.css 的 .set-tabs::after）
function placeSetTabPill() {
  const bar = $("#set-tabs");
  if (!bar) return;
  const active = bar.hidden ? null : bar.querySelector(".set-tab.active:not([hidden])");
  if (!active) { bar.classList.remove("has-pill"); return; }
  bar.style.setProperty("--stab-x", active.offsetLeft + "px");
  bar.style.setProperty("--stab-y", (active.offsetTop + active.offsetHeight - 2) + "px");
  bar.style.setProperty("--stab-w", active.offsetWidth + "px");
  bar.classList.add("has-pill");
}
window.addEventListener("resize", placeSetTabPill);
if (document.fonts && document.fonts.ready) document.fonts.ready.then(placeSetTabPill);

// 设置第一排（.set-group 大类）：同一只弹簧滑动胶囊（粉色渐变 + 白字，样式在 style.css 的 .set-groups::after）
function placeSetGroupPill() {
  const bar = document.querySelector(".set-groups");
  if (!bar) return;
  const active = bar.querySelector(".set-group.active:not([hidden])");
  if (!active) { bar.classList.remove("has-pill"); return; }
  bar.style.setProperty("--sgrp-x", active.offsetLeft + "px");
  bar.style.setProperty("--sgrp-y", active.offsetTop + "px");
  bar.style.setProperty("--sgrp-w", active.offsetWidth + "px");
  bar.style.setProperty("--sgrp-h", active.offsetHeight + "px");
  bar.classList.add("has-pill");
}
window.addEventListener("resize", placeSetGroupPill);
if (document.fonts && document.fonts.ready) document.fonts.ready.then(placeSetGroupPill);

// 详情展开：兄弟元素让位（Magpie 的 RepositionThemeTransition 语法）——
// details 展开 / 收起时，同一父级的兄弟不瞬移：展开前先记位置，开合后按差值补偿，再让它弹回去。
// 只在他真的点了 summary 时记位置（程序里自动开合不算），少一点动效 / 系统关动画时整个跳过。
const FLIP_BEFORE = new WeakMap();
const springOut = "cubic-bezier(.34, 1.56, .64, 1)";
function flipSnapshot(parent) {
  const tops = new Map();
  for (const c of parent.children) { if (c.getBoundingClientRect) tops.set(c, c.getBoundingClientRect().top); }
  return tops;
}
document.addEventListener("click", (e) => {
  const sum = e.target && e.target.closest ? e.target.closest("details > summary") : null;
  if (!sum) return;
  const d = sum.closest("details");
  if (d && d.parentElement) FLIP_BEFORE.set(d, flipSnapshot(d.parentElement));
}, true);
document.addEventListener("toggle", (e) => {
  const d = e.target;
  const before = FLIP_BEFORE.get(d);
  if (!before || !d || !d.parentElement) return;
  FLIP_BEFORE.delete(d);
  if (document.documentElement.classList.contains("calm") || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  for (const [sib, oldTop] of before) {
    if (sib === d || !sib.isConnected) continue;
    const dy = oldTop - sib.getBoundingClientRect().top;
    if (Math.abs(dy) < 1) continue;
    const ownTransition = sib.style.transition, ownTransform = sib.style.transform;
    sib.style.transition = "none";
    sib.style.transform = `translateY(${dy}px)`;
    void sib.offsetHeight;
    sib.style.transition = `transform 240ms ${springOut}`;
    sib.style.transform = ownTransform || "";
    sib.addEventListener("transitionend", () => { sib.style.transition = ownTransition; sib.style.transform = ownTransform; }, { once: true });
  }
}, true);

// 房间里的字幕：像电影字幕一样只放一两句。长回答（有标题、列表、表格、代码）只放第一段，
// 下面一个“看完整的”打开对话；不再把整篇压成一行带着 | --- 1. 的乱码。
const SUB_MAX = 90;
function subtitleOf(text) {
  const src = (text || "").replace(/\r/g, "").replace(/【动作：[^】]*】/g, "").trim();
  if (!src) return { text: "", more: false };
  const blocks = src.split(/\n\s*\n/).map((b) => b.trim()).filter(Boolean);
  const isProse = (b) => !/^(#{1,6}\s|[-*+]\s|\d+[.)]\s|\||```|>)/.test(b);
  let first = blocks.find(isProse) || blocks[0];
  first = first.replace(/```[\s\S]*?```/g, "").replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replace(/[#*`>|]/g, "").replace(/\s+/g, " ").trim();
  let more = blocks.length > 1 || /```/.test(src);
  if (first.length > SUB_MAX) {
    const cut = first.slice(0, SUB_MAX);
    const end = Math.max(cut.lastIndexOf("。"), cut.lastIndexOf("！"), cut.lastIndexOf("？"), cut.lastIndexOf("；"));
    first = end > SUB_MAX * 0.4 ? cut.slice(0, end + 1) : cut.replace(/[，、,\s]*$/, "") + "…";
    more = true;
  }
  return { text: first, more };
}
// 沉浸（12-03 他说陪伴模式不够沉浸）：字幕小、停一会儿就淡出，只留一颗很淡的小星，鼠标移过去再看。
// “念过的不出字”（默认）：整句念出来的语音条不出字（小星还在，想看移过去）；办事的长回答只念了开头，剩下的小字显示
// chrome：顶上的按钮（左上角小图标、模型、右上角那排、窗口按钮、新版本）——12-04 他说主页面的按钮也要做成显隐的，
// 一直显示本来就没必要，以后还可能做成壁纸。默认平时收起，鼠标移到屏幕上边才出来（和输入框一样）
const IMM = { composer: ["yuandai-composer", "hover"], reply: ["yuandai-reply", "auto"], callsub: ["yuandai-callsub", "none"],
  chrome: ["yuandai-chrome", "hover"] };
function immPref(k) { return lsGet(IMM[k][0], IMM[k][1]); }
let subFade = 0;
function subtitleRest(text, said) {
  // 语音条念了开头 said：字幕放后面没念的那些（找 said 最后几个字在全文里的位置）
  const key = (said || "").replace(/[\s*_`]/g, "").slice(-8);
  const flat = (text || "");
  if (!key) return flat;
  let i = -1, j = 0, k = 0;
  for (; j < flat.length && k < key.length; j++) {                 // 跳过空白、Markdown 符号对齐
    if (/[\s*_`]/.test(flat[j])) continue;
    if (flat[j] === key[k]) { k++; if (k === key.length) i = j; } else { k = flat[j] === key[0] ? 1 : 0; }
  }
  return i >= 0 ? flat.slice(i + 1).replace(/^[\s。！？!?…，,]+/, "") : flat;
}
function setSubtitle(text, media) {
  if (voice.on) { lineSub(subtitleOf(text).text, true); return; }      // 打电话时：她说的话（要显示的话）在线下面
  const sub = $("#stage-sub"), pref = immPref("reply");
  media = media || {};
  const voiced = !!(media.voice && media.voice.file), part = voiced && !!media.voice.part;
  let shown = text, quiet = pref === "star";
  if (pref === "auto" && voiced) { if (part) shown = subtitleRest(text, media.voice.said) || text; else quiet = true; }
  const { text: t, more } = subtitleOf(shown);
  $("#stage-sub-text").textContent = t;
  sub.classList.toggle("more", !!more);
  sub.classList.toggle("empty", !t);
  sub.classList.toggle("star-only", !!t && quiet);
  sub.classList.remove("faded");
  clearTimeout(subFade);
  if (t && !quiet) subFade = setTimeout(() => sub.classList.add("faded"), Math.min(14000, Math.max(3500, 1800 + t.length * 220)));
}
// 12-03（#238 之后）他说：字和输入框中间不要再夹一个“看完整的”按钮——直接点那行字就打开对话
$("#stage-sub-text").addEventListener("click", () => {
  if (!atHome() || $("#stage-sub").classList.contains("thinking") || !$("#stage-sub-text").textContent.trim()) return;
  showView("chat"); setMode("chat");
});
function stageThinking(on) {
  const sub = $("#stage-sub");
  if (on && voice.on) return;                     // 打电话时“在想”是线上走的那个光点
  sub.classList.toggle("thinking", on);
  if (on) {
    clearTimeout(subFade);
    sub.classList.remove("faded", "star-only");
    $("#stage-sub-text").textContent = "";
    sub.classList.remove("more");
    const xi = el("img", "xi"); xi.src = xiIcon(); xi.alt = "她在想";
    $("#stage-sub-text").append(xi);
    sub.classList.remove("empty");
  }
}

// 输入框平时收起：鼠标到下面、直接打字、粘贴 / 拖文件时浮出来；有字、有附件、光标在里面时不收
// 光标在里面只在“他自己点进去 / 打字落进去”时才算（切到聊天、发完消息时程序也会把光标放进去，那种不算，不然一直收不起来）
const peek = { zone: false, drag: false, sub: false, mine: false, top: false, flash: 0 };
const TOP_ZONE = 84;                             // 鼠标在屏幕最上面这一条里：顶上的按钮出来
function topBusy() {                             // 菜单开着、正在更新、用键盘走到了顶上的按钮：不收
  const a = document.activeElement;
  return !$("#switch-panel").hidden || $("#update-pill").classList.contains("busy")
    || !!(a && a !== document.body && a.closest && a.closest(".topbar, .sidebar, .winctl, .presence") && a.matches(":focus-visible"));
}
// 顶上的按钮亮一会儿（新版本刚出来、触屏点了上边）
function revealTop(ms) {
  clearTimeout(peek.flash);
  document.body.classList.add("top-flash");
  peek.flash = setTimeout(() => { document.body.classList.remove("top-flash"); }, ms);
}
function atHome() { return mode === "her" && document.body.dataset.view === "chat"; }
function composerBusy() {
  const t = $("#input");
  return (document.activeElement === t && peek.mine) || !!t.value.trim() || !$("#pending-images").hidden;
}
function updatePeek() {
  document.body.classList.toggle("composer-peek", peek.zone || peek.drag || composerBusy());
  document.body.classList.toggle("sub-peek", peek.sub);
  document.body.classList.toggle("top-peek", peek.top || topBusy());
}
function applyImm() {
  document.body.classList.toggle("composer-hover", immPref("composer") === "hover");
  document.body.classList.toggle("chrome-hover", immPref("chrome") === "hover");
  document.body.dataset.callsub = immPref("callsub");
  poke();
  updatePeek();
}
let idleTimer = 0;
function poke() {
  document.body.classList.remove("ui-idle");
  clearTimeout(idleTimer);
  if (immPref("chrome") !== "idle") return;
  idleTimer = setTimeout(() => {
    const menu = !$("#switch-panel").hidden || $("#update-pill").classList.contains("busy");
    if (atHome() && !menu && !composerBusy() && !peek.zone) document.body.classList.add("ui-idle"); else poke();
  }, 4000);
}
document.addEventListener("mousemove", (e) => {
  poke();
  if (!atHome()) { if (peek.zone || peek.sub || peek.top) { peek.zone = peek.sub = peek.top = false; updatePeek(); } return; }
  const nearRail = document.body.classList.contains("letter-left") ? e.clientX < 92 : e.clientX > innerWidth - 92;
  const top = e.clientY < TOP_ZONE || nearRail;
  if (top !== peek.top) { peek.top = top; updatePeek(); }
  const zone = e.clientY > innerHeight - 176 && Math.abs(e.clientX - innerWidth / 2) < $("#xi").clientWidth / 2 + 18;
  const r = $("#stage-sub").getBoundingClientRect();
  const sub = r.width > 0 && e.clientX > r.left - 24 && e.clientX < r.right + 24 && e.clientY > r.top - 24 && e.clientY < r.bottom + 16;
  if (zone !== peek.zone || sub !== peek.sub) { peek.zone = zone; peek.sub = sub; updatePeek(); }
}, { passive: true });
["mousedown", "wheel", "touchstart"].forEach((t) => document.addEventListener(t, poke, { passive: true }));
document.documentElement.addEventListener("mouseleave", () => { if (peek.zone || peek.top) { peek.zone = peek.top = false; updatePeek(); } });
document.addEventListener("touchstart", (e) => { const p = e.touches && e.touches[0]; if (p && p.clientY < TOP_ZONE) revealTop(4000); }, { passive: true });
document.addEventListener("focusin", () => setTimeout(updatePeek, 0));
document.addEventListener("focusout", () => setTimeout(updatePeek, 0));
["focus", "blur", "input"].forEach((t) => $("#input").addEventListener(t, () => setTimeout(updatePeek, 0)));
$("#composer").addEventListener("pointerdown", () => { peek.mine = true; });
$("#input").addEventListener("input", () => { peek.mine = true; });
$("#input").addEventListener("blur", () => { peek.mine = false; });
// 程序把光标放进收起来的输入框（切到聊天、发完消息）：拿出来，不然空格变成打空格、叫不了她
$("#input").addEventListener("focus", () => {
  if (atHome() && document.body.classList.contains("composer-hover") && !peek.mine && !$("#input").value) $("#input").blur();
});
document.addEventListener("dragenter", () => { if (atHome()) { peek.drag = true; updatePeek(); } });
["drop", "dragend"].forEach((t) => document.addEventListener(t, () => { peek.drag = false; setTimeout(updatePeek, 0); }));
document.addEventListener("dragleave", (e) => { if (!e.relatedTarget) { peek.drag = false; updatePeek(); } });
// 直接打字：字落进输入框（输入法开始拼字时也是）。空格留给“开始 / 结束语音”
document.addEventListener("keydown", (e) => {
  poke();
  if (e.key === "Tab") peek.mine = true;          // 用 Tab 走到输入框也算他自己进去的
  if (!atHome() || e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
  if (e.key === "Escape" && document.activeElement === $("#input") && !$("#input").value.trim()) { $("#input").blur(); return; }
  const t = e.target;
  if (t && (t.tagName === "TEXTAREA" || t.tagName === "INPUT" || t.tagName === "SELECT" || t.isContentEditable)) return;
  if ((e.key.length === 1 && e.key !== " ") || e.key === "Process") { peek.mine = true; $("#input").focus(); updatePeek(); }
});
document.addEventListener("paste", () => { if (atHome()) setTimeout(updatePeek, 0); });
applyImm();
// 陪伴模式下按空格：开始 / 结束语音通话（光标在输入框里时空格还是空格）
document.addEventListener("keydown", (e) => {
  if (e.code !== "Space" || mode !== "her" || e.repeat || !$("#view-chat").classList.contains("active")) return;
  const t = e.target;
  if (t && (t.tagName === "TEXTAREA" || t.tagName === "INPUT" || t.tagName === "SELECT" || t.isContentEditable || t.tagName === "BUTTON")) return;
  e.preventDefault();
  if (voice.on) hangUpByUser(); else { voice.userHung = false; startVoice("", "space"); }
});

// ================================================================ 她此刻：在哪个房间、在做什么（顶上的光球 + 右边的小窗 + 陪伴的背景）
function renderPresence(info) {
  presenceInfo = info;
  const s = info.state;
  let where = "在家", doing = "", room = "bedroom", roomName = "她的家";
  if (s) {
    room = s.room || room;
    roomName = (info.rooms && info.rooms[room]) || ROOM_NAMES[room] || roomName;
    doing = (s.activity && s.activity.text) || "";
    if (s.phase === "at_screen" || s.phase === "turned") doing = s.speaking ? "在跟你说话" : "在看着你";
    else if (s.move) doing = "正在走过去";
    if (s.thinking || running) doing = "在想事情";
    where = roomName + (doing ? ` · ${doing}` : "");
  } else if (info.error) {
    where = "在线";
  }
  $("#presence-where").textContent = where;
  $("#presence").title = "回到她的房间";
  $("#presence-orb").classList.toggle("busy", running);
  $("#presence").classList.toggle("busy", !!(running || (s && s.thinking)));   // 她在想：左上角那颗小星呼吸变快
  $("#stage").dataset.room = room;                   // 守夜时窗外的星只在这间房的窗户那块闪
  applyIcon(themeNow());                             // 图标跟着她：想事情 / 睡着
  const img = roomImage(room);
  const bg = `url("${img}")`;
  if ($("#stage-img").dataset.src !== img) { $("#stage-img").dataset.src = img; $("#stage-img").style.backgroundImage = bg; }
  $("#stage-room").textContent = s ? `${roomName}${doing ? " · " + doing : ""}` : "";
  $("#self-place").textContent = s ? `此刻 · ${roomName}` : "此刻";
  $("#v8-self-doing").textContent = s ? doing || roomName : "房间状态暂不可用";
  $("#room-now").style.setProperty("--room-image", bg);
  if (document.body.dataset.view === "room") renderRoomSheet();     // 开着“房间和时间”时她走动了：跟着换
  renderSelfTimeline(info.today || []);
  // 今天：她家里最近的 4 件事，按时间从上往下（最新的在最下面）；小卡片里不套能滚的框
  const list = $("#today-list");
  list.innerHTML = "";
  // 同一句话连着出现好几次（比如“远黛这段时间没在运行”）只留最新的一条
  const evs = [];
  for (const e of (info.today || []).filter((e) => e.text).reverse()) {
    if (evs.some((x) => x.text === e.text)) continue;
    evs.push(e);
    if (evs.length >= 4) break;
  }
  evs.reverse();
  for (const e of evs) {
    const li = el("li");
    li.append(el("time", "", new Date(e.t * 1000).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })), el("span", "", e.text));
    list.append(li);
  }
  list.hidden = !evs.length;
}
function renderSelfTimeline(events) {
  const box = $("#v8-self-timeline");
  const rows = events.filter(e => e.text && e.t).slice(-6).reverse();
  const sig = JSON.stringify(rows.map(e => [e.t, e.text]));
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  box.replaceChildren();
  if (!rows.length) box.append(el("p", "hint", "今天还没有记录。"));
  for (const e of rows) {
    const row = el("div", "v8-timeline-row");
    row.append(el("time", "", new Date(e.t * 1000).toLocaleTimeString("zh-CN", {hour:"2-digit", minute:"2-digit"})), el("span", "", e.text));
    box.append(row);
  }
}
let learningRevision = 0;
async function loadSelfLearning() {
  const rev = ++learningRevision, box = $("#v8-self-learning");
  box.textContent = "正在读取…";
  try {
    const data = await api("/api/memories", undefined, undefined, 15000);
    if (rev !== learningRevision) return;
    const start = weekStart();
    const rows = data.memories.filter(m => ["knowledge","lesson"].includes(m.kind) && memState_(m) === "active" && m.created_at*1000 >= +start)
      .sort((a,b) => b.created_at - a.created_at);
    box.replaceChildren();
    for (const m of rows.slice(0, 5)) {
      const row = el("details");
      row.append(el("summary", "", m.content), el("p", "hint", `${memDate(m.created_at)} · ${memWho(m)}`));
      if (m.evidence) row.append(el("p", "", m.evidence));
      box.append(row);
    }
    if (!rows.length) box.textContent = "本周还没有新的学习记录。";
  } catch (_) { if (rev === learningRevision) box.textContent = "学习记录暂时读不到。"; }
}
async function loadPresence() {
  if (presenceBusy) return;
  presenceBusy = true;
  try { renderPresence(await api("/api/world")); } catch (_) { /* 后台关了：下次再试 */ } finally { presenceBusy = false; }
}
setInterval(() => { if (document.visibilityState === "visible") loadPresence(); }, 15000);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") { loadPresence(); applyTheme(); } });

// ================================================================ “今天”小窗：今天和你聊、帮你做事几次
// 以前这里和左下角写着“今天 $0.12 · 本月 $3.4”：是按公开价估的，不准（12-04 他说没有参考价值，账单去服务商后台看），拿掉了。
let costBusy = false;
async function refreshCostLine() {
  if (costBusy) return;
  costBusy = true;
  try {
    const u = await api("/api/usage");
    const sm = u.summary || u;
    if (sm.today) {
      const mini = $("#today-mini");
      mini.innerHTML = "";
      const p1 = el("p"); p1.append(el("span", "", "模型调用"), el("b", "", `${sm.today.calls || 0} 次`));
      mini.append(p1);
    }
  } catch (_) { /* 没有记录也没关系 */ } finally { costBusy = false; }
}

// ================================================================ 以前的对话（左边栏）
let currentChat = "", chatListRevision = 0, chatViewRevision = 0, historyReq = 0, chatTransitionPending = false, chatTransitionUncertain = false;
function chatTransitionControls() {
  const blocked = chatTransitionPending || chatTransitionUncertain;
  $("#new-chat").disabled = blocked;
  $("#letter-new").disabled = blocked;
  $("#send").disabled = blocked;
  $("#chat-transition-notice").hidden = !chatTransitionUncertain;
  $("#chat-transition-check").disabled = chatTransitionPending;
  document.querySelectorAll("#history-list .h-open, #history-list .h-del").forEach(b => { b.disabled = blocked; });
}
function chatTransitionBegin() {
  if (chatTransitionPending || chatTransitionUncertain) return false;
  if (!currentChat) { chatTransitionFailed("当前对话尚未读取。"); chatTransitionControls(); return false; }
  if (voice.on || voiceStarting || away.turn) { hintToast("请先结束语音通话，并等通话里的任务完成，再切换或删除对话。"); return false; }
  if (taskResumePending) { hintToast("正在继续任务，请等操作结束后再切换对话。"); return false; }
  closeMemoryUsage();
  chatViewRevision++; chatListRevision++;
  chatTransitionPending = true; chatTransitionControls(); return true;
}
function chatTransitionEnd() { chatTransitionPending = false; chatTransitionControls(); }
function chatTransitionFailed(message) {
  chatTransitionUncertain = true;
  // 不确定时露出输入框上方的恢复提示；取消切换则保留历史列表。
  showHistory(false);
  $("#chat-transition-status").textContent = message + "请先重新读取并核对；之前的请求可能稍后完成。";
  toast(message, true);
}
$("#chat-transition-check").addEventListener("click", async () => {
  if (!chatTransitionUncertain || chatTransitionPending || !confirmDraftCarry()) return;
  chatTransitionPending = true; chatTransitionControls();
  try {
    const history = await api("/api/history", undefined, undefined, 15000);
    if (!history || typeof history.chat_id !== "string" || !Array.isArray(history.messages)) throw new Error("对话记录不完整");
    clearMessages(); await loadHistory(history);
    chatTransitionUncertain = false;
    $("#chat-transition-status").textContent = "已读取当前对话；之前的请求仍可能稍后完成，请核对后再发送。";
    hintToast($("#chat-transition-status").textContent);
    loadChats();
  } catch (_) { $("#chat-transition-status").textContent = "读取失败，当前对话仍未确认，请稍后重试。"; }
  finally { chatTransitionEnd(); }
});
function agoText(t) {
  const d = new Date(t * 1000), now = new Date();
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
  const days = Math.floor((now - d) / 86400000);
  return days < 7 ? `${Math.max(1, days)} 天前` : `${d.getMonth() + 1}/${d.getDate()}`;
}
function filterChats() {
  const query = $("#history-search").value.trim().toLocaleLowerCase();
  const rows = [...$("#history-list").querySelectorAll(".history-item")];
  let matches = 0;
  for (const row of rows) {
    const visible = !query || (row.dataset.search || "").includes(query);
    row.hidden = !visible;
    if (visible) matches++;
  }
  const status = $("#history-search-status");
  status.hidden = !query;
  status.textContent = query ? (matches ? `找到 ${matches} 条` : "最近 60 条标题中没有匹配的对话。") : "";
}
$("#history-search").addEventListener("input", filterChats);
async function loadChats() {
  const revision = ++chatListRevision;
  if (chatTransitionUncertain) return;
  let r;
  try { r = await api("/api/chats"); } catch (_) { return; }
  if (revision !== chatListRevision || chatTransitionUncertain || !r || !Array.isArray(r.chats)) return;
  if (r.current && currentChat !== r.current) closeMemoryUsage();
  currentChat = r.current || currentChat;
  const box = $("#history-list");
  box.innerHTML = "";
  if (!r.chats.length) { box.append(el("div", "history-empty", "暂无历史对话")); filterChats(); return; }
  for (const c of r.chats) {
    const item = el("div", "history-item" + (c.id === currentChat ? " current" : ""));
    item.dataset.search = String(c.title || "").toLocaleLowerCase();
    const open = el("button", "h-open");
    open.type = "button";
    open.title = c.title;
    open.append(el("span", "h-title", c.title), el("small", "", agoText(c.updated)));
    open.addEventListener("click", async () => { if (await openChat(c.id)) showHistory(false); });
    const del = el("button", "h-del", "×");
    del.type = "button";
    del.title = "删掉这段对话";
    del.setAttribute("aria-label", "删掉这段对话：" + c.title);
    del.addEventListener("click", (e) => { e.stopPropagation(); deleteChat(c); });
    item.append(open, del);
    box.append(item);
  }
  filterChats();
  chatTransitionControls();
}
async function openChat(id) {
  if (!chatTransitionBegin()) return false;
  let sent = false;
  try {
    if (id !== currentChat && !confirmDraftCarry()) return false;
    if (running && id === currentChat) { showView("chat"); return true; }
    if (!await stopFirst()) return false;
    if (id === currentChat) { showView("chat"); return true; }
    chatListRevision++; sent = true;
    await api(`/api/chats/${encodeURIComponent(id)}/open`, { expected_chat_id: currentChat }, undefined, 15000);
    // 读取成功后才替换当前消息，避免读取失败丢失可见内容。
    const history = await api("/api/history", undefined, undefined, 15000);
    if (!history || typeof history.chat_id !== "string" || !Array.isArray(history.messages)) throw new Error("对话记录不完整");
    clearMessages();
    await loadHistory(history);
    showView("chat");
    loadChats();
    return true;
  } catch (e) { if (sent) chatTransitionFailed("切换结果未确认。"); else toast(e.message, true); return false; }
  finally { chatTransitionEnd(); }
}
async function deleteChat(c) {
  if (!chatTransitionBegin()) return;
  let sent = false;
  try {
    if (!confirm(`删除对话“${c.title}”？此操作不可恢复，记忆不受影响。`)) return;
    if (c.id === currentChat && (!confirmDraftCarry() || !await stopFirst())) return;
    chatListRevision++; sent = true;
    const r = await api(`/api/chats/${encodeURIComponent(c.id)}/delete`, { expected_chat_id: currentChat }, undefined, 15000);
    if (!r || typeof r.current !== "string") throw new Error("对话状态不完整");
    if (c.id === currentChat) { clearMessages(); currentChat = r.current; }
    loadChats();
  } catch (e) { if (sent) chatTransitionFailed("删除结果未确认。"); else toast(e.message, true); }
  finally { chatTransitionEnd(); }
}

// ================================================================ “她在做的事”上的小红点：没做完、可以继续的任务
async function loadTaskBadge() {
  try {
    const r = await api("/api/tasks/overview?limit=1");
    const n = r.unfinished.length;
    const b = $("#tasks-badge");
    b.textContent = n > 9 ? "9+" : String(n);
    b.hidden = !n;
    b.title = n ? `${n} 件事没做完，可以点“继续”` : "";
  } catch (_) { /* 下次再说 */ }
}
setInterval(() => { if (document.visibilityState === "visible" && !running) loadTaskBadge(); }, 60000);

// 交接（ventures.py）：她做项目卡在要他本人做的事（注册、登录、验证码、回答一个问题）时列在右上角。
// “现在去做”：在她用的浏览器里打开那一页（登录会留在她的浏览器里）；“做好了”：她马上接着做，不等他歇 10 分钟
const needsSeen = new Set(JSON.parse(localStorage.getItem("needsSeen") || "[]"));
let needsOpen = false, needsReq = 0, needsPage = 0, needsReadStale = false;
const NEEDS_PAGE_SIZE = 4;
const needsDrafts = new Map(), needsPending = new Set(), needsUncertain = new Set();
function needsHasDraft() { return [...needsDrafts.values()].some((v) => v.length > 0); }
function needsRefreshBlocked() { return needsHasDraft() || needsPending.size > 0 || needsUncertain.size > 0; }
function needsRefreshNotice() {
  const note = $("#needs-refresh-note"), blocked = needsRefreshBlocked();
  note.hidden = !needsReadStale && !blocked;
  note.textContent = needsReadStale ? "读取待办失败，显示的可能是旧内容；请重新读取后再操作。" : blocked ? "有未发送的回复或未确认的操作，暂缓刷新交接列表。" : "";
  $("#needs-retry").hidden = !needsReadStale;
}
function showNeedsPage() {
  const list = $("#needs-list"), rows = [...list.querySelectorAll(":scope > .need")];
  const nav = list.querySelector(".needs-pages");
  if (!nav) return;
  needsPage = Math.min(needsPage, Math.max(0, Math.ceil(rows.length / NEEDS_PAGE_SIZE) - 1));
  const start = needsPage * NEEDS_PAGE_SIZE, end = Math.min(start + NEEDS_PAGE_SIZE, rows.length);
  rows.forEach((row, i) => { row.hidden = i < start || i >= end; });
  list.querySelectorAll(".needs-section").forEach(heading => {
    const selector = heading.dataset.group === "sync" ? ".need[data-ask]" : ".need[data-v]";
    heading.hidden = !rows.some(row => row.matches(selector) && !row.hidden);
  });
  nav.hidden = rows.length <= NEEDS_PAGE_SIZE;
  nav.querySelector('[role="status"]').textContent = rows.length ? `${start + 1}–${end} / ${rows.length}` : "";
  nav.querySelector('[data-page="previous"]').setAttribute("aria-disabled", String(start === 0));
  nav.querySelector('[data-page="next"]').setAttribute("aria-disabled", String(end >= rows.length));
}
$("#needs-list").addEventListener("click", event => {
  const button = event.target.closest(".needs-pages button[data-page]");
  if (!button || button.getAttribute("aria-disabled") === "true") return;
  needsPage += button.dataset.page === "next" ? 1 : -1;
  showNeedsPage();
});
const needDraftKey = (venture, id) => JSON.stringify([venture, id]);
function needKey(n) { return `${n.venture}/${n.id}`; }
// 设置同步冲突（cloud_settings.py ASK_ON_CONFLICT）：Key、外部服务、平台在两台电脑上都改过，等他点一下用哪份。
// 也放在“要你做的事”里：平时不出现，只有冲突时才有一行、两个按钮
function syncAskHtml(a) {
  const when = (t) => (t ? fmtTime(t) : "");
  const localExists = a.local_exists !== false;
  return `
    <div class="need" data-ask="${escapeHtml(a.name)}" data-cloud-at="${escapeHtml(String(a.cloud_at || 0))}" data-local-at="${escapeHtml(String(a.local_at || 0))}" data-local-exists="${localExists}" data-device="${escapeHtml(a.device || "")}" data-token="${escapeHtml(a.token || "")}">
      <small>设置同步</small>
      <b>${escapeHtml(a.label)}的本机与云端版本需要核对，用哪一份？</b>
      <small>${localExists ? `这台电脑${a.local_at ? `：${when(a.local_at)} 改的` : ""}` : "这台电脑的文件已不存在，不能选择本机版本"}；云端${a.device ? `（${escapeHtml(a.device)}）` : ""}${a.cloud_at ? `：${when(a.cloud_at)} 改的` : ""}。${localExists ? "选择云端时，本机原来的文件会先备份。" : "选择云端后会重新创建文件。"}</small>
      <div class="need-actions">
        <button type="button" class="primary ask-keep" data-keep="local" ${localExists ? "" : "disabled"}>用这台电脑的</button>
        <button type="button" class="ask-keep" data-keep="cloud">用云端的</button>
        <button type="button" class="ask-review" hidden>重新读取冲突</button>
      </div>
      <small class="ask-status hint" role="status" aria-live="polite"></small>
    </div>`;
}
function needDestination(url) {
  if (!url) return "";
  try {
    const parsed = new URL(url);
    if ((parsed.protocol === "https:" || parsed.protocol === "http:") && parsed.host) return `将在远黛的浏览器打开：${parsed.origin}；请核对域名和打开后的页面。`;
  } catch (_) { /* 无法解析时不展示原始地址或凭据 */ }
  return "将尝试在远黛的浏览器打开网页；请核对网址。";
}
async function loadNeeds() {
  const my = ++needsReq;
  let r, asks = [];
  try {
    [r, asks] = await Promise.all([api("/api/ventures/needs"), api("/api/pi/settings/asks")]);
    if (!Array.isArray(r?.items) || !Array.isArray(asks?.items)) throw new Error("待办数据不完整");
    asks = asks.items;
  } catch (_) {
    if (my !== needsReq) return;
    needsReadStale = true; $("#needs-card").hidden = false; needsRefreshNotice(); return;
  }
  if (my !== needsReq) return;
  needsReadStale = false;
  if (needsRefreshBlocked()) { needsRefreshNotice(); return; }
  needsRefreshNotice();
  const items = r.items || [];
  const total = items.length + asks.length;
  $("#needs-card").hidden = !total;
  if (!total) return;
  if (items.some((n) => !needsSeen.has(needKey(n))) || asks.some((a) => !needsSeen.has("ask/" + a.name + "/" + a.cloud_at))) needsOpen = true;     // 有新的：自己展开
  $("#needs-count").textContent = String(total);
  const list = $("#needs-list");
  list.hidden = !needsOpen;
  $("#needs-head").setAttribute("aria-expanded", String(needsOpen));
  if (list.contains(document.activeElement)) return;                       // 他正在写回复：先不刷新
  list.innerHTML = (asks.length ? `<h4 class="needs-section" data-group="sync">设置同步冲突 · ${asks.length}</h4>${asks.map(syncAskHtml).join("")}` : "")
    + (items.length ? `<h4 class="needs-section" data-group="project">项目交接 · ${items.length}</h4>` : "") + items.map((n) => `
    <div class="need" data-v="${escapeHtml(n.venture)}" data-n="${escapeHtml(n.id)}" data-snapshot="${escapeHtml(JSON.stringify([n.t ?? null, n.what || "", n.why || "", n.url || ""]))}">
      <small>${escapeHtml(n.title)}${n.minutes ? ` · 大概 ${escapeHtml(String(n.minutes))} 分钟` : ""}</small>
      <b>${escapeHtml(n.what)}</b>
      ${n.why ? `<small>${escapeHtml(n.why)}</small>` : ""}
      ${n.url ? `<small class="need-destination">${escapeHtml(needDestination(n.url))}</small>` : ""}
      <input type="text" aria-label="${escapeHtml(n.title || "项目")}：${n.url ? "想跟她说的（可以不写）" : "回复她"}" placeholder="${n.url ? "想跟她说的（可以不写）" : "回复她"}">
      <div class="need-actions">
        ${n.url ? `<button type="button" class="primary need-go">现在去做</button>` : ""}
        <button type="button" class="${n.url ? "" : "primary "}need-done">${n.url ? "做好了" : "回复她"}</button>
        <button type="button" class="need-check" hidden>重新读取交接状态</button>
        <button type="button" class="need-reviewed" hidden disabled>已核对，继续</button>
      </div>
      <small class="need-status hint" role="status" aria-live="polite"></small>
    </div>`).join("");
  list.insertAdjacentHTML("afterbegin", `<nav class="mem-pages needs-pages" aria-label="待你处理翻页" hidden><button type="button" class="ghost small" data-page="previous">上一页</button><span class="hint" role="status" aria-live="polite"></span><button type="button" class="ghost small" data-page="next">下一页</button></nav>`);
  showNeedsPage();
  list.querySelectorAll(".need[data-v][data-n]").forEach((box) => {
    const input = box.querySelector("input");
    input.value = needsDrafts.get(needDraftKey(box.dataset.v, box.dataset.n)) || "";
  });
  items.forEach((n) => needsSeen.add(needKey(n)));
  asks.forEach((a) => needsSeen.add("ask/" + a.name + "/" + a.cloud_at));
  localStorage.setItem("needsSeen", JSON.stringify([...needsSeen].slice(-200)));
}
$("#needs-retry").addEventListener("click", () => loadNeeds());
$("#needs-head").addEventListener("click", () => {
  needsOpen = !needsOpen; $("#needs-list").hidden = !needsOpen;
  $("#needs-head").setAttribute("aria-expanded", String(needsOpen));
});
$("#needs-list").addEventListener("input", (e) => {
  const box = e.target.closest(".need[data-v][data-n]");
  if (box && e.target.matches("input")) {
    const key = needDraftKey(box.dataset.v, box.dataset.n);
    if (e.target.value) needsDrafts.set(key, e.target.value); else needsDrafts.delete(key);
    needsRefreshNotice();
  }
});
$("#needs-list").addEventListener("click", async (e) => {
  const btn = e.target.closest("button");
  const box = e.target.closest(".need");
  if (!btn || !box) return;
  // 允许核对未确认的旧操作，但读取失败时不能发起新的写入。
  if (needsReadStale && !btn.matches(".ask-review, .need-check, .need-reviewed")) {
    hintToast("请先重新读取待办"); return;
  }
  if (box.dataset.ask) {
    const key = "sync:" + box.dataset.ask, status = box.querySelector(".ask-status");
    if (btn.classList.contains("ask-review")) {
      if (needsPending.has(key)) return;
      needsPending.add(key); needsReq++; btn.disabled = true; status.textContent = "正在重新读取冲突…";
      try {
        const fresh = (await api("/api/pi/settings/asks")).items || [];
        const current = fresh.find((a) => a.name === box.dataset.ask);
        needsUncertain.delete(key);
        if (current) {
          const template = document.createElement("template"); template.innerHTML = syncAskHtml(current).trim();
          const updated = template.content.firstElementChild; box.replaceWith(updated);
          updated.querySelector(".ask-status").textContent = "已重新读取，请核对后选择。";
          updated.querySelector(".ask-keep:not(:disabled)").focus({ preventScroll: true });
        } else { box.remove(); showNeedsPage(); $("#needs-head").focus({ preventScroll: true }); }
      } catch (_) { status.textContent = "读取失败，状态仍未确认，请稍后重试。"; }
      finally { needsPending.delete(key); btn.disabled = false; needsRefreshNotice(); if (!needsRefreshBlocked()) loadNeeds(); }
      return;
    }
    if (!btn.classList.contains("ask-keep") || needsPending.has(key) || needsUncertain.has(key)) return;
    needsPending.add(key); needsReq++; needsRefreshNotice();
    box.querySelectorAll(".ask-keep").forEach((b) => { b.disabled = true; });
    status.textContent = "正在核对冲突…";
    let sent = false;
    try {
      const fresh = (await api("/api/pi/settings/asks")).items || [];
      const current = fresh.find((a) => a.name === box.dataset.ask);
      if (!current || !current.token || current.token !== box.dataset.token || String(current.cloud_at || 0) !== box.dataset.cloudAt || String(current.local_at || 0) !== box.dataset.localAt || String(current.local_exists !== false) !== box.dataset.localExists || String(current.device || "") !== box.dataset.device) {
        needsUncertain.add(key); status.textContent = "冲突已变化，请重新读取后再选择。"; return;
      }
      sent = true; status.textContent = "正在保存选择…";
      await postJson("/api/pi/settings/resolve", { name: box.dataset.ask, keep: btn.dataset.keep, token: box.dataset.token });
      toast(btn.dataset.keep === "local" ? "已用这台电脑的，云端也换成了这份" : box.dataset.localExists === "false" ? "已用云端的，重新创建了本机文件" : "已用云端的，这台电脑原来的那份已备份");
      box.remove(); showNeedsPage();
    } catch (_) {
      needsUncertain.add(key);
      status.textContent = sent ? "选择结果未确认，可能已经应用或设置已经变化。请先检查实际设置；若冲突已变化，请在云端记忆中同步设置后重新读取。" : "无法核对冲突，尚未提交选择。请重新读取后再试。";
    } finally {
      needsPending.delete(key); box.querySelector(".ask-review").hidden = !needsUncertain.has(key);
      box.querySelectorAll(".ask-keep").forEach((b) => { b.disabled = needsUncertain.has(key) || (b.dataset.keep === "local" && box.dataset.localExists === "false"); });
      needsRefreshNotice(); if (!needsRefreshBlocked()) loadNeeds();
    }
    return;
  }
  const key = needDraftKey(box.dataset.v, box.dataset.n), input = box.querySelector("input"), status = box.querySelector(".need-status");
  if (btn.classList.contains("need-check")) {
    if (!needsUncertain.has(key) || needsPending.has(key)) return;
    needsPending.add(key); needsReq++; btn.disabled = true;
    const reviewed = box.querySelector(".need-reviewed"); reviewed.disabled = true;
    status.textContent = "正在重新读取交接状态…";
    try {
      const current = ((await api("/api/ventures/needs")).items || []).find(n => n.venture === box.dataset.v && n.id === box.dataset.n);
      const same = current && JSON.stringify([current.t ?? null, current.what || "", current.why || "", current.url || ""]) === box.dataset.snapshot;
      box.dataset.reviewState = same ? "same" : "changed";
      status.textContent = same ? "这件事仍在等待。请核对实际回复和浏览器；旧请求仍可能迟到。" : "这件事已不在待办中或内容已变化。请先复制保存回复草稿，并核对实际情况；旧请求仍可能迟到。";
      reviewed.textContent = same ? "已核对，允许再次操作" : "已保存草稿，关闭这条";
      reviewed.disabled = false;
    } catch (_) { status.textContent = "读取失败，状态仍未确认，请稍后重试。"; }
    finally { needsPending.delete(key); btn.disabled = false; needsRefreshNotice(); }
    return;
  }
  if (btn.classList.contains("need-reviewed")) {
    if (btn.disabled || needsPending.has(key) || !box.dataset.reviewState) return;
    needsUncertain.delete(key); btn.hidden = true; box.querySelector(".need-check").hidden = true;
    if (box.dataset.reviewState === "changed") {
      needsDrafts.delete(key); box.remove(); showNeedsPage(); $("#needs-head").focus({ preventScroll: true });
      needsRefreshNotice(); if (!needsRefreshBlocked()) loadNeeds(); return;
    }
    delete box.dataset.reviewState; status.textContent = "已核对，请谨慎决定是否再次操作。";
    box.querySelectorAll(".need-go, .need-done").forEach((b) => { b.disabled = false; }); needsRefreshNotice(); return;
  }
  if (needsPending.has(key) || needsUncertain.has(key)) return;
  const body = { venture: box.dataset.v, need: box.dataset.n, text: input.value.trim() };
  const opening = btn.classList.contains("need-go");
  if (!opening && !box.querySelector(".need-go") && !body.text) { hintToast("请输入回复内容"); return; }
  const snapshot = input.value;
  needsPending.add(key); needsReq++; needsRefreshNotice(); input.disabled = true;
  box.querySelectorAll(".need-go, .need-done").forEach((b) => { b.disabled = true; });
  status.textContent = opening ? "正在打开…" : "正在提交…";
  try {
    if (opening) {
      await postJson("/api/ventures/needs/open", body);
      status.textContent = "已打开她的浏览器。完成操作后再点“做好了”。";
    } else {
      const r = await postJson("/api/ventures/needs/done", body);
      if (input.value !== snapshot) {
        needsDrafts.set(key, input.value); needsUncertain.add(key);
        status.textContent = "之前的回复已提交，当前编辑未发送。请先复制保存并检查实际状态。";
      } else {
        needsDrafts.delete(key); status.textContent = r.message || "记下了";
        toast(r.message || "记下了"); box.remove(); showNeedsPage();
      }
    }
  } catch (err) {
    needsUncertain.add(key);
    status.textContent = opening ? "打开结果未确认，请先检查浏览器再决定是否重试。" : "提交结果未确认，可能已提交或开始处理。请检查实际状态后再决定是否重试。";
  } finally {
    needsPending.delete(key); input.disabled = false;
    box.querySelector(".need-reviewed").hidden = !needsUncertain.has(key);
    box.querySelector(".need-reviewed").disabled = true;
    box.querySelector(".need-check").hidden = !needsUncertain.has(key);
    delete box.dataset.reviewState;
    box.querySelectorAll(".need-go, .need-done").forEach((b) => { b.disabled = needsUncertain.has(key); });
    needsRefreshNotice(); if (!needsRefreshBlocked()) loadNeeds();
  }
});
async function postJson(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Yuandai": "1" }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `请求失败（${r.status}）`);
  return d;
}
setInterval(() => { if (document.visibilityState === "visible") loadNeeds(); }, 30000);

(async () => {
  // 每一块各自加载：哪一块出错只影响它自己（以前一处出错，后面的房间、对话列表都不加载了）
  const step = async (what, fn) => {
    try { await fn(); return true; } catch (e) { console.error(what, e); toast(`${what}没加载出来：${e.message}`, true); return false; }
  };
  checkStale();
  checkUpdates();
  // 图像下载、解码都可能早于 WebView2 的第一帧。只认当前房间的实际绘制，忽略默认卧室的旧帧。
  window.yuandaiRoomReady = loadPresence().then(async () => {
    const stage = $("#stage-img");
    const painted = await new Promise(resolve => {
      let observer;
      const finish = ok => { clearTimeout(timer); observer?.disconnect(); resolve(ok); };
      const timer = setTimeout(() => finish(false), 4000);
      if (!window.PerformanceObserver?.supportedEntryTypes?.includes('element')) {
        const image = new Image();
        image.src = stage.dataset.src;
        image.decode().then(() => finish(true), () => finish(false));
        return;
      }
      observer = new PerformanceObserver(list => {
        if (list.getEntries().some(e => e.identifier === 'room' && e.url.endsWith(stage.dataset.src) && e.renderTime > 0)) finish(true);
      });
      observer.observe({type:'element', buffered:true});
    });
    if (painted) await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())));
    return painted;
  }).catch(() => false);
  const ok = await step("远黛的状态", loadState);
  loadTaskBadge(); loadPlatforms(); loadNeeds();
  step("以前的对话列表", loadChats);
  await step("这次对话", loadHistory);
  pollFeed();
  if (!ok) return;
  if (state.interrupted && state.interrupted.length) {
    toast(`有 ${state.interrupted.length} 项未完成，可在“任务”中继续`);
  }
  if (!state.configured) showView("settings");
  else { $("#input").focus(); scrollDown(true); }
})();

// ================================================================ 云端记忆（PI）
let piInfo = null, piReq = 0;
function piResult(id, text, cls) { const r = $(id); r.textContent = text; r.className = "test-result " + (cls || ""); }
function piAgo(t) {
  if (!t) return "";
  const s = Math.max(0, Math.round(Date.now() / 1000 - t));
  return s < 60 ? "刚刚" : s < 3600 ? `${Math.round(s / 60)} 分钟前` : fmtTime(t);
}
// 负数表示记忆队列不可读，不能抵消任务数，也不能当作同步成功。
function piQueueWarning(d) {
  const tasks = Number.isInteger(d.tasks_unsent) && d.tasks_unsent >= 0 ? `${d.tasks_unsent} 个任务待同步。` : "待同步任务数未知。";
  return `记忆队列暂时无法读取，待同步的记忆数量未知。${tasks}` +
    (d.syncing ? "正在同步…" : "") + (d.last_error ? `同步失败：${d.last_error}` : "");
}
let piSetupInitialized = false;
function renderPI(d) {
  // 刷新时不要在新告警旁保留旧的“已同步”，恢复后也不继续显示旧告警。
  if ((d.pending < 0 || piInfo?.pending < 0) && !$("#pi-sync").disabled) piResult("#pi-sync-result", "", "");
  piInfo = d;
  const status = $("#pi-status");
  let text, cls;
  if (d.pending < 0) {
    text = (d.signed_in ? `已登录 ${d.email || ""}。` : "未登录。") + piQueueWarning(d);
    cls = d.last_error ? "neg" : "warn";
  } else if (d.signed_in) {
    const waiting = d.pending > 0 || d.tasks_unsent > 0;
    text = `已登录 ${d.email || ""}。` + (d.last_error ? `同步没成功：${d.last_error}` :
      d.syncing ? "正在同步…" : waiting ? `待同步：${d.pending} 条记忆，${d.tasks_unsent} 个任务` :
      `记忆和任务暂无待同步${d.last_sync ? `（${piAgo(d.last_sync)}）` : ""}。`);
    cls = d.last_error ? "neg" : "ok";
  } else if (d.key_builtin) {
    text = d.active ? `未登录。${d.pending} 条记忆暂存本机，登录后自动同步。`
      : "未登录。登录后可同步数据，换电脑时使用同一账号。";
    cls = d.active ? "warn" : "";
  } else if (d.active) {
    text = `未登录。${d.pending} 条记忆暂存本机，登录后自动同步。`; cls = "warn";
  } else if (!d.key_saved) {
    text = "云端同步未开启，记忆仅保存在本机。"; cls = "";
  } else {
    text = "Key 已保存。登录后，本机记忆会迁移到云端，原文件保留只读备份。"; cls = "";
  }
  if (d.migration && d.migration.at && d.signed_in) text += ` 首次登录已迁移 ${d.migration.memories} 条记忆${d.migration.backup ? `，备份在 data/pi/backup/${d.migration.backup}` : ""}。`;
  status.textContent = text; status.className = "pi-status " + cls;
  $("#pi-setup").hidden = d.signed_in;
  if (!piSetupInitialized) { $("#pi-key-how").open = !d.key_saved; piSetupInitialized = true; }
  // 12-04 起 Key 写在程序里（默认项目）：Key 这一步收起来，只给要换别的项目的人
  $("#pi-key-summary").textContent = d.key_builtin ? "使用其他 Supabase 项目" : "配置 Publishable key";
  $("#pi-default-how").hidden = !!d.key_builtin;
  $("#pi-custom-how").hidden = !d.key_builtin;
  $("#pi-key-hint").hidden = !!d.key_builtin;
  const ss = d.settings_sync, line = $("#pi-settings");
  if (d.signed_in && ss) {
    const done = ss.items.filter((x) => x.synced).map((x) => x.label);
    let t = done.length ? `也同步了：${done.join("、")}。` : "设置还在等第一次同步。";
    if (ss.restored && ss.restored.length && ss.restored_at) t += ` ${piAgo(ss.restored_at)}从云端恢复了：${ss.restored.join("、")}。`;
    if (ss.asks && ss.asks.length) t += ` ${ss.asks.map((a) => a.label).join("、")}存在同步冲突，请在“任务 → 待你处理”中选择保留的版本。`;
    if (ss.problems && ss.problems.length) t += " " + ss.problems.map((p) => `${p.label === "_sync" ? "设置同步" : p.label}：${p.text}`).join("；");
    line.textContent = t; line.hidden = false;
    if (ss.restored_at && ss.restored_at > uiPrefsSeen && ss.restored.includes("界面偏好")) { uiPrefsSeen = ss.restored_at; loadUiPrefs(); }
  } else line.hidden = true;
  $("#pi-key").placeholder = d.key_saved ? "已保存，不改就留空" : "sb_publishable_…";
  $("#pi-key-hint").textContent = d.key_saved ? `已保存 ${d.key_masked}` : "";
  if (document.activeElement !== $("#pi-url")) $("#pi-url").value = d.url || d.default_url;
  $("#pi-login").hidden = d.signed_in || !d.key_saved;
  $("#pi-online").hidden = !d.signed_in;
  const rej = $("#pi-rejected");
  const lines = (d.rejected || []).map((r) => `“${(r.content || r.key || "").slice(0, 40)}”没有存进云端：${r.text}`)
    .concat((d.task_problems || []).map((p) => `任务 ${p.task_id} 的一条记录没有存进云端：${p.error === "conflict" ? "云端已有内容不同的同一条记录（没有覆盖）" : p.error}`));
  rej.hidden = !lines.length; rej.textContent = lines.join("\n");
}
async function loadPI() {
  const n = ++piReq;
  try { const d = await api("/api/pi"); if (n === piReq) renderPI(d); }
  catch (e) {
    const status = $("#pi-status");
    status.className = "pi-status";
    status.textContent = "读取云端账号状态失败：" + e.message;
  }
}
async function piDo(btn, resultId, fn) {
  btn.disabled = true; piResult(resultId, "请稍候…", "");
  try { await fn(); } catch (e) {
    const definite = e && typeof e.status === "number" && e.status >= 400 && e.status < 500;
    const uncertain = e && (e.unknown === true || (typeof e.status === "number" && e.status >= 500));
    if (definite) {
      piResult(resultId, `失败：${e.message}`, "neg");
      toast(`失败：${e.message}`, true);
    } else if (uncertain) {
      piResult(resultId, `未确认：${e.message}`, "");
      toast(`未确认：${e.message}`, true);
    } else {
      piResult(resultId, e.message, "neg");
      toast(e.message, true);
    }
  }
  finally { btn.disabled = false; }
}
$("#pi-save").addEventListener("click", (e) => piDo(e.currentTarget, "#pi-save-result", async () => {
  const key = $("#pi-key").value.trim();
  if (!key && !piInfo?.key_saved) throw new Error("先粘贴 Publishable key");
  ++piReq; renderPI(await api("/api/pi/config", { url: $("#pi-url").value.trim(), key }));
  $("#pi-key").value = "";
  piResult("#pi-save-result", "已保存。下一步：在下面注册或登录。", "ok");
}));
function piCreds() {
  const email = $("#pi-email").value.trim(), password = $("#pi-password").value;
  if (!email || !password) throw new Error("请填写邮箱和密码");
  return { email, password };
}
$("#pi-signin").addEventListener("click", (e) => piDo(e.currentTarget, "#pi-login-result", async () => {
  const d = await api("/api/pi/login", piCreds());
  ++piReq; renderPI(d); $("#pi-password").value = "";
  piResult("#pi-login-result", "", "");
  toast(d.migrated_now ? `已登录。原有的 ${d.migrated_now.memories} 条记忆正在搬到云端` : (d.settings_restored && d.settings_restored.length ? "已登录，设置和账本恢复成上次的样子" : "已登录"));
  setTimeout(loadPI, 3000);
}));
$("#pi-signup").addEventListener("click", (e) => piDo(e.currentTarget, "#pi-login-result", async () => {
  const d = await api("/api/pi/signup", piCreds());
  ++piReq; renderPI(d);
  if (d.confirm) piResult("#pi-login-result", "确认邮件已发送。请打开邮件中的链接，确认后返回登录。", "ok");
  else { piResult("#pi-login-result", "", ""); toast("已注册并登录"); }
}));
$("#pi-sync").addEventListener("click", (e) => piDo(e.currentTarget, "#pi-sync-result", async () => {
  const d = await api("/api/pi/sync", {});
  ++piReq; renderPI(d);
  if (d.pending < 0) {
    const warning = piQueueWarning(d);
    piResult("#pi-sync-result", warning, d.last_error ? "neg" : "warn");
    if (d.last_error) toast(warning, true);
    else hintToast(warning); // 队列状态告警不额外上报为网页程序错误
    return;
  }
  if (d.last_error) piResult("#pi-sync-result", `同步失败：${d.last_error}`, "neg");
  else if (d.pending || d.tasks_unsent) piResult("#pi-sync-result", `待同步：${d.pending || 0} 条记忆、${d.tasks_unsent || 0} 个任务尚未上传。`, "warn");
  else piResult("#pi-sync-result", "已同步", "ok");
  if (d.last_error) toast(`同步失败：${d.last_error}`, true);
  else if (d.pending || d.tasks_unsent) toast(`还有 ${d.pending || 0} 条记忆和 ${d.tasks_unsent || 0} 个任务待同步。`, false);
}));
$("#pi-signout").addEventListener("click", (e) => piDo(e.currentTarget, "#pi-sync-result", async () => {
  ++piReq; renderPI(await api("/api/pi/logout", {}));
  piResult("#pi-sync-result", "", "");
}));

// ---------------------------------------------------------------- 右键菜单
// 远黛是一个程序，不是网页：右键不出浏览器那一套（后退、刷新、另存为、检查）。
// 只在用得上的地方出一个小菜单：输入框里（剪切 / 复制 / 粘贴 / 全选）、选中了字（复制）。别处右键什么也不出。
(function contextMenu() {
  let menu = null;
  const close = () => { if (menu) { menu.remove(); menu = null; } };
  const editable = (t) => t && (t.closest("textarea, [contenteditable=true]") ||
    (t.closest("input") && /^(text|search|url|email|password|number|)$/.test(t.closest("input").type)));
  document.addEventListener("contextmenu", (e) => {
    close();
    const field = editable(e.target);
    const sel = String(window.getSelection() || "");
    if (!field && !sel) { e.preventDefault(); return; }
    e.preventDefault();
    const hasSel = field ? field.selectionStart !== field.selectionEnd : !!sel;
    const items = [];
    if (field && !field.readOnly) items.push(["剪切", hasSel, () => document.execCommand("cut")]);
    items.push(["复制", hasSel, () => document.execCommand("copy")]);
    if (field && !field.readOnly) items.push(["粘贴", true, async () => {
      try {
        const t = await navigator.clipboard.readText();
        field.focus();
        document.execCommand("insertText", false, t);
      } catch (_) { field.focus(); }
    }]);
    if (field) items.push(["全选", !!(field.value || field.textContent), () => { field.focus(); field.select ? field.select() : document.execCommand("selectAll"); }]);
    menu = el("div", "ctx-menu");
    menu.setAttribute("role", "menu");
    for (const [label, on, fn] of items) {
      const b = el("button", "", label);
      b.type = "button";
      b.disabled = !on;
      b.setAttribute("role", "menuitem");
      b.addEventListener("mousedown", (ev) => ev.preventDefault());   // 不抢走输入框的焦点和选区
      b.addEventListener("click", () => { close(); fn(); });
      menu.append(b);
    }
    document.body.append(menu);
    const r = menu.getBoundingClientRect();
    menu.style.left = Math.min(e.clientX, innerWidth - r.width - 8) + "px";
    menu.style.top = Math.min(e.clientY, innerHeight - r.height - 8) + "px";
  });
  for (const ev of ["mousedown", "scroll", "blur", "resize"]) {
    window.addEventListener(ev, (e) => { if (!(menu && e.target instanceof Node && menu.contains(e.target))) close(); }, true);
  }
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
})();

// 整个脚本跑到了最后（按钮都接上了）：告诉后台一声，日志里能看出页面是不是半路出错停下了
if (window.yuandaiReport) window.yuandaiReport("ready", `页面加载完成（${innerWidth}×${innerHeight}）`);

// ================================================================ 本机大脑（远黛自己运行 llama.cpp）
let brainTimer = null;
let brainFilled = false, brainSavePending = false, brainOperationPending = false, brainReadRevision = 0, brainDraftRevision = 0;
let brainDisabledBefore = null;
function brainBeginOperation() {
  if (brainOperationPending) return false;
  brainOperationPending = true; brainReadRevision++;
  brainDisabledBefore = new Map();
  const controls = $("#brain-card").querySelectorAll("#brain-enabled, #brain-thinking, #brain-save, #brain-restart, #brain-retune, #brain-download, #brain-get-model, #brain-models .brain-model-acts button, #brain-models .brain-model-acts input");
  for (const control of controls) { brainDisabledBefore.set(control, control.disabled); control.disabled = true; }
  return true;
}
function brainEndOperation() {
  if (brainDisabledBefore) for (const [control, disabled] of brainDisabledBefore) control.disabled = disabled;
  brainDisabledBefore = null; brainOperationPending = false;
}
const BRAIN_FORM_FIELDS = ["brain-gguf", "brain-engine", "brain-mtp", "brain-vision", "brain-yield", "brain-extra"];
const brainDraftFields = new Map();
function markBrainDraft(id) { brainDraftFields.set(id, ++brainDraftRevision); }
for (const id of BRAIN_FORM_FIELDS) {
  const mark = () => markBrainDraft(id);
  $("#" + id).addEventListener("input", mark);
  $("#" + id).addEventListener("change", mark);
}
function brainFact(label, value) {
  const row = el("div", "brain-fact");
  row.append(el("span", "hint", label), el("b", "", value));
  return row;
}
function renderBrain(b) {
  const c = b.conf || {};
  if (!brainOperationPending) $("#brain-enabled").checked = !!c.enabled;
  // 没开的时候只摆开关：“你能等多久”、想不想、自己指定、运行记录都是开了以后才有用的（12-04 他说这页东西多、不知道干嘛的）
  $("#brain-card").classList.toggle("off", !c.enabled);
  if (!brainFilled) {             // 只在第一次填表：之后刷新状态不覆盖他正在改的
    if (!brainDraftFields.has("brain-gguf")) $("#brain-gguf").value = c.gguf || "";
    if (!brainDraftFields.has("brain-engine")) $("#brain-engine").value = c.engine || "";
    $("#brain-thinking").value = b.thinking || "auto";
    if (!brainDraftFields.has("brain-mtp")) $("#brain-mtp").checked = c.mtp !== false;
    if (!brainDraftFields.has("brain-vision")) $("#brain-vision").checked = c.vision !== false;
    if (!brainDraftFields.has("brain-yield")) $("#brain-yield").checked = c.yield_to_heavy !== false;
    if (!brainDraftFields.has("brain-extra")) $("#brain-extra").value = c.extra || "";
    brainFilled = true;
  }
  if (!brainOperationPending) $("#brain-thinking").value = b.thinking || "auto";
  $("#brain-status").dataset.state = b.status;
  $("#brain-state").textContent = b.status_text || b.status;
  $("#brain-error").textContent = b.note || b.error || "";
  // 开着就显示“等了多久”：只放“正在加载模型”五个字，他分不清是半分钟还是半小时
  if (!b.note && !b.error && b.status === "starting" && b.doing && b.doing.what === "开模型" && b.doing.secs != null) {
    $("#brain-error").textContent = `已加载 ${fmtWait(b.doing.secs)}。加载时间取决于模型、硬盘和引擎；详情见下方运行记录。`;
  }
  // 更多细节（12-06 他：内容多、乱、和外面重复）：外面已经有的（模型、几路、写读多快、回一句多久、显卡内存怎么分、
  // 试过的设置、最近发生的）这里一律不再写；剩下的分四组，每组只在有内容时出现
  const facts = $("#brain-facts");
  facts.innerHTML = "";
  const m = b.model || {};
  const groups = { warn: [], why: [], read: [], did: [] };
  const add = (g, k, v) => { if (v) groups[g].push(brainFact(k, v)); };
  // 1. 要注意的：出了问题、她在处理的
  const st = b.selftest;
  if (b.broken) add("warn", "自检未通过", `更换配置后自检仍未通过（${b.broken}）。原因尚未确定，请检查引擎、模型与驱动；可尝试其他已配置模型。`);
  else if (st && !st.ok) add("warn", "自检未通过", (st.wrong || []).join("；") || "未记录原因");
  if (b.glitches) add("warn", "重复回答", `今天检测到 ${b.glitches} 次`);
  add("warn", "显存", b.memory);
  const sl = b.slow || {};
  if (b.too_slow && sl.next) add("warn", "生成较慢", (b.prefer === "speed" ? `每次回复约 ${Math.round(sl.turn || 0)} 秒` : `${fmtTps(sl.write || 0)} tok/s`) + `，备选模型：${sl.next}`);
  const lag = b.lag;
  if (b.under && lag && lag.ideal) add("warn", "速度对比", `根据模型放置位置粗略估算 ${Math.round(lag.ideal * 0.6)}–${Math.round(lag.ideal)} tok/s，` +
    `记录的速度为 ${fmtTps(lag.real)} tok/s；估算不代表设备一定能达到，差异原因需要进一步检查。`);
  const cu = b.checkup || {};
  // 体检里和上面显卡、内存条重复的（谁占了多少、空着多少）不再写
  const dupHw = /^(别的程序占着显存|开模型时别的程序占了|内存只空着|模型实际在显卡里)|这是她自己的/;
  const found = (cu.found || []).filter((x) => !dupHw.test(x));
  if (found.length) add("warn", "体检发现", found.join("；"));
  if ((cu.todo || []).length) add("warn", "处理建议", cu.todo.join("；"));
  // 2. 为什么这样跑
  const best = (b.models || []).find(r => r.using);
  add("why", "模型选择", best && best.why);
  add("why", "MTP", b.mtp_reason);
  const pf = b.profile || {}, pl = b.placement || {};
  if (b.profile && (pf.safe || pf.parallel === 1)) add("why", pf.safe ? "稳妥模式" : "只开一路", pf.safe
    ? "自检发现问题后改为一路、缓存不压缩；可能更慢，仍需检查实际回答。"
    : "一次处理一个请求，对话优先于后台任务。");
  if (pl.ctx) add("why", "上下文容量", `${Math.round(pl.ctx / 1024)}K`);
  if (pl.splits > 20) add("why", "计算分段", `拆成 ${pl.splits} 段，偏多：有的计算显卡做不了，落到了 CPU 上`);
  // 3. 读过的能不能接着用（每句要不要从头读）
  const ct = b.chat_turns || {};
  if (ct.reread) add("read", "接着读", ct.reread.say + (ct.reread.big ? `（每次约新读 ${ct.reread.big_read} 个 token）` : ""));
  if (ct.cold) add("read", "启动后首次读取", `${fmtTok(ct.cold.read_n)} token · ${fmtWait(ct.cold.secs)}`);
  const slot = b.slot || {};
  if (slot.off) add("read", "上下文缓存", "无法保存，切换任务后需重新读取。");
  else if (slot.saves || slot.restores) add("read", "磁盘缓存", `保存 ${slot.saves || 0} 次，恢复 ${slot.restores || 0} 次`);
  // 4. 她自己做的
  if (b.tuning && b.note) add("did", "正在试", b.note);
  else if (b.idle_why) add("did", (b.away || []).length ? "现在没在试" : "还没试", b.idle_why);
  const plan = b.plan || {};
  if ((plan.steps || []).length) add("did", "待测项目", plan.steps.map((x) => `${x.what}（约 ${x.min} 分钟）`).join("；") + `，共约 ${plan.min} 分钟。离开 5 分钟后开始，返回时暂停。`);
  add("did", "换了模型", b.switched);
  add("did", "上次留下的", b.leftover);
  const ad = b.advice;
  if (ad && (ad.diagnosis || (ad.results || []).length)) {
    const when = ad.at ? new Date(ad.at * 1000).toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }) : "";
    add("did", "诊断结果", `${when} ${ad.problem || ""}：${ad.diagnosis || "原因未确定"}`
      + ((ad.results || []).length ? `。做了：${ad.results.join("；")}` : "") + (ad.tell_him ? `。${ad.tell_him}` : ""));
  }
  const ver = [b.engine_label ? (/^b\d/.test(b.engine_label) ? `llama.cpp ${b.engine_label}` : b.engine_label) : b.engine_build ? `llama.cpp b${b.engine_build}` : "", st && st.ok ? (st.error ? `自检没做完（${st.error}）` : "自检通过") : ""].filter(Boolean);
  add("did", "引擎", ver.join(" · "));
  [["warn", "运行提示"], ["why", "配置依据"], ["read", "缓存与读取"], ["did", "自动优化"]].forEach(([g, title]) => {
    if (!groups[g].length) return;
    const box = el("div", "bf-group" + (g === "warn" ? " warn" : ""));
    box.append(el("h4", "", title), ...groups[g]);
    facts.append(box);
  });
  renderBrainModels(b);
  $("#brain-facts-box").hidden = !facts.childElementCount;
  renderBrainDash(b);
  // 电脑上没有模型：推荐一个（大文件，要他点）
  const rec = b.recommend;
  $("#brain-rec").hidden = !(rec && c.enabled && !m.name && b.status === "failed");
  if (rec) $("#brain-rec-text").textContent = rec.label;
  const job = b.job || {};
  const jobText = job.running ? job.progress : job.error || "";
  $("#brain-job").textContent = jobText;
  $("#brain-job").hidden = !jobText;
  $("#brain-get-model").disabled = !!job.running;
  $("#brain-download").disabled = !!job.running;
  $("#brain-used").textContent = !c.enabled ? "" : (b.used_by || []).length ? "现在在用它的：" + b.used_by.join("、")
    : "现在没在用它：在“选模型”里选“远黛自己运行（本地模型）”。";
  $("#brain-log").textContent = b.log || "（还没有）";
  const busy = job.running || b.tuning || b.doing || ["preparing", "starting", "waiting"].includes(b.status);
  clearTimeout(brainTimer);
  if (busy && $(".set-pane[data-pane=brain]").classList.contains("active")) brainTimer = setTimeout(loadBrain, 2500);
}
// 本地模型页最上面（12-06 第三版）：模型一行 → 三个大数（写 tok/s 最大）→ 显卡、内存分开 → 试过的设置 / 最近发生的
const PROFILE_KEYS = ["mtp", "parallel", "ubatch", "kv", "fa", "mm_cpu", "ctx", "lean", "safe"];
function profileName(p) {
  if (!p) return "";
  const bits = [p.mtp ? "MTP" : "普通", `${p.safe ? 1 : p.parallel} 路`, `批 ${p.ubatch}`];
  if (p.kv && p.kv !== "q8_0" && !p.safe) bits.push("缓存不压缩");
  if (p.fa === false) bits.push("不用 flash attention");
  if (p.mm_cpu) bits.push("看图文件放内存");
  if (p.ctx) bits.push(`上下文 ${Math.round(p.ctx / 1024)}K`);
  if (p.safe) bits.push("稳妥");
  return bits.join(" · ");
}
const sameProfile = (a, b) => !!(a && b) && PROFILE_KEYS.every((k) => (a[k] ?? null) === (b[k] ?? null));
function bdNum(k, v, cls, sub, big) {
  const n = el("div", "bd-num" + (big ? " big" : ""));
  n.append(el("div", "k", k));
  const vv = el("div", "v" + (cls ? " spd-" + cls : ""));
  vv.innerHTML = v;
  n.append(vv);
  if (sub) n.append(sub instanceof Node ? sub : el("div", "s", sub));
  return n;
}
function speedScale(tps) {
  // 四色刻度：0–60 tok/s，白线是现在的位置
  const sc = el("div", "bd-scale");
  [["slow", 10], ["mid", 15], ["ok", 25], ["fast", 10]].forEach(([c, w]) => { const i = el("i", "sc-" + c); i.style.flex = String(w); sc.append(i); });
  const mark = el("b"); mark.style.left = `${Math.min(100, (tps / 60) * 100)}%`;
  sc.append(mark);
  const lab = el("div", "bd-scale-lab");
  ["0", "10", "25", "50", "60+"].forEach((t) => lab.append(el("span", "", t)));
  const w = el("div"); w.append(sc, lab);
  return w;
}
// 12-07 他：开关后面一大片字点一下也会开 / 关，很容易误触。整个设置页的开关只认点开关本身
document.addEventListener("click", (e) => {
  const line = e.target.closest && e.target.closest("label.switch-line");
  if (!line || e.target.closest("input, a, button, select, textarea")) return;
  if (line.querySelector("input[type=checkbox]")) e.preventDefault();
}, true);
let brainHwTimer = 0;
function renderBrainDash(b) {
  const dash = $("#brain-dash"), c = b.conf || {}, m = b.model || {};
  dash.hidden = !c.enabled;
  if (dash.hidden) return;
  brainDoing($("#bd-doing"), b);
  const row = $("#bd-model");
  row.innerHTML = "";
  if (m.name) {
    const name = el("b", "bd-name", b.short || m.name);
    name.title = m.name;
    row.append(name);
    // 12-06 他：同一个模型的 IQ3_S、Q4_K_M 短名一样，要往下翻才看得到用的是哪个：量化紧跟在名字后面
    if (m.quant) {
      const q = el("span", "bd-quant", m.quant);
      if (m.bpw) q.append(el("small", "", ` · 每个参数约 ${m.bpw} 位`));
      q.title = "量化：把模型压小才放得进显卡。位数越多越接近原模型（完整的是 16 位），越少越省显存、能力损失越多";
      row.append(q);
    }
    const tags = [];
    if (c.gguf) tags.push("你指定的");
    if (m.gb) tags.push(`${m.gb} GB`);
    if (b.vision) tags.push("能看图");
    // 模型旁边的 LoRA 补丁（比如去审查的 abliteration-lora.gguf）：带上了写出来；带不上也说一声
    if (b.lora) tags.push(`带补丁 ${b.lora}`);
    else if (b.lora_bad) tags.push(`补丁 ${b.lora_bad.lora} 带不上`);
    if (b.profile) tags.push(`${b.profile.safe ? 1 : b.profile.parallel} 路同时`);
    if (b.profile) tags.push(b.profile.mtp ? "MTP 开着" : b.has_mtp ? "MTP 没开" : "");
    tags.filter(Boolean).forEach((t) => row.append(el("span", "bd-tag", t)));
  } else row.append(el("span", "hint", "还没挑好模型"));
  // 三个大数：优先用真实聊天（最近几句）的，没有就用她试速度时测的
  const nums = $("#bd-nums");
  nums.innerHTML = "";
  const ct = b.chat_turns || null;
  // 12-06 他：“测出来的 35 是短上下文，对比没意义”。有按聊天长度实测的就只看那些；短测只是在设置之间先筛一遍
  const all = (b.results || []).filter((r) => r.write);
  const realRes = all.filter((r) => r.real);
  // 12-07 他问“最快的”批 512 写 30.3，为什么在用写 24.0 的：她按你们聊一句的真实量（先读约 1.9 万、再写约 400 token）算谁回得快。
  // 按写多快排、标“最快”会误导：这里按回一句要多久排（turn_work），读、写都写出来
  const tw = (r) => r.turn_work || r.turn || 1e9;
  const res = (realRes.length ? realRes : all).slice().sort((x, y) => tw(x) - tw(y));
  const real = ct && ct.n && ct.write_s > 0;
  // 不把其他配置的最快成绩当成当前配置成绩；缺少当前配置长测时明确标注模型级历史记录。
  const curReal = realRes.find((r) => sameProfile(r.profile, b.profile));
  const sn = !real && !curReal && b.speed_now && b.speed_now.write ? b.speed_now : null;
  const cur = curReal || (!sn ? all.filter((r) => !r.real).slice().sort((x, y) => tw(x) - tw(y)).find((r) => sameProfile(r.profile, b.profile)) : null);
  const write = real ? ct.write_n / ct.write_s : cur ? cur.write : sn ? sn.write : 0;
  const read = ct && ct.read_s > 0 && ct.read_n ? ct.read_n / ct.read_s : cur ? cur.read : sn ? sn.read || 0 : 0;
  const tier = speedTier(write);
  const wsub = el("div", "s");
  if (tier) wsub.append(el("span", "spd-" + tier[0], tier[1]), document.createTextNode(real ? ` · 同模型和引擎 ${ct.n} 句历史记录的平滑估算，配置可能不同`
    : sn ? (b.speed_src === "live" ? " · 同模型和引擎的聊天记录，配置可能不同" : " · 同模型和引擎的历史最佳长测，配置可能不同") : cur?.real ? " · 当前配置按聊天长度实测" : " · 当前配置短测（可能偏快）"));
  else wsub.textContent = "还没测过";
  const wnum = bdNum("写", tier ? `${fmtTps(write)}<small>tok/s</small>` : "—", tier && tier[0], wsub, true);
  if (tier) wnum.append(speedScale(write));
  nums.append(wnum);
  const turn = real ? ct.avg : cur ? cur.turn_work || cur.turn : sn ? sn.turn : null;
  const waitS = real && ct.read_s != null ? ct.read_s : null;
  // 12-06 他：“等了多久”看不懂：拆成读你的话用了多久、写用了多久
  nums.append(bdNum("回一句", turn ? fmtWait(turn) : "—", "", waitS != null
    ? `读 ${fmtWait(waitS)} · 写 ${fmtWait(Math.max(0, ct.write_s || turn - waitS))}`
    : real ? "" : turn ? (cur?.real || sn ? "按你们聊天一句的量算" : "短测估的，实际会慢") : ""));
  nums.append(bdNum("读", read ? `${Math.round(read)}<small>tok/s</small>` : "—", "", ct && ct.cache_n ? `前面 ${fmtTok(Math.round(ct.cache_n))} 个上次读过，直接接着用` : ""));
  const note = el("div", "bd-note hint", "token 是模型处理文本的单位，与汉字数量不固定对应。速度分档仅供参考：写 <10 慢 · 10–25 能用 · 25–50 流畅 · ≥50 快");
  nums.append(note);
  hwBars($("#bd-hw"), b.machine || {});
  brainDays($("#bd-days"), b.days || []);
  // 她试过的设置：按回一句要多久排（她就按这个挑），读、写各多快都写出来；回一句最快的、正在用的标出来
  const tries = $("#bd-tries");
  tries.innerHTML = "";
  tries.append(el("h4", "", "测速记录" + (realRes.length ? "（按对话长度实测）" : all.length ? "（短测，仅供比较）" : "")));
  const wk = b.work_now || [];
  if (res.length) {
    const best = tw(res[0]);
    res.slice(0, 6).forEach((r, i) => {
      const using = sameProfile(r.profile, b.profile);
      const line = el("div", "bd-try" + (using ? " using" : ""));
      const t = el("div", "bd-try-t");
      t.append(el("span", "", profileName(r.profile)), el("b", "", r.turn_work || r.turn ? `一句约 ${fmtWait(tw(r))}` : "—"));
      const sub = el("div", "bd-try-s hint");
      sub.append(el("span", "spd-" + (speedTier(r.write) || ["", ""])[0], `写 ${fmtTps(r.write || 0)}`), document.createTextNode(` · 读 ${Math.round(r.read || 0)} tok/s`));
      const bar = el("div", "bd-try-bar"), fill = el("i"); fill.style.width = `${Math.min(100, (best / tw(r)) * 100)}%`; bar.append(fill);
      line.append(t, sub, bar);
      const marks = [i === 0 ? "本组预计最快" : "", using ? "在用" : ""].filter(Boolean);
      if (marks.length) t.firstChild.append(el("em", "", " " + marks.join(" · ")));
      tries.append(line);
    });
    // 写得最快的不是回一句最快的：说清楚为什么不用它
    const fw = res.slice(0, 6).reduce((a, r) => ((r.write || 0) > (a.write || 0) ? r : a), res[0]);
    if (fw !== res[0] && wk[0]) {
      tries.append(el("div", "bd-try-why hint", `按每句读约 ${fmtTok(Math.round(wk[0]))}、写约 ${Math.round(wk[1] || 0)} token 估算，写得最快的“${profileName(fw.profile)}”约需 ${fmtWait(tw(fw))}，比本组预计最快的多 ${fmtWait(Math.max(0, tw(fw) - tw(res[0])))}。实际用时会变化。`));
    } else if (wk[0]) {
      tries.append(el("div", "bd-try-why hint", `“一句”按你们聊天的实际量算：先读约 ${fmtTok(Math.round(wk[0]))} token、再写约 ${Math.round(wk[1] || 0)} token`));
    }
  } else tries.append(el("div", "hint", b.tuning ? "正在测速…" : "暂无测速记录"));
  // 最近发生的：最多 5 条，超过一天的变灰
  const recent = $("#bd-recent");
  recent.innerHTML = "";
  recent.append(el("h4", "", "最近发生的"));
  const away = (b.away || []).slice().reverse().slice(0, 5);
  if (away.length) away.forEach((e) => {
    const it = el("div", "bd-ev" + (Date.now() / 1000 - e.at > 86400 ? " old" : ""));
    it.append(el("span", "t", new Date(e.at * 1000).toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false })), el("span", "", e.what));
    recent.append(it);
  });
  else recent.append(el("div", "hint", "还没有"));
  // 这一页开着时每 5 秒更新显卡、内存
  clearTimeout(brainHwTimer);
  brainHwTimer = setTimeout(brainHwTick, 5000);
}
// 她正在做（12-07 他：“工作的过程看不到，好像卡住一样”“是把模型的思考和输出的内容显示出来滚动，进度条还是看不见具体的进度”）：
// 上面一行是哪件事、第几步、用了多久；下面是她和模型的一问一答——问了什么、读到第几个 token、想的、写的，一个字一个字往下滚。
// 一秒问一次 /api/brain/live；整页 2.5 秒刷新时这一栏不重建（滚到哪还在哪）。没在做时写上一件、为什么没做、接下来做什么，下面留着刚才的问答
let brainLiveTimer = 0, brainLiveOn = false;
const fmtMin = (s) => (s < 90 ? "1 分钟" : `${Math.round(s / 60)} 分钟`);
function brainDoing(box, b) {
  if (!box) return;
  if (!box.querySelector(".bd-doing-top")) {
    box.innerHTML = "";
    box.append(el("div", "bd-doing-top"), el("div", "bd-feed"));
  }
  box._b = b;
  doingTop(box, b.doing, b);
  if (!brainLiveOn) brainLive(box);
}
function doingTop(box, d, b) {
  const top = box.querySelector(".bd-doing-top");
  top.innerHTML = "";
  box.classList.toggle("on", !!d);
  if (d) {
    const head = el("div", "bd-doing-h");
    head.append(el("i", "bd-pulse"), el("b", "", d.what));
    if (d.n) head.append(el("span", "bd-doing-n", `第 ${Math.min(d.i || 0, d.n)} / ${d.n} 步`));
    head.append(el("span", "hint", `已经 ${fmtSecs(d.secs || 0)}` + (d.eta_s != null ? ` · 估计还要约 ${fmtMin(d.eta_s)}` : "")));
    top.append(head);
    if (d.step || d.phase) top.append(el("div", "bd-doing-now", (d.step || "") + (d.phase ? (d.step ? " — " : "") + d.phase : "")
      + ` · ${fmtSecs((d.phase ? d.phase_secs : d.step_secs) || 0)}`));
    return;
  }
  const head = el("div", "bd-doing-h");
  head.append(el("i", "bd-pulse off"), el("b", "", b.status === "ready" ? "现在没在试东西" : "现在没在做事"));
  if (b.idle_why) head.append(el("span", "hint", b.idle_why));
  top.append(head);
  const last = b.done_last;
  if (last && Date.now() / 1000 - last.at < 6 * 3600) {
    const when = new Date(last.at * 1000).toLocaleString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false });
    top.append(el("div", "bd-doing-now hint", `上一件：${when} ${last.what}，用了 ${fmtMin(last.secs)}` + (last.result ? `。${last.result}` : "")));
  }
  const steps = (b.plan || {}).steps || [];
  if (steps.length) top.append(el("div", "bd-doing-now hint", `接下来（你离开 5 分钟后）：${steps[0].what}，约 ${steps[0].min} 分钟`
    + (steps.length > 1 ? `；后面还有 ${steps.length - 1} 件，一共约 ${b.plan.min} 分钟` : "")));
}
async function brainLive(box) {
  clearTimeout(brainLiveTimer);
  const pane = $(".set-pane[data-pane=brain]");
  if (!document.body.contains(box) || !pane || !pane.classList.contains("active") || $("#brain-dash").hidden) { brainLiveOn = false; return; }
  brainLiveOn = true;
  let L = null;
  try { L = await api("/api/brain/live"); } catch (_) { /* 下一秒再问 */ }
  if (L) {
    const was = box.classList.contains("on");
    doingTop(box, L.doing, box._b || {});
    renderFeed(box.querySelector(".bd-feed"), L);
    if (was && !L.doing) loadBrain();            // 刚做完：整页刷新一次（试过的设置、最近发生的）
  }
  const active = !L || L.doing || L.feed || L.log;
  if (active) brainLiveTimer = setTimeout(() => brainLive(box), 1000);
  else brainLiveOn = false;
}
const clipHead = (s, n) => (s.length > n ? s.slice(0, n) + "…" : s);
const clipTail = (s, n) => (s.length > n ? "…" + s.slice(-n) : s);
function renderFeed(feed, L) {
  if (!feed) return;
  const atBottom = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 40, keep = feed.scrollTop;
  const thoughts = new Map();
  for (const detail of feed.querySelectorAll('details.fd-think[data-feed-id]')) {
    thoughts.set(detail.dataset.feedId, {open:detail.open, scroll:detail.querySelector('.fd-think-body').scrollTop,
      focused:document.activeElement === detail.querySelector('summary')});
  }
  const blocks = [];
  (L.recent || []).forEach((f) => blocks.push(feedBlock(f, false, thoughts)));
  if (L.feed) blocks.push(feedBlock(L.feed, true, thoughts));
  if (L.log) {
    const lg = el("div", "fd-blk");
    lg.append(el("div", "fd-h", "▶ 引擎在开：运行记录"), el("div", "fd-log", L.log));
    blocks.push(lg);
  }
  feed.hidden = !blocks.length;
  feed.replaceChildren(...blocks);
  for (const detail of feed.querySelectorAll('details.fd-think[data-feed-id]')) {
    const previous = thoughts.get(detail.dataset.feedId);
    if (!previous) continue;
    detail.querySelector('.fd-think-body').scrollTop = previous.scroll;
    if (previous.focused && document.activeElement === document.body) detail.querySelector('summary').focus({preventScroll:true});
  }
  feed.scrollTop = atBottom ? feed.scrollHeight : keep;
}
function feedBlock(f, cur, thoughts = new Map()) {
  const blk = el("div", "fd-blk" + (cur ? " cur" : ""));
  const h = el("div", "fd-h", (cur ? "▶ " : f.error ? "✗ " : "✓ ") + f.title);
  const stat = [];
  if (!cur && f.write_tps) stat.push(`写 ${fmtTps(f.write_tps)} tok/s`);
  if (!cur && f.read_tps && f.read_total > 1000) stat.push(`读 ${Math.round(f.read_tps)} tok/s`);
  stat.push(fmtSecs(f.secs || 0));
  h.append(el("span", "hint", " · " + stat.join(" · ")));
  blk.append(h);
  if (f.ask) blk.append(el("div", "fd-ask", "问：" + (cur ? f.ask : clipHead(f.ask, 90))));
  if (cur && !f.n_out) {
    const pct = f.read_total ? Math.floor((f.read / f.read_total) * 100) : 0;
    blk.append(el("div", "fd-read", f.read_total ? `正在读：${(f.read || 0).toLocaleString()} / ${f.read_total.toLocaleString()} token（${pct}%）`
      : "正在读提示…"));
  }
  if (f.think) {
    const detail = el('details', 'fd-think');
    if (typeof f.id === 'string' && f.id) { detail.dataset.feedId = f.id; detail.open = !!thoughts.get(f.id)?.open; }
    detail.append(el('summary', '', `思考过程（${f.think.length} 字${cur ? '，进行中' : ''}）`), el('div', 'fd-think-body', f.think));
    blk.append(detail);
  }
  if (f.out || cur) {
    const out = el("div", "fd-out", cur ? f.out || "" : clipTail(f.out, 220));
    if (cur && f.n_out) out.append(el("i", "fd-caret"));
    blk.append(out);
  }
  if (cur && f.n_out) blk.append(el("div", "fd-stat hint", `已写 ${f.n_out} token` + (f.write_tps ? ` · ${fmtTps(f.write_tps)} tok/s` : "")));
  if (f.error) blk.append(el("div", "fd-err", f.error));
  return blk;
}
// 最近 7 天（PLAN_BRAIN_PAGE 第六节第 4 条）：每天聊天的写 tok/s 连成线，按四档上色；虚线是 10 tok/s（低于它算慢）；
// 换了模型的那天竖一条细线。上面一行是 7 天合起来：几句、平均写多快、一句平均多久。没聊的日子不画点、线断开
function brainDays(box, days) {
  box.innerHTML = "";
  const has = days.filter((d) => d.n);
  const head = el("div", "bd-days-h");
  head.append(el("h4", "", "最近 7 天"));
  box.append(head);
  if (!has.length) { box.append(el("div", "hint", "暂无本地模型的每日速度记录")); return; }
  const n = has.reduce((a, d) => a + d.n, 0), w = has.reduce((a, d) => a + (d.w || 0), 0), ws = has.reduce((a, d) => a + (d.ws || 0), 0);
  const secs = has.reduce((a, d) => a + (d.secs || 0), 0), tps = ws > 0 ? w / ws : 0, tier = speedTier(tps);
  const sum = el("span", "hint");
  sum.append(document.createTextNode(`${n} 句 · 平均 `));
  if (tier) sum.append(el("b", "spd-" + tier[0], `${fmtTps(tps)} tok/s`)); else sum.append(document.createTextNode("—"));
  sum.append(document.createTextNode(` · 一句平均 ${fmtWait(secs / n)}`));
  head.append(sum);
  const key = el("span", "bd-days-key hint");
  key.append(el("i", "slow-dash"), document.createTextNode("10 tok/s，低于它算慢"));
  head.append(key);
  const W = 700, H = 150, L = 34, R = 14, T = 22, B = 34;
  const top = Math.max(20, Math.ceil(Math.max(...has.map((d) => d.tps || 0)) * 1.25 / 5) * 5);
  const x = (i) => L + (i * (W - L - R)) / (days.length - 1 || 1), y = (v) => T + (1 - Math.min(v, top) / top) * (H - T - B);
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("class", "bd-days-svg");
  const add = (tag, attrs, text) => {
    const e = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, v]) => e.setAttribute(k, v));
    if (text != null) e.textContent = text;
    svg.append(e); return e;
  };
  [0, top / 2, top].forEach((v) => { add("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "grid" }); add("text", { x: L - 6, y: y(v) + 4, class: "ax", "text-anchor": "end" }, String(Math.round(v))); });
  add("line", { x1: L, x2: W - R, y1: y(10), y2: y(10), class: "slow-line" });
  const nd = new Date(), today = `${nd.getFullYear()}-${String(nd.getMonth() + 1).padStart(2, "0")}-${String(nd.getDate()).padStart(2, "0")}`;
  let seg = [];
  const flush = () => { if (seg.length > 1) add("polyline", { points: seg.join(" "), class: "trend" }); seg = []; };
  days.forEach((d, i) => { if (d.tps) seg.push(`${x(i)},${y(d.tps)}`); else flush(); });
  flush();
  days.forEach((d, i) => {
    const [, mo, da] = d.day.split("-").map(Number);
    add("text", { x: x(i), y: H - 16, class: "ax day", "text-anchor": "middle" }, d.day === today ? "今天" : `${mo}/${da}`);
    add("text", { x: x(i), y: H - 3, class: "ax", "text-anchor": "middle" }, d.n ? `${d.n} 句` : "");
    if (d.switched) {
      add("line", { x1: x(i), x2: x(i), y1: T - 6, y2: H - B, class: "switch" });
      add("text", { x: x(i) + 4, y: T - 8, class: "switch-t" }, "换了模型");
    }
    if (!d.tps) return;
    const t = speedTier(d.tps) || ["", ""];
    const g = add("g", { class: "pt spd-" + t[0] });
    const c = document.createElementNS(NS, "circle");
    c.setAttribute("cx", x(i)); c.setAttribute("cy", y(d.tps)); c.setAttribute("r", 4.5);
    const v = document.createElementNS(NS, "text");
    v.setAttribute("x", x(i)); v.setAttribute("y", y(d.tps) - 9); v.setAttribute("text-anchor", "middle"); v.textContent = fmtTps(d.tps);
    const tip = document.createElementNS(NS, "title");
    tip.textContent = `${d.day}：${d.n} 句，写 ${fmtTps(d.tps)} tok/s（${t[1]}），一句平均 ${fmtWait(d.turn || 0)}` + (d.models.length ? `\n用的模型：${d.models.join("、")}` : "");
    g.append(tip, c, v);
  });
  box.append(svg);
}
async function brainHwTick() {
  clearTimeout(brainHwTimer);
  const pane = $(".set-pane[data-pane=brain]");
  if (!pane || !pane.classList.contains("active") || $("#brain-dash").hidden || document.body.dataset.view !== "settings") return;
  try { hwBars($("#bd-hw"), await api("/api/brain/machine")); } catch (_) { /* 下次再查 */ }
  brainHwTimer = setTimeout(brainHwTick, 5000);
}
// 电脑上的模型：保留完整清单，按页展示；自动刷新时保留操作焦点。
const BRAIN_MODEL_PAGE_SIZE = 4;
let brainModelPage = 0;
function showBrainModelPage() {
  const rows = [...$("#brain-models").children], nav = $("#brain-models-pages");
  brainModelPage = Math.min(brainModelPage, Math.max(0, Math.ceil(rows.length / BRAIN_MODEL_PAGE_SIZE) - 1));
  const start = brainModelPage * BRAIN_MODEL_PAGE_SIZE, end = Math.min(start + BRAIN_MODEL_PAGE_SIZE, rows.length);
  rows.forEach((row, i) => { row.hidden = i < start || i >= end; });
  nav.hidden = rows.length <= BRAIN_MODEL_PAGE_SIZE;
  nav.querySelector('[role=status]').textContent = rows.length ? `${start + 1}–${end} / ${rows.length}` : '';
  nav.querySelector('[data-page=previous]').setAttribute('aria-disabled', String(start === 0));
  nav.querySelector('[data-page=next]').setAttribute('aria-disabled', String(end >= rows.length));
}
$("#brain-models-pages").addEventListener('click', event => {
  const button = event.target.closest('button[data-page]');
  if (!button || button.getAttribute('aria-disabled') === 'true') return;
  brainModelPage += button.dataset.page === 'next' ? 1 : -1;
  showBrainModelPage();
});
function renderBrainModels(b) {
  const list = b.models || [], box = $("#brain-models-box"), wrap = $("#brain-models");
  const focused = document.activeElement?.closest('#brain-models .brain-model');
  const focusPath = focused?.dataset.path, focusAction = focused && document.activeElement.dataset.brainAction;
  box.hidden = !list.length;
  if (!list.length) {
    wrap.innerHTML = ''; brainModelPage = 0; showBrainModelPage();
    if (focusPath && document.activeElement === document.body && document.body.dataset.view === 'settings' && $('.set-pane[data-pane=brain]').classList.contains('active')) $('#brain-enabled').focus({preventScroll:true});
    return;
  }
  if (focusPath && focusAction) {
    const index = list.findIndex(m => m.path === focusPath);
    if (index >= 0) brainModelPage = Math.floor(index / BRAIN_MODEL_PAGE_SIZE);
  }
  const c = b.conf || {}, ex = c.exclude || [];
  const using = list.find((m) => m.using);
  $("#brain-models-sum").textContent = `找到 ${list.length} 个` + (using ? ` · 在用 ${using.name}` : "") + (ex.length ? ` · 排除了 ${ex.length} 个` : "");
  wrap.innerHTML = "";
  list.forEach((m) => {
    const row = el("div", "brain-model");
    row.dataset.verdict = m.verdict; row.dataset.path = m.path;
    const nB = (x) => (x >= 10 ? Math.round(x) : x);
    // 查表的参数（Qwen4 的 n-gram 表之类）另写：不做计算、不进显卡，不算进参数量和能力（12-06：以前写成“56B（每次用 24B）”）
    const size = m.total ? `${m.counted ? "" : "估计"}${nB(m.total)}B 参数${m.active && m.active < m.total ? `（每次用 ${nB(m.active)}B）` : ""}`
      + (m.lookup ? `，另有 ${nB(m.lookup)}B 查表参数（不进显卡）` : "") : "";
    // 挑模型就按这个数（12-06 他：能力优先，每秒写 10 tok 左右就算能用）：没实测的写估计值。
    // 20 以下留一位小数：实测 9.6 以前写成“每秒写 10 tok — 备选：不到 10”
    const real = m.speed ? `${m.measured ? "实测" : "估计"}每秒写 ${m.speed >= 20 ? Math.round(m.speed) : String(+m.speed.toFixed(1))} tok` : "";
    const quant = m.quant ? `${m.quant} 量化${m.bpw ? `（每个参数约 ${m.bpw} 位，完整的是 16 位）` : ""}` : "";
    const tag = m.using ? "当前使用 · " : (m.verdict === "best" ? "推荐 · " : "");
    // 能力：考过题的写成绩，没考过的写明是估的（12-06 他：判断强弱可能不靠谱）
    const smart = m.exam ? `考题对了 ${m.exam.right}/${m.exam.n}` : (m.skill_src === "sibling" ? "能力按同一个模型考过的折算" : (m.ability && !["no", "bad", "excluded"].includes(m.verdict) ? "能力是估的（还没考）" : ""));
    row.append(el("b", "", m.name));
    const acts = el("div", "brain-model-acts");
    const pinned = c.gguf && c.gguf.toLowerCase() === m.path.toLowerCase();
    if (!["no", "bad", "excluded"].includes(m.verdict) && !pinned) {
      const use = el("button", "ghost small", "固定使用");
      use.type = "button"; use.dataset.brainAction = "use";
      use.setAttribute("aria-label", `固定使用 ${m.name}`);
      use.title = "清空“模型文件”路径并保存可恢复自动选择";
      use.addEventListener("click", () => {
        if (brainOperationPending) return;
        if (brainDraftFields.has("brain-gguf") && $("#brain-gguf").value !== m.path && !confirm("这会替换尚未保存的模型文件路径，确定吗？")) return;
        $("#brain-gguf").value = m.path; markBrainDraft("brain-gguf");
        brainAction("/api/brain", { gguf: m.path }, "已固定使用此模型", ["brain-gguf"]);
      });
      acts.append(use);
    }
    const lab = el("label", "switch-line"), cb = el("input");
    cb.type = "checkbox"; cb.dataset.brainAction = "exclude"; cb.setAttribute("aria-label", `不使用 ${m.name}`);
    cb.checked = ex.some((x) => x.toLowerCase() === m.path.toLowerCase());
    cb.addEventListener("change", () => {
      if (brainOperationPending) { cb.checked = !cb.checked; return; }
      const next = ex.filter((x) => x.toLowerCase() !== m.path.toLowerCase());
      if (cb.checked) next.push(m.path);
      brainAction("/api/brain", { exclude: next }, cb.checked ? "已排除此模型" : "已取消排除");
    });
    lab.append(cb, el("span", "", "不用"));
    acts.append(lab);
    row.append(acts);
    row.append(el("small", "hint", [tag + [size, quant, m.gb ? `${m.gb} GB` : "", m.mtp ? "带 MTP" : "", real, smart].filter(Boolean).join(" · "), m.why].filter(Boolean).join(" — ")));
    wrap.append(row);
  });
  showBrainModelPage();
  if (focusPath && focusAction && document.activeElement === document.body && box.open && document.body.dataset.view === 'settings' && $('.set-pane[data-pane=brain]').classList.contains('active')) {
    const row = [...wrap.children].find(item => item.dataset.path === focusPath && !item.hidden);
    const control = row && [...row.querySelectorAll('[data-brain-action]')].find(item => item.dataset.brainAction === focusAction);
    (control || box.querySelector('summary')).focus({preventScroll:true});
  }
}
async function loadBrain() {
  if (brainOperationPending) return;
  const revision = ++brainReadRevision;
  try { const info = await api("/api/brain"); if (revision === brainReadRevision && !brainOperationPending) renderBrain(info); }
  catch (e) { if (revision === brainReadRevision && !brainOperationPending) $("#brain-result").textContent = e.message; }
}
async function brainAction(path, body, okText, savedFields = []) {
  const out = $("#brain-result"), savingForm = savedFields.length > 0;
  if (!brainBeginOperation()) { out.textContent = "上一项本地模型操作还在进行，请稍等。"; return; }
  const snapshot = new Map(savedFields.map((id) => [id, brainDraftFields.get(id)]));
  if (savingForm) brainSavePending = true;
  out.textContent = "…"; out.className = "test-result";
  try {
    const info = await api(path, body === undefined ? {} : body);
    for (const [id, revision] of snapshot) if (brainDraftFields.get(id) === revision) brainDraftFields.delete(id);
    brainSavePending = false; brainEndOperation(); renderBrain(info);
    out.textContent = savingForm && savedFields.some((id) => brainDraftFields.has(id)) ? "已保存提交的设置；新的修改尚未保存。" : okText;
    out.className = "test-result ok";
    setTimeout(loadBrain, 1500);
  } catch (e) {
    brainSavePending = false; brainEndOperation();
    out.textContent = "操作结果未确认，请核对状态：" + e.message; out.className = "test-result err"; toast(out.textContent, true);
    loadBrain();
  } finally { if (brainOperationPending) { brainSavePending = false; brainEndOperation(); } }
}
$("#brain-enabled").addEventListener("change", async (e) => {
  const out = $("#brain-result"), want = e.target.checked;
  if (!brainBeginOperation()) { e.target.checked = !want; out.textContent = "上一项本地模型操作还在进行，请稍等。"; return; }
  out.textContent = "…"; out.className = "test-result";
  try {
    const r = await api("/api/brain", { enabled: want, thinking: $("#brain-thinking").value });
    if (typeof loadState === "function") { await loadState(); if (typeof updateSwitcher === "function") updateSwitcher(); }
    brainEndOperation(); renderBrain(r);
    const sb = r.switched_back;
    const msg = want ? "正在准备本地模型。"
      : sb ? `本地模型已关闭，已切回云端 ${sb.name} · ${sb.model}` : "本地模型已关闭。";
    out.textContent = msg; out.className = "test-result ok"; toast(msg);
    setTimeout(loadBrain, 1500);
  } catch (er) {
    brainEndOperation(); out.textContent = "操作结果未确认，请核对状态：" + er.message; out.className = "test-result err"; toast(out.textContent, true);
    loadBrain();
  } finally { if (brainOperationPending) brainEndOperation(); }
});
$("#brain-thinking").addEventListener("change", (e) => brainAction("/api/brain", { thinking: e.target.value }, "已保存"));
$("#brain-save").addEventListener("click", () => brainAction("/api/brain", {
  gguf: $("#brain-gguf").value.trim(), engine: $("#brain-engine").value.trim(), mtp: $("#brain-mtp").checked,
  vision: $("#brain-vision").checked, yield_to_heavy: $("#brain-yield").checked, extra: $("#brain-extra").value,
}, "已保存", BRAIN_FORM_FIELDS));
$("#brain-restart").addEventListener("click", () => brainAction("/api/brain/restart", {}, "正在重新启动"));
$("#brain-retune").addEventListener("click", () => brainAction("/api/brain/retune", {}, "离开 5 分钟后重新测速"));
$("#brain-download").addEventListener("click", () => brainAction("/api/brain/engine", {}, "开始更新"));
$("#brain-get-model").addEventListener("click", () => brainAction("/api/brain/model", {}, "已开始后台下载，完成后尝试启动模型"));
$("#brain-scan").addEventListener("click", async () => {
  const out = $("#brain-scan-result"), list = $("#brain-gguf-list");
  out.textContent = "正在找（最多十来秒）…";
  try {
    const r = await api("/api/brain/scan", {});
    list.innerHTML = "";
    if (!r.found.length) { out.textContent = "没找到 .gguf 文件，可以直接把路径粘贴进来"; list.hidden = true; return; }
    list.append(el("option", "", `找到 ${r.found.length} 个，选一个…`));
    r.found.forEach((f) => { const o = el("option", "", `${f.name}（${f.gb} GB）`); o.value = f.path; list.append(o); });
    list.hidden = false; out.textContent = "";
  } catch (e) { out.textContent = e.message; }
});
$("#brain-gguf-list").addEventListener("change", (e) => {
  if (!e.target.value) return;
  if (brainDraftFields.has("brain-gguf") && $("#brain-gguf").value !== e.target.value && !confirm("这会替换尚未保存的模型文件路径，确定吗？")) { e.target.value = ""; return; }
  $("#brain-gguf").value = e.target.value; markBrainDraft("brain-gguf");
});

// ---------- 网络（net.py）：自己找代理、国内直连国外走代理、测一下各个网站
function renderNetwork(n, fillForm = true) {
  if (fillForm) {
    $("#net-mode").value = n.mode || "auto";
    $("#net-proxy").value = n.manual || "";
    $("#net-proxy-field").hidden = $("#net-mode").value !== "manual";
  }
  const dot = $("#net-status");
  if (n.mode === "off") {
    $("#net-state").textContent = "不用代理"; $("#net-source").textContent = "全部直连"; dot.dataset.state = "";
  } else if (n.proxy) {
    $("#net-state").textContent = "代理地址：" + n.proxy.replace(/^http:\/\//, "");
    $("#net-source").textContent = `（${n.source}）地址已配置，可用性请测试；实际路径可能因连接失败而切换。`; dot.dataset.state = "ready";
  } else {
    $("#net-state").textContent = n.mode === "manual" ? "未配置代理" : "未检测到代理";
    $("#net-source").textContent = n.mode === "manual" ? "当前直连，请检查手动代理地址。" : "当前直连。可以检查代理软件或手动填写地址。";
    dot.dataset.state = "yielded";
  }
}
// ================================================================ 模型组（设置 → 模型组；顶栏模型面板上面一排）
// 几个模型编成一组：日常对话用组时，同一段对话粘住同一个模型（对方的缓存还热），首字前出了问题悄悄换下一个；
// 换了不打扰他，这里看得到经过（最近 50 次）和各模型实测的情况。组跟着设置同步，测速和记录只在这台电脑上。
let mg = null, mgBusy = false, mgSaveUncertain = false, mgEpoch = 0, mgDisabledBefore = null;
function mgHasInputDraft() {
  return [...$("#mg-list").querySelectorAll("[data-mg-original]")].some((e) => e.value !== e.dataset.mgOriginal);
}
function mgCanStart() {
  if (mgBusy || mgSaveUncertain) return false;
  if (modelSwitchPending || modelSwitchUncertain || modelSettingsPending || modelSettingsUncertain) { $("#mg-result").textContent = "模型切换尚未确认，请先在顶栏重新读取状态。"; return false; }
  if (mgHasInputDraft()) { $("#mg-result").textContent = "请先完成组名或比例的编辑，再进行其他操作。"; return false; }
  return true;
}
function mgLockControls() {
  if (mgDisabledBefore) return;
  mgDisabledBefore = new Map();
  for (const e of $("#mg-card").querySelectorAll("button, input, select")) {
    if (e.id === "mg-reload") continue;
    mgDisabledBefore.set(e, e.disabled); e.disabled = true;
  }
}
function mgUnlockControls() {
  if (!mgDisabledBefore) return;
  for (const [e, disabled] of mgDisabledBefore) e.disabled = disabled;
  mgDisabledBefore = null;
}
function mgMarkUncertain(e) {
  mgSaveUncertain = true; $("#mg-reload").hidden = false;
  $("#mg-result").textContent = "操作结果未确认，可能已经生效。请先重新读取并核对：" + e.message;
  $("#mg-result").className = "test-result err";
}
const KIND_WORD = { main: "对话", background: "后台", coding: "做事", vision: "看图" };
async function loadGroups() {
  if (mgBusy || mgSaveUncertain || mgHasInputDraft()) return;
  const epoch = ++mgEpoch;
  let next;
  try { next = await api("/api/model_groups"); } catch (e) { if (epoch === mgEpoch) $("#mg-result").textContent = e.message; return; }
  if (epoch !== mgEpoch || mgBusy || mgSaveUncertain || mgHasInputDraft()) return;
  mg = next; renderGroups();
}
function mgSpeed(m) {
  const bits = [];
  if (m.ttft != null) bits.push(`首字 ${m.ttft} 秒`);
  if (m.tps) bits.push(`${Math.round(m.tps)} tok/秒`);
  return bits.join(" · ");
}
function mgMember(g, m, i, groupIndex) {
  const row = el("div", "mg-member" + (m.enabled ? "" : " off"));
  const name = el("div", "mg-m-name");
  name.append(el("b", "", m.model), el("span", "hint", ` ${m.name || providerName(m.provider)}`));
  row.append(name);
  const facts = el("div", "mg-m-facts");
  if (!m.enabled) facts.append(el("span", "mi-state bad", m.problem || "用不了"));
  else if (m.skip) facts.append(el("span", "mi-state warn", m.skip));
  if (m.tier) facts.append(el("span", "mi-state none", m.tier));
  if (m.free) facts.append(el("span", "mi-free", "免费"));
  const sp = mgSpeed(m);
  if (sp) facts.append(el("span", "hint", sp));
  if (m.ok_rate != null) facts.append(el("span", "hint", `成功 ${Math.round(m.ok_rate * 100)}%`));
  row.append(facts);
  const tools = el("div", "mg-m-tools");
  if (g.mode === "weight") {
    const w = el("input", "mg-weight");
    w.setAttribute("aria-label", `${m.model} 的使用比例`);
    w.type = "number"; w.min = 1; w.max = 1000; w.value = m.weight || 1; w.dataset.mgOriginal = w.value;
    w.dataset.mgGroup = String(groupIndex); w.dataset.mgProvider = m.provider; w.dataset.mgModel = m.model;
    w.title = "比例：数越大，用得越多";
    w.addEventListener("change", () => { g.members[i].weight = Math.max(1, parseInt(w.value, 10) || 1); mgSave(g); });
    tools.append(w);
  }
  if (g.mode === "order" && i > 0) {
    const up = el("button", "ghost small", "↑"); up.type = "button"; up.title = "上移"; up.setAttribute("aria-label", `上移 ${m.model}`);
    up.addEventListener("click", () => { const [x] = g.members.splice(i, 1); g.members.splice(i - 1, 0, x); mgSave(g); });
    tools.append(up);
  }
  const rm = el("button", "ghost small", "×"); rm.type = "button"; rm.title = "从组中移除"; rm.setAttribute("aria-label", `从组中移除 ${m.model}`);
  rm.addEventListener("click", () => { g.members.splice(i, 1); mgSave(g); });
  tools.append(rm);
  row.append(tools);
  return row;
}
const MG_MODEL_PAGE_SIZE = 8, MG_GROUP_PAGE_SIZE = 2;
let mgModelsPage = 0, mgGroupPage = 0, mgStatsModels = [], mgStatsRevision = 0, mgStatsLoaded = false;
async function loadModelUsage() {
  const revision = ++mgStatsRevision, status = $("#mg-models-status");
  status.hidden = false; status.classList.remove("err"); status.textContent = "正在读取统计…";
  loadRouteLog();
  try {
    const result = await api("/api/model_groups");
    if (revision !== mgStatsRevision) return;
    if (!result || !Array.isArray(result.models)) throw new Error("统计数据不完整");
    mgStatsLoaded = true; renderModelStats(result.models); status.hidden = true; status.textContent = "";
  } catch (_) {
    if (revision !== mgStatsRevision) return;
    status.hidden = false; status.classList.add("err");
    status.textContent = mgStatsLoaded ? "统计读取失败，显示的是上次读取的数据；请刷新重试。" : "统计读取失败，请刷新重试。";
  }
}
$("#mg-usage-refresh").addEventListener("click", loadModelUsage);
function showGroupPage() {
  const rows = [...$("#mg-list").children], nav = $("#mg-group-pages");
  mgGroupPage = Math.min(mgGroupPage, Math.max(0, Math.ceil(rows.length / MG_GROUP_PAGE_SIZE) - 1));
  const start = mgGroupPage * MG_GROUP_PAGE_SIZE, end = Math.min(start + MG_GROUP_PAGE_SIZE, rows.length);
  rows.forEach((row, i) => { row.hidden = i < start || i >= end; });
  nav.hidden = rows.length <= MG_GROUP_PAGE_SIZE;
  const drafts = rows.filter(row => [...row.querySelectorAll('[data-mg-original]')].some(input => input.value !== input.dataset.mgOriginal)).length;
  nav.querySelector('[role=status]').textContent = rows.length ? `${start + 1}–${end} / ${rows.length}${drafts ? ` · ${drafts} 组有未提交的编辑` : ''}` : '';
  nav.querySelector('[data-page=previous]').setAttribute('aria-disabled', String(start === 0));
  nav.querySelector('[data-page=next]').setAttribute('aria-disabled', String(end >= rows.length));
}
$("#mg-group-pages").addEventListener('click', (event) => {
  const button = event.target.closest('button[data-page]');
  if (!button || mgBusy || mgSaveUncertain || button.getAttribute('aria-disabled') === 'true') return;
  mgGroupPage += button.dataset.page === 'next' ? 1 : -1;
  showGroupPage();
});
$("#mg-list").addEventListener('input', showGroupPage);
function mgShowNewGroup(next, previousIds) {
  const index = next.groups.findIndex(group => !previousIds.has(group.id));
  if (index >= 0) mgGroupPage = Math.floor(index / MG_GROUP_PAGE_SIZE);
}
function renderGroups() {
  const now = $("#mg-now");
  now.innerHTML = "";
  if (mg.current) {
    now.append(el("span", "", "日常对话现在用组 "), el("b", "", mg.current.name), el("span", "hint", `（${mg.current.mode_text}，已启用 ${mg.current.size} 个）`));
    const off = el("button", "link", "改回单个模型"); off.type = "button";
    off.addEventListener("click", () => mgUse(""));
    now.append(" ", off);
  } else {
    now.append(el("span", "hint", mg.groups.length ? "日常对话现在用单个模型。点一个组的“日常用这个组”换成组。" : mg.templates.length ? "尚未创建模型组。模板根据使用记录更新成员，手动编辑后不再自动更新。" : "尚未创建模型组。"));
  }
  const tpl = $("#mg-tpl");
  $("#mg-tpl-label").hidden = !mg.templates.length;
  tpl.innerHTML = "";
  for (const t of mg.templates) {
    const b = el("button", "ghost small", t.name); b.type = "button"; b.title = t.note;
    b.addEventListener("click", async () => {
      if (!mgCanStart()) return;
      const previousIds = new Set(mg.groups.map(group => group.id));
      mgBusy = true; mgEpoch++; mgLockControls();
      try { mg = await api("/api/model_groups/template", { template: t.id }); mgShowNewGroup(mg, previousIds); mgUnlockControls(); renderGroups(); toast(`建好了“${t.name}”组`); }
      catch (e) { mgMarkUncertain(e); }
      finally { mgBusy = false; if (!mgSaveUncertain) mgUnlockControls(); }
    });
    tpl.append(b);
  }
  const list = $("#mg-list");
  list.innerHTML = "";
  for (const [groupIndex, g] of mg.groups.entries()) {
    const box = el("div", "mg-group" + (mg.main_group === g.id ? " active" : ""));
    const head = el("div", "mg-head");
    const name = el("input", "mg-name"); name.value = g.name; name.dataset.mgOriginal = name.value; name.dataset.mgGroup = String(groupIndex); name.maxLength = 30; name.title = "组名"; name.setAttribute("aria-label", "组名");
    name.addEventListener("change", () => { g.name = name.value.trim() || g.name; mgSave(g); });
    const mode = el("select", "mg-mode"); mode.setAttribute("aria-label", `${g.name} 的选用方式`);
    for (const m of mg.modes) { const o = el("option", "", m.name); o.value = m.id; o.title = m.note; mode.append(o); }
    mode.value = g.mode;
    mode.addEventListener("change", () => { g.mode = mode.value; mgSave(g); });
    head.append(name, mode);
    if (g.template) head.append(el("span", "mi-state none", "按实测自动更新"));
    const use = el("button", mg.main_group === g.id ? "ghost small" : "primary small", mg.main_group === g.id ? "日常在用" : "日常用这个组");
    use.type = "button"; use.disabled = mg.main_group === g.id;
    use.addEventListener("click", () => mgUse(g.id));
    const del = el("button", "ghost small danger", "删除"); del.type = "button";
    del.addEventListener("click", () => { if (confirm(`删除“${g.name}”组？`)) mgSave(g, true); });
    head.append(use, del);
    box.append(head);
    const note = (mg.modes.find((m) => m.id === g.mode) || {}).note;
    if (note) box.append(el("div", "hint mg-note", note));
    g.members.forEach((m, i) => box.append(mgMember(g, m, i, groupIndex)));
    const have = new Set(g.members.map((m) => `${m.provider}\n${m.model}`));
    const cands = mg.candidates.filter((c) => !have.has(`${c.provider}\n${c.model}`));
    if (cands.length && g.members.length < 12) {
      const add = el("select", "mg-add"); add.setAttribute("aria-label", `给 ${g.name} 添加模型`);
      const first = el("option", "", "＋ 加一个模型…"); first.value = ""; add.append(first);
      cands.forEach((c, i) => { const o = el("option", "", `${c.model} · ${c.name}`); o.value = i; add.append(o); });
      add.addEventListener("change", () => {
        if (add.value === "") return;
        const c = cands[+add.value];
        g.members.push({ provider: c.provider, model: c.model, weight: 1 });
        mgSave(g);
      });
      box.append(add);
    } else if (!g.members.length) box.append(el("div", "hint", "暂无可添加的模型。请先在对话的模型菜单中收藏或使用模型。"));
    list.append(box);
  }
  showGroupPage();
  $("#mg-auto-box").hidden = !mg.auto.length;
  const auto = $("#mg-auto");
  auto.innerHTML = "";
  for (const a of mg.auto) auto.append(el("div", "", `${a.model}：${a.members.join(" → ")}`));
}
function renderModelStats(models = mg?.models || []) {
  mgStatsModels = models;
  const nav = $("#mg-models-pages");
  mgModelsPage = Math.min(mgModelsPage, Math.max(0, Math.ceil(models.length / MG_MODEL_PAGE_SIZE) - 1));
  const start = mgModelsPage * MG_MODEL_PAGE_SIZE, end = Math.min(start + MG_MODEL_PAGE_SIZE, models.length);
  nav.hidden = models.length <= MG_MODEL_PAGE_SIZE;
  nav.querySelector('[role=status]').textContent = models.length ? `${start + 1}–${end} / ${models.length}` : "";
  nav.querySelector('[data-page=previous]').setAttribute('aria-disabled', String(start === 0));
  nav.querySelector('[data-page=next]').setAttribute('aria-disabled', String(end >= models.length));
  const table = $("#mg-models");
  table.innerHTML = "";
  $("#mg-models-empty").hidden = !!models.length;
  table.hidden = !models.length;
  if (models.length) {
    const head = el("tr");
    const columns = ["模型", "首字", "速度", "成功率", "次数", "档次", "路由"];
    columns.forEach((t) => head.append(el("th", "", t)));
    table.append(head);
    for (const m of models.slice(start, end)) {
      const tr = el("tr");
      const n = el("td"); n.append(el("b", "", m.model), el("span", "hint", ` ${m.provider || ""}${m.free ? " · 免费" : ""}`));
      tr.append(n, el("td", "", m.ttft != null ? fmtWait(m.ttft) : "—"), el("td", "", m.tps ? `${fmtTps(m.tps)} tok/s` : "—"),
        el("td", "", m.ok_rate != null ? `${Math.round(m.ok_rate * 100)}%` : "—"), el("td", "", String(m.calls)),
        el("td", "", m.tier || "—"), el("td", m.skip ? "mg-skip" : "", m.skip || "可尝试"));
      tr.lastElementChild.title = m.skip || "当前没有跳过原因，不代表已验证可用";
      columns.forEach((label, i) => {
        tr.children[i].setAttribute("data-label", label);
      });
      table.append(tr);
    }
  }
}
$("#mg-models-pages").addEventListener("click", (event) => {
  const button = event.target.closest('button[data-page]');
  if (!button || button.getAttribute('aria-disabled') === 'true') return;
  mgModelsPage += button.dataset.page === 'next' ? 1 : -1;
  renderModelStats(mgStatsModels);
});
// 其他组的文本框也可能还有没触发 change 的输入；整份保存前一并提交，不能在重绘时丢掉。
function mgCollectInputDrafts() {
  const changed = new Set();
  for (const input of $("#mg-list").querySelectorAll("[data-mg-original]")) {
    if (input.value === input.dataset.mgOriginal) continue;
    const group = mg.groups[Number(input.dataset.mgGroup)];
    if (!group) continue;
    if (input.classList.contains("mg-name")) {
      const value = input.value.trim() || group.name;
      if (value !== group.name || input.value !== input.dataset.mgOriginal) { group.name = value; changed.add(group); }
    } else {
      const member = group.members.find((m) => m.provider === input.dataset.mgProvider && m.model === input.dataset.mgModel);
      if (member) { member.weight = Math.max(1, parseInt(input.value, 10) || 1); changed.add(group); }
    }
  }
  return changed;
}
function mgFocusedInput() {
  const input = document.activeElement;
  if (!input || !input.matches?.("#mg-list input[data-mg-original]")) return null;
  const group = mg.groups[Number(input.dataset.mgGroup)];
  return group ? { groupId: group.id, type: input.classList.contains("mg-name") ? "name" : "weight",
    provider: input.dataset.mgProvider, model: input.dataset.mgModel } : null;
}
function mgRestoreInputFocus(focus) {
  if (!focus || document.activeElement !== document.body || document.body.dataset.view !== "settings" ||
      !$(".set-pane[data-pane=groups]").classList.contains("active")) return;
  const index = mg.groups.findIndex((g) => g.id === focus.groupId);
  if (index < 0) return;
  const inputs = $("#mg-list").querySelectorAll(`[data-mg-group="${index}"]`);
  const target = [...inputs].find((e) => focus.type === "name" ? e.classList.contains("mg-name") :
    e.classList.contains("mg-weight") && e.dataset.mgProvider === focus.provider && e.dataset.mgModel === focus.model);
  target?.focus({ preventScroll: true });
}
// 改了哪个组：整份存回去（他动过的组不再按模板自动更新）
async function mgSave(g, remove) {
  if (mgBusy || mgSaveUncertain) return;
  const focus = mgFocusedInput(), drafts = mgCollectInputDrafts();
  const previousIds = !remove && !g.id ? new Set(mg.groups.map(group => group.id).filter(Boolean)) : null;
  const groups = mg.groups.filter((x) => !(remove && x.id === g.id)).map((x) => ({
    id: x.id, name: x.name, mode: x.mode, ...(x === g || drafts.has(x) ? {} : x.template ? { template: x.template } : {}),
    members: x.members.map((m) => ({ provider: m.provider, model: m.model, weight: m.weight || 1 })),
  }));
  mgBusy = true; mgEpoch++; mgLockControls();
  const result = $("#mg-result"); result.textContent = "正在保存模型组…"; result.className = "test-result";
  try {
    const next = await api("/api/model_groups", { groups });
    mg = next; if (previousIds) mgShowNewGroup(mg, previousIds); mgUnlockControls(); renderGroups(); mgRestoreInputFocus(focus); result.textContent = [...drafts].some((group) => group !== g) ? "已保存，也保存了其他组尚未提交的名称或比例。" : "已保存。"; result.className = "test-result ok";
  } catch (e) {
    // 不能假定请求失败就没有写入，尤其新建组重发可能重复。
    mgMarkUncertain(e);
  } finally { mgBusy = false; if (!mgSaveUncertain) mgUnlockControls(); }
}
$("#mg-reload").addEventListener("click", async () => {
  if (mgBusy || !mgSaveUncertain || !confirm("重新读取会丢弃页面上尚未确认的模型组编辑。确定吗？")) return;
  mgBusy = true; mgEpoch++; $("#mg-reload").disabled = true;
  try {
    const next = await api("/api/model_groups");
    mg = next; mgSaveUncertain = false; mgUnlockControls(); renderGroups();
    $("#mg-reload").hidden = true; $("#mg-result").textContent = "已重新读取，请核对模型组。";
  } catch (e) { $("#mg-result").textContent = "读取失败，未确认的编辑仍保留：" + e.message; }
  finally { mgBusy = false; $("#mg-reload").disabled = false; }
});
async function mgUse(id) {
  if (!mgCanStart()) return;
  mgBusy = true; mgEpoch++; mgLockControls();
  try {
    const r = await api("/api/model_groups/use", { id });
    const nextState = await api("/api/state");
    mg = r; state = nextState; mgUnlockControls(); if ($("#mg-list")) renderGroups();
    updateSidebar(); updateSwitcher(); fillSettings();
    const g = id && mg.groups.find((x) => x.id === id);
    toast(r.applied === false ? `${AFTER_TURN}` : g ? `日常对话改用“${g.name}”组` : "改回单个模型");
  } catch (e) { mgMarkUncertain(e); }
  finally { mgBusy = false; if (!mgSaveUncertain) mgUnlockControls(); }
}
$("#mg-new").addEventListener("click", () => {
  if (!mg || !mgCanStart()) return;
  mg.groups.push({ id: "", name: "我的组", mode: "order", members: [] });
  mgSave(mg.groups[mg.groups.length - 1]);
});
const ROUTE_PAGE_SIZE = 5;
let routeRows = [], routePage = 0, routeRevision = 0, routeLoaded = false;
async function loadRouteLog() {
  const revision = ++routeRevision, status = $("#mg-log-status");
  status.hidden = false; status.classList.remove("err"); status.textContent = routeLoaded ? "正在刷新调用记录…" : "正在读取调用记录…";
  try {
    const r = await api("/api/model_groups/log");
    if (revision !== routeRevision) return;
    if (!r || !Array.isArray(r.rows) || !r.rows.every(row => row && Array.isArray(row.tried) && row.tried.every(attempt => attempt && typeof attempt === 'object'))) throw new Error("记录格式不完整");
    routeRows = r.rows; routeLoaded = true;
    routePage = Math.min(routePage, Math.max(0, Math.ceil(routeRows.length / ROUTE_PAGE_SIZE) - 1));
    renderRouteLog(); status.hidden = true; status.textContent = "";
  } catch (_) {
    if (revision !== routeRevision) return;
    status.hidden = false; status.classList.add("err");
    status.textContent = routeLoaded ? "调用记录读取失败，显示上次读取的数据；请刷新重试。" : "调用记录读取失败，请刷新重试。";
    $("#flow-usage").textContent = "调用记录读取失败，请在全部记录中重试。";
  }
}
function renderRouteLog() {
  const usage = $("#flow-usage");
  usage.replaceChildren();
  for (const row of routeRows.slice(0,3)) {
    const item = el("div", "flow-row", KIND_WORD[row.kind] || row.kind || "模型调用");
    item.append(el("span", "", [row.served || row.used, agoText(row.t), row.error ? "调用失败" : row.s != null ? fmtWait(row.s) : ""].filter(Boolean).join(" · ")));
    usage.append(item);
  }
  if (!routeRows.length) usage.append(el("p", "hint", "还没有调用记录。"));
  const box = $("#mg-log");
  box.innerHTML = "";
  const start = routePage * ROUTE_PAGE_SIZE;
  const pages = $("#mg-log-pages");
  pages.hidden = routeRows.length <= ROUTE_PAGE_SIZE;
  $("#mg-log-prev").setAttribute("aria-disabled", String(routePage === 0));
  $("#mg-log-next").setAttribute("aria-disabled", String(start + ROUTE_PAGE_SIZE >= routeRows.length));
  $("#mg-log-position").textContent = routeRows.length ? `${start + 1}–${Math.min(start + ROUTE_PAGE_SIZE, routeRows.length)} / ${routeRows.length}` : "";
  if (!routeRows.length) { box.append(el("p", "hint", "还没有记录。")); return; }
  for (const row of routeRows.slice(start, start + ROUTE_PAGE_SIZE)) {
    const line = el("div", "mg-row" + (row.error ? " bad" : row.tried.length > 1 ? " swap" : ""));
    const top = el("div", "mg-row-top");
    top.append(el("span", "hint", agoText(row.t)), el("span", "mi-state none", KIND_WORD[row.kind] || row.kind));
    if (row.group) top.append(el("span", "mi-state none", `组 ${row.group}`));
    top.append(el("b", "", row.error ? "调用失败" : row.used || ""));
    const bits = [];
    if (row.served) bits.push(`实际模型：${row.served}`);
    if (row.ttft != null) bits.push(`首字 ${fmtWait(row.ttft)}`);
    if (row.s != null) bits.push(`用时 ${fmtWait(row.s)}`);
    if (row.continued) bits.push("中断后已续写");
    if (bits.length) top.append(el("span", "hint", bits.join(" · ")));
    line.append(top);
    if (row.why) line.append(el("div", "hint mg-why", row.why));
    if (row.tried.length > 1 || row.error) {
      const steps = el("div", "mg-steps");
      for (const t of row.tried) steps.append(el("span", t.ok ? "mg-step ok" : "mg-step", `${t.m}：${t.r}`));
      const last = row.tried[row.tried.length - 1];
      if (row.error && !(last && last.r === row.error)) steps.append(el("span", "mg-step", row.error));
      line.append(steps);
    }
    box.append(line);
  }
}
$("#mg-log-prev").addEventListener("click", () => { if (routePage > 0) { routePage--; renderRouteLog(); } });
$("#mg-log-next").addEventListener("click", () => { if ((routePage + 1) * ROUTE_PAGE_SIZE < routeRows.length) { routePage++; renderRouteLog(); } });
// 顶栏模型面板：组放在最上面一排，一点就换成组
async function loadSwitchGroups() {
  const box = $("#switch-groups");
  let r;
  try { r = await api("/api/model_groups"); } catch (_) { box.hidden = true; return; }
  // 顶栏只读列表，不能替换设置页正在编辑或等待保存的 mg。
  box.innerHTML = "";
  box.hidden = !r.groups.length;
  if (!r.groups.length) return;
  box.append(el("span", "muted-note", "模型组"));
  for (const g of r.groups) {
    const b = el("button", "mchip" + (r.main_group === g.id ? " active" : ""), g.name);
    b.type = "button"; b.disabled = modelSwitchPending || modelSwitchUncertain || modelSettingsPending || modelSettingsUncertain;
    const n = g.members.filter((m) => m.enabled).length;
    b.title = `${g.name} · ${(r.modes.find((m) => m.id === g.mode) || {}).name || ""}：${g.members.map((m) => m.model).join("、") || "暂无模型"}（已启用 ${n} 个）`;
    b.addEventListener("click", (e) => { e.stopPropagation(); if (r.main_group === g.id || modelSwitchPending || modelSwitchUncertain) return; closeSwitcher(); mgUse(g.id); });
    box.append(b);
  }
  const more = el("button", "link", "管理…"); more.type = "button";
  more.addEventListener("click", () => { closeSwitcher(); showView("settings", "groups"); });
  box.append(more);
}

let netEditRevision = 0, netDirty = false, netSavePending = 0, netReadRevision = 0, netCheckRevision = 0, netCheckPending = false;
let netSaveQueue = Promise.resolve(), netKnown = false, netUncertain = false, netChecking = false, netReadStale = false;
function netValid(n) {
  if (!n || !["auto", "off", "manual"].includes(n.mode) || typeof n.manual !== "string") throw new Error("网络状态不完整");
  return n;
}
function netControls() {
  $("#net-save").disabled = !netKnown || netUncertain || netChecking || netReadStale;
  $("#net-check").disabled = !netKnown || netUncertain || netChecking || netReadStale || !!netSavePending || netCheckPending;
  $("#net-reload").hidden = netKnown && !netUncertain && !netReadStale;
  $("#net-reload").disabled = !!netSavePending || netChecking;
}
function netEdited() {
  netEditRevision++; netDirty = true;
  if (netReadStale || netUncertain) return;
  if (netCheckPending) $("#net-result").textContent = "正在测已保存的设置；当前修改尚未保存。";
  else if (!$("#net-sites").hidden && !netSavePending) $("#net-result").textContent = "下方结果属于已保存设置；当前修改尚未保存。";
}
$("#net-mode").addEventListener("change", netEdited);
$("#net-proxy").addEventListener("input", netEdited);
async function loadNetwork() {
  if (netSavePending || netCheckPending || netUncertain || netChecking) return;
  const revision = netEditRevision, request = ++netReadRevision;
  try {
    const n = netValid(await api("/api/network", undefined, undefined, 60000));
    if (request === netReadRevision && !netSavePending && !netUncertain && !netChecking) {
      const wasStale = netReadStale; netKnown = true; netReadStale = false;
      renderNetwork(n, !netDirty && revision === netEditRevision);
      if (wasStale) $("#net-result").textContent = netDirty ? "已读取网络设置；未保存的修改仍保留。" : "已读取网络设置。";
      netControls();
    }
  } catch (e) {
    if (request !== netReadRevision || netSavePending) return;
    if (!netKnown) netUncertain = true;
    else netReadStale = true;
    $("#net-result").textContent = netKnown ? "读取失败，显示的是上次的网络设置；草稿已保留，请重新读取。" : "网络设置未读取，请重新读取后再操作。"; const b = $("#net-state"); if (b && b.textContent === "正在看…") b.textContent = "没看到（接口没响应：" + e.message + "）";
    netControls();
  }
}
function msText(v) { return v == null ? "连不上" : v < 1000 ? v + " 毫秒" : (v / 1000).toFixed(1) + " 秒"; }
$("#net-mode").addEventListener("change", () => { $("#net-proxy-field").hidden = $("#net-mode").value !== "manual"; });
$("#net-save").addEventListener("click", () => {
  if (!netKnown || netUncertain || netChecking || netReadStale) return;
  const out = $("#net-result"), revision = netEditRevision;
  const body = { mode: $("#net-mode").value, proxy: $("#net-proxy").value.trim() };
  netSavePending++; netReadRevision++; netCheckRevision++; netCheckPending = false;
  $("#net-check").disabled = true; $("#net-sites").hidden = true;
  out.textContent = "正在保存…"; out.className = "test-result";
  const pending = netSaveQueue.then(async () => {
    if (netUncertain) { out.textContent = "之前的保存结果未确认，排队的修改没有发送；请重新读取并检查草稿。"; out.className = "test-result err"; return; }
    try {
      const n = netValid(await api("/api/network", body, undefined, 60000));
      if (revision === netEditRevision) netDirty = false;
      renderNetwork(n, revision === netEditRevision);
      out.textContent = revision === netEditRevision ? "已保存" : "已保存提交的设置；新的修改尚未保存"; out.className = "test-result ok";
    } catch (_) { netUncertain = true; netDirty = true; out.textContent = "保存结果未确认，草稿已保留；请重新读取并核对。"; out.className = "test-result err"; }
  }).finally(() => { netSavePending--; netControls(); });
  netSaveQueue = pending.catch(() => {});
});
$("#net-reload").addEventListener("click", async () => {
  if ((!netUncertain && netKnown && !netReadStale) || netSavePending || netChecking) return;
  const wasUncertain = netUncertain;
  netChecking = true; netReadRevision++; netCheckRevision++; netControls();
  const out = $("#net-result"); out.textContent = "正在读取网络设置…";
  try {
    const n = netValid(await api("/api/network", undefined, undefined, 60000));
    renderNetwork(n, !netDirty); netKnown = true; netUncertain = false; netReadStale = false;
    const names = {auto: "自动", off: "直连", manual: "手动代理"};
    out.textContent = `此刻网络模式：${names[n.mode]}${n.mode === "manual" ? `，地址 ${n.manual || "空"}` : ""}。${netDirty ? "输入草稿仍保留。" : ""}${wasUncertain ? "先前请求若仍在处理中，设置可能再次变化。" : ""}`;
    out.className = "test-result";
  } catch (_) { if (!netKnown || wasUncertain) netUncertain = true; else netReadStale = true; out.textContent = "读取失败，网络设置仍未确认，请稍后重试。"; out.className = "test-result err"; }
  finally { netChecking = false; netControls(); }
});
$("#net-check").addEventListener("click", async () => {
  const out = $("#net-result"), table = $("#net-sites");
  if (!netKnown || netUncertain || netChecking || netReadStale || netSavePending || netCheckPending) return;
  const request = ++netCheckRevision;
  netCheckPending = true; netReadRevision++; $("#net-check").disabled = true;
  out.textContent = "正在测已保存的设置（十来秒）…"; out.className = "test-result";
  try {
    const r = await api("/api/network/check", {});
    if (request !== netCheckRevision || netSavePending) return;
    renderNetwork(r, false); // 检测的是已保存的配置，不覆盖正在编辑的表单
    table.innerHTML = "";
    const head = el("tr");
    const columns = ["网站", "直连", "代理", "连接方式"];
    columns.forEach((t) => head.append(el("th", "", t)));
    table.append(head);
    let bad = 0;
    r.sites.forEach((s) => {
      const tr = el("tr");
      const ok = s.route === "proxy" ? s.proxy != null : s.direct != null;
      if (!ok) bad++;
      tr.append(el("td", "", s.name), el("td", s.direct == null ? "err" : "ok", msText(s.direct)),
        el("td", !r.proxy ? "" : s.proxy == null ? "err" : "ok", r.proxy ? msText(s.proxy) : "—"),
        el("td", "", s.route === "proxy" ? "走代理" : "直连"));
      columns.forEach((label, i) => tr.children[i].setAttribute("data-label", label));
      table.append(tr);
    });
    table.hidden = false;
    out.textContent = (bad ? `${bad} 个网站按已保存的路线连不上` : "按已保存的路线都能连上") + (netDirty ? "；当前修改尚未保存。" : ""); out.className = "test-result " + (bad ? "err" : "ok");
  } catch (e) { if (request === netCheckRevision && !netSavePending) { out.textContent = e.message; out.className = "test-result err"; } }
  finally { if (request === netCheckRevision) { netCheckPending = false; netControls(); } }
});

// ================================================================ 远黛自己的窗口：没有标题栏（12-03 他说标题栏要隐藏，换成相近的颜色也不行）
// 窗口那边（window_frame.py）把标题栏算进页面里；拖动、改大小、三个按钮由页面告诉它。浏览器里打开时什么都不显示。
const WIN = { api: null, max: false, last: 0, lx: 0, ly: 0 };
function winState(s) {
  if (!s) return;
  if (s.max && !WIN.max) winProbe();
  WIN.max = !!s.max;
  document.body.classList.toggle("win-max", WIN.max);
  const b = $("#winctl [data-win=max]");
  b.title = WIN.max ? "还原" : "最大化";
  b.setAttribute("aria-label", b.title);
}
// 12-03 他说最大化以后鼠标在界面上看不见。这边测不到他的电脑：最大化后 6 秒里页面收到了几次鼠标移动、
// 那时页面是不是在“鼠标不动”的状态、鼠标下面是什么，记进日志和云端（窗口那边也同时看系统里的光标），开发者照着查。一次打开最多 3 回
let winProbes = 0;
function winProbe() {
  if (winProbes >= 3 || !window.yuandaiReport) return;
  winProbes++;
  const n = { move: 0, over: 0, down: 0 }, last = { x: -1, y: -1 };
  let sizeMax = [];
  setTimeout(() => { sizeMax = [innerWidth, innerHeight]; }, 600);       // 最大化着的时候页面多大（6 秒后可能已经还原了）
  const mv = (e) => { n.move++; last.x = e.clientX; last.y = e.clientY; }, ov = () => n.over++, dn = () => n.down++;
  document.addEventListener("pointermove", mv, true); document.addEventListener("pointerover", ov, true); document.addEventListener("pointerdown", dn, true);
  setTimeout(() => {
    document.removeEventListener("pointermove", mv, true); document.removeEventListener("pointerover", ov, true); document.removeEventListener("pointerdown", dn, true);
    const at = last.x >= 0 ? document.elementFromPoint(last.x, last.y) : null;
    window.yuandaiReport("window", JSON.stringify({ max: true, ...n, sizeMax, size: [innerWidth, innerHeight], dpr: devicePixelRatio, idle: document.body.classList.contains("ui-idle"),
      focus: document.hasFocus(), view: document.body.dataset.view, mode, at: at ? (at.id || at.className || at.tagName).toString().slice(0, 40) : "",
      cursor: at ? getComputedStyle(at).cursor : "" }));
  }, 6000);
}
function winSetup() {
  const api = window.pywebview && window.pywebview.api;
  if (WIN.api || !api || typeof api.state !== "function") return;
  api.state().then((s) => {
    if (!s || !s.frameless) return;              // 标题栏没藏掉（老系统 / 出错）：用系统自己的
    WIN.api = api;
    document.body.classList.add("frameless");
    ["#winctl", "#win-drag", "#win-edges"].forEach((sel) => { $(sel).hidden = false; });
    winState(s);
  }).catch(() => {});
}
window.addEventListener("pywebviewready", winSetup);
winSetup();
// 12-03（#238 之后）他说：窗口最大化时光标在页面上“卡住”，鼠标在动页面却不跟。
// 原因：按下就让 Windows 进“拖标题栏”，那条消息是绕一圈（页面 → Python → 窗口线程）才到的，单击 / 双击时按键早就松开了——
// Windows 还在等松开，把鼠标整个抓走（最大化的窗口拖不动，看起来就是光标卡在那儿、悬停都不变，再点一下才放开）。
// 现在：按住、真的拖动了几个像素才交给 Windows（这时按键一定还按着）；只是单击 / 双击就不进去。窗口那边也会再看一眼按键是不是还按着。
const winPress = { edge: "", x: 0, y: 0 };
function winArm(e, edge) { winPress.edge = edge; winPress.x = e.screenX; winPress.y = e.screenY; }
$("#win-drag").addEventListener("mousedown", (e) => {
  if (e.button !== 0 || !WIN.api) return;
  e.preventDefault();
  const now = Date.now(), near = Math.abs(e.screenX - WIN.lx) < 6 && Math.abs(e.screenY - WIN.ly) < 6;
  WIN.lx = e.screenX; WIN.ly = e.screenY;
  if (near && now - WIN.last < 450) { WIN.last = 0; winPress.edge = ""; WIN.api.toggle_max().then(winState); return; }   // 双击：最大化 / 还原
  WIN.last = now;
  winArm(e, "caption");                         // 按住拖：动起来以后 Windows 自己拖（贴边分屏、拖到顶上最大化 / 拖下来还原都照旧）
});
$("#win-edges").addEventListener("mousedown", (e) => {
  const edge = e.target.dataset && e.target.dataset.edge;
  if (e.button !== 0 || !WIN.api || !edge) return;
  e.preventDefault();
  winArm(e, edge);
});
document.addEventListener("mousemove", (e) => {
  if (!winPress.edge) return;
  if (!(e.buttons & 1)) { winPress.edge = ""; return; }
  if (Math.abs(e.screenX - winPress.x) + Math.abs(e.screenY - winPress.y) < 4) return;
  const edge = winPress.edge; winPress.edge = "";
  WIN.api.drag(edge);
}, { passive: true });
["mouseup", "blur"].forEach((t) => window.addEventListener(t, () => { winPress.edge = ""; }));
$("#winctl").addEventListener("click", (e) => {
  const b = e.target.closest("[data-win]");
  if (!b || !WIN.api) return;
  if (b.dataset.win === "min") WIN.api.minimize();
  else if (b.dataset.win === "max") WIN.api.toggle_max().then(winState);
  else WIN.api.close();
});
{
  let t = 0;      // Win+↑、拖到屏幕顶上最大化等：窗口大小变了以后问一下现在是不是最大化
  window.addEventListener("resize", () => {
    if (!WIN.api) return;
    clearTimeout(t);
    t = setTimeout(() => WIN.api.state().then(winState).catch(() => {}), 120);
  });
}

// ================================================================ 曦光 C：聊天是房间一边的信笺
// 房间留在另一边看得见（不变暗、不模糊）；以前的对话收在“以前的”后面；放左边还是右边他自己选（12-03），记在这台电脑上。
const LETTER_SIDE_KEY = "yuandai-letter-side";
function applyLetterSide(side) {
  const left = side === "left";
  document.body.classList.toggle("letter-left", left);
  $("#dock-side").setAttribute("aria-label", left ? "放到右边" : "放到左边");
}
function showHistory(on) {
  document.body.classList.toggle("history-open", !!on);
  $("#history-toggle").setAttribute("aria-expanded", on ? "true" : "false");
  $("#mobile-history-toggle").setAttribute("aria-expanded", on ? "true" : "false");
  if (on) loadChats();
}
applyLetterSide(lsGet(LETTER_SIDE_KEY, "left"));
$("#history-toggle").addEventListener("click", () => showHistory(!document.body.classList.contains("history-open")));
$("#mobile-history-toggle").addEventListener("click", () => showHistory(!document.body.classList.contains("history-open")));
$("#letter-new").addEventListener("click", () => $("#new-chat").click());


// ================================================================ 曦光 H：房间和时间、Ctrl+K
// 房间和时间：她在哪个房间（她自己走动，这里只看不指挥——没有“叫她去卧室”这种假按钮）；
// 天色跟着钟点，也可以固定成一天四时里的一个（和设置 → 界面外观 → 天色是同一个）
const PERIOD_INFO = { night: ["守夜", "19–5 点"], day: ["破晓", "5–7·17–19 点"], morning: ["晨曦", "7–10 点"], noon: ["白昼", "10–17 点"] };
$("#room-now").addEventListener("click", closePanel);
function renderRoomSheet() {
  if (!presenceInfo) loadPresence();
  const pref = lsGet(THEME_KEY, "auto");
  const x = {night:30, day:100, morning:167, noon:253}[document.documentElement.dataset.p];
  $("#self-sun").style.transform = `translate(${x-12}px,${74-302*x/360*(1-x/360)}px)`;
  const pick = $("#period-pick");
  if (!pick.children.length) for (const [key, label] of Object.entries({auto:"自动", ...PERIOD_NAMES})) {
    const b = el("button", "period-opt", label);
    b.type = "button"; b.dataset.period = key; b.setAttribute("role", "radio");
    b.addEventListener("click", () => setPeriodPref(key)); pick.append(b);
  }
  for (const b of pick.children) {
    const selected = b.dataset.period === pref;
    b.classList.toggle("on", selected); b.setAttribute("aria-checked", String(selected));
  }
  loadOutings();
}

// ----- 她自己上网（outing.py）：看了什么、学会了什么（出处）、没学的为什么、跳过了什么
const OUTING_KIND = { news: "新闻", video: "视频", anime: "动漫", social: "社交网站", learn: "学东西", fun: "好玩的", other: "" };
function siteOf(u) { try { return new URL(u).hostname.replace(/^www\./, ""); } catch (_) { return ""; } }
function outingLink(u, label) {
  const a = el("a", "outing-src", label || siteOf(u) || u);
  externalLink(a, u); a.target = "_blank"; a.rel = "noopener noreferrer";
  return a;
}
// 出错原文是给开发者看的（“RuntimeError: 连不上模型服务（重试 3 次后仍失败）：ConnectError: TLS…”）：只留前面那句人话
function outingWhy(err) {
  const s = String(err || "").replace(/^[A-Za-z_.]*(Error|Exception)\s*:\s*/, "");
  return (s.split(/[（(：:]/)[0] || s).trim().slice(0, 40) || "出错了";
}
function renderOuting(r) {
  const card = el("details", "outing" + (r.status !== "done" ? " missed" : ""));
  card.dataset.t = String(r.t);
  const sum = el("summary");
  const when = el("small", "", memDate(r.t) + " " + new Date(r.t * 1000).toTimeString().slice(0, 5));
  const learned = (r.learned || []).length;
  const head = r.status === "done" ? (r.did || r.wish || "浏览完成") : (r.status === "stopped" ? "浏览已停止"
    : "浏览失败：" + outingWhy(r.error) + (r.tries > 1 ? `（尝试 ${r.tries} 次）` : ""));
  sum.append(el("span", "outing-did", head), when);
  if (learned) sum.append(el("b", "outing-badge", `记录 ${learned} 条`));
  card.append(sum);
  const sec = (title, items, fill) => {
    if (!items || !items.length) return;
    const box = el("div", "outing-sec");
    box.append(el("h4", "", title));
    const ul = el("ul");
    for (const it of items) { const li = el("li"); fill(li, it); ul.append(li); }
    box.append(ul); card.append(box);
  };
  sec("浏览记录", r.seen, (li, it) => {
    if (OUTING_KIND[it.kind]) li.append(el("i", "outing-kind", OUTING_KIND[it.kind]));
    li.append(it.url ? outingLink(it.url, it.title || it.url) : el("span", "", it.title || ""));
    if (it.what) li.append(el("span", "outing-what", " — " + it.what));
  });
  sec("已记录（经至少两个网站交叉核对）", r.learned, (li, it) => {
    li.append(el("span", "", it.claim));
    const src = el("span", "outing-srcs");
    (it.sources || []).forEach((u) => src.append(outingLink(u)));
    li.append(src);
  });
  sec("未采纳", r.dropped, (li, it) => { li.append(el("span", "", it.claim), el("span", "outing-why", "　" + it.why)); });
  sec("待核实", r.doubtful, (li, it) => { li.append(el("span", "", it.claim), el("span", "outing-why", "　" + it.why)); });
  sec("跳过的", r.skipped, (li, it) => { li.append(el("span", "", it.what), el("span", "outing-why", "　" + it.why)); });
  return card;
}
let outingKnown = false, outingSettingPending = false, outingSettingUncertain = false, outingSettingChecking = false, outingSettingRevision = 0, outingWanted = null;
let outingRunning = false, outingRunningKnown = false, outingListRevision = 0;
let outingGoPending = false, outingGoUncertain = false, outingGoChecking = false, outingGoChecked = false;
function outingControls() {
  $("#outing-on").disabled = !outingKnown || outingSettingPending || outingSettingUncertain || outingSettingChecking || outingGoPending;
  $("#outing-go").disabled = !outingKnown || outingSettingPending || outingSettingUncertain || outingSettingChecking || !outingRunningKnown || outingRunning || outingGoPending || outingGoUncertain || outingGoChecking;
  $("#outing-setting-check").hidden = outingKnown && !outingSettingUncertain;
  $("#outing-setting-check").disabled = outingSettingPending || outingSettingChecking;
  $("#outing-go-check").hidden = !outingGoUncertain;
  $("#outing-go-check").disabled = outingGoPending || outingGoChecking;
  $("#outing-go-reviewed").hidden = !outingGoUncertain;
  $("#outing-go-reviewed").disabled = !outingGoChecked || outingGoPending || outingGoChecking || outingRunning;
}
function outingWorldValid(w) {
  if (!w || !w.settings || typeof w.settings.outing !== "boolean") throw new Error("上网开关状态不完整");
  return w;
}
function outingListValid(r) {
  if (!r || typeof r.running !== "boolean" || !Array.isArray(r.records)) throw new Error("上网状态不完整");
  return r;
}
async function loadOutingSetting(recover = false) {
  if (outingSettingPending || outingSettingChecking || (outingSettingUncertain && !recover)) return;
  const revision = ++outingSettingRevision, wasUncertain = outingSettingUncertain;
  outingSettingChecking = true; outingControls();
  try {
    const w = outingWorldValid(await api("/api/world", undefined, undefined, 15000));
    if (revision !== outingSettingRevision) return;
    $("#outing-on").checked = w.settings.outing; outingKnown = true; outingSettingUncertain = false;
    if (wasUncertain) $("#outing-status").textContent = `此刻自主上网${w.settings.outing ? "已开启" : "已关闭"}${outingWanted === null ? "" : `；之前请求${outingWanted ? "开启" : "关闭"}`}。先前请求可能稍后生效，请核对。`;
  } catch (_) {
    if (revision === outingSettingRevision && (!outingKnown || recover)) { outingSettingUncertain = true; $("#outing-status").textContent = "读取上网开关失败，状态仍未确认，请重试。"; }
  } finally { outingSettingChecking = false; outingControls(); }
}
const OUTING_PREVIEW = 3;
let outingShowAll = false;
function updateOutingPreview() {
  const rows = [...$("#outing-list").querySelectorAll("details.outing")];
  rows.forEach((row, index) => { row.hidden = !outingShowAll && index >= OUTING_PREVIEW; });
  const more = $("#outing-more");
  more.hidden = rows.length <= OUTING_PREVIEW;
  more.setAttribute("aria-expanded", String(outingShowAll));
  more.textContent = outingShowAll ? "收起较早记录" : `查看较早记录（${Math.max(0, rows.length - OUTING_PREVIEW)} 条）`;
}
$("#outing-more").addEventListener("click", () => { outingShowAll = !outingShowAll; updateOutingPreview(); });
function showOutings(r) {
  const note = r.running ? "正在浏览…" : [r.wish, r.waiting !== "她没想上网" && r.waiting].filter(Boolean).join(" · ");
  $("#outing-note").textContent = [Number.isInteger(r.today) && Number.isInteger(r.per_day) && `今日 ${r.today}/${r.per_day} 次`, note,
    r.records.length >= 8 && "仅显示最近 8 条记录", r.records.some(x => x.learned?.length) && "可在记忆列表的“网络资料”中核对"].filter(Boolean).join(" · ");
  const list = $("#outing-list");
  // 房间页每次她走动都会重画（renderRoomSheet）：内容没变就不动；变了也把点开的那几张留着开着（12-06 他：卡片打开过一会儿自己缩起来）
  const sig = JSON.stringify(r.records.slice(0, 8));
  if (list.dataset.sig === sig && list.childElementCount) return;
  list.dataset.sig = sig;
  const open = new Set([...list.querySelectorAll("details.outing[open]")].map((d) => d.dataset.t));
  list.innerHTML = "";
  for (const x of r.records.slice(0, 8)) { const c = renderOuting(x); if (open.has(String(x.t))) c.open = true; list.append(c); }
  if (!r.records.length) list.append(el("p", "hint", "还没有上网记录。"));
  updateOutingPreview();
}
async function loadOutings() {
  const setting = loadOutingSetting();
  const revision = ++outingListRevision;
  try {
    const r = outingListValid(await api("/api/outings?limit=12", undefined, undefined, 15000));
    if (revision === outingListRevision) {
      showOutings(r);
      $("#outing-list-feedback").hidden = true; $("#outing-list-status").textContent = "";
      if (!outingGoPending && !outingGoUncertain && !outingGoChecking) { outingRunning = r.running; outingRunningKnown = true; }
      outingControls();
    }
  } catch (_) {
    if (revision === outingListRevision) {
      const hadData = outingRunningKnown || !!$("#outing-list").dataset.sig;
      outingRunningKnown = false; outingControls();
      $("#outing-list-feedback").hidden = false;
      $("#outing-list-status").textContent = hadData ? "上网状态刷新失败，以下是上次读取的记录；请重新读取后再操作。" : "上网状态读取失败，请重试。";
    }
  }
  await setting;
}
$("#outing-list-retry").addEventListener("click", () => loadOutings());
$("#outing-setting-check").addEventListener("click", () => loadOutingSetting(true));
$("#outing-on").addEventListener("change", async (e) => {
  if (!outingKnown || outingSettingPending || outingSettingUncertain || outingSettingChecking || outingGoPending) return;
  const want = e.target.checked; outingWanted = want; outingSettingPending = true; outingSettingRevision++; outingControls();
  $("#outing-status").textContent = "正在保存上网开关…";
  try {
    const w = outingWorldValid(await api("/api/world/settings", { outing: want }, undefined, 15000));
    e.target.checked = w.settings.outing;
    $("#outing-status").textContent = w.settings.outing === want ? (want ? "自主上网已开启。" : "自主上网已关闭；已开始的上网不会因此立刻停止。") : "收到的开关状态与请求不同，请核对。";
  } catch (_) { outingSettingUncertain = true; $("#outing-status").textContent = "上网开关结果未确认，之前请求可能仍在处理；请重新读取并核对。"; }
  finally { outingSettingPending = false; outingControls(); }
});
$("#outing-go-check").addEventListener("click", async () => {
  if (!outingGoUncertain || outingGoPending || outingGoChecking) return;
  outingGoChecking = true; outingListRevision++; outingControls();
  try {
    const r = outingListValid(await api("/api/outings?limit=12", undefined, undefined, 15000));
    outingRunning = r.running; outingRunningKnown = true; outingGoChecked = !r.running; showOutings(r);
    $("#outing-list-feedback").hidden = true; $("#outing-list-status").textContent = "";
    $("#outing-status").textContent = `此刻${r.running ? "正在上网" : "没有显示正在上网"}，今天记录 ${r.today}/${r.per_day}；请查看上网记录，先前请求仍可能稍后开始。`;
  } catch (_) { outingGoChecked = false; $("#outing-status").textContent = "读取上网状态失败，结果仍未确认，请稍后重试。"; }
  finally { outingGoChecking = false; outingControls(); }
});
$("#outing-go-reviewed").addEventListener("click", () => {
  if (!outingGoUncertain || !outingGoChecked || outingGoPending || outingGoChecking || outingRunning) return;
  outingGoUncertain = false; outingGoChecked = false; outingControls();
  $("#outing-status").textContent = "请根据上网记录决定是否再试；之前的请求仍可能稍后开始。";
});
$("#outing-go").addEventListener("click", async () => {
  if (!outingKnown || outingSettingPending || outingSettingUncertain || outingSettingChecking || !outingRunningKnown || outingRunning || outingGoPending || outingGoUncertain || outingGoChecking) return;
  outingGoPending = true; outingListRevision++; outingControls();
  $("#outing-status").textContent = "正在请求上网…";
  const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch("/api/outings/go", { method: "POST", headers: { "Content-Type": "application/json", "X-Yuandai": "1" }, body: "{}", signal: controller.signal });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (response.status >= 400 && response.status < 500 && response.status !== 408) { $("#outing-status").textContent = typeof data.detail === "string" ? data.detail : "服务器没有开始上网。"; return; }
      throw new Error("请求结果不明");
    }
    if (data.outcome !== "started") throw new Error("结果不完整");
    outingRunning = true; outingRunningKnown = true; $("#outing-status").textContent = "已请求上网，看完会回来。";
    setTimeout(loadOutings, 800);
  } catch (_) {
    outingGoUncertain = true; outingGoChecked = false;
    $("#outing-status").textContent = "上网请求结果未确认，请先检查状态与记录；之前的请求可能仍在处理。";
  } finally { clearTimeout(timer); outingGoPending = false; outingControls(); }
});

// Ctrl+K：一个框找所有东西——常用的事、设置的每一页、以前的对话、她记得的。↑↓ 选，回车去，Esc 关
const pal = { items: [], shown: [], i: 0, chats: null, mems: null, generation: 0, pending: 0, failed: false };
function palBase() {
  const go = (v, tab) => () => showView(v, tab);
  const items = [
    ["新对话", "常用", () => { showView("chat"); setMode("chat"); $("#new-chat").click(); }],
    ["语音通话", "常用", () => { showView("chat"); setMode("her"); if (!voice.on) { voice.userHung = false; startVoice("", "palette"); } }, "打电话"],
    ["回到她的房间", "常用", () => { showView("chat"); setMode("her"); }],
    ["对话", "打开", () => { showView("chat"); setMode("chat"); }],
    ["记忆", "打开", go("memory")], ["任务", "打开", go("tasks"), "她的事"], ["日常", "打开", go("room"), "她自己 房间"], ["设置", "打开", go("settings")],
    ["天色跟着时间", "天色", () => setPeriodPref("auto")],
    ...Object.entries(PERIOD_INFO).map(([k, [n]]) => [`天色一直${n}`, "天色", () => setPeriodPref(k)]),
  ];
  const groups = Object.fromEntries([...document.querySelectorAll(".set-group")].map((b) => [b.dataset.group, b.textContent.trim()]));
  for (const t of document.querySelectorAll(".set-tab")) {
    items.push([`${t.textContent.trim()}`, `设置 · ${groups[t.dataset.group] || ""}`, go("settings", t.dataset.tab)]);
  }
  return items;
}
function palFilter(q, keepSelection = false) {
  const selected = keepSelection ? pal.shown[pal.i] : null;
  q = q.trim().toLowerCase();
  const words = q.split(/\s+/).filter(Boolean);
  const all = pal.items.concat(pal.chats || [], pal.mems || []);
  const hit = (it) => words.every((w) => [it[0], it[1], it[3]].join(" ").toLowerCase().includes(w));
  pal.shown = (q ? all.filter(hit) : pal.items.concat((pal.chats || []).slice(0, 5))).slice(0, 40);
  const selectedIndex = selected ? pal.shown.indexOf(selected) : -1;
  pal.i = selectedIndex >= 0 ? selectedIndex : Math.min(pal.i, Math.max(0, pal.shown.length - 1));
  const list = $("#pal-list");
  list.innerHTML = "";
  list.setAttribute("aria-busy", String(pal.pending > 0));
  const status = $("#pal-status");
  status.textContent = pal.pending ? "正在查找对话和记忆…" : pal.failed ? "部分对话或记忆暂时无法查找" : "";
  status.hidden = !status.textContent;
  if (!pal.shown.length) {
    $("#pal-input").removeAttribute("aria-activedescendant");
    if (!pal.pending && !pal.failed) { const empty = el("div", "pal-empty", "没找到"); empty.setAttribute("role", "status"); list.append(empty); }
    return;
  }
  pal.shown.forEach((it, k) => {
    const row = el("div", "pal-it" + (k === pal.i ? " on" : ""));
    row.setAttribute("role", "option"); row.setAttribute("aria-selected", String(k === pal.i)); row.id = "pal-o" + k;
    let label = it[0];
    if (it[3] && it[3].length > 80) {
      const content = it[3];
      const match = words.map((w) => content.toLowerCase().indexOf(w)).find((i) => i >= 0);
      const start = Math.max(0, (match ?? 0) - 20);
      label = (start ? "…" : "") + content.slice(start, start + 80) + (start + 80 < content.length ? "…" : "");
    }
    const t = el("span", "pal-t"); t.append(el("i", "xstar"), el("span", "", label));
    row.append(t, el("small", "", it[1]));
    row.addEventListener("mousemove", () => { if (pal.i !== k) { pal.i = k; palMark(); } });
    row.addEventListener("click", () => palRun(k));
    list.append(row);
  });
  $("#pal-input").setAttribute("aria-activedescendant", "pal-o" + pal.i);
}
function palMark() {
  document.querySelectorAll("#pal-list .pal-it").forEach((r, k) => { r.classList.toggle("on", k === pal.i); r.setAttribute("aria-selected", String(k === pal.i)); });
  const on = document.querySelector("#pal-list .pal-it.on"); if (on) on.scrollIntoView({ block: "nearest" });
  if (on) $("#pal-input").setAttribute("aria-activedescendant", "pal-o" + pal.i);
  else $("#pal-input").removeAttribute("aria-activedescendant");
}
function palRun(k) {
  const it = pal.shown[k];
  if (!it) return;
  $("#pal").close();
  it[2]();
}
async function openPal() {
  const d = $("#pal");
  if (d.open) { d.close(); return; }
  const generation = ++pal.generation;
  pal.items = palBase(); pal.i = 0; pal.chats = null; pal.mems = null; pal.pending = 2; pal.failed = false;
  $("#pal-input").value = "";
  d.showModal();
  $("#pal-input").focus();
  palFilter("");
  // 只更新本次打开的结果；失败时提示搜索范围不完整。
  const isCurrent = () => d.open && generation === pal.generation;
  const failed = () => { if (isCurrent()) pal.failed = true; };
  const settled = () => { if (isCurrent()) { pal.pending--; palFilter($("#pal-input").value, true); } };
  api("/api/chats").then((r) => {
    if (!d.open || generation !== pal.generation) return;
    pal.chats = (r.chats || []).map((c) => [c.title, "以前的对话 · " + agoText(c.updated), async () => { if (await openChat(c.id)) setMode("chat"); }]);
  }).catch(failed).finally(settled);
  api("/api/memories").then((r) => {
    if (!d.open || generation !== pal.generation) return;
    pal.mems = (r.memories || []).filter((m) => memState_(m) === "active").map((m) => [m.content,
      "记忆 · " + (MEMORY_KINDS[m.kind] || "其他"), () => {
        clearTimeout(memSearchTimer); memState.query = m.content; memState.shown = 0; memState.targetId = m.id;
        $("#mem-search").value = memState.query;
        skyOpen(false); $("#mem-listview").open = true;
        showView("memory"); renderMemoryPage(); $("#mem-listview summary").focus();
      }, m.content]);
  }).catch(failed).finally(settled);
}
$("#pal-input").addEventListener("input", (e) => { pal.i = 0; palFilter(e.target.value); });
$("#pal-input").addEventListener("keydown", (e) => {
  if (e.isComposing) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    pal.i = (pal.i + (e.key === "ArrowDown" ? 1 : -1) + pal.shown.length) % Math.max(1, pal.shown.length);
    palMark();
  } else if (e.key === "Enter") { e.preventDefault(); palRun(pal.i); }
});
$("#pal-close").addEventListener("click", () => $("#pal").close());
$("#pal").addEventListener("click", (e) => { if (e.target === $("#pal")) $("#pal").close(); });   // 点框外面关
window.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k") { e.preventDefault(); e.stopPropagation(); openPal(); }
}, true);

// 面板外框（.views）自己不滚，只有里面的页面滚：万一被“滚进视野”带着滚了（老内核不认 overflow: clip），马上放回去
$(".views").addEventListener("scroll", (e) => { if (e.target === $(".views") && $(".views").scrollTop) $(".views").scrollTop = 0; });
