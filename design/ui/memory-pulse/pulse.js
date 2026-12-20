// Host owns the renderer, camera and clock. No document listeners or background timers.
(function(root){
  'use strict';
  function create(T,scene){
    const shader=root.YuandaiPulseLight;
    const u={clock:{value:0},open:{value:1},height:{value:720},ratio:{value:1},
      shift:{value:new T.Vector2()},origin:{value:new T.Vector2(-1,0)},live:{value:0},
      travel:{value:new Float32Array(128).fill(900)},ages:{value:new T.Vector4(-1,-1,-1,-1)},
      strengths:{value:new T.Vector4()},atmosphere:{value:new T.Vector4()}};
    const group=new T.Group(); scene.add(group);
    const sky=new T.Mesh(new T.PlaneGeometry(2,2),new T.ShaderMaterial({
      uniforms:u,vertexShader:'varying vec2 coord; void main(){coord=position.xy;gl_Position=vec4(position.xy,1.,1.);}',
      fragmentShader:shader.veil,depthTest:false,depthWrite:false
    }));
    sky.renderOrder=-2; sky.frustumCulled=false;group.add(sky);
    function material(vertexShader,fragmentShader){
      return new T.ShaderMaterial({vertexShader,fragmentShader,uniforms:u,transparent:true,
        depthTest:false,depthWrite:false,blending:T.AdditiveBlending,side:T.DoubleSide,forceSinglePass:true});
    }
    const lineMat=material(shader.filament,shader.lineFrag),starMat=material(shader.star,shader.sparkFrag);
    const start=[-100,-100,-100,-100];
    let field,mesh,dust,slot=0,ids=[],coords=[];
    function unbind(){
      if(field){group.remove(mesh,dust);field.lines.dispose();field.sparks.dispose();}
      mesh=dust=field=null;ids=[];coords=[];start.fill(-100);u.live.value=0;u.travel.value.fill(900);
      u.strengths.value.set(0,0,0,0);slot=0;
    }
    function set(points,links){
      unbind();if(!points.length)return;
      field=YuandaiThreads.build(T,points,links);
      ids=points.map(p=>p.id);coords=points.map(()=>new T.Vector3());
      mesh=new T.Mesh(field.lines,lineMat);dust=new T.Points(field.sparks,starMat);
      mesh.frustumCulled=dust.frustumCulled=false;group.add(mesh,dust);u.live.value=1;
    }
    function fire(id,time,amount=1){
      const idx=field?.byId.get(id); if(idx===undefined)return false;
      start[slot]=time;
      field.cost[idx].forEach((delay,k)=>u.travel.value[k*4+slot]=delay);
      u.strengths.value.setComponent(slot,amount);slot=(slot+1)%4;return true;
    }
    function update(camera,time,pixels,progress,origin,air){
      if(air)u.atmosphere.value.fromArray(air);else u.atmosphere.value.set(0,0,0,0);
      u.clock.value=time;u.height.value=pixels;u.open.value=progress;u.ratio.value=camera.aspect;
      u.shift.value.set(camera.position.x*.018,camera.position.y*.018);
      if(origin)u.origin.value.copy(origin);
      for(let i=0;i<4;i++)u.ages.value.setComponent(i,time-start[i]);
      camera.updateMatrixWorld();
      if(field)field.nodes.forEach(({x,y,z},i)=>{
        const breath=1+.014*Math.sin(time*1.745+x*.18);
        coords[i].set((x+.18*Math.sin(.58*time+y*.56+x*.43)+.18*Math.cos(.4*time-z*.5+y*.25))*breath,
          (y+.22*Math.sin(.44*time-.45*x+.41*z)+.115*Math.cos(.77*time+x*.66+y*.37))*breath,
          z+.22*Math.sin(.48*time-.4*y+.36*x)).project(camera);
      });
    }
    function nearest(x,y,limit=Infinity){
      let best=limit,chosen=null;
      coords.forEach((p,i)=>{
        if(Math.abs(p.x)>.99||Math.abs(p.y)>.99||Math.abs(p.z)>=1)return;
        const d=Math.hypot((p.x-x)*u.ratio.value,p.y-y);
        if(d<best){best=d;chosen=ids[i];}
      });
      return chosen;
    }
    function dispose(){unbind();sky.geometry.dispose();sky.material.dispose();lineMat.dispose();starMat.dispose();scene.remove(group);}
    return {set,fire,update,nearest,dispose};
  }
  root.YuandaiPulse={create};
})(globalThis);
