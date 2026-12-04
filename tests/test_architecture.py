"""架构守门：搬迁路由时不许丢接口、不许再往回胖、api 层不许反向依赖 server。

为什么要有这几条（2026-12-05 审查）：`server.py` 一度 6,136 行、172 条路由全塞在 `create_app()`
一个函数里（3,165 行），没人敢动。现在开始按领域往 `yuandai/api/` 搬，搬的过程里最容易犯的错是
"少注册一条路由"、"两条路由撞了路径（后面的被前面的盖住，静默失效）"、"搬完又顺手往 server.py 里加新东西"。
这几条测试就是防这个的，红了说明你确实改了接口——那就更新快照，别绕过。

更新快照（只有新增/删除/改名接口时才需要）：

    YUANDAI_UPDATE_ROUTE_SNAPSHOT=1 python -m pytest -q tests/test_architecture.py
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai.api import common as api_common
from yuandai.server import AppState, create_app

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = Path(__file__).resolve().parent / "route_snapshot.txt"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("arch")
    cfg = tmp / "config.yaml"
    cfg.write_text(f"working_dir: {tmp}\ndata_dir: {tmp / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp / ".env",
                     local_path=tmp / "data" / "settings.local.yaml", environ={})
    return create_app(state, transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})))


DECORATOR = re.compile(r'^\s*@(?:app|router)\.(get|post|put|patch|delete)\("([^"]+)"')


def _declared_routes() -> list[str]:
    """按源码里的装饰器列接口，不看运行时。

    为什么不看运行时：语音/摄像头/形象这些是可选组件，装没装、测试有没有替它们打桩，
    会让 `create_app()` 挂上去的路由条数变来变去，快照就飘了。源码里写了什么才是确定的。
    """
    rows = []
    for f in [ROOT / "yuandai" / "server.py"] + sorted((ROOT / "yuandai" / "api").glob("*.py")):
        for line in f.read_text(encoding="utf-8").splitlines():
            m = DECORATOR.match(line)
            if m:
                rows.append(f"{m.group(1).upper()} {m.group(2)}")
    return sorted(rows)


def test_routes_are_not_lost_in_the_move():
    """接口清单跟快照一致：搬文件时少一条、改一条路径都会红。"""
    got = _declared_routes()
    if os.environ.get("YUANDAI_UPDATE_ROUTE_SNAPSHOT") == "1":
        SNAPSHOT.write_text("\n".join(got) + "\n", encoding="utf-8")
        pytest.skip("已更新路由快照")
    want = (SNAPSHOT.read_text(encoding="utf-8").split("\n"))
    want = [w for w in want if w.strip()]
    missing = sorted(set(want) - set(got))
    added = sorted(set(got) - set(want))
    assert not missing, f"这些接口不见了（搬丢了？）: {missing}"
    assert not added, f"多出了快照里没有的接口（新加的？那就更新快照）: {added}"


def _flat(routes):
    """把 include_router 挂进来的子路由摊平。

    fastapi 0.165 起 include_router 不再把子路由铺进 app.routes，而是塞一个 `_IncludedRouter`
    包着原来的 router（`original_router`）。查运行时路由要往下钻一层，不然会以为"路由没挂上"。
    """
    for r in routes:
        sub = getattr(r, "original_router", None)
        if sub is not None:
            yield from _flat(getattr(sub, "routes", []))
            continue
        yield r


def _live_routes(app) -> list[tuple[str, str]]:
    out = []
    for r in _flat(app.routes):
        methods = getattr(r, "methods", None)
        path = getattr(r, "path", "")
        if not methods or not path.startswith(("/api", "/pi")):
            continue
        for m in sorted(methods):
            if m in ("HEAD", "OPTIONS"):
                continue
            out.append((m, path))
    return sorted(out)


def test_no_two_routes_share_the_same_path(app):
    """两条路由撞同一对方法和路径时，后面的会被前面的盖住、静默不生效。

    2026-12-05 拆 server.py 时就踩过一次：旧的一大段没删干净，新挂上的 router 又被它盖住，
    测试报的是 KeyError，看着像业务坏了，其实是路由重复。
    """
    seen, dup = {}, []
    for m, path in _live_routes(app):
        key = (m, path)
        if key in seen:
            dup.append(f"{m} {path}")
        seen[key] = True
    assert not dup, f"重复注册的路由: {sorted(set(dup))}"


def test_routes_moved_into_api_are_really_mounted(app):
    """api/ 里写了路由还不够，得真的 include_router 挂上去才算数。

    只写了文件、忘了在 server.py 里挂，静态快照是绿的、接口却 404 —— 这条专门堵这个洞。
    """
    declared_in_api = []
    for f in sorted((ROOT / "yuandai" / "api").glob("*.py")):
        for line in f.read_text(encoding="utf-8").splitlines():
            m = DECORATOR.match(line)
            if m:
                declared_in_api.append(f"{m.group(1).upper()} {m.group(2)}")
    live = {f"{m} {p}" for m, p in _live_routes(app)}
    not_mounted = sorted(set(declared_in_api) - live)
    assert not not_mounted, f"这些路由写在 api/ 里却没挂到 app 上（少了 include_router？）: {not_mounted}"


def test_server_py_does_not_grow_again():
    """server.py 只该越来越短：现在是 5,896 行，往后加东西请加进 api/ 或对应模块。"""
    budget = 5900
    lines = len((ROOT / "yuandai" / "server.py").read_text(encoding="utf-8").splitlines())
    assert lines <= budget, f"server.py 又长到 {lines} 行（上限 {budget}）：新接口请加在 yuandai/api/ 里"


def test_api_modules_stay_small():
    """api/ 下每个文件最多 400 行 —— 超过就说明又有一个"什么都往里塞"的文件了。"""
    over = []
    for f in sorted((ROOT / "yuandai" / "api").glob("*.py")):
        n = len(f.read_text(encoding="utf-8").splitlines())
        if n > 400:
            over.append(f"{f.name}: {n} 行")
    assert not over, f"这些文件超了 400 行，请按领域再拆一个文件: {over}"


def test_api_never_imports_server():
    """api/ 是从 server.py 里拆出来的，反过来 import server 会循环 import。"""
    bad = []
    for f in sorted((ROOT / "yuandai" / "api").glob("*.py")):
        text = f.read_text(encoding="utf-8")
        for m in re.finditer(r"^\s*(from|import)\s+[^\n]*server[^\n]*$", text, re.M):
            bad.append(f"{f.name}: {m.group(0).strip()}")
    assert not bad, f"api 里不许 import server（要 AppState 就由 build(st) 传进来）: {bad}"


def test_mounted_routers_all_point_at_real_modules():
    """server.py 里每个 include_router(xxx.build(st)) 都要真有这个模块和 build()。"""
    text = (ROOT / "yuandai" / "server.py").read_text(encoding="utf-8")
    mounted = re.findall(r"include_router\((\w+)\.build\(st\)\)", text)
    assert mounted, "一条 router 都没挂上？"
    for name in mounted:
        mod = ROOT / "yuandai" / "api" / f"{name}.py"
        if name == "memory_api":
            mod = ROOT / "yuandai" / "api" / "memory.py"
        assert mod.exists(), f"include_router 指向的模块不存在: {mod}"
        assert "def build(st)" in mod.read_text(encoding="utf-8"), f"{mod.name} 里没有 build(st)"


def test_openapi_schema_can_be_built(app):
    """`/openapi.json`（也就是 WebUI 里的 `/docs`）必须能生成，而且要包含搬进 api/ 的路由。

    2026-12-05 修的老问题：`RejectBody` 这个入参模型原来写在 `create_app()` 里面，
    `from __future__ import annotations` 让注解变成字符串，运行时校验没问题，
    可生成 OpenAPI 时 `ForwardRef` 解不开 → `/openapi.json` 直接 500，`/docs` 打不开。
    现在它被提到模块级；这条测试保证以后再有"函数里定义入参模型"的写法会当场红。
    """
    paths = app.openapi().get("paths", {})
    assert "/api/memories" in paths, "搬进 api/memory.py 的路由没出现在 OpenAPI 里（是不是没挂上？）"
    assert "/api/memories/{memory_id}/purge" in paths


def test_common_helpers_are_importable():
    """LOCAL_HOSTS / host_name / mask / check_base_url 是 api 层共用的，别再各写一份。"""
    assert api_common.LOCAL_HOSTS == {"localhost", "127.0.0.1", "[::1]", "::1"}
    assert api_common.host_name("[::1]:8765") == "[::1]"
    assert api_common.host_name("127.0.0.1:8765") == "127.0.0.1"
    assert api_common.mask("") == ""
    assert api_common.mask("sk-1234567890").endswith("7890")
