#!/usr/bin/env python3
"""面向智能体的 Markdown 上下文审计。

分别量测开发入口、远黛内置技能目录和按需资料；静态清单不能证明某次会话实际读了什么。

用法：
  python scripts/context_audit.py            人读审计报告
  python scripts/context_audit.py --json     机器读
  python scripts/context_audit.py --check    超预算或坏引用时退出码 1（CI 用）
  python scripts/context_audit.py --catalog  只看远黛内置技能目录
  python scripts/context_audit.py --census --json  逐文件大小与用途（Git 跟踪的文档和规则）

量测边界（重要）：字节数和字符数是确定性的；"token 估算" 只是启发式（CJK 每个字符约 1 个 token、
其余约每 4 个字符 1 个 token），真实计数需要目标模型的 tokenizer，未接入沙箱。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yuandai.skills import MAX_DESCRIPTION, _load_skill, skills_prompt

ROOT = Path(__import__("os").environ.get("CONTEXT_AUDIT_ROOT") or Path(__file__).resolve().parents[1])

# 默认阅读链：每次开工按指令必须读的文件。是否包含只取“第一段/最新检查点”由调用方判断，
# 本审计报告按“全量读取”上限和“本次重写后”两种口径分别给出数字。
DEFAULT_READ = [
    ("AGENTS.md（根）", "AGENTS.md", "always"),
]
# 首轮精简前的快照；浅克隆缺少历史时报告不可测。
BASELINE = "03c203134eb769c363304be68de99782be840926"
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
}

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


def catalog():
    """用产品的 YAML 解析和渲染逻辑，另对仓库内置技能执行严格校验。"""
    rows = []
    loaded = []
    for path in sorted((ROOT / 'skills').glob('*/SKILL.md')):
        skill, err = _load_skill(path, 'builtin')
        row = {"name": path.parent.name, "bytes": path.stat().st_size}
        rows.append(row)
        if not skill:
            row['errors'] = [err]
            continue
        loaded.append(skill)
        errors = list(skill.warnings)
        if not isinstance(skill.meta.get('name'), str) or not skill.meta['name'].strip():
            errors.append('缺少技能名')
        if len(' '.join(skill.meta['description'].split())) > MAX_DESCRIPTION:
            errors.append(f'描述超出 {MAX_DESCRIPTION} 字符')
        body = skill.body()
        for ref in sorted(set(re.findall(r'references/[A-Za-z0-9_./-]+\.md', body))):
            if not (path.parent / ref).is_file():
                errors.append(f'引用不存在：{ref}')
        row.update(name=skill.name, description=skill.description, description_len=len(skill.description),
                   tokens=tokens_estimate(body), errors=errors)
    return rows, skills_prompt(loaded)


def _git_show(ref_path: str):
    try:
        r = subprocess.run(["git", "show", f"{BASELINE}:{ref_path}"], capture_output=True,
                            cwd=ROOT, timeout=20)
        return r.stdout if r.returncode == 0 else None
    except Exception:  # noqa: BLE001
        return None


def audit():
    rows, prompt = catalog()
    report = {"ok": True, "checks": [], "budgets": {}, "default_chain": [], "before_chain": [], "catalog": rows,
              "baseline": BASELINE, "builtin_prompt_bytes": len(prompt.encode('utf-8'))}
    if not rows:
        report['ok'] = False
        report['checks'].append('缺少内置技能目录')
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
    for _, rel, _kind in DEFAULT_READ:
        p = ROOT / rel
        size = p.stat().st_size if p.exists() else 0
        report["default_chain"].append({"file": rel, "bytes": size, "tokens": tokens_estimate(p.read_text(encoding="utf-8")) if p.exists() else 0})
        chain += size
    report["default_chain_bytes"] = chain

    before = []
    for _, rel in READ_CHAIN_BEFORE:
        data = _git_show(rel)
        if data is None:
            before = []
            break
        before.append({"file": rel, "bytes": len(data), "tokens": tokens_estimate(data.decode('utf-8'))})
    report["before_chain"] = before
    report["before_chain_bytes"] = sum(b["bytes"] for b in before) if before else None

    for row in report["catalog"]:
        if row.get("errors"):
            report["ok"] = False
            report["checks"].append(f"目录异常 {row['name']}：{'; '.join(row['errors'])}")

    # 所有智能体入口 Markdown：相对引用必须可解析（缺失 = 写错了路径）
    for rel in ["AGENTS.md", "memory/README.md", "skills/README.md"]:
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
    for path in (ROOT / 'skills').glob('*/SKILL.md'):
        for target in broken_links(path.parent, path.read_text(encoding='utf-8', errors='replace')):
            report['ok'] = False
            report['checks'].append(f'坏引用在 {path.relative_to(ROOT)}：{target}')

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
    if rel == "AGENTS.md":
        return "entry"
    if Path(rel).name in ('AGENTS.md','CLAUDE.md','.cursorrules','copilot-instructions.md') or rel.endswith(('.mdc','.instructions.md')):
        return 'rule'
    if rel.startswith("skills/") or rel.endswith("/SKILL.md"):
        return "skill"
    if rel.startswith("docs/decisions/") or rel.startswith("docs/postmortems/"):
        return "record"
    if rel.startswith("docs/archive/") or "/archive/" in rel:
        return "history"
    if rel == "PROJECT_STATE.md" or rel == "memory/PROJECT_STATE.md":
        return "history"
    if rel.startswith('docs/research/'):
        return 'research'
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
    files = subprocess.check_output(["git", "ls-files", "-z", "*.md", "*.mdc", ".cursorrules", "*/.cursorrules"], cwd=ROOT).split(b"\x00")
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
        estimate = tokens_estimate(text)
        by_class[cls]["tokens"] += estimate
        by_class[cls]["files"].append({"path": rel, "bytes": b, "tokens_estimate": estimate})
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
    print("  开发入口：entry。远黛的内置技能目录另计。实际读取以会话记录为准。")
    print("  查规格/设计/PI/保存内容：spec 分类，按需。")
    print("  只查历史：history 分类 + PROJECT_STATE.md（单文件）。")
    print("  留档/记录：record 分类（决策/复盘，不读进开工链）。")
    print("  工具/模板：tooling 分类（不读进开工链）。")


def maybe_census(args):
    if args.census:
        if args.json:
            print(json.dumps(census(), ensure_ascii=not sys.stdout.isatty(), indent=2))
        else:
            census_report()
        return int(args.check and not audit()['ok'])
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
        print(json.dumps(report["catalog"], ensure_ascii=not sys.stdout.isatty(), indent=2))
        return int(args.check and not report['ok'])

    if args.json:
        print(json.dumps(report, ensure_ascii=not sys.stdout.isatty(), indent=2, default=str))
        return int(args.check and not report['ok'])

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
    print(f"重写前 PI 全量阅读链（{BASELINE[:7]}）：")
    for row in report["before_chain"]:
        print(f"  {row['file']:55} {row['bytes']:>8} B  ≈{row['tokens']:>5} tok")
    print(f"  合计 {report['before_chain_bytes']} B" if report['before_chain'] else '  历史快照不可用')
    print()
    print("预算：")
    for rel, d in report["budgets"].items():
        mark = "OK" if d["ok"] else "超预算"
        print(f"  {rel:55} {d['bytes']:>6} B  / {d['budget']:>5} B   {mark}")
    print()
    print("远黛运行时内置技能目录（假设全部启用，不计入开发入口）：")
    for row in report["catalog"]:
        err = "  ⚠ " + "; ".join(row["errors"]) if row.get("errors") else ""
        dlen = row.get("description_len") or 0
        print(f"  {row['name']:38} {str(dlen):>4} 字描述  {err}")
    print()
    total = sum(r.get("description_len", 0) or 0 for r in report["catalog"])
    print(f"目录合计：{total} 个描述字符；完整目录提示 {report['builtin_prompt_bytes']} B")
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
    # Windows 管道默认可能是 cp1252 或 GBK；调用方按 UTF-8 读取中文审计报告。
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
