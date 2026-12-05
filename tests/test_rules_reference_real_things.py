"""规则守门：规则文档里点名的文件/脚本/文档，必须真的存在。

为什么要有这条（2026-12-05 复审）：`AGENTS.md` 写着"见 `docs/TRIPARTITE_REVIEW.md`"，
而这份文档当时只存在于一个没合并的 Draft PR 里——规则在前、机制不在，读规则的 AI 会照着一个
不存在的东西办事。这类"规则引用了还没落地的东西"，靠人记着去核对是核对不过来的，交给测试。

做法：扫 `AGENTS.md` 和 `README.md` 里反引号包着的仓库内路径（docs/、yuandai/、tests/、
.github/、packaging/、memory/、money/、evals/ 开头），每一个都得存在。

如果引用的东西确实还没合并（比如在某个 Draft PR 里），不要删规则，登记到 PENDING：
写清是哪个 PR、为什么。登记有两道保险：
  1. 理由不能空；
  2. 文件一旦落地（路径存在了），测试会逼你把它从 PENDING 删掉——名单不会烂在那里。
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULE_DOCS = ["AGENTS.md", "README.md"]

# 规则里已经点名、但还没合并进 main 的东西：{路径: 为什么还没有（写 PR 号）}
PENDING = {
    "docs/TRIPARTITE_REVIEW.md": "PR #272（Draft）：三方协同把关板，未合并",
}

_REF = re.compile(
    r"`((?:docs|yuandai|tests|\.github|packaging|memory|money|evals)/[A-Za-z0-9_./\-]+\.[A-Za-z0-9]+)`"
)


def references(doc: str) -> list[str]:
    text = (ROOT / doc).read_text(encoding="utf-8")
    return sorted(set(_REF.findall(text)))


def test_reference_pattern_selftest():
    sample = "见 `docs/PLAN.md` 和 `tests/test_x.py`；`not/a/known/prefix.md` 与 `docs/noext` 不算。"
    assert _REF.findall(sample) == ["docs/PLAN.md", "tests/test_x.py"]


def test_rule_docs_exist():
    for doc in RULE_DOCS:
        assert (ROOT / doc).exists(), f"{doc} 不存在"


def test_every_referenced_path_exists_or_is_pending():
    missing = []
    for doc in RULE_DOCS:
        for ref in references(doc):
            if not (ROOT / ref).exists() and ref not in PENDING:
                missing.append(f"{doc} → {ref}")
    assert not missing, (
        "规则文档里点名了这些文件，但仓库里没有：\n  " + "\n  ".join(missing)
        + "\n要么补上文件，要么改规则；确实是还没合并的 PR，就登记到本文件的 PENDING（写清 PR 号）。"
    )


def test_pending_entries_are_honest():
    for ref, why in PENDING.items():
        assert why.strip(), f"PENDING 里的 {ref} 没写理由"
        assert not (ROOT / ref).exists(), f"{ref} 已经落地了，请从 PENDING 删掉"
        referenced = any(ref in references(doc) for doc in RULE_DOCS)
        assert referenced, f"{ref} 已经没有规则在引用它，请从 PENDING 删掉"
