import {createRequire} from 'node:module';
import {existsSync} from 'node:fs';
import {readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {standalone} from './build.mjs';

const root = new URL('./', import.meta.url);
const local = createRequire(import.meta.url);
const paths = [import.meta.dirname, fileURLToPath(new URL('../../../tests/e2e/', root))];
const puppeteer = local(local.resolve('puppeteer-core', {paths}));
const pages = [
  {name: '源码 index.html', url: new URL('index.html', root).href, standalone: false},
  {name: '单文件 flow-portable.html', url: new URL('flow-portable.html', root).href, standalone: true},
];
const executablePath = process.env.EDGE_PATH || [
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
].find(existsSync);
if (!executablePath) throw new Error('请用 EDGE_PATH 指定本地浏览器可执行文件。');
if (await readFile(new URL('flow-portable.html', root), 'utf8') !== await standalone()) {
  throw new Error('单文件与源码不一致，请先运行 build.mjs');
}

const failures = [];
const skips = [];
let passed = 0;

function check(condition, label, detail = '') {
  if (condition) passed += 1;
  else failures.push(`${label}${detail ? ` · ${detail}` : ''}`);
}
function skip(label, detail) { skips.push(`${label}${detail ? ` · ${detail}` : ''}`); }
function same(actual, expected, label) { check(actual === expected, label, `实际 ${JSON.stringify(actual)}，期待 ${JSON.stringify(expected)}`); }
function wait(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }
async function evaluate(page, fn, ...args) { return page.evaluate(fn, ...args); }

async function media(page, scheme = 'light', motion = 'no-preference') {
  await page.emulateMediaFeatures([
    {name: 'prefers-color-scheme', value: scheme},
    {name: 'prefers-reduced-motion', value: motion},
  ]);
  // matchMedia 的 change 事件在渲染步骤送达，不与 CDP 命令同步。
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
}
async function ready(page) {
  await page.waitForSelector('.fp.reader');
  await page.evaluate(() => document.fonts?.ready);
  await wait(80);
}
async function clearDemoStorage(page) {
  await evaluate(page, () => {
    try {
      localStorage.removeItem('fp-demo:theme');
      localStorage.removeItem('fp-demo:calm');
      return true;
    } catch {
      return false;
    }
  }).catch(() => false);
}
async function fresh(page) {
  await media(page);
  await clearDemoStorage(page);
  await page.reload({waitUntil: 'load'});
  await ready(page);
  await page.select('[data-fp-theme]', 'light');
  await wait(40);
}
async function setTheme(page, theme) {
  await page.select('[data-fp-theme]', theme);
  await wait(40);
}
async function state(page) {
  return evaluate(page, () => {
    const root = document.querySelector('.fp.reader');
    return {
      scheme: root.dataset.fpScheme,
      motion: root.dataset.fpMotion,
      theme: document.querySelector('[data-fp-theme]').value,
      calm: document.querySelector('[data-fp-calm]').getAttribute('aria-checked'),
      tabs: [...document.querySelectorAll('[role=tab]')].map(tab => ({
        id: tab.id, selected: tab.getAttribute('aria-selected'), tabIndex: tab.tabIndex,
        controls: tab.getAttribute('aria-controls'),
      })),
      panels: [...document.querySelectorAll('[data-fp-panel]')].map(panel => ({
        id: panel.id, hidden: panel.hidden, labelledby: panel.getAttribute('aria-labelledby'),
      })),
    };
  });
}
async function openNotes(page) {
  await page.click('[data-fp-tab="notes"]');
  await wait(30);
}
async function closeDialogWithEscape(page) {
  await page.keyboard.press('Escape');
  await wait(30);
}

async function testStructure(page, info) {
  const s = await state(page);
  check(await page.$('.fp.reader') !== null, `${info.name} · 根节点存在`);
  check(await page.evaluate(() => Boolean(window.FlowPortable)), `${info.name} · 公共层已加载`);
  check(['light', 'dark'].includes(s.scheme), `${info.name} · 初始外观有效`, s.scheme);
  check(['full', 'reduce'].includes(s.motion), `${info.name} · 初始动效状态有效`, s.motion);
  check(await page.$('.fp-feedback') !== null, `${info.name} · feedback 托盘已追加`);
  check(s.tabs.length === 3 && s.panels.length === 3, `${info.name} · 三组标签和面板存在`);
  check(new Set(s.tabs.map(tab => tab.id)).size === 3, `${info.name} · tab id 唯一`);
  check(s.tabs.every(tab => tab.controls && s.panels.some(panel => panel.id === tab.controls && panel.labelledby === tab.id)), `${info.name} · tab 与面板正确关联`);
  check(s.tabs.filter(tab => tab.tabIndex === 0).length === 1, `${info.name} · roving tabindex 只有一个停靠点`);
  check(s.panels.filter(panel => !panel.hidden).length === 1, `${info.name} · 只有一个面板可见`);
  check(await page.evaluate(() => [...document.querySelectorAll('dialog')].every(dialog => {
    const title = dialog.querySelector('h2');
    return title && dialog.getAttribute('aria-labelledby') === title.id;
  })), `${info.name} · dialog 标题关联`);
  const image = await evaluate(page, () => {
    const img = document.querySelector('.cover img');
    return {src: img.currentSrc || img.src, width: img.naturalWidth, height: img.naturalHeight};
  });
  check(image.width === 2048 && image.height === 648, `${info.name} · 插画原尺寸可读`, `${image.width}×${image.height}`);
  if (info.standalone) check(image.src.startsWith('data:image/webp;base64,'), `${info.name} · 插画已内联`);
  else check(image.src.endsWith('/ferry.webp') || image.src.endsWith('ferry.webp'), `${info.name} · 源码引用本地插画`);
}

async function testResponsive(page, info) {
  for (const width of [1280, 1024, 961, 760, 510, 390, 375, 320]) {
    await page.setViewport({width, height: 800});
    await wait(30);
    const result = await evaluate(page, () => {
      const root = document.querySelector('.fp.reader');
      const folio = document.querySelector('.folio');
      const margin = document.querySelector('.margin');
      const selectors = ['.reader', '.desk', '.folio', '.bar', '.cover', '.prose', '.pages', '.margin', '.notes'];
      const overflow = selectors.flatMap(selector => [...document.querySelectorAll(selector)].map(el => ({
        selector, scroll: el.scrollWidth, client: el.clientWidth,
      })).filter(item => item.scroll > item.client + 1));
      return {
        document: document.documentElement.scrollWidth,
        root: root.scrollWidth,
        overflow,
        twoColumn: margin.getBoundingClientRect().top <= folio.getBoundingClientRect().top + 1,
        titleVisible: (() => { const box = document.querySelector('h1').getBoundingClientRect(); return box.width > 0 && box.height > 0; })(),
      };
    });
    check(result.document <= width + 1, `${info.name} · ${width}px 页面无横向溢出`, `${result.document}px`);
    check(result.root <= width + 1 && result.overflow.length === 0, `${info.name} · ${width}px 关键容器无横向溢出`, JSON.stringify(result.overflow));
    check(result.titleVisible, `${info.name} · ${width}px 标题可见`);
    if (width === 1280) check(result.twoColumn, `${info.name} · 1280px 保持双栏`);
    if (width === 760) check(!result.twoColumn, `${info.name} · 760px 切为单栏`);
  }
  await page.setViewport({width: 1280, height: 800});
}

async function testThemeAndMotion(page, info) {
  await fresh(page);
  const storage = await evaluate(page, () => {
    try {
      const key = '__fp_storage_probe__';
      localStorage.setItem(key, '1');
      localStorage.removeItem(key);
      return true;
    } catch { return false; }
  });
  await setTheme(page, 'dark');
  let s = await state(page);
  same(s.scheme, 'dark', `${info.name} · 选择深色`);
  same(s.theme, 'dark', `${info.name} · 主题选择保留深色`);
  await setTheme(page, 'light');
  same((await state(page)).scheme, 'light', `${info.name} · 选择浅色`);
  await setTheme(page, 'auto');
  await media(page, 'dark');
  same((await state(page)).scheme, 'dark', `${info.name} · 自动主题跟随深色系统`);
  await media(page, 'light');
  same((await state(page)).scheme, 'light', `${info.name} · 自动主题跟随浅色系统`);
  if (storage) {
    await setTheme(page, 'dark');
    await page.reload({waitUntil: 'load'}); await ready(page);
    same((await state(page)).theme, 'dark', `${info.name} · 主题可跨刷新保存`);
  } else skip(`${info.name} · 主题持久化`, 'file:// 不允许 localStorage');

  await fresh(page);
  const calm = '[data-fp-calm]';
  await page.click(calm); await wait(30);
  s = await state(page);
  same(s.motion, 'reduce', `${info.name} · 应用减动开启`);
  same(s.calm, 'true', `${info.name} · 减动开关状态同步`);
  same(await evaluate(page, () => getComputedStyle(document.querySelector('.fp-btn')).transitionDuration), '0s', `${info.name} · 减动关闭 CSS transition`);
  await page.click('[data-action=contents]'); await wait(20);
  same(await evaluate(page, () => document.querySelector('.toc').getAnimations({subtree: true}).length), 0, `${info.name} · 减动时弹窗无动画`);
  await closeDialogWithEscape(page);
  await page.click(calm); await wait(30);
  same((await state(page)).motion, 'full', `${info.name} · 应用减动关闭`);
  await page.click('[data-action=contents]'); await wait(20);
  check(await evaluate(page, () => document.querySelector('.toc').getAnimations({subtree: true}).length > 0), `${info.name} · 完整动效时弹窗有动画`);
  await closeDialogWithEscape(page);

  await fresh(page);
  await media(page, 'light', 'reduce'); await wait(40);
  s = await state(page);
  same(s.motion, 'reduce', `${info.name} · 系统减动生效`);
  same(s.calm, 'true', `${info.name} · 系统减动同步开关`);
  same(await page.$eval(calm, el => el.getAttribute('aria-disabled')), 'true', `${info.name} · 系统减动禁用手动开关`);
  const before = await evaluate(page, () => localStorage.getItem('fp-demo:calm')).catch(() => null);
  await page.click(calm); await wait(30);
  same(await evaluate(page, () => localStorage.getItem('fp-demo:calm')).catch(() => null), before, `${info.name} · 系统减动不改应用偏好`);
  await media(page, 'light', 'no-preference'); await wait(40);
  same((await state(page)).motion, 'full', `${info.name} · 系统减动解除后恢复完整动效`);
}

async function testTabs(page, info) {
  await fresh(page);
  await openNotes(page);
  await evaluate(page, () => {
    window.__fpTabEvents = [];
    document.querySelector('.reader').addEventListener('fp:tab', event => window.__fpTabEvents.push(event.detail));
  });
  await page.focus('[data-fp-tab=notes]');
  await page.keyboard.press('ArrowRight'); await wait(20);
  let s = await state(page);
  same(s.tabs.find(tab => tab.selected === 'true').id.includes('edits'), true, `${info.name} · 右键切换到修订`);
  same(await evaluate(page, () => document.activeElement.dataset.fpTab), 'edits', `${info.name} · 方向键跟随焦点`);
  await page.keyboard.press('End'); await wait(20);
  same(await evaluate(page, () => document.activeElement.dataset.fpTab), 'log', `${info.name} · End 切换到末项`);
  await page.keyboard.press('Home'); await wait(20);
  same(await evaluate(page, () => document.activeElement.dataset.fpTab), 'notes', `${info.name} · Home 切换到首项`);
  check((await evaluate(page, () => window.__fpTabEvents)).length >= 3, `${info.name} · fp:tab 事件发出`);
  check(await evaluate(page, () => {
    const tab = document.querySelector('[aria-selected=true]');
    const group = tab.closest('[role=tablist]');
    const style = getComputedStyle(group);
    return style.getPropertyValue('--fp-tab-w').trim() === `${tab.offsetWidth}px`
      && style.getPropertyValue('--fp-tab-x').trim() === `${tab.offsetLeft}px`;
  }), `${info.name} · 标签胶囊跟随实际宽度`);
}

async function testFiltersAndDetail(page, info) {
  await fresh(page);
  await openNotes(page);
  same(await page.$$eval('.note', rows => rows.length), 3, `${info.name} · 初始三条批注`);
  same(await page.$$eval('.pin', pins => pins.length), 3, `${info.name} · 初始三个正文角标`);
  same(await page.$eval('.note-count', el => el.textContent), '3 条未处理，共 3 条', `${info.name} · 初始批注计数`);
  await page.click('[data-action=filter]');
  same(await page.evaluate(() => document.activeElement.getAttribute('aria-label')), '搜索批注和原文', `${info.name} · 展开筛选后聚焦搜索`);
  await page.type('.filters input', '车铃'); await wait(20);
  same(await page.$$eval('.note', rows => rows.length), 1, `${info.name} · 搜索车铃得到一条`);
  same(await page.$eval('.note-count', el => el.textContent), '找到 1 条批注', `${info.name} · 搜索计数`);
  await page.click('.filters input'); await page.keyboard.down('Control'); await page.keyboard.press('A'); await page.keyboard.up('Control'); await page.type('.filters input', '不存在'); await wait(20);
  check(await page.$('.empty') !== null && await page.$('[data-action=reset]') !== null, `${info.name} · 无结果给出清除入口`);
  await page.click('[data-action=reset]'); await wait(20);
  same(await page.$eval('.note-count', el => el.textContent), '3 条未处理，共 3 条', `${info.name} · 清除筛选恢复列表`);

  await page.click('.note'); await wait(20);
  check(await page.$eval('.detail', dialog => dialog.open), `${info.name} · 批注详情打开`);
  same(await page.$eval('.detail h2', el => el.textContent), '批注 1', `${info.name} · 详情标题`);
  same(await page.$eval('.detail blockquote', el => el.textContent), '跳板已经收了一半', `${info.name} · 详情原文`);
  same(await page.$eval('.position', el => el.textContent), '1 / 3', `${info.name} · 详情位置`);
  check(await evaluate(page, () => document.querySelector('.detail').contains(document.activeElement)), `${info.name} · 详情内焦点`);
  await page.click('[data-action=after]'); await wait(10);
  same(await page.$eval('.position', el => el.textContent), '2 / 3', `${info.name} · 下一条详情`);
  await page.click('[data-action=before]'); await closeDialogWithEscape(page);
  same(await page.$eval('[data-action=detail][data-index="1"]', el => el === document.activeElement), true, `${info.name} · Escape 还焦到批注行`);

  await page.focus('.pin[data-index="2"]'); await page.keyboard.press('Enter'); await wait(20);
  same(await page.$eval('.detail h2', el => el.textContent), '批注 2', `${info.name} · 正文角标打开对应详情`);
  await closeDialogWithEscape(page);
  same(await page.evaluate(() => document.activeElement.classList.contains('pin')), true, `${info.name} · Escape 还焦到正文角标`);
  await page.focus('.note'); await page.keyboard.press('Enter'); await wait(20);
  await page.mouse.click(5, 5); await wait(20);
  same(await page.$eval('.detail', dialog => dialog.open), false, `${info.name} · 点击背景关闭详情`);

  await page.click('.note'); await wait(20); await page.click('[data-action=resolve]'); await wait(40);
  same(await page.$eval('.note-count', el => el.textContent), '2 条未处理，共 3 条', `${info.name} · 标为已处理后计数更新`);
  same(await page.$$eval('.pin', pins => pins.length), 2, `${info.name} · 已处理角标撤下`);
  check(await page.$eval('.note', el => el.querySelector('.finished')?.textContent === '✓' && el.getAttribute('aria-label').includes('，已处理')), `${info.name} · 已处理行有状态样式和名称`);
  same(await page.evaluate(() => document.activeElement.dataset.index), '1', `${info.name} · 处理后焦点回重建的第一行`);
  same(await page.$eval('.fp-toast [role=status]', el => el.textContent), '批注 1 已处理', `${info.name} · 处理结果有 toast`);
  await page.click('[data-fp-undo]'); await wait(40);
  same(await page.$$eval('.pin', pins => pins.length), 3, `${info.name} · 撤销恢复角标`);
  same(await page.$eval('.note-count', el => el.textContent), '3 条未处理，共 3 条', `${info.name} · 撤销恢复计数`);
  same(await page.$eval('.fp-toast [role=status]', el => el.textContent), '已撤销上一步', `${info.name} · 撤销结果有 toast`);
  await page.click('.note'); await wait(20); await page.click('[data-action=resolve]'); await wait(30);
  await page.keyboard.press('Escape'); await wait(40);
  same(await page.$eval('.note-count', el => el.textContent), '3 条未处理，共 3 条', `${info.name} · Escape 也能撤销处理`);
}

async function testCompose(page, info) {
  await fresh(page);
  await page.click('[data-action=write]'); await wait(20);
  same(await page.$$eval('[name=anchor] option', options => options.length), 4, `${info.name} · 新批注包含四个原文锚点`);
  await page.click('[type=submit]'); await wait(20);
  same(await page.$eval('.fp-alert', el => el.textContent), '还没写批注。请先写下想改的地方。', `${info.name} · 空提交说明问题`);
  same(await page.$eval('[name=note]', el => el.getAttribute('aria-invalid')), 'true', `${info.name} · 空提交标记输入框`);
  same(await page.evaluate(() => document.activeElement.name), 'note', `${info.name} · 空提交焦点留在输入框`);
  await page.type('[name=note]', '试着从这一句开始。'); await page.click('summary'); await page.click('[name=fail]'); await page.click('[type=submit]'); await wait(20);
  same(await page.$eval('.fp-alert', el => el.textContent), '这次没保存上。内容还在，请再试一次。', `${info.name} · 保存失败说明问题`);
  same(await page.$eval('[type=submit]', el => el.textContent), '再试一次', `${info.name} · 保存失败提供重试`);
  same(await page.$eval('[name=note]', el => el.value), '试着从这一句开始。', `${info.name} · 保存失败保留草稿`);
  same(await page.$eval('[name=fail]', el => el.checked), false, `${info.name} · 失败注入只消费一次`);
  check(await page.$eval('.compose', dialog => dialog.open), `${info.name} · 保存失败不关闭弹窗`);
  await page.click('[type=submit]'); await wait(50);
  same(await page.$$eval('.pin', pins => pins.length), 4, `${info.name} · 成功保存新增角标`);
  same(await page.$eval('.note-count', el => el.textContent), '4 条未处理，共 4 条', `${info.name} · 成功保存更新计数`);
  same(await page.$eval('.fp-toast [role=status]', el => el.textContent), '已记下批注 4', `${info.name} · 成功保存提示结果`);
  same(await page.evaluate(() => document.activeElement.dataset.action), 'write', `${info.name} · 保存后焦点回写批注`);
  same(await page.$eval('.history li', el => el.textContent), '写下批注 4：试着从这一句开始。', `${info.name} · 记录新增操作`);
  await page.click('[data-fp-undo]'); await wait(40);
  same(await page.$$eval('.pin', pins => pins.length), 3, `${info.name} · 撤销新增批注`);

  await fresh(page);
  await page.click('.note[data-index="2"]'); await wait(20); await page.click('[data-action=reply]'); await wait(20);
  same(await page.$eval('[name=anchor]', el => el.value), '2', `${info.name} · 回复沿用当前锚点`);
  await closeDialogWithEscape(page);
  same(await page.evaluate(() => document.activeElement.dataset.action), 'detail', `${info.name} · 回复取消还焦到原批注`);
}

async function testEditsAndHistory(page, info) {
  await fresh(page);
  await page.click('[data-fp-tab=edits]'); await wait(20);
  same(await page.$$eval('.edit', rows => rows.length), 3, `${info.name} · 三条修订存在`);
  await page.click('[data-action=accept][data-index="0"]'); await wait(40);
  check(await page.$eval('.prose', el => el.textContent.includes('跳板收了一半') && !el.textContent.includes('跳板已经收了一半')), `${info.name} · 采纳修订改正文`);
  same(await page.$$eval('.edit', rows => rows.length), 2, `${info.name} · 采纳后修订减少`);
  same(await page.$eval('.fp-toast [role=status]', el => el.textContent), '已采纳修订', `${info.name} · 采纳有 toast`);
  await page.click('[data-fp-undo]'); await wait(40);
  check(await page.$eval('.prose', el => el.textContent.includes('跳板已经收了一半')), `${info.name} · 撤销修订恢复正文`);
  same(await page.$$eval('.edit', rows => rows.length), 3, `${info.name} · 撤销修订恢复列表`);
  same(await page.evaluate(() => document.activeElement.dataset.fpTab), 'edits', `${info.name} · 撤销修订焦点回当前标签`);

  await page.click('[data-action=accept][data-index="0"]'); await wait(30); await page.click('[data-fp-tab=log]'); await wait(20);
  check(await page.$('[data-action=reverse]') !== null, `${info.name} · 记录页保留撤销入口`);
  await page.click('[data-action=reverse]'); await wait(40);
  check(await page.$eval('.history li', el => el.textContent.startsWith('已撤销：')), `${info.name} · 记录页保留撤销痕迹`);
}

async function testNavigationAndExport(page, info) {
  await fresh(page);
  await page.click('[data-action=contents]'); await wait(20);
  same(await page.$$eval('.toc nav button', buttons => buttons.length), 3, `${info.name} · 目录三篇可选`);
  same(await page.$eval('.toc nav [aria-current=true]', el => el.textContent), '第二篇　末班渡船', `${info.name} · 目录标记当前篇`);
  await closeDialogWithEscape(page);
  same(await page.evaluate(() => document.activeElement.dataset.action), 'contents', `${info.name} · 目录取消还焦入口`);
  await page.click('[data-action=contents]'); await page.click('.toc nav button:first-child'); await wait(50);
  same(await page.$eval('h1', el => el.textContent), '旧船票', `${info.name} · 目录切到第一篇`);
  same(await page.$eval('.page-index', el => el.textContent), '1 / 3', `${info.name} · 第一篇页码`);
  same(await page.$eval('[data-action=prev]', el => el.disabled), true, `${info.name} · 第一篇禁用上一页`);
  same(await page.$$eval('.pin', pins => pins.length), 2, `${info.name} · 第一篇批注数量`);
  same(await page.evaluate(() => document.activeElement.tagName), 'H1', `${info.name} · 翻篇后焦点回标题`);
  await page.click('[data-action=next]'); await page.click('[data-action=next]'); await wait(50);
  same(await page.$eval('h1', el => el.textContent), '沿江早市', `${info.name} · 翻到最后一篇`);
  same(await page.$eval('.page-index', el => el.textContent), '3 / 3', `${info.name} · 最后一篇页码`);
  same(await page.$eval('[data-action=next]', el => el.disabled), true, `${info.name} · 最后一篇禁用下一页`);

  await page.click('[data-action=export]'); await wait(30);
  const exported = await evaluate(page, async () => ({
    click: window.__fpCheck.clicks.at(-1),
    // Blob.text() 默认会剥掉 BOM；这里要同时验证 BOM 和正文。
    text: new TextDecoder('utf-8', {ignoreBOM: true}).decode(await window.__fpCheck.blobs.at(-1)?.blob.arrayBuffer()),
  }));
  same(exported.click?.download, '江岸手记.txt', `${info.name} · 导出文件名`);
  check(exported.text?.startsWith('\uFEFF江岸手记') && ['旧船票', '末班渡船', '沿江早市'].every(title => exported.text.includes(title)) && exported.text.includes('批注'), `${info.name} · 导出包含三篇正文与批注`);
}

async function testUndoTiming(page, info) {
  await fresh(page);
  await page.click('.note');
  await page.click('[data-action=resolve]');
  const undo = '[data-fp-undo]';
  const ticker = () => page.$eval('.fp-ring circle', circle => circle.getAnimations()[0]?.playState ?? 'none');
  await page.hover(undo);
  await wait(5250); // 超过整个撤销窗口，不能只验证指示环的画面停住。
  check(await page.$eval(undo, el => !el.hidden) && await ticker() === 'paused', `${info.name} · 悬停超过五秒仍可撤销`);
  await page.focus(undo);
  await page.mouse.move(2, 2);
  await wait(50);
  same(await ticker(), 'paused', `${info.name} · 指针离开但焦点仍在时保持暂停`);
  await page.focus('[data-action=contents]');
  await wait(60);
  same(await ticker(), 'running', `${info.name} · 焦点离开后继续计时`);
  await page.click('[data-action=contents]');
  await wait(50);
  same(await ticker(), 'paused', `${info.name} · 模态打开时暂停`);
  await closeDialogWithEscape(page);
  same(await ticker(), 'running', `${info.name} · 关闭模态仅恢复计时，不误撤销`);
  const elapsed = () => page.$eval('.fp-ring circle', circle => circle.getAnimations()[0]?.currentTime);
  const before = await elapsed();
  await media(page, 'light', 'reduce');
  same(await ticker(), 'none', `${info.name} · 中途减动取消计时环动画`);
  check(await page.$eval(undo, el => !el.hidden && !el.querySelector('svg').getClientRects().length), `${info.name} · 减动隐藏计时环但保留撤销`);
  await wait(300);
  await media(page);
  same(await ticker(), 'running', `${info.name} · 解除减动后计时环继续走`);
  check(await elapsed() >= before + 240, `${info.name} · 恢复的计时环计入减动期间经过的时间`);
  await page.hover(undo);
  await media(page, 'light', 'reduce');
  await media(page);
  same(await ticker(), 'paused', `${info.name} · 悬停时切换减动不会提前恢复计时`);
  await page.mouse.move(2, 2);
  await page.waitForFunction(() => document.querySelector('[data-fp-undo]').hidden, {timeout: 6200});
  await page.click('[data-fp-tab=log]');
  await page.click('[data-action=reverse]');
  same(await page.$$eval('.pin', pins => pins.length), 3, `${info.name} · 超时后仍可在记录页恢复`);
}

async function testCoreIsolation(page, info) {
  await fresh(page);
  await page.mouse.move(2, 2);
  const result = await evaluate(page, async () => {
    const second = document.createElement('div');
    second.className = 'fp'; second.tabIndex = 0;
    second.innerHTML = `<div role="tablist"><button role="tab" data-fp-tab="one" aria-selected="true">一</button><button role="tab" data-fp-tab="two">二</button></div><section data-fp-panel="one"></section><section data-fp-panel="two" hidden></section>`;
    document.body.append(second);
    const values = new Map();
    const storage = {getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, String(value))};
    const api = FlowPortable.mount(second, {storage, key: 'second'});
    const sameApi = FlowPortable.mount(second, {storage, key: 'ignored'});
    let badType = false;
    try { FlowPortable.mount(document.createElement('div')); } catch (error) { badType = error instanceof TypeError; }
    const firstTab = document.querySelector('.reader [role=tab]');
    const secondTab = second.querySelector('[role=tab]');
    const prefixesDifferent = firstTab.id.split('tab-')[0] !== secondTab.id.split('tab-')[0];
    api.activate('two');
    const independent = document.querySelector('.reader [aria-selected=true]').dataset.fpTab === 'notes';
    let reversed = 0;
    api.notice('已保存', () => { reversed += 1; });
    const undoVisible = !second.querySelector('[data-fp-undo]').hidden;
    second.focus();
    second.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true, cancelable: true}));
    const escaped = reversed === 1 && second.querySelector('[role=status]').textContent === '';
    api.notice('普通提示');
    const ordinaryVisible = second.querySelector('[data-fp-undo]').hidden;
    await new Promise(resolve => setTimeout(resolve, 3050));
    const timedOut = second.querySelector('[role=status]').textContent === '';
    const trigger = document.createElement('button'); trigger.type = 'button'; trigger.textContent = '触发器'; second.append(trigger);
    const dialog = document.createElement('dialog'); dialog.innerHTML = '<h2>临时对话框</h2>'; second.append(dialog);
    trigger.focus(); api.open(dialog, trigger); const opened = dialog.open;
    api.close(); const restored = document.activeElement === trigger;
    const host = trigger.animate([{opacity: 0.9}, {opacity: 1}], 5000);
    api.notice('旧提示', () => { reversed += 1; });
    const oldRing = second.querySelector('circle').getAnimations()[0];
    api.open(dialog, trigger);
    api.unmount(); api.unmount();
    const removed = api.signal.aborted && !second.querySelector('.fp-feedback') && !dialog.open && oldRing.playState === 'idle';
    const hostIntact = host.playState !== 'idle';
    host.cancel();
    const remount = FlowPortable.mount(second, {storage, key: 'second-again'});
    let count = 0;
    second.addEventListener('fp:tab', () => count++, {signal: remount.signal});
    secondTab.click();
    api.activate('two'); api.notice('迟到的结果'); api.open(dialog);
    const remounted = second.querySelectorAll('.fp-feedback').length === 1 && count === 1 &&
      secondTab.getAttribute('aria-selected') === 'true' && !dialog.open && !second.querySelector('[role=status]').textContent && reversed === 1;
    FlowPortable.unmount(second);
    second.remove();
    return {sameApi: api === sameApi, badType, prefixesDifferent, independent, undoVisible, escaped, ordinaryVisible, timedOut, opened, restored, removed, remounted, hostIntact};
  });
  check(result.sameApi, `${info.name} · 多次 mount 返回同一实例`);
  check(result.badType, `${info.name} · 非 .fp 根节点被拒绝`);
  check(result.prefixesDifferent && result.independent, `${info.name} · 多根标签互不干扰`);
  check(result.undoVisible && result.escaped, `${info.name} · 公共撤销提示支持 Escape`);
  check(result.ordinaryVisible, `${info.name} · 普通提示不显示撤销按钮`);
  check(result.timedOut, `${info.name} · 普通提示约 2.8 秒自动消失`);
  check(result.opened && result.restored, `${info.name} · 公共弹窗打开并还原焦点`);
  check(result.removed, `${info.name} · 带弹窗与提示卸载时清掉计时环并关闭对话框`);
  check(result.remounted, `${info.name} · 重新挂载无重复事件，旧实例不再响应`);
  check(result.hostIntact, `${info.name} · 卸载不取消宿主自己的动画`);
}

// 用真实的 HTML 导航测试起步页：不能沿用其他文档的编码、脚本或「折页」的页脚留白。
async function testGuide(page) {
  const guide = await readFile(new URL('README.md', root), 'utf8');
  const snippet = guide.match(/^```html\r?\n([\s\S]*?)^```\s*$/m)?.[1];
  const proof = new URL('proof.html', root);
  const normalize = text => text?.replaceAll('\r\n', '\n').trim();
  check(normalize(snippet) === normalize(await readFile(proof, 'utf8')), '接入示例 · 文档与实际起步页一致');
  await page.setViewport({width: 320, height: 680});
  await page.goto(proof.href, {waitUntil: 'load'});
  await page.waitForSelector('#proof .fp-feedback', {timeout: 3000});
  await page.evaluate(() => document.fonts.ready);
  const finish = '[data-fp-panel=todo] button', restore = '[data-fp-panel=done] button';
  const selected = () => page.$eval('[role=tab][aria-selected=true]', tab => tab.dataset.fpTab);
  const reachable = selector => page.$eval(selector, button => {
    const b = button.getBoundingClientRect(), toast = document.querySelector('.fp-toast').getBoundingClientRect();
    return b.bottom <= toast.top && toast.bottom <= innerHeight &&
      button.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2));
  });
  await page.click(finish);
  same(await selected(), 'done', '接入示例 · 标为完成后切到已完成');
  same(await page.evaluate(() => document.characterSet), 'UTF-8', '接入示例 · UTF-8 文档');
  same(await page.$eval('[data-fp-undo]', b => b.innerText.trim()), '撤销', '接入示例 · 外部脚本生成的撤销文字正常');
  check(await reachable(restore), '接入示例 · 320px 下撤销提示不遮住恢复按钮');
  await page.click(restore);
  same(await selected(), 'todo', '接入示例 · 鼠标能直接点恢复到待办');
  check(await reachable(finish), '接入示例 · 普通提示不遮住完成按钮');
  await page.click(finish);
  await page.keyboard.press('Escape');
  same(await selected(), 'todo', '接入示例 · Esc 撤销后回待办');
  await page.click(finish);
  await page.click('[data-fp-undo]');
  same(await selected(), 'todo', '接入示例 · 也能点击提示条撤销');
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
    document.documentElement.scrollHeight <= innerHeight), '接入示例 · 短页面没有多余滚动');
}

async function runVariant(info) {
  const browserPage = await browser.newPage();
  const runtime = {errors: [], requests: [], clicks: [], blobs: []};
  browserPage.on('pageerror', error => runtime.errors.push(`pageerror: ${error.message}`));
  browserPage.on('console', message => { if (message.type() === 'error') runtime.errors.push(`console: ${message.text()}`); });
  browserPage.on('request', request => { if (/^https?:/i.test(request.url())) runtime.requests.push(`${request.method()} ${request.url()}`); });
  await browserPage.evaluateOnNewDocument(() => {
    window.__fpCheck = {clicks: [], blobs: []};
    const create = URL.createObjectURL.bind(URL);
    URL.createObjectURL = blob => {
      const href = create(blob);
      window.__fpCheck.blobs.push({href, blob});
      return href;
    };
    HTMLAnchorElement.prototype.click = function() {
      window.__fpCheck.clicks.push({download: this.download, href: this.href});
    };
  });
  try {
    await media(browserPage);
    await browserPage.setOfflineMode(true);
    await browserPage.setViewport({width: 1280, height: 800});
    await browserPage.goto(info.url, {waitUntil: 'load'});
    await ready(browserPage);
    await clearDemoStorage(browserPage);
    await browserPage.reload({waitUntil: 'load'});
    await ready(browserPage);
    await setTheme(browserPage, 'light');
    await testStructure(browserPage, info);
    await testResponsive(browserPage, info);
    await testThemeAndMotion(browserPage, info);
    await testTabs(browserPage, info);
    await testFiltersAndDetail(browserPage, info);
    await testCompose(browserPage, info);
    await testEditsAndHistory(browserPage, info);
    await testNavigationAndExport(browserPage, info);
    await testCoreIsolation(browserPage, info);
    await testUndoTiming(browserPage, info);
    if (!info.standalone) await testGuide(browserPage);
  } catch (error) {
    failures.push(`${info.name} · 验收脚本中断 · ${error.stack || error}`);
  } finally {
    check(runtime.errors.length === 0, `${info.name} · 无 pageerror / console.error`, runtime.errors.join(' | '));
    check(runtime.requests.length === 0, `${info.name} · 无外部 HTTP 请求`, runtime.requests.join(' | '));
    await browserPage.close();
  }
}

const browser = await puppeteer.launch({
  executablePath,
  headless: true,
  args: ['--disable-background-networking', '--no-first-run', '--disable-sync'],
});
try {
  for (const info of pages) await runVariant(info);
} finally {
  await browser.close();
}

for (const line of skips) console.log(`SKIP ${line}`);
for (const line of failures) console.error(`FAIL ${line}`);
console.log(`flow-portable check: ${passed} passed, ${failures.length} failed, ${skips.length} skipped`);
if (failures.length) process.exitCode = 1;
