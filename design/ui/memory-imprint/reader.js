(() => {
  const $ = selector => document.querySelector(selector);
  const {project,group,guess,state} = ImprintRecords;
  const dialog=$('dialog'), motion=matchMedia('(prefers-reduced-motion: reduce)');
  const date = t => t ? new Date(t*1000).toLocaleDateString('zh-CN',{year:'numeric',month:'long',day:'numeric',timeZone:'Asia/Shanghai'}) : '日期未知';
  const text = (selector,value) => {$(selector).textContent=value;};
  function node(tag,value){const n=document.createElement(tag); n.textContent=value;return n;}
  function action(parent,label,fn){const b=node('button',label);b.onclick=fn;parent.append(b);return b;}
  const title = m => (guess(m)?'她猜的 · ':'')+group(m)+(m.core?' · 常记着':'');
  let data, id, chain, index, timer, filter;
  const print = Imprint.mount($('canvas'),pick,m=>{
    $('#hint').hidden=!m;
    if(m)text('#hint',(guess(m)?'她猜的：':'')+m.content);
  });
  function stop(){clearTimeout(timer);timer=null;text('#play span','从头回看');$('#play').setAttribute('aria-pressed','false');}
  function set(snapshot){
    stop();if(dialog.open)dialog.close();$('#list').replaceChildren();$('#query').value='';$('#hint').hidden=true;
    data=project(snapshot);
    const empty=!data.active.length;
    $('#empty').hidden=!empty;$('main').hidden=empty;$('footer').hidden=empty;$('#browse').hidden=empty;
    // Keep the composition bound to a set of IDs, not API response order.
    print.set([...data.active].sort((a,b)=>a.id.localeCompare(b.id)));
    if(empty){id=null;chain=[];for(const sel of ['#words','#when','#who','#state','#meaning','#chapters','#type','#hint','#also span'])text(sel,'');return;}
    pick(data.active.find(m=>m.id===id)?.id || data.active[0].id);
  }
  function pick(target,chapter){
    const steps=data.chapters(target); if(!steps.length)return;
    stop();id=target;chain=steps;
    const pos=data.active.findIndex(m=>m.id===id);
    $('#prev').hidden=$('#next').hidden=data.active.length<2;
    $('#play').hidden=chain.length===1;
    text('#type',group(data.active[pos]));
    const nav=$('#chapters');nav.replaceChildren();nav.hidden=chain.length===1;
    chain.forEach(({label,m,turn},i)=>{
      if(i)nav.append(node('i',''));
      const b=action(nav,label,()=>{stop();show(i);});
      b.title=date(turn?.day||m.created_at);
    });
    show(chapter??chain.findIndex(s=>!s.old));
  }
  // Only lift matching glyphs of the actual record, never manufacture words of a quote.
  function unfold(glyphs,content){
    const box=$('canvas').getBoundingClientRect(), target=$('#meaning');
    if(motion.matches || box.width<465 || content.length>60 || target.textContent!==content)return;
    const range=new Range(), chars=Array.from(content);
    const offset=glyphs.length-chars.length;
    if(offset<0 || target.scrollHeight>target.clientHeight+1)return;
    let pos=0;
    const moves=chars.map((c,j)=>{
      range.setStart(target.firstChild,pos);pos+=c.length;range.setEnd(target.firstChild,pos);
      const dest=range.getBoundingClientRect(), {x,y,angle}=glyphs[offset+j];
      return {c,dx:box.left+x*box.width-dest.left,dy:box.top+y*box.height-dest.top,angle};
    });
    target.replaceChildren();
    moves.forEach(({c,dx,dy,angle},j)=>{
      const letter=node('span',c);letter.style.display='inline-block';target.append(letter);
      letter.animate([{opacity:0,transform:`translate(${dx}px,${dy}px) rotate(${angle}rad) scale(.75)`},
        {opacity:.78,offset:.3,color:'#ffe1ba',transform:`translate(${dx*.59}px,${dy*.55-42}px) rotate(${angle*.26}rad) scale(.9)`},
        {opacity:1,transform:'none'}],{duration:720,delay:j*11,fill:'backwards',easing:'cubic-bezier(.25,.59,.23,1)'});
    });
    target.classList.add('unfold');
    const last=target.lastChild;
    last.getAnimations()[0].onfinish=()=>{if(target.lastChild===last){target.textContent=content;target.classList.remove('unfold');}};
  }
  function show(i){
    index=i;
    const {m,turn,old,speaker}=chain[i];
    const quote=turn?turn.reply:(m.evidence||m.content);
    text('#when',date(turn?.day||m.created_at));
    text('#who',turn?'远黛的回答':m.evidence?(speaker?`${speaker}说`:'记录依据'):guess(m)?'她猜的':group(m));
    const words=$('#words'); words.replaceChildren();
    if(turn){const q=node('span','你：'+turn.question);q.className='question';words.append(q);}
    const lines=quote.split(/(?<=[。？！])(?=.{4,})/u);
    if (lines.length===2 && quote.length<=24 && lines[0].length>=4)words.append(lines[0],node('br',''),lines[1]);
    else words.append(quote);
    words.scrollTop=0; words.classList.toggle('compact',quote.length>23);
    text('#state',turn?'这次选入的记忆':old?'当时记下的 · 已更正':guess(m)?'她猜的 · 尚未确认':m.evidence?`现在记得的${m.core?' · 常记着':''}`:'依据');
    text('#meaning',!turn&&!m.evidence?'这条记忆没有留下依据。':m.content);
    $('#meaning').scrollTop=0;
    const companion=turn?.ids.map(key=>data.byId.get(key)).find(row=>row && row.id!==id && state(row)==='active');
    $('#also').hidden=!companion;
    text('#also span',companion?(guess(companion)?'她猜的：':'')+companion.content:'');
    $('#also').onclick=companion?()=>pick(companion.id):null;
    text('#inspect',turn?`查看全部 ${turn.ids.length} 条`:'核对来历');
    $('#chapters').querySelectorAll('button').forEach((button,j)=>{
      if(j===index)button.setAttribute('aria-current','step');else button.removeAttribute('aria-current');
    });
    if(!motion.matches){
      $('#story').getAnimations().forEach(a=>a.cancel());
      $('#story').animate([{opacity:.12,transform:'translateX(15px)',filter:'blur(4px)'},{opacity:1,transform:'none',filter:'none'}],{duration:520,easing:'cubic-bezier(.19,.76,.25,1)'});
    }
    $('#meaning').classList.remove('unfold');
    unfold(print.select(id,m,turn?.ids),m.content);
  }
  function move(delta){const rows=data.active;if(!rows.length)return;pick(rows[(rows.findIndex(m=>m.id===id)+rows.length+delta)%rows.length].id);}
  $('#prev').onclick=()=>move(-1);$('#next').onclick=()=>move(1);
  $('#play').onclick=()=>{
    if(timer)return stop();
    text('#play span','停止回看');$('#play').setAttribute('aria-pressed','true');
    function step(i){show(i);if(i+1<chain.length) timer=setTimeout(()=>step(i+1),4200);else stop();}
    step(0);
  };
  $('#zoom').onclick=e=>{const b=e.currentTarget;const z=b.getAttribute('aria-pressed')!=='true';b.setAttribute('aria-pressed',String(z));print.magnify(z);};
  const list=$('#list');
  function note(label,value){const p=node('p','');p.append(node('small',label),value);list.append(p);}
  function entry(m,caption,content,step){
    const b=action(list,'',()=>{dialog.close();pick(m.id,step);});b.append(node('small',caption),content);
  }
  function open(heading,search=false){
    stop();text('#heading',heading);$('#filters').hidden=!search;list.replaceChildren();list.scrollTop=0;
    dialog.showModal();if(search)$('#query').focus();
  }
  $('#inspect').onclick=()=>{
    const {turn,m,old,speaker}=chain[index];
    open(turn?'这次回答选入的记忆':'核对来历');
    if(turn){
      note(date(turn.day),'只列出回复开始时选入的记忆，按当前状态显示。无法据此确定每句话用到了哪一条。');
      for(const key of turn.ids){
        const row=data.byId.get(key);
        if(!row)note('记录已不可用','没有可核对的内容。');
        else if(state(row)!=='active')note('已失效',row.content);
        else entry(row,title(row),row.content);
      }
    }else{
      note(`${date(m.created_at)} · ${group(m)}`,m.evidence?(speaker?`${speaker}说：「${m.evidence}」`:`依据：${m.evidence}`):'没有留下依据。');
      note(old?'当时的理解 · 已更正':guess(m)?'她猜的 · 尚未确认':'现在记得的',m.content);
      for(const [i,s] of chain.entries())if(i!==index){
        const caption=s.turn?'这次回答':s.old?'已更正':guess(s.m)?'她猜的':'现在记得的';
        const basis=s.m.evidence?`${s.speaker?s.speaker+'说':'依据'}：${s.m.evidence}　`:'';
        entry(data.byId.get(id),`${date(s.turn?.day||s.m.created_at)} · ${caption}`,s.turn?.reply||basis+s.m.content,i);
      }
      if(m.replaces&&!chain.some(s=>s.m.id===m.replaces))note('更正前','旧记录无法核对。');
    }
  };
  function results(){
    list.replaceChildren();list.scrollTop=0;
    for(const m of data.active){
      if(filter!=='全部'&&group(m)!==filter)continue;
      const q=$('#query').value.trim(), i=q?data.match(m.id,q):undefined;
      if(i===-1)continue;
      const s=i==null?null:data.chapters(m.id)[i];
      const label=s?.old?'历史 · 已更正':s?.turn?'这次回答':title(m);
      entry(m,`${label}　${date(s?.turn?.day||s?.m.created_at||m.created_at)}`,s?.turn?`${s.turn.question}　${s.turn.reply}`:s?.m.evidence?.includes(q)&&!s.m.content.includes(q)?s.m.evidence:(s?.m.content||m.content),i);
    }
    if(!list.childElementCount)note('没有找到','换个词，或试试其他类别。');
  }
  $('#browse').onclick=()=>{
    open('查找记忆',true);$('#query').value='';$('#groups').replaceChildren();filter='全部';
    for(const name of ['全部', ...new Set(data.active.map(group))]){
      const button=action($('#groups'),name,()=>{
        filter=name;for(const b of $('#groups').children)b.setAttribute('aria-pressed',String(b===button));results();
      });button.setAttribute('aria-pressed',String(filter===name));
    }
    results();
  };
  $('#query').oninput=results;$('#close').onclick=()=>dialog.close();
  dialog.onclick=e=>{if(e.target===dialog&&!dialog.matches(':hover'))dialog.close();};
  document.addEventListener('keydown',e=>{
    if(e.isComposing||!id||dialog.open||e.metaKey||e.ctrlKey||e.altKey)return;
    if(e.key==='/') {e.preventDefault();$('#browse').click();}
    if(e.key==='Escape'){stop();if($('#zoom').getAttribute('aria-pressed')==='true')$('#zoom').click();}
    if (['ArrowLeft','ArrowRight'].includes(e.key)) {
      e.preventDefault();stop();const d=e.key==='ArrowRight'?1:-1;
      if(e.shiftKey||chain.length===1)move(d);else show((index+d+chain.length)%chain.length);
    }
  });
  window.demoReader={set};
  set(imprintSample);
  document.fonts.ready.then(()=>{if(id)print.select(id,chain[index].m,chain[index].turn?.ids);});
})();
