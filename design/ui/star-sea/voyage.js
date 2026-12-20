/* 05 独立观察台。时间和镜头由宿主推进。 */
(async()=>{
  'use strict';
  const $=id=>document.getElementById(id),canvas=$('sea'),T=window.THREE;
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  let frame,failed=false,renderer,water,whale,vault;
  function fail(message){
    failed=true;cancelAnimationFrame(frame);$('hud').hidden=$('restore').hidden=true;
    $('notice').hidden=false;$('notice').textContent=message;console.warn('[黛屿体检]',message);
  }
  if(!T||!window.YuandaiIsles||!window.YuandaiWhale||!window.YuandaiFlight)return fail('缺少渲染模块，请使用完整样片。');
  const scene=new T.Scene(),camera=new T.PerspectiveCamera(59,1,.1,850);scene.add(camera);
  try{
    $('vault').src=window.YuandaiVault;
    await $('vault').decode();
    renderer=new T.WebGLRenderer({canvas,antialias:true,powerPreference:'high-performance'});
    vault=new T.Texture($('vault'));vault.wrapS=T.RepeatWrapping;vault.needsUpdate=true;
    water=YuandaiIsles.create(T,scene,vault);whale=YuandaiWhale.create(T,scene,water);
  }catch(e){console.error(e);return fail('黛屿未能绘制，请使用完整离线文件并启用图形加速。');}
  canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();fail('图形设备已中断，请在恢复后刷新。');});
  const flight=YuandaiFlight.create(T,camera),keys=new Set(),buttons=[...document.querySelectorAll('[data-view]')];
  let time=0,playing=!reduced.matches,view=0,animal=true,stars=true,dirty=true,last=0;
  let journey=0,cycle=6,blend=0;
  const old=new T.Object3D(),aim=new T.Vector3(),drag=new Map();
  const positions=[[5.1,3.2,23],[7,9,-6],[-8,-13,13]];
  const targets=[[5.1,6.89,-10],[23,14,-37],[-5,-8,0]];
  const course=pts=>new T.CatmullRomCurve3(pts.map(p=>new T.Vector3(...p)),true);
  const track=course([positions[0],[2,2.2,12],[4,-2.8,7],[-4,-11,-3],[-9,-15,-12],
    [3,-7,-20],[14,-1.6,-24],[19,6,-23],[12,14,-17],[6,11,-6],[-5,7,7],[-3,5,19]]);
  const gaze=course([targets[0],[1,3,-10],[-2,-3,-9],[-7,-13,-12],[6,-8,-14],
    [18,-3,-31],[22,10,-35],[23,15,-38],[24,17,-39],[11,11,-27],[-6,8,-58],[-3,6,-31]]);
  function sync(){
    buttons.forEach((btn,i)=>btn.setAttribute('aria-pressed',String(i===view)));
    $('sail').setAttribute('aria-pressed',String(view===3));$('whale').setAttribute('aria-pressed',String(animal));
    $('play').ariaLabel=playing?'暂停':'播放';$('glyph').setAttribute('d',playing?'M5 4h5v16H5zM14 4h5v16h-5z':'M5 3L21 12 5 21Z');
    dirty=true;
  }
  function reset(){keys.clear();drag.clear();flight.stop();}
  function cameraAt(i){
    old.position.copy(camera.position);old.quaternion.copy(camera.quaternion);
    blend=playing&&!reduced.matches?.95:0;view=i;reset();
    if(i===3){journey=0;playing=true;}
    sync();
  }
  function take(){if(view!==-1){view=-1;blend=0;flight.take();sync();}}
  function pause(){playing=!playing;last=0;sync();}
  function guide(open){$('guide').hidden=!open;$('help').setAttribute('aria-expanded',String(open));}
  function hide(){guide(false);$('hud').hidden=!$('hud').hidden;$('restore').hidden=!$('hud').hidden;}
  async function full(){
    try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}
    catch{$('full').title='请在浏览器中打开后使用全屏';}
  }
  buttons.forEach((b,i)=>b.onclick=()=>cameraAt(i));
  $('sail').onclick=()=>cameraAt(3);
  $('play').onclick=pause;$('hide').onclick=$('restore').onclick=hide;$('full').onclick=full;
  $('help').onclick=()=>guide($('guide').hidden);
  $('whale').onclick=()=>{animal=!animal;sync();};
  $('jump').onclick=()=>{cycle=11.95;animal=true;playing=true;last=0;cameraAt(0);};
  function resize(){
    const w=canvas.clientWidth,h=canvas.clientHeight;if(!w||!h)return;
    renderer.setPixelRatio(Math.min(devicePixelRatio,Math.sqrt(3000000/(w*h))));renderer.setSize(w,h,false);
    camera.aspect=w/h;camera.fov=w<h?74:59;camera.updateProjectionMatrix();dirty=true;
  }
  const motion=['w','s','a','d','q','e','arrowleft','arrowright','arrowup','arrowdown'];
  window.addEventListener('keydown',e=>{
    if(failed||e.altKey||e.ctrlKey||e.metaKey)return;
    const k=e.key.toLowerCase();
    if(k==='escape'){guide(false);if($('hud').hidden)hide();return;}
    if(motion.includes(k)){e.preventDefault();take();keys.add(k);return;}
    if(e.repeat)return;
    const action={' ':pause,'1':()=>cameraAt(0),'2':()=>cameraAt(1),'3':()=>cameraAt(2),
      r:()=>cameraAt(0),g:()=>{stars=!stars;dirty=true;},b:$('whale').onclick,h:hide,f:full,'?':$('help').onclick}[k];
    if(action){e.preventDefault();action();}
  });
  window.addEventListener('keyup',e=>keys.delete(e.key.toLowerCase()));window.addEventListener('blur',reset);
  canvas.onpointerdown=e=>{if(e.button!==0)return;guide(false);canvas.setPointerCapture(e.pointerId);drag.set(e.pointerId,e);};
  canvas.onlostpointercapture=e=>drag.delete(e.pointerId);
  canvas.onpointermove=e=>{
    const prev=drag.get(e.pointerId);if(!prev)return;
    take();drag.set(e.pointerId,e);
    if(drag.size===2){
      const other=[...drag.values()].find(p=>p.pointerId!==e.pointerId);
      const dist=p=>Math.hypot(p.clientX-other.clientX,p.clientY-other.clientY);
      camera.translateZ((dist(prev)-dist(e))*.048);
    }else flight.look((prev.clientX-e.clientX)*.004,(prev.clientY-e.clientY)*.004);
    dirty=true;
  };
  canvas.addEventListener('wheel',e=>{if(e.ctrlKey)return;e.preventDefault();take();camera.translateZ(T.MathUtils.clamp(e.deltaY*(e.deltaMode?.31:.013),-4,4));dirty=true;},{passive:false});
  const axis=(a,b)=>Number(keys.has(a))-Number(keys.has(b));
  function move(dt){
    if(view!==-1){
      if(view===3){
        if(playing)journey=(journey+dt/56)%1;
        track.getPoint(journey,camera.position);gaze.getPoint(journey,aim);
      }else{
        camera.position.fromArray(positions[view]);aim.fromArray(targets[view]);
      }
      camera.lookAt(aim);
      if(blend>0){
        if(playing)blend=Math.max(0,blend-dt);
        const f=T.MathUtils.smoothstep(blend,0,.95);
        camera.position.lerp(old.position,f);camera.quaternion.slerp(old.quaternion,f);
      }
      return;
    }
    const yaw=axis('arrowleft','arrowright'),pitch=axis('arrowup','arrowdown');
    if(yaw||pitch)flight.look(yaw*dt*1.2,pitch*dt);
    const moving=flight.move(dt,axis('w','s'),axis('d','a'),axis('e','q'),7,reduced.matches);
    dirty=dirty||moving||!!yaw||!!pitch;
  }
  function tick(now){
    if(failed||document.hidden)return;
    const dt=last?Math.min((now-last)/1000,.09):0;last=now;
    if(playing){time+=dt;cycle=(cycle+dt)%46;}
    move(dt);
    if(playing||dirty){
      const pose=whale.update(Math.min(cycle,28),animal&&cycle<28);
      water.update(camera,time,cycle,pose,canvas.height,stars);renderer.render(scene,camera);
      if(!$('notice').hidden){
        if(renderer.info.programs.some(p=>p.diagnostics?.runnable===false))return fail('着色器未通过设备检查，请换用支持 WebGL 的浏览器。');
        $('notice').hidden=true;$('hud').hidden=false;
      }
      dirty=false;
    }
    frame=requestAnimationFrame(tick);
  }
  function start(){cancelAnimationFrame(frame);reset();last=0;dirty=true;if(!document.hidden)frame=requestAnimationFrame(tick);}
  reduced.addEventListener('change',()=>{if(reduced.matches){playing=false;reset();sync();}});
  window.addEventListener('resize',resize);document.addEventListener('visibilitychange',start);
  window.addEventListener('pagehide',e=>{cancelAnimationFrame(frame);if(!e.persisted){whale.dispose();water.dispose();vault.dispose();renderer.dispose();}});
  window.addEventListener('pageshow',e=>{if(e.persisted)start();});
  resize();sync();start();
})();
