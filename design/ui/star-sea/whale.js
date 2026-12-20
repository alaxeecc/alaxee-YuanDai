/* 原创座头鲸形态习作。沿局部 +X 游动，Y 向背，Z 为两侧。 */
(function(root){
  'use strict';
  const vertex=`
    uniform float clock;
    varying vec3 local,point;
    void main(){
      local=position;vec3 p=position;
      float tail=smoothstep(.3,8.3,-p.x);
      float effort=smoothstep(5.,12.,clock)*(1.-smoothstep(13.35,15.48,clock));
      float beat=clock*1.84+.068*pow(max(0.,clock-6.),2.);
      p.y+=tail*(.78+effort*.93)*sin(beat-tail*1.68);
      p.x+=tail*.39*cos(beat-tail*1.68);
      p.y+=abs(p.z)*smoothstep(1.5,4.,abs(p.z))*.16*sin(clock*1.6+1.6-p.z*.31);
      point=(modelMatrix*vec4(p,1.)).xyz;
      gl_Position=projectionMatrix*viewMatrix*vec4(point,1.);
    }`;
  const skin=`
    varying vec3 local,point;
    uniform float part;
    void main(){
      vec3 p=point;float level=sea(p.xz),sub=level-p.y;
      bool wet=sub>0.;bool underwater=cameraPosition.y<sea(cameraPosition.xz);
      if(wet!=underwater)discard;
      vec3 v=normalize(cameraPosition-p);
      vec3 normal=normalize(cross(dFdx(p),dFdy(p)));
      float diffuse=max(0.,dot(normal,sun));
      float rim=pow(max(0.,1.-dot(normal,v)),3.);
      float grain=fb(local.xy*6.+local.z*1.27);
      float freckles=fb(local.xz*2.3+local.y*3.11);
      float belly=1.-smoothstep(-.85,-.42,local.y+.42*normal.z*normal.z+.24*(grain-.5));
      if(part==1.)belly=smoothstep(1.65,3.3,abs(local.z))*(.76+.22*freckles);
      if(part>=2.)belly=part==2.?smoothstep(.34,.95,-normal.y):0.;
      float jaw=local.y-(.11+.064*(local.x-2.)+.087*pow(max(0.,local.x-3.9),2.));
      float mouth=smoothstep(2.62,3.6,local.x)*(1.-smoothstep(.02,.061,abs(jaw)));
      float pleats=.5+.5*cos(38.*atan(local.y,abs(local.z))+.32*local.x);
      float furrow=(1.-smoothstep(-.45,.07,jaw))*smoothstep(-1.6,.2,local.x)*pow(pleats,3.);
      vec3 color=mix(vec3(.049,.072,.108),vec3(.67,.75,.77),belly);
      color*=.74+.43*grain+.17*freckles;
      if(part==0.){
        color*=1.-.57*mouth-.37*furrow;
        float eye=length((local.xy-vec2(2.81,.065))*vec2(.7,1.));
        color=mix(color,vec3(.012,.015,.028),1.-smoothstep(.058,.095,eye));
        color+=.44*(1.-smoothstep(.005,.026,eye));
      }
      color+=.24*smoothstep(.71,.83,grain)*smoothstep(.41,.7,freckles);
      float spec=pow(max(0.,dot(reflect(-v,normal),sun)),21.);
      if(wet){
        float caustics=caustic(p)*exp(-sub*.075)*diffuse;
        color*=vec3(.39,.8,.97)*(.43+.38*diffuse+.29*exp(-sub*.14));
        float bounced=pattern(p.xz*.64+p.xy*.29)*(.2+.8*diffuse);
        color+=vec3(.19,.58,.61)*caustics+vec3(.08,.22,.24)*bounced;
        color+=vec3(.22,.55,.65)*(.14*spec+.44*rim)*(.55+diffuse);
        color=immersed(color,p);
      }else{
        color*=.56+.59*diffuse;
        color+=vec3(.48,.6,.88)*(.28*rim+.43*spec)+vec3(.038,.047,.078)*max(0.,normal.y);
        float film=pow(fb(vec2(5.*p.x+.21*p.y+3.*p.z,p.y*1.65+clock*3.5)),4.);
        color+=vec3(.53,.74,.82)*film*exp(.18*sub)*1.04;
      }
      color=mix(color,vec3(.73,.92,.99),(.64+.27*grain)*(1.-smoothstep(.02,.4,abs(sub))));
      gl_FragColor=vec4(color,1.);
    }`;
  // 鼻端、背峰和尾柄不是同一直径。纵向分段插值依次给出中线高度、厚度、宽度。
  const profile=[[-7.65,0,.05,.09],[-7.1,.03,.33,.29],[-6.2,.06,.49,.33],[-4.7,.2,.76,.52],
    [-3.3,.23,.98,.8],[-1.6,.17,1.33,1.13],[0,0,1.54,1.34],[1.85,-.065,1.57,1.42],
    [3.2,-.01,1.44,1.37],[4.6,.06,1.14,1.16],[5.6,.18,.81,.92],[6.23,.29,.49,.53],[6.48,.36,.015,.012]];
  function create(T,scene,ocean){
    const group=new T.Group(),forward=new T.Vector3(),pose={position:group.position,forward};
    const materials=[];
    const fragment=ocean.whaleSkin || root.YuandaiOcean.shared+skin;
    for(let i=0;i<4;i++)materials.push(new T.ShaderMaterial({uniforms:{...ocean.uniforms,part:{value:i}},
      vertexShader:vertex,fragmentShader:fragment,side:T.DoubleSide,extensions:{derivatives:true}}));
    function surface(part,m,k,fn){
      const positions=[],indices=[];
      for(let i=0;i<=m;i++)for(let j=0;j<=k;j++){
        positions.push(...fn(i/m,j/k*Math.PI*2));
        if(i<m&&j<k){const a=i*(k+1)+j,b=a+k+1;indices.push(a,b,b+1,a,b+1,a+1);}
      }
      const geo=new T.BufferGeometry();geo.setAttribute('position',new T.Float32BufferAttribute(positions,3));geo.setIndex(indices);
      const mesh=new T.Mesh(geo,materials[part]);mesh.frustumCulled=false;mesh.raycast=()=>{};group.add(mesh);
    }
    const spline=new T.CatmullRomCurve3(profile.map(([x,y,h])=>new T.Vector3(x,y,h)),false,'catmullrom');
    const widths=new T.CatmullRomCurve3(profile.map(([x,y,h,w])=>new T.Vector3(x,w,0)),false,'catmullrom');
    surface(0,124,88,(u,a)=>{
      const v=spline.getPoint(u),w=widths.getPoint(u).y;
      const bump=v.x>3.35&&Math.sin(a)>.18?.06*Math.pow(.5+.5*Math.cos(6.*a),9)*Math.pow(.5+.5*Math.cos(v.x*13.),3):0;
      return [v.x,v.y+v.z*Math.sin(a)+bump,w*Math.cos(a)];
    });
    for(const side of [-1,1]){
      // 长胸鳍前缘的结节、后掠的鳍尖。
      surface(1,82,18,(u,a)=>{
        const w=(.4+Math.sin(Math.PI*u)*.27)*(1.-Math.pow(u,2.7));
        const bumps=.1*Math.cos(49.*u)*Math.sin(u*Math.PI)*Math.max(0,Math.cos(a));
        return [1.81-2.86*u-1.07*u*u+(w+bumps)*Math.cos(a),-.31-1.72*u+.47*Math.sin(5.35*u)+.33*w*Math.sin(a),side*(.88+3.65*u)];
      });
      // 横向尾叶，中央留缺口。
      surface(2,55,14,(u,a)=>{
        const w=(.4+.47*Math.sin(Math.PI*Math.pow(u,.77)))*(1.-Math.pow(u,3.));
        return [-7.14-1.45*Math.pow(u,1.33)-.46*Math.sin(Math.PI*u)+w*Math.cos(a),.14*w*Math.sin(a)+.45*u*u,side*2.77*u];
      });
    }
    surface(3,28,14,(u,a)=>[-3.12-.72*u+.66*(1-u)*Math.cos(a),.98+.85*u,.2*(1-u)*Math.sin(a)]);
    group.name='HumpbackStudy';scene.add(group);
    // 时间、质心、仰角和绕体轴滚转。破水前起转，入水后胸鳍与尾叶才跟上。
    const keys=[
      [0,-22,-22,-8,.02,-.12],[4,-14,-21,-3,.045,.09],[7,-9,-20,0,.12,.14],
      [10,-5.6,-16,0,.59,.26],[12,-3.6,-10.9,0,.92,.46],[13.6,-2,-5.1,0,1.06,.78],
      [14.55,-.6,.1,0,1.14,1.15],[15.27,1.1,2.98,0,.95,1.62],[15.68,2.32,2.33,0,.62,2.04],
      [16.42,4.2,-.52,0,.015,2.52],[17.28,6.4,-4.7,0,-.38,2.98],[19.5,11.5,-10.2,-1,-.48,3.43],
      [23,22,-14,-6,-.28,5.48],[28,41,-17,-15,-.16,6.25]
    ];
    function update(t,visible=true){
      group.visible=visible;if(!visible)return null;
      let i=0;while(i<keys.length-2&&t>keys[i+1][0])i++;
      const a=keys[Math.max(i-1,0)],b=keys[i],c=keys[i+1],d=keys[Math.min(i+2,keys.length-1)];
      const dt=c[0]-b[0],s=Math.min(1,Math.max(0,(t-b[0])/dt));
      const at=k=>b[k]+(c[k]-b[k])*s*s*(3-2*s)+dt*s*(1-s)*((1-s)*(c[k]-a[k])/(c[0]-a[0])-s*(d[k]-b[k])/(d[0]-b[0]));
      group.position.set(at(1),at(2),at(3));
      group.rotation.set(at(5),-.22+.45*T.MathUtils.smoothstep(t,6,21),at(4),'YZX');
      forward.set(1,0,0).applyQuaternion(group.quaternion);return pose;
    }
    function dispose(){if(!group.children.length)return;group.removeFromParent();group.children.forEach(m=>m.geometry.dispose());group.clear();materials.forEach(m=>m.dispose());}
    return {update,dispose};
  }
  root.YuandaiWhale=Object.freeze({create});
})(globalThis);
