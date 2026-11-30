"""他装的技能里，已知有问题、又有更好替代的：启动时替他收起来（放进“已删除”，随时能在 设置 → 能力 → Skills 恢复）。

他说（2026-11-30）：技能有问题尽量不要让他自己改；不是非要不可的，没必要用就直接拿掉。
- 用了 akshare 已经改名 / 删掉的接口（`stock_zh_a_hist(`、`stock_zh_a_daily(`）的：脚本一跑就报错 → 换成项目自带的 a-stock；
- 要小板羊（xiaobenyang.com）付费 Key、又没填 Key 的股票接口：没 Key 用不了，和 a-stock 重复。

每个技能（按内容指纹）只处理一次：他恢复了就不再动它。
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .skills import SkillLibrary

STATE = "skill-fixes.json"
TEXT_EXT = {".md", ".py", ".txt", ".json", ".yaml", ".yml", ".toml", ".env", ".cfg", ".ini", ".sh", ".bat", ".ps1"}
MAX_READ = 400_000

# 被 akshare 改名 / 删掉的函数（他电脑上的 akshare 1.20.46 起：stock_zh_a_hist → stock_zh_a_hist_em）
GONE_AKSHARE = re.compile(r"\bak(?:share)?\.(stock_zh_a_hist|stock_zh_a_daily)\s*\(")
PAID_KEY = re.compile(r"XBY_APIKEY|xiaobenyang\.com", re.I)
KEY_SET = re.compile(r"^\s*XBY_APIKEY\s*=\s*['\"]?[A-Za-z0-9_\-]{8,}", re.M)


def _texts(folder: Path) -> str:
    out, total = [], 0
    for p in sorted(folder.rglob("*")):
        if not p.is_file() or (p.suffix.lower() not in TEXT_EXT and p.name != ".env"):
            continue
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        out.append(t)
        total += len(t)
        if total > MAX_READ:
            break
    return "\n".join(out)


def problem(folder: Path, environ=None) -> str:
    """这个技能有什么已知问题（给他看的一句话）；没有返回空。"""
    env = os.environ if environ is None else environ
    text = _texts(folder)
    m = GONE_AKSHARE.search(text)
    if m:
        return (f"脚本用的 akshare 接口 {m.group(1)} 已经改名（新版叫 {m.group(1)}_em），一跑就报错；"
                "已换成项目自带的 a-stock（同样免费、不用 Key，还能选股、回测）")
    if PAID_KEY.search(text) and not str(env.get("XBY_APIKEY") or "").strip() and not KEY_SET.search(text):
        return ("要先在小板羊（xiaobenyang.com）注册、拿付费的 XBY_APIKEY 才能用，没填 Key；"
                "项目自带的 a-stock 免费、能做同样的事")
    return ""


def apply(library: SkillLibrary, data_dir: Path, environ=None) -> list[dict]:
    """把有已知问题的用户技能收进“已删除”（能恢复）。返回这次处理了哪些：[{name, note}]。
    项目自带的 a-stock 不在时（比如测试里不带自带技能）什么都不做——没有替代的就不拿掉。"""
    if library.get("a-stock") is None and not (library.builtin_dir and (library.builtin_dir / "a-stock" / "SKILL.md").is_file()):
        return []
    path = data_dir / STATE
    try:
        done = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(done, dict):
            done = {}
    except (OSError, ValueError):
        done = {}
    from .skills import folder_fingerprint
    fixed: list[dict] = []
    for s in list(library.skills.values()):
        if s.source != "user" or s.name == "a-stock":
            continue
        try:
            fp = folder_fingerprint(s.path)
        except OSError:
            continue
        if done.get(s.name) == fp:
            continue                                   # 处理过这一份（他又恢复了）：不再动
        note = problem(s.path, environ)
        if not note:
            continue
        try:
            library.remove(s.name, note=note)
        except (KeyError, ValueError, OSError):
            continue
        done[s.name] = fp
        fixed.append({"name": s.name, "note": note, "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    if fixed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(done, ensure_ascii=False, indent=2), encoding="utf-8")
    return fixed
