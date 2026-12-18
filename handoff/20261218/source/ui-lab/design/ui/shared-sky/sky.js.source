// One clock for the room, glass and memory. These are art-direction anchors,
// not a weather API, a geolocation estimate or a proposed automatic timetable.
(() => {
  'use strict';
  const dawnNames = ['晨曦','清晨','破晓','晓光'];
  const names=[dawnNames[0],'白昼','黄昏','守夜'];
  const skies=['晴','多云','雨','雾','未知'];
  // Overcast fraction, precipitation, suspended mist, direct light, uncertainty.
  const profiles=[[0,0,0,1,0],[.7,0,.08,.28,0],[1,1,.35,0,0],[.56,0,1,0,0],[.57,0,.2,0,1]];
  const smooth=t=>t*t*(3-2*t);
  const once=()=>({period:[1,0,0,0],weather:[...profiles[0]],time:0,wet:0});
  function create(){
    const state=once();
    let from=once(),elapsed=2,period=0,weather=0;
    function select(p,w,instant=false){
      if(!names[p] || !profiles[w])throw new RangeError('Unknown lighting preset');
      period=p;weather=w;elapsed=instant?2:0;
      from={period:[...state.period],weather:[...state.weather]};
      if(instant){state.wet=profiles[weather][1];advance(0);}
    }
    function advance(dt){
      state.time+=dt;elapsed+=dt;
      const q=smooth(Math.min(1,elapsed/1.12));
      state.period.forEach((_,i)=>state.period[i]=from.period[i]*(1-q)+q*Number(i===period));
      state.weather.forEach((_,i)=>state.weather[i]=from.weather[i]*(1-q)+q*profiles[weather][i]);
      const rain=state.weather[1];
      state.wet=weather===4?Math.min(state.wet,1-q):Math.max(rain,state.wet-dt*.19);
      return state;
    }
    return {state,select,advance,get moving(){return elapsed<1.12||state.wet>state.weather[1];}};
  }
  window.SharedSky={create,names,skies,dawnNames};
})();
