'use strict';
// 原型数据仅在本页存活。通话和记忆的模拟器取自同仓 v7。
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const body = document.body, root = document.documentElement;
const params = new URLSearchParams(location.search);
const names = {letter:'对话', work:'她的事', self:'她自己', set:'设置'};
const periods = {
  night:['守夜','living_night','在读书',30], day:['破晓','living_dusk','看窗外',100],
  morning:['晨曦','living_day','浇花',167], noon:['白昼','living_day','整理笔记',253]
};
function autoPeriod(h = new Date().getHours()) {
  return h >= 19 || h < 5 ? 'night' : h < 7 || h >= 17 ? 'day' : h < 10 ? 'morning' : 'noon';
}
let view = 'home', beforeSea = 'home', choice = 'auto', mark = 'soft', pending = 0;
function updateBrand() {
  $('#brand-icon').src = logo(root.dataset.p + (pending ? '-think' : ''),mark);
}
function setPeriod(key) {
  choice = Object.hasOwn(periods,key) ? key : 'auto';
  const p = choice === 'auto' ? autoPeriod() : choice;
  const [label,room,activity,x] = periods[p];
  root.dataset.p = p;
  body.style.setProperty('--image',`url('${art.rooms[room]}')`);
  $('#period span').textContent = label;
  $('#where').textContent = `客厅 · ${activity}`;
  $('#doing').textContent = activity;
  $('#sun').style.transform = `translate(${x-12}px,${74-302*x/360*(1-x/360)}px)`;
  $$('.times button').forEach(b => b.classList.toggle('on',b.dataset.p === choice));
  updateBrand();
  if ($('#logos').open) showMarks();
}
function showMarks() {
  const p = root.dataset.p;
  $('#logos h2 span').textContent = periods[p][0];
  $('#variants').replaceChildren();
  for (const [id,label] of [['base','原版羽化'],['v7','v7'],['soft','流光']]) {
    const b = document.createElement('button'); b.textContent = label;
    b.classList.toggle('on',mark === id);
    for (const w of [148,40]) {
      const img = new Image(w,w); img.alt = ''; img.src = logo(p,id); b.append(img);
    }
    b.onclick = () => { mark = id; updateBrand(); $('#logos').close(); };
    $('#variants').append(b);
  }
}
let introTimer;
function playIntro() {
  if (voice.on) hangUp();
  lab(false); go('home');
  const veil = $('#intro'), home = $('#brand-icon');
  const icon = new Image(176,176);
  veil.querySelector('img').replaceWith(icon);
  icon.alt = '';
  // 每次分配独立 SVG 实例，使一次性的破晓升起从头开始。
  icon.src = logo('day-rise',mark) + encodeURIComponent(`<!--${performance.now()}-->`);
  home.style.opacity = 0; veil.hidden = false; veil.classList.remove('out');
  clearTimeout(introTimer);
  function settle() {
    clearTimeout(introTimer);
    const a = icon.getBoundingClientRect(), b = home.getBoundingClientRect();
    veil.classList.add('out');
    const fly = icon.animate([{transform:'none'}, {transform:`translate(${b.left-a.left}px,${b.top-a.top}px) scale(${b.width/a.width})`}], {duration:890,easing:'cubic-bezier(.2,.8,.2,1)',fill:'both'});
    fly.onfinish = () => { home.style.opacity = ''; veil.hidden = true; };
  }
  veil.querySelector('button').onclick = settle;
  introTimer = setTimeout(settle,3400);
}

// 功能栏和页面只有一个停靠坐标。换边时按真实前后位置移动，阅读方向不翻转。
const dock = $('#dock'), rail = $('#rail');
function side(to) {
  const from = dock.getBoundingClientRect().left, start = rail.getBoundingClientRect().left;
  dock.style.translate = '';
  dock.getAnimations().forEach(a => a.cancel());
  rail.getAnimations().filter(a => a.id === 'cross').forEach(a => a.cancel());
  body.dataset.side = to;
  placeTab();
  $('#side').ariaLabel = to === 'left' ? '停靠到右边' : '停靠到左边';
  const distance = from-dock.getBoundingClientRect().left;
  const offset = start-rail.getBoundingClientRect().left-distance;
  const timing = {duration:510,easing:'cubic-bezier(.35,0,.16,1)',id:'cross'};
  dock.animate([{translate:`${distance}px`},{translate:'0px'}],timing);
  rail.animate([{translate:`${offset}px`},{translate:'0px'}],timing);
  if (offset) $('#paper').animate([{opacity:1},{opacity:.18},{opacity:1}],timing);
}
let dragX, dragged = false;
$('#side').onpointerdown = e => { dragX = e.clientX; dragged = false; e.currentTarget.setPointerCapture(e.pointerId); };
$('#side').onpointermove = e => {
  if (dragX == null || Math.abs(e.clientX-dragX)<6) return;
  dragged = true;
  const bound = innerWidth - dock.offsetWidth - 2*parseFloat(getComputedStyle(body).getPropertyValue('--edge'));
  const shift = body.dataset.side === 'left' ? Math.min(bound,Math.max(0,e.clientX-dragX)) : Math.max(-bound,Math.min(0,e.clientX-dragX));
  dock.style.translate = `${shift}px`;
};
$('#side').onpointerup = e => {
  dragX = null;
  if (dragged) side(e.clientX < innerWidth/2 ? 'left' : 'right');
};
$('#side').onpointercancel = () => { dragX = null; dock.style.translate = ''; };
$('#side').onclick = e => { if (!e.detail || !dragged) side(body.dataset.side === 'left' ? 'right' : 'left'); };
let closing;
function go(next) {
  if (voice.on && next !== 'home') return;
  clearTimeout(closing);
  clearTimeout(rehearsal); rehearsal = null;
  const wasOpen = body.classList.contains('expanded');
  dock.classList.toggle('closing',wasOpen && next==='home');
  if (wasOpen && next==='home') closing = setTimeout(() => dock.classList.remove('closing'),350);
  if (next === 'sea' && view !== 'sea') beforeSea = view;
  if (view === 'sea' && next !== 'sea') { clearInterval(sea.growing); window.MemFish?.stop(); }
  lab(false);
  view = next; body.dataset.view = next;
  const expanded = Object.hasOwn(names,next);
  if (expanded) dock.style.setProperty('--panel-size',next==='set' ? '632px' : '552px');
  body.classList.toggle('expanded',expanded);
  body.classList.toggle('arriving',expanded && !wasOpen);
  body.classList.toggle('in-sea',next==='sea');
  $('#paper').inert = !expanded;
  $('#sub').hidden = true;
  bloom(false,true);
  $$('.pane').forEach(el => { el.hidden = el.id !== next; });
  $$('[data-go]').forEach(b => b.setAttribute('aria-pressed',b.dataset.go === next));
  $('h1').textContent = names[next] || '';
  if (next==='set') placeTab();
  if (next==='sea') enterSea();
  if (next==='letter') { syncDraft(); $('#msgs').scrollTop = $('#msgs').scrollHeight; }
  if (next==='home') syncDraft();
}
$$('[data-go]').forEach(b => b.onclick = () => go(view===b.dataset.go ? 'home' : b.dataset.go));
$('#close').onclick = () => go('home');
$('#sea-back').onclick = () => go(beforeSea);
$('[data-open]').onclick = () => go('work');

// 共用一份草稿，弹出对话页面时主界面输入和字幕一并退场。
const xi = $('#xi'), bloom = AxLight.bloom(xi);
let timer, rehearsal, caption, draft = '', replyIndex = 0;
const rooms = [{list:TALK.slice(),draft:''}];
let thread = rooms[0];
function showInput(open) {
  if (view !== 'home' || voice.on || !$('#intro').hidden) return;
  if (open) $('#sub').hidden = true;
  bloom(open || !!draft || $('#composer').matches(':focus-within'));
}
function preview(mode) {
  if (voice.on) hangUp();
  go('home'); xi.dataset.motion = mode;
  $$('button[data-motion]').forEach(b => b.classList.toggle('on',b.dataset.motion===mode));
  bloom(false,true); bloom(true);
  rehearsal = setTimeout(() => { rehearsal = null; showInput(xi.matches(':hover')); },2100);
}
function wake() {
  body.classList.remove('idle'); clearTimeout(timer);
  timer = setTimeout(() => { body.classList.add('idle'); showInput(false); },4200);
}
window.addEventListener('pointermove',e => {
  wake();
  const near = innerHeight-e.clientY < 176;
  body.classList.toggle('near-bottom',near);
  if (e.pointerType==='touch' || rehearsal || !$('#lab').hidden || $('#logos').open) return;
  showInput((near && Math.abs(e.clientX-innerWidth/2) < xi.clientWidth/2+18) || xi.contains(e.target));
});
document.addEventListener('pointerleave',() => { if (!rehearsal) showInput(false); });
document.addEventListener('pointerdown', e => {
  wake();
  if (!e.target.closest('#lab,.tools')) lab(false);
  if (!xi.contains(e.target)) requestAnimationFrame(() => { if (!rehearsal) showInput(false); });
});
function say(text) {
  if (view !== 'home' || voice.on) return;
  clearTimeout(caption);
  if (!draft && !$('#composer').matches(':focus-within')) bloom(false);
  $('#sub').textContent = text; $('#sub').hidden = false;
  caption = setTimeout(() => { $('#sub').hidden = true; },5200);
}
$('#sub').onclick = () => go('letter');
function wireComposer(form, submit) {
  const input = form.querySelector('textarea,input');
  input.onkeydown = e => {
    if (e.key==='Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
  };
  form.onsubmit = e => {
    e.preventDefault(); const text = input.value.trim();
    if (!text) return;
    input.value = ''; input.dispatchEvent(new Event('input')); submit(text);
  };
}
function syncDraft() {
  for (const input of $$('.entry textarea')) {
    if (input.value !== draft) input.value = draft;
    input.style.height = 'auto';
    if (input.scrollHeight) input.style.height = `${Math.min(134,input.scrollHeight)}px`;
    input.form.classList.toggle('has-text',!!draft.trim());
  }
}
for (const form of $$('.entry')) {
  form.append($('#write').content.cloneNode(true));
  const ta = form.querySelector('textarea');
  ta.oninput = () => { thread.draft = draft = ta.value; syncDraft(); };
  form.querySelector('.more').onclick = () => { go('letter'); $('#letter textarea').focus(); };
  wireComposer(form,send);
}
$('#composer .call').id = 'call'; $('#letter .call').dataset.call = '';
$('.seed').onclick = () => { showInput(true); $('#composer textarea').focus(); };
$('#composer').onfocusin = () => showInput(true);
$('#composer').onfocusout = () => requestAnimationFrame(() => showInput(xi.matches(':hover')));
xi.onpointermove = e => xi.style.setProperty('--lx',`${e.clientX-xi.getBoundingClientRect().left}px`);
function message(m) {
  const node = document.createElement('div');
  node.className = `msg ${m.me ? 'me' : m.wait ? 'pending' : 'her'}`;
  node.textContent = m.me || m.her || '✦';
  if (m.note) { const note = document.createElement('small'); note.textContent = `✧　${m.note}`; node.append(note); }
  $('#msgs').append(node); $('#msgs').scrollTop = $('#msgs').scrollHeight;
  return node;
}
function switchThread(target) {
  thread = target; draft = target.draft; syncDraft(); $('#threads').hidden = true;
  $('#msgs').replaceChildren(); thread.list.filter(m => !m.day).forEach(message);
}
$('#history').onclick = () => {
  const box = $('#threads'); box.hidden = !box.hidden; box.replaceChildren();
  rooms.forEach(t => {
    const b = document.createElement('button'); b.textContent = t.list.find(m => m.me)?.me || '新对话';
    b.onclick = () => switchThread(t); box.append(b);
  });
};
$('#new').onclick = () => { rooms.unshift({list:[],draft:''}); switchThread(rooms[0]); $('#letter textarea').focus(); };
function send(text) {
  const target = thread, mine = {me:text}, wait = {wait:true};
  target.list.push(mine,wait); message(mine); message(wait);
  pending++; updateBrand();
  if (view==='home') { $('#composer textarea').blur(); bloom(false); }
  setTimeout(() => {
    const reply = REPLIES[replyIndex++%REPLIES.length];
    const pos = target.list.indexOf(wait);
    target.list[pos] = {her:reply}; pending--; updateBrand();
    if (target !== thread) return;
    const node = $('#msgs').children[pos - Number(!!target.list[0].day)];
    node.className = 'msg her'; node.textContent = '';
    let index = 0;
    const interval = setInterval(() => {
      node.textContent = reply.slice(0,++index);
      if (node.isConnected) $('#msgs').scrollTop = $('#msgs').scrollHeight;
      if (index >= reply.length) clearInterval(interval);
    },42);
    say(reply);
  },1500);
}

// 她的事：决定、暂停和撤销只影响示例任务。
const tasks = [
  ['修复记忆页加载慢的问题','副本测试已通过，等你确认后应用。'],
  ['试用一个新的模型服务商','预计花费 ¥2，超出后停止。'],
  ['停用三条记错的偏好','咖啡加糖、周末早起、喜欢长回答。保留当时的原话。']
];
function workCount() {
  $('#work-count').textContent = `${tasks.filter(t=>!t[2]).length} 件待定　·　${$$('#jobs .task:not(.paused)').length} 件进行中`;
}
function drawDecisions() {
  $('#decisions').replaceChildren();
  for (const t of tasks) {
    const item = document.createElement('div'); item.className = 'task';
    item.innerHTML = `<b>${t[0]}</b><p>${t[2] || t[1]}</p>`;
    for (const action of t[2] ? ['撤销'] : ['同意','暂缓','不同意']) {
      const b = document.createElement('button'); b.textContent = action;
      b.onclick = () => { t[2] = action === '撤销' ? '' : `已选择：${action}`; drawDecisions(); };
      item.append(b);
    }
    $('#decisions').append(item);
  }
  workCount();
}
for (const [title,pct] of [['整理本周记忆',60],['写周报初稿',30]]) {
  const job = document.createElement('div'); job.className = 'task';
  job.innerHTML = `${title}　${pct}%<div class="progress"><i style="width:${pct}%"></i></div><button>暂停</button>`;
  job.querySelector('button').onclick = e => {
    e.target.textContent = job.classList.toggle('paused') ? '继续' : '暂停'; workCount();
  };
  $('#jobs').append(job);
}

// 按类型生成原型控件。分类切换只显隐内容，保留选择、焦点和同一个滑动标记。
const groups = {
  模型:[['模型服务'],['服务商',['云端 · 默认','云端 · 备用','本机']],['模型',['自动','通用','推理']],['连接','测试连接','上次正常 · 38 tok/s'],['本机'],['本机大脑',true,'7B · 显存占用 5.8 GB'],['本机语音',false],['使用记录'],['对话','12:40 · 1.2 秒'],['记忆整理','11:05 · 8.4 秒']],
  声音:[['朗读'],['自动朗读',true],['音色',['温柔女声','清亮女声','中性声']],['语速',['1.0 倍','0.8 倍','1.2 倍']],['通话'],['实时语音',true],['说话时打断',true],['识别',['本机','云端']]],
  能力:[['文件与权限'],['工作文件夹','远黛工作区'],['删除文件','每次询问'],['联网搜索',true],['图像生成',false],['扩展'],['MCP 服务','2 个','文件系统、日历'],['Skills','4 个','周报、记账、翻译、提醒'],['向量服务',['本机','云端'],'记忆搜索']],
  显示:[['外观'],['天色','times'],['对话框',['破晓','星露','引力']],['功能栏',['左侧','右侧']],['开场动画',true],['开机进入房间',true],['形象'],['UE5 形象','关闭'],['摄像头','关闭']],
  账号:[['账号与同步'],['账号','原型账号'],['同步间隔',['5 分钟','15 分钟','1 小时']],['网络'],['代理',['直连','系统代理']]],
  评估:[['模型试用记录'],['云端 · 默认','38 tok/s','上周 3 次'],['云端 · 备用','21 tok/s','上周 2 次'],['本机 · 7B','8 tok/s','上周 1 次'],['测试'],['界面体检','三种宽度'],['最近全量测试','214 项通过 · 1 项跳过']]
};
function control([label,value,hint]) {
  if (value===undefined) { const title = document.createElement('h3'); title.textContent = label; return title; }
  const row = document.createElement('div'); row.className = 'row';
  row.innerHTML = `<div>${label}${hint ? `<small>${hint}</small>` : ''}</div>`;
  if (Array.isArray(value)) {
    const select = document.createElement('select'); select.ariaLabel = label;
    value.forEach(option => select.add(new Option(option)));
    if (label==='功能栏') select.onchange = () => side(select.selectedIndex ? 'right':'left');
    if (label==='对话框') select.onchange = () => preview(['dawn','dew','gravity'][select.selectedIndex]);
    row.append(select);
  } else if (typeof value==='boolean') {
    const sw = document.createElement('button'); sw.className = 'sw'; sw.role = 'switch'; sw.ariaLabel = label; sw.ariaChecked = String(value);
    sw.onclick = () => { sw.ariaChecked = String(sw.ariaChecked !== 'true'); }; row.append(sw);
  } else if (value==='times') row.innerHTML = '<div class="times ax-light"></div>';
  else if (value==='测试连接') {
    const test = document.createElement('button'); test.textContent = value;
    test.onclick = () => { test.textContent = '测试中…'; setTimeout(() => { test.textContent = '正常 · 38 tok/s'; },700); }; row.append(test);
  } else { const status = document.createElement('em'); status.textContent = value; row.append(status); }
  return row;
}
const nav = $('#set-nav');
nav.append(document.createElement('i'));
function placeTab() {
  const button = nav.querySelector('[aria-pressed=true]');
  if (!button || !nav.offsetWidth) return;
  const x = button.offsetLeft+(button.offsetWidth-20)/2;
  nav.firstChild.style.transform = `translate(${x}px,${button.offsetTop+button.offsetHeight-3}px)`;
  $('select[aria-label="功能栏"]').selectedIndex = Number(body.dataset.side==='right');
  $('select[aria-label="对话框"]').selectedIndex = ['dawn','dew','gravity'].indexOf(xi.dataset.motion);
}
for (const [label,rows] of Object.entries(groups)) {
  const section = document.createElement('section'), tab = document.createElement('button');
  tab.textContent = label; section.append(...rows.map(control));
  section.hidden = label !== '模型'; tab.setAttribute('aria-pressed',!section.hidden);
  tab.onclick = () => {
    $$('#set-nav button').forEach(b => b.setAttribute('aria-pressed',b===tab));
    $$('#settings section').forEach(el => { el.hidden = el!==section; });
    $('#settings').scrollTop = 0; placeTab();
  };
  nav.append(tab); $('#settings').append(section);
}
new ResizeObserver(placeTab).observe(nav);
$('#learning').append(control(['自主上网',true,'本周浏览 14 页，采纳 6 条']));

function lab(open) {
  $('#lab').hidden = !open;
  $('#lab-toggle').setAttribute('aria-expanded',open);
}
function init() {
  $$('button svg').forEach(icon => icon.setAttribute('viewBox','0 0 24 24'));
  for (const parent of $$('.times')) {
    for (const [p,[name]] of Object.entries({auto:['自动'],...periods})) {
      const b = document.createElement('button'); b.textContent = name; b.dataset.p = p;
      b.onclick = () => setPeriod(p);
      parent.append(b);
    }
  }
  $$('.ax-light').forEach(AxLight.track);
  $('#period').onclick = () => { const all = Object.keys(periods); setPeriod(all[(all.indexOf(root.dataset.p)+1)%4]); };
  $('#lab-toggle').onclick = () => lab($('#lab').hidden);
  $('#compare').onclick = () => { lab(false); $('#logos').showModal(); showMarks(); };
  $$('button[data-motion]').forEach(b => b.onclick = () => preview(b.dataset.motion));
  $('#replay').onclick = () => preview(xi.dataset.motion);
  const mode = params.get('motion');
  if (['dew','dawn','gravity'].includes(mode)) xi.dataset.motion = mode;
  $(`button[data-motion="${xi.dataset.motion}"]`).classList.add('on');
  $('#p-n').textContent = nFromRange(+$('#p-range').value);
  switchThread(thread); drawDecisions(); setPeriod(params.get('p'));
  setInterval(() => { if (choice==='auto' && autoPeriod()!==root.dataset.p) setPeriod('auto'); },60000);
  if (params.get('side')==='right') side('right');
  const dest = params.get('go');
  if (params.has('nointro') || dest) $('#intro').hidden = true; else playIntro();
  if (dest==='sea' || Object.hasOwn(names,dest)) go(dest);
  wake();
}
window.addEventListener('keydown', e => {
  wake();
  if ($('#logos').open) return;
  if (!$('#intro').hidden) { if (e.key==='Escape') $('#intro button').click(); return; }
  if (e.key==='Escape') {
    if (!$('#lab').hidden) lab(false);
    else if (voice.on) hangUp();
    else if (view==='sea' && $('#sea-card').classList.contains('on')) window.MemFish.pick(null);
    else { document.activeElement.blur(); go(view==='sea' ? beforeSea : 'home'); }
  } else if (e.key===' ' && !e.repeat && !e.target.closest('button,textarea,input,select,summary') && view!=='sea') {
    e.preventDefault(); voice.on ? hangUp() : startCall();
  }
});
