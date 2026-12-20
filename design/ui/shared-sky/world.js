// Room and star-field compositing passes. All time-of-day and weather values
// are interpolated by the host, even while it is between the two views.
(() => {
  const common=`
    varying vec2 uv0;
    uniform vec4 season,air;
    uniform float clock,wet,unknown,aspect;
    uniform sampler2D memory;
    float hash(vec2 p){vec3 h=fract(p.xyx*vec3(.1031,.103,.0973));h+=dot(h,h.yzx+33.33);return fract((h.x+h.y)*h.z);}
    float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
      return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);}
    float vapor(vec2 p){float s=0.,w=.55;for(int i=0;i<4;i++){s+=noise(p)*w;p=mat2(1.55,1.37,-1.37,1.55)*p+31.;w*=.48;}return s;}
    float d2(vec2 v){return dot(v,v);}
    float spot(vec2 p,vec2 o,vec2 r){return exp(-d2((p-o)/r));}
    vec3 period(vec3 a,vec3 b,vec3 c,vec3 d){return season.x*a+season.y*b+season.z*c+season.w*d;}
    float cloud(vec2 p){return vapor(p*vec2(2.8,5.9)+vec2(-clock*.035,clock*.002));}
    float grain(){return (hash(gl_FragCoord.xy)-.5)/185.;}
  `;
  const stars=common+`
    uniform vec2 entry;
    uniform float unfold;
    uniform sampler2D ground;
    void main(){
      vec3 star=texture2D(memory,uv0).rgb;
      vec2 p=uv0; float a=air.x, rain=air.y, mist=air.z, sun=air.w;
      float m=season.x,d=season.y,e=season.z,k=season.w;
      float grainLight=cloud(p), cloudiness=smoothstep(.25,.76,grainLight);
      vec3 sky=period(vec3(.275,.215,.42),vec3(.125,.258,.478),vec3(.205,.085,.235),vec3(.005,.001,.009));
      vec3 horizon=period(vec3(.882,.563,.61),vec3(.401,.653,.819),vec3(.90,.353,.257),vec3(.055,.015,.056));
      float direction=m*spot(p,vec2(.126,.54),vec2(.59,.31))
        +d*spot(p,vec2(.58,1.06),vec2(.75,.71))+e*spot(p,vec2(.862,.274),vec2(.68,.24));
      float slant=p.x-.43*p.y+.013*clock;
      float ray=pow(noise(vec2(slant*17.,.34)),2.)*.43+noise(vec2(slant*4.,3.))*.57;
      float atm=(.65+.16*grainLight+ray*.39)*(.41+.59*sun)*direction;
      vec3 floorLight=mix(sky,horizon,atm);
      floorLight+=sun*vec3(.22,.146,.112)*(m*spot(p,vec2(.07,.49),vec2(.25,.28))+e*spot(p,vec2(.92,.25),vec2(.37,.13)));
      floorLight+=vec3(.15,.23,.24)*sun*d*ray*smoothstep(.18,1.,p.y);
      float level=dot(floorLight,vec3(.27,.6,.13));
      floorLight=mix(floorLight,vec3(.56,.81,1.17)*level+.03,a*.51+rain*.38);
      floorLight+=vec3(.10,.145,.18)*a*(cloudiness-.41);
      floorLight+=vec3(.18,.169,.201)*mist*(.52+.48*grainLight);
      vec3 color=mix(star,star*vec3(.91,1.13,1.24),d*.67+rain*.28);
      color=mix(color,star*vec3(1.221,.88,.69),e*.73);
      vec3 c=floorLight+color*(1.-floorLight*.72);
      c+=vec3(.02,.04,.055)*rain*cloudiness;
      c*=1.-.23*smoothstep(.29,.77,length(uv0-.5))*(1.-k);
      if(unfold<1.){
        float radius=(1.-(1.-unfold)*(1.-unfold))*length(vec2(aspect,1.));
        float reach=length((uv0-entry)*vec2(aspect,1.));
        float feather=.062+.38*sin(unfold*3.14159);
        c=mix(texture2D(ground,uv0).rgb,c,1.-smoothstep(radius,radius+feather,reach));
      }
      gl_FragColor=vec4(c+grain(),1.);
    }`;
  function create(T,renderer,textures){
    const scene=new T.Scene(), camera=new T.Camera(), plane=new T.PlaneGeometry(2,2);
    const rt=new T.WebGLRenderTarget(1,1,{depthBuffer:false,stencilBuffer:false});
    const ground=rt.clone();
    const uniforms={clock:{value:0},wet:{value:0},aspect:{value:1},unknown:{value:0},
      memory:{value:rt.texture},ground:{value:ground.texture},entry:{value:new T.Vector2()},unfold:{value:0},
      season:{value:new T.Vector4()},air:{value:new T.Vector4()}};
    ['early','noon','late','night','matte'].forEach((k,i)=>{uniforms[k]={value:textures[i]};});
    const mat=fragmentShader=>new T.ShaderMaterial({uniforms,depthTest:false,depthWrite:false,fragmentShader,
      vertexShader:'varying vec2 uv0;void main(){uv0=uv;gl_Position=vec4(position.xy,0.,1.);}'});
    const temporary=textures.length===5 && window.SampleRoom ? mat(common+SampleRoom) : null;
    const surfaces=[temporary,mat(common+RidgeLight),mat(stars)],mesh=new T.Mesh(plane,surfaces[1]);
    mesh.frustumCulled=false;scene.add(mesh);
    function render(state,background,unfold,origin,drawPulse){
      const {width,height}=renderer.domElement;
      uniforms.season.value.fromArray(state.period);uniforms.air.value.fromArray(state.weather);
      uniforms.wet.value=state.wet;uniforms.aspect.value=width/height;uniforms.clock.value=state.time;
      uniforms.unknown.value=state.weather[4];uniforms.unfold.value=unfold;
      uniforms.entry.value.copy(origin).multiplyScalar(.5).addScalar(.5);
      if(unfold<1){
        if(unfold>0){ground.setSize(width,height);renderer.setRenderTarget(ground);}
        mesh.material=surfaces[background]||surfaces[1];renderer.render(scene,camera);
      }
      if(unfold>0){
        rt.setSize(width,height);renderer.setRenderTarget(rt);drawPulse();renderer.setRenderTarget(null);
        mesh.material=surfaces[2];renderer.render(scene,camera);
      }
    }
    function dispose(){rt.dispose();ground.dispose();plane.dispose();surfaces.forEach(m=>m?.dispose());}
    return {render,dispose};
  }
  window.WindowLight={create};
})();
