"use strict";

// ================================================================ 小工具
const $ = (sel) => document.querySelector(sel);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
};

async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const r = await fetch(path, opts);
  let data = {};
  try { data = await r.json(); } catch (_) { /* 非 JSON */ }
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : (data.detail ? JSON.stringify(data.detail) : `请求失败（${r.status}）`));
  return data;
}

let toastTimer;
function toast(text, isErr = false) {
  const t = $("#toast");
  t.textContent = text;
  t.className = "toast" + (isErr ? " err" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, isErr ? 6000 : 2800);
}

// ---------- 极简 Markdown（先转义再排版，不执行任何 HTML） ----------
function escapeHtml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
function inlineMd(s) {
  const codes = [];
  s = s.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  s = s.replace(/(^|[\s（(])(https?:\/\/[^\s<）)]+)/g, '$1<a href="$2" target="_blank" rel="noopener noreferrer">$2</a>');
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[+i]}</code>`);
}
function renderMarkdown(src) {
  const text = escapeHtml(src || "");
  const parts = text.split(/```[^\n]*\n?([\s\S]*?)```/g);
  let html = "";
  parts.forEach((part, idx) => {
    if (idx % 2 === 1) { html += `<pre><code>${part.replace(/\n$/, "")}</code></pre>`; return; }
    let list = null, para = [];
    const flushPara = () => { if (para.length) { html += `<p>${para.map(inlineMd).join("<br>")}</p>`; para = []; } };
    const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
    for (const line of part.split("\n")) {
      let m;
      if (!line.trim()) { flushPara(); closeList(); continue; }
      if ((m = line.match(/^(#{1,4})\s+(.*)$/))) { flushPara(); closeList(); const n = m[1].length; html += `<h${n}>${inlineMd(m[2])}</h${n}>`; continue; }
      if ((m = line.match(/^\s*[-*+]\s+(.*)$/))) { flushPara(); if (list !== "ul") { closeList(); html += "<ul>"; list = "ul"; } html += `<li>${inlineMd(m[1])}</li>`; continue; }
      if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) { flushPara(); if (list !== "ol") { closeList(); html += "<ol>"; list = "ol"; } html += `<li>${inlineMd(m[1])}</li>`; continue; }
      if ((m = line.match(/^&gt;\s?(.*)$/))) { flushPara(); closeList(); html += `<blockquote>${inlineMd(m[1])}</blockquote>`; continue; }
      closeList(); para.push(line);
    }
    flushPara(); closeList();
  });
  return html;
}

// ================================================================ 视图切换
function showView(name) {
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
  document.querySelectorAll(".nav").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  if (name === "memory") loadMemories();
  if (name === "ext") loadExtensions(true);
  if (name === "chat") $("#input").focus();
}
document.querySelectorAll(".nav").forEach((b) => b.addEventListener("click", () => showView(b.dataset.view)));
$("#model-status").addEventListener("click", () => showView("settings"));

// ================================================================ 状态 & 设置
let state = null;
let selectedProvider = null;

function providerById(id) { return state.providers.find((p) => p.id === id); }

function updateSidebar() {
  const s = state.settings;
  $("#model-name").textContent = state.configured ? s.model : "未设置，点这里设置";
  $("#model-dot").classList.toggle("ok", state.configured);
  updateSwitcher();
}

function renderProviders() {
  const cloud = $("#providers-cloud"), other = $("#providers-other");
  cloud.innerHTML = ""; other.innerHTML = "";
  for (const p of state.providers) {
    const b = el("button", "provider" + (p.id === selectedProvider ? " active" : ""));
    b.type = "button";
    b.append(el("b", "", p.name));
    const sub = p.group === "local" ? "不需要 Key" : p.id === "custom" ? "任何 OpenAI 兼容地址" : (p.key_saved ? `已保存 Key ${p.key_masked}` : "需要 Key");
    b.append(el("small", p.key_saved && p.group === "cloud" ? "saved" : "", sub));
    b.addEventListener("click", () => selectProvider(p.id, true));
    (p.group === "cloud" ? cloud : other).append(b);
  }
}

function selectProvider(id, userClicked) {
  selectedProvider = id;
  const p = providerById(id);
  renderProviders();
  const sameAsSaved = id === state.settings.provider;
  $("#f-base-url").value = sameAsSaved ? state.settings.base_url : p.base_url;
  $("#f-model").value = sameAsSaved ? state.settings.model : p.default_model;
  $("#f-api-key").value = "";
  settingsModels = [];
  $("#settings-models").hidden = true;
  $("#settings-model-search").value = "";
  $("#models-hint").textContent = ""; $("#models-hint").className = "hint";
  setTest("", "");
  const link = $("#key-link");
  link.hidden = !p.key_url;
  if (p.key_url) link.href = p.key_url;
  const keyHint = $("#key-hint");
  if (p.key_saved) {
    $("#f-api-key").placeholder = `已保存 ${p.key_masked}，留空表示不修改`;
    keyHint.textContent = "Key 只保存在你电脑上的 .env 文件里，不会上传或提交。";
  } else if (p.needs_key) {
    $("#f-api-key").placeholder = "把 Key 粘贴到这里";
    keyHint.textContent = "Key 只保存在你电脑上的 .env 文件里，不会上传或提交。";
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
  $("#f-working-dir").value = s.working_dir;
  $("#p-shell").checked = s.permissions.allow_shell;
  $("#p-read-out").checked = s.permissions.allow_read_outside_root;
  $("#p-write-out").checked = s.permissions.allow_write_outside_root;
  selectProvider(s.provider, false);
}

async function loadState() {
  state = await api("/api/state");
  updateSidebar();
  fillSettings();
  $("#welcome").hidden = state.configured;
  return state;
}

function probeBody() {
  return {
    provider: selectedProvider,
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
    const chatCount = r.models.filter((m) => m.kind === "chat").length;
    hint.textContent = r.models.length
      ? `找到 ${r.models.length} 个模型（${chatCount} 个可以聊天${r.models.length > chatCount ? "，其余放在列表最下面" : ""}），点一个即可选中。`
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
let settingsModels = [];

// 统一成 {id, kind, tools, name}：旧版后台返回的是纯字符串列表，也能正常显示
function normalizeModels(list) {
  return (list || []).map((m) => (typeof m === "string" ? { id: m, kind: "chat", tools: null } : m))
    .filter((m) => m && typeof m.id === "string" && m.id)
    .map((m) => ({ ...m, kind: m.kind || "chat" }));
}

function modelItem(m, current, onPick, sub) {
  const b = el("button", "model-item" + (m.id === current ? " current" : ""));
  b.type = "button";
  const main = el("span", "mi-main", m.id);
  if (sub || m.name) main.append(el("span", "mi-sub", sub || m.name));
  b.append(main);
  if (m.tools === false) b.append(el("span", "mi-badge", "不支持工具"));
  if (m.id === current) b.append(el("span", "mi-check", "✓"));
  b.addEventListener("click", () => onPick(m));
  return b;
}

function renderModelList(container, models, { current, filter, onPick, emptyText }) {
  container.innerHTML = "";
  const q = (filter || "").trim().toLowerCase();
  const match = (m) => !q || m.id.toLowerCase().includes(q) || (m.name || "").toLowerCase().includes(q);
  const chat = models.filter((m) => m.kind === "chat" && match(m));
  const other = models.filter((m) => m.kind !== "chat" && match(m));
  if (!chat.length && !other.length) {
    container.append(el("div", "list-note", q ? `没有名字里包含“${filter.trim()}”的模型` : (emptyText || "没有模型")));
    return;
  }
  chat.forEach((m) => container.append(modelItem(m, current, onPick)));
  if (other.length) {
    const d = el("details", "other-models");
    if (!chat.length || q) d.open = true;
    d.append(el("summary", "", `其他类型（${other.length} 个，画图、向量、语音等，通常不能用来聊天）`));
    other.forEach((m) => d.append(modelItem(m, current, onPick)));
    container.append(d);
  }
}

function renderSettingsModels() {
  const box = $("#settings-models");
  box.hidden = !settingsModels.length;
  if (!settingsModels.length) return;
  renderModelList($("#settings-model-list"), settingsModels, {
    current: $("#f-model").value.trim(),
    filter: $("#settings-model-search").value,
    onPick: (m) => { $("#f-model").value = m.id; setTest("", ""); renderSettingsModels(); },
  });
}
$("#settings-model-search").addEventListener("input", renderSettingsModels);
$("#f-model").addEventListener("input", () => { if (settingsModels.length) renderSettingsModels(); });

// ---------- 对话页：快速切换模型 ----------
let switchModels = null;     // 当前服务的模型列表（打开面板时获取）
let switchError = "";

function providerName(id) { const p = state && providerById(id); return p ? p.name : (id || "自定义"); }

function updateSwitcher() {
  const s = state.settings;
  $("#switch-label").textContent = state.configured ? `${s.model} · ${providerName(s.provider)}` : "还没选模型";
  $("#switch-dot").classList.toggle("ok", state.configured);
}

function renderSwitchPanel() {
  const body = $("#switch-body");
  const q = $("#switch-search").value;
  const s = state.settings;
  body.innerHTML = "";
  const recent = state.recent || [];
  const qq = q.trim().toLowerCase();
  const recentShown = recent.filter((r) => !qq || r.model.toLowerCase().includes(qq));
  if (recentShown.length > 1 || (recentShown.length === 1 && recentShown[0].model !== s.model)) {
    body.append(el("div", "group-title", "最近使用"));
    for (const r of recentShown) {
      const isCurrent = r.base_url === s.base_url && r.model === s.model;
      body.append(modelItem({ id: r.model }, isCurrent ? r.model : "", () => switchTo(r), providerName(r.provider)));
    }
  }
  body.append(el("div", "group-title", `${providerName(s.provider)} 的全部模型` + (switchModels ? `（${switchModels.length}）` : "")));
  const list = el("div");
  body.append(list);
  if (switchModels === null) {
    list.append(el("div", "list-note", switchError || "正在获取模型列表…"));
  } else {
    renderModelList(list, switchModels, {
      current: s.model, filter: q, onPick: (m) => switchTo({ model: m.id }),
      emptyText: "这个服务没有返回模型列表。可以到设置页直接输入模型名。",
    });
  }
}

async function loadSwitchModels(refresh) {
  switchModels = null; switchError = "";
  renderSwitchPanel();
  try {
    const r = await api("/api/models/current" + (refresh ? "?refresh=1" : ""));
    if (r.ok) switchModels = normalizeModels(r.models); else switchError = "获取模型列表失败：" + r.error;
  } catch (e) { switchError = "获取模型列表失败：" + e.message; }
  if (!$("#switch-panel").hidden) renderSwitchPanel();
}

function openSwitcher() {
  if (!state.configured) { showView("settings"); return; }
  if (running) { toast("远黛正在回答，等她说完再换模型", true); return; }
  $("#switch-panel").hidden = false;
  $("#switch-search").value = "";
  renderSwitchPanel();
  if (switchModels === null || switchError) loadSwitchModels(false);
  $("#switch-search").focus();
}
function closeSwitcher() { $("#switch-panel").hidden = true; }

async function switchTo(target) {
  closeSwitcher();
  const s = state.settings;
  const changingService = target.base_url && target.base_url !== s.base_url;
  try {
    const r = await api("/api/switch", { model: target.model, provider: changingService ? target.provider : "", base_url: changingService ? target.base_url : "" });
    state = r.state;
    if (changingService) switchModels = null;
    updateSidebar(); updateSwitcher(); fillSettings();
    toast(`已切换到 ${target.model}`);
  } catch (e) { toast(e.message, true); }
}

$("#switch-btn").addEventListener("click", (e) => { e.stopPropagation(); $("#switch-panel").hidden ? openSwitcher() : closeSwitcher(); });
$("#switch-search").addEventListener("input", renderSwitchPanel);
$("#switch-refresh").addEventListener("click", () => loadSwitchModels(true));
$("#switch-manage").addEventListener("click", () => { closeSwitcher(); showView("settings"); });
document.addEventListener("click", (e) => { if (!$("#switch-panel").hidden && !e.target.closest(".switcher")) closeSwitcher(); });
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

async function saveSettings() {
  const p = providerById(selectedProvider);
  const body = {
    ...probeBody(),
    temperature: parseFloat($("#f-temperature").value),
    working_dir: $("#f-working-dir").value.trim(),
    permissions: {
      allow_shell: $("#p-shell").checked,
      allow_read_outside_root: $("#p-read-out").checked,
      allow_write_outside_root: $("#p-write-out").checked,
    },
  };
  if (!body.base_url) return toast("请先填写接口地址", true);
  if (!body.model) return toast("请先选择或填写模型名", true);
  if (p.needs_key && !body.api_key && !p.key_saved) return toast(`${p.name} 需要 API Key，请先粘贴 Key`, true);
  $("#save-btn").disabled = true;
  try {
    const r = await api("/api/settings", body);
    state = r.state;
    switchModels = null;
    updateSidebar();
    fillSettings();
    $("#welcome").hidden = true;
    (r.warnings || []).forEach((w) => toast(w, true));
    if (!(r.warnings || []).length) toast("已保存，可以开始对话了");
    showView("chat");
  } catch (e) {
    toast(e.message, true);
  } finally {
    $("#save-btn").disabled = false;
  }
}

$("#fetch-models").addEventListener("click", () => fetchModels(false));
$("#test-btn").addEventListener("click", testConnection);
$("#save-btn").addEventListener("click", saveSettings);
$("#f-temperature").addEventListener("input", (e) => { $("#temp-value").textContent = e.target.value; });
$("#toggle-key").addEventListener("click", () => {
  const i = $("#f-api-key");
  i.type = i.type === "password" ? "text" : "password";
  $("#toggle-key").textContent = i.type === "password" ? "显示" : "隐藏";
});
$("#p-shell").addEventListener("change", (e) => {
  if (e.target.checked && !confirm("开启后，远黛可以在你的电脑上执行命令（在工作目录下运行）。确定开启吗？")) e.target.checked = false;
});

// ================================================================ 对话
const TOOL_LABELS = {
  read_file: "读取文件", write_file: "写入文件", list_files: "查看目录", search_files: "搜索文件",
  run_command: "执行命令", web_search: "联网搜索", web_fetch: "打开网页",
  load_skill: "使用 Skill", read_skill_file: "读取 Skill 资料", save_skill: "保存新 Skill",
};
let running = false;

function hideEmpty() { $("#empty").hidden = true; }
function scrollDown() { const m = $("#messages"); m.scrollTop = m.scrollHeight; }

function addUser(text) {
  hideEmpty();
  const row = el("div", "msg user");
  row.append(el("div", "bubble", text));
  $("#messages").append(row);
  scrollDown();
}

function addAssistant(answerText, isErr) {
  hideEmpty();
  const row = el("div", "msg assistant");
  const steps = el("div", "steps");
  row.append(steps);
  $("#messages").append(row);
  const turn = { row, steps, tools: {} };
  if (answerText !== undefined) setAnswer(turn, answerText, isErr);
  return turn;
}

function setThinking(turn, on) {
  if (turn.thinking) { turn.thinking.remove(); turn.thinking = null; }
  if (on) {
    turn.thinking = el("div", "thinking");
    turn.thinking.append(el("span", "spinner"), el("span", "", "远黛正在思考…"));
    turn.row.append(turn.thinking);
  }
}

function setAnswer(turn, text, isErr) {
  const a = el("div", "answer" + (isErr ? " err" : ""));
  a.innerHTML = renderMarkdown(text || "（没有回答）");
  turn.row.append(a);
  scrollDown();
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

function handleEvent(turn, ev) {
  if (ev.type === "thought" && ev.content) {
    turn.steps.append(el("div", "thought", ev.content));
  } else if (ev.type === "tool_call") {
    const d = el("details", "tool");
    const s = el("summary");
    const status = el("span", "t-state");
    status.append(el("span", "spinner"));
    s.append(toolIcon(), el("span", "t-name", TOOL_LABELS[ev.name] || ev.name), el("span", "t-arg", briefArgs(ev.arguments)), status);
    d.append(s);
    turn.steps.append(d);
    turn.tools[ev.id || ev.name] = { d, state: status };
  } else if (ev.type === "tool_result") {
    const t = turn.tools[ev.id || ev.name];
    if (t) {
      const failed = /^错误/.test(ev.result_preview || "");
      t.state.className = "t-state " + (failed ? "err" : "ok");
      t.state.textContent = (failed ? "✗ 失败" : "✓") + ` ${ev.ms} ms`;
      t.d.append(el("pre", "", ev.result_preview || "（无输出）"));
    }
  } else if (ev.type === "done") {
    setThinking(turn, false);
    setAnswer(turn, ev.answer || ev.error, !ev.ok);
    if (ev.ok && ev.model_calls !== undefined) {
      turn.row.append(el("div", "meta", `${ev.seconds} 秒 · 模型调用 ${ev.model_calls} 次 · 工具 ${ev.tool_calls} 次`));
    }
  }
  scrollDown();
}

function setRunning(on) {
  running = on;
  $("#switch-btn").disabled = on;
  if (on) closeSwitcher();
  $("#send").hidden = on;
  $("#stop").hidden = !on;
  $("#input").disabled = on;
}

async function send(text) {
  text = text.trim();
  if (!text || running) return;
  if (!state.configured) { toast("先选一个模型吧", true); showView("settings"); return; }
  addUser(text);
  $("#input").value = ""; autoGrow();
  const turn = addAssistant();
  setThinking(turn, true);
  setRunning(true);
  let gotDone = false;
  try {
    const r = await fetch("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message: text }),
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
          if (ev.type === "done") gotDone = true;
          setThinking(turn, ev.type !== "done");
          handleEvent(turn, ev);
        }
      }
    }
    if (!gotDone) { setThinking(turn, false); setAnswer(turn, "连接中断了，请再试一次。", true); }
  } catch (e) {
    setThinking(turn, false);
    setAnswer(turn, e.message, true);
  } finally {
    setRunning(false);
    $("#input").focus();
  }
}

function autoGrow() { const t = $("#input"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 220) + "px"; }
$("#input").addEventListener("input", autoGrow);
$("#input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send($("#input").value); }
});
$("#composer").addEventListener("submit", (e) => { e.preventDefault(); send($("#input").value); });
$("#stop").addEventListener("click", () => api("/api/stop", {}).catch(() => {}));
document.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => send(c.dataset.prompt)));

$("#new-chat").addEventListener("click", async () => {
  if (running) return toast("远黛还在回答，先点“停止”", true);
  try {
    await api("/api/reset", {});
    document.querySelectorAll("#messages .msg").forEach((m) => m.remove());
    $("#empty").hidden = false;
    showView("chat");
  } catch (e) { toast(e.message, true); }
});

async function loadHistory() {
  const r = await api("/api/history");
  for (const m of r.messages) {
    if (m.role === "user") addUser(m.content);
    else if (m.role === "assistant") addAssistant(m.content);
  }
}

// ================================================================ 记忆
let memoryReq = 0;
async function loadMemories() {
  const list = $("#memory-list");
  const my = ++memoryReq;            // 连续刷新时只显示最后一次的结果，避免重复
  try {
    const r = await api("/api/memories");
    if (my !== memoryReq) return;
    const showNeg = $("#show-negated").checked;
    const items = r.memories.filter((m) => showNeg || m.status === "active");
    list.innerHTML = "";
    if (!items.length) { list.append(el("div", "empty-list", r.memories.length ? "没有有效的记忆（勾选上面可以查看已否定的）" : "还没有记忆。在上面写下想让远黛记住的事。")); return; }
    for (const m of items) list.append(renderMemory(m));
  } catch (e) { toast(e.message, true); }
}

function renderMemory(m) {
  const neg = m.status !== "active";
  const card = el("div", "memory" + (neg ? " negated" : ""));
  const body = el("div", "m-body");
  body.append(el("div", "m-content", m.content));
  const meta = el("div", "m-meta");
  if (m.created_at) meta.append(el("span", "", new Date(m.created_at * 1000).toLocaleDateString("zh-CN")));
  meta.append(el("span", "", m.source === "agent_inferred" ? "远黛推测" : m.source === "system" ? "系统" : "你告诉我的"));
  (m.tags || []).forEach((t) => meta.append(el("span", "tag", "#" + t)));
  if (neg) {
    const last = (m.events || []).filter((e) => e.action === "negated").pop();
    meta.append(el("span", "badge neg", "已否定" + (last && last.reason ? `：${last.reason}` : "")));
  }
  body.append(meta);
  const btn = el("button", "ghost small", neg ? "撤回否定" : "否定");
  btn.title = neg ? "让这条记忆重新生效" : "不再作为依据（原文保留，可撤回）";
  btn.addEventListener("click", async () => {
    try {
      if (neg) await api(`/api/memories/${encodeURIComponent(m.id)}/restore`, {});
      else {
        const reason = prompt("为什么这条不再适用？（可以不填）", "");
        if (reason === null) return;
        await api(`/api/memories/${encodeURIComponent(m.id)}/forget`, { reason });
      }
      loadMemories();
    } catch (e) { toast(e.message, true); }
  });
  card.append(body, btn);
  return card;
}

$("#show-negated").addEventListener("change", loadMemories);
$("#memory-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const content = $("#memory-content").value.trim();
  if (!content) return;
  const tags = $("#memory-tags").value.split(/[\s,，]+/).filter(Boolean);
  try {
    await api("/api/memories", { content, tags });
    $("#memory-content").value = ""; $("#memory-tags").value = "";
    toast("记住了");
    loadMemories();
  } catch (err) { toast(err.message, true); }
});

// ================================================================ Skills / MCP
const SKILL_STATUS = { enabled: ["已启用", "ok"], disabled: ["已停用", ""], pending: ["待确认", "warn"] };
const MCP_STATUS = { connected: ["已连接", "ok"], connecting: ["连接中", "warn"], error: ["连接失败", "neg"], disabled: ["已停用", ""] };

async function loadExtensions(withConfig) {
  try {
    renderExtensions(await api("/api/extensions"));
    if (withConfig) {
      const c = await api("/api/mcp/config");
      $("#mcp-config").value = c.text;
      $("#mcp-path").textContent = "保存在 " + c.path;
    }
  } catch (e) { toast(e.message, true); }
}

function renderExtensions(info) {
  const sl = $("#skill-list");
  sl.innerHTML = "";
  $("#skill-count").textContent = info.skills.length ? `（${info.skills.length} 个）` : "";
  if (!info.skills.length) sl.append(el("div", "empty-list", "还没有 Skill。点“打开 Skills 文件夹”，把 Skill 文件夹放进去，再点“刷新”。"));
  for (const s of info.skills) {
    const card = el("div", "memory");
    const body = el("div", "m-body");
    body.append(el("div", "m-content", s.name));
    body.append(el("div", "tool-names", s.description));
    const meta = el("div", "m-meta");
    const [label, cls] = SKILL_STATUS[s.status] || [s.status, ""];
    meta.append(el("span", "badge " + cls, label));
    meta.append(el("span", "", s.source === "builtin" ? "项目自带" : (s.created_by === "yuandai" ? "远黛写的" : "你安装的")));
    (s.warnings || []).forEach((w) => meta.append(el("span", "badge warn", w)));
    body.append(meta);
    const on = s.status === "enabled";
    const btn = el("button", on ? "ghost small" : "primary", on ? "停用" : "启用");
    btn.addEventListener("click", async () => {
      try { renderExtensions(await api(`/api/skills/${encodeURIComponent(s.name)}`, { enabled: !on })); }
      catch (e) { toast(e.message, true); }
    });
    card.append(body, btn);
    sl.append(card);
  }
  for (const e of info.skill_errors || []) sl.append(el("div", "hint err", `无法读取 ${e.path}：${e.error}`));

  const ml = $("#mcp-list");
  ml.innerHTML = "";
  if (info.mcp.config_error) ml.append(el("div", "hint err", "配置有问题：" + info.mcp.config_error));
  if (!info.mcp.servers.length && !info.mcp.config_error) ml.append(el("div", "empty-list", "还没有 MCP 服务。"));
  for (const s of info.mcp.servers) {
    const card = el("div", "memory");
    const body = el("div", "m-body");
    body.append(el("div", "m-content", s.name));
    const meta = el("div", "m-meta");
    const [label, cls] = MCP_STATUS[s.status] || [s.status, ""];
    meta.append(el("span", "badge " + cls, label));
    meta.append(el("span", "", s.kind));
    if (s.status === "connected") meta.append(el("span", "", `${s.tools.length} 个工具`));
    body.append(meta);
    if (s.error) body.append(el("div", "hint err", s.error));
    if (s.tools.length) body.append(el("div", "tool-names", s.tools.map((t) => t.name).join("、")));
    card.append(body);
    ml.append(card);
  }
  if (info.mcp.servers.some((s) => s.status === "connecting")) setTimeout(() => loadExtensions(false), 2000);
}

$("#refresh-ext").addEventListener("click", () => loadExtensions(false));
$("#goto-ext").addEventListener("click", () => showView("ext"));
$("#open-skills").addEventListener("click", async () => {
  try {
    const r = await api("/api/skills-folder", {});
    if (!r.ok) toast("没能自动打开，请手动打开：" + r.path, true);
  } catch (e) { toast(e.message, true); }
});
async function mcpAction(path, body, btn, doneText) {
  btn.disabled = true;
  const old = btn.textContent;
  btn.textContent = "连接中…（第一次可能要下载，最多约 1 分钟）";
  try { renderExtensions(await api(path, body)); toast(doneText); }
  catch (e) { toast(e.message, true); }
  finally { btn.disabled = false; btn.textContent = old; }
}
$("#mcp-save").addEventListener("click", (e) => mcpAction("/api/mcp/config", { text: $("#mcp-config").value }, e.currentTarget, "已保存"));
$("#mcp-reload").addEventListener("click", (e) => mcpAction("/api/mcp/reload", {}, e.currentTarget, "已重新连接"));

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
      ? "点下面的按钮重启一下就好（大约几秒，对话记录不会丢）。"
      : "请关掉所有远黛的黑色窗口，再双击“启动远黛.bat”重新打开（新版本会自动关掉旧的）。";
  } catch (_) { /* 后台关了：不提示 */ }
}
window.addEventListener("focus", checkStale);

$("#stale-close").addEventListener("click", () => { staleDismissed = true; $("#stale-banner").hidden = true; });

$("#stale-restart").addEventListener("click", async () => {
  const btn = $("#stale-restart");
  btn.disabled = true; btn.textContent = "正在重启…";
  try {
    const r = await fetch("/api/restart", { method: "POST", headers: { "X-Yuandai": "1" } });
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      throw new Error(d.detail || `重启失败（${r.status}）`);
    }
  } catch (e) {
    toast(e.message, true); btn.disabled = false; btn.textContent = "立即重启远黛"; return;
  }
  // 等新版本起来再刷新页面（第一次需要安装新组件时可能要一两分钟）
  for (let i = 0; i < 240; i++) {
    await new Promise((res) => setTimeout(res, 1000));
    try {
      const p = await (await fetch("/api/ping", { cache: "no-store" })).json();
      if (p.version && !p.stale) { location.reload(); return; }
    } catch (_) { /* 还在重启 */ }
    if (i === 8) btn.textContent = "正在重启…（如果在安装新组件，可能要一两分钟）";
  }
  btn.textContent = "重启时间太长了，请看一下远黛的黑色窗口";
});

(async () => {
  checkStale();
  try {
    await loadState();
    await loadHistory();
    if (!state.configured) showView("settings");
    else $("#input").focus();
  } catch (e) {
    toast("连接远黛失败：" + e.message, true);
  }
})();
