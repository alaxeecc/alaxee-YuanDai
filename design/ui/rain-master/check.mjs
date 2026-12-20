// Run after build.py. Only file: pages, never the desktop app or a server.
import assert from 'node:assert/strict';
import {mkdtemp} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

const require=createRequire(new URL('../../../tests/e2e/package.json',import.meta.url));
const puppeteer=require('puppeteer-core');
const shots=process.argv.includes('--shots') && await mkdtemp(join(tmpdir(),'rain-master-'));
const layouts=['room','room','room','input','room','chat','chat','bridge','sky','touch','chat','input'];
const sizes=[[1440,875],[1024,812],[768,812],[375,812],[320,640]];
// Expected in 1280 x 720 design pixels, independent of the CSS preview size.
const lamps=[
  ['left','old',1,[569,821],17,'距左面板仅约 1 px'],
  ['left','move',452,[1020,1273],17,'距画右约 7 px'],
  ['left','small',489,[1057,1232],91,'距左面板约 489 px'],
  ['right','old',435,[25,277],17,'距右面板约 435 px'],
  ['right','move',-17,[476,729],17,'伸入右面板约 17 px'],
  ['right','small',24,[513,688],91,'距右面板约 24 px'],
];

async function inspectLayout(page,layer,save) {
  for(const [width,height] of sizes){
    await page.setViewport({width,height});
    const faults=await page.evaluate(()=>{
      const rect=s=>document.querySelector(s).getBoundingClientRect(), errors=[];
      const f=rect('#frame'),a=rect('aside');
      if(document.documentElement.scrollWidth>innerWidth)errors.push('page overflow');
      if(!f.width||Math.abs(f.height-f.width*9/16)>1)errors.push('frame ratio');
      for(const [s,t] of [['#frame','aside'],['aside','#strip'],['#caption','.controls'],['#obs','.controls']]){
        const x=rect(s),y=rect(t);
        if(x.right>y.left && y.right>x.left && x.bottom>y.top && y.bottom>x.top)errors.push(`${s} overlaps ${t}`);
      }
      for(const el of document.querySelectorAll('.controls button,.controls label,.arrows button')){
        const b=el.getBoundingClientRect();
        if(b.left<a.left-1||b.right>a.right+1||el.scrollWidth>el.clientWidth+1)errors.push(el.textContent+' overflow');
        if(el.closest('.arrows')&&Math.min(b.width,b.height)<38)errors.push('arrow size');
      }
      return errors;
    });
    assert.deepEqual(faults,[],`${layer} ${width}: ${faults.join(', ')}`);
    if(save)await page.screenshot({path:join(shots,`${layer}-${width}.png`),fullPage:true});
  }
  await page.setViewport({width:1440,height:875});
}

// Only the self-contained file has origin-clean images. Compare the entire common
// strip at native canvas resolution; never weaken file: isolation for the source.
async function compareCrops(page){
  const result=await page.evaluate(()=>{
    const frame=document.querySelector('#frame'),ctx=frame.getContext('2d');
    const offset=544*frame.width/1280, width=frame.width-offset;
    function pixels(side,x){
      document.querySelector(`[data-val="${side}"]`).click();
      return ctx.getImageData(x,0,width,frame.height).data;
    }
    const left=pixels('left',offset),right=pixels('right',0);
    let differences=0,min=255,max=0;
    for(let i=0;i<left.length;i++){
      if(left[i]!==right[i])differences++;
      if(i%4===0){min=Math.min(min,left[i]);max=Math.max(max,left[i]);}
    }
    return {differences,range:max-min};
  });
  assert.ok(result.range>100,'blank clean frame');
  assert.equal(result.differences,0,'clean crops are not the same plate');
}

async function check(page,file,standalone){
  const issues=[];
  page.on('request',r=>{
    const url=r.url();
    if(!url.startsWith('data:') && (standalone ? url!==file : !url.startsWith('file:')))issues.push('unexpected request: '+r.resourceType());
  });
  page.on('requestfailed',r=>issues.push(r.failure().errorText));
  page.on('pageerror',e=>issues.push(e.message));
  page.on('console',m=>{if(m.type()==='error')issues.push(m.text().slice(0,160));});
  page.setDefaultTimeout(15000);
  await page.setOfflineMode(true);
  await page.setViewport({width:1440,height:875});
  await page.goto(file);
  await page.waitForSelector('body[data-ready="yes"]');
  assert.deepEqual(issues,[]);
  const info=await page.evaluate(()=>({boards,start:Shot.start,shift:Shot.shift('right'),
    loaded:document.querySelector('#loading').hidden,tiles:document.querySelectorAll('#strip button').length}));
  assert.deepEqual(info.start,{left:64,right:608});
  assert.equal(info.shift,544);
  assert.ok(info.loaded && info.tiles===12 && info.boards.length===12);
  let end=0;
  for(const beat of info.boards){assert.equal(beat.start,end);assert.ok(beat.end>end);end=beat.end;}
  assert.equal(end,45);
  const choose=v=>page.click(`[data-val="${v}"]`), tile=i=>page.click(`#strip button:nth-child(${i+1})`);
  async function expect(i,side='left',layer='auto',lamp='small',guide=false){
    const b=info.boards[i], sky=i===8||i===9, left=side==='left';
    const actual=await page.evaluate(()=>{
      const $=s=>document.querySelector(s),frame=$('#frame');
      return {data:{...frame.dataset},sky:frame.getAttribute('aria-label').includes('全屏星脉'),
        title:$('#title').textContent,count:$('#count').textContent,action:$('#action').textContent,
        ends:[$('#prev').disabled,$('#next').disabled],guide:[$('#guide').checked,$('#guide').disabled],
        selected:[...document.querySelectorAll('#strip button')].map(el=>el.ariaPressed),
        pressed:[...document.querySelectorAll('.controls [aria-pressed="true"]')].map(el=>el.dataset.val),
        disabled:document.querySelectorAll('.controls button:disabled').length,
        cut:$('#cut-caption').textContent,obs:$('#obs').textContent};
    });
    assert.deepEqual(actual.data,{index:String(i),side,layer:layer==='auto'?layouts[i]:layer,lamp});
    assert.equal(actual.title,b.title);
    assert.equal(actual.count,`${String(i+1).padStart(2,'0')} / 12　${b.cue}`);
    assert.equal(actual.action,left?b.action:b.action.replace('左侧','右侧'));
    assert.equal(actual.sky,sky);
    assert.deepEqual(actual.ends,[i===0,i===11]);
    assert.deepEqual(actual.selected,layouts.map((_,j)=>String(j===i)));
    assert.deepEqual(actual.pressed,[side,layer,lamp]);
    assert.equal(actual.disabled,sky?9:0);
    assert.deepEqual(actual.guide,[guide&&!sky,sky]);
    assert.ok(actual.cut.includes(left?'当前左停靠（横向 64–1344）':'当前右停靠（横向 608–1888）'));
    assert.ok(actual.obs && (!sky||actual.obs.includes('记忆全屏，不叠加人物或安全线')));
    return actual.obs;
  }
  await expect(0);
  await page.keyboard.press('ArrowLeft');await expect(0);
  await page.click('#next');await expect(1);
  await page.click('#prev');await expect(0);
  await page.click('#guide');
  for(const [side,mode,shade,rim,top,tip] of lamps){
    if(mode==='old')await choose(side);
    await choose(mode);
    const obs=await expect(0,side,'auto',mode,true);
    const action=side==='left'?42:116, panel=side==='left'?568:712;
    assert.ok(obs.includes(tip)&&obs.includes(`动作区距面板 ${action} px，距单行输入 18 px`),obs);
    assert.deepEqual(await page.evaluate((s,m)=>Shot.limits(s,m),side,mode),{panel,action,input:18,shade,rim,top});
  }
  await page.click('#guide');
  for(const side of ['left','right']){
    await choose(side);
    for(let i=0;i<12;i++){
      await tile(i);await expect(i,side);
    }
    await page.keyboard.press('ArrowRight');await expect(11,side);
    await page.keyboard.press('ArrowLeft');await expect(10,side);
  }
  await tile(6);
  for(const layer of ['input','chat','clean']){await choose(layer);await expect(6,'right',layer);}
  if(standalone)await compareCrops(page);
  await page.click('#guide');await choose('chat');
  await inspectLayout(page,'chat',standalone&&shots);
  await tile(8);await expect(8,'right');
  await inspectLayout(page,'sky',standalone&&shots);
  await page.keyboard.press('ArrowRight');await expect(9,'right');
  await page.keyboard.press('ArrowRight');await expect(10,'right','auto','small',true);
  assert.deepEqual(issues,[]);
  console.log(`PASS ${standalone?'standalone + pixel overlap':'source'}: offline, 12 beats x 2 sides, 6 lamp cases, controls, chat and sky at ${sizes.map(s=>s[0]).join('/')}; no external requests or page errors.`);
}

const browser=await puppeteer.launch({headless:true,executablePath:process.env.CHROME_PATH||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
try{
  for(const file of ['index.html','../../../tmp_star_sea/Yuandai-Rain-Master.html']){
    const page=await browser.newPage();
    await check(page,new URL(file,import.meta.url).href,file!=='index.html');
    await page.close();
  }
  if(shots)console.log('Screenshots:',shots);
}finally{await browser.close();}
