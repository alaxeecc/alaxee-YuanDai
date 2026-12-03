// 启动画面的帧（make.py 调用）：用 Chromium 把带 SMIL 动画的图标按给定的时刻逐帧截成 PNG。
//   node render.js svg  <图标.svg> <输出文件夹> <边长px> <时刻.json>
//   node render.js html <页面.html> <输出.png> <宽> <高>        —— 透明底截一张（“还在准备……”那行字）
// 需要 puppeteer-core（或 puppeteer）和一个 Chromium；CHROME 环境变量指定 Chromium 的路径，没有就用 @sparticuz/chromium。
const fs = require("fs");
async function launch(w, h) {
  let puppeteer;
  try { puppeteer = require("puppeteer-core"); } catch (_) { puppeteer = require("puppeteer"); }
  let executablePath = process.env.CHROME, args = [];
  if (!executablePath) { const c = require("@sparticuz/chromium"); executablePath = await c.executablePath(); args = c.args; }
  return puppeteer.launch({ args, executablePath, headless: true, defaultViewport: { width: w, height: h, deviceScaleFactor: 1 } });
}
(async () => {
  const [mode, src, out, a, b] = process.argv.slice(2);
  if (mode === "svg") {
    const S = +a, times = JSON.parse(fs.readFileSync(b, "utf8"));
    const browser = await launch(S, S);
    const page = await browser.newPage();
    await page.setContent(`<html><body style="margin:0;background:transparent">${fs.readFileSync(src, "utf8")}</body></html>`);
    await page.evaluate((S) => {
      const s = document.querySelector("svg");
      s.setAttribute("width", S); s.setAttribute("height", S); s.style.display = "block"; s.pauseAnimations();
    }, S);
    for (let i = 0; i < times.length; i++) {
      await page.evaluate((t) => document.querySelector("svg").setCurrentTime(t), times[i]);
      await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
      await page.screenshot({ path: `${out}/${String(i).padStart(3, "0")}.png`, omitBackground: true, clip: { x: 0, y: 0, width: S, height: S } });
    }
    await browser.close();
  } else {
    const browser = await launch(+a, +b);
    const page = await browser.newPage();
    await page.goto("file://" + require("path").resolve(src));
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: out, omitBackground: true, clip: { x: 0, y: 0, width: +a, height: +b } });
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
