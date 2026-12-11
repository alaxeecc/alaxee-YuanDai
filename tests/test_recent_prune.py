"""最近使用里已经删掉的模型组要清掉（12-11 他：Magpie 里删了分组，面板上还挂着空壳 group/smart-coding-split）。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.api.model_groups import prune_recent


def _providers(*ids, error=""):
    return [{"id": i, "name": i, "count": 1, "error": error} for i in ids]


def _models(*pairs):
    return [{"provider": p, "id": m, "kind": "chat"} for p, m in pairs]


def test_prune_drops_group_that_is_gone():
    local = {"recent": [
        {"provider": "magpie", "base_url": "http://127.0.0.1:3425/v1", "model": "group/smart-split"},
        {"provider": "magpie", "base_url": "http://127.0.0.1:3425/v1", "model": "group/smart-coding-split"},
        {"provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
    ]}
    gone = prune_recent(local, _providers("magpie", "deepseek"),
                        _models(("magpie", "group/smart-split"), ("magpie", "group/never-stuck")))
    assert [g["model"] for g in gone] == ["group/smart-coding-split"]
    assert [r["model"] for r in local["recent"]] == ["group/smart-split", "deepseek-flash"]


def test_prune_keeps_everything_when_list_failed():
    local = {"recent": [{"provider": "magpie", "base_url": "http://127.0.0.1:3425/v1", "model": "group/gone"}]}
    assert prune_recent(local, _providers("magpie", error="连不上"), []) == []
    assert len(local["recent"]) == 1


def test_prune_keeps_group_when_provider_lists_no_groups():
    # 这家清单里一个 group/ 都没有：可能是组列表还没回来，不能当成“组被删了”
    local = {"recent": [{"provider": "magpie", "base_url": "http://127.0.0.1:3425/v1", "model": "group/gone"}]}
    assert prune_recent(local, _providers("magpie"), _models(("magpie", "deepseek-chat"))) == []
    assert len(local["recent"]) == 1


def test_prune_leaves_plain_models_alone():
    local = {"recent": [
        {"provider": "magpie", "base_url": "http://127.0.0.1:3425/v1", "model": "group/smart-split"},
        {"provider": "c-1a2b3c", "base_url": "https://x.test/v1", "model": "vendor/retired"},
    ]}
    models = _models(("magpie", "group/smart-split"), ("magpie", "group/never-stuck"))
    assert prune_recent(local, _providers("magpie", "c-1a2b3c"), models) == []
    assert len(local["recent"]) == 2


def test_prune_ignores_garbage_entries():
    local = {"recent": ["x", None, {"provider": "magpie", "model": "group/gone"}]}
    gone = prune_recent(local, _providers("magpie"), _models(("magpie", "group/keep")))
    assert [g["model"] for g in gone] == ["group/gone"]
    assert local["recent"] == ["x", None]
