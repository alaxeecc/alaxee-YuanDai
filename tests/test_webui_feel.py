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
    assert _num(r"herTalk \? [\d.]+ \+ breath \* [\d.]+ \+ lvl \* h \* ([\d.]+) : 0;") <= 0.12
    # 底子的呼吸摆动也收小了
    assert _num(r"herTalk \? [\d.]+ \+ breath \* ([\d.]+)") <= 1.0
    # 音量先开方压一压，大声和小声差得没那么大
    assert "const lvl = Math.sqrt(" in JS


def test_only_her_speaking_moves_the_line_listening_and_thinking_glow():
    """12-04：听他说话、她在想的时候线要是也微微动，就和她小声说话分不清——那两种时候只发光（有点反应），不起伏。"""
    assert "let amp = herTalk ?" in JS and ": 0;" in JS.split("let amp = herTalk ?", 1)[1].split("\n", 1)[0]
    i = JS.index("const glowTo =")
    glow = JS[i:i + 300]
    assert "lvl * 0.75" in glow                       # 他说话：光跟着音量亮一点
    assert '"thinking" ? 0.22 + 0.5 * slow' in glow   # 她在想：慢慢一明一暗
    assert "光点沿着线来回走" in JS                    # 走来走去的光点留着（12-04 他说留着也好）


def test_hangup_keeps_her_working_and_word_hangs_up():
    i = JS.index("function stopVoice(")
    body = JS[i:i + 900]
    assert "awayWatch(kept)" in body and "setThinking(voice.turn, false)" not in body
    assert '"/api/voice/hangup", { by:' in body
    assert 'ev.type === "voice_hangup_word"' in JS and 'hangUpByUser("word")' in JS
    assert "async function awayPoll" in JS


def test_click_blank_room_collapses_chat():
    i = JS.index('$("#stage").addEventListener("click"')
    block = JS[i:i + 600]
    assert "closePanel()" in block
    assert 'mode !== "chat"' in block            # 只在信笺展开时
    assert "!was" in block                         # 按下也得在房间里（拖出去选字不算）
    assert 'showHistory(false)' in block           # 历史开着就一起关
    assert '$("#stage").addEventListener("pointerdown"' in JS


def test_clicking_the_caption_opens_chat_and_it_stays_open():
    """12-04：点线上面那行字打开对话，对话闪一下就没了（同一下点击冒泡到“点空白收回”）。"""
    i = JS.index('$("#stage").addEventListener("pointerdown"')
    down = JS[i:i + 200]
    assert 'mode === "chat"' in down and 'closest("#stage-sub")' in down
