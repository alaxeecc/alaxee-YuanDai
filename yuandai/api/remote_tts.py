"""Remote speech setup with same-instance revision checks around network calls."""
from __future__ import annotations

import time
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import local_tts as lt, tts_remote


class VoiceRemoteIn(BaseModel):
    host: str = ""
    new: bool = False


def build(st, voice_settings) -> APIRouter:
    router = APIRouter()

    def engine():
        if st.tts is None:
            raise HTTPException(400, "语音组件还没装好")
        return st.tts

    def unchanged(t, snapshot, revision):
        if st.tts is not t or t.remote_revision != revision or t.remote() != snapshot:
            raise HTTPException(409, "朗读服务器设置已变化，请重新读取后核对")

    def probe(t, snapshot, revision):
        ok, why = tts_remote.probe(snapshot, transport=t.transport)
        with t.remote_lock:
            unchanged(t, snapshot, revision)
            t.remote_ok, t.remote_error, t._remote_at = ok, why, time.time()
        return ok

    def measure(t, snapshot, revision):
        s = voice_settings()
        _model, voice = lt.split_voice(s.tts_voice if s.tts == "local" else "")
        got = tts_remote.speed(snapshot, ref=t.ref_path(voice) if t.has_ref(voice) else None, transport=t.transport)
        with t.remote_lock:
            unchanged(t, snapshot, revision)
            if "rtf" in got:
                tts_remote.save(t.root, {**snapshot, "rtf": got["rtf"], "speed": got})
                t.remote_revision += 1
            return {**t.remote_public(), "speed_error": got.get("error", "")}

    @router.get("/api/voice/remote")
    def voice_remote():
        t = engine()
        with t.remote_lock:
            return t.remote_public()

    @router.post("/api/voice/remote/script")
    def voice_remote_script(body: VoiceRemoteIn):
        t = engine()
        with t.remote_lock:
            d = t.remote()
            if body.new or not d.get("key"):
                try:
                    d = {**d, **tts_remote.new_secret()}
                except ImportError:
                    raise HTTPException(400, "语音组件还没装好（生成证书要用它带的 cryptography）") from None
                d.pop("rtf", None); d.pop("speed", None)
                tts_remote.save(t.root, d)
                t.remote_revision += 1
                t.remote_ok, t.remote_error = False, ""
            return {"script": tts_remote.setup_script(d), "remote": t.remote_public()}

    @router.post("/api/voice/remote/connect")
    def voice_remote_connect(body: VoiceRemoteIn):
        t = engine()
        host = tts_remote.clean_host(body.host)
        if not host:
            raise HTTPException(400, "地址不对：填服务器的公网 IP，例如 140.238.1.2")
        with t.remote_lock:
            d = t.remote()
            if not d.get("key"):
                raise HTTPException(400, "先点“生成安装脚本”，在服务器上装好再填地址")
            if d.get("host") != host:
                d.pop("rtf", None); d.pop("speed", None)
            d["host"] = host
            tts_remote.save(t.root, d)
            t.remote_revision += 1
            revision = t.remote_revision
            t.remote_ok, t.remote_error = False, ""
        if probe(t, d, revision):
            return measure(t, d, revision)
        with t.remote_lock:
            unchanged(t, d, revision)
            return {**t.remote_public(), "speed_error": ""}

    @router.post("/api/voice/remote/speed")
    def voice_remote_speed():
        t = engine()
        with t.remote_lock:
            d = t.remote()
            if not (d.get("host") and d.get("key") and d.get("cert")):
                raise HTTPException(400, "还没连朗读服务器")
            revision = t.remote_revision
        if not probe(t, d, revision):
            with t.remote_lock:
                unchanged(t, d, revision)
                return {**t.remote_public(), "speed_error": t.remote_error}
        return measure(t, d, revision)

    @router.post("/api/voice/remote/off")
    def voice_remote_off():
        t = engine()
        with t.remote_lock:
            d = t.remote(); d.pop("host", None)
            tts_remote.save(t.root, d)
            t.remote_revision += 1
            t.remote_ok, t.remote_error = False, ""
            return t.remote_public()

    return router
