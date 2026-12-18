/* 流光基础层，不含稿件数据、请求地址、时段或应用路由。普通脚本，只需加载一次。 */
(() => {
  'use strict';
  const mounted = new WeakMap();
  let serial = 0;
  function mount(root, {storage, key, now = () => performance.now()} = {}) {
    if (mounted.has(root)) return mounted.get(root);
    if (!root.matches('.fp')) throw new TypeError('FlowPortable expects a .fp root');
    const ns = `fp-${++serial}-`, controller = new AbortController(), {signal} = controller;
    const own = el => el?.closest('.fp') === root;
    const all = sel => [...root.querySelectorAll(sel)].filter(own);
    const on = (el, type, fn) => el.addEventListener(type, fn, {signal});
    const read = name => { try { return key && storage?.getItem(`${key}:${name}`); } catch { return null; } };
    const save = (name, value) => { try { if (key) storage?.setItem(`${key}:${name}`, value); } catch { /* 本次仍可操作 */ } };
    const dark = matchMedia('(prefers-color-scheme: dark)'), quiet = matchMedia('(prefers-reduced-motion: reduce)');
    const choices = ['auto', 'light', 'dark'];
    const initial = read('theme');
    let theme = choices.includes(initial) ? initial : 'auto', calm = read('calm') === '1';
    let ticker, timeout, remaining, started, undo, paused = false;
    const tray = document.createElement('div');
    tray.className = 'fp-feedback';
    tray.innerHTML = `<div class="fp-toast"><span role="status" aria-atomic="true"></span><button type="button" class="fp-row" data-fp-undo hidden title="撤销（Esc）"><svg class="fp-ring" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="8" pathLength="1"/></svg>撤销</button></div>`;
    root.append(tray);
    const toast = tray.firstElementChild, status = toast.firstElementChild, revert = toast.lastElementChild;
    const ring = revert.querySelector('svg'), undoDuration = 5000;
    function syncRing() {
      const reduced = root.dataset.fpMotion === 'reduce';
      ring.style.display = reduced ? 'none' : '';
      if (reduced || !undo) { ticker?.cancel(); ticker = undefined; return; }
      if (ticker) return;
      // 计时独立于动画。解除减动时只补画剩下的一段，不重开撤销窗口。
      const left = paused ? remaining : Math.max(0, remaining - (now() - started));
      ticker = ring.querySelector('circle').animate([{strokeDashoffset: '0'}, {strokeDashoffset: '1'}],
        {duration: undoDuration, fill: 'forwards'});
      ticker.currentTime = undoDuration - left;
      if (paused) ticker.pause();
    }
    function preferences() {
      const reduced = quiet.matches || calm;
      root.dataset.fpScheme = theme === 'auto' ? (dark.matches ? 'dark' : 'light') : theme;
      root.dataset.fpMotion = reduced ? 'reduce' : 'full';
      all('[data-fp-theme]').forEach(el => { el.value = theme; });
      all('[data-fp-calm]').forEach(el => {
        el.setAttribute('aria-checked', String(reduced));
        el.setAttribute('aria-disabled', String(quiet.matches));
        el.title = quiet.matches ? '系统已开启减少动效' : '减少动效';
        el.setAttribute('aria-label', el.title);
      });
      syncRing();
      root.dispatchEvent(new CustomEvent('fp:preferences', {detail: {theme, scheme: root.dataset.fpScheme, reduced}}));
    }
    on(quiet, 'change', preferences); on(dark, 'change', preferences);
    on(root, 'change', e => {
      if (!own(e.target) || !e.target.matches('[data-fp-theme]') || !choices.includes(e.target.value)) return;
      theme = e.target.value; save('theme', theme); preferences();
    });
    function clear() {
      clearTimeout(timeout); ticker?.cancel(); ticker = undefined; paused = false; undo = undefined;
      status.textContent = ''; revert.hidden = true;
    }
    function notice(text, action) {
      if (signal.aborted) return;
      clear();
      if (!text) return;
      status.textContent = text; undo = action;
      revert.hidden = !undo; remaining = undo ? undoDuration : 2800;
      started = now(); timeout = setTimeout(clear, remaining); syncPause(); syncRing();
    }
    function syncPause() {
      if (!status.textContent) return;
      const stop = document.hidden || toast.matches(':hover,:focus-within') || !!dialog;
      if (paused === stop) return;
      paused = stop;
      if (stop) { remaining = Math.max(0, remaining - (now() - started)); clearTimeout(timeout); ticker?.pause(); }
      else { started = now(); timeout = setTimeout(clear, remaining); ticker?.play(); }
    }
    for (const type of ['pointerenter','pointerleave','focusin','focusout']) on(toast, type, () => queueMicrotask(() => { if (!signal.aborted) syncPause(); }));
    on(document, 'visibilitychange', syncPause);
    function reverse() { const fn = undo; clear(); fn?.(); }
    on(revert, 'click', reverse);

    // 只以同一根下的键做关联；不要求宿主提供全局 ID 或给 Tab 宽度写死像素。
    const panels = new Map(all('[data-fp-panel]').map(el => [el.dataset.fpPanel, el]));
    const groups = all('[role=tablist]').map(group => {
      const tabs = [...group.querySelectorAll('[role=tab]')].filter(tab => tab.closest('[role=tablist]') === group);
      for (const tab of tabs) {
        const id = tab.dataset.fpTab, panel = panels.get(id);
        if (!panel) throw new Error(`No panel for ${id}`);
        tab.id = ns + 'tab-' + id; panel.id = ns + 'panel-' + id;
        tab.setAttribute('aria-controls', panel.id); panel.setAttribute('aria-labelledby', tab.id);
      }
      const current = () => tabs.find(t => t.getAttribute('aria-selected') === 'true');
      function measure() {
        const tab = current(); if (!tab?.offsetWidth) return;
        group.style.setProperty('--fp-tab-x', tab.offsetLeft + 'px');
        group.style.setProperty('--fp-tab-w', tab.offsetWidth + 'px');
        group.dataset.ready = '';
      }
      function select(tab, focus = true) {
        for (const item of tabs) {
          item.tabIndex = item === tab ? 0 : -1;
          item.setAttribute('aria-selected', String(item === tab));
          panels.get(item.dataset.fpTab).hidden = item !== tab;
        }
        measure(); if (focus) tab.focus();
        group.dispatchEvent(new CustomEvent('fp:tab', {detail: tab.dataset.fpTab, bubbles: true}));
      }
      on(group, 'click', e => { const tab = e.target.closest('[role=tab]'); if (tabs.includes(tab)) select(tab); });
      on(group, 'keydown', e => {
        if (e.altKey || e.ctrlKey || e.metaKey || e.isComposing || !tabs.includes(e.target)) return;
        const visible = tabs.filter(t => !t.hidden && !t.disabled), n = visible.length, i = visible.indexOf(e.target);
        const index = {ArrowLeft:(i+n-1)%n, ArrowRight:(i+1)%n, Home:0, End:n-1}[e.key];
        if (!Number.isInteger(index) || !n) return;
        e.preventDefault(); select(visible[index]);
      });
      select(current() || tabs[0], false);
      const observer = new ResizeObserver(() => { if (!signal.aborted) measure(); });
      for (const node of [group, ...tabs]) observer.observe(node);
      return {tabs, select, observer, group};
    });
    function activate(id, focus = true) {
      if (signal.aborted) return;
      const group = groups.find(g => g.tabs.some(t => t.dataset.fpTab === id));
      if (group) group.select(group.tabs.find(t => t.dataset.fpTab === id), focus);
    }

    // 浏览器原生模态负责背景 inert。同步收尾，不依赖 transitionend 或延迟到达的 close 事件。
    let dialog, origin;
    function open(el, source = document.activeElement) {
      if (signal.aborted || !own(el) || dialog === el) return;
      if (dialog) close(false);
      dialog = el; origin = source; el.showModal(); syncPause();
    }
    function close(restore = true) {
      if (!dialog) return;
      const el = dialog, back = origin; dialog = origin = null;
      if (el.open) el.close();
      if (restore && back?.isConnected && !back.closest('[hidden],[inert]')) back.focus({preventScroll:true});
      syncPause();
    }
    for (const el of all('dialog')) {
      const title = el.querySelector('h2');
      if (title) { title.id = ns + 'title-' + (++serial); el.setAttribute('aria-labelledby', title.id); }
      on(el,'cancel', e => { e.preventDefault(); close(); });
      on(el,'close', () => { if (!el.open && dialog === el) close(); });
      on(el,'click', e => {
        if (e.target !== el) return;
        const b = el.getBoundingClientRect();
        if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) close();
      });
    }
    on(root, 'click', e => {
      if (!own(e.target)) return;
      if (e.target.closest('[data-fp-close]')) close();
      if (e.target.closest('[data-fp-calm]') && !quiet.matches) { calm = !calm; save('calm', calm ? '1' : '0'); preferences(); }
    });
    on(root,'keydown', e => {
      if (!own(e.target) || e.isComposing || e.defaultPrevented || e.key !== 'Escape' || dialog || !undo) return;
      if (e.target.closest('input,textarea,select,[contenteditable]')) return;
      e.preventDefault(); reverse();
    });
    function unmount() {
      if (signal.aborted) return;
      controller.abort(); clear(); close(false); tray.remove();
      for (const {observer, group} of groups) { observer.disconnect(); delete group.dataset.ready; }
      // 不扫描整棵 root 取消动画：宿主可能在同一根节点上拥有自己的 WAAPI。
      mounted.delete(root);
    }
    const api = {signal, notice, activate, open, close, unmount};
    mounted.set(root,api); preferences(); return api;
  }
  window.FlowPortable = Object.freeze({mount, unmount: root => mounted.get(root)?.unmount()});
})();
