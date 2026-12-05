"""迁移守门：会真的删数据的 SQL，必须有人明说"我批准"，不能悄悄混进去。

为什么要有这条（2026-12-05 复审）：记忆表原本靠触发器保证"任何角色都删不掉"（`pi.refuse_delete`），
12-05 加了 `memory_purge` 以后，删除变成了"设置一个会话变量就放行"。那是你明确决定的，没问题；
问题是**以后再有人（或哪个 AI）在迁移里写 `DELETE FROM` / `DROP TABLE`，没有任何东西会拦一下**。
这条测试就是那一下：新迁移里出现会删数据的语句，必须在文件里写一行

    -- destructive-approved: <为什么要删、谁批准的>

否则测试失败。这行注释本身会留在历史里，以后复盘能找到是谁在什么理由下批准的。

什么算"会删数据"：`DELETE FROM`、`DROP TABLE`、`DROP COLUMN`、`DROP SCHEMA`、`TRUNCATE <表>` 语句。
**不算**：`CREATE TRIGGER ... BEFORE TRUNCATE`（这是保护，不是删除）、`REVOKE/GRANT`（改权限）、
注释和字符串里提到这些词。

已经在线上的两个迁移（记忆清理函数）按"存量"放行，见 GRANDFATHERED；以后别往里加。
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

MIGRATIONS = Path(__file__).resolve().parents[1] / "memory" / "supabase" / "migrations"

# 存量：12-05 已经按你的决定上线的记忆清理函数（里面的 DELETE FROM 就是 purge 本身）。
# 不要往这里加新文件——新迁移请写 `-- destructive-approved: ...`。
GRANDFATHERED = {
    "20261205090000_pi_memory_purge.sql": "记忆清理函数（12-05 他：垃圾记忆可以真的清掉）",
    "20261205140000_pi_memory_newest.sql": "同一个清理函数的重定义（12-05）",
}

APPROVAL = re.compile(r"(?im)^\s*--\s*destructive-approved:\s*(\S.*)$")

_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"--[^\n]*")
_STRING = re.compile(r"'(?:[^']|'')*'")
# 保护/权限类语句整条去掉再判断：触发器定义里的 "BEFORE TRUNCATE"、REVOKE ... TRUNCATE 都不是删除
_NOT_DESTRUCTIVE = [
    re.compile(r"(?is)\bCREATE\s+(?:OR\s+REPLACE\s+)?TRIGGER\b.*?;"),
    re.compile(r"(?is)\bREVOKE\b.*?;"),
    re.compile(r"(?is)\bGRANT\b.*?;"),
]
_DESTRUCTIVE = re.compile(
    r"(?is)\b(DELETE\s+FROM|DROP\s+TABLE|DROP\s+COLUMN|DROP\s+SCHEMA|TRUNCATE\s+(?:TABLE\s+)?[A-Za-z_\"])"
)


def destructive_statements(sql: str) -> list[str]:
    """SQL 里会删数据的语句（归一成大写的关键字，去重排序）。"""
    text = _BLOCK_COMMENT.sub(" ", sql)
    text = _LINE_COMMENT.sub(" ", text)
    text = _STRING.sub("''", text)
    for pat in _NOT_DESTRUCTIVE:
        text = pat.sub(" ", text)
    found = set()
    for m in _DESTRUCTIVE.finditer(text):
        kw = re.sub(r"\s+", " ", m.group(1)).upper()
        # TRUNCATE 的匹配里带了表名的第一个字符（用来和 "BEFORE TRUNCATE" 这类写法区分），只留关键字
        found.add("TRUNCATE" if kw.startswith("TRUNCATE") else kw)
    return sorted(found)


# ── 检测器本身的自检（检测器坏了，守门就是摆设）──────────────────────────────

@pytest.mark.parametrize("sql, expected", [
    ("DELETE FROM pi.memories WHERE owner = uid;", ["DELETE FROM"]),
    ("delete\n  from pi.memories;", ["DELETE FROM"]),
    ("ALTER TABLE pi.memories DROP COLUMN body;", ["DROP COLUMN"]),
    ("DROP TABLE pi.old_stuff;", ["DROP TABLE"]),
    ("DROP SCHEMA pi CASCADE;", ["DROP SCHEMA"]),
    ("TRUNCATE pi.tasks;", ["TRUNCATE"]),
    ("TRUNCATE TABLE pi.tasks;", ["TRUNCATE"]),
    # 不算
    ("CREATE TRIGGER keep BEFORE DELETE OR TRUNCATE ON pi.t FOR EACH STATEMENT EXECUTE FUNCTION f();", []),
    ("REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON pi.t FROM anon;", []),
    ("GRANT SELECT ON pi.t TO authenticated;", []),
    ("-- DELETE FROM pi.memories;  只是注释", []),
    ("/* DROP TABLE pi.x; */ SELECT 1;", []),
    ("RAISE EXCEPTION 'cannot DELETE FROM here';", []),
    ("DROP FUNCTION IF EXISTS pi.old_fn();", []),       # 换函数不丢数据
    ("DROP TRIGGER IF EXISTS t ON pi.x;", []),
])
def test_detector(sql, expected):
    assert destructive_statements(sql) == expected


def test_detector_still_sees_delete_inside_function_body():
    sql = "CREATE FUNCTION pi.f() RETURNS void AS $$\nBEGIN\n  DELETE FROM pi.memories WHERE true;\nEND;\n$$ LANGUAGE plpgsql;"
    assert destructive_statements(sql) == ["DELETE FROM"]


# ── 对真实迁移的守门 ───────────────────────────────────────────────────────────

def _migrations() -> list[Path]:
    return sorted(MIGRATIONS.glob("*.sql"))


def test_migrations_exist():
    assert _migrations(), f"没找到迁移文件：{MIGRATIONS}"


@pytest.mark.parametrize("path", _migrations(), ids=lambda p: p.name)
def test_destructive_sql_is_approved_or_grandfathered(path: Path):
    sql = path.read_text(encoding="utf-8")
    found = destructive_statements(sql)
    if not found or path.name in GRANDFATHERED:
        return
    approved = APPROVAL.search(sql)
    assert approved, (
        f"{path.name} 里有会删数据的语句 {found}，但没有批准记录。\n"
        "如果这是有意的，在文件里加一行：\n"
        "    -- destructive-approved: <为什么要删、谁批准的>\n"
        "（改云端、碰数据的迁移按规则要他说“做”；这行注释就是那句“做”的存档。）"
    )


def test_grandfather_list_is_not_stale():
    """存量名单不许烂掉：文件没了、或已经不含删除语句，就该从名单里删。"""
    for name in GRANDFATHERED:
        path = MIGRATIONS / name
        assert path.exists(), f"{name} 已不存在，请从 GRANDFATHERED 删掉"
        assert destructive_statements(path.read_text(encoding="utf-8")), (
            f"{name} 已不含删除语句，请从 GRANDFATHERED 删掉"
        )


def test_approval_comment_needs_a_reason():
    assert APPROVAL.search("-- destructive-approved: 清理 12 月的测试数据，他 12-06 说做")
    assert not APPROVAL.search("-- destructive-approved:")
    assert not APPROVAL.search("-- destructive-approved:   ")
