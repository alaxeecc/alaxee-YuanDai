// Check both the local design source and the self-contained edition without a server.
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const require=createRequire(new URL('../../../tests/e2e/package.json',import.meta.url));
const puppeteer=require('puppeteer-core');
const browser=await puppeteer.launch({headless:true,executablePath:process.env.CHROME_PATH||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
const issues=[];
try{
  const page=await browser.newPage();
  page.setDefaultTimeout(12000);await page.setOfflineMode(true);
  page.on('request',r=>{if(/^https?:/.test(r.url()))issues.push('external resource');});
  page.on('requestfailed',r=>issues.push(r.failure().errorText));
  page.on('console',m=>{if(m.type()==='error')issues.push(m.text().slice(0,180));});
  page.on('pageerror',e=>issues.push(e.message));
  await page.setViewport({width:1440,height:875});
  await page.goto(process.argv[2]?pathToFileURL(process.argv[2]).href:new URL('index.html',import.meta.url).href);
  await page.waitForSelector('body[data-ready]');assert.deepEqual(issues,[]);
  const click=s=>page.click(s), key=k=>page.keyboard.press(k);
  const text=s=>page.$eval(s,n=>n.innerText);
  assert(await page.evaluate(()=>boards.length===12&&boards[0].start===0&&boards.at(-1).end===45&&boards.every((b,j)=>b.end>b.start&&(!j||boards[j-1].end===b.start))));
  assert.equal((await page.$$('#strip button')).length,12);
  const results=[];
  for(let i=0;i<12;i++){
    if(i)await key('ArrowRight');
    // file:// does not permit reading a canvas containing adjacent image files.
    // Measure the displayed page instead of relaxing that security boundary.
    const shot=await page.screenshot({encoding:'base64',fullPage:true});
    const result=await page.evaluate(async ({i,shot})=>{
      const frame=document.querySelector('#frame'),thumb=document.querySelectorAll('#strip canvas')[i];
      const image=new Image();image.src='data:image/png;base64,'+shot;await image.decode();
      const samples=[frame,thumb].map(el=>{
        const r=el.getBoundingClientRect(),pad=parseFloat(getComputedStyle(el).borderLeftWidth);
        const tmp=new OffscreenCanvas(128,72),ctx=tmp.getContext('2d');
        ctx.imageSmoothingQuality='high';
        ctx.drawImage(image,r.x+pad+scrollX,r.y+pad+scrollY,r.width-2*pad,r.height-2*pad,0,0,128,72);
        return ctx.getImageData(0,0,128,72).data;
      });
      let err=0,n=0;
      for(let y=8;y<72;y++)for(let x=0;x<128;x++){
        const at=4*(y*128+x);for(let ch=0;ch<3;ch++){err+=Math.abs(samples[0][at+ch]-samples[1][at+ch]);n++;}
      }
      let hash=2166136261;
      for(const b of samples[0].subarray(128*8*4))hash=Math.imul(hash^b,16777619);
      return {err:err/n,hash,transform:frame.getContext('2d').getTransform().isIdentity,
        current:document.querySelector('[aria-current=step]').title===boards[i].title&&document.querySelector('#title').innerText===boards[i].title};
    },{i,shot});
    assert(result.current&&result.transform);assert(result.err<12,'mismatched thumbnail '+i+': '+result.err);results.push(result);
    if([5,6,10].includes(i)){
      await click('#opposite');assert.match(await text('#cue'),/右停靠/);
      await click('#guide');assert(await page.$eval('#guides',n=>n.classList.contains('right')&&!n.hidden));
      await click('#opposite');assert(await page.$eval('#guides',n=>!n.classList.contains('right')));await click('#guide');
    }
  }
  assert.equal(new Set(results.map(x=>x.hash)).size,12);assert(await page.$eval('#next',n=>n.disabled));
  await click('#all');await click('#strip button:nth-child(4)');assert.match(await text('#title'),/没发出/);
  await key('End');assert.match(await text('#title'),/接着读/);await key('Home');assert(await page.$eval('#prev',n=>n.disabled));
  for(const width of [1024,768,375,320]){
    await page.setViewport({width,height:812});
    for(const i of [0,6,7,9,10,11]){
      await click(`#strip button:nth-child(${i+1})`);
      assert(await page.evaluate(()=>{
        const stage=document.querySelector('.stage').getBoundingClientRect(),next=document.querySelector('.turn').getBoundingClientRect();
        return document.documentElement.scrollWidth<=innerWidth&&Math.abs(stage.width/stage.height-16/9)<.02&&next.top>=stage.bottom;
      }),`width ${width}, frame ${i}`);
    }
    await click('#all');assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await key('Escape');
  }
  assert.deepEqual(issues,[]);
  console.log('PASS offline 12 contiguous beats / 45 s, distinct illustrations, thumbnail alignment, 3 alternative layouts, keyboard, overview, 1440–320px; max thumbnail RGB difference',Math.max(...results.map(r=>r.err)).toFixed(2));
}finally{await browser.close();}
