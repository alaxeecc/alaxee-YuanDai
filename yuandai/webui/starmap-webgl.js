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
  var HOME_DIST = 84;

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
  var GALAXIES = [
    { id: "about", name: "关于你", color: [242, 141, 184], center: [-36, 3, 8] },
    { id: "self", name: "她自己", color: [201, 167, 245], center: [40, 1, -22] },
    { id: "lesson", name: "她学到的", color: [150, 228, 212], center: [27, 21, 6] },
    { id: "knowledge", name: "她在网上学会的", color: [170, 206, 255], center: [0, -21, -8] },
    { id: "episode", name: "聊过的事", color: [255, 206, 168], center: [1, -2, 20] },
  ];
  function kindGal(k) { return KIND_GAL[k] || "about"; }
  function galOf(gid) { return GALAXIES.filter(function (g) { return g.id === gid; })[0] || GALAXIES[0]; }

  // 关于你：三条对数螺旋臂；越靠核心越新
  function layoutSpiral(list, c) {
    var ARM = { fact: 0, preference: 1, plan: 0, event: 2, other: 1 };
    var counts = [0, 0, 0], totals = [0, 0, 0], arms = [[], [], []], out = [];
    list.forEach(function (m) { totals[ARM[m.kind] == null ? 2 : ARM[m.kind]]++; });
    list.forEach(function (m) {
      var a = ARM[m.kind] == null ? 2 : ARM[m.kind];
      var k = counts[a]++, n = Math.max(1, totals[a]);
      var f = n <= 1 ? 0.62 : (k + 0.62) / (n + 0.12);
      var r = 2.4 + 21.0 * Math.pow(f, 0.9);
      var th = a * TAU / 3 + f * 2.45 + (hash(m.id + "#a") - 0.5) * 0.04;
      var w = (hash(m.id + "#b") - 0.5) * 1.2;
      arms[a].push(m.id);
      out.push({
        x: c[0] + Math.cos(th) * r + Math.cos(th + Math.PI / 2) * w,
        y: c[1] + Math.sin(th) * r * 0.86 + Math.sin(th + Math.PI / 2) * w * 0.86,
        z: c[2] + (hash(m.id + "#c") - 0.5) * 2.0,
      });
    });
    return { pos: out, spines: arms.filter(function (a) { return a.length >= 2; }), closed: false, base: 0.085 };
  }

  // 她自己：一圈倾斜的轨道环——一半在前一半在后，倾斜本身就是纵深
  function layoutOrbit(list, c) {
    var R = 8.8, tilt = 1.12, n = Math.max(1, list.length), out = [];
    list.forEach(function (m, i) {
      var ang = -Math.PI * 0.52 + (i / n) * TAU * 0.96;
      var ex = Math.cos(ang) * R, ez = Math.sin(ang) * R;
      out.push({
        x: c[0] + ex,
        y: c[1] + ez * Math.sin(tilt) * 0.9 + (hash(m.id + "#a") - 0.5) * 0.5,
        z: c[2] + ez * Math.cos(tilt),
      });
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
    var place = function (m, i, arr, R, zBase) {
      var ang = -Math.PI / 2 + (i / Math.max(1, arr.length)) * TAU + (R > 6 ? 0.20 : 0);
      put(m, Math.cos(ang) * R * 1.06 + (hash(m.id + "#a") - 0.5) * 0.8,
              Math.sin(ang) * R * 0.92 + (hash(m.id + "#b") - 0.5) * 0.8,
              zBase + (hash(m.id + "#c") - 0.5) * 2.6);
    };
    ring1.forEach(function (m, i) { place(m, i, ring1, 4.6, -0.7); });
    ring2.forEach(function (m, i) { place(m, i, ring2, 8.2, 1.5); });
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
    var at = function (u) {
      return {
        x: c[0] + (u - 0.5) * 46,
        y: c[1] + Math.sin(u * Math.PI * 1.55) * 7.0 + u * 4.2,
        z: c[2] + Math.cos(u * Math.PI * 1.15) * 7.2,
      };
    };
    list.forEach(function (m, i) {
      var u = n <= 1 ? 0.5 : i / (n - 1);
      var p = at(0.07 + u * 0.86);
      out.push({
        x: p.x + (hash(m.id + "#a") - 0.5) * 3.0,
        y: p.y + (hash(m.id + "#b") - 0.5) * 2.2,
        z: p.z + (hash(m.id + "#c") - 0.5) * 3.0,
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

  function homeState() { return { tx: 0, ty: -1, tz: 2, dist: HOME_DIST, yaw: 0.04, pitch: 0.11, fov: 58 }; }

  // 点开一颗星：镜头只做一件事——顺着它现在的方向推过去，停在它身上，它落在正中。
  // 朝向一点不动（yaw 就是现在的 yaw）：只平移 + 推近，星在屏幕上只会一路往中间走。
  // （12-05 修：原来 yaw 取“星 → 原来看的那一点”的方向，星在那一点前面时镜头会绕到星海背面，最多转 179°）
  function cameraPlan(cam, star, kind) {
    var yaw = cam.yaw;
    var pitch = clamp(cam.pitch, -0.35, 0.5);
    // 视场只在回全景时归位：点星途中不收，收了会让偏在一边的星先被放大出去（就是“往回跳一下”）
    var dist = kind === "out" ? HOME_DIST : 9.5;
    var fov = kind === "out" ? 58 : cam.fov;
    return {
      tx: kind === "out" ? 0 : star.x,
      ty: kind === "out" ? -1 : star.y,
      tz: kind === "out" ? 2 : star.z,
      dist: dist, yaw: kind === "out" ? 0.04 : yaw, pitch: kind === "out" ? 0.11 : pitch, fov: fov,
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
      var gals = root && root.querySelector(".sky-gals");
      if (gals) gals.parentNode.removeChild(gals);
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
      this.goal = cameraPlan(this.cam, { x: 0, y: -1, z: 2 }, "out");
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
      var card = document.getElementById("sky-card"), x = document.getElementById("sky-card-x");
      if (this.picked && card && !card.hidden && x) x.click();          // 卡片开着先收（app.js 那边的状态跟着对）
      else if (this.picked) this.unpick();
      this._pickAnchor = c;                                            // 跟着星海转，这一片一直在正中
      var plan = cameraPlan(this.cam, this._world(c), "in");
      plan.dist = clamp(far * 2.6 + 10, 18, 90);
      this.goal = plan;
      this._gal = gid;
      this._legend();
      if (this._opts.onMode) this._opts.onMode({ picked: false, follow: false, away: true });   // “← 回到星海”也要出来
    },

    // 下面那一排：五片星域，各有几颗（豆包原型里的样子）。点一片飞过去
    _legend: function () {
      var root = this._root, self = this;
      if (!root) return;
      var box = root.querySelector(".sky-gals");
      if (!box) {
        box = document.createElement("div");
        box.className = "sky-gals";
        box.addEventListener("click", function (e) {
          var b = e.target.closest && e.target.closest("button[data-gal]");
          if (b) self.flyToGalaxy(b.getAttribute("data-gal"));
        });
        root.appendChild(box);
      }
      var count = {};
      this.stars.forEach(function (s) { count[s.gid] = (count[s.gid] || 0) + 1; });
      box.innerHTML = "";
      GALAXIES.forEach(function (g) {
        if (!count[g.id]) return;
        var b = document.createElement("button");
        b.type = "button";
        b.setAttribute("data-gal", g.id);
        b.className = self._gal === g.id ? "on" : "";
        b.title = "飞到“" + g.name + "”这一片";
        var dot = document.createElement("i");
        dot.style.background = rgb(g.color);
        dot.style.boxShadow = "0 0 8px " + rgb(g.color);
        var name = document.createElement("span");
        name.textContent = g.name;
        var n = document.createElement("b");
        n.textContent = String(count[g.id]);
        b.appendChild(dot); b.appendChild(name); b.appendChild(n);
        box.appendChild(b);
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
        rec.halo = new THREE.Sprite(new THREE.SpriteMaterial({
          map: self.mats.halo, color: new THREE.Color(rgb(g.color)), transparent: true,
          opacity: 0.5, depthWrite: false, blending: THREE.AdditiveBlending,
        }));
        rec.core = new THREE.Sprite(new THREE.SpriteMaterial({
          map: self.mats.core, color: 0xffffff, transparent: true,
          opacity: 0.9, depthWrite: false, blending: THREE.AdditiveBlending,
        }));
        rec.ray = new THREE.Sprite(new THREE.SpriteMaterial({
          map: self.mats.ray, color: new THREE.Color(rgb(g.color)), transparent: true,
          opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending,
        }));
        [rec.halo, rec.core, rec.ray].forEach(function (sp) {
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

      // 骨架线：星域的轮廓，弯的（这是装饰，不是两颗星之间的关系）
      laid.spines.forEach(function (sp) {
        var pts = sp.pts.map(function (p) { return new THREE.Vector3(p.x, p.y, p.z); });
        var curve = new THREE.CatmullRomCurve3(pts, sp.closed, "catmullrom", sp.closed ? 0.45 : 0.28);
        var geo = new THREE.BufferGeometry().setFromPoints(curve.getPoints(Math.max(30, pts.length * 8)));
        var mat = new THREE.LineBasicMaterial({
          color: new THREE.Color(rgb(galOf(sp.gid).color)), transparent: true,
          opacity: sp.base, depthWrite: false, blending: THREE.AdditiveBlending,
        });
        var line = new THREE.Line(geo, mat);
        line.frustumCulled = false;
        self.sky.add(line);
        self.guides.push({ line: line, mat: mat, base: sp.base });
      });
      this._legend();
    },

    // 12-05 修：原来星的材质、关系线的几何体都没释放，每改一条记忆显存就漏一批
    _clearSky: function () {
      var sky = this.sky;
      this.stars.forEach(function (r) { [r.halo, r.core, r.ray].forEach(function (o) { sky.remove(o); o.material.dispose(); }); });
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
      // 双击回全景：卡片开着就一起收（走卡片的关闭按钮，app.js 那边的状态跟着对）
      canvas.addEventListener("dblclick", function () {
        var card = document.getElementById("sky-card"), x = document.getElementById("sky-card-x");
        if (card && !card.hidden && x) x.click(); else self.unpick();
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
      if (!this._reduce) sky.rotation.y += dt * TAU / SKY_TURN;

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
        var unit = dc * 0.020;
        s.halo.scale.setScalar(unit * (2.8 + 0.7 * breath) * s.sizeK * (isPick ? 3.0 : 1));
        s.halo.material.opacity = clamp((0.55 + 0.35 * breath) * dim * fresh * 1.7, 0, 1.5);
        s.core.scale.setScalar(unit * (0.46 + 0.08 * breath) * s.sizeK * (isPick ? 1.9 : 1));
        s.core.material.opacity = clamp(0.95 * (0.65 + 0.35 * dim), 0, 1.3);
        // 12-05 修：原来写的是 s.core——那是星芯的贴图对象，永远为真，于是每颗星都长了十字光芒
        var showRay = s.m.core || isPick || (this._hovered && this._hovered.id === s.m.id);
        s.ray.material.opacity += ((showRay ? (isPick ? 1 : (s.m.core ? 0.55 : 0.3)) : 0) - s.ray.material.opacity) * 0.08;
        s.ray.visible = s.ray.material.opacity > 0.01;
        s.ray.scale.setScalar(unit * (s.m.core ? 3.0 : 2.1) * (isPick ? 1.3 : 1));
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

      this.renderer.render(this.scene, camera);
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
    shell(7000, 190, 380, 1.7, 0.62, 0xd8e6ff, null, 0.0022);
    shell(2400, 110, 200, 2.4, 0.7, 0xc6daff, null, 0.0038);
    shell(700, 45, 95, 3.6, 0.62, 0xb5cdff, null, 0.0054);
    shell(1200, 2.4, 16, 0.13, 0.85, 0xecf3ff, camera, 0.006);
    owner._layers = layers;

    // 星云：只做很淡的底
    for (var i = 0; i < 7; i++) {
      var sp = new THREE.Sprite(new THREE.SpriteMaterial({
        map: owner.mats.nebula,
        color: [0x2c4c8c, 0x5a3478, 0x1f6b74, 0x7a4055, 0x2b4f83][i % 5],
        transparent: true, opacity: 0.09, depthWrite: false, blending: THREE.AdditiveBlending,
      }));
      var th = hash("nb" + i) * TAU, r = 170 + hash("nbr" + i) * 220;
      sp.position.set(Math.cos(th) * r, (hash("nby" + i) - 0.5) * 120, Math.sin(th) * r * 0.7);
      var s = 170 + hash("nbs" + i) * 160;
      sp.scale.set(s, s * 0.72, 1);
      sp.material.rotation = hash("nbrt" + i) * TAU;
      scene.add(sp);
    }
  }

  /* ---------------------------------------------------------------- 提示 */

  // 照豆包原型的说法：一行说清怎么操作
  var HINT = "点击星辰 · 飞进去　｜　拖动环视　滚轮远近　右键拖动转向";
  function wireHint() {
    var legend = document.querySelector(".mem-sky .sky-legend");
    if (legend) legend.textContent = HINT;
    var follow = document.getElementById("sky-follow");
    if (follow) follow.textContent = "◎ 跟随";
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
    layout: layout, relate: relate, kindGal: kindGal, galaxies: GALAXIES,
    SKY_TURN: SKY_TURN, ORBIT_TURN: ORBIT_TURN, RATE: RATE,
  };
})();
