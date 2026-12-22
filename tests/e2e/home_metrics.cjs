'use strict';
// Development-only structural rendering counters. Start design/home/web/serve.py first.
// They are NOT hardware performance, FPS, GPU memory, or a visual-quality score.
const fs = require('node:fs');
const path = require('node:path');
const puppeteer = require('puppeteer-core');
const chromiumModule = require('@sparticuz/chromium');
const chromium = chromiumModule.default || chromiumModule;
const base = process.env.HOME_VIEWER_URL || 'http://127.0.0.1:8794/';

(async () => {
  const browser = await puppeteer.launch({executablePath: await chromium.executablePath(),
    args: [...chromium.args, '--enable-unsafe-swiftshader'], headless: true});
  try {
    const page = await browser.newPage();
    await page.setViewport({width: 1200, height: 900, deviceScaleFactor: 1});
    await page.setRequestInterception(true);
    page.on('request', request => {
      if (new URL(request.url()).pathname === '/viewer.js') {
        const source = fs.readFileSync(path.resolve(__dirname, '../../design/home/web/viewer.js'), 'utf8');
        const hook = `\nwindow.__homeMetrics = () => {
          renderer.info.reset(); renderer.info.autoReset = false;
          try {
            renderer.render(scene, camera);
            return {calls: renderer.info.render.calls, triangles: renderer.info.render.triangles,
              geometries: renderer.info.memory.geometries, textures: renderer.info.memory.textures,
              width: renderer.domElement.width, height: renderer.domElement.height,
              hasMirror: !!roomMirror};
          } finally { renderer.info.autoReset = true; }
        };`;
        return request.respond({contentType: 'text/javascript', body: source + hook});
      }
      return request.continue();
    });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(base, {waitUntil: 'networkidle0', timeout: 120000});
    await page.waitForFunction(() => !document.querySelector('#caption').hidden, {timeout: 120000});
    const rounds = [];
    for (let round = 0; round < 3; round++) {
      const sample = {};
      for (const room of ['bedroom', 'living', 'kitchen', 'bath', 'hall', 'closet']) {
        await page.click(`[data-room=${room}]`);
        await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        sample[room] = await page.evaluate(() => window.__homeMetrics());
      }
      rounds.push(sample);
    }
    if (errors.length) throw new Error(errors.join('\n'));
    console.log(JSON.stringify({backend: 'headless Chromium / SwiftShader', time: 'dusk', rounds}, null, 2));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
