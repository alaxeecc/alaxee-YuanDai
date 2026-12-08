# -*- coding: utf-8 -*-
"""对话历史里的文件：她那句带的是路径字符串，下一轮组装上下文不能再炸（12-09 他截图的 TypeError）。

链路（复现过的）：她上一轮写过文件 → agent.py 往历史写 {"files": ["C:/.../x.py"]}（路径 str 列表）
→ 下一轮 plain_context → attach_block 对每个 f 取 f['name'] →
TypeError: string indices must be integers, not 'str' → 聊天出口裸返回 → 界面错误卡「这次没做成」。
修：attach_block 兼容路径字符串（读侧兜底，他机器上已有的旧记录也得能过）。
"""
from yuandai.agent import plain_context
from yuandai.documents import attach_block


def test_attach_block_accepts_path_strings():
    out = attach_block(["C:\\Users\\Alaxee\\Desktop\\报告.docx", "/home/u/proj/main.py"], full=False)
    assert "报告.docx" in out and "main.py" in out
    assert "C:\\Users\\Alaxee\\Desktop\\报告.docx" in out   # 路径原样留着，她能直接 read_file


def test_attach_block_still_handles_dicts():
    out = attach_block([{"name": "合同.docx", "path": "data/files/合同.docx", "size": 12, "summary": "他发的"}], full=False)
    assert "合同.docx" in out and "他发的" in out


def test_plain_context_survives_assistant_files_as_paths():
    """他截图那条链路的回归：她写过文件之后，他下一句话必须能正常组装。"""
    hist = [
        {"role": "user", "content": "把这个整理成文件"},
        {"role": "assistant", "content": "写好了", "did": ["write_file「整理.md」"],
         "files": ["D:/workspace/2026-12-09 整理.md"]},
        {"role": "user", "content": "云宝今天还上网吗"},
    ]
    out = plain_context(hist)
    assert out and out[-1]["role"] == "user" and out[-1]["content"].endswith("云宝今天还上网吗")
    assert any("2026-12-09 整理.md" in m["content"] for m in out)


def test_fail_text_carries_origin_and_reports(monkeypatch):
    """聊天出口的错误文案：带「出在 文件:行」+ 真的上报了云端（12-09 以前两样都没有）。"""
    from yuandai import agent as agent_mod
    seen = {}
    monkeypatch.setattr("yuandai.diagnostics.report_exc",
                        lambda where, exc=None, echo=True: seen.setdefault("where", where))
    try:
        {}["x"]
    except KeyError as e:
        txt = agent_mod.fail_text(e, "聊天")
    assert txt.startswith("KeyError") and "出在" in txt
    assert seen.get("where") == "聊天"
