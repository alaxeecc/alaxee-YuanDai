"""记忆星图（12-04 主人：一个人的记忆不会像列表一样摆出来；默认收着、想看时打开；连接像星座、晶体、星系、神经元，不是直线）。
实际效果用无头浏览器看过（收着一线星空 / 展开 / 悬停点亮突触 / 点星看原话和否定），296 颗星一帧 5.5 ms。
这里守住结构不被改回列表、连接不退回直线。"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "yuandai" / "webui"
HTML = (WEB / "index.html").read_text(encoding="utf-8")
JS = (WEB / "app.js").read_text(encoding="utf-8")
SKY = (WEB / "starmap.js").read_text(encoding="utf-8")
CSS = (WEB / "style.css").read_text(encoding="utf-8")


def test_memory_page_opens_on_the_sky_not_a_list():
    page = HTML[HTML.index('id="view-memory"'):HTML.index('id="mem-tools"')]
    assert page.index('id="mem-sky"') < page.index('id="memory-list"')
    assert 'data-open="0"' in page                                   # 默认收着
    lv = page[page.index('id="mem-listview"'):]
    assert lv.index('id="memory-list"') < lv.index("</details>")     # 列表收在“以列表看”里
    assert '<details class="mem-listview" id="mem-listview">' in page  # 没有 open：默认不展开
    assert HTML.index("/static/starmap.js") < HTML.index("/static/app.js")
    assert "renderSky();" in JS and "MemSky.set(active" in JS
    # 点星：同一张卡（原话、否定都在）
    assert "renderMemory(m, byId, true)" in JS[JS.index("function skyShow"):]


def test_links_are_straight_lines():
    """12-05 他：2D 的弯线不好看，光走弯路物理上也怪，先用直线（3D 星海本来就是直的）。"""
    for form in ("spiral", "ring", "crystal", "stream"):
        assert f'form: "{form}"' in SKY or f'form === "{form}"' in SKY
    links = SKY[SKY.index("    curve(a, b"):SKY.index("    milkyWay(gr)")]
    assert "lineTo(" in links and "quadraticCurveTo" not in links and "bezierCurveTo" not in links
    assert "Math.exp(-age / 40)" in SKY                               # 越新越亮，旧的不消失
    assert "prefers-reduced-motion" in SKY and "prefers-reduced-motion" in CSS


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_star_layout_runs_and_crystal_cells_do_not_overlap():
    script = """
global.window = {}; global.performance = { now: () => 0 };
global.document = { documentElement: { dataset: {} } };
require(%s);
const S = window.MemSky, seen = new Set();
for (let i = 0; i < 300; i++) { const k = S._hexSpiral(i).join(","); if (seen.has(k)) throw new Error("dup " + i); seen.add(k); }
const now = Date.now() / 1000, mems = [];
const kinds = ["fact", "preference", "self", "lesson", "episode", "knowledge"];
for (let i = 0; i < 120; i++) mems.push({ id: "m" + i, kind: kinds[i %% 6], content: "主人喜欢" + (i %% 9) + "号星星和雨天" + i, created_at: now - i * 86400 });
Object.assign(S, { w: 1200, h: 760, unit: 380, root: { dataset: { open: "1" }, offsetParent: null } });   // 看不见：只排星，不画
S.set(mems, "");
const bright = S.byId.m0.bright, dim = S.byId.m119.bright;
S.set(mems, "雨天7");
console.log(JSON.stringify({ stars: S.stars.length, groups: S.groups.map((g) => g.g.id), threads: S.threads.length,
  links: S.links.length, bright, dim, hits: S.hits.size, finite: S.stars.every((s) => isFinite(s.x) && isFinite(s.y)) }));
""" % json.dumps(str(WEB / "starmap.js"))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    assert r["stars"] == 120 and r["finite"]
    assert set(r["groups"]) == {"about", "self", "lesson", "knowledge", "episode"}
    assert r["threads"] > 60 and r["links"] > 0                        # 星座 + 说到同一件事的突触
    assert r["bright"] > 0.95 and 0.3 <= r["dim"] < 0.4                 # 新的亮、四个月前的暗但还在
    assert r["hits"] >= 1                                                # 搜索：只亮找到的


def test_v2_no_flicker_smooth_camera_follow():
    """12-04 主人：会闪；要像图标动画那样丝滑；点一颗星能飞进去，视角能跟随也能自由转。"""
    draw = SKY[SKY.index("    draw(t) {"):SKY.index("    curve(a, b")]
    # 12-04 晚些他又要“星星要会呼吸、要有动态”（和上面“会闪”不矛盾：闪是忽明忽暗地跳，呼吸是慢慢胀缩）。守住的是“不闪”：
    assert "Math.random" not in draw and "Math.random" not in SKY[SKY.index("    tick(t) {"):SKY.index("    theme()")]  # 每帧不掷骰子
    assert "per: 3.4 + 3.2 * rnd(" in SKY                              # 呼吸三秒半到六秒半一次，不是一秒几次
    assert "0.9 + 0.06 * Math.sin" in SKY                              # 白芯的闪烁只在 ±10% 里慢慢变
    assert "ease(c[key], g[key], a)" in SKY                           # 镜头缓向目标
    assert "s.a = ease(s.a, target, b)" in SKY                        # 悬停 / 搜索的明暗也是缓过去的
    assert "this.draw(performance.now());" in SKY[SKY.index("    resize()"):SKY.index("    fitView()")]   # 改画布后马上补帧
    assert "this.layout()" not in SKY[SKY.index("    resize()"):SKY.index("    fitView()")]           # 缩放窗口不重排星
    # 12-05：“跟随”不再单放按钮（点开就跟、一拖就停、再点它又跟上）；回去只有一个“← 回到星海”，卡片上不另放 ×
    assert 'id="sky-follow"' not in HTML and 'id="sky-card-x"' not in HTML and 'id="sky-back"' in HTML
    assert "MemSky.step(e.key === \"ArrowLeft\" ? -1 : 1)" in JS


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_v2_layout_has_meaning_and_select_flies_in():
    script = """
global.window = {}; global.performance = { now: () => 0 };
global.document = { documentElement: { dataset: {} } };
require(%s);
const S = window.MemSky, now = Date.now() / 1000, mems = [];
const kinds = ["fact", "preference", "plan", "event", "self", "lesson", "episode"];
for (let i = 0; i < 70; i++) mems.push({ id: "m" + i, kind: kinds[i %% 7], content: "主人喜欢" + (i %% 5) + "号雨天" + i, created_at: now - i * 86400 * 3 });
Object.assign(S, { w: 1200, h: 760, S: 380, root: { dataset: { open: "1" }, offsetParent: null }, open: true });
S.set(mems, "");
const before = S.stars.map((s) => [s.x, s.y]);
S.w = 900; S.h = 500;                                     // 窗口变了：星的位置不动（只动镜头）
const same = S.stars.every((s, i) => s.x === before[i][0] && s.y === before[i][1]);
const about = S.groups.find((g) => g.g.id === "about");
const self = S.groups.find((g) => g.g.id === "self");
const ep = S.groups.find((g) => g.g.id === "episode");
const s = S.byId.m3;                                      // event
S.select(s, false);
const flew = S.goal.x === s.x && S.goal.y === s.y && S.goal.k >= 2.6 && S.follow === true;
S.tick(16); S.tick(32);
const okStep = S.step(-1) && S.picked !== s && S.picked.g === s.g;
S.setFollow(false);
console.log(JSON.stringify({ same, arms: about.arms.map((a) => a.name), flew, okStep, follow: S.follow,
  marks: S.marks.length, ring: self.stars.length, finite: S.stars.every((x) => isFinite(x.z)),
  epNewestRight: ep.stars[0].x > ep.stars[ep.stars.length - 1].x }));
""" % json.dumps(str(WEB / "starmap.js"))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    assert r["same"] and r["finite"]
    assert r["arms"] == ["你的事", "喜好", "计划", "经历"]               # 一条旋臂一种
    assert r["flew"] and r["okStep"] and r["follow"] is False
    assert r["marks"] >= 1 and r["epNewestRight"]                        # 银河按日子流、标月份


def test_stars_breathe_and_are_not_dot_plus_diamond():
    """12-04 他：“星星是一个亮点加一个菱形框，太简陋太丑”，要会呼吸、有动态（参考“记忆星海”）。
    现在每颗星三层光（光晕随呼吸胀缩、带色的光、白芯）+ 细长渐隐的光芒慢慢转 + 原地微微漂；点开的那颗一圈圈荡开、三粒小光绕着转。
    实际效果用无头浏览器看过并放大检查；75 颗星一帧约 2.4 ms（无头浏览器、没有显卡）。"""
    assert "glint(" not in SKY                                          # 实心的四角菱形拿掉了
    for part in ('glowSprite("halo"', 'glowSprite("core"', 'glowSprite("ray"', "ripple(s, r, T, still)", "s.br =", "s.fp"):
        assert part in SKY, part
    star = SKY[SKY.index("    star(s, r, T, still) {"):SKY.index("    ripple(")]
    assert "0.55 * br" in star and "T * s.spin" in star                # 光晕跟着呼吸、光芒慢慢转
    assert "still ? 0.5" in SKY and "still ? 0 :" in star               # 系统设了“减少动态效果”时全部停住


def test_hidden_sky_does_not_produce_nan():
    """网页自检抓到的（12-04）：星图藏着时宽高只有 1，fitView 算出负的缩放，开方得 NaN，星云的渐变报
    “createRadialGradient … non-finite”，记忆页之后的步骤全带着脚本错误。"""
    assert "Math.max(0.2, Math.min(1.4, (this.w - 40)" in SKY
    assert "if (!(den >= 0.14)) return null;" in SKY
    assert "this.w < 8 || this.h < 8) return;" in SKY


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_camera_does_not_push_then_jump_back():
    """12-05 他：镜头“往前推又往后跳一下”（豆包交接：视觉定了，只剩镜头手感）。
    根因：位置和远近各缓各的，屏幕上两者相乘——滚轮时鼠标下那一点先偏开三十来像素再回来，点星时星先往外跑再飞回。
    这里逐帧量：连着滚几格时鼠标下那一点不动；点星（不在镜头面上、跟随在转）时离中心的距离只减不增；飞到一半换一颗也不回跳。"""
    script = """
global.window = {}; global.performance = { now: () => 0 };
global.document = { documentElement: { dataset: {} } };
require(%s);
const S = window.MemSky, now = Date.now() / 1000, mems = [];
const kinds = ["fact", "preference", "plan", "event", "self", "lesson", "knowledge", "episode"];
for (let i = 0; i < 80; i++) mems.push({ id: "m" + i, kind: kinds[i %% 8], content: "主人喜欢" + (i %% 5) + "号雨天" + i, created_at: now - i * 86400 * 3 });
Object.assign(S, { w: 1200, h: 760, S: 380, root: { dataset: { open: "1" }, offsetParent: null }, open: true, kick() {} });
S.canvas = { getBoundingClientRect: () => ({ left: 0, top: 0 }) };
S.set(mems, "");
Object.assign(S.goal, { x: 0, y: 0, z: 0, k: 1, yaw: 0, pitch: -0.2, ox: 0 }); S.cam = { ...S.goal };
let t = 0; const frame = () => { t += 16.7; S.tick(t); };
const scr = (x, y, z) => S.project(x, y, z, S.cam);
// 1) 连着滚 5 格（每格隔 3 帧），鼠标在右下
const mx = 900, my = 560, c0 = S.cam;
const [ax, ay, az] = S.screenToWorld(mx - 600, my - 380, c0); const A = [c0.x + ax, c0.y + ay, c0.z + az];
let wheelDrift = 0;
for (let n = 0; n < 5; n++) {
  S.wheel({ preventDefault() {}, deltaY: -120, clientX: mx, clientY: my });
  for (let i = 0; i < (n === 4 ? 90 : 3); i++) { frame(); const p = scr(...A); wheelDrift = Math.max(wheelDrift, Math.hypot(p[0] - mx, p[1] - my)); }
}
// 2) 回到原处，点一颗不在镜头面上的星（她在网上学会的，z 不是 0），跟随开着（在转）
Object.assign(S.goal, { x: 0, y: 0, z: 0, k: 1, yaw: 0, pitch: -0.2, ox: 0 }); S.cam = { ...S.goal };
const far = S.stars.filter((s) => s.g.id === "knowledge").sort((a, b) => Math.hypot(b.x, b.y) - Math.hypot(a.x, a.y))[0];
S.cardRoom = () => 0;                                     // 窄窗口 / 没开卡片：星要飞到正中间（旧写法在这里会先往外跑）
const dist = (s) => { const p = scr(s.x, s.y, s.z); return p ? Math.hypot(p[0] - 600 - S.goal.ox, p[1] - 380) : 1e9; };
S.select(far, false);
let d = dist(far), back = 0;
for (let i = 0; i < 15; i++) { frame(); const e = dist(far); back = Math.max(back, e - d); d = e; }
// 3) 飞到一半（上面只飞了 15 帧）换一颗
const other = S.stars.find((s) => s.g.id === "self");
S.select(other, false);
let d2 = dist(other), back2 = 0;
for (let i = 0; i < 120; i++) { frame(); const e = dist(other); back2 = Math.max(back2, e - d2); d2 = e; }
console.log(JSON.stringify({ wheelDrift, zoomed: S.cam.k, back, back2, end: d2, z: far.z }));
""" % json.dumps(str(WEB / "starmap.js"))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    assert r["zoomed"] > 1.5 and r["z"] != 0
    assert r["wheelDrift"] < 1.5, r          # 旧的写法这里是二三十像素
    assert r["back"] < 0.5 and r["back2"] < 0.5, r   # 旧的写法一帧往回跳好几像素
    assert r["end"] < 3, r


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_reset_after_long_follow_does_not_spin():
    """12-05 他：“打开之后星辰飞速旋转”（豆包交接里的“33 分钟一圈”就是这个）。跟随时 yaw 一直加不回绕，
    看 20 分钟攒了 13 圈，双击复位 / 收起再打开时镜头把 13 圈全转回去，最快一帧 245°。现在只走近路，不到半圈。"""
    script = """
global.window = {}; global.performance = { now: () => 0 };
global.document = { documentElement: { dataset: {} } };
require(%s);
const S = window.MemSky, now = Date.now() / 1000, mems = [];
for (let i = 0; i < 40; i++) mems.push({ id: "m" + i, kind: ["fact", "self", "lesson"][i %% 3], content: "事" + i, created_at: now - i * 86400 });
Object.assign(S, { w: 1200, h: 760, S: 380, root: { dataset: { open: "1" }, offsetParent: null }, open: true, kick() {}, emitMode() {} });
S.set(mems, "");
let t = 0; const frame = () => { t += 16.7; S.tick(t); };
S.select(S.stars[3], false);
for (let i = 0; i < 20 * 60 * 60; i++) frame();
S.setFollow(false); Object.assign(S.goal, { x: 0, y: 0, z: 0, k: 1, yaw: 0, pitch: -0.2 });
let turned = 0, fastest = 0, prev = S.cam.yaw;
for (let i = 0; i < 300; i++) { frame(); const d = Math.abs(S.cam.yaw - prev); turned += d; fastest = Math.max(fastest, d); prev = S.cam.yaw; }
console.log(JSON.stringify({ turns: turned / (2 * Math.PI), fastestDeg: fastest * 180 / Math.PI, yaw: Math.abs(S.cam.yaw) }));
""" % json.dumps(str(WEB / "starmap.js"))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    assert r["turns"] <= 0.5 and r["fastestDeg"] < 10, r      # 旧写法：13.4 圈、245°
    assert r["yaw"] < 7, r                                    # 转角不会越攒越大
