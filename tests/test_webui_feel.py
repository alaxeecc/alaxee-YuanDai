"""界面手感的回归检查（12-04 他的反馈）：
1. 语音线跳得太大，要克制——她大声说话时线最多上下摆十来个像素，不能再回到 ±40；
2. 点屏幕空白（后面的房间）对话页自己收回去，但在信笺里拖出去选字不算。
实际效果用无头浏览器量过（大声 ±8.5px、小声 ±6px；五种点击情况都对），这里守住代码不被改回去。"""
from __future__ import annotations

import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "yuandai" / "webui" / "app.js").read_text(encoding="utf-8")
HTML = (Path(__file__).resolve().parents[1] / "yuandai" / "webui" / "index.html").read_text(encoding="utf-8")
CSS = (Path(__file__).resolve().parents[1] / "yuandai" / "webui" / "style.css").read_text(encoding="utf-8")


def _num(pattern: str) -> float:
    m = re.search(pattern, JS)
    assert m, pattern
    return float(m.group(1))


def test_voice_line_amplitude_is_restrained():
    # 她说话时随音量加的幅度：最早是线高的 0.4 倍（±42px 左右）太顶；12-04 他又说可以再大一些——放到 0.2，还是不顶满
    k = _num(r"herTalk \? [\d.]+ \+ breath \* [\d.]+ \+ lvl \* h \* ([\d.]+) : 0;")
    assert 0.15 <= k <= 0.25
    # 底子的呼吸摆动也跟着大一点，但不乱晃
    assert _num(r"herTalk \? [\d.]+ \+ breath \* ([\d.]+)") <= 1.5
    # 音量先开方压一压，大声和小声差得没那么大
    assert "const lvl = Math.sqrt(" in JS


def test_only_her_speaking_moves_the_line_listening_and_thinking_glow():
    """12-04：听他说话、她在想的时候线要是也微微动，就和她小声说话分不清——那两种时候只发光（有点反应），不起伏。"""
    assert "let amp = herTalk ?" in JS and ": 0;" in JS.split("let amp = herTalk ?", 1)[1].split("\n", 1)[0]
    i = JS.index("const glowTo =")
    glow = JS[i:i + 300]
    assert "lvl * 0.7" in glow                        # 他说话：光跟着音量亮一点
    assert '"thinking" ? 0.2 + 0.6 * slow' in glow    # 她在想：慢慢一明一暗
    assert "光点沿着线来回走" in JS                    # 走来走去的光点留着（12-04 他说留着也好）


def test_glow_is_a_bloom_not_a_wider_line_and_amplitude_is_bigger():
    """12-04（v.0220 之后）：上一版的“发光”是把线加粗 + 底下一块椭圆，他说分明是加宽、草率。
    现在线宽从头到尾不变，光是同一条线模糊开、叠加（lighter）在后面的几层；幅度比上一版大。"""
    i = JS.index("function drawLine(")
    body = JS[i:JS.index("\n}\n", i)]
    assert "globalCompositeOperation = \"lighter\"" in body and "g.filter = `blur(" in body
    assert "lineWidth * (1 +" not in body and "ellipse(" not in body     # 不加粗、不画椭圆
    amp = body.split("let amp = herTalk ?", 1)[1].split("\n", 1)[0]
    assert "1.4 + breath * 1.2 + lvl * h * 0.2" in amp


def test_home_buttons_hide_until_the_pointer_reaches_the_top():
    """12-04：主页面的按钮也要显隐——一直显示没必要，以后可能做成壁纸。默认平时收起，鼠标到屏幕上边才出来；
    也能选“鼠标不动才收”或“一直在”。"""
    for v in ("hover", "idle", "always"):
        assert f'name="ui-chrome" value="{v}"' in HTML
    assert 'chrome: ["yuandai-chrome", "hover"]' in JS
    assert "const TOP_ZONE =" in JS and "peek.top = top" in JS and 'classList.toggle("top-peek"' in JS
    assert 'classList.toggle("chrome-hover", immPref("chrome") === "hover")' in JS
    assert "revealTop(6000)" in JS                                   # 新版本刚出来亮一会儿
    rule = CSS.split("body.chrome-hover.mode-her[data-view=chat]:not(.top-peek):not(.top-flash)", 1)[1].split("}", 1)[0]
    for sel in (".winctl", ".update-pill", ".presence", ".sidebar", ".switcher"):
        assert sel in rule
    assert "opacity: 0" in rule and "pointer-events: none" in rule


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
    assert '(mode === "chat" && document.body.dataset.view === "chat")' in block   # 只在信笺展开时（或她在做的事那张开着）
    assert "!was" in block                         # 按下也得在房间里（拖出去选字不算）
    assert 'showHistory(false)' in block           # 历史开着就一起关
    assert '$("#stage").addEventListener("pointerdown"' in JS


def test_clicking_the_caption_opens_chat_and_it_stays_open():
    """12-04：点线上面那行字打开对话，对话闪一下就没了（同一下点击冒泡到“点空白收回”）。"""
    i = JS.index('$("#stage").addEventListener("pointerdown"')
    down = JS[i:i + 400]
    assert 'mode === "chat"' in down and 'closest("#stage-sub")' in down


def test_tasks_sheet_and_plan_card_follow_v5():
    """界面 F：她在做的事是房间一边的一张玻璃（跟着信笺左右、点房间收回）；每件事一颗星，列过计划的有
    “第几步 / 共几步”和进度条（她在做时呼吸、流光）；对话里的计划卡同一套，做完就静下来。"""
    assert "function taskBar(st, live)" in JS and '"x-bar" + (live ? " live" : "")' in JS
    i = JS.index("function renderTask(")
    body = JS[i:JS.index("\n}\n", i)]
    assert "`第 ${at} 步 / 共 ${steps.total} 步`" in body and "card.append(taskBar(" in body
    assert 'el("span", "xstar")' in body
    i = JS.index("function planBox(")
    plan = JS[i:JS.index("\n}\n", i)]
    assert '"plan x-plan" + (live ? " live" : "")' in plan and '"步骤："' not in plan
    assert "planBox(ev, true)" in JS and 'turn.plan.classList.remove("live")' in JS
    assert "const sheet = SHEETS.includes(document.body.dataset.view);" in JS       # 点房间空白处收回
    sheet = "body:is([data-view=tasks], [data-view=memory], [data-view=settings], [data-view=room])"
    assert sheet + " .views {" in CSS and "body.letter-left:is([data-view=tasks], [data-view=memory], [data-view=settings], [data-view=room]) .views" in CSS
    assert sheet + " .stage-img { filter: var(--x-scene);" in CSS                  # 房间不变暗、不模糊
    assert ".x-bar.live b { opacity: 1; animation: x-sheen" in CSS
    assert "x-spin" not in CSS                                                     # 转到一半像 ×，不转


def test_memory_and_settings_are_the_same_glass_light_by_day():
    """界面 G：她记得的、设置也是房间一边的一张（设置宽一些），点房间收回；晨曦 / 白昼浅色玻璃，输入框、下拉、
    主按钮跟着换（主按钮是字色实心：夜里象牙白、白天梅子棕），键盘焦点一圈时段主色。"""
    assert 'const SHEETS = ["tasks", "memory", "settings", "room"];' in JS
    assert "body[data-view=settings] .views { width: min(860px, calc(100vw - 80px)); }" in CSS
    light = CSS.rsplit(":root[data-p=noon] body:is([data-view=tasks], [data-view=memory], [data-view=settings], [data-view=room]) .views {", 1)[1].split("}", 1)[0]
    assert "--field: rgba(255, 255, 255, .62)" in light and "color-scheme: light" in light
    assert "--ivory: var(--x-ink); --on-ivory: var(--x-solid);" in CSS
    assert ":is(.primary, .primary.small, .primary.big, #update-now) {\n    background: var(--x-ink); color: var(--x-solid);" in CSS
    assert "select option { background: var(--x-solid); color: var(--x-ink); }" in CSS
    # 12-09 焦点环单一化：跟着天色（--focus-ring = var(--x-accent, var(--accent))），浅色玻璃自动换
    assert "--focus-ring: var(--x-accent, var(--accent))" in CSS
    assert "面板一直是深色磨砂玻璃" not in HTML                                         # 说明跟着改


def test_room_and_time_sheet_and_ctrl_k():
    """曦光 H：房间和时间是同一张玻璃，只看她在哪（不指挥她走动），天色可固定成一天四时；Ctrl K 找东西。"""
    # 房间和时间：一个侧边面板，和别的面板同一套玻璃
    assert 'id="view-room"' in HTML and 'data-view="room"' in HTML
    assert '"room"]' in JS.split("const SHEETS")[1].split("\n")[0]
    sheet = CSS.rsplit("body:is([data-view=tasks], [data-view=memory], [data-view=settings], [data-view=room]) .views {", 1)
    assert len(sheet) == 2
    # 她去哪个房间是她自己的生活定的：页面里不调用任何“让她走”的接口
    body = JS.split("function renderRoomSheet()")[1].split("\n}\n")[0]
    assert "api(" not in body and "presenceInfo" in body
    # 天色：跟着时间或固定成四时之一；老的 a / b 自动换掉；图标和房间图一起跟着
    assert 'FIXED_PERIODS = ["night", "day", "morning", "noon"]' in JS
    assert 'if (old === "a") lsSet(THEME_KEY, "noon"); else if (old === "b") lsSet(THEME_KEY, "night");' in JS
    assert "fixedPeriod() || autoPeriod(h)" in JS
    assert "const fixed = fixedPeriod()" in JS.split("function roomImage(")[1].split("\n}\n")[0]
    for v in ("auto", "night", "day", "morning", "noon"):
        assert f'name="ui-theme" value="{v}"' in HTML
    assert 'value="a"' not in HTML.split('name="ui-theme"')[1][:40]
    # Ctrl K：一个对话框，在脚本前面（脚本一加载就要找到它）；↑↓ 回车 Esc
    assert HTML.index('id="pal"') < HTML.index('<script src="/static/app.js')
    assert '(e.ctrlKey || e.metaKey)' in JS and 'e.key.toLowerCase() === "k"' in JS
    pal = JS.split("function palFilter(")[1]
    assert '"ArrowDown"' in JS and 'e.key === "Enter"' in JS and "/api/chats" in JS.split("async function openPal()")[1]
    assert "memState_(m) === \"active\"" in JS.split("async function openPal()")[1]
    assert "words.every" in pal


def test_model_button_never_sits_under_the_top_right_buttons():
    """12-04：加了“房间和时间”后右上角多一个按钮，顶栏还按 4 个留位置，模型按钮压住了“对话”。现在按实际宽度留。"""
    assert "--dock-w" in JS and "new ResizeObserver(setDock)" in JS
    assert ".topbar { padding-right: calc(var(--dock-w, 232px) + 22px + 14px); }" in CSS
    assert "body.frameless .topbar { padding-right: calc(var(--dock-w, 232px) + 136px + 14px); }" in CSS
    assert "padding-right: 330px" not in CSS and "padding-right: 218px" not in CSS


def test_new_output_never_drags_him_down_when_he_scrolled_up():
    # 12-04：往上翻着看时，新的输出 / 步骤一来就把他拽回底部。现在只有本来就在底部附近才跟着走
    body = JS.split("function scrollDown(force) {", 1)[1].split("\n}", 1)[0]
    assert "if (force !== true && !followLatest) { showToLatest(true); return; }" in body
    assert "followLatest = nearBottom($(\"#messages\"));" in JS
    assert 'id="to-latest"' in HTML and "scrollDown(true)" in JS
    # 图片加载完的回调不能把 load 事件当成 force 传进去
    assert 'addEventListener("load", scrollDown' not in JS


def test_plan_card_stays_pinned_while_steps_scroll_under_it():
    # 第一版用 sticky 贴在滚动区里，上边总漏出后面滚过的字；现在放在滚动区外面单独一格，做完回到这一轮开头
    plan = JS.split('} else if (ev.type === "plan") {', 1)[1].split("} else if", 1)[0]
    assert "dockPlan(turn, ev);" in plan
    assert HTML.index('id="plan-dock"') < HTML.index('id="messages"')
    assert "position: sticky" not in CSS.rsplit(".plan.x-plan.pinned {", 1)[1].split("}", 1)[0]
    pin = JS.split("function pinPlan(turn, box) {", 1)[1].split("\n}", 1)[0]
    assert 'el("div", "p-body")' in pin                  # 标题和进度条不跟着滚
    assert ".x-plan.pinned .p-body { flex: 1 1 auto; min-height: 0; overflow-y: auto;" in CSS
    done = JS.split('} else if (ev.type === "done") {', 1)[1].split("setThinking", 1)[0]
    assert "unpinPlan(turn);" in done


def test_tool_cards_show_time_latest_output_and_can_stop_one_step():
    assert "t.timer = setInterval(() => tickTool(t), 1000);" in JS
    assert 'if (ev.type === "pulse") { showPulse(turn, ev); return; }' in JS
    assert "可能卡住了" in JS and '"/api/stop-step"' in JS
    # 收着的卡片也看得见：放在 summary 里
    assert 't.d.querySelector("summary").append(t.live);' in JS


def test_after_hanging_up_he_can_still_stop_her():
    # 12-04：挂了电话她接着做，网页上却没有停止键了
    assert "function showStop() { $(\"#stop\").hidden = !(running || busyAway); }" in JS
    watch = JS.split("async function awayWatch(turn) {", 1)[1].split("\n}", 1)[0]
    assert "setBusyAway(true);" in watch
    poll = JS.split("async function awayPoll() {", 1)[1].split("\n}", 1)[0]
    assert poll.count("setBusyAway(false);") == 2
    # 刚打开页面时她正在做（电话里交代的）：停止键也亮着
    assert "if (state.busy) setTimeout(watchBusy, 0);" in JS


def test_every_page_but_chat_scrolls_when_it_is_too_tall():
    """12-05 他：房间页下面超出屏幕了，却没有滚动条，下面的看不到。原来是一页页点名能滚，房间页没点到。
    现在除了对话（它自己里面滚），每一页都能滚；以后加新页面也不会漏。"""
    import re
    root = Path(__file__).resolve().parents[1] / "yuandai" / "webui"
    css = (root / "style.css").read_text(encoding="utf-8")
    html = (root / "index.html").read_text(encoding="utf-8")
    assert ".view.active:not(#view-chat) { overflow-y: auto; }" in css
    views = re.findall(r'<section id="view-([a-z]+)" class="view', html)
    assert "room" in views and "chat" in views and len(views) >= 5
    # 没有哪一页又被单独设成不能滚（记忆页星图展开时整页交给星图，是特意的）
    for v in views:
        for m in re.finditer(r"#view-" + v + r"\.active[^{]*\{[^}]*overflow(-y)?:\s*(hidden|visible|clip)", css):
            assert v == "memory" and "mem-sky" in css[max(0, m.start() - 120):m.start()], m.group(0)


def test_small_things_he_noticed_on_12_06():
    """12-06 他：房间页“她自己上网”的卡片打开过一会儿自己缩起来；本地模型设置放在“模型”里面比较合适。"""
    load = JS[JS.index("function showOutings(r)"):JS.index('$("#outing-on").addEventListener')]
    assert "list.dataset.sig === sig" in load and 'details.outing[open]' in load and "c.open = true" in load
    assert 'data-group="models" data-tab="brain"' in HTML and 'data-group="advanced" data-tab="brain"' not in HTML
    assert HTML.index('data-tab="model"') < HTML.index('data-tab="brain"') < HTML.index('data-tab="voice"')


def test_settings_frequency_row_label_stays_horizontal():
    """12-08 他截图：设置 → 能力里“她自己进化的频率”的说明被挤成一列竖排字、右边空一大片。
    根因 = 通用 `.card select { width: 100% }` 把下拉撑满，`.field-line > span`（min-width: 0）被压成 0 宽，
    中文逐字换行。number input 当年同款修过（width: 96px; flex: none），select 在这里补同款。"""
    assert ".field-line select { width: auto; flex: none; }" in CSS
    # p-evolve 确实住在 field-line 行里（HTML 结构没变，规则才对得上）
    i = HTML.index('id="p-evolve"')
    assert HTML.rfind('<div class="field-line">', 0, i) != -1


def test_settings_tabs_use_sliding_pill_not_border():
    """12-09 果冻第二批：设置的第二排（.set-tab）也走弹簧滑动胶囊——和聊天/陪伴 .seg 同一只 --spring；
    .set-tab.active 不再自己画下划线（胶囊统一画）。"""
    assert ".set-tabs { position: relative;" in CSS
    assert ".set-tabs::after" in CSS and "var(--stab-x" in CSS and "var(--stab-w" in CSS
    assert "transition: left var(--move) var(--spring)" in CSS
    assert ".set-tabs.has-pill::after" in CSS
    # active 不再画自己的下划线
    for block in re.findall(r"\.set-tab\.active \{[^}]*\}", CSS):
        assert "border-bottom-color" not in block
    # 胶囊：showSettingsTab 里量一次、窗口变化和字体加载好各再量一次
    assert "function placeSetTabPill()" in JS
    assert "  placeSetTabPill();\n" in JS             # showSettingsTab 里量
    assert 'addEventListener("resize", placeSetTabPill)' in JS and "then(placeSetTabPill)" in JS


def test_details_toggle_slides_siblings_with_spring():
    """12-09 果冻第二批：details 开合时同父级的兄弟不瞬移——点 summary 前先记位置，
    toggle 之后按差值补偿再弹回去（Magpie 的 RepositionThemeTransition 语法）。
    少一点动效 / 系统关动画时整个跳过；程序里自动开合（没点 summary）不参与。"""
    i = JS.index("FLIP_BEFORE")
    flip = JS[i:i + 1600]
    assert 'document.addEventListener("toggle"' in flip
    assert 'addEventListener("click", (e) => {' in flip and 'closest("details > summary")' in flip
    assert "prefers-reduced-motion" in flip                 # 系统关动画：不播
    assert 'classList.contains("calm")' in flip              # 少一点动效：也不播
    assert "cubic-bezier(.34, 1.56, .64, 1)" in flip         # 回弹曲线
    assert "flipSnapshot" in flip and "translateY(" in flip
    # 他点 summary 之前就没记下位置（程序自动开合）→ 不播动画
    assert "if (!before" in flip


def test_dead_night_theme_and_focus_ring_unified():
    """12-09 主人定：暮粉死代码删光（html 从不设 data-theme=b）；焦点环只有一种，跟着天色 --x-accent。"""
    assert "[data-theme=b]" not in CSS
    assert CSS.count("--focus-ring:") == 1                       # :root 唯一定义
    # 所有焦点环用同一只变量
    for line in CSS.splitlines():
        if ":focus-visible" in line and ("outline" in line or "box-shadow" in line):
            assert "var(--focus-ring" in line or "--focus-ring" in line or line.strip().startswith(".update-pill") or line.strip().startswith(".vl-hang") or "outline: none" in line, line


def test_set_group_uses_spring_pill():
    """12-09 主人定：设置第一排（.set-group 大类）也换弹簧胶囊（粉色渐变 + 白字），和聊天/陪伴 .seg 同一套。"""
    assert ".set-groups::after" in CSS and "var(--sgrp-x" in CSS and "var(--sgrp-w" in CSS
    assert "transition: left var(--move) var(--spring)" in CSS
    assert "placeSetGroupPill" in JS and 'addEventListener("resize", placeSetGroupPill)' in JS
    assert "placeSetGroupPill();" in JS                          # showSettingsTab 里量
    # 旧的四层“选中样式”盖章都不许再回来
    assert ".set-group.active { background: var(--grad-cta)" not in CSS
    assert "body[data-view=settings] .set-group.active" not in CSS


def test_main_page_buttons_centered_press_and_hover():
    """12-09 主人说“主页面的按钮效果别漏”：绝对定位居中的胶囊按下不能丢掉 translateX（否则横跳）；回到最新要有 hover。"""
    assert ".to-latest:active:not(:disabled) { transform: translateX(-50%) scale(.94); }" in CSS
    assert ".topbar > .update-pill:active:not(:disabled) { transform: translateX(-50%) scale(.94); }" in CSS
    assert ".to-latest:hover" in CSS and ".stop-btn:hover:not(:disabled)" in CSS
    # 按压回弹全站只一条 scale(.94)；旧的 .97 清单不许回来
    assert "scale(.97)" not in CSS
    # 失效契约：prefers-reduced-motion 与 html.calm 都压掉按压缩放
    i = CSS.index("@media (prefers-reduced-motion: reduce) {\n  *, *::before")
    assert "button:not(:disabled):active" in CSS[i:i + 400]
    assert "html.calm button:not(:disabled):active" in CSS


def test_empty_states_share_one_spark():
    """12-09 主人说空状态做：六个散写的空提示统一——24px 细线她的星 + 一句人话；文案不动（归主人）。"""
    assert ".empty-list::before" in CSS and "24px" in CSS
    # 任务页空态不再 !important 盖自己，和记忆的一样带星居中
    assert "#view-tasks .task-idle" not in CSS
    assert ".task-idle { background: var(--chip);" in CSS
    # 文案一个字没改
    assert "现在没有生效的记忆" in (Path("yuandai/webui/app.js").read_text(encoding="utf-8"))
    assert "当前没有进行中的任务。" in (Path("yuandai/webui/app.js").read_text(encoding="utf-8"))


def test_main_pages_audit_fixes():
    """12-09 主页面专项：星图卡里三个按钮原来零样式（浏览器默认灰按钮）；对话页空态 h1 基版补宋体。"""
    assert ".mem-sky .sky-card-nav button" in CSS and "border-radius: 999px" in CSS
    assert ".mem-sky .sky-card-nav .sky-fold" in CSS          # “收起”靠右
    assert ".empty h1 { font-family: var(--serif);" in CSS


def test_folding_arrows_are_one_svg_chevron():
    """12-09 主人定 D-3 A：全站折叠箭头只有一种（SVG chevron，mask+currentColor，旋转 90° 表示展开）；字符箭头清零。"""
    chev = "data:image/svg+xml"
    assert src_count_chevron(CSS) >= 8
    for glyph in ['"▾"', '"▸"', '"›"', '"⌄"', '"‹"']:
        assert glyph not in CSS


def src_count_chevron(css):
    return css.count("M9 6l6 6-6 6")


def test_mem_kind_active_is_color_change_not_inverted_pill():
    """12-09 主人定 D-1 B：记忆类别选中=120ms 色变（--fast），不位移、不是反转墨 pill。"""
    assert "--accent-soft); border-color: var(--accent); color: var(--accent); }" in CSS
    assert ".mem-kind.active { background: var(--ink)" not in CSS and ".mem-kind.active b { color: var(--bg)" not in CSS
    assert ".mem-kind.active { background: var(--ivory)" not in CSS   # 浅色玻璃里那条死代码也不许回来


# ---------------------------------------------------------------- 统一语法：时长三档 + !important 都得写清楚为什么（批 4，2026-12-09）

def test_no_raw_tier_durations_in_style_css():
    """批 4：时长只准用三档（--fast 120 / --ui 200 / --move 240）；不再出现 170ms/380ms/400ms/.25s/.28s 这种原始值。
    环境呼吸（--breath 3.6s 之类）和错峰 animation-delay 不占这三档；`--ui: 200ms` 等定义本身例外。"""
    for pat in (r"\b170ms\b", r"\b380ms\b", r"\b400ms\b", r"\b\.28s\b", r"\b\.25s\b", r"\bup-in \.6s\b"):
        hits = [ln for ln in CSS.splitlines() if re.search(pat, ln)]
        assert not hits, f"style.css 里还留着三档之外的原始时长：{pat} → {hits}"
    # 200/240/120ms 原始值只允许出现在 :root 令牌定义里（--ui: 200ms / --fast: 120ms / --move: 240ms）
    for m in re.finditer(r"\b(200|240|120)ms\b", CSS):
        full_line = CSS.splitlines()[CSS[:m.start()].count("\n")]
        if "animation-delay" in full_line:
            continue  # 错峰进场的延迟档位，不占时长三档
        assert ("--ui: 200ms" in full_line or "--fast: 120ms" in full_line or "--move: 240ms" in full_line or "选中=120ms" in full_line), \
            f"style.css 出现令牌之外的原始时长：…{full_line.strip()}"
    # 三档确实都有定义
    assert "--fast: 120ms" in CSS and "--ui: 200ms" in CSS and "--move: 240ms" in CSS


def test_every_important_in_style_css_is_explained():
    """批 4：保留下来的 !important 每一条都必须在附近有“为什么”注释（≤3 行内、或同行）。
    全局兜底条（[hidden]、reduced-motion、html.calm）本身就是规矩，豁免。"""
    lines = CSS.splitlines()
    exempt = ("[hidden]", "prefers-reduced-motion", "html.calm")
    for i, line in enumerate(lines):
        if "!important" not in line:
            continue
        if any(tag in line for tag in exempt):
            continue
        window = "\n".join(lines[max(0, i - 6):i + 1])
        assert "/*" in window, f"style.css 第 {i + 1} 行的 !important 没有说明为什么：{line.strip()}"


# ---------------- 记忆页：来回切视图/搜星星不再每次重算整片星海（2026-12-09 他反馈点开卡一会儿）

def test_sky_recomputes_only_when_active_set_or_query_changes():
    """renderSky 里每敲一个字、每次刷新、每次切视图都 MemSky.set 全量重排（bigrams+布局+突触 O(n²)）。
    现在用签名（集合 id 拼接 + 搜索词）比对，没变就不重算，只更新计数与卡片。"""
    assert "function skySignature(" in JS, "缺少星海重算签名函数"
    assert "if (sig !== skySig)" in JS and "skySig = sig" in JS, "MemSky.set 前没有签名守卫"
    guard = JS.index("if (sig !== skySig)")
    set_call = JS.index("MemSky.set(active, q)", guard)
    assert set_call > guard
    # 搜索框的星图 input 必须走防抖，不能直接同步 renderSky
    import re as _re
    m = _re.search(r"sky-search\"\)\.addEventListener\(\"input\",[^}]*\}\);", JS, _re.S)
    assert m, "找不到 sky-search 的 input 监听"
    assert "setTimeout(" in m.group(0) and "renderSky, " in m.group(0), "搜星星没有防抖"

def test_local_brain_off_is_never_shown_as_running():
    # 12-09 他：“我这都没开模型，上面卡片显示在运行”——以 /api/brain/now 的 status 为准
    assert '"off" || (brainNow.status || "") === "failed"' in JS
    assert 'ownOff' in JS and '本地模型（没开）' in JS
    assert 'if (own && !ownOn) $("#switch-speed").hidden = true;' in JS   # 没开着就收起上一句的速度字样
    # 面板顶部的本地卡在没开时不画上一句的 token/速度（别再冒充“在运行 239 tok/s”）
    i = JS.index('ownOff')
    render_run_card = JS[i:i + 4000]
    assert 'ownOff) {' in render_run_card and '没开' in render_run_card

def test_models_all_has_timeout_and_cache_fallback():
    # 12-09 他：“点击之后半天才刷出来，根本没法用”——15 秒超时 + 本地缓存兜底
    assert 'async function api(path, body, method, timeoutMs)' in JS
    assert 'Math.round(timeoutMs / 1000)' in JS
    assert 'yuandai-models-all' in JS                                   # localStorage 缓存键
    assert 'readLibCache()' in JS and 'writeLibCache(' in JS
    assert 'api("/api/models/all" + (refresh ? "?refresh=1" : ""), undefined, undefined, 15000)' in JS

def test_voice_list_not_clipped_mid_row():
    # 12-09 他：“声音页面排列有问题”——列表把第三个声音从中间裁掉了（每个条目约 130px，340px 不够，而且内外两条滚动条）
    block = next(b for b in CSS.split("}") if ".voice-pick .voice-list {" in b)
    assert "max-height: none" in block            # 不再锁固定高度把条目从中间裁掉
    assert "max-height: 340px" not in CSS         # 而且不要再回固定高度

def test_settings_action_rows_not_forced_right_globally():
    # 不同操作行的状态和按钮位置应按上下文设计，不统一推到右边。
    assert "#view-settings .test-row { justify-content: flex-end; }" not in CSS


def test_voice_samples_do_not_inherit_call_wave_layout():
    """声音列表的参考文字不能复用通话波形的固定高度和外边距。"""
    render = JS.split("function renderVoicePick()", 1)[1].split("function localTtsText", 1)[0]
    assert '"hint voice-sample-line"' in render
    assert '"hint voice-line"' not in render
    assert ".voice-name .voice-sample-line" in CSS
    assert 'aria-label", `试听 ${v.name}`' in render
