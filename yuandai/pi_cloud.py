"""云端记忆：远黛的长期记忆和任务经历保存在 PI 云端（Supabase 上的 memory/supabase 迁移）。

为什么：以后网页、UE5、手机都是同一个“她”，记忆只能有一份，放在云端；本机只负责显示和收发。

怎么做（对应 docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md）：
- 读：本机有一份云端记忆的“镜像”（data/pi/cache.jsonl），每次同步用云端的整份内容覆盖，再叠上还没发出去的改动。
  它只是镜像，不是第二份长期记忆。
- 写：先写进“待发送”（data/pi/outbox.jsonl，写盘后才算数），镜像里立刻能看到；后台线程把它发到云端。
  每个改动带 op_id：断网、重启后重发，云端返回原来的回执，不会多出记录（至少一次投递 + 云端幂等）。
  回执逐条记在 data/pi/receipts.jsonl；云端拒绝的（例如你否定过的猜测）也记着，原因看得到。
- 任务：data/tasks 里每个任务的事件按顺序发到云端（pi_task_append，event_id 幂等），发到哪里记在 tasks_sent.json。
  密钥在写事件时已经打码（tasks.redact）；超大的事件只发摘要 + 指纹（sha256）+ 原始大小。
  她做赚钱项目的任务（data/ventures/<项目>/data/tasks）也发，meta 里带 source = venture:<项目编号>（2026-12-04：
  以前只发聊天的任务，项目做到哪、卡在哪云端一条都看不到，PLAN 说的“按云端记录排顺序”没法做）。
- 第一次登录：本机原有的记忆（含否定、撤回的经过、学到的做事方法）按时间顺序变成改动发到云端；
  原文件复制一份只读备份到 data/pi/backup/，原文件不再写入。
- 登录：邮箱 + 密码（Supabase Auth），只保存续期用的凭证（data/pi/session.json），不保存密码；
  用 publishable key（可以公开的那种），secret / service_role key 绝不放进远黛。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

import httpx

from .net import NET
from .memory import (ACTIVE, JUNK_REASONS, KINDS, NEGATED, NEWER_MARK, MEMORY_INTENTS, FileMemoryService,
                     Memory, normalize, restore_rivals, settle_versions, _evidence_row)
from .tasks import redact

DEFAULT_URL = "https://tctpvythljtfetyeyelc.supabase.co"
# 他的云端项目的 Publishable key（Supabase 设计上就是可以公开的那种，能做什么全看登录和数据库里的权限）。
# 12-04 起写在程序里：新电脑装好直接用邮箱密码登录，就能把设置、账本找回来，不用先去 Supabase 复制 Key。
# 只在用默认项目地址时用；自己填了别的项目，照旧要填那个项目的 Key。
DEFAULT_KEY = "sb_publishable_QOHFRr144oAPBx8rDW6iBg_XHDZ6gJV"
KEY_ENV = "PI_SUPABASE_KEY"
BATCH_OPS = 200          # pi_apply 一次最多 200 个改动
TASK_GLOBAL_ERRORS = {"network", "pi_not_signed_in", "pi_session_expired", "pi_not_owner", "no_key",
                      "denied", "not_deployed", "data_api_off"}  # 换一项任务也发不出去
BATCH_EVENTS = 100       # pi_task_append 一次最多 100 条事件
EVENT_LIMIT = 60000      # 单条事件 JSON 超过这么多字节，只发摘要 + 指纹
REFRESH_EVERY = 60.0     # 多久从云端拉一次整份记忆（秒）
SYNC_EVERY = 15.0        # 没有新改动时，多久看一次要不要发任务事件（秒）
_KEY_RE = re.compile(r"^[A-Za-z0-9._:-]{1,80}$")

ERRORS = {
    "pi_not_owner": "这个账号不是这份云端记忆的主人（云端记忆已经属于另一个账号）",
    "pi_not_signed_in": "还没有登录云端记忆",
    "pi_bad_request": "发给云端的内容格式不对",
    "pi_unknown_task": "云端没有这个任务",
    "pi_session_expired": "登录已过期，请在“设置 → 云端记忆”里重新登录",
    "no_key": "还没有填 Publishable key",
}
REJECT_TEXT = {
    "denied_guess": "你否定过这条，她不会再这样记",
    "overrides_user": "你说过正确的是什么，她不能猜着推翻",
    "key_conflict": "编号和云端已有的另一条记忆重复",
    "unknown_memory": "云端没有这条记忆",
    "bad_content": "内容是空的或太长",
    "bad_fields": "字段不对",
    "bad_key": "编号格式不对",
    "bad_op": "改动格式不对",
    "unknown_type": "不认识的改动",
    "op_id_reused": "同一个改动编号发过不同的内容",
    "bad_reason": "只有不是记忆的垃圾能清",
    "local_queue_corrupt": "本机待发送记录损坏或读不到，已暂停收发，原件保留",
    "task_gap": "本机任务记录缺号或编号重复，等补齐后再发",
    "task_incomplete": "任务记录还没逐条确认完整",
    "mirror_pending": "本机记忆镜像正在恢复，暂时无法核对依据",
}


DATA_API_OFF = ("云端的 Data API 没有打开（或者没有开放 public），远黛连不上记忆接口。打开方法：在 supabase.com 进入项目 → "
                "左边齿轮 Project Settings → Data API → 打开 Enable Data API，Exposed schemas 里要有 public → 点 Save；"
                "等一两分钟后回到这里点“登录”或“立即同步”。改动先存在本机，不会丢")



def _list_all(store) -> list[dict]:
    """连派出去做的那几件（research.py 的子任务）一起：开发者在云端看得到她派出去查了什么。"""
    try:
        return store.list(limit=0, children=True)
    except TypeError:                       # 别的任务库（测试里的假库）不认 children
        return store.list(limit=0)

class PIError(Exception):
    def __init__(self, code: str, text: str = ""):
        super().__init__(text or ERRORS.get(code, code))
        self.code = code


def check_key(key: str) -> str:
    """只接受 publishable key（或旧版 anon key）；secret / service_role key 绝不放进远黛。"""
    key = key.strip()
    if not key:
        raise PIError("no_key")
    if key.startswith("sb_secret_"):
        raise PIError("secret_key", "这是 Secret key，不能放进远黛。请复制同一页上的 Publishable key（sb_publishable_ 开头）")
    if key.count(".") == 2:   # 旧版 JWT 形式的 key：看里面的 role
        try:
            import base64
            part = key.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
            if claims.get("role") != "anon":
                raise PIError("secret_key", "这是 service_role key，不能放进远黛。请复制 Publishable key（sb_publishable_ 开头）")
        except (ValueError, json.JSONDecodeError):
            pass
    elif not key.startswith("sb_publishable_"):
        raise PIError("bad_key", "这不像 Publishable key：应该是 sb_publishable_ 开头的一串字符")
    return key


def check_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if not re.fullmatch(r"https://[a-z0-9-]+(\.[a-z0-9-]+)+(:\d+)?|http://(127\.0\.0\.1|localhost)(:\d+)?", url):
        raise PIError("bad_url", "项目地址应该像 https://xxxx.supabase.co")
    return url


def _write_atomic(path: Path, text: str, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + "-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if private:
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_json(path: Path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, type(default)) else default
    except (OSError, json.JSONDecodeError):
        return default


def _read_jsonl(path: Path) -> list[dict]:
    """收发文件只有还没创建才当空。碰到半行或读取错误，保留原件，整批停下。"""
    try:
        f = path.open(encoding="utf-8")
    except FileNotFoundError:
        return []
    out = []
    with f:
        try:
            for line in f:
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise ValueError
                out.append(item)
        except ValueError as e:
            raise PIError("local_queue_corrupt", f"{path.name} 第 {len(out) + 1} 条损坏，已暂停收发") from e
    return out


def _write_jsonl(path: Path, items: list[dict]) -> None:
    _write_atomic(path, "".join(json.dumps(o, ensure_ascii=False, allow_nan=False) + "\n" for o in items))


# ---------------------------------------------------------------- 登录与调用

class PIClient:
    """Supabase Auth（邮箱 + 密码）+ Data API 调用 public.pi_*。凭证自动续期。"""

    def __init__(self, url: str, key: str, session_path: Path, http: httpx.Client | None = None):
        self.url = url.rstrip("/")
        self.key = key
        self.session_path = session_path
        self.http = http or NET.client(self.url, timeout=20.0)   # supabase 在国外：有代理就走代理
        self._lock = threading.RLock()
        self.session: dict | None = _read_json(session_path, {}) or None

    # ----- 凭证
    def _save(self, data: dict) -> None:
        user = data.get("user") or {}
        expires_at = data.get("expires_at") or (time.time() + float(data.get("expires_in") or 3600))
        self.session = {"access_token": data["access_token"], "refresh_token": data["refresh_token"],
                        "expires_at": float(expires_at), "user_id": user.get("id", ""),
                        "email": user.get("email", "")}
        _write_atomic(self.session_path, json.dumps(self.session, ensure_ascii=False), private=True)

    def forget_session(self) -> None:
        with self._lock:
            self.session = None
            try:
                self.session_path.unlink()
            except OSError:
                pass

    @property
    def signed_in(self) -> bool:
        return bool(self.session and self.session.get("refresh_token"))

    @property
    def email(self) -> str:
        return (self.session or {}).get("email", "")

    def _auth(self, path: str, body: dict, params: dict | None = None, token: str = "") -> dict:
        headers = {"apikey": self.key, "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            r = self.http.post(f"{self.url}/auth/v1/{path}", json=body, params=params, headers=headers)
        except httpx.HTTPError as e:
            raise PIError("network", f"连不上云端（{type(e).__name__}）。检查网络后再试") from None
        if r.status_code >= 400:
            raise _auth_error(r)
        return r.json() if r.content else {}

    def sign_up(self, email: str, password: str, redirect_to: str = "") -> dict:
        data = self._auth("signup", {"email": email, "password": password},
                          {"redirect_to": redirect_to} if redirect_to else None)
        if data.get("access_token"):    # 项目设置成不用确认邮箱时，注册完直接登录
            with self._lock:
                self._save(data)
            return {"confirm": False}
        return {"confirm": True}

    def sign_in(self, email: str, password: str) -> None:
        data = self._auth("token", {"email": email, "password": password}, {"grant_type": "password"})
        with self._lock:
            self._save(data)

    def adopt(self, access_token: str, refresh_token: str, expires_in: float) -> None:
        """确认邮件链接带回来的凭证。里面的用户信息只用来显示，是否有效由接下来的调用验证。"""
        import base64
        user: dict = {}
        try:
            part = access_token.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
            user = {"id": str(claims.get("sub", "")), "email": str(claims.get("email", ""))}
        except (IndexError, ValueError, json.JSONDecodeError):
            pass
        with self._lock:
            self._save({"access_token": access_token, "refresh_token": refresh_token,
                        "expires_in": max(60.0, min(float(expires_in or 3600), 86400.0)), "user": user})

    def sign_out(self) -> None:
        token = (self.session or {}).get("access_token", "")
        if token:
            try:
                self._auth("logout", {}, {"scope": "local"}, token=token)
            except PIError:
                pass   # 退出登录不依赖网络：本机的凭证照样删掉
        self.forget_session()

    def refresh(self) -> None:
        with self._lock:
            if not self.signed_in:
                raise PIError("pi_not_signed_in")
            try:
                data = self._auth("token", {"refresh_token": self.session["refresh_token"]},
                                  {"grant_type": "refresh_token"})
            except PIError as e:
                if e.code in ("network",):
                    raise
                # 续期凭证失效（在别处退出、太久没用）：需要重新登录；邮箱留着方便再填
                email = self.email
                self.forget_session()
                raise PIError("pi_session_expired", ERRORS["pi_session_expired"] + (f"（{email}）" if email else ""))
            self._save(data)

    def _token(self) -> str:
        with self._lock:
            if not self.signed_in:
                raise PIError("pi_not_signed_in")
            if float(self.session.get("expires_at") or 0) - 60 < time.time():
                self.refresh()
            return self.session["access_token"]

    def rpc(self, fn: str, **args):
        args = clean_json(args)
        for attempt in (1, 2):
            token = self._token()
            try:
                r = self.http.post(f"{self.url}/rest/v1/rpc/{fn}", json=args,
                                   headers={"apikey": self.key, "Authorization": f"Bearer {token}",
                                            "Content-Type": "application/json"})
            except httpx.HTTPError as e:
                raise PIError("network", f"连不上云端（{type(e).__name__}）") from None
            if r.status_code == 401 and attempt == 1:
                with self._lock:
                    if self.session and self.session.get("access_token") == token:
                        self.refresh()
                continue
            if r.status_code >= 400:
                raise _rpc_error(r)
            return r.json()
        raise PIError("pi_session_expired")


def _clean_text(s: str) -> str:
    if "\x00" in s:
        s = s.replace("\x00", "")
    try:
        s.encode("utf-8")
    except UnicodeEncodeError:                 # 落单的代理字符（读坏的文件名、截断的表情等）
        s = s.encode("utf-8", "replace").decode("utf-8")
    return s


def clean_json(value):
    """发到云端前清理：云端（PostgreSQL 的 jsonb）不收 \u0000 这种空字符，
    以前工具读到二进制内容、日志里夹着空字符，会让整次同步失败（“unsupported Unicode escape sequence”）。"""
    if isinstance(value, str):
        return _clean_text(value)
    if isinstance(value, dict):
        return {(_clean_text(k) if isinstance(k, str) else k): clean_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_json(v) for v in value]
    return value


def _auth_error(r: httpx.Response) -> PIError:
    try:
        data = r.json()
    except ValueError:
        data = {}
    code = str(data.get("error_code") or data.get("error") or "")
    msg = str(data.get("msg") or data.get("error_description") or data.get("message") or r.text[:200])
    low = (code + " " + msg).lower()
    if "email_not_confirmed" in low or "not confirmed" in low:
        return PIError("email_not_confirmed", "这个邮箱还没确认：打开邮箱里 Supabase 发来的邮件，点里面的链接，再回来点“登录”")
    if "invalid_credentials" in low or "invalid login" in low:
        return PIError("invalid_credentials", "邮箱或密码不对")
    if "already" in low and ("registered" in low or "exists" in low):
        return PIError("user_exists", "这个邮箱已经注册过了，直接点“登录”")
    if "weak_password" in low or "at least" in low:
        return PIError("weak_password", "密码太短：至少 6 位")
    if "rate" in low and ("limit" in low or "email" in low):
        return PIError("rate_limit", "发确认邮件太频繁了（每小时最多几封），过一会儿再试")
    if "invalid api key" in low or r.status_code == 401 and not code:
        return PIError("bad_key", "Publishable key 不对：请重新复制粘贴")
    if "signup" in low and "disabled" in low:
        return PIError("signup_disabled", "这个云端项目关闭了注册：请用已有的账号登录")
    if "email_address_invalid" in low or "invalid" in low and "email" in low:
        return PIError("bad_email", "邮箱地址不对")
    return PIError(code or "auth_error", f"云端登录出错：{msg}")


def _rpc_error(r: httpx.Response) -> PIError:
    try:
        data = r.json()
    except ValueError:
        data = {}
    msg = str(data.get("message") or r.text[:200])
    code = msg.split(":", 1)[0].strip()
    if code in ERRORS:
        return PIError(code)
    if data.get("code") in ("PGRST002", "PGRST001", "PGRST000") or "schema cache" in msg:
        return PIError("data_api_off", DATA_API_OFF)
    if r.status_code == 404 or data.get("code") == "PGRST202":
        return PIError("not_deployed", "云端还没有建好记忆用的接口（或者 Data API 没打开）")
    if r.status_code in (401, 403):
        return PIError("denied", f"云端拒绝了：{msg}")
    return PIError("rpc_error", f"云端出错：{msg}")


# ---------------------------------------------------------------- 记忆 ↔ 改动

def new_key() -> str:
    return f"m{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}"


def clean_key(key: str) -> str:
    if _KEY_RE.match(key or ""):
        return key
    return (re.sub(r"[^A-Za-z0-9._:-]", "-", key or "")[:70] or "m") + "-" + hashlib.sha1((key or "").encode()).hexdigest()[:8]


# 云端表（pi_cloud_v1）认的类别。之后新加的本地类别按 event 存上去，再加一个标记标签，取回来时还原
# （不用为了一个新类别改云端的表和函数）。
CLOUD_KINDS = {"", "preference", "fact", "event", "plan", "other", "lesson"}
KIND_TAG = "kind:"


def kind_to_cloud(kind: str, tags: list[str]) -> tuple[str, list[str]]:
    if kind in CLOUD_KINDS:
        return kind, tags
    if kind in KINDS:
        return "event", [KIND_TAG + kind] + [t for t in tags if not t.startswith(KIND_TAG)]
    return "other", tags


def kind_from_cloud(kind: str, tags: list[str]) -> tuple[str, list[str]]:
    marked = next((t[len(KIND_TAG):] for t in tags if t.startswith(KIND_TAG)), "")
    if marked in KINDS:
        return marked, [t for t in tags if not t.startswith(KIND_TAG)]
    return kind, tags


# 云端表认的“谁记的”只有 manual / agent / auto。她自己练出来的（evolve）、出门学到的（outing）以前一律按 manual
# 传上去——等于说成是他在记忆页亲手写的，云端也就查不出她自己学到了几条（12-06 查“进化飞轮是不是没转”时发现：
# 其实转了，练出来的 2 条、工具弯路 17 条都在，只是全挂在 manual 名下）。现在按 agent（她记的）传，原来的写进一个标签，取回来时还原。
CLOUD_VIAS = {"manual", "agent", "auto"}
VIA_TAG = "via:"


def via_to_cloud(via: str, tags: list[str]) -> tuple[str, list[str]]:
    tags = [t for t in tags if not t.startswith(VIA_TAG)]
    if via in CLOUD_VIAS:
        return via, tags
    return "agent", [VIA_TAG + str(via or "manual")[:20]] + tags


def via_from_cloud(via: str, tags: list[str], kind: str = "", source: str = "") -> tuple[str, list[str]]:
    marked = next((t[len(VIA_TAG):] for t in tags if t.startswith(VIA_TAG)), "")
    tags = [t for t in tags if not t.startswith(VIA_TAG)]
    if marked:
        return marked, tags
    if via == "manual" and kind == "lesson" and source == "agent_inferred":
        return "evolve", tags          # 改之前传上去的：记忆页手写的不会是“她推断的做事方法”，只能是她自己学的
    return via, tags


def add_op(m: Memory, op_id: str = "") -> dict:
    content = m.content[:4000]
    kind, tags = kind_to_cloud(m.kind, [str(t)[:60] for t in (m.tags or [])])
    via, tags = via_to_cloud(m.via, tags)
    return {"op_id": op_id or uuid.uuid4().hex, "type": "memory.add", "key": clean_key(m.id),
            "content": content, "norm": (normalize(content) or content)[:4000],
            "kind": kind,
            "source": m.source if m.source in ("user_stated", "agent_inferred", "system") else "user_stated",
            "via": via,
            "evidence": (m.evidence or "")[:4000], "tags": tags[:20],
            "replaces": clean_key(m.replaces) if m.replaces else "",
            "said_at": float(m.created_at or time.time())}


def status_op(key: str, action: str, reason: str = "", at: float | None = None, op_id: str = "", *,
              intent: str = "") -> dict:
    if intent and intent not in MEMORY_INTENTS:
        raise ValueError(f"unknown memory intent: {intent}")
    op = {"op_id": op_id or uuid.uuid4().hex, "type": "memory.negate" if action == "negated" else "memory.restore",
          "key": clean_key(key), "at": float(at or time.time())}
    if reason:
        op["reason"] = reason[:1000]
    if intent:
        op['intent'] = intent
    return op


def purge_op(key: str, reason: str, op_id: str = "") -> dict:
    """清掉一条不是记忆的垃圾（云端迁移 pi_memory_purge：只认 junk 开头的理由，原文和经过一起删，留一条不含原文的清理记录）。"""
    return {"op_id": op_id or uuid.uuid4().hex, "type": "memory.purge", "key": clean_key(key),
            "reason": reason[:1000], "at": time.time()}


def migration_ops(memories: list[Memory]) -> list[dict]:
    """本机原有的记忆 → 按时间顺序的改动（新增、否定、撤回），op_id 固定：中途断了重来也不会多出记录。"""
    timeline: list[tuple[float, int, dict]] = []
    for n, m in enumerate(memories):
        key = clean_key(m.id or f"old-{n}")
        m = Memory(**{**m.__dict__, "id": key})
        timeline.append((float(m.created_at or 0), 0, add_op(m, f"mig-{key}")))
        for i, ev in enumerate(m.events or []):
            if ev.get("action") in ("negated", "restored"):
                at = float(ev.get("at") or m.created_at or 0)
                # 旧事件原样重放：只有看到整条 replaces 链才能区分更正和撤回，且重试不能改变固定编号的载荷。
                timeline.append((at, 1, status_op(key, ev["action"], str(ev.get("reason") or ""), at or None,
                                                  f"mig-{key}-e{i}", intent=ev.get("intent", ""))))
    timeline.sort(key=lambda x: (x[0], x[1]))
    return [op for _, _, op in timeline]


def memory_from_cloud(x: dict) -> Memory:
    events = []
    for e in x.get("events") or []:
        ev = {"at": e.get("at"), "action": e.get("action")}
        if e.get('intent') is not None:
            ev['intent'] = e['intent']
        if e.get("reason"):
            ev["reason"] = e["reason"]
        events.append(ev)
    kind, tags = kind_from_cloud(x.get("kind", ""), list(x.get("tags") or []))
    via, tags = via_from_cloud(x.get("via", "manual"), tags, kind, x.get("source", "user_stated"))
    return Memory(content=x.get("content", ""), tags=tags, source=x.get("source", "user_stated"),
                  created_at=float(x.get("said_at") or 0), id=x.get("key", ""), status=x.get("status", ACTIVE),
                  events=events, kind=kind, evidence=x.get("evidence", ""), via=via,
                  replaces=x.get("replaces", ""))


def memory_from_op(op: dict) -> Memory:
    kind, tags = kind_from_cloud(op.get("kind", ""), list(op.get("tags") or []))
    via, tags = via_from_cloud(op.get("via", "manual"), tags, kind, op.get("source", "user_stated"))
    return Memory(content=op["content"], tags=tags, source=op.get("source", "user_stated"),
                  created_at=float(op.get("said_at") or time.time()), id=op["key"], kind=kind,
                  evidence=op.get("evidence", ""), via=via, replaces=op.get("replaces", ""))


def _last_change(m: Memory) -> float:
    return max([float(m.created_at or 0)] + [float(e.get("at") or 0) for e in m.events if e.get("intent") != "stale"])


STALE_SLACK = 300           # 差不到 5 分钟的按先后（几台电脑的时钟差几分钟很常见），和云端一致


def overlay(memories: list[Memory], ops: list[dict]) -> list[Memory]:
    """云端的记忆 + 还没发出去的改动 = 现在应该看到的样子。以新的为准（12-05 他定）：还没发出去的否定 / 撤回
    比云端那条后来的改动旧，就不盖住它（发上去云端也只记进经过）；同一条旧记忆的几个说法只留最新的。"""
    out = list(memories)
    by_key = {m.id: m for m in out}
    # 先投影远端快照。每次重新激活都要先裁决，再套下一次撤回，避免旧版本复活。
    settle_versions(out)
    for op in ops:
        t, key = op.get("type"), op.get("key")
        if t == "memory.purge":                  # 清掉了，只是还没发到云端：先别从云端那份里拿回来
            if key in by_key:
                out = [m for m in out if m.id != key]
                del by_key[key]
            continue
        if t == "memory.add" and key not in by_key:
            m = memory_from_op(op)
            out.append(m)
            by_key[key] = m
            settle_versions(out, m)
        elif t in ("memory.negate", "memory.restore") and key in by_key:
            m = by_key[key]
            status = NEGATED if t == "memory.negate" else ACTIVE
            if float(op.get("at") or 0) < _last_change(m) - STALE_SLACK:
                continue
            intent = op.get('intent')
            if intent == 'stale':
                continue
            # 恢复目标可能在旧服务端仍为 active。必须重放选择，但不能重复写同一次操作。
            if intent and any(e.get('op_id') == op['op_id'] for e in m.events):
                continue
            if m.status != status or intent in ('restore', 'withdraw'):
                m.status = status
                ev = {"at": op.get("at"), "action": "negated" if status == NEGATED else "restored"}
                if intent:
                    ev.update(intent=intent, op_id=op['op_id'])
                if op.get("reason"):
                    ev["reason"] = op["reason"]
                m.events.append(ev)
                settle_versions(out, m)
    return out


# ---------------------------------------------------------------- 云端记忆（实现 MemoryService）

class _CheckedAdd(FileMemoryService):
    """沿用 FileMemoryService.add_checked 的全部校验；只有通过后的 add 改走先入队的路径。"""

    def __init__(self, path: Path, commit: Callable):
        super().__init__(path)
        self._commit = commit

    def add(self, memory: Memory) -> None:
        self._commit(memory)


def _validate_ops(ops: list[dict]) -> None:
    ids = set()
    for i, op in enumerate(ops, 1):
        oid, key, kind = op.get("op_id"), op.get("key"), op.get("type")
        valid = (isinstance(oid, str) and re.fullmatch(r"[A-Za-z0-9._:-]{1,120}", oid) and oid not in ids
                 and isinstance(key, str) and _KEY_RE.fullmatch(key)
                 and kind in ("memory.add", "memory.negate", "memory.restore", "memory.purge"))
        if kind == "memory.add":
            valid = valid and isinstance(op.get("content"), str) and isinstance(op.get("norm"), str)
        if kind in ("memory.negate", "memory.restore"):
            intent = op.get("intent", "")
            valid = valid and isinstance(intent, str) and (intent == "" or intent in MEMORY_INTENTS)
            valid = valid and not (kind == "memory.restore" and intent not in ("", "restore", "stale"))
            valid = valid and not (kind == "memory.negate" and intent == "restore")
        if not valid or type(op.get("said_at" if kind == "memory.add" else "at")) not in (int, float):
            raise PIError("local_queue_corrupt", f"待发送的第 {i} 条改动损坏或编号重复，已暂停收发")
        ids.add(oid)


def _match_receipts(ops: list[dict], result: dict) -> list[dict]:
    """先整批校验，再按请求顺序配对。replayed 是标记，不是终态。"""
    rows = result.get("receipts") if isinstance(result, dict) else None
    if not isinstance(rows, list) or len(rows) != len(ops):
        raise PIError("rpc_error", "云端回执数量不对")
    expected = {o["op_id"] for o in ops}
    by_id = {}
    for row in rows:
        oid = row.get("op_id") if isinstance(row, dict) else None
        if not isinstance(oid, str) or oid not in expected or oid in by_id:
            raise PIError("rpc_error", "云端回执编号缺失、重复或不属于这批改动")
        if row.get("status") not in ("applied", "exists", "unchanged", "stale", "rejected", "conflict"):
            raise PIError("rpc_error", "云端回执未确认最终结果")
        by_id[oid] = row
    return [by_id[o["op_id"]] for o in ops]


class CloudMemoryService:
    """读本机镜像，写进待发送；PISync 负责发出去、拉回来。接口和 FileMemoryService 一样，Agent 不用改。"""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.cache = FileMemoryService(root / "cache.jsonl")
        self.path = self.cache.path
        self._checked = _CheckedAdd(self.path, self.add)
        self.outbox_path = root / "outbox.jsonl"
        self.receipts_path = root / "receipts.jsonl"
        self._mirror_pending = root / "mirror_pending.json"
        self._lock = threading.RLock()
        self._send_lock = threading.Lock()
        self.wake = threading.Event()
        self.rejected: list[dict] = _read_json(root / "rejected.json", [])

    # ----- 读：本机镜像（上次写镜像中断时，先把已落盘的意图补到镜像上）
    def search(self, query: str, limit: int = 5) -> list[Memory]:
        with self._lock:
            self._recover()
            return self.cache.search(query, limit)

    def list_all(self) -> list[Memory]:
        with self._lock:
            self._recover()
            return self.cache.list_all()

    def list_all_readonly(self) -> list[Memory]:
        """证据查询只读已完成的镜像。标记存在时连内容也不解析，留给普通读写恢复。"""
        with self._lock:
            try:
                self._mirror_pending.lstat()  # 只有确实不存在才可读；权限错误不能当作无标记
            except FileNotFoundError:
                return self.cache.list_all_readonly()
            raise PIError("mirror_pending", "本机记忆镜像待恢复，暂时无法核对依据")

    def get(self, memory_id: str) -> Memory | None:
        with self._lock:
            self._recover()
            return self.cache.get(memory_id)

    def _recover(self) -> None:
        """只补中断的那一次写，不能把旧否定/恢复在已有镜像上反复叠加。调用时持有 _lock。"""
        try:
            ids = json.loads(self._mirror_pending.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except ValueError as e:
            raise PIError("local_queue_corrupt", "镜像恢复标记损坏，已暂停写入") from e
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
            raise PIError("local_queue_corrupt", "镜像恢复编号损坏，已暂停写入")
        by_id = {op["op_id"]: op for op in self.pending()}
        ops = [by_id[oid] for oid in ids if oid in by_id]
        # 标记先于入队写入：一条都没入队时镜像还没动；组内只出现一部分则不能猜。
        if ops and len(ops) != len(ids):
            raise PIError("local_queue_corrupt", "镜像恢复所需的改动不完整，已暂停写入")
        if ops:
            op = ops[0]
            if op["type"] == "memory.purge":
                self.cache.purge(op["key"], op["reason"])  # 只在仍存在时留一份最近删除
            else:
                self.cache._save(overlay(self.cache.list_all(), ops))
        self._mirror_pending.unlink()

    def _commit(self, ops: list[dict], apply: Callable) -> None:
        """锁内依次写恢复编号、整组待发送、镜像。恢复标记不存内容，也不会发到 PI。"""
        _write_atomic(self._mirror_pending, json.dumps([op["op_id"] for op in ops]))
        self.enqueue(ops)
        apply()
        self._mirror_pending.unlink()

    # ----- 写：先入待发送（写盘后才算数），再把同样的改动落到镜像
    def add(self, memory: Memory) -> None:
        with self._lock:
            self._recover()
            memory.id = memory.id or new_key()
            memory.created_at = memory.created_at or time.time()
            op = add_op(memory)
            existing = self.cache.get(memory.id) or self.cache.get(op["key"])
            if existing is not None:
                same = (existing.content in (memory.content, op["content"])
                        and existing.source in (memory.source, op["source"]))
                if not same:
                    raise PIError("key_conflict", REJECT_TEXT["key_conflict"])
                return  # 同一新增在写镜像失败后重试
            self._commit([op], lambda: self.cache.add(memory))

    def add_checked(self, memory: Memory) -> Memory | None:
        with self._lock:
            self._recover()
            memory.id = memory.id or new_key()
            memory.created_at = memory.created_at or time.time()
            return self._checked.add_checked(memory)

    def _set(self, memory_id: str, action: str, reason: str = "", *, intent: str = "") -> bool:
        with self._lock:
            self._recover()
            m = self.cache.get(memory_id)
            if m is None:
                return False
            if m.status == (NEGATED if action == "negated" else ACTIVE) and intent != "withdraw":
                return True
            op = status_op(memory_id, action, reason, intent=intent)
            ops = [op]
            if action == "restored":
                # PI 的 restore 只替换同一父项下的说法。跨代的版本经现有接口显式否定，离线重放也能保留选择。
                for other in restore_rivals(self.cache.list_all(), memory_id):
                    if not m.replaces or other.replaces != m.replaces:
                        ops.append(status_op(other.id, "negated", NEWER_MARK + memory_id, at=op["at"], intent='superseded'))
            # 镜像落盘与中断恢复共用一个投影，事件时间和编号都来自同一份待发操作。
            self._commit(ops, lambda: self.cache._save(overlay(self.cache.list_all(), ops)))
            return True

    def negate(self, memory_id: str, reason: str = "", *, intent: str = "") -> bool:
        return self._set(memory_id, "negated", reason, intent=intent)

    def withdraw(self, memory_id: str, reason: str = "") -> bool:
        return self._set(memory_id, "negated", reason, intent='withdraw')

    def negate_for_replacement(self, memory_id: str, reason: str) -> bool:
        return self._set(memory_id, 'negated', reason, intent='replace')

    def negate_for_merge(self, memory_id: str, reason: str) -> bool:
        return self._set(memory_id, 'negated', reason, intent='merge')

    def retire(self, memory_id: str, reason: str) -> bool:
        return self._set(memory_id, 'negated', reason, intent='retire')

    def restore(self, memory_id: str) -> bool:
        return self._set(memory_id, "restored", intent='restore')

    def purge(self, memory_id: str, reason: str) -> bool:
        with self._lock:
            if reason not in JUNK_REASONS:
                raise ValueError(f"只有不是记忆的垃圾能清：{reason}")
            self._recover()
            if self.cache.get(memory_id) is None:
                return False
            self._commit([purge_op(memory_id, reason)], lambda: self.cache.purge(memory_id, reason))
            return True

    # ----- 待发送
    def enqueue(self, ops: list[dict]) -> None:
        _validate_ops(ops)
        with self._lock:
            current = self.pending()
            by_id = {o["op_id"]: o for o in current}
            for op in ops:
                if op["op_id"] in by_id:
                    if by_id[op["op_id"]] != op:
                        raise PIError("local_queue_corrupt", "同一改动编号已有不同内容，已暂停写入")
                    continue
                current.append(op)
                by_id[op["op_id"]] = op
            if current:
                _write_jsonl(self.outbox_path, current)
        self.wake.set()

    def pending(self) -> list[dict]:
        with self._lock:
            ops = _read_jsonl(self.outbox_path)
            _validate_ops(ops)
            return ops

    def pending_count(self) -> int:
        """状态页用：队列损坏或暂时读不到时，不拿 0 冒充“没有待发送”。"""
        try:
            return len(self.pending())
        except (PIError, OSError):
            return -1

    def flush(self, client: PIClient) -> dict:
        """整批核对 op_id 和终态；回执先写盘，再只拿掉已确认的编号。"""
        sent = applied = 0
        rejected = corrected = 0
        with self._send_lock:
            while True:
                with self._lock:
                    self._recover()
                    ops = self.pending()[:BATCH_OPS]
                if not ops:
                    break
                result = client.rpc("pi_apply", ops=ops)
                receipts = _match_receipts(ops, result)
                rows = [{"at": time.time(), "op": op, "receipt": r} for op, r in zip(ops, receipts)]
                with self._lock:
                    # 同编号回执只记一次；回执与拒绝说明全部落盘后才出队。
                    existing = _read_jsonl(self.receipts_path)
                    known = {r["op"]["op_id"] for r in existing}
                    new_rows = [row for row in rows if row["op"]["op_id"] not in known]
                    if new_rows:
                        _write_jsonl(self.receipts_path, existing + new_rows)
                    for row in rows:
                        op, r = row["op"], row["receipt"]
                        status = r["status"]
                        if status != "applied":
                            corrected += 1
                        if status in ("rejected", "conflict"):
                            rejected += 1
                            self._note_rejected(op, r, row["at"])
                    applied += sum(1 for row in new_rows if row["receipt"]["status"] == "applied")
                    # 入队与新批次之间可能又来了改动；只在原队列仍以本批开头时按编号出队。
                    current = self.pending()
                    if current[:len(ops)] != ops:
                        raise PIError("local_queue_corrupt", "待发送队列在发送期间被改写，已暂停出队")
                    rest = [op for op in current if op["op_id"] not in {o["op_id"] for o in ops}]
                    _write_jsonl(self.outbox_path, rest)
                sent += len(ops)
        return {"sent": sent, "applied": applied, "rejected": rejected, "corrected": corrected}

    def _note_rejected(self, op: dict, r: dict, now: float) -> None:
        err = r.get("error") or r["status"]
        row = {"at": now, "op_id": op["op_id"], "status": r["status"], "type": op.get("type"),
               "key": op.get("key"), "content": op.get("content", ""), "error": err,
               "text": REJECT_TEXT.get(err, err)}
        if any(x.get("op_id") == row["op_id"] for x in self.rejected):
            return
        rows = (self.rejected + [row])[-20:]
        _write_atomic(self.root / "rejected.json", json.dumps(rows, ensure_ascii=False))
        self.rejected = rows

    def refresh(self, client: PIClient) -> int:
        """用云端的整份记忆覆盖镜像，再叠上还没发出去的改动。"""
        with self._lock:
            self._recover()
            self.pending()   # 队列损坏或读不到时，不拿云端结果覆盖本地
        data = client.rpc("pi_memory_list")
        if not isinstance(data, dict) or not isinstance(data.get("memories"), list):
            raise PIError("rpc_error", "云端记忆列表格式不对")
        cloud, seen = [], set()
        try:
            for x in data['memories']:
                if (not isinstance(x, dict) or not {'key', 'content', 'said_at', 'status'} <= x.keys()
                        or type(x['said_at']) not in (int, float) or x['key'] in seen
                        or not isinstance(x.get('tags', []), list) or not isinstance(x.get('events', []), list)):
                    raise ValueError
                row = memory_from_cloud(x)
                _evidence_row(row.to_json())
                seen.add(row.id)
                cloud.append(row)
        except (ValueError, TypeError, AttributeError, OverflowError) as exc:
            raise PIError('rpc_error', '云端记忆记录不完整或编号重复，保留原镜像') from exc
        with self._lock:
            mems = overlay(cloud, self.pending())
            self.cache._save(mems)
        return len(cloud)

    # ----- 第一次登录：把本机原有的记忆搬上去
    def migrate_from(self, old_file: Path) -> dict:
        marker = self.root / "migrated.json"
        done = _read_json(marker, {})
        if done:
            return done
        old = FileMemoryService(old_file).list_all() if old_file.exists() else []
        backup = ""
        if old_file.exists() and old_file.stat().st_size:
            bdir = self.root / "backup"
            bdir.mkdir(parents=True, exist_ok=True)
            dest = bdir / f"facts-before-cloud-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
            shutil.copy2(old_file, dest)
            os.chmod(dest, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)   # 只读备份
            backup = str(dest)
        ops = migration_ops(old)
        with self._lock:
            self._recover()
            if ops:
                self._commit(ops, lambda: self.cache._save(overlay(self.cache.list_all(), ops)))
            info = {"at": time.time(), "memories": len(old), "ops": len(ops), "backup": backup,
                    "from": str(old_file)}
            _write_atomic(marker, json.dumps(info, ensure_ascii=False))
        return info


# ---------------------------------------------------------------- 任务经历

def _clamp_event(ev: dict) -> dict:
    raw = json.dumps(ev, ensure_ascii=False)
    if len(raw.encode("utf-8")) <= EVENT_LIMIT:
        return ev
    data = json.dumps(ev.get("data"), ensure_ascii=False)
    return {**ev, "data": {"truncated": True, "bytes": len(data.encode("utf-8")),
                           "sha256": hashlib.sha256(data.encode("utf-8")).hexdigest(), "preview": data[:4000]}}


def _clamp_meta(meta: dict) -> dict:
    meta = redact(dict(meta))
    for k in ("answer", "goal"):
        if isinstance(meta.get(k), str) and len(meta[k]) > 20000:
            text = meta[k]
            meta[k] = text[:20000]
            meta[k + "_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
            meta[k + "_chars"] = len(text)
    if len(json.dumps(meta, ensure_ascii=False).encode("utf-8")) > EVENT_LIMIT:
        meta = {k: v for k, v in meta.items() if isinstance(v, (str, int, float, bool)) and len(str(v)) < 2000}
    return meta


class TaskShipper:
    """把 data/tasks 里每个任务的过程按顺序发到云端；发到哪一条记在 tasks_sent.json。
    tasks_getter 返回一个任务库，或者 [(任务库, 来源), ...]（来源非空时写进 meta.source，比如 venture:v1）。"""

    def __init__(self, root: Path, tasks_getter: Callable):
        self.path = root / "tasks_sent.json"
        self.tasks_getter = tasks_getter
        self._lock = threading.Lock()
        self.incomplete = 0
        self.problems: list[dict] = self._problems(_read_json(self.path, {}))

    @staticmethod
    def _problems(cursor: dict) -> list[dict]:
        rows = []
        for tid, cur in cursor.items():
            for p in cur.get("problems", []):
                rows.append({"task_id": tid, **p})
            if cur.get("retry"):
                rows.append({"task_id": tid, **cur["retry"]})
        return sorted(rows, key=lambda p: p["at"])[-20:]

    def _stores(self) -> list[tuple]:
        got = self.tasks_getter()
        if got is None:
            return []
        if not isinstance(got, (list, tuple)):
            return [(got, "")]
        out = []
        for x in got:
            store, tag = x if isinstance(x, tuple) else (x, "")
            if store is not None:
                out.append((store, tag))
        return out

    def _all(self) -> list[tuple]:
        """[(任务库, 来源, meta)]，按开始时间排。"""
        rows = [(store, tag, meta) for store, tag in self._stores() for meta in _list_all(store)]
        return sorted(rows, key=lambda r: r[2].get("created", 0))

    def unsent(self) -> int:
        cursor = _read_json(self.path, {})
        n = 0
        for store, _tag, meta in self._all():
            cur = cursor.get(meta.get("task_id"), {})
            last = max(store._last_seq(meta["task_id"]), meta.get("last_seq") or 0, cur.get("through", 0))
            if cur.get("retry") or cur.get("updated") != meta.get("updated") or cur.get("seq", 0) < last:
                n += 1
        return n or self.incomplete

    @staticmethod
    def _events(store, meta: dict, through: int) -> list[dict]:
        """tasks.jsonl 会跳过读坏的行。缺号（含 meta 已声明的尾部）等本机补齐，不猜已送达。"""
        rows = store.events(meta["task_id"])
        if any(not isinstance(e, dict) or type(e.get("seq")) is not int or e["seq"] < 1 for e in rows):
            raise PIError("task_gap", "本机任务记录的序号不对")
        events = sorted((e for e in rows if e["seq"] > through), key=lambda e: e["seq"])
        ids = set()
        for seq, ev in enumerate(events, through + 1):
            eid = ev.get("event_id")
            if ev["seq"] != seq or not isinstance(eid, str) or not eid or eid in ids:
                raise PIError("task_gap", f"本机任务记录在第 {seq} 条缺失或编号重复")
            ids.add(eid)
        if through + len(events) < (meta.get("last_seq") or 0):
            raise PIError("task_gap", "本机任务记录末尾缺失")
        return events

    @staticmethod
    def _check_reply(batch: list[dict], reply: dict) -> dict:
        """只有 stored + duplicate 和逐条可定位的拒收恰好覆盖整批，才知道哪些事件被确认。"""
        invalid = PIError("rpc_error", "云端任务回执和发出的记录对不上")
        if not isinstance(reply, dict):
            raise invalid
        stored, dup, problems = reply.get("stored"), reply.get("duplicate", 0), reply.get("problems", [])
        if (type(stored) is not int or stored < 0 or type(dup) is not int or dup < 0
                or not isinstance(problems, list) or stored + dup + len(problems) != len(batch)):
            raise invalid
        ids = {e["event_id"] for e in batch}
        rejected = {}
        for p in problems:
            eid = p.get("event_id") if isinstance(p, dict) else None
            if (not isinstance(eid, str) or eid not in ids or eid in rejected
                    or p.get("error") not in ("bad_event", "conflict")):
                raise invalid
            rejected[eid] = p["error"]
        last = reply.get("last_seq")
        if "last_seq" in reply and (type(last) is not int or last < max(
                (e["seq"] for e in batch if e["event_id"] not in rejected), default=0)):
            raise invalid
        return rejected

    def ship(self, client: PIClient) -> int:
        # seq 是连续确认前缀；through 只表示逐条有结果（包括明确拒收），不能拿它报完成。
        stored = 0
        with self._lock:
            cursor = _read_json(self.path, {})
            self.incomplete = 0
            for store, tag, meta in self._all():
                tid, updated = meta["task_id"], meta.get("updated")
                cur = cursor.setdefault(tid, {"seq": 0})
                through = cur.get("through", cur.get("seq", 0))  # 兼容旧版 {seq, updated}
                try:
                    events = self._events(store, meta, through)
                    if not events and not cur.get("retry") and cur.get("meta_sent", cur.get("updated")) == updated:
                        self.incomplete += int(cur["seq"] < through)
                        continue
                    clean_meta = _clamp_meta({**meta, "source": tag} if tag else meta)
                    for i in range(0, len(events) or 1, BATCH_EVENTS):
                        chunk = events[i:i + BATCH_EVENTS]
                        for batch, reply, stub in self._send(client, tid, clean_meta, chunk):
                            rejected = self._check_reply(batch, reply)
                            stored += reply["stored"]
                            for ev in batch:
                                error = rejected.get(ev["event_id"])
                                if error or stub:
                                    p = {"seq": ev["seq"], "event_id": ev["event_id"], "at": time.time(),
                                         "error": error or "这条记录的内容云端不收，只存了一条说明",
                                         "permanent": True, "retryable": False, "substituted": not error}
                                    cur["problems"] = (cur.get("problems", []) + [p])[-20:]
                                if not error and cur["seq"] + 1 == ev["seq"]:
                                    cur["seq"] = ev["seq"]
                                through = ev["seq"]
                            cur.pop("retry", None)
                            cur.pop("updated", None)
                            cur.update(through=through, meta_sent=updated)
                            if cur["seq"] == through and (not events or through == events[-1]["seq"]):
                                cur["updated"] = updated
                            _write_atomic(self.path, json.dumps(cursor, ensure_ascii=False))
                except PIError as e:
                    if e.code in TASK_GLOBAL_ERRORS:
                        raise  # 断网、未登录等由同步循环统一退避
                    cur.pop("updated", None)
                    cur["retry"] = {"at": time.time(), "code": e.code, "error": str(e)[:300],
                                    "retryable": True, "permanent": False, "seq": through + 1}
                    _write_atomic(self.path, json.dumps(cursor, ensure_ascii=False))
                self.incomplete += int(bool(cur.get("retry")) or cur["seq"] < through)
            self.problems = self._problems(cursor)
        return stored

    @staticmethod
    def _send(client: PIClient, tid: str, meta: dict, chunk: list[dict]):
        """只对明确的格式拒绝拆批；逐条交回游标落盘，后面断线也不重发已确认的说明。"""
        def send(batch):
            return client.rpc("pi_task_append", task_id=tid, meta=meta, events=batch)

        try:
            yield chunk, send([_clamp_event(e) for e in chunk]), False
            return
        except PIError as e:
            if e.code != "pi_bad_request" or not chunk:
                raise
        for ev in chunk:
            try:
                yield [ev], send([_clamp_event(ev)]), False
            except PIError as e:
                if e.code != "pi_bad_request":
                    raise
                stub = {k: ev[k] for k in ("schema", "event_id", "task_id", "session_id", "seq", "ts", "type", "actor") if k in ev}
                stub["data"] = {"unsendable": True, "error": str(e)[:300]}
                yield [ev], send([stub]), True


# ---------------------------------------------------------------- 后台同步

class PISync:
    """后台线程：有新改动马上发，平时每 15 秒看一次任务，每分钟从云端拉一次整份记忆。"""

    def __init__(self, memory: CloudMemoryService, shipper: TaskShipper, client_getter: Callable[[], PIClient | None],
                 settings_getter: Callable[[], object] | None = None):
        self.memory = memory
        self.shipper = shipper
        self.client_getter = client_getter
        self.settings_getter = settings_getter or (lambda: None)
        self.status: dict = {"last_sync": 0.0, "last_error": "", "last_error_at": 0.0, "running": False}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._cycle_lock = threading.Lock()
        self._last_refresh = 0.0

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="pi-sync", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.memory.wake.set()

    def _run(self) -> None:
        delay = SYNC_EVERY
        while not self._stop.is_set():
            self.memory.wake.wait(delay)
            self.memory.wake.clear()
            if self._stop.is_set():
                break
            client = self.client_getter()
            if client is None or not client.signed_in:
                delay = SYNC_EVERY
                continue
            ok = self.cycle(client)
            delay = SYNC_EVERY if ok else min(max(delay * 2, 30.0), 300.0)   # 连不上就慢慢退避

    def cycle(self, client: PIClient, force_refresh: bool = False) -> bool:
        with self._cycle_lock:
            self.status["running"] = True
            try:
                if client is None or not client.signed_in:
                    raise PIError("pi_not_signed_in", "还没有登录云端记忆：改动先存在本机，登录后自动发出去")
                r = self.memory.flush(client)
                self.shipper.ship(client)
                try:
                    applied = int(r.get("applied") or 0)
                except Exception:  # noqa: BLE001 — flush 返回的记账字段认不出来就当 0（账本不挑格式）
                    applied = 0
                if applied:   # 运行账本第二批（12-07 云同步“每次的结果”）：真把东西发出去了才记一笔 used；
                    # 每 15 秒醒一次的空转不进账本（check_sync 本来就盯着"上次什么时候成功过"）
                    from .checkup import mark
                    mark(None, "cloud_sync", "used", applied=applied)
                corrected = any(r.get(k) for k in ("corrected", "rejected", "stale", "needs_refresh"))
                if force_refresh or applied or corrected or time.time() - self._last_refresh > REFRESH_EVERY:
                    self.memory.refresh(client)
                    self._last_refresh = time.time()
                    sync_settings(self.settings_getter(), client, force=force_refresh)   # 设置一分钟对一次就够
                incomplete = getattr(self.shipper, "incomplete", 0)
                if incomplete:
                    raise PIError("task_incomplete", f"{incomplete} 件任务的记录还未确认完整，详情见任务同步问题")
                self.status.update(last_sync=time.time(), last_error="")
                return True
            except PIError as e:
                self.status.update(last_error=str(e), last_error_at=time.time())
                if getattr(e, "code", "") != "pi_not_signed_in":     # 运行账本第二批：每次没同步成（同一种错一小时记一次）
                    from .checkup import fell_back
                    fell_back("cloud_sync", str(e)[:200])
                return False
            except Exception as e:  # noqa: BLE001  后台线程不能因为意外崩掉
                self.status.update(last_error=f"同步出错：{type(e).__name__}: {e}", last_error_at=time.time())
                from .diagnostics import report_exc
                report_exc("云端同步", e, echo=False)
                from .checkup import fell_back
                fell_back("cloud_sync", e)
                return False
            finally:
                self.status["running"] = False


def sync_settings(settings, client: PIClient, force: bool = False) -> dict | None:
    """设置跟着账号走（cloud_settings.py）：出了错只记在设置同步自己的状态里，不拖累记忆和任务的同步。"""
    if settings is None:
        return None
    try:
        return settings.sync(client, force=force)
    except PIError as e:
        text = ("云端还没有放设置的地方（迁移 pi_settings 还没上），记忆照常同步" if "PGRST202" in str(e) or "Could not find" in str(e)
                else str(e))
        settings._problem("_sync", text)
    except Exception as e:  # noqa: BLE001  后台线程不能因为意外崩掉
        settings._problem("_sync", f"{type(e).__name__}: {e}")
        from .diagnostics import report_exc
        report_exc("设置同步", e, echo=False)
    return None


# ---------------------------------------------------------------- 给服务端用的入口

class PIManager:
    """设置页的“云端记忆”：配置、登录、迁移、同步状态。"""

    def __init__(self, data_dir: Path, url: str, key: str, http: httpx.Client | None = None):
        self.root = data_dir / "pi"
        self.url = url or DEFAULT_URL
        self.key = key
        self.http = http
        self.client: PIClient | None = None
        self.owner = False
        self.sync: PISync | None = None
        self.settings = None            # cloud_settings.SettingsSync：服务端放进来（要知道 .env 在哪、拉下来以后怎么生效）
        self._make_client()

    @property
    def builtin_key(self) -> bool:
        return not self.key and self.url.rstrip("/") == DEFAULT_URL

    def _make_client(self) -> None:
        key = self.key or (DEFAULT_KEY if self.builtin_key else "")
        self.client = PIClient(self.url, key, self.root / "session.json", self.http) if key else None

    def sync_settings_now(self) -> dict | None:
        """刚登录：马上把设置对一遍（新电脑 = 恢复他上次的样子），不等后台那一分钟。"""
        if self.client is None or not self.client.signed_in:
            return None
        return sync_settings(self.settings, self.client, force=True)

    def configure(self, url: str, key: str) -> None:
        self.url = check_url(url or DEFAULT_URL)
        if key:
            self.key = check_key(key)
        self._make_client()

    @property
    def migrated(self) -> bool:
        return (self.root / "migrated.json").exists()

    def sign_up(self, email: str, password: str, redirect_to: str = "") -> dict:
        if self.client is None:
            raise PIError("no_key")
        return self.client.sign_up(email.strip(), password, redirect_to)

    def sign_in(self, email: str, password: str) -> dict:
        """登录，确认这个账号是这份记忆的主人（还没有主人就成为主人）。"""
        if self.client is None:
            raise PIError("no_key")
        self.client.sign_in(email.strip(), password)
        return self._ensure_owner()

    def adopt_session(self, access_token: str, refresh_token: str, expires_in: float) -> dict:
        if self.client is None:
            raise PIError("no_key")
        self.client.adopt(access_token, refresh_token, expires_in)
        return self._ensure_owner()

    def _ensure_owner(self) -> dict:
        try:
            who = self.client.rpc("pi_whoami")
            if not who.get("claimed"):
                self.client.rpc("pi_claim")
            elif not who.get("owner"):
                raise PIError("pi_not_owner")
        except PIError:
            self.client.sign_out()
            raise
        self.owner = True
        return {"ok": True}

    def sign_out(self) -> None:
        if self.client:
            self.client.sign_out()
        self.owner = False

    def attach(self, memory: CloudMemoryService, tasks_getter: Callable) -> None:
        if self.sync:
            self.sync.stop()
        self.sync = PISync(memory, TaskShipper(self.root, tasks_getter), lambda: self.client, lambda: self.settings)
        self.sync.start()
        memory.wake.set()

    def stop(self) -> None:
        if self.sync:
            self.sync.stop()
            self.sync = None

    def status(self, mask: Callable[[str], str]) -> dict:
        c = self.client
        s = self.sync.status if self.sync else {}
        mem = self.sync.memory if self.sync else None
        migrated = _read_json(self.root / "migrated.json", {})
        return {"url": self.url, "default_url": DEFAULT_URL, "key_saved": bool(self.key) or self.builtin_key,
                "key_builtin": self.builtin_key,
                "settings_sync": self.settings.summary() if self.settings else None,
                "key_masked": mask(self.key) if self.key else "",
                "signed_in": bool(c and c.signed_in), "email": c.email if c else "",
                "active": self.migrated, "pending": mem.pending_count() if mem else 0,
                "tasks_unsent": self.sync.shipper.unsent() if self.sync else 0,
                "last_sync": s.get("last_sync", 0.0), "last_error": s.get("last_error", ""),
                "syncing": bool(s.get("running")), "rejected": list(reversed(mem.rejected[-5:])) if mem else [],
                "task_problems": self.sync.shipper.problems[-5:] if self.sync else [],
                "migration": {"memories": migrated.get("memories", 0), "at": migrated.get("at", 0),
                              "backup": Path(migrated["backup"]).name if migrated.get("backup") else ""}
                if migrated else None}
