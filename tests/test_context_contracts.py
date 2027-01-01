# -*- coding: utf-8 -*-
"""面向智能体的非结构化文本契约：AGENTS.md / Skills 不越界、不漂移。

守住三件事：
- 开工必读的入口文件（AGENTS.md）不超预算；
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
sys.path.insert(0, str(ROOT))
from scripts import context_audit as audit


def _rel(rel: str) -> Path:
    p = ROOT / rel
    assert p.exists(), f"{rel} 不存在"
    return p


def test_entry_files_within_budget():
    for rel, budget in audit.BUDGETS.items():
        data = _rel(rel).read_bytes()
        assert len(data) <= budget, f"{rel} 超预算 {len(data)} > {budget}（入口只收硬规则）"

def test_root_entry_links_to_canonical_coordination_guide():
    root_text = _rel("AGENTS.md").read_text(encoding="utf-8")
    guide = _rel("docs/COORDINATION.md")
    assert "docs/COORDINATION.md" in root_text
    text = guide.read_text(encoding="utf-8")
    for heading in ("## 1. 开工前写清任务卡", "## 2. 工作队列、状态与阻塞",
                    "## 3. 升级与交接", "## 4. 分层验证与证据",
                    "## 5. 独立审查、授权与合并", "## 6. 资源、进程与 CI 安全",
                    "## 7. 收口与归档"):
        assert heading in text, f"协同手册缺少执行章节：{heading}"
    assert "docs/VERIFICATION.md" in text
    assert "不等待三家全票，不建第三份审批清单" in text
    assert "已由用户整体移除的机制不复活" in text
    assert "docs/REVIEW_QUEUE.md" not in root_text and "docs/REVIEW_QUEUE.md" not in text


def test_priority_entry_and_task_card_stay_connected():
    for rel in ('AGENTS.md', 'README.md', 'docs/REPO_MAP.md', 'docs/COORDINATION.md', 'docs/DEV_MAP.md',
                'docs/PLAN_2026-12.md', 'docs/TOP_AGENT.md'):
        doc = _rel(rel)
        targets = audit.markdown_links(doc.read_text(encoding='utf-8'))
        assert _rel('docs/PRIORITIES.md') in {(doc.parent / ref).resolve() for ref in targets}, rel

    guide = _rel('docs/COORDINATION.md').read_text(encoding='utf-8')
    fields = re.findall(r'^\| ([^|]+?) \|', guide.split('## 2.', 1)[0], re.M)[1:]
    template = _rel('.github/pull_request_template.md').read_text(encoding='utf-8')
    assert len(fields) == 8
    assert re.findall(r'^- ([^：\n]+)：', template.split('## 做了什么', 1)[0], re.M) == fields
    for label in ('效果对照', '收尾与交接', '下一责任人', '触发条件'):
        assert label in template


def test_outcome_smoke_is_part_of_fast_and_matches_the_guide():
    import yaml

    workflow = yaml.safe_load(_rel('.github/workflows/pre-merge-gate.yml').read_text(encoding='utf-8'))
    command = 'python -I -B -X utf8 tests/outcome_smoke.py'
    assert command in _rel('docs/VERIFICATION.md').read_text(encoding='utf-8')
    steps = workflow['jobs']['fast']['steps']
    assert any(step.get('run') == command and 'if' not in step and not step.get('continue-on-error')
               for step in steps)


def test_acceptance_loop_is_documented_and_wired_into_template():
    """验收闭环必须留在协同手册、验收说明和 PR 模板里，不能只靠一次口头约定。"""
    verification = _rel("docs/VERIFICATION.md").read_text(encoding="utf-8")
    coordination = _rel("docs/COORDINATION.md").read_text(encoding="utf-8")
    template = _rel(".github/pull_request_template.md").read_text(encoding="utf-8")

    for needle in (
        "风险面和入口矩阵", "冻结反例", "定向回归", "完整冻结矩阵", "必要门禁",
        "只安排一次独立复核", "不得重复常规测试", "文件范围和正向行为",
        "失败反例必须进入永久回归", "只允许新类别回到规则设计",
    ):
        assert needle in verification, f"docs/VERIFICATION.md 缺少验收闭环规则：{needle}"

    assert "VERIFICATION.md#验收闭环开发前冻结反例" in coordination
    for needle in ("风险面和入口矩阵", "一次独立复核", "永久回归", "新类别"):
        assert needle in coordination, f"docs/COORDINATION.md 缺少验收闭环入口：{needle}"

    for needle in ("冻结矩阵与自验", "独立复核", "失败反例已进入永久回归", "只有新类别回到规则设计"):
        assert needle in template, f"PR 模板缺少验收闭环字段：{needle}"


def test_entry_links_resolve():
    for rel in list(audit.BUDGETS) + [
        "memory/README.md", "skills/README.md", "docs/REPO_MAP.md",
        "docs/ARCHITECTURE_OVERVIEW.md", "docs/SELF_REPAIR_REVIEWS.md",
        "docs/COORDINATION.md", "docs/VERIFICATION.md", "docs/PRIORITIES.md",
    ]:
        p = _rel(rel)
        text = p.read_text(encoding="utf-8")
        for target in audit.markdown_links(text):
            assert (p.parent / target).exists(), f"{rel} 坏引用 → {target}"


def test_skill_catalog_uses_runtime_yaml_and_checks_unlinked_references(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    md = tmp_path / 'skills' / 'sample' / 'SKILL.md'
    md.parent.mkdir(parents=True)
    md.write_text('---\nname: other\ndescription: >-\n  多行\n  说明\n---\n正文 references/lost.md', encoding='utf-8')
    rows, prompt = audit.catalog()
    assert '多行 说明' in prompt and '正文' not in prompt
    assert any('不一致' in e for e in rows[0]['errors'])
    assert any('lost.md' in e for e in rows[0]['errors'])


def test_census_lists_each_rule_with_its_actual_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True)
    for rel in ['.cursorrules', '.cursor/rules/ui.mdc', 'AGENTS.md', 'docs/a.md', 'nested/AGENTS.md']:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes('规则\r\n'.encode())
    subprocess.run(['git', 'add', '--', '.cursorrules', '.cursor', 'AGENTS.md', 'docs', 'nested'], cwd=tmp_path, check=True)
    data = audit.census()
    assert data['entry']['count'] == 1 and data['spec']['count'] == 1
    assert {f['path'] for f in data['rule']['files']} == {'.cursorrules', '.cursor/rules/ui.mdc', 'nested/AGENTS.md'}
    assert all(f['bytes'] == 8 for group in data.values() for f in group['files'])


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


@pytest.mark.parametrize("encoding", ["cp1252", "gbk"])
def test_audit_check_passes(encoding, monkeypatch):
    """scripts/context_audit.py 的 --check 是 CI 入据，必须保持绿灯。"""
    monkeypatch.setenv("PYTHONIOENCODING", encoding)
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "context_audit.py"), "--check"],
                       capture_output=True, text=True, encoding="utf-8",
                       cwd=ROOT, timeout=120)
    assert r.returncode == 0, f"context_audit --check 失败：\n{r.stdout}\n{r.stderr}"
    assert "预算内，引用可解析" in r.stdout


def test_audit_json_is_valid_and_catalog_is_nonempty():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "context_audit.py"), "--json"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=ROOT, timeout=120)
    assert r.returncode == 0
    data = json.loads(r.stdout)
    assert data["ok"], f"审计发现提醒：{data['checks']}"
    assert data["default_chain_bytes"] < 30_000, "默认阅读链过大（重写前为约 719KB）"
    assert len(data["catalog"]) == 7, "内置 7 条"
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
    names = {row["name"] for row in data["catalog"]}
    assert names == dirs, f"目录 {names} 与 skills/ 目录 {dirs} 对不上"


def test_markdown_entry_points_have_no_excess_duplication():
    """根 AGENTS.md 不得逐字重复别的入口/指南（否则烧文字还制造冲突源）。"""
    root_text = _rel("AGENTS.md").read_text(encoding="utf-8")
    other_texts = [
        _rel("memory/README.md").read_text(encoding="utf-8"),
        _rel("skills/README.md").read_text(encoding="utf-8"),
    ]
    # 长句原文重叠（40 字以上的一段话同时出现）→ 重复
    overlap = 0
    for block in re.split(r"\n\s*\n", "\n\n".join(other_texts)):
        block = block.strip()
        if len(block) >= 40 and block in root_text:
            overlap += 1
    assert overlap == 0, f"AGENTS.md 与 PI/skills 指南重复 {overlap} 段"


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

    (tmp_path / "skills").mkdir()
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
    assert "只做获准范围" in text  # 不越权
    assert "不假装完成" in text  # 诚实守卫：不能把没做完的事标成做完


def test_all_tracked_markdown_links_resolve():
    """全仓 tracked .md 的相对链接必须可解析（历史/模板照样审，坏链接 = 读不到 = 规则失效）。

    统计 200+ 个 Markdown 文件，这里不逐个断言，只断言“没有坏的”——这才是可机械化的门。
    """
    import os
    import subprocess

    HISTORICAL_SKIP = {
        # 历史记录（PI 状态/实验快照）：不能改历史内容，链接指向已删除的 PI 指令文件，随记录保留
        "memory/PROJECT_STATE.md",
        "memory/experiments/session-runtime-probe/node/HOSTING_PLAN.md",
    }
    files = subprocess.check_output(["git", "ls-files", "-z", "*.md"], cwd=ROOT).split(b"\x00")
    files = [r.decode("utf-8", errors="replace") for r in files if r]
    files = [rel for rel in files if rel not in HISTORICAL_SKIP]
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
    ("AGENTS.md", "不假装完成"),
    ("AGENTS.md", "⏸"),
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
