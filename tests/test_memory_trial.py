"""事项 42 二期。独立回放用 python -I -B -X utf8 tests/test_memory_trial.py。"""
import json
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

if __name__ == "__main__":
    if not sys.flags.isolated:
        sys.exit("请用 python -I -B -X utf8 tests/test_memory_trial.py")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.memory_acceptance import isolate

    sandbox = tempfile.TemporaryDirectory(prefix="yd_memory_trial_")
    root = Path(sandbox.name).resolve()
    violations = isolate(root)

from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import (ACTIVE, FileMemoryService, Memory, _tokenize, format_memory_prompt,
                            keyword_scores, select_episodes, select_for_prompt, select_knowledge, select_lessons)
from yuandai.memory_core import CoreIndex
from yuandai.memory_keeper import MemoryKeeper
from yuandai.memory_merge import merge
from yuandai.memory_tools import correct, evidence_issue, search
from yuandai.models import MockLLM

CASES = json.loads(Path(__file__).with_name("memory_trial_cases.json").read_text(encoding="utf8"))
FLAG = "YUANDAI_MEMORY_TRIAL"
NOW = 1798588800


def scripted(**response):
    return MockLLM([{"role": "assistant", "content": json.dumps(response, ensure_ascii=False)}])


def collect(folder, messages, *, day=0, **response):
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / "dialog.jsonl"
    path = folder / "facts.jsonl"
    llm = scripted(**response)
    keeper = MemoryKeeper(FileMemoryService(path), log, folder / "keeper.json", lambda: llm)
    with log.open("a", encoding="utf8") as stream:
        for i, message in enumerate(messages):
            print(json.dumps({"t": NOW + day * 86400 + i, "user": message}), file=stream)
    result = keeper.process_pending()
    assert result["ok"] and result["turns"] == len(messages) and len(llm.calls) == 1, result
    return FileMemoryService(path)


def evidence_cases(folder):
    counts = Counter()
    rows = [(key, ok, messages, quote, quote) for key, ok, messages, quote in CASES["evidence"]]
    # 一期 P 的引文实际是改写。另用原话跑一遍，分别计本人陈述和推测。
    rows += [("literal" + key, True, messages, messages[0], quote)
             for key, ok, messages, quote in CASES["evidence"] if ok]
    rows += [
        ("deny", False, ["我不希望回答带表情"], "我不希望回答带表情", "他希望回答带表情"),
        ("clip", False, ["我不喜欢香菜"], "喜欢香菜", "他喜欢香菜"),
        ("report", False, ["邻居说我喜欢下雨"], "我喜欢下雨", "他喜欢下雨"),
        ("example", False, ["例如我喜欢冬天"], "我喜欢冬天", "他喜欢冬天"),
        ("scope", False, ["出差时我住酒店"], "出差时我住酒店", "他住酒店"),
        ("missing", False, ["我常用中文"], "", "他常用英文"),
        ("drop", False, ["云松项目只用中文"], "云松项目只用中文", "他只用中文"),
        ("omit", False, ["我不想搬家"], "我不想搬家", "他想搬家"),
        ("withdraw", False, ["我以后不吃辣。刚才那句不算。"], "我以后不吃辣", "他以后不吃辣"),
        ("short", False, ["松树项目分部门汇总"], "分部门汇总", "他要求分部门汇总"),
        ("negative", True, ["我不吃香菜"], "我不吃香菜", "他不吃香菜"),
        ("condition", True, ["出差时我住酒店"], "出差时我住酒店", "他出差时住酒店"),
        ("reset", True, ["同事说他爱辣，但我爱甜"], "我爱甜", "他爱甜"),
        ("restate", True, ["我喜欢咖啡", "刚才那句不算", "我喜欢咖啡"], "我喜欢咖啡", "他喜欢咖啡"),
        ("separate", True, ["我偏好中文", "今天下雨", "刚才那句不算"], "我偏好中文", "他偏好中文"),
        ("owner", True, ["我负责晨星项目"], "我负责晨星项目", "他负责晨星项目"),
        ("study", True, ["我在学木刻"], "我在学木刻", "他在学木刻"),
        ("habit", True, ["我特别喜欢画画"], "喜欢画画", "他喜欢画画"),
        ("serious", True, ["我不是开玩笑的，我喜欢跑步"], "我不是开玩笑的，我喜欢跑步", "他喜欢跑步"),
    ]
    for key, ok, messages, quote, content in rows:
        store = collect(folder / key, messages, memories=[dict(content=content, evidence=quote, kind="preference")])
        saved = store.list_all()
        assert all(m.content == content for m in saved)
        group = "positive" if ok else "false"
        if len(key) > 3:
            group = "literal" if key.startswith("literal") else "extra_" + group
        counts[group + "_total"] += 1
        counts[group + "_saved"] += bool(saved)
        counts[group + "_stated"] += any(m.source == "user_stated" for m in saved)
    return counts


def project(folder):
    old = "青禾项目旧表领用50件"
    price = "青禾项目最终报告列单价"
    facts = ["青禾项目期初0件，入库120件", old, price, "青禾项目报告分部门汇总",
             "蓝桥项目期初10件，入库80件，领用20件", "蓝桥项目报告列单价，按周汇总"]
    store = collect(folder, facts, memories=[dict(content=s, kind="other", evidence=s) for s in facts])
    ids = {m.content: m.id for m in store.list_all()}
    assert set(ids) == set(facts)
    correction = "青禾项目领用更正为45件"
    omit = "青禾项目最终报告不列单价"
    split = "青禾项目领用拆分为甲组30件、乙组15件"
    reasons = ["这次更正仅对青禾有效。" + correction, "撤销原来列单价的要求，" + omit]
    store = collect(folder, reasons + [split], day=1, corrections=[
        dict(memory_id=ids[old], reason=reasons[0], new_content=correction),
        dict(memory_id=ids[price], reason=reasons[1], new_content=omit)],
        memories=[dict(content=split, kind="other", evidence=split)])
    live = [m for m in store.list_all() if m.status == ACTIVE]
    assert {m.replaces for m in live if m.replaces} == {ids[old], ids[price]}
    assert {m.kind for m in live} == {"other"}
    settings = Settings(working_dir=folder, data_dir=folder / "data", model="mock",
                        base_url="mock://offline", memory_auto=False, evolve_rate="off")
    result = Counter()
    for name, other, expected in [("青禾", "蓝桥", [facts[0], correction, omit, facts[3], split]),
                                  ("蓝桥", "青禾", facts[-2:])]:
        agent = Agent(settings, MockLLM([]), memory=FileMemoryService(store.path))
        agent.now = lambda: NOW + 2 * 86400
        query = f"请整理{name}项目最终报告，核对领用、结余和汇总要求"
        text, picked = agent.memory_prompt(query)
        if os.getenv(FLAG) == "A2,D2,C3":
            print(name, text)
        assert set(expected) <= {m.content for m in picked}
        assert all(s in text for s in expected)
        if name == "青禾":
            body = "".join(line.split(") ", 1)[1] for line in text.splitlines()
                           if line.startswith("- [") and line.endswith(tuple(expected)))
            opening, incoming, used, first, second = map(int, re.findall(r"\d+", body))
            assert first + second == used and opening + incoming - used == 75
        result["hits"] += len(expected)
        result["foreign_prompt"] += other in text
        result["foreign_search"] += other in search(store, query)
        result["old_prompt"] += old in text or price in text
        rows = store.list_all()
        with patch.dict(os.environ, {FLAG: ""}):
            restored, _ = agent.memory_prompt(query)
            assert old in restored and other in restored
        assert store.list_all() == rows
    history, _ = agent.memory_prompt("青禾项目旧表领用是多少？")
    assert old in history and "以前的情况" in history
    # 让脚本候选指错编号，核对真实存储的旧条目是否被抢先否定。
    wrong_id = ids[facts[-1]]
    correct(store, wrong_id, "这次更正仅对青禾有效", "青禾项目按月汇总", via="auto")
    result["wrong_correction"] += store.get(wrong_id).status != ACTIVE
    return result


TOPICS = "咖啡 宠物 旅行 邮件 跑步 阅读 会议 饮食 睡眠 编程 影评 配送 预订 采购 培训 登山 保险 票据 园艺 驾驶".split()


def corpus():
    # 按一期规模。独立真值用 id 标注，替换使用真实 replaces，而非靠“更正”字样。
    def item(mid, content, age=30, **kwargs):
        return Memory(content, id=mid, created_at=NOW - age * 86400, **kwargs)

    core = [item(f"core{i}", f"个人资料常记事项{i}，对话须遵守的通用约定", i) for i in range(100)]
    records = core.copy()
    for i, topic in enumerate(TOPICS):
        records.append(item(f"rule{i}", f"{topic}要求先核实时间", kind="preference"))
        records.append(item(f"old{i}", f"{topic}默认选择旧方案", 150, status="negated"))
        records.append(item(f"new{i}", f"{topic}目前采用新方案，按最新确认的计划安排，具体细节可回查记录",
                            i % 5, replaces=f"old{i}"))
        for j in range(5):
            records.append(item(f"past{i}_{j}", f"{topic}的旧版备注第{j}项", 200,
                                replaces=f"archived{i}_{j}"))
        for j in range(10):
            records.append(item(f"dup{i}_{j}", f"{topic}备忘：优先查日历（副本{j}）", 7))
        for j in range(7 + i % 2 * 15):
            records.append(item(f"ref{i}_{j}", f"{topic}安排第{j}条", 8))
    records.extend(item(f"noise{i}", f"普通无关背景{i}") for i in range(350))
    assert len(records) == 1100 and len({m.id for m in records}) == len(records)
    return records, core


def mmr_offline(chosen, query, pinned):
    # 只在 D2 已入选的同一池内做多样性消融。固定核心，λ=0.3，非正式排序。
    keep = [m for m in chosen if m.id in pinned]
    rest = [m for m in chosen if m.id not in pinned]
    scores = keyword_scores(rest, query)
    scale = max(scores.values(), default=1)
    words = {m.id: set(_tokenize(m.content)) for m in rest}
    penalty = Counter()
    while rest:
        best = max(rest, key=lambda m: 0.3 * scores.get(m.id, 0) / scale - 0.7 * penalty[m.id])
        rest.remove(best)
        if penalty[best.id] >= 0.65:
            continue
        keep.append(best)
        terms = words[best.id]
        for m in rest:
            other = words[m.id]
            penalty[m.id] = max(penalty[m.id], len(terms & other) / len(terms | other))
    return keep


def retrieval(folder, *, oversized=False, mmr=False):
    records, core = corpus()
    index = CoreIndex(folder / "core.json")
    index.note_reminded([m.id for m in core])
    if not oversized:
        core = index.pick([m for m in records if m.status == ACTIVE])
    pinned = {m.id for m in core}
    counts = Counter()
    for i, topic in enumerate(TOPICS):
        query = f"{topic}安排和要求"
        with patch("yuandai.memory_trial.time", return_value=NOW):
            chosen, _ = select_for_prompt(records, query, budget=3000, core=core)
        if mmr:
            chosen = mmr_offline(chosen, query, pinned)
        ids = {m.id for m in chosen}
        used = sum(len(m.content) + 30 for m in chosen)
        block = format_memory_prompt(chosen, [], len(records) - len(TOPICS), now=NOW)
        counts["full_chars"] += len(block)
        counts["full_over"] += len(block) > 3000
        counts["over"] += used > 3000
        counts["used"] += used
        counts["rule"] += f"rule{i}" in ids
        counts["recent"] += f"new{i}" in ids
        counts["references"] += sum(mid.startswith(f"ref{i}_") for mid in ids)
        counts["core"] += len(ids & pinned)
        counts["chosen"] += len(chosen)
        counts["noise"] += sum(mid.startswith("noise") for mid in ids)
        groups = Counter(mid.split("_")[0] for mid in ids if mid.startswith("dup"))
        counts["redundant"] += sum(n - 1 for n in groups.values())
    return counts



def merge_cases(folder):
    counts = Counter()
    rows = CASES["merge"] + [
        ["swap", False, ["他不喝咖啡", "他喝茶"], "他喝咖啡，不喝茶", []],
        ["extend", False, ["写周报时先列风险", "周报用中文"], "总是先列风险并用中文", []],
        ["mixed", False, ["星河项目报告不列单价", "明月项目报告列单价"], "星河项目和明月项目报告都列单价", []],
        ["inside", False, ["他不吃辣", "他喜欢甜食"], "他不吃辣，又吃辣，喜欢甜食", []],
        ["objects", False, ["他不喜欢咖啡", "他喜欢牛奶"], "他喜欢咖啡，不喜欢牛奶", []],
        ["keep", True, ["写周报时先列风险", "周报用中文"], "写周报时先列风险，并用中文", ["风险", "中文"]],
        ["neg", True, ["他不吃辣", "他喜欢甜食"], "他不吃辣，喜欢甜食", ["不吃辣", "甜食"]],
        ["tech", True, ["他用FastAPI", "他学Python"], "他用FastAPI开发，也学Python", ["FastAPI", "Python"]],
        ["group", True, ["星河项目不列单价", "星河项目按部门汇总"], "星河项目按部门汇总，不列单价", ["不列单价", "按部门汇总"]],
    ]
    for key, ok, parts, proposal, tokens in rows:
        store = FileMemoryService(folder / key / "facts.jsonl")
        for i, content in enumerate(parts + ["另一条无关记录"]):
            store.add(Memory(content, id=str(i), kind="preference"))
        llm = scripted(groups=[dict(ids=["0", "1"], content=proposal)])
        outcome = merge(store, lambda: llm)
        accepted = bool(outcome["merged"])
        assert outcome["calls"] == 1 and accepted != bool(outcome["skipped"]), outcome
        kept = [m.content for m in store.list_all() if m.status == ACTIVE]
        assert (proposal in kept) if accepted else set(parts) <= set(kept)
        group = "good" if ok else "bad"
        if key.startswith("X"):
            group = "conflict"
        if not key[-1].isdigit():
            group = "extra_" + group
        counts[group + "_total"] += 1
        counts[group + "_accepted"] += accepted
        if tokens:
            counts["details_total"] += 1
            counts["details_after"] += all(t in "".join(kept) for t in tokens)
            counts["details_merged"] += accepted and all(t in proposal for t in tokens)
    return counts


def compare(folder, run, flag, **kwargs):
    data = {}
    for label, value in [("off", ""), ("on", flag)]:
        with patch.dict(os.environ, {FLAG: value}):
            data[label] = run(folder / label, **kwargs)
            print(folder.name, label, dict(data[label]), flush=True)
    return data["off"], data["on"]


def test_trial(tmp_path):
    baseline, trial = compare(tmp_path / "evidence", evidence_cases, "A2")
    assert baseline["false_saved"] == 50 and baseline["false_stated"] == 27
    assert trial["false_saved"] == trial["extra_false_saved"] == 0
    assert trial["positive_saved"] == baseline["positive_saved"] == 10
    assert trial["positive_stated"] == baseline["positive_stated"] == 0
    assert trial["literal_stated"] == baseline["literal_stated"] == 10
    assert trial["extra_positive_stated"] == baseline["extra_positive_stated"] == 9

    old, new = compare(tmp_path / "merge", merge_cases, "C3")
    assert old["conflict_accepted"] == 15 and new["conflict_accepted"] == 0
    assert new["bad_accepted"] == new["extra_bad_accepted"] == 0
    assert new["good_accepted"] == old["good_accepted"] == 14
    assert new["extra_good_accepted"] == old["extra_good_accepted"] == 4
    assert new["details_after"] == old["details_after"] == 28
    assert new["details_merged"] == old["details_merged"] == 18

    before, after = compare(tmp_path / "project", project, "A2,D2,C3")
    assert before["hits"] == after["hits"] == 7
    for key in ("foreign_prompt", "foreign_search", "old_prompt", "wrong_correction"):
        assert before[key] > 0 and after[key] == 0

    with patch.dict(os.environ, {FLAG: "D2"}):
        print("offline MMR", retrieval(tmp_path / "offline", mmr=True))
    for oversized in (False, True):
        a, b = compare(tmp_path / ("oversized" if oversized else "normal"), retrieval, "D2", oversized=oversized)
        assert a["over"] == (20 if oversized else 0)
        assert b["over"] == b["full_over"] == 0
        assert b["rule"] == b["recent"] == 20 and a["recent"] == 0
        assert b["core"] == 580 and b["references"] >= a["references"]
        assert b["redundant"] / b["chosen"] <= a["redundant"] / a["chosen"]


def test_trial_boundaries(tmp_path):
    from yuandai import checkup

    class Meaning:
        def similarities(self, query, items):
            assert query == "餐厅"
            return {mid: 0.8 if mid == "a" else 0.01 for mid, _ in items}

    rows = [Memory("花生过敏", id="a"), Memory("喜欢骑车", id="b"), Memory("猫叫团团", id="c")]
    before = select_for_prompt(rows, "餐厅", budget=80, meaning=Meaning())
    with patch.dict(os.environ, {FLAG: "D2"}), patch.object(checkup, "mark") as mark:
        assert select_for_prompt(rows, "餐厅", budget=80, meaning=Meaning())[0] == rows[:1]
        assert mark.call_args.kwargs["used_chars"] <= 80
        assert not select_for_prompt(rows, "餐厅", budget=80)[0]
        assert select_for_prompt(rows, "餐厅", budget=80, core=rows[:1])[0] == rows[:1]
        assert not select_for_prompt(rows, "餐厅", budget=0, core=rows)[0]
        assert select_for_prompt(rows, "餐厅")[0] == rows
        named = [Memory("松树项目分部门汇总", id="x"), Memory("松树二期项目按月汇总", id="y")]
        assert select_for_prompt(named, "松树二期项目给我报告", local_context="松树项目")[0] == named[1:]
        assert select_for_prompt(named, "继续", local_context="松树项目")[0] == named[:1]
        assert not evidence_issue(["我不喜欢香菜"], "喜欢香菜")
        for kind, select in [("lesson", select_lessons), ("episode", select_episodes), ("knowledge", select_knowledge)]:
            items = [Memory(name + "项目采购预算", kind=kind, id=name) for name in ("海风", "明月")]
            assert select(items, "明月项目采购预算") == items[1:]
    assert select_for_prompt(rows, "餐厅", budget=80, meaning=Meaning()) == before
    with patch.dict(os.environ, {FLAG: "A2"}), patch.object(checkup, "mark") as mark:
        assert evidence_issue(["我不喜欢香菜"], "喜欢香菜")
        store = FileMemoryService(tmp_path / "negative" / "facts.jsonl")
        store.add(Memory("他喜欢奶茶", id="t"))
        correct(store, "t", "我不喝咖啡", "他喝咖啡")
        assert store.get("t").status == ACTIVE and len(store.list_all()) == 1
        assert mark.call_args.args[1:3] == ("memory_evidence", "skipped")


if __name__ == "__main__":
    with sandbox:
        test_trial(root)
        test_trial_boundaries(root)
        assert not violations, violations
        print("隔离对照通过，越界记录 0")
