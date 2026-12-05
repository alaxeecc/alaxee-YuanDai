"""他的设置跟着账号走：换一台电脑登录云端账号，远黛就是他上次用的样子（2026-12-04）。

他说：“账本、API 配置、我设置过的所有设置都同步到我账号，在任何地方登录账号就能恢复我上次使用的状态，理所当然。”

同步什么（每样是本机的一个文件，原文整份存，见 SYNCED）：网页里存的设置（模型、声音、房间、网络……）、API Key 和各种 Token（.env）、
外部服务（MCP）、她接的平台、Skills 开关、怎么叫他、朗读服务器、界面上的偏好，还有赚钱项目和账本。
不同步：窗口位置这类跟着这台电脑的、记忆和任务（另有云端记忆那套）、聊天记录、日志、模型文件。

怎么同步（云端：pi.settings，迁移 memory/supabase/migrations/20261204170000_pi_settings.sql）：
- 每样在云端只有“现在这份”和一个版本号 rev；本机记着上次和云端对上时的 rev 和本机文件的指纹（data/pi/settings_sync.json）。
- 每次同步先看云端列表（不带内容，便宜），再逐样判断：
  - 只有本机改了 → 发上去（带上次的 rev；别的电脑抢先改过就是 conflict，按下面“两边都改了”处理）；
  - 只有云端改了 → 拉下来覆盖本机文件；
  - 两边都改了 → 谁新用谁（本机文件修改时间 vs 云端保存时间）；
    但 API Key（.env）、外部服务（mcp.json）、她接的平台这三样例外（ASK_ON_CONFLICT）：两边都改了先都不动，
    等他在这台电脑上点一下用哪份（12-05 他定的：“MCP 等配置变更且冲突时，需本地确认后生效”。只在冲突时问，平时照常自动同步；
    这三样里有密钥和会在他电脑上运行的命令，选错了不是丢一个偏好的事）；
  - 这台电脑从没同步过、云端已经有了 → 用云端的（新电脑登录 = 恢复他上次的样子，不能让新装的默认设置盖掉他的）。
- 覆盖本机文件之前，原文件先存一份到 data/pi/settings_backup/（每样留最近 5 份）；云端也留着上一份（pi_settings_get prev）。
- 拉下来以后叫 on_applied（服务端重新读设置、重连外部服务），马上生效，不用重启。
- 账本这种一直在变的，最多十分钟发一次（退出、点“立即同步”时马上发）。
- 密钥原样存（他 12-03 说“就放在数据库里吧，反正是我自己的无所谓”）：表对外没有任何权限，只有登录的主人经函数读写。
"""
from __future__ import annotations

import hashlib
import os
import socket
import time
from pathlib import Path
from typing import Callable

import yaml

# 名字, 文件（相对数据目录；None = .env）, 界面上怎么说
SYNCED: list[tuple[str, str | None, str]] = [
    ("settings", "settings.local.yaml", "设置（模型、声音、房间、网络……）"),
    ("env", None, "API Key 和各种 Token"),
    ("mcp", "mcp.json", "外部服务（MCP）"),
    ("platforms", "platforms.json", "她接的平台"),
    ("skills", "skills-state.json", "Skills 开关"),
    ("address", "address.json", "怎么叫你"),
    ("tts_remote", "voice/tts/remote.json", "朗读服务器"),
    ("ui", "ui_prefs.json", "界面偏好"),
    ("ventures", "ventures/ventures.json", "赚钱项目和账本"),
    ("venture_lessons", "ventures/lessons.json", "赚钱的经验"),
    ("venture_terms", "ventures/terms.json", "赚钱项目的约定"),
]
PRIVATE = {"env", "tts_remote", "platforms", "mcp"}      # 里面有密钥：写到本机时只给自己读写
SLOW = {"ventures": 600.0, "venture_lessons": 600.0}     # 一直在变的：最多多久发一次（秒）
MAX_BODY = 7_500_000
KEEP_BACKUPS = 5
ASK_ON_CONFLICT = {"env", "mcp", "platforms"}            # 两边都改了：等他点一下用哪份，不自动按新旧定
# 跟着这台电脑的设置：发上去时拿掉，拉下来时保留本机的
LOCAL_ONLY_KEYS = ("data_dir",)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write(path: Path, text: str, private: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".sync-tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    if private:
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    os.replace(tmp, path)


def _outgoing(name: str, text: str) -> str:
    """发上去之前：拿掉只属于这台电脑的设置。"""
    if name != "settings":
        return text
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return text
    if not isinstance(data, dict) or not any(k in data for k in LOCAL_ONLY_KEYS):
        return text
    for k in LOCAL_ONLY_KEYS:
        data.pop(k, None)
    return "# 由远黛网页界面保存，覆盖 config.yaml 中的同名设置。可以删除此文件恢复默认。\n" + \
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def _incoming(name: str, text: str, local: str | None) -> str:
    """拉下来以后：这台电脑自己的设置（数据放在哪）保留本机的。"""
    if name != "settings" or not local:
        return text
    try:
        mine = yaml.safe_load(local) or {}
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return text
    if not isinstance(mine, dict) or not isinstance(data, dict):
        return text
    keep = {k: mine[k] for k in LOCAL_ONLY_KEYS if k in mine}
    if not keep:
        return text
    data.update(keep)
    return "# 由远黛网页界面保存，覆盖 config.yaml 中的同名设置。可以删除此文件恢复默认。\n" + \
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


class SettingsSync:
    def __init__(self, data_dir: Path, env_path: Path, on_applied: Callable[[list[str]], None] | None = None,
                 device: str = "", clock: Callable[[], float] = time.time):
        self.data_dir = Path(data_dir)
        self.env_path = Path(env_path)
        self.root = self.data_dir / "pi"
        self.state_path = self.root / "settings_sync.json"
        self.on_applied = on_applied
        self.device = (device or socket.gethostname() or "")[:200]
        self.clock = clock
        self.status: dict = {"last": 0.0, "restored": [], "restored_at": 0.0, "pushed": [], "problems": []}
        self.asks: dict[str, dict] = {}                     # 等他选用哪份的（名字 → 两边的情况），每次同步重新算

    # ---------- 本机 ----------
    def path(self, name: str) -> Path:
        rel = next(r for n, r, _ in SYNCED if n == name)
        return self.env_path if rel is None else self.data_dir / rel

    def read(self, name: str) -> tuple[str | None, float]:
        p = self.path(name)
        try:
            return p.read_bytes().decode("utf-8"), p.stat().st_mtime
        except FileNotFoundError:
            return None, 0.0
        except (OSError, UnicodeDecodeError) as e:
            self._problem(name, f"读不了本机的文件：{e}")
            return None, 0.0

    def _state(self) -> dict:
        import json
        try:
            d = json.loads(self.state_path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_state(self, st: dict) -> None:
        import json
        _write(self.state_path, json.dumps(st, ensure_ascii=False, indent=1), private=False)

    def _backup(self, name: str, text: str) -> None:
        d = self.root / "settings_backup"
        d.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.clock()))
        _write(d / f"{name}-{stamp}.bak", text, private=name in PRIVATE)
        old = sorted(d.glob(f"{name}-*.bak"))
        for p in old[:-KEEP_BACKUPS]:
            try:
                p.unlink()
            except OSError:
                pass

    def _problem(self, name: str, text: str) -> None:
        self.status["problems"] = ([p for p in self.status["problems"] if p["name"] != name]
                                   + [{"name": name, "text": text, "at": self.clock()}])[-10:]

    # ---------- 同步 ----------
    def sync(self, client, force: bool = False) -> dict:
        """和云端对一遍。force = 一直在变的那几样也马上发（退出、点“立即同步”）。返回这次拉了 / 发了哪些。"""
        st = self._state()
        cloud = {x["name"]: x for x in (client.rpc("pi_settings_list") or {}).get("settings", [])}
        now = self.clock()
        pull: list[str] = []
        push: list[tuple[str, str, str, int, bool]] = []      # 名字, 发的内容, 本机指纹, base_rev, force
        asks: dict[str, dict] = {}
        for name, _, _ in SYNCED:
            text, mtime = self.read(name)
            mine = st.get(name)
            c = cloud.get(name)
            lsha = sha(text) if text is not None else None
            if c is None:
                if text is not None:
                    push.append((name, _outgoing(name, text), lsha, 0, False))
                continue
            if text is not None and sha(_outgoing(name, text)) == c["sha"]:
                st[name] = {"rev": c["rev"], "local": lsha}           # 内容本来就一样：记下对上了
                continue
            if mine is None or text is None:
                pull.append(name)                                     # 新电脑 / 本机没有：用云端的
                continue
            local_changed = lsha != mine.get("local")
            cloud_changed = c["rev"] != mine.get("rev")
            if not local_changed and not cloud_changed:
                continue
            if cloud_changed and not local_changed:
                pull.append(name)
            elif local_changed and not cloud_changed:
                if force or now - float(mine.get("pushed_at", 0)) >= SLOW.get(name, 0):
                    push.append((name, _outgoing(name, text), lsha, int(mine.get("rev", 0)), False))
            elif name in ASK_ON_CONFLICT:                            # 两边都改了、又是要紧的那几样：问他
                asks[name] = self._ask(name, c, mtime)
            elif float(c.get("saved_at") or 0) > mtime:               # 两边都改了：谁新用谁
                pull.append(name)
            else:
                push.append((name, _outgoing(name, text), lsha, int(c["rev"]), True))

        pulled: list[str] = []
        if pull:
            got = (client.rpc("pi_settings_get", names=pull, prev=False) or {}).get("settings", [])
            for x in got:
                name, body = x["name"], x.get("body")
                if name not in pull or body is None or sha(body) != x.get("sha"):
                    continue
                local, _ = self.read(name)
                body = _incoming(name, body, local)
                if local is not None and local != body:
                    self._backup(name, local)
                if local != body:
                    _write(self.path(name), body, private=name in PRIVATE)
                    pulled.append(name)
                st[name] = {"rev": x["rev"], "local": sha(body), "pushed_at": now}
        pushed: list[str] = []
        for name, body, lsha, base, frc in push:
            if len(body) > MAX_BODY:
                self._problem(name, f"太大了（{len(body) // 1024} KB），没有同步")
                continue
            r = client.rpc("pi_settings_put", name=name, body=body, base_rev=base, device=self.device, force=frc) or {}
            if r.get("status") == "conflict":                         # 别的电脑刚改过：按时间新旧再判一次
                text, mtime = self.read(name)
                if name in ASK_ON_CONFLICT:                           # 要紧的那几样：不抢，问他
                    asks[name] = self._ask(name, r, mtime)
                    continue
                if float(r.get("saved_at") or 0) > mtime:
                    st.setdefault(name, {})["rev"] = -1               # 下次一定拉
                    continue
                r = client.rpc("pi_settings_put", name=name, body=body, base_rev=r.get("rev", 0),
                               device=self.device, force=True) or {}
            if r.get("status") in ("applied", "same"):
                st[name] = {"rev": r["rev"], "local": lsha, "pushed_at": now}
                if r["status"] == "applied":
                    pushed.append(name)
            else:
                self._problem(name, f"云端没收下：{r.get('error') or r}")
        self._save_state(st)
        self.asks = asks
        self.status["last"] = now
        if pushed:
            self.status["pushed"] = pushed
        if pulled:
            self.status.update(restored=pulled, restored_at=now)
            if self.on_applied:
                self.on_applied(pulled)
        return {"pulled": pulled, "pushed": pushed}

    def _ask(self, name: str, cloud: dict, mtime: float) -> dict:
        label = next(lb for n, _, lb in SYNCED if n == name)
        return {"name": name, "label": label, "device": str(cloud.get("device") or ""),
                "cloud_at": float(cloud.get("saved_at") or 0), "local_at": float(mtime or 0)}

    def resolve(self, client, name: str, keep: str) -> dict:
        """他点了用哪份：keep = "local"（这台电脑的发上去）/ "cloud"（云端的拉下来，本机原文先备份）。"""
        if name not in self.asks:
            raise ValueError("这一项现在没有冲突")
        if keep not in ("local", "cloud"):
            raise ValueError("keep 只能是 local 或 cloud")
        st = self._state()
        now = self.clock()
        if keep == "cloud":
            got = (client.rpc("pi_settings_get", names=[name], prev=False) or {}).get("settings", [])
            x = next((g for g in got if g.get("name") == name), None)
            if x is None or x.get("body") is None or sha(x["body"]) != x.get("sha"):
                raise ValueError("云端那份读不到了，稍后再试")
            local, _ = self.read(name)
            body = _incoming(name, x["body"], local)
            if local is not None and local != body:
                self._backup(name, local)
            _write(self.path(name), body, private=name in PRIVATE)
            st[name] = {"rev": x["rev"], "local": sha(body), "pushed_at": now}
            self.status.update(restored=[name], restored_at=now)
            if self.on_applied:
                self.on_applied([name])
        else:
            text, _ = self.read(name)
            if text is None:
                raise ValueError("这台电脑上没有这一项")
            cur = {x["name"]: x for x in (client.rpc("pi_settings_list") or {}).get("settings", [])}.get(name) or {}
            r = client.rpc("pi_settings_put", name=name, body=_outgoing(name, text), base_rev=int(cur.get("rev") or 0),
                           device=self.device, force=True) or {}
            if r.get("status") not in ("applied", "same"):
                raise ValueError(f"云端没收下：{r.get('error') or r}")
            st[name] = {"rev": r["rev"], "local": sha(text), "pushed_at": now}
            self.status["pushed"] = [name]
        self._save_state(st)
        self.asks.pop(name, None)
        return {"name": name, "keep": keep}

    def summary(self) -> dict:
        st = self._state()
        names = {n: label for n, _, label in SYNCED}
        return {"items": [{"name": n, "label": names[n], "synced": n in st} for n, _, _ in SYNCED],
                "last": self.status["last"],
                "restored": [names.get(n, n) for n in self.status["restored"]],
                "restored_at": self.status["restored_at"],
                "problems": [{"label": names.get(p["name"], p["name"]), "text": p["text"]} for p in self.status["problems"]],
                "asks": list(self.asks.values())}
