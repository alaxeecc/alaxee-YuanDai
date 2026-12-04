"""远黛网页界面的本机服务：python -m yuandai 启动后在浏览器里使用。

- 默认只监听本机 127.0.0.1，局域网里的其他设备访问不到。
- 只接受 Host 为 localhost / 127.0.0.1 的请求，并拒绝其他网站发起的跨站请求
  （防止你浏览别的网页时，那个网页偷偷调用远黛）。
- 设置保存在 data/settings.local.yaml，API Key 保存在 .env，两者都不会被 git 提交；
  Key 只从浏览器发到本机，界面上只显示末尾 4 位。
"""
from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import hashlib
import json
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from dataclasses import replace as dc_replace
from pathlib import Path
from typing import Any, Callable

import httpx
import yaml
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import camera as cam
from . import config as cfg
from . import evals
from . import face as fc
from . import ue_body
from . import gestures
from . import hello as hl
from . import improve as imp
from . import life
from . import local_brain as lb
from . import net as netmod
from .net import NET
from . import memory_exam
from . import pi_cloud as pc
from . import diagnostics as diag
from . import api_health
from . import free_pool
from . import routing
from . import usage
from . import voice as vc
from . import share as sh
from . import skill_evals as se
from . import skills_install as si
from . import world as wd
from .chats import ChatStore
from .agent import Agent, StepRecord
from .extensions import Extensions
from .mcp_client import validate_config_text
from .memory import FileMemoryService, Memory
from .evolve import Evolver, brief_case, brief_change
from .memory_keeper import MemoryKeeper
from .models import OpenAICompatibleClient, explain_error, is_local_url, vendor_headers
from .providers import (
    NEW_CUSTOM,
    PROVIDERS,
    all_providers,
    clean_customs,
    default_name,
    get_provider,
    guess_provider,
    key_env_for_new,
    migrate_legacy_custom,
    new_custom_id,
)
from .tasks import INTERRUPTED, RESUMABLE, STOPPED, STATUS_TEXT, TaskStore, check_sequence, summarize

WEBUI_DIR = Path(__file__).resolve().parent / "webui"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


class CodeWatch:
    """记录启动时加载的程序文件（Python 代码 + 网页文件），之后能发现“文件已更新，但运行的还是旧程序”。

    只有内容真的变了才算更新：先比大小和修改时间，变了再比内容。启动时某个文件恰好被占用
    （杀毒软件扫描、OneDrive 同步等）读不到时，以之后第一次读到的内容为准，避免误报。
    """

    SUFFIXES = (".py", ".html", ".js", ".css")

    def __init__(self, pkg: Path | None = None):
        self.pkg = pkg or Path(__file__).resolve().parent
        self.base: dict[str, list] = {}          # 相对路径 → [大小, 修改时间, 内容指纹或 None]
        for rel, f in self._files():
            st = self._stat(f)
            if st:
                self.base[rel] = [st[0], st[1], self._digest(f)]
        h = hashlib.sha256()
        for rel in sorted(self.base):
            h.update(rel.encode())
            h.update((self.base[rel][2] or "?").encode())
        self.version = h.hexdigest()[:12]

    def _files(self):
        for f in sorted(self.pkg.rglob("*")):
            if f.suffix in self.SUFFIXES and "__pycache__" not in f.parts and f.is_file():
                yield f.relative_to(self.pkg).as_posix(), f

    @staticmethod
    def _stat(f: Path):
        try:
            st = f.stat()
            return st.st_size, st.st_mtime_ns
        except OSError:
            return None

    @staticmethod
    def _digest(f: Path) -> str | None:
        for _ in range(3):
            try:
                return hashlib.sha256(f.read_bytes()).hexdigest()
            except OSError:
                time.sleep(0.05)
        return None

    def changed(self) -> list[str]:
        """启动后内容有变化的文件（新增、删除、修改）。"""
        out, seen = [], set()
        for rel, f in self._files():
            seen.add(rel)
            st = self._stat(f)
            b = self.base.get(rel)
            if st is None:
                continue
            if b is None:
                out.append(rel)
                continue
            if (st[0], st[1]) == (b[0], b[1]):
                continue
            d = self._digest(f)
            if d is None:
                continue
            if b[2] is None or b[2] == d:        # 启动时没读到，或只是修改时间变了
                b[0], b[1], b[2] = st[0], st[1], d
                continue
            out.append(rel)
        out += [rel for rel in self.base if rel not in seen]
        return out


CODE = CodeWatch()
RUNNING_VERSION = CODE.version


def _snapshot_webui() -> dict[str, bytes]:
    """启动时把网页的 html / js / css 读进内存，之后一直用这一份。

    更新了程序文件但还没重启时，网页仍是和后台配套的旧版（顶上提示重启），
    不会出现“新网页 + 旧后台”对不上、按钮点了没反应的情况。图片等其他文件照常从磁盘读。"""
    out: dict[str, bytes] = {}
    for f in WEBUI_DIR.rglob("*"):
        if f.suffix in (".html", ".js", ".css") and f.is_file():
            try:
                out[f.relative_to(WEBUI_DIR).as_posix()] = f.read_bytes()
            except OSError:
                pass
    return out


WEB_SNAPSHOT = _snapshot_webui()
_WEB_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}


def _web_file(rel: str):
    data = WEB_SNAPSHOT.get(rel)
    if data is not None:
        return Response(data, media_type=_WEB_TYPES[Path(rel).suffix])
    root = WEBUI_DIR.resolve()
    path = (WEBUI_DIR / rel).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404, "没有这个文件")
    return FileResponse(path)
RESTART_CODE = 75   # 和 launch.py 一致：退出码为它时，启动器会重新启动远黛


# ---------------------------------------------------------------- 状态

NOTE_TIMEOUT = 60   # 录一条语音条最多等多久（秒）：本机朗读和大脑抢显卡时会慢


def _dropped_text(d) -> str:
    """进化记录里换掉的经验：记进文件后是 {"id", "content"}（evolve._log_change），旧的写法是 (id, content)。"""
    if isinstance(d, dict):
        return str(d.get("content", ""))
    return str(d[1]) if isinstance(d, (list, tuple)) and len(d) > 1 else str(d)


_DIGITS_RE = re.compile(r"\d+")   # 出错记录里同一个接口算一种（路径里的编号换掉）


class AppState:
    """进程内唯一的远黛实例。改设置时重建模型与工具，保留会话和记忆。"""

    MIND_EVERY: float | None = 2.0   # mind 线程多久看一次“该不该想想了 / 要不要说”（秒）；None 表示不自动看（测试用）

    def __init__(self, config_path: Path | None = None, env_path: Path | None = None,
                 local_path: Path | None = None, environ: dict[str, str] | None = None,
                 builtin_skills: Path | None = None):
        self.config_path = config_path
        self.env_path = env_path or cfg.DEFAULT_ENV_PATH
        self.local_path = local_path or cfg.DEFAULT_LOCAL_PATH
        self.environ = environ  # 测试时传入；None 表示用真实环境变量
        self.lock = threading.Lock()
        self.busy = False
        self.reload_pending = False      # 她回答时改的设置：已经存好，这一轮说完再换上（apply_settings）
        self.after_turn: list = []       # 她回答时点的“更新”“重启”：这一轮说完再做（turn_over）
        self.taking_added = False            # 打字聊天的这一轮还收不收他补充的话（/api/chat/add）
        self.stop_event = threading.Event()
        self.agent: Agent | None = None
        self.memory: FileMemoryService | pc.CloudMemoryService | None = None
        self.pi: pc.PIManager | None = None          # 云端记忆（pi_cloud.py）
        self.keeper: MemoryKeeper | None = None
        self.evolver: Evolver | None = None
        self.keeper_delay = 20.0                 # 对话停下来多少秒后自动整理记忆（测试时调短）
        self.extensions: Extensions | None = None
        self.builtin_skills = builtin_skills
        self.tasks: TaskStore | None = None
        self.problems: diag.Problems | None = None     # 程序自己出的错（diagnostics.py），跟任务记录一起发云端
        self.chats: ChatStore | None = None      # 以前的对话（chats.py）
        self.chat_id = ""                        # 现在开着的是哪一段对话
        self.interrupted: list[str] = []
        self.eval_status: dict = {"running": False}
        self.eval_stop = threading.Event()
        self.eval_suite: Path | None = None      # 测试时可换成别的任务集
        self.talk_suite: Path | None = None      # 说话违和检查的题（None：evals/talk_checks.yaml）
        self.memory_exam: Path | None = None     # 测试时可换成别的记忆考试题
        self.eval_llm_factory = None             # 测试时可换成假模型；None 表示用当前设置的模型
        self.venture_llm_factory = None          # 测试：做项目用的假模型
        self.reviewing = False                   # 正在每天复盘（evolve.daily_review）
        self.sorting_core = False                # 正在判断哪些记忆该常记着（memory_core）
        self._core_checked = 0.0
        self.reminding = False                   # 正在说到点的事（reminders）
        self.venturing = False                   # 正在做她自己的项目（ventures）
        # 交接：他点了“现在去做”，正在她的浏览器里注册/登录/收验证码。这段时间她的项目、自动看价都不碰浏览器，
        # 他点“做好了”（或者过了 HANDOFF_MAX 秒）才放开
        self.handoff_until = 0.0
        self._handoff_chat_at = 0.0              # 交接是她在聊天里发起的（show_him_page）：他下一句话就算弄好了
        # 她的浏览器平时不开窗口（--headless）；交接时临时开着窗口重开，这里记着原来那段配置，弄好、闲下来再换回去
        self._browser_hidden_spec: dict | None = None
        self._browser_shown_at = 0.0
        self._venture_checked = 0.0
        self.venture_last: dict = {}
        self.venture_now = ""                    # 正在做的项目编号（赚钱面板上标“正在做”）
        self.flipwatching = False                # 程序自己在读盯着的价（flips.py，不用模型；用浏览器）
        self._flipwatch_checked = 0.0
        self.latering = False                    # 正在接着做答应他的事（later.py）
        self.later_llm_factory = None            # 测试：接着做事用的假模型
        self.later_last: dict = {}
        self.repair = None                       # 她自己修程序（self_repair.py）
        self.repairing = False
        self.repair_root: Path | None = None     # 测试：换成临时的 git 仓库（None：程序文件夹）
        self.workbench = None                     # 她的工作台（workbench.py）
        self.repair_llm_factory = None           # 测试：修程序用的假模型
        self.repair_last: dict = {}
        self._repair_checked = 0.0
        self.updates = None                      # 程序版本和更新（updates.py）
        self.update_root: Path | None = None     # 测试：换成临时的 git 仓库
        self.update_auto = os.environ.get("YUANDAI_LAUNCHER") == "1"   # 双击打开的才在后台查新版（测试不连网）
        self.updating = False
        self.restart_fn: Callable[[], None] | None = None   # 退出让启动器重开（create_app 设）
        self.can_restart: Callable[[], bool] = lambda: False  # 是双击打开的（启动器会重开她）
        self.voice_active: Callable[[], bool] = lambda: False   # 正在语音通话（create_app 设）
        self._update_tried_at = 0.0
        self.desktop_notify: Callable[[str], None] | None = None   # 桌面右下角弹通知（desktop.py 设置）
        self.started_at = time.time()
        self.study_auto = True                   # 自动整理完有该练的题就练（测试里可以关掉）
        self.skill_eval_status: dict = {"running": False}
        self.skill_eval_stop = threading.Event()
        self.skill_install_client: httpx.Client | None = None   # 测试时换成假的 GitHub
        self.secret_check_transport: httpx.BaseTransport | None = None   # 测试时换成假的平台接口（核对 Token）
        self.world_hub: wd.WorldHub | None = None
        self.world_definition: Path | None = None   # 测试时可换成别的世界定义
        self.improve_status: dict = {"running": False}
        self.improve_stop = threading.Event()
        # 她自己过日子（life.py）和主动找你说话（share.py）
        self.sharer: sh.Sharer | None = None
        self.sharing = False
        self.thinking_life = False
        self.outing = False                      # 她正在自己上网（outing.py）
        self.outing_llm_factory = None           # 测试：上网用的假模型（None：后台的事的模型）
        self.outing_tool = None                  # 测试：假的搜索 / 读网页（None：她的工具）
        self.outing_last: dict = {}
        self.mind_every: float | None = self.MIND_EVERY
        self.client_factory = OpenAICompatibleClient   # 模型客户端（测试里换成假的）
        self.background: object | None = None          # 后台的事用的模型（routing.py）；None = 用日常模型
        self.ledger: usage.UsageLedger | None = None    # 记账（usage.py）
        self.health: api_health.Health | None = None   # 每个接口用得怎么样（api_health.py）
        self.free_checking = False
        self.pool: free_pool.FreePool | None = None    # 免费模型池（free_pool.py）
        self.model_transport: httpx.BaseTransport | None = None   # 测试时换成假的模型服务（拉列表、试模型）
        self.gate: usage.Gate | None = None
        self.heavy = usage.HeavyApps(lambda: self.cost()["heavy_apps"])   # UE 开着没有
        # 她自己运行的本机模型（local_brain.py）：跟着远黛开关，UE 开着时让出显卡
        self.brain: lb.LocalBrain | None = None
        self.patience = None                     # 他能等多久（patience.py，从他的反应学的）
        self._turn: dict | None = None           # 正在回答的这一轮：什么时候开始、用没用工具、他催没催
        self._last_turn: dict | None = None
        self.brain_popen = None                  # 测试时换成假的进程（还有下面几个）
        self.brain_runner = self.brain_processes = self.brain_hardware = self.brain_roots = None
        self.brain_transport: httpx.BaseTransport | None = None
        self.brain_every = 5.0
        from .voice_ready import VoiceReady
        self.voice_ready = VoiceReady()          # 随时待命 / 释放内存：识别模型留不留在内存里（voice_ready.py）
        self.tts = None                          # 本机朗读（local_tts.py）：和本机大脑用同一个 llama.cpp 引擎
        self.brain_stop = threading.Event()
        self.mind_stop = threading.Event()
        self.presence: dict[str, dict] = {}       # 开着的远黛页面：{"visible", "since", "seen"}
        self.presence_lock = threading.Lock()
        self.in_call = lambda: False              # 语音通话中？（create_app 里接上）
        # UE5 里的脸（face.py）：表情、口型一直在算，打开“UE5 形象”才发给 Unreal
        self.face = fc.FaceDriver()
        self.face_sender: fc.FaceSender | None = None
        # 摄像头（camera.py）：你在不在、你在屏幕前的哪个位置；Windows Hello（hello.py）：重要操作前确认是你
        self.camera: cam.CameraWatcher | None = None
        self.camera_factory = lambda c: cam.CameraWatcher(c["source"], c["index"], c["mirror"],
                                                          on_event=self._camera_event, on_viewer=self.face.viewer)
        self.camera_back: dict = {}          # 你最近一次回到电脑前：{"at", "away", "done"（她已经反应过了）}
        self.hello = hl.WindowsHello()
        self.reload()

    def cost(self) -> dict:
        """花费与省钱的设置（usage.resolve）。"""
        s = getattr(self, "settings", None)
        return getattr(s, "cost", None) or usage.resolve({})

    def load(self) -> cfg.Settings:
        return cfg.load_settings(self.config_path, self.env_path, self.environ, self.local_path)

    def customs(self) -> list[dict]:
        """用户添加的自定义接口（可以有多个）。"""
        return clean_customs(cfg.read_local_settings(self.local_path).get("custom_providers"))

    def apply_settings(self) -> bool:
        """改好的设置生效（12-04 他：“体检完了回答问题时用不上，卡在这”）。
        她没在回答：马上换上。在回答：页面上马上看到新的设置（self.settings 先读进来），
        换模型等这一轮说完（turn_over）——中途换掉 Agent，这一轮的话会记到旧的那个上、丢掉，补充的话也会送错地方。
        返回 True = 已经生效；False = 存好了，她说完这句就换上。"""
        with self.lock:
            if not self.busy:
                self.reload_pending = False
                self.reload()
                return True
            self.reload_pending = True
            with contextlib.suppress(Exception):
                self.settings = self.load()
            return False

    def turn_over(self) -> None:
        """一轮说完（busy 已经放下）：她回答时改的设置现在换上；她回答时点的更新、重启现在做。"""
        if self.reload_pending:
            with self.lock:
                if self.reload_pending and not self.busy:
                    self.reload_pending = False
                    try:
                        self.reload()
                    except Exception:  # noqa: BLE001
                        diag.report_exc("说完后换上设置")
        if self.after_turn and not self.busy:
            jobs, self.after_turn = self.after_turn, []
            for job in jobs:
                try:
                    job()
                except Exception:  # noqa: BLE001
                    diag.report_exc("说完后更新或重启")

    def wait_idle(self, seconds: float = 3.0) -> bool:
        """等她这一轮收尾（网页刚点了“停止”、马上又点“新对话”时，服务端还差一点点才放下 busy）。"""
        end = time.monotonic() + seconds
        while self.busy and time.monotonic() < end:
            time.sleep(0.05)
        return not self.busy

    def _settings_restored(self, names: list[str]) -> None:
        """云端的设置拉下来了（换了电脑、或者在另一台电脑上改过）：等她这一轮说完，重新读设置、重连外部服务，马上生效。"""
        def apply() -> None:
            for _ in range(1800):                       # 她在回答：最多等半小时，不在半句话中间换掉她
                if not self.busy:
                    break
                time.sleep(1)
            try:
                with self.lock:
                    self.reload()
                if self.extensions and ({"mcp", "platforms", "env"} & set(names)):
                    self.extensions.mcp.reload(wait=False, force=not self.busy)
            except Exception as e:  # noqa: BLE001  拉下来的设置有问题也不能把远黛弄挂
                diag.report_exc("套用云端设置", e, echo=False)
        threading.Thread(target=apply, name="settings-restored", daemon=True).start()

    def reload(self) -> None:
        local = cfg.read_local_settings(self.local_path)
        if migrate_legacy_custom(local):   # 旧版的单个“自定义接口”转成列表里的一项，Key 不变
            cfg.write_local_settings(local, self.local_path)
        removed = cfg.drop_hidden(local)   # 页面已经拿掉的设置（复杂任务模型、预算……）：从文件里删掉，删前另存一份
        if removed:
            with contextlib.suppress(OSError):
                Path(self.local_path).with_name("hidden_settings_removed.yaml").write_text(
                    "# 这些设置界面上早就没有了，却还在起作用；2026-12-02 按他的要求删掉。\n"
                    + yaml.safe_dump(removed, allow_unicode=True, sort_keys=False), encoding="utf-8")
            cfg.write_local_settings(local, self.local_path)
        settings = self.load()
        NET.configure(settings.network.get("mode", "auto"), settings.network.get("proxy", ""))   # 上网（net.py）
        # 云端记忆：登录过一次（本机记忆已经搬上云端）以后，记忆一律走云端；没登录时改动先存在本机待发送
        pi_root = settings.data_dir / "pi"
        if self.pi is None or self.pi.root != pi_root:
            if self.pi:
                self.pi.stop()
            pi_local = local.get("pi") if isinstance(local.get("pi"), dict) else {}
            self.pi = pc.PIManager(settings.data_dir, str(pi_local.get("url") or ""),
                                   self.env_values().get(pc.KEY_ENV, ""))
            # 他的设置跟着账号走（cloud_settings.py，12-04）：登录后和云端对一遍，换电脑登录就是上次的样子
            from .cloud_settings import SettingsSync
            self.pi.settings = SettingsSync(settings.data_dir, self.env_path, on_applied=self._settings_restored)
        cloud = self.pi.migrated
        memory_path = pi_root / "cache.jsonl" if cloud else settings.memory_file
        if self.memory is None or self.memory.path != memory_path:
            self.memory = pc.CloudMemoryService(pi_root) if cloud else FileMemoryService(settings.memory_file)
            if cloud:
                self.pi.attach(self.memory, self._cloud_task_stores)
            if self.keeper:
                self.keeper.cancel()
            # 她自己进化的地基（evolve.py）：自动整理每整理完一批，顺便记下真实成绩、把被你指出做错的那次变成她自己的题
            self.evolver = Evolver(settings.data_dir, llm_getter=self.background_llm, memory_getter=lambda: self.memory,
                                   trace_getter=lambda tid: self.tasks.events(tid) if self.tasks is not None else [])
            self.keeper = MemoryKeeper(
                self.memory, settings.chat_log, settings.data_dir / "memory" / "keeper.json",
                llm_getter=self.background_llm, enabled=lambda: self.settings.memory_auto,
                busy=self.keeper_busy, delay=self.keeper_wait, on_batch=self._on_keeper_batch,
                followups=lambda: getattr(self.agent, "reminders", None) if self.agent is not None else None,
                on_reminded=self._on_reminded,
                mood=lambda: getattr(self.agent, "mood", None) if self.agent is not None else None)
        if self.extensions is None or self.extensions.data_dir != settings.data_dir:
            # 技能和外部服务与模型无关：换模型、改设置时保留连接，只有数据目录变了才重建
            if self.extensions:
                self.extensions.close()
            self.extensions = Extensions(settings.data_dir, env_path=self.env_path, environ=self.environ,
                                         builtin_skills=self.builtin_skills, work_root=settings.working_dir)
            try:                                       # 他装的技能里已知坏了 / 要付费 Key 的：收进“已删除”（能恢复），换自带的
                from . import skill_fixes
                skill_fixes.apply(self.extensions.skills, settings.data_dir, self.env_values())
            except Exception as e:  # noqa: BLE001  检查不了不影响启动
                print(f"检查技能出错：{e}", file=sys.stderr)
            self.extensions.start(wait=False)
        # 当前对话：改设置时沿用内存里的；刚启动（包括“立即重启”）时从 data/chats 里上次开着的那段恢复
        if self.chats is None or self.chats.root != settings.data_dir / "chats":
            self.chats = ChatStore(settings.data_dir / "chats")
            self.chat_id = ""
        history = self.agent.history if self.agent else self._load_session(settings)
        earlier = self.agent.earlier.dump() if self.agent else getattr(self, "_earlier_loaded", None)
        if self.tasks is None or self.tasks.root != settings.data_dir / "tasks":
            # 任务记录：启动时把上次没结束的任务标记为“被中断”，之后可以在“任务”页继续
            self.tasks = TaskStore(settings.data_dir / "tasks")
            self.interrupted = self.tasks.recover()
        if self.problems is None or self.problems.store.root != settings.data_dir / "diagnostics":
            self.problems = diag.Problems(settings.data_dir / "diagnostics")
            diag.install(self.problems)
        self._reload_world(local, settings)
        self._reload_avatar(local)
        self._reload_camera(local)
        session_id = self.agent.session_id if self.agent else ""
        # 花了多少钱（usage.py）：每次问模型记一笔；省钱的规矩（预算、UE 开着时本机模型让出显卡）由 gate 把关
        if self.ledger is None or self.ledger.root != settings.data_dir / "usage":
            self.ledger = usage.UsageLedger(settings.data_dir / "usage", overrides=lambda: self.cost()["prices"])
            usage.set_ledger(self.ledger)
        if self.health is None or self.health.path != settings.data_dir / "api_health.json":
            self.health = api_health.Health(settings.data_dir / "api_health.json")
        api_health.set_health(self.health)
        gate = self.gate = usage.Gate(self.cost, self.ledger, self.heavy)
        if self.pool is None or self.pool.path != settings.data_dir / "free_pool.json":
            self.pool = free_pool.FreePool(settings.data_dir / "free_pool.json")
        # 按任务选模型（routing.py）：日常（带后备）、复杂任务、后台的事、备用、检查员；后面接上免费模型池
        llms = routing.build(settings, self.client_factory(settings), self.client_factory, gate=gate,
                             pool=self.pool_clients if self.pool_on(local) else None)
        self.agent = Agent(settings, llms["main"], memory=self.memory,
                           extensions=self.extensions, tasks=self.tasks)
        self.agent.strong_llm, self.agent.verify_llm = llms["strong"], llms["verify"]
        # 在 UE 编辑器里运行 Python（ue_body.py）：打开了 UE5 形象才有这个工具
        ue_py = ue_body.python_tool(lambda: self.settings,
                                    lambda: self.avatar_settings(cfg.read_local_settings(self.local_path)))
        self.agent.tools.add_provider(lambda: [ue_py] if self.face_sender is not None else [])
        # 要他亲自登录、输验证码时把她的浏览器窗口显示给他（她的浏览器平时不开窗口）
        show_page = self._show_page_tool()
        self.agent.tools.add_provider(lambda: [show_page] if self._browser()[1] else [])
        # 账号密码本（logins.py）：他告诉她的密码存在他的云端数据库，登录时她自己取；云端登录了才有这两个工具
        self.agent.tools.add_provider(self._login_tools)
        self.background = llms["background"]
        self.vision = llms.get("vision")
        # 看图（vision.py）：设了“看图”就用它，没设就试日常模型
        from .vision import Looker
        self.agent.looker = Looker(lambda: self.vision or self.agent.llm, settings.data_dir / "media",
                                   settings.working_dir, has_vision_model=lambda: self.vision is not None,
                                   extra_dirs=[settings.data_dir / "mcp-files"])
        # 不只打字（expressive.py）：她收藏的表情包、录语音条
        from .expressive import Stickers
        self.agent.stickers = Stickers(settings.data_dir / "stickers")
        self.agent.voice_ready = self.voice_note_ready
        self.agent.voice_note = self.voice_note
        self.agent.chat_voice = self.chat_voice
        self.agent.voice_error = lambda: getattr(self, "voice_note_error", "")
        # 画画（painter.py）：硅基流动 Kolors，和语音识别同一个 Key
        from .painter import Painter
        self.agent.painter = Painter(self.env_values, settings.data_dir / "media",
                                     transport=getattr(self, "paint_transport", None))
        # 唱歌（singer.py）：本机 ACE-Step 1.5，照着她现在的声音唱；第一次让她唱时才开始下载
        from .singer import Singer
        if getattr(self, "singer", None) is None or self.singer.root != settings.data_dir / "singer":
            self.singer = Singer(settings.data_dir, ref=self._sing_ref, gpu=self._free_gpu,
                                 transport=getattr(self, "sing_transport", None),
                                 runner=getattr(self, "sing_runner", None) or subprocess.run)
        self.agent.singer = self.singer
                # 她自己修程序（self_repair.py）：他说程序哪里不对，或者她自己发现自带的工具一用就崩、摸索的经验也绕不过去
        from . import self_repair as sr
        if self.repair is None or self.repair.root != settings.data_dir / "self_repair":
            self.repair = sr.SelfRepair(settings.data_dir, lambda: self.repair_root or cfg.PROJECT_ROOT,
                                        notify=self._repair_notify, record=self._repair_record,
                                        pip_env=NET.subprocess_env)
        sr.register_tools(self.agent.tools, self.repair)
        # 她的工作台（workbench.py）：改他的 git 项目先拿副本、过了检查才合并；改别的文件先留底；装的 Python 包不进远黛自己的
        from . import workbench as wbm
        if self.workbench is None or self.workbench.data_dir != Path(settings.data_dir).resolve():
            self.workbench = wbm.Workbench(settings.data_dir, protected=lambda: [cfg.PROJECT_ROOT, self.repair_root])
            bench = self.workbench
            hook = (lambda: None) if os.environ.get("YUANDAI_NO_PY_HOOK") else bench.install_hook
            threading.Thread(target=lambda: (hook(), bench.prune()), daemon=True, name="workbench-start").start()
        wbm.register_tools(self.agent.tools, self.workbench)
        if self.updates is None:
            from . import paths
            from .updates import ReleaseUpdates, Updates
            if paths.installed() and self.update_root is None:     # 装好的程序：没有 git，从发布仓库更新
                self.updates = ReleaseUpdates(paths.installed(), lambda: self.settings.data_dir)
            else:
                self.updates = Updates(lambda: self.update_root or cfg.PROJECT_ROOT, env=NET.subprocess_env)
        if session_id:
            self.agent.session_id = session_id
        self.agent._history.extend(history)
        self.agent.earlier.load(earlier)
        self.agent.earlier.llm_getter = self.background_llm   # 记这次聊天前面说过的：用后台的模型
        self.agent.progress = lambda _line: None
        self.agent.world_prompt = self.world_prompt
        self.agent.world_parts = self.world_parts
        self.settings = settings
        if self.brain is None or self.brain.root != settings.data_dir / "brain":
            if self.brain is not None:
                self.brain.stop()
            kw = {"popen": self.brain_popen} if self.brain_popen is not None else {}
            for k in ("runner", "processes", "hardware", "roots"):
                if getattr(self, f"brain_{k}", None) is not None:      # 测试时换成假的
                    kw[k] = getattr(self, f"brain_{k}")
            self.brain = lb.LocalBrain(settings.data_dir, lambda: self.settings.brain, self.heavy,
                                       transport=self.brain_transport,
                                       idle=lambda: not self.busy and self.idle_for() >= lb.TUNE_IDLE,
                                       busy=lambda: bool(self.busy), **kw)
            lb.CURRENT = self.brain
            from . import local_tts as lt
            if self.tts is not None:
                self.tts.shutdown()
            brain = self.brain
            self.tts = lt.LocalTTS(settings.data_dir, engine=lambda: self.tts_engine(brain),
                                   get_engine=lambda: self.tts_get_engine(brain),
                                   popen=self.brain_popen or subprocess.Popen, transport=self.brain_transport,
                                   net=brain.net, processes=brain.processes, killer=lambda pid: brain.killer(pid))
            self.brain.voice_reserve = self.tts_reserve
            self.brain.voice_engine = self.tts_engine_pid
            from .patience import Patience
            self.patience = Patience(settings.data_dir / "patience.json")
            self.brain.patience_fn = lambda: self.patience.seconds("chat")
            self.brain.advisor = self.brain_advisor
            self.brain.away_for = self.idle_for                  # 他多久没说话了：设置页说还要等多久她才试
            from . import models as models_mod
            models_mod.local_trouble = self.brain.handle_trouble   # 本机大脑显存不够：让它多留显存重开，再问一次
            models_mod.timings_sink = self.brain.note_timings      # 每次答完新读了 / 写了多少：学他们聊天一句的真实工作量
            models_mod.think_cap = self.brain.think_cap            # 本机大脑写得慢：聊天少想 / 不想
            from . import context as context_mod
            context_mod.local_budget = self.brain.context_chars    # 本机大脑读得慢：发给它的内容少一点
        if self.world_hub is not None:
            self.world_hub.world.retry_soon()   # 换了模型/设置：上次没想成的，马上再想（不等 10 分钟）

    # ----- UE5 形象（face.py）
    @staticmethod
    def avatar_settings(local: dict) -> dict:
        a = local.get("avatar") if isinstance(local.get("avatar"), dict) else {}

        def num(key, default, lo, hi, cast):
            try:
                return min(hi, max(lo, cast(a.get(key, default))))
            except (TypeError, ValueError):
                return default
        return {"enabled": bool(a.get("enabled", False)),
                "host": str(a.get("host") or fc.DEFAULT_HOST).strip() or fc.DEFAULT_HOST,
                "port": num("port", fc.DEFAULT_PORT, 1, 65535, int),
                "body_port": num("body_port", fc.DEFAULT_BODY_PORT, 1, 65535, int),
                "subject": re.sub(r"[^\w.-]", "", str(a.get("subject") or "")) or fc.DEFAULT_SUBJECT,
                "lip_delay_ms": num("lip_delay_ms", int(fc.LIP_DELAY * 1000), -300, 1000, int),
                "head_motion": num("head_motion", 1.0, 0.0, 3.0, float)}

    def _reload_avatar(self, local: dict) -> None:
        a = self.avatar_settings(local)
        self.face.lip_delay = a["lip_delay_ms"] / 1000
        self.face.head_motion = a["head_motion"]
        s = self.face_sender
        target = (a["host"], a["port"], a["subject"])
        if s is not None and (not a["enabled"] or (s.host, s.port, s.subject) != target
                              or s.body_port != a["body_port"]):
            s.stop()
            s = self.face_sender = None
        if a["enabled"] and s is None:
            self.face_sender = fc.FaceSender(self.face, *target, body_port=a["body_port"])
            self.face_sender.start()

    def avatar_on(self) -> bool:
        return self.face_sender is not None

    # ----- 摄像头与 Windows Hello
    @staticmethod
    def camera_settings(local: dict) -> dict:
        c = local.get("camera") if isinstance(local.get("camera"), dict) else {}
        try:
            index = min(9, max(0, int(c.get("index", 0))))
        except (TypeError, ValueError):
            index = 0
        source = c.get("source") if c.get("source") in ("auto", "rgb", "ir") else "auto"
        return {"enabled": bool(c.get("enabled", False)), "source": source, "index": index,
                "mirror": bool(c.get("mirror", False))}

    @staticmethod
    def hello_settings(local: dict) -> dict:
        h = local.get("hello") if isinstance(local.get("hello"), dict) else {}
        return {"enabled": bool(h.get("enabled", False))}

    def _reload_camera(self, local: dict) -> None:
        c = self.camera_settings(local)
        w = self.camera
        if w is not None and (not c["enabled"] or (w.source, w.index, w.mirror) != (c["source"], c["index"], c["mirror"])):
            w.stop()
            w = self.camera = None
            self.face.viewer(None)
        if c["enabled"] and w is None:
            self.camera = self.camera_factory(c)
            self.camera.start()

    def _camera_event(self, kind: str, secs: float) -> None:
        """只要看到你就有反应：离开再回来（离开多久她知道），或者摄像头刚打开时你本来就在（secs == 0）。
        怎么反应、说不说话她自己决定。"""
        if kind == "arrived":
            first = secs <= 0
            self.camera_back = {"at": time.time(), "away": secs, "done": False, "first": first}
            self.face.greet("first" if first else "back")   # UE5 里：刚看到你轻轻笑一下 / 你回来了抬头笑

    def camera_presence(self):
        """摄像头正常工作时：你在不在（cam.Presence）；没开或出错时 None。"""
        return self.camera.presence() if self.camera is not None else None

    def back_note(self, now: float | None = None) -> str:
        """摄像头刚看到你：你从别处回来（离开了多久），或者摄像头刚打开时你本来就在（上次跟她说话是多久以前）。
        两分钟以后就不算“刚看到”了。"""
        now = time.time() if now is None else now
        b = self.camera_back
        if not b or now - b["at"] > 120:
            return ""
        if not b.get("first"):
            return f"他刚回到电脑前（离开了{away_text(b['away'])}）"
        sh_ = self.sharer
        if sh_ is None or not sh_.state_path.exists():
            last = "你们还没说过话"
        else:
            last = f"上次跟你说话是{away_text(max(0.0, now - sh_.last_user_at))}以前"
        return f"你刚看到他在电脑前（他不是离开后回来，是本来就在；{last}）"

    def back_pending(self, now: float | None = None) -> bool:
        """你刚回来、她还没反应过（说了或想了想没说都算反应过）。"""
        return bool(self.back_note(now)) and not self.camera_back.get("done")

    def _world_to_face(self, snap: dict) -> None:
        on = getattr(self, "world_enabled", False)
        hub = getattr(self, "world_hub", None)
        self.face.world_state(snap if on else None, hub.world.layout() if on and hub is not None else {})

    # ----- 屏幕小世界
    @staticmethod
    def world_settings(local: dict) -> dict:
        w = local.get("world") if isinstance(local.get("world"), dict) else {}
        return {"enabled": bool(w.get("enabled", True)), "closeup": bool(w.get("closeup", True)),
                "life_running": bool(w.get("life_running", True)), "outing": bool(w.get("outing", True))}

    def _reload_world(self, local: dict, settings: cfg.Settings) -> None:
        ws = self.world_settings(local)
        hub = self.world_hub
        if hub is not None and hub.world.dir != settings.data_dir / "world":
            hub.stop()
            hub = self.world_hub = None
        if hub is None:
            try:
                defn = wd.load_definition(self.world_definition)
                self.world_hub = wd.WorldHub(wd.World(settings.data_dir, defn))
            except Exception as e:  # noqa: BLE001 — 世界定义坏了：聊天照常，房间页显示原因
                self.world_error = f"{type(e).__name__}: {e}"
                return
        self.world_error = ""
        self.world_hub.world.configure(closeup=ws["closeup"], life_running=ws["life_running"])
        self.world_enabled = ws["enabled"]
        self.world_hub.on_state = self._world_to_face   # 她在房间里做自己的事、睡着时，UE5 里的脸跟着
        self._world_to_face(self.world_hub.world.snapshot())
        if self.sharer is None or self.sharer.world is not self.world_hub.world:
            self.sharer = sh.Sharer(self.world_hub.world)

    # ----- 她自己过日子 + 主动找你说话
    def touch_presence(self, key: str, visible: bool) -> None:
        """网页报到：它开着、是否在前台。"""
        now = time.time()
        with self.presence_lock:
            p = self.presence.get(key)
            if p is None or (visible and not p["visible"]):
                p = self.presence[key] = {"visible": visible, "since": now, "seen": now}
            p["visible"], p["seen"] = visible, now

    def drop_presence(self, key: str) -> None:
        with self.presence_lock:
            self.presence.pop(key, None)

    def present_since(self) -> float | None:
        now = time.time()
        with self.presence_lock:
            live = [p["since"] for p in self.presence.values() if p["visible"] and now - p["seen"] < sh.PRESENCE_TTL]
        page = min(live) if live else None
        seen = self.camera_presence()
        if seen is None:            # 没开摄像头：按网页判断
            return page
        if not seen.present or page is None:   # 开着摄像头：网页在前台，并且摄像头看到你在电脑前
            return None
        return max(page, seen.since or page)

    def note_user(self) -> None:
        if self.sharer is not None:
            self.sharer.note_user()

    # ----- 他能等多久（patience.py）：每一轮记下用了多久、他什么反应
    def turn_begin(self) -> None:
        self._turn = {"t0": time.time(), "tools": False, "judged": False}
        if self.brain is not None:
            with contextlib.suppress(Exception):
                self.brain.turn_begin()             # 从这里开始记这一句模型新读了 / 写了多少

    def turn_step(self, kind: str) -> None:
        if self._turn is not None and kind == "tool_call":
            self._turn["tools"] = True
        if self._turn is not None and kind == "reasoning":
            self._turn["thought"] = True

    def turn_end(self, result=None, interjected: bool = False) -> None:
        t, self._turn = self._turn, None
        if t is None or self.patience is None:
            return
        secs = time.time() - t["t0"]
        kind = "task" if (t["tools"] or getattr(result, "tool_calls", 0)) else "chat"
        if (kind == "chat" and not interjected and result is not None and getattr(result, "ok", False)
                and self.brain is not None and getattr(self.settings, "model", "") == lb.ALIAS):
            with contextlib.suppress(Exception):
                self.brain.note_turn(secs, thought=bool(t.get("thought")))   # 真实聊天一句多久（设置页给他看，思考上限也按它算）
        if not t["judged"] and not interjected and result is not None and getattr(result, "ok", False):
            self.patience.observe(kind, secs, "quiet")
        self._last_turn = {"end": time.time(), "secs": secs, "kind": kind}

    def turn_stopped(self) -> None:
        """他按了停止。"""
        t = self._turn
        if t is not None and self.patience is not None and not t["judged"]:
            t["judged"] = True
            self.patience.observe("task" if t["tools"] else "chat", time.time() - t["t0"], "stopped")

    def heard(self, text: str) -> None:
        """他说了一句话：等的时候催的、刚答完就嫌慢的，记下来（这么久已经太久了）。"""
        from .patience import sounds_impatient
        if self.patience is None or not sounds_impatient(text):
            return
        t, last = self._turn, self._last_turn
        if t is not None and not t["judged"]:
            t["judged"] = True
            self.patience.observe("task" if t["tools"] else "chat", time.time() - t["t0"], "nudged")
        elif last is not None and time.time() - last["end"] < 90 and not last.get("judged"):
            last["judged"] = True
            self.patience.observe(last["kind"], last["secs"], "nudged")

    def brain_advisor(self, prompt: str) -> str:
        """本机大脑规则管不了的问题，问谁想办法：设了云端的模型（复杂任务的、后台的、日常的）就用它，没有就问本机大脑自己。"""
        from .models import is_local_url
        cands = [getattr(self.agent, "strong_llm", None), self.background, getattr(self.agent, "llm", None)]

        def base(llm) -> str:
            for _ in range(5):
                chain = getattr(llm, "chain", None)
                if not chain:
                    break
                llm = chain[0][1]
            return str(getattr(getattr(llm, "settings", None), "base_url", "") or "")
        llm = next((c for c in cands if c is not None and base(c) and not is_local_url(base(c))), None) \
            or getattr(self.agent, "llm", None)
        if llm is None:
            raise RuntimeError("没有能用的模型")
        resp = usage.as_purpose("本机大脑想办法", lambda: llm.chat([{"role": "user", "content": prompt}], None))
        return str((resp or {}).get("content") or "")

    # 聊天和后台的事用的是同一台电脑上的模型：他停下来这么久，后台的事才去用模型。
    # 界面自检的假模型也在本机（127.0.0.1），3 分钟太久：它用 YUANDAI_LOCAL_QUIET 改短。
    LOCAL_QUIET = int(os.environ.get("YUANDAI_LOCAL_QUIET") or 180)

    def local_shared(self) -> bool:
        """聊天和后台的事都用本机模型（LocModel / LM Studio / Ollama……）：后台一问，他的下一句就要排队，
        本机模型记着的上一段对话（提示缓存）也会被挤掉，下一句得从头读一遍（他实测一句 78 秒）。"""
        from .models import is_local_url

        def url(llm) -> str:
            for _ in range(5):                    # RoutedLLM 可能套着 RoutedLLM
                chain = getattr(llm, "chain", None)
                if not chain:
                    break
                llm = chain[0][1]
            return str(getattr(getattr(llm, "settings", None), "base_url", "") or "")
        try:
            return self.agent is not None and is_local_url(url(self.agent.llm)) and is_local_url(url(self.background_llm()))
        except Exception:  # noqa: BLE001
            return False

    def keeper_wait(self) -> float:
        """对话停下来多久以后自动整理记忆：平时 keeper_delay（20 秒）；本机模型时等他停下来 LOCAL_QUIET 以后，不和聊天抢。"""
        return max(self.keeper_delay, self.LOCAL_QUIET) if self.local_shared() else self.keeper_delay

    def keeper_busy(self) -> bool:
        """整理记忆先等等：在回答；或者本机模型、正在语音通话（整理一次要用模型好几秒，他一开口就得排队）。"""
        if self.busy:
            return True
        try:
            return bool(self.in_call()) and self.local_shared()
        except Exception:  # noqa: BLE001
            return False

    def local_quiet(self) -> bool:
        """本机模型时：他正在聊（在回答，或者停下来还不到 LOCAL_QUIET，或者语音通话还没挂）就先别用模型做后台的事。
        通话里两句之间常常安静很久，后台这时去用模型，他再开口就得排队、还要从头读一遍对话。不是本机模型时总是 False。"""
        if not self.local_shared():
            return False
        if self.busy or self.idle_for() < self.LOCAL_QUIET:
            return True
        try:
            return bool(self.in_call())
        except Exception:  # noqa: BLE001
            return False

    def side_busy(self) -> bool:
        """评估或改进在跑：先不占用模型。"""
        return bool(self.eval_status.get("running")) or bool(self.improve_status.get("running"))

    def background_busy(self) -> bool:
        """后台有她自己在做的事（接着做答应他的、到点的、复盘、修程序、过日子……）：这些也写任务记录。
        云端 12-03：三件“接着做答应他的事”开始 2～3 分钟就被标成“被中断”（他打开任务页，_unstick 只看他在不在聊），
        其实还在做，十几分钟后才做完发给他。"""
        ev = getattr(self, "evolver", None)
        return any((self.latering, self.reminding, self.reviewing, self.venturing, self.sorting_core, self.repairing,
                    self.thinking_life, self.updating, getattr(self, "outing", False),
                    bool(self.skill_eval_status.get("running")),
                    ev is not None and bool(getattr(ev, "running", False))))

    def share_ctx(self) -> dict:
        return {"world_enabled": self.world_active() is not None,
                "busy": self.busy or self.sharing or self.side_busy(),
                "in_call": bool(self.in_call()), "present_since": self.present_since(),
                "camera_absent": (lambda p: p is not None and not p.present)(self.camera_presence()),
                "back": self.back_pending()}

    def think_once(self) -> dict:
        """该她想想了（手上的事做完了 / 遇到了什么 / 刚重新打开要回想）：问一次模型。"""
        hub = self.world_active()
        if hub is None or self.side_busy() or self.local_quiet():    # 本机模型：他在聊时先不想，等他停下来
            return {"outcome": "idle"}
        w = hub.world
        req = w.take_request()
        if req is None:
            return {"outcome": "idle"}
        self.thinking_life = True
        hub.push_if_changed()
        try:
            chat = {"last_user_at": self.sharer.last_user_at if self.sharer else None}
            try:
                llm, msgs = self.background_llm(), life.messages(self.agent, w.life_context(), req, chat)
                resp = usage.as_purpose("过日子", lambda: llm.chat(msgs, None))
                res = life.parse(resp.get("content") or "")
                if res is None:
                    raise ValueError("模型的回答不是要求的 JSON：" + (resp.get("content") or "")[:120])
            except Exception as e:  # noqa: BLE001 — 接不上模型：接着做手上的事，过一会儿再想；不编事
                w.decision_failed(explain_error(f"{type(e).__name__}: {e}"))
                print(f"[远黛的房间] 她想下一件事时没接上模型（{req['kind']}）：{type(e).__name__}: {str(e)[:200]}",
                      flush=True)
                return {"outcome": "failed", "kind": req["kind"], "error": f"{type(e).__name__}: {e}"}
            w.apply_decision(res)
            self._life_feeling(res)
            return {"outcome": "decided", "kind": req["kind"], "result": res}
        finally:
            self.thinking_life = False
            hub.push_if_changed()

    def _life_feeling(self, res: dict) -> None:
        """她自己过日子时的小心情（mood.py）：只算一点点，盖不过和他聊出来的心情。"""
        mood = getattr(self.agent, "mood", None) if self.agent is not None else None
        feeling = res.get("feeling") if isinstance(res, dict) else None
        if mood is None or not isinstance(feeling, str) or not feeling.strip():
            return
        try:
            mood.feel(feeling, str(res.get("happened") or ""), 1, source="life")
        except Exception:  # noqa: BLE001 — 记心情出错不能影响她过日子
            pass

    def share_once(self) -> dict:
        """看一次她要不要主动说（有念头、你在、她没在忙）。说不说、怎么说由她自己决定。"""
        hub, sharer = self.world_active(), self.sharer
        if hub is None or sharer is None:
            return {"outcome": "waiting", "reason": "屏幕小世界关着"}
        ctx, now = self.share_ctx(), time.time()
        with self.lock:
            reason = sharer.blocked(ctx, now)
            if reason:
                return {"outcome": "waiting", "reason": reason}
            urges = sharer.pending(now)
            self.sharing = True
            user_at = sharer.last_user_at
            back = self.back_note(now) if ctx.get("back") else ""
            if back:
                self.camera_back["done"] = True       # 一次回来只反应一次
        try:
            try:
                msgs = sharer.messages(self.agent, urges, ctx["present_since"], back,
                                       first=bool(self.camera_back.get("first")))
                resp = usage.as_purpose("主动说话", lambda: self.agent.llm.chat(msgs, None))
            except Exception as e:  # noqa: BLE001 — 模型没回答成功：念头还记着，过一会儿再想
                sharer.next_try = time.time() + sh.RETRY_AFTER
                sharer.record("failed", urges, error=f"{type(e).__name__}: {e}", back=back)
                return {"outcome": "failed", "reason": "模型没回答成功：" + explain_error(f"{type(e).__name__}: {e}")}
            text, gesture, skip = sh.Sharer.parse(resp.get("content") or "")
            ids = [u["id"] for u in urges]
            if skip:
                sharer.record("skipped", urges, back=back)
                hub.world.clear_urges(ids)
                return {"outcome": "skipped", "reason": "她想了想，这次没说"}
            with self.lock:
                if self.busy or sharer.last_user_at != user_at:
                    sharer.record("dropped", urges, text=text, gesture=gesture, back=back)
                    return {"outcome": "dropped", "reason": "你先开口了，她就没说（念头还记着）"}
                rec = sharer.record("said", urges, text=text, gesture=gesture, back=back)
                hub.world.clear_urges(ids)
                self.agent._history.append({"role": "assistant", "content": text, "proactive": {
                    "id": rec["id"], "t": rec["t"], "about": [u["tell"] for u in urges]}})
            self.save_session()
            w = hub.world
            w.call("share")
            w.say(text, gesture=gesture)
            w.release()
            hub.push_if_changed()
            return {"outcome": "said", "id": rec["id"], "text": text, "gesture": gesture}
        finally:
            self.sharing = False

    def mind_once(self) -> dict:
        return {"life": self.think_once(), "share": self.share_once(), "review": self.review_once(),
                "jobs": self.jobs_once(), "core": self.core_once(), "reminders": self.reminders_once(),
                "later": self.later_once(), "ventures": self.ventures_once(), "flipwatch": self.flipwatch_once(),
                "repair": self.repair_once(), "browser": self.browser_once(), "outing": self.browse_once(),
                "updates": self.updates_once(), "pool": self.pool_once()}

    # ---------- 她自己上网（outing.py） ----------

    def outing_store(self):
        from . import outing as og
        hub = getattr(self, "world_hub", None)
        if hub is None:
            return None
        store = getattr(self, "_outing_store", None)
        if store is None or store.path != hub.world.dir / "outings.jsonl":
            store = self._outing_store = og.OutingStore(hub.world.dir / "outings.jsonl")
        return store

    def outing_blocked(self, now: float, force: bool = False) -> str:
        """现在能不能去上网：空字符串 = 能去，否则是原因（房间页上照实显示）。"""
        from .ventures import quiet_until
        from . import outing as og
        hub = self.world_active()
        if hub is None:
            return "屏幕小世界关着"
        local = cfg.read_local_settings(self.local_path) if getattr(self, "local_path", None) else {}
        if not self.world_settings(local).get("outing", True):
            return "上网关着"
        if self.agent is None:
            return "还没设置模型"
        if self.outing:
            return "正在上网"
        if self.busy or self.sharing or self.side_busy() or self.background_busy() or self.local_quiet():
            return "手上有别的事"
        if force:
            return ""
        if self.idle_for() < og.IDLE_BEFORE:
            return "他在聊天"
        if quiet_until(now):
            return "夜里了"
        if hub.world.sleeping():
            return "她在睡觉"
        store = self.outing_store()
        return store.blocked(now, bool(hub.world.online_wish())) if store is not None else "没有记录的地方"

    def browse_once(self, force: bool = False, wait: bool = False) -> dict:
        """她自己上网（outing.py）：她想上网了（过日子时写了 online），或者好一阵没上网了，主人又不在聊——
        坐到电脑前真的去看一会儿。看和说分开：这一轮只读；学会的要过三关；想说的变成念头，她自己找时机说。"""
        now = time.time()
        why = self.outing_blocked(now, force)
        if why:
            return {"outcome": "idle", "reason": why}
        hub, store = self.world_active(), self.outing_store()
        wish = hub.world.take_online()
        self.outing = True

        def run() -> None:
            try:
                self.outing_last = self._outing_session(hub, store, wish)
            except Exception as e:  # noqa: BLE001 — 出错不能拖垮 mind 线程；没去成不算次数
                diag.report_exc("她自己上网")
                store.add({"t": time.time(), "status": "failed", "wish": wish, "error": f"{type(e).__name__}: {e}"[:300]})
            finally:
                self.outing = False
                hub.push_if_changed()
        if wait:
            run()
            return {"outcome": "done", **self.outing_last}
        threading.Thread(target=run, daemon=True, name="outing").start()
        return {"outcome": "started", "wish": wish}

    def _outing_session(self, hub, store, wish: str) -> dict:
        from . import outing as og
        from .memory import DeniedGuess, KNOWLEDGE, NOT_ABOUT_HIM, SELF
        t0 = time.time()
        llm = self.outing_llm_factory() if self.outing_llm_factory else self.background_llm()
        tools = self.agent.tools
        call = self.outing_tool or (lambda name, args: tools.call(name, args))
        schemas = [s for s in tools.schemas() if (s.get("function") or {}).get("name") in og.TOOLS]
        try:
            mems = [m for m in self.memory.list_all() if m.status == "active"]
        except Exception:  # noqa: BLE001
            mems = []
        mems.sort(key=lambda m: -m.created_at)
        likes = [m.content[:40] for m in mems if m.kind == SELF][:6]
        his = [m.content[:40] for m in mems if m.kind not in NOT_ABOUT_HIM][:6]
        book = getattr(self.agent, "address", None)
        who = "远黛" + (f"（你叫他“{book.get().get('call')}”）" if book is not None and book.get().get("call") else "")
        msgs = og.brief(wish, who, likes, his, store.recent(), t0)
        r = usage.as_purpose("自己上网", lambda: og.run(llm, call, msgs, schemas, should_stop=lambda: self.busy))
        base = {"t": t0, "end": time.time(), "wish": wish, "steps": r.get("steps", 0), "fetched": list(r.get("pages", {}))[:20],
                "searches": r.get("searches", [])[:10]}
        if r["status"] != "done":
            rec = store.add({**base, "status": r["status"], "error": r.get("error", ""), "skipped": r.get("skipped", [])})
            diag.event("outing.failed", status=r["status"], error=str(r.get("error", ""))[:200], steps=base["steps"])
            if wish and r["status"] == "stopped":
                with hub.world.lock:                      # 被他打断：想上网的念头还在，下次接着去
                    hub.world.state.setdefault("online", {"what": wish, "t": round(t0, 3)})
            return {"status": r["status"], "error": r.get("error", "")}
        rep, pages = r["report"], r["pages"]
        passed, dropped = og.gate(rep["learned"], pages)
        kept, dropped2 = og.verify(llm, passed, pages) if passed else ([], [])
        dropped += dropped2
        learned = []
        for it in kept:
            m = og.memory_of(it, time.time())
            try:
                added = self.memory.add_checked(m)
            except DeniedGuess:
                dropped.append({"claim": it["claim"], "why": "他以前否定过这条"})
                continue
            except Exception as e:  # noqa: BLE001
                dropped.append({"claim": it["claim"], "why": f"记不下来：{type(e).__name__}"})
                continue
            learned.append({"claim": it["claim"], "sources": it["sources"], "quote": it.get("quote", ""),
                            "memory_id": added.id if added is not None else ""})
        rec = store.add({**base, "status": "done", "did": rep["did"], "seen": rep["seen"], "learned": learned,
                         "dropped": dropped, "doubtful": rep["doubtful"], "skipped": rep["skipped"] + r.get("skipped", []),
                         "tell": rep["tell"], "feeling": rep["feeling"]})
        links = [s["url"] for s in rep["seen"] if s.get("url")][:3]
        hub.world.outing_done(og.summary(rec), rep["tell"], links)
        if rep["feeling"]:
            self._life_feeling({"feeling": rep["feeling"], "happened": rep["did"]})
        diag.event("outing.done", wish=wish[:80], steps=base["steps"], fetched=len(base["fetched"]),
                   seen=len(rep["seen"]), learned=len(learned), dropped=len(dropped), doubtful=len(rep["doubtful"]),
                   skipped=len(rec["skipped"]), told=bool(rep["tell"]),
                   sources_ok=all(len({og.site_of(u) for u in x["sources"]}) >= og.MIN_SOURCES for x in learned))
        for d in dropped:
            diag.event("outing.dropped", claim=d["claim"][:200], why=d["why"][:200])
        return {"status": "done", "learned": len(learned), "dropped": len(dropped), "did": rep["did"]}

    # ---------- 免费模型池（free_pool.py） ----------

    def pool_on(self, local: dict | None = None) -> bool:
        local = cfg.read_local_settings(self.local_path) if local is None else local
        raw = local.get("free_pool") if isinstance(local.get("free_pool"), dict) else {}
        return raw.get("enabled", True) is not False

    def pool_sources(self) -> list[tuple[dict, str, str]]:
        """拉免费模型的服务：填过 Key 的云端服务、自己加的接口、不用 Key 就有免费模型的几家。→ (服务, 地址, Key)"""
        env = self.env_values()
        out = []
        for p_ in all_providers(self.customs()):
            base = str(p_.get("base_url") or "").rstrip("/")
            if not base or p_["id"] == NEW_CUSTOM or p_.get("group") == "local" or is_local_url(base):
                continue
            key = (env.get(p_.get("key_env") or "", "") or "").strip()
            if key or p_.get("user") or p_.get("gateway"):
                out.append((p_, base, key))
        return out

    def pool_clients(self) -> list[tuple[str, object]]:
        """现在接在后面用的免费模型（客户端）。"""
        pool, s = self.pool, self.settings
        if pool is None or s is None:
            return []
        keys = {base: key for _p, base, key in self.pool_sources()}

        def make(base: str, model: str, key: str):
            c = self.client_factory(dc_replace(s, base_url=base, model=model, api_key=key))
            with contextlib.suppress(Exception):
                c.pool_free = True                      # 省钱的规矩不拦它（usage.Gate）
            return c
        return pool.clients(make, keys, self.health)

    def pool_refresh(self) -> dict:
        """拉一遍各家的列表，挑出免费的；没试过的问一句很短的试一下（成没成记进 api_health）。"""
        pool, s, transport = self.pool, self.settings, self.model_transport
        if pool is None or s is None:
            return {"found": 0}
        probe_msgs = [{"role": "system", "content": "这是一次连通测试。"}, {"role": "user", "content": "只回一个字：好"}]
        probe_tools = [{"type": "function", "function": {
            "name": "remember", "description": "记下一件事",
            "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}}}]

        def probe(base: str, model: str, key: str) -> None:
            ps = dc_replace(s, base_url=base, model=model, api_key=key, timeout=40)
            with contextlib.suppress(Exception):
                OpenAICompatibleClient(ps, transport=transport, retry_waits=()).chat(probe_msgs, probe_tools)
        return pool.refresh(self.pool_sources(), lambda base, key: _list_models(base, key, transport, timeout=15),
                            api_health.free_of, probe)

    POOL_AUTO = True        # 测试里关掉（不连网），要测的地方直接调 pool_refresh

    def pool_once(self, force: bool = False) -> dict:
        """隔 6 小时更新一次免费模型池（她在回答时不做，别抢网络）。force：他点了“刷新”。"""
        pool = self.pool
        if pool is None or pool.refreshing or not (force or (self.POOL_AUTO and not self.busy and pool.due()
                                                             and self.pool_on())):
            return {"outcome": "idle"}
        pool.refreshing = True

        def run() -> None:
            try:
                self.pool_refresh()
            except Exception:  # noqa: BLE001
                diag.report_exc('更新免费模型池')
            finally:
                pool.refreshing = False
        threading.Thread(target=run, daemon=True, name="free-pool").start()
        return {"outcome": "refreshing"}

    def pool_info(self) -> dict:
        pool = self.pool
        if pool is None:
            return {"enabled": self.pool_on(), "models": [], "total": 0, "at": 0, "refreshing": False}
        return {"enabled": self.pool_on(), "models": pool.ranked(self.health), "total": len(pool.models),
                "at": pool.at, "refreshing": pool.refreshing, "errors": pool.errors}

    AUTO_UPDATE_IDLE = 600.0     # 他这么久没跟她说话、她也没在忙，才自己装新版（几秒钟就重新打开）

    def auto_update_ready(self) -> bool:
        """装好的远黛（安装包版）有新版、她闲着：自己下载装上、重启，不用他点（2026-12-02 他问“为什么正常软件更新一次就行”）。
        git 版（开发用）还是他点。正在回答、通话、修程序、他刚说过话时都不动；装失败了一小时内不再试。"""
        up = self.updates
        last = getattr(up, "last", None) or {}
        if last.get("mode") != "release" or not last.get("behind") or self.restart_fn is None or not self.can_restart():
            return False
        if self.busy or self.repairing or self.updating or self.idle_for() < self.AUTO_UPDATE_IDLE:
            return False
        if time.time() - self._update_tried_at < 3600:      # 试过一次（成没成都算）：一小时内不再下
            return False
        try:
            return not self.voice_active()
        except Exception:  # noqa: BLE001
            return False

    def auto_update(self, wait: bool = False) -> None:
        up, restart = self.updates, self.restart_fn
        self.updating = True
        self._update_tried_at = time.time()

        def run() -> None:
            try:
                r = up.apply()
                if r.get("restart") and restart is not None and not self.busy:
                    restart()
            except Exception:  # noqa: BLE001
                diag.report_exc('自己更新')
            finally:
                self.updating = False
        if wait:
            run()
        else:
            threading.Thread(target=run, daemon=True, name="auto-update").start()

    def updates_once(self) -> dict:
        """隔半小时看一眼有没有新版（连不上就算了）。安装包版有新版、她闲着时自己装上（auto_update_ready）。"""
        up = self.updates
        if up is None or not self.update_auto or self.updating:
            return {"outcome": "idle"}
        if self.auto_update_ready():
            self.auto_update()
            return {"outcome": "updating"}
        if not up.check_due():
            return {"outcome": "idle"}
        up.checked = time.time()        # 先占上：连不上的话也别每分钟试一次

        def run() -> None:
            try:
                up.status(fetch=True)
            except Exception:  # noqa: BLE001
                diag.report_exc('检查更新')
        threading.Thread(target=run, daemon=True, name="update-check").start()
        return {"outcome": "checking"}

    def reminders_once(self, wait: bool = False) -> dict:
        """她答应到点说的事（reminders.py）：到点了就说——不管房间开没开、你在不在（你不在就弹桌面通知）。
        她正在回答你时等她答完（最多两分钟）。wait=True：在当前线程里说完再返回（测试用）。"""
        rem = getattr(self.agent, "reminders", None) if self.agent is not None else None
        if rem is None or self.reminding:
            return {"outcome": "idle"}
        from . import reminders as rm
        due = rem.due()
        if not due:
            return {"outcome": "idle"}
        now = time.time()
        if self.busy and all(now - float(x["due"]) < rm.BUSY_WAIT for x in due):
            return {"outcome": "waiting", "reason": "她正在回答你，答完再说"}
        self.reminding = True
        said: list[dict] = []

        def run() -> None:
            try:
                later = getattr(self.agent, "later", None)
                for item in due:
                    if item.get("by") == rm.PROMISE and later is not None and later.covers(
                            item["what"] + item.get("said", ""), float(item.get("created_at") or 0)):
                        rem.mark_said(item["id"], "")        # 这件已经安排了真去做（later.py），做完会发给他：不用再问“要不要现在弄”
                        said.append({"id": item["id"], "text": "", "own": True, "covered": True})
                        continue
                    text, gesture, own = rm.compose(self.agent, item, rem)
                    if text:                         # 空的：她自己想问的事，想了想没问
                        self._say_reminder(item, text, gesture)
                    rem.mark_said(item["id"], text)
                    said.append({"id": item["id"], "text": text, "own": own})
            except Exception:  # noqa: BLE001
                diag.report_exc('说提醒')
            finally:
                self.reminding = False
        if wait:
            run()
            return {"outcome": "said", "items": said}
        threading.Thread(target=run, daemon=True, name="reminders").start()
        return {"outcome": "started", "count": len(due)}

    def _say_reminder(self, item: dict, text: str, gesture: str, worked: bool = False, did: list | None = None) -> None:
        from .reminders import OWN, PROMISE
        followup = item.get("by") in OWN              # 她自己想着要问的 / 答应他的：和她平常主动说的话一样显示
        head = "想起答应他的：" if item.get("by") == PROMISE else ("想问问：" if followup else "到点说：")
        about = [{"t": item.get("created_at") or time.time(), "tell": head + item["what"]}]
        with self.lock:
            rec = self.sharer.record("said", about, text=text, gesture=gesture) if self.sharer is not None else None
            self.agent._history.append({"role": "assistant", "content": text, "proactive": {
                "id": rec["id"] if rec else 0, "t": rec["t"] if rec else round(time.time(), 3),
                "about": [a["tell"] for a in about], **({} if followup else {"reminder": item["id"]})},
                **({"worked": True} if worked else {}), **({"did": did} if did is not None else {})})
        self.save_session()
        if self.desktop_notify is not None:          # 窗口关着、你在别的软件里也看得到
            try:
                self.desktop_notify(text)
            except Exception:  # noqa: BLE001
                pass
        hub = self.world_active()
        if hub is not None:                          # 房间开着：她在房间里说出来
            try:
                w = hub.world
                w.call("share")
                w.say(text, gesture=gesture)
                w.release()
                hub.push_if_changed()
            except Exception:  # noqa: BLE001
                pass

    CORE_IDLE = 5 * 60      # 你多久没说话，她才去想哪些记忆该常记着（不和你抢模型）

    def _purge_junk(self, found: list[tuple[str, str]]) -> int:
        """整理时模型认出的垃圾（语音转错、误输入、不是记忆）：清掉。12-05 他说“记忆中如果有些无用的垃圾数据也可以清除……不要死板”。
        只自动清她自己记下的（对话里记的、自动整理的）；他在记忆页亲手写的不自动清——要删他自己点“删除”。原文在本机 purged.jsonl 留着。"""
        n = 0
        for memory_id, reason in found:
            try:
                m = self.memory.get(memory_id)
                if m is None or m.via == "manual" or m.source == "user_stated" and m.via != "auto":
                    continue
                if self.memory.purge(memory_id, reason):
                    n += 1
            except Exception:  # noqa: BLE001
                diag.report_exc("清垃圾记忆")
        return n

    def core_once(self, force: bool = False) -> dict:
        """空闲时把还没判断过的记忆分一分：哪些不管聊什么都该记着（memory_core）。一次最多几十条，在后台线程里做。"""
        core = getattr(self.agent, "core", None) if self.agent is not None else None
        if core is None or self.busy or self.sorting_core or self.reviewing:
            return {"outcome": "idle"}
        if not force and (self.idle_for() < self.CORE_IDLE or time.time() - self._core_checked < 60):
            return {"outcome": "idle"}
        self._core_checked = time.time()            # 不用每两秒读一遍全部记忆：一分钟看一次就够
        from .memory import ACTIVE, NOT_ABOUT_HIM
        try:
            facts = [m for m in self.memory.list_all() if m.status == ACTIVE and m.kind not in NOT_ABOUT_HIM]
        except Exception:  # noqa: BLE001
            return {"outcome": "idle"}
        if not core.pending(facts):
            return {"outcome": "idle"}
        self.sorting_core = True

        def run() -> None:
            try:
                core.classify(facts, self.background_llm, should_stop=lambda: self.busy, on_junk=self._purge_junk)
            except Exception:  # noqa: BLE001 — 模型出错就下次再判断
                diag.report_exc('记忆分类')
            finally:
                self.sorting_core = False
        if force:
            run()
            return {"outcome": "done", **core.stats()}
        threading.Thread(target=run, daemon=True, name="memory-core").start()
        return {"outcome": "started"}

    def ventures_once(self, force: bool = False, wait: bool = False) -> dict:
        """她自己的项目（ventures.py）：别的后台的事没在用模型时，挑一个到时间的项目做一小段。
        用云端模型时你在聊天她也照做（阶段 1 第 2 项：交稿时间、验证码都等不了你歇 10 分钟）；本机模型时一台电脑只算得过来一件事，
        还是等你空闲 IDLE_BEFORE、你一开口就停。你在聊天里用了她的浏览器（或者在交接），项目让出浏览器：停下、BROWSER_YIELD 内不开工。
        force：不管空闲多久；wait：在当前线程里做完（测试用）。"""
        from . import ventures as vt
        store = getattr(self.agent, "ventures", None) if self.agent is not None else None
        if store is not None and not getattr(self, "_routes_seeded", False):    # 开发者找的新路子（money/routes.yaml）开成项目
            self._routes_seeded = True
            try:
                store.seed_routes()
            except Exception:  # noqa: BLE001 — 写错了也不能影响别的项目
                diag.report_exc('开赚钱路子')
        local = self.local_shared()     # 本机模型：和聊天抢一台电脑
        if store is None or (self.busy and local) or self.venturing or self.latering or self.reviewing or self.sorting_core \
                or self.reminding or self.sharing or self.flipwatching or self.handing_off() \
                or (self.evolver is not None and self.evolver.running) \
                or self.eval_status.get("running") or self.improve_status.get("running"):
            return {"outcome": "idle"}
        kicked = store.kicked           # 他刚回复了某个项目问的事（交接）：不等他歇 10 分钟，马上接着做那个
        if not kicked and self._others_on_browser(time.time() - vt.BROWSER_YIELD):
            return {"outcome": "idle"}  # 刚有人用过她的浏览器（他在聊天里让她开网页）：先别抢（他说“做好了”的不算）
        if not force and not kicked and ((local and self.idle_for() < vt.IDLE_BEFORE) or time.time() - self._venture_checked < 60):
            return {"outcome": "idle"}
        self._venture_checked = time.time()
        store.kicked = ""
        v = store.due(prefer=kicked)
        if v is None:
            return {"outcome": "idle"}
        later = getattr(self.agent, "later", None)
        if not kicked and not store.urgent(v) and later is not None and later.due() is not None:
            return {"outcome": "idle"}  # 答应他“过会儿做”的事到时候了：先让它做（他歇一会儿它就开始），项目往后排
        self._flip_reader(store)                # 她做项目时加“自动看价”要先试读一次
        self.venturing, self.venture_now = True, v["id"]

        def run() -> None:
            began = time.time()

            def why() -> str:
                if self.handing_off():
                    return "他要用你的浏览器做事（交接）"
                if self._others_on_browser(began):
                    return "他在聊天里要用你的浏览器，先让给他"
                return "他来找你说话了" if self.busy and local else ""
            try:
                long_ = self.idle_for() >= vt.LONG_IDLE or store.urgent(v)     # 离开很久了 / 快到交稿时间：做久一点
                minutes = vt.LONG_SESSION_MINUTES if long_ else vt.SESSION_MINUTES
                self.venture_last = vt.run_session(store, v, self._venture_agent,
                                                   should_stop=lambda: bool(why()), stop_why=why,
                                                   minutes=minutes) | {"minutes": minutes}
            except Exception:  # noqa: BLE001 — 出错就下次再做
                diag.report_exc('做项目')
            finally:
                self.venturing, self.venture_now = False, ""
        if wait:
            run()
            return {"outcome": "done", **self.venture_last}
        threading.Thread(target=run, daemon=True, name="venture").start()
        return {"outcome": "started", "venture": v["id"]}

    HANDOFF_MAX = 30 * 60      # 他点了“现在去做”却一直没点“做好了”：最多让出浏览器这么久

    def _others_on_browser(self, since: float) -> bool:
        """since 以后有不是她做项目的调用用过她的浏览器（他在聊天里让她开网页、交接打开的页、自动看价）。"""
        from .ventures import PURPOSE_PREFIX
        mcp, name = self._browser()
        recent = getattr(mcp, "recent", None) if mcp is not None else None
        if not isinstance(recent, dict):
            return False
        return any(t > since and not str(p).startswith(PURPOSE_PREFIX) for t, p in list(recent.get(name) or ()))

    BROWSER_HIDE_AFTER = 3 * 60   # 交接完、她的浏览器又闲了这么久：窗口收回后台

    def handing_off(self) -> bool:
        heard = float(getattr(self.sharer, "last_user_at", 0) or 0)
        if self._handoff_chat_at and heard > self._handoff_chat_at:     # 她在聊天里请他弄的：他回话了就算弄好了
            self.handoff_until, self._handoff_chat_at = 0.0, 0.0
        return time.time() < self.handoff_until

    def show_browser(self) -> str:
        """她的浏览器平时不开窗口；要他亲自登录、输验证码时，用同一个资料夹开着窗口重开（登录都在）。
        已经开着窗口返回 ""；没开成返回原因（并换回原来的）。"""
        from .mcp_client import headless, with_window
        mcp, name = self._browser()
        state = (getattr(mcp, "servers", None) or {}).get(name) if mcp is not None else None
        if state is None:
            return "她的浏览器还没装好"
        self._browser_shown_at = time.time()
        if not headless(state.spec):
            return ""
        hidden = state.spec
        if not mcp.relaunch(name, with_window(hidden)):
            why = state.error or "重开没成功"
            mcp.relaunch(name, hidden)
            return f"她的浏览器窗口没打开：{why}"
        self._browser_hidden_spec = hidden
        return ""

    def browser_once(self) -> dict:
        """交接完了、她的浏览器又闲了 BROWSER_HIDE_AFTER：收回后台（按原来的配置重开，不开窗口）。"""
        hidden = self._browser_hidden_spec
        if hidden is None or self.handing_off() or self.busy:
            return {"outcome": "idle"}
        mcp, name = self._browser()
        if mcp is None or not name:
            self._browser_hidden_spec = None
            return {"outcome": "idle"}
        recent = getattr(mcp, "recent", None)
        uses = [t for t, _ in list((recent or {}).get(name) or ())] if isinstance(recent, dict) else []
        # 他刚说过话也不收：12-03 云端，他在窗口里填好 Apify 的表、问她“填成这样行不行”，
        # 窗口离打开刚满 3 分钟就被收回后台重开——他没存的表没了，她再看只剩空白页。
        heard = float(getattr(self.sharer, "last_user_at", 0) or 0)
        if time.time() - max(uses + [self._browser_shown_at, heard]) < self.BROWSER_HIDE_AFTER:
            return {"outcome": "idle"}
        self._browser_hidden_spec = None
        mcp.relaunch(name, hidden)
        return {"outcome": "hidden"}

    def _browser(self):
        """他装的“自己用浏览器”（Playwright MCP）：(mcp 客户端, 服务名)。Playwright 默认用固定的浏览器资料夹，
        他在里面登录过的网站，她以后用、重启以后也还是登录着的。没装返回 (None, "")。"""
        mcp = getattr(self.extensions, "mcp", None) if self.extensions is not None else None
        name = next((name for name, st in (getattr(mcp, "servers", None) or {}).items()
                     if "playwright" in json.dumps(getattr(st, "spec", {}) or {}).lower()), "")
        return mcp, name

    def open_for_him(self, url: str, from_chat: bool = False) -> dict:
        """交接：她的浏览器开着窗口打开这一页给他（注册、登录、验证码他自己来），这段时间她的项目不碰浏览器。
        from_chat：她在聊天里请他弄的（show_him_page），他下一句话就算弄好了。"""
        mcp, name = self._browser()
        if mcp is None or not name:
            return {"ok": False, "why": "她的浏览器还没装好：设置 → 给她加本事 → “自己用浏览器”点加上，再点一次“现在去做”。"}
        self.handoff_until = time.time() + self.HANDOFF_MAX     # 先占上：她正在做的项目看到就停，不和他抢浏览器
        self._handoff_chat_at = time.time() if from_chat else 0.0
        why = self.show_browser()
        if why:
            self.handoff_until, self._handoff_chat_at = 0.0, 0.0
            return {"ok": False, "why": why}
        r = str(mcp.call(name, "browser_navigate", {"url": url}))
        if r.startswith("错误"):
            self.handoff_until, self._handoff_chat_at = 0.0, 0.0
            return {"ok": False, "why": r}
        return {"ok": True}

    def _login_tools(self) -> list:
        from . import logins
        c = self.pi.client if self.pi is not None else None
        if c is None or not c.signed_in:
            return []
        if getattr(self, "_login_book", None) is None:
            self._login_book = logins.LoginBook(lambda: self.pi.client if self.pi is not None else None)
            self._login_tool_list = logins.tools(self._login_book)
        return self._login_tool_list

    def _show_page_tool(self):
        from .tools import Tool

        def run(url: str = "", what: str = "") -> str:
            url = str(url or "").strip()
            if not url.startswith(("http://", "https://")):
                return "错误：url 要写完整的网址（https://……）"
            r = self.open_for_him(url, from_chat=True)
            if not r["ok"]:
                return f"错误：{r['why']}"
            return ("窗口已经显示在他屏幕上、打开了这一页。现在就在回复里告诉他要做什么"
                    f"{'（' + what + '）' if what else ''}，做好了跟你说一声；他回话以后你接着做（登录会一直记着）。"
                    "他回话之前别再动这个浏览器。窗口重开过，你之前在后台点开的弹窗、填的东西都不在了，要他点哪个按钮就说清楚。"
                    "他问你他填得对不对：他看到的就是你的浏览器，先 browser_snapshot 看当前这一页，别 navigate（会把他没存的冲掉）。")
        return Tool(
            name="show_him_page",
            description=("要他亲自来的事（登录、注册、输验证码、扫码、付钱确认）时用：你的浏览器平时在后台、不开窗口，"
                         "这个工具把窗口显示在他屏幕上并打开这一页。登录一次，以后你的浏览器一直是登录好的。"
                         "只用在非他不可的那一步；自己看网页、查东西用不着它。"),
            parameters={"type": "object", "properties": {
                "url": {"type": "string", "description": "要他打开的网页，比如登录页"},
                "what": {"type": "string", "description": "要他做什么，一句话（比如“用手机号登录千图网”）"}},
                "required": ["url"]},
            fn=run, timeout=150)

    def _flip_reader(self, store) -> None:
        """倒卖账本自动看价用的读取器：page 用他装的“自己用浏览器”（Playwright，带着浏览器里登录好的账号），json 直接请求。"""
        from . import flips as fl
        from .net import NET
        mcp, browser = self._browser()
        browser = browser or "browser"
        get = lambda url: NET.get(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},  # noqa: E731
                                  timeout=20, follow_redirects=True)
        store.flips.reader = fl.make_reader(mcp.call if mcp is not None else None, get, browser)

    def flipwatch_once(self, force: bool = False, wait: bool = False) -> dict:
        """盯着的价到点了：程序自己读（不用模型、不花钱）。会用到浏览器，所以和她做项目、接着做事一样，
        等他歇着、浏览器没人用的时候才读；他一开口剩下的下次再读。"""
        store = getattr(self.agent, "ventures", None) if self.agent is not None else None
        if store is None or self.busy or self.flipwatching or self.venturing or self.latering or self.repairing \
                or self.handing_off():
            return {"outcome": "idle"}
        from . import ventures as vt
        if not force and (self.idle_for() < vt.IDLE_BEFORE or time.time() - self._flipwatch_checked < 60):
            return {"outcome": "idle"}
        self._flipwatch_checked = time.time()
        due = store.flips.watch_due([v["id"] for v in store.all() if v.get("status") in vt.ACTIVE])
        if not due:
            return {"outcome": "idle"}
        self._flip_reader(store)
        self.flipwatching = True
        result = {"read": 0, "failed": 0}

        def run() -> None:
            try:
                for vid, wid in due:
                    if self.busy:
                        break
                    result["read" if store.flips.watch_run(vid, wid) else "failed"] += 1
            except Exception:  # noqa: BLE001 — 读不到下次再读
                diag.report_exc('自动看价')
            finally:
                self.flipwatching = False
        if wait:
            run()
            return {"outcome": "done", **result}
        threading.Thread(target=run, daemon=True, name="flipwatch").start()
        return {"outcome": "started", "due": len(due)}

    def later_once(self, force: bool = False, wait: bool = False) -> dict:
        """答应他以后接着做的事（later.py）：到时候了、他也歇了一会儿（别的后台的事没在用模型），带着最近的聊天真的接着做，
        做完主动发给他。他一开口就停，过一会儿接着做。force：不管他歇了多久；wait：在当前线程里做完（测试用）。"""
        from . import later as lt
        from .ventures import quiet_until
        store = getattr(self.agent, "later", None) if self.agent is not None else None
        if store is None or self.busy or self.latering or self.venturing or self.reviewing or self.reminding \
                or self.sharing or self.flipwatching or self.handing_off() or (self.evolver is not None and self.evolver.running) \
                or self.eval_status.get("running") or self.improve_status.get("running"):
            return {"outcome": "idle"}
        idle = self.idle_for()
        if not force and (idle < lt.IDLE_BEFORE or (quiet_until(time.time()) and idle > lt.NIGHT_AWAKE)):
            return {"outcome": "idle"}           # 他还在聊 / 半夜他睡了：等等
        from .jobs import JOBS

        def job_done(jid: str) -> bool:
            j = JOBS.get(jid)
            return j is None or not j.running    # 重启以后命令没了：也算跑完了（她接着做时会自己看）
        item = store.due(job_done)
        if item is None:
            return {"outcome": "idle"}
        self.latering = True

        def run() -> None:
            try:
                self.later_last = self._later_session(store, item, idle) | {"id": item["id"]}
            except Exception:  # noqa: BLE001 — 出错不能拖垮 mind 线程
                diag.report_exc('答应的事')
                store.retry(item["id"], "出错了")
            finally:
                self.latering = False
        if wait:
            run()
            return {"outcome": "done", **self.later_last}
        threading.Thread(target=run, daemon=True, name="later").start()
        return {"outcome": "started", "id": item["id"]}

    def _later_session(self, store, item: dict, idle: float) -> dict:
        from . import later as lt
        from .agent import ANSWERED
        from .reminders import PROMISE, SKIP_MARK
        store.start(item["id"])
        job_note = ""
        if item.get("after_job"):
            from .jobs import JOBS
            j = JOBS.get(item["after_job"])
            job_note = (f"后台命令 {j.id}（{j.label()}）" + ("跑完了，成功" if j.code == 0 else f"跑完了，退出码 {j.code}")
                        + "：先用 check_command 看结果。") if j is not None else \
                f"后台命令 {item['after_job']} 已经不在了（多半是远黛重启过）：先看看它该做的事做成没有，没做成就重新做。"
        minutes = lt.LONG_SESSION_MINUTES if idle >= lt.LONG_IDLE else lt.SESSION_MINUTES
        deadline = time.time() + minutes * 60
        a = self._later_agent()
        stop = lambda: self.busy or time.time() > deadline  # noqa: E731
        try:
            r = usage.as_purpose("接着做答应他的事", lambda: a.chat(store.brief(item, job_note), should_stop=stop))
            status, answer, gesture, error = r.status, (r.answer or "").strip(), r.gesture, r.error or ""
        except Exception as e:  # noqa: BLE001
            status, answer, gesture, error = "failed", "", "", f"{type(e).__name__}: {e}"
        about = {"by": PROMISE, "what": item["what"], "created_at": item.get("created_at")}
        if status in ANSWERED and answer:
            if item.get("repeat") and lt.CANCEL_MARK in answer:     # 定时去做的：他说过不用再做了
                store.cancel(item["id"])
                return {"outcome": "cancelled"}
            if SKIP_MARK in answer or answer.strip("【】") == "不说":
                store.finish(item["id"], "", seen=answer.replace(SKIP_MARK, "").strip())
                return {"outcome": "skipped"}
            store.finish(item["id"], answer)
            did = next((m.get("did") for m in reversed(a._history) if m.get("role") == "assistant" and "did" in m), None)
            self._say_reminder(about, answer, gesture, worked=True, did=did)   # 他接着问“结果呢”，她说“我刚查到的”是真的；做了什么也跟着
            return {"outcome": "said", "text": answer}
        why = "他来找你说话了，停下了" if self.busy else ("到时间了还没做完" if time.time() > deadline
                                                       else (error.splitlines()[0] if error else "没做完")[:200])
        x = store.retry(item["id"], why)
        if x is not None and x.get("status") == lt.GAVE_UP:   # 做了几次还没做完：如实告诉他，别装作忘了
            text = (f"今天该做的「{item['what'][:60]}」没做成（{why}），下次到点我再去。" if item.get("repeat") else
                    f"之前答应你的「{item['what'][:60]}」我还没弄完（{why}）。你要的话跟我说一声，我接着弄。")
            self._say_reminder(about, text, "")
            return {"outcome": "gave_up", "text": text}
        return {"outcome": "retry", "why": why}

    def _later_agent(self):
        """接着做答应他的事的她：和平常一样的设置、模型、记忆、技能、工具（能跑命令就能跑），带着最近的聊天；
        做的过程不混进和他的聊天里（只有最后发给他的那句进去）。"""
        import copy
        main = self.agent
        llm = self.later_llm_factory(self.settings) if self.later_llm_factory else main.llm
        a = Agent(self.settings, llm, memory=self.memory, extensions=self.extensions)
        if self.later_llm_factory is None:
            a.strong_llm, a.verify_llm = main.strong_llm, main.verify_llm
            a.looker = getattr(main, "looker", None)
        a.ventures = None
        for name in ("promise_later", "cancel_later", "start_venture", "venture_control", "venture_terms"):
            a.tools._tools.pop(name, None)        # 这次就是来兑现的：不再往后推
        a.later = None
        if self.workbench is not None:            # 兑现答应他的事时改他的项目：一样先拿副本
            from . import workbench as wbm
            wbm.register_tools(a.tools, self.workbench)
        a._history = [copy.deepcopy(m) for m in main.history if not m.get("failed") and not m.get("error")][-12:]
        a.progress = lambda _l: None
        return a

    def _cloud_task_stores(self) -> list[tuple]:
        """发到云端的任务：聊天的，加上每个赚钱项目自己的（_venture_agent 的数据目录 = 项目/data）。"""
        out = [(self.tasks, "")]
        problems = getattr(self, "problems", None)
        if problems is not None:               # 程序自己出的错：开发者在云端查，不用他一条一条报
            out.append((problems.store, diag.SOURCE))
        store = getattr(self.agent, "ventures", None) if self.agent is not None else None
        root = getattr(store, "root", None)
        if root is None:
            return out
        try:
            dirs = sorted(Path(root).glob("*/data/tasks"))
        except OSError:
            dirs = []
        for d in dirs:
            out.append((TaskStore(d), f"venture:{d.parent.parent.name}"))
        return out

    def _venture_agent(self, folder: Path):
        """做项目用的她：同样的模型（按“后台的事”守省钱的规矩）、同样的记忆和技能/外部服务（浏览器自动化之类），
        但工作目录是这个项目自己的文件夹，读写文件碰不到文件夹外面；对话记录不混进和你的聊天里。
        运行命令跟着你的“允许执行系统命令”（2026-12-02 你说做项目也可以运行命令）：命令从项目文件夹开始跑，
        但命令本身不是沙盒，开着的话和平时聊天时一样能动到电脑上别的东西。"""
        import dataclasses
        s = dataclasses.replace(self.settings, working_dir=folder, data_dir=folder.parent / "data",
                                allow_shell=bool(self.settings.allow_shell),
                                allow_read_outside_root=False, allow_write_outside_root=False)
        llm = self.venture_llm_factory(s) if getattr(self, "venture_llm_factory", None) else self.background_llm()
        a = Agent(s, llm, memory=self.memory, extensions=self.extensions)
        # 浏览器是和平时共用的那一个，它存的文件在远黛的 data/mcp-files（不在项目的 data 里）：项目里也能读
        # （云端 12-02：项目里读浏览器存的页面、截图，被当成“工作目录以外”拒绝）
        a.tools.read_also = [self.settings.data_dir / "mcp-files"]
        a.tools.add_provider(self._login_tools)       # 做项目时登录网站也从密码本取
        main = self.agent
        if main is not None and getattr(self, "venture_llm_factory", None) is None:
            a.strong_llm, a.verify_llm = main.strong_llm, main.verify_llm
            looker = getattr(main, "looker", None)
            a.looker = looker.for_folder(folder) if looker is not None else None
        a.progress = lambda _l: None
        return a

    def jobs_once(self) -> int:
        """她在后台跑的命令结束了：屏幕小世界开着时变成她想说的一件事，她自己找时机告诉你（像人说“诶，那个跑完了”）。
        小世界关着时不打扰，下次你说话时“此刻的背景”里会提醒她。"""
        hub = self.world_active()
        if hub is None:
            return 0
        from .jobs import JOBS
        done = JOBS.newly_finished()
        for j in done:
            how = "跑完了，成功了" if j.code == 0 else f"跑完了，但出错了（退出码 {j.code}）"
            hub.world.add_urge(f"之前在后台跑的「{j.label()}」{how}（编号 {j.id}，可以用 check_command 看结果）",
                               happened="后台命令结束了")
        return len(done)

    # ----- 每天空闲时复盘（evolve 第 5 步）：你一段时间没说话时，她自己回看、出题、考一遍、改掉不好的做法
    def idle_for(self) -> float:
        """你多久没跟她说话了（秒）：看对话日志最后一次写入；没有日志就从启动算起。"""
        last = self.started_at
        try:
            last = max(last, self.settings.chat_log.stat().st_mtime)
        except (OSError, AttributeError):
            pass
        return max(0.0, time.time() - last)

    def review_once(self, force: bool = False) -> dict:
        ev = self.evolver
        if ev is None or self.agent is None or self.busy or self.reviewing or ev.running \
                or self.eval_status.get("running") or self.improve_status.get("running"):
            return {"outcome": "idle"}
        if not force and (not self.study_auto or not ev.review_due(self.idle_for())):
            return {"outcome": "idle"}
        self.reviewing = True
        threading.Thread(target=self.review_now, daemon=True, name="evolve-review").start()
        return {"outcome": "started"}

    def review_now(self) -> dict:
        self.reviewing = True
        try:
            factory, settings = self._practice_factory("main"), self.settings

            def retest(suite: dict) -> dict | None:
                report = usage.as_purpose("每天复盘", lambda: evals.run_suite(
                    settings, suite, llm_factory=factory, should_stop=lambda: self.busy, check_first=True,
                    lessons=[c for _i, c in self.lessons_now()], skill_dirs=[x["path"] for x in self.skills_now()]))
                if report.get("results"):
                    report["suite"] = "own"
                    report["via"] = "review"
                    evals.save_report(report, settings.data_dir)
                return report

            rec = self.evolver.daily_review(
                retest, self.lessons_now(), self._retire_lesson, skills=[s["name"] for s in self.skills_now() if s["mine"]],
                disable_skill=self._disable_own_skill, notify=self._evolve_notify)
        finally:
            self.reviewing = False
        if isinstance(rec, dict):
            diag.event("evolve.reviewed", **{k: (v if isinstance(v, (int, float, bool)) else str(v)[:300])
                                             for k, v in list(rec.items())[:20]})
        if self.study_auto and not self.busy:
            self.start_study()           # 复盘出了新题、或发现有题退步了：照常趁空闲练（一天最多几道）
        return rec

    @staticmethod
    def tts_engine(brain) -> Path | None:
        """本机朗读用哪个 llama-server：本机大脑用的和远黛自己下的里面最新的（借用的 LocModel 引擎多半太老）。"""
        cands = [p for p in [brain.engine_path(), *brain.own_engines()] if p is not None]
        return max(cands, key=lb._build_no) if cands else None

    @staticmethod
    def tts_get_engine(brain) -> None:
        """本机朗读要新引擎：等本机大脑手上的下载做完，再下最新的 llama.cpp。"""
        deadline = time.time() + 3600
        while brain.job.get("running") and time.time() < deadline:
            time.sleep(2)
        job = brain.download_engine(wait=True)
        if job.get("error"):
            raise RuntimeError(job["error"])

    def tts_want(self, now: bool = True) -> str:
        """本机朗读该开着哪个模型（他选了本机朗读的声音时；没选 = 空）。"""
        from . import local_tts as lt
        try:
            s = vc.VoiceSettings.from_local(cfg.read_local_settings(self.local_path))
        except Exception:  # noqa: BLE001
            return ""
        if s.tts != "local":
            return ""
        if now and not self.voice_ready.keep(s.ready):
            return ""                                  # 释放内存：很久没用语音了，本机朗读的引擎先关掉（显存让出来）
        return lt.split_voice(s.tts_voice)[0]

    def voice_ready_tick(self) -> None:
        """随时待命：本机识别一直加载着；释放内存：很久没用就卸掉（brain_loop 隔几秒调一次）。"""
        try:
            s = vc.VoiceSettings.from_local(cfg.read_local_settings(self.local_path))
        except Exception:  # noqa: BLE001
            return
        if not vc.installed()["installed"]:
            return
        self.voice_ready.tick(s.ready, s.stt == "local", self.settings.data_dir)

    def voice_used(self) -> None:
        """要用语音了（喊名字认出来、接电话、录语音条）：记下来；释放内存时马上在后台把模型加载回来。"""
        vr = self.voice_ready
        was = vr.idle()
        vr.use()
        if was < 30:
            return
        threading.Thread(target=self.voice_ready_tick, daemon=True, name="voice-ready-now").start()
        if self.tts is not None:
            threading.Thread(target=lambda: self.tts.tick(self.tts_want()), daemon=True, name="tts-now").start()

    def tts_reserve(self) -> int:
        """本机大脑开模型时给本机朗读让出多少显存（MiB）：选了本机朗读、模型也下好了才让。"""
        from . import local_tts as lt
        want = self.tts_want(now=False)                # 释放内存时引擎暂时关着，位置照样留着（再叫她时开得起来）
        if self.tts is not None and self.tts.remote_on():
            return 0                                   # 朗读在服务器上（tts_remote.py）：不占本机显存
        return int(lt.MODELS[want]["vram_mib"]) if want and self.tts is not None and self.tts.downloaded(want) else 0

    def tts_engine_pid(self) -> tuple[int | None, str]:
        """本机朗读的引擎（进程号、模型名）：速度体检里认出它是她自己的，不当成“别的程序开的模型”。"""
        from . import local_tts as lt
        t = self.tts
        proc = getattr(t, "proc", None) if t is not None else None
        if proc is None or proc.poll() is not None:
            return None, ""
        return getattr(proc, "pid", None), lt.MODELS.get(t.running, {}).get("name", "")

    def brain_loop(self) -> None:
        """隔几秒看一眼本机大脑：设置开着就让它一直在运行，UE 开着就停，意外退出就重开。本机朗读也在这里看。"""
        while not self.brain_stop.wait(self.brain_every):
            try:
                if self.tts is not None:
                    self.tts.tick(self.tts_want())
                self.voice_ready_tick()
                if self.brain is not None:
                    self.brain.tick()
                self.report_engines()
                self.report_machine()
            except Exception:  # noqa: BLE001
                diag.report_exc('本机模型/朗读')

    MACHINE_EVERY = 600.0      # 多久整理一次“本机大脑现在怎么样”（变了才真的发，见 diagnostics.snapshot）

    def report_machine(self, force: bool = False) -> bool:
        """本机大脑 + 朗读占不占显存的情况发到云端（machine.brain）：开发者照着数据挑模型、调设置，
        不用他截设置页（2026-12-02 他要把语音腾出来、试试本机模型能不能日常用）。返回这次发没发。"""
        now = time.time()
        if not force and now - self.__dict__.get("_machine_at", 0.0) < self.MACHINE_EVERY:
            return False
        self._machine_at = now
        b = self.brain
        if b is None:
            return False
        data, key = b.snapshot()
        t = self.tts
        try:
            s = vc.VoiceSettings.from_local(cfg.read_local_settings(self.local_path))
            tts_choice = s.tts
        except Exception:  # noqa: BLE001
            tts_choice = ""
        data["voice"] = {"tts": tts_choice, "local_want": self.tts_want(), "reserve_mib": self.tts_reserve(),
                         "remote": bool(t is not None and t.remote_on()),
                         "local_running": bool(t is not None and t.alive() and t.running)}
        return diag.snapshot("brain", data, key + json.dumps(data["voice"], sort_keys=True))

    def report_engines(self) -> None:
        """本机朗读 / 本机大脑开不起来：原因（连同引擎自己写的最后几行）记进程序出错记录，开发者在云端看得到。
        以前只显示在设置页上，他说“声音模型加载不了”时云端什么都看不到（2026-12-02）。"""
        told = self.__dict__.setdefault("_engine_told", {})
        items = []
        t = self.tts
        if t is not None and not t.remote_on():
            items.append(("本机朗读", t.error, t.log_tail(15), lambda: f"引擎：{t.engine()}；要开：{t.want}"))
        b = self.brain
        if b is not None:
            err = b.error if b.status == lb.FAILED else ""
            items.append(("本机大脑", err, b.log_tail(25), lambda: f"引擎：{b.engine_path()}；模型：{b.model.get('path', '')}"))
        for where, err, tail, extra in items:
            if not err or told.get(where) == err:
                told[where] = err
                continue
            told[where] = err
            try:
                more = extra()
            except Exception:  # noqa: BLE001
                more = ""
            diag.report(where, err[:300], f"{more}\n{vc.runtime_versions()}\n---- 引擎最后写的 ----\n{tail}")

    def mind_loop(self) -> None:
        while self.mind_every and not self.mind_stop.wait(self.mind_every):
            try:
                self.mind_once()
            except Exception:  # noqa: BLE001 — 出错不能拖垮别的
                diag.report_exc('后台 mind')

    def _on_reminded(self, ids: list[str]) -> None:
        """他不得不提醒她已经知道的事：那几条改成常记着（以后不管聊什么都在她心里）。"""
        core = getattr(self.agent, "core", None) if self.agent is not None else None
        if core is not None:
            core.note_reminded(ids)

    def _on_keeper_batch(self, turns: list[dict], feedback: list[dict]) -> None:
        ev = getattr(self, "evolver", None)
        if ev is None:
            return
        recorded = ev.observe(turns, feedback)
        if ev.status()["pending"]:
            ev.make_cases()
        # 做成了但走了弯路的（和一直没弄成的）：总结一条工具经验；学过的经验同样的错又出现就改掉（不用你插手）
        changes = ev.learn_detours(notify=self._evolve_notify)
        try:            # 记给“她自己修程序”只是顺带的：出错也不能挡住后面检验经验有没有用
            self._program_problems(recorded, changes)
        except Exception:  # noqa: BLE001
            diag.report_exc('记程序毛病')
        # 实践里发现学错了：某条方法常出现在你指出没做好的那几轮里，就自己改掉（不用模型，也不用你插手）
        ev.review_usage(self.lessons_now(), self._retire_lesson, notify=self._evolve_notify,
                        skills=[s["name"] for s in self.skills_now() if s["mine"]], disable_skill=self._disable_own_skill)
        if self.study_auto and not self.busy:
            self.start_study()           # 有该练的题就趁空闲练一练（一天最多几道，你一说话就停）

    def _program_problems(self, recorded: list[dict], changes: list[dict]) -> None:
        """程序本身的毛病（经验绕不过去的）：记进“她自己修程序”（self_repair.py），他歇着时她自己修。"""
        from . import self_repair as sr
        if self.repair is None:
            return
        for rec in recorded or []:
            for x in rec.get("stumbles") or []:
                kind = sr.crash_of(x.get("tool", ""), x.get("err", ""))
                if kind:
                    self.repair.request(f"远黛自带的工具 {x['tool']} 一调用就崩（{kind}），这是代码写错了",
                                        f"他让她做的事：{rec.get('user', '')[:200]}\n报错：{x['err']}", source="self",
                                        key=f"crash:{x['tool']}:{kind}")
        for c in changes or []:
            if c.get("kind") == "retire" and c.get("tool"):
                self.repair.request(
                    f"用 {c['tool']} 时同样的错反复出现，她自己摸索的经验也没帮上，可能是程序本身的问题",
                    f"报错：{c.get('err', '')}\n没帮上的经验：{'；'.join(_dropped_text(d) for d in c.get('dropped') or [])}",
                    source="self", key=f"stuck:{c['tool']}")

    def _repair_notify(self, what: str, detail: str) -> None:
        """修好了：变成一件要跟他说的事（半夜不吵他）。"""
        from .reminders import SELFFIX
        from .ventures import quiet_until
        rem = getattr(self.agent, "reminders", None) if self.agent is not None else None
        if rem is None:
            return
        at = quiet_until(time.time())
        if at:
            rem.add(what[:200], at=time.strftime("%Y-%m-%d %H:%M", time.localtime(at)), said=detail, by=SELFFIX)
        else:
            rem.add(what[:200], in_minutes=1, said=detail, by=SELFFIX)

    def _repair_record(self, item: dict, type_: str, data: dict) -> None:
        """每一步记进任务记录（会同步到云端）：一个问题一个任务。"""
        if self.tasks is None:
            return
        tid = item.get("task_id")
        run = self.tasks.reopen(tid) if tid and self.tasks.meta(tid) is not None else None
        if run is None:
            run = self.tasks.start("她自己修程序：" + item.get("problem", "")[:80])
            self.repair._edit(item["id"], lambda x: x.update(task_id=run.task_id))
        run.event(type_, actor="yuandai", repair=item.get("id"), problem=item.get("problem", "")[:300], **data)
        done = {"selfrepair.proposed": "completed", "selfrepair.failed": "failed"}.get(type_, "completed")
        run.update(status=done, answer=item.get("answer", "")[:500] or data.get("why", "")[:500])

    def repair_once(self, force: bool = False, wait: bool = False) -> dict:
        """他歇着的时候修一个记下的程序毛病（self_repair.py）。他一开口，改代码那部分就停，下次重来。"""
        from . import self_repair as sr
        rp = self.repair
        if rp is None or self.agent is None or self.busy or self.repairing or self.updating or self.venturing or self.latering \
                or self.reviewing or (self.evolver is not None and self.evolver.running) \
                or self.eval_status.get("running") or self.improve_status.get("running"):
            return {"outcome": "idle"}
        if not force and (self.idle_for() < sr.IDLE_BEFORE or time.time() - self._repair_checked < 120):
            return {"outcome": "idle"}
        self._repair_checked = time.time()
        item = rp.due()
        if item is None:
            return {"outcome": "idle"}
        self.repairing = True

        def run() -> None:
            try:
                from .usage import as_purpose
                self.repair_last = as_purpose("修自己的程序", lambda: rp.run(
                    item, self._repair_agent, should_stop=lambda: self.busy,
                    allow_shell=bool(self.settings.allow_shell)))
            except Exception:  # noqa: BLE001 — 出错就下次再修
                diag.report_exc('她自己修程序')
            finally:
                self.repairing = False
        if wait:
            run()
            return {"outcome": "done", **self.repair_last}
        threading.Thread(target=run, daemon=True, name="self-repair").start()
        return {"outcome": "started", "id": item["id"]}

    def _repair_agent(self, code: Path):
        """修程序用的她：工作目录是程序代码的副本，读写碰不到外面；用复杂任务的模型（没设就用后台的）。
        运行命令跟着他的“允许执行系统命令”。聊天才用的工具（到点说、项目、修程序本身）不给。"""
        import dataclasses
        s = dataclasses.replace(self.settings, working_dir=code, data_dir=code.parent / "agent-data",
                                allow_shell=bool(self.settings.allow_shell),
                                allow_read_outside_root=False, allow_write_outside_root=False)
        main = self.agent
        llm = self.repair_llm_factory(s) if self.repair_llm_factory else \
            (getattr(main, "strong_llm", None) or self.background_llm())
        a = Agent(s, llm, memory=self.memory, extensions=None)
        if self.repair_llm_factory is None and main is not None:
            a.verify_llm = main.verify_llm
        a.ventures = a.later = None
        a.check_claims = False
        a.acceptance = False      # 修程序有自己的验收：改完程序跑全部测试（self_repair.py），不再另外让她写验收条件
        for name in ("set_reminder", "list_reminders", "cancel_reminder", "venture_control", "venture_terms",
                     "promise_later", "cancel_later", "start_venture", "list_ventures", "fix_myself", "my_fixes"):
            a.tools._tools.pop(name, None)
        a.purpose = "修自己的程序"
        a.progress = lambda _l: None
        return a

    # ----- 她自己练习（evolve.study）：平时用的模型做不对的题，强模型示范、总结成方法、验证过才留下
    def lessons_now(self) -> list[tuple[str, str]]:
        """她现在学到的做事方法：[(记忆编号, 原文)]。"""
        from .memory import ACTIVE, LESSON
        try:
            return [(m.id, m.content) for m in self.memory.list_all() if m.kind == LESSON and m.status == ACTIVE]
        except Exception:  # noqa: BLE001
            return []

    def _retire_lesson(self, memory_id: str, reason: str) -> None:
        self.memory.negate(memory_id, reason)

    def _evolve_notify(self, text: str) -> None:
        hub = self.world_active()
        if hub is not None:      # 屏幕小世界开着：成了她的一个念头，她自己找时机说（或不说）
            hub.world.add_urge(text, happened="自己练习时改进了做事方法")

    def _practice_factory(self, role: str):
        """练习时“做题”的模型：main 平时用的模型；strong 复杂任务的模型（没设返回 None）。按后台的事守省钱的规矩。"""
        route = (getattr(self.settings, "routes", None) or {}).get("strong") or {}
        if role == "strong" and not route.get("enabled"):
            return None
        if self.eval_llm_factory is not None:          # 测试：假模型
            return self.eval_llm_factory

        def make(s):
            base = evals._default_llm(s if role == "main" else routing.settings_for(s, route))
            return routing.RoutedLLM([(routing.label_of(base), base)], gate=self.gate, kind="background") \
                if self.gate else base
        return make

    def start_study(self) -> bool:
        ev = self.evolver
        if ev is None or ev.running or self.agent is None or not ev.to_study() \
                or ev.studied_today() >= ev.status()["max_study_per_day"]:
            return False
        threading.Thread(target=self.study_now, daemon=True, name="evolve-study").start()
        return True

    def study_now(self) -> list[dict]:
        ev, settings = self.evolver, self.settings
        weak, strong = self._practice_factory("main"), self._practice_factory("strong")
        route = (getattr(settings, "routes", None) or {}).get("strong") or {}

        def runner(factory):
            return lambda task, lessons, skill_dirs: usage.as_purpose("自己练习", lambda: evals.run_task(
                task, settings, factory, should_stop=lambda: self.busy, lessons=lessons, skill_dirs=skill_dirs))

        teacher = strong(settings) if strong is not None else self.background_llm()

        def adopt(lesson: str, evidence: str) -> str:
            from .memory import LESSON
            from .memory_tools import remember
            _msg, m = remember(self.memory, lesson, LESSON, False, evidence, via="evolve")
            return m.id if m else ""

        changes = ev.study(runner(weak), teacher, self.lessons_now, adopt,
                           strong_runner=runner(strong) if strong is not None else None,
                           teacher_label=route.get("model", "") if strong is not None else "",
                           should_stop=lambda: self.busy, notify=self._evolve_notify, retire=self._retire_lesson,
                           skills_getter=self.skills_now, save_skill=self._save_own_skill,
                           disable_skill=self._disable_own_skill)
        # 她自己练了什么、改了什么：记到云端（以前只在本机 changes.jsonl，开发者看不出她到底有没有在自己进化）
        diag.event("evolve.studied", count=len(changes or []),
                   changes=[{"kind": c.get("kind", ""), "content": str(c.get("content") or "")[:300],
                             "case": str(c.get("case_title") or "")[:100]} for c in (changes or [])[:10]])
        return changes

    # 技能（skills.py）：练习时带上她现在能用的；她可以把一类事的做法写成技能，写错了的也会自己停用
    def skills_now(self) -> list[dict]:
        lib = self.extensions.skills if self.extensions else None
        if lib is None:
            return []
        try:
            lib.reload()
            return [{"name": s.name, "path": s.path, "mine": s.source == "user" and s.created_by == "yuandai"}
                    for s in lib.enabled()]
        except Exception:  # noqa: BLE001
            return []

    def _save_own_skill(self, name: str, description: str, instructions: str) -> str:
        try:
            return self.extensions.skills.save_new(name, description, instructions).name
        except (ValueError, AttributeError):
            return ""

    def _disable_own_skill(self, name: str, reason: str) -> None:
        from .skills import DISABLED
        self.extensions.skills.set_status(name, DISABLED)

    def _set_own_skill(self, name: str, on: bool) -> None:
        from .skills import DISABLED, ENABLED
        self.extensions.skills.set_status(name, ENABLED if on else DISABLED)

    def background_llm(self):
        """她自己过日子、整理记忆用的模型：设置了“后台的事”就用它（用不了换日常的），否则用日常模型。"""
        if self.background is not None:
            return self.background
        llm = self.agent.llm
        # 没单独设置：用日常模型（连同它后面接的免费模型池），但按“后台的事”守规矩（预算快用完时不用付费模型）
        if isinstance(llm, routing.RoutedLLM):
            return routing.RoutedLLM(list(llm.chain), gate=self.gate or llm.gate, kind="background", extra=llm.extra)
        return routing.RoutedLLM([(routing.label_of(llm), llm)], gate=self.gate, kind="background") if self.gate else llm

    # ---------- 语音条、表情包（expressive.py） ----------

    def _sing_ref(self) -> Path | None:
        """她唱歌照着哪个声音：她现在说话用的那个声音的参考录音（本机朗读才有）。"""
        from . import local_tts as lt
        try:
            r = vc.resolve(vc.VoiceSettings.from_local(cfg.read_local_settings(self.local_path)), self.env_values(),
                           tts_state=self.tts)
            ref = str((r.get("tts") or {}).get("ref") or "")
        except Exception:  # noqa: BLE001
            return None
        if not ref and self.tts is not None:
            try:
                ref = str(self.tts.ref_path(lt.split_voice(lt.DEFAULT_VOICE)[1]))
            except Exception:  # noqa: BLE001
                ref = ""
        return Path(ref) if ref and Path(ref).is_file() else None

    def _free_gpu(self) -> tuple[float, str]:
        """最大那块显卡现在空着多少 GB、叫什么（用本机大脑的引擎看；看不了 = (0, "")，唱歌就用 CPU）。"""
        b = self.brain
        engine = b.engine_path() if b is not None else None
        if engine is None:
            return 0.0, ""
        try:
            devs = lb.parse_devices(b.runner([str(engine), "--list-devices"]))
        except Exception:  # noqa: BLE001
            return 0.0, ""
        gpu = max(devs, key=lambda d: d["mib"], default=None)
        return (round(gpu["free"] / 1024, 1), gpu["name"]) if gpu else (0.0, "")

    def voice_note_ready(self) -> bool:
        """能不能录语音条：语音组件装好了、语音合成设置好了（用“设置 → 语音对话”里的声音）。"""
        return not self.voice_note_why()

    def voice_note_why(self) -> str:
        """为什么现在录不了语音条（空 = 能录）。"""
        try:
            inst = vc.installed()
            if not inst["installed"]:
                return "语音组件还没装好（缺少：" + "、".join(inst["missing"]) + "），在“设置 → 语音”里点“安装语音组件”"
            r = vc.resolve(vc.VoiceSettings.from_local(cfg.read_local_settings(self.local_path)), self.env_values(),
                           tts_state=self.tts)
            bad = [p for p in vc.problems(r) if "语音合成" in p]
            return bad[0] if bad else ""
        except Exception as e:  # noqa: BLE001
            return f"查不了语音设置：{type(e).__name__}"

    def chat_voice(self) -> str:
        """打字聊天时她用声音回的多少（voice.CHAT_VOICES）。"""
        try:
            return vc.VoiceSettings.from_local(cfg.read_local_settings(self.local_path)).chat_voice
        except Exception:  # noqa: BLE001
            return vc.DEFAULT_CHAT_VOICE

    def voice_note(self, text: str) -> dict | None:
        """把她这句话录成语音条：存到 data/media/voice-*.wav，返回 {"file", "seconds"}。录不了返回 None（照常打字发）。"""
        import asyncio as _asyncio

        from . import expressive as ex
        self.voice_note_error = self.voice_note_why()
        if self.voice_note_error:
            from . import diagnostics
            diagnostics.report("语音条没录成", self.voice_note_error, kind="voice")
            return None
        from .voice_pipeline import preview_tts, speakable
        self.voice_used()
        words = speakable(text)
        if not words:
            self.voice_note_error = "这句没有能念出来的字"
            return None
        r = vc.resolve(vc.VoiceSettings.from_local(cfg.read_local_settings(self.local_path)), self.env_values(),
                       tts_state=self.tts)
        try:
            wav = _asyncio.run(_asyncio.wait_for(
                preview_tts(r["tts"], words, transport=getattr(self, "voice_transport", None)), NOTE_TIMEOUT))
        except Exception as e:  # noqa: BLE001
            why = f"{NOTE_TIMEOUT} 秒还没录好" if isinstance(e, (TimeoutError, _asyncio.TimeoutError)) else (str(e) or type(e).__name__)
            self.voice_note_error = f"{r['tts'].get('name') or '语音合成'}：{why}"[:200]
            print(f"[语音条] 没录成：{self.voice_note_error}", flush=True)
            from . import diagnostics       # 以前只打在窗口里，开发者看不到语音条为什么没录成
            diagnostics.report("语音条没录成", self.voice_note_error, f"这句：{words[:80]}（{len(words)} 字）", kind="voice")
            return None
        media = self.settings.data_dir / "media"
        name = ex.new_voice_name()
        try:
            media.mkdir(parents=True, exist_ok=True)
            (media / name).write_bytes(wav)
        except OSError:
            return None
        ex.prune_voices(media)
        autoplay = vc.VoiceSettings.from_local(cfg.read_local_settings(self.local_path)).autoplay
        return {"file": name, "seconds": ex.wav_seconds(wav), **({"autoplay": True} if autoplay else {})}

    def call_voice_note(self, pcm: bytes, rate: int, done: dict) -> dict | None:
        """电话里她这一轮说出去的声音（voice_pipeline.CallRecorder）→ 存成语音条、记到聊天记录里这句回答上。
        聊天里这句就和打字时一样是一条语音（“转文字”看文字），不再只是一段字（2026-12-03 他：之前会发语音条，现在都是文字）。
        “偶尔”用声音的不换（他要的是大多数时候看字）。返回 {"file", "seconds"}；不存返回 None。"""
        from . import expressive as ex
        from .voice_pipeline import pcm_to_wav
        if self.chat_voice() not in ("often", "always") or self.agent is None:
            return None
        answer = str(done.get("answer") or "")
        if not answer.strip():
            return None
        wav = pcm_to_wav(pcm, rate)
        media = self.settings.data_dir / "media"
        name = ex.new_voice_name()
        try:
            media.mkdir(parents=True, exist_ok=True)
            (media / name).write_bytes(wav)
        except OSError:
            return None
        ex.prune_voices(media)
        note = {"file": name, "seconds": ex.wav_seconds(wav), "call": True}
        if self.agent.attach_media(answer, {"voice": note}):
            self.save_session()
        diag.event("call.voice_note", task_id=str(done.get("task_id") or ""), seconds=note["seconds"])
        return note

    def describe_stickers(self) -> None:
        """他直接放进 data/stickers、文件名看不出意思的表情包：后台看一眼写上意思（一次只看几个，同时只跑一个）。"""
        stickers = getattr(self.agent, "stickers", None) if self.agent is not None else None
        looker = getattr(self.agent, "looker", None) if self.agent is not None else None
        if stickers is None or looker is None or getattr(self, "_describing_stickers", False):
            return
        if not any(not e.get("desc") for e in stickers.entries()):
            return
        self._describing_stickers = True

        def run() -> None:
            try:
                stickers.describe_missing(lambda p: looker._call(
                    p, "这是一个聊天用的表情包。用一句话（15 字以内）说它表达的情绪或意思，图上有字就照抄进去。只写这一句。"))
            finally:
                self._describing_stickers = False

        threading.Thread(target=run, daemon=True).start()

    def world_prompt(self) -> str:
        if self.world_hub is None or not getattr(self, "world_enabled", False):
            # 屏幕小世界关着、UE5 形象开着：也可以配动作（只是表情，没有“凑近”）
            return gestures.prompt(allow_lean=False) if self.avatar_on() else ""
        return self.world_hub.world.prompt_block()

    def world_parts(self) -> tuple[str, str]:
        """(不变的说明, 此刻的状态)：不变的进系统提示，此刻的附在用户这句话后面（agent.dynamic_context）。"""
        if self.world_hub is None or not getattr(self, "world_enabled", False):
            return (gestures.prompt(allow_lean=False) if self.avatar_on() else "", "")
        return self.world_hub.world.prompt_parts()

    def world_active(self) -> wd.WorldHub | None:
        return self.world_hub if self.world_hub is not None and getattr(self, "world_enabled", False) else None

    @staticmethod
    def _session_file(settings: cfg.Settings) -> Path:
        return settings.data_dir / "session.json"

    def _load_session(self, settings: cfg.Settings) -> list[dict]:
        """刚启动：接着上次开着的那段对话；以前（只有一段对话时）的 session.json 也认。"""
        cid = self.chats.current() if self.chats else ""
        if cid:
            data = self.chats.read(cid)
            if data is not None:
                self.chat_id = cid
                self._earlier_loaded = data.get("earlier")
                return data["messages"]
        self.chat_id = cid or ChatStore.new_id()
        if self.chats:
            self.chats.set_current(self.chat_id)
        try:
            data = json.loads(self._session_file(settings).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(data, list):
            return []
        return [m for m in data if isinstance(m, dict) and m.get("role") in ("user", "assistant")
                and isinstance(m.get("content"), str)][-40:]

    def save_session(self) -> None:
        """保存当前对话，重启后还能接着聊。"""
        path = self._session_file(self.settings)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.agent.history[-40:], ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass
        if self.chats is not None:
            if not self.chat_id:
                self.chat_id = ChatStore.new_id()
                self.chats.set_current(self.chat_id)
            self.chats.save(self.chat_id, self.agent.history, self.agent.earlier.dump())

    def new_chat(self) -> None:
        """开新对话：现在这段已经存好了，换个新编号。"""
        self.save_session()
        self.agent.reset()
        self.chat_id = ChatStore.new_id()
        if self.chats is not None:
            self.chats.set_current(self.chat_id)
        self.save_session()

    def open_chat(self, chat_id: str) -> bool:
        data = self.chats.read(chat_id) if self.chats and self.chats.valid(chat_id) else None
        if data is None:
            return False
        self.save_session()
        self.agent.reset()
        self.agent._history.extend(data["messages"])
        self.agent.earlier.load(data.get("earlier"))
        self.chat_id = chat_id
        self.chats.set_current(chat_id)
        self.save_session()
        return True

    def env_values(self) -> dict[str, str]:
        env = cfg.read_env_file(self.env_path)
        env.update(os.environ if self.environ is None else self.environ)
        return env


def _host_name(host_header: str) -> str:
    """"127.0.0.1:8765" → "127.0.0.1"；"[::1]:8765" → "[::1]"。"""
    if host_header.startswith("["):
        return host_header.split("]", 1)[0] + "]"
    return host_header.rsplit(":", 1)[0]


def _mask(key: str) -> str:
    return f"••••{key[-4:]}" if len(key) >= 8 else ("已保存" if key else "")


def _memory_dict(m: Memory) -> dict:
    return asdict(m)


def away_text(secs: float) -> str:
    """离开了多久，用她会说的话。"""
    m = secs / 60
    if m < 1:
        return "不到一分钟"
    if m < 90:
        return f"大约 {round(m)} 分钟"
    if m < 36 * 60:
        return f"大约 {round(m / 60)} 小时"
    return f"大约 {round(m / 1440)} 天"


# ---------------------------------------------------------------- 请求格式

class PaintIn(BaseModel):
    """设置里试画一张（painter.py）。"""
    prompt: str = Field("", max_length=900)
    size: str = "square"


class PaintKeyIn(BaseModel):
    """设置里填画图服务的 Key（写进 .env，和别处同一个变量名）。"""
    service: str
    api_key: str = Field("", max_length=400)


class PlatformApproveIn(BaseModel):
    secrets: dict[str, str] = {}      # {变量名: 他贴的 Token}


class CatalogAddIn(BaseModel):
    secret: str = ""        # 平台账号那几项：他粘贴的 Token（核对后存进 .env，不写进 mcp.json）


class Permissions(BaseModel):
    allow_shell: bool = False
    allow_read_outside_root: bool = False
    allow_write_outside_root: bool = False


class SettingsIn(BaseModel):
    provider: str = "custom"    # “custom” 表示新添加一个自定义接口；c-xxxx 是已添加的自定义接口
    name: str = ""              # 自定义接口的名字（留空按地址自动起名）
    base_url: str
    model: str = ""
    # False = 只保存（接口、Key 记下，选的模型记成这家的“上次选的”），她现在用的模型不变（12-06 他：只想保存不想使用）
    use: bool = True
    temperature: float = Field(0.7, ge=0, le=2)
    api_key: str = ""          # 留空表示沿用已保存的 Key
    working_dir: str = ""
    permissions: Permissions = Permissions()
    verify: bool | None = None  # 完成检查是否请检查员；None 表示不改（兼容旧网页）
    # 她连续多久没有任何动静就算卡住、停下来（分钟，3–60）；None = 不改（兼容旧网页）。任务本身不限时、不限步数
    stall_minutes: int | None = Field(None, ge=cfg.STALL_MIN // 60, le=cfg.STALL_MAX // 60)


class ProbeIn(BaseModel):
    provider: str = "custom"
    base_url: str
    model: str = ""
    api_key: str = ""          # 留空表示用已保存的 Key


class ModelRef(BaseModel):
    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=300)


class ModelCheckIn(BaseModel):
    items: list[ModelRef] = Field(default_factory=list, max_length=200)
    wait: bool = False          # 测试用：等试完再返回


class FavoriteIn(ModelRef):
    on: bool = True


class SwitchIn(BaseModel):
    model: str = Field(min_length=1)
    provider: str = ""          # 留空表示沿用当前服务
    base_url: str = ""


class SkillToggleIn(BaseModel):
    enabled: bool


class SkillInstallIn(BaseModel):
    url: str = Field(min_length=1, max_length=500)


class SkillRestoreIn(BaseModel):
    id: str = Field(min_length=1, max_length=40)


class McpConfigIn(BaseModel):
    text: str = Field(max_length=200_000)
    base: str | None = Field(default=None, max_length=200_000)   # 网页打开时读到的内容：文件在别处改过就不覆盖


class EvolveUndoIn(BaseModel):
    id: str


class EvalRunIn(BaseModel):
    planning: bool = True     # False：关掉任务计划和自我提醒，和 P2 之前的做法对比
    self_check: bool = True   # False：关掉回答前的自查（答应以后 / 没做说成做了 / 叫错人 / 编他的话），看这些规则能不能删
    suite: str = "daily"      # daily 能力评估 / memory 记忆考试（evals/memory_exam.yaml）/ memory_big 记忆大考 / own
    #                           / talk 说话违和检查（evals/talk_checks.yaml）


class ClientLogIn(BaseModel):
    kind: str = Field(default="error", max_length=20)
    text: str = Field(default="", max_length=4000)


class ChatIn(BaseModel):
    message: str = Field(default="", max_length=50_000)
    images: list[str] = Field(default_factory=list, max_length=6)     # 他这句话带的图片（/api/images 存下的文件名）
    files: list[str] = Field(default_factory=list, max_length=6)      # 他这句话带的文件（/api/files 存下的相对路径）


class FileIn(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    data: str = Field(min_length=4, max_length=70_000_000)            # data:…;base64,… 或纯 base64


class ImageIn(BaseModel):
    data: str = Field(min_length=10, max_length=25_000_000)            # data:image/png;base64,… 或纯 base64


class MemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=5_000)
    tags: list[str] = []
    kind: str = ""


class ForgetIn(BaseModel):
    reason: str = ""


class MemoryAutoIn(BaseModel):
    enabled: bool


class MeaningIn(BaseModel):
    provider: str = "siliconflow"
    base_url: str = ""
    model: str = ""
    api_key: str = ""


class AvatarSettingsIn(BaseModel):
    enabled: bool | None = None
    host: str | None = None
    port: int | None = None
    body_port: int | None = None
    subject: str | None = None
    lip_delay_ms: int | None = None
    head_motion: float | None = None


class CameraSettingsIn(BaseModel):
    enabled: bool | None = None
    source: str | None = None
    index: int | None = None
    mirror: bool | None = None


class HelloSettingsIn(BaseModel):
    enabled: bool


class NeedIn(BaseModel):
    venture: str
    need: str
    text: str = ""


class WorldSettingsIn(BaseModel):
    enabled: bool | None = None
    closeup: bool | None = None
    life_running: bool | None = None
    outing: bool | None = None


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


# ---------------------------------------------------------------- 工具函数

def _key_env_for(provider_id: str, customs: list[dict] | None = None) -> str:
    p = get_provider(provider_id, customs)
    return p["key_env"] if p else "YUANDAI_API_KEY"


def _check_base_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(400, "地址要以 http:// 或 https:// 开头")
    return url


# 名字里带这些词的通常不是聊天模型（画图、向量、语音、审核等），列表里单独归一组
_NON_CHAT = re.compile(
    r"embed|rerank|whisper|tts|speech|transcri|audio|dall-e|gpt-image|imagen|image-gen|-image|"
    r"veo|sora|moderation|stable-diffusion|sdxl|flux|kolors|cogview|wanx|text-to-|video|bge-|m3e", re.I)


def _model_info(item: Any) -> dict | None:
    mid = item.get("id") if isinstance(item, dict) else item
    if not isinstance(mid, str) or not mid:
        return None
    mid = mid.removeprefix("models/")
    info: dict[str, Any] = {"id": mid, "kind": "other" if _NON_CHAT.search(mid) else "chat", "tools": None}
    if isinstance(item, dict):
        # OpenRouter 等会给出更准确的信息：输出类型、是否支持工具调用
        arch = item.get("architecture") or {}
        outs = arch.get("output_modalities") if isinstance(arch, dict) else None
        if isinstance(outs, list) and outs:
            info["kind"] = "chat" if "text" in outs else "other"
        params = item.get("supported_parameters")
        if isinstance(params, list):
            info["tools"] = "tools" in params
        name = item.get("name") or item.get("display_name") or item.get("displayName")
        if isinstance(name, str) and name and name != mid:
            info["name"] = name
        # OpenRouter 等在列表里直接给价格：输入、输出都是 0 就是免费的（比按名字猜准）
        if item.get("isFree") is True or item.get("is_free") is True or item.get("free") is True:
            info["price"] = "free"                  # Kilo 等直接标着免费
        price = item.get("pricing")
        if "price" not in info and isinstance(price, dict) and ("prompt" in price or "completion" in price):
            try:
                zero = float(price.get("prompt") or 0) == 0 and float(price.get("completion") or 0) == 0
                info["price"] = "free" if zero else "paid"
            except (TypeError, ValueError):
                pass
    return info


def _list_models(base_url: str, api_key: str, transport: httpx.BaseTransport | None = None,
                 timeout: float = 20) -> list[dict]:
    from .net import route_note
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    headers.update(vendor_headers(base_url))

    def get(via):
        with httpx.Client(timeout=timeout, transport=transport, trust_env=False, proxy=via) as c:
            return c.get(base_url + "/models", headers=headers)
    via = None if transport is not None else NET.route(base_url)
    r, both = get(via), False
    if r.status_code in (400, 403) and transport is None and api_health.blocked_by_place(r.text or ""):
        other = NET.failed(base_url, via)       # 对方按 IP / 地区拒绝：换条路（直连 ↔ 代理）再试一次
        if other != via:
            r, via, both = get(other), other, True
    if r.status_code != 200:
        where = route_note(via, both) if api_health.blocked_by_place(r.text or "") else ""
        raise RuntimeError(f"获取模型列表失败（{r.status_code}）：{r.text[:300]}{where}")
    data = r.json()
    if isinstance(data, dict):
        items = data.get("data") or data.get("models") or []
    else:
        items = data
    seen: dict[str, dict] = {}
    for it in items or []:
        info = _model_info(it)
        if info and info["id"] not in seen:
            seen[info["id"]] = info
    return sorted(seen.values(), key=lambda m: (m["kind"] != "chat", m["id"].lower()))


class FreePoolIn(BaseModel):
    enabled: bool | None = None
    refresh: bool = False


class BrainIn(BaseModel):
    enabled: bool | None = None
    gguf: str | None = Field(None, max_length=1000)
    engine: str | None = Field(None, max_length=1000)
    ctx: int | None = None
    vision: bool | None = None
    mtp: bool | None = None
    yield_to_heavy: bool | None = None
    extra: str | None = Field(None, max_length=500)
    thinking: str | None = None
    exclude: list[str] | None = Field(None, max_length=200)


class NetworkIn(BaseModel):
    mode: str = Field("auto", max_length=10)
    proxy: str = Field("", max_length=300)


def _remember_recent(local: dict, provider: str, base_url: str, model: str) -> None:
    """记录最近用过的模型（最多 8 个），供对话页快速切换。"""
    # 同一个地址可以添加成多个自定义接口（例如不同的 Key），所以按“服务 + 地址 + 模型”去重
    recent = [r for r in (local.get("recent") or [])
              if isinstance(r, dict) and not (r.get("provider") == provider and r.get("base_url") == base_url
                                               and r.get("model") == model)]
    local["recent"] = [{"provider": provider, "base_url": base_url, "model": model}] + recent[:7]


def _eval_brief(r: dict) -> dict:
    return {"id": r["id"], "title": r["title"], "category": r["category"], "passed": r["passed"],
            "model_error": r.get("model_error", False),
            "failed": [f"{c['check']}：{c['detail']}" for c in r["checks"] if not c["ok"]],
            # 没通过时把远黛的原话给用户看，才知道是答错了、说法不同，还是模型没认自己是远黛
            "answer": "" if r["passed"] or r.get("model_error") else (r.get("answer") or "")[:300],
            "retried": r.get("retried", False), "seconds": r["seconds"]}


def _proposal_brief(p: dict) -> dict:
    comp = p.get("comparison") or {}
    return {k: p.get(k) for k in ("id", "created", "status", "message", "model", "suite_version", "from_version",
                                  "diagnosis", "changes")} | {"summary": comp.get("summary")}


def _friendly_error(e: Exception) -> str:
    if isinstance(e, httpx.ConnectError):
        return explain_error("ConnectError: " + str(e))
    if isinstance(e, httpx.TimeoutException):
        return explain_error("Timeout: " + str(e))
    return explain_error(str(e))


# ---------------------------------------------------------------- 应用

def _done_event(result, t0: float) -> dict:
    """一个任务结束时推给网页的消息（打字聊天和语音对话共用）。"""
    return {"type": "done", "ok": result.ok, "answer": result.answer, "error": result.error,
            "model_calls": result.model_calls, "tool_calls": result.tool_calls,
            "verify_calls": result.verify_calls, "task_id": result.task_id,
            "status": result.status, "resumable": result.status in RESUMABLE,
            "verification": result.verification, "gesture": getattr(result, "gesture", ""),
            "media": getattr(result, "media", None) or {},
            "progress": getattr(result, "progress", None),
            "seconds": round(time.time() - t0, 1)}


class VoiceIn(BaseModel):
    stt: str = "local"
    stt_base_url: str = ""
    stt_model: str = ""
    stt_key: str = ""
    tts: str = "edge"
    tts_voice: str = ""
    tts_base_url: str = ""
    tts_model: str = ""
    tts_key: str = ""
    turn_wait: str = ""   # 空 = 不改（快 / 适中 / 耐心：他停多久才算说完）
    chat_voice: str = ""  # 空 = 不改（打字聊天时她用声音回的多少：偶尔 / 经常 / 每句）
    autoplay: bool | None = None   # 空 = 不改（她的语音条自动放）
    wake: bool | None = None       # 空 = 不改（喊名字叫醒她；老网页用，新的用 start）
    start: str = ""                # 空 = 不改（怎么叫她接电话：喊名字 / 一直在线 / 只用快捷键）
    ready: str = ""                # 空 = 不改（随时待命 / 释放内存）
    tts_quality: str = ""  # 空 = 不改（本机朗读念得多细：快 / 细 / 最细）
    hangup_words: list[str] | str | None = None   # 空 = 不改（挂电话的口令；[] / "" = 不用口令）


class HangupIn(BaseModel):
    by: str = ""          # 怎么挂的：button / word（说了口令）/ key（Esc、空格、快捷键）/ idle / page / error


CALL_HOWS = ("wake", "always", "hotkey", "space", "button")


class CallTimingIn(BaseModel):
    how: str = "button"   # 怎么接起来的：喊名字 / 一直在线自动接 / 快捷键 / 空格 / 点按钮
    first: bool = False   # 名字后面接着说了事（直接回答那句）
    ms: dict = {}         # 从叫她起每一步到了第几毫秒：info / mic / answer / connected / speaking（喊名字的还有 spotted、quiet）


class VoiceDesignIn(BaseModel):
    desc: str             # 他写的：想要什么样的声音
    name: str = ""
    line: str = ""        # 参考录音念的话（空 = 默认那句）
    style: str = ""       # VoxCPM2 每句话带的语气（空 = 用描述）
    use_style: bool = True
    count: int = 0        # 做几个（0 = local_tts.DESIGN_COUNT）


class VoiceRemoteIn(BaseModel):
    host: str = ""        # 朗读服务器的公网 IP（tts_remote.py）
    new: bool = False     # 重新生成密码和证书（服务器上要再运行一次脚本）


class VoiceOfferIn(BaseModel):
    sdp: str
    type: str
    pc_id: str | None = None
    restart_pc: bool | None = None
    first: str = ""       # 喊名字叫醒她时名字后面接着说的话：通话里的第一句（她直接回答，不先说“我在，你说”）


class IceCandidateIn(BaseModel):
    candidate: str = ""
    sdp_mid: str | None = None
    sdp_mline_index: int | None = None


class VoicePatchIn(BaseModel):
    pc_id: str
    candidates: list[IceCandidateIn] = Field(default_factory=list)


class VoicePreviewIn(BaseModel):
    text: str = ""       # 空 = 说一句像她平时打电话那样的话（voice.SAMPLE_LINE）
    tts: str = ""        # 挑声音时试听别的（不保存）：哪家
    voice: str = ""      # 哪个声音


class VoiceCloneIn(BaseModel):
    name: str = ""
    audio: str           # data:audio/…;base64,…
    text: str = ""       # 这段声音说的是什么（不写就听写）


class VoiceUseIn(BaseModel):
    tts: str
    voice: str


class VoiceRenameIn(BaseModel):
    tts: str
    voice: str
    name: str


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


def create_app(state: AppState | None = None, allow_any_host: bool = False,
               transport: httpx.BaseTransport | None = None,
               voice_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    """transport / voice_transport：测试时换成假的网络（模型服务 / 语音识别和合成）。"""
    keeper = None
    if state is None:
        # 真的打开远黛（不是测试）：data/ 被清空、换掉了（切 git 分支……）就从项目外面的备份找回；之后定时备份（keepsafe.py）
        from . import keepsafe
        try:
            s0 = cfg.load_settings()
            keeper = keepsafe.on_start(s0.data_dir, cfg.DEFAULT_ENV_PATH)
        except Exception:  # noqa: BLE001 — 备份出问题不能让远黛打不开
            keeper = None
    st = state or AppState()
    st.voice_transport = voice_transport
    st.model_transport = transport

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        if st.world_hub is not None:
            st.world_hub.start()      # 生活推进的后台线程
        if st.updates is not None:      # 这次运行的是哪一版：每个任务的记录里带上（会同步到云端）
            from . import updates as upd
            await asyncio.to_thread(upd.remember_running, st.updates)
        if st.mind_every:
            st.mind_stop.clear()
            threading.Thread(target=st.mind_loop, name="yuandai-mind", daemon=True).start()
        if st.brain_every:
            st.brain_stop.clear()
            if st.brain is not None and st.settings.brain.enabled:
                await asyncio.to_thread(st.brain.tick)      # 一开远黛就开始加载模型，不等第一个 5 秒
            st.voice_ready_tick()                           # 随时待命：一开远黛就在后台把识别模型加载好（第一次叫她不用等）
            threading.Thread(target=st.brain_loop, name="yuandai-brain", daemon=True).start()
        yield
        if keeper is not None:
            await asyncio.to_thread(keeper.stop)      # 关之前再备份一次
        st.mind_stop.set()
        st.brain_stop.set()
        if st.tts is not None:
            await asyncio.to_thread(st.tts.shutdown)    # 本机朗读也一起关
        if st.brain is not None:
            await asyncio.to_thread(st.brain.shutdown)  # 本机大脑跟着远黛一起关，不留着占显存（以后也不再开）
        from .jobs import JOBS
        await asyncio.to_thread(JOBS.stop_all)     # 她开的后台命令一起结束，不留没人管的进程
        if st.face_sender is not None:
            await asyncio.to_thread(st.face_sender.stop)
        if st.camera is not None:
            await asyncio.to_thread(st.camera.stop)
        if st.world_hub is not None:
            await asyncio.to_thread(st.world_hub.stop)
        handler = getattr(_app.state, "voice_handler", None)
        if handler is not None:   # 退出时挂断语音通话
            with contextlib.suppress(Exception):
                await handler.close()
        if st.extensions:  # 退出时关掉 MCP 服务的连接和子进程
            await asyncio.to_thread(st.extensions.close)

    app = FastAPI(title="远黛", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.yd = st
    st.in_call = lambda: bool(getattr(app.state, "voice_handler", None) and app.state.voice_handler._pcs_map)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        """没想到的出错：把原因告诉网页（不然只显示“请求失败（500）”，你和我都不知道哪里坏了）。
        完整的出错经过照样打在远黛的窗口里，也记进程序出错记录（发云端，开发者自己查）。"""
        diag.report_exc(f"{request.method} {_DIGITS_RE.sub('#', request.url.path)}", exc)
        return JSONResponse({"detail": f"远黛这边出错了：{type(exc).__name__}: {exc}"}, status_code=500)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if not allow_any_host:
            if _host_name(request.headers.get("host") or "") not in LOCAL_HOSTS:
                return JSONResponse({"detail": "只允许本机访问"}, status_code=403)
            origin = request.headers.get("origin")
            if origin and origin.split("://", 1)[-1] != request.headers.get("host"):
                return JSONResponse({"detail": "拒绝跨站请求"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    # ---------- 页面 ----------

    @app.get("/")
    def index():
        return _web_file("index.html")

    @app.get("/static/{rel:path}")
    def static_file(rel: str):
        return _web_file(rel)

    @app.get("/world")
    def world_page():
        """远黛的房间（网页临时窗口；可以全屏，也可以用动态壁纸软件当壁纸）。"""
        return _web_file("world.html")

    @app.post("/api/problem")
    async def page_problem(request: Request):
        """网页自己的脚本出错（app.js 报错、请求发不出去）：记进程序出错记录，开发者在云端看得到。"""
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        body = body if isinstance(body, dict) else {}
        where = "网页 " + str(body.get("where") or body.get("source") or "")[:120]
        diag.report(where, str(body.get("message") or "")[:1000], str(body.get("stack") or "")[:4000], kind="page")
        return {"ok": True}

    @app.get("/api/ping")
    def ping():
        # stale=True：程序文件已经更新，但这个后台还是旧的，需要重启
        changed = CODE.changed()
        return {"app": "yuandai", "version": RUNNING_VERSION, "stale": bool(changed), "changed": changed[:5],
                "pid": os.getpid(), "can_restart": _can_restart()}

    def _can_restart() -> bool:
        return getattr(app.state, "uvicorn_server", None) is not None and os.environ.get("YUANDAI_LAUNCHER") == "1"

    @app.post("/api/restart")
    def restart(request: Request):
        """网页上点“立即重启”：退出并让启动器（launch.py）用更新后的程序重新启动，地址不变。"""
        if request.headers.get("x-yuandai") != "1":
            raise HTTPException(403, "缺少请求头")
        if not _can_restart():
            raise HTTPException(409, "这个远黛不是双击启动的，请关掉窗口后重新打开")
        if st.busy:                     # 她在回答：这一句说完再重启（网页等着 pid 变了再刷新）
            st.after_turn.append(_do_restart)
            return {"ok": True, "later": True, "pid": os.getpid()}
        _do_restart()
        return {"ok": True}

    st.restart_fn = lambda: _do_restart()
    st.can_restart = lambda: _can_restart()
    st.voice_active = lambda: bool(getattr(app.state, "voice_tasks", None))

    def _do_restart() -> None:
        app.state.exit_code = RESTART_CODE
        if st.brain is not None:
            # 先关模型：退出时要等网页的连接断开、别的东西收尾，等太久会被直接结束，模型就留在显存里了
            threading.Thread(target=st.brain.shutdown, daemon=True, name="brain-shutdown").start()
        if st.tts is not None:
            threading.Thread(target=st.tts.shutdown, daemon=True, name="tts-shutdown").start()
        app.state.uvicorn_server.should_exit = True

    @app.post("/api/desktop/show")
    def desktop_show(request: Request):
        """又双击了一次远黛的图标：已经开着的这个远黛把自己的窗口拿出来（不再开第二个）。"""
        if request.headers.get("x-yuandai") != "1":
            raise HTTPException(403, "缺少请求头")
        show = getattr(app.state, "desktop_show", None)
        if show is None:
            return {"ok": False}
        threading.Thread(target=show, daemon=True).start()
        return {"ok": True}

    @app.post("/api/shutdown")
    def shutdown(request: Request):
        """让新启动的远黛替换掉还开着的旧版本。要求自定义请求头：其他网站的页面发不出这种请求。"""
        if request.headers.get("x-yuandai") != "1":
            raise HTTPException(403, "缺少请求头")
        server = getattr(app.state, "uvicorn_server", None)
        if server is None:
            raise HTTPException(409, "这个远黛不是由启动器运行的")
        server.should_exit = True
        return {"ok": True}

    # ---------- 设置 ----------

    @app.get("/api/state")
    def get_state():
        s = st.settings
        env = st.env_values()
        customs = st.customs()
        provider = s.provider or guess_provider(s.base_url, customs)
        if provider not in {pp["id"] for pp in all_providers(customs)}:
            provider = guess_provider(s.base_url, customs)
        p = get_provider(provider, customs)
        needs_key = p["needs_key"] if p else False
        configured = st.local_path.exists() or bool(s.api_key) or not needs_key
        from .keepsafe import notice as keep_notice
        return {
            "configured": configured,
            "notice": keep_notice(s.data_dir),          # 刚从备份找回了设置 / 聊天：提示一次
            "busy": st.busy,
            "interrupted": [t for t in st.interrupted
                            if (st.tasks.meta(t) or {}).get("status") == INTERRUPTED],
            "settings": {
                "provider": provider,
                "base_url": s.base_url,
                "model": s.model,
                "temperature": s.temperature,
                "working_dir": str(s.working_dir),
                "key_saved": bool(s.api_key),
                "key_masked": _mask(s.api_key),
                "verify": s.verify != "off",
                "stall_minutes": round(s.stall_timeout / 60),
                "permissions": {
                    "allow_shell": s.allow_shell,
                    "allow_read_outside_root": s.allow_read_outside_root,
                    "allow_write_outside_root": s.allow_write_outside_root,
                },
            },
            "recent": [r for r in (cfg.read_local_settings(st.local_path).get("recent") or []) if isinstance(r, dict)],
            "providers": [
                {**pp, "key_saved": bool(env.get(pp["key_env"])), "key_masked": _mask(env.get(pp["key_env"], ""))}
                for pp in all_providers(customs)
            ],
        }

    @app.post("/api/settings")
    def save_settings(body: SettingsIn):
        base_url = _check_base_url(body.base_url)
        model = body.model.strip()
        if not model and body.use:
            raise HTTPException(400, "请选择或填写模型名")
        working_dir = body.working_dir.strip() or "."
        wd = Path(working_dir).expanduser()
        wd_abs = wd if wd.is_absolute() else cfg.work_base() / wd
        if not wd_abs.is_dir():
            raise HTTPException(400, f"工作目录不存在：{working_dir}")

        local = cfg.read_local_settings(st.local_path)
        customs = clean_customs(local.get("custom_providers"))
        provider = body.provider
        name = body.name.strip()[:40]
        if provider == NEW_CUSTOM:
            # 添加一个新的自定义接口：自己的 id 和 Key 变量，不会覆盖已有的
            provider = new_custom_id()
            customs.append({"id": provider, "name": name or default_name(base_url), "base_url": base_url,
                            "key_env": key_env_for_new(provider)})
        elif provider.startswith("c-"):
            entry = next((c for c in customs if c["id"] == provider), None)
            if entry is None:
                raise HTTPException(404, "这个自定义接口已经被删除了，请重新添加")
            entry["base_url"] = base_url
            if name:
                entry["name"] = name
        elif get_provider(provider) is None:
            raise HTTPException(400, f"不认识的服务：{provider}")
        local["custom_providers"] = [{k: c[k] for k in ("id", "name", "base_url", "key_env")} for c in customs]
        key_env = _key_env_for(provider, clean_customs(local["custom_providers"]))
        warnings = []
        if body.api_key.strip():
            cfg.write_env_value(st.env_path, key_env, body.api_key.strip())
            real_env = os.environ if st.environ is None else st.environ
            if real_env.get(key_env) and real_env.get(key_env) != body.api_key.strip():
                warnings.append(f"系统环境变量里已经有 {key_env}，远黛会优先用环境变量里的那个 Key。")
        if not body.use:
            # 只保存：接口和 Key 记下；选了模型就记成这家“上次选的”（放在最近列表的后面，不顶掉正在用的）
            if model:
                rest = [r for r in (local.get("recent") or []) if isinstance(r, dict)
                        and not (r.get("provider") == provider and r.get("model") == model)]
                local["recent"] = (rest[:7] + [{"provider": provider, "base_url": base_url, "model": model}])
            cfg.write_local_settings(local, st.local_path)
            applied = st.apply_settings() if body.api_key.strip() else True    # 换了 Key：别处（后台、备用）用这家的也换上
            return {"ok": True, "warnings": warnings, "state": get_state(), "applied": applied, "provider": provider,
                    "saved_only": True}

        local["provider"] = provider
        local["working_dir"] = working_dir
        local["model"] = {**(local.get("model") or {}), "base_url": base_url, "model": model,
                          "api_key_env": key_env, "temperature": body.temperature}
        old = st.settings      # 现在实际生效的权限
        looser = [label for key, label in (("allow_shell", "允许运行命令"),
                                           ("allow_read_outside_root", "允许读工作目录以外的文件"),
                                           ("allow_write_outside_root", "允许写工作目录以外的文件"))
                  if getattr(body.permissions, key) and not getattr(old, key)]
        if looser:
            _confirm("放宽权限：" + "、".join(looser))
        local["permissions"] = body.permissions.model_dump()
        if body.verify is not None:
            local["verify"] = "auto" if body.verify else "off"
        budget = {k: v for k, v in (local.get("budget") if isinstance(local.get("budget"), dict) else {}).items()
                  if k not in ("max_steps", "task_time_limit")}           # 以前网页存的步数 / 时间上限：取消了
        if body.stall_minutes is not None:
            budget["stall_timeout"] = body.stall_minutes * 60
        if budget:
            local["budget"] = budget
        else:
            local.pop("budget", None)
        _remember_recent(local, provider, base_url, model)
        cfg.write_local_settings(local, st.local_path)
        applied = st.apply_settings()
        return {"ok": True, "warnings": warnings, "state": get_state(), "applied": applied}

    def _usage_info() -> dict:
        s = st.settings
        ledger = st.ledger
        summary = ledger.summary() if ledger is not None else usage.UsageLedger(s.data_dir / "usage").summary()
        cost = s.cost
        models: dict[str, bool] = {s.model: is_local_url(s.base_url)} if s.model else {}
        for r in (s.routes or {}).values():
            if isinstance(r, dict) and r.get("enabled") and r.get("model"):
                models.setdefault(r["model"], is_local_url(r.get("base_url", "")))
        for m in summary["by_model"]:
            models.setdefault(m["model"], bool(m.get("local")))
        spent, budget = st.gate.level() if st.gate is not None else (summary["month"]["cost"], 0.0)
        level = "none" if budget <= 0 else ("over" if spent >= budget else ("soft" if spent >= budget * usage.BUDGET_SOFT
                                                                               else "ok"))
        return {**summary,
                "budget": {"monthly": budget, "spent": round(spent, 4), "level": level, "soft": usage.BUDGET_SOFT},
                "settings": {"monthly_budget": cost["monthly_budget"], "local_yield": cost["local_yield"],
                             "escalate": cost["escalate"], "heavy_apps": cost["heavy_apps"],
                             "stepback_every": cost.get("stepback_every", 20)},
                "heavy_running": st.heavy.running() if cost["local_yield"] else "",
                "prices": [{"model": m} | usage.price_of(m, local, cost["prices"]).to_dict()
                           for m, local in models.items()]}

    @app.get("/api/usage")
    def usage_info():
        return _usage_info()

    # ----- 免费额度体检（api_health.py）：每个接口最近用得怎么样、为什么失败；挨个试一次；按结果排好后台 / 备用
    def _health_ctx() -> tuple[dict, dict, dict]:
        s = st.settings
        names = {str(p["base_url"]).rstrip("/"): p["name"] for p in all_providers(st.customs()) if p.get("base_url")}
        roles: dict[str, list[str]] = {}
        roles.setdefault(api_health.key_of(s.base_url, s.model), []).append("日常")
        for role, name in routing.ROLES.items():
            r = (s.routes or {}).get(role) or {}
            if r.get("enabled"):
                roles.setdefault(api_health.key_of(r.get("base_url", ""), r.get("model", "")), []).append(name)
        demand: dict = {}
        ledger = st.ledger
        if ledger is not None:
            now = time.time()
            months = {time.strftime("%Y-%m", time.localtime(now - d * 86400)) for d in (0, 7)}
            rows = [r for m in months for r in ledger.rows(m) if now - float(r.get("t") or 0) < 7 * 86400]
            if rows:
                days = max(1.0, min(7.0, (now - min(float(r["t"]) for r in rows)) / 86400))
                bg = sum(1 for r in rows if r.get("purpose") in ("过日子", "整理记忆", "主动说话"))
                demand = {"background": round(bg / days), "all": round(len(rows) / days)}
        return names, roles, demand

    def _health_info() -> dict:
        h = st.health
        if h is None:
            return {"models": [], "headline": "", "check": {}, "arrange": None, "checking": st.free_checking}
        names, roles, demand = _health_ctx()
        out = h.summary(names=names, roles=roles, demand=demand)
        out["arrange"] = api_health.arrange(out["models"])
        out["demand"] = demand
        out["checking"] = st.free_checking
        return out

    @app.get("/api/free_check")
    def free_check_info():
        return _health_info()

    @app.post("/api/free_check")
    def free_check_run():
        """体检：他填过 Key 的每家服务，挑几个免费的模型各问一句很短的（带一个工具，看它会不会用工具）。
        每个模型只问一次，花不了多少免费次数；结果和平时的记录记在一起。"""
        h = st.health
        if h is None:
            raise HTTPException(409, "还没准备好，稍等再试")
        if st.free_checking:
            raise HTTPException(409, "正在体检，等一下")
        st.free_checking = True
        try:
            s = st.settings
            env = st.env_values()
            jobs: dict[str, tuple[str, str, str]] = {}       # key → (base_url, model, api_key)
            problems = []
            for p in all_providers(st.customs()):
                if p.get("group") not in ("cloud", "custom") or not p.get("key_env") or not p.get("base_url"):
                    continue
                key = (env.get(p["key_env"], "") or "").strip()
                if not key:
                    continue
                base = str(p["base_url"]).rstrip("/")
                try:
                    ids = [m["id"] for m in _list_models(base, key, transport)]
                except Exception as e:  # noqa: BLE001
                    kind = api_health.classify(str(e).replace("获取模型列表失败（", "模型接口返回 ").replace("）：", ": ", 1))
                    word, why, fix = api_health.KINDS[kind]
                    problems.append({"provider": p["name"], "kind": word, "why": why + fix, "raw": str(e)[:200]})
                    continue
                for m in api_health.candidates(base, ids):
                    jobs[api_health.key_of(base, m)] = (base, m, key)
            # 正在用的云端模型（日常、后台、备用……）也试一下：他想知道的就是这些为什么老失败
            used = [(s.base_url, s.model, s.api_key)] + [
                (r.get("base_url", ""), r.get("model", ""), r.get("api_key", ""))
                for r in (s.routes or {}).values() if isinstance(r, dict) and r.get("enabled")]
            for base, m, key in used:
                if base and m and not is_local_url(base):
                    jobs.setdefault(api_health.key_of(base, m), (base.rstrip("/"), m, key))
            probe_msgs = [{"role": "system", "content": "这是一次连通测试。"},
                          {"role": "user", "content": "只回一个字：好"}]
            probe_tools = [{"type": "function", "function": {
                "name": "remember", "description": "记下一件事",
                "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}}}]

            def probe(job: tuple[str, str, str]) -> None:
                base, m, key = job
                ps = dataclasses.replace(s, base_url=base, model=m, api_key=key, timeout=45)
                client = OpenAICompatibleClient(ps, transport=transport, retry_waits=())
                with contextlib.suppress(Exception):
                    client.chat(probe_msgs, probe_tools)        # 成没成 client 自己记（api_health）
            with ThreadPoolExecutor(max_workers=6) as pool:
                list(pool.map(probe, list(jobs.values())[:24]))
            h.check = {"at": time.time(), "tried": min(len(jobs), 24), "problems": problems}
            h._save()
        finally:
            st.free_checking = False
        return _health_info()

    @app.get("/api/free_pool")
    def free_pool_info():
        return st.pool_info()

    @app.post("/api/free_pool")
    def free_pool_set(body: FreePoolIn):
        """免费模型池：开 / 关；refresh=True 马上重新拉一遍列表、试新的（在后台做，网页隔一会儿来看）。"""
        if body.enabled is not None:
            local = cfg.read_local_settings(st.local_path)
            local["free_pool"] = {**(local.get("free_pool") if isinstance(local.get("free_pool"), dict) else {}),
                                  "enabled": bool(body.enabled)}
            cfg.write_local_settings(local, st.local_path)
            st.apply_settings()
        if body.refresh:
            st.pool_once(force=True)
        return st.pool_info()

    def _probe_key(body: ProbeIn) -> str:
        if body.api_key.strip():
            return body.api_key.strip()
        if body.provider == NEW_CUSTOM:   # 还没保存的新接口：没有已保存的 Key，不能借用别的接口的
            return ""
        return st.env_values().get(_key_env_for(body.provider, st.customs()), "")

    @app.post("/api/models")
    def list_models(body: ProbeIn):
        base_url = _check_base_url(body.base_url)
        try:
            key = _probe_key(body)
            favs = {(f["provider"], f["model"]) for f in _favorites()}
            return {"ok": True, "models": _annotate(body.provider, base_url, key, _list_models(base_url, key, transport),
                                                    favs, time.time())}
        except Exception as e:  # noqa: BLE001 — 错误原样告诉用户
            return {"ok": False, "error": _friendly_error(e), "models": []}

    model_cache: dict[tuple, tuple[float, list]] = {}

    @app.get("/api/models/current")
    def current_models(refresh: bool = False):
        """当前服务的全部模型（用已保存的 Key），缓存 10 分钟。"""
        s = st.settings
        cache_key = (s.base_url, s.api_key_env, bool(s.api_key))
        hit = model_cache.get(cache_key)
        if hit and not refresh and time.time() - hit[0] < 600:
            return {"ok": True, "models": hit[1]}
        try:
            models = _list_models(s.base_url, s.api_key, transport)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": _friendly_error(e), "models": []}
        model_cache[cache_key] = (time.time(), models)
        return {"ok": True, "models": models}

    # ----- 模型库（12-06 他：每个接口几十上百个模型，哪些免费、哪些能用完全找不到，总不能每次都翻）
    # 所有填过 Key 的服务的模型放在一起，每个标上：免费 / 免费档 / 收费（各家规则 + 列表里给的价格 + 名字里的 free），
    # 能不能用（平时用的记录 + 体检：每个问一句很短的、带一个工具），收藏的排最前。
    lib_cache: dict[tuple, tuple[float, list]] = {}
    st.model_check = {"running": False, "done": 0, "total": 0, "at": 0.0}

    def _favorites(local: dict | None = None) -> list[dict]:
        local = cfg.read_local_settings(st.local_path) if local is None else local
        return [f for f in (local.get("model_favorites") or []) if isinstance(f, dict) and f.get("provider") and f.get("model")]

    def _model_status(base: str, model: str, key: str, now: float) -> dict:
        """这个模型现在能不能用：ok 能用 / warn 能聊但不会用工具 / bad 用不了 / wait 暂时用不了 / "" 没试过。"""
        h = st.health
        rec = h.data.get(api_health.key_of(base, model)) if h is not None else None
        if not rec or not rec.get("log"):
            return {"status": "", "status_text": "没试过"}
        fp = api_health.fingerprint(key)
        if fp and rec.get("fp") and fp != rec["fp"]:
            return {"status": "", "status_text": "换了 Key，还没试过"}
        last = rec["log"][-1]
        ago = now - float(last.get("t") or 0)
        oks = [r for r in rec["log"][-10:] if r.get("ok") and r.get("ms")]
        avg = round(sum(r["ms"] for r in oks) / len(oks) / 1000, 1) if oks else None
        skip = h.skip_reason(base, model, api_key=key, now=now)
        if rec.get("sticky"):
            word = api_health.KINDS.get(rec["sticky"], api_health.KINDS["other"])[0]
            return {"status": "bad", "status_text": f"用不了：{word}", "why": api_health.KINDS.get(rec["sticky"], api_health.KINDS["other"])[2]}
        if last.get("ok"):
            return {"status": "ok", "status_text": "能用" + (f" · {avg} 秒" if avg else ""), "avg_s": avg, "ago": int(ago),
                    "tools": rec.get("tools")}
        kind = last.get("kind", "other")
        if kind == "no_tools":
            return {"status": "warn", "status_text": "能聊天，不会用工具", "why": api_health.KINDS["no_tools"][2]}
        word, why, fix = api_health.KINDS.get(kind, api_health.KINDS["other"])
        if skip:
            return {"status": "wait", "status_text": skip, "why": why + fix}
        return {"status": "bad", "status_text": f"上次失败：{word}", "why": why + fix, "ago": int(ago)}

    def _annotate(pid: str, base: str, key: str, models: list[dict], favs: set, now: float) -> list[dict]:
        out = []
        for m in models:
            note = api_health.free_note(base, m["id"])
            free = api_health.free_of(base, m)
            out.append({**m, "provider": pid, "free": free, "free_note": note["note"] if note["free"] == free else "",
                        "fav": (pid, m["id"]) in favs, **_model_status(base, m["id"], key, now)})
        return out

    def _library_sources() -> list[tuple[dict, str, str]]:
        """要列模型的服务：填过 Key 的云端服务、自己加的接口，加上正在用的那个（本机的也算）。→ (服务, 地址, Key)"""
        s = st.settings
        env = st.env_values()
        current = s.provider or guess_provider(s.base_url, st.customs())
        out = []
        for p_ in all_providers(st.customs()):
            base = str(p_.get("base_url") or "").rstrip("/")
            if p_["id"] == current:
                out.append((p_, s.base_url.rstrip("/"), s.api_key))
                continue
            if not base or p_["id"] == NEW_CUSTOM or p_.get("group") == "local":
                continue
            key = (env.get(p_.get("key_env") or "", "") or "").strip()
            if key or p_.get("user") or p_.get("gateway"):
                out.append((p_, base, key))
        return out

    def _library(refresh: bool = False) -> dict:
        now = time.time()
        favs_list = _favorites()
        favs = {(f["provider"], f["model"]) for f in favs_list}
        sources = _library_sources()

        def fetch(src):
            p_, base, key = src
            ck = (base, api_health.fingerprint(key))
            hit = lib_cache.get(ck)
            if hit and not refresh and now - hit[0] < 600:
                return p_, base, key, hit[1], ""
            try:
                models = _list_models(base, key, transport, timeout=15)
            except Exception as e:  # noqa: BLE001
                return p_, base, key, (hit[1] if hit else []), _friendly_error(e)
            lib_cache[ck] = (now, models)
            return p_, base, key, models, ""
        with ThreadPoolExecutor(max_workers=6) as pool:
            got = list(pool.map(fetch, sources))
        providers, models = [], []
        current = st.settings.provider or guess_provider(st.settings.base_url, st.customs())
        for p_, base, key, ms, err in got:
            if err and not ms and p_.get("gateway") and p_["id"] != current:
                continue                    # magpie 没开（或没装）：不摆一个“列表拿不到”出来
            chat = [m for m in ms if m.get("kind") == "chat"]
            providers.append({"id": p_["id"], "name": p_["name"].replace("（本机）", ""), "base_url": base,
                              "count": len(chat), "error": err})
            models += _annotate(p_["id"], base, key, chat, favs, now)
        # 收藏了、但这家这次没列出来的（下架了 / 连不上）：也摆着，标出来
        listed = {(m["provider"], m["id"]) for m in models}
        names = {pp["id"]: pp for pp in providers}
        for f in favs_list:
            if (f["provider"], f["model"]) not in listed and f["provider"] in names:
                models.append({"id": f["model"], "kind": "chat", "tools": None, "provider": f["provider"], "free": "",
                               "fav": True, "status": "bad", "status_text": "这家的列表里没有它了（下架了或连不上）"})
        s = st.settings
        return {"providers": providers, "models": models,
                "current": {"provider": s.provider or guess_provider(s.base_url, st.customs()), "model": s.model},
                "check": dict(st.model_check), "pool": st.pool_info()}

    @app.get("/api/models/all")
    def models_library(refresh: bool = False):
        return _library(refresh)

    @app.post("/api/models/favorite")
    def models_favorite(body: FavoriteIn):
        local = cfg.read_local_settings(st.local_path)
        favs = [f for f in _favorites(local) if not (f["provider"] == body.provider and f["model"] == body.model)]
        if body.on:
            favs.append({"provider": body.provider, "model": body.model})
        local["model_favorites"] = favs[-200:]
        cfg.write_local_settings(local, st.local_path)
        return {"ok": True, "favorites": favs}

    @app.post("/api/models/check")
    def models_check(body: ModelCheckIn):
        """体检：给的这些模型各问一句很短的话（带一个工具，看会不会用工具），结果记进平时的记录。
        一次最多 40 个、同时 6 个；每个只用一次次数。在后台做，网页隔一会儿来看进度。"""
        if st.model_check.get("running"):
            raise HTTPException(409, "正在体检，等这一轮试完")
        srcs = {p_["id"]: (base, key) for p_, base, key in _library_sources()}
        jobs = []
        for it in body.items:
            if it.provider in srcs and (it.provider, it.model) not in {(j[0], j[2]) for j in jobs}:
                base, key = srcs[it.provider]
                jobs.append((it.provider, base, it.model, key))
        jobs = jobs[:40]
        if not jobs:
            raise HTTPException(400, "没有可以试的模型（这家的 Key 没填，或者不在列表里）")
        st.model_check = {"running": True, "done": 0, "total": len(jobs), "at": time.time()}
        msgs = [{"role": "system", "content": "这是一次连通测试。"}, {"role": "user", "content": "只回一个字：好"}]
        tools = [{"type": "function", "function": {
            "name": "remember", "description": "记下一件事",
            "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}}}]

        def probe(job) -> None:
            _pid, base, m, key = job
            ps = dataclasses.replace(st.settings, base_url=base, model=m, api_key=key, timeout=40)
            client = OpenAICompatibleClient(ps, transport=transport, retry_waits=())
            t0, err = time.time(), ""
            try:
                client.chat(msgs, tools)                    # 云端的成没成 client 自己记（api_health）
            except Exception as e:  # noqa: BLE001
                err = str(e) or type(e).__name__
            if client.local and st.health is not None:      # 本机的平时不记，体检的结果要记下来才看得到
                st.health.record(base, m, not err, err, (time.time() - t0) * 1000, 0, True, api_key=key, probe=True)
            st.model_check["done"] += 1

        def run() -> None:
            try:
                with ThreadPoolExecutor(max_workers=6) as pool:
                    list(pool.map(probe, jobs))
            finally:
                st.model_check = {**st.model_check, "running": False, "at": time.time()}
        if body.wait:
            run()
        else:
            threading.Thread(target=run, daemon=True, name="model-check").start()
        return {"ok": True, "total": len(jobs), "check": dict(st.model_check)}

    @app.post("/api/switch")
    def switch_model(body: SwitchIn):
        """对话页里快速换模型：只改模型（以及从“最近使用”里选时的服务和地址），其他设置不变。"""
        local = cfg.read_local_settings(st.local_path)
        current = st.settings
        customs = st.customs()
        provider = body.provider or current.provider or guess_provider(current.base_url, customs)
        base_url = _check_base_url(body.base_url) if body.base_url else current.base_url
        if body.provider and not body.base_url and body.provider != current.provider:
            # 从模型库里换到另一家：地址用那家的
            p_ = get_provider(body.provider, customs)
            if p_ is None or not p_.get("base_url"):
                raise HTTPException(400, "不认识这个服务，去设置页选一下")
            base_url = str(p_["base_url"]).rstrip("/")
        key_env = _key_env_for(provider, customs) if body.provider else current.api_key_env
        local["provider"] = provider
        local["model"] = {**(local.get("model") or {}), "base_url": base_url, "model": body.model.strip(),
                          "api_key_env": key_env, "temperature": current.temperature}
        _remember_recent(local, provider, base_url, body.model.strip())
        cfg.write_local_settings(local, st.local_path)
        applied = st.apply_settings()
        return {"ok": True, "state": get_state(), "applied": applied}

    @app.delete("/api/providers/{provider_id}")
    def delete_provider(provider_id: str):
        """删除一个自定义接口（预设不能删）。它的 Key 也从 .env 里清掉。"""
        local = cfg.read_local_settings(st.local_path)
        customs = clean_customs(local.get("custom_providers"))
        entry = next((c for c in customs if c["id"] == provider_id), None)
        if entry is None:
            raise HTTPException(404, "没有这个自定义接口")
        if st.settings.provider == provider_id:
            raise HTTPException(409, "远黛正在用这个接口，先换到别的服务或模型再删除")
        local["custom_providers"] = [{k: c[k] for k in ("id", "name", "base_url", "key_env")}
                                     for c in customs if c["id"] != provider_id]
        local["recent"] = [r for r in (local.get("recent") or []) if isinstance(r, dict) and r.get("provider") != provider_id]
        cfg.write_local_settings(local, st.local_path)
        if entry["key_env"].startswith("YUANDAI_KEY_") and entry["key_env"] in cfg.read_env_file(st.env_path):
            cfg.write_env_value(st.env_path, entry["key_env"], "")
        return {"ok": True, "state": get_state()}

    # ----- 本机大脑（local_brain.py）：远黛自己运行 llama.cpp；引擎、模型、参数、MTP、看图都是她自己弄
    def _brain_info() -> dict:
        info = st.brain.info()
        s_ = st.settings
        uses = ["日常"] if s_.base_url.rstrip("/") == st.brain.url else []
        routes = s_.routes or {}
        uses += [routing.ROLES[r] for r in routing.ROLES
                 if (routes.get(r) or {}).get("enabled") and str((routes.get(r) or {}).get("base_url", "")).rstrip("/")
                 == st.brain.url]
        info["used_by"] = uses
        info["thinking"] = s_.thinking
        info["patience"] = st.patience.info() if st.patience is not None else None
        return info

    def _use_brain(local: dict) -> None:
        """改用本机大脑（她用不了时由“用完了自动换免费模型”接上）。不再另设复杂任务 / 后台的模型：那些没有界面。"""
        p = get_provider("yuandai")
        local["provider"] = "yuandai"
        local["model"] = {**(local.get("model") or {}), "base_url": st.brain.url, "model": lb.ALIAS,
                          "api_key_env": p["key_env"]}
        _remember_recent(local, "yuandai", st.brain.url, lb.ALIAS)

    @app.get("/api/brain")
    def brain_get():
        return _brain_info()

    @app.post("/api/brain")
    def brain_save(body: BrainIn):
        """打开 / 关掉本机大脑（打开时日常、复杂任务、后台自动改用它）；高级里自己指定的模型、引擎等。"""
        local = cfg.read_local_settings(st.local_path)
        old = lb.BrainConf.load(local.get("brain"))
        raw = {**old.dump(), **{k: v for k, v in body.model_dump().items() if v is not None and k != "thinking"}}
        conf = lb.BrainConf.load(raw)
        if conf.gguf and not Path(conf.gguf).expanduser().is_file():
            raise HTTPException(400, f"找不到这个模型文件：{conf.gguf}")
        if conf.engine and lb.find_server(Path(conf.engine)) is None:
            raise HTTPException(400, f"这里没找到 llama-server：{conf.engine}")
        local["brain"] = conf.dump()
        if body.thinking is not None:
            if body.thinking not in ("auto", "on", "off", "server"):
                raise HTTPException(400, f"不认识的思考设置：{body.thinking}")
            local["thinking"] = body.thinking
        if conf.enabled and not old.enabled:
            _use_brain(local)
        cfg.write_local_settings(local, st.local_path)
        st.apply_settings()
        changed = {k for k, v in conf.dump().items() if old.dump().get(k) != v and k != "enabled"}
        if changed == {"exclude"}:
            # 只是改了排除哪些：她正在用的被排除了才重开（换一个），不然不打断
            using = str(st.brain.model.get("path") or "").lower()
            if not using or using not in {str(Path(x)).lower() for x in conf.exclude}:
                changed = set()
        if not conf.enabled:
            st.brain.stop()
        elif changed or not old.enabled:
            threading.Thread(target=st.brain.restart, daemon=True, name="brain-restart").start()
        return _brain_info()

    # ----- 上网（net.py）：自己找代理（Clash 等），国内直连、国外走代理，下载挑快的地址
    @app.get("/api/network")
    def network_get():
        return NET.status()

    @app.post("/api/network")
    def network_save(body: NetworkIn):
        mode = body.mode if body.mode in ("auto", "off", "manual") else "auto"
        proxy = body.proxy.strip()
        if mode == "manual":
            if not proxy:
                raise HTTPException(400, "请填代理地址，例如 127.0.0.1:7890（Clash 设置里的“端口”）")
            if proxy.lower().startswith("socks"):
                raise HTTPException(400, "请填 http 代理（Clash / v2rayN 的混合端口就是，例如 127.0.0.1:7890），socks 的用不了")
            if not re.fullmatch(r"(https?://)?[\w.\-]+(:\d{1,5})?/?", proxy):
                raise HTTPException(400, "代理地址的样子不对，例如 127.0.0.1:7890")
        local = cfg.read_local_settings(st.local_path)
        local["network"] = {"mode": mode, "proxy": proxy}
        cfg.write_local_settings(local, st.local_path)
        NET.configure(mode, proxy)          # 上网的设置马上生效；别的跟着设置一起换（她在回答就等她说完）
        st.apply_settings()
        NET.detect(force=True)
        return NET.status()

    @app.post("/api/network/check")
    def network_check():
        """几个常用网站直连 / 走代理各要多久（设置页的“测一下”）。"""
        return {**NET.status(), "sites": NET.check()}

    @app.post("/api/brain/restart")
    def brain_restart():
        if not st.settings.brain.enabled:
            raise HTTPException(400, "本机大脑还没打开")
        threading.Thread(target=st.brain.restart, daemon=True, name="brain-restart").start()
        return _brain_info()

    @app.post("/api/brain/retune")
    def brain_retune():
        """重新试一遍哪种设置最快（他不在的时候试）。"""
        st.brain._state.get("tune", {}).pop(st.brain.tune_key(), None)
        st.brain._save_state()
        return _brain_info()

    @app.post("/api/brain/engine")
    def brain_engine():
        """现在就去下载 / 更新引擎（平时她自己会下、每周自己查新版）。"""
        st.brain.download_engine()
        return _brain_info()

    @app.post("/api/brain/model")
    def brain_model():
        """下载推荐的模型（电脑上一个都没有时；大文件，要他点）。"""
        if st.brain.engine_path() is None:
            raise HTTPException(400, "引擎还没下好，等一下再点")
        st.brain.download_model()
        return _brain_info()

    @app.post("/api/brain/scan")
    def brain_scan():
        """找电脑上已经下好的 GGUF 模型文件（高级里自己指定时用）。"""
        found = lb.scan_ggufs(lb.default_roots([st.brain.root / "models"]))
        return {"found": found}

    @app.post("/api/local/scan")
    def scan_local():
        """看看本机正在运行哪些模型程序（Ollama、LM Studio、Lemonade……），以及各有几个模型。"""
        locals_ = [p for p in PROVIDERS if p["group"] == "local" or p.get("gateway")]

        def probe(p: dict) -> dict:
            try:
                models = _list_models(p["base_url"], "", transport, timeout=1.5)
                return {"id": p["id"], "name": p["name"], "base_url": p["base_url"], "running": True,
                        "models": len([m for m in models if m["kind"] == "chat"])}
            except Exception:  # noqa: BLE001 — 没开就是没开
                return {"id": p["id"], "name": p["name"], "base_url": p["base_url"], "running": False, "models": 0}

        with ThreadPoolExecutor(max_workers=len(locals_)) as ex:
            found = list(ex.map(probe, locals_))
        return {"found": [f for f in found if f["running"]], "checked": len(found)}

    @app.post("/api/test")
    def test_connection(body: ProbeIn):
        """用一次很小的对话（带一个工具定义）确认：地址、Key、模型都对，并且接受工具调用参数。"""
        base_url = _check_base_url(body.base_url)
        if not body.model.strip():
            return {"ok": False, "error": "请先选择或填写模型名"}
        test_settings = cfg.Settings(base_url=base_url, model=body.model.strip(), api_key=_probe_key(body), timeout=60)
        client = OpenAICompatibleClient(test_settings, transport=transport, retry_waits=(2,))
        tool = {"type": "function", "function": {
            "name": "ping", "description": "连通性测试，不需要调用",
            "parameters": {"type": "object", "properties": {}}}}
        t0 = time.time()
        try:
            resp = client.chat([{"role": "user", "content": "这是连接测试。请只回复：你好"}], [tool])
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": _friendly_error(e)}
        return {"ok": True, "reply": (resp.get("content") or "（模型发起了工具调用，说明支持工具）")[:200],
                "ms": int((time.time() - t0) * 1000)}

    # ---------- 对话 ----------

    @app.get("/api/history")
    def history():
        msgs = [{k: v for k, v in m.items() if k != "context"} for m in st.agent.history]   # 当时附的背景只给她看
        return {"messages": msgs, "chat_id": st.chat_id, "share_last": st.sharer.last_id if st.sharer else 0}

    @app.get("/api/feed")
    def feed(after: int = 0, visible: bool = True, tab: str = ""):
        """对话页每十几秒来问一次：她有没有主动说新的话；顺便报到“页面开着、在不在前台”。"""
        if tab:
            st.touch_presence("chat:" + tab[:40], visible)
        items = []
        if st.sharer is not None:
            items = [{"id": r["id"], "t": r["t"], "text": r["text"],
                      "reminder": any(str(a.get("tell") or a.get("text") or "").startswith("到点说：")
                                     for a in r.get("about") or [])}
                     for r in st.sharer.said() if r["id"] > after]
        return {"items": items, "last": st.sharer.last_id if st.sharer else 0}

    client_logs = {"n": 0}

    @app.post("/api/client-log")
    def client_log(body: ClientLogIn):
        """页面出错 / 加载完成：写进远黛的日志（桌面版是 data/logs/desktop.log）。一次运行最多记 200 条。"""
        client_logs["n"] += 1
        if client_logs["n"] <= 200:
            print(f"[页面 {time.strftime('%H:%M:%S')}] {body.kind}: {body.text}", flush=True)
            if body.kind == "window":                 # 窗口的问题（最大化后鼠标看不见）：也发到云端，开发者不用他翻日志
                diag.event("ui.window", text=body.text[:1000])
        return {"ok": True}

    @app.post("/api/reset")
    def reset():
        if st.busy and not st.wait_idle():
            raise HTTPException(409, "远黛正在回答，先停止再开新对话")
        st.new_chat()
        return {"ok": True, "chat_id": st.chat_id}

    # ---------- 以前的对话（左边栏的列表） ----------

    @app.get("/api/chats")
    def chats_list(limit: int = 60):
        return {"chats": st.chats.list(max(1, min(limit, 300))) if st.chats else [], "current": st.chat_id}

    @app.post("/api/chats/{chat_id}/open")
    def chats_open(chat_id: str):
        if st.busy and not st.wait_idle():
            raise HTTPException(409, "远黛正在回答，先停止再换对话")
        if not st.open_chat(chat_id):
            raise HTTPException(404, "找不到这段对话")
        return {"ok": True, "chat_id": st.chat_id}

    @app.post("/api/chats/{chat_id}/delete")
    def chats_delete(chat_id: str):
        if not st.chats or not st.chats.valid(chat_id):
            raise HTTPException(404, "找不到这段对话")
        if chat_id == st.chat_id:
            if st.busy and not st.wait_idle():
                raise HTTPException(409, "远黛正在回答，先停止再删")
            st.chats.delete(chat_id)
            st.agent.reset()
            st.chat_id = ChatStore.new_id()
            st.chats.set_current(st.chat_id)
            st.save_session()
        else:
            st.chats.delete(chat_id)
        return {"ok": True, "current": st.chat_id}

    @app.post("/api/stop-step")
    def stop_step():
        """只停正在等的这一步（工具），不停整件事：她拿到“他把这一步停掉了”，自己换个办法接着做。"""
        if not st.busy:
            return {"ok": False}
        st.agent.skip_step()
        return {"ok": True}

    @app.post("/api/stop")
    def stop():
        st.turn_stopped()
        st.stop_event.set()
        return {"ok": True}

    def _stream_job(job, log_input: str | None):
        """在后台线程里跑一个 Agent 任务（新对话或继续任务），把每一步推给网页（SSE）。"""
        with st.lock:
            if st.busy:
                raise HTTPException(409, "远黛还在回答上一条")
            st.busy = True
            st.taking_added = log_input is not None     # 打字聊天：她做着的时候他可以补充（/api/chat/add）
            st.stop_event.clear()
        agent = st.agent
        q: queue.Queue = queue.Queue()
        hub = st.world_active()
        if log_input is not None:
            st.note_user()                   # 你说话了：她之前主动说的都算回过了
            st.heard(log_input)
        st.turn_begin()

        def on_step(step: StepRecord) -> None:
            st.turn_step(step.kind)
            q.put({"type": step.kind, **step.data})

        def run() -> None:
            t0 = time.time()
            answer, gesture = "", ""
            st.face.chat_started()               # UE5 里的脸：在想
            if hub is not None:
                with contextlib.suppress(Exception):
                    hub.on_chat_start()          # 屏幕小世界：她放下手上的事，走到屏幕前
            try:
                result = job(agent, on_step, st.stop_event.is_set)
                st.turn_end(result)
                answer = result.answer if result.ok else ""
                gesture = result.gesture if result.ok else ""
                if log_input is not None:
                    agent.log_turn(log_input, result.answer, result)
                    st.keeper.poke()
                    with contextlib.suppress(Exception):
                        st.describe_stickers()       # 新放进来的表情包：后台看一眼写上意思
                with st.lock:                        # 从这里起补充的话不收了（网页自己留着，答完一起发）
                    st.taking_added = False
                    unread = list(getattr(result, "unread", None) or []) + agent._left_unread()
                q.put({**_done_event(result, t0), "unread": unread})
            except Exception as e:  # noqa: BLE001
                q.put({"type": "done", "ok": False, "answer": "", "error": f"{type(e).__name__}: {e}"})
            finally:
                with st.lock:
                    st.taking_added = False
                st.turn_end(None)                # 出错了：这一轮不算数
                with contextlib.suppress(Exception):
                    st.face.chat_done(answer, gesture)
                if hub is not None:
                    with contextlib.suppress(Exception):
                        hub.on_chat_done(answer, gesture)
                st.save_session()
                st.busy = False
                q.put(None)
                st.turn_over()                   # 她回答时改的设置：现在换上

        threading.Thread(target=run, daemon=True).start()

        def stream():
            try:
                while True:
                    try:
                        item = q.get(timeout=15)
                    except queue.Empty:
                        yield ": keep-alive\n\n"
                        continue
                    if item is None:
                        break
                    yield "data: " + json.dumps(item, ensure_ascii=False) + "\n\n"
            finally:
                st.stop_event.set()  # 浏览器断开时让 Agent 尽快停下

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no"})

    @app.post("/api/chat")
    def chat(body: ChatIn):
        from .vision import ANY_NAME
        media = st.settings.data_dir / "media"
        images = [n for n in body.images if ANY_NAME.match(n) and (media / n).is_file()]
        if len(images) != len(body.images):
            raise HTTPException(400, "有的图片找不到了，请重新选一次")
        from .documents import find_saved
        box = st.settings.data_dir / "files"
        files = [find_saved(r, box) for r in body.files]
        if any(f is None for f in files):
            raise HTTPException(400, "有的文件找不到了，请重新选一次")
        text = body.message.strip() or ("（发来一张图片）" if len(images) == 1 else f"（发来 {len(images)} 张图片）" if images else "") \
            or (f"（发来文件：{'、'.join(f.name for f in files)}）" if files else "")
        if not text:
            raise HTTPException(422, "说点什么，或者发张图片")
        return _stream_job(lambda agent, on_step, stop: agent.chat(text, on_step=on_step, should_stop=stop,
                                                                    images=images or None,
                                                                    files=[str(f) for f in files] or None), text)

    @app.post("/api/chat/add")
    def chat_add(body: ChatIn):
        """她还在回答 / 做事时他又说了一句：不打断她。她在做好几步的事，下一步之前就看到；
        只是在回一句话的，答完由网页接着发给她（done 里的 unread）。她已经快答完、不收了：409，网页自己留着答完再发。"""
        text = body.message.strip()
        if not text:
            raise HTTPException(422, "说点什么")
        with st.lock:
            if not (st.busy and getattr(st, "taking_added", False)):
                raise HTTPException(409, "她刚好答完，等一下接着发")
            st.agent.add_while_busy(text)
        st.note_user()
        return {"ok": True}

    @app.post("/api/files")
    def file_upload(body: FileIn):
        """他要发的文件（文档、表格、文本……）：先存到 data/files/日期/，返回相对路径；发送时跟着这句话一起（/api/chat 的 files）。"""
        from .documents import UPLOAD_MAX_BYTES, save_file, size_text
        from .vision import decode_upload
        data = decode_upload(body.data)
        if data is None:
            raise HTTPException(400, "文件读不出来")
        if len(data) > UPLOAD_MAX_BYTES:
            raise HTTPException(413, f"文件太大了（最大 {UPLOAD_MAX_BYTES // 1024 // 1024} MB）")
        rel = save_file(data, body.name, st.settings.data_dir / "files")
        return {"path": rel, "name": rel.split("/", 1)[1], "size": len(data), "size_text": size_text(len(data))}

    @app.get("/api/files/{rel:path}")
    def file_download(rel: str):
        """他发过的文件（聊天里点文件名打开）。只给 data/files 里的。"""
        from .documents import find_saved
        path = find_saved(rel, st.settings.data_dir / "files")
        if path is None:
            raise HTTPException(404, "没有这个文件（可能被删掉了）")
        return FileResponse(path, filename=path.name)

    @app.post("/api/images")
    def image_upload(body: ImageIn):
        """他要发的图片：先存到 data/media，返回文件名；发送时跟着这句话一起（/api/chat 的 images）。"""
        from .vision import UPLOAD_MAX_BYTES, decode_upload, save_upload
        data = decode_upload(body.data)
        if not data:
            raise HTTPException(400, "图片读不出来")
        if len(data) > UPLOAD_MAX_BYTES:
            raise HTTPException(413, f"图片太大了（最大 {UPLOAD_MAX_BYTES // 1024 // 1024} MB）")
        name = save_upload(data, st.settings.data_dir / "media")
        if name is None:
            raise HTTPException(400, "这不是图片（能发 png、jpg、webp、gif）")
        return {"name": name}

    # ---------- 语音对话 ----------

    def _voice_settings() -> vc.VoiceSettings:
        return vc.VoiceSettings.from_local(cfg.read_local_settings(st.local_path))

    def _local_stt() -> dict:
        """本机语音识别的状态（local_stt.py），带上模型放在哪。"""
        from . import local_stt
        return {**local_stt.status(st.settings.data_dir), "dir": str(local_stt.model_dir(st.settings.data_dir))}

    def _prepare_local_stt() -> dict:
        from . import local_stt
        prep = getattr(st, "local_stt_prepare", None) or local_stt.prepare     # 测试换成假的（不真下 240 MB）
        return prep(st.settings.data_dir)

    def _prepare_local_tts() -> dict:
        """下载本机朗读的两个模型（约 5 GB）+ 用 VoxCPM2 做她的声音，在后台做，进度在 /api/voice 里。"""
        if st.tts is None:
            raise HTTPException(409, "本机朗读还没初始化")
        prep = getattr(st, "local_tts_prepare", None)        # 测试换成假的（不真下 5 GB）
        return prep(st.tts) if prep is not None else st.tts.prepare()

    def _local_tts_missing() -> bool:
        from . import local_tts as lt
        if st.tts is None or st.tts.job.get("running"):
            return False
        # 声音：有他做的声音或者“酥酥”就够了（12-03 预设不要了，不再补做“羞羞”“悄悄”）
        return not all(st.tts.downloaded(m) for m in lt.ORDER) or not st.tts.has_ref_any()

    def _voice_info() -> dict:
        info = vc.public_info(_voice_settings(), st.env_values(), _mask, _local_stt(), st.tts)
        info["active"] = bool(getattr(app.state, "voice_handler", None) and app.state.voice_handler._pcs_map)
        info["design"] = dict(design_job)
        from . import wake
        if (info["settings"].get("wake") and vc.installed()["installed"] and wake.available()
                and not wake.ready(st.settings.data_dir) and not wake.job().get("running") and not wake.job().get("error")):
            _prepare_wake()               # 以前就开着喊名字（老版本用识别认名字）：更新后自动把听名字的小模型下好
        info["wake_why"] = _wake_why()
        info["wake_preparing"] = bool(wake.job().get("running"))
        return info

    @app.get("/api/voice")
    def voice_info():
        return {**_voice_info(), "note_why": st.voice_note_why()}

    def _wake_why() -> str:
        """喊名字叫醒她现在为什么不能用（空 = 能用）。认名字只在这台电脑上（wake.py），一直开着的麦克风不往外传声音。"""
        from . import wake
        if not vc.installed()["installed"]:
            return "语音组件还没装好"
        if not wake.available():
            return "本机语音组件（sherpa-onnx）还没装好：在上面“语音识别”里点“准备本机识别”"
        if not wake.ready(st.settings.data_dir):
            j = wake.job()
            if j.get("running"):
                return j.get("progress") or "正在下载听名字用的小模型…"
            return (j.get("error") + "。" if j.get("error") else "") + f"听名字要先下一个小模型（约 {wake.SIZE_MB} MB），打开开关就开始下"
        return ""

    def _prepare_wake() -> dict:
        from . import wake
        prep = getattr(st, "wake_prepare", None) or wake.prepare        # 测试换成假的（不真下载）
        return prep(st.settings.data_dir)

    # ---------- 朗读放在服务器上（tts_remote.py）：甲骨文永久免费服务器之类，本机不开 VoxCPM2 ----------
    def _remote_tts():
        if st.tts is None:
            raise HTTPException(400, "语音组件还没装好")
        return st.tts

    @app.get("/api/voice/remote")
    def voice_remote():
        return _remote_tts().remote_public()

    @app.post("/api/voice/remote/script")
    def voice_remote_script(body: VoiceRemoteIn):
        """安装脚本（带着这台服务器专用的密码和证书）。第一次点生成；new=True 换一套（服务器上要再运行一次）。"""
        from . import tts_remote
        t = _remote_tts()
        d = t.remote()
        if body.new or not d.get("key"):
            try:
                d = {**d, **tts_remote.new_secret()}
            except ImportError:
                raise HTTPException(400, "语音组件还没装好（生成证书要用它带的 cryptography）") from None
            d.pop("rtf", None)
            d.pop("speed", None)
            tts_remote.save(t.root, d)
            t.remote_ok = False
        return {"script": tts_remote.setup_script(d), "remote": t.remote_public()}

    def _remote_speed(t) -> dict:
        from . import local_tts as lt
        from . import tts_remote
        s = _voice_settings()
        _model, v = lt.split_voice(s.tts_voice if s.tts == "local" else "")
        got = tts_remote.speed(t.remote(), ref=t.ref_path(v) if t.has_ref(v) else None, transport=t.transport)
        d = t.remote()
        if "rtf" in got:
            d["rtf"], d["speed"] = got["rtf"], got
        tts_remote.save(t.root, d)
        return got

    @app.post("/api/voice/remote/connect")
    def voice_remote_connect(body: VoiceRemoteIn):
        """填服务器地址：连得上就测一次速度（决定打电话能不能用它）。"""
        from . import tts_remote
        t = _remote_tts()
        host = tts_remote.clean_host(body.host)
        if not host:
            raise HTTPException(400, "地址不对：填服务器的公网 IP，例如 140.238.1.2")
        d = t.remote()
        if not d.get("key"):
            raise HTTPException(400, "先点“生成安装脚本”，在服务器上装好再填地址")
        if d.get("host") != host:
            d.pop("rtf", None)
            d.pop("speed", None)
        d["host"] = host
        tts_remote.save(t.root, d)
        got = {}
        if t.check_remote():
            got = _remote_speed(t)
        return {**t.remote_public(), "speed_error": got.get("error", "")}

    @app.post("/api/voice/remote/speed")
    def voice_remote_speed():
        t = _remote_tts()
        if not t.remote_on():
            raise HTTPException(400, "还没连朗读服务器")
        if not t.check_remote():
            return {**t.remote_public(), "speed_error": t.remote_error}
        got = _remote_speed(t)
        return {**t.remote_public(), "speed_error": got.get("error", "")}

    @app.post("/api/voice/remote/off")
    def voice_remote_off():
        """不用服务器了：回到本机朗读（密码和证书留着，以后再填地址就行）。"""
        from . import tts_remote
        t = _remote_tts()
        d = t.remote()
        d.pop("host", None)
        tts_remote.save(t.root, d)
        t.remote_ok, t.remote_error = False, ""
        return t.remote_public()

    wake_lock = threading.Lock()

    @app.post("/api/voice/wake")
    async def voice_wake(request: Request):
        """网页听到的一小段人声（16 kHz、16 位单声道 PCM，0.3～6 秒）：是不是在叫她（wake.spot，直接从声音认名字）。
        叫醒了：名字后面还有话、本机识别也准备好了，就把后面那段转成字（rest），当成通话里的第一句。声音和字都不写盘。"""
        from . import local_stt, wake
        pcm = await request.body()
        if not _voice_settings().wake or _wake_why():
            return {"wake": False, "off": True}
        if getattr(app.state, "voice_handler", None) and app.state.voice_handler._pcs_map:
            return {"wake": False}                     # 已经在通话了
        if not (wake.MIN_BYTES <= len(pcm) <= wake.MAX_BYTES):
            return {"wake": False}
        if not wake_lock.acquire(blocking=False):
            return {"wake": False, "busy": True}       # 上一段还没认完：这段不认了（只是叫名字，丢一段没关系）
        data_dir = st.settings.data_dir
        cold = not local_stt.loaded(data_dir)          # 识别模型还没在内存里（随时待命时不会）：名字后面的话要现加载
        factory = getattr(st, "wake_factory", None)    # 测试换成假的关键词模型

        def hear() -> dict | None:
            try:
                got = wake.spot(data_dir, pcm, factory=factory)
                if got is None:
                    return None
                rest = ""
                tail = wake.rest_pcm(pcm, got["end"])
                if tail and local_stt.available() and local_stt.ready(data_dir):
                    try:
                        from .voice_pipeline import clean_transcript
                        rest = clean_transcript(local_stt.transcribe_pcm(data_dir, tail))
                    except Exception:  # noqa: BLE001 — 后面的话没认出来：只叫醒她，他再说一遍
                        rest = ""
                return {"name": got["name"], "rest": rest}
            finally:
                wake_lock.release()
        try:
            got = await asyncio.to_thread(hear)
        except Exception:  # noqa: BLE001 — 认不出来就当没叫
            diag.report_exc("喊名字叫醒", echo=False)
            return {"wake": False}
        if not got:
            return {"wake": False}
        diag.report("喊名字叫醒", f"叫醒了：{got['name']}", f"识别模型{'现加载的' if cold else '已经在内存里'}；"
                    f"名字后面{'有' if got['rest'] else '没有'}话", kind="wake")   # 开发者从云端看叫醒次数（误叫多了调门槛）
        st.voice_used()
        return {"wake": True, **got}

    @app.post("/api/voice/note-test")
    def voice_note_test():
        """设置里“录一条语音条试试”：和聊天里发语音条走同一条路（她现在的声音），录不了说为什么。"""
        note = st.voice_note("嗯～我在呢，今天有没有想我呀？")
        if not note:
            return {"ok": False, "error": getattr(st, "voice_note_error", "") or "没录成"}
        return {"ok": True, **note}

    # ---------- 画画（painter.py）：设置里看看能不能画、试画一张 ----------
    @app.get("/api/paint")
    def paint_info():
        p = st.agent.painter
        return p.status() if p is not None else {"ready": False}

    @app.post("/api/paint/key")
    def paint_key(body: PaintKeyIn):
        from .painter import SERVICES
        if body.service not in SERVICES:
            raise HTTPException(400, f"不认识的画图服务：{body.service}")
        key = body.api_key.strip()
        if not key or any(c.isspace() for c in key):
            raise HTTPException(400, "Key 是空的或者带了空格")
        cfg.write_env_value(st.env_path, SERVICES[body.service]["key_env"], key)
        p = st.agent.painter
        if p is not None:
            p.paused.pop(body.service, None)
        return p.status() if p is not None else {"ready": False}

    @app.post("/api/paint/test")
    def paint_test(body: PaintIn):
        from .painter import PaintError
        p = st.agent.painter
        if p is None:
            raise HTTPException(400, "现在不能画图")
        try:
            got = p.draw(body.prompt.strip() or "一只趴在窗台上晒太阳的橘猫，午后阳光，柔和的水彩画风格", body.size)
        except PaintError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, **got}

    @app.post("/api/voice/settings")
    def voice_save(body: VoiceIn):
        s = vc.VoiceSettings(stt=body.stt, stt_base_url=body.stt_base_url.strip(), stt_model=body.stt_model.strip(),
                             tts=body.tts, tts_voice=body.tts_voice.strip(), tts_base_url=body.tts_base_url.strip(),
                             tts_model=body.tts_model.strip())
        old = _voice_settings()
        s.custom_voices, s.local_voices = old.custom_voices, old.local_voices
        s.turn_wait = body.turn_wait if body.turn_wait in vc.TURN_WAITS else old.turn_wait
        s.chat_voice = body.chat_voice if body.chat_voice in vc.CHAT_VOICES else old.chat_voice
        s.autoplay = old.autoplay if body.autoplay is None else bool(body.autoplay)
        # 改的是哪个听哪个：start 换了就按 start；start 没换、只有“喊名字”开关变了（老网页）就按开关
        s.start = body.start if body.start in vc.START_MODES else old.start
        if s.start == old.start and body.wake is not None and bool(body.wake) != old.wake:
            s.start = "wake" if body.wake else ("hotkey" if old.start == "wake" else old.start)
        s.wake = s.start == "wake"
        from .voice_ready import READY_IDS
        s.ready = body.ready if body.ready in READY_IDS else old.ready
        s.hangup_words = vc.clean_hangup_words(body.hangup_words) if body.hangup_words is not None else old.hangup_words
        s.tts_quality = body.tts_quality if body.tts_quality in vc.lt.QUALITIES else old.tts_quality
        if s.stt not in {p["id"] for p in vc.STT_PROVIDERS}:
            raise HTTPException(400, f"不认识的语音识别服务：{s.stt}")
        if s.tts not in {p["id"] for p in vc.TTS_PROVIDERS}:
            raise HTTPException(400, f"不认识的语音合成服务：{s.tts}")
        if s.stt == "custom":
            s.stt_base_url = _check_base_url(s.stt_base_url)
        if s.tts == "custom":
            s.tts_base_url = _check_base_url(s.tts_base_url)
        for key, pid, providers in ((body.stt_key, s.stt, vc.STT_PROVIDERS), (body.tts_key, s.tts, vc.TTS_PROVIDERS)):
            env_name = next(p["key_env"] for p in providers if p["id"] == pid)
            if key.strip() and env_name:
                cfg.write_env_value(st.env_path, env_name, key.strip())
        _save_voice_settings(s)
        if s.stt == "local" and vc.installed()["installed"]:
            _prepare_local_stt()          # 选了本机识别：模型还没下就开始在后台下（约 240 MB）
        if s.wake and vc.installed()["installed"]:
            _prepare_wake()               # 打开了喊名字：听名字的小模型还没下就开始下（约 5 MB）
        if s.tts == "local" and vc.installed()["installed"] and _local_tts_missing():
            _prepare_local_tts()          # 选了本机朗读：模型还没下就开始在后台下（约 5 GB）
        return {"ok": True, "voice": _voice_info()}

    @app.post("/api/voice/local-stt")
    def voice_local_stt():
        """准备本机语音识别：装 sherpa-onnx（没装的话）+ 下载 SenseVoice 模型，在后台做，进度在 /api/voice 里。"""
        _prepare_local_stt()
        return {"ok": True, "voice": _voice_info()}

    @app.post("/api/voice/local-tts")
    def voice_local_tts():
        """准备本机朗读：引擎太老就下新的、下载 VoxCPM2、做她的声音。在后台做，进度在 /api/voice 里。"""
        _need_voice_installed()
        _prepare_local_tts()
        return {"ok": True, "voice": _voice_info()}

    def _voice_resolved() -> dict:
        return vc.resolve(_voice_settings(), st.env_values(), _local_stt(), st.tts)

    def _need_voice_installed() -> None:
        inst = vc.installed()
        if not inst["installed"]:
            raise HTTPException(409, "语音组件还没装好（缺少：" + "、".join(inst["missing"]) + "）。"
                                     "请在“设置 → 语音对话”里点“安装语音组件”（约 80 MB）。")

    def _save_voice_settings(s: vc.VoiceSettings) -> None:
        local = cfg.read_local_settings(st.local_path)
        local["voice"] = s.to_local()
        cfg.write_local_settings(local, st.local_path)

    def _known_voice(s: vc.VoiceSettings, tts: str, voice: str) -> bool:
        return any(v["id"] == voice for v in vc.voices_for(s).get(tts, []))

    async def _ready_for_preview(voice: str) -> None:
        """试听本机朗读的声音：那个模型没开就先开（第一次加载要半分钟左右），开着用一会儿再关。"""
        from . import local_tts as lt
        if st.tts is None:
            raise HTTPException(409, "本机朗读还没初始化")
        model, v = lt.split_voice(voice or lt.DEFAULT_VOICE)
        if st.tts.job.get("running"):
            raise HTTPException(409, "正在准备本机朗读（" + (st.tts.job.get("progress") or "下载模型") + "），好了再试听")
        if not st.tts.downloaded(model) or not st.tts.has_ref(v):
            raise HTTPException(409, f"本机朗读还没准备好：先点“准备本机朗读”（下载约 {lt.total_gb()} GB，只要一次）")
        st.tts.borrow(model)
        if not await asyncio.to_thread(st.tts.start, model):
            if st.tts.remote_on():
                raise HTTPException(502, st.tts.remote_error or "连不上朗读服务器")
            raise HTTPException(502, "本机朗读没开起来：" + (st.tts.error or "不知道为什么"))

    def _own_line(s: vc.VoiceSettings) -> str:
        """他做的声音、自己写了参考录音念的话：试听就念这句（以前一律念 SAMPLE_LINE，他听不出自己写的那句有没有用上）。"""
        from . import local_tts as lt
        if s.tts != "local":
            return ""
        _m, v = lt.split_voice(s.tts_voice)
        if not lt.is_designed(v):
            return ""
        line = next((str(x.get("line") or "") for x in s.local_voices if x.get("id") == v), "")
        return line if line and line != lt.REF_TEXT else ""

    @app.get("/api/voice/design/ref/{vid}")
    def voice_design_ref(vid: str):
        """他做的声音的参考录音原样放出来：VoxCPM2 照他的描述、念他写的那句话录的就是这一段。"""
        from . import local_tts as lt
        if st.tts is None or not lt.is_designed(vid) or not st.tts.has_ref(vid):
            raise HTTPException(404, "这个声音的参考录音找不到了")
        return FileResponse(st.tts.ref_path(vid), media_type="audio/wav")

    @app.post("/api/voice/preview")
    async def voice_preview(body: VoicePreviewIn):
        _need_voice_installed()
        s = _voice_settings()
        if body.tts:                       # 挑声音：试听列表里的某一个，不改设置
            if body.tts not in {p["id"] for p in vc.TTS_PROVIDERS} or not _known_voice(s, body.tts, body.voice):
                raise HTTPException(400, "没有这个声音")
            s = dc_replace(s, tts=body.tts, tts_voice=body.voice)
        if s.tts == "local":
            await _ready_for_preview(s.tts_voice)
        r = vc.resolve(s, st.env_values(), tts_state=st.tts)
        probs = [p for p in vc.problems(r) if "语音合成" in p]
        if probs:
            raise HTTPException(400, probs[0])
        from .voice_pipeline import preview_tts
        text = body.text.strip()[:200] or _own_line(s) or vc.SAMPLE_LINE
        try:
            wav = await preview_tts(r["tts"], text, transport=voice_transport)
        except RuntimeError as e:
            raise HTTPException(502, str(e)) from e
        return Response(wav, media_type="audio/wav")

    @app.post("/api/voice/use")
    def voice_use(body: VoiceUseIn):
        """挑声音：用这个（换成这家、这个声音，别的设置不动）。"""
        s = _voice_settings()
        if body.tts not in {p["id"] for p in vc.TTS_PROVIDERS} or not _known_voice(s, body.tts, body.voice):
            raise HTTPException(400, "没有这个声音")
        s.tts, s.tts_voice = body.tts, body.voice
        _save_voice_settings(s)
        if s.tts == "local" and vc.installed()["installed"] and _local_tts_missing():
            _prepare_local_tts()
        return {"ok": True, "voice": _voice_info()}

    @app.post("/api/voice/clone")
    async def voice_clone(body: VoiceCloneIn):
        """用他找的一段声音做她的声音（硅基流动），做好就加进“挑声音”的列表（先不换，他试听了再决定）。"""
        from . import voice_clone as vcl
        s = _voice_settings()
        key = st.env_values().get(vc.tts_provider(vc.CLONE_PROVIDER)["key_env"], "").strip()
        try:
            made = await vcl.make_voice(body.audio, body.text, key, transport=voice_transport)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, vcl.explain(e)) from e
        name = " ".join(body.name.split())[:30] or f"我的声音 {len(s.custom_voices) + 1}"
        s.custom_voices = ([v for v in s.custom_voices if v["id"] != made["id"]] + [{"id": made["id"], "name": name}])[-vc.CLONE_MAX:]
        _save_voice_settings(s)
        return {"ok": True, "id": made["id"], "name": name, "secs": made["secs"], "cut": made["cut"], "text": made["text"],
                "voice": _voice_info()}

    @app.post("/api/voice/clone/delete")
    async def voice_clone_delete(body: VoiceUseIn):
        from . import voice_clone as vcl
        s = _voice_settings()
        if not any(v["id"] == body.voice for v in s.custom_voices):
            raise HTTPException(404, "没有这个声音")
        s.custom_voices = [v for v in s.custom_voices if v["id"] != body.voice]
        if s.tts_voice == body.voice:      # 正在用的被删了：换回硅基流动默认的声音
            s.tts_voice = ""
        _save_voice_settings(s)
        key = st.env_values().get(vc.tts_provider(vc.CLONE_PROVIDER)["key_env"], "").strip()
        if key:
            await vcl.delete(body.voice, key, transport=voice_transport)
        return {"ok": True, "voice": _voice_info()}

    design_job: dict = {"running": False, "error": "", "done": "", "progress": "", "made": 0, "note": ""}

    @app.post("/api/voice/design")
    def voice_design(body: VoiceDesignIn):
        """按他写的描述在本机做一个声音（#105，免费）：后台用 VoxCPM2 念一段参考录音，大概半分钟到一两分钟；
        做好了出现在“她的声音”列表最上面，点 ▶ 试听。进度在 /api/voice 的 design 里。"""
        import secrets
        from . import local_tts as lt
        _need_voice_installed()
        if st.tts is None:
            raise HTTPException(409, "本机朗读还没初始化")
        desc = lt.clean_desc(body.desc)
        if len(desc) < 2:
            raise HTTPException(400, "先写一下想要什么样的声音，比如：" + lt.DESIGN_EXAMPLE)
        if not st.tts.downloaded("voxcpm2"):
            raise HTTPException(409, f"做声音要用本机朗读的 VoxCPM2：先点“准备本机朗读”（下载约 {lt.total_gb()} GB，只要一次）")
        if st.tts.job.get("running"):
            raise HTTPException(409, "正在准备本机朗读（" + (st.tts.job.get("progress") or "下载模型") + "），好了再做")
        room = vc.LOCAL_VOICES_MAX - len(_voice_settings().local_voices)
        if room <= 0:
            raise HTTPException(409, f"已经做了 {vc.LOCAL_VOICES_MAX} 个声音了，先删掉几个不喜欢的")
        count = max(1, min(body.count or lt.DESIGN_COUNT, 5, room))
        with st.lock:
            if design_job["running"]:
                raise HTTPException(409, "上一批声音还在做，等它做好")
            design_job.update(running=True, error="", done="", progress="", made=0, note="")
        todo = [(secrets.randbelow(100000) + 1, "my-" + secrets.token_hex(3)) for _ in range(count)]
        name = (body.name or "").strip()[:16] or desc[:10]
        line = lt.clean_line(body.line)
        if (body.line or "").strip() and line == lt.REF_TEXT:
            design_job["note"] = f"你写的念的话太短（至少 {lt.LINE_MIN} 个字，括号里的不算），这次用的是默认那句"
        style = (lt.clean_desc(body.style) or desc) if body.use_style else ""

        def progress(i: int, n: int) -> None:
            design_job["progress"] = f"正在做第 {i} 个（共 {n} 个）" if n > 1 else "正在做"

        def work():
            try:
                made = st.tts.design_many(desc, todo, line=line, style=style, progress=progress)
                seeds = dict((v, sd) for sd, v in todo)
                with st.lock:
                    s = _voice_settings()
                    s.local_voices = (s.local_voices + [
                        {"id": v, "name": f"{name} {i + 1}" if count > 1 else name, "desc": desc, "seed": seeds[v],
                         "line": line, "style": style} for i, v in enumerate(made)])[-vc.LOCAL_VOICES_MAX:]
                    _save_voice_settings(s)
                design_job.update(done=f"{lt.ORDER[0]}:{made[0]}", made=len(made))
                if len(made) < count:
                    design_job["error"] = f"做了 {count} 个，成了 {len(made)} 个"
            except Exception as e:  # noqa: BLE001
                for _sd, v in todo:
                    st.tts.forget(v)
                design_job["error"] = f"没做成：{e}"
            finally:
                design_job["running"] = False

        threading.Thread(target=work, daemon=True, name="voice-design").start()
        return {"ok": True, "voice": _voice_info()}

    @app.post("/api/voice/design/delete")
    def voice_design_delete(body: VoiceUseIn):
        from . import local_tts as lt
        # "voxcpm2:my-…" 或 "my-…"：删掉这个声音和它的参考录音（Qwen3-TTS 去掉以后一个声音只有一行，不再分模型删）
        vid = body.voice.split(":", 1)[1] if ":" in body.voice else body.voice
        s = _voice_settings()
        if not any(v["id"] == vid for v in s.local_voices):
            raise HTTPException(404, "没有这个声音")
        s.local_voices = [v for v in s.local_voices if v["id"] != vid]
        if s.tts == "local" and lt.split_voice(s.tts_voice)[1] == vid:
            s.tts_voice = ""                # 正在用的被删了：换成他最新做的那个（VoiceSettings.from_local；一个都没了才用默认的）
        _save_voice_settings(s)
        if st.tts is not None:
            st.tts.forget(vid)
        return {"ok": True, "voice": _voice_info()}

    @app.post("/api/voice/rename")
    def voice_rename(body: VoiceRenameIn):
        """他做的声音改名字（2026-12-01 他说没有重命名不方便）：按描述做的、用录音做的都能改；自带的几个不能改。"""
        name = " ".join(body.name.split())[:30]
        if not name:
            raise HTTPException(400, "名字不能是空的")
        s = _voice_settings()
        vid = body.voice.split(":", 1)[1] if body.tts == "local" and ":" in body.voice else body.voice
        mine = s.local_voices if body.tts == "local" else s.custom_voices if body.tts == vc.CLONE_PROVIDER else []
        hit = next((v for v in mine if v["id"] == vid), None)
        if hit is None:
            raise HTTPException(404, "只有你自己做的声音能改名字")
        hit["name"] = name
        _save_voice_settings(s)
        return {"ok": True, "voice": _voice_info()}

    # 电话里交给她的那件事：所有电话共用（挂了以后她接着做；再打过来说话，就像电话里插话一样接着同一个任务）
    # owned = 正在做的这件是电话里交的；interjected = 被你说话打断，下一句接着这个任务（task）；away = 已经挂了电话
    voice_talk = {"owned": False, "interjected": False, "task": "", "away": False}
    app.state.voice_talk = voice_talk

    def _voice_carry_on(task_id: str) -> None:
        """挂电话时刚好被你一句话打断、那句话还没交给她：电话没了，她自己接着把那件事做完（不当成你让她停）。"""
        def work() -> None:
            with st.lock:
                if st.busy:
                    return
                st.busy = True
                st.stop_event.clear()
                voice_talk["owned"], voice_talk["away"] = True, True
            try:
                agent = st.agent
                result = agent.resume(task_id, on_step=lambda step: st.turn_step(step.kind), should_stop=st.stop_event.is_set)
                if result.answer:
                    agent.log_turn("（挂了电话，她接着做完电话里交代的事）", result.answer, result)
            except Exception as e:  # noqa: BLE001
                print(f"挂了电话后接着做没成：{type(e).__name__}: {e}", flush=True)
            finally:
                st.save_session()
                st.busy = False
                voice_talk["owned"] = False
                st.turn_over()
        threading.Thread(target=work, daemon=True, name="voice-carry-on").start()

    def _voice_brain():
        from .voice_pipeline import Brain, BrainBusy

        talk = voice_talk

        def run(text: str, emit) -> str:
            with st.lock:
                waiting_on_away = st.busy and talk["owned"] and talk["away"]
                if waiting_on_away:
                    # 挂了电话她还在做上一件事，你又打过来说话：和电话里插话一样——她先停下来听，接着同一个任务
                    talk["interjected"] = True
                    st.stop_event.set()
            if waiting_on_away:
                t_end = time.time() + 20
                while st.busy and time.time() < t_end:
                    time.sleep(0.1)
            with st.lock:
                if st.busy:
                    raise BrainBusy("我还在忙上一件事，等我做完再说吧。")
                st.busy = True
                talk["owned"], talk["away"] = True, False
                st.stop_event.clear()
                talk["interjected"] = False
            st.note_user()
            agent, t0 = st.agent, time.time()
            # 识别出来的字先按上下文听懂一遍（hearing.py）：改了就告诉网页（气泡换成听懂的，小字留原文）
            from . import hearing
            raw = text
            listen = getattr(st, "voice_listen", None) or hearing.listen     # 测试换成假的（不多吃一条脚本回复）
            got = listen(agent, raw, stopped=st.stop_event.is_set)
            if got["changed"]:
                text = got["text"]
                emit({"type": "user_understood", "text": text, "raw": raw, "secs": got["secs"]})
            st.heard(text)
            st.turn_begin()

            def on_step(step) -> None:
                st.turn_step(step.kind)
                emit({"type": step.kind, **step.data})
            try:
                task, talk["task"] = talk["task"], ""
                result = None
                if task:
                    try:
                        result = agent.resume(task, on_step=on_step, should_stop=st.stop_event.is_set,
                                              interjection=text)
                    except (KeyError, ValueError):   # 任务没了 / 不能继续：当成新的一句话
                        result = None
                if result is None:
                    result = agent.chat(text, on_step=on_step, should_stop=st.stop_event.is_set, voice=True,
                                        heard=raw if got["changed"] else "")
                st.turn_end(result, interjected=talk["interjected"])
                if talk["interjected"] and result.status == STOPPED:
                    # 被你的插话停下的：不算出错，下一句接着这个任务
                    talk["task"] = result.task_id
                    emit({"type": "done", "ok": True, "answer": "", "error": "", "interjected": True,
                          "task_id": result.task_id, "status": result.status, "resumable": False,
                          "seconds": round(time.time() - t0, 1)})
                    return ""
                agent.log_turn(text, result.answer, result)
                st.keeper.poke()
                emit(_done_event(result, t0))
                if result.ok:
                    return result.answer
                if st.stop_event.is_set():
                    return ""
                return "抱歉，这次没做成，原因显示在屏幕上了。"
            finally:
                st.turn_end(None)
                st.save_session()
                st.busy = False
                talk["owned"] = False
                st.turn_over()               # 她回答时改的设置：现在换上

        def stop() -> None:
            """电话挂了（按挂断、说口令、页面关了）：不停她手上的事——挂电话只是不想再用嘴说了（12-04 他说的）。
            她接着做，做完把回答写进聊天（log_turn），网页从聊天记录里接上。真要停，任务页 / 聊天里按“停止”。"""
            with st.lock:
                if talk["owned"]:
                    talk["away"] = True
                    return
                task, talk["task"] = talk["task"], ""
            if task:
                _voice_carry_on(task)

        def interject() -> None:
            if talk["owned"]:
                talk["interjected"] = True
                st.stop_event.set()

        def heard(spoken: str, part: str) -> None:
            if st.agent.mark_cut(spoken, part):
                st.save_session()

        return Brain(run=run, stop=stop, interject=interject, heard=heard)

    app.state.make_voice_brain = _voice_brain   # 测试用：不经过 WebRTC 直接检查语音和远黛之间的衔接

    def _call_ended(task: asyncio.Task) -> None:
        """通话出错结束（模型加载不了、组件坏了……）：以前这个错只留在本机，开发者看不到。记下来，连同组件版本。"""
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            import traceback
            tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
            diag.report("语音通话", f"{type(exc).__name__}: {exc}", tb + "\n" + vc.runtime_versions())

    @app.post("/api/voice/offer")
    async def voice_offer(body: VoiceOfferIn):
        _need_voice_installed()
        st.voice_used()
        r = vc.for_call(_voice_resolved(), _voice_settings(), st.env_values(), st.tts)   # 朗读服务器太慢：这次电话用 Edge
        if _voice_settings().stt == "local" and not r["stt"].get("ready"):
            _prepare_local_stt()          # 本机识别还没好：后台接着准备，这次先用云端顶着（有 Key 的话）
        if _voice_settings().tts == "local" and _local_tts_missing():
            _prepare_local_tts()          # 本机朗读还没下：后台接着准备，这次先用 Edge 朗读
        probs = vc.problems(r)
        if probs:
            raise HTTPException(400, probs[0])
        from .voice_pipeline import run_call, watch_connection  # 先导入它：它会先把 pipecat 的日志调成只显示警告

        from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequest, SmallWebRTCRequestHandler  # noqa: I001

        handler = getattr(app.state, "voice_handler", None)
        if handler is None:
            handler = app.state.voice_handler = SmallWebRTCRequestHandler()
        if not body.pc_id and handler._pcs_map:
            await handler.close()     # 同一时间只有一个通话：新开的替换旧的（比如刷新了网页）
        brain = _voice_brain()

        async def on_connection(connection):
            hub = st.world_active()

            def observer(ev: dict) -> None:
                st.face.voice_event(ev)          # UE5 里的脸：听、想、说
                if hub is not None:
                    hub.on_voice_event(ev)

            try:
                watch_connection(connection, lambda msg, detail: diag.report("语音通话", msg, detail))
            except Exception:  # noqa: BLE001 — 记录用的，出错不影响通话
                pass
            task = asyncio.create_task(run_call(connection, r, brain, http_transport=voice_transport,
                                                observer=observer, audio_observer=st.face.audio,
                                                first=body.first.strip()[:200], on_note=st.call_voice_note))
            app.state.voice_tasks = getattr(app.state, "voice_tasks", set())
            app.state.voice_tasks.add(task)
            task.add_done_callback(app.state.voice_tasks.discard)
            task.add_done_callback(_call_ended)

        answer = await handler.handle_web_request(
            SmallWebRTCRequest(sdp=body.sdp, type=body.type, pc_id=body.pc_id, restart_pc=body.restart_pc),
            on_connection)
        sdp = (answer or {}).get("sdp", "") if isinstance(answer, dict) else ""
        if sdp and not vc.sdp_candidates(sdp):
            # 远黛这边一个地址也没拿到：浏览器一对也试不了，以前要干等半分钟、什么原因都没有（2026-12-02 装好的版本）
            diag.report("语音通话", "远黛这边一个网络地址也没有，声音通道连不上",
                        vc.ice_summary(sdp, body.sdp) + "\n" + vc.runtime_versions())
            try:
                await handler.close()
            except Exception:  # noqa: BLE001
                pass
            raise HTTPException(503, "语音通道开不了：" + vc.no_address_reason())
        return answer

    @app.patch("/api/voice/offer")
    async def voice_ice(body: VoicePatchIn):
        from . import voice_pipeline  # noqa: F401  先调低 pipecat 的日志

        from pipecat.transports.smallwebrtc.request_handler import IceCandidate, SmallWebRTCPatchRequest  # noqa: I001

        handler = getattr(app.state, "voice_handler", None)
        if handler is None:
            raise HTTPException(404, "没有正在进行的语音通话")
        await handler.handle_patch_request(SmallWebRTCPatchRequest(pc_id=body.pc_id, candidates=[
            IceCandidate(candidate=c.candidate, sdp_mid=c.sdp_mid, sdp_mline_index=c.sdp_mline_index)
            for c in body.candidates]))
        return {"ok": True}

    @app.post("/api/voice/install")
    def voice_install():
        """“安装语音组件”：在这里直接装（不依赖启动器的版本），进度逐行推给网页（SSE）。"""
        from . import voice_install as vi

        q: queue.Queue = queue.Queue()

        def run() -> None:
            try:
                ok, message = vi.install(lambda line: q.put({"type": "log", "line": line}))
            except Exception as e:  # noqa: BLE001
                ok, message = False, f"安装出错：{type(e).__name__}: {e}"
            q.put({"type": "done", "ok": ok, "message": message})
            q.put(None)

        threading.Thread(target=run, daemon=True).start()

        def stream():
            while True:
                try:
                    item = q.get(timeout=15)
                except queue.Empty:
                    yield ": keep-alive\n\n"
                    continue
                if item is None:
                    break
                yield "data: " + json.dumps(item, ensure_ascii=False) + "\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    @app.post("/api/voice/timing")
    def voice_timing(body: CallTimingIn):
        """这次是怎么叫她接电话的、从叫到她出声每一段花了多久（网页量的）：记到云端（call.started）。
        开发者照着看：喊名字以后要等多久、等在哪一步（拿麦克风 / 连上 / 她开口），随时待命值不值。"""
        s = _voice_settings()
        ms = {str(k)[:20]: int(v) for k, v in list(body.ms.items())[:12]
              if isinstance(v, (int, float)) and 0 <= v < 600000}
        diag.event("call.started", start=body.how if body.how in CALL_HOWS else "other", setting=s.start,
                   ready=s.ready, first=bool(body.first), stt_loaded=_stt_loaded(), **{f"ms_{k}": v for k, v in ms.items()})
        return {"ok": True}

    def _stt_loaded() -> bool:
        from . import local_stt
        return local_stt.loaded(st.settings.data_dir)

    @app.post("/api/voice/hangup")
    async def voice_hangup(body: HangupIn | None = None):
        """挂电话 = 不想再用嘴说了，不是让她停手（12-04 他说挂了电话任务就变成“已停止”，不合理）。
        她手上的事接着做（_voice_brain 的 stop 不再停任务），做完回答写进聊天里。"""
        handler = getattr(app.state, "voice_handler", None)
        working = bool(st.busy and voice_talk.get("owned"))
        if handler is not None:
            await handler.close()
        by = (body.by if body is not None else "") or "page"
        diag.event("call.hung", by=by[:10], working=working)    # 开发者看：怎么挂的、挂的时候她在不在做事（接着做了）
        return {"ok": True, "working": working}

    # ---------- 任务：记录、继续 ----------

    @app.get("/api/tasks")
    def tasks_list(limit: int = 50):
        metas = st.tasks.list(limit=max(1, min(limit, 200)))
        return {"tasks": [summarize(m) for m in metas],
                "interrupted": [m["task_id"] for m in metas if m.get("status") == INTERRUPTED]}

    @app.get("/api/tasks/overview")
    def tasks_overview(offset: int = 0, limit: int = 20, work: bool = False):
        """任务页：正在做的、没做完可以继续的（最近 STALE_DAYS 天）全列出；做完的（以及放了很久没继续的）分页，
        新的在前。任务记录一条都不删，只是不再堆在一个列表里。
        work=1：做完的只要真动手做过事的（用过工具）；只是聊天回了一句的在对话里看（12-05 任务页 300 多件，大半是聊天）。"""
        from .tasks import group_tasks, is_work
        _unstick()
        g = group_tasks(st.tasks.list(limit=0))
        if work:
            g["done"] = [m for m in g["done"] if is_work(m)]
        offset, limit = max(0, offset), max(1, min(limit, 100))
        return {"running": [_benched(m) for m in g["running"]],
                "unfinished": [_benched(m) for m in g["unfinished"]],
                "done": [_benched(m) for m in g["done"][offset:offset + limit]],
                "done_total": len(g["done"]), "offset": offset}

    def _benched(meta: dict) -> dict:
        """任务卡：动过他的项目的（workbench.py）带上改了什么、能不能撤回。"""
        out = summarize(meta)
        if st.workbench is not None and st.workbench.folder(meta["task_id"]).is_dir():
            out["workbench"] = st.workbench.brief(meta["task_id"])
        return out

    def _unstick() -> None:
        """确认眼下没有任务在跑时，把还挂着“进行中”的任务改成“被中断”（可以继续，也可以不做了）。"""
        if not (st.busy or st.sharing or st.side_busy() or st.background_busy()):
            st.tasks.recover_stuck()

    @app.post("/api/tasks/{task_id}/dismiss")
    def task_dismiss(task_id: str):
        _unstick()
        try:
            st.tasks.dismiss(task_id)
        except KeyError:
            raise HTTPException(404, "找不到这个任务") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True}

    @app.post("/api/tasks/dismiss-unfinished")
    def task_dismiss_all():
        """“没做完”的全部放下（记录都留着）。"""
        from .tasks import group_tasks
        _unstick()
        n = 0
        for m in group_tasks(st.tasks.list(limit=0))["unfinished"]:
            try:
                st.tasks.dismiss(m["task_id"])
                n += 1
            except (KeyError, ValueError):
                pass
        return {"ok": True, "dismissed": n}

    @app.get("/api/tasks/{task_id}")
    def task_detail(task_id: str):
        meta = st.tasks.meta(task_id)
        if meta is None:
            raise HTTPException(404, "找不到这个任务")
        events = st.tasks.events(task_id)
        bench = st.workbench.brief(task_id) if st.workbench is not None else None
        return {"task": summarize(meta), "events": events, "sequence_problems": check_sequence(events),
                "workbench": bench}

    @app.post("/api/tasks/{task_id}/workbench/undo")
    def task_workbench_undo(task_id: str):
        """撤回她这个任务对他的项目做的改动（workbench.py）：合并过的退掉，留过底的文件放回原样。"""
        if st.workbench is None or not st.workbench.state(task_id):
            raise HTTPException(404, "这个任务没有动过你的项目")
        if st.busy and getattr(st.agent.tools, "task_id", "") == task_id:
            raise HTTPException(409, "她还在做这件事，等她做完再撤回")
        out = st.workbench.undo(task_id)
        meta = st.tasks.meta(task_id)
        if meta is not None:                     # 记一笔（不改任务状态）
            from .tasks import TaskRun
            TaskRun(st.tasks, task_id, meta, seq=st.tasks._last_seq(task_id)).event("workbench.undone", actor="user", ok=out["ok"],
                                           done=out["done"][:20], problems=out["problems"][:10])
        return {**out, "workbench": st.workbench.brief(task_id)}

    @app.post("/api/tasks/{task_id}/resume")
    def task_resume(task_id: str):
        _unstick()
        meta = st.tasks.meta(task_id)
        if meta is None:
            raise HTTPException(404, "找不到这个任务")
        if meta.get("status") not in RESUMABLE:
            raise HTTPException(400, f"这个任务{STATUS_TEXT.get(meta.get('status'), '')}，不需要继续")
        return _stream_job(lambda agent, on_step, stop: agent.resume(task_id, on_step=on_step, should_stop=stop),
                           None)

    # ---------- 能力评估 ----------

    @app.get("/api/evals")
    def evals_overview():
        try:
            suite = evals.load_suite(st.eval_suite)
            suite_info = {"version": suite["version"], "count": len(suite["tasks"]),
                          "tasks": [{k: t[k] for k in ("id", "title", "category")} for t in suite["tasks"]]}
        except Exception as e:  # noqa: BLE001
            suite_info = {"error": f"评估任务集读不出来：{e}"}
        try:
            exam = memory_exam.load_exam(st.memory_exam)
            exam_info = {"version": exam["version"], "count": len(exam["tasks"])}
        except Exception as e:  # noqa: BLE001
            exam_info = {"error": f"记忆考试题目读不出来：{e}"}
        try:
            talk = evals.load_suite(st.talk_suite or evals.TALK_SUITE)
            talk_info = {"version": talk["version"], "count": len(talk["tasks"])}
        except Exception as e:  # noqa: BLE001
            talk_info = {"error": f"说话违和检查的题读不出来：{e}"}
        return {"suite": suite_info, "memory_exam": exam_info, "talk": talk_info, "status": st.eval_status,
                "reports": evals.list_reports(st.settings.data_dir), "evolve": _evolve_info()}

    def _evolve_info() -> dict:
        ev = st.evolver
        if ev is None:
            return {"week": None, "month": None, "count": 0, "cases": [], "status": {}}
        cases = ev.cases()
        try:
            status_of = {m.id: m.status for m in st.memory.list_all()}
        except Exception:  # noqa: BLE001
            status_of = {}
        stats, sstats = ev.lesson_stats(), ev.usage_stats("skills")
        on = {s["name"] for s in st.skills_now()}
        changes = [brief_change(c, status_of.get(c.get("memory_id"), ""), stats, skill_on=c.get("skill") in on,
                                skill_stats=sstats) for c in ev.changes()[-20:]]
        return {"week": ev.scorecard(7), "month": ev.scorecard(30), "count": len(cases),
                "cases": [brief_case(c) for c in cases[-30:]], "status": ev.status(), "changes": changes,
                "strong": bool(st._practice_factory("strong")) if st.settings else False}

    @app.post("/api/evolve/study")
    def evolve_study():
        ev = st.evolver
        if ev is None or st.agent is None:
            raise HTTPException(400, "先选一个模型吧")
        if ev.running:
            raise HTTPException(409, "她正在练习")
        if not ev.to_study():
            raise HTTPException(400, "现在没有要练的题：她自己的题都会了，或者没学会的过几天再练")
        if ev.studied_today() >= ev.status()["max_study_per_day"]:
            raise HTTPException(400, "今天已经练够了，明天再练")
        st.start_study()
        return {"ok": True}

    @app.post("/api/evolve/undo")
    def evolve_undo(body: EvolveUndoIn):
        try:
            c = st.evolver.undo(body.id, lambda mid, why: st.memory.negate(mid, why), st.memory.restore,
                                st._set_own_skill)
        except (KeyError, AttributeError) as e:
            raise HTTPException(404, "找不到这一条") from e
        return {"ok": True, "change": brief_change(c)}

    # ----- 她自己修程序（self_repair.py）：修好的改动要他点同意才改进程序
    def _repair():
        if st.repair is None:
            raise HTTPException(400, "先选一个模型吧")
        return st.repair

    @app.get("/api/self_repair")
    def self_repair_info():
        return _repair().status()

    @app.get("/api/self_repair/{rid}")
    def self_repair_one(rid: str):
        x = _repair().get(rid)
        if x is None:
            raise HTTPException(404, "找不到这一条")
        return _repair().brief(x, patch=True)

    @app.post("/api/self_repair/apply")
    def self_repair_apply(body: EvolveUndoIn):
        rp = _repair()
        try:
            x = rp.apply(body.id)
        except KeyError as e:
            raise HTTPException(404, "找不到这一条") from e
        except (ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True, "item": rp.brief(x), "restart": True}

    # ---------- 程序版本和更新（updates.py） ----------
    def _updates():
        if st.updates is None:
            raise HTTPException(409, "还没初始化好")
        return st.updates

    @app.get("/api/updates")
    def updates_info():
        return _updates().status(fetch=False, max_age=60)

    @app.post("/api/updates/check")
    def updates_check(request: Request):
        if request.headers.get("x-yuandai") != "1":
            raise HTTPException(403, "缺少请求头")
        return _updates().status(fetch=True)

    @app.post("/api/updates/apply")
    def updates_apply(request: Request):
        """他点了“更新”：拿新版合进来，然后顶上会出“立即重启”。"""
        if request.headers.get("x-yuandai") != "1":
            raise HTTPException(403, "缺少请求头")
        if st.repairing:
            raise HTTPException(409, "远黛正在修程序，等她修完再更新")
        if st.busy:
            # 她在回答：这一句说完再更新、重启（中途换程序文件，她这一轮后面用到的部分可能是新旧混着的）
            def later():
                st.updating = True
                try:
                    r = _updates().apply()
                finally:
                    st.updating = False
                if r.get("restart") and _can_restart():
                    _do_restart()
            st.after_turn.append(later)
            return {"ok": True, "later": True, "pid": os.getpid(), "restart": _can_restart(),
                    "message": "她正在回答，说完这句就更新" + ("并重启" if _can_restart() else "")}
        st.updating = True
        try:
            return _updates().apply()
        except (ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e)) from e
        finally:
            st.updating = False

    @app.post("/api/self_repair/discard")
    def self_repair_discard(body: EvolveUndoIn):
        rp = _repair()
        try:
            x = rp.discard(body.id)
        except KeyError as e:
            raise HTTPException(404, "找不到这一条") from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True, "item": rp.brief(x)}

    @app.post("/api/self_repair/undo")
    def self_repair_undo(body: EvolveUndoIn):
        rp = _repair()
        try:
            x = rp.undo(body.id)
        except KeyError as e:
            raise HTTPException(404, "找不到这一条") from e
        except (ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True, "item": rp.brief(x), "restart": True}

    @app.get("/api/evolve")
    def evolve_info():
        return _evolve_info()

    @app.post("/api/evals/run")
    def evals_run(body: EvalRunIn | None = None):
        planning = True if body is None else body.planning
        self_check = True if body is None else body.self_check
        which = body.suite if body is not None and body.suite in ("memory", "memory_big", "own", "talk") else "daily"
        crowd = memory_exam.CROWD if which == "memory_big" else 0      # 大考：混进几百条别的记忆再考
        which = "memory" if crowd else which
        with st.lock:
            if st.eval_status.get("running"):
                raise HTTPException(409, "评估已经在进行")
            if st.improve_status.get("running"):
                raise HTTPException(409, "自我改进正在进行（它会自己跑评估），等它结束再评估")
            try:
                suite = (memory_exam.load_exam(st.memory_exam) if which == "memory"
                         else st.evolver.suite() if which == "own"
                         else evals.load_suite(st.talk_suite or evals.TALK_SUITE) if which == "talk"
                         else evals.load_suite(st.eval_suite))
            except Exception as e:  # noqa: BLE001 — 任务集缺失或写错：给出明确提示，不报 500
                raise HTTPException(400, f"{'记忆考试题目' if which == 'memory' else '评估任务集'}读不出来：{e}") from e
            if not suite["tasks"]:
                raise HTTPException(400, "她还没有自己出的题：你指出她哪里做错以后，她会自己把那次变成题")
            st.eval_stop.clear()
            st.eval_status = {"running": True, "planning": planning, "self_check": self_check, "suite": which, "crowd": crowd, "index": 0,
                              "total": len(suite["tasks"]),
                              "current": "", "results": [], "report_id": "", "error": "", "aborted": ""}
        settings = st.settings
        factory = st.eval_llm_factory

        def progress(p: dict) -> None:
            st.eval_status.update(index=p["index"], current=p["current"],
                                  results=[_eval_brief(r) for r in p["results"]])

        def run() -> None:
            try:
                if which == "memory":
                    # 整理记忆用平时整理用的模型（“后台的事”）；测试换了假模型时两边都用假模型
                    keeper = None if factory is not None else st.background_llm
                    report = memory_exam.run_exam(settings, suite, llm_factory=factory, keeper_llm_getter=keeper,
                                                  on_progress=progress, should_stop=st.eval_stop.is_set,
                                                  check_first=True, crowd=crowd)
                else:
                    report = evals.run_suite(settings, suite, llm_factory=factory, on_progress=progress,
                                             should_stop=st.eval_stop.is_set, check_first=True, planning=planning,
                                             self_check=self_check,
                                             lessons=[c for _i, c in st.lessons_now()] if which == "own" else None,
                                             skill_dirs=[x["path"] for x in st.skills_now()] if which == "own" else None)
                    if which == "own":           # 她自己的题：报告单独标出来，每道题记下考过几次、过了几次
                        report["suite"] = "own"
                        st.evolver.record_run(report)
                    elif which == "talk":        # 说话违和检查：报告单独标出来，和能力评估分开比
                        report["suite"] = "talk"
                report_id = ""
                if report["results"]:  # 一个任务都没跑（连接检查没通过）就不存报告，免得历史里全是空记录
                    report_id = evals.save_report(report, settings.data_dir).stem
                st.eval_status.update(results=[_eval_brief(r) for r in report["results"]],
                                      index=len(report["results"]), report_id=report_id, current="",
                                      aborted=report["aborted"], summary=report["summary"])
            except Exception as e:  # noqa: BLE001
                st.eval_status["error"] = f"{type(e).__name__}: {e}"
            finally:
                st.eval_status["running"] = False

        threading.Thread(target=run, daemon=True).start()
        return {"ok": True, "total": len(suite["tasks"])}

    @app.post("/api/evals/stop")
    def evals_stop():
        st.eval_stop.set()
        return {"ok": True}

    @app.get("/api/evals/{report_id}")
    def evals_report(report_id: str):
        report = evals.load_report(st.settings.data_dir, report_id)
        if report is None:
            raise HTTPException(404, "找不到这份评估报告")
        return report

    # ---------- UE5 形象 ----------

    def _avatar_info() -> dict:
        a = AppState.avatar_settings(cfg.read_local_settings(st.local_path))
        s = st.face_sender
        return {"settings": a, "sender": s.status() if s is not None else {"running": False, "sent": 0, "error": ""},
                "face": st.face.status()}

    @app.get("/api/avatar")
    def avatar_info():
        return _avatar_info()

    @app.post("/api/avatar/settings")
    def avatar_settings(body: AvatarSettingsIn):
        local = cfg.read_local_settings(st.local_path)
        a = AppState.avatar_settings(local)
        for k in ("enabled", "host", "port", "body_port", "subject", "lip_delay_ms", "head_motion"):
            v = getattr(body, k)
            if v is not None:
                a[k] = v
        local["avatar"] = a
        local["avatar"] = AppState.avatar_settings(local)   # 清理一遍（范围、名字里的怪字符）
        cfg.write_local_settings(local, st.local_path)
        st._reload_avatar(local)
        return _avatar_info()

    @app.post("/api/avatar/test")
    def avatar_test():
        """让 UE 里的她笑着说一句话（嘴型按字数估计），看连没连上。"""
        if st.face_sender is None:
            raise HTTPException(409, "先打开“UE5 形象”")
        st.face.demo()
        return _avatar_info()

    # ---------- 摄像头与 Windows Hello ----------

    def _camera_info() -> dict:
        c = AppState.camera_settings(cfg.read_local_settings(st.local_path))
        w = st.camera
        status = w.status() if w is not None else {"running": False, "error": "", "present": False}
        return {"settings": c, "components": cam.installed(), "status": status,
                "back": st.camera_back or None, "face": st.face.status()}

    @app.get("/api/camera")
    def camera_info():
        return _camera_info()

    @app.post("/api/camera/settings")
    def camera_settings(body: CameraSettingsIn):
        local = cfg.read_local_settings(st.local_path)
        c = AppState.camera_settings(local)
        for k in ("enabled", "source", "index", "mirror"):
            v = getattr(body, k)
            if v is not None:
                c[k] = v
        local["camera"] = c
        local["camera"] = AppState.camera_settings(local)
        cfg.write_local_settings(local, st.local_path)
        st._reload_camera(local)
        return _camera_info()

    @app.get("/api/camera/snapshot")
    def camera_snapshot():
        """最后一帧画面（框出找到的脸），排查用；只在内存里，不保存。"""
        data = st.camera.snapshot_jpeg() if st.camera is not None else None
        if not data:
            raise HTTPException(404, "现在没有画面（摄像头没开或者还没看到第一帧）")
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/media/{name}")
    def media(name: str):
        """工具（例如 UE 的视口截图）返回的图片：存在 data/media，聊天的工具记录里显示。只给看这个文件夹里按规则命名的文件。"""
        from .expressive import VOICE_NAME
        from .vision import ANY_NAME
        path = st.settings.data_dir / "media" / name
        if VOICE_NAME.match(name) and path.is_file():          # 她发的语音条
            return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "private, max-age=86400"})
        if not ANY_NAME.match(name) or not path.is_file():
            raise HTTPException(404, "没有这张图片（可能已经被清理掉了，只保留最近 200 张）")
        kind = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}[name.rsplit(".", 1)[1]]
        return FileResponse(path, media_type=kind, headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/api/stickers/{name}")
    def sticker_file(name: str):
        """她收藏的表情包（data/stickers）：只给看登记过的文件。"""
        stickers = getattr(st.agent, "stickers", None)
        if stickers is None or "/" in name or "\\" in name or name.startswith("."):
            raise HTTPException(404, "没有这个表情包")
        if name not in {e["file"] for e in stickers.entries()}:
            raise HTTPException(404, "没有这个表情包")
        ext = name.rsplit(".", 1)[-1].lower()
        kind = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}
        return FileResponse(stickers.root / name, media_type=kind.get(ext, "application/octet-stream"),
                            headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/api/stickers")
    def stickers_list():
        stickers = getattr(st.agent, "stickers", None)
        items = stickers.entries() if stickers is not None else []
        return {"folder": str(stickers.root) if stickers is not None else "",
                "items": [{"file": e["file"], "desc": e.get("desc", ""), "by": e.get("by", ""), "used": e.get("used", 0)}
                          for e in items]}

    @app.post("/api/camera/install")
    def camera_install():
        """“安装摄像头组件”（OpenCV；Windows 上还有读红外摄像头的 winrt），进度逐行推给网页。"""
        from . import voice_install as vi

        q: queue.Queue = queue.Queue()

        def run() -> None:
            try:
                ok, message = vi.install(lambda line: q.put({"type": "log", "line": line}),
                                         requirements=cfg.PROJECT_ROOT / "requirements-camera.txt",
                                         label="摄像头组件", check=cam.installed, marker=".yuandai-camera.sha256",
                                         done="摄像头组件装好了。")
            except Exception as e:  # noqa: BLE001
                ok, message = False, f"安装出错：{type(e).__name__}: {e}"
            if ok and st.camera is not None and st.camera.error:   # 之前因为没装组件没开起来：再开一次
                local = cfg.read_local_settings(st.local_path)
                st.camera.stop()
                st.camera = None
                st._reload_camera(local)
            q.put({"type": "done", "ok": ok, "message": message})
            q.put(None)

        threading.Thread(target=run, daemon=True).start()

        def stream():
            while True:
                try:
                    item = q.get(timeout=15)
                except queue.Empty:
                    yield ": keep-alive\n\n"
                    continue
                if item is None:
                    break
                yield "data: " + json.dumps(item, ensure_ascii=False) + "\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    def _hello_info(refresh: bool = False) -> dict:
        ok, why = st.hello.availability(refresh)
        return {"settings": AppState.hello_settings(cfg.read_local_settings(st.local_path)),
                "available": ok, "reason": why}

    def _hello_verify(message: str) -> tuple[bool, str]:
        """弹 Windows Hello。远黛正独占着红外摄像头（为了打开补光灯）时先放开，确认完再接着看。"""
        w = st.camera
        holding = w is not None and getattr(getattr(w, "cur", None), "mode", "") == "独占"
        if holding:
            w.stop()
            st.camera = None
        try:
            return st.hello.verify(message)
        finally:
            if holding:
                st._reload_camera(cfg.read_local_settings(st.local_path))

    def _confirm(action: str, force: bool = False) -> None:
        """打开了“重要操作要 Windows Hello 确认”时：弹 Windows Hello，不是你就拒绝。"""
        if not force and not AppState.hello_settings(cfg.read_local_settings(st.local_path))["enabled"]:
            return
        ok, why = _hello_verify(f"远黛：{action}")
        if not ok:
            raise HTTPException(403, f"没有通过 Windows Hello 确认（{why}），所以没有{action}。")

    @app.get("/api/hello")
    def hello_info():
        return _hello_info()

    @app.post("/api/hello/test")
    def hello_test():
        ok, why = _hello_verify("远黛：试一下 Windows Hello")
        return _hello_info(refresh=True) | {"ok": ok, "message": why}

    @app.post("/api/hello/settings")
    def hello_settings(body: HelloSettingsIn):
        local = cfg.read_local_settings(st.local_path)
        cur = AppState.hello_settings(local)["enabled"]
        if body.enabled != cur:   # 打开时确认它能用；关掉时也要确认是你（不然别人一关就绕过了）
            _confirm("打开重要操作的 Windows Hello 确认" if body.enabled else "关掉重要操作的 Windows Hello 确认",
                     force=True)
        local["hello"] = {"enabled": body.enabled}
        cfg.write_local_settings(local, st.local_path)
        return _hello_info()

    # ---------- 屏幕小世界 ----------

    def _world_info() -> dict:
        ws = AppState.world_settings(cfg.read_local_settings(st.local_path))
        hub = st.world_hub
        if hub is None:
            return {"settings": ws, "error": getattr(st, "world_error", "") or "世界没有加载"}
        return {"settings": ws, "error": "", "state": hub.world.snapshot(), "hello": hub.hello(),
                "today": hub.world.today_events(40), "share": _share_info()}

    def _share_info() -> dict:
        out = {"status": None}
        if st.sharer is not None:
            out["status"] = st.sharer.status(st.share_ctx())
        return out

    @app.get("/api/outings")
    def outings(limit: int = 20):
        """她自己上网的记录：看了什么、学会了什么（带出处）、没学的为什么、跳过了什么；现在能不能去。"""
        store = st.outing_store()
        recs = store.recent(max(1, min(limit, 100))) if store is not None else []
        from . import outing as og
        return {"records": list(reversed(recs)), "running": st.outing,
                "today": len(store.today()) if store is not None else 0, "per_day": og.MAX_PER_DAY,
                "waiting": st.outing_blocked(time.time()) if not st.outing else "",
                "wish": st.world_hub.world.online_wish() if st.world_hub is not None else ""}

    @app.post("/api/outings/go")
    def outings_go(request: Request):
        """房间页上点“让她去上会儿网”：不等他歇着（次数照算；手上有事、夜里也照样能去，因为是他让去的）。"""
        if request.headers.get("x-yuandai") != "1":
            raise HTTPException(403, "缺少请求头")
        r = st.browse_once(force=True)
        if r["outcome"] != "started":
            raise HTTPException(409, r.get("reason") or "现在去不了")
        return r

    @app.get("/api/mood")
    def mood_info():
        """她现在的心情（淡没了就是 null）和最近的变化（mood.py）。"""
        mood = getattr(st.agent, "mood", None) if st.agent is not None else None
        return mood.status() if mood is not None else {"now": None, "history": []}

    @app.get("/api/ventures")
    def ventures_info():
        """她自己的项目（ventures.py）：每个项目的状态、账、最近日志、等他回复的事；正在做哪个。"""
        store = getattr(st.agent, "ventures", None) if st.agent is not None else None
        if store is None:
            return {"items": [], "running": False}
        items = []
        for v in store.all():
            items.append({k: v.get(k) for k in ("id", "title", "goal", "status", "kind", "budget", "created_at", "next_at",
                                                 "paused_why", "end_why", "needs", "ledger")}
                         | {"totals": store.totals(v), "log": (v.get("log") or [])[-10:]})
        return {"items": items, "running": st.venturing, "last": st.venture_last}

    def _store():
        store = getattr(st.agent, "ventures", None) if st.agent is not None else None
        if store is None:
            raise HTTPException(409, "远黛还没准备好")
        return store

    @app.get("/api/ventures/board")
    def ventures_board():
        """赚钱面板（阶段 1 第 3 项）：每条路子做到哪了、在等他什么、收入和证据、这个月的模型费、他花了几分钟。"""
        store = getattr(st.agent, "ventures", None) if st.agent is not None else None
        if store is None:
            return {"rows": [], "totals": None, "running": False}
        return store.board() | {"running": st.venturing, "running_id": st.venture_now or None}

    @app.get("/api/ventures/needs")
    def venture_needs():
        """交接：她的项目还在等他做的事（注册、登录、回答一个问题……），窗口里“要你做的事”。"""
        store = getattr(st.agent, "ventures", None) if st.agent is not None else None
        return {"items": store.open_needs() if store is not None else [], "handing_off": st.handing_off()}

    @app.post("/api/ventures/needs/open")
    def venture_need_open(body: NeedIn, request: Request):
        """他点了“现在去做”：在她用的浏览器里打开那一页（登录会留在她的浏览器里）。"""
        if request.headers.get("x-yuandai") != "1":
            raise HTTPException(403, "缺少请求头")
        n = next((n for n in _store().open_needs() if n["venture"] == body.venture and n["id"] == body.need), None)
        if n is None:
            raise HTTPException(404, "这件事已经做完了")
        if not n.get("url"):
            raise HTTPException(400, "这件事不用上网页，直接回复她就行")
        r = st.open_for_him(n["url"])
        if not r["ok"]:
            raise HTTPException(400, r["why"])
        _store().need_opened(body.venture, body.need)      # 赚钱面板：他真花了几分钟从这里算起
        return {"ok": True, "url": n["url"]}

    @app.post("/api/ventures/needs/done")
    def venture_need_done(body: NeedIn, request: Request):
        """他点了“做好了”（或者写了回复）：记下，浏览器还给她，这个项目马上接着做（不等他歇 10 分钟）。"""
        if request.headers.get("x-yuandai") != "1":
            raise HTTPException(403, "缺少请求头")
        msg = _store().answer_need(body.venture, body.need, body.text)
        if msg.startswith("错误"):
            raise HTTPException(404, msg)
        st.handoff_until = 0.0
        st.browser_once()                   # 浏览器闲够了就收回后台（不够的话过一会儿 mind_once 再收）
        started = st.ventures_once()        # 他正在跟她说话就等说完（下一轮自己会接上）
        return {"ok": True, "message": msg, "started": started.get("outcome") == "started"}

    @app.get("/api/world/shares")
    def shares(limit: int = 50):
        """她主动说过的话（和想了想没说的）：说了什么、依据房间里哪几件事。"""
        return {"records": list(st.sharer.records)[-max(1, min(limit, 300)):] if st.sharer else []}

    @app.get("/api/world")
    def world_info():
        return _world_info()

    @app.post("/api/world/settings")
    def world_settings(body: WorldSettingsIn):
        local = cfg.read_local_settings(st.local_path)
        w = AppState.world_settings(local)
        for k in ("enabled", "closeup", "life_running", "outing"):
            v = getattr(body, k)
            if v is not None:
                w[k] = v
        local["world"] = w
        cfg.write_local_settings(local, st.local_path)
        st._reload_world(local, st.settings)
        if st.world_hub is not None:
            st.world_hub.push_if_changed()
        return _world_info()

    @app.post("/api/world/call")
    def world_call():
        """在房间窗口里点她：她走到屏幕前，过一会儿没有交流就回去。"""
        hub = st.world_active()
        if hub is None:
            raise HTTPException(409, "屏幕小世界关着（在房间页右上角的设置里可以打开）")
        hub.world.call("window")
        hub.world.release()
        hub.push_if_changed()
        return {"ok": True, "state": hub.world.snapshot()}

    @app.websocket("/api/world/ws")
    async def world_ws(ws: WebSocket):
        """渲染端的实时连接：先发 hello（场景、地点、活动），之后状态一变就发 state。协议见 docs/WORLD.md。"""
        if not allow_any_host:   # 和网页请求一样：只允许本机、拒绝跨站（HTTP 中间件管不到 WebSocket）
            host = ws.headers.get("host") or ""
            origin = ws.headers.get("origin")
            if _host_name(host) not in LOCAL_HOSTS or (origin and origin.split("://", 1)[-1] != host):
                await ws.close(code=4403)
                return
        hub = st.world_hub
        await ws.accept()
        if hub is None:
            await ws.send_json({"type": "error", "message": getattr(st, "world_error", "") or "世界没有加载"})
            await ws.close()
            return
        q = hub.subscribe()
        pkey = f"ws:{id(ws)}"
        st.touch_presence(pkey, True)      # 渲染端默认算“在前台”；网页切到后台时会告诉我们
        try:
            await ws.send_json(hub.hello())
            await ws.send_json(hub.world.snapshot())

            async def reader():
                while True:
                    msg = await ws.receive_json()
                    if isinstance(msg, dict) and msg.get("type") == "call" and st.world_active() is not None:
                        await asyncio.to_thread(world_call)
                    elif isinstance(msg, dict) and msg.get("type") == "ping":
                        q.put_nowait({"type": "pong"})      # 只在一个地方发送，免得两个任务同时写
                    elif isinstance(msg, dict) and msg.get("type") == "visible":
                        st.touch_presence(pkey, bool(msg.get("on")))

            read_task = asyncio.create_task(reader())
            try:
                while not read_task.done():
                    try:
                        msg = await asyncio.wait_for(q.get(), timeout=10)
                    except asyncio.TimeoutError:
                        msg = hub.world.snapshot()      # 每 10 秒至少发一次，渲染端据此知道连接还活着
                    await ws.send_json(msg)
                    with st.presence_lock:
                        if pkey in st.presence:
                            st.presence[pkey]["seen"] = time.time()
            finally:
                read_task.cancel()
                if read_task.done() and not read_task.cancelled():
                    read_task.exception()                # 断开时的异常：取出来，免得报“没人处理”
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            hub.unsubscribe(q)
            st.drop_presence(pkey)

    # ---------- 自我改进（工作心得：提出 → 对比 → 用户批准 → 生效，可撤回） ----------

    def guidance_store() -> imp.GuidanceStore:
        return imp.GuidanceStore(st.settings.data_dir)

    @app.get("/api/improve")
    def improve_overview():
        store = guidance_store()
        return {"active": store.active(), "versions": store.versions(), "history": store.history(),
                "proposals": [_proposal_brief(p) | ({"status": "failed", "message": "上次没做完就中断了（比如程序被关掉）"}
                                                    if p.get("status") == "running" and not st.improve_status.get("running")
                                                    else {}) for p in store.proposals()],
                "status": st.improve_status}

    @app.post("/api/improve/run")
    def improve_run():
        with st.lock:
            if st.improve_status.get("running"):
                raise HTTPException(409, "自我改进已经在进行")
            if st.eval_status.get("running"):
                raise HTTPException(409, "能力评估正在进行，等它结束再开始自我改进")
            try:
                suite = evals.load_suite(st.eval_suite)
            except Exception as e:  # noqa: BLE001
                raise HTTPException(400, f"评估任务集读不出来：{e}") from e
            st.improve_stop.clear()
            st.improve_status = {"running": True, "step": 0, "phase": "准备", "index": 0, "total": 0,
                                 "current": "", "proposal_id": "", "error": ""}
        settings = st.settings
        factory = st.eval_llm_factory
        store = guidance_store()

        def progress(p: dict) -> None:
            st.improve_status.update(p)

        def run() -> None:
            try:
                result = imp.run_cycle(settings, suite, store, evals.prompt_template(True), llm_factory=factory,
                                       on_progress=progress, should_stop=st.improve_stop.is_set)
                st.improve_status.update(proposal_id=result["id"], result=result["status"],
                                         message=result.get("message", ""), phase="完成")
            except Exception as e:  # noqa: BLE001
                st.improve_status["error"] = f"{type(e).__name__}: {e}"
            finally:
                st.improve_status["running"] = False

        threading.Thread(target=run, daemon=True).start()
        return {"ok": True}

    @app.post("/api/improve/stop")
    def improve_stop():
        st.improve_stop.set()
        return {"ok": True}

    @app.get("/api/improve/proposals/{pid}")
    def improve_proposal(pid: str):
        p = guidance_store().proposal(pid)
        if p is None:
            raise HTTPException(404, "找不到这个改进提议")
        return p

    @app.post("/api/improve/proposals/{pid}/approve")
    def improve_approve(pid: str):
        _confirm("批准一条工作心得（她以后会照着做）")
        try:
            return {"ok": True, "active": guidance_store().approve(pid)}
        except KeyError as e:
            raise HTTPException(404, str(e.args[0])) from e
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    class RejectBody(BaseModel):
        reason: str = ""

    @app.post("/api/improve/proposals/{pid}/reject")
    def improve_reject(pid: str, body: RejectBody | None = None):
        try:
            guidance_store().reject(pid, (body.reason if body else "")[:300])
        except KeyError as e:
            raise HTTPException(404, str(e.args[0])) from e
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        return {"ok": True}

    @app.post("/api/improve/rollback")
    def improve_rollback():
        try:
            return {"ok": True, "active": guidance_store().rollback()}
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    # ---------- 扩展：技能 + 外部服务（MCP） ----------

    def ext_status() -> dict:
        return st.extensions.status() | {"skill_eval": st.skill_eval_status}

    def skill_or_404(name: str):
        st.extensions.skills.reload()
        s = st.extensions.skills.get(name)
        if s is None:
            raise HTTPException(404, "找不到这个 Skill")
        return s

    @app.get("/api/extensions")
    def extensions_state():
        return ext_status()

    @app.post("/api/skills/{name}")
    def toggle_skill(name: str, body: SkillToggleIn):
        if not st.extensions.skills.set_status(name, "enabled" if body.enabled else "disabled"):
            raise HTTPException(404, "找不到这个技能")
        return ext_status()

    @app.get("/api/skills/{name}")
    def skill_detail(name: str):
        """一个 Skill 的全部信息：说明正文、附带文件、历史版本、评估用例和评估报告。"""
        s = skill_or_404(name)
        try:
            body = s.body()
        except OSError as e:
            body = f"（读不出来：{e}）"
        try:
            suite = se.load_evals(s.path)
            evals_info = {"count": len(suite["evals"]), "error": "",
                          "cases": [{"id": c["id"], "prompt": c["prompt"][:200], "assertions": len(c["assertions"])}
                                    for c in suite["evals"]]}
        except ValueError as e:
            evals_info = {"count": 0, "error": "" if s.evals_file() is None else str(e), "cases": []}
        info = next((x for x in st.extensions.status()["skills"] if x["name"] == name), s.to_dict())
        return info | {"body": body[:20000], "file_list": s.files(200), "history": st.extensions.skills.history(name),
                       "evals": evals_info, "eval_reports": se.list_reports(st.settings.data_dir, name)}

    @app.post("/api/skills/{name}/delete")
    def delete_skill(name: str):
        skill_or_404(name)
        try:
            st.extensions.skills.remove(name)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        si.forget_source(st.extensions.skills, name)
        return ext_status()

    @app.post("/api/skills/{name}/restore")
    def restore_skill(name: str, body: SkillRestoreIn):
        try:
            st.extensions.skills.restore(name, body.id)
        except ValueError as e:
            raise HTTPException(404, str(e)) from e
        return ext_status()

    @app.post("/api/skills/{name}/update")
    def update_skill(name: str):
        skill_or_404(name)
        try:
            r = si.update(st.extensions.skills, name, client=st.skill_install_client)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return ext_status() | {"result": r}

    @app.post("/api/skills-install")
    def install_skills(body: SkillInstallIn):
        _confirm("从网上安装技能")
        try:
            r = si.install(st.extensions.skills, body.url, client=st.skill_install_client)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return ext_status() | {"result": r}

    @app.post("/api/skills/{name}/evals/run")
    def skill_evals_run(name: str):
        s = skill_or_404(name)
        try:
            suite = se.load_evals(s.path)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        with st.lock:
            if st.skill_eval_status.get("running"):
                raise HTTPException(409, f"正在评估 {st.skill_eval_status.get('skill')}，等它结束再开始")
            st.skill_eval_stop.clear()
            st.skill_eval_status = {"running": True, "skill": name, "index": 0, "total": len(suite["evals"]) * 2,
                                    "current": "", "report_id": "", "error": "", "summary": None}
        settings = st.settings
        factory = st.eval_llm_factory or evals._default_llm
        # 评分员：和任务检查员用同一个模型（设置里选的“检查”模型）；测试时用假模型
        grader = factory(settings) if st.eval_llm_factory else ((st.agent.verify_llm if st.agent else None)
                                                                 or factory(settings))

        def progress(p: dict) -> None:
            st.skill_eval_status.update(index=p["index"], current=p["current"])

        def run() -> None:
            try:
                report = se.run_skill_evals(s, settings, factory, grader, on_progress=progress,
                                            should_stop=st.skill_eval_stop.is_set)
                report_id = se.save_report(report, settings.data_dir).stem if report["cases"] else ""
                st.skill_eval_status.update(report_id=report_id, summary=report["summary"],
                                            aborted=report["aborted"], current="")
            except Exception as e:  # noqa: BLE001
                st.skill_eval_status["error"] = f"{type(e).__name__}: {e}"
            finally:
                st.skill_eval_status["running"] = False

        threading.Thread(target=run, daemon=True).start()
        return {"ok": True, "total": len(suite["evals"]) * 2}

    @app.post("/api/skill-evals/stop")
    def skill_evals_stop():
        st.skill_eval_stop.set()
        return {"ok": True}

    @app.get("/api/skill-evals/status")
    def skill_evals_status():
        return st.skill_eval_status

    @app.get("/api/skills/{name}/evals/{report_id}")
    def skill_eval_report(name: str, report_id: str):
        report = se.load_report(st.settings.data_dir, name, report_id)
        if report is None:
            raise HTTPException(404, "找不到这份评估报告")
        return report

    @app.post("/api/skills-folder")
    def open_skills_folder():
        """在资源管理器（访达）里打开 data/skills，方便把技能文件夹拖进去。"""
        folder = st.extensions.skills.user_dir
        folder.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(folder)  # type: ignore[attr-defined]  # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(folder)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # noqa: S603,S607
            else:
                subprocess.Popen(["xdg-open", str(folder)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # noqa: S603,S607
        except Exception:  # noqa: BLE001 — 打不开就只告诉路径
            return {"ok": False, "path": str(folder)}
        return {"ok": True, "path": str(folder)}

    # ---------- 给她加本事：精选的 Skills / MCP（ext_catalog）----------

    def _catalog() -> dict:
        from . import ext_catalog as ec
        return ec.overview(st.extensions.status(), st.extensions.mcp.config_path, bool(st.settings.allow_shell),
                           st.env_values())

    @app.get("/api/ext/catalog")
    def ext_catalog_list():
        return _catalog()

    @app.post("/api/ext/catalog/{item_id}/add")
    def ext_catalog_add(item_id: str, body: CatalogAddIn | None = None):
        from . import ext_catalog as ec
        item = ec.get(item_id)
        if item is None:
            raise HTTPException(404, "没有这一项")
        if item["type"] == "skill":
            _confirm("从网上安装技能")
            try:
                si.install(st.extensions.skills, item["url"], client=st.skill_install_client)
            except ValueError as e:
                raise HTTPException(400, str(e)) from e
            st.extensions.skills.set_status(item["skill"], "enabled")
            return _catalog() | {"ok": True, "message": f"“{item['name']}”加好了"}
        sec, token, account = item.get("secret"), (body.secret if body else "").strip(), ""
        if sec and token:
            token = ec.clean_secret(item, token)
        if sec and not token and not st.env_values().get(sec["env"]):
            raise HTTPException(400, f"先粘贴{sec['label']}（卡片上有怎么拿的步骤）")
        _confirm(f"让远黛用你的 {item['name']} 账号" if sec else "添加外部服务（它们可以在你电脑上运行程序）")
        if sec and token:
            from .net import NET
            try:
                account = ec.check_secret(item, token, transport=st.secret_check_transport,
                                          proxy=None if st.secret_check_transport or not sec.get("check")
                                          else NET.route(sec["check"]))
            except ValueError as e:
                raise HTTPException(400, str(e)) from e
            cfg.write_env_value(st.env_path, sec["env"], token)
        try:
            ec.add_mcp(st.extensions.mcp.config_path, item)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        st.extensions.mcp.reload(wait=True)
        cat = _catalog()
        it = next(x for x in cat["items"] if x["id"] == item_id)
        who = f"（账号 {account}）" if account else ""
        if it["state"] == "connected":
            msg, ok = f"“{item['name']}”加好了{who}，连上了（{it['tools']} 个功能）", True
        else:
            msg, ok = f"已经加上{who}，但还没连上：{it['error'] or ('第一次要下载，可能要一两分钟，' if item['runtime'] else '')+'稍后点“重新连接”'}", False
        return cat | {"ok": ok, "message": msg}

    @app.post("/api/ext/catalog/{item_id}/remove")
    def ext_catalog_remove(item_id: str):
        from . import ext_catalog as ec
        item = ec.get(item_id)
        if item is None:
            raise HTTPException(404, "没有这一项")
        if item["type"] == "skill":
            if st.extensions.skills.get(item["skill"]) is not None:
                try:
                    st.extensions.skills.remove(item["skill"])
                except ValueError as e:
                    raise HTTPException(409, str(e)) from e
                si.forget_source(st.extensions.skills, item["skill"])
            return _catalog() | {"ok": True, "message": f"拿掉了“{item['name']}”（Skills 列表的历史里能恢复）"}
        try:
            ec.remove_mcp(st.extensions.mcp.config_path, item)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        forgot = bool(item.get("secret")) and cfg.remove_env_value(st.env_path, item["secret"]["env"])
        st.extensions.mcp.reload(wait=True)
        return _catalog() | {"ok": True, "message": f"拿掉了“{item['name']}”" + ("，Token 也从这台电脑上删掉了" if forgot else "")}

    # ---------- 她请他接入的平台（platforms.py）：卡片上贴 Token、同意 / 不要 ----------
    # 加 / 拿掉 / 改外部服务都不用等她说完：mcp.reload 只重开变了的服务，她正在用的不会断（12-04）

    def _platforms():
        return getattr(st.agent, "platforms", None) if st.agent is not None else None

    def _platform_view() -> dict:
        p = _platforms()
        return {"asks": p.pending() if p else [], "owned": p.owned() if p else []}

    @app.get("/api/platforms")
    def platforms_list():
        return _platform_view()

    @app.post("/api/platforms/{ask_id}/approve")
    def platform_approve(ask_id: str, body: PlatformApproveIn | None = None):
        p = _platforms()
        if p is None:
            raise HTTPException(404, "没有这张卡片")
        ask = next((a for a in p.pending() if a["id"] == ask_id), None)
        if ask is None:
            raise HTTPException(404, "这张卡片已经处理过了")
        _confirm(f"让远黛接入 {ask['title']}" + ("（会在你电脑上运行程序）" if ask["command"] else ""))
        try:
            r = p.approve(ask_id, (body.secrets if body else {}))
        except KeyError as e:
            raise HTTPException(404, "没有这张卡片") from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return _platform_view() | r

    @app.post("/api/platforms/{ask_id}/reject")
    def platform_reject(ask_id: str):
        p = _platforms()
        try:
            r = p.reject(ask_id) if p else None
        except (KeyError, ValueError) as e:
            raise HTTPException(404, "这张卡片已经处理过了") from e
        if r is None:
            raise HTTPException(404, "没有这张卡片")
        return _platform_view() | r

    @app.post("/api/platforms/owned/{name}/remove")
    def platform_remove(name: str):
        p = _platforms()
        if p is None:
            raise HTTPException(404, "没有这个平台")
        msg = p.disconnect(name)
        if msg.startswith("错误："):
            raise HTTPException(404, msg.removeprefix("错误："))
        return _platform_view() | {"ok": True, "message": msg.replace("他电脑", "这台电脑")}

    @app.post("/api/ext/runtime/{kind}")
    def ext_runtime(kind: str):
        """一键准备运行环境：把 Node.js / uv 装进远黛自己的 Python 环境。"""
        from . import ext_catalog as ec
        if kind not in ec.RUNTIMES:
            raise HTTPException(404, "不认识的运行环境")
        ok, message = ec.install_runtime(kind)
        return _catalog() | {"ok": ok, "message": message}

    # ---------- 网页登录（OAuth）：平台授权后跳回这里 ----------
    @app.get("/api/mcp/oauth/callback")
    def mcp_oauth_callback(state: str = "", code: str = "", iss: str = "", error: str = "", error_description: str = ""):
        from fastapi.responses import HTMLResponse
        mcp = st.extensions.mcp if st.extensions is not None else None
        name = mcp.oauth_callback(state, code, iss or None, error=(error_description or error)[:200]) if mcp else ""
        if name and not error:
            title, text = "登录好了", f"远黛正在连接 {name}，可以关掉这个页面，回到远黛。"
        elif name:
            title, text = "没有登录", "这次没有授权。想接的话，回到远黛再点一次“去登录”。"
        else:
            title, text = "这个登录链接已经用过或过期了", "回到远黛，用最新的“去登录”链接再试一次。"
        import html as _html
        page = (f"<!doctype html><meta charset=utf-8><title>{_html.escape(title)}</title>"
                "<body style=\"font-family:system-ui,'Microsoft YaHei',sans-serif;display:grid;place-items:center;"
                "height:90vh;color:#4A3340;background:#fff8f7\"><div style=\"text-align:center\">"
                f"<h2>{_html.escape(title)}</h2><p>{_html.escape(text)}</p></div>"
                "<script>setTimeout(()=>{try{window.close()}catch(e){}},2500)</script>")
        return HTMLResponse(page, status_code=200 if name else 400)

    @app.post("/api/mcp/oauth/{name}/logout")
    def mcp_oauth_logout(name: str):
        """退出网页登录：删掉存着的凭证，重新连接时会再要登录。"""
        forgot = st.extensions.mcp.oauth_forget(name)
        st.extensions.mcp.reload(wait=True, restart=(name,))
        return st.extensions.status() | {"ok": True, "message": f"已经退出 {name} 的登录" if forgot else f"{name} 本来就没有登录"}

    @app.get("/api/mcp/config")
    def mcp_config():
        path = st.extensions.mcp.config_path
        text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
        return {"text": text, "path": str(path)}

    @app.post("/api/mcp/config")
    def save_mcp_config(body: McpConfigIn):
        try:
            validate_config_text(body.text)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        path = st.extensions.mcp.config_path
        try:
            old_text = path.read_text(encoding="utf-8-sig").strip()
        except OSError:
            old_text = ""
        if body.base is not None and body.base.strip() != old_text and body.text.strip() != old_text:
            # 比如刚在“给她加本事”里加了一项：框里还是旧内容，直接保存会把刚加的冲掉
            raise HTTPException(409, "配置在别处改过了（比如刚在“给她加本事”里加了一项），为了不把它冲掉，这次没有保存。"
                                     "框里已经换成最新的内容，请在上面再改一次")
        if body.text.strip() != old_text:
            _confirm("修改外部服务（它们可以在你电脑上运行程序）")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body.text.strip() + "\n" if body.text.strip() else "", encoding="utf-8")
        st.extensions.mcp.reload(wait=True)
        return st.extensions.status()

    @app.post("/api/mcp/reload")
    def reload_mcp():
        # 没连上的再试；她没在回答时全部重开（卡住的也能救回来），她在回答时只动没连上的，不打断她正在用的
        st.extensions.mcp.reload(wait=True, force=not st.busy)
        return st.extensions.status()

    # ---------- 记忆 ----------

    @app.get("/api/memories")
    def memories():
        """全部记忆（新的在前），每条带来龙去脉 info：在用 / 被合并（into）/ 被更正（into）/ 你否定的；合并来的有 parts。"""
        from .memory import describe
        all_mem = st.memory.list_all()
        info = describe(all_mem)
        core = getattr(st.agent, "core", None)
        return {"memories": [{**_memory_dict(m), "info": info.get(m.id, {}),
                              "core": bool(core and m.status == "active" and core.is_core(m.id))}
                             for m in reversed(all_mem)],
                "keeper": st.keeper.status(), "cloud": st.pi.migrated}

    @app.post("/api/memories/merge")
    def merge_memories():
        """把说的是同一件事的几条合成一条（旧的保留，可以拆开）。"""
        return {**st.keeper.merge_now(), "keeper": st.keeper.status()}

    @app.post("/api/memories/{memory_id}/split")
    def split_memory(memory_id: str):
        from . import memory_merge
        try:
            restored = memory_merge.split(st.memory, memory_id)
        except KeyError:
            raise HTTPException(404, "找不到这条记忆")
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True, "restored": restored}

    @app.post("/api/memory/auto")
    def memory_auto(body: MemoryAutoIn):
        """打开/关闭“从聊天里自动记住”。关闭期间的聊天不会在打开后补整理。"""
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
        from . import meaning as mn
        local = cfg.read_local_settings(st.local_path)
        raw = local.get("meaning") if isinstance(local.get("meaning"), dict) else {}
        env = st.env_values()
        r = mn.resolve(raw, env)
        providers = [{"id": p["id"], "name": p["name"], "needs_key": p["needs_key"], "key_url": p["key_url"],
                      "key_env": p["key_env"], "model": p["model"],
                      "key_saved": bool(p["key_env"] and env.get(p["key_env"])),
                      "key_masked": _mask(env.get(p["key_env"], "")) if p["key_env"] else ""}
                     for p in mn.PROVIDERS]
        return {"provider": r["provider"], "base_url": raw.get("base_url", "") if r["provider"] == "custom" else "",
                "model": raw.get("model", "") if r["provider"] == "custom" else "", "providers": providers,
                **st.agent.meaning.status()}

    @app.get("/api/memory/meaning")
    def meaning_info():
        return _meaning_info()

    @app.post("/api/memory/meaning")
    def meaning_save(body: MeaningIn):
        """保存“按意思找记忆”的向量服务。Key 存进 .env（和聊天模型、语音同名的变量共用）。"""
        from . import meaning as mn
        pid = body.provider.strip()
        p = next((x for x in mn.PROVIDERS if x["id"] == pid), None)
        if p is None:
            raise HTTPException(400, f"不认识的向量服务：{pid}")
        entry: dict = {"provider": pid}
        if pid == "custom":
            entry["base_url"] = _check_base_url(body.base_url)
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

    @app.post("/api/memory/meaning/test")
    def meaning_test():
        if not st.agent.meaning.enabled:
            return {"ok": False, "error": st.agent.meaning.cfg.get("problem") or "没有开启"}
        return st.agent.meaning.test()

    @app.post("/api/memories/organize")
    def organize_memories(body: OrganizeIn):
        """现在就整理还没整理的聊天（include_old：把以前的聊天也从头整理一遍，已有的不会重复记）。"""
        if body.include_old:
            st.keeper.rewind()
        result = st.keeper.process_pending()
        return {**result, "keeper": st.keeper.status()}

    @app.post("/api/memories")
    def add_memory(body: MemoryIn):
        tags = [t.strip().lstrip("#") for t in body.tags if t.strip().lstrip("#")]
        from .memory import EPISODE, KINDS, LESSON
        kind = body.kind if body.kind in KINDS and body.kind not in (LESSON, EPISODE) else ""
        m = st.agent.remember(body.content.strip(), tags, kind=kind)
        return {"ok": True, "memory": _memory_dict(m)}

    @app.post("/api/memories/{memory_id}/forget")
    def forget_memory(memory_id: str, body: ForgetIn):
        if not st.agent.forget(memory_id, body.reason.strip()):
            raise HTTPException(404, "找不到这条记忆")
        return {"ok": True}

    @app.post("/api/memories/{memory_id}/purge")
    def purge_memory(memory_id: str):
        """他点“删除”：这条不是真的记忆（语音转错、误输入），清掉，找不回来（本机另留了原文）。"""
        if not st.memory.purge(memory_id, "junk:user"):
            raise HTTPException(404, "找不到这条记忆")
        return {"ok": True}

    @app.post("/api/memories/{memory_id}/restore")
    def restore_memory(memory_id: str):
        if not st.agent.restore(memory_id):
            raise HTTPException(404, "找不到这条记忆")
        return {"ok": True}

    # ---------- 云端记忆（PI） ----------

    def _pi_status() -> dict:
        return st.pi.status(_mask)

    def _pi_call(fn, *args):
        try:
            return fn(*args)
        except pc.PIError as e:
            raise HTTPException(400, str(e)) from None

    @app.get("/api/pi")
    def pi_status():
        return _pi_status()

    @app.post("/api/pi/config")
    def pi_config(body: PIConfigIn):
        """保存云端项目地址和 Publishable key（Key 存进 .env；Secret key 拒收）。"""
        _pi_call(st.pi.configure, body.url, body.key)
        if body.key.strip():
            cfg.write_env_value(st.env_path, pc.KEY_ENV, st.pi.key)
        local = cfg.read_local_settings(st.local_path)
        local["pi"] = {"url": st.pi.url} if st.pi.url != pc.DEFAULT_URL else {}
        cfg.write_local_settings(local, st.local_path)
        return _pi_status()

    @app.post("/api/pi/signup")
    def pi_signup(body: PILoginIn, request: Request):
        host = request.headers.get("host") or ""
        redirect = f"http://{host}/pi/confirmed" if _host_name(host) in LOCAL_HOSTS else ""
        r = _pi_call(st.pi.sign_up, body.email, body.password, redirect)
        if not r["confirm"]:
            return _pi_signed_in()
        return {**_pi_status(), "confirm": True}

    def _pi_signed_in() -> dict:
        """登录成功以后：第一次就把本机原有的记忆搬上云端，之后记忆一律走云端；他的设置也对一遍（新电脑 = 恢复）。"""
        migration = None
        started = time.time() - 30
        if not st.pi.migrated:
            if st.busy:
                st.pi.sign_out()
                raise HTTPException(409, "远黛正在回答，等她说完再登录")
            with st.lock:
                svc = pc.CloudMemoryService(st.pi.root)
                migration = svc.migrate_from(st.settings.memory_file)
                st.reload()     # 换成云端记忆（Agent、自动整理记忆都跟着换）
        elif st.pi.sync:
            st.memory.wake.set()
        st.pi.sync_settings_now()                   # 换电脑登录：马上把他上次的设置、账本拉回来（后台同步可能已经抢先拉了）
        ss = st.pi.settings.status if st.pi.settings else {}
        restored = ss.get("restored", []) if ss.get("restored_at", 0) >= started else []
        return {**_pi_status(), "migrated_now": migration, "settings_restored": restored}

    # ---------- 界面偏好（浏览器里存的那些：天色、首页、沉浸模式……）：也存一份在数据目录，跟着账号走 ----------
    def _ui_prefs_path() -> Path:
        return st.settings.data_dir / "ui_prefs.json"

    @app.get("/api/ui-prefs")
    def ui_prefs_get():
        try:
            d = json.loads(_ui_prefs_path().read_text(encoding="utf-8"))
            return d if isinstance(d, dict) and isinstance(d.get("prefs"), dict) else {"prefs": {}, "at": 0}
        except (OSError, ValueError):
            return {"prefs": {}, "at": 0}

    @app.post("/api/ui-prefs")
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

    @app.post("/api/pi/login")
    def pi_login(body: PILoginIn):
        _pi_call(st.pi.sign_in, body.email, body.password)
        return _pi_signed_in()

    @app.post("/api/pi/session")
    def pi_session(body: PISessionIn):
        """点了确认邮件里的链接后，那个页面把登录凭证交给这里（只在本机）。"""
        _pi_call(st.pi.adopt_session, body.access_token, body.refresh_token, body.expires_in)
        return _pi_signed_in()

    @app.post("/api/pi/logout")
    def pi_logout():
        st.pi.sign_out()
        return _pi_status()

    @app.post("/api/pi/sync")
    def pi_sync():
        """现在就同步一次（发出待发送的改动和任务过程，再从云端拉回整份记忆）。"""
        if st.pi.sync is None:
            raise HTTPException(400, "还没有登录云端记忆")
        st.pi.sync.cycle(st.pi.client, force_refresh=True)
        return _pi_status()

    @app.get("/pi/confirmed")
    def pi_confirmed():
        return Response(PI_CONFIRMED_PAGE, media_type="text/html; charset=utf-8")

    return app


# ---------------------------------------------------------------- 启动

def _port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def _ping(port: int, timeout: float = 1) -> dict | None:
    """端口上是远黛就返回它的 /api/ping 内容，否则 None。"""
    try:
        r = httpx.get(f"http://127.0.0.1:{port}/api/ping", timeout=timeout, trust_env=False)
        data = r.json() if r.status_code == 200 else None
        return data if isinstance(data, dict) and data.get("app") == "yuandai" else None
    except Exception:  # noqa: BLE001
        return None


def _is_yuandai(port: int) -> bool:
    return _ping(port) is not None


def _listening_pid(port: int) -> int | None:
    """找出在本机这个端口上监听的进程号（给不会自己退出的旧版远黛用）。"""
    try:
        if sys.platform == "win32":
            out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                                 timeout=10, errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            for line in out.splitlines():
                cols = line.split()
                # 例：TCP  127.0.0.1:8765  0.0.0.0:0  LISTENING  12345（状态词可能被翻译，所以不比较它）
                if len(cols) >= 5 and cols[1] in (f"127.0.0.1:{port}", f"0.0.0.0:{port}") \
                        and cols[2] in ("0.0.0.0:0", "*:*") and cols[-1].isdigit():
                    return int(cols[-1])
            return None
        try:   # macOS 和大多数 Linux
            out = subprocess.run(["lsof", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True,
                                 text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.split()
            if out and out[0].isdigit():
                return int(out[0])
        except FileNotFoundError:
            pass
        out = subprocess.run(["ss", "-ltnpH", f"sport = :{port}"], capture_output=True, text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        m = re.search(r"pid=(\d+)", out)
        return int(m.group(1)) if m else None
    except Exception:  # noqa: BLE001
        return None
    return None


def _kill(pid: int) -> None:
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.kill(pid, 15)
    except Exception:  # noqa: BLE001
        pass


def _replace_old(host: str, port: int, info: dict) -> bool:
    """让还开着的旧版远黛退出，并等端口空出来。

    新一些的版本会响应 /api/shutdown；更早的版本没有这个功能，就按端口找到它的进程结束掉
    （前面已经通过 /api/ping 确认这个端口上确实是远黛）。
    """
    asked = False
    try:
        r = httpx.post(f"http://127.0.0.1:{port}/api/shutdown", headers={"X-Yuandai": "1"}, timeout=2, trust_env=False)
        asked = r.status_code == 200
    except Exception:  # noqa: BLE001
        pass
    if not asked:
        pid = info.get("pid") if isinstance(info.get("pid"), int) else _listening_pid(port)
        if not pid or pid == os.getpid():
            return False
        _kill(pid)
    for _ in range(80):
        if _port_free(host, port):
            return True
        time.sleep(0.1)
    return False


def _open_when_ready(url: str, port: int) -> None:
    for _ in range(100):
        if _ping(port):
            webbrowser.open(url)
            return
        time.sleep(0.1)


def choose_port(host: str, port: int) -> tuple[int, str | None, list[int]]:
    """找一个能用的端口：(端口, 已经在运行的同一版本远黛的地址或 None, 关不掉的旧版本占着的端口)。"""
    chosen = port
    old_left: list[int] = []
    for candidate in range(port, port + 20):
        if _port_free(host, candidate):
            chosen = candidate
            break
        info = _ping(candidate) or _ping(candidate, timeout=5)   # 正忙的远黛 1 秒可能来不及回答：再等一会儿
        if info is None:
            continue                      # 别的程序占着，换下一个端口
        if info.get("version") == RUNNING_VERSION and not info.get("stale"):
            return candidate, f"http://127.0.0.1:{candidate}", old_left   # 同一版本的远黛已经开着
        # 开着的是旧版本：让它退出，用新版本替换；实在关不掉才换个端口并提醒
        if _replace_old(host, candidate, info):
            print("  已关闭旧版本的远黛，换成新版本。")
            chosen = candidate
            break
        old_left.append(candidate)
    return chosen, None, old_left


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True,
          allow_any_host: bool = False) -> None:
    import uvicorn

    if os.environ.get("YUANDAI_NO_BROWSER") == "1":
        open_browser = False
    chosen, existing, old_left = choose_port(host, port)
    if existing:
        print(f"远黛已经在运行：{existing}（已为你打开浏览器）")
        if open_browser:
            webbrowser.open(existing)
        return
    url = f"http://127.0.0.1:{chosen}"
    print("─" * 52)
    print(f"  远黛已启动：{url}")
    print("  浏览器会自动打开；如果没有，复制上面的地址到浏览器。")
    print("  关闭这个窗口（或按 Ctrl+C）就会退出远黛。")
    if old_left:
        print(f"  注意：旧版本的远黛还开着（端口 {', '.join(map(str, old_left))}），")
        print("        请关掉之前那个远黛的黑色窗口，以后只用这个新的。")
    print("─" * 52, flush=True)
    if open_browser:
        threading.Thread(target=_open_when_ready, args=(url, chosen), daemon=True).start()
    from . import mcp_client
    mcp_client.OAUTH_PORT = chosen          # 网页登录跳回这个端口
    app = create_app(allow_any_host=allow_any_host)
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=chosen, log_level="warning",
                                            timeout_graceful_shutdown=5))   # 网页还连着也最多等 5 秒，再关模型等收尾
    app.state.uvicorn_server = server
    server.run()
    if getattr(app.state, "exit_code", 0) == RESTART_CODE:
        sys.exit(RESTART_CODE)
