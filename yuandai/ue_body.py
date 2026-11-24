"""远黛的身体动作：把 UE 那边的接收脚本装进 UE 项目，以及不开远黛也能测试的小工具。

  python -m yuandai.ue_body install <UE 项目目录或 .uproject>   装（复制到 Content/Python，UE 启动时自动运行）
  python -m yuandai.ue_body send <动作> [端口]                    不开远黛，直接让 UE 里的她做一个动作并看 UE 回的情况
                                                                  动作：wave laugh shy pout lean_in greet think talk idle

UE 那边的脚本是 yuandai/assets/ue/yuandai_body.py，怎么分类动画、要接什么节点见它开头的说明和 docs/UE5.md。
"""
from __future__ import annotations

import json
import shutil
import socket
import sys
import time
import uuid
from pathlib import Path

from .face import DEFAULT_BODY_PORT

SCRIPT = Path(__file__).parent / "assets" / "ue" / "yuandai_body.py"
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


def install(path: str | Path) -> list[str]:
    """复制脚本、在 init_unreal.py 里加启动（加过就不再加）。返回做了什么（给人看）。"""
    proj = find_project(path)
    py = proj / "Content" / "Python"
    py.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SCRIPT, py / "yuandai_body.py")
    done = [f"复制了 {py / 'yuandai_body.py'}"]
    init = py / "init_unreal.py"
    old = init.read_text(encoding="utf-8") if init.exists() else ""
    if MARK in old:
        done.append(f"{init} 里已经有启动的那几行，没改")
    else:
        init.write_text((old.rstrip() + "\n\n" if old.strip() else "") + INIT_BLOCK, encoding="utf-8")
        done.append(f"在 {init} 里加了启动的那几行")
    return done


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
    return "\n".join(lines)


def _main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    if cmd == "install" and len(argv) >= 2:
        try:
            for line in install(" ".join(argv[1:])):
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
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
