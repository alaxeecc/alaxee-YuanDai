"""回答里的路径、文件卡片（12-07 他：“给个路径还得自己复制去找”、“整个文件内容铺在聊天里”）。
点路径 / 卡片 → 打开它，或者在文件夹里显示（选中它）；只开真有的文件，程序、脚本只在文件夹里显示、不直接运行
（回答里的路径是模型写的，不能点一下就跑一个程序）。她这一句写出来的文件 → 卡片（agent.RunResult.files）。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

# 点了这些只在文件夹里显示、不直接运行（回答里的路径是模型写的，不能点一下就跑一个程序）
RUNNABLE = {".exe", ".bat", ".cmd", ".com", ".msi", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".scr", ".pif",
            ".lnk", ".reg", ".hta", ".cpl", ".jar", ".py", ".pyw", ".sh", ".appref-ms", ".url", ".inf", ".msc", ".gadget"}


class OpenPathIn(BaseModel):
    path: str
    reveal: bool = False


def launch_default(argv_or_path, folder: bool = False) -> None:
    """打开文件 / 文件夹（Windows 用默认程序；访达 / 桌面环境同理）。测试里换掉。"""
    if isinstance(argv_or_path, list):
        if (sys.platform == "win32" and len(argv_or_path) == 2
                and str(argv_or_path[0]).lower().startswith("explorer")
                and str(argv_or_path[1]).lower().startswith("/select,")):
            # explorer 的 /select 必须引号紧跟逗号：/select,"C:\带空格的\文件"。
            # list2cmdline 会把整个 /select,… token 连引号包起来（"/select,C:\a b\c"），
            # explorer 解析不了 → 退回打开“文档”（12-08 他截图：项目文件夹
            # “2026-12-08 股票小资金门槛”点“在文件夹里显示”开出来是文档）。
            target = str(argv_or_path[1])[len("/select,"):]
            subprocess.Popen(f'explorer /select,"{target}"',
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # noqa: S603
            return
        subprocess.Popen(argv_or_path, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # noqa: S603
        return
    if sys.platform == "win32":
        os.startfile(argv_or_path)  # type: ignore[attr-defined]  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(argv_or_path)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # noqa: S603,S607
    else:
        subprocess.Popen(["xdg-open", str(argv_or_path)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # noqa: S603,S607


def open_path(raw: str, work_dir: Path | None, reveal: bool = False, launch=None) -> dict:
    """他点了回答里的路径 / 文件卡片：打开它，或者在文件夹里显示（选中它）。
    相对路径按她的工作区算。程序、脚本只在文件夹里显示，不直接运行。"""
    launch = launch or launch_default
    text = str(raw or "").strip().strip("`\"'“”‘’").strip()
    if not text:
        raise HTTPException(400, "没有路径")
    p = Path(os.path.expandvars(os.path.expanduser(text)))
    if not p.is_absolute() and work_dir is not None:
        p = Path(work_dir) / p
    try:
        p = p.resolve()
    except OSError:
        pass
    if not p.exists():
        raise HTTPException(404, f"找不到 {p}（可能被移动或删掉了）")
    runnable = p.is_file() and p.suffix.lower() in RUNNABLE
    if reveal or runnable:
        if sys.platform == "win32":
            launch(["explorer", f"/select,{p}"])
        elif sys.platform == "darwin":
            launch(["open", "-R", str(p)])
        else:
            launch(p.parent if p.is_file() else p, folder=True)
        return {"ok": True, "path": str(p), "revealed": True,
                **({"why": "这是程序 / 脚本，只在文件夹里显示，不直接运行"} if runnable and not reveal else {})}
    launch(p, folder=p.is_dir())
    return {"ok": True, "path": str(p), "revealed": False}


def cards(paths: list[str]) -> list[dict]:
    """她这一句写出来的文件 → 回答下面的文件卡片（名字、在哪个文件夹、多大）。已经不在了的不给。"""
    out = []
    for raw in paths[:12]:
        p = Path(raw)
        try:
            size = p.stat().st_size
        except OSError:
            continue
        out.append({"path": str(p), "name": p.name, "folder": str(p.parent), "size": size, "ext": p.suffix.lower().lstrip(".")})
    return out


def build(st) -> APIRouter:
    router = APIRouter()

    @router.post("/api/open-path")
    def open_path_api(body: OpenPathIn):
        try:
            return open_path(body.path, st.settings.working_dir, body.reveal)
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001 — 打不开：告诉他路径，他自己去
            raise HTTPException(500, f"没打开：{e}") from e

    return router
