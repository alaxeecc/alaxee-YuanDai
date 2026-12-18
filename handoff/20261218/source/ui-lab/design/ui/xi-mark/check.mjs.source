// Local, offline checks for this specimen only. No production app or account.
import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import {createRequire} from 'node:module';
import {setTimeout as wait} from 'node:timers/promises';

const puppeteer = createRequire(new URL('../../../tests/e2e/package.json', import.meta.url))('puppeteer-core');
const executablePath = process.env.EDGE_PATH || [
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
].find(existsSync);
if (!executablePath) throw new Error('请用 EDGE_PATH 指定本机浏览器。');
// Keep gradient rasterization consistent across compositor layer changes on pause.
const browser = await puppeteer.launch({executablePath, headless:true,
  args:['--disable-background-networking','--disable-sync','--no-first-run','--disable-gpu-rasterization']});
try {
  const page = await browser.newPage();
  const issues = [];
  const url = new URL('index.html', import.meta.url).href;
  page.on('pageerror', e => issues.push(e.message));
  page.on('request', r => {if (r.url() !== url && !r.url().startsWith('data:')) issues.push('非内嵌资源：'+r.url().split(':')[0]);});
  await page.setOfflineMode(true);
  const viewport = width => page.setViewport({width, height:880});
  const media = value => page.emulateMediaFeatures([{name:'prefers-reduced-motion',value}]);
  const settle = () => page.evaluate(() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(() => ok()))));
  const seek = t => page.$eval('#track',(el,value) => {el.value = value; el.dispatchEvent(new Event('input'));},t);
  const time = () => page.$eval('#track', el => el.valueAsNumber);
  async function checkMotion(mode) {
    await settle();
    const state = await page.evaluate(() => {
      const css = document.getAnimations();
      const legacy = [...document.querySelectorAll('svg[data-live]:not([data-live=mark])')];
      return {locked:[...document.querySelectorAll('#track,#again,[data-toggle]')].map(el => el.disabled),
        label:document.querySelector('.controls .play').textContent,
        css:[...new Set(css.map(a => a.playState))], smil:[...new Set(legacy.map(s => s.animationsPaused()))]};
    });
    assert.deepEqual(state, {locked:Array(4).fill(mode==='still'),label:{run:'暂停',pause:'播放',still:'已减动'}[mode],
      css:mode==='still'?[]:[mode==='run'?'running':'paused'],smil:[mode!=='run']});
  }
  async function checkFrozen(name) {
    const clocks = () => page.evaluate(() => [document.querySelector('#track').value,
      ...document.getAnimations().map(a => a.currentTime),
      ...[...document.querySelectorAll('svg')].filter(s => s.querySelector('animate,animateTransform,animateMotion')).map(s => s.getCurrentTime())]);
    const initial = await clocks();
    // Allow the browser to finish compositing the static layers before comparing pixels.
    await wait(350);
    const before = await page.screenshot({fullPage:true});
    await wait(1200);
    const after = await page.screenshot({fullPage:true});
    assert.deepEqual(await clocks(),initial, name+'：时钟未停');
    assert.ok(Buffer.from(before).equals(after), name+'：整页截图有差异');
    console.log(name+'：时钟不变，间隔 1.2 秒的整页截图一致');
  }
  await media('no-preference');
  await viewport(1330);
  await page.goto(url);
  await page.evaluate(() => document.fonts.ready);
  await checkMotion('run');
  assert.equal(await page.$eval('[data-version][aria-pressed=true]', el => el.dataset.version), 'old');
  assert.equal(await page.$eval('#hero svg', el => el.dataset.live), 'day', '应默认展示现用破晓');
  assert.deepEqual(await page.$$eval('#rooms svg', nodes => nodes.map(s => [s.clientWidth,s.clientHeight])),
    [44,44,44,44,36,36,36,36].map(n => [n,n]));
  for (const version of ['old','new']) {
    await page.click(`[data-version=${version}]`);
    for (const tone of ['night','day','morning','noon']) {
      await page.click(`.tabs [data-tone=${tone}]`);
      assert.deepEqual(await page.evaluate(() => [document.querySelector('#top').dataset.tone,
        document.querySelector('[data-version][aria-pressed=true]').dataset.version,
        document.querySelector('#hero svg').dataset.live]),[tone,version,version==='new'?'mark':tone]);
    }
  }
  await page.click('.controls .play');
  await checkMotion('pause');
  await checkFrozen('手动暂停');
  const frozen = await time();
  const resumedAt = await page.evaluate(() => performance.now());
  await page.click('.controls .play');
  await checkMotion('run');
  await wait(240);
  await page.click('.controls .play');
  await checkMotion('pause');
  const delta = (await time() - frozen + 5600) % 5600;
  const duration = await page.evaluate(() => performance.now()) - resumedAt;
  assert.ok(delta > 0 && delta <= duration + 10, '恢复后进度未前进或计入了暂停时间');
  const hero = await page.$('#hero');
  await seek(0);
  const start = await hero.screenshot();
  await seek(2580);
  assert.ok(!Buffer.from(start).equals(await hero.screenshot()),'星心没有亮起');
  await seek(5600);
  assert.equal(await time(),5600);
  assert.ok(Buffer.from(start).equals(await hero.screenshot()),'首尾帧不一致');
  await page.click('.rooms .play');
  await checkMotion('run');
  await seek(3500);
  await page.click('#again');
  await checkMotion('run');
  assert.ok(await time() < 1500, '重播没有从头开始');
  await page.evaluate(() => document.documentElement.classList.add('calm'));
  await checkMotion('still');
  await checkFrozen('页面减动');
  await page.evaluate(() => document.documentElement.classList.remove('calm'));
  await checkMotion('pause');
  await page.click('.controls .play');
  await checkMotion('run');
  await media('reduce');
  await page.waitForSelector('#track:disabled');
  await page.click('[data-version=old]');
  await checkMotion('still');
  assert.equal(await time(),0);
  await checkFrozen('系统减动');
  await media('no-preference');
  await page.waitForSelector('#track:enabled');
  await checkMotion('pause');
  await page.click('.controls .play');
  await checkMotion('run');
  await page.click('[data-version=new]');
  await seek(2120);
  for (const w of [1280,990,810,761,621,570,390,360,320]) {
    await viewport(w);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth),w);
    assert.deepEqual(await page.$$eval('header,main,nav,div,section,figure,footer,span', els => els
      .filter(el => el.clientWidth && el.scrollWidth > el.clientWidth+2).map(el => el.id || el.className)),[], String(w));
  }
  assert.deepEqual(issues,[]);
  console.log('离线通过：四时 × 两版、顶栏尺寸、首尾与重播、减动恢复、9 档宽度；无外部请求或页面异常。');
} finally {
  await browser.close();
}
