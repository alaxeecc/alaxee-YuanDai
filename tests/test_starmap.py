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


def test_links_are_curves_not_straight_lines():
    for form in ("spiral", "ring", "crystal", "stream"):
        assert f'form: "{form}"' in SKY or f'form === "{form}"' in SKY
    draw = SKY[SKY.index("    curve(a, b"):SKY.index("    // ---------------------------------------------------------------- 互动")]
    assert "lineTo(" not in draw                                      # 星座、突触都不是直线
    assert "quadraticCurveTo" in draw and "bezierCurveTo" in draw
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
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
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
    assert "s.phase" not in SKY and "s.speed" not in SKY             # 不再每颗星各自按相位忽明忽暗
    assert "Math.sin" not in draw.split("// 星\n")[1].split("if (s === this.picked)")[0]   # 画星时亮度不随时间抖
    assert "ease(c[key], g[key], a)" in SKY                           # 镜头缓向目标
    assert "s.a = ease(s.a, target, b)" in SKY                        # 悬停 / 搜索的明暗也是缓过去的
    assert "this.draw(performance.now());" in SKY[SKY.index("    resize()"):SKY.index("    fitView()")]   # 改画布后马上补帧
    assert "this.layout()" not in SKY[SKY.index("    resize()"):SKY.index("    fitView()")]           # 缩放窗口不重排星
    assert 'id="sky-follow"' in HTML and "MemSky.setFollow(!MemSky.follow)" in JS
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
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    assert r["same"] and r["finite"]
    assert r["arms"] == ["你的事", "喜好", "计划", "经历"]               # 一条旋臂一种
    assert r["flew"] and r["okStep"] and r["follow"] is False
    assert r["marks"] >= 1 and r["epNewestRight"]                        # 银河按日子流、标月份
