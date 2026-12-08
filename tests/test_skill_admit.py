# -*- coding: utf-8 -*-
"""⑥-2 带附带文件的技能：沙箱自测过了才准进 data/skills/（12-09）。

EVOLVE_ROADMAP ⑥ 第 2 步「只在沙箱里自测：她自己出的带脚本技能，先在临时文件夹里
跑通 + 回归不变差，才准进 data/skills/」的第 1 层：程序能查的先查死——
路径/大小/后缀合规、.py 编译过、evals/evals.json 结构对（load_evals），
检查在归档之前（没过旧版原样不动），没过的那份留在 data/sandbox/skill-admit 对着改。
第 2 层（真跑 evals + 回归对比）还没做，文档里记着。
"""
from __future__ import annotations

import pytest

from yuandai.skills import SkillLibrary

GOOD_PY = "def main():\n    return 1\n"
BAD_PY = "def main(:\n    return 1\n"                      # 语法错
EVALS_OK = '{"evals": [{"id": "t1", "prompt": "问一句", "assertions": ["答了"]}]}'


@pytest.fixture
def lib(tmp_path):
    return SkillLibrary(None, tmp_path / "data" / "skills", tmp_path / "data" / "skills-state.json")


def _stage(lib, name):
    return lib.user_dir.parent / "sandbox" / "skill-admit" / name


def test_scripts_admitted_after_sandbox_check(lib):
    s = lib.save_new("csv-tidy", "整理 CSV", "1. 看列", files={"scripts/run.py": GOOD_PY})
    assert (s.path / "scripts" / "run.py").read_text(encoding="utf-8") == GOOD_PY
    assert "scripts/run.py" in s.files() and s.needs_shell()
    assert not _stage(lib, "csv-tidy").exists()           # 过了：暂存清掉


def test_broken_script_rejected_old_version_intact(lib):
    lib.save_new("tea-notes", "记录喝茶", "第一版", files={"scripts/run.py": GOOD_PY})
    with pytest.raises(ValueError) as e:
        lib.save_new("tea-notes", "记录喝茶", "第二版", files={"scripts/run.py": BAD_PY})
    assert "编译不过" in str(e.value)
    s = lib.get("tea-notes")
    assert "第一版" in s.body()                            # 旧版原样（检查在归档之前）
    assert (s.path / "scripts" / "run.py").read_text(encoding="utf-8") == GOOD_PY
    assert lib.history("tea-notes") == []                 # 失败没在历史里留痕
    assert _stage(lib, "tea-notes").is_dir()              # 没过的那份留在沙箱里对着改
    assert (_stage(lib, "tea-notes") / "scripts" / "run.py").read_text(encoding="utf-8") == BAD_PY


def test_bad_paths_and_shapes_rejected(lib):
    cases = [
        ({"../evil.py": "x"}, "相对路径"),
        ({"scripts/notes.txt": "x"}, "能执行的脚本"),
        ({"run.py": "x"}, "只能放在"),
        ({"evals/other.json": "{}"}, "evals.json"),
        ({"scripts/empty.py": "   "}, "非空"),
        ({"scripts/big.py": "x" * 200_001}, "太长"),
        ("not-a-dict", "键值对"),
    ]
    for files, msg in cases:
        with pytest.raises(ValueError) as e:
            lib.save_new("x-skill", "d", "i", files=files)
        assert msg in str(e.value), (files, e.value)
    assert not (lib.user_dir / "x-skill").exists()        # 一条都没入库


def test_evals_structure_gate(lib):
    ok = lib.save_new("q-ask", "d", "i", files={"evals/evals.json": EVALS_OK})
    assert "evals/evals.json" in ok.files()
    with pytest.raises(ValueError) as e:
        lib.save_new("q-bad", "d", "i", files={"evals/evals.json": '{"evals": []}'})
    assert "没有 evals 列表" in str(e.value)
    with pytest.raises(ValueError) as e:
        lib.save_new("q-syntax", "d", "i", files={"evals/evals.json": "{oops"})
    assert "不是合法的 JSON" in str(e.value)


def test_evals_referenced_files_must_come_along(lib):
    need = '{"evals": [{"prompt": "p", "files": ["references/data.csv"], "assertions": ["a"]}]}'   # noqa: E501
    with pytest.raises(ValueError) as e:
        lib.save_new("q-miss", "d", "i", files={"evals/evals.json": need})
    assert "不在技能文件夹里" in str(e.value)                # 引用的文件没一起给 → 拦
    s = lib.save_new("q-full", "d", "i",
                     files={"evals/evals.json": need, "references/data.csv": "a,b\n1,2\n"})
    assert "references/data.csv" in s.files() and "evals/evals.json" in s.files()


def test_plain_text_skill_creates_no_staging(lib):
    lib.save_new("plain", "d", "i")
    assert not (lib.user_dir.parent / "sandbox" / "skill-admit").exists()


class _Reg:
    def __init__(self):
        self.tools = {}
        self.providers = []

    def register(self, t):
        self.tools[t.name] = t

    def add_provider(self, fn):
        self.providers.append(fn)


def test_tool_wrapper_messages(lib):
    from yuandai.skills import register_skill_tools
    reg = _Reg()
    register_skill_tools(reg, lib)
    fn = reg.tools["save_skill"].fn
    bad = fn(name="my-skill", description="d", instructions="i", files={"scripts/run.py": BAD_PY})
    assert bad.startswith("错误：") and "编译不过" in bad
    good = fn(name="my-skill2", description="d", instructions="i", files={"scripts/run.py": GOOD_PY})
    assert "沙箱自测" in good and "带脚本的技能" in good
    plain = fn(name="my-skill3", description="d", instructions="i")
    assert plain.startswith("已保存") and "沙箱自测" not in plain
