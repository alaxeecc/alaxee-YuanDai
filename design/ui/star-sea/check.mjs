// 本地检查，不启动远黛；浏览器依赖与 v8 原型共用 tests/e2e。
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';
const require=createRequire(new URL('../../../tests/e2e/package.json',import.meta.url));
const puppeteer=require('puppeteer-core');
const browser=await puppeteer.launch({headless:true,executablePath:process.env.CHROME_PATH || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
const url=new URL('03.html',import.meta.url);
const errors=[];
async function pageForTest() {
  const page=await browser.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror',err=>errors.push(err.message));
  page.on('console',msg=>{if(msg.type()==='error') errors.push(msg.text().slice(-850));});
  page.on('request',req=>{if(/^https?:/.test(req.url()))errors.push('样片请求了外部资源');});
  page.on('requestfailed',req=>errors.push(req.failure()?.errorText));
  return page;
}
try {
  // 第二宿主：空页面，只有 r149 和两个模块，没有样片 DOM、输入事件或页面帧循环。
  const host=await pageForTest();
  for(const file of ['../../../yuandai/webui/vendor/three.min.js','swell.js','flight.js']){
    await host.addScriptTag({path:fileURLToPath(new URL(file,import.meta.url))});
  }
  const stats=await host.evaluate(()=>{
    const T=THREE, renderer=new T.WebGLRenderer({alpha:true}), scene=new T.Scene();
    renderer.setSize(320,180);
    const camera=new T.PerspectiveCamera(58,16/9,.4,1200);
    scene.add(camera);
    const gl=renderer.getContext();
    const device=gl.getExtension('WEBGL_debug_renderer_info');
    const gpu=device?gl.getParameter(device.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER);
    const flight=YuandaiFlight.create(T,camera);
    const diff=(a,b)=>a.reduce((s,x,i)=>s+Math.abs(x-b[i]),0)/a.length;
    let field;
    function draw(dt=0) {
      field.update(camera,dt,180);
      renderer.render(scene,camera);
      const image=new Uint8Array(320*180*4);
      gl.readPixels(0,0,320,180,gl.RGBA,gl.UNSIGNED_BYTE,image);
      if(gl.getError()!==gl.NO_ERROR)throw Error('WebGL error');
      return image;
    }
    field=YuandaiTide.create(T,scene);
    const initial=draw(), frozen=diff(initial,draw());
    camera.setViewOffset(320,180,48,0,320,180);
    const offset=diff(initial,draw()); camera.clearViewOffset();
    const motion=diff(initial,draw(3));
    const pose=camera.quaternion.clone(); flight.take();flight.look(0,0);
    const jump=camera.quaternion.angleTo(pose);
    flight.move(1,1,1,1,12,true);
    const distance=camera.position.length();
    const views=[];
    for (let i=0;i<6;i++) {
      if(i<4)flight.look(Math.PI/2,0);
      else flight.look(0,i===4?Math.PI/2:-Math.PI);
      const pixels=draw(); let luminance=0,peak=0;
      for(let j=0;j<pixels.length;j+=4){luminance+=pixels[j+1];peak=Math.max(peak,pixels[j+1]);}
      views.push([Math.round(4*luminance/pixels.length),peak]);
    }
    camera.position.set(0,7.4999,0);const before=draw();camera.position.y=7.5001;
    const seam=diff(before,draw());
    camera.position.set(0,1,13);camera.quaternion.identity();
    // 对同一时刻的开关两帧做差，跟踪暖色浪头。另关掉高光和云雾检查星群自身。
    field.dispose();field=YuandaiTide.create(T,scene);
    const trajectory=[];
    for(const dt of [0,2,2,3]){
      field.configure({highlight:1});const lit=draw(dt);
      field.configure({highlight:0});const plain=draw();
      let sum=0,x=0,y=0;
      for(let i=0;i<lit.length;i+=4){
        const w=Math.max(0,lit[i]-plain[i]-8);
        x+=(i/4%320)*w;y+=(179-Math.floor(i/1280))*w;sum+=w;
      }
      if(!sum)throw Error('浪头高光不可见');
      trajectory.push([Math.round(x/sum),Math.round(y/sum)]);
    }
    field.configure({cloud:0,glow:0});
    const beforeFlow=draw(), afterFlow=draw(1), current=diff(beforeFlow,afterFlow);
    if(current<.2||diff(afterFlow,draw())!==0)throw Error('无高光流动或暂停回归');
    const layers=scene.children.length;
    const allocations={...renderer.info.memory};
    field.dispose();field.dispose();
    const released={...renderer.info.memory};
    const isolated=scene.children.length===1 && scene.children[0]===camera;
    camera.position.set(0,0,0);camera.quaternion.identity();
    field=YuandaiTide.create(T,scene);
    const replay=diff(initial,draw());field.dispose();renderer.dispose();
    return {gpu,frozen,offset,motion,current,trajectory,jump,distance,views,seam,layers,allocations,released,isolated,replay};
  });
  console.log('host',stats);
  assert(stats.frozen===0 && stats.replay<.01 && stats.offset>1 && stats.motion>1);
  const [foot,rise,top,turn]=stats.trajectory;
  assert(foot[0]<rise[0] && rise[0]<top[0] && top[0]<turn[0] && foot[1]-top[1]>35,'定镜浪头没有沿左下至右上的路径前进');
  assert(stats.jump<1e-6 && Math.abs(stats.distance-12)<1e-5);
  assert(stats.layers===2 && stats.isolated && !stats.released.geometries && !stats.released.textures);
  assert(stats.views.every(([mean,peak])=>mean>3 && peak>100) && stats.seam<.4);
  await host.close();

  const page=await pageForTest();
  await page.setViewport({width:1920,height:1080});
  await page.goto(url.href); await page.waitForSelector('#hud:not([hidden])');
  assert(await page.$eval('#free',el=>el.ariaPressed==='true'),'03 入口必须是定镜');
  const performanceSample=await page.evaluate(async()=>{
    const frames=[];
    for(let i=0;i<201;i++)frames.push(await new Promise(requestAnimationFrame));
    const gaps=frames.slice(21).map((t,i)=>t-frames[i+20]).sort((a,b)=>a-b);
    return {frames:gaps.length, fps:+(180000/(frames[200]-frames[20])).toFixed(1),p95ms:+gaps[170].toFixed(2),pixels:[sea.width,sea.height]};
  });
  console.log('Edge',await browser.version(),performanceSample);
  if(process.env.SEA_CAPTURES)await page.screenshot({path:resolve(process.env.SEA_CAPTURES,'entrance.jpg'),quality:96});
  await page.keyboard.press('Space');await page.keyboard.press('r');
  assert(await page.$eval('#pause',el=>el.ariaLabel==='继续'));
  const image=async()=>Buffer.from(await page.screenshot({type:'jpeg',quality:85,clip:{x:450,y:190,width:800,height:520}}));
  const start=await image();assert.deepEqual(await image(),start);
  await page.keyboard.down('q');await page.waitForFunction(()=>document.querySelector('#free').ariaPressed==='true');
  await page.evaluate(()=>new Promise(r=>setTimeout(r,1900)));await page.keyboard.up('q');
  await page.evaluate(()=>new Promise(r=>setTimeout(r,970)));
  const below=await image();assert(!below.equals(start));
  if(process.env.SEA_CAPTURES)await page.screenshot({path:resolve(process.env.SEA_CAPTURES,'below.jpg'),quality:96});
  await page.mouse.move(1300,490);await page.mouse.down();await page.mouse.move(515,490,{steps:8});await page.mouse.up();
  assert(!(await image()).equals(below));
  if(process.env.SEA_CAPTURES)await page.screenshot({path:resolve(process.env.SEA_CAPTURES,'reverse.jpg'),quality:96});
  await page.click('#back');assert((await image()).equals(start));
  await page.keyboard.press('g');assert.equal(await page.$eval('#highlight',el=>el.value), '0');
  await page.keyboard.press('g');assert.equal(await page.$eval('#highlight',el=>el.value), '1');
  await page.click('#tour');await page.mouse.move(900,500);await page.mouse.wheel({deltaY:-220});
  await page.waitForFunction(()=>document.querySelector('#free').ariaPressed==='true');
  await page.click('#tune');assert.equal(await page.$$eval('input',els=>els.length),16);
  await page.focus('#resolution');await page.keyboard.press('ArrowLeft');
  assert(await page.$eval('#sea',el=>el.width<1920));
  await page.click('#reset');assert.equal(await page.$eval('#sea',el=>el.width),1920);
  await page.keyboard.press('h');await page.waitForSelector('#restore',{visible:true});await page.click('#restore');
  await page.setViewport({width:375,height:670});await page.click('#tune');
  assert(await page.evaluate(()=>[...document.querySelectorAll('nav,header,.tools,#settings')].every(el=>{
    const r=el.getBoundingClientRect();return r.left>=0 && r.right<=innerWidth && r.bottom<=innerHeight && el.scrollWidth<=el.clientWidth+1;
  })));
  if(process.env.SEA_CAPTURES)await page.screenshot({path:resolve(process.env.SEA_CAPTURES,'controls.jpg'),quality:95});
  await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
  await page.reload();await page.waitForSelector('#hud:not([hidden])');
  assert(await page.evaluate(()=>document.querySelector('#free').ariaPressed==='true' && document.querySelector('#pause').ariaLabel==='继续'));
  await page.evaluate(()=>document.getElementById('sea').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext());
  await page.waitForFunction(()=>document.querySelector('#notice').innerText.includes('中断'));
  assert.deepEqual(errors,[]);
  console.log('PASS: offline, host reuse, motion, navigation, controls, narrow layout, reduced motion, context loss');
} finally {
  if(errors.length)console.error(errors);
  await browser.close();
}
