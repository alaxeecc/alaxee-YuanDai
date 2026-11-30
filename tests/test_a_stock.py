"""项目自带的 a-stock 技能：换掉他装的两个股票技能（一个 akshare 改名后跑不起来，一个要付费 Key）。

不连网：用一个假的 akshare 给出行情，检查脚本的输出（JSON、中文、指标、名字查代码、回测）。"""
from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills" / "a-stock" / "scripts" / "a_stock.py"


def _bars(n=400, seed=1):
    rng = np.random.default_rng(seed)
    close = 10 * np.exp(np.cumsum(rng.normal(0.001, 0.02, n)))
    days = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=n)
    return pd.DataFrame({"date": days, "open": close * 0.995, "high": close * 1.02, "low": close * 0.98, "close": close,
                         "volume": rng.integers(1e6, 5e6, n).astype(float), "amount": close * 3e6})


@pytest.fixture()
def tool(tmp_path, monkeypatch):
    calls = []
    fake = types.ModuleType("akshare")

    def hist_sina(symbol, start_date="", end_date="", adjust=""):
        calls.append(("sina", symbol))
        if symbol == "sz000002":
            raise ConnectionError("新浪连不上")
        df = _bars()
        return df[(df["date"] >= pd.to_datetime(start_date)) & (df["date"] <= pd.to_datetime(end_date))]

    def hist_tx(symbol, start_date="", end_date="", adjust=""):
        calls.append(("tx", symbol))
        return _bars(seed=2)

    fake.stock_zh_a_hist_sina = hist_sina
    fake.stock_zh_a_hist_tx = hist_tx
    fake.stock_zh_a_hist_em = lambda **k: (_ for _ in ()).throw(ConnectionError("东财限流"))
    fake.stock_info_a_code_name = lambda: pd.DataFrame({"code": ["600519", "000002", "000001", "600000"],
                                                        "name": ["贵州茅台", "万  科Ａ", "平安银行", "浦发银行"]})
    monkeypatch.setitem(sys.modules, "akshare", fake)
    import stock.data as sd
    monkeypatch.setattr(sd, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(sd.time, "sleep", lambda s: None)
    spec = importlib.util.spec_from_file_location("a_stock_cli", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.calls = calls
    return mod


def run(tool, capsys, *argv):
    with pytest.raises(SystemExit) as e:
        tool.main(list(argv))
    return e.value.code, json.loads(capsys.readouterr().out)


def test_analyze_by_name_gives_indicators_in_plain_words(tool, capsys):
    code, r = run(tool, capsys, "analyze", "茅台", "--days", "60")
    assert code == 0 and r["ok"] and r["code"] == "600519" and r["name"] == "贵州茅台"
    assert len(r["data_until"]) == 10 and r["data_until"][4] == "-"
    assert all(r["ma"][k] is not None for k in ("ma5", "ma10", "ma20", "ma60"))
    assert {"dif", "dea", "hist", "last_cross"} <= set(r["macd"]) and r["kdj"]["state"] and r["boll"]["position"]
    assert len(r["recent"]) == 10 and r["signals"][0].startswith("均线：") and "不构成买卖建议" in r["disclaimer"]


def test_falls_back_to_the_next_source_and_caches(tool, capsys):
    code, r = run(tool, capsys, "analyze", "000002")
    assert code == 0 and r["name"] == "万科Ａ"
    assert ("sina", "sz000002") in tool.calls and ("tx", "sz000002") in tool.calls


def test_ambiguous_or_unknown_name_asks_instead_of_guessing(tool, capsys):
    code, r = run(tool, capsys, "analyze", "银行")
    assert code == 1 and not r["ok"] and "平安银行" in r["hint"] and "浦发银行" in r["hint"]
    code, r = run(tool, capsys, "find", "不存在的公司")
    assert code == 1 and not r["ok"]


def test_backtest_follows_real_trading_rules(tool, capsys):
    code, r = run(tool, capsys, "backtest", "600519", "--rule", "MACD", "--cash", "2000")
    assert code == 0 and r["ok"] and r["results"] and "最低 5 元" in r["rules"]
    code, r = run(tool, capsys, "backtest", "600519", "--rule", "瞎编")
    assert code == 1 and "MACD" in r["hint"]


def test_missing_akshare_says_how_to_install(tool, capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "akshare", None)      # import akshare → ModuleNotFoundError
    import stock.data as sd
    monkeypatch.setattr(sd, "SOURCES", [("sina", lambda *a: __import__("akshare"))])
    code, r = run(tool, capsys, "find", "茅台")
    assert code == 1 and "akshare" in r["error"] and "pip install" in r["hint"]
