// 远黛 · 界面 v7 原型的脚本。数据都是编的；通话没有接麦克风，声音大小是模拟出来的。
"use strict";

const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const WEBUI = "../../../../yuandai/webui/";
const body = document.body, root = document.documentElement;

/* ---------- 一天四时（规则照 app.js 的 autoPeriod） ---------- */
function autoPeriod(h = new Date().getHours()) {
  return h >= 19 || h < 5 ? "night" : (h < 7 || h >= 17) ? "day" : h < 10 ? "morning" : "noon";
}
const PERIOD_NAMES = { night: "守夜", day: "破晓", morning: "晨曦", noon: "白昼" };
const ROOMS = { night: "living_night", day: "living_dusk", morning: "living_day", noon: "living_day" };
const DOING = { night: "在客厅 · 看书", day: "在客厅 · 看窗外", morning: "在客厅 · 浇花", noon: "在客厅 · 写东西" };
let thinkingIcon = false;
function setPeriod(p) {
  root.dataset.p = p;
  $("#period-name").textContent = PERIOD_NAMES[p];
  $("#where").textContent = DOING[p];
  $("#stage-img").style.backgroundImage = `url("${WEBUI}rooms/${ROOMS[p]}.jpg")`;
  applyIcon();
  $$("#p-period button").forEach((b) => b.classList.toggle("on", b.dataset.p === p));
}
function applyIcon() {            // 她在想：图标换成呼吸更快的那张（现在就是这样）
  const p = root.dataset.p;
  $("#brand-icon").src = `${WEBUI}icons/icon-${p}${thinkingIcon ? "-think" : ""}-bare.svg`;
}

/* ---------- 靠近才显现；没动静就退下去 ---------- */
let idleTimer = 0;
function wake() {
  body.classList.remove("idle");
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => {
    if (!document.activeElement || !document.activeElement.matches("textarea, input")) body.classList.add("idle");
  }, 4200);
}
function syncXi() {
  const awake = body.classList.contains("near-bottom") || body.classList.contains("typing") ||
    $("#composer").matches(":focus-within") || $("#composer").classList.contains("has-text");
  $("#xi").classList.toggle("awake", awake);
  body.classList.toggle("engaged", awake);
}
window.addEventListener("pointermove", (e) => {
  wake();
  body.classList.toggle("near-bottom", e.clientY > innerHeight - 200);
  syncXi();
});
document.addEventListener("pointerdown", (e) => {
  if (e.clientY > innerHeight - 200) { body.classList.add("near-bottom"); syncXi(); }
});
window.addEventListener("keydown", wake);
document.addEventListener("pointerleave", () => body.classList.remove("near-bottom"));
document.addEventListener("pointerdown", () => {
  if (!body.classList.contains("in-sea") && !body.classList.contains("in-call")) {
    body.classList.add("near-bottom");
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => { if (!document.activeElement || !document.activeElement.matches("textarea, input")) body.classList.add("idle"); }, 4200);
  }
});

/* ---------- 开场 ---------- */
function playIntro() {
  const intro = $("#intro"), icon = $("#intro-icon"), home = $("#brand-icon");
  intro.classList.remove("out");
  icon.classList.remove("gone");
  icon.style.transition = "none";
  icon.style.transform = "none";
  icon.src = `${WEBUI}icons/icon-day-rise-bare.svg?r=${Date.now()}`;      // 破晓开场：现在启动画面用的就是这一张
  home.style.opacity = "0";
  setTimeout(() => {
    const a = icon.getBoundingClientRect(), b = home.getBoundingClientRect();
    icon.style.transition = "";
    icon.style.transform = `translate(${b.left - a.left}px, ${b.top - a.top}px) scale(${b.width / a.width})`;
    intro.classList.add("out");
    setTimeout(() => { home.style.opacity = ""; icon.classList.add("gone"); say(HELLO[root.dataset.p]); }, 900);
  }, 3400);
}
const HELLO = {
  night: "这么晚了还没睡呀。我在看书，你忙你的，我陪着。",
  day: "天快亮了。窗外的云是粉的，你来看。",
  morning: "早。花我浇过了，今天想先做哪件事？",
  noon: "你回来了。上午那份周报我看完了，想听的时候叫我。",
};

/* ---------- 她说的话（字幕）：一个字一个字出来 ---------- */
let sayTimer = 0;
function say(text, done) {
  const p = $("#sub-text");
  clearInterval(sayTimer);
  let i = 0;
  p.innerHTML = '<i class="cur"></i>';
  sayTimer = setInterval(() => {
    i++;
    p.firstChild.nodeType === 3 ? (p.firstChild.nodeValue = text.slice(0, i)) : p.insertBefore(document.createTextNode(text.slice(0, i)), p.firstChild);
    if (i >= text.length) { clearInterval(sayTimer); setTimeout(() => { const c = p.querySelector(".cur"); if (c) c.remove(); }, 900); if (done) done(); }
  }, 46);
}

/* ---------- 对话 ---------- */
const TALK = [
  { day: "今天" },
  { her: "早。花我浇过了，今天想先做哪件事？" },
  { me: "帮我把上周的周报改短一点，三段以内。" },
  { her: "改好了，放在工作文件夹里：周报-短版.md。原来十一段，现在三段——做了什么、卡在哪、下周做什么。数字我都对过原文，没有改动。", note: "已检查：通过 · 做了 4 步" },
  { me: "好。顺便记一下，我喝咖啡不加糖。" },
  { her: "记下了。以后帮你点咖啡，我不会再问这一句。", note: "记住了 1 件事" },
];
const REPLIES = [
  "好，我听着呢。",
  "嗯，这件事我记得。你上次说的时候，窗外也在下雨。",
  "可以。我先看一遍，做完了告诉你，中间不打扰你。",
];
let replyAt = 0;
function addMsg(m) {
  const box = $("#msgs"), el = document.createElement("div");
  if (m.day) { el.className = "day"; el.textContent = m.day; }
  else if (m.me) { el.className = "msg me"; el.textContent = m.me; }
  else {
    el.className = "msg her";
    el.innerHTML = `<span class="t"></span>${m.note ? `<div class="note"><i class="xstar"></i>${m.note}</div>` : ""}<div class="acts"><button>复制</button><button>朗读</button><button>重说</button></div>`;
    el.querySelector(".t").textContent = m.her;
  }
  box.appendChild(el);
  box.scrollTop = box.scrollHeight;
  return el;
}
TALK.forEach(addMsg);

function think(on) {
  body.classList.toggle("thinking", on);
  thinkingIcon = on; applyIcon();
}
function send(text) {
  addMsg({ me: text });
  const reply = REPLIES[replyAt++ % REPLIES.length];
  think(true);
  const dots = document.createElement("div");
  dots.className = "msg her"; dots.innerHTML = '<span class="dots"><i></i><i></i><i></i></span>';
  $("#msgs").appendChild(dots); $("#msgs").scrollTop = 1e6;
  setTimeout(() => {
    think(false);
    dots.remove();
    const el = addMsg({ her: "" }), t = el.querySelector(".t");
    let i = 0;
    const timer = setInterval(() => { t.textContent = reply.slice(0, ++i); $("#msgs").scrollTop = 1e6; if (i >= reply.length) clearInterval(timer); }, 40);
    if (!$("#letter").classList.contains("open")) say(reply);
  }, 2400);
}
function wireComposer(form, onSend) {
  const ta = form.querySelector("textarea, input");
  const sync = () => {
    form.classList.toggle("has-text", !!ta.value.trim());
    if (ta.tagName === "TEXTAREA") { ta.style.height = "auto"; ta.style.height = Math.min(132, ta.scrollHeight) + "px"; }
    body.classList.toggle("typing", !!$("#composer textarea").value.trim());
    syncXi();
  };
  ta.addEventListener("input", sync);
  ta.addEventListener("focus", syncXi);
  ta.addEventListener("blur", syncXi);
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const v = ta.value.trim();
    if (!v) return;
    ta.value = ""; sync();
    onSend(v);
  });
}
wireComposer($("#composer"), send);
wireComposer($("#letter-composer"), send);

/* ---------- 去处：对话 / 记忆 / 她的事 / 她自己 / 设置 ---------- */
// 三页按程序真实功能排；标“新想法”的要后端开发才成真，现在不能用。

const SET_ICONS = {
  model: '<path d="M4 6h16M4 12h16M4 18h10"/>',
  voice: '<path d="M12 4a2.500 2.500 0 0 0-2.500 2.500v5a2.500 2.500 0 0 0 5 0v-5A2.500 2.500 0 0 0 12 4zM6.500 11.500a5.500 5.500 0 0 0 11 0M12 17v3"/>',
  able: '<path d="M12 3l7 3v5c0 4.500-3 8.500-7 10-4-1.500-7-5.500-7-10V6z"/>',
  look: '<path d="M4 8h3l2-2.500h6L17 8h3v11H4z"/><circle cx="12" cy="13" r="3.500"/>',
  acct: '<circle cx="12" cy="8" r="4"/><path d="M4.500 20.500c1.500-3.500 4.500-5 7.500-5s6 1.500 7.500 5"/>',
  eval: '<path d="M9 4h6M10 4v5.500L5.500 17.500a2 2 0 0 0 1.800 3h9.400a2 2 0 0 0 1.800-3L14 9.500V4"/><path d="M8.500 14.500h7"/>',
};

function esc(s) { return s; }   // 原型数据都是自己写的，不用转义

/* ===== 她的事 ===== */
function workPage() {
  return `
  <div class="pcard" style="--i:0"><h3>等你决定 <span class="n">3 件</span></h3><p class="desc">她停下来等你点头的事。</p>
    <div class="trow"><div class="tx"><b>她想改自己的程序：记忆页加载慢</b><span>修复方案已在副本里跑过全部测试，同意后才生效</span></div><div class="meta">自修复</div><div class="ops"><button class="tbtn pri">同意</button><button class="tbtn">先看看</button><button class="tbtn">不同意</button></div></div>
    <div class="trow"><div class="tx"><b>接入新的模型服务商</b><span>要花钱，等你确认预算</span></div><div class="meta">任务</div><div class="ops"><button class="tbtn pri">同意</button><button class="tbtn">暂缓</button></div></div>
    <div class="trow"><div class="tx"><b>清掉 3 条她猜错的记忆</b><span>原话都留着，只是标成不再用</span></div><div class="meta">记忆</div><div class="ops"><button class="tbtn">看看是哪三条</button></div></div>
  </div>
  <div class="pcard" style="--i:1"><h3>正在做 <span class="n">2 件</span></h3><p class="desc">做完了会告诉你；停下的能接着做。</p>
    <div class="trow"><div class="tx"><b>整理本周记忆</b><span>计划 20 步，已做到 12 步<span class="prog"><i style="width:60%"></i></span></span></div><div class="meta">12 / 20 步</div><div class="ops"><button class="tbtn">接着看</button><button class="tbtn">停下</button></div></div>
    <div class="trow"><div class="tx"><b>写本周周报初稿</b><span>读了 6 份记录，还没开始写<span class="prog"><i style="width:30%"></i></span></span></div><div class="meta">准备中</div><div class="ops"><button class="tbtn">接着看</button><button class="tbtn">停下</button></div></div>
  </div>
  <div class="pcard" style="--i:2"><h3>做完的 <span class="n">今天 4 件 · 本周 23 件</span></h3><p class="desc">每件带检查结论：通过 / 发现问题 / 无法确认。</p>
    <div class="trow"><div class="tx"><b>整理昨天的对话</b><span>12:40 做完</span></div><span class="verdict ok">通过</span></div>
    <div class="trow"><div class="tx"><b>给记忆页加按意思找</b><span>15:02 做完</span></div><span class="verdict warn">发现问题</span></div>
    <div class="trow"><div class="tx"><b>检查她自己上网学到的 5 条</b><span>18:20 做完</span></div><span class="verdict ok">通过</span></div>
    <div class="trow"><div class="tx"><b>核对本周项目账本</b><span>20:05 做完</span></div><span class="verdict none">无法确认</span></div>
  </div>
  <div class="pcard" style="--i:3"><h3>项目与收入 <span class="n">本月</span></h3><p class="desc">金额和用时来自记录，非到账或账单；用时可能含估算。</p>
    <div class="nums"><div class="num"><b>¥0</b><span>收入</span></div><div class="num"><b>¥12.4</b><span>模型花费</span></div><div class="num"><b>3.2 小时</b><span>用时</span></div></div>
    <div class="prow"><b>个人助手周更</b><span>本月 ¥0 · 花费 ¥3.1</span><em>进行中</em></div>
    <div class="prow"><b>记忆星图原型</b><span>本月 ¥0 · 花费 ¥5.8</span><em>进行中</em></div>
    <div class="prow"><b>远黛本体</b><span>本月 ¥0 · 花费 ¥3.5</span><em>进行中</em></div>
    <div class="prow"><b>本月停了 / 做完的</b><span>停了 1 · 做完 12</span></div>
  </div>`;
}

/* ===== 她自己 ===== */
function selfPage() {
  const periods = ["跟着时间", "守夜", "破晓", "晨曦", "白昼"].map((p, i) =>
    `<button class="${i === 0 ? "on-auto" : ""}" data-per="${i === 0 ? "auto" : ["night", "day", "morning", "noon"][i - 1]}">${p}</button>`).join("");
  return `
  <div class="pcard" style="--i:0"><h3>此刻 <span class="n">她现在在做什么</span></h3><p class="desc">她在哪个房间，画面就是哪里。</p>
    <div class="trow"><div class="tx"><b>在客厅 · 看书</b><span>守夜 · 天快亮了</span></div><div class="meta">现在</div></div>
    <div class="trow"><div class="tx"><b>今天做过的事</b><span>学会了 3 条做事方法 · 整理了 12 条记忆 · 自检全部通过</span></div><div class="meta">今天</div></div>
    <div class="trow"><div class="tx"><b>天色</b><span>跟着钟点走，也可以固定成一天四时里的一个</span></div><div class="ops"><div class="periods">${periods}</div></div></div>
  </div>
  <div class="pcard" style="--i:1"><h3>她学到的 <span class="n">这周</span></h3><p class="desc">看了什么、学会了什么（带出处）、没学的为什么。</p>
    <div class="srow"><div class="tx"><b>她自己上网</b><span>本周看了 14 个页面，学会 6 条，没学的 8 条都写了原因</span></div><div class="ctl"><button class="sw on"></button></div></div>
    <div class="learn"><span class="src">网页 · 12-11</span><span><b>整理文件先按时间排</b>，再按类型分，找起来快一倍</span></div>
    <div class="learn"><span class="src">网页 · 12-10</span><span><b>写周报先写结论</b>，读的人只看前三行</span></div>
    <div class="learn"><span class="src">网页 · 12-09</span><span><b>图片压缩别超过 80%</b>，再小就看不清了</span></div>
    <div class="learn"><span class="src">她自己 · 12-08</span><span><b>做完一件事先检查再说</b>，这是她自己总结的</span></div>
  </div>
  <div class="pcard" style="--i:2"><h3>她的状态 <span class="n">体检与修复</span></h3><p class="desc">每天早上体检一次；她改自己程序的每一笔都有记录。</p>
    <div class="trow"><div class="tx"><b>每日体检</b><span>今天 08:00 · 全部正常，没有出问题的本事</span></div><span class="verdict ok">正常</span></div>
    <div class="trow"><div class="tx"><b>她改过的程序</b><span>已生效 2 次 · 撤回过 1 次 · 还在等你同意 1 次</span></div><div class="meta">自修复</div></div>
    <div class="trow"><div class="tx"><b>最近一次体检发现</b><span>记忆同步有 1 条超时，已经自己重试成功</span></div><span class="verdict warn">注意</span></div>
  </div>
  <div class="pcard" style="--i:3"><h3>以后 <span class="n">还没做</span></h3><p class="desc">下面两件是想法，要后端开发才成真。</p>
    <div class="learn"><span class="src tag new" style="border-style:dashed">新想法</span><span><b>成长线</b>：哪天学会了什么、记忆的鱼哪天长到多大，一条时间线</span></div>
    <div class="learn"><span class="src tag new" style="border-style:dashed">新想法</span><span><b>她的样子</b>：形象定版以后，照片和视频放这里</span></div>
  </div>`;
}

/* ===== 设置 ===== */
const SET_GROUPS = [
  ["model", "模型", "选模型 · 模型组 · 本地模型 · 使用记录"],
  ["voice", "声音", "朗读 · 语音对话 · 语音识别"],
  ["able", "能力", "文件与权限 · 图像生成 · 扩展 · Skills / MCP"],
  ["look", "形象与显示", "启动时显示 · 显示选项 · UE5 形象 · 摄像头"],
  ["acct", "账号与网络", "云端账号 · 网络"],
  ["eval", "评估", "模型试用记录 · 测试进度与结果"],
];
const SET_PANES = {
  model: `
    <div class="pcard"><h3>选模型</h3><p class="desc">服务商用列表选，模型跟着服务商走。</p>
      <div class="pick on"><div class="radio"></div><div class="tx"><b>云端 · 默认</b><span>她现在用的，速度快，花钱按量</span></div><span class="tag">当前</span></div>
      <div class="pick"><div class="radio"></div><div class="tx"><b>云端 · 备用</b><span>主力挂了自动换上</span></div><span class="tag">备用</span></div>
      <div class="pick"><div class="radio"></div><div class="tx"><b>本机模型</b><span>不联网也能用，慢一些</span></div><span class="tag">本机</span></div>
      <div class="srow"><div class="tx"><b>模型</b><span>自动（按任务挑）</span></div><div class="ctl"><button class="tbtn">换一个</button></div></div>
      <div class="srow"><div class="tx"><b>连接</b><span>上次测试：正常 · 38 tok/s</span></div><div class="ctl"><button class="tbtn">测试连接</button></div></div>
      <div class="srow"><div class="tx"><b></b><span></span></div><div class="ctl"><button class="tbtn pri" style="background:var(--x-accent);color:var(--x-accent-ink)">保存并开始使用</button></div></div>
    </div>
    <div class="pcard"><h3>本机模型 <span class="n">她在本机跑的</span></h3><p class="desc">没联网也能说话；模型文件在本机，不占云端。</p>
      <div class="srow"><div class="tx"><b>本机大脑</b><span>已加载 · 7B · 显存占用 5.8 GB</span></div><div class="ctl"><button class="sw on"></button></div></div>
      <div class="srow"><div class="tx"><b>本机语音</b><span>识别 + 朗读都在本机跑</span></div><div class="ctl"><button class="sw"></button></div></div>
    </div>
    <div class="pcard"><h3>使用记录 <span class="n">最近</span></h3><p class="desc">哪条消息走了哪个模型，一眼能查。</p>
      <div class="trow"><div class="tx"><b>对话 · 12:40</b><span>云端 · 默认 · 1.2 秒</span></div><span class="verdict ok">通过</span></div>
      <div class="trow"><div class="tx"><b>记忆整理 · 11:05</b><span>本机 · 7B · 8.4 秒</span></div><span class="verdict ok">通过</span></div>
      <div class="trow"><div class="tx"><b>语音识别 · 昨天 22:10</b><span>本机语音 · 0.8 秒</span></div><span class="verdict none">无法确认</span></div>
    </div>`,
  voice: `
    <div class="pcard"><h3>朗读</h3><p class="desc">她说的话怎么出声。</p>
      <div class="srow"><div class="tx"><b>朗读</b><span>开：她说完自动念出来</span></div><div class="ctl"><button class="sw on"></button></div></div>
      <div class="srow"><div class="tx"><b>音色</b><span>现在：温柔女声</span></div><div class="ctl"><button class="tbtn">换一个</button></div></div>
      <div class="srow"><div class="tx"><b>语速</b><span>1.0 倍</span></div><div class="ctl"><button class="tbtn">调</button></div></div>
    </div>
    <div class="pcard"><h3>语音对话</h3><p class="desc">打电话那条线的声音从哪来。</p>
      <div class="srow"><div class="tx"><b>实时语音</b><span>开：边说边听，像打电话</span></div><div class="ctl"><button class="sw on"></button></div></div>
      <div class="srow"><div class="tx"><b>打断</b><span>你说话时她会停下来听</span></div><div class="ctl"><button class="sw on"></button></div></div>
    </div>
    <div class="pcard"><h3>语音识别</h3><p class="desc">你说的话怎么变成字。</p>
      <div class="srow"><div class="tx"><b>本机识别</b><span>不开联网也能用，准确率够日常</span></div><div class="ctl"><button class="sw on"></button></div></div>
      <div class="srow"><div class="tx"><b>云端识别</b><span>更准，但要联网</span></div><div class="ctl"><button class="sw"></button></div></div>
    </div>`,
  able: `
    <div class="pcard"><h3>文件与权限</h3><p class="desc">她能碰哪些文件、哪些操作要你点头。</p>
      <div class="srow"><div class="tx"><b>工作文件夹</b><span>C:\\Users\\Alaxee\\Documents\\远黛工作区</span></div><div class="ctl"><button class="tbtn">改</button></div></div>
      <div class="srow"><div class="tx"><b>删除文件</b><span>永远要你同意，不自动做</span></div><div class="ctl"><span class="verdict">固定</span></div></div>
      <div class="srow"><div class="tx"><b>联网搜索</b><span>她自己上网时用</span></div><div class="ctl"><button class="sw on"></button></div></div>
    </div>
    <div class="pcard"><h3>图像生成</h3><p class="desc">她能不能画图、用哪个模型。</p>
      <div class="srow"><div class="tx"><b>画图</b><span>关：现在只在冻结区，暂时不用</span></div><div class="ctl"><button class="sw"></button></div></div>
    </div>
    <div class="pcard"><h3>扩展 · Skills / MCP</h3><p class="desc">外接的本事和外部服务。</p>
      <div class="srow"><div class="tx"><b>MCP 服务</b><span>已接 2 个：文件系统、日历</span></div><div class="ctl"><button class="tbtn">管理</button></div></div>
      <div class="srow"><div class="tx"><b>Skills</b><span>已装 4 个：周报、记账、翻译、提醒</span></div><div class="ctl"><button class="tbtn">管理</button></div></div>
      <div class="srow"><div class="tx"><b>按意思找记忆的向量服务</b><span>记忆页搜索用它，配一次就不用管</span></div><div class="ctl"><button class="tbtn">配置</button></div></div>
    </div>`,
  look: `
    <div class="pcard"><h3>启动时显示</h3><p class="desc">她一开机你先看到什么。</p>
      <div class="srow"><div class="tx"><b>开场动画</b><span>破晓开场：图标呼吸、辉光、飞回左上角</span></div><div class="ctl"><button class="sw on"></button></div></div>
      <div class="srow"><div class="tx"><b>开机进房间</b><span>动画放完直接进她的房间</span></div><div class="ctl"><button class="sw on"></button></div></div>
    </div>
    <div class="pcard"><h3>显示选项</h3><p class="desc">界面怎么跟着你走。</p>
      <div class="srow"><div class="tx"><b>天色</b><span>跟着钟点走，一天四时自动切</span></div><div class="ctl"><div class="periods"><button class="on-auto">跟着时间</button><button>守夜</button><button>破晓</button><button>晨曦</button><button>白昼</button></div></div></div>
      <div class="srow"><div class="tx"><b>界面缩放</b><span>100%</span></div><div class="ctl"><button class="tbtn">调</button></div></div>
      <div class="srow"><div class="tx"><b>字幕一直显示</b><span>她说的话在屏幕上方常驻</span></div><div class="ctl"><button class="sw on"></button></div></div>
    </div>
    <div class="pcard"><h3>UE5 形象 · 摄像头</h3><p class="desc">冻结区：能用，坏了修，不主动加新功能。</p>
      <div class="srow"><div class="tx"><b>UE5 形象</b><span>关：现在用的是 2D 图标和房间</span></div><div class="ctl"><button class="sw"></button></div></div>
      <div class="srow"><div class="tx"><b>摄像头</b><span>关：她看不到你，只听声音</span></div><div class="ctl"><button class="sw"></button></div></div>
    </div>`,
  acct: `
    <div class="pcard"><h3>云端账号</h3><p class="desc">记忆和同步都走这里。</p>
      <div class="srow"><div class="tx"><b>已登录</b><span>alaxeecc · 同步正常</span></div><div class="ctl"><button class="tbtn">退出</button></div></div>
      <div class="srow"><div class="tx"><b>本机和云端谁新听谁的</b><span>改动发生的时间新，就以哪个为准</span></div><div class="ctl"><span class="verdict">固定</span></div></div>
    </div>
    <div class="pcard"><h3>网络</h3><p class="desc">她怎么连外面。</p>
      <div class="srow"><div class="tx"><b>代理</b><span>直连</span></div><div class="ctl"><button class="tbtn">改</button></div></div>
      <div class="srow"><div class="tx"><b>同步间隔</b><span>每 5 分钟一次</span></div><div class="ctl"><button class="tbtn">改</button></div></div>
    </div>`,
  eval: `
    <div class="pcard"><h3>模型试用记录</h3><p class="desc">给模型打分用的，不是日常功能。</p>
      <div class="trow"><div class="tx"><b>云端 · 默认</b><span>上周试用 3 次 · 平均 38 tok/s · 通过</span></div><span class="verdict ok">通过</span></div>
      <div class="trow"><div class="tx"><b>云端 · 备用</b><span>上周试用 2 次 · 平均 21 tok/s · 通过</span></div><span class="verdict ok">通过</span></div>
      <div class="trow"><div class="tx"><b>本机 · 7B</b><span>试用 1 次 · 太慢，未采用</span></div><span class="verdict warn">发现问题</span></div>
    </div>
    <div class="pcard"><h3>测试进度与结果</h3><p class="desc">界面体检和功能测试最近跑得怎么样。</p>
      <div class="trow"><div class="tx"><b>界面体检</b><span>今天 09:00 · 三种宽度全部通过</span></div><span class="verdict ok">通过</span></div>
      <div class="trow"><div class="tx"><b>全量测试</b><span>昨天 23:00 · 214 项通过，1 项跳过</span></div><span class="verdict ok">通过</span></div>
    </div>`,
};
let setPane = "model";
let setPill = null;
function placeSetNavPill() {
  const nav = $("#set-nav"), onBtn = nav && nav.querySelector("button.on");
  if (!nav || !onBtn) return;
  // 指示条常驻 DOM（renderSetNav 只重建 button，不动它），transform 改动才能正常过渡
  const first = !setPill;
  if (first) {
    setPill = document.createElement("i"); setPill.className = "set-nav-pill";
    nav.prepend(setPill); setPill.style.transition = "none";
  }
  const nr = nav.getBoundingClientRect(), pr = onBtn.getBoundingClientRect();
  setPill.style.transform = `translateY(${pr.top - nr.top - nav.clientTop}px)`;
  setPill.style.height = `${pr.height}px`;
  setPill.style.opacity = "1";
  if (first) { void setPill.offsetHeight; setPill.style.transition = ""; }
}

function renderSetNav() {
  const nav = $("#set-nav");
  nav.querySelectorAll("button").forEach(b => b.remove());   // 只换按钮，指示条留在原地
  nav.insertAdjacentHTML("beforeend", SET_GROUPS.map(([id, name, sub]) =>
    `<button type="button" data-set="${id}" class="${id === setPane ? "on" : ""}"><svg class="ico" viewBox="0 0 24 24">${SET_ICONS[id]}</svg><span>${name}</span></button>`).join(""));
  placeSetNavPill();
}
function renderSetPanes() {
  $("#set-panes").innerHTML = SET_GROUPS.map(([id]) =>
    `<div class="set-pane ${id === setPane ? "on" : ""}" data-pane="${id}">${SET_PANES[id]}</div>`).join("");
}
$("#set-nav").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-set]");
  if (!b) return;
  setPane = b.dataset.set;
  renderSetNav(); renderSetPanes();
});
renderSetNav(); renderSetPanes();
window.addEventListener("resize", placeSetNavPill);
document.fonts && document.fonts.ready.then(placeSetNavPill);

/* ===== 页面切换 ===== */
const PAGES = { work: { el: "#page", title: "她的事", lead: "她替你做的事：先看等你决定的，再看正在做的。", html: workPage },
                self: { el: "#page", title: "她自己", lead: "不是替你做的事，是她自己的日子。", html: selfPage } };
function go(where) {
  $$("#rail button").forEach((b) => b.classList.toggle("on", b.dataset.go === where));
  $("#letter").classList.toggle("open", where === "letter");
  const p = PAGES[where];
  body.classList.toggle("paper-open", where === "letter");
  body.classList.toggle("in-sea", where === "sea");
  body.classList.toggle("pg-work", where === "work");
  body.classList.toggle("pg-self", where === "self");
  body.classList.toggle("pg-set", where === "set");
  if (p) {
    $("#page-title").textContent = p.title;
    $("#page-lead").textContent = p.lead;
    $("#page-body").innerHTML = p.html();
  }
  if (where === "sea") enterSea(); else if (window.MemFish) window.MemFish.stop();
  if (where === "letter") setTimeout(() => $("#letter-composer textarea").focus(), 260);
}
$$("#rail button").forEach((b) => b.addEventListener("click", () => go(b.classList.contains("on") ? "home" : b.dataset.go)));
$$("[data-close]").forEach((b) => b.addEventListener("click", () => go("home")));
$$("[data-side]").forEach((b) => b.addEventListener("click", () => {
  body.classList.toggle("paper-left");
  $$(".paper.open").forEach((p) => { p.classList.remove("open"); void p.offsetWidth; p.classList.add("open"); });
}));
// 她自己页的天色选择（原型：只换按钮状态，不动真天色）
document.addEventListener("click", (e) => {
  const b = e.target.closest(".periods button");
  if (!b) return;
  b.parentElement.querySelectorAll("button").forEach((x) => x.classList.remove("on", "on-auto"));
  b.classList.add(b.dataset.per === "auto" ? "on-auto" : "on");
});
$("#presence").addEventListener("click", () => { if (voice.on) return; go("home"); });
$("#sub-text").addEventListener("click", () => go("letter"));
$("#sea-back").addEventListener("click", () => go("home"));

/* ---------- 打电话：下面这一段（lineBands / lineColor / drawLine）是从 yuandai/webui/app.js 原样搬来的，一个字没改 ---------- */
const voice = { on: false };
const line = { st: "connecting", b: [0, 0, 0], amp: 0, glow: 0, her: null, me: null, buf: null, ctx: null, raf: 0, cut: 0, subTimer: 0 };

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
/* ---------- 原样搬来的到这里为止 ---------- */

// 原型没有接麦克风和她的声音：造一个“像在说话”的音量，喂给上面那段真代码
function fakeVoice(seed, loud) {
  return {
    frequencyBinCount: 1024, fftSize: 2048,
    getByteFrequencyData(f) {
      const t = performance.now() / 1000 + seed;
      const syll = Math.pow(Math.abs(Math.sin(t * 6.1)), 0.7), phrase = Math.max(0, Math.sin(t * 0.9) * 0.6 + 0.55);
      const e = Math.min(1, syll * phrase * loud);
      for (let i = 0; i < f.length; i++) {
        const hz = i * 23.4, shape = hz < 500 ? 1 : hz < 2000 ? 0.72 : hz < 6000 ? 0.4 : 0.1;
        f[i] = Math.min(255, 255 * e * shape * (0.75 + 0.25 * Math.sin(i * 1.3 + t * 9)));
      }
    },
  };
}
function lineSub(text, her) {
  const box = $("#vl-sub");
  clearTimeout(line.subTimer);
  box.textContent = text || "";
  box.classList.toggle("her", !!her);
  box.classList.toggle("on", !!text);
  if (text) line.subTimer = setTimeout(() => box.classList.remove("on"), Math.min(9000, 2500 + text.length * 160));
}
const CALL_SCRIPT = [
  ["connecting", 1300], ["listening", 2200], ["hearing", 2800, "明天上午帮我留两个小时，我要写东西。", false],
  ["thinking", 2400], ["speaking", 5600, "好，九点到十一点我替你挡着，到点了再叫你。", true], ["listening", 4000],
];
let callTimer = 0, callStep = 0;
function setCallState(st, sub, her) {
  line.st = st;
  if (st === "speaking") line.cut = 0;
  lineSub(sub || "", her);
  $$("#p-call button").forEach((b) => b.classList.toggle("on", b.dataset.st === st));
}
function runCall() {
  const [st, ms, sub, her] = CALL_SCRIPT[callStep % CALL_SCRIPT.length];
  setCallState(st, sub, her);
  callStep = callStep % CALL_SCRIPT.length === CALL_SCRIPT.length - 1 ? 1 : callStep + 1;
  callTimer = setTimeout(runCall, ms);
}
function startCall() {
  if (voice.on) return;
  go("home");
  voice.on = true;
  line.her = fakeVoice(3, 1.15); line.me = fakeVoice(11, 0.9);
  line.b = [0, 0, 0]; line.amp = 0; line.glow = 0;
  body.classList.add("in-call");
  callStep = 0; runCall();
  requestAnimationFrame(drawLine);
}
function hangUp() {
  if (!voice.on) return;
  voice.on = false;
  clearTimeout(callTimer);
  cancelAnimationFrame(line.raf);
  body.classList.remove("in-call");
  lineSub("");
  $$("#p-call button").forEach((b) => b.classList.remove("on"));
  say("好，那我先去忙了。");
}
$("#call").addEventListener("click", startCall);
$$("[data-call]").forEach((b) => b.addEventListener("click", startCall));
$("#vl-hang").addEventListener("click", hangUp);
$$("#p-call button").forEach((b) => b.addEventListener("click", () => {
  if (!voice.on) startCall();
  clearTimeout(callTimer);
  setCallState(b.dataset.st, b.dataset.st === "speaking" ? "好，九点到十一点我替你挡着，到点了再叫你。" : b.dataset.st === "hearing" ? "明天上午帮我留两个小时，我要写东西。" : "", b.dataset.st === "speaking");
}));

/* ---------- 记忆：星海和鱼 ---------- */
const POOL = {
  about: ["你喝咖啡不加糖", "你习惯晚上十一点以后才开始写东西", "你说过想在春天去一次海边", "你养的那盆绿萝放在窗台左边", "你不喜欢太长的回答", "你的工作日从整理待办开始", "你更喜欢先看结论再看过程", "周末你一般睡到九点"],
  self: ["我发现自己下雨天更爱看书", "我给阳台那盆花起了名字", "我喜欢你叫我阿黛", "我想把窗边的位置留给读书", "我说话太像客服的时候，你会皱眉"],
  lesson: ["先确认文件真的写好了，再说做完", "查资料要留出处", "你说“简短点”的时候，三句以内", "不确定的事先说不确定", "长的任务每一步都留记录，断了能接上"],
  knowledge: ["手冲咖啡的水温一般在九十度上下", "绿萝怕晒，散射光最好", "番茄工作法一轮是二十五分钟", "潮汐每天大约晚五十分钟", "思源宋体可以免费商用"],
  episode: ["那天聊到很晚，说的是小时候的夏天", "一起把周报改短了一半", "你问过我窗外在下什么", "我们争过一次咖啡要不要加奶", "你让我念了一段书给你听"],
};
const KIND_OF = { about: ["fact", "preference", "plan", "event"], self: ["self"], lesson: ["lesson"], knowledge: ["knowledge"], episode: ["episode"] };
const MIXES = {
  even: { about: 0.3, self: 0.14, lesson: 0.16, knowledge: 0.16, episode: 0.24 },
  talk: { about: 0.2, self: 0.08, lesson: 0.06, knowledge: 0.06, episode: 0.6 },
  self: { about: 0.18, self: 0.46, lesson: 0.1, knowledge: 0.08, episode: 0.18 },
  learn: { about: 0.14, self: 0.08, lesson: 0.36, knowledge: 0.34, episode: 0.08 },
};
const GAL_NAME = { about: "关于你", self: "她自己", lesson: "她学到的", knowledge: "她在网上学会的", episode: "聊过的事" };
function rnd01(i, salt) {             // 稳定的伪随机：第 i 条记忆不管总数多少都是同一条
  let h = (i + 1) * 2654435761 ^ salt * 40503;
  h ^= h >>> 16; h = Math.imul(h, 0x85ebca6b); h ^= h >>> 13; h = Math.imul(h, 0xc2b2ae35); h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}
const NOW = Date.now();
function makeMemories(n, mixName) {
  const mixW = MIXES[mixName], gals = Object.keys(mixW), list = new Array(n);
  for (let i = 0; i < n; i++) {
    let r = rnd01(i, 1), gid = gals[gals.length - 1];
    for (const g of gals) { if (r < mixW[g]) { gid = g; break; } r -= mixW[g]; }
    const pool = POOL[gid], k = Math.floor(rnd01(i, 2) * pool.length), kinds = KIND_OF[gid];
    list[i] = { id: "m" + i, kind: kinds[Math.floor(rnd01(i, 3) * kinds.length)], content: pool[k], topic: gid + k,
      created_at: new Date(NOW - (n - i) * 5.2e6).toISOString(), source: gid === "about" && rnd01(i, 4) < 0.25 ? "她猜的" : gid === "about" ? "你说的" : "" };
  }
  return list;
}
const sea = { n: 0, mix: "even", list: [], extra: [], mounted: false, ok: false, growing: 0, focus: null };
const nFromRange = (v) => Math.round(12 * Math.pow(30000 / 12, v / 1000));
function rebuildSea() {
  sea.n = nFromRange(+$("#p-range").value);
  sea.list = makeMemories(sea.n, sea.mix).concat(sea.extra);
  $("#p-n").textContent = sea.list.length.toLocaleString("zh-CN");
  $$("#p-mix button").forEach((b) => b.classList.toggle("on", b.dataset.mix === sea.mix));
  if (!sea.ok) return;
  window.MemFish.set(sea.list);
  const s = window.MemFish.stats(), M = s.M, pct = (v) => Math.round(v * 100) + "%";
  $("#sea-count").textContent = s.N.toLocaleString("zh-CN") + " 件事";
  $("#p-morph").textContent = `体长 ${M.L.toFixed(0)} · 鳍长开 ${pct(M.t1)} · 像鲸 ${pct(M.t2)} · 再往后 ${M.t3.toFixed(2)} · 飘带 ${M.ribbons} 条`;
  $("#sea-legend").innerHTML = window.MemFish.galaxies().map((g) =>
    `<button type="button" data-gal="${g.id}" style="--c: rgb(${g.color.join(",")})" class="${sea.focus === g.id ? "on" : ""}"><i></i>${g.name}<b>${s.counts[g.id].toLocaleString("zh-CN")}</b></button>`).join("");
}
function enterSea() {
  if (!sea.mounted) {
    sea.mounted = true;
    sea.ok = !!(window.MemFish && window.MemFish.mount($("#sea"), { onPick: showCard, onHover: showTip }));
    if (!sea.ok) $("#sea-count").textContent = "这台电脑开不了 WebGL，原型里看不到鱼";
    rebuildSea();
  } else if (sea.ok) window.MemFish.start();
}
function fmtDay(iso) { const d = new Date(iso); return `${d.getMonth() + 1} 月 ${d.getDate()} 日`; }
function galOf(m) { return { fact: "about", preference: "about", plan: "about", event: "about", other: "about" }[m.kind] || m.kind; }
function showTip(m, x, y) {
  const tip = $("#sea-tip");
  tip.classList.toggle("on", !!m);
  if (!m) return;
  tip.textContent = m.content;
  tip.style.left = Math.min(x + 16, innerWidth - 280) + "px";
  tip.style.top = Math.max(8, y - 40) + "px";
}
function showCard(m, related) {
  const card = $("#sea-card");
  card.classList.remove("on");
  if (!m) return;
  const gid = galOf(m), g = window.MemFish.galaxies().find((x) => x.id === gid);
  card.style.setProperty("--c", `rgb(${g.color.join(",")})`);
  card.innerHTML = `<div class="kind"><i></i>${GAL_NAME[gid]}</div><p></p><div class="meta">${fmtDay(m.created_at)}${m.source ? " · " + m.source : ""}</div>` +
    (related.length ? `<div class="rel">说的是同一件事${related.slice(0, 3).map((r) => `<button type="button" data-id="${r.id}">${fmtDay(r.created_at)} · ${r.content}</button>`).join("")}</div>` : "") +
    `<div class="row"><button type="button" class="tbtn">更正</button><button type="button" class="tbtn">否定</button><button type="button" class="tbtn" data-back>回到整条鱼</button></div>`;
  card.querySelector("p").textContent = m.content;
  void card.offsetWidth;
  card.classList.add("on");
}
$("#sea-card").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.id) window.MemFish.pick(b.dataset.id);
  else if ("back" in b.dataset) window.MemFish.pick(null);
});
$("#sea-legend").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  sea.focus = sea.focus === b.dataset.gal ? null : b.dataset.gal;
  window.MemFish.focusKind(sea.focus);
  $$("#sea-legend button").forEach((x) => x.classList.toggle("on", x.dataset.gal === sea.focus));
});
$("#sea-q").addEventListener("input", (e) => {
  const q = e.target.value.trim(), hit = sea.ok ? window.MemFish.search(q) : 0;
  $("#sea-hit").textContent = q ? `${hit.toLocaleString("zh-CN")} 颗` : "";
});
wireComposer($("#sea-composer"), (text) => {          // 告诉她一件事：多一颗星，长在鱼头（最新的在头上）
  const m = { id: "x" + sea.extra.length, kind: "fact", content: text, topic: null, created_at: new Date().toISOString(), source: "你说的" };
  sea.extra.push(m);
  rebuildSea();
  if (sea.ok) window.MemFish.pick(m.id);
});

/* ---------- 原型控制 ---------- */
$$("#p-period button").forEach((b) => b.addEventListener("click", () => setPeriod(b.dataset.p)));
let rangeRaf = 0;
$("#p-range").addEventListener("input", () => { cancelAnimationFrame(rangeRaf); rangeRaf = requestAnimationFrame(rebuildSea); });
$$("#p-mix button").forEach((b) => b.addEventListener("click", () => { sea.mix = b.dataset.mix; rebuildSea(); }));
$("#p-grow").addEventListener("click", () => {
  clearInterval(sea.growing);
  go("sea");
  const range = $("#p-range");
  let v = 0;
  range.value = 0; rebuildSea();
  sea.growing = setInterval(() => {
    v += 5; range.value = v; rebuildSea();
    if (v >= 1000) clearInterval(sea.growing);
  }, 140);
});
$("#p-intro").addEventListener("click", () => { go("home"); playIntro(); });

/* ---------- 键盘 ---------- */
window.addEventListener("keydown", (e) => {
  const typing = e.target.matches && e.target.matches("textarea, input");
  if (e.key === "Escape") {
    if (voice.on) hangUp();
    else if (body.classList.contains("in-sea") && $("#sea-card").classList.contains("on")) window.MemFish.pick(null);
    else go("home");
    if (typing) e.target.blur();
  } else if (e.key === " " && !typing && !body.classList.contains("in-sea")) { e.preventDefault(); voice.on ? hangUp() : startCall(); }
});

/* ---------- 开始 ---------- */
setPeriod(new URLSearchParams(location.search).get("p") || autoPeriod());
$("#p-n").textContent = nFromRange(+$("#p-range").value).toLocaleString("zh-CN");
$$("#p-mix button").forEach((b) => b.classList.toggle("on", b.dataset.mix === sea.mix));
wake();
if (new URLSearchParams(location.search).has("nointro")) { $("#intro").classList.add("out"); $("#intro-icon").classList.add("gone"); say(HELLO[root.dataset.p]); }
else playIntro();
const START = new URLSearchParams(location.search).get("go");
if (START) go(START);
