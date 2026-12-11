"""他的设置跟着账号走：换一台电脑登录云端账号，远黛就是他上次用的样子（2026-12-04）。

他说：“账本、API 配置、我设置过的所有设置都同步到我账号，在任何地方登录账号就能恢复我上次使用的状态，理所当然。”

同步什么（每样是本机的一个文件，原文整份存，见 SYNCED）：网页里存的设置（模型、声音、房间、网络……）、API Key 和各种 Token（.env）、
外部服务（MCP）、她接的平台、Skills 开关、怎么叫他、朗读服务器、界面上的偏好，还有赚钱项目和账本。
12-05 他又说：“不是只有我指定过的那些才同步……按逻辑看，属于个人的、私有的设置都应该能同步”。于是把数据目录里每一样都过了一遍：
另外补上她的技能（data/skills 整个文件夹，他装的和她自己写的）、她做事的心得（improve/active.json）、提醒和她答应他的事（reminders.json）。
不同步的每一样都写在 NOT_SYNCED 里、说明为什么；以后谁往数据目录加新东西，`tests/test_cloud_settings.py` 会要求在这两张表里选一边。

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

import contextlib
import hashlib
import os
import secrets
import socket
import tempfile
import threading
from functools import wraps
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
    ("skills_files", "skills/", "她的技能（你装的和她自己写的）"),      # 以 / 结尾：整个文件夹打成一份
    ("guidance", "improve/active.json", "她做事的心得"),
    ("reminders", "reminders.json", "提醒和她答应你的事"),
    ("proposals", "proposals.jsonl", "她向你提过的建议和你的答复（拒绝过的不再提——换台电脑也别再问一遍）"),
    # 12-05 复查（他问“重装后能力会不会退化”）补上的三样：都是她用出来的本事，丢了要从头摸
    ("sites", "sites.json", "她记的网站经验（怎么登录、按钮在哪、常去哪页）"),
    ("core", "memory/core.json", "哪些事她一直记着（包括你提醒过她一次的）"),
    ("skill_sources", "skills-sources.json", "技能是从哪装的（以后能一键更新）"),
]
# 数据目录里不同步的（每样写明为什么）。加新东西时在 SYNCED / NOT_SYNCED 里二选一，测试会查
NOT_SYNCED: dict[str, str] = {
    "memory": "记忆本身走云端记忆那套（pi_cloud）；向量（vectors.json）是缓存会重算；聊天整理到哪（keeper.json）跟着本机聊天记录；"
              "core.json（哪些一直记着）在上面单独同步；cues.json（每条什么时候该想起，memory_cues.py）他 12-05 定的每台电脑自己补，"
              "重装后后台模型空闲时再补一遍，补完之前按原文找，和以前一样",
    "logs": "日志（logs 旁边的 sites.json 是她的网站经验，在上面单独同步）",
    "pi": "云端账号自己的状态和备份",
    "tasks": "任务过程：走云端任务记录那套",
    "chats": "聊天记录：太大，按计划不同步",
    "files": "聊天里发的附件：跟着聊天记录",
    "media": "生成的语音、图片缓存",
    "sandbox": "带脚本的技能的沙箱（⑥，12-09）：这台电脑上跑脚本的临时工作目录，没有要保存的东西",
    "diagnostics": "出错时的诊断包", "usage": "每次问模型的花费流水（一行一笔，很大）；只算这台电脑花的。换新电脑后这个月的预算从 0 算起",
    "checkup": "每天体检的结果：查的是这台电脑上的状态，换电脑重新查",
    "desktop": "窗口位置、这台电脑的网页缓存",
    "session.json": "这台电脑的登录状态",
    "api_health.json": "这台电脑连各家接口的好坏，换台电脑要重新测",
    "free_pool.json": "免费模型的探测结果，会自己重新测",
    "routing_log.json": "最近 50 次问模型是怎么选的（设置 → 模型组）：这台电脑上的经过，组本身在设置里同步",
    "model_catalog.json": "各家接口列出来的模型清单（自动成组用），会自己重新取",
    "brain": "本机模型文件（几个 GB）", "voice": "语音模型文件（朗读服务器的设置另外同步）",
    "singer": "唱歌的模型和缓存", "tools": "下载的小工具（git 等）",
    "jobs": "后台命令的输出", "workbench": "改文件前的副本，只对这台电脑上的文件有用",
    "mcp-files": "共用浏览器存下的文件", "self_repair": "改自己程序时的副本",
    "self-installed": "她自己装的工具下载的文件（缓存）：装了哪些、哪个版本记在 platforms.json 和 mcp.json 里（会同步），新电脑上第一次用时按记录重新下载同一个版本",
    "skills-history": "技能更新前留的旧版本（用来换回去）：可能很大，新电脑上装的就是最新的那份；技能本身在上面同步",
    "skill-evals": "技能的自测结果，会重新跑", "evals": "考试成绩单（她学到的进记忆、会同步）",
    "evolve": "自己练习的题和过程；学到的做事方法进记忆（会同步），这里只是过程",
    "world": "她此刻在哪个房间、在做什么：是她当下的状态，不是设置",
    "mood.json": "她此刻的心情", "patience.json": "她此刻的耐心", "later.json": "这一轮聊天里“等会儿再说”的话",
    "stickers": "她收藏的表情包（图片，可能很大）。以后要同步再单独做",
    "ue_token.txt": "UE 连接口令（UE 已冻结）",
    "latest": "不在数据目录里：本机自动备份（keepsafe）放最近一份的地方",
}
SKILL_SKIP = {"evals", ".git", "__pycache__", "node_modules", ".venv"}
SKILL_FILE_MAX = 1_000_000                               # 技能里单个文件超过这个不带（大模型文件之类）
PRIVATE = {"env", "tts_remote", "platforms", "mcp"}      # 里面有密钥：写到本机时只给自己读写
SLOW = {"ventures": 600.0, "venture_lessons": 600.0, "sites": 600.0, "core": 600.0}     # 一直在变的：最多多久发一次（秒）
MAX_BODY = 7_500_000
KEEP_BACKUPS = 5
ASK_ON_CONFLICT = {"env", "mcp", "platforms", "skills_files"}   # 技能里有会在他电脑上跑的脚本            # 两边都改了：等他点一下用哪份，不自动按新旧定
# 跟着这台电脑的设置：发上去时拿掉，拉下来时保留本机的。
# 工作文件夹也是（12-06）：一台电脑上的 D:\远黛的文件 换到另一台不一定有，同步过去还会把那台他自己选的盖掉
LOCAL_ONLY_KEYS = ("data_dir", "working_dir")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write(path: Path, text: str, private: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not private:
        tmp = path.with_name(path.name + ".sync-tmp")
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)
        return
    # mkstemp 创建时即限制权限，不能先以默认 umask 写入密钥再 chmod。
    # 随机文件名和独占创建也避免沿用残留的临时文件或跟随同名链接。
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent,
                                         prefix=f".{path.name}.", suffix=".sync-tmp", delete=False) as f:
            tmp = Path(f.name)
            f.write(text)
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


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


def read_folder(root: Path) -> tuple[str | None, float]:
    """整个文件夹 → 一份文字（JSON：相对路径 → 内容；不是文字的用 b64: 开头）。没有这个文件夹 / 是空的 → None。
    顺序固定，同样的文件夹每次得到一模一样的一份（指纹才对得上）。"""
    import base64
    import json
    if not root.is_dir():
        return None, 0.0
    files: dict[str, str] = {}
    newest = 0.0
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if not p.is_file() or any(part in SKILL_SKIP for part in rel.parts):
            continue
        try:
            st = p.stat()
            if st.st_size > SKILL_FILE_MAX:
                continue
            raw = p.read_bytes()
        except OSError:
            continue
        try:
            files[rel.as_posix()] = raw.decode("utf-8")
        except UnicodeDecodeError:
            files[rel.as_posix()] = "b64:" + base64.b64encode(raw).decode("ascii")
        newest = max(newest, st.st_mtime)
    if not files:
        return None, 0.0
    return json.dumps({"files": files}, ensure_ascii=False, sort_keys=True), newest


def write_folder(root: Path, body: str, prune: bool = True) -> None:
    """一份文字 → 文件夹：照着写，那份里没有的文件删掉（覆盖前 sync 已经把整份原样备份过）。
    路径只认文件夹里面的（带 .. 或绝对路径的跳过），跳过的子目录（evals 等）不碰。"""
    import base64
    import json
    data = json.loads(body)
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        raise ValueError("技能那份格式不对")
    root.mkdir(parents=True, exist_ok=True)
    keep: set[Path] = set()
    for rel, text in files.items():
        parts = Path(str(rel)).parts
        if not parts or Path(str(rel)).is_absolute() or ".." in parts or any(x in SKILL_SKIP for x in parts):
            continue
        dest = root.joinpath(*parts)
        raw = base64.b64decode(text[4:]) if str(text).startswith("b64:") else str(text).encode("utf-8")
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            if dest.is_file() and dest.read_bytes() == raw:
                keep.add(dest)
                continue
        except OSError:
            pass
        tmp = dest.with_name(dest.name + ".sync-tmp")
        tmp.write_bytes(raw)
        os.replace(tmp, dest)
        keep.add(dest)
    for p in (sorted(root.rglob("*"), reverse=True) if prune else []):
        rel = p.relative_to(root)
        if any(part in SKILL_SKIP for part in rel.parts):
            continue
        if p.is_file() and p not in keep and p.stat().st_size <= SKILL_FILE_MAX:
            p.unlink()
        elif p.is_dir() and not any(p.iterdir()):
            p.rmdir()


def _locked(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        with self._sync_lock:
            return method(self, *args, **kwargs)
    return call


class SettingsSync:
    def __init__(self, data_dir: Path, env_path: Path, on_applied: Callable[[list[str]], None] | None = None,
                 device: str = "", clock: Callable[[], float] = time.time, local_settings_lock=None):
        self.data_dir = Path(data_dir)
        self.env_path = Path(env_path)
        self.root = self.data_dir / "pi"
        self.state_path = self.root / "settings_sync.json"
        self.on_applied = on_applied
        self.local_settings_lock = local_settings_lock
        self.device = (device or socket.gethostname() or "")[:200]
        self.clock = clock
        self.status: dict = {"last": 0.0, "restored": [], "restored_at": 0.0, "pushed": [], "problems": []}
        self._sync_lock = threading.RLock()
        self.asks: dict[str, dict] = {}                     # 等他选用哪份的（名字 → 两边的情况），每次同步重新算

    # ---------- 本机 ----------
    def path(self, name: str) -> Path:
        rel = next(r for n, r, _ in SYNCED if n == name)
        return self.env_path if rel is None else self.data_dir / rel

    def read(self, name: str) -> tuple[str | None, float]:
        p = self.path(name)
        if p.name and str(next(r for n, r, _ in SYNCED if n == name) or "").endswith("/"):
            return read_folder(p)
        try:
            return p.read_bytes().decode("utf-8"), p.stat().st_mtime
        except FileNotFoundError:
            return None, 0.0
        except (OSError, UnicodeDecodeError) as e:
            self._problem(name, f"读不了本机的文件：{e}")
            return None, 0.0

    def _local_guard(self, name: str):
        # 只覆盖参加这些锁的同进程写入；不应在持锁时等待云端网络。
        if name == "settings" and self.local_settings_lock is not None:
            return self.local_settings_lock
        if name == "env":
            from .config import _env_write_lock
            return _env_write_lock
        return contextlib.nullcontext()

    def _put_local(self, name: str, body: str, merge: bool = False) -> None:
        p = self.path(name)
        if str(next(r for n, r, _ in SYNCED if n == name) or "").endswith("/"):
            write_folder(p, body, prune=not merge)
        else:
            _write(p, body, private=name in PRIVATE)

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
    @_locked
    def sync(self, client, force: bool = False) -> dict:
        """和云端对一遍。force = 一直在变的那几样也马上发（退出、点“立即同步”）。返回这次拉了 / 发了哪些。"""
        st = self._state()
        cloud = {x["name"]: x for x in (client.rpc("pi_settings_list") or {}).get("settings", [])}
        now = self.clock()
        pull: list[str] = []
        push: list[tuple[str, str, str, int, bool]] = []      # 名字, 发的内容, 本机指纹, base_rev, force
        asks: dict[str, dict] = {}
        first: set[str] = set()
        pull_snapshot: dict[str, str | None] = {}
        for name, _, _ in SYNCED:
            text, mtime = self.read(name)
            mine = st.get(name)
            c = cloud.get(name)
            lsha = sha(text) if text is not None else None
            pull_snapshot[name] = lsha
            if c is None:
                if text is not None:
                    push.append((name, _outgoing(name, text), lsha, 0, False))
                continue
            if text is not None and sha(_outgoing(name, text)) == c["sha"]:
                st[name] = {"rev": c["rev"], "local": lsha}           # 内容本来就一样：记下对上了
                continue
            if isinstance(mine, dict) and mine.get("pull_blocked"):
                asks[name] = self._ask(name, c, mtime)
                continue
            if mine is None or text is None:
                pull.append(name)                                     # 新电脑 / 本机没有：用云端的
                if mine is None:
                    first.add(name)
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
                with self._local_guard(name):
                    local, local_mtime = self.read(name)
                    current_sha = sha(local) if local is not None else None
                    if current_sha != pull_snapshot[name]:
                        # 获取云端期间本机又变了，不能按过期判断覆盖；保留选择直到用户处理。
                        st[name] = {**(st.get(name) or {}), "pull_blocked": True}
                        asks[name] = self._ask(name, x, local_mtime)
                        self._problem(name, "读取云端期间本机文件发生变化，请核对冲突后选择。")
                        continue
                    body = _incoming(name, body, local)
                    if local is not None and local != body:
                        self._backup(name, local)
                    # 文件夹（技能）第一次和云端对上、本机已经有一些：两边合起来，不删本机独有的（合好的下次发上去）
                    merge = name in first and local is not None and name.endswith("_files")
                    if local != body:
                        self._put_local(name, body, merge=merge)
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
        text, mtime = self.read(name)
        local_sha = sha(text) if text is not None else None
        rev = int(cloud.get("rev") or 0)
        old = self.asks.get(name) or {}
        same = old.get("_local_sha") == local_sha and old.get("_rev") == rev
        return {"name": name, "label": label, "device": str(cloud.get("device") or ""),
                "cloud_at": float(cloud.get("saved_at") or 0), "local_at": float(mtime or 0),
                "local_exists": text is not None,
                "token": old.get("token") if same and old.get("token") else secrets.token_urlsafe(24),
                "_local_sha": local_sha, "_rev": rev}

    @_locked
    def resolve(self, client, name: str, keep: str, token: str | None = None) -> dict:
        """他点了用哪份：keep = "local"（这台电脑的发上去）/ "cloud"（云端的拉下来，本机原文先备份）。"""
        if name not in self.asks:
            raise ValueError("这一项现在没有冲突")
        if keep not in ("local", "cloud"):
            raise ValueError("keep 只能是 local 或 cloud")
        ask = self.asks[name]
        if token is not None and (not token.isascii() or not secrets.compare_digest(token, ask["token"])):
            raise ValueError("冲突已变化，请重新读取后再选择")
        local, _ = self.read(name)
        if (sha(local) if local is not None else None) != ask.get("_local_sha"):
            raise ValueError("本机设置已变化，请重新同步并核对冲突")
        st = self._state()
        now = self.clock()
        if keep == "cloud":
            got = (client.rpc("pi_settings_get", names=[name], prev=False) or {}).get("settings", [])
            x = next((g for g in got if g.get("name") == name), None)
            if x is None or x.get("body") is None or sha(x["body"]) != x.get("sha"):
                raise ValueError("云端那份读不到了，稍后再试")
            if int(x.get("rev") or 0) != ask["_rev"]:
                raise ValueError("云端设置已变化，请重新同步并核对冲突")
            with self._local_guard(name):
                # 网络读取期间也可能有人修改本机文件；只在仍为已核对版本时继续。
                local, _ = self.read(name)
                if (sha(local) if local is not None else None) != ask.get("_local_sha"):
                    raise ValueError("本机设置已变化，请重新同步并核对冲突")
                body = _incoming(name, x["body"], local)
                if local is not None and local != body:
                    self._backup(name, local)
                self._put_local(name, body)
                st[name] = {"rev": x["rev"], "local": sha(body), "pushed_at": now}
            self.status.update(restored=[name], restored_at=now)
            if self.on_applied:
                self.on_applied([name])
        else:
            if local is None:
                raise ValueError("本机文件已不存在，无法选择本机版本")
            text = local
            r = client.rpc("pi_settings_put", name=name, body=_outgoing(name, text), base_rev=ask["_rev"],
                           device=self.device, force=False) or {}
            if r.get("status") not in ("applied", "same"):
                raise ValueError(f"云端没收下：{r.get('error') or r}")
            st[name] = {"rev": r["rev"], "local": sha(text), "pushed_at": now}
            self.status["pushed"] = [name]
        self._save_state(st)
        self.asks.pop(name, None)
        return {"name": name, "keep": keep}

    @_locked
    def summary(self) -> dict:
        st = self._state()
        names = {n: label for n, _, label in SYNCED}
        return {"items": [{"name": n, "label": names[n], "synced": n in st} for n, _, _ in SYNCED],
                "last": self.status["last"],
                "restored": [names.get(n, n) for n in self.status["restored"]],
                "restored_at": self.status["restored_at"],
                "problems": [{"label": names.get(p["name"], p["name"]), "text": p["text"]} for p in self.status["problems"]],
                "asks": [{k: v for k, v in ask.items() if not k.startswith("_")} for ask in self.asks.values()]}
