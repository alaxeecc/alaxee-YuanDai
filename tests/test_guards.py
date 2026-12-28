"""守门测试（顶级 Agent 方案 A 线第一层“防再犯”）：以前靠人记着的规矩，改成机器每次都查。

1. 云端迁移里有删除 / 删表 / 清空：文件开头必须写着他的原话授权（“用户：…”加上“做 / 继续 / 批准”）。
   AGENTS.md 早就这么要求，但从来只靠自觉。
2. AGENTS.md / 规矩里点名的文件必须真的存在：规矩指向一个不存在的文件，等于没有规矩。
   （2026-12-09 主人裁定整体移除“三家协作 / 先合后验”，`docs/REVIEW_QUEUE.md` 同日删除，检查同步。）
3. 系统提示和内置工具说明的字数有基线：每次问模型都要发一遍，悄悄涨上去就是悄悄多花钱、挤掉记忆。
   要涨可以，改这里的基线，在 PR 里说清楚为什么。
"""
from __future__ import annotations

import json
import re
import subprocess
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
PENDING: dict[str, str] = {}
REF = re.compile(r"`([A-Za-z0-9_./-]+\.(?:md|py|sql|yml|yaml|ps1|sh|js|css|html|json|toml|txt))`")


@pytest.mark.parametrize("doc", ["AGENTS.md", "docs/TRUST_BOUNDARIES.md"])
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


# ---------------------------------------------------------------- 决策记录、复盘、PR 模板（12-07 第 8 项）

DECISION_PARTS = ["## 背景", "## 决定", "## 考虑过的其他做法", "## 代价", "## 什么时候重新看"]
POSTMORTEM_PARTS = ["## 发生了什么", "## 影响", "## 怎么发现的", "## 根本原因", "## 修了什么", "## 以后怎么提前发现"]


def _records(folder: str, pattern: str):
    return sorted(p for p in (ROOT / folder).glob("*.md") if re.match(pattern, p.name))


def test_decision_records_have_all_parts_and_unique_numbers():
    recs = _records("docs/decisions", r"\d{4}-")
    assert recs, "docs/decisions/ 里至少要有一份决策记录"
    nums = [p.name[:4] for p in recs]
    assert len(nums) == len(set(nums)), f"决策记录编号重复了：{nums}"
    for p in recs + [ROOT / "docs/decisions/TEMPLATE.md"]:
        text = p.read_text(encoding="utf-8")
        missing = [h for h in DECISION_PARTS if h not in text]
        assert not missing, f"{p.name} 少了：{missing}（见 docs/decisions/README.md）"
        assert text.startswith(f"# {p.name[:4]} ") or p.name == "TEMPLATE.md", f"{p.name} 标题要以编号开头"


def test_agent_reference_adapter_has_no_live_registration_path():
    """The C-stage resolver stays unbound; no tool or config silently turns it on."""
    from yuandai.agent_grants import ReferenceAdapter
    from yuandai.config import Settings
    from yuandai.tools import ToolRegistry

    source = (ROOT / "yuandai" / "agent.py").read_text(encoding="utf-8")
    assert "agent_grants" not in source
    registry = ToolRegistry(Settings())
    names = set(registry.all_tools())
    assert not {"reference.resolve", "agent_reference"} & names
    assert ReferenceAdapter().resolver is None


def test_postmortems_have_all_parts_and_a_real_check():
    recs = _records("docs/postmortems", r"\d{4}-\d{2}-\d{2}-")
    for p in recs + [ROOT / "docs/postmortems/TEMPLATE.md"]:
        text = p.read_text(encoding="utf-8")
        missing = [h for h in POSTMORTEM_PARTS if h not in text]
        assert not missing, f"{p.name} 少了：{missing}（见 docs/postmortems/README.md）"
    for p in recs:
        last = p.read_text(encoding="utf-8").split("## 以后怎么提前发现", 1)[1]
        assert "以后注意" not in last and len(last.strip()) > 20, f"{p.name}：“以后怎么提前发现”要写程序层的检查，不能只写以后注意"


def test_doc_links_inside_records_resolve():
    link = re.compile(r"\]\(([^)#:]+\.md)\)")
    for folder in ("docs/decisions", "docs/postmortems"):
        for p in (ROOT / folder).glob("*.md"):
            for ref in link.findall(p.read_text(encoding="utf-8")):
                assert (p.parent / ref).resolve().exists(), f"{p.name} 链接到不存在的 {ref}"


def test_pr_template_keeps_the_checks():
    text = (ROOT / ".github/pull_request_template.md").read_text(encoding="utf-8")
    for must in ("docs/TRUST_BOUNDARIES.md", "docs/decisions/", "docs/postmortems/", "checkup.mark",
                 "docs/TOP_AGENT_PLAN.md", "功能：", "大版本："):
        assert must in text, f"PR 模板里少了“{must}”这一条"
    for path in ("docs/TRUST_BOUNDARIES.md", "docs/decisions", "docs/postmortems"):
        assert (ROOT / path).exists(), path


# ---------------------------------------------------------------- README 测试数守门（12-09）

README = ROOT / "README.md"
TESTS = ROOT / "tests"


def _static_test_count() -> int:
    """仓库里实际有多少个 test_ 函数（静态数，不含参数化展开；不跑 pytest，合并前关卡也能跑）。"""
    n = 0
    for f in TESTS.rglob("test_*.py"):
        n += len(re.findall(r"^\s*def test_", f.read_text(encoding="utf-8"), re.M))
    return n


def test_readme_test_count_matches_reality():
    """README 说的测试数不能跟实际脱节（A 线“在做”里挂着的最后一项）。"""
    text = README.read_text(encoding="utf-8")
    m = re.search(r"测试约?\s*([\d,，]+)\s*个", text)
    assert m, "README 里没找到“测试约 N 个”这句话——改写法就得跟着改这个守门（别让门白白开着）"
    declared = int(re.sub(r"[,，]", "", m.group(1)))
    actual = _static_test_count()
    drift = abs(actual - declared) / max(actual, declared)
    assert drift <= 0.15, (f"README 写了约 {declared} 个测试，代码里静态统计是 {actual} 个（差 {drift:.0%}，超过 15%）。"
                           f"顺手把 README 那句话改准（静态统计用 `grep -rnoE '^\\s*def test_' tests/ --include='test_*.py' | wc -l`）")


# ---------------------------------------------------------------- DEV_MAP 查看器守门（12-09）

def _load_dev_map_builder(path: Path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("dev_map_builder_" + str(abs(hash(path))), path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def _blank_timestamp(html_text: str) -> str:
    return re.sub(r"于 \d{4}-\d{2}-\d{2} \d{2}:\d{2}", "于 <生成时间>", html_text)


def test_dev_map_html_is_in_sync_with_markdown():
    builder = _load_dev_map_builder(ROOT / "scripts" / "build_dev_map_html.py")
    md = (ROOT / "docs" / "DEV_MAP.md").read_text(encoding="utf-8")
    expected = _blank_timestamp(builder.build(md))
    actual = _blank_timestamp((ROOT / "docs" / "DEV_MAP.html").read_text(encoding="utf-8"))
    assert actual == expected, "docs/DEV_MAP.md 改了但 docs/DEV_MAP.html 没重跑：运行 python scripts/build_dev_map_html.py"


def test_dev_map_template_copy_is_in_sync():
    main = ROOT / "scripts" / "build_dev_map_html.py"
    tmpl = ROOT / "templates" / "dev-map" / "scripts" / "build_dev_map_html.py"
    main_builder = _load_dev_map_builder(main)
    md = (ROOT / "templates" / "dev-map" / "docs" / "DEV_MAP.md").read_text(encoding="utf-8")
    expected = _blank_timestamp(main_builder.build(md))
    actual = _blank_timestamp((ROOT / "templates" / "dev-map" / "docs" / "DEV_MAP.html").read_text(encoding="utf-8"))
    assert tmpl.read_text(encoding="utf-8") == main.read_text(encoding="utf-8"), "模板里的 build_dev_map_html.py 和主仓漂了：要改进模板就两份一起改"
    assert actual == expected, "模板 docs/DEV_MAP.md 改了但 docs/DEV_MAP.html 没重跑：cd templates/dev-map && python scripts/build_dev_map_html.py"


# ---------------------------------------------------------------- 独立开发树查看器守门（12-09）

def test_standalone_dev_map_viewer_is_single_file_and_local_copy_matches():
    main = ROOT / "tools" / "dev-map-viewer.html"
    tmpl = ROOT / "templates" / "dev-map" / "tools" / "dev-map-viewer.html"
    text = main.read_text(encoding="utf-8")
    assert tmpl.read_text(encoding="utf-8") == text, "templates/dev-map/tools/dev-map-viewer.html 和 tools/ 漂了：两份要一起改"
    assert len(text.encode("utf-8")) < 150_000, "独立查看器应该保持单文件小体积"
    assert "<script src=" not in text and "<link " not in text and "<iframe " not in text, "独立查看器不许依赖外部脚本/样式/框架"
    assert "cdn" not in text.lower(), "独立查看器不许走 CDN"
    for needle in ("parseDevMapMarkdown", "normalizeGitHubInput", "fetchRemoteMarkdown", "状态分栏", "showOpenFilePicker", "indexedDB", "dev-map-viewer-last-source", "openLastLocalBtn", "tokenTemplateLink", "listReposBtn", "listAccessibleRepos", "personal-access-tokens/new", "queryPermission", "临时拖入 DEV_MAP.md", "view-mind", "mindCanvas", "mindFit", "mindZoomAt", "data-mind-toggle", "mindExpandOpen", "mindHome", "shortSectionName", "dev-map-viewer-mind-expanded-v2", ".mind-link.dim", "mindFocusSelection", ".mind-note-editor[hidden]", "mindBtnOverview", "renderMindMapOverview", "branch-panel", "dev-map-viewer-mind-mode", "dev-map-viewer-mind-expanded", "mind-note-editor", "mm-note-btn", "notes-group", "mindNoteGoNotes", ".mind-stage { position:relative;", ".mm-item { position:absolute;", "const noteButton = event.target.closest('[data-mm-note]');", "if (noteButton) return;", "parseOwnerNotes", "serializeDevMapWithNotes", "view-notes", "saveNotesBtn", "✎ 主人备注"):
        assert needle in text


def test_standalone_dev_map_viewer_parser_works(tmp_path):
    import shutil, subprocess, json
    node = shutil.which("node")
    if not node:
        pytest.skip("没有 node：跳过独立查看器解析器冒烟")
    html_text = (ROOT / "tools" / "dev-map-viewer.html").read_text(encoding="utf-8")
    script = html_text.rsplit("<script>", 1)[1].rsplit("</script>", 1)[0]
    js = tmp_path / "viewer.js"
    js.write_text(script, encoding="utf-8")
    sample = """# x
## A · 主线
| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 做完的事 | ✅ | #1 |
| 等主人 | ⏸ | 等主人决定 |
## B · UI
| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 圆角 | 🔄 | `d32ec60` |

## 收起 · 已完成 / 废案（不占主干）
| 节点（线） | 状态 | 证据 / 去向 |
|---|---|---|
| B · 旧事 | ✅ | #99 |

## ✎ 主人备注

| 节点（含开发线前缀） | 备注 |
|---|---|
| A · 等主人 | 先别动，等我定 |
| B · 不存在的节点 | 未匹配备注
"""
    md = tmp_path / "DEV_MAP.md"
    md.write_text(sample, encoding="utf-8")
    out = subprocess.run(
        [node, "-e", "const m=require(process.argv[1]);const fs=require('fs');const md=fs.readFileSync(process.argv[2],'utf8');const sec=m.parseDevMapMarkdown(md);const flat=sec.flatMap(s=>s.items);if(sec.length!==2)throw new Error('sections '+sec.length);if((sec.archived||[]).length!==1)throw new Error('archive '+(sec.archived||[]).length);if(flat.length!==3)throw new Error('items '+flat.length);if(m.summarize(sec).total!==4)throw new Error('summary total');if(sec[0].items[0].cls!=='ok'||sec[0].items[1].cls!=='hold'||sec[1].items[0].cls!=='doing')throw new Error('bad status mapping');if(sec[0].items[1].note!=='先别动，等我定')throw new Error('note not attached: '+sec[0].items[1].note);if((sec.unmatched||[]).length!==1)throw new Error('bad unmatched');const out=m.serializeDevMapWithNotes(md, sec, sec.unmatched);if(!out.includes('## ✎ 主人备注')||!out.includes('先别动'))throw new Error('serialize lost notes');const round=m.parseDevMapMarkdown(out);if(round[0].items[1].note!=='先别动，等我定')throw new Error('roundtrip note lost');if(m.normalizeGitHubInput('o/r').path!=='docs/DEV_MAP.md')throw new Error('bad normalize');console.log('ok')", str(js), str(md)],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "ok"


# ---------------------------------------------------------------- DEV_MAP 图例守门（2026-12-12）
# 文档规则里“图例只有六种”只靠记忆，漏一步就是状态列再长出一种新图标。

DEV_MAP_ICONS = ("✅", "🔄", "⬜", "⏸", "🌱", "🪓")


def test_dev_map_legend_has_only_six_icons():
    for rel in ("docs/DEV_MAP.md", "templates/dev-map/docs/DEV_MAP.md"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        legend = next((l for l in text.splitlines() if "图例" in l), None)
        assert legend is not None, f"{rel} 缺少图例行"
        for icon in DEV_MAP_ICONS:
            assert icon in legend, f"{rel} 图例行缺 {icon}"
        for line in text.splitlines():
            s = line.strip()
            if not s.startswith("|"):
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            if not cells:
                continue
            head = cells[0].replace(" ", "")
            if set(head) <= {"-", ":"}:
                continue
            if cells[1] == "状态" if len(cells) >= 2 else False:
                continue
            if head.startswith("节点"):
                continue
            status = cells[1] if len(cells) >= 2 else ""
            hits = [icon for icon in DEV_MAP_ICONS if icon in status]
            assert len(hits) == 1, f"{rel} 状态列不是六种图例之一：{line.strip()!r}"


# ----------------------------------------------------------- CI 路径限定守门（2026-12-12）
# AGENTS.md 曾写“CI 只做路径限定的轻量检查、禁动 memory-postgrest-once 历史触发条件”：
# 现在由这两道守门强制。

def test_pre_merge_gate_paths_are_narrow_and_real():
    text = (ROOT / ".github" / "workflows" / "pre-merge-gate.yml").read_text(encoding="utf-8")
    m = re.search(r"paths:\s*#[^\n]*\n((?:\s*- .+\n)+)", text)
    assert m, "pre-merge-gate 失去 paths: 限定（CI 只能做路径限定的轻量检查）"
    paths = [q.strip("'\"") for q in re.findall(r"- ([^#\s]+)", m.group(1))]
    assert len(paths) >= 8, f"CI paths 数量 {len(paths)} 太少了（路径限定被放宽？）"
    for p in paths:
        assert p != "**", f"pre-merge-gate 的 CI 路径限定没了：{p}"
        assert list(ROOT.glob(p)), f"路径限定 {p} 匹配不到任何东西"
    covered = set(paths)
    for rel in ("docs/VERIFICATION.md", "docs/decisions/0025-batch-verification.md",
                "scripts/batch_verify.py", "scripts/verify.py",
                "scripts/memory_acceptance.py", "scripts/context_audit.py",
                ".github/pull_request_template.md", "AGENTS.md", ".gitignore",
                "docs/COORDINATION.md",
                "docs/decisions/0026-coordinated-development.md",
                "tests/test_context_contracts.py", "tests/test_guards.py"):
        assert any(Path(rel).match(pattern) for pattern in covered), f"验证规则/实现变更不触发 fast：{rel}"


@pytest.mark.parametrize("path", [
    "scratch/local.db", "scratch/local.db-wal", "scratch/local.db-shm",
    "scratch/local.sqlite", "scratch/local.sqlite-wal", "scratch/local.sqlite-shm", "scratch/local.sqlite3",
    "scratch/local.sqlite3-wal", "scratch/local.sqlite3-shm",
    "scratch/debug.log", "logs/run.txt", "temp/out.txt", "tmp/out.txt", ".cache/item",
    ".ssh/id_ed25519", ".aws/credentials", ".env.production", "secrets/dump.txt",
    "id_rsa", "id_ed25519", "cert.p12", "cert.pfx", "key.ppk", "cert.keystore",
    "local.token", "app.secrets", ".netrc", ".npmrc", ".pypirc",
])
def test_local_databases_logs_caches_and_secrets_are_ignored(path):
    result = subprocess.run(
        ["git", "-C", str(ROOT), "check-ignore", "--no-index", "--quiet", "--", path],
        cwd=ROOT, capture_output=True, check=False,
    )
    assert result.returncode in (0, 1), f"git check-ignore 无法判断 {path}：{result.stderr.decode('utf-8', 'replace')}"
    assert result.returncode == 0, f"本地敏感文件未忽略：{path}"


@pytest.mark.parametrize("path", [".env.example", ".env.template"])
def test_environment_examples_are_not_ignored(path):
    result = subprocess.run(
        ["git", "-C", str(ROOT), "check-ignore", "--no-index", "--quiet", "--", path],
        cwd=ROOT, capture_output=True, check=False,
    )
    assert result.returncode in (0, 1), f"git check-ignore 无法判断 {path}：{result.stderr.decode('utf-8', 'replace')}"
    assert result.returncode == 1, f"环境变量样例被忽略：{path}"


def test_historical_postgrest_once_workflow_is_frozen():
    text = (ROOT / ".github" / "workflows" / "memory-postgrest-once.yml").read_text(encoding="utf-8")
    for needle in (
        "arena/ea1d33df-alaxee-personal-intelligence",
        ".github/workflows/memory-postgrest-once.yml",
        "group: pi1-postgrest-synthetic-02",
        "cancel-in-progress: false",
    ):
        assert needle in text, f"历史 memory-postgrest-once 触发条件被改了？缺 {needle}"


# ---------------------------------------------------------------- DEV_MAP 搁置行图表一致（2026-12-12 压力轮失败模式）
# 压力轮里的智能体把一行 ⏸「需要机器验证」误标成 ✅ 再重建 HTML——等于图上的状态跟表上的状态打架。
# 这道门：mermaid 图里的搁置节点（⏸/🌱/🪓），对应线的状态表里必须出现同图标的表行。

def test_held_nodes_in_mermaid_match_active_table_rows():
    text = (ROOT / "docs" / "DEV_MAP.md").read_text(encoding="utf-8")
    mermaid = re.search(r"```mermaid(.*?)```", text, re.S).group(1)
    sections: dict[str, set[str]] = {}
    for m in re.finditer(r"^## ([A-H]) · (.+?)\n(.*?)(?=^## |\Z)", text, re.M | re.S):
        letter, _heading, body = m.group(1), m.group(2), m.group(3)
        icons: set[str] = set()
        for line in body.splitlines():
            line = line.strip()
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 2:
                status = cells[1]
                for icon in ("✅", "🔄", "⬜", "⏸", "🌱", "🪓"):
                    if status.startswith(icon):
                        icons.add(icon)
        sections[letter] = icons
    held = re.findall(r'^\s*([A-H]) --> ([A-H]\d)\["([⏸🌱🪓])[^"]*"\]', mermaid, re.M)
    assert held, "mermaid 里找不到任何搁置节点（图格式变了？）"
    for letter, node_id, icon in held:
        assert icon in sections.get(letter, set()), (
            f"mermaid {node_id} 标 {icon}，但 {letter} 线状态表没有同图标的行——状态在两个地方打架（压力轮误标搁置行的前兆）"
        )
