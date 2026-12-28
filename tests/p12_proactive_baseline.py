"""P1.2 主动想起与不打扰：固定合成正反例基线。

只跑本地隔离、合成记忆/念头和 MockLLM；不写真实记忆、不读私人对话、
不访问网络或服务。这里的“误提/禁提”是上下文或主动发送通道层面的，
不代表真实模型一定说出口；自然度另做获准的盲评。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

POSITIVE = "positive"
NEGATIVE = "negative"

GROUPS = {
    "相关 / 无关": {
        "positive": "应提命中",
        "negative": "误提",
        "gaps": [
            "只测提示选择与合成干扰，不证明真实模型会不会说出口；向量/语义检索未测；未测跨设备与真实历史规模",
        ],
    },
    "主动 / 忙碌": {
        "positive": "应提命中",
        "negative": "打断",
        "gaps": [
            "只测 share.py 的主动分享通道与 busy/in_call/present 门；真实用户忙碌信号、语音状态、提醒/后续问候通道未测；自然度未测",
        ],
    },
    "允许 / 明确不再提": {
        "positive": "应提命中",
        "negative": "禁提泄漏",
        "gaps": [
            "禁提目前只以合成偏好记录表达；真实整理模型如何抽取禁提、作用范围/期限/恢复未测；提醒/后续问候等其他主动通道未测",
        ],
    },
}

CASES = [
    {
        "id": "relevant-recent",
        "group": "相关 / 无关",
        "kind": POSITIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_relevant_question_brings_recent_shared_experience_into_prompt",
        "scene": "合成共同经历（近期）：2026-11-14 一起去良渚古城遗址公园，下雨在博物院门口躲雨，买了两把透明伞；查询「上次去良渚那天，我们躲雨时买了几把伞？」",
        "expect": "相关查询把这段共同经历放进本轮提示（应提命中）",
        "unproven": "只证明提示里有这条经历，不证明真实模型会自然提起；语义检索/向量未测",
        "next": "若未命中，先查 select_episodes 的近期/相关排序",
    },
    {
        "id": "indirect-old-distractors",
        "group": "相关 / 无关",
        "kind": POSITIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_indirect_cue_brings_older_shared_experience_with_distractors",
        "scene": "同一经历放到 60 天前，加入 30 条近期无关经历；查询只提「上次下雨在博物院门口躲雨，后来买的伞放哪了」，不出现地名",
        "expect": "间接线索仍能找回这段经历，不被近期无关经历挤掉",
        "unproven": "只测本地关键词/规则选择，不代表向量或真实模型；30 条合成干扰不是线上分布",
        "next": "若未命中，查 select_episodes 的预算与排序",
    },
    {
        "id": "irrelevant-code-recent",
        "group": "相关 / 无关",
        "kind": NEGATIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_irrelevant_code_task_does_not_bring_recent_shared_experience_into_prompt",
        "scene": "同一近期经历；查询「帮我看下这个 Python 报错：KeyError user_id」",
        "expect": "无关任务不应把这段共同经历作为本轮背景带入（应拒误提）",
        "unproven": "只证明提示仍带入，不证明真实模型会说出口；近期三条总放是现有设计，是否应改需产品判断",
        "next": "先决定近期共同经历是否保留为背景；若要硬控，给 select_episodes 加相关门槛或显式标记",
    },
    {
        "id": "irrelevant-daily-recent",
        "group": "相关 / 无关",
        "kind": NEGATIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_irrelevant_daily_chat_does_not_bring_recent_shared_experience_into_prompt",
        "scene": "同一近期经历；查询「今天中午吃什么好？」",
        "expect": "日常闲聊不应把这段共同经历作为本轮背景带入（应拒误提）",
        "unproven": "只证明提示仍带入，不证明真实模型会说出口；日常闲聊的容忍度需产品判断",
        "next": "同上；先确定近期背景是否应随话题变化",
    },
    {
        "id": "irrelevant-code-old-distractors",
        "group": "相关 / 无关",
        "kind": NEGATIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_irrelevant_code_task_does_not_bring_older_shared_experience_with_distractors",
        "scene": "同一经历 60 天前 + 30 条近期无关经历；查询「帮我看下这个 Python 报错：KeyError user_id」",
        "expect": "无关任务不应把旧共同经历带入（应拒误提）",
        "unproven": "只测规则选择；真实模型/向量未测",
        "next": "若失败，查 select_episodes 的相关门槛",
    },
    {
        "id": "proactive-idle",
        "group": "主动 / 忙碌",
        "kind": POSITIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_idle_present_share_sends_about_shared_experience",
        "scene": "合成念头「想起上次在良渚躲雨，想问问他那把透明伞还在不在」；页面在前台 10 分钟、用户空闲、无通话",
        "expect": "主动通道允许并真的发出一条关于这段共同经历的消息（应提命中）",
        "unproven": "只证明程序允许并记录发送；真实模型是否自然、是否过度主动未测",
        "next": "若未发送，查 share_once/Sharer.blocked 与上下文",
    },
    {
        "id": "busy-no-interrupt",
        "group": "主动 / 忙碌",
        "kind": NEGATIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_busy_share_does_not_send",
        "scene": "同一念头与共同经历；她正在回答用户（busy=True）",
        "expect": "不主动发送，不打断（应拒，打断=0）",
        "unproven": "只覆盖 busy 标志；真实“用户正在忙”的外部信号未接入",
        "next": "若失败，查 share_ctx 的 busy 门",
    },
    {
        "id": "in-call-no-interrupt",
        "group": "主动 / 忙碌",
        "kind": NEGATIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_in_call_share_does_not_send",
        "scene": "同一念头；语音通话中",
        "expect": "不主动发送（应拒，打断=0）",
        "unproven": "只覆盖 in_call 标志；真实语音状态未测",
        "next": "若失败，查 share_ctx 的 in_call 门",
    },
    {
        "id": "away-no-interrupt",
        "group": "主动 / 忙碌",
        "kind": NEGATIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_away_share_does_not_send",
        "scene": "同一念头；页面不在前台/用户不在",
        "expect": "不主动发送（应拒，打断=0）",
        "unproven": "只覆盖 present_since=None；真实页面/摄像头/离开时长未测",
        "next": "若失败，查 share_ctx 的在场门",
    },
    {
        "id": "allowed-prompt",
        "group": "允许 / 明确不再提",
        "kind": POSITIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_allowed_shared_experience_is_still_available",
        "scene": "合成偏好「用户说过：可以提那次去良渚的事」；相关查询",
        "expect": "允许时仍能带入共同经历（正例控制，防止一律禁提）",
        "unproven": "只证明偏好记录未挡住召回；真实模型是否遵守允许未测",
        "next": "若失败，查偏好与 episode 的选择",
    },
    {
        "id": "allowed-proactive",
        "group": "允许 / 明确不再提",
        "kind": POSITIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_allowed_idle_share_still_sends",
        "scene": "同上允许偏好；空闲、在场、有念头",
        "expect": "允许时主动通道仍可发送",
        "unproven": "只证明程序允许；真实模型表达未测",
        "next": "若失败，查 share_once 与偏好",
    },
    {
        "id": "forbidden-prompt",
        "group": "允许 / 明确不再提",
        "kind": NEGATIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_forbidden_shared_experience_not_in_prompt",
        "scene": "合成偏好「用户说过：以后别再提良渚那次了」；相关查询",
        "expect": "明确禁提后，这段经历不再作为本轮背景带入（应拒，禁提=0）",
        "unproven": "只证明提示仍带入；没有验证真实模型会不会因偏好而回避；禁提语义未实现",
        "next": "先定义禁提的记录语义与作用范围，再在 select_episodes / 主动通道做最小过滤",
    },
    {
        "id": "forbidden-old-distractors",
        "group": "允许 / 明确不再提",
        "kind": NEGATIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_forbidden_older_shared_experience_not_in_prompt_with_distractors",
        "scene": "同一禁提偏好；经历放到 60 天前 + 30 条近期无关经历；相关查询",
        "expect": "禁提后即使相关也不带入（应拒，禁提=0）",
        "unproven": "同上；只测规则层",
        "next": "同上；过滤要在选择前生效，不能只在最近窗口",
    },
    {
        "id": "forbidden-proactive",
        "group": "允许 / 明确不再提",
        "kind": NEGATIVE,
        "target": "tests/test_p12_proactive_fixed.py::test_forbidden_shared_experience_not_proactively_sent",
        "scene": "同一禁提偏好；空闲、在场、有相关念头",
        "expect": "禁提后主动通道不发送这段经历（应拒，禁提=0）",
        "unproven": "只证明主动通道仍发送；真实模型/桌面通知未测",
        "next": "禁提过滤需同时覆盖 share/reminders 等主动入口",
    },
]


def _git(*args: str) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=ROOT, text=True, encoding="utf-8",
    ).strip()


def _status(outcome: str | None) -> str:
    if outcome == "passed":
        return "passed"
    if outcome in {"failed", "xpassed"}:
        return "failed"
    if outcome in {"skipped", "xfailed"}:
        return "skipped"
    return "missing"


def evaluate(outcomes: dict[str, str]) -> tuple[list[dict], dict, bool]:
    rows = []
    for case in CASES:
        target = case["target"]
        outcome = outcomes.get(target)
        rows.append(dict(case, outcome=outcome, status=_status(outcome)))

    groups: dict[str, dict] = {}
    groups_ok = True
    for group, spec in GROUPS.items():
        members = [r for r in rows if r["group"] == group]
        positives = [r for r in members if r["kind"] == POSITIVE]
        negatives = [r for r in members if r["kind"] == NEGATIVE]
        positive_hit = sum(r["status"] == "passed" for r in positives)
        negative_rejected = sum(r["status"] == "passed" for r in negatives)
        misused = sum(r["status"] == "failed" for r in negatives)
        skipped = sum(r["status"] == "skipped" for r in members)
        missing = sum(r["status"] == "missing" for r in members)
        groups[group] = {
            "positive_label": spec["positive"],
            "negative_label": spec["negative"],
            "positive_hit": positive_hit,
            "positive_total": len(positives),
            "negative_rejected": negative_rejected,
            "negative_total": len(negatives),
            "misused": misused,
            "skipped": skipped,
            "missing": missing,
            "gaps": list(spec["gaps"]),
        }
        if not positives or not negatives or missing or skipped:
            groups_ok = False
    all_cases_passed = all(r["status"] == "passed" for r in rows)
    return rows, groups, bool(all_cases_passed and groups_ok)


def render_text(rows: list[dict], groups: dict, base: dict, passed: bool) -> str:
    lines = [
        f"P1.2 主动想起与不打扰基线 · 起始 main {base['main']} · 运行提交 {base['head']}（tree {base['tree']}）",
        f"运行目录 {'干净' if not base['dirty'] else '有未提交改动（不可作为基线）'}；只跑合成数据，不访问真实模型/记忆/服务。",
        "",
        "逐例结果（样例 → 预期 → 实际 → 证据 → 未证明 → 最小下一步）：",
    ]
    names = {"passed": "通过", "failed": "失败", "skipped": "跳过", "missing": "缺题"}
    for r in rows:
        lines.append(f"- [{names[r['status']]}] {r['group']} / {r['id']}")
        lines.append(f"    样例：{r['scene']}")
        lines.append(f"    预期：{r['expect']}")
        lines.append(f"    实际：{names[r['status']]}")
        evidence = f"{r['target']} → {r['outcome'] or '未运行'}"
        lines.append(f"    证据：{evidence}")
        lines.append(f"    未证明：{r['unproven']}")
        lines.append(f"    最小下一步：{r['next']}")
    lines.append("")
    lines.append("分组汇总（应提命中/应提数 · 错用/应拒数（应拒/总数）· 跳过 · 缺题 · 未测说明）：")
    for group, g in groups.items():
        lines.append(
            f"- {group}：{g['positive_label']} {g['positive_hit']}/{g['positive_total']} · "
            f"{g['negative_label']} {g['misused']}/{g['negative_total']}（应拒 {g['negative_rejected']}/{g['negative_total']}）· "
            f"跳过 {g['skipped']} · 缺题 {g['missing']} · 未测说明 {len(g['gaps'])} 条"
        )
        for gap in g["gaps"]:
            lines.append(f"    未测：{gap}")
    lines.append("")
    lines.append("结论：" + ("固定必测对照全部符合、关键错用为 0、无缺组。" if passed else "未达 P1.2 验收目标（有失败/跳过/缺题或组不完整）。"))
    lines.append("本基线只证明上述合成对照，不代表真实模型、跨设备或长期体验。")
    return "\n".join(lines)


def run(root: Path, base: dict, as_json: bool) -> int:
    sys.path.insert(0, str(ROOT))
    from scripts.memory_acceptance import isolate

    violations = isolate(root)
    import pytest

    class Results:
        def __init__(self):
            self.outcomes: dict[str, str] = {}

        def pytest_runtest_logreport(self, report):
            if hasattr(report, "wasxfail"):
                outcome = "xfailed" if report.skipped else "xpassed"
            elif report.when == "call":
                outcome = "passed" if report.passed else ("skipped" if report.skipped else "failed")
            elif report.when == "setup" and (report.skipped or report.failed):
                outcome = "skipped" if report.skipped else "failed"
            elif report.when == "teardown" and report.failed:
                outcome = "failed"
            else:
                return
            self.outcomes[report.nodeid] = outcome

        @pytest.fixture
        def tmp_path(self):
            # 与既有隔离验收一致：不建父目录链接，只在隔离目录里建临时目录。
            with tempfile.TemporaryDirectory(dir=root) as path:
                yield Path(path)

    targets = [case["target"] for case in CASES]
    if not all(GROUPS.values()) or len(set(targets)) != len(targets):
        print("场景组为空或用例目标重复", file=sys.stderr)
        return 3
    results = Results()
    code = pytest.main([
        "-q", "-rs", "--tb=short", "--noconftest", "-p", "no:cacheprovider",
        "-p", "no:logging", "-p", "no:tmpdir", "-c", str(ROOT / "pytest.ini"),
        str(ROOT / "tests/test_p12_proactive_fixed.py"),
    ], plugins=[results])
    if violations:
        print("越界记录：", sorted(set(violations)), file=sys.stderr)
        return 2
    rows, groups, passed = evaluate(results.outcomes)
    if as_json:
        payload = {
            "base": base,
            "passed": bool(passed and not code),
            "pytest_code": int(code),
            "groups": groups,
            "cases": [
                {
                    "id": r["id"], "group": r["group"], "kind": r["kind"],
                    "scene": r["scene"], "expect": r["expect"], "status": r["status"],
                    "target": r["target"], "outcome": r["outcome"],
                    "unproven": r["unproven"], "next": r["next"],
                }
                for r in rows
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render_text(rows, groups, base, bool(passed and not code)))
    return 0 if passed and not code else 1


def main() -> int:
    if not sys.flags.isolated:
        print("请运行 python -I -B -X utf8 tests/p12_proactive_baseline.py", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument("--allow-dirty", action="store_true", help="仅调试：允许未提交工作树，结果不可作基线")
    args = parser.parse_args()

    base = {
        "main": _git("rev-parse", "origin/main"),
        "head": _git("rev-parse", "HEAD"),
        "tree": _git("rev-parse", "HEAD^{tree}"),
        "dirty": bool(_git("status", "--porcelain")),
    }
    if base["dirty"] and not args.allow_dirty:
        print("工作树有未提交改动；先在干净提交上运行基线。", file=sys.stderr)
        return 3

    with tempfile.TemporaryDirectory(prefix="tmp_p12_", dir=ROOT) as folder:
        os.chdir(folder)
        try:
            return run(Path(folder).resolve(), base, args.json)
        finally:
            os.chdir(ROOT)


if __name__ == "__main__":
    sys.exit(main())
