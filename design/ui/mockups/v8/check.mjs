// 在 tests/e2e 装好依赖后：node design/ui/mockups/v8/check.mjs（可用 CHROME_PATH 指定浏览器）
import {createRequire} from 'node:module';
import assert from 'node:assert/strict';
const require = createRequire(new URL('../../../../tests/e2e/package.json',import.meta.url));
const puppeteer = require('puppeteer-core');
const executablePath = process.env.CHROME_PATH || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const browser = await puppeteer.launch({executablePath,headless:true});
const page = await browser.newPage(), errors = [];
page.on('pageerror',e => errors.push(e.message));
page.on('console',m => { if (m.type()==='error') errors.push(m.text().slice(0,200)); });
page.on('request',r => { if (/^https?:/.test(r.url())) errors.push('离线稿请求了外部资源'); });
const url = new URL('./index.html',import.meta.url);
const click = selector => page.click(selector);
const settle = () => page.evaluate(async () => {
  const transitions = document.getAnimations().filter(a => isFinite(a.effect.getTiming().iterations));
  await Promise.allSettled(transitions.map(a=>a.finished));
});
try {
  await page.setViewport({width:1376,height:850});
  await page.goto(url.href);
  await page.waitForSelector('#intro',{hidden:true});
  assert(await page.evaluate(() => document.querySelector('#brand-icon').naturalWidth>0));
  for (const name of ['dew','dawn','gravity']) {
    await click('#lab-toggle'); await settle(); await click(`[data-motion=${name}]:is(button)`);
    const frames = await page.evaluate(async () => {
      const t = performance.now(), samples = [];
      while (performance.now()-t < 670) {
        await new Promise(requestAnimationFrame);
        const path = document.querySelector('.rim path');
        samples.push([path.getBBox().width,path.getBBox().height,+getComputedStyle(document.querySelector('#composer')).opacity]);
      }
      return samples;
    });
    console.log(name,frames.length,'frames',frames[0],frames.at(-1));
    assert(frames.some(([w,h])=>w<550 && h<50),name+' 缺少过渡帧');
    assert(frames.at(-1)[0]>560 && frames.at(-1)[2]===1,name+' 展开不完整');
  }
  await click('#composer textarea'); await page.keyboard.type('draft');
  await click('[data-go=letter]'); await settle();
  assert.equal(await page.$eval('#letter textarea',e=>e.value),'draft');
  assert.equal(await page.$eval('#quiet',e=>e.getClientRects().length),0);
  await click('#letter .send'); await page.waitForSelector('.pending',{hidden:true});
  await click('#side'); await settle();
  assert.equal(await page.$eval('#dock',e=>innerWidth-e.getBoundingClientRect().right),16);
  await click('[data-go=sea]'); await page.waitForSelector('#sea-back',{visible:true});
  await click('#sea-back'); await settle();
  assert.equal(await page.$eval('body',e=>e.dataset.view),'letter');
  await click('#letter .call'); await page.waitForFunction(()=>document.querySelector('#vl-canvas').width>300);
  await click('#vl-hang'); await settle();
  for (const width of [1376,820,390,320]) {
    await page.setViewport({width,height:width<400?740:850});
    const faults = await page.evaluate(async () => {
      const issues = [], $ = s=>document.querySelector(s);
      for (const dest of ['letter','work','self','set']) {
        $(`[data-go=${dest}]`).click();
        if (document.body.dataset.view !== dest) issues.push('未切换到'+dest);
        const scroll = $('.pane:not([hidden]).scroll,.pane:not([hidden]) .scroll');
        if (scroll.scrollWidth>scroll.clientWidth+1 || !scroll.clientWidth) issues.push(dest+' 横向溢出');
      }
      for (const b of document.querySelectorAll('#set-nav button')) {
        b.click();
        await Promise.allSettled($('#set-nav i').getAnimations().map(a=>a.finished));
        const a = $('#set-nav i').getBoundingClientRect(), r = b.getBoundingClientRect();
        if (Math.abs(a.left+10-r.left-r.width/2)>1 || Math.abs(a.bottom-r.bottom)>1) issues.push(b.textContent+' 标记错位');
        if ($('#settings').scrollWidth>$('#settings').clientWidth+1) issues.push(b.textContent+' 设置溢出');
      }
      for (const b of document.querySelectorAll('#p-period [data-p]:not([data-p=auto])')) {
        b.click(); await $('#brand-icon').decode();
        if (document.documentElement.dataset.p!==b.dataset.p) issues.push('主题未生效');
      }
      $('#close').click();
      return issues;
    });
    assert.deepEqual(faults,[],`${width}: ${faults}`); console.log(width,'ok');
  }
  assert.deepEqual(errors,[]);
} finally { await browser.close(); }
