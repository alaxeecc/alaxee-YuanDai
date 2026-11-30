"""他装的技能有已知问题时远黛替他拿掉（能恢复）；她跑命令时 python 用的是远黛自己的 Python。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from yuandai import skill_fixes
from yuandai.skills import SkillLibrary
from yuandai.tools import command_env

ROOT = Path(__file__).resolve().parent.parent


def _skill(root: Path, name: str, body: str, files: dict[str, str] | None = None) -> None:
    d = root / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: 测试用的 {name}\n---\n\n{body}\n", encoding="utf-8")
    for rel, text in (files or {}).items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_text(text, encoding="utf-8")


def _lib(tmp_path: Path) -> SkillLibrary:
    return SkillLibrary(ROOT / "skills", tmp_path / "skills", tmp_path / "skills-state.json", external_dirs=[])


def test_broken_and_paid_stock_skills_are_put_away_and_can_be_restored(tmp_path):
    _skill(tmp_path / "skills", "stock-technical-indicator", "# 股票技术指标\n运行 scripts/get.py",
           {"scripts/get.py": "import akshare as ak\ndf = ak.stock_zh_a_hist(symbol=code, period='daily')\n"})
    _skill(tmp_path / "skills", "股票数据接口服务", "必须配置 XBY_APIKEY，获取：https://xiaobenyang.com")
    _skill(tmp_path / "skills", "xlsx", "处理表格", {"recalc.py": "print('ok')"})
    lib = _lib(tmp_path)
    fixed = skill_fixes.apply(lib, tmp_path, environ={})
    assert {f["name"] for f in fixed} == {"stock-technical-indicator", "股票数据接口服务"}
    assert lib.get("xlsx") and lib.get("a-stock").source == "builtin"
    assert lib.get("stock-technical-indicator") is None and lib.get("股票数据接口服务") is None
    removed = {r["name"]: r for r in lib.removed()}
    assert "stock_zh_a_hist_em" in removed["stock-technical-indicator"]["note"]
    assert "a-stock" in removed["股票数据接口服务"]["note"]
    # 他恢复了：不再拿掉
    lib.restore("stock-technical-indicator", removed["stock-technical-indicator"]["id"])
    assert skill_fixes.apply(lib, tmp_path, environ={}) == []
    assert lib.get("stock-technical-indicator") is not None


def test_paid_skill_with_a_key_is_kept(tmp_path):
    _skill(tmp_path / "skills", "股票数据接口服务", "必须配置 XBY_APIKEY")
    lib = _lib(tmp_path)
    assert skill_fixes.apply(lib, tmp_path, environ={"XBY_APIKEY": "abcdefgh1234"}) == []
    assert lib.get("股票数据接口服务") is not None


def test_nothing_is_removed_without_the_replacement(tmp_path):
    _skill(tmp_path / "skills", "old-stock", "x", {"a.py": "ak.stock_zh_a_hist(symbol='1')"})
    lib = SkillLibrary(None, tmp_path / "skills", tmp_path / "skills-state.json", external_dirs=[])
    assert skill_fixes.apply(lib, tmp_path, environ={}) == []


def test_commands_find_her_own_python_first():
    env = command_env()
    first = env.get("PATH", "").split(os.pathsep)[0]
    assert os.path.normcase(first) == os.path.normcase(str(Path(sys.executable).resolve().parent))
    assert env["PYTHONIOENCODING"] == "utf-8" and command_env(PYTHONUNBUFFERED="1")["PYTHONUNBUFFERED"] == "1"
    again = command_env()["PATH"].split(os.pathsep)
    assert again.count(first) == 1
