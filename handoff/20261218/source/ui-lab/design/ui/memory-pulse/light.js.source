// All passes use the same local clock. Coordinates are world units, not screen paths.
(() => {
  const noise=`
  float hash(vec2 p){vec3 p3=fract(p.xyx*vec3(.1031,.103,.0973));p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
  float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
    return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);}
  float fog(vec2 p){float s=0.,w=.51; for(int k=0;k<5;k++){s+=w*n(p);p=mat2(1.72,1.23,-1.23,1.72)*p+39.;w*=.49;}return s;}`;
  const veil=`
  varying vec2 coord;
  uniform float clock,live;
  uniform vec2 shift;
  uniform float ratio;
  ${noise}
  void main(){
    vec2 p=coord*vec2(ratio,1.);float time=clock*.024;
    vec2 u=p*.97+vec2(-.5,1.5)+shift;
    float mist=fog(u+vec2(.1*time,-.31*time));
    float vein=fog(u*1.35+vec2(mist*2.6,.17*time));
    float trail=exp(-2.3*abs(p.y-.32*p.x+.9*mist-.25*vein-.39));
    float detail=fog(1.88*u-vec2(.1*time,2.*vein));
    float filament=(.58*mist+.95*vein+detail*.52)*trail;
    float glow=pow(max(filament-.27,0.),1.45);
    vec3 vapour=mix(vec3(.29,.074,.15),vec3(.076,.103,.29),smoothstep(.2,1.36,p.x-p.y*.62+vein*.84));
    vec3 base=vec3(.069,.04,.104)+vec3(.044,.023,.063)*mist;
    base+=live*(vapour*glow*.78+vec3(.105,.029,.063)*pow(detail,2.)*trail);
    base*=1.-.36*smoothstep(.55,1.95,length(p));
    gl_FragColor=vec4(base+(hash(gl_FragCoord.xy)-.5)*.009,1.);
  }`;
  const common=`
  attribute vec4 shape,link;
  uniform float clock,open,ratio,height;
  uniform vec2 origin;
  uniform vec4 travel[32];
  uniform vec4 ages,strengths,atmosphere;
  varying vec3 color;
  varying float pulse,brightness,blur;
  float sat(float x){return clamp(x,0.,1.);}
  vec3 bend(vec3 p,float time){
    return p+vec3(.18*sin(.58*time+p.y*.56+p.x*.43)+.18*cos(.4*time-p.z*.5+p.y*.25),
      .22*sin(.44*time-.45*p.x+.41*p.z)+.115*cos(.77*time+p.x*.66+p.y*.37),
      .22*sin(.48*time-.4*p.y+.36*p.x));
  }
  float response(){
    vec4 a=travel[int(link.x)],b=travel[int(link.y)];
    vec4 t=min(a+shape.w*link.z,b+(1.-shape.w)*link.z);
    vec4 phase=ages-t;
    vec4 flash=exp(-phase*phase*56.);
    vec4 after=exp(-abs(phase-.13)*4.3)*smoothstep(vec4(-.09),vec4(.15),phase);
    float x=dot((flash+after*.51)*exp(-t*.69),strengths);
    return x/(1.+.71*x);
  }
  vec4 place(vec3 p){
    float q=smoothstep(0.,1.,sat(open*1.22-.21*link.w));
    p.xy*=1.+.014*sin(clock*1.745+position.x*.18);
    vec4 view=modelViewMatrix*vec4(p,1.);
    float dz=abs(view.z+12.6);
    blur=smoothstep(1.42,6.7,dz);
    float farShade=mix(1.,.20,smoothstep(1.5,12.,dz));
    float glow=.48+.48*sin(p.y*.87-p.x*.32+clock*.62+link.w*2.);
    float cool=smoothstep(-.25,1.12,sin(.46*p.x-.62*p.y-.27*p.z+glow*.23));
    float warm=smoothstep(.33,1.1,cos(.6*p.y+.55*p.x+1.1*p.z));
    color=mix(vec3(1.,.43,.64),vec3(.59,.54,1.),cool);
    color=mix(color,vec3(1.,.682,.421),warm*.78);
    pulse=response();
    color=mix(color,vec3(1.,.79,.66),sat(.67*pulse));
    // Fade in after spreading: thousands of bodies must not coincide as one white flash.
    float farDepth=smoothstep(13.,22.,-view.z);
    float haze=atmosphere.z*farDepth;
    blur=mix(blur,1.,haze*.8);
    brightness=farShade*q*q*smoothstep(.55,3.7,-view.z)*(1.-haze*.87);
    // Rain is an intermittent bead travelling along strands. Node positions,
    // projected picking, synaptic delay and the user's selected ID stay unchanged.
    if(atmosphere.y>0. && link.x!=link.y){
      float along=mix(shape.w,1.-shape.w,step(.5,fract(link.x*.731+link.y*.41)));
      float phase=fract(along-clock*(.23+.085*link.w)+link.x*.78+link.y*.39);
      float bead=exp(-abs(phase-.5)*51.);
      brightness*=1.+2.7*atmosphere.y*bead;
      color=mix(color,vec3(.64,.92,1.),atmosphere.y*(.28+.57*bead));
    }
    vec4 clip=projectionMatrix*view;
    vec2 dest=clip.xy/clip.w,delta=dest-origin;
    vec2 arc=vec2(-delta.y/ratio,delta.x*ratio)*(.16+.17*link.w);
    clip.xy=(mix(origin,dest,q)+arc*sin(3.14159265*q))*clip.w;
    return clip;
  }`;
  const filament=`${common}
  attribute vec3 tangent;
  varying float across,ratioW;
  void main(){
    float t=clock;
    vec3 p=bend(position,t);
    vec4 clip=place(p);
    vec3 tv=mat3(modelViewMatrix)*(bend(position+tangent*.08,t)-p);
    vec2 normal=normalize(vec2(-tv.y,tv.x)+.000001);
    float px=height*.5*projectionMatrix[1][1]/max(.25,clip.w);
    float width=shape.y*px*(1.+.77*pulse)*smoothstep(0.,.78,open);
    float soft=1.2+blur*blur*px*.13;
    float w=sqrt(width*width+soft*soft);
    across=shape.x;
    ratioW=width/w;
    clip.xy+=normal*vec2(1./ratio,1.)*w*2.*clip.w/height*across;
    gl_Position=clip;
    float trace=.72+.28*sin(8.*shape.w+clock*.67+link.x*.58);
    // Preserve the warm star silhouette where the many filaments share an end.
    float edge=min(shape.w,1.-shape.w)*link.z;
    float join=mix(.38,1.,smoothstep(.0,.11,edge));
    brightness*=shape.z*trace*ratioW*join*(.39+.94*pulse);
  }`;
  const lineFrag=`varying vec3 color;varying float across,brightness;
  void main(){float r=abs(across);gl_FragColor=vec4(color*brightness*pow(1.-r,1.62),1.);}`;
  const star=`${common}
  varying float kind,twinkle,seed,core;
  void main(){
    vec3 p=bend(position,clock);
    vec4 clip=place(p);
    gl_Position=clip;
    float px=height*.5*projectionMatrix[1][1]/max(.25,clip.w);
    kind=shape.x;seed=link.w;
    twinkle=.5+.5*sin(clock*(1.27+.5*seed)+p.y*.83+p.x+.7*seed);
    float big=step(1.5,kind), size=shape.y*px;
    size*=mix(1.,4.8,big)*(.86+.26*twinkle+min(.94,pulse)*.25);
    float minSize=1.18+blur*blur*px*.14;
    float diameter=max(size,minSize);
    gl_PointSize=clamp(diameter*mix(3.7,1.,big),1.,1000.);
    brightness*=shape.z*mix(.77*size/diameter,.98,big);
    core=shape.y;
  }`;
  const sparkFrag=`
  varying vec3 color;
  varying float kind,twinkle,brightness,blur,pulse,seed,core;
  uniform float clock;
  float star(vec2 p,float b){p=abs(p);float d=pow(sqrt(p.x)+sqrt(p.y),2.);return 1.-smoothstep(.83-b,1.+b,d);}
  void main(){
    vec2 p=(gl_PointCoord-.5)*2.;float r=length(p);
    if(r>=1.)discard;
    vec3 c=vec3(0.);
    float soft=blur*blur;
    if(kind<1.5){
      float k=.52+twinkle*.41;
      float disc=exp(-r*r*18.)+.15*exp(-r*r*4.);
      if(kind>.5)disc+=star(p*1.42,.14)*(1.-blur);
      c=(color+vec3(.16))*disc*(k+1.22*pulse)*.86;
    }else{
      float beat=twinkle*.44+.65;
      float amp=beat+min(1.7,pulse)*1.3;
      float falloff=exp(-r*4.7)*(1.-r);
      float h=exp(-r*15.5);
      float streak=exp(-abs(p.y)*(.0+340./(1.+soft*15.)))*exp(-abs(p.x)*7.);
      vec3 pearl=mix(color,vec3(1.,.9,.86),.68);
      c+=color*color*(falloff*.42+h*.47)*amp;
      c+=pearl*streak*(.48+amp*.31);
      float a=atan(p.y,p.x);
      float wave=sin(5.*a+7.*r-clock*.52+seed*35.)+.66*sin(a*11.-4.*r+clock*.5);
      float flame=exp(-r*(19.+wave*4.5));
      c+=color*flame*amp*(.9-soft*.42);
      float rr=.119+amp*.029;
      c+=pearl*star(p*vec2(1.08,.895)/rr,.07+soft*1.02)*(.92+amp*.44)*(1.-soft*.84);
      c+=pearl*exp(-r*r*max(40.,700.-soft*620.))*(1.3+amp*.71);
      c*=1.-.55*soft;
    }
    gl_FragColor=vec4(c*brightness,1.);
  }`;
  window.YuandaiPulseLight={veil,filament,lineFrag,star,sparkFrag};
})();
