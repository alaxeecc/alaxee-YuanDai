'use strict';
// 流光和对话页复用同一份表单，保留输入法、附件和未发送的草稿。
(() => {
  const body = document.body;
  const host = $('#xi');
  const input = $('#input');
  const seed = host.querySelector('.seed');
  const bloom = AxLight.bloom(host);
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
    const open = !home || !body.classList.contains('composer-hover') || body.classList.contains('composer-peek')
      || composerBusy() || running || host.matches(':focus-within:not(:has(.seed:focus))');
    bloom(open, !home || changed || calm());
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
  for (const group of [rail, $('#set-groups'), $('#set-tabs'), $('#mem-kinds')]) {
    group.classList.add('ax-light');
    AxLight.track(group);
  }
  function dock(left) {
    const moving = atHome() ? [rail] : [rail, panel];
    const starts = moving.map(node => node.getBoundingClientRect().left);
    const next = left ? 'left' : 'right';
    lsSet(LETTER_SIDE_KEY, next);
    applyLetterSide(next);
    rail.style.translate = '';
    if (calm()) return;
    moving.forEach((node, i) => {
      node.getAnimations().filter(a => a.id === 'cross').forEach(a => a.cancel());
      const dx = starts[i] - node.getBoundingClientRect().left;
      node.animate([{translate:`${dx}px`},{translate:'0px'}], {id:'cross', duration:470, easing:'cubic-bezier(.35,0,.16,1)'});
    });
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
    rail.style.translate = `${e.clientX-dragX}px`;
  });
  side.addEventListener('pointerup', e => {
    dragX = null;
    if (dragged) dock(e.clientX < innerWidth/2);
  });
  side.addEventListener('pointercancel', () => { dragX = null; rail.style.translate = ''; });
  side.addEventListener('click', e => {
    if (!e.detail || !dragged) dock(!body.classList.contains('letter-left'));
  });
})();
