// 记忆星图（12-04 第二版）：她记得的事不是一张列表，是一片星空。
// 主人对第一版说的：会闪；要像图标的动画那样丝滑；排列要有意义；点一颗星要能飞进去，视角能跟着、也能自己转。
// 这一版的做法：
//   · 不闪：星不再各自忽明忽暗（第一版每颗星的亮度按各自的相位抖，几百颗叠起来就是闪）；
//     亮暗只表示新旧，变化（悬停、搜索、点开）都是缓过去的，不跳。展开 / 收起时画布不再重排、不留空帧。
//   · 丝滑：镜头有“目标”，每帧向目标缓过去（和图标的晨星一样慢慢到位）；整片星空极慢地轻轻摆动，带一点景深，
//     近的星走得快、远的走得慢，所以是“空间”而不是一张贴图。
//   · 有意义的排列：
//       关于你 = 旋臂星系，一条旋臂一种（你的事、喜好、计划、经历），越靠近核心越新；
//       她自己 = 一圈星环，从顶上顺时针由旧到新；
//       她学到的 / 她在网上学会的 = 晶体，说的是同一件事的挨在一起；
//       聊过的事 = 斜贯过去的一道银河，按日子从左下流到右上，标出月份。
//     连接不是直线：同一片里连成星座（弯的光丝）；说到同一件事的两颗星之间有神经突触一样的细丝。
//   · 点一颗星：镜头飞过去、拉近，相关的星亮起并标出一句话；默认“跟随”：视角绕着这颗星慢慢转；
//     拖动就变成自由看，按“跟随”回来；← → 在同一片里按时间走到上一颗 / 下一颗。
// 只用 canvas，不依赖别的库；“减少动态效果”时不摆动、不流动，镜头直接到位。
(function () {
  "use strict";
  const TAU = Math.PI * 2;
  const GALAXIES = [   // id, 名字, 包含的类别, 形状, 颜色, 景深
    { id: "about", name: "关于你", kinds: ["fact", "preference", "plan", "event", "other"], form: "spiral", color: [242, 141, 184], z: 0 },
    { id: "self", name: "她自己", kinds: ["self"], form: "ring", color: [201, 167, 245], z: -0.18 },
    { id: "lesson", name: "她学到的", kinds: ["lesson"], form: "crystal", color: [150, 228, 212], z: 0.14 },
    { id: "knowledge", name: "她在网上学会的", kinds: ["knowledge"], form: "crystal", color: [170, 206, 255], z: 0.24 },
    { id: "episode", name: "聊过的事", kinds: ["episode"], form: "stream", color: [255, 206, 168], z: 0 },
  ];
  const ARMS = { fact: "你的事", preference: "喜好", plan: "计划", event: "经历", other: "其他" };
  // 每片星系的中心（世界坐标，和画布大小无关：缩放窗口只动镜头，不重排星）
  const CENTERS = { about: [-0.32, 0.02], self: [0.42, -0.30], lesson: [0.46, 0.30], knowledge: [0.02, -0.42], episode: [0, 0] };
  const HOME = { x: 0, y: 0, z: 0, k: 1, yaw: 0, pitch: -0.2, ox: 0 };
  const reduce = () => !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);

  function hash(s) {            // 稳定的伪随机：同一条记忆每次都在同一个位置
    let h = 2166136261;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    return (h >>> 0) / 4294967295;
  }
  function rnd(id, k) { return hash(id + "#" + k); }
  function bigrams(text) {
    const t = String(text || "").replace(/[\s，。、！？；：“”‘’（）()《》【】,.!?;:'"\-—…·]/g, "");
    const out = new Set();
    for (let i = 0; i < t.length - 1; i++) out.add(t.slice(i, i + 2));
    return out;
  }
  function rgba(c, a) { return `rgba(${c[0]},${c[1]},${c[2]},${a})`; }
  function mix(c, d, k) { return [0, 1, 2].map((i) => Math.round(c[i] + (d[i] - c[i]) * k)); }
  function ease(cur, goal, a) { return cur + (goal - cur) * a; }
  function short(s, n) { s = String(s || "").replace(/\s+/g, " "); return s.length > n ? s.slice(0, n) + "…" : s; }

  // 说到同一件事的几条排在一起（晶体里就挨着）：按少见的双字词重合度连成几簇，大簇在前，簇里新的在前
  function clusterOrder(ms) {
    const byTime = (a, b) => (b.created_at || 0) - (a.created_at || 0);
    if (ms.length < 3 || ms.length > 600) return [...ms].sort(byTime);
    const words = ms.map((m) => bigrams(m.content)), df = new Map();
    for (const w of words) for (const x of w) df.set(x, (df.get(x) || 0) + 1);
    const common = Math.max(3, ms.length * 0.15);
    const rare = words.map((w) => new Set([...w].filter((x) => df.get(x) <= common)));
    const up = ms.map((_, i) => i), find = (i) => (up[i] === i ? i : (up[i] = find(up[i])));
    for (let i = 0; i < ms.length; i++) for (let j = i + 1; j < ms.length; j++) {
      let sc = 0;
      for (const x of rare[i]) if (rare[j].has(x)) sc += 1 / Math.log(2 + df.get(x));
      if (sc / Math.sqrt(Math.max(1, rare[i].size) * Math.max(1, rare[j].size)) >= 0.22) up[find(i)] = find(j);
    }
    const groups = new Map();
    ms.forEach((m, i) => { const r = find(i); if (!groups.has(r)) groups.set(r, []); groups.get(r).push(m); });
    return [...groups.values()].map((g) => g.sort(byTime))
      .sort((a, b) => b.length - a.length || (b[0].created_at || 0) - (a[0].created_at || 0)).flat();
  }

  const Sky = {
    root: null, canvas: null, ctx: null, tip: null, onOpen: null, onMode: null,
    stars: [], links: [], threads: [], groups: [], marks: [], byId: {}, query: "", hits: null,
    cam: { ...HOME }, goal: { ...HOME }, follow: true, open: false,
    w: 0, h: 0, dpr: 1, S: 300, unit: 1,
    hover: null, picked: null, drag: null, raf: 0, last: 0, t0: (typeof performance !== "undefined" ? performance.now() : 0),
    sprites: {}, dust: [], labelA: 0,

    mount(root, opts) {
      this.root = root; this.onOpen = (opts && opts.onOpen) || null; this.onMode = (opts && opts.onMode) || null;
      this.canvas = root.querySelector("canvas");
      this.ctx = this.canvas.getContext("2d");
      this.tip = root.querySelector(".sky-tip");
      new ResizeObserver(() => this.resize()).observe(root);
      const c = this.canvas;
      c.addEventListener("contextmenu", (e) => e.preventDefault());
      c.addEventListener("pointermove", (e) => this.move(e));
      c.addEventListener("pointerleave", () => { if (!this.drag) { this.hover = null; this.tipOff(); } });
      c.addEventListener("pointerdown", (e) => {
        const turn = e.button === 2 || e.shiftKey;
        this.drag = { x: e.clientX, y: e.clientY, lx: e.clientX, ly: e.clientY, lt: performance.now(), vx: 0, vy: 0, turn, moved: false };
        c.setPointerCapture(e.pointerId);
      });
      c.addEventListener("pointerup", (e) => {
        const d = this.drag; this.drag = null;
        if (!d) return;
        if (!d.moved) { const s = this.pick(e); if (s) this.select(s, true); return; }
        if (!d.turn && !reduce()) {                       // 松手后再滑一小段，慢慢停
          const [wx, wy, wz] = this.screenToWorld(-d.vx * 140, -d.vy * 140, this.goal);
          this.goal.x += wx; this.goal.y += wy; this.goal.z += wz;
        }
      });
      c.addEventListener("wheel", (e) => this.wheel(e), { passive: false });
      c.addEventListener("dblclick", () => { this.setFollow(false); Object.assign(this.goal, HOME, { ox: this.goal.ox }); this.kick(); });
      document.addEventListener("visibilitychange", () => this.kick());
      new MutationObserver(() => { this.sprites = {}; this.kick(); }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-p"] });
      this.resize();
      this.cam = { ...this.goal };
    },

    wheel(e) {                                    // 滚轮远近：跟随时绕着那颗星拉近；否则拉近鼠标下面那一点（那一点不动，见 glide）
      e.preventDefault();
      const g = this.goal, k = Math.min(6, Math.max(0.5, g.k * Math.exp(-e.deltaY * 0.0015)));
      if (!(this.picked && this.follow)) {
        const r = this.canvas.getBoundingClientRect();
        const px = e.clientX - r.left - this.w / 2 - g.ox, py = e.clientY - r.top - this.h / 2;
        const f = 1 / g.k - 1 / k;
        const [wx, wy, wz] = this.screenToWorld(px * f, py * f, { ...g, k: 1 });
        g.x += wx; g.y += wy; g.z += wz;
      }
      g.k = k; this.kick();
    },

    resize() {
      if (!this.root) return;
      const r = this.root.getBoundingClientRect();
      this.dpr = Math.min(2, window.devicePixelRatio || 1);
      const w = Math.max(1, r.width), h = Math.max(1, r.height);
      const open = this.root.dataset.open === "1";
      const S = open ? Math.min(w, h * 1.5) * 0.5 : 300;
      if (w !== this.w || h !== this.h) {
        this.w = w; this.h = h;
        this.canvas.width = Math.round(w * this.dpr); this.canvas.height = Math.round(h * this.dpr);
        this.canvas.style.width = w + "px"; this.canvas.style.height = h + "px";
        this.makeDust();
      }
      this.cam.k *= this.S / S; this.S = S;                 // 换了比例尺，镜头里的大小不跳
      if (open !== this.open) {
        this.open = open; this.hover = null; this.tipOff();
        if (!open) { this.picked = null; this.emitMode(); }
        Object.assign(this.goal, open ? HOME : this.fitView());
      } else if (!open) Object.assign(this.goal, this.fitView());
      this.draw(performance.now());                          // 改了画布大小会清空它：马上补一帧，不留空帧
      this.kick();
    },

    fitView() {                                   // 收着：整片星空斜躺着，放进那一线里
      const v = { ...HOME, pitch: -0.95, ox: 0 };
      if (!this.stars.length) return v;
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const s of this.stars) {
        const p = this.project(s.x, s.y, s.z, { ...v, k: 1 });
        if (!p) continue;
        x0 = Math.min(x0, p[0]); x1 = Math.max(x1, p[0]); y0 = Math.min(y0, p[1]); y1 = Math.max(y1, p[1]);
      }
      if (!isFinite(x0)) return v;
      const mid = this.screenToWorld((x0 + x1) / 2 - this.w / 2, (y0 + y1) / 2 - this.h / 2, { ...v, k: 1 });
      // 星图藏着时宽高只有 1：算出来是负数，开方得 NaN，渐变就报错（网页自检抓到的）。至少 0.2
      v.k = Math.max(0.2, Math.min(1.4, (this.w - 40) / Math.max(1, x1 - x0), (this.h - 24) / Math.max(1, y1 - y0)));
      v.x = mid[0]; v.y = mid[1]; v.z = mid[2];
      return v;
    },

    // ---------------------------------------------------------------- 镜头
    project(x, y, z, c, S) {                      // 世界 → 屏幕：先转（偏航、俯仰），再按景深放大
      let X = x - c.x, Y = y - c.y, Z = z - c.z;
      const cy = Math.cos(c.yaw), sy = Math.sin(c.yaw), cp = Math.cos(c.pitch), sp = Math.sin(c.pitch);
      const X1 = X * cy + Z * sy, Z1 = -X * sy + Z * cy;
      const Y2 = Y * cp - Z1 * sp, Z2 = Y * sp + Z1 * cp;
      const den = 1 - Z2 * 0.32 * Math.sqrt(c.k);            // 拉得越近，景深越明显：像飞进去
      if (!(den >= 0.14)) return null;                        // 已经飞过去了（算不出来的 NaN 也当看不见）
      const f = 1 / den, s = (S || this.S) * c.k * f;
      return [this.w / 2 + c.ox + X1 * s, this.h / 2 + Y2 * s, f];
    },
    screenToWorld(dx, dy, c) {                    // 屏幕上的一段位移 → 世界里的（在镜头面上）
      const s = this.S * c.k, X = dx / s, Y = dy / s;
      const cy = Math.cos(c.yaw), sy = Math.sin(c.yaw), cp = Math.cos(c.pitch), sp = Math.sin(c.pitch);
      return [X * cy + Y * sp * sy, Y * cp, X * sy - Y * sp * cy];
    },
    cardRoom() { return this.open && this.w > 640 ? -Math.min(200, this.w * 0.2) : 0; },

    select(s, open) {                             // 飞到这颗星：拉近，默认跟随
      this.picked = s; this.hover = null; this.tipOff();
      Object.assign(this.goal, { x: s.x, y: s.y, z: s.z, k: Math.max(this.goal.k, 2.6), ox: this.cardRoom() });
      this.follow = true; this.emitMode();
      if (open && this.onOpen) this.onOpen(s.m, s);
      this.kick();
    },
    step(dir) {                                   // ← →：同一片里按时间走到上一颗 / 下一颗
      const s = this.picked;
      if (!s) return false;
      const gr = this.groups.find((g) => g.g === s.g);
      const list = [...gr.stars].sort((a, b) => (a.m.created_at || 0) - (b.m.created_at || 0));
      const o = list[list.indexOf(s) + dir];
      if (o) this.select(o, true);
      return !!o;
    },
    setFollow(on) {
      this.follow = !!on;
      if (on && this.picked) Object.assign(this.goal, { x: this.picked.x, y: this.picked.y, z: this.picked.z, k: Math.max(this.goal.k, 2.6) });
      this.emitMode(); this.kick();
    },
    emitMode() { if (this.onMode) this.onMode({ picked: !!this.picked, follow: this.follow }); },
    unpick() { this.picked = null; this.goal.ox = 0; this.emitMode(); this.kick(); },

    // ---------------------------------------------------------------- 数据 → 星
    set(memories, query) {
      const list = (memories || []).filter((m) => m && m.id && m.content);
      const key = list.map((m) => m.id + (m.updated_at || "")).join("|");
      this.query = (query || "").trim();
      if (key !== this.key) {
        const first = !this.key;
        this.key = key; this.mems = list; this.layout();
        if (this.root && !this.open) Object.assign(this.goal, this.fitView());
        if (first) this.cam = { ...this.goal };              // 第一次：镜头直接到位，星慢慢亮起来
      }
      this.filter(); this.kick();
    },

    filter() {
      const q = this.query.toLowerCase();
      if (!q) { this.hits = null; return; }
      const words = q.split(/\s+/).filter(Boolean);
      this.hits = new Set(this.stars.filter((s) => {
        const hay = (s.m.content + " " + (s.m.evidence || "") + " " + (s.m.tags || []).join(" ")).toLowerCase();
        return words.every((w) => hay.includes(w));
      }).map((s) => s.m.id));
    },

    layout() {
      const mems = this.mems || [];
      const now = Date.now() / 1000;
      const old = this.byId;                                  // 已有的星从原来的位置缓过去，新的星慢慢亮起来
      this.stars = []; this.links = []; this.threads = []; this.groups = []; this.marks = []; this.byId = {};
      const home = (m) => GALAXIES.find((g) => g.kinds.includes(m.kind)) || GALAXIES[0];
      const present = GALAXIES.filter((g) => mems.some((m) => home(m) === g));
      const solo = present.length === 1 || (present.length === 2 && present.some((x) => x.id === "episode"));
      for (const g of present) {
        let ms = mems.filter((m) => home(m) === g);
        ms = g.form === "crystal" ? clusterOrder(ms) : ms.sort((a, b) => (b.created_at || 0) - (a.created_at || 0));
        const [cx0, cy0] = CENTERS[g.id] || [0, 0];
        const cx = solo && g.id !== "episode" ? 0 : cx0, cy = solo && g.id !== "episode" ? 0 : cy0;
        const n = ms.length;
        const R = (g.form === "stream" ? 1 : Math.min(0.42, 0.07 + 0.034 * Math.sqrt(n))) * (solo ? 1.5 : 1);
        const group = { g, cx, cy, cz: g.z, R, stars: [], arms: [] };
        const pos = this.place(g, ms, cx, cy, R, group);
        ms.forEach((m, i) => {
          const p = pos[i];
          const age = Math.max(0, now - (m.created_at || now)) / 86400;
          const was = old && old[m.id];
          const s = { m, g, x: p[0], y: p[1], z: g.z + p[2], lat: p[3], i,
            bright: 0.32 + 0.68 * Math.exp(-age / 40), size: (m.core ? 1.35 : 1) * (g.form === "stream" ? 0.75 : 1),
            words: bigrams(m.content), sx: NaN, sy: NaN, sf: 0,
            dx: was ? was.dx : p[0], dy: was ? was.dy : p[1], dz: was ? was.dz : g.z + p[2], a: was ? was.a : 0, grow: was ? was.grow : 1,
            // 每颗星自己的呼吸（周期、起点各不相同，整片像海面一样起伏，不会一起闪）、光芒的角度、轻轻漂的方向
            ph: rnd(m.id, "ph"), per: 3.4 + 3.2 * rnd(m.id, "per"), tw: 0.7 + 0.9 * rnd(m.id, "tw"),
            rot: rnd(m.id, "rot") * TAU, spin: (rnd(m.id, "spin") - 0.5) * 0.05,
            fx: rnd(m.id, "fx") * TAU, fy: rnd(m.id, "fy") * TAU, fp: 9 + 8 * rnd(m.id, "fp"), br: 0.5, glow: 1 };
          this.stars.push(s); group.stars.push(s); this.byId[m.id] = s;
        });
        this.groups.push(group);
        this.threads.push(...this.constellation(group));
      }
      if (this.picked) this.picked = this.byId[this.picked.m.id] || null;
      if (this.hover) this.hover = this.byId[this.hover.m.id] || null;
      this.synapses();
      if (!this.dust.length) this.makeDust();
    },

    place(g, ms, cx, cy, R, group) {
      const j = (m, k) => rnd(m.id, k) - 0.5;
      const n = ms.length;
      if (g.form === "spiral") {             // 一条旋臂一种；越靠近核心越新
        const kinds = Object.keys(ARMS).filter((k) => ms.some((m) => (ARMS[m.kind] ? m.kind : "other") === k));
        const arms = kinds.map((k, a) => ({ kind: k, name: ARMS[k], th0: (a / kinds.length) * TAU - Math.PI / 2, list: [] }));
        const at = new Map(arms.map((a) => [a.kind, a]));
        const out = new Array(n);
        ms.forEach((m, i) => at.get(ARMS[m.kind] ? m.kind : "other").list.push(i));
        for (const arm of arms) {
          const L = arm.list.length;
          arm.list.forEach((idx, r) => {
            const m = ms[idx], f = Math.sqrt((r + 0.8) / (L + 0.8));
            const th = arm.th0 + f * 2.7 + j(m, "a") * 0.32;
            const rr = R * (0.12 + 0.88 * f) * (0.94 + j(m, "r") * 0.18);
            out[idx] = [cx + Math.cos(th) * rr * 1.15, cy + Math.sin(th) * rr * 0.78, j(m, "z") * 0.08 * (1.2 - f)];
          });
          const th = arm.th0 + 2.7 + 0.35, rr = R * 1.12;
          group.arms.push({ name: arm.name, x: cx + Math.cos(th) * rr * 1.15, y: cy + Math.sin(th) * rr * 0.78 });
        }
        return out;
      }
      if (g.form === "ring") {               // 一圈星环：从顶上顺时针，由旧到新
        return ms.map((m, i) => {
          const th = ((n - 1 - i) / Math.max(1, n)) * TAU + j(m, "a") * 0.2 - Math.PI / 2;
          const r = R * (0.92 + j(m, "r") * 0.16);
          return [cx + Math.cos(th) * r, cy + Math.sin(th) * r * 0.62, Math.sin(th) * 0.06];
        });
      }
      if (g.form === "crystal") {            // 六角晶格，一圈一圈往外长；说同一件事的排在一起，就挨着
        const s = R / Math.max(1.4, Math.sqrt(n) * 0.95);
        return ms.map((m, i) => {
          const ax = hexSpiral(i);
          const x = s * (ax[0] + ax[1] / 2) * 1.06, y = s * ax[1] * 0.92;
          return [cx + x + j(m, "x") * s * 0.12, cy + y + j(m, "y") * s * 0.12, j(m, "z") * 0.05, ax];
        });
      }
      // stream：一道斜贯画面的银河，按日子从左下流到右上（新的在右上），越新越近
      let month = "";
      const out = ms.map((m, i) => {
        const t = n <= 1 ? 0.5 : 1 - i / (n - 1);
        const bx = -0.95 + t * 1.9, by = 0.5 - t * 1.0;
        const wob = Math.sin(t * 5.2) * 0.06;
        const spread = (j(m, "s") + j(m, "s2")) * 0.13;
        return [bx + spread * 0.6 + wob * 0.4, by + spread + wob, (t - 0.5) * 0.5];
      });
      for (let i = n - 1; i >= 0; i--) {     // 每个月第一颗星旁边标月份
        const d = new Date((ms[i].created_at || 0) * 1000), mo = `${d.getMonth() + 1}月`;
        if (ms[i].created_at && mo !== month) { month = mo; this.marks.push({ text: mo, x: out[i][0], y: out[i][1] + 0.09, z: out[i][2] }); }
      }
      return out;
    },

    constellation(group) {
      const st = group.stars, out = [];
      if (st.length < 2) return out;
      const form = group.g.form;
      if (form === "stream") {             // 按日子串起来：一条细细的时间线
        const byTime = [...st].sort((a, b) => (a.m.created_at || 0) - (b.m.created_at || 0));
        for (let i = 1; i < byTime.length; i++) out.push([byTime[i - 1], byTime[i], 0.5]);
        return out;
      }
      if (form === "crystal") {            // 晶格里挨着的连起来：晶面
        const at = new Map(st.map((s) => [s.lat[0] + "," + s.lat[1], s]));
        for (const s of st) for (const [dq, dr] of [[1, 0], [0, 1], [-1, 1]]) {
          const o = at.get((s.lat[0] + dq) + "," + (s.lat[1] + dr));
          if (o) out.push([s, o, 0.9]);
        }
        return out;
      }
      if (form === "ring") {
        for (let i = 0; i < st.length; i++) out.push([st[i], st[(i + 1) % st.length], 0.8]);
        if (st.length === 2) out.pop();
        return out;
      }
      // 旋臂：同一条臂上由新到旧连成一串（星座的骨架），臂和核心之间由最近的一颗接上
      const arms = new Map();
      for (const s of st) { const k = ARMS[s.m.kind] ? s.m.kind : "other"; if (!arms.has(k)) arms.set(k, []); arms.get(k).push(s); }
      const heads = [];
      for (const list of arms.values()) {
        for (let i = 1; i < list.length; i++) out.push([list[i - 1], list[i], 1]);
        heads.push(list[0]);
      }
      for (let i = 1; i < heads.length; i++) out.push([heads[i - 1], heads[i], 0.6]);
      return out;
    },

    synapses() {                           // 说到同一件事的两颗星：神经突触一样的细丝（每颗最多两根）
      const st = this.stars;
      if (st.length < 3 || st.length > 1500) return;
      const df = new Map();
      for (const s of st) for (const w of s.words) df.set(w, (df.get(w) || 0) + 1);
      const common = Math.max(3, st.length * 0.12);
      const index = new Map();
      st.forEach((s, i) => { s.rare = new Set([...s.words].filter((w) => df.get(w) <= common)); for (const w of s.rare) { if (!index.has(w)) index.set(w, []); index.get(w).push(i); } });
      const seen = new Set(this.threads.map(([a, b]) => a.m.id + b.m.id));
      const deg = new Map();
      const cand = [];
      st.forEach((s, i) => {
        const score = new Map();
        for (const w of s.rare) for (const j of index.get(w)) if (j > i) score.set(j, (score.get(j) || 0) + 1 / Math.log(2 + df.get(w)));
        for (const [j, sc] of score) {
          const o = st[j];
          const v = sc / Math.sqrt(Math.max(1, s.rare.size) * Math.max(1, o.rare.size));
          if (v >= 0.22) cand.push([v, s, o]);
        }
      });
      cand.sort((a, b) => b[0] - a[0]);
      for (const [v, a, b] of cand) {
        if ((deg.get(a) || 0) >= 2 || (deg.get(b) || 0) >= 2 || seen.has(a.m.id + b.m.id) || seen.has(b.m.id + a.m.id)) continue;
        this.links.push({ a, b, v, seed: rnd(a.m.id + b.m.id, "l") });
        deg.set(a, (deg.get(a) || 0) + 1); deg.set(b, (deg.get(b) || 0) + 1);
        if (this.links.length > st.length * 1.2) break;
      }
    },

    makeDust() {                           // 远处的星尘：在星系后面，镜头摆动时走得慢（景深）
      this.dust = Array.from({ length: 240 }, (_, i) => [(hash("d" + i) - 0.5) * 4.2, (hash("e" + i) - 0.5) * 2.8, -0.6 - hash("g" + i) * 1.4, hash("f" + i)]);
    },

    // 镜头的位置和远近一起往目标走（12-05 他说“往前推又往后跳一下”）。
    // 以前位置、远近各缓各的：屏幕上的位置是两者相乘，于是滚轮拉近时鼠标下那一点先往外偏三十来像素再回来，
    // 点星时那颗星先往外跑一截再飞回中间。现在绕“不动点”缩放：找出从现在到目标屏幕上不动的那一点，
    // 远近按倍数缓（对数空间，1-exp(-dt/0.32) 逼近），位置跟着倍数算出来——鼠标下那一点钉住不动，
    // 点的那颗星沿直线进到中间，镜头在两点之间走直线。远近不变时（只是平移）照常缓过去。
    glide(c, g, a) {
      const r = Math.log(g.k / c.k);
      if (!(Math.abs(r) > 1e-4)) {
        for (const key of ["x", "y", "z", "k"]) c[key] = ease(c[key], g[key], a);
        return;
      }
      const k = c.k * Math.exp(r * a), s = c.k / k;
      for (const key of ["x", "y", "z"]) {
        const p = (g.k * g[key] - c.k * c[key]) / (g.k - c.k);    // 不动点：(p-c)·k = (p-g)·k目标
        c[key] = p + (c[key] - p) * s;
      }
      c.k = k;
    },

    // ---------------------------------------------------------------- 每帧：镜头和星都向目标缓过去
    tick(t) {
      const still = reduce();
      const dt = Math.min(0.05, Math.max(0, (t - (this.last || t)) / 1000)); this.last = t;
      const a = still ? 1 : 1 - Math.exp(-dt / 0.32), b = still ? 1 : 1 - Math.exp(-dt / 0.22);
      const g = this.goal, c = this.cam;
      if (this.picked && this.follow && !this.drag) {
        g.x = this.picked.x; g.y = this.picked.y; g.z = this.picked.z;
        if (!still) g.yaw += dt * 0.07;                       // 跟随：绕着这颗星慢慢转
      }
      // 转角只走近路（12-05 他说的“打开之后星辰飞速旋转”）：跟随时 yaw 一直加，看 20 分钟攒了十几圈，
      // 一复位 / 收起再打开（目标回到 0）镜头就把十几圈全转回去，一帧两百多度。目标挪到离镜头最近的那一圈，整圈的数一起扣掉。
      g.yaw += Math.round((c.yaw - g.yaw) / TAU) * TAU;
      if (Math.abs(c.yaw) > TAU) { const n = Math.trunc(c.yaw / TAU) * TAU; c.yaw -= n; g.yaw -= n; }
      this.glide(c, g, a);
      for (const key of ["yaw", "pitch", "ox"]) c[key] = ease(c[key], g[key], a);
      const focus = this.hover || this.picked;
      const around = (f) => {                                   // 这颗星和连着它的星
        const out = new Set();
        if (!f) return out;
        out.add(f);
        for (const l of this.links) { if (l.a === f) out.add(l.b); if (l.b === f) out.add(l.a); }
        for (const [p, q] of this.threads) { if (p === f) out.add(q); if (q === f) out.add(p); }
        return out;
      };
      this.near = around(this.picked);                          // 点开的那颗一直亮着；悬停别的星时两边都亮
      const lit = new Set([...this.near, ...around(this.hover)]);
      this.lit = lit;
      for (const s of this.stars) {
        s.dx = ease(s.dx, s.x, a); s.dy = ease(s.dy, s.y, a); s.dz = ease(s.dz, s.z, a);
        const target = s.bright * ((this.hits && !this.hits.has(s.m.id)) ? 0.15 : 1) * (focus && !lit.has(s) ? 0.22 : 1);
        s.a = ease(s.a, target, b);
        s.grow = ease(s.grow, s === this.picked ? 1.6 : s === this.hover ? 1.3 : 1, b);
      }
      this.labelA = ease(this.labelA, this.open ? (this.picked && this.follow ? 0.12 : focus ? 0.3 : 0.55) : 0, b);
      // 轻轻摆动（不是闪）：整片一起，几十秒一个来回
      const sway = still ? 0 : 1, T = (t - this.t0) / 1000;
      this.view = { ...c, yaw: c.yaw + sway * 0.09 * Math.sin(T * TAU / 38), pitch: c.pitch + sway * 0.045 * Math.sin(T * TAU / 53) };
      for (const s of this.stars) {
        // 呼吸：慢慢胀开、收回（正弦，三四秒到六七秒一次）；漂：在原地画很小的圈，几秒钟才挪一两个像素
        const u = T / s.per + s.ph;
        s.br = still ? 0.5 : 0.5 + 0.5 * Math.sin(u * TAU);
        s.glow = still ? 1 : 0.9 + 0.06 * Math.sin(T * s.tw * 1.7 + s.fx) + 0.04 * Math.sin(T * s.tw * 2.9 + s.fy);
        const dr = still ? 0 : 0.006;
        const p = this.project(s.dx + dr * Math.sin(T * TAU / s.fp + s.fx), s.dy + dr * Math.cos(T * TAU / (s.fp * 1.3) + s.fy), s.dz, this.view);
        s.sx = p ? p[0] : NaN; s.sy = p ? p[1] : NaN; s.sf = p ? p[2] : 0;
      }
    },

    // ---------------------------------------------------------------- 画
    theme() {
      const p = document.documentElement.dataset.p || "night";
      return p === "night" ? { top: [16, 9, 26], bottom: [34, 15, 44], dust: [255, 236, 248] }
        : p === "day" ? { top: [40, 18, 48], bottom: [78, 30, 66], dust: [255, 232, 222] }
          : { top: [44, 26, 62], bottom: [92, 46, 84], dust: [255, 244, 236] };
    },
    sprite(c) {                            // 一颗星的光：先画好一张小图，每帧贴上去
      const key = c.join(",");
      if (this.sprites[key]) return this.sprites[key];
      const S = 64, cv = document.createElement("canvas"); cv.width = cv.height = S;
      const g = cv.getContext("2d"), grd = g.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2);
      grd.addColorStop(0, "rgba(255,255,255,1)");
      grd.addColorStop(0.12, rgba(mix(c, [255, 255, 255], 0.55), 0.95));
      grd.addColorStop(0.32, rgba(c, 0.38));
      grd.addColorStop(1, rgba(c, 0));
      g.fillStyle = grd; g.fillRect(0, 0, S, S);
      return (this.sprites[key] = cv);
    },
    glowSprite(kind, c) {                  // 一颗星分三层：外面一圈淡淡的光晕、带颜色的光、中间白亮的芯；还有细长的光芒
      const key = kind + c.join(",");
      if (this.sprites[key]) return this.sprites[key];
      const cv = document.createElement("canvas"), g = cv.getContext("2d");
      if (kind === "ray") {                // 一道光芒：中间亮、两头细到没有（不是实心的菱形）
        cv.width = 256; cv.height = 12;
        const lg = g.createLinearGradient(0, 0, 256, 0), w = mix(c, [255, 255, 255], 0.75);
        lg.addColorStop(0, rgba(c, 0)); lg.addColorStop(0.3, rgba(c, 0.25)); lg.addColorStop(0.47, rgba(w, 0.9));
        lg.addColorStop(0.5, "rgba(255,255,255,1)"); lg.addColorStop(0.53, rgba(w, 0.9)); lg.addColorStop(0.7, rgba(c, 0.25)); lg.addColorStop(1, rgba(c, 0));
        g.fillStyle = lg;
        g.beginPath(); g.moveTo(0, 6); g.quadraticCurveTo(128, 1, 256, 6); g.quadraticCurveTo(128, 11, 0, 6); g.fill();
        return (this.sprites[key] = cv);
      }
      const S = 96; cv.width = cv.height = S;
      const grd = g.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2);
      if (kind === "halo") {
        grd.addColorStop(0, rgba(c, 0.42)); grd.addColorStop(0.25, rgba(c, 0.16)); grd.addColorStop(0.6, rgba(c, 0.04)); grd.addColorStop(1, rgba(c, 0));
      } else {                             // core
        grd.addColorStop(0, "rgba(255,255,255,1)"); grd.addColorStop(0.22, "rgba(255,255,255,0.92)");
        grd.addColorStop(0.45, rgba(mix(c, [255, 255, 255], 0.6), 0.45)); grd.addColorStop(1, rgba(c, 0));
      }
      g.fillStyle = grd; g.fillRect(0, 0, S, S);
      return (this.sprites[key] = cv);
    },
    star(s, r, T, still) {                 // 画一颗活的星
      const ctx = this.ctx, c = s.g.color, a = Math.min(1, s.a), br = s.br, x = s.sx, y = s.sy;
      const hR = r * (2.1 + 0.55 * br);                     // 光晕跟着呼吸胀缩
      ctx.globalAlpha = a * (0.5 + 0.35 * br);
      ctx.drawImage(this.glowSprite("halo", c), x - hR, y - hR, hR * 2, hR * 2);
      const cR = r * (1 + 0.1 * br);
      ctx.globalAlpha = a * 0.85;
      ctx.drawImage(this.sprite(c), x - cR, y - cR, cR * 2, cR * 2);
      const kR = r * (0.42 + 0.06 * br);                    // 白亮的芯：轻轻闪烁（几种慢正弦叠起来，不是一亮一灭）
      ctx.globalAlpha = Math.min(1, a * 1.1 * s.glow);
      ctx.drawImage(this.glowSprite("core", c), x - kR, y - kR, kR * 2, kR * 2);
      // 光芒：亮的、常记着的、悬停和点开的星才有；四长四短，慢慢转，长短跟着呼吸
      const big = s === this.picked || s === this.hover;
      if (!(s.m.core || big || (this.open && s.bright > 0.55))) return;
      const L = r * (s.m.core ? 2.3 : 1.6) * (0.85 + 0.25 * br) * (big ? 1.25 : 1);
      const ang = s.rot + (still ? 0 : T * s.spin), ray = this.glowSprite("ray", c), th = Math.max(1.4, r * 0.16);
      ctx.save(); ctx.translate(x, y); ctx.rotate(ang);
      for (let i = 0; i < 4; i++) {
        const long = i % 2 === 0, len = long ? L : L * 0.55;
        ctx.globalAlpha = a * (long ? 0.7 : 0.38) * s.glow;
        ctx.drawImage(ray, -len, -th / 2, len * 2, th);
        ctx.rotate(Math.PI / 4);
      }
      ctx.restore();
    },
    ripple(s, r, T, still) {               // 点开的这颗：一圈一圈慢慢荡开的光，还有三粒小光绕着它转
      const ctx = this.ctx, c = mix(s.g.color, [255, 255, 255], 0.5);
      ctx.strokeStyle = rgba(c, 1); ctx.lineWidth = 1;
      for (let k = 0; k < 2; k++) {
        const u = still ? 0.35 : ((T / 3.6 + k / 2) % 1);
        ctx.globalAlpha = 0.4 * (1 - u) * (1 - u);
        ctx.beginPath(); ctx.arc(s.sx, s.sy, r * (0.9 + 2.2 * u), 0, TAU); ctx.stroke();
      }
      for (let k = 0; k < 3; k++) {
        const ang = (still ? 0 : T * 0.6) + k * TAU / 3, rx = r * 1.55, ry = r * 0.62;
        const ox = Math.cos(ang) * rx, oy = Math.sin(ang) * ry, tilt = -0.45;
        const px = s.sx + ox * Math.cos(tilt) - oy * Math.sin(tilt), py = s.sy + ox * Math.sin(tilt) + oy * Math.cos(tilt);
        ctx.globalAlpha = 0.55 + 0.35 * Math.sin(ang);       // 转到前面亮、转到后面暗
        const m = Math.max(2.5, r * 0.15);
        ctx.drawImage(this.glowSprite("core", s.g.color), px - m, py - m, m * 2, m * 2);
      }
    },
    on(s) { return s.sx === s.sx; },       // 投影得到（没飞过去）

    draw(t) {
      if (!this.ctx || !this.w || this.w < 8 || this.h < 8) return;   // 藏着（宽高只剩 1）时不画
      this.tick(t);
      const ctx = this.ctx, v = this.view, th = this.theme(), still = reduce();
      const k = v.k, focus = this.hover || this.picked, lit = this.lit;
      ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      const bg = ctx.createLinearGradient(0, 0, 0, this.h);
      bg.addColorStop(0, rgba(th.top, 1)); bg.addColorStop(1, rgba(th.bottom, 1));
      ctx.fillStyle = bg; ctx.fillRect(0, 0, this.w, this.h);
      // 星尘：亮度固定，只随景深慢慢移动
      for (const [x, y, z, q] of this.dust) {
        const p = this.project(x, y, z, { ...v, x: v.x * 0.5, y: v.y * 0.5, z: 0, k: Math.max(0.6, Math.sqrt(k)) });
        if (!p) continue;
        const sz = q > 0.85 ? 1.4 : 0.9;
        ctx.fillStyle = rgba(th.dust, 0.07 + q * 0.2);
        ctx.fillRect(p[0], p[1], sz, sz);
      }
      // 星云：每片星系底下一团柔光
      ctx.globalCompositeOperation = "lighter";
      for (const gr of this.groups) {
        if (gr.g.form === "stream") { this.milkyWay(gr); continue; }
        const p = this.project(gr.cx, gr.cy, gr.cz, v);
        if (!p) continue;
        const r = gr.R * this.S * k * p[2] * 1.6;
        const grd = ctx.createRadialGradient(p[0], p[1], 0, p[0], p[1], r);
        grd.addColorStop(0, rgba(gr.g.color, 0.15)); grd.addColorStop(0.5, rgba(gr.g.color, 0.05)); grd.addColorStop(1, rgba(gr.g.color, 0));
        ctx.fillStyle = grd; ctx.beginPath(); ctx.ellipse(p[0], p[1], r * 1.15, r * 0.82, 0, 0, TAU); ctx.fill();
      }
      // 星座：同一片里的弯光丝
      ctx.lineCap = "round";
      for (const [a, b, wgt] of this.threads) {
        if (!this.on(a) || !this.on(b)) continue;
        const near = focus && (a === focus || b === focus);
        const al = Math.min(a.a, b.a) * (a.g.form === "stream" ? 0.2 : 0.32) * wgt * (near ? 2.4 : 1);
        this.curve(a, b, a.g.form === "crystal" ? 0.08 : 0.2, rgba(a.g.color, Math.min(0.8, al)), a.g.form === "crystal" ? 1.1 : 0.9);
      }
      // 突触：说到同一件事的两颗星
      for (const l of this.links) {
        if (!this.on(l.a) || !this.on(l.b)) continue;
        const near = focus && (l.a === focus || l.b === focus);
        const al = Math.min(l.a.a, l.b.a) * (near ? 0.6 : 0.13) * (0.6 + l.v);
        const c = mix(l.a.g.color, l.b.g.color, 0.5);
        this.neuron(l, rgba(mix(c, [255, 255, 255], 0.25), Math.min(0.85, al)), near ? 1.3 : 0.7);
        if (near && !still) this.pulse(l, t, c);
      }
      // 星
      // 12-04 他：“一个亮点加一个菱形框，太简陋太丑”，要会呼吸、有动态。现在每颗星：光晕胀缩、白芯轻轻闪、细光芒慢慢转、原地微微漂
      const T = (t - this.t0) / 1000;
      for (const s of this.stars) {
        if (!this.on(s) || s.sx < -60 || s.sy < -60 || s.sx > this.w + 60 || s.sy > this.h + 60) continue;
        const r = Math.min(40, (6 + 8 * s.bright) * s.size * (this.open ? Math.sqrt(k) : 0.62) * s.sf * s.grow);
        this.star(s, r, T, still);
        if (this.hits && this.hits.has(s.m.id)) {
          ctx.globalAlpha = 0.6; ctx.strokeStyle = rgba(mix(s.g.color, [255, 255, 255], 0.4), 0.8); ctx.lineWidth = 1;
          ctx.beginPath(); ctx.arc(s.sx, s.sy, r * 1.3, 0, TAU); ctx.stroke();
        }
        if (s === this.picked) this.ripple(s, r, T, still);
      }
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "source-over";
      if (this.hover && this.tip && !this.tip.hidden) this.placeTip(this.hover);   // 镜头在动：提示跟着星走
      if (!this.open) return;
      const serif = getComputedStyle(document.body).getPropertyValue("--serif") || "serif";
      ctx.textAlign = "center";
      // 星系、旋臂、月份的名字
      ctx.font = `500 12px ${serif}`;
      for (const gr of this.groups) {
        const col = mix(gr.g.color, [255, 255, 255], 0.4);
        if (gr.g.form !== "stream") {
          const p = this.project(gr.cx, gr.cy + gr.R * 1.08 + 0.05, gr.cz, v);
          if (p) { ctx.fillStyle = rgba(col, this.labelA); ctx.fillText(`${gr.g.name} · ${gr.stars.length}`, p[0], p[1]); }
        }
        const armA = this.labelA * Math.min(1, Math.max(0, (k - 1.3) / 0.6)) * 0.8;
        if (armA > 0.02) {
          ctx.font = `11px ${serif}`;
          for (const arm of gr.arms) {
            const p = this.project(arm.x, arm.y, gr.cz, v);
            if (p) { ctx.fillStyle = rgba(col, armA); ctx.fillText(arm.name, p[0], p[1]); }
          }
          ctx.font = `500 12px ${serif}`;
        }
      }
      const ep = this.groups.find((g) => g.g.form === "stream");
      if (ep && ep.stars.length) {
        const col = mix(ep.g.color, [255, 255, 255], 0.4), s = ep.stars[0];
        if (this.on(s)) { ctx.fillStyle = rgba(col, this.labelA * 0.85); ctx.fillText(`${ep.g.name} · ${ep.stars.length}`, s.sx, s.sy - 18); }
        const mA = this.labelA * Math.min(1, Math.max(0, (k - 1.1) / 0.5)) * 0.7;
        if (mA > 0.02) {
          ctx.font = `11px ${serif}`; ctx.fillStyle = rgba(col, mA);
          for (const mk of this.marks) { const p = this.project(mk.x, mk.y, mk.z, v); if (p) ctx.fillText(mk.text, p[0], p[1]); }
        }
      }
      // 点开一颗星：相关的星旁边标一句
      if (this.picked && this.near && k > 1.6) {
        ctx.font = "12px sans-serif"; ctx.textAlign = "left";
        let n = 0;
        for (const s of this.near) {
          if (s === this.picked || !this.on(s) || n >= 6) continue;
          n++;
          const al = Math.min(0.75, s.a * 1.2) * Math.min(1, (k - 1.6) / 0.6);
          ctx.fillStyle = rgba(th.dust, al);
          ctx.fillText(short(s.m.content, 16), s.sx + 12, s.sy + 4);
        }
        ctx.textAlign = "center";
      }
      if (!this.stars.length) {
        ctx.fillStyle = rgba(th.dust, 0.6); ctx.font = `500 15px ${serif}`;
        ctx.fillText("她还不记得你的事", this.w / 2, this.h / 2 - 6);
        ctx.font = "12px sans-serif"; ctx.fillStyle = rgba(th.dust, 0.4);
        ctx.fillText("聊天时说“记住……”，或者在下面写一件，这里就会亮起第一颗星", this.w / 2, this.h / 2 + 18);
      }
    },

    curve(a, b, bend, color, width) {      // 弯的光丝：控制点在中点外侧（每根弯的方向固定）
      const ctx = this.ctx;
      const x1 = a.sx, y1 = a.sy, x2 = b.sx, y2 = b.sy;
      const mx = (x1 + x2) / 2, my = (y1 + y2) / 2, dx = x2 - x1, dy = y2 - y1;
      const sgn = hash(a.m.id + b.m.id) > 0.5 ? 1 : -1;
      ctx.strokeStyle = color; ctx.lineWidth = width;
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.quadraticCurveTo(mx - dy * bend * sgn, my + dx * bend * sgn, x2, y2); ctx.stroke();
    },
    neuronPts(l) {
      const x1 = l.a.sx, y1 = l.a.sy, x2 = l.b.sx, y2 = l.b.sy;
      const dx = x2 - x1, dy = y2 - y1, s = (l.seed - 0.5) * 0.9;
      return [x1, y1, x1 + dx * 0.3 - dy * s, y1 + dy * 0.3 + dx * s, x1 + dx * 0.7 + dy * s, y1 + dy * 0.7 - dx * s, x2, y2];
    },
    neuron(l, color, width) {               // 神经突触：S 形的细丝，两头各分出一点细枝
      const ctx = this.ctx, p = this.neuronPts(l);
      ctx.strokeStyle = color; ctx.lineWidth = width;
      ctx.beginPath(); ctx.moveTo(p[0], p[1]); ctx.bezierCurveTo(p[2], p[3], p[4], p[5], p[6], p[7]); ctx.stroke();
      ctx.lineWidth = width * 0.6;
      for (const [ox, oy, cx, cy] of [[p[0], p[1], p[2], p[3]], [p[6], p[7], p[4], p[5]]]) {
        const ang = Math.atan2(cy - oy, cx - ox);
        for (const side of [-1, 1]) {
          const a2 = ang + side * 0.7, len = 9 * Math.sqrt(this.view.k);
          ctx.beginPath(); ctx.moveTo(ox + Math.cos(ang) * 4, oy + Math.sin(ang) * 4);
          ctx.quadraticCurveTo(ox + Math.cos(a2) * len * 0.6, oy + Math.sin(a2) * len * 0.6, ox + Math.cos(a2 + side * 0.4) * len, oy + Math.sin(a2 + side * 0.4) * len);
          ctx.stroke();
        }
      }
    },
    pulse(l, t, c) {                        // 光点顺着突触流过去
      const p = this.neuronPts(l), u = ((t * 0.0004 + l.seed) % 1), v = 1 - u;
      const x = v * v * v * p[0] + 3 * v * v * u * p[2] + 3 * v * u * u * p[4] + u * u * u * p[6];
      const y = v * v * v * p[1] + 3 * v * v * u * p[3] + 3 * v * u * u * p[5] + u * u * u * p[7];
      const fade = Math.sin(u * Math.PI);  // 两头淡、中间亮：不是一闪一闪地跳回起点
      this.ctx.globalAlpha = 0.85 * fade; this.ctx.drawImage(this.sprite(c), x - 6, y - 6, 12, 12); this.ctx.globalAlpha = 1;
    },
    milkyWay(gr) {                          // 聊过的事：一道柔软的银河带（和星一样有景深）
      const ctx = this.ctx, v = this.view, steps = 18;
      for (let i = 0; i <= steps; i++) {
        const f = i / steps, x = -1.1 + 2.2 * f, y = 0.58 - 1.16 * f + Math.sin(f * 5.2) * 0.06;
        const p = this.project(x, y, ((x + 0.95) / 1.9 - 0.5) * 0.5, v);
        if (!p) continue;
        const r = this.S * v.k * p[2] * (0.16 + 0.05 * Math.sin(f * 9 + 1));
        const grd = ctx.createRadialGradient(p[0], p[1], 0, p[0], p[1], r);
        grd.addColorStop(0, rgba(gr.g.color, 0.07)); grd.addColorStop(1, rgba(gr.g.color, 0));
        ctx.fillStyle = grd; ctx.fillRect(p[0] - r, p[1] - r, r * 2, r * 2);
      }
    },

    // ---------------------------------------------------------------- 互动
    pick(e) {
      const r = this.canvas.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
      let best = null, bd = 14 * 14;
      for (const s of this.stars) {
        if ((this.hits && !this.hits.has(s.m.id)) || !this.on(s)) continue;
        const d = (s.sx - px) ** 2 + (s.sy - py) ** 2;
        if (d < bd) { bd = d; best = s; }
      }
      return best;
    },
    move(e) {
      const d = this.drag;
      if (d) {
        const dx = e.clientX - d.lx, dy = e.clientY - d.ly, now = performance.now();
        if (Math.abs(e.clientX - d.x) + Math.abs(e.clientY - d.y) > 3) d.moved = true;
        if (!d.moved) return;
        if (d.turn) {                                       // 右键 / Shift 拖动：转视角
          this.goal.yaw += dx * 0.005; this.goal.pitch = Math.max(-1.25, Math.min(0.6, this.goal.pitch + dy * 0.004));
          this.cam.yaw = this.goal.yaw; this.cam.pitch = this.goal.pitch;
        } else {                                            // 拖动：平移（跟随就松开，变成自由看）
          if (this.picked && this.follow) this.setFollow(false);
          const [wx, wy, wz] = this.screenToWorld(-dx, -dy, this.goal);
          for (const c of [this.goal, this.cam]) { c.x += wx; c.y += wy; c.z += wz; }
          const el = Math.max(1, now - d.lt);
          d.vx = d.vx * 0.6 + (dx / el) * 0.4; d.vy = d.vy * 0.6 + (dy / el) * 0.4;
        }
        d.lx = e.clientX; d.ly = e.clientY; d.lt = now;
        this.tipOff(); this.kick();
        return;
      }
      const s = this.pick(e);
      if (s !== this.hover) { this.hover = s; this.kick(); }
      this.canvas.style.cursor = s ? "pointer" : "grab";
      if (!s || s === this.picked) { this.tipOff(); return; }
      this.tip.textContent = short(s.m.content, 64);
      this.tip.hidden = false;
      this.placeTip(s);
    },
    placeTip(s) {
      if (!this.on(s)) { this.tipOff(); return; }
      const tip = this.tip, tw = tip.offsetWidth, thh = tip.offsetHeight;
      tip.style.left = Math.min(this.w - tw - 8, Math.max(8, s.sx - tw / 2)) + "px";
      tip.style.top = (s.sy - thh - 16 < 8 ? s.sy + 18 : s.sy - thh - 16) + "px";
    },
    tipOff() { if (this.tip) this.tip.hidden = true; },

    visible() { return this.root && this.root.offsetParent !== null && !document.hidden; },
    kick() {                                // 看不见就不画；减少动态效果时只在变化时画一帧
      if (this.raf || !this.visible()) return;
      const loop = (t) => {
        this.raf = 0;
        if (!this.visible()) return;
        this.draw(t);
        if (!reduce()) this.raf = requestAnimationFrame(loop);
      };
      this.raf = requestAnimationFrame(loop);
    },
  };

  function hexSpiral(i) {                    // 第 i 个六角格（轴坐标），从中心一圈一圈往外
    if (i === 0) return [0, 0];
    const dirs = [[1, 0], [1, -1], [0, -1], [-1, 0], [-1, 1], [0, 1]];
    let ring = 1, count = 1;
    while (count + 6 * ring <= i) { count += 6 * ring; ring++; }
    const k = i - count, side = Math.floor(k / ring), step = k % ring;
    let q = dirs[4][0] * ring, r = dirs[4][1] * ring;      // 这一圈的起点，然后沿六条边走
    for (let s = 0; s < side; s++) { q += dirs[s][0] * ring; r += dirs[s][1] * ring; }
    q += dirs[side][0] * step; r += dirs[side][1] * step;
    return [q, r];
  }

  window.MemSky = Sky;
  window.MemSky._hexSpiral = hexSpiral;
})();
