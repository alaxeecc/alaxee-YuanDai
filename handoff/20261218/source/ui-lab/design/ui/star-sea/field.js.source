/* 星海环境。只拥有自己的资源；宿主提供 Three.js、场景、渲染器和时钟。 */
(function (root) {
  'use strict';
  const defaults = Object.freeze({ density: 1, size: 1, cloud: 1, depth: 1, height: 1,
    period: 1, flow: 1, fog: 1, light: 1, direction: 0, glow: 1, exposure: 1, warmth: 0 });

  // 周期 256 的三维格值噪声：沿 z 走一格相当于平移 (37,17)，相邻层打包到 RG。
  function noiseTable(T, random) {
    const data = new Uint8Array(256 * 256 * 4);
    for (let i = 0; i < data.length; i += 4) data[i] = random() * 256;
    for (let y = 0; y < 256; y++) for (let x = 0; x < 256; x++) {
      data[4 * (y * 256 + x) + 1] = data[4 * (((y + 17) & 255) * 256 + ((x + 37) & 255))];
    }
    const tex = new T.DataTexture(data, 256, 256);
    tex.minFilter = tex.magFilter = T.LinearFilter;
    tex.wrapS = tex.wrapT = T.RepeatWrapping;
    tex.needsUpdate = true;
    return tex;
  }

  const common = `
    uniform float uTime, uFlow, uHeight, uFog, uGlow, uExposure, uWarmth;
    vec3 grade(vec3 c) {
      return c * uExposure * (vec3(1.) + uWarmth * vec3(.34,.035,-.28));
    }
    float sq(float x) {return x*x;}
  `;
  const rayVertex = `
    uniform mat4 uInverseProjection, uWorld;
    varying vec3 vRay;
    void main(){
      // 使用完整投影矩阵，兼容宿主阅读卡的 setViewOffset。
      vRay = mat3(uWorld) * (uInverseProjection * vec4(position.xy,1.,1.)).xyz;
      gl_Position = vec4(position.xy,1.,1.);
    }`;
  const clouds = common + `
    uniform sampler2D uNoise;
    uniform float uCloud, uDepth, uLight, uDirection;
    varying vec3 vRay;
    float n(vec3 p){
      vec3 i=floor(p), f=fract(p); f=f*f*(3.-2.*f);
      vec2 uv=i.xy+vec2(37.,17.)*i.z+f.xy;
      vec2 z=texture2D(uNoise,(uv+.5)/256.).rg;
      return mix(z.x,z.y,f.z);
    }
    const mat3 rot=mat3(.00,.80,.60, -.80,.36,-.48, -.60,-.48,.64);
    float fbm(vec3 p){
      float f=.52*n(p); p=rot*p*2.07;
      f+=.26*n(p); p=rot*p*2.13;
      f+=.13*n(p); p=rot*p*2.17;
      return f+.065*n(p)+.032*n(rot*p*2.3);
    }
    void main(){
      vec3 ray=normalize(vRay);
      vec3 sun=normalize(vec3(.24+uDirection,.125,-1.));
      float d=length(ray-sun);
      vec3 base=vec3(.018,.021,.067)+vec3(.04,.034,.075)*(.5+.5*ray.y);
      // 三维发光尘带穿过不同深度；按近到远累积消光，留出暗色空腔。
      float jitter=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
      vec3 light=vec3(0.); float transmission=1.;
      float drift=uFlow*.004;
      for(int i=0;i<48;i++){
        float f=(float(i)+jitter)/48.;
        float r=14.+f*f*460.;
        vec3 p=(cameraPosition+ray*r)*.013;
        vec3 q=p+vec3(13.1,7.4,9.2);
        float warp=n(q*1.12+drift);
        float plane=p.y-.36*p.x+.055*p.z+.28*sin(p.z*1.8+p.x*1.1)+.32*sin(p.x*1.3+p.z*.8);
        // 在远行时生成交错的星云带，避免离开原点后只剩一张空天幕。
        float lane=abs(mod(plane+1.32*(warp-.5)+3.5,7.)-3.5);
        float envelope=exp(-lane*4.4/uDepth);
        if(envelope<.009) continue;
        vec3 fil=q*3.4+vec3(warp*2.,warp*3.5,drift);
        float gas=fbm(fil+vec3(0.,.14*drift,0.));
        float body=max(0.,gas-.35)*envelope;
        float dust=smoothstep(.48,.66,gas+.06*warp);
        float opacity=(body*2.25+.002)*(.05+f*f*1.65)*uCloud*uFog*smoothstep(14.,95.,r);
        float core=exp(-d*4.2)*uLight;
        float ridge=exp(-abs(gas-.54)*24.);
        float pink=smoothstep(.32,.72,warp+.22*ray.x+.18*sin(q.z));
        vec3 col=mix(vec3(.085,.24,.62),vec3(.72,.205,.49),pink);
        col+=vec3(1.,.58,.34)*core*1.8;
        float shine=(.26+1.8*ridge+.65*envelope)*(.48+.78*n(2.*q))*(1.-.88*dust);
        light+=transmission*opacity*col*shine;
        transmission*=exp(-opacity*(.7+1.7*dust));
      }
      vec3 flare=vec3(1.,.54,.32)*(.26*exp(-d*5.)+1.35*exp(-d*30.)+2.4*exp(-d*100.));
      vec3 c=base+light+flare*uLight*uGlow*(.22+transmission);
      // 斜穿云带的远光。距离很远，只有转向时才有明显位移。
      float arm=dot(ray,normalize(vec3(-.39,1.,.046)));
      float lace=fbm(ray*16.+vec3(3.,21.,11.));
      float dustLane=abs(arm+.21*(lace-.5)+.04*sin(12.*ray.x));
      float fibers=fbm(ray*96.+lace*3.);
      float halo=exp(-dustLane*11.)*(.25+1.8*exp(-d*2.4)*uLight)*uCloud;
      c+=mix(vec3(.18,.22,.71),vec3(1.,.51,.32),smoothstep(-.4,.4,ray.x))*halo
        *(.17+1.4*smoothstep(.34,.63,fibers))*smoothstep(.24,.65,lace)*transmission;
      gl_FragColor=vec4(1.-exp(-grade(c)),1.);
    }`;

  // 潮面、浪尖粒子共用同一世界坐标函数。相邻潮层有不同相位和流向。
  const wave = common + `
    uniform float uPhase;
    vec3 swell(vec2 p, float level){
      float x=p.x, z=p.y, t=uPhase+level*.73;
      float longWave=sin(.13*x+.093*z+t*.43)+.64*sin(-.082*x+.18*z-t*.32);
      float fold=.31*z+.14*x+1.74*sin(x*.176+z*.08+t*.39)+1.33*sin(x*.092-z*.137-t*.28)+t*.61;
      float edge=sin(fold);
      float crest=pow(.5+.5*edge,5.);
      float ripple=.54*sin(.51*x+.34*z+longWave+t*.84)+.23*sin(.84*z-.37*x+fold+t);
      float y=2.14*longWave+1.48*edge+1.58*crest+ripple;
      return vec3(y*uHeight,crest,fold);
    }
    float veil(float d){return (1.-smoothstep(52.,81.,d))*exp(-.009*d*uFog);}
    vec3 tideColor(vec2 p,float y){
      float c=.51+.31*sin(.086*p.x+.13*p.y+.12*y)+.24*sin(.17*p.x-.04*p.y+.02*y);
      return mix(mix(vec3(.12,.62,.98),vec3(.55,.35,1.),smoothstep(.06,.51,c)),
                 vec3(1.,.48,.69),smoothstep(.44,.95,c));
    }`;
  const silkVertex = wave + `
    uniform float uLevel;
    varying vec3 vWorld;
    varying vec3 vWave;
    varying vec3 vNormalSea;
    void main(){
      // 近处分配更多顶点；在世界坐标采样高度和斜率，不让网格三角边波光闪烁。
      vec2 p=position.xy*(.19+.81*abs(position.xy)/130.)+cameraPosition.xz;
      vec3 w=swell(p,uLevel);
      vWorld=vec3(p.x,uLevel*68.-5.8+w.x,p.y);
      vWave=w;
      vNormalSea=vec3(w.x-swell(p+vec2(.045,0.),uLevel).x,.045,w.x-swell(p+vec2(0.,.045),uLevel).x);
      gl_Position=projectionMatrix*viewMatrix*vec4(vWorld,1.);
    }`;
  const silkFragment = wave + `
    varying vec3 vWorld;
    varying vec3 vWave;
    varying vec3 vNormalSea;
    void main(){
      vec3 dir=vWorld-cameraPosition;
      float rim=pow(max(0.,1.-abs(dot(normalize(vNormalSea),normalize(dir)))),2.8);
      float dist=length(dir);
      float a=veil(dist)*smoothstep(.6,4.,dist);
      vec3 color=tideColor(vWorld.xz,vWorld.y);
      float filament=vWave.z*14.+vWave.x*1.9+sin(vWorld.x*.75+uFlow*.4)*1.8-uFlow*1.5;
      float silk=pow(.5+.5*sin(filament),12.)*(1.-smoothstep(.35,2.,fwidth(filament)));
      float sheen=.022+.076*vWave.y+rim*(.17+.26*vWave.y)*uGlow+silk*(.075+.28*vWave.y);
      gl_FragColor=vec4(grade(color)*sheen*a,1.);
    }`;
  const particleVertex = wave + `
    attribute vec4 seeds;
    varying vec3 vColor;
    varying float vRay;
    uniform float uSize, uPixels;
    void main(){
      vec3 pos;
      float brightness, diameter;
      vRay=0.;
      #ifdef SURF
        // 三组粒子轮流铺在最近的同余层；切层时只替换已经隐去的那一组。
        float slot=floor(position.y*3.);
        float level=slot+3.*floor(((cameraPosition.y+5.8)/68.-slot)/3.+.5);
        vec2 offset=vec2(uFlow*.95*cos(level*2.),.42*uFlow)+seeds.w*vec2(.12,.19);
        vec2 p=mod(position.xz*256.+offset-cameraPosition.xz+128.,256.)-128.+cameraPosition.xz;
        vec3 w=swell(p,level);
        float h=level*68.-5.8+w.x;
        float spray=pow(seeds.y,5.)*(.7+3.1*w.y);
        h+=spray*(.5+.5*sin(2.*uTime+seeds.z*60.))+.15*(seeds.z-.5);
        pos=vec3(p.x,h,p.y);
        float dist=distance(pos,cameraPosition);
        float sparkle=pow(seeds.x,8.);
        brightness=(.08+.8*w.y+.16*sq(sin(w.z*3.)))*(.24+sparkle*2.2)*veil(dist);
        brightness*=.73+.27*sin(uTime*1.48+seeds.w*54.);
        vColor=mix(tideColor(p,h),vec3(1.,.94,.85),sparkle*.63);
        diameter=1.+(.034+.125*sparkle)*uPixels/max(1.,dist);
      #else
        // 每个样本只画最近的一个周期副本。边界外已全暗，镜头穿越时没有粒子墙。
        #ifdef FAR
          const float span=1040.;
        #else
          const float span=112.;
        #endif
        vec3 drift=vec3(sin(uFlow*.18+seeds.y*60.),cos(uFlow*.23+seeds.x*80.),0.)*.48;
        pos=mod(position*span+drift-cameraPosition+span*.5,span)-span*.5+cameraPosition;
        float dist=distance(pos,cameraPosition);
        float power=pow(seeds.x,14.);
        vColor=mix(vec3(.42,.68,1.),vec3(1.,.53,.73),seeds.y);
        vColor=mix(vColor,vec3(1.,.9,.77),seeds.z*seeds.z);
        brightness=(.29+1.55*power)*(.82+.18*sin(uTime*(.4+seeds.w)+seeds.z*43.));
        brightness*=1.-smoothstep(.32,.499,dist/span);
        #ifdef FAR
          diameter=(.8+2.7*power)*sqrt(uPixels/850.);
          vRay=step(.997,seeds.x);
          float band=abs(dot(pos-cameraPosition,normalize(vec3(-.39,1.,.046))))/max(dist,1.);
          brightness*=smoothstep(75.,140.,dist)*(.45+1.58*exp(-band*12.));
        #else
          diameter=.85+(.017+.13*power)*uPixels/max(1.,dist);
          vRay=step(.976,seeds.x);
          brightness*=.83*exp(-.016*dist*uFog);
        #endif
      #endif
      gl_Position=projectionMatrix*viewMatrix*vec4(pos,1.);
      gl_PointSize=clamp(diameter*uSize*(2.4+vRay*8.),1.,92.);
      vColor=grade(vColor)*brightness*smoothstep(.5,3.,dist);
      if(brightness<.009 || gl_Position.w<.1) gl_Position=vec4(2.,2.,2.,1.);
    }`;
  const particleFragment = common + `
    varying vec3 vColor;
    varying float vRay;
    void main(){
      vec2 p=abs(gl_PointCoord*2.-1.);
      float r=length(p);
      float f=exp(-r*r*11.)+.13*uGlow*(1.-smoothstep(.0,1.,r));
      if(vRay>.5){
        float star=(sqrt(p.x)+sqrt(p.y));
        f=exp(-r*r*330.)*2.+uGlow*(.27*exp(-r*5.)+1.25*exp(-star*star*2.6)*(1.-smoothstep(.4,1.,r)));
      }
      gl_FragColor=vec4(vColor*f,1.);
    }`;

  function create(T, scene, seed = 171) {
    const random = () => (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
    const group = new T.Group();
    group.name = 'YuandaiTide';
    const values = { ...defaults }, points = [], sheets = [], resources = new Set();
    const texture = noiseTable(T, random);
    resources.add(texture);
    const uniforms = { uNoise: {value: texture}, uInverseProjection: {value: new T.Matrix4()},
      uWorld: {value: new T.Matrix4()}, uTime: {value: 0}, uPhase: {value: 0}, uFlow: {value: 0}, uPixels: {value: 1} };
    for (const k of ['size','cloud','depth','height','fog','light','direction','glow','exposure','warmth']) {
      uniforms['u'+k[0].toUpperCase()+k.slice(1)] = {value: defaults[k]};
    }
    function attach(object, order) {
      object.frustumCulled = false;
      object.renderOrder = order;
      object.raycast = () => {}; // 环境不参与宿主记忆拾取
      resources.add(object.geometry); resources.add(object.material);
      group.add(object);
      return object;
    }
    const luminous = { transparent: true, depthWrite: false, blending: T.AdditiveBlending };
    attach(new T.Mesh(new T.PlaneGeometry(2,2), new T.ShaderMaterial({ uniforms,
      vertexShader: rayVertex, fragmentShader: clouds, depthTest: false, depthWrite: false })), -100);
    const plane = new T.PlaneGeometry(260,260,390,390);
    for (let i=-1; i<=1; i++) {
      const material = new T.ShaderMaterial({ ...luminous, side: T.DoubleSide,
        uniforms: {...uniforms, uLevel: {value: i}}, vertexShader: silkVertex, fragmentShader: silkFragment,
        extensions: { derivatives: true } });
      material.forceSinglePass = true;
      sheets.push(attach(new T.Mesh(plane,material),-80));
    }
    function scatter(count,defines) {
      const geometry = new T.BufferGeometry();
      for (const [name,width] of [['position',3],['seeds',4]]) {
        const a = new Float32Array(count*width);
        for (let i=0; i<a.length; i++) a[i]=random();
        geometry.setAttribute(name,new T.BufferAttribute(a,width));
      }
      const material = new T.ShaderMaterial({ ...luminous, uniforms, defines,
        vertexShader: particleVertex, fragmentShader: particleFragment });
      points.push(attach(new T.Points(geometry,material),-70));
    }
    scatter(125000,{FAR:1}); scatter(26000,{}); scatter(480000,{SURF:1});
    function configure(patch) {
      for (const [k,value] of Object.entries(patch)) {
        if (!Object.hasOwn(defaults,k) || !Number.isFinite(value)) continue;
        values[k]=Math.max(k==='direction'||k==='warmth' ? -1 : k==='depth'||k==='period' ? .1 : 0,Math.min(3,value));
        const u=uniforms['u'+k[0].toUpperCase()+k.slice(1)];
        if (u && k!=='flow') u.value=values[k];
      }
      for (const p of points) p.geometry.setDrawRange(0,Math.floor(p.geometry.attributes.position.count*Math.min(1,values.density/1.5)));
    }
    configure(defaults);
    scene.add(group);
    function update(camera, dt, pixelHeight) {
      camera.updateWorldMatrix(true,false);
      uniforms.uWorld.value.copy(camera.matrixWorld);
      uniforms.uInverseProjection.value.copy(camera.projectionMatrixInverse);
      uniforms.uPixels.value=pixelHeight*camera.projectionMatrix.elements[5]*.5;
      uniforms.uTime.value+=dt;
      uniforms.uPhase.value+=dt/values.period;
      uniforms.uFlow.value+=dt*values.flow;
      const y=camera.matrixWorld.elements[13];
      const layer=Math.floor((y+39.8)/68);
      sheets.forEach((s,i)=>{ s.material.uniforms.uLevel.value=layer+i-1; });
    }
    function dispose() {
      group.removeFromParent();
      for (const resource of resources) resource.dispose();
      resources.clear();
    }
    return { update, configure, dispose };
  }
  root.YuandaiTide = Object.freeze({create,defaults});
})(globalThis);
