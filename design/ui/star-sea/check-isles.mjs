// 05 源码与离线 HTML 使用同一体检。独立宿主复用纹理，验证资源归属。
import {createRequire} from 'node:module';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const require=createRequire(new URL('../../../tests/e2e/package.json',import.meta.url));
const puppeteer=require('puppeteer-core');
const browser=await puppeteer.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
const issues=[];
try{
  const page=await browser.newPage();page.setDefaultTimeout(15000);
  page.on('console',m=>{if(m.type()==='error'||/SecurityError|Program Info Log/.test(m.text()))issues.push(m.text().slice(-600));});
  page.on('pageerror',err=>issues.push(err.message));
  page.on('request',r=>{if(/^https?:/.test(r.url()))issues.push('外部资源');});
  page.on('requestfailed',r=>issues.push(r.failure()?.errorText));
  await page.setOfflineMode(true);await page.setViewport({width:1280,height:720});
  const url=process.argv[2]?pathToFileURL(process.argv[2]):new URL('index.html',import.meta.url);
  await page.goto(url.href);await page.waitForSelector('#hud:not([hidden])');
  assert((await page.title()).includes('05'));
  assert.equal(await page.$eval('#vault',el=>el.naturalWidth),6144);
  const field=async()=>Buffer.from(await page.screenshot({clip:{x:90,y:96,width:1100,height:510}}));
  const key=k=>page.keyboard.press(k);
  await key('Space');await key('b');
  const start=await field();assert(start.equals(await field()));
  await key('2');const cliff=await field();assert(!cliff.equals(start));
  await key('3');const below=await field();assert(!below.equals(cliff));
  await key('g');assert(!below.equals(await field()));
  await key('g');await key('1');assert(start.equals(await field()));
  await page.click('#sail');await page.mouse.move(500,330);await page.mouse.wheel({deltaY:250});
  await page.waitForFunction(()=>document.querySelector('#sail').ariaPressed==='false');
  await page.click('#jump');await page.waitForFunction(()=>document.querySelector('#whale').ariaPressed==='true');
  await key('h');await page.waitForSelector('#restore',{visible:true});await page.click('#restore');
  await page.setViewport({width:375,height:670});
  assert(await page.evaluate(()=>['nav','.tools'].every(id=>{const e=document.querySelector(id),r=e.getBoundingClientRect();return r.left>=0 && r.right<=innerWidth && e.scrollWidth<=e.clientWidth+1;})));
  await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);await page.reload();
  await page.waitForSelector('#hud:not([hidden])');assert.equal(await page.$eval('#play',e=>e.ariaLabel),'播放');
  const test=await page.evaluate(()=>{
    const T=THREE,r=new T.WebGLRenderer(),s=new T.Scene(),cam=new T.PerspectiveCamera(59,16/9,.1,850);
    s.add(cam);r.setSize(320,180);const tex=new T.Texture(document.querySelector('#vault'));
    tex.wrapS=T.RepeatWrapping;tex.needsUpdate=true;const gl=r.getContext();
    const results=[];let withWhale,withoutWhale,remount;
    for(let i=0;i<2;i++){
      const sea=YuandaiIsles.create(T,s,tex),whale=YuandaiWhale.create(T,s,sea);
      function draw(yes){
        cam.position.set(5.1,3.2,23);cam.lookAt(5.1,6.89,-10);
        sea.update(cam,6,15.3,whale.update(15.3,yes),180,true);r.render(s,cam);
        const data=new Uint8Array(320*180*4);gl.readPixels(0,0,320,180,gl.RGBA,gl.UNSIGNED_BYTE,data);return data;
      }
      if(i===0){withoutWhale=draw(false);withWhale=draw(true);}else remount=draw(true);
      const allocated={...r.info.memory};whale.dispose();sea.dispose();
      results.push({allocated,after:{...r.info.memory},isolated:s.children.length===1&&s.children[0]===cam});
    }
    tex.dispose();const textures=r.info.memory.textures;r.dispose();
    const diff=(a,b)=>a.reduce((sum,x,i)=>sum+Math.abs(x-b[i]),0)/a.length;
    return {results,textures,replay:diff(withWhale,remount),whale:diff(withWhale,withoutWhale)};
  });
  console.log(JSON.stringify(test));
  assert(test.results.every(m=>m.isolated&&m.after.textures===1&&!m.after.geometries));
  assert(!test.textures && test.replay<.01 && test.whale>.1);
  await page.evaluate(()=>document.getElementById('sea').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext());
  await page.waitForFunction(()=>document.querySelector('#notice').innerText.includes('中断'));
  assert.deepEqual(issues,[]);console.log('PASS offline, views, whale, stars, pause, takeover, narrow layout, reduced motion, remount, context loss');
}finally{if(issues.length)console.log(issues);await browser.close();}
