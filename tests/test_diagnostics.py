"""程序自己出的错自动记下、发云端（diagnostics.py）：开发者自己查，不靠他一条一条报。"""
from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from yuandai import diagnostics as diag
from yuandai.pi_cloud import TaskShipper


def test_same_error_is_recorded_once_a_day_with_a_count(tmp_path):
    t = [1_800_000_000.0]
    p = diag.Problems(tmp_path / "diagnostics", clock=lambda: t[0])
    assert p.report("做项目", "KeyError: 'v12'", "Traceback ...") is True
    assert p.report("做项目", "KeyError: 'v12'", "Traceback ...") is False
    assert p.report("做项目", "TypeError: x() got 3 args") is True
    p.flush()
    tid = p.store.list()[0]["task_id"]
    events = p.store.events(tid)
    assert [e["type"] for e in events] == [diag.EVENT, diag.EVENT]
    assert events[0]["data"]["where"] == "做项目" and events[0]["data"]["detail"] == "Traceback ..."
    assert sorted(p.store.meta(tid)["counts"].values()) == [1, 2]
    assert p.recent()[0]["message"].startswith("TypeError")
    t[0] += 86400                                   # 第二天另起一条
    assert p.report("做项目", "KeyError: 'v12'") is True
    assert len(p.store.list()) == 2
    # 重开远黛：接着今天那条记，序号不断
    again = diag.Problems(tmp_path / "diagnostics", clock=lambda: t[0])
    assert again.report("做项目", "KeyError: 'v12'") is False
    assert again.report("房间", "ValueError: bad") is True
    tid2 = f"problems-{again._today()}"
    assert [e["seq"] for e in again.store.events(tid2)] == [1, 2]


def test_numbers_do_not_make_a_new_kind_of_error():
    assert diag.signature("GET /api/tasks/#", "KeyError: 't20261202-1'") == diag.signature("GET /api/tasks/#", "KeyError: 't20261203-9'")
    assert diag.signature("a", "x") != diag.signature("b", "x")


def test_problems_ship_to_the_cloud_with_their_own_source(tmp_path):
    p = diag.Problems(tmp_path / "diagnostics")
    p.report("检查更新", "OSError: git not found", "tb")
    sent = []

    class Client:
        def rpc(self, fn, **args):
            sent.append(args)
            return {"stored": len(args["events"])}

    shipper = TaskShipper(tmp_path, lambda: [(p.store, diag.SOURCE)])
    assert shipper.ship(Client()) == 1
    assert sent[0]["task_id"].startswith("problems-") and sent[0]["meta"]["source"] == "program"
    assert sent[0]["events"][0]["type"] == "program.error"


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_thread_crashes_and_handled_errors_are_recorded(tmp_path):
    p = diag.Problems(tmp_path / "diagnostics")
    diag.install(p)

    def boom():
        raise RuntimeError("后台线程坏了")
    th = threading.Thread(target=boom, name="yuandai-mind")
    th.start()
    th.join()
    assert any("后台线程坏了" in x["message"] for x in p.recent())

    try:
        raise ValueError("循环里出错")
    except ValueError:
        diag.report_exc("做项目", echo=False)
    assert any(x["where"] == "做项目" for x in p.recent())


def test_server_records_500s_and_page_script_errors(tmp_path):
    from yuandai.server import AppState, create_app
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    app = create_app(state)

    @app.get("/api/boom/{n}")
    def boom(n: int):
        raise KeyError(f"v{n}")

    c = TestClient(app, base_url="http://127.0.0.1:8765", raise_server_exceptions=False)
    assert c.get("/api/boom/12").status_code == 500
    assert c.get("/api/boom/13").status_code == 500           # 同一个接口、同一种错：算一种
    r = c.post("/api/problem", json={"where": "脚本 app.js:120", "message": "TypeError: x is undefined", "stack": "at f"})
    assert r.json() == {"ok": True}
    got = state.problems.recent()
    assert [x["where"] for x in got] == ["网页 脚本 app.js:120", "GET /api/boom/#"]
    assert got[1]["count"] == 2 and "KeyError" in got[1]["message"]
    stores = state._cloud_task_stores()
    assert (state.problems.store, "program") in stores
    synthetic = "sk-" + "a" * 40
    c.post("/api/problem", json={"where": "page", "message": "x" * 994 + " " + synthetic})
    assert "sk-" not in state.problems.recent()[0]["message"]


def test_local_voice_and_brain_engine_failures_reach_the_cloud_record(tmp_path, monkeypatch):
    """本机朗读 / 本机大脑开不起来：原因和引擎最后写的几行记下来（以前只在设置页上，他说“声音模型加载不了”时云端什么都没有）。"""
    from types import SimpleNamespace

    from yuandai import local_brain as lb
    from yuandai.server import AppState

    p = diag.Problems(tmp_path / "diagnostics")
    monkeypatch.setattr(diag, "PROBLEMS", p)
    tts = SimpleNamespace(error="朗读引擎退出了：ggml_vulkan: device lost", want="voxcpm2", remote_on=lambda: False,
                          log_tail=lambda n: "load_model: loading...\nggml_vulkan: device lost", engine=lambda: "E:/b12844/llama-server.exe")
    brain = SimpleNamespace(status=lb.READY, error="", log_tail=lambda n: "", engine_path=lambda: None, model={})
    st = SimpleNamespace(tts=tts, brain=brain)
    AppState.report_engines(st)
    AppState.report_engines(st)                                  # 同一个原因：每隔几秒看一次也只记一次
    rec = p.recent()
    assert len(rec) == 1 and rec[0]["where"] == "本机朗读" and "device lost" in rec[0]["message"]
    assert "ggml_vulkan" in rec[0]["detail"] and "b12844" in rec[0]["detail"] and "Python " in rec[0]["detail"]
    brain.status, brain.error = lb.FAILED, "引擎启动不了：[WinError 5] 拒绝访问"
    tts.error = ""
    AppState.report_engines(st)
    assert [r["where"] for r in p.recent()] == ["本机大脑", "本机朗读"]


def test_machine_snapshot_is_recorded_when_it_changes_and_refreshed_twice_a_day(tmp_path):
    t = [1_800_000_000.0]
    p = diag.Problems(tmp_path / "diagnostics", clock=lambda: t[0])
    assert p.snapshot("brain", {"status": "ready", "write": 31.2}, key="ready") is True
    t[0] += 60
    assert p.snapshot("brain", {"status": "ready", "write": 30.9}, key="ready") is False      # 没变
    assert p.snapshot("brain", {"status": "failed"}, key="failed") is False                   # 变了但刚记过
    t[0] += diag.SNAP_EVERY
    assert p.snapshot("brain", {"status": "failed"}, key="failed") is True
    t[0] += diag.SNAP_REFRESH
    assert p.snapshot("brain", {"status": "failed"}, key="failed") is True                    # 没变也隔几小时记一份
    events = p.store.events(p.store.list()[0]["task_id"])
    assert [e["type"] for e in events] == ["machine.brain"] * 3
    assert events[0]["data"]["write"] == 31.2 and "version" in events[0]["data"]
    assert p.recent() == []                                                                   # 不算程序出错


def test_brain_report_carries_whether_her_voice_holds_the_card(tmp_path, monkeypatch):
    """他要把语音腾出来试本机大脑（2026-12-02）：发的情况里带着朗读用的是 Edge / 本机 / 服务器、占多少显存。"""
    from types import SimpleNamespace

    from yuandai.server import AppState

    p = diag.Problems(tmp_path / "diagnostics")
    monkeypatch.setattr(diag, "PROBLEMS", p)
    brain = SimpleNamespace(snapshot=lambda: ({"status": "ready", "model": {"path": "a.gguf"}}, "k"))
    tts = SimpleNamespace(remote_on=lambda: False, alive=lambda: True, running="voxcpm2")
    st = SimpleNamespace(brain=brain, tts=tts, local_path=tmp_path / "settings.local.yaml", MACHINE_EVERY=600.0,
                         tts_want=lambda: "voxcpm2", tts_reserve=lambda: 4400)
    assert AppState.report_machine(st) is True
    assert AppState.report_machine(st) is False                         # 十分钟内不再整理
    ev = p.store.events(p.store.list()[0]["task_id"])[-1]
    assert ev["type"] == "machine.brain"
    assert ev["data"]["voice"] == {"tts": "local", "local_want": "voxcpm2", "reserve_mib": 4400, "remote": False,
                                   "local_running": True}


def test_diagnostics_redacts_recognized_secrets_before_truncation(tmp_path):
    p = diag.Problems(tmp_path / "diagnostics")
    synthetic = "sk-" + "a" * 40
    p.report("x" * 194 + " " + synthetic, "x" * 994 + " " + synthetic,
             synthetic + " " + "x" * 3994)
    event = p.store.events(p.store.list()[0]["task_id"])[0]["data"]
    for field in ("where", "message", "detail"):
        assert "sk-" not in event[field]
        assert "a" * 12 not in event[field]
