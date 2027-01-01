"""原文一个字不丢、她一定找得到（recall.py / context.py / verify.py，2026-12-04）。

12-04 云端 t20261204-201226-4df4ad：她读完 5 个 README（38,716 字）正要改回答，发出去的那份刚好超了“一段”，
5 份原文被收成 5 行摘要；检查员每份只看到开头一两千字，把原文里有的说法判成“看不到依据”；
修正后的回答开头是“上一版有几处我说错了”——他根本没看过上一版。这里把那一次原样搭出来，每个环节都验一遍。
"""
from __future__ import annotations

import json

import pytest

from yuandai.config import Settings
from yuandai.context import Compactor, SEGMENT_SHARE_CLOUD, default_share, total_size
from yuandai.memory import _warehouse_names
from yuandai.recall import RECALL_TOOL, best_passages, recall, scoped_context, steps
from yuandai.tasks import TaskStore
from yuandai.verify import _clauses, _dedupe, _evidence, _recheck_passages, verify

DEEP = "学来的那一段最多留 90 条，超了按权重淘汰，最近 7 天新增的不删"


def _readme(i: int) -> str:
    filler = "\n".join(f"安装说明第{k}行：把仓库放进 profile 目录，然后重启宿主程序。" for k in range(160))
    return f"# 插件{i}\n\n一句话介绍插件{i}。\n\n{filler}\n\n## 规则\n\n{DEEP if i == 0 else f'插件{i}的规则写在这里'}\n"


def _the_1204_task(system_chars: int = 37_000) -> list[dict]:
    """系统提示 + 记忆约 3.7 万字，一次读 5 个 README，写出第一版，程序提醒她重写。"""
    calls = [{"id": f"r{i}", "type": "function",
              "function": {"name": "github__get_file_contents",
                           "arguments": json.dumps({"owner": "x", "repo": f"plugin{i}", "path": "README.md"})}}
             for i in range(5)]
    msgs = [{"role": "system", "content": "人设和记忆" + "设" * system_chars},
            {"role": "user", "content": "你看看这五个插件对我们有没有用"},
            {"role": "assistant", "content": "", "tool_calls": calls}]
    msgs += [{"role": "tool", "tool_call_id": f"r{i}", "content": _readme(i)} for i in range(5)]
    msgs += [{"role": "assistant", "content": "第一版回答：以后我会让便宜模型先看。"},
             {"role": "user", "content": "（这条不是他发的，是远黛程序给你的提示）答应以后的事要安排好"}]
    return msgs


def _all_text(view: list[dict]) -> str:
    return json.dumps(view, ensure_ascii=False)


def test_latest_tool_round_is_never_folded_even_at_the_old_threshold():
    msgs = _the_1204_task()
    assert total_size(msgs) > 160_000 * 0.4                      # 老的 40% 线：12-04 就是在这里收掉的
    view = Compactor(160_000, share=0.4).view(msgs)
    assert DEEP in _all_text(view)                               # 5 个 README 还在她眼前
    assert all(m in view for m in msgs[3:8])


def test_cloud_models_fold_later():
    class Cloud:
        local = False

    class Local:
        local = True

    assert default_share(Cloud()) == SEGMENT_SHARE_CLOUD == 0.75 and default_share(Local()) == 0.4
    c = Compactor(160_000, share=default_share(Cloud()))
    view = c.view(_the_1204_task())
    assert view == _the_1204_task() and not c.take_events()     # 7.6 万字，根本不用收


def _long_task(n: int = 30, size: int = 6000) -> list[dict]:
    msgs = [{"role": "system", "content": "人设"}, {"role": "user", "content": "把这些网页都读一遍"}]
    for i in range(n):
        msgs.append({"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {
            "name": "web_fetch", "arguments": json.dumps({"url": f"https://e.com/{i}"})}}]})
        body = f"网页{i}开头\n" + "\n".join(f"第{i}页第{k}行内容" for k in range(size // 12)) + f"\n网页{i}的结论：价格是{i * 7}元\n"
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": body})
    return msgs


def test_folded_and_shrunk_results_carry_step_numbers_that_recall_exactly():
    msgs = _long_task()
    c = Compactor(100_000)
    view = c.view(msgs)
    assert c.fold > 0
    head = view[1]["content"]
    assert "原文一个字没丢" in head and f"{RECALL_TOOL}(step=步号)" in head
    assert "【第 1 步，原文" in head and "web_fetch(url=https://e.com/0)" in head
    # 摘要里写的步号，用 task_recall 取回的就是那一步的原文，一个字不差
    s = steps(msgs)
    assert [x["n"] for x in s] == list(range(1, 31))
    got = recall(msgs, {"step": 3})
    assert "一字未改" in got and s[2]["content"] in got and "网页2的结论：价格是14元" in got
    # 收过以后还剪短的那些，省略处也写着步号
    view2 = Compactor(40_000).view(_long_task(12, 9000))
    shrunk = [m for m in view2 if m.get("role") == "tool" and "眼前省略了中间" in m["content"]]
    for m in shrunk:
        n = int(m["content"].split(f"{RECALL_TOOL}(step=")[1].split(")")[0])
        assert steps(_long_task(12, 9000))[n - 1]["id"] == m["tool_call_id"]


def test_recall_reads_long_originals_in_chunks():
    msgs = _long_task(2, 20_000)
    first = recall(msgs, {"step": 1})
    assert "还有" in first and "offset=6000" in first
    rest = recall(msgs, {"step": 1, "offset": 18_000})
    assert "网页0的结论：价格是0元" in rest and "到头了" in rest
    assert "这次任务只有 2 步" in recall(msgs, {"step": 9})
    listing = recall(msgs, {})
    assert "1. web_fetch(url=https://e.com/0)" in listing and "2. web_fetch" in listing


def test_recall_finds_by_words_and_by_meaning():
    msgs = _the_1204_task(100)
    got = recall(msgs, {"query": "90 条 淘汰"})
    assert "第 1 步" in got and "step=1" in got and "90 条" in got
    # 她用自己的话转述（原文是“最近 7 天新增的不删”），也能对上
    for said in ("最近七天新增的不删", "最近7天新增不删", "超了就按权重来淘汰"):
        fuzzy = recall(msgs, {"query": said})
        assert "step=1" in fuzzy and "意思相近" in fuzzy, said
    assert "都没有找到" in recall(msgs, {"query": "量子纠缠发动机"})


def test_recall_searches_earlier_tasks_when_this_one_has_nothing(tmp_path):
    store = TaskStore(tmp_path / "tasks")
    old = store.start("看看那五个插件")
    old.checkpoint(_the_1204_task(100))
    old.update(tool_calls=5)
    now = store.start("上次那个插件学来的上限是多少")
    msgs = [{"role": "system", "content": "人设"}, {"role": "user", "content": "上次那个插件学来的上限是多少"}]
    got = recall(msgs, {"query": "90 条"}, store, now.task_id)
    assert old.task_id in got and "step=1" in got
    read = recall(msgs, {"task": old.task_id, "step": 1}, store, now.task_id)
    assert DEEP in read and "以前的任务" in read


def _warehouse_messages(*records: str, persist_scope: bool = True) -> list[dict]:
    calls = [{"id": f"w{i}", "type": "function",
              "function": {"name": "read_file", "arguments": json.dumps({"path": f"warehouse-{i}.txt"})}}
             for i in range(len(records))]
    messages = [{"role": "user", "content": "查仓区"}, {"role": "assistant", "content": "", "tool_calls": calls}]
    for i, text in enumerate(records):
        message = {"role": "tool", "tool_call_id": f"w{i}", "content": text}
        if persist_scope and (names := _warehouse_names(text)):
            message["_warehouse"] = sorted(names)
        messages.append(message)
    return messages


def test_recall_current_task_keeps_same_warehouse_and_drops_cross_warehouse():
    msgs = _warehouse_messages("东仓丁区有 9 件", "西仓丁区有 29 件")
    got = recall(msgs, {"query": "东仓 丁区"})
    assert "东仓丁区有 9 件" in got
    assert "西仓丁区有 29 件" not in got


def test_recall_current_step_keeps_same_warehouse_and_drops_cross_warehouse():
    msgs = _warehouse_messages("东仓丁区有 9 件", "西仓丁区有 29 件")
    same = recall(msgs, {"step": 1, "query": "东仓 丁区"})
    cross = recall(msgs, {"step": 2, "query": "东仓 丁区"})
    assert "东仓丁区有 9 件" in same
    assert "西仓丁区有 29 件" not in same and "西仓丁区有 29 件" not in cross


def test_recall_missing_source_scope_uses_only_persisted_source_evidence(tmp_path):
    store = TaskStore(tmp_path / "tasks")
    old = store.start("以前查仓区")
    records = _warehouse_messages("东仓丁区有 9 件", "西仓丁区有 29 件")
    records[-2]["_warehouse"] = ["东仓"]
    old.checkpoint(records)
    old.update(tool_calls=2)
    messages = _warehouse_messages("没有结果") + [
        {"role": "assistant", "tool_calls": [{"id": "r", "name": RECALL_TOOL,
                                                   "arguments": {"query": "东仓 丁区"}}]},
        {"role": "tool", "tool_call_id": "r", "content": "东仓结果",
         "_recall": {"scope": ["东仓"], "sources": [{"task": old.task_id, "step": 1}]}},
    ]
    metadata = {}
    same = recall(messages, {"task": old.task_id, "step": 1}, store, "current")
    cross = recall(messages, {"task": old.task_id, "step": 2}, store, "current", metadata=metadata)
    assert "东仓丁区有 9 件" in same and "西仓丁区有 29 件" not in same
    assert "仓区范围" in cross and "西仓丁区有 29 件" not in cross
    assert metadata["scope"] == ["东仓"]


def test_recall_persisted_scope_is_used_by_follow_up_step_reads():
    messages = _warehouse_messages("东仓丁区有 9 件", "西仓丁区有 29 件") + [
        {"role": "assistant", "tool_calls": [{"id": "r", "name": RECALL_TOOL,
                                                   "arguments": {"query": "东仓 丁区"}}]},
        {"role": "tool", "tool_call_id": "r", "content": "东仓结果",
         "_recall": {"scope": ["东仓"], "sources": [{"task": "current", "step": 1,
                                                        "warehouses": ["东仓"]}]}},
    ]
    got = recall(messages, {"step": 1}, current_task="current")
    assert "东仓丁区有 9 件" in got and "西仓丁区有 29 件" not in got


_MISSING_SOURCE_WAREHOUSES = object()


def _persisted_source_case(tmp_path, source_kind, warehouses=_MISSING_SOURCE_WAREHOUSES,
                           persist_source=True, conflict_source=False):
    store = TaskStore(tmp_path / source_kind)
    current_task = "current"
    source_task = current_task
    if source_kind == "child":
        parent = store.start("查仓区")
        current_task = parent.task_id
        source = store.start_child(parent.task_id, "查东仓")
        source_task = source.task_id
        source_records = _warehouse_messages("东仓丁区有 9 件", "西仓丁区有 29 件",
                                            persist_scope=persist_source)
        if conflict_source:
            source_records[-2]["_warehouse"] = ["西仓"]
        source.checkpoint(source_records)
        source.update(tool_calls=2)
    elif source_kind == "history":
        source = store.start("以前查仓区")
        source_task = source.task_id
        source_records = _warehouse_messages("东仓丁区有 9 件", "西仓丁区有 29 件",
                                            persist_scope=persist_source)
        if conflict_source:
            source_records[-2]["_warehouse"] = ["西仓"]
        source.checkpoint(source_records)
        source.update(tool_calls=2)
        current_task = store.start("现在查仓区").task_id
    current_records = ("东仓丁区有 9 件", "西仓丁区有 29 件") if source_kind == "current" else ("没有结果",)
    current_messages = _warehouse_messages(*current_records, persist_scope=persist_source)
    if conflict_source and source_kind == "current":
        current_messages[-2]["_warehouse"] = ["西仓"]
    source = {"task": source_task, "step": 1}
    if warehouses is not _MISSING_SOURCE_WAREHOUSES:
        source["warehouses"] = warehouses
    messages = current_messages + [
        {"role": "assistant", "tool_calls": [{"id": "r", "name": RECALL_TOOL,
                                                   "arguments": {"query": "东仓 丁区"}}]},
        {"role": "tool", "tool_call_id": "r", "content": "东仓结果",
         "_recall": {"scope": ["东仓"],
                     "sources": [source]}},
    ]
    return store, messages, current_task, source_task


@pytest.mark.parametrize("warehouses", [None, [], "unknown"])
@pytest.mark.parametrize("source_kind", ["current", "child", "history"])
def test_recall_rejects_explicit_unknown_persisted_source_scope(tmp_path, warehouses, source_kind):
    store, messages, current_task, source_task = _persisted_source_case(tmp_path, source_kind, warehouses)
    got = recall(messages, {"task": source_task, "step": 1}, store, current_task)
    assert "东仓丁区有 9 件" not in got
    assert "范围不明" in got


@pytest.mark.parametrize("source_kind", ["current", "child", "history"])
def test_recall_rejects_missing_persisted_source_scope_without_trusted_evidence(tmp_path, source_kind):
    store, messages, current_task, source_task = _persisted_source_case(
        tmp_path, source_kind, persist_source=False)
    got = recall(messages, {"task": source_task, "step": 1}, store, current_task)
    assert "东仓丁区有 9 件" not in got
    assert "范围不明" in got


def test_recall_content_evidence_conflict_is_rejected():
    messages = _warehouse_messages("西仓丁区有 29 件")
    messages[-1]["_warehouse"] = ["东仓"]
    got = recall(messages, {"query": "东仓 丁区"})
    assert "西仓丁区有 29 件" not in got and "没有找到" in got


def test_recall_unspecified_warehouse_wording_does_not_scope_results():
    messages = _warehouse_messages("东仓丁区有 9 件", "西仓丁区有 29 件")
    got = recall(messages, {"query": "仓库 丁区"})
    assert "东仓丁区有 9 件" in got and "西仓丁区有 29 件" in got


@pytest.mark.parametrize("query", ["丁区", "仓库 丁区"])
def test_recall_conflicting_record_is_rejected_for_unscoped_query(query):
    messages = _warehouse_messages("东仓丁区有 9 件")
    messages[-1]["_warehouse"] = ["西仓"]
    got = recall(messages, {"query": query})
    assert "东仓丁区有 9 件" not in got and "没有找到" in got


@pytest.mark.parametrize("args", [
    {"query": "丁区"},
    {"query": "仓库 丁区"},
    {"step": 1},
    {"step": 1, "query": "丁区"},
    {"step": 1, "query": "仓库 丁区"},
])
def test_recall_empty_scope_does_not_pass_conflict_for_step_or_context(args):
    messages = _warehouse_messages("东仓丁区有 9 件")
    messages[-1]["_warehouse"] = ["西仓"]
    metadata = {}
    got = recall(messages, args, current_task="current", metadata=metadata)
    assert "东仓丁区有 9 件" not in got
    assert metadata["sources"] == []
    view, scope = scoped_context(messages, "current", None, "")
    assert scope == set()
    assert "东仓丁区有 9 件" not in view[-1]["content"]


@pytest.mark.parametrize("warehouses", [None, [], "", "unknown", ["unknown"], ["西仓"]])
@pytest.mark.parametrize("source_kind", ["current", "child", "history"])
@pytest.mark.parametrize("query", ["东仓 丁区", "仓库 丁区"])
def test_recall_invalid_persisted_sources_block_query_scope(
    tmp_path, warehouses, source_kind, query
):
    store, messages, current_task, source_task = _persisted_source_case(
        tmp_path, source_kind, warehouses, persist_source=False)
    metadata = {}
    got = recall(messages, {"query": query}, store, current_task, metadata=metadata)
    assert "东仓丁区有 9 件" not in got
    assert metadata["sources"] == []


@pytest.mark.parametrize("source_kind", ["current", "child", "history"])
def test_recall_invalid_persisted_sources_block_step_and_follow_up_reread(tmp_path, source_kind):
    store, messages, current_task, source_task = _persisted_source_case(
        tmp_path, source_kind, None, persist_source=False)
    for args in (
        {"task": source_task, "step": 1, "query": "东仓 丁区"},
        {"task": source_task, "step": 1},
    ):
        metadata = {}
        got = recall(messages, args, store, current_task, metadata=metadata)
        assert "东仓丁区有 9 件" not in got
        assert "范围不明" in got
        assert metadata["sources"] == []


@pytest.mark.parametrize("warehouses", [_MISSING_SOURCE_WAREHOUSES, None, [], "", "unknown",
                                        ["unknown"], ["西仓"]])
@pytest.mark.parametrize("source_kind", ["current", "child", "history"])
def test_recall_scope_negative_matrix_rejects_query_step_reread_and_context(
    tmp_path, warehouses, source_kind
):
    store, messages, current_task, source_task = _persisted_source_case(
        tmp_path, source_kind, warehouses, persist_source=False)
    for args in (
        {"query": "东仓 丁区"},
        {"query": "仓库 丁区"},
        {"task": source_task, "step": 1},
        {"task": source_task, "step": 1, "query": "东仓 丁区"},
        {"task": source_task, "step": 1, "query": "仓库 丁区"},
    ):
        metadata = {}
        got = recall(messages, args, store, current_task, metadata=metadata)
        assert "东仓丁区有 9 件" not in got
        assert metadata["sources"] == []
    view, _scope = scoped_context(messages, current_task, store, "")
    assert "东仓丁区有 9 件" not in json.dumps(view, ensure_ascii=False)


@pytest.mark.parametrize("source", [
    {"step": 1, "warehouses": ["东仓"]},
    {"task": "missing-task", "step": 1, "warehouses": ["东仓"]},
])
def test_recall_scope_negative_matrix_rejects_missing_or_unknown_source_task(tmp_path, source):
    store = TaskStore(tmp_path / "tasks")
    current = store.start("现在查仓区")
    messages = _warehouse_messages("东仓丁区有 9 件", persist_scope=False) + [
        {"role": "assistant", "tool_calls": [{"id": "r", "name": RECALL_TOOL,
                                                   "arguments": {"query": "东仓 丁区"}}]},
        {"role": "tool", "tool_call_id": "r", "content": "东仓结果",
         "_recall": {"scope": ["东仓"], "sources": [source]}},
    ]
    for args in (
        {"query": "东仓 丁区"},
        {"query": "仓库 丁区"},
        {"task": source.get("task") or current.task_id, "step": 1},
        {"task": source.get("task") or current.task_id, "step": 1, "query": "东仓 丁区"},
    ):
        metadata = {}
        got = recall(messages, args, store, current.task_id, metadata=metadata)
        assert "东仓丁区有 9 件" not in got
        assert metadata["sources"] == []
    view, _scope = scoped_context(messages, current.task_id, store, "")
    assert "东仓丁区有 9 件" not in json.dumps(view, ensure_ascii=False)


@pytest.mark.parametrize("source_kind", ["current", "child", "history"])
def test_recall_scope_negative_matrix_rejects_content_scope_conflict(
    tmp_path, source_kind
):
    store, messages, current_task, source_task = _persisted_source_case(
        tmp_path, source_kind, ["东仓"], persist_source=True, conflict_source=True)
    for args in (
        {"query": "东仓 丁区"},
        {"query": "仓库 丁区"},
        {"task": source_task, "step": 1},
        {"task": source_task, "step": 1, "query": "东仓 丁区"},
    ):
        metadata = {}
        got = recall(messages, args, store, current_task, metadata=metadata)
        assert "东仓丁区有 9 件" not in got
        assert metadata["sources"] == []
    view, _scope = scoped_context(messages, current_task, store, "")
    assert "东仓丁区有 9 件" not in json.dumps(view, ensure_ascii=False)


@pytest.mark.parametrize("source_kind", ["current", "child", "history"])
def test_recall_query_words_cannot_restore_unpersisted_warehouse_scope(tmp_path, source_kind):
    store = TaskStore(tmp_path / source_kind)
    if source_kind == "current":
        current_task = "current"
        source_task = current_task
        messages = _warehouse_messages("东仓丁区有 9 件", persist_scope=False)
    elif source_kind == "child":
        parent = store.start("查仓区")
        current_task = parent.task_id
        child = store.start_child(parent.task_id, "查东仓")
        source_task = child.task_id
        child.checkpoint(_warehouse_messages("东仓丁区有 9 件", persist_scope=False))
        child.update(tool_calls=1)
        messages = _warehouse_messages("没有结果", persist_scope=False)
    else:
        old = store.start("以前查仓区")
        source_task = old.task_id
        old.checkpoint(_warehouse_messages("东仓丁区有 9 件", persist_scope=False))
        old.update(tool_calls=1)
        current_task = store.start("现在查仓区").task_id
        messages = _warehouse_messages("没有结果", persist_scope=False)
    for args in ({"query": "东仓 丁区"}, {"query": "仓库 丁区"}):
        metadata = {}
        got = recall(messages, args, store, current_task, metadata=metadata)
        assert "东仓丁区有 9 件" not in got
        assert metadata["sources"] == []
    for args in ({"task": source_task, "step": 1},
                 {"task": source_task, "step": 1, "query": "东仓 丁区"}):
        metadata = {}
        got = recall(messages, args, store, current_task, metadata=metadata)
        assert "东仓丁区有 9 件" not in got
        assert metadata["sources"] == []
    view, _scope = scoped_context(messages, current_task, store, "")
    assert "东仓丁区有 9 件" not in json.dumps(view, ensure_ascii=False)


def test_recall_query_rejects_an_earlier_invalid_persisted_recall():
    messages = _warehouse_messages("东仓丁区有 9 件")
    messages += [
        {"role": "assistant", "tool_calls": [{"id": "bad", "name": RECALL_TOOL,
                                                   "arguments": {"query": "东仓 丁区"}}]},
        {"role": "tool", "tool_call_id": "bad", "content": "错误结果",
         "_recall": {"scope": ["东仓"],
                     "sources": [{"task": "current", "step": 1, "warehouses": None}]}},
        {"role": "assistant", "tool_calls": [{"id": "good", "name": RECALL_TOOL,
                                                   "arguments": {"query": "东仓 丁区"}}]},
        {"role": "tool", "tool_call_id": "good", "content": "东仓结果",
         "_recall": {"scope": ["东仓"],
                     "sources": [{"task": "current", "step": 1, "warehouses": ["东仓"]}]}},
    ]
    metadata = {}
    got = recall(messages, {"query": "东仓 丁区"}, current_task="current", metadata=metadata)
    assert "东仓丁区有 9 件" not in got
    assert metadata["sources"] == []


def test_recall_missing_source_task_blocks_query_scope(tmp_path):
    store = TaskStore(tmp_path / "tasks")
    messages = _warehouse_messages("没有结果") + [
        {"role": "assistant", "tool_calls": [{"id": "r", "name": RECALL_TOOL,
                                                   "arguments": {"query": "东仓 丁区"}}]},
        {"role": "tool", "tool_call_id": "r", "content": "东仓结果",
         "_recall": {"scope": ["东仓"],
                     "sources": [{"task": "missing-task", "step": 1, "warehouses": None}]}},
    ]
    metadata = {}
    got = recall(messages, {"query": "东仓 丁区"}, store, "current", metadata=metadata)
    assert "东仓丁区有 9 件" not in got
    assert metadata["sources"] == []


def test_scoped_context_rejects_conflicting_warehouse_evidence():
    messages = _warehouse_messages("东仓丁区有 9 件")
    messages[-1]["_warehouse"] = ["西仓"]
    view, scope = scoped_context(messages, "task", None, "")
    assert scope == set()
    assert "东仓丁区有 9 件" not in view[-1]["content"]
    assert "不在当前仓区范围" in view[-1]["content"]


def test_recall_child_task_keeps_same_warehouse_and_drops_cross_warehouse(tmp_path):
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("查仓区")
    child = store.start_child(parent.task_id, "查东仓")
    child.checkpoint(_warehouse_messages("东仓丁区有 9 件", "西仓丁区有 29 件"))
    child.update(tool_calls=2)
    got = recall(_warehouse_messages("没有结果"), {"query": "东仓 丁区"}, store, parent.task_id)
    assert child.task_id in got and "东仓丁区有 9 件" in got
    assert "西仓丁区有 29 件" not in got


def test_recall_child_step_keeps_same_warehouse_and_drops_cross_warehouse(tmp_path):
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("查仓区")
    child = store.start_child(parent.task_id, "查东仓")
    child.checkpoint(_warehouse_messages("东仓丁区有 9 件", "西仓丁区有 29 件"))
    child.update(tool_calls=2)
    messages = _warehouse_messages("没有结果")
    same = recall(messages, {"task": child.task_id, "step": 1, "query": "东仓 丁区"}, store, parent.task_id)
    cross = recall(messages, {"task": child.task_id, "step": 2, "query": "东仓 丁区"}, store, parent.task_id)
    assert "东仓丁区有 9 件" in same
    assert "西仓丁区有 29 件" not in same and "西仓丁区有 29 件" not in cross


def test_recall_history_task_keeps_same_warehouse_and_drops_cross_warehouse(tmp_path):
    store = TaskStore(tmp_path / "tasks")
    old = store.start("以前查仓区")
    old.checkpoint(_warehouse_messages("东仓丁区有 9 件", "西仓丁区有 29 件"))
    old.update(tool_calls=2)
    now = store.start("现在查仓区")
    got = recall(_warehouse_messages("没有结果"), {"query": "东仓 丁区"}, store, now.task_id)
    assert old.task_id in got and "东仓丁区有 9 件" in got
    assert "西仓丁区有 29 件" not in got


def test_recall_history_step_keeps_same_warehouse_and_drops_cross_warehouse(tmp_path):
    store = TaskStore(tmp_path / "tasks")
    old = store.start("以前查仓区")
    old.checkpoint(_warehouse_messages("东仓丁区有 9 件", "西仓丁区有 29 件"))
    old.update(tool_calls=2)
    now = store.start("现在查仓区")
    messages = _warehouse_messages("没有结果")
    same = recall(messages, {"task": old.task_id, "step": 1, "query": "东仓 丁区"}, store, now.task_id)
    cross = recall(messages, {"task": old.task_id, "step": 2, "query": "东仓 丁区"}, store, now.task_id)
    assert "东仓丁区有 9 件" in same
    assert "西仓丁区有 29 件" not in same and "西仓丁区有 29 件" not in cross


def test_best_passages_prefers_the_matching_section():
    text = _readme(0)
    hits = best_passages(text, "最近七天新增的不删，超了按权重淘汰")
    assert hits and DEEP[:10] in hits[0][2]


# ---------- 检查员 ----------

def _trace(reread: bool = False) -> list[dict]:
    t = [{"name": "github__get_file_contents", "args": {"repo": f"plugin{i}", "path": "README.md"},
          "result": _readme(i)} for i in range(5)]
    return t + [dict(x) for x in t] if reread else t


ANSWER = "亲爱的主人，五个我都读了。插件0最值得借鉴：学来的那一段最多留 90 条，超了按权重淘汰，最近七天新增的不删。"


def test_rereads_do_not_halve_what_the_checker_sees():
    assert len(_dedupe(_trace(reread=True))) == 5
    ev = _evidence("看看这五个插件", _trace(reread=True), ANSWER, [])
    assert ev.count("### ") == 5 and "同样的读取做了 2 次" in ev


def test_checker_gets_the_deep_paragraph_that_matches_a_chinese_paraphrase():
    assert any("90" in c for c in _clauses(ANSWER))
    ev = _evidence("看看这五个插件", _trace(), ANSWER, [], budget=6000)
    assert "已截断" in ev and DEEP in ev and "意思对得上的原文段落" in ev


class _Checker:
    """第一次判 fail（说 90 条看不到依据），看了程序补的原文后判 pass。"""

    def __init__(self):
        self.calls: list[list[dict]] = []

    def chat(self, messages, **_):
        self.calls.append(messages)
        if len(self.calls) == 1:
            return {"content": json.dumps({"verdict": "fail", "reason": "有说法没依据", "problems": [
                "“学来的最多留90条、按权重淘汰、最近7天新增不删”在已给 README 记录中看不到。"]}, ensure_ascii=False)}
        return {"content": '{"verdict": "pass", "reason": "原文里有", "problems": []}'}


def test_no_evidence_complaints_are_rechecked_against_the_full_original(tmp_path):
    found = _recheck_passages(_trace(), ["“学来的最多留90条、按权重淘汰、最近7天新增不删”在已给 README 记录中看不到。"])
    assert found and DEEP in found[0]
    checker = _Checker()
    msgs = _the_1204_task(100)[:-2] + [{"role": "assistant", "content": ANSWER}]
    v = verify(checker, "看看这五个插件", msgs, ANSWER, tmp_path)
    assert len(checker.calls) == 2 and "程序补充" in checker.calls[1][1]["content"]
    assert v["verdict"] == "pass" and v["model_calls"] == 2 and v["rechecked"]["first"] == "fail"


def test_real_problems_are_not_rechecked_away(tmp_path):
    class Strict:
        n = 0

        def chat(self, messages, **_):
            self.n += 1
            return {"content": json.dumps({"verdict": "fail", "reason": "说错了", "problems": [
                "说配置里有“智谱 GLM Flash 专门跑后台杂活”，没有工具记录支撑。"]}, ensure_ascii=False)}

    s = Strict()
    msgs = _the_1204_task(100)[:-2] + [{"role": "assistant", "content": "我配置里有智谱 GLM Flash 专门跑后台杂活"}]
    v = verify(s, "看看", msgs, "我配置里有智谱 GLM Flash 专门跑后台杂活", tmp_path)
    assert v["verdict"] == "fail" and s.n == 1                    # 原文里确实没有：不重判，照旧算问题


# ---------- 整个流程 ----------

EAST = "东仓丁区有 9 件。" + "甲" * 6000 + "甲表末行"
WEST = "西仓丁区有 29 件。" + "乙" * 6000 + "乙表末行"


def _recall_agent(tmp_path):
    from yuandai.agent import Agent
    from yuandai.models import MockLLM
    from yuandai.tools import Tool

    settings = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", verify="off", model="mock")
    agent = Agent(settings, llm=MockLLM([]))
    agent.tools.register(Tool("read_record", "读合成记录", {"type": "object", "properties": {"n": {"type": "integer"}}},
                              lambda n: (EAST, WEST)[n - 1], read_only=True))
    return agent


def _script(*calls):
    return [{"role": "assistant", "tool_calls": [{"id": f"c{i}", "name": name, "arguments": args}]}
            for i, (name, args) in enumerate(calls)] + [{"content": "核对完毕。"}]


def _assert_hidden(views, record):
    for view in views:
        wire = json.dumps(view, ensure_ascii=False)
        assert all("_recall" not in m and "_warehouse" not in m for m in view)
        for marker in (record[:10], record[30:50], record[-4:]):
            assert marker not in wire, marker


@pytest.mark.parametrize("source", ["current", "child", "history"])
def test_agent_recall_inherits_warehouse_for_step_and_offset(tmp_path, source):
    agent = _recall_agent(tmp_path)
    target = {}

    def prepare(event):
        if event.kind != "task":
            return
        reads = []
        if source == "current":
            reads = [("read_record", {"n": 1}), ("read_record", {"n": 2})]
        else:
            store = agent.tasks
            other = store.start_child(event.data["task_id"], "分表") if source == "child" else store.start("旧表")
            other.checkpoint(_warehouse_messages(EAST, WEST))
            other.update(tool_calls=2)
            target["task"] = other.task_id
        requests = [
            {"query": "东仓 丁区"}, dict(target, step=1), dict(target, step=1, offset=6000), dict(target, step=2),
            {"query": "西仓 丁区"}, dict(target, step=2), dict(target, step=2, offset=6000), dict(target, step=1),
            dict(target, step=1, offset=6000), {"query": "丁区"},
            {"query": "东仓 西仓 丁区"}, dict(target, step=1), dict(target, step=2),
        ]
        if target:
            # 当前第 3 步是从子任务或历史任务取回的第 1 步尾段。
            requests.extend([{"step": 3}, {"query": "西仓 丁区"}, {"step": 3}])
        calls = reads + [(RECALL_TOOL, args) for args in requests]
        agent.llm.script = _script(*calls)

    result = agent.chat("核对两份记录", on_step=prepare)
    assert result.ok
    records = steps(agent.tasks.checkpoint(result.task_id)["messages"])
    recalled = [s for s in records if s["name"] == RECALL_TOOL]
    origin = {"task": target.get("task", result.task_id), "step": 1, "warehouses": ["东仓"]}
    assert recalled[0]["_recall"]["sources"] == recalled[2]["_recall"]["sources"] == [origin]
    assert recalled[1]["args"] == dict(target, step=1)
    assert recalled[2]["args"] == dict(target, step=1, offset=6000)
    assert recalled[3]["args"] == dict(target, step=2)
    out = [s["content"] for s in recalled]
    for i, same, other in [(0, EAST, WEST), (4, WEST, EAST)]:
        assert same[:10] in out[i] and other[:10] not in out[i]
        assert same[:6000] in out[i + 1] and "offset=6000" in out[i + 1]
        assert same[6000:] in out[i + 2] and "到头了" in out[i + 2]
        assert "仓区范围" in out[i + 3] and other[:10] not in out[i + 3]
    assert "仓区范围" in out[8] and EAST[6000:] not in out[8]
    assert WEST[:10] in out[9] and EAST[:10] not in out[9]
    assert EAST[:10] in out[10] and WEST[:10] in out[10]
    assert EAST[:6000] in out[11] and WEST[:6000] in out[12]
    views = agent.llm.calls[-len(recalled):]
    _assert_hidden(views[:4], WEST)
    _assert_hidden(views[4:10], EAST)
    assert EAST[:10] in views[10][-1]["content"] and WEST[:10] in views[10][-1]["content"]
    if target:
        assert "甲表末行" in out[13]
        assert "仓区范围" in out[15] and "甲表末行" not in out[15]
        _assert_hidden(views[14:], EAST)


@pytest.mark.parametrize("source", ["current", "history"])
def test_agent_recall_rechecks_tail_source_after_switch(tmp_path, source):
    agent = _recall_agent(tmp_path)
    first = [("read_record", {"n": 1}), ("read_record", {"n": 2}),
             (RECALL_TOOL, {"query": "东仓 丁区"}), (RECALL_TOOL, {"step": 1}),
             (RECALL_TOOL, {"step": 1, "offset": 6000})]
    target = {}
    if source == "history":
        agent.llm.script = _script(*first)
        old = agent.chat("核对两份记录")
        assert old.ok
        target["task"] = old.task_id
        first = []
    requests = [
        dict(target, query="西仓 丁区"), dict(target, step=2), dict(target, step=2, offset=6000),
        dict(target, step=1), dict(target, step=1, offset=6000),
        dict(target, step=5), dict(target, step=5, offset=6000), dict(target, step=3),
        dict(target, query="东仓 丁区"), dict(target, step=3), dict(target, step=5),
    ]
    agent.llm.script = _script(*first, *((RECALL_TOOL, args) for args in requests))
    result = agent.chat("核对记录")
    assert result.ok
    original = steps(agent.tasks.checkpoint(target.get("task", result.task_id))["messages"])
    assert original[4]["args"] == {"step": 1, "offset": 6000}
    assert "甲表末行" in original[4]["content"] and "东仓" not in original[4]["content"]
    records = steps(agent.tasks.checkpoint(result.task_id)["messages"])[-len(requests):]
    assert [s["args"] for s in records] == requests
    assert WEST[:6000] in records[1]["content"] and WEST[6000:] in records[2]["content"]
    views = agent.llm.calls[-len(requests):]
    for record, view in zip(records[3:8], views[3:8]):
        replay = next(m for m in reversed(view) if m.get("role") == "tool")
        assert replay["tool_call_id"] == record["id"] and replay["content"] == record["content"]
        assert "仓区范围" in replay["content"]
        assert "甲表末行" not in replay["content"] and EAST[:10] not in replay["content"]
    _assert_hidden(views[:8], EAST)
    _assert_hidden(views[8:], WEST)
    assert EAST[:10] in records[-2]["content"]
    assert "甲表末行" in records[-1]["content"]


@pytest.mark.parametrize("source", ["current", "history"])
def test_agent_recall_rereads_inherited_query_only_in_its_original_scope(tmp_path, source):
    agent = _recall_agent(tmp_path)
    first = [("read_record", {"n": 1}), ("read_record", {"n": 2}),
             (RECALL_TOOL, {"query": "东仓 丁区"}), (RECALL_TOOL, {"query": "丁区"}),
             (RECALL_TOOL, {"step": 4})]
    target = {}
    if source == "history":
        agent.llm.script = _script(*first)
        old = agent.chat("核对两份记录")
        assert old.ok
        target["task"] = old.task_id
        first = []
    requests = [
        dict(target, query="东仓 丁区"), dict(target, step=4), dict(target, step=1, offset=6000),
        dict(target, query="西仓 丁区"), dict(target, step=4), dict(target, step=5),
        dict(target, step=2, offset=6000), dict(target, query="东仓 丁区"), dict(target, step=4),
    ]
    agent.llm.script = _script(*first, *((RECALL_TOOL, args) for args in requests))
    result = agent.chat("核对记录")
    assert result.ok
    original = steps(agent.tasks.checkpoint(target.get("task", result.task_id))["messages"])
    assert [r["args"] for r in original[3:5]] == [{"query": "丁区"}, {"step": 4}]
    assert all(EAST[:10] in r["content"] and WEST[:10] not in r["content"] for r in original[3:5])
    records = steps(agent.tasks.checkpoint(result.task_id)["messages"])[-len(requests):]
    assert [s["args"] for s in records] == requests
    assert EAST[:10] in records[1]["content"] and "甲表末行" in records[2]["content"]
    assert all("仓区范围" in r["content"] and EAST[:10] not in r["content"] for r in records[4:6])
    assert "乙表末行" in records[6]["content"] and EAST[:10] in records[-1]["content"]
    views = agent.llm.calls[-len(requests):]
    _assert_hidden(views[3:7], EAST)
    _assert_hidden(views[7:], WEST)
    assert EAST[:10] in views[-1][-1]["content"]


def test_agent_recall_filters_before_folding_and_verifying(tmp_path, monkeypatch):
    from yuandai.models import MockLLM

    agent = _recall_agent(tmp_path)
    agent.settings.context_chars = 8000
    agent.settings.verify = "on"
    agent.verify_llm = MockLLM([{"content": '{"verdict":"pass","problems":[]}'}])
    before_fold = []
    compact = Compactor.view

    def capture(self, messages, ids=None):
        if ids is None:
            before_fold.append(list(messages))
        return compact(self, messages, ids)

    monkeypatch.setattr(Compactor, "view", capture)
    agent.llm.script = _script(("read_record", {"n": 1}), ("read_record", {"n": 2}),
                               (RECALL_TOOL, {"query": "东仓 丁区"}), (RECALL_TOOL, {"step": 1}),
                               (RECALL_TOOL, {"step": 1, "offset": 6000}),
                               (RECALL_TOOL, {"query": "西仓 丁区"}), (RECALL_TOOL, {"step": 5}),
                               (RECALL_TOOL, {"step": 2, "offset": 6000}))
    result = agent.chat("核对两份记录")
    assert result.ok and len(before_fold) == len(agent.llm.calls) == 9
    assert any(e["type"] == "context.compacted" and e["data"].get("folded")
               for e in agent.tasks.events(result.task_id))
    assert "甲表末行" in before_fold[5][-1]["content"]
    for views in (before_fold, agent.llm.calls):
        _assert_hidden(views[3:6], WEST)
        _assert_hidden(views[6:], EAST)
        assert "乙表末行" in views[-1][-1]["content"]
    assert len(agent.verify_llm.calls) == 1
    _assert_hidden(agent.verify_llm.calls, EAST)
    assert WEST[:10] in agent.verify_llm.calls[0][-1]["content"]


def test_agent_recall_switch_filters_stepback_and_unscoped_tail(tmp_path):
    from yuandai.models import MockLLM

    agent = _recall_agent(tmp_path)
    agent.settings.cost = {"stepback_every": 3}
    agent.strong_llm = MockLLM([{"content": "判断：继续"}])
    agent.llm.script = _script(("read_record", {"n": 1}), ("read_record", {"n": 2}),
                               (RECALL_TOOL, {"step": 1, "offset": 6000}), (RECALL_TOOL, {"query": "西仓 丁区"}),
                               (RECALL_TOOL, {"step": 3}), ("read_record", {"n": 2}))
    result = agent.chat("核对两份记录")
    assert result.ok
    assert "甲表末行" in agent.llm.calls[3][-1]["content"]
    assert "仓区范围" in agent.llm.calls[5][-1]["content"]
    _assert_hidden(agent.llm.calls[4:], EAST)
    assert len(agent.strong_llm.calls) == 1
    _assert_hidden(agent.strong_llm.calls, EAST)
    assert WEST[:10] in agent.strong_llm.calls[0][0]["content"]


def test_agent_recall_legacy_checkpoint_uses_original_query_order(tmp_path):
    agent = _recall_agent(tmp_path)
    old = agent.tasks.start("核对记录")
    messages = _warehouse_messages(EAST, WEST)
    for n, args in enumerate([{"query": "东仓 丁区"}, {"query": "丁区"}, {"step": 1, "offset": 6000},
                              {"query": "西仓 丁区"}], 3):
        messages.append({"role": "assistant", "tool_calls": [{"id": str(n), "name": RECALL_TOOL,
                                                               "arguments": args}]})
        messages.append({"role": "tool", "tool_call_id": str(n), "content": recall(messages, args)})
    old.checkpoint(messages)
    target = {"task": old.task_id}
    requests = [dict(target, query="西仓 丁区"), dict(target, step=4), dict(target, step=5),
                dict(target, query="东仓 丁区"), dict(target, step=4), dict(target, step=5)]
    agent.llm.script = _script(*((RECALL_TOOL, args) for args in requests))
    assert agent.chat("核对记录").ok
    assert all("仓区范围" in view[-1]["content"] for view in agent.llm.calls[2:4])
    _assert_hidden(agent.llm.calls[1:4], EAST)
    _assert_hidden(agent.llm.calls[4:], WEST)
    assert EAST[:10] in agent.llm.calls[-2][-1]["content"]
    assert "甲表末行" in agent.llm.calls[-1][-1]["content"]


def test_agent_recall_warehouse_is_local_to_one_task(tmp_path):
    agent = _recall_agent(tmp_path)
    agent.llm.script = _script(("read_record", {"n": 2}), (RECALL_TOOL, {"step": 1}))
    first = agent.chat("查东仓丁区")
    assert first.ok and "仓区范围" in steps(agent.tasks.checkpoint(first.task_id)["messages"])[-1]["content"]
    target = {"task": first.task_id, "step": 1}
    agent.llm.script = _script((RECALL_TOOL, target), (RECALL_TOOL, {"query": "东仓"}), (RECALL_TOOL, target))
    second = agent.chat("另查第一份记录")
    assert second.ok and first.task_id != second.task_id
    records = steps(agent.tasks.checkpoint(second.task_id)["messages"])
    assert WEST[:6000] in records[0]["content"] and "仓区范围" in records[-1]["content"]
    _assert_hidden(agent.llm.calls[-2:], WEST)
    agent.reset()
    assert WEST[:6000] in agent.tools.call(RECALL_TOOL, target)


def test_agent_recall_resumes_scope_from_task_checkpoint(tmp_path):
    agent = _recall_agent(tmp_path)
    agent.settings.max_steps = 3
    agent.llm.script = _script(("read_record", {"n": 1}), ("read_record", {"n": 2}), (RECALL_TOOL, {"query": "东仓"}))
    paused = agent.chat("核对记录")
    assert paused.status == "paused"
    agent.reset()
    agent.settings.max_steps = 6
    agent.llm.script = _script((RECALL_TOOL, {"step": 1, "offset": 6000}), (RECALL_TOOL, {"step": 2}),
                               (RECALL_TOOL, {"query": "西仓 丁区"}), (RECALL_TOOL, {"step": 4}),
                               (RECALL_TOOL, {"step": 2, "offset": 6000}))
    assert agent.resume(paused.task_id).ok
    records = steps(agent.tasks.checkpoint(paused.task_id)["messages"])
    assert EAST[6000:] in records[3]["content"] and "仓区范围" in records[4]["content"]
    assert "仓区范围" in records[6]["content"] and WEST[6000:] in records[7]["content"]
    _assert_hidden(agent.llm.calls[-6:-3], WEST)
    _assert_hidden(agent.llm.calls[-3:], EAST)


def test_agent_registers_recall_and_reads_back_from_the_full_record(tmp_path):
    from yuandai.agent import Agent
    from yuandai.models import MockLLM

    (tmp_path / "a.txt").write_text("第一行\n" + "填充\n" * 50 + "藏在后面的数字是 4721\n", encoding="utf-8")
    llm = MockLLM([{"tool_calls": [{"id": "c1", "name": "read_file", "arguments": {"path": "a.txt"}}]},
                   {"tool_calls": [{"id": "c2", "name": RECALL_TOOL, "arguments": {"step": 1}}]},
                   {"tool_calls": [{"id": "c3", "name": RECALL_TOOL, "arguments": {"query": "藏在后面"}}]},
                   {"content": "是 4721"}])
    agent = Agent(Settings(working_dir=tmp_path, data_dir=tmp_path / "data", verify="off"), llm=llm)
    assert RECALL_TOOL in agent.tools.all_tools()
    res = agent.chat("a.txt 里藏的数字是多少")
    assert res.answer.startswith("是 4721")
    tools = [m for m in agent.tasks.checkpoint(res.task_id)["messages"] if m.get("role") == "tool"]
    assert "一字未改" in tools[1]["content"] and "4721" in tools[1]["content"]
    assert "step=1" in tools[2]["content"] and "4721" in tools[2]["content"]
    ev = [e for e in agent.tasks.events(res.task_id) if e["type"] == "model.responded"]
    assert ev and all("model" in e["data"] for e in ev)             # F5：每一步记下是哪个模型答的


def test_repaired_answer_does_not_talk_about_a_version_he_never_saw(tmp_path):
    from yuandai.agent import Agent
    from yuandai.models import MockLLM

    (tmp_path / "a.txt").write_text("插件0是独立程序，开在 8188 端口\n", encoding="utf-8")
    fail = json.dumps({"verdict": "fail", "reason": "说错了", "problems": ["把独立程序说成了插件"]}, ensure_ascii=False)
    llm = MockLLM([{"tool_calls": [{"id": "c1", "name": "read_file", "arguments": {"path": "a.txt"}}]},
                   {"content": "插件0是个插件。"},
                   {"content": fail},
                   {"content": "上一版有几处我说错了，先纠正：插件0是独立程序，开在 8188 端口。"},
                   {"content": "插件0是独立程序，开在 8188 端口。"},
                   {"content": '{"verdict": "pass", "reason": "对", "problems": []}'}])
    agent = Agent(Settings(working_dir=tmp_path, data_dir=tmp_path / "data"), llm=llm)
    res = agent.chat("插件0是什么")
    assert res.answer.startswith("插件0是独立程序") and "上一版" not in res.answer
    types = [e["type"] for e in agent.tasks.events(res.task_id)]
    assert "task.repair_requested" in types and "answer.meta_check" in types
    repair = next(m for m in agent.tasks.checkpoint(res.task_id)["messages"]
                  if m.get("role") == "user" and "独立检查发现问题" in str(m.get("content")))
    assert "task_recall" in repair["content"] and "不要写“上一版我说错了”" in repair["content"]
