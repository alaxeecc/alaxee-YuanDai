"""合并前门禁与发布流水线钉版守门（D 窗口：工程质量）。

守住三件事：
1. pre-merge-gate.yml 的 paths 含 .gitignore（改忽略规则也要触发门禁）；
2. 门禁清单包含本轮新增的离线守门测试（删了或改名会在这里红）；
3. packaging/windows/release-workflow.yml 的每一条 uses: 都钉到 40 位提交号，
   且与 pre-merge-gate.yml 同一提交、保留版本注释（防 tag 漂移/供应链替换）。

纯读文本，不联网、不解析 YAML。
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / ".github" / "workflows" / "pre-merge-gate.yml"
RELEASE = ROOT / "packaging" / "windows" / "release-workflow.yml"

SHA = re.compile(r"^[0-9a-f]{40}$")
USES = re.compile(r"uses:[ \t]*([^\s#]+)(?:[ \t]*#[ \t]*(.*))?$", re.M)

REQUIRED_GATE_TESTS = [
    "tests/test_gitignore_hygiene.py",
    "tests/test_packaging.py",
    "tests/test_exam_gate.py",
    "tests/test_release_notes.py",
    "tests/test_release_updates.py",
    "tests/test_workflow_pins.py",
]

PINNED = {
    "actions/checkout": "11bd71901bbe5b1630ceea73d27597364c9af683",
    "actions/setup-python": "a26af69be951a213d495a4c3e4e4022e16d87065",
}
VERSIONS = {
    "actions/checkout": "v4.2.2",
    "actions/setup-python": "v5.6.0",
}


def test_gate_paths_include_gitignore():
    text = GATE.read_text(encoding="utf-8")
    m = re.search(r"paths:\s*#[^\n]*\n((?:\s*- .+\n)+)", text)
    assert m, "pre-merge-gate 失去 paths: 限定"
    paths = [q.strip("'\"") for q in re.findall(r"- ([^#\s]+)", m.group(1))]
    assert ".gitignore" in paths, "门禁 paths 没包含 .gitignore"
    for p in paths:
        assert list(ROOT.glob(p)), f"路径限定 {p} 匹配不到任何东西"


def test_gate_lists_new_offline_tests():
    text = GATE.read_text(encoding="utf-8")
    listed = set(re.findall(r"(tests/test_[A-Za-z0-9_]+\.py)", text))
    missing = [t for t in REQUIRED_GATE_TESTS if t not in listed]
    assert not missing, "门禁清单漏了这些离线守门测试：" + ", ".join(missing)
    for t in REQUIRED_GATE_TESTS:
        assert (ROOT / t).is_file(), f"门禁清单里的 {t} 不存在"


def test_release_workflow_actions_are_pinned_to_commits():
    text = RELEASE.read_text(encoding="utf-8")
    uses = USES.findall(text)
    assert len(uses) >= 3, f"release-workflow 的 uses: 数量异常：{len(uses)}"
    for ref, comment in uses:
        assert "@" in ref, f"uses 没有版本：{ref}"
        action, version = ref.rsplit("@", 1)
        assert SHA.match(version), f"{action} 没钉到 40 位提交号：{ref}"
        assert action in PINNED, f"未知动作（需先登记钉版）：{action}"
        assert version == PINNED[action], f"{action} 的提交号和门禁不一致：{version}"
        assert VERSIONS[action] in (comment or ""), f"{action} 缺版本注释 # {VERSIONS[action]}"


def test_gate_and_release_pin_the_same_actions():
    gate_text = GATE.read_text(encoding="utf-8")
    for ref, _ in USES.findall(RELEASE.read_text(encoding="utf-8")):
        assert f"uses: {ref}" in gate_text, f"release-workflow 的 {ref} 未与门禁钉版一致"
