// 网页界面自检：由 run_ui_check.py 启动，按用户操作顺序检查“屏幕上实际看到的”东西。
// 每一步之后都检查通用问题：脚本报错、控制台错误、带 hidden 却仍显示的元素、横向溢出、空白的列表项。
import fs from "node:fs";
import path from "node:path";
import puppeteer from "puppeteer-core";

const { BASE, MODEL_BASE, APP_DIR, PY, DEMO_MCP, SHOTS, VOICE_WAV } = process.env;
// 假麦克风：浏览器把 VOICE_WAV（一段真人录音）当成麦克风的声音循环播放，并自动允许使用麦克风
const MEDIA_ARGS = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
  "--autoplay-policy=no-user-gesture-required",
  ...(VOICE_WAV ? [`--use-file-for-fake-audio-capture=${VOICE_WAV}`] : [])];
fs.mkdirSync(SHOTS, { recursive: true });

async function launchBrowser() {
  if (process.env.CHROME_PATH) {
    return puppeteer.launch({ executablePath: process.env.CHROME_PATH, headless: true, args: MEDIA_ARGS });
  }
  const chromium = (await import("@sparticuz/chromium")).default;
  return puppeteer.launch({ args: [...chromium.args, ...MEDIA_ARGS], executablePath: await chromium.executablePath(), headless: true });
}

const results = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page, errors = [], shotNo = 0, viewportName = "";

function record(name, ok, detail = "") {
  results.push({ name: `[${viewportName}] ${name}`, ok, detail });
  console.log(`${ok ? "✓" : "✗"} [${viewportName}] ${name}${detail ? " — " + detail : ""}`);
}
async function step(name, fn) {
  try { await fn(); await invariants(name); }
  catch (e) { record(name, false, [String(e.message || e).split("\n")[0], ...errors.splice(0)].join("；")); await shot("FAIL-" + name); }
}
async function shot(name) {
  shotNo += 1;
  // 页面在固定窗口内滚动。Edge 的 fullPage 会重排并把隐藏的历史层画进截图。
  await page.screenshot({ path: path.join(SHOTS, `${String(shotNo).padStart(2, "0")}-${viewportName}-${name}.png`) });
}
const visible = (sel) => page.$eval(sel, (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== "hidden"; }).catch(() => false);
const text = (sel) => page.$eval(sel, (e) => e.textContent.trim()).catch(() => "");
// 记忆页一次只看一类（关于你 / 她学到的 / 她自己 / 聊过的事）：切到那一类；某条的全部文字（含点开才看到的依据、来历）
const memTab = (id) => page.$eval(`#mem-kinds .mem-kind[data-tab="${id}"]`, (b) => { b.click(); return true; }).catch(() => false);
const memCard = (part) => page.$$eval("#memory-list .memory", (xs, p) => (xs.map((e) => e.textContent).find((t) => t.includes(p)) || ""), part);
function expect(cond, msg) { if (!cond) throw new Error(msg); }
async function waitFor(fn, ms = 10000, msg = "等待超时") {
  const end = Date.now() + ms;
  while (Date.now() < end) { if (await fn()) return; await sleep(150); }
  throw new Error(msg);
}

// 每一步之后的通用检查
async function invariants(name) {
  // 在同一帧选取和测量，避免 CDP 传回节点期间异步加载已解除 hidden。
  const leaks = await page.evaluate(() => [...document.querySelectorAll('[hidden]')].filter(e => e.getBoundingClientRect().height > 0).map(e => e.id || e.className));
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  const blanks = await page.$$eval(".model-item, .memory .m-content", (xs) => xs.filter((e) => e.getBoundingClientRect().height > 0 && !e.textContent.trim()).length);
  const errs = errors.splice(0);
  const problems = [];
  if (leaks.length) problems.push("应隐藏却显示：" + leaks.join(","));
  if (overflow > 1) problems.push(`页面横向溢出 ${overflow}px`);
  if (blanks) problems.push(`${blanks} 个空白列表项`);
  if (errs.length) problems.push("脚本/控制台错误：" + errs.join(" | "));
  record(name, problems.length === 0, problems.join("；"));
  await shot(name);
}

// 以前的“Skills / MCP”页现在在 设置 → 能力；能力评估在 设置 → 高级（自我改进不再是一个页面，她自己做）
const MOVED = { ext: ["settings", "skills"], evals: ["settings", "evals"] };   // 能力 → “加本事”是推荐，“Skills / MCP”是已装的
async function nav(view, tab) {
  if (MOVED[view]) [view, tab] = MOVED[view];
  const target = `.nav[data-view="${view}"]`;
  if (await page.$eval(target, b => b.getAttribute('aria-pressed') !== 'true')) await page.click(target);
  await page.waitForSelector(`${target}[aria-pressed=true]`, {timeout:5000});
  if (view === 'memory' && await visible('#sky-close')) await page.click('#sky-close');
  await page.waitForFunction(() => !document.querySelector('.views').getAnimations().length, {timeout:3000});
  if (tab) {   // 设置页两层分栏：先点大类，再点这一类里的那一页（只有一页时第二排不显示）
    const group = await page.$eval(`.set-tab[data-tab="${tab}"]`, (e) => e.dataset.group);
    await page.click(`.set-group[data-group="${group}"]`);
    if (await visible(`.set-tab[data-tab="${tab}"]`)) await page.click(`.set-tab[data-tab="${tab}"]`);
    expect(await visible(`.set-pane[data-pane="${tab}"]`), `设置页 ${tab} 没显示`);
  }
  // 记忆页 12-04 起先看星图，列表（含“记住”那一栏）收在“列表”里：测试要先展开
  if (view === 'memory' && !await page.$eval('#mem-listview', d => d.open)) await page.click('#mem-listview summary');
  await sleep(300);
}

async function run(viewport, label, full) {
  viewportName = label;
  page = await browser.newPage();
  await page.setViewport(viewport);
  page.on("pageerror", (e) => errors.push(String(e)));
  // 浏览器对 4xx/断线的网络日志不算错误（有些是故意测试的）；服务器 5xx 才算
  page.on("console", (m) => { if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) errors.push(m.text()); });
  page.on("response", (r) => { if (r.status() >= 500) errors.push(`服务器错误 ${r.status()} ${r.url()}`); });
  page.on("dialog", (d) => d.accept(d.type() === "prompt" ?
    (d.message().startsWith("更正这条记忆") ? "我对腰果过敏" : "自检：不再适用") : undefined));

  await step("打开首页", async () => {
    await page.goto(BASE, { waitUntil: "networkidle0" });
    expect(await page.evaluate(() => window.yuandaiRoomReady), '首张房间图未能绘制');
    await sleep(500);
    expect(!(await visible("#stale-banner")), "不应显示“版本过期”提示");
    expect(!(await visible("#update-banner")), "不应显示“有新版本”");
    for (const v of ["chat", "tasks", "memory", "settings"]) {
      expect(await visible(`.nav[data-view="${v}"]`), `左侧导航缺少 ${v}`);
      const t = await text(`.nav[data-view="${v}"]`);
      expect(t.length > 0, `导航按钮 ${v} 没有文字`);
    }
  });

  if (full) {
    await step("首次打开进入设置页并显示欢迎提示", async () => {
      expect(await visible("#view-settings"), "没有进入设置页");
      expect(await visible("#welcome"), "没有欢迎提示");
    });

    await step("设置：自定义接口 → 获取模型列表", async () => {
      await page.evaluate(() => [...document.querySelectorAll(".provider")].find((b) => b.textContent.includes("自定义接口")).click());
      await page.$eval("#f-base-url", (e, v) => { e.value = v; }, MODEL_BASE);
      await page.click("#fetch-models");
      await waitFor(async () => (await page.$$("#settings-model-list .model-item")).length > 0, 10000, "模型列表没有出现");
      const names = await page.$$eval("#settings-model-list .model-item .mi-main", (xs) => xs.map((e) => e.textContent.trim()));
      expect(names.includes("deepseek-chat") && names.includes("gpt-4o"), "模型名字不对：" + names.slice(0, 5).join(","));
      expect(await visible("#settings-model-list .model-item"), "模型项不可见");
    });

    await step("设置：搜索并点选模型、测试连接", async () => {
      await page.type("#settings-model-search", "gpt-4o-mini");
      await sleep(200);
      await page.click("#settings-model-list .model-item");
      expect((await page.$eval("#f-model", (e) => e.value)) === "gpt-4o-mini", "点选后模型名没有填进去");
      await page.click("#test-btn");
      await waitFor(async () => (await text("#test-result")).startsWith("✓"), 10000, "测试连接没有成功：" + (await text("#test-result")));
    });

    await step("设置：保存后欢迎提示消失，模型概览可测试连接", async () => {
      await page.click("#save-btn");
      await waitFor(async () => (await text("#switch-label")).includes("gpt-4o-mini"), 8000, "对话工具栏没有显示新模型");
      await nav("settings", "model");
      expect(!(await visible("#welcome")), "保存后仍显示欢迎提示");
      expect(await visible('#model-summary') && (await text('#select-model')).includes('gpt-4o-mini'), '模型概览没有显示保存后的模型');
      await page.click('#probe-service');
      await waitFor(async () => (await text('#probe-result')).includes('连接成功'), 8000, '概览连接测试失败');
    });

    await step("对话：发消息并收到回答", async () => {
      await nav("chat");
      await page.type("#input", "你好远黛");
      await page.click("#send");
      // 回答文字可能先于流结束显示；下一条应该是独立任务，不能变成上一轮的补充。
      await waitFor(async () => (await text(".msg.assistant .answer")).includes("收到：你好远黛") && !(await visible('#stop')), 10000, "没有收到完整回答");
      expect(!(await visible("#empty")), "发消息后空白提示仍显示");
    });

    await step("对话：调用工具读文件", async () => {
      await page.type("#input", "帮我读文件 hello.txt");
      await page.click("#send");
      await waitFor(async () => (await page.$$eval(".msg.assistant .answer", (xs) => xs.map((e) => e.textContent))).some((t) => t.includes("远黛你好"))
        && !(await visible("#stop")), 10000, "工具结果没有出现在回答里");
      expect(await visible(".tool .t-state.ok"), "工具卡片没有显示成功");
      await waitFor(async () => (await page.$$eval(".msg.assistant .verdict.ok", (xs) => xs.length)) === 1, 5000, "回答下面没有“已检查：通过”");
      expect(await visible(".msg.assistant .verdict.ok"), "检查结果不可见");
    });

    await step("对话：思考过程默认收起，可手动展开，回答里没有思考", async () => {
      await page.type("#input", "想一想再告诉我");
      await page.click("#send");
      await waitFor(async () => (await text(".msg.assistant:last-child .reasoning .r-body")).includes("第2步"), 8000, "思考过程没有边想边显示");
      expect(!(await page.$eval(".msg.assistant:last-child .reasoning", (d) => d.open)), "思考中的框应该默认收起");
      await page.click(".msg.assistant:last-child .reasoning summary");
      expect(await page.$eval(".msg.assistant:last-child .reasoning", (d) => d.open), "点击后思考框没有展开");
      await waitFor(async () => (await text(".msg.assistant:last-child .answer")).includes("答案是 42"), 10000, "没有收到回答");
      await waitFor(() => page.$eval("#stop", b => b.hidden), 5000, "回答未结束");
      const body = await page.$$eval(".msg.assistant:last-child .reasoning .r-body", nodes => nodes.map(n => n.textContent).join(""));
      expect(body.includes("第6步") && body.includes("再核对一遍"), "思考过程不完整：" + body);
      expect(!(await text(".msg.assistant:last-child .answer")).includes("第1步"), "回答里混进了思考过程");
      expect(await page.$eval(".msg.assistant:last-child .reasoning", (d) => d.open), "回答完成后不应覆盖手动展开的选择");
      expect((await text(".msg.assistant:last-child .reasoning summary")).includes("思考过程"), "思考结束后的标题不对");
      await page.click(".msg.assistant:last-child .reasoning summary");
      expect(!(await page.$eval(".msg.assistant:last-child .reasoning", (d) => d.open)), "再次点击后思考框没有收起");
    });

    await step("对话：长回答里的表格显示成表格；房间字幕只放第一段", async () => {
      await page.type("#input", "帮我做个长回答：周末去釜山");
      await page.click("#send");
      await waitFor(async () => (await page.$$(".msg.assistant:last-child .answer table")).length === 1, 10000, "表格没有显示成表格");
      const th = await page.$$eval(".msg.assistant:last-child .answer th", (xs) => xs.map((e) => e.textContent));
      expect(th.join("|") === "项目|大概花费|备注", "表头不对：" + th.join("|"));
      expect(!(await text(".msg.assistant:last-child .answer")).includes("|---"), "回答里还有表格的原始符号");
      const sub = await text("#stage-sub-text");
      expect(sub.startsWith("好的，我把周末去釜山的安排整理好了") && !sub.includes("|") && !sub.includes("行程"), "字幕不是第一段：" + sub);
      expect(await page.$eval("#stage-sub", (e) => e.classList.contains("more")), "长回答的字幕没有标成“还有更多”（点字打开对话）");
    });

    await step("对话：出错的那一轮刷新后还在，可以接着做", async () => {
      const stats = () => page.$$eval('#messages .assistant .rs-line', lines => lines.map(line => line.innerText));
      const before = await stats();
      expect(before.length >= 2 && before[0].includes('50 token'), '普通回复没有显示接口返回的用量');
      await page.type("#input", "模拟出错一次看看");
      await page.click("#send");
      await waitFor(() => visible(".msg.assistant:last-child .answer.err"), 10000, "出错时没有显示原因");
      await page.reload({ waitUntil: "networkidle0" });
      await sleep(600);
      await nav("chat");
      const users = await page.$$eval(".msg.user .bubble", (xs) => xs.map((e) => e.textContent));
      expect(users.includes("模拟出错一次看看"), "刷新后你说的那句话不见了");
      expect((await text(".msg.assistant:last-child .answer.err")).includes("Key"), "刷新后出错原因不见了");
      expect(await visible(".msg.assistant:last-child .resume-btn"), "刷新后没有“继续这个任务”");
      expect(JSON.stringify(await stats()) === JSON.stringify(before), '刷新后回复统计发生变化或错误回复继承了旧数据');
    });

    await step("对话页：切换模型", async () => {
      await page.click("#switch-btn");
      await waitFor(async () => (await page.$$("#switch-body .model-item")).length > 3, 8000, "切换面板里没有模型");
      await page.evaluate(() => [...document.querySelectorAll("#switch-body .model-item")].find((b) => b.textContent.includes("deepseek-chat")).click());
      await waitFor(async () => (await text("#switch-label")).includes("deepseek-chat"), 8000, "切换后标签没变");
      await page.click("#switch-btn");
      await waitFor(async () => (await text("#switch-body")).includes("最近使用"), 5000, "没有“最近使用”");
      await page.keyboard.press("Escape");
      expect(!(await visible("#switch-panel")), "按 Esc 后面板没关");
    });

    await step("对话页：收藏、体检（换模型的面板）", async () => {
      await page.click("#switch-btn");
      await waitFor(async () => (await page.$$("#switch-body .mi-star")).length > 3, 8000, "模型前面没有收藏的星");
      await page.evaluate(() => [...document.querySelectorAll("#switch-body .model-item")].find((b) => b.textContent.includes("gpt-4o")).querySelector(".mi-star").click());
      expect(await visible("#switch-panel"), "点了收藏面板就关了");
      await page.evaluate(() => document.querySelector("#switch-chips [data-chip=fav]").click());
      expect(await visible("#switch-panel"), "点了筛选面板就关了");
      await waitFor(async () => (await text("#switch-body")).includes("收藏"), 5000, "“常用”里没有收藏的模型");
      await page.click("#switch-check");
      await waitFor(async () => (await page.$$("#switch-body .mi-state.ok")).length > 0, 30000,
        "体检完没有标出能用的：" + (await text("#switch-check-state")));
      await page.keyboard.press("Escape");
    });

    await step("对话页：免费模型备用（用完了自动换）", async () => {
      // 只连假模型（本机的不算免费备用）。挑选和接上另见 tests/test_free_pool.py。
      await page.click("#switch-btn");
      await page.click('#switch-rules summary');
      await waitFor(() => visible("#switch-pool"), 8000, "换模型的面板里没有“用完了自动换免费模型”");
      expect(await page.$eval("#pool-on", (e) => e.checked), "免费备用默认应该开着");
      const refreshed = page.waitForResponse(r => new URL(r.url()).pathname === '/api/free_pool' &&
        r.request().method() === 'POST' && JSON.parse(r.request().postData()).refresh === true, {timeout:5000});
      const [response] = await Promise.all([refreshed, page.locator('#pool-show').setTimeout(5000).click()]);
      expect(response.ok(), `查找备用模型失败：${response.status()}`);
      await waitFor(async () => (await text("#pool-show")).includes("未找到"), 30000, "隔离环境未显示找不到备用模型");
      await waitFor(() => page.$eval("#pool-on", e => !e.disabled), 5000, "免费备用开关还没读取完");
      await page.locator("#pool-on").setTimeout(5000).click();
      await waitFor(async () => (await page.evaluate(() => fetch("/api/free_pool").then((r) => r.json()))).enabled === false, 5000, "关掉没生效");
      await waitFor(() => page.$eval("#pool-on", e => !e.disabled), 5000, "免费备用开关还没读取完");
      await page.locator("#pool-on").setTimeout(5000).click();
      await waitFor(async () => (await page.evaluate(() => fetch("/api/free_pool").then((r) => r.json()))).enabled === true, 5000, "打开没生效");
      await shot("free-pool");
      await page.keyboard.press("Escape");
    });

    await step("记忆：添加、否定、撤回", async () => {
      await nav("memory");
      await page.type("#memory-content", "我喜欢简洁的回答");
      await page.click('#memory-form button[type="submit"]');
      await waitFor(async () => (await text("#memory-list")).includes("我喜欢简洁的回答"), 5000, "记忆没有出现");
      expect((await text('#memory-list .mem-group[data-kind="about"]')).includes("我喜欢简洁的回答"), "手动加的没有放进“关于你”");
      expect((await text('#mem-kinds .mem-kind.active')).includes("关于你"), "类别不对：" + (await text("#mem-kinds")));
      expect(!(await visible("#memory-list .memory .m-acts button")), "“否定”应该点开那一条才出现");
      await page.click("#memory-list .memory .m-content");
      await page.click("#memory-list .memory .m-acts button");
      await waitFor(async () => !(await text("#memory-list")).includes("我喜欢简洁的回答"), 5000, "否定后仍在有效列表");
      expect(await visible("#mem-history"), "否定后没有出现“已更正与已否定”");
      await page.click("#mem-history summary");
      await waitFor(async () => (await page.$$("#memory-old .memory.denied")).length === 1, 5000, "看不到已否定的记忆");
      await page.click("#memory-old .memory.denied .m-content");
      await page.click("#memory-old .memory.denied .m-acts button");
      await waitFor(async () => ((await page.$$("#memory-old .memory")).length === 0 || !(await visible("#mem-history")))
        && (await page.$$("#memory-list .memory")).length === 1, 5000, "撤回没有生效");
      // 搜索：找不到时有提示，清空后恢复
      await page.type("#mem-search", "没有这回事");
      await waitFor(async () => (await text("#memory-list")).includes("没有找到"), 3000, "搜索没有生效");
      await page.$eval("#mem-search", (e) => { e.value = ""; e.dispatchEvent(new Event("input")); });
      await waitFor(async () => (await text("#memory-list")).includes("我喜欢简洁的回答"), 3000, "清空搜索后没有恢复");
    });

    await step("记忆：聊天里说“记住”，核对原话与依据", async () => {
      await nav("chat");
      await page.type("#input", "记住：我对花生过敏");
      await page.keyboard.press("Enter");
      await waitFor(async () => (await text("#messages")).includes("已记住"), 15000, "没有看到“已记住”");
      expect((await text("#messages")).includes("记住"), "工具步骤没有显示“记住”");
      await nav("memory");
      await waitFor(async () => (await text("#memory-list")).includes("用户对花生过敏"), 5000, "记忆页没有这条");
      const card = await memCard("花生");
      expect(card.includes("对话记录") && card.includes("依据") && card.includes("我对花生过敏"), "记忆没有显示来源/依据：" + card);
      expect((await text('#memory-list .mem-group[data-kind="about"]')).includes("花生"), "没有放进“关于你”这一类");
    });

    await step("记忆：自动整理聊天（现在整理）", async () => {
      await nav("chat");
      await page.type("#input", "我家的狗叫旺财");
      await page.keyboard.press("Enter");
      await waitFor(async () => (await text("#messages")).includes("收到：我家的狗叫旺财"), 15000, "没有回答");
      await nav("memory");
      await page.$eval("#mem-tools", (e) => { e.open = true; });
      expect(await visible("#memory-auto"), "看不到“从聊天里自动记住”开关");
      expect(await page.$eval("#memory-auto", (e) => e.checked), "自动记住默认应该是开着的");
      await page.click("#memory-organize");
      await waitFor(async () => (await text("#memory-list")).includes("用户家的狗叫旺财"), 15000, "整理后没有记下旺财");
      const card = await memCard("旺财");
      expect(card.includes("自动整理") && card.includes("你说的"), "自动整理的记忆标注不对：" + card);
      // 她自己说过的（selfhood.py）：单独一类“她自己”，标“她自己说的”，不算“远黛猜的”
      await waitFor(async () => (await memTab("self")) && (await text('#memory-list .mem-group[data-kind="self"]')).includes("远黛说她也很喜欢狗"), 5000, "没有放进“她自己”这一类");
      const mine = await memCard("也很喜欢狗");
      expect(mine.includes("远黛自述") && !mine.includes("推测"), "自述标注不对：" + mine);
      const status = await text("#memory-auto-status");
      expect(!status.includes("失败"), "整理状态显示出错：" + status);
    });

    await step("记忆：从你的纠正里学到做事方法（自动生效、可否定）", async () => {
      await nav("chat");
      await page.type("#input", "不是这样的，我说的晚点是晚上九点以后");
      await page.keyboard.press("Enter");
      await waitFor(async () => (await text("#messages")).includes("收到：不是这样的"), 15000, "没有回答");
      await nav("memory");
      await page.click("#memory-organize");
      await waitFor(async () => (await memTab("lesson")) && (await text("#memory-list")).includes("晚上九点以后"), 15000, "整理后没有学到");
      const card = await memCard("九点以后");
      expect(card.includes("来自你的纠正") && card.includes("纠正原文"), "学到的做事方法标注不对：" + card);
      expect((await text('#memory-list .mem-group[data-kind="lesson"]')).includes("九点以后"), "没有放进“学到的”这一类");
      expect(!card.includes("推测"), "纠正记录不该标推测：" + card);
    });

    await step("记忆：同一件事的几条合成一条，可以拆开", async () => {
      await nav("memory");
      await page.type("#memory-content", "旺财是一只柴犬");
      await page.click('#memory-form button[type="submit"]');
      await waitFor(async () => (await text("#memory-list")).includes("旺财是一只柴犬"), 5000, "没有记下柴犬");
      await page.$eval("#mem-tools", (e) => { e.open = true; });
      await page.click("#memory-merge");
      await waitFor(async () => (await text("#memory-list")).includes("用户家的狗叫旺财，是一只柴犬"), 15000, "没有合并");
      const card = await memCard("是一只柴犬");
      expect(card.includes("合并了 2 条") && card.includes("拆开"), "合并后的那条标注不对：" + card);
      const contents = await page.$$eval("#memory-list .m-content", (xs) => xs.map((e) => e.textContent));
      expect(!contents.includes("旺财是一只柴犬") && !contents.includes("用户家的狗叫旺财"), "合并前的还在有效列表里：" + contents.join(" | "));
      await page.evaluate(() => [...document.querySelectorAll("#memory-list .memory")].find((e) => e.innerText.includes("是一只柴犬"))
        .querySelectorAll(".m-acts button")[1].click());
      await waitFor(async () => { const c = await page.$$eval("#memory-list .m-content", (xs) => xs.map((e) => e.textContent));
        return c.includes("旺财是一只柴犬") && c.includes("用户家的狗叫旺财") && !c.includes("用户家的狗叫旺财，是一只柴犬"); }, 5000, "拆开没有恢复原来的几条");
    });

    await step("记忆：按意思找（向量服务设置和测试）", async () => {
      await nav("memory");
      await page.$eval("#meaning-card", (e) => { e.open = true; });
      await waitFor(async () => (await page.$$("#mn-provider option")).length >= 4, 8000, "向量服务列表没有加载");
      const first = await text("#mn-result");
      expect(first.includes("只按关键词") && first.includes("Key"), "没设置时的提示不对：" + first);
      expect(await visible("#mn-key-field") && !(await visible("#mn-custom")), "默认（硅基流动）应该显示 Key、不显示接口地址");
      await page.select("#mn-provider", "off");
      expect(!(await visible("#mn-key-field")), "选“不用”还显示 Key 输入框");
      await page.select("#mn-provider", "custom");
      expect(await visible("#mn-url") && await visible("#mn-model"), "选“其他”后没有出现接口地址和模型名");
      await page.type("#mn-url", MODEL_BASE);
      await page.type("#mn-model", "fake-embed");
      await page.click("#mn-test");
      await waitFor(async () => /^可用（\d+ 毫秒）/.test(await text("#mn-result")), 10000, "测试没成功：" + (await text("#mn-result")));
      expect((await page.$eval("#mn-result", (e) => e.className)).includes("ok"), "测试结果应该是绿色：" + (await text("#mn-result")));
      await page.$eval("#meaning-card", (e) => e.scrollIntoView());
      await page.screenshot({ path: path.join(SHOTS, `${viewportName}-按意思找.png`) });
      await nav("chat"); await nav("memory");
      await waitFor(async () => (await text("#mn-result")).includes("已开启"), 5000, "重新打开后状态不对：" + (await text("#mn-result")));
      expect((await page.$eval("#mn-provider", (e) => e.value)) === "custom" && (await page.$eval("#mn-url", (e) => e.value)) === MODEL_BASE,
        "重新打开后设置没保留");
    });

    await step("设置页有“扩展”和“已安装”", async () => {     // 界面文字第一批（12-04）把“加本事 / 她已有的”改成了这两个
      expect((await text('.set-tab[data-tab="skills"]')).includes("已安装") && (await text('.set-tab[data-tab="ext"]')).includes("扩展"),
        "设置里没有“扩展”“已安装”");
      await nav("settings", "ext");
      await waitFor(async () => (await page.$$("#catalog-list .cat-item")).length >= 6, 5000, "“给她加本事”没有列出推荐");
      const cat = await text("#catalog-list");
      expect(cat.includes("Word 文档") && cat.includes("自己用浏览器") && cat.includes("示例："), "推荐列表内容不对：" + cat.slice(0, 200));
      expect(cat.includes("允许执行系统命令"), "没打开执行命令时应该提示 Skill 用不了");
    });

    await step("给她加本事：GitHub 账号（粘贴 Token、先核对）", async () => {
      const gh = '#catalog-list .cat-item[data-id="github"]';
      await page.type("#catalog-search", "GitHub");
      await page.click(`${gh} .cat-top`);
      expect(await visible(gh), "推荐里没有 GitHub");
      const href = await page.$eval(`${gh} .cat-secret a`, (a) => a.href);
      expect(href.startsWith("https://github.com/settings/tokens/new") && href.includes("scopes=repo"), "去拿 Token 的链接不对：" + href);
      expect(await page.$eval(`${gh} .cat-secret input`, (i) => i.type) === "password", "Token 框应该是密码框");
      await page.click(`${gh} .cat-foot button`);                  // 没贴 Token：不发请求，提示先粘贴
      await waitFor(async () => (await text("#toast")).includes("先粘贴"), 3000, "没贴 Token 时没有提示");
      await page.type(`${gh} .cat-secret input`, "abc");
      await page.click(`${gh} .cat-foot button`);
      await waitFor(async () => (await text("#catalog-result.err")).includes("不像"), 5000, "没有说明 Token 格式错误");
      expect(await text(`${gh} .cat-foot button:enabled`) === "添加", "格式错误后不能直接修改重试");
    });

    await step("扩展：技能列表、停用和启用", async () => {
      await nav("ext");
      await waitFor(async () => (await text("#skill-list")).includes("skill-writing"), 5000, "没有显示自带技能");
      await page.click("#skill-list .memory button");
      await waitFor(async () => (await text("#skill-list")).includes("已停用"), 5000, "停用没有生效");
      await page.click("#skill-list .memory button");
      await waitFor(async () => !(await text("#skill-list")).includes("已停用"), 5000, "启用没有生效");   // 开着的不再挂“已启用”
    });

    await step("扩展：Skill 详情、一键评估（用和不用对比）、删除和恢复", async () => {
      const card = (name) => `[...document.querySelectorAll("#skill-list .skill-wrap")].find((w) => w.querySelector(".m-content").textContent === "${name}")`;
      expect(await page.evaluate(`!${card("skill-writing")}.querySelector("button.danger")`), "项目自带的 Skill 不应该能删除");
      await page.evaluate(`${card("ui-demo")}.querySelector(".skill-more").click()`);
      await waitFor(async () => (await text("#skill-list .skill-detail")).includes("一键评估"), 5000, "详情里没有一键评估");
      const detail = await text("#skill-list .skill-detail");
      expect(detail.includes("验收标准") && detail.includes("先打招呼") && detail.includes("指纹"), "详情没显示验收标准 / 指纹：" + detail.slice(0, 200));
      await page.click("#skill-list .skill-eval-run");
      await waitFor(async () => (await text("#skill-list .skill-eval-result")).includes("更好"), 30000,
        "评估没有完成或结论不对：" + (await text("#skill-list .skill-detail")).slice(-300));
      const res = await text("#skill-list .skill-eval-result");
      expect(res.includes("1/1") && res.includes("0/1") && res.includes("50") && res.includes("1/1 次"), "对比表不对：" + res.slice(0, 300));
      // 删除（自动确认）→ 从历史恢复
      await page.evaluate(`${card("ui-demo")}.querySelector("button.danger").click()`);
      await waitFor(async () => (await text("#skill-list .skill-removed-history")).includes("ui-demo") &&
        !(await page.evaluate(`!!${card("ui-demo")}`)), 5000, "删除没有生效");
      await page.click("#skill-list .skill-removed-history summary");
      await page.click('#skill-list .skill-removed button[aria-label="恢复 ui-demo"]');
      await waitFor(async () => page.evaluate(`!!${card("ui-demo")}`), 5000, "恢复没有生效");
      expect(!(await text("#skill-list .skill-removed-history")).includes("ui-demo"), "恢复后还显示“已删除”");
    });

    await step("扩展：错误的 MCP 配置给出中文提示且不保存", async () => {
      await page.$eval("#mcp-config", (e) => { e.value = '{"mcpServers": {"a": {"command": "x"},}}';
        e.dispatchEvent(new Event("input")); e.dispatchEvent(new Event("change")); });      // 点到框外面 = 自动保存
      await waitFor(async () => (await text("#mcp-path")).includes("JSON 格式错误，未保存"), 5000, "没有错误提示");
    });

    await step("扩展：粘贴 MCP 配置 → 已连接并列出工具", async () => {
      const cfg = JSON.stringify({ mcpServers: { demo: { command: PY, args: [DEMO_MCP] }, broken: { command: "no-such-program-yuandai" } } }, null, 2);
      await page.$eval("#mcp-config", (e, v) => { e.value = v; e.dispatchEvent(new Event("input")); e.dispatchEvent(new Event("change")); }, cfg);
      await waitFor(async () => (await text("#mcp-list")).includes("已连接"), 30000, "MCP 服务没有连上：" + (await text("#mcp-list")));
      const t = await text("#mcp-list");
      expect(/已连接 · \d+ 个功能/.test(t) && t.includes("连接失败") && t.includes("找不到要启动的程序"), "MCP 列表内容不对：" + t.slice(0, 200));
      await page.click("#mcp-list .mcp-tools summary");
      expect((await text("#mcp-list .mcp-tool-list")).includes("add"), "展开后没有功能列表");
      await page.reload({ waitUntil: "networkidle0" });
      await nav("ext");
      await waitFor(async () => (await page.$eval("#mcp-config", (e) => e.value)).includes("demo"), 5000, "刷新后配置丢了");
    });

    await step("对话：使用 MCP 工具", async () => {
      await nav("chat");
      await page.type("#input", "做个加法");
      await page.click("#send");
      await waitFor(async () => (await page.$$eval(".msg.assistant .answer", (xs) => xs.map((e) => e.textContent))).some((t) => t.includes("结果是 5")), 15000, "MCP 工具结果没有出现");
    });

    await step("对话：她自己接平台——弹卡片、贴 Token、同意、设置里能拿掉", async () => {
      await page.type("#input", "帮我接上示例平台");
      await page.click("#send");
      await waitFor(async () => visible("#platform-asks .platform-ask"), 15000, "她提了接入申请，但对话框下面没有卡片");
      const card = await text("#platform-asks");
      expect(card.includes("申请接入 示例平台") && card.includes(new URL(process.env.OAUTH_MCP_URL).hostname) && card.includes("生成 Token"),
        "卡片内容不对：" + card.slice(0, 200));
      expect(await page.$eval("#platform-asks input", (i) => i.type) === "password", "Token 框应该是密码框");
      await page.click("#platform-asks .pa-foot .primary");
      await waitFor(async () => (await text("#toast")).includes("先粘贴"), 3000, "没贴 Token 时没有提示");
      await page.type("#platform-asks input", "tok_example_e2e_123");
      await page.click("#platform-asks .pa-foot .primary");
      await waitFor(async () => (await text("#platform-asks")).includes("继续任务"), 40000,
        "同意后没有结果：" + (await text("#platform-asks")).slice(0, 200));
      await page.click("#platform-asks .platform-ask.done .ghost");
      await waitFor(async () => !(await visible("#platform-asks")), 3000, "点“知道了”卡片没收起");
      await nav("settings", "skills");
      await waitFor(async () => (await text("#platform-owned")).includes("示例平台"), 5000, "设置里没有她接入的平台");
      await page.click('#platform-owned [data-platform-name="example"] button');
      await waitFor(async () => (await text("#platform-owned")).includes("还没有"), 15000, "拿掉没有生效");
      await nav("chat");
    });

    await step("对话：她自己接要网页登录的平台——同意 → 去登录 → 跳回远黛 → 连上", async () => {
      await page.type("#input", "帮我接上要登录的平台");
      const hit = await page.$eval('#send', b => {
        const r = b.getBoundingClientRect(), target = document.elementFromPoint(r.x+r.width/2, r.y+r.height/2);
        return b.contains(target) ? 'send' : target?.id || target?.tagName;
      });
      expect(hit === 'send', `发送按钮被 ${hit} 遮挡`);
      await page.click("#send");
      await waitFor(() => page.$eval('#input', e => !e.value), 2000, '点击后消息仍在草稿中');
      await waitFor(async () => (await text("#platform-asks")).includes("申请接入 登录示例"), 15000, "没有弹出接入卡片");
      expect((await text("#platform-asks")).includes("无需粘贴 Token"), "网页登录的卡片应该说不用贴 Token");
      await page.click("#platform-asks .pa-foot .primary");
      await waitFor(async () => !!(await page.$("#platform-asks .login-link")), 30000,
        "同意后没有“去登录”：" + (await text("#platform-asks")).slice(0, 200));
      const href = await page.$eval("#platform-asks .login-link", (a) => a.href);
      const login = await browser.newPage();                       // 他在浏览器里打开授权页、点“允许”，平台跳回远黛
      await login.goto(href, { waitUntil: "domcontentloaded" });
      expect((await login.evaluate(() => document.body.innerText)).includes("登录好了"), "跳回远黛后没有显示“登录好了”");
      await login.close();
      await waitFor(async () => (await text("#platform-asks")).includes("已登录并连接"), 20000,
        "登录后卡片没变成连上：" + (await text("#platform-asks")).slice(0, 200));
      expect((await text("#platform-asks")).includes("继续任务"), "连上后应该能继续任务");
      await page.click("#platform-asks .platform-ask.done .ghost");
      await nav("settings", "skills");
      await waitFor(async () => (await text("#mcp-list")).includes("loginapp") && (await text("#mcp-list")).includes("退出登录"), 8000,
        "MCP 列表里没有网页登录的服务或“退出登录”");
      await waitFor(async () => (await text("#platform-owned")).includes("登录示例"), 5000, "设置里没有她接入的平台");
      await page.click('#platform-owned [data-platform-name="loginapp"] button');
      await waitFor(async () => !(await text("#platform-owned")).includes("登录示例"), 15000, "拿掉没有生效");
      await nav("chat");
    });

    await step("对话：MCP 工具返回的截图直接显示在工具记录里", async () => {
      await nav("chat");
      await page.type("#input", "帮我截个图");
      await page.click("#send");
      await waitFor(async () => (await page.$$(".tool-shot img")).length > 0, 15000, "工具记录里没有显示截图");
      await waitFor(async () => page.$eval(".tool-shot img", (i) => i.complete && i.naturalWidth === 64), 8000, "截图没有加载出来");
      const pre = await page.$$eval(".tool pre", (xs) => xs.map((e) => e.textContent).join("\n"));
      expect(!pre.includes("iVBORw0KGgo"), "工具记录里不该出现 base64");
    });

    await step("对话：发图片——选图、显示在他的话上面、她先看图再回答", async () => {
      const png = path.join(SHOTS, "测试图片.png");
      fs.writeFileSync(png, Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP4/5/hPwAHAQL/2sLx5wAAAABJRU5ErkJggg==", "base64"));
      expect(await visible("#image-btn"), "输入框旁边没有发图片的按钮");
      await (await page.$("#image-file")).uploadFile(png);
      await waitFor(async () => page.evaluate(() => pendingImages.length === 1 && !!pendingImages[0].name), 8000, "选的图片没有传上去");
      expect(await visible("#pending-images .pending-image"), "要发的图片没显示在输入框上面");
      await page.type("#input", "这是什么图");
      await page.click("#send");
      await waitFor(async () => (await page.$$eval(".msg.assistant", (xs) => xs[xs.length - 1].innerText)).includes("收到：这是什么图"), 15000, "发图后没有回答");
      const info = await page.evaluate(() => {
        const users = document.querySelectorAll(".msg.user"), me = users[users.length - 1];
        const her = [...document.querySelectorAll(".msg.assistant")].pop();
        return { imgs: me.querySelectorAll(".msg-images img").length, note: (her.querySelector(".look-note") || {}).textContent || "",
                 pending: document.querySelector("#pending-images").hidden };
      });
      expect(info.imgs === 1, "他发的图没有显示在他的话上面");
      expect(info.note.includes("看了图") && info.note.includes("粉色"), "没显示她看到了什么：" + info.note);
      expect(info.pending, "发出去以后，要发的图片还留在输入框上面");
      const hist = await (await fetch(BASE + "/api/history")).json();
      const last = hist.messages.filter((m) => m.role === "user").pop();
      expect(last.images && last.images.length === 1 && (last.images[0].seen || "").includes("粉色"), "聊天记录里没存下图片和她看到的内容");
    });

    await step("对话：发文件——选文件、显示文件卡片、她读了再回答", async () => {
      const txt = path.join(SHOTS, "给远黛的笔记.txt");
      fs.writeFileSync(txt, "第一行随便写写\n今天的暗号是樱花\n");
      await (await page.$("#image-file")).uploadFile(txt);
      await waitFor(async () => page.evaluate(() => pendingFiles.length === 1 && !!pendingFiles[0].path), 8000, "选的文件没有传上去");
      expect(await visible("#pending-images .pending-file .msg-file"), "要发的文件没显示在输入框上面");
      await page.type("#input", "看看这个");
      await page.click("#send");
      await waitFor(async () => (await page.$$eval(".msg.assistant", (xs) => xs[xs.length - 1].innerText)).includes("读到了：暗号是樱花"), 15000, "发文件后她没读到内容");
      const info = await page.evaluate(() => {
        const users = document.querySelectorAll(".msg.user"), me = users[users.length - 1];
        const her = [...document.querySelectorAll(".msg.assistant")].pop();
        const chip = me.querySelector(".msg-files a.msg-file");
        return { chip: chip ? chip.textContent : "", href: chip ? chip.getAttribute("href") : "",
                 note: [...her.querySelectorAll(".look-note")].map((e) => e.textContent).join(" "),
                 pending: document.querySelector("#pending-images").hidden };
      });
      expect(info.chip.includes("给远黛的笔记.txt"), "他发的文件没显示在他的话上面：" + info.chip);
      expect(info.note.includes("读了 给远黛的笔记.txt"), "没显示她读了文件：" + info.note);
      expect(info.pending, "发出去以后，要发的文件还留在输入框上面");
      const got = await (await fetch(BASE + info.href)).text();
      expect(got.includes("暗号是樱花"), "点文件卡片打不开原文件");
      const hist = await (await fetch(BASE + "/api/history")).json();
      const last = hist.messages.filter((m) => m.role === "user").pop();
      expect(last.files && last.files[0].name === "给远黛的笔记.txt", "聊天记录里没存下文件");
    });

    await step("对话：多步骤任务显示计划，按进展更新", async () => {
      await page.type("#input", "分步任务：看看 hello.txt");
      await page.click("#send");
      await waitFor(async () => (await page.$$eval(".msg.assistant .answer", (xs) => xs.map((e) => e.textContent))).some((t) => t.includes("分步任务完成")), 15000, "多步骤任务没有完成");
      await waitFor(() => page.$eval("#stop", b => b.hidden), 5000, "计划未归档");
      const info = await page.$$eval(".msg.assistant", (xs) => {
        const m = xs[xs.length - 1];
        return { plans: m.querySelectorAll(".plan").length, plan: (m.querySelector(".plan") || {}).textContent || "",   // 做完后计划收起，innerText 只剩标题
                 tools: [...m.querySelectorAll(".tool .t-name")].map((e) => e.textContent) };
      });
      expect(info.plans === 1, `计划应该只显示最新的一份，实际 ${info.plans} 份`);
      expect(info.plan.includes("第 2 版") && info.plan.includes("已经读到文件内容") && info.plan.includes("读 hello.txt")
        && /告诉(用户|主人)里面写了什么/.test(info.plan), "计划内容不对：" + info.plan);
      expect(JSON.stringify(info.tools) === JSON.stringify(["读取文件"]), "工具行不对（计划工具不该单独显示）：" + JSON.stringify(info.tools));
    });

    await step("对话：检查发现问题后自动修正", async () => {
      await page.type("#input", "要修正的读文件任务");
      await page.click("#send");
      await waitFor(async () => (await page.$$eval(".msg.assistant .answer", (xs) => xs.map((e) => e.textContent))).some((t) => t.includes("修正后的完整回答")), 15000, "没有出现修正后的回答");
      await waitFor(() => visible(".msg.assistant:last-child .rs-line"), 5000, "没有本轮统计");
      const last = await page.$$eval(".msg.assistant", (xs) => xs[xs.length - 1].innerText);
      expect(last.includes("检查发现问题：初稿不完整") && last.includes("正在修正"), "没有显示检查发现的问题：" + last.slice(0, 200));
      expect(last.includes("✓ 已检查：通过"), "修正后没有显示检查通过");
      expect(await page.$eval(".msg.assistant:last-child .run-stats", e => !e.querySelector('button,details') &&
        /token.*秒.*tok\/s/s.test(e.innerText) && !/检查|执行记录|召回|相关记忆/.test(e.innerText)), "回复统计缺项或混入了任务、记忆记录");
      expect(await page.evaluate(async () => (await (await fetch('/api/history')).json()).messages.at(-1).stats.verify_calls === 2), "检查次数未正确记录");
    });

    await step("对话：模型还在想时点停止 → 马上停、说明做到哪一步，再点“继续这个任务”", async () => {
      await page.type("#input", "慢任务");
      await page.click("#send");
      await waitFor(() => visible("#stop"), 3000, "没有出现停止按钮");
      await sleep(400);
      const tStop = Date.now();
      await page.click("#stop");   // 假模型这时还在“想”（要 2 秒）：应当马上停下，不等它想完
      await waitFor(() => visible(".msg.assistant:last-child .resume-btn"), 15000, "停止后没有“继续这个任务”按钮");
      const stopMs = Date.now() - tStop;
      expect(stopMs < 1300, `点停止后 ${stopMs} 毫秒才停下（应当马上停）`);
      const stoppedText = await page.$$eval(".msg.assistant", (xs) => xs[xs.length - 1].innerText);
      expect(stoppedText.includes("已按你的要求停止"), "没有停止的说明");
      expect(stoppedText.includes("做到哪一步了") && stoppedText.includes("还没有动手"), "停止后没有说明做到了哪一步：" + stoppedText.slice(0, 200));
      await page.click(".msg.assistant:last-child .resume-btn");
      await waitFor(async () => (await page.$$eval(".msg.assistant", (xs) => xs[xs.length - 1].innerText)).includes("✓ 已检查：通过"), 15000, "继续后没有完成");
      const lastTurn = await page.$$eval(".msg.assistant", (xs) => xs[xs.length - 1].innerText);
      expect(lastTurn.includes("工具结果") && lastTurn.includes("远黛你好"), "继续后的回答不对：" + lastTurn.slice(0, 200));
      expect((await page.$$eval(".msg.user", (xs) => xs[xs.length - 1].innerText)).includes("继续任务：慢任务"), "没有显示“继续任务：慢任务”");
    });

    await step("对话：修正后检查员还说不行 → 回答照给，不挂“检查发现问题”、不要他点继续（12-03）", async () => {
      await page.type("#input", "修不好的读文件任务");
      await page.click("#send");
      await waitFor(async () => (await page.$$eval(".msg.assistant", (xs) => xs[xs.length - 1].innerText)).includes("初稿：还是只写了一半"), 15000, "没有给出回答");
      await waitFor(async () => !(await visible("#stop")), 15000, "回答完了还在转");
      expect(!(await visible(".msg.assistant:last-child .resume-btn")), "检查没过还显示了继续按钮");
      expect(!(await page.$$eval(".msg.assistant", (xs) => [...xs[xs.length - 1].querySelectorAll(":scope > .verdict")].some((e) => e.innerText.includes("检查发现问题")))),
        "回答下面还挂着“检查发现问题”");
    });

    await step("任务页：列表、过程记录", async () => {
      await nav("tasks");
      await waitFor(async () => (await page.$$("#task-list .memory")).length >= 2, 5000, "任务列表没有内容");
      // “做过的事”收起来，只列她真动手做过的（用过工具 / 做过不止一次）；纯聊天的一句话在对话里看
      expect(!(await page.$eval("#task-history", (e) => e.open)), "“做过的事”默认应该收起来");
      await page.$eval("#task-history", (e) => { e.open = true; });
      expect(/^\d+ 项$/.test(await text("#task-history-count")), "任务记录数量不对：" + (await text("#task-history-count")));
      expect((await text("#task-list")).includes("今天"), "做完的任务没有按日子分组");
      expect(!(await text("#task-list")).includes("我家的狗叫旺财"), "纯聊天的一句话不该算“做过的事”");
      const cardText = (goal) => page.$$eval("#task-list .memory", (xs, g) => (xs.find((e) => e.innerText.includes(g)) || {}).innerText || "", goal);
      const openEvents = (goal) => page.evaluate((g) => [...document.querySelectorAll("#task-list .memory")].find((e) => e.innerText.includes(g))
        .querySelector(".task-events summary").click(), goal);
      const eventsOf = (goal) => page.$$eval("#task-list .memory", (xs, g) => { const c = xs.find((e) => e.innerText.includes(g)); const l = c && c.querySelector(".event-list"); return l ? l.innerText : ""; }, goal);
      const first = await cardText("修不好");
      expect(!first.includes("已完成") && !first.includes("部分完成"), "“修不好”任务的状态不对（做完的不用再标“已完成”）：" + first.slice(0, 200));
      const second = await cardText("慢任务");
      expect(second.includes("运行 2 次"), "慢任务的状态不对：" + second.slice(0, 200));
      await openEvents("修不好");
      await waitFor(async () => (await eventsOf("修不好")).includes("完成检查"), 5000, "过程记录里没有“完成检查”");
      const ev = await eventsOf("修不好");
      expect(ev.includes("调用工具") && ev.includes("完成检查") && ev.includes("检查发现问题"),     // 检查结论在过程记录里
        "过程记录不完整：" + ev.slice(0, 300));
      await openEvents("慢任务");
      await waitFor(async () => (await eventsOf("慢任务")).includes("停止等待模型"), 5000, "慢任务的过程记录里没有停止等待模型事件");
      const ev2 = await eventsOf("慢任务");
      expect(ev2.includes("停止等待模型") && ev2.includes("手动停止"), "慢任务过程记录不完整：" + ev2.slice(0, 300));
    });

    async function startEval(model) {
      const settings = await page.evaluate(async () => (await (await fetch("/api/state")).json()).settings);
      expect(settings.model === model && settings.base_url === MODEL_BASE, "评估未选中本机测试接口");
      await waitFor(async () => await visible("#eval-run:enabled") && /\d+ 个任务/.test(await text("#eval-count")), 15000, "评估入口尚未就绪");
      const [response] = await Promise.all([
        page.waitForResponse(r => r.url() === BASE + "/api/evals/run" && r.request().method() === "POST", {timeout:15000}),
        page.locator("#eval-run:enabled").setTimeout(8000).click(),
      ]);
      const started = await response.json();
      expect(response.ok() && started.ok && started.run_id, "评估未启动：" + (started.detail || response.status()));
    }

    await step("设置 → 高级：能力评估跑完并显示结果", async () => {
      await nav("settings", "evals");
      await page.evaluate(() => { document.querySelector("#dev-evals").open = true; });   // 开发者用的测试收在一行里
      expect(await visible("#eval-noplan"), "没有“关掉计划对比”的选项");
      await startEval("deepseek-chat");
      await waitFor(async () => {
        const progress = await text("#eval-progress");
        if (progress.startsWith("评估出错") || await visible("#eval-alert")) throw new Error(progress + (await text("#eval-alert")));
        return progress.startsWith("评估完成：通过");
      }, 90000, "评估没有跑完");
      const rows = await page.$$("#eval-results .memory");
      const want = Number(((await text("#eval-count")).match(/\d+/) || [0])[0]);   // 页面显示的任务数
      expect(want >= 16 && rows.length === want, `评估结果应有 ${want} 行，实际 ${rows.length}`);
      expect((await text("#eval-results")).includes("没通过"), "假模型应该有没通过的任务");
      expect((await text("#eval-results")).includes("远黛的回答："), "没通过的任务应该显示远黛的原话");
      await waitFor(() => visible("#eval-history-box"), 5000, "没有“以前的评估”");
      expect(await visible("#eval-run"), "评估结束后“开始评估”按钮没回来");
    });

    await step("设置 → 高级：进化不用按按钮（没有“自我改进”页、没有“让她现在练一练”）", async () => {
      expect(!(await page.$('.set-tab[data-tab="improve"]')), "还有“自我改进”页");
      expect(!(await page.$("#improve-run")) && !(await page.$("#evolve-study")), "还有要点了才改进 / 练习的按钮");
      await page.evaluate(() => showView("improve"));        // 以前的链接：落到能力评估
      await waitFor(() => visible("#evolve-card"), 5000, "以前的“自我改进”链接没落到能力评估");
      expect((await text("#evolve-score")).length > 0, "“这周做得怎么样”是空的");
    });

    await step("设置 → 体检与修复：看得到原因和改动、点“不要”扔掉；不是 git 仓库时说修不了", async () => {
      await nav("settings", "health");
      await waitFor(() => visible("#repair-card"), 5000, "没有“她自己修程序”");
      await waitFor(async () => (await text("#repair-list")).includes("界面自检：加法写成了减法"), 5000, "没显示她修好的那一处");
      const card = await text("#repair-card");
      expect(card.includes("1 个待确认") && card.includes("原因：加法写成了减法") && card.includes("涉及 2 个文件"),
        "改动建议显示不全：" + card.slice(0, 300));
      expect(card.includes("自动修复不可用") && card.includes("不是 git 仓库"), "复制出来的程序不是 git 仓库，应该说修不了");
      // 程序版本（updates.py）：复制出来的程序不是 git 仓库，照实说没法自动更新；顶上不出“有新版本”
      await waitFor(async () => (await text("#update-state")).includes("无法自动更新"), 5000, "程序版本没说清楚：" + (await text("#update-card")).slice(0, 200));
      expect(!(await visible("#update-banner")), "不是 git 仓库却提示有新版本");
      const buttons = () => page.$$eval("#repair-list button", (bs) => bs.map((b) => b.textContent));
      const press = (label) => page.evaluate((l) => [...document.querySelectorAll("#repair-list button")].find((b) => b.textContent === l).click(), label);
      const have = await buttons();
      expect(["看改动", "同意", "不要"].every((b) => have.includes(b)), "按钮不对：" + have.join("、"));
      await press("看改动");
      await waitFor(async () => (await text("#repair-list .repair-diff")).includes("+    return a + b"), 5000, "看不到改动");
      await press("不要");
      await waitFor(async () => (await text("#repair-old")).includes("你没要") && !(await text("#repair-list")).includes("加法写成了减法"), 5000, "点“不要”以后没挪进“以前的”");
      expect(!(await buttons()).includes("同意"), "扔掉以后还能点同意");
    });

    await step("设置 → 高级：模型连不上时评估不开始，并醒目地说明原因", async () => {
      await nav("settings", "evals");
      const sw = (model) => page.evaluate(async (m) => (await fetch("/api/switch", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ model: m }) })).ok, model);
      expect(await sw("bad-key-model"), "切换到测试模型失败");
      await page.evaluate(() => { document.querySelector("#dev-evals").open = true; });
      await startEval("bad-key-model");
      await waitFor(() => visible("#eval-alert"), 30000, "没有显示评估没开始的原因");
      const alert = await text("#eval-alert");
      expect(alert.includes("评估没有开始") && alert.includes("Key"), "原因说明不对：" + alert);
      expect((await page.$$("#eval-results .memory")).length === 0, "连接失败时不应该有任务结果");
    });

    await step("设置 → 账号 → 网络：显示找没找到代理、自己填代理、改回自动", async () => {
      await nav("settings", "network");
      await waitFor(async () => (await text("#net-state")) !== "正在检测…", 10000, "网络状态没显示");
      expect(await visible("#net-mode") && !(await visible("#net-proxy-field")), "自动模式下不该显示代理地址框");
      await page.select("#net-mode", "manual");
      expect(await visible("#net-proxy-field"), "选“我自己填”后没显示代理地址框");
      await page.$eval("#net-proxy", (e) => { e.value = "127.0.0.1:7890"; });
      await page.click("#net-save");
      await waitFor(async () => (await text("#net-state")).includes("127.0.0.1:7890"), 10000, "保存后没显示填的代理");
      await page.select("#net-mode", "auto");
      await page.click("#net-save");
      await waitFor(async () => (await text("#net-result")) === "已保存" && !(await visible("#net-proxy-field")), 10000, "改回自动没成功");
    });

    await step("切换回原来的模型", async () => {
      expect(await page.evaluate(async () => (await fetch("/api/switch", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ model: "deepseek-chat" }) })).ok), "切换回原模型失败");
      await page.reload({ waitUntil: "networkidle0" });
    });

    await step("设置：再添加一个自定义接口，原来的保留", async () => {
      await nav("settings", "model");
      await page.click('#edit-service');
      const before = await page.$$eval("#providers-custom .provider:not(.add)", (xs) => xs.map((e) => e.textContent));
      expect(before.length === 1, "应该已有 1 个自定义接口：" + before.join(" | "));
      await page.click("#providers-custom .provider.add");
      expect(await visible("#name-field"), "添加自定义接口时没有“名称”");
      expect(!(await visible("#delete-provider")), "新接口不应该有“删除”");
      await page.type("#f-name", "备用接口");
      await page.$eval("#f-base-url", (e, v) => { e.value = v; }, MODEL_BASE);
      await page.$eval("#f-model", (e) => { e.value = "deepseek-chat"; });
      await page.click("#save-btn");
      await waitFor(() => page.$eval('#switch-btn', b => b.title.includes('备用接口')), 8000, "切换入口没有标识新服务商");
      await page.click('#switch-btn');
      expect((await text('#run-card')).includes('备用接口') && (await text('#run-card')).includes('deepseek-chat'), '同名模型无法核对接口');
      await page.keyboard.press('Escape');
      await nav("settings", "model");
      await page.click('#edit-service');
      const after = await page.$$eval("#providers-custom .provider:not(.add)", (xs) => xs.map((e) => e.textContent));
      expect(after.length === 2 && after.some((t) => t.includes("备用接口")) && after.some((t) => t.includes(before[0].slice(0, 6))),
        "两个自定义接口应该都在：" + after.join(" | "));
    });

    await step("设置：切回原来的接口，删除备用接口", async () => {
      await page.evaluate(() => [...document.querySelectorAll("#providers-custom .provider:not(.add)")].find((b) => !b.textContent.includes("备用接口")).click());
      expect(await visible("#delete-provider"), "已添加的接口应该能删除");
      await page.click("#save-btn");
      await waitFor(() => page.$eval('#switch-btn', b => !b.title.includes('备用接口')), 8000, "没有切回原来的接口");
      await nav("settings", "model");
      await page.click('#edit-service');
      await page.evaluate(() => [...document.querySelectorAll("#providers-custom .provider:not(.add)")].find((b) => b.textContent.includes("备用接口")).click());
      await page.click("#delete-provider");
      await waitFor(async () => (await page.$$("#providers-custom .provider:not(.add)")).length === 1, 8000, "删除后还剩不止 1 个");
      expect((await text("#switch-label")).includes("deepseek-chat"), "删除别的接口后当前模型变了");
    });

    await step("设置：查找本机正在运行的模型程序", async () => {
      // 本机程序收在折叠里（设置页别太长）。新版 Chrome 收起的内容还有尺寸，不能靠“看得见”判断，直接看 open
      if (!(await page.$eval("#local-fold", (e) => e.open))) await page.click("#local-fold > summary");
      await sleep(200);
      await page.click("#scan-local");
      await waitFor(async () => /找到|没有找到/.test(await text("#scan-result")), 10000, "查找没有结果：" + (await text("#scan-result")));
      expect((await page.$$("#providers-local .provider")).length >= 10, "本机程序列表太少");
      await page.$eval("#providers-cloud", (e) => e.closest(".card").scrollIntoView());
      await page.screenshot({ path: path.join(SHOTS, `${viewportName}-服务列表.png`) });
      await nav("chat");
    });

    await step("设置：分栏——一次只显示一类、刷新后回到同一栏、权限（含最多几步）单独保存", async () => {
      await nav("settings", "voice");
      expect(await visible("#voice-pick-card"), "点“语音”后没显示语音设置");
      expect(!(await visible("#avatar-card")) && !(await visible("#providers-cloud")) && !(await visible("#p-shell")), "别的栏不该同时显示");
      await page.reload({ waitUntil: "networkidle0" });
      await nav("settings");
      expect(await visible("#voice-pick-card"), "刷新后没回到上次看的那一栏");
      await nav("settings", "perm");
      expect(await visible("#p-shell") && await visible("#perm-save") && !(await visible("#voice-pick-card")), "权限栏不对");
      const before = await page.$eval("#p-verify", (e) => e.checked);
      expect((await page.$eval("#p-stall", (e) => e.value)) === "10", "卡住多久就停下默认应是 10 分钟");
      const stall = await page.$eval("#p-stall", (e) => e.getBoundingClientRect().width);
      const stallText = await page.$eval("#p-stall", (e) => e.previousElementSibling.getBoundingClientRect().width);
      expect(stall < 160 && stallText > 200, `“卡住多久就停下”排版不对：输入框 ${stall}px，说明 ${stallText}px`);
      await page.click("#p-verify");
      await page.$eval("#p-stall", (e) => { e.value = "25"; });
      await page.click("#perm-save");
      await sleep(800);
      expect(await visible("#view-settings"), "保存权限后不该跳走");
      await page.reload({ waitUntil: "networkidle0" });
      await nav("settings", "perm");
      expect((await page.$eval("#p-verify", (e) => e.checked)) === !before, "权限没保存上");
      expect((await page.$eval("#p-stall", (e) => e.value)) === "25", "卡住多久就停下没保存上");
      await page.click("#p-verify");
      await page.$eval("#p-stall", (e) => { e.value = "10"; });
      await page.click("#perm-save");
      await sleep(800);
      await nav("chat");
    });

    await step("设置：语音对话（识别、合成用测试接口）并试听", async () => {
      await nav("settings", "voice");
      await waitFor(async () => (await page.$$("#v-stt option")).length > 0, 8000, "语音设置没有加载");
      expect(!(await visible("#voice-install")), "语音组件显示为没装好：" + (await text("#voice-install-text")));
      // 先把朗读切到测试接口，避免保存识别时默认的本机朗读在后台启动下载。
      await page.$eval("#voice-pick-card", (e) => e.scrollIntoView());
      await page.select("#v-tts", "custom");
      expect((await page.$$("#voice-pick .voice-row")).length === 0, "自定义语音合成不该显示声音列表");
      expect(!(await visible("#v-quality")), "自定义语音合成不该有“念得多细”");
      await page.type("#v-tts-url", MODEL_BASE);
      await page.type("#v-tts-model", "fake-tts");
      await page.type("#v-tts-voice-text", "v1");
      await page.click("#v-save");
      await waitFor(async () => (await text("#v-result")).includes("已保存"), 5000, "语音设置没保存：" + (await text("#v-result")));
      await nav("settings", "voice-stt");
      await page.select("#v-stt", "custom");
      expect(await visible("#v-stt-url"), "选“其他”后没有出现接口地址");
      await page.type("#v-stt-url", MODEL_BASE);
      await page.type("#v-stt-model", "fake-asr");
      await page.click("#v-stt-save");
      await waitFor(async () => (await text("#v-stt-result")).includes("已保存"), 5000, "语音识别没保存：" + (await text("#v-stt-result")));
      await nav("settings", "voice");
      await page.click("#v-save");
      await waitFor(async () => (await text("#v-result")).trim() === "已保存", 5000, "保存后的提示不对：" + (await text("#v-result")));   // 文字第二批：只说结果
      await page.click("#v-preview");
      await waitFor(async () => (await text("#v-result")).includes("正在播放试听"), 15000, "试听失败：" + (await text("#v-result")));
      await page.select("#v-tts", "edge");
      expect((await page.$$("#voice-pick .voice-row")).length >= 6, "选微软 Edge 后没有声音列表");
      expect(!(await visible("#v-tts-key-field")) && !(await visible("#v-save")), "微软 Edge 不需要 Key，却显示了 Key 输入框 / 保存");
      await page.select("#v-tts", "siliconflow");
      expect(await visible("#vc-box") && !(await visible("#vd-box")), "硅基流动应该能用录音做声音（不是一句话描述）");
      // 挑声音：只列选中的模型的声音，每个声音一行，有 ▶ 试听 和 用这个；本机 VoxCPM2 有“念得多细”和“一句话做声音”
      await page.select("#v-tts", "local");
      expect(await visible("#voice-pick-card"), "没有“她的声音”");
      const rows = await page.$$eval("#voice-pick .voice-row", (rs) => rs.length);
      expect(rows === 1 && (await text("#voice-pick .voice-name")).includes("酥酥"), "新装时应只有默认声音酥酥");
      expect(await visible('#voice-pick button[aria-label^="试听"]') && await visible("#voice-pick button.primary"), "无法试听或选用默认声音");
      const opts = await page.$$eval("#v-tts option", (os) => os.map((o) => o.textContent));
      expect(opts[0].includes("VoxCPM2") && !opts.join().includes("Qwen"), `朗读模型的选项不对：${opts.join(" / ")}`);
      const q = await page.$$eval("#v-quality option", (os) => os.map((o) => o.textContent));
      expect(await visible("#v-quality") && q.length === 3, `没有“念得多细”：${q.join(" / ")}`);
      expect(await visible("#vd-box") && !(await visible("#vc-box")), "本机 VoxCPM2 应该能用一句话做声音");
      await page.waitForFunction(() => (document.querySelector("#v-tts-local-text") || {}).textContent, { timeout: 5000 });
      expect((await text("#v-tts-local-text")).includes("下载") && await visible("#v-tts-local-btn"),
        "本机朗读没说要先下载、也没有“准备本机朗读”按钮");
      await page.screenshot({ path: path.join(SHOTS, `${viewportName}-挑声音.png`) });
    });

    await step("对话：语音对话——说话后看到识别的文字和回答、听到声音、挂断", async () => {
      expect(VOICE_WAV, "没有找到测试录音（语音组件没装？）");
      await nav("chat");
      await page.click("#voice-btn");
      await waitFor(() => visible("#vl-canvas"), 3000, "点“语音”后没有显示呼吸线");
      expect(await visible('#vl-hang[aria-label="挂断"]'), "通话中没有“挂断”");
      await waitFor(async () => /正在听|远黛/.test(await text("#vl-state")), 15000, "语音没连上");
      await waitFor(async () => (await text(".msg.user .bubble.voice")).includes("现在几点了"), 30000, "没看到识别出来的话");
      await waitFor(async () => (await text("#messages")).includes("语音模式：现在是下午三点"), 30000, "没看到远黛的语音回答（或系统提示里没有语音要求）");
      const bytes = await page.evaluate(async () => {
        let n = 0;
        (await voice.pc.getStats()).forEach((r) => { if (r.type === "inbound-rtp" && r.kind === "audio") n += r.bytesReceived || 0; });
        return n;
      });
      expect(bytes > 2000, `浏览器没有收到远黛的声音（${bytes} 字节）`);
      await page.screenshot({ path: path.join(SHOTS, `${viewportName}-语音对话.png`) });
      await page.click("#vl-hang");
      await waitFor(async () => !(await visible("#voice-line")) && await visible("#voice-btn"), 5000, "挂断后呼吸线还在");
      expect((await text("#voice-label")) === "语音", "挂断后按钮没恢复");
      const st = await (await fetch(BASE + "/api/voice")).json();
      expect(!st.active, "挂断后远黛那边的通话还在");
    });

    await step("她的房间：功能栏打开当前房间，回到首页", async () => {
      await nav("room");
      await waitFor(() => visible("#room-cards button.here"), 5000, "没标出她所在的房间");
      await page.click("#room-cards button.here");
      await waitFor(() => visible("body.mode-her #stage-img"), 5000, "没有回到房间");
      expect(!await visible("#switch-label") && !await visible(".live-rate"), "首页常驻了模型或速度");
      await nav("chat");
    });

    await step("独立房间：房间画出来、她在做事，连接正常", async () => {
      const main = page;
      page = await browser.newPage();
      await page.setViewport(viewport);
      page.on("pageerror", (e) => errors.push(String(e)));
      page.on("console", (m) => { if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) errors.push(m.text()); });
      page.on("response", (r) => { if (r.status() >= 500) errors.push(`服务器错误 ${r.status()} ${r.url()}`); });
      try {
        await page.goto(BASE + "/world", { waitUntil: "networkidle0" });
        await waitFor(async () => (await text("#hud-what")) && (await text("#hud-what")) !== "正在连接…", 8000, "房间页一直显示“正在连接…”");
        expect(!(await visible("#banner")), "房间页显示了错误：" + (await text("#banner")));
        // 画面不是空白：canvas 上有多种颜色
        const colors = await page.evaluate(() => {
          const c = document.querySelector("#stage"), g = c.getContext("2d");
          const d = g.getImageData(0, 0, c.width, c.height).data, set = new Set();
          for (let i = 0; i < d.length; i += 4 * 997) set.add((d[i] >> 4) * 256 + (d[i + 1] >> 4) * 16 + (d[i + 2] >> 4));
          return set.size;
        });
        expect(colors > 12, `房间画面几乎是空白（${colors} 种颜色）`);
        // 房间定义里的每个姿势（托腮、玩手机、躺着歇着……）都画得出来，不报错
        const poseErrors = await page.evaluate(() => {
          const bad = [];
          for (const [pid, pd] of Object.entries(hello.poses)) {
            try { ctx.save(); drawGirl(12.3, pid, pd.prop || "", false); ctx.restore(); } catch (e) { bad.push(pid + "：" + e); }
          }
          return bad;
        });
        expect(poseErrors.length === 0, "有姿势画不出来：" + poseErrors.join("；"));
        // 刚才的语音通话：她被叫到屏幕前过（语音事件传到了世界）
        const info = await (await fetch(BASE + "/api/world")).json();
        expect(info.today.some((e) => e.kind === "interaction" && e.text.includes("语音")), "语音通话时她没有走到屏幕前");
        expect(info.today.some((e) => e.kind === "interaction" && e.text.includes("消息")), "打字聊天时她没有转头或走过来");
        await page.screenshot({ path: path.join(SHOTS, `${viewportName}-她的房间.png`) });

        await invariants("她的房间：打开");
        await waitFor(async () => (await page.evaluate(() => S && S.phase)) === "living", 25000, "她一直没回去继续日常");
        // 点她：原地转过头来（不走过来）
        const box = await page.evaluate(() => girlBox);
        expect(box && box.w > 4, "找不到她的位置");
        await page.mouse.click(box.x + box.w / 2, box.y + box.h / 2);
        await waitFor(async () => (await page.evaluate(() => S.phase)) === "turned", 4000, "点她以后她没有转过头来");
        // 在房间里打字（普通的话）：原地转头说，不走过来
        await page.type("#chat-input", "在吗");
        await page.keyboard.press("Enter");
        await waitFor(async () => (await text("#subtitle")).includes("在吗"), 15000, "转头说话时没有字幕");
        expect(await page.evaluate(() => S.phase === "turned" && S.move === null && V.zoom < 0.05), "普通的一句话她也走过来了");
        await page.screenshot({ path: path.join(SHOTS, `${viewportName}-转头说话.png`) });
        // 她自己想凑近说（回答带【动作：凑近】）：走到屏幕前、身体前倾；标记不会出现在字幕和对话里
        await page.evaluate(() => { window.__spoke = false; ws.addEventListener("message", (e) => { try { if (JSON.parse(e.data).speaking) window.__spoke = true; } catch { /* 忽略 */ } }); });
        await page.type("#chat-input", "撒个娇");
        await page.keyboard.press("Enter");
        await waitFor(async () => (await page.evaluate(() => S.phase)) === "approaching", 15000, "她选了“凑近”却没有走过来");
        await waitFor(async () => (await page.evaluate(() => S.phase === "at_screen" && S.pose === "lean_in" && V.zoom > 0.95)), 12000, "她没有走到屏幕前凑近");
        await waitFor(async () => (await text("#subtitle")).includes("撒个娇"), 8000, "凑近后没有显示她的回答字幕");
        expect(!(await text("#subtitle")).includes("动作"), "字幕里露出了动作标记");
        await waitFor(async () => await page.evaluate(() => window.__spoke), 5000, "说话时嘴没有动（没收到 speaking）");
        await page.screenshot({ path: path.join(SHOTS, `${viewportName}-凑近说话.png`) });
        const hist = await (await fetch(BASE + "/api/history")).json();
        expect(!JSON.stringify(hist).includes("动作"), "对话记录里露出了动作标记");
        // 设置：关掉“凑近屏幕” → 只站在屏幕前
        await page.click("#btn-settings");
        await waitFor(async () => await visible("#panel-settings"), 2000, "设置面板没打开");
        expect(await page.$eval("#set-closeup", (e) => e.checked), "“凑近屏幕的动作”默认应是开着");
        await page.click("#set-closeup");
        await waitFor(async () => (await page.evaluate(() => S.pose)) === "stand_talk", 4000, "关掉凑近后她还凑着");
        await waitFor(async () => (await page.evaluate(() => V.zoom)) < 0.05, 4000, "关掉凑近后画面没退回房间");
        await page.click("#set-closeup");
        await page.click("#btn-today");
        await waitFor(async () => (await page.$$("#today-list li")).length > 2, 3000, "“今天”列表是空的");
        expect(await page.$$eval('#today-list li .tag', tags => tags.some(tag => tag.innerText === '互动')), "今日活动未标注互动");
        // 她自己过日子、主动找你说话：没有开关和频率设置，只显示她心里的事；
        // 她刚凑近说过话，回去以后（假模型）记下一个想跟你说的念头，等你在就自己转过头来说（带挥手），对话页也出现，标着“她主动说的”
        await page.click("#btn-settings");
        await waitFor(async () => await visible("#panel-settings"), 2000, "设置面板没打开");
        expect(!(await page.$("#share-enabled")) && !(await page.$("#share-level")) && !(await page.$("#share-now")), "设置里还有主动说话的开关或频率");
        await waitFor(async () => (await text("#share-status")).length > 4, 3000, "没有显示她心里的事");
        // （一直在跟她说话时她不想自己的事：说完回去后才想，所以这里等一会儿）
        await waitFor(async () => (await (await fetch(BASE + "/api/world")).json()).today.some((e) => e.kind === "activity" && e.mode === "live" && e.text !== "窝在沙发上歇着"),
          60000, "她没有自己决定接下来做什么（今天只有一开始那件事）");
        await waitFor(async () => (await text("#subtitle")).includes("跟你说一声"), 120000, "她记着想说的事，却一直没有主动说");
        expect(await page.evaluate(() => S.gesture === "wave" && (S.phase === "turned" || S.phase === "at_screen")), "她主动说话时没有转过头来挥手");
        expect(!(await text("#subtitle")).includes("动作"), "字幕里露出了动作标记");
        await page.screenshot({ path: path.join(SHOTS, `${viewportName}-主动说话.png`) });
        await main.bringToFront();
        await waitFor(async () => (await main.evaluate(() => [...document.querySelectorAll("#messages .msg.proactive")].map((e) => e.textContent).join("|"))).includes("跟你说一声"),
          20000, "对话页没有出现她主动说的话");
        const ptext = await main.evaluate(() => document.querySelector("#messages .msg.proactive").textContent);
        expect(ptext.includes("主动消息") && !ptext.includes("动作"), "对话页里她主动说的话没有标出来，或露出了动作标记");
        await page.bringToFront();
      } finally {
        await page.close();
        page = main;
      }
    });

    await step("设置：按任务分工、花费两页拿掉了；看不到的设置不生效，多步骤任务也不换成别的模型", async () => {
      // 12-04 两页拿掉；12-02 他：“选项都没了，怎么可能还要保存我的设置，难道要偷偷扣我的钱”——没有界面的写入口一起拿掉
      await nav("settings");
      expect(!(await page.$('.set-tab[data-tab="routing"]')) && !(await page.$('.set-tab[data-tab="cost"]')), "按任务分工 / 花费页还在");
      expect(!(await text("#model-status")).includes("$") && !(await text("#today-mini")).includes("花了"), "还在显示估算的花费");
      const post = (u, b) => page.evaluate(async (u, b) => (await fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) })).status, u, b);
      for (const u of ["/api/routing", "/api/usage/settings", "/api/free_check/apply", "/api/brain/use"]) {
        expect([404, 405].includes(await post(u, {})), `没有界面的 ${u} 还能改设置`);
      }
      await nav("chat");
      const done = async () => (await page.$$eval(".msg.assistant", (xs) => xs.filter((e) => e.textContent.includes("分步任务完成")).length));
      const before = await done();
      await page.type("#input", "分步任务：看看 hello.txt");
      await page.click("#send");
      // #118 起办完事的短回答会录成语音条，文字在“转文字”里：看整条消息
      await waitFor(async () => (await done()) > before, 15000, "多步骤任务没有做完");
      const last = await page.$$eval(".msg.assistant", (xs) => xs[xs.length - 1].innerText);
      expect(!last.includes("换成"), "多步骤任务又换了模型：" + last.slice(0, 200));
    });

    await step("记忆：自动选入、从记忆页更正并核对重载与恢复", async () => {
      await nav("chat");
      const readReply = async () => {
        const row = ".msg.assistant:last-child";
        await waitFor(async () => (await visible(`${row} .answer`) || await visible(`${row} .vn-text-btn`)) && !(await visible("#stop")), 15000, "没有收到完整回复");
        if (await visible(`${row} .answer`)) return text(`${row} .answer`);
        await page.click(`${row} .vn-text-btn`);
        expect(await visible(`${row} .vn-text`), "语音回复无法转文字");
        return text(`${row} .vn-text`);
      };
      const ask = async food => {
        await page.click("#letter-new");
        await waitFor(async () => !(await page.$("#messages .msg")) && await page.$eval("#new-chat", e => !e.disabled), 5000, "没有新开对话");
        await page.type("#input", "点餐要避开什么？");
        await page.click("#send");
        const answer = await readReply();
        expect(answer === `点餐避开：${food}`, `新对话收到的有效记录不对：${answer}`);
      };
      await page.click("#switch-btn");
      await waitFor(() => visible("#switch-body .model-item"), 5000, "没有可选模型");
      await page.evaluate(() => [...document.querySelectorAll("#switch-body .model-item")].find(b => b.textContent.includes("gpt-4o-mini")).click());
      await waitFor(async () => (await text("#switch-label")).includes("gpt-4o-mini"), 5000, "没有切到另一个测试模型");
      await ask("花生");
      expect(await page.evaluate(async () => (await (await fetch('/api/history')).json()).messages.at(-1).stats.model === 'gpt-4o-mini'), '回复未使用新模型');
      expect(!await page.$('#messages .recall, #messages .mem-correct') && !/召回|相关记忆|gpt-4o-mini/.test(await text('.run-stats')), '回复统计混入记忆或型号');
      await nav('memory');
      await page.locator('#mem-search').fill('花生过敏');
      await waitFor(async () => await visible("#memory-list .m-content") && (await text("#memory-list .m-content")).includes("花生过敏"), 5000, "没有定位到原记忆");
      const id = await page.$eval("#memory-list .memory", e => e.dataset.id);
      expect(id, "没有找到记录编号");
      await page.click("#memory-list .m-content");
      await page.click("#memory-list .mem-correct");
      const draft = `请更正记忆 [${id}]，以这条新说法为准：我对腰果过敏`;
      await waitFor(() => visible("#input"), 3000, "没有返回对话");
      expect(await page.$eval("#input", e => e.value) === draft && (await page.$$(".msg.user")).length === 1, "更正没有停在草稿");
      await page.click("#send");
      await waitFor(async () => (await page.$$(".msg.user")).length === 2, 3000, "没有发送更正");
      const reply = await readReply();
      expect(reply.includes(`已否定 [${id}]`) && reply.includes("已记住"), "更正工具未确认旧版本和新版本：" + reply);
      await page.reload({waitUntil:"networkidle0"});
      await nav("chat");
      expect(!await page.$('#messages .recall, #messages .mem-correct'), '历史对话出现记忆操作');
      await ask("腰果");
      await nav("memory");
      await page.type("#mem-search", "花生");
      await waitFor(async () => (await text('#memory-list .mem-group[data-kind="search"] .m-content')).includes("腰果"), 5000, "搜旧说法没有找到新版本");
      if (!await page.$eval("#mem-history", e => e.open)) await page.click("#mem-history summary");
      const old = `#memory-old .memory[data-id="${id}"]`;
      await page.click(`${old} .m-content`);
      expect(await text(`${old} .m-acts button`) === "用回这个说法", "没有恢复原版的入口");
      await page.click(`${old} .m-acts button`);
      await waitFor(async () => (await text("#memory-list .m-content")).includes("花生"), 5000, "原版没恢复");
      await nav("chat");
      await ask("花生");
      await nav("memory");
      await page.click("#memory-list .m-content");
      await page.click("#memory-list .m-acts button");
      await waitFor(async () => (await text("#memory-action-status")).includes("“否定”已完成"), 5000, "原版没有撤回");
      await nav("chat");
      await ask("");
    });
    await step('对话：新建后从历史重新打开，回复统计保持一致', async () => {
      const snapshot = () => page.$eval('#messages .assistant:last-child', row => ({
        answer: row.querySelector('.answer, .vn-text')?.textContent,
        stats: [...row.querySelectorAll('.rs-line span')].map(s => s.innerText),
      }));
      const original = await snapshot();
      expect(original.answer && original.stats.length === 3, '缺少原回复或统计');
      const id = await page.evaluate(() => currentChat);
      await page.click('#letter-new');
      await page.waitForFunction(old => currentChat !== old && !chatTransitionPending && !document.querySelector('#messages .msg'), {}, id);
      await page.click('#history-toggle');
      await page.waitForSelector('#history-list .history-item:not(.current) .h-open', {visible:true});
      await page.locator('#history-list .history-item:not(.current) .h-open').click();
      await page.waitForFunction(old => currentChat === old && !chatTransitionPending &&
        getComputedStyle(document.querySelector('#chat-side')).visibility === 'hidden' &&
        !document.querySelector('#messages .assistant:last-child').getAnimations().length, {timeout:8000}, id);
      expect(JSON.stringify(await snapshot()) === JSON.stringify(original), '切回历史对话后回复或统计改变');
    });
  } else {
    // 其他窗口大小：已配置好，逐页查看
    for (const v of ["chat", "tasks", "memory", "settings"]) {
      await step(`查看页面 ${v}`, async () => { await nav(v); expect(await visible(`#view-${v}`), `页面 ${v} 没显示`); });
    }
    for (const t of ["voice", "appearance", "avatar", "eyes", "perm", "ext", "skills", "cloud", "network", "evals"]) {
      await step(`查看设置 ${t}`, async () => { await nav("settings", t); });
    }
    await step("她的房间：关掉面板回到房间、输入框还在，再打开对话", async () => {
      await nav("chat");
      expect(await visible("#panel-close"), "对话面板没有“关掉”按钮");
      await page.click("#panel-close");
      await sleep(400);
      expect(await visible("#stage"), "没有显示她的房间");
      expect(!(await visible("#panel-close")), "回到房间了还显示着面板的“关掉”按钮");
      expect(await visible("#input"), "陪伴模式没有输入框");
      expect(!(await visible("#messages")), "陪伴模式还显示着对话记录");
      await shot("陪伴模式");
      // 停在陪伴时关掉再打开（刷新）：整页脚本要正常跑完——房间图有、登录等按钮能用、对话列表加载了
      await page.reload({ waitUntil: "networkidle0" });
      await sleep(800);
      await waitFor(async () => (await page.$eval("#stage-img", (e) => getComputedStyle(e).backgroundImage)).includes("/static/rooms/"),
        5000, "停在陪伴时刷新，房间图没有了");
      await nav("settings", "cloud");
      await page.$eval("#pi-login", (e) => { e.hidden = false; });
      await page.$eval("#pi-email", (e) => { e.value = ""; });
      await page.click("#pi-signin");
      await waitFor(async () => (await text("#pi-login-result")).includes("请填写邮箱和密码"), 3000, "停在陪伴时刷新后，点“登录”没反应");
      await nav("chat");
      await sleep(300);
      expect(await visible("#messages") && (await visible("#letter-new") || await visible("#new-chat")), "点“对话”没有打开对话面板");
      await page.click("#panel-close");
      await page.waitForSelector('body.mode-her[data-view=chat]');
      expect(!(await visible("#messages")), "点 × 没有回到她的房间");
      await nav("tasks");
      await page.keyboard.press("Escape");
      await page.waitForSelector('body.mode-her[data-view=chat]');
      expect(!(await visible("#view-tasks")) && await visible("#input"), "按 Esc 没有关掉面板");
    });
    await step("对话页：切换面板", async () => {
      await nav("chat");
      if (viewport.hasTouch) {
        expect(await page.$eval('.msg.assistant:last-child .rs-line', e => e.offsetHeight > 0 && e.offsetHeight <= 20 &&
          e.scrollWidth <= e.clientWidth+1 && !e.querySelector('button') && /token.*秒.*tok\/s/s.test(e.innerText)), '触屏未直接显示单行统计');
      }
      await page.click("#switch-btn");
      await waitFor(async () => (await page.$$("#switch-body .model-item")).length > 0, 8000, "切换面板里没有模型");
      if (viewport.hasTouch) {
        expect(await page.evaluate(() => document.activeElement.id !== 'switch-search'), '触屏打开菜单时强制弹出搜索键盘');
        await page.tap('#switch-close');
        expect(!await visible('#switch-panel') && await visible('#messages'), '关闭模型菜单时未返回对话');
      } else await page.keyboard.press("Escape");
    });
  }
  await page.close();
}

const browser = await launchBrowser();
try {
  await run({ width: 1280, height: 800 }, "桌面", true);
  await run({ width: 900, height: 700 }, "小窗口", false);
  await run({ width: 390, height: 844, isMobile: true, hasTouch: true }, "手机宽度", false);
  const dark = await browser.newPage();
  await dark.emulateMediaFeatures([{ name: "prefers-color-scheme", value: "dark" }]);
  await dark.setViewport({ width: 1280, height: 800 });
  await dark.goto(BASE, { waitUntil: "networkidle0" });
  await dark.screenshot({ path: path.join(SHOTS, "99-深色模式.png") });
} finally {
  await browser.close();
}
const failed = results.filter((r) => !r.ok);
console.log(`\n自检完成：${results.length - failed.length}/${results.length} 项通过`);
for (const f of failed) console.log(`  ✗ ${f.name}：${f.detail}`);
process.exit(failed.length ? 1 : 0);
