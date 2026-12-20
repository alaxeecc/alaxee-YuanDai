// File-only check: reference drawing, synthetic samples and an in-memory clipboard stub.
import assert from 'node:assert/strict';
import {mkdtemp, readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {local, paint, plate, withBrowser} from './plate.mjs';

const out = local('../../../tmp_star_sea/');
const shots = process.argv.includes('--shots') && await mkdtemp(fileURLToPath(new URL('proof-', out)));
const prompt = (await readFile(new URL('Reading-8x3.txt', out), 'utf8')).replaceAll('\r\n', '\n').trim();
const sizes = [[1440,900], [1024,768], [768,1024], [375,812], [320,640]];

async function layout(page, view, save) {
  for (const [width, height] of sizes) {
    await page.setViewport({width, height});
    const errors = await page.evaluate(mode => {
      const faults = [], visible = [...document.querySelectorAll('#stage canvas:not([hidden])')];
      if (document.documentElement.scrollWidth > innerWidth) faults.push('page overflow');
      if (visible.map(el => el.id).join() !== (mode === 'pair' ? 'left,right' : mode)) faults.push('aperture');
      if (document.querySelector('[data-view][aria-pressed="true"]').dataset.view !== mode) faults.push('toggle');
      for (const c of visible) {
        const r = c.getBoundingClientRect();
        if (!r.width || Math.abs(r.height - r.width*c.height/c.width) > 1) faults.push(c.id + ' ratio');
      }
      for (const el of document.querySelectorAll('main button, main a, select')) {
        if (!el.hidden && el.scrollWidth > el.clientWidth+1) faults.push(el.textContent + ' overflow');
      }
      return faults;
    }, view);
    assert.deepEqual(errors, [], `${view} ${width}: ${errors.join()}`);
    if (save && [1440,375].includes(width)) {
      await page.screenshot({path: join(shots, `${view}-${width}.png`), fullPage: true});
    }
  }
  await page.setViewport({width: 1440, height: 900});
}

async function pixels(page) {
  // Only read the self-contained file's canvases; keep file: isolation intact.
  const result = await page.evaluate(() => {
    const ctx = id => document.getElementById(id).getContext('2d');
    let changes = 0, min = 255, max = 0;
    for (const [side, x] of [['left',64], ['right',608]]) {
      const a = ctx('wide').getImageData(x,0,1280,720).data;
      const b = ctx(side).getImageData(0,0,1280,720).data;
      for (let i = 0; i < b.length; i++) {
        if (a[i] !== b[i]) changes++;
        if (i%4 === 0) { min = Math.min(min,b[i]); max = Math.max(max,b[i]); }
      }
    }
    return {changes, range: max - min};
  });
  assert.ok(result.range > 100, 'empty plate');
  assert.equal(result.changes, 0, 'aperture has moved or flipped');
}

async function sample(page, width, height, type) {
  await page.evaluate(async (w,h,mime) => {
    const c = document.createElement('canvas');
    c.width = w; c.height = h;
    const ctx = c.getContext('2d');
    ctx.fillStyle = '#1859d4'; ctx.fillRect(0,0,w,h);
    ctx.fillStyle = '#e89b12'; ctx.fillRect(0,0,w,h/5);
    ctx.fillStyle = '#f0f2f3'; ctx.fillRect(w/3,h/3,w/3,h/3);
    const blob = w ? await new Promise(resolve => c.toBlob(resolve, mime)) : new Blob(['invalid']);
    const list = new DataTransfer();
    list.items.add(new File([blob], 'sample', {type:mime}));
    const input = document.getElementById('file');
    input.files = list.files;
    input.dispatchEvent(new Event('change'));
  }, width, height, type);
  await page.waitForSelector('#pick:enabled');
}

async function check(browser, url, standalone) {
  const page = await browser.newPage(), issues = [];
  page.setDefaultTimeout(12000);
  page.on('pageerror', err => issues.push(err.message));
  page.on('console', msg => { if (msg.type() === 'error') issues.push(msg.text().slice(0, 160)); });
  page.on('requestfailed', req => issues.push(req.failure().errorText));
  page.on('request', req => {
    const u = req.url();
    if (!u.startsWith('data:') && (standalone ? u !== url.href : !u.startsWith('file:'))) {
      issues.push('Unexpected request: ' + req.resourceType());
    }
  });
  await page.setOfflineMode(true);
  await page.evaluateOnNewDocument(() => {
    Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => { window.copied = text; }}});
  });
  await page.goto(url.href);
  await page.waitForSelector('body[data-ready="yes"]');
  await page.evaluate(() => document.fonts.ready);
  assert.deepEqual(issues, []);
  const text = id => page.$eval('#' + id, el => el.textContent);
  const mode = view => page.click(`[data-view="${view}"]`);
  assert.equal(await text('cut'), '1920 × 720');
  const save = await page.$eval('#save', el => [el.href === document.getElementById('reference').src, el.download]);
  assert.deepEqual(save, [true, 'reading-8x3.png']);
  await layout(page, 'wide', standalone && shots);
  await mode('pair');
  if (standalone) await pixels(page);
  await page.click('#guide');
  assert.match(await text('hint'), /虚线框/);
  await layout(page, 'pair', standalone && shots);
  for (const side of ['left', 'right']) {
    await mode(side);
    await layout(page, side, false);
  }
  await mode('wide');
  assert.match(await text('hint'), /丝带/);
  await page.click('#guide');
  for (const [value, ratio] of [['normal','16:9'], ['cinema','21:9'], ['wide','8:3']]) {
    await page.select('#ratio', value);
    await page.click('#copy');
    const actual = await page.evaluate(() => window.copied);
    assert.ok(actual.includes(ratio) && actual.includes('不翻页'));
    // Map the written targets back into the 720px plate after a centred crop.
    const [rw,rh] = ratio.split(':').map(Number);
    const windowHeight = rw/rh * 3/8;
    const project = percent => (percent/100 - (1-windowHeight)/2) * 720/windowHeight;
    const top = project(Number(actual.match(/发顶在画高约 (\d+)%/)[1]));
    const ribbon = project(Number(actual.match(/红丝带末端(?:在画高)?约 (\d+)%/)[1]));
    assert.ok(Math.abs(top-80) < 6 && Math.abs(ribbon-590) < 6, `${ratio}: ${top}, ${ribbon}`);
    if (value === 'wide') assert.equal(actual, prompt);
  }
  await page.evaluate(() => { navigator.clipboard.writeText = () => { throw new Error('denied'); }; });
  await page.click('#copy');
  assert.equal(await page.evaluate(() => getSelection().toString().replace(/\s+/g,'')), prompt.replace(/\s+/g,''));

  await (await page.$('#file')).uploadFile(fileURLToPath(plate));
  await page.waitForSelector('#reset:not([hidden])');
  assert.equal(await text('source'), '本机样片');
  assert.match(await text('detailNote'), /不自动识别/);
  if (standalone) await pixels(page);
  await sample(page, 1920, 1080, 'image/png');
  assert.match(await text('cut'), /取 1920 × 720，左 0、上 180 px/);
  await page.focus('#pan');
  await page.keyboard.press('End');
  assert.match(await text('cut'), /上 360 px/);
  if (standalone) {
    const rgb = await page.$eval('#wide', el => [...el.getContext('2d').getImageData(5,5,1,1).data]);
    assert.deepEqual(rgb, [24,89,212,255]);
    await pixels(page);
  }
  await page.click('#centre');
  assert.match(await text('cut'), /上 180 px/);
  await page.setViewport({width:375,height:812});
  await page.click('#zoom');
  await page.waitForSelector('dialog[open]');
  assert.equal(await text('original-title'), '原图　1920 × 1080');
  const offset = () => page.$eval('#scroll', el => [el.scrollLeft, el.scrollTop]);
  const eyes = await offset();
  await page.click('#handSpot');
  const hands = await offset();
  assert.ok(hands[0] < eyes[0] && hands[1] > eyes[1]);
  await page.keyboard.press('Escape');
  await page.waitForSelector('dialog:not([open])');
  await sample(page, 1680, 720, 'image/jpeg');
  assert.match(await text('cut'), /取 1680 × 630，左 0、上 45 px.*放大/);
  await sample(page, 2400, 720, 'image/webp');
  assert.match(await text('cut'), /取 1920 × 720，左 240、上 0 px/);
  assert.equal(await text('axis'), '左右取景');
  await page.focus('#pan');
  await page.keyboard.press('Home');
  assert.match(await text('cut'), /左 0、上 0 px/);
  for (const [w,h,type,warning] of [[0,0,'image/png',/未能打开/], [0,0,'text/plain',/未能打开/],
                                  [8193,2,'image/png',/图片过大/]]) {
    await sample(page, w, h, type);
    assert.equal(await page.$eval('#error', el => el.hidden), false);
    assert.match(await text('error'), warning);
    assert.match(await text('cut'), /2400 × 720.*左 0、上 0 px/);
  }
  await page.click('#reset');
  assert.equal(await text('source'), '构图示意');
  assert.match(await text('detailNote'), /示意图/);
  assert.equal(await page.$eval('#error', el => el.hidden), true);
  assert.equal(await text('cut'), '1920 × 720');
  assert.deepEqual(issues, []);
  await page.close();
  console.log(`PASS ${standalone ? 'standalone + both pixel crops' : 'source'}: offline, 4 views x 5 widths, guides, 3 prompts + copy fallback, local files, pan, 1:1, reset, no external requests or page errors.`);
}

await withBrowser(async browser => {
  const png = await paint(browser);
  assert.ok(png.equals(await readFile(plate)), 'Reference differs from master shot 01 in this browser');
  console.log('PASS master shot 01: camera, small shade, envelopes, PNG byte match.');
  await check(browser, local('index.html'), false);
  await check(browser, new URL('Yuandai-Rain-01.html', out), true);
  if (shots) console.log(shots);
});
