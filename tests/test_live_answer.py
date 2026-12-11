"""回答边写边显示（12-07 他：看不到她写的过程 / 思考过程，像卡住了），和 markdown.js 的排版（他：回答格式还是不太好）。"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from yuandai.agent import Agent, DraftRelay, StepRecord
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry

WEB = Path(__file__).resolve().parents[1] / "yuandai" / "webui"


@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=8)


def make_agent(settings, llm):
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    return agent


def drafts(steps):
    return "".join(s.data.get("text", "") for s in steps if s.kind == "answer_draft")


def test_typed_chat_shows_the_answer_while_she_writes_it(settings):
    text = "## 结论\n\n今天下雨，记得带伞。出门前看一眼天气，路上慢一点。"
    agent = make_agent(settings, MockLLM([{"role": "assistant", "content": text, "tool_calls": []}]))
    steps = []
    r = agent.chat("今天要带伞吗", on_step=steps.append)
    assert r.ok and r.answer.endswith("路上慢一点。")
    kinds = [s.kind for s in steps]
    assert kinds.count("answer_draft") >= 2                      # 一小段一小段来的，不是写完一次给
    assert drafts(steps) == text
    assert "answer_delta" not in kinds                            # 打字聊天不是边写边说
    assert kinds.index("answer_draft") < len(kinds) - 1


def test_draft_does_not_carry_the_thinking(settings):
    llm = MockLLM([{"role": "assistant", "content": "<think>先算一下</think>\n\n1 公里是 1000 米。", "tool_calls": [],
                    "reasoning": "单位换算。"}])
    agent = make_agent(settings, llm)
    steps = []
    agent.chat("1 公里多少米", on_step=steps.append)
    assert "1 公里是 1000 米" in drafts(steps)
    assert "先算一下" not in drafts(steps)
    assert "先算一下" in "".join(s.data.get("text", "") for s in steps if s.kind == "reasoning")


def test_without_a_screen_nothing_is_drafted(settings):
    agent = make_agent(settings, MockLLM([{"role": "assistant", "content": "好的", "tool_calls": []}]))
    r = agent.chat("你好")                                         # 没有界面（on_step=None）：照常回答
    assert r.ok and r.answer == "好的"


def test_draft_relay_batches_and_resets():
    got: list[StepRecord] = []
    d = DraftRelay(got.append)
    d.feed("一二三")                                                # 第一段马上发（刚开始写，别让他干等）
    d.feed("四")
    d.end()
    assert "".join(s.data["text"] for s in got) == "一二三四"
    d.reset()
    assert got[-1].data == {"reset": True}
    n = len(got)
    d.reset()                                                       # 没写过东西：不用再清
    assert len(got) == n


def test_routing_can_still_switch_model_after_a_draft_was_shown():
    """草稿只是给他看的：第一个模型写了一半断了，照样换下一个（不像边写边说那样说出去了就不能换）。"""
    from yuandai.routing import RoutedLLM

    class Broken:
        def chat(self, messages, tools=None, on_text=None, on_reasoning=None, on_alive=None):
            if on_text:
                on_text("写了一半")
            raise RuntimeError("连接断了")

    class Good:
        def chat(self, messages, tools=None, on_text=None, on_reasoning=None, on_alive=None):
            if on_text:
                on_text("完整的回答")
            return {"role": "assistant", "content": "完整的回答", "tool_calls": []}

    seen, resets = [], []

    def on_text(t):
        seen.append(t)
    on_text.draft = True
    on_text.reset = lambda: resets.append(1)

    rc = RoutedLLM([("坏的", Broken()), ("好的", Good())], kind="chat")
    resp = rc.chat([{"role": "user", "content": "hi"}], None, on_text=on_text)
    assert resp["content"] == "完整的回答"
    assert seen == ["写了一半", "完整的回答"]
    assert len(resets) == 2                                          # 每换一个从头写之前都清一次草稿

    def spoken(t):                                                   # 真的说出去了（语音边写边说）：还是不换
        seen.append(t)
    rc2 = RoutedLLM([("坏的", Broken()), ("好的", Good())], kind="chat")
    with pytest.raises(RuntimeError):
        rc2.chat([{"role": "user", "content": "hi"}], None, on_text=spoken)


# ---------------------------------------------------------------- 排版（markdown.js）

def _md(cases: dict) -> dict:
    script = ("const m = require(%s); const c = %s; const out = {};"
              "for (const k in c) out[k] = k.startsWith('draft:') ? m.cleanDraft(c[k]) : m.renderMarkdown(c[k]);"
              "process.stdout.write(JSON.stringify(out));") % (json.dumps(str(WEB / "markdown.js")),
                                                               json.dumps(cases, ensure_ascii=False))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_markdown_handles_what_cloud_models_actually_write():
    got = _md({
        "hr": "第一段\n\n---\n\n第二段",
        "hr2": "上面\n***\n下面",
        "h5": "##### 小标题",
        "em": "这是*斜体*，这是**粗体**，这是***都有***，这是~~删掉的~~",
        "math": "2 * 3 * 4 = 24，snake_case_name 不变",
        "nested": "- 第一项\n  - 子项 A\n  - 子项 B\n- 第二项",
        "ol": "3. 第三\n4. 第四",
        "task": "- [ ] 没做\n- [x] 做了",
        "quote": "> 第一行\n> 第二行\n>\n> 第二段",
        "fence": "```python\nprint('<b>')\n```",
        "open_fence": "写到一半：\n```js\nconst a = 1;",
        "table": "| 名字 | 速度 |\n|:--|--:|\n| 27B | 18.6 |",
        "xss": "<img src=x onerror=alert(1)> [点我](javascript:alert(1)) [好的](https://example.com/\"onmouseover=x)",
        "draft:marks": "【语音】\n亲爱的【动作：笑】你好【表情",
    })
    assert got["hr"] == "<p>第一段</p><hr><p>第二段</p>"
    assert "<hr>" in got["hr2"] and "***" not in got["hr2"]
    assert got["h5"] == "<h5>小标题</h5>"
    assert "<em>斜体</em>" in got["em"] and "<strong>粗体</strong>" in got["em"]
    assert "<strong><em>都有</em></strong>" in got["em"] and "<del>删掉的</del>" in got["em"]
    assert "<em>" not in got["math"] and "snake_case_name" in got["math"]
    assert got["nested"] == "<ul><li>第一项<ul><li>子项 A</li><li>子项 B</li></ul></li><li>第二项</li></ul>"
    assert got["ol"].startswith('<ol start="3">')
    assert got["task"].count('type="checkbox"') == 2 and "checked" in got["task"] and "[x]" not in got["task"]
    assert got["quote"].count("<blockquote>") == 1 and got["quote"].count("<p>") == 2
    assert '<pre data-lang="python" tabindex="0" role="region" aria-label="代码"><code>print(&#39;&lt;b&gt;&#39;)</code></pre>' in got["fence"]
    assert '<pre data-lang="js" tabindex="0" role="region" aria-label="代码"><code>const a = 1;</code></pre>' in got["open_fence"]
    assert "<table>" in got["table"] and 'text-align:right' in got["table"]
    assert "<img" not in got["xss"] and 'href="javascript' not in got["xss"]
    assert "&quot;onmouseover" in got["xss"] and '" onmouseover' not in got["xss"]   # 引号转义了，跳不出 href
    assert got["draft:marks"] == "亲爱的你好"


def test_page_loads_markdown_before_app_and_app_streams_drafts():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert html.index("/static/markdown.js") < html.index("/static/app.js")
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert "function renderMarkdown" not in app                     # 只有一份（markdown.js）
    assert 'ev.type === "answer_draft"' in app
    assert "r.d.open = false" not in app                            # 想完不再马上收起
