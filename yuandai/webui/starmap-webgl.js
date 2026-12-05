// 记忆星海（12-05）：把记忆铺成一片真三维的星海——一记忆一颗星，星与星之间的关系是直线，
// 点一颗星镜头就朝它推过去、停在它身上、它落在屏幕正中；再点下一颗是丝滑地换过去，星海一直在慢慢转。
//
// 12-05 主人：“豆包做的那个星海是我要让你改成那个样子的……不是让你继续优化这个 2D 的”。
// 所以星海就是记忆星图本身：有 WebGL 就一律用它，不再有“星海 / 星图”开关；
// starmap.js（2D）只在这台机器没有 WebGL、或者显卡把上下文收走时顶上，不让页面黑着。
// 操作照豆包的原型（记忆星海 v3）：点击星辰飞进去，拖动环视，滚轮远近，右键拖动转向；“← 回到星海”“◎ 跟随”；
// 下面列着五片星域和各有几颗，点一片镜头飞过去。
// three（vendor/three.min.js，随安装包一起发，不联网取）第一次打开记忆页时才加载，别的页面不白白解析 600 KB。
//
// 和 2D 版的差别只有三样（都是主人明确要的）：
//   1. 真纵深：透视投影 + 远近三层背景星壳 + 挂在镜头上的近景星尘，拉近时星真的扑面变大；
//   2. 点开就是“朝它推”：镜头不甩头、不侧移，只顺着它现在的方向推过去，它停在正中（没有横向让位）；
//   3. 星海自转 33 分钟一圈、绕点开的那颗 10 分钟一圈；点开时关系线按远近分轻重，两点之间走直线。
//
// 只用 three 核心。没有 WebGL 时一句话都不改 window.MemSky，2D 星图照常工作；three 加载失败也换回 2D。
(function () {
  "use strict";

  var TAU = Math.PI * 2;
  var SKY_TURN = 1980;      // 星海自转一圈：33 分钟（主人原话里的“33 分钟一圈”）
  var ORBIT_TURN = 600;     // 点开之后绕着那颗星转一圈：10 分钟
  var RATE = 0.32;          // 每帧逼近的速率：和 starmap.js 的 ease(cur, goal, 1-exp(-dt/0.32)) 同一口径
  var HOME_DIST = 88;
  // 12-05 他：“旋转方向怪，调成逆时针”。星海绕竖直轴转：从上往下看是逆时针（three 的 rotation.y 增大 = 从上看逆时针），
  // 画面上近处往右、远处往左。旋臂按逆时针转的样子往后拖（越往外角度越小），不再是看着像顺时针的风车
  var SPIN = 1;
  // 12-05 他又说：要的是 3D 星海，只是星星的观感要像 2D 那样好看——不是铺平了从上往下看（那样看着就是一张 2D 图）。
  // 所以五片星域散在立体空间里，高低远近都不同、各自斜着；镜头只微微从上看，近大远小看得出纵深
  var HOME = { tx: 0, ty: 0, tz: 2, yaw: 0.04, pitch: 0.16 };

  var THREE_SRC = "/static/vendor/three.min.js";

  /* ---------------------------------------------------------------- 纯函数：布局、关系、镜头 */

  // 稳定伪随机：同一条记忆每次都在同一个位置
  function hash(s) {
    var h = 2166136261;
    for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    return (h >>> 0) / 4294967295;
  }
  function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }

  var KIND_GAL = {
    fact: "about", preference: "about", plan: "about", event: "about", other: "about",
    self: "self", lesson: "lesson", knowledge: "knowledge", episode: "episode",
  };
  // 五片星域散在立体空间里（x 左右、y 上下、z 前后都错开）：R 是这一片大概多大（星云、名字的位置用）
  var GALAXIES = [
    { id: "about", name: "关于你", color: [242, 141, 184], center: [-32, 7, -2], R: 21 },
    { id: "self", name: "她自己", color: [201, 167, 245], center: [38, 1, -14], R: 9 },
    { id: "lesson", name: "她学到的", color: [150, 228, 212], center: [8, 25, -22], R: 10.5 },
    { id: "knowledge", name: "她在网上学会的", color: [170, 206, 255], center: [40, -25, -12], R: 8 },
    { id: "episode", name: "聊过的事", color: [255, 206, 168], center: [-12, -17, 18], R: 10 },
  ];
  // 把一片平的形状在空间里斜过来：先绕 x 轴（远的一边抬起来），再绕 z 轴（左右歪一点）
  function tilt(c, x, y, z, ax, az) {
    var y1 = y * Math.cos(ax) - z * Math.sin(ax), z1 = y * Math.sin(ax) + z * Math.cos(ax);
    return { x: c[0] + x * Math.cos(az) - y1 * Math.sin(az), y: c[1] + x * Math.sin(az) + y1 * Math.cos(az), z: c[2] + z1 };
  }
  var ABOUT_TILT = [0.42, 0.3], SELF_TILT = [0.38, -0.4];   // 斜得多一点：盘和环都看得出前后，不是正对着的平面
  function kindGal(k) { return KIND_GAL[k] || "about"; }
  function galOf(gid) { return GALAXIES.filter(function (g) { return g.id === gid; })[0] || GALAXIES[0]; }

  // 关于你的一条旋臂上的一点：一个斜着朝向镜头的旋涡盘；f 0→1 从核心到外面，w 是横着偏多少，h 是盘的厚度方向
  function spiralAt(c, arm, f, w, h) {
    var r = 2.4 + 19.0 * Math.pow(f, 0.9);
    var th = arm * TAU / 3 - SPIN * f * 2.45;           // 越往外角度越小：逆时针转时旋臂往后拖
    var px = Math.cos(th) * r + Math.cos(th + Math.PI / 2) * w, pz = Math.sin(th) * r + Math.sin(th + Math.PI / 2) * w;
    return tilt(c, px, h || 0, -pz, ABOUT_TILT[0], ABOUT_TILT[1]);
  }
  // 她自己那一圈环上的一点：斜得很厉害的环，一半在前一半在后
  function orbitAt(c, ang, R, h) {
    return tilt(c, Math.cos(ang) * R, h || 0, -Math.sin(ang) * R, SELF_TILT[0], SELF_TILT[1]);
  }
  // 聊过的事：在星海前面蜿蜒的一道河（银河），上下起伏、前后绕。u 0→1 从左到右
  function riverAt(c, u) {
    return { x: c[0] + (u - 0.5) * 66, y: c[1] + Math.sin(u * Math.PI * 1.5) * 3.5 + u * 3, z: c[2] + Math.cos(u * Math.PI * 1.2) * 10 };
  }

  // 关于你：三条对数螺旋臂；越靠核心越新
  function layoutSpiral(list, c) {
    var ARM = { fact: 0, preference: 1, plan: 0, event: 2, other: 1 };
    var counts = [0, 0, 0], totals = [0, 0, 0], arms = [[], [], []], out = [];
    list.forEach(function (m) { totals[ARM[m.kind] == null ? 2 : ARM[m.kind]]++; });
    list.forEach(function (m) {
      var a = ARM[m.kind] == null ? 2 : ARM[m.kind];
      var k = counts[a]++, n = Math.max(1, totals[a]);
      var f = n <= 1 ? 0.62 : (k + 0.62) / (n + 0.12);
      var p = spiralAt(c, a, f + (hash(m.id + "#a") - 0.5) * 0.015, (hash(m.id + "#b") - 0.5) * 1.4, (hash(m.id + "#c") - 0.5) * 1.8);
      arms[a].push(m.id);
      out.push(p);
    });
    return { pos: out, spines: arms.filter(function (a) { return a.length >= 2; }), closed: false, base: 0.085 };
  }

  // 她自己：一圈倾斜的轨道环——一半在前一半在后，倾斜本身就是纵深
  function layoutOrbit(list, c) {
    var R = 8.8, n = Math.max(1, list.length), out = [];
    list.forEach(function (m, i) {
      out.push(orbitAt(c, -Math.PI * 0.52 + (i / n) * TAU * 0.96, R, (hash(m.id + "#a") - 0.5) * 0.6));
    });
    return { pos: out, spines: [list.map(function (m) { return m.id; })], closed: true, base: 0.07 };
  }

  // 她学到的 / 她在网上学会的：晶簇——主星在中心，外面两层环，同类挨在一起
  function layoutCrystal(list, c, gid) {
    var order = list.slice().sort(function (a, b) { return (b.core ? 1 : 0) - (a.core ? 1 : 0); });
    var posById = {}, out = [];
    var put = function (m, x, y, z) { posById[m.id] = { x: c[0] + x, y: c[1] + y, z: c[2] + z }; };
    if (order.length) put(order[0], 0, 0.8, 0);
    var ring1 = order.slice(1, 7), ring2 = order.slice(7);
    // 两层是立体的球壳（斐波那契球面上均匀撒开），转过来哪一面看都是一团星簇
    var place = function (m, i, arr, R, off) {
      var k = Math.max(1, arr.length), yy = 1 - 2 * (i + 0.5) / k, rr = Math.sqrt(Math.max(0, 1 - yy * yy));
      var ang = i * 2.39996 + off, j = 1 + (hash(m.id + "#a") - 0.5) * 0.18;
      put(m, Math.cos(ang) * rr * R * j, yy * R * 0.8 * j, Math.sin(ang) * rr * R * j);
    };
    ring1.forEach(function (m, i) { place(m, i, ring1, 5.6, 0); });
    ring2.forEach(function (m, i) { place(m, i, ring2, 10.4, 1.1); });
    var spokes = [];
    if (order.length > 1) {
      var hub = order[0].id;
      ring1.forEach(function (m) { spokes.push([hub, m.id]); });
      ring2.forEach(function (m) { spokes.push([hub, m.id]); });
    }
    list.forEach(function (m) { out.push(posById[m.id] || { x: c[0], y: c[1], z: c[2] }); });
    return { pos: out, spines: spokes, closed: false, base: 0.055 };
  }

  // 聊过的事：一条往时间深处流的河——左右是日子，前后是远近
  function layoutRiver(list, c) {
    var n = Math.max(1, list.length), out = [];
    var at = function (u) { return riverAt(c, u); };
    list.forEach(function (m, i) {
      var u = n <= 1 ? 0.5 : i / (n - 1);
      var p = at(0.07 + u * 0.86);
      out.push({
        x: p.x + (hash(m.id + "#a") - 0.5) * 3.0,
        y: p.y + (hash(m.id + "#b") - 0.5) * 2.6,
        z: p.z + (hash(m.id + "#c") - 0.5) * 3.4,
      });
    });
    return { pos: out, spines: [list.map(function (m) { return m.id; })], closed: false, base: 0.085 };
  }

  function layoutFor(gid, list) {
    var c = galOf(gid).center;
    if (gid === "about") return layoutSpiral(list, c);
    if (gid === "self") return layoutOrbit(list, c);
    if (gid === "lesson" || gid === "knowledge") return layoutCrystal(list, c, gid);
    return layoutRiver(list, c);
  }

  // 一片星海：五片星域各摆各的，外加“说到同一件事”的直线关系
  function layout(list) {
    var byGid = {};
    GALAXIES.forEach(function (g) { byGid[g.id] = []; });
    list.slice().sort(function (a, b) { return (a.created_at || 0) - (b.created_at || 0); })
      .forEach(function (m) { byGid[kindGal(m.kind)].push(m); });
    var stars = [], spines = [];
    GALAXIES.forEach(function (g) {
      var ls = byGid[g.id].slice().reverse();       // 新的在前：螺旋臂里越靠核心越新
      var laid = layoutFor(g.id, ls);
      var posById = {};
      ls.forEach(function (m, i) {
        var p = laid.pos[i] || { x: g.center[0], y: g.center[1], z: g.center[2] };
        posById[m.id] = p;
        stars.push({ id: m.id, gid: g.id, pos: p, core: !!m.core, created_at: m.created_at || 0 });
      });
      laid.spines.forEach(function (ids, i) {
        var pts = ids.map(function (id) { return posById[id]; }).filter(Boolean);
        if (pts.length >= 2) spines.push({ gid: g.id, pts: pts, closed: !!(laid.closed && i === 0), base: laid.base });
      });
    });
    return { stars: stars, spines: spines, links: relate(list, stars) };
  }

  // 说到同一件事的两颗星之间：直线。每颗最多连两根，太不像的不连
  function relate(list, stars) {
    var grams = {}, seen = {}, links = [];
    function bigrams(text) {
      var t = String(text || "").replace(/[\s，。、！？；：“”‘’（）()《》【】,.!?;:'"\-—…·]/g, ""), out = {};
      for (var i = 0; i < t.length - 1; i++) out[t.slice(i, i + 2)] = 1;
      return out;
    }
    var byId = {};
    stars.forEach(function (s) { byId[s.id] = s; });
    list.forEach(function (m) { grams[m.id] = bigrams(m.content); });
    stars.forEach(function (s) {
      var mine = grams[s.id], best = [];
      for (var i = 0; i < stars.length; i++) {
        var o = stars[i];
        if (o.id === s.id) continue;
        var g2 = grams[o.id] || {}, hit = 0, tot = 0;
        for (var k in mine) { tot++; if (g2[k]) hit++; }
        for (var k2 in g2) { if (!mine[k2]) tot++; }
        var sim = tot ? hit / tot : 0;
        if (sim >= 0.18) best.push({ id: o.id, sim: sim });
      }
      best.sort(function (a, b) { return b.sim - a.sim; });
      best.slice(0, 2).forEach(function (b) {
        var key = [s.id, b.id].sort().join("~");
        if (seen[key]) return;
        seen[key] = 1;
        links.push({ a: s.id, b: b.id, straight: true, sim: b.sim });
      });
    });
    return links;
  }

  function homeState() { return { tx: HOME.tx, ty: HOME.ty, tz: HOME.tz, dist: HOME_DIST, yaw: HOME.yaw, pitch: HOME.pitch, fov: 58 }; }

  // 点开一颗星：镜头只做一件事——顺着它现在的方向推过去，停在它身上，它落在正中。
  // 朝向一点不动（yaw 就是现在的 yaw）：只平移 + 推近，星在屏幕上只会一路往中间走。
  // （12-05 修：原来 yaw 取“星 → 原来看的那一点”的方向，星在那一点前面时镜头会绕到星海背面，最多转 179°）
  function cameraPlan(cam, star, kind) {
    var yaw = cam.yaw;
    var pitch = clamp(cam.pitch, -0.35, 0.8);
    // 视场只在回全景时归位：点星途中不收，收了会让偏在一边的星先被放大出去（就是“往回跳一下”）
    var dist = kind === "out" ? HOME_DIST : 9.5;
    var fov = kind === "out" ? 58 : cam.fov;
    return {
      tx: kind === "out" ? HOME.tx : star.x,
      ty: kind === "out" ? HOME.ty : star.y,
      tz: kind === "out" ? HOME.tz : star.z,
      dist: dist, yaw: kind === "out" ? HOME.yaw : yaw, pitch: kind === "out" ? HOME.pitch : pitch, fov: fov,
    };
  }

  // 每帧逼近：和 starmap.js 一样按秒算，和帧率无关
  function stepState(cam, goal, dt) {
    var a = 1 - Math.exp(-dt / RATE);
    cam.tx += (goal.tx - cam.tx) * a;
    cam.ty += (goal.ty - cam.ty) * a;
    cam.tz += (goal.tz - cam.tz) * a;
    cam.dist += (goal.dist - cam.dist) * a;
    cam.pitch += (goal.pitch - cam.pitch) * a;
    cam.fov += (goal.fov - cam.fov) * a;
    var d = ((goal.yaw - cam.yaw + Math.PI) % TAU + TAU) % TAU - Math.PI;
    cam.yaw += d * a;
    // 逼近是渐近的，最后那一两个像素会一直蹭：差得足够小就直接落定，别让人盯着看它慢慢抖
    var dyaw = ((goal.yaw - cam.yaw + Math.PI) % TAU + TAU) % TAU - Math.PI;
    if (Math.abs(goal.tx - cam.tx) + Math.abs(goal.ty - cam.ty) + Math.abs(goal.tz - cam.tz) +
        Math.abs(goal.dist - cam.dist) < 0.05 && Math.abs(dyaw) + Math.abs(goal.pitch - cam.pitch) < 0.002 &&
        Math.abs(goal.fov - cam.fov) < 0.05) {
      cam.tx = goal.tx; cam.ty = goal.ty; cam.tz = goal.tz; cam.dist = goal.dist;
      cam.yaw = goal.yaw; cam.pitch = goal.pitch; cam.fov = goal.fov;
    }
    return cam;
  }

  // 右键拖动转向：镜头站在原地转头（不是绕着看的那一点转）。看的那一点跟着挪，镜头位置一点不动
  function turnInPlace(c, dx, dy) {
    var p = camPosition(c);
    var yaw = c.yaw - dx * 0.0032;                       // 往右拖 = 往右看
    var pitch = clamp(c.pitch + dy * 0.0024, -0.5, 0.95);
    var cp = Math.cos(pitch), sp = Math.sin(pitch);
    return { tx: p.x - Math.sin(yaw) * cp * c.dist, ty: p.y - sp * c.dist, tz: p.z - Math.cos(yaw) * cp * c.dist,
      dist: c.dist, yaw: yaw, pitch: pitch, fov: c.fov };
  }

  function camPosition(c) {
    var cp = Math.cos(c.pitch), sp = Math.sin(c.pitch);
    return {
      x: c.tx + Math.sin(c.yaw) * cp * c.dist,
      y: c.ty + sp * c.dist,
      z: c.tz + Math.cos(c.yaw) * cp * c.dist,
    };
  }

  /* ---------------------------------------------------------------- 运行时 */

  function hasWebGL() {
    try {
      var cv = document.createElement("canvas");
      return !!(cv.getContext("webgl") || cv.getContext("experimental-webgl"));
    } catch (e) { return false; }
  }
  // 第一次要用时才加载 three；同一页只加载一次
  var threeWait = null;
  function loadThree(done, fail) {
    if (window.THREE) { done(); return; }
    if (!threeWait) {
      threeWait = { ok: [], bad: [] };
      var tag = document.createElement("script");
      tag.src = THREE_SRC;
      tag.async = true;
      tag.onload = function () { var w = threeWait; (window.THREE ? w.ok : w.bad).forEach(function (f) { f(); }); w.ok = []; w.bad = []; };
      tag.onerror = function () { var w = threeWait; threeWait = null; w.bad.forEach(function (f) { f(); }); };
      document.head.appendChild(tag);
    }
    threeWait.ok.push(done); threeWait.bad.push(fail);
  }

  var Sky = {
    follow: true,
    picked: null,
    _root: null,
    _opts: {},
    _mounted: false,

    mount: function (root, opts) {
      if (!root || this._mounted || this._loading) return;
      this._opts = opts || {};
      this._root = root;
      var self = this;
      this._loading = true;
      loadThree(function () {
        self._loading = false;
        try {
          self._boot(window.THREE, root);
        } catch (err) {
          // 出不来（显卡驱动、上下文被抢）：一句话都不留，换回 2D 星图
          self._fallback();
          return;
        }
        self._mounted = true;
        if (self._list) self.set(self._list, self._search);     // 加载 three 那一会儿收到的记忆
      }, function () { self._loading = false; self._fallback(); });
    },

    // 换回 2D 星图（起不来，或者用着用着显卡把上下文收走了）。
    // 12-05 修：原来只换了 window.MemSky，html 上的 data-sky="webgl" 还在，CSS 把 2D 画布藏着——整片是黑的
    _fallback: function () {
      var root = this._root, opts = this._opts, list = this._list, q = this._search;
      this._teardown();
      document.documentElement.removeAttribute("data-sky");
      if (this._canvas && this._canvas.parentNode) this._canvas.parentNode.removeChild(this._canvas);
      var labels = root && root.querySelector(".sky-labels");
      if (labels) labels.parentNode.removeChild(labels);
      if (root) root.style.background = "";              // 底色交还给 2D（它自己画）
      if (window.__memSky2d && root) {
        window.MemSky = window.__memSky2d;
        window.MemSky.mount(root, opts);
        if (list) window.MemSky.set(list, q || "");
      }
    },

    _boot: function (THREE, root) {
      var self = this;
      this.T = THREE;

      var canvas = document.createElement("canvas");
      canvas.className = "sky-gl";
      canvas.setAttribute("aria-hidden", "true");
      root.insertBefore(canvas, root.firstChild);     // 放最底下：卡片、按钮、提示都在它上面
      this._canvas = canvas;
      canvas.addEventListener("webglcontextlost", function (e) { e.preventDefault(); self._fallback(); });

      var renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true, alpha: true });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setClearColor(0x000000, 0);
      this.renderer = renderer;

      var scene = new THREE.Scene();
      var camera = new THREE.PerspectiveCamera(58, 1, 0.4, 1200);
      scene.add(camera);
      this.scene = scene;
      this.camera = camera;

      var sky = new THREE.Group();
      scene.add(sky);
      this.sky = sky;

      this.mats = makeTextures(THREE);
      this.stars = [];
      this.links = [];
      this.guides = [];
      this.index = {};

      buildBackground(THREE, scene, camera, this);

      this.cam = homeState();
      this.goal = homeState();
      this.cam.dist = 320; this.cam.fov = 64;          // 开场从很远推近，不是“啪”一下出现
      this.picked = null;
      this.follow = true;
      this._flyKind = "out";
      this._lastNow = 0;

      this._bind(root, canvas);
      this._resize();
      this._start();
    },

    set: function (memories, query) {
      var list = (memories || []).filter(function (m) { return m && m.id && m.content; });
      this._list = list;
      if (!this._mounted) { this._search = String(query || "").trim().toLowerCase(); return; }
      // 12-05 修：原来 key 里没有内容/改动时间，改了一条记忆星不重建，点星拿到的还是改之前那份
      var key = list.length + "|" + list.map(function (m) {
        return m.id + ":" + (m.kind || "") + ":" + (m.created_at || 0) + ":" + (m.updated_at || "") + ":" + String(m.content).length;
      }).join(",");
      if (key !== this._key) { this._key = key; this._build(list); }
      var self = this;
      list.forEach(function (m) { var r = self.index[m.id]; if (r) r.m = m; });
      if (this.picked && this.index[this.picked.id]) this.picked = this.index[this.picked.id].m;
      this._search = String(query || "").trim().toLowerCase();
      this._lit(this._search);
    },

    select: function (m, open) {
      if (!this._mounted || !m || !m.id || !this.index[m.id]) return;
      var star = this.index[m.id], prev = this.picked;
      this.picked = m;
      this.follow = true;
      this._flyKind = prev ? "next" : "in";
      this._pickAnchor = star.pos;
      this.goal = cameraPlan(this.cam, this._world(star.pos), "in");
      if (this._gal) { this._gal = null; this._legend(); }
      this._markLinks(m.id);
      if (this._opts.onMode) this._opts.onMode({ picked: true, follow: true });
    },

    step: function (dir) {
      if (!this._mounted) return false;
      // 12-05 修：原来走的是“关系线另一头”，没有关系线的星按了没反应；和 2D 版统一成同一片里按时间走
      var cur = this.picked, rec = cur && this.index[cur.id];
      if (!rec) return false;
      var pool = this.stars.filter(function (s) { return s.gid === rec.gid; })
        .sort(function (a, b) { return (a.created_at || 0) - (b.created_at || 0); }).map(function (s) { return s.m; });
      var at = pool.findIndex(function (x) { return x.id === cur.id; });
      var next = pool[at + dir];
      if (!next) return false;
      this.select(next, true);
      if (this._opts.onOpen) this._opts.onOpen(next);
      return true;
    },

    setFollow: function (on) {
      if (!this._mounted) return;
      this.follow = !!on;
      if (this._opts.onMode) this._opts.onMode({ picked: !!this.picked, follow: this.follow });
    },

    unpick: function () {
      if (!this._mounted) return;
      var prev = this.picked;
      this.picked = null;
      this.follow = false;
      this._pickAnchor = null;
      this._flyKind = "out";
      if (this._gal) { this._gal = null; this._legend(); }
      this.goal = cameraPlan(this.cam, { x: HOME.tx, y: HOME.ty, z: HOME.tz }, "out");
      this.goal.fov = this._homeFov || 58;           // 收着（一线星空）时视场大一点，原来算了没用上
      this._markLinks(null);
      if (this._opts.onMode) this._opts.onMode({ picked: false, follow: false });
    },

    // 点下面星域的名字：镜头飞到那一片的中间（不点开哪颗星）
    flyToGalaxy: function (gid) {
      if (!this._mounted) return;
      var mine = this.stars.filter(function (s) { return s.gid === gid; });
      if (!mine.length) return;
      var c = { x: 0, y: 0, z: 0 };
      mine.forEach(function (s) { c.x += s.pos.x; c.y += s.pos.y; c.z += s.pos.z; });
      c.x /= mine.length; c.y /= mine.length; c.z /= mine.length;
      var far = 0;
      mine.forEach(function (s) { far = Math.max(far, dist3(s.pos, c)); });
      if (this.picked) {                                              // 卡片开着先收（走“← 回到星海”，app.js 那边的状态跟着对）
        var back = document.getElementById("sky-back");
        if (back) back.click(); else this.unpick();
      }
      this._pickAnchor = c;                                            // 跟着星海转，这一片一直在正中
      var plan = cameraPlan(this.cam, this._world(c), "in");
      plan.dist = clamp(far * 2.6 + 10, 18, 90);
      this.goal = plan;
      this._gal = gid;
      this._legend();
      if (this._opts.onMode) this._opts.onMode({ picked: false, follow: false, away: true });   // “← 回到星海”也要出来
    },

    // 星域的名字写在天上（和 2D 一样）：“关于你 · 31”，点名字飞过去。原来左下角另放一列，和天上的重复了
    _legend: function () {
      var root = this._root, self = this;
      if (!root) return;
      var box = root.querySelector(".sky-labels");
      if (!box) {
        box = document.createElement("div");
        box.className = "sky-labels";
        box.addEventListener("click", function (e) {
          var b = e.target.closest && e.target.closest("button[data-gal]");
          if (b) self.flyToGalaxy(b.getAttribute("data-gal"));
        });
        root.appendChild(box);
      }
      this._labelBox = box;
      var mine = {};
      this.stars.forEach(function (s) { (mine[s.gid] = mine[s.gid] || []).push(s); });
      box.innerHTML = "";
      this._labelAt = [];
      GALAXIES.forEach(function (g) {
        var list = mine[g.id];
        if (!list || !list.length) return;
        var c = { x: 0, y: 0, z: 0 };
        list.forEach(function (s) { c.x += s.pos.x; c.y += s.pos.y; c.z += s.pos.z; });
        c.x /= list.length; c.y /= list.length; c.z /= list.length;
        var far = 0;
        list.forEach(function (s) { far = Math.max(far, dist3(s.pos, c)); });
        var b = document.createElement("button");
        b.type = "button";
        b.setAttribute("data-gal", g.id);
        b.title = "飞到“" + g.name + "”这一片";
        b.textContent = g.name + " · " + list.length;
        b.style.color = rgb(mixW(g.color, 0.4));
        box.appendChild(b);
        self._labelAt.push({ gid: g.id, el: b, x: c.x, y: c.y, z: c.z, below: g.id === "episode" ? 4.5 : g.id === "knowledge" ? Math.max(3, far) + 2.6 : -(Math.max(3, far) * 0.8 + 3) });   // 名字多数写在那一片上面：下面挨着那道河
      });
    },

    tick: function () { /* 自走 rAF；这里留一个空实现，和 2D 版接口对齐 */ },

    /* -------- 建星：位置、星本身、关系线、骨架 -------- */
    _build: function (list) {
      var THREE = this.T, self = this;
      this._clearSky();
      var laid = layout(list);
      var byId = {};
      list.forEach(function (m) { byId[m.id] = m; });

      laid.stars.forEach(function (s) {
        var m = byId[s.id];
        if (!m) return;
        var g = galOf(s.gid);
        var sizeK = s.core ? 1.35 : 1;
        var rec = { m: m, gid: s.gid, pos: s.pos, color: g.color, sizeK: sizeK, created_at: s.created_at };
        // 和 2D 星图同一种画法（12-05 他：3D 不如 2D 好看）：外面一圈带颜色的光晕、带颜色的光、中间白亮的芯，亮的星有细光芒
        var tx = starTextures(THREE, self.mats, g.color);
        var sprite = function (map, op) {
          return new THREE.Sprite(new THREE.SpriteMaterial({ map: map, color: 0xffffff, transparent: true,
            opacity: op, depthWrite: false, blending: THREE.AdditiveBlending }));
        };
        rec.halo = sprite(tx.halo, 0.5);
        rec.body = sprite(tx.body, 0.85);
        rec.core = sprite(tx.core, 0.9);
        rec.ray = sprite(tx.ray, 0);
        [rec.halo, rec.body, rec.core, rec.ray].forEach(function (sp) {
          sp.position.set(s.pos.x, s.pos.y, s.pos.z);
          self.sky.add(sp);
        });
        rec.ray.visible = false;
        self.stars.push(rec);
        self.index[m.id] = rec;
      });

      // 关系线：两点之间直线；按距离分轻重，近的亮
      laid.links.forEach(function (l) {
        var A = self.index[l.a], B = self.index[l.b];
        if (!A || !B) return;
        var len = dist3(A.pos, B.pos);
        var base = clamp(0.11 - len * 0.00105, 0.034, 0.11);
        var geo = new THREE.BufferGeometry().setFromPoints([
          new THREE.Vector3(A.pos.x, A.pos.y, A.pos.z),
          new THREE.Vector3(B.pos.x, B.pos.y, B.pos.z),
        ]);
        var mat = new THREE.LineBasicMaterial({
          color: new THREE.Color(rgb(mix(A.color, B.color))), transparent: true,
          opacity: base, depthWrite: false, blending: THREE.AdditiveBlending,
        });
        var line = new THREE.Line(geo, mat);
        line.frustumCulled = false;
        self.sky.add(line);
        self.links.push({ a: l.a, b: l.b, line: line, mat: mat, base: base });
      });

      // 骨架线：同一片里挨着的星连起来，直的（和 2D 一样；12-05 他定的“先都用直线”）
      laid.spines.forEach(function (sp) {
        var pts = sp.pts.map(function (p) { return new THREE.Vector3(p.x, p.y, p.z); });
        if (sp.closed && pts.length > 2) pts.push(pts[0].clone());
        var geo = new THREE.BufferGeometry().setFromPoints(pts);
        var mat = new THREE.LineBasicMaterial({
          color: new THREE.Color(rgb(galOf(sp.gid).color)), transparent: true,
          opacity: sp.base, depthWrite: false, blending: THREE.AdditiveBlending,
        });
        var line = new THREE.Line(geo, mat);
        line.frustumCulled = false;
        self.sky.add(line);
        self.guides.push({ line: line, mat: mat, base: sp.base });
      });

      // 星云和星尘：每片星域底下一团柔光 + 顺着它的形状撒的细星尘，整片星海铺一层淡淡的银河盘——这才像“星海”
      this._dust = buildDust(THREE, this.sky, laid, this.mats);
      this._legend();
    },

    // 12-05 修：原来星的材质、关系线的几何体都没释放，每改一条记忆显存就漏一批
    _clearSky: function () {
      var sky = this.sky;
      this.stars.forEach(function (r) { [r.halo, r.body, r.core, r.ray].forEach(function (o) { sky.remove(o); o.material.dispose(); }); });
      if (this._dust) {
        this._dust.objects.forEach(function (o) { sky.remove(o); if (o.geometry) o.geometry.dispose(); o.material.dispose(); });
        this._dust = null;
      }
      this.links.forEach(function (l) { sky.remove(l.line); l.line.geometry.dispose(); l.mat.dispose(); });
      this.guides.forEach(function (g) { sky.remove(g.line); g.line.geometry.dispose(); g.mat.dispose(); });
      this.stars = []; this.links = []; this.guides = []; this.index = {};
    },

    _world: function (p) {
      this.sky.updateMatrixWorld();
      return new this.T.Vector3(p.x, p.y, p.z).applyMatrix4(this.sky.matrixWorld);
    },

    // 鼠标下面是哪颗星：按屏幕上的距离找最近的一颗（18px 以内）。
    // 原来用看不见的球做射线检测：球是固定大小，推近以后旁边那颗的球能挡住一大片
    _pickAt: function (clientX, clientY) {
      var box = this._canvas.getBoundingClientRect(), v = new this.T.Vector3();
      var x = clientX - box.left, y = clientY - box.top, best = null, bestD = 18 * 18;
      this.sky.updateMatrixWorld();
      this.camera.updateMatrixWorld();
      for (var i = 0; i < this.stars.length; i++) {
        var s = this.stars[i];
        v.set(s.pos.x, s.pos.y, s.pos.z).applyMatrix4(this.sky.matrixWorld).project(this.camera);
        if (v.z > 1 || v.z < -1) continue;
        var sx = (v.x * 0.5 + 0.5) * box.width - x, sy = (-v.y * 0.5 + 0.5) * box.height - y, d = sx * sx + sy * sy;
        if (d < bestD) { bestD = d; best = s.m; }
      }
      return best;
    },

    _siblings: function (m) {
      var out = [];
      this.links.forEach(function (l) {
        var id = l.a === m.id ? l.b : (l.b === m.id ? l.a : null);
        if (!id || out.some(function (x) { return x.id === id; })) return;
        var rec = this.index && this.index[id];
        if (rec) out.push(rec.m);
      }, this);
      return out;
    },

    _markLinks: function (id) {
      this.links.forEach(function (l) {
        var on = id && (l.a === id || l.b === id);
        l.on = !!on;
        l.mat.opacity = on ? clamp(l.base * 4, 0.18, 0.42) : l.base * 0.8;
      });
    },

    _lit: function (q) {
      var self = this;
      var hit = {};
      var words = q ? q.split(/\s+/).filter(Boolean) : [];
      if (words.length) {
        this.stars.forEach(function (s) {
          var hay = ((s.m.content || "") + " " + (s.m.evidence || "") + " " + ((s.m.tags || []).join ? s.m.tags.join(" ") : "")).toLowerCase();
          if (words.every(function (w) { return hay.indexOf(w) >= 0; })) hit[s.m.id] = 1;
        });
      }
      this.stars.forEach(function (s) {
        s.dim = q ? (hit[s.m.id] ? 1.25 : 0.42) : 1;
      });
    },

    /* -------- 交互 -------- */
    _bind: function (root, canvas) {
      var self = this;
      var dragging = false, moved = 0, lx = 0, ly = 0, turning = false;

      canvas.style.cursor = "grab";
      canvas.addEventListener("pointerdown", function (e) {
        // 右键（或按住 Shift）拖动 = 转向：站在原地转头。左键拖动 = 环视：绕着看的那一点转
        turning = e.button === 2 || e.shiftKey;
        dragging = true; self._dragging = true; moved = 0; lx = e.clientX; ly = e.clientY;
        try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* 老浏览器 */ }
      });
      canvas.addEventListener("pointermove", function (e) {
        if (dragging) {
          var dx = e.clientX - lx, dy = e.clientY - ly;
          moved += Math.abs(dx) + Math.abs(dy);
          if (turning) {
            // 转向：看的那一点离开了星，不再跟着星走；镜头和目标一起改（不缓），手到哪看到哪
            if (moved >= 3) {
              self._pickAnchor = null;
              if (self.picked && self.follow) self.setFollow(false);
              var t = turnInPlace(self.cam, dx, dy);
              ["tx", "ty", "tz", "yaw", "pitch"].forEach(function (k) { self.cam[k] = t[k]; self.goal[k] = t[k]; });
              self.goal.dist = self.cam.dist;
            }
            lx = e.clientX; ly = e.clientY;
            return;
          }
          self.goal.yaw -= dx * 0.0032;
          self.goal.pitch = clamp(self.goal.pitch + dy * 0.0018, -0.5, 0.95);
          // 真拖过了才算“自己看”：跟随关掉，跟随按钮的状态也一起变（原来按钮不知道）
          if (moved >= 7 && self.picked && self.follow) self.setFollow(false);
          lx = e.clientX; ly = e.clientY;
          return;
        }
        self._hovered = self._pickAt(e.clientX, e.clientY);
        canvas.style.cursor = self._hovered ? "pointer" : "grab";
        self._tip(e.clientX, e.clientY);
      });
      canvas.addEventListener("pointerup", function (e) {
        var was = dragging; dragging = false; self._dragging = false;
        if (!was || moved >= 7 || turning) return;          // 右键只管转向，不点星
        var m = self._pickAt(e.clientX, e.clientY);
        if (!m) return;
        self._hovered = null; self._tip(0, 0);
        self.select(m, true);
        if (self._opts.onOpen) self._opts.onOpen(m);
      });
      canvas.addEventListener("wheel", function (e) {
        e.preventDefault();
        self.goal.dist = clamp(self.goal.dist * Math.exp(e.deltaY * 0.0009), 6, 320);
      }, { passive: false });
      canvas.addEventListener("contextmenu", function (e) { e.preventDefault(); });
      canvas.addEventListener("pointerleave", function () { if (!dragging) { self._hovered = null; self._tip(0, 0); } });
      // 双击回全景：和点“← 回到星海”一样（卡片一起收，app.js 那边的状态跟着对）
      canvas.addEventListener("dblclick", function () {
        var back = document.getElementById("sky-back");
        if (back) back.click(); else self.unpick();
      });

      // 展开 / 收起、窗口变化：重排画布
      if (window.ResizeObserver) {
        this._ro = new ResizeObserver(function () { self._resize(); });
        this._ro.observe(root);
      }
      // 记下来，换回 2D（_teardown）时一起摘掉（原来留在 window / document 上，星海没了还在被叫）
      this._onResize = function () { self._resize(); };
      this._onVis = function () { self._kick(); };
      window.addEventListener("resize", this._onResize);
      this._mo = new MutationObserver(function () { self._resize(); self._kick(); });
      this._mo.observe(root, { attributes: true, attributeFilter: ["data-open", "class"] });
      document.addEventListener("visibilitychange", this._onVis);
    },

    _tip: function (x, y) {
      var el = this._root.querySelector(".sky-tip");
      if (!el) return;
      if (!this._hovered) { el.hidden = true; return; }
      el.hidden = false;
      el.textContent = this._hovered.content.length > 42 ? this._hovered.content.slice(0, 42) + "…" : this._hovered.content;
      var box = this._root.getBoundingClientRect();
      el.style.left = clamp(x - box.left + 14, 8, box.width - 200) + "px";
      el.style.top = clamp(y - box.top + 12, 8, box.height - 40) + "px";
    },

    _resize: function () {
      var root = this._root, camera = this.camera, renderer = this.renderer;
      if (!root || !camera || !renderer) return;
      var w = Math.max(1, root.clientWidth), h = Math.max(1, root.clientHeight);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h, false);
      this._w = w; this._h = h;
      // 收着的时候（一线星空）镜头拉远、抬一点，露出一条银河
      this._homeFov = h < 220 ? 62 : 58;
    },

    _start: function () {
      var self = this;
      var loop = function (t) {
        self._raf = requestAnimationFrame(loop);
        self._frame(t);
      };
      this._raf = requestAnimationFrame(loop);
    },

    _kick: function () { this._lastNow = 0; },

    _frame: function (t) {
      if (!this._visible()) { this._lastNow = t; return; }
      // 上限放到 0.12 秒：老机器 / 掉帧时（16~60ms 一帧）镜头不会变成慢动作；
      // 再大就是切走又切回来了，那一段不该算进去
      var dt = this._lastNow ? Math.min(0.12, (t - this._lastNow) / 1000) : 0.016;
      this._lastNow = t;
      var T = this.T, THREE = T, camera = this.camera, sky = this.sky;

      // 星海自转：33 分钟一圈（转的是空间，不是画面）
      if (!this._reduce) sky.rotation.y += SPIN * dt * TAU / SKY_TURN;      // 从上往下看逆时针

      // 点开之后跟随：绕着这颗星极慢地转，10 分钟一圈
      if (this.picked && this.follow && !this._dragging && !this._reduce) this.goal.yaw += dt * TAU / ORBIT_TURN;

      // 星在转，目标要跟着它走：不然"跟着转"时它会慢慢飘出正中
      if (this._pickAnchor) {
        sky.updateMatrixWorld();
        var wp = new THREE.Vector3(this._pickAnchor.x, this._pickAnchor.y, this._pickAnchor.z).applyMatrix4(sky.matrixWorld);
        this.goal.tx = wp.x; this.goal.ty = wp.y; this.goal.tz = wp.z;
      }

      stepState(this.cam, this.goal, this._reduce ? 10 : dt);     // 减少动态效果：镜头直接到位，不飞
      var p = camPosition(this.cam);
      camera.position.set(p.x, p.y, p.z);
      camera.lookAt(this.cam.tx, this.cam.ty, this.cam.tz);
      if (Math.abs(camera.fov - this.cam.fov) > 0.02) { camera.fov = this.cam.fov; camera.updateProjectionMatrix(); }

      // 星的亮度、大小：屏幕上大小基本恒定，拉近时才有"扑面"的透视
      var time = t / 1000;
      var rel = this.picked ? this._siblings(this.picked) : null;
      var relIds = {};
      if (rel) rel.forEach(function (x) { relIds[x.id] = 1; });
      var nowS = Date.now() / 1000;
      sky.updateMatrixWorld();
      var wpos = this._wpos || (this._wpos = new THREE.Vector3());
      for (var i = 0; i < this.stars.length; i++) {
        var s = this.stars[i];
        wpos.set(s.pos.x, s.pos.y, s.pos.z).applyMatrix4(sky.matrixWorld);
        var dc = camera.position.distanceTo(wpos);
        var breath = this._reduce ? 0.6 : 0.5 + 0.5 * Math.sin(time * TAU / (5.5 + (i % 7) * 0.7) + i);
        var fresh = 0.72 + 0.28 * Math.exp(-Math.max(0, nowS - s.created_at) / 86400 / 60);  // 越新越亮
        var isPick = this.picked && this.picked.id === s.m.id;
        var near = !!relIds[s.m.id];
        var dim = s.dim || 1;
        if (this.picked) dim *= isPick ? 1 : (near ? 0.9 : 0.5);
        // 大小照 2D：越新越大越亮（bright 0.4~1），光晕跟着呼吸胀缩；屏幕上的大小基本恒定（unit 跟着距离走）
        var unit = dc * 0.024, bright = 0.4 + 0.6 * (fresh - 0.72) / 0.28;
        var r = (0.62 + 0.5 * bright) * s.sizeK * (isPick ? 1.6 : 1);
        s.halo.scale.setScalar(unit * r * (5.6 + 1.4 * breath));
        s.halo.material.opacity = clamp((0.36 + 0.26 * breath) * dim, 0, 1);      // 叠在一起的不至于糊成一团白
        s.body.scale.setScalar(unit * r * (2.4 + 0.25 * breath));
        s.body.material.opacity = clamp(0.68 * dim, 0, 1);
        s.core.scale.setScalar(unit * r * (0.84 + 0.12 * breath));
        s.core.material.opacity = clamp(1.1 * (0.6 + 0.4 * dim), 0, 1);
        // 12-05 修：原来写的是 s.core——那是星芯的贴图对象，永远为真，于是每颗星都长了十字光芒
        var showRay = s.m.core || isPick || (this._hovered && this._hovered.id === s.m.id) || (!this.picked && bright > 0.82);
        s.ray.material.opacity += ((showRay ? (isPick ? 1 : (s.m.core ? 0.75 : 0.5)) * dim : 0) - s.ray.material.opacity) * 0.08;
        s.ray.visible = s.ray.material.opacity > 0.01;
        s.ray.scale.setScalar(unit * r * (s.m.core ? 4.8 : 3.4) * (0.85 + 0.25 * breath));
        s.ray.material.rotation = (i % 5) * 0.7 + (this._reduce ? 0 : time * 0.05);
      }

      // 骨架线：看全景时露出来一点，飞近了收掉
      var gv = this.picked ? 0.018 : clamp((this.cam.dist - 35) / 55, 0.35, 1);
      this.guides.forEach(function (g) {
        g.mat.opacity += (gv * g.base * 1.6 - g.mat.opacity) * 0.1;
      });

      // 关系线：点开的那颗亮起来
      this.links.forEach(function (l) {
        var want = l.on ? clamp(l.base * 4, 0.18, 0.42) : l.base * 0.8;
        l.mat.opacity += (want - l.mat.opacity) * 0.12;
      });

      // 点开的那颗：涟漪 + 三粒绕着转的小光
      this._ringEffect(time);
      if (this._dust) {
        if (!this._reduce) this._dust.mat.uniforms.uTime.value = time;
        // 推近了星云和星尘都收一收：远看是一片星海，近看是点开的那颗星
        var near = clamp((this.cam.dist - 10) / 45, 0.12, 1);
        this._dust.mat.uniforms.uFade.value = 0.35 + 0.65 * near;
        for (var gi = 0; gi < this._dust.glows.length; gi++) this._dust.glows[gi].material.opacity = this._dust.glows[gi].userData.base * near;
      }
      this._theme();
      this._placeLabels();

      this.renderer.render(this.scene, camera);
    },

    // 底色跟着时段走，和 2D 星图同一套颜色（原来是近乎纯黑的底）
    _theme: function () {
      var p = document.documentElement.dataset.p || "night";
      if (p === this._themeP || !this._root) return;
      this._themeP = p;
      var th = p === "night" ? [[16, 9, 26], [34, 15, 44]] : p === "day" ? [[40, 18, 48], [78, 30, 66]] : [[44, 26, 62], [92, 46, 84]];
      this._root.style.background = "linear-gradient(180deg," + rgb(th[0]) + "," + rgb(th[1]) + ")";
    },

    // 星域的名字（“关于你 · 31”）：写在天上那一片的下面，跟着星海转；点名字镜头飞过去
    _placeLabels: function () {
      var box = this._labelBox;
      if (!box || !this._labelAt) return;
      var THREE = this.T, cam = this.camera, w = this._canvas.clientWidth, h = this._canvas.clientHeight;
      var up = this._up || (this._up = new THREE.Vector3());
      up.set(0, 1, 0).applyQuaternion(cam.quaternion);
      var v = this._lv || (this._lv = new THREE.Vector3());
      var alpha = this.picked ? 0.14 : (this._gal ? 0.45 : 0.88);
      for (var i = 0; i < this._labelAt.length; i++) {
        var L = this._labelAt[i];
        v.set(L.x, L.y, L.z).applyMatrix4(this.sky.matrixWorld).addScaledVector(up, -L.below).project(cam);
        var off = v.z > 1 || v.x < -1.1 || v.x > 1.1 || v.y < -1.1 || v.y > 1.1;
        L.el.style.opacity = off ? 0 : String(this._gal === L.gid ? 0.95 : alpha);
        L.el.style.pointerEvents = off || this.picked ? "none" : "auto";
        if (!off) L.el.style.transform = "translate(" + ((v.x * 0.5 + 0.5) * w).toFixed(1) + "px," + ((-v.y * 0.5 + 0.5) * h).toFixed(1) + "px) translate(-50%,-50%)";
      }
    },

    _ringEffect: function (time) {
      if (!this._rings) {
        var THREE = this.T;
        this._rings = [];
        for (var k = 0; k < 2; k++) {
          var sp = new THREE.Sprite(new THREE.SpriteMaterial({
            map: this.mats.ring, color: 0xffffff, transparent: true, opacity: 0,
            depthWrite: false, blending: THREE.AdditiveBlending,
          }));
          this.scene.add(sp);        // 世界坐标：挂在 scene 上，不跟星海自转再转一遍
          this._rings.push(sp);
        }
        this._motes = [];
        for (var j = 0; j < 3; j++) {
          var mt = new THREE.Sprite(new THREE.SpriteMaterial({
            map: this.mats.core, color: 0xffffff, transparent: true, opacity: 0,
            depthWrite: false, blending: THREE.AdditiveBlending,
          }));
          this.scene.add(mt);
          this._motes.push(mt);
        }
      }
      if (!this.picked || !this._pickAnchor) {
        this._rings.forEach(function (r) { r.material.opacity = 0; });
        this._motes.forEach(function (m) { m.material.opacity = 0; });
        return;
      }
      var THREE = this.T;
      this.sky.updateMatrixWorld();
      var p = new THREE.Vector3(this._pickAnchor.x, this._pickAnchor.y, this._pickAnchor.z).applyMatrix4(this.sky.matrixWorld);
      var col = new THREE.Color(rgb(galOf(kindGal(this.picked.kind)).color));
      var unit = this.camera.position.distanceTo(p) * 0.011;
      var self = this;
      this._rings.forEach(function (r, k) {
        var u = self._reduce ? 0.3 : ((time / 3.6 + k / 2) % 1);
        r.position.copy(p);
        r.material.color.copy(col);
        r.material.opacity = 0.11 * (1 - u) * (1 - u);
        r.scale.setScalar(unit * (6.5 + 16 * u));
      });
      this._motes.forEach(function (mt, k) {
        var ang = (self._reduce ? 0 : time * 0.5) + k * TAU / 3;
        var ox = Math.cos(ang) * unit * 6.4, oy = Math.sin(ang) * unit * 2.6;
        mt.position.set(p.x + ox, p.y + oy * 0.7 + unit * 1.2, p.z + oy);
        mt.material.color.copy(col);
        mt.material.opacity = 0.35 + 0.35 * Math.sin(ang);
        mt.scale.setScalar(unit * 1.9);
      });
    },

    _visible: function () {
      var root = this._root;
      return !!(root && root.offsetParent !== null && !document.hidden && this.renderer);
    },

    _teardown: function () {
      if (this._raf) cancelAnimationFrame(this._raf);
      try { this._mo && this._mo.disconnect(); this._ro && this._ro.disconnect(); } catch (e) { /* 已经没了 */ }
      if (this._onResize) window.removeEventListener("resize", this._onResize);
      if (this._onVis) document.removeEventListener("visibilitychange", this._onVis);
      if (this.renderer) { this.renderer.dispose(); }
      this._mounted = false;
    },
  };

  /* ---------------------------------------------------------------- 贴图与背景 */

  function rgb(c) { return "rgb(" + c[0] + "," + c[1] + "," + c[2] + ")"; }
  function mix(a, b) { return [Math.round((a[0] + b[0]) / 2), Math.round((a[1] + b[1]) / 2), Math.round((a[2] + b[2]) / 2)]; }
  function mixW(c, k) { return [Math.round(c[0] + (255 - c[0]) * k), Math.round(c[1] + (255 - c[1]) * k), Math.round(c[2] + (255 - c[2]) * k)]; }
  function rgba(c, a) { return "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + a + ")"; }

  // 一颗星的三层光 + 光芒：照 starmap.js 的 sprite / glowSprite 画（同样的渐变），每种颜色画一次
  function starTextures(THREE, mats, c) {
    var key = c.join(",");
    mats.stars = mats.stars || {};
    if (mats.stars[key]) return mats.stars[key];
    function tex(size, draw) {
      var cv = document.createElement("canvas");
      cv.width = cv.height = size;
      draw(cv.getContext("2d"), size);
      return new THREE.CanvasTexture(cv);
    }
    function radial(stops) {
      return tex(128, function (g, S) {
        var grd = g.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2);
        stops.forEach(function (st) { grd.addColorStop(st[0], st[1]); });
        g.fillStyle = grd; g.fillRect(0, 0, S, S);
      });
    }
    var w = mixW(c, 0.75);
    return (mats.stars[key] = {
      halo: radial([[0, rgba(c, 0.42)], [0.25, rgba(c, 0.16)], [0.6, rgba(c, 0.04)], [1, rgba(c, 0)]]),
      body: radial([[0, "rgba(255,255,255,1)"], [0.12, rgba(mixW(c, 0.55), 0.95)], [0.32, rgba(c, 0.38)], [1, rgba(c, 0)]]),
      core: radial([[0, "rgba(255,255,255,1)"], [0.22, "rgba(255,255,255,0.92)"], [0.45, rgba(mixW(c, 0.6), 0.45)], [1, rgba(c, 0)]]),
      // 四长四短的细光芒：中间亮、两头细到没有（不是实心的十字）
      ray: tex(256, function (g, S) {
        var h = S / 2;
        for (var i = 0; i < 8; i++) {
          var len = i % 2 === 0 ? h : h * 0.55, th = i % 2 === 0 ? 3.2 : 2.2;
          g.save(); g.translate(h, h); g.rotate(i * Math.PI / 4);
          var lg = g.createLinearGradient(0, 0, len, 0);
          lg.addColorStop(0, "rgba(255,255,255,1)"); lg.addColorStop(0.06, rgba(w, 0.9));
          lg.addColorStop(0.4, rgba(c, 0.25)); lg.addColorStop(1, rgba(c, 0));
          g.fillStyle = lg;
          g.beginPath(); g.moveTo(0, -th / 2); g.quadraticCurveTo(len * 0.5, -th * 0.25, len, 0); g.quadraticCurveTo(len * 0.5, th * 0.25, 0, th / 2); g.fill();
          g.restore();
        }
      }),
    });
  }

  // 星云 + 星尘：一次画完（一个点云 + 几张柔光），都挂在 sky 上，跟着星海一起转
  function buildDust(THREE, sky, laid, mats) {
    var objects = [], pos = [], col = [], size = [], alpha = [], phase = [];
    // 固定种子的随机数（mulberry32）：每次打开撒的位置一样。不能用 hash("d"+n)——连着的字符串算出来的值有规律，星尘会排成一道道白线
    var seed = 0x9e3779b9;
    function rnd() {
      seed = (seed + 0x6d2b79f5) | 0;
      var t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    }
    function gauss() { var u = Math.max(1e-6, rnd()), v = rnd(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(TAU * v); }
    function put(x, y, z, c, sz, a) {
      pos.push(x, y, z); col.push(c[0] / 255, c[1] / 255, c[2] / 255);
      size.push(sz); alpha.push(a); phase.push(rnd() * TAU);
    }
    var count = {};
    laid.stars.forEach(function (s) { count[s.gid] = (count[s.gid] || 0) + 1; });
    var glows = [];
    GALAXIES.forEach(function (g) {
      if (!count[g.id]) return;
      var c = g.center, gc = g.color, i;
      if (g.id === "about") {
        for (i = 0; i < 2000; i++) {                      // 顺着三条旋臂撒，越往外越散
          var f = Math.pow(rnd(), 0.85), p = spiralAt(c, i % 3, f, gauss() * (0.7 + 2.2 * f), gauss() * (1.1 - 0.5 * f));
          put(p.x, p.y, p.z, mixW(gc, rnd() * 0.5), 0.7 + rnd() * 1.1, 0.25 + rnd() * 0.5);
        }
        for (i = 0; i < 520; i++) put(c[0] + gauss() * 3.0, c[1] + gauss() * 2.4, c[2] + gauss() * 3.0, mixW(gc, 0.3 + rnd() * 0.5), 0.8 + rnd(), 0.35 + rnd() * 0.45);
        glows.push([c[0], c[1], c[2], g.R * 2.6, gc, 0.34]);
        [0.35, 0.7].forEach(function (f) { for (var a = 0; a < 3; a++) { var q = spiralAt(c, a, f, 0); glows.push([q.x, q.y, q.z, g.R * 1.1, gc, 0.2]); } });
      } else if (g.id === "episode") {
        for (i = 0; i < 2200; i++) {                      // 一道银河：中间密、两边散
          var u = rnd(), q2 = riverAt(c, u);
          put(q2.x + gauss() * 2.2, q2.y + gauss() * 1.6, q2.z + gauss() * 2.6, mixW(gc, rnd() * 0.5), 0.6 + rnd() * 1.1, 0.2 + rnd() * 0.45);
        }
        for (i = 0; i <= 8; i++) { var q3 = riverAt(c, i / 8); glows.push([q3.x, q3.y, q3.z, 19, gc, 0.17]); }
      } else if (g.id === "self") {
        for (i = 0; i < 800; i++) {                       // 一圈光环
          var o = orbitAt(c, rnd() * TAU, 8.8 + gauss() * 1.0, gauss() * 0.6);
          put(o.x, o.y, o.z, mixW(gc, rnd() * 0.5), 0.6 + rnd(), 0.25 + rnd() * 0.45);
        }
        glows.push([c[0], c[1], c[2], g.R * 2.8, gc, 0.3]);
      } else {
        for (i = 0; i < (g.id === "lesson" ? 750 : 520); i++) {   // 一团星簇
          put(c[0] + gauss() * g.R * 0.5, c[1] + gauss() * g.R * 0.42, c[2] + gauss() * g.R * 0.5, mixW(gc, rnd() * 0.5), 0.6 + rnd(), 0.25 + rnd() * 0.5);
        }
        glows.push([c[0], c[1], c[2], g.R * 3.0, gc, 0.3]);
      }
    });
    // 整片星海裹在一团立体的暖白星雾里：中间密、往外淡，有厚度（转起来近的星从远的前面滑过去，看得出纵深）
    for (var k = 0; k < 5200; k++) {
      var rr = Math.min(95, 8 + -Math.log(Math.max(1e-4, rnd())) * 22), aa = rnd() * TAU, yy = rnd() * 2 - 1, ss = Math.sqrt(1 - yy * yy);
      put(Math.cos(aa) * ss * rr * 1.2, yy * rr * 0.5, Math.sin(aa) * ss * rr * 0.95 + 2, [255, 236, 248], 0.5 + rnd() * 0.9, 0.12 + rnd() * 0.3);
    }
    var geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    geo.setAttribute("aColor", new THREE.Float32BufferAttribute(col, 3));
    geo.setAttribute("aSize", new THREE.Float32BufferAttribute(size, 1));
    geo.setAttribute("aAlpha", new THREE.Float32BufferAttribute(alpha, 1));
    geo.setAttribute("aPhase", new THREE.Float32BufferAttribute(phase, 1));
    var mat = new THREE.ShaderMaterial({
      uniforms: { uTime: { value: 0 }, uFade: { value: 1 }, uPR: { value: Math.min(window.devicePixelRatio || 1, 2) } },
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      vertexShader: [
        "attribute vec3 aColor; attribute float aSize; attribute float aAlpha; attribute float aPhase;",
        "uniform float uTime; uniform float uPR; uniform float uFade; varying vec3 vC; varying float vA;",
        "void main(){",
        "  vec4 mv = modelViewMatrix * vec4(position,1.0);",
        "  gl_Position = projectionMatrix * mv;",
        "  gl_PointSize = clamp(aSize * uPR * (300.0 / max(1.0,-mv.z)), 1.0, 6.0);",
        // 飞进一颗星时，贴着镜头的星尘淡掉（不然满屏粉色的大点，看不清点开的那颗）
        "  vC = aColor; vA = aAlpha * uFade * (0.7 + 0.3 * sin(uTime * 0.6 + aPhase)) * smoothstep(3.0, 26.0, -mv.z);",
        "}",
      ].join("\n"),
      fragmentShader: [
        "varying vec3 vC; varying float vA;",
        "void main(){",
        "  float d = length(gl_PointCoord - vec2(0.5));",
        "  float a = pow(smoothstep(0.5, 0.0, d), 2.2);",
        "  gl_FragColor = vec4(vC, a * vA);",
        "}",
      ].join("\n"),
    });
    var pts = new THREE.Points(geo, mat);
    pts.frustumCulled = false;
    sky.add(pts);
    objects.push(pts);
    glows.forEach(function (gw) {
      var sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: mats.glow, color: new THREE.Color(rgb(gw[4])), transparent: true,
        opacity: gw[5], depthWrite: false, blending: THREE.AdditiveBlending }));
      sp.position.set(gw[0], gw[1], gw[2]);
      sp.userData.base = gw[5];
      sp.scale.set(gw[3] * 1.15, gw[3] * 0.82, 1);
      sky.add(sp);
      objects.push(sp);
    });
    return { objects: objects, mat: mat, glows: objects.slice(1) };
  }

  function dist3(a, b) { return Math.sqrt(Math.pow(a.x - b.x, 2) + Math.pow(a.y - b.y, 2) + Math.pow(a.z - b.z, 2)); }

  function makeTextures(THREE) {
    function tex(size, draw) {
      var cv = document.createElement("canvas");
      cv.width = cv.height = size;
      draw(cv.getContext("2d"), size);
      return new THREE.CanvasTexture(cv);
    }
    return {
      halo: tex(128, function (g, S) {
        var grd = g.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2);
        grd.addColorStop(0, "rgba(255,255,255,.95)");
        grd.addColorStop(0.18, "rgba(255,255,255,.55)");
        grd.addColorStop(0.45, "rgba(255,255,255,.16)");
        grd.addColorStop(0.75, "rgba(255,255,255,.04)");
        grd.addColorStop(1, "rgba(255,255,255,0)");
        g.fillStyle = grd; g.fillRect(0, 0, S, S);
      }),
      core: tex(128, function (g, S) {
        var grd = g.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2 * 0.5);
        grd.addColorStop(0, "rgba(255,255,255,1)");
        grd.addColorStop(0.35, "rgba(255,255,255,.75)");
        grd.addColorStop(1, "rgba(255,255,255,0)");
        g.fillStyle = grd; g.fillRect(0, 0, S, S);
      }),
      ray: tex(256, function (g, S) {
        var c = S / 2;
        for (var i = 0; i < 4; i++) {
          var len = i % 2 === 0 ? c : c * 0.55, th = S * 0.075;
          g.save(); g.translate(c, c); g.rotate(i * Math.PI / 4);
          var grd = g.createLinearGradient(0, 0, 0, -len);
          grd.addColorStop(0, "rgba(255,255,255,.85)");
          grd.addColorStop(0.4, "rgba(255,255,255,.2)");
          grd.addColorStop(1, "rgba(255,255,255,0)");
          g.fillStyle = grd;
          g.beginPath(); g.moveTo(-th / 2, 0); g.lineTo(-th * 0.25, -len); g.lineTo(th * 0.25, -len); g.lineTo(th / 2, 0); g.closePath(); g.fill();
          g.restore();
        }
      }),
      ring: tex(128, function (g, S) {
        g.strokeStyle = "rgba(255,255,255,.9)"; g.lineWidth = 3;
        g.beginPath(); g.arc(S / 2, S / 2, S / 2 - 4, 0, TAU); g.stroke();
        g.strokeStyle = "rgba(255,255,255,.25)"; g.lineWidth = 10;
        g.beginPath(); g.arc(S / 2, S / 2, S / 2 - 6, 0, TAU); g.stroke();
      }),
      // 星云的柔光：中间亮、往外慢慢没有（2D 每片星系底下那团光）
      glow: tex(256, function (g, S) {
        var grd = g.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2);
        grd.addColorStop(0, "rgba(255,255,255,1)"); grd.addColorStop(0.5, "rgba(255,255,255,.33)"); grd.addColorStop(1, "rgba(255,255,255,0)");
        g.fillStyle = grd; g.fillRect(0, 0, S, S);
      }),
      nebula: tex(512, function (g, S) {
        for (var i = 0; i < 22; i++) {
          var x = S * (0.18 + hash("nx" + i) * 0.64), y = S * (0.18 + hash("ny" + i) * 0.64);
          var r = S * (0.1 + hash("nr" + i) * 0.26);
          var grd = g.createRadialGradient(x, y, 0, x, y, r);
          grd.addColorStop(0, "rgba(255,255,255,.14)");
          grd.addColorStop(0.55, "rgba(255,255,255,.04)");
          grd.addColorStop(1, "rgba(255,255,255,0)");
          g.fillStyle = grd; g.beginPath(); g.arc(x, y, r, 0, TAU); g.fill();
        }
      }),
    };
  }

  // 远近三层背景星壳 + 挂在镜头上的近景星尘：视差就是纵深
  function buildBackground(THREE, scene, camera, owner) {
    var layers = [];
    function shell(count, r0, r1, size, opacity, tint, parent, spin) {
      var geo = new THREE.BufferGeometry();
      var pos = new Float32Array(count * 3), phase = new Float32Array(count), sz = new Float32Array(count);
      for (var i = 0; i < count; i++) {
        var r = r0 + hash("r" + i + count) * (r1 - r0);
        var th = hash("t" + i + count) * TAU, ph = Math.acos(2 * hash("p" + i + count) - 1);
        pos[i * 3] = r * Math.sin(ph) * Math.cos(th);
        pos[i * 3 + 1] = r * Math.cos(ph) * 0.8;
        pos[i * 3 + 2] = r * Math.sin(ph) * Math.sin(th);
        phase[i] = hash("q" + i + count) * TAU;
        sz[i] = size * (0.6 + hash("s" + i + count) * 0.85);
      }
      geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      geo.setAttribute("aPhase", new THREE.BufferAttribute(phase, 1));
      geo.setAttribute("aSize", new THREE.BufferAttribute(sz, 1));
      var mat = new THREE.ShaderMaterial({
        uniforms: {
          uTime: { value: 0 }, uPR: { value: Math.min(window.devicePixelRatio || 1, 2) },
          uOpacity: { value: opacity }, uColor: { value: new THREE.Color(tint) },
        },
        transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
        vertexShader: [
          "attribute float aPhase; attribute float aSize;",
          "uniform float uTime; uniform float uPR;",
          "varying float vA;",
          "void main(){",
          "  vec4 mv = modelViewMatrix * vec4(position,1.0);",
          "  gl_Position = projectionMatrix * mv;",
          "  gl_PointSize = aSize * uPR * (150.0 / max(1.0,-mv.z));",
          "  vA = 0.62 + 0.38 * (0.5 + 0.5 * sin(uTime * 0.35 + aPhase));",
          "}",
        ].join("\n"),
        fragmentShader: [
          "uniform vec3 uColor; uniform float uOpacity; varying float vA;",
          "void main(){",
          "  float d = length(gl_PointCoord - vec2(0.5));",
          "  float a = pow(smoothstep(0.5, 0.0, d), 2.8);",
          "  gl_FragColor = vec4(uColor, a * vA * uOpacity);",
          "}",
        ].join("\n"),
      });
      var pts = new THREE.Points(geo, mat);
      pts.frustumCulled = false;
      (parent || scene).add(pts);
      layers.push({ pts: pts, mat: mat, spin: spin });
      return pts;
    }
    // 暖白的远星（和 2D 的星尘一个颜色；原来偏冷蓝，配上近黑的底就是“太空”，不是“星海”）
    shell(5200, 190, 380, 1.6, 0.5, 0xffeaf4, null, SPIN * 0.0022);
    shell(1800, 110, 200, 2.2, 0.55, 0xffe6f2, null, SPIN * 0.0038);
    shell(500, 45, 95, 3.2, 0.5, 0xfff0f6, null, SPIN * 0.0054);
    shell(900, 2.4, 16, 0.13, 0.7, 0xfff4f8, camera, SPIN * 0.006);
    owner._layers = layers;

  }

  /* ---------------------------------------------------------------- 提示 */

  // 一行说清怎么操作（12-05 精简：原型上的“◎ 跟随”不单放按钮——点开一颗星就跟着它转，一拖就停，再点它又跟上）
  var HINT = "点星飞进去 · 拖动环视 · 滚轮远近 · 右键转向";
  function wireHint() {
    var legend = document.querySelector(".mem-sky .sky-legend");
    if (legend) legend.textContent = HINT;
  }

  // 背景层每帧要转：接进星海自己的循环里（首帧起生效）
  var origFrame = Sky._frame;
  Sky._frame = function (t) {
    origFrame.call(this, t);
    if (this._layers) {
      var reduce = this._reduce, el = t / 1000, prev = this._layerT || el, dtL = Math.min(0.1, el - prev);
      this._layerT = el;
      this._layers.forEach(function (L) {
        if (!reduce) L.mat.uniforms.uTime.value = el;
        if (!reduce) L.pts.rotation.y += dtL * L.spin;
      });
    }
  };

  window.SkyWebgl = Sky;

  // 有 WebGL 就由星海接管（three 等第一次打开记忆页再加载）；没有就还是 2D 那张
  Sky._reduce = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var supported = false;
  try { supported = hasWebGL(); } catch (e) { supported = false; }
  if (supported) {
    window.__memSky2d = window.MemSky;      // 留一手：星海挂了还能换回去
    window.MemSky = Sky;
    document.documentElement.setAttribute("data-sky", "webgl");
    wireHint();
  }

  // 调试钩子（和 2D 版同一个名字，自动化量“星是不是在正中”时用）
  Sky.__debug = function () {
    var self = this;
    return {
      screenOf: function (id) {
        var rec = self.index[id];
        if (!rec) return null;
        self.sky.updateMatrixWorld();
        var v = new self.T.Vector3(rec.pos.x, rec.pos.y, rec.pos.z).applyMatrix4(self.sky.matrixWorld).project(self.camera);
        var box = self._root.getBoundingClientRect();
        return { x: (v.x * 0.5 + 0.5) * box.width, y: (-v.y * 0.5 + 0.5) * box.height, z: v.z,
          w: box.width, h: box.height };
      },
      state: function () {
        return { picked: self.picked && self.picked.id, follow: self.follow,
          dist: self.cam.dist, fov: self.cam.fov, yaw: self.cam.yaw, stars: self.stars.length,
          links: self.links.length };
      },
    };
  };

  // 测试与自动化用的纯函数（不碰 DOM）
  Sky.__pure = {
    homeState: homeState, cameraPlan: cameraPlan, stepState: stepState, camPosition: camPosition, turnInPlace: turnInPlace,
    layout: layout, relate: relate, kindGal: kindGal, galaxies: GALAXIES, spiralAt: spiralAt, riverAt: riverAt, orbitAt: orbitAt, SPIN: SPIN, HOME: HOME,
    SKY_TURN: SKY_TURN, ORBIT_TURN: ORBIT_TURN, RATE: RATE,
  };
})();
