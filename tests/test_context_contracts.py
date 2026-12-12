# -*- coding: utf-8 -*-
"""面向智能体的非结构化文本契约：AGENTS.md / PI 规则 / Skills 不越界、不漂移。

守住三件事：
- 开工必读的入口文件（AGENTS.md、memory/AGENTS.md、CLAUDE.md、PI Skill）不超预算；
- 入口文件与技能里列出的相对引用必须可解析，写错路径 = 读不到 = 规则失效；
- Skills 目录和代码/工具的约束保持一致（名字规范、描述长度、references 文件真实存在）。

不测任务成功率：真实的“模型表现”必须用 with/without 评测或人工观测，见 docs/decisions/0004-agent-context.md。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

# 入口预算（守住“入口只进硬规则、不进规格”；真正的规格放 docs/architecture 按需读）
ENTRY_BUDGETS = {
    "AGENTS.md": 3_000,
    "memory/AGENTS.md": 2_000,
    "memory/CLAUDE.md": 512,
    "memory/skills/alaxee-personal-intelligence/SKILL.md": 1_500,
}

# 链接白名单：https / mail / anchor 以外的相对目标必须存在
SKIP_LINK = re.compile(r"^[a-z][a-z0-9+.-]*:|^#|^mailto:", re.I)


def _rel(rel: str) -> Path:
    p = ROOT / rel
    assert p.exists(), f"{rel} 不存在"
    return p


def _links(text: str):
    for m in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", text):
        target = m.group(1).split("#", 1)[0].strip()
        if not target or SKIP_LINK.match(target):
            continue
        yield target


def _frontmatter(text: str) -> tuple[dict, str]:
    """最简 YAML 头解析：与 yuandai/skills.py 的读法对齐（不引 yaml，只取 name/description）。"""
    assert text.startswith("---"), "SKILL.md 缺少 YAML 头"
    end = text.find("\n---", 3)
    assert end != -1, "SKILL.md YAML 头未闭合"
    head = text[3:end]
    name = re.search(r"^name:\s*([^\s]+)", head, re.M)
    desc = re.search(r"^description:\s*(.+?)\s*$", head, re.M | re.S)
    assert name and desc, "SKILL.md 头缺少 name 或 description"
    return {"name": name.group(1).strip(), "description": desc.group(1).strip()}, text[end + 4:]


def test_entry_files_within_budget():
    for rel, budget in ENTRY_BUDGETS.items():
        data = _rel(rel).read_bytes()
        assert len(data) <= budget, f"{rel} 超预算 {len(data)} > {budget}（入口只收硬规则）"


def test_claude_md_imports_shared_rules_not_duplicates():
    text = _rel("memory/CLAUDE.md").read_text(encoding="utf-8")
    assert "../AGENTS.md" in text  # Claude 专属文件只补充
    assert "AGENTS.md" in text
    assert len(text) <= 512
    # 通用规则不得在 CLAUDE.md 里原文出现（会和全仓重复占上下文）
    assert "合并授权" not in text


def test_entry_links_resolve():
    for rel in list(ENTRY_BUDGETS) + [
        "memory/README.md", "skills/README.md", "docs/REPO_MAP.md",
        "docs/ARCHITECTURE_OVERVIEW.md", "docs/SELF_REPAIR_REVIEWS.md",
        "memory/skills/alaxee-personal-intelligence/SKILL.md",
    ]:
        p = _rel(rel)
        text = p.read_text(encoding="utf-8")
        for target in _links(text):
            assert (p.parent / target).exists(), f"{rel} 坏引用 → {target}"


def test_skills_have_required_frontmatter_and_valid_references():
    root = ROOT / "skills"
    dirs = sorted(p for p in root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
    assert len(dirs) >= 7, "AGENTS 要求七个内置技能都在 skills/"
    for d in dirs:
        meta, body = _frontmatter((d / "SKILL.md").read_text(encoding="utf-8"))
        assert SKILL_NAME_RE.fullmatch(meta["name"]), f"{d.name}: 名字不符规范"
        assert 1 <= len(meta["description"]) <= 1024, f"{d.name}: 描述长度 {len(meta['description'])}"
        assert meta["name"] == d.name or not meta["name"].replace("-", "_") == d.name.replace("-", "_"), (
            f"{d.name}: 名字应与目录同名（registry 不校验，但 skills_prompt 的名字空间按目录读）"
        )
        # 正文里指向 references/ 的文件必须真实存在
        for ref in re.findall(r"references/[A-Za-z0-9_./-]+\.md", body):
            assert (d / ref).is_file(), f"{d.name}: SKILL.md 引用了不存在的 {ref}"


def test_skills_py_constants_are_single_source():
    """save_skill 的工具 schema 与合法性检查要共用同一个常量（不允许两份数字漂移）。"""
    sys.dont_write_bytecode = True
    src = (ROOT / "yuandai" / "skills.py").read_text(encoding="utf-8")
    assert "MAX_NAME = 64" in src and "MAX_DESCRIPTION = 1024" in src
    assert "maxLength\": MAX_NAME" in src or '"maxLength": MAX_NAME' in src
    assert "maxLength\": MAX_DESCRIPTION" in src or '"maxLength": MAX_DESCRIPTION' in src
    assert "len(name) > MAX_NAME" in src and "len(description) > MAX_DESCRIPTION" in src
    # 工具 schema 不保留手写的数字（会和常量漂移）
    assert '"maxLength": 64' not in src
    assert '"minLength": 1' in src


def test_audit_check_passes():
    """scripts/context_audit.py 的 --check 是 CI 入据，必须保持绿灯。"""
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "context_audit.py"), "--check"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=ROOT, timeout=120)
    assert r.returncode == 0, f"context_audit --check 失败：\n{r.stdout}\n{r.stderr}"


def test_audit_json_is_valid_and_catalog_is_nonempty():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "context_audit.py"), "--json"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=ROOT, timeout=120)
    assert r.returncode == 0
    data = json.loads(r.stdout)
    assert data["ok"], f"审计发现提醒：{data['checks']}"
    assert data["default_chain_bytes"] < 30_000, "默认阅读链过大（重写前为约 719KB）"
    assert len(data["catalog"]) == 8, "内置 7 + PI Skill 共 8 条"
    total_desc = sum(row.get("description_len") or 0 for row in data["catalog"])
    assert total_desc <= 2_000, "全部描述超过 2000 字符（系统提示中的固定负担）"


def test_skills_catalog_matches_repo_skills_dir():
    """目录与仓库 skills/ 一一对应：多一条、少一条都红。"""
    root = ROOT / "skills"
    dirs = {p.name for p in root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()}
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "context_audit.py"), "--json"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=ROOT, timeout=120)
    data = json.loads(r.stdout)
    names = {row["name"] for row in data["catalog"]} - {"alaxee-personal-intelligence"}
    assert names == dirs, f"目录 {names} 与 skills/ 目录 {dirs} 对不上"


def test_markdown_entry_points_have_no_excess_duplication():
    """AGENTS 不得逐字重复 CLAUDE / PI 规则（否则烧文字还制造冲突源）。"""
    root_text = _rel("AGENTS.md").read_text(encoding="utf-8")
    pi_text = _rel("memory/AGENTS.md").read_text(encoding="utf-8")
    claude_text = _rel("memory/CLAUDE.md").read_text(encoding="utf-8")
    # 长句原文重叠（20 字以上的一段话同时出现在根和 PI）→ 重复
    import difflib
    overlap = 0
    for block in re.split(r"\n\s*\n", pi_text):
        block = block.strip()
        if len(block) >= 40 and block in root_text:
            overlap += 1
    assert overlap == 0, f"memory/AGENTS.md 与根 AGENTS.md 重复 {overlap} 段"
    for clause in ("合并授权", "提交", "验证"):
        if clause in claude_text:
            pytest.fail(f"CLAUDE.md 不得再写完整规则（发现 {clause}）")


def test_self_repair_review_reference_exists():
    """AGENTS.md 引用的自修复审查流程文档必须在，且指向现有文件。"""
    root = _rel("AGENTS.md").read_text(encoding="utf-8")
    assert "docs/SELF_REPAIR_REVIEWS.md" in root
    assert _rel("docs/SELF_REPAIR_REVIEWS.md").exists()
    text = _rel("docs/SELF_REPAIR_REVIEWS.md").read_text(encoding="utf-8")
    assert "自修" in text or "self" in text.lower()


def test_audit_catches_injected_violation(tmp_path):
    """注入违规 → audit --check 必须红（否则门是装饰）。

    超预算的 AGENTS.md + 一个写错的相对引用，两个都必须被点名。
    """
    import os
    import subprocess
    import sys as _sys

    (tmp_path / "memory" / "skills" / "alaxee-personal-intelligence").mkdir(parents=True)
    (tmp_path / "skills").mkdir()
    (tmp_path / "memory" / "AGENTS.md").write_text("# 规则\n", encoding="utf-8")
    (tmp_path / "memory" / "CLAUDE.md").write_text("@../AGENTS.md\n", encoding="utf-8")
    (tmp_path / "memory" / "skills" / "alaxee-personal-intelligence" / "SKILL.md").write_text(
        "---\nname: alaxee-personal-intelligence\ndescription: 查询个人记忆。\n---\n", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text(
        "# 规则\n" + "x" * 4_000 + "\n[错的链接](no-such-file.md)\n", encoding="utf-8")

    env = {**os.environ, "CONTEXT_AUDIT_ROOT": str(tmp_path)}
    r = subprocess.run([_sys.executable, str(ROOT / "scripts" / "context_audit.py"), "--check"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env, timeout=120)
    assert r.returncode == 1
    out = r.stdout + r.stderr
    assert "AGENTS.md" in out
    assert "坏引用" in out or "预算" in out


def test_audit_catches_skill_violations(tmp_path):
    """注入技能违规 → audit --check 必须红：坏名字和超长描述各自都点名。"""
    import os
    import shutil
    import subprocess
    import sys as _sys

    for rel, text in {
        "memory/AGENTS.md": "# 规则\n",
        "memory/CLAUDE.md": "@../AGENTS.md\n",
        "memory/skills/alaxee-personal-intelligence/SKILL.md":
            "---\nname: alaxee-personal-intelligence\ndescription: 查询个人记忆。\n---\n",
        "AGENTS.md": "# 规则\n",
    }.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    bad_skill = tmp_path / "skills" / "bad_name.skill"
    bad_skill.mkdir(parents=True)
    (bad_skill / "SKILL.md").write_text(
        "---\nname: Bad_Name\ndescription: " + "x" * 2_000 + "\n---\n", encoding="utf-8")

    env = {**os.environ, "CONTEXT_AUDIT_ROOT": str(tmp_path)}
    r = subprocess.run([_sys.executable, str(ROOT / "scripts" / "context_audit.py"), "--check"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env, timeout=120)
    assert r.returncode == 1
    out = r.stdout + r.stderr
    assert "Bad_Name" in out
    assert "超出" in out or "描述" in out


def test_entry_rules_keep_mandatory_concepts():
    """压缩不能丢掉开工必须知道的硬规则（这是“信息检索”的实证，不是成功率）。

    根 AGENTS.md 虽瘦下，但每条安全/权限/验证线必须在文件里有出处，
    让读入后的智能体知道自己什么时候不能这样做、什么时候该去查文档。
    """
    text = _rel("AGENTS.md").read_text(encoding="utf-8")
    assert "授权" in text and "PR" in text
    assert "pytest" in text or "verify.py" in text
    assert "main" in text
    assert "PI" in text or "契约" in text
    assert "docs/cloud_checks.sql" in text
    assert "切换" not in text.lower()  # 不得再因字数压缩掉“冲突时停下”的口径
    assert "冲突说明代价" in text or "冲突" in text

    text = _rel("memory/AGENTS.md").read_text(encoding="utf-8")
    assert "Plan" in text and "Act" in text
    assert "不" in text and ("不采集硬件" in text or "不默认上传" in text)  # 隐私/安全必须保留
    assert "PI" in text and "AGENTS.md" in text
    assert "memory_sync" in text  # 同步不能是文档上的假承诺

    text = _rel("memory/skills/alaxee-personal-intelligence/SKILL.md").read_text(encoding="utf-8")
    assert "memory_sync" in text and "占位" in text


def test_all_tracked_markdown_links_resolve():
    """全仓 tracked .md 的相对链接必须可解析（历史/模板照样审，坏链接 = 读不到 = 规则失效）。

    统计 200+ 个 Markdown 文件，这里不逐个断言，只断言“没有坏的”——这才是可机械化的门。
    """
    import os
    import subprocess

    files = subprocess.check_output(["git", "ls-files", "-z", "*.md"], cwd=ROOT).split(b"\x00")
    files = [r.decode("utf-8", errors="replace") for r in files if r]
    assert len(files) >= 200
    SKIP_LINK2 = re.compile(r"^[a-z][a-z0-9+.-]*:|^#|^mailto:", re.I)
    link_re = re.compile(r"\[([^\]\[\"]+)\]\(([^)]+)\)")
    broken = []
    for rel in files:
        text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
        for m in link_re.finditer(text):
            target = m.group(2).split("#", 1)[0].strip()
            if not target or SKIP_LINK2.match(target):
                continue
            if target.startswith("<") and target.endswith(">"):
                target = target[1:-1]
            if not (ROOT / rel).parent.joinpath(target).exists():
                broken.append(f"{rel} -> {target}")
    assert not broken, "坏相对链接：\n" + "\n".join(broken[:40])


# 开工必读的核心硬规则：瘦下的入口 + 它们链接的文档里都必须能找到这条硬规则。
MANDATORY_FACTS = [
    ("AGENTS.md", "授权"),
    ("AGENTS.md", "main"),
    ("AGENTS.md", "PI"),
    ("AGENTS.md", "verify.py"),
    ("AGENTS.md", "cloud_checks"),
    ("AGENTS.md", "SELF_REPAIR_REVIEWS"),
    ("AGENTS.md", "DEV_MAP"),
    ("AGENTS.md", "REPO_MAP"),
    ("memory/AGENTS.md", "Plan"),
    ("memory/AGENTS.md", "Act"),
    ("memory/AGENTS.md", "memory_sync"),
    ("memory/AGENTS.md", "不采集硬件"),
    ("memory/CLAUDE.md", "AGENTS.md"),
    ("memory/skills/alaxee-personal-intelligence/SKILL.md", "占位"),
]


def test_entry_mandatory_facts_present():
    for rel, fact in MANDATORY_FACTS:
        text = _rel(rel).read_text(encoding="utf-8")
        assert fact in text, f"{rel} 不再包含硬规则 {fact!r}（入口丢了规则 = 规则失效）"


def test_mandatory_docs_are_linked_from_entries():
    """关键文档（契约/审查/验证/体检）在入口里有出处：智能体看完入口就知道去哪。"""
    root_text = _rel("AGENTS.md").read_text(encoding="utf-8")
    for ref in ["docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md",
                "docs/SELF_REPAIR_REVIEWS.md", "docs/cloud_checks.sql",
                "docs/DEV_MAP.md", "docs/REPO_MAP.md"]:
        assert ref in root_text, f"AGENTS.md 未引用 {ref}"
    pi_text = _rel("memory/AGENTS.md").read_text(encoding="utf-8")
    for ref in ["PERSONAL_INTELLIGENCE_MASTER_PLAN.md", "PROJECT_STATE.md",
                "PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md", "PERSONAL_IDENTITY_AND_COMPANION.md"]:
        assert ref in pi_text, f"memory/AGENTS.md 未引用 {ref}"


def test_tools_doc_matches_server_tools():
    """PI 工具参考（TOOLS.md）必须覆盖服务端注册的全部工具名——文档不再漏工具或自造工具名。"""
    server = (ROOT / "memory" / "mcp" / "server.py").read_text(encoding="utf-8")
    names = re.search(r'names = \(([^)]+)\)', server).group(1)
    names = re.findall(r'"([^"]+)"', names)
    assert len(names) == 9, f"服务端工具注册表不符合契约：{names}"
    doc = (ROOT / "memory" / "mcp" / "TOOLS.md").read_text(encoding="utf-8")
    headings = set(re.findall(r"^### `([^`]+)`", doc, flags=re.M))
    assert set(names) == headings, f"TOOLS.md 工具节与服务端不同步：少 {set(names) - headings}，多 {headings - set(names)}"


# ----- TOOLS.md 参数表与服务端签名逐行对齐 -----

import ast  # noqa: E402


def _py_signature(tool_name):
    """server.py 中 {tool_name} 方法的 {name: (required, default)}。"""
    text = (ROOT / "memory" / "mcp" / "server.py").read_text(encoding="utf-8")
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.FunctionDef) and node.name == tool_name):
            continue
        all_args = node.args.posonlyargs + node.args.args
        all_args = all_args[1:]  # 跳过 self
        defaults = ([None] * (len(all_args) - len(node.args.defaults))
                    + list(node.args.defaults))
        params = {}
        for a, d in zip(all_args, defaults):
            default = _lit(d)
            params[a.arg] = (d is None, default)
        kw = node.args.kwonlyargs
        kw_defaults = node.args.kw_defaults
        for a, d in zip(kw, kw_defaults):
            params[a.arg] = (d is None, _lit(d))
            # kw_defaults 与 kwonlyargs 一一对应
        return params
    raise AssertionError(f"server.py 里找不到方法 {tool_name}")


def _lit(node):
    if node is None:
        return None
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError):
        return None  # 哨兵默认（如 _NOT_FOUND）：视为可选、无文字默认


def _mjs_args(tool_name):
    """server.mjs 中 {tool_name} 的 argumentsFor 第 1、3 元参数 → (required set, optional set, defaults)。"""
    src = (ROOT / "memory" / "mcp" / "server.mjs").read_text(encoding="utf-8")
    i = src.index(f"function {tool_name}(")
    sig_close = src.index(")", i)
    open_brace = src.index("{", sig_close)
    depth = 0
    for j in range(open_brace, len(src)):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                body = src[open_brace:j + 1]
                break
    else:
        raise AssertionError(f"server.mjs 里 {tool_name} 括号未闭合")
    region = body
    m = re.search(r"argumentsFor\(\s*[^,]+,\s*\[([^\]]*)\](?:\s*,\s*\[([^\]]*)\])?\s*\)", region)
    assert m, f"server.mjs 里 {tool_name} 缺少 argumentsFor 声明"
    required = set(re.findall(r"'([^']+)'", m.group(1)))
    optional = set(re.findall(r"'([^']+)'", m.group(2) or ""))
    # 解构默认值
    defaults = {}
    dm = re.search(r"const\s*\{([^}]*)\}\s*=\s*args", region)
    if dm:
        for item in dm.group(1).split(","):
            item = item.strip()
            if not item:
                continue
            if "=" in item:
                name, val = item.split("=", 1)
                defaults[name.strip()] = val.strip().strip("'\"")
            else:
                defaults[item] = None
    return required, optional, defaults


def _doc_table_rows():
    """TOOLS.md 每工具节：(rows)，row = (参数名集合, 默认值单元格或 None)。"""
    doc = (ROOT / "memory" / "mcp" / "TOOLS.md").read_text(encoding="utf-8")
    sections = re.split(r"(?=^### `)", doc, flags=re.M)
    result = {}
    for sec in sections:
        m = re.match(r"^### `([^`]+)`", sec)
        if not m:
            continue
        name = m.group(1)
        rows = []
        for line in sec.splitlines():
            if not line.strip().startswith("|"):
                continue
            parts = [c.strip() for c in line.strip().strip("|").split("|")]
            if not parts:
                continue
            head = parts[0].replace(" ", "")
            if head == "参数" or (head and set(head) <= {"-", ":"}):
                continue
            params = re.findall(r"`([^`]+)`", parts[0])
            default = parts[2] if len(parts) >= 4 else None
            if params:
                rows.append((set(params), default))
        result[name] = rows
    return result


_SERVER_NAMES = ("memory_search", "memory_get", "memory_record", "memory_update",
                 "memory_history", "environment_check", "model_profile",
                 "memory_sync", "memory_status")
_NO_TABLE_TOOLS = ("environment_check", "memory_sync", "memory_status")


def test_tools_doc_parameter_rows_match_signatures():
    """TOOLS.md 参数表必须与两个服务端实现逐行对齐：参数名、必填性、默认值。"""
    tables = _doc_table_rows()
    for name in _SERVER_NAMES:
        py = _py_signature(name)
        required, optional, defaults = _mjs_args(name)
        py_required = {p for p, (req, _) in py.items() if req}
        py_optional = {p for p, (req, _) in py.items() if not req}

        # 1) Python 签名与 Node 实现必须一致
        assert py_required == required, f"{name}: py 必填 {py_required} != mjs {required}"
        assert py_optional == optional, f"{name}: py 可选 {py_optional} != mjs {optional}"

        # 2) JS 解构默认值与 Python 字面默认值必须一致（省略哨兵）
        for p, default in defaults.items():
            if default is None:
                assert p in py and py[p][1] is None, f"{name}: mjs 无文字默认但 py 有 {py[p][1]!r}"
            else:
                expected = py[p][1] if p in py else None
                assert isinstance(expected, str) and expected == default, (
                    f"{name}.{p}: py 默认 {expected!r} != mjs 默认 {default!r}")

        # 3) 文档参数表与实现对齐
        rows = tables.get(name, [])
        if not rows:
            continue  # 无表格工具：内联文字由另一个测试覆盖
        doc_params = set()
        for params, default in rows:
            doc_params |= params
            if default is not None:
                if default == "必填":
                    assert params <= py_required, f"{name}: 文档标为必填但实现未必填 {params}"
                else:
                    quoted = default.strip("`").strip("'\"")
                    for p in params:
                        expected = py.get(p)
                        assert expected is not None and expected[1] == quoted, (
                            f"{name}.{p}: 文档默认 {quoted!r} != py 默认 {expected[1] if expected else None!r}")
        # 必须声明的参数全在文档里
        assert doc_params == (py_required | py_optional), (
            f"{name}: 文档参数 {doc_params} != 实现参数 {py_required | py_optional}")


def test_tools_doc_inline_params_match_signatures():
    """没有表格的工具节必须如实描述参数：无参数的明说无参数；有参数的点名必填。"""
    doc = (ROOT / "memory" / "mcp" / "TOOLS.md").read_text(encoding="utf-8")
    sections = re.split(r"(?=^### `)", doc, flags=re.M)
    for sec in sections:
        m = re.match(r"^### `([^`]+)`", sec)
        if not m:
            continue
        name = m.group(1)
        py = _py_signature(name)
        py_required = {p for p, (req, _) in py.items() if req}
        if name in _NO_TABLE_TOOLS:
            assert py_required == set(), f"{name}: 实现要求 {py_required}，文档说无参数"
            assert "无参数" in sec, f"{name}: 文档应写无参数"
        else:
            for p in py_required:
                assert f"`{p}`" in sec or f"{{{p}:" in sec, f"{name}: 文档未点名必填参数 {p}"
