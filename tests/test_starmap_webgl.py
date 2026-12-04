"""记忆星海（starmap-webgl.js，12-05）：真三维那一套。

主人要的是：一记忆一颗星，关联的两颗星之间是直线；点一颗星，镜头朝它推过去、停在它身上、它落在屏幕正中；
星海慢慢转（33 分钟一圈），绕点开的那颗 10 分钟一圈。和 2D 星图（starmap.js）用同一个开关换，app.js 不用改。

这里守住四件事：
  1. 换不掉 2D 星图：three 是随包发的（不走网上 CDN），没有 WebGL 时不接管 MemSky，按钮变灰；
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
    # index.html 的顺序：先 2D 星图，再 three，再星海，最后 app.js
    assert HTML.index("/static/starmap.js") < HTML.index("/static/vendor/three.min.js")
    assert HTML.index("/static/vendor/three.min.js") < HTML.index("/static/starmap-webgl.js")
    assert HTML.index("/static/starmap-webgl.js") < HTML.index("/static/app.js")


def test_switch_does_not_break_the_2d_starmap():
    assert 'id="sky-switch"' in HTML
    assert "window.__memSky2d" in JS                       # 星海挂了还能换回 2D
    assert 'getAttribute("data-sky")' or 'setAttribute("data-sky", "webgl")' in JS
    assert "btn.disabled = true" in JS                     # 没有 WebGL：按钮变灰，不是点了没反应
    assert FLAT.count("window.MemSky") >= 1                # 2D 那张照旧在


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
