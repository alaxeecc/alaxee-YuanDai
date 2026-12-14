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
  const rail = $('.nav-list');
  rail.addEventListener('scroll', () => rail.style.setProperty('--scroll', `${rail.scrollTop}px`));
  const side = $('#dock-side');
  const panel = $('.views');
  let dragX = null, dragged = false;
  const seed = host.querySelector('.seed');
  const bloom = AxLight.bloom(host);
  // 多行草稿也要给房间字幕留出完整高度。
  new ResizeObserver(() => {
    if (atHome() && host.offsetHeight) $('#stage').style.setProperty('--entry-height', `${host.offsetHeight}px`);
  }).observe(host);
  // 切换房间、面板或调整窗口都会改变可输入宽度，即使没有新的 input 事件。
  let inputWidth = 0;
  new ResizeObserver(([entry]) => {
    const width = entry.contentRect.width;
    if (width && width !== inputWidth) autoGrow();
    inputWidth = width;
  }).observe(input);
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
  let home;
  function sync() {
    const changed = home !== atHome();
    home = atHome();
    if (changed) cancelDock();
    const open = !home || !body.classList.contains('composer-hover') || body.classList.contains('composer-peek')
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

  for (const group of [rail, $('#set-groups'), $('#set-tabs'), $('#mem-kinds'), $('#period-pick')]) {
    group.classList.add('ax-light');
    AxLight.track(group);
  }
  function cancelDock() {
    dragX = null;
    dockRoot.style.translate = rail.style.translate = '';
    for (const node of [dockRoot, rail, panel]) node.getAnimations().filter(a => a.id === 'cross').forEach(a => a.cancel());
  }
  function dock(left) {
    const from = dockRoot.getBoundingClientRect().left, start = rail.getBoundingClientRect().left;
    cancelDock();
    const next = left ? 'left' : 'right';
    lsSet(LETTER_SIDE_KEY, next);
    applyLetterSide(next);
    if (calm()) return;
    // 房间的 .views 固定在视口。给它的祖先加 translate（即使是 0）会把它锁进窄栏。
    const dx = home ? 0 : from - dockRoot.getBoundingClientRect().left;
    const offset = start - rail.getBoundingClientRect().left - dx;
    const timing = {id:'cross', duration:510, easing:'cubic-bezier(.35,0,.16,1)'};
    if (dx) dockRoot.animate([{translate:`${dx}px`},{translate:'0px'}],timing);
    rail.animate([{translate:`${offset}px`},{translate:'0px'}],timing);
    if (!home && offset) panel.animate([{opacity:1},{opacity:.18},{opacity:1}],timing);
  }
  side.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    dragX = e.clientX;
    dragged = false;
    side.setPointerCapture(e.pointerId);
  });
  side.addEventListener('pointermove', e => {
    if (dragX === null || (!dragged && Math.abs(e.clientX-dragX) < 6)) return;
    dragged = true;
    const bound = Math.max(0, innerWidth - dockRoot.offsetWidth - 2*parseFloat(getComputedStyle(body).getPropertyValue('--edge')));
    const shift = body.classList.contains('letter-left') ? Math.min(bound, Math.max(0,e.clientX-dragX)) : Math.max(-bound, Math.min(0,e.clientX-dragX));
    (home ? rail : dockRoot).style.translate = `${shift}px`;
  });
  side.addEventListener('pointerup', e => {
    if (dragX === null) return;
    dragX = null;
    if (dragged) dock(e.clientX < innerWidth/2);
  });
  side.addEventListener('pointercancel', cancelDock);
  side.addEventListener('lostpointercapture', () => { if (dragX !== null) cancelDock(); });
  side.addEventListener('click', e => {
    if (!e.detail || !dragged) dock(!body.classList.contains('letter-left'));
  });

  const logo = $('#brand-icon');
  const mark = $('#flow-logo');
  mark.checked = lsGet('yuandai-show-logo','1') !== '0';
  logo.hidden = !mark.checked;
  mark.onchange = () => { logo.hidden = !mark.checked; lsSet('yuandai-show-logo',mark.checked ? '1':'0'); };
})();
