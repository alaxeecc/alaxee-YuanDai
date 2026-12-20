import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const require=createRequire(new URL('../../../tests/e2e/package.json',import.meta.url));
const puppeteer=require('puppeteer-core');
const browser=await puppeteer.launch({headless:true,executablePath:process.env.CHROME_PATH||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
const issues=[];
const source=process.argv[2]?pathToFileURL(process.argv[2]).href:new URL('index.html',import.meta.url).href;
async function launch(reduce=false,webgl=true){
  const page=await browser.newPage();
  page.setDefaultTimeout(12000);
  page.on('pageerror',e=>issues.push(e.message));
  page.on('console',m=>{if(m.type()==='error'||/Program Info Log|INVALID_OPERATION/.test(m.text()))issues.push(m.text().slice(-440));});
  page.on('request',r=>{if(/^https?:/.test(r.url()))issues.push('Non-local resource');});
  page.on('requestfailed',r=>issues.push(r.failure().errorText));
  await page.setOfflineMode(true);
  if(!webgl)await page.evaluateOnNewDocument(()=>{
    const get=HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext=function(name,...args){return name==='webgl2'?null:get.call(this,name,...args);};
  });
  if(reduce)await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
  await page.setViewport({width:1280,height:720});
  await page.goto(source);await page.evaluate(()=>document.fonts.ready);
  await page.waitForSelector('#inside:not([hidden])');
  if(webgl)await page.waitForFunction(()=>document.querySelector('#mind').style.maskImage==='none');
  return page;
}
function frames(page,n=6){return page.evaluate(n=>new Promise(resolve=>{
  const next=()=>n--?requestAnimationFrame(next):resolve(true);next();
}),n);}
async function quiet(page){
  assert.equal(await page.evaluate(()=>{
    const text=document.body.innerText;
    return !document.querySelector('dialog').open && !document.querySelector('#results').childElementCount &&
      !pulseStudy.rows.some(m=>text.includes(m.content))&&!text.includes('橘子')&&!text.includes('我回来了');
  }),true,'Memory text appeared without a search');
}
const shot=async page=>Buffer.from(await page.screenshot({clip:{x:66,y:96,width:1120,height:550}}));
try{
  const page=await launch();
  assert.deepEqual(issues,[]); await quiet(page);
  const a=await shot(page);await frames(page,18);assert(!a.equals(await shot(page)));
  await page.mouse.click(550,350);await frames(page);await quiet(page);
  await page.keyboard.press('Space');await frames(page);const frozen=await shot(page);await frames(page,18);assert(frozen.equals(await shot(page)));
  await page.mouse.move(610,350);await page.mouse.down();await page.mouse.move(787,395,{steps:6});await page.mouse.up();await frames(page);
  const changed=await shot(page);assert(!changed.equals(frozen));await quiet(page);
  await page.mouse.wheel({deltaY:-375});await frames(page);assert(!changed.equals(await shot(page)));
  await page.click('#reset');await frames(page);assert(frozen.equals(await shot(page)));
  await page.click('#lookup');assert.equal(await page.$eval('#results',n=>n.innerText),'');
  await page.type('#query','橘子');assert.equal((await page.$$('#results button')).length,2);
  await page.click('#results button');await frames(page);await quiet(page);
  await page.keyboard.press('/');await page.type('#query','带回来的海盐');
  assert.match(await page.$eval('#results',n=>n.innerText),/没有找到/);
  await page.keyboard.press('Escape');await frames(page);await quiet(page);
  await page.keyboard.press('Escape');await page.waitForSelector('#mind[hidden]');
  await page.click('#demo');await page.waitForFunction(()=>document.querySelector('#caption').innerText.includes('橘子'));
  await page.click('#sideSwitch');await page.click('#entrance');await frames(page);await quiet(page);
  // First re-entry is still paused, so it must skip the reveal entirely.
  assert(await page.$eval('#openingLight',n=>n.hidden));
  await page.click('#pause');await page.click('#back');await page.waitForSelector('#mind[hidden]');
  const right=await page.$eval('#entrance',n=>{const r=n.getBoundingClientRect();return (r.left+r.width/2)/innerWidth*100;});
  assert(right>90);await page.click('#entrance');await frames(page);
  assert(Math.abs(right-await page.$eval('#openingLight',n=>parseFloat(n.style.left)))<.5);
  await page.setViewport({width:375,height:812,isMobile:true,hasTouch:true});
  await page.waitForFunction(()=>document.querySelector('#mind').style.maskImage==='none');
  await page.touchscreen.tap(124,397);await quiet(page);
  assert(await page.evaluate(()=>document.querySelector('#back').getBoundingClientRect().right<=innerWidth));
  const result=await page.evaluate(()=>{
    // Two isolated hosts. Compare pulsed vs unpulsed *at the same time* so
    // breathing or camera drift cannot account for propagation.
    const T=THREE, r=new T.WebGLRenderer({antialias:true});r.setSize(400,200,false);
    const camera=new T.PerspectiveCamera(49,2,.1,200);camera.position.z=13.3;
    const scene=new T.Scene(),vec=new T.Vector2(-1,0),rt=new T.WebGLRenderTarget(400,200);
    const sample=[{id:'first',xyz:[-5,0,0],r:1},{id:'second',xyz:[5,0,0],r:1}];
    const edge=[['first','second',1,[0,.6,0]]];
    const tries=[];
    for(let i=0;i<2;i++){
      const field=YuandaiPulse.create(T,scene);
      const draw=time=>{
        field.update(camera,time,200,1,vec);r.setRenderTarget(rt);r.render(scene,camera);
        const buf=new Uint8Array(400*200*4);r.readRenderTargetPixels(rt,0,0,400,200,buf);return buf;
      };
      field.set([],[]);const empty=draw(0);
      const dark=field.nearest(0,0)===null && !field.fire('first',0);
      field.set(sample.slice(0,1),edge);const one=draw(0);
      field.set(sample,edge);const zero=draw(0),future=draw(1.32);field.fire('first',0,2);
      const flash=draw(0),reply=draw(1.32);
      function diff(a,b){const sides=[0,0];for(let j=0;j<a.length;j+=4){const k=j/4%400;
        if(k<158||k>242)sides[Number(k>242)]+=Math.abs(a[j]-b[j]);}return sides;}
      field.set([],[]);const again=draw(0);field.dispose();
      tries.push({dark,one:diff(empty,one),before:diff(zero,flash),after:diff(future,reply),again:diff(empty,again),remaining:r.info.memory.geometries,children:scene.children.length});
    }
    rt.dispose();r.dispose();return tries;
  });
  console.log(JSON.stringify(result));
  for(const row of result){assert(row.dark);assert(row.one[0]>100);assert(row.before[0]>row.before[1]*4);assert(row.after[1]>row.after[0]*2);assert.deepEqual(row.again,[0,0]);assert.equal(row.remaining+row.children,0);}
  const loss=await page.evaluate(()=>{
    window.lose=document.querySelector('#pulse').getContext('webgl2').getExtension('WEBGL_lose_context');window.lose?.loseContext();return !!window.lose;
  });
  assert(loss);await page.waitForSelector('#unavailable:not([hidden])');await frames(page);
  await page.evaluate(()=>window.lose.restoreContext());await page.waitForSelector('#unavailable[hidden]');await frames(page);await quiet(page);
  await page.close();
  const still=await launch(true);await quiet(still);const init=await shot(still);await frames(still,25);assert(init.equals(await shot(still)));await still.close();
  const fallback=await launch(false,false);await fallback.waitForSelector('#unavailable:not([hidden])');await fallback.click('#lookup');await fallback.type('#query','外婆');assert((await fallback.$$('#results button')).length>0);
  assert.deepEqual(issues,[]);
  console.log('PASS offline, default privacy, time, pause, drag, zoom, return, lookup, room, right side, touch, 0/1/2 nodes, delayed propagation, disposal, context restore, reduced motion, no-WebGL lookup');
}finally{await browser.close();}
