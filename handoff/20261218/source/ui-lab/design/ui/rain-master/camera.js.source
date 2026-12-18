// World metres: +x east, +y north. All drawing coordinates below are in the
// LEFT 1280x720 aperture, with both sides retained for the other aperture.
const Shot = (() => {
  'use strict';
  // 40 mm lens, 36 mm per 1280 px aperture. Overscan to 54 mm / 1920 px,
  // NOT a 36 mm sensor fitted to 1920. The optical axis stays at plate x=960.
  const f = 1280 * 40 / 36, pitch = Math.atan2(-.165, 1.7);
  const co = Math.cos(pitch), si = Math.sin(pitch);
  const start = {left:64, right:608};
  const shift = side => start[side] - start.left;
  function project(x,y,z,side='left') {
    const dx=x-4.4, dz=z-1.25, d=dx*co+dz*si;
    return [960-start[side]-(y-10.18)*f/d, 360-(dz*co-dx*si)*f/d];
  }
  function rim(y,z,r) {
    const points=Array.from({length:128},(_,index)=>{
      const t=index*Math.PI/64;
      return project(7.05+r*Math.cos(t),y+r*Math.sin(t),z);
    });
    const xs=points.map(p=>p[0]), ys=points.map(p=>p[1]);
    const l=Math.min(...xs), rgt=Math.max(...xs), t=Math.min(...ys), b=Math.max(...ys);
    return {l,r:rgt,x:(l+rgt)/2,y:(t+b)/2,w:(rgt-l)/2,h:(b-t)/2};
  }
  function shade(mode) {
    const small=mode==='small', y=mode==='old'?10.55:9.72;
    return {top:rim(y,small?1.48:1.60,small?.115:.16),base:rim(y,small?1.16:1.28,small?.16:.23),
            foot:project(7.05,y,0),bulb:project(7.05,y,small?1.30:1.42)};
  }
  // Staging envelopes, not segmentation of a rendered actor. Stroke + ribbon included.
  const boxes = [[748,38,392,368],[610,337,425,270]];
  const beat=i=>(boards[i].start+boards[i].end)/2;
  // Both drops belong to the plate. Select the one on the entry side of the shot.
  function drop(i,side) {
    return side==='left'?[696,80+beat(i)*6.5]:[1662,118+beat(i)*5.2];
  }
  function limits(side,mode) {
    const {top,base}=shade(mode), off=shift(side);
    const gap=(l,r)=>side==='left'?l-568:712-(r-off);
    return {panel:side==='left'?568:712, action:Math.min(...boxes.map(([x,,w])=>gap(x,x+w))),
            input:625-boxes[1][1]-boxes[1][3], shade:Math.round(gap(base.l,base.r)),
            rim:[Math.round(base.l-off),Math.round(base.r-off)], top:Math.round(top.y-top.h)};
  }
  function paint(canvas,i,mode,grain) {
    const c=canvas.getContext('2d');
    const {path,line,rect,oval,grad,halo,clip,star,pose}=storyboardPens(c);
    let seed=82405;
    const rand=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
    c.save(); c.setTransform(canvas.width/1920,0,0,canvas.height/720,0,0);
    c.translate(start.left,0); c.lineCap='round'; c.lineJoin='round';
    // A long glowing gap under the rain cloud. No source panorama or personal photo.
    rect(-64,0,1920,720,grad(0,0,0,435,'#43486e','#767a9b','#ba93a5','#ffb68e','#665573'));
    halo(1135,238,345,'#ffbc8b9e');
    for(let k=0;k<120;k++) {
      const x=510+rand()*1390, y=rand()*216;
      oval(x,y,rand()*284+40,rand()*19+1,'#302c5709',-.074);
    }
    for(let j=0;j<3;j++) {
      let d='M465 344';
      for(let x=465;x<=1888;x+=6) d+=`L${x} ${201+29*j+24*Math.sin(x*.009+3*j)+9*Math.cos(x*.043)+rand()*6}`;
      path(d+'V347Z',['#86739548','#60578172','#544d777c'][j]);
    }
    for(let j=0;j<2;j++) {
      for(let x=520;x<1856;) {
        const w=10+rand()*38,y=306-rand()**2*(j?65:117)-6;
        c.globalAlpha=.42+rand()*.36;
        const tint=j?'#404266':'#696389';
        rect(x,y,w,319-y,tint);rect(x,y-5,w*.58,6,tint);rect(x+1,y,2,314-y,'#ecb3a34d');
        for(let u=x+5;u<x+w-3;u+=6)for(let v=y+8;v<306;v+=6)if(rand()>.72)rect(u,v,2.7,1.8,rand()>.36?'#ffd799':'#ffae99');
        if(y<240) {line(`M${x+w*.36} ${y}v-14`,'#4f4668',1.3);halo(x+w*.36,y-14,5,'#ff8585');}
        x+=w+rand()*5;
      }
    }
    c.globalAlpha=1;
    rect(510,307,1360,430,grad(0,307,0,685,'#895e79','#514e78','#474968','#272640'));
    line('M530 309H1860','#4e4868',5);
    for(let k=0;k<1320;k++)oval(540+rand()*1320,312+rand()*404,rand()*22+.7,rand()*.6+.15,'#ede2fb1a');
    for(let n=0;n<165;n++) {
      const x=540+rand()*1340,y=279+rand()*26,r=.55+rand()**4*4.6;
      const tint=['#ffda9e','#ffc3a0','#eac6ed','#ffb783','#98b8ff'][n%5];
      halo(x,y,r*4.3,tint+'6b');oval(x,y,r,r,tint+'e0');
      for(let j=0;j<21;j++) {
        const v=rand()**1.6; oval(x+(rand()-.5)*(v*32+6),312+v*r*37,.5+rand()*r*2,.35+rand()*.65,tint+'3e');
      }
    }
    // Only a continuity marker. Board time does not run, even off screen.
    const t=beat(i), bx=1071+t*3.6;
    path(`M${bx-35} 371h72l-9 6h-56z`,'#302c49');rect(bx-25,364,48,6,'#d9a79a');rect(bx-13,359,23,5,'#b28e99');
    for(let x=-20;x<22;x+=6)rect(bx+x,365,4,3,'#fff2c1');
    line(`M${bx+1} 360v-6`,'#474056',1.8);halo(bx+1,354,4,'#ffc480');
    halo(bx,366,22,'#ffba7678');oval(bx-37,378,61,.85,'#ffe4bf9e');
    rect(520,0,1340,720,grad(630,0,1375,0,'#31356373','#504d8124','#3735603b'));
    // Rain on glass is behind frame, lamp, furniture and the entire performance.
    seed=2977;
    for(let n=0;n<1140;n++) {
      const x=543+rand()*1330, y=(rand()*740+t*(.68+rand()**7*9))%740, r=.38+rand()**5*2.15;
      if(r>1.16)line(`M${x} ${y}q${r*1.6} -9 ${r*.3} ${-rand()*99}`,'#f4ecff54',r*.38);
      oval(x,y,r,r*1.5,'#19182e66');oval(x+.27,y+r*.61,r*.76,r*.57,'#ffe9d8c2');
    }
    for(let n=0;n<340;n++)line(`M${535+rand()*1320} ${(rand()*750+t*77)%750}l${rand()*2.8} ${rand()*23+4}`,'#f9e6f645',.65);
    for(const side of ['left','right']) {
      const [x,y]=drop(i,side);
      line(`M${x+5} -5q-10 69 -3 103T${x} ${y}`,'#fff4ed9c',1.2);
      oval(x,y,2.6,5.2,'#fff1e8bd');
    }
    // The warm stem shares a vertical with the dark mullion, avoiding a second stripe.
    for(const y of [9.625,8.25]) {
      const [a,b]=project(7.6,y,1.8),[u,v]=project(7.6,y,0);
      const d=`M${a} ${b}L${u} ${v}`;
      line(d,'#4e4054',27);line(d,'#211f35',19);line(d,'#393148',4);
      line(`M${a+12} ${b}L${u+12} ${v}`,'#fac6a992',1.35);
    }
    // Near north wall and the lower edge of the existing large framed print.
    path('M-65 0H579L595 724H-65Z',grad(50,0,580,200,'#211e34','#3c3045','#685365','#977381'));
    path('M-65 0H269L270 137L-65 78Z','#332438');
    path('M-65 0H261V128L-65 67Z',grad(0,0,278,10,'#493854','#a48183'));
    path('M-65 56Q13 -9 68 9T169 22Q210 32 251 2V113Z','#825365');
    line('M-65 78L269 137V0','#d7997780',2);
    halo(526,256,319,'#ffaf9038');
    for(let k=0;k<6;k++)line(`M${335+k*28} 0l${-24-k*5} 440`,'#ffdcce0a',13+k*1.4);
    // Northern sheer is tied back to about y=10.70 instead of its original y=10.45.
    path('M554 0H654Q631 114 644 243Q655 388 667 529L564 550Z',grad(554,0,659,0,'#50394e','#997680','#624e63','#a1818c','#d3a2a2','#91798c','#e1b9bb'));
    for(let k=0;k<8;k++)line(`M${562+k*11} 0Q${566+k*8} 229 ${569+k*13} 480`,'#4a395334',k+1);
    path('M626 0Q622 131 630 245T667 514L691 506Q665 349 656 240T673 0Z','#f4ccd030','#f2dbe178',1.1);
    // Projection of the shade silhouette (including the back edge of the top).
    const {top:a,base:b,foot,bulb}=shade(mode);
    halo(...bulb,266,'#ff996252');
    const stem=`M${b.x} ${b.y}L${foot.join(' ')}`;
    line(stem,'#452a36',10);line(stem,'#aa6952',6);line(stem,'#ffcf91',1.8);
    oval(a.x,a.y,a.w,a.h,'#f4ba83');
    path(`M${a.l} ${a.y}Q${a.x} ${a.y+a.h*1.95} ${a.r} ${a.y}L${b.r} ${b.y}H${b.l}Z`,
         grad(b.l,a.y,b.r,b.y,'#bd735a','#f7b573','#ffdda4','#ffd499','#c57354'),'#faca92',1.7);
    for(let k=0;k<=33;k++) {
      const t=k/33;
      line(`M${a.l+t*a.w*2} ${a.y+Math.sin(t*Math.PI)*a.h}L${b.l+t*b.w*2} ${b.y}`,'#fff2c044',1.2);
    }
    oval(b.x,b.y,b.w,Math.max(3,b.h),'#fff0c8');halo(b.x,b.y,116,'#ffce7f6e');halo(b.x,b.y,61,'#fff8aa6e');
    // The foreground gives depth to the wall; keep the dark fabric out of the book.
    path('M-66 228Q154 239 530 400Q609 424 727 450L1076 525L1125 724H-66Z',grad(266,295,221,698,'#99717d','#5d485f','#392e4b','#261d35'),'#e9b0a57d',3);
    line('M-50 254Q144 265 517 412Q582 441 713 461','#d09fa34d',2.5);
    path('M301 718Q396 444 448 416Q480 386 537 415L757 497Q793 520 754 720Z',grad(621,429,527,668,'#d89c88','#855262','#452d45'),'#c09186',2);
    line('M346 698Q425 454 465 434Q485 407 541 432L742 507','#f0be9b70',2);
    path('M-64 409Q186 408 372 576L534 723H-64Z',grad(121,486,37,669,'#73556a','#3c354f','#2a2137'),'#956681',2);
    for(let k=0;k<32;k++)line(`M${-70+k*11} ${423+k*4}q${74+k*4} 59 114 300`,'#e8c5be0c',3);
    path('M528 720Q630 622 753 617L1139 666Q1246 607 1313 617L1424 724Z','#272238');
    // Existing storyboard pose, always the same transform. Extend the lap under the crop.
    c.save(); c.translate(896,12);c.scale(.94,.94);c.translate(-897,0);
    path('M556 719H1157L1220 789H492Z',grad(884,597,846,727,'#713f50','#41293e','#221e33'));
    pose(i); c.restore();
    rect(-64,0,1920,720,grad(0,0,0,720,'#2418394a','#53183600','#ebbca010','#35233500','#1f102856'));
    if(grain){c.globalAlpha=.115;rect(-64,0,1920,720,c.createPattern(grain,'repeat'));}
    c.restore();
  }
  return {paint,start,shift,project,shade,limits,boxes,drop};
})();
