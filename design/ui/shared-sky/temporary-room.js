// Temporary living-room adapter. The UV coordinates and lamp positions belong only here.
window.SampleRoom=`
    uniform sampler2D early,noon,late,night,matte;
    vec3 plate(vec2 p){return period(texture2D(early,p).rgb,texture2D(noon,p).rgb,texture2D(late,p).rgb,texture2D(night,p).rgb);}
    // Refraction, white rim, shadow and a thin wet trail in window coordinates.
    vec4 drops(vec2 p, float density,float movement,float phase){
      vec2 u=p*vec2(density,density*.56);
      float rid=hash(vec2(floor(u.x),phase));
      float slip=clock*(.14+.32*rid)+rid*31.;
      u.y+=movement*(slip+.095*sin(slip*6.28));
      vec2 id=floor(u), q=fract(u)-.5;float seed=hash(id+phase);
      q-=vec2(hash(id+3.12)-.5,hash(id+1.35)-.5)*.66;
      q.x+=movement*(.02*sin(6.*q.y+seed*6.)+.014*sin(20.*p.y+seed));
      float radius=(.018+.051*seed*seed)*(1.+.44*movement);
      vec2 v=q/vec2(radius,radius*(1.14+movement*.38));
      float r=length(v);float inside=1.-smoothstep(.65,1.,r);
      float rim=exp(-abs(r-.79)*7.);
      float spec=spot(v,vec2(.21,-.46),vec2(.34,.21))+.24*rim;
      float dark=spot(v,vec2(-.22,.28),vec2(.61,.51));
      float tail=movement*exp(-abs(q.x)*115.)*smoothstep(.03,.09,q.y)*(1.-smoothstep(.08,.31,q.y));
      return vec4(v*inside*.012, .50*spec+.16*tail,.21*dark);
    }
    float rain(vec2 p,float k){
      p.x+=.113*p.y;p*=vec2(225.,4.9)*k;float a=hash(vec2(floor(p.x),k));
      p.y+=clock*(2.15+a*.82)+a*9.;vec2 q=fract(p)-.5;
      return smoothstep(.47,.95,hash(floor(p)))*(1.-smoothstep(0.,.11,abs(q.x)))*(1.-smoothstep(0.,.17,abs(q.y)));
    }
    void main(){
      float imageAspect=1.7777778;
      vec2 scale=min(vec2(aspect/imageAspect,imageAspect/aspect),vec2(1.));
      vec2 p=(uv0-.5)*scale+vec2(.5+.136*(1.-scale.x),.5);
      vec3 mask=texture2D(matte,p).rgb;
      float windowLight=mask.x;
      vec4 water=vec4(0.);
      if(wet>.001&&windowLight>.005){
        water=(drops(p,38.,0.,5.)+drops(p,68.,0.,3.)+drops(p,24.,1.,8.))*wet*windowLight;
      }
      vec2 q=clamp(p+water.xy,vec2(.001),vec2(.999));
      vec3 base=plate(q);
      float cover=air.x,precip=air.y,haze=air.z,sun=air.w;
      float clouds=cloud(p);
      float shadow=smoothstep(.24,.76,clouds);
      float beam=sun*(1.-.68*cover*shadow);
      float diffuse=clamp(cover*.64+precip*.13+haze*.26,0.,1.);
      float luma=dot(base,vec3(.245,.67,.085));
      vec3 outLight=period(vec3(.83,.798,.84),vec3(.765,.844,.905),vec3(.641,.51,.611),vec3(.215,.218,.335));
      vec3 soft=mix(outLight,vec3(.384,.475,.596),precip*.73);
      soft=mix(soft,outLight*.8+vec3(.07),haze*.86);
      float cold=precip*.58+haze*.11;
      vec3 room=mix(base,vec3(luma)*vec3(.895,.99,1.09),min(.68,cover*.32+cold*.59));
      room*=1.-.162*cover-.18*precip-.064*shadow*cover;
      // Under cloud, the exterior loses contrast before objects in the room do.
      vec3 outside=mix(base,vec3(luma)*vec3(.916,.98,1.08),diffuse*.79);
      outside*=1.-.14*cover-.21*precip;
      float mist=clamp(.48*haze+.36*haze*haze+.18*cover+.08*precip+.055*unknown,0.,.94);
      mist*=mix(.82,1.,smoothstep(.15,.53,p.y));
      if(mist>.14&&windowLight>.001){
        vec2 delta=vec2(.0019,.003)*mist;
        vec3 blurred=(plate(q+delta)+plate(q-delta)+plate(q+vec2(-delta.x,delta.y))+plate(q+vec2(delta.x,-delta.y)))*.25;
        outside=mix(outside,blurred*(1.-.23*precip),mist*.72);
      }
      outside=mix(outside,soft,mist);
      float top=smoothstep(.53,.85,p.y);
      float cloudBank=smoothstep(.3,.79,cloud(vec2(p.x*2.5,p.y*1.42)));
      outside+=cover*top*cloudBank*(1.-haze)*mix(.16,.035,season.w);
      outside-=cover*top*shadow*.055;
      vec3 c=mix(room,outside,windowLight);
      // Wall, sofa and rug masks are registered to the photo, never the viewport.
      float slant=spot(p,vec2(.237,.48),vec2(.33,.19));
      c+=beam*mask.y*season.x*vec3(.329,.164,.05)*(.83+.25*slant);
      c+=beam*mask.z*season.y*vec3(.165,.168,.129);
      c+=beam*season.x*spot(p,vec2(.491,.64),vec2(.147,.19))*vec3(.195,.121,.063);
      c+=beam*season.z*spot(p,vec2(.751,.628),vec2(.187,.206))*vec3(.18,.081,.025);
      float lamp=dot(season,vec4(.073,.0,.49,.88))+.39*precip+.14*cover;
      c+=lamp*spot(p,vec2(.371,.595),vec2(.082,.154))*vec3(.185,.092,.018);
      c+=lamp*spot(p,vec2(.386,.596),vec2(.012,.022))*vec3(.31,.204,.111);
      c+=lamp*spot(p,vec2(.482,.242),vec2(.031,.061))*vec3(.27,.125,.031);
      if(windowLight>.001&&precip>.001)c+=windowLight*precip*(.245*rain(p,1.)+.155*rain(p,1.38));
      c+=water.z-water.w;
      c*=1.-.14*smoothstep(.33,.78,length(uv0-.5));
      gl_FragColor=vec4(c+grain(),1.);
    }`;
