// Each stroke belongs to one active record. No backdrop image or biometric input.
(() => {
  const size = 880, mid = 440;
  const svgNS = 'http://www.w3.org/2000/svg';
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  function hash(text) {
    let n = 2166136261;
    for (const c of text) n = Math.imul(n ^ c.codePointAt(0),16777619);
    return (n >>> 0) / 4294967296;
  }
  // Three families meet at the delta below a recurving loop. Each path runs
  // from the heel over the arch, or from left to right along the heel.
  function curve(i, n, seed) {
    const heel = Math.floor(n*.31), loops = n-heel;
    const step = Math.min(18, 290/loops);
    if (i >= loops) {
      const p = (i-loops+.5)/heel;
      const x = 107+156*p*p, y = 587+205*p;
      return `M${x} ${y} C${213+36*p} ${574+214*p} ${247+14*p} ${434+373*p} ${307-4*p} ${434+373*p} C${374-41*p} ${434+373*p} ${339-4*p} ${680+144*p} ${518-104*p} ${777+44*p}`;
    }
    const r = (i+1.38)*step, t = (i+.5)/loops, c = 425+9*t, top = 345-r*.965;
    const x = c-r*.98, z = c+r*.98, bottom = 770-298*t*t+seed*14;
    const start = t<.4 ? `M${543-525*t} ${746-810*t} C${425-343*t} ${614-537*t} ${x+1} ${445-188*t} ${x} 350` :
      `M${x-42+18*t} ${442+(t-.4)*222+seed*9} C${x-6} ${431+(t-.4)*167} ${x} ${397+36*t} ${x} 350`;
    return start+` C${x} ${345-r*.59} ${c-r*.55} ${top} ${c} ${top} C${c+r*.6} ${top} ${z+14*t} ${345-r*.65} ${z} 350 C${z-5} ${498-82*t} ${470+250*t} ${646-168*t*t} ${572+122*t+38*Math.sin(t*3.14)} ${bottom}`;
  }
  function makeStroke(m,i,n) {
    const path = document.createElementNS(svgNS,'path');
    const seed = hash(m.id), phase = hash(m.content)*6.28;
    path.setAttribute('d',curve(i,n,seed));
    const length = path.getTotalLength();
    const points = [];
    const cos = Math.cos(.34), sin = Math.sin(.34);
    for (let s=0;s<length;s+=2) {
      const p = path.getPointAtLength(s), x=p.x-mid, y=p.y-mid;
      const drift = Math.sin(y*.023+x*.015)*3 + Math.sin(phase+s*.035)*1.15;
      points.push([mid + x*cos-y*sin+drift,mid + x*sin+y*cos+Math.sin(x*.021)*3]);
    }
    return {m, seed, points, phase};
  }
  function light(ctx,x,y,r,rgb) {
    const g=ctx.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,`rgba(${rgb},.9)`); g.addColorStop(.13,`rgba(${rgb},.36)`);
    g.addColorStop(.46,`rgba(${rgb},.105)`); g.addColorStop(1,`rgba(${rgb},0)`);
    ctx.fillStyle=g; ctx.fillRect(x-r,y-r,r*2,r*2);
  }
  function drawStroke(ctx,stroke,ink,chosen) {
    const {m,points,phase,seed} = stroke;
    const words = Array.from((ImprintRecords.guess(m)?'推测：':'')+m.content);
    const fs = chosen ? 15 : 10.6;
    ctx.font = `${chosen?600:400} ${fs}px 'Noto Serif SC',serif`;
    ctx.textAlign='center'; ctx.textBaseline='middle';
    const start = Math.floor(Math.max(0,points.length-words.length*fs*.55)*(.09+.63*seed));
    const end = start+words.length*fs*.55;
    ctx.strokeStyle=ink; ctx.fillStyle=ink; ctx.lineCap='round';
    const opacity = k => Math.min(1,(k+1)/17,(points.length-k)/22) * (chosen ? 1 : .53 + .22*Math.sin(k*.025+phase)+.19*seed);
    for(let k=0;k<points.length-1;k++) {
      const [x,y]=points[k];
      const written = k>=start-3 && k<=end+2;
      ctx.globalAlpha = opacity(k)*(written?.12:1);
      ctx.lineWidth = chosen?3.1:1.3+2.2*(.5+.5*Math.sin(phase+k*.049))**2;
      ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(...points[k+1]);ctx.stroke();
      if (!written && (k+Math.round(517*seed))%83===0) {
        ctx.beginPath();ctx.arc(x,y,2.55,0,Math.PI*2);ctx.fill();
      }
    }
    const glyphs=[];
    for(let j=0;j<words.length;j++) {
      const k=Math.round(start+(j+.5)*fs*.55);
      if(k<2 || k>=points.length-2) continue;
      const [x,y]=points[k], [a,b]=points[k+2];
      const angle=Math.atan2(b-y,a-x);
      if(chosen) glyphs.push({x:x/size,y:y/size,angle});
      ctx.save();ctx.translate(x,y);ctx.rotate(angle);
      ctx.globalAlpha=chosen?1:Math.min(1,.19+opacity(k));ctx.fillText(words[j],0,0);ctx.restore();
    }
    ctx.globalAlpha=1;
    if (chosen) {
      const [x,y]=points[Math.max(0,start-8)] || points[0];
      light(ctx,x,y,62,'255,152,153');
      ctx.fillStyle='#fffbe6'; ctx.translate(x,y);
      ctx.beginPath();ctx.moveTo(0,-18);
      for(let i=0;i<4;i++) {ctx.quadraticCurveTo(1, -1,18,0);ctx.rotate(Math.PI/2);}
      ctx.fill(); ctx.translate(-x,-y);
    }
    return glyphs;
  }
  function mount(canvas,onPick,onHover) {
    const ctx=canvas.getContext('2d'), cache=document.createElement('canvas');
    const events=new AbortController(), options={signal:events.signal};
    const pixels=3;
    cache.width=cache.height=pixels*size;
    let strokes=[], selected, over, frame, reading, lastPoint, zoom=false, together=[];
    function paint() {
      const g=cache.getContext('2d');g.setTransform(pixels,0,0,pixels,0,0);
      g.clearRect(0,0,size,size);
      if (!strokes.length) return;
      const gradient=g.createLinearGradient(134,610,685,201);
      ['#bfa8ed','#ee91ca','#ffbdc9','#ffdaaf','#f580ac'].forEach((v,i)=>gradient.addColorStop(i/4,v));
      for (const s of strokes) if (s.m.id!==selected) {
        if (together.includes(s.m.id)) drawStroke(g,s,'#ffe1ba',true);
        else drawStroke(g,s,gradient,false);
      }
      const active=strokes.find(s=>s.m.id===selected);
      if (active) return drawStroke(g,{...active,m:reading||active.m},'#fff3cd',true);
    }
    function show(amount=1) {
      const scale=canvas.width/size;
      ctx.setTransform(scale,0,0,scale,0,0);ctx.clearRect(0,0,size,size);
      if(!strokes.length) return;
      ctx.save();
      ctx.globalAlpha=.54;ctx.filter=`blur(${5*scale}px)`;ctx.drawImage(cache,0,0,size,size);
      ctx.restore();ctx.drawImage(cache,0,0,size,size);
      if (over && over.m.id!==selected && !together.includes(over.m.id)) {
        const p=over.points;
        ctx.save();ctx.strokeStyle='#ffe1ba';ctx.lineWidth=9;ctx.globalAlpha=.22;
        ctx.beginPath();ctx.moveTo(...p[0]);for(const point of p)ctx.lineTo(...point);ctx.stroke();ctx.restore();
      }
      if (amount<1 && selected) {
        const current=strokes.find(s=>s.m.id===selected);
        if(current) {
          const [x,y]=current.points[Math.floor((current.points.length-1)*amount)];
          ctx.globalAlpha=Math.sin(amount*Math.PI);light(ctx,x,y,102,'255,210,152');
          light(ctx,x,y,27,'255,252,229');ctx.globalAlpha=1;
        }
      }
      if (zoom && lastPoint) {
        const [x,y]=lastPoint;
        ctx.save();ctx.beginPath();ctx.arc(x,y,122,0,Math.PI*2);ctx.clip();
        ctx.fillStyle='#211323';ctx.fillRect(x-125,y-125,250,250);
        ctx.drawImage(cache,x-3*x,y-3*y,3*size,3*size);ctx.restore();
        ctx.strokeStyle='#ffcec6';ctx.lineWidth=1.6;ctx.beginPath();ctx.arc(x,y,122,0,Math.PI*2);ctx.stroke();
      }
    }
    function resize() {
      const w=Math.min(2200,Math.round(canvas.clientWidth*Math.max(1.5,devicePixelRatio)));
      if (w>0 && canvas.width!==w) {canvas.width=canvas.height=w;show();}
    }
    const observer=new ResizeObserver(resize); observer.observe(canvas);
    function pick(e) {
      const r=canvas.getBoundingClientRect();
      const x=(e.clientX-r.left)*size/r.width, y=(e.clientY-r.top)*size/r.height;
      lastPoint=[x,y];
      let best=24**2, stroke=null;
      for (const s of strokes) for (let i=0;i<s.points.length;i+=3) {
        const p=s.points[i], dist=(p[0]-x)**2+(p[1]-y)**2;
        if (dist<best) {best=dist;stroke=s;}
      }
      return stroke;
    }
    function clear(){over=null; lastPoint=null;onHover(null);show();}
    canvas.addEventListener('pointermove',e=>{
      const next=pick(e); if(next===over&&!zoom) return;
      over=next;canvas.style.cursor=zoom?'zoom-out':over?'pointer':'default';
      onHover(over?.m); show();
    },options);
    canvas.addEventListener('pointerleave',clear,options);
    canvas.addEventListener('click',e=>{const s=pick(e);if(s) {clear();onPick(s.m.id);}else show();},options);
    return {
      set(records) {
        cancelAnimationFrame(frame);over=null;lastPoint=null;selected=null;reading=null;together=[];
        strokes=records.map((m,i)=>makeStroke(m,i,records.length));
        resize();paint();show();
      },
      select(id,version,ids=[]) {
        together=ids;
        cancelAnimationFrame(frame);selected=id;reading=version;const glyphs=paint()||[];show();
        if(reduced.matches) return glyphs;
        const start=performance.now();
        function tick(time){const t=Math.min(1,Math.max(0,(time-start)/1100));show(t);if(t<1)frame=requestAnimationFrame(tick);}
        frame=requestAnimationFrame(tick);
        return glyphs;
      },
      magnify(value){zoom=value;lastPoint=value?[mid,mid]:null;show();},
      dispose(){observer.disconnect();events.abort();cancelAnimationFrame(frame);strokes=[];cache.width=0;show();}
    };
  }
  window.Imprint = {mount};
})();
