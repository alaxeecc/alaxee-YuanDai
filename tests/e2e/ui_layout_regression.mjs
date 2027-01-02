// 视觉回归只允许连接由 run_isolated_layout.py 启动并验证过的隔离实例。
// 未匹配的同源写请求默认阻止；部分交互由测试模拟，并非真实业务操作。
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { Buffer } from 'node:buffer';
import { inflateSync } from 'node:zlib';
import puppeteer from 'puppeteer-core';
const base = process.env.BASE, guard = process.env.UI_AUDIT_TOKEN;
const interactionAudit = process.argv.includes('--interaction-audit');
let emptyAudit = process.env.UI_AUDIT_SCAN === '1' && process.env.UI_AUDIT_EMPTY === '1';

function decodePng(buffer) {
  buffer = Buffer.from(buffer);
  assert.deepEqual([...buffer.subarray(0, 8)], [137, 80, 78, 71, 13, 10, 26, 10], '截图不是 PNG');
  let width, height, bitDepth, colorType;
  const data = [];
  for (let offset = 8; offset < buffer.length;) {
    const length = buffer.readUInt32BE(offset); offset += 4;
    const type = buffer.toString('ascii', offset, offset + 4); offset += 4;
    const chunk = buffer.subarray(offset, offset + length); offset += length + 4;
    if (type === 'IHDR') {
      width = chunk.readUInt32BE(0); height = chunk.readUInt32BE(4);
      bitDepth = chunk[8]; colorType = chunk[9];
    } else if (type === 'IDAT') data.push(chunk);
    else if (type === 'IEND') break;
  }
  assert.equal(bitDepth, 8, `截图 PNG 位深不支持：${bitDepth}`);
  assert.ok(colorType === 2 || colorType === 6, `截图 PNG 颜色类型不支持：${colorType}`);
  const channels = colorType === 6 ? 4 : 3;
  const stride = width * channels;
  const packed = inflateSync(Buffer.concat(data));
  const pixels = new Uint8Array(height * stride);
  const paeth = (a, b, c) => {
    const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c);
    return pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
  };
  for (let y = 0; y < height; y++) {
    const input = y * (stride + 1), filter = packed[input], row = y * stride, prior = row - stride;
    for (let x = 0; x < stride; x++) {
      const raw = packed[input + 1 + x], left = x >= channels ? pixels[row + x - channels] : 0;
      const above = y ? pixels[prior + x] : 0;
      const upperLeft = y && x >= channels ? pixels[prior + x - channels] : 0;
      const predictor = filter === 0 ? 0 : filter === 1 ? left : filter === 2 ? above :
        filter === 3 ? Math.floor((left + above) / 2) : filter === 4 ? paeth(left, above, upperLeft) : NaN;
      assert.ok(Number.isFinite(predictor), `PNG filter 不支持：${filter}`);
      pixels[row + x] = (raw + predictor) & 255;
    }
  }
  return {width, height, channels, stride, pixels};
}

function contrastFromPng(image, rect, color, opacity) {
  const match = color.match(/rgba?\(([^)]+)\)/);
  assert.ok(match, `无法解析按钮文字颜色：${color}`);
  const values = match[1].split(/[ ,/]+/).filter(Boolean).map(Number);
  const foreground = values.slice(0, 3);
  const alpha = opacity * (values.length > 3 ? values[3] : 1);
  const linear = value => { value /= 255; return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4; };
  const luminance = rgb => 0.2126 * linear(rgb[0]) + 0.7152 * linear(rgb[1]) + 0.0722 * linear(rgb[2]);
  const ratios = [];
  for (const fx of [0.2, 0.5, 0.8]) for (const fy of [0.2, 0.5, 0.8]) {
    const x = Math.round(rect.x + rect.width * fx);
    const y = Math.round(rect.y + rect.height * fy);
    assert.ok(x >= 0 && y >= 0 && x < image.width && y < image.height, `采样点越出截图：${x},${y}`);
    const at = y * image.stride + x * image.channels;
    const background = [image.pixels[at], image.pixels[at + 1], image.pixels[at + 2]];
    const rendered = foreground.map((value, index) => value * alpha + background[index] * (1 - alpha));
    const a = luminance(rendered), b = luminance(background);
    ratios.push((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05));
  }
  return Math.min(...ratios);
}

async function auditDisabledPaginationContrast(page, width) {
  const themes = ['night', 'day', 'morning', 'noon'];
  await page.evaluate(() => {
    window.__contrastProbeState = {
      loader: TAB_LOADERS.skills,
      theme: localStorage.getItem('yuandai-theme'),
      info: skillInfo,
    };
    TAB_LOADERS.skills = () => {};
    clearTimeout(extPoll);
    const style = document.createElement('style');
    style.dataset.contrastProbe = 'true';
    style.textContent = '*, *::before, *::after { animation: none !important; transition: none !important; }';
    document.head.append(style);
  });
  const result = {};
  try {
    await page.evaluate(() => document.fonts.ready);
    for (const theme of themes) {
      const state = await page.evaluate(async themeName => {
        const waitFrame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        setPeriodPref(themeName);
        await waitFrame();
        if (document.documentElement.dataset.p !== themeName) throw new Error(`主题未切到 ${themeName}`);
        const stage = document.querySelector('#stage-img');
        const bg = stage ? getComputedStyle(stage).backgroundImage : '';
        const url = bg.match(/url\(["']?(.*?)["']?\)/)?.[1];
        if (url) await Promise.race([
          new Promise(resolve => { const img = new Image(); img.onload = img.onerror = resolve; img.src = url; }),
          new Promise(resolve => setTimeout(resolve, 2000)),
        ]);
        showView('settings');
        showSettingsTab('skills');
        renderExtensions({skills:Array.from({length:19},(_,i)=>({name:`项目${i}`,description:'测试',status:'enabled',warnings:[]})),mcp:{servers:[]}});
        clearTimeout(extPoll);
        await new Promise((resolve, reject) => {
          const deadline = performance.now() + 3000;
          const check = () => {
            const button = document.querySelector('#skill-pages [data-page=previous]');
            if (button?.getBoundingClientRect().width > 0) resolve();
            else if (performance.now() >= deadline) reject(new Error(`已安装分页上一页在 ${themeName} 未显示`));
            else setTimeout(check, 25);
          };
          check();
        });
        const button = document.querySelector('#skill-pages [data-page=previous]');
        button.scrollIntoView({block:'center',inline:'nearest'});
        await waitFrame();
        const style = getComputedStyle(button);
        const color = style.color, opacity = +style.opacity;
        const hideText = document.createElement('style');
        hideText.dataset.contrastText = 'true';
        hideText.textContent = '#skill-pages [data-page=previous] { color: transparent !important; -webkit-text-fill-color: transparent !important; text-shadow: none !important; }';
        document.head.append(hideText);
        await waitFrame();
        const rect = button.getBoundingClientRect();
        const fixtureCount = document.querySelectorAll('#skill-list > [data-installed-search]').length;
        return {period:document.documentElement.dataset.p, disabled:button.getAttribute('aria-disabled'),
          rect:{x:rect.x,y:rect.y,width:rect.width,height:rect.height}, color, opacity, fixtureCount,
          viewport:{width:innerWidth,height:innerHeight}};
      }, theme);
      try {
        const screenshot = await page.screenshot({type:'png'});
        const image = decodePng(screenshot);
        assert.equal(state.period, theme, `已安装分页对比度回归没有切到 ${theme}`);
        assert.equal(state.disabled, 'true', `已安装分页上一页在 ${theme} 未保持禁用`);
        assert.equal(state.fixtureCount, 19, `已安装分页对比度回归的 19 条 fixture 被替换（${theme}）`);
        assert.ok(state.rect.width > 0 && state.rect.height > 0, `已安装分页上一页在 ${theme} 未显示`);
        assert.ok(state.rect.x >= 0 && state.rect.y >= 0 &&
          state.rect.x + state.rect.width <= state.viewport.width &&
          state.rect.y + state.rect.height <= state.viewport.height,
          `已安装分页上一页在 ${theme} 部分超出视口：${JSON.stringify(state.rect)}`);
        result[theme] = {...state, ratio: contrastFromPng(image, state.rect, state.color, state.opacity)};
        assert.ok(result[theme].ratio >= 4.5,
          `已安装分页禁用按钮实际渲染对比度不足（${theme}：${result[theme].ratio.toFixed(2)}）`);
      } finally {
        await page.evaluate(() => document.querySelector('style[data-contrast-text]')?.remove());
      }
    }
    console.log(`分页禁用按钮实际渲染对比度（${width}px）：` +
      Object.entries(result).map(([theme, value]) => `${theme} ${value.ratio.toFixed(2)}`).join(' / '));
    return result;
  } finally {
    await page.evaluate(() => {
      document.querySelector('style[data-contrast-text]')?.remove();
      document.querySelector('style[data-contrast-probe]')?.remove();
      const saved = window.__contrastProbeState;
      if (saved) {
        setPeriodPref(saved.theme || 'auto');
        TAB_LOADERS.skills = saved.loader;
        if (saved.info) renderExtensions(saved.info);
        clearTimeout(extPoll);
        delete window.__contrastProbeState;
      }
    });
  }
}
if (!base || !process.env.CHROME_PATH || !guard || !/^[a-f0-9]{64}$/.test(guard)) throw new Error('请使用 run_isolated_layout.py 启动隔离测试');
const target = new URL(base);
if (target.protocol !== 'http:' || target.hostname !== '127.0.0.1' || !target.port || target.username || target.password || target.pathname !== '/' || target.search || target.hash) throw new Error('只允许连接本机隔离测试服务');
const guardResponse = await fetch(new URL('/__ui_audit_guard', target), {headers: {'X-UI-Audit-Token': guard}, redirect: 'error', signal: AbortSignal.timeout(5000)});
if (!guardResponse.ok || (await guardResponse.text()) !== 'yuandai-isolated-ui-audit-v1') throw new Error('隔离测试服务验证失败');
const browser = await puppeteer.launch({ executablePath: process.env.CHROME_PATH, headless: true, args: ['--no-sandbox'] });
try {
  const widths = process.env.UI_WIDTHS ? process.env.UI_WIDTHS.split(",").map(Number) : [1568, 760, 390, 320];
  for (const width of widths) {
    const page = await browser.newPage();
    await page.setViewport({ width, height: Number(process.env.UI_HEIGHT || 950) });
    if (width === 390) await page.evaluateOnNewDocument(() => { localStorage.setItem('yuandai-theme', 'noon'); });
    const sampleMemory = { id: 'ui-fixture-memory', content: '喜欢简洁清晰的回答，重要事项先说明结论。', kind: 'preference', status: 'active', source: 'user', via: 'manual', created_at: 1765000000, evidence: '请先说结论。', tags: [] };
    const sampleTask = { task_id: 'ui-fixture-task', goal: '整理项目并核对很长的说明，然后列出需要处理的所有事项，确保标题在窄屏上也可以完整阅读。', status: 'running', status_text: '正在做', created: 1765000000, tool_calls: 4, runs: 1, steps: { total: 4, done: 1, now: '整理资料' }, resumable: false };
    let switchRequests = 0, favoriteRequests = 0, needsEnabled = false;
    let outingMock = false, outingSetting = true, outingGoCalls = 0;
    let fixtureFavorites = [{ provider: 'deepseek', model: 'deepseek-flash' }];
    const modelFixture = { providers: [{ id: 'deepseek', name: 'DeepSeek' }], models: [
      { id: 'deepseek-flash', provider: 'deepseek', kind: 'chat', free: 'free', status: 'ok', status_text: '能用', fav: true },
      { id: 'example-model-with-a-very-long-name-2026-12', provider: 'deepseek', kind: 'chat', free: 'free', status: 'warn', status_text: '不支持工具' },
    ], current: { provider: 'deepseek', model: 'deepseek-flash' }, check: {}, pool: { enabled: true, models: [], errors: [] } };
    const accountFixture = { signed_in: false, key_builtin: true, key_saved: true, active: false, pending: 0,
      url: 'https://example.invalid', default_url: 'https://example.invalid', rejected: [], task_problems: [] };
    const groupFixture = { groups: [{ id: 'fixture', name: '示例组', mode: 'order', members: [
      { provider: 'example', model: 'example-reasoning-model-with-a-very-long-version-name-2026-12', name: '示例服务商', enabled: true },
      { provider: 'example', model: 'example-chat-model-2', name: '示例服务商', enabled: true },
    ] }], main_group: '', current: null, modes: [{ id: 'order', name: '按顺序', note: '按顺序选用' }], templates: [], auto: [], models: [], candidates: [{ provider: 'example', model: 'candidate', name: '示例服务商' }] };
    await page.setBypassServiceWorker(true);
    await page.evaluateOnNewDocument(() => { window.WebSocket = class { constructor() { throw new Error('隔离测试禁止 WebSocket'); } }; });
    const blockedProbeMethods = [];
    let blockedOrigins = 0;
    await page.setRequestInterception(true);
    page.on('request', request => {
      const target = new URL(request.url());
      if ((target.protocol === 'http:' || target.protocol === 'https:') && target.origin !== new URL(base).origin) {
        blockedOrigins++; request.abort('blockedbyclient'); return;
      }
      if (outingMock && new URL(request.url()).pathname === '/api/world' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({settings: {outing: outingSetting}}) });
      } else if (outingMock && new URL(request.url()).pathname === '/api/world/settings' && request.method() === 'POST') {
        outingSetting = JSON.parse(request.postData()).outing; request.abort('failed');
      } else if (outingMock && new URL(request.url()).pathname === '/api/outings/go' && request.method() === 'POST') {
        outingGoCalls++; request.abort('failed');
      } else if (new URL(request.url()).pathname === '/api/ventures/needs' && request.method() === 'GET') {
        const items = needsEnabled ? [{ venture: 'fixture', id: 'need', title: '示例项目', what: '请确认文件版本', why: '等待确认', url: '' }] : [];
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ items }) });
      } else if (new URL(request.url()).pathname === '/api/pi/settings/asks' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [] }) });
      } else if (new URL(request.url()).pathname === '/api/outings' && request.method() === 'GET') {
        const records = [{ t: 1765000000, status: 'done', did: '查找并整理了几个关于语音同步和本地运行的详细资料', seen: [{ kind: 'learn', title: '示例资料', url: 'https://example.com/' }], learned: [{ claim: '画面和声音需要同步。', sources: ['https://example.com/', 'https://example.org/'] }] }];
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ records, running: false, today: 2, per_day: 12 }) });
      } else if (new URL(request.url()).pathname === '/api/evals' && request.method() === 'GET') {
        const evolve = { week: { valid: 0 }, status: {}, count: 1,
          cases: [{ title: '处理预算文件前先确认最新版本', problem: '之前使用了过期的预算文件。', source: 'self', runs: 1, last_passed: false, created: 1765000000 }],
          changes: [{ id: 'ui-fixture-lesson', kind: 'lesson', content: '整理信息时先区分事实和推测，检查来源与时间，再把不确定的地方明确写出来。', why: '之前把没有核实的信息当成了事实。', at: 1765000000 }] };
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ suite: { count: 0 }, status: { running: false }, reports: [], evolve }) });
      } else if (new URL(request.url()).pathname === '/api/self_repair' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ running: false, items: [{ id: 'ui-fixture-repair', status: 'proposed', problem: '修复窄屏下较长的模型名称显示不完整，并保证更多界面信息能够清楚阅读。', answer: '已调整布局并运行检查。', t: 1765000000, source: 'him', files: ['example.js'], tests: '25 passed' }] }) });
      } else if (new URL(request.url()).pathname === '/api/self_repair/ui-fixture-repair' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ patch: '+ ' + 'long-code-'.repeat(100) }) });
      } else if (new URL(request.url()).pathname === '/api/checkup' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ at: 1765000000, overall: 'warn', label: '要注意', counts: { warn: 1 }, tasks: 12, items: [
          { key: 'long', title: '模型等不到回答', status: 'warn', label: '要注意', value: '12 次（其中 3 次需要再检查）', detail: '模拟的检测结果', why: '测试说明能否展开' },
          { key: 'idle', title: '记忆放进对话', status: 'idle', label: '数据太少', value: '还没有记忆', detail: '', why: '模拟说明' },
        ] }) });
      } else if (new URL(request.url()).pathname === '/api/pi' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(accountFixture) });
      } else if (new URL(request.url()).pathname === '/api/model_groups' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(emptyAudit ? {...groupFixture, groups: [], candidates: []} : groupFixture) });
      } else if (new URL(request.url()).pathname === '/api/memories' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ memories: emptyAudit ? [] : [sampleMemory], keeper: {} }) });
      } else if (new URL(request.url()).pathname === '/api/chats' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ current: 'fixture-chat', chats: [{ id: 'fixture-chat', title: '测试用的历史对话', updated: 1765000000 }] }) });
      } else if (new URL(request.url()).pathname === '/api/history' && request.method() === 'GET') {
        const answer = '| 项目详细名称ProjectNameExtremelyLong | 负责人员名单LongOwnerName | 目前实际状态VeryLongStatus | 计划开始日期LongStartDate | 计划完成日期LongEndDate | 项目预算额度LongBudget | 说明 |\n| --- | --- | --- | --- | --- | --- | --- |\n| 示例 | 远黛 | 进行中 | 今天 | 明天 | 预算 | 一条说明 |\n\n```text\n' + 'x'.repeat(400) + '\n```';
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ chat_id: 'fixture-chat', messages: [{ role: 'assistant', content: answer }], share_last: 0 }) });
      } else if (new URL(request.url()).pathname === '/api/network/check' && request.method() === 'POST') {
        const result = { mode: 'auto', manual: '', proxy: 'http://127.0.0.1:7890', source: '模拟代理', sites: [
          { name: 'GitHub', direct: null, proxy: 420, route: 'proxy' },
          { name: '示例很长的网站名称example-provider-service', direct: 234, proxy: null, route: 'proxy' },
        ] };
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(result) });
      } else if (new URL(request.url()).pathname === '/api/models/all' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(modelFixture) });
      } else if (new URL(request.url()).pathname === '/api/models/favorites' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ favorites: fixtureFavorites }) });
      } else if (new URL(request.url()).pathname === '/api/models/favorite' && request.method() === 'POST') {
        favoriteRequests++;
        const data = JSON.parse(request.postData());
        fixtureFavorites = fixtureFavorites.filter(f => f.provider !== data.provider || f.model !== data.model);
        if (data.on) fixtureFavorites.push({ provider: data.provider, model: data.model });
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ favorites: fixtureFavorites }) });
      } else if (new URL(request.url()).pathname === '/api/switch' && request.method() === 'POST') {
        switchRequests++;
        request.respond({ status: 400, contentType: 'application/json', body: JSON.stringify({ error: '模拟：不实际切换模型' }) });
      } else if (new URL(request.url()).pathname === '/api/tasks/overview' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ running: emptyAudit ? [] : [sampleTask], unfinished: [], done: [], done_total: 0 }) });
      } else if (new URL(request.url()).pathname === '/api/tasks/ui-fixture-task' && request.method() === 'GET') {
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ events: [{ type: 'finish', data: { answer: '已整理资料。' } }], sequence_problems: [] }) });
      } else if (new URL(request.url()).pathname === '/api/ventures/board' && request.method() === 'GET') {
        const row = { id: 'fixture', title: '示例项目标题需要在窄屏清晰显示', status: 'waiting', status_text: '等你处理', waiting: [{ what: '确认版本' }], doing: { t: 1765000000, summary: '说明很长，'.repeat(30), next: '下一步' }, day: 4, incomes: [], income_total: 0, his_minutes_month: 0, work_days: 0, stop_days: 30 };
        request.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({ month: '2026-12', running_id: '', totals: { income: 0, expense: 0, his_minutes: 0 }, rows: emptyAudit ? [] : [row] }) });
      } else if (!['GET', 'HEAD'].includes(request.method())) {
        if (target.pathname === '/__ui_audit_unmatched_write') blockedProbeMethods.push(request.method());
        request.abort('blockedbyclient');
      } else request.continue();
    });
    if (interactionAudit) {
      await page.evaluateOnNewDocument(() => {
        window.layoutErrors = [];
        window.addEventListener('error', event => {
          if (event.message?.includes('ResizeObserver')) window.layoutErrors.push(`${document.body?.dataset.view}: ${event.message}`);
        });
        localStorage.setItem('yuandai-chrome', 'hover');
        localStorage.setItem('yuandai-intro', '1');
        sessionStorage.removeItem('flow-arrived');
      });
    }
    await page.goto(base, { waitUntil: interactionAudit ? 'domcontentloaded' : 'networkidle2' });
    const originsBeforeProbe = blockedOrigins;
    await page.evaluate(async () => {
      for (const method of ['POST', 'PUT', 'PATCH', 'DELETE']) {
        try { await fetch('/__ui_audit_unmatched_write', {method}); } catch (_) { /* 预期被拦截 */ }
      }
      try { await fetch('https://example.invalid/__ui_audit_probe'); } catch (_) { /* 预期被拦截 */ }
    });
    assert.deepEqual(blockedProbeMethods, ['POST','PUT','PATCH','DELETE'], '未匹配的写请求没有被浏览器拦截');
    assert.equal(blockedOrigins, originsBeforeProbe + 1, '跨源请求没有被浏览器拦截');
    if (interactionAudit) {
      const { auditWriteInteractions } = await import('./settings_write_interactions.mjs');
      const writeIssues = await auditWriteInteractions(page, width);
      console.log(`${width}px：写操作交互 ${writeIssues.length} 项异常`, writeIssues);
      const { auditInteractions } = await import('./ui_interactions.mjs');
      const issues = await auditInteractions(page, width);
      console.log(`${width}px：${issues.length} 项异常`, issues);
      if (writeIssues.length || issues.length) process.exitCode = 1;
      await page.reload({ waitUntil: 'domcontentloaded' });
      await page.waitForFunction(() => typeof state !== 'undefined' && state && state.settings && Array.isArray(state.providers), { timeout: 20000 });
      const { auditStatusCopy } = await import('./status_copy.mjs');
      const copyIssues = await auditStatusCopy(page, width);
      console.log(`${width}px：状态文案 ${copyIssues.length} 项异常`, copyIssues);
      if (copyIssues.length) process.exitCode = 1;
      await auditDisabledPaginationContrast(page, width);
      console.log(`${width}px：交互审计完成，继续执行视觉断言`);
    }
    await new Promise(r => setTimeout(r, 2000)); // 启动阶段可能重载一次
    if (process.env.UI_AUDIT_SCAN === '1') {
      // 扫描环境不一定安装中文系统字体；仅对盘点截图注入现有的本机字体包，不改变产品字体。
      const fontRoot = '/tmp/uisnap/node_modules/@fontsource/noto-sans-sc';
      let auditFont = 'system';
      try {
        let css = '';
        for (const weight of [400, 600]) {
          const source = await fs.readFile(`${fontRoot}/${weight}.css`, 'utf8');
          const blocks = source.match(/@font-face\s*\{[^}]+\}/g) || [];
          for (const block of blocks) {
            const file = block.match(/url\(\.\/files\/([^)]*\.woff2)\)/)?.[1];
            if (!file) continue;
            const bytes = await fs.readFile(`${fontRoot}/files/${file}`);
            css += block.replace(/src:[^;]+;/, `src: url(data:font/woff2;base64,${bytes.toString('base64')}) format('woff2');`);
          }
        }
        await page.addStyleTag({content: css});
        await page.evaluate(() => document.fonts.ready);
        auditFont = 'Noto Sans SC (audit only)';
      } catch (_) { /* 无本机字体包时保留系统字体，记录局限 */ }
      await page.evaluate(() => { document.querySelector('#welcome').hidden = true; }); // 模拟已配置用户
      const dir = `screenshots/ui-inventory-${Date.now()}-${width}`;
      await fs.mkdir(dir, { recursive: true });
      const targets = [
        {view: 'chat', mode: 'chat'}, {view: 'chat', mode: 'her'},
        ...['memory', 'tasks', 'room'].map(view => ({view})),
        ...await page.evaluate(() => [...document.querySelectorAll('.set-tab')].map(x => ({view: 'settings', tab: x.dataset.tab}))),
      ];
      const inventory = [];
      for (const target of targets) {
        await page.evaluate(({view, tab, mode}) => { showView(view, tab); if (mode) setMode(mode); }, target);
        await new Promise(r => setTimeout(r, 300));
        const name = target.tab || (target.mode ? `chat-${target.mode}` : target.view);
        const data = await page.evaluate(({view, tab, mode}) => {
          const active = document.querySelector(`#view-${view}`);
          const pane = tab ? active.querySelector(`.set-pane[data-pane="${tab}"]`) : active;
          const visible = e => !!(e.getClientRects().length) && getComputedStyle(e).visibility !== 'hidden';
          return {view, tab: tab || null, mode: mode || null, scrollHeight: active.scrollHeight, clientHeight: active.clientHeight,
            paneHeight: Math.round(pane.getBoundingClientRect().height),
            cards: [...pane.querySelectorAll('.card')].filter(visible).length,
            controls: [...pane.querySelectorAll('button, input, select, textarea')].filter(visible).length,
            headings: [...pane.querySelectorAll('h2, h3, h4')].filter(visible).map(x => x.textContent.trim().replace(/\s+/g, ' ').slice(0, 120))};
        }, target);
        inventory.push(data);
        await page.screenshot({path: `${dir}/${name}-top.png`});
        if (target.view === 'memory') {
          await page.evaluate(() => { document.querySelector('#mem-listview').open = true; });
          await new Promise(r => setTimeout(r, 150));
          await page.screenshot({path: `${dir}/memory-list.png`});
          await page.evaluate(() => { document.querySelector('#mem-listview').open = false; });
        }
        if (data.scrollHeight > data.clientHeight + 10) {
          await page.evaluate(view => { const e = document.querySelector(`#view-${view}`); e.scrollTop = e.scrollHeight; }, target.view);
          await page.screenshot({path: `${dir}/${name}-bottom.png`});
        }
      }
      await fs.writeFile(`${dir}/inventory.json`, JSON.stringify({auditFont, fixture: emptyAudit ? 'empty memory/tasks/groups' : 'populated', inventory}, null, 2));
      console.log(`界面盘点 ${width}px: ${dir}（字体：${auditFont}；${emptyAudit ? '部分空状态' : '模拟数据'}）\n${JSON.stringify(inventory)}`);
      emptyAudit = false;
      await page.reload({ waitUntil: 'domcontentloaded' });
      await page.waitForFunction(() => typeof state !== 'undefined' && state && state.settings && Array.isArray(state.providers), { timeout: 20000 });
      await page.evaluate(() => { document.querySelector('#welcome').hidden = true; showView('settings'); showSettingsTab('cloud'); });
      console.log(`${width}px：界面盘点完成，继续执行视觉断言`);
    }
    const fonts = await page.evaluate(async () => (await document.fonts.load('400 16px "YD Serif"', '守夜')).length);
    assert.ok(fonts > 0, '中文衬线字体 400 字重没有注册');
    const thoughtState = await page.evaluate(() => {
      const row = document.createElement('div'), steps = document.createElement('div');
      row.append(steps); document.body.append(row);
      const turn = {row, steps, tools: {}};
      try {
        addReasoning(turn, '先想');
        const first = turn.reasoning.d, initiallyClosed = !first.open;
        addReasoning(turn, '再想');
        const stillClosed = !first.open && first.querySelector('.r-body').textContent === '先想再想';
        endReasoning(turn, {chars: 4, seconds: 2});
        const finishedClosed = !first.open && first.querySelector('summary').textContent.includes('思考过程');
        addReasoning(turn, '下一段');
        const second = turn.reasoning.d, nextClosed = !second.open;
        second.querySelector('summary').click();
        addReasoning(turn, '继续');
        const opened = second.open && second.querySelector('.r-body').textContent === '下一段继续';
        handleEvent(turn, {type: 'done', ok: true, answer: '模拟回答'});
        const keptOpen = second.open, firstStillClosed = !first.open;
        second.querySelector('summary').click();
        return {initiallyClosed, stillClosed, finishedClosed, nextClosed, opened, keptOpen, firstStillClosed, canClose: !second.open};
      } finally { row.remove(); }
    });
    assert.deepEqual(thoughtState, {initiallyClosed: true, stillClosed: true, finishedClosed: true, nextClosed: true, opened: true, keptOpen: true, firstStillClosed: true, canClose: true}, '思考过程的默认或手动折叠状态不正确');
    const localThoughtState = await page.evaluate(() => {
      const feed = document.createElement('div'); feed.className = 'bd-feed'; feed.style.width = '260px'; document.body.append(feed);
      const item = {id:'fixture-one',title:'模拟任务',think:'逐步思考'.repeat(500),out:'模拟输出',n_out:1};
      const detail = () => feed.querySelector('details.fd-think');
      try {
        renderFeed(feed,{recent:[],feed:item});
        const closed = !detail().open && detail().querySelector('summary').textContent.includes('进行中') && feed.textContent.includes('模拟输出');
        detail().open = true; const body = detail().querySelector('.fd-think-body'); body.scrollTop = 45;
        const previousScroll = body.scrollTop; detail().querySelector('summary').focus();
        renderFeed(feed,{recent:[],feed:{...item,think:item.think+'新内容'}});
        const continued = detail().open && detail().querySelector('.fd-think-body').textContent.endsWith('新内容') && detail().querySelector('.fd-think-body').scrollTop === previousScroll && document.activeElement === detail().querySelector('summary');
        renderFeed(feed,{recent:[{...item,done:true}],feed:null});
        const finished = detail().open && !detail().querySelector('summary').textContent.includes('进行中') && detail().querySelector('.fd-think-body').textContent === item.think;
        detail().open = false; renderFeed(feed,{recent:[item],feed:{...item,id:'fixture-two'}});
        const nextClosed = [...feed.querySelectorAll('details.fd-think')].every(e => !e.open);
        return {closed,continued,finished,nextClosed};
      } finally { feed.remove(); }
    });
    assert.deepEqual(localThoughtState, {closed:true,continued:true,finished:true,nextClosed:true}, '本地模型过程的思考折叠、刷新或焦点异常');
    assert.ok(await page.evaluate(() => window.yuandaiRoomReady), '首张房间图未能绘制');
    if (!await page.$('body[data-view=settings]')) await page.click('.nav[data-view="settings"]');
    await page.waitForFunction(() => !document.querySelector('.views').getAnimations().some(a => a.playState === 'running'), {timeout:5000});
    // 旧版用顶栏预留宽度推断可点性；直接检查 Windows 无边框、更新与长模型名同时出现的命中区。
    const headerFits = await page.evaluate(async () => {
      const controls = ['#winctl', '#win-drag', '#update-pill'].map(s => document.querySelector(s));
      const hidden = controls.map(e => e.hidden), label = document.querySelector('#switch-label'), saved = label.textContent;
      try {
        document.body.classList.add('frameless');
        controls.forEach(e => { e.hidden = false; });
        label.textContent = '模型与服务名称'.repeat(20);
        showView('chat'); setMode('chat');
        await Promise.all(document.querySelector('.views').getAnimations().map(a => a.finished));
        const buttons = [...document.querySelectorAll('#switch-btn, #update-pill, #winctl button, .nav-list button')];
        const misses = buttons.flatMap(b => {
          const r = b.getBoundingClientRect();
          const hit = document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
          return r.width > 0 && r.left >= 0 && r.right <= innerWidth && b.contains(hit) ? [] :
            [{button:b.id || b.dataset.view || b.dataset.win, hit:hit?.id || hit?.className, rect:r.toJSON()}];
        });
        const banner = document.querySelector('#stale-banner');
        const hiddenBefore = banner.hidden;
        banner.hidden = false;
        for (const b of document.querySelectorAll('#update-pill, #winctl button, #stale-close')) {
          const r = b.getBoundingClientRect();
          if (!b.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2))) misses.push({covered:b.id || b.dataset.win});
        }
        banner.hidden = hiddenBefore;
        return misses;
      } finally {
        document.body.classList.remove('frameless');
        controls.forEach((e,i) => { e.hidden = hidden[i]; });
        label.textContent = saved;
        showView('settings','model');
      }
    });
    assert.deepEqual(headerFits, [], '窗口按钮、模型切换、更新或功能栏不可点击');
    const dockFits = () => page.evaluate(() => {
      const rect = selector => document.querySelector(selector).getBoundingClientRect();
      const rail = rect('.nav-list'), view = rect('.view.active'), sheet = rect('#flow-dock');
      const paper = rect('#flow-dock > .views');
      const edge = innerWidth <= 760 ? 12 : 16;
      const left = document.body.classList.contains('letter-left');
      return paper.left === sheet.left && paper.right === sheet.right && Math.abs((left ? sheet.left : innerWidth - sheet.right) - edge) < 1 &&
        rail.left >= sheet.left && rail.right <= sheet.right && (left ? rail.right <= view.left : view.right <= rail.left) &&
        [...document.querySelectorAll('.nav-list button')].every(b => {
          const r = b.getBoundingClientRect(); return b.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2));
        });
    });
    for (let i=0; i<2; i++) {
      assert.ok(await dockFits(), '功能栏必须在玻璃内、正文外，所有按钮可点');
      const before = await page.$eval('body', b => b.classList.contains('letter-left'));
      await page.click('#dock-side');
      // 窄屏面板占满宽度，换边时只有功能栏在移动。等全部换边动画完成再测终点命中。
      await page.waitForFunction(left => document.body.classList.contains('letter-left') !== left && !document.getAnimations().some(a => a.id === 'cross' && a.playState === 'running'), {timeout:5000}, before);
    }
    assert.ok(await page.evaluate(() => {
      const panes = [...document.querySelectorAll('#view-settings .set-pane')];
      return panes.length > 10 && panes.every(pane => pane.parentElement === panes[0].parentElement);
    }), '设置子页意外嵌套，切换时可能不可见');
    const settingsHeader = await page.evaluate(() => {
      const head = document.querySelector('#view-settings .page-head'), title = head.querySelector('h2'), line = document.querySelector('#update-card');
      const state = document.querySelector('#update-state'), status = document.querySelector('#update-action-status');
      const controls = ['update-now','update-action-check','update-action-reviewed'].map(id => document.getElementById(id));
      const saved = {state:state.textContent, status:status.textContent, hidden:controls.map(e => e.hidden)};
      try {
        state.textContent = '当前版本 v1.2.3'; status.textContent = '';
        const a = title.getBoundingClientRect(), b = line.getBoundingClientRect();
        const compact = innerWidth <= 760 || (Math.abs(a.top - b.top) < 8 && b.left >= a.right);
        state.textContent = '很长的版本状态'.repeat(30); status.textContent = '更新结果未确认，请核对。'.repeat(10);
        controls.forEach(e => {e.hidden = false;});
        const r = head.getBoundingClientRect(), close = document.querySelector('#panel-close').getBoundingClientRect();
        const inside = [title,line,...controls,state,status].every(el => {
          const x = el.getBoundingClientRect(); return x.left >= r.left - 1 && x.right <= r.right + 1 && x.bottom <= r.bottom + 1 && el.scrollWidth <= el.clientWidth + 1;
        });
        const titleRect = title.getBoundingClientRect();
        const clearClose = titleRect.right <= close.left || titleRect.top >= close.bottom || titleRect.bottom <= close.top;
        return {compact, inside, clearClose};
      } finally { state.textContent = saved.state; status.textContent = saved.status; controls.forEach((e,i) => {e.hidden = saved.hidden[i];}); }
    });
    assert.deepEqual(settingsHeader, {compact:true,inside:true,clearClose:true}, '设置头部挤压、溢出或遮挡更新状态');
    const settingsSizing = await page.evaluate(() => {
      const view = document.querySelector('#view-settings'), panel = document.querySelector('.views');
      const welcome = document.querySelector('#welcome'), savedWelcome = welcome.hidden;
      const details = document.querySelector('#avatar-card details'), savedOpen = details.open;
      const filler = document.createElement('div'); filler.style.height = '1200px';
      try {
        welcome.hidden = true; showSettingsTab('avatar'); details.open = false;
        const compactHeight = panel.getBoundingClientRect().height, initialContent = view.scrollHeight;
        const compact = Math.abs(compactHeight - (innerHeight - (innerWidth <= 760 ? 80 : 94))) < 1;
        details.open = true;
        const expanded = panel.getBoundingClientRect().height === compactHeight && view.scrollHeight >= initialContent && details.open;
        document.querySelector('#avatar-card').append(filler);
        view.scrollTop = view.scrollHeight;
        const panelRect = panel.getBoundingClientRect(), target = filler.getBoundingClientRect(), viewRect = view.getBoundingClientRect();
        const bounded = panelRect.bottom === innerHeight - (innerWidth <= 760 ? 12 : 16);
        const reachable = view.scrollTop > 0 && target.bottom <= viewRect.bottom + 1 && target.bottom > viewRect.top;
        return {compact,expanded,bounded,reachable};
      } finally { filler.remove(); details.open = savedOpen; welcome.hidden = savedWelcome; showSettingsTab('model'); }
    });
    assert.deepEqual(settingsSizing, {compact:true,expanded:true,bounded:true,reachable:true}, '设置面板高度不稳或长内容无法滚动');
    if (width >= 980) {
      const panelWidth = await page.$eval('.views', el => el.getBoundingClientRect().width);
      assert.equal(panelWidth, 632, '设置面板应匹配流光宽度');
    }
    if (width > 760) {
      const stickyTabs = await page.evaluate(() => {
        const view = document.querySelector('#view-settings');
        const tabs = document.querySelector('#set-tabs');
        const filler = document.createElement('div'); filler.style.height = '1400px';
        showSettingsTab('model'); showModelSummary(true); document.querySelector('.set-pane.active').append(filler);
        try {
          view.scrollTop = view.scrollHeight;
          const bar = tabs.getBoundingClientRect(), parent = view.getBoundingClientRect();
          const button = tabs.querySelector('[data-tab="groups"]'), r = button.getBoundingClientRect();
          const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          return {scrolled:view.scrollTop > 0, visible:bar.top >= parent.top && bar.bottom <= parent.bottom,
            clickable:hit === button || button.contains(hit)};
        } finally { filler.remove(); view.scrollTop = 0; }
      });
      assert.deepEqual(stickyTabs, {scrolled:true,visible:true,clickable:true}, '长设置页的子页导航没有保持可用');
    }
    const motionChoices = await page.evaluate(() => {
      const prior = document.querySelector('.set-tab.active')?.dataset.tab || 'model';
      showSettingsTab('room-display');
      const group = document.querySelector('#view-settings .theme-pick:has(input[name="ui-motion"])');
      const labels = [...group.querySelectorAll('.theme-opt')];
      const selected = labels.find(label => label.querySelector('input:checked'));
      const unselected = labels.find(label => label !== selected);
      const style = getComputedStyle(labels[0]), selectedStyle = getComputedStyle(selected), unselectedStyle = getComputedStyle(unselected);
      const groupRect = group.getBoundingClientRect();
      const fits = labels.every(label => {
        const rect = label.getBoundingClientRect();
        return rect.left >= groupRect.left - 1 && rect.right <= groupRect.right + 1 &&
          rect.top >= groupRect.top - 1 && rect.bottom <= groupRect.bottom + 1 && rect.height >= 36;
      });
      const result = {
        count: labels.length,
        role: group.getAttribute('role'),
        display: style.display,
        border: style.borderTopWidth,
        radius: style.borderRadius,
        minHeight: parseFloat(style.minHeight),
        selectedBackground: selectedStyle.backgroundColor,
        selectedColor: selectedStyle.color,
        unselectedColor: unselectedStyle.color,
        selectedVisible: selectedStyle.backgroundColor !== 'rgba(0, 0, 0, 0)' && selectedStyle.color !== unselectedStyle.color,
        radios: labels.every(label => label.querySelector('input[type="radio"]')),
        fits,
      };
      showSettingsTab(prior);
      return result;
    });
    assert.deepEqual(motionChoices, {
      count: 3, role: 'radiogroup', display: 'flex', border: '0px', radius: '16px', minHeight: 36,
      selectedBackground: motionChoices.selectedBackground,
      selectedColor: motionChoices.selectedColor,
      unselectedColor: motionChoices.unselectedColor,
      selectedVisible: true, radios: true, fits: true,
    }, '输入框动效选择条未保持 v8 紧凑视觉、单选语义或窄屏边界');
    const sheetSizing = await page.evaluate(() => {
      const oldView = document.body.dataset.view, active = document.querySelector('.view.active'), panel = document.querySelector('.views');
      const sky = document.querySelector('#mem-sky'), skyState = sky.dataset.open, result = {};
      try {
        sky.dataset.open = '0';
        for (const name of ['tasks', 'room', 'memory']) {
          const view = document.querySelector(`#view-${name}`), page = view.querySelector('.page');
          const children = [...page.children], displays = children.map(e => e.style.display);
          const filler = document.createElement('div'); filler.style.height = '80px'; page.append(filler);
          try {
            children.forEach(e => { e.style.display = 'none'; });
            document.querySelectorAll('.view').forEach(e => e.classList.toggle('active', e === view));
            document.body.dataset.view = name;
            const shortHeight = panel.getBoundingClientRect().height;
            const compact = shortHeight === innerHeight - (innerWidth <= 760 ? 80 : 94);
            filler.style.height = '1400px'; view.scrollTop = view.scrollHeight;
            const bounds = view.getBoundingClientRect(), bottom = filler.getBoundingClientRect().bottom;
            const bounded = panel.getBoundingClientRect().height === shortHeight && panel.getBoundingClientRect().bottom === innerHeight - (innerWidth <= 760 ? 12 : 16);
            result[name] = compact && bounded && view.scrollTop > 0 && bottom <= bounds.bottom + 1 && bottom > bounds.top;
          } finally { filler.remove(); children.forEach((e,i) => { e.style.display = displays[i]; }); view.scrollTop = 0; }
        }
      } finally { sky.dataset.open = skyState; document.body.dataset.view = oldView; document.querySelectorAll('.view').forEach(e => e.classList.toggle('active', e === active)); }
      return result;
    });
    assert.deepEqual(sheetSizing, {tasks:true,room:true,memory:true}, '任务、房间或记忆面板的固定边距、长内容滚动异常');
    const modelLayout = await page.evaluate(() => {
      showSettingsTab('model'); showModelSummary(true);
      const pane = document.querySelector('.set-pane[data-pane="model"]');
      const cards = [...pane.querySelectorAll(':scope > .card')];
      const fold = document.querySelector('#local-fold'), previousOpen = fold.open;
      const sample = document.createElement('button'); sample.type = 'button'; sample.className = 'provider';
      const text = document.createElement('b'); text.textContent = '自定义模型服务名称'.repeat(12); sample.append(text);
      document.querySelector('#providers-custom').append(sample);
      try {
        fold.open = true;
        const bounds = pane.getBoundingClientRect();
        const rects = cards.map(card => card.getBoundingClientRect());
        const inside = rects.every(r => r.left >= bounds.left - 1 && r.right <= bounds.right + 1);
        const gridColumns = getComputedStyle(pane).gridTemplateColumns.split(' ').length;
        const labelFits = sample.getBoundingClientRect().right <= cards[0].getBoundingClientRect().right + 1 && sample.scrollWidth <= sample.clientWidth + 1;
        const localVisible = document.querySelector('#scan-local').getClientRects().length > 0;
        return {inside, gridColumns, width: bounds.width, labelFits, localVisible};
      } finally { sample.remove(); fold.open = previousOpen; }
    });
    assert.ok(modelLayout.inside && modelLayout.labelFits && modelLayout.localVisible, '模型设置或长服务名称发生遮挡');
    assert.equal(modelLayout.gridColumns, modelLayout.width >= 706 ? 2 : 1, '模型设置未按面板宽度排列');
    if (width <= 600) {
      const categoriesVisible = await page.evaluate(() => {
        const bar = document.querySelector('#set-groups').getBoundingClientRect();
        return [...document.querySelectorAll('#set-groups .set-group')].every(button => {
          const r = button.getBoundingClientRect();
          return r.left >= bar.left - 1 && r.right <= bar.right + 1 && r.top >= bar.top - 1 && r.bottom <= bar.bottom + 1 && button.scrollWidth <= button.clientWidth + 1;
        });
      });
      assert.ok(categoriesVisible, '手机端设置大类未同时完整显示');
      const blockedGroups = await page.evaluate(async () => {
        const view = document.querySelector('#view-settings');
        view.scrollTop = view.scrollHeight;
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        const blocked = [];
        for (const button of document.querySelectorAll('#set-groups .set-group')) {
          const r = button.getBoundingClientRect();
          const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          if (!button.contains(hit)) blocked.push({group:button.dataset.group, hit:hit?.id || hit?.className, x:r.x, y:r.y});
        }
        view.scrollTop = 0;
        return blocked;
      });
      assert.deepEqual(blockedGroups, [], '滚动后设置分类被关闭按钮或其他元素遮挡');
      const navigationFits = await page.evaluate(() => {
        return [...document.querySelectorAll('#set-groups .set-group')].map(group => {
          group.click();
          const groups = document.querySelector('#set-groups');
          const selected = groups.querySelector('.set-group.active');
          const groupPill = groups.classList.contains('has-pill') &&
            parseFloat(groups.style.getPropertyValue('--sgrp-y')) === selected.offsetTop &&
            parseFloat(groups.style.getPropertyValue('--sgrp-h')) === selected.offsetHeight;
          const tabs = document.querySelector('#set-tabs');
          if (tabs.hidden) return {group: group.dataset.group, groupPill, fit: true, tabPills: true};
          const bar = tabs.getBoundingClientRect();
          const visibleTabs = [...tabs.querySelectorAll('.set-tab:not([hidden])')];
          const fit = visibleTabs.every(button => {
            const r = button.getBoundingClientRect();
            return r.left >= bar.left - 1 && r.right <= bar.right + 1 && r.top >= bar.top - 1 && r.bottom <= bar.bottom + 1;
          });
          const tabPills = visibleTabs.every(button => {
            button.click();
            return parseFloat(tabs.style.getPropertyValue('--stab-y')) === button.offsetTop + button.offsetHeight - 2;
          });
          return {group: group.dataset.group, groupPill, fit, tabPills};
        });
      });
      assert.ok(navigationFits.every(item => item.groupPill && item.fit && item.tabPills), `手机设置子页入口或选中指示条位置不正确: ${JSON.stringify(navigationFits)}`);
      // 本项遍历所有子页；不要让它改变后续用例假定的“首次打开分类”状态。
      await page.evaluate(() => { for (const group of Object.keys(lastTabOf)) delete lastTabOf[group]; });
    }
    await page.evaluate(() => document.querySelector('.set-group[data-group="account"]').click());
    const selectedVisible = await page.evaluate(() => {
      const bar = document.querySelector('#set-groups').getBoundingClientRect();
      const selected = document.querySelector('.set-group.active').getBoundingClientRect();
      return selected.left >= bar.left - 1 && selected.right <= bar.right + 1;
    });
    assert.ok(selectedVisible, '选中的设置分类被截断');
    await page.waitForFunction(() => piInfo && piInfo.key_builtin);
    const cloudLayout = await page.evaluate(() => {
      const email = document.querySelector('#pi-email').getBoundingClientRect();
      const password = document.querySelector('#pi-password').getBoundingClientRect();
      const pane = document.querySelector('#pi-card').getBoundingClientRect();
      return { sideBySide: Math.abs(email.top - password.top) < 2, fits: email.right <= pane.right && password.right <= pane.right, wide: pane.width >= 620 };
    });
    assert.ok(cloudLayout.fits, '云账号输入框超出卡片');
    if (cloudLayout.wide) assert.ok(cloudLayout.sideBySide, '桌面云账号输入框应并排');
    assert.equal(await page.$eval('#pi-key-how', el => el.open), false, '默认项目高级配置应初始收起');
    await page.focus('#pi-key');
    assert.notEqual(await page.evaluate(() => document.activeElement.id), 'pi-key', '收起的高级字段仍可聚焦');
    await page.focus('#pi-key-summary');
    await page.keyboard.press('Enter');
    assert.equal(await page.$eval('#pi-key-how', el => el.open), true, '键盘无法展开项目设置');
    await page.focus('#pi-key');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'pi-key', '展开后无法填写 Key');
    assert.ok(await page.$eval('#pi-custom-how', el => !el.hidden), '自定义项目说明没有显示');
    await page.evaluate(() => renderPI(piInfo));
    assert.equal(await page.$eval('#pi-key-how', el => el.open), true, '状态刷新关闭了正在查看的项目设置');
    const firstRun = await page.evaluate(() => {
      const saved = piInfo;
      piSetupInitialized = false;
      renderPI({ ...saved, key_builtin: false, key_saved: false });
      const ok = document.querySelector('#pi-key-how').open && !document.querySelector('#pi-default-how').hidden && document.querySelector('#pi-login').hidden;
      renderPI(saved);
      return ok;
    });
    assert.ok(firstRun, '没有 Key 时首次设置步骤不可见');
    await page.evaluate(() => document.querySelector('.set-group[data-group="abilities"]').click());
    await page.evaluate(() => showSettingsTab('skills'));
    assert.ok(await page.evaluate(() => {
      const bar = document.querySelector('#set-tabs').getBoundingClientRect();
      const tab = document.querySelector('.set-tab[data-tab="skills"]').getBoundingClientRect();
      return tab.left >= bar.left - 1 && tab.right <= bar.right + 1;
    }), '恢复设置子页时选中标签未完整显示');
    await page.evaluate(() => showSettingsTab('room-display'));
    assert.ok(await page.evaluate(() => document.querySelector('input[name="ui-composer"]').closest('.set-pane').classList.contains('active') && !!document.querySelector('input[name="ui-composer"]:checked')), '房间显示设置不可见或未加载');
    const roomChoices = await page.evaluate(() => ['ui-composer', 'ui-callsub'].map(name => {
      const options = [...document.querySelectorAll(`input[name="${name}"]`)].map(input => input.closest('label').getBoundingClientRect());
      const row = document.querySelector(`input[name="${name}"]`).closest('.theme-pick').getBoundingClientRect();
      return { sameRow: Math.abs(options[0].top - options[1].top) < 2, wide: row.width >= 392,
        fills: Math.abs(options[0].left - row.left) < 2 && Math.abs(options[1].right - row.right) < 2 };
    }));
    for (const row of roomChoices) if (row.wide) assert.ok(row.sameRow && row.fills, '房间显示双选项没有占满一行');
    const roomDisplay = await page.evaluate(() => {
      const pane = document.querySelector('.set-pane[data-pane="room-display"]');
      const options = [...pane.querySelectorAll('.theme-opt')];
      const fits = options.every(option => {
        const r = option.getBoundingClientRect();
        return [...option.querySelectorAll('input, b, small')].every(child => {
          const c = child.getBoundingClientRect();
          return c.left >= r.left - 1 && c.right <= r.right + 1 && c.top >= r.top - 1 && c.bottom <= r.bottom + 1 && child.scrollWidth <= child.clientWidth + 1;
        });
      });
      const original = immPref('reply');
      const composer = document.querySelector('#xi'), motion = composer.dataset.motion;
      try {
        const target = pane.querySelector('input[name="ui-reply"][value="fade"]');
        target.click();
        fillAppearance();
        const motions = [...pane.querySelectorAll('[name="ui-motion"]')].map(option => {
          option.click();
          return option.checked && lsGet('yuandai-motion') === option.value && composer.dataset.motion === option.value ? option.value : null;
        });
        return {fits, saved: immPref('reply') === 'fade' && target.checked, motions,
          groups: [...pane.querySelectorAll('[role="radiogroup"]')].map(group => group.getAttribute('aria-label'))};
      } finally {
        pane.querySelector(`[name="ui-motion"][value="${motion}"]`).click();
        lsSet(IMM.reply[0], original); fillAppearance(); applyImm();
      }
    });
    assert.deepEqual(roomDisplay, {fits:true, saved:true, motions:['dew','dawn','gravity'],
      groups:['输入框','对话框动效','回复字幕','通话字幕','顶栏和功能栏']}, '房间显示选项布局或保存异常');
    const voiceNavigation = await page.evaluate(async () => {
      showSettingsTab('voice-chat');
      const visible = el => !!el.getClientRects().length;
      const feedback = document.querySelector('#voice-settings-feedback');
      const wasHidden = feedback.hidden;
      feedback.hidden = false;
      const chat = visible(document.querySelector('#voice-card')) && visible(feedback) && !visible(document.querySelector('#voice-pick-card'));
      const original = api;
      try {
        api = async path => { if (path === '/api/voice/settings') throw Error('模拟失败'); return original(path); };
        await saveChatVoice('已保存');
        const error = visible(document.querySelector('#v-chat-result')) && document.querySelector('#v-chat-result').textContent.includes('未确认');
        const nearby = [['v-chat-voice','v-chat-result'], ['v-autoplay','v-autoplay-result'], ['v-start','v-start-result'], ['v-ready','v-ready-result'], ['v-turn-wait','v-turn-wait-result']]
          .every(([control, status]) => document.getElementById(control).closest('.field, .switch-line').contains(document.getElementById(status)));
        showSettingsTab('voice');
        const pick = visible(document.querySelector('#voice-pick-card')) && visible(feedback) && !visible(document.querySelector('#voice-card'));
        showSettingsTab('voice-stt');
        const recognition = visible(document.querySelector('#voice-stt-card')) && visible(document.querySelector('#v-stt')) && visible(document.querySelector('#v-stt-save')) && visible(feedback) && !visible(document.querySelector('#voice-card')) && !visible(document.querySelector('#voice-pick-card'));
        return {chat, error, nearby, pick, recognition};
      } finally {
        api = original; voiceOperationUncertain = false; voiceSettingsChecking = false; voiceSaveQueue = Promise.resolve();
        voiceSettingsControls(); feedback.hidden = wasHidden; document.querySelector('#v-chat-result').textContent = '';
      }
    });
    assert.deepEqual(voiceNavigation, {chat: true, error: true, nearby: true, pick: true, recognition: true}, '语音子页切换或操作反馈不可见');
    const sttDisclosure = await page.evaluate(() => {
      const saved = voiceInfo, select = document.querySelector('#v-stt'), original = select.value;
      try {
        voiceInfo = structuredClone(saved);
        const note = () => document.querySelector('#v-stt-note').textContent;
        select.value = 'local'; voiceInfo.local_stt = {ready:false, size_mb:240}; updateVoiceForm();
        const local = note().includes('云端') && note().includes('录音') && document.querySelector('#v-stt-local-text').textContent.includes('联网');
        voiceInfo.local_stt = {ready:true}; updateVoiceForm();
        const ready = document.querySelector('#v-stt-local-text').textContent.includes('取决于设备');
        select.value = 'siliconflow'; updateVoiceForm(); const cloud = note().includes('服务商') && note().includes('费用');
        select.value = 'custom'; updateVoiceForm(); const custom = note().includes('本机以外');
        return {local, ready, cloud, custom};
      } finally { voiceInfo = saved; select.value = original; updateVoiceForm(); }
    });
    assert.deepEqual(sttDisclosure, {local:true, ready:true, cloud:true, custom:true}, '语音识别隐私与准备状态提示不正确');
    const voiceLayout = await page.evaluate(() => {
      showSettingsTab('voice-chat');
      const grids = [...document.querySelectorAll('.voice-chat-grid')];
      const layouts = grids.map(grid => {
        const bounds = grid.getBoundingClientRect();
        return {width: bounds.width, columns: getComputedStyle(grid).gridTemplateColumns.split(' ').length,
          fits: [...grid.children].every(control => {
            const r = control.getBoundingClientRect();
            return r.left >= bounds.left - 1 && r.right <= bounds.right + 1 && control.scrollWidth <= control.clientWidth + 1;
          })};
      });
      const grouped = ['v-chat-voice', 'v-autoplay'].every(id => document.getElementById(id).closest('[data-voice-group]')?.dataset.voiceGroup === 'text') &&
        ['v-start', 'v-turn-wait', 'v-hangup', 'v-ready', 'v-note-test'].every(id => document.getElementById(id).closest('.voice-chat-group')?.getAttribute('aria-labelledby') === 'voice-call-heading');
      const wakeNearStart = document.querySelector('#v-start').closest('.field').contains(document.querySelector('#v-wake-hint'));
      const described = [['v-chat-voice','v-chat-voice-help'],['v-start','v-start-help'],['v-start','v-start-hint'],['v-start','v-wake-hint'],['v-turn-wait','v-turn-wait-hint'],['v-hangup','v-hangup-help'],['v-ready','v-ready-help']].every(([control,help]) => {
        const input = document.getElementById(control), note = document.getElementById(help);
        return input.getAttribute('aria-describedby').split(/\s+/).includes(help) && input.labels.length && note && !note.closest('label') && input.closest('.field').contains(note);
      });
      const callGrid = document.querySelector('[data-voice-group="call"]');
      const align = getComputedStyle(callGrid).gridTemplateColumns.split(' ').length < 2 ||
        Math.abs(document.querySelector('#v-start').getBoundingClientRect().top - document.querySelector('#v-turn-wait').getBoundingClientRect().top) < 2;
      return {layouts, grouped, wakeNearStart, described, align};
    });
    assert.ok(voiceLayout.layouts.length === 2 && voiceLayout.layouts.every(x => x.fits) && voiceLayout.grouped && voiceLayout.wakeNearStart && voiceLayout.described && voiceLayout.align, '语音设置分组、布局、说明或唤醒状态异常');
    for (const layout of voiceLayout.layouts) assert.equal(layout.columns, layout.width >= 644 ? 2 : 1, '语音设置未按面板实际宽度排列');
    const voicePrivacy = await page.evaluate(() => {
      const original = voiceInfo, start = document.querySelector('#v-start'), originalMode = start.value;
      try {
        voiceInfo = {...original, settings: {...original.settings, stt:'local'}};
        start.value = 'always'; updateStartHints();
        const local = document.querySelector('#v-start-hint').textContent.includes('硅基流动') && document.querySelector('#v-start-hint').textContent.includes('费用');
        voiceInfo.settings = {...voiceInfo.settings, stt:'siliconflow'}; updateStartHints();
        const cloud = document.querySelector('#v-start-hint').textContent.includes('所选识别服务') && document.querySelector('#v-start-hint').textContent.includes('费用');
        start.value = 'hotkey'; updateStartHints();
        const hotkey = !document.querySelector('#v-start-hint').textContent.includes('一直在线时');
        return {local, cloud, hotkey};
      } finally { voiceInfo = original; start.value = originalMode; updateStartHints(); }
    });
    assert.deepEqual(voicePrivacy, {local:true, cloud:true, hotkey:true}, '一直在线时的语音识别隐私提示不正确');
    const voiceCopy = await page.evaluate(() => {
      const help = document.querySelector('#v-start-help').textContent;
      const clone = document.querySelector('#vc-box > p').textContent;
      return help.includes('房间') && help.includes('空格') && document.querySelector('#v-start-hint').textContent.includes('窗口收起来') && clone.includes('上传至硅基流动') && clone.includes('授权') && clone.includes('25 秒');
    });
    assert.ok(voiceCopy, '语音快捷键使用范围或录音上传说明不清楚');
    const voiceFeedback = await page.evaluate(async () => {
      const original = queueVoiceSettings;
      try {
        queueVoiceSettings = async () => ({});
        showSettingsTab('voice-chat');
        for (const id of ['v-autoplay', 'v-ready', 'v-turn-wait']) document.getElementById(id).dispatchEvent(new Event('change', {bubbles:true}));
        await new Promise(r => setTimeout(r, 0));
        return ['v-autoplay-result', 'v-ready-result', 'v-turn-wait-result'].every(id => document.getElementById(id).textContent.trim());
      } finally {
        queueVoiceSettings = original;
        for (const id of ['v-autoplay-result', 'v-ready-result', 'v-turn-wait-result']) document.getElementById(id).textContent = '';
      }
    });
    assert.ok(voiceFeedback, '语音设置保存反馈没有显示在对应控件旁');
    await page.evaluate(() => document.querySelector('.set-tab[data-tab="paint"]').click());
    assert.ok(await page.evaluate(() => document.querySelector('#paint-card').closest('.set-pane').classList.contains('active') && !document.querySelector('.set-pane[data-pane="perm"]').classList.contains('active')), '图像生成与文件权限没有分开');
    assert.ok(await page.evaluate(() => {
      const hint = document.querySelector('#paint-card > p.hint:not([id])');
      return !!hint && !!hint.getClientRects().length && hint.textContent.includes('可能切换到魔搭') && hint.textContent.includes('描述也会发送给另一家') && hint.textContent.includes('不会切换');
    }), '重要说明被自动折叠或隐藏');
    const paintSafety = await page.evaluate(async () => {
      const old = { api, prompt: document.querySelector('#paint-prompt').value, size: document.querySelector('#paint-size').value, baseline: paintPromptBaseline };
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      const fixture = { ready: true, services: [{ id: 'first', name: '模拟一', key_url: 'https://example.invalid', has_key: true }, { id: 'second', name: '模拟二', key_url: 'https://example.invalid', has_key: false }] };
      let delayRead = false;
      api = (path, body, ...args) => path === '/api/paint' ? (delayRead ? new Promise(resolve => pending.push({ resolve, path })) : Promise.resolve(fixture)) : ['/api/paint/key', '/api/paint/test'].includes(path) ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject, path }); }) : old.api(path, body, ...args);
      const input = id => document.querySelector(`#paint-services input[data-service="${id}"]`);
      const save = id => document.querySelector(`#paint-services .paint-key-save[data-service="${id}"]`);
      const edit = (el, text) => { el.value = text; el.dispatchEvent(new Event('input', { bubbles: true })); };
      try {
        paintDrafts.clear(); paintUncertain.clear(); paintNotices.clear(); paintKeyPending = false; paintTestPending = false; paintTestUncertain = false; showPaint(fixture);
        const serviceLayout = (() => {
          const container = document.querySelector('#paint-services'), cards = [...container.children];
          const bounds = container.getBoundingClientRect(), positions = cards.map(card => card.getBoundingClientRect());
          return {fits: cards.every(card => card.scrollWidth <= card.clientWidth + 1),
            columns: getComputedStyle(container).gridTemplateColumns.split(' ').length, width: bounds.width,
            visibleStatus: document.querySelector('#paint-status').textContent.includes('试画确认'),
            sameRow: Math.abs(positions[0].top - positions[1].top) < 2};
        })();
        edit(input('first'), 'mock-first'); edit(input('second'), 'mock-second'); input('first').focus(); input('first').setSelectionRange(2, 2); showPaint(fixture);
        const rerender = input('first').value === 'mock-first' && input('second').value === 'mock-second' && document.activeElement === input('first') && input('first').selectionStart === 2 && uiPrefsReloadBlocked();
        delayRead = true; const stale = loadPaint(); await tick(); delayRead = false;
        save('first').click(); await tick(); save('second').click(); edit(input('first'), 'new-first');
        const locked = calls.length === 1 && calls[0].body.api_key === 'mock-first' && save('second').disabled && document.querySelector('#paint-test').disabled;
        pending.shift().resolve({ ready: false, services: [] }); await stale;
        pending.shift().resolve(fixture); await tick();
        const retained = input('first').value === 'new-first' && input('second').value === 'mock-second' && document.querySelector('#paint-services').textContent.includes('当前编辑尚未保存');
        save('first').click(); await tick(); pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertainKey = paintUncertain.has('first') && input('first').value === 'new-first' && save('first').disabled;
        input('first').closest('.field').querySelector('button:not(.paint-key-save)').click();
        const reviewedKey = !paintUncertain.has('first') && !save('first').disabled && input('first').value === 'new-first';
        edit(input('first'), ''); edit(input('second'), ''); const prompt = document.querySelector('#paint-prompt'); edit(prompt, '模拟画面');
        document.querySelector('#paint-test').click(); await tick(); edit(prompt, '新描述');
        pending.shift().resolve({ ok: true, file: 'fixture.png', service_name: '模拟一', size: '方图', seconds: 1 }); await tick();
        const priorImage = !document.querySelector('#paint-out').hidden && document.querySelector('#paint-msg').textContent.includes('修改前的设置和描述');
        document.querySelector('#paint-test').click(); await tick(); pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertainTest = paintTestUncertain && document.querySelector('#paint-test').disabled && !document.querySelector('#paint-test-reviewed').hidden && uiPrefsReloadBlocked();
        document.querySelector('#paint-test-reviewed').click(); const reviewedTest = !paintTestUncertain && !document.querySelector('#paint-test').disabled;
        return { rerender, locked, retained, uncertainKey, reviewedKey, priorImage, uncertainTest, reviewedTest,
          layout: serviceLayout.fits && serviceLayout.visibleStatus && (serviceLayout.width < 632 ? serviceLayout.columns === 1 : serviceLayout.columns === 2 && serviceLayout.sameRow) };
      } finally {
        api = old.api; paintDrafts.clear(); paintUncertain.clear(); paintNotices.clear(); paintKeyPending = false; paintTestPending = false; paintTestUncertain = false;
        document.querySelector('#paint-prompt').value = old.prompt; paintPromptBaseline = old.baseline; document.querySelector('#paint-size').value = old.size; document.querySelector('#paint-out').hidden = true; document.querySelector('#paint-msg').textContent = '';
        await loadPaint();
      }
    });
    assert.deepEqual(paintSafety, { rerender: true, locked: true, retained: true, uncertainKey: true, reviewedKey: true, priorImage: true, uncertainTest: true, reviewedTest: true, layout: true }, '画图设置布局、草稿或异步状态保护失败');
    // 手机前面已经遍历过设置页；切回时等本轮刷新替换掉旧按钮，再验证键盘焦点。
    await page.evaluate(async () => { showSettingsTab('ext'); await loadCatalog(); });
    await page.waitForSelector('#catalog-list .cat-top', {visible:true});
    const catalogLayout = await page.evaluate(() => {
      const card = document.querySelector('#catalog-card'), controls = document.querySelector('.catalog-controls'), results = document.querySelector('.catalog-results');
      const cr = controls.getBoundingClientRect(), rr = results.getBoundingClientRect();
      const item = document.querySelector('#catalog-list .cat-item:not([hidden])'), title = item.querySelector('.cat-top > b'), old = title.textContent;
      title.textContent = '扩展名称很长-'.repeat(12);
      const itemFits = item.scrollWidth <= item.clientWidth + 1 && title.scrollWidth <= title.clientWidth + 1;
      const button = item.querySelector('.catalog-action'), b = button.getBoundingClientRect(), r = item.getBoundingClientRect();
      title.textContent = old;
      const search = document.querySelector('#catalog-search').getBoundingClientRect();
      return {wide: card.clientWidth >= 720, sideBySide:rr.left >= cr.right, fits:itemFits && b.left >= r.left - 1 && b.right <= r.right + 1 && search.left >= cr.left - 1 && search.right <= cr.right + 1, detail:[itemFits,b.left >= r.left - 1,b.right <= r.right + 1,search.left >= cr.left - 1,search.right <= cr.right + 1]};
    });
    assert.ok(catalogLayout.fits && catalogLayout.wide === catalogLayout.sideBySide, '扩展筛选、列表分栏或长名称布局不正确：' + JSON.stringify(catalogLayout));
    const top = await page.$('#catalog-list .cat-top');
    assert.equal(await top.evaluate(el => el.tagName), 'BUTTON');
    await top.focus();
    await page.keyboard.press('Enter');
    assert.equal(await top.evaluate(el => el.getAttribute('aria-expanded')), 'true');
    assert.equal(await top.evaluate(el => getComputedStyle(el.closest('.cat-item').querySelector('.cat-more')).display), 'flex');
    await page.keyboard.press('Space');
    assert.equal(await top.evaluate(el => el.getAttribute('aria-expanded')), 'false');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), '页面横向溢出');
    const filtering = await page.evaluate(() => {
      const search = document.querySelector('#catalog-search');
      const rows = [...document.querySelectorAll('#catalog-list .cat-item')];
      const first = rows[0];
      const term = first.querySelector('b').textContent;
      search.value = term; search.dispatchEvent(new Event('input', {bubbles:true}));
      const matched = !first.hidden && document.querySelector('#catalog-filter-status').textContent.includes('找到');
      search.value = '没有匹配的扩展 xyz'; search.dispatchEvent(new Event('input', {bubbles:true}));
      const empty = rows.every(row => row.hidden) && document.querySelector('#catalog-filter-status').textContent.includes('0 项');
      catalogDrafts.set(first.dataset.id, '模拟草稿');
      search.dispatchEvent(new Event('input', {bubbles:true}));
      const draft = !first.hidden && document.querySelector('#catalog-filter-status').textContent.includes('草稿');
      catalogDrafts.delete(first.dataset.id);
      search.value = ''; search.dispatchEvent(new Event('input', {bubbles:true}));
      return {matched, empty, draft, restored: rows.filter(row => !row.hidden).length === Math.min(rows.length, 6)};
    });
    assert.deepEqual(filtering, {matched:true, empty:true, draft:true, restored:true}, '扩展查找或草稿保留失败');
    const categoryFilter = await page.evaluate(() => {
      const rows = [...document.querySelectorAll('#catalog-list .cat-item')];
      const other = rows.find(row => row.dataset.type === 'mcp');
      document.querySelector('[data-catalog-filter="skill"]').click();
      const selected = document.querySelector('[data-catalog-filter="skill"]'), unselected = document.querySelector('[data-catalog-filter="all"]');
      const skill = rows.filter(row => !row.hidden).every(row => row.dataset.type === 'skill') && rows.filter(row => !row.hidden).length === Math.min(rows.filter(row => row.dataset.type === 'skill').length, 6) && selected.getAttribute('aria-pressed') === 'true' && getComputedStyle(selected).borderColor !== getComputedStyle(unselected).borderColor;
      catalogDrafts.set(other.dataset.id, '模拟草稿'); filterCatalog();
      const draft = !other.hidden && document.querySelector('#catalog-filter-status').textContent.includes('草稿');
      catalogDrafts.delete(other.dataset.id);
      document.querySelector('[data-catalog-filter="mcp"]').click();
      const mcp = rows.filter(row => !row.hidden).every(row => row.dataset.type === 'mcp') && rows.filter(row => !row.hidden).length === Math.min(rows.filter(row => row.dataset.type === 'mcp').length, 6);
      document.querySelector('[data-catalog-filter="all"]').click();
      return {skill, draft, mcp, restored: rows.filter(row => !row.hidden).length === Math.min(rows.length, 6)};
    });
    assert.deepEqual(categoryFilter, {skill:true, draft:true, mcp:true, restored:true}, '扩展分类筛选或草稿保留失败');
    const catalogPaging = await page.evaluate(async () => {
      const items = Array.from({length: 14}, (_, i) => ({id:`pg${i}`, name:`扩展${i}`, type:'mcp', added:false, gives:'用途', try:'测试', source:'模拟',
        ...(i === 0 ? {secret:{saved:false,label:'Token',url:'https://example.invalid',steps:'模拟'}} : {})}));
      const fixture = {runtimes:{}, items};
      const visible = () => [...document.querySelectorAll('#catalog-list .cat-item:not([hidden])')].map(x => x.dataset.id);
      try {
        catalogPage = 0; catalogDrafts.clear(); catOpen.add('pg0'); renderCatalog(fixture);
        const input = document.querySelector('[data-catalog-secret="pg0"]');
        input.value = '未提交'; input.dispatchEvent(new Event('input', {bubbles:true}));
        const next = document.querySelector('#catalog-pages [data-page=next]'); next.focus(); next.click();
        const page = visible().join(',') === 'pg0,pg6,pg7,pg8,pg9,pg10,pg11' && document.activeElement === next && document.querySelector('#catalog-filter-status').textContent.includes('草稿');
        renderCatalog(fixture);
        const preserved = catalogPage === 1 && document.querySelector('[data-catalog-secret="pg0"]').value === '未提交' && visible().includes('pg6');
        const search = document.querySelector('#catalog-search'); search.value = '扩展13'; search.dispatchEvent(new Event('input',{bubbles:true}));
        const filtered = catalogPage === 0 && visible().join(',') === 'pg0,pg13' && document.querySelector('#catalog-pages').hidden;
        return {page, preserved, filtered};
      } finally {
        document.querySelector('#catalog-search').value = ''; catalogDrafts.clear(); catOpen.delete('pg0'); catalogPage = 0; await loadCatalog();
      }
    });
    assert.deepEqual(catalogPaging, {page:true, preserved:true, filtered:true}, '扩展分页、草稿或筛选状态异常');
    const catalogSafety = await page.evaluate(async () => {
      const old = { api, ext: loadExtensions, mcp: loadMcpConfig }, pending = [], tick = () => new Promise(r => setTimeout(r, 0));
      const item = { id: 'fixture', name: '模拟扩展', type: 'mcp', added: true, state: 'connected', gives: '模拟', try: '试试', source: '模拟', secret: { saved: true, label: 'Token', url: 'https://example.invalid', steps: '模拟步骤' } };
      const fixture = { runtimes: {}, items: [item], ok: true, message: '完成' };
      api = (path, body) => path.startsWith('/api/ext/catalog') ? new Promise((resolve, reject) => pending.push({path, body, resolve, reject})) : old.api(path, body);
      loadExtensions = () => {}; loadMcpConfig = async () => {};
      const input = () => document.querySelector('[data-catalog-secret="fixture"]');
      const edit = value => { input().value = value; input().dispatchEvent(new Event('input', {bubbles:true})); };
      try {
        catalogDrafts.clear(); catalogPending = catalogUncertain = catalogChecking = catalogChecked = false;
        catOpen.add('fixture'); renderCatalog(fixture); document.querySelector('.cat-secret .link').click(); edit('mock-token'); input().focus(); input().setSelectionRange(3,3);
        renderCatalog(fixture);
        const preserved = input().value === 'mock-token' && document.activeElement === input() && input().selectionStart === 3 && uiPrefsReloadBlocked();
        const stale = loadCatalog(); await tick();
        document.querySelector('.cat-secret .catalog-action').click(); await tick(); edit('changed-token');
        const locked = catalogPending && document.querySelectorAll('.catalog-action:disabled').length === document.querySelectorAll('.catalog-action').length;
        pending.shift().resolve({runtimes: {}, items: []}); await stale;
        const staleIgnored = !!input();
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = catalogUncertain && input().value === 'changed-token' && !document.querySelector('#catalog-check').hidden;
        await loadCatalog(); const noRetry = pending.length === 0;
        document.querySelector('#catalog-check').click(); await tick(); pending.shift().resolve(fixture); await tick();
        const checked = catalogUncertain && catalogChecked && input().value === 'changed-token' && !document.querySelector('#catalog-reviewed').disabled;
        document.querySelector('#catalog-reviewed').click();
        const reviewed = !catalogUncertain && !document.querySelector('.cat-secret .catalog-action').disabled;
        renderCatalog({runtimes: {}, items: []});
        const orphan = input().value === 'changed-token' && document.querySelector('#catalog-list').textContent.includes('草稿仍保留');
        document.querySelector('#catalog-list button').click();
        return {preserved, locked, staleIgnored, uncertain, noRetry, checked, reviewed, orphan, discarded: !catalogDrafts.size};
      } finally {
        api = old.api; loadExtensions = old.ext; loadMcpConfig = old.mcp; catalogDrafts.clear(); catalogPending = catalogUncertain = catalogChecking = catalogChecked = false; catOpen.delete('fixture'); await loadCatalog();
      }
    });
    assert.deepEqual(catalogSafety, {preserved:true, locked:true, staleIgnored:true, uncertain:true, noRetry:true, checked:true, reviewed:true, orphan:true, discarded:true}, '扩展草稿或不明操作保护失败');
    const catalogReadState = await page.evaluate(async () => {
      const old = api, pending = [];
      const fixture = {runtimes:{},items:[{id:'read-fixture',name:'模拟扩展',type:'mcp',added:false,gives:'测试',try:'测试',source:'模拟'}]};
      api = (path,...args) => path === '/api/ext/catalog' ? new Promise((resolve,reject) => pending.push({resolve,reject})) : old(path,...args);
      try {
        const stale = loadCatalog(), latest = loadCatalog();
        pending[1].resolve(fixture); await latest; pending[0].reject(Error('旧请求失败')); await stale;
        const ignored = !catalogReadStale && document.querySelector('#catalog-read-feedback').hidden;
        const failed = loadCatalog(); pending[2].reject(Error('断线')); await failed;
        const preserved = catalogReadStale && document.querySelector('#catalog-read-status').textContent.includes('上次') && document.querySelector('#catalog-list').textContent.includes('模拟扩展') && [...document.querySelectorAll('#catalog-list .catalog-action')].every(button => button.disabled);
        const recoveredRead = loadCatalog(); pending[3].resolve(fixture); await recoveredRead;
        const recovered = !catalogReadStale && document.querySelector('#catalog-read-feedback').hidden;
        return {ignored,preserved,recovered};
      } finally { api = old; await loadCatalog(); }
    });
    assert.deepEqual(catalogReadState, {ignored:true,preserved:true,recovered:true}, '扩展目录旧请求或读取失败保护异常');
    await page.evaluate(() => document.querySelector('.set-tab[data-tab="skills"]').click());
    // 有已安装技能时，只展开详情，不触碰启用/停用。
    await page.evaluate(() => loadExtensions(false));
    const emptyLinks = await page.evaluate(() => {
      const saved = {info: skillInfo, ext: TAB_LOADERS.ext, skills: TAB_LOADERS.skills, search: document.querySelector('#catalog-search').value, filter: catalogFilter};
      TAB_LOADERS.ext = TAB_LOADERS.skills = () => {};
      const results = [];
      try {
        document.querySelector('#catalog-search').value = '保留的搜索';
        for (const selector of ['#mcp-list', '#skill-list']) {
          showSettingsTab('skills');
          renderExtensions({skills: [], mcp: {servers: []}});
          const button = document.querySelector(`${selector} .extension-empty button`);
          button.focus(); button.click();
          results.push(document.querySelector('.set-pane[data-pane="ext"]').classList.contains('active') &&
            catalogFilter === (selector === '#mcp-list' ? 'mcp' : 'skill') &&
            document.activeElement.id === 'catalog-search' && document.activeElement.value === '保留的搜索');
        }
      } finally {
        document.querySelector('#catalog-search').value = saved.search;
        setCatalogFilter(saved.filter);
        showSettingsTab('skills');
        TAB_LOADERS.ext = saved.ext; TAB_LOADERS.skills = saved.skills;
        if (saved.info) renderExtensions(saved.info);
      }
      return results;
    });
    assert.deepEqual(emptyLinks, [true, true], '空列表无法直达扩展或覆盖了搜索草稿');
    const installedSearch = await page.evaluate(() => {
      const saved = skillInfo;
      const skillInput = document.querySelector('#skill-search'), mcpInput = document.querySelector('#mcp-search');
      const fixture = {skills:[{name:'整理文档',description:'处理 PDF',status:'enabled',warnings:[]}, {name:'查资料',description:'浏览网页',status:'enabled',warnings:[]}],
        skill_errors:[{path:'损坏的文件',error:'读取失败'}], skill_removed:[{name:'旧技能',at:'2025',id:'old'}],
        mcp:{servers:[{name:'资料库',status:'connected',tools:[{name:'搜索文献'}]}, {name:'浏览器',status:'connected',tools:[]}]}};
      const set = (input, value) => { input.value = value; input.dispatchEvent(new Event('input', {bubbles:true})); };
      try {
        renderExtensions(fixture); set(skillInput, 'pdf'); set(mcpInput, '文献');
        const names = selector => [...document.querySelectorAll(selector)].filter(e => !e.hidden).map(e => e.querySelector('.m-content').textContent);
        const filtered = JSON.stringify(names('#skill-list .skill-wrap')) === JSON.stringify(['整理文档']) && JSON.stringify(names('#mcp-list > [data-installed-search]')) === JSON.stringify(['资料库']);
        renderExtensions(fixture);
        const retained = skillInput.value === 'pdf' && mcpInput.value === '文献' && names('#skill-list .skill-wrap').length === 1 && names('#mcp-list > [data-installed-search]').length === 1;
        set(skillInput, '不存在');
        const warnings = !document.querySelector('#skill-no-match').hidden && !!document.querySelector('#skill-list .skill-removed') && document.querySelector('#skill-list').textContent.includes('损坏的文件');
        set(skillInput, ''); set(mcpInput, '');
        const cleared = names('#skill-list .skill-wrap').length === 2 && names('#mcp-list > [data-installed-search]').length === 2;
        const many = {skills: Array.from({length: 19}, (_, i) => ({name:`项目${i}`,description:'测试',status:'enabled',warnings:[]})), mcp:{servers:[]}};
        renderExtensions(many);
        const next = document.querySelector('#skill-pages [data-page=next]'); next.focus(); next.click();
        const second = names('#skill-list .skill-wrap');
        renderExtensions(many);
        const paged = second.length === 8 && second[0] === '项目8' && names('#skill-list .skill-wrap')[0] === '项目8' && document.querySelector('#skill-pages [role=status]').textContent === '9–16 / 19';
        set(skillInput, '项目18');
        const reset = names('#skill-list .skill-wrap').join() === '项目18' && document.querySelector('#skill-pages').hidden;
        return {filtered, retained, warnings, cleared, paged, reset};
      } finally {
        skillInput.value = ''; mcpInput.value = '';
        if (saved) renderExtensions(saved);
      }
    });
    assert.deepEqual(installedSearch, {filtered:true, retained:true, warnings:true, cleared:true, paged:true, reset:true}, '已安装工具和做事说明筛选或分页异常');
    await auditDisabledPaginationContrast(page, width);
    const removedSkillsPaging = await page.evaluate(() => {
      const old = {info:skillInfo, page:skillRemovedPage, open:skillRemovedOpen};
      const fixture = {skills:[],mcp:{servers:[]},skill_removed:Array.from({length:12},(_,i)=>({name:`已删除${i}-`+'long'.repeat(20),at:'2026',id:`removed-${i}`})),skill_errors:[{path:'读取错误',error:'错误'}]};
      const visible = () => [...document.querySelectorAll('#skill-list .skill-removed')].filter(row => !row.hidden);
      try {
        skillRemovedPage = 0; skillRemovedOpen = false; renderExtensions(fixture);
        let history = document.querySelector('.skill-removed-history');
        const initial = !history.open && history.querySelector('summary').textContent.includes('12') && visible().length === 5 && document.querySelector('#skill-list').textContent.includes('读取错误');
        history.open = true; const next = history.querySelector('[data-page=next]'); next.focus(); next.click();
        const paged = visible().length === 5 && visible()[0].textContent.includes('已删除5') && document.activeElement === next && visible()[0].querySelector('button').getAttribute('aria-label').includes('已删除5');
        renderExtensions(fixture); history = document.querySelector('.skill-removed-history');
        const retained = history.open && visible()[0].textContent.includes('已删除5') && document.activeElement.dataset.page === 'next';
        const fits = visible().every(row => row.scrollWidth <= row.clientWidth + 1);
        renderExtensions({...fixture,skill_removed:fixture.skill_removed.slice(0,2)});
        const clamped = skillRemovedPage === 0 && document.querySelector('.skill-removed-pages').hidden && visible().length === 2;
        return {initial,paged,retained,fits,clamped};
      } finally { skillRemovedPage = old.page; skillRemovedOpen = old.open; document.querySelector('.skill-removed-history')?.remove(); if (old.info) renderExtensions(old.info); }
    });
    assert.deepEqual(removedSkillsPaging, {initial:true,paged:true,retained:true,fits:true,clamped:true}, '已删除做事说明的分页、恢复入口或布局异常');
    const mcpToolDetails = await page.evaluate(async () => {
      const old = skillInfo, tick = () => new Promise(resolve => setTimeout(resolve,0));
      const fixture = {skills:[],mcp:{servers:[{name:'模拟工具',status:'connected',tools:Array.from({length:18},(_,i)=>({name:`功能${i}-`+'verylong'.repeat(15)}))}]}};
      try {
        mcpDetailsOpen.delete('模拟工具'); renderExtensions(fixture);
        let details = document.querySelector('#mcp-list .mcp-tools'), summary = details.querySelector('summary');
        summary.focus(); summary.click(); await tick();
        const list = details.querySelector('ul');
        const accessible = details.open && document.activeElement === summary && list.children.length === 18 && list.tabIndex === 0 && list.getAttribute('aria-label').includes('模拟工具');
        const fits = list.scrollWidth <= list.clientWidth + 1 && list.scrollHeight > list.clientHeight;
        renderExtensions(fixture); await tick(); details = document.querySelector('#mcp-list .mcp-tools');
        const preserved = details.open && details.querySelectorAll('li').length === 18;
        details.open = false; await tick(); renderExtensions(fixture); await tick();
        return {accessible,fits,preserved,closed:!document.querySelector('#mcp-list .mcp-tools').open};
      } finally { mcpDetailsOpen.delete('模拟工具'); if (old) renderExtensions(old); }
    });
    assert.deepEqual(mcpToolDetails, {accessible:true,fits:true,preserved:true,closed:true}, '工具功能列表不可操作、溢出或刷新后丢失状态');
    const installedLayout = await page.evaluate(() => {
      const saved = skillInfo, details = document.querySelector('#skill-own'), wasOpen = details.open;
      const fixture = {skills:[{name:'很长的技能名称' + 'long-name-'.repeat(12),description:'用来处理文件的说明',status:'enabled',warnings:[]}],
        mcp:{servers:[{name:'很长的工具名称' + 'tool-'.repeat(20),status:'connected',tools:[]}]}};
      try {
        renderExtensions(fixture); details.open = true;
        const layout = document.querySelector('.installed-layout'), columns = [...layout.children], rect = layout.getBoundingClientRect();
        const boxes = columns.map(column => column.getBoundingClientRect());
        const count = getComputedStyle(layout).gridTemplateColumns.split(' ').length;
        const arrangement = count === (rect.width >= 696 ? 2 : 1) && (count === 2 ? boxes[0].right <= boxes[1].left + 1 : boxes[0].bottom <= boxes[1].top + 1);
        const containment = columns.every(column => [...column.querySelectorAll('.card, .memory, input, button, .m-content')].filter(el => el.getClientRects().length).every(el => {
          const r = el.getBoundingClientRect(), c = column.getBoundingClientRect();
          return r.left >= c.left - 1 && r.right <= c.right + 1 && el.scrollWidth <= el.clientWidth + 1;
        }));
        return {arrangement,containment};
      } finally { details.open = wasOpen; if (saved) renderExtensions(saved); }
    });
    assert.deepEqual(installedLayout, {arrangement:true,containment:true}, '已安装页面分栏或长名称布局异常');
    const skill = await page.$('#skill-list .skill-more');
    if (skill) {
      assert.equal(await skill.evaluate(el => el.getAttribute('aria-expanded')), 'false');
      await page.evaluate(() => document.querySelector('#skill-list .skill-more').click());
      await page.waitForFunction(() => document.querySelector('#skill-list .skill-more')?.getAttribute('aria-expanded') === 'true');
      assert.ok(await page.$('#skill-list .skill-wrap.open .skill-detail'), '技能详情未展开');
      await page.click('#skill-list .skill-more');
      await page.waitForFunction(() => document.querySelector('#skill-list .skill-more')?.getAttribute('aria-expanded') === 'false');
    }
    // 使用两个技能，检查重绘后焦点仍属于原来的条目（名称包含选择器特殊字符）。
    await page.evaluate(() => {
      window.__skillFocusFixture = {info: skillInfo, detail: loadSkillDetail};
      loadSkillDetail = async () => {};
      renderExtensions({skills:[
        {name:'另一个',status:'enabled',description:'模拟',warnings:[]},
        {name:'技能 [一]',status:'enabled',description:'模拟',warnings:[]}
      ], mcp:{servers:[]}});
      [...document.querySelectorAll('#skill-list .skill-more')][1].focus();
    });
    await page.keyboard.press('Enter');
    assert.deepEqual(await page.evaluate(() => ({name: document.activeElement.dataset.skillName, expanded: document.activeElement.getAttribute('aria-expanded')})),
      {name:'技能 [一]', expanded:'true'}, '展开技能后键盘焦点丢失');
    await page.keyboard.press('Enter');
    assert.deepEqual(await page.evaluate(() => ({name: document.activeElement.dataset.skillName, expanded: document.activeElement.getAttribute('aria-expanded')})),
      {name:'技能 [一]', expanded:'false'}, '收起技能后键盘焦点丢失');
    await page.evaluate(() => {
      loadSkillDetail = window.__skillFocusFixture.detail;
      if (window.__skillFocusFixture.info) renderExtensions(window.__skillFocusFixture.info);
      delete window.__skillFocusFixture;
    });
    const mcpSafety = await page.evaluate(async () => {
      const old = { api, render: renderExtensions, catalog: loadCatalog, confirm: window.confirm, base: mcpBase, dirty: mcpDirty, conflict: mcpConflict, text: document.querySelector('#mcp-config').value, note: document.querySelector('#mcp-path').textContent };
      const pending = [], sent = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const base = '{"mcpServers":{}}', first = '{"mcpServers":{"a":{"disabled":true}}}', second = '{"mcpServers":{"b":{"disabled":true}}}', disk = '{"mcpServers":{"disk":{"disabled":true}}}';
      const box = document.querySelector('#mcp-config'), note = document.querySelector('#mcp-path');
      const edit = text => { box.value = text; box.dispatchEvent(new Event('input', { bubbles: true })); };
      api = (path, body, ...args) => ['/api/mcp/config','/api/mcp/reload'].includes(path) ? new Promise((resolve, reject) => { sent.push({ path, body }); pending.push({ path, body, resolve, reject }); }) : old.api(path, body, ...args);
      renderExtensions = () => {}; loadCatalog = () => {};
      try {
        mcpBase = null; mcpDirty = false; mcpConflict = false; mcpSaving = false; mcpQueued = false; mcpConflictControls(false);
        const initialRead = loadMcpConfig(); await tick(); edit(first); pending.shift().resolve({ text: disk, path: '/模拟/mcp.json' }); await initialRead;
        const initialPreserved = box.value === first && mcpConflict && mcpBase === null && !document.querySelector('#mcp-read-disk').hidden && uiPrefsReloadBlocked();
        mcpBase = base; mcpConflict = false; mcpConflictControls(false); edit(first);
        const save = mcpAutoSave(); await tick(); edit(second); mcpAutoSave();
        const queued = mcpSaving && mcpQueued && pending.length === 1;
        pending.shift().resolve({}); await save; await tick();
        const secondRequest = pending.shift(), chainedBase = secondRequest.body.base === first && secondRequest.body.text === second && box.value === second;
        const conflict = new Error('模拟冲突'); conflict.status = 409; secondRequest.reject(conflict); await tick();
        const preserved = mcpConflict && mcpDirty && box.value === second && note.textContent.includes('当前编辑仍保留');
        const count = sent.length; await mcpAutoSave(); const noRepeat = sent.length === count;
        const inspect = mcpInspectDisk(); await tick(); pending.shift().resolve({ text: disk, path: '/模拟/mcp.json' }); await inspect;
        const viewed = !document.querySelector('#mcp-disk-box').hidden && document.querySelector('#mcp-disk-text').value === disk && box.value === second;
        window.confirm = () => false; const cancel = mcpReviewDisk(true); await tick(); pending.shift().resolve({ text: disk, path: '/模拟/mcp.json' }); await cancel;
        const canceled = mcpConflict && box.value === second && mcpBase === first;
        window.confirm = () => true; const review = mcpReviewDisk(true); await tick(); pending.shift().resolve({ text: disk, path: '/模拟/mcp.json' }); await review;
        const kept = !mcpConflict && mcpDirty && mcpBase === disk && box.value === second && sent.length === count + 3;
        const finalSave = mcpAutoSave(); await tick(); const finalRequest = pending.shift(), guardedBase = finalRequest.body.base === disk; finalRequest.resolve({}); await finalSave;
        const saved = !mcpDirty && !mcpConflict && mcpBase === second && note.textContent.includes('连接状态') && !note.textContent.includes('已连接');
        const reload = mcpAction('/api/mcp/reload', {}, document.querySelector('#mcp-reload'), '已连接'); await tick(); edit(first); mcpAutoSave();
        const held = mcpReconnectPending && mcpQueued && pending.length === 1; pending.shift().resolve({}); await reload; await tick();
        const afterReconnect = pending.length === 1 && pending[0].body.text === first && pending[0].body.base === second; pending.shift().resolve({}); await tick();
        edit(second); const uncertainSave = mcpAutoSave(); await tick(); pending.shift().reject(new Error('模拟断线')); await uncertainSave;
        const uncertain = mcpConflict && box.value === second && note.textContent.includes('可能已经写入');
        const discard = mcpReviewDisk(false); await tick(); pending.shift().resolve({ text: disk, path: '/模拟/mcp.json' }); await discard;
        const discarded = !mcpConflict && !mcpDirty && box.value === disk;
        return { initialPreserved, queued, chainedBase, preserved, noRepeat, viewed, canceled, kept, guardedBase, saved, held, afterReconnect, uncertain, discarded };
      } finally {
        api = old.api; renderExtensions = old.render; loadCatalog = old.catalog; window.confirm = old.confirm;
        mcpBase = old.base; mcpDirty = old.dirty; mcpConflict = old.conflict; mcpSaving = false; mcpQueued = false; mcpReconnectPending = false; box.value = old.text; note.textContent = old.note; mcpConflictControls(old.conflict);
      }
    });
    assert.deepEqual(mcpSafety, { initialPreserved: true, queued: true, chainedBase: true, preserved: true, noRepeat: true, viewed: true, canceled: true, kept: true, guardedBase: true, saved: true, held: true, afterReconnect: true, uncertain: true, discarded: true }, 'MCP 草稿冲突、排队或结果不明时的保护不正确');
    const installedReadState = await page.evaluate(async () => {
      const old = {api, info:skillInfo, known:skillKnown, stale:skillReadStale};
      const fixture = {skills:[{name:'模拟技能',status:'enabled',description:'说明',warnings:[]}],mcp:{servers:[]}};
      let fail = false;
      api = async (path,...args) => path === '/api/extensions' ? (fail ? Promise.reject(Error('断线')) : fixture) : old.api(path,...args);
      try {
        skillKnown = true; skillReadStale = skillPending = skillUncertain = skillChecking = false;
        await loadExtensions(false); fail = true; await loadExtensions(false);
        const stale = skillReadStale && !document.querySelector('#skill-read-feedback').hidden && document.querySelector('#skill-read-status').textContent.includes('上次') && document.querySelector('#skill-list').textContent.includes('模拟技能') && document.querySelector('#skill-list .skill-action').disabled;
        fail = false; await loadExtensions(false);
        const recovered = !skillReadStale && document.querySelector('#skill-read-feedback').hidden && !document.querySelector('#skill-list .skill-action').disabled;
        return {stale,recovered};
      } finally { api = old.api; skillKnown = old.known; skillReadStale = old.stale; document.querySelector('#skill-read-feedback').hidden = true; if (old.info) renderExtensions(old.info); skillControls(); }
    });
    assert.deepEqual(installedReadState, {stale:true,recovered:true}, '已安装工具读取失败时没有标记旧数据或禁用操作');
    const skillSafety = await page.evaluate(async () => {
      const old = {api, detail:loadSkillDetail, info:skillInfo, known:skillKnown, url:document.querySelector('#skill-url').value};
      const pending = [], tick = () => new Promise(r => setTimeout(r, 0));
      const fixture = {skills:[{name:'fixture',status:'enabled',description:'模拟',read_only:false,installed_from:'https://example.invalid',warnings:[]}], mcp:{servers:[]}, skill_removed:[]};
      const empty = {skills:[],mcp:{servers:[]}};
      api = (path, body) => path === '/api/extensions' || path.startsWith('/api/skills') ? new Promise((resolve,reject) => pending.push({path,body,resolve,reject})) : old.api(path,body);
      loadSkillDetail = async () => {};
      try {
        skillKnown = true; skillPending = skillUncertain = skillChecking = skillChecked = false; skillOpen.add('fixture'); renderExtensions(fixture);
        const stale = loadExtensions(false); await tick();
        document.querySelector('#skill-list .skill-action').click(); await tick();
        const locked = skillPending && [...document.querySelectorAll('.skill-action')].every(b => b.disabled) && document.querySelector('#skill-install').disabled;
        pending.shift().resolve(empty); await stale; const staleIgnored = !!document.querySelector('#skill-list .skill-action');
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = skillUncertain && !document.querySelector('#skill-check').hidden && document.querySelector('#skill-install').disabled && uiPrefsReloadBlocked();
        await loadExtensions(false); const noRetry = pending.length === 0;
        document.querySelector('#skill-check').click(); await tick(); pending.shift().resolve(fixture); await tick();
        const checked = skillUncertain && skillChecked && !document.querySelector('#skill-reviewed').disabled;
        document.querySelector('#skill-reviewed').click(); const reviewed = !skillUncertain && !document.querySelector('#skill-install').disabled;
        const url = document.querySelector('#skill-url'); url.value = 'https://github.com/example/first'; document.querySelector('#skill-install').click(); await tick();
        const install = pending.shift(); url.value = 'https://github.com/example/next'; install.resolve({...fixture,result:{installed:[{name:'fixture',action:'new'}],skipped:[]}}); await tick();
        const retained = url.value.endsWith('/next') && document.querySelector('#skill-status').textContent.includes('新装');
        return {locked, staleIgnored, uncertain, noRetry, checked, reviewed, retained};
      } finally {
        api = old.api; loadSkillDetail = old.detail; skillKnown = old.known; skillPending = skillUncertain = skillChecking = skillChecked = false; skillOpen.delete('fixture');
        document.querySelector('#skill-url').value = old.url; if (old.info) renderExtensions(old.info); skillControls();
      }
    });
    assert.deepEqual(skillSafety, {locked:true, staleIgnored:true, uncertain:true, noRetry:true, checked:true, reviewed:true, retained:true}, '技能操作结果不明或地址草稿保护失败');
    const skillEvalSafety = await page.evaluate(async () => {
      const old = {api, report:showSkillReport}, pending = [], tick = () => new Promise(r => setTimeout(r,0));
      api = (path, body) => path.startsWith('/api/skill-evals') || path.includes('/evals/run') ? new Promise((resolve,reject) => pending.push({path,body,resolve,reject})) : old.api(path,body);
      showSkillReport = () => {};
      const view = document.createElement('div'); view.className = 'skill-eval-view'; view.dataset.skill = 'fixture';
      view.innerHTML = '<button class="skill-eval-run"></button><button class="skill-eval-stop"></button><button class="skill-eval-check"></button><button class="skill-eval-reviewed"></button><span class="skill-eval-status"></span><div class="skill-eval-result"></div>';
      document.querySelector('#skill-list').append(view);
      try {
        skillEvalStatus = null; skillEvalPending = ''; skillEvalUncertain = skillEvalChecking = skillEvalChecked = false; clearTimeout(skillEvalTimer);
        const initial = pollSkillEval(); await tick(); pending.shift().resolve({running:false}); await initial;
        const oldRead = pollSkillEval(); await tick();
        const start = skillEvalAction('fixture',false); await tick();
        const locked = view.querySelector('.skill-eval-run').disabled && view.querySelector('.skill-eval-stop').disabled;
        pending.shift().resolve({running:false}); await oldRead;
        pending.shift().reject(new Error('模拟断线')); await start;
        const uncertain = skillEvalUncertain && view.querySelector('.skill-eval-run').disabled && uiPrefsReloadBlocked();
        await pollSkillEval(); const noRetry = pending.length === 0;
        const check = pollSkillEval(true); await tick(); pending.shift().resolve({running:true,skill:'fixture',run_id:'run-1',index:0,total:2}); await check;
        const checked = skillEvalChecked && skillEvalUncertain && view.querySelector('.skill-eval-stop').disabled;
        skillEvalUncertain = false; skillEvalChecked = false; skillEvalRender();
        const stop = skillEvalAction('fixture',true); await tick(); const request = pending.shift();
        const targeted = request.path === '/api/skill-evals/stop' && request.body.expected_run_id === 'run-1';
        request.reject(new Error('模拟断线')); await stop;
        const stopUncertain = skillEvalUncertain && view.querySelector('.skill-eval-stop').disabled;
        return {locked, uncertain, noRetry, checked, targeted, stopUncertain};
      } finally {
        clearTimeout(skillEvalTimer); view.remove(); api = old.api; showSkillReport = old.report;
        skillEvalStatus = null; skillEvalPending = ''; skillEvalUncertain = skillEvalChecking = skillEvalChecked = false;
      }
    });
    assert.deepEqual(skillEvalSafety, {locked:true, uncertain:true, noRetry:true, checked:true, targeted:true, stopUncertain:true}, '技能评估并发、停止身份或断线保护失败');
    await page.evaluate(() => document.querySelector('.set-group[data-group="models"]').click());
    await page.evaluate(() => document.querySelector('.set-tab[data-tab="groups"]').click());
    await page.waitForSelector('#mg-list .mg-member', {visible:true});
    const groupLayout = await page.evaluate(() => [...document.querySelectorAll('.mg-m-name')].every(el => {
      const r = el.getBoundingClientRect(), parent = el.closest('.mg-group').getBoundingClientRect();
      return el.scrollWidth <= el.clientWidth + 1 && r.left >= parent.left - 1 && r.right <= parent.right + 1 && getComputedStyle(el).whiteSpace !== 'nowrap';
    }));
    assert.ok(groupLayout, '模型组成员名称被截断或溢出');
    assert.match(await page.$eval('.mg-member .mg-m-tools button', el => el.getAttribute('aria-label')), /从组中移除 example/);
    assert.equal(await page.$eval('.mg-name', el => el.getAttribute('aria-label')), '组名');
    assert.ok(await page.$eval('.mg-mode', el => el.hasAttribute('aria-label')));
    assert.ok(await page.$eval('.mg-add', el => el.hasAttribute('aria-label')));
    const templateLabel = await page.evaluate(() => {
      const old = mg;
      try {
        mg = {...mg, groups: [], current: null, templates: []}; renderGroups();
        const empty = document.querySelector('#mg-tpl-label').hidden && document.querySelector('#mg-now').textContent === '尚未创建模型组。';
        mg = {...mg, templates: [{id:'fixture', name:'模拟模板', note:''}]}; renderGroups();
        return empty && !document.querySelector('#mg-tpl-label').hidden && document.querySelector('#mg-tpl').textContent.includes('模拟模板');
      } finally { mg = old; renderGroups(); }
    });
    assert.ok(templateLabel, '模型组模板入口状态不正确');
    const groupUsageIsolation = await page.evaluate(async () => {
      const old = {api, data:mg, log:loadRouteLog, stats:renderModelStats};
      let logs = 0, stats = 0;
      loadRouteLog = () => { logs++; }; renderModelStats = () => { stats++; };
      api = async (path,...args) => path === '/api/model_groups' ? structuredClone(old.data) : old.api(path,...args);
      try { await loadGroups(); return {logs,stats}; }
      finally { api = old.api; mg = old.data; loadRouteLog = old.log; renderModelStats = old.stats; renderGroups(); }
    });
    assert.deepEqual(groupUsageIsolation, {logs:0,stats:0}, '模型组刷新不应改写使用记录或重复读取调用日志');
    const groupPaging = await page.evaluate(async () => {
      const old = {api, data:structuredClone(mg), page:mgGroupPage}, pending = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      api = (path,body,...args) => path === '/api/model_groups' && body ? new Promise(resolve => pending.push({body,resolve})) : old.api(path,body,...args);
      const visible = () => [...document.querySelectorAll('#mg-list > .mg-group')].filter(row => !row.hidden);
      try {
        mg.groups = Array.from({length:5}, (_,i) => ({...structuredClone(old.data.groups[0]), id:`group-${i}`,name:`测试组${i}`}));
        mgGroupPage = 0; renderGroups();
        const name = visible()[0].querySelector('.mg-name'); name.value = '未提交的名称'; name.dispatchEvent(new Event('input',{bubbles:true}));
        const next = document.querySelector('#mg-group-pages [data-page=next]'); next.focus(); next.click();
        const paged = visible().length === 2 && visible()[0].querySelector('.mg-name').value === '测试组2' && document.activeElement === next && document.querySelector('#mg-group-pages [role=status]').textContent.includes('1 组有未提交');
        document.querySelector('#mg-group-pages [data-page=previous]').click();
        const draft = visible()[0].querySelector('.mg-name') === name && name.value === '未提交的名称' && mgHasInputDraft();
        name.value = name.dataset.mgOriginal; name.dispatchEvent(new Event('input',{bubbles:true}));
        document.querySelector('#mg-new').click(); await tick();
        const request = pending.shift(), created = structuredClone(mg); created.groups.at(-1).id = 'new-group'; request.resolve(created); await tick();
        const createdVisible = !mgBusy && visible().some(row => row.querySelector('.mg-name').value === '我的组') && mgGroupPage === 2;
        mg.groups = mg.groups.slice(0,1); renderGroups();
        const clamped = mgGroupPage === 0 && document.querySelector('#mg-group-pages').hidden && visible().length === 1;
        return {paged,draft,createdVisible,clamped};
      } finally { api = old.api; mgBusy = false; mgSaveUncertain = false; mgUnlockControls(); mg = old.data; mgGroupPage = old.page; renderGroups(); }
    });
    assert.deepEqual(groupPaging, {paged:true,draft:true,createdVisible:true,clamped:true}, '模型组分页、跨页草稿或新建组位置异常');
    const groupSaving = await page.evaluate(async () => {
      const old = { api, data: structuredClone(mg), confirm: window.confirm }, pending = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      api = (path, body, ...args) => path === '/api/model_groups' ? new Promise((resolve, reject) => pending.push({ body, resolve, reject })) : old.api(path, body, ...args);
      try {
        const stale = loadGroups(); await tick(); const read = pending.shift();
        let name = document.querySelector('#mg-list .mg-name'); name.value = '尚未提交'; name.dispatchEvent(new Event('input', { bubbles: true }));
        read.resolve(structuredClone(old.data)); await stale;
        const draftProtected = name === document.querySelector('#mg-list .mg-name') && name.value === '尚未提交' && mgHasInputDraft() && uiPrefsReloadBlocked();
        name.dispatchEvent(new Event('change', { bubbles: true })); await tick();
        const locked = mgBusy && document.querySelector('#mg-new').disabled && name.disabled && pending.length === 1;
        const firstRequest = pending.shift(), saved = structuredClone(old.data); saved.groups[0].name = '尚未提交';
        firstRequest.resolve(structuredClone(saved)); await tick();
        const success = !mgBusy && !mgHasInputDraft() && document.querySelector('#mg-list .mg-name').value === '尚未提交';
        name = document.querySelector('#mg-list .mg-name'); name.value = '待确认修改'; name.dispatchEvent(new Event('input', { bubbles: true })); name.dispatchEvent(new Event('change', { bubbles: true })); await tick();
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = mgSaveUncertain && name.value === '待确认修改' && name.disabled && !document.querySelector('#mg-reload').hidden && document.querySelector('#mg-result').textContent.includes('可能已经生效');
        window.confirm = () => false; document.querySelector('#mg-reload').click(); await tick(); const cancelPreserved = mgSaveUncertain && pending.length === 0;
        window.confirm = () => true; document.querySelector('#mg-reload').click(); await tick(); pending.shift().reject(new Error('模拟读取失败')); await tick();
        const failedReadPreserved = mgSaveUncertain && name.value === '待确认修改' && name.disabled;
        document.querySelector('#mg-reload').click(); await tick(); pending.shift().resolve(saved); await tick();
        const recovered = !mgSaveUncertain && !mgBusy && document.querySelector('#mg-reload').hidden && document.querySelector('#mg-list .mg-name').value === '尚未提交';
        return { draftProtected, locked, success, uncertain, cancelPreserved, failedReadPreserved, recovered };
      } finally {
        api = old.api; window.confirm = old.confirm; mgBusy = false; mgSaveUncertain = false; mgUnlockControls(); mg = old.data;
        document.querySelector('#mg-reload').hidden = true; document.querySelector('#mg-result').textContent = ''; renderGroups();
      }
    });
    assert.deepEqual(groupSaving, { draftProtected: true, locked: true, success: true, uncertain: true, cancelPreserved: true, failedReadPreserved: true, recovered: true }, '模型组草稿、并发或不明状态恢复不正确');
    const groupMultiDraft = await page.evaluate(async () => {
      const old = { api, data: structuredClone(mg) }, pending = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      api = (path, body, ...args) => path === '/api/model_groups' ? new Promise(resolve => pending.push({ body, resolve })) : old.api(path, body, ...args);
      try {
        const second = structuredClone(mg.groups[0]); second.id = 'fixture-second'; second.name = '第二个组'; second.mode = 'weight'; second.template = 'auto';
        mg.groups[0].template = 'auto'; mg.groups.push(second); renderGroups();
        const name = document.querySelectorAll('#mg-list .mg-name')[0], weight = document.querySelector('#mg-list .mg-weight');
        name.value = '新的组名'; name.dispatchEvent(new Event('input', { bubbles: true }));
        weight.value = '7'; weight.dispatchEvent(new Event('input', { bubbles: true }));
        name.focus(); name.dispatchEvent(new Event('change', { bubbles: true })); await tick();
        const first = pending.shift(), submitted = first.body.groups;
        const merged = submitted[0].name === '新的组名' && submitted[1].members[0].weight === 7 && !('template' in submitted[0]) && !('template' in submitted[1]);
        const next = structuredClone(mg); next.groups.forEach(g => { delete g.template; }); first.resolve(next); await tick();
        const restored = document.activeElement === document.querySelectorAll('#mg-list .mg-name')[0] && !mgHasInputDraft();
        const again = document.querySelectorAll('#mg-list .mg-name')[0]; again.focus(); again.value = '另一次编辑'; again.dispatchEvent(new Event('input', { bubbles: true })); again.dispatchEvent(new Event('change', { bubbles: true })); await tick();
        const other = document.querySelector('.set-group[data-group="models"]'); other.focus();
        const secondSave = pending.shift(), last = structuredClone(mg); secondSave.resolve(last); await tick();
        const noSteal = document.activeElement === other;
        return { merged, restored, noSteal };
      } finally { api = old.api; mgBusy = false; mgSaveUncertain = false; mgUnlockControls(); mg = old.data; document.querySelector('#mg-result').textContent = ''; renderGroups(); }
    });
    assert.deepEqual(groupMultiDraft, { merged: true, restored: true, noSteal: true }, '多个模型组草稿或保存后的键盘焦点不正确');
    const groupSwitcherIsolation = await page.evaluate(async () => {
      const originalApi = api, prior = mg, fixture = structuredClone(mg);
      fixture.groups[0].name = '顶栏旧数据';
      api = (path, ...args) => path === '/api/model_groups' ? Promise.resolve(fixture) : originalApi(path, ...args);
      try {
        const input = document.querySelector('#mg-list .mg-name'); input.value = '尚未保存的组名'; input.dispatchEvent(new Event('input', { bubbles: true }));
        await loadSwitchGroups();
        const kept = mg === prior && mg.groups[0].name !== '顶栏旧数据' && input.value === '尚未保存的组名' && mgHasInputDraft();
        return kept;
      } finally { api = originalApi; renderGroups(); }
    });
    assert.ok(groupSwitcherIsolation, '顶栏加载模型组覆盖了设置页草稿');
    await page.evaluate(() => { window.savedModelUsageLoader = TAB_LOADERS['model-usage']; TAB_LOADERS['model-usage'] = () => {}; showSettingsTab('model-usage'); });
    const emptyUsageLayout = await page.evaluate(() => {
      const oldModels = mg.models, oldRows = routeRows, oldPage = routePage;
      try {
        mg.models = []; routeRows = []; routePage = 0; renderModelStats(); renderRouteLog();
        const pane = document.querySelector('[data-pane="model-usage"]'), cards = [...pane.children];
        const rects = cards.map(card => card.getBoundingClientRect());
        const columns = getComputedStyle(pane).gridTemplateColumns.split(' ').length;
        const fits = rects.every(rect => rect.left >= pane.getBoundingClientRect().left - 1 && rect.right <= pane.getBoundingClientRect().right + 1);
        mg.models = [{model:'模型', provider:'模拟', calls:1, ok_rate:1}]; renderModelStats();
        const fullWhenPopulated = getComputedStyle(pane).display !== 'grid';
        return {columns, width:pane.clientWidth, fits, fullWhenPopulated};
      } finally { mg.models = oldModels; routeRows = oldRows; routePage = oldPage; renderModelStats(); renderRouteLog(); }
    });
    assert.ok(emptyUsageLayout.fits && emptyUsageLayout.fullWhenPopulated && (emptyUsageLayout.width < 656 || emptyUsageLayout.columns === 2), '空使用记录布局或有数据时的全宽布局不正确');
    const routeLabel = await page.evaluate(() => {
      const old = mg.models;
      try {
        mg.models = [{model: 'mock-model', provider: 'mock', calls: 7, ok_rate: 0}];
        renderModelStats();
        const status = document.querySelector('#mg-models tr:last-child td:last-child');
        return {text: status.textContent, title: status.title};
      } finally { mg.models = old; renderModelStats(); }
    });
    assert.deepEqual(routeLabel, {text: '可尝试', title: '当前没有跳过原因，不代表已验证可用'}, '路由状态不能误报模型可用');
    const modelStatsPaging = await page.evaluate(() => {
      const saved = {models: mg.models, page: mgModelsPage};
      const input = document.querySelector('#mg-list .mg-name'), original = input.value;
      const rows = () => [...document.querySelectorAll('#mg-models tr')].slice(1);
      try {
        mg.models = Array.from({length:19}, (_,i) => ({model:`模型${i}-${'x'.repeat(80)}`,provider:'模拟',calls:i,ok_rate:.9})); mgModelsPage = 0; renderModelStats();
        input.value = '尚未提交的组名'; input.dispatchEvent(new Event('input',{bubbles:true}));
        const next = document.querySelector('#mg-models-pages [data-page=next]'); next.focus(); next.click();
        const middle = rows().length === 8 && rows()[0].textContent.includes('模型8-') && document.activeElement === next && input === document.querySelector('#mg-list .mg-name') && input.value === '尚未提交的组名';
        next.click(); next.click();
        const last = rows().length === 3 && rows()[0].textContent.includes('模型16-') && next.getAttribute('aria-disabled') === 'true';
        const fits = rows().every(row => row.scrollWidth <= row.clientWidth + 1);
        document.querySelector('#mg-models-pages [data-page=previous]').click();
        const back = rows()[0].textContent.includes('模型8-');
        mg.models = mg.models.slice(0,1); renderModelStats();
        const clamped = mgModelsPage === 0 && document.querySelector('#mg-models-pages').hidden && rows().length === 1 && input.value === '尚未提交的组名';
        return {middle,last,fits,back,clamped};
      } finally { input.value = original; mg.models = saved.models; mgModelsPage = saved.page; renderModelStats(); }
    });
    assert.deepEqual(modelStatsPaging, {middle:true,last:true,fits:true,back:true,clamped:true}, '模型统计分页、布局或组名草稿异常');
    const usageLoading = await page.evaluate(async () => {
      const old = {api, models:mgStatsModels, loaded:mgStatsLoaded, page:mgModelsPage, rows:routeRows, routePage}, pending = [], tick = () => new Promise(resolve => setTimeout(resolve,0));
      const input = document.querySelector('#mg-list .mg-name'), original = input.value, status = document.querySelector('#mg-models-status');
      api = (path,...args) => path === '/api/model_groups' ? new Promise((resolve,reject) => pending.push({resolve,reject})) : path === '/api/model_groups/log' ? Promise.resolve({rows:[]}) : old.api(path,...args);
      try {
        input.value = '未提交的组名'; input.dispatchEvent(new Event('input',{bubbles:true})); mgStatsLoaded = false; mgModelsPage = 0;
        const first = loadModelUsage(); await tick(); const loading = !status.hidden && status.textContent.includes('正在读取');
        pending.shift().reject(Error('模拟断线')); await first;
        const failed = status.textContent.includes('读取失败') && !status.textContent.includes('上次');
        const previous = loadModelUsage(), latest = loadModelUsage(); await tick();
        pending.shift().resolve({models:[{model:'旧记录',calls:1}]}); await previous;
        pending.shift().resolve({models:[{model:'新记录',calls:1}]}); await latest;
        const loaded = status.hidden && document.querySelector('#mg-models').textContent.includes('新记录') && input.value === '未提交的组名' && mgHasInputDraft();
        const retry = loadModelUsage(); await tick(); pending.shift().resolve({}); await retry;
        const stale = status.textContent.includes('上次读取') && document.querySelector('#mg-models').textContent.includes('新记录');
        return {loading,failed,loaded,stale};
      } finally {
        api = old.api; input.value = original; mgStatsLoaded = old.loaded; mgModelsPage = old.page; renderModelStats(old.models); routeRows = old.rows; routePage = old.routePage; routeRevision++; renderRouteLog(); status.hidden = true; status.textContent = '';
      }
    });
    assert.deepEqual(usageLoading, {loading:true,failed:true,loaded:true,stale:true}, '模型使用记录独立读取或草稿保护异常');
    const logPaging = await page.evaluate(async () => {
      const saved = {api, rows: routeRows, page: routePage};
      const row = i => ({t: 1700000000 + i, kind: 'main', used: `模型${i}-${'x'.repeat(120)}`, tried: [], why: `记录${i}`});
      const pending = [];
      api = (path, ...args) => path === '/api/model_groups/log' ? new Promise((resolve, reject) => pending.push({resolve, reject})) : saved.api(path, ...args);
      const next = document.querySelector('#mg-log-next'), prev = document.querySelector('#mg-log-prev');
      const state = () => ({count: document.querySelectorAll('#mg-log .mg-row').length, position: document.querySelector('#mg-log-position').textContent});
      try {
        routePage = 0;
        const stale = loadRouteLog(), latest = loadRouteLog();
        pending[1].resolve({rows: Array.from({length: 12}, (_, i) => row(i))}); await latest;
        pending[0].resolve({rows: []}); await stale;
        const initial = state().count === 5 && state().position === '1–5 / 12' && prev.getAttribute('aria-disabled') === 'true';
        next.focus(); next.click();
        const middle = state().count === 5 && state().position === '6–10 / 12' && document.activeElement === next;
        next.click(); next.click();
        const last = state().count === 2 && state().position === '11–12 / 12' && next.getAttribute('aria-disabled') === 'true' && document.activeElement === next;
        const fit = [...document.querySelectorAll('#mg-log .mg-row')].every(el => el.scrollWidth <= el.clientWidth + 1);
        prev.click();
        const back = state().position === '6–10 / 12';
        const refresh = loadRouteLog(); pending[2].resolve({rows: [row(1)]}); await refresh;
        const clamped = state().count === 1 && routePage === 0 && document.querySelector('#mg-log-pages').hidden;
        return {initial, middle, last, fit, back, clamped};
      } finally { api = saved.api; routeRows = saved.rows; routePage = saved.page; routeRevision++; renderRouteLog(); }
    });
    assert.deepEqual(logPaging, {initial:true, middle:true, last:true, fit:true, back:true, clamped:true}, '模型调用记录翻页、刷新或长名称布局不正确');
    const routeReadState = await page.evaluate(async () => {
      const old = {api, rows:routeRows, page:routePage, loaded:routeLoaded};
      let response = {rows:[{t:1700000000,kind:'main',used:'已有记录',tried:[]}]};
      api = async (path,...args) => path === '/api/model_groups/log' ? response : old.api(path,...args);
      const status = document.querySelector('#mg-log-status');
      try {
        routeLoaded = false; routeRows = []; routePage = 0; await loadRouteLog();
        response = {rows:[{kind:'main',used:'不完整记录'}]}; await loadRouteLog();
        const stale = !status.hidden && status.textContent.includes('上次读取') && document.querySelector('#mg-log').textContent.includes('已有记录') && !document.querySelector('#mg-log').textContent.includes('不完整记录');
        response = {rows:[]}; await loadRouteLog();
        return {stale,recovered:status.hidden && document.querySelector('#mg-log').textContent.includes('还没有记录')};
      } finally { api = old.api; routeRows = old.rows; routePage = old.page; routeLoaded = old.loaded; routeRevision++; renderRouteLog(); status.hidden = true; status.textContent = ''; }
    });
    assert.deepEqual(routeReadState, {stale:true,recovered:true}, '模型调用记录刷新失败未保留旧数据或恢复异常');
    // 固定测试行，不依赖隔离实例是否已有模型调用记录。
    const modelTableFits = await page.evaluate(() => {
      const table = document.querySelector('#mg-models');
      table.hidden = false;
      const labels = ['模型', '首字', '每秒写', '成功', '次数', '档次', '现在'];
      const values = ['a-very-long-model-name-for-layout-testing', '1.2 秒', '42 tok', '99%', '100', '好', '暂时不可用，请稍后重试'];
      table.innerHTML = '<tr>' + labels.map(x => `<th>${x}</th>`).join('') + '</tr><tr>' +
        values.map((x, i) => `<td data-label="${labels[i]}">${x}</td>`).join('') + '</tr>';
      const card = table.closest('.card').getBoundingClientRect();
      const fits = [...table.querySelectorAll('td')].every(td => {
        const r = td.getBoundingClientRect();
        return r.left >= card.left - 1 && r.right <= card.right + 1 && td.scrollWidth <= td.clientWidth + 1;
      });
      const numeric = [...table.querySelectorAll('tr:last-child td')].slice(1, 6);
      return fits && numeric.every(td => getComputedStyle(td).whiteSpace === 'nowrap');
    });
    assert.ok(modelTableFits, '模型实测数据超出卡片');
    await page.evaluate(() => { TAB_LOADERS['model-usage'] = window.savedModelUsageLoader; delete window.savedModelUsageLoader; });
    await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === '/api/brain' && r.request().method() === 'GET'),
      page.evaluate(() => document.querySelector('.set-tab[data-tab="brain"]').click()),
    ]);
    const brainHelp = await page.evaluate(async () => {
      const b = await api('/api/brain');
      renderBrain({ ...b, conf: { ...b.conf, enabled: false }, status: 'off', doing: null, tuning: false, job: {} });
      const input = document.querySelector('#brain-enabled');
      const help = document.querySelector('#brain-enable-help');
      const fits = () => {
        const r = help.getBoundingClientRect(), card = document.querySelector('#brain-card').getBoundingClientRect();
        return getComputedStyle(help).display !== 'none' && r.width > 0 && r.left >= card.left && r.right <= card.right && help.scrollWidth <= help.clientWidth + 1;
      };
      const offFits = fits();
      const labelled = input.getAttribute('aria-describedby') === help.id && help.textContent.includes('取决于配置') && help.textContent.includes('可能产生费用');
      renderBrain({ ...b, conf: { ...b.conf, enabled: true }, status: 'ready', status_text: '模拟运行', doing: null, tuning: false, job: {} });
      const onFits = fits();
      renderBrain(b); // 恢复隔离实例的显示，不保存也不启动引擎
      return { offFits, onFits, labelled };
    });
    assert.ok(brainHelp.offFits && brainHelp.onFits && brainHelp.labelled, '本地模型开启说明不可见、溢出或未关联开关');
    const brainEstimateDisclosure = await page.evaluate(async () => {
      const original = await api('/api/brain');
      const base = {...original, conf:{...original.conf,enabled:true}, status:'ready',doing:null,tuning:false,job:{}, under:true, lag:{ideal:20,real:4.5}, profile:{safe:true,parallel:1,ubatch:256}, broken:'模拟错误'};
      try {
        renderBrain(base);
        const text = document.querySelector('#brain-facts').textContent;
        const estimate = text.includes('粗略估算') && text.includes('记录的速度') && text.includes('不代表设备一定能达到');
        const caution = text.includes('仍需检查实际回答') && text.includes('原因尚未确定') && !text.includes('但答得对');
        renderBrain({...base,status:'starting',doing:{what:'开模型',secs:100},broken:'',under:false});
        const loading = document.querySelector('#brain-error').textContent.includes('取决于模型') && !document.querySelector('#brain-error').textContent.includes('15 分钟');
        return {estimate,caution,loading};
      } finally { clearTimeout(brainTimer); renderBrain(original); }
    });
    assert.deepEqual(brainEstimateDisclosure, {estimate:true,caution:true,loading:true}, '本地模型估算、自检或加载说明过于确定');
    const brainModelLayout = await page.evaluate(async () => {
      const original = await api('/api/brain'), oldPage = brainModelPage, details = document.querySelector('#brain-models-box'), oldOpen = details.open;
      const items = Array.from({length:10},(_,i) => ({path:`/fixture/model-${i}`,name:`model-${i}-${'x'.repeat(90)}`,verdict:'ok',speed:i === 4 ? 4.5 : 12,measured:i === 4,ability:20,why:'详情'.repeat(90)}));
      const fixture = {...original,conf:{...original.conf,enabled:true,exclude:[],gguf:''},status:'ready',doing:null,tuning:false,job:{},models:items};
      const visible = () => [...document.querySelectorAll('#brain-models > .brain-model')].filter(row => !row.hidden);
      try {
        brainModelPage = 0; renderBrain(fixture); details.open = true;
        const first = visible().length === 4 && document.querySelector('#brain-models-pages [role=status]').textContent.includes('1–4');
        const next = document.querySelector('#brain-models-pages [data-page=next]'); next.focus(); next.click();
        const paged = visible()[0].dataset.path.endsWith('4') && document.activeElement === next && visible()[0].textContent.includes('实测每秒写 4.5 tok');
        const fits = visible().every(row => row.scrollWidth <= row.clientWidth + 1 && [...row.children].every(child => child.getBoundingClientRect().right <= row.getBoundingClientRect().right + 1 && child.scrollWidth <= child.clientWidth + 1));
        const focused = visible()[0].querySelector('[data-brain-action=exclude]'); focused.focus();
        renderBrain({...fixture,models:[items[4],...items.filter((_,i)=>i!==4)]});
        const retained = document.activeElement.dataset.brainAction === 'exclude' && document.activeElement.closest('.brain-model').dataset.path === items[4].path && brainModelPage === 0;
        renderBrain({...fixture,models:items.slice(0,1)});
        const clamped = brainModelPage === 0 && document.querySelector('#brain-models-pages').hidden && visible().length === 1;
        return {first,paged,fits,retained,clamped};
      } finally { details.open = oldOpen; brainModelPage = oldPage; renderBrain(original); }
    });
    assert.deepEqual(brainModelLayout, {first:true,paged:true,fits:true,retained:true,clamped:true}, '本地模型分页、长名称、实测标记或刷新焦点异常');
    const brainSpeedSource = await page.evaluate(async () => {
      const original = await api('/api/brain'), old = {doing:brainDoing,hw:hwBars,days:brainDays};
      const current = {parallel:1,ubatch:256}, other = {parallel:1,ubatch:512};
      const base = {...original,conf:{...original.conf,enabled:true},model:{name:'模拟模型'},profile:current,status:'ready',doing:null,tuning:false,job:{},days:[],machine:{},chat_turns:null,speed_now:null,results:[{profile:other,real:1,write:35,read:100,turn:10}]};
      const text = () => document.querySelector('#bd-nums .bd-num.big').textContent;
      brainDoing = hwBars = brainDays = () => {};
      try {
        renderBrainDash(base); const missing = text().includes('还没测过') && !text().includes('35');
        renderBrainDash({...base,speed_now:{write:15.1,read:80,turn:20},speed_src:'real'});
        const historical = text().includes('15.1') && text().includes('历史最佳长测') && text().includes('配置可能不同');
        renderBrainDash({...base,results:[...base.results,{profile:current,write:7.5,read:60,turn:30}]});
        const short = text().includes('7.5') && text().includes('当前配置短测') && !text().includes('聊天长度实测');
        renderBrainDash({...base,chat_turns:{n:8,write_n:120,write_s:10,read_n:200,read_s:4,avg:18}});
        const chat = text().includes('12') && text().includes('平滑估算') && text().includes('配置可能不同');
        renderBrainDash({...base,results:[...base.results,{profile:current,real:1,write:9,read:65,turn:27}]});
        const measured = text().includes('9') && text().includes('当前配置按聊天长度实测');
        const unit = document.querySelector('#bd-nums .bd-note').textContent.includes('不固定对应');
        return {missing,historical,short,chat,measured,unit};
      } finally { clearTimeout(brainHwTimer); brainDoing = old.doing; hwBars = old.hw; brainDays = old.days; renderBrain(original); }
    });
    assert.deepEqual(brainSpeedSource, {missing:true,historical:true,short:true,chat:true,measured:true,unit:true}, '本地模型速度来源或当前配置标记异常');
    const brainDraft = await page.evaluate(async () => {
      const originalApi = api, originalInfo = await api('/api/brain'), originalFilled = brainFilled, originalDraft = new Map(brainDraftFields), originalConfirm = window.confirm;
      const ids = BRAIN_FORM_FIELDS, originalValues = Object.fromEntries(ids.map(id => { const e = document.getElementById(id); return [id, e.type === 'checkbox' ? e.checked : e.value]; }));
      const pending = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const fixture = { ...structuredClone(originalInfo), conf: { ...originalInfo.conf, enabled: true }, status: 'ready', status_text: '模拟运行', doing: null, tuning: false, job: {} };
      api = (path, body, ...args) => path === '/api/brain' && body !== undefined ? new Promise((resolve, reject) => pending.push({ body, resolve, reject })) : originalApi(path, body, ...args);
      const edit = (id, value) => { const e = document.getElementById(id); e.value = value; e.dispatchEvent(new Event('input', { bubbles: true })); };
      try {
        brainDraftFields.clear(); brainFilled = false; edit('brain-gguf', '/模拟/first.gguf'); edit('brain-engine', '/模拟/engine');
        renderBrain(fixture);
        const initial = document.querySelector('#brain-gguf').value === '/模拟/first.gguf' && document.querySelector('#brain-engine').value === '/模拟/engine' && uiPrefsReloadBlocked();
        const list = document.querySelector('#brain-gguf-list'); list.innerHTML = '<option value=""></option><option value="/模拟/other.gguf">模拟</option>';
        window.confirm = () => false; list.value = '/模拟/other.gguf'; list.dispatchEvent(new Event('change', { bubbles: true }));
        const rejected = document.querySelector('#brain-gguf').value === '/模拟/first.gguf' && list.value === '';
        document.querySelector('#brain-save').click(); await tick();
        const first = pending.shift(), busy = brainSavePending && document.querySelector('#brain-save').disabled;
        edit('brain-gguf', '/模拟/second.gguf'); first.resolve(structuredClone(fixture)); await tick();
        const newer = document.querySelector('#brain-gguf').value === '/模拟/second.gguf' && brainDraftFields.has('brain-gguf') && !brainDraftFields.has('brain-engine') && document.querySelector('#brain-result').textContent.includes('新的修改尚未保存');
        document.querySelector('#brain-save').click(); await tick(); pending.shift().reject(new Error('模拟失败')); await tick();
        const failed = brainDraftFields.has('brain-gguf') && document.querySelector('#brain-result').textContent.includes('模拟失败') && !brainSavePending;
        document.querySelector('#brain-save').click(); await tick(); pending.shift().resolve(structuredClone(fixture)); await tick();
        const saved = !brainDraftFields.size && !brainSavePending;
        return { initial, rejected, busy, newer, failed, saved, sent: first.body.gguf };
      } finally {
        api = originalApi; window.confirm = originalConfirm; brainFilled = originalFilled; brainSavePending = false; brainDraftFields.clear();
        for (const [id, revision] of originalDraft) brainDraftFields.set(id, revision);
        for (const id of ids) { const e = document.getElementById(id); if (e.type === 'checkbox') e.checked = originalValues[id]; else e.value = originalValues[id]; }
        document.querySelector('#brain-save').disabled = false; renderBrain(originalInfo);
      }
    });
    assert.deepEqual(brainDraft, { initial: true, rejected: true, busy: true, newer: true, failed: true, saved: true, sent: '/模拟/first.gguf' }, '本地模型设置草稿、保存竞争或失败保护不正确');
    const brainConcurrency = await page.evaluate(async () => {
      const oldApi = api, originalInfo = await api('/api/brain'), tick = () => new Promise(resolve => setTimeout(resolve, 0)), pending = [];
      const base = { ...structuredClone(originalInfo), conf: { ...originalInfo.conf, enabled: true }, status: 'ready', status_text: '初始状态', doing: null, tuning: false, job: {} };
      api = (path, body, ...args) => path === '/api/brain' ? new Promise((resolve, reject) => pending.push({ body, resolve, reject })) : oldApi(path, body, ...args);
      try {
        renderBrain(base); const stale = loadBrain(); await tick(); const oldRead = pending.shift();
        const op = brainAction('/api/brain', { thinking: 'on' }, '已保存'); await tick();
        const busy = brainOperationPending && uiPrefsReloadBlocked() && ['brain-enabled','brain-thinking','brain-save','brain-restart'].every(id => document.getElementById(id).disabled);
        oldRead.resolve({ ...base, status_text: '旧状态' }); await stale;
        const ignored = document.querySelector('#brain-state').textContent !== '旧状态';
        await brainAction('/api/brain', { thinking: 'off' }, '已保存'); const rejectedParallel = pending.length === 1;
        const updated = { ...base, status_text: '新状态', thinking: 'on' }; pending.shift().resolve(updated); await op;
        const done = !brainOperationPending && !document.querySelector('#brain-enabled').disabled && document.querySelector('#brain-state').textContent === '新状态' && document.querySelector('#brain-thinking').value === 'on';
        return { busy, ignored, rejectedParallel, done };
      } finally { api = oldApi; if (brainOperationPending) brainEndOperation(); brainSavePending = false; renderBrain(originalInfo); }
    });
    assert.deepEqual(brainConcurrency, { busy: true, ignored: true, rejectedParallel: true, done: true }, '本地模型并发或过期状态保护不正确');
    await page.click('.set-group[data-group="advanced"]');
    await page.click('.set-tab[data-tab="evals"]');
    const improvementNavigation = await page.evaluate(() => {
      const visible = id => !!document.getElementById(id).getClientRects().length;
      window.switchAuditImprovementTab = tab => { const loader = TAB_LOADERS[tab]; TAB_LOADERS[tab] = () => {}; showSettingsTab(tab); TAB_LOADERS[tab] = loader; };
      const learning = visible('evolve-card') && visible('dev-evals') && !visible('health-card') && !visible('repair-card');
      switchAuditImprovementTab('health');
      const health = visible('health-card') && visible('repair-card') && !visible('evolve-card') && !visible('dev-evals');
      switchAuditImprovementTab('evals');
      return {learning, health};
    });
    assert.deepEqual(improvementNavigation, {learning:true, health:true}, '体检修复与学习评估的分组不正确');
    await page.evaluate(() => document.querySelector('#dev-evals').open = true);
    const evalHelp = await page.evaluate(() => ['memory', 'talk', 'browser', 'memory-big'].every(key => {
      const button = document.querySelector(`#eval-${key}`), help = document.querySelector(`#eval-help-${key}`);
      const r = help.getBoundingClientRect(), card = document.querySelector('#dev-evals').getBoundingClientRect();
      return button.getAttribute('aria-describedby') === help.id && r.width > 0 && r.left >= card.left - 1 && r.right <= card.right + 1 && help.scrollWidth <= help.clientWidth + 1;
    }));
    assert.ok(evalHelp, '考试说明不可见、溢出或未关联对应按钮');
    const updateSafety = await page.evaluate(async () => {
      const old = {api, postYd}, requests = [], tick = () => new Promise(r => setTimeout(r,0));
      const version = {ok:true,version:'模拟',behind:1,news:[]};
      api = (path,body) => ['/api/ping','/api/updates'].includes(path) ? new Promise((resolve,reject) => requests.push({path,body,resolve,reject})) : old.api(path,body);
      postYd = (path) => new Promise((resolve,reject) => requests.push({path,resolve,reject}));
      try {
        clearTimeout(updateTimer); updatePending = updateUncertain = updateChecking = updateChecked = updateWaiting = updateExpectRestart = false; updateJobId = ''; updatePid = 0;
        const stale = checkUpdates(); await tick(); const action = applyUpdate(document.querySelector('#update-now')); await tick();
        const locked = updatePending && document.querySelector('#update-now').disabled && document.querySelector('#update-pill').disabled && uiPrefsReloadBlocked();
        requests.shift().resolve(version); await stale; const staleIgnored = updatePending;
        requests.shift().resolve({ok:true,later:true,job_id:'job-1',pid:111,restart:false,message:'已排队'}); await action; clearTimeout(updateTimer);
        const queued = updateWaiting && document.querySelector('#update-now').disabled && !document.querySelector('#update-action-check').hidden;
        const active = updateInspect(); await tick(); requests.shift().resolve({pid:111,update_activity:{id:'job-1',phase:'running'}}); await active; clearTimeout(updateTimer);
        const stillLocked = updateWaiting && document.querySelector('#update-now').disabled;
        const done = updateInspect(); await tick(); requests.shift().resolve({pid:111,update_activity:{id:'job-1',phase:'done',message:'完成'}}); await tick(); requests.shift().resolve(version); await done;
        const released = !updateWaiting && !updateUncertain && !document.querySelector('#update-now').disabled;
        const action2 = applyUpdate(document.querySelector('#update-now')); await tick(); requests.shift().reject(new Error('模拟断线')); await action2;
        const uncertain = updateUncertain && document.querySelector('#update-pill').disabled && document.querySelector('#update-action-status').textContent.includes('Git');
        const failed = updateInspect(); await tick(); requests.shift().reject(new Error('模拟读取失败')); await failed;
        const failedRead = updateUncertain && !updateChecked && document.querySelector('#update-action-reviewed').disabled;
        const review = updateInspect(); await tick(); requests.shift().resolve({pid:111,update_activity:{id:'other',phase:'done',message:'已结束'}}); await tick(); requests.shift().resolve(version); await review;
        const checked = updateUncertain && updateChecked && !document.querySelector('#update-action-reviewed').disabled;
        document.querySelector('#update-action-reviewed').click(); const reviewed = !updateUncertain && !document.querySelector('#update-now').disabled;
        return {locked,staleIgnored,queued,stillLocked,released,uncertain,failedRead,checked,reviewed};
      } finally {
        clearTimeout(updateTimer); api = old.api; postYd = old.postYd; updatePending = updateUncertain = updateChecking = updateChecked = updateWaiting = updateExpectRestart = false; updateJobId = ''; updatePid = 0; updateControls(); await checkUpdates();
      }
    });
    assert.deepEqual(updateSafety, {locked:true,staleIgnored:true,queued:true,stillLocked:true,released:true,uncertain:true,failedRead:true,checked:true,reviewed:true}, '更新排队、断线或互斥保护失败');
    await page.evaluate(() => switchAuditImprovementTab('health'));
    const healthSafety = await page.evaluate(async () => {
      const oldApi = api, pending = [], tick = () => new Promise(r => setTimeout(r,0));
      const fixture = {at:1765000000,overall:'warn',label:'注意',counts:{warn:1},tasks:1,items:[{key:'fixture',status:'warn',title:'模拟项目',value:'需要核对',label:'注意',detail:'模拟说明',why:'模拟原因'}]};
      api = (path,body) => path === '/api/checkup' || path === '/api/checkup/run' ? new Promise((resolve,reject) => pending.push({path,body,resolve,reject})) : oldApi(path,body);
      try {
        healthKnown = true; healthPending = healthUncertain = healthChecking = healthChecked = false; healthControls();
        renderHealth(fixture); const first = document.querySelector('#health-list summary'); first.click(); first.focus(); renderHealth(fixture);
        const preserved = document.querySelector('#health-list details').open && document.activeElement === document.querySelector('#health-list summary');
        const stale = loadHealth(); await tick(); document.querySelector('#health-run').click(); await tick();
        const locked = healthPending && document.querySelector('#health-run').disabled && uiPrefsReloadBlocked();
        pending.shift().resolve({...fixture,label:'旧结果'}); await stale;
        const staleIgnored = document.querySelector('#health-overall').textContent !== '旧结果';
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = healthUncertain && document.querySelector('#health-run').disabled && !document.querySelector('#health-check').hidden;
        await loadHealth(); const noRetry = pending.length === 0;
        document.querySelector('#health-check').click(); await tick(); pending.shift().reject(new Error('模拟读取失败')); await tick();
        const failedRead = healthUncertain && !healthChecked && document.querySelector('#health-reviewed').disabled;
        document.querySelector('#health-check').click(); await tick(); pending.shift().resolve(fixture); await tick();
        const checked = healthUncertain && healthChecked && document.querySelector('#health-list details').open;
        document.querySelector('#health-reviewed').click(); const reviewed = !healthUncertain && !document.querySelector('#health-run').disabled;
        return {preserved,locked,staleIgnored,uncertain,noRetry,failedRead,checked,reviewed};
      } finally {
        api = oldApi; healthPending = healthUncertain = healthChecking = healthChecked = false; healthControls(); await loadHealth();
      }
    });
    assert.deepEqual(healthSafety, {preserved:true,locked:true,staleIgnored:true,uncertain:true,noRetry:true,failedRead:true,checked:true,reviewed:true}, '体检读取、断线或展开状态保护失败');
    const healthReadState = await page.evaluate(async () => {
      const old = api, tick = () => new Promise(resolve => setTimeout(resolve,0));
      const fixture = {at:1765000000,overall:'ok',label:'正常',counts:{},tasks:1,items:[{key:'one',status:'ok',title:'旧体检',value:'正常',label:'正常',why:'检查'}]};
      let fail = false;
      api = async (path,...args) => path === '/api/checkup' ? (fail ? Promise.reject(Error('断线')) : fixture) : old(path,...args);
      try {
        healthKnown = true; healthUncertain = healthPending = healthChecking = false;
        await loadHealth(); fail = true; await loadHealth();
        const stale = !document.querySelector('#health-read-feedback').hidden && document.querySelector('#health-read-status').textContent.includes('上次') && document.querySelector('#health-list').textContent.includes('旧体检');
        fail = false; document.querySelector('#health-read-retry').click(); await tick();
        const recovered = document.querySelector('#health-read-feedback').hidden;
        return {stale,recovered};
      } finally { api = old; document.querySelector('#health-read-feedback').hidden = true; await loadHealth(); }
    });
    assert.deepEqual(healthReadState, {stale:true,recovered:true}, '体检刷新失败未标记旧数据或无法重试');
    const repairPaging = await page.evaluate(async () => {
      const oldApi = api;
      let items = [...Array.from({length:8}, (_, i) => ({id:`p${i}`,updated:1,status:'proposed',problem:`待处理${i}`,source:'him',t:1765000000,files:['mock.py']})),
        ...Array.from({length:7}, (_, i) => ({id:`o${i}`,updated:1,status:'applied',status_text:'已应用',problem:`历史${i}`,source:'him',t:1765000000,files:[]}))];
      api = async path => path === '/api/self_repair' ? {items,running:false} : path.startsWith('/api/self_repair/') ? {patch:'模拟差异'} : oldApi(path);
      const shown = selector => [...document.querySelectorAll(`${selector} > .repair-item`)].filter(x => !x.hidden).map(x => x.querySelector('.m-content').textContent);
      try {
        repairPages.current = repairPages.old = 0; await loadRepairs();
        document.querySelector('#repair-list button').click(); await new Promise(r => setTimeout(r,0));
        const next = document.querySelector('#repair-current-pages [data-page=next]'); next.focus(); next.click();
        document.querySelector('#repair-old-box').open = true; document.querySelector('#repair-old-pages [data-page=next]').click();
        const paged = shown('#repair-list').join() === '待处理3,待处理4,待处理5' && shown('#repair-old').join() === '历史3,历史4,历史5' && document.activeElement === next;
        await loadRepairs();
        const retained = shown('#repair-list')[0] === '待处理3' && shown('#repair-old')[0] === '历史3' && document.querySelector('#repair-old-box').open;
        document.querySelector('#repair-current-pages [data-page=previous]').click();
        const diff = document.querySelector('#repair-list .repair-diff');
        const preserved = !diff.hidden && diff.textContent === '模拟差异';
        items = items.slice(0,1); await loadRepairs();
        const clamped = repairPages.current === 0 && repairPages.old === 0 && document.querySelector('#repair-current-pages').hidden && shown('#repair-list').length === 1;
        return {paged, retained, preserved, clamped};
      } finally {
        api = oldApi; repairPages.current = repairPages.old = 0; document.querySelector('#repair-old-box').open = false; await loadRepairs();
      }
    });
    assert.deepEqual(repairPaging, {paged:true, retained:true, preserved:true, clamped:true}, '程序改动分页或查看状态异常');
    const repairSafety = await page.evaluate(async () => {
      const oldApi = api, pending = [], tick = () => new Promise(r => setTimeout(r,0));
      const item = {id:'fixture',updated:1,status:'proposed',problem:'模拟修复',source:'him',t:1765000000,files:['mock.py'],tests:'1 passed, 2 skipped\n模拟测试输出'};
      const fixture = {items:[item],running:false};
      api = (path,body) => path.startsWith('/api/self_repair') ? new Promise((resolve,reject) => pending.push({path,body,resolve,reject})) : oldApi(path,body);
      try {
        repairPending = repairUncertain = repairChecking = repairChecked = false; repairDiffLoading = 0;
        const first = loadRepairs(); await tick(); pending.shift().resolve(fixture); await first;
        const testDetails = document.querySelector('#repair-list .repair-tests');
        testDetails.open = true;
        const testOutput = testDetails.querySelector('pre').textContent === '1 passed, 2 skipped\n模拟测试输出' && !document.querySelector('#repair-list').textContent.includes('全部测试都过了');
        document.querySelector('#repair-list button').click(); await tick(); pending.shift().resolve({patch:'模拟改动'}); await tick();
        const see = document.querySelector('#repair-list button'); see.focus();
        const reload = loadRepairs(); await tick(); pending.shift().resolve(fixture); await reload;
        const diff = document.querySelector('#repair-list .repair-diff');
        const preserved = !diff.hidden && diff.textContent === '模拟改动' && document.activeElement.textContent === '收起改动' && document.querySelector('#repair-list .repair-tests').open && testOutput;
        const stale = loadRepairs(); await tick();
        document.querySelector('#repair-list .repair-action').click(); await tick();
        const locked = repairPending && [...document.querySelectorAll('.repair-action')].every(b => b.disabled) && uiPrefsReloadBlocked();
        pending.shift().resolve({items:[],running:false}); await stale;
        const staleIgnored = !!document.querySelector('#repair-list .repair-item');
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = repairUncertain && !document.querySelector('#repair-check').hidden && document.querySelector('#repair-action-status').textContent.includes('Git');
        await loadRepairs(); const noRetry = pending.length === 0;
        const failRead = loadRepairs(true); await tick(); pending.shift().reject(new Error('模拟断线')); await failRead;
        const failedRead = repairUncertain && !repairChecked && document.querySelector('#repair-reviewed').disabled;
        const check = loadRepairs(true); await tick(); pending.shift().resolve(fixture); await check;
        const checked = repairUncertain && repairChecked && !document.querySelector('#repair-reviewed').disabled && !document.querySelector('#repair-list .repair-diff').hidden;
        document.querySelector('#repair-reviewed').click(); const reviewed = !repairUncertain && !document.querySelector('#repair-list .repair-action').disabled;
        return {preserved,locked,staleIgnored,uncertain,noRetry,failedRead,checked,reviewed};
      } finally {
        api = oldApi; repairPending = repairUncertain = repairChecking = repairChecked = false; repairDiffLoading = 0; await loadRepairs();
      }
    });
    assert.deepEqual(repairSafety, {preserved:true,locked:true,staleIgnored:true,uncertain:true,noRetry:true,failedRead:true,checked:true,reviewed:true}, '自修复结果不明、并发或查看改动保护失败');
    await page.evaluate(() => switchAuditImprovementTab('evals'));
    const evalSafety = await page.evaluate(async () => {
      const old = {api, health:loadHealth, repairs:loadRepairs, evolve:renderEvolve, configured:state.configured, state:evalActionState, own:evalOwnAvailable};
      const pending = [], tick = () => new Promise(r => setTimeout(r,0));
      const fixture = status => ({suite:{count:1},status,reports:[],evolve:{}});
      api = (path,body) => path === '/api/evals' || path.startsWith('/api/evals/') ? new Promise((resolve,reject) => pending.push({path,body,resolve,reject})) : old.api(path,body);
      loadHealth = loadRepairs = renderEvolve = () => {}; state.configured = true;
      try {
        clearTimeout(evalTimer); evalActionState = {running:false}; evalOwnAvailable = true; evalActionPending = ''; evalActionUncertain = evalActionChecked = evalActionChecking = false; evalActionControls();
        const stale = loadEvals(); await tick(); const start = evalAction(false,{suite:'memory'}); await tick();
        const locked = evalStartIds.every(id => document.getElementById(id).disabled) && evalActionPending === 'start';
        pending.shift().resolve(fixture({running:false})); await stale;
        pending.shift().reject(new Error('模拟断线')); await start;
        const uncertain = evalActionUncertain && evalStartIds.every(id => document.getElementById(id).disabled) && uiPrefsReloadBlocked();
        await loadEvals(); const noRetry = pending.length === 0;
        const check = loadEvals(true); await tick(); pending.shift().resolve(fixture({running:true,run_id:'run-1',suite:'memory',total:2,results:[],current:''})); await check;
        const checked = evalActionChecked && evalActionUncertain && document.querySelector('#eval-stop').disabled;
        document.querySelector('#eval-action-reviewed').click(); clearTimeout(evalTimer);
        const stop = evalAction(true); await tick(); const request = pending.shift();
        const targeted = request.path === '/api/evals/stop' && request.body.expected_run_id === 'run-1';
        request.reject(new Error('模拟断线')); await stop;
        const stopUncertain = evalActionUncertain && document.querySelector('#eval-stop').disabled;
        return {locked,uncertain,noRetry,checked,targeted,stopUncertain};
      } finally {
        clearTimeout(evalTimer); api = old.api; loadHealth = old.health; loadRepairs = old.repairs; renderEvolve = old.evolve; state.configured = old.configured;
        evalActionState = old.state; evalOwnAvailable = old.own; evalActionPending = ''; evalActionUncertain = evalActionChecked = evalActionChecking = false; evalActionControls(); await loadEvals();
      }
    });
    assert.deepEqual(evalSafety, {locked:true,uncertain:true,noRetry:true,checked:true,targeted:true,stopUncertain:true}, '能力评估并发、停止身份或断线保护失败');
    const evalReadRecovery = await page.evaluate(async () => {
      const old = {api, evolve:renderEvolve, state:evalActionState, own:evalOwnAvailable};
      let fail = true;
      api = async (path,...args) => path === '/api/evals' ? (fail ? Promise.reject(new Error('模拟断线')) : {suite:{count:0},status:{running:false},reports:[],evolve:{}}) : old.api(path,...args);
      renderEvolve = () => {};
      try {
        evalActionState = {running:false}; evalOwnAvailable = true;
        await loadEvals();
        const stale = evalReadStale && !document.querySelector('#eval-read-feedback').hidden && evalStartIds.every(id => document.getElementById(id).disabled);
        fail = false; await loadEvals();
        const recovered = !evalReadStale && document.querySelector('#eval-read-feedback').hidden && !document.querySelector('#eval-run').disabled;
        return {stale,recovered};
      } finally {
        api = old.api; renderEvolve = old.evolve; evalActionState = old.state; evalOwnAvailable = old.own; evalReadStale = false; document.querySelector('#eval-read-feedback').hidden = true; evalActionControls(); learnUndoControls();
      }
    });
    assert.deepEqual(evalReadRecovery, {stale:true,recovered:true}, '评估读取失败未提示旧结果或重试未恢复');
    const evalIsolation = await page.evaluate(async () => {
      const old = {api, health:loadHealth, repairs:loadRepairs, evolve:renderEvolve, state:evalActionState};
      let healthCalls = 0, repairCalls = 0;
      loadHealth = () => { healthCalls++; }; loadRepairs = () => { repairCalls++; }; renderEvolve = () => {};
      api = async (path,...args) => path === '/api/evals' ? {suite:{count:0},status:{running:false},reports:[],evolve:{}} : old.api(path,...args);
      try { await loadEvals(); return {healthCalls,repairCalls}; }
      finally { api = old.api; loadHealth = old.health; loadRepairs = old.repairs; renderEvolve = old.evolve; evalActionState = old.state; }
    });
    assert.deepEqual(evalIsolation, {healthCalls:0,repairCalls:0}, '评估页刷新重复加载了体检或修复');
    const evalPresentation = await page.evaluate(async () => {
      const old = {api, health:loadHealth, repair:loadRepairs, evolve:renderEvolve, action:evalActionState, own:evalOwnAvailable, open:document.querySelector('#dev-evals').open, historyOpen:document.querySelector('#eval-history-box').open};
      const session = document.querySelector('#eval-session'), dev = document.querySelector('#dev-evals');
      const results = [{title:'模拟练习题',passed:false,category:'练习',seconds:1,failed:['模拟未通过']}];
      let fixture = {suite:{count:0,error:'固定题加载失败'},reports:[],evolve:{},status:{running:true,run_id:'fixture-run',suite:'own',total:2,results,current:'练习中'}};
      api = async path => path === '/api/evals' ? fixture : old.api(path);
      loadHealth = loadRepairs = renderEvolve = () => {}; dev.open = false;
      try {
        evalActionPending = ''; evalActionUncertain = evalActionChecking = false;
        await loadEvals(); clearTimeout(evalTimer);
        const running = !dev.open && !session.hidden && !!session.getClientRects().length && session.contains(document.querySelector('#eval-stop')) && !document.querySelector('#eval-stop').hidden && !document.querySelector('#eval-stop').disabled && document.querySelector('#eval-progress').textContent.includes('经验练习题');
        const separateError = !document.querySelector('#eval-suite-error').hidden && document.querySelector('#eval-suite-error').textContent.includes('固定题加载失败') && document.querySelector('#eval-progress').textContent.includes('正在进行');
        fixture = {...fixture, suite:{count:0}, status:{running:false,report_id:'fixture-report',suite:'own',total:1,results}};
        await loadEvals();
        const completed = !dev.open && !session.hidden && document.querySelector('#eval-stop').hidden && document.querySelector('#eval-results').textContent.includes('模拟练习题') && document.querySelector('#eval-progress').textContent.includes('完成');
        const manyResults = Array.from({length:12}, (_,i) => ({...results[0],title:`练习 ${i+1}`}));
        const reports = Array.from({length:12}, (_,i) => ({summary:{passed:1,total:1,model_calls:1,seconds:1},model:`模型 ${i+1}`,started:0,runtime:'测试',complete:true}));
        fixture = {...fixture, reports, status:{running:true,run_id:'many-run',suite:'own',total:12,results:manyResults,current:'练习中'}};
        await loadEvals(); clearTimeout(evalTimer);
        const visible = selector => [...document.querySelector(selector).children].filter(row => !row.hidden).length;
        const bounded = visible('#eval-results') === 5 && visible('#eval-history') === 5;
        const next = document.querySelector('#eval-results-pages [data-page=next]'); next.focus(); next.click();
        dev.open = true; document.querySelector('#eval-history-box').open = true;
        const historyNext = document.querySelector('#eval-history-pages [data-page=next]'); historyNext.click();
        await loadEvals(); clearTimeout(evalTimer);
        const retained = visible('#eval-results') === 5 && document.querySelector('#eval-results-pages [role=status]').textContent.includes('6–10') && document.querySelector('#eval-history-pages [role=status]').textContent.includes('6–10') && document.activeElement === next;
        fixture = {...fixture,status:{running:true,run_id:'new-run',suite:'own',total:12,results:manyResults}}; await loadEvals(); clearTimeout(evalTimer);
        const reset = document.querySelector('#eval-results-pages [role=status]').textContent.includes('1–5');
        fixture = {...fixture,reports:[],status:{running:false}}; await loadEvals();
        const empty = session.hidden && document.querySelector('#eval-suite-error').hidden;
        return {running,separateError,completed,bounded,retained,reset,empty};
      } finally {
        clearTimeout(evalTimer); api = old.api; loadHealth = old.health; loadRepairs = old.repair; renderEvolve = old.evolve; evalActionState = old.action; evalOwnAvailable = old.own; dev.open = old.open; document.querySelector('#eval-history-box').open = old.historyOpen; await loadEvals();
      }
    });
    assert.deepEqual(evalPresentation, {running:true,separateError:true,completed:true,bounded:true,retained:true,reset:true,empty:true}, '经验练习结果、翻页、停止按钮或固定题错误的位置异常');
    const learnedSafety = await page.evaluate(async () => {
      const oldApi = api, pending = [], tick = () => new Promise(r => setTimeout(r,0));
      const change = {id:'fixture-change',kind:'lesson',content:'模拟学习',at:1765000000,undone:false,retired:false,dropped:[]};
      const getButton = () => document.querySelector('.learn-undo-action');
      api = (path,body) => path === '/api/evolve/undo' || path === '/api/evolve' ? new Promise((resolve,reject) => pending.push({path,body,resolve,reject})) : oldApi(path,body);
      try {
        learnUndoPending = learnUndoUncertain = learnUndoChecking = learnUndoChecked = false; trialUndoPending = trialUndoUncertain = false;
        renderLearned([change]); getButton().focus(); renderLearned([change]);
        const focusPreserved = document.activeElement === getButton();
        getButton().click(); await tick();
        const locked = learnUndoPending && getButton().disabled && uiPrefsReloadBlocked();
        renderEvolve({week:{valid:0},status:{},count:0,cases:[],changes:[]});
        const held = !!getButton();
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = learnUndoUncertain && getButton().disabled && document.querySelector('#learn-undo-status').textContent.includes('部分记忆或技能');
        document.querySelector('#learn-undo-check').click(); await tick(); pending.shift().reject(new Error('模拟读取失败')); await tick();
        const failedRead = learnUndoUncertain && !learnUndoChecked && document.querySelector('#learn-undo-reviewed').disabled;
        document.querySelector('#learn-undo-check').click(); await tick(); pending.shift().resolve({changes:[change]}); await tick();
        const checked = learnUndoUncertain && learnUndoChecked && !document.querySelector('#learn-undo-reviewed').disabled;
        document.querySelector('#learn-undo-reviewed').click(); const reviewed = !learnUndoUncertain && !getButton().disabled;
        getButton().click(); await tick(); pending.shift().resolve({ok:true,change:{id:change.id,undone:true}}); await tick();
        const afterUndo = pending.shift(); const autoCheck = afterUndo.path === '/api/evolve'; afterUndo.resolve({changes:[{...change,undone:true}]}); await tick();
        const done = !learnUndoPending && !learnUndoUncertain && !getButton() && document.querySelector('#evolve-learned-old').textContent.includes('你撤回了');
        return {focusPreserved,locked,held,uncertain,failedRead,checked,reviewed,autoCheck,done};
      } finally {
        api = oldApi; learnUndoPending = learnUndoUncertain = learnUndoChecking = learnUndoChecked = false; trialUndoPending = trialUndoUncertain = false; await loadEvals();
      }
    });
    assert.deepEqual(learnedSafety, {focusPreserved:true,locked:true,held:true,uncertain:true,failedRead:true,checked:true,reviewed:true,autoCheck:true,done:true}, '学习记录撤回或断线保护失败');
    const learnedPaging = await page.evaluate(async () => {
      const more = document.querySelector('#evolve-learned-more'), oldOpen = more.open;
      const changes = Array.from({length:20}, (_,i) => ({id:`learn-${i}`,kind:'lesson',content:`学习记录${i}`,at:100-i,undone:i >= 17,retired:false,dropped:[]}));
      try {
        learnedPage = 0; renderLearned(changes); more.open = true;
        const nav = document.querySelector('#evolve-learned-pages'), next = nav.querySelector('[data-page=next]');
        const ids = () => [...document.querySelectorAll('#evolve-learned-old .learned-row')].map(row => row.dataset.changeId);
        const first = document.querySelectorAll('#evolve-learned .learned-row').length === 5 && ids().join() === 'learn-5,learn-6,learn-7,learn-8,learn-9';
        next.focus(); next.click(); renderLearned(changes);
        const retained = ids().join() === 'learn-10,learn-11,learn-12,learn-13,learn-14' && document.activeElement === next && nav.querySelector('[role=status]').textContent === '6–10 / 15';
        next.click();
        const last = ids().join() === 'learn-15,learn-16,learn-17,learn-18,learn-19' && next.getAttribute('aria-disabled') === 'true';
        renderLearned(changes.slice(0, 6));
        const clamped = learnedPage === 0 && ids().join() === 'learn-5' && nav.hidden;
        return {first,retained,last,clamped};
      } finally { more.open = oldOpen; learnedPage = 0; await loadEvals(); }
    });
    assert.deepEqual(learnedPaging, {first:true,retained:true,last:true,clamped:true}, '学习记录翻页、刷新或边界异常');
    const trialUndoSafety = await page.evaluate(async () => {
      const oldApi = api, oldToast = toast, notices = [], pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      const fixture = { week: { valid: 0 }, status: {}, count: 0, cases: [], changes: [], trial_undo: { model: '模拟模型', at: 1765000000 }, trials: [{ model: '模拟模型', at: 1765000000, n: 2, passed: 2, switch_pending: true }] };
      toast = text => notices.push(text);
      api = (path, body, ...args) => path === '/api/evolve/undo' ? new Promise((resolve, reject) => { calls.push(body); pending.push({ resolve, reject }); }) : oldApi(path, body, ...args);
      try {
        renderEvolve(fixture); const row = [...document.querySelectorAll('#evolve-score .hint')].find(x => x.textContent.includes('刚自动换过模型'));
        const [undo, review] = row.querySelectorAll('button'), status = row.querySelector('[role=status]');
        const pendingText = document.querySelector('#evolve-score').textContent.includes('切换结果尚未确认');
        undo.click(); await tick(); undo.click(); renderEvolve(fixture);
        const locked = calls.length === 1 && undo.disabled && trialUndoPending && uiPrefsReloadBlocked() && row.isConnected;
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = trialUndoUncertain && undo.disabled && !review.hidden && status.textContent.includes('未确认');
        renderEvolve(fixture); const held = row.isConnected;
        review.click(); const reviewed = !trialUndoUncertain && !undo.disabled && review.hidden;
        undo.click(); await tick(); pending.shift().resolve({ switch: { conflict: true, message: '模型已变化，未撤回' } }); await tick();
        const conflict = !undo.disabled && status.textContent.includes('未撤回');
        undo.click(); await tick(); pending.shift().resolve({ switch: { restored: '原模型', applied: false } }); await tick();
        const deferred = notices.some(t => t.includes('当前回答结束后生效'));
        return { locked, uncertain, held, reviewed, conflict, pendingText, deferred };
      } finally {
        trialUndoPending = false; trialUndoUncertain = false; api = oldApi; toast = oldToast;
        await loadEvals();
      }
    });
    assert.deepEqual(trialUndoSafety, { locked: true, uncertain: true, held: true, reviewed: true, conflict: true, pendingText: true, deferred: true }, '模型撤回的互斥或结果不明保护失败');
    const trialPaging = await page.evaluate(async () => {
      const records = Array.from({length:10}, (_,i) => ({model:`模型${i}`,at:1765000000+i,n:2,passed:1,switch_pending:i===0}));
      const fixture = {week:{valid:0},status:{},count:0,cases:[],changes:[],trials:records};
      const list = document.querySelector('#model-trial-list'), nav = document.querySelector('#model-trial-pages');
      try {
        modelTrialPage = 0; renderEvolve(fixture);
        const initial = list.children.length === 3 && list.firstElementChild.textContent.includes('模型9') && document.querySelector('#evolve-score').textContent.includes('切换结果尚未确认');
        const next = nav.querySelector('[data-page=next]'); next.focus(); next.click(); renderEvolve(fixture);
        const retained = list.children.length === 3 && list.firstElementChild.textContent.includes('模型6') && document.activeElement === next && nav.querySelector('[role=status]').textContent === '4–6 / 10';
        next.click(); next.click();
        const last = list.children.length === 1 && list.textContent.includes('模型0') && list.textContent.includes('尚未确认') && next.getAttribute('aria-disabled') === 'true';
        renderEvolve({...fixture,trials:records.slice(0,2)});
        const clamped = modelTrialPage === 0 && list.children.length === 2 && nav.hidden;
        renderEvolve({...fixture,trials:[]});
        const empty = document.querySelector('#model-trial-card').hidden;
        return {initial,retained,last,clamped,empty};
      } finally { modelTrialPage = 0; await loadEvals(); }
    });
    assert.deepEqual(trialPaging, {initial:true,retained:true,last:true,clamped:true,empty:true}, '模型试用记录分页或未确认状态异常');
    await page.evaluate(() => switchAuditImprovementTab('health'));
    await page.waitForSelector('#health-list .health-row');
    const healthFit = await page.evaluate(() => [...document.querySelectorAll('#health-list summary')].every(sum => {
      const row = sum.getBoundingClientRect();
      return [...sum.children].every(child => {
        const r = child.getBoundingClientRect();
        return r.left >= row.left - 1 && r.right <= row.right + 1 && child.scrollWidth <= child.clientWidth + 1;
      });
    }));
    assert.ok(healthFit, '体检项目在窄屏被挤压或溢出');
    await page.focus('#health-list summary');
    await page.keyboard.press('Enter');
    assert.equal(await page.$eval('#health-list .health-row', el => el.open), true, '体检说明不能键盘展开');
    assert.match(await page.$eval('#health-list .health-row', el => el.textContent), /测试说明能否展开/);
    await page.keyboard.press('Enter');
    assert.equal(await page.$eval('#health-list .health-row', el => el.open), false, '体检说明不能键盘收起');
    await page.evaluate(() => switchAuditImprovementTab('evals'));
    await page.waitForSelector('#evolve-learned .memory');
    const learnedFit = await page.evaluate(() => {
      const card = document.querySelector('#evolve-learned .memory'), body = card.querySelector('.m-body');
      return body.getBoundingClientRect().width >= Math.min(120, card.clientWidth * .6) && card.scrollWidth <= card.clientWidth + 1;
    });
    assert.ok(learnedFit, '学习记录正文被撤回按钮挤窄或溢出');
    assert.match(await page.$eval('#evolve-learned .evolve-reason', el => el.textContent), /没有核实的信息/);
    await page.evaluate(() => document.querySelector('#evolve-cases-box').open = true);
    assert.match(await page.$eval('#evolve-cases .evolve-reason', el => el.textContent), /过期的预算文件/);
    assert.ok(await page.$eval('#evolve-cases-box > summary b', el => { const r = el.getBoundingClientRect(); return r.height < 30; }), '题目标题被挤成多行');
    const casesPaging = await page.evaluate(() => {
      const box = document.querySelector('#evolve-cases'), savedNodes = [...box.childNodes], savedPage = evolveCasesPage;
      const cases = Array.from({length: 12}, (_, i) => ({title:`测试题${i}`, created: 1700000000, runs: i < 7 ? 0 : 1, last_passed:i >= 7}));
      const ev = {count:cases.length, cases};
      try {
        evolveCasesPage = 0; renderEvolveCases(ev, {});
        const rows = () => [...box.querySelectorAll('.memory .m-content')].map(row => row.textContent);
        const next = () => box.querySelector('[data-case-page="next"]'), prev = () => box.querySelector('[data-case-page="previous"]');
        const initial = rows().length === 5 && rows()[0] === '测试题0';
        next().focus(); next().click(); renderEvolveCases(ev, {});
        const middle = rows().length === 5 && rows()[0] === '测试题5' && document.activeElement.dataset.casePage === 'next';
        next().click(); next().click();
        const last = rows().length === 2 && next().getAttribute('aria-disabled') === 'true';
        prev().click(); const back = rows()[0] === '测试题5' && document.activeElement.dataset.casePage === 'previous';
        renderEvolveCases({count:1, cases:cases.slice(0,1)}, {});
        return {initial, middle, last, back, clamped: evolveCasesPage === 0 && box.querySelectorAll('.memory').length === 1};
      } finally { evolveCasesPage = savedPage; box.replaceChildren(...savedNodes); }
    });
    assert.deepEqual(casesPaging, {initial:true, middle:true, last:true, back:true, clamped:true}, '经验练习题翻页或焦点异常');
    const browserEvalLabel = await page.evaluate(() => {
      renderEvalStatus({running:false, report_id:'fixture', suite:'browser', total:1, results:[{passed:true, title:'模拟', seconds:1}]});
      const label = document.querySelector('#eval-progress').textContent; renderEvalStatus(null); return label;
    });
    assert.match(browserEvalLabel, /浏览器操作测试完成/);
    await page.evaluate(() => switchAuditImprovementTab('health'));
    await page.waitForSelector('#repair-list .memory');
    const repairFits = await page.evaluate(() => {
      const card = document.querySelector('#repair-list .memory'), body = card.querySelector('.m-body');
      return body.getBoundingClientRect().width >= Math.min(120, card.clientWidth * .6) && card.scrollWidth <= card.clientWidth + 1;
    });
    assert.ok(repairFits, '程序改动内容被操作按钮挤窄或溢出');
    const diffButton = '#repair-list .task-acts button:first-child';
    await page.focus(diffButton);
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => document.querySelector('#repair-list .repair-diff')?.hidden === false);
    assert.equal(await page.$eval(diffButton, el => el.getAttribute('aria-expanded')), 'true');
    assert.equal(await page.$eval('#repair-list .repair-diff', el => el.tabIndex), 0);
    await page.focus('#repair-list .repair-diff');
    await page.keyboard.press('ArrowRight');
    await page.waitForFunction(() => document.querySelector('#repair-list .repair-diff')?.scrollLeft > 0,
      { timeout: 2500 }).catch(() => { throw new Error('程序改动不能用键盘横向滚动'); });
    await page.focus(diffButton);
    await page.keyboard.press('Enter');
    assert.equal(await page.$eval(diffButton, el => el.getAttribute('aria-expanded')), 'false');
    await page.click('.set-group[data-group="account"]');
    await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === '/api/network' && r.request().method() === 'GET'),
      page.click('.set-tab[data-tab="network"]'),
    ]);
    await page.waitForFunction(() => !document.querySelector('#net-check').disabled);
    await page.select('#net-mode', 'manual');
    await page.type('#net-proxy', '127.0.0.1:12345');
    await page.$eval('#net-check', el => el.scrollIntoView({block: 'center'}));
    await page.waitForFunction(() => {
      const b = document.querySelector('#net-check'), r = b.getBoundingClientRect();
      return !b.disabled && document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === b;
    });
    await page.click('#net-check');
    await page.waitForSelector('#net-sites tr:nth-child(3)').catch(async error => {
      const detail = await page.evaluate(() => {
        const b = document.querySelector('#net-check'), r = b.getBoundingClientRect();
        const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
        return {disabled: b.disabled, result: document.querySelector('#net-result').textContent,
          button: [r.x, r.y, r.width, r.height], hit: hit?.outerHTML.slice(0, 300)};
      });
      throw new Error(`网络检测未显示结果：${JSON.stringify(detail)}; ${error.message}`);
    });
    assert.equal(await page.$eval('#net-mode', el => el.value), 'manual', '网络检测覆盖了未保存的代理模式');
    assert.equal(await page.$eval('#net-proxy', el => el.value), '127.0.0.1:12345', '网络检测覆盖了未保存的代理地址');
    assert.match(await page.$eval('#net-result', el => el.textContent), /1 个网站按已保存的路线连不上/, '检测结果没有按实际路线统计');
    await page.evaluate(() => loadNetwork());
    assert.equal(await page.$eval('#net-proxy', el => el.value), '127.0.0.1:12345', '重新打开网络页覆盖了未保存的代理地址');
    const networkFits = await page.evaluate(() => [...document.querySelectorAll('#net-sites td')].every(td => {
      const r = td.getBoundingClientRect(), card = document.querySelector('#net-card').getBoundingClientRect();
      return r.left >= card.left - 1 && r.right <= card.right + 1 && td.scrollWidth <= td.clientWidth + 1;
    }));
    assert.ok(networkFits, '网络检测表格溢出');
    if (width <= 600) assert.equal(await page.$eval('#net-sites tr:nth-child(2)', el => getComputedStyle(el).display), 'grid');
    const netSaveRace = await page.evaluate(async () => {
      const originalApi = api, pending = [], input = document.querySelector('#net-proxy');
      api = (path, body, ...args) => path === '/api/network' && body !== undefined ? new Promise(resolve => pending.push(resolve)) : originalApi(path, body, ...args);
      const tick = () => new Promise(resolve => setTimeout(resolve, 0));
      try {
        document.querySelector('#net-save').click(); await tick();
        input.value = '127.0.0.1:23456'; input.dispatchEvent(new Event('input', { bubbles: true }));
        pending.shift()({ mode: 'manual', manual: '127.0.0.1:12345', proxy: '', source: '' }); await tick();
        const first = { value: input.value, dirty: netDirty };
        document.querySelector('#net-save').click(); await tick();
        pending.shift()({ mode: 'manual', manual: '127.0.0.1:23456', proxy: '', source: '' }); await tick();
        return { first, second: { value: input.value, dirty: netDirty } };
      } finally { api = originalApi; netDirty = false; }
    });
    assert.deepEqual(netSaveRace.first, { value: '127.0.0.1:23456', dirty: true }, '保存旧代理时覆盖了新的编辑');
    assert.deepEqual(netSaveRace.second, { value: '127.0.0.1:23456', dirty: false }, '保存最新代理后没有解除未保存状态');
    const networkSafety = await page.evaluate(async () => {
      const originalApi = api, pending = [], payloads = [], input = document.querySelector('#net-proxy');
      const original = { value: input.value, mode: document.querySelector('#net-mode').value }, tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const fixture = manual => ({ mode: 'manual', manual, proxy: '', source: '', sites: [{ name: '模拟站点', direct: 12, proxy: null, route: 'direct' }] });
      api = (path, body, ...args) => path === '/api/network' || path === '/api/network/check' ? new Promise((resolve, reject) => { pending.push({ path, body, resolve, reject }); if (path === '/api/network' && body) payloads.push(body); }) : originalApi(path, body, ...args);
      const edit = value => { input.value = value; input.dispatchEvent(new Event('input', { bubbles: true })); };
      try {
        const oldLoad = loadNetwork(); await tick(); const read = pending.shift();
        document.querySelector('#net-check').click(); await tick(); const check = pending.shift();
        edit('127.0.0.1:31001'); document.querySelector('#net-save').click(); await tick();
        edit('127.0.0.1:31002'); document.querySelector('#net-save').click(); await tick();
        const queued = netSavePending === 2 && pending.length === 1 && document.querySelector('#net-check').disabled && uiPrefsReloadBlocked();
        check.resolve(fixture('old')); read.resolve(fixture('old')); await oldLoad; await tick();
        const ignored = input.value === '127.0.0.1:31002' && document.querySelector('#net-sites').hidden && !document.querySelector('#net-result').textContent.includes('按已保存的路线都能连上');
        pending.shift().reject(new Error('模拟保存失败')); await tick();
        const stopped = netUncertain && pending.length === 0 && netDirty && netSavePending === 0 && document.querySelector('#net-save').disabled && document.querySelector('#net-result').textContent.includes('没有发送');
        document.querySelector('#net-reload').click(); await tick(); pending.shift().reject(Error('读取失败')); await tick();
        const readFailed = netUncertain && document.querySelector('#net-result').textContent.includes('读取失败') && input.value === '127.0.0.1:31002';
        document.querySelector('#net-reload').click(); await tick(); pending.shift().resolve(fixture('127.0.0.1:31001')); await tick();
        const recovered = !netUncertain && netDirty && input.value === '127.0.0.1:31002' && !document.querySelector('#net-check').disabled && document.querySelector('#net-result').textContent.includes('可能再次变化');
        return { queued, ignored, stopped, readFailed, recovered, payloads: payloads.map(p => p.proxy) };
      } finally { api = originalApi; netDirty = false; netSavePending = 0; netCheckPending = false; netUncertain = false; netChecking = false; netKnown = true; netSaveQueue = Promise.resolve(); netControls(); input.value = original.value; document.querySelector('#net-mode').value = original.mode; }
    });
    assert.deepEqual(networkSafety, { queued: true, ignored: true, stopped: true, readFailed: true, recovered: true, payloads: ['127.0.0.1:31001'] }, '网络设置保存或过期测试结果不正确');
    const networkInitial = await page.evaluate(async () => {
      const originalApi = api, pending = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      api = (path, ...args) => path === '/api/network' ? new Promise((resolve,reject) => pending.push({resolve,reject})) : originalApi(path,...args);
      try {
        netKnown = false; netUncertain = false; netChecking = false; netControls();
        const read = loadNetwork(); await tick(); pending.shift().reject(Error('断线')); await read;
        const blocked = netUncertain && !netKnown && document.querySelector('#net-save').disabled && !document.querySelector('#net-reload').hidden;
        document.querySelector('#net-reload').click(); await tick(); pending.shift().resolve({mode:'off',manual:'',proxy:'',source:''}); await tick();
        const recovered = netKnown && !netUncertain && !document.querySelector('#net-save').disabled;
        return {blocked,recovered};
      } finally { api = originalApi; netKnown = true; netUncertain = false; netChecking = false; netControls(); }
    });
    assert.deepEqual(networkInitial, {blocked:true,recovered:true}, '网络设置首次读取失败没有正确恢复');
    const networkStale = await page.evaluate(async () => {
      const old = {api, dirty:netDirty, known:netKnown, uncertain:netUncertain, stale:netReadStale, value:document.querySelector('#net-proxy').value};
      const input = document.querySelector('#net-proxy'), pending = [], tick = () => new Promise(resolve => setTimeout(resolve,0));
      api = (path,...args) => path === '/api/network' ? new Promise((resolve,reject) => pending.push({resolve,reject})) : old.api(path,...args);
      try {
        netKnown = true; netUncertain = netReadStale = false; netDirty = true; input.value = '未保存的地址';
        const read = loadNetwork(); await tick(); pending.shift().reject(Error('断线')); await read;
        const stale = netReadStale && !netUncertain && document.querySelector('#net-save').disabled && document.querySelector('#net-check').disabled && !document.querySelector('#net-reload').hidden && document.querySelector('#net-result').textContent.includes('上次');
        document.querySelector('#net-reload').click(); await tick(); pending.shift().resolve({mode:'off',manual:'',proxy:'',source:''}); await tick();
        const recovered = !netReadStale && !netUncertain && !document.querySelector('#net-save').disabled && input.value === '未保存的地址' && document.querySelector('#net-result').textContent.includes('草稿');
        return {stale,recovered};
      } finally { api = old.api; netDirty = old.dirty; netKnown = old.known; netUncertain = old.uncertain; netReadStale = old.stale; input.value = old.value; netControls(); }
    });
    assert.deepEqual(networkStale, {stale:true,recovered:true}, '网络读取失败未保留草稿或未暂停旧状态操作');
    await page.evaluate(() => document.querySelector('.set-group[data-group="look"]').click());
    await page.evaluate(() => document.querySelector('.set-tab[data-tab="appearance"]').click());
    const themeLayout = await page.evaluate(() => [...document.querySelectorAll('.period-opts .theme-opt')].every(option => {
      const box = option.getBoundingClientRect();
      return [...option.querySelectorAll('input, img, b, small')].every(child => {
        const r = child.getBoundingClientRect();
        return r.left >= box.left - 1 && r.right <= box.right + 1 && r.top >= box.top - 1 && r.bottom <= box.bottom + 1;
      });
    }));
    assert.ok(themeLayout, '天色选项内容超出卡片');
    const themeColumns = await page.evaluate(() => {
      const grid = document.querySelector('.set-pane[data-pane="appearance"] .period-opts');
      return {width:grid.clientWidth, columns:getComputedStyle(grid).gridTemplateColumns.split(' ').length};
    });
    if (themeColumns.width >= 707) assert.equal(themeColumns.columns, 5, '宽面板天色选项应并排');
    const iconPreview = await page.evaluate(() => {
      const preview = document.querySelector('#desk-icon-card');
      const card = preview.closest('.card'), rect = card.getBoundingClientRect();
      const figures = [...preview.querySelectorAll('figure')];
      return {inThemeCard: !!card.querySelector('.period-opts'), count: figures.length,
        fits: figures.every(figure => {
          const r = figure.getBoundingClientRect();
          return r.left >= rect.left - 1 && r.right <= rect.right + 1 && r.top >= rect.top - 1 && r.bottom <= rect.bottom + 1;
        })};
    });
    assert.deepEqual(iconPreview, {inThemeCard:true, count:4, fits:true}, '天色图标预览位置或布局不正确');
    const appearanceLayout = await page.evaluate(() => {
      const grid = document.querySelector('.appearance-options'), rect = grid.getBoundingClientRect();
      const labels = [...grid.querySelectorAll('label')];
      return {width: rect.width, columns: getComputedStyle(grid).gridTemplateColumns.split(' ').length,
        visible: ['flow-logo','ui-calm','ui-model-name'].every(id => grid.querySelector(`#${id}`)) && labels.every(label => {
          const r = label.getBoundingClientRect(), text = label.querySelector('small');
          return r.width > 0 && r.left >= rect.left - 1 && r.right <= rect.right + 1 && (!text || (text.scrollHeight <= text.clientHeight + 1 && text.scrollWidth <= text.clientWidth + 1));
        })};
    });
    assert.ok(appearanceLayout.visible, '显示选项或说明被截断');
    assert.equal(appearanceLayout.columns, appearanceLayout.width >= 644 ? 2 : 1, '显示选项未按面板宽度排列');
    const themeRadio = await page.$('.period-opts input[name="ui-theme"]');
    await page.keyboard.press('Tab');
    await themeRadio.focus();
    assert.ok(await themeRadio.evaluate(el => el.matches(':focus-visible')), '天色选项无法用键盘聚焦');
    const deviceLayout = await page.evaluate(() => {
      return ['avatar', 'eyes'].map(tab => {
        showSettingsTab(tab);
        const card = document.querySelector(tab === 'avatar' ? '#avatar-card' : '#eyes-card');
        const details = card.querySelector('details.pi-how'), wasOpen = details.open; details.open = true;
        const grid = details.querySelector('.device-settings-grid'), bounds = grid.getBoundingClientRect();
        const fields = [...grid.querySelectorAll('.field')];
        const fits = fields.every(field => {
          const r = field.getBoundingClientRect(), input = field.querySelector('input, select'), i = input.getBoundingClientRect();
          return r.left >= bounds.left - 1 && r.right <= bounds.right + 1 && i.left >= r.left - 1 && i.right <= r.right + 1 && input.scrollWidth <= input.clientWidth + 1;
        });
        const columns = getComputedStyle(grid).gridTemplateColumns.split(' ').length;
        details.open = wasOpen;
        return {width:bounds.width, columns, fits, count:fields.length};
      });
    });
    assert.deepEqual(deviceLayout.map(x => x.count), [6,2], '设备设置字段缺失');
    for (const layout of deviceLayout) assert.ok(layout.fits && layout.columns === (layout.width >= 560 ? 2 : 1), '设备设置未按面板宽度排列');
    await page.evaluate(() => document.querySelector('.set-tab[data-tab="eyes"]').click());
    await page.click('#camera-to-hello');
    assert.ok(await page.evaluate(() => {
      const pane = document.querySelector('.set-pane[data-pane="perm"]');
      const header = document.querySelector('#hello-heading').getBoundingClientRect();
      const view = document.querySelector('#view-settings').getBoundingClientRect();
      return pane.classList.contains('active') && pane.contains(document.querySelector('#hello-enabled')) &&
        document.querySelector('.set-group[data-group="abilities"]').classList.contains('active') &&
        document.activeElement.id === 'hello-heading' && header.top >= view.top && header.bottom <= view.bottom &&
        !document.querySelector('.set-pane[data-pane="eyes"]').classList.contains('active');
    }), '摄像头页到操作确认的导航或焦点不正确');
    const permissionLayout = await page.evaluate(() => {
      const grid = document.querySelector('.permission-overview'), bounds = grid.getBoundingClientRect();
      const cards = [...grid.children];
      const inside = cards.every(card => {
        const r = card.getBoundingClientRect();
        return r.left >= bounds.left - 1 && r.right <= bounds.right + 1 && card.scrollWidth <= card.clientWidth + 1;
      });
      const warning = document.querySelector('#hello-enabled').closest('label').querySelector('small');
      return {inside, width: bounds.width, columns: getComputedStyle(grid).gridTemplateColumns.split(' ').length,
        warningVisible: warning.scrollHeight <= warning.clientHeight + 1 && warning.scrollWidth <= warning.clientWidth + 1};
    });
    assert.ok(permissionLayout.inside && permissionLayout.warningVisible, '文件与权限设置或操作确认说明被截断');
    assert.equal(permissionLayout.columns, permissionLayout.width >= 706 ? 2 : 1, '文件与权限未按面板宽度排列');
    const permissionSections = await page.evaluate(() => {
      const card = document.querySelector('.permission-settings'), access = document.querySelector('.permission-access'), task = document.querySelector('.permission-task');
      const style = getComputedStyle(card), contentWidth = card.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      const a = access.getBoundingClientRect(), t = task.getBoundingClientRect();
      const controls = [...card.querySelectorAll('input, select, button:not([hidden])')].filter(node => node.getClientRects().length);
      const fits = controls.every(node => {
        const rect = node.getBoundingClientRect(), parent = node.closest('.permission-access, .permission-task, .permission-settings').getBoundingClientRect();
        return rect.left >= parent.left - 1 && rect.right <= parent.right + 1;
      }) && access.scrollWidth <= access.clientWidth + 1 && task.scrollWidth <= task.clientWidth + 1;
      return {wide:contentWidth >= 720, sideBySide:t.left >= a.right, fits};
    });
    assert.ok(permissionSections.fits && permissionSections.wide === permissionSections.sideBySide, '权限与任务设置的分区或输入控件布局不正确：' + JSON.stringify(permissionSections));
    const optionLayout = await page.evaluate(() => {
      const grid = document.querySelector('.permission-options'), rect = grid.getBoundingClientRect();
      const options = [...grid.querySelectorAll('label')];
      return {wide: rect.width >= 660, columns: getComputedStyle(grid).gridTemplateColumns.split(' ').length,
        fits: options.every(label => label.scrollWidth <= label.clientWidth + 1 && label.scrollHeight <= label.clientHeight + 1),
        order: options.map(label => label.querySelector('input').id)};
    });
    assert.equal(optionLayout.columns, optionLayout.wide ? 2 : 1, '权限选项未按面板宽度排列');
    assert.ok(optionLayout.fits, '权限选项内容被截断');
    assert.deepEqual(optionLayout.order, ['p-shell', 'p-skill-scripts', 'p-read-out', 'p-write-out'], '权限选项顺序改变');
    const permissionWarnings = await page.evaluate(() => {
      const explanation = id => document.getElementById(id).closest('label').querySelector('small');
      const script = explanation('p-skill-scripts'), read = explanation('p-read-out'), write = explanation('p-write-out');
      const uncut = node => node.scrollHeight <= node.clientHeight + 1 && node.scrollWidth <= node.clientWidth + 1;
      const saveCard = document.querySelector('#perm-save').closest('.card');
      return [script, read, write].every(uncut) && script.textContent.includes('并非安全沙箱') &&
        read.textContent.includes('系统命令和外部工具不受此限制') && write.textContent.includes('不限制系统命令和外部工具') &&
        saveCard.textContent.includes('这里只保存权限和任务设置，不会更改模型连接') &&
        saveCard.querySelector('.settings-subhead').textContent.includes('任务运行与检查');
    });
    assert.ok(permissionWarnings, '权限边界或保存范围说明不完整');
    await page.evaluate(() => showSettingsTab('eyes'));
    await page.click('#eyes-card details summary');
    await page.waitForSelector('#cam-source', { visible: true });
    assert.deepEqual(await page.$$eval('#cam-source option', opts => opts.map(o => o.value)), ['auto', 'rgb', 'ir']);
    assert.equal(await page.$eval('#cam-source', el => el.getAttribute('aria-describedby')), 'cam-source-help');
    const cameraHelpFits = await page.$eval('#cam-source-help', el => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1);
    assert.ok(cameraHelpFits, '摄像头选择说明被截断');
    await page.select('#cam-source', 'ir'); // 只改当前表单，不保存、不启动摄像头
    assert.equal(await page.$eval('#cam-source', el => el.value), 'ir');
    await page.focus('.set-tab[data-tab="eyes"]');
    await new Promise(r => setTimeout(r, 2400)); // 跨过摄像头状态轮询，未保存的选择不能被覆盖
    assert.equal(await page.$eval('#cam-source', el => el.value), 'ir', '轮询覆盖了未保存的摄像头选择');
    await page.evaluate(() => { camDirty = false; }); // 测试夹具不实际保存摄像头设置
    const cameraSafety = await page.evaluate(async () => {
      const old = { api, fetch: window.fetch, create: URL.createObjectURL, revoke: URL.revokeObjectURL, source: document.querySelector('#cam-source').value };
      const pending = [], pictures = [], payloads = [], revoked = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const fixture = source => ({ settings: { enabled: false, source, index: 0, mirror: false }, status: {}, components: { installed: true }, face: {} });
      let made = 0;
      clearInterval(camTimer);
      api = (path, body, ...args) => path === '/api/camera' || path === '/api/camera/settings' ? new Promise((resolve, reject) => { if (body) payloads.push(body); pending.push({ path, resolve, reject }); }) : old.api(path, body, ...args);
      window.fetch = (url, ...args) => String(url).startsWith('/api/camera/snapshot?') ? new Promise((resolve, reject) => pictures.push({ resolve, reject })) : old.fetch(url, ...args);
      URL.createObjectURL = () => { made++; return 'blob:https://example.invalid/fixture-' + made; }; URL.revokeObjectURL = url => revoked.push(url);
      const source = document.querySelector('#cam-source'), img = document.querySelector('#cam-snap');
      const edit = value => { source.value = value; source.dispatchEvent(new Event('change', { bubbles: true })); };
      try {
        camDirty = false; closeCameraPeek();
        const oldRead = refreshCamera(); await tick(); const read = pending.shift();
        edit('rgb'); document.querySelector('#cam-save').click(); await tick();
        edit('ir'); document.querySelector('#cam-save').click(); await tick();
        const queued = camSavePending === 2 && pending.length === 1 && uiPrefsReloadBlocked();
        read.resolve(fixture('auto')); await oldRead;
        const staleIgnored = source.value === 'ir';
        pending.shift().resolve(fixture('rgb')); await tick();
        const afterFirst = source.value === 'ir' && camDirty && document.querySelector('#cam-result').textContent.includes('新的修改尚未保存');
        pending.shift().resolve(fixture('ir')); await tick();
        const afterSecond = !camDirty && camSavePending === 0 && document.querySelector('#cam-result').textContent === '已保存。';
        document.querySelector('#cam-peek').click(); await tick(); const initial = pictures.shift();
        document.querySelector('#cam-peek').click(); initial.resolve({ ok: true, blob: async () => new Blob(['模拟']) }); await tick();
        const closedPending = img.hidden && !img.hasAttribute('src') && made === 0 && !camPeekLoading;
        document.querySelector('#cam-peek').click(); await tick(); pictures.shift().resolve({ ok: true, blob: async () => new Blob(['模拟']) }); await tick();
        const opened = !img.hidden && made === 1;
        document.querySelector('#cam-peek').click();
        const closedVisible = img.hidden && !img.hasAttribute('src') && revoked.length === 1;
        document.querySelector('#cam-peek').click(); await tick(); const inFlight = pictures.shift();
        renderCamera(fixture('ir')); inFlight.resolve({ ok: true, blob: async () => new Blob(['模拟']) }); await tick();
        const disabledCloses = img.hidden && !img.hasAttribute('src') && made === 1 && !camPeekLoading;
        return { queued, staleIgnored, afterFirst, afterSecond, closedPending, opened, closedVisible, disabledCloses, sent: payloads.map(p => p.source) };
      } finally {
        old.revoke && closeCameraPeek(); api = old.api; window.fetch = old.fetch; URL.createObjectURL = old.create; URL.revokeObjectURL = old.revoke;
        source.value = old.source; camDirty = false; camSavePending = 0; camSaveQueue = Promise.resolve();
      }
    });
    assert.deepEqual(cameraSafety, { queued: true, staleIgnored: true, afterFirst: true, afterSecond: true, closedPending: true, opened: true, closedVisible: true, disabledCloses: true, sent: ['rgb','ir'] }, '摄像头保存或预览关闭竞争不正确');
    const avatarEdits = await page.evaluate(async () => {
      const originalApi = api, pending = [], payloads = [];
      const fixture = host => ({ settings: { enabled: false, host, port: 11111, body_port: 11112, subject: 'YuanDai', lip_delay_ms: 0, head_motion: 1 }, sender: {}, face: {} });
      api = (path, body, ...args) => path === '/api/avatar/settings' ? new Promise(resolve => { payloads.push(body); pending.push(resolve); }) : originalApi(path, body, ...args);
      const tick = () => new Promise(resolve => setTimeout(resolve, 0));
      try {
        avatarDirty = false; renderAvatar(fixture('server.example'));
        const host = document.querySelector('#av-host'); host.value = 'first.example'; host.dispatchEvent(new Event('input', { bubbles: true }));
        document.querySelector('.set-tab[data-tab="eyes"]').focus(); renderAvatar(fixture('server.example'));
        const afterPoll = { host: host.value, dirty: avatarDirty, status: document.querySelector('#av-status').textContent };
        document.querySelector('#av-save').click(); await tick();
        host.value = 'second.example'; host.dispatchEvent(new Event('input', { bubbles: true }));
        pending.shift()(fixture('first.example')); await tick();
        const afterFirst = { host: host.value, dirty: avatarDirty, result: document.querySelector('#av-result').textContent };
        document.querySelector('#av-save').click(); await tick(); pending.shift()(fixture('second.example')); await tick();
        const afterSecond = { host: host.value, dirty: avatarDirty, result: document.querySelector('#av-result').textContent };
        return { afterPoll, afterFirst, afterSecond, payloads };
      } finally { api = originalApi; avatarDirty = false; }
    });
    assert.deepEqual(avatarEdits.afterPoll, { host: 'first.example', dirty: true, status: '没有打开。' }, '形象轮询覆盖了未保存设置或未更新状态');
    assert.deepEqual(avatarEdits.afterFirst, { host: 'second.example', dirty: true, result: '已保存提交的设置；新的修改尚未保存。' });
    assert.deepEqual(avatarEdits.afterSecond, { host: 'second.example', dirty: false, result: '已保存。' });
    assert.deepEqual(avatarEdits.payloads.map(p => p.host), ['first.example', 'second.example']);
    const avatarSafety = await page.evaluate(async () => {
      const originalApi = api, pending = [], sent = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const old = { host: document.querySelector('#av-host').value, enabled: document.querySelector('#av-enabled').checked };
      const fixture = (host, enabled = false) => ({ settings: { enabled, host, port: 11111, body_port: 11112, subject: 'YuanDai', lip_delay_ms: 0, head_motion: 1 }, sender: { error: '', target: 'fixture', subject: 'fixture', body: {} }, face: { state: 'idle' } });
      clearInterval(avatarTimer);
      api = (path, body, ...args) => ['/api/avatar','/api/avatar/settings','/api/avatar/test'].includes(path) ? new Promise((resolve, reject) => { sent.push({ path, body }); pending.push({ path, resolve, reject }); }) : originalApi(path, body, ...args);
      const host = document.querySelector('#av-host'), enabled = document.querySelector('#av-enabled');
      const edit = value => { host.value = value; host.dispatchEvent(new Event('input', { bubbles: true })); };
      try {
        avatarDirty = false; enabled.checked = false;
        const reading = refreshAvatar(); await tick(); const stale = pending.shift();
        edit('first.example'); document.querySelector('#av-save').click(); await tick();
        edit('second.example'); document.querySelector('#av-save').click(); await tick();
        const queued = avatarSavePending === 2 && pending.length === 1 && uiPrefsReloadBlocked();
        stale.resolve(fixture('stale.example')); await reading;
        const staleIgnored = host.value === 'second.example';
        pending.shift().resolve(fixture('first.example')); await tick();
        const first = host.value === 'second.example' && avatarDirty && document.querySelector('#av-result').textContent.includes('新的修改尚未保存');
        pending.shift().resolve(fixture('second.example')); await tick();
        const second = !avatarDirty && avatarSavePending === 0;
        enabled.checked = true; edit('test.example'); document.querySelector('#av-test').click(); await tick();
        const testing = avatarTestPending && document.querySelector('#av-test').disabled && uiPrefsReloadBlocked();
        edit('newer.example'); pending.shift().resolve(fixture('test.example', true)); await tick();
        const noTest = !avatarTestPending && !sent.some(x => x.path === '/api/avatar/test') && document.querySelector('#av-result').textContent.includes('未发送测试');
        document.querySelector('#av-test').click(); await tick(); pending.shift().resolve(fixture('newer.example', true)); await tick();
        const testCall = pending.shift(); testCall.reject(new Error('模拟连接中断')); await tick();
        const uncertain = !avatarTestPending && avatarTestUncertain && document.querySelector('#av-test').disabled && !document.querySelector('#av-test-reviewed').hidden && document.querySelector('#av-result').textContent.includes('测试结果未确认') && sent.filter(x => x.path === '/api/avatar/test').length === 1;
        document.querySelector('#av-test').click(); await tick();
        const noRetry = sent.filter(x => x.path === '/api/avatar/test').length === 1;
        document.querySelector('#av-test-reviewed').click();
        const reviewed = !avatarTestUncertain && !document.querySelector('#av-test').disabled && document.querySelector('#av-result').textContent.includes('可能仍在处理');
        return { queued, staleIgnored, first, second, testing, noTest, uncertain, noRetry, reviewed, hosts: sent.filter(x => x.path === '/api/avatar/settings').map(x => x.body.host) };
      } finally { api = originalApi; avatarDirty = false; avatarSavePending = 0; avatarTestPending = false; avatarSaveQueue = Promise.resolve(); avatarTestUncertain = false; avatarControls(); host.value = old.host; enabled.checked = old.enabled; }
    });
    assert.deepEqual(avatarSafety, { queued: true, staleIgnored: true, first: true, second: true, testing: true, noTest: true, uncertain: true, noRetry: true, reviewed: true, hosts: ['first.example','second.example','test.example','newer.example'] }, 'UE5 形象保存或测试竞争不正确');
    const deviceSaveUncertain = await page.evaluate(async () => {
      const originalApi = api, tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const oldHost = document.querySelector('#av-host').value, oldSource = document.querySelector('#cam-source').value;
      const avatar = {settings:{enabled:false,host:'server.example',port:11111,body_port:11112,subject:'YuanDai',lip_delay_ms:0,head_motion:1},sender:{},face:{}};
      const camera = {settings:{enabled:false,source:'rgb',index:0,mirror:false},status:{},components:{installed:true},face:{}};
      const pending = [], calls = [];
      clearInterval(avatarTimer); clearInterval(camTimer);
      api = (path, body, ...args) => ['/api/avatar/settings','/api/avatar','/api/camera/settings','/api/camera'].includes(path)
        ? new Promise((resolve,reject) => { calls.push({path,body}); pending.push({path,resolve,reject}); }) : originalApi(path,body,...args);
      try {
        const host = document.querySelector('#av-host'); host.value = '草稿.example'; host.dispatchEvent(new Event('input', {bubbles:true}));
        const a1 = saveAvatar().catch(() => {}); await tick();
        host.value = '下一草稿.example'; host.dispatchEvent(new Event('input', {bubbles:true}));
        const a2 = saveAvatar().catch(() => {}); await tick(); pending.shift().reject(Error('断线')); await a1; await a2; await tick();
        const avBlocked = avatarUncertain && avatarDirty && pending.length === 0 && calls.filter(c => c.path === '/api/avatar/settings').length === 1 && document.querySelector('#av-save').disabled && host.value === '下一草稿.example';
        document.querySelector('#av-check').click(); await tick(); pending.shift().reject(Error('读取失败')); await tick();
        const avReadFailed = avatarUncertain && document.querySelector('#av-result').textContent.includes('读取失败');
        document.querySelector('#av-check').click(); await tick(); pending.shift().resolve(avatar); await tick();
        const avRecovered = !avatarUncertain && avatarDirty && host.value === '下一草稿.example' && document.querySelector('#av-result').textContent.includes('可能稍后生效');
        const source = document.querySelector('#cam-source');
        const snapshot = document.querySelector('#cam-snap'); snapshot.hidden = false; snapshot.src = 'data:image/png;base64,AA==';
        source.value = 'rgb'; source.dispatchEvent(new Event('change', {bubbles:true}));
        const c1 = saveCamera().catch(() => {}); await tick(); source.value = 'ir'; source.dispatchEvent(new Event('change', {bubbles:true}));
        const c2 = saveCamera().catch(() => {}); await tick(); pending.shift().reject(Error('断线')); await c1; await c2; await tick();
        const camBlocked = camUncertain && camDirty && pending.length === 0 && calls.filter(c => c.path === '/api/camera/settings').length === 1 && document.querySelector('#cam-save').disabled && document.querySelector('#cam-peek').disabled && snapshot.hidden && !snapshot.hasAttribute('src') && source.value === 'ir';
        document.querySelector('#cam-check').click(); await tick(); pending.shift().reject(Error('读取失败')); await tick();
        const camReadFailed = camUncertain && document.querySelector('#cam-result').textContent.includes('读取失败');
        document.querySelector('#cam-check').click(); await tick(); pending.shift().resolve(camera); await tick();
        const camRecovered = !camUncertain && camDirty && source.value === 'ir' && document.querySelector('#cam-result').textContent.includes('可能稍后生效');
        return {avBlocked,avReadFailed,avRecovered,camBlocked,camReadFailed,camRecovered};
      } finally {
        api = originalApi; document.querySelector('#av-host').value = oldHost; document.querySelector('#cam-source').value = oldSource;
        avatarDirty = false; avatarUncertain = false; avatarChecking = false; avatarTestUncertain = false; avatarSavePending = 0; avatarSaveQueue = Promise.resolve(); avatarControls();
        camDirty = false; camUncertain = false; camChecking = false; camSavePending = 0; camSaveQueue = Promise.resolve(); camControls();
      }
    });
    assert.deepEqual(deviceSaveUncertain, {avBlocked:true,avReadFailed:true,avRecovered:true,camBlocked:true,camReadFailed:true,camRecovered:true}, '形象或摄像头设置断线恢复不正确');
    const helloSafety = await page.evaluate(async () => {
      const old = {api, known:helloKnown, uncertain:helloUncertain, testUncertain:helloTestUncertain, checked:document.querySelector('#hello-enabled').checked};
      const pending = [], calls = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const fixture = enabled => ({settings:{enabled}, available:true, reason:'模拟可用'});
      const checkbox = document.querySelector('#hello-enabled');
      api = (path, body, ...args) => ['/api/hello','/api/hello/settings','/api/hello/test'].includes(path)
        ? new Promise((resolve,reject) => { calls.push({path,body}); pending.push({path,resolve,reject}); }) : old.api(path,body,...args);
      try {
        helloKnown = false; helloUncertain = false; helloTestUncertain = false; helloPending = false; helloControls();
        const load = loadHello(); await tick(); pending.shift().reject(Error('读取失败')); await load;
        const initialFailed = !helloKnown && helloUncertain && checkbox.disabled && !document.querySelector('#hello-check').hidden;
        document.querySelector('#hello-check').click(); await tick(); pending.shift().resolve(fixture(true)); await tick();
        const initialRecovered = helloKnown && !helloUncertain && checkbox.checked && !checkbox.disabled;
        checkbox.click(); await tick();
        const saving = helloPending && checkbox.disabled && checkbox.checked && document.querySelector('#hello-test').disabled && calls.at(-1).body.enabled === false;
        document.querySelector('#hello-test').click(); checkbox.click();
        const noConcurrent = pending.length === 1 && calls.filter(c => c.path === '/api/hello/settings').length === 1 && calls.every(c => c.path !== '/api/hello/test');
        pending.shift().reject(Error('断线')); await tick();
        const uncertain = helloUncertain && checkbox.disabled && checkbox.checked && uiPrefsReloadBlocked();
        document.querySelector('#hello-check').click(); await tick(); pending.shift().reject(Error('读取失败')); await tick();
        const readFailed = helloUncertain && checkbox.disabled && document.querySelector('#hello-result').textContent.includes('读取失败');
        document.querySelector('#hello-check').click(); await tick(); pending.shift().resolve(fixture(false)); await tick();
        const recovered = !helloUncertain && !checkbox.checked && !checkbox.disabled && document.querySelector('#hello-result').textContent.includes('可能稍后生效');
        document.querySelector('#hello-test').click(); await tick(); pending.shift().reject(Error('断线')); await tick();
        const testBlocked = helloTestUncertain && document.querySelector('#hello-test').disabled && !document.querySelector('#hello-test-reviewed').hidden;
        document.querySelector('#hello-test').click(); await tick(); const noTestRetry = calls.filter(c => c.path === '/api/hello/test').length === 1;
        document.querySelector('#hello-test-reviewed').click();
        const reviewed = !helloTestUncertain && !document.querySelector('#hello-test').disabled;
        return {initialFailed,initialRecovered,saving,noConcurrent,uncertain,readFailed,recovered,testBlocked,noTestRetry,reviewed};
      } finally {
        api = old.api; helloKnown = old.known; helloPending = false; helloUncertain = old.uncertain; helloTestUncertain = old.testUncertain; helloRevision++;
        checkbox.checked = old.checked; helloControls();
      }
    });
    assert.deepEqual(helloSafety, {initialFailed:true,initialRecovered:true,saving:true,noConcurrent:true,uncertain:true,readFailed:true,recovered:true,testBlocked:true,noTestRetry:true,reviewed:true}, 'Windows Hello 异步设置保护不正确');
    const installSafety = await page.evaluate(async () => {
      const old = {api, fetch:window.fetch}, tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const pending = [], sends = [];
      api = (path, body, ...args) => ['/api/voice','/api/camera'].includes(path)
        ? new Promise((resolve,reject) => pending.push({path,resolve,reject})) : old.api(path,body,...args);
      window.fetch = (path, options, ...args) => ['/api/voice/install','/api/camera/install'].includes(path)
        ? (sends.push(path), Promise.resolve(new Response('data: {"type":"log","line":"模拟安装中"}\n\n'))) : old.fetch(path,options,...args);
      try {
        voiceInstalling = false; voiceInstallUncertain = false; voiceInstallChecked = false; voiceInstallChecking = false; voiceInstallControls();
        document.querySelector('#voice-install-btn').click(); await tick(); await tick();
        const voiceBlocked = voiceInstallUncertain && document.querySelector('#voice-install-btn').disabled && !document.querySelector('#voice-install').hidden && document.querySelector('#voice-install-reviewed').disabled && uiPrefsReloadBlocked();
        document.querySelector('#voice-install-btn').click(); document.querySelector('#voice-install-reviewed').click();
        const voiceNoRetry = sends.filter(p => p === '/api/voice/install').length === 1 && voiceInstallUncertain;
        document.querySelector('#voice-install-check').click(); await tick(); pending.shift().reject(Error('读取失败')); await tick();
        const voiceCheckFailed = voiceInstallUncertain && !voiceInstallChecked && document.querySelector('#voice-install-reviewed').disabled;
        document.querySelector('#voice-install-check').click(); await tick(); pending.shift().resolve({installed:true}); await tick();
        const voiceChecked = voiceInstallChecked && document.querySelector('#voice-install-text').textContent.includes('可能仍在运行') && !document.querySelector('#voice-install-reviewed').disabled;
        document.querySelector('#voice-install-reviewed').click(); const voiceReviewed = !voiceInstallUncertain && !document.querySelector('#voice-install-btn').disabled;
        camInstalling = false; camInstallUncertain = false; camInstallChecked = false; camInstallChecking = false; camInstallControls();
        document.querySelector('#cam-install-btn').click(); await tick(); await tick();
        const camBlocked = camInstallUncertain && document.querySelector('#cam-install-btn').disabled && !document.querySelector('#cam-install').hidden && document.querySelector('#cam-install-reviewed').disabled && uiPrefsReloadBlocked();
        document.querySelector('#cam-install-btn').click(); document.querySelector('#cam-install-reviewed').click();
        const camNoRetry = sends.filter(p => p === '/api/camera/install').length === 1 && camInstallUncertain;
        document.querySelector('#cam-install-check').click(); await tick(); pending.shift().reject(Error('读取失败')); await tick();
        const camCheckFailed = camInstallUncertain && !camInstallChecked && document.querySelector('#cam-install-reviewed').disabled;
        document.querySelector('#cam-install-check').click(); await tick(); pending.shift().resolve({components:{installed:false}}); await tick();
        const camChecked = camInstallChecked && document.querySelector('#cam-install-text').textContent.includes('可能仍在运行') && !document.querySelector('#cam-install-reviewed').disabled;
        document.querySelector('#cam-install-reviewed').click(); const camReviewed = !camInstallUncertain && !document.querySelector('#cam-install-btn').disabled;
        return {voiceBlocked,voiceNoRetry,voiceCheckFailed,voiceChecked,voiceReviewed,camBlocked,camNoRetry,camCheckFailed,camChecked,camReviewed};
      } finally {
        api = old.api; window.fetch = old.fetch;
        voiceInstalling = false; voiceInstallUncertain = false; voiceInstallChecked = false; voiceInstallChecking = false; voiceInstallControls();
        camInstalling = false; camInstallUncertain = false; camInstallChecked = false; camInstallChecking = false; camInstallControls();
      }
    });
    assert.deepEqual(installSafety, {voiceBlocked:true,voiceNoRetry:true,voiceCheckFailed:true,voiceChecked:true,voiceReviewed:true,camBlocked:true,camNoRetry:true,camCheckFailed:true,camChecked:true,camReviewed:true}, '组件安装断线后的核对保护不正确');
    await page.evaluate(() => document.querySelector('.set-group[data-group="voice"]').click());
    await page.locator('.set-tab[data-tab=voice]').click();
    await new Promise(r => setTimeout(r, 600));
    const more = await page.$('.voice-row .voice-actions button[aria-label$="更多操作"]');
    if (more) {
      await more.click();
      assert.equal(await more.evaluate(el => el.closest('.voice-row').querySelector('.voice-more').hidden), false, '声音更多操作没有展开');
      await more.click();
      assert.equal(await more.evaluate(el => el.closest('.voice-row').querySelector('.voice-more').hidden), true, '声音更多操作没有收起');
      const grouped = await more.evaluate(el => {
        const row = el.closest('.voice-row'), actions = row.querySelector('.voice-actions');
        const r = row.getBoundingClientRect(), a = actions.getBoundingClientRect();
        return a.left >= r.left - 1 && a.right <= r.right + 1 && actions.querySelectorAll('button').length >= 2;
      });
      assert.ok(grouped, '声音按钮未完整排列在条目内');
    }
    const voiceDrafts = await page.evaluate(async () => {
      const originalApi = api, originalInfo = voiceInfo, pending = [], payloads = [];
      const clone = () => { const info = structuredClone(originalInfo); info.problems = []; return info; };
      api = (path, body, ...args) => path === '/api/voice/settings' ? new Promise(resolve => { payloads.push(body); pending.push({ body, resolve }); }) : originalApi(path, body, ...args);
      const tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const finish = () => {
        const { body, resolve } = pending.shift(), info = clone();
        Object.assign(info.settings, { stt: body.stt, stt_base_url: body.stt_base_url, stt_model: body.stt_model,
          tts: body.tts, tts_base_url: body.tts_base_url, tts_model: body.tts_model, tts_voice: body.tts_voice });
        resolve({ voice: info });
      };
      const edit = (id, value, event = 'input') => { const e = document.getElementById(id); e.value = value; e.dispatchEvent(new Event(event, { bubbles: true })); };
      try {
        voiceDraftFields.clear();
        edit('v-stt', 'custom', 'change'); edit('v-stt-url', 'https://stt.example.invalid/first'); edit('v-stt-key', '模拟识别密钥');
        edit('v-tts', 'custom', 'change'); edit('v-tts-url', 'https://tts.example.invalid/first'); edit('v-tts-key', '模拟朗读密钥'); edit('v-tts-voice-text', '示例声音');
        renderVoiceForm();
        const afterRefresh = { stt: document.querySelector('#v-stt').value, sttUrl: document.querySelector('#v-stt-url').value,
          sttKey: document.querySelector('#v-stt-key').value, tts: document.querySelector('#v-tts').value,
          ttsUrl: document.querySelector('#v-tts-url').value, ttsKey: document.querySelector('#v-tts-key').value, voice: document.querySelector('#v-tts-voice-text').value };
        document.querySelector('#v-stt-save').click(); await tick();
        edit('v-stt-url', 'https://stt.example.invalid/second'); finish(); await tick();
        const sttRace = { url: document.querySelector('#v-stt-url').value, dirty: hasVoiceDraft(VOICE_STT_FIELDS),
          status: document.querySelector('#v-stt-result').textContent, otherKey: document.querySelector('#v-tts-key').value };
        document.querySelector('#v-stt-save').click(); await tick(); finish(); await tick();
        const sttSaved = { dirty: hasVoiceDraft(VOICE_STT_FIELDS), ttsDirty: hasVoiceDraft(VOICE_TTS_FIELDS), sttKey: document.querySelector('#v-stt-key').value };
        document.querySelector('#v-save').click(); await tick();
        edit('v-tts-url', 'https://tts.example.invalid/second'); finish(); await tick();
        const ttsRace = { url: document.querySelector('#v-tts-url').value, dirty: hasVoiceDraft(VOICE_TTS_FIELDS), status: document.querySelector('#v-result').textContent };
        document.querySelector('#v-save').click(); await tick(); finish(); await tick();
        return { afterRefresh, sttRace, sttSaved, ttsRace, finalDirty: voiceDraftFields.size,
          ttsKey: document.querySelector('#v-tts-key').value, payloads: payloads.map(p => ({ stt: p.stt, stt_url: p.stt_base_url, tts: p.tts, tts_url: p.tts_base_url })) };
      } finally { api = originalApi; voiceDraftFields.clear(); voiceInfo = originalInfo; renderVoiceForm(); }
    });
    assert.deepEqual(voiceDrafts.afterRefresh, { stt: 'custom', sttUrl: 'https://stt.example.invalid/first', sttKey: '模拟识别密钥', tts: 'custom', ttsUrl: 'https://tts.example.invalid/first', ttsKey: '模拟朗读密钥', voice: '示例声音' }, '刷新声音设置覆盖了未保存的输入');
    assert.deepEqual(voiceDrafts.sttRace, { url: 'https://stt.example.invalid/second', dirty: true, status: '已保存提交的设置；新的修改尚未保存。', otherKey: '模拟朗读密钥' });
    assert.deepEqual(voiceDrafts.sttSaved, { dirty: false, ttsDirty: true, sttKey: '' }, '保存语音识别覆盖了朗读草稿');
    assert.deepEqual(voiceDrafts.ttsRace, { url: 'https://tts.example.invalid/second', dirty: true, status: '已保存提交的设置；新的修改尚未保存。' });
    assert.equal(voiceDrafts.finalDirty, 0);
    assert.equal(voiceDrafts.ttsKey, '');
    assert.deepEqual(voiceDrafts.payloads.map(p => p.stt_url), ['https://stt.example.invalid/first', 'https://stt.example.invalid/second', 'https://stt.example.invalid/second', 'https://stt.example.invalid/second']);
    const voiceQueue = await page.evaluate(async () => {
      const originalApi = api, originalInfo = voiceInfo, originalAutoplay = document.querySelector('#v-autoplay').checked, pending = [], sent = [];
      const tick = () => new Promise(resolve => setTimeout(resolve, 0));
      api = (path, body, ...args) => path === '/api/voice/settings' || path === '/api/voice' ? new Promise((resolve, reject) => { sent.push({path,body:body && structuredClone(body)}); pending.push({ path, resolve, reject, body }); }) : originalApi(path, body, ...args);
      const finish = () => { const job = pending.shift(), info = structuredClone(voiceInfo); Object.assign(info.settings, job.body); job.resolve({ voice: info }); };
      try {
        const base = settingsBody();
        const first = queueVoiceSettings(base, { stt: 'custom', stt_base_url: 'https://first.example.invalid', stt_model: 'one' });
        const second = queueVoiceSettings(base, { tts: 'custom', tts_base_url: 'https://second.example.invalid', tts_model: 'two', tts_voice: 'voice' });
        await tick(); const onlyOneSent = sent.length === 1 && voiceSavesPending === 2 && uiPrefsReloadBlocked();
        finish(); await first; await tick();
        const secondUsesFirst = sent[1].body.stt_base_url === 'https://first.example.invalid'; finish(); await second;
        const autoplay = document.querySelector('#v-autoplay'); autoplay.checked = !originalAutoplay; autoplay.dispatchEvent(new Event('input', {bubbles:true}));
        const failing = queueVoiceSettings(settingsBody()).catch(() => {}); const afterFailure = queueVoiceSettings(base).catch(() => {});
        await tick(); pending.shift().reject(new Error('模拟失败')); await failing; await afterFailure; await tick();
        renderVoiceForm();
        const stopped = voiceOperationUncertain && pending.length === 0 && sent.length === 3 && !document.querySelector('#voice-settings-feedback').hidden;
        const basicDraft = autoplay.checked === !originalAutoplay && voiceDraftFields.has('v-autoplay');
        document.querySelector('#voice-settings-check').click(); await tick(); pending.shift().reject(Error('读取失败')); await tick();
        const readFailed = voiceOperationUncertain && document.querySelector('#voice-settings-status').textContent.includes('读取失败');
        document.querySelector('#voice-settings-check').click(); await tick(); pending.shift().resolve(structuredClone(voiceInfo)); await tick();
        const recovered = !voiceOperationUncertain && document.querySelector('#voice-settings-status').textContent.includes('可能稍后生效');
        const last = queueVoiceSettings(base); await tick(); finish(); await last;
        return { onlyOneSent, secondUsesFirst, stopped, basicDraft, readFailed, recovered, pending: voiceSavesPending, writes: sent.filter(x => x.path === '/api/voice/settings').length };
      } finally { api = originalApi; voiceInfo = originalInfo; voiceOperationUncertain = false; voiceSettingsChecking = false; voiceSaveQueue = Promise.resolve(); voiceSettingsControls(); voiceDraftFields.delete('v-autoplay'); document.querySelector('#v-autoplay').checked = originalAutoplay; }
    });
    assert.deepEqual(voiceQueue, { onlyOneSent: true, secondUsesFirst: true, stopped: true, basicDraft: true, readFailed: true, recovered: true, pending: 0, writes: 4 }, '语音设置并发保存顺序或失败恢复不正确');
    const hangupDraft = await page.evaluate(async () => {
      const originalApi = api, originalInfo = voiceInfo, pending = [], sent = [];
      const tick = () => new Promise(resolve => setTimeout(resolve, 0));
      api = (path, body, ...args) => path === '/api/voice/settings' || path === '/api/voice' ? new Promise((resolve, reject) => { if (body) sent.push(body.hangup_words); pending.push({ path, resolve, reject, body }); }) : originalApi(path, body, ...args);
      const input = document.querySelector('#v-hangup'), button = document.querySelector('#v-hangup-save'), result = document.querySelector('#v-hangup-result');
      const edit = text => { input.value = text; input.dispatchEvent(new Event('input', { bubbles: true })); };
      const finish = () => { const item = pending.shift(), info = structuredClone(voiceInfo); info.settings.hangup_words = item.body.hangup_words; item.resolve({ voice: info }); };
      try {
        edit('先挂了'); document.querySelector('.set-tab[data-tab="eyes"]').focus(); renderVoiceForm();
        const initial = { value: input.value, dirty: voiceDraftFields.has('v-hangup'), blocked: uiPrefsReloadBlocked(), button: !button.hidden };
        input.dispatchEvent(new Event('change', { bubbles: true })); button.click(); await tick();
        const deduplicated = sent.length === 1;
        pending.shift().reject(new Error('模拟网络失败')); await tick(); renderVoiceForm();
        const failure = { value: input.value, dirty: voiceDraftFields.has('v-hangup'), button: !button.hidden, status: result.textContent };
        document.querySelector('#voice-settings-check').click(); await tick(); pending.shift().resolve(structuredClone(voiceInfo)); await tick();
        button.click(); await tick(); edit('等会再聊'); finish(); await tick(); renderVoiceForm();
        const race = { value: input.value, dirty: voiceDraftFields.has('v-hangup'), button: !button.hidden, status: result.textContent };
        button.click(); await tick(); finish(); await tick();
        const saved = { dirty: voiceDraftFields.has('v-hangup'), button: !button.hidden, status: result.textContent };
        return { initial, deduplicated, failure, race, saved, sent };
      } finally { api = originalApi; voiceInfo = originalInfo; voiceOperationUncertain = false; voiceSettingsChecking = false; voiceSaveQueue = Promise.resolve(); voiceSettingsControls(); voiceDraftFields.clear(); button.hidden = true; result.textContent = ''; renderVoiceForm(); }
    });
    assert.deepEqual(hangupDraft.initial, { value: '先挂了', dirty: true, blocked: true, button: true });
    assert.equal(hangupDraft.deduplicated, true);
    assert.deepEqual(hangupDraft.failure, { value: '先挂了', dirty: true, button: true, status: '保存结果未确认，口令草稿已保留：语音设置结果未确认，请先重新读取并核对。' });
    assert.deepEqual(hangupDraft.race, { value: '等会再聊', dirty: true, button: true, status: '口令尚未保存。' });
    assert.deepEqual(hangupDraft.saved, { dirty: false, button: false, status: '挂断口令已保存。' });
    assert.deepEqual(hangupDraft.sent, [['先挂了'], ['先挂了'], ['等会再聊']]);
    const voiceCreation = await page.evaluate(async () => {
      const originalApi = api, originalInfo = voiceInfo, originalReader = window.FileReader, originalSubmitted = submittedVoiceDesign, originalWas = designWas;
      const pending = [], reads = [], sent = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      api = (path, body, ...args) => ['/api/voice/design','/api/voice/clone','/api/voice'].includes(path) ? new Promise((resolve, reject) => { sent.push({ path, body }); pending.push({ resolve, reject }); }) : originalApi(path, body, ...args);
      window.FileReader = class { readAsDataURL(file) { this.file = file; reads.push(this); } };
      const edit = (id, value) => { const el = document.getElementById(id); el.value = value; el.dispatchEvent(new Event('input', { bubbles: true })); };
      const setFile = name => { const transfer = new DataTransfer(); transfer.items.add(new File(['fixture'], name, { type: 'audio/wav' })); const el = document.querySelector('#vc-file'); el.files = transfer.files; el.dispatchEvent(new Event('change', { bubbles: true })); };
      try {
        submittedVoiceDesign = emptyVoiceDesign;
        edit('vd-desc', '轻柔的模拟声音');
        const draftBlocked = hasVoiceCreationDraft() && uiPrefsReloadBlocked();
        document.querySelector('#vd-make').click(); await tick();
        const designPending = voiceDesignPending;
        edit('vd-desc', '新的声音描述'); pending.shift().resolve({ voice: structuredClone(voiceInfo) }); await tick();
        const newDesignRetained = document.querySelector('#vd-desc').value === '新的声音描述' && hasVoiceCreationDraft();
        edit('vd-desc', '轻柔的模拟声音'); const submittedNotDraft = !hasVoiceCreationDraft();
        edit('vd-desc', ''); setFile('first.wav'); edit('vc-name', '原始名字'); edit('vc-text', '原始内容');
        document.querySelector('#vc-make').click(); await tick();
        const clonePending = voiceClonePending && uiPrefsReloadBlocked();
        setFile('second.wav'); edit('vc-name', '新名字'); edit('vc-text', '新内容');
        const reader = reads.shift(); reader.result = 'data:audio/wav;base64,AA=='; reader.onload(); await tick();
        const cloneBody = sent.find(x => x.path === '/api/voice/clone').body;
        pending.shift().resolve({ voice: structuredClone(voiceInfo), name: '原始名字', secs: 1, cut: false, text: '原始内容' }); await tick();
        const cloneAfter = { file: document.querySelector('#vc-file').files[0]?.name, name: document.querySelector('#vc-name').value, text: document.querySelector('#vc-text').value, blocked: hasVoiceCreationDraft(), result: document.querySelector('#vc-result').textContent };
        document.querySelector('#vc-make').click(); await tick(); const retryReader = reads.shift(); retryReader.result = 'data:audio/wav;base64,AA=='; retryReader.onload(); await tick();
        pending.shift().reject(new Error('模拟制作失败')); await tick();
        const failureRetained = voiceCloneUncertain && document.querySelector('#vc-make').disabled && document.querySelector('#vc-file').files[0]?.name === 'second.wav' && document.querySelector('#vc-name').value === '新名字' && hasVoiceCreationDraft() && document.querySelector('#vc-result').textContent.includes('制作结果未确认');
        document.querySelector('#vc-make').click(); document.querySelector('#vc-reviewed').click();
        const cloneNoRetry = sent.filter(x => x.path === '/api/voice/clone').length === 2 && voiceCloneUncertain;
        document.querySelector('#vc-check').click(); await tick(); pending.shift().reject(Error('读取失败')); await tick();
        const cloneReadFailed = voiceCloneUncertain && document.querySelector('#vc-reviewed').disabled;
        const status = structuredClone(voiceInfo); status.voices.siliconflow = [{id:'custom-id',name:'已做声音',custom:true}];
        document.querySelector('#vc-check').click(); await tick(); pending.shift().resolve(status); await tick();
        const cloneChecked = !document.querySelector('#vc-reviewed').disabled && document.querySelector('#vc-result').textContent.includes('已做声音');
        document.querySelector('#vc-reviewed').click(); const cloneReviewed = !voiceCloneUncertain && !document.querySelector('#vc-make').disabled;
        edit('vd-desc', '要重新检查的声音'); document.querySelector('#vd-make').click(); await tick(); pending.shift().reject(Error('断线')); await tick();
        const designBlocked = voiceDesignUncertain && document.querySelector('#vd-make').disabled && document.querySelector('#vd-reviewed').disabled;
        document.querySelector('#vd-make').click(); const designNoRetry = sent.filter(x => x.path === '/api/voice/design').length === 2;
        const runningStatus = structuredClone(voiceInfo); runningStatus.design = {running:true}; runningStatus.voices.local = [{id:'local-id',name:'本机声音',designed:true}];
        document.querySelector('#vd-check').click(); await tick(); pending.shift().resolve(runningStatus); await tick();
        const designRunning = voiceDesignUncertain && document.querySelector('#vd-reviewed').disabled && document.querySelector('#vd-result').textContent.includes('仍在制作');
        runningStatus.design.running = false;
        document.querySelector('#vd-check').click(); await tick(); pending.shift().resolve(runningStatus); await tick();
        const designChecked = !document.querySelector('#vd-reviewed').disabled && document.querySelector('#vd-result').textContent.includes('本机声音');
        document.querySelector('#vd-reviewed').click(); const designReviewed = !voiceDesignUncertain && !document.querySelector('#vd-make').disabled;
        return { draftBlocked, designPending, newDesignRetained, submittedNotDraft, clonePending, cloneBody, cloneAfter, failureRetained, cloneNoRetry, cloneReadFailed, cloneChecked, cloneReviewed, designBlocked, designNoRetry, designRunning, designChecked, designReviewed };
      } finally {
        api = originalApi; window.FileReader = originalReader; voiceInfo = originalInfo; submittedVoiceDesign = originalSubmitted; designWas = originalWas;
        for (const id of ['vd-desc','vd-name','vd-line','vd-style','vc-file','vc-name','vc-text']) document.getElementById(id).value = '';
        voiceDesignUncertain = false; voiceDesignChecking = false; voiceDesignChecked = false; voiceCloneUncertain = false; voiceCloneChecking = false; voiceCloneChecked = false; voiceCreationControls();
      }
    });
    assert.ok(voiceCreation.draftBlocked && voiceCreation.designPending && voiceCreation.newDesignRetained && voiceCreation.submittedNotDraft && voiceCreation.clonePending, '声音制作草稿或请求期间未阻止刷新');
    assert.deepEqual(voiceCreation.cloneBody, { name: '原始名字', text: '原始内容', audio: 'data:audio/wav;base64,AA==' }, '录音读取期间修改了提交内容');
    assert.equal(voiceCreation.cloneAfter.file, 'second.wav'); assert.equal(voiceCreation.cloneAfter.name, '新名字'); assert.equal(voiceCreation.cloneAfter.text, '新内容');
    assert.ok(voiceCreation.cloneAfter.blocked && voiceCreation.cloneAfter.result.includes('新修改还保留在表单里。') && voiceCreation.failureRetained, '制作完成或失败覆盖了新输入');
    assert.ok(voiceCreation.cloneNoRetry && voiceCreation.cloneReadFailed && voiceCreation.cloneChecked && voiceCreation.cloneReviewed && voiceCreation.designBlocked && voiceCreation.designNoRetry && voiceCreation.designRunning && voiceCreation.designChecked && voiceCreation.designReviewed, '声音制作断线后的核对保护不正确');
    const voicePagination = await page.evaluate(() => {
      const old = {info:voiceInfo, tts:document.querySelector('#v-tts').value, pages:new Map(voicePages)};
      try {
        voiceInfo = structuredClone(old.info);
        voiceInfo.settings.tts = 'local'; voiceInfo.voice_now = 'voxcpm2:my-6';
        voiceInfo.voices.local = Array.from({length:12}, (_, i) => ({id:`voxcpm2:my-${i}`, name:`声音${i}-` + 'long'.repeat(30), designed:true, desc:'示例'}));
        document.querySelector('#v-tts').value = 'local'; voicePages.delete('local'); renderVoicePick();
        const visible = () => [...document.querySelectorAll('#voice-pick .voice-row')].filter(row => !row.hidden);
        const nav = document.querySelector('#voice-pick .voice-pages'), previous = nav.querySelector('[data-page=previous]');
        const initial = visible().length === 5 && visible().some(row => row.classList.contains('using'));
        const row = visible()[0]; row.querySelector('.voice-actions button[aria-label$="更多操作"]').click();
        const input = row.querySelector('.voice-rename'); input.value = '未保存的名称'; input.dispatchEvent(new Event('input', {bubbles:true}));
        previous.focus(); previous.click();
        const switched = visible().length === 5 && document.activeElement === previous && nav.textContent.includes('1 个未保存');
        nav.querySelector('[data-page=next]').click(); renderVoicePick();
        const retained = [...document.querySelectorAll('#voice-pick .voice-rename')].some(input => input.value === '未保存的名称' && !input.closest('.voice-row').hidden);
        const bounds = document.querySelector('#voice-pick').getBoundingClientRect();
        const fits = visible().every(row => { const r = row.getBoundingClientRect(), n = row.querySelector('.voice-name'); return r.left >= bounds.left - 1 && r.right <= bounds.right + 1 && n.scrollWidth <= n.clientWidth + 1; });
        voiceInfo.voices.local = voiceInfo.voices.local.slice(0, 2); renderVoicePick();
        const clamped = voicePages.get('local') === 0 && document.querySelector('#voice-pick .voice-pages').hidden && visible().length === 2;
        return {initial, switched, retained, fits, clamped};
      } finally {
        voiceRenameDrafts.clear(); voicePages.clear(); old.pages.forEach((value, key) => voicePages.set(key, value));
        voiceInfo = old.info; document.querySelector('#v-tts').value = old.tts; renderVoiceForm();
      }
    });
    assert.deepEqual(voicePagination, {initial:true, switched:true, retained:true, fits:true, clamped:true}, '声音列表分页、草稿或长名称异常');
    const voiceLibrarySafety = await page.evaluate(async () => {
      const old = {api, info:voiceInfo, confirm:window.confirm, tts:document.querySelector('#v-tts').value};
      const pending = [], sent = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      api = (path, body, ...args) => ['/api/voice/rename','/api/voice/design/delete','/api/voice'].includes(path)
        ? new Promise((resolve,reject) => { sent.push({path,body}); pending.push({path,resolve,reject}); }) : old.api(path,body,...args);
      window.confirm = () => true;
      try {
        voiceInfo = structuredClone(old.info); voiceInfo.voices.local = [{id:'voxcpm2:my-test',name:'旧名字',designed:true,desc:'示例',line:'',style:''}];
        document.querySelector('#v-tts').value = 'local'; renderVoicePick();
        let more = document.querySelector('#voice-pick .voice-more'); document.querySelector('#voice-pick .voice-actions button[aria-label$="更多操作"]').click();
        let input = more.querySelector('.voice-rename'); input.value = '保留草稿'; input.dispatchEvent(new Event('input', {bubbles:true})); input.focus(); input.setSelectionRange(2,2);
        renderVoicePick(); input = document.querySelector('#voice-pick .voice-rename');
        const draftPreserved = input.value === '保留草稿' && !input.closest('.voice-more').hidden && document.activeElement === input && input.selectionStart === 2 && uiPrefsReloadBlocked();
        document.querySelector('#voice-pick .voice-rename-action').click(); await tick();
        const pendingBlocked = voiceSavesPending === 1 && document.querySelector('#voice-pick .voice-rename-action').disabled && document.querySelector('#voice-pick .voice-delete-action').disabled && input.disabled;
        document.querySelector('#voice-pick .voice-delete-action').click();
        pending.shift().reject(Error('断线')); await tick();
        const uncertain = voiceOperationUncertain && input.value === '保留草稿' && document.querySelector('#voice-pick .voice-rename-action').disabled && sent.filter(x => x.path === '/api/voice/rename').length === 1;
        document.querySelector('#voice-settings-check').click(); await tick(); pending.shift().resolve(structuredClone(voiceInfo)); await tick();
        const checked = !voiceOperationUncertain && document.querySelector('#voice-settings-status').textContent.includes('保留草稿');
        document.querySelector('#voice-pick .voice-rename-action').click(); await tick();
        const next = structuredClone(voiceInfo); next.voices.local[0].name = '保留草稿'; pending.shift().resolve({voice:next}); await tick();
        const renamed = !voiceRenameDrafts.size && document.querySelector('#v-result').textContent.includes('已改为');
        document.querySelector('#voice-pick .voice-actions button[aria-label$="更多操作"]').click();
        input = document.querySelector('#voice-pick .voice-rename'); input.value = '删除前草稿'; input.dispatchEvent(new Event('input', {bubbles:true}));
        document.querySelector('#voice-pick .voice-delete-action').click(); await tick(); pending.shift().reject(Error('断线')); await tick();
        const deleteUncertain = voiceOperationUncertain && voiceRenameDrafts.size === 1 && document.querySelector('#voice-pick .voice-delete-action').disabled;
        document.querySelector('#voice-settings-check').click(); await tick(); const gone = structuredClone(voiceInfo); gone.voices.local = []; pending.shift().resolve(gone); await tick();
        const orphanVisible = !voiceOperationUncertain && document.querySelector('#voice-settings-status').textContent.includes('删除前草稿') && !document.querySelector('#voice-orphan-discard').hidden;
        document.querySelector('#voice-orphan-discard').click();
        const orphanDiscarded = !voiceRenameDrafts.size && !voiceRenameOrphans.size && document.querySelector('#voice-settings-feedback').hidden;
        return {draftPreserved,pendingBlocked,uncertain,checked,renamed,deleteUncertain,orphanVisible,orphanDiscarded};
      } finally {
        api = old.api; voiceInfo = old.info; window.confirm = old.confirm; voiceRenameDrafts.clear(); voiceRenameOrphans.clear(); voiceOperationUncertain = false; voiceSettingsChecking = false; voiceSavesPending = 0; voiceSaveQueue = Promise.resolve(); voiceSettingsControls();
        document.querySelector('#v-tts').value = old.tts; renderVoiceForm();
      }
    });
    assert.deepEqual(voiceLibrarySafety, {draftPreserved:true,pendingBlocked:true,uncertain:true,checked:true,renamed:true,deleteUncertain:true,orphanVisible:true,orphanDiscarded:true}, '声音改名删除的草稿或断线保护不正确');
    const modelRequests = await page.evaluate(async () => {
      const originalApi = api, originalModels = settingsModels, fields = ['f-base-url', 'f-model', 'f-api-key', 'f-name'];
      const values = Object.fromEntries(fields.map(id => [id, document.getElementById(id).value]));
      const pending = [];
      api = (path, body, ...args) => path === '/api/models' || path === '/api/test' ? new Promise((resolve, reject) => pending.push({ path, body, resolve, reject })) : originalApi(path, body, ...args);
      const edit = (id, value) => { const e = document.getElementById(id); e.value = value; e.dispatchEvent(new Event('input', { bubbles: true })); };
      try {
        edit('f-base-url', 'https://first.example.invalid'); edit('f-model', '');
        const first = fetchModels(false); edit('f-base-url', 'https://second.example.invalid'); const second = fetchModels(false);
        pending.shift().resolve({ ok: true, models: [{ id: 'old-model', kind: 'chat' }] }); await first;
        const staleListIgnored = document.querySelector('#fetch-models').disabled && !settingsModels.some(x => x.id === 'old-model') && !document.querySelector('#models-hint').textContent.includes('找到');
        edit('f-model', '临时'); edit('f-model', '');
        pending.shift().resolve({ ok: true, models: [{ id: 'new-model', kind: 'chat' }] }); await second;
        const currentList = { model: document.querySelector('#f-model').value, ids: settingsModels.map(x => x.id), disabled: document.querySelector('#fetch-models').disabled };
        edit('f-model', 'model-one'); const oldTest = testConnection(); edit('f-model', 'model-two'); const newTest = testConnection();
        pending.shift().resolve({ ok: true, ms: 10, reply: '旧连接成功' }); await oldTest;
        const staleTestIgnored = document.querySelector('#test-btn').disabled && !document.querySelector('#test-result').textContent.includes('旧连接成功');
        pending.shift().resolve({ ok: false, error: '模拟新连接失败' }); await newTest;
        const testResult = document.querySelector('#test-result').textContent;
        const oldList = fetchModels(false); edit('f-api-key', '模拟密钥');
        pending.shift().reject(new Error('过时的错误')); await oldList;
        const oldErrorIgnored = !document.querySelector('#models-hint').textContent.includes('过时的错误') && !document.querySelector('#fetch-models').disabled;
        return { staleListIgnored, currentList, staleTestIgnored, testResult, oldErrorIgnored };
      } finally {
        api = originalApi; invalidateModelList(); invalidateModelTest(); settingsModels = originalModels;
        for (const id of fields) document.getElementById(id).value = values[id];
        renderSettingsModels();
      }
    });
    assert.ok(modelRequests.staleListIgnored && modelRequests.staleTestIgnored && modelRequests.oldErrorIgnored, '过期的模型请求覆盖了当前状态');
    assert.deepEqual(modelRequests.currentList, { model: '', ids: ['new-model'], disabled: false }, '模型列表覆盖了用户修改');
    assert.equal(modelRequests.testResult, '✗ 模拟新连接失败');
    const modelDraft = await page.evaluate(async () => {
      const old = { api, state, fetchModels, confirm: window.confirm }, pending = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const edit = (id, value) => { const e = document.getElementById(id); e.value = value; e.dispatchEvent(new Event('input', { bubbles: true })); };
      api = (path, body, ...args) => path === '/api/settings' ? new Promise((resolve, reject) => pending.push({ body, resolve, reject })) : old.api(path, body, ...args);
      fetchModels = () => {};
      const respond = savedOnly => {
        const job = pending.shift(), next = structuredClone(state), p = next.providers.find(x => x.id === job.body.provider);
        if (p) p.key_saved = true;
        if (!savedOnly) Object.assign(next.settings, { provider: job.body.provider, base_url: job.body.base_url, model: job.body.model });
        job.resolve({ state: next, provider: job.body.provider, saved_only: savedOnly, warnings: [] });
      };
      try {
        fillSettings(true);
        const firstProvider = selectedProvider, alternate = state.providers.find(p => p.id !== firstProvider && p.id !== 'custom').id;
        edit('f-base-url', 'https://draft.example.invalid'); edit('f-api-key', '模拟密钥');
        const blocked = modelSettingsDirty() && uiPrefsReloadBlocked();
        window.confirm = () => false; selectProvider(alternate, true);
        const rejectSwitch = selectedProvider === firstProvider && document.querySelector('#f-api-key').value === '模拟密钥';
        fillSettings(); const reloadPreserved = document.querySelector('#f-base-url').value === 'https://draft.example.invalid';
        window.confirm = () => true; selectProvider(alternate, true);
        const acceptSwitch = selectedProvider === alternate && document.querySelector('#f-api-key').value === '';
        edit('f-base-url', 'https://saved.example.invalid'); edit('f-model', 'saved-model'); edit('f-api-key', '模拟密钥');
        edit('f-temperature', document.querySelector('#f-temperature').value === '0.3' ? '0.4' : '0.3');
        const temperature = document.querySelector('#f-temperature').value;
        const only = saveSettings(true, false); await tick(); const pendingBlocked = modelSettingsPending && uiPrefsReloadBlocked(); respond(true); await only;
        const sharedRetained = document.querySelector('#f-temperature').value === temperature && modelSharedDirty() && document.querySelector('#f-api-key').value === '';
        const saving = saveSettings(true, true); await tick(); edit('f-model', 'new-model'); respond(false); await saving;
        const newerRetained = document.querySelector('#f-model').value === 'new-model' && modelProviderDirty() && !modelSharedDirty();
        const last = saveSettings(true, true); await tick(); respond(false); await last;
        const cleared = !modelSettingsDirty() && !modelSettingsPending;
        return { blocked, rejectSwitch, reloadPreserved, acceptSwitch, pendingBlocked, sharedRetained, newerRetained, cleared };
      } finally {
        api = old.api; fetchModels = old.fetchModels; window.confirm = old.confirm; state = old.state; modelSettingsPending = false; fillSettings(true); updateSidebar();
      }
    });
    assert.deepEqual(modelDraft, { blocked: true, rejectSwitch: true, reloadPreserved: true, acceptSwitch: true, pendingBlocked: true, sharedRetained: true, newerRetained: true, cleared: true }, '模型连接或权限设置的草稿保护不正确');
    const permissionSaveSafety = await page.evaluate(async () => {
      const old = {api, state, selectedProvider, baseline: modelProviderBaseline, shared: modelSharedBaseline,
        tab: document.querySelector('.set-tab.active')?.dataset.tab};
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, body, ...args) => ['/api/permissions/settings', '/api/state'].includes(path)
        ? new Promise((resolve, reject) => { calls.push({path, body}); pending.push({resolve, reject}); }) : old.api(path, body, ...args);
      const edit = (id, value) => { const el = document.getElementById(id); el.value = value; el.dispatchEvent(new Event('input', {bubbles:true})); };
      try {
        fillSettings(true); showSettingsTab('perm');
        edit('f-base-url', 'https://draft.example.invalid'); edit('f-api-key', '未提交的模拟Key'); edit('f-model', 'draft-model');
        edit('f-temperature', document.querySelector('#f-temperature').value === '0.3' ? '0.4' : '0.3');
        const temperature = document.querySelector('#f-temperature').value;
        const checkbox = document.querySelector('#p-verify'); checkbox.checked = !checkbox.checked;
        const submitted = checkbox.checked;
        const save = savePermissionsSettings(); await tick();
        const locked = modelSettingsPending && document.querySelector('#perm-save').disabled && calls.length === 1;
        const sent = calls[0], scoped = sent.path === '/api/permissions/settings' &&
          !('provider' in sent.body) && !('api_key' in sent.body) && !('model' in sent.body) && !('temperature' in sent.body);
        checkbox.checked = !submitted;
        const fresh = structuredClone(state); fresh.settings.verify = submitted;
        pending.shift().resolve({ok:true,state:fresh,applied:true}); await save;
        const preserved = document.querySelector('#f-api-key').value === '未提交的模拟Key' && document.querySelector('#f-model').value === 'draft-model' &&
          document.querySelector('#f-temperature').value === temperature && modelProviderDirty() && modelSharedDirty() && checkbox.checked !== submitted;
        const fail = savePermissionsSettings(); await tick(); pending.shift().reject(Error('模拟断线')); await fail;
        const uncertain = modelSettingsUncertain && document.querySelector('#perm-save').disabled &&
          document.querySelector('#perm-save-status').textContent.includes('权限和任务设置');
        await savePermissionsSettings(); const noRetry = pending.length === 0;
        const check = checkModelSettings(); await tick(); pending.shift().resolve(fresh); await check;
        const checked = modelSettingsChecked && document.querySelector('#perm-save-status').textContent.includes('当前权限') &&
          document.querySelector('#f-api-key').value === '未提交的模拟Key';
        confirmModelSettingsChecked();
        return {locked, scoped, preserved, uncertain, noRetry, checked, reviewed: !modelSettingsUncertain};
      } finally {
        api = old.api; state = old.state; selectedProvider = old.selectedProvider; modelSettingsPending = modelSettingsUncertain = modelSettingsChecked = false;
        fillSettings(true); modelProviderBaseline = old.baseline; modelSharedBaseline = old.shared; modelSettingsControls();
        if (old.tab) showSettingsTab(old.tab);
      }
    });
    assert.deepEqual(permissionSaveSafety, {locked:true, scoped:true, preserved:true, uncertain:true, noRetry:true, checked:true, reviewed:true}, '独立权限保存覆盖模型草稿或未保护未确认结果');
    const modelSaveSafety = await page.evaluate(async () => {
      const old = { api, state, fetchModels, confirm: window.confirm }, pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      const edit = (id, value) => { const e = document.getElementById(id); e.value = value; e.dispatchEvent(new Event('input', { bubbles: true })); };
      api = (path, body, ...args) => ['/api/settings', '/api/state'].includes(path) ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
      fetchModels = () => {}; window.confirm = () => true;
      try {
        fillSettings(true); selectProvider('custom', false);
        edit('f-base-url', 'https://mock.example.invalid/v1'); edit('f-name', '模拟新接口'); edit('f-model', 'mock-model'); edit('f-api-key', '模拟密钥');
        const saving = saveSettings(true, false); await tick(); saveSettings(true, false);
        const locked = calls.length === 1 && modelSettingsPending && document.querySelector('#save-only-btn').disabled && uiPrefsReloadBlocked();
        pending.shift().reject(new Error('模拟断线')); await saving;
        const uncertain = modelSettingsUncertain && document.querySelector('#save-only-btn').disabled && !document.querySelector('#model-save-feedback').hidden && document.querySelector('#f-api-key').value === '模拟密钥';
        await saveSettings(true, false); const noRetry = calls.length === 1;
        document.querySelector('#model-save-check').click(); await tick(); pending.shift().reject(new Error('模拟读取失败')); await tick();
        const failed = modelSettingsUncertain && !modelSettingsChecked && document.querySelector('#model-save-status').textContent.includes('读取失败');
        const fresh = structuredClone(old.state); fresh.providers.push({ id: 'c-simulated', name: '模拟新接口', user: true, group: 'custom', base_url: 'https://mock.example.invalid/v1', key_saved: true });
        document.querySelector('#model-save-check').click(); await tick(); pending.shift().resolve(fresh); await tick();
        const checked = modelSettingsUncertain && modelSettingsChecked && document.querySelector('#model-save-status').textContent.includes('模拟新接口') && document.querySelector('#f-api-key').value === '模拟密钥' && !document.querySelector('#model-save-reviewed').hidden;
        document.querySelector('#model-save-reviewed').click(); const reviewed = !modelSettingsUncertain && !document.querySelector('#save-only-btn').disabled && document.querySelector('#f-api-key').value === '模拟密钥';
        return { locked, uncertain, noRetry, failed, checked, reviewed };
      } finally {
        api = old.api; state = old.state; fetchModels = old.fetchModels; window.confirm = old.confirm; modelSettingsPending = false; modelSettingsUncertain = false; modelSettingsChecked = false; modelSettingsControls(); fillSettings(true); updateSidebar();
      }
    });
    assert.deepEqual(modelSaveSafety, { locked: true, uncertain: true, noRetry: true, failed: true, checked: true, reviewed: true }, '模型设置保存结果核对或草稿保护失败');
    const providerDeleteSafety = await page.evaluate(async () => {
      const old = {api, state, fetchModels, confirm: window.confirm, toast};
      const tick = () => new Promise(resolve => setTimeout(resolve, 0));
      let calls = 0, message = '', failure = 409;
      state = structuredClone(state);
      state.providers.push({id: 'c-fixture', name: '模拟接口', user: true, group: 'custom', base_url: 'https://example.invalid/v1', key_saved: true});
      fetchModels = () => {}; window.confirm = () => true; toast = text => { message = text; };
      api = async (path, ...args) => {
        if (path === '/api/providers/c-fixture') { calls++; const e = new Error(failure === 409 ? '模型组仍在使用这个接口' : '模拟断线'); if (failure === 409) e.status = 409; throw e; }
        return old.api(path, ...args);
      };
      try {
        fillSettings(true); selectProvider('c-fixture', true);
        document.querySelector('#delete-provider').click(); await tick();
        const rejected = calls === 1 && !modelSettingsUncertain && message.includes('模型组') && !document.querySelector('#delete-provider').disabled;
        failure = 0; document.querySelector('#delete-provider').click(); await tick();
        const uncertain = calls === 2 && modelSettingsUncertain && document.querySelector('#delete-provider').disabled;
        return { rejected, uncertain };
      } finally {
        api = old.api; state = old.state; fetchModels = old.fetchModels; window.confirm = old.confirm; toast = old.toast;
        modelSettingsPending = modelSettingsUncertain = modelSettingsChecked = false; modelSettingsControls(); fillSettings(true); updateSidebar();
      }
    });
    assert.deepEqual(providerDeleteSafety, { rejected: true, uncertain: true }, '删除模型接口的冲突或断线处理不正确');
    const toastSafety = await page.evaluate(() => {
      const old = reportProblem, reports = [];
      reportProblem = (...args) => reports.push(args);
      try {
        hintToast('普通提示');
        const hint = reports.length === 0 && document.querySelector('#toast').textContent === '普通提示';
        toast('模拟真实失败', true);
        const error = reports.length === 1 && reports[0][0] === '提示框' && reports[0][1] === '模拟真实失败';
        return {hint, error};
      } finally { reportProblem = old; clearTimeout(toastTimer); document.querySelector('#toast').hidden = true; }
    });
    assert.deepEqual(toastSafety, {hint: true, error: true}, '普通提示和错误上报通道混淆');
    const modelCheckSafety = await page.evaluate(async () => {
      const old = {api, lib, libAt, cache: localStorage.getItem(LIB_CACHE_KEY), chip: switchChip, search: document.querySelector('#switch-search').value};
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, body, ...args) => ['/api/models/check', '/api/models/check/status', '/api/models/all'].includes(path)
        ? new Promise((resolve, reject) => { calls.push(path); pending.push({path, resolve, reject}); }) : old.api(path, body, ...args);
      try {
        lib = {providers: [{id: 'deepseek', name: '模拟'}], models: [{provider: 'deepseek', id: 'mock', kind: 'chat'}], current: {}, check: {running: false}, pool: {}};
        switchChip = 'all'; document.querySelector('#switch-search').value = ''; renderCheckBar();
        const stale = loadLibrary(false); await tick();
        document.querySelector('#switch-check').click(); await tick(); document.querySelector('#switch-check').click();
        const locked = calls.filter(p => p === '/api/models/check').length === 1 && libCheckPending && uiPrefsReloadBlocked();
        pending.find(x => x.path === '/api/models/check').reject(new Error('模拟断线')); await tick();
        const uncertain = libCheckUncertain && document.querySelector('#switch-check').disabled;
        pending.find(x => x.path === '/api/models/all').resolve({providers: lib.providers, models: lib.models, current: {}, check: {running: false}, pool: {}}); await stale;
        const noRetry = libCheckUncertain && document.querySelector('#switch-check').disabled;
        document.querySelector('#switch-check-review').click(); await tick();
        pending.filter(x => x.path === '/api/models/check/status').at(-1).resolve({running: true, done: 0, total: 1, run_id: 'fixture'}); await tick();
        const running = !libCheckChecked && lib.check.running;
        document.querySelector('#switch-check-review').click(); await tick();
        pending.filter(x => x.path === '/api/models/check/status').at(-1).resolve({running: false, done: 1, total: 1, run_id: 'fixture'}); await tick();
        const checked = libCheckChecked && !document.querySelector('#switch-check-ack').hidden && document.querySelector('#switch-check-state').textContent.includes('旧请求可能迟到');
        document.querySelector('#switch-check-ack').click(); const recovered = !libCheckUncertain && !document.querySelector('#switch-check').disabled;
        return {locked, uncertain, noRetry, running, checked, recovered};
      } finally {
        clearTimeout(libPoll); api = old.api; lib = old.lib; libAt = old.libAt; if (old.cache === null) localStorage.removeItem(LIB_CACHE_KEY); else localStorage.setItem(LIB_CACHE_KEY, old.cache); switchChip = old.chip; document.querySelector('#switch-search').value = old.search;
        libCheckPending = libCheckUncertain = libCheckChecking = libCheckChecked = false; renderCheckBar();
      }
    });
    assert.deepEqual(modelCheckSafety, {locked: true, uncertain: true, noRetry: true, running: true, checked: true, recovered: true}, '模型检测并发或断线保护失败');
    const chatListRace = await page.evaluate(async () => {
      const oldApi = api, oldCurrent = currentChat, oldRevision = chatListRevision;
      const box = document.querySelector('#history-list'), children = [...box.childNodes], pending = [];
      try {
        api = path => path === '/api/chats' ? new Promise((resolve, reject) => pending.push({resolve, reject})) : oldApi(path);
        const earlier = loadChats(), later = loadChats();
        pending[1].resolve({current:'new', chats:[{id:'new', title:'新列表', updated:1}]}); await later;
        pending[0].resolve({current:'old', chats:[{id:'old', title:'过期列表', updated:1}]}); await earlier;
        const newestWins = currentChat === 'new' && box.textContent.includes('新列表') && !box.textContent.includes('过期列表');
        const beforeMutation = loadChats(); chatListRevision++; currentChat = 'changed';
        pending[2].resolve({current:'new', chats:[{id:'new', title:'修改前列表', updated:1}]}); await beforeMutation;
        const mutationWins = currentChat === 'changed' && !box.textContent.includes('修改前列表');
        const malformed = loadChats(); pending[3].resolve({current:'bad'}); await malformed;
        return {newestWins, mutationWins, malformedIgnored: currentChat === 'changed' && box.textContent.includes('新列表')};
      } finally { api = oldApi; currentChat = oldCurrent; chatListRevision = Math.max(chatListRevision, oldRevision) + 1; box.replaceChildren(...children); }
    });
    assert.deepEqual(chatListRace, {newestWins:true, mutationWins:true, malformedIgnored:true}, '历史对话列表被迟到或无效读取覆盖');
    const chatSearch = await page.evaluate(async () => {
      const old = {api, openChat, currentChat, revision:chatListRevision, query:document.querySelector('#history-search').value,
        children:[...document.querySelector('#history-list').childNodes], isOpen:document.body.classList.contains('history-open')};
      const input = document.querySelector('#history-search'), list = document.querySelector('#history-list');
      const chats = [{id:'a',title:'项目 Alpha',updated:1},{id:'b',title:'旅游计划',updated:2},{id:'c',title:'项目 Beta',updated:3}];
      let finish;
      api = async path => path === '/api/chats' ? {current:'a',chats} : old.api(path);
      openChat = () => new Promise(resolve => {finish = resolve;});
      const tick = () => new Promise(r => setTimeout(r,0));
      try {
        await loadChats(); input.value = '项目'; input.dispatchEvent(new Event('input',{bubbles:true})); input.focus();
        const visible = () => [...list.querySelectorAll('.history-item')].filter(x => !x.hidden).map(x => x.querySelector('.h-title').textContent);
        const filtered = visible().join(',') === '项目 Alpha,项目 Beta' && document.querySelector('#history-search-status').textContent.includes('2 条');
        await loadChats();
        const retained = input.value === '项目' && visible().length === 2;
        input.value = '不存在'; input.dispatchEvent(new Event('input',{bubbles:true}));
        const empty = !visible().length && document.querySelector('#history-search-status').textContent.includes('没有匹配') && document.querySelector('#history-search-scope').textContent.includes('60');
        input.value = ''; input.dispatchEvent(new Event('input',{bubbles:true}));
        document.body.classList.add('history-open');
        list.querySelector('.h-open').click(); await tick(); finish(false); await tick();
        const cancelKept = document.body.classList.contains('history-open');
        list.querySelector('.h-open').click(); await tick(); finish(true); await tick();
        const successClosed = !document.body.classList.contains('history-open');
        return {filtered,retained,empty,cancelKept,successClosed};
      } finally {
        api = old.api; openChat = old.openChat; currentChat = old.currentChat; chatListRevision = Math.max(chatListRevision,old.revision)+1;
        input.value = old.query; list.replaceChildren(...old.children); filterChats();
        document.body.classList.toggle('history-open',old.isOpen);
      }
    });
    assert.deepEqual(chatSearch, {filtered:true,retained:true,empty:true,cancelKept:true,successClosed:true}, '历史标题筛选或取消切换状态异常');
    const chatTransitionRace = await page.evaluate(async () => {
      const old = {api, confirm: window.confirm, current: currentChat, revision: chatListRevision, input: document.querySelector('#input').value, configured: state.configured, stopWake, toast};
      const messages = document.querySelector('#messages'), children = [...messages.childNodes], list = document.querySelector('#history-list'), listChildren = [...list.childNodes];
      let resolveOpen, rejectOpen, resolveHistory, rejectVoice, requests = [], openBody;
      const tick = () => new Promise(r => setTimeout(r, 0));
      try {
        window.confirm = () => true; currentChat = 'old'; document.querySelector('#input').value = '保留草稿';
        api = (path, body) => {
          requests.push(path);
          if (path.endsWith('/open')) { openBody = body; return new Promise((resolve, reject) => {resolveOpen = resolve; rejectOpen = reject;}); }
          if (path === '/api/history') return new Promise(resolve => {resolveHistory = resolve;});
          if (path === '/api/voice') return new Promise((resolve, reject) => {rejectVoice = reject;});
          if (path === '/api/chats') return Promise.resolve({current:'actual', chats:[]});
          throw Error('不应请求 ' + path);
        };
        const first = openChat('target'); await tick();
        const blocked = chatTransitionPending && document.querySelector('#send').disabled && document.querySelector('#new-chat').disabled;
        await openChat('another'); await send('不应发出'); await startVoice('', 'button');
        const voiceBlocked = !requests.includes('/api/voice') && !voiceStarting && !voice.on;
        const noConcurrent = requests.filter(p => p.endsWith('/open')).length === 1 && openBody.expected_chat_id === 'old' && document.querySelector('#input').value === '保留草稿';
        rejectOpen(Error('断线')); await first;
        const uncertain = chatTransitionUncertain && !document.querySelector('#chat-transition-notice').hidden && document.querySelector('#send').disabled;
        await openChat('another'); await send('不应发出');
        const noRetry = requests.filter(p => p.endsWith('/open')).length === 1;
        document.querySelector('#chat-transition-check').click(); await tick();
        const checking = chatTransitionPending && document.querySelector('#chat-transition-check').disabled;
        resolveHistory({chat_id:'actual', messages:[], share_last:0}); await tick(); await tick();
        const recovered = !chatTransitionUncertain && !chatTransitionPending && currentChat === 'actual' && !document.querySelector('#send').disabled && document.querySelector('#input').value === '保留草稿';
        currentChat = ''; const unknownBlocked = !chatTransitionBegin() && chatTransitionUncertain && document.querySelector('#send').disabled;
        chatTransitionUncertain = false; currentChat = 'actual'; chatTransitionControls();
        state.configured = true; stopWake = () => {}; toast = () => {};
        const startingVoice = startVoice('', 'button'); await tick();
        const startingBlocked = voiceStarting && !chatTransitionBegin();
        const secondVoice = startVoice('', 'button'); await secondVoice;
        const singleVoice = requests.filter(p => p === '/api/voice').length === 1;
        rejectVoice(Error('模拟断线')); await startingVoice;
        const startReleased = !voiceStarting;
        voice.on = true; const activeBlocked = !chatTransitionBegin(); voice.on = false;
        taskResumePending = true; const resumeBlocked = !chatTransitionBegin(); taskResumePending = false;
        return {blocked, voiceBlocked, noConcurrent, uncertain, noRetry, checking, recovered, unknownBlocked, startingBlocked, singleVoice, startReleased, activeBlocked, resumeBlocked};
      } finally {
        api = old.api; window.confirm = old.confirm; state.configured = old.configured; stopWake = old.stopWake; toast = old.toast; currentChat = old.current; chatListRevision = Math.max(old.revision, chatListRevision) + 1;
        voiceStarting = false; voice.on = false; taskResumePending = false; chatTransitionPending = false; chatTransitionUncertain = false; chatTransitionControls();
        document.querySelector('#input').value = old.input; messages.replaceChildren(...children); list.replaceChildren(...listChildren);
      }
    });
    assert.deepEqual(chatTransitionRace, {blocked:true, voiceBlocked:true, noConcurrent:true, uncertain:true, noRetry:true, checking:true, recovered:true, unknownBlocked:true, startingBlocked:true, singleVoice:true, startReleased:true, activeBlocked:true, resumeBlocked:true}, '对话切换竞争或断线恢复不正确');
    const chatHistoryRace = await page.evaluate(async () => {
      const old = {api, current:currentChat, feedAfter, feedBusy, viewRevision:chatViewRevision, listRevision:chatListRevision};
      const box = document.querySelector('#messages'), children = [...box.childNodes];
      const pending = [], tick = () => new Promise(r => setTimeout(r, 0));
      try {
        currentChat = 'current'; feedBusy = false;
        const marker = document.createElement('div'); marker.className = 'msg'; marker.textContent = '保留当前消息'; box.append(marker);
        api = path => new Promise((resolve, reject) => pending.push({path, resolve, reject}));
        const stale = loadHistory(); await tick(); chatViewRevision++;
        pending.shift().resolve({chat_id:'stale', messages:[], share_last:0}); await stale;
        const historyIgnored = currentChat === 'current' && marker.isConnected;
        const feed = pollFeed(); await tick(); chatViewRevision++;
        const oldAfter = feedAfter; pending.shift().resolve({items:[{id:oldAfter + 100, text:'过期消息'}], last:oldAfter + 100}); await feed;
        const feedIgnored = feedAfter === oldAfter && !box.textContent.includes('过期消息');
        const read = loadHistory(); await tick();
        pending.shift().resolve({chat_id:'fresh', messages:[], share_last:oldAfter}); await read;
        const freshApplied = currentChat === 'fresh' && !marker.isConnected;
        return {historyIgnored, feedIgnored, freshApplied};
      } finally {
        api = old.api; currentChat = old.current; feedAfter = old.feedAfter; feedBusy = old.feedBusy;
        chatViewRevision = Math.max(chatViewRevision, old.viewRevision) + 1; chatListRevision = Math.max(chatListRevision, old.listRevision) + 1;
        box.replaceChildren(...children);
      }
    });
    assert.deepEqual(chatHistoryRace, {historyIgnored:true, feedIgnored:true, freshApplied:true}, '迟到的对话记录或主动消息覆盖当前画面');
    const workspaceDraft = await page.evaluate(async () => {
      const old = { api, now: wsNow, path: document.querySelector('#ws-path').value, dirty: wsPathDirty,
        pathRev: wsPathRevision, tidyRev: wsTidyRevision, tidyDirty: wsTidyDirty, tidy: document.querySelector('#ws-tidy').checked, workingDir: state.settings.working_dir, py: window.pywebview, confirm: window.confirm };
      const pending = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const fixture = (path, tidy = false) => ({ path, tidy, default: '/fixture/default', is_default: false, project: false, folders: 0, loose: 0 });
      api = (path, body, ...args) => path === '/api/workspace' ? new Promise((resolve, reject) => pending.push({ body, resolve, reject })) : old.api(path, body, ...args);
      const input = document.querySelector('#ws-path');
      const edit = value => { input.value = value; input.dispatchEvent(new Event('input', { bubbles: true })); };
      try {
        wsPathDirty = false; wsTidyDirty = false; wsShow(fixture('/fixture/original'));
        edit('/fixture/first'); document.querySelector('.set-tab[data-tab="eyes"]').focus(); wsShow(fixture('/fixture/original'));
        const reload = input.value === '/fixture/first' && !document.querySelector('#ws-save').hidden && uiPrefsReloadBlocked();
        const staleRead = loadWorkspace(); await tick(); const read = pending.shift();
        const first = wsSave({ path: '/fixture/first' }, '已提交'); await tick();
        edit('/fixture/second'); read.resolve(fixture('/fixture/stale')); await staleRead;
        const staleIgnored = wsNow.path === '/fixture/original';
        const second = wsSave({ path: '/fixture/second' }, '已提交'); await tick();
        const queued = pending.length === 1 && wsPending === 2;
        pending.shift().resolve(fixture('/fixture/first')); await first; await tick();
        const afterFirst = input.value === '/fixture/second' && wsPathDirty && !document.querySelector('#ws-save').hidden;
        pending.shift().resolve(fixture('/fixture/second')); await second;
        const afterSecond = !wsPathDirty && document.querySelector('#ws-save').hidden && wsNow.path === '/fixture/second';
        edit('/fixture/failing'); const failedFirst = wsSave({ path: '/fixture/failing' }, '提交'); await tick();
        edit('/fixture/unsent'); const skippedSecond = wsSave({ path: '/fixture/unsent' }, '提交'); await tick();
        pending.shift().reject(new Error('模拟断线')); await failedFirst; await skippedSecond;
        const queueStopped = wsUncertain && pending.length === 0 && input.value === '/fixture/unsent' && wsPathDirty && document.querySelector('#ws-msg').textContent.includes('没有发送');
        document.querySelector('#ws-check').click(); await tick(); pending.shift().reject(new Error('读取失败')); await tick();
        const readFailed = wsUncertain && input.value === '/fixture/unsent' && document.querySelector('#ws-msg').textContent.includes('读取失败');
        document.querySelector('#ws-check').click(); await tick(); pending.shift().resolve(fixture('/fixture/second')); await tick();
        const queueRecovered = !wsUncertain && input.value === '/fixture/unsent' && wsPathDirty;
        edit('/fixture/second');
        const tidy = document.querySelector('#ws-tidy'); tidy.checked = true; tidy.dispatchEvent(new Event('change', { bubbles: true })); await tick();
        pending.shift().reject(new Error('模拟保存失败')); await wsQueue;
        const failure = tidy.checked && wsTidyDirty && wsUncertain && document.querySelector('#ws-msg').textContent.includes('未确认') && !document.querySelector('#ws-check').hidden;
        document.querySelector('#ws-check').click(); await tick(); pending.shift().resolve(fixture('/fixture/second')); await tick();
        const reread = !wsUncertain && tidy.checked && wsTidyDirty && document.querySelector('#ws-msg').textContent.includes('可能再次变化');
        let pickResolve; window.pywebview = { api: { pick_folder: () => new Promise(resolve => { pickResolve = resolve; }) } };
        edit('/fixture/manual'); const pick = wsPick(); await tick(); edit('/fixture/newer'); pickResolve('/fixture/picked'); await pick;
        const picker = input.value === '/fixture/newer' && wsPathDirty && document.querySelector('#ws-msg').textContent.includes('所选文件夹未使用');
        window.confirm = () => false; window.pywebview = { api: { pick_folder: async () => '/fixture/picked' } }; await wsPick();
        const cancelReplace = input.value === '/fixture/newer' && wsPathDirty && !wsPicking;
        return { reload, staleIgnored, queued, afterFirst, afterSecond, queueStopped, readFailed, queueRecovered, failure, reread, picker, cancelReplace };
      } finally {
        api = old.api; window.pywebview = old.py; window.confirm = old.confirm; wsNow = old.now; wsPathDirty = old.dirty;
        wsPathRevision = old.pathRev; wsTidyRevision = old.tidyRev; wsTidyDirty = old.tidyDirty; wsPending = 0; wsPicking = false; wsUncertain = false; wsChecking = false; wsTidyControls(false);
        if (old.now) wsShow(old.now, !old.dirty, true); input.value = old.path; document.querySelector('#ws-tidy').checked = old.tidy; state.settings.working_dir = old.workingDir; document.querySelector('#ws-save').hidden = !old.dirty;
      }
    });
    assert.deepEqual(workspaceDraft, { reload: true, staleIgnored: true, queued: true, afterFirst: true, afterSecond: true, queueStopped: true, readFailed: true, queueRecovered: true, failure: true, reread: true, picker: true, cancelReplace: true }, '工作文件夹草稿或保存竞争保护不正确');
    const tidySafety = await page.evaluate(async () => {
      const old = { api, now: wsNow, path: document.querySelector('#ws-path').value, dirty: wsPathDirty,
        pathRev: wsPathRevision, tidyRev: wsTidyRevision, tidyDirty: wsTidyDirty, tidy: document.querySelector('#ws-tidy').checked, confirm: window.confirm };
      const requests = [], confirmations = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const fixture = (path, loose = 2) => ({ path, tidy: false, default: '/fixture/default', is_default: false, project: false, folders: 0, loose, loose_names: ['模拟文件.txt'] });
      api = (path, body, ...args) => path === '/api/workspace/tidy' ? new Promise((resolve, reject) => requests.push({ body, resolve, reject })) : old.api(path, body, ...args);
      window.confirm = text => { confirmations.push(text); return true; };
      const input = document.querySelector('#ws-path'), button = document.querySelector('#ws-tidy-now');
      const edit = value => { input.value = value; input.dispatchEvent(new Event('input', { bubbles: true })); };
      try {
        wsPathDirty = false; wsShow(fixture('/fixture/current')); edit('/fixture/new-draft');
        wsPending = 1; button.click(); await tick();
        const pendingBlocked = requests.length === 0 && document.querySelector('#ws-msg').textContent.includes('完成后'); wsPending = 0;
        button.click(); await tick();
        const confirmsPath = confirmations[0].includes('/fixture/current') && confirmations[0].includes('尚未使用') && requests[0].body.expected_path === '/fixture/current';
        const busy = wsTidying && uiPrefsReloadBlocked() && ['ws-save','ws-pick','ws-reset','ws-tidy','ws-tidy-now'].every(id => document.getElementById(id).disabled);
        edit('/fixture/newer-draft'); await wsSave({ path: '/fixture/newer-draft' }, '保存');
        const saveBlocked = requests.length === 1 && document.querySelector('#ws-msg').textContent.includes('正在整理');
        requests.shift().resolve({ moved: 2, skipped: 0, state: fixture('/fixture/current', 0) }); await tick();
        const preserved = !wsTidying && input.value === '/fixture/newer-draft' && wsPathDirty && !document.querySelector('#ws-save').disabled;
        wsShow(fixture('/fixture/current')); button.click(); await tick(); requests.shift().reject(new Error('模拟连接中断')); await tick();
        const uncertain = wsTidyUncertain && button.disabled && !document.querySelector('#ws-tidy-reviewed').hidden && document.querySelector('#ws-msg').textContent.includes('检查文件夹');
        button.click(); await tick(); const noRetry = requests.length === 0;
        document.querySelector('#ws-tidy-reviewed').click(); const reviewed = !wsTidyUncertain && !button.disabled;
        button.click(); await tick(); const conflict = new Error('工作文件夹已变化，请刷新并确认要整理的位置。'); conflict.status = 409; requests.shift().reject(conflict); await tick();
        const conflictText = document.querySelector('#ws-msg').textContent === conflict.message;
        return { pendingBlocked, confirmsPath, busy, saveBlocked, preserved, uncertain, noRetry, reviewed, conflictText };
      } finally {
        api = old.api; window.confirm = old.confirm; wsNow = old.now; wsPathDirty = old.dirty; wsPathRevision = old.pathRev;
        wsTidyRevision = old.tidyRev; wsTidyDirty = old.tidyDirty; wsPending = 0; wsTidying = false; wsTidyUncertain = false; wsUncertain = false; wsChecking = false; wsTidyControls(false);
        if (old.now) wsShow(old.now, !old.dirty, true); input.value = old.path; document.querySelector('#ws-tidy').checked = old.tidy; document.querySelector('#ws-save').hidden = !old.dirty;
      }
    });
    assert.deepEqual(tidySafety, { pendingBlocked: true, confirmsPath: true, busy: true, saveBlocked: true, preserved: true, uncertain: true, noRetry: true, reviewed: true, conflictText: true }, '整理工作文件夹的确认、并发或失败提示不正确');
    const restartSafety = await page.evaluate(async () => {
      const old = { api, post: postYd, input: document.querySelector('#input').value };
      let pid = 123, posts = 0;
      api = async (path, ...args) => path === '/api/ping' ? { pid, version: '模拟版本', stale: false } : old.api(path, ...args);
      postYd = async () => { posts++; throw new Error('模拟断线'); };
      try {
        await restartNow(); clearTimeout(restartTimer);
        const uncertain = restartUncertain && restartPending && !document.querySelector('#stale-check').hidden;
        await restartNow(); const noRetry = posts === 1;
        await inspectRestart(); const waiting = restartUncertain && !restartReady;
        document.querySelector('#input').value = '尚未发送的草稿'; pid = 456;
        await inspectRestart();
        const ready = restartReady && !restartUncertain && !document.querySelector('#stale-reload').hidden;
        document.querySelector('#stale-reload').click();
        const draftBlocked = document.querySelector('#input').value === '尚未发送的草稿' && document.querySelector('#stale-how').textContent.includes('仍有草稿');
        return { uncertain, noRetry, waiting, ready, draftBlocked };
      } finally {
        clearTimeout(restartTimer); restartPending = restartUncertain = restartChecking = restartReady = restartReviewed = false; restartPid = 0;
        document.querySelector('#input').value = old.input; api = old.api; postYd = old.post;
        document.querySelector('#stale-banner').hidden = true; document.querySelector('#stale-check').hidden = true; document.querySelector('#stale-reviewed').hidden = true; document.querySelector('#stale-reload').hidden = true;
      }
    });
    assert.deepEqual(restartSafety, { uncertain: true, noRetry: true, waiting: true, ready: true, draftBlocked: true }, '重启结果或草稿保护失败');
    const remoteDraft = await page.evaluate(async () => {
      const original = { api, info: voiceInfo, node: localTtsNode, baseline: remoteHostBaseline, dirty: remoteHostDirty, revision: remoteHostRevision };
      const pending = [], sent = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const info = structuredClone(voiceInfo); info.settings.tts = 'local'; info.local_tts = { job: {}, remote: {} };
      api = (path, body, ...args) => {
        if (path === '/api/voice/remote/script') return Promise.resolve({ script: '模拟脚本', remote: {} });
        if (path === '/api/voice/remote/connect') return new Promise((resolve, reject) => { sent.push(body); pending.push({ resolve, reject }); });
        if (path === '/api/voice/remote') return Promise.resolve({host: '192.0.2.1', on: true, made: true});
        if (path === '/api/voice') return Promise.resolve(structuredClone(info));
        return original.api(path, body, ...args);
      };
      try {
        localTtsNode = null; remoteHostBaseline = ''; remoteHostDirty = false; remoteHostRevision = 0; voiceInfo = info;
        document.querySelector('#v-tts').value = 'local'; renderVoicePick(); await tick();
        const box = document.querySelector('#v-tts-remote'), host = document.querySelector('#v-remote-host'); box.open = true;
        const notice = box.querySelector('#v-remote-notice'), guide = box.querySelector('ol');
        const disclosure = notice.textContent.includes('文字和参考声音') && notice.textContent.includes('费用') && host.getAttribute('aria-describedby') === notice.id && guide.textContent.includes('0.0.0.0/0') && guide.textContent.includes('暴露风险') && !box.textContent.includes('永久免费') && !box.textContent.includes('不扣钱');
        host.value = '192.0.2.1'; host.dispatchEvent(new Event('input', { bubbles: true })); host.focus();
        box.querySelector('#v-remote-make').click(); await tick(); host.focus(); renderVoicePick(); await tick();
        const rerender = { same: box === document.querySelector('#v-tts-remote'), host: host.value, focused: document.activeElement === host, open: box.open, script: box.querySelector('#v-remote-script').value, blocked: uiPrefsReloadBlocked() };
        document.querySelector('#v-tts').value = 'edge'; renderVoicePick();
        const detachedBlocked = uiPrefsReloadBlocked() && remoteHostDirty;
        document.querySelector('#v-tts').value = 'local'; renderVoicePick(); await tick();
        const restored = document.querySelector('#v-remote-host') === host && host.value === '192.0.2.1' && box.open;
        box.querySelector('#v-remote-go').click(); await tick();
        const busy = remoteTtsPending && box.querySelector('#v-remote-off').disabled;
        host.value = '192.0.2.2'; host.dispatchEvent(new Event('input', { bubbles: true }));
        info.local_tts.remote = { host: '192.0.2.1', on: true, ok: true, call_ok: true, rtf: 1 };
        pending.shift().resolve({ host: '192.0.2.1' }); await tick(); await tick();
        const after = { value: host.value, dirty: remoteHostDirty, pending: remoteTtsPending, status: box.querySelector('#v-remote-status').textContent };
        box.querySelector('#v-remote-go').click(); await tick(); pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = remoteTtsUncertain && box.querySelector('#v-remote-go').disabled && box.querySelector('#v-remote-script').value === '' && uiPrefsReloadBlocked();
        box.querySelector('#v-remote-ack').click();
        const cannotSkip = remoteTtsUncertain;
        box.querySelector('#v-remote-check').click(); await tick();
        const reviewed = remoteTtsChecked && host.value === '192.0.2.2' && box.querySelector('#v-remote-status').textContent.includes('旧请求仍可能迟到');
        box.querySelector('#v-remote-ack').click();
        const recovered = !remoteTtsUncertain && !box.querySelector('#v-remote-go').disabled;
        return { rerender, disclosure, detachedBlocked, restored, busy, after, sent, uncertain, cannotSkip, reviewed, recovered };
      } finally {
        clearTimeout(localTtsTimer); localTtsNode?.remove(); api = original.api; voiceInfo = original.info; localTtsNode = original.node; remoteHostBaseline = original.baseline; remoteHostDirty = original.dirty; remoteHostRevision = original.revision; remoteTtsUncertain = false; remoteTtsChecked = false; remoteTtsPending = false;
        renderVoiceForm();
      }
    });
    assert.deepEqual(remoteDraft.rerender, { same: true, host: '192.0.2.1', focused: true, open: true, script: '模拟脚本', blocked: true }, '刷新覆盖了远程朗读表单');
    assert.ok(remoteDraft.disclosure, '远程朗读的数据、费用或公网暴露说明不完整');
    assert.ok(remoteDraft.detachedBlocked && remoteDraft.restored && remoteDraft.busy, '切换模型或连接期间未保留远程设置');
    assert.equal(remoteDraft.after.value, '192.0.2.2'); assert.equal(remoteDraft.after.dirty, true); assert.equal(remoteDraft.after.pending, false);
    assert.ok(remoteDraft.after.status.includes('新输入的地址还未连接。') && !remoteDraft.after.status.includes('正在连接'), '连接完成后状态没有更新');
    assert.deepEqual(remoteDraft.sent, [{ host: '192.0.2.1' }, { host: '192.0.2.2' }]);
    assert.ok(remoteDraft.uncertain && remoteDraft.cannotSkip && remoteDraft.reviewed && remoteDraft.recovered, '远程朗读断线后没有核对保护');
    if (width >= 980) {
      const chatWidth = await page.evaluate(() => {
        const body = document.body, view = body.dataset.view, her = body.classList.contains('mode-her');
        try { body.dataset.view = 'chat'; body.classList.remove('mode-her'); return document.querySelector('.views').getBoundingClientRect().width; }
        finally { body.dataset.view = view; body.classList.toggle('mode-her', her); }
      });
      assert.equal(chatWidth,552,'对话页应匹配流光宽度');
    }
    await page.evaluate(() => document.querySelector('.nav[data-view="memory"]').click());
    await page.waitForSelector('#sky-close', { visible: true });
    assert.equal(await page.$eval('#mem-listview', el => el.open), false, '记忆列表默认应收起');
    await page.click('#sky-close');
    await page.waitForSelector('#mem-listview[open]');
    const memoryLayout = await page.evaluate(() => {
      const sky = document.querySelector('#mem-sky'), main = document.querySelector('.memory-main'), tools = document.querySelector('.memory-tools');
      const s = sky.getBoundingClientRect(), m = main.getBoundingClientRect(), t = tools.getBoundingClientRect();
      const details = document.querySelector('#meaning-card'), wasOpen = details.open; details.open = true;
      const title = details.querySelector('summary b'), titleStyle = getComputedStyle(title);
      const titleFits = title.getBoundingClientRect().height <= parseFloat(titleStyle.lineHeight) * 1.5 && title.scrollWidth <= title.clientWidth + 1;
      const controls = [...document.querySelectorAll('#memory-form input, #memory-form select, #memory-form button:not([hidden]), #meaning-card input, #meaning-card select, #meaning-card button:not([hidden])')].filter(x => x.getClientRects().length);
      const fits = controls.every(control => {
        const r = control.getBoundingClientRect(), parent = control.closest('.memory-main, .memory-tools').getBoundingClientRect();
        return r.left >= parent.left - 1 && r.right <= parent.right + 1;
      }) && main.scrollWidth <= main.clientWidth + 1 && tools.scrollWidth <= tools.clientWidth + 1;
      details.open = wasOpen;
      return {sideBySide:m.left >= s.right, toolsBelowSky:t.top >= s.bottom - 1, fits, titleFits};
    });
    assert.deepEqual(memoryLayout, {sideBySide:width >= 980, toolsBelowSky:true, fits:true, titleFits:true}, '记忆星图、列表及整理工具布局不正确');
    await page.waitForSelector('#memory-list button.m-content', { visible: true });
    const memoryToggle = await page.$('#memory-list button.m-content');
    await page.keyboard.press('Tab');
    await memoryToggle.focus();
    await page.keyboard.press('Enter');
    assert.equal(await memoryToggle.evaluate(el => el.getAttribute('aria-expanded')), 'true', '记忆详情不能用键盘展开');
    await page.keyboard.press('Space');
    assert.equal(await memoryToggle.evaluate(el => el.getAttribute('aria-expanded')), 'false', '记忆详情不能用键盘收起');
    await page.click('#sky-open');
    await page.waitForFunction(() => document.querySelector('#mem-sky').dataset.open === '1');
    await new Promise(r => setTimeout(r, 400));
    const skyControlsAccessible = await page.evaluate(() => ['#sky-search', '#sky-close'].every(selector => {
      const e = document.querySelector(selector), r = e.getBoundingClientRect(), panel = document.querySelector('.views').getBoundingClientRect();
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return r.width > 0 && r.top >= panel.top && r.bottom <= panel.bottom && (hit === e || e.contains(hit));
    }));
    assert.ok(skyControlsAccessible, '星图搜索或收起按钮被遮挡或裁切');
    const skyFullHeight = await page.evaluate(() => innerWidth <= 760 || document.querySelector('.views').getBoundingClientRect().height >= innerHeight - 100);
    assert.ok(skyFullHeight, '展开星图时面板没有恢复完整高度');
    if (width <= 360) {
      await page.evaluate(m => {
        skyShow(m);
        document.querySelector('#sky-pos').textContent = '关于你 · 1 / 2';
        document.querySelector('#sky-back').hidden = false;
      }, sampleMemory);
      const narrowLayout = await page.evaluate(() => {
        const selectors = ['#sky-search', '#sky-back', '#sky-close', '#sky-prev', '#sky-pos', '#sky-next', '#sky-fold'];
        const panel = document.querySelector('.views').getBoundingClientRect();
        return selectors.every(sel => {
          const el = document.querySelector(sel), r = el.getBoundingClientRect();
          return r.left >= panel.left && r.right <= panel.right && r.top >= panel.top && r.bottom <= panel.bottom && el.scrollWidth <= el.clientWidth + 1;
        });
      });
      assert.ok(narrowLayout, '窄屏星图搜索或卡片导航被截断');
    }
    await page.click('#sky-close');
    await page.waitForFunction(() => document.querySelector('#mem-sky').dataset.open === '0');
    const memoryReads = await page.evaluate(async () => {
      const saved = {api, list:memAll, deleted:deletedItems, known:memoryReadKnown, deletedKnown:deletedReadKnown};
      const pending = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, ...args) => ['/api/memories', '/api/memories/recently-deleted'].includes(path)
        ? new Promise((resolve, reject) => pending.push({path, resolve, reject})) : saved.api(path, ...args);
      const status = id => document.querySelector(`#memory-${id}-status`).textContent;
      try {
        memoryReadKnown = false; deletedReadKnown = false;
        const first = loadMemories();
        const loading = status('read').includes('正在读取');
        pending.shift().resolve({memories:null, keeper:{}}); await first;
        const invalid = status('read').includes('尚未取得') && !document.querySelector('#memory-read-retry').hidden;
        const earlier = loadMemories(), later = loadMemories();
        pending.shift().reject(Error('旧请求失败')); await earlier;
        const staleIgnored = status('read').includes('正在读取');
        pending.shift().resolve({memories:[], keeper:{enabled:false}}); await tick();
        pending.shift().reject(Error('最近删除断线')); await later;
        const partial = document.querySelector('#memory-read-feedback').hidden && status('deleted').includes('读取失败') && !document.querySelector('#memory-deleted-retry').hidden;
        document.querySelector('#memory-deleted-retry').click(); await tick();
        pending.shift().resolve({items:[]}); await tick();
        const recovered = document.querySelector('#memory-deleted-feedback').hidden;
        const refresh = loadMemories(); pending.shift().reject(Error('断线')); await refresh;
        const oldData = status('read').includes('上次结果') && status('deleted').includes('上次结果');
        return {loading, invalid, staleIgnored, partial, recovered, oldData};
      } finally {
        api = saved.api; memoryReq++; deletedReq++; memAll = saved.list; deletedItems = saved.deleted;
        memoryReadKnown = saved.known; deletedReadKnown = saved.deletedKnown;
        memoryReadStatus('read', '', false); memoryReadStatus('deleted', '', false); renderMemoryPage(); renderDeleted();
      }
    });
    assert.deepEqual(memoryReads, {loading:true, invalid:true, staleIgnored:true, partial:true, recovered:true, oldData:true}, '记忆与最近删除读取状态、竞态或恢复不正确');
    const memoryRecordSafety = await page.evaluate(async () => {
      const old = { api, load: loadMemories, prompt: window.prompt };
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, body, ...args) => path.startsWith('/api/memories/record-fixture/') ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
      let refreshResult = true; loadMemories = async () => refreshResult;
      const m = { id: 'record-fixture', content: '模拟记忆', kind: 'fact', status: 'active', tags: [] };
      const host = document.createElement('div'); document.body.append(host);
      const card = () => { const c = renderMemory(m); host.append(c); return c; };
      try {
        memoryActionPending = false; memoryActionUncertain = false; memoryActionControls(); window.prompt = () => null;
        const first = card(); first.querySelector('.m-acts button').click(); await tick();
        const canceled = calls.length === 0 && !memoryActionPending;
        first.querySelectorAll('.m-acts button')[1].click(); await tick();
        const second = card(); second.querySelectorAll('.m-acts button')[1].click();
        const locked = calls.length === 1 && memoryActionPending && second.querySelector('.m-acts button').disabled && uiPrefsReloadBlocked();
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = memoryActionUncertain && document.querySelector('#memory-action-status').textContent.includes('未确认') && !document.querySelector('#memory-action-refresh').hidden;
        refreshResult = false; document.querySelector('#memory-action-refresh').click(); await tick();
        const failedRead = memoryActionUncertain && document.querySelector('#memory-action-status').textContent.includes('读取失败');
        refreshResult = true; document.querySelector('#memory-action-refresh').click(); await tick();
        const restored = !memoryActionUncertain && !first.querySelector('.m-acts button').disabled && document.querySelector('#memory-action-status').textContent.includes('可能再次变化');
        first.querySelectorAll('.m-acts button')[1].click(); await tick(); refreshResult = false; pending.shift().resolve({}); await tick();
        const failedRefresh = memoryActionUncertain && document.querySelector('#memory-action-status').textContent.includes('已完成');
        return { canceled, locked, uncertain, failedRead, restored, failedRefresh };
      } finally {
        api = old.api; loadMemories = old.load; window.prompt = old.prompt; host.remove(); memoryActionPending = false; memoryActionUncertain = false; memoryActionControls(); document.querySelector('#memory-action-feedback').hidden = true;
      }
    });
    assert.deepEqual(memoryRecordSafety, { canceled: true, locked: true, uncertain: true, failedRead: true, restored: true, failedRefresh: true }, '单条记忆操作的并发或刷新保护失败');
    const memoryWorkSafety = await page.evaluate(async () => {
      const old = { api, load: loadMemories };
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, body, ...args) => ['/api/memories/organize', '/api/memories/merge'].includes(path) ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
      loadMemories = () => {};
      try {
        memoryWorkPending = false; memoryWorkUncertain = false; memoryWorkControls();
        const run = memoryWork('old'); await tick(); await memoryWork('merge');
        const locked = calls.length === 1 && calls[0].body.include_old && ['memory-organize', 'memory-organize-old', 'memory-merge'].every(id => document.getElementById(id).disabled);
        pending.shift().reject(new Error('模拟断线')); await run;
        const uncertain = memoryWorkUncertain && uiPrefsReloadBlocked() && !document.querySelector('#memory-work-reviewed').hidden && document.querySelector('#memory-work-notice').textContent.includes('可能仍在进行');
        await memoryWork('merge'); const noRetry = calls.length === 1;
        document.querySelector('#memory-work-reviewed').click();
        const merge = memoryWork('merge'); await tick(); pending.shift().resolve({ ok: true, merged: [] }); await merge;
        const success = !memoryWorkUncertain && !document.querySelector('#memory-merge').disabled && document.querySelector('#memory-work-notice').textContent.includes('未发现重复记忆');
        const partial = memoryWork('recent'); await tick(); pending.shift().resolve({ ok: false, error: '模拟中断' }); await partial;
        const partialNotice = memoryWorkUncertain && document.querySelector('#memory-work-notice').textContent.includes('部分结果');
        return { locked, uncertain, noRetry, success, partialNotice };
      } finally {
        api = old.api; loadMemories = old.load; memoryWorkPending = false; memoryWorkUncertain = false; memoryWorkControls(); document.querySelector('#memory-work-notice').textContent = '';
      }
    });
    assert.deepEqual(memoryWorkSafety, { locked: true, uncertain: true, noRetry: true, success: true, partialNotice: true }, '整理与合并的并发或结果提示失败');
    const memoryAutoSafety = await page.evaluate(async () => {
      const old = { api, known: memoryAutoKnown, pending: memoryAutoPending, uncertain: memoryAutoUncertain,
        checked: document.querySelector('#memory-auto').checked, list: memAll };
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, body, ...args) => (path === '/api/memories' || path === '/api/memory/auto') ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
      const checkbox = document.querySelector('#memory-auto'), notice = document.querySelector('#memory-auto-notice');
      try {
        memoryAutoKnown = true; memoryAutoPending = false; memoryAutoUncertain = false; checkbox.checked = false; memoryAutoControls();
        const stale = loadMemories(); await tick(); checkbox.checked = true; checkbox.dispatchEvent(new Event('change', { bubbles: true })); await tick();
        const locked = checkbox.disabled && calls[1].body.enabled === true;
        pending.shift().resolve({ keeper: { enabled: false }, memories: [] }); await stale;
        const staleIgnored = checkbox.checked;
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = memoryAutoUncertain && checkbox.disabled && !document.querySelector('#memory-auto-check').hidden && notice.textContent.includes('不一定') && uiPrefsReloadBlocked();
        document.querySelector('#memory-auto-check').click(); await tick(); pending.shift().reject(new Error('模拟读取失败')); await tick();
        const retry = memoryAutoUncertain && checkbox.disabled && notice.textContent.includes('读取失败');
        document.querySelector('#memory-auto-check').click(); await tick(); pending.shift().resolve({ keeper: { enabled: false } }); await tick();
        const recovered = !memoryAutoUncertain && !checkbox.checked && !checkbox.disabled && notice.textContent.includes('已读取');
        checkbox.checked = true; checkbox.dispatchEvent(new Event('change', { bubbles: true })); await tick();
        pending.shift().resolve({ keeper: { enabled: true } }); await tick();
        const saved = checkbox.checked && !checkbox.disabled && notice.textContent.includes('已保存');
        return { locked, staleIgnored, uncertain, retry, recovered, saved };
      } finally {
        api = old.api; memAll = old.list; memoryAutoKnown = old.known; memoryAutoPending = old.pending; memoryAutoUncertain = old.uncertain;
        checkbox.checked = old.checked; memoryAutoControls(); notice.textContent = '';
      }
    });
    assert.deepEqual(memoryAutoSafety, { locked: true, staleIgnored: true, uncertain: true, retry: true, recovered: true, saved: true }, '记忆整理开关的异步状态保护失败');
    const memoryAddSafety = await page.evaluate(async () => {
      const old = { api, load: loadMemories, value: document.querySelector('#memory-content').value,
        kind: document.querySelector('#memory-kind').value, tab: memState.tab, search: document.querySelector('#mem-search').value };
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, body, ...args) => path === '/api/memories' && body ? new Promise((resolve, reject) => { calls.push(body); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
      loadMemories = () => {};
      const form = document.querySelector('#memory-form'), field = document.querySelector('#memory-content'), kind = document.querySelector('#memory-kind');
      const edit = value => { field.value = value; field.dispatchEvent(new Event('input', { bubbles: true })); };
      const submit = () => form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
      try {
        memoryAddPending = false; memoryAddUncertain = false; memoryAddControls(); kind.value = 'fact'; edit('第一条');
        submit(); await tick(); submit(); edit('第二条'); kind.value = 'plan'; kind.dispatchEvent(new Event('change', { bubbles: true }));
        const single = calls.length === 1 && calls[0].content === '第一条' && calls[0].kind === 'fact' && document.querySelector('#memory-submit').disabled;
        pending.shift().resolve({}); await tick();
        const retained = field.value === '第二条' && kind.value === 'plan' && document.querySelector('#memory-add-status').textContent.includes('尚未提交');
        submit(); await tick(); pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = memoryAddUncertain && field.value === '第二条' && uiPrefsReloadBlocked() && !document.querySelector('#memory-add-reviewed').hidden;
        submit(); const noRetry = calls.length === 2;
        document.querySelector('#memory-add-reviewed').click();
        const reviewed = !memoryAddUncertain && !document.querySelector('#memory-submit').disabled && field.value === '第二条';
        return { single, retained, uncertain, noRetry, reviewed };
      } finally {
        api = old.api; loadMemories = old.load; field.value = old.value; kind.value = old.kind; memState.tab = old.tab; document.querySelector('#mem-search').value = old.search;
        memoryAddPending = false; memoryAddUncertain = false; memoryAddControls(); document.querySelector('#memory-add-status').textContent = '';
      }
    });
    assert.deepEqual(memoryAddSafety, { single: true, retained: true, uncertain: true, noRetry: true, reviewed: true }, '添加记忆的草稿或重复提交保护失败');
    const meaningSafety = await page.evaluate(async () => {
      const old = { api, confirm: window.confirm, info: meaningInfo, dirty: meaningDirty, pending: meaningPending, revision: meaningRevision, selected: meaningSelected };
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      const fixture = { provider: 'custom', base_url: 'https://example.invalid/v1', model: 'one', enabled: true,
        providers: [{ id: 'custom', name: '自定义', key_env: 'EXAMPLE', key_url: '' }, { id: 'off', name: '关闭', key_env: '', key_url: '' }] };
      api = (path, body, ...args) => path.startsWith('/api/memory/meaning') ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
      const input = (id, value) => { const el = document.querySelector(id); el.value = value; el.dispatchEvent(new Event('input', { bubbles: true })); };
      try {
        meaningInfo = fixture; meaningDirty = false; meaningPending = false; renderMeaning(false); meaningButtons();
        const read = loadMeaning(); await tick(); input('#mn-model', 'edited'); pending.shift().resolve(fixture); await read;
        const staleRead = document.querySelector('#mn-model').value === 'edited' && meaningDirty && uiPrefsReloadBlocked();
        input('#mn-key', 'mock-key'); window.confirm = () => false;
        const provider = document.querySelector('#mn-provider'); provider.value = 'off'; provider.dispatchEvent(new Event('change', { bubbles: true }));
        const canceled = provider.value === 'custom' && document.querySelector('#mn-key').value === 'mock-key';
        const save = meaningAction(false); await tick(); const snapshot = calls.at(-1).body; input('#mn-model', 'newer'); input('#mn-key', 'new-mock-key');
        const blocked = document.querySelector('#mn-save').disabled && document.querySelector('#mn-test').disabled;
        pending.shift().resolve({ meaning: { ...fixture, model: 'edited' } }); await save;
        const savedDraft = snapshot.model === 'edited' && document.querySelector('#mn-model').value === 'newer' && document.querySelector('#mn-key').value === 'new-mock-key' && meaningDirty;
        const test = meaningAction(true); await tick(); pending.shift().resolve({ meaning: { ...fixture, model: 'newer' } }); await tick();
        input('#mn-model', 'after-test'); pending.shift().resolve({ ok: true, ms: 1, query: '示例', pairs: [{ text: 'a', score: 1 }, { text: 'b', score: 0 }] }); await test;
        const staleTest = meaningDirty && document.querySelector('#mn-result').textContent.includes('不适用于') && document.querySelector('#mn-result').title === '';
        const failing = meaningAction(false); await tick(); pending.shift().reject(new Error('模拟断线')); await failing;
        const uncertain = meaningDirty && document.querySelector('#mn-model').value === 'after-test' && document.querySelector('#mn-result').textContent.includes('未确认');
        return { staleRead, canceled, blocked, savedDraft, staleTest, uncertain };
      } finally {
        api = old.api; window.confirm = old.confirm; meaningInfo = old.info; meaningDirty = old.dirty; meaningPending = old.pending; meaningRevision = old.revision; meaningSelected = old.selected;
        if (meaningInfo) renderMeaning(false); meaningButtons();
      }
    });
    assert.deepEqual(meaningSafety, { staleRead: true, canceled: true, blocked: true, savedDraft: true, staleTest: true, uncertain: true }, '向量服务草稿或异步结果保护失败');
    const memoryControls = await page.evaluate(async () => {
      memAll = Array.from({ length: 35 }, (_, i) => ({ id: `paging-${i}`, content: `模拟记忆 ${i}`, kind: 'preference', status: 'active', source: 'user', created_at: i + 1 }));
      memAll.push({ id: 'lesson-fixture', content: '模拟学习记录', kind: 'lesson', status: 'active', source: 'user' });
      memState.tab = 'about'; memState.query = ''; memState.shown = 0; renderMemoryPage();
      const input = document.querySelector('#mem-search');
      input.value = '尚未完成的搜索'; input.dispatchEvent(new Event('input', { bubbles: true }));
      document.querySelector('#mem-kinds [data-tab="lesson"]').focus();
      document.querySelector('#mem-kinds [data-tab="lesson"]').click();
      await new Promise(resolve => setTimeout(resolve, 180));
      const switched = { value: input.value, query: memState.query, focus: document.activeElement.dataset.tab,
        pressed: document.querySelector('#mem-kinds [data-tab="lesson"]').getAttribute('aria-pressed') };
      document.querySelector('#mem-kinds [data-tab="about"]').focus();
      renderMemoryPage();
      const refreshFocus = document.activeElement.dataset.tab;
      document.querySelector('#mem-kinds [data-tab="about"]').click();
      const older = () => document.querySelector('#memory-list [data-mem-page="older"]');
      const newer = () => document.querySelector('#memory-list [data-mem-page="newer"]');
      older().focus(); older().click();
      const count = document.querySelectorAll('#memory-list .memory').length;
      const firstId = document.querySelector('#memory-list .memory')?.dataset.id;
      renderMemoryPage();
      const focusPreserved = document.activeElement.dataset.memPage === 'older';
      older().click(); older().click(); older().click();
      const firstPage = document.querySelectorAll('#memory-list .memory').length === 5 && older().getAttribute('aria-disabled') === 'true' && document.querySelector('#memory-list .memory')?.dataset.id === 'paging-0';
      newer().click();
      const wentBack = document.querySelector('#memory-list .memory')?.dataset.id === 'paging-5' && document.activeElement.dataset.memPage === 'newer';
      return { switched, refreshFocus, count, firstId, focusPreserved, firstPage, wentBack,
        searchName: input.getAttribute('aria-label'), groupRole: document.querySelector('#mem-kinds').getAttribute('role') };
    });
    assert.deepEqual(memoryControls.switched, { value: '', query: '', focus: 'lesson', pressed: 'true' }, '切换类别被待处理的搜索覆盖，或焦点/状态丢失');
    assert.equal(memoryControls.refreshFocus, 'about', '刷新记忆类别时焦点丢失');
    assert.equal(memoryControls.count, 10, '记忆翻页应保持每页十条');
    assert.equal(memoryControls.firstId, 'paging-15', '没有显示较早的记忆');
    assert.ok(memoryControls.focusPreserved && memoryControls.firstPage && memoryControls.wentBack, '记忆翻页、焦点或边界不正确');
    assert.equal(memoryControls.searchName, '搜索记忆');
    assert.equal(memoryControls.groupRole, 'group');
    const archivePaging = await page.evaluate(() => {
      const saved = {all: memAll, query: memState.query, tab: memState.tab, shown: memState.shown, target: memState.targetId,
        deleted: deletedItems, deletedPage, oldPage: oldMemoryPage, historyOpen: document.querySelector('#mem-history').open, deletedOpen: document.querySelector('#mem-deleted').open};
      try {
        memAll = Array.from({length: 215}, (_, i) => ({id:`old-${i}`, content:`更正记忆 ${i}`, kind:'fact', status:'denied', created_at:i + 1}));
        memState.query = ''; memState.targetId = null; oldMemoryPage = 0; renderMemoryPage();
        document.querySelector('#mem-history').open = true;
        const oldBox = document.querySelector('#memory-old'), older = () => oldBox.querySelector('[data-archive-page="older"]');
        const initial = oldBox.querySelectorAll('.memory').length === 10 && oldBox.querySelector('.memory').dataset.id === 'old-214';
        older().focus(); older().click(); renderMemoryPage();
        const focus = document.activeElement.dataset.archivePage === 'older' && oldBox.querySelector('.memory').dataset.id === 'old-204';
        for (let i = 0; i < 30; i++) older().click();
        const earliest = oldBox.querySelectorAll('.memory').length === 5 && oldBox.lastElementChild.dataset.id === 'old-0' && older().getAttribute('aria-disabled') === 'true';
        memState.query = '更正记忆 123'; renderMemoryPage();
        const searched = oldMemoryPage === 0 && oldBox.querySelectorAll('.memory').length === 1 && oldBox.querySelector('.memory').dataset.id === 'old-123';
        deletedItems = Array.from({length: 23}, (_, i) => ({id:`deleted-${i}`, content:`已删除 ${i}`, at:1700000000 - i, days_left:20}));
        deletedPage = 0; renderDeleted(); document.querySelector('#mem-deleted').open = true;
        const deletedBox = document.querySelector('#memory-deleted');
        const deletedFirst = deletedBox.querySelectorAll('.mem-deleted-row').length === 10 && deletedBox.textContent.includes('已删除 0');
        deletedBox.querySelector('[data-archive-page="older"]').click();
        const deletedNext = deletedBox.querySelectorAll('.mem-deleted-row').length === 10 && deletedBox.textContent.includes('已删除 10') && deletedBox.querySelector('.memory-record-action').textContent === '找回';
        deletedItems = deletedItems.slice(0, 4); renderDeleted();
        const clamped = deletedPage === 0 && deletedBox.querySelectorAll('.mem-deleted-row').length === 4;
        return {initial, focus, earliest, searched, deletedFirst, deletedNext, clamped};
      } finally {
        memAll = saved.all; memState.query = saved.query; memState.tab = saved.tab; memState.shown = saved.shown; memState.targetId = saved.target;
        deletedItems = saved.deleted; deletedPage = saved.deletedPage; oldMemoryPage = saved.oldPage;
        document.querySelector('#mem-history').open = saved.historyOpen; document.querySelector('#mem-deleted').open = saved.deletedOpen;
        renderMemoryPage(); renderDeleted();
      }
    });
    assert.deepEqual(archivePaging, {initial:true, focus:true, earliest:true, searched:true, deletedFirst:true, deletedNext:true, clamped:true}, '历史记忆或最近删除的翻页、检索或找回入口不正确');
    await page.evaluate(() => loadMemories());
    await page.evaluate(() => document.querySelector('.nav[data-view="room"]').click());
    await page.waitForSelector('#outing-list .outing summary', { visible: true });
    assert.equal(await page.$eval('#outing-on', el => el.getAttribute('aria-label')), '允许自主上网');
    const roomLayout = await page.evaluate(() => {
      const scene = document.querySelector('.room-scene'), outings = document.querySelector('.room-outings');
      const a = scene.getBoundingClientRect(), b = outings.getBoundingClientRect();
      const overflow = [];
      const childrenFit = parent => [...parent.querySelectorAll('.period-opt, #room-now, .outing-go, .outing-switch')].every(child => {
        const r = child.getBoundingClientRect(), p = parent.getBoundingClientRect();
        const fits = !r.width || (r.left >= p.left - 1 && r.right <= p.right + 1 && child.scrollWidth <= child.clientWidth + 1);
        if (!fits) overflow.push([child.id || child.className, r.left, r.right, p.left, p.right, child.scrollWidth, child.clientWidth]);
        return fits;
      });
      const labelsFit = [...scene.querySelectorAll('.period-opt')].every(option => [...option.children].every(label => {
        const r = label.getBoundingClientRect(), p = option.getBoundingClientRect();
        return r.left >= p.left - 1 && r.right <= p.right + 1;
      }));
      const period = scene.querySelector('.period-pick'), options = [...period.children];
      const oneRow = options.every(option => Math.abs(option.getBoundingClientRect().top - options[0].getBoundingClientRect().top) < 2);
      return {sideBySide:b.left >= a.right, fits:scene.scrollWidth <= scene.clientWidth + 1 && outings.scrollWidth <= outings.clientWidth + 1 && childrenFit(scene) && childrenFit(outings) && labelsFit,
        cards:scene.querySelectorAll('button#room-now.here').length, periods:options.length, periodWidth:period.clientWidth, oneRow, overflow};
    });
    assert.ok(!roomLayout.sideBySide && roomLayout.fits && roomLayout.cards === 1 && roomLayout.periods === 5 && roomLayout.oneRow, '她自己页应纵排，当前房间与五个天色选项完整可见: ' + JSON.stringify(roomLayout));
    const outingFits = await page.evaluate(() => {
      const row = document.querySelector('.outing > summary'), title = row.querySelector('.outing-did');
      return {title: title.getBoundingClientRect().width, client: row.clientWidth, scroll: row.scrollWidth};
    });
    assert.ok(outingFits.title >= Math.min(120, outingFits.client * .6) && outingFits.scroll <= outingFits.client + 1, '上网记录标题被挤窄或溢出: ' + JSON.stringify(outingFits));
    await page.focus('.outing > summary');
    await page.keyboard.press('Enter');
    assert.equal(await page.$eval('.outing', el => el.open), true, '上网记录无法键盘展开');
    assert.match(await page.$eval('.outing', el => el.textContent), /画面和声音需要同步/);
    await page.evaluate(() => loadOutings());
    assert.equal(await page.$eval('.outing', el => el.open), true, '刷新关闭了展开的上网记录');
    await page.focus('.outing > summary');
    await page.keyboard.press('Enter');
    assert.equal(await page.$eval('.outing', el => el.open), false, '上网记录无法键盘收起');
    const outingPreview = await page.evaluate(() => {
      const record = i => ({t: 1700000000 + i, status: 'done', did: `模拟记录 ${i}`, learned: []});
      const fixture = {running: false, today: 2, per_day: 12, records: Array.from({length: 8}, (_, i) => record(i))};
      outingShowAll = false; showOutings(fixture);
      const list = document.querySelector('#outing-list'), more = document.querySelector('#outing-more');
      const visible = () => [...list.querySelectorAll('.outing')].filter(row => !row.hidden).length;
      const first = visible() === 3 && !more.hidden && more.getAttribute('aria-expanded') === 'false' && document.querySelector('#outing-note').textContent.includes('最近 8 条');
      more.focus(); more.click();
      const expanded = visible() === 8 && document.activeElement === more && more.getAttribute('aria-expanded') === 'true';
      list.querySelectorAll('.outing')[5].open = true;
      showOutings({...fixture, records: [record(9), ...fixture.records.slice(0, 7)]});
      const refreshed = visible() === 8 && [...list.querySelectorAll('.outing')].some(row => row.dataset.t === String(record(5).t) && row.open);
      more.click();
      const collapsed = visible() === 3 && document.activeElement === more && more.getAttribute('aria-expanded') === 'false';
      const actionFirst = !!(document.querySelector('#outing-go').compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING);
      return {first, expanded, refreshed, collapsed, actionFirst};
    });
    assert.deepEqual(outingPreview, {first:true, expanded:true, refreshed:true, collapsed:true, actionFirst:true}, '上网记录分页、展开状态或操作位置不正确');
    const outingReadRecovery = await page.evaluate(async () => {
      const old = {api, known:outingRunningKnown, running:outingRunning};
      const fixture = {running:false, today:1, per_day:12, records:[{t:1700000001,status:'done',did:'已读取的记录'}]};
      let fail = false;
      api = async (path, ...args) => path.startsWith('/api/outings?') ? (fail ? Promise.reject(Error('断线')) : fixture) : old.api(path, ...args);
      try {
        await loadOutings(); fail = true; await loadOutings();
        const stale = !outingRunningKnown && document.querySelector('#outing-go').disabled && !document.querySelector('#outing-list-feedback').hidden && document.querySelector('#outing-list-status').textContent.includes('上次读取') && document.querySelector('#outing-list').textContent.includes('已读取的记录');
        await loadOutings(); const repeated = document.querySelector('#outing-list-status').textContent.includes('上次读取');
        fail = false; document.querySelector('#outing-list-retry').click();
        await new Promise(resolve => setTimeout(resolve, 0));
        const recovered = outingRunningKnown && document.querySelector('#outing-list-feedback').hidden;
        return {stale,repeated,recovered};
      } finally { api = old.api; outingRunningKnown = old.known; outingRunning = old.running; outingControls(); }
    });
    assert.deepEqual(outingReadRecovery, {stale:true,repeated:true,recovered:true}, '上网记录读取失败或重试状态异常');
    await page.evaluate(() => loadOutings());
    outingMock = true;
    await page.evaluate(() => loadOutings());
    await page.waitForFunction(() => !document.querySelector('#outing-on').disabled && !document.querySelector('#outing-go').disabled);
    await page.evaluate(() => document.querySelector('#outing-on').click());
    await page.waitForFunction(() => !document.querySelector('#outing-setting-check').hidden);
    assert.equal(await page.$eval('#outing-on', el => el.disabled), true, '不明开关允许重复保存');
    await page.evaluate(() => loadOutings());
    assert.equal(await page.$eval('#outing-on', el => el.disabled), true, '轮询解除不明开关保护');
    await page.click('#outing-setting-check');
    await page.waitForFunction(() => document.querySelector('#outing-setting-check').hidden);
    assert.equal(await page.$eval('#outing-on', el => el.checked), false);
    await page.click('#outing-go');
    await page.waitForFunction(() => !document.querySelector('#outing-go-check').hidden);
    await page.evaluate(() => loadOutings());
    assert.equal(await page.$eval('#outing-go', el => el.disabled), true, '轮询解除不明上网请求保护');
    assert.equal(outingGoCalls, 1);
    await page.click('#outing-go-check');
    await page.waitForFunction(() => !document.querySelector('#outing-go-reviewed').disabled);
    await page.click('#outing-go-reviewed');
    assert.equal(await page.$eval('#outing-go', el => el.disabled), false);
    outingMock = false;
    await page.evaluate(() => document.querySelector('.nav[data-view="chat"]').click());
    const platformSafety = await page.evaluate(async () => {
      const old = {api, ext: loadExtensions}, pending = [], tick = () => new Promise(r => setTimeout(r, 0));
      const ask = {id:'fixture', title:'模拟平台', command:'', url:'https://example.invalid', source:'javascript:alert(1)', secrets:[{env:'TOKEN',label:'Token',saved:false,url:'javascript:alert(2)'}]};
      const fixture = {asks:[ask], owned:[], notices:[]}, empty = {asks:[],owned:[],notices:[]};
      api = (path, body) => path.startsWith('/api/platforms') ? new Promise((resolve, reject) => pending.push({path,body,resolve,reject})) : old.api(path, body);
      loadExtensions = () => {};
      const input = () => document.querySelector('#platform-asks input[data-platform-key]');
      const edit = value => { input().value = value; input().dispatchEvent(new Event('input',{bubbles:true})); };
      try {
        platformDrafts.clear(); platformPending = platformUncertain = platformChecking = platformChecked = false;
        renderPlatforms(fixture); edit('mock-token'); input().focus(); input().setSelectionRange(2,2); renderPlatforms(fixture);
        const preserved = input().value === 'mock-token' && document.activeElement === input() && input().selectionStart === 2 && uiPrefsReloadBlocked();
        const unsafeLinks = [...document.querySelectorAll('#platform-asks a')].every(a => !a.hasAttribute('href') && a.getAttribute('aria-disabled') === 'true');
        const stale = loadPlatforms(); await tick();
        document.querySelector('#platform-asks .platform-action.primary').click(); await tick(); edit('changed-token');
        const locked = platformPending && [...document.querySelectorAll('.platform-action')].every(b => b.disabled);
        pending.shift().resolve(empty); await stale; const staleIgnored = !!input();
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = platformUncertain && input().value === 'changed-token' && [...document.querySelectorAll('.platform-recovery')].every(n => !n.hidden);
        await loadPlatforms(); const noRetry = pending.length === 0;
        document.querySelector('.platform-check').click(); await tick(); pending.shift().resolve(empty); await tick();
        const checked = platformChecked && input().value === 'changed-token' && document.querySelector('#platform-asks').textContent.includes('草稿仍保留');
        document.querySelector('.platform-reviewed').click(); const reviewed = !platformUncertain;
        document.querySelector('#platform-asks button').click(); const discarded = platformDrafts.size === 0;
        renderPlatforms(fixture); edit('mock-token'); document.querySelector('#platform-asks .platform-action.primary').click(); await tick();
        pending.shift().resolve({...empty,ok:true,name:'fixture',message:'模拟接好'}); await tick();
        const done = !!document.querySelector('.platform-local-done'); renderPlatforms(empty);
        const doneRetained = !!document.querySelector('.platform-local-done') && !platformDrafts.size;
        document.querySelector('.platform-local-done button').click();
        return {preserved, unsafeLinks, locked, staleIgnored, uncertain, noRetry, checked, reviewed, discarded, done, doneRetained};
      } finally {
        api = old.api; loadExtensions = old.ext; platformDrafts.clear(); platformPending = platformUncertain = platformChecking = platformChecked = false;
        document.querySelectorAll('.platform-local-done').forEach(n => {clearInterval(n.poll); n.remove();}); await loadPlatforms();
      }
    });
    assert.deepEqual(platformSafety, {preserved:true, unsafeLinks:true, locked:true, staleIgnored:true, uncertain:true, noRetry:true, checked:true, reviewed:true, discarded:true, done:true, doneRetained:true}, '平台接入草稿、不明操作或链接保护失败');
    await page.evaluate(() => { document.querySelector('.nav[data-view="settings"]').click(); showSettingsTab('skills'); });
    await page.waitForFunction(() => document.querySelector('#platforms-card').closest('.set-pane').classList.contains('active'));
    const platformPaging = await page.evaluate(async () => {
      const fixture = Array.from({length:13}, (_,i) => ({name:`tool-${i}`,title:`平台${i}`,status:'connected',tools:1,auto:true}));
      const nav = document.querySelector('#platform-owned-pages');
      const ids = () => [...document.querySelectorAll('#platform-owned .memory')].map(row => row.dataset.platformName);
      try {
        platformOwnedPage = 0; renderPlatformOwned(fixture); platformControls();
        const first = ids().join() === 'tool-0,tool-1,tool-2,tool-3,tool-4';
        const grouped = document.querySelector('.set-pane[data-pane="skills"]').contains(document.querySelector('#platforms-card')) && document.querySelector('.set-pane[data-pane="ext"]').contains(document.querySelector('#catalog-card')) && document.querySelector('#platforms-card').textContent.includes('相关工具也会显示在上方');
        const next = nav.querySelector('[data-page=next]'); next.focus(); next.click();
        renderPlatformOwned(fixture); platformControls();
        const retained = ids().join() === 'tool-5,tool-6,tool-7,tool-8,tool-9' && document.activeElement === next;
        const action = document.querySelector('#platform-owned .platform-action'); action.focus(); renderPlatformOwned(fixture); platformControls();
        const actionFocus = document.activeElement === document.querySelector('#platform-owned .platform-action');
        next.focus(); next.click();
        const last = ids().join() === 'tool-10,tool-11,tool-12' && next.getAttribute('aria-disabled') === 'true';
        renderPlatformOwned(fixture.slice(0,2));
        const clamped = platformOwnedPage === 0 && ids().join() === 'tool-0,tool-1' && nav.hidden;
        platformPending = true; renderPlatformOwned(fixture); platformControls();
        const locked = [...document.querySelectorAll('#platform-owned .platform-action')].every(button => button.disabled);
        return {first,grouped,retained,actionFocus,last,clamped,locked};
      } finally { platformPending = false; platformOwnedPage = 0; await loadPlatforms(); }
    });
    assert.deepEqual(platformPaging, {first:true,grouped:true,retained:true,actionFocus:true,last:true,clamped:true,locked:true}, '已接入平台分类、分页、刷新或操作保护异常');
    const platformReadStates = await page.evaluate(async () => {
      const old = {api, known:platformReadKnown}, pending = [], tick = () => new Promise(resolve => setTimeout(resolve,0));
      const status = document.querySelector('#platform-read-status'), retry = document.querySelector('#platform-read-retry');
      const fixture = {asks:[],notices:[],owned:[{name:'example',title:'已读取平台',status:'connected',tools:1}]};
      api = (path,...args) => path === '/api/platforms' ? new Promise((resolve,reject) => pending.push({resolve,reject})) : old.api(path,...args);
      try {
        platformReadKnown = false; const first = loadPlatforms(); await tick();
        const loading = !status.hidden && status.textContent.includes('正在读取');
        pending.shift().reject(Error('模拟断线')); await first;
        const failed = !status.hidden && !retry.hidden && status.textContent.includes('读取失败') && !status.textContent.includes('上次');
        retry.focus(); retry.click(); await tick(); pending.shift().resolve(fixture); await tick();
        const loaded = status.hidden && retry.hidden && document.activeElement.id === 'platforms-heading' && document.querySelector('#platform-owned').textContent.includes('已读取平台');
        const staleRequest = loadPlatforms(); await tick(); pending.shift().resolve({owned:[]}); await staleRequest;
        const stale = status.textContent.includes('上次读取') && !retry.hidden && document.querySelector('#platform-owned').textContent.includes('已读取平台');
        const prior = loadPlatforms(), current = loadPlatforms(); await tick();
        pending.shift().reject(Error('过期失败')); await prior; pending.shift().resolve({asks:[],notices:[],owned:[]}); await current;
        const empty = status.hidden && retry.hidden && document.querySelector('#platform-owned').textContent.includes('还没有');
        return {loading,failed,loaded,stale,empty};
      } finally { api = old.api; platformReadKnown = old.known; await loadPlatforms(); }
    });
    assert.deepEqual(platformReadStates, {loading:true,failed:true,loaded:true,stale:true,empty:true}, '平台列表读取、错误或空状态异常');
    await page.evaluate(() => document.querySelector('.nav[data-view="chat"]').click());
    await page.keyboard.down('Control');
    await page.keyboard.press('KeyK');
    await page.keyboard.up('Control');
    await page.waitForSelector('#pal[open] #pal-input', { visible: true });
    assert.equal(await page.evaluate(() => document.activeElement.id), 'pal-input');
    assert.equal(await page.$eval('#pal-input', el => el.getAttribute('aria-label')), '搜索对话、记忆和设置');
    await page.type('#pal-input', '不存在的结果xyz123');
    await page.waitForSelector('#pal-list .pal-empty', { visible: true });
    await page.keyboard.press('ArrowDown');
    assert.equal(await page.$eval('#pal-input', el => el.hasAttribute('aria-activedescendant')), false, '无结果时仍指向不存在的选项');
    await page.evaluate(() => { pal.items.push(['测试极长结果名称example-long-result-name-that-should-not-be-truncated', '模拟分类', () => {}]); document.querySelector('#pal-input').value = '测试极长'; pal.i = 0; palFilter('测试极长'); });
    const palFit = await page.$eval('#pal-list .pal-it .pal-t span', el => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1);
    if (width <= 600) assert.ok(palFit, '窄屏搜索结果被截断');
    await page.click('#pal-close');
    assert.equal(await page.$eval('#pal', el => el.open), false, '无法使用关闭按钮退出搜索');
    await page.keyboard.down('Control'); await page.keyboard.press('KeyK'); await page.keyboard.up('Control');
    await page.waitForSelector('#pal[open] #pal-input', { visible: true });
    await page.type('#pal-input', '网络');
    await page.waitForSelector('#pal-list .pal-it', { visible: true });
    await page.keyboard.press('Enter');
    assert.equal(await page.$eval('#pal', el => el.open), false, '回车没有关闭搜索');
    assert.equal(await page.evaluate(() => document.body.dataset.view), 'settings', '搜索未打开设置');
    // 延迟的旧请求不得覆盖新一次搜索；异步插入结果也不能改变键盘选中的条目。
    const palRace = await page.evaluate(async () => {
      const originalApi = api, pending = { chats: [], memories: [] };
      api = (path, ...args) => {
        const key = path === '/api/chats' ? 'chats' : path === '/api/memories' ? 'memories' : null;
        return key ? new Promise(resolve => pending[key].push(resolve)) : originalApi(path, ...args);
      };
      const tick = () => new Promise(resolve => setTimeout(resolve, 0));
      try {
        openPal(); document.querySelector('#pal-close').click(); openPal();
        pending.memories[1]({ memories: [{ id: 'race-mem', content: '共同记忆', kind: 'preference', status: 'active', source: 'user' }] });
        await tick();
        const input = document.querySelector('#pal-input'); input.value = '共同'; input.dispatchEvent(new Event('input', { bubbles: true }));
        const before = document.querySelector('#pal-list .on')?.textContent;
        pending.chats[1]({ chats: [{ id: 'new', title: '共同对话', updated: 1765000000 }] });
        await tick();
        const after = document.querySelector('#pal-list .on')?.textContent;
        pending.chats[0]({ chats: [{ id: 'old', title: '共同过期对话', updated: 1765000000 }] });
        pending.memories[0]({ memories: [{ id: 'old', content: '共同过期记忆', kind: 'preference', status: 'active' }] });
        await tick();
        return { before, after, text: document.querySelector('#pal-list').textContent };
      } finally { api = originalApi; document.querySelector('#pal').close(); }
    });
    assert.match(palRace.before || '', /共同记忆/);
    assert.equal(palRace.after, palRace.before, '异步结果改变了键盘选中的条目');
    assert.match(palRace.text, /共同对话/);
    assert.doesNotMatch(palRace.text, /过期/, '旧搜索请求覆盖了当前结果');
    const palLoading = await page.evaluate(async () => {
      const originalApi = api, pending = {};
      api = (path, ...args) => {
        const key = path === '/api/chats' ? 'chats' : path === '/api/memories' ? 'memories' : null;
        return key ? new Promise((resolve, reject) => { pending[key] = { resolve, reject }; }) : originalApi(path, ...args);
      };
      const tick = () => new Promise(resolve => setTimeout(resolve, 0));
      try {
        openPal();
        const input = document.querySelector('#pal-input'); input.value = '不存在xyz'; input.dispatchEvent(new Event('input', { bubbles: true }));
        const loading = document.querySelector('#pal-status').textContent;
        const busy = document.querySelector('#pal-list').getAttribute('aria-busy');
        pending.chats.resolve({ chats: [] }); await tick();
        const partial = document.querySelector('#pal-status').textContent;
        pending.memories.reject(new Error('模拟失败')); await tick();
        const failed = document.querySelector('#pal-status').textContent;
        const finishedBusy = document.querySelector('#pal-list').getAttribute('aria-busy');
        return { loading, busy, partial, failed, finishedBusy };
      } finally { api = originalApi; document.querySelector('#pal').close(); }
    });
    assert.match(palLoading.loading, /正在查找/);
    assert.equal(palLoading.busy, 'true');
    assert.match(palLoading.partial, /正在查找/);
    assert.match(palLoading.failed, /暂时无法查找/);
    assert.equal(palLoading.finishedBusy, 'false');
    const chatNavigation = await page.evaluate(async () => {
      const originalApi = api, originalStop = stopFirst, previousMode = mode;
      let allowed = false, opens = 0;
      api = (path, ...args) => {
        if (path === '/api/chats') return Promise.resolve({ current: 'fixture-other', chats: [{ id: 'fixture-old', title: '模拟历史对话', updated: 1765000000 }] });
        if (path === '/api/memories') return Promise.resolve({ memories: [], keeper: {} });
        if (path === '/api/chats/fixture-old/open') { opens++; return Promise.resolve({}); }
        if (path === '/api/history') return Promise.resolve({ chat_id: 'fixture-old', messages: [{ role: 'user', content: '模拟对话内容' }], share_last: 0 });
        return originalApi(path, ...args);
      };
      stopFirst = async () => allowed;
      const tick = () => new Promise(resolve => setTimeout(resolve, 0));
      try {
        showView('settings'); setMode('her'); currentChat = 'fixture-other';
        openPal(); await tick();
        let input = document.querySelector('#pal-input'); input.value = '模拟历史对话'; input.dispatchEvent(new Event('input', { bubbles: true }));
        document.querySelector('#pal-list .pal-it').click(); await tick();
        const blocked = { view: document.body.dataset.view, mode, opens };
        allowed = true; openPal(); await tick();
        input = document.querySelector('#pal-input'); input.value = '模拟历史对话'; input.dispatchEvent(new Event('input', { bubbles: true }));
        document.querySelector('#pal-list .pal-it').click(); await tick(); await tick();
        return { blocked, view: document.body.dataset.view, mode, opens, text: document.querySelector('#messages').textContent };
      } finally { api = originalApi; stopFirst = originalStop; setMode(previousMode); if (document.querySelector('#pal').open) document.querySelector('#pal').close(); clearMessages(); await loadHistory(); }
    });
    assert.deepEqual(chatNavigation.blocked, { view: 'settings', mode: 'her', opens: 0 }, '不能停止时不应切换对话模式');
    assert.equal(chatNavigation.view, 'chat', '未跳转到对话页面');
    assert.equal(chatNavigation.mode, 'chat', '未切换到对话模式');
    assert.equal(chatNavigation.opens, 1, '应只打开模拟对话一次');
    assert.match(chatNavigation.text, /模拟对话内容/);
    const longMemoryResult = await page.evaluate(async () => {
      const originalApi = api;
      const content = '一段用于测试的记忆内容。'.repeat(10) + '独特尾部关键词XYZ';
      const memory = { id: 'long-memory-fixture', content, kind: 'preference', status: 'active', source: 'user', via: 'manual', tags: [] };
      const duplicates = Array.from({ length: 35 }, (_, i) => ({ ...memory, id: i === 0 ? memory.id : `duplicate-${i}`, created_at: i + 1 }));
      api = (path, ...args) => path === '/api/memories' ? Promise.resolve({ memories: duplicates, keeper: {} }) :
        path === '/api/chats' ? Promise.resolve({ chats: [] }) : originalApi(path, ...args);
      const tick = () => new Promise(resolve => setTimeout(resolve, 0));
      try {
        document.querySelector('#mem-listview').open = false;
        skyOpen(true);
        openPal(); await tick();
        const input = document.querySelector('#pal-input'); input.value = '独特尾部关键词XYZ'; input.dispatchEvent(new Event('input', { bubbles: true }));
        const preview = document.querySelector('#pal-list .pal-it')?.textContent || '';
        document.querySelector('#pal-list .pal-it')?.click(); await tick();
        const result = document.querySelector('#memory-list .memory[data-id="long-memory-fixture"]');
        const outcome = { preview, query: document.querySelector('#mem-search').value, content,
          found: !!result, visible: !!result && result.getClientRects().length > 0 && getComputedStyle(result).visibility === 'visible',
          listOpen: document.querySelector('#mem-listview').open, skyOpen: document.querySelector('#mem-sky').dataset.open,
          count: document.querySelectorAll('#memory-list .memory').length,
          focused: document.activeElement.matches('#mem-listview summary') };
        const search = document.querySelector('#mem-search'); search.value = '独特尾部关键词XYZ'; search.dispatchEvent(new Event('input', { bubbles: true }));
        await new Promise(resolve => setTimeout(resolve, 180));
        outcome.unpinnedCount = document.querySelectorAll('#memory-list .memory').length;
        document.querySelector('#memory-list [data-mem-page="older"]').click();
        outcome.moreCount = document.querySelectorAll('#memory-list .memory').length;
        outcome.moreOffset = memState.shown;
        return outcome;
      } finally { api = originalApi; if (document.querySelector('#pal').open) document.querySelector('#pal').close(); }
    });
    assert.match(longMemoryResult.preview, /独特尾部关键词XYZ/, '长记忆末尾关键词未显示在搜索结果');
    assert.equal(longMemoryResult.query, longMemoryResult.content, '跳转记忆时没有使用完整内容');
    assert.ok(longMemoryResult.found, '搜索结果无法跳转到对应记忆');
    assert.equal(longMemoryResult.count, 1, '相同内容的其他记忆遮住了选中的记录');
    assert.equal(longMemoryResult.unpinnedCount, 10, '编辑搜索后没有恢复普通分页搜索');
    assert.equal(longMemoryResult.moreCount, 10, '搜索结果翻页后条数不正确');
    assert.equal(longMemoryResult.moreOffset, 10, '无法查看更早的搜索结果');
    assert.ok(longMemoryResult.listOpen && longMemoryResult.visible, '跳转后记忆列表没有展开');
    assert.equal(longMemoryResult.skyOpen, '0', '星图遮住搜索结果');
    assert.ok(longMemoryResult.focused, '跳转后键盘焦点没有进入记忆列表');
    await page.evaluate(() => document.querySelector('.nav[data-view="tasks"]').click());
    await page.waitForSelector('#money-board .money-row', { visible: true });
    assert.ok(await page.$eval('#money-board .money-doing', el => getComputedStyle(el).display !== '-webkit-box' && (el.scrollHeight <= el.clientHeight + 1 || (getComputedStyle(el).overflowY === 'auto' && el.tabIndex === 0))), '项目进展说明无法完整查看');
    assert.ok(await page.$eval('#money-board .money-row', el => el.scrollWidth <= el.clientWidth + 1), '收入项目超出卡片');
    const taskColumns = await page.evaluate(() => {
      const main = document.querySelector('.tasks-main'), projects = document.querySelector('.tasks-projects');
      const board = document.querySelector('#money-board'), task = document.querySelector('#task-now .task');
      const rect = element => element.getBoundingClientRect();
      const fits = element => element.scrollWidth <= element.clientWidth + 1;
      const before = {main:rect(main), projects:rect(projects)};
      const title = task.querySelector('.task-goal-text'), originalTitle = title.textContent;
      title.textContent = '很长的任务标题需要完整显示，不应因为桌面分栏而省略。'.repeat(6);
      const longTitleFits = title.scrollHeight <= title.clientHeight + 1 && title.scrollWidth <= title.clientWidth + 1;
      title.textContent = originalTitle;
      const visibleControls = [...document.querySelectorAll('#task-now button, #money-board button')].filter(x => x.getClientRects().length);
      const controlsFit = visibleControls.every(button => {
        const r = rect(button), parent = rect(button.closest('.tasks-main, .tasks-projects'));
        return r.left >= parent.left - 1 && r.right <= parent.right + 1;
      });
      board.hidden = true;
      const singleWithoutProjects = getComputedStyle(document.querySelector('.tasks-columns')).display !== 'grid' && getComputedStyle(projects).display === 'none';
      board.hidden = false;
      return {hasTask:!!task, sideBySide: before.projects.left >= before.main.right, singleWithoutProjects, controlsFit, longTitleFits, fits:fits(main) && fits(projects)};
    });
    assert.ok(taskColumns.hasTask && taskColumns.fits && taskColumns.controlsFit && taskColumns.longTitleFits && taskColumns.singleWithoutProjects && !taskColumns.sideBySide, '任务与项目的纵排、自适应、标题或空态不正确：' + JSON.stringify(taskColumns));
    const moneyPaging = await page.evaluate(async () => {
      const oldApi = api;
      const make = (id,status) => ({id,title:`项目${id}`,status,status_text:status,waiting:[],doing:{t:1765000000,summary:'完整进度',next:''},day:1,incomes:[],income_total:0,his_minutes_month:0,work_days:0,stop_days:30});
      let rows = [...Array.from({length:8},(_,i)=>make(`l${i}`,'running')), ...Array.from({length:5},(_,i)=>make(`e${i}`,'done'))];
      api = async path => path === '/api/ventures/board' ? {month:'2026-12',usd_cny:7.2,running_id:'',totals:{income:20,expense:4,his_minutes:10},rows} : oldApi(path);
      const visible = selector => [...document.querySelectorAll(`${selector} > .money-row`)].filter(x => !x.hidden).map(x => x.dataset.id);
      try {
        moneyPages.live = moneyPages.ended = 0; await loadMoney();
        const next = document.querySelector('#money-live-pages [data-page=next]'); next.focus(); next.click();
        document.querySelector('.money-ended').open = true; document.querySelector('#money-ended-pages [data-page=next]').click();
        const paged = visible('#money-live-rows').join() === 'l3,l4,l5' && visible('#money-ended-rows').join() === 'e3,e4' && document.activeElement === next;
        await loadMoney();
        const retained = visible('#money-live-rows')[0] === 'l3' && visible('#money-ended-rows')[0] === 'e3' && document.querySelector('.money-ended').open && document.activeElement.dataset.moneyPage === 'live';
        const accurate = document.querySelector('#money-note').textContent.includes('非到账或账单') && document.querySelector('#money-note').textContent.includes('7.2') && document.querySelector('#money-sums').textContent.includes('估算');
        rows = [make('last','running')]; await loadMoney();
        const clamped = moneyPages.live === 0 && moneyPages.ended === 0 && document.querySelector('#money-live-pages').hidden && visible('#money-live-rows').join() === 'last';
        return {paged,retained,accurate,clamped};
      } finally { api = oldApi; moneyPages.live = moneyPages.ended = 0; await loadMoney(); }
    });
    assert.deepEqual(moneyPaging, {paged:true,retained:true,accurate:true,clamped:true}, '项目列表分页、刷新或估算说明异常');
    const moneyLongProgress = await page.evaluate(async () => {
      const oldApi = api, longText = '进展内容很长。'.repeat(100) + '末尾完整内容';
      const row = {id:'long',title:'项目',status:'running',status_text:'进行中',waiting:[],incomes:[],day:1,his_minutes_month:0,doing:{summary:longText,t:1765000000}};
      api = async path => path === '/api/ventures/board' ? {month:'2026-12',totals:{income:0,expense:0,his_minutes:0},rows:[row]} : oldApi(path);
      try {
        await loadMoney();
        const content = document.querySelector('.money-doing-scroll');
        content.focus(); content.scrollTop = content.scrollHeight;
        const before = content.scrollTop;
        const bounded = content.clientHeight < content.scrollHeight && content.textContent === longText && content.tabIndex === 0 && !!document.querySelector('.money-progress-hint');
        await loadMoney();
        const restored = document.querySelector('.money-doing-scroll');
        return {bounded, restored:before > 0 && Math.abs(restored.scrollTop - before) < 2 && document.activeElement === restored};
      } finally { api = oldApi; await loadMoney(); }
    });
    assert.deepEqual(moneyLongProgress, {bounded:true,restored:true}, '长项目进展未限高或刷新后滚动和焦点丢失');
    const moneyLoading = await page.evaluate(async () => {
      const oldApi = api, oldLoaded = moneyLoaded, pending = [];
      const fixture = id => ({month:'2026-12',totals:{income:0,expense:0,his_minutes:0},rows:[{id,title:id,status:'running',status_text:'进行中',waiting:[],incomes:[],day:1,his_minutes_month:0}]});
      const status = document.querySelector('#money-load-status');
      api = path => path === '/api/ventures/board' ? new Promise((resolve,reject) => pending.push({resolve,reject})) : oldApi(path);
      try {
        const first = loadMoney(), second = loadMoney(); pending[1].resolve(fixture('新项目')); await second;
        pending[0].resolve(fixture('旧项目')); await first;
        const ordered = document.querySelector('#money-rows').textContent.includes('新项目') && !document.querySelector('#money-rows').textContent.includes('旧项目');
        const fail = loadMoney(); pending[2].reject(new Error('模拟读取失败')); await fail;
        const retained = !status.hidden && status.textContent.includes('上次读取') && document.querySelector('#money-rows').textContent.includes('新项目');
        const bad = loadMoney(); pending[3].resolve({rows:[],totals:{}}); await bad;
        const invalid = !status.hidden && document.querySelector('#money-rows').textContent.includes('新项目');
        const empty = loadMoney(); pending[4].resolve({month:'2026-12',totals:{income:0,expense:0,his_minutes:0},rows:[]}); await empty;
        const cleared = status.hidden && document.querySelector('#money-board').hidden;
        const emptyFail = loadMoney(); pending[5].reject(new Error('模拟读取失败')); await emptyFail;
        const emptyNotice = !status.hidden && status.textContent.includes('上次读取时没有项目');
        return {ordered,retained,invalid,cleared,emptyNotice};
      } finally { api = oldApi; moneyLoaded = oldLoaded; await loadMoney(); }
    });
    assert.deepEqual(moneyLoading, {ordered:true,retained:true,invalid:true,cleared:true,emptyNotice:true}, '项目收入读取失败或并发刷新状态异常');
    const needsLayout = await page.evaluate(async () => {
      const old = {api, open:needsOpen, hidden:document.querySelector('#needs-card').hidden, listHidden:document.querySelector('#needs-list').hidden,
        markup:document.querySelector('#needs-list').innerHTML, seen:[...needsSeen], stored:localStorage.getItem('needsSeen')};
      const items = [{venture:'layout',id:'one',title:'超长项目'+'x'.repeat(180),what:'需要处理'+'y'.repeat(180),why:'说明'+'z'.repeat(180),url:'https://user:pass@example.invalid/path?secret=fixture'}];
      const asks = [{name:'test-setting',label:'模拟设置',cloud_at:1,local_at:2,token:'mock'}];
      api = async (path,...args) => path === '/api/ventures/needs' ? {items} : path === '/api/pi/settings/asks' ? {items:asks} : old.api(path,...args);
      try {
        needsOpen = true; document.querySelector('#needs-card').hidden = false; await loadNeeds();
        const list = document.querySelector('#needs-list'), item = list.querySelector('.need[data-v]'), dest = item.querySelector('.need-destination');
        const grouped = [...list.querySelectorAll('.needs-section')].map(x => x.textContent).join(',') === '设置同步冲突 · 1,项目交接 · 1';
        const destination = dest.textContent.includes('example.invalid') && !dest.textContent.includes('user') && !dest.textContent.includes('pass') && !dest.textContent.includes('fixture');
        const accessible = item.querySelector('input').getAttribute('aria-label').includes('超长项目');
        const fits = item.scrollWidth <= item.clientWidth + 1 && item.getBoundingClientRect().width <= list.getBoundingClientRect().width;
        return {grouped,destination,accessible,fits};
      } finally {
        api = old.api; needsOpen = old.open; document.querySelector('#needs-card').hidden = old.hidden; document.querySelector('#needs-list').hidden = old.listHidden;
        document.querySelector('#needs-list').innerHTML = old.markup; needsSeen.clear(); old.seen.forEach(x => needsSeen.add(x));
        if (old.stored === null) localStorage.removeItem('needsSeen'); else localStorage.setItem('needsSeen',old.stored);
      }
    });
    assert.deepEqual(needsLayout, {grouped:true,destination:true,accessible:true,fits:true}, '交接分类、网址提示或长内容布局异常');
    const needsReadSafety = await page.evaluate(async () => {
      const list = document.querySelector('#needs-list');
      const old = {api, post:postJson, open:needsOpen, hidden:document.querySelector('#needs-card').hidden, listHidden:list.hidden, markup:list.innerHTML, seen:[...needsSeen], stored:localStorage.getItem('needsSeen')};
      const items = [{venture:'fixture',id:'one',title:'项目',what:'请回复'}];
      let failure = '', posts = 0, delayed;
      api = (path,...args) => path === '/api/ventures/needs' ? (failure === 'project' ? Promise.reject(new Error('offline')) : failure === 'delayed' ? new Promise((_,reject) => { delayed = reject; }) : Promise.resolve({items})) : path === '/api/pi/settings/asks' ? (failure === 'sync' ? Promise.reject(new Error('offline')) : Promise.resolve({items:[]})) : old.api(path,...args);
      postJson = async () => { posts++; return {}; };
      try {
        needsOpen = true; await loadNeeds();
        const input = list.querySelector('input'); input.value = '保留草稿'; input.dispatchEvent(new Event('input',{bubbles:true}));
        failure = 'project'; await loadNeeds();
        const projectFailed = needsReadStale && !document.querySelector('#needs-retry').hidden && input.value === '保留草稿';
        list.querySelector('.need-done').click(); await new Promise(r => setTimeout(r,0));
        const blocked = posts === 0;
        failure = 'sync'; await loadNeeds();
        const syncFailed = needsReadStale && document.querySelector('#needs-refresh-note').textContent.includes('失败');
        failure = ''; await loadNeeds();
        const recovered = !needsReadStale && document.querySelector('#needs-retry').hidden && input.value === '保留草稿';
        failure = 'delayed'; const stale = loadNeeds(); await new Promise(r => setTimeout(r,0));
        failure = ''; await loadNeeds(); delayed(new Error('old failure')); await stale;
        const ordered = !needsReadStale;
        return {projectFailed,blocked,syncFailed,recovered,ordered};
      } finally {
        api = old.api; postJson = old.post; needsDrafts.clear(); needsReadStale = false; needsOpen = old.open;
        document.querySelector('#needs-card').hidden = old.hidden; list.hidden = old.listHidden; list.innerHTML = old.markup;
        needsSeen.clear(); old.seen.forEach(x => needsSeen.add(x)); needsRefreshNotice();
        if (old.stored === null) localStorage.removeItem('needsSeen'); else localStorage.setItem('needsSeen',old.stored);
      }
    });
    assert.deepEqual(needsReadSafety, {projectFailed:true,blocked:true,syncFailed:true,recovered:true,ordered:true}, '交接读取失败、草稿或旧请求保护异常');
    const needsPaging = await page.evaluate(async () => {
      const list = document.querySelector('#needs-list');
      const old = {api, page:needsPage, open:needsOpen, hidden:document.querySelector('#needs-card').hidden,
        listHidden:list.hidden, markup:list.innerHTML, seen:[...needsSeen], stored:localStorage.getItem('needsSeen')};
      let items = Array.from({length:9}, (_,i) => ({venture:'paging',id:String(i),title:`项目 ${i}`,what:'请确认',why:'',url:''}));
      const asks = Array.from({length:3}, (_,i) => ({name:`setting-${i}`,label:`设置 ${i}`,cloud_at:1,local_at:2,token:'mock'}));
      api = async (path,...args) => path === '/api/ventures/needs' ? {items} : path === '/api/pi/settings/asks' ? {items:asks} : old.api(path,...args);
      try {
        needsPage = 0; needsOpen = true; await loadNeeds();
        const nav = list.querySelector('.needs-pages'), visible = () => [...list.querySelectorAll(':scope > .need')].filter(x => !x.hidden);
        const first = visible().length === 4 && visible().filter(x => x.dataset.ask).length === 3 && nav.querySelector('[role=status]').textContent === '1–4 / 12';
        const input = visible().find(x => x.dataset.v).querySelector('input'); input.value = '草稿'; input.dispatchEvent(new Event('input',{bubbles:true}));
        nav.querySelector('[data-page=next]').click();
        const next = visible().length === 4 && list.querySelector('[data-group=sync]').hidden && !list.querySelector('[data-group=project]').hidden;
        nav.querySelector('[data-page=previous]').click();
        const retained = !input.closest('.need').hidden && input.value === '草稿';
        input.value = ''; input.dispatchEvent(new Event('input',{bubbles:true}));
        nav.querySelector('[data-page=next]').click(); nav.querySelector('[data-page=next]').click();
        items = items.slice(0,2); await loadNeeds();
        const clamped = needsPage === 1 && visible().length === 1 && list.querySelector('.needs-pages [role=status]').textContent === '5–5 / 5';
        return {first,next,retained,clamped};
      } finally {
        api = old.api; needsPage = old.page; needsOpen = old.open; needsDrafts.clear(); document.querySelector('#needs-card').hidden = old.hidden; list.hidden = old.listHidden; list.innerHTML = old.markup;
        needsSeen.clear(); old.seen.forEach(x => needsSeen.add(x)); needsRefreshNotice();
        if (old.stored === null) localStorage.removeItem('needsSeen'); else localStorage.setItem('needsSeen',old.stored);
      }
    });
    assert.deepEqual(needsPaging, {first:true,next:true,retained:true,clamped:true}, '待办翻页、分组或草稿保留异常');
    needsEnabled = true;
    await page.evaluate(() => loadNeeds());
    if (await page.$eval('#needs-head', el => el.getAttribute('aria-expanded')) === 'false') await page.click('#needs-head');
    await page.waitForSelector('#needs-list .need input', { visible: true });
    assert.equal(await page.$eval('#needs-head', el => el.getAttribute('aria-expanded')), 'true');
    await page.type('#needs-list .need input', '这是尚未发送的回复');
    await page.evaluate(() => document.querySelector('#needs-head').focus());
    await page.evaluate(() => loadNeeds());
    assert.equal(await page.$eval('#needs-list .need input', el => el.value), '这是尚未发送的回复', '刷新覆盖了未发送的回复');
    await page.click('#needs-head');
    assert.equal(await page.$eval('#needs-head', el => el.getAttribute('aria-expanded')), 'false');
    await page.click('#needs-head');
    assert.equal(await page.$eval('#needs-list .need input', el => el.value), '这是尚未发送的回复', '收起后回复丢失');
    const needSafety = await page.evaluate(async () => {
      const old = { api, post: postJson }, pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      let items = [], deferredGet = null, delayGet = false;
      api = (path, ...args) => path === '/api/ventures/needs' ? (delayGet ? new Promise(resolve => { deferredGet = resolve; }) : Promise.resolve({ items })) : path === '/api/pi/settings/asks' ? Promise.resolve({ items: [] }) : old.api(path, ...args);
      postJson = (path, body) => new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); });
      try {
        const box = document.querySelector('#needs-list .need[data-v]'), input = box.querySelector('input'), send = box.querySelector('.need-done');
        await loadNeeds();
        const draftKept = !document.querySelector('#needs-card').hidden && input.value === '这是尚未发送的回复' && needsHasDraft() && uiPrefsReloadBlocked();
        delayGet = true; const staleRead = loadNeeds(); await tick(); delayGet = false;
        send.click(); await tick(); send.click(); await loadNeeds();
        const pendingHeld = calls.length === 1 && input.disabled && !document.querySelector('#needs-card').hidden && calls[0].body.text === '这是尚未发送的回复';
        pending.shift().resolve({ message: '模拟已提交' }); await tick(); await tick();
        deferredGet({ items: [{ venture: 'fixture', id: 'need', title: '示例项目', what: '请确认文件版本', url: '' }] }); await staleRead;
        const saved = !needsHasDraft() && !needsPending.size && !box.isConnected;
        const staleIgnored = document.querySelector('#needs-card').hidden;
        items = [{ venture: 'fixture', id: 'need', title: '示例项目', what: '请确认文件版本', why: '等待确认', url: '' }]; await loadNeeds();
        const second = document.querySelector('#needs-list .need[data-v]'), field = second.querySelector('input'); field.value = '另一个回复'; field.dispatchEvent(new Event('input', { bubbles: true }));
        second.querySelector('.need-done').click(); await tick(); pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = needsUncertain.size === 1 && field.value === '另一个回复' && !field.disabled && second.querySelector('.need-done').disabled && !second.querySelector('.need-reviewed').hidden;
        second.querySelector('.need-done').click(); const noRetry = calls.length === 2;
        second.querySelector('.need-reviewed').click(); const cannotSkip = needsUncertain.size === 1;
        second.querySelector('.need-check').click(); await tick();
        const read = !second.querySelector('.need-reviewed').disabled && second.querySelector('.need-status').textContent.includes('旧请求仍可能迟到');
        second.querySelector('.need-reviewed').click(); const reviewed = !needsUncertain.size && !second.querySelector('.need-done').disabled && field.value === '另一个回复';
        second.querySelector('.need-done').click(); await tick(); pending.shift().reject(new Error('模拟断线')); await tick();
        items = []; second.querySelector('.need-check').click(); await tick();
        const missing = second.querySelector('.need-status').textContent.includes('已不在待办') && second.querySelector('.need-done').disabled && field.value === '另一个回复';
        second.querySelector('.need-reviewed').click(); await tick();
        const closed = !second.isConnected && !needsUncertain.size && !needsHasDraft();
        return { draftKept, pendingHeld, saved, staleIgnored, uncertain, noRetry, cannotSkip, read, reviewed, missing, closed };
      } finally {
        api = old.api; postJson = old.post; needsDrafts.clear(); needsPending.clear(); needsUncertain.clear(); needsRefreshNotice();
      }
    });
    assert.deepEqual(needSafety, { draftKept: true, pendingHeld: true, saved: true, staleIgnored: true, uncertain: true, noRetry: true, cannotSkip: true, read: true, reviewed: true, missing: true, closed: true }, '交接回复草稿或发送保护失败');
    needsEnabled = false;
    await page.evaluate(() => loadNeeds());
    const syncAskSafety = await page.evaluate(async () => {
      const old = { api, post: postJson }, pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      let asks = [{ name: 'mock', label: '模拟设置', cloud_at: 1, local_at: 2, device: '设备 A', token: 'mock-token' }], failRead = false;
      api = (path, ...args) => path === '/api/pi/settings/asks' ? (failRead ? Promise.reject(new Error('模拟读取失败')) : Promise.resolve({ items: asks })) : path === '/api/ventures/needs' ? Promise.resolve({ items: [] }) : old.api(path, ...args);
      postJson = (path, body) => new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); });
      const list = document.querySelector('#needs-list');
      try {
        needsDrafts.clear(); needsPending.clear(); needsUncertain.clear(); needsOpen = true; document.querySelector('#needs-card').hidden = false; list.hidden = false; list.innerHTML = syncAskHtml(asks[0]);
        let box = list.querySelector('[data-ask]'); box.querySelector('[data-keep="local"]').click(); await tick();
        box.querySelector('[data-keep="cloud"]').click(); await loadNeeds();
        const locked = calls.length === 1 && calls[0].body.keep === 'local' && [...box.querySelectorAll('.ask-keep')].every(b => b.disabled) && uiPrefsReloadBlocked();
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = needsUncertain.size === 1 && box.querySelector('.ask-status').textContent.includes('未确认') && !box.querySelector('.ask-review').hidden;
        failRead = true; box.querySelector('.ask-review').click(); await tick(); const failed = needsUncertain.size === 1 && box.querySelector('.ask-status').textContent.includes('读取失败');
        failRead = false; asks = [{ ...asks[0], cloud_at: 3 }]; box.querySelector('.ask-review').click(); await tick(); box = list.querySelector('[data-ask]');
        const reloaded = !needsUncertain.size && box.dataset.cloudAt === '3' && document.activeElement === box.querySelector('.ask-keep');
        asks = [{ ...asks[0], local_at: 4 }]; box.querySelector('[data-keep="cloud"]').click(); await tick();
        const changed = calls.length === 1 && needsUncertain.size === 1 && box.querySelector('.ask-status').textContent.includes('已变化');
        box.querySelector('.ask-review').click(); await tick(); box = list.querySelector('[data-ask]');
        box.querySelector('[data-keep="cloud"]').click(); await tick(); const sent = calls.length === 2 && calls[1].body.keep === 'cloud';
        asks = []; pending.shift().resolve({}); await tick(); await tick();
        const success = !needsUncertain.size && !box.isConnected;
        asks = [{ name: 'missing', label: '模拟设置', cloud_at: 5, local_at: 0, local_exists: false, device: '设备 A', token: 'missing-token' }];
        document.querySelector('#needs-card').hidden = false; list.hidden = false; list.innerHTML = syncAskHtml(asks[0]); box = list.querySelector('[data-ask]');
        const missing = box.querySelector('[data-keep="local"]').disabled && box.textContent.includes('文件已不存在') && !box.querySelector('[data-keep="cloud"]').disabled;
        box.querySelector('[data-keep="local"]').click(); const missingNotSent = calls.length === 2;
        box.querySelector('[data-keep="cloud"]').click(); await tick(); pending.shift().reject(new Error('模拟断线')); await tick();
        box.querySelector('.ask-review').click(); await tick(); box = list.querySelector('[data-ask]');
        const missingReviewed = box.querySelector('[data-keep="local"]').disabled && document.activeElement === box.querySelector('[data-keep="cloud"]');
        return { locked, uncertain, failed, reloaded, changed, sent, success, missing, missingNotSent, missingReviewed };
      } finally {
        api = old.api; postJson = old.post; needsDrafts.clear(); needsPending.clear(); needsUncertain.clear(); needsRefreshNotice(); list.innerHTML = ''; document.querySelector('#needs-card').hidden = true;
      }
    });
    assert.deepEqual(syncAskSafety, { locked: true, uncertain: true, failed: true, reloaded: true, changed: true, sent: true, success: true, missing: true, missingNotSent: true, missingReviewed: true }, '设置同步冲突的核对或结果保护失败');
    await page.waitForSelector('#task-now .task-events summary', { visible: true });
    const taskActionStyle = await page.evaluate(() => {
      const button = document.querySelector('#task-now .task-acts .ghost.small');
      const style = getComputedStyle(button);
      return {
        border: style.borderTopWidth,
        radius: style.borderRadius,
        backgroundVisible: style.backgroundColor !== 'rgba(0, 0, 0, 0)',
        paddingTop: style.paddingTop,
        paddingInline: style.paddingLeft,
        compact: button.getBoundingClientRect().height >= 28 && button.getBoundingClientRect().height <= 40,
      };
    });
    assert.deepEqual(taskActionStyle, {
      border: '0px', radius: '16px', backgroundVisible: true,
      paddingTop: '6px', paddingInline: '12px', compact: true,
    }, '任务页操作按钮未保持 v8 紧凑视觉');
    const taskStopSafety = await page.evaluate(async () => {
      const old = { api, load: loadTasks }, pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, body, ...args) => path.startsWith('/api/tasks/') && path.endsWith('/stop') ? new Promise((resolve, reject) => { calls.push(path); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
      loadTasks = () => {}; const button = document.createElement('button'); button.className = 'task-stop'; document.body.append(button);
      try {
        taskStopPending = false; taskStopUncertain = false; taskStopControls();
        const run = stopTask('模拟 task'); await tick(); await stopTask('other');
        const locked = calls.length === 1 && calls[0] === '/api/tasks/%E6%A8%A1%E6%8B%9F%20task/stop' && button.disabled && uiPrefsReloadBlocked();
        const conflict = new Error('状态变化'); conflict.status = 409; pending.shift().reject(conflict); await run;
        const stale = !taskStopUncertain && !button.disabled && document.querySelector('#task-stop-status').textContent.includes('未发送停止请求');
        const interrupted = stopTask('task'); await tick(); pending.shift().reject(new Error('模拟断线')); await interrupted;
        const uncertain = taskStopUncertain && button.disabled && !document.querySelector('#task-stop-reviewed').hidden;
        await stopTask('other'); const noRetry = calls.length === 2;
        document.querySelector('#task-stop-reviewed').click(); const ok = stopTask('task'); await tick(); pending.shift().resolve({ ok: true }); await ok;
        const accepted = !taskStopUncertain && document.querySelector('#task-stop-status').textContent.includes('可能需要一些时间');
        return { locked, stale, uncertain, noRetry, accepted };
      } finally {
        api = old.api; loadTasks = old.load; button.remove(); taskStopPending = false; taskStopUncertain = false; taskStopControls(); document.querySelector('#task-stop-feedback').hidden = true;
      }
    });
    assert.deepEqual(taskStopSafety, { locked: true, stale: true, uncertain: true, noRetry: true, accepted: true }, '定向停止任务的保护失败');
    const emptyTaskAction = await page.evaluate(() => {
      const nav = document.querySelector('.nav[data-view="chat"]');
      const old = {data: taskData, total: taskDoneTotal, click: nav.click};
      let navigated = false;
      try {
        taskData = {running: [], unfinished: []}; taskDoneTotal = 0; nav.click = () => { navigated = true; };
        renderTaskGroups();
        const button = document.querySelector('#task-now .task-idle button');
        const label = button.textContent; button.click();
        return {label, navigated};
      } finally { taskData = old.data; taskDoneTotal = old.total; nav.click = old.click; renderTaskGroups(); }
    });
    assert.deepEqual(emptyTaskAction, {label:'去对话', navigated:true}, '空任务页缺少对话入口');
    const runningPaging = await page.evaluate(() => {
      const old = {data:taskData, offset:runningOffset};
      try {
        runningOffset = 0;
        taskData = {running:Array.from({length:8}, (_, i) => ({task_id:`r${i}`, goal:`进行中 ${i}`, status:'running', created:i + 1})), unfinished:[]};
        renderTaskGroups();
        const rows = () => [...document.querySelectorAll('#task-now .running .task')].map(row => row.dataset.taskId);
        const older = () => document.querySelector('#task-now [data-running-page="older"]');
        const initial = rows(), count = document.querySelector('#task-now .running .count').textContent;
        older().focus(); older().click(); const next = rows(); renderTaskGroups();
        const focused = document.activeElement.dataset.runningPage;
        older().click(); const earliest = rows(), boundary = older().getAttribute('aria-disabled');
        taskData.running = taskData.running.slice(0, 2); renderTaskGroups();
        const clamped = runningOffset === 0 && rows().length === 2 && !document.querySelector('#task-now [data-running-page]');
        return {initial,count,next,focused,earliest,boundary,clamped};
      } finally { taskData = old.data; runningOffset = old.offset; renderTaskGroups(); }
    });
    assert.deepEqual(runningPaging, {initial:['r5','r6','r7'],count:'8',next:['r2','r3','r4'],focused:'older',earliest:['r0','r1'],boundary:'true',clamped:true}, '进行中任务分页或焦点异常');
    const unfinishedPaging = await page.evaluate(() => {
      const old = {data: taskData, offset: unfinishedOffset};
      try {
        unfinishedOffset = 0;
        taskData = {running: [], unfinished: Array.from({length: 8}, (_, i) => ({task_id: `p${i}`, goal: `任务 ${i}`, status: 'partial', status_text: '未完成', created: i + 1}))};
        renderTaskGroups();
        const rows = () => [...document.querySelectorAll('#task-now .attention .task')].map(row => row.dataset.taskId);
        const older = () => document.querySelector('#task-now [data-task-page="older"]');
        const newer = () => document.querySelector('#task-now [data-task-page="newer"]');
        const initial = rows();
        older().focus(); older().click();
        const next = rows(); renderTaskGroups();
        const focused = document.activeElement.dataset.taskPage;
        older().click(); older().click();
        const earliest = rows(), boundary = older().getAttribute('aria-disabled');
        newer().click();
        const back = rows(), focusBack = document.activeElement.dataset.taskPage;
        const allCount = document.querySelector('#task-now .attention .count').textContent;
        return {initial, next, focused, earliest, boundary, back, focusBack, allCount};
      } finally { taskData = old.data; unfinishedOffset = old.offset; renderTaskGroups(); }
    });
    assert.deepEqual(unfinishedPaging, {initial:['p5','p6','p7'], next:['p2','p3','p4'], focused:'older', earliest:['p0','p1'], boundary:'true', back:['p2','p3','p4'], focusBack:'newer', allCount:'8'}, '未完成任务分页或焦点异常');
    const taskResumeSafety = await page.evaluate(async () => {
      const old = { stop: stopFirst, view: showView, user: addUser, assistant: addAssistant, stream: streamTurn };
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      let stopped = true; stopFirst = async () => stopped; showView = () => {}; addUser = () => {}; addAssistant = () => ({});
      streamTurn = (url, body, turn) => new Promise(resolve => { calls.push({ url, isResume: turn.isResume }); pending.push(resolve); });
      const button = document.createElement('button'); button.className = 'task-resume'; document.body.append(button);
      try {
        taskResumePending = false; taskResumeUncertain = false; taskResumeControls(); stopped = false;
        await resumeTask('a', '模拟'); const stopFailed = !button.disabled && calls.length === 0;
        stopped = true; const run = resumeTask('a', '模拟'); await tick(); await resumeTask('a', '模拟');
        const locked = calls.length === 1 && calls[0].isResume && button.disabled && uiPrefsReloadBlocked();
        pending.shift()({ gotDone: false, rejected: false }); await run;
        const uncertain = taskResumeUncertain && button.disabled && !document.querySelector('#task-resume-reviewed').hidden;
        await resumeTask('a', '模拟'); const noRetry = calls.length === 1;
        document.querySelector('#task-resume-reviewed').click(); const rejectedRun = resumeTask('a', '模拟'); await tick(); pending.shift()({ gotDone: false, rejected: true }); await rejectedRun;
        const rejected = !taskResumeUncertain && !button.disabled;
        const successRun = resumeTask('a', '模拟'); await tick(); pending.shift()({ gotDone: true, rejected: false }); await successRun;
        const success = !taskResumeUncertain && !button.disabled;
        return { stopFailed, locked, uncertain, noRetry, rejected, success };
      } finally {
        stopFirst = old.stop; showView = old.view; addUser = old.user; addAssistant = old.assistant; streamTurn = old.stream;
        button.remove(); taskResumePending = false; taskResumeUncertain = false; taskResumeControls(); document.querySelector('#task-resume-feedback').hidden = true;
      }
    });
    assert.deepEqual(taskResumeSafety, { stopFailed: true, locked: true, uncertain: true, noRetry: true, rejected: true, success: true }, '继续任务的并发或不明状态保护失败');
    const resumeCutSafety = await page.evaluate(async () => {
      const old = { fetch: window.fetch, thinking: setThinking, running: setRunning, answer: setAnswer, cut: keepCutDraft, unpin: unpinPlan,
        chats: loadChats, costs: refreshCostLine, badge: loadTaskBadge, platforms: loadPlatforms, notes: addedNotes, later: addedLater };
      let fetches = 0, message = ''; const note = document.createElement('div'), row = document.createElement('div');
      window.fetch = async () => { fetches++; return { ok: true, body: { getReader: () => ({ read: async () => ({ done: true }) }) } }; };
      setThinking = () => {}; setRunning = () => {}; setAnswer = (turn, text) => { message = text; }; keepCutDraft = () => {}; unpinPlan = () => {};
      loadChats = () => {}; refreshCostLine = () => {}; loadTaskBadge = () => {}; loadPlatforms = () => {};
      addedNotes = [{ text: '模拟补充', note, done: false }]; addedLater = ['模拟补充'];
      try {
        const result = await streamTurn('/api/tasks/fake/resume', {}, { isResume: true, row, tools: {}, goal: '模拟任务' });
        return !result.gotDone && !result.rejected && fetches === 1 && note.dataset.state === 'uncertain' && message.includes('可能仍在进行') && addedLater.length === 0;
      } finally {
        window.fetch = old.fetch; setThinking = old.thinking; setRunning = old.running; setAnswer = old.answer; keepCutDraft = old.cut; unpinPlan = old.unpin;
        loadChats = old.chats; refreshCostLine = old.costs; loadTaskBadge = old.badge; loadPlatforms = old.platforms; addedNotes = old.notes; addedLater = old.later;
      }
    });
    assert.ok(resumeCutSafety, '继续任务断线时补充消息被自动重发或提示不明确');
    const taskPagingSafety = await page.evaluate(async () => {
      const old = { api, data: taskData, done: taskDone, total: taskDoneTotal, offset: taskDoneOffset, page: taskHistoryPage, morePending: taskMorePending, open: document.querySelector('#task-history').open };
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, ...args) => path.startsWith('/api/tasks/overview?') ? new Promise((resolve, reject) => { calls.push(path); pending.push({ resolve, reject }); }) : old.api(path, ...args);
      const make = id => ({ task_id: id, goal: '任务 ' + id, status: 'completed', created: 1 });
      const data = (done, total) => ({ running: [], unfinished: [], done, done_total: total });
      try {
        taskMorePending = false; taskHistoryPage = 0; taskData = data([make('a')], 3); taskDone = [make('a')]; taskDoneOffset = 1; taskDoneTotal = 3;
        document.querySelector('#task-history').open = true; renderTaskGroups(); const more = document.querySelector('#tasks-more'); more.focus();
        const request = loadTasks(true); await tick(); await loadTasks(true);
        const blocked = calls.length === 1 && more.getAttribute('aria-disabled') === 'true' && calls[0].includes('offset=1');
        pending.shift().resolve(data([make('a'), make('b')], 3)); await request;
        const deduped = taskDone.length === 2 && taskDoneOffset === 3 && taskDone.filter(t => t.task_id === 'a').length === 1;
        const focus = document.querySelector('#task-history-pages').hidden && document.activeElement.closest('.task')?.dataset.taskId === 'b' && document.querySelector('#tasks-load-status').textContent.includes('1 项');
        taskData = data([make('a')], 3); taskDone = [make('a')]; taskDoneOffset = 1; taskDoneTotal = 3; renderTaskGroups();
        const oldPage = loadTasks(true); await tick(); const refresh = loadTasks(false); await tick();
        pending.shift().resolve(data([make('obsolete')], 3)); await oldPage;
        pending.shift().resolve(data([make('new')], 1)); await refresh;
        const stale = taskDone.length === 1 && taskDone[0].task_id === 'new' && !taskMorePending && more.getAttribute('aria-disabled') === 'true';
        taskDoneOffset = 0; taskDoneTotal = 1; renderTaskGroups(); const fail = loadTasks(true); await tick(); pending.shift().reject(new Error('模拟失败')); await fail;
        const retry = !taskMorePending && more.getAttribute('aria-disabled') === 'false' && document.querySelector('#tasks-load-status').textContent.includes('重试');
        taskHistoryPage = 0; taskDone = Array.from({length: 13}, (_, i) => ({...make(String(i)), created: i + 1})); taskDoneOffset = taskDoneTotal = 13;
        renderTaskGroups();
        const ids = () => [...document.querySelectorAll('#task-list .task')].map(x => x.dataset.taskId);
        const initial = ids().join(',') === '8,9,10,11,12';
        more.focus(); more.click();
        const middle = ids().join(',') === '3,4,5,6,7' && document.activeElement === more;
        more.click(); more.click();
        const earliest = ids().join(',') === '0,1,2' && more.getAttribute('aria-disabled') === 'true';
        document.querySelector('#tasks-newer').click();
        const back = ids().join(',') === '3,4,5,6,7' && taskHistoryPage === 1;
        return { blocked, deduped, focus, stale, retry, initial, middle, earliest, back };
      } finally {
        api = old.api; taskData = old.data; taskDone = old.done; taskDoneTotal = old.total; taskDoneOffset = old.offset; taskHistoryPage = old.page; taskMorePending = old.morePending;
        document.querySelector('#task-history').open = old.open; document.querySelector('#tasks-load-status').textContent = ''; renderTaskGroups();
      }
    });
    assert.deepEqual(taskPagingSafety, { blocked: true, deduped: true, focus: true, stale: true, retry: true, initial: true, middle: true, earliest: true, back: true }, '任务历史分页或焦点保护失败');
    const taskOverviewStates = await page.evaluate(async () => {
      const old = {api, toast, data:taskData, done:taskDone, total:taskDoneTotal, offset:taskDoneOffset, page:taskHistoryPage};
      const pending = [], tick = () => new Promise(resolve => setTimeout(resolve, 0));
      api = path => path.startsWith('/api/tasks/overview?') ? new Promise((resolve,reject) => pending.push({resolve,reject})) : old.api(path);
      toast = () => {};
      const note = document.querySelector('#task-overview-status');
      const item = {task_id:'state-task',goal:'已读取的任务',status:'running',created:1};
      try {
        taskData = null;
        const initial = loadTasks(); await tick();
        const loading = !note.hidden && note.textContent.includes('正在读取');
        pending.shift().reject(Error('模拟断线')); await initial;
        const failed = !note.hidden && note.textContent.includes('读取失败') && !note.textContent.includes('上次');
        const first = loadTasks(); await tick(); pending.shift().resolve({running:[item],unfinished:[],done:[],done_total:0}); await first;
        const loaded = note.hidden && document.querySelector('#task-now').textContent.includes('已读取的任务');
        const refresh = loadTasks(); await tick(); pending.shift().resolve({running:[],done:[],done_total:0}); await refresh;
        const stale = !note.hidden && note.textContent.includes('上次读取') && document.querySelector('#task-now').textContent.includes('已读取的任务') && taskData.running.length === 1;
        const obsolete = loadTasks(); await tick(); const latest = loadTasks(); await tick();
        pending.shift().reject(Error('旧请求失败')); await obsolete;
        const preservedLoading = note.textContent.includes('正在刷新');
        pending.shift().resolve({running:[],unfinished:[],done:[],done_total:0}); await latest;
        const empty = note.hidden && document.querySelector('#task-now').textContent.includes('暂无任务');
        return {loading,failed,loaded,stale,preservedLoading,empty};
      } finally {
        api = old.api; toast = old.toast; taskData = old.data; taskDone = old.done; taskDoneTotal = old.total; taskDoneOffset = old.offset; taskHistoryPage = old.page;
        note.hidden = true; note.textContent = ''; if (taskData) renderTaskGroups();
      }
    });
    assert.deepEqual(taskOverviewStates, {loading:true,failed:true,loaded:true,stale:true,preservedLoading:true,empty:true}, '任务概览读取、错误或空状态异常');
    const taskDetailSafety = await page.evaluate(async () => {
      const old = api, pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, ...args) => path === '/api/tasks/fake-detail' ? new Promise((resolve, reject) => { calls.push(path); pending.push({ resolve, reject }); }) : old(path, ...args);
      const card = renderTask({ task_id: 'fake-detail', goal: '模拟任务', status: 'completed', created: 1 }); document.body.append(card);
      const detail = card.querySelector('details'), summary = detail.querySelector('summary'), box = card.querySelector('.task-event-box');
      try {
        const initial = box.hidden && summary.getAttribute('aria-controls') === box.id;
        detail.open = true; await tick(); const loading = calls.length === 1 && box.getAttribute('aria-busy') === 'true';
        detail.open = false; await tick(); detail.open = true; await tick(); const oneRequest = calls.length === 1;
        pending.shift().reject(new Error('模拟断线')); await tick();
        const failed = !!box.querySelector('button') && box.textContent.includes('读取失败') && !box.hasAttribute('aria-busy');
        box.querySelector('button').focus(); box.querySelector('button').click(); await tick();
        const retry = calls.length === 2 && document.activeElement === summary && box.getAttribute('aria-busy') === 'true';
        detail.open = false; await tick(); pending.shift().resolve({ events: [{ type: 'task.started', data: { goal: '模拟过程' } }], sequence_problems: [] }); await tick();
        const staysClosed = box.hidden && box.textContent.includes('模拟过程');
        detail.open = true; await tick(); const restored = !box.hidden && calls.length === 2 && !!box.querySelector('.event-list');
        return { initial, loading, oneRequest, failed, retry, staysClosed, restored };
      } finally { api = old; card.remove(); }
    });
    assert.deepEqual(taskDetailSafety, { initial: true, loading: true, oneRequest: true, failed: true, retry: true, staysClosed: true, restored: true }, '任务过程的读取或重试状态失败');
    const eventPaging = await page.evaluate(async () => {
      const old = api, tick = () => new Promise(r => setTimeout(r,0));
      const records = Array.from({length:19}, (_,i) => ({type:'task.started',data:{goal:`第${i + 1}条`}}));
      api = async (path,...args) => path === '/api/tasks/page-fixture' ? {events:records,sequence_problems:['缺少事件']} : old(path,...args);
      const card = renderTask({task_id:'page-fixture',goal:'过程分页',status:'completed',created:1});
      document.querySelector('#task-now').append(card);
      const detail = card.querySelector('.task-events'), box = card.querySelector('.task-event-box');
      try {
        detail.open = true; await tick();
        const list = box.querySelector('ol'), next = box.querySelector('[data-event-page=next]');
        const first = list.children.length === 8 && list.start === 1 && list.textContent.includes('第1条') && box.querySelector('.task-event-warning').textContent.includes('缺少事件');
        next.focus(); next.click();
        const middle = list.children.length === 8 && list.start === 9 && list.textContent.includes('第9条') && !list.textContent.includes('第1条') && document.activeElement === next;
        box.querySelector('[data-event-page=last]').click(); next.click();
        const end = list.children.length === 3 && list.start === 17 && next.getAttribute('aria-disabled') === 'true' && !box.querySelector('.task-event-warning').hidden;
        detail.open = false; await tick(); detail.open = true; await tick();
        const retained = list.start === 17 && !box.hidden;
        box.querySelector('[data-event-page=previous]').click();
        const back = list.start === 9 && list.children.length === 8;
        box.querySelector('[data-event-page=first]').click();
        const jump = list.start === 1 && list.children.length === 8;
        return {first,middle,end,retained,back,jump};
      } finally { api = old; card.remove(); }
    });
    assert.deepEqual(eventPaging, {first:true,middle:true,end:true,retained:true,back:true,jump:true}, '任务过程分页、警告或展开状态异常');
    const taskDetailRefresh = await page.evaluate(async () => {
      const old = {api, data:taskData, done:taskDone, total:taskDoneTotal}, tick = () => new Promise(resolve => setTimeout(resolve,0));
      const events = Array.from({length:18}, (_,i) => ({type:'task.started',data:{goal:`记录${i + 1}`}}));
      api = async (path,...args) => path === '/api/tasks/refresh-detail' ? {events,sequence_problems:[]} : old.api(path,...args);
      try {
        taskOpenDetails.delete('refresh-detail');
        taskData = {running:[{task_id:'refresh-detail',goal:'测试过程',status:'running',created:1}],unfinished:[]}; taskDone = []; taskDoneTotal = 0; renderTaskGroups();
        const current = () => document.querySelector('#task-now .task[data-task-id="refresh-detail"]');
        current().querySelector('.task-events').open = true; await tick();
        current().querySelector('[data-event-page=next]').click();
        renderTaskGroups(); await tick();
        const retained = current().querySelector('.task-events').open && current().querySelector('.event-list').start === 9;
        current().querySelector('.task-events').open = false; await tick(); renderTaskGroups(); await tick();
        const closed = !current().querySelector('.task-events').open && !taskOpenDetails.has('refresh-detail');
        return {retained,closed};
      } finally {
        taskOpenDetails.delete('refresh-detail'); api = old.api; taskData = old.data; taskDone = old.done; taskDoneTotal = old.total; renderTaskGroups();
      }
    });
    assert.deepEqual(taskDetailRefresh, {retained:true,closed:true}, '任务刷新后过程展开状态或页码丢失');
    const dismissSafety = await page.evaluate(async () => {
      const old = { api, load: loadTasks, badge: loadTaskBadge, confirm: window.confirm, data: taskData, done: taskDone, total: taskDoneTotal };
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, body, ...args) => path.startsWith('/api/tasks/') && (path.endsWith('/dismiss') || path.endsWith('/dismiss-unfinished')) ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
      let refreshed = true; loadTasks = async () => refreshed; loadTaskBadge = () => {};
      const make = id => ({ task_id: id, goal: id, status: 'failed', status_text: '出错', resumable: true, created: 1 });
      try {
        taskDismissPending = false; taskDismissUncertain = false; taskData = { running: [], unfinished: [make('a'), make('b')] }; taskDone = []; taskDoneTotal = 0; renderTaskGroups();
        window.confirm = () => { taskData.unfinished.push(make('new')); return true; };
        document.querySelector('#task-now .task-group.attention header .task-dismiss').click(); await tick();
        const snapshot = calls.length === 1 && JSON.stringify(calls[0].body.task_ids) === JSON.stringify(['a', 'b']);
        renderTaskGroups(); const blocked = [...document.querySelectorAll('#task-now .task-dismiss')].every(b => b.disabled) && uiPrefsReloadBlocked();
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = taskDismissUncertain && document.querySelector('#task-dismiss-status').textContent.includes('未确认') && !document.querySelector('#task-dismiss-reviewed').hidden;
        document.querySelector('#task-dismiss-reviewed').click();
        document.querySelector('#task-now .task-group.attention header .task-dismiss').click(); await tick();
        pending.shift().resolve({ dismissed: 2, skipped: 1 }); await tick();
        const result = !taskDismissUncertain && document.querySelector('#task-dismiss-status').textContent.includes('1 项已不在');
        document.querySelector('#task-now .task-group.attention header .task-dismiss').click(); await tick(); refreshed = false; pending.shift().resolve({ dismissed: 1, skipped: 0 }); await tick();
        const failedRefresh = taskDismissUncertain && document.querySelector('#task-dismiss-status').textContent.includes('已完成');
        return { snapshot, blocked, uncertain, result, failedRefresh };
      } finally {
        api = old.api; loadTasks = old.load; loadTaskBadge = old.badge; window.confirm = old.confirm; taskData = old.data; taskDone = old.done; taskDoneTotal = old.total;
        taskDismissPending = false; taskDismissUncertain = false; document.querySelector('#task-dismiss-feedback').hidden = true; renderTaskGroups(); taskDismissControls();
      }
    });
    assert.deepEqual(dismissSafety, { snapshot: true, blocked: true, uncertain: true, result: true, failedRefresh: true }, '批量放下任务的确认范围或异步保护失败');
    const undoSafety = await page.evaluate(async () => {
      const old = { api, load: loadTasks, confirm: window.confirm };
      const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
      api = (path, body, ...args) => path === '/api/tasks/fake-task/workbench/undo' ? new Promise((resolve, reject) => { calls.push(path); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
      let refreshed = true; loadTasks = async () => refreshed;
      const task = { task_id: 'fake-task', goal: '模拟项目', status: 'completed', workbench: { undoable: true, saved: [], copies: [] } };
      const host = document.createElement('div'); document.body.append(host);
      const bench = () => { const node = benchLine(task); host.append(node); return node.querySelector('button'); };
      try {
        taskUndoPending = false; taskUndoUncertain = false; taskUndoControls(); window.confirm = () => false;
        const first = bench(); first.click(); await tick(); const canceled = calls.length === 0;
        window.confirm = () => true; first.click(); await tick(); const second = bench(); second.click();
        const locked = calls.length === 1 && first.disabled && second.disabled && uiPrefsReloadBlocked();
        pending.shift().reject(new Error('模拟断线')); await tick();
        const uncertain = taskUndoUncertain && document.querySelector('#task-undo-status').textContent.includes('未确认') && !document.querySelector('#task-undo-reviewed').hidden;
        second.click(); const noRetry = calls.length === 1;
        document.querySelector('#task-undo-reviewed').click(); first.click(); await tick();
        pending.shift().resolve({ ok: false, problems: ['模拟部分失败'] }); await tick();
        const partial = taskUndoUncertain && document.querySelector('#task-undo-status').textContent.includes('部分');
        document.querySelector('#task-undo-reviewed').click(); first.click(); await tick(); refreshed = false; pending.shift().resolve({ ok: true }); await tick();
        const stale = taskUndoUncertain && document.querySelector('#task-undo-status').textContent.includes('已完成');
        document.querySelector('#task-undo-reviewed').click(); refreshed = true; first.click(); await tick(); pending.shift().resolve({ ok: true }); await tick();
        const success = !taskUndoUncertain && !first.disabled && document.querySelector('#task-undo-status').textContent.includes('已更新');
        return { canceled, locked, uncertain, noRetry, partial, stale, success };
      } finally {
        api = old.api; loadTasks = old.load; window.confirm = old.confirm; host.remove(); taskUndoPending = false; taskUndoUncertain = false; taskUndoControls(); document.querySelector('#task-undo-feedback').hidden = true;
      }
    });
    assert.deepEqual(undoSafety, { canceled: true, locked: true, uncertain: true, noRetry: true, partial: true, stale: true, success: true }, '项目改动撤回的并发或结果保护失败');

    const progressFits = await page.evaluate(() => {
      const card = document.querySelector('#task-now .task'), bar = card.querySelector('.x-bar');
      const r = card.getBoundingClientRect(), b = bar.getBoundingClientRect();
      return b.width > r.width / 2 && b.left >= r.left && b.right <= r.right;
    });
    assert.ok(progressFits, '任务进度条宽度不正确');
    if (width <= 760) {
      const titleVisible = await page.$eval('#task-now .task-goal-text', el => el.scrollHeight <= el.clientHeight + 1 && el.scrollWidth <= el.clientWidth + 1);
      assert.ok(titleVisible, '窄屏任务标题被截断');
    }
    await page.click('#task-now .task-events summary');
    await page.waitForSelector('#task-now .task-event-box .event-list', { visible: true });
    await page.click('#task-now .task-events summary');
    await page.waitForFunction(() => document.querySelector('#task-now .task-event-box').hidden);
    await page.evaluate(() => document.querySelector('.nav[data-view="chat"]').click());
    const attachmentCheck = await page.evaluate(() => {
      pendingImages = [{ name: 'example.png', originalName: '示例图片.png', url: 'data:image/svg+xml,%3Csvg xmlns="http://www.w3.org/2000/svg"/%3E' }];
      pendingFiles = Array.from({ length: 4 }, (_, i) => ({ name: `示例很长的文件名称需要完整显示${i}-example-very-long-name-2026-final.pdf`, path: `fixture/${i}.pdf`, size_text: '2 MB' }));
      renderPendingImages();
      const tray = document.querySelector('#pending-images'), firstFile = tray.querySelector('.pending-file .pending-remove');
      firstFile.focus(); renderPendingImages();
      const focusAfterRefresh = document.activeElement.getAttribute('aria-label');
      const namesFit = [...tray.querySelectorAll('.msg-file-name')].every(el => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1);
      const bounded = tray.scrollHeight > tray.clientHeight && tray.clientHeight <= innerHeight * .3 + 1;
      const imageLabel = tray.querySelector('.pending-image .pending-remove').getAttribute('aria-label');
      document.activeElement.click();
      const focusAfterRemove = document.activeElement.getAttribute('aria-label');
      const remaining = pendingFiles.length;
      clearPendingImages();
      return { focusAfterRefresh, namesFit, bounded, imageLabel, focusAfterRemove, remaining };
    });
    assert.match(attachmentCheck.focusAfterRefresh, /示例很长的文件名称需要完整显示0/);
    assert.ok(attachmentCheck.namesFit, '待发送文件名被截断');
    assert.ok(attachmentCheck.bounded, '多附件没有限制高度或不能滚动');
    assert.equal(attachmentCheck.imageLabel, '移除图片：示例图片.png');
    assert.match(attachmentCheck.focusAfterRemove, /示例很长的文件名称需要完整显示1/);
    assert.equal(attachmentCheck.remaining, 3);
    const uploadRace = await page.evaluate(async () => {
      const originalApi = api, originalToast = toast, pending = {}, errors = [];
      api = (path, ...args) => path === '/api/images' || path === '/api/files'
        ? new Promise((resolve, reject) => { pending[path] = { resolve, reject }; }) : originalApi(path, ...args);
      toast = (message, ...args) => { errors.push(message); return originalToast(message, ...args); };
      try {
        const imageJob = addAnyFiles([new File(['image'], '模拟图片.png', { type: 'image/png' })]);
        const fileJob = addAnyFiles([new File(['file'], '模拟文档.txt', { type: 'text/plain' })]);
        const end = Date.now() + 3000;
        while ((!pending['/api/images'] || !pending['/api/files']) && Date.now() < end) await new Promise(r => setTimeout(r, 10));
        if (!pending['/api/images'] || !pending['/api/files']) throw new Error('模拟上传没有开始');
        document.querySelector('.pending-file .pending-remove').click();
        document.querySelector('#image-btn').focus();
        pending['/api/images'].resolve({ name: 'fixture.png' });
        pending['/api/files'].reject(new Error('模拟网络失败'));
        await Promise.all([imageJob, fileJob]);
        return { focus: document.activeElement.id, imageCount: pendingImages.length, fileCount: pendingFiles.length,
          loaded: pendingImages[0]?.name, errors };
      } finally { api = originalApi; toast = originalToast; clearPendingImages(); }
    });
    assert.equal(uploadRace.focus, 'image-btn', '上传结束后抢走了焦点');
    assert.equal(uploadRace.imageCount, 1);
    assert.equal(uploadRace.fileCount, 0);
    assert.equal(uploadRace.loaded, 'fixture.png');
    assert.deepEqual(uploadRace.errors, [], '已移除附件不应再报上传失败');
    const batchUpload = await page.evaluate(async () => {
      const originalApi = api, originalHint = hintToast, originalRunning = running;
      const requests = [], pending = {}, hints = [];
      api = (path, ...args) => {
        if (path === '/api/images' || path === '/api/files') {
          requests.push(path); return new Promise((resolve, reject) => { pending[path] = { resolve, reject }; });
        }
        if (path === '/api/chat') throw new Error('不应发送');
        return originalApi(path, ...args);
      };
      hintToast = message => hints.push(message); running = false;
      const wait = async path => {
        const end = Date.now() + 3000;
        while (!pending[path] && Date.now() < end) await new Promise(r => setTimeout(r, 10));
        if (!pending[path]) throw new Error('模拟上传没有开始: ' + path);
      };
      const files = () => [new File(['image'], '批量图片.png', { type: 'image/png' }), new File(['file'], '批量文档.txt', { type: 'text/plain' })];
      try {
        const job = addAnyFiles(files());
        const initial = { images: pendingImages.length, files: pendingFiles.length, waiting: pendingFiles[0]?.size_text };
        await wait('/api/images');
        document.querySelector('.pending-image .pending-remove').click();
        await send('不要提前发送');
        const blocked = hints.at(-1);
        pending['/api/images'].resolve({ name: 'fixture.png' });
        await wait('/api/files'); pending['/api/files'].resolve({ path: 'fixture/document.txt', name: '批量文档.txt', size_text: '4 B' });
        await job;
        const completed = { images: pendingImages.length, files: pendingFiles.length, path: pendingFiles[0]?.path };
        clearPendingImages(); delete pending['/api/images']; delete pending['/api/files'];
        const job2 = addAnyFiles(files()); await wait('/api/images');
        document.querySelector('.pending-file .pending-remove').click();
        pending['/api/images'].resolve({ name: 'fixture2.png' }); await job2;
        return { initial, blocked, completed, requests, remaining: pendingFiles.length };
      } finally { api = originalApi; hintToast = originalHint; running = originalRunning; clearPendingImages(); }
    });
    assert.deepEqual(batchUpload.initial, { images: 1, files: 1, waiting: '等待上传…' }, '整批附件没有立即进入待发送列表');
    assert.match(batchUpload.blocked, /上传完成后才能发送/, '排队附件未完成时允许发送');
    assert.deepEqual(batchUpload.completed, { images: 0, files: 1, path: 'fixture/document.txt' });
    assert.deepEqual(batchUpload.requests, ['/api/images', '/api/files', '/api/images'], '移除排队附件后仍上传');
    assert.equal(batchUpload.remaining, 0);
    const uploadRetry = await page.evaluate(async () => {
      const originalApi = api, originalToast = toast, requests = [], messages = [];
      api = (path, ...args) => path === '/api/files' ? new Promise((resolve, reject) => requests.push({ resolve, reject })) : originalApi(path, ...args);
      toast = message => messages.push(message);
      const file = () => new File(['example'], '重试文档.txt', { type: 'text/plain' });
      const waitForCount = async n => {
        const end = Date.now() + 3000;
        while (requests.length < n && Date.now() < end) await new Promise(r => setTimeout(r, 10));
        if (requests.length < n) throw new Error('模拟上传没有开始');
      };
      try {
        const first = addAnyFiles([file()]); await waitForCount(1);
        const loading = { busy: document.querySelector('#pending-images').getAttribute('aria-busy'), status: document.querySelector('#pending-status').textContent };
        document.querySelector('.pending-file .pending-remove').focus();
        requests[0].reject(new Error('模拟失败')); await first;
        const failed = { files: pendingFiles.length, focus: document.activeElement.id, message: messages[0] };
        const retry = addAnyFiles([file()]); await waitForCount(2);
        requests[1].resolve({ path: 'fixture/retry.txt', name: '重试文档.txt', size_text: '7 B' }); await retry;
        const ready = { busy: document.querySelector('#pending-images').getAttribute('aria-busy'), status: document.querySelector('#pending-status').textContent, path: pendingFiles[0]?.path };
        return { loading, failed, ready };
      } finally { api = originalApi; toast = originalToast; clearPendingImages(); }
    });
    assert.deepEqual(uploadRetry.loading, { busy: 'true', status: '1 个附件等待或正在上传' });
    assert.equal(uploadRetry.failed.files, 0);
    assert.equal(uploadRetry.failed.focus, 'input', '附件上传失败后键盘焦点丢失');
    assert.match(uploadRetry.failed.message, /重试文档.txt 没传上/);
    assert.deepEqual(uploadRetry.ready, { busy: 'false', status: '附件已准备好', path: 'fixture/retry.txt' });
    const busyAttachment = await page.evaluate(async () => {
      const originalHint = hintToast, originalRunning = running, hints = [];
      hintToast = message => hints.push(message); running = true;
      try {
        pendingFiles = [{ name: '模拟附件.txt', path: 'fixture/file.txt', size_text: '2 B' }]; renderPendingImages();
        document.querySelector('#input').value = '尚未发送的文字';
        const notesBefore = addedNotes.length;
        await send(''); await send('尚未发送的文字');
        return { hints, draft: document.querySelector('#input').value, files: pendingFiles.length, notes: addedNotes.length - notesBefore };
      } finally { hintToast = originalHint; running = originalRunning; document.querySelector('#input').value = ''; clearPendingImages(); }
    });
    assert.deepEqual(busyAttachment.hints, ['当前回复结束后才能发送附件', '当前回复结束后才能发送附件']);
    assert.equal(busyAttachment.draft, '尚未发送的文字');
    assert.equal(busyAttachment.files, 1);
    assert.equal(busyAttachment.notes, 0, '有附件时不应发送文字补充');
    const draftUnload = await page.evaluate(() => {
      const input = document.querySelector('#input');
      const check = () => { const e = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented; };
      try {
        input.value = ''; clearPendingImages();
        const empty = check();
        input.value = '尚未发送的草稿'; const text = check();
        input.value = ''; pendingFiles = [{ name: '模拟附件.txt', path: 'fixture/file.txt', size_text: '2 B' }]; renderPendingImages(); const file = check();
        clearPendingImages(); pendingImages = [{ name: '', originalName: '模拟图片.png', url: 'data:image/svg+xml,%3Csvg xmlns="http://www.w3.org/2000/svg"/%3E' }]; renderPendingImages(); const image = check();
        clearPendingImages(); voiceDraftFields.set('v-stt-url', ++voiceDraftRevision); const voiceDraft = check(); voiceDraftFields.clear();
        avatarDirty = true; const avatar = check(); avatarDirty = false;
        camDirty = true; const camera = check(); camDirty = false;
        netDirty = true; const network = check(); netDirty = false;
        mcpDirty = true; mcpBase = ''; document.querySelector('#mcp-config').value = '模拟配置'; const mcp = check(); mcpDirty = false; document.querySelector('#mcp-config').value = '';
        document.querySelector('#memory-content').value = '模拟记忆'; const memory = check(); document.querySelector('#memory-content').value = '';
        return { empty, text, file, image, voiceDraft, avatar, camera, network, mcp, memory, cleared: check() };
      } finally { input.value = ''; clearPendingImages(); avatarDirty = false; camDirty = false; netDirty = false; mcpDirty = false; document.querySelector('#mcp-config').value = ''; document.querySelector('#memory-content').value = ''; }
    });
    assert.deepEqual(draftUnload, { empty: false, text: true, file: true, image: true, voiceDraft: true, avatar: true, camera: true, network: true, mcp: true, memory: true, cleared: false }, '离开页面时草稿或附件保护状态不正确');
    const prefsDelay = await page.evaluate(async () => {
      const originalApi = api, originalRefresh = refreshUiPrefsPage, oldRunning = running, oldVoice = voice.on;
      const key = 'ui-prefs-fixture', localKey = 'yd-test-prefs-fixture', oldValue = localStorage.getItem(key), oldLocal = localStorage.getItem(localKey), oldAt = localStorage.getItem('yd-prefs-at');
      const input = document.querySelector('#input'); let reloads = 0, calls = 0, value = '旧的模拟设置';
      api = (path, ...args) => path === '/api/ui-prefs' ? (calls++, Promise.resolve({ at: 9999999999999, prefs: { [key]: value, [localKey]: '远端设置' } })) : originalApi(path, ...args);
      refreshUiPrefsPage = () => { reloads++; };
      localStorage.removeItem(key); localStorage.setItem(localKey, '本机旧设置'); localStorage.setItem('yd-prefs-at', '0');
      let unknown;
      try {
        running = false; voice.on = false; input.value = '未发送的草稿';
        await loadUiPrefs();
        const draft = { value: localStorage.getItem(key), reloads, queued: !!uiPrefsRetryTimer, text: input.value };
        localStorage.setItem(localKey, '等待期间本机改动'); input.value = ''; pendingFiles = [{ name: '附件.txt', path: 'fixture/file', size_text: '1 B' }]; renderPendingImages();
        await loadUiPrefs(); const fileBlocked = localStorage.getItem(key) === null && reloads === 0;
        clearPendingImages(); running = true; await loadUiPrefs(); const runningBlocked = reloads === 0 && localStorage.getItem(key) === null;
        running = false; voice.on = true; await loadUiPrefs(); const voiceBlocked = reloads === 0 && localStorage.getItem(key) === null;
        voice.on = false;
        voiceDraftFields.set('v-stt-url', ++voiceDraftRevision); await loadUiPrefs(); const voiceDraftBlocked = reloads === 0 && localStorage.getItem(key) === null; voiceDraftFields.clear();
        avatarDirty = true; await loadUiPrefs(); const avatarBlocked = reloads === 0 && localStorage.getItem(key) === null; avatarDirty = false;
        camDirty = true; await loadUiPrefs(); const cameraBlocked = reloads === 0 && localStorage.getItem(key) === null; camDirty = false;
        netDirty = true; await loadUiPrefs(); const networkBlocked = reloads === 0 && localStorage.getItem(key) === null; netDirty = false;
        mcpDirty = true; mcpBase = ''; document.querySelector('#mcp-config').value = '模拟未保存配置';
        await loadUiPrefs(); const mcpBlocked = reloads === 0 && localStorage.getItem(key) === null; mcpDirty = false; document.querySelector('#mcp-config').value = '';
        document.querySelector('#memory-content').value = '模拟未保存记忆'; await loadUiPrefs();
        const memoryBlocked = reloads === 0 && localStorage.getItem(key) === null; document.querySelector('#memory-content').value = '';
        unknown = document.createElement('div'); unknown.className = 'added-note'; unknown.dataset.state = 'uncertain'; document.querySelector('#messages').append(unknown);
        await loadUiPrefs(); const uncertainBlocked = reloads === 0 && localStorage.getItem(key) === null;
        unknown.remove(); value = '更新后的模拟设置';
        const end = Date.now() + 6000;
        while (!reloads && Date.now() < end) await new Promise(resolve => setTimeout(resolve, 25));
        return { draft, fileBlocked, runningBlocked, voiceBlocked, voiceDraftBlocked, avatarBlocked, cameraBlocked, networkBlocked, mcpBlocked, memoryBlocked, uncertainBlocked, finalValue: localStorage.getItem(key), localValue: localStorage.getItem(localKey), reloads, calls, timer: !!uiPrefsRetryTimer, blocked: uiPrefsReloadBlocked(), debug: { text: input.value, files: pendingFiles.length, images: pendingImages.length, adds: addedRequests.size, running, voice: voice.on, uncertain: !!document.querySelector('#messages .added-note[data-state=uncertain]') } };
      } finally {
        if (uiPrefsRetryTimer) clearTimeout(uiPrefsRetryTimer); uiPrefsRetryTimer = 0; uiPrefsDeferredBase = null; clearTimeout(uiPrefsTimer);
        unknown?.remove(); input.value = ''; clearPendingImages(); avatarDirty = false; camDirty = false; netDirty = false; mcpDirty = false; document.querySelector('#mcp-config').value = ''; document.querySelector('#memory-content').value = ''; running = oldRunning; voice.on = oldVoice; api = originalApi; refreshUiPrefsPage = originalRefresh;
        if (oldValue === null) localStorage.removeItem(key); else localStorage.setItem(key, oldValue);
        if (oldLocal === null) localStorage.removeItem(localKey); else localStorage.setItem(localKey, oldLocal);
        if (oldAt === null) localStorage.removeItem('yd-prefs-at'); else localStorage.setItem('yd-prefs-at', oldAt);
      }
    });
    assert.deepEqual(prefsDelay.draft, { value: null, reloads: 0, queued: true, text: '未发送的草稿' });
    assert.ok(prefsDelay.fileBlocked && prefsDelay.runningBlocked && prefsDelay.voiceBlocked && prefsDelay.voiceDraftBlocked && prefsDelay.avatarBlocked && prefsDelay.cameraBlocked && prefsDelay.networkBlocked && prefsDelay.mcpBlocked && prefsDelay.memoryBlocked && prefsDelay.uncertainBlocked, '待处理内容期间应用偏好触发刷新');
    assert.equal(prefsDelay.finalValue, '更新后的模拟设置', '延后刷新使用了过期偏好: ' + JSON.stringify(prefsDelay));
    assert.equal(prefsDelay.localValue, '等待期间本机改动', '延后时覆盖了用户改过的本机设置');
    assert.equal(prefsDelay.reloads, 1);
    assert.equal(prefsDelay.calls, 12);
    assert.equal(prefsDelay.timer, false);
    const draftSwitch = await page.evaluate(async () => {
      const originalApi = api, originalStop = stopFirst, originalConfirm = window.confirm;
      let accept = false, confirms = [], stops = 0, opens = 0, resets = 0;
      window.confirm = message => { confirms.push(message); return accept; };
      stopFirst = async () => { stops++; return true; };
      api = (path, ...args) => {
        if (path === '/api/chats/draft-target/open') { opens++; return Promise.resolve({}); }
        if (path === '/api/reset') { resets++; return Promise.resolve({ chat_id: 'draft-new' }); }
        if (path === '/api/history') return Promise.resolve({ chat_id: 'draft-target', messages: [], share_last: 0 });
        if (path === '/api/chats') return Promise.resolve({ current: 'draft-target', chats: [] });
        return originalApi(path, ...args);
      };
      try {
        currentChat = 'draft-source'; document.querySelector('#input').value = '尚未发送的文字';
        pendingFiles = [{ name: '模拟附件.txt', path: 'fixture/draft.txt', size_text: '2 B' }]; renderPendingImages();
        const same = await openChat('draft-source');
        const sameConfirms = confirms.length;
        const refused = await openChat('draft-target');
        document.querySelector('#new-chat').click(); await new Promise(r => setTimeout(r, 0));
        const blocked = { refused, opens, resets, stops, confirms: confirms.length,
          text: document.querySelector('#input').value, files: pendingFiles.length };
        accept = true; const accepted = await openChat('draft-target');
        const after = { accepted, opens, text: document.querySelector('#input').value, files: pendingFiles.length };
        return { same, sameConfirms, blocked, after, message: confirms[0] };
      } finally {
        api = originalApi; stopFirst = originalStop; window.confirm = originalConfirm;
        document.querySelector('#input').value = ''; clearPendingImages(); clearMessages(); await loadHistory();
      }
    });
    assert.equal(draftSwitch.same, true);
    assert.equal(draftSwitch.sameConfirms, 0, '打开当前对话不应提示');
    assert.deepEqual(draftSwitch.blocked, { refused: false, opens: 0, resets: 0, stops: 1, confirms: 2, text: '尚未发送的文字', files: 1 });
    assert.match(draftSwitch.message, /文字和附件/);
    assert.match(draftSwitch.message, /保留在输入框/);
    assert.deepEqual(draftSwitch.after, { accepted: true, opens: 1, text: '尚未发送的文字', files: 1 });
    const addedRaces = await page.evaluate(async () => {
      const originalApi = api, originalFetch = window.fetch, originalHint = hintToast;
      const tick = () => new Promise(resolve => setTimeout(resolve, 0));
      const run = async status => {
        let controller, resolveAdded, rejectAdded; const sent = [], hints = [];
        addedNotes = []; addedLater = [];
        api = (path, ...args) => path === '/api/chat/add' ? new Promise((resolve, reject) => { resolveAdded = resolve; rejectAdded = reject; }) : originalApi(path, ...args);
        hintToast = msg => hints.push(msg);
        window.fetch = (url, options, ...args) => {
          if (url !== '/api/chat') return originalFetch(url, options, ...args);
          sent.push(JSON.parse(options.body));
          if (sent.length === 1) return Promise.resolve(new Response(new ReadableStream({ start(c) { controller = c; } })));
          return Promise.resolve(new Response('data: {"type":"done","ok":true,"answer":"模拟回复","unread":[]}\n\n'));
        };
        const turn = addAssistant(); turn.goal = '模拟原问题';
        const first = streamTurn('/api/chat', { message: '模拟原问题', images: [], files: [] }, turn);
        await tick();
        const addition = sendAdded('模拟补充');
        const note = [...document.querySelectorAll('.added-note')].at(-1);
        document.querySelector('#image-btn').focus();
        const interrupted = status === 'interrupted409' || status === 'interruptedAccepted';
        const unread = status === 'accepted' ? ['模拟补充'] : [];
        if (!interrupted) controller.enqueue(new TextEncoder().encode('data: ' + JSON.stringify({ type: 'done', ok: true, answer: '模拟回答', unread }) + '\n\n'));
        controller.close();
        await tick();
        const waited = running && sent.length === 1;
        const during = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(during);
        if (status === 'accepted' || status === 'interruptedAccepted') resolveAdded({ ok: true });
        else { const error = new Error('模拟失败'); if (status) error.status = status === 'interrupted409' ? 409 : status; rejectAdded(error); }
        await addition; await first;
        for (let i = 0; running && i < 100; i++) await tick();
        return { waited, unloadDuring: during.defaultPrevented, sent, note: note.textContent, focus: document.activeElement.id, hints, state: note.dataset.state || '', role: note.getAttribute('role'), live: note.getAttribute('aria-live'), fits: note.scrollWidth <= note.clientWidth + 1 };
      };
      try {
        const interrupted409 = await run('interrupted409'), interruptedAccepted = await run('interruptedAccepted');
        const late = await run(409), accepted = await run('accepted'), uncertain = await run(0);
        const leave = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(leave);
        const originalConfirm = window.confirm; let warning = '';
        window.confirm = text => { warning = text; return false; };
        let canSwitch;
        try { canSwitch = confirmDraftCarry(); } finally { window.confirm = originalConfirm; }
        const descriptor = Object.getOwnPropertyDescriptor(navigator, 'clipboard'); let copied = '';
        const copy = [...document.querySelectorAll('.added-note[data-state="uncertain"]')].at(-1).parentElement.querySelector('.added-copy');
        const copyLabel = copy.getAttribute('aria-label'); copy.focus(); const copyFocusable = document.activeElement === copy;
        try {
          Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async text => { copied = text; } } });
          copy.click(); await tick();
          Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async () => { throw new Error('模拟无权限'); } } });
          copy.click(); await tick();
        } finally { if (descriptor) Object.defineProperty(navigator, 'clipboard', descriptor); else delete navigator.clipboard; }
        return { interrupted409, interruptedAccepted, late, accepted, uncertain, unloadUncertain: leave.defaultPrevented, canSwitch, warning, copied, copyLabel, copyFocusable };
      } finally {
        api = originalApi; window.fetch = originalFetch; hintToast = originalHint;
        addedNotes = []; addedLater = []; clearMessages(); await loadHistory();
      }
    });
    for (const interrupted of [addedRaces.interrupted409, addedRaces.interruptedAccepted]) {
      assert.equal(interrupted.sent.length, 1, '上一轮中断时不应自动重发补充');
      assert.equal(interrupted.state, 'uncertain');
      assert.match(interrupted.note, /上一轮状态不明/);
    }
    assert.ok(addedRaces.late.waited, '未等待尚未完成的补充请求');
    assert.ok(addedRaces.late.unloadDuring, '补充请求进行中离开页面未提示');
    assert.ok(addedRaces.unloadUncertain, '补充状态不明时离开页面未提示');
    assert.equal(addedRaces.canSwitch, false, '拒绝提示后不应切换');
    assert.match(addedRaces.warning, /切换后提示可能不再显示/);
    assert.equal(await page.evaluate(() => { const e = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented; }), false, '没有未确认补充时不应提示离开');
    assert.equal(addedRaces.late.sent.length, 2, '迟到的 409 没有恰好补发一次');
    assert.equal(addedRaces.late.sent[1].message, '模拟补充');
    assert.equal(addedRaces.late.focus, 'image-btn', '回答结束后抢走了焦点');
    assert.ok(addedRaces.accepted.waited);
    assert.equal(addedRaces.accepted.sent.length, 2, '已接收但未读的补充没有恰好接着发送一次');
    assert.equal(addedRaces.accepted.sent[1].message, '模拟补充');
    assert.ok(addedRaces.uncertain.waited);
    assert.equal(addedRaces.uncertain.sent.length, 1, '状态不明的补充不应自动重发');
    assert.match(addedRaces.uncertain.note, /发送状态不明/);
    assert.equal(addedRaces.uncertain.state, 'uncertain');
    assert.equal(addedRaces.uncertain.role, 'status');
    assert.equal(addedRaces.uncertain.live, 'polite');
    assert.ok(addedRaces.uncertain.fits, '补充状态文字溢出');
    assert.match(addedRaces.uncertain.hints[0], /发送状态不明/);
    assert.equal(addedRaces.copied, '模拟补充', '复制的不是原始补充内容');
    assert.equal(addedRaces.copyLabel, '复制发送状态不明的补充');
    assert.ok(addedRaces.copyFocusable, '复制按钮无法键盘聚焦');
    assert.match(addedRaces.uncertain.hints[1], /先确认是否需要重发/);
    assert.match(addedRaces.uncertain.hints[2], /选中上面的文字复制/);
    assert.equal(addedRaces.uncertain.sent.length, 1, '复制不应发送消息');
    const historyToggle = width <= 760 ? '#mobile-history-toggle' : '#history-toggle';
    await page.waitForSelector(historyToggle, { visible: true });
    await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === '/api/chats' && r.request().method() === 'GET'),
      page.click(historyToggle),
    ]);
    await page.waitForSelector('#history-list .h-open', { visible: true });
    assert.equal(await page.$eval(historyToggle, el => el.getAttribute('aria-expanded')), 'true');
    await page.focus('#history-search');
    await page.evaluate(() => loadChats());
    assert.equal(await page.evaluate(() => document.activeElement.id), 'history-search', '刷新历史时搜索焦点丢失');
    await page.focus(historyToggle);
    if (width <= 760) {
      const headerFits = await page.evaluate(() => {
        const panel = document.querySelector('.views').getBoundingClientRect();
        const els = ['#new-chat', '#mobile-history-toggle', '#panel-close'].map(sel => document.querySelector(sel).getBoundingClientRect());
        return els.every(r => r.left >= panel.left && r.right <= panel.right) && els[1].right <= els[2].left;
      });
      assert.ok(headerFits, '窄屏对话头部按钮互相遮挡');
      const deleteVisible = await page.$eval('#history-list .h-del', el => getComputedStyle(el).opacity === '1' && el.getBoundingClientRect().width >= 40);
      assert.ok(deleteVisible, '窄屏历史删除操作不可见或点击范围太小');
      const colors = await page.evaluate(() => ({ background: getComputedStyle(document.querySelector('#history')).backgroundColor, text: getComputedStyle(document.querySelector('.h-open')).color }));
      function rgb(value) { return value.match(/[\d.]+/g).slice(0, 3).map(Number); }
      function luminance(value) { return rgb(value).map(v => { v /= 255; return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }).reduce((n, v, i) => n + v * [.2126, .7152, .0722][i], 0); }
      const bg = luminance(colors.background), fg = luminance(colors.text);
      assert.ok((Math.max(bg, fg) + .05) / (Math.min(bg, fg) + .05) >= 4.5, '手机对话历史文字与背景对比不足');
    }
    await page.keyboard.press('Escape');
    assert.equal(await page.$eval(historyToggle, el => el.getAttribute('aria-expanded')), 'false', 'Esc 没有收起历史');
    await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === '/api/chats' && r.request().method() === 'GET'),
      page.click(historyToggle),
    ]);
    await page.waitForSelector('#history-list .h-open', { visible: true });
    await page.click('#history-list .h-open');
    await page.waitForFunction(selector => document.querySelector(selector).getAttribute('aria-expanded') === 'false', {}, historyToggle);
    assert.equal(await page.$eval(historyToggle, el => el.getAttribute('aria-expanded')), 'false', '选择历史后没有收起列表');
    await page.waitForSelector('.answer .code-block pre', { visible: true });
    await page.waitForFunction(() => !document.querySelector('.answer .table-scroll-hint')?.hidden, {timeout: 5000});
    assert.match(await page.$eval('.answer .table-wrap', el => el.getAttribute('aria-label')), /方向键/);
    const shortTable = await page.evaluate(async () => {
      const box = document.createElement('div'); box.className = 'answer';
      box.innerHTML = renderMarkdown('| 项目 |\n| --- |\n| 示例 |');
      document.querySelector('#messages').append(box);
      scheduleTableScrollHints();
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      const result = {hidden: box.querySelector('.table-scroll-hint').hidden, label: box.querySelector('.table-wrap').getAttribute('aria-label')};
      box.remove(); return result;
    });
    assert.deepEqual(shortTable, {hidden:true, label:'表格'}, '不溢出的表格不应显示滚动提示');
    for (const selector of ['.answer .code-block pre', '.answer .table-wrap']) {
      const scroller = await page.$(selector);
      assert.equal(await scroller.evaluate(el => el.getAttribute('tabindex')), '0', `${selector} 不能用键盘聚焦`);
      assert.ok(await scroller.evaluate(el => el.scrollWidth > el.clientWidth), `${selector} 测试数据没有产生横向滚动`);
      await scroller.focus();
      await page.keyboard.press('ArrowRight');
      await new Promise(r => setTimeout(r, 250));
      assert.ok(await scroller.evaluate(el => el.scrollLeft > 0), `${selector} 不能用方向键横向滚动`);
    }
    const codeDisplay = await page.evaluate(() => {
      const row = document.createElement('div'); document.querySelector('#messages').append(row);
      const turn = {row};
      const text = '```js\n' + Array.from({length: 30}, (_, i) => 'line' + i + 'x'.repeat(300)).join('\n') + '\n```';
      showDraft(turn, {text}); paintDraft(turn, turn.draft);
      const block = row.querySelector('.code-block'), button = block.querySelector('.code-wrap');
      button.click();
      const closedAfterClick = !block.open;
      block.open = true;
      const pre = block.querySelector('pre');
      const wrapped = getComputedStyle(pre).whiteSpace === 'pre-wrap' && button.getAttribute('aria-pressed') === 'true';
      button.focus();
      paintDraft(turn, turn.draft);
      const updated = row.querySelector('.code-block');
      const preserved = updated.open && updated.classList.contains('wrap-code') && document.activeElement === updated.querySelector('.code-wrap');
      updated.querySelector('.code-wrap').click();
      const unwrapped = !updated.classList.contains('wrap-code') && updated.querySelector('.code-wrap').getAttribute('aria-pressed') === 'false';
      dropDraft(turn); row.remove();
      return {closedAfterClick, wrapped, preserved, unwrapped};
    });
    assert.deepEqual(codeDisplay, {closedAfterClick:true, wrapped:true, preserved:true, unwrapped:true}, '代码换行或流式更新状态异常');
    // 当前隔离实例有模型配置时，检查弹层键盘进出，不更改任何模型设置。
    if (await page.evaluate(() => state && state.configured)) {
      await page.click('#switch-btn');
      await page.waitForSelector('#switch-panel', { visible: true });
      assert.equal(await page.$eval('#switch-btn', el => el.getAttribute('aria-expanded')), 'true');
      assert.equal(await page.evaluate(() => document.activeElement.id), 'switch-search');
      const routingHelp = await page.evaluate(() => {
        const help = document.querySelector('#switch-routing-help'), bounds = help.getBoundingClientRect(), panel = document.querySelector('#switch-panel').getBoundingClientRect();
        return {visible:!!help.getClientRects().length && bounds.left >= panel.left - 1 && bounds.right <= panel.right + 1 && help.scrollWidth <= help.clientWidth + 1,
          described:['pool-on','stronger-on'].every(id => document.getElementById(id).getAttribute('aria-describedby') === help.id),
          accurate:help.textContent.includes('发送给对应服务') && help.textContent.includes('费用')};
      });
      assert.deepEqual(routingHelp, {visible:true,described:true,accurate:true}, '模型自动切换的隐私或费用说明不可见');
      await page.click('#switch-rules summary');
      const poolSafety = await page.evaluate(async () => {
        const old = { api, known: poolKnown, pending: poolPending, uncertain: poolUncertain, checked: document.querySelector('#pool-on').checked, pool: lib?.pool };
        const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
        api = (path, body, ...args) => path === '/api/free_pool' ? new Promise((resolve, reject) => { calls.push({ body }); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
        const input = document.querySelector('#pool-on'), check = document.querySelector('#pool-check'), status = document.querySelector('#pool-status');
        try {
          poolKnown = true; poolPending = false; poolUncertain = false; input.checked = false; poolControls();
          const read = loadPoolSwitch(); await tick(); input.checked = true; input.dispatchEvent(new Event('change', { bubbles: true })); await tick();
          input.dispatchEvent(new Event('change', { bubbles: true }));
          const locked = calls.length === 2 && calls[1].body.enabled === true && input.disabled && uiPrefsReloadBlocked();
          pending.shift().resolve({ enabled: false, models: [], errors: [] }); await read;
          if (lib) { lib.pool = { enabled: false, models: [], errors: [] }; renderPoolBar(); }
          const stale = input.checked;
          pending.shift().reject(new Error('模拟断线')); await tick();
          const uncertain = poolUncertain && input.disabled && !check.hidden && status.textContent.includes('不一定');
          check.click(); await tick(); pending.shift().reject(new Error('模拟读取失败')); await tick();
          const failedRead = poolUncertain && input.disabled && status.textContent.includes('读取失败');
          check.click(); await tick(); pending.shift().resolve({ enabled: false, models: [], errors: [] }); await tick();
          const recovered = !poolUncertain && !input.checked && !input.disabled && status.textContent.includes('可能再次变化');
          input.checked = true; input.dispatchEvent(new Event('change', { bubbles: true })); await tick(); pending.shift().resolve({ enabled: true, models: [], errors: [] }); await tick();
          if (lib) { lib.pool = { enabled: false, models: [], errors: [] }; renderPoolBar(); }
          const saved = input.checked && !input.disabled && status.textContent.includes('已保存');
          poolKnown = false; const initial = loadPoolSwitch(); await tick(); pending.shift().reject(new Error('模拟读取失败')); await initial;
          const initialFailure = !poolKnown && input.disabled && !check.hidden && !document.querySelector('#pool-feedback').hidden;
          check.click(); await tick(); pending.shift().resolve({ enabled: true, models: [], errors: [] }); await tick();
          const initialRecovered = poolKnown && input.checked && !input.disabled;
          return { locked, stale, uncertain, failedRead, recovered, saved, initialFailure, initialRecovered };
        } finally {
          api = old.api; poolKnown = old.known; poolPending = old.pending; poolUncertain = old.uncertain; input.checked = old.checked;
          if (lib) lib.pool = old.pool; poolControls(); renderPoolBar(); document.querySelector('#pool-feedback').hidden = true; status.textContent = '';
        }
      });
      assert.deepEqual(poolSafety, { locked: true, stale: true, uncertain: true, failedRead: true, recovered: true, saved: true, initialFailure: true, initialRecovered: true }, '免费模型备用开关的异步状态保护失败');
      // 模型检测的旧列表晚于“查找免费模型”返回，不能把正在查找/已查完回退成尚未查找。
      const poolRace = await page.evaluate(async () => {
        const saved = { api, lib, libAt, cache: localStorage.getItem(LIB_CACHE_KEY) };
        const button = document.querySelector('#pool-show');
        const empty = { enabled:true, models:[], errors:[], refreshing:false, at:0 };
        const pending = [];
        let searches = 0;
        api = (path, body, ...args) => {
          if (path === '/api/models/all') return new Promise(resolve => pending.push(pool => resolve({...saved.lib, pool})));
          if (path === '/api/free_pool' && body?.refresh) {
            searches++;
            return Promise.resolve({...empty, refreshing:true});
          }
          return saved.api(path, body, ...args);
        };
        try {
          lib = {...saved.lib, pool:empty}; renderPoolBar();
          const delayed = loadLibrary(false);
          button.click(); button.click();
          await Promise.resolve();
          pending.shift()(empty); await delayed;
          const busy = searches === 1 && button.disabled && button.textContent.includes('正在查找');
          const done = loadLibrary(false);
          pending.shift()({...empty, at:1765000000}); await done;
          return {busy, finished: !button.disabled && button.textContent.includes('未找到')};
        } finally {
          clearTimeout(libPoll); api = saved.api; lib = saved.lib; libAt = saved.libAt;
          if (saved.cache == null) localStorage.removeItem(LIB_CACHE_KEY); else localStorage.setItem(LIB_CACHE_KEY, saved.cache);
          renderSwitchPanel();
        }
      });
      assert.deepEqual(poolRace, {busy:true, finished:true}, '旧模型列表覆盖了备用查找进度');
      const strongerSafety = await page.evaluate(async () => {
        const old = { api, known: strongerKnown, pending: strongerPending, uncertain: strongerUncertain, checked: document.querySelector('#stronger-on').checked };
        const pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
        api = (path, body, ...args) => path === '/api/model/auto-stronger' ? new Promise((resolve, reject) => { calls.push({ body }); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
        const input = document.querySelector('#stronger-on'), check = document.querySelector('#stronger-check'), status = document.querySelector('#stronger-status');
        try {
          strongerKnown = true; strongerPending = false; strongerUncertain = false; input.checked = false; strongerControls();
          const read = loadStronger(); await tick(); input.checked = true; input.dispatchEvent(new Event('change', { bubbles: true })); await tick();
          input.dispatchEvent(new Event('change', { bubbles: true }));
          const locked = calls.length === 2 && calls[1].body.on === true && input.disabled && uiPrefsReloadBlocked();
          pending.shift().resolve({ on: false }); await read; const stale = input.checked;
          pending.shift().reject(new Error('模拟断线')); await tick();
          const uncertain = strongerUncertain && input.disabled && !check.hidden && status.textContent.includes('不一定');
          check.click(); await tick(); pending.shift().reject(new Error('模拟读取失败')); await tick();
          const failedRead = strongerUncertain && input.disabled && status.textContent.includes('读取失败');
          check.click(); await tick(); pending.shift().resolve({ on: false }); await tick();
          const recovered = !strongerUncertain && !input.checked && !input.disabled && status.textContent.includes('可能再次变化');
          input.checked = true; input.dispatchEvent(new Event('change', { bubbles: true })); await tick(); pending.shift().resolve({ on: true }); await tick();
          const saved = input.checked && !input.disabled && status.textContent.includes('已保存');
          // 上次读取成功不代表本次状态已确认。重读失败需要暴露恢复入口。
          document.querySelector('#switch-rules').open = false;
          const initial = loadStronger(); await tick(); pending.shift().reject(new Error('模拟读取失败')); await initial;
          const initialFailure = !strongerKnown && input.disabled && !check.hidden && !document.querySelector('#stronger-feedback').hidden &&
            document.querySelector('#switch-rules').open && document.querySelector('#switch-rule-state').innerText === '状态未确认';
          check.click(); await tick(); pending.shift().resolve({ on: true }); await tick();
          const initialRecovered = strongerKnown && input.checked && !input.disabled && status.textContent.includes('已读取');
          return { locked, stale, uncertain, failedRead, recovered, saved, initialFailure, initialRecovered };
        } finally {
          api = old.api; strongerKnown = old.known; strongerPending = old.pending; strongerUncertain = old.uncertain; input.checked = old.checked;
          strongerControls(); document.querySelector('#stronger-feedback').hidden = true; status.textContent = '';
        }
      });
      assert.deepEqual(strongerSafety, { locked: true, stale: true, uncertain: true, failedRead: true, recovered: true, saved: true, initialFailure: true, initialRecovered: true }, '复杂任务模型开关的异步状态保护失败');
      const favoriteSafety = await page.evaluate(async () => {
        const old = { api, known: favoriteKnown, busy: favoriteBusy, uncertain: favoriteUncertain, values: favoriteValues }, pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
        const good = [{ provider: 'deepseek', model: 'deepseek-flash' }];
        api = (path, body, ...args) => ['/api/models/favorites', '/api/models/favorite'].includes(path) ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
        try {
          favoriteKnown = true; favoriteBusy = false; favoriteUncertain = false; favoriteValues = new Set([favoriteKey('deepseek', 'deepseek-flash')]); favoriteRender();
          const read = loadFavorites(); await tick();
          const model = libFind('deepseek', 'deepseek-flash'), btn = document.querySelector('#switch-body .mi-star');
          const save = toggleStar(model, btn); await tick(); toggleStar(model, btn);
          const locked = calls.length === 2 && calls[1].body.on === false && favoriteBusy && uiPrefsReloadBlocked();
          pending.shift().resolve({ favorites: good }); await read;
          renderSwitchPanel(); const protectedDuringSave = [...document.querySelectorAll('#switch-body .mi-star')].every(b => b.disabled);
          pending.shift().reject(new Error('模拟断线')); await save;
          const uncertain = favoriteUncertain && !document.querySelector('#favorite-check').hidden && document.querySelector('#favorite-status').textContent.includes('不一定');
          document.querySelector('#favorite-check').click(); await tick(); pending.shift().reject(new Error('模拟读取失败')); await tick();
          const failed = favoriteUncertain && document.querySelector('#favorite-status').textContent.includes('读取失败');
          document.querySelector('#favorite-check').click(); await tick(); pending.shift().resolve({ favorites: [] }); await tick();
          const recovered = !favoriteUncertain && favoriteKnown && !favoriteValues.has(favoriteKey('deepseek', 'deepseek-flash')) && document.querySelector('#favorite-status').textContent.includes('可能再次变化');
          // 列表里带的旧收藏状态不应覆盖独立读到的状态。
          libFind('deepseek', 'deepseek-flash').fav = true; renderSwitchPanel(); const stale = !libFind('deepseek', 'deepseek-flash').fav;
          favoriteKnown = false; const initial = loadFavorites(); await tick(); pending.shift().reject(new Error('初次读取失败')); await initial;
          const initialFailure = !favoriteKnown && !document.querySelector('#favorite-feedback').hidden && !document.querySelector('#favorite-check').hidden;
          document.querySelector('#favorite-check').click(); await tick(); pending.shift().resolve({ favorites: good }); await tick();
          const initialRecovered = favoriteKnown && favoriteValues.has(favoriteKey('deepseek', 'deepseek-flash'));
          return { locked, protectedDuringSave, uncertain, failed, recovered, stale, initialFailure, initialRecovered };
        } finally {
          api = old.api; favoriteKnown = old.known; favoriteBusy = old.busy; favoriteUncertain = old.uncertain; favoriteValues = old.values; favoriteRender(); document.querySelector('#favorite-feedback').hidden = true;
        }
      });
      assert.deepEqual(favoriteSafety, { locked: true, protectedDuringSave: true, uncertain: true, failed: true, recovered: true, stale: true, initialFailure: true, initialRecovered: true }, '模型收藏的保存或恢复保护失败');
      const modelSwitchSafety = await page.evaluate(async () => {
        const old = { api, state, pending: modelSwitchPending, uncertain: modelSwitchUncertain }, pending = [], calls = [], tick = () => new Promise(r => setTimeout(r, 0));
        api = (path, body, ...args) => ['/api/switch', '/api/state'].includes(path) ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); }) : old.api(path, body, ...args);
        const panel = document.querySelector('#switch-panel'), check = document.querySelector('#model-switch-check'), status = document.querySelector('#model-switch-status');
        try {
          modelSwitchPending = false; modelSwitchUncertain = false;
          const before = state.settings.model, staleState = structuredClone(state); staleState.settings.model = '旧读取';
          const read = loadState(); await tick();
          const save = switchTo({ provider: state.settings.provider, model: '模拟新模型' }); await tick();
          switchTo({ provider: state.settings.provider, model: '重复请求' });
          const locked = calls.length === 2 && modelSwitchPending && uiPrefsReloadBlocked() && !mgCanStart();
          pending.shift().resolve(staleState); await read; const stale = state.settings.model === before;
          pending.shift().reject(new Error('模拟断线')); await save;
          panel.hidden = false; document.querySelector('#switch-btn').setAttribute('aria-expanded', 'true'); renderSwitchPanel();
          const uncertain = modelSwitchUncertain && !check.hidden && status.textContent.includes('未确认') && [...document.querySelectorAll('#switch-body .mi-pick')].every(b => b.disabled);
          check.click(); await tick(); pending.shift().reject(new Error('模拟读取失败')); await tick();
          const failed = modelSwitchUncertain && status.textContent.includes('读取失败');
          const recoveredState = structuredClone(old.state); recoveredState.settings.model = '此刻模型';
          check.click(); await tick(); pending.shift().resolve(recoveredState); await tick();
          const recovered = !modelSwitchUncertain && state.settings.model === '此刻模型' && status.textContent.includes('可能再次变化');
          return { locked, stale, uncertain, failed, recovered };
        } finally {
          api = old.api; state = old.state; modelSwitchPending = old.pending; modelSwitchUncertain = old.uncertain;
          panel.hidden = false; document.querySelector('#switch-btn').setAttribute('aria-expanded', 'true'); document.querySelector('#model-switch-feedback').hidden = true; updateSidebar(); updateSwitcher(); renderSwitchPanel();
        }
      });
      assert.deepEqual(modelSwitchSafety, { locked: true, stale: true, uncertain: true, failed: true, recovered: true }, '顶栏模型切换的异步保护失败');
      const panelFits = await page.$eval('#switch-panel', el => {
        const r = el.getBoundingClientRect();
        return r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight;
      });
      assert.ok(panelFits, '模型切换面板超出窗口');
      if (width <= 360) {
        const descriptionsFit = await page.evaluate(() => [...document.querySelectorAll('.switch-pool')].every(row => {
          const r = row.getBoundingClientRect();
          return [...row.children].filter(el => !el.hidden && el.getBoundingClientRect().width).every(el => {
            const c = el.getBoundingClientRect();
            return c.left >= r.left - 1 && c.right <= r.right + 1 && el.scrollWidth <= el.clientWidth + 1;
          });
        }));
        assert.ok(descriptionsFit, '窄屏模型切换说明被截断');
      }
      // 显式等模拟列表刷新完成，避免缓存命中或后台刷新重建正在测试的按钮。
      await page.evaluate(() => loadLibrary(false));
      await page.waitForSelector('#switch-chips [data-chip="all"]', { visible: true });
      // 模型列表异步刷新会重建按钮；在同一次页面执行中查找并点击，避免持有过期节点。
      await page.evaluate(() => document.querySelector('#switch-chips [data-chip="all"]').click());
      await page.waitForSelector('#switch-body .model-item .mi-star', { visible: true });
      const focusPreserved = await page.evaluate(() => {
        const pick = document.querySelector('#switch-body .mi-pick');
        pick.focus(); const key = [pick.dataset.provider, pick.dataset.model]; renderSwitchPanel();
        const newPick = document.activeElement;
        const model = newPick.classList.contains('mi-pick') && newPick.dataset.provider === key[0] && newPick.dataset.model === key[1];
        const chip = document.querySelector('#switch-chips [data-chip="all"]'); chip.focus(); renderSwitchPanel();
        return {model, chip: document.activeElement.dataset.chip === 'all'};
      });
      assert.deepEqual(focusPreserved, {model:true, chip:true}, '模型列表刷新时丢失键盘焦点');
      const firstStar = '#switch-body .model-item .mi-star';
      await page.focus(firstStar);
      await page.keyboard.press('Enter');
      await page.waitForFunction(() => document.querySelector('#switch-body .mi-star')?.getAttribute('aria-pressed') === 'false');
      assert.equal(favoriteRequests, 1, '收藏键盘操作没有触发');
      assert.equal(switchRequests, 0, '收藏误触发了模型切换');
      await page.focus(firstStar);
      await page.keyboard.press('Space');
      await page.waitForFunction(() => document.querySelector('#switch-body .mi-star')?.getAttribute('aria-pressed') === 'true');
      assert.equal(favoriteRequests, 2, '空格没有触发收藏');
      assert.equal(switchRequests, 0, '空格收藏误触发模型切换');
      await page.keyboard.press('Escape');
      assert.equal(await page.$eval('#switch-btn', el => el.getAttribute('aria-expanded')), 'false');
      assert.equal(await page.evaluate(() => document.activeElement.id), 'switch-btn', '关闭模型切换后焦点没有返回');
      await page.click('#switch-btn');
      // 打开面板会异步重读收藏并重建列表；等它落定后再聚焦，避免焦点落在已移除的按钮上。
      await page.evaluate(() => loadFavorites());
      await page.waitForSelector('#switch-body .model-item .mi-pick', { visible: true });
      await page.focus('#switch-body .model-item .mi-pick');
      await page.keyboard.press('Space');
      await page.waitForFunction(() => document.querySelector('#switch-panel').hidden);
      await new Promise(r => setTimeout(r, 100));
      assert.equal(switchRequests, 1, '空格没有触发选用模型');
    }
    console.log(`✓ ${width}px 字体、分类可见、扩展、技能详情、模型实测、天色、摄像头表单、声音按钮、星图、任务过程、对话历史和模型切换`);
    await page.close();
  }
} finally { await browser.close(); }
