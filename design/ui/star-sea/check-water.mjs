// 独立离线体检。可选传入单文件路径；不启动远黛或读取用户数据。
import {createRequire} from 'node:module';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
const require=createRequire(new URL('../../../tests/e2e/package.json',import.meta.url));
const puppeteer=require('puppeteer-core');
const browser=await puppeteer.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
const url=process.argv[2]?pathToFileURL(process.argv[2]):new URL('04.html',import.meta.url);
const issues=[];
try{
  const page=await browser.newPage();page.setDefaultTimeout(10000);
  page.on('console',m=>{if(m.type()==='error'||m.text().includes('Program Info Log'))issues.push(m.text().slice(-500));});
  page.on('pageerror',err=>issues.push(err.message));
  page.on('request',r=>{if(/^https?:/.test(r.url()))issues.push('外部资源');});
  page.on('requestfailed',r=>issues.push(r.failure()?.errorText));
  await page.setOfflineMode(true);await page.setViewport({width:1280,height:720});
  await page.goto(url.href);await page.waitForSelector('#hud:not([hidden])');
  await page.evaluate(()=>document.fonts.ready);
  const setTime=t=>page.$eval('#seek',(el,t)=>{el.value=t;el.dispatchEvent(new Event('input'));},t);
  const snap=async name=>{
    const bytes=await page.screenshot({type:'jpeg',quality:93,...(process.env.SEA_CAPTURES?{path:join(process.env.SEA_CAPTURES,name+'.jpg')}:{})});
    return Buffer.from(bytes);
  };
  assert((await page.title()).includes('04'));
  await setTime(4);
  // 只对照画布中央，排除左上角品牌图标自己的动效和界面按钮状态。
  const field=async()=>Buffer.from(await page.screenshot({clip:{x:100,y:95,width:1080,height:478}}));
  await snap('start');const a=await field();assert(a.equals(await field()));
  await page.keyboard.press('g');await snap('stars');assert(!(await field()).equals(a));
  await page.keyboard.press('g');await page.keyboard.press('b');
  assert(await page.evaluate(()=>['animal','stars'].every(id=>document.getElementById(id).ariaPressed==='false')));
  await page.keyboard.press('2');await snap('water');const empty=await field();await setTime(5);
  assert(!empty.equals(await field()));
  await page.keyboard.press('b');await page.keyboard.press('4');await snap('bed');
  await page.click('#follow');
  for(const t of [7,10,13,14.5,15.3,16.4,17.3,18.6,21]){await setTime(t);await snap('t'+t);}
  await setTime(15.3);const views=[];
  for(const k of ['1','2','3','4']){
    await page.keyboard.press(k);const image=await snap('view'+k);
    assert(!views.some(a=>a.equals(image)));views.push(image);
    assert.equal(await page.$eval('#seek',el=>el.valueAsNumber),15.3);
  }
  await page.mouse.move(300,300);await page.mouse.down();await page.mouse.move(530,330,{steps:4});await page.mouse.up();
  assert(await page.evaluate(()=>document.body.classList.contains('free')));
  await page.keyboard.press('r');assert(!await page.evaluate(()=>document.body.classList.contains('free')));
  await page.click('#jump');await page.waitForFunction(()=>document.getElementById('seek').valueAsNumber>11.6);
  await page.click('#scale');assert.equal(await page.$eval('#scale',e=>e.textContent),'0.5×');
  await page.keyboard.press('h');await page.waitForSelector('#restore',{visible:true});await page.click('#restore');
  await page.setViewport({width:375,height:670});await snap('mobile');
  assert(await page.evaluate(()=>['nav','.tools','.modes'].every(id=>{const e=document.querySelector(id),r=e.getBoundingClientRect();return r.left>=0 && r.right<=innerWidth && e.scrollWidth<=e.clientWidth+1;})));
  await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);await page.reload();
  await page.waitForSelector('#hud:not([hidden])');assert.equal(await page.$eval('#play',e=>e.ariaLabel),'播放');
  const counts=await page.evaluate(()=>{
    const T=THREE,r=new T.WebGLRenderer(),s=new T.Scene(),cam=new T.PerspectiveCamera(54,1,.08,600);
    cam.position.set(-10,-26,13);cam.lookAt(-12,-20,-2);s.add(cam);r.setSize(240,240);
    const results=[];
    for(let i=0;i<2;i++){
      const water=YuandaiOcean.create(T,s),whale=YuandaiWhale.create(T,s,water);
      for(const t of [4,16.8]){water.update(cam,t,whale.update(t,true),true);r.render(s,cam);}
      const allocated={...r.info.memory};whale.dispose();water.dispose();
      results.push({allocated,after:{...r.info.memory},isolated:s.children.length===1&&s.children[0]===cam});
    }
    r.dispose();return results;
  });
  assert(counts.every(m=>m.isolated&&!m.after.textures&&!m.after.geometries));
  await page.evaluate(()=>document.getElementById('sea').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext());
  await page.waitForFunction(()=>document.querySelector('#notice').innerText.includes('中断'));
  assert.deepEqual(issues,[]);console.log('PASS offline, clock, cameras, pure water, stars, whale, free flight, mobile, reduced motion, context loss',counts);
} finally {if(issues.length)console.log(issues);await browser.close();}
