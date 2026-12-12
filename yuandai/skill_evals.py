"""评估一个 Skill 有没有用：同样的任务，用这个 Skill 做一遍、不用做一遍，比较结果。

格式按开放标准（https://agentskills.io/skill-creation/evaluating-skills）：技能文件夹里的
evals/evals.json：
    {"skill_name": "...", "evals": [
        {"id": 1, "prompt": "用户会怎么说", "expected_output": "好结果是什么样",
         "files": ["evals/files/data.csv"],            # 可选：任务要用的文件（相对于技能文件夹）
         "assertions": ["输出里有柱状图", "..."]}]}     # 可选：可以客观核对的条件

每个用例跑两次，都从干净的环境开始（临时工作目录、临时数据目录、没有记忆、没有对话上下文）：
- with_skill：只装这一个技能，不告诉她用不用，由她自己判断（和平时一样）。所以结果同时反映
  “她会不会想到用它”（描述写得清不清楚）和“用了有没有帮助”（内容好不好），报告里分开列出她用上了几次；
- without_skill：一个技能都不装。
然后由评分员（不带对话上下文，只看结果）逐条判断 assertions 是否做到，并给出依据；
没写 assertions 的用例只按 expected_output 给一个整体判断。
记录每次的用时、模型调用次数和 token（接口报告了才有）。

这是评估“技能”，不是给她出考题：结果不会写进她的记忆，也不会改她的做法。
报告存在 data/skill-evals/<技能名>/<时间>.json，带技能的版本和指纹（改过技能可以对比前后）。
"""
from __future__ import annotations

import dataclasses
import json
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from .agent import Agent
from .config import Settings
from .extensions import SkillsOnly
from .memory import FileMemoryService
from .skills import SkillLibrary
from .verify import parse_verdict

MAX_CASES = 50
MAX_OUTPUT_CHARS = 12_000

GRADER_PROMPT = """你是评分员，只根据给出的证据判断一个 AI 助手完成任务的结果。
逐条核对“检查条件”：做到了 passed=true，没做到或证据不足 passed=false；evidence 写具体依据（引用输出里的内容），
不要只写“做到了”。条件说的是“有某个东西”时，必须真的看到它；只是名字对、内容不对，也算没做到。
不要因为措辞、风格扣分。
只输出一个 JSON 对象：
{"results": [{"text": "检查条件原文", "passed": true, "evidence": "依据"}], "summary": "一句话总体评价"}"""

OVERALL_PROMPT = """你是评分员，只根据给出的证据判断一个 AI 助手完成任务的结果是否符合“期望的结果”。
只看实质，不要因为措辞、风格扣分；证据不足时判 fail。
只输出一个 JSON 对象：{"verdict": "pass 或 fail", "reason": "一句话依据", "problems": []}"""


# ---------------------------------------------------------------- 读取

def load_evals(skill_dir: Path) -> dict:
    """读 evals/evals.json 并检查格式。出错抛 ValueError（中文原因）。"""
    path = skill_dir / "evals" / "evals.json"
    if not path.is_file():
        raise ValueError("这个 Skill 没有 evals/evals.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise ValueError(f"evals/evals.json 不是合法的 JSON（第 {e.lineno} 行）：{e.msg}") from e
    if not isinstance(data, dict):
        raise ValueError("evals/evals.json 顶层必须是对象")
    skill_name = str(data.get("skill_name") or "").strip()
    if skill_name != skill_dir.name:
        raise ValueError(f"skill_name 应与技能文件夹同名（{skill_dir.name}），当前是 {skill_name!r}")
    cases = data.get("evals")
    if not isinstance(cases, list) or not cases:
        raise ValueError("evals/evals.json 里没有 evals 列表")
    if len(cases) > MAX_CASES:
        raise ValueError(f"一次最多 {MAX_CASES} 个用例")
    ids, out = set(), []
    for i, c in enumerate(cases, 1):
        if not isinstance(c, dict) or not str(c.get("prompt") or "").strip():
            raise ValueError(f"第 {i} 个用例缺少 prompt")
        cid = c.get("id", i)
        if not isinstance(cid, int) or isinstance(cid, bool) or cid < 1:
            raise ValueError(f"第 {i} 个用例的 id 必须是正整数")
        if cid in ids:
            raise ValueError(f"第 {i} 个用例的 id 重复了：{cid}")
        ids.add(cid)
        files = c.get("files") or []
        assertions = c.get("assertions") or []
        if not isinstance(files, list) or not isinstance(assertions, list):
            raise ValueError(f"第 {i} 个用例的 files 和 assertions 必须是列表")
        if assertions and not all(str(a).strip() for a in assertions):
            raise ValueError(f"第 {i} 个用例的 assertions 不能有空字符串")
        root = skill_dir.resolve()
        for f in files:
            p = (skill_dir / str(f)).resolve()
            if root not in p.parents or not p.is_file():
                raise ValueError(f"第 {i} 个用例要用的文件 {f} 不在技能文件夹里，或者不存在")
        out.append({"id": cid, "prompt": str(c["prompt"]).strip(),
                    "expected_output": str(c.get("expected_output") or "").strip(),
                    "files": [str(f) for f in files], "assertions": [str(a).strip() for a in assertions if str(a).strip()]})
    return {"skill_name": skill_name, "evals": out}


# ---------------------------------------------------------------- 运行一次

def _outputs(work: Path, inputs: set[str]) -> list[dict]:
    """任务结束后工作目录里新写出或改过的文件（给评分员看）。"""
    out, budget = [], MAX_OUTPUT_CHARS
    for f in sorted(work.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(work).as_posix()
        original = work.parent / "inputs" / rel
        if rel in inputs and original.is_file() and original.read_bytes() == f.read_bytes():
            continue                                    # 原样没动的输入文件不用看
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            out.append({"path": rel, "text": f"（二进制文件，{f.stat().st_size} 字节）", "input": rel in inputs})
            continue
        piece = text[:max(500, budget)]
        budget -= len(piece)
        out.append({"path": rel, "text": piece + ("…（已截断）" if len(piece) < len(text) else ""), "input": rel in inputs})
    return out


def run_once(skill_dir: Path, case: dict, with_skill: bool, settings: Settings,
             llm_factory: Callable[[Settings], Any], should_stop: Callable[[], bool] | None = None) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="yuandai-skill-eval-"))
    work, data, inputs_dir = tmp / "work", tmp / "data", tmp / "inputs"
    work.mkdir()
    inputs: set[str] = set()
    for f in case["files"]:
        src = skill_dir / f
        name = Path(f).name
        shutil.copyfile(src, work / name)
        inputs_dir.mkdir(exist_ok=True)
        shutil.copyfile(src, inputs_dir / name)
        inputs.add(name)
    s = dataclasses.replace(settings, working_dir=work, data_dir=data, tidy=False, meaning={},
                            allow_read_outside_root=False, allow_write_outside_root=False)
    lib_root = tmp / "skills"
    lib_root.mkdir()
    name = skill_dir.name
    if with_skill:
        shutil.copytree(skill_dir, lib_root / name, ignore=shutil.ignore_patterns("evals", ".git"))
    library = SkillLibrary(None, lib_root, data / "skills-state.json", external_dirs=[])
    llm = llm_factory(s)
    agent = Agent(s, llm, memory=FileMemoryService(s.memory_file), extensions=SkillsOnly(library))
    agent.progress = lambda _l: None
    tools: list[str] = []

    def on_step(step) -> None:
        if step.kind == "tool_call":
            tools.append(step.data.get("name", ""))

    prompt = case["prompt"]
    if inputs:
        prompt += "\n\n（要用的文件已经放在工作目录里：" + "、".join(sorted(inputs)) + "）"
    usage0 = dict(getattr(llm, "usage", {}) or {})
    t0 = time.time()
    try:
        r = agent.chat(prompt, on_step=on_step, should_stop=should_stop)
        answer, status, error, calls = r.answer, r.status, r.error, r.model_calls + r.verify_calls
        used = r.skills
    except Exception as e:  # noqa: BLE001 — 一个用例出错不能中断整次评估
        answer, status, error, calls, used = "", "failed", f"{type(e).__name__}: {e}", 0, []
    seconds = round(time.time() - t0, 1)
    usage = getattr(llm, "usage", None)
    tokens = None
    if isinstance(usage, dict) and usage.get("reported", 0) > usage0.get("reported", 0):
        tokens = int(usage.get("total_tokens", 0)) - int(usage0.get("total_tokens", 0))
    outputs = _outputs(work, inputs)
    shutil.rmtree(tmp, ignore_errors=True)
    return {"with_skill": with_skill, "answer": (answer or "")[:4000], "status": status, "error": (error or "")[:500],
            "tools": tools, "skills_used": used, "model_calls": calls, "seconds": seconds, "tokens": tokens,
            "outputs": [{"path": o["path"], "chars": len(o["text"])} for o in outputs], "_outputs": outputs}


# ---------------------------------------------------------------- 评分

def _evidence(case: dict, run: dict) -> str:
    parts = [f"## 任务\n{case['prompt']}"]
    if case["expected_output"]:
        parts.append(f"## 期望的结果\n{case['expected_output']}")
    parts.append(f"## 助手的最终回答（状态：{run['status']}）\n{run['answer'] or run['error'] or '（空）'}")
    if run["_outputs"]:
        parts.append("## 助手写出或改过的文件")
        for o in run["_outputs"]:
            parts.append(f"### {o['path']}\n{o['text']}")
    else:
        parts.append("## 助手写出或改过的文件\n（没有）")
    parts.append(f"## 用过的工具\n{'、'.join(run['tools']) or '（没有）'}")
    return "\n\n".join(parts)


def _parse_results(text: str, assertions: list[str]) -> tuple[list[dict], str]:
    import re
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        data = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        data = None
    got = data.get("results") if isinstance(data, dict) else None
    out = []
    for i, a in enumerate(assertions):
        item = got[i] if isinstance(got, list) and i < len(got) and isinstance(got[i], dict) else None
        if item is None:
            out.append({"text": a, "passed": False, "evidence": "评分员没有给出这一条的判断"})
        else:
            out.append({"text": a, "passed": item.get("passed") is True,
                        "evidence": str(item.get("evidence") or "")[:400]})
    summary = str(data.get("summary") or "")[:300] if isinstance(data, dict) else "评分员的回复无法解析"
    return out, summary


def grade(grader, case: dict, run: dict) -> dict:
    """返回 {assertions:[{text, passed, evidence}], passed, total, summary}。评分出错算全部没做到，并写明原因。"""
    evidence = _evidence(case, run)
    try:
        if case["assertions"]:
            listed = "\n".join(f"{i}. {a}" for i, a in enumerate(case["assertions"], 1))
            resp = grader.chat([{"role": "system", "content": GRADER_PROMPT},
                                {"role": "user", "content": f"{evidence}\n\n## 检查条件（逐条判断，按顺序输出）\n{listed}"}])
            results, summary = _parse_results(resp.get("content") or "", case["assertions"])
        else:
            resp = grader.chat([{"role": "system", "content": OVERALL_PROMPT},
                                {"role": "user", "content": evidence}])
            v = parse_verdict(resp.get("content"))
            results = [{"text": "符合期望的结果", "passed": v["verdict"] == "pass", "evidence": v["reason"]}]
            summary = v["reason"]
    except Exception as e:  # noqa: BLE001
        items = case["assertions"] or ["符合期望的结果"]
        results = [{"text": a, "passed": False, "evidence": f"评分出错：{type(e).__name__}: {e}"[:300]} for a in items]
        summary = "评分出错"
    passed = sum(1 for r in results if r["passed"])
    return {"assertions": results, "passed": passed, "total": len(results), "summary": summary}


# ---------------------------------------------------------------- 整次评估

def _side(runs: list[dict]) -> dict:
    passed = sum(r["grading"]["passed"] for r in runs)
    used = sum(1 for r in runs if r.get("skills_used"))
    total = sum(r["grading"]["total"] for r in runs)
    toks = [r["tokens"] for r in runs if r["tokens"] is not None]
    return {"passed": passed, "total": total, "pass_rate": round(passed / total, 3) if total else 0.0,
            "seconds": round(sum(r["seconds"] for r in runs) / len(runs), 1) if runs else 0.0,
            "tokens": round(sum(toks) / len(toks)) if toks and len(toks) == len(runs) else None,
            "model_calls": round(sum(r["model_calls"] for r in runs) / len(runs), 1) if runs else 0.0,
            "failed_runs": sum(1 for r in runs if r["status"] not in ("completed", "partial")),
            "runs": len(runs), "used_skill": used}


def summarize(cases: list[dict]) -> dict:
    w = _side([c["with_skill"] for c in cases if c.get("with_skill")])
    wo = _side([c["without_skill"] for c in cases if c.get("without_skill")])
    delta = round(w["pass_rate"] - wo["pass_rate"], 3)
    if not cases:
        verdict = "没有跑完任何用例"
    elif w["failed_runs"] or wo["failed_runs"]:
        verdict = "有的用例没跑完（多半是模型连接问题），结论仅供参考"
    elif w["used_skill"] == 0:
        verdict = "她一次都没想到用这个 Skill：多半是描述没写清楚“什么时候用”，可以改描述再评估"
    elif delta > 0:
        verdict = "装了这个 Skill 结果更好" + ("" if w["used_skill"] == w["runs"] else
                                           f"（但 {w['runs']} 次里她只想到用了 {w['used_skill']} 次，描述可以写得更清楚）")
    elif delta < 0:
        verdict = "装了这个 Skill 结果反而更差，说明可能要改"
    else:
        verdict = "装不装这个 Skill 结果一样：可能是模型本来就会，或者用例太简单"
    return {"with_skill": w, "without_skill": wo, "delta": delta, "verdict": verdict}


def run_skill_evals(skill, settings: Settings, llm_factory: Callable[[Settings], Any], grader,
                    on_progress: Callable[[dict], None] | None = None,
                    should_stop: Callable[[], bool] | None = None, ids: list | None = None) -> dict:
    suite = load_evals(skill.path)
    cases_def = [c for c in suite["evals"] if ids is None or c["id"] in ids]
    stop = should_stop or (lambda: False)
    started = time.strftime("%Y-%m-%d %H:%M:%S")
    cases: list[dict] = []
    total = len(cases_def) * 2
    done = 0
    aborted = ""
    for case in cases_def:
        entry = {"id": case["id"], "prompt": case["prompt"], "expected_output": case["expected_output"],
                 "assertions": case["assertions"]}
        for side in ("with_skill", "without_skill"):
            if stop():
                aborted = "你点了停止"
                break
            if on_progress:
                on_progress({"index": done, "total": total, "current": f"用例 {case['id']}（{'用' if side == 'with_skill' else '不用'}这个 Skill）",
                             "cases": cases})
            run = run_once(skill.path, case, side == "with_skill", settings, llm_factory, stop)
            run["grading"] = grade(grader, case, run)
            run.pop("_outputs", None)
            entry[side] = run
            done += 1
        if aborted:
            if entry.get("with_skill") and entry.get("without_skill"):
                cases.append(entry)
            break
        cases.append(entry)
    report = {"skill": skill.name, "version": skill.version, "fingerprint": skill.fingerprint(),
              "source": skill.source, "model": settings.model, "started": started,
              "finished": time.strftime("%Y-%m-%d %H:%M:%S"), "aborted": aborted,
              "cases": cases, "summary": summarize(cases)}
    if on_progress:
        on_progress({"index": done, "total": total, "current": "", "cases": cases})
    return report


def reports_dir(data_dir: Path, skill: str) -> Path:
    return data_dir / "skill-evals" / skill


def save_report(report: dict, data_dir: Path) -> Path:
    d = reports_dir(data_dir, report["skill"])
    d.mkdir(parents=True, exist_ok=True)
    path = d / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    n = 1
    while path.exists():
        path = d / (time.strftime("%Y%m%d-%H%M%S") + f"-{n}.json")
        n += 1
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def list_reports(data_dir: Path, skill: str) -> list[dict]:
    out = []
    d = reports_dir(data_dir, skill)
    for f in sorted(d.glob("*.json"), reverse=True) if d.is_dir() else []:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        out.append({"id": f.stem, "started": r.get("started"), "version": r.get("version"),
                    "fingerprint": r.get("fingerprint"), "model": r.get("model"), "aborted": r.get("aborted"),
                    "cases": len(r.get("cases") or []), "summary": r.get("summary")})
    return out


def load_report(data_dir: Path, skill: str, report_id: str) -> dict | None:
    import re
    if not re.fullmatch(r"[\w-]+", report_id or ""):
        return None
    f = reports_dir(data_dir, skill) / f"{report_id}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
