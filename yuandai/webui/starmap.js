// 记忆星图（12-04）：她记得的事不再一打开就是一张列表——一个人的记忆不会像列表一样摆出来给你看。
// 借 DSH 社区“星汐”的点子，做成远黛自己的：
//   · 一条记忆一颗柔光珍珠星，越新越亮、越旧越暗（不会消失）；
//   · 按类别聚成几片星系，每片形状不一样：关于你 = 旋臂星系，她自己 = 一圈星环，她学到的 = 晶体，
//     聊过的事 = 斜贯过去的一道银河（按日子排）；颜色取自守夜图标里的极光（粉、紫、薄荷）和晨光（蜜桃）；
//   · 连接不是直线：同一片里连成星座（弯的光丝）；说到同一件事的两颗星之间，有像神经突触一样的细丝，
//     悬停时亮起，光点顺着它流过去；
//   · 点一颗星：看这条记忆、它背后的原话；能否定、能改（app.js 里同一张卡片）。
// 只用 canvas，不依赖别的库；“减少动态效果”时不闪、不流动。
(function () {
  "use strict";
  const TAU = Math.PI * 2;
  const GOLD = Math.PI * (3 - Math.sqrt(5));
  const GALAXIES = [   // id, 名字, 包含的类别, 形状, 颜色
    { id: "about", name: "关于你", kinds: ["fact", "preference", "plan", "event", "other"], form: "spiral", color: [242, 141, 184] },
    { id: "self", name: "她自己", kinds: ["self"], form: "ring", color: [201, 167, 245] },
    { id: "lesson", name: "她学到的", kinds: ["lesson"], form: "crystal", color: [150, 228, 212] },
    { id: "knowledge", name: "她在网上学会的", kinds: ["knowledge"], form: "crystal", color: [170, 206, 255] },
    { id: "episode", name: "聊过的事", kinds: ["episode"], form: "stream", color: [255, 206, 168] },
  ];
  // 每片星系的中心（以画布短边为单位，0,0 在中间）
  const CENTERS = { about: [-0.32, 0.02], self: [0.42, -0.30], lesson: [0.46, 0.30], knowledge: [0.02, -0.42], episode: [0, 0] };
  const reduce = () => window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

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

  const Sky = {
    root: null, canvas: null, ctx: null, tip: null, onOpen: null,
    stars: [], links: [], threads: [], groups: [], byId: {}, query: "", hits: null,
    view: { x: 0, y: 0, k: 1 }, w: 0, h: 0, dpr: 1, unit: 1,
    hover: null, picked: null, drag: null, raf: 0, t0: performance.now(), sprites: {}, dust: [],

    mount(root, opts) {
      this.root = root; this.onOpen = (opts && opts.onOpen) || null;
      this.canvas = root.querySelector("canvas");
      this.ctx = this.canvas.getContext("2d");
      this.tip = root.querySelector(".sky-tip");
      new ResizeObserver(() => this.resize()).observe(root);
      const c = this.canvas;
      c.addEventListener("pointermove", (e) => this.move(e));
      c.addEventListener("pointerleave", () => { this.hover = null; this.tipOff(); this.kick(); });
      c.addEventListener("pointerdown", (e) => { this.drag = { x: e.clientX, y: e.clientY, vx: this.view.x, vy: this.view.y, moved: false }; c.setPointerCapture(e.pointerId); });
      c.addEventListener("pointerup", (e) => {
        const d = this.drag; this.drag = null;
        if (d && !d.moved) { const s = this.pick(e); this.picked = s; if (s && this.onOpen) this.onOpen(s.m, s); this.kick(); }
      });
      c.addEventListener("wheel", (e) => {
        e.preventDefault();
        const r = c.getBoundingClientRect(), px = e.clientX - r.left - this.w / 2, py = e.clientY - r.top - this.h / 2;
        const k = Math.min(4, Math.max(0.5, this.view.k * Math.exp(-e.deltaY * 0.0015)));
        this.view.x = px - (px - this.view.x) * (k / this.view.k);
        this.view.y = py - (py - this.view.y) * (k / this.view.k);
        this.view.k = k; this.kick();
      }, { passive: false });
      c.addEventListener("dblclick", () => { this.view = { x: 0, y: 0, k: 1 }; this.kick(); });
      document.addEventListener("visibilitychange", () => this.kick());
      new MutationObserver(() => { this.sprites = {}; this.kick(); }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-p"] });
      this.resize();
    },

    resize() {
      if (!this.root) return;
      const r = this.root.getBoundingClientRect();
      this.dpr = Math.min(2, window.devicePixelRatio || 1);
      this.w = Math.max(1, r.width); this.h = Math.max(1, r.height);
      this.canvas.width = Math.round(this.w * this.dpr); this.canvas.height = Math.round(this.h * this.dpr);
      this.canvas.style.width = this.w + "px"; this.canvas.style.height = this.h + "px";
      const open = this.root.dataset.open === "1";
      this.unit = open ? Math.min(this.w, this.h * 1.5) * 0.5 : 300;
      this.layout();
      if (open !== this.open) { this.open = open; this.view = { x: 0, y: 0, k: 1 }; this.picked = null; this.hover = null; this.tipOff(); }
      if (!open) this.fit();
      this.kick();
    },

    fit() {                                 // 收着：整片星空缩小，放进那一线里
      if (!this.stars.length) { this.view = { x: 0, y: 0, k: 1 }; return; }
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const s of this.stars) { x0 = Math.min(x0, s.x); x1 = Math.max(x1, s.x); y0 = Math.min(y0, s.y); y1 = Math.max(y1, s.y); }
      const k = Math.min(1.4, (this.w - 40) / Math.max(1, x1 - x0), (this.h - 24) / Math.max(1, y1 - y0));
      this.view = { x: -(x0 + x1) / 2 * k, y: -(y0 + y1) / 2 * k, k };
    },

    // ---------------------------------------------------------------- 数据 → 星
    set(memories, query) {
      const list = (memories || []).filter((m) => m && m.id && m.content);
      const key = list.map((m) => m.id + (m.updated_at || "")).join("|");
      this.query = (query || "").trim();
      if (key !== this.key) { this.key = key; this.mems = list; this.layout(); }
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
      this.stars = []; this.links = []; this.threads = []; this.groups = []; this.byId = {};
      if (!this.w) return;
      const present = GALAXIES.filter((g) => mems.some((m) => g.kinds.includes(m.kind) || (g.id === "about" && !GALAXIES.some((x) => x.kinds.includes(m.kind)))));
      for (const g of present) {
        const ms = mems.filter((m) => g.kinds.includes(m.kind) || (g.id === "about" && !GALAXIES.some((x) => x.kinds.includes(m.kind))));
        ms.sort((a, b) => (b.created_at || 0) - (a.created_at || 0));            // 新的在前：旋臂里离核心近
        const [cx0, cy0] = CENTERS[g.id] || [0, 0];
        const solo = present.length === 1 || (present.length === 2 && present.some((x) => x.id === "episode"));
        const cx = (solo && g.id !== "episode" ? 0 : cx0) * this.unit, cy = (solo && g.id !== "episode" ? 0 : cy0) * this.unit;
        const n = ms.length;
        const R = (g.form === "stream" ? 1 : Math.min(0.42, 0.07 + 0.034 * Math.sqrt(n))) * this.unit * (solo ? 1.5 : 1);
        const group = { g, cx, cy, R, stars: [] };
        ms.forEach((m, i) => {
          const p = this.place(g.form, m, i, n, cx, cy, R);
          const age = Math.max(0, now - (m.created_at || now)) / 86400;
          const s = { m, g, x: p[0], y: p[1], lat: p[2], i,
            bright: 0.32 + 0.68 * Math.exp(-age / 40), size: (m.core ? 1.35 : 1) * (g.form === "stream" ? 0.75 : 1),
            phase: rnd(m.id, "ph") * TAU, speed: 0.6 + rnd(m.id, "sp") * 1.2, words: bigrams(m.content) };
          this.stars.push(s); group.stars.push(s); this.byId[m.id] = s;
        });
        this.groups.push(group);
        this.threads.push(...this.constellation(group));
      }
      this.synapses();
      this.makeDust();
    },

    place(form, m, i, n, cx, cy, R) {
      const j = (k) => rnd(m.id, k) - 0.5;
      if (form === "spiral") {              // 两条旋臂，新的离核心近
        const f = Math.sqrt((i + 0.6) / (n + 0.6));
        const arm = i % 2 ? Math.PI : 0;
        const th = arm + f * 3.4 + j("a") * 0.5;
        const r = R * f * (0.92 + j("r") * 0.25);
        return [cx + Math.cos(th) * r * 1.15, cy + Math.sin(th) * r * 0.78];
      }
      if (form === "ring") {                // 一圈星环，略带倾斜
        const th = (i / Math.max(1, n)) * TAU + j("a") * 0.25 - Math.PI / 2;
        const r = R * (0.9 + j("r") * 0.22);
        return [cx + Math.cos(th) * r, cy + Math.sin(th) * r * 0.62];
      }
      if (form === "crystal") {             // 六角晶格，一圈一圈往外长
        const ax = hexSpiral(i);
        const s = R / Math.max(1.4, Math.sqrt(n) * 0.95);
        const x = s * (ax[0] + ax[1] / 2) * 1.06, y = s * ax[1] * 0.92;
        return [cx + x + j("x") * s * 0.12, cy + y + j("y") * s * 0.12, ax];
      }
      // stream：一道斜贯画面的银河，按日子从左下流到右上（新的在右上）
      const t = n <= 1 ? 0.5 : 1 - i / (n - 1);
      const u = this.unit;
      const bx = -0.95 * u + t * 1.9 * u, by = 0.5 * u - t * 1.0 * u;
      const wob = Math.sin(t * 5.2) * 0.06 * u;
      const spread = (j("s") + j("s2")) * 0.13 * u;
      return [bx + spread * 0.6 + wob * 0.4, by + spread + wob];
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
      // 旋臂：最小生成树（星座的骨架），再给每颗星补一条最近的
      const n = st.length, inT = new Array(n).fill(false), best = new Array(n).fill(Infinity), from = new Array(n).fill(-1);
      best[0] = 0;
      for (let k = 0; k < n; k++) {
        let u = -1;
        for (let i = 0; i < n; i++) if (!inT[i] && (u < 0 || best[i] < best[u])) u = i;
        inT[u] = true;
        if (from[u] >= 0) out.push([st[from[u]], st[u], 1]);
        for (let v = 0; v < n; v++) {
          if (inT[v]) continue;
          const d = (st[u].x - st[v].x) ** 2 + (st[u].y - st[v].y) ** 2;
          if (d < best[v]) { best[v] = d; from[v] = u; }
        }
      }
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

    makeDust() {
      const n = Math.round((this.w * this.h) / 2600);
      this.dust = Array.from({ length: n }, (_, i) => [hash("d" + i) - 0.5, hash("e" + i) - 0.5, hash("f" + i)]);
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
    toScreen(x, y) { return [this.w / 2 + this.view.x + x * this.view.k, this.h / 2 + this.view.y + y * this.view.k]; },

    draw(t) {
      const ctx = this.ctx, k = this.view.k, th = this.theme(), still = reduce();
      ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      const bg = ctx.createLinearGradient(0, 0, 0, this.h);
      bg.addColorStop(0, rgba(th.top, 1)); bg.addColorStop(1, rgba(th.bottom, 1));
      ctx.fillStyle = bg; ctx.fillRect(0, 0, this.w, this.h);
      // 星尘（视差：跟着拖动走得慢一点）
      for (const [dx, dy, z] of this.dust) {
        const x = this.w / 2 + dx * this.w * 1.3 + this.view.x * 0.25, y = this.h / 2 + dy * this.h * 1.3 + this.view.y * 0.25;
        ctx.fillStyle = rgba(th.dust, 0.08 + z * 0.22 * (still ? 1 : 0.75 + 0.25 * Math.sin(t * 0.0006 + z * 40)));
        ctx.fillRect(x, y, z > 0.85 ? 1.4 : 0.9, z > 0.85 ? 1.4 : 0.9);
      }
      // 星云：每片星系底下一团柔光
      ctx.globalCompositeOperation = "lighter";
      for (const gr of this.groups) {
        if (gr.g.form === "stream") { this.milkyWay(gr, t); continue; }
        const [x, y] = this.toScreen(gr.cx, gr.cy), r = gr.R * k * 1.6;
        const grd = ctx.createRadialGradient(x, y, 0, x, y, r);
        grd.addColorStop(0, rgba(gr.g.color, 0.16)); grd.addColorStop(0.5, rgba(gr.g.color, 0.05)); grd.addColorStop(1, rgba(gr.g.color, 0));
        ctx.fillStyle = grd; ctx.beginPath(); ctx.ellipse(x, y, r * 1.15, r * 0.82, 0, 0, TAU); ctx.fill();
      }
      const focus = this.hover || this.picked;
      const lit = new Set();
      if (focus) { lit.add(focus); for (const l of this.links) { if (l.a === focus) lit.add(l.b); if (l.b === focus) lit.add(l.a); } for (const [a, b] of this.threads) { if (a === focus) lit.add(b); if (b === focus) lit.add(a); } }
      const dim = (s) => (this.hits && !this.hits.has(s.m.id)) || (focus && !lit.has(s)) ? 0.18 : 1;
      // 星座：同一片里的弯光丝
      ctx.lineCap = "round";
      for (const [a, b, wgt] of this.threads) {
        const al = Math.min(dim(a), dim(b)) * (a.g.form === "stream" ? 0.16 : 0.26) * wgt * ((focus && (a === focus || b === focus)) ? 2.6 : 1);
        this.curve(a, b, a.g.form === "crystal" ? 0.08 : 0.2, rgba(a.g.color, al), a.g.form === "crystal" ? 1.1 : 0.9);
      }
      // 突触：说到同一件事的两颗星
      for (const l of this.links) {
        const on = focus && (l.a === focus || l.b === focus);
        const al = Math.min(dim(l.a), dim(l.b)) * (on ? 0.55 : 0.11) * (0.6 + l.v);
        const c = mix(l.a.g.color, l.b.g.color, 0.5);
        this.neuron(l, rgba(mix(c, [255, 255, 255], 0.25), al), on ? 1.3 : 0.7);
        if (on && !still) this.pulse(l, t, c);
      }
      // 星
      for (const s of this.stars) {
        const [x, y] = this.toScreen(s.x, s.y);
        if (x < -30 || y < -30 || x > this.w + 30 || y > this.h + 30) continue;
        const tw = still ? 1 : 0.82 + 0.18 * Math.sin(t * 0.001 * s.speed + s.phase);
        const a = s.bright * tw * dim(s);
        const r = (7 + 9 * s.bright) * s.size * (this.open ? Math.sqrt(k) : 0.62) * (s === focus ? 1.5 : 1);
        ctx.globalAlpha = Math.min(1, a);
        ctx.drawImage(this.sprite(s.g.color), x - r, y - r, r * 2, r * 2);
        if (this.hits && this.hits.has(s.m.id)) {
          ctx.globalAlpha = 0.6; ctx.strokeStyle = rgba(mix(s.g.color, [255, 255, 255], 0.4), 0.8); ctx.lineWidth = 1;
          ctx.beginPath(); ctx.arc(x, y, r * 0.55, 0, TAU); ctx.stroke();
        }
        if (s.m.core && s.bright > 0.5 && !still) {            // 常记着的：四角光芒（✦）
          ctx.globalAlpha = 0.35 * a;
          this.glint(x, y, r * 0.9, s.g.color);
        }
      }
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "source-over";
      if (!this.open) return;
      // 星系的名字
      ctx.font = `500 12px ${getComputedStyle(document.body).getPropertyValue("--serif") || "serif"}`;
      ctx.textAlign = "center";
      for (const gr of this.groups) {
        if (gr.g.form === "stream") continue;
        const [x, y] = this.toScreen(gr.cx, gr.cy + gr.R * 1.08 + 16 / k);
        ctx.fillStyle = rgba(mix(gr.g.color, [255, 255, 255], 0.4), focus ? 0.3 : 0.55);
        ctx.fillText(`${gr.g.name} · ${gr.stars.length}`, x, y);
      }
      const ep = this.groups.find((g) => g.g.form === "stream");
      if (ep && ep.stars.length) {
        const s = ep.stars[0], [x, y] = this.toScreen(s.x, s.y - 18 / k);
        ctx.fillStyle = rgba(mix(ep.g.color, [255, 255, 255], 0.4), focus ? 0.25 : 0.45);
        ctx.fillText(`${ep.g.name} · ${ep.stars.length}`, x, y);
      }
      if (!this.stars.length && this.open) {
        ctx.fillStyle = rgba(th.dust, 0.6); ctx.font = `500 15px ${getComputedStyle(document.body).getPropertyValue("--serif") || "serif"}`;
        ctx.fillText("她还不记得你的事", this.w / 2, this.h / 2 - 6);
        ctx.font = "12px sans-serif"; ctx.fillStyle = rgba(th.dust, 0.4);
        ctx.fillText("聊天时说“记住……”，或者在下面写一件——这里就会亮起第一颗星", this.w / 2, this.h / 2 + 18);
      }
    },

    curve(a, b, bend, color, width) {      // 弯的光丝：控制点在中点外侧（每根弯的方向固定）
      const ctx = this.ctx;
      const [x1, y1] = this.toScreen(a.x, a.y), [x2, y2] = this.toScreen(b.x, b.y);
      const mx = (x1 + x2) / 2, my = (y1 + y2) / 2, dx = x2 - x1, dy = y2 - y1;
      const sgn = hash(a.m.id + b.m.id) > 0.5 ? 1 : -1;
      ctx.strokeStyle = color; ctx.lineWidth = width;
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.quadraticCurveTo(mx - dy * bend * sgn, my + dx * bend * sgn, x2, y2); ctx.stroke();
    },
    neuronPts(l) {
      const [x1, y1] = this.toScreen(l.a.x, l.a.y), [x2, y2] = this.toScreen(l.b.x, l.b.y);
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
      const p = this.neuronPts(l), u = ((t * 0.0005 + l.seed) % 1), v = 1 - u;
      const x = v * v * v * p[0] + 3 * v * v * u * p[2] + 3 * v * u * u * p[4] + u * u * u * p[6];
      const y = v * v * v * p[1] + 3 * v * v * u * p[3] + 3 * v * u * u * p[5] + u * u * u * p[7];
      this.ctx.globalAlpha = 0.9; this.ctx.drawImage(this.sprite(c), x - 6, y - 6, 12, 12); this.ctx.globalAlpha = 1;
    },
    glint(x, y, r, c) {                      // ✦：弧边的四角光（和远黛的晨星一个样子）
      const ctx = this.ctx, w = r * 0.16;
      ctx.fillStyle = rgba(mix(c, [255, 255, 255], 0.6), 1);
      ctx.beginPath(); ctx.moveTo(x, y - r);
      ctx.quadraticCurveTo(x + w, y - w, x + r, y); ctx.quadraticCurveTo(x + w, y + w, x, y + r);
      ctx.quadraticCurveTo(x - w, y + w, x - r, y); ctx.quadraticCurveTo(x - w, y - w, x, y - r); ctx.fill();
    },
    milkyWay(gr, t) {                       // 聊过的事：一道柔软的银河带
      const ctx = this.ctx, u = this.unit, k = this.view.k;
      const [x1, y1] = this.toScreen(-1.1 * u, 0.58 * u), [x2, y2] = this.toScreen(1.1 * u, -0.58 * u);
      const steps = 18;
      for (let i = 0; i <= steps; i++) {
        const f = i / steps, x = x1 + (x2 - x1) * f, y = y1 + (y2 - y1) * f + Math.sin(f * 5.2) * 0.06 * u * k;
        const r = u * k * (0.16 + 0.05 * Math.sin(f * 9 + 1));
        const grd = ctx.createRadialGradient(x, y, 0, x, y, r);
        grd.addColorStop(0, rgba(gr.g.color, 0.07)); grd.addColorStop(1, rgba(gr.g.color, 0));
        ctx.fillStyle = grd; ctx.fillRect(x - r, y - r, r * 2, r * 2);
      }
    },

    // ---------------------------------------------------------------- 互动
    pick(e) {
      const r = this.canvas.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
      let best = null, bd = 14 * 14;
      for (const s of this.stars) {
        if (this.hits && !this.hits.has(s.m.id)) continue;
        const [x, y] = this.toScreen(s.x, s.y), d = (x - px) ** 2 + (y - py) ** 2;
        if (d < bd) { bd = d; best = s; }
      }
      return best;
    },
    move(e) {
      if (this.drag) {
        const dx = e.clientX - this.drag.x, dy = e.clientY - this.drag.y;
        if (Math.abs(dx) + Math.abs(dy) > 3) this.drag.moved = true;
        if (this.drag.moved) { this.view.x = this.drag.vx + dx; this.view.y = this.drag.vy + dy; this.tipOff(); this.kick(); }
        return;
      }
      const s = this.pick(e);
      if (s !== this.hover) { this.hover = s; this.kick(); }
      this.canvas.style.cursor = s ? "pointer" : "grab";
      if (!s) { this.tipOff(); return; }
      const [x, y] = this.toScreen(s.x, s.y);
      const tip = this.tip;
      tip.textContent = s.m.content.length > 64 ? s.m.content.slice(0, 64) + "…" : s.m.content;
      tip.hidden = false;
      const tw = tip.offsetWidth, thh = tip.offsetHeight;
      tip.style.left = Math.min(this.w - tw - 8, Math.max(8, x - tw / 2)) + "px";
      tip.style.top = (y - thh - 16 < 8 ? y + 18 : y - thh - 16) + "px";
    },
    tipOff() { if (this.tip) this.tip.hidden = true; },
    unpick() { this.picked = null; this.kick(); },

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
