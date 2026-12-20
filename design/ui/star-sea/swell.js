/* 星海 03。宿主提供场景、镜头和时钟；只绘制介质和沿流线运动的星群。 */
(function(root){
  'use strict';
  const defaults=Object.freeze({density:1,size:1,cloud:1,depth:1,height:1,period:1,
    flow:1,fog:1,light:1,direction:0,glow:1,exposure:1,warmth:0,highlight:1});

  // 世界空间流心。第一股攀升后向纵深倾泻，第二股从脚下接走落流。
  // 每条都在视野外逐渐消隐，不靠把首尾硬接起来闭环。
  const courses=[
    [[-78,0,-40],[-48,-7,-24],[-29,-9,-13],[-19,-7,-10],[-13,-2,-10],[-9,3,-11],[-4,6,-12],[2,6.6,-13],[7,4.3,-14],[8.1,1,-15],[6.7,-1.1,-18],[3.8,-2,-22],[2,-5,-30],[19,-11,-48]],
    [[-65,-18,34],[-37,-13,18],[-21,-9,1],[-10,-7,-4],[1,-6,-6],[10,-4,-15],[21,1,-21],[33,8,-28],[53,12,-43],[88,4,-63]],
    [[-88,19,-57],[-39,12,-49],[-20,6,-44],[1,-2,-40],[24,-3,-49],[46,5,-56],[61,23,-39],[90,36,-10]],
    [[-76,24,55],[-52,11,26],[-30,3,15],[-18,5,11],[-6,14,7],[10,17,-2],[28,10,-10],[47,2,4],[60,26,-23]],
    [[-65,-31,4],[-36,-18,16],[-17,-10,30],[8,-7,37],[24,2,38],[34,6,27],[33,1,9],[24,-4,-9],[18,-2,-21],[34,1,-45],[90,-21,4]],
    [[-60,-38,-39],[-28,-32,-19],[-12,-16,5],[2,-8,16],[18,-10,19],[33,-18,5],[46,-27,15],[80,-19,41]],
    [[-60,-27,46],[-32,-12,42],[-20,-7,33],[-5,-10,31],[6,-14,30],[17,-11,30],[28,-1,23],[56,16,8]],
    [[-59,18,32],[-34,7,26],[-27,0,8],[-23,-11,-4],[-12,-17,-12],[5,-14,-16],[17,-9,-14],[42,4,-6],[82,7,27]]
  ];
  const samples=512;
  // 用等弧长采样消除控制点疏密带来的速度跳变。第四分量记录世界单位总长。
  function paths(T){
    const data=new Float32Array(samples*courses.length*4);
    courses.forEach((course,row)=>{
      const path=new T.CatmullRomCurve3(course.map(p=>new T.Vector3(...p)));
      path.arcLengthDivisions=1600;
      const length=path.getLength();
      path.getSpacedPoints(samples-1).forEach((p,i)=>data.set([p.x,p.y,p.z,length],4*(i+samples*row)));
    });
    const tex=new T.DataTexture(data,samples,courses.length,T.RGBAFormat,T.FloatType);
    tex.needsUpdate=true;return tex;
  }
  const shared=`
    uniform float travel,phase,exposure,warmth,glow,height,depth,fog;
    vec3 grade(vec3 c){return exposure*c*(vec3(1.)+warmth*vec3(.33,.036,-.27));}
    float square(float x){return x*x;}
  `;
  const rays=`
    uniform mat4 lens,world;
    varying vec3 ray;
    void main(){
      ray=mat3(world)*(lens*vec4(position.xy,1.,1.)).xyz;
      gl_Position=vec4(position.xy,1.,1.);
    }`;
  const deep=shared+`
    varying vec3 ray;
    uniform sampler2D noiseGrid;
    uniform float cloud,light,direction;
    float noise3(vec3 p){
      vec3 i=floor(p), f=fract(p); f=f*f*(3.-2.*f);
      vec2 a=texture2D(noiseGrid,(i.xy+vec2(37.,17.)*i.z+f.xy+.5)/256.).rg;
      return mix(a.x,a.y,f.z);
    }
    void main(){
      vec3 d=normalize(ray);
      vec3 sun=normalize(vec3(.45+direction,.54,-1.));
      float halo=exp(-length(d-sun)*3.6)*light;
      float j=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
      vec3 c=vec3(.014,.017,.061)+vec3(.024,.045,.072)*(.5+.5*d.y);
      float tr=1.;
      for(int i=0;i<46;i++){
        float t=(float(i)+j)/46.;
        float r=1.+t*(28.+t*128.);
        vec3 p=cameraPosition+d*r;
        vec3 q=p*.038-vec3(.018*travel,0.,0.);
        vec2 uv=(p.xz-p.y*sun.xz/sun.y);
        float g=noise3(vec3(uv*.076,phase*.024));
        float lace=noise3(vec3(.32*uv+.5*g,phase*.048));
        float gate=exp(-dot(uv,uv)*.00088)*smoothstep(-9.,24.,p.y);
        float shaft=gate*pow(g,3.)*(.23+lace*lace)*light;
        float h=q.y-.36*q.x+.42*sin(1.3*q.x+q.z)+.52*sin(1.92*q.z);
        float band=exp(-abs(h-.78)*2.1/depth);
        float a=noise3(q*2.3);
        float b=noise3(q*5.4+a*2.);
        float m=smoothstep(.32,.74,.56*a+.28*b+.16*noise3(q*14.1+2.*b));
        float mist=band*m*m*smoothstep(12.,90.,r)*cloud;
        vec3 color=mix(vec3(.08,.21,.55),vec3(.64,.17,.38),smoothstep(.28,.79,a));
        c+=tr*(color*mist*.084+vec3(.44,.72,.91)*shaft*.075);
        tr*=exp(-.024*fog-.08*mist);
      }
      c+=vec3(.65,.48,.68)*halo*.24;
      gl_FragColor=vec4(1.-exp(-grade(c)),1.);
    }`;
  const grains=shared+`
    uniform sampler2D route;
    uniform float pixels,size,light,highlight;
    attribute vec4 grain;
    #ifdef TRACER
      attribute vec3 origin;
    #endif
    varying vec3 ink;
    varying float glint;
    vec4 routeAt(float u,float row){
      float x=clamp(u,0.,1.)*511.;
      vec2 uv=vec2((floor(x)+.5)/512.,row);
      return mix(texture2D(route,uv),texture2D(route,uv+vec2(1./512.,0.)),fract(x));
    }
    void main(){
      vec3 p,col;float diameter,power;
      glint=0.;
      #ifdef ANCHORS
        // 少数远星作为静止参照。没有独立飘落的近景白斑。
        p=mod(position*640.-cameraPosition+320.,640.)-320.+cameraPosition;
        float dist=length(p-cameraPosition);
        float hot=pow(grain.x,17.);
        glint=step(.997,grain.x);
        col=mix(vec3(.37,.62,1.),vec3(1.,.58,.71),grain.y);
        diameter=(1.9+3.2*hot+glint*26.)*sqrt(pixels/840.);
        power=(.2+.64*hot+glint*.6)*smoothstep(72.,175.,dist)*(1.-smoothstep(205.,310.,dist));
      #else
        #ifdef TRACER
          vec3 start=origin;
        #else
          vec3 start=position;
        #endif
        float row=start.z;
        bool crest=row<.125;
        bool undertow=row>.125 && row<.25;
        float len=routeAt(0.,row).w;
        float lane=start.y;
        float lateral=sin(lane*143.7), side=cos(lane*237.4);
        float speed=(crest?4.6:undertow?4.2:2.65)*(.96+.075*side+.035*grain.w);
        float u=fract(start.x+travel*speed/len);
        #ifdef TRACER
          // 同一流线上向后取样；近身时缩短尾迹，避免近景像擦过眼睛的飞雪。
          float away=distance(routeAt(u,row).xyz,cameraPosition);
          float duration=(.17+.92*grain.z)*smoothstep(3.,22.,away);
          u=max(0.,u-position.x*speed*duration/len);
        #endif
        float s=u*len;
        p=routeAt(u,row).xyz;
        vec3 tangent=normalize(routeAt(u+.003,row).xyz-routeAt(u-.003,row).xyz);
        vec3 up=normalize(cross(vec3(0.,0.,1.),tangent));
        vec3 front=cross(tangent,up);
        float tide=.5+.5*cos(.15*s-.87*phase-1.6);
        float lip=crest?exp(-square((s-94.-3.*sin(.47*phase))/14.)):0.;
        float openWater=crest?1.:undertow?1.05:2.24;
        float swell=sin(.144*s-.48*phase+row*13.);
        float shear=sin(.084*s-.23*phase+lane*7.);
        float fold=sin(.191*s+.87*shear-.52*phase+lane*3.);
        // 波形向前推进，星群从后方赶来。流束有圆截面，在浪尖交错并向深处展开。
        float body=crest?1.:1.35;
        float width=body*(1.35+.92*tide+.77*lip);
        float a=6.283185*grain.y;
        float spread=pow(grain.x,3.4)*(2.3+1.05*lip)+.037;
        float h=(.88*lateral+.49*fold+.22*side*shear)*width+cos(a)*spread;
        float z=(side*2.65+1.35*shear+sin(a)*spread)*depth;
        if(crest){
          p.y+=height*(1.42*swell+.6*fold+1.75*lip*sin(.45*phase));
          p.x+=height*lip*2.45*sin(.36*phase);
          p.z+=2.*swell;
        }else p.y+=height*(1.6*swell+.61*fold);
        p+=up*h+front*z;
        float dist=length(p-cameraPosition);
        // 稀疏的暖色浪头沿弧长前进；每个截面略有延迟，避免整道潮原地闪烁。
        float frontDist=mod(s-68.-4.6*travel+2.1*lateral+32.,64.)-32.;
        float rush=crest?highlight*exp(-square(frontDist/(frontDist<0.?7.5:3.2))):0.;
        float train=.5+.5*cos(.36*(s-speed*travel)+lateral*1.6);
        float eddy=.5+.5*sin(.79*(s-speed*travel)+lane*13.);
        float bead=pow(grain.z,15.);
        float amber=smoothstep(.51,.98,.5+.5*sin(lane*13.+.04*s));
        vec3 deepBlue=mix(vec3(.046,.25,.68),vec3(.052,.74,.91),.5+.5*shear);
        vec3 rose=mix(vec3(.49,.25,.93),vec3(1.,.31,.54),.43+.57*amber);
        col=mix(deepBlue,rose,smoothstep(-.68,.78,lateral+.6*swell));
        col=mix(col,vec3(1.,.69,.39),lip*amber*.9);
        col=mix(col,vec3(.91,.98,1.),bead*.43+lip*.1);
        col=mix(col,vec3(1.,.59,.24),rush*(.6+.32*amber));
        float wavelet=.25+1.32*train*train+.32*eddy;
        float envelope=smoothstep(0.,.17,u)*(1.-smoothstep(.78,1.,u));
        float attenuation=exp(-.012*fog*dist)*smoothstep(1.5,10.,dist);
        power=(.13+.38*bead)*wavelet*openWater*attenuation*envelope*(.8+.9*tide+.36*lip*light);
        diameter=clamp((1.46+(.024+.048*bead)*pixels/max(4.,dist))*size,1.,6.);
        #ifdef AURA
          power*=.076*glow*(1.1-.72*grain.x);
          diameter=clamp(2.15*pixels/max(9.,dist),9.,108.);
        #endif
        #ifdef TRACER
          power=(.052+.16*bead)*(.45+.69*train)*attenuation*envelope*(.7+.7*tide)*openWater;
          power*=square(1.-position.x)+.5*exp(-position.x*29.);
        #endif
        power*=crest?(.94+1.46*rush)*(1.-.48*smoothstep(98.,109.,s)):1.55;
        power*=clamp(pow(pixels/640.,.42),.79,1.47);
      #endif
      gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);
      gl_PointSize=diameter;
      ink=grade(col)*power;
      #ifndef TRACER
        if(gl_Position.w<.1||power<.0004)gl_Position=vec4(2.,2.,2.,1.);
      #endif
    }`;
  const light=`
    varying vec3 ink;
    varying float glint;
    void main(){
      vec2 uv=abs(gl_PointCoord*2.-1.);
      float r=dot(uv,uv);
      float f=exp(-3.3*r);
      if(glint>.5){float a=sqrt(uv.x)+sqrt(uv.y);f=1.7*exp(-270.*r)+.94*exp(-3.6*a*a);}
      gl_FragColor=vec4(ink*f*(1.-smoothstep(.56,1.,r)),1.);
    }`;
  function create(T,scene,seed=171){
    const random=()=> (seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296;
    const group=new T.Group(), streams=[];
    group.name='YuandaiSwell';
    const data=new Uint8Array(256*256*4);
    for(let i=0;i<data.length;i+=4)data[i]=random()*256;
    for(let y=0;y<256;y++)for(let x=0;x<256;x++)
      data[4*(y*256+x)+1]=data[4*(((y+17)&255)*256+((x+37)&255))];
    const noiseGrid=new T.DataTexture(data,256,256);
    noiseGrid.minFilter=noiseGrid.magFilter=T.LinearFilter;
    noiseGrid.wrapS=noiseGrid.wrapT=T.RepeatWrapping;
    noiseGrid.needsUpdate=true;
    const route=paths(T);
    const uniforms={route:{value:route},noiseGrid:{value:noiseGrid},lens:{value:new T.Matrix4()},
      world:{value:new T.Matrix4()},phase:{value:0},travel:{value:0},pixels:{value:1}};
    for(const [key,value] of Object.entries(defaults))uniforms[key]={value};
    function add(obj,order){
      obj.frustumCulled=false;obj.renderOrder=order;obj.raycast=()=>{};
      group.add(obj);
    }
    const screen=new T.BufferGeometry();
    screen.setAttribute('position',new T.Float32BufferAttribute([-1,-1,0,3,-1,0,-1,3,0],3));
    add(new T.Mesh(screen,new T.ShaderMaterial({uniforms,vertexShader:rays,fragmentShader:deep,
      depthWrite:false,depthTest:false})),-100);
    function sprinkle(n,defines){
      const geo=new T.BufferGeometry(),positions=new Float32Array(n*3),seeds=new Float32Array(n*4);
      for(let i=0;i<n;i++){
        const r=random();
        const row=r<.49?0:r<.73?1:2+Math.floor(random()*(courses.length-2));
        positions[i*3]=random();
        positions[i*3+1]=defines.ANCHORS?random():Math.floor(random()*112)/112;
        positions[i*3+2]=defines.ANCHORS?random():(row+.5)/courses.length;
        for(let j=0;j<4;j++)seeds[4*i+j]=random();
      }
      geo.setAttribute('position',new T.BufferAttribute(positions,3));
      geo.setAttribute('grain',new T.BufferAttribute(seeds,4));
      const mat=new T.ShaderMaterial({uniforms,defines,vertexShader:grains,fragmentShader:light,
        transparent:true,depthWrite:false,blending:T.AdditiveBlending});
      add(new T.Points(geo,mat),-70);
      streams.push(geo);
    }
    sprinkle(36000,{ANCHORS:1});sprinkle(570000,{});sprinkle(65000,{AURA:1});
    // 独立线段，避免不同轨迹的首尾相连。每段是真实的三维曲线，不是朝向相机的面片。
    const count=14500, segments=14;
    const traces=new T.InstancedBufferGeometry();
    const origin=new Float32Array(count*3), grain=new Float32Array(count*4), times=[];
    for(let i=0;i<segments;i++)times.push(i/segments,0,0,(i+1)/segments,0,0);
    for(let i=0;i<count;i++){
      const r=random(), row=r<.41?0:r<.63?1:2+Math.floor(random()*(courses.length-2));
      origin.set([random(),Math.floor(random()*112)/112,(row+.5)/courses.length],i*3);
      grain.set([random()*.73,random(),random(),random()],i*4);
    }
    traces.setAttribute('position',new T.Float32BufferAttribute(times,3));
    traces.setAttribute('origin',new T.InstancedBufferAttribute(origin,3));
    traces.setAttribute('grain',new T.InstancedBufferAttribute(grain,4));
    const strokes=new T.ShaderMaterial({uniforms,defines:{TRACER:1},vertexShader:grains,
      fragmentShader:'varying vec3 ink; void main(){gl_FragColor=vec4(ink,1.);}',
      transparent:true,depthWrite:false,blending:T.AdditiveBlending});
    add(new T.LineSegments(traces,strokes),-69);
    function configure(patch){
      for(const [key,x] of Object.entries(patch)){
        if(!Object.hasOwn(defaults,key)||!Number.isFinite(x))continue;
        const min=['direction','warmth'].includes(key)?-1:['depth','period'].includes(key)?.1:0;
        uniforms[key].value=Math.max(min,Math.min(3,x));
      }
      const fraction=Math.min(1,uniforms.density.value/1.5);
      traces.instanceCount=Math.floor(count*fraction);
      for(const g of streams)g.setDrawRange(0,Math.floor(g.attributes.position.count*fraction));
    }
    function update(camera,dt,pixelHeight){
      camera.updateWorldMatrix(true,false);
      uniforms.lens.value.copy(camera.projectionMatrixInverse);
      uniforms.world.value.copy(camera.matrixWorld);
      uniforms.pixels.value=pixelHeight*.5*camera.projectionMatrix.elements[5];
      uniforms.travel.value+=dt*uniforms.flow.value;
      uniforms.phase.value+=dt/uniforms.period.value;
    }
    function dispose(){
      if(!group.children.length)return;
      group.removeFromParent();
      for(const obj of group.children){obj.geometry.dispose();obj.material.dispose();}
      group.clear();route.dispose();noiseGrid.dispose();
    }
    configure(defaults);scene.add(group);
    return {configure,update,dispose};
  }
  root.YuandaiTide=Object.freeze({create,defaults,version:3});
})(globalThis);
