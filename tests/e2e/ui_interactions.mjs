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
  return issues;
}
