import fs from 'node:fs/promises';

// 只在 run_isolated_layout.py 完成隔离校验后调用。逐宽度汇总，不让首个问题遮住后面的结果。
export async function auditInteractions(page, width) {
  const issues = [];
  const intro = await page.evaluate(() => {
    const cover = [...document.body.children].find(e => {
      const style = getComputedStyle(e);
      return style.position === 'fixed' && e.offsetWidth >= innerWidth && e.offsetHeight >= innerHeight &&
        style.visibility !== 'hidden' && style.opacity === '1' && style.backgroundColor.startsWith('rgb(');
    });
    return cover ? getComputedStyle(cover).backgroundColor : '';
  });
  if (intro.startsWith('rgb(')) issues.push(`网页开场整屏不透明：${intro}`);
  await page.waitForFunction(() => state && document.querySelector('#messages .msg'));
  if (!await page.evaluate(async () => {
    if (!await window.yuandaiRoomReady) return false;
    const readyAt = performance.now();
    const stage = document.querySelector('#stage-img');
    const entries = await new Promise(resolve => {
      const observer = new PerformanceObserver(list => {
        observer.disconnect(); clearTimeout(timer); resolve(list.getEntries());
      });
      observer.observe({type:'element', buffered:true});
      const timer = setTimeout(() => { observer.disconnect(); resolve([]); }, 1500);
    });
    return entries.some(e => e.element === stage && e.url.endsWith(stage.dataset.src) && e.renderTime > 0 && e.renderTime <= readyAt);
  })) issues.push('首屏就绪时没有当前房间底图的绘制记录');
  await page.evaluate(() => {
    state.configured = true;
    document.querySelector('#welcome').hidden = true;
    window.yuandaiOpen('her');
    document.body.classList.add('frameless');
    for (const id of ['winctl', 'win-drag', 'win-edges']) document.getElementById(id).hidden = false;
  });
  await page.mouse.move(width / 2, 260);
  await page.waitForFunction(() => +getComputedStyle(document.querySelector('#winctl')).opacity === 0);
  const tools = await page.evaluate(() => [...document.querySelectorAll('.topbar button:not(#presence)')].filter(b =>
    b.offsetWidth && b.checkVisibility({checkOpacity:true, checkVisibilityCSS:true})).map(b => b.textContent.trim()));
  if (tools.length) issues.push(`房间按钮收起后仍显示：${tools.join('、')}`);

  const draft = '一二三四五六七八九十'.repeat(2) + '一二三四五六';
  await page.mouse.move(width / 2, page.viewport().height - 35);
  await page.waitForFunction(() => !document.querySelector('#composer').inert);
  await page.focus('#input');
  await page.keyboard.sendCharacter(draft);
  // 点击前开始逐帧量，用居中偏差检查，既覆盖移动中也覆盖收起后的第一帧。
  await page.evaluate(() => {
    const sample = {max:0};
    window.__homeSample = sample;
    function measure() {
      if (atHome()) {
        const r = document.querySelector('#xi').getBoundingClientRect();
        sample.max = Math.max(sample.max, Math.abs(r.left + r.width / 2 - innerWidth / 2));
      }
      sample.id = requestAnimationFrame(measure);
    }
    measure();
  });
  const swap = async () => {
    const left = await page.$eval('body', b => b.classList.contains('letter-left'));
    await page.click('#dock-side');
    await page.waitForFunction(wasLeft => document.body.classList.contains('letter-left') !== wasLeft, {}, left);
  };
  const settled = () => page.waitForFunction(() => !document.getAnimations().some(a => a.id === 'cross' && a.playState === 'running'));
  await swap();
  await settled();
  const drag = await page.$eval('#dock-side', b => {
    const r = b.getBoundingClientRect();
    return {x:r.left+r.width/2, y:r.top+r.height/2};
  });
  await page.mouse.move(drag.x, drag.y);
  await page.mouse.down();
  await page.mouse.move(width-drag.x, drag.y, {steps:12});
  await page.mouse.up();
  await settled();
  const afterDrag = await page.$eval('#dock-side', b => {
    const r = b.getBoundingClientRect();
    return r.left + r.width / 2;
  });
  if (Math.abs(afterDrag - (width - drag.x)) > 2) issues.push('拖动换边后功能栏没有停在另一侧');
  await page.click('.nav[data-view=chat]');
  await page.waitForSelector('body:not(.mode-her)[data-view=chat] #input', {visible:true});
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const field = await page.$eval('#input', t => ({height:t.clientHeight, need:t.scrollHeight, value:t.value, font:parseFloat(getComputedStyle(t).fontSize)}));
  if (field.font < 16) issues.push('输入字体过小');
  if (field.need > field.height + 1 && field.height < 220) issues.push(`草稿切页后高度不足：${field.height}/${field.need}px`);
  if (field.value !== draft) issues.push('切页丢失草稿');
  await swap();
  await page.keyboard.press('Escape');
  await page.waitForSelector('body.mode-her[data-view=chat]');
  await settled();
  const offset = await page.evaluate(async () => {
    await new Promise(resolve => requestAnimationFrame(resolve));
    const s = window.__homeSample;
    cancelAnimationFrame(s.id);
    delete window.__homeSample;
    return s.max;
  });
  if (offset > 1) issues.push(`换边时房间输入框偏离中心最多 ${Math.round(offset)}px`);
  const gear = '.nav[data-view=settings]';
  const offCenter = await page.$eval(`${gear} svg`, svg => {
    const r = svg.getBBox(), v = svg.viewBox.baseVal;
    return Math.abs(r.x + r.width / 2 - v.x - v.width / 2) > .25;
  });
  if (offCenter) issues.push('设置齿轮偏心');
  await page.keyboard.down('Control');
  await page.keyboard.press('k');
  await page.keyboard.up('Control');
  await page.waitForSelector('#pal-input', {visible:true});
  await page.keyboard.sendCharacter('语音对话');
  await page.keyboard.press('Enter');
  await page.waitForSelector('#voice-card', {visible:true});
  await page.waitForSelector('#v-chat-voice option');
  await page.locator('.set-group[data-group=look]').click();
  await page.locator('.set-group[data-group=voice]').click();
  if (!await page.$eval('#voice-card', e => e.offsetHeight > 0)) {
    issues.push('搜索进入语音对话后切换大类，返回声音丢失子页');
    await page.locator('.set-tab[data-tab=voice-chat]').click();
  }
  await page.evaluate(() => {
    window.__selectHits = [];
    document.querySelector('#voice-card').addEventListener('click', e => {
      if (e.target.matches('select')) { window.__selectHits.push(e.target.id); e.preventDefault(); }
    }, true);
  });
  for (const id of ['v-chat-voice-help', 'v-start-help', 'v-turn-wait-hint', 'v-ready-help']) {
    await page.locator(`#${id}`).setTimeout(5000).click();
  }
  const hits = await page.evaluate(() => window.__selectHits);
  if (hits.length) issues.push(`点说明触发下拉框：${hits.join('、')}`);
  await page.locator('.set-group[data-group=models]').click();
  await page.locator('.set-tab[data-tab=brain]').click();
  await page.locator('.set-tab[data-tab=model]').click();
  if (!await page.$eval('#set-tabs', bar => bar.offsetHeight > 0)) issues.push('模型概览隐藏子页导航');
  await page.locator('#version-link').click();
  if (!await page.$eval('#update-check', b => {
    const r = b.getBoundingClientRect();
    return b === document.activeElement && b.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2));
  })) issues.push('版本与更新没有定位到可用的检查按钮');
  if (!await page.evaluate(() => {
    const monday = new Date(2026,11,14,12), saturday = new Date(2026,11,12,12);
    return dayLabel(+saturday/1000,monday) === '2026 年 12 月' && dayLabel(+monday/1000,new Date(2026,11,20)) === '本周';
  })) issues.push('任务历史的周界不是周一零点');
  await page.evaluate(() => {
    window.yuandaiOpen('chat');
    clearMessages();
    document.querySelector('#input').value = ''; autoGrow();
    const model = 'Qwen/Qwen3.5-397B-A17B-Instruct-2026-12-14';
    Object.assign(state.settings, {model, provider:'example'});
    state.providers.push({id:'example', name:'工作室接口'});
    updateSwitcher();
    addUser('周六去公园，几点出发合适？', false);
    const turn = addAssistant();
    const stats = {model, in:2100, out:132, reused:300, input_total:2100, total:5.4, tps:31.7, verify_calls:2,
      stages:[{name:'执行', text:'查询路线', outcome:'used'}]};
    handleEvent(turn, {type:'done', ok:true, stats, seconds:5.4, task_id:'fixture', answer:'周六下午两点出发，沿河走到公园大约需要半小时。'});
    addUser('如果下雨呢？', false);
    handleEvent(addAssistant(), {type:'done', ok:true, stats:{...stats, in:421, input_total:421, out:36, total:1.8, tps:24.3}, task_id:'fixture-2', answer:'可以改去公园对面的美术馆。'});
  });
  if (width > 760) {
    const flash = await page.evaluate(async () => {
      const side = document.querySelector('#chat-side');
      return new Promise(resolve => {
        let peak = 0;
        function frame() {
          const css = getComputedStyle(side);
          if (css.visibility === 'visible') peak = Math.max(peak, +css.opacity);
          if (side.getAnimations().some(a => a.playState === 'running')) requestAnimationFrame(frame);
          else resolve(peak);
        }
        requestAnimationFrame(frame);
      });
    });
    if (flash > .01) issues.push(`从设置返回对话时历史层闪现，最大不透明度 ${flash}`);
  }
  await page.mouse.move(width/2, 36);
  const glowSettled = value => page.waitForFunction(expected => {
    const rail = document.querySelector('.nav-list');
    return +getComputedStyle(rail,'::before').opacity === expected &&
      ['.views','#view-chat','#chat-side'].every(s => !document.querySelector(s).getAnimations().some(a => a.playState === 'running'));
  }, {timeout:5000}, value);
  await glowSettled(0);
  const clip = await page.evaluate(() => {
    const rail = document.querySelector('.nav-list').getBoundingClientRect();
    const star = document.querySelector('.nav[data-view=memory]').getBoundingClientRect();
    return {x:rail.left, y:Math.round(star.top+star.height/2)-18, width:rail.width, height:4};
  });
  // 取图标上方的同一条像素带，排除星形本身和玻璃底色。只验光斑有亮度差且到边缘收尽。
  // 截取视口内的像素，不让浏览器为局部截图临时切换到窄屏布局。
  const strip = () => page.screenshot({clip, captureBeyondViewport:false, encoding:'base64'});
  const idle = await strip();
  await page.hover('.nav[data-view=memory]');
  await glowSettled(1);
  const glow = await page.evaluate(async (normal, hover) => {
    const pixels = async encoded => {
      const im = new Image(); im.src = `data:image/png;base64,${encoded}`; await im.decode();
      const canvas = document.createElement('canvas'); canvas.width = im.width; canvas.height = im.height;
      const ctx = canvas.getContext('2d'); ctx.drawImage(im,0,0);
      return ctx.getImageData(0,0,im.width,im.height);
    };
    const a = await pixels(normal), b = await pixels(hover);
    const delta = x => {
      let total = 0;
      for (let y=0; y<a.height; y++) {
        const i = (y*a.width+x)*4;
        total += Math.max(...[0,1,2].map(c => Math.abs(a.data[i+c]-b.data[i+c])));
      }
      return total/a.height;
    };
    return {edge:Math.max(delta(0),delta(a.width-1)),center:delta(Math.floor(a.width/2))};
  }, idle, await strip());
  if (glow.center < 6 || glow.edge > Math.max(3, glow.center*.25)) issues.push(`悬停光斑缺失或边界突变：${JSON.stringify(glow)}`);
  const dir = 'screenshots/clarity';
  await fs.mkdir(dir, {recursive:true});
  await page.screenshot({path:`${dir}/chat-${width}.png`});
  if (width > 760 && !await page.$eval('#chat-side', e => getComputedStyle(e).visibility === 'hidden')) issues.push('未打开历史时对话被历史层覆盖');
  for (let i = 0; i < 2; i++) {
    const errors = await page.evaluate(() => {
      const errors = [];
      const rect = s => document.querySelector(s).getBoundingClientRect();
      const label = document.querySelector('#switch-label'), model = rect('#switch-btn');
      const history = rect(innerWidth > 760 ? '#history-toggle' : '#mobile-history-toggle');
      if (label.innerText !== 'Qwen3.5-397B' || label.scrollWidth > label.clientWidth+1 || model.height > 40 ||
          Math.abs(model.top-history.top) > 1 || model.right > rect('#view-chat').right+1) errors.push('模型简称截断或工具栏换行');
      const rail = rect('.nav[data-view=chat]'), field = rect('#composer');
      const gap = Math.round(Math.max(rail.left-field.right, field.left-rail.right));
      if (gap < 4 || gap > 16) errors.push(`功能栏与输入框间距 ${gap}px`);
      const chat = document.querySelector('#messages');
      const lines = [...chat.querySelectorAll('.rs-line')];
      if (chat.querySelector('.recall,.run-stats button,.run-stats details') || /相关记忆|本轮召回|执行记录|查询路线|Qwen/.test(chat.innerText)) errors.push('回复出现额外入口、型号或内部记录');
      const expected = [[`${(2232).toLocaleString()} token`, '5.4 秒', '31.7 tok/s'], ['457 token', '1.8 秒', '24.3 tok/s']];
      if (lines.length !== 2 || lines.some((line,i) => !line.offsetHeight || line.offsetHeight > 20 || line.scrollWidth > line.clientWidth+1 ||
        [...line.children].map(e => e.innerText).join('|') !== expected[i].join('|'))) errors.push('回复统计缺失、计数不准或没有按用量、用时、速度单行显示');
      return errors;
    });
    issues.push(...errors);
    if (!i) { await swap(); await settled(); }
  }
  await page.click('#switch-btn');
  await page.waitForFunction(() => lib && !lib.cached && document.querySelector('#switch-body .mi-pick') &&
    document.querySelector('#switch-groups .mchip') && poolKnown && strongerKnown, {timeout:5000});
  if (!await page.$eval('#run-card', e => e.innerText.includes('工作室接口') && e.innerText.includes(state.settings.model))) issues.push('模型菜单无法区分服务商或版本');
  if (!await page.evaluate(() => {
    const panel = document.querySelector('#switch-panel'), body = document.querySelector('#switch-body');
    const item = body.querySelector('.mi-pick').getBoundingClientRect();
    const hit = document.elementFromPoint(item.left+10, item.bottom-4);
    return !document.querySelector('#switch-rules').open && document.querySelector('#switch-rule-state').innerText.includes('免费备用') &&
      item.bottom <= body.getBoundingClientRect().bottom+1 && hit?.closest('.mi-pick') && panel.scrollWidth <= panel.clientWidth+1 &&
      document.querySelector('#switch-routing-help').getBoundingClientRect().bottom <= panel.getBoundingClientRect().bottom+1;
  })) issues.push('首个可选模型被裁切、自动切换状态或费用说明不可见');
  await page.screenshot({path:`${dir}/menu-${width}.png`});
  await page.click('#switch-rules summary');
  if (!await page.$eval('#switch-rules', e => e.open && [...e.querySelectorAll('input')].every(b => b.offsetHeight && !b.disabled))) issues.push('无法查看自动切换选项');
  await page.click('#switch-close');
  if (!await page.evaluate(() => document.querySelector('#switch-panel').hidden && document.activeElement.id === 'switch-btn')) issues.push('关闭模型菜单未回到切换入口');
  await page.click('#switch-btn');
  if (!await page.evaluate(() => {
    const saved = lib, search = document.querySelector('#switch-search');
    try {
      lib = {...saved, cached:true, at:Date.now()};
      search.value = 'missing-fixture'; renderSwitchPanel();
      const text = document.querySelector('#switch-body').innerText;
      return /上次更新 \d{1,2}:\d{2}/.test(text) && text.includes('未找到') && !document.querySelector('#switch-rules').open;
    } finally { lib = saved; search.value = ''; renderSwitchPanel(); }
  })) issues.push('缓存时间、搜索无结果提示或模型菜单重开状态错误');
  await page.keyboard.press('Escape');
  await page.click('.nav[data-view=settings]');
  await page.locator('.set-group[data-group=look]').click();
  await page.locator('.set-tab[data-tab=appearance]').click();
  await page.locator('#ui-model-name').click();
  await page.click('.nav[data-view=chat]');
  await page.waitForSelector('#switch-btn',{visible:true});
  await page.mouse.move(width/2, 36);
  await glowSettled(0);
  if (!await page.evaluate(() => document.querySelector('#switch-label').innerText === '模型' &&
      document.querySelectorAll('.rs-line').length === 2 && [...document.querySelectorAll('.rs-line')].every(e => e.offsetHeight && e.innerText.includes('tok/s')))) issues.push('隐藏顶部型号影响了回复统计');
  await page.screenshot({path:`${dir}/stats-${width}.png`});
  await page.click('#switch-btn');
  await page.waitForSelector('#switch-panel',{visible:true,timeout:5000});
  await page.keyboard.press('Escape');
  const local = await page.evaluate(async () => {
    clearMessages();
    document.querySelector('#ui-model-name').click();
    state.settings.model = 'provider/my-model-with-a-very-long-name-' + 'x'.repeat(110);
    updateSwitcher();
    const label = document.querySelector('#switch-label');
    const single = label.clientHeight <= 22 && label.scrollHeight <= label.clientHeight+1 && !label.innerText.includes('provider/');
    state.settings.model = 'yuandai-brain';
    const model = 'Qwen3.8-27B', name = `${model}-IQ3_S-3.23bpw.gguf`;
    applyBrainNow({model, name, status:'ready'});
    await loadHistory({chat_id:'legacy', messages:[{role:'assistant', content:'历史回复', task_id:'legacy'},
      {role:'assistant', content:'旧版本', stats:{model,local:true,finish:'length'}}]});
    const complete = single && label.innerText === model && document.querySelector('#switch-btn').title.includes(name) && label.scrollWidth <= label.clientWidth+1;
    applyBrainNow({model, name, status:'off'});
    const off = label.innerText.includes('未运行') && document.querySelector('.rs-warn').offsetHeight &&
      !document.querySelector('#messages .rs-line, #messages .recall') && !document.querySelector('#messages').innerText.includes(model);
    state.group = {name:'写作 / 日常对话与资料整理'.repeat(5)};
    updateSwitcher(); renderRunCard();
    const group = label.innerText === state.group.name && label.scrollHeight <= label.clientHeight+1 &&
      document.querySelector('#run-card .rc-model').textContent === state.group.name && !document.querySelector('#run-card .rc-state');
    state.group = null;
    return complete && off && group;
  });
  if (!local) issues.push('本地模型版本、停用状态、旧回复或截断提醒错误');
  await auditReading(page, width, dir, issues);
  issues.push(...await page.evaluate(() => [...new Set(window.layoutErrors)]));
  return issues;
}

async function auditReading(page, width, dir, issues) {
  await page.evaluate(async () => {
    clearMessages();
    state.settings.model = 'gpt-4o-mini';
    updateSwitcher();
    const turns = [
      ['周末想出门走走。', '想看风景，还是找个能坐下来聊天的地方？'],
      ['都想。', '可以沿河走一段，再去公园南门的咖啡店。'],
      ['带相机吗？', '带吧，傍晚的河面很适合拍倒影。'],
      ['那几点出发？', '下午四点。慢慢走，日落前能到桥边。'],
      ['万一下雨呢？', '从桥边往东走就是美术馆。先看展，再到一楼喝杯咖啡，不用绕回南门。'],
      ['谁带伞？', '你带把折叠伞吧。'],
      ['我约了小林，帮我写条消息。', '周六下午四点在南门见吧。天气好就沿河散步，下雨就去美术馆。'],
      ['再随意些。', '周六四点南门见？天晴就去河边走走，下雨咱们就看展。'],
      ['她说好。', '那就约好了。'],
      ['再帮我想想要带什么。', '相机、备用电池和折叠伞。出门前记得给相机充电。'],
    ];
    const messages = turns.flatMap(([question, content], i) => {
      const stats = i === 4 ? {model:'custom/'+'long-version-'.repeat(12), input_total:12345678, out:99, total:3915.4, tps:1052, approx:true}
        : i === 5 ? {total:2.5} : {model:'Qwen/Qwen3.5-397B-A17B-Instruct-2026-12-14', input_total:2100, out:132, total:5.4, tps:31.7};
      return [{role:'user', content:question}, {role:'assistant', content, stats}];
    });
    await loadHistory({chat_id:'reading', messages});
    await Promise.all([...document.querySelectorAll('#messages .msg')].flatMap(e => e.getAnimations().map(a => a.finished)));
    scrollDown(true);
  });
  await page.click('#input');
  await page.mouse.move(width/2, 40);
  await page.screenshot({path:`${dir}/reading-${width}.png`});
  const result = await page.evaluate(() => {
    const list = document.querySelector('#messages'), rows = [...list.querySelectorAll('.assistant')];
    const rect = e => e.getBoundingClientRect();
    const last = rows.at(-1);
    const gap = rect(last.previousElementSibling).top - rect(rows.at(-2).querySelector('.answer')).bottom;
    const stable = rect(last.querySelector('.rs-line')).bottom <= rect(list).bottom-6;
    const historical = !/Qwen|long-version/.test(list.innerText) && document.querySelector('#switch-label').innerText === 'gpt-4o-mini';
    const large = rows[4].querySelector('.rs-line');
    large.scrollIntoView({block:'center'});
    const fit = list.scrollWidth <= list.clientWidth+1 && large.innerText.includes('约') && large.offsetHeight <= 20;
    const partial = rows[5].querySelector('.run-stats').innerText === '2.5 秒';
    return {gap, stable, historical, fit, partial};
  });
  if (result.gap > 40 || !result.stable || !result.historical || !result.fit || !result.partial)
    issues.push(`连续阅读或历史统计异常：${JSON.stringify(result)}`);
  await page.screenshot({path:`${dir}/large-${width}.png`});
  await page.click('#input');
  const position = () => page.$eval('#messages', e => e.scrollTop);
  const top = await position();
  await page.click('.nav[data-view=settings]');
  await page.waitForSelector('#view-settings', {visible:true});
  await page.click('.nav[data-view=chat]');
  await page.waitForSelector('#messages', {visible:true});
  if (Math.abs(await position()-top) > 1) issues.push('从设置返回同一段对话时丢失阅读位置');
  const streaming = await page.evaluate(() => {
    const list = document.querySelector('#messages');
    const turn = addAssistant();
    setThinking(turn, true);
    showModelPulse(turn, {writing:{tps:35.1}});
    const visible = turn.thinking.querySelector('.live-rate').offsetWidth && !document.querySelector('#switch-btn .live-rate');
    showModelPulse(turn, {writing:{tps:35.1}, quiet:35, secs:40, limit:150});
    const stalled = !turn.thinking.querySelector('.live-rate') && turn.thinking.innerText.includes('无响应');
    handleEvent(turn, {type:'done',ok:true,answer:'还有，记得带上存储卡。',stats:{model:state.settings.model,total:1.5}});
    return visible && stalled && !list.querySelector('.live-rate') && !document.querySelector('#to-latest').hidden;
  });
  if (!streaming || Math.abs(await position()-top) > 1) issues.push('生成中速度显隐、回到最新入口或阅读位置异常');
  if (await page.$eval('#to-latest', e => !e.hidden)) {
    await page.click('#to-latest');
    if (!await page.$eval('#messages', e => e.scrollHeight-e.clientHeight-e.scrollTop < 2)) issues.push('回到最新未到达底部');
  }
  const recovered = await page.evaluate(async () => {
    const original = api;
    const history = {chat_id:currentChat, messages:[
      {role:'user',content:'几点出发？',voice:true},
      {role:'assistant',task_id:'call',content:'四点出发。',stats:{total_tokens:85,total:3.2,tps:16}},
      {role:'assistant',content:'记得带伞。',proactive:{id:'reminder'}},
    ]};
    try {
      api = async (path, ...args) => path === '/api/history' ? history : path === '/api/state' ? {busy:false} : original(path,...args);
      onVoiceEvent({type:'user',text:'几点出发？'});
      onVoiceEvent({type:'task',task_id:'call'});
      const turn = voice.turn; voice.turn = null;
      await awayWatch(turn); clearTimeout(away.timer); await awayPoll();
      const stats = row => [...row.querySelectorAll('.rs-line span')].map(e => e.innerText).join('|');
      const direct = stats(turn.row);
      if (turn.row.querySelector('.answer')?.innerText !== '四点出发。' || direct !== '85 token|3.2 秒|16.0 tok/s') return false;
      clearMessages(); await loadHistory(history);
      return !!document.querySelector('#messages .user .bubble.voice') && stats(document.querySelector('#messages .assistant')) === direct &&
        !document.querySelector('.proactive .rs-line');
    } finally { api = original; }
  });
  if (!recovered) issues.push('通话挂断后完成的回复或统计与重载结果不一致');
}
