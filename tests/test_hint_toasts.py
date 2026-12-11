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
    # 评估入口共用一个守卫，不能再按文案出现次数推断覆盖的按钮数。
    start = JS.index("async function evalAction(")
    eval_guard = JS[start:JS.index("\n}", start)]
    assert 'if (!stop && !state.configured) { hintToast("先选一个模型吧")' in eval_guard
    assert '$("#eval-run").addEventListener("click", () => evalAction(false' in JS
    assert '$("#" + id).addEventListener("click", () => evalAction(false, {suite}))' in JS
    assert 'toast("先选一个模型吧", true)' not in JS
    # 服务器明确拒绝上网时，说明放在状态栏，不作为程序异常上报。
    start = JS.index('$("#outing-go").addEventListener("click"')
    outing = JS[start:JS.index("\n});", start)]
    assert 'response.status >= 400 && response.status < 500' in outing
    assert 'typeof data.detail === "string" ? data.detail' in outing
    assert 'outingGoUncertain = true' in outing


def test_real_failures_still_report():
    assert 'reportProblem("提示框", text, new Error().stack)' in JS   # 通道还在
    # “请把这句话告诉开发者”的那句照旧上报；异常消息也照旧
    assert 'toast("语音连接断了' in JS
    # 检查真实调用链，而非脆弱地统计文本次数：错误 toast、未捕获异常仍走上报。
    assert "function toast(text, isErr = false) { toastShow(text, isErr, isErr); }" in JS
    assert 'window.addEventListener("error"' in JS and 'window.addEventListener("unhandledrejection"' in JS
    assert 'toast(e.message, true)' in JS
