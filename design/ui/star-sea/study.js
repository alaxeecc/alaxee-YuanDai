/* 04 观察台：随行和四个固定机位共享世界与时间。B 关鲸，G 开星。 */
(()=>{
  'use strict';
  const $=id=>document.getElementById(id),canvas=$('sea'),T=window.THREE;
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  let frame,failed=false,renderer,water,whale;
  function fail(message){
    failed=true;cancelAnimationFrame(frame);$('hud').hidden=$('restore').hidden=true;
    $('notice').hidden=false;$('notice').textContent=message;console.warn('[水体体检]',message);
  }
  if(!T||!window.YuandaiOcean||!window.YuandaiWhale||!window.YuandaiFlight)return fail('缺少渲染模块，请使用完整样片。');
  const scene=new T.Scene(),camera=new T.PerspectiveCamera(54,1,.08,600);scene.add(camera);
  try{
    renderer=new T.WebGLRenderer({canvas,antialias:true,powerPreference:'high-performance'});
    water=YuandaiOcean.create(T,scene);whale=YuandaiWhale.create(T,scene,water);
  }catch(e){console.error(e);return fail('无法启动水体实验。请启用浏览器图形加速并刷新。');}
  canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();fail('图形设备已中断，请在恢复后刷新。');});
  const flight=YuandaiFlight.create(T,camera),keys=new Set(),buttons=[...document.querySelectorAll('[data-view]')];
  let time=4,playing=!reduced.matches,speed=1,view=0,free=false,follow=true,animal=true,stars=false,dirty=true,last=0;
  const aim=new T.Vector3(),drag=new Map();
  function sync(){
    $('follow').setAttribute('aria-pressed',String(!free && follow));
    buttons.forEach((btn,i)=>btn.setAttribute('aria-pressed',String(!free && !follow && i===view)));
    $('stars').setAttribute('aria-pressed',String(stars));$('animal').setAttribute('aria-pressed',String(animal));
    $('play').ariaLabel=playing?'暂停':'播放';$('scale').textContent=speed+'×';
    $('glyph').setAttribute('d',playing?'M5 4h5v16H5zM14 4h5v16h-5z':'M5 3L21 12 5 21Z');
    document.body.classList.toggle('free',free);dirty=true;
  }
  function reset(){keys.clear();drag.clear();flight.stop();}
  function cameraAt(i){view=i;reset();free=false;follow=false;sync();}
  $('follow').onclick=()=>{reset();free=false;follow=true;sync();};
  function take(){if(!free){free=true;follow=false;flight.take();sync();}}
  function pause(){if(!playing && time>=28)time=0;playing=!playing;last=0;sync();}
  function guide(open){$('guide').hidden=!open;$('help').setAttribute('aria-expanded',String(open));}
  function hide(){guide(false);$('hud').hidden=!$('hud').hidden;$('restore').hidden=!$('hud').hidden;}
  async function full(){
    try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}
    catch{$('full').title='请在浏览器中打开后使用全屏';}
  }
  buttons.forEach((b,i)=>b.onclick=()=>cameraAt(i));
  $('play').onclick=pause;$('hide').onclick=$('restore').onclick=hide;$('full').onclick=full;
  $('help').onclick=()=>guide($('guide').hidden);
  $('scale').onclick=()=>{speed=speed===1?.5:speed===.5?.25:1;sync();};
  $('animal').onclick=()=>{animal=!animal;sync();};$('stars').onclick=()=>{stars=!stars;sync();};
  $('jump').onclick=()=>{time=11.5;animal=true;playing=true;last=0;cameraAt(2);};
  $('seek').oninput=()=>{time=$('seek').valueAsNumber;playing=false;sync();};
  function resize(){
    const w=canvas.clientWidth,h=canvas.clientHeight;if(!w||!h)return;
    renderer.setPixelRatio(Math.min(devicePixelRatio,Math.sqrt(2800000/(w*h))));renderer.setSize(w,h,false);
    camera.aspect=w/h;camera.updateProjectionMatrix();dirty=true;
  }
  const motion=['w','s','a','d','q','e','arrowleft','arrowright','arrowup','arrowdown'];
  window.addEventListener('keydown',e=>{
    if(failed||e.altKey||e.ctrlKey||e.metaKey)return;
    const k=e.key.toLowerCase();
    if(k==='escape'){guide(false);if($('hud').hidden)hide();return;}
    if(e.target.matches('input') && k.startsWith('arrow'))return;
    if(motion.includes(k)){e.preventDefault();take();keys.add(k);return;}
    if(e.repeat)return;
    if(k===' '&&e.target.matches('button:focus-visible')&&e.target!==$('play'))return;
    const action={' ':pause,'1':()=>cameraAt(0),'2':()=>cameraAt(1),'3':()=>cameraAt(2),'4':()=>cameraAt(3),
      r:()=>cameraAt(view),g:$('stars').onclick,b:$('animal').onclick,h:hide,f:full,'?':$('help').onclick}[k];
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
    if(!free){
      const width=Math.min(1,camera.aspect/1.27);
      if(follow && time<13.45){
        const lift=T.MathUtils.smoothstep(time,6.,14.);
        camera.position.set(-10+9*lift,-26+12*lift,13/width);
        aim.set(-15+time*.66+4*lift,-21+15*lift,-2+2*lift);
      }else if(follow && time<17.62){
        camera.position.set(4,2.1,19/width);aim.set(2,3.4,0);
      }else if(follow){
        const dive=T.MathUtils.smoothstep(time,17.6,27.8);
        camera.position.set(2+12*dive,-12-8*dive,13/width);
        aim.set(6+19*dive,-4-11*dive,-7*dive);
      }else if(view===0){
        camera.position.set(-10,-26,13/width);aim.set(-12,-20,-2);
      }else if(view===1){
        camera.position.set(1,-10,10/width);aim.set(1,-1,0);
      }else if(view===2){
        camera.position.set(4,2.1,19/width);aim.set(2,3.4,0);
      }else{
        camera.position.set(-9,-15,14/width);aim.set(-10,-23,-1);
      }
      camera.lookAt(aim);return;
    }
    const yaw=axis('arrowleft','arrowright'),pitch=axis('arrowup','arrowdown');
    if(yaw||pitch)flight.look(yaw*dt*1.2,pitch*dt);
    const moving=flight.move(dt,axis('w','s'),axis('d','a'),axis('e','q'),5.2,reduced.matches);
    camera.position.y=T.MathUtils.clamp(camera.position.y,-26.5,16);
    dirty=dirty||moving||!!yaw||!!pitch;
  }
  function tick(now){
    if(failed||document.hidden)return;
    const dt=last?Math.min((now-last)/1000,.09):0;last=now;
    if(playing){
      time+=dt*speed;
      if(time>=28)time=0;
    }
    move(dt);
    if(playing||dirty){
      const pose=whale.update(time,animal);water.update(camera,time,pose,stars);renderer.render(scene,camera);
      if(!$('notice').hidden){
        if(renderer.info.programs.some(p=>p.diagnostics?.runnable===false))return fail('着色器未通过设备检查，请换用支持 WebGL 的浏览器。');
        $('notice').hidden=true;$('hud').hidden=false;
      }
      $('seek').value=time;$('time').value=time.toFixed(1)+' / 28 s';dirty=false;
    }
    frame=requestAnimationFrame(tick);
  }
  function start(){cancelAnimationFrame(frame);reset();last=0;dirty=true;if(!document.hidden)frame=requestAnimationFrame(tick);}
  reduced.addEventListener('change',()=>{if(reduced.matches){playing=false;reset();sync();}});
  window.addEventListener('resize',resize);document.addEventListener('visibilitychange',start);
  window.addEventListener('pagehide',e=>{cancelAnimationFrame(frame);if(!e.persisted){whale.dispose();water.dispose();renderer.dispose();}});
  window.addEventListener('pageshow',e=>{if(e.persisted)start();});
  resize();sync();start();
})();
