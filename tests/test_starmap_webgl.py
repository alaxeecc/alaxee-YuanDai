"""记忆星海（starmap-webgl.js，12-05）：真三维那一套。

主人要的是：一记忆一颗星，关联的两颗星之间是直线；点一颗星，镜头朝它推过去、停在它身上、它落在屏幕正中；
星海慢慢转（33 分钟一圈），绕点开的那颗 10 分钟一圈。
12-05（#284 之后）主人定了：星海就是记忆星图，不再有开关；没有 WebGL 的电脑才退回 2D（starmap.js）。

这里守住四件事：
  1. 退得回 2D 星图：three 是随包发的（不走网上 CDN），第一次打开记忆页才加载；没有 WebGL 时不接管 MemSky；
  2. 接口和 MemSky 一致（app.js 一个字不动）；
  3. 布局稳定、五片星域都在、位置不是 NaN；
  4. 点星之后星真的到正中，而且只往中间走、不往回跳（拿 three 的透视相机逐帧量）。
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "yuandai" / "webui"
HTML = (WEB / "index.html").read_text(encoding="utf-8")
JS = (WEB / "starmap-webgl.js").read_text(encoding="utf-8")
FLAT = (WEB / "starmap.js").read_text(encoding="utf-8")
CSS = (WEB / "style.css").read_text(encoding="utf-8")
THREE = WEB / "vendor" / "three.min.js"


def test_three_ships_with_the_app_not_from_a_cdn():
    assert THREE.is_file(), "three 要随安装包一起发（没网也要能看）"
    assert THREE.stat().st_size > 400_000
    assert "unpkg" not in JS and "cdn" not in JS.lower() and "//cdn" not in JS
    # 不在页面一打开就加载 600 KB 的 three：第一次打开记忆页、星海 mount 时才去取（还是本地这份）
    assert '<script src="/static/vendor/three.min.js"' not in HTML
    assert 'THREE_SRC = "/static/vendor/three.min.js"' in JS and "function loadThree(" in JS
    # index.html 的顺序：先 2D 星图，再星海，最后 app.js
    assert HTML.index("/static/starmap.js") < HTML.index("/static/starmap-webgl.js")
    assert HTML.index("/static/starmap-webgl.js") < HTML.index("/static/app.js")


def test_star_sea_is_the_star_map_and_2d_is_only_the_fallback():
    assert 'id="sky-switch"' not in HTML and "sky-switch" not in JS and "sky-switch" not in CSS   # 不再有开关
    assert "yuandai.sky.webgl" not in JS and "flagOn" not in JS
    take = JS[JS.index("Sky._reduce = !!"):]
    take = take[:take.index("\n  }")]
    assert "supported = hasWebGL()" in take and "window.MemSky = Sky" in take
    assert "window.__memSky2d" in JS                       # 星海挂了还能换回 2D
    assert 'setAttribute("data-sky", "webgl")' in JS
    assert FLAT.count("window.MemSky") >= 1                # 2D 那张照旧在
    # three 加载失败：退回 2D，不是一片黑
    m = JS[JS.index("    mount: function"):]
    m = m[:m.index("\n    },")]
    assert "loadThree(" in m and "_fallback(" in m


def test_prototype_controls_back_button_galaxy_list_and_hint():
    """豆包原型（记忆星海 v3）上有的，按合不合理留下的：← 回到星海、五片星域各几颗、一行操作提示。
    “◎ 跟随”不单放按钮（点开就跟着转，一拖就停，再点它又跟上）；卡片上的 × 和“← 回到星海”是同一件事，只留一个。"""
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert 'id="sky-back"' in HTML and "← 回到星海" in HTML
    assert '$("#sky-back").addEventListener("click"' in app and "MemSky.unpick()" in app
    assert '$("#sky-back").hidden = !(picked || away)' in app
    assert "右键转向" in JS and "右键转向" in HTML
    assert 'id="sky-follow"' not in HTML and 'id="sky-card-x"' not in HTML and "sky-card-x" not in JS
    assert 'getElementById("sky-back")' in JS                 # 双击、点星域时收卡片都走同一个按钮
    assert "flyToGalaxy: function" in JS and 'className = "sky-labels"' in JS   # 星域名字写在天上，点名字飞过去
    assert ".mem-sky .sky-labels button" in CSS and "sky-gals" not in JS
    # 右键：只转向，不弹浏览器菜单，也不当成点星
    assert 'addEventListener("contextmenu"' in JS
    assert "moved >= 7 || turning) return;" in JS
    # 换回 2D 时 window / document 上的监听一起摘掉
    td = JS[JS.index("_teardown: function"):]
    td = td[:td.index("\n    },")]
    assert 'removeEventListener("resize"' in td and 'removeEventListener("visibilitychange"' in td


def test_api_matches_what_app_js_calls():
    for name in ("mount:", "set:", "select:", "step:", "setFollow:", "unpick:", "tick:", "follow:"):
        assert name in JS, name
    # app.js 用的就是这几个名字，一个字都没改
    assert "MemSky.mount(skyRoot" in (WEB / "app.js").read_text(encoding="utf-8")
    assert "MemSky.set(active" in (WEB / "app.js").read_text(encoding="utf-8")


def test_camera_card_no_longer_pushes_the_star_off_centre():
    css = CSS[CSS.index('html[data-sky="webgl"]'):]
    assert "max-height: 34%" in css                        # 卡片让到下面，不占正中
    assert "translateX" not in css.split("sky-card")[1].split("}")[0]


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_stars_land_in_the_middle_and_the_sky_turns_slowly():
    script = r"""
global.window = global;
global.document = { documentElement: { setAttribute() {}, dataset: {} }, getElementById: () => null,
  addEventListener() {}, createElement: () => ({ getContext: () => null }) };
global.localStorage = { getItem: () => "0", setItem() {} };
global.THREE = require(THREE_PATH);
require(JS_PATH);
const P = window.SkyWebgl.__pure;
const now = Date.now() / 1000, mems = [];
const kinds = ["fact", "preference", "plan", "event", "self", "lesson", "knowledge", "episode", "other"];
for (let i = 0; i < 120; i++) mems.push({ id: "m" + i, kind: kinds[i % 9],
  content: "主人喜欢" + (i % 7) + "号雨天，和" + (i % 5) + "号星星", created_at: now - i * 86400 * 2,
  core: i === 0 });
const laid = P.layout(mems);
const laid2 = P.layout(mems);
const finite = laid.stars.every((s) => isFinite(s.pos.x) && isFinite(s.pos.y) && isFinite(s.pos.z));
const gids = [...new Set(laid.stars.map((s) => s.gid))].sort();
const stable = JSON.stringify(laid.stars.map((s) => [s.id, s.pos])) === JSON.stringify(laid2.stars.map((s) => [s.id, s.pos]));
const byId = Object.fromEntries(laid.stars.map((s) => [s.id, s]));
const straight = laid.links.every((l) => l.straight === true) && laid.links.length > 8;
/* 关系线：端点就是那两颗星的位置（两点之间一条直线，中间不弯） */
const lenOk = laid.links.every((l) => Math.hypot(byId[l.a].pos.x - byId[l.b].pos.x, byId[l.a].pos.y - byId[l.b].pos.y) > 0);

/* 点开最远的一颗：镜头只朝它推，最后它落在正中 */
const far = laid.stars.filter((s) => s.gid === "knowledge").sort((a, b) =>
  Math.hypot(b.pos.x, b.pos.y) - Math.hypot(a.pos.x, a.pos.y))[0];
const cam = P.homeState(); cam.dist = 84;
const goal = P.cameraPlan(cam, far.pos, "in");
const pcam = new THREE.PerspectiveCamera(58, 1200 / 760, 0.4, 1200);
const probe = new THREE.Vector3();
function offset() {
  const cp = P.camPosition(cam);
  pcam.fov = cam.fov; pcam.updateProjectionMatrix();
  pcam.position.set(cp.x, cp.y, cp.z);
  pcam.lookAt(cam.tx, cam.ty, cam.tz);
  pcam.updateMatrixWorld();
  probe.set(far.pos.x, far.pos.y, far.pos.z).project(pcam);
  return Math.hypot(probe.x, probe.y) * 600;      // 换成像素（半屏 600）
}
let prev = offset(), back = 0, frames = 0;
for (let i = 0; i < 400; i++) {
  P.stepState(cam, goal, 1 / 60);
  const d = offset();
  if (d - prev > 0.4) back = Math.max(back, d - prev);
  prev = d; frames++;
}
console.log(JSON.stringify({
  stars: laid.stars.length, gids, finite, stable, straight, lenOk, links: laid.links.length,
  offset: +prev.toFixed(2), back: +back.toFixed(2),
  targetIsStar: Math.hypot(goal.tx - far.pos.x, goal.ty - far.pos.y, goal.tz - far.pos.z) < 1e-9,
  dist: goal.dist, skyTurn: P.SKY_TURN, orbitTurn: P.ORBIT_TURN,
}));
"""
    script = script.replace("THREE_PATH", json.dumps(str(THREE))).replace("JS_PATH", json.dumps(str(WEB / "starmap-webgl.js")))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-2000:]
    r = json.loads(out.stdout)
    assert r["stars"] == 120 and r["finite"] and r["stable"]
    assert r["gids"] == ["about", "episode", "knowledge", "lesson", "self"]      # 五片星域都在
    assert r["straight"] and r["lenOk"] and r["links"] > 8                       # 关系是直线
    assert r["targetIsStar"], "点星之后镜头的目标必须就是这颗星（不许横向让位）"
    assert r["dist"] == 9.5
    assert r["offset"] < 1.5, r          # 落在正中
    assert r["back"] < 0.5, r            # 只往中间走，不往回跳
    assert r["skyTurn"] == 1980 and r["orbitTurn"] == 600                        # 33 分钟 / 10 分钟一圈


# ---------------------------------------------------------------- 12-05 复查（ARENA）补上的几条：每条都是真出过的错

def test_fallback_to_2d_is_not_a_black_sky():
    """星海起不来 / 显卡把上下文收走：换回 2D 时要把 data-sky 摘掉（否则 CSS 把 2D 画布藏着，整片黑），
    并把手上的记忆交给 2D 那张。"""
    fb = JS[JS.index("_fallback: function"):]
    fb = fb[:fb.index("\n    },")]
    assert 'removeAttribute("data-sky")' in fb
    assert "window.MemSky.set(list" in fb
    assert "webglcontextlost" in JS


def test_only_core_or_picked_stars_get_rays():
    # s.core 是星芯那个贴图对象（永远为真）：写成它，每颗星都长十字光芒
    assert "var showRay = s.core ||" not in JS
    assert "var showRay = s.m.core ||" in JS


def test_rebuild_frees_gpu_memory_and_star_keeps_latest_memory():
    clear = JS[JS.index("_clearSky: function"):]
    clear = clear[:clear.index("\n    },")]
    assert clear.count("dispose()") >= 4                      # 星的材质、关系线、骨架线的几何体和材质
    assert "SphereGeometry" not in JS                         # 不再给每颗星挂一个看不见的球
    s = JS[JS.index("    set: function"):]
    s = s[:s.index("\n    },")]
    assert "updated_at" in s and "r.m = m" in s               # 改过的记忆：星上挂的是新的那份


def test_reduced_motion_freezes_everything_that_moves():
    assert "this._reduce ? 0.6 :" in JS                       # 呼吸
    assert "if (!reduce) L.mat.uniforms.uTime.value" in JS    # 背景星闪
    assert "if (!this._reduce) sky.rotation.y" in JS          # 自转
    assert "&& !this._reduce) this.goal.yaw" in JS            # 跟随绕转


def test_arrow_keys_walk_the_same_region_by_time_like_the_2d_map():
    st = JS[JS.index("    step: function"):]
    st = st[:st.index("\n    },")]
    assert "s.gid === rec.gid" in st and "created_at" in st
    assert "_siblings" not in st


def test_top_bar_leaves_room_for_the_panel_close_button():
    # 星图展开时面板的关闭按钮（right: 62px）落在“收起”左边：那里要空出 40px
    css = CSS[CSS.index(".mem-sky .sky-close { margin-left"):]
    assert "margin-left: 40px" in css.split("}")[0]


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_right_drag_turns_the_head_without_moving_the_camera():
    script = r"""
global.window = global;
global.document = { documentElement: { setAttribute() {}, dataset: {} }, getElementById: () => null,
  addEventListener() {}, createElement: () => ({ getContext: () => null }), querySelector: () => null };
global.localStorage = { getItem: () => "0", setItem() {} };
require(JS_PATH);
const P = window.SkyWebgl.__pure;
const c = P.homeState(); c.dist = 30; c.tx = 3; c.ty = -2; c.tz = 5;
const p0 = P.camPosition(c), t = P.turnInPlace(c, 120, -40), p1 = P.camPosition(t);
const t2 = P.turnInPlace(c, 0, 99999);
console.log(JSON.stringify({ moved: Math.hypot(p1.x - p0.x, p1.y - p0.y, p1.z - p0.z), yaw: t.yaw - c.yaw,
  lookMoved: Math.hypot(t.tx - c.tx, t.ty - c.ty, t.tz - c.tz), pitchMax: t2.pitch }));
"""
    script = script.replace("JS_PATH", json.dumps(str(WEB / "starmap-webgl.js")))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-2000:]
    r = json.loads(out.stdout)
    assert r["moved"] < 1e-9, r          # 镜头站在原地
    assert r["yaw"] < 0 and r["lookMoved"] > 1, r   # 往右拖：头往右转，看的那一点跟着挪
    assert r["pitchMax"] <= 0.95, r      # 抬头低头有边，不会翻过去


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_clicking_any_star_on_screen_never_swings_the_camera():
    """每片星域里屏幕上看得见的每一颗都点一遍：镜头朝向不许变（原来最多转 179°，绕到星海背面），
    星在屏幕上只往中间走、不往外跳，最后停在正中。"""
    script = r"""
global.window = global;
global.document = { documentElement: { setAttribute() {}, removeAttribute() {}, dataset: {} }, getElementById: () => null,
  addEventListener() {}, createElement: () => ({ getContext: () => null }), querySelector: () => null };
global.localStorage = { getItem: () => "0", setItem() {} };
global.THREE = require(THREE_PATH);
require(JS_PATH);
const P = window.SkyWebgl.__pure;
const now = Date.now() / 1000, mems = [];
const kinds = ["fact", "preference", "plan", "event", "self", "lesson", "knowledge", "episode", "other"];
for (let i = 0; i < 160; i++) mems.push({ id: "m" + i, kind: kinds[i % 9], content: "主人说过" + (i % 7) + "号的事" + (i % 5),
  created_at: now - i * 86400, core: i % 37 === 0 });
const laid = P.layout(mems);
const pcam = new THREE.PerspectiveCamera(58, 1200 / 760, 0.4, 1200), v = new THREE.Vector3();
function proj(cam, p) { const cp = P.camPosition(cam); pcam.fov = cam.fov; pcam.updateProjectionMatrix();
  pcam.position.set(cp.x, cp.y, cp.z); pcam.lookAt(cam.tx, cam.ty, cam.tz); pcam.updateMatrixWorld();
  v.set(p.x, p.y, p.z).project(pcam); return { x: v.x * 600, y: v.y * 380, z: v.z }; }
let turn = 0, back = 0, end = 0, n = 0;
const gids = new Set();
for (const s of laid.stars) {
  const cam = P.homeState(), p0 = proj(cam, s.pos);
  if (Math.abs(p0.x) > 600 || Math.abs(p0.y) > 380 || p0.z > 1) continue;
  n++; gids.add(s.gid);
  const goal = P.cameraPlan(cam, s.pos, "in"), yaw0 = cam.yaw;
  let prev = Math.hypot(p0.x, p0.y);
  for (let i = 0; i < 360; i++) {
    P.stepState(cam, goal, 1 / 60);
    const q = proj(cam, s.pos), d = q.z > 1 ? 1e9 : Math.hypot(q.x, q.y);
    back = Math.max(back, d - prev); prev = d;
    turn = Math.max(turn, Math.abs(cam.yaw - yaw0));
  }
  end = Math.max(end, prev);
}
console.log(JSON.stringify({ n, gids: [...gids].sort(), turn, back, end }));
"""
    script = script.replace("THREE_PATH", json.dumps(str(THREE))).replace("JS_PATH", json.dumps(str(WEB / "starmap-webgl.js")))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-2000:]
    r = json.loads(out.stdout)
    assert r["gids"] == ["about", "episode", "knowledge", "lesson", "self"] and r["n"] > 100, r
    assert r["turn"] < 1e-6, r          # 朝向一点不动
    assert r["back"] < 0.5, r           # 只往中间走
    assert r["end"] < 1.0, r            # 停在正中


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_sea_looks_like_the_2d_map_and_turns_counter_clockwise():
    """12-05 他：3D 星星的观感不如 2D 好看、没有星海的感觉、转的方向怪要逆时针——但星海还是 3D，不是改成 2D。
    底色是 2D 那套紫色渐变；星是带颜色的光晕+光+白芯；每片底下一团同色星云、顺着形状撒星尘；名字写在天上；
    五片散在立体空间里（高低远近都错开，不铺成一张平图）；从上往下看逆时针转，旋臂顺着逆时针往后拖。"""
    assert "[[16, 9, 26], [34, 15, 44]]" in JS and "linear-gradient(180deg" in JS
    assert "function starTextures" in JS and "rec.body" in JS
    assert "function buildDust" in JS and "mulberry32" in JS
    assert "_placeLabels: function" in JS and 'b.textContent = g.name + " · " + list.length' in JS
    assert "0xd8e6ff" not in JS                       # 不要原来偏冷蓝的远星
    assert "sky.rotation.y += SPIN * dt" in JS
    script = r"""
global.window = global;
global.document = { documentElement: { setAttribute() {}, dataset: {} }, getElementById: () => null,
  addEventListener() {}, createElement: () => ({ getContext: () => null }), querySelector: () => null };
global.localStorage = { getItem: () => "0", setItem() {} };
require(JS_PATH);
var P = window.SkyWebgl.__pure, c = [0, 0, 0];
var a = P.spiralAt(c, 0, 0.2, 0), b = P.spiralAt(c, 0, 0.8, 0);
// 从上往下看（x 向右，-z 向上）的角度：越往外越小 = 往顺时针那边拖 = 逆时针转时的拖尾
var ang = function (p) { return Math.atan2(-p.z, p.x); };
var d = ang(b) - ang(a); while (d > Math.PI) d -= 2 * Math.PI; while (d < -Math.PI) d += 2 * Math.PI;
var span = function (k) { var v = P.galaxies.map(function (g) { return g.center[k]; }); return Math.max.apply(null, v) - Math.min.apply(null, v); };
var q = P.spiralAt(c, 0, 1, 0), q0 = P.spiralAt(c, 0, 0.5, 0);
console.log(JSON.stringify({ spin: P.SPIN, trail: d, ySpan: span(1), zSpan: span(2), pitch: P.HOME.pitch,
  discDepth: Math.abs(q.z - q0.z) + Math.abs(P.spiralAt(c, 1, 1, 0).z - q.z) }));
"""
    script = script.replace("JS_PATH", json.dumps(str(WEB / "starmap-webgl.js")))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-2000:]
    pure = json.loads(out.stdout)
    assert pure["spin"] == 1                          # three 里 rotation.y 增大 = 从上往下看逆时针
    assert pure["trail"] < 0
    assert pure["ySpan"] > 30 and pure["zSpan"] > 20   # 高低、远近都错开：是立体的一片，不是平铺的一张图
    assert pure["pitch"] < 0.3                        # 镜头只微微从上看，不是从头顶往下看地图
    assert pure["discDepth"] > 5                      # 旋涡盘是斜着的，有前后
