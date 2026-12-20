/* 水体实验：世界坐标 Y 向上，静水线 y=0。镜头、时钟、渲染器都归宿主。 */
(function(root){
  'use strict';
  const shared=`
    uniform float clock, stars, animal;
    uniform vec3 body, heading;
    uniform sampler2D noiseMap;
    const vec3 sun=vec3(-.354,.847,-.397);
    float sq(float x){return x*x;}
    float n(vec2 p){
      vec2 f=fract(p);return texture2D(noiseMap,(floor(p)+f*f*(3.-2.*f)+.5)/256.).r;
    }
    float fb(vec2 p){
      mat2 m=mat2(1.67,1.23,-1.23,1.67);
      return .54*n(p)+.27*n(m*p)+.13*n(m*m*p)+.06*n(m*m*m*p);
    }
    float crest(vec2 p){
      float t=clock;
      return .24*sin(dot(p,vec2(.51,.24))-t*1.98)+.15*sin(dot(p,vec2(-.33,.82))-t*2.34)
        +.08*sin(dot(p,vec2(.58,1.52))-t*3.17)+.04*sin(dot(p,vec2(2.9,-.92))-t*3.9);
    }
    float swell(vec2 p){
      if(animal<.5||clock<12.8||clock>26.45)return 0.;
      vec2 q=(p-vec2(4.,0.))*vec2(.74,1.18);
      float r=length(q)+.46*sin(.84*q.x+.62*q.y)+.28*cos(1.28*q.y);
      float dt=clock-16.45;
      float front=length(p-vec2(1.,0.))-(clock-13.6)*3.6;
      return .53*exp(-sq(front*.45))*smoothstep(12.8,13.9,clock)*(1.-smoothstep(14.,18.,clock))
       +smoothstep(-.52,.2,dt)*(1.-smoothstep(1.,8.,dt))*.52*sin(r*1.12-dt*3.8)*exp(-sq((r-dt*3.25)*.32));
    }
    float sea(vec2 p){return crest(p)+swell(p);}
    // 一致的低频水流，水中星、折光纹与鲸身附近的排水都引用这里。
    vec3 current(vec3 p){
      float t=clock;
      vec3 q=p-body;
      vec3 side=q-heading*clamp(dot(q,heading),-6.,5.);
      float r=length(side);
      float orbital=exp(min(0.,p.y*.105));
      vec3 water=vec3(1.55*sin(t*.38+p.y*.17+p.z*.09),.58*sin(t*.52+p.x*.16+p.z*.1),.7*cos(t*.4+p.x*.11));
      water.y+=crest(p.xz)*orbital;
      water+=animal*(side/max(.8,r)+.31*heading)*1.85*exp(-r*r*.074);
      water.y+=swell(p.xz)*orbital;
      return water;
    }
    float pattern(vec2 p){
      float t=.12*clock;
      vec2 w=p*.62;
      w+=.49*vec2(sin(w.y*1.73+t*2.)+cos(w.x*.95-t*1.6),sin(w.x*1.52-t*1.7)+cos(w.y*1.26+t*1.3));
      float a=n(w+vec2(t,-t*.56));
      float b=n(w*1.47+vec2(-t,t));
      return pow(max(0.,1.-abs(a-b)),16.)+.38*pow(max(0.,1.-abs(.91-a*.64-b)),17.);
    }
    float caustic(vec3 p){
      vec2 uv=p.xz-sun.xz*p.y/sun.y-current(p).xz*.26;
      return pattern(uv)*(.36+.7*fb(uv*.22));
    }
    vec3 waterLight(vec3 d, float y){
      float up=clamp(d.y*.55+.45,0.,1.);
      float light=pow(max(0.,dot(d,sun)),6.);
      float depth=exp(min(0.,y*.034));
      vec3 c=mix(vec3(.009,.029,.096),vec3(.018,.39,.57),pow(up,1.25));
      return c*(.26+depth*.95)+depth*(vec3(.09,.27,.24)*light+vec3(.012,.065,.086));
    }
    vec3 immersed(vec3 color,vec3 p){
      vec3 v=p-cameraPosition;float dist=length(v);
      vec3 absorb=exp(-dist*vec3(.078,.039,.029));
      return mix(waterLight(normalize(v),cameraPosition.y),color,absorb);
    }
    float impact(){return animal*smoothstep(16.,16.68,clock)*(1.-smoothstep(16.8,24.3,clock));}
    float surge(){return animal*smoothstep(13.,14.32,clock)*(1.-smoothstep(14.4,17.,clock));}
  `;
  const screen=`uniform mat4 lens,world;varying vec3 ray;
    void main(){ray=mat3(world)*(lens*vec4(position.xy,1.,1.)).xyz;gl_Position=vec4(position.xy,1.,1.);}`;
  const medium=shared+`
    varying vec3 ray;
    vec3 sky(vec3 d){
      float a=clamp(d.y,0.,1.);
      float h=max(.015,a);
      float clouds=fb(d.xz/(h+.16)*2.8+vec2(clock*.032,0.));
      vec3 c=mix(vec3(1.,.745,.698),vec3(.128,.23,.503),pow(a,.43));
      c+=vec3(.56,.41,.38)*smoothstep(.47,.87,clouds)*smoothstep(0.,.38,a);
      c+=vec3(1.,.79,.57)*(.4*pow(max(dot(d,sun),0.),18.)+1.3*pow(max(dot(d,sun),0.),350.));
      return c;
    }
    float relief(vec2 p){
      float a=fb(p*.082+vec2(.18*clock,-.09*clock));
      return a*.33+.09*fb(p*.65+vec2(-.56*clock,.23*clock))+.021*fb(p*3.+.91*clock);
    }
    vec3 surfaceNormal(vec2 p,float r){
      float e=.04+r*.00058;
      vec2 a=vec2(e,0.);
      float center=sea(p)+relief(p);
      return normalize(vec3(center-sea(p+a)-relief(p+a),e,center-sea(p+a.yx)-relief(p+a.yx)));
    }
    float sand(vec2 p){return -39.+3.8*sin(.14*p.x+.045*p.y)+5.8*fb(.074*p)+1.2*fb(.32*p);}
    vec3 under(vec3 o,vec3 d){
      vec3 c=waterLight(d,o.y);
      float len=85.;
      if(d.y>.025){
        float r=clamp(-o.y/d.y,0.,170.);
        for(int i=0;i<4;i++)r=mix(r,clamp((sea(o.xz+d.xz*r)-o.y)/d.y,.01,180.),.58);
        vec3 p=o+d*r;
        vec3 norm=surfaceNormal(p.xz,r);
        float incidence=clamp(dot(d,norm),0.,1.);
        float window=smoothstep(.62,.73,incidence);
        vec3 refracted=refract(d,-norm,1.333);
        float sunBeam=pow(max(0.,dot(refracted,sun)),32.);
        float glint=pow(max(0.,dot(refracted,sun)),450.);
        vec3 back=mix(vec3(.017,.173,.281),vec3(.089,.47,.572),incidence);
        vec3 top=mix(back,vec3(.29,.74,.81)+vec3(.73,.42,.26)*sunBeam+glint,window);
        float blur=exp(-r*.038);
        c=mix(c,top,blur*(.75+.25*window));len=min(r,len);
      } else if(d.y<-.05){
        float r=(-35.-o.y)/d.y;
        for(int i=0;i<5;i++)r=mix(r,(sand(o.xz+d.xz*r)-o.y)/d.y,.63);
        vec3 p=o+d*r;len=min(r,len);
        float a=sand(p.xz);
        vec3 normal=normalize(vec3(a-sand(p.xz+vec2(.16,0.)),.16,a-sand(p.xz+vec2(0.,.16))));
        float shade=clamp(dot(normal,sun),0.,1.);
        float ripple=.5+.5*sin(p.x*6.7+4.2*fb(p.xz*.6)+.87*p.z);
        vec3 bed=vec3(.065,.265,.364)*(.34+.7*shade)*(.72+.28*fb(p.xz*1.9)+.14*ripple);
        bed+=vec3(.056,.163,.165)*caustic(p)*shade;
        bed*=1.-.67*animal*exp(-sq((p.x-body.x)/7.)-sq((p.z-body.z)/2.9))*exp(-.065*abs(p.y-body.y));
        c=immersed(bed,p);
      }
      // 沿视线对水中的散射光积分，光柱沿着世界光向，不跟镜头转。
      float jitter=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
      float light=0.;
      for(int i=0;i<32;i++){
        float f=(float(i)+jitter)/32.;float s=len*f;
        vec3 p=o+d*s;
        vec2 u=p.xz-p.y*sun.xz/sun.y;
        float a=n(u*.124+vec2(.068,-.037)*clock);
        float b=n(u*.71+vec2(.13*clock,-.16*clock)+a*.37);
        float hole=smoothstep(.43,.93,a)*(.15+pow(b,2.)*1.5);
        vec3 q=p-body;q-=heading*clamp(dot(q,heading),-5.,4.);
        float shadow=animal*exp(-.18*dot(q-sun*min(dot(q,sun),0.),q-sun*min(dot(q,sun),0.)));
        light+=hole*(1.-shadow)*exp(-.07*s+.055*min(p.y,0.));
      }
      c+=vec3(.31,.78,.72)*light*len/32.*(.083+.16*max(d.y,0.));
      // 刚入水的泡沫散射成一团白水，随后细泡才逐渐分离。
      vec3 bubble=vec3(4.,-1.8,0.)-o;
      float dist=clamp(dot(bubble,d),0.,len);
      vec3 q=(d*dist-bubble)/vec3(6.7,2.6,4.2);
      float churn=fb(q.xy*3.2+q.z+clock*.74);
      c=mix(c,vec3(.62,.93,.98),impact()*exp(-dot(q,q)*1.34)*(.35+.68*churn));
      return c;
    }
    vec3 above(vec3 o,vec3 d){
      float slope=min(d.y,-.001);
      float r=clamp(-o.y/slope,.01,400.);
      for(int i=0;i<6;i++)r=mix(r,clamp((sea(o.xz+d.xz*r)-o.y)/slope,.01,400.),.54);
      vec2 p=o.xz+d.xz*r;
      vec3 normal=surfaceNormal(p,r), mirror=reflect(d,normal);
      float fresnel=.07+.93*pow(1.-clamp(dot(normal,-d),0.,1.),4.);
      vec3 c=mix(vec3(.016,.19,.267)+vec3(.05,.16,.157)*max(0.,dot(normal,sun)),sky(mirror),fresnel);
      c+=vec3(1.,.83,.66)*2.1*pow(max(dot(mirror,sun),0.),156.);
      float r1=length(p-vec2(4.,0.));
      float foam=impact()*exp(-sq(r1/(3.5+1.23*max(clock-16.,0.))))+surge()*exp(-.06*dot(p,p));
      foam*=.72+fb(p*1.7+clock*.78);
      c=mix(c,vec3(.86,.97,1.),clamp(foam+.27*smoothstep(.38,.8,sea(p)),0.,.9));
      return mix(c,sky(d),max(smoothstep(55.,300.,r),smoothstep(-.002,0.,d.y)));
    }
    void main(){
      vec3 o=cameraPosition,d=normalize(ray);
      vec3 c=o.y<sea(o.xz)?under(o,d):above(o,d);
      gl_FragColor=vec4(c,1.);
    }`;
  const specks=shared+`
    varying vec4 ink;
    attribute vec4 seed;
    void main(){
      vec3 p;
      float opacity,diameter;
      #ifdef FOAM
        bool landing=seed.x>.29;
        float t=clock-(landing?16.24:13.58)-seed.y*(landing?.54:1.08);
        float a=position.x*6.283;
        vec2 radial=vec2(cos(a),sin(a));
        float fan=.58+.26*sin(5.*a)+.16*cos(9.*a);
        float speed=landing?4.+(3.4+5.1*fan)*seed.z:3.+5.4*seed.z;
        float edge=landing?4.:.8;
        vec2 spread=radial*(1.1+position.y*1.9+(.65+2.4*position.z)*t);
        spread.x*=landing?1.42:.72;
        p=vec3(edge+spread.x,-.58+t*(speed-5.7*t),spread.y);
        bool diving=seed.w<.44;
        if(diving){
          p.y=-.2-abs(sin(t*1.33))*(.8+4.*seed.z)*exp(-t*.42);
          p.xz=mix(vec2(edge,0.),p.xz,.5);
        }
        opacity=animal*smoothstep(0.,.14,t)*(1.-smoothstep(diving?1.35:.83,diving?4.2:2.42,t));
        if(!diving && p.y<-.25)opacity=0.;
        float spray=landing?1.-smoothstep(.4,3.8,p.y):.15;
        float baseSize=diving?.048:landing?.066+.32*spray:.085;
        diameter=(.019+baseSize*pow(position.z,2.))*720./max(distance(p,cameraPosition),4.);
        ink=vec4(mix(vec3(.54,.85,.93),vec3(1.,.97,.95),.38+.62*position.z),opacity*(diving?.39:.52));
      #else
        p=mod(position*62.+vec3(clock*.34,0.,0.)-cameraPosition+31.,62.)-31.+cameraPosition;
        p+=current(p);float r=distance(p,cameraPosition);
        diameter=clamp((.12+.26*seed.w)*620./max(4.,r),2.,32.);
        opacity=stars*(1.-smoothstep(11.,26.,r))*smoothstep(1.,4.,r)*smoothstep(-38.,-29.,p.y);
        ink=vec4(mix(vec3(.42,.84,1.),vec3(1.,.65,.72),seed.x),opacity*(.44+.56*seed.y));
      #endif
      gl_PointSize=max(1.,diameter);
      gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);
      bool below=cameraPosition.y<sea(cameraPosition.xz);
      if(opacity<.001||below!=(p.y<sea(p.xz))||gl_Position.w<.1)gl_Position=vec4(2.,2.,2.,1.);
    }`;
  const spot=`varying vec4 ink;void main(){
    vec2 p=abs(2.*gl_PointCoord-1.);float r=length(p);
    #ifdef FOAM
      float a=1.-smoothstep(.23,1.,r);
    #else
      float a=1.52*exp(-75.*r*r)+.65*exp(-2.5*pow(sqrt(p.x)+sqrt(p.y),2.))+.26*exp(-6.*r*r);
    #endif
    gl_FragColor=vec4(ink.rgb,ink.a*a);
  }`;
  function create(T,scene,seed=171){
    const random=()=> (seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296;
    const group=new T.Group(), data=new Uint8Array(256*256*4);
    for(let i=0;i<data.length;i+=4)data[i]=random()*256;
    const noiseMap=new T.DataTexture(data,256,256);
    noiseMap.wrapS=noiseMap.wrapT=T.RepeatWrapping;
    noiseMap.minFilter=noiseMap.magFilter=T.LinearFilter;noiseMap.needsUpdate=true;
    const uniforms={clock:{value:0},lens:{value:new T.Matrix4()},world:{value:new T.Matrix4()},
      noiseMap:{value:noiseMap},stars:{value:0},animal:{value:0},body:{value:new T.Vector3()},heading:{value:new T.Vector3(1,0,0)}};
    function add(obj,order){obj.frustumCulled=false;obj.renderOrder=order;obj.raycast=()=>{};group.add(obj);}
    const triangle=new T.BufferGeometry();
    triangle.setAttribute('position',new T.Float32BufferAttribute([-1,-1,0,3,-1,0,-1,3,0],3));
    add(new T.Mesh(triangle,new T.ShaderMaterial({uniforms,vertexShader:screen,fragmentShader:medium,depthTest:false,depthWrite:false})),-100);
    function particles(count,foam){
      const g=new T.BufferGeometry();
      for(const [name,k] of [['position',3],['seed',4]]){
        const values=new Float32Array(count*k);
        for(let i=0;i<values.length;i++)values[i]=random();
        g.setAttribute(name,new T.BufferAttribute(values,k));
      }
      const material=new T.ShaderMaterial({uniforms,defines:foam?{FOAM:1}:{},vertexShader:specks,fragmentShader:spot,
        depthWrite:false,transparent:true,blending:foam?T.NormalBlending:T.AdditiveBlending});
      const obj=new T.Points(g,material);add(obj,-70);return obj;
    }
    const foam=particles(34000,true),dust=particles(2300,false);
    scene.add(group);
    function update(camera,time,pose,showStars=false){
      camera.updateWorldMatrix(true,false);
      uniforms.world.value.copy(camera.matrixWorld);uniforms.lens.value.copy(camera.projectionMatrixInverse);
      uniforms.clock.value=time;uniforms.stars.value=Number(showStars);uniforms.animal.value=Number(!!pose);
      if(pose){uniforms.body.value.copy(pose.position);uniforms.heading.value.copy(pose.forward);}
      foam.visible=!!pose&&time>=13.5&&time<21.2;dust.visible=showStars;
    }
    function dispose(){
      if(!group.children.length)return;
      group.removeFromParent();for(const obj of group.children){obj.geometry.dispose();obj.material.dispose();}
      group.clear();noiseMap.dispose();
    }
    return {uniforms,update,dispose};
  }
  root.YuandaiOcean=Object.freeze({create,shared});
})(globalThis);
