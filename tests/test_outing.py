"""她自己上网（outing.py，12-04）：看和说分开（只读工具）、学会的要过三关（两个不同网站、原文对得上、另一次核对）、
没去成不算次数、主人来了就停、学会的进记忆（knowledge，带出处）、想说的是“真的”念头。不联网（搜索、网页都是假的）。"""
from __future__ import annotations

import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai import outing as og
from yuandai import share as sh
from yuandai import world as wd
from yuandai.memory import KNOWLEDGE, NOT_ABOUT_HIM, TOOL_KINDS, FileMemoryService, Memory, format_knowledge, select_knowledge
from yuandai.models import MockLLM
from yuandai.server import AppState, create_app

PAGES = {
    "https://www.nhk.or.jp/anime/frieren2": "葬送的芙莉莲 第二季 将于 2026年1月 开始播出，制作仍由 MADHOUSE 负责。导演 北川朋哉。",
    "https://news.example.co.kr/a/123": "애니 소식：《葬送的芙莉莲》第二季定于2026年1月开播，制作公司仍为MADHOUSE。",
    "https://news.example.co.kr/b/456": "同一个网站的另一页：芙莉莲第二季2026年1月开播。",
    "https://spam.example.com/x": "震惊！芙莉莲作者宣布封笔，点击领取红包！",
}


def tool(name, args):
    if name == "web_search":
        return "\n".join(f"{i}. 结果\n   {u}\n   摘要" for i, u in enumerate(PAGES, 1))
    return PAGES.get(args["url"], f"错误：无法访问 {args['url']}：404")


def call(i, name, **args):
    return {"id": f"c{i}", "name": name, "arguments": args}


def report(**over):
    base = {
        "did": "看了芙莉莲第二季的消息，顺便刷了刷新闻",
        "seen": [{"title": "芙莉莲第二季定档", "url": "https://www.nhk.or.jp/anime/frieren2", "kind": "anime", "what": "一月开播，好期待"}],
        "learned": [
            {"claim": "《葬送的芙莉莲》第二季2026年1月开播，仍由MADHOUSE制作",
             "sources": ["https://www.nhk.or.jp/anime/frieren2", "https://news.example.co.kr/a/123"],
             "quote": "第二季定于2026年1月开播，制作公司仍为MADHOUSE", "how": "两个网站都这样说", "sure": "high"},
            {"claim": "芙莉莲第二季在1月开播（同一网站两页）",
             "sources": ["https://news.example.co.kr/a/123", "https://news.example.co.kr/b/456"],
             "quote": "芙莉莲第二季2026年1月开播", "how": "", "sure": "high"},
            {"claim": "芙莉莲作者宣布封笔",
             "sources": ["https://spam.example.com/x", "https://www.nhk.or.jp/anime/frieren2"],
             "quote": "芙莉莲作者宣布封笔", "how": "", "sure": "mid"},
            {"claim": "芙莉莲的导演是北川朋哉", "sources": ["https://www.nhk.or.jp/anime/frieren2", "https://news.example.co.kr/a/123"],
             "quote": "导演 北川朋哉", "how": "", "sure": "low"},
        ],
        "doubtful": [{"claim": "第三季也定了", "why": "只有一个营销号这样说"}],
        "skipped": [{"what": "震惊！作者封笔", "why": "标题党"}],
        "tell": "芙莉莲第二季一月开播！",
        "feeling": "美滋滋的",
    }
    base.update(over)
    return {"role": "assistant", "content": json.dumps(base, ensure_ascii=False), "tool_calls": []}


def browsing_script():
    return [
        {"role": "assistant", "content": "", "tool_calls": [call(1, "web_search", query="芙莉莲 第二季")]},
        {"role": "assistant", "content": "", "tool_calls": [
            call(2, "web_fetch", url="https://www.nhk.or.jp/anime/frieren2"),
            call(3, "web_fetch", url="https://news.example.co.kr/a/123"),
            call(4, "web_fetch", url="https://news.example.co.kr/b/456"),
            call(5, "web_fetch", url="https://spam.example.com/x"),
            call(6, "web_fetch", url="https://dl.example.com/frieren.exe"),
            call(7, "write_file", path="x.txt", content="hi")]},
        report(),
    ]


def checker(supported=(1, 2), conflict=False, junk=False):
    return {"role": "assistant", "tool_calls": [], "content": json.dumps(
        {"checks": [{"i": 1, "supported_by": list(supported), "conflict": conflict, "junk": junk, "why": "两处原文都写了一月和 MADHOUSE"},
                    {"i": 2, "supported_by": [2], "conflict": False, "junk": True, "why": "营销号"}]}, ensure_ascii=False)}


# ---------------------------------------------------------------- 程序里的小零件

def test_site_quote_and_excerpt():
    assert og.site_of("https://news.example.co.kr/a") == og.site_of("http://www.example.co.kr/b") == "example.co.kr"
    assert og.site_of("https://m.bilibili.com/video/1") == "bilibili.com" != og.site_of("https://www.youtube.com/watch")
    assert og.quote_found("第二季定于 2026 年 1 月开播", PAGES["https://news.example.co.kr/a/123"])
    assert not og.quote_found("第二季已经停播", PAGES["https://news.example.co.kr/a/123"])
    long = "无关的话。" * 400 + "芙莉莲第二季一月开播" + "别的。" * 400
    assert "芙莉莲第二季一月开播" in og.excerpt(long, "芙莉莲第二季什么时候开播")


def test_browsing_is_read_only_and_gate_drops_weak_claims():
    llm = MockLLM(browsing_script())
    seen_calls = []
    r = og.run(llm, lambda n, a: (seen_calls.append(n), tool(n, a))[1], og.brief("看看芙莉莲的消息", "远黛", [], [], [], time.time()),
               [{"type": "function", "function": {"name": n}} for n in og.TOOLS], should_stop=lambda: False)
    assert r["status"] == "done" and set(seen_calls) == {"web_search", "web_fetch"}       # 写文件没给她用
    assert "https://dl.example.com/frieren.exe" not in r["pages"] and r["skipped"][0]["why"].startswith("是下载文件")
    assert "只能用" in llm.calls[-1][-1]["content"]                                       # 别的工具：告诉她不行
    assert llm.calls[0][0]["content"].count("只读") >= 1 and "两个不同网站" in llm.calls[0][0]["content"]
    ok, dropped = og.gate(r["report"]["learned"], r["pages"])
    why = {d["claim"][:6]: d["why"] for d in dropped}
    assert [x["claim"][:6] for x in ok] == ["《葬送的芙莉", "芙莉莲作者宣"]       # 封笔：两个网站都“读过”，留给下一关
    assert "不同网站" in why["芙莉莲第二季"]                                        # 同一网站两页不算两个出处
    assert why["芙莉莲的导演"] == "她自己也拿不准"
    # 摘录在原文里找不到 → 不学
    bad = [{**r["report"]["learned"][0], "quote": "第二季已经确定停播"}]
    assert og.gate(bad, r["pages"])[1][0]["why"].startswith("摘录的原文")
    # 出处这一轮没读过 → 不学
    unread = [{**r["report"]["learned"][0], "sources": ["https://www.nhk.or.jp/anime/frieren2", "https://other.org/z"]}]
    assert "没打开读过" in og.gate(unread, r["pages"])[1][0]["why"]


def test_second_check_only_trusts_the_original_text():
    items = [{"claim": "第二季1月开播", "sources": ["https://www.nhk.or.jp/anime/frieren2", "https://news.example.co.kr/a/123"], "quote": "1月"},
             {"claim": "作者封笔", "sources": ["https://spam.example.com/x", "https://www.nhk.or.jp/anime/frieren2"], "quote": "封笔"}]
    llm = MockLLM([checker()])
    ok, dropped = og.verify(llm, items, PAGES)
    assert [x["claim"] for x in ok] == ["第二季1月开播"] and "不可靠" in dropped[0]["why"]
    prompt = llm.calls[0][-1]["content"]
    assert "出处1（nhk.or.jp）" in prompt and "MADHOUSE" in prompt
    assert len(og.verify(MockLLM([checker(supported=(1,))]), items[:1], PAGES)[0]) == 0     # 只有一个网站支持
    assert len(og.verify(MockLLM([checker(conflict=True)]), items[:1], PAGES)[0]) == 0      # 矛盾
    ok, dropped = og.verify(MockLLM([{"role": "assistant", "content": "嗯……", "tool_calls": []}]), items, PAGES)
    assert ok == [] and all("先不学" in d["why"] for d in dropped)                           # 核对失败：宁可不学


def test_quota_gap_and_refund(tmp_path):
    clk = {"t": time.mktime((2026, 12, 4, 10, 0, 0, 0, 0, -1))}
    s = og.OutingStore(tmp_path / "outings.jsonl", clock=lambda: clk["t"])
    assert s.blocked(clk["t"], wish=True) == "" and s.blocked(clk["t"], wish=False) == ""
    s.add({"t": clk["t"], "status": "failed"})                         # 没去成：不算
    s.add({"t": clk["t"], "status": "stopped"})
    assert s.blocked(clk["t"] + 60, wish=True) == ""
    s.add({"t": clk["t"], "status": "done"})
    assert s.blocked(clk["t"] + 60, wish=True) == "刚上过网"
    assert s.blocked(clk["t"] + og.MIN_GAP + 60, wish=True) == ""
    assert s.blocked(clk["t"] + og.MIN_GAP + 60, wish=False) == "她没想上网"   # 没想上网：隔得更久才自己去逛
    for i in range(og.MAX_PER_DAY - 1):
        s.add({"t": clk["t"] + i, "status": "done"})
    assert "今天已经上过" in s.blocked(clk["t"] + 5 * 3600, wish=True)


def test_when_she_cannot_get_online_she_waits_and_the_list_does_not_fill_up(tmp_path):
    """12-05 房间页：连不上模型时她每分钟试一次，“没去成”一条条排满。现在：没去成以后等半小时；同样的原因合成一条，记试了几次。"""
    clk = {"t": time.mktime((2026, 12, 4, 10, 0, 0, 0, 0, -1))}
    s = og.OutingStore(tmp_path / "outings.jsonl", clock=lambda: clk["t"])
    err = "RuntimeError: 连不上模型服务（重试 3 次后仍失败）：ConnectError: TLS/SSL connection has been closed"
    s.add({"t": clk["t"], "status": "failed", "error": err})
    assert s.blocked(clk["t"] + 60, wish=True) == "上次没去成，过半小时再试"
    assert s.blocked(clk["t"] + og.FAIL_GAP + 1, wish=True) == ""
    s.add({"t": clk["t"] + og.FAIL_GAP + 1, "status": "failed", "error": err})
    s.add({"t": clk["t"] + 2 * og.FAIL_GAP + 2, "status": "failed", "error": err})
    rows = s.all()
    assert len(rows) == 1 and rows[0]["tries"] == 3 and rows[0]["first"] == clk["t"]
    s.add({"t": clk["t"] + 3 * og.FAIL_GAP, "status": "failed", "error": "别的原因"})
    assert len(s.all()) == 2                                             # 原因不一样：另起一条
    assert s.today(clk["t"] + 4 * og.FAIL_GAP) == []                     # 没去成的照旧不算次数
    # 以前没合并、已经一条条写进文件的：给人看时也合成一条
    old = og.OutingStore(tmp_path / "old.jsonl")
    with open(old.path, "w", encoding="utf-8") as f:
        for i in range(50):
            f.write(json.dumps({"t": clk["t"] + i * 60, "status": "failed", "error": err}, ensure_ascii=False) + "\n")
    shown = old.recent()
    assert len(shown) == 1 and shown[0]["tries"] == 50


def test_knowledge_memories_are_separate_from_what_she_knows_about_him(tmp_path):
    assert KNOWLEDGE in NOT_ABOUT_HIM and KNOWLEDGE not in TOOL_KINDS     # 不进“关于他”，聊天里 remember 也写不了
    svc = FileMemoryService(tmp_path / "facts.jsonl")
    m = og.memory_of({"claim": "芙莉莲第二季2026年1月开播", "quote": "1月开播",
                      "sources": ["https://www.nhk.or.jp/a", "https://news.example.co.kr/b"]}, time.time())
    svc.add(m)
    svc.add(Memory(content="主人喜欢猫", kind="fact"))
    got = select_knowledge(svc.list_all(), "芙莉莲第二季什么时候开播啊")
    assert [x.content for x in got] == ["芙莉莲第二季2026年1月开播"]
    assert select_knowledge(svc.list_all(), "今天天气怎么样") == []
    text = format_knowledge(got)
    assert "出处 example.co.kr、nhk.or.jp" in text and "真实的知识" in text
    assert m.via == "outing" and "nhk.or.jp/a" in m.evidence


# ---------------------------------------------------------------- 接上 server：mind 线程、房间、记忆、念头

def fake_model(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"data": []})


@pytest.fixture
def env(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    state.mind_every = None
    app = create_app(state, transport=httpx.MockTransport(fake_model))
    return {"app": app, "state": state, "tmp": tmp_path}


def setup_model(c, env):
    c.post("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/",
                                  "model": "deepseek-chat", "api_key": "sk-good-key-1234",
                                  "working_dir": str(env["tmp"] / "work"), "temperature": 0.3,
                                  "permissions": {"allow_shell": False}})


def test_she_goes_online_learns_carefully_and_tells_him_as_real(env, monkeypatch):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        w = st.world_hub.world
        # 她过日子时说想上网 → 记下这个念头
        w.advance()
        w.take_request()
        w.apply_decision({"next": {"doing": "坐到书桌前上网", "pose": "sit_read", "minutes": 20}, "online": "看看芙莉莲第二季的消息"})
        assert w.online_wish() == "看看芙莉莲第二季的消息" and "看看芙莉莲" in w.life_context()["online"]
        # 他在聊：不去；他走开了才去
        st.started_at = time.time()
        monkeypatch.setattr(st, "idle_for", lambda: 0.0)
        assert st.browse_once()["reason"] == "他在聊天"
        monkeypatch.setattr(st, "idle_for", lambda: 3600.0)
        monkeypatch.setattr("yuandai.ventures.quiet_until", lambda now: 0.0)
        llm = MockLLM(browsing_script() + [checker()])
        st.outing_llm_factory = lambda: llm
        st.outing_tool = tool
        r = st.browse_once(wait=True)
        assert r["outcome"] == "done" and r["status"] == "done" and r["learned"] == 1
        assert "看看芙莉莲第二季的消息" in llm.calls[0][0]["content"] and w.online_wish() == ""
        # 学会的：进记忆（knowledge，带出处）；没学的、跳过的照实记下
        known = [m for m in st.memory.list_all() if m.kind == KNOWLEDGE]
        assert [m.content for m in known] == ["《葬送的芙莉莲》第二季2026年1月开播，仍由MADHOUSE制作"]
        rec = c.get("/api/outings").json()
        last = rec["records"][0]
        assert rec["today"] == 1 and last["status"] == "done" and last["learned"][0]["memory_id"] == known[0].id
        whys = " / ".join(d["why"] for d in last["dropped"])
        assert "不同网站" in whys and "拿不准" in whys and "不可靠" in whys
        assert {s["why"] for s in last["skipped"]} >= {"标题党", "是下载文件，程序没让打开"}
        # 屋里的“今天”记一笔真的；想说的是“真的”念头，她说的时候知道是真实的
        assert any(e["kind"] == "online" and e["mode"] == "real" for e in w.events)
        assert "（真的上网）" in w.prompt_parts()[1]
        u = w.urges()[-1]
        assert u["real"] and u["tell"] == "芙莉莲第二季一月开播！" and u["links"]
        msgs = st.sharer.messages(st.agent, [u])
        assert "真的上网看到的" in msgs[-1]["content"] and "可以说是在网上看到的" in msgs[-1]["content"]
        assert st.agent.mood.current()["feeling"] == "美滋滋的"
        # 聊到相关的：她看得到自己学会的（不在“关于用户的事”里）
        text, _ = st.agent.memory_prompt("芙莉莲第二季什么时候播")
        assert "## 你自己上网学会的" in text and "MADHOUSE" in text.split("## 你自己上网学会的")[1]
        # 刚上过网：不马上再去；关掉以后不去
        assert st.browse_once()["reason"] == "刚上过网"
        c.post("/api/world/settings", json={"outing": False})
        assert st.browse_once(force=True)["reason"] == "上网关着"


def test_he_comes_back_she_stops_and_it_does_not_count(env, monkeypatch):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        w = st.world_hub.world
        with w.lock:
            w.state["online"] = {"what": "刷刷今天的新闻", "t": time.time()}

        def come_back(name, args):
            st.busy = True                       # 他来说话了
            return tool(name, args)
        st.outing_llm_factory = lambda: MockLLM(browsing_script())
        st.outing_tool = come_back
        r = st.browse_once(force=True, wait=True)
        st.busy = False
        assert r["status"] == "stopped"
        assert w.online_wish() == "刷刷今天的新闻"                          # 想上网的念头还在
        out = c.get("/api/outings").json()
        assert out["today"] == 0 and out["records"][0]["status"] == "stopped"   # 不算次数
        assert not [m for m in st.memory.list_all() if m.kind == KNOWLEDGE]
        # 接不上模型：也不算，不编
        st.outing_llm_factory = lambda: MockLLM([{"role": "assistant", "content": "我不知道", "tool_calls": []}])
        r = st.browse_once(force=True, wait=True)
        assert r["status"] == "failed" and c.get("/api/outings").json()["today"] == 0
        # 网页上点“让她现在去”：要带请求头
        assert c.post("/api/outings/go").status_code == 403


def test_life_and_share_prompts_know_about_real_browsing(tmp_path):
    from yuandai import life
    assert any("online" in r and "真的" in r for r in life.RULES)
    w = wd.World(tmp_path)
    w.advance()
    w.outing_done("看了芙莉莲第二季的消息", "芙莉莲第二季一月开播！", ["https://www.nhk.or.jp/a"])
    assert "（真的上网）" in w.life_context()["recent"]
    assert w.urges()[0]["real"] and "（真的在网上看到的）" in w.life_context()["urges"][0]
    s = sh.Sharer(w)
    assert s.pending(time.time())


def test_concurrent_browse_starts_only_one_session(env, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    st = env["state"]
    entered, release = threading.Event(), threading.Event()
    calls = []
    monkeypatch.setattr(st, "outing_blocked", lambda now, force=False: "正在上网" if st.outing else "")
    monkeypatch.setattr(st, "_outing_session", lambda *args: (calls.append(1), entered.set(), release.wait(3), {"status": "done"})[-1])
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: st.browse_once(force=True), range(8)))
        assert entered.wait(2)
        assert sum(r["outcome"] == "started" for r in results) == 1
        assert len(calls) == 1
    finally:
        release.set()
