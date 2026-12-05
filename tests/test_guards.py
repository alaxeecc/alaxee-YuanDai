"""守门测试（顶级 Agent 方案 A 线第一层“防再犯”）：以前靠人记着的规矩，改成机器每次都查。

1. 云端迁移里有删除 / 删表 / 清空：文件开头必须写着他的原话授权（“用户：…”加上“做 / 继续 / 批准”）。
   AGENTS.md 早就这么要求，但从来只靠自觉。
2. AGENTS.md / 待复验清单里点名的文件必须真的存在：规矩指向一个不存在的文件，等于没有规矩
   （第一次跑就抓到 `docs/TRIPARTITE_REVIEW.md`——它还在 #272 里没合）。
3. 系统提示和内置工具说明的字数有基线：每次问模型都要发一遍，悄悄涨上去就是悄悄多花钱、挤掉记忆。
   要涨可以，改这里的基线，在 PR 里说清楚为什么。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "memory" / "supabase" / "migrations"

DESTRUCTIVE = re.compile(
    r"^\s*(delete\s+from|truncate\s+(table\s+)?[a-z_.]+\s*;|drop\s+(table|schema|column|function|trigger|policy|view|index|type)\b)",
    re.I | re.M)
APPROVAL_QUOTE = re.compile(r"用户[:：]")
APPROVAL_WORD = re.compile(r"做|继续|批准|同意|可以")
HEAD_LINES = 15


def _sql_code(text: str) -> str:
    """去掉注释，免得注释里提到 delete 也算。"""
    return re.sub(r"--[^\n]*", "", text)


def test_destructive_migrations_quote_his_approval_at_the_top():
    files = sorted(MIGRATIONS.glob("*.sql"))
    assert files, "没找到迁移文件（目录挪了？跟着改这里）"
    missing = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        if not DESTRUCTIVE.search(_sql_code(text)):
            continue
        head = "\n".join(line for line in text.splitlines()[:HEAD_LINES] if line.lstrip().startswith("--"))
        if not (APPROVAL_QUOTE.search(head) and APPROVAL_WORD.search(head)):
            missing.append(f.name)
    assert not missing, ("这些迁移会删东西，开头 15 行的注释里要有他的原话和授权（“用户：…… 做/继续”）："
                         + ", ".join(missing))


def test_guard_actually_catches_an_unapproved_delete(tmp_path):
    bad = "-- 清理一下\nDELETE FROM pi.memories WHERE true;\n"
    ok = "-- 清理（2026-12-05，用户：“垃圾可以清”；说“做”）\nDELETE FROM pi.memories WHERE false;\n"
    trigger_only = "CREATE TRIGGER t BEFORE TRUNCATE ON pi.x FOR EACH STATEMENT EXECUTE FUNCTION f();\n"
    assert DESTRUCTIVE.search(_sql_code(bad)) and DESTRUCTIVE.search(_sql_code(ok))
    assert not DESTRUCTIVE.search(_sql_code(trigger_only))         # “禁止清空”的触发器不是清空
    head = lambda t: "\n".join(x for x in t.splitlines()[:HEAD_LINES] if x.startswith("--"))  # noqa: E731
    assert not APPROVAL_QUOTE.search(head(bad))
    assert APPROVAL_QUOTE.search(head(ok)) and APPROVAL_WORD.search(head(ok))


# 点名了、但不在这个仓库里的：写清楚在哪、什么时候去掉
NOT_HERE = {
    "build.yml": "在公开仓库 alaxeecc/yuandai-releases 里",
}
PENDING = {
    "docs/TRIPARTITE_REVIEW.md": "#272 还没合；合了以后从这里删掉",
}
REF = re.compile(r"`([A-Za-z0-9_./-]+\.(?:md|py|sql|yml|yaml|ps1|sh|js|css|html|json|toml|txt))`")


@pytest.mark.parametrize("doc", ["AGENTS.md", "docs/REVIEW_QUEUE.md"])
def test_files_named_in_the_rules_exist(doc):
    text = (ROOT / doc).read_text(encoding="utf-8")
    missing = []
    for ref in sorted(set(REF.findall(text))):
        if ref in NOT_HERE or ref in PENDING or ref.startswith("/"):     # /openapi.json 这种是网址路径
            continue
        if (ROOT / ref).exists():
            continue
        if any(ROOT.glob(f"**/{ref}")):          # 只写了文件名（`checkup.py`）：仓库里有就算
            continue
        missing.append(ref)
    assert not missing, f"{doc} 里点名的文件不存在：{missing}（改名了就把规矩也改了）"


def test_pending_references_get_cleaned_up():
    for ref, why in PENDING.items():
        assert not (ROOT / ref).exists(), f"{ref} 已经有了（{why}）：把它从 PENDING 里删掉"


# 2026-12-05 量的：规划版系统提示模板 5195 字、内置工具说明 3801 字。留 15% 余量
PROMPT_BASELINE = {"template": 5195, "tools": 3801}
SLACK = 1.15


def test_prompt_and_tool_text_stay_under_baseline(tmp_path):
    from yuandai.agent import prompt_template
    from yuandai.config import Settings
    from yuandai.tools import ToolRegistry
    st = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    now = {"template": len(prompt_template(True)),
           "tools": len(json.dumps(ToolRegistry(st).schemas(), ensure_ascii=False))}
    over = {k: (v, PROMPT_BASELINE[k]) for k, v in now.items() if v > PROMPT_BASELINE[k] * SLACK}
    assert not over, (f"每次问模型都要发的字涨过基线 15% 了（现在, 基线）：{over}。"
                      "确实要加就改 PROMPT_BASELINE，并在 PR 里写为什么值得")
