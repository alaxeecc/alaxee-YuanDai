/* 星海 02 · 只有体积介质和自由粒子。宿主拥有渲染器、镜头和时钟。 */
(function(root){
  'use strict';
  const defaults=Object.freeze({density:1,size:1,cloud:1,depth:1,height:1,period:1,
    flow:1,fog:1,light:1,direction:0,glow:1,exposure:1,warmth:0});

  function noiseTable(T,random){
    const data=new Uint8Array(256*256*4);
    for(let i=0;i<data.length;i+=4)data[i]=random()*256;
    for(let y=0;y<256;y++)for(let x=0;x<256;x++){
      data[4*(y*256+x)+1]=data[4*(((y+17)&255)*256+((x+37)&255))];
    }
    const tex=new T.DataTexture(data,256,256);
    tex.minFilter=tex.magFilter=T.LinearFilter;
    tex.wrapS=tex.wrapT=T.RepeatWrapping;
    tex.needsUpdate=true;
    return tex;
  }
  // 同一场正向运送星粒、反向采样介质。依次剪切和旋转，避免云与星各走各的。
  const water=`
    uniform float phase, flow, height, fog, glow, exposure, warmth, depth, age;
    uniform vec3 source;
    const vec2 spacing=vec2(21.,29.);
    vec3 grade(vec3 c){return c*exposure*(1.+warmth*vec3(.36,.024,-.34));}
    mat2 turn(float a){float c=cos(a),s=sin(a);return mat2(c,s,-s,c);}
    float surge(float x,float z){
      float t=phase*.43;
      return 4.8*sin(.129*x+.092*z+.6*sin(z*.19)-t*.46)
        +height*(2.05*cos(.228*x-.16*z+t*.83)+.82*sin(.45*x+.062*z-t));
    }
    float bend(float y,float z){return 5.8*sin(y*.142+z*.084+phase*.139)+2.*cos(y*.316-z*.097-phase*.27);}
    float twist(vec3 p){
      float r2=dot(p.xy,p.xy);
      float vortex=1.12-.79*smoothstep(-12.,12.,p.z);
      return .32*sin(.109*p.z)+.26+height*(3.54*vortex*exp(-r2*.009)*(1.+.19*sin(phase*.32+p.z*.18))-.38);
    }
    vec2 eye(float z){return vec2(7.*cos(.124*z)+3.,3.+4.2*sin(.135*z+.4));}
    vec3 advect(vec3 p){
      p.y+=surge(p.x,p.z);
      p.x+=bend(p.y,p.z);
      p.xy-=eye(p.z);
      p.xy=turn(twist(p))*p.xy+eye(p.z);
      return p;
    }
    vec3 unwind(vec3 p){
      p.xy-=eye(p.z);
      p.xy=turn(-twist(p))*p.xy+eye(p.z);
      p.x-=bend(p.y,p.z);
      p.y-=surge(p.x,p.z);
      return p;
    }
    // 一次局部向上穿越：前缘先托起，中心排开，两次余波向外追，后方回填。
    vec3 wake(vec3 p){
      if(age>=10.)return vec3(0.);
      vec3 q=p-source;
      float r=length(q.xz), t=age-.045*q.y;
      float lift=exp(-.51*(t-2.8)*(t-2.8));
      float fall=exp(-.69*(t-5.1)*(t-5.1));
      float core=exp(-r*r*.029-q.y*q.y*.003);
      float t1=r-5.6*(t-2.),t2=r-4.3*(t-4.1);
      float ring=(exp(-t1*t1*.13)-.59*exp(-t2*t2*.18))*exp(-.05*r-.006*q.y*q.y);
      vec3 push=vec3(q.x,0.,q.z)/max(r,.6);
      vec3 delta=core*(push*(4.7*lift-1.9*fall)+vec3(1.,9.8,-1.2)*(lift-.53*fall));
      return (delta+ring*(push*2.+vec3(0.,2.8,0.)))*smoothstep(0.,1.,age)*(1.-smoothstep(7.,10.,age));
    }
    // 横流与纵深支流相交。流心在世界坐标里，移动相机不会拖着它走。
    vec2 tributary(float z){
      return vec2(-1.08*z+2.15*sin(.155*z+.34+phase*.18)+1.3,
                  1.7-.46*z+2.5*sin(.19*z-1.1-phase*.32)+1.4*cos(.38*z+phase*.54));
    }
    vec2 localRiver(vec3 p){return mod(p.xy-tributary(p.z)+48.,96.)-48.;}
    vec2 cell(vec2 yz){return floor((yz-vec2(-3.,4.))/spacing+.5);}
    vec2 center(vec2 id){return id*spacing+vec2(-3.,4.);}
    float speed(vec2 id){return cos(id.x*2.34+id.y*1.61)*2.3+.56;}
    vec3 pigment(vec2 id,float x){
      float k=.5+.5*sin(id.y*2.74+id.x*2.24+x*.051-.52);
      vec3 deep=mix(vec3(.09,.44,.89),vec3(.28,.9,.94),.5+.5*sin(x*.063+id.y));
      return mix(mix(deep,vec3(.54,.32,1.),smoothstep(.16,.54,k)),vec3(1.,.39,.53),smoothstep(.52,.96,k));
    }
  `;
  const rayVertex=`
    uniform mat4 inverseLens,world;
    varying vec3 ray;
    void main(){
      ray=mat3(world)*(inverseLens*vec4(position.xy,1.,1.)).xyz;
      gl_Position=vec4(position.xy,1.,1.);
    }`;
  const volume=water+`
    uniform sampler2D atlas;
    uniform float cloud,light,direction;
    varying vec3 ray;
    float n(vec3 p){
      vec3 i=floor(p),f=fract(p); f=f*f*(3.-2.*f);
      vec2 z=texture2D(atlas,(i.xy+vec2(37.,17.)*i.z+f.xy+.5)/256.).rg;
      return mix(z.x,z.y,f.z);
    }
    void main(){
      vec3 d=normalize(ray), sun=normalize(vec3(-.32+direction,.61,-1.));
      float sunDist=length(d-sun);
      float jitter=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
      vec3 sum=vec3(0.); float trans=1.;
      for(int i=0;i<64;i++){
        float f=(float(i)+jitter)/64.;
        float r=.4+f*(27.+f*91.), stepLen=(27.+182.*f)/64.;
        vec3 p=cameraPosition+d*r;
        vec3 liquid=p-wake(p)*.67;
        vec3 q=unwind(liquid);
        vec2 id=cell(q.yz), crossSection=q.yz-center(id);
        float w=dot(crossSection,crossSection*vec2(.049,.028))/depth;
        float channel=exp(-w);
        float along=q.x-speed(id)*flow;
        vec3 uv=vec3(along*.083,q.yz*.23);
        float gas=.55*n(uv)+.27*n(uv*2.3)+.13*n(uv*5.7)+.05*n(uv*13.);
        float eddy=smoothstep(.29,.74,gas);
        float pulse=.74+.26*cos(.23*along+id.y);
        float lace=n(uv*8.7+vec3(gas*4.,0.,0.));
        float body=(.001+.28*eddy*eddy*eddy*(.14+lace*1.38))*channel*channel*pulse;
        vec3 color=pigment(id,q.x);
        vec2 column=p.xz-p.y*sun.xz/sun.y;
        float beam=n(vec3(column*.135,flow*.043));
        float fleck=n(vec3(column*.64+beam*.45,phase*.061));
        float pool=exp(-.009*dot(column,column));
        float shafts=(.34+pool*8.)*smoothstep(.46,.95,beam)*(.19+.81*fleck)*light
                     *(.08+smoothstep(-.45,.82,d.y))*(.14+smoothstep(-8.,18.,p.y));
        float lit=light*(.16+1.22*exp(-sunDist*2.6));
        vec3 radiance=color*(.31+eddy*.7+lit)+vec3(.99,.67,.44)*lit*.54;
        vec2 branch=localRiver(liquid);
        float plume=exp(-dot(branch,branch)*.097/depth);
        float veil=plume*(.003+.115*pow(n(vec3(branch*.61,(liquid.z+flow*2.)*.14)),2.));
        vec3 caustic=vec3(.19,.49,1.)*(.44+beam*1.3)+vec3(.98,.26,.37)*eddy;
        sum+=trans*stepLen*(cloud*(body*radiance+veil*caustic)+(.003+.028*eddy)*shafts*vec3(.69,.88,1.));
        trans*=exp(-stepLen*(fog*.013+cloud*(body*1.55+veil*1.38)));
      }
      vec3 ambient=vec3(.012,.017,.062)+vec3(.023,.073,.12)*(.5+.5*d.y);
      sum+=ambient+trans*light*vec3(.82,.91,1.)*exp(-sunDist*3.);
      gl_FragColor=vec4(1.-exp(-grade(sum)),1.);
    }`;
  const moteVertex=water+`
    attribute vec4 seed;
    varying vec3 tint;
    varying vec2 axis;
    varying float elongation,star;
    uniform float pixels,size;
    const float span=180.;
    // 沿长轴成束迁移。散粒、分支、涡核各有体积，不在等高面上播种。
    vec3 parcel(float x,vec2 id,float strand,float radius){
      vec2 yz=center(id);
      float a=strand*34.+.131*x+1.72*sin(x*.18+strand*4.+id.x)+.26*phase;
      float orbit=(1.2+3.7*fract(strand*7.41))*(.78+.28*cos(x*.19+strand*23.));
      yz+=vec2(cos(a),1.32*sin(a))*orbit;
      yz+=radius*vec2(cos(seed.z*63.),sin(seed.z*63.));
      vec3 p=advect(vec3(x,yz));
      return p+wake(p);
    }
    vec3 jet(float z){
      float thread=floor(seed.y*64.);
      float a=floor(thread/16.)*1.74+.49*sin(.39*z+thread)+.34*z+phase*.32;
      float r=1.5+1.27*fract(thread*.382)+1.36*cos(.37*z+floor(thread/16.)*1.73+phase*.34);
      vec2 drift=vec2(cos(a),sin(a))*r+vec2(sin(seed.z*62.),cos(seed.z*62.))*(.034+3.7*pow(seed.x,3.6));
      vec2 xy=tributary(z)+drift;
      xy+=96.*floor((cameraPosition.xy-xy)/96.+.5);
      vec3 p=vec3(xy,z);return p+wake(p);
    }
    void main(){
      vec3 pos,prev,color;
      float lum,diameter;
      star=0.;
      #ifdef SPRAY
        // 被带起的细星在前缘破碎，回落时间和喷发方向依粒子而异，不留永久形状。
        float t=age-.8-1.25*seed.y-.5*position.z;
        if(t<=0.||t>=6.){gl_Position=vec4(2.,2.,2.,1.);gl_PointSize=1.;return;}
        float a=6.283*position.x+.37*sin(18.*position.z+t*.69);
        vec2 radial=vec2(cos(a),sin(a));
        float rise=8.2+3.8*seed.z+1.9*cos(3.*a);
        float radius=2.9+position.y*1.6+t*(.66+2.25*seed.x);
        float y=-8.+rise*t-2.52*t*t;
        float sweep=-4.2+.41*y+2.46*t;
        pos=source+vec3(radial.x*radius+sweep,y,radial.y*radius-.34*y)+.48*sin(position*14.+t*3.);
        prev=pos-.018*vec3(radial.x*2.+2.46+.41*(rise-5.04*t),rise-5.04*t,radial.y);
        color=mix(vec3(.16,.62,1.),vec3(.98,.51,.39),.5+.5*cos(a));
        lum=smoothstep(0.,.95,t)*(1.-smoothstep(2.3,5.2,t))*(.031+.21*pow(seed.w,6.));
        star=step(.9998,seed.w);diameter=.006+.011*pow(seed.w,3.);
      #elif defined(RIVER)
        vec2 cycle=vec2(7.,5.);
        vec2 id=position.yz+cycle*floor((cell(cameraPosition.yz)-position.yz)/cycle+.5);
        vec2 edge=abs((cameraPosition.yz-center(id))/spacing);
        float activeCell=(1.-smoothstep(2.3,3.,edge.x))*(1.-smoothstep(1.85,2.,edge.y));
        float velocity=speed(id)*(.86+.28*seed.w);
        float x=mod(position.x*span+flow*velocity-cameraPosition.x+90.,span)-90.+cameraPosition.x;
        float strand=floor(seed.y*35.)/35.;
        float width=.08+pow(seed.x,2.1)*5.6;
        pos=parcel(x,id,strand,width);
        prev=parcel(x-.066*velocity,id,strand,width);
        float hot=pow(seed.w,13.);
        float accent=.5+.5*cos(12.46*strand+id.y*1.5+sin(.19*x+phase*.37));
        color=mix(pigment(id,x),vec3(1.,.76,.52),.57*pow(accent,6.));
        color=mix(color,vec3(.92,.97,1.),hot*.84);
        lum=(.44+1.2*hot)*(.24+accent*1.28)*(.84+.16*sin(.22*x+phase+seed.z*17.));
        lum*=activeCell*(1.-smoothstep(63.,86.,abs(x-cameraPosition.x)));
        diameter=.025+.056*hot;
        star=step(.9995,seed.w);
      #elif defined(JET)
        float z=mod(position.z*112.-flow*(1.51+seed.y*.96)-cameraPosition.z+56.,112.)-56.+cameraPosition.z;
        pos=jet(z);prev=jet(z+.044);
        float far=length(pos-cameraPosition);
        float gather=pow(.5+.5*cos(.72*z+seed.y*18.+flow*1.44),3.);
        color=mix(vec3(.08,.64,1.),vec3(1.,.26,.55),.5+.5*sin(seed.y*6.2+.11*z));
        float white=pow(seed.w,8.);
        color=mix(color,vec3(1.,.88,.57),.84*white+.16*gather);
        lum=(.106+.53*white)*(.35+1.72*gather)*(1.-smoothstep(28.,42.,far));
        star=step(.9997,seed.w);
        diameter=.008+.023*white;
      #else
        // 近水悬尘随主流偏航，中层交叉运动。按未变形的位置回绕，视野内不跳点。
        float s=seed.w<.5?68.:158.;
        vec3 q=mod((position-.5)*s+vec3(flow*.49,0.,0.)-cameraPosition+s*.5,s)-s*.5+cameraPosition;
        vec3 drift=vec3(.8*sin(.22*q.y+.12*q.z+phase*.6),1.42*cos(q.x*.16+phase*.39),sin(q.y*.28-phase*.37));
        pos=q+drift; pos+=wake(pos);
        prev=pos-vec3(.025,.021*sin(q.x),.018);
        float hot=pow(seed.x,12.);
        color=mix(vec3(.28,.7,.99),vec3(1.,.62,.71),seed.y);
        color=mix(color,vec3(1.,.93,.72),pow(seed.z,5.));
        lum=(.15+1.22*hot)*(.74+.26*sin(phase*1.6+seed.z*43.));
        lum*=1.-smoothstep(.29,.447,length(pos-cameraPosition)/s);
        diameter=.013+.082*hot;
        star=step(.996,seed.x);
      #endif
      vec3 view=(viewMatrix*vec4(pos,1.)).xyz;
      float dist=length(view);
      vec3 tangent=mat3(viewMatrix)*(pos-prev);
      vec2 screen=tangent.xy+view.xy*tangent.z/max(.2,-view.z);
      axis=screen/max(.00001,length(screen));
      elongation=mix(1.+min(4.8,length(screen)*15.)*(1.-smoothstep(15.,72.,dist)),1.,star);
      float scale=pixels/max(dist,2.6);
      float pointSize=clamp((1.13+diameter*scale)*size,1.1,14.);
      float soft=smoothstep(.34,2.,dist);
      float fade=exp(-.033*fog*dist)*(1.-smoothstep(49.,69.,dist));
      float impulse=age<10.?length(wake(pos)):0.;
      tint=grade(color)*fade*soft*lum*(1.+.34*impulse);
      gl_PointSize=clamp(pointSize*(2.*elongation+star*6.),1.,86.);
      gl_Position=projectionMatrix*vec4(view,1.);
      if(view.z>-.15||lum*fade<.009)gl_Position=vec4(2.,2.,2.,1.);
    }`;
  const moteFragment=`
    uniform float glow;
    varying vec3 tint;
    varying vec2 axis;
    varying float elongation,star;
    void main(){
      vec2 p=gl_PointCoord*vec2(2.,-2.)+vec2(-1.,1.);
      float r=length(p);
      vec2 st=vec2(dot(p,axis),dot(p,vec2(-axis.y,axis.x))*elongation);
      float f=exp(-6.4*dot(st,st))+.14*glow*exp(-3.6*r*r*elongation);
      if(star>.5){
        float crossLight=sqrt(abs(p.x))+sqrt(abs(p.y));
        f=2.2*exp(-270.*r*r)+glow*(.44*exp(-5.*r)+1.6*exp(-2.7*crossLight*crossLight));
      }
      gl_FragColor=vec4(tint*f*(1.-smoothstep(.68,1.,r)),1.);
    }`;

  function create(T,scene,seed=171){
    const random=()=> (seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296;
    const group=new T.Group(), resources=new Set(), points=[];
    group.name='YuandaiCurrent';
    const atlas=noiseTable(T,random);
    resources.add(atlas);
    const uniforms={atlas:{value:atlas},world:{value:new T.Matrix4()},inverseLens:{value:new T.Matrix4()},
      phase:{value:0},flow:{value:0},pixels:{value:1},source:{value:new T.Vector3()},age:{value:10}};
    const values={...defaults};
    for(const k of Object.keys(values))if(!(k in uniforms))uniforms[k]={value:values[k]};
    function attach(obj,order){
      obj.frustumCulled=false;obj.renderOrder=order;obj.raycast=()=>{};
      resources.add(obj.material); resources.add(obj.geometry);group.add(obj);
    }
    // 覆盖视口的三角形只发射采样射线；场景里没有水面几何体。
    const screen=new T.BufferGeometry();
    screen.setAttribute('position',new T.Float32BufferAttribute([-1,-1,0,3,-1,0,-1,3,0],3));
    attach(new T.Mesh(screen,new T.ShaderMaterial({uniforms,vertexShader:rayVertex,fragmentShader:volume,
      depthWrite:false,depthTest:false})),-100);
    function scatter(count,variant){
      const river=variant==='RIVER';
      const geo=new T.BufferGeometry(), pos=new Float32Array(count*3), seeds=new Float32Array(count*4);
      for(let i=0;i<count;i++){
        pos[i*3]=random();
        // 打散分配次序，调节密度不改变原有星位。每个周期保留相同样本数。
        pos[i*3+1]=river?(i%7)-3:random();
        pos[i*3+2]=river?Math.floor(i/7)%5-2:random();
        for(let j=0;j<4;j++)seeds[i*4+j]=random();
      }
      geo.setAttribute('position',new T.BufferAttribute(pos,3));
      geo.setAttribute('seed',new T.BufferAttribute(seeds,4));
      const material=new T.ShaderMaterial({uniforms,defines:{[variant]:1},
        vertexShader:moteVertex,fragmentShader:moteFragment,depthWrite:false,transparent:true,blending:T.AdditiveBlending});
      points.push(geo);attach(new T.Points(geo,material),-70);
    }
    scatter(1134000,'RIVER');scatter(72000,'SILT');
    scatter(83000,'JET');scatter(27000,'SPRAY');
    function configure(patch){
      for(const [key,v] of Object.entries(patch)){
        if(!Object.hasOwn(defaults,key)||!Number.isFinite(v))continue;
        const min=key==='direction'||key==='warmth'?-1:key==='depth'||key==='period'?.1:0;
        values[key]=Math.max(min,Math.min(2,v));
        if(key!=='flow')uniforms[key].value=values[key];
      }
      for(const geo of points)geo.setDrawRange(0,Math.floor(geo.attributes.position.count*Math.min(1,values.density/1.5)));
    }
    function update(camera,dt,pixelHeight){
      camera.updateWorldMatrix(true,false);
      uniforms.world.value.copy(camera.matrixWorld);
      uniforms.inverseLens.value.copy(camera.projectionMatrixInverse);
      uniforms.pixels.value=pixelHeight*camera.projectionMatrix.elements[5]*.5;
      uniforms.phase.value+=dt/values.period;
      uniforms.flow.value+=dt*values.flow;
      uniforms.age.value=Math.min(10,uniforms.age.value+dt);
    }
    function disturb(position){
      if(uniforms.age.value<10)return false;
      uniforms.source.value.copy(position);uniforms.age.value=0;return true;
    }
    function dispose(){
      group.removeFromParent();for(const r of resources)r.dispose();resources.clear();
    }
    configure(defaults);scene.add(group);
    return {configure,update,disturb,dispose};
  }
  root.YuandaiTide=Object.freeze({create,defaults});
})(globalThis);
