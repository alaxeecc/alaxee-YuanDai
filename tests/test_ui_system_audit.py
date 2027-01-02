from __future__ import annotations

from scripts.ui_system_audit import PERIODS, PAGES, SNAPSHOT_WIDTHS, run_checks


def test_ui_source_graph_and_state_coverage_are_complete():
    result = run_checks()
    assert result["ok"], result
    assert result["coverage"]["pages"] == list(PAGES)
    assert result["coverage"]["periods"] == list(PERIODS)
    assert result["coverage"]["snapshot_widths"] == list(SNAPSHOT_WIDTHS)
    assert len(result["coverage"]["settings_tabs"]) >= 19


def test_v8_index_is_reproducible_from_its_local_build_sources():
    result = run_checks()
    generated = next(item for item in result["checks"] if item["name"] == "v8 generated index")
    assert generated["ok"], generated
