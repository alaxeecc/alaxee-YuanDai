// node tests/e2e/memory_evidence.mjs：离线 DOM，运行正式代码片段，不启动远黛或加载任何数据。
// 已装 puppeteer-core 的隔离环境可加 --browser 和 CHROME_PATH，另验真实键盘与窄屏排版。
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {Script} from 'node:vm';

const web = name => readFileSync(new URL(`../../yuandai/webui/${name}`, import.meta.url), 'utf8');
const js = web('app.js'), html = web('index.html'), css = web('style.css');
function section(a, b) {
  const start = js.indexOf(a), end = js.indexOf(b, start);
  assert.ok(start >= 0 && end > start, `缺少正式脚本段 ${a}`);
  return js.slice(start, end);
}
const usageHtml = html.match(/<details [^>]*id="mem-usage"[\s\S]*?<\/details>/)?.[0];
assert.ok(usageHtml && !usageHtml.split('>')[0].includes('open'));
const source = [
  section('"use strict";', 'let problemsSent'),
  'let currentChat="chat-a",chatViewRevision=1,chatTransitionPending=false,chatTransitionUncertain=false;',
  section('const TURN_STATES =', 'let memoryReq ='),
  section('let memoryReq =', 'let memoryReadKnown ='),
  section('function memState_(', 'const skyRoot ='),
  section('function renderMemoryPage()', 'let memSearchTimer ='),
  'let memSearchTimer=null; function renderSky() {}',
  section('const MEMORY_KINDS =', 'function renderKeeper('),
  section('function memWho(', 'let memoryAddPending ='),
  section('const TASK_STATUS =', 'function benchLine('),
  section('function taskTime(', 'function weekStart('),
  '({renderTask, closeMemoryUsage, changeChat(id) {currentChat=id;chatViewRevision++}, memories(rows) {memAll=rows}})',
].join('\n');
const script = new Script(source, {filename: 'app.js (memory evidence)'});
const tick = () => new Promise(resolve => setImmediate(resolve));
const ref = {id:'old-id',state:'active',use:'preference',source:'user_stated',version:1700000000,now:'corrected',now_version:1700001234};
const history = {chat_id:'chat-a', messages:[
  {role:'user',content:'问题',task_id:'ignore'}, {role:'assistant',proactive:{id:1},content:'主动消息'},
  {role:'assistant',content:'出错消息',error:true,task_id:'c'},
  {role:'assistant',content:'旧消息'}, {role:'assistant',content:'无效编号',task_id:'overview'},
  {role:'assistant',content:'问题甲的回复',task_id:'a'}, {role:'assistant',content:'长回复'.repeat(100),task_id:'b'},
]};
const detail = (id, status='recorded', items=[ref], resumed=false) => ({task:{task_id:id},
  events:[{type:'cap.memory',data:{}}, ...(resumed ? [{type:'task.resumed',data:{}}] : [])], sequence_problems:[], turn_memory:{status,items}});

// DOM 只实现这些片段使用的节点、原生控件事件和焦点。没有页面启动逻辑、存储、设备或真实 fetch。
function fixture(t) {
  let focus;
  class Node {
    constructor(tag, id='') {
      Object.assign(this,{tag,id,children:[],attrs:{},events:{},dataset:{},className:'',text:'',value:'',open:false});
    }
    get isConnected() { return this === root || !!this.parentElement?.isConnected; }
    get textContent() { return this.text + this.children.map(c => c.textContent).join(''); }
    set textContent(s) { this.replaceChildren(); this.text=String(s); }
    set innerHTML(s) { assert.equal(s,''); this.replaceChildren(); }
    setAttribute(k,v) { this.attrs[k]=String(v); }
    removeAttribute(k) { delete this.attrs[k]; }
    get childElementCount() { return this.children.length; }
    append(...nodes) { for (const n of nodes) { n.parentElement=this; this.children.push(n); } }
    replaceChildren(...nodes) { this.text=''; for (const n of this.children) n.parentElement=null; this.children=[]; this.append(...nodes); }
    addEventListener(event,fn) { (this.events[event] ||= []).push(fn); }
    emit(event) { for (const fn of this.events[event] || []) fn({target:this}); }
    focus() { focus=this; }
    click() { if (!this.disabled) this.emit('click'); }
    toggle() { assert.equal(this.tag,'details'); this.open=!this.open; this.emit('toggle'); }
    choose(index) { this.selectedIndex=index; this.value=this.children[index].value; this.emit('change'); }
    closest() { return null; }
    contains(n) { return this===n || this.children.some(c=>c.contains(n)); }
    querySelectorAll(s) {
      const [tag,cls] = s.split('.');
      const matches = n => s.startsWith('#') ? n.id===s.slice(1) : s==='[aria-busy="true"]' ? n.attrs['aria-busy']==='true'
        : (!tag || n.tag===tag) && (!cls || n.className.split(' ').includes(cls));
      return this.children.flatMap(c=>[...(matches(c)?[c]:[]),...c.querySelectorAll(s)]);
    }
    querySelector(s) { return this.querySelectorAll(s)[0] || null; }
    button(label) { const b=this.querySelectorAll('button').find(b=>b.textContent===label); assert.ok(b,`缺少按钮 ${label}`); return b; }
  }
  const root=new Node('body'), usage=new Node('details','mem-usage'), body=new Node('div','mem-usage-body');
  root.append(usage); usage.append(new Node('summary'),body);
  for (const id of ['memory-list','memory-old','mem-listview','mem-history','mem-history-count','mem-overview-count',
    'mem-guesses','mem-search','mem-sub','mem-kinds','memory-read-feedback']) root.append(new Node('div',id));
  const overview=new Node('div'); overview.className='mem-overview'; root.append(overview);
  root.querySelector('#memory-read-feedback').hidden=true;
  const requests=[],pending=[];
  function fetch(path, opts) {
    requests.push([path,opts.method||'GET',opts.body]);
    return new Promise((resolve,reject)=> pending.push({path,reject,reply(data,status=200){resolve({ok:status===200,status,json:async()=>data});}}));
  }
  t.after(()=>{
    for(const [path,method,body] of requests) {
      assert.equal(method,'GET'); assert.equal(body,undefined);
      assert.match(path,/^\/api\/(history|tasks\/(a|b)(\?evidence=true)?)$/);
    }
    assert.equal(pending.length,0,'存在未核对的请求');
  });
  const document={createElement:tag=>new Node(tag),querySelector:s=>root.querySelector(s),get activeElement(){return focus;}};
  const app=script.runInNewContext({document,fetch,AbortController,setTimeout:()=>1,clearTimeout:()=>{}});
  function next(path) {const p=pending.shift(); assert.equal(p?.path,path); return p;}
  async function open() { usage.toggle(); next('/api/history').reply(history); await tick(); return body.querySelector('select'); }
  function pick(index) {body.querySelector('select').choose(index);body.button('查看当轮依据').click();}
  return {root,app,body,usage,document,requests,next,open,pick};
}

test('执行记录：默认不读依据，展开一次，收起、换卡及重试隔离迟到响应', async t=>{
  const {root,app,requests,next}=fixture(t);
  const make=id=>app.renderTask({task_id:id,goal:'模拟工作',status:'completed',created:1});
  const a=make('a'); root.append(a); assert.equal(requests.length,0);
  const process=a.querySelector('.task-events'); process.toggle(); next('/api/tasks/a').reply(detail('a')); await tick();
  const fold=a.querySelector('details.turn-evidence'); assert.ok(fold && !fold.open); assert.equal(requests.length,1);
  assert.doesNotMatch(a.textContent,/old-id|cap\.memory/);
  fold.toggle(); const first=next('/api/tasks/a?evidence=true');
  process.toggle(); fold.emit('toggle'); process.toggle(); fold.toggle();
  next('/api/tasks/a?evidence=true').reject(new Error('断线')); await tick();
  fold.button('重新读取依据').click(); next('/api/tasks/a?evidence=true').reply(detail('a')); await tick();
  first.reply(detail('a','empty',[])); await tick(); assert.match(fold.textContent,/当时：在用.*现在：已更正/);
  fold.button('刷新依据').click(); const slow=next('/api/tasks/a?evidence=true');
  const b=make('b'); root.replaceChildren(b); b.querySelector('.task-events').toggle(); next('/api/tasks/b').reply(detail('b')); await tick();
  b.querySelector('details.turn-evidence').toggle(); next('/api/tasks/b?evidence=true').reply(detail('b','empty',[]));
  slow.reply(detail('a')); await tick(); assert.match(b.textContent,/没有选入/); assert.doesNotMatch(b.textContent,/old-id/);
});

test('使用记录：只读当前对话、不取总览、无编号不猜测、用户选定才取详情', async t=>{
  const {body,requests,open,pick,next,document}=fixture(t);
  assert.equal(requests.length,0); const select=await open();
  assert.equal(select.children.length,5); assert.equal(select.attrs['aria-label'],'选择当前对话中的回复');
  assert.doesNotMatch(select.textContent,/主动消息|出错消息/); assert.ok(select.children[1].textContent.length<70);
  pick(4); pick(3); assert.match(body.textContent,/没有可用的任务编号/); assert.equal(requests.length,1);
  select.choose(2); assert.equal(requests.length,1);
  const view=body.button('查看当轮依据'); view.focus(); assert.equal(document.activeElement,view);
  view.click(); view.click(); next('/api/tasks/a?evidence=true').reply(detail('a')); await tick();
  assert.equal(requests.length,2); assert.match(body.textContent,/你说的.*偏好/);
  assert.match(body.textContent,/当时：在用.*现在：已更正/); assert.doesNotMatch(body.textContent,/undefined|原话：/);
});

test('五态、可缺原因、续办、非指令、异常响应、恢复时间与找回换号', async t=>{
  const {body,open,pick,next}=fixture(t); await open();
  async function show(data,code=200) {
    pick(2); next('/api/tasks/a?evidence=true').reply(data,code); await tick(); return body.querySelector('.usage-result').textContent;
  }
  for (const [status,pattern] of [['empty',/没有选入/],['failed',/这一轮读取记忆失败/],['missing',/没有可核对/]]) {
    const text=await show(detail('a',status,[],true)); assert.match(text,pattern);
    if(status==='missing') assert.doesNotMatch(text,/原轮/);
  }
  const {now,now_version,...past}=ref;
  let text=await show(detail('a','unavailable',[past],true));
  assert.match(text,/原轮.*没有重新挑选.*old-id.*暂时无法核对.*重新读取依据/); assert.doesNotMatch(text,/找不到原编号/);
  body.button('重新读取依据').click(); next('/api/tasks/a?evidence=true').reply(detail('a','recorded',[
    {...ref,use:'history',reason:'episode'}, {...ref,use:'requirement',reason:'inactive'},
    {...ref,use:'constructor',source:'toString',reason:'__proto__',id:'<i>模拟</i>',content:'不能显示的正文',evidence:'不能显示的原话'},
  ])); await tick(); text=body.textContent;
  assert.equal((text.match(/不是指令/g)||[]).length,2); assert.match(text,/来源不明.*用途未注明/);
  assert.doesNotMatch(text,/不能显示的|undefined|function|重新读取依据/);
  text=await show(detail('a','recorded',[
    {...ref,use:'history',reason:'scope_temporary'}, {...ref,use:'exception',reason:'scope_excluded'},
  ]));
  assert.match(text,/不是指令 · 原话只限当次.*本轮例外 · 本轮明确排除/);
  text=await show(detail('a','recorded',[
    {...ref,use:'reference',reason:'fallback'}, {...ref,use:'verify',reason:'uncertain'},
  ]));
  assert.match(text,/参考 · 本轮未能核实适用性，只作背景.*待核实 · 本轮字数或篇幅要求不明确/);
  text=await show(detail('a','recorded',[{...ref,state:'denied',now:'active'}]));
  assert.match(text,/当时：已否定.*版本时间.*现在：在用.*版本时间/); assert.doesNotMatch(text,/正文已变/);
  text=await show(detail('a','recorded',[{...ref,now:'missing',now_version:null}]));
  assert.match(text,/找不到原编号.*新编号/); assert.doesNotMatch(text,/定位/);
  assert.match(await show(detail('b')),/读取失败/); assert.match(await show({detail:'无任务'},404),/找不到这个任务/);
  assert.match(await show(detail('a','recorded',[])),/读取失败/);
  assert.match(await show(detail('a','unexpected',[])),/读取失败/);
});

test('同卡换轮、切对话、关闭重开、列表断线和历史编号不匹配', async t=>{
  const {app,usage,body,next,pick}=fixture(t); usage.toggle();
  next('/api/history').reject(new Error('断线')); await tick(); assert.match(body.textContent,/读取失败/);
  body.button('重新读取对话记录').click(); const late=next('/api/history'); usage.toggle(); usage.toggle();
  next('/api/history').reply(history); late.reply({...history,messages:[]}); await tick();
  pick(2); const a=next('/api/tasks/a?evidence=true'); pick(1);
  next('/api/tasks/b?evidence=true').reply(detail('b','empty',[])); a.reject(new Error('迟到断线')); await tick();
  assert.match(body.textContent,/没有选入/); assert.doesNotMatch(body.textContent,/读取失败/);
  pick(2); const old=next('/api/tasks/a?evidence=true'); app.changeChat('chat-b'); old.reply(detail('a')); await tick();
  assert.doesNotMatch(body.textContent,/old-id|问题甲/); assert.match(body.textContent,/对话已变化/);
  body.button('重新读取对话记录').click(); next('/api/history').reply(history); await tick();
  assert.match(body.textContent,/读取失败/); assert.equal(body.querySelector('select'),null);
  body.button('重新读取对话记录').click(); const closed=next('/api/history'); app.closeMemoryUsage();
  closed.reply({...history,chat_id:'chat-b'}); await tick(); assert.equal(body.textContent,'');
});

test('定位只认原编号：在用、已更正、已否定、已合并及历史第二页，找回新号不替代', async t=>{
  const {body,app,next,open,pick,document}=fixture(t); await open();
  for (const state of ['active','corrected','denied','merged']) {
    const row={id:ref.id,kind:'fact',content:'相同正文',info:{state},created_at:1};
    app.memories([row,...Array.from({length:12},(_,i)=>({...row,id:`old-id-${i}`,created_at:i+2}))]);
    pick(2); next('/api/tasks/a?evidence=true').reply(detail('a','recorded',[{...ref,now:state}])); await tick();
    body.button('在记忆列表中定位').click();
    const card=document.activeElement.parentElement.parentElement;
    assert.equal(card.dataset.id,ref.id); assert.ok(card.isConnected);
    if(state!=='active') assert.ok(document.querySelector('#mem-history').open && document.querySelector('#memory-old').contains(card));
    else assert.ok(document.querySelector('#memory-list').contains(card));
  }
  app.memories([{id:'new-id',content:'相同正文'}]); body.button('在记忆列表中定位').click();
  assert.match(body.textContent,/无法核对原编号/);
});

test('窄屏静态约束、原生键盘控件及回复区无入口', ()=>{
  assert.match(css,/#mem-usage, \.turn-evidence\s*\{[^}]*overflow-wrap: anywhere/);
  assert.match(css,/#mem-usage select\s*\{[^}]*min-width: 0;[^}]*max-width: 100%/);
  assert.match(usageHtml,/<summary aria-controls="mem-usage-body">/);
  assert.ok(html.indexOf(usageHtml)>html.indexOf('id="view-memory"') && html.indexOf(usageHtml)<html.indexOf('id="mem-tools"'));
  assert.doesNotMatch(section('async function loadHistory(', 'async function pollFeed('),/readTurnEvidence|当轮依据|\.turn-evidence/);
});

// 独立执行正式 PI 状态渲染和立即同步回调。只提供合成返回值，不注入 fetch 或任何账号数据。
function piFixture() {
  const nodes = new Map([...html.matchAll(/id="(pi-[\w-]+)"/g)].map(([,id])=>['#'+id,{
    addEventListener(type,fn) { this[type]=fn; },
  }]));
  const $=id=>nodes.get(id), button=$('#pi-sync'), result=$('#pi-sync-result'), status=$('#pi-status');
  const toasts=[], calls=[];
  let response;
  const render=new Script(section('let piInfo = null', 'function piCreds()') +
    section('$("#pi-sync").addEventListener', '$("#pi-signout").addEventListener') + '\nrenderPI').runInNewContext({
    $, document:{activeElement:null}, toast:(text,error)=>toasts.push({text,error}),
    hintToast:text=>toasts.push({text,error:true,hint:true}),
    api:async (path,body)=>{calls.push([path,JSON.stringify(body)]);return response;},
  });
  async function sync(data) {
    response=data; toasts.length=0;
    const done=button.click({currentTarget:button});
    assert.equal(result.textContent,'请稍候…'); assert.equal(button.disabled,true);
    await done;
    assert.equal(button.disabled,false); assert.deepEqual(calls.splice(0),[['/api/pi/sync','{}']]);
    return toasts[0];
  }
  return {render,sync,result,status};
}

test('PI 记忆队列不可读：登录与未登录、错误与同步中均保留独立任务数，手动反馈不报绿', async ()=>{
  const {render,sync,status,result}=piFixture();
  for (const tasks_unsent of [0,1]) for (const extra of [{},{syncing:true},{last_error:'合成错误'},{syncing:true,last_error:'合成错误'}]) {
    const data={active:true,pending:-1,tasks_unsent,...extra};
    const check=(node)=>{
      assert.match(node.textContent,/记忆队列暂时无法读取/);
      assert.ok(node.textContent.includes(`${tasks_unsent} 个任务待同步`));
      assert.doesNotMatch(node.textContent,/-\d|暂无待同步|已同步|条记忆暂存/);
      if(extra.syncing) assert.match(node.textContent,/正在同步/);
      if(extra.last_error) assert.match(node.textContent,/同步失败：合成错误/);
      assert.ok(node.className.endsWith(extra.last_error?' neg':' warn'));
    };
    for(const key_builtin of [true,false]) {
      render({...data,key_builtin,signed_in:false}); check(status); assert.match(status.textContent,/未登录/);
    }
    const toast=await sync({...data,signed_in:true}); check(status); check(result);
    assert.match(status.textContent,/已登录/); assert.equal(toast.text,result.textContent);
    assert.equal(toast.error,true); assert.equal(!!toast.hint,!extra.last_error);
  }
  render({signed_in:true,pending:-2,tasks_unsent:1}); assert.match(status.textContent,/无法读取.*1 个任务/);
  render({signed_in:true,pending:0,tasks_unsent:0}); assert.equal(result.textContent,'');
});

test('PI 正常数值：空、积压、同步中、失败与本机暂存保持原反馈，刷新告警清除旧成功提示', async ()=>{
  const {render,sync,status,result}=piFixture();
  const online={signed_in:true,pending:0,tasks_unsent:0};
  assert.equal(await sync(online),undefined);
  assert.match(status.textContent,/记忆和任务暂无待同步/); assert.equal(status.className,'pi-status ok');
  assert.equal(result.textContent,'已同步'); assert.equal(result.className,'test-result ok');
  render({...online,pending:-1}); assert.equal(result.textContent,''); assert.doesNotMatch(result.className,/ok/);
  const toast=await sync({...online,pending:2,tasks_unsent:1});
  assert.match(status.textContent,/待同步：2 条记忆，1 个任务/); assert.equal(result.className,'test-result warn');
  assert.deepEqual(toast,{text:'还有 2 条记忆和 1 个任务待同步。',error:false});
  render({...online,tasks_unsent:1}); assert.match(status.textContent,/待同步：0 条记忆，1 个任务/);
  render({...online,syncing:true}); assert.match(status.textContent,/正在同步/);
  await sync({...online,last_error:'合成错误'}); assert.equal(result.className,'test-result neg');
  assert.match(status.textContent,/同步没成功：合成错误/); assert.equal(result.textContent,'同步失败：合成错误');
  render({active:true,signed_in:false,pending:3}); assert.match(status.textContent,/3 条记忆暂存本机/);
});

// 真浏览器只在显式传 --browser 时启用：临时配置、管道控制、离线 about:blank、只插入测试片段。
if (process.argv.includes('--browser')) test('320 / 390 px：键盘展开两入口、选轮、刷新与长编号不横溢', async ()=>{
  assert.ok(process.env.CHROME_PATH, '须指定本机隔离浏览器 CHROME_PATH');
  // Edge 也会上报内嵌的折叠箭头。只放行该样式中的原图，不忽略其他资源请求。
  const arrow = css.match(/\.reasoning summary::after\s*\{[^}]*?mask:\s*url\("(data:image\/svg\+xml,[^"]+)"\)/)?.[1];
  const {default:puppeteer}=await import('puppeteer-core');
  const browser=await puppeteer.launch({executablePath:process.env.CHROME_PATH,headless:true,pipe:true,
    args:['--disable-gpu','--disable-background-networking','--disable-sync','--disable-extensions','--no-first-run',
      '--disable-component-update','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND']});
  try {
    for(const width of [320,390]) {
      const page=await browser.newPage(), unexpected=[];
      await page.setViewport({width,height:800});
      await page.setOfflineMode(true); await page.setRequestInterception(true);
      page.on('request',req=>{
        if (arrow && req.resourceType()==='image' && req.url()===arrow) return req.continue();
        unexpected.push(req.url()); return req.abort();
      });
      page.on('pageerror',err=>unexpected.push(err.message));
      await page.setContent(`<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
        <style>${[css,web('light.css'),web('flow.css')].join('\n')}</style>
        <body data-view="memory"><div class="memory-main">${usageHtml}</div><div id="task-now" hidden></div></body>`);
      await page.evaluate((history,record,process)=>{
        window.calls=[];
        window.fetch=async (path,opts)=>{
          calls.push([path,opts.method||'GET',opts.body!==undefined]);
          const data=path==='/api/history'?history:path==='/api/tasks/b'?process:record;
          return {ok:true,json:async()=>data};
        };
      },history,detail('b','recorded',[{...ref,id:'long-id-'.repeat(60)}]),detail('b'));
      await page.addScriptTag({content:`window.app = (()=>{${source.slice(0,source.lastIndexOf('({renderTask,'))}return {renderTask};})();`});
      const key = async (selector,key='Enter')=>{await page.focus(selector);await page.keyboard.press(key);};
      const fits = async selector=>assert.ok(await page.$eval(selector,node=>
        node.scrollWidth<=node.clientWidth+1 && node.getBoundingClientRect().right<=innerWidth+1 &&
        [...node.querySelectorAll('button,select,li')].every(n=>n.getBoundingClientRect().right<=innerWidth+1)),`${selector} 在 ${width}px 横溢`);
      await key('#mem-usage summary'); await page.waitForSelector('#mem-usage select',{visible:true});
      await page.focus('#mem-usage select'); await page.keyboard.press('ArrowDown'); await page.keyboard.press('Tab');
      assert.equal(await page.evaluate(()=>document.activeElement.textContent),'查看当轮依据');
      await page.keyboard.press('Enter'); await page.waitForSelector('#mem-usage li',{visible:true}); await fits('#mem-usage');
      await key('#mem-usage summary','Space');
      await page.evaluate(()=>{
        document.body.dataset.view='tasks';document.querySelector('.memory-main').hidden=true;
        const box=document.querySelector('#task-now');box.hidden=false;
        box.append(app.renderTask({task_id:'b',goal:'合成任务',status:'completed',created:1}));
      });
      await key('.task-events summary'); await page.waitForSelector('details.turn-evidence summary',{visible:true});
      await key('details.turn-evidence summary','Space'); await page.waitForSelector('#task-now .turn-evidence li',{visible:true});
      await key('#task-now .turn-evidence button'); await page.waitForFunction(()=>window.calls.length===5);
      await fits('#task-now');
      const evidence='/api/tasks/b?evidence=true';
      assert.deepEqual(await page.evaluate(()=>window.calls),['/api/history',evidence,'/api/tasks/b',evidence,evidence].map(path=>[path,'GET',false]));
      assert.deepEqual(unexpected,[]); await page.close();
    }
  } finally { await browser.close(); }
});
