'use strict';
// 流光和对话页复用同一份表单，保留输入法、附件和未发送的草稿。
(() => {
  const body = document.body;
  const dockRoot = $('#flow-dock');
  const mast = $('.topbar');
  dockRoot.before(mast);
  // 选择器仍在顶层，触发按钮随对话工具栏切换，避免列表被玻璃裁切。
  mast.append($('#switch-panel'));
  const switcher = $('.switcher');
  const narrow = matchMedia('(max-width:760px)');
  function placeSwitcher() {
    if (narrow.matches) $('#mobile-history-toggle').after(switcher);
    else $('#letter-head').append(switcher);
  }
  narrow.addEventListener('change', placeSwitcher);
  placeSwitcher();
  const host = $('#xi');
  const input = $('#input');
  const seed = host.querySelector('.seed');
  const bloom = AxLight.bloom(host);
  // 多行草稿也要给房间字幕留出完整高度。
  new ResizeObserver(() => {
    if (atHome() && host.offsetHeight) $('#stage').style.setProperty('--entry-height', `${host.offsetHeight}px`);
  }).observe(host);
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const calm = () => reduced.matches || document.documentElement.classList.contains('calm');
  const motion = lsGet('yuandai-motion', 'dawn');
  host.dataset.motion = ['dew', 'gravity'].includes(motion) ? motion : 'dawn';
  for (const radio of document.querySelectorAll('[name="ui-motion"]')) {
    radio.checked = radio.value === host.dataset.motion;
    radio.addEventListener('change', () => {
      host.dataset.motion = radio.value;
      lsSet('yuandai-motion', radio.value);
    });
  }
  let home, demoTimer;
  function sync() {
    const changed = home !== atHome();
    home = atHome();
    const open = demoTimer || !home || !body.classList.contains('composer-hover') || body.classList.contains('composer-peek')
      || composerBusy() || running || host.matches(':focus-within:not(:has(.seed:focus))');
    bloom(!!open, !home || changed || calm());
    for (const b of document.querySelectorAll('.nav')) {
      b.setAttribute('aria-pressed', String(!home && b.dataset.view === body.dataset.view));
    }
  }
  new MutationObserver(sync).observe(body, {attributes:true, attributeFilter:['class','data-view']});
  new MutationObserver(sync).observe($('#pending-images'), {attributes:true, attributeFilter:['hidden']});
  new MutationObserver(sync).observe($('#stop'), {attributes:true, attributeFilter:['hidden']});
  reduced.addEventListener('change', sync);
  seed.addEventListener('click', () => {
    peek.mine = true;
    bloom(true, calm());
    input.focus();
  });
  host.addEventListener('pointermove', e => host.style.setProperty('--lx', `${e.clientX-host.getBoundingClientRect().left}px`));
  $('#open-letter').addEventListener('click', () => {
    window.yuandaiOpen('chat');
    input.focus();
  });
  document.addEventListener('keydown', e => {
    if (home && !voice.on && !e.ctrlKey && !e.metaKey && !e.altKey && !e.isComposing &&
        (e.key === 'Process' || (e.key.length === 1 && e.key !== ' ')) &&
        !e.target.closest('textarea,input,select,[contenteditable],dialog')) bloom(true, calm());
  }, true);
  sync();

  const rail = $('.nav-list');
  const side = $('#dock-side');
  const panel = $('.views');
  for (const group of [rail, $('#set-groups'), $('#set-tabs'), $('#mem-kinds'), $('#period-pick'), $('#flow-times'), $('#flow-motions')]) {
    group.classList.add('ax-light');
    AxLight.track(group);
  }
  function dock(left) {
    const from = dockRoot.getBoundingClientRect().left, start = rail.getBoundingClientRect().left;
    for (const node of [dockRoot, rail, panel]) node.getAnimations().filter(a => a.id === 'cross').forEach(a => a.cancel());
    const next = left ? 'left' : 'right';
    lsSet(LETTER_SIDE_KEY, next);
    applyLetterSide(next);
    dockRoot.style.translate = '';
    if (calm()) return;
    const dx = from - dockRoot.getBoundingClientRect().left;
    const offset = start - rail.getBoundingClientRect().left - dx;
    const timing = {id:'cross', duration:510, easing:'cubic-bezier(.35,0,.16,1)'};
    dockRoot.animate([{translate:`${dx}px`},{translate:'0px'}],timing);
    rail.animate([{translate:`${offset}px`},{translate:'0px'}],timing);
    if (offset) panel.animate([{opacity:1},{opacity:.18},{opacity:1}],timing);
  }
  let dragX = null, dragged = false;
  side.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    dragX = e.clientX;
    dragged = false;
    side.setPointerCapture(e.pointerId);
  });
  side.addEventListener('pointermove', e => {
    if (dragX === null || Math.abs(e.clientX-dragX) < 6) return;
    dragged = true;
    const bound = Math.max(0, innerWidth - dockRoot.offsetWidth - 2*parseFloat(getComputedStyle(body).getPropertyValue('--edge')));
    const shift = body.classList.contains('letter-left') ? Math.min(bound, Math.max(0,e.clientX-dragX)) : Math.max(-bound, Math.min(0,e.clientX-dragX));
    dockRoot.style.translate = `${shift}px`;
  });
  side.addEventListener('pointerup', e => {
    dragX = null;
    if (dragged) dock(e.clientX < innerWidth/2);
  });
  side.addEventListener('pointercancel', () => { dragX = null; dockRoot.style.translate = ''; });
  side.addEventListener('click', e => {
    if (!e.detail || !dragged) dock(!body.classList.contains('letter-left'));
  });

  const lab = $('#flow-lab');
  const logo = $('#brand-icon');
  const intro = $('#flow-intro');
  const on = $('#flow-intro-on');
  const mark = $('#flow-logo');
  on.checked = lsGet('yuandai-intro','1') !== '0';
  mark.checked = lsGet('yuandai-show-logo','1') !== '0';
  logo.hidden = !mark.checked;
  on.onchange = () => lsSet('yuandai-intro', on.checked ? '1':'0');
  mark.onchange = () => { logo.hidden = !mark.checked; lsSet('yuandai-show-logo',mark.checked ? '1':'0'); };
  function markChoices() {
    for (const b of $('#flow-motions').children) b.setAttribute('aria-pressed', String(b.dataset.key === host.dataset.motion));
    for (const b of $('#flow-times').children) b.setAttribute('aria-pressed', String(b.dataset.key === (fixedPeriod() || 'auto')));
  }
  function previewMotion() {
    lab.hidePopover();
    window.yuandaiOpen('her');
    clearTimeout(demoTimer);
    demoTimer = setTimeout(() => { demoTimer = 0; sync(); },2100);
    sync();
    if (!calm() && !composerBusy()) { bloom(false,true); bloom(true); }
  }
  lab.addEventListener('toggle', markChoices);
  for (const radio of document.querySelectorAll('[name="ui-motion"]')) {
    const b = el('button','',radio.nextElementSibling.textContent);
    b.dataset.key = radio.value;
    b.onclick = () => { radio.click(); previewMotion(); };
    $('#flow-motions').append(b);
  }
  for (const [key,label] of Object.entries({auto:'自动',...PERIOD_NAMES})) {
    const b = el('button','',label);
    b.dataset.key = key;
    b.onclick = () => { setPeriodPref(key); markChoices(); };
    $('#flow-times').append(b);
  }
  $('#flow-replay').onclick = previewMotion;
  $('#flow-settings').onclick = () => { lab.hidePopover(); showView('settings','room-display'); };
  function playIntro() {
    if (voice.on || !intro.hidden || calm()) return;
    const img = new Image(176,176);
    img.alt = ''; img.src = '/static/icons/icon-day-rise-bare.svg';
    intro.querySelector('img').replaceWith(img);
    intro.hidden = false;
    logo.style.opacity = '0';
    const finish = () => { intro.hidden = true; intro.classList.remove('out'); logo.style.opacity = ''; };
    const settle = () => {
      if (intro.classList.contains('out')) return;
      clearTimeout(timer);
      const a = img.getBoundingClientRect(), b = logo.getBoundingClientRect();
      intro.classList.add('out');
      img.animate([{transform:'none'}, b.width ? {transform:`translate(${b.left-a.left}px,${b.top-a.top}px) scale(${b.width/a.width})`} : {opacity:0}],
        {duration:890,easing:'cubic-bezier(.2,.8,.2,1)',fill:'both'}).finished.then(finish, finish);
    };
    const timer = setTimeout(settle,2200);
    intro.querySelector('button').onclick = settle;
  }
  $('#flow-play').onclick = () => { lab.hidePopover(); playIntro(); };
  document.addEventListener('keydown', e => {
    if (intro.hidden) return;
    if (e.key === 'Escape') intro.querySelector('button').click();
    e.stopImmediatePropagation();
  },true);
  try {
    if (on.checked && !sessionStorage.getItem('flow-arrived')) {
      sessionStorage.setItem('flow-arrived','1');
      playIntro();
    }
  } catch (_) { /* 禁用存储时仍可手动重播 */ }
})();
