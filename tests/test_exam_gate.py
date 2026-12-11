"""发布关卡看记忆考试分数（packaging/exam_gate.py）+ 云端只给分数的函数（pi_exam_scores）。"""
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("exam_gate", ROOT / "packaging" / "exam_gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def row(version, passed, ts, valid=20, total=20, model="glm-4-flash", exam_v="2", complete=True):
    return {"version": version, "passed": passed, "valid": valid, "total": total, "ts": ts, "model": model,
            "exam_v": exam_v, "complete": complete}


def test_same_address_and_key_as_the_app():
    from yuandai import pi_cloud
    assert gate.URL == pi_cloud.DEFAULT_URL and gate.KEY == pi_cloud.DEFAULT_KEY


def test_no_scores_or_nothing_to_compare_never_blocks():
    assert gate.decide([])[0]
    assert gate.decide([row("0.17.0", 10, 3)])[0]                                   # 第一次考
    ok, msg = gate.decide([row("0.17.0", 10, 3, model="别的模型"), row("0.16.4", 18, 2)])
    assert ok and "没有更早的分数" in msg                                             # 换了模型：没法比
    assert gate.decide([row("0.17.0", 2, 3, complete=False), row("0.16.4", 18, 2)])[0]   # 没考完的不算
    assert gate.decide([row("0.17.0", 2, 3, valid=10), row("0.16.4", 18, 2)])[0]          # 一半是模型出错：不算


def test_a_real_drop_blocks_until_fixed_or_acknowledged():
    old = [row("0.16.4", 17, 3), row("0.16.3", 18, 2), row("0.16.2", 17, 1)]
    ok, msg = gate.decide([row("0.17.0", 13, 4)] + old)
    assert not ok and "0.17.0" in msg and "85%" in msg and "不出包" in msg
    assert gate.decide([row("0.17.0", 13, 4)] + old, {"0.17.0"})[0]                   # 查过了
    assert gate.decide([row("0.17.0", 15, 4)] + old)[0]                               # 掉 2 题：在免费模型的起伏里
    assert gate.decide([row("0.17.0", 14, 5), row("0.17.0", 13, 4)] + old)[0] is False  # 再考一次平均 67.5%：确实掉了
    assert gate.decide([row("0.17.0", 19, 5), row("0.17.0", 13, 4)] + old)[0]          # 再考一次平均 80%：第一次是运气差
    assert gate.decide([row("0.17.1", 18, 6), row("0.17.0", 13, 4)] + old)[0]          # 修好了：新版本的分数回来


def test_ack_file_lines(tmp_path):
    p = tmp_path / "ack.txt"
    p.write_text("# 注释\n0.17.0 免费模型换了\n\n", encoding="utf-8")
    assert gate.acked(p) == {"0.17.0"} and gate.acked(tmp_path / "没有") == set()
    assert gate.acked() == set()                                                      # 仓库里那份现在是空的


def test_cloud_trouble_does_not_block(monkeypatch, capsys):
    def boom(*a, **k):
        raise OSError("down")
    monkeypatch.setattr(gate, "fetch", boom)
    assert gate.main() == 0 and "照常出包" in capsys.readouterr().out
    monkeypatch.setattr(gate, "fetch", lambda: [row("0.17.0", 10, 4), row("0.16.4", 18, 3)])
    assert gate.main() == gate.BLOCK == 3 and "::warning" in capsys.readouterr().out


def test_should_build_runs_the_gate_only_when_building():
    sh = (ROOT / "packaging" / "should_build.sh").read_text(encoding="utf-8")
    assert 'if [ "$go" = "true" ]' in sh and "exam_gate.py" in sh and '"$rc" = "3"' in sh


def test_cloud_function_only_hands_out_scores():
    sql = (ROOT / "memory" / "supabase" / "migrations" / "20261206100000_pi_exam_scores.sql").read_text(encoding="utf-8")
    body = sql.split("AS $$", 1)[1].split("$$;", 1)[0]
    assert "e.type = 'exam.memory'" in body and "SECURITY DEFINER" in sql
    picked = set(re.findall(r"'(\w+)', ", body))
    assert picked <= {"ts", "version", "exam_v", "model", "passed", "valid", "total", "complete"}
    assert not re.search(r"\b(DELETE|UPDATE|INSERT|DROP|TRUNCATE|ALTER)\b", body.upper())      # 只读
    assert "GRANT EXECUTE ON FUNCTION public.pi_exam_scores(integer) TO anon" in sql


def test_ci_summary_distinguishes_missing_scores_from_comparison(tmp_path, monkeypatch):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    def offline():
        raise OSError("synthetic")
    monkeypatch.setattr(gate, "fetch", offline)
    assert gate.main() == 0
    assert "未验证" in summary.read_text(encoding="utf-8")
    summary.write_text("", encoding="utf-8")
    monkeypatch.setattr(gate, "fetch", lambda: [])
    assert gate.main() == 0
    assert "未验证" in summary.read_text(encoding="utf-8")
    summary.write_text("", encoding="utf-8")
    monkeypatch.setattr(gate, "fetch", lambda: [row("1.0.1", 18, 2), row("1.0.0", 18, 1)])
    assert gate.main() == 0
    assert "没有掉" in summary.read_text(encoding="utf-8")
    assert "未验证" not in summary.read_text(encoding="utf-8")


def test_ci_summary_write_failure_does_not_change_gate_policy(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "missing" / "summary"))
    monkeypatch.setattr(gate, "fetch", lambda: [row("1.0.1", 10, 2), row("1.0.0", 18, 1)])
    assert gate.main() == gate.BLOCK
