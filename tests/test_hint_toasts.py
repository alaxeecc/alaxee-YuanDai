"""网页里写给他的说明不算程序出错（2026-12-07 每日体检，docs/decisions/0003）。

云端查到 4 种“新的程序出错”里 3 种是设计好的话：喊名字叫醒成功（kind=wake）、
网页提示框里的“手上有别的事”“先粘贴InstaBox API Key”——前端把每条红色提示都上报，
体检把它们数成了错，天天误报。改法：说明类提示走 hintToast（红着显示、不上报），
真失败（异常、请他转告开发者的那句）照旧 toast(..., true) 上报。这里守住两条通道不被改回去。
"""
from __future__ import annotations

from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "yuandai" / "webui" / "app.js").read_text(encoding="utf-8")


def test_hint_toast_shows_red_but_never_reports():
    assert "function hintToast(text) { toastShow(text, true, false); }" in JS
    i = JS.index("function toastShow(")
    body = JS[i:JS.index("\n}", i)]
    assert 'if (report) reportProblem("提示框"' in body        # 上报只由 report 开关控制
    assert "reportProblem" not in JS[JS.index("function hintToast("):i]   # hintToast 自己不上报


def test_guidance_toasts_go_through_hint_not_report():
    for msg in ("先选一个模型吧", "请先填写接口地址", "请先选择或填写模型名",
                "图片和文件等她答完再发", "还在传，稍等一下",
                "她还没停下来，稍等再点一次", "先粘贴 GitHub 上 Skill 的网页地址",
                "先写一句回复", "语音组件还没装好", "语音用不了", "没有拿到麦克风"):
        assert f'hintToast("{msg}' in JS, f"说明类提示没走 hintToast：{msg}"
    assert JS.count('hintToast("先选一个模型吧")') == 8   # 12-09 起多一个：评估页「浏览器真用」按钮的同一句守卫
    assert 'toast("先选一个模型吧", true)' not in JS
    # 他点“让她现在上网”被拦下的原话（“手上有别的事”）是说明
    assert 'catch (err) { hintToast(err.message); }   // 服务器拦下来的原话' in JS


def test_real_failures_still_report():
    assert 'reportProblem("提示框", text, new Error().stack)' in JS   # 通道还在
    # “请把这句话告诉开发者”的那句照旧上报；异常消息也照旧
    assert 'toast("语音连接断了' in JS
    assert JS.count("toast(e.message, true)") + JS.count("toast(err.message, true)") > 40
