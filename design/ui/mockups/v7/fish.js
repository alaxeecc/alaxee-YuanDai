// 记忆之鱼（原型，2026-12-13）：记忆的星星聚成一条鱼，在星海里游。
//
// 宗旨一句话：她的记忆是一条活的鱼——头是最近的事，尾是很久以前；记得越多，它长得越大，长成什么样由记的是哪些事决定。
//
// 规则（都是连续的，没有鱼种表，也没有封顶）：
//   · 一条记忆一颗星。颜色 = 哪一类（和现在的星海同一套五种颜色）；越新越亮、越靠头，越旧越靠尾。
//   · “关于你”在身体正中（她最在乎的是你），其余四类是鱼身上的四条色带：她自己＝背，聊过的事＝上侧，她学到的＝下侧，网上学会的＝腹。
//     哪一类多，那条色带就宽、对应的鳍就大（她自己＝背鳍，她学到的＝胸鳍，网上学会的＝腹鳍，聊过的事＝尾）——所以每个人的鱼长得不一样。
//   · 大小按体积长（条数的立方根）。形态跟着 log10(条数) 连续变：小鱼（细、摆得快、尾巴竖着左右摆）→ 鱼（鳍变长、有飘带）
//     → 鲸（头大、尾巴横过来上下摆、胸鳍成长鳍肢、腹有褶）→ 再往后胸鳍继续长成翼、飘带一条条多出来。条数没有上限，形态也没有。
//   · 星尘不是记忆：只是让轮廓看得出来的细光（现在的星海也有星尘），点不到。
//
// 星星的画法、五类的颜色、远星闪烁、镜头的缓动（0.32 秒）沿用 yuandai/webui/starmap-webgl.js；摆动在显卡里算，几万颗也不卡。
// 只用 three 核心（yuandai/webui/vendor/three.min.js，r149）。
(function () {
  "use strict";

  var TAU = Math.PI * 2;
  var RATE = 0.32;   // 和 starmap-webgl.js 同一口径：cur += (goal - cur) * (1 - exp(-dt / RATE))

  // 和 starmap-webgl.js 同一套：五片星域的名字和颜色
  var KIND_GAL = {
    fact: "about", preference: "about", plan: "about", event: "about", other: "about",
    self: "self", lesson: "lesson", knowledge: "knowledge", episode: "episode",
  };
  var GALAXIES = [
    { id: "about", name: "关于你", color: [242, 141, 184] },
    { id: "self", name: "她自己", color: [201, 167, 245] },
    { id: "lesson", name: "她学到的", color: [150, 228, 212] },
    { id: "knowledge", name: "她在网上学会的", color: [170, 206, 255] },
    { id: "episode", name: "聊过的事", color: [255, 206, 168] },
  ];
  var GAL_INDEX = { about: 0, self: 1, lesson: 2, knowledge: 3, episode: 4 };
  function kindGal(k) { return KIND_GAL[k] || "about"; }

  function hash(s) {
    var h = 2166136261;
    for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    h ^= h >>> 16; h = Math.imul(h, 0x85ebca6b); h ^= h >>> 13; h = Math.imul(h, 0xc2b2ae35); h ^= h >>> 16;
    return (h >>> 0) / 4294967296;
  }
  function prng(seed) {
    var a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }
  function mix(a, b, t) { return a + (b - a) * t; }
  function smooth(a, b, x) { var t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }
  function ease(cur, goal, dt, tau) { return cur + (goal - cur) * (1 - Math.exp(-dt / tau)); }

  /* ---------------------------------------------------------------- 形态：全是条数和构成的连续函数 */

  function morph(N, sh) {
    var n = Math.max(3, N);
    var g = Math.log(n) / Math.LN10;                      // 12 条 ≈ 1.1，100 条 = 2，1000 条 = 3，1 万条 = 4……
    var t1 = smooth(1.2, 2.5, g);                         // 小鱼 → 鱼
    var t2 = smooth(2.7, 3.7, g);                         // 鱼 → 鲸
    var t3 = Math.max(0, g - 3.7);                        // 再往后：不封顶
    var L = 6.5 * Math.cbrt(n);                           // 体长按体积长
    var f = function (p) { return 0.6 + 2 * p; };         // 构成占两成时 = 1；多了就大
    var slow = smooth(1, 3.7, g);
    var M = { N: N, g: g, t1: t1, t2: t2, t3: t3, L: L, sh: sh };
    M.R = L * mix(mix(0.16, 0.2, t1), 0.24, t2) * (0.82 + 0.9 * sh.about);   // 身体最粗处的半径
    M.dy = mix(1.5, 1.1, t2) * (1 + 0.5 * (sh.self - 0.2));                    // 高
    M.dz = mix(0.7, 1.15, t2);                                                  // 宽：鱼是扁的，鲸是圆的
    M.a = mix(0.64, 0.5, t2);                             // 最粗处靠前多少：鲸的头大
    M.b = mix(0.8, 0.6, t2);
    M.tailLen = L * mix(mix(0.25, 0.35, t1) * f(sh.episode), 0.25, t2);
    M.tailSpan = L * mix(mix(0.32, 0.42, t1), 0.65, t2);
    M.tailRot = t2;                                       // 尾巴从竖着转成横着
    M.dor0 = mix(0.26, 0.6, t2); M.dor1 = mix(0.62, 0.73, t2);
    M.dorH = L * mix(0.09, 0.16, t1) * f(sh.self) * mix(1, 0.3, t2);
    M.pecU = mix(0.27, 0.3, t2);
    M.pecLen = L * mix(0.13, 0.2, t1) * f(sh.lesson) * mix(1, 2.0, t2) * (1 + 0.6 * t3);
    M.venH = L * 0.09 * (0.5 + 2.5 * sh.knowledge) * (1 - t2);
    M.flow = clamp((sh.self + sh.episode - 0.3) * 2.2, 0, 1);
    M.ribbons = Math.round(2 * t1 * M.flow * (1 - t2)) + Math.floor(t3 * 4);
    M.axis = t2;                                          // 摆动方向：鱼左右摆，鲸上下摆
    M.amp = L * mix(0.12, 0.055, slow);
    M.k = mix(5.2, 3.6, slow);
    M.w = mix(4.8, 1.0, slow);                           // 小鱼摆得快，鲸很慢
    M.flapAmp = L * mix(0.03, 0.07, t2) * (1 + 0.5 * t3);
    M.wf = mix(4.0, 0.9, slow);
    M.speed = L * mix(0.38, 0.1, slow);
    M.dist = L * mix(2.4, 1.0, smooth(1.2, 3.7, g));     // 小鱼在一大片海里，鲸占满画面
    return M;
  }

  function prof(u, M) {
    var uu = clamp(u, 0, 1);
    var r = Math.pow(Math.sin(Math.PI * Math.pow(uu, M.a)), M.b);
    return Math.max(r, 0.05 + 0.05 * (1 - uu));
  }
  // phi：从背（0）到腹（π）；side：左右
  function bodyAt(M, u, phi, side, rho) {
    var pr = prof(u, M);
    return { x: M.L * (0.5 - u), y: M.R * M.dy * pr * rho * Math.cos(phi), z: side * M.R * M.dz * pr * rho * Math.sin(phi), u: u, flap: 0 };
  }
  function tailAt(M, a, b) {
    var lf = 0.5 + 0.5 * Math.pow(Math.abs(b), 1.3);
    var len = a * M.tailLen * lf;
    var sp = b * M.tailSpan * 0.5 * Math.pow(a, 0.7);
    var rot = M.tailRot * Math.PI / 2;
    return { x: -M.L * 0.5 - len, y: sp * Math.cos(rot), z: sp * Math.sin(rot), u: 1 + len / M.L, flap: 0 };
  }
  function dorsalAt(M, a, b) {
    var u0 = mix(M.dor0, M.dor1, a), h = Math.pow(Math.sin(Math.PI * Math.pow(a, 0.6)), 0.8);
    var u = u0 + b * 0.07;
    return { x: M.L * (0.5 - u), y: M.R * M.dy * prof(u0, M) * 0.96 + b * M.dorH * h, z: 0, u: u, flap: 0 };
  }
  function pecAt(M, a, b, s) {
    var up = M.pecU, pr = prof(up, M);
    var dx = -0.5, dy = -mix(0.3, 0.42, M.t2), dz = 0.8, n = Math.sqrt(dx * dx + dy * dy + dz * dz);
    var ch = M.pecLen * 0.3 * Math.pow(Math.sin(Math.PI * clamp(a * 0.86 + 0.1, 0, 1)), 0.7);
    var x = M.L * (0.5 - up) + a * M.pecLen * dx / n - b * ch * 0.5;
    return { x: x, y: -0.38 * M.R * M.dy * pr + a * M.pecLen * dy / n, z: s * (0.86 * M.R * M.dz * pr + a * M.pecLen * dz / n), u: 0.5 - x / M.L, flap: a };
  }
  function venAt(M, a, b) {
    var u0 = mix(0.5, 0.64, a), h = Math.pow(Math.sin(Math.PI * a), 0.8);
    var u = u0 + b * 0.05;
    return { x: M.L * (0.5 - u), y: -(M.R * M.dy * prof(u0, M) * 0.96 + b * M.venH * h), z: 0, u: u, flap: 0 };
  }
  function ribbonAt(M, r, a) {
    var S = r % 5 === 0 ? tailAt(M, 1, 1) : r % 5 === 1 ? tailAt(M, 1, -1) : r % 5 === 2 ? pecAt(M, 1, 0, 1) : r % 5 === 3 ? pecAt(M, 1, 0, -1) : dorsalAt(M, 0.95, 0.5);
    var len = M.L * (0.22 + 0.25 * Math.min(M.t3, 2) + 0.12 * hash("rb" + r)) * (1 + 0.15 * Math.floor(r / 5));
    return { x: S.x - a * len, y: S.y + Math.sin(a * 5 + r * 1.7) * M.L * 0.014 * a, z: S.z + Math.cos(a * 4.2 + r) * M.L * 0.014 * a, u: S.u + a * len / M.L, flap: S.flap };
  }

  /* ---------------------------------------------------------------- 把记忆排到鱼身上 */

  function plan(list) {
    var counts = { about: 0, self: 0, lesson: 0, knowledge: 0, episode: 0 };
    list.forEach(function (m) { counts[kindGal(m.kind)]++; });
    var N = list.length, sh = {};
    GALAXIES.forEach(function (g) { sh[g.id] = N ? counts[g.id] / N : 0.2; });
    var M = morph(N, sh);

    // 四条色带各占多宽（从背到腹）：她自己 / 聊过的事 / 她学到的 / 网上学会的
    var order = ["self", "episode", "lesson", "knowledge"], w = order.map(function (id) { return Math.max(0.1, sh[id]); });
    var sum = w.reduce(function (a, b) { return a + b; }, 0), at = 0, bands = {};
    order.forEach(function (id, i) { var span = w[i] / sum * Math.PI; bands[id] = [at, at + span]; at += span; });
    function bandOf(phi) { for (var i = 0; i < order.length; i++) if (phi <= bands[order[i]][1]) return order[i]; return "knowledge"; }

    // 沿身体放星：按截面大小摊匀，免得头尾挤、肚子空
    var K = 96, cdf = [0], us = [];
    for (var i = 0; i <= K; i++) us.push(0.03 + 0.94 * i / K);
    for (i = 1; i <= K; i++) cdf.push(cdf[i - 1] + (prof(us[i - 1], M) + prof(us[i], M)) / 2);
    function uAt(q) {
      var target = clamp(q, 0, 1) * cdf[K], lo = 0, hi = K;
      while (hi - lo > 1) { var mid = (lo + hi) >> 1; if (cdf[mid] < target) lo = mid; else hi = mid; }
      var span = cdf[hi] - cdf[lo] || 1;
      return mix(us[lo], us[hi], (target - cdf[lo]) / span);
    }

    var byTime = list.map(function (m, i) { return { m: m, i: i, t: +new Date(m.created_at) || 0 }; });
    byTime.sort(function (a, b) { return b.t - a.t; });               // 新的在前
    var rec = new Float32Array(N);
    byTime.forEach(function (o, r) { rec[o.i] = N > 1 ? 1 - r / (N - 1) : 1; });

    var body = [], fins = { dorsal: [], pec: [], ventral: [], tail: [] };
    byTime.forEach(function (o) {
      var gid = kindGal(o.m.kind), h = hash(o.m.id + "#part");
      var part = "body";
      if (gid === "self" && h < 0.4) part = "dorsal";
      else if (gid === "lesson" && h < 0.5) part = "pec";
      else if (gid === "knowledge" && h < 0.25 * (1 - M.t2)) part = "ventral";
      else if (gid === "episode" && h < 0.4) part = "tail";
      (part === "body" ? body : fins[part]).push(o);
    });

    var P = [];                                                        // 每颗：位置、在身上多靠后、鳍上多靠外
    var place = new Array(N);
    body.forEach(function (o, r) {
      var id = o.m.id, gid = kindGal(o.m.kind), u = uAt((r + 0.5) / body.length);
      var side = hash(id + "#s") < 0.5 ? 1 : -1, p;
      if (gid === "about") p = bodyAt(M, u, hash(id + "#a") * Math.PI, side, 0.52 * Math.sqrt(hash(id + "#r")));
      else p = bodyAt(M, u, mix(bands[gid][0], bands[gid][1], hash(id + "#a")), side, 0.84 + 0.16 * hash(id + "#r"));
      place[o.i] = p;
    });
    Object.keys(fins).forEach(function (part) {
      fins[part].forEach(function (o, r) {
        var id = o.m.id, a = Math.sqrt((r + 0.5) / fins[part].length), b = hash(id + "#b"), p;
        if (part === "tail") p = tailAt(M, a, b * 2 - 1);
        else if (part === "dorsal") p = dorsalAt(M, hash(id + "#a"), b);
        else if (part === "ventral") p = venAt(M, hash(id + "#a"), b);
        else p = pecAt(M, a, b * 2 - 1, hash(id + "#s") < 0.5 ? 1 : -1);
        place[o.i] = p;
      });
    });

    var dens = clamp(Math.sqrt(500 / Math.max(1, N)), 0.34, 1);
    // 星星大小：少的时候大一点看得清，多的时候小一点不糊。按体积（cbrt）缩，不是按条数。
    var basePx = mix(24, 10, smooth(1.2, 4.0, Math.log(Math.max(3, N)) / Math.LN10)) * (0.95 + 0.3 * dens);
    for (i = 0; i < N; i++) {
      var m = list[i], gi = GAL_INDEX[kindGal(m.kind)], c = GALAXIES[gi].color, mag = Math.pow(hash(m.id + "#m"), 3), q = place[i];
      P.push({ x: q.x, y: q.y, z: q.z, u: q.u, flap: q.flap, px: basePx * (0.72 + 0.75 * mag) + 5 * Math.pow(rec[i], 3),
        c: c, white: 0.25 * mag, b: dens * (0.65 + 0.7 * Math.pow(rec[i], 1.4)) * (0.85 + 0.6 * mag),
        phase: hash(m.id + "#p"), idx: i, kind: gi, ray: mag > 0.42 || rec[i] > 0.985 ? 1 : 0 });
    }

    // 星尘：只为轮廓。跟着所在色带染一点颜色
    var D = clamp(Math.round(28 * N), 1000, 20000), rnd = prng(7919 + N), dd = clamp(Math.sqrt(6000 / D), 0.5, 1);
    var share = { body: 0.5, tail: 0.15, dorsal: 0.08, pec: 0.13, ventral: 0.04 * (1 - M.t2), groove: 0.1 * M.t2, ribbon: M.ribbons ? 0.05 + 0.02 * Math.min(M.ribbons, 8) : 0 };
    var tot = 0; Object.keys(share).forEach(function (k) { tot += share[k]; });
    function dust(p, gid, k) {
      var col = GALAXIES[GAL_INDEX[gid]].color;
      P.push({ x: p.x, y: p.y, z: p.z, u: p.u, flap: p.flap, px: 2.0 + 2.4 * rnd(), c: col, white: 0.55, b: dd * (0.3 + 0.4 * rnd()) * (k || 1),
        phase: rnd(), idx: -1, kind: GAL_INDEX[gid], ray: 0, id: "dust" + rnd().toString(36).slice(2, 8) });
    }
    var jit = function () { return (rnd() - 0.5) * M.L * 0.008; };
    Object.keys(share).forEach(function (part) {
      var n = Math.round(D * share[part] / tot);
      for (var j = 0; j < n; j++) {
        var p, gid;
        if (part === "body") {
          var phi = rnd() * Math.PI; gid = bandOf(phi);
          p = bodyAt(M, uAt(rnd()), phi, rnd() < 0.5 ? 1 : -1, 0.9 + 0.1 * rnd());
        } else if (part === "tail") { p = tailAt(M, Math.sqrt(rnd()), rnd() * 2 - 1); gid = "episode"; }
        else if (part === "dorsal") { p = dorsalAt(M, rnd(), rnd()); gid = "self"; }
        else if (part === "pec") { p = pecAt(M, Math.sqrt(rnd()), rnd() * 2 - 1, rnd() < 0.5 ? 1 : -1); gid = "lesson"; }
        else if (part === "ventral") { p = venAt(M, rnd(), rnd()); gid = "knowledge"; }
        else if (part === "groove") {                                   // 鲸腹的褶：几条顺着身体的细线
          var line = Math.floor(rnd() * 9), ph = Math.PI * (0.62 + 0.38 * line / 8);
          p = bodyAt(M, 0.05 + 0.5 * rnd(), ph, rnd() < 0.5 ? 1 : -1, 1.0); gid = "knowledge";
        } else {
          var r = Math.floor(rnd() * M.ribbons), a = rnd();
          p = ribbonAt(M, r, a); gid = r % 5 < 2 ? "episode" : r % 5 < 4 ? "lesson" : "self";
          p.x += jit(); p.y += jit(); p.z += jit();
          dust(p, gid, 1.5 * (1 - 0.7 * a));
          continue;
        }
        if (part !== "body" && part !== "groove") { p.y += jit(); p.z += jit(); }
        dust(p, gid);
      }
    });
    // 眼睛：两点亮光。放在头的斜前方、身体外侧，才看得见（贴在身上会被满身的星盖住）
    [1, -1].forEach(function (s) {
      var e = bodyAt(M, mix(0.07, 0.1, M.t2), Math.PI * mix(0.42, 0.5, M.t2), s, 1.0);
      var push = 0.14 * M.R * M.dz * prof(e.u, M);
      P.push({ x: e.x - 0.25 * M.L * 0.04, y: e.y, z: e.z + s * push, u: e.u, flap: 0, px: basePx * 0.7, c: [255, 244, 230], white: 0.6, b: 2.0, phase: 0.3, idx: -1, kind: -1, ray: 0, id: "eye" + s });
    });

    return { M: M, P: P, N: N, counts: counts, bands: bands };
  }

  /* ---------------------------------------------------------------- 着色器 */

  var FISH_VERT = [
    "attribute float aU; attribute float aFlap; attribute float aSize; attribute vec3 aColor; attribute float aB;",
    "attribute float aPhase; attribute float aIdx; attribute float aKind; attribute float aRay; attribute float aDim; attribute float aFlick;",
    "uniform float uT; uniform float uTime; uniform float uPR; uniform float uRef;",
    "uniform float uAmp; uniform float uK; uniform float uW; uniform float uAxis; uniform float uFlapAmp; uniform float uWf;",
    "uniform float uPick; uniform float uHover; uniform float uFocus;",
    "varying vec3 vColor; varying float vB; varying float vRay;",
    "void main(){",
    "  vec3 p = position;",
    "  float uc = min(aU, 1.7);",
    "  float off = uAmp * (0.05 + 0.95 * uc * uc) * sin(uK * uc - uW * uT);",
    "  p.z += off * (1.0 - uAxis); p.y += off * uAxis * 0.85;",
    "  if (aFlap > 0.0) p.y += uFlapAmp * pow(aFlap, 1.6) * sin(uWf * uT - aFlap * 1.4);",
    "  vec4 mv = modelViewMatrix * vec4(p, 1.0);",
    "  gl_Position = projectionMatrix * mv;",
    "  float zoom = clamp(uRef / max(1.0, -mv.z), 0.35, 5.0);",
    "  float pick = step(abs(aIdx - uPick), 0.5);",
    "  float hov = step(abs(aIdx - uHover), 0.5);",
    "  gl_PointSize = aSize * uPR * zoom * (1.0 + 1.4 * pick + 0.6 * hov);",
    "  float tw = 0.5 + 0.5 * sin(uTime * (0.8 + 2.2 * fract(aPhase * 7.13)) + aPhase * 6.2831);",
    "  float focus = (uFocus < 0.0 || abs(aKind - uFocus) < 0.5) ? 1.0 : 0.1;",
    "  vB = aB * (0.78 + 0.22 * tw) * (0.85 + 0.15 * aFlick) * focus * aDim * (1.0 + pick + 0.5 * hov);",
    "  vRay = clamp(aRay + pick, 0.0, 1.0);",
    "  vColor = aColor;",
    "}",
  ].join("\n");
  // 和现在的星一个画法：外面一圈带颜色的光晕、中间白亮的芯，亮的星有细光芒
  var FISH_FRAG = [
    "varying vec3 vColor; varying float vB; varying float vRay;",
    "void main(){",
    "  vec2 p = gl_PointCoord - vec2(0.5); float d = length(p);",
    "  float halo = pow(smoothstep(0.5, 0.0, d), 2.4) * 0.6;",
    "  float core = pow(smoothstep(0.17, 0.0, d), 1.5);",
    "  float ray = vRay * (pow(max(0.0, 1.0 - abs(p.x) * 22.0), 2.0) + pow(max(0.0, 1.0 - abs(p.y) * 22.0), 2.0)) * smoothstep(0.5, 0.04, d) * 0.5;",
    "  vec3 col = mix(vColor, vec3(1.0), clamp(core + ray, 0.0, 1.0));",
    "  gl_FragColor = vec4(col, (halo + core + ray) * vB);",
    "}",
  ].join("\n");
  // 远星：starmap-webgl.js buildBackground 里那一段，一字没改
  var SHELL_VERT = [
    "attribute float aPhase; attribute float aSize;",
    "uniform float uTime; uniform float uPR;",
    "varying float vA;",
    "void main(){",
    "  vec4 mv = modelViewMatrix * vec4(position,1.0);",
    "  gl_Position = projectionMatrix * mv;",
    "  gl_PointSize = aSize * uPR * (150.0 / max(1.0,-mv.z));",
    "  float tw = 0.5 + 0.5 * sin(uTime * (1.8 + 4.2 * fract(aPhase * 7.13)) + aPhase);",
    "  vA = 0.25 + 0.75 * tw * tw;",
    "}",
  ].join("\n");
  var SHELL_FRAG = [
    "uniform vec3 uColor; uniform float uOpacity; varying float vA;",
    "void main(){",
    "  float d = length(gl_PointCoord - vec2(0.5));",
    "  float a = pow(smoothstep(0.5, 0.0, d), 2.8);",
    "  gl_FragColor = vec4(uColor, a * vA * uOpacity);",
    "}",
  ].join("\n");
  // 近处的浮尘：钉在海里不动，鱼游过去它们往后流——“在游”的感觉从这里来
  var DRIFT_VERT = [
    "attribute float aPhase; attribute float aSize;",
    "uniform float uTime; uniform float uPR; uniform float uBox; uniform vec3 uCenter; uniform float uRef;",
    "varying float vA;",
    "void main(){",
    "  vec3 w = position * uBox;",
    "  vec3 p = uCenter + mod(w - uCenter + 0.5 * uBox, uBox) - 0.5 * uBox;",
    "  vec3 e = abs(p - uCenter) / (0.5 * uBox);",
    "  float edge = 1.0 - smoothstep(0.7, 1.0, max(e.x, max(e.y, e.z)));",
    "  vec4 mv = modelViewMatrix * vec4(p, 1.0);",
    "  gl_Position = projectionMatrix * mv;",
    "  gl_PointSize = aSize * uPR * clamp(uRef / max(1.0, -mv.z), 0.4, 4.0);",
    "  float tw = 0.5 + 0.5 * sin(uTime * (0.6 + 1.4 * fract(aPhase * 5.3)) + aPhase * 6.2831);",
    "  vA = edge * (0.35 + 0.65 * tw);",
    "}",
  ].join("\n");

  /* ---------------------------------------------------------------- 画 */

  var Fish = {
    T: null, root: null, opts: null, list: [], built: null, running: false,

    mount: function (root, opts) {
      var THREE = window.THREE;
      if (!THREE) return false;
      var cv = document.createElement("canvas");
      var ok = false;
      try { ok = !!(cv.getContext("webgl2") || cv.getContext("webgl")); } catch (_) { ok = false; }
      if (!ok) return false;
      this.T = THREE; this.root = root; this.opts = opts || {};
      var r = this.renderer = new THREE.WebGLRenderer({ alpha: true, antialias: false, powerPreference: "high-performance" });
      r.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      r.setClearColor(0x000000, 0);
      r.domElement.className = "fish-gl";
      root.insertBefore(r.domElement, root.firstChild);
      this.scene = new THREE.Scene();
      this.camera = new THREE.PerspectiveCamera(50, 1, 0.5, 9000);
      this.group = new THREE.Group();
      this.group.rotation.order = "YZX";
      this.scene.add(this.group);
      this.bg = new THREE.Group();
      this.scene.add(this.bg);
      this._shells();
      this._drift();
      this.cam = { yaw: 0, pitch: 0.16, zoom: 1, dist: 40, tgt: new THREE.Vector3(), uy: 0, up: 0 };
      this.theta = 0; this.tFish = 0; this.ts = 1; this.scaleK = 1; this.Rp = 30; this.time = 0;
      this.picked = -1; this.hover = -1; this.near = false; this.focus = -1;
      this.ptr = { x: -9999, y: -9999, inside: false, dirty: false };
      this._v = new THREE.Vector3(); this._v2 = new THREE.Vector3();
      this._events();
      var self = this;
      if (window.ResizeObserver) new ResizeObserver(function () { self._size(); }).observe(root);
      this._size();
      return true;
    },

    _size: function () {
      if (!this.renderer) return;
      var w = this.root.clientWidth || 1, h = this.root.clientHeight || 1;
      this.renderer.setSize(w, h, false);
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
      this.w = w; this.h = h;
    },

    _shells: function () {
      var THREE = this.T, self = this;
      this.shells = [];
      function shell(count, r0, r1, size, opacity, tint) {
        var rnd = prng(count * 31 + 5), geo = new THREE.BufferGeometry();
        var pos = new Float32Array(count * 3), phase = new Float32Array(count), sz = new Float32Array(count);
        for (var i = 0; i < count; i++) {
          var r = r0 + rnd() * (r1 - r0), th = rnd() * TAU, ph = Math.acos(2 * rnd() - 1);
          pos[i * 3] = r * Math.sin(ph) * Math.cos(th); pos[i * 3 + 1] = r * Math.cos(ph) * 0.8; pos[i * 3 + 2] = r * Math.sin(ph) * Math.sin(th);
          phase[i] = rnd() * TAU; sz[i] = size * (0.6 + rnd() * 0.85);
        }
        geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
        geo.setAttribute("aPhase", new THREE.BufferAttribute(phase, 1));
        geo.setAttribute("aSize", new THREE.BufferAttribute(sz, 1));
        var mat = new THREE.ShaderMaterial({
          uniforms: { uTime: { value: 0 }, uPR: { value: Math.min(window.devicePixelRatio || 1, 2) }, uOpacity: { value: opacity }, uColor: { value: new THREE.Color(tint) } },
          transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, vertexShader: SHELL_VERT, fragmentShader: SHELL_FRAG,
        });
        var pts = new THREE.Points(geo, mat);
        pts.frustumCulled = false;
        self.bg.add(pts);
        self.shells.push(mat);
      }
      shell(900, 700, 1100, 9, 0.7, 0xfff4ec);
      shell(700, 1200, 1900, 13, 0.55, 0xd9c8ff);
      shell(500, 2000, 3200, 20, 0.5, 0xffd6e6);
    },

    _drift: function () {
      var THREE = this.T, count = 1500, rnd = prng(4242), geo = new THREE.BufferGeometry();
      var pos = new Float32Array(count * 3), phase = new Float32Array(count), sz = new Float32Array(count);
      for (var i = 0; i < count; i++) {
        pos[i * 3] = rnd(); pos[i * 3 + 1] = rnd(); pos[i * 3 + 2] = rnd();
        phase[i] = rnd(); sz[i] = 1.6 + 2.6 * Math.pow(rnd(), 3);
      }
      geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      geo.setAttribute("aPhase", new THREE.BufferAttribute(phase, 1));
      geo.setAttribute("aSize", new THREE.BufferAttribute(sz, 1));
      this.driftMat = new THREE.ShaderMaterial({
        uniforms: { uTime: { value: 0 }, uPR: { value: Math.min(window.devicePixelRatio || 1, 2) }, uBox: { value: 100 }, uCenter: { value: new THREE.Vector3() },
          uRef: { value: 40 }, uOpacity: { value: 0.42 }, uColor: { value: new THREE.Color(0xfbe9f2) } },
        transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, vertexShader: DRIFT_VERT, fragmentShader: SHELL_FRAG,
      });
      var pts = new THREE.Points(geo, this.driftMat);
      pts.frustumCulled = false;
      this.scene.add(pts);
    },

    // list：[{ id, kind, content, created_at, topic? }]
    set: function (list) {
      var THREE = this.T;
      if (!THREE) return;
      var oldL = this.built ? this.built.M.L : 0;
      var keep = this.picked >= 0 && this.list[this.picked] ? this.list[this.picked].id : null;
      this.list = list || [];
      var B = this.built = plan(this.list), P = B.P, n = P.length;
      var pos = new Float32Array(n * 3), aU = new Float32Array(n), aFlap = new Float32Array(n), aSize = new Float32Array(n), aColor = new Float32Array(n * 3);
      var aB = new Float32Array(n), aPhase = new Float32Array(n), aIdx = new Float32Array(n), aKind = new Float32Array(n), aRay = new Float32Array(n), aDim = new Float32Array(n), aFlick = new Float32Array(n);
      for (var i = 0; i < n; i++) {
        var p = P[i];
        pos[i * 3] = p.x; pos[i * 3 + 1] = p.y; pos[i * 3 + 2] = p.z;
        aU[i] = p.u; aFlap[i] = p.flap; aSize[i] = p.px;
        aColor[i * 3] = mix(p.c[0], 255, p.white) / 255; aColor[i * 3 + 1] = mix(p.c[1], 255, p.white) / 255; aColor[i * 3 + 2] = mix(p.c[2], 255, p.white) / 255;
        aB[i] = p.b; aPhase[i] = p.phase; aIdx[i] = p.idx; aKind[i] = p.kind; aRay[i] = p.ray; aDim[i] = 1;
        aFlick[i] = p.kind === -1 ? 0 : clamp(hash(p.id || ("d" + i)) * 1.4 - 0.4, 0, 1);
      }
      this.rest = { pos: pos, u: aU, flap: aFlap };
      var geo = new THREE.BufferGeometry();
      geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      geo.setAttribute("aU", new THREE.BufferAttribute(aU, 1));
      geo.setAttribute("aFlap", new THREE.BufferAttribute(aFlap, 1));
      geo.setAttribute("aSize", new THREE.BufferAttribute(aSize, 1));
      geo.setAttribute("aColor", new THREE.BufferAttribute(aColor, 3));
      geo.setAttribute("aB", new THREE.BufferAttribute(aB, 1));
      geo.setAttribute("aPhase", new THREE.BufferAttribute(aPhase, 1));
      geo.setAttribute("aIdx", new THREE.BufferAttribute(aIdx, 1));
      geo.setAttribute("aKind", new THREE.BufferAttribute(aKind, 1));
      geo.setAttribute("aRay", new THREE.BufferAttribute(aRay, 1));
      geo.setAttribute("aDim", new THREE.BufferAttribute(aDim, 1));
      geo.setAttribute("aFlick", new THREE.BufferAttribute(aFlick, 1));
      if (!this.mat) {
        this.mat = new THREE.ShaderMaterial({
          uniforms: { uT: { value: 0 }, uTime: { value: 0 }, uPR: { value: Math.min(window.devicePixelRatio || 1, 2) }, uRef: { value: 40 },
            uAmp: { value: 0 }, uK: { value: 0 }, uW: { value: 0 }, uAxis: { value: 0 }, uFlapAmp: { value: 0 }, uWf: { value: 0 },
            uPick: { value: -5 }, uHover: { value: -5 }, uFocus: { value: -1 } },
          transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, vertexShader: FISH_VERT, fragmentShader: FISH_FRAG,
        });
        this.pts = new THREE.Points(geo, this.mat);
        this.pts.frustumCulled = false;
        this.group.add(this.pts);
        var lg = new THREE.BufferGeometry();
        lg.setAttribute("position", new THREE.BufferAttribute(new Float32Array(6 * 6), 3));
        this.links = new THREE.LineSegments(lg, new THREE.LineBasicMaterial({ color: 0xffe6f2, transparent: true, opacity: 0.34, depthWrite: false, blending: THREE.AdditiveBlending }));
        this.links.frustumCulled = false; this.links.visible = false;
        this.group.add(this.links);
        this.cam.dist = B.M.dist; this.Rp = B.M.L * 2.6;
      } else {
        this.pts.geometry.dispose();
        this.pts.geometry = geo;
        if (oldL) this.scaleK *= oldL / B.M.L;                  // 先保持原来的大小，再慢慢长到新的大小
      }
      var M = B.M, u = this.mat.uniforms;
      u.uAmp.value = M.amp; u.uK.value = M.k; u.uW.value = M.w; u.uAxis.value = M.axis; u.uFlapAmp.value = M.flapAmp; u.uWf.value = M.wf;
      this.picked = -1; this.hover = -1; this.related = [];
      if (keep) for (i = 0; i < this.list.length; i++) if (this.list[i].id === keep) { this._setPick(i, true); break; }
      if (this.picked < 0 && this.opts.onPick && keep) this.opts.onPick(null, []);
      this._search(this.q || "");
      this.start();
    },

    stats: function () {
      var B = this.built;
      return B ? { N: B.N, M: B.M, counts: B.counts } : null;
    },
    galaxies: function () { return GALAXIES; },

    focusKind: function (gid) {
      this.focus = gid == null ? -1 : GAL_INDEX[gid];
      if (this.mat) this.mat.uniforms.uFocus.value = this.focus;
    },

    search: function (q) { this.q = (q || "").trim(); return this._search(this.q); },
    _search: function (q) {
      if (!this.pts) return 0;
      var attr = this.pts.geometry.getAttribute("aDim"), n = attr.count, N = this.list.length, hit = 0;
      for (var i = 0; i < n; i++) {
        var on = !q ? 1 : i < N ? ((this.list[i].content || "").indexOf(q) >= 0 ? 1 : 0.06) : 0.25;
        if (q && i < N && on === 1) hit++;
        attr.array[i] = on;
      }
      attr.needsUpdate = true;
      return q ? hit : N;
    },

    pick: function (id) {
      if (id == null) return this._setPick(-1);
      for (var i = 0; i < this.list.length; i++) if (this.list[i].id === id) return this._setPick(i);
    },
    _setPick: function (i, quiet) {
      this.picked = i;
      this.related = [];
      if (i >= 0) {
        var me = this.list[i], rel = [];
        if (me.topic != null) for (var j = 0; j < this.list.length && rel.length < 6; j++) if (j !== i && this.list[j].topic === me.topic) rel.push(j);
        this.related = rel;
      }
      if (this.mat) this.mat.uniforms.uPick.value = i >= 0 ? i : -5;
      if (this.links) this.links.visible = this.related.length > 0;
      var self = this;
      if (!quiet && this.opts.onPick) this.opts.onPick(i >= 0 ? this.list[i] : null, this.related.map(function (k) { return self.list[k]; }));
    },

    // 和显卡里同一套摆动（FISH_VERT），在这边再算一遍：点得中、镜头找得到
    _local: function (i, out) {
      var r = this.rest, M = this.built.M, x = r.pos[i * 3], y = r.pos[i * 3 + 1], z = r.pos[i * 3 + 2];
      var uc = Math.min(r.u[i], 1.7), off = M.amp * (0.05 + 0.95 * uc * uc) * Math.sin(M.k * uc - M.w * this.tFish);
      z += off * (1 - M.axis); y += off * M.axis * 0.85;
      var fl = r.flap[i];
      if (fl > 0) y += M.flapAmp * Math.pow(fl, 1.6) * Math.sin(M.wf * this.tFish - fl * 1.4);
      return out.set(x, y, z);
    },

    _events: function () {
      var self = this, el = this.renderer.domElement, drag = null;
      el.addEventListener("pointerdown", function (e) {
        drag = { x: e.clientX, y: e.clientY, moved: false, uy: self.cam.uy, up: self.cam.up };
        el.setPointerCapture(e.pointerId);
      });
      el.addEventListener("pointermove", function (e) {
        var rect = el.getBoundingClientRect();
        self.ptr.x = e.clientX - rect.left; self.ptr.y = e.clientY - rect.top; self.ptr.inside = true; self.ptr.dirty = true;
        if (drag) {
          var dx = e.clientX - drag.x, dy = e.clientY - drag.y;
          if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
          if (drag.moved) { self.cam.uy = drag.uy - dx * 0.006; self.cam.up = clamp(drag.up + dy * 0.005, -1.1, 1.1); el.classList.add("grab"); }
        }
      });
      el.addEventListener("pointerup", function (e) {
        var was = drag; drag = null; el.classList.remove("grab");
        try { el.releasePointerCapture(e.pointerId); } catch (_) { /* 已经放开了 */ }
        if (was && !was.moved) { self._hit(); self._setPick(self.hover >= 0 ? self.hover : -1); }
      });
      el.addEventListener("pointerleave", function () { self.ptr.inside = false; self.ptr.dirty = true; });
      el.addEventListener("wheel", function (e) {
        e.preventDefault();
        self.cam.zoom = clamp(self.cam.zoom * Math.exp(e.deltaY * 0.0012), 0.22, 2.6);
      }, { passive: false });
    },

    _hit: function () {
      var N = this.list.length, best = -1, bestD = 1e9, near = 1e9, v = this._v, w = this.w, h = this.h, px = this.ptr.x, py = this.ptr.y;
      if (this.ptr.inside && this.rest) {
        var dim = this.pts.geometry.getAttribute("aDim").array, kinds = this.pts.geometry.getAttribute("aKind").array;
        for (var i = 0; i < N; i++) {
          this._local(i, v).applyMatrix4(this.group.matrixWorld).project(this.camera);
          if (v.z > 1) continue;
          var dx = (v.x * 0.5 + 0.5) * w - px, dy = (-v.y * 0.5 + 0.5) * h - py, d = dx * dx + dy * dy;
          if (d < near) near = d;
          if (dim[i] < 0.5 || (this.focus >= 0 && kinds[i] !== this.focus)) continue;
          if (d < 324 && d + v.z * 40 < bestD) { bestD = d + v.z * 40; best = i; }
        }
      }
      this.near = near < 90 * 90;
      if (best !== this.hover) {
        this.hover = best;
        this.mat.uniforms.uHover.value = best >= 0 ? best : -5;
        this.renderer.domElement.style.cursor = best >= 0 ? "pointer" : "";
      }
      if (this.opts.onHover) this.opts.onHover(best >= 0 ? this.list[best] : null, px, py);
    },

    start: function () {
      if (this.running || !this.renderer) return;
      this.running = true; this.last = performance.now();
      var self = this;
      (function loop(now) {
        if (!self.running) return;
        self.raf = requestAnimationFrame(loop);
        self._frame(now);
      })(this.last);
    },
    stop: function () { this.running = false; cancelAnimationFrame(this.raf); },

    _frame: function (now) {
      if (!this.built) return;
      var dt = Math.min(0.05, Math.max(0, (now - this.last) / 1000)); this.last = now;
      var M = this.built.M, cam = this.cam, g = this.group;
      this.time += dt;
      // 点开一颗 / 鼠标靠近：她游慢一点，好看清、好点中
      this.ts = ease(this.ts, this.picked >= 0 ? 0.1 : this.near ? 0.3 : 1, dt, 0.45);
      this.tFish += dt * this.ts;
      this.scaleK = ease(this.scaleK, 1, dt, 0.7);
      this.Rp = ease(this.Rp, M.L * 2.6, dt, 0.9);
      this.theta += M.speed * this.ts * dt / this.Rp;
      var th = this.theta, yAmp = M.L * 0.22;
      g.position.set(this.Rp * Math.cos(th), yAmp * Math.sin(2 * th), this.Rp * Math.sin(th));
      var psi = -th - Math.PI / 2;
      g.rotation.set(0.1, psi, Math.atan2(2 * yAmp * Math.cos(2 * th), this.Rp));
      g.scale.setScalar(this.scaleK);
      g.updateMatrixWorld(true);

      if (this.ptr.dirty || this.ptr.inside) { this._hit(); this.ptr.dirty = false; }

      var goal = this._v2;
      if (this.picked >= 0) this._local(this.picked, goal).applyMatrix4(g.matrixWorld); else goal.copy(g.position);
      var k = 1 - Math.exp(-dt / (this.picked >= 0 ? RATE : 0.5));
      cam.tgt.x += (goal.x - cam.tgt.x) * k; cam.tgt.y += (goal.y - cam.tgt.y) * k; cam.tgt.z += (goal.z - cam.tgt.z) * k;
      var dGoal = (this.picked >= 0 ? Math.max(M.L * 0.5, 8) : M.dist * 0.62) * cam.zoom;
      cam.dist = ease(cam.dist, dGoal, dt, this.picked >= 0 ? RATE : 0.9);
      var yaw = psi + 0.42 + 0.28 * Math.sin(this.time * 0.07) + cam.uy, pitch = clamp(0.16 + cam.up, -1.2, 1.2);
      this.camera.position.set(cam.tgt.x + cam.dist * Math.cos(pitch) * Math.sin(yaw), cam.tgt.y + cam.dist * Math.sin(pitch), cam.tgt.z + cam.dist * Math.cos(pitch) * Math.cos(yaw));
      this.camera.lookAt(cam.tgt);
      this.bg.position.copy(this.camera.position);
      this.bg.rotation.y = this.time * 0.004;

      var u = this.mat.uniforms;
      u.uT.value = this.tFish; u.uTime.value = this.time; u.uRef.value = cam.dist;
      for (var i = 0; i < this.shells.length; i++) this.shells[i].uniforms.uTime.value = this.time;
      var d = this.driftMat.uniforms;
      d.uTime.value = this.time; d.uBox.value = M.dist * 3.2; d.uCenter.value.copy(cam.tgt); d.uRef.value = cam.dist;

      if (this.links.visible) {
        var arr = this.links.geometry.getAttribute("position"), v = this._v, a = this._local(this.picked, v), ax = a.x, ay = a.y, az = a.z;
        for (var j = 0; j < 6; j++) {
          var o = j * 6;
          arr.array[o] = ax; arr.array[o + 1] = ay; arr.array[o + 2] = az;
          if (j < this.related.length) { this._local(this.related[j], v); arr.array[o + 3] = v.x; arr.array[o + 4] = v.y; arr.array[o + 5] = v.z; }
          else { arr.array[o + 3] = ax; arr.array[o + 4] = ay; arr.array[o + 5] = az; }
        }
        arr.needsUpdate = true;
      }
      this.renderer.render(this.scene, this.camera);
    },
  };

  Fish._morph = morph;      // 给原型的说明面板看数用
  window.MemFish = Fish;
})();
