/* 黛屿 · 只持有自身的环境和鱼群；由宿主提供天穹、场景、镜头和时钟。 */
(function(root){
  'use strict';
  const water=`
    uniform float t,clock,animal,stars;
    uniform vec3 body,heading;
    uniform sampler2D noiseMap,vault;
    const vec3 beacon=vec3(.086,.119,-.989);
    float sq(float x){return x*x;}
    float n(vec2 p){vec2 f=fract(p);return texture2D(noiseMap,(floor(p)+f*f*(3.-2.*f)+.5)/256.).r;}
    float fb(vec2 p){mat2 r=mat2(1.72,-1.19,1.19,1.72);return .54*n(p)+.27*n(r*p)+.13*n(r*r*p)+.06*n(r*r*r*p);}
    float bell(float a,float w){return exp(-sq(a/w));}
    float splash(){return animal*smoothstep(16.,16.6,clock)*(1.-smoothstep(17.1,22.,clock));}
    float wave(vec2 p){
      float a=.26*sin(dot(p,vec2(.31,.74))-1.65*t)+.16*sin(dot(p,vec2(-.28,.41))-1.31*t);
      a+=.077*sin(dot(p,vec2(.49,1.74))-2.89*t)+.034*sin(dot(p,vec2(-1.68,2.7))-4.2*t);
      float radius=length((p-vec2(3.,0.))*vec2(.73,1.));
      float q=radius-3.85*(clock-16.25);
      return a+.41*splash()*bell(q,3.55)*sin(q*1.53)+.4*animal*bell(clock-14.3,1.1)*bell(length(p),3.9);
    }
    vec3 drift(vec3 p){
      float lift=exp(min(p.y,0.)*.115);
      vec3 q=p-body;q-=heading*clamp(dot(q,heading),-6.,4.);
      float len=length(q);
      return vec3(1.6*sin(.21*t+.17*p.y+.064*p.z),.58*sin(.17*p.x+.11*p.z-t*.45)+wave(p.xz)*lift,.82*cos(.092*p.x-.31*t))
        +animal*q/max(len,.52)*exp(-.08*len*len)*2.;
    }
    float caustic(vec3 p){
      vec2 q=(p.xz+p.y*vec2(.42,.39)-drift(p).xz*.28)*.73;
      q+=.55*vec2(sin(q.y+.3*t),cos(.86*q.x-.41*t));
      return pow(max(0.,1.-abs(n(q+vec2(.12*t,.03*t))-n(q*1.43-.16*t))),14.);
    }
    vec3 oceanColor(vec3 d,float y){
      float k=clamp(.5+.5*d.y,0.,1.);
      return mix(vec3(.012,.021,.112),vec3(.045,.425,.53),pow(k,1.93))*(.44+.66*exp(min(0.,.046*y)))
        +vec3(.12,.084,.19)*pow(k,5.);
    }
    vec3 haze(vec3 c,vec3 p){
      vec3 v=p-cameraPosition;
      return mix(oceanColor(normalize(v),cameraPosition.y),c,exp(-vec3(.077,.044,.036)*length(v)));
    }
    vec3 sky(vec3 d){
      float a=atan(d.x,-d.z);
      vec2 uv=vec2(.5+a/6.283185,asin(clamp(d.y,0.,1.))*.63662);
      vec3 c=texture2D(vault,uv).rgb;
      float high=smoothstep(.14,.66,d.y);
      float mist=fb(vec2(sin(a)*4.1+.018*t,uv.y*18.+cos(a)*1.57));
      return c*(1.-high*.19)+vec3(.13,.061,.12)*(mist-.32)*high;
    }
    float sparkle(vec2 d){
      vec2 a=abs(d);float star=sqrt(a.x)+sqrt(a.y*.79);
      return 1.34*exp(-dot(d,d)*120.)+1.22*exp(-star*star*2.42)+.22*exp(-length(d)*1.75);
    }
    // 三重远岫。水平视线从侧岭逐渐放低，在归星下留一个开口。
    float ridge(vec3 d,float i){
      vec2 v=normalize(d.xz+vec2(.00001));
      float valley=smoothstep(.03,.91,length(v-vec2(.086,-.996)));
      vec2 q=v*(3.4+i*1.18)+13.4*i;
      float h=fb(q)*.68+fb(q*3.45)*.24+.08*fb(q*12.);
      return .012+(valley*.37+.115)*pow(h,1.6)*(.69+.19*i)+.009*i;
    }
    vec3 mountains(vec3 c,vec3 d,float height){
      float u=d.y/max(.01,length(d.xz));
      float light=exp(-length(normalize(d.xz)-vec2(.086,-.996))*2.65);
      for(int i=2;i>=0;i--){
        float layer=float(i),top=ridge(d,layer)-height/(123.+layer*90.);
        vec2 q=vec2(atan(d.x,-d.z),u);
        float grain=fb(q*vec2(62.,18.)+7.6*layer+u*13.);
        float wind=fb(q*vec2(7.,47.)+vec2(t*.021,2.4*layer));
        float haze=exp(-max(0.,u)*12.)*(.34+.88*wind);
        vec3 ink=mix(vec3(.054,.047,.15),vec3(.48,.245,.425),layer*.36);
        ink+=vec3(.48,.25,.133)*light;
        ink+=vec3(.43,.279,.32)*haze*(.55+light);
        ink+=vec3(.37,.21,.26)*(grain-.5)*smoothstep(0.,.055,u);
        float lip=exp(-max(0.,top-u)*(52.+31.*grain));
        ink+=vec3(.39,.186,.143)*lip*grain;
        float mask=(1.-smoothstep(top-.0018,top+.0007,u))*(1.-.11*layer-.19*haze);
        c=mix(c,ink,mask);
      }
      return c;
    }
  `;
  const landscape=water+`
    varying vec3 ray;
    float capillary(vec2 p){
      vec2 uv=p*vec2(.6,1.43);
      return .078*fb(uv+vec2(.23*t,-.82*t))+.023*fb(uv*2.7+vec2(-.46*t,-1.23*t));
    }
    vec3 normalAt(vec2 p,float r){
      float e=.025+.0018*r;vec2 a=vec2(e,0.);
      float h=wave(p)+capillary(p);
      vec2 g=vec2(h-wave(p+a)-capillary(p+a),h-wave(p+a.yx)-capillary(p+a.yx))/e;
      g*=.86/(1.+.021*r);
      return normalize(vec3(g.x,1.,g.y));
    }
    vec3 surface(vec3 o,vec3 d){
      float dy=min(-.002,d.y);
      float r=clamp(-o.y/dy,0.,500.);
      for(int i=0;i<5;i++)r=mix(r,clamp((wave(o.xz+r*d.xz)-o.y)/dy,.02,500.),.43);
      vec2 p=o.xz+r*d.xz;
      vec3 normal=normalAt(p,r),mir=reflect(d,normal);
      mir.y=abs(mir.y);
      vec3 c=sky(mir);
      float shore=ridge(mir,1.);
      float gleam=exp(-length(mir.xz-vec2(.086,-.996))*3.15);
      c=mix(c,vec3(.098,.068,.213)+gleam*vec3(.85,.39,.23),1.-smoothstep(shore*.45,shore*1.6,mir.y));
      vec3 islandDir=normalize(vec3(24.,-14.,-39.)-o);
      float dark=bell(mir.x-islandDir.x,.135)*bell(mir.y+islandDir.y,.11)*step(mir.z,0.);
      c=mix(c,vec3(.107,.086,.234),.87*dark);
      // 光瀑的倒影沿波法线破碎，不能始终落在画布固定位置。
      vec3 fallDir=normalize(vec3(21.,-7.,-33.)-o);
      c+=vec3(.09,.31,.47)*bell(mir.x-fallDir.x,.027)*bell(mir.y+fallDir.y,.117)*step(mir.z,0.);
      float face=clamp(dot(-d,normal),0.,1.);
      float fresnel=.19+.81*pow(1.-face,2.8);
      vec3 sea=mix(vec3(.029,.035,.147),vec3(.056,.253,.358),.46+.54*sin(dot(p,vec2(.38,.56))-.88*t));
      c=mix(sea,c*vec3(.98,.78,1.),fresnel);
      float point=length(mir-beacon);
      c+=vec3(1.,.68,.39)*(.32*exp(-point*15.)+1.7*exp(-point*51.));
      float lip=smoothstep(.22,.52,wave(p)+.13*n(p*.75));
      float foam=fb(p*1.89+vec2(-.35*t,-1.4*t));
      float ridges=pow(max(0.,1.-abs(.54-foam)*2.),5.);
      float fire=lip*pow(foam,2.)*(.38+.62*n(p*.53-t*.1));
      float wash=splash()*bell(length((p-vec2(4.,0.))*vec2(.6,1.)),3.+max(0.,clock-16.)*1.36);
      wash+=animal*bell(clock-15.,.93)*bell(length(p-vec2(-.63,.0)),3.5);
      c+=vec3(.13,.82,.98)*fire*(.65+1.7*ridges)*exp(-r*.014);
      c+=vec3(.88,.67,.9)*wash*(.44+.91*foam);
      c+=vec3(.13,.63,.78)*bell(length(p-vec2(20.,-36.)),3.5)*(.36+.85*foam);
      return mix(c,mountains(sky(d),d,o.y),smoothstep(94.,252.,r));
    }
    vec3 under(vec3 o,vec3 d){
      // 水线附近视线几乎与浪面平行，沿切线方向平滑过渡到深水散射，避免水平硬边。
      float r=100.;
      vec3 c=oceanColor(d,o.y);
      if(d.y>.001){
        float horizon=smoothstep(.001,.22,d.y);
        r=clamp((wave(o.xz)-o.y)/d.y,.01,100.);
        for(int i=0;i<3;i++)r=mix(r,clamp((wave(o.xz+d.xz*r)-o.y)/d.y,.01,100.),.48);
        vec3 p=o+d*r,N=normalAt(p.xz,r);
        float f=smoothstep(.617,.73,dot(d,N));
        vec3 refracted=refract(d,-N,1.333);
        vec3 upper=mix(vec3(.07,.26,.457),sky(refracted)*vec3(.76,.91,1.)+vec3(.037,.25,.38),f);
        float island=bell(length((p.xz-vec2(20.,-36.))*vec2(.065,.13)),1.);
        c=mix(c,upper*(1.-.73*island),horizon*exp(-r*.039));
        r=mix(100.,r,horizon);
      }
      float light=0.;float j=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
      for(int i=0;i<26;i++){
        vec3 p=o+d*r*(float(i)+j)/26.;
        vec2 uv=p.xz+p.y*vec2(.29,.29);
        float a=n(uv*.115+.068*t),b=n(uv*.57-.11*t+.43*a);
        float hole=pow(a,3.)*(.13+.87*b)*(.25+.75*bell(length(uv-vec2(-5.,-4.)),18.));
        float cover=bell(length((uv-vec2(20.,-36.))*vec2(.067,.115)),1.);
        light+=hole*(1.-cover)*exp(-.061*length(p-o)+.046*min(0.,p.y));
      }
      c+=vec3(.27,.74,.79)*light*r/26.*(.14+.14*max(d.y,0.));
      float dist=clamp(dot(vec3(4.,-2.,0.)-o,d),0.,r);
      vec3 q=(o+d*dist-vec3(4.,-2.,0.))/vec3(6.8,3.,4.3);
      return mix(c,vec3(.6,.94,1.),splash()*exp(-dot(q,q))*fb(q.xy*3.5+clock*.74));
    }
    void main(){
      vec3 d=normalize(ray),o=cameraPosition;
      vec3 c;
      if(o.y<wave(o.xz))c=under(o,d);
      else if(d.y<-.001)c=surface(o,d);
      else {
        c=mountains(sky(d),d,o.y);
        vec2 delta=(d.xy-beacon.xy)*step(d.z,0.)+vec2(step(0.,d.z));
        c+=vec3(1.,.76,.53)*sparkle(delta/.072)*(.92+.08*sin(1.57*t));
        c+=vec3(.92,.72,1.)*sparkle((d.xy-vec2(.492,.416))/.035)*step(d.z,0.);
      }
      gl_FragColor=vec4(c,1.);
    }`;
  const whaleSkin=water+`
    varying vec3 local,point;
    uniform float part;
    void main(){
      vec3 p=point,v=normalize(cameraPosition-p);
      bool submerged=cameraPosition.y<wave(cameraPosition.xz);
      float level=wave(p.xz)-p.y;
      if((level>0.)!=submerged)discard;
      vec3 N=normalize(cross(dFdx(p),dFdy(p)));
      float rim=pow(max(0.,1.-dot(N,v)),2.1);
      float shine=max(0.,dot(N,normalize(vec3(-.27,.58,-.84))));
      float ink=fb(local.xy*2.5+local.z*.8);
      float veins=sin(local.x*1.86+local.z*.91+ink*2.7+t*.58);
      float throat=1.-smoothstep(-1.,-.32,local.y+ink*.26);
      vec3 c=mix(vec3(.027,.036,.135),vec3(.135,.174,.375),.63*ink+.37*shine);
      c+=vec3(.24,.43,.53)*throat*(.7+.3*cos(49.*atan(local.y,abs(local.z))+.34*local.x));
      c+=mix(vec3(.19,.88,1.),vec3(1.,.44,.67),.5+.5*sin(local.x*.7+t*.16))*
        (.21*pow(max(veins,0.),9.)+.98*smoothstep(.89,.97,n(local.xy*23.+local.z))+.35*rim);
      if(part==1.||part==2.)c+=vec3(.23,.57,.76)*smoothstep(.85,4.,abs(local.z))*(.5+.58*ink);
      if(submerged)c=haze(c+caustic(p)*vec3(.17,.51,.65)*(.4+.6*shine),p);
      else c+=vec3(1.,.55,.48)*(rim*.64+shine*.48)+.42*pow(ink,4.);
      c+=bell(level,.18)*vec3(.58,.89,1.);
      gl_FragColor=vec4(c,1.);
    }`;
  const stone=water+`
    varying vec3 p;varying vec3 tint;
    void main(){
      bool under=cameraPosition.y<wave(cameraPosition.xz);
      // 从水下斜向上看时，保留透过折射窗口可见的悬屿轮廓。
      bool wet=p.y<wave(p.xz);
      vec3 ray=normalize(p-cameraPosition);
      if(!under && wet)discard;
      if(under && !wet && ray.y<.62)discard;
      vec3 normal=normalize(cross(dFdx(p),dFdy(p)));
      float sunlit=max(0.,dot(normal,normalize(vec3(-.84,.36,-.29))));
      float cracks=fb(vec2((p.x+p.z*.63)*1.13,p.y*.25));
      float grain=fb(vec2(p.x-p.z,p.y)*2.4);
      float river=pow(1.-abs(cracks-.46),42.)*smoothstep(.51,.79,grain);
      float moss=smoothstep(.38,.91,normal.y)*(.57+.69*grain);
      vec3 c=mix(tint,tint*2.1+vec3(.21,.083,.167),sunlit*(.38+cracks));
      c+=vec3(.057,.023,.117)*cracks+vec3(.082,.16,.23)*moss;
      c+=vec3(.068,.48,.63)*river;
      c+=vec3(1.,.44,.31)*pow(sunlit,6.)*.31;
      if(under)c=haze(c+vec3(.09,.52,.58)*caustic(p)*moss,p);
      else c=mix(c,vec3(.62,.34,.52),1.-exp(-.0031*length(p-cameraPosition)));
      if(!under && tint.r>.19)c+=vec3(.38,.09,.084)*(.18+.84*grain)*max(.26,normal.y);
      if(under && !wet)c=mix(oceanColor(ray,cameraPosition.y),c,smoothstep(.62,.76,ray.y));
      gl_FragColor=vec4(c,1.);
    }`;
  const rockVertex=`attribute vec3 pigment;varying vec3 p;varying vec3 tint;
    void main(){p=position;tint=pigment;gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);}`;
  const motes=water+`
    attribute vec4 spec;attribute vec3 pigment;
    varying vec4 ink;varying float shape;
    uniform float pixels;
    void main(){
      vec3 p=position;shape=spec.w;float opacity=1.,radius=spec.x;
      float k=spec.y,seed=spec.z;
      vec3 color=pigment;
      bool under=cameraPosition.y<wave(cameraPosition.xz);
      if(shape<.5){
        // 漂在水中的星核，强弱随水深而变。
        p+=drift(p);
        opacity=stars*(.8+.2*sin(1.17*t+k*73.));
      } else if(shape<1.5){
        // 垂落的光屑，接近水面时散为微雾。
        float f=fract(k+.245*t+.04*t*seed);
        p.y*=1.-f*f;
        float wind=f*f*(.4+.5*sin(t*.67+p.z*.4));
        p.x+=wind+f*f*(seed-.5)*2.1+f*.21*sin(t*1.15+seed*36.);
        p.z+=f*f*(k-.5)*1.1;
        opacity=.13+.33*sin(f*3.14);radius*=1.08+f*f*f*2.15;
      }else if(shape<2.5){
        p.x+=.09*sin(t*.95+k*36.);p.y+=.037*sin(t*1.4+seed*3.);
        opacity=.67+.28*sin(.91*t+seed*23.);
      }else if(shape<3.5){
        p.y=wave(p.xz)+.04;
        p.x+=.44*sin(t*.58+p.z*.7);
        opacity=stars*smoothstep(.015,.42,p.y)*(.52+.38*sin(t*.75+k*29.));
      }else if(shape<4.5){
        bool land=k>.45;
        float dt=clock-(land?16.34:13.85)-seed*(land?.62:1.32);
        float speed=land?6.6+3.85*position.y:3.3+4.55*position.y;
        float r=1.29+dt*(land?2.75:1.95)*(.55+k);
        p=vec3((land?4.:-.7)+1.31*r*position.x,-.24+dt*(speed-5.9*dt),r*position.z);
        radius*=.84;
        opacity=animal*smoothstep(0.,.19,dt)*(1.-smoothstep(.78,1.85,dt));
        if(under){p.y=-abs(p.y)*.77;opacity*=.47;}
      }else if(shape<5.5){
        // 水面浮光随风移动，沿水帘根部缓慢外扩。
        float r=fract(k+t*.12);
        p.xz+=vec2(cos(seed*54.),sin(seed*54.))*r*4.;
        p.y=wave(p.xz)+.19+.18*sin(t*1.4+k*7.);
        opacity=.086*sin(3.14*r);
      }else{
        p+=.12*sin(p*.9+t*.41);opacity=.58+.27*sin(t+seed*6.);
      }
      float dist=distance(p,cameraPosition);
      if(under)opacity*=exp(-.04*dist);
      else opacity*=1.-smoothstep(70.,170.,dist);
      opacity*=smoothstep(.35,3.,dist);
      gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);
      gl_PointSize=clamp(radius*pixels/max(dist,1.),1.,106.);
      if(under!=(p.y<wave(p.xz))||opacity<.001||gl_Position.w<.1)gl_Position=vec4(2.,2.,2.,1.);
      ink=vec4(color,opacity);
    }`;
  const bloom=`varying vec4 ink;varying float shape;
    void main(){
      vec2 a=abs(gl_PointCoord*2.-1.);float r=length(a);
      float alpha=.6*exp(-4.8*r*r)+.5*exp(-24.*r*r);
      if(shape<.5||abs(shape-3.)<.1){
        float s=sqrt(a.x)+sqrt(a.y);
        alpha=1.66*exp(-r*r*98.)+.73*exp(-3.7*s*s)+.21*exp(-6.*r*r);
      }
      if(abs(shape-1.)<.1||abs(shape-5.)<.1)alpha*=.23;
      if(abs(shape-2.)<.1)alpha*=.48;
      gl_FragColor=vec4(ink.rgb,ink.a*alpha*(1.-smoothstep(.72,1.,r)));
    }`;
  function create(T,scene,vault,seed=1512){
    const random=()=> (seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296;
    const group=new T.Group(),data=new Uint8Array(256*256*4);
    for(let i=0;i<data.length;i+=4)data[i]=random()*256;
    const noiseMap=new T.DataTexture(data,256,256);
    noiseMap.wrapS=noiseMap.wrapT=T.RepeatWrapping;noiseMap.minFilter=noiseMap.magFilter=T.LinearFilter;noiseMap.needsUpdate=true;
    const uniforms={clock:{value:0},t:{value:0},world:{value:new T.Matrix4()},lens:{value:new T.Matrix4()},
      body:{value:new T.Vector3()},heading:{value:new T.Vector3(1,0,0)},animal:{value:0},stars:{value:1},
      pixels:{value:1},noiseMap:{value:noiseMap},vault:{value:vault}};
    const add=(o,order)=>{o.renderOrder=order;o.frustumCulled=false;o.raycast=()=>{};group.add(o);};
    const screen=new T.BufferGeometry();
    screen.setAttribute('position',new T.Float32BufferAttribute([-1,-1,0,3,-1,0,-1,3,0],3));
    const rays=`uniform mat4 lens,world;varying vec3 ray;
      void main(){ray=mat3(world)*(lens*vec4(position.xy,1.,1.)).xyz;gl_Position=vec4(position.xy,1.,1.);}`;
    add(new T.Mesh(screen,new T.ShaderMaterial({uniforms,vertexShader:rays,fragmentShader:landscape,depthTest:false,depthWrite:false})),-100);
    const pos=[],colors=[],idx=[],dots=[],values=[],palette=[];
    const point=(x,y,z,size,color,type)=>{dots.push(x,y,z);palette.push(...color);values.push(size,random(),random(),type);};
    const violet=[.054,.036,.123],jade=[.06,.59,.7],amber=[1.,.62,.32],sakura=[1.,.24,.52];
    function cylinder(a,b,r,s,col,sides=6){
      const dir=b.clone().sub(a).normalize(),u=dir.clone().cross(new T.Vector3(.07,.02,1)).normalize(),v=u.clone().cross(dir);
      const start=pos.length/3;
      for(let i=0;i<=sides;i++){
        const rad=i*6.283185/sides,shift=u.clone().multiplyScalar(Math.cos(rad)).addScaledVector(v,Math.sin(rad));
        pos.push(...a.clone().addScaledVector(shift,r).toArray(),...b.clone().addScaledVector(shift,s).toArray());colors.push(...col,...col);
        const k=start+2*i;if(i<sides)idx.push(k,k+1,k+2,k+2,k+1,k+3);
      }
    }
    function rock(x,y,z,w,h,l,col=violet){
      const start=pos.length/3,steps=22,bands=11;
      const profile=Array.from({length:steps},()=>.88+.24*random());
      const bias=random()-.5;
      for(let j=0;j<=bands;j++){
        const f=j/bands,rad=Math.pow(Math.sin(Math.PI*f),.46)*(.57+.79*f);
        for(let k=0;k<=steps;k++){
          const a=k/steps*Math.PI*2,r=profile[k%steps]*rad*(1.+.077*Math.sin(a*6.+j*.63));
          pos.push(x+w*(Math.cos(a)*r+bias*(1-f)*.51),y+h*(f-.72+.053*rad*Math.sin(3*a+j*.33)),z+Math.sin(a)*r*l);
          colors.push(...col);
          const v=start+j*(steps+1)+k;
          if(j<bands && k<steps)idx.push(v,v+steps+1,v+1,v+1,v+steps+1,v+steps+2);
        }
      }
    }
    function isle(x,y,z,w,h,l){
      rock(x,y,z,w,h,l);
      for(let i=0;i<25;i++){
        const a=i*2.4,r=.47+random()*.48;
        const k=.07+.19*random();
        rock(x+w*Math.cos(a)*r,y+h*(.03+.14*random()),z+l*Math.sin(a)*r,w*k,h*(.26+random()*.74),l*k);
      }
      for(let i=0;i<28;i++){
        const a=i*2.4,k=.08+.31*random();
        rock(x+w*Math.cos(a)*(.67+random()*.47),y-h*(.12+.75*random()),z+l*Math.sin(a),k,k*2.8,k);
      }
    }
    // 以真实枝干和疏密不等的小花簇塑造风偏树冠。每棵树固定种子，不逐帧抖动。
    function tree(x,y,z,h,lean){
      function grow(p,dir,len,r,level){
        const end=p.clone().addScaledVector(dir,len);
        cylinder(p,end,r,r*.64,[.075,.029,.081],5);
        if(level){
          for(let i=0;i<(level<3?3:2);i++){
            const a=i*2.8+random()*1.9;
            const next=dir.clone().multiplyScalar(.52).add(new T.Vector3(.98*Math.cos(a)+lean*.21,-.31+random()*.94,.87*Math.sin(a))).normalize();
            grow(end,next,len*(.56+random()*.29),r*.61,level-1);
          }
        }else{
          const k=(.085+random()*.11)*h;
          rock(end.x,end.y,end.z,k*1.17,k*1.36,k,[.26+.14*dir.y,.053,.141]);
          for(let j=0;j<32;j++){
            const a=random()*6.283,b=random()*2-1,s=Math.sqrt(1-b*b);
            point(end.x+k*1.31*Math.cos(a)*s,end.y+k*(.04+b*.73),end.z+Math.sin(a)*k*s,k*(.24+.53*random()),random()<.24?amber:sakura,2);
          }
        }
      }
      grow(new T.Vector3(x,y,z),new T.Vector3(lean,.89,.12).normalize(),h*.42,h*.052,4);
    }
    isle(24,14,-39,9.5,13,6.3);tree(24,16.25,-39,7.7,-.61);
    tree(29,16.45,-39,3.6,.39);tree(18,15.8,-38,2.9,-.48);
    isle(39,20,-32,2.5,6.4,2.7);isle(35.5,10,-45,1.85,3.9,1.6);
    isle(-33,7.2,-54,5.6,8.,4.);tree(-32,8.73,-54,3.7,.5);
    isle(-37,16,15,10.5,13.4,6.8);tree(-37,18.8,15,6.2,.51);
    isle(18,11,47,7.4,9.6,6.6);tree(18,13,47,6.,-.65);
    isle(49,23,15,8.4,11.6,6.3);tree(47,25.4,15,6.3,-.48);
    // 近礁与水下石柱作距离参照。航道中央不放遮挡物。
    for(const [x,z,w,h] of [[-14,-2,5,6.8],[-18,-6,6,10],[-23,-14,4,7],[22,2,3.8,5.1],[28,3,6.1,8],[-24,28,8,16],[21,37,4,9],[3,53,9,12],[-3,-58,6,5.2]]){
      rock(x,.25,z,w,h,w*.79);
      for(let i=0;i<12;i++){
        const a=random()*6.28,k=w*(.1+random()*.35);
        rock(x+Math.cos(a)*w,.1,z+Math.sin(a)*w,k,k*(1+random()*2.),k);
      }
      tree(x,.235*h,z,.43*h,x<0?.52:-.62);
    }
    for(let i=0;i<53;i++){
      const a=i*2.4,r=19+random()*28,h=8+random()*32;
      const x=r*Math.cos(a),z=r*Math.sin(a),y=-33.+h*.54;
      rock(x,y,z,2+random()*4,h,2+random()*6,[.025,.075,.157]);
      for(let j=0;j<48;j++)point(x+6*random()-3,Math.min(-2.,y+h*.28+2.*random()),z+6*random()-3,.4+random()*.72,j%3?jade:sakura,6);
    }
    // 海帘的源头固定在岛缘；成束落入海中，在水下延续为零散的星光。
    for(const [x,y,z,w] of [[20.4,15.,-32.8,2.65],[22.1,14.,-32.3,.6],[28.4,15.,-33.6,1.38],[-34,7.8,-50,1.28],[-34,16,20,1.12],[14,11,43,.83],[46,22,10,.81]]){
      for(let i=0;i<4100;i++){
        const lane=Math.floor(random()*14)/14;
        point(x+(lane-.5)*w+.08*random(),y,z+.48*random(),.11+.29*random(),lane<.7?[.37,.78,1.]:[.9,.57,1.],1);
      }
      for(let i=0;i<390;i++)point(x+.75,0,z,1.1+random()*1.88,[.35,.67,1.],5);
      for(let i=0;i<320;i++)point(x+random()*w,-random()*18,z+random()*2,.1+random()*.42,jade,6);
    }
    for(let i=0;i<4200;i++)point(random()*96-48,-random()*37-.45,random()*96-48,.14+.44*random(),i%5?[.28,.85,1.]:[1.,.57,.71],0);
    for(let i=0;i<4700;i++)point(random()*82-41,0,random()*88-53,.085+random()*.25,i%3?[.23,.94,1.]:amber,3);
    for(let i=0;i<7600;i++){
      const a=random()*6.283;point(Math.cos(a),random(),Math.sin(a),.02+.12*random(),i%2?[.49,.94,1.]:[1.,.58,.78],4);
    }
    const rockGeo=new T.BufferGeometry();
    rockGeo.setAttribute('position',new T.Float32BufferAttribute(pos,3));rockGeo.setAttribute('pigment',new T.Float32BufferAttribute(colors,3));rockGeo.setIndex(idx);
    add(new T.Mesh(rockGeo,new T.ShaderMaterial({uniforms,vertexShader:rockVertex,fragmentShader:stone,side:T.DoubleSide,extensions:{derivatives:true}})),-95);
    const lightGeo=new T.BufferGeometry();
    lightGeo.setAttribute('position',new T.Float32BufferAttribute(dots,3));lightGeo.setAttribute('pigment',new T.Float32BufferAttribute(palette,3));lightGeo.setAttribute('spec',new T.Float32BufferAttribute(values,4));
    add(new T.Points(lightGeo,new T.ShaderMaterial({uniforms,vertexShader:motes,fragmentShader:bloom,depthWrite:false,transparent:true,blending:T.AdditiveBlending})),-64);
    // 游鱼与尾鳍是真实小网格，实例沿群落轨迹游动。头先转、尾部横摆，近鲸时向两侧散开。
    const fish=new T.InstancedBufferGeometry();
    fish.setAttribute('position',new T.Float32BufferAttribute([
      .62,0,0, .08,.21,0, .08,0,.145, .08,-.18,0, .08,0,-.145, -.51,0,0,
      -.85,.29,0, -.74,0,0, -.85,-.28,0, -.25,.35,0, -.28,-.31,.27, -.28,-.31,-.27
    ],3));
    fish.setIndex([0,1,2,0,2,3,0,3,4,0,4,1,1,5,2,2,5,3,3,5,4,4,5,1,5,6,7,5,7,8,1,9,5,2,10,3,3,11,4]);
    const seeds=[];
    for(let i=0;i<282;i++)seeds.push(random(),random(),random(),i%5);
    fish.setAttribute('seed',new T.InstancedBufferAttribute(new Float32Array(seeds),4));fish.instanceCount=seeds.length/4;
    const fishVS=water+`
      attribute vec4 seed;varying vec3 shade;
      vec3 track(float a){
        float k=seed.w;
        vec3 p=vec3(16.*sin(a),-5.-k*3.95+sin(a*2.+k)*2.8,(k-2.)*7.+9.*cos(a));
        p+=vec3(seed.z*2.,(seed.y-.5)*3.,(seed.x-.5)*4.);
        vec3 q=p-body;q-=heading*clamp(dot(q,heading),-6.,5.);
        return p+animal*normalize(q+.01)*4.2*exp(-.032*dot(q,q));
      }
      void main(){
        float a=t*(.104+.004*seed.w)+seed.x*.99+seed.w*3.61-.86;
        vec3 p=track(a),x=normalize(track(a+.02)-p),z=normalize(cross(x,vec3(0,1,0))),y=cross(z,x);
        vec3 q=position;q.z+=.27*sin(6.2*t+seed.z*37.+2.7*q.x)*smoothstep(.02,.9,-q.x);
        p+=mat3(x,y,z)*q*(.37+.53*seed.z);
        shade=haze(mix(vec3(.055,.184,.34),vec3(.27,.95,1.),smoothstep(-.09,.26,q.y))+.49*step(.45,q.x),p);
        if(q.x<-.44)shade+=vec3(.27,.07,.19);
        gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);
        if(cameraPosition.y>=wave(cameraPosition.xz))gl_Position=vec4(2.,2.,2.,1.);
      }`;
    add(new T.Mesh(fish,new T.ShaderMaterial({uniforms,vertexShader:fishVS,fragmentShader:'varying vec3 shade;void main(){gl_FragColor=vec4(shade,1.);}',side:T.DoubleSide})),-50);
    scene.add(group);
    function update(camera,time,cycle,pose,pixels,showStars=true){
      camera.updateWorldMatrix(true,false);
      uniforms.world.value.copy(camera.matrixWorld);uniforms.lens.value.copy(camera.projectionMatrixInverse);
      uniforms.t.value=time;uniforms.clock.value=cycle;uniforms.pixels.value=pixels*camera.projectionMatrix.elements[5]*.5;
      uniforms.stars.value=Number(showStars);uniforms.animal.value=Number(!!pose);
      if(pose){uniforms.body.value.copy(pose.position);uniforms.heading.value.copy(pose.forward);}
    }
    function dispose(){
      if(!group.children.length)return;
      group.removeFromParent();for(const child of group.children){child.geometry.dispose();child.material.dispose();}
      group.clear();noiseMap.dispose();
    }
    return {update,dispose,uniforms,whaleSkin};
  }
  root.YuandaiIsles=Object.freeze({create});
})(globalThis);
