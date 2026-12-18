(() => {
  'use strict';
  const $=s=>document.querySelector(s), frame=$('#frame'), wide=$('#wide');
  const state={index:0,side:'left',layer:'auto',lamp:'small',guide:false};
  const names=['读书','拱页','落页','草稿','抬眼','等候','回应','借光','星脉','邻星','回来','续读'];
  const layouts=['room','room','room','input','room','chat','chat','bridge','sky','touch','chat','input'];
  const images=['../../../yuandai/webui/icons/icon-day-bare.svg','../rain-story/cloud.webp',
    '../rain-story/touch.webp','../rain-story/grain.png'].map(url=>{const im=new Image();im.src=url;return im;});
  const chip=(i)=>String(i+1).padStart(2,'0');
  const isSky=layout=>layout==='sky'||layout==='touch';
  const layer=()=>state.layer==='auto'?layouts[state.index]:state.layer;
  const sheet=document.createElement('canvas'); sheet.width=2880; sheet.height=1080;
  const tiles=[];
  function stamps() {
    names.forEach((s,i)=>{
      const button=document.createElement('button'), tile=document.createElement('canvas');
      button.setAttribute('aria-label',`${chip(i)} ${boards[i].title}`);
      tile.width=240;tile.height=135;tile.setAttribute('aria-hidden','true');
      button.append(tile,`${chip(i)}　${s}`);
      button.addEventListener('click',()=>select(i)); $('#strip').append(button);tiles.push(tile);
    });
  }
  function dialogue(p,i,right) {
    const dx=right?712:16, x=dx+(right?18:73), sent=i>=4, reply=i>=6;
    p.glass(dx,78,552,626,28);p.rail(true,right);
    p.txt('对 话',x,117,24,'#ffeff7',true,600);
    p.line(`M${x+76} 117h320`,'#d7abc840');p.txt('×',x+440,117,24,'#ffeefe');
    p.txt('历史　　 新对话',x+3,169,14,'#e8cedd');
    if(sent) {
      p.rect(x+329,211,122,43,'#f099bd24',18);p.txt('我回来了。',x+353,232,16,'#ffeeee');
      if(reply)p.txt('回来啦。今天见到橘子了吗？',x,303,18,'#fff1ef',true);
      else p.star(x+13,308,8,'#f497c4');
    }
    p.input(x-4,633,462,i===3?'我回来了。':reply?'它今天':'');
  }
  function mast(c,p,i,sky) {
    const status=sky?'记忆':'客厅　·　'+(i>=4&&i<=7?'看向你':'在读书');
    c.save();c.shadowColor='#1a1026';c.shadowBlur=9;
    c.drawImage(images[0],18,15,46,46);p.txt('远 黛',75,29,20,'#fff7ee',true,600);
    p.txt(status,75,55,12,'#fff5f3');
    for(const [j,s] of ['—','□','×'].entries())p.txt(s,1169+j*43,28,17,'#f9eef3',false,400,'center');
    c.restore();
  }
  function bridge(c,p,i,side) {
    const right=side==='right', sx=right?1235:45, sy=305;
    const [u,y]=Shot.drop(i,side), x=u-Shot.shift(side);
    c.save();
    const glow=p.glow(sx,sy,570,'#39274ccc','#3c2b5055','#3c2b5000');
    p.rect(0,0,1280,720,glow);
    const bend=right?`${sx} 190 ${x} 165`:`${sx} 157 ${x} 101`;
    p.line(`M${sx} ${sy}C${bend} ${x} ${y}`,'#ffebdc9c',1.3);
    p.halo(sx,sy,98,'#ffbddf90');p.star(sx,sy,26,'#fff3ef');
    p.halo(x,y,63,'#ffda947a');p.star(x,y,15,'#fffada');c.restore();
  }
  function guides(c,p,right,offset) {
    const edge=right?712:568, x=right?712:16;
    function box(l,t,w,h,brackets=false) {
      c.save(); c.shadowColor='#160e29'; c.shadowBlur=4; c.lineWidth=1.7; c.strokeStyle='#fff8e9';
      if(brackets) {
        for(const [a,b,dx,dy] of [[l,t,1,1],[l+w,t,-1,1],[l,t+h,1,-1],[l+w,t+h,-1,-1]])
          p.line(`M${a+dx*25} ${b}H${a}v${dy*23}`,'#fff5df',2.4);
      } else {
        c.setLineDash([7,6]); c.strokeRect(l,t,w,h);
      }
      c.restore();
    }
    function label(x,y,text) {
      p.rect(x,y,text.length*16+21,29,'#241c30ed',5);p.txt(text,x+10,y+14,15,'#fff7ee');
    }
    box(x,78,552,626);
    // Anchor the badge above the inner corner, clear of the mast and chat title.
    label(right?edge:edge-149,42,`面板边界 ${edge}`);
    box(348,625,584,59);
    label(right?762:357,587,'输入上沿 625');
    Shot.boxes.forEach(([l,t,w,h])=>box(l-offset,t,w,h,true));
  }
  function compose(target,i,layout,side,safe,plate) {
    const c=target.getContext('2d'),p=storyboardPens(c), offset=Shot.shift(side), right=side==='right';
    c.save();c.setTransform(target.width/1280,0,0,target.height/720,0,0);c.lineCap='round';c.lineJoin='round';
    c.imageSmoothingQuality='high';
    if(isSky(layout)) {
      c.drawImage(images[layout==='sky'?1:2],0,0,1280,720);
      if(layout==='touch'){c.beginPath();c.arc(534,278,40,0,Math.PI*2);c.strokeStyle='#fff4dea0';c.lineWidth=1.35;c.stroke();}
      p.glass(1096,66,154,39,19);p.txt('查找　　 ×',1173,86,15,'#fee7f6',false,400,'center');
      mast(c,p,i,true);
    } else {
      const k=plate.width/1920;
      c.drawImage(plate,Shot.start[side]*k,0,1280*k,720*k,0,0,1280,720);
      if(layout!=='clean') {
        if(layout==='chat')dialogue(p,i,right);
        else if(layout==='bridge')bridge(c,p,i,side);
        else {
          p.rail(false,right);
          if(layout==='input') {
            p.glass(348,625,584,59,26);p.input(352,629,576,i===3?'我回来了。':i>=6?'它今天':'');
          } else {p.halo(640,659,39,'#ed8ba156');p.star(640,659,11,'#ffc6dd');}
        }
        mast(c,p,i,false);
      }
      if(safe)guides(c,p,right,offset);
    }
    c.restore();
  }
  function drawStrip() {
    // Tiny previews follow the storyboard, not a temporary UI stress test.
    const mini=document.createElement('canvas'); mini.width=480;mini.height=180;
    tiles.forEach((tile,i)=>{
      if(!isSky(layouts[i]))Shot.paint(mini,i,state.lamp,images[3]);
      compose(tile,i,layouts[i],state.side,false,mini);
    });
  }
  function drawWide() {
    const c=wide.getContext('2d'); c.drawImage(sheet,0,0,1920,720);
    const a=Shot.start[state.side], b=Shot.start[state.side==='left'?'right':'left'];
    c.fillStyle='#0d0a1c80';c.fillRect(0,0,a,720);c.fillRect(a+1280,0,640-a,720);
    c.save();c.lineWidth=4;c.strokeStyle='#fff4dc';c.shadowBlur=6;c.shadowColor='#1f122f';
    c.strokeRect(a+2,2,1276,716);c.setLineDash([14,10]);c.strokeRect(b+2,17,1276,686);c.restore();
    $('#cut-caption').textContent=`实线为当前${state.side==='left'?'左':'右'}停靠（横向 ${a}–${a+1280}），虚线为另一侧。两幅都取满高度。`;
  }
  function remark(layout) {
    if(isSky(layout))return '记忆全屏，不叠加人物或安全线。下方宽底片保留进入前的房间，仅作参照。';
    const {action,input,shade,rim}=Shot.limits(state.side,state.lamp);
    const left=state.side==='left';
    const mode=state.layer==='auto'?'':'只试位置。';
    const test=state.guide?`动作区距面板 ${action} px，距单行输入 ${input} px。`:'';
    let tip=left?`小罩距左面板约 ${shade} px。灯杆顺着窗框落下。`:`小罩距右面板约 ${shade} px。书签和手没有翻转。`;
    if(state.lamp==='old')tip=left?`原罩叠在头发后，距左面板仅约 ${shade} px。`:`原罩距右面板约 ${shade} px，亮处却压住左上角的「远黛」。`;
    if(state.lamp==='move')tip=left?`原罩距画右约 ${1280-rim[1]} px，亮处压住窗口按钮。`:`只挪灯，原罩伸入右面板约 ${-shade} px。`;
    if(layout==='bridge'&&state.lamp==='small')tip='先取星标位置，再收面板。每一侧都接向近处的一滴雨。';
    return mode+tip+test;
  }
  function render(refresh=false) {
    const i=state.index, b=boards[i], layout=layer(), sky=isSky(layout);
    const pinnedSky=isSky(layouts[i]);
    if(refresh)drawStrip();
    Shot.paint(sheet,pinnedSky?7:i,state.lamp,images[3]);
    drawWide(); compose(frame,i,layout,state.side,state.guide,sheet);
    const action=state.side==='right'?b.action.replace('左侧','右侧'):b.action;
    $('#title').textContent=b.title; $('#action').textContent=action;
    $('#count').textContent=`${chip(i)} / 12　${b.cue}`;
    $('#obs').textContent=remark(layout);
    $('#prev').disabled=i===0; $('#next').disabled=i===11;
    $('#guide').disabled=sky; $('#guide').checked=state.guide&&!sky;
    tiles.forEach((tile,k)=>tile.parentElement.setAttribute('aria-pressed',String(i===k)));
    for(const button of document.querySelectorAll('button[data-val]')) {
      const key=button.parentElement.dataset.key;
      button.disabled=sky;
      button.setAttribute('aria-pressed',String(state[key]===button.dataset.val));
    }
    frame.dataset.layer=layout; frame.dataset.side=state.side; frame.dataset.lamp=state.lamp;
    frame.dataset.index=i;
    const sideText=state.side==='left'?'左停靠':'右停靠';
    const kind={room:'房间',input:'底部输入',clean:'净画',chat:'对话',bridge:'星标接雨滴'}[layout];
    frame.setAttribute('aria-label',`${b.title}。${sky?'全屏星脉':sideText+'，'+kind}。${action}`);
  }
  function select(i) {
    state.index=Math.max(0,Math.min(11,i));
    if(isSky(layouts[state.index]))state.layer='auto';
    render();
  }
  async function init() {
    await Promise.all([...images.map(im=>im.decode()),document.fonts.load('600 24px "Noto Serif SC"','远黛'),
      document.fonts.load('400 18px "Noto Serif SC"','橘子'),document.fonts.ready]);
    stamps(); render(true);
    for(const button of document.querySelectorAll('button[data-val]')) {
      button.addEventListener('click',()=>{
        const key=button.parentElement.dataset.key; state[key]=button.dataset.val; render(key!=='layer');
      });
    }
    $('#prev').onclick=()=>select(state.index-1); $('#next').onclick=()=>select(state.index+1);
    $('#guide').onchange=e=>{state.guide=e.target.checked;render();};
    document.addEventListener('keydown',e=>{
      if(e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||!['ArrowLeft','ArrowRight'].includes(e.key))return;
      e.preventDefault();select(state.index+(e.key==='ArrowLeft'?-1:1));
      if(e.target.closest('#strip'))tiles[state.index].parentElement.focus({preventScroll:true});
    });
    $('#loading').hidden=true; document.body.dataset.ready='yes';
  }
  init().catch(error=>{
    $('#loading').textContent='绘图资源没有载入。请用浏览器打开完整的离线单文件。';console.error(error);
  });
})();
