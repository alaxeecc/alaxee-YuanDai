// A deliberately room-independent lighting proof: no photos, UV masks or lamp positions.
// Art is original. Sunrise/sunset are relative screen directions, not a solar prediction.
window.RidgeLight=`
float ridge(float x,float layer){
  float h=.513-.052*layer;
  float j=x+.883*layer;
  float a=.099*sin(3.41*j+layer*1.95)+.064*cos(j*5.5+.762*layer)+.041*sin(j*8.73);
  float rock=.124*noise(vec2(j*7.,layer))+.051*noise(vec2(j*18.,layer))+.017*noise(vec2(j*55.,layer))+.008*noise(vec2(j*181.,layer));
  return h+a+rock-.051;
}
float drizzle(vec2 uv,float k){
  vec2 p=(uv+vec2(.161*uv.y,0.))*vec2(378.,7.)*k;
  float z=hash(vec2(floor(p.x),k)); p.y+=clock*(2.92+z*1.06)+z*8.;
  vec2 q=fract(p)-.5;
  return smoothstep(.44,.86,hash(floor(p)))*exp(-abs(q.x)*12.)*(1.-smoothstep(.017,.28,abs(q.y)));
}
void main(){
  vec2 p=vec2((uv0.x-.63)*aspect,uv0.y);
  float a=air.x,rain=air.y,fog=air.z,sun=air.w;
  vec3 zenith=period(vec3(.295,.352,.66),vec3(.111,.463,.773),vec3(.37,.201,.487),vec3(.038,.041,.131));
  vec3 band=period(vec3(1.,.72,.703),vec3(.827,.944,.982),vec3(1.,.467,.286),vec3(.394,.279,.482));
  vec3 low=period(vec3(1.,.874,.741),vec3(.936,.953,.916),vec3(.995,.708,.424),vec3(.593,.418,.632));
  vec3 distant=period(vec3(.385,.268,.459),vec3(.214,.454,.593),vec3(.488,.195,.32),vec3(.129,.099,.254));
  vec3 closeColor=period(vec3(.114,.153,.276),vec3(.047,.209,.274),vec3(.123,.058,.174),vec3(.028,.021,.085));
  // A sunset and a moonrise are two light sources, never one disc sliding backwards.
  float daylight=max(.0001,1.-season.w);
  vec2 sunPos=vec2(dot(season.xyz,vec3(-.133,.043,.275))*aspect,dot(season.xyz,vec3(.643,.895,.545)))/daylight;
  vec2 moonPos=vec2(.20*aspect,.767);
  float dist=length(p-sunPos),moonDist=length(p-moonPos);
  vec3 pale=period(vec3(.754,.76,.841),vec3(.789,.84,.887),vec3(.678,.556,.628),vec3(.242,.254,.381));
  float overcast=min(1.,a*.88+fog*.47);
  vec3 sky=mix(zenith,band,1.-smoothstep(.474,1.118,p.y));
  sky=mix(sky,low,1.-smoothstep(.31,.58,p.y));
  float cloud1=vapor(p*vec2(1.65,7.1)+vec2(-.024*clock,30.5));
  float streak=vapor(p*vec2(3.4,30.)+vec2(-.031*clock,cloud1*1.36));
  float bank=smoothstep(.483,.804,cloud1*.73+.48*streak-.06+.203*a);
  vec3 sunColor=period(vec3(1.,.612,.348),vec3(.95,.94,.73),vec3(1.,.416,.119),vec3(.509,.47,.947));
  sky=mix(sky,sky*.66+pale*.18,overcast*.91);
  sky=mix(sky,pale*.84,unknown*.74);
  sunColor*=1.-season.w;
  sky+=sunColor*(.39*exp(-dist*4.)+.75*exp(-dist*22.))*sun;
  sky+=vec3(.46,.44,.81)*season.w*sun*(.65*exp(-moonDist*6.)+.94*exp(-moonDist*20.));
  float disc=(1.-smoothstep(.045,.047,dist))*(1.-season.w);
  float crescent=(1.-smoothstep(.045,.047,moonDist))*smoothstep(.04,.041,length(p-moonPos-vec2(.016,.012)));
  sky=mix(sky,vec3(1.,.964,.87),(disc+season.w*crescent)*sun);
  vec2 pts=p*vec2(193.,195.);float z=hash(floor(pts));
  sky+=season.w*sun*step(.982,z)*exp(-d2(fract(pts)-.5)*21.)*(.51+.19*sin(z*4028.+clock*1.6));
  vec3 clouds=mix(sky*.63+low*.38,zenith*.54+pale*.39,overcast);
  clouds+=sunColor*.19*sun;
  sky=mix(sky,clouds,bank*min(1.,.61+a));
  sky+=sunColor*.142*sun*streak*exp(-dist*3.);
  vec3 c=sky;
  float last=0.;
  for(int i=0;i<7;i++){
    float j=float(i), depth=j/6.;
    float y=ridge(p.x,j), h=y-p.y;
    float alpha=smoothstep(-.001,.001,h);
    float edge=exp(-abs(h)*33.);
    float spurs=noise(vec2((p.x+p.y*.39)*43.,j))*noise(vec2(p.x*165.,p.y*26.+j));
    vec3 base=mix(distant,closeColor,depth);
    base=mix(base,band,.47*(1.-depth));
    base+=sunColor*sun*(.066+spurs*.22)*edge*(1.-depth*.43);
    float valley=smoothstep(.01,.215,h)*(.28+.66*vapor(vec2(p.x*3.-clock*.014,j+p.y*18.)));
    base=mix(base,low,valley*(.7-.63*depth));
    base+=sunColor*sun*exp(-dist*5.)*max(0.,.7-depth);
    c=mix(c,base,alpha);last=mix(last,.37+.63*depth,alpha);
  }
  float visibility=fog*(.97-.76*pow(last,3.))+.14*a*(1.-last);
  c=mix(c,pale,clamp(visibility,0.,.94));
  c=mix(c,c.bgr*vec3(.69,.87,1.1)+vec3(.019,.053,.088),rain*.51);
  c+=rain*(drizzle(p,.69)*.17+drizzle(p,1.23)*.116);
  c*=1.-.18*smoothstep(.38,.77,length(uv0-.5));
  gl_FragColor=vec4(c+grain(),1.);
}`;
