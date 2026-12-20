// Offline preview shell: UI and GPU read one SharedSky state, never a location.
(() => {
  'use strict';
  const $=s=>document.querySelector(s), root=document.documentElement, body=document.body;
  const T=THREE, {names,skies,dawnNames}=SharedSky, sky=SharedSky.create();
  const reduced=matchMedia('(prefers-reduced-motion: reduce)'), bloom=AxLight.bloom($('#xi'));
  const canvas=$('#window'), search=$('#find'), entrance=$('#entrance');
  const camera=new T.PerspectiveCamera(49,1,.12,86), scene=new T.Scene();
  const origin=new T.Vector2(),eye=new T.Vector3(),target=new T.Vector3();
  const keys=['morning','noon','day','night'];
  const icons=['../../../yuandai/webui/icons/icon-morning-bare.svg','../../../yuandai/webui/icons/icon-noon-bare.svg',
    '../../../yuandai/webui/icons/icon-day-bare.svg','../../../yuandai/webui/icons/icon-night-bare.svg'];
  const {points,links,rows}=pulseStudy;
  const clamp=(x,min,max)=>Math.min(max,Math.max(min,x));
  const useRoom=!!(window.RoomPlates&&window.SampleRoom);
  let period=0,weather=0,background=1,clock=0,entering=false,unfold=0,paused=reduced.matches;
  let renderer,world,field,textures,frame=0,lost=false,prev=0,ready=false,cycle=false,changeAt=0,nextPulse=0,step=0,openTalk=false;
  function group(id,labels,symbols,fn){
    const node=$(id);
    labels.forEach((label,i)=>{
      const b=document.createElement('button');
      if(symbols)b.innerHTML=`<svg viewBox="0 0 24 24"><use href="#${symbols[i]}"/></svg>`;
      b.append(label);b.onclick=()=>fn(i);node.append(b);
    });
  }
  function slide(node){
    const b=node.querySelector('[aria-pressed=true]');if(!b||!b.offsetWidth)return;
    node.style.setProperty('--bw',`${b.offsetWidth}px`);node.style.setProperty('--bx',`${b.offsetLeft}px`);
  }
  function mark(id,choice){
    const node=$(id);
    Array.from(node.children).forEach((b,i)=>b.setAttribute('aria-pressed',String(i===choice)));
    slide(node);
  }
  function panel(open){
    body.classList.toggle('panel',open);$('#controls').hidden=!open;
    $('#settings').setAttribute('aria-expanded',String(open));
    document.querySelectorAll('.choices').forEach(slide);
  }
  function locationLabel(){
    body.dataset.view=entering?'memory':background?'ridge':'room';
    canvas.setAttribute('aria-label',entering?'记忆':background?'远山试色景':'临时客厅');
    $('#where').textContent=(entering?'记忆':background?'远山':'临时客厅')+' · 模拟';
    $('#swap').textContent=background?'换成临时客厅':'换成远山';
    const back=background?'回到远山':'回到临时客厅';
    $('#back').ariaLabel=back;$('#back').title=back+'（Esc）';
  }
  function select(p,w,instant=false){
    period=p;weather=w;
    sky.select(p,w,instant||reduced.matches||paused);
    $('#status').textContent=`${names[p]}　${skies[w]}`;
    root.dataset.p=keys[p];
    if($('#icon').getAttribute('src')!==icons[p])$('#icon').src=icons[p];
    mark('#seasons',p);mark('#weather',w);mark('#alternatives',dawnNames.indexOf(names[0]));
    request();
  }
  function play(on){
    cycle=on;changeAt=clock+3.65;
    $('#reel span').textContent=on?'停止轮播':'看一天';$('#reel').setAttribute('aria-pressed',String(on));
    $('#reel path').setAttribute('d',on?'M7 6h10v12H7Z':'M7 4.5 19 12 7 19.5Z');
    if(on){pause(false);select(0,weather);}
  }
  function pause(on){
    if(on){play(false);if(sky.moving)sky.select(period,weather,true);}
    paused=on;prev=0;
    body.classList.toggle('paused',on);
    $('#freeze span').textContent=on?'继续':'暂停';
    $('#freeze').ariaLabel=on?'继续画面':'暂停画面';$('#freeze').title=$('#freeze').ariaLabel+'（空格）';
    $('#freeze path').setAttribute('d',on?'M7 4.5 19 12 7 19.5Z':'M9 5v14M15 5v14');
    request();
  }
  function quiet(hide){
    body.classList.toggle('hidden-ui',hide);$('#reveal').hidden=!hide;
    if(!hide)$('#settings').focus({preventScroll:true});
  }
  group('#seasons',names,null,i=>{play(false);select(i,weather);});
  group('#weather',skies,['sun','cloud','rain','fog','unknown'],i=>select(period,i));
  group('#alternatives',dawnNames,null,i=>{
    names[0]=dawnNames[i];$('#seasons button').textContent=names[0];play(false);select(0,weather);
  });
  document.querySelectorAll('button svg').forEach(s=>s.setAttribute('viewBox','0 0 24 24'));
  document.querySelectorAll('.ax-light').forEach(AxLight.track);
  const widths=new ResizeObserver(entries=>entries.forEach(e=>slide(e.target)));
  document.querySelectorAll('.choices').forEach(n=>widths.observe(n));
  $('#settings').onclick=()=>panel($('#controls').hidden);$('#close').onclick=()=>panel(false);
  $('#hide').onclick=()=>quiet(true);$('#reveal').onclick=()=>quiet(false);
  $('#freeze').onclick=()=>pause(!paused);$('#reel').onclick=()=>play(!cycle);
  $('#swap').onclick=()=>{if(!useRoom)return;background=1-background;locationLabel();request();};
  function talk(on){
    openTalk=on;$('#xi .entry span').textContent=on?'回来啦。今天见到橘子了吗？':'';
    bloom(on,reduced.matches||paused);
  }
  $('#xi .seed').onclick=()=>talk(true);$('#xi form').onsubmit=e=>{e.preventDefault();talk(false);};
  function anchor(){
    const rect=entrance.getBoundingClientRect();
    origin.set(2*(rect.x+rect.width/2)/innerWidth-1,1-2*(rect.y+rect.height/2)/innerHeight);
  }
  let wasOpen=true;
  function view(active){
    if(!ready||lost)return;
    if(active){
      anchor();wasOpen=!$('#controls').hidden;
      talk(false);panel(false);
    }
    entering=active;body.classList.toggle('memory',active);
    $('#inside').hidden=$('#back').hidden=$('#lookup').hidden=!active;
    $('#rail').hidden=$('#quiet').hidden=active;
    $('#swap').hidden=active||!useRoom;
    if(!active){
      panel(wasOpen);anchor();hands.clear();drag=pinch=hover=null;
    }
    locationLabel();request();
  }
  entrance.onclick=()=>view(true);$('#back').onclick=()=>view(false);
  const pulse=$('#pulse'),hands=new Map();let drag=null,pinch=null,hover=null;
  function move(x,y,z){target.set(clamp(x,-7,7),clamp(y,-4.6,4.6),clamp(z,-6.5,4.8));request();}
  function nearest(e,radius){return field.nearest(2*e.clientX/innerWidth-1,1-2*e.clientY/innerHeight,radius);}
  function fire(id,strength=2.15){if(id&&field){field.fire(id,clock,strength);nextPulse=clock+2.6;request();}}
  const length=()=>{const [a,b]=[...hands.values()];return Math.hypot(a.x-b.x,a.y-b.y);};
  pulse.onpointerdown=e=>{
    if(e.button||lost)return;
    pulse.setPointerCapture(e.pointerId);hands.set(e.pointerId,{x:e.clientX,y:e.clientY});
    if(hands.size===1)drag={x:e.clientX,y:e.clientY,start:target.clone(),moved:false};
    else{drag=null;pinch={dist:length(),depth:target.z};}
  };
  pulse.onpointermove=e=>{
    if(lost)return;
    if(hands.has(e.pointerId))hands.set(e.pointerId,{x:e.clientX,y:e.clientY});
    if(pinch&&hands.size>=2)move(target.x,target.y,pinch.depth+(length()-pinch.dist)*.022);
    else if(drag){
      const x=e.clientX-drag.x,y=e.clientY-drag.y;
      if(Math.hypot(x,y)>5)drag.moved=true;
      if(drag.moved){const p=(13.3+drag.start.z)/innerHeight;move(drag.start.x-x*p,drag.start.y+y*p,drag.start.z);}
    }else if(!hands.size&&e.pointerType!=='touch'){
      const id=nearest(e,.09);if(id&&id!==hover&&!paused)fire(id,.73);hover=id;
    }
  };
  pulse.onpointerup=e=>{
    if(drag&&!drag.moved&&!lost)fire(nearest(e));hands.delete(e.pointerId);drag=null;if(hands.size<2)pinch=null;
  };
  pulse.onpointercancel=e=>{hands.delete(e.pointerId);drag=pinch=null;};
  pulse.onwheel=e=>{e.preventDefault();move(target.x,target.y,target.z+clamp(e.deltaY*.0048,-1.6,1.6));};
  const input=$('#input'),results=$('#results');
  $('#lookup').onclick=()=>{input.value='';results.replaceChildren();search.showModal();input.focus();};
  $('#dismiss').onclick=()=>search.close();
  search.onclose=()=>{input.value='';results.replaceChildren();};
  input.oninput=()=>{
    const q=input.value.trim().toLowerCase();results.replaceChildren();if(!q)return;
    rows.forEach((m,i)=>{
      if(!m.content.toLowerCase().includes(q))return;
      const b=document.createElement('button');
      b.textContent=(m.source==='agent_inferred'&&m.kind!=='self'?'她猜的：':'')+m.content;
      b.onclick=()=>{
        const [x,y,z]=points[i].xyz;target.set(x,y,clamp(z,-5,4));
        search.close();fire(m.id);
      };
      results.append(b);
    });
    if(!results.childElementCount)results.textContent='没有找到，换个词试试。';
  };
  window.addEventListener('keydown',e=>{
    if(e.altKey||e.ctrlKey||e.metaKey||e.isComposing)return;
    if(search.open){if(e.key==='Escape'){e.preventDefault();search.close();}return;}
    const k=e.key.toLowerCase();
    if(k==='escape'){
      if($('#reveal').hidden===false)quiet(false);else if(openTalk)talk(false);else if(entering)view(false);else panel(false);
    }
    if(k==='h')quiet($('#reveal').hidden);
    if(k==='m')view(!entering);
    if(k==='b'&&!entering)$('#swap').click();
    if(k==='t')panel($('#controls').hidden);
    if(k==='w')select(period,(weather+1)%skies.length);
    if(/^[1-4]$/.test(k)){play(false);select(+k-1,weather);}
    if(k===' '&&!e.target.closest('button,summary')){e.preventDefault();pause(!paused);}
    if(entering){
      if(k==='/'){e.preventDefault();$('#lookup').click();}
      if(k==='home')move(0,0,0);
      if(k==='enter'&&!e.target.closest('button,summary'))fire(field?.nearest(0,0));
      if(k.startsWith('arrow')){e.preventDefault();move(target.x+Number(k==='arrowright')-Number(k==='arrowleft'),target.y+Number(k==='arrowup')-Number(k==='arrowdown'),target.z);}
    }
  });
  function request(){if(ready&&!frame&&!lost&&!document.hidden)frame=requestAnimationFrame(draw);}
  function resize(){
    if(!renderer)return;
    camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix();
    renderer.setPixelRatio(Math.min(devicePixelRatio,1.6));renderer.setSize(innerWidth,innerHeight,false);request();
  }
  function draw(now){
    frame=0;if(lost||!ready)return;
    const dt=prev?clamp((now-prev)/1000,0,.08):0;prev=now;
    const state=sky.advance(paused?0:dt);clock=state.time;
    if(cycle&&clock>=changeAt){select((period+1)%4,weather);changeAt=clock+3.65;}
    const goal=Number(entering);
    unfold=paused||reduced.matches?goal:clamp(unfold+(entering?.9:-1.45)*dt,0,1);
    const damp=Math.round(6*state.weather[0]+11*state.weather[1]+5*state.weather[2]);
    body.style.setProperty('--damp',damp+'%');
    const viewPulse=()=>{
      eye.lerp(target,paused?1:1-Math.exp(-dt*5.4));
      camera.position.set(eye.x+.54*Math.sin(.194*clock),eye.y+.26*Math.sin(.31*clock),13.3+eye.z+.48*Math.sin(.28*clock));
      camera.lookAt(eye.x*.85-.29*Math.sin(clock*.14),eye.y*.85+.11*Math.sin(.35*clock),-1.25);
      if(!paused&&clock>=nextPulse&&unfold>.24&&!search.open){
        const order=[0,4,1,2,9,3,6,0,7,15];
        field.fire(points[order[step++%order.length]].id,clock,step%3===1?1.45:1.07);
        nextPulse=clock+2.26+.75*Math.sin(step*1.67);
      }
      field.update(camera,clock,canvas.height,unfold,origin,state.weather);renderer.render(scene,camera);
    };
    world.render(state,background,unfold,origin,viewPulse);
    if(!paused)request();
  }
  function notice(s){$('#message').hidden=!s;$('#message').textContent=s;}
  function bind(){
    world=WindowLight.create(T,renderer,textures);
    field=YuandaiPulse.create(T,scene);field.set(points,links);ready=true;lost=false;
    prev=0;resize();notice('');body.dataset.ready='true';
  }
  function release(){world?.dispose();field?.dispose();field=world=null;ready=false;}
  async function init(){
    locationLabel();panel(true);pause(paused);select(0,0,true);$('#swap').hidden=!useRoom;
    const gl=canvas.getContext('webgl2',{antialias:true,alpha:false});
    if(!gl){notice('当前浏览器无法显示联动光影，请使用支持 WebGL 2 的浏览器。');return;}
    renderer=new T.WebGLRenderer({canvas,context:gl,antialias:true});
    textures=await Promise.all((useRoom?['morning','noon','evening','night','mask']:[]).map(async key=>{
      const image=new Image();image.src=RoomPlates[key];await image.decode();
      const tex=new T.Texture(image);tex.needsUpdate=true;return tex;
    }));
    bind();
  }
  window.addEventListener('resize',resize);
  reduced.addEventListener('change',e=>{if(e.matches)pause(true);});
  document.addEventListener('visibilitychange',()=>{prev=0;if(document.hidden){cancelAnimationFrame(frame);frame=0;}else request();});
  canvas.addEventListener('webglcontextlost',e=>{
    e.preventDefault();lost=true;release();notice('画面暂时中断，正在等待图形恢复。');
  });
  canvas.addEventListener('webglcontextrestored',()=>queueMicrotask(()=>{if(textures)bind();}));
  window.addEventListener('pagehide',e=>{
    if(e.persisted)return;
    cancelAnimationFrame(frame);release();textures?.forEach(t=>t.dispose());renderer?.dispose();widths.disconnect();
  });
  init().catch(e=>{console.error(e);notice('场景未能载入，请重新打开完整离线样片。');});
})();
