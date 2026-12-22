"""远黛的身体动作：把 UE 那边的接收脚本装进 UE 项目，以及不开远黛也能测试的小工具。

  python -m yuandai.ue_body install <UE 项目目录或 .uproject>   装（复制到 Content/Python，UE 启动时自动运行）
  python -m yuandai.ue_body send <动作> [端口]                    不开远黛，直接让 UE 里的她做一个动作并看 UE 回的情况
                                                                  动作：wave laugh shy pout lean_in greet think talk idle
  python -m yuandai.ue_body py "<Python 代码>"                    在 UE 编辑器里运行一段 Python（试通道用）
  python -m yuandai.ue_body gasp <GASP 项目> <她的 UE 项目>        把 GASP 的走路 / 站着动画一次弄到她身上
                                                                  （后台无界面跑 GASP 挑动画并迁移；再让开着的她的项目重定向）

安装时还会生成一个口令（远黛的 data/ue_token.txt，同时写到 UE 项目的 Content/Python/yuandai_token.txt）：
有了它，远黛的工具 ue_python 才能通过 TCP 11113 在 UE 里运行 Python（UE 自带的 Unreal MCP 没有这个工具）。

UE 那边的脚本是 yuandai/assets/ue/yuandai_body.py，怎么分类动画、要接什么节点见它开头的说明和 docs/UE5.md。
"""
from __future__ import annotations

import json
import secrets
import shutil
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

from .face import DEFAULT_BODY_PORT

PY_TIMEOUT = 120              # ue_python 默认等多久（秒）
PY_TIMEOUT_MAX = 600

SCRIPT = Path(__file__).parent / "assets" / "ue" / "yuandai_body.py"
GASP_SCRIPT = Path(__file__).parent / "assets" / "ue" / "gasp_import.py"
GASP_TIMEOUT = 1800           # 无界面跑一般几十秒；资产表要重新扫时会久一些
MARK = "# 远黛的身体动作（python -m yuandai.ue_body install 加的）"
INIT_BLOCK = f'''{MARK}
try:
    import yuandai_body
    yuandai_body.start()
except Exception as _e:  # noqa: BLE001
    import unreal
    unreal.log_warning(f"[远黛] 身体动作没启动：{{_e}}")
'''
ACTIONS = ("wave", "laugh", "shy", "pout", "lean_in", "greet", "think", "talk", "idle")


def find_project(path: str | Path) -> Path:
    """UE 项目目录（里面有 .uproject）。传 .uproject 文件也行。找不到就报错。"""
    p = Path(path).expanduser()
    if p.is_file() and p.suffix.lower() == ".uproject":
        return p.parent
    if p.is_dir() and any(p.glob("*.uproject")):
        return p
    raise FileNotFoundError(f"这里没有 .uproject：{p}（要传 UE 项目的文件夹，就是有 项目名.uproject 的那个）")


def token_path(data_dir: str | Path) -> Path:
    return Path(data_dir) / "ue_token.txt"


def read_token(data_dir: str | Path) -> str:
    try:
        return token_path(data_dir).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def ensure_token(data_dir: str | Path) -> str:
    """远黛这边的口令：没有就生成一个（只在本机，不上传）。"""
    tok = read_token(data_dir)
    if not tok:
        tok = secrets.token_urlsafe(24)
        p = token_path(data_dir)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(tok, encoding="utf-8")
    return tok


def install(path: str | Path, data_dir: str | Path | None = None) -> list[str]:
    """复制脚本、写口令、在 init_unreal.py 里加启动（加过就不再加）。返回做了什么（给人看）。"""
    proj = find_project(path)
    py = proj / "Content" / "Python"
    py.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SCRIPT, py / "yuandai_body.py")
    shutil.copyfile(GASP_SCRIPT, py / "gasp_import.py")
    done = [f"复制了 {py / 'yuandai_body.py'}（还有 gasp_import.py）"]
    old_cfg, new_cfg = py / "yuandai_body_cfg.json", py / "yuandai_body_cfg.txt"
    if old_cfg.exists():   # 旧版的设置是 .json：UE 会弹窗要导入成数据表。改成 .txt
        if not new_cfg.exists():
            new_cfg.write_text(old_cfg.read_text(encoding="utf-8"), encoding="utf-8")
        old_cfg.unlink()
        done.append("设置文件 yuandai_body_cfg.json 改名成 .txt（UE 不会再弹窗要导入它）")
    if data_dir is not None:
        (py / "yuandai_token.txt").write_text(ensure_token(data_dir), encoding="utf-8")
        done.append("写了口令（远黛可以在 UE 里运行 Python 了）")
    init = py / "init_unreal.py"
    old = init.read_text(encoding="utf-8") if init.exists() else ""
    if MARK in old:
        done.append(f"{init} 里已经有启动的那几行，没改")
    else:
        init.write_text((old.rstrip() + "\n\n" if old.strip() else "") + INIT_BLOCK, encoding="utf-8")
        done.append(f"在 {init} 里加了启动的那几行")
    return done


def find_editor(uproject: Path, launcher_dat: Path | None = None) -> Path | None:
    """这个 .uproject 用的 UE 版本的 UnrealEditor.exe：先看 Epic 启动器的安装清单，再看默认安装位置。找不到是 None。"""
    try:
        assoc = str(json.loads(Path(uproject).read_text(encoding="utf-8-sig")).get("EngineAssociation") or "")
    except (OSError, ValueError):
        assoc = ""
    if launcher_dat is None:
        launcher_dat = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Epic" / "UnrealEngineLauncher" / "LauncherInstalled.dat"
    places = []
    try:
        for it in json.loads(Path(launcher_dat).read_text(encoding="utf-8-sig")).get("InstallationList", []):
            if assoc and str(it.get("AppName", "")) == f"UE_{assoc}":
                places.insert(0, Path(it["InstallLocation"]))
            elif str(it.get("AppName", "")).startswith("UE_"):
                places.append(Path(it["InstallLocation"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if assoc:
        places.append(Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Epic Games" / f"UE_{assoc}")
    for base in places:
        for name in ("UnrealEditor-Cmd.exe", "UnrealEditor.exe"):     # -Cmd 是命令行版：等它跑完、输出在这个窗口
            exe = base / "Engine" / "Binaries" / "Win64" / name
            if exe.is_file():
                return exe
    return None


GASP_FLAGS = ("-unattended", "-nopause", "-nosplash", "-nullrhi")


def gasp_command(editor: Path, uproject: Path, script: Path):
    """无界面地打开 GASP 项目跑脚本（-run=pythonscript，远黛在用户电脑上试过能跑，不开窗口、不编译着色器）。
    Windows 上拼成一整行（路径里有空格，UE 要 -参数="值" 这种写法）。"""
    if os.name == "nt":
        return f'"{editor}" "{uproject}" -run=pythonscript -script="{script}" ' + " ".join(GASP_FLAGS)
    return [str(editor), str(uproject), "-run=pythonscript", f"-script={script}", *GASP_FLAGS]


def gasp(gasp_path: str | Path, target_path: str | Path, data_dir: str | Path | None,
         editor: str | Path | None = None, runner=subprocess.run, timeout: float = GASP_TIMEOUT) -> list[str]:
    """把 GASP 的动画弄到她身上：装脚本 → 开 GASP 编辑器导出（跑完自己关）→ 让开着的她的项目重定向。返回给人看的过程。"""
    g, t = find_project(gasp_path), find_project(target_path)
    if os.path.normcase(str(g.resolve())) == os.path.normcase(str(t.resolve())):
        raise ValueError("两个文件夹是同一个项目：第一个要 GASP 项目，第二个要她所在的项目（KpopGirlRyu）")
    out = install(t, data_dir)
    script = t / "Content" / "Python" / "gasp_import.py"
    manifest = t / "Saved" / "yuandai_gasp.json"
    report = g / "Saved" / "yuandai_gasp_report.txt"
    for f in (manifest, report):
        try:
            f.unlink()
        except OSError:
            pass
    exe = Path(editor) if editor else find_editor(next(g.glob("*.uproject")))
    if exe is None or not exe.is_file():
        raise FileNotFoundError("找不到 UnrealEditor.exe：用 --editor \"C:\\...\\Engine\\Binaries\\Win64\\UnrealEditor.exe\" 指定")
    env = dict(os.environ, YD_GASP_TARGET=str(t), YD_GASP_AUTORUN="1")
    out.append(f"在后台（不开窗口）跑 GASP 项目挑动画、迁移：{g}")
    try:
        runner(gasp_command(exe, next(g.glob("*.uproject")), script), env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        out.append(f"等了 {timeout / 60:.0f} 分钟 GASP 那边还没跑完，停下了")
    try:
        out.append("GASP 那边：" + report.read_text(encoding="utf-8").strip())
    except OSError:
        out.append(f"GASP 那边没有留下结果（{report}）：脚本可能没跑起来，看上面 UE 打印的内容里有没有“[远黛 GASP]”或 Error")
    if not manifest.is_file():
        out.append("没有迁移清单，第 2 步不做。")
        return out
    code = "import importlib, gasp_import; importlib.reload(gasp_import); print(gasp_import.run())"
    res = run_python(code, read_token(data_dir) if data_dir is not None else "", timeout=PY_TIMEOUT_MAX)
    if res.get("ok"):
        out.append("她的项目那边：" + str(res.get("output") or "").strip())
    else:
        out.append("她的项目那边没跑成：" + str(res.get("output") or "") +
                   "\n打开 KpopGirlRyu（YuanDai_Home 关卡）后，让远黛用 ue_python 运行：" + code)
    return out


def send(action: str, port: int = DEFAULT_BODY_PORT, host: str = "127.0.0.1", seconds: float = 3.0) -> dict:
    """假装是远黛：发一个动作，持续几秒（和远黛一样每秒 10 次），返回 UE 最后回的情况（没回就是空）。"""
    src = "test-" + uuid.uuid4().hex[:8]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(0.1)
    state = {"think": "thinking", "talk": "speaking"}.get(action, "idle")
    gesture = action if action not in ("greet", "think", "talk", "idle") else ""
    reply: dict = {}
    t0 = time.monotonic()
    n = 0
    try:
        while time.monotonic() - t0 < seconds:
            first = n == 0                       # 第一条只让 UE 记下序号，第二条起才算“动作”
            msg = {"v": 1, "src": src, "state": "idle" if first else state, "gesture": gesture,
                   "gesture_seq": 0 if first or not gesture else 1, "greet": "back" if action == "greet" else "",
                   "greet_seq": 0 if first or action != "greet" else 1, "in_call": False}
            try:
                sock.sendto(json.dumps(msg).encode("utf-8"), (host, port))
            except OSError:
                pass
            n += 1
            try:
                data, _ = sock.recvfrom(8192)
                m = json.loads(data.decode("utf-8"))
                if isinstance(m, dict) and m.get("type") == "ue_body":
                    reply = m
            except (OSError, ValueError):
                pass
    finally:
        sock.close()
    return reply


def run_python(code: str, token: str, host: str = "127.0.0.1", port: int = DEFAULT_BODY_PORT + 1,
               timeout: float = PY_TIMEOUT) -> dict:
    """在 UE 编辑器里运行一段 Python。返回 {"ok", "output"}；连不上 / 超时也返回（ok=False，output 写原因）。"""
    if not token:
        return {"ok": False, "output": "还没有口令：在远黛目录里运行 python -m yuandai.ue_body install \"UE 项目文件夹\"，再重启 UE。"}
    try:
        with socket.create_connection((host, port), timeout=5) as s:
            s.settimeout(timeout)
            s.sendall(json.dumps({"token": token, "code": code}, ensure_ascii=False).encode("utf-8") + b"\n")
            buf = b""
            while b"\n" not in buf:
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
    except ConnectionRefusedError:
        return {"ok": False, "output": f"连不上 UE（{host}:{port}）：UE 没开，或者 UE 里的 yuandai_body.py 是旧版 / 没有口令——"
                                       "在远黛目录里重新运行 python -m yuandai.ue_body install \"UE 项目文件夹\"，再重启 UE。"}
    except socket.timeout:
        return {"ok": False, "output": f"等了 {timeout:.0f} 秒 UE 还没跑完（代码可能还在 UE 里跑，UE 会卡住直到跑完）。"}
    except OSError as e:
        return {"ok": False, "output": f"连 UE 出错：{type(e).__name__}: {e}"}
    try:
        res = json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {"ok": False, "output": "UE 回的内容看不懂（可能中途断了）"}
    return res if isinstance(res, dict) else {"ok": False, "output": "UE 回的内容看不懂"}


def python_tool(settings_getter, avatar_getter):
    """远黛的工具 ue_python（UE 形象打开时才有）。settings_getter() → Settings；avatar_getter() → 形象设置。"""
    from .tools import Tool

    def fn(code: str, timeout: int = PY_TIMEOUT) -> str:
        st = settings_getter()
        if not st.allow_shell:
            return "错误：在 UE 里运行 Python 等于运行任意代码，需要在 设置 → 权限 里允许执行命令（permissions.allow_shell）。"
        a = avatar_getter()
        try:
            t = max(5, min(int(timeout or PY_TIMEOUT), PY_TIMEOUT_MAX))
        except (TypeError, ValueError):
            t = PY_TIMEOUT
        res = run_python(code, read_token(st.data_dir), a["host"], int(a["body_port"]) + 1, t)
        out = str(res.get("output") or "").strip() or "（没有输出：要看结果就 print 出来）"
        return out if res.get("ok") else f"错误：{out}"

    return Tool(
        name="ue_python",
        description=("在用户打开着的 Unreal 编辑器里运行一段 Python（unreal 模块可用），返回 print 的输出和报错。"
                     "用于 Unreal MCP 做不了的事：导入 FBX、重定向动画、建材质、批量改资产、运行技能里的 UE 脚本"
                     "（exec(open(r'脚本路径', encoding='utf-8').read(), {...参数})）。"
                     "多次调用之间变量会保留。代码在编辑器主线程上跑，跑的时候 UE 会卡住，别写死循环；改关卡前先保存。"
                     "不确定某个类或函数在这个 UE 版本里叫什么，先用 dir() / help() 查。"),
        parameters={"type": "object", "properties": {
            "code": {"type": "string", "description": "要运行的 Python 代码"},
            "timeout": {"type": "integer", "description": f"最多等几秒（默认 {PY_TIMEOUT}，最多 {PY_TIMEOUT_MAX}）"}},
            "required": ["code"]},
        fn=fn, timeout=PY_TIMEOUT_MAX)


def describe(reply: dict) -> str:
    if not reply:
        return ("UE 没有回话：UE 没开、yuandai_body.py 没装 / 没启动（装完要重启 UE），或者端口不对。"
                "在 UE 的输出日志里搜“[远黛]”看看。")
    lines = [f"UE 回话了（{reply.get('world') or '?'}）。"]
    if reply.get("error"):
        lines.append(f"出错：{reply['error']}")
    lines.append(f"角色 {reply.get('actor_name')}：{'找到了' if reply.get('actor') else '没找到（看关卡大纲里的名字对不对）'}")
    motions = reply.get("motions") or {}
    lines.append("动画：" + ("、".join(f"{k} {v} 个" for k, v in motions.items()) if motions
                            else f"{reply.get('folder')} 里还没有能用的动画"))
    if reply.get("played"):
        lines.append(f"刚播：{reply['played']}")
    if reply.get("slot") is False:
        lines.append("动画在播但看不到：动画蓝图的 AnimGraph 里少了 Slot 'DefaultSlot' 节点")
    for name, why in (reply.get("skipped") or {}).items():
        lines.append(f"没播 {name}：{why}")
    w = reply.get("walk") or {}
    if w.get("home"):
        lines.append(f"在家里：{w.get('room') or '?'}（{w.get('spot') or '?'}），镜头 {w.get('camera') or '没有'}，"
                     f"位置 {w.get('at')}，{'在走' if w.get('walking') else '没在走'}，"
                     f"姿势 {w.get('pose') or '站着'}，循环播 {w.get('playing') or '没有'}")
        if w.get("fit"):
            lines.append(w["fit"])
        if w.get("collision_sweep") is False:
            lines.append("走动按路线直接摆放，未启用 sweep 碰撞检测；位置正常不代表没有穿模。")
        if w.get("missing"):
            lines.append(f"缺动画：{w['missing']}")
        if w.get("problem"):
            lines.append(f"走动的问题：{w['problem']}")
    elif w:
        lines.append("在家里：还没收到远黛的家（远黛的屏幕小世界开着吗？远黛要是旧版，git pull 后重启）")
    elif (reply.get("world") or "").startswith("编辑器"):
        lines.append("在家里：要点“运行”或“模拟”她才会走动")
    if "python" in reply:
        lines.append("运行 Python 的通道：" + ("开着" if reply.get("python") else "没开（重新运行 install，再重启 UE）"))
    return "\n".join(lines)


def _main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    if cmd == "install" and len(argv) >= 2:
        try:
            for line in install(" ".join(argv[1:]), _data_dir()):
                print(line)
        except OSError as e:
            print(e)
            return 1
        print("好了。重启 UE 编辑器（或者在 UE 输出日志里切到 Python，输入 import yuandai_body; yuandai_body.start()），"
              "日志里会出现“[远黛] 身体动作：在 UDP …… 等远黛”。")
        return 0
    if cmd == "send" and len(argv) >= 2 and argv[1] in ACTIONS:
        port = int(argv[2]) if len(argv) > 2 else DEFAULT_BODY_PORT
        secs = 14.0 if argv[1] == "idle" else 3.0        # 平时的小动作十几秒才来一次
        print(f"给 127.0.0.1:{port} 发 {argv[1]}，等 {secs:.0f} 秒…", flush=True)
        print(describe(send(argv[1], port, seconds=secs)))
        return 0
    if cmd == "gasp" and len(argv) >= 3:
        rest = list(argv[1:])
        editor = None
        if "--editor" in rest:
            i = rest.index("--editor")
            editor = rest[i + 1] if i + 1 < len(rest) else None
            del rest[i:i + 2]
        if len(rest) != 2:
            print(__doc__)
            return 2
        try:
            for line in gasp(rest[0], rest[1], _data_dir(), editor=editor):
                print(line, flush=True)
        except (OSError, ValueError) as e:
            print(e)
            return 1
        return 0
    if cmd == "py" and len(argv) >= 2:
        res = run_python(" ".join(argv[1:]), read_token(_data_dir()), timeout=60)
        print(res.get("output") or ("（没有输出）" if res.get("ok") else "出错了"))
        return 0 if res.get("ok") else 1
    print(__doc__)
    return 2


def _data_dir() -> Path:
    from . import config as cfg
    return cfg.load_settings().data_dir


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
