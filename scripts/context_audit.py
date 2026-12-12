#!/usr/bin/env python3
"""面向智能体的 Markdown 上下文审计。

回答的问题：智能体每次进入这个仓库会把哪些 Markdown 默认带进上下文窗口，
这个固定负担到底有多大；里面哪些是该压缩/可执行化的规则，哪些是真正值得读的规格。

用法：
  python scripts/context_audit.py            人读审计报告
  python scripts/context_audit.py --json     机器读
  python scripts/context_audit.py --check    超预算或坏引用时退出码 1（CI 用）
  python scripts/context_audit.py --catalog  只看 Skills 目录（名字 + 描述 = 系统提示的一部分）

量测边界（重要）：字节数和字符数是确定性的；"token 估算" 只是启发式（CJK 每个字符约 1 个 token、
其余约每 4 个字符 1 个 token），真实计数需要目标模型的 tokenizer，未接入沙箱。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__import__("os").environ.get("CONTEXT_AUDIT_ROOT") or Path(__file__).resolve().parents[1])

# 默认阅读链：每次开工按指令必须读的文件。是否包含只取“第一段/最新检查点”由调用方判断，
# 本审计报告按“全量读取”上限和“本次重写后”两种口径分别给出数字。
DEFAULT_READ = [
    ("AGENTS.md（根）", "AGENTS.md", "always"),
    ("memory/AGENTS.md", "memory/AGENTS.md", "always"),
    ("memory/CLAUDE.md", "memory/CLAUDE.md", "always"),
    ("memory PI Skill", "memory/skills/alaxee-personal-intelligence/SKILL.md", "always"),
]
# 重写前必读链：memory/AGENTS.md 第 1 条要求每次全量读取的 5 个文件（插入顺序 = 原文 §1 的顺序）。
READ_CHAIN_BEFORE = [
    ("memory/AGENTS.md", "memory/AGENTS.md"),
    ("PERSONAL_INTELLIGENCE_MASTER_PLAN.md", "memory/docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md"),
    ("PROJECT_STATE.md（全量）", "memory/PROJECT_STATE.md"),
    ("PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md", "memory/docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md"),
    ("PERSONAL_IDENTITY_AND_COMPANION.md", "memory/docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md"),
]

# 预算：超过 = CI 退出码 1（docs/decisions/0004-agent-context.md）
BUDGETS = {
    "AGENTS.md": 3_000,
    "memory/AGENTS.md": 2_000,
    "memory/CLAUDE.md": 512,
    "memory/skills/alaxee-personal-intelligence/SKILL.md": 1_500,
}

# 必须有、不能超的字段
AGENT_SKILL_FILES = [
    "memory/skills/alaxee-personal-intelligence/SKILL.md",
]

CJK = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\u3000-\u303f\uff00-\uffef]")


def tokens_estimate(text: str) -> int:
    """启发式估算：CJK 每字符 1 个 token，其余每 4 字符 1 个。不是真实计数。"""
    cjk = len(CJK.findall(text))
    rest = len(text) - cjk
    return cjk + rest // 4


def markdown_links(text: str):
    for m in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", text):
        target = m.group(1).split("#", 1)[0].strip()
        if target and not re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I):
            yield target


def broken_links(rel_dir: Path, text: str) -> list[str]:
    out = []
    for target in markdown_links(text):
        p = (rel_dir / target).resolve()
        if not p.exists():
            out.append(target)
    return out


def read_frontmatter(path: Path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return None, text, "缺少 YAML 头（---）"
    end = text.find("\n---", 3)
    if end == -1:
        return None, text, "YAML 头未闭合"
    head = text[3:end]
    try:
        name = re.search(r"^name:\s*([^\s]+)", head, re.M)
        desc = re.search(r"^description:\s*(.+?)\s*$", head, re.M | re.S)
        return {
            "name": name.group(1).strip() if name else None,
            "description": desc.group(1).strip() if desc else None,
        }, text[end + 4:], None
    except Exception as exc:  # noqa: BLE001
        return None, text, f"YAML 解析失败: {exc}"


def catalog():
    """内置技能 + PI Skill：名字与描述 = 每次在系统提示里的固定负担。"""
    rows = []
    skills_root = ROOT / "skills"
    for d in sorted(skills_root.iterdir()):
        if not (d / "SKILL.md").is_file():
            continue
        meta, body, err = read_frontmatter(d / "SKILL.md")
        size = (d / "SKILL.md").stat().st_size
        if not meta:
            rows.append({"name": d.name, "bytes": size, "tokens": tokens_estimate(body),
                         "errors": [err]})
            continue
        rows.append({
            "name": meta["name"],
            "bytes": size,
            "tokens": tokens_estimate(body),
            "description": meta["description"],
            "description_len": len(meta["description"] or ""),
        })
    for rel in AGENT_SKILL_FILES:
        p = ROOT / rel
        meta, body, err = read_frontmatter(p)
        rows.append({
            "name": meta["name"] if meta else p.parent.name,
            "bytes": p.stat().st_size,
            "tokens": tokens_estimate(body),
            "description": (meta or {}).get("description"),
            "description_len": len((meta or {}).get("description") or ""),
            "errors": [err] if err else [],
        })
    return rows


def _git_show(ref_path: str):
    """从 HEAD 取历史内容（只读，不碰工作区）；失败返回 None。"""
    import subprocess
    try:
        r = subprocess.run(["git", "show", f"HEAD:{ref_path}"], capture_output=True,
                            text=True, cwd=ROOT, timeout=20)
        return r.stdout if r.returncode == 0 else None
    except Exception:  # noqa: BLE001
        return None


def audit():
    report = {"ok": True, "checks": [], "budgets": {}, "default_chain": [], "before_chain": [], "catalog": catalog()}
    # 预算检查
    for rel, budget in BUDGETS.items():
        p = ROOT / rel
        b = p.stat().st_size if p.exists() else 0
        ok = b <= budget
        report["budgets"][rel] = {"bytes": b, "budget": budget, "ok": ok}
        report["ok"] = report["ok"] and (ok and p.exists())
        if not p.exists():
            report["checks"].append(f"预算缺失：{rel}")
        elif not ok:
            report["checks"].append(f"{rel} 超预算（{b} > {budget} 字节）")

    # 默认阅读链（全量上限和原文强制全量读取的 5 件套）
    chain = 0
    for label, rel, _kind in DEFAULT_READ:
        p = ROOT / rel
        size = p.stat().st_size if p.exists() else 0
        report["default_chain"].append({"file": rel, "bytes": size, "tokens": tokens_estimate(p.read_text(encoding="utf-8")) if p.exists() else 0})
        chain += size
    report["default_chain_bytes"] = chain

    # 重写前：原 memory/AGENTS.md 要求五件全量读取。历史值取自 git HEAD（未修改前），
    # 按要求的路径在重写前就是这些文件，所以这里按 HEAD 的实际字节量。
    before = []
    for label, rel in READ_CHAIN_BEFORE:
        head_text = _git_show(rel)
        head_bytes = len(head_text.encode("utf-8")) if head_text is not None else 0
        head_tokens = tokens_estimate(head_text) if head_text is not None else 0
        before.append({"file": rel, "bytes": head_bytes, "tokens": head_tokens})
    report["before_chain"] = before
    report["before_chain_bytes_current_head"] = sum(b["bytes"] for b in before)

    # 目录：描述长度与 name 格式
    for row in report["catalog"]:
        if row.get("errors"):
            report["ok"] = False
            report["checks"].append(f"目录异常 {row['name']}：{'; '.join(row['errors'])}")
            continue
        name = row.get("name") or ""
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
            report["ok"] = False
            report["checks"].append(f"技能名不符规范：{name!r}")
        dlen = row.get("description_len") or 0
        if not (1 <= dlen <= 1024):
            report["ok"] = False
            report["checks"].append(f"技能描述超出或为空：{name}（{dlen} 字符）")

    # 所有智能体入口 Markdown：相对引用必须可解析（缺失 = 写错了路径）
    for rel in ["AGENTS.md", "memory/AGENTS.md", "memory/CLAUDE.md", "memory/README.md",
                "skills/README.md"]:
        p = ROOT / rel
        if not p.exists():
            report["ok"] = False
            report["checks"].append(f"入口文件缺失：{rel}")
            continue
        text = p.read_text(encoding="utf-8")
        for target in markdown_links(text):
            if not (p.parent / target).exists():
                report["ok"] = False
                report["checks"].append(f"坏引用在 {rel}：{target}")
    for rel in AGENT_SKILL_FILES + [f"skills/{d}/SKILL.md" for d in [p.name for p in (ROOT / "skills").iterdir() if p.is_dir() and (p / "SKILL.md").is_file()]]:
        p = ROOT / rel
        if not p.exists():
            continue
        for target in markdown_links(p.read_text(encoding="utf-8")):
            if not (p.parent / target).exists():
                report["ok"] = False
                report["checks"].append(f"坏引用在 {rel}：{target}")

    # 关键文件：自修复审查引用
    for crit in ["docs/SELF_REPAIR_REVIEWS.md", "scripts/verify.py"]:
        if not (ROOT / crit).exists():
            report["ok"] = False
            report["checks"].append(f"关键文件缺失：{crit}")

    return report


# ------------------------------------------------------------ census
def classify(rel: str) -> str:
    """按用途归类：entry（开工必读）、skill（按需读）、spec（规格/文档按需查）、record（决策/复盘）、
    history（项目状态/历史）、design（设计资产）、tooling（工具/模板）、human（人类入口）、other。"""
    if rel == "AGENTS.md" or rel in {"memory/AGENTS.md", "memory/CLAUDE.md",
                                     "memory/skills/alaxee-personal-intelligence/SKILL.md"}:
        return "entry"
    if rel.startswith("skills/") or rel.endswith("/SKILL.md"):
        return "skill"
    if rel.startswith("docs/decisions/") or rel.startswith("docs/postmortems/"):
        return "record"
    if rel.startswith("docs/archive/") or "/archive/" in rel:
        return "history"
    if rel == "PROJECT_STATE.md" or rel == "memory/PROJECT_STATE.md":
        return "history"
    if rel.startswith("memory/") or rel.startswith("docs/"):
        return "spec"
    if rel.startswith("design/"):
        return "design"
    if rel.startswith("templates/") or rel.startswith(".github/") or rel.startswith("tools/") or rel.startswith("tests/"):
        return "tooling"
    if rel == "README.md":
        return "human"
    if rel.startswith("stock/") or rel.startswith("yuandai/"):
        return "research"
    return "other"


def census():
    import subprocess
    files = subprocess.check_output(["git", "ls-files", "-z", "*.md"], cwd=ROOT).split(b"\x00")
    by_class = {}
    for rel in [r.decode("utf-8", errors="replace") for r in files if r]:
        p = ROOT / rel
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        cls = classify(rel)
        by_class.setdefault(cls, {"count": 0, "bytes": 0, "tokens": 0, "files": []})
        b = p.stat().st_size
        by_class[cls]["count"] += 1
        by_class[cls]["bytes"] += b
        by_class[cls]["tokens"] += tokens_estimate(text)
        by_class[cls]["files"].append(rel)
    return by_class



def census_report():
    rows = sorted(census().items(), key=lambda kv: -kv[1]["bytes"])
    print("=" * 72)
    print("全仓 Markdown 语料盘点（tracked，git ls-files，token 为字符启发式估算）")
    print("=" * 72)
    print(f"  {'类别':<9} {'文件数':>6} {'字节':>10} {'约 token':>9}")
    total_b = 0
    for cls, d in rows:
        print(f"  {cls:<9} {d['count']:>6} {d['bytes']:>10} {d['tokens']:>9}")
        total_b += d["bytes"]
    print(f"  {'合计':<9} {sum(d['count'] for _, d in rows):>6} {total_b:>10}")
    print()
    print("按需/入口阅读建议（不强制，仅供选择）：")
    print("  开工必读：仅 entry + 技能目录（名字+描述）。")
    print("  查规格/设计/PI/保存内容：spec 分类，按需。")
    print("  只查历史：history 分类 + PROJECT_STATE.md（单文件）。")
    print("  留档/记录：record 分类（决策/复盘，不读进开工链）。")
    print("  工具/模板：tooling 分类（不读进开工链）。")


def maybe_census(args):
    if args.census:
        census_report()
        return 0
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--check", action="store_true", help="超预算或发现坏引用时退出码 1")
    parser.add_argument("--catalog", action="store_true", help="只输出 Skills 目录")
    parser.add_argument("--census", action="store_true", help="全仓 markdown 语料盘点")
    args = parser.parse_args(argv)

    rc = maybe_census(args)
    if rc is not None:
        return rc
    report = audit()
    if args.catalog:
        print(json.dumps(report["catalog"], ensure_ascii=False, indent=2))
        return 0

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        return 0

    # 人读
    print("=" * 72)
    print("面向智能体的 Markdown 上下文审计")
    print("=" * 72)
    print("(注：token 为字符启发式估算，非真实 tokenizer。字节/字符数是确定的。)")
    print()
    print("默认阅读链（本次重写后）：")
    for row in report["default_chain"]:
        print(f"  {row['file']:55} {row['bytes']:>8} B  ≈{row['tokens']:>5} tok")
    print(f"  {'合计':55} {report['default_chain_bytes']:>8} B")
    print()
    print("重写前 memory/AGENTS.md §1 强制全量读取的 5 件套（历史 HEAD 实际值）：")
    for row in report["before_chain"]:
        print(f"  {row['file']:55} {row['bytes']:>8} B  ≈{row['tokens']:>5} tok")
    print(f"  {'合计':55} {report['before_chain_bytes_current_head']:>8} B")
    print("  历史值。重写前 memory/AGENTS.md §1 要求按顺序全量读取这 5 件；本次重写后链为下节 DEFAULT_READ。")
    print()
    print("预算：")
    for rel, d in report["budgets"].items():
        mark = "OK" if d["ok"] else "超预算"
        print(f"  {rel:55} {d['bytes']:>6} B  / {d['budget']:>5} B   {mark}")
    print()
    print("Skills 目录（名字+描述 = 系统提示里的固定负担）：")
    for row in report["catalog"]:
        err = "  ⚠ " + "; ".join(row["errors"]) if row.get("errors") else ""
        dlen = row.get("description_len") or 0
        print(f"  {row['name']:38} {str(dlen):>4} 字描述  {err}")
    print()
    total = sum(r.get("description_len", 0) or 0 for r in report["catalog"])
    print(f"目录合计：{total} 个描述字符（系统提示）；{report['default_chain_bytes']} B 默认阅读链")
    if report["checks"]:
        print()
        print("审计提醒：")
        for c in report["checks"]:
            print(f"  - {c}")
    if not report["ok"] and args.check:
        print("\n❌ 检查未通过。")
        return 1
    print("\n✅ 预算内，引用可解析" if report["ok"] else "\n⚠ 存在提醒（见上）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
