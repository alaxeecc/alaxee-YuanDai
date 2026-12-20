// Standalone, offline regression for the lighting study. No production app or memory calls.
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
const require=createRequire(new URL('../../../tests/e2e/package.json',import.meta.url));
const pup=require('puppeteer-core');
const browser=await pup.launch({headless:true,executablePath:process.env.CHROME_PATH||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
const issues=[];
async function pageFor(url,calm=true){
  const page=await browser.newPage();page.setDefaultTimeout(15000);
  page.on('pageerror',err=>issues.push(err.message));
  page.on('requestfailed',r=>issues.push(r.failure().errorText));
  page.on('request',r=>{if(/^https?:/i.test(r.url()))issues.push('unexpected external request');});
  page.on('console',m=>{if(m.type()==='error'||/INVALID_OPERATION|Program Info Log/.test(m.text()))issues.push(m.text().slice(-400));});
  await page.setOfflineMode(true);await page.setViewport({width:1120,height:650});
  if(calm)await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
  await page.goto(url);await page.evaluate(()=>document.fonts.ready);
  await page.waitForSelector('body[data-ready]');await frames(page);assert.deepEqual(issues,[]);
  return page;
}
function frames(page,n=3){return page.evaluate(n=>new Promise(resolve=>{
  const tick=()=>n--?requestAnimationFrame(tick):resolve();tick();
}),n);}
function status(page){return page.$eval('#status',n=>n.textContent);}
const images=new Map();
async function sameCrop(page,a,b){
  if(a===b)return 0;
  // The graphics driver can round a channel differently on a fresh draw. Check
  // every pixel; reject any channel differing by more than one level out of 255.
  const delta=await page.evaluate(async values=>{
    const surface=new OffscreenCanvas(575,460), ctx=surface.getContext('2d',{willReadFrequently:true});
    const pixels=[];
    for(const src of values){
      const im=new Image();im.src='data:image/png;base64,'+src;await im.decode();
      ctx.drawImage(im,0,0);pixels.push(ctx.getImageData(0,0,575,460).data);
    }
    let max=0,count=0;
    for(let i=0;i<pixels[0].length;i++){
      const d=Math.abs(pixels[0][i]-pixels[1][i]);max=Math.max(d,max);if(d)count++;
    }
    return {max,count};
  },[images.get(a),images.get(b)]);
  assert(delta.max<=1,JSON.stringify(delta));return delta.count;
}
async function frame(page){
  await frames(page);
  // The expanded glass throws a shadow up to x=497. Compare only the unobscured scene.
  const image=await page.screenshot({clip:{x:520,y:100,width:575,height:460}});
  const digest=createHash('sha256').update(image).digest('hex');
  images.set(digest,Buffer.from(image).toString('base64'));return digest;
}
async function staticProof(url,noRoom=false){
  const page=await pageFor(url), click=sel=>page.click(sel), key=k=>page.keyboard.press(k);
  try{
    assert.equal(await page.evaluate(()=>!window.RoomPlates&&!window.SampleRoom),noRoom);
    assert.equal(await page.$eval('#swap',n=>n.hidden),noRoom);
    assert.equal(await page.$eval('#freeze span',n=>n.textContent),'继续');
    const title=await status(page);const first=await frame(page);assert.equal(first,await frame(page));
    await click('#compare summary');
    const names=await page.$$eval('#alternatives button',a=>a.map(b=>b.textContent));
    assert.equal(new Set(names).size,4);
    for(let j=3;j>=0;j--){
      await click(`#alternatives button:nth-child(${j+1})`);
      assert.equal(await status(page),names[j]+'　晴');await sameCrop(page,await frame(page),first);
    }
    await click('#compare summary');assert.equal(await status(page),title);
    const ids=await page.evaluate(()=>pulseStudy.points.map(p=>p.id));
    const proofs={};
    for(const view of noRoom?['ridge','memory']:['ridge','room','memory']){
      if(view==='room')await click('#swap');
      if(view==='memory'){await click('#entrance');await click('#settings');}
      assert.equal(await page.evaluate(()=>document.body.dataset.view),view);
      const pictures=[];
      for(let i=0;i<4;i++){
        await click(`#seasons button:nth-child(${i+1})`);
        for(let j=0;j<5;j++){
          await click(`#weather button:nth-child(${j+1})`);
          const choice=await page.evaluate(()=>{
            const node=s=>document.querySelector(s+' [aria-pressed=true]');
            return node('#seasons').innerText+'　'+node('#weather').innerText;
          });
          assert.equal(await status(page),choice);pictures.push(await frame(page));
        }
      }
      assert.equal(new Set(pictures).size,20,view+' must respond to every preset');
      proofs[view]=pictures;
    }
    assert.deepEqual(await page.evaluate(()=>pulseStudy.points.map(p=>p.id)),ids);
    await key('3');await click('#weather button:nth-child(3)');const rain=await status(page);
    assert.equal(rain,'黄昏　雨');await click('#close');await page.mouse.click(555,360);await frames(page);
    assert(await page.evaluate(()=>!pulseStudy.rows.some(m=>document.body.innerText.includes(m.content))));
    await key('/');assert.equal(await page.$eval('#results',n=>n.innerText),'');await page.type('#input','橘子');
    assert.equal((await page.$$('#results button')).length,2);await key('Escape');await frames(page);
    assert.equal((await page.$$('#results button')).length,0);await key('Escape');
    assert.equal(await status(page),rain);await sameCrop(page,await frame(page),proofs[noRoom?'ridge':'room'][12]);
    assert.equal(await page.$eval('#settings',n=>n.getAttribute('aria-expanded')),'true');
    if(!noRoom)await click('#swap');
    await sameCrop(page,await frame(page),proofs.ridge[12]);await key('h');
    assert(await page.$eval('#mast',n=>getComputedStyle(n).visibility==='hidden'));await key('h');
    // Changing touch and mobile emulation reloads the file. Begin a fresh phone session.
    await page.setViewport({width:375,height:812,isMobile:true,hasTouch:true});
    await page.waitForSelector('body[data-ready]');await page.evaluate(()=>document.fonts.ready);await frames(page);
    await page.tap('#seasons button:nth-child(3)');await page.tap('#weather button:nth-child(3)');
    assert.equal(await status(page),rain);
    await page.tap('#entrance');await page.waitForSelector('body.memory');await page.tap('#settings');await frames(page);
    const fits=await page.evaluate(()=>['#controls','#mast .tools','#weather','#seasons','#close'].every(s=>{
      const n=document.querySelector(s),rect=n.getBoundingClientRect();
      return rect.left>=0&&rect.right<=innerWidth+.5&&rect.top>=0&&rect.bottom<=innerHeight+.5&&n.scrollWidth<=n.clientWidth+1;
    }));
    assert(fits,'mobile bounds');await page.tap('#back');assert.equal(await status(page),rain);
    assert.deepEqual(issues,[]);
    console.log('PASS',noRoom?'without room':'full',Object.keys(proofs).length*20,'unique views, morning names, privacy, mobile, return, weather retained');
    return proofs;
  }finally{await page.close();}
}
async function motionProof(url){
  const page=await pageFor(url,false);
  try{
    const model=await page.evaluate(()=>{
      const engine=SharedSky.create();engine.select(0,2,true);
      const wet=engine.state.wet;engine.select(2,2);const half=engine.advance(.56).period.slice();
      engine.select(1,2);engine.select(3,2);engine.advance(1.14);
      const night=engine.state.period.slice(),stillRaining=engine.state.weather[1];
      engine.select(3,1);engine.advance(1.2);const residue=engine.state.wet,stopped=engine.state.weather[1];
      engine.advance(5.6);const dry=engine.state.wet;engine.select(2,2,true);engine.select(2,4);engine.advance(1.2);
      return {wet,half,night,stillRaining,residue,stopped,dry,unknown:engine.state.weather.slice(),cleared:engine.state.wet};
    });
    assert.deepEqual(model.half,[.5,0,.5,0]);assert.deepEqual(model.night,[0,0,0,1]);
    assert(model.wet===1&&model.stillRaining===1&&model.residue>0&&model.stopped===0&&model.dry===0);
    assert(model.cleared===0&&model.unknown[3]===0&&model.unknown[1]===0);
    await page.click('#weather button:nth-child(3)');await page.click('#reel');
    await page.waitForFunction(()=>document.querySelector('#status').textContent==='白昼　雨');
    await page.click('#freeze');const held=await frame(page);await frames(page,18);await sameCrop(page,await frame(page),held);
    await page.click('#freeze');await page.click('#entrance');await frames(page,24);
    const x=await frame(page);await frames(page,20);assert.notEqual(await frame(page),x);
    const loss=await page.evaluate(()=>{
      window.ext=document.querySelector('#window').getContext('webgl2').getExtension('WEBGL_lose_context');
      window.ext?.loseContext();return !!window.ext;
    });
    assert(loss);await page.waitForSelector('#message:not([hidden])');await frames(page,8);
    await page.evaluate(()=>window.ext.restoreContext());await page.waitForSelector('#message[hidden]');await frames(page,12);
    assert.equal(await status(page),'白昼　雨');assert.deepEqual(issues,[]);
    console.log('PASS transitions, last choice, rain residue, unknown fallback, cycle, pause, motion, context recovery');
  }finally{await page.close();}
}
try{
  const url=process.argv[2]?pathToFileURL(process.argv[2]).href:new URL('index.html',import.meta.url).href;
  const full=await staticProof(url);await motionProof(url);
  if(process.argv[3]){
    const lean=await staticProof(pathToFileURL(process.argv[3]).href,true);
    const compare=await browser.newPage();let differences=0;
    for(const kind of ['ridge','memory'])for(let i=0;i<20;i++)differences+=await sameCrop(compare,lean[kind][i],full[kind][i]);
    console.log('PASS 40/40 pairs after removing temporary room; differing channels (max 1/255):',differences);
  }
  assert.deepEqual(issues,[]);
}finally{await browser.close();}
