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
    const opts = method ? { method, ...extra } : body === undefined ? { ...extra } : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), ...extra,
    };
    const r = await fetch(path, opts);
    let data = {};
    try { data = await r.json(); } catch (_) { /* 非 JSON */ }
    if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : (data.detail ? JSON.stringify(data.detail) : `请求失败（${r.status}）`));
    return data;
  } catch (e) {
    if (e && e.name === "AbortError") throw new Error(`请求超时（${Math.round(timeoutMs / 1000)} 秒）：十成是接口没响应，先看“设置 → 网络”里是不是连不上`);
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
const AFTER_TURN = "她正在回答，说完这句就换上";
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
    open.href = "#"; open.dataset.path = f.path; open.title = "点一下打开：" + f.path;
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
const TAB_LOADERS = { perm: () => { loadWorkspace(); loadPaint(); }, ext: () => { loadCatalog(); loadPlatforms(); }, skills: () => loadExtensions(true), evals: () => loadEvals(), brain: () => loadBrain(), network: () => loadNetwork(), groups: () => loadGroups() };
function showSettingsTab(tab) {
  const tabs = [...document.querySelectorAll(".set-tab")];
  if (!tabs.some((b) => b.dataset.tab === tab)) tab = "model";
  const group = tabs.find((b) => b.dataset.tab === tab).dataset.group;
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
  try { localStorage.setItem(SET_TAB_KEY, tab); } catch (_) { /* 无痕模式等存不了就算了 */ }
  $("#view-settings").scrollTop = 0;
  if (TAB_LOADERS[tab]) TAB_LOADERS[tab]();
  if (tab === "appearance") fillAppearance();
  placeSetTabPill();
  placeSetGroupPill();
}
document.querySelectorAll(".set-tab").forEach((b) => b.addEventListener("click", () => showSettingsTab(b.dataset.tab)));
// 点大类：打开这一类上次看的那页（没看过就第一页）
const lastTabOf = {};
document.querySelectorAll(".set-group").forEach((g) => g.addEventListener("click", () => {
  const first = document.querySelector(`.set-tab[data-group="${g.dataset.group}"]`);
  showSettingsTab(lastTabOf[g.dataset.group] || first.dataset.tab);
}));
document.querySelectorAll(".set-tab").forEach((b) => b.addEventListener("click", () => { lastTabOf[b.dataset.group] = b.dataset.tab; }));

function showView(name, tab) {
  if (name === "ext") { name = "settings"; tab = "skills"; }           // 以前的“Skills / MCP”页现在在 设置 → 能力
  if (name === "evals" || name === "improve") { tab = "evals"; name = "settings"; }   // 以前的“自我改进”页：现在她自己做，看结果在能力评估
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
  document.querySelectorAll(".nav").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  document.body.dataset.view = name;
  if (name === "memory") { loadMemories(); loadMeaning(); }
  if (name === "tasks") { loadTasks(); loadMoney(); }
  if (name === "room") renderRoomSheet();
  if (name === "settings") {
    let saved = null;
    try { saved = localStorage.getItem(SET_TAB_KEY); } catch (_) { /* 存不了 */ }
    showSettingsTab(tab || (state && !state.configured ? "model" : saved) || "model");
    loadVoice(); loadPI(); loadAvatar(); loadEyes();
  }
  if (name === "chat") { $("#input").focus(); scrollDown(true); letterDate(); }
  if (name !== "chat") showHistory(false);
}
// 设置页（和“她在做的事”“她记得的”）卡片里的大段说明（不是状态，是“这是干什么的”）默认收起成一行“说明”，点开再看：
// 他说页面太长、看着乱，大半是这些说明撑的。连着的几段并成一个；短的（≤60 字）、有 id 的（程序会改的状态）照常显示。
function foldLongHints(root) {
  // 12-10 他：“每个功能都该是最优解，不是硬套一套规则”——长说明原来只收卡片直属子级，
  // 现在每一层（栅格、标签页里的提示也照收）；已经在折叠块里的不再包一层；
  // ≤60 字的短提示、有 id 的状态提示（程序会改）照常显示。
  root.querySelectorAll("#view-settings .card:not(details), #view-tasks .card:not(details), #view-memory .card:not(details)").forEach((card) => {
    for (const parent of [card, ...card.querySelectorAll("*")]) {
      if (parent.closest("details")) continue;          // 已经折叠的不再包一层
      let fold = null;
      for (const p of [...parent.children]) {
        const long = p.matches("p.hint:not([id]), small.hint:not([id])") && p.textContent.trim().length > 60;
        if (!long) { fold = null; continue; }
        if (!fold) {
          fold = el("details", "fold explain-fold");
          fold.append(el("summary", "", "说明"));
          p.before(fold);
        }
        fold.append(p);
      }
    }
  });
}
foldLongHints(document);

// 右边的圆按钮：点“对话”打开对话面板（聊天），其他的打开各自的面板；面板右上角的 × 或 Esc 回到她的房间
document.querySelectorAll(".nav").forEach((b) => b.addEventListener("click", () => {
  cancelClosing();
  showView(b.dataset.view);
  if (b.dataset.view === "chat") setMode("chat");
}));
// 关面板：先让面板淡出、下沉一点（170 毫秒），再回到房间；房间本身的变清楚、变亮由样式里的过渡接上
let closingTimer = 0;
function cancelClosing() {
  if (!closingTimer) return;
  clearTimeout(closingTimer);
  closingTimer = 0;
  document.body.classList.remove("panel-closing");
}
function closePanel() {
  if (document.body.dataset.view === "chat" && document.body.classList.contains("mode-her")) return;
  const done = () => { closingTimer = 0; document.body.classList.remove("panel-closing"); showView("chat"); setMode("her"); };
  if (closingTimer) return;
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return done();
  document.body.classList.add("panel-closing");
  closingTimer = setTimeout(done, 170);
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
  if (e.key !== "Escape" || e.defaultPrevented) return;
  if (!$("#switch-panel").hidden || document.querySelector("dialog[open]")) return;   // 先关掉弹出来的那个
  const t = e.target;
  if (t && (t.tagName === "TEXTAREA" || t.tagName === "INPUT" || t.tagName === "SELECT")) return;
  if (document.body.dataset.view === "chat" && document.body.classList.contains("mode-her")) return;
  if (document.body.classList.contains("history-open")) { showHistory(false); return; }   // 先收起“以前的对话”
  closePanel();
}, true);
$("#model-status").addEventListener("click", () => showView("settings", "model"));

// ================================================================ 状态 & 设置
let state = null;
let brainShort = "";       // 远黛自己运行的本地模型现在实际开着哪个（短名）：以后端 /api/state、/api/brain/now 为准
let brainNow = null;       // 后端说的“现在”：{model, name, status, write}
let selectedProvider = null;

function providerById(id) { return state.providers.find((p) => p.id === id); }

function updateSidebar() {
  const s = state.settings;
  $("#model-name").textContent = state.configured ? s.model : "未设置，点这里设置";
  refreshCostLine();
  $("#model-dot").classList.toggle("ok", state.configured);
  updateSwitcher();
}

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
  $("#local-count").textContent = running ? `${running} 个正在运行` : `${locals.length} 个，用得上时再打开`;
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
      ? `找到：${r.found.map((f) => f.name.replace("（本机）", "")).join("、")}。点它就能用。`
      : "没有找到正在运行的本机模型程序。请先打开程序并加载模型，或用“添加自定义接口”填入地址。";
    renderProviders();
  } catch (e) {
    out.textContent = e.message; out.className = "hint err";
  } finally {
    $("#scan-local").disabled = false;
  }
});

function selectProvider(id, userClicked) {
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
    $("#f-api-key").placeholder = p.group === "local" ? "本机模型一般不需要，留空即可" : "如果服务需要 Key 就填，不需要就留空";
    keyHint.textContent = p.group === "local" ? `请先在电脑上打开 ${p.name.replace("（本机）", "")} 并加载一个模型。` : "";
  }
  if (userClicked && (p.key_saved || !p.needs_key) && $("#f-base-url").value) fetchModels(true);
}

function fillSettings() {
  const s = state.settings;
  $("#f-temperature").value = s.temperature;
  $("#temp-value").textContent = s.temperature;
  $("#p-shell").checked = s.permissions.allow_shell;
  $("#p-skill-scripts").checked = !!s.permissions.allow_skill_scripts;
  $("#p-verify").checked = s.verify !== false;
  $("#p-stall").value = s.stall_minutes || 10;
  $("#p-evolve").value = s.evolve_rate || "fast";
  $("#p-read-out").checked = s.permissions.allow_read_outside_root;
  $("#p-write-out").checked = s.permissions.allow_write_outside_root;
  selectProvider(s.provider, false);
}

async function loadState() {
  state = await api("/api/state");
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
  const body = probeBody();
  if (!body.base_url) { hint.textContent = "请先填写接口地址"; hint.className = "hint err"; return; }
  hint.textContent = "正在获取模型列表…"; hint.className = "hint";
  $("#fetch-models").disabled = true;
  try {
    const r = await api("/api/models", body);
    if (!r.ok) { hint.textContent = quiet ? "没能自动获取模型列表，可以直接输入模型名。" : r.error; hint.className = quiet ? "hint" : "hint err"; return; }
    settingsModels = normalizeModels(r.models);
    r.models = settingsModels;
    const chat = r.models.filter((m) => m.kind === "chat");
    const nFree = chat.filter((m) => m.free === "free" || m.free === "tier").length;
    hint.textContent = r.models.length
      ? `找到 ${chat.length} 个能聊天的模型${nFree ? `，其中 ${nFree} 个免费` : ""}${r.models.length > chat.length ? `（另有 ${r.models.length - chat.length} 个画图、向量等放在最下面）` : ""}，点一个即可选中。`
      : "这个服务没有返回模型列表，请直接输入模型名。";
    if (!$("#f-model").value) { const first = r.models.find((m) => m.kind === "chat"); if (first) $("#f-model").value = first.id; }
    renderSettingsModels();
  } catch (e) {
    hint.textContent = e.message; hint.className = "hint err";
  } finally {
    $("#fetch-models").disabled = false;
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
  b.tabIndex = 0;
  b.setAttribute("role", "button");
  if (onStar) {
    const star = el("button", "mi-star" + (m.fav ? " on" : ""), m.fav ? "★" : "☆");
    star.type = "button"; star.title = m.fav ? "取消收藏" : "收藏：以后在“常用”里一眼看到";
    star.addEventListener("click", (e) => { e.stopPropagation(); onStar(m, star); });
    b.append(star);
  }
  const main = el("span", "mi-main", m.id);
  if (sub || m.name) main.append(el("span", "mi-sub", sub || m.name));
  b.append(main);
  const tags = el("span", "mi-tags");
  const fr = FREE_TEXT[m.free];
  if (fr) { const t = el("span", "mi-free " + fr[1], fr[0]); if (m.free_note) t.title = m.free_note; tags.append(t); }
  if (m.status && m.status_text) {                 // 没试过的不标（几百个“没试过”只会添乱）
    const t = el("span", "mi-state " + (m.status || "none"), m.status_text);
    if (m.why) t.title = m.why;
    tags.append(t);
  } else if (m.tools === false) tags.append(el("span", "mi-state warn", "不支持工具"));
  b.append(tags);
  if (m.id === current) b.append(el("span", "mi-check", "✓"));
  b.addEventListener("click", () => onPick(m));
  b.addEventListener("keydown", (e) => { if (e.key === "Enter") onPick(m); });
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
    container.append(el("div", "list-note", q ? `没有名字里包含“${filter.trim()}”的模型` : chip === "ok" ? "还没有检测过。点“检测可用性”。"
      : chip === "free" ? "这家没有标成免费的模型。" : (emptyText || "没有模型")));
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
    onPick: (m) => { $("#f-model").value = m.id; setTest("", ""); renderSettingsModels(); },
  });
}
$("#settings-model-search").addEventListener("input", renderSettingsModels);
$("#f-model").addEventListener("input", () => { if (settingsModels.length) renderSettingsModels(); });

// ---------- 对话页：换模型（所有填过 Key 的服务放在一起）----------
let lib = null;              // /api/models/all：{providers, models, current, check}
let libAt = 0, libError = "", libPoll = null;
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
function poolModels() {
  const pool = (lib && lib.pool) || {};
  return (pool.models || []).map((p) => libFind(p.provider, p.model) || { id: p.model, provider: p.provider, kind: "chat", free: "free" });
}
function renderPoolBar() {
  const pool = (lib && lib.pool) || null;
  const bar = $("#switch-pool");
  bar.hidden = !pool;
  if (!pool) return;
  $("#pool-on").checked = !!pool.enabled;
  const n = (pool.models || []).length;
  const btn = $("#pool-show");
  const errs = (pool.errors || []).map((e) => `${e.provider}：${e.error}`).join("\n");
  btn.textContent = pool.refreshing ? "正在找免费模型…" : n ? `已备好 ${n} 个 ›` : pool.at ? "没找到，再找一次" : "找一找";
  btn.title = (pool.at ? `上次找：${agoText(pool.at)}（每 6 小时自己找一次）` : "还没找过")
    + (errs ? "\n连不上的：\n" + errs : "") + (n ? "" : "\n填过 Key 的云端服务、Kilo 等不用 Key 的服务里，标着免费的模型会放进来。");
}
$("#pool-on").addEventListener("change", async (e) => {
  try {
    const r = await api("/api/free_pool", { enabled: e.target.checked });
    if (lib) { lib.pool = r; renderPoolBar(); }
    toast(r.enabled ? "所选模型不可用时，自动换用免费模型" : "不再自动换免费模型");
  } catch (err) { toast(err.message, true); e.target.checked = !e.target.checked; }
});
// 复杂的事要不要换更强的模型（12-06 他：“要不要换应该可以自己选择”）
function strongerNote(on) {
  $("#stronger-note").textContent = on ? "换了会在那句下面写明" : "一直用你选的";
}
async function loadStronger() {
  try { const r = await api("/api/model/auto-stronger"); $("#stronger-on").checked = !!r.on; strongerNote(r.on); } catch (e) { /* 旧版本没有这个接口 */ }
}
$("#stronger-on").addEventListener("change", async (e) => {
  try {
    const r = await api("/api/model/auto-stronger", { on: e.target.checked });
    strongerNote(r.on);
    toast(r.on ? "复杂的事会换更强的模型来做" : "以后一直用你选的模型");
  } catch (err) { toast(err.message, true); e.target.checked = !e.target.checked; }
});
$("#pool-show").addEventListener("click", async () => {
  const pool = (lib && lib.pool) || {};
  if ((pool.models || []).length && !pool.refreshing) {
    switchChip = "pool"; $("#switch-search").value = ""; renderSwitchPanel(); return;
  }
  try {
    const r = await api("/api/free_pool", { refresh: true });
    if (lib) { lib.pool = r; renderPoolBar(); }
    clearTimeout(libPoll); libPoll = setTimeout(() => loadLibrary(false), 4000);
  } catch (err) { toast(err.message, true); }
});

function providerName(id) {
  const p = state && providerById(id);
  if (p) return p.name.replace("（本机）", "");
  const q = lib && lib.providers.find((x) => x.id === id);
  return q ? q.name : (id || "自定义");
}

function updateSwitcher() {
  const s = state.settings;
  // 远黛自己运行的本地模型：显示实际在用的那个（以前写的是 yuandai-brain，看不出是哪个）
  // 12-09：她关了本地模型，顶栏还写上一句的模型名——以 /api/brain/now 的 status 为准
  const own = s.model === "yuandai-brain";
  const ownOn = own && (!brainNow || ((brainNow.status || "") !== "off" && (brainNow.status || "") !== "failed"));   // 还没问到先不自称“没开”
  const g = state.configured && state.group;     // 日常对话用的是模型组：写组名（悄悄换了哪个，在 设置 → 模型组 里看）
  $("#switch-label").textContent = !state.configured ? "还没选模型" : g ? `${g.name} 组`
    : own ? (ownOn ? (brainShort || "本地模型") : "本地模型（没开）") : `${s.model} · ${providerName(s.provider)}`;
  $("#switch-btn").title = g ? `模型组“${g.name}”（${g.mode_text}，${g.size} 个能用），点这里切换`
    : own && ownOn ? `本地模型 ${brainShort || ""}，点这里切换模型`
    : own ? "本地模型没开：点这里切到云端模型，或去“设置 → 大脑”开启" : "切换模型";
  $("#switch-dot").classList.toggle("ok", state.configured && !(own && !ownOn));
  if (own && !ownOn) $("#switch-speed").hidden = true;
}

// “常用”：收藏的 + 最近用过的（最近用过的标在模型库里找到的那条上，免费 / 能不能用跟着显示）
function libFind(provider, id) { return (lib && lib.models.find((m) => m.provider === provider && m.id === id)) || null; }
function recentModels() {
  const s = state.settings;
  return (state.recent || []).map((r) => libFind(r.provider, r.model) || { id: r.model, provider: r.provider, kind: "chat", base_url: r.base_url })
    .filter((m, i, xs) => xs.findIndex((x) => x.provider === m.provider && x.id === m.id) === i)
    .filter((m) => !(m.provider === s.provider && m.id === s.model) || (state.recent || []).length > 1);
}
async function toggleStar(m, btn) {
  m.fav = !m.fav;
  btn.textContent = m.fav ? "★" : "☆"; btn.classList.toggle("on", m.fav);
  try { await api("/api/models/favorite", { provider: m.provider, model: m.id, on: m.fav }); }
  catch (e) { toast(e.message, true); m.fav = !m.fav; }
  const hit = libFind(m.provider, m.id); if (hit && hit !== m) hit.fav = m.fav;
  if (lib) renderSwitchPanel();
}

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
  const body = $("#switch-body");
  const s = state.settings;
  body.innerHTML = "";
  if (!lib) {
    body.append(el("div", "list-note", libError || "正在获取各家的模型列表…（各家回得慢，可能要十几秒；有缓存会先显示上次的）"));
    $("#switch-chips").innerHTML = "";
    return;
  }
  if (lib.cached) body.append(el("div", "list-note", libError ? `${libError}（下面是 ${agoText(lib.at || 0)} 的列表）` : `显示的是 ${agoText(lib.at || 0)} 的列表，正在更新…`));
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
  const isCur = (m) => m.provider === s.provider && m.id === s.model;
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
    if (!body.children.length) body.append(el("div", "list-note", "点模型前的 ☆ 收藏。"));
  } else {
    if (!q && switchChip === "all") flat("最近使用", recentModels().slice(0, 4));
    // 按服务分组；一组最多先列 60 个
    const keep = q ? (m) => m.id.toLowerCase().includes(q.toLowerCase()) || (m.name || "").toLowerCase().includes(q.toLowerCase()) : modelFilter(switchChip);
    for (const p of lib.providers) {
      const items = lib.models.filter((m) => m.provider === p.id && keep(m)).sort(byRank);
      if (!items.length && !p.error) continue;
      const head = el("div", "group-title", `${p.name}（${items.length}）`);
      if (p.error) { head.append(el("span", "mi-state bad", "列表拿不到")); head.title = p.error; }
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
    if (!body.children.length) body.append(el("div", "list-note", q ? `没有名字里包含“${q}”的模型`
      : switchChip === "ok" ? "还没有检测过。点“检测可用性”。" : switchChip === "free" ? "填过 Key 的服务里没有标成免费的模型。" : "没有模型。"));
  }
  renderCheckBar();
  renderPoolBar();
}
function renderCheckBar() {
  const ck = (lib && lib.check) || {};
  const btn = $("#switch-check"), note = $("#switch-check-state");
  if (ck.running) {
    btn.disabled = true; btn.textContent = "正在检测…";
    note.textContent = `${ck.done} / ${ck.total}`;
    return;
  }
  const vis = switchVisible().filter((m) => m.kind !== "other");
  const n = Math.min(40, vis.length);
  btn.disabled = !n;
  btn.textContent = n ? `检测这 ${n} 个` : "检测可用性";
  btn.title = "每个模型发一条短消息，确认能否对话和调用工具。每个消耗一次额度。";
  note.textContent = ck.at ? `上次检测 ${agoText(ck.at)}` : "";
}

async function loadLibrary(refresh) {
  if (refresh) { lib = null; if (!$("#switch-panel").hidden) renderSwitchPanel(); }
  libError = "";
  let fresh = false;
  try {
    lib = await api("/api/models/all" + (refresh ? "?refresh=1" : ""), undefined, undefined, 15000);
    libAt = Date.now(); fresh = true; writeLibCache(lib);
  } catch (e) {
    libError = "获取模型列表失败：" + e.message;
    const c = readLibCache();          // 拉不到：留着上次的列表可用，别把搜索框锁死
    lib = c ? { ...c, cached: true } : lib;
  }
  if (!$("#switch-panel").hidden) renderSwitchPanel();
  clearTimeout(libPoll);
  if (fresh && lib && ((lib.check && lib.check.running) || (lib.pool && lib.pool.refreshing))) libPoll = setTimeout(() => loadLibrary(false), 2000);
}

$("#switch-check").addEventListener("click", async () => {
  // 没试过的、上次失败的先试；能用的放最后
  const vis = switchVisible().filter((m) => m.kind !== "other");
  const order = { "": 0, bad: 1, wait: 2, warn: 3, ok: 4 };
  const items = [...vis].sort((a, b) => (order[a.status || ""] ?? 0) - (order[b.status || ""] ?? 0)).slice(0, 40)
    .map((m) => ({ provider: m.provider, model: m.id }));
  try {
    const r = await api("/api/models/check", { items });
    lib.check = r.check;
    renderCheckBar();
    libPoll = setTimeout(() => loadLibrary(false), 1500);
  } catch (e) { toast(e.message, true); }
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
  fitSwitcher();
  renderRunCard(); runCardTick(); loadStronger(); loadSwitchGroups();
  $("#switch-search").value = "";
  if (!lib) { const c = readLibCache(); if (c) { lib = { ...c, cached: true }; libAt = c.at || 0; } }
  renderSwitchPanel();
  if (!lib || libError || Date.now() - libAt > 60000) loadLibrary(false);
  $("#switch-search").focus();
}
function closeSwitcher() { $("#switch-panel").hidden = true; clearTimeout(runCardTimer); }

async function switchTo(target) {
  closeSwitcher();
  const s = state.settings;
  const changingService = target.provider && (target.provider !== s.provider || (target.base_url && target.base_url !== s.base_url));
  try {
    const r = await api("/api/switch", { model: target.model, provider: changingService ? target.provider : "", base_url: changingService ? (target.base_url || "") : "" });
    state = r.state;
    if (lib) lib.current = { provider: state.settings.provider, model: state.settings.model };
    updateSidebar(); updateSwitcher(); fillSettings();
    toast(r.applied === false ? `换成 ${target.model}：${AFTER_TURN}` : `已切换到 ${target.model}`);
  } catch (e) { toast(e.message, true); }
}

$("#switch-btn").addEventListener("click", (e) => { e.stopPropagation(); $("#switch-panel").hidden ? openSwitcher() : closeSwitcher(); });
$("#switch-search").addEventListener("input", renderSwitchPanel);
$("#switch-refresh").addEventListener("click", () => loadLibrary(true));
$("#switch-manage").addEventListener("click", () => { closeSwitcher(); showView("settings", "model"); });
// 用 composedPath：点了筛选按钮后面板会重画，被点的那个按钮已经不在页面上了，closest 找不到 .switcher
document.addEventListener("click", (e) => { if (!$("#switch-panel").hidden && !e.composedPath().some((n) => n.classList && n.classList.contains("switcher"))) closeSwitcher(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSwitcher(); });

function setTest(text, cls) { const t = $("#test-result"); t.textContent = text; t.className = "test-result " + cls; }

async function testConnection() {
  const body = probeBody();
  if (!body.base_url) return setTest("请先填写接口地址", "err");
  if (!body.model) return setTest("请先选择或填写模型名", "err");
  setTest("正在测试…", "");
  $("#test-btn").disabled = true;
  try {
    const r = await api("/api/test", body);
    if (r.ok) setTest(`✓ 连接成功（${(r.ms / 1000).toFixed(1)} 秒）：${r.reply}`, "ok");
    else setTest("✗ " + r.error, "err");
    return r.ok;
  } catch (e) {
    setTest("✗ " + e.message, "err");
    return false;
  } finally {
    $("#test-btn").disabled = false;
  }
}

// 鼠标停在数字框上滚动页面时，别顺手把数字改了
$("#p-stall").addEventListener("wheel", (e) => { if (document.activeElement === e.target) e.target.blur(); }, { passive: true });

async function saveSettings(stay = false, use = true) {
  const p = providerById(selectedProvider);
  const body = {
    ...probeBody(),
    temperature: parseFloat($("#f-temperature").value),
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
  $("#save-btn").disabled = $("#perm-save").disabled = $("#save-only-btn").disabled = true;
  try {
    const r = await api("/api/settings", body);
    state = r.state;
    lib = null;
    if (r.saved_only) {
      // 只保存：现在用的不变，留在设置页（新加的接口这时才有正式的 id）
      updateSidebar();
      fillSettings();
      if (r.provider && providerById(r.provider)) selectProvider(r.provider, true);
      (r.warnings || []).forEach((w) => toast(w, true));
      toast(`已保存“${providerName(r.provider)}”。当前仍在使用 ${state.settings.model}。`);
      return;
    }
    updateSidebar();
    fillSettings();
    $("#welcome").hidden = true;
    (r.warnings || []).forEach((w) => toast(w, true));
    if (!(r.warnings || []).length) toast((stay ? "已保存" : "已保存，可以开始对话了") + laterNote(r));
    if (!stay) showView("chat");
  } catch (e) {
    toast(e.message, true);
  } finally {
    $("#save-btn").disabled = $("#perm-save").disabled = $("#save-only-btn").disabled = false;
  }
}

$("#fetch-models").addEventListener("click", () => fetchModels(false));
$("#delete-provider").addEventListener("click", async () => {
  const p = providerById(selectedProvider);
  if (!p || !p.user || !confirm(`删除“${p.name}”及其 Key？`)) return;
  try {
    const r = await api(`/api/providers/${encodeURIComponent(p.id)}`, null, "DELETE");
    state = r.state;
    lib = null;
    updateSidebar();
    fillSettings();
    toast(`已删除“${p.name}”`);
  } catch (e) {
    toast(e.message, true);
  }
});
$("#test-btn").addEventListener("click", testConnection);
$("#save-btn").addEventListener("click", () => saveSettings());
$("#save-only-btn").addEventListener("click", () => saveSettings(true, false));
$("#perm-save").addEventListener("click", () => saveSettings(true));

// ---------- 画画（硅基流动 Kolors） ----------
// ---------- 工作文件夹（12-06 他：“工作区是默认的改不了，所有文件都混在一起”）----------
// 选文件夹：远黛自己的窗口里用它的选择框（pywebview），浏览器 / Edge 应用窗口里让程序弹系统的；都不行就直接填路径
let wsNow = null;
function wsShow(w) {
  wsNow = w;
  const input = $("#ws-path");
  if (document.activeElement !== input) input.value = w.path;
  $("#ws-save").hidden = true;
  $("#ws-reset").hidden = !!w.is_default;
  $("#ws-tidy").checked = !!w.tidy;
  const where = w.is_default ? "现在用的是默认位置。点“选择文件夹…”可以换到别处（比如 D 盘），马上生效。"
                             : `默认位置是 ${w.default}。`;
  $("#ws-note").textContent = w.project
    ? "这个文件夹是一个项目（git 仓库）：她按项目自己的结构放文件。" + (w.is_default ? "" : ` 默认位置是 ${w.default}。`)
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
  try { wsShow(await api("/api/workspace")); } catch (_) { /* 老程序没有这个接口 */ }
}
async function wsSave(body, done) {
  const msg = $("#ws-msg");
  msg.textContent = "";
  msg.className = "test-result";
  try {
    const r = await api("/api/workspace", body);
    $("#ws-path").blur();
    wsShow(r);
    if (state && state.settings) state.settings.working_dir = r.path;
    msg.textContent = done ? "✓ " + done + (r.applied === false ? "（她说完这句就换上）" : "") : "";
    msg.className = "test-result ok";
  } catch (e) {
    msg.textContent = "✗ " + e.message;
    msg.className = "test-result err";
  }
}
async function wsPick() {
  const start = $("#ws-path").value.trim() || (wsNow && wsNow.path) || "";
  const btn = $("#ws-pick");
  btn.disabled = true;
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
    $("#ws-path").value = path;
    await wsSave({ path }, "换好了，她以后在这里干活");
  } catch (e) {
    toast(e.message, true);
  } finally {
    btn.disabled = false;
  }
}
$("#ws-pick").addEventListener("click", wsPick);
$("#ws-path").addEventListener("input", () => {
  $("#ws-save").hidden = !wsNow || $("#ws-path").value.trim() === wsNow.path;
});
$("#ws-path").addEventListener("keydown", (e) => { if (e.key === "Enter" && !$("#ws-save").hidden) $("#ws-save").click(); });
$("#ws-save").addEventListener("click", () => wsSave({ path: $("#ws-path").value.trim() }, "换好了，她以后在这里干活"));
$("#ws-reset").addEventListener("click", () => {
  if (!wsNow || !confirm(`换回默认位置 ${wsNow.default}？现在这个文件夹里的文件不会动。`)) return;
  wsSave({ reset: true }, "换回默认位置了");
});
$("#ws-tidy").addEventListener("change", (e) => wsSave({ tidy: e.target.checked }, e.target.checked ? "以后每件事一个文件夹" : "关掉了"));
$("#ws-open").addEventListener("click", async () => {
  try {
    const r = await api("/api/workspace/open", {});
    if (!r.ok) toast(`打不开，位置是：${r.path}`, true);
  } catch (e) { toast(e.message, true); }
});
$("#ws-tidy-now").addEventListener("click", async () => {
  if (!wsNow || !confirm(`把最外层散着的 ${wsNow.loose} 个文件按修改日期收进“之前散放的文件”？\n会留一份“整理记录.txt”写明每个文件搬到了哪。`)) return;
  const btn = $("#ws-tidy-now");
  btn.disabled = true;
  try {
    const r = await api("/api/workspace/tidy", {});
    wsShow(r.state);
    if (r.why) hintToast(r.why);
    else toast(`收好了 ${r.moved} 个文件` + (r.skipped ? `；${r.skipped} 个正在用、没动（${(r.skipped_names || []).join("、")}）` : ""));
  } catch (e) { toast(e.message, true); }
  finally { btn.disabled = false; }
});

async function loadPaint() {
  try {
    showPaint(await api("/api/paint"));
  } catch (e) { $("#paint-status").textContent = "看不了：" + e.message; }
}
function showPaint(p) {
  const box = $("#paint-services"); box.innerHTML = "";
  for (const s of p.services || []) {
    const row = el("div", "field");
    const head = el("span"); head.textContent = s.name + " ";
    const state = el("small", "test-result " + (s.problem ? "err" : s.has_key ? "ok" : ""));
    state.textContent = s.problem ? "暂时不能用" : s.has_key ? "已填 Key" : "没填 Key";
    head.append(state);
    const link = el("a"); link.href = s.key_url; link.target = "_blank"; link.rel = "noopener"; link.textContent = "去拿 Key";
    head.append(link);
    const note = el("small", "hint"); note.textContent = s.problem || s.note;
    const line = el("div", "test-row");
    const input = el("input"); input.type = "password"; input.autocomplete = "off"; input.style.flex = "1"; input.style.minWidth = "220px";
    input.placeholder = s.has_key ? "已填好；要换就粘贴新的" : `粘贴${s.name.split(" ")[0]}的 Key`;
    input.setAttribute("aria-label", s.name + " 的 Key");
    const save = el("button", "ghost small"); save.type = "button"; save.textContent = "保存";
    save.addEventListener("click", async () => {
      if (!input.value.trim()) { hintToast("先粘贴 Key"); return; }
      save.disabled = true;
      try { showPaint(await api("/api/paint/key", { service: s.id, api_key: input.value.trim() })); toast("保存好了"); }
      catch (e) { toast(e.message, true); } finally { save.disabled = false; }
    });
    line.append(input, save);
    row.append(head, note, line);
    box.append(row);
  }
  const usable = (p.services || []).filter((s) => s.has_key && !s.problem);
  $("#paint-status").textContent = usable.length ? `能画了（先用${usable[0].name}）${p.drawn ? `，这次已经画了 ${p.drawn} 张` : ""}`
    : p.ready ? "填了 Key 的都暂时不能用（原因在上面）；可以填另一家的 Key，或者处理好以后再点“试画”。" : "还不能画：填一家的 Key（都免费注册）。";
  $("#paint-test").disabled = !p.ready;
}
$("#paint-test").addEventListener("click", async () => {
  const btn = $("#paint-test"), msg = $("#paint-msg");
  const say = (text, cls = "") => { msg.textContent = text; msg.className = "test-result " + cls; };
  btn.disabled = true; say("正在画，十几秒…");
  try {
    const r = await api("/api/paint/test", { prompt: $("#paint-prompt").value, size: $("#paint-size").value });
    if (!r.ok) { say(r.error, "err"); return; }
    say(`画好了（${r.service_name}，${r.size}，${r.seconds} 秒${r.switched ? "；硅基流动不能用，换了魔搭" : ""}）`, "ok");
    $("#paint-out").href = $("#paint-img").src = "/api/media/" + r.file; $("#paint-out").hidden = false;
  } catch (e) { say("没画成：" + e.message, "err"); }
  finally { btn.disabled = false; loadPaint(); }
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
const CHECK_TEXT = { pending: "还没验", pass: "过了", fail: "没过", cant: "验不了", unverified: "改过之后没再验" };
const PLAN_MARK = { pending: "○", in_progress: "▶", done: "✓", dropped: "✗" };
const PLAN_TEXT = { pending: "待做", in_progress: "进行中", done: "完成", dropped: "放弃" };

// 她的计划（多步骤任务时才有）：每次更新都换成最新的一份，放在当前进度的位置
// 界面 F（曦光 v5）：每一步前面一颗星——做完的是主色、在做的慢慢转、没做的很淡；底下一条进度条，末端一颗星，
// 她还在做的时候进度条呼吸、流光（live），做完就静下来
function planBox(p, live) {
  const box = el("div", "plan x-plan" + (live ? " live" : ""));
  const kept = (p.steps || []).filter((s) => s.status !== "dropped");
  const done = kept.filter((s) => s.status === "done").length;
  const head = el("div", "p-title", "她的计划");
  if ((p.version || 1) > 1) head.append(el("small", "p-ver", `第 ${p.version} 版`));
  if (kept.length) head.append(el("span", "p-count", `${done} / ${kept.length}`));
  box.append(head);
  if (p.reason) box.append(el("div", "p-reason", "为什么这样改：" + p.reason));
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
      li.title = (CHECK_TEXT[st] || "") + (c.how ? " · 怎么看：" + c.how : "") + (c.evidence ? " · 看到的：" + c.evidence : "");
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
  const bad = checks.filter((c) => c.status === "fail").length;
  d.append(el("summary", "", `验收 ${ok}/${n} 过了` + (bad ? ` · ${bad} 条没过` : "") + (ok < n && !bad ? " · 有的没验成" : "")));
  if (ok < n) d.open = true;                       // 有没过 / 没验成的：直接摊开给他看
  const ul = el("ul");
  for (const c of checks) {
    const li = el("li", "check " + c.status);
    li.append(el("span", "c-mark", CHECK_MARK[c.status] || "○"));
    if (c.auto) li.append(el("span", "c-auto", "真跑一遍"));   // 程序按项目加的：跑测试 / 浏览器点一遍（tryout.py）
    li.append(el("span", "c-text", c.text), el("span", "c-state", CHECK_TEXT[c.status] || ""));
    if (c.ran) li.append(el("div", "c-ran", `跑了 ${c.ran.command}` + (c.ran.exit === null || c.ran.exit === undefined
      ? "（在后台跑着）" : ` → 退出码 ${c.ran.exit}`)));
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
// 只有他本来就在底部附近才跟着往下；往上翻了就不动，底下出一颗“回到最新”。force：他自己发了话、切回聊天这类，直接到底
let followLatest = true;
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
      if (im && im.seen) a.title = "她看到的：" + im.seen;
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
  const title = el("div", "err-title", /停止|停下/.test(head) ? "停下了" : "这次没做成");
  box.append(title, el("div", "err-why", head || "出了点问题"));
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
  const b = el("button", "primary small resume-btn", status === "partial" ? "把没做好的补上" : "继续这个任务");
  b.type = "button";
  b.addEventListener("click", () => { b.disabled = true; resumeTask(taskId, goal); });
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
  }
  if (media.voice_failed) {
    turn.row.append(el("div", "meta", "（这句想用语音发，没录成：" + media.voice_failed + "）"));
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

// 模型的思考过程：边想边显示在一个框里（12-07 他要看得到她怎么想的：想完不再马上收起，这一句答完才收起，点一下能再展开）
function addReasoning(turn, text) {
  if (!turn.reasoning) {
    const d = el("details", "reasoning");
    d.open = true;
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
  (turn.thoughtBoxes = turn.thoughtBoxes || []).push(r.d);
  turn.reasoning = null;
}
// 这一句答完：想过的那几段收起来（回答在下面，想看再点开）
function foldReasoning(turn) {
  for (const d of turn.thoughtBoxes || []) d.open = false;
  turn.thoughtBoxes = [];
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
  const html = renderMarkdown(cleanDraft(d.text));
  d.el.innerHTML = d.frozen ? html
    : html.replace(/(<\/(?:p|li|h\d|td|code)>)((?:<\/[a-z0-9]+>)*)$/, '<span class="caret">▍</span>$1$2') || '<span class="caret">▍</span>';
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

// 本机模型读提示（还没开始写）：显示读到哪了、还要多久，不然看起来像卡住了
// ---------- 运行数据（12-06 他：每秒写多少 token 这类数据要直接看得到，按大家最关心的排）
// 写速度四档：<10 慢（红）· 10–25 能用（橙）· 25–50 流畅（绿）· ≥50 快（蓝）。中文看字大约每秒 6~8 个 token，
// 低于 10 字蹦得比看得还慢；50 以上和常见云端模型差不多。（“等第一个字多久”12-06 他说看不懂、也不在乎，不再单独显示）
function speedTier(tps) {
  if (!(tps > 0)) return null;
  return tps < 10 ? ["slow", "慢"] : tps < 25 ? ["mid", "能用"] : tps < 50 ? ["ok", "流畅"] : ["fast", "快"];
}
function fmtTps(n) { return n >= 100 ? String(Math.round(n)) : n.toFixed(1); }
function fmtWait(n) { return n < 10 ? `${n.toFixed(1)} 秒` : fmtSecs(n); }
function fmtTok(n) { return n >= 10000 ? `${(n / 10000).toFixed(1)} 万` : n.toLocaleString(); }
function fmtK(n) { return n >= 1024 ? `${Math.round(n / 1024)}K` : String(n); }   // 上下文按 1024 算（引擎写的 48K 就是 49152）
const FINISH_CUT = new Set(["length", "max_tokens"]);
// 一句一共用了多少 token：读的（新读的 + 接着用上一句的）+ 写的。云端也是这么算钱的
function totalTok(st) { return (st.in || 0) + (st.reused || 0) + (st.out || 0); }
function tokSplit(st) {
  const parts = [];
  if (st.in || st.reused) parts.push(`读 ${fmtTok((st.in || 0) + (st.reused || 0))}`);
  if (st.out) parts.push(`写 ${fmtTok(st.out)}`);
  return parts.join(" · ");
}
// 回答下面那一行（12-06 他：常用的是 总 token、时间、tok/s，按这个顺序）：共多少 token · 用时 · 写多快 · 谁答的 ⓘ。
// ⓘ 里只放上面没有的：读、写各多少（各用了多久）、上下文、用了几次工具。出事才有的提示跟在下面
function runStats(st, seconds) {
  const box = el("div", "run-stats");
  const line = el("div", "rs-line");
  const tok = totalTok(st);
  if (tok) {
    const t = el("span", "rs-tok", `共 ${fmtTok(tok)} token`);
    t.title = tokSplit(st) + "（token：模型读写的最小单位，约 1~1.5 个汉字）";
    line.append(t);
  }
  const total = st.total != null ? st.total : seconds;
  if (total != null) {
    const t = el("span", "rs-total", `用时 ${fmtWait(total)}`);
    t.title = "从发出去到答完";
    line.append(t);
  }
  const tier = speedTier(st.tps);
  if (tier) {
    const v = el("b", "rs-tps spd-" + tier[0], `${st.approx ? "约 " : ""}${fmtTps(st.tps)} tok/s`);
    v.title = `每秒写多少 token：${tier[1]}（慢 <10 · 能用 10–25 · 流畅 25–50 · 快 ≥50）`;
    line.append(v);
  }
  if (st.model) {
    const m = el("span", "rs-model", (st.local ? "" : "云端 · ") + st.model);
    m.title = st.local ? "本地模型" : "云端模型";
    line.append(m);
  }
  box.append(line);
  const det = el("div", "rs-detail");
  det.hidden = true;
  const row = (k, v) => { if (v) det.append(el("span", "k", k), el("span", "v", v)); };
  if (st.in || st.reused) {
    let v = `${fmtTok((st.in || 0) + (st.reused || 0))} token`;
    if (st.reused) v += `（${fmtTok(st.reused)} 是上一句读过的，直接接着用）`;
    if (st.in_s) v += ` · ${fmtWait(st.in_s)}`;
    row("读", v);
  }
  if (st.out) row("写", `${fmtTok(st.out)} token` + (st.out_s ? ` · ${fmtWait(st.out_s)}` : "") + (st.approx ? "（速度是按第一个字到最后估的）" : ""));
  if (st.think) row("其中想", `${fmtTok(st.think)} token`);
  if (st.used) row("上下文", st.ctx ? `${fmtK(st.used)} / ${fmtK(st.ctx)}` : `用了 ${fmtK(st.used)}`);
  if (st.tools) row("工具", `${st.tools} 次`);
  if (st.calls > 1) row("问模型", `${st.calls} 次`);
  // 这件事内核六段各做了什么（core/stages.py 的分段账）：跳过的灰、出错的标红，没走到的不写
  const stages = (st.stages || []).filter(s => s && s.outcome !== "none");
  if (stages.length) {
    det.append(el("span", "rs-sec", "这件事怎么做的"));
    for (const s of stages) det.append(el("span", "k", s.name), el("span", `v rs-stage rs-${s.outcome}`, s.text));
  }
  if (det.childElementCount) {
    const more = el("button", "rs-more", "i");
    more.type = "button";
    more.title = stages.length ? "读写多少、这件事每一段怎么做的" : "读了多少、写了多少";
    line.append(more);
    more.addEventListener("click", () => { det.hidden = !det.hidden; more.classList.toggle("on", !det.hidden); });
    box.append(det);
  }
  const warns = [];
  if (FINISH_CUT.has(st.finish)) warns.push("写到长度上限，后面没写完");
  if (st.used && st.ctx && st.used / st.ctx >= 0.85) warns.push(`上下文快满了（${fmtK(st.used)} / ${fmtK(st.ctx)}）`);
  if (st.swap) warns.push(st.swap);   // 本地太慢、开不起来，或者选的模型用不了：这句是换的模型答的（agent._swap）
  for (const w of warns) box.append(el("div", "rs-warn", w));
  return box;
}
// 顶栏模型按钮上的速度：她在写时实时跳，不写时是上一句的
let lastSpeed = null, lastStats = null;
// 那一句是不是别的本地模型答的（她后来换了模型）：那一句的速度不能当成现在这个的
function staleStats(st) { return !!(st && st.local && st.model && brainShort && st.model !== brainShort); }
// 12-06 他：顶栏写着几个小时前那句回答的 Qwen4-35B-A3B（186 tok/s），后台早换成 Qwen3.8-27B 了。
// 以前顶栏的名字是从回答下面那行（连同打开页面时的旧对话）带来的；现在以后端说的为准，回答下面那行只说那一句是谁答的
function applyBrainNow(b) {
  if (!b) return;
  brainNow = b;
  const name = b.model || "";
  if (name !== brainShort) {
    brainShort = name;
    if (state) updateSwitcher();
  }
  if (!running && (staleStats(lastStats) || !lastSpeed)) showSpeed(b.write || null, false, true);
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
function noteModel(st, old) {
  if (st) lastStats = st;
  // 刚答完的这一句：答的那个就是现在开着的；打开页面时的旧对话不算（那时可能是别的模型）
  if (!old && st && st.local && st.model && st.model !== brainShort) { brainShort = st.model; if (state) updateSwitcher(); }
  const sp = $("#switch-speed");   // 上下文用到 85% 以上：速度旁边一个橙点
  if (sp && st) sp.classList.toggle("ctx-warn", !!(st.used && st.ctx && st.used / st.ctx >= 0.85));
}
function showSpeed(tps, live, measured) {
  const sp = $("#switch-speed");
  if (!sp) return;
  const tier = speedTier(tps);
  if (!tier) { sp.hidden = true; return; }
  if (!live && !measured) lastSpeed = tps;
  sp.hidden = false;
  sp.className = "switch-speed spd-" + tier[0] + (live ? " live" : "") + (sp.classList.contains("ctx-warn") ? " ctx-warn" : "");
  sp.textContent = `${fmtTps(tps)} tok/s`;
  sp.title = (live ? "正在写，每秒写的 token" : measured ? `${brainShort} 平时每秒写的 token（聊天 / 试速度时记的）` : "上一句每秒写的 token") + `：${tier[1]}`;
}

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
// 点顶栏模型按钮：最上面一块运行情况——写多快、上一句用了多少 token 和多久、上下文；本地模型再加显卡、内存（只在开着时每 5 秒查一次）
let runCardTimer = 0, runMachine = null;
function runCardNum(k, v, cls, sub) {
  const n = el("div", "rc-num");
  n.append(el("div", "k", k));
  const vv = el("div", "v" + (cls ? " spd-" + cls : ""));
  vv.innerHTML = v;
  n.append(vv);
  if (sub) n.append(typeof sub === "string" ? el("div", "s" + (cls ? " spd-" + cls : ""), sub) : sub);
  return n;
}
function renderRunCard() {
  const card = $("#run-card"), st = lastStats, own = state && state.settings.model === "yuandai-brain", m = runMachine;
  // 12-09：关了本机大脑，面板还冒充“在运行”+ 上一句的 token——以 brainNow.status 为准
  const ownOff = own && brainNow && ((brainNow.status || "") === "off" || (brainNow.status || "") === "failed");
  if (!card) return;
  if (!st && !own) { card.hidden = true; return; }
  card.hidden = false;
  card.innerHTML = "";
  const head = el("div", "rc-head");
  const name = el("div", "rc-name");
  const okish = !ownOff && (!own || !m || m.status === "ready");
  name.append(el("b", "", own ? "本地模型" : "云端模型"));
  if (ownOff) name.append(el("span", "rc-state", brainNow.status === "failed" ? "没开起来" : "没开"));
  else if (own) name.append(el("span", "rc-state" + (okish ? " on" : ""), m ? m.status_text : "…"));
  if (!ownOff && own && (m && m.model || brainShort)) name.append(el("span", "rc-model", (m && m.model) || brainShort));
  else if (!ownOff && st && st.model) name.append(el("span", "rc-model", st.model));
  head.append(name);
  if (own) {
    const more = el("button", "link rc-more", "详细 ›");
    more.type = "button";
    more.title = "本地模型页：试过的设置、最近发生的事";
    more.addEventListener("click", () => { closeSwitcher(); showView("settings", "brain"); });
    head.append(more);
  }
  card.append(head);
  if (ownOff) {
    card.append(el("div", "rc-note", "远黛没开着本地模型。去“设置 → 大脑”打开它，或者点顶栏切到你在用的云端模型。"));
    return;
  }
  if (own && staleStats(st)) card.append(el("div", "rc-note", `上一句是 ${st.model} 答的；她后来换成了 ${brainShort}，下面是那一句的数`));
  const nums = el("div", "rc-nums");
  const tier = st ? speedTier(st.tps) : null;
  // 和回答下面那行同一个顺序：token、用时 → 速度 → 上下文
  const tok = st ? totalTok(st) : 0;
  const total = st && st.total != null ? st.total : null;
  nums.append(runCardNum("上一句", tok ? `${fmtTok(tok)}<small>token</small>` : "—", "", total != null ? `用时 ${fmtWait(total)}` : "还没答过"));
  nums.append(runCardNum("速度", tier ? `${st.approx ? "约 " : ""}${fmtTps(st.tps)}<small>tok/s</small>` : "—", tier && tier[0], tier ? tier[1] : ""));
  const ctx = (st && st.ctx) || (m && m.ctx);
  const used = st && st.used;
  const full = used && ctx ? used / ctx : 0;
  const cbar = el("div", "rc-ctxbar" + (full >= 0.85 ? " warn" : ""));
  if (full) { const i = el("i"); i.style.width = `${Math.min(100, full * 100)}%`; cbar.append(i); }
  nums.append(runCardNum("上下文", used ? `${fmtK(used)}<small>${ctx ? " / " + fmtK(ctx) : ""}</small>` : ctx ? `<small>一共</small> ${fmtK(ctx)}` : "—",
    full >= 0.85 ? "mid" : "", full ? cbar : ""));
  card.append(nums);
  if (own && m) { const hw = el("div", "rc-hw"); if (hwBars(hw, m, true)) card.append(hw); }
}
async function runCardTick() {
  clearTimeout(runCardTimer);
  if ($("#switch-panel").hidden) return;
  if (state && state.settings.model === "yuandai-brain" && !(brainNow && ((brainNow.status || "") === "off" || (brainNow.status || "") === "failed"))) {
    try {
      runMachine = await api("/api/brain/machine");
      if (runMachine && runMachine.model !== undefined && runMachine.model !== brainShort) brainNowTick();   // 她换了模型：顶栏跟着换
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
  const reused = ev.reused > 0 ? `前面 ${ev.reused} 个 token 上次读过，` : "";
  const finished = ev.done >= ev.total;
  turn.readingText.textContent = finished ? "读完了，开始写" : `正在读你的话和背景 ${pct}%`;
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
    stop.title = "只停这一步，她会换个办法接着做";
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
  if (ev.writing && ev.writing.tps > 0) {
    // 已经开始写了：写多快直接显示，顶栏模型按钮跟着跳
    say.textContent = `正在写 · ${fmtTps(ev.writing.tps)} tok/s`;
    say.className = "spd-" + speedTier(ev.writing.tps)[0];
    turn.thinking.classList.remove("quiet");
    showSpeed(ev.writing.tps, true);
    return;
  }
  if (ev.secs < 5) { say.textContent = base; turn.thinking.classList.remove("quiet"); return; }
  if (ev.quiet >= 30) {
    say.textContent = `模型 ${fmtSecs(ev.quiet)}没有回应，${fmtSecs(ev.limit)}没动静会停下`;
    turn.thinking.classList.add("quiet");
  } else {
    say.textContent = `${base} ${fmtSecs(ev.secs)}`;
    turn.thinking.classList.remove("quiet");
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
  if (ev.type === "reading") { showReading(turn, ev); return; }
  if (ev.type === "added") { markAdded(ev.text, "她看到了"); return; }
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
    if (say) say.textContent = "远黛在录语音…";
  } else if (ev.type === "checking") {
    turn.steps.append(el("div", "thought", ev.n > 1 ? `未通过验收，正在修改（第 ${ev.n} 次）`
      : "交差前先验收：一条一条真去看…"));
  } else if (ev.type === "checks") {
    turn.checks = ev.checks || [];
  } else if (ev.type === "verifying") {
    turn.verifying = el("div", "thought", "正在检查结果…");
    turn.steps.append(turn.verifying);
  } else if (ev.type === "verify") {
    if (turn.verifying) { turn.verifying.remove(); turn.verifying = null; }
    const line = verifyLine(ev);
    if (ev.repairing) {
      line.textContent += "，正在让远黛修正";
      turn.steps.append(line);
    } else if (ev.verdict === "pass") {
      turn.verdict = line;  // 放在最终回答下面
    }
    // 修正过还没过的：不挂在回答下面（12-03 他问“这是要干嘛”）。没核实的她自己在回答里说；检查结论在任务记录里
  } else if (ev.type === "done") {
    Object.values(turn.tools).forEach(endTool);
    unpinPlan(turn);
    setThinking(turn, false);
    if (ev.ok) dropDraft(turn); else keepCutDraft(turn);
    foldReasoning(turn);
    setAnswer(turn, ev.answer || ev.error, !ev.ok, ev.media);
    if (ev.ok && ev.media && ev.media.voice && ev.media.voice.autoplay) {     // 刚发来的语音条：自动放（以前的不放）
      const note = [...turn.row.querySelectorAll(".voice-note")].pop();
      if (note && note.autoPlay) note.autoPlay();
    }
    if (ev.ok && ev.files && ev.files.length) turn.row.append(fileCards(ev.files));
    if (ev.ok && turn.checks && turn.checks.length) turn.row.append(checksCard(turn.checks));
    if (turn.verdict) turn.row.append(turn.verdict);
    if (ev.ok && ev.stats && ev.stats.model) {
      turn.row.append(runStats(ev.stats, ev.seconds));
      noteModel(ev.stats);
      if (ev.stats.tps) showSpeed(ev.stats.tps, false); else showSpeed(lastSpeed, false);
    } else if (ev.ok && ev.model_calls !== undefined) {
      const extra = ev.verify_calls ? ` · 检查 ${ev.verify_calls} 次` : "";
      turn.row.append(el("div", "meta", `${ev.seconds} 秒 · 模型调用 ${ev.model_calls} 次 · 工具 ${ev.tool_calls} 次${extra}`));
    }
    if (!ev.ok) showSpeed(lastSpeed, false);
    if (ev.resumable && ev.task_id) {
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
  if (!running) { clearMessages(); loadHistory().catch(() => {}); }
}

function setRunning(on) {
  running = on;
  applyIcon(themeNow());
  $("#switch-btn").disabled = on;
  if (on) closeSwitcher();
  showStop();
  // 她回答的时候也能接着打字：发出去的是“补充”，不打断她（她在做好几步的事，下一步就看到；只是回一句话的，答完接着回）
  $("#send").title = on ? "补充（不会打断她）" : "发送（Enter）";
  $("#input").placeholder = on ? "可以继续补充，不会打断她" : "和远黛说点什么…";
}

// 她回答时他补充的话：[{text, note}]；done 里的 unread（她没来得及看的）和发晚了的（她刚好答完）答完一起接着发
let addedNotes = [];
let addedLater = [];
function markAdded(text, how) {
  const a = addedNotes.find((x) => x.text === text && !x.done);
  if (!a) return;
  a.note.textContent = how;
  if (how === "她看到了") a.done = true;
}
async function sendAdded(text) {
  if (pendingImages.length || pendingFiles.length) return hintToast("图片和文件等她答完再发");
  addUser(text, false);
  const rows = document.querySelectorAll("#messages .msg.user");
  const note = el("div", "added-note", "补充 · 不打断她，她会接着看到");
  rows[rows.length - 1].classList.add("has-added");
  rows[rows.length - 1].append(note);
  addedNotes.push({ text, note, done: false });
  $("#input").value = ""; autoGrow();
  try {
    await api("/api/chat/add", { message: text });
  } catch (e) {
    addedLater.push(text);                 // 她刚好答完、不收了：答完接着发
    note.textContent = "补充 · 她答完这句就接着回你";
  }
}

async function streamTurn(url, body, turn) {
  setThinking(turn, true);
  setRunning(true);
  let gotDone = false;
  try {
    const r = await fetch(url, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!r.ok) {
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
          if (ev.type === "done") { gotDone = true; turn.unread = ev.unread || []; turn.endedOk = !!ev.ok; }
          setThinking(turn, ev.type !== "done");
          handleEvent(turn, ev);
        }
      }
    }
    if (!gotDone) { setThinking(turn, false); keepCutDraft(turn); setAnswer(turn, "连接已中断。可在“任务”页继续。", true); }
  } catch (e) {
    setThinking(turn, false);
    keepCutDraft(turn);
    setAnswer(turn, e.message, true);
  } finally {
    setRunning(false);
    unpinPlan(turn);
    if (turn.plan) turn.plan.classList.remove("live");
    Object.values(turn.tools).forEach(endTool);
    turn.row.querySelectorAll(".x-bar.live").forEach((b) => b.classList.remove("live"));
    $("#input").focus();
    loadChats(); refreshCostLine(); loadTaskBadge(); loadPlatforms();
    // 她回话时他补充的、她还没来得及看的：接着发给她（被停下 / 没答成的，连原来那句一起，不然她不知道在补充什么）
    const more = [...(turn.unread || []), ...addedLater];
    addedLater = [];
    for (const a of addedNotes) if (!a.done && more.includes(a.text)) a.note.textContent = "补充 · 她接着回这句";
    addedNotes = [];
    if (more.length) {
      const text = (turn.endedOk || !turn.goal ? "" : turn.goal + "\n") + more.join("\n");
      const next = addAssistant();
      next.goal = text;
      streamTurn("/api/chat", { message: text, images: [], files: [] }, next);
    }
  }
}

async function send(text) {
  text = text.trim();
  if (running) { if (text) sendAdded(text); return; }
  if (pendingImages.some((p) => !p.name) || pendingFiles.some((p) => !p.path)) return hintToast("还在传，稍等一下");
  const images = pendingImages.map((p) => p.name);
  const files = pendingFiles.map((p) => p.path);
  if (!text && !images.length && !files.length) return;
  if (!state.configured) { hintToast("先选一个模型吧"); showView("settings"); return; }
  const shown = text || (images.length ? (images.length > 1 ? `（发来 ${images.length} 张图片）` : "（发来一张图片）")
    : `（发来文件：${pendingFiles.map((p) => p.name).join("、")}）`);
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
  tray.innerHTML = "";
  tray.hidden = !pendingImages.length && !pendingFiles.length;
  for (const p of pendingImages) {
    const box = el("div", "pending-image" + (p.name ? "" : " uploading"));
    const img = el("img"); img.src = p.url; img.alt = "要发的图片";
    const x = el("button", "pending-remove", "×"); x.type = "button"; x.title = "不发这张";
    x.addEventListener("click", () => { pendingImages = pendingImages.filter((q) => q !== p); URL.revokeObjectURL(p.url); renderPendingImages(); });
    box.append(img, x);
    tray.append(box);
  }
  for (const p of pendingFiles) {
    const box = el("div", "pending-file" + (p.path ? "" : " uploading"));
    box.append(fileChip(p, "div"));
    const x = el("button", "pending-remove", "×"); x.type = "button"; x.title = "不发这个文件";
    x.addEventListener("click", () => { pendingFiles = pendingFiles.filter((q) => q !== p); renderPendingImages(); });
    box.append(x);
    tray.append(box);
  }
}
async function addAnyFiles(files) {
  // 图片走看图；别的（文档、表格、文本……）存好，发送时她会读
  files = [...files];
  const isImg = (f) => /^image\/(png|jpe?g|webp|gif)$/.test(f.type);
  if (files.some(isImg)) await addImageFiles(files.filter(isImg));
  for (const f of files.filter((f) => !isImg(f))) {
    if (pendingFiles.length >= MAX_FILES) { hintToast(`一次最多发 ${MAX_FILES} 个文件`); break; }
    if (f.size > 50 * 1024 * 1024) { hintToast(`${f.name} 太大了（最大 50 MB）`); continue; }
    const p = { name: f.name, path: "", size_text: "上传中…" };
    pendingFiles.push(p);
    renderPendingImages();
    try {
      const r = await api("/api/files", { name: f.name, data: await readAsDataURL(f) });
      Object.assign(p, { path: r.path, name: r.name, size_text: r.size_text });
    } catch (e) {
      toast(`${f.name} 没传上：` + e.message, true);
      pendingFiles = pendingFiles.filter((q) => q !== p);
    }
    renderPendingImages();
  }
  $("#input").focus();
}
function readAsDataURL(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result); r.onerror = () => reject(r.error || new Error("读不出来"));
    r.readAsDataURL(file);
  });
}
async function addImageFiles(files) {
  const imgs = [...files].filter((f) => /^image\/(png|jpe?g|webp|gif)$/.test(f.type));
  if (!imgs.length) return false;
  for (const f of imgs) {
    if (pendingImages.length >= MAX_IMAGES) { hintToast(`一次最多发 ${MAX_IMAGES} 张`); break; }
    if (f.size > 15 * 1024 * 1024) { hintToast("这张图片太大了（最大 15 MB）"); continue; }
    const p = { name: "", url: URL.createObjectURL(f) };
    pendingImages.push(p);
    renderPendingImages();
    try {
      const r = await api("/api/images", { data: await readAsDataURL(f) });
      p.name = r.name;
    } catch (e) {
      toast("图片没传上：" + e.message, true);
      pendingImages = pendingImages.filter((q) => q !== p); URL.revokeObjectURL(p.url);
    }
    renderPendingImages();
  }
  $("#input").focus();
  return true;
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
  if (running) { hintToast("她还没停下来，稍等再点一次"); return false; }
  return true;
}

async function resumeTask(taskId, goal) {
  if (!await stopFirst()) return;
  showView("chat");
  addUser("继续任务" + (goal ? "：" + goal : ""));
  const turn = addAssistant();
  turn.goal = goal;
  await streamTurn(`/api/tasks/${encodeURIComponent(taskId)}/resume`, {}, turn);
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

$("#new-chat").addEventListener("click", async () => {
  if (!await stopFirst()) return;
  try {
    await api("/api/reset", {});
    clearMessages();
    showView("chat");
    loadChats();
  } catch (e) { toast(e.message, true); }
});

function clearMessages() {
  document.querySelectorAll("#messages .msg").forEach((m) => m.remove());
  followLatest = true;
  dockedTurn = null; clearDock();
  $("#empty").hidden = false;
  setSubtitle("");
}

async function loadHistory() {
  const r = await api("/api/history");
  currentChat = r.chat_id || "";
  r.messages.forEach((m, i) => {
    if (m.role === "user") { const row = addUser(m.content, false, m.images, m.files); if (m.heard) markHeard(row, m.heard); }
    else if (m.role === "assistant" && m.proactive) addProactive(m.content, m.proactive.id, !!m.proactive.reminder);
    else if (m.role === "assistant" && m.error) {
      // 没做成的那一轮：照样显示你说的话和原因；是这段对话的最后一条时，还能接着做
      const turn = addAssistant(m.content, true);
      if (m.resumable && m.task_id && i === r.messages.length - 1) {
        addResumeButton(turn, m.status, m.task_id, r.messages[i - 1] ? r.messages[i - 1].content : "");
      }
    } else if (m.role === "assistant") {
      const turn = addAssistant(m.content, false, m.media);
      if (m.files && m.files.length) turn.row.append(fileCards(m.files.map(cardOf)));
      if (m.checks && m.checks.length) turn.row.append(checksCard(m.checks));
      if (m.stats && m.stats.model) {
        turn.row.append(runStats(m.stats));
        noteModel(m.stats, true);
        if (m.stats.tps && !staleStats(m.stats)) lastSpeed = m.stats.tps;
      }
    }
  });
  // 最后一句是别的本地模型答的（她后来换了）：顶栏写现在这个模型平时的速度
  if (staleStats(lastStats) || !lastSpeed) showSpeed(lastSpeed || (brainNow && brainNow.write) || null, false, !lastSpeed);
  else showSpeed(lastSpeed, false);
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
  turn.row.insertBefore(el("div", "meta note", reminder ? "她答应你到点说的"
    : "她主动说的"), turn.row.firstChild);
}
async function pollFeed() {
  if (feedBusy) return;
  feedBusy = true;
  try {
    const visible = document.visibilityState === "visible" ? 1 : 0;
    const r = await api(`/api/feed?after=${feedAfter}&visible=${visible}&tab=${feedTab}`);
    for (const it of r.items) addProactive(it.text, it.id, it.reminder);
    feedAfter = Math.max(feedAfter, r.last || 0);
  } catch (_) { /* 后台关了：下次再试 */ } finally { feedBusy = false; }
}
setInterval(pollFeed, 15000);
document.addEventListener("visibilitychange", pollFeed);

// ================================================================ 记忆
let memoryReq = 0;
let memAll = [];                 // 全部记忆（新的在前），每条带 info：来龙去脉
const memState = { tab: "about", shown: 0, query: "" };
async function loadMemories() {
  const my = ++memoryReq;            // 连续刷新时只显示最后一次的结果，避免重复
  try {
    const r = await api("/api/memories");
    if (my !== memoryReq) return;
    renderKeeper(r.keeper);
    memAll = r.memories;
    renderMemoryPage();
  } catch (e) { toast(e.message, true); }
  loadDeleted();
}

// 最近删除（12-05 他定的：本机删掉的留 30 天，能找回，过了 30 天彻底删掉；不上云端）
async function loadDeleted() {
  let r;
  try { r = await api("/api/memories/recently-deleted"); } catch (_) { return; }
  const items = r.items || [];
  $("#mem-deleted").hidden = !items.length;
  $("#mem-deleted-count").textContent = items.length ? `${items.length} 条` : "";
  const box = $("#memory-deleted");
  box.innerHTML = "";
  for (const d of items.slice(0, 200)) {
    const row = el("div", "mem-deleted-row");
    const body = el("div", "");
    body.append(el("span", "", d.content));
    body.append(el("small", "hint", `${fmtTime(d.at)} 删除${d.why ? `（${d.why}）` : ""} · ${d.days_left} 天后彻底删除`));
    const btn = el("button", "small", "找回");
    btn.type = "button";
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await postJson(`/api/memories/recently-deleted/${encodeURIComponent(d.id)}/take-back`, {});
        toast("已找回，记忆里又有这一条了");
        loadMemories();
      } catch (e) { toast(e.message, true); btn.disabled = false; }
    });
    row.append(body, btn);
    box.append(row);
  }
}

// 一条记忆现在是什么情况：active 在用 / merged 被合并 / corrected 被更正（newer：有更新的说法）/ denied 你否定的
function memState_(m) { return (m.info && m.info.state) || (m.status === "active" ? "active" : "denied"); }
const KIND_ORDER = ["fact", "preference", "plan", "event", "episode", "self", "lesson", "knowledge", "other"];
// 一次只看一类（12-06：八类摞在一页、每类五条、每条一个“否定”，他说乱）。
// “关于你”是她对他的认识，最该他看一眼、不对就改；“聊过的事”是她自己回想用的流水账，放最后。
const MEM_TABS = [   // [id, 名字, 包含的类别, 一句话说明]
  ["about", "关于你", ["fact", "preference", "plan", "event", "other"], "关于你的事实、喜好和计划"],
  ["lesson", "她学到的", ["lesson"], "从你的纠正中总结的做事方法"],
  ["self", "她自己", ["self"], "她的喜好、看法和对你的承诺"],
  ["knowledge", "网上学会的", ["knowledge"], "上网学到的知识，每条经两个以上来源核对"],
  ["episode", "聊过的事", ["episode"], "每次对话的要点和结论"],
];
const MEM_PAGE = 30;
function kindOf(m) { return KIND_ORDER.includes(m.kind) ? m.kind : "other"; }
function tabOf(m) { return (MEM_TABS.find((t) => t[2].includes(kindOf(m))) || MEM_TABS[0])[0]; }
function memMatches(m, q) {
  if (!q) return true;
  const hay = (m.content + " " + (m.evidence || "") + " " + (m.tags || []).join(" ")).toLowerCase();
  return q.toLowerCase().split(/\s+/).filter(Boolean).every((w) => hay.includes(w));
}

// ----- 记忆星图（starmap.js）：默认收着，只露一线星空；展开看全部。点星 → 下面这张卡（和列表里同一张：原话、来历、否定）
const skyRoot = $("#mem-sky");
let skyMounted = false;
function skyOpen(open) {
  skyRoot.dataset.open = open ? "1" : "0";
  if (!open) skyHide();
  try { localStorage.setItem("yuandai-sky-open", open ? "1" : "0"); } catch (_) { /* 无痕模式 */ }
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
    try { if (localStorage.getItem("yuandai-sky-open") === "1") skyOpen(true); } catch (_) { /* 无痕模式 */ }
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
$("#sky-open").addEventListener("click", () => skyOpen(true));
$("#sky-close").addEventListener("click", () => skyOpen(false));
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
  if (e.key !== "Escape") return;
  if (!$("#sky-back").hidden || !$("#sky-card").hidden) $("#sky-back").click(); else skyOpen(false);
});

function renderMemoryPage() {
  renderSky();
  const active = memAll.filter((m) => memState_(m) === "active");
  const old = memAll.filter((m) => memState_(m) !== "active");
  const byId = Object.fromEntries(memAll.map((m) => [m.id, m]));
  const q = memState.query.trim();
  // 顺序和别处统一（ced15dc）：按时间从上往下，最新的在最下面；“更早的”按钮在列表上头
  const oldest = (xs) => [...xs].sort((a, b) => (a.created_at || 0) - (b.created_at || 0));
  // 类别
  const counts = {};
  for (const m of active) counts[tabOf(m)] = (counts[tabOf(m)] || 0) + 1;
  if (!counts[memState.tab] && active.length) memState.tab = (MEM_TABS.find((t) => counts[t[0]]) || MEM_TABS[0])[0];
  const kinds = $("#mem-kinds");
  kinds.innerHTML = "";
  for (const [id, label] of MEM_TABS) {
    if (!counts[id]) continue;
    const b = el("button", "mem-kind" + (!q && memState.tab === id ? " active" : ""));
    b.type = "button"; b.setAttribute("role", "tab"); b.dataset.tab = id;
    b.append(el("span", "", label), el("b", "", String(counts[id])));
    b.addEventListener("click", () => {
      memState.tab = id; memState.shown = 0;
      if (memState.query) { memState.query = ""; $("#mem-search").value = ""; }
      renderMemoryPage();
    });
    kinds.append(b);
  }
  // 这一类一句话说明 + 要紧的数字（她猜的有几条：最该他看一眼的）
  const tab = MEM_TABS.find((t) => t[0] === memState.tab) || MEM_TABS[0];
  const inTab = active.filter((m) => tabOf(m) === tab[0]);
  const guessed = inTab.filter((m) => m.source === "agent_inferred" && !NOT_ABOUT_YOU.includes(m.kind)).length;
  $("#mem-sub").textContent = q ? "" : tab[3] + (guessed ? `。其中 ${guessed} 条是她猜的` : "");
  $("#mem-sub").hidden = !!q || !active.length;
  document.querySelector(".mem-overview").hidden = !memAll.length;
  // 列表
  const list = $("#memory-list");
  list.innerHTML = "";
  const items = oldest(q ? active.filter((m) => memMatches(m, q)) : inTab);
  if (!active.length && !old.length) {
    const e = el("div", "card empty-list mem-empty");
    e.append(el("b", "", "她还不记得你的事"),
      el("span", "", "聊天时说“记住……”，或在下方直接添加。"));
    list.append(e);
  } else if (!active.length) {
    list.append(el("div", "card empty-list", "现在没有生效的记忆。已更正与已否定的在下面。"));
  } else if (!items.length) {
    list.append(el("div", "card empty-list", `没有找到和“${q}”有关的记忆`));
  } else {
    const sec = el("section", "card mem-group");
    sec.dataset.kind = q ? "search" : tab[0];
    if (q) {
      const head = el("header", "mem-group-head");
      head.append(el("h3", "", `找到 ${items.length} 条`));
      sec.append(head);
    }
    const limit = Math.max(MEM_PAGE, memState.shown);
    if (items.length > limit) {
      const more = el("button", "mem-more", `更早（还有 ${items.length - limit} 条）`);
      more.type = "button";
      more.addEventListener("click", () => { memState.shown = limit + MEM_PAGE; renderMemoryPage(); });
      sec.append(more);
    }
    const box = el("div", "mem-rows");
    for (const m of items.slice(-limit)) box.append(renderMemory(m, byId, !!q));
    sec.append(box);
    list.append(sec);
  }
  // 改过的和否定的
  $("#mem-history").hidden = !old.length;
  $("#mem-history-count").textContent = old.length ? `${old.length} 条` : "";
  const oldBox = $("#memory-old");
  oldBox.innerHTML = "";
  for (const m of oldest(old.filter((m) => memMatches(m, q))).slice(-200)) oldBox.append(renderMemory(m, byId, true));
}
let memSearchTimer = null;
$("#mem-search").addEventListener("input", (e) => {
  clearTimeout(memSearchTimer);
  memSearchTimer = setTimeout(() => { memState.query = e.target.value; memState.shown = 0; renderMemoryPage(); }, 120);
});

const MEMORY_KINDS = { preference: "喜好习惯", fact: "关于你", event: "经历", plan: "计划", other: "其他", lesson: "学到的", episode: "聊过的事", self: "她自己", knowledge: "网上学会的" };
const NOT_ABOUT_YOU = ["lesson", "episode", "self", "knowledge"];            // 不是“关于你”的：不算“远黛猜的”
const SELF_RETIRED = ["做到了或不用了：", "她后来说："];        // 她自己收起来的“她自己”（selfhood.py）
const MEMORY_VIA = { agent: "聊天时记下", auto: "自动整理", manual: "手动添加", evolve: "自己练习学到", outing: "自己上网学到" };

function renderKeeper(k) {
  if (!k) return;
  $("#memory-auto").checked = !!k.enabled;
  const s = $("#memory-auto-status");
  s.classList.toggle("neg", !!k.last_error);
  if (k.running) s.textContent = "正在整理…";
  else if (k.last_error) s.textContent = `上次整理没成功：${k.last_error}（会自动再试）`;
  else if (k.pending) s.textContent = k.enabled ? `还有 ${k.pending} 段聊天等远黛空闲时整理` : `有 ${k.pending} 段聊天没整理`;
  else if (k.last_run) s.textContent = "聊天都整理过了（" + fmtTime(k.last_run) + "）";
  else s.textContent = "";
  if (k.merge_error && !k.running) s.textContent += `${s.textContent ? " · " : ""}上次合并没成功：${k.merge_error}`;
}

async function organizeMemories(includeOld, btn) {
  btn.disabled = true;
  const s = $("#memory-auto-status");
  s.classList.remove("neg"); s.textContent = "正在整理…";
  try {
    const r = await api("/api/memories/organize", { include_old: includeOld });
    if (!r.ok) toast("整理没成功：" + r.error, true);
    else {
      const learned = r.added.filter((a) => a.kind === "lesson").length;
      toast(r.added.length || r.corrected.length
        ? `记下 ${r.added.length - learned} 条，更正 ${r.corrected.length} 条` + (learned ? `，从你的纠正里学到 ${learned} 条做事方法` : "")
        : (r.turns ? "看过了，没有新的需要记住" : "没有需要整理的聊天"));
    }
  } catch (e) { toast(e.message, true); }
  btn.disabled = false;
  loadMemories();
}
$("#memory-organize").addEventListener("click", (e) => organizeMemories(false, e.currentTarget));
$("#memory-organize-old").addEventListener("click", (e) => organizeMemories(true, e.currentTarget));
$("#memory-merge").addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  const s = $("#memory-auto-status");
  s.classList.remove("neg"); s.textContent = "正在查找重复…";
  try {
    const r = await api("/api/memories/merge", {});
    if (!r.ok) toast("合并没成功：" + r.error, true);
    else toast(r.merged.length ? `合并了 ${r.merged.length} 组（旧的都留着，可以拆开）` : "看过了，没有需要合并的");
    renderKeeper(r.keeper);
  } catch (err) { toast(err.message, true); }
  btn.disabled = false;
  loadMemories();
});
// ----- 按意思找记忆（向量服务）
let meaningInfo = null;
function setMeaningResult(text, cls) { const r = $("#mn-result"); r.textContent = text; r.className = "test-result " + (cls || ""); }
function meaningStatusText(m) {
  if (!m.enabled) return [m.problem ? `现在只按关键词找：${m.problem}` : "现在只按关键词找", "warn"];
  if (m.error) return [`上次没成功，暂时只按关键词找：${m.error}`, "neg"];
  return [`已开启${m.cached ? `（已算好 ${m.cached} 条记忆）` : ""}`, "ok"];
}
function renderMeaning(keepSelection) {
  const m = meaningInfo;
  if (!m) return;
  const sel = $("#mn-provider");
  const current = keepSelection ? sel.value : m.provider;
  sel.innerHTML = "";
  for (const p of m.providers) { const o = document.createElement("option"); o.value = p.id; o.textContent = p.name; sel.append(o); }
  sel.value = current || m.provider;
  if (!keepSelection) { $("#mn-url").value = m.base_url || ""; $("#mn-model").value = m.model || ""; }
  updateMeaningForm();
  if (!keepSelection) { const [t, c] = meaningStatusText(m); setMeaningResult(t, c); }
}
function updateMeaningForm() {
  const p = meaningInfo.providers.find((x) => x.id === $("#mn-provider").value) || meaningInfo.providers[0];
  $("#mn-custom").hidden = p.id !== "custom";
  const showKey = !!p.key_env && p.id !== "off";
  $("#mn-key-field").hidden = !showKey;
  $("#mn-key").value = "";
  const link = $("#mn-key-link");
  link.hidden = !p.key_url; if (p.key_url) link.href = p.key_url;
  const shared = { SILICONFLOW_API_KEY: "语音、聊天模型里填过硅基流动的 Key 也算", OPENAI_API_KEY: "聊天模型里填过 OpenAI 的 Key 也算" }[p.key_env] || "";
  $("#mn-key").placeholder = p.key_saved ? "已保存，不改就留空" : (p.needs_key ? "粘贴 Key" : "没有就留空");
  $("#mn-key-hint").textContent = p.key_saved ? `已保存 ${p.key_masked}（${shared || "不改就留空"}）` : (shared ? `还没有 Key。${shared}` : "");
}
async function loadMeaning() {
  try { meaningInfo = await api("/api/memory/meaning"); renderMeaning(false); }
  catch (e) { setMeaningResult("读取设置失败：" + e.message, "neg"); }
}
async function saveMeaning() {
  const r = await api("/api/memory/meaning", { provider: $("#mn-provider").value, base_url: $("#mn-url").value.trim(),
    model: $("#mn-model").value.trim(), api_key: $("#mn-key").value.trim() });
  meaningInfo = r.meaning; renderMeaning(false);
  return r.meaning;
}
$("#mn-provider").addEventListener("change", () => updateMeaningForm());
$("#mn-save").addEventListener("click", async () => {
  try {
    const m = await saveMeaning();
    if (m.enabled) setMeaningResult("已保存。可以点“测试”看看效果。", "ok");
    else setMeaningResult("已保存。" + (m.provider === "off" ? "现在只按关键词找。" : "还差一步：" + m.problem), "warn");
  } catch (e) { setMeaningResult(e.message, "neg"); }
});
$("#mn-test").addEventListener("click", async () => {
  const btn = $("#mn-test");
  btn.disabled = true; setMeaningResult("正在测试…", "");
  try {
    const m = await saveMeaning();
    if (!m.enabled) { setMeaningResult("还不能测试：" + m.problem, "warn"); return; }
    const r = await api("/api/memory/meaning/test", {});
    if (!r.ok) { setMeaningResult("测试没成功：" + r.error, "neg"); return; }
    const [a, b] = r.pairs;
    setMeaningResult(`可用（${r.ms} 毫秒）`, a.score > b.score ? "ok" : "warn");
    $("#mn-result").title = `“${r.query}”和“${a.text}”相近度 ${a.score}，和“${b.text}”只有 ${b.score}——意思相近的分数更高`;
  } catch (e) { setMeaningResult(e.message, "neg"); }
  finally { btn.disabled = false; }
});

$("#memory-auto").addEventListener("change", async (e) => {
  try { renderKeeper((await api("/api/memory/auto", { enabled: e.target.checked })).keeper); }
  catch (err) { toast(err.message, true); e.target.checked = !e.target.checked; }
});

function memWho(m) {
  if (m.kind === "lesson" && (m.tags || []).some((t) => t.startsWith("tool:"))) return "她做事时自己摸索的";
  if (m.kind === "self" && m.source === "agent_inferred") return "她自己说的";
  if (m.kind === "knowledge") return "她自己上网学的";
  return m.kind === "lesson" ? "她从你的纠正里学的" : m.kind === "episode" ? "聊天后整理" : m.source === "agent_inferred" ? "远黛猜的" : m.source === "system" ? "系统" : "你说的";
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

function renderMemory(m, byId = {}, showKind = false) {
  const state = memState_(m);
  const info = m.info || {};
  const card = el("div", "memory" + (state !== "active" ? " negated " + state : ""));
  card.dataset.id = m.id;
  const body = el("div", "m-body");
  body.append(el("div", "m-content", m.content));
  const meta = el("div", "m-meta");
  // 一行里只摆要紧的：是不是她猜的（不对就该否定）、什么时候记的、合并 / 更正过；“你说的 · 自动整理”这类来历点开再看
  const guess = m.source === "agent_inferred" && !NOT_ABOUT_YOU.includes(m.kind);
  if (guess) meta.append(el("span", "who guess", "她猜的"));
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
  body.addEventListener("click", (e) => { if (!e.target.closest("a, button") && !getSelection().toString()) card.classList.toggle("open"); });
  const more = body;
  const inner = el("div", "m-more-body m-more");
  if (m.evidence) inner.append(el("div", "m-evidence", toolNote ? `那次：${m.evidence}` : m.kind === "lesson" ? `你纠正她时说的：“${m.evidence}”`
    : m.kind === "episode" ? `那天你先说的是：“${m.evidence}”` : m.kind === "self" && m.source === "agent_inferred" ? `她说的：“${m.evidence}”`
    : `依据：“${m.evidence}”`));
  if ((info.parts || []).length) {
    inner.append(el("div", "m-sub", "由这几条合成："));
    const ul = el("ul", "m-parts");
    for (const id of info.parts) ul.append(el("li", "", (byId[id] && byId[id].content) || id));
    inner.append(ul);
  }
  if (info.into && byId[info.into]) inner.append(el("div", "m-sub", (state === "merged" ? "合并进了：" : "现在的说法：") + byId[info.into].content));
  if (m.replaces && byId[m.replaces]) inner.append(el("div", "m-sub", "以前记的是：" + byId[m.replaces].content));
  if (!inner.children.length) inner.append(el("div", "m-sub", "没有记下原话"));
  inner.append(el("div", "m-sub m-origin", [memWho(m), MEMORY_VIA[m.via] && m.kind !== "episode" ? MEMORY_VIA[m.via] : "",
    m.created_at ? fmtTime(m.created_at) : ""].filter(Boolean).join(" · ")));
  more.append(inner);
  card.append(body);

  const acts = el("div", "m-acts");
  const act = (label, title, fn) => {
    const b = el("button", "ghost small", label);
    b.type = "button"; b.title = title;
    b.addEventListener("click", async () => { try { if ((await fn()) !== false) loadMemories(); } catch (e) { toast(e.message, true); } });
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
  } else if (state === "corrected" && info.newer) {   // 12-05 以新的为准：同一条只留最新的说法，用回这条它就是最新的
    act("用回这个说法", "以这条为准，现在的说法留着、标成被替代", () => api(`/api/memories/${encodeURIComponent(m.id)}/restore`, {}));
  } else if (state === "denied" || state === "corrected") {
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
  if (acts.children.length) inner.append(acts);              // 否定 / 拆开 / 撤回 / 删除：点开这一行才出现
  return card;
}

$("#memory-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const content = $("#memory-content").value.trim();
  if (!content) return;
  try {
    await api("/api/memories", { content, tags: [], kind: $("#memory-kind").value });
    $("#memory-content").value = "";
    memState.tab = tabOf({ kind: $("#memory-kind").value }); memState.shown = 0;   // 记下的那一类直接给他看
    toast("记住了");
    loadMemories();
  } catch (err) { toast(err.message, true); }
});

// ================================================================ Skills / MCP
const SKILL_STATUS = { enabled: ["已启用", "ok"], disabled: ["已停用", ""], pending: ["已停用", ""] };
const skillOpen = new Set();        // 展开了“详情”的 Skill
const MCP_STATUS = { connected: ["已连接", "ok"], connecting: ["连接中", "warn"], error: ["连接失败", "neg"], disabled: ["已停用", ""],
  login: ["要登录", "warn"] };
// 网页登录（OAuth）的“去登录 ↗”：在浏览器里打开平台的授权页，他点“允许”后平台跳回远黛
function loginLink(url, name) {
  const a = el("a", "primary small login-link", `去登录${name ? " " + name : ""} ↗`);
  a.href = url; a.target = "_blank"; a.rel = "noopener";
  return a;
}

var mcpBase = null;          // 框里的配置是基于哪一版读到的（保存时带上，文件在别处改过就不覆盖）
var mcpDirty = false;        // 框里有没保存的修改
var extPoll = 0;
async function loadMcpConfig(force) {
  const c = await api("/api/mcp/config");
  if (force || !mcpDirty) { $("#mcp-config").value = c.text; mcpDirty = false; mcpBase = c.text; }
  $("#mcp-path").textContent = "保存在 " + c.path;
}
async function loadExtensions(withConfig) {
  try {
    renderExtensions(await api("/api/extensions"));
    if (withConfig) await loadMcpConfig(false);
  } catch (e) { toast(e.message, true); }
}
$("#mcp-config").addEventListener("input", () => { mcpDirty = true; });

function renderExtensions(info) {
  const sl = $("#skill-list");
  sl.innerHTML = "";
  $("#skill-count").textContent = info.skills.length ? `${info.skills.length} 个` : "";
  if (!info.skills.length) sl.append(el("div", "empty-list", "还没有。点下面的“自己装一个”。"));
  for (const s of info.skills) {
    const wrap = el("div", "skill-wrap" + (skillOpen.has(s.name) ? " open" : ""));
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
    btn.addEventListener("click", async () => {
      try { renderExtensions(await api(`/api/skills/${encodeURIComponent(s.name)}`, { enabled: !on })); }
      catch (e) { toast(e.message, true); }
    });
    const more = el("button", "ghost small skill-more", skillOpen.has(s.name) ? "收起" : "详情");
    more.addEventListener("click", () => {
      if (skillOpen.has(s.name)) skillOpen.delete(s.name); else skillOpen.add(s.name);
      loadExtensions(false);
    });
    btns.append(btn, more);
    if (open && s.installed_from) {
      const up = el("button", "ghost small", "更新");
      up.title = "从 " + s.installed_from + " 下载最新版（旧版本保留在历史里）";
      up.addEventListener("click", () => skillAction(`/api/skills/${encodeURIComponent(s.name)}/update`, {}, up, "检查更新"));
      btns.append(up);
    }
    if (open && !s.read_only) {
      const del = el("button", "ghost small danger", "删除");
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
  for (const r of info.skill_removed || []) {
    const row = el("div", "skill-fact skill-removed");
    row.append(el("span", "hint", `已删除：${r.name}（${r.at}${r.version ? "，版本 " + r.version : ""}）` +
      (r.note ? `——远黛替你拿掉的：${r.note}` : "")));
    const b = el("button", "ghost small", "恢复");
    b.addEventListener("click", () => skillAction(`/api/skills/${encodeURIComponent(r.name)}/restore`, { id: r.id }, b, "已恢复"));
    row.append(b);
    sl.append(row);
  }
  for (const e of info.skill_errors || []) sl.append(el("div", "hint err", `无法读取 ${e.path}：${e.error}`));

  const ml = $("#mcp-list");
  ml.innerHTML = "";
  if (info.mcp.config_error) ml.append(el("div", "hint err", "配置有问题：" + info.mcp.config_error));
  if (!info.mcp.servers.length && !info.mcp.config_error) ml.append(el("div", "empty-list", "暂无。可在“扩展”中添加，或直接让她接入。"));
  if (info.mcp.config_error) $("#mcp-own").open = true;      // 配置写坏了：把框打开给他看
  for (const s of info.mcp.servers) {
    const card = el("div", "memory");
    const body = el("div", "m-body");
    body.append(el("div", "m-content", s.name));
    const meta = el("div", "m-meta");
    const [label, cls] = MCP_STATUS[s.status] || [s.status, ""];
    const tip = el("span", "badge " + cls, label + (s.status === "connected" ? ` · ${s.tools.length} 个功能` : ""));
    if (s.tools.length) tip.title = s.tools.map((t) => t.name).join("、");      // 具体有哪些功能：指上去看，平时不占地方
    meta.append(tip);
    body.append(meta);
    if (s.error) body.append(el("div", "hint err", s.error));
    if (s.login_url) {
      body.append(el("div", "hint", "需要在网页上登录授权。"));
      body.append(loginLink(s.login_url, s.name));
    }
    card.append(body);
    if (s.oauth && s.status === "connected") {
      const out = el("button", "ghost small", "退出登录");
      out.type = "button";
      out.addEventListener("click", async () => {
        if (!confirm(`退出 ${s.name} 的登录？之后要用得重新登录。`)) return;
        try { const r = await api(`/api/mcp/oauth/${encodeURIComponent(s.name)}/logout`, {}); renderExtensions(r); toast(r.message); }
        catch (e) { toast(e.message, true); }
      });
      card.append(out);
    }
    ml.append(card);
  }
  // 连接中的勤一点看；断开的远黛会自己重连，隔一会儿看一眼（只在这一页开着时）
  clearTimeout(extPoll);
  const wait = info.mcp.servers.some((s) => s.status === "connecting" || s.status === "login") ? 2000
    : info.mcp.servers.some((s) => s.status === "error") ? 8000 : 0;
  // “加本事”和“Skills / MCP”分成两页了：哪一页开着都要接着看（刚在“加本事”里加的服务正在连）
  if (wait) extPoll = setTimeout(() => { if (ml.offsetParent || $("#catalog-list").offsetParent) { loadExtensions(false); loadCatalog(); } }, wait);
}

$("#refresh-ext").addEventListener("click", () => loadExtensions(false));

// ---------- 给她加本事（精选的 Skills / MCP）----------
const CAT_STATE = { connected: ["已连上", "ok"], connecting: ["连接中…", "warn"], error: ["没连上", "neg"], disabled: ["已停用", ""],
  login: ["要登录", "warn"],
  on: ["已加上", "ok"], off: ["已停用", ""] };
function renderCatalog(c) {
  const list = $("#catalog-list");
  list.innerHTML = "";
  const rt = $("#catalog-runtime");
  const missing = Object.entries(c.runtimes).filter(([, v]) => !v.path).map(([k, v]) => [k, v.name]);
  rt.hidden = !missing.length;
  rt.innerHTML = "";
  if (missing.length) {
    rt.append(el("span", "", `有几项需要先准备运行环境（${missing.map((m) => m[1]).join("、")}）。点一下会装进远黛自己的环境里，不改系统设置，大约要下载 30–60 MB。`));
    for (const [k, name] of missing) {
      const b = el("button", "ghost small go", "准备 " + name);
      b.type = "button";
      b.addEventListener("click", () => catalogCall(`/api/ext/runtime/${k}`, b, "正在下载安装…"));
      rt.append(b);
    }
  }
  for (const it of c.items) {
    // 一行一项：类型、名字、一句话说明、加上 / 拿掉；点这一行展开细节（试试怎么说、注意、Token、来源）
    const card = el("div", "cat-item" + (it.added ? " added" : "") + (it.advanced ? " advanced" : ""));
    card.dataset.id = it.id;
    const top = el("div", "cat-top");
    top.append(el("span", "cat-type " + it.type, it.type === "skill" ? "Skill" : "MCP"), el("b", "", it.name));
    if (it.advanced) top.append(el("span", "badge warn", "进阶"));
    const st = it.added ? CAT_STATE[it.state] : null;
    if (st) top.append(el("span", "badge " + st[1], st[0] + (it.state === "connected" && it.tools ? ` · ${it.tools} 个功能` : "")));
    const blockedNow = it.blocked && (!it.added || it.type === "skill");
    if (blockedNow) { const b = el("span", "badge warn", "还差一步"); b.title = it.blocked; top.append(b); }
    top.append(el("span", "cat-gives", it.gives));
    top.title = "点开看细节";
    const more = el("div", "cat-more");
    more.append(el("p", "cat-try", `试试对她说：“${it.try}”`));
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
      secretInput.placeholder = it.secret.saved ? `已保存${it.secret.label}；要换就粘贴新的` : `粘贴${it.secret.label}`;
      const link = el("a", "ghost small", `去拿 ${it.secret.label} ↗`);
      link.href = it.secret.url; link.target = "_blank"; link.rel = "noopener";
      row.append(secretInput, link);
      // 已经加上的：不管 Token 在不在都要有“保存”（12-03 他：Token 丢了时框在、没有保存按钮，贴了新的没用，一直重连）
      let save = null;
      if (it.added) {
        save = el("button", "primary small", "保存");
        save.type = "button";
        save.addEventListener("click", () => {
          if (!secretInput.value.trim()) { secretInput.focus(); hintToast(`先粘贴${it.secret.label}`); return; }
          catalogCall(`/api/ext/catalog/${it.id}/add`, save, "正在核对…", { secret: secretInput.value });
        });
        row.append(save);
      }
      secretInput.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); (save || btnRef.el)?.click(); } });
      if (fresh) box.append(el("p", "cat-steps", it.secret.steps), row);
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
    if (it.conflict) more.append(el("p", "hint err", "mcp.json 里已经有一个同名的服务（不是这里加的：你或她自己写的），这一项没有覆盖它"));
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
    const setOpen = (on) => { card.classList.toggle("open", on); if (on) catOpen.add(it.id); else catOpen.delete(it.id); };
    if (catOpen.has(it.id) || (it.added && it.error) || it.conflict) card.classList.add("open");
    top.addEventListener("click", () => setOpen(!card.classList.contains("open")));
    const foot = el("div", "cat-foot");
    const btn = el("button", it.added ? "ghost small" : "primary small", it.added ? "拿掉" : "加上");
    btn.type = "button";
    if (!it.added) btnRef.el = btn;
    btn.disabled = !it.added && it.type === "mcp" && !!it.blocked;
    btn.addEventListener("click", () => {
      if (!it.added && it.advanced && !confirm(`${it.name}：${it.warn}\n\n确定加上吗？`)) return;
      if (!it.added && it.secret && !it.secret.saved && !secretInput.value.trim()) {
        setOpen(true);
        secretInput.focus();
        hintToast(`先粘贴${it.secret.label}（展开的地方有怎么拿的步骤）`);
        return;
      }
      if (it.added && it.secret && !confirm(`移除 ${it.name} 及其 ${it.secret.label}？`)) return;
      const busy = it.added ? "正在拿掉…" : it.secret ? "正在核对、连接…" : it.type === "mcp" ? "正在连接…（第一次要下载）" : "正在下载…";
      catalogCall(`/api/ext/catalog/${it.id}/${it.added ? "remove" : "add"}`, btn, busy,
        !it.added && secretInput ? { secret: secretInput.value } : {});
    });
    foot.append(btn);
    card.append(top, foot, more);
    list.append(card);
  }
}
const catOpen = new Set();   // 展开着的推荐项（重新列出来时保持展开）
// ---------- 她请你接入的平台（platforms.py）：对话框下面的卡片 + 设置里的列表 ----------
function hostOf(url) { try { return new URL(url).host; } catch (_) { return url; } }
function renderPlatforms(p) {
  const box = $("#platform-asks");
  box.innerHTML = "";
  for (const a of p.asks) {
    const card = el("div", "platform-ask");
    card.dataset.id = a.id;
    const top = el("div", "pa-top");
    top.append(el("b", "", `她想${a.update ? "重新" : ""}接入 ${a.title}`));
    if (a.source) {
      const src = el("a", "pa-src", "她参考的说明 ↗");
      src.href = a.source; src.target = "_blank"; src.rel = "noopener";
      top.append(src);
    }
    card.append(top);
    if (a.gives) card.append(el("p", "pa-gives", a.gives));
    card.append(el("p", "pa-what", a.url ? `会连到：${hostOf(a.url)}` : `会在你电脑上运行：${a.command}`));
    if (a.reasons && a.reasons.length) card.append(el("p", "pa-why", `要你确认，因为：${a.reasons.join("；")}`));
    if (a.trust && a.trust.length) card.append(el("p", "pa-trust", `她查到的：${a.trust.join(" · ")}`));
    if (a.changes) card.append(el("p", "pa-trust", `这个版本改了什么（她看过的）：${a.changes}`));
    if (a.oauth) card.append(el("p", "pa-gives", `不用贴 Token：同意后点“去登录”，在 ${a.title} 的网页上登录并点“允许”就行。`));
    const inputs = {};
    for (const s of a.secrets) {
      const row = el("div", "pa-secret");
      const head = el("div", "pa-secret-head");
      head.append(el("span", "", s.label));
      if (s.url) {
        const go = el("a", "ghost small", `去拿 ${s.label} ↗`);
        go.href = s.url; go.target = "_blank"; go.rel = "noopener";
        head.append(go);
      }
      row.append(head);
      if (s.steps) row.append(el("p", "cat-steps", s.steps));
      const inp = el("input");
      inp.type = "password"; inp.autocomplete = "off"; inp.spellcheck = false;
      inp.placeholder = s.saved ? `已保存；要换就粘贴新的` : `把 ${s.label} 粘贴到这里（只存在这台电脑上，她看不到）`;
      inputs[s.env] = inp;
      row.append(inp);
      card.append(row);
    }
    const foot = el("div", "pa-foot");
    const no = el("button", "ghost small", "不要");
    no.type = "button";
    no.addEventListener("click", () => platformCall(`/api/platforms/${a.id}/reject`, {}, no, "…"));
    const yes = el("button", "primary small", a.oauth ? "同意，去登录" : "同意并接入");
    yes.type = "button";
    yes.addEventListener("click", () => {
      const missing = a.secrets.find((s) => !s.saved && !inputs[s.env].value.trim());
      if (missing) { inputs[missing.env].focus(); return hintToast(`先粘贴 ${missing.label}`); }
      const secrets = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value.trim()]).filter(([, v]) => v));
      platformCall(`/api/platforms/${a.id}/approve`, { secrets }, yes, a.oauth ? "正在准备登录…" : "正在接入…", a.title);
    });
    foot.append(no, yes);
    card.append(foot);
    box.append(card);
  }
  // 她自己装好的：告诉你一声（知道了 / 拿掉）
  for (const n of p.notices || []) {
    const card = el("div", "platform-ask done");
    card.dataset.id = n.id;
    card.append(el("b", "", `她自己装了 ${n.title}`));
    if (n.gives) card.append(el("p", "pa-gives", `为什么：${n.gives}`));
    card.append(el("p", "pa-what", n.url ? `远程服务：${hostOf(n.url)}（没在你电脑上装东西；她发给它的内容它能看到）`
      : `${n.package} ${n.version} 版，装在她自己的文件夹里，不会自己升级`));
    if (n.trust && n.trust.length) card.append(el("p", "pa-trust", `她查过来源：${n.trust.join(" · ")}`));
    const foot = el("div", "pa-foot");
    const rm = el("button", "ghost small", "拿掉");
    rm.type = "button";
    rm.addEventListener("click", () => platformCall(`/api/platforms/owned/${encodeURIComponent(n.name)}/remove`, {}, rm, "正在拿掉…"));
    const ok = el("button", "primary small", "知道了");
    ok.type = "button";
    ok.addEventListener("click", () => platformCall(`/api/platforms/${n.id}/seen`, {}, ok, "…"));
    foot.append(rm, ok);
    card.append(foot);
    box.append(card);
  }
  box.hidden = !box.children.length;
  const list = $("#platform-owned");
  if (!list) return;
  list.innerHTML = "";
  if (!p.owned.length) list.append(el("p", "hint", "还没有。"));
  for (const o of p.owned) {
    const row = el("div", "memory");
    const body = el("div", "m-body");
    body.append(el("div", "m-content", `${o.title}（${o.name}）`));
    const [label, cls] = MCP_STATUS[o.status] || ["不在配置里", ""];
    const meta = el("div", "m-meta");
    meta.append(el("span", "badge " + cls, label));
    if (o.status === "connected") meta.append(el("span", "", `${o.tools} 个工具`));
    meta.append(el("span", "", o.auto ? "她自己装的" : "你同意接的"));
    if (o.package) meta.append(el("span", "", `${o.package} ${o.version}`));
    meta.append(el("span", "", o.used ? `用过 ${o.used} 次` : "还没用过"));
    body.append(meta);
    if (o.gives) body.append(el("div", "hint", `为什么：${o.gives}`));
    if (o.trust && o.trust.length) body.append(el("div", "hint", `来源：${o.trust.join(" · ")}`));
    if (o.error) body.append(el("div", "hint err", o.error));
    if (o.login_url) body.append(loginLink(o.login_url, o.title));
    row.append(body);
    const rm = el("button", "ghost small", "拿掉");
    rm.type = "button";
    rm.addEventListener("click", () => {
      if (!confirm(`移除 ${o.title} 及其 Token？`)) return;
      platformCall(`/api/platforms/owned/${encodeURIComponent(o.name)}/remove`, {}, rm, "正在拿掉…");
    });
    row.append(rm);
    list.append(row);
  }
}
// 同意之后：接好了 → “让她接着做”；要网页登录 → “去登录 ↗”，等他登录好了再变成“让她接着做”
function platformDone(title, r) {
  const box = $("#platform-asks");
  box.querySelector(`.platform-ask.done[data-name="${r.name}"]`)?.remove();
  const done = el("div", "platform-ask done");
  done.dataset.name = r.name;
  const msg = el("p", "", r.message);
  done.append(msg);
  const foot = el("div", "pa-foot");
  const close = () => { clearInterval(done.poll); done.remove(); box.hidden = !box.children.length; };
  const x = el("button", "ghost small", "知道了");
  x.type = "button";
  x.addEventListener("click", close);
  const go = el("button", "primary small", "让她接着做");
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
      if (o.login_url && o.login_url !== link.href) link.href = o.login_url;      // 过期重给的新链接
      if (o.status === "connected") {
        clearInterval(done.poll);
        msg.textContent = `${title} 登录好了，连上了（${o.tools} 个功能）`;
        link.replaceWith(go);
        toast(msg.textContent);
        loadExtensions(false);
      } else if (o.status === "error") {
        msg.textContent = o.error;
        msg.className = "hint err";
      }
    }, 2000);
  } else {
    foot.append(go);
  }
  done.append(foot);
  box.append(done); box.hidden = false;
}
async function loadPlatforms() {
  try { renderPlatforms(await api("/api/platforms")); } catch (_) { /* 下次再说 */ }
}
async function platformCall(url, body, btn, busyText, title) {
  const label = btn.textContent;
  btn.disabled = true; btn.textContent = busyText;
  try {
    const r = await api(url, body);
    renderPlatforms(r);
    const out = $("#platform-result");
    if (out) { out.textContent = r.message || ""; out.className = "hint " + (r.ok ? "ok" : "err"); }
    toast(r.message || "好了", r.ok === false);
    if (title) platformDone(title, r);

    loadExtensions(false);
  } catch (e) {
    toast(e.message, true);
    btn.disabled = false; btn.textContent = label;
    const card = btn.closest(".platform-ask");
    if (card) {
      card.querySelector(".cat-error")?.remove();
      card.insertBefore(el("p", "hint err cat-error", e.message), card.querySelector(".pa-foot"));
    }
  }
}

async function loadCatalog() {
  try { renderCatalog(await api("/api/ext/catalog")); } catch (e) { $("#catalog-result").textContent = e.message; }
}
async function catalogCall(url, btn, busyText, body = {}) {
  const label = btn.textContent;
  btn.disabled = true; btn.textContent = busyText;
  const out = $("#catalog-result");
  out.className = "hint"; out.textContent = "";
  try {
    const r = await api(url, body);
    renderCatalog(r);
    out.textContent = r.message || "";
    out.className = "hint " + (r.ok ? "ok" : "err");
    toast(r.message || "好了", !r.ok);
    loadExtensions(false);
    loadMcpConfig(false).catch(() => {});
  } catch (e) {
    out.textContent = e.message; out.className = "hint err";
    toast(e.message, true);
    btn.disabled = false; btn.textContent = label;
    // 错误写在这一项上，一直留着（只弹一下提示，容易以为“加上又消失了”）
    const card = btn.closest(".cat-item");
    if (card) {
      card.querySelector(".cat-error")?.remove();
      card.insertBefore(el("p", "hint err cat-error", "没加上：" + e.message), card.querySelector(".cat-foot"));
    }
  }
}

async function skillAction(path, body, button, doneText) {
  if (button) button.disabled = true;
  try {
    const r = await api(path, body);
    renderExtensions(r);
    if (r.result) {
      const inst = r.result.installed || [];
      const words = { new: "新装", updated: "已更新", same: "已经是最新" };
      const lines = inst.map((i) => `${i.name}（${words[i.action] || i.action}）`);
      const skipped = (r.result.skipped || []).map((x) => `${x.path}：${x.reason}`);
      toast((lines.length ? lines.join("、") : "没有装上任何 Skill") + (skipped.length ? "；跳过 " + skipped.join("；") : ""), !lines.length);
    } else if (doneText) toast(doneText);
  } catch (e) { toast(e.message, true); }
  finally { if (button) button.disabled = false; }
}

$("#skill-install").addEventListener("click", async () => {
  const url = $("#skill-url").value.trim();
  if (!url) return hintToast("先粘贴 GitHub 上 Skill 的网页地址");
  const b = $("#skill-install");
  b.textContent = "下载中…";
  await skillAction("/api/skills-install", { url }, b);
  b.textContent = "安装";
});

let skillEvalTimer = null;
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
    panel.append(el("div", "skill-sub", "验收标准（用了这个 Skill 的任务，检查员会逐条核对）"));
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
      const b = el("button", "ghost small", "换回这一版");
      b.addEventListener("click", () => {
        if (!confirm("换回这一版？现在这份会先保存进历史，可以再换回来。")) return;
        skillAction(`/api/skills/${encodeURIComponent(name)}/restore`, { id: h.id }, b, "已换回");
      });
      row.append(b);
      panel.append(row);
    }
  }

  // 评估
  panel.append(el("div", "skill-sub", "评估这个 Skill"));
  if (!d.has_evals) {
    panel.append(el("div", "hint", "这个 Skill 没有评估用例（evals/evals.json）。有用例的 Skill 可以一键比较“用它”和“不用它”的结果。"));
    return;
  }
  if (d.evals.error) { panel.append(el("div", "hint err", "评估用例有问题：" + d.evals.error)); return; }
  panel.append(el("div", "hint", `${d.evals.count} 个用例。每个用例“装了这个 Skill（用不用由她自己判断，和平时一样）”和“没装”各做一遍（共 ${d.evals.count * 2} 次，都在临时文件夹里做，不碰你的文件），再由评分员逐条核对。会花模型额度；评估的是这个 Skill，不影响远黛的记忆和做法。`));
  const row = el("div", "ext-actions");
  const run = el("button", "primary small skill-eval-run", "一键评估");
  const stop = el("button", "ghost small", "停止");
  const status = el("span", "hint skill-eval-status", "");
  row.append(run, stop, status);
  panel.append(row);
  const out = el("div", "skill-eval-result");
  panel.append(out);
  if (d.eval_reports.length) showSkillReport(name, d.eval_reports[0].id, out);
  run.addEventListener("click", async () => {
    try { await api(`/api/skills/${encodeURIComponent(name)}/evals/run`, {}); } catch (e) { return toast(e.message, true); }
    pollSkillEval(name, status, out, run);
  });
  stop.addEventListener("click", () => api("/api/skill-evals/stop", {}).catch(() => {}));
  pollSkillEval(name, status, out, run, true);
}

async function pollSkillEval(name, statusEl, out, runBtn, once) {
  clearTimeout(skillEvalTimer);
  let st;
  try { st = await api("/api/skill-evals/status"); } catch (_) { return; }
  if (!document.body.contains(statusEl)) return;
  if (st.running) {
    runBtn.disabled = true;
    statusEl.textContent = st.skill === name ? `评估中 ${st.index}/${st.total}：${st.current || "准备中"}` : `正在评估 ${st.skill}，等它结束`;
    skillEvalTimer = setTimeout(() => pollSkillEval(name, statusEl, out, runBtn), 1500);
    return;
  }
  runBtn.disabled = false;
  if (st.skill !== name || once) return;
  if (st.error) { statusEl.textContent = "评估出错：" + st.error; return; }
  statusEl.textContent = st.aborted ? `评估停止了（${st.aborted}）` : "评估完成";
  if (st.report_id) showSkillReport(name, st.report_id, out);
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
    ["她自己用上了这个 Skill", `${s.with_skill.used_skill ?? "-"}/${s.with_skill.runs ?? "-"} 次`, "—"]];
  rows.forEach((cells, i) => {
    const tr = el("tr", "");
    cells.forEach((c) => tr.append(el(i ? "td" : "th", "", String(c))));
    t.append(tr);
  });
  out.append(t);
  for (const c of r.cases) {
    const det = el("details", "skill-case");
    const w = c.with_skill.grading, wo = c.without_skill.grading;
    det.append(el("summary", "", `用例 ${c.id}：装了 ${w.passed}/${w.total}${c.with_skill.skills_used.length ? "" : "（她没用它）"}，没装 ${wo.passed}/${wo.total}　${c.prompt.slice(0, 60)}`));
    for (const [side, run] of [["装了这个 Skill", c.with_skill], ["没装", c.without_skill]]) {
      const usedNote = run.with_skill ? (run.skills_used.length ? "，她用了它" : "，她没想到用它") : "";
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
  btn.disabled = true;
  const old = btn.textContent;
  btn.textContent = "连接中…首次需下载，约 1 分钟";
  try {
    renderExtensions(await api(path, body));
    toast(doneText);
    await loadMcpConfig(true);
    loadCatalog();
  } catch (e) {
    toast(e.message, true);
    if (path === "/api/mcp/config" && /别处改过/.test(e.message)) await loadMcpConfig(true).catch(() => {});
  } finally { btn.disabled = false; btn.textContent = old; }
}
// 配置框：改完点到别处就自动保存、连上（不用点“保存”；她在回答也行，没改的服务不会被打断）。格式不对先不存，框下面说哪里不对
async function mcpAutoSave() {
  const box = $("#mcp-config"), note = $("#mcp-path");
  const text = box.value;
  if (!mcpDirty || text.trim() === (mcpBase || "").trim()) return;
  if (text.trim()) {
    try { JSON.parse(text); } catch (e) { note.textContent = "格式还不对，先没保存：" + e.message; return; }
  }
  note.textContent = "已保存，连接中…首次需下载，约 1 分钟";
  try {
    renderExtensions(await api("/api/mcp/config", { text, base: mcpBase }));
    if (box.value === text) await loadMcpConfig(true); else mcpBase = text;   // 连接时他又改了：别冲掉
    toast("已保存并连接");
    loadCatalog();
  } catch (e) {
    toast(e.message, true);
    if (/别处改过/.test(e.message)) await loadMcpConfig(true).catch(() => {});
    else note.textContent = "没保存：" + e.message;
  }
}
$("#mcp-config").addEventListener("change", mcpAutoSave);
$("#mcp-reload").addEventListener("click", (e) => mcpAction("/api/mcp/reload", {}, e.currentTarget, "已重新连接"));

// ================================================================ 任务
const TASK_STATUS = {
  completed: "ok", running: "warn", failed: "neg", stopped: "", paused: "warn", interrupted: "warn",
  timed_out: "warn", partial: "warn",
};
const EVENT_LABELS = {
  "task.started": "开始", "task.resumed": "继续", "task.interrupted": "被中断", "task.completed": "完成", "task.dismissed": "你说不做了",
  "task.failed": "出错", "task.stopped": "停止", "task.paused": "暂停", "task.repair_requested": "要求修正",
  "model.responded": "模型回复", "model.failed": "模型出错", "tool.called": "调用工具", "tool.finished": "工具结果",
  "tool.unknown_outcome": "结果不明", "verification.finished": "完成检查",
  "plan.updated": "更新计划", "plan.unfinished": "提醒：计划没做完", "loop.hint": "自我提醒",
  "model.escalated": "换成复杂任务的模型", "model.fallback": "换了模型",
  "task.timed_out": "超时", "task.partial": "部分完成", "task.time_limit": "到了时间上限", "task.spinning": "原地打转，先停下", "task.resume_note": "继续前的进度说明",
  "tool.abandoned": "不再等这个工具", "model.abandoned": "不再等模型", "skill.loaded": "使用 Skill",
  "stepback.done": "退一步看", "stepback.failed": "退一步看没成", "task.stepback_stop": "该停下汇报了，先停下",
  "workbench.copy": "拿了副本", "workbench.check": "跑检查", "workbench.merged": "合并回项目",
  "workbench.merge_failed": "合并没成", "workbench.discarded": "扔掉副本", "workbench.unmerged": "提醒：副本没合并",
  "workbench.undone": "你撤回了改动",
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
  if (e.type === "tool.abandoned" || e.type === "model.abandoned") return `${d.name || ""} ${d.why === "stopped" ? "你点了停止" : "太久没有结果"}（${d.after_s} 秒）`;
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
  if (e.type === "skill.loaded") return `${d.name}${d.version ? " 版本 " + d.version : ""}（指纹 ${d.fingerprint}，她自己选的）`;
  return d.error || d.reason || (d.answer || "").slice(0, 160) || "";
}

// 一件事一行：说了什么（最多两行）、状态（做完的不写）、时间、动手几步；过程点“过程”再看
// 界面 F（曦光 v5）：每件事一颗星（在做的呼吸、等你的主色、做完的淡）+ 说了什么；列过计划的多一行
// “第几步 / 共几步 · 眼下这一步”和一条进度条（在做的呼吸、流光；停着的静止）
function renderTask(t) {
  const live = t.status === "running";
  const card = el("div", "memory task x-task" + (live ? " live" : t.resumable && t.status !== "dismissed" ? " waiting" : ""));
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
  if (t.status !== "completed") meta.append(el("span", "badge " + (TASK_STATUS[t.status] || ""), t.status_text));
  // 检查员的结论不挂在任务卡上（12-03）：过程记录里有“完成检查”那一条
  meta.append(el("span", "", taskTime(t.created)));
  const counts = [t.tool_calls ? `动手 ${t.tool_calls} 步` : "", t.runs > 1 ? `做了 ${t.runs} 次` : ""].filter(Boolean);
  if (counts.length) meta.append(el("span", "", counts.join(" · ")));
  const detail = el("details", "task-events");
  const sum = el("summary", "", "过程");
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
  body.append(events);
  detail.addEventListener("toggle", async () => {
    events.hidden = !detail.open;
    if (!detail.open || detail.dataset.loaded) return;
    detail.dataset.loaded = "1";
    try {
      const d = await api(`/api/tasks/${encodeURIComponent(t.task_id)}`);
      const ol = el("ol", "event-list");
      for (const e of d.events) {
        const li = el("li");
        li.append(el("b", "", EVENT_LABELS[e.type] || e.type), el("span", "", " " + eventText(e)));
        ol.append(li);
      }
      if (d.sequence_problems.length) ol.append(el("li", "err", "记录不完整：" + d.sequence_problems.join("；")));
      events.append(ol);
    } catch (e) { events.append(el("div", "hint err", e.message)); }
  });
  card.append(body);
  const acts = el("div", "task-acts");
  if (t.resumable && t.status !== "dismissed") {
    const b = el("button", "ghost small go", "继续");
    b.addEventListener("click", () => resumeTask(t.task_id, t.goal));
    const drop = el("button", "ghost small", "不做了");
    drop.title = "不做了（记录保留在“已完成”）";
    drop.addEventListener("click", () => dismissTask(`/api/tasks/${encodeURIComponent(t.task_id)}/dismiss`, drop));
    acts.append(b, drop);
  } else if (t.status === "running") {
    const b = el("button", "ghost small", "停下");
    b.addEventListener("click", async () => {
      b.disabled = true; b.textContent = "正在停…";
      try { await api("/api/stop", {}); } catch (e) { toast(e.message, true); }
      setTimeout(loadTasks, 1500);
    });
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
    if (c.status === "merged") parts.push(`${c.repo}：合并了 ${n} 个文件` + (c.check ? (c.check_ok ? `（${c.check} 过了）` : "") : "（没有能自动跑的检查）"));
    else if (c.status === "open") parts.push(`${c.repo}：在副本里改着，还没合并` + (c.check_ok === false ? `（${c.check} 没过）` : "") + (c.merge_error ? "（合并没成）" : ""));
    else if (c.status === "undone") parts.push(`${c.repo}：已撤回`);
    else if (c.status === "discarded") parts.push(`${c.repo}：副本扔掉了，项目没动`);
  }
  const saved = (w.saved || []).filter(x => !x.restored);
  if (saved.length) parts.push(`改了 ${saved.length} 个文件（改之前留了底）：` + saved.slice(0, 4).map(x => x.name + (x.new ? "（新建）" : "")).join("、") + (saved.length > 4 ? "…" : ""));
  else if ((w.saved || []).length) parts.push("改过的文件已经放回原样");
  box.append(el("span", "", parts.join("；") || "动过你的项目"));
  if (w.undoable && t.status !== "running") {
    const b = el("button", "ghost small", "撤回改动");
    b.title = "撤销这次修改，文件恢复原状";
    b.addEventListener("click", async () => {
      if (!confirm("撤回她这次对你项目的改动？")) return;
      b.disabled = true; b.textContent = "正在撤回…";
      try {
        const r = await api(`/api/tasks/${encodeURIComponent(t.task_id)}/workbench/undo`, {});
        toast(r.ok ? "撤回了" : "有的没撤回：" + r.problems.join("；"), !r.ok);
        t.workbench = r.workbench;
        box.replaceWith(benchLine(t));
      } catch (e) { toast(e.message, true); b.disabled = false; b.textContent = "撤回改动"; }
    });
    box.append(b);
  }
  return box;
}

async function dismissTask(url, btn) {
  btn.disabled = true;
  try {
    const r = await api(url, {});
    if (r.dismissed !== undefined) toast(`放下了 ${r.dismissed} 件（记录都在“已完成”里）`);
    await loadTasks(); loadTaskBadge();
  } catch (e) { toast(e.message, true); btn.disabled = false; }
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
function dayLabel(t) {
  const d = new Date(t * 1000), now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000;
  if (t >= start) return "今天";
  if (t >= start - 86400) return "昨天";
  if (t >= start - 6 * 86400) return "这周";
  return `${d.getFullYear()} 年 ${d.getMonth() + 1} 月`;
}
let taskReq = 0, taskDone = [], taskDoneTotal = 0, unfinishedOpen = false;
const UNFINISHED_PREVIEW = 3;
let taskData = null;
// 她在做的事：① 正在做 ② 等你决定（没做完、可以继续的）③ 赚钱（另一张卡）④ 做过的事（收起来，按日子分）
// 顺序和别处统一（ced15dc）：按时间从上往下，最新的在最下面；“更早的”按钮放在列表上头
function renderTaskGroups() {
  const r = taskData;
  const now = $("#task-now");
  now.innerHTML = "";
  const oldest = (xs) => [...xs].sort((a, b) => (a.created || 0) - (b.created || 0));
  if (r.running.length) {
    const sec = el("section", "card task-group running");
    const head = el("header", "mem-group-head");
    head.append(el("h3", "", "正在做"));
    sec.append(head);
    const box = el("div", "mem-rows");
    oldest(r.running).forEach((t) => box.append(renderTask(t)));
    sec.append(box);
    now.append(sec);
  }
  if (r.unfinished.length) {
    const sec = el("section", "card task-group attention");
    const head = el("header", "mem-group-head");
    head.append(el("h3", "", "等你决定"), el("span", "count", String(r.unfinished.length)), el("span", "hint", "未完成"));
    if (r.unfinished.length > 1) {
      const all = el("button", "ghost small", "全部不做了");
      all.type = "button";
      all.addEventListener("click", () => {
        if (confirm(`放下这 ${r.unfinished.length} 件未完成的任务？记录会保留。`)) dismissTask("/api/tasks/dismiss-unfinished", all);
      });
      head.append(all);
    }
    sec.append(head);
    const items = oldest(r.unfinished);
    const shown = unfinishedOpen ? items : items.slice(-UNFINISHED_PREVIEW);
    if (items.length > shown.length) {
      const more = el("button", "mem-more", `还有 ${items.length - shown.length} 件更早的`);
      more.type = "button";
      more.addEventListener("click", () => { unfinishedOpen = true; renderTaskGroups(); });
      sec.append(more);
    }
    const box = el("div", "mem-rows");
    shown.forEach((t) => box.append(renderTask(t)));
    sec.append(box);
    now.append(sec);
  }
  if (!r.running.length && !r.unfinished.length) {
    now.append(el("div", "card empty-list task-idle", taskDoneTotal
      ? "当前没有进行中的任务。" : "还没有任务。在对话里交给她的事会出现在这里。"));
  }
  // 做过的事：按日子分，早的在上
  const list = $("#task-list");
  list.innerHTML = "";
  $("#task-history").hidden = !taskDoneTotal;
  $("#task-history-count").textContent = taskDoneTotal ? `${taskDoneTotal} 件` : "";
  let day = "";
  for (const t of oldest(taskDone)) {
    const k = dayLabel(t.created || 0);
    if (k !== day) { list.append(el("div", "task-day", k)); day = k; }
    list.append(renderTask(t));
  }
  const more = $("#tasks-more");
  more.hidden = taskDone.length >= taskDoneTotal;
  more.textContent = `更早（还有 ${taskDoneTotal - taskDone.length} 件）`;
}
async function loadTasks(append = false) {
  const my = ++taskReq;
  let r;
  try { r = await api(`/api/tasks/overview?offset=${append ? taskDone.length : 0}&limit=20&work=1`); } catch (e) { return toast(e.message, true); }
  if (my !== taskReq) return;
  taskData = r;
  taskDone = append ? taskDone.concat(r.done) : r.done;
  taskDoneTotal = r.done_total;
  renderTaskGroups();
}
$("#tasks-more").addEventListener("click", () => loadTasks(true));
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
// 赚钱：每个项目一行，只摆他要知道的——在做什么、在等他什么（要他动手的标出来）、快到的截止、进账。
// 12-06 减法：模型费、净赚不再摆（按价目表估的，不准；他说不准的花费没有价值，要看去服务商后台）；
// 路子编号、预算、每个项目他花的分钟、“下次”这些他用不上的收进鼠标提示。停了 / 做完的收起来。
async function loadMoney() {
  let r;
  try { r = await api("/api/ventures/board"); } catch (_) { return; }
  const rows = r.rows || [];
  $("#money-board").hidden = !rows.length;
  if (!rows.length) return;
  const T = r.totals;
  $("#money-month").textContent = `${r.month} 这个月`;
  $("#money-sums").innerHTML = [
    ["收入", moneyYuan(T.income), T.income > 0 ? "ok" : ""],
    T.expense ? ["其他花费", moneyYuan(T.expense), ""] : null,
    ["你花的时间", `${Math.round(T.his_minutes)} 分钟`, ""],
  ].filter(Boolean).map(([k, v, c]) => `<div class="money-sum ${c}"><small>${k}</small><b>${escapeHtml(v)}</b></div>`).join("");
  const row = (x) => {
    const now = r.running_id === x.id;
    const st = now ? "正在做" : x.status_text;
    const cls = now || x.status === "running" ? "ok" : x.status === "waiting" ? "warn" : x.status === "stopped" ? "neg" : "";
    const lines = [];
    if (x.waiting.length) lines.push(`<div class="money-wait">在等你：${x.waiting.map((n) => escapeHtml(n.what)).join("；")}</div>`);
    if (x.doing) lines.push(`<div class="money-doing">${escapeHtml(x.doing.summary)}</div>`);
    else if (x.why) lines.push(`<div class="money-doing">${escapeHtml(x.why)}</div>`);
    if (x.deadline && x.deadline - Date.now() / 1000 < 3 * 86400) lines.push(`<small class="money-wait">截止：${escapeHtml(x.deadline_what || "")} ${moneyWhen(x.deadline)}（${moneyLeft(x.deadline)}）</small>`);
    x.incomes.forEach((i) => lines.push(`<small class="money-in">+${escapeHtml(String(i.amount))} ${escapeHtml(i.currency || "")} ${escapeHtml(i.what || "")}${i.evidence ? ` · 证据：${escapeHtml(i.evidence)}` : ""}</small>`));
    const stop = x.stop_days && !x.income_total && !["stopped", "done"].includes(x.status) && x.work_days >= x.stop_days * 0.6
      ? `<span class="money-warn" title="只计她实际工作的天数，到期无收入自动停止">接近止损：${x.work_days} / ${x.stop_days} 天</span>` : "";
    const meta = [`<span>第 ${x.day} 天</span>`, x.income_total ? `<span>收入 ${moneyYuan(x.income_total)}</span>` : "", stop,
      x.doing ? `<span>${moneyAgo(x.doing.t)}</span>` : ""].filter(Boolean).join("");
    const tip = [x.route, x.doing && x.doing.next ? "下一步：" + x.doing.next : "", x.next_at && !now ? "下次：" + moneyIn(x.next_at) : "",
      `你在这个项目上花了 ${Math.round(x.his_minutes_month)} 分钟`].filter(Boolean).join("\n");
    return `<div class="money-row${x.waiting.length ? " waiting" : ""}" data-id="${escapeHtml(x.id)}" title="${escapeHtml(tip)}">
      <div class="money-title"><b>${escapeHtml(x.title)}</b><span class="badge ${cls}">${escapeHtml(st)}</span><span class="money-meta">${meta}</span></div>${lines.join("")}</div>`;
  };
  const live = rows.filter((x) => !["stopped", "done"].includes(x.status));
  const ended = rows.filter((x) => ["stopped", "done"].includes(x.status));
  $("#money-rows").innerHTML = live.map(row).join("")
    + (ended.length ? `<details class="money-ended"><summary>停了 / 做完的 ${ended.length} 个</summary>${ended.map(row).join("")}</details>` : "");
}

// ---------- 能力评估 ----------
let evalTimer = null;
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
  if (!st || (!running && !st.report_id && !st.error && !st.aborted)) { $("#eval-progress").textContent = ""; return; }
  const done = (st.results || []).length;
  const passed = (st.results || []).filter((r) => r.passed).length;
  const modelErrors = (st.results || []).filter((r) => r.model_error).length;
  if (running) {
    const label = st.suite === "memory" ? (st.crowd ? "记忆大考：" : st.auto ? "记忆考试（新版本自己考，你一说话就停）：" : "记忆考试：") : st.suite === "own" ? "她自己的题：" : st.suite === "talk" ? "说话违和检查：" : st.suite === "browser" ? "浏览器真用：" : st.planning === false ? "（关掉计划对比）" : "";
    const noSelf = st.self_check === false ? "（关掉回答前自查）" : "";
    $("#eval-progress").textContent = label + noSelf + (st.current === "检查模型连接" ? "正在检查模型连接…"
      : (st.current || "").startsWith("整理聊天") ? `先把聊天交给她整理：${st.current.replace(/^整理聊天/, "")}`
      : (st.current || "").startsWith("混进") ? `${st.current}…`
      : `正在进行 ${Math.min(done + 1, st.total)}/${st.total}：${st.current || ""}`);
  } else if (st.error) {
    $("#eval-progress").textContent = "评估出错：" + st.error;
  } else {
    let t = (st.suite === "memory" ? (st.crowd ? "记忆大考" : "记忆考试") : st.suite === "own" ? "她自己的题" : st.suite === "talk" ? "说话违和检查" : "") + (done ? `完成：通过 ${passed}/${done - modelErrors}` : "没有完成任何任务");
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
}

// 她改的程序（self_repair.py）：要他点头的（测试过了、等“同意”）摆在上面；正在修 / 排队的一行说明；
// 以前的（换上了 / 不要了 / 撤回了）收进“以前的”。测试结果说人话（“全部测试都过了”），原文放鼠标提示
function repairTests(t) {
  if (!t) return "";
  const line = t.split("\n")[0];
  return /\bpassed\b/.test(line) && !/\b(failed|error)/.test(line) ? "全部测试都过了" : line;
}
async function loadRepairs() {
  let r;
  try { r = await api("/api/self_repair"); } catch (_) { $("#repair-card").hidden = true; return; }
  const items = r.items || [];
  const waiting = items.filter((x) => x.status === "proposed");
  const queued = items.filter((x) => ["queued", "working"].includes(x.status));
  const old = items.filter((x) => !["proposed", "queued", "working"].includes(x.status));
  // 什么都没有、也没在修：整张卡不摆（12-04 只摆有内容的东西）
  $("#repair-card").hidden = !items.length && !r.running && !r.unavailable;
  $("#repair-count").hidden = !waiting.length;
  $("#repair-count").textContent = waiting.length ? `${waiting.length} 个等你同意` : "";
  $("#repair-hint").hidden = !waiting.length;
  $("#repair-state").textContent = r.unavailable ? "现在修不了：" + r.unavailable
    : r.running ? "正在修：" + (r.progress || "…")
    : queued.length ? `还有 ${queued.length} 个毛病记着，她空闲时修` : (!waiting.length ? "没有等你同意的改动。" : "");
  const row = (x) => {
    const gone = ["discarded", "undone", "failed"].includes(x.status);
    const card = el("div", "memory" + (gone ? " negated" : ""));
    const body = el("div", "m-body");
    body.append(el("div", "m-content", x.problem));
    if (x.answer) body.append(el("div", "hint", x.answer));
    if (x.error && x.status !== "proposed") body.append(el("div", "hint", (x.status === "queued" ? "上次没修完：" : "") + x.error));
    const meta = el("div", "m-meta");
    meta.append(el("span", "", memDate(x.t)), el("span", "", x.source === "him" ? "你说的" : "她自己发现的"));
    if (x.status !== "proposed") meta.append(el("span", "badge " + (["applied", "merged"].includes(x.status) ? "ok" : gone ? "neg" : ""), x.status_text));
    if (x.files && x.files.length) meta.append(el("span", "", `改了 ${x.files.length} 个文件`));
    if (x.tests) { const t = el("span", "", repairTests(x.tests)); t.title = x.tests.split("\n")[0]; meta.append(t); }
    body.append(meta);
    const diff = el("pre", "repair-diff");
    diff.hidden = true;
    body.append(diff);
    card.append(body);
    const acts = el("div", "task-acts");
    const act = (label, cls, path, ok) => {
      const b = el("button", cls, label);
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const res = await api(path, { id: x.id });
          toast(ok);
          if (res.restart) { staleDismissed = false; checkStale(); }      // 程序文件变了：顶上会出“立即重启”
        } catch (e) { toast(e.message, true); }
        await loadRepairs();
      });
      acts.append(b);
    };
    if (x.files && x.files.length) {
      const see = el("button", "ghost small", "看改动");
      see.addEventListener("click", async () => {
        if (!diff.hidden) { diff.hidden = true; return; }
        try { diff.textContent = (await api("/api/self_repair/" + x.id)).patch || "（没有）"; diff.hidden = false; }
        catch (e) { toast(e.message, true); }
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
}

// 每日体检（checkup.py）：有问题的排前面；每项一句话说明查的是什么（点开看）
function renderHealth(r) {
  const list = $("#health-list");
  if (!list || !r || !r.items) return;
  $("#health-overall").textContent = r.label + (r.counts && (r.counts.bad || r.counts.warn)
    ? `：${r.counts.bad ? r.counts.bad + " 项出问题" : ""}${r.counts.bad && r.counts.warn ? "，" : ""}${r.counts.warn ? r.counts.warn + " 项要注意" : ""}` : "");
  $("#health-overall").className = "health-" + r.overall;
  $("#health-when").textContent = `${fmtTime(r.at)} 查的，最近一天 ${r.tasks} 件事`;
  list.innerHTML = "";
  const order = { bad: 0, warn: 1, ok: 2, idle: 3 };
  for (const it of [...r.items].sort((x, y) => order[x.status] - order[y.status])) {
    const row = el("details", "health-row health-" + it.status);
    const sum = el("summary");
    sum.append(el("span", "health-dot"), el("span", "health-title", it.title), el("span", "health-value", it.value),
      el("span", "badge" + (it.status === "bad" ? " err" : it.status === "warn" ? " warn" : ""), it.label));
    row.append(sum);
    if (it.detail) row.append(el("div", "hint", it.detail));
    row.append(el("div", "hint", "查什么：" + it.why));
    list.append(row);
  }
}
async function loadHealth() {
  try { renderHealth(await api("/api/checkup")); } catch (e) { /* 体检拿不到不影响这页别的 */ }
}
$("#health-run").addEventListener("click", async () => {
  $("#health-run").disabled = true;
  try { renderHealth(await api("/api/checkup/run", {})); toast("查完了"); }
  catch (e) { toast(e.message, true); } finally { $("#health-run").disabled = false; }
});

async function loadEvals() {
  loadRepairs();
  loadHealth();
  let r;
  try { r = await api("/api/evals"); } catch (e) { return toast(e.message, true); }
  $("#eval-count").textContent = r.suite.count ? `（${r.suite.count} 个任务）` : "";
  if (r.status && r.status.running) $("#dev-evals").open = true;      // 正在跑：打开给他看进度
  renderEvolve(r.evolve);
  if (r.suite.error) $("#eval-progress").textContent = r.suite.error;
  else renderEvalStatus(r.status);
  const hist = $("#eval-history");
  hist.innerHTML = "";
  $("#eval-history-box").hidden = !r.reports.length;
  for (const rep of r.reports) {
    const s = rep.summary || {};
    const row = el("div", "memory");
    const body = el("div", "m-body");
    body.append(el("div", "m-content", (rep.suite === "memory" ? (rep.crowd ? "记忆大考 · " : rep.auto ? "记忆考试（自己考的）· " : "记忆考试 · ") : rep.suite === "own" ? "她自己的题 · " : rep.suite === "talk" ? "说话违和检查 · " : rep.suite === "browser" ? "浏览器真用 · " : "")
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
  clearTimeout(evalTimer);
  if (r.status && r.status.running) evalTimer = setTimeout(loadEvals, 1500);
}

$("#eval-run").addEventListener("click", async () => {
  $("#eval-run").disabled = true;
  try {
    if (!state.configured) { hintToast("先选一个模型吧"); return showView("settings"); }
    await api("/api/evals/run", { planning: !$("#eval-noplan").checked });
    await loadEvals();
  } catch (e) { toast(e.message, true); } finally { $("#eval-run").disabled = false; }
});
// 她平时做得怎么样（evolve.py）：真实成绩 + 她自己出的题
function renderEvolve(ev) {
  if (!ev) return;
  const w = ev.week, score = $("#evolve-score");
  score.innerHTML = "";
  // 一句话结果；细的（没做完几件、出错几件、复盘）收成一行小字
  if (!w || !w.valid) {
    score.append(el("div", "hint", "最近 7 天暂无记录。"));
  } else {
    const c = w.counts;
    const big = el("div", "evolve-big");
    big.append(el("b", "", `${Math.round((w.rate || 0) * 100)}%`),
      el("span", "", `最近 7 天帮你做了 ${w.valid} 件事，做好 ${c.ok} 件`));
    score.append(big);
    const m = ev.month;
    const bits = [c.corrected ? `你指出没做好 ${c.corrected} 件` : "", c.unfinished ? `没做完 ${c.unfinished} 件` : "",
      w.doubt ? `检查员说没对上 ${w.doubt} 件（她会自己修；不算没做完）` : "",
      c.failed ? `出错 ${c.failed} 件` : "", c.stopped ? `被你停下 ${c.stopped} 件` : "",
      w.ai_tells ? `${w.ai_tells} 次说得像客服，她会自己改` : "",
      m && m.valid > w.valid ? `30 天：做好 ${Math.round((m.rate || 0) * 100)}%` : ""].filter(Boolean);
    if (bits.length) score.append(el("div", "hint", bits.join(" · ")));
    if (c.model_error) { const t = el("div", "hint", `另外模型连不上 ${c.model_error} 次，不算她的`); score.append(t); }
  }
  // 按模型看成绩 + 有依据的推荐（进化④：只提醒，换不换他定）
  const bm = ev.by_model;
  if (bm && (bm.real || []).length) {
    const line = bm.real.slice(0, 4)
      .map(r => `${r.model || "（没记下）"} ${Math.round((r.rate || 0) * 100)}% · ${r.n} 次`).join("；");
    score.append(el("div", "hint", `按模型（最近 30 天）：${line}`));
    const sm = (bm.study || []).filter(r => r.model && r.n);
    if (sm.length) {
      score.append(el("div", "hint", "她自己的题：" + sm.slice(0, 3)
        .map(r => `${r.model} 练过 ${r.n} 道、直接做对 ${r.passed} 道`).join("；")));
    }
  }
  for (const tip of (ev.model_tips || [])) score.append(el("div", "hint", "💡 " + tip));
  // 新模型试用 → 同题 A/B 自动换（进化④ auto_any）：证明更好就换（程序判分）、通知、可一键撤回
  for (const tr of (ev.trials || [])) {
    const ab = tr.ab;
    const head = `🧪 ${memDate(tr.at)}${ab ? "同题 A/B" : "新模型试用"}：${tr.model} `
      + (ab ? `和现任 ${ab.incumbent} 各跑 ${tr.n} 道同题（只按程序判分）：它对 ${ab.cand} 道、现任对 ${ab.inc} 道`
        : `试了她的 ${tr.n} 道旧题（现在模型都做对过）过了 ${tr.passed} 道`);
    const tail = tr.switched ? "——更好，已自动换到日常模型" : tr.worse ? "——比现在差，直说；配置没动" : "——不比现在差；换不换你定";
    score.append(el("div", "hint", head + tail));
  }
  if (ev.trial_undo) {
    const row = el("div", "hint", `↩️ 刚自动换过模型：${ev.trial_undo.model}（${memDate(ev.trial_undo.at)}）`);
    const undo = el("button", "ghost small", "撤回这次换模型");
    undo.type = "button";
    undo.onclick = async () => {
      try {
        const r = await api("/api/evolve/undo", { id: "trial-switch" });
        toast(r && r.switch && "restored" in r.switch ? `已恢复成 ${r.switch.restored || "原来的设置"}` : "没有可撤回的");
        await loadEvals();
      } catch (e) { toast(String(e && e.message || e)); }
    };
    row.append(undo);
    score.append(row);
  }
  if ((ev.trial_pending || []).length) {
    score.append(el("div", "hint", `⏳ 待试的新模型：${ev.trial_pending.join("、")}（趁她空闲考她的旧题）`));
  }
  const stt = ev.status || {};
  $("#eval-own").disabled = !ev.count;
  $("#evolve-actions").hidden = !ev.count;
  $("#evolve-cases-box").hidden = !ev.count && !stt.pending;
  const passed = (ev.cases || []).filter((c) => c.runs && c.last_passed).length;
  $("#evolve-count").textContent = (ev.count ? `${ev.count} 道 · 最近一次过了 ${passed} 道` : "")
    + (stt.running ? " · 她正在练" : stt.to_study ? ` · ${stt.to_study} 道她空闲时练` : "");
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
  const box = $("#evolve-cases");
  box.innerHTML = "";
  if (!ev.count) {
    box.append(el("div", "hint", "她还没有自己出的题。" + (stt.pending ? `（有 ${stt.pending} 次正在出题）` : "")));
    return;
  }
  // 没过的在上（要练的），过了的在下
  const cases = [...ev.cases].sort((a, b) => (a.runs && a.last_passed ? 1 : 0) - (b.runs && b.last_passed ? 1 : 0));
  for (const c of cases) {
    const row = el("div", "memory");
    const body = el("div", "m-body");
    const title = el("div", "m-content", c.title);
    title.title = (c.source === "self" ? "她自己回看时发现的：" : "那次的问题：") + c.problem;
    body.append(title);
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
}
const STUDY_TEXT = { learned: "练过，学会了", already: "练过，已经会了", not_learned: "练过，还没学会", error: "练习时出错了" };
let evolveTimer = null;
const LEARNED_SHOWN = 5;
function renderLearned(changes) {
  const box = $("#evolve-learned"), oldBox = $("#evolve-learned-old");
  box.innerHTML = ""; oldBox.innerHTML = "";
  $("#evolve-learned-box").hidden = !changes.length;
  if (!changes.length) return;
  // 还在用的、最近的几条摆出来；更早的和已经撤回 / 改掉的收进“更早的”
  const byTime = [...changes].sort((a, b) => (b.at || 0) - (a.at || 0));
  const live = byTime.filter((c) => !c.undone && !c.retired);
  const top = live.slice(0, LEARNED_SHOWN);
  const rest = byTime.filter((c) => !top.includes(c));
  $("#evolve-learned-more").hidden = !rest.length;
  $("#evolve-learned-more-count").textContent = rest.length ? `${rest.length} 条` : "";
  for (const c of top.concat(rest)) {
    const target = top.includes(c) ? box : oldBox;
    const gone = c.undone || c.retired;
    const row = el("div", "memory" + (gone ? " negated" : ""));
    const body = el("div", "m-body");
    if (c.kind === "retire") body.append(el("div", "m-content", "改掉了：" + c.dropped.join("；")));
    else if (c.kind === "skill") body.append(el("div", "m-content", `写了一个技能 ${c.skill}：${c.content}`));
    else body.append(el("div", "m-content", c.content));
    if (c.kind === "revise" && c.dropped.length) body.append(el("div", "hint", "换掉了以前学的：" + c.dropped.join("；")));
    if (c.why) body.title = (c.kind === "retire" ? "为什么：" : "那次错在：") + c.why;
    const meta = el("div", "m-meta");
    meta.append(el("span", "", memDate(c.at)));
    if (c.case_title) meta.append(el("span", "", `从“${c.case_title}”${c.kind === "retire" ? "发现的" : "学的"}`));
    if (c.uses) meta.append(el("span", "", `平时用上 ${c.uses} 次` + (c.corrected ? `，其中你指出没做好 ${c.corrected} 次` : "")
      + `，${memDate(c.last_used)}用上过`));                          // 多久没被用上（进化缺口③）
    else if (c.kind !== "retire") meta.append(el("span", "", "还没用上过"));
    if (c.undone) meta.append(el("span", "badge neg", "你撤回了"));
    else if (c.retired) meta.append(el("span", "badge neg", c.kind === "skill" ? "已停用" : "后来她自己改掉了"));
    body.append(meta);
    row.append(body);
    if (!gone) {
      const undo = el("button", "ghost small", "撤回");
      undo.title = "她会自行纠正，撤回可以立即生效";
      undo.addEventListener("click", async () => {
        undo.disabled = true;
        try { await api("/api/evolve/undo", { id: c.id }); toast("撤回了"); }
        catch (e) { toast(e.message, true); }
        await loadEvals();
      });
      row.append(undo);
    }
    target.append(row);
  }
}
$("#eval-own").addEventListener("click", async () => {
  $("#eval-own").disabled = true;
  try {
    if (!state.configured) { hintToast("先选一个模型吧"); return showView("settings"); }
    await api("/api/evals/run", { suite: "own" });
  } catch (e) { toast(e.message, true); }
  await loadEvals();        // 按钮能不能点由题目数决定（renderEvolve）
});
$("#eval-memory").addEventListener("click", async () => {
  $("#eval-memory").disabled = true;
  try {
    if (!state.configured) { hintToast("先选一个模型吧"); return showView("settings"); }
    await api("/api/evals/run", { suite: "memory" });
    await loadEvals();
  } catch (e) { toast(e.message, true); } finally { $("#eval-memory").disabled = false; }
});
$("#eval-talk").addEventListener("click", async () => {
  $("#eval-talk").disabled = true;
  try {
    if (!state.configured) { hintToast("先选一个模型吧"); return showView("settings"); }
    await api("/api/evals/run", { suite: "talk" });
    await loadEvals();
  } catch (e) { toast(e.message, true); } finally { $("#eval-talk").disabled = false; }
});
$("#eval-browser").addEventListener("click", async () => {
  $("#eval-browser").disabled = true;
  try {
    if (!state.configured) { hintToast("先选一个模型吧"); return showView("settings"); }
    await api("/api/evals/run", { suite: "browser" });
    await loadEvals();
  } catch (e) { toast(e.message, true); } finally { $("#eval-browser").disabled = false; }
});
$("#eval-memory-big").addEventListener("click", async () => {
  $("#eval-memory-big").disabled = true;
  try {
    if (!state.configured) { hintToast("先选一个模型吧"); return showView("settings"); }
    await api("/api/evals/run", { suite: "memory_big" });
    await loadEvals();
  } catch (e) { toast(e.message, true); } finally { $("#eval-memory-big").disabled = false; }
});
$("#eval-stop").addEventListener("click", async () => {
  try { await api("/api/evals/stop", {}); toast("当前任务做完后停止"); } catch (e) { toast(e.message, true); }
});

// ================================================================ 启动
// 检查后台是不是旧版本（例如拉取更新后没关掉之前的黑色窗口）
let staleDismissed = false;
async function checkStale() {
  try {
    const r = await api("/api/ping");
    const stale = (!r.version || r.stale) && !staleDismissed;
    $("#stale-banner").hidden = !stale;
    if (!stale) return;
    $("#stale-files").textContent = r.version
      ? (r.changed && r.changed.length ? "有变化的文件：" + r.changed.join("、") : "")
      : "后台没有版本信息（是更新前的旧程序）";
    $("#stale-restart").hidden = !r.can_restart;
    $("#stale-how").textContent = r.can_restart
      ? "点下面的按钮重启，几秒即可，对话记录不会丢失。"
      : "请关闭远黛后重新打开。";
  } catch (_) { /* 后台关了：不提示 */ }
}
window.addEventListener("focus", checkStale);

// 开发者改好的新版本（updates.py）：后台隔几个小时 git fetch 一次；有新的在顶上说一声，他点了才更新
async function postYd(path) {
  const r = await fetch(path, { method: "POST", headers: { "X-Yuandai": "1" } });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `请求失败（${r.status}）`);
  return d;
}
function renderUpdates(r) {
  const st = $("#update-state");
  if (!r.ok) { st.textContent = r.why || ""; $("#update-pill").hidden = true; $("#update-now").hidden = true; return; }
  const when = r.checked ? `（${new Date(r.checked * 1000).toLocaleString()} 查过）` : "（这次打开还没查过）";
  // 装好的程序（mode=release）：新版是一个安装包，改进有几条看 news
  const count = r.mode === "release" ? (r.news || []).length : r.behind;
  const newer = r.mode === "release" ? `，有新版本 ${r.target}` + (count ? `：${count} 个改进` : "") : `，有新版本：${r.behind} 个改进`;
  st.textContent = `现在是 ${r.version}` + (r.build ? `（构建 ${r.build}）` : "") + (r.behind ? newer : "，没有更新的版本") + when
    + (r.hers ? `；她自己改过、你同意了的 ${r.hers} 处更新时会保留` : "") + (r.error ? `。${r.error}` : "");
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
  try { const r = fetchNew ? await postYd("/api/updates/check") : await api("/api/updates"); renderUpdates(r); return r; }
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
async function applyUpdate(btn) {
  const lab = updateLabel(btn), label = lab.get();
  const view = { set textContent(t) { lab.set(t); }, get textContent() { return label; },
                 set disabled(v) { btn.disabled = v; }, get disabled() { return btn.disabled; } };
  btn.disabled = true; lab.set("正在更新…");
  try {
    const r = await postYd("/api/updates/apply");
    if (r.later) {             // 她在回答：说完这句服务端自己更新、重启，这里等着新的远黛起来就刷新
      toast(r.message);
      lab.set("她说完这句就更新");
      if (r.restart) { await waitForNewProcess(r.pid, view); return; }
      btn.disabled = false; lab.set(label); return;
    }
    // 12-02 他说“每次都更新两次”：以前更新完还要再点一次“立即重启”。现在更新好了直接重启（她正在回答就等一下再点）
    if (r.restart && await restartNow(view, "更新好了，正在重启…")) return;
    toast(r.message || "更新好了");
    lab.set(label);
    $("#update-pill").hidden = true;
    staleDismissed = false; checkStale();          // 自己重启不了：顶上会出“立即重启”
    checkUpdates();
  } catch (e) { toast(e.message, true); }
  btn.disabled = false; lab.set(label);
}
$("#update-pill").addEventListener("click", () => applyUpdate($("#update-pill")));

// 顶上中间的“有新版本”和右边的模型按钮别叠在一起（12-04 他说：正常大小的窗口，模型名长一点就压到更新按钮上）。
// 先让模型名收短（省略号）；收到 150 像素还放不下，更新按钮挪到模型按钮左边
function fitTop() {
  const pill = $("#update-pill"), btn = $("#switch-btn");
  if (!pill || !btn) return;
  btn.style.maxWidth = ""; pill.style.left = "";
  if (pill.hidden) return;
  const p = pill.getBoundingClientRect(), b = btn.getBoundingClientRect();
  if (!p.width || !b.width) return;
  const gap = 14, room = b.right - (p.right + gap);
  if (room >= b.width) return;
  if (room >= 150) { btn.style.maxWidth = Math.floor(room) + "px"; return; }
  btn.style.maxWidth = "150px";
  const nb = btn.getBoundingClientRect(), box = (pill.offsetParent || document.body).getBoundingClientRect();
  pill.style.left = Math.round(nb.left - gap - p.width / 2 - box.left) + "px";
}
{
  const again = () => requestAnimationFrame(fitTop);
  window.addEventListener("resize", again);
  new MutationObserver(again).observe($("#update-pill"), { attributes: true, attributeFilter: ["hidden"] });
  new MutationObserver(again).observe($("#switch-label"), { childList: true, characterData: true, subtree: true });
}
$("#update-now").addEventListener("click", () => applyUpdate($("#update-now")));

$("#stale-close").addEventListener("click", () => { staleDismissed = true; $("#stale-banner").hidden = true; });

// 重启远黛、等新版本起来再刷新页面。重启不了（不是双击启动的、她正在回答）返回 false
async function restartNow(btn, label) {
  btn.disabled = true; btn.textContent = label || "正在重启…";
  try {
    const r = await fetch("/api/restart", { method: "POST", headers: { "X-Yuandai": "1" } });
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      throw new Error(d.detail || `重启失败（${r.status}）`);
    }
    const d = await r.json().catch(() => ({}));
    if (d.later) {             // 她在回答：说完这句再重启
      btn.textContent = "她说完这句就重启";
      await waitForNewProcess(d.pid, btn);
      return true;
    }
  } catch (e) {
    toast(e.message, true); return false;
  }
  await waitForRestart(btn);
  return true;
}
// 等“说完这句再重启”：旧的远黛还开着、版本也对，只能看进程号换没换
async function waitForNewProcess(oldPid, btn) {
  for (let i = 0; i < 1800; i++) {
    await new Promise((res) => setTimeout(res, 2000));
    try {
      const p = await (await fetch("/api/ping", { cache: "no-store" })).json();
      if (p.pid && p.pid !== oldPid) { location.reload(); return; }
    } catch (_) { /* 正在重启 */ }
  }
  btn.disabled = false; btn.textContent = "重启超时，请关闭远黛后重新打开";
}
$("#stale-restart").addEventListener("click", async () => {
  const btn = $("#stale-restart");
  if (!await restartNow(btn)) { btn.disabled = false; btn.textContent = "立即重启远黛"; }
});

// 等新版本起来再刷新页面（第一次需要安装新组件时可能要一两分钟）
async function waitForRestart(btn) {
  for (let i = 0; i < 240; i++) {
    await new Promise((res) => setTimeout(res, 1000));
    try {
      const p = await (await fetch("/api/ping", { cache: "no-store" })).json();
      if (p.version && !p.stale) { location.reload(); return; }
    } catch (_) { /* 还在重启 */ }
    if (i === 8) btn.textContent = "正在重启…";
  }
  btn.textContent = "重启超时，请关闭远黛后重新打开";
}


// ================================================================ 语音对话
// 浏览器 ⇄ 远黛 之间用 WebRTC 传声音（浏览器会对它做回声消除，外放时远黛不会被自己的声音打断），
// 对话记录通过同一连接里的数据通道推过来，格式和打字聊天一样。
let voiceInfo = null;
const voice = { pc: null, dc: null, stream: null, ping: null, turn: null, on: false, rows: {} };   // rows：电话里说完的回答（等着换成语音条）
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
      ? (ev.heard ? `↳ 说到“${ev.heard.slice(-12)}”时被你打断了` : "↳ 还没说出来就被你打断了")
      : "↳ 你没说什么，她接着说完"));
    scrollDown();
    return;
  }
  // 接下来的 done（interjected）和新一句会显示；more = 你是接着刚才那段话说下去（她还没回答），接在同一个气泡里
  if (ev.type === "voice_interject") { voice.more = !!ev.more; return; }
  if (ev.type === "voice_timing") {
    // 这一轮慢在哪：你说完 → 听懂（含识别接口）→ 想好第一句（模型）→ 开口（朗读接口）
    const parts = [];
    if (ev.hear != null) parts.push(`听懂 ${ev.hear} 秒（识别 ${ev.stt} 秒）`);
    if (ev.filler != null) parts.push(`${ev.filler} 秒时先“嗯”了一声`);
    parts.push(`想 ${ev.think} 秒`);
    if (ev.voice != null) parts.push(`朗读 ${ev.voice} 秒`);
    const note = el("div", "meta voice-note", "⏱ 你说完到她开口：" + parts.join(" · "));
    if (voice.turn) voice.turn.steps.append(note);
    else {
      const rows = document.querySelectorAll("#messages .msg.assistant");
      if (rows.length) rows[rows.length - 1].append(note);
    }
    return;
  }
  if (ev.type === "done" && ev.interjected) {
    if (voice.more && voice.turn) return;       // 你接着说：还是这一轮，她接着听
    if (voice.turn) {
      setThinking(voice.turn, false);
      unpinPlan(voice.turn);
      voice.turn.steps.append(el("div", "thought model-note", "↳ 你插话了，她先停下来听你说"));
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
    const t = voice.rows[ev.task_id];
    if (t && ev.voice && ev.voice.file) {
      const a = [...t.row.querySelectorAll(":scope > .answer:not(.err)")].pop();
      const note = voiceNote(ev.voice, t.text);
      if (a) a.replaceWith(note); else t.row.append(note);
      delete voice.rows[ev.task_id];
      scrollDown();
    }
    return;
  }
  if (!voice.turn) voice.turn = addAssistant();
  setThinking(voice.turn, ev.type !== "done");
  handleEvent(voice.turn, ev);
  if (ev.type === "done") {
    if (ev.ok && ev.task_id && ev.answer) voice.rows[ev.task_id] = { row: voice.turn.row, text: ev.answer };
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
    return "**语音用不了：现在这个地址浏览器认为不安全，所以关掉了麦克风。**\n\n" +
      `请在浏览器地址栏输入 \`${local}\` 按回车，用这个地址打开远黛，再点“语音”。\n\n` + detail;
  }
  const what = !hasMic && !PC ? "麦克风功能和网页通话功能（WebRTC）" : !hasMic ? "麦克风功能" : "网页通话功能（WebRTC）";
  return `**语音用不了：浏览器里的${what}被关掉了。** 这不是浏览器版本的问题，` +
    "通常是装了某个隐私、防追踪、广告拦截或“防止 WebRTC 泄露 IP”之类的扩展把它关掉了，少数情况是公司或学校电脑的管理策略。\n\n" +
    "**先确认是不是扩展导致的：**\n" +
    "1. 在 Edge 里按 `Ctrl + Shift + N`，打开一个 InPrivate 窗口（扩展默认不在 InPrivate 里运行）。\n" +
    `2. 在这个窗口的地址栏输入 \`${local}\` 按回车，再点“语音”。\n\n` +
    "**如果 InPrivate 里能用**，就是某个扩展的问题：在地址栏输入 `edge://extensions` 按回车，把扩展的开关一个个关掉，" +
    "每关一个就回到远黛按 `F5` 刷新再试，能用了就找到了。可以只对远黛关掉它，或者以后语音时用 InPrivate 窗口。\n\n" +
    "**如果 InPrivate 里也不能用**，在地址栏输入 `edge://policy` 按回车，把页面上列出的内容截图发给开发者。\n\n" + detail;
}

async function startVoice(first = "", how = "button", t0 = performance.now()) {
  if (voice.on) return;
  voice.timing = { how, first: !!first, t0, ms: {}, sent: false };
  stopWake();                                       // 通话时麦克风给通话用
  if (!state || !state.configured) { hintToast("先选一个模型吧"); showView("settings"); return; }
  let info;
  try { info = voiceInfo = await api("/api/voice"); } catch (e) { toast(e.message, true); return; }
  callMark("info");
  if (!info.installed) {
    hintToast("语音组件还没装好，请在“设置 → 语音对话”里点“安装语音组件”。");
    showView("settings", "voice"); return;
  }
  if (info.problems.length) {
    toast(info.problems[0], true);
    showView("settings", "voice"); return;
  }
  const unsupported = voiceSupportProblem();
  if (unsupported) {
    hintToast("语音用不了：浏览器的麦克风或通话功能被关掉了，原因和解决办法见对话框里的说明。");
    addAssistant(unsupported, true);
    return;
  }
  setVoiceUi(true);
  try {
    voice.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (e) {
    stopVoice(false);
    hintToast("没有拿到麦克风：请点浏览器地址栏左边的图标，把“麦克风”改成“允许”，然后再点一次“语音”。（" + e.name + "）");
    return;
  }
  callMark("mic");
  lineAudio();
  try {
    const pc = voice.pc = new (window.RTCPeerConnection || window.webkitRTCPeerConnection)();
    pc.addTransceiver(voice.stream.getAudioTracks()[0], { direction: "sendrecv" });
    const dc = voice.dc = pc.createDataChannel("chat", { ordered: true });
    dc.onopen = () => {
      voice.ping = setInterval(() => { if (dc.readyState === "open") dc.send("ping: " + Date.now()); }, 1000);
    };
    dc.onmessage = (e) => {
      let m; try { m = JSON.parse(e.data); } catch (_) { return; }
      if (m && m.type === "yuandai" && m.event) onVoiceEvent(m.event);
    };
    pc.ontrack = (e) => {
      const audio = $("#voice-audio");
      audio.srcObject = (e.streams && e.streams[0]) || new MediaStream([e.track]);
      audio.play().catch(() => {});
      lineAudio();
    };
    pc.onconnectionstatechange = () => {
      if (voice.pc !== pc) return;
      if (pc.connectionState === "failed") {
        // 先记下浏览器这边试连的结果（关掉连接以后就拿不到了；开发者在云端看，不用他描述）
        reportIce(pc).finally(() => {
          if (voice.pc !== pc) return;
          stopVoice();
          toast("语音连接断了：浏览器和远黛之间的声音通道没连上。请再点一次“语音”；如果一直这样，请把这句话告诉开发者。", true);
        });
      }
    };
    await pc.setLocalDescription(await pc.createOffer());
    await waitIceGathering(pc, 2000);
    const answer = await api("/api/voice/offer", { sdp: pc.localDescription.sdp, type: pc.localDescription.type, first });
    if (voice.pc !== pc) return;            // 等待期间用户已经挂断
    callMark("answer");
    await pc.setRemoteDescription({ sdp: answer.sdp, type: answer.type });
  } catch (e) {
    stopVoice();
    toast("开始语音对话失败：" + e.message, true);
  }
}

function stopVoice(tellServer = true, by = "") {
  sendCallTiming();
  if (voice.ping) clearInterval(voice.ping);
  if (voice.pc) { try { voice.pc.close(); } catch (_) { /* ignore */ } }
  if (voice.stream) voice.stream.getTracks().forEach((t) => t.stop());
  const kept = voice.turn;                          // 挂的时候她正在想 / 做事：挂电话不停她（12-04 他说的），做完接在这一条里
  Object.assign(voice, { pc: null, dc: null, stream: null, ping: null, turn: null });
  $("#voice-audio").srcObject = null;
  setVoiceUi(false);
  showHeard(null);
  if (kept) awayWatch(kept);
  if (tellServer) api("/api/voice/hangup", { by: by || "page" }).catch(() => {});
  setTimeout(syncWake, 1500);                       // 挂了电话：接着听名字（开着的话）
  setTimeout(lateVoiceNotes, 4000);
}

// 挂了电话她还在做（挂电话只是不用嘴说了，不是让她停）：这一条显示“她接着在做”，隔几秒问一次她做完没有，
// 做完从聊天记录里把回答接上（不念出来：电话已经挂了）。又打过来了：电话里接着说，这里就不等了
const away = { turn: null, timer: 0, base: -1 };
async function awayWatch(turn) {
  clearTimeout(away.timer);
  away.turn = turn; away.base = -1;
  setBusyAway(true);
  setThinking(turn, true);
  const lab = turn.thinking && turn.thinking.querySelector("span");
  if (lab) lab.textContent = "电话已挂断，她还在继续，结果会显示在这里。";
  try { away.base = (await api("/api/history")).messages.length; } catch (_) { /* 拿不到就只看最后一条 */ }
  away.timer = setTimeout(awayPoll, 3000);
}
async function awayPoll() {
  const turn = away.turn;
  if (!turn) return;
  if (voice.on) {                                    // 又接通了：她在电话里接着说
    setThinking(turn, false);
    turn.steps.append(el("div", "thought model-note", "↳ 又接通了，接着在电话里说"));
    away.turn = null; setBusyAway(false); return;
  }
  try {
    const s = await api("/api/state");
    if (s.busy) { away.timer = setTimeout(awayPoll, 4000); return; }
    const r = await api("/api/history");
    const m = r.messages[r.messages.length - 1];
    away.turn = null;
    setBusyAway(false);
    if (m && m.role === "assistant" && (away.base < 0 || r.messages.length > away.base || m.content !== turn.goal)) {
      handleEvent(turn, { type: "done", ok: !m.error, answer: m.error ? "" : m.content, error: m.error ? m.content : "",
        media: m.media, resumable: !!m.resumable, task_id: m.task_id, status: m.status });
    } else setThinking(turn, false);
  } catch (_) { away.timer = setTimeout(awayPoll, 6000); }
}

// 挂断时最后一句还在存成语音条（存好时电话已经断了，网页收不到 voice_note）：过一会儿从聊天记录里找到换上
async function lateVoiceNotes() {
  const left = Object.values(voice.rows);
  if (!left.length || voice.on) return;
  try {
    const r = await api("/api/history");
    for (const t of left) {
      const m = [...r.messages].reverse().find((x) => x.role === "assistant" && x.content === t.text);
      if (!m || !m.media || !m.media.voice || !m.media.voice.file) continue;
      const a = [...t.row.querySelectorAll(":scope > .answer:not(.err)")].pop();
      const note = voiceNote(m.media.voice, t.text);
      if (a) a.replaceWith(note); else t.row.append(note);
    }
  } catch (_) { /* 下次打开聊天时也会是语音条 */ }
  voice.rows = {};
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
  return !!(voiceInfo && voiceInfo.settings && voiceInfo.settings.wake && !voiceInfo.wake_why) && !voice.on;
}

let wakePrepTimer = 0;
function updateWakeHint() {
  const h = $("#v-wake-hint");
  if (!h || !voiceInfo) return;
  const why = voiceInfo.wake_why;
  h.textContent = startMode() !== "wake" ? "" : why ? "现在还听不了：" + why + "。" :
    wake.on ? (wake.ctx && wake.ctx.state === "running" ? "正在听，叫她的名字试试。" : "点击页面任意处开始收音") : "";
  // 听名字的小模型在下载：隔一会儿再看，下好了就开始听
  clearTimeout(wakePrepTimer);
  if (startMode() === "wake" && why && voiceInfo.wake_preparing) wakePrepTimer = setTimeout(async () => {
    try { voiceInfo = await api("/api/voice"); } catch (_) { /* 下次再看 */ }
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
  if (startMode() === "always" && info.settings && info.settings.stt !== "local") extra = "（现在用的是云端识别：一直在线时听到的每段话都要识别，会一直花识别的钱，建议换成本机识别）";
  $("#v-start-hint").textContent += extra;
  $("#v-ready-hint").textContent = rd ? rd.hint : "";
}
// 一直在线：窗口开着、她闲着就自动接通；你自己挂了就不再自动接（换设置或者重新打开窗口后才接）
let alwaysTry = 0, alwaysFails = 0;
function syncAlways() {
  if (startMode() !== "always" || voice.on || voice.userHung || voiceSupportProblem()) return;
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
window.addEventListener("pagehide", () => { if (voice.on) navigator.sendBeacon("/api/voice/hangup"); });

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

function renderVoiceForm() {
  const info = voiceInfo, s = info.settings;
  if (!voiceInstalling) {
    $("#voice-install").hidden = info.installed;
    $("#voice-install-text").textContent = info.installed ? "" :
      "语音组件还没装好（缺少：" + info.missing.join("、") + "）。点“安装语音组件”，在这里直接安装（约 80 MB），下面会显示进度。";
  }
  fillSelect($("#v-stt"), info.stt_providers, s.stt);
  fillSelect($("#v-tts"), info.tts_providers, s.tts);
  $("#v-stt-url").value = s.stt_base_url || "";
  $("#v-stt-model").value = s.stt_model || "";
  $("#v-tts-url").value = s.tts_base_url || "";
  $("#v-tts-model").value = s.tts_model || "";
  $("#v-tts-voice-text").value = s.tts === "custom" ? (s.tts_voice || "") : "";
  $("#v-stt-key").value = ""; $("#v-tts-key").value = "";
  const waits = info.turn_waits || [];
  fillSelect($("#v-turn-wait"), waits, s.turn_wait);
  updateTurnWaitHint();
  fillSelect($("#v-chat-voice"), info.chat_voices || [], s.chat_voice);
  updateChatVoiceHint();
  $("#v-autoplay").checked = s.autoplay !== false;
  fillSelect($("#v-start"), info.start_modes || [], s.start || (s.wake ? "wake" : "hotkey"));
  fillSelect($("#v-ready"), info.ready_modes || [], s.ready || "warm");
  if (document.activeElement !== $("#v-hangup")) $("#v-hangup").value = (s.hangup_words || []).join("，");
  updateStartHints();
  updateWakeHint();
  const nr = $("#v-note-result");
  if (!nr.dataset.busy) { nr.textContent = info.note_why ? "现在发不了语音条：" + info.note_why : ""; nr.className = "test-result " + (info.note_why ? "neg" : ""); }
  if (info.design_example) $("#vd-desc").placeholder = "例如：" + info.design_example;
  if (info.design_line_example) $("#vd-line").placeholder = "例如：" + info.design_line_example;
  if (info.design_count) $("#vd-count").textContent = info.design_count;
  fillSelect($("#v-quality"), info.qualities || [], s.tts_quality);
  updateQualityHint();
  $("#v-stt-now").textContent = info.stt_now ? "现在用：" + info.stt_now : "";
  updateVoiceForm();
  updateDesign();
}

function updateQualityHint() {
  const q = ((voiceInfo && voiceInfo.qualities) || []).find((x) => x.id === $("#v-quality").value);
  $("#v-quality-hint").textContent = q && $("#v-tts").value === "local" ? "念得多细：" + q.hint : "";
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
    await pickAudio.play().catch(() => {});
    if (result) { result.textContent = ""; result.className = "test-result"; }
  } catch (e) {
    if (result) { result.textContent = e.message; result.className = "test-result neg"; }
  } finally { btn.disabled = false; btn.textContent = old; }
}

function renderVoicePick() {
  // 只列上面选中的朗读模型的声音（2026-12-01 他说页面太长：以前三家的声音全摊开）；改名、参考录音、删掉收在“⋯”里
  const info = voiceInfo, box = $("#voice-pick");
  if (!box || !info) return;
  box.innerHTML = "";
  const s = info.settings, pid = $("#v-tts").value;
  const slot = $("#voice-local-slot");
  slot.innerHTML = "";
  if (pid === "local") slot.append(localTtsBox());
  const voices = info.voices[pid] || [];
  if (!voices.length) return;
  const list = el("div", "voice-list");
  for (const v of voices) {
    const using = s.tts === pid && info.voice_now === v.id;
    const mine = !!(v.custom || v.designed);
    const row = el("div", "voice-row" + (using ? " using" : ""));
    const nameEl = el("span", "voice-name", v.name);
    if (mine) nameEl.append(el("span", "voice-tag", "你做的"));
    if (v.designed && v.line) nameEl.append(el("small", "hint voice-line", `念的话：${v.line}`));
    row.append(nameEl);
    const play = el("button", "ghost small", "▶"); play.type = "button";
    play.title = v.designed && v.line ? "用这个声音念你写的那句话" : "听她用这个声音说一句";
    play.addEventListener("click", () => playVoice(pid, v.id, play, $("#v-result")));
    row.append(play);
    if (using) row.append(el("span", "voice-using", "正在用"));
    else {
      const use = el("button", "primary small", "用这个"); use.type = "button";
      use.addEventListener("click", async () => {
        try {
          const r = await api("/api/voice/use", { tts: pid, voice: v.id });
          voiceInfo = r.voice; renderVoiceForm();
          setVoiceResult(`已切换为 ${v.name}。` + (r.voice.problems.length ? "还差一步：" + r.voice.problems[0] : ""),
            r.voice.problems.length ? "warn" : "ok");
        } catch (e) { setVoiceResult(e.message, "neg"); }
      });
      row.append(use);
    }
    if (mine) {
      const moreBtn = el("button", "ghost small", "⋯"); moreBtn.type = "button"; moreBtn.title = "改名、删掉";
      const more = el("div", "voice-more"); more.hidden = true;
      moreBtn.addEventListener("click", () => { more.hidden = !more.hidden; });
      row.append(moreBtn);
      const input = el("input", "voice-rename"); input.value = v.name; input.maxLength = 30; input.placeholder = "新名字";
      const ren = el("button", "small", "改名"); ren.type = "button";
      const doRename = async () => {
        const name = input.value.trim();
        if (!name || name === v.name) return;
        try {
          const r = await api("/api/voice/rename", { tts: pid, voice: v.id, name });
          voiceInfo = r.voice; renderVoiceForm(); setVoiceResult(`改好了：“${name}”。`, "ok");
        } catch (e) { setVoiceResult(e.message, "neg"); }
      };
      ren.addEventListener("click", doRename);
      input.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); doRename(); } });
      more.append(input, ren);
      if (v.designed) {
        // 参考录音原样放：VoxCPM2 照你的描述、念你写的那句话录的就是这一段（她每句话都照着它的声音说）
        const raw = el("button", "ghost small", "▶ 参考录音"); raw.type = "button";
        raw.addEventListener("click", async () => {
          stopPickAudio();
          try {
            const r = await fetch(`/api/voice/design/ref/${encodeURIComponent(v.id.split(":")[1])}`);
            if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `放不了（${r.status}）`);
            pickAudio = new Audio(URL.createObjectURL(await r.blob()));
            await pickAudio.play().catch(() => {});
          } catch (e) { setVoiceResult(e.message, "neg"); }
        });
        more.append(raw);
      }
      const del = el("button", "ghost small", "删掉"); del.type = "button";
      del.addEventListener("click", async () => {
        if (!confirm(`删掉“${v.name}”这个声音？`)) return;
        try {
          const r = await api(v.designed ? "/api/voice/design/delete" : "/api/voice/clone/delete", { tts: pid, voice: v.id });
          voiceInfo = r.voice; renderVoiceForm(); setVoiceResult(`删掉了“${v.name}”。`, "ok");
        } catch (e) { setVoiceResult(e.message, "neg"); }
      });
      more.append(del);
      if (v.designed) more.append(el("small", "hint", "你的描述：" + v.desc + (v.style ? "；每句话的语气：" + v.style : "")));
      row.append(more);
    }
    list.append(row);
  }
  box.append(list);
}

// 本机朗读（VoxCPM2，在这台电脑的显卡上跑）：第一次要下载模型、做她的声音，这里显示进度
let localTtsTimer = null;
function localTtsText(info) {
  const t = info.local_tts || {}, job = t.job || {}, models = t.models || {};
  // 装好没有由后端判断（引擎够新、模型下完、至少一个能用的声音）：以前按“预设声音有 3 个”，12-03 预设只剩一个，装好了也一直让准备
  const all = t.ready !== undefined ? !!t.ready : Object.values(models).every((m) => m.downloaded) && (t.voices || []).length >= 1;
  const rm = t.remote || {};
  if (rm.on && !job.running) {
    if (!rm.ok) return { msg: "朗读放在服务器上，但现在" + (rm.error || "连不上") + "。先用 Edge 朗读顶着。" };
    if (!all) return { msg: "✓ 已经连上朗读服务器。还要用服务器做出她的几个声音（每个一两分钟）。", btn: true };
    return { msg: "✓ 朗读在服务器 " + rm.host + " 上（本机不占显存）。" + (rm.call_ok ? "" : rm.call_why + "。") };
  }
  if (job.running) return { msg: (job.progress || "正在准备…") + "（准备好之前，打电话先用 Edge 朗读）", busy: true };
  if (!t.engine_ok && !all) return { msg: (job.error ? job.error + " " : "") + (t.engine_why || "") + `。点“准备本机朗读”，会先下载新的 llama.cpp 引擎，再下载 VoxCPM2 朗读模型（约 ${t.size_gb || 4} GB，只下一次）。`, btn: true };
  if (!all && t.models_ok) return { msg: (job.error ? job.error + " " : "") + "朗读模型已经下好了，还要用它做出她的声音（一两分钟）。", btn: true };
  if (!all) return { msg: (job.error ? job.error + " " : "") + `第一次用要下载 VoxCPM2 朗读模型（约 ${t.size_gb || 4} GB，只下一次），再用它做出她的声音。`, btn: true };
  if (t.running && info.settings.tts === "local" && info.tts_instead) return { msg: "她的声音正在加载（第一次要半分钟左右）…", busy: true };
  if (info.settings.tts === "local" && info.tts_instead) return { msg: "现在先用 Edge 朗读：" + info.tts_instead + (t.error ? "（" + t.error + "）" : "") };
  return { msg: "✓ 已经准备好：点 ▶ 听听（第一次试听要先加载模型，等半分钟左右）。" };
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
  btn.textContent = job.error ? "再试一次" : (t.remote || {}).on ? "用服务器做她的声音" : t.models_ok ? "做她的声音" : `准备本机朗读（约 ${t.size_gb || 4} GB）`;
  updateRemoteTts(t.remote || {});
  if (r.busy) localTtsTimer = setTimeout(async () => {
    const was = !!job.running;
    try { voiceInfo = await api("/api/voice"); } catch (_e) { /* 下次再看 */ }
    if (was && !((voiceInfo.local_tts || {}).job || {}).running) renderVoiceForm();   // 准备完了：整个列表刷新
    else updateLocalTts();
  }, 2000);
}

// 朗读放在服务器上（甲骨文永久免费的服务器之类）：本机不开 VoxCPM2，显存腾出来，一直待命不用冷启动
function remoteTtsBox() {
  const box = el("details", "voice-remote"), sum = el("summary", "", "朗读放在服务器上（甲骨文永久免费服务器，本机不占显存）");
  box.id = "v-tts-remote";
  const steps = el("ol", "hint");
  for (const s of [
    "注册甲骨文云（cloud.oracle.com，要一张 Visa/万事达卡验证，不扣钱），区域选离你近的（例如日本东京、韩国春川）。",
    "创建计算实例：映像选 Ubuntu 24.04，形状选 Ampere（VM.Standard.A1.Flex）4 核 24 GB——这是永久免费的；提示“容量不足”就换个时间或可用性域再试。",
    "点下面“生成安装脚本”并复制，创建时贴进“显示高级选项 → 管理 → 粘贴 cloud-init 脚本”（或者 SSH 登录后 sudo bash 运行）。它会自己下载朗读引擎和模型（约 3.6 GB），一般 10～20 分钟装好。",
    "在实例的“子网 → 安全列表”里加一条入站规则：源 0.0.0.0/0，TCP，目标端口 8443。",
    "把实例的公网 IP 填到下面，点“连接”。连上后会测一次速度：够快的话打电话也用它，太慢就只用于语音条，打电话用 Edge。",
  ]) steps.append(el("li", "", s));
  const status = el("small", "hint"); status.id = "v-remote-status";
  const mk = el("button", "small", "生成安装脚本"), cp = el("button", "small", "复制脚本"), renew = el("button", "small", "换一套密码");
  const script = document.createElement("textarea"); script.id = "v-remote-script"; script.readOnly = true; script.rows = 6; script.hidden = true;
  cp.hidden = true; renew.hidden = true;
  const host = document.createElement("input"); host.id = "v-remote-host"; host.placeholder = "服务器公网 IP，例如 140.238.1.2";
  const go = el("button", "small", "连接"), speed = el("button", "small", "测速度"), off = el("button", "small", "不用服务器了");
  go.id = "v-remote-go"; speed.id = "v-remote-speed"; off.id = "v-remote-off"; mk.id = "v-remote-make";
  const row1 = el("div", "row"), row2 = el("div", "row");
  row1.append(mk, cp, renew); row2.append(host, go, speed, off);
  box.append(sum, steps, row1, script, row2, status);
  const run = async (b, fn) => {
    b.disabled = true; status.textContent = "…";
    try { await fn(); } catch (e) { status.textContent = e.message; }
    finally { b.disabled = false; }
  };
  const getScript = async (fresh) => {
    if (fresh && !confirm("换一套密码后，服务器上要重新运行一次新脚本才能用。确定吗？")) return;
    const r = await api("/api/voice/remote/script", { new: !!fresh });
    script.value = r.script; script.hidden = false; cp.hidden = false; renew.hidden = false;
    status.textContent = "脚本里带着这台服务器专用的密码，只给自己用，别发给别人。";
  };
  const refresh = async (r) => {
    try { voiceInfo = await api("/api/voice"); } catch (_e) { /* 下次再看 */ }
    renderVoiceForm();
    const s = $("#v-remote-status"); if (s && r && r.speed_error) s.textContent = r.speed_error;
    const d = $("#v-tts-remote"); if (d) d.open = true;
  };
  mk.addEventListener("click", () => run(mk, () => getScript(false)));
  renew.addEventListener("click", () => run(renew, () => getScript(true)));
  cp.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(script.value); status.textContent = "复制好了。"; }
    catch (_e) { script.select(); document.execCommand("copy"); status.textContent = "复制好了。"; }
  });
  go.addEventListener("click", () => run(go, async () => {
    status.textContent = "正在连接、测速度（CPU 合成一句话要几秒到一分钟）…";
    await refresh(await api("/api/voice/remote/connect", { host: host.value }));
  }));
  speed.addEventListener("click", () => run(speed, async () => {
    status.textContent = "正在测速度…";
    await refresh(await api("/api/voice/remote/speed", {}));
  }));
  off.addEventListener("click", () => run(off, async () => { await api("/api/voice/remote/off", {}); await refresh(); }));
  return box;
}
function updateRemoteTts(rm) {
  const status = $("#v-remote-status"), host = $("#v-remote-host");
  if (!status) return;
  if (host && !host.value && rm.host) host.value = rm.host;
  $("#v-remote-speed").hidden = !rm.on; $("#v-remote-off").hidden = !rm.on;
  $("#v-remote-make").textContent = rm.made ? "显示安装脚本" : "生成安装脚本";
  if (rm.on && !$("#v-tts-remote").open) $("#v-tts-remote").open = true;
  if (status.textContent && status.textContent !== "…") return;
  if (!rm.on) status.textContent = rm.made ? "脚本生成过了：服务器装好后把 IP 填上。" : "";
  else if (!rm.ok) status.textContent = rm.error || "连不上";
  else status.textContent = "✓ 已连上 " + rm.host + "。" +
    (rm.call_ok ? `说 1 秒话要合成 ${rm.rtf} 秒，打电话也用它。` : rm.call_why + "。");
}

// 用一句话描述做她的声音（本机 VoxCPM2，免费）：后台做，做好了出现在上面的列表里
let designTimer = null, designWas = false;
function updateDesign() {
  const d = (voiceInfo && voiceInfo.design) || {}, res = $("#vd-result"), btn = $("#vd-make");
  clearTimeout(designTimer);
  btn.disabled = !!d.running;
  if (d.running) {
    designWas = true;
    res.textContent = (d.progress || "正在做") + "（本机 VoxCPM2，每个半分钟到两分钟）…"; res.className = "test-result";
    designTimer = setTimeout(async () => {
      try { voiceInfo = await api("/api/voice"); } catch (_e) { /* 下次再看 */ }
      if (!(voiceInfo.design || {}).running) renderVoiceForm(); else updateDesign();
    }, 2000);
    return;
  }
  if (!designWas) return;
  designWas = false;
  if (d.done) {
    res.textContent = `做好了 ${d.made || 1} 个：在上面列表最前面（标着“你做的”），点 ▶ 一个个听，` +
      "喜欢就点“用这个”；名字在“⋯”里改，不喜欢的也在那里删掉。都不满意就改改描述或念的话再做。" + (d.error ? `（${d.error}）` : "") +
      (d.note ? `注意：${d.note}。` : "");
    res.className = "test-result ok";
  } else if (d.error) { res.textContent = d.error; res.className = "test-result neg"; }
}
$("#vd-use-style").addEventListener("change", () => { $("#vd-style-field").hidden = !$("#vd-use-style").checked; });
$("#vd-make").addEventListener("click", async () => {
  const res = $("#vd-result"), desc = $("#vd-desc").value.trim();
  if (!desc) { res.textContent = "先写一下想要什么样的声音。"; res.className = "test-result warn"; return; }
  $("#vd-make").disabled = true;
  try {
    const r = await api("/api/voice/design", {
      desc, name: $("#vd-name").value.trim(), line: $("#vd-line").value.trim(),
      use_style: $("#vd-use-style").checked, style: $("#vd-style").value.trim(),
    });
    voiceInfo = r.voice; designWas = true; updateDesign();
  } catch (e) { res.textContent = e.message; res.className = "test-result neg"; $("#vd-make").disabled = false; }
});
async function saveChatVoice(msg, over = {}) {
  try {
    const r = await api("/api/voice/settings", settingsBody(over));
    voiceInfo = r.voice;
    setVoiceResult(msg, "ok");
  } catch (e) { setVoiceResult(e.message, "neg"); }
}
$("#v-note-test").addEventListener("click", async () => {
  const btn = $("#v-note-test"), res = $("#v-note-result");
  btn.disabled = true; res.dataset.busy = "1"; res.textContent = "正在用她现在的声音录…"; res.className = "test-result";
  try {
    const r = await api("/api/voice/note-test", {});
    if (!r.ok) { res.textContent = "没录成：" + r.error; res.className = "test-result neg"; return; }
    res.textContent = `录好了（${r.seconds} 秒），正在放——聊天里的语音条就是这样录的`; res.className = "test-result ok";
    new Audio("/api/media/" + r.file).play().catch(() => {});
  } catch (e) { res.textContent = "没录成：" + e.message; res.className = "test-result neg"; }
  finally { btn.disabled = false; delete res.dataset.busy; }
});
$("#v-chat-voice").addEventListener("change", () => {
  updateChatVoiceHint();
  saveChatVoice("好了：打字聊天时她“" + $("#v-chat-voice").selectedOptions[0].textContent + "”用声音回你（从下一句起）。");
});
$("#v-autoplay").addEventListener("change", () => saveChatVoice($("#v-autoplay").checked ? "好了：她的语音条会自动放。" : "好了：她的语音条点一下才放。"));
$("#v-start").addEventListener("change", async () => {
  const m = startMode();
  if (m !== "hotkey") await wakeUnlock();           // 这次点击就是用户手势：声音处理可以马上开始
  updateStartHints();
  await saveChatVoice({ wake: "好了：叫她的名字就能叫醒她。", always: "好了：窗口开着时电话一直通着，想说就说。",
    hotkey: "好了：不听麦克风了；按 Ctrl+Alt+空格 或点“语音”叫她。" }[m] || "好了。");
  voice.userHung = false; alwaysFails = 0;
  syncWake();
  syncAlways();
});
$("#v-ready").addEventListener("change", () => {
  updateStartHints();
  saveChatVoice($("#v-ready").value === "free" ? "好了：十分钟没用语音就把模型卸掉，省内存。" : "好了：模型一直留着，叫她马上就接。");
});
$("#v-hangup").addEventListener("change", () => {
  const words = $("#v-hangup").value.split(/[,，、;；\s]+/).map((w) => w.trim()).filter(Boolean);
  saveChatVoice(words.length ? "好了：电话里说“" + words.join("”或“") + "”就挂断，她手上的事照常做。" : "好了：不用口令，挂电话点线右边的按钮。", { hangup_words: words });
});
$("#v-quality").addEventListener("change", () => {
  updateQualityHint();
  saveChatVoice("好了：她念得“" + $("#v-quality").selectedOptions[0].textContent + "”（从下一句起）。");
});
$("#v-turn-wait").addEventListener("change", async () => {
  updateTurnWaitHint();
  try {
    const r = await api("/api/voice/settings", settingsBody());
    voiceInfo = r.voice;
    setVoiceResult("好了：下次打电话起，她按“" + $("#v-turn-wait").selectedOptions[0].textContent + "”等你说完。", "ok");
  } catch (e) { setVoiceResult(e.message, "neg"); }
});

$("#vc-make").addEventListener("click", async () => {
  const file = $("#vc-file").files[0], res = $("#vc-result"), btn = $("#vc-make");
  if (!file) { res.textContent = "先选一个声音文件。"; res.className = "test-result warn"; return; }
  btn.disabled = true; res.textContent = "正在做（要上传、听写，大概十几秒）…"; res.className = "test-result";
  try {
    const audio = await new Promise((ok, bad) => {
      const fr = new FileReader(); fr.onload = () => ok(fr.result); fr.onerror = () => bad(new Error("读不了这个文件")); fr.readAsDataURL(file);
    });
    const r = await api("/api/voice/clone", { name: $("#vc-name").value.trim(), text: $("#vc-text").value.trim(), audio });
    voiceInfo = r.voice; renderVoiceForm();
    res.textContent = `做好了：“${r.name}”（用了 ${r.secs} 秒${r.cut ? "，太长只用了前面" : ""}；听写的是“${r.text.slice(0, 40)}”）。` +
      "在上面列表里点 ▶ 听听，喜欢就点“用这个”。";
    res.className = "test-result ok";
    $("#vc-file").value = ""; $("#vc-name").value = ""; $("#vc-text").value = "";
  } catch (e) { res.textContent = e.message; res.className = "test-result neg"; }
  finally { btn.disabled = false; }
});

function updateVoiceForm() {
  const info = voiceInfo, s = info.settings;
  const sp = info.stt_providers.find((p) => p.id === $("#v-stt").value);
  const tp = info.tts_providers.find((p) => p.id === $("#v-tts").value);
  $("#v-stt-custom").hidden = sp.id !== "custom";
  $("#v-stt-key-field").hidden = sp.id === "local";
  renderLocalStt(sp.id === "local");
  $("#v-stt-key-hint").textContent = keyHint(sp.key_env) || (sp.needs_key ? "" : "不需要 Key 的接口可以留空。");
  const sl = $("#v-stt-key-link"); sl.hidden = !sp.key_url; if (sp.key_url) sl.href = sp.key_url;
  // 朗读模型：本机 VoxCPM2 才有“念得多细”和“做新声音”；硅基流动才有“用录音做声音”；要 Key / 自己填接口的才要“保存”
  const local = tp.id === "local", needsForm = tp.id === "custom" || !!(tp.key_env && !local && tp.id !== "edge");
  let note = (info.notes || {})[tp.id] || "";
  if (tp.key_env && tp.needs_key && !info.keys[tp.key_env]) note += " 还没填它的 Key：填在下面，点“保存”。";
  if (tp.id !== s.tts && !needsForm) note += " 在下面挑一个声音点“用这个”，就换成这个模型。";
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
  if (tp.id === "custom") $("#v-tts-voice-text").value = s.tts === "custom" ? (s.tts_voice || "") : "";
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
  if (st.ready) msg = "✓ 已经准备好：在这台电脑上识别，免费、不联网，说完一般零点几秒就出字。";
  else if (st.running) msg = (st.progress || "正在准备…") + "（准备好之前，如果填了硅基流动的 Key，会先用云端识别顶着）";
  else msg = (st.error ? st.error + " " : "") + `第一次用要下载识别模型（约 ${st.size_mb || 240} MB，只下一次）。`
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
let avatarTimer = null;

function renderAvatar(info) {
  const a = info.settings;
  $("#av-enabled").checked = a.enabled;
  if (document.activeElement?.closest?.("#avatar-card") == null) {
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

async function loadAvatar() {
  try { renderAvatar(await api("/api/avatar")); }
  catch (e) { $("#av-status").textContent = "读取 UE5 形象设置失败：" + e.message; }
  clearInterval(avatarTimer);
  avatarTimer = setInterval(async () => {
    if (!$("#view-settings").classList.contains("active")) { clearInterval(avatarTimer); return; }
    try { renderAvatar(await api("/api/avatar")); } catch (_) { /* 下次再试 */ }
  }, 2000);
}

function avatarBody() {
  const n = (sel) => { const v = $(sel).value.trim(); return v === "" ? null : Number(v); };
  return { enabled: $("#av-enabled").checked, host: $("#av-host").value.trim() || null, port: n("#av-port"),
    body_port: n("#av-body-port"),
    subject: $("#av-subject").value.trim() || null, lip_delay_ms: n("#av-delay"), head_motion: n("#av-head") };
}

function setAvatarResult(text, cls) { const r = $("#av-result"); r.textContent = text; r.className = "test-result " + cls; }

async function saveAvatar() {
  const info = await api("/api/avatar/settings", avatarBody());
  renderAvatar(info);
  return info;
}

$("#av-enabled").addEventListener("change", async () => {
  try { const info = await saveAvatar(); setAvatarResult(info.settings.enabled ? "已打开。" : "已关闭。", "ok"); }
  catch (e) { setAvatarResult(e.message, "neg"); }
});
$("#av-save").addEventListener("click", async () => {
  try { await saveAvatar(); setAvatarResult("已保存。", "ok"); } catch (e) { setAvatarResult(e.message, "neg"); }
});
$("#av-test").addEventListener("click", async () => {
  try {
    if (!$("#av-enabled").checked) { $("#av-enabled").checked = true; }
    await saveAvatar();
    renderAvatar(await api("/api/avatar/test", {}));
    setAvatarResult("她正在 UE 里笑着说一句话（大约 6 秒）。", "ok");
  } catch (e) { setAvatarResult(e.message, "neg"); }
});

// ---------------------------------------------------------------- 摄像头与 Windows Hello（camera.py、hello.py）

let camTimer = null, camInstalling = false;
const CAM_SOURCE = { rgb: "普通摄像头", ir: "红外摄像头" };

function minutesAgo(t) {
  const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60));
  return m < 1 ? "刚刚" : m < 60 ? `${m} 分钟前` : `${Math.round(m / 60)} 小时前`;
}

function renderCamera(info) {
  const c = info.settings, s = info.status, comp = info.components;
  $("#cam-enabled").checked = c.enabled;
  if (document.activeElement?.closest?.("#eyes-card") == null) {
    $("#cam-source").value = c.source; $("#cam-index").value = c.index; $("#cam-mirror").checked = c.mirror;
  }
  const missing = !comp.installed;
  $("#cam-install").hidden = !missing && !camInstalling;
  if (missing) $("#cam-install-text").textContent = "要用摄像头，先装摄像头组件（约 50 MB，只装一次）：";
  let text;
  if (!c.enabled) text = "没有打开。";
  else if (s.error) text = `摄像头没开起来：${s.error}`;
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

function renderHello(info) {
  $("#hello-enabled").checked = info.settings.enabled;
  $("#hello-status").textContent = (info.available ? "Windows Hello：" : "Windows Hello 用不了：") + info.reason +
    (info.settings.enabled ? "。已打开：重要操作前会弹出确认。" : "。");
}

async function loadEyes() {
  try { renderCamera(await api("/api/camera")); } catch (e) { $("#cam-status").textContent = "读取摄像头设置失败：" + e.message; }
  try { renderHello(await api("/api/hello")); } catch (e) { $("#hello-status").textContent = "读取 Windows Hello 状态失败：" + e.message; }
  clearInterval(camTimer);
  camTimer = setInterval(async () => {
    if (!$("#view-settings").classList.contains("active")) { clearInterval(camTimer); return; }
    try { renderCamera(await api("/api/camera")); } catch (_) { /* 下次再试 */ }
    if (!$("#cam-snap").hidden) peekCamera(true);
  }, 2000);
}

function camBody() {
  const idx = $("#cam-index").value.trim();
  return { enabled: $("#cam-enabled").checked, source: $("#cam-source").value, index: idx === "" ? null : Number(idx),
    mirror: $("#cam-mirror").checked };
}

function camResult(text, cls) { const r = $("#cam-result"); r.textContent = text; r.className = "test-result " + cls; }

async function saveCamera() {
  const info = await api("/api/camera/settings", camBody());
  renderCamera(info);
  return info;
}

async function peekCamera(quiet) {
  const img = $("#cam-snap");
  try {
    const r = await fetch("/api/camera/snapshot?t=" + Date.now());
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `出错了（${r.status}）`);
    const url = URL.createObjectURL(await r.blob());
    if (img.src.startsWith("blob:")) URL.revokeObjectURL(img.src);
    img.src = url; img.hidden = false;
    if (!quiet) camResult("绿框 = 找到你、正看着屏幕；橙框 = 找到你、没看屏幕。再点一次收起。", "ok");
  } catch (e) { img.hidden = true; if (!quiet) camResult(e.message, "neg"); }
}

$("#cam-enabled").addEventListener("change", async () => {
  try { const info = await saveCamera(); camResult(info.settings.enabled ? "已打开。" : "已关闭。", "ok"); if (!info.settings.enabled) $("#cam-snap").hidden = true; }
  catch (e) { camResult(e.message, "neg"); }
});
$("#cam-save").addEventListener("click", async () => {
  try { await saveCamera(); camResult("已保存。", "ok"); } catch (e) { camResult(e.message, "neg"); }
});
$("#cam-peek").addEventListener("click", async () => {
  if (!$("#cam-snap").hidden) { $("#cam-snap").hidden = true; camResult("", ""); return; }
  await peekCamera(false);
});
$("#cam-install-btn").addEventListener("click", async () => {
  if (camInstalling) return;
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
    if (!done) throw new Error("安装过程中连接断了，请再点一次“安装摄像头组件”。");
  } catch (e) { done = { ok: false, message: e.message }; }
  camInstalling = false;
  btn.disabled = false; btn.textContent = "安装摄像头组件";
  if (done.ok) { toast(done.message); await loadEyes(); }
  else { msg.textContent = done.message; msg.classList.add("neg"); }
});

function helloResult(text, cls) { const r = $("#hello-result"); r.textContent = text; r.className = "test-result " + cls; }
$("#hello-test").addEventListener("click", async () => {
  helloResult("请看 Windows Hello 弹出的窗口……", "");
  try { const r = await api("/api/hello/test", {}); renderHello(r); helloResult(r.ok ? "通过了：" + r.message : "没通过：" + r.message, r.ok ? "ok" : "neg"); }
  catch (e) { helloResult(e.message, "neg"); }
});
$("#hello-enabled").addEventListener("change", async (ev) => {
  const want = ev.target.checked;
  ev.target.checked = !want;          // 确认通过了才改
  helloResult("请看 Windows Hello 弹出的窗口……", "");
  try { renderHello(await api("/api/hello/settings", { enabled: want })); helloResult(want ? "已打开。" : "已关闭。", "ok"); }
  catch (e) { helloResult(e.message, "neg"); }
});

async function loadVoice() {
  try { voiceInfo = await api("/api/voice"); renderVoiceForm(); }
  catch (e) { $("#v-result").textContent = "读取语音设置失败：" + e.message; $("#v-result").className = "test-result neg"; }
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

function setVoiceResult(text, cls) { const r = $("#v-result"); r.textContent = text; r.className = "test-result " + cls; }

async function saveVoice() {
  const r = await api("/api/voice/settings", ttsFormBody());
  voiceInfo = r.voice; renderVoiceForm();
  return r.voice;
}

$("#v-stt").addEventListener("change", () => updateVoiceForm());
$("#v-tts").addEventListener("change", () => updateVoiceForm());
$("#v-stt-save").addEventListener("click", async () => {
  const res = $("#v-stt-result");
  try {
    const r = await api("/api/voice/settings", settingsBody({
      stt: $("#v-stt").value, stt_base_url: $("#v-stt-url").value.trim(), stt_model: $("#v-stt-model").value.trim(),
      stt_key: $("#v-stt-key").value.trim(),
    }));
    voiceInfo = r.voice; renderVoiceForm();
    const p = r.voice.problems.find((x) => x.includes("识别"));
    res.textContent = p ? "已保存。还差一步：" + p : "已保存。"; res.className = "test-result " + (p ? "warn" : "ok");
  } catch (e) { res.textContent = e.message; res.className = "test-result neg"; }
});
$("#v-save").addEventListener("click", async () => {
  try {
    const info = await saveVoice();
    if (info.problems.length) setVoiceResult("已保存。还差一步：" + info.problems[0], "warn");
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
      throw new Error(msg);
    }
    const url = URL.createObjectURL(await r.blob());
    const a = new Audio(url);
    a.onended = () => URL.revokeObjectURL(url);
    await a.play().catch(() => {});
    setVoiceResult("正在播放试听（设置已保存）。", "ok");
  } catch (e) { setVoiceResult(e.message, "neg"); }
  finally { btn.disabled = false; }
});
let voiceInstalling = false;
$("#voice-install-btn").addEventListener("click", async () => {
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
    if (!done) throw new Error("安装过程中连接断了，请再点一次“安装语音组件”。");
  } catch (e) { done = { ok: false, message: e.message }; }
  voiceInstalling = false;
  btn.disabled = false; btn.textContent = "安装语音组件";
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
const STATS_KEY = "yuandai-stats";   // 显示写字速度，默认开
const THEME_KEY = "yuandai-theme", CALM_KEY = "yuandai-calm", HOME_KEY = "yuandai-home", MODE_KEY = "yuandai-mode";
function lsGet(k, d) { try { return localStorage.getItem(k) ?? d; } catch (_) { return d; } }
function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (_) { /* 存不了就算了 */ } saveUiPrefsSoon(); }
// 界面偏好也跟着账号走（12-04 他：“我设置过的所有设置都同步到我账号”）：浏览器里存的 yuandai-* / yd-* 也存一份到远黛的数据目录，
// 云端账号会带上它（cloud_settings.py 的“界面偏好”）。换电脑登录后这边发现服务器上的比浏览器里的新，就套上并刷新一次页面。
let uiPrefsTimer = 0, uiPrefsSeen = 0;
function uiPrefsNow() {
  const out = {};
  try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (/^(yuandai-|yd-)/.test(k) && k !== "yd-prefs-at") out[k] = localStorage.getItem(k); } } catch (_) { /* 无痕模式 */ }
  return out;
}
function saveUiPrefsSoon() {
  clearTimeout(uiPrefsTimer);
  uiPrefsTimer = setTimeout(async () => {
    try {
      const r = await api("/api/ui-prefs", { prefs: uiPrefsNow() });
      if (r && r.at) localStorage.setItem("yd-prefs-at", String(r.at));
    } catch (_) { /* 下次再存 */ }
  }, 1500);
}
async function loadUiPrefs() {
  let d;
  try { d = await api("/api/ui-prefs"); } catch (_) { return; }
  const mine = uiPrefsNow(), seen = Number(lsGet("yd-prefs-at", "0")) || 0;
  if (!d || !d.at || !d.prefs) { if (Object.keys(mine).length) saveUiPrefsSoon(); return; }
  if (d.at <= seen) { if (JSON.stringify(mine) !== JSON.stringify(d.prefs)) saveUiPrefsSoon(); return; }   // 浏览器里的更新：存上去
  let changed = false;
  try {
    for (const [k, v] of Object.entries(d.prefs)) if (localStorage.getItem(k) !== v) { localStorage.setItem(k, v); changed = true; }
    localStorage.setItem("yd-prefs-at", String(d.at));
  } catch (_) { return; }
  if (changed) location.reload();               // 天色、首页、沉浸模式这些在页面一开始就读了：刷新一次才全部换上
}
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
  root.classList.toggle("no-stats", lsGet(STATS_KEY, "1") === "0");
  if (presenceInfo) renderPresence(presenceInfo);    // 房间图也跟着白天 / 晚上换
}
setInterval(applyTheme, 60000);
applyTheme();

function fillAppearance() {
  const pick = (name, v) => document.querySelectorAll(`input[name="${name}"]`).forEach((i) => { i.checked = i.value === v; });
  pick("ui-theme", lsGet(THEME_KEY, "auto"));
  pick("ui-home", lsGet(HOME_KEY, "last"));
  $("#ui-calm").checked = lsGet(CALM_KEY, "0") === "1";
  $("#ui-stats").checked = lsGet(STATS_KEY, "1") !== "0";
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
$("#ui-stats").addEventListener("change", (e) => { lsSet(STATS_KEY, e.target.checked ? "1" : "0"); applyTheme(); });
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
  if (mode === "chat") scrollDown(true);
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
  bar.style.setProperty("--sgrp-w", active.offsetWidth + "px");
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
  const top = e.clientY < TOP_ZONE;
  if (top !== peek.top) { peek.top = top; updatePeek(); }
  const zone = e.clientY > innerHeight - 170 && Math.abs(e.clientX - innerWidth / 2) < Math.min(440, innerWidth / 2);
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
    where = `在${roomName}` + (doing ? ` · ${doing}` : "");
  } else if (info.error) {
    where = "在线";
  }
  $("#presence-where").textContent = where;
  $("#presence").title = where + "（点一下看着她）";
  $("#presence-orb").classList.toggle("busy", running);
  $("#presence").classList.toggle("busy", !!(running || (s && s.thinking)));   // 她在想：左上角那颗小星呼吸变快
  $("#stage").dataset.room = room;                   // 守夜时窗外的星只在这间房的窗户那块闪
  applyIcon(themeNow());                             // 图标跟着她：想事情 / 睡着
  const img = roomImage(room);
  const bg = `url("${img}")`;
  if ($("#stage-img").dataset.src !== img) { $("#stage-img").dataset.src = img; $("#stage-img").style.backgroundImage = bg; }
  $("#stage-room").textContent = s ? `${roomName}${doing ? " · " + doing : ""}` : "";
  if (document.body.dataset.view === "room") renderRoomSheet();     // 开着“房间和时间”时她走动了：跟着换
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
      const p1 = el("p"); p1.append(el("span", "", "和你聊、帮你做事"), el("b", "", `${sm.today.calls || 0} 次`));
      mini.append(p1);
    }
  } catch (_) { /* 没有记录也没关系 */ } finally { costBusy = false; }
}

// ================================================================ 以前的对话（左边栏）
let currentChat = "";
function agoText(t) {
  const d = new Date(t * 1000), now = new Date();
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
  const days = Math.floor((now - d) / 86400000);
  return days < 7 ? `${Math.max(1, days)} 天前` : `${d.getMonth() + 1}/${d.getDate()}`;
}
async function loadChats() {
  let r;
  try { r = await api("/api/chats"); } catch (_) { return; }
  currentChat = r.current || currentChat;
  const box = $("#history-list");
  box.innerHTML = "";
  if (!r.chats.length) { box.append(el("div", "history-empty", "暂无历史对话")); return; }
  for (const c of r.chats) {
    const item = el("div", "history-item" + (c.id === currentChat ? " current" : ""));
    const open = el("button", "h-open");
    open.type = "button";
    open.title = c.title;
    open.append(el("span", "h-title", c.title), el("small", "", agoText(c.updated)));
    open.addEventListener("click", () => openChat(c.id));
    const del = el("button", "h-del", "×");
    del.type = "button";
    del.title = "删掉这段对话";
    del.setAttribute("aria-label", "删掉这段对话：" + c.title);
    del.addEventListener("click", (e) => { e.stopPropagation(); deleteChat(c); });
    item.append(open, del);
    box.append(item);
  }
}
async function openChat(id) {
  if (running && id === currentChat) { showView("chat"); return; }
  if (!await stopFirst()) return;
  if (id === currentChat) { showView("chat"); return; }
  try {
    await api(`/api/chats/${encodeURIComponent(id)}/open`, {});
    clearMessages();
    await loadHistory();
    showView("chat");
    loadChats();
  } catch (e) { toast(e.message, true); }
}
async function deleteChat(c) {
  if (!confirm(`删除对话“${c.title}”？此操作不可恢复，记忆不受影响。`)) return;
  if (c.id === currentChat && !await stopFirst()) return;
  try {
    const r = await api(`/api/chats/${encodeURIComponent(c.id)}/delete`, {});
    if (c.id === currentChat) { clearMessages(); currentChat = r.current; }
    loadChats();
  } catch (e) { toast(e.message, true); }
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
let needsOpen = false;
function needKey(n) { return `${n.venture}/${n.id}`; }
// 设置同步冲突（cloud_settings.py ASK_ON_CONFLICT）：Key、外部服务、平台在两台电脑上都改过，等他点一下用哪份。
// 也放在“要你做的事”里：平时不出现，只有冲突时才有一行、两个按钮
function syncAskHtml(a) {
  const when = (t) => (t ? fmtTime(t) : "");
  return `
    <div class="need" data-ask="${escapeHtml(a.name)}">
      <small>设置同步</small>
      <b>${escapeHtml(a.label)}在两台电脑上都改过，用哪一份？</b>
      <small>这台电脑${a.local_at ? `：${when(a.local_at)} 改的` : ""}；云端${a.device ? `（${escapeHtml(a.device)}）` : ""}${a.cloud_at ? `：${when(a.cloud_at)} 改的` : ""}。没选的那份会先备份。</small>
      <div class="need-actions">
        <button class="primary ask-keep" data-keep="local">用这台电脑的</button>
        <button class="ask-keep" data-keep="cloud">用云端的</button>
      </div>
    </div>`;
}
async function loadNeeds() {
  let r, asks = [];
  try { r = await api("/api/ventures/needs"); } catch (_) { return; }
  try { asks = (await api("/api/pi/settings/asks")).items || []; } catch (_) { /* 没登录云端：没有冲突 */ }
  const items = r.items || [];
  const total = items.length + asks.length;
  $("#needs-card").hidden = !total;
  if (!total) return;
  if (items.some((n) => !needsSeen.has(needKey(n))) || asks.some((a) => !needsSeen.has("ask/" + a.name + "/" + a.cloud_at))) needsOpen = true;     // 有新的：自己展开
  $("#needs-count").textContent = String(total);
  const list = $("#needs-list");
  list.hidden = !needsOpen;
  if (list.contains(document.activeElement)) return;                       // 他正在写回复：先不刷新
  list.innerHTML = asks.map(syncAskHtml).join("") + items.map((n) => `
    <div class="need" data-v="${escapeHtml(n.venture)}" data-n="${escapeHtml(n.id)}">
      <small>${escapeHtml(n.title)}${n.minutes ? ` · 大概 ${n.minutes} 分钟` : ""}</small>
      <b>${escapeHtml(n.what)}</b>
      ${n.why ? `<small>${escapeHtml(n.why)}</small>` : ""}
      <input type="text" placeholder="${n.url ? "想跟她说的（可以不写）" : "回复她"}">
      <div class="need-actions">
        ${n.url ? `<button class="primary need-go">现在去做</button>` : ""}
        <button class="${n.url ? "" : "primary "}need-done">${n.url ? "做好了" : "回复她"}</button>
      </div>
    </div>`).join("");
  items.forEach((n) => needsSeen.add(needKey(n)));
  asks.forEach((a) => needsSeen.add("ask/" + a.name + "/" + a.cloud_at));
  localStorage.setItem("needsSeen", JSON.stringify([...needsSeen].slice(-200)));
}
$("#needs-head").addEventListener("click", () => { needsOpen = !needsOpen; $("#needs-list").hidden = !needsOpen; });
$("#needs-list").addEventListener("click", async (e) => {
  const btn = e.target.closest("button");
  const box = e.target.closest(".need");
  if (!btn || !box) return;
  if (box.dataset.ask) {
    btn.disabled = true;
    try {
      await postJson("/api/pi/settings/resolve", { name: box.dataset.ask, keep: btn.dataset.keep });
      toast(btn.dataset.keep === "local" ? "已用这台电脑的，云端也换成了这份" : "已用云端的，这台电脑原来的那份已备份");
      box.remove();
      loadNeeds();
    } catch (err) { toast(err.message, true); btn.disabled = false; }
    return;
  }
  const body = { venture: box.dataset.v, need: box.dataset.n, text: box.querySelector("input").value.trim() };
  const label = btn.textContent;
  btn.disabled = true;
  try {
    if (btn.classList.contains("need-go")) {
      btn.textContent = "正在打开…";
      await postJson("/api/ventures/needs/open", body);
      toast("已打开她的浏览器。请完成注册、登录或验证码，然后点“做好了”。");
    } else {
      if (!box.querySelector(".need-go") && !body.text) { hintToast("先写一句回复"); return; }
      const r = await postJson("/api/ventures/needs/done", body);
      toast(r.message || "记下了");
      box.remove();
      loadNeeds();
    }
  } catch (err) { toast(err.message, true); }
  finally { btn.disabled = false; btn.textContent = label; }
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
  const ok = await step("远黛的状态", loadState);
  loadPresence(); loadTaskBadge(); loadPlatforms(); loadNeeds();
  step("以前的对话列表", loadChats);
  await step("这次对话", loadHistory);
  pollFeed();
  if (!ok) return;
  if (state.interrupted && state.interrupted.length) {
    toast(`${state.interrupted.length} 个任务上次未完成，可在“任务”页继续`);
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
function renderPI(d) {
  piInfo = d;
  const status = $("#pi-status");
  let text, cls;
  if (d.signed_in) {
    const waiting = d.pending + d.tasks_unsent;
    text = `已登录 ${d.email || ""}。` + (d.last_error ? `同步没成功：${d.last_error}` :
      d.syncing ? "正在同步…" : waiting ? `待同步：${d.pending} 条记忆，${d.tasks_unsent} 个任务` :
      `全部已同步${d.last_sync ? `（${piAgo(d.last_sync)}）` : ""}。`);
    cls = d.last_error ? "neg" : "ok";
  } else if (d.key_builtin) {
    text = d.active ? `未登录。${d.pending} 条记忆暂存本机，登录后自动同步。`
      : "登录你的账号就行。换了电脑的话，登录后设置、API Key、账本会自动恢复成上次的样子。";
    cls = d.active ? "warn" : "";
  } else if (d.active) {
    text = `未登录。${d.pending} 条记忆暂存本机，登录后自动同步。`; cls = "warn";
  } else if (!d.key_saved) {
    text = "还没有开启。现在记忆只存在这台电脑上。按下面的步骤开启（大约 3 分钟）。"; cls = "";
  } else {
    text = "Key 已保存。下一步：注册或登录。登录后，这台电脑上原有的记忆会搬到云端（原文件留一份只读备份）。"; cls = "";
  }
  if (d.migration && d.migration.at && d.signed_in) text += ` 第一次登录时搬上去 ${d.migration.memories} 条原有记忆${d.migration.backup ? `，备份在 data/pi/backup/${d.migration.backup}` : ""}。`;
  status.textContent = text; status.className = "pi-status " + cls;
  $("#pi-setup").hidden = d.signed_in;
  $("#pi-key-how").open = !d.key_saved;
  // 12-04 起 Key 写在程序里（默认项目）：Key 这一步收起来，只给要换别的项目的人
  $("#pi-key-summary").textContent = d.key_builtin ? "用别的 Supabase 项目（一般不用管）" : "第一步：填 Publishable key（只要填一次）";
  $("#pi-key-hint").hidden = !!d.key_builtin;
  const ss = d.settings_sync, line = $("#pi-settings");
  if (d.signed_in && ss) {
    const done = ss.items.filter((x) => x.synced).map((x) => x.label);
    let t = done.length ? `也同步了：${done.join("、")}。` : "设置还在等第一次同步。";
    if (ss.restored && ss.restored.length && ss.restored_at) t += ` ${piAgo(ss.restored_at)}从云端恢复了：${ss.restored.join("、")}。`;
    if (ss.asks && ss.asks.length) t += ` ${ss.asks.map((a) => a.label).join("、")}在两台电脑上都改过，还没生效，到右上角“要你做的事”里选用哪份。`;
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
  catch (e) { $("#pi-status").textContent = "读取云端账号状态失败：" + e.message; }
}
async function piDo(btn, resultId, fn) {
  btn.disabled = true; piResult(resultId, "请稍候…", "");
  try { await fn(); } catch (e) { piResult(resultId, e.message, "neg"); }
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
  if (d.confirm) piResult("#pi-login-result", "确认邮件已发出：打开邮箱（也看看垃圾邮件），点邮件里的链接，然后回到这里点“登录”。", "ok");
  else { piResult("#pi-login-result", "", ""); toast("已注册并登录"); }
}));
$("#pi-sync").addEventListener("click", (e) => piDo(e.currentTarget, "#pi-sync-result", async () => {
  const d = await api("/api/pi/sync", {});
  ++piReq; renderPI(d);
  piResult("#pi-sync-result", d.last_error ? "" : "已同步", d.last_error ? "" : "ok");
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
let brainFilled = false;
function brainFact(label, value) {
  const row = el("div", "brain-fact");
  row.append(el("span", "hint", label), el("b", "", value));
  return row;
}
function renderBrain(b) {
  const c = b.conf || {};
  $("#brain-enabled").checked = !!c.enabled;
  // 没开的时候只摆开关：“你能等多久”、想不想、自己指定、运行记录都是开了以后才有用的（12-04 他说这页东西多、不知道干嘛的）
  $("#brain-card").classList.toggle("off", !c.enabled);
  if (!brainFilled) {             // 只在第一次填表：之后刷新状态不覆盖他正在改的
    $("#brain-gguf").value = c.gguf || "";
    $("#brain-engine").value = c.engine || "";
    $("#brain-thinking").value = b.thinking || "auto";
    $("#brain-mtp").checked = c.mtp !== false;
    $("#brain-vision").checked = c.vision !== false;
    $("#brain-yield").checked = c.yield_to_heavy !== false;
    $("#brain-extra").value = c.extra || "";
    brainFilled = true;
  }
  $("#brain-status").dataset.state = b.status;
  $("#brain-state").textContent = b.status_text || b.status;
  $("#brain-error").textContent = b.note || b.error || "";
  // 开着就显示“等了多久”：只放“正在加载模型”五个字，他分不清是半分钟还是半小时
  if (!b.note && !b.error && b.status === "starting" && b.doing && b.doing.what === "开模型" && b.doing.secs != null) {
    $("#brain-error").textContent = `已开了 ${fmtWait(b.doing.secs)}：读 20 多 GB 的盘比较慢；15 分钟还没开好就会停下来说原因（运行记录在下面）`;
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
  if (b.broken) add("warn", "答不对", `换了稳妥设置自检还是答不对（${b.broken}），多半是显卡驱动或引擎的问题，先用云端模型更稳`);
  else if (st && !st.ok) add("warn", "自检", "没过：" + (st.wrong || []).join("；") + "，已经自己换了设置");
  if (b.glitches) add("warn", "重复回答", `今天有 ${b.glitches} 次把上一句又说了一遍，她已经重新问过、换了更稳的设置`);
  add("warn", "显存", b.memory);
  const sl = b.slow || {};
  if (b.too_slow && sl.next) add("warn", "要换模型", (b.prefer === "speed" ? `现在一句约 ${Math.round(sl.turn || 0)} 秒` : `现在每秒只写 ${fmtTps(sl.write || 0)} tok，不到 10`) + `，她会换 ${sl.next} 试试`);
  const lag = b.lag;
  if (b.under && lag && lag.ideal) add("warn", "比该有的慢", `按模型放的位置应该每秒写 ${Math.round(lag.ideal * 0.6)}–${Math.round(lag.ideal)} tok，` +
    `实际 ${Math.round(lag.real)}。多半是设置的问题，她会在你离开时一样样试`);
  const cu = b.checkup || {};
  // 体检里和上面显卡、内存条重复的（谁占了多少、空着多少）不再写
  const dupHw = /^(别的程序占着显存|开模型时别的程序占了|内存只空着|模型实际在显卡里)|这是她自己的/;
  const found = (cu.found || []).filter((x) => !dupHw.test(x));
  if (found.length) add("warn", "体检发现", found.join("；"));
  if ((cu.todo || []).length) add("warn", "你可以做的", cu.todo.join("；"));
  // 2. 为什么这样跑
  const best = (b.models || []).find(r => r.using);
  add("why", "为什么用它", best && best.why);
  add("why", "MTP", b.mtp_reason);
  add("why", "思考", "除了打招呼、应一声这类闲聊，都先想完整再答；想多久不设上限，想的过程边想边显示，嫌久可以随时停");
  const pf = b.profile || {}, pl = b.placement || {};
  if (b.profile && (pf.safe || pf.parallel === 1)) add("why", pf.safe ? "稳妥模式" : "只开一路", pf.safe
    ? "自检发现回答不对后换的：只开一路、缓存不压缩，慢一点但答得对"
    : "同一时间只算一件事：后台的事排在聊天后面，不和你抢");
  if (pl.ctx) add("why", "上下文", `开了 ${Math.round(pl.ctx / 1024)}K` + (pf.ctx ? "：模型放不下显卡，按她实际会发的长度开，省下的显存放模型" : ""));
  if (pl.splits > 20) add("why", "计算分段", `拆成 ${pl.splits} 段，偏多：有的计算显卡做不了，落到了 CPU 上`);
  // 3. 读过的能不能接着用（每句要不要从头读）
  const ct = b.chat_turns || {};
  if (ct.reread) add("read", "接着读", ct.reread.say + (ct.reread.big ? `（每次约新读 ${ct.reread.big_read} 个 token）` : ""));
  if (ct.cold) add("read", "刚开的第一句", `${fmtWait(ct.cold.secs)}：引擎刚开，要把说明和对话整段读一遍（${fmtTok(ct.cold.read_n)} token），后面就接着用`);
  const slot = b.slot || {};
  if (slot.off) add("read", "聊天存档", "这个引擎存不了，被挤掉时只能从头读");
  else if (slot.saves || slot.restores) add("read", "聊天存档", `聊天被检查、后台的事挤掉前存到硬盘：存了 ${slot.saves || 0} 次，读回来 ${slot.restores || 0} 次`);
  // 4. 她自己做的
  if (b.tuning && b.note) add("did", "正在试", b.note);
  else if (b.idle_why) add("did", (b.away || []).length ? "现在没在试" : "还没试", b.idle_why);
  const plan = b.plan || {};
  if ((plan.steps || []).length) add("did", "还要试的", plan.steps.map((x) => `${x.what}（约 ${x.min} 分钟）`).join("；") + `，一共约 ${plan.min} 分钟（你离开 5 分钟后她才试，回来就停，试过的都记着）`);
  add("did", "换了模型", b.switched);
  add("did", "上次留下的", b.leftover);
  const ad = b.advice;
  if (ad && (ad.diagnosis || (ad.results || []).length)) {
    const when = ad.at ? new Date(ad.at * 1000).toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }) : "";
    add("did", "她想的办法", `${when} ${ad.problem || ""}：${ad.diagnosis || "没想出来"}`
      + ((ad.results || []).length ? `。做了：${ad.results.join("；")}` : "") + (ad.tell_him ? `。${ad.tell_him}` : ""));
  }
  const ver = [b.engine_label ? (/^b\d/.test(b.engine_label) ? `llama.cpp ${b.engine_label}` : b.engine_label) : b.engine_build ? `llama.cpp b${b.engine_build}` : "", st && st.ok ? (st.error ? `自检没做完（${st.error}）` : "自检通过") : ""].filter(Boolean);
  add("did", "引擎", ver.join(" · "));
  [["warn", "要注意的"], ["why", "为什么这样跑"], ["read", "读过的能不能接着用"], ["did", "她自己做的"]].forEach(([g, title]) => {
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
  const cur = res.find((r) => sameProfile(r.profile, b.profile)) || res[0];
  const real = ct && ct.n && ct.write_s > 0;
  // 12-07 他：顶栏 15.1，这里却写“还没测过”。这个设置没有试过的记录时，和顶栏一样用聊天时记下的 / 实测的
  const sn = !real && !cur && b.speed_now && b.speed_now.write ? b.speed_now : null;
  const write = real ? ct.write_n / ct.write_s : cur ? cur.write : sn ? sn.write : 0;
  const read = ct && ct.read_s > 0 && ct.read_n ? ct.read_n / ct.read_s : cur ? cur.read : sn ? sn.read || 0 : 0;
  const tier = speedTier(write);
  const wsub = el("div", "s");
  if (tier) wsub.append(el("span", "spd-" + tier[0], tier[1]), document.createTextNode(real ? ` · 最近 ${ct.n} 句平均`
    : sn ? (b.speed_src === "live" ? " · 和你聊天时记下的" : " · 按聊天的长度实测") : realRes.length ? " · 按聊天的长度实测" : " · 短测（偏快）"));
  else wsub.textContent = "还没测过";
  const wnum = bdNum("写", tier ? `${fmtTps(write)}<small>tok/s</small>` : "—", tier && tier[0], wsub, true);
  if (tier) wnum.append(speedScale(write));
  nums.append(wnum);
  const turn = real ? ct.avg : cur ? cur.turn_work || cur.turn : sn ? sn.turn : null;
  const waitS = real && ct.read_s != null ? ct.read_s : null;
  // 12-06 他：“等了多久”看不懂：拆成读你的话用了多久、写用了多久
  nums.append(bdNum("回一句", turn ? fmtWait(turn) : "—", "", waitS != null
    ? `读 ${fmtWait(waitS)} · 写 ${fmtWait(Math.max(0, ct.write_s || turn - waitS))}`
    : real ? "" : turn ? (realRes.length || sn ? "按你们聊天一句的量算" : "短测估的，实际会慢") : ""));
  nums.append(bdNum("读", read ? `${Math.round(read)}<small>tok/s</small>` : "—", "", ct && ct.cache_n ? `前面 ${fmtTok(Math.round(ct.cache_n))} 个上次读过，直接接着用` : ""));
  const note = el("div", "bd-note hint", "token：模型读写的最小单位，约 1~1.5 个汉字。写 <10 慢 · 10–25 能用 · 25–50 流畅 · ≥50 快");
  nums.append(note);
  hwBars($("#bd-hw"), b.machine || {});
  brainDays($("#bd-days"), b.days || []);
  // 她试过的设置：按回一句要多久排（她就按这个挑），读、写各多快都写出来；回一句最快的、正在用的标出来
  const tries = $("#bd-tries");
  tries.innerHTML = "";
  tries.append(el("h4", "", "她试过的设置" + (realRes.length ? "（按聊天的长度实测）" : all.length ? "（短测，只用来比设置，实际聊天会慢）" : "")));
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
      const marks = [i === 0 ? "回一句最快" : "", using ? "在用" : ""].filter(Boolean);
      if (marks.length) t.firstChild.append(el("em", "", " " + marks.join(" · ")));
      tries.append(line);
    });
    // 写得最快的不是回一句最快的：说清楚为什么不用它
    const fw = res.slice(0, 6).reduce((a, r) => ((r.write || 0) > (a.write || 0) ? r : a), res[0]);
    if (fw !== res[0] && wk[0]) {
      tries.append(el("div", "bd-try-why hint", `为什么不用写得最快的“${profileName(fw.profile)}”？你们聊一句她要先读约 ${fmtTok(Math.round(wk[0]))} token（说明、记忆、前面的对话里新的部分），`
        + `再写约 ${Math.round(wk[1] || 0)} token。读占了大头：它读得慢，一句反而要 ${fmtWait(tw(fw))}，比回一句最快的多等 ${fmtWait(Math.max(0, tw(fw) - tw(res[0])))}。`));
    } else if (wk[0]) {
      tries.append(el("div", "bd-try-why hint", `“一句”按你们聊天的实际量算：先读约 ${fmtTok(Math.round(wk[0]))} token、再写约 ${Math.round(wk[1] || 0)} token`));
    }
  } else tries.append(el("div", "hint", b.tuning ? "正在试…" : "还没试：你离开 5 分钟以上时她会自己试"));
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
    head.append(el("i", "bd-pulse"), el("b", "", "她正在做：" + d.what));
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
  const blocks = [];
  (L.recent || []).forEach((f) => blocks.push(feedBlock(f, false)));
  if (L.feed) blocks.push(feedBlock(L.feed, true));
  if (L.log) {
    const lg = el("div", "fd-blk");
    lg.append(el("div", "fd-h", "▶ 引擎在开：运行记录"), el("div", "fd-log", L.log));
    blocks.push(lg);
  }
  feed.hidden = !blocks.length;
  feed.replaceChildren(...blocks);
  feed.scrollTop = atBottom ? feed.scrollHeight : keep;
}
function feedBlock(f, cur) {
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
  if (f.think) blk.append(el("div", "fd-think", "想：" + (cur ? f.think : clipTail(f.think, 160))));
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
  if (!has.length) { box.append(el("div", "hint", "和她用本地模型聊几句，这里就画出每天写得多快")); return; }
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
// 电脑上的模型：她用哪个、为什么不用别的；可以排除、也可以指定就用某一个
function renderBrainModels(b) {
  const list = b.models || [], box = $("#brain-models-box"), wrap = $("#brain-models");
  box.hidden = !list.length;
  if (!list.length) return;
  const c = b.conf || {}, ex = c.exclude || [];
  const using = list.find((m) => m.using);
  $("#brain-models-sum").textContent = `找到 ${list.length} 个` + (using ? ` · 在用 ${using.name}` : "") + (ex.length ? ` · 排除了 ${ex.length} 个` : "");
  wrap.innerHTML = "";
  list.forEach((m) => {
    const row = el("div", "brain-model");
    row.dataset.verdict = m.verdict;
    const nB = (x) => (x >= 10 ? Math.round(x) : x);
    // 查表的参数（Qwen4 的 n-gram 表之类）另写：不做计算、不进显卡，不算进参数量和能力（12-06：以前写成“56B（每次用 24B）”）
    const size = m.total ? `${m.counted ? "" : "估计"}${nB(m.total)}B 参数${m.active && m.active < m.total ? `（每次用 ${nB(m.active)}B）` : ""}`
      + (m.lookup ? `，另有 ${nB(m.lookup)}B 查表参数（不进显卡）` : "") : "";
    // 挑模型就按这个数（12-06 他：能力优先，每秒写 10 tok 左右就算能用）：没实测的写估计值。
    // 20 以下留一位小数：实测 9.6 以前写成“每秒写 10 tok — 备选：不到 10”
    const real = m.speed ? `${m.measured ? "实测" : "估计"}每秒写 ${m.speed >= 20 ? Math.round(m.speed) : String(+m.speed.toFixed(1))} tok` : "";
    const quant = m.quant ? `${m.quant} 量化${m.bpw ? `（每个参数约 ${m.bpw} 位，完整的是 16 位）` : ""}` : "";
    const tag = m.using ? "在用 · " : (m.verdict === "best" ? "她会用这个 · " : "");
    // 能力：考过题的写成绩，没考过的写明是估的（12-06 他：判断强弱可能不靠谱）
    const smart = m.exam ? `考题对了 ${m.exam.right}/${m.exam.n}` : (m.skill_src === "sibling" ? "能力按同一个模型考过的折算" : (m.ability && !["no", "bad", "excluded"].includes(m.verdict) ? "能力是估的（还没考）" : ""));
    row.append(el("b", "", m.name));
    const acts = el("div", "brain-model-acts");
    const pinned = c.gguf && c.gguf.toLowerCase() === m.path.toLowerCase();
    if (!["no", "bad", "excluded"].includes(m.verdict) && !pinned) {
      const use = el("button", "ghost small", "就用这个");
      use.type = "button";
      use.title = "不让她挑了，固定用这个（在“自己指定”里清空就恢复她自己挑）";
      use.addEventListener("click", () => { $("#brain-gguf").value = m.path; brainAction("/api/brain", { gguf: m.path }, "好，固定用这个"); });
      acts.append(use);
    }
    const lab = el("label", "switch-line"), cb = el("input");
    cb.type = "checkbox"; cb.checked = ex.some((x) => x.toLowerCase() === m.path.toLowerCase());
    cb.addEventListener("change", () => {
      const next = ex.filter((x) => x.toLowerCase() !== m.path.toLowerCase());
      if (cb.checked) next.push(m.path);
      brainAction("/api/brain", { exclude: next }, cb.checked ? "她不会再用这个" : "她又可以用这个了");
    });
    lab.append(cb, el("span", "", "不用"));
    acts.append(lab);
    row.append(acts);
    row.append(el("small", "hint", [tag + [size, quant, m.gb ? `${m.gb} GB` : "", m.mtp ? "带 MTP" : "", real, smart].filter(Boolean).join(" · "), m.why].filter(Boolean).join(" — ")));
    wrap.append(row);
  });
}
async function loadBrain() {
  try { renderBrain(await api("/api/brain")); } catch (e) { $("#brain-result").textContent = e.message; }
}
async function brainAction(path, body, okText) {
  const out = $("#brain-result");
  out.textContent = "…"; out.className = "test-result";
  try {
    renderBrain(await api(path, body === undefined ? {} : body));
    out.textContent = okText; out.className = "test-result ok";
    setTimeout(loadBrain, 1500);
  } catch (e) { out.textContent = e.message; out.className = "test-result err"; toast(e.message, true); }
}
$("#brain-enabled").addEventListener("change", async (e) => {
  const out = $("#brain-result");
  out.textContent = "…"; out.className = "test-result";
  try {
    const r = await api("/api/brain", { enabled: e.target.checked, thinking: $("#brain-thinking").value });
    renderBrain(r);
    const sb = r.switched_back;
    const msg = e.target.checked ? "打开了：她在准备"
      : sb ? `关掉了：已经帮你切回云端 ${sb.name} · ${sb.model}` : "关掉了（本来就不在用本机大脑）";
    out.textContent = msg; out.className = "test-result ok"; toast(msg);
    if (typeof loadState === "function") { await loadState(); if (typeof updateSwitcher === "function") updateSwitcher(); }
    setTimeout(loadBrain, 1500);
  } catch (er) { out.textContent = er.message; out.className = "test-result err"; toast(er.message, true); }
});
$("#brain-thinking").addEventListener("change", (e) => brainAction("/api/brain", { thinking: e.target.value }, "已保存"));
$("#brain-save").addEventListener("click", () => brainAction("/api/brain", {
  gguf: $("#brain-gguf").value.trim(), engine: $("#brain-engine").value.trim(), mtp: $("#brain-mtp").checked,
  vision: $("#brain-vision").checked, yield_to_heavy: $("#brain-yield").checked, extra: $("#brain-extra").value,
}, "已保存"));
$("#brain-restart").addEventListener("click", () => brainAction("/api/brain/restart", {}, "正在重新启动"));
$("#brain-retune").addEventListener("click", () => brainAction("/api/brain/retune", {}, "你离开 5 分钟以上时她会重新试"));
$("#brain-download").addEventListener("click", () => brainAction("/api/brain/engine", {}, "开始更新"));
$("#brain-get-model").addEventListener("click", () => brainAction("/api/brain/model", {}, "开始下载（可以关掉这页，下好她自己开）"));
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
$("#brain-gguf-list").addEventListener("change", (e) => { if (e.target.value) $("#brain-gguf").value = e.target.value; });

// ---------- 网络（net.py）：自己找代理、国内直连国外走代理、测一下各个网站
function renderNetwork(n) {
  $("#net-mode").value = n.mode || "auto";
  if (document.activeElement !== $("#net-proxy")) $("#net-proxy").value = n.manual || "";
  $("#net-proxy-field").hidden = $("#net-mode").value !== "manual";
  const dot = $("#net-status");
  if (n.mode === "off") {
    $("#net-state").textContent = "不用代理"; $("#net-source").textContent = "全部直连"; dot.dataset.state = "";
  } else if (n.proxy) {
    $("#net-state").textContent = "找到代理：" + n.proxy.replace(/^http:\/\//, "");
    $("#net-source").textContent = "（" + n.source + "）国外的网站走它，国内的直连"; dot.dataset.state = "ready";
  } else {
    $("#net-state").textContent = n.mode === "manual" ? "还没填代理" : "没找到代理";
    $("#net-source").textContent = "全部直连。国外网站连不上时：打开 Clash 等代理软件就行（不用 TUN），她两分钟内自己发现";
    dot.dataset.state = "yielded";
  }
}
// ================================================================ 模型组（设置 → 模型组；顶栏模型面板上面一排）
// 几个模型编成一组：日常对话用组时，同一段对话粘住同一个模型（对方的缓存还热），首字前出了问题悄悄换下一个；
// 换了不打扰他，这里看得到经过（最近 50 次）和各模型实测的情况。组跟着设置同步，测速和记录只在这台电脑上。
let mg = null;
const KIND_WORD = { main: "对话", background: "后台", coding: "做事", vision: "看图" };
async function loadGroups() {
  try { mg = await api("/api/model_groups"); } catch (e) { $("#mg-result").textContent = e.message; return; }
  renderGroups();
  loadRouteLog();
}
function mgSpeed(m) {
  const bits = [];
  if (m.ttft != null) bits.push(`首字 ${m.ttft} 秒`);
  if (m.tps) bits.push(`${Math.round(m.tps)} tok/秒`);
  return bits.join(" · ");
}
function mgMember(g, m, i) {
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
    w.type = "number"; w.min = 1; w.max = 1000; w.value = m.weight || 1; w.title = "比例：数越大，用得越多";
    w.addEventListener("change", () => { g.members[i].weight = Math.max(1, parseInt(w.value, 10) || 1); mgSave(g); });
    tools.append(w);
  }
  if (g.mode === "order" && i > 0) {
    const up = el("button", "ghost small", "↑"); up.type = "button"; up.title = "往前挪";
    up.addEventListener("click", () => { const [x] = g.members.splice(i, 1); g.members.splice(i - 1, 0, x); mgSave(g); });
    tools.append(up);
  }
  const rm = el("button", "ghost small", "×"); rm.type = "button"; rm.title = "从组里拿掉";
  rm.addEventListener("click", () => { g.members.splice(i, 1); mgSave(g); });
  tools.append(rm);
  row.append(tools);
  return row;
}
function renderGroups() {
  const now = $("#mg-now");
  now.innerHTML = "";
  if (mg.current) {
    now.append(el("span", "", "日常对话现在用组 "), el("b", "", mg.current.name), el("span", "hint", `（${mg.current.mode_text}，${mg.current.size} 个能用）`));
    const off = el("button", "link", "改回单个模型"); off.type = "button";
    off.addEventListener("click", () => mgUse(""));
    now.append(" ", off);
  } else {
    now.append(el("span", "hint", mg.groups.length ? "日常对话现在用单个模型。点一个组的“日常用这个组”换成组。" : "还没有组。用模板建一个最省事：她按实测挑成员，之后也按实测自己更新（你改过就不动）。"));
  }
  const tpl = $("#mg-tpl");
  tpl.innerHTML = "";
  for (const t of mg.templates) {
    const b = el("button", "ghost small", t.name); b.type = "button"; b.title = t.note;
    b.addEventListener("click", async () => {
      try { mg = await api("/api/model_groups/template", { template: t.id }); renderGroups(); toast(`建好了“${t.name}”组`); } catch (e) { toast(e.message, true); }
    });
    tpl.append(b);
  }
  const list = $("#mg-list");
  list.innerHTML = "";
  for (const g of mg.groups) {
    const box = el("div", "mg-group" + (mg.main_group === g.id ? " active" : ""));
    const head = el("div", "mg-head");
    const name = el("input", "mg-name"); name.value = g.name; name.maxLength = 30; name.title = "组名";
    name.addEventListener("change", () => { g.name = name.value.trim() || g.name; mgSave(g); });
    const mode = el("select", "mg-mode");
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
    g.members.forEach((m, i) => box.append(mgMember(g, m, i)));
    const have = new Set(g.members.map((m) => `${m.provider}\n${m.model}`));
    const cands = mg.candidates.filter((c) => !have.has(`${c.provider}\n${c.model}`));
    if (cands.length && g.members.length < 12) {
      const add = el("select", "mg-add");
      const first = el("option", "", "＋ 加一个模型…"); first.value = ""; add.append(first);
      cands.forEach((c, i) => { const o = el("option", "", `${c.model} · ${c.name}`); o.value = i; add.append(o); });
      add.addEventListener("change", () => {
        if (add.value === "") return;
        const c = cands[+add.value];
        g.members.push({ provider: c.provider, model: c.model, weight: 1 });
        mgSave(g);
      });
      box.append(add);
    } else if (!g.members.length) box.append(el("div", "hint", "组里还没有模型：先在顶栏收藏几个，或用一阵，这里就能加了。"));
    list.append(box);
  }
  $("#mg-auto-box").hidden = !mg.auto.length;
  const auto = $("#mg-auto");
  auto.innerHTML = "";
  for (const a of mg.auto) auto.append(el("div", "", `${a.model}：${a.members.join(" → ")}`));
  const table = $("#mg-models");
  table.innerHTML = "";
  $("#mg-models-empty").hidden = !!mg.models.length;
  table.hidden = !mg.models.length;
  if (mg.models.length) {
    const head = el("tr");
    ["模型", "首字", "每秒写", "成功", "次数", "档次", "现在"].forEach((t) => head.append(el("th", "", t)));
    table.append(head);
    for (const m of mg.models) {
      const tr = el("tr");
      const n = el("td"); n.append(el("b", "", m.model), el("span", "hint", ` ${m.provider || ""}${m.free ? " · 免费" : ""}`));
      tr.append(n, el("td", "", m.ttft != null ? `${m.ttft} 秒` : "—"), el("td", "", m.tps ? `${Math.round(m.tps)} tok` : "—"),
        el("td", "", m.ok_rate != null ? `${Math.round(m.ok_rate * 100)}%` : "—"), el("td", "", String(m.calls)),
        el("td", "", m.tier || "—"), el("td", m.skip ? "mg-skip" : "mg-ok", m.skip || "能用"));
      table.append(tr);
    }
  }
}
// 改了哪个组：整份存回去（他动过的组不再按模板自动更新）
async function mgSave(g, remove) {
  const groups = mg.groups.filter((x) => !(remove && x.id === g.id)).map((x) => ({
    id: x.id, name: x.name, mode: x.mode, ...(x === g ? {} : x.template ? { template: x.template } : {}),
    members: x.members.map((m) => ({ provider: m.provider, model: m.model, weight: m.weight || 1 })),
  }));
  try { mg = await api("/api/model_groups", { groups }); renderGroups(); $("#mg-result").textContent = ""; }
  catch (e) { $("#mg-result").textContent = e.message; $("#mg-result").className = "test-result err"; }
}
async function mgUse(id) {
  try {
    const r = await api("/api/model_groups/use", { id });
    mg = r; if ($("#mg-list")) renderGroups();
    state = await api("/api/state");
    updateSidebar(); updateSwitcher(); fillSettings();
    const g = id && mg.groups.find((x) => x.id === id);
    toast(r.applied === false ? `${AFTER_TURN}` : g ? `日常对话改用“${g.name}”组` : "改回单个模型");
  } catch (e) { toast(e.message, true); }
}
$("#mg-new").addEventListener("click", () => {
  if (!mg) return;
  mg.groups.push({ id: "", name: "我的组", mode: "order", members: [] });
  mgSave(mg.groups[mg.groups.length - 1]);
});
async function loadRouteLog() {
  const box = $("#mg-log");
  let r;
  try { r = await api("/api/model_groups/log"); } catch (e) { box.textContent = e.message; return; }
  box.innerHTML = "";
  if (!r.rows.length) { box.append(el("p", "hint", "还没有记录。")); return; }
  for (const row of r.rows) {
    const line = el("div", "mg-row" + (row.error ? " bad" : row.tried.length > 1 ? " swap" : ""));
    const top = el("div", "mg-row-top");
    top.append(el("span", "hint", agoText(row.t)), el("span", "mi-state none", KIND_WORD[row.kind] || row.kind));
    if (row.group) top.append(el("span", "mi-state none", `组 ${row.group}`));
    top.append(el("b", "", row.error ? "没答上" : row.used || ""));
    const bits = [];
    if (row.served) bits.push(`实际是 ${row.served}`);
    if (row.ttft != null) bits.push(`首字 ${row.ttft} 秒`);
    if (row.s != null) bits.push(`共 ${row.s} 秒`);
    if (row.continued) bits.push("中途断了，换一个接着写完");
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
// 顶栏模型面板：组放在最上面一排，一点就换成组
async function loadSwitchGroups() {
  const box = $("#switch-groups");
  let r;
  try { r = await api("/api/model_groups"); } catch (_) { box.hidden = true; return; }
  mg = r;
  box.innerHTML = "";
  box.hidden = !r.groups.length;
  if (!r.groups.length) return;
  box.append(el("span", "muted-note", "模型组"));
  for (const g of r.groups) {
    const b = el("button", "mchip" + (r.main_group === g.id ? " active" : ""), g.name);
    b.type = "button";
    const n = g.members.filter((m) => m.enabled).length;
    b.title = `${(r.modes.find((m) => m.id === g.mode) || {}).name || ""}：${g.members.map((m) => m.model).join("、") || "还没有模型"}（${n} 个能用）`;
    b.addEventListener("click", (e) => { e.stopPropagation(); if (r.main_group === g.id) return; closeSwitcher(); mgUse(g.id); });
    box.append(b);
  }
  const more = el("button", "link", "管理…"); more.type = "button";
  more.addEventListener("click", () => { closeSwitcher(); showView("settings", "groups"); });
  box.append(more);
}

async function loadNetwork() {
  try { renderNetwork(await api("/api/network")); } catch (e) { $("#net-result").textContent = e.message; const b = $("#net-state"); if (b && b.textContent === "正在看…") b.textContent = "没看到（接口没响应：" + e.message + "）"; }
}
function msText(v) { return v == null ? "连不上" : v < 1000 ? v + " 毫秒" : (v / 1000).toFixed(1) + " 秒"; }
$("#net-mode").addEventListener("change", () => { $("#net-proxy-field").hidden = $("#net-mode").value !== "manual"; });
$("#net-save").addEventListener("click", async () => {
  const out = $("#net-result");
  out.textContent = "…"; out.className = "test-result";
  try {
    renderNetwork(await api("/api/network", { mode: $("#net-mode").value, proxy: $("#net-proxy").value.trim() }));
    out.textContent = "已保存"; out.className = "test-result ok";
  } catch (e) { out.textContent = e.message; out.className = "test-result err"; }
});
$("#net-check").addEventListener("click", async () => {
  const out = $("#net-result"), table = $("#net-sites");
  out.textContent = "正在测（十来秒）…"; out.className = "test-result";
  try {
    const r = await api("/api/network/check", {});
    renderNetwork(r);
    table.innerHTML = "";
    const head = el("tr");
    ["网站", "直连", "走代理", "她会怎么走"].forEach((t) => head.append(el("th", "", t)));
    table.append(head);
    let bad = 0;
    r.sites.forEach((s) => {
      const tr = el("tr");
      const ok = s.route === "proxy" ? s.proxy != null : s.direct != null;
      if (!ok && s.direct == null && s.proxy == null) bad++;
      tr.append(el("td", "", s.name), el("td", s.direct == null ? "err" : "ok", msText(s.direct)),
        el("td", s.proxy == null ? "err" : "ok", r.proxy ? msText(s.proxy) : "—"),
        el("td", "", s.route === "proxy" ? "走代理" : "直连"));
      table.append(tr);
    });
    table.hidden = false;
    out.textContent = bad ? `${bad} 个网站两条路都连不上` : "都能连上"; out.className = "test-result " + (bad ? "err" : "ok");
  } catch (e) { out.textContent = e.message; out.className = "test-result err"; }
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
const WEEK = "日一二三四五六";
function letterDate() {
  const d = new Date();
  $("#letter-date").textContent = `${d.getMonth() + 1}月${d.getDate()}日 周${WEEK[d.getDay()]}`;
}
function applyLetterSide(side) {
  const left = side === "left";
  document.body.classList.toggle("letter-left", left);
  const b = $("#letter-side");
  b.title = left ? "放到右边" : "放到左边";
  b.setAttribute("aria-label", b.title);
}
function showHistory(on) {
  document.body.classList.toggle("history-open", !!on);
  $("#history-toggle").setAttribute("aria-expanded", on ? "true" : "false");
  if (on) loadChats();
}
applyLetterSide(lsGet(LETTER_SIDE_KEY, "right"));
letterDate();
$("#letter-side").addEventListener("click", () => {
  const side = document.body.classList.contains("letter-left") ? "right" : "left";
  lsSet(LETTER_SIDE_KEY, side);
  applyLetterSide(side);
});
$("#history-toggle").addEventListener("click", () => showHistory(!document.body.classList.contains("history-open")));
$("#letter-new").addEventListener("click", () => $("#new-chat").click());
$("#history-list").addEventListener("click", (e) => { if (e.target.closest(".h-open")) showHistory(false); });


// ================================================================ 曦光 H：房间和时间、Ctrl+K
// 房间和时间：她在哪个房间（她自己走动，这里只看不指挥——没有“叫她去卧室”这种假按钮）；
// 天色跟着钟点，也可以固定成一天四时里的一个（和设置 → 界面外观 → 天色是同一个）
const PERIOD_INFO = { night: ["守夜", "19–5 点"], day: ["破晓", "5–7·17–19 点"], morning: ["晨曦", "7–10 点"], noon: ["白昼", "10–17 点"] };
function renderRoomSheet() {
  const s = presenceInfo && presenceInfo.state;
  const here = (s && s.room) || "";
  const name = (r) => (presenceInfo && presenceInfo.rooms && presenceInfo.rooms[r]) || ROOM_NAMES[r] || r;
  const doing = $("#presence-where").textContent || "";
  $("#room-now").textContent = s ? doing.replace(/^在/, "她现在在") : "她的房间还没打开";
  const cards = $("#room-cards");
  cards.innerHTML = "";
  for (const r of Object.keys(ROOM_SHOTS).filter((k) => ROOM_SHOTS[k])) {
    const mine = r === here;
    const c = el(mine ? "button" : "div", "room-card" + (mine ? " here" : ""));
    c.style.backgroundImage = `url("${roomImage(r)}")`;
    const cap = el("span", "room-cap");
    cap.append(el("b", "", name(r)));
    if (mine) { cap.prepend(el("i", "xstar")); cap.append(el("small", "", "她在这儿")); }
    c.append(cap);
    if (mine) {
      c.type = "button";
      c.title = "回到她的房间";
      c.addEventListener("click", () => { showView("chat"); setMode("her"); });
    } else c.title = `${name(r)}：她现在不在这儿`;
    cards.append(c);
  }
  const pref = lsGet(THEME_KEY, "auto"), nowP = autoPeriod();
  const pick = $("#period-pick");
  pick.innerHTML = "";
  const opt = (v, label, sub, icon) => {
    const b = el("button", "period-opt" + (pref === v ? " on" : ""));
    b.type = "button"; b.setAttribute("role", "radio"); b.setAttribute("aria-checked", String(pref === v));
    if (icon) { const im = el("img"); im.src = `/static/icons/icon-${icon}-bare.svg`; im.alt = ""; b.append(im); }
    b.append(el("b", "", label), el("small", "", sub));
    b.addEventListener("click", () => setPeriodPref(v));
    pick.append(b);
  };
  opt("auto", "跟着时间", `现在是${PERIOD_INFO[nowP][0]}`, nowP);
  for (const [k, [n, t]] of Object.entries(PERIOD_INFO)) opt(k, n, t, k);
  loadOutings();
}

// ----- 她自己上网（outing.py）：看了什么、学会了什么（出处）、没学的为什么、跳过了什么
const OUTING_KIND = { news: "新闻", video: "视频", anime: "动漫", social: "社交网站", learn: "学东西", fun: "好玩的", other: "" };
function siteOf(u) { try { return new URL(u).hostname.replace(/^www\./, ""); } catch (_) { return ""; } }
function outingLink(u, label) {
  const a = el("a", "outing-src", label || siteOf(u) || u);
  a.href = u; a.target = "_blank"; a.rel = "noopener noreferrer";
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
  const head = r.status === "done" ? (r.did || r.wish || "上网逛了逛") : (r.status === "stopped" ? "你来了，她就没接着看"
    : "没去成：" + outingWhy(r.error) + (r.tries > 1 ? `（试了 ${r.tries} 次）` : ""));
  sum.append(el("span", "outing-did", head), when);
  if (learned) sum.append(el("b", "outing-badge", `学会 ${learned} 条`));
  card.append(sum);
  const sec = (title, items, fill) => {
    if (!items || !items.length) return;
    const box = el("div", "outing-sec");
    box.append(el("h4", "", title));
    const ul = el("ul");
    for (const it of items) { const li = el("li"); fill(li, it); ul.append(li); }
    box.append(ul); card.append(box);
  };
  sec("看了", r.seen, (li, it) => {
    if (OUTING_KIND[it.kind]) li.append(el("i", "outing-kind", OUTING_KIND[it.kind]));
    li.append(it.url ? outingLink(it.url, it.title || it.url) : el("span", "", it.title || ""));
    if (it.what) li.append(el("span", "outing-what", " — " + it.what));
  });
  sec("学会的（至少两个不同网站、原文对得上、又核对过一遍）", r.learned, (li, it) => {
    li.append(el("span", "", it.claim));
    const src = el("span", "outing-srcs");
    (it.sources || []).forEach((u) => src.append(outingLink(u)));
    li.append(src);
  });
  sec("没学的", r.dropped, (li, it) => { li.append(el("span", "", it.claim), el("span", "outing-why", "　" + it.why)); });
  sec("拿不准的", r.doubtful, (li, it) => { li.append(el("span", "", it.claim), el("span", "outing-why", "　" + it.why)); });
  sec("跳过的", r.skipped, (li, it) => { li.append(el("span", "", it.what), el("span", "outing-why", "　" + it.why)); });
  return card;
}
async function loadOutings() {
  let r;
  try { r = await api("/api/outings?limit=12"); } catch (_) { return; }
  try { const w = await api("/api/world"); $("#outing-on").checked = !w.settings || w.settings.outing !== false; } catch (_) { /* 读不到就不动 */ }
  const note = r.running ? "她正在上网……" : (r.wish ? `她想上网：${r.wish}` : "") + (r.waiting && !r.running ? `${r.wish ? "（" : ""}${r.waiting === "她没想上网" ? "现在没想上网" : r.waiting}${r.wish ? "）" : ""}` : "");
  $("#outing-note").textContent = `今天上了 ${r.today}/${r.per_day} 次` + (note ? " · " + note : "") + "。学会的东西在“记忆”里，不对可以否定。";
  const list = $("#outing-list");
  // 房间页每次她走动都会重画（renderRoomSheet）：内容没变就不动；变了也把点开的那几张留着开着（12-06 他：卡片打开过一会儿自己缩起来）
  const sig = JSON.stringify(r.records.slice(0, 8));
  if (list.dataset.sig === sig && list.childElementCount) { $("#outing-go").disabled = !!r.running; return; }
  list.dataset.sig = sig;
  const open = new Set([...list.querySelectorAll("details.outing[open]")].map((d) => d.dataset.t));
  list.innerHTML = "";
  for (const x of r.records.slice(0, 8)) { const c = renderOuting(x); if (open.has(String(x.t))) c.open = true; list.append(c); }
  if (!r.records.length) list.append(el("p", "hint", "还没有上网记录。"));
  $("#outing-go").disabled = !!r.running;
}
$("#outing-on").addEventListener("change", async (e) => {
  try { await api("/api/world/settings", { outing: e.target.checked }); loadOutings(); }
  catch (err) { toast(err.message, true); e.target.checked = !e.target.checked; }
});
$("#outing-go").addEventListener("click", async (e) => {
  e.currentTarget.disabled = true;
  try { await postJson("/api/outings/go", {}); toast("她去上网了，看完会回来"); }
  catch (err) { hintToast(err.message); }   // 服务器拦下来的原话（“手上有别的事”这类）是说明，不是程序出错
  setTimeout(loadOutings, 800);
});

// Ctrl+K：一个框找所有东西——常用的事、设置的每一页、以前的对话、她记得的。↑↓ 选，回车去，Esc 关
const pal = { items: [], shown: [], i: 0, chats: null, mems: null };
function palBase() {
  const go = (v, tab) => () => showView(v, tab);
  const items = [
    ["开个新对话", "常用", () => { showView("chat"); setMode("chat"); $("#new-chat").click(); }],
    ["打电话给她", "常用", () => { showView("chat"); setMode("her"); if (!voice.on) { voice.userHung = false; startVoice("", "palette"); } }],
    ["回到她的房间", "常用", () => { showView("chat"); setMode("her"); }],
    ["对话", "打开", () => { showView("chat"); setMode("chat"); }],
    ["记忆", "打开", go("memory")], ["任务", "打开", go("tasks")], ["房间", "打开", go("room")], ["设置", "打开", go("settings")],
    ["天色跟着时间", "天色", () => setPeriodPref("auto")],
    ...Object.entries(PERIOD_INFO).map(([k, [n]]) => [`天色一直${n}`, "天色", () => setPeriodPref(k)]),
  ];
  const groups = Object.fromEntries([...document.querySelectorAll(".set-group")].map((b) => [b.dataset.group, b.textContent.trim()]));
  for (const t of document.querySelectorAll(".set-tab")) {
    items.push([`${t.textContent.trim()}`, `设置 · ${groups[t.dataset.group] || ""}`, go("settings", t.dataset.tab)]);
  }
  return items;
}
function palFilter(q) {
  q = q.trim().toLowerCase();
  const words = q.split(/\s+/).filter(Boolean);
  const all = pal.items.concat(pal.chats || [], pal.mems || []);
  const hit = (it) => words.every((w) => (it[0] + " " + it[1]).toLowerCase().includes(w));
  pal.shown = (q ? all.filter(hit) : pal.items.concat((pal.chats || []).slice(0, 5))).slice(0, 40);
  pal.i = Math.min(pal.i, Math.max(0, pal.shown.length - 1));
  const list = $("#pal-list");
  list.innerHTML = "";
  if (!pal.shown.length) { list.append(el("div", "pal-empty", "没找到")); return; }
  pal.shown.forEach((it, k) => {
    const row = el("div", "pal-it" + (k === pal.i ? " on" : ""));
    row.setAttribute("role", "option"); row.setAttribute("aria-selected", String(k === pal.i)); row.id = "pal-o" + k;
    const t = el("span", "pal-t"); t.append(el("i", "xstar"), el("span", "", it[0]));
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
  $("#pal-input").setAttribute("aria-activedescendant", "pal-o" + pal.i);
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
  pal.items = palBase(); pal.i = 0;
  $("#pal-input").value = "";
  d.showModal();
  $("#pal-input").focus();
  palFilter("");
  // 以前的对话、她记得的：打开时取一次（没取到就只找常用的和设置）
  api("/api/chats").then((r) => {
    pal.chats = (r.chats || []).map((c) => [c.title, "以前的对话 · " + agoText(c.updated), () => { setMode("chat"); openChat(c.id); }]);
    if (d.open) palFilter($("#pal-input").value);
  }).catch(() => {});
  api("/api/memories").then((r) => {
    pal.mems = (r.memories || []).filter((m) => memState_(m) === "active").map((m) => [m.content.length > 60 ? m.content.slice(0, 60) + "…" : m.content,
      "记忆 · " + (MEMORY_KINDS[m.kind] || "其他"), () => { showView("memory"); memState.query = m.content.slice(0, 20); $("#mem-search").value = memState.query; renderMemoryPage(); }]);
    if (d.open) palFilter($("#pal-input").value);
  }).catch(() => {});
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
$("#pal").addEventListener("click", (e) => { if (e.target === $("#pal")) $("#pal").close(); });   // 点框外面关
window.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k") { e.preventDefault(); e.stopPropagation(); openPal(); }
}, true);

// 面板外框（.views）自己不滚，只有里面的页面滚：万一被“滚进视野”带着滚了（老内核不认 overflow: clip），马上放回去
$(".views").addEventListener("scroll", (e) => { if (e.target === $(".views") && $(".views").scrollTop) $(".views").scrollTop = 0; });
// 右上角那排按钮有多宽：量出来给顶栏留位置（模型按钮不压上去；按钮多了少了、字体缩放都跟着）
{
  const dock = $(".sidebar .nav-list");
  const setDock = () => document.documentElement.style.setProperty("--dock-w", Math.ceil(dock.getBoundingClientRect().width) + "px");
  if (window.ResizeObserver) new ResizeObserver(setDock).observe(dock);
  setDock();
}
