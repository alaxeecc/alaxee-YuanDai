#!/usr/bin/env node
/** Optional browser smoke test. Production and main verification need no npm deps.
 * Requires a previously checked local Chromium binary and puppeteer-core module.
 * Starts only the example server on an ephemeral port; never accesses real data.
 */
import assert from 'node:assert/strict';
import { accessSync, constants, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, isAbsolute, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createDemoServer } from '../demo/server.mjs';

const root = fileURLToPath(new URL('../', import.meta.url));
const inputs = ['mcp/server.mjs', 'mcp/inspect.mjs', 'demo/server.mjs', 'demo/inspection_examples.mjs', 'demo/index.html', 'scripts/verify_demo_browser.mjs'];
const fingerprint = () => Object.fromEntries(inputs.map(path => [path, createHash('sha256').update(readFileSync(join(root, path))).digest('hex')]));
let executable, puppeteerModule, reportPath, screenshotDir, fontDir, browser, server, dispose;
const report = { scope: 'PI-0.2 synthetic demo, local Chromium smoke only', started_utc: new Date().toISOString(), checks: [],
  exclusions: ['external preview proxy/browser', 'Windows', 'real data', 'cloud/Agent integration'] };
try {
  for (let i = 2; i < process.argv.length; i++) {
    const flag = process.argv[i], value = process.argv[++i];
    if (!value) throw new Error('Missing option value');
    if (flag === '--chromium') executable = value;
    else if (flag === '--puppeteer') puppeteerModule = value;
    else if (flag === '--report') reportPath = resolve(value);
    else if (flag === '--screenshots') screenshotDir = resolve(value);
    else if (flag === '--font-dir') fontDir = resolve(value);
    else throw new Error('Unknown option');
  }
  for (const path of [executable, puppeteerModule]) {
    if (!path || !isAbsolute(path) || !statSync(path).isFile()) throw new Error('Provide verified absolute --chromium and --puppeteer file paths');
  }
  accessSync(executable, constants.X_OK);
  report.inputs_sha256 = fingerprint();
  ({ server, dispose } = createDemoServer());
  await new Promise(resolve => server.listen(0, '0.0.0.0', resolve));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const puppeteer = (await import(pathToFileURL(puppeteerModule).href)).default;
  // No --disable-web-security or origin bypass. --no-sandbox is needed only for
  // Chromium inside the disposable Linux test sandbox, not for the app server.
  browser = await puppeteer.launch({ executablePath: executable, headless: true,
    args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage', '--no-zygote', '--single-process', '--disable-gpu'] });
  report.environment = { platform: process.platform, node: process.version, browser: await browser.version(), browser_web_security_disabled: false };
  const page = await browser.newPage(), pageErrors = [], externalRequests = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  await page.setRequestInterception(true);
  page.on('request', request => {
    if (new URL(request.url()).origin !== origin) { externalRequests.push(request.url()); request.abort(); }
    else request.continue();
  });
  await page.setViewport({ width: 1280, height: 1000, deviceScaleFactor: 1 });
  await page.goto(origin, { waitUntil: 'networkidle0' });
  await page.waitForFunction(() => !document.getElementById('save').disabled);
  assert.equal(await page.$eval('#current-value', el => el.textContent), '请优先用中文回答。');
  report.checks.push('initial example recorded and read through production tools');
  // Optional local-only font fallback for machines without Chinese system fonts.
  // Does not change shipped HTML, make requests or alter app behavior.
  if (fontDir) {
    const css = readFileSync(join(fontDir, 'index.css'), 'utf8'), faces = [];
    for (const block of css.matchAll(/@font-face\s*\{([^}]+)\}/g)) {
      const file = block[1].match(/url\(\.\/([^\)]+)\)/)?.[1], range = block[1].match(/unicode-range:\s*([^;]+);/)?.[1];
      if (file && range) faces.push({ bytes: readFileSync(join(fontDir, file)).toString('base64'), range });
    }
    await page.evaluate(async faces => {
      for (const item of faces) {
        const face = new FontFace('Verification CJK', Uint8Array.from(atob(item.bytes), c => c.charCodeAt(0)).buffer,
          { weight: '100 900', unicodeRange: item.range });
        await face.load(); document.fonts.add(face);
      }
      document.body.style.fontFamily = '"Verification CJK",system-ui,sans-serif';
      await document.fonts.ready;
    }, faces);
    report.environment.test_only_local_chinese_font = true;
  }
  const save = async () => { await page.click('#save'); await page.waitForFunction(() => !document.getElementById('save').disabled); };
  await page.click('input[value="concise"]'); await save();
  assert.equal(await page.$eval('#current-value', el => el.textContent), '请优先用中文，回答简洁一些。');
  assert.equal(await page.$eval('#history-count', el => el.textContent), '1');
  assert.equal(await page.$eval('#snapshot-count', el => el.textContent), '2');
  assert.match(await page.$eval('.event-old', el => el.textContent), /请优先用中文回答/);
  report.checks.push('real click updates current value and shows prior value/history');
  await page.click('#reread'); await page.waitForFunction(() => !document.getElementById('reread').disabled);
  assert.equal(await page.$eval('#current-value', el => el.textContent), '请优先用中文，回答简洁一些。');
  await save();
  assert.equal(await page.$eval('#history-count', el => el.textContent), '1');
  assert.equal(await page.$eval('#snapshot-count', el => el.textContent), '2');
  assert.match(await page.$eval('#message', el => el.textContent), /内容没有变化/);
  report.checks.push('reread retains new value; identical save creates no version/history');
  await page.click('input[value="conclusion"]'); await save();
  assert.equal(await page.$eval('#history-count', el => el.textContent), '2');
  assert.equal(await page.$eval('#fact-count', el => el.textContent), '1');
  assert.equal(await page.$$eval('.event', items => items.length), 2);
  report.checks.push('second change grows history, not logical fact count');
  const inspect = async example => {
    await page.select('#inspection-example', example); await page.click('#check');
    await page.waitForFunction(() => !document.getElementById('check').disabled && document.getElementById('inspection-output').dataset.status !== 'not_run');
    return page.$eval('#inspection-output', el => el.dataset.status);
  };
  assert.equal(await inspect('current'), 'clear');
  assert.equal(await page.$eval('#inspection-facts', el => el.textContent), '1');
  assert.equal(await page.$eval('#inspection-history', el => el.textContent), '2');
  assert.match(await page.$eval('.inspection-note', el => el.textContent), /不等于内容真实或允许写入/);
  report.checks.push('current-session read-only inspection shows actual current/history totals and no write certification');
  assert.equal(await inspect('conflict'), 'blocked');
  assert.match(await page.$eval('#inspection-issues', el => el.textContent), /MEMORY_CONFLICT/);
  assert.equal(await page.$eval('#inspection-facts', el => el.textContent), '—');
  report.checks.push('conflict sample visibly blocks selection and shows unknown current total, not zero');
  assert.equal(await inspect('locked'), 'attention');
  assert.match(await page.$eval('#inspection-issues', el => el.textContent), /WRITE_LOCK_OBSERVED/);
  assert.match(await page.$eval('#inspection-issues', el => el.textContent), /不会自动删锁/);
  report.checks.push('lock sample warns without claiming the lock is stale or offering automatic repair');
  assert.equal(await inspect('invalid'), 'incomplete');
  assert.match(await page.$eval('#inspection-status', el => el.textContent), /不能当作通过/);
  assert.equal(await page.$eval('#inspection-facts', el => el.textContent), '—');
  assert.equal(await page.$eval('#inspection-history', el => el.textContent), '—');
  assert.match(await page.$eval('#inspection-issues', el => el.textContent), /FILE_DECODE_ERROR/);
  report.checks.push('invalid UTF-8 sample displays incomplete status and unknown totals');
  assert.equal(await inspect('legacy'), 'attention');
  assert.match(await page.$eval('#inspection-issues', el => el.textContent), /LEGACY_ARRAY_FORMAT/);
  report.checks.push('legacy array sample warns that readable does not imply appendable');
  assert.equal(await page.$eval('#current-value', el => el.textContent), '请优先用中文，先给结论再解释。');
  assert.equal(await page.$eval('#history-count', el => el.textContent), '2');
  assert.equal(await page.$eval('#snapshot-count', el => el.textContent), '3');
  report.checks.push('inspection samples leave the main example value, history and version counts unchanged');
  if (screenshotDir) { mkdirSync(screenshotDir, { recursive: true }); await page.screenshot({ path: join(screenshotDir, 'desktop.png'), fullPage: true }); }
  await page.setViewport({ width: 390, height: 844, deviceScaleFactor: 1 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.click('input[value="chinese"]'); await save();
  assert.equal(await page.$eval('#history-count', el => el.textContent), '3');
  assert.equal(await page.$eval('#inspection-output', el => el.dataset.status), 'not_run');
  report.checks.push('390px mobile viewport supports updates without overflow and invalidates previous inspection');
  assert.equal(await inspect('current'), 'clear');
  assert.equal(await page.$eval('#inspection-history', el => el.textContent), '3');
  assert.equal(await inspect('conflict'), 'blocked');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  report.checks.push('390px inspection controls work and long conflict messages do not overflow');
  if (screenshotDir) await page.screenshot({ path: join(screenshotDir, 'mobile.png'), fullPage: true });
  await page.reload({ waitUntil: 'networkidle0' }); await page.waitForFunction(() => !document.getElementById('save').disabled);
  assert.equal(await page.$eval('#history-count', el => el.textContent), '3');
  assert.equal(await page.$eval('#inspection-output', el => el.dataset.status), 'not_run');
  report.checks.push('reload restores only this tabs synthetic session and does not reuse an old inspection');
  await inspect('locked');
  await page.click('#reset'); await page.waitForFunction(() => !document.getElementById('reset').disabled);
  assert.equal(await page.$eval('#history-count', el => el.textContent), '0');
  assert.equal(await page.$eval('#current-value', el => el.textContent), '请优先用中文回答。');
  assert.equal(await page.$eval('#inspection-output', el => el.dataset.status), 'not_run');
  assert.equal(await page.$eval('#inspection-example', el => el.value), 'current');
  report.checks.push('reset restores built-in initial state and clears inspection of the previous example');
  assert.deepEqual(pageErrors, []); assert.deepEqual(externalRequests, []);
  report.checks.push('no uncaught page errors or external page requests observed');
  if (JSON.stringify(fingerprint()) !== JSON.stringify(report.inputs_sha256)) throw new Error('Browser verification inputs changed');
  report.success = true;
  console.log(`${report.checks.length} browser workflow checks passed; ${report.environment.browser}.`);
} catch (error) {
  report.success = false; report.error = error.message; console.error(error.stack); process.exitCode = 1;
} finally {
  if (browser) await browser.close();
  if (server?.listening) await new Promise(resolve => server.close(resolve));
  if (dispose) dispose();
  report.finished_utc = new Date().toISOString();
  if (reportPath) { mkdirSync(dirname(reportPath), { recursive: true }); writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n'); console.log(`Browser report: ${reportPath}`); }
}
