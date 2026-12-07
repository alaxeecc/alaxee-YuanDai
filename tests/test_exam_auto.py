"""记忆考试自己考（yuandai/exam_auto.py）：空闲、新版本、只用免费的云端模型；分数进运行记录。"""
import threading
from types import SimpleNamespace

from yuandai import exam_auto as ea
from yuandai.config import Settings


class Client:
    def __init__(self, model, local=False, pool_free=False):
        self.settings = Settings(base_url="https://x/v1", model=model, api_key="k")
        self.local, self.pool_free = local, pool_free


def test_only_free_cloud_models_take_the_exam():
    g = ea.FreeOnly()
    assert g.check("background", Client("glm-4-flash")) == ""                         # 智谱的免费模型
    assert g.check("background", Client("yuandai-brain", local=True)) == "考试不用本机模型"
    assert g.check("background", Client("deepseek-chat")) == "考试只用免费的模型"
    assert g.check("background", Client("some-unknown-model")) == "考试只用免费的模型"   # 不知道价钱的也不用
    assert g.check("background", Client("deepseek-chat", pool_free=True)) == ""         # 免费模型池里的
    assert g.check("background", Client("qwen/qwen3-coder:free")) == ""


def test_each_release_is_examined_once_and_a_big_drop_is_confirmed():
    st = {}
    assert ea.wants_run(st, "0.17.0", "2")
    st = {"runs": {"0.16.4|2": [{"at": 1, "rate": 0.9}], "0.17.0|2": [{"at": 2, "rate": 0.85}]}}
    assert not ea.wants_run(st, "0.17.0", "2")                       # 考过了，没怎么掉
    st["runs"]["0.17.0|2"] = [{"at": 2, "rate": 0.6}]
    assert ea.wants_run(st, "0.17.0", "2")                           # 掉了很多：再考一次确认
    st["runs"]["0.17.0|2"].append({"at": 3, "rate": 0.65})
    assert not ea.wants_run(st, "0.17.0", "2")                       # 确认过了


def test_score_ignores_model_errors_and_needs_most_questions():
    rep = {"complete": True, "summary": {"total": 20, "valid": 18},
           "results": [{"id": f"m{i}", "passed": i < 15, "model_error": i >= 18} for i in range(20)]}
    s = ea.score(rep)
    assert (s["passed"], s["valid"], s["complete"], s["rate"]) == (15, 18, True, 0.833)
    assert s["failed"] == ["m15", "m16", "m17"]
    rep["summary"]["valid"] = 10
    assert ea.score(rep)["complete"] is False


def fake_state(tmp_path, idle=3600.0):
    return SimpleNamespace(busy=False, eval_status={"running": False}, improve_status={"running": False},
                           reviewing=False, sorting_core=False, idle_for=lambda: idle,
                           settings=SimpleNamespace(data_dir=tmp_path), memory_exam=None, lock=threading.RLock(),
                           eval_stop=threading.Event(), background_llm=None, gate=None)


def test_tick_waits_for_a_release_idle_time_and_a_free_model(tmp_path, monkeypatch):
    from yuandai import updates
    st = fake_state(tmp_path)
    assert ea.tick(st)["outcome"] == "off"                          # 测试里默认关着
    monkeypatch.setattr(ea, "AUTO", True)
    monkeypatch.setattr(updates, "running", lambda: "a1b2c3d")
    assert ea.tick(st)["outcome"] == "dev"                          # 从源码跑的开发版不考
    monkeypatch.setattr(updates, "running", lambda: "0.17.0")
    st.idle_for = lambda: 60.0
    assert ea.tick(st)["outcome"] == "idle"                         # 他刚说过话
    st.idle_for = lambda: 3600.0
    st.background_llm = Client("deepseek-chat")
    assert ea.tick(st)["outcome"] == "no_free_model"                # 只有付费的：不考
    assert ea.load_state(tmp_path)["skipped"] == "没有免费的云端模型"
    assert ea.tick(st)["outcome"] == "idle"                         # 三小时内不再试
    assert ea.load_state(tmp_path)["next_at"] > 0
    started = []
    monkeypatch.setattr(ea.threading, "Thread", lambda target, args, **k: SimpleNamespace(
        start=lambda: started.append(args)))
    ea.save_state(tmp_path, {})
    st.background_llm = Client("glm-4-flash:free")
    assert ea.tick(st)["outcome"] == "started" and st.eval_status["auto"] and started


def test_run_records_the_score_and_sends_it_to_the_cloud(tmp_path, monkeypatch):
    from yuandai import diagnostics, memory_exam
    st = fake_state(tmp_path)
    sent = []
    monkeypatch.setattr(diagnostics, "event", lambda t, **d: sent.append((t, d)) or True)
    rep = {"id": "e1", "suite": "memory", "started": 0.0, "complete": True, "aborted": "", "model": "x",
           "summary": {"total": 2, "valid": 2}, "results": [
               {"id": "m1", "passed": True, "model_error": False, "title": "a", "category": "c", "error": "",
                "checks": [], "tools": [], "model_calls": 1, "seconds": 1},
               {"id": "m2", "passed": False, "model_error": False, "title": "b", "category": "c", "error": "",
                "checks": [], "tools": [], "model_calls": 1, "seconds": 1}]}
    monkeypatch.setattr(memory_exam, "run_exam", lambda *a, **k: dict(rep))
    llm = ea.Tally(Client("glm-4-flash:free"))
    out = ea.run(st, {"tasks": [{}, {}]}, llm, "0.17.0", "2")
    assert out["rate"] == 0.5 and st.eval_status["running"] is False and st.eval_status["report_id"]
    (typ, data), = sent
    assert typ == "exam.memory" and data["passed"] == 1 and data["valid"] == 2 and data["exam_v"] == "2"
    assert data["failed"] == ["m2"] and data["complete"] is True
    assert ea.load_state(tmp_path)["runs"]["0.17.0|2"][0]["rate"] == 0.5 and ea.load_state(tmp_path)["next_at"] == 0
    rep.update(complete=False, summary={"total": 2, "valid": 0, "model_errors": 2})     # 额度用完了：明天再考
    sent.clear()
    ea.run(st, {"tasks": [{}, {}]}, llm, "0.17.1", "2")
    assert ea.load_state(tmp_path)["next_at"] > ea.time.time() + 20 * 3600
    (typ, data), = sent                                   # 没考成也说为什么（12-07：云端一条 exam.* 都没有）
    assert typ == "exam.skipped" and data["reason"] == "model_errors" and data["model_errors"] == 2
    assert data["release"] == "0.17.1" and data["total"] == 2
    sent.clear()
    ea.run(st, {"tasks": [{}, {}]}, llm, "0.17.1", "2")
    assert not sent                                       # 同一种原因一天只说一次


def test_why_the_exam_does_not_run_is_reported_once_a_day(tmp_path, monkeypatch):
    from yuandai import diagnostics, updates
    st = fake_state(tmp_path)
    sent = []
    monkeypatch.setattr(diagnostics, "event", lambda t, **d: sent.append((t, d)) or True)
    monkeypatch.setattr(ea, "AUTO", True)
    monkeypatch.setattr(updates, "running", lambda: "0.17.0")
    monkeypatch.setattr(ea, "_wait", {"since": 0.0, "max_idle": 0.0, "blocked": ea.Counter()})
    now = [1_000_000.0]
    monkeypatch.setattr(ea.time, "time", lambda: now[0])
    st.idle_for = lambda: 300.0
    assert ea.tick(st) == {"outcome": "idle"}
    st.busy = True
    assert ea.tick(st) == {"outcome": "idle", "blocked": "busy"}
    assert not sent                                       # 等了不到一天：不说
    now[0] += ea.SKIP_GAP + 1
    st.busy = False
    ea.tick(st)
    (typ, data), = sent
    assert typ == "exam.skipped" and data["reason"] == "not_idle" and data["max_idle_min"] == 5.0
    assert data["need_min"] == 20 and data["blocked"] == {"short_idle": 2, "busy": 1} and data["waited_h"] >= 24
    sent.clear()
    now[0] += 3600
    ea.tick(st)
    assert not sent                                       # 重新数起，一天后才再说
    st.idle_for = lambda: 3600.0
    st.background_llm = Client("deepseek-chat")
    assert ea.tick(st)["outcome"] == "no_free_model"
    assert [d["reason"] for _, d in sent] == ["no_free_model"]
    assert ea._wait["since"] == 0.0                       # 空闲到了：没空闲那一段清零


def test_the_real_exam_runs_through_the_free_route(tmp_path, monkeypatch):
    # 整条链：后台那条路（付费的 + 免费的）→ 只留免费的 → 记一下谁答的 → 真的记忆考试 → 满分
    from tests.test_memory_exam import Oracle
    from yuandai import diagnostics, memory_exam, routing

    exam = memory_exam.load_exam()

    class FreeOracle(Oracle):
        local, pool_free = False, False
        settings = Settings(base_url="https://open.bigmodel.cn/api/paas/v4", model="glm-4-flash", api_key="k")

    class Paid:
        local, pool_free = False, False
        settings = Settings(base_url="https://api.deepseek.com/v1", model="deepseek-chat", api_key="k")

        def chat(self, messages, tools=None):
            raise AssertionError("付费模型不该被叫到")

    st = fake_state(tmp_path)
    st.settings = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", max_steps=8, model="deepseek-chat",
                           verify=False)
    st.background_llm = routing.RoutedLLM([("deepseek-chat", Paid()), ("glm-4-flash", FreeOracle(exam))], kind="background")
    sent = []
    monkeypatch.setattr(diagnostics, "event", lambda t, **d: sent.append((t, d)) or True)
    monkeypatch.setattr(memory_exam.time, "sleep", lambda s: None)
    llm = ea.free_llm(st)
    out = ea.run(st, exam, llm, "0.17.0", str(exam["version"]))
    assert out["complete"] and out["passed"] == out["total"] == len(exam["tasks"])
    assert sent[0][1]["model"] == "glm-4-flash"
