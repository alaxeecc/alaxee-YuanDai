// The field only receives positions, opaque IDs and presentation links. It never reads text.
(function (root) {
  'use strict';
  function build(T, points, links) {
    const V=T.Vector3, radii=points.map(p=>p.r), nodes=points.map(p=>new V(...p.xyz));
    if (points.length>32) throw new RangeError('Use a local field of at most 32 lights');
    const byId=new Map(points.map((p,i)=>[p.id,i]));
    const cost=points.map((_,i)=>points.map((_,j)=>i===j?0:900));
    const fibers={position:[],tangent:[],shape:[],link:[],index:[]};
    const grains={position:[],shape:[],link:[]};
    let seed=713;
    const random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
    const sym=()=>random()*2-1;
    const rv=(s=1)=>new V(sym(),sym(),sym()).multiplyScalar(s);
    function reseed(id){seed=713;for(const c of id)seed=(Math.imul(31,seed)+c.codePointAt(0))>>>0;}
    const bell=x=>Math.pow(Math.max(0,Math.sin(Math.PI*x)),.67);
    function grain(p,kind,r,energy,t,a,b,d) {
      grains.position.push(p.x,p.y,p.z);grains.shape.push(kind,r,energy,t);grains.link.push(a,b,d,random());
    }
    // Sample the spine once. Neighbouring filaments follow it; independent offsets
    // vanish at the synapse. All branches share their parent pulse's travel time.
    function fiber(line,width,power,a,b,d,from=0,to=1,tip=false){
      const base=fibers.position.length/3, tag=random();
      for(let i=0;i<line.length;i++){
        const t=i/(line.length-1), p=line[i];
        const v=new V().subVectors(line[Math.min(i+1,line.length-1)],line[Math.max(0,i-1)]).normalize();
        const stem=width*(.72+.2*Math.sin(21*t+32*tag)+.11*Math.sin(8*t+14*tag));
        const start=Math.exp(-t*d*12), end=Math.exp(-(1-t)*d*12);
        const w=stem*(1+start*5*radii[a]+(tip?0:end*5*radii[b]));
        for(const side of [-1,1]){
          fibers.position.push(p.x,p.y,p.z);fibers.tangent.push(v.x,v.y,v.z);
          fibers.shape.push(side,w,power*(tip?1-t*t:1),from+(to-from)*t);
          fibers.link.push(a,b,d,tag);
        }
        const j=base+i*2;
        if(i)fibers.index.push(j-2,j-1,j,j-1,j+1,j);
      }
    }
    function path(x,y,n,amplitude,bend){
      const h0=rv(amplitude*.51),h1=rv(amplitude*.43),k=rv(amplitude*.13),tr=rv(amplitude*.064);
      const arc=bend||rv(amplitude), line=[];
      for(let i=0;i<=n;i++){
        const t=i/n, u=bell(t), v=x.clone().lerp(y,t);
        v.addScaledVector(arc,Math.sin(Math.PI*t)).addScaledVector(h0,u*Math.sin(5.3*t))
          .addScaledVector(h1,u*Math.sin(t*8.51)).addScaledVector(k,u*Math.sin(t*15.73))
          .addScaledVector(tr,u*Math.sin(t*34.5));
        line.push(i===0?x:i===n?y:v);
      }
      return line;
    }
    function fray(line,scale,a,b,d,t0,t1,depth){
      const j=Math.floor((.08+.78*random())*(line.length-1)), start=line[j];
      const dir=line[Math.min(line.length-1,j+2)].clone().sub(start).normalize();
      const end=start.clone().addScaledVector(dir,(.45+random())*scale).add(rv(scale));
      const sub=path(start,end,depth===1?10:17,scale*.24);
      const ratio=j/(line.length-1), at=t0+(t1-t0)*ratio, reach=Math.min(1,at+scale*.077/d);
      fiber(sub,.007*depth,.24+.2*random(),a,b,d,at,reach,true);
      if(random()<.7)grain(sub[Math.floor(random()*(sub.length-1))],0,.025+random()*.052,.62,at,a,b,d);
      if(depth>1)for(let k=0;k<2;k++)fray(sub,scale*.45,a,b,d,at,reach,depth-1);
    }
    for(let i=0;i<nodes.length;i++){
      const p=nodes[i], r=radii[i];reseed(points[i].id);
      grain(p,2,r,1,0,i,i,0);
      // Tiny points cling to each junction. Nothing falls through the field.
      for(let j=0;j<215;j++){
        const q=p.clone().add(rv((.06+random()**2*1.68)*r));
        grain(q,0,.011+random()**4*.041,.25+random()*.62,0,i,i,0);
      }
      for(let j=0;j<8;j++){
        const end=p.clone().add(rv(r*(1.55+random()*1.9)));
        const twig=path(p,end,25,.57*r);
        fiber(twig,r*.024,.22+random()*.22,i,i,.8,0,.51,true);
        for(let k=0;k<3;k++)fray(twig,.51*r,i,i,.8,0,.52,1);
      }
    }
    for(const [src,dst,weight,bend] of links){
      const a=byId.get(src),b=byId.get(dst);
      if(a===undefined||b===undefined||a===b)continue;
      reseed(src+'|'+dst);
      const x=nodes[a],y=nodes[b],dist=x.distanceTo(y), d=.23+.109*dist;
      cost[a][b]=cost[b][a]=d;
      const n=64, main=path(x,y,n,dist*.16,bend&&new V(...bend));
      fiber(main,.043*weight,.64*weight,a,b,d);
      const branches=Math.floor(3+weight*5);
      for(let j=0;j<branches;j++){
        const scatter=(.055+Math.pow(j/branches,2)*.78)*Math.min(1.32,dist/6);
        const offs=rv(scatter),curl=rv(scatter),curl2=rv(.29*scatter), phase=random()*7;
        const strand=main.map((v,i)=>{
          const t=i/n, s=bell(t);
          return v.clone().addScaledVector(offs,s).addScaledVector(curl,s*Math.cos(t*8+phase))
            .addScaledVector(curl2,s*Math.sin(18*t+phase));
        });
        fiber(strand,(.006+random()**2*.018)*weight,.25+random()*.47,a,b,d);
        for(let k=0;k<3;k++)fray(strand,.25+random()**2*1.2,a,b,d,0,1,k===0?2:1);
        for(let k=0;k<44;k++){
          const i=Math.floor(1+random()*(n-1));
          const pos=strand[i].clone().add(rv(Math.pow(random(),3)*.26));
          grain(pos,k%36===0?1:0,(.009+random()**4*.043)*weight,.26+random()*.66,i/n,a,b,d);
        }
      }
      for(let j=0;j<5;j++){
        const i=Math.floor(5+random()*(n-10));grain(main[i],1,.043+random()**3*.14,.47+random()*.6,i/n,a,b,d);
      }
    }
    for(let k=0;k<nodes.length;k++)for(const row of cost)for(let j=0;j<row.length;j++)row[j]=Math.min(row[j],row[k]+cost[k][j]);
    function geometry(data){
      const geo=new T.BufferGeometry();
      for(const [name,array] of Object.entries(data)){
        if(name==='index')geo.setIndex(array);
        else geo.setAttribute(name,new T.Float32BufferAttribute(array,['position','tangent'].includes(name)?3:4));
      }
      return geo;
    }
    return {lines:geometry(fibers),sparks:geometry(grains),nodes,byId,cost};
  }
  root.YuandaiThreads={build};
})(globalThis);
