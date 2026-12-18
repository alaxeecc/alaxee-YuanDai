/* 离线样片外壳。只有这里接触页面、输入、演示路线与性能采样。 */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const canvas = $('sea'), notice = $('notice'), T = window.THREE;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let renderer, field, frame, failed = false;
  function fail(message) {
    failed = true;
    cancelAnimationFrame(frame);
    $('hud').hidden = $('restore').hidden = true;
    notice.hidden = false;
    notice.textContent = message;
    console.warn('[星海体检]', message);
  }
  if (!T || !window.YuandaiTide || !window.YuandaiFlight) return fail('未找到渲染模块，请从完整仓库打开样片。');
  const scene = new T.Scene(), camera = new T.PerspectiveCamera(64,1,.12,1200);
  scene.add(camera);
  try {
    renderer = new T.WebGLRenderer({canvas,alpha:true,antialias:true,powerPreference:'high-performance'});
    field = YuandaiTide.create(T,scene);
  } catch (err) {
    console.error(err);
    return fail('无法启动三维星海。请启用浏览器图形加速，再重新打开。');
  }
  canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();fail('图形设备已中断。恢复后请刷新样片。');});
  const flight = YuandaiFlight.create(T,camera);
  const base = {...YuandaiTide.defaults, speed:1, resolution:1};
  const settings = {...base};
  const controls = [
    ...(YuandaiTide.version===3 ? [['highlight','浪头高光',0,1]] : []),
    ['density','星尘密度',0,1.5],['size','星尘大小',.4,2],['cloud','星云浓度',0,2],['depth','云层厚度',.25,2],
    ['height',field.disturb?'涡流强度':'浪高',0,2],['period','潮汐周期',.4,2],['flow','流速',0,2],['fog','雾深',.1,2],
    ['direction','光位',-1,1],['light','光强',0,2],['glow','辉光',0,2],['exposure','曝光',.4,1.8],
    ['warmth','冷暖',-1,1],['speed','穿行速度',.25,2.5],['resolution','分辨率',.5,1.5]
  ];
  const keys = new Set(), touches = new Map();
  const fixedStart=YuandaiTide.version===3;
  let paused=reduced.matches, auto=!paused && !fixedStart, elapsed=0, last=0, dirty=true, blending=0;
  let sampleStart=0, samples=0, wheel=0;
  const startPose = new T.Object3D();
  // 02 开场先停在交汇处，只看水动；之后才渐渐进入闭合航线。
  let still=field.disturb?5:0;
  const path = new T.CatmullRomCurve3((fixedStart?[
    [0,1,13],[0,1,1],[-3,1,-9],[-4,-1,-20],[6,-4,-33],[20,-1,-34],
    [29,4,-21],[20,6,-8],[11,4,-1],[8,1,12],[4,1,22],[0,1,23]
  ]:[
    [0,1,13],[2,1.5,-6],[10,-3,-23],[14,-12,-37],[6,-14,-54],[-13,-5,-62],
    [-30,4,-49],[-37,8,-23],[-29,2,5],[-20,-7,25],[-3,-2,32]
  ]).map(p=>new T.Vector3(...p)),true);
  const ahead = new T.Vector3();
  function cruise(dt) {
    if(still>0){
      still=Math.max(0,still-dt);
      dt*=1-T.MathUtils.smoothstep(still,0,1.6);
    }
    elapsed=(elapsed+dt*settings.speed/94)%1;
    path.getPoint(elapsed,camera.position);
    path.getPoint((elapsed+.043)%1,ahead);
    ahead.y=camera.position.y+(ahead.y-camera.position.y)*.6+Math.sin(elapsed*Math.PI*6)*1.8;
    camera.lookAt(ahead);
    if (blending>0) {
      blending=Math.max(0,blending-dt/2.3);
      const t=blending*blending*(3-2*blending);
      camera.position.lerp(startPose.position,t);
      camera.quaternion.slerp(startPose.quaternion,t);
    }
  }
  function resetInput() {keys.clear(); touches.clear(); wheel=0; flight.stop();}
  function sync() {
    $('tour').setAttribute('aria-pressed',String(auto));
    $('free').setAttribute('aria-pressed',String(!auto));
    $('pause').ariaLabel=paused?'继续':'暂停';
    $('pause').title=$('pause').ariaLabel+' (空格)';
    $('playIcon').setAttribute('d',paused?'M6 3L21 12 6 21Z':'M6 4h4v16H6zM14 4h4v16h-4z');
    dirty=true;
  }
  function release() {
    if (!auto) return;
    auto=false; blending=0; flight.take(); sync();
  }
  function home() {
    resetInput(); elapsed=blending=0; cruise(0); flight.take(); sync();
  }
  function pause() {paused=!paused; resetInput(); sync();}
  function tour() {
    if (!auto) {
      resetInput(); startPose.position.copy(camera.position); startPose.quaternion.copy(camera.quaternion);
      auto=true; blending=reduced.matches?0:1;
    }
    paused=false; sync();
  }
  function resize() {
    const w=canvas.clientWidth, h=canvas.clientHeight;
    if (!w || !h) return;
    const ratio=Math.min(settings.resolution*devicePixelRatio,Math.sqrt(3600000/(w*h)));
    renderer.setPixelRatio(ratio); renderer.setSize(w,h,false);
    camera.aspect=w/h; camera.updateProjectionMatrix(); dirty=true;
  }
  for (const [key,title,min,max] of controls) {
    const label=document.createElement('label'), input=document.createElement('input'), value=document.createElement('output');
    input.type='range'; input.min=min; input.max=max; input.step=.05; input.id=key;
    input.value=settings[key]; value.value=settings[key].toFixed(2);
    label.append(title,input,value); $('sliders').append(label);
    input.addEventListener('input',()=>{
      settings[key]=input.valueAsNumber; value.value=settings[key].toFixed(2);
      if (key==='resolution') resize();
      field.configure(settings); dirty=true;
    });
  }
  $('reset').onclick=()=>{
    for(const [key] of controls){$(key).value=base[key];$(key).dispatchEvent(new Event('input'));}
  };
  $('save').onclick=()=>{
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([JSON.stringify(settings,null,2)],{type:'application/json'}));
    a.download=`yuandai-tide-0${YuandaiTide.version || (field.disturb?2:1)}.json`;
    a.click(); setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  };
  function panel(id) {
    for(const [name,button] of [['settings','tune'],['guide','help']]) {
      const show=name===id && $(name).hidden;
      $(name).hidden=!show; $(button).setAttribute('aria-expanded',String(show));
    }
  }
  function hide() {
    panel(null); $('hud').hidden=!$('hud').hidden; $('restore').hidden=!$('hud').hidden;
    if (!$('hud').hidden) $('hide').focus({preventScroll:true});
    else document.activeElement?.blur();
  }
  async function full() {
    try {
      if(document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch { $('full').title='当前窗口不支持全屏，请在浏览器中打开'; }
  }
  $('tune').onclick=()=>panel('settings'); $('help').onclick=()=>panel('guide');
  $('hide').onclick=$('restore').onclick=hide; $('full').onclick=full;
  $('pause').onclick=pause; $('back').onclick=home; $('free').onclick=release; $('tour').onclick=tour;
  document.addEventListener('fullscreenchange',()=>{
    $('full').ariaLabel=document.fullscreenElement?'退出全屏':'全屏'; $('full').title=$('full').ariaLabel+' (F)';
  });
  let wakeTime=0;
  function pulse(){
    if(!field.disturb || wakeTime>0)return;
    release();resetInput(); paused=false;sync();
    const origin=camera.getWorldDirection(new T.Vector3()).multiplyScalar(13).add(camera.position);
    if(field.disturb(origin)){wakeTime=10;$('pulse').disabled=true;}
  }
  if($('pulse'))$('pulse').onclick=pulse;
  const motion=['w','s','a','d','q','e','arrowleft','arrowright','arrowup','arrowdown'];
  window.addEventListener('keydown',e=>{
    if (failed || e.ctrlKey || e.altKey || e.metaKey) return;
    const k=e.key.toLowerCase();
    if(k==='escape'){panel(null); if($('hud').hidden) hide();return;}
    if(e.target.matches('input') && k.startsWith('arrow')) return;
    if(motion.includes(k)){e.preventDefault();release();keys.add(k);return;}
    if(k==='shift'){keys.add(k);return;}
    if(e.repeat || (k===' ' && e.target.matches('button,input'))) return;
    if(k==='g' && $('highlight')){
      $('highlight').value=settings.highlight>0?0:1;
      $('highlight').dispatchEvent(new Event('input'));return;
    }
    const act={' ':pause, r:home, h:hide, f:full, b:pulse, '?':()=>panel('guide')}[k];
    if(act){e.preventDefault();act();}
  });
  window.addEventListener('keyup',e=>keys.delete(e.key.toLowerCase()));
  window.addEventListener('blur',resetInput);
  canvas.addEventListener('pointerdown',e=>{
    if(e.button!==0)return;
    canvas.focus({preventScroll:true}); canvas.setPointerCapture(e.pointerId);
    touches.set(e.pointerId,e); panel(null);
  });
  canvas.addEventListener('pointermove',e=>{
    const old=touches.get(e.pointerId); if(!old)return;
    const dx=e.clientX-old.clientX,dy=e.clientY-old.clientY;
    if(!dx && !dy)return;
    release(); touches.set(e.pointerId,e);
    if(touches.size===2){
      const other=[...touches.values()].find(p=>p.pointerId!==e.pointerId);
      const distance=p=>Math.hypot(p.clientX-other.clientX,p.clientY-other.clientY);
      camera.translateZ((distance(old)-distance(e))*.075*settings.speed);
    } else flight.look(-dx*.004,-dy*.004);
    dirty=true;
  });
  canvas.addEventListener('lostpointercapture',e=>touches.delete(e.pointerId));
  canvas.addEventListener('wheel',e=>{
    if(e.ctrlKey)return;
    e.preventDefault(); release();
    const amount=Math.max(-8,Math.min(8,e.deltaY*(e.deltaMode? .55:.026)))*settings.speed;
    if (reduced.matches) camera.translateZ(amount); else wheel+=amount;
    dirty=true;
  },{passive:false});
  reduced.addEventListener('change',()=>{if(reduced.matches){paused=true;release();resetInput();sync();}});
  const axis=(a,b)=>Number(keys.has(a))-Number(keys.has(b));
  function navigate(dt) {
    const yaw=axis('arrowleft','arrowright'),pitch=axis('arrowup','arrowdown');
    if(yaw||pitch)flight.look(yaw*dt*1.2,pitch*dt);
    const step=wheel*(1-Math.exp(-dt*11)); wheel-=step;
    if(Math.abs(wheel)<.001)wheel=0;
    camera.translateZ(step);
    const moving=flight.move(dt,axis('w','s'),axis('d','a'),axis('e','q'),(keys.has('shift')?24:7)*settings.speed,reduced.matches);
    dirty=dirty||moving||!!step||!!yaw||!!pitch;
  }
  function tick(now) {
    if (failed || document.hidden) return;
    const dt=last?Math.min(.08,(now-last)*.001):0; last=now;
    if(auto){if(!paused)cruise(dt);} else navigate(dt);
    if(!paused || dirty){
      if(!paused && wakeTime>0){
        wakeTime=Math.max(0,wakeTime-dt);
        $('pulse').disabled=wakeTime>0;
        $('pulse').textContent=wakeTime>0?'涌动中':'暗涌';
      }
      field.update(camera,paused?0:dt,canvas.height);
      renderer.render(scene,camera);
      if(!notice.hidden){
        if(renderer.info.programs.some(p=>p.diagnostics?.runnable===false))return fail('着色器未通过设备检查，请换用支持 WebGL 的浏览器。');
        notice.hidden=true; $('hud').hidden=false;
      }
      dirty=false; samples++;
    }
    if(now-sampleStart>750 || (paused && !$('stats').textContent.startsWith('已暂停'))){
      const fps=Math.round(1000*samples/(now-sampleStart));
      $('stats').textContent=`${paused?'已暂停':fps+' 帧/秒'} · ${canvas.width} × ${canvas.height}`;
      sampleStart=now; samples=0;
    }
    frame=requestAnimationFrame(tick);
  }
  function start() {
    cancelAnimationFrame(frame); resetInput(); last=samples=0; sampleStart=performance.now(); dirty=true;
    if(!document.hidden)frame=requestAnimationFrame(tick);
  }
  document.addEventListener('visibilitychange',start);
  window.addEventListener('resize',resize);
  window.addEventListener('pagehide',e=>{
    cancelAnimationFrame(frame);
    if(!e.persisted){field.dispose();renderer.dispose();}
  });
  window.addEventListener('pageshow',e=>{if(e.persisted)start();});
  home(); resize(); start();
})();
