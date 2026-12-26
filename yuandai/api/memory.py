"""记忆（本机 / 云端 PI / 界面偏好）的 HTTP 接口。

2026-12-05 从 server.py 搬出来：`create_app()` 长到 3,165 行，172 条路由挤在一个函数里。
搬的时候只改了两件事——`@app.` 换成 `@router.`、外面包了一层 `build(st)`；
路径、方法、入参、返回字段一个字没动，`tests/test_architecture.py` 存了路由清单快照，少一条都会红。
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import config as cfg
from .. import pi_cloud as pc
from ..memory import Memory
from .common import LOCAL_HOSTS, check_base_url, host_name, mask


class MemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=5_000)
    tags: list[str] = []
    kind: str = ""


class ResolveIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    keep: str = Field(pattern="^(local|cloud)$")
    token: str = Field(min_length=1, max_length=128)


class ForgetIn(BaseModel):
    reason: str = ""


class MemoryAutoIn(BaseModel):
    enabled: bool


class MeaningIn(BaseModel):
    provider: str = "siliconflow"
    base_url: str = ""
    model: str = ""
    api_key: str = ""


class OrganizeIn(BaseModel):
    include_old: bool = False


class PIConfigIn(BaseModel):
    url: str = ""
    key: str = ""


class UiPrefsIn(BaseModel):
    prefs: dict


class PILoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class PISessionIn(BaseModel):
    access_token: str = Field(min_length=10, max_length=8000)
    refresh_token: str = Field(min_length=4, max_length=2000)
    expires_in: float = 3600


PI_CONFIRMED_PAGE = """<!doctype html><html lang="zh"><head><meta charset="utf-8"><title>远黛 · 云端记忆</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font:16px/1.7 system-ui,sans-serif;max-width:560px;margin:15vh auto;padding:0 20px;color:#333}
h1{font-size:22px}.err{color:#b33}</style></head><body><h1>邮箱已确认</h1><p id="msg">正在登录……</p>
<script>
(async () => {
  const msg = document.getElementById("msg");
  const p = new URLSearchParams(location.hash.slice(1));
  if (p.get("error_description")) { msg.className = "err"; msg.textContent = "确认没有成功：" + p.get("error_description") +
    "。回到远黛的“设置 → 云端记忆”，点“注册新账号”重新发一封确认邮件。"; return; }
  if (!p.get("access_token")) { msg.textContent = "回到远黛的“设置 → 云端记忆”，填上邮箱和密码，点“登录”。"; return; }
  history.replaceState(null, "", location.pathname);   // 凭证不留在地址栏
  try {
    const r = await fetch("/api/pi/session", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({access_token: p.get("access_token"), refresh_token: p.get("refresh_token"),
                            expires_in: Number(p.get("expires_in") || 3600)})});
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || r.status);
    msg.textContent = "已经登录好了（" + (d.email || "") + "）。可以关掉这个页面，回到远黛。";
  } catch (e) {
    msg.className = "err";
    msg.textContent = "自动登录没成功（" + e.message + "）。回到远黛的“设置 → 云端记忆”，填上邮箱和密码，点“登录”。";
  }
})();
</script></body></html>"""


def memory_dict(m: Memory) -> dict:
    return asdict(m)


def build(st) -> APIRouter:
    """把这个领域的所有路由挂到 app 上（st = AppState）。"""
    router = APIRouter()

    # ---------- 记忆 ----------

    @router.get("/api/memories")
    def memories():
        """全部记忆（新的在前），每条带来龙去脉 info：在用 / 被合并（into）/ 被更正（into）/ 你否定的；合并来的有 parts。"""
        from ..memory import describe
        all_mem = st.memory.list_all()
        info = describe(all_mem)
        core = getattr(st.agent, "core", None)
        return {"memories": [{**memory_dict(m), "info": info.get(m.id, {}),
                              "core": bool(core and m.status == "active" and core.is_core(m.id))}
                             for m in reversed(all_mem)],
                "keeper": st.keeper.status(), "cloud": st.pi.migrated}

    @router.post("/api/memories/merge")
    def merge_memories():
        """把说的是同一件事的几条合成一条（旧的保留，可以拆开）。"""
        return {**st.keeper.merge_now(), "keeper": st.keeper.status()}

    @router.post("/api/memories/{memory_id}/split")
    def split_memory(memory_id: str):
        from .. import memory_merge
        try:
            restored = memory_merge.split(st.memory, memory_id)
        except KeyError:
            raise HTTPException(404, "找不到这条记忆")
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True, "restored": restored}

    @router.post("/api/memory/auto")
    def memory_auto(body: MemoryAutoIn):
        """打开/关闭“从聊天里自动记住”。关闭期间的聊天不会在打开后补整理。"""
        with st.local_settings_lock:
            local = cfg.read_local_settings(st.local_path)
            mem = local.get("memory") if isinstance(local.get("memory"), dict) else {}
            local["memory"] = {**mem, "auto": body.enabled}
            cfg.write_local_settings(local, st.local_path)
            if body.enabled and not st.settings.memory_auto:
                st.keeper.skip_to_end()
            if not body.enabled:
                st.keeper.cancel()
            st.settings.memory_auto = body.enabled
            return {"ok": True, "keeper": st.keeper.status()}

    def _meaning_info() -> dict:
        from .. import meaning as mn
        local = cfg.read_local_settings(st.local_path)
        raw = local.get("meaning") if isinstance(local.get("meaning"), dict) else {}
        env = st.env_values()
        r = mn.resolve(raw, env)
        providers = [{"id": p["id"], "name": p["name"], "needs_key": p["needs_key"], "key_url": p["key_url"],
                      "key_env": p["key_env"], "model": p["model"],
                      "key_saved": bool(p["key_env"] and env.get(p["key_env"])),
                      "key_masked": mask(env.get(p["key_env"], "")) if p["key_env"] else ""}
                     for p in mn.PROVIDERS]
        return {"provider": r["provider"], "base_url": raw.get("base_url", "") if r["provider"] == "custom" else "",
                "model": raw.get("model", "") if r["provider"] == "custom" else "", "providers": providers,
                **st.agent.meaning.status()}

    @router.get("/api/memory/meaning")
    def meaning_info():
        return _meaning_info()

    @router.post("/api/memory/meaning")
    def meaning_save(body: MeaningIn):
        """保存“按意思找记忆”的向量服务。Key 存进 .env（和聊天模型、语音同名的变量共用）。"""
        with st.local_settings_lock:
            from .. import meaning as mn
            pid = body.provider.strip()
            p = next((x for x in mn.PROVIDERS if x["id"] == pid), None)
            if p is None:
                raise HTTPException(400, f"不认识的向量服务：{pid}")
            entry: dict = {"provider": pid}
            if pid == "custom":
                entry["base_url"] = check_base_url(body.base_url)
                if not body.model.strip():
                    raise HTTPException(400, "请填写模型名（例如 BAAI/bge-m3）")
                entry["model"] = body.model.strip()
            if body.api_key.strip() and p["key_env"]:
                cfg.write_env_value(st.env_path, p["key_env"], body.api_key.strip())
            local = cfg.read_local_settings(st.local_path)
            local["meaning"] = entry
            cfg.write_local_settings(local, st.local_path)
            settings = st.load()
            st.settings.meaning = settings.meaning
            st.agent.meaning = mn.MeaningIndex(settings.data_dir / "memory" / "vectors.json", settings.meaning)
            return {"ok": True, "meaning": _meaning_info()}

    @router.post("/api/memory/meaning/test")
    def meaning_test():
        if not st.agent.meaning.enabled:
            return {"ok": False, "error": st.agent.meaning.cfg.get("problem") or "没有开启"}
        return st.agent.meaning.test()

    @router.post("/api/memories/organize")
    def organize_memories(body: OrganizeIn):
        """现在就整理还没整理的聊天（include_old：把以前的聊天也从头整理一遍，已有的不会重复记）。"""
        result = st.keeper.process_pending(include_old=body.include_old)
        return {**result, "keeper": st.keeper.status()}

    @router.post("/api/memories")
    def add_memory(body: MemoryIn):
        tags = [t.strip().lstrip("#") for t in body.tags if t.strip().lstrip("#")]
        from ..memory import EPISODE, KINDS, LESSON
        kind = body.kind if body.kind in KINDS and body.kind not in (LESSON, EPISODE) else ""
        m = st.agent.remember(body.content.strip(), tags, kind=kind)
        return {"ok": True, "memory": memory_dict(m)}

    @router.post("/api/memories/{memory_id}/forget")
    def forget_memory(memory_id: str, body: ForgetIn):
        if not st.agent.withdraw_memory(memory_id, body.reason.strip()):
            raise HTTPException(404, "找不到这条记忆")
        return {"ok": True}

    @router.post("/api/memories/{memory_id}/purge")
    def purge_memory(memory_id: str):
        """他点“删除”：这条不是真的记忆（语音转错、误输入），清掉。原文进本机“最近删除”，30 天内能找回。"""
        if not st.memory.purge(memory_id, "junk:user"):
            raise HTTPException(404, "找不到这条记忆")
        return {"ok": True}

    @router.get("/api/memories/recently-deleted")
    def recently_deleted():
        """记忆页“最近删除”：30 天内删掉的（他点的删除、她清的语音转错 / 误输入），新的在前。"""
        from ..memory import PURGED_DAYS, recently_deleted as rd
        return {"items": rd(Path(st.memory.path).parent), "days": PURGED_DAYS}

    @router.post("/api/memories/recently-deleted/{memory_id}/take-back")
    def take_back_memory(memory_id: str):
        """从“最近删除”找回一条：重新记下（新 id，原来的经过照留）。"""
        from ..memory import take_back
        m = take_back(Path(st.memory.path).parent, memory_id)
        if m is None:
            raise HTTPException(404, "最近删除里没有这一条（可能已经超过 30 天）")
        st.memory.add(m)
        return {"ok": True, "memory": memory_dict(m)}

    @router.post("/api/memories/{memory_id}/restore")
    def restore_memory(memory_id: str):
        if not st.agent.restore(memory_id):
            raise HTTPException(404, "找不到这条记忆")
        return {"ok": True}

    # ---------- 云端记忆（PI） ----------

    def _pi_status() -> dict:
        return st.pi.status(mask)

    def _pi_call(fn, *args):
        try:
            return fn(*args)
        except pc.PIError as e:
            raise HTTPException(400, str(e)) from None

    @router.get("/api/pi")
    def pi_status():
        return _pi_status()

    @router.post("/api/pi/config")
    def pi_config(body: PIConfigIn):
        """保存云端项目地址和 Publishable key（Key 存进 .env；Secret key 拒收）。"""
        with st.local_settings_lock:
            _pi_call(st.pi.configure, body.url, body.key)
            if body.key.strip():
                cfg.write_env_value(st.env_path, pc.KEY_ENV, st.pi.key)
            local = cfg.read_local_settings(st.local_path)
            local["pi"] = {"url": st.pi.url} if st.pi.url != pc.DEFAULT_URL else {}
            cfg.write_local_settings(local, st.local_path)
        return _pi_status()

    @router.post("/api/pi/signup")
    def pi_signup(body: PILoginIn, request: Request):
        host = request.headers.get("host") or ""
        redirect = f"http://{host}/pi/confirmed" if host_name(host) in LOCAL_HOSTS else ""
        r = _pi_call(st.pi.sign_up, body.email, body.password, redirect)
        if not r["confirm"]:
            return _pi_signed_in()
        return {**_pi_status(), "confirm": True}

    def _pi_signed_in() -> dict:
        """登录成功以后：第一次就把本机原有的记忆搬上云端，之后记忆一律走云端；他的设置也对一遍（新电脑 = 恢复）。"""
        migration = None
        started = time.time() - 30
        if not st.pi.migrated:
            with st.lock:
                blocked = st.busy
                if not blocked:
                    svc = pc.CloudMemoryService(st.pi.root)
                    migration = svc.migrate_from(st.settings.memory_file)
                    st.reload()     # 换成云端记忆（Agent、自动整理记忆都跟着换）
            if blocked:
                # 退出登录可能触发网络请求，不能占着对话锁；busy 判断本身仍与迁移原子化。
                st.pi.sign_out()
                raise HTTPException(409, "远黛正在回答，等她说完再登录")
        elif st.pi.sync:
            st.memory.wake.set()
        st.pi.sync_settings_now()                   # 换电脑登录：马上把他上次的设置、账本拉回来（后台同步可能已经抢先拉了）
        ss = st.pi.settings.status if st.pi.settings else {}
        restored = ss.get("restored", []) if ss.get("restored_at", 0) >= started else []
        return {**_pi_status(), "migrated_now": migration, "settings_restored": restored}

    # ---------- 界面偏好（浏览器里存的那些：天色、首页、沉浸模式……）：也存一份在数据目录，跟着账号走 ----------
    def _ui_prefs_path() -> Path:
        return st.settings.data_dir / "ui_prefs.json"

    @router.get("/api/ui-prefs")
    def ui_prefs_get():
        try:
            d = json.loads(_ui_prefs_path().read_text(encoding="utf-8"))
            return d if isinstance(d, dict) and isinstance(d.get("prefs"), dict) else {"prefs": {}, "at": 0}
        except (OSError, ValueError):
            return {"prefs": {}, "at": 0}

    @router.post("/api/ui-prefs")
    def ui_prefs_set(body: UiPrefsIn):
        raw = body.prefs
        prefs = {str(k)[:80]: str(v)[:4000] for k, v in list(raw.items())[:200]
                 if isinstance(k, str) and k.startswith(("yuandai-", "yd-")) and isinstance(v, (str, int, float, bool))}
        out = {"prefs": prefs, "at": time.time()}
        old = ui_prefs_get()
        if old.get("prefs") == prefs:
            return old                               # 没变就不写（不然云端每次都当成新改动）
        path = _ui_prefs_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return out

    @router.post("/api/pi/login")
    def pi_login(body: PILoginIn):
        _pi_call(st.pi.sign_in, body.email, body.password)
        return _pi_signed_in()

    @router.post("/api/pi/session")
    def pi_session(body: PISessionIn):
        """点了确认邮件里的链接后，那个页面把登录凭证交给这里（只在本机）。"""
        _pi_call(st.pi.adopt_session, body.access_token, body.refresh_token, body.expires_in)
        return _pi_signed_in()

    @router.post("/api/pi/logout")
    def pi_logout():
        st.pi.sign_out()
        return _pi_status()

    @router.post("/api/pi/sync")
    def pi_sync():
        """现在就同步一次（发出待发送的改动和任务过程，再从云端拉回整份记忆）。"""
        if st.pi.sync is None:
            raise HTTPException(400, "还没有登录云端记忆")
        st.pi.sync.cycle(st.pi.client, force_refresh=True)
        return _pi_status()

    @router.get("/api/pi/settings/asks")
    def pi_settings_asks():
        """两台电脑都改过、等他选用哪份的设置（只有 Key、外部服务、平台这几样会问）。没有就是空的。"""
        return {"items": st.pi.settings.summary()["asks"] if st.pi.settings else []}

    @router.post("/api/pi/settings/resolve")
    def pi_settings_resolve(body: ResolveIn):
        """他选了：keep=local 用这台电脑的，keep=cloud 用云端的（本机原文先备份到 data/pi/settings_backup）。"""
        if st.pi.settings is None or st.pi.client is None or not st.pi.client.signed_in:
            raise HTTPException(400, "还没有登录云端账号")
        try:
            st.pi.settings.resolve(st.pi.client, body.name, body.keep, token=body.token)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except pc.PIError as e:
            raise HTTPException(400, str(e)) from None
        return {"items": st.pi.settings.summary()["asks"]}

    @router.get("/pi/confirmed")
    def pi_confirmed():
        return Response(PI_CONFIRMED_PAGE, media_type="text/html; charset=utf-8")


    return router
