"""Replay the two UI calls against real FastAPI routes and fake media callbacks."""
import asyncio
import io
import json
import sys
import threading
import time
import wave
from pathlib import Path
from types import SimpleNamespace as NS

import httpx
import pytest
from yuandai import server
from test_later import env  # noqa: F401


def _stub_pcm_to_wav(pcm: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def _wire_env(env, monkeypatch, handler_cls, run_call=None):
    st, app = env
    started, closed, traces, patches = [], [], [], []

    async def default_run(connection, *args, **kw):
        started.append(connection.pc_id)

    class _Handler(handler_cls):
        async def handle_patch_request(self, req):
            patches.append(req)
            return None

    monkeypatch.setitem(sys.modules, "pipecat.transports.smallwebrtc.request_handler",
                        NS(SmallWebRTCRequest=NS, SmallWebRTCRequestHandler=_Handler,
                           IceCandidate=NS, SmallWebRTCPatchRequest=NS))
    monkeypatch.setitem(sys.modules, "yuandai.voice_pipeline",
                        NS(run_call=run_call or default_run, watch_connection=lambda *a: None,
                           Brain=NS, BrainBusy=RuntimeError, pcm_to_wav=_stub_pcm_to_wav,
                           clean_transcript=lambda s: (s, False)))
    monkeypatch.setattr(st, "voice_used", lambda: None)
    monkeypatch.setattr(st, "world_active", lambda: None)
    monkeypatch.setattr(st, "env_values", lambda: {})
    vc = server.vc
    monkeypatch.setattr(vc.VoiceSettings, "from_local", lambda v: NS(stt="stub", tts="stub", to_local=lambda: {}))
    from yuandai import local_stt
    monkeypatch.setattr(local_stt, "status", lambda *a: {})
    for key, action in dict(
        installed=lambda: {"installed": True},
        resolve=lambda *a: {"stt": {"name": "stub"}, "tts": {"name": "stub", "voice": "stub"}},
        for_call=lambda *a: {},
        voices_for=lambda *a: [],
        problems=lambda r: [],
        sdp_candidates=lambda s: s == "ok",
        runtime_versions=lambda: "stub",
        ice_summary=lambda *a: "stub",
        no_address_reason=lambda: "stub",
    ).items():
        monkeypatch.setattr(vc, key, action)
    monkeypatch.setattr(server.diag, "report", lambda *a, **k: traces.append(("report", a, k)))
    monkeypatch.setattr(server.diag, "event", lambda k, **kw: traces.append(("event", k, kw)))
    return st, app, started, closed, traces, patches


def _load_wire_calls():
    calls = json.loads(Path(__file__).with_name("voice_wire.json").read_text("utf8"))
    assert len(calls) == 6
    dial_a, offer_a, end_a, dial_b, offer_b, leave_b = calls
    assert [dial_a["method"], dial_b["method"]] == ["GET", "GET"]
    assert [dial_a["headers"], dial_b["headers"]] == [{"X-Voice-Dial": "1"}, {"X-Voice-Dial": "1"}]
    assert [offer_a["body"]["sdp"], offer_b["body"]["sdp"]] == ["mic-1", "mic-2"]
    assert [offer_a["body"]["call_id"], end_a["body"]["call_id"]] == ["ticket-1", "ticket-1"]
    assert [offer_b["body"]["call_id"], leave_b["body"]["call_id"]] == ["ticket-2", "ticket-2"]
    return dial_a, offer_a, end_a, dial_b, offer_b, leave_b


@pytest.mark.parametrize(
    "ordering",
    ["control", "late-offer", "late-hangup", "late-callback", "late-bad-answer", "pagehide", "pagehide-beacon"],
)
def test_voice_order(ordering, env, monkeypatch):
    dial_a, offer_a, end_a, dial_b, offer_b, leave_b = _load_wire_calls()
    active, entered, resume = set(), asyncio.Event(), asyncio.Event()
    conn_done = {}
    issued_tickets = []

    started = []

    async def hold_call(connection, *args, **kw):
        started.append(connection.pc_id)
        await conn_done.setdefault(connection.pc_id, asyncio.Event()).wait()

    class Handler:
        def __init__(self):
            self._pcs_map = {}

        async def close(self):
            for key in list(self._pcs_map):
                conn_done.setdefault(key, asyncio.Event()).set()
                closed.append(key)
            active.difference_update(self._pcs_map)
            self._pcs_map.clear()

        async def handle_web_request(self, req, callback):
            key = req.sdp
            if key == "mic-1" and ordering in ("late-callback", "late-bad-answer"):
                entered.set()
                await asyncio.wait_for(resume.wait(), 4)
            conn = NS(pc_id=key)
            self._pcs_map[key] = conn
            active.add(key)
            await callback(conn)
            invalid = key == "mic-1" and ordering == "late-bad-answer"
            return dict(type="answer", sdp="bad" if invalid else "ok", pc_id=key)

    st, app, _, closed, traces, _ = _wire_env(env, monkeypatch, Handler, run_call=hold_call)

    async def exercise():
        addr = "http://127.0.0.1:8765"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=addr, headers={"Origin": addr}
        ) as client:
            async def dial(req, expected_issued=None):
                assert req["method"] == "GET"
                r = await client.request(req["method"], req["path"], headers=req.get("headers"))
                assert r.status_code == 200, (req["path"], r.status_code, r.text[:200])
                await asyncio.sleep(0)
                data = r.json()
                ticket = data.get("call_id")
                assert isinstance(ticket, str) and len(ticket) >= 16
                if expected_issued is not None:
                    assert ticket != expected_issued
                issued_tickets.append(ticket)
                return ticket

            async def send(req, status=(200,), ticket=None):
                assert req["method"] != "GET"
                body = dict(req["body"])
                if ticket is not None:
                    body["call_id"] = ticket
                r = await client.request(req["method"], req["path"], json=body)
                assert r.status_code in status, (req["path"], r.status_code, r.text[:200])
                await asyncio.sleep(0)
                return r.json()

            async def send_beacon(req, ticket):
                raw = json.dumps({**req["body"], "call_id": ticket}).encode("utf-8")
                r = await client.post(
                    req["path"],
                    content=raw,
                    headers={"Content-Type": "application/json", "Origin": addr},
                )
                assert r.status_code == 200, (req["path"], r.status_code, r.text[:200])
                await asyncio.sleep(0)
                return r.json()

            try:
                if ordering == "late-offer":
                    t1 = await dial(dial_a)
                    end_res = await send(end_a, ticket=t1)
                    assert end_res["ok"] is True and end_res["working"] is False
                    t2 = await dial(dial_b, expected_issued=t1)
                    await send(offer_b, ticket=t2)
                    stale = await send(offer_a, status=(409,), ticket=t1)
                    assert "失效" in stale.get("detail", "")
                elif ordering == "late-hangup":
                    t1 = await dial(dial_a)
                    await send(offer_a, ticket=t1)
                    t2 = await dial(dial_b, expected_issued=t1)
                    await send(offer_b, ticket=t2)
                    stale = await send(end_a, ticket=t1)
                    assert stale["ok"] is True and stale["working"] is False
                elif ordering in ("late-callback", "late-bad-answer"):
                    t1 = await dial(dial_a)
                    first = asyncio.create_task(send(offer_a, status=(409,), ticket=t1))
                    try:
                        await asyncio.wait_for(entered.wait(), 2)
                        assert st.in_call()
                        await send(end_a, ticket=t1)
                        t2 = await dial(dial_b, expected_issued=t1)
                        await send(offer_b, ticket=t2)
                    finally:
                        resume.set()
                        await first
                else:
                    t1 = await dial(dial_a)
                    await send(offer_a, ticket=t1)
                    ended = await send(end_a, ticket=t1)
                    assert ended["ok"] is True and not active and not st.in_call()
                    t2 = await dial(dial_b, expected_issued=t1)
                    await send(offer_b, ticket=t2)
                    if ordering == "pagehide":
                        await send(leave_b, ticket=t2)
                    elif ordering == "pagehide-beacon":
                        stale = await send_beacon(end_a, t1)
                        assert stale["working"] is False and active == {"mic-2"}
                        await send_beacon(leave_b, t2)
                expected = ["mic-1", "mic-2"] if ordering in ("late-hangup", "control", "pagehide", "pagehide-beacon") else ["mic-2"]
                should_close_in_flow = ordering in ("pagehide", "pagehide-beacon")
                assert (active, started, closed.count("mic-2")) == (
                    set() if should_close_in_flow else {"mic-2"},
                    expected,
                    int(should_close_in_flow),
                )
                if ordering in ("late-callback", "late-bad-answer"):
                    assert closed == ["mic-1"]
                    assert not any(k == "report" for k, *_ in traces)
                if active:
                    assert st.in_call()
                    await send(leave_b, ticket=issued_tickets[-1])
                    assert not active and not st.in_call()
                await asyncio.gather(*getattr(app.state, "voice_tasks", ()))
            finally:
                tasks = list(getattr(app.state, "voice_tasks", ()))
                for task in tasks:
                    if not task.done():
                        task.cancel()
                if tasks:
                    await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(exercise())


def test_voice_call_contract_and_negative_controls(env, monkeypatch):
    """Contract & negative controls: no dial on plain GET, earlier dial expiry, wake busy block,
    renegotiation & PATCH ICE ownership/404/409, legacy compatibility, retired guard & checkup redaction."""
    entered, resume = asyncio.Event(), asyncio.Event()
    reneg_entered, reneg_release = asyncio.Event(), asyncio.Event()
    block_first = {"on": True}

    class Handler:
        def __init__(self):
            self._pcs_map = {}
            self.closed = 0

        async def close(self):
            self.closed += 1
            self._pcs_map.clear()

        async def handle_web_request(self, req, callback):
            if block_first["on"] and req.sdp == "hold-1":
                block_first["on"] = False
                entered.set()
                await asyncio.wait_for(resume.wait(), 4)
            if req.pc_id is not None:
                # Pipecat 复用连接时不再调用新连接的回调。
                assert req.pc_id in self._pcs_map and not req.restart_pc
                reneg_entered.set()
                await asyncio.wait_for(reneg_release.wait(), 4)
                return dict(type="answer", sdp="reneg-ok", pc_id=req.pc_id)
            key = req.sdp
            conn = NS(pc_id=key)
            self._pcs_map[key] = conn
            await callback(conn)
            return dict(type="answer", sdp=f"v=0\r\na=candidate:1 1 udp 2122260223 192.0.2.2 54321 typ host\r\npc_id={key}", pc_id=key)

        async def handle_patch_request(self, req):
            patches.append(req)

    call_live = asyncio.Event()

    def run_call(connection, resolved, brain, observer=None, audio_observer=None, **kw):
        return call_live.wait()

    st, app, started, closed, traces, patches = _wire_env(env, monkeypatch, Handler, run_call=run_call)
    monkeypatch.setattr(server.vc, "sdp_candidates", lambda s: bool(s) and s != "bad")
    from yuandai import local_stt, wake as wake_mod
    monkeypatch.setattr(server.vc.VoiceSettings, "from_local",
                        lambda v: NS(stt="stub", tts="stub", wake=True, to_local=lambda: {}))
    monkeypatch.setattr(local_stt, "available", lambda: False)
    monkeypatch.setattr(wake_mod, "available", lambda: True)
    monkeypatch.setattr(wake_mod, "ready", lambda data_dir: True)
    wake_spots = []
    monkeypatch.setattr(wake_mod, "spot", lambda *a, **k: wake_spots.append(1) or {"name": "远黛", "start": 0.0, "end": 0.2})
    pcm = b"\x00\x00" * 8000  # 16000 bytes = 0.5s @ 16kHz s16le (within wake.MIN_BYTES..MAX_BYTES)

    async def exercise():
        addr = "http://127.0.0.1:8765"
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=addr, headers={"Origin": addr}
            ) as client:
                async def dial():
                    r = await client.get("/api/voice", headers={"X-Voice-Dial": "1"})
                    assert r.status_code == 200
                    return r.json()["call_id"]

                # 1) Plain GET /api/voice does not issue call_id; idle wake positive control succeeds
                plain = (await client.get("/api/voice")).json()
                assert "call_id" not in plain
                assert not st.in_call()
                w_idle = await client.post("/api/voice/wake", content=pcm)
                assert w_idle.status_code == 200 and w_idle.json()["wake"] is True and w_idle.json()["name"] == "远黛"
                assert len(wake_spots) == 1

                # 2) Earlier unused dial expires when a later dial offers
                t_old = await dial()
                t_cur = await dial()
                first = asyncio.create_task(client.post(
                    "/api/voice/offer",
                    json={"sdp": "hold-1", "type": "offer", "first": "", "call_id": t_cur},
                ))
                try:
                    await asyncio.wait_for(entered.wait(), 2)
                    # 3) Busy during negotiation blocks /api/voice/wake
                    assert st.in_call()
                    w_neg = (await client.post("/api/voice/wake", content=pcm)).json()
                    assert w_neg == {"wake": False} and len(wake_spots) == 1
                finally:
                    resume.set()
                ans = await first
                assert ans.status_code == 200, ans.text
                pc_id = ans.json()["pc_id"]
                # Still blocks wake once established
                assert (await client.post("/api/voice/wake", content=pcm)).json() == {"wake": False}
                assert len(wake_spots) == 1

                # Expired earlier dial cannot offer or hang up current call
                assert (await client.post(
                    "/api/voice/offer",
                    json={"sdp": "old-sdp", "type": "offer", "first": "", "call_id": t_old},
                )).status_code == 409
                assert (await client.post("/api/voice/hangup", json={"by": "button", "call_id": t_old})).json()["working"] is False
                assert st.in_call()

                # 4) Legacy requests cannot hijack or hang up a ticketed call
                assert (await client.post(
                    "/api/voice/offer",
                    json={"sdp": "legacy-sdp", "type": "offer", "first": ""},
                )).status_code == 409
                assert (await client.post("/api/voice/hangup", json={"by": "button"})).json()["working"] is False
                assert st.in_call()

                # 5) PATCH /api/voice/offer (ICE) ownership checks: wrong ticket / wrong pc_id -> 404; valid -> 200
                cand = [{"candidate": "a=candidate:1 1 udp 2122260223 192.0.2.1 54321 typ host", "sdp_mid": "0", "sdp_mline_index": 0}]
                assert (await client.patch("/api/voice/offer", json={"call_id": t_old, "pc_id": pc_id, "candidates": cand})).status_code == 404
                assert (await client.patch("/api/voice/offer", json={"call_id": "wrong-ticket", "pc_id": pc_id, "candidates": cand})).status_code == 404
                assert (await client.patch("/api/voice/offer", json={"call_id": t_cur, "pc_id": "unknown-pc", "candidates": cand})).status_code == 404
                assert not patches
                ok_patch = await client.patch("/api/voice/offer", json={"call_id": t_cur, "pc_id": pc_id, "candidates": cand})
                assert ok_patch.status_code == 200 and ok_patch.json() == {"ok": True}
                assert len(patches) == 1 and patches[0].pc_id == pc_id and len(patches[0].candidates) == 1

                # 6) Renegotiation (pc_id) checks: wrong ticket/pc_id -> 404; concurrent renegotiation -> 409
                assert (await client.post("/api/voice/offer", json={
                    "sdp": "reneg-bad-1", "type": "offer", "pc_id": pc_id, "restart_pc": True, "call_id": "wrong-ticket",
                })).status_code == 404
                assert (await client.post("/api/voice/offer", json={
                    "sdp": "reneg-bad-2", "type": "offer", "pc_id": "unknown-pc", "restart_pc": True, "call_id": t_cur,
                })).status_code == 404
                # 别的通话号不能接管已有连接。
                other = await dial()
                r_conflict = await client.post("/api/voice/offer", json={
                    "sdp": "reneg-dup", "type": "offer", "pc_id": pc_id, "restart_pc": True, "call_id": other,
                })
                assert r_conflict.status_code == 404
                current = st.in_call.__self__.current
                brain = current.brain
                conn = current.handler._pcs_map[pc_id]
                body = {"call_id": t_cur, "pc_id": pc_id, "type": "offer", "sdp": "reneg"}
                restart = await client.post("/api/voice/offer", json={**body, "restart_pc": True})
                assert restart.status_code == 409 and not reneg_entered.is_set()
                reneg = asyncio.create_task(client.post("/api/voice/offer", json=body))
                try:
                    await asyncio.wait_for(reneg_entered.wait(), 2)
                    duplicate = await client.post("/api/voice/offer", json=body)
                    assert duplicate.status_code == 409 and current.negotiating
                finally:
                    reneg_release.set()
                again = await reneg
                assert again.status_code == 200 and again.json()["pc_id"] == pc_id
                assert st.in_call.__self__.current is current and current.brain is brain
                assert not current.negotiating and current.handler._pcs_map[pc_id] is conn
                assert len(app.state.voice_tasks) == 1 and not current.handler.closed

                # 7) Hang up current call cleanly; wake positive control resumes once idle
                h = (await client.post("/api/voice/hangup", json={"by": "button", "call_id": t_cur})).json()
                assert h["ok"] is True and not st.in_call()
                w_after = await client.post("/api/voice/wake", content=pcm)
                assert w_after.status_code == 200 and w_after.json()["wake"] is True and len(wake_spots) == 2

                # 8) Legacy unticketed offer + hangup still works when no ticketed call is active
                leg = await client.post("/api/voice/offer", json={"sdp": "legacy-ok", "type": "offer", "first": ""})
                assert leg.status_code == 200 and st.in_call()
                leg_pc = leg.json()["pc_id"]
                # Ticketed PATCH cannot touch legacy unticketed call
                assert (await client.patch("/api/voice/offer", json={"call_id": t_cur, "pc_id": leg_pc, "candidates": cand})).status_code == 404
                leg_h = (await client.post("/api/voice/hangup", json={"by": "button"})).json()
                assert leg_h["ok"] is True and not st.in_call()
                # Legacy hangup when idle still reports working flag
                idle_h = (await client.post("/api/voice/hangup", json={"by": "button"})).json()
                assert idle_h == {"ok": True, "working": bool(st.busy)}

                # 9) Verify checkup marks emitted and no ticket / SDP leaked into diagnostics
                voice_events = [kw for kind, name, kw in traces if kind == "event" and name == "cap.voice_call"]
                outcomes = {e.get("outcome") for e in voice_events}
                assert {"used", "skipped"} <= outcomes, voice_events
                dump = json.dumps(traces, ensure_ascii=False)
                for secret in (t_old, t_cur, "hold-1", "old-sdp", "legacy-sdp", "reneg-ok", "a=candidate:"):
                    assert secret not in dump, f"leaked {secret!r} into diagnostics"
        finally:
            call_live.set()

    asyncio.run(exercise())


def test_voice_brain_idempotent_stop_and_retired_guards(env, monkeypatch):
    """_voice_brain(call): stop() is idempotent, carries queued interjected task once,
    lets in-flight work finish into chat, and blocks run/interject/heard once retired."""
    from yuandai import voice_calls as vc_mod
    from yuandai.models import MockLLM
    st, app = env
    monkeypatch.setitem(sys.modules, "yuandai.voice_pipeline",
                        NS(Brain=NS, BrainBusy=RuntimeError, pcm_to_wav=_stub_pcm_to_wav))
    monkeypatch.setattr(st, "voice_listen",
                        lambda agent, text, stopped=None: {"text": text, "raw": text, "changed": False, "secs": 0.0},
                        raising=False)
    cut_calls, resumed, logged = [], [], []
    carried_done = threading.Event()
    monkeypatch.setattr(st.agent, "mark_cut", lambda spoken, part: cut_calls.append((spoken, part)) or True)
    monkeypatch.setattr(st, "save_session", lambda: None)
    monkeypatch.setattr(st.keeper, "poke", lambda: None)

    def fake_resume(task_id, on_step=None, should_stop=None, interjection=""):
        resumed.append((task_id, interjection))
        return NS(answer="接着做完了。", task_id=task_id, status="completed", ok=True, steps=[], error="")

    def fake_log_turn(user_text, answer, result):
        logged.append((user_text, answer))
        carried_done.set()

    monkeypatch.setattr(st.agent, "resume", fake_resume)
    monkeypatch.setattr(st.agent, "log_turn", fake_log_turn)

    class SlowLLM(MockLLM):
        def __init__(self):
            super().__init__([{"role": "assistant", "content": "后台任务完成了。", "tool_calls": []}])
            self.started = threading.Event()
            self.go = threading.Event()

        def chat(self, messages, tools=None, **kw):
            self.started.set()
            self.go.wait(3)
            return super().chat(messages, tools)

    # 1) Retired brain immediately blocks run / interject / heard
    call = vc_mod.Call(ticket="t-retired", handler=NS())
    brain = app.state.make_voice_brain(call)
    events = []
    brain.stop()
    brain.stop()  # idempotent
    assert brain.run("不应执行", events.append) == ""
    assert events == []
    brain.interject()
    assert not st.stop_event.is_set()
    brain.heard("已说一半", "后半句")
    assert cut_calls == []

    # 2) Queued interjected task in app.state.voice_talk is handed off to real _voice_carry_on once
    call_carry = vc_mod.Call(ticket="t-carry", handler=NS())
    brain_carry = app.state.make_voice_brain(call_carry)
    app.state.voice_talk["task"] = "task-pending-1"
    brain_carry.stop()
    brain_carry.stop()  # idempotent: must not spawn a second carry-on
    assert carried_done.wait(3), "real _voice_carry_on did not complete"
    t_end = time.time() + 2
    while (st.busy or app.state.voice_talk["owned"]) and time.time() < t_end:
        time.sleep(0.02)
    assert resumed == [("task-pending-1", "")]
    assert logged == [("（挂了电话，她接着做完电话里交代的事）", "接着做完了。")]
    assert not st.busy and not app.state.voice_talk["owned"]

    # 3) In-flight run when call closes: stop() hands over to chat once and does not abort the run
    call2 = vc_mod.Call(ticket="t-inflight", handler=NS())
    brain2 = app.state.make_voice_brain(call2)
    llm = SlowLLM()
    st.agent.llm = llm
    out = {}

    def worker():
        out["answer"] = brain2.run("请处理后台任务", lambda ev: None)

    th = threading.Thread(target=worker)
    th.start()
    assert llm.started.wait(2)
    assert st.busy
    call2.closed = True
    brain2.stop()
    brain2.stop()
    brain2.interject()
    assert not st.stop_event.is_set()
    brain2.heard("旧通话残句", "被截断")
    assert cut_calls == []
    llm.go.set()
    th.join(4)
    assert out["answer"] == "后台任务完成了。"
    assert not st.busy
    assert len(resumed) == 1  # no extra carry-on triggered for in-flight run


def test_voice_note_task_id_prevents_cross_call_misattach(env, monkeypatch):
    """Late voice notes from call A must attach only to matching task_id, never to same-text answer in call B."""
    st, app = env
    monkeypatch.setitem(sys.modules, "yuandai.voice_pipeline",
                        NS(Brain=NS, BrainBusy=RuntimeError, pcm_to_wav=_stub_pcm_to_wav))
    monkeypatch.setattr(st, "chat_voice", lambda: "always")
    monkeypatch.setattr(st, "save_session", lambda: None)
    pcm = b"\x00\x01" * 1600  # 0.1s silence

    # Case 1: history has two identical answers from different task_ids (old first, new second)
    st.agent._history = [
        {"role": "user", "content": "旧问题", "task_id": "task-old"},
        {"role": "assistant", "content": "好的，记下了。", "task_id": "task-old"},
        {"role": "user", "content": "新问题", "task_id": "task-new"},
        {"role": "assistant", "content": "好的，记下了。", "task_id": "task-new"},
    ]
    note = st.call_voice_note(pcm, 16000, {"answer": "好的，记下了。", "task_id": "task-old"})
    assert note is not None
    assert "voice" not in (st.agent._history[3].get("media") or {})
    assert st.agent._history[1].get("media", {}).get("voice", {}).get("file") == note["file"]

    # Even if several more turns finish before recording, only the original task may be updated.
    st.agent._history[1].pop("media")
    st.agent._history.extend({"role": "assistant", "content": "好的，记下了。", "task_id": f"later-{n}"}
                             for n in range(8))
    delayed = st.call_voice_note(pcm, 16000, {"answer": "好的，记下了。", "task_id": "task-old"})
    assert [m["task_id"] for m in st.agent.history if m.get("media")] == ["task-old"]
    assert st.agent.history[1]["media"]["voice"] == delayed

    # Case 2: history only contains call B's identical answer; late call A note must NOT attach to call B
    st.agent._history = [
        {"role": "user", "content": "新问题", "task_id": "task-new"},
        {"role": "assistant", "content": "好的，记下了。", "task_id": "task-new"},
    ]
    note2 = st.call_voice_note(pcm, 16000, {"answer": "好的，记下了。", "task_id": "task-old"})
    assert note2 is not None
    assert "voice" not in (st.agent._history[1].get("media") or {})


@pytest.mark.parametrize("history,callback", [
    ({"task_id": "new"}, {}),
    ({}, {}),
    ({}, {"task_id": "old"}),
    ({"task_id": " "}, {"task_id": " "}),
    ({"task_id": "123"}, {"task_id": 123}),
    ({"task_id": "old", "error": True}, {"task_id": "old"}),
    ({"task_id": "old", "role": "user"}, {"task_id": "old"}),
    ({"task_id": "old"}, {"task_id": "old", "answer": "另一句"}),
])
def test_unmatched_note_saves_audio_without_changing_history(env, monkeypatch, history, callback):
    st, _ = env
    monkeypatch.setitem(sys.modules, "yuandai.voice_pipeline", NS(pcm_to_wav=_stub_pcm_to_wav))
    monkeypatch.setattr(st, "chat_voice", lambda: "always")
    monkeypatch.setattr(st, "save_session", lambda: pytest.fail("不应回写聊天"))
    message = {"role": "assistant", "content": "好的。", **history}
    st.agent._history = [message.copy()]
    note = st.call_voice_note(b"\x00\x01" * 1600, 16000, {"answer": "好的。", **callback})
    assert note and (st.settings.data_dir / "media" / note["file"]).is_file()
    assert st.agent.history == [message]


def test_dial_tickets_are_bounded_expiring_and_single_use(monkeypatch):
    from fastapi import HTTPException
    from yuandai import voice_calls

    now = 100.0
    monkeypatch.setattr(voice_calls, "time", NS(monotonic=lambda: now))
    monkeypatch.setattr(server.diag, "event", lambda *a, **kw: None)
    calls = voice_calls.VoiceCalls()
    tickets = [calls.issue() for _ in range(calls.LIMIT + 1)]
    assert len(calls.pending) == calls.LIMIT and tickets[0] not in calls.pending

    def expired(ticket):
        with pytest.raises(HTTPException) as err:
            calls.claim(ticket, None)
        assert err.value.status_code == 409

    expired(tickets[0])
    assert calls.claim(tickets[2], None) is None
    expired(tickets[1])
    expired(tickets[2])
    now += calls.TTL
    expired(tickets[-1])
    fresh = calls.issue()
    assert list(calls.pending) == [fresh]
    assert not asyncio.run(calls.hangup(fresh))
    expired(fresh)
