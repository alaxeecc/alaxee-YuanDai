(() => {
  'use strict';
  const $=selector=>document.querySelector(selector), T=THREE;
  const {points,links,rows}=pulseStudy;
  const canvas=$('#pulse'), mind=$('#mind'), search=$('#queryPanel'), entrance=$('#entrance');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const scene=new T.Scene(),camera=new T.PerspectiveCamera(49,1,.12,86);
  const origin=new T.Vector2(), eye=new T.Vector3(), target=new T.Vector3(), aim=new T.Vector3();
  const bloom=AxLight.bloom($('#xiHome'));
  document.querySelectorAll('.ax-light').forEach(AxLight.track);
  let renderer,field,t=0,progress=0,opening=false,frame=0,previous=0,paused=reduced.matches;
  let next=0,step=0,drag=null,touch=null,hover=null,scheduled=[],lost=false;
  const clamp=(x,a,b)=>Math.min(b,Math.max(a,x));
  const hands=new Map();
  function notice(message){$('#unavailable').hidden=!message;$('#unavailable').textContent=message;}
  function resize(){
    if(!renderer)return;
    camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix();
    renderer.setPixelRatio(Math.min(1.7,devicePixelRatio));renderer.setSize(innerWidth,innerHeight,false);
    const r=entrance.getBoundingClientRect();origin.set(2*(r.left+r.width*.5)/innerWidth-1,1-2*(r.top+r.height*.5)/innerHeight);
    request();
  }
  function boot(){
    if(renderer)return;
    const gl=canvas.getContext('webgl2',{antialias:true,alpha:false,powerPreference:'high-performance'});
    if(!gl){notice('此浏览器无法显示星脉，仍可以查找记忆。');return;}
    renderer=new T.WebGLRenderer({canvas,context:gl,antialias:true});
    field=YuandaiPulse.create(T,scene);field.set(points,links);resize();
    // Do not let compilation eat the first half of the entrance.
    camera.position.z=13.3;field.update(camera,t,canvas.height,0,origin);renderer.render(scene,camera);
  }
  function request(){if(!frame&&!document.hidden&&!mind.hidden)frame=requestAnimationFrame(draw);}
  function draw(now){
    frame=0;
    const dt=previous?clamp((now-previous)/1000,0,.06):0;previous=now;
    if(!paused&&!lost)t+=dt;
    const goal=opening?1:0;
    progress=reduced.matches||!field||lost||paused?goal:clamp(progress+dt*(opening ? .84 : -1.46),0,1);
    const light=$('#openingLight');
    light.hidden=progress===goal;
    if(!light.hidden){
      light.style.left=`${50+origin.x*50}%`;light.style.top=`${50-origin.y*50}%`;
      light.style.opacity=1-clamp(progress*1.9,0,1);
    }
    if(progress===0&&!opening){
      mind.hidden=true;previous=0;$('#dock').inert=$('#quiet').inert=false;
      $('#homeTools').hidden=false;$('#inside').hidden=true;$('#where').textContent='客厅 · 离线样片';
      entrance.focus({preventScroll:true});return;
    }
    const k=1-(1-progress)**2, radius=Math.hypot(innerWidth,innerHeight);
    const inner=10+k*radius*1.13,outer=inner+radius*(.03+.51*Math.sin(progress*Math.PI));
    mind.style.maskImage=progress===1?'none':`radial-gradient(circle at ${(1+origin.x)*50}% ${(1-origin.y)*50}%,black ${inner}px,transparent ${outer}px)`;
    if(field&&!lost){
      const auto=paused?0:1;
      eye.lerp(target,paused?1:1-Math.exp(-dt*5.4));
      camera.position.set(eye.x+.54*Math.sin(.194*t),eye.y+.26*Math.sin(.31*t),13.3+eye.z+.48*Math.sin(.28*t));
      aim.set(eye.x*.85-.29*Math.sin(t*.14),eye.y*.85+.11*Math.sin(.35*t),-1.25);
      camera.lookAt(aim);
      if(auto&&t>=next&&progress>.28&&!search.open){
        const order=[0,4,1,2,9,3,6,0,7,15];
        const m=points[order[step++%order.length]];
        if(m)field.fire(m.id,t,step%3===1?1.45:1.07);
        next=t+2.26+.75*Math.sin(step*1.67);
      }
      field.update(camera,t,canvas.height,progress,origin);renderer.render(scene,camera);
    }
    if((!paused&&field&&!lost)||progress!==goal) request();
  }
  function syncPause(){
    const b=$('#pause');b.title=(paused?'继续':'暂停')+'（空格）';b.ariaLabel=paused?'继续':'暂停';
    b.querySelector('path').setAttribute('d',paused?'M7 4.5 19 12 7 19.5Z':'M9 5v14M15 5v14');
    b.hidden=!field||lost;
  }
  function open(){
    stopTalk();mind.hidden=false;opening=true;boot();resize();previous=0;
    if(!renderer){origin.set(document.body.dataset.side==='left'?-.92:.92,0);}
    $('#dock').inert=$('#quiet').inert=true;$('#homeTools').hidden=true;$('#inside').hidden=false;
    $('#where').textContent='记忆 · 离线样片';syncPause();request();
  }
  function close(){
    if(search.open)search.close();opening=false;hands.clear();drag=touch=null;request();
  }
  function position(x,y,z){
    const bound=(v,prev,extent)=>clamp(v,Math.min(-extent,prev),Math.max(extent,prev));
    target.set(bound(x,target.x,6.8),bound(y,target.y,4.6),clamp(z,-7.5,5.4));
    $('#reset').hidden=target.length()<.01;request();
  }
  function home(){position(0,0,0);}
  function fire(id,value=2.15){
    if(!field||lost||!id)return;
    field.fire(id,t,value);next=t+2.8;request();
  }
  function nearest(e,limit){return field?.nearest(e.clientX*2/innerWidth-1,1-e.clientY*2/innerHeight,limit);}
  function adjacent(){return field?.nearest(0,0);}
  const separation=()=>{const [a,b]=[...hands.values()];return Math.hypot(a.x-b.x,a.y-b.y);};
  canvas.onpointerdown=e=>{
    if(!opening||e.button!==0)return;
    canvas.setPointerCapture(e.pointerId);hands.set(e.pointerId,{x:e.clientX,y:e.clientY});
    if(hands.size===1)drag={x:e.clientX,y:e.clientY,start:target.clone(),moved:false};
    else {drag=null;touch={dist:separation(),depth:target.z};}
  };
  canvas.onpointermove=e=>{
    if(hands.has(e.pointerId))hands.set(e.pointerId,{x:e.clientX,y:e.clientY});
    if(touch&&hands.size>=2)position(target.x,target.y,touch.depth+(separation()-touch.dist)*.022);
    else if(drag){
      const x=e.clientX-drag.x,y=e.clientY-drag.y;
      if(Math.hypot(x,y)>5)drag.moved=true;
      if(drag.moved){const p=(13.3+drag.start.z)/innerHeight;position(drag.start.x-x*p,drag.start.y+y*p,drag.start.z);}
    }else if(!hands.size&&e.pointerType!=='touch'){
      const id=nearest(e,.095);canvas.classList.toggle('near',!!id);
      if(id&&id!==hover&&!paused)fire(id,.85);hover=id;
    }
  };
  canvas.onpointerleave=()=>{hover=null;canvas.classList.remove('near');};
  canvas.onpointerup=e=>{
    if(drag&&!drag.moved)fire(nearest(e));
    hands.delete(e.pointerId);drag=null;if(hands.size<2)touch=null;
  };
  canvas.onpointercancel=e=>{hands.delete(e.pointerId);drag=touch=null;};
  canvas.onwheel=e=>{e.preventDefault();position(target.x,target.y,target.z+clamp(e.deltaY*.0048,-1.6,1.6));};
  entrance.onclick=open;$('#back').onclick=close;$('#reset').onclick=home;
  $('#sideSwitch').onclick=()=>{document.body.dataset.side=document.body.dataset.side==='left'?'right':'left';};
  $('#pause').onclick=()=>{paused=!paused;previous=0;syncPause();request();};
  reduced.addEventListener('change',e=>{if(e.matches){paused=true;syncPause();request();}});
  window.addEventListener('resize',resize);
  document.addEventListener('visibilitychange',()=>{previous=0;if(document.hidden){cancelAnimationFrame(frame);frame=0;}else request();});
  canvas.addEventListener('webglcontextlost',e=>{
    e.preventDefault();lost=true;
    // Drop the old geometry listeners while its context is lost. Otherwise r149
    // sends old VAOs to the restored context the next time the field is disposed.
    field?.dispose();field=null;
    syncPause();notice('画面暂时中断，仍可以查找记忆。');request();
  });
  canvas.addEventListener('webglcontextrestored',()=>queueMicrotask(()=>{
    if(!renderer)return;
    field=YuandaiPulse.create(T,scene);field.set(points,links);
    lost=false;next=t;notice('');syncPause();resize();
  }));
  const input=$('#query'),results=$('#results');
  $('#lookup').onclick=()=>{input.value='';results.replaceChildren();search.showModal();input.focus();};
  $('#dismiss').onclick=()=>search.close();
  search.onclose=()=>{results.replaceChildren();input.value='';previous=0;request();};
  input.oninput=()=>{
    results.replaceChildren();const q=input.value.trim().toLowerCase();if(!q)return;
    for(const m of rows){
      if(!m.content.toLowerCase().includes(q))continue;
      const b=document.createElement('button');
      b.textContent=(m.source==='agent_inferred'&&m.kind!=='self'?'她猜的：':'')+m.content;
      b.onclick=()=>{
        search.close();const p=points.find(v=>v.id===m.id);
        if(!field||!p)return;
        // Bias the view toward the selected junction, including the outer ones.
        const [x,y,z]=p.xyz;
        target.set(x,y,clamp(z,-5,4));$('#reset').hidden=false;
        fire(m.id,2.75);
      };
      results.append(b);
    }
    if(!results.childElementCount)results.textContent='没有找到，换个词试试。';
  };
  window.addEventListener('keydown',e=>{
    if(e.altKey||e.metaKey||e.ctrlKey||e.isComposing)return;
    if(search.open){if(e.key==='Escape'){e.preventDefault();search.close();}return;}
    if(!opening){if(e.key==='Escape')stopTalk();return;}
    if(e.key==='Escape'){close();return;}
    if(e.key==='/'){e.preventDefault();$('#lookup').click();return;}
    if(e.target.closest('button')&&[' ','Enter'].includes(e.key))return;
    if(e.key===' '){e.preventDefault();$('#pause').click();}
    if(e.key==='Enter')fire(adjacent());
    if(e.key==='Home')home();
    if(e.key.startsWith('Arrow')){e.preventDefault();position(target.x+Number(e.key==='ArrowRight')-Number(e.key==='ArrowLeft'),target.y+Number(e.key==='ArrowUp')-Number(e.key==='ArrowDown'),target.z);}
  });
  function stopTalk(){
    scheduled.forEach(clearTimeout);scheduled=[];$('#caption').textContent='';
    $('#xiHome form span').textContent='';bloom(false,true);
  }
  function talk(){
    stopTalk();$('#xiHome form span').textContent='我回来了。';bloom(true,reduced.matches);
    const later=(ms,fn)=>scheduled.push(setTimeout(fn,ms));
    later(1450,()=>bloom(false,reduced.matches));
    later(2130,()=>{$('#caption').textContent='回来啦。今天见到橘子了吗？';});
    later(6800,stopTalk);
  }
  $('#demo').onclick=$('.seed').onclick=talk;
  $('#xiHome form').onsubmit=e=>{e.preventDefault();stopTalk();$('#caption').textContent='回来啦。今天见到橘子了吗？';scheduled.push(setTimeout(stopTalk,4200));};
  window.addEventListener('pagehide',e=>{if(!e.persisted){cancelAnimationFrame(frame);field?.dispose();renderer?.dispose();}});
  open();
})();
