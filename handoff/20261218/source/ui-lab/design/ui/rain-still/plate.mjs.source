// Reuse the approved *drawing coordinates*, never the review page chrome.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFile, writeFile} from 'node:fs/promises';
import {pathToFileURL} from 'node:url';

const require = createRequire(new URL('../../../tests/e2e/package.json', import.meta.url));
export const local = path => new URL(path, import.meta.url);
export const plate = local('reading-8x3.png');

export async function withBrowser(run) {
  const browser = await require('puppeteer-core').launch({headless: true,
    executablePath: process.env.CHROME_PATH || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
  try { await run(browser); } finally { await browser.close(); }
}

export async function paint(browser) {
  const page = await browser.newPage();
  await page.setOfflineMode(true);
  await page.goto(local('../rain-master/index.html').href);
  await page.waitForSelector('body[data-ready="yes"]', {timeout: 15000});
  // A file: texture would taint the canvas. Keep browser origin checks intact.
  const texture = await readFile(local('../rain-story/grain.png'));
  const encoded = await page.evaluate(async base64 => {
    const grain = new Image();
    grain.src = 'data:image/png;base64,' + base64;
    await grain.decode();
    const source = document.createElement('canvas');
    source.width = 2880;
    source.height = 1080;
    Shot.paint(source, 0, 'small', grain);
    const output = document.createElement('canvas');
    output.width = 1920;
    output.height = 720;
    const ctx = output.getContext('2d');
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(source, 0, 0, output.width, output.height);
    return {png: output.toDataURL('image/png').split(',')[1], start: Shot.start, boxes: Shot.boxes,
      limits: ['left','right'].map(side => Shot.limits(side,'small'))};
  }, texture.toString('base64'));
  await page.close();
  assert.deepEqual(encoded.start, {left:64, right:608});
  assert.deepEqual(encoded.boxes, [[748,38,392,368], [610,337,425,270]]);
  assert.deepEqual(encoded.limits.map(l => [l.panel,l.action,l.input,l.shade,l.top]),
    [[568,42,18,489,91],[712,116,18,24,91]]);
  return Buffer.from(encoded.png, 'base64');
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  await withBrowser(async browser => {
    const png = await paint(browser);
    await writeFile(plate, png, {flag: 'wx'});
    console.log('reading-8x3.png · 1920 × 720 ·', png.length, 'bytes');
  });
}
