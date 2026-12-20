(() => {
  'use strict';
  const $=s=>document.querySelector(s), field=$('#frame'), strip=$('#strip');
  const src=['../../../yuandai/webui/icons/icon-day-bare.svg','cloud.webp','touch.webp','grain.png'];
  const stamp=t=>'00:'+String(Math.floor(t)).padStart(2,'0')+(t%1?'.5':'');
  const images=src.map(s=>{const im=new Image();im.src=s;return im;});
  const num=n=>String(n).padStart(2,'0');
  let index=0, guide=false, overview=false;
  function mark(){
    const valid=index!==8&&index!==9;
    $('#guides').hidden=!guide||!valid;
    $('#guide').disabled=!valid;
    $('#guide').setAttribute('aria-pressed',String(guide&&valid));
  }
  function show(i,alternate=false){
    index=Math.min(boards.length-1,Math.max(0,i));const b=boards[index];
    const compare=$('#opposite');
    compare.hidden=![5,6,10].includes(index);
    const right=!compare.hidden&&alternate;
    compare.setAttribute('aria-pressed',String(right));
    compare.textContent=right?'回到主分镜':'比较右停靠构图';
    $('#guides').classList.toggle('right',right);
    boardDraw(field,index,images,{right});
    for(const k of ['action','title','sound','rule','cue'])$('#'+k).textContent=b[k];
    if(right){
      $('#cue').textContent='右停靠备选';
      $('#action').textContent='同一刻，改用房间右侧的留白。灯仍在她身边，书、两只手和脸都没有镜像。';
      $('#rule').textContent='这是另一种起始构图，不是点面板后瞬移。右面板从横坐标 712 开始，正式场景需预留足够宽度。';
    }
    field.setAttribute('aria-label',b.title+'。'+$('#action').textContent);
    $('#time').textContent=stamp(b.start)+' – '+stamp(b.end);
    $('#position').textContent=num(index+1)+' / '+boards.length;
    $('#prev').disabled=index===0;$('#next').disabled=index===boards.length-1;
    for(const [j,n] of Array.from(strip.children).entries()){
      if(index===j)n.setAttribute('aria-current','step');else n.removeAttribute('aria-current');
    }
    mark();
  }
  function mode(value){
    overview=value;document.body.classList.toggle('overview',value);$('#viewer').hidden=value;
    $('#all').setAttribute('aria-pressed',String(value));$('#all').textContent=value?'单格':'总览';
    $('#guide').hidden=value;window.scrollTo(0,0);
  }
  function start(){
    for(const b of boards){
      const button=document.createElement('button'),thumb=document.createElement('canvas');
      thumb.width=704;thumb.height=396;boardDraw(thumb,b.i,images);
      const n=document.createElement('span'),title=document.createElement('strong');
      n.textContent=stamp(b.start);title.textContent=b.title;
      button.title=b.title;button.setAttribute('aria-label',`${num(b.i+1)} ${b.title}`);
      button.onclick=()=>{mode(false);show(b.i);};button.append(thumb,n,title);strip.append(button);
    }
    $('#opposite').onclick=()=>show(index,$('#opposite').getAttribute('aria-pressed')!=='true');
    $('#prev').onclick=()=>show(index-1);$('#next').onclick=()=>show(index+1);
    $('#guide').onclick=()=>{guide=!guide;mark();};$('#all').onclick=()=>mode(!overview);
    document.addEventListener('keydown',e=>{
      if(e.altKey||e.ctrlKey||e.metaKey)return;
      if(e.key==='Escape'&&overview){mode(false);return;}
      if(!['Home','End','ArrowRight','ArrowLeft'].includes(e.key))return;
      e.preventDefault();if(overview)mode(false);
      show(e.key==='Home'?0:e.key==='End'?boards.length-1:index+(e.key==='ArrowLeft'?-1:1));
    });
    show(0);document.body.dataset.ready='1';
  }
  Promise.all([...images.map(i=>i.decode()),document.fonts.load('600 23px "Noto Serif SC"','远黛对话'),document.fonts.load('400 20px "Noto Serif SC"','回来啦')]).then(start).catch(e=>{
    $('#title').textContent='画稿没有完整载入，请重新打开离线版。';console.error(e);
  });
})();
