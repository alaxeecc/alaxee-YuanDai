/* 单一可逆时间轴：玻璃裁切、轮廓与星光共用同一帧的几何。 */
const AxLight = (() => {
  const unit = x => Math.max(0, Math.min(1, x));
  const ramp = (a,b,x) => { const t = unit((x-a)/(b-a)); return t*t*(3-2*t); };

  function track(group) {
    group.addEventListener('pointermove', e => {
      if (e.pointerType === 'touch') return;
      const box = group.getBoundingClientRect();
      const x = e.clientX - box.left + group.scrollLeft, y = e.clientY - box.top + group.scrollTop;
      group.style.setProperty('--lx', `${x}px`);
      group.style.setProperty('--ly', `${y}px`);
      group.classList.add('tracking');
      const b = e.target.closest('button');
      if (!b || b.parentNode !== group) return;
      b.style.setProperty('--mx', `${(x-b.offsetLeft-b.offsetWidth/2)*.075}px`);
      b.style.setProperty('--my', `${(y-b.offsetTop-b.offsetHeight/2)*.075}px`);
    });
    group.addEventListener('pointerleave', () => group.classList.remove('tracking'));
  }

  function bloom(host) {
    const seed = host.querySelector('.seed'), form = host.querySelector('form');
    const rim = host.querySelector('.rim path'), lens = host.querySelector('.lens');
    const motes = Array.from({length:12}, () => {
      const i = document.createElement('i'); i.className = 'mote'; host.append(i); return i;
    });
    let progress = 0, target = 0, frame = 0, last = 0;
    function paint() {
      const t = progress, mode = host.dataset.motion;
      const w = host.clientWidth, h = host.clientHeight, cx = w/2, cy = h/2;
      if (!w || !h) return;
      const dew = mode === 'dew', gravity = mode === 'gravity';
      // 星露先凝成圆珠；破晓先向两侧铺开；引力从空间外围向内汇聚。
      const spread = ramp(dew ? .23 : gravity ? .15 : .04, .78, t);
      const lift = ramp(dew ? .04 : gravity ? .25 : .36, .86, t);
      const settle = 1 + .036*Math.sin(Math.PI*ramp(.68,1,t));
      const width = Math.min(w-2, (dew ? 30*lift+1 : 5) + (w-3-(dew?30:5))*spread);
      const height = Math.min(width, 1.5 + (h-5)*lift*settle);
      const x = cx-width/2, y = cy-height/2, r = Math.min(height/2,width/2,26);
      const curve = dew ? 0 : Math.min(width*.12,12)*Math.sin(Math.PI*lift);
      const path = `M${x+r} ${y} Q${cx} ${y-curve} ${w-x-r} ${y} A${r} ${r} 0 0 1 ${w-x} ${y+r}
        V${h-y-r} A${r} ${r} 0 0 1 ${w-x-r} ${h-y} H${x+r} A${r} ${r} 0 0 1 ${x} ${h-y-r}
        V${y+r} A${r} ${r} 0 0 1 ${x+r} ${y}Z`.replace(/\s+/g,' ');
      rim.setAttribute('d',path);
      lens.style.clipPath = `path('${path}')`;
      lens.style.opacity = ramp(.05,.36,t);
      rim.style.opacity = ramp(0,.14,t)*(1-.54*lift);
      const travel = ramp(.32,.88,t), flash = Math.sin(Math.PI*travel);
      seed.style.transform = `translate(${(cx-30)*travel}px,${(cy-30)*travel-flash*(dew?17:gravity?35:0)}px) rotate(${gravity?travel*180:0}deg) scale(${1-flash*.5})`;
      seed.style.opacity = (1-ramp(.74,.98,t))*(1-(dew ? .28 : .68)*flash);
      seed.inert = t > .5;
      form.style.opacity = ramp(.56,.9,t);
      form.style.transform = `translateY(${(1-ramp(.52,.95,t))*5}px)`;
      motes.forEach((m,i) => {
        const a = i*2.4 + t*1.75, radius = (1-ramp(0,.78,t))*(.54+(i%4)*.13);
        m.style.opacity = gravity ? Math.sin(Math.PI*ramp(.01,.77,t)) : 0;
        if (gravity) m.style.transform = `translate(${Math.cos(a)*cx*radius}px,${Math.sin(a)*80*radius}px) scale(${.5+i%3*.35})`;
      });
    }
    function step(now) {
      const delta = Math.max(0,now-last); last = now;
      progress = unit(progress + delta/(target ? 570 : -400));
      paint();
      frame = progress === target ? 0 : requestAnimationFrame(step);
    }
    new ResizeObserver(paint).observe(host);
    return (open, instant = false) => {
      target = Number(open); form.inert = !open;
      if (instant) {
        cancelAnimationFrame(frame); frame = 0; progress = target; paint();
      } else if (!frame && progress !== target) {
        last = performance.now(); frame = requestAnimationFrame(step);
      }
    };
  }
  return {track, bloom};
})();
