/* 折页：只在当前页维护三篇示例手稿。只将外观偏好交给可选的浏览器存储。 */
(() => {
  'use strict';
  const root = document.querySelector('.fp.reader'), $ = selector => root.querySelector(selector);
  let storage;
  try { storage = window.localStorage; } catch { /* file: 和沙盒中可能不允许持久化 */ }
  const ui = FlowPortable.mount(root, {storage, key: 'fp-demo'});
  const listen = (el, event, fn) => el.addEventListener(event, fn, {signal: ui.signal});
  const node = (tag, text, cls) => {
    const el = document.createElement(tag);
    el.textContent = text;
    if (cls) el.className = cls;
    return el;
  };
  function button(action, text, cls, index) {
    const el = node('button', text, cls);
    el.type = 'button'; el.dataset.action = action; el.dataset.index = index;
    return el;
  }
  // 每个段落有一处校阅锚点。批注跟随锚点而不是字串，采纳修订也不会丢失关联。
  const book = [
    {
      title: '旧船票', date: '十月十一日',
      paragraphs: [
        ['从旧外套里摸出', '一张折了两折的船票', '。摊平了，正好嵌进掌心。'],
        ['票上印着两毛钱。', '渡口的名字缺了半个字', '，剩下的半个，被一方小小的蓝戳盖住。'],
        ['我把票夹进书里。', '合上书，又翻开', '，仿佛等那枚蓝戳慢慢洇到另一页上。']
      ],
      notes: [[0, '把票的大小留给下一句去写，不必再加形容词。'], [2, '保留这个停顿，和前面把票摊平的动作照应。']],
      edits: [[1, '渡口的名字只剩半个字', '把视线留在看得见的那半个字上。']]
    },
    {
      title: '末班渡船', date: '十月十二日',
      paragraphs: [
        ['我推着车赶到码头时，', '跳板已经收了一半', '。船上有人用鞋底抵住它，等我走完最后几级石阶。'],
        ['舱里只坐了三个人。卖花的把空竹篮倒扣在膝上，', '一枝没卖掉的晚香玉', '，从篮眼里伸出来。'],
        ['开到江心，', '风把水面翻了个身', '。对岸的灯一盏一盏亮起来，先在水里，后在岸上。'],
        ['靠岸时，卖花的把那枝花插进我的车筐。', '回去的一路，车铃都没有响', '。']
      ],
      notes: [[0, '到这里先停一下。等人的那只脚，晚一点出现更好。'], [2, '喜欢这个“翻”字。下一句的灯也像是从水底翻上来的。'], [3, '试试把这一句单独成行，留一点空白给车铃。']],
      edits: [[0, '跳板收了一半', '去掉“已经”，让开头更紧些。'], [1, '一枝晚香玉', '篮子空了，花却还在。由读者去猜为什么。'], [3, '一路上，车铃都没响', '读一读短一点的收尾。']]
    },
    {
      title: '沿江早市', date: '十月十三日',
      paragraphs: [
        ['隔天起得早，绕到码头买菜。', '太阳还在山背面', '，卖豆腐的摊子已经亮得晃眼。'],
        ['摊主用一根棉线割开豆腐。', '棉线两头各缠着一截铅笔', '，削尖的那头还留着半个牙印。'],
        ['我挑了靠边的一块。回家揭开荷叶，', '豆腐上印着一条江', '，沿叶脉分出细细的支流。']
      ],
      notes: [[1, '这里的铅笔很有意思。可以让读者先看见棉线，再看见牙印。'], [2, '到“江”字先停半拍。']],
      edits: [[0, '太阳还藏在山背面', '加一个动词，和后面的亮处对照。']]
    }
  ];
  for (const page of book) {
    page.notes = page.notes.map(([anchor, text], i) => ({id: i + 1, anchor, text, done: false}));
    page.history = page.notes.map(n => `写下批注 ${n.id}：${n.text}`).reverse();
  }
  const ordinal = ['第一篇','第二篇','第三篇'];
  let page = book[1], current, source;
  const search = $('.filters input'), filter = $('.filters select'), form = $('.compose form');
  const {note, anchor, fail} = form.elements;
  const quote = (p, n) => p.paragraphs[n.anchor][1];
  const byId = id => page.notes.find(n => n.id === id);
  const clipped = text => text.length > 22 ? text.slice(0, 21) + '…' : text;
  function renderText() {
    const i = book.indexOf(page);
    $('.ordinal').textContent = ordinal[i]; $('h1').textContent = page.title;
    $('.caption time').textContent = page.date; $('.page-index').textContent = `${i + 1} / ${book.length}`;
    $('[data-action=prev]').disabled = i === 0; $('[data-action=next]').disabled = i === book.length - 1;
    $('.prose').replaceChildren(...page.paragraphs.map(([left, focus, right], j) => {
      const p = node('p', left), pins = page.notes.filter(n => n.anchor === j && !n.done);
      p.append(pins.length ? node('mark', focus, 'marked') : focus);
      for (const n of pins) {
        const pin = button('pin', n.id, 'pin', n.id);
        pin.setAttribute('aria-label', `查看批注 ${n.id}：${focus}`);
        pin.setAttribute('aria-haspopup','dialog'); p.append(pin);
      }
      p.append(right); return p;
    }));
  }
  function renderNotes() {
    const q = search.value.trim().toLowerCase(), state = filter.value;
    const results = page.notes.filter(n => (state === 'all' || (state === 'done') === n.done)
      && `${quote(page,n)} ${n.text}`.toLowerCase().includes(q));
    $('.note-count').textContent = q || state !== 'all' ? `找到 ${results.length} 条批注` : `${page.notes.filter(n => !n.done).length} 条未处理，共 ${page.notes.length} 条`;
    $('.notes').replaceChildren(...results.map(n => {
      const row = button('detail', '', 'note', n.id);
      row.setAttribute('aria-haspopup','dialog');
      row.setAttribute('aria-label', `批注 ${n.id}，${n.done ? '已处理' : '未处理'}：${quote(page,n)}。${n.text}`);
      const go = node('span', '', 'go');
      go.innerHTML = '<svg class="fp-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg>';
      row.append(node('span', n.done ? '✓' : n.id, n.done ? 'no finished' : 'no'), node('span', quote(page,n), 'excerpt'), go, node('span', n.text, 'comment'));
      return row;
    }));
    if (!results.length) $('.notes').append(node('p', '没有匹配的批注。', 'empty'), button('reset','清除筛选','fp-btn fp-outline',0));
  }
  function render() {
    renderText(); renderNotes();
    $('.edits').replaceChildren(...page.edits.map(([j, replacement, reason], i) => {
      const row = node('div', '', 'edit');
      row.append(node('del', page.paragraphs[j][1]), node('ins', replacement), node('p', reason), button('accept', '采纳修订', 'fp-btn fp-outline', i));
      return row;
    }));
    if (!page.edits.length) $('.edits').append(node('p', '本篇修订已全部采纳。', 'empty'));
    $('.history').replaceChildren(...page.history.map(item => node('li', item)));
    $('[data-action=reverse]').hidden = !page.undo;
  }
  function resetFilters() { search.value = ''; filter.value = 'all'; }
  function setFilter(open) {
    $('.filters').hidden = !open; $('.filter').setAttribute('aria-expanded', String(open));
    if (open) search.focus();
    else { resetFilters(); renderNotes(); }
  }
  function turn(i) {
    ui.close(); ui.notice(''); page = book[i]; setFilter(false); ui.activate('notes',false); render();
    $('h1').focus({preventScroll:true}); root.scrollIntoView({block:'start'});
  }
  // 渲染会替换行和正文角标。用原始动作和稳定编号还焦；条目消失时回到同组入口。
  function recover(trigger) {
    const {action, index} = trigger.dataset;
    const selector = `[data-action="${action}"]` + (index === undefined ? '' : `[data-index="${index}"]`);
    const dest = $(selector) || (action === 'pin' ? $('h1') : $('[role=tab][aria-selected=true]'));
    dest.focus();
  }
  function change(message, entry, reverse, trigger) {
    page.undo = reverse; page.history.unshift(entry); render(); recover(trigger);
    ui.notice(message, undo);
  }
  function undo() {
    if (!page.undo) return;
    const undoingLog = !$('.history').closest('[role=tabpanel]').hidden;
    page.undo(); page.undo = null;
    page.history.unshift(`已撤销：${page.history[0]}`); render();
    (undoingLog ? $('[data-fp-tab=log]') : $('[role=tab][aria-selected=true]')).focus({preventScroll:true});
    ui.notice('已撤销上一步');
  }
  function detail(n) {
    current = n;
    $('.detail h2').textContent = `批注 ${n.id}`;
    $('.detail blockquote').textContent = quote(page,n); $('.full-note').textContent = n.text;
    $('.position').textContent = `${page.notes.indexOf(n) + 1} / ${page.notes.length}`;
    $('[data-action=resolve]').textContent = n.done ? '改为未处理' : '标为已处理';
  }
  function compose(j) {
    form.reset(); form.noValidate = true;
    anchor.replaceChildren(...page.paragraphs.map((p,i) => new Option(p[1], i))); anchor.value = j;
    $('.fp-alert').textContent = ''; note.removeAttribute('aria-invalid');
    form.querySelector('details').open = false; $('button[type=submit]').textContent = '保存批注';
    ui.open($('.compose'), source);
  }
  listen(form, 'submit', e => {
    e.preventDefault();
    const text = note.value.trim(), submit = $('button[type=submit]');
    if (!text) {
      $('.fp-alert').textContent = '还没写批注。请先写下想改的地方。';
      note.setAttribute('aria-invalid','true'); note.focus(); return;
    }
    note.removeAttribute('aria-invalid');
    if (fail.checked) {
      fail.checked = false;
      $('.fp-alert').textContent = '这次没保存上。内容还在，请再试一次。';
      submit.textContent = '再试一次'; submit.focus(); submit.scrollIntoView({block:'nearest'}); return;
    }
    const n = {id: page.notes.length + 1, anchor: Number(anchor.value), text, done: false};
    ui.close(); resetFilters(); ui.activate('notes',false); page.notes.push(n);
    change(`已记下批注 ${n.id}`, `写下批注 ${n.id}：${clipped(text)}`, () => page.notes.pop(), source);
  });
  function download() {
    const parts = book.map(p => [p.title, p.date, ...p.paragraphs.map(row => row.join('')), '批注',
      ...p.notes.map(n => `${n.id}. ${n.done ? '已处理' : '未处理'} · ${quote(p,n)}\n${n.text}`),
      ...p.edits.map(([j, alt, why]) => `未采纳修订：${p.paragraphs[j][1]} → ${alt}（${why}）`)].join('\n\n'));
    const a = node('a',''); a.href = URL.createObjectURL(new Blob(['﻿江岸手记\n\n', parts.join('\n\n——\n\n')], {type:'text/plain;charset=utf-8'}));
    a.download = '江岸手记.txt'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 0);
  }
  listen(search,'input',renderNotes); listen(filter,'change',renderNotes);
  listen(root, 'click', e => {
    const el = e.target.closest('[data-action]'); if (!el || el.disabled) return;
    const i = Number(el.dataset.index);
    switch (el.dataset.action) {
      case 'contents':
        $('.toc nav').replaceChildren(...book.map((p,k) => {
          const b = button('turn', ordinal[k] + '　' + p.title, '', k);
          if (p === page) b.setAttribute('aria-current','true'); return b;
        }));
        ui.open($('.toc'),el); break;
      case 'prev': turn(book.indexOf(page)-1); break;
      case 'next': turn(book.indexOf(page)+1); break;
      case 'turn': turn(i); break;
      case 'filter': setFilter($('.filters').hidden); break;
      case 'reset': resetFilters(); renderNotes(); search.focus(); break;
      case 'detail': case 'pin': source = el; detail(byId(i)); ui.open($('.detail'),el); break;
      case 'before': case 'after': {
        const delta = el.dataset.action === 'after' ? 1 : -1, list = page.notes;
        detail(list[(list.indexOf(current) + delta + list.length) % list.length]); break;
      }
      case 'resolve': {
        const n = current; n.done = !n.done;
        const message = `批注 ${n.id} 已${n.done ? '处理' : '改为未处理'}`;
        ui.close(); change(message, message, () => { n.done = !n.done; }, source); break;
      }
      case 'write': source = el; compose(0); break;
      case 'reply': compose(current.anchor); break;
      case 'accept': {
        const [edit] = page.edits.splice(i,1), [j, replacement] = edit, p = page.paragraphs[j], old = p[1];
        p[1] = replacement;
        change('已采纳修订', `把“${old}”改为“${replacement}”`, () => { p[1] = old; page.edits.splice(i,0,edit); }, el); break;
      }
      case 'reverse': undo(); break;
      case 'export': download(); break;
    }
  });
  render();
})();
