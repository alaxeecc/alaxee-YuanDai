"""开工前预检（preflight.py + Ventures.preflight）：六道硬坎查清楚才找他、过不去就停。"""
from __future__ import annotations

from yuandai import ventures as vt
from yuandai.preflight import KEYS, brief_text, check, state


def items(**over):
    return [{"item": k, "result": over.get(k, "ok"), "evidence": over.get(k + "_ev", "官方帮助中心写着可以")} for k in KEYS]


def store(tmp_path):
    told = []
    s = vt.Ventures(tmp_path / "ventures", notify=lambda v, what, detail: told.append(what))
    return s, told


def test_check_wants_all_six_with_evidence():
    assert check(items())[1] == ""
    assert "还差：payout" in check(items()[:-1])[1]
    assert "要写证据" in check(items(web_ev="可以"))[1]
    assert "不认识" in check(items(web="maybe"))[1]
    assert "不认识" in check([{"item": "mood", "result": "ok", "evidence": "xxxxxxx"}])[1]
    assert check("随便")[1].startswith("错误")


def test_new_project_must_preflight_before_asking_him(tmp_path):
    s, told = store(tmp_path)
    _m, v = s.create("千图网投稿", "做办公模板投稿")
    assert state(v) == "todo"
    brief = s.brief(s.get(v["id"]))
    assert "## 开工前预检（还没做，这次先做这个）" in brief and "payout（钱能到他国内的账户）" in brief
    assert "先做开工前预检" in brief.split("## 这次")[1]
    assert s.ask(v["id"], "帮我注册千图网", "投稿要账号").startswith("错误：这个项目还没做开工前预检")
    assert told == []
    out = s.preflight(v["id"], items(identity="him", identity_ev="要实名认证：设计师认证页", cooldown="unknown",
                                     cooldown_ev="审核时长官方没写，帮助中心找过"))
    assert "预检过了" in out and "实名和门槛" in out
    v = s.get(v["id"])
    assert state(v) == "passed" and v["status"] == vt.RUNNING
    line = brief_text(v)
    assert line.startswith("## 开工前预检：过了") and "要他做一次的：实名和门槛" in line and "顺手确认：冷却和锁定" in line
    assert "先做开工前预检" not in s.brief(v)
    assert "问了" in s.ask(v["id"], "帮我注册千图网", "投稿要账号")


def test_a_wall_stops_the_project_and_tells_him(tmp_path):
    s, told = store(tmp_path)
    _m, v = s.create("任推邦", "做推广任务")
    out = s.preflight(v["id"], items(web="no", web_ev="整个流程在手机 App 里，还要刷脸（帮助中心第 3 条）"))
    v = s.get(v["id"])
    assert v["status"] == vt.STOPPED and "项目停了" in out
    assert "网页上能做完——整个流程在手机 App 里" in v["end_why"]
    assert told and "不做了" in told[0] and "开工前预检没过" in told[0]
    s.control(v["id"], "resume")                         # 他觉得她查错了
    brief = s.brief(s.get(v["id"]))
    assert "## 开工前预检：有过不去的" in brief and "重新记一遍" in brief


def test_research_projects_skip_preflight(tmp_path):
    s, _told = store(tmp_path)
    _m, v = s.start_research("找路子")
    assert state(v) == "" and "开工前预检" not in s.brief(v)
    assert "问了" in s.ask(v["id"], "你更想做国内还是国外的？", "挑方向")


def test_worker_has_the_preflight_tool(tmp_path):
    from yuandai.config import Settings
    from yuandai.tools import ToolRegistry
    s, _told = store(tmp_path)
    _m, v = s.create("Apify 爬虫", "上架")
    reg = ToolRegistry(Settings(working_dir=tmp_path, data_dir=tmp_path / "d"))
    vt.register_worker_tools(reg, s, v["id"])
    out = reg.call("venture_preflight", {"items": items()})
    assert "预检过了" in out and state(s.get(v["id"])) == "passed"
