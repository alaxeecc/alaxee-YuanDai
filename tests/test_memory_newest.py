"""12-05 他定的记忆规则“以新的为准”：
1. 新旧看改动发生的时间，不看哪台先发到云端；
2. 同一条旧记忆改成了几个说法，只留最新的，旧的标“被更新的改动替代”、不删；
3. 她猜的他只否定、没说正确的，她可以再猜；他说明过的，她不能猜着推翻。
云端（memory/supabase/migrations/20261205140000_pi_memory_newest.sql）同样的规则在 memory/supabase/test.mjs 里测。"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from yuandai import pi_cloud as pc
from yuandai.memory import (ACTIVE, NEGATED, NEWER_MARK, NOT_ABOUT_HIM, DeniedGuess, FileMemoryService, Memory,
                            describe, newer_version, settle_versions, stated_answer, stated_near)
from yuandai.memory_tools import remember_tool

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def mem(tmp_path):
    return FileMemoryService(tmp_path / "facts.jsonl")


def _status(mem):
    return {m.content: m.status for m in mem.list_all()}


def test_two_versions_keep_only_the_newest_by_when_said(mem):
    old = Memory(content="用户每周三开会", created_at=1000)
    mem.add(old)
    mem.negate(old.id, "改了")
    thu = Memory(content="用户每周四开会", replaces=old.id, created_at=3000)     # 星期四 11 点（先到）
    fri = Memory(content="用户每周五开会", replaces=old.id, created_at=2000)     # 星期三 10 点（没联网，后到）
    mem.add(thu)
    mem.add(fri)
    st = _status(mem)
    assert st["用户每周四开会"] == ACTIVE and st["用户每周五开会"] == NEGATED
    f = mem.get(fri.id)
    assert newer_version(f) == thu.id and f.events[-1]["reason"] == NEWER_MARK + thu.id
    assert describe(mem.list_all())[fri.id]["state"] == "corrected"
    # 更新的来了：周四让给它
    mon = Memory(content="用户每周一开会", replaces=old.id, created_at=4000)
    mem.add(mon)
    assert _status(mem)["用户每周四开会"] == NEGATED and newer_version(mem.get(thu.id)) == mon.id
    # 他把周五找回来：它最新，别的说法让给它
    assert mem.restore(fri.id)
    st = _status(mem)
    assert st["用户每周五开会"] == ACTIVE and st["用户每周一开会"] == NEGATED and st["用户每周四开会"] == NEGATED
    assert len(mem.list_all()) == 4                                            # 什么都不删
    # 找回来以后再到一个“说得比周五晚、但比找回早”的说法（另一台没联网时改的）：找回的那次更新，它让
    late = Memory(content="用户每周日开会", replaces=old.id, created_at=4500)
    mem.add(late)
    assert _status(mem)["用户每周五开会"] == ACTIVE and _status(mem)["用户每周日开会"] == NEGATED


@pytest.mark.parametrize("cloud", [False, True])
def test_restore_on_a_correction_chain_survives_reopen_and_replay(tmp_path, cloud):
    def reopen():
        return pc.CloudMemoryService(tmp_path / "mirror") if cloud else FileMemoryService(tmp_path / "facts.jsonl")

    store = reopen()
    store.add(Memory(id="other", content="周报发给团队"))
    store.add(Memory(id="first", content="周报先写结论"))
    for old, new, text in [("first", "second", "周报先列风险"), ("second", "third", "周报先写进度")]:
        assert store.negate(old, "改了")
        store.add(Memory(id=new, content=text, replaces=old))
    for chosen in ["first", "third", "second"]:
        assert store.restore(chosen)
        store = reopen()
        rows = store.list_all()
        assert len(rows) == 4 and {m.id for m in rows if m.status == ACTIVE} == {chosen, "other"}
        if cloud:
            remote = pc.overlay([], store.pending())
            assert {m.id for m in remote if m.status == ACTIVE} == {chosen, "other"}
    assert store.negate("second", "撤回")
    assert [m.id for m in reopen().list_all() if m.status == ACTIVE] == ["other"]


def test_settle_versions_ignores_unrelated(mem):
    a = Memory(content="用户喜欢猫", created_at=1)
    b = Memory(content="用户喜欢狗", replaces="x", created_at=2)
    assert settle_versions([a, b], a) == [] and settle_versions([a, b], b) == []
    assert a.status == b.status == ACTIVE


def test_internal_replace_and_user_withdraw_do_not_conflate_or_revive_old_version(tmp_path):
    svc = FileMemoryService(tmp_path / "facts.jsonl")
    svc.add(Memory(id="a", content="周报先写结论", created_at=10, kind="preference"))
    assert svc.negate_for_replacement("a", "改成风险")
    svc.add(Memory(id="b", content="周报先写风险", created_at=20, replaces="a", kind="preference"))
    assert svc.get("a").events[-1]["intent"] == "replace"
    assert svc.get("b").status == ACTIVE
    assert svc.withdraw("b", "撤回固定格式")
    assert svc.get("b").events[-1]["intent"] == "withdraw"
    assert not [m for m in svc.list_all() if m.status == ACTIVE]
    assert svc.restore("a")
    assert svc.get("a").events[-1]["intent"] == "restore"
    assert [m.id for m in svc.list_all() if m.status == ACTIVE] == ["a"]


def test_stated_answer_follows_corrections_merges_and_newer_versions(mem):
    g = mem.add_checked(Memory(content="用户周末爱睡懒觉", source="agent_inferred", created_at=1))
    assert stated_answer(mem.list_all(), g) is None
    mem.negate(g.id, "不对")
    assert stated_answer(mem.list_all(), mem.get(g.id)) is None                # 只否定：没有答案
    w2 = Memory(content="用户周末六点跑步", replaces=g.id, created_at=2)
    mem.add(w2)
    assert stated_answer(mem.list_all(), mem.get(g.id)).id == w2.id
    # 他又更正（w2 → w3）、w3 又被合并进 w4：顺着链找到 w4
    mem.negate(w2.id, "又改了")
    w3 = Memory(content="用户周末八点跑步", replaces=w2.id, created_at=3)
    mem.add(w3)
    w4 = Memory(content="用户周末八点跑步，跑五公里", created_at=4)
    mem.add(w4)
    mem.negate(w3.id, "合并成了 " + w4.id)
    assert stated_answer(mem.list_all(), mem.get(g.id)).id == w4.id
    # 链尽头是她猜的：不算他说明过
    h = mem.add_checked(Memory(content="用户爱喝冰水", source="agent_inferred", created_at=5))
    mem.negate(h.id, "不对")
    mem.add(Memory(content="用户爱喝温水", source="agent_inferred", replaces=h.id, created_at=6))
    assert stated_answer(mem.list_all(), mem.get(h.id)) is None


def test_stated_answer_survives_a_cycle():
    a = Memory(content="甲", id="a", status=NEGATED, replaces="b", source="agent_inferred")
    b = Memory(content="乙", id="b", status=NEGATED, replaces="a", source="agent_inferred")
    assert stated_answer([a, b], a) is None


def test_lessons_and_her_own_things_stay_strict(mem):
    les = mem.add_checked(Memory(content="问天气只说温度", source="agent_inferred", kind="lesson"))
    mem.negate(les.id, "学歪了")
    with pytest.raises(DeniedGuess):
        mem.add_checked(Memory(content="问天气只说温度", source="agent_inferred", kind="lesson"))
    promise = mem.add_checked(Memory(content="我答应明天提醒你喝水", source="agent_inferred", kind="self"))
    mem.negate(promise.id, "做到了或不用了：提醒过了")
    assert mem.add_checked(Memory(content="我答应明天提醒你喝水", source="agent_inferred", kind="self")) is not None
    like = mem.add_checked(Memory(content="我喜欢下雨天", source="agent_inferred", kind="self"))
    mem.negate(like.id, "她没说过")
    with pytest.raises(DeniedGuess):
        mem.add_checked(Memory(content="我喜欢下雨天", source="agent_inferred", kind="self"))


class _Meaning:
    enabled = True

    def __init__(self, sims):
        self.sims = sims

    def similarities(self, query, items):
        return {k: self.sims.get(k, 0.1) for k, _ in items}


def test_stated_near_by_meaning_and_by_words(mem):
    a = Memory(content="用户每天六点起床跑步", id="a", created_at=1)
    b = Memory(content="用户家的狗叫旺财", id="b", created_at=2)
    c = Memory(content="用户每天六点起床", id="c", source="agent_inferred", created_at=3)   # 她猜的不算
    d = Memory(content="问天气先问城市", id="d", kind="lesson", created_at=4)               # 不是关于他的不算
    pool = [a, b, c, d]
    assert [m.id for m in stated_near(pool, "用户不爱早起", _Meaning({"a": 0.7, "c": 0.9, "d": 0.9}))] == ["a"]
    assert stated_near(pool, "用户不爱早起", _Meaning({"a": 0.5})) == []
    # 没有向量服务：按字面重合
    assert [m.id for m in stated_near(pool, "用户每天六点起床", None)] == ["a"]
    assert stated_near(pool, "用户喜欢吃辣", None) == []

    class Broken(_Meaning):
        def similarities(self, query, items):
            raise RuntimeError("down")
    assert [m.id for m in stated_near(pool, "用户每天六点起床", Broken({}))] == ["a"]


def test_remember_tool_shows_what_he_said_before_saving_a_guess(mem):
    mem.add(Memory(content="用户每天六点起床跑步", id="said", created_at=1))
    out = remember_tool(mem, "用户每天六点起床很痛苦", "preference", False, "他打哈欠", meaning=None)
    assert "先没记" in out and "[said]" in out and "checked=true" in out
    assert len(mem.list_all()) == 1
    out = remember_tool(mem, "用户每天六点起床很痛苦", "preference", False, "他打哈欠", checked=True)
    assert len(mem.list_all()) == 2, out
    # 他自己说的、学到的做事方法：不用对照
    remember_tool(mem, "用户每天六点起床听新闻", "preference", True, "他说的")
    assert len(mem.list_all()) == 3


def test_overlay_older_pending_change_does_not_cover_a_newer_one():
    m = Memory(content="用户在学日语", id="n1", created_at=1000,
               events=[{"at": 1000, "action": "created"}, {"at": 8000, "action": "negated"},
                       {"at": 11000, "action": "restored"}])
    late = pc.status_op("n1", "negated", "在 A 上点的", at=4600)                # 比云端最后一次改动早得多
    (got,) = pc.overlay([m], [late])
    assert got.status == ACTIVE
    m2 = Memory(**{**m.__dict__, "events": list(m.events)})
    near = pc.status_op("n1", "negated", at=11000 - 60)                        # 只差一分钟：按先后
    (got,) = pc.overlay([m2], [near])
    assert got.status == NEGATED


def test_overlay_settles_versions_and_restore_siblings():
    old = Memory(content="用户每周三开会", id="x1", status=NEGATED, created_at=1)
    thu = Memory(content="用户每周四开会", id="x2", replaces="x1", created_at=3000)
    fri = Memory(content="用户每周五开会", id="x3", replaces="x1", created_at=2000)
    out = pc.overlay([old, thu], [pc.add_op(fri)])
    st = {m.id: m.status for m in out}
    assert st == {"x1": NEGATED, "x2": ACTIVE, "x3": NEGATED}
    out = pc.overlay(out, [pc.status_op("x3", "restored", at=5000)])
    st = {m.id: m.status for m in out}
    assert st == {"x1": NEGATED, "x2": NEGATED, "x3": ACTIVE}


def test_cloud_reject_texts_cover_the_new_errors():
    assert "推翻" in pc.REJECT_TEXT["overrides_user"]
    assert pc.REJECT_TEXT["denied_guess"]


def test_sql_marks_match_python():
    sql = (ROOT / "memory/supabase/migrations/20261205140000_pi_memory_newest.sql").read_text(encoding="utf-8")
    # 不是关于他的几类：lesson + 按 kind: 标签存上去的
    tags = set(re.findall(r"'kind:(\w+)'", sql.split("FUNCTION pi.not_about_him", 1)[1].split("$$;", 1)[0]))
    tagged = {k for k in NOT_ABOUT_HIM if k not in pc.CLOUD_KINDS}
    assert tags == tagged and set(NOT_ABOUT_HIM) - tagged == {"lesson"}
    assert "'被更新的改动替代：'" in sql and NEWER_MARK == "被更新的改动替代："
    from yuandai.memory import MERGE_MARK, SELF_RETIRED
    assert MERGE_MARK in sql and all(p in sql for p in SELF_RETIRED)
    assert f"interval '{pc.STALE_SLACK // 60} minutes'" in sql
