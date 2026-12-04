"""界面手感的回归检查（12-04 他的反馈）：
1. 语音线跳得太大，要克制——她大声说话时线最多上下摆十来个像素，不能再回到 ±40；
2. 点屏幕空白（后面的房间）对话页自己收回去，但在信笺里拖出去选字不算。
实际效果用无头浏览器量过（大声 ±8.5px、小声 ±6px；五种点击情况都对），这里守住代码不被改回去。"""
from __future__ import annotations

import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "yuandai" / "webui" / "app.js").read_text(encoding="utf-8")


def _num(pattern: str) -> float:
    m = re.search(pattern, JS)
    assert m, pattern
    return float(m.group(1))


def test_voice_line_amplitude_is_restrained():
    # 她说话时随音量加的幅度：之前是线高的 0.4 倍（±42px 左右），现在不超过 0.12
    assert _num(r"\(herTalk \? ([\d.]+) : [\d.]+\);") <= 0.12
    # 你在说、她在听：也只动一点点
    assert _num(r'st === "listening"\) amp \+= lvl \* h \* ([\d.]+);') <= 0.06
    # 底子的呼吸摆动也收小了
    assert _num(r"breath \* ([\d.]+);") <= 1.0
    # 音量先开方压一压，大声和小声差得没那么大
    assert "const lvl = Math.sqrt(" in JS


def test_click_blank_room_collapses_chat():
    i = JS.index('$("#stage").addEventListener("click"')
    block = JS[i:i + 600]
    assert "closePanel()" in block
    assert 'mode !== "chat"' in block            # 只在信笺展开时
    assert "!was" in block                         # 按下也得在房间里（拖出去选字不算）
    assert 'showHistory(false)' in block           # 历史开着就一起关
    assert '$("#stage").addEventListener("pointerdown"' in JS
