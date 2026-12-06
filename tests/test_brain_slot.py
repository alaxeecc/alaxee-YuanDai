"""本机大脑的聊天存档（brain_slot.py）+ 不急的后台的事等他停下来（models.wait_for_foreground）。

12-06：他的电脑上每句话第一次问模型都要把 3.6 万个词从头读一遍（约 5 分钟），因为检查、整理记忆这些事把聊天那段挤掉了。
"""
from __future__ import annotations

import json
import threading
import time

import httpx
import pytest

from tests.test_local_brain import env, make, write_gguf  # noqa: F401 — env 是 fixture

from yuandai import brain_slot as bs
from yuandai import local_brain as lb
from yuandai import models as m
from yuandai.config import Settings
from yuandai.models import OpenAICompatibleClient


def chat_payload(n_turns: int = 30, extra: str = "") -> dict:
    msgs = [{"role": "system", "content": "你是远黛。" + "规矩" * 4000}]
    for i in range(n_turns):
        msgs += [{"role": "user", "content": f"第 {i} 句" + "话" * 300}, {"role": "assistant", "content": "好" * 300}]
    msgs.append({"role": "user", "content": "新的一句" + extra})
    return {"messages": msgs, "tools": [{"type": "function", "function": {"name": "read_file"}}]}


def side_payload(text: str = "整理记忆") -> dict:
    return {"messages": [{"role": "user", "content": text + "：" + "内容" * 500}]}


def engine(fail: dict | None = None):
    """假的引擎：记下存档 / 读回的请求。fail = {"save": 状态码, "restore": 状态码}。"""
    calls = []
    fail = fail or {}

    def handler(req: httpx.Request) -> httpx.Response:
        action = req.url.params.get("action")
        calls.append((req.url.path, action, json.loads(req.content or b"{}").get("filename")))
        code = fail.get(action, 200)
        if code != 200:
            return httpx.Response(code, json={"error": {"message": "slot save is not enabled"}})
        return httpx.Response(200, json={"id_slot": 0, "n_written": 123456} if action == "save"
                              else {"id_slot": 0, "n_read": 123456})
    t = httpx.MockTransport(handler)
    return calls, (lambda timeout: httpx.Client(transport=t, timeout=timeout))


TAG = {"model": "/models/q.gguf", "ctx": 49152, "kv": "q8_0", "mtp": False}


def test_chat_is_saved_before_side_work_and_restored_for_the_next_line(tmp_path):
    calls, http = engine()
    k = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)
    assert k.before(chat_payload(), chat=True) == ""                      # 第一次：引擎里还没有东西
    assert k.before(side_payload(), chat=False) == "saved"                # 后台的事要把聊天挤掉：先存
    assert calls == [("/slots/0", "save", k.file)]
    assert k.before(side_payload("过日子"), chat=False) == ""             # 引擎里已经不是聊天了：不用再存
    assert k.before(chat_payload(extra="，接着说"), chat=True) == "restored"   # 下一句：先读回来
    assert calls[-1] == ("/slots/0", "restore", k.file)
    assert k.before(chat_payload(extra="，接着说") | {"messages": chat_payload(extra="，接着说")["messages"]
                                                      + [{"role": "assistant", "content": "嗯"}]}, chat=True) == ""
    assert len(calls) == 2 and k.status()["saves"] == 1 and k.status()["restores"] == 1


def test_short_chats_and_chat_steps_that_extend_the_same_talk_are_not_saved(tmp_path):
    calls, http = engine()
    k = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)
    small = {"messages": [{"role": "system", "content": "你是远黛。"}, {"role": "user", "content": "在吗"}]}
    k.before(small, chat=True)
    assert k.before(side_payload(), chat=False) == ""                     # 很短：重读也快，不写硬盘
    k.before(chat_payload(), chat=True)
    p2 = chat_payload()
    p2["messages"] = p2["messages"] + [{"role": "assistant", "content": "调工具"}, {"role": "tool", "content": "结果"}]
    assert k.before(p2, chat=True) == ""                                  # 同一段接着往下：不存
    assert calls == []


def test_a_saved_chat_is_not_written_again_when_nothing_changed(tmp_path):
    calls, http = engine()
    k = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)
    k.before(chat_payload(), chat=True)
    k.before(side_payload(), chat=False)
    k.before(chat_payload(), chat=True)                                   # 同一段：读回来
    k.before(side_payload("检查"), chat=False)                            # 又要被挤掉，但存的就是这段：不再写一遍
    assert [c[1] for c in calls] == ["save", "restore"]


def test_when_the_engine_cannot_save_she_stops_trying_and_nothing_breaks(tmp_path):
    calls, http = engine({"save": 501})
    k = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)
    k.before(chat_payload(), chat=True)
    assert k.before(side_payload(), chat=False) == ""
    assert k.status()["on"] is False and "501" in k.status()["off"]
    k.before(chat_payload(), chat=True)
    k.before(side_payload(), chat=False)
    assert len(calls) == 1                                                # 这次启动不再试


def test_a_broken_snapshot_is_dropped(tmp_path):
    calls, http = engine({"restore": 400})
    k = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)
    (tmp_path / k.file).write_bytes(b"x")
    k.before(chat_payload(), chat=True)
    k.before(side_payload(), chat=False)
    assert k.before(chat_payload(), chat=True) == ""                      # 读不回来：这句照旧从头读
    assert k.snap is None and not (tmp_path / k.meta).exists() and not (tmp_path / k.file).exists()


def test_snapshot_survives_an_engine_restart_with_the_same_model_only(tmp_path):
    calls, http = engine()
    k = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)
    k.before(chat_payload(), chat=True)
    k.before(side_payload(), chat=False)
    (tmp_path / k.file).write_bytes(b"state")                             # 真的引擎会写这个文件
    again = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)   # 重开：同一个模型、同样长的上下文
    assert again.before(chat_payload(extra="。"), chat=True) == "restored"
    other = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG | {"model": "/models/other.gguf"})
    assert other.snap is None and other.file != k.file
    assert other.before(chat_payload(extra="。"), chat=True) == ""        # 换了模型：别的模型的存档不读


def test_the_chat_is_saved_before_the_engine_stops_and_read_back_after(tmp_path):
    """12-06：每句第一次还要读 5 分钟，都是引擎刚重开的第一句（远黛更新、试设置、上下文开大……）。关引擎前先存。"""
    calls, http = engine()
    k = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)
    k.before(chat_payload(), chat=True)
    assert k.before_stop() is True and [c[1] for c in calls] == ["save"]
    assert k.before_stop() is False                                       # 存过了：不再写
    (tmp_path / k.file).write_bytes(b"state")
    again = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)
    assert again.before(chat_payload(extra="，接着说"), chat=True) == "restored"
    side = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)
    side.before(side_payload(), chat=False)
    assert side.before_stop() is False                                    # 引擎里是后台的事：不存
    short = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path / "s", http, TAG)
    short.before({"messages": [{"role": "user", "content": "在吗"}]}, chat=True)
    assert short.before_stop() is False                                   # 很短：重读也快


def test_trying_other_settings_or_a_bigger_context_keeps_the_chat_snapshot(tmp_path):
    calls, http = engine()
    k = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)
    k.before(chat_payload(), chat=True)
    k.before_stop()
    (tmp_path / k.file).write_bytes(b"state")
    trial = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG | {"kv": "f16"})   # 他走开时试别的设置
    assert trial.snap is None and (tmp_path / k.file).exists()            # 原来那份留着
    bigger = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG | {"ctx": 65536})  # 上下文开大了
    assert bigger.before(chat_payload(extra="。"), chat=True) == "restored"
    smaller = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG | {"ctx": 16384})
    assert smaller.snap is None                                           # 开小了：读回放不下，不读


def test_only_the_last_two_snapshots_stay_on_disk(tmp_path):
    calls, http = engine()
    names = []
    for i, model in enumerate(["/m/a.gguf", "/m/b.gguf", "/m/c.gguf"]):
        k = bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG | {"model": model})
        k.before(chat_payload(), chat=True)
        (tmp_path / k.file).write_bytes(b"state")
        k.before_stop()
        names.append(k.meta)
        time.sleep(0.02)
    left = sorted(p.name for p in tmp_path.glob("yd-chat-*.json"))
    assert left == sorted(names[1:]) and not (tmp_path / names[0].replace(".json", ".bin")).exists()


def test_the_old_single_snapshot_file_is_cleaned_up(tmp_path):
    (tmp_path / bs.FILE).write_bytes(b"old")
    (tmp_path / bs.META).write_text("{}", encoding="utf-8")
    calls, http = engine()
    bs.SlotKeeper("http://127.0.0.1:8091", tmp_path, http, TAG)
    assert not (tmp_path / bs.FILE).exists() and not (tmp_path / bs.META).exists()


def test_the_brain_saves_the_chat_when_it_stops_but_not_while_she_answers(env):  # noqa: F811
    write_gguf(env["model"], mtp=False)
    b, holder, _ = make(env)
    b.tick()
    assert b.status == lb.READY and b.proc is not None and b.proc.poll() is None
    saved = []

    class Keeper:
        def before_stop(self):
            saved.append(1)
            return True
    b._keeper = Keeper()
    holder["busy"] = True
    b._keep_chat_before_stop()
    assert saved == []                                                    # 她正在回答：引擎忙着，不存
    holder["busy"] = False
    b.stop()
    assert saved == [1] and b._keeper is None
    b.stop()                                                              # 已经关了：没什么可存
    assert saved == [1]


def test_engine_flags_only_with_one_slot_and_ram_cache_off_when_the_model_spills(env, monkeypatch):  # noqa: F811
    write_gguf(env["model"], mtp=False)
    b, _, _ = make(env)
    caps = lb.parse_caps("--fit-ctx N --kv-unified --cache-reuse N --slot-save-path PATH --cache-ram N")
    monkeypatch.setattr(b, "caps", lambda: caps)
    one = lb.Profile(parallel=1)
    monkeypatch.setattr(b, "too_slow", lambda: True)
    monkeypatch.setattr(b, "spills", lambda: False)
    cmd = b.command(one)
    assert cmd[cmd.index("--slot-save-path") + 1] == str(b.slot_dir()) and "--cache-ram" not in cmd
    monkeypatch.setattr(b, "spills", lambda: True)
    cmd = b.command(one)
    assert cmd[cmd.index("--cache-ram") + 1] == "0"                       # 模型挤在内存里：内存留给模型
    monkeypatch.setattr(b, "too_slow", lambda: False)
    assert "--slot-save-path" not in b.command(lb.Profile(parallel=2))    # 两路：聊天和后台各占一路，不会互相挤
    monkeypatch.setattr(b, "caps", lambda: lb.parse_caps("--fit-ctx N --cache-reuse N"))
    monkeypatch.setattr(b, "too_slow", lambda: True)
    assert "--slot-save-path" not in b.command(one)                       # 引擎太老：不认就不加


def test_requests_tell_the_keeper_whether_they_are_the_chat(monkeypatch):
    seen = []
    monkeypatch.setattr(m, "slot_keeper", lambda payload, chat: seen.append(chat) or "")

    def handler(req):
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    c = OpenAICompatibleClient(Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x"),
                               transport=httpx.MockTransport(handler))
    c.chat([{"role": "user", "content": "整理记忆"}])                      # 后台、检查：不是聊天那段
    m.with_progress(lambda *a: None, lambda: c.chat([{"role": "user", "content": "聊天"}]))   # agent 主循环问的
    m.fresh(lambda: c.chat([{"role": "user", "content": "重问"}]))         # 不用缓存的重问：不碰存档
    other = OpenAICompatibleClient(Settings(base_url="http://127.0.0.1:1234/v1", model="qwen", api_key="x"),
                                   transport=httpx.MockTransport(handler))
    other.chat([{"role": "user", "content": "别的本机模型"}])
    assert seen == [False, True]


def test_unhurried_background_work_waits_until_he_has_been_quiet(monkeypatch):
    from yuandai.usage import as_purpose
    monkeypatch.setattr(m, "QUIET", 0.6)
    sent = []

    def handler(req):
        sent.append((json.loads(req.content)["messages"][0]["content"], time.monotonic()))
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    c = OpenAICompatibleClient(Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x"),
                               transport=httpx.MockTransport(handler))
    m.foreground_turn(lambda: None)                                       # 他刚说完一句
    done = time.monotonic()
    t = threading.Thread(target=lambda: as_purpose("到点说的话", lambda: c.chat([{"role": "user", "content": "提醒"}])))
    t.start()
    as_purpose("整理记忆", lambda: c.chat([{"role": "user", "content": "整理"}]))
    t.join()
    by = dict(sent)
    assert by["提醒"] - done < 0.4                                         # 到点提醒是他等着的：不等
    assert by["整理"] - done >= 0.55                                       # 整理记忆：等他停下来一阵子


def test_a_big_reread_with_an_unchanged_prompt_is_reported_as_evicted(env):  # noqa: F811
    write_gguf(env["model"], mtp=False)
    b, _, _ = make(env)
    b.tick()
    b._cold = False
    b._acc = {"read_n": 0, "read_ms": 0.0, "write_n": 0, "write_ms": 0.0, "cache_n": 0, "calls": 0}
    b.note_timings({"prompt_n": 36000, "prompt_ms": 318000, "predicted_n": 200, "predicted_ms": 16000,
                    "cache_n": 0, "changed": ""})
    b.note_turn(335.0)
    rr = b._state["live"][b._live_key(b.model["path"])]["rereads"]
    assert rr[-1][0] == "evicted" and "挤掉" in lb.reread_text(1, {"evicted": 1})


@pytest.mark.parametrize("a,b,n", [(["ab", "cd"], ["ab", "cx"], 3), (None, ["x"], 0), (["ab"], ["ab", "c"], 2)])
def test_common_counts_shared_leading_chars(a, b, n):
    assert bs.common(a, b) == n


def test_the_slot_folder_exists_before_the_engine_is_told_about_it(env, monkeypatch):  # noqa: F811
    # 12-06：引擎要求 --slot-save-path 是已有的文件夹，没建就直接退出；一路的设置全起不来，退到“基本参数”只开 16K，
    # 她一次 3 万多个词的事全被拒
    write_gguf(env["model"], mtp=False)
    b, _, _ = make(env)
    monkeypatch.setattr(b, "caps", lambda: lb.parse_caps("--fit-ctx N --cache-reuse N --slot-save-path PATH"))
    monkeypatch.setattr(b, "too_slow", lambda: True)
    assert not b.slot_dir().exists()
    cmd = b.command(lb.Profile(parallel=1))
    assert "--slot-save-path" in cmd and b.slot_dir().is_dir()
