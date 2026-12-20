// Derived from ../rain-story/art.js by build.py. No new character art.
function storyboardPens(context) {
  let c,seed;
  const rand=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
  const path=(d,f,s,w=1)=>{const p=new Path2D(d);if(f){c.fillStyle=f;c.fill(p);}if(s){c.strokeStyle=s;c.lineWidth=w;c.stroke(p);}};
  const line=(d,s,w=1)=>path(d,null,s,w);
  const rect=(x,y,w,h,f,r=0)=>{c.beginPath();c.roundRect(x,y,w,h,r);c.fillStyle=f;c.fill();};
  const oval=(x,y,w,h,f,a=0)=>{c.beginPath();c.ellipse(x,y,w,h,a,0,Math.PI*2);c.fillStyle=f;c.fill();};
  const ramp=(g,colors)=>{colors.forEach((color,i)=>g.addColorStop(i/(colors.length-1),color));return g;};
  const grad=(x,y,u,v,...colors)=>ramp(c.createLinearGradient(x,y,u,v),colors);
  const glow=(x,y,size,...colors)=>ramp(c.createRadialGradient(x,y,0,x,y,size),colors);
  const halo=(x,y,r,col)=>oval(x,y,r,r,glow(x,y,r,col,col.slice(0,7)+'00'));
  const clip=d=>{c.save();c.clip(new Path2D(d));};
  const txt=(s,x,y,size,fill,serif=false,weight=400,align='left')=>{
    c.fillStyle=fill;c.textAlign=align;c.textBaseline='middle';c.font=`${weight} ${size}px ${serif?'"Noto Serif SC",SimSun':'"Microsoft YaHei UI",sans-serif'}`;c.fillText(s,x,y);
  };
  const star=(x,y,r,col)=>{c.save();c.translate(x,y);c.scale(r,r);path('M0 -1C.077 -.37 .29 -.086 1 0C.29 .062 .077 .37 0 1C-.08 .35 -.31 .065 -1 0C-.34 -.073 -.064 -.35 0 -1',col);c.restore();};
  const curve=(x,y,dx,dy)=>`M${x} ${y} l${dx} ${dy}`;
  const hair='#241c30',rim='#ffcf94',skinLine='#a65c57';
  const knit=()=>grad(755,334,997,604,'#b79593','#e5bea5','#ffdcad','#c68e79','#7e5153');
  function figure(i){
    const look=i===4||i===5||i===6||i===7, front=i===5||i===6;
    // Move the head around the base of the neck, not the centre of the frame.
    const x=front?910:look?887:i>=10?895:i===1?879:884;
    const y=front?202:look?211:i>=10?233:227;
    const a=front?(i===6?-.055:-.025):look?.102:i===1?.267:i===11?.252:.203;
    const h=x-887;
    path(`M${x-110} ${y-20} C${x-142} 244 802 267 767 309C690 406 814 451 721 518 Q797 515 809 476C913 585 1020 454 1080 511 C1133 439 1040 382 1044 316 C1048 233 1010 156 ${x+95} ${y-57}Z`,grad(780,302,1067,399,'#3e3045','#261d35','#1a1828','#492636','#975746'));
    path('M815 351Q852 329 839 278L943 268Q933 337 979 341L934 416L866 416Z',grad(843,279,890,395,'#793c48','#c67b66','#f4b798'));
    path('M837 292Q859 355 927 338Q882 332 875 284Z','#89404b69');
    path('M675 719L719 539C738 455 704 379 783 352L839 327Q876 375 961 328L1012 349C1095 380 1062 528 1122 616L1127 727Z',knit(),'#744952',2);
    path('M813 343Q890 394 971 338L948 372L889 407Z','#9a645f');
    path('M805 338L830 323Q838 351 888 360Q939 361 962 321L989 337Q970 389 894 389Q842 387 805 338Z',grad(831,326,947,375,'#9e6b66','#e2b9a3','#ffdbaf','#b68069'));
    for(let j=0;j<=25;j++){
      const t=j/25;line(`M${814+161*t} ${330+32*Math.sin(t*3.12)}l${-5+10*t} 20`,'#81495152',1.45);
    }
    path('M802 379Q804 456 855 486L809 523L816 707L678 720Q725 565 736 391Z','#8152614a');
    line('M906 412Q911 468 884 491M922 421Q922 469 894 498M803 358Q763 397 774 432','#95615b6d',1.8);
    path('M791 362Q738 351 715 444L676 568L753 616Q811 491 810 438Q807 384 791 362Z',grad(713,366,786,505,'#765468','#ceaaa1','#c29181','#99635e'));
    line('M803 408Q800 474 757 542M799 428Q785 498 750 521','#80506286',2);
    // Broad locks reach beyond the shoulder. The upper silhouette is shared by all poses.
    path(`M${x-93} ${y-60} C${x-168} ${y+52} 809 250 763 357C743 423 805 426 748 478Q813 453 805 400C778 339 846 336 ${x-53} ${y+20}Z`,grad(x-130,247,x-46,313,'#47354c','#211a2d','#171622','#442738'));
    path(`M${x+74} ${y-45} C${x+166} 227 ${1029+h} 277 1047 319 C1071 372 1134 389 1093 472 Q1078 494 1102 514Q1052 507 1051 453Q1011 485 1042 537 C929 469 1014 412 959 344Q930 321 945 257Z`,grad(932,348,1093,302,'#281b2b','#171727','#352134','#9d5640'),'#582e37',1.6);
    for(let j=0;j<14;j++){
      const u=rand()*34;
      line(`M${x+98-u*.52} 196 C${1030+h-u} 239 ${1009-u} 279 ${1032-u} 336 C${1072-u} 416 ${1031-u} 427 ${1065-u} ${478+u}`,j%3===0?'#df885936':'#5a384866',1+rand()*2.2);
    }
    line(`M${x+113} ${y-35} C${x+158} 265 1002 269 1069 345 Q1155 439 1100 486`,rim+'c0',2.5);
    line('M1031 295Q1041 352 1084 376T1118 463','#ffd59585',1.4);
    line('M786 290C753 360 736 390 770 413Q787 433 763 463','#c68f9f85',1.6);
    c.save();c.translate(x,y);c.rotate(a);head(front,look,i===6);c.restore();
    // Warm sleeve in front of the lower hair.
    path('M1034 398Q1082 421 1094 493Q1116 558 1094 594C1068 633 998 623 946 600L925 523L1022 521Q1033 473 1000 451Z',grad(1009,420,1063,623,'#9a665f','#e8b88e','#fcd49d','#ae7568','#744458'),'#976260',1.5);
    path('M1034 434Q1092 498 1066 521Q1094 516 1099 548L1095 565Q1107 572 1096 590Q1112 586 1112 565Q1102 465 1034 434Z','#ffd894ad');
    line('M1000 522Q1050 501 1083 526Q1050 501 1045 484M1010 522Q1048 514 1064 538M1063 457Q1056 477 1067 494M1089 575Q1083 600 1059 610','#8354627d',2);
    for(let j=0;j<13;j++)line(`M${1072+j*1.1} ${486+j*6}l13 -6`,'#ffddbe8c',1.7);
    path('M693 572C795 568 862 651 1001 608Q1064 610 1127 683L1157 726H556Z',grad(884,597,846,727,'#713f50','#41293e','#221e33'));
    line('M719 590Q864 670 989 624M826 682Q975 632 1083 684','#bd71665d',3);
  }
  function head(front,alert,smile){
    const turn=front?0:1;
    const face=front?'M-89 -53Q-90 54 -68 79Q-27 119 -6 117Q18 118 66 74Q94 44 87 -63Q22 -131 -89 -53Z':'M-91 -49C-101 -8 -89 17 -88 43Q-83 77 -42 105Q-29 117 -11 111Q64 94 78 23Q98 -44 41 -83Q-58 -107 -91 -49Z';
    path('M-106 86C-130 49 -132 -14 -119 -65C-92 -163 30 -173 90 -103C134 -51 104 55 112 111L53 94L-40 8L-98 82Z',grad(-117,-78,113,-20,'#584359','#1b192c','#1b1423','#67404a'),'#281b29',2);
    path(face,grad(-96,-26,98,1,'#c08279','#f7cab1','#f9cab0','#e39c78','#aa5a50'),'#6d414b',1.6);
    clip(face);
    path('M-104 -80Q-41 -4 2 -39Q41 27 111 83L112 -111Z','#a762615e');
    path('M16 115Q65 81 46 18L60 -60L108 -30V113Z','#a5555f45');
    halo(-51-13*turn,42,39,'#e6737e6e');halo(31-11*turn,43,41,'#ed768266');
    halo(-29,4,67,'#ffffdd44');
    const nose=-8-33*turn;
    path(`M${nose-1} -6Q${nose-3} 22 ${nose-10} 37l7 4 13 -1Q${nose} 38 ${nose-1} -6`,'#ad56534d');
    line(`M${nose-10} 37q3 5 9 4m4 0q6 -4 10 0`,'#a45756b0',1.6);
    oval(nose-4,34,3.3,2,'#ffe7d4b8');
    for(const side of [-1,1]){
      c.save();c.translate((side<0?-43:30)-turn*(side<0?21:27),7+(side===1?1:0));c.scale(side*(side<0&&turn?.81:1),1);
      path('M-20 -19Q-2 -32 18 -24L28 -19Q8 -24 -16 -15Z','#55303ac7');
      line('M-16 -17Q12 -30 26 -19','#613940',1);
      path('M-18 1Q-2 -13 18 -8L23 -5Q3 -9 -18 4Z','#af5e5b72');
      if(alert){
        path('M-18 5Q-4 -10 17 1Q5 14 -18 5Z','#fff1df');
        clip('M-18 5Q-4 -10 17 1Q5 14 -18 5Z');
        oval(turn?side*4:0,2,8.5,9.6,'#402433');oval(turn?side*4:0,1,5,7,'#201827');oval((turn?side*4:0)+1,6,4,2,'#ab6750');oval((turn?side*4:0)+side*2,-1,2.2,2,'#fff7ea');c.restore();
        line('M-18 5Q-5 -10 17 1L22 -1','#382132',2.8);line('M-12 8Q-1 12 11 7','#a5615c',1);
        line('M12 0l5 -4M16 1l5 -4','#392030',1.4);
      }else{
        const lid='M-19 6Q-5 2 17 5Q7 16 -9 12Z';
        path(lid,'#ffdfc8');clip(lid);
        oval(-side*4,10,7.8,8.4,'#472a35');oval(-side*4,10,4,6,'#261e30');
        oval(-side*4+2,8,1.6,1.4,'#fff5dc');c.restore();
        line('M-19 6Q-5 2 17 5L22 3M12 5L18 1M15 5L22 2','#3d2434',2.5);
        line('M-16 1Q-4 -5 16 -1M-11 12Q-1 16 10 11','#96565b8e',1.2);
      }
      c.restore();
    }
    c.save();c.translate(-8-turn*28,66);
    path(smile?'M-24 -4Q-10 -5 -4 -4L0 -2L4 -4Q12 -1 23 -6Q1 14 -24 -4Z':'M-20 0Q-10 -3 -4 -4L0 -2L4 -4Q16 -1 21 -2Q1 15 -20 0Z','#bf6265');
    line(smile?'M-23 -4Q-1 3 23 -6':'M-20 0Q-1 3 20 -2','#8f444d',1.4);
    line('M-7 4Q1 6 7 4','#ffdfbfaf',1.2);c.restore();
    // Her anatomical right is the viewer's left. Never mirror this drawing.
    oval(-62-turn*14,38,1.55,1.42,'#55353e');oval(-36-turn*25,76,1.5,1.45,'#55353e');
    c.restore();
    path('M-114 38Q-119 -71 -67 -92Q-22 -135 57 -91Q97 -61 100 18Q58 -5 41 -47Q32 -73 5 -83Q-3 -57 -32 -52Q-83 -47 -94 27Q-97 57 -82 96Q-113 68 -114 38Z',grad(-125,-102,108,-20,'#604659','#282338','#1a1728','#271a29','#643c3c'));
    path('M-14 -85Q-31 -46 -56 -41Q-82 -31 -76 8Q-103 -28 -65 -68Z','#282030');
    path('M17 -87Q33 -60 45 -34Q54 -21 53 4Q71 -8 70 -34Q81 -1 67 38Q50 77 77 136Q65 73 91 49Q121 -3 100 -75Z','#281927');
    for(let j=0;j<28;j++){
      const s=j/28,xx=-96+148*s+rand()*8,yy=-24-17*Math.sin(s*4.51)+rand()*11;
      line(`M${-10+s*32} -102Q${xx-24+rand()*36} -62 ${xx} ${yy-15}Q${xx+5} ${yy-7} ${xx-2} ${yy}`,j%3?'#2d1d2b88':'#361c28b2',.66+rand()*1.67);
    }
    for(let j=0;j<23;j++){
      const a=rand();line(`M${-125+a*48} -31Q${-92+a*23} ${-165+a*61} 6 ${-134+a*33}`,j%2?'#9673814d':'#ecbb9554',rand()*1.35);
    }
    line('M-120 -34C-107 -152 29 -181 93 -97Q125 -58 111 36','#ffdeaa99',2);
    line('M53 -126Q87 -115 110 -56M90 -86Q104 -63 102 -28M76 -29Q100 1 74 58T91 139','#ffd09693',2.4);
    line('M85 -63Q115 22 83 82Q66 110 103 172M-101 -22Q-113 22 -87 105Q-76 140 -93 174','#502d3b',1.7);
    line('M-7 -125C-74 -152 -139 -43 -123 20Q-114 104 -131 120','#917081cf',1.4);
    line('M-25 -125Q-58 -158 -87 -133M-23 -130Q-20 -156 -6 -153','#443448',1);
  }
  function book(i){
    // Screen left is her right. A single leaf travels across the gutter.
    const lift=i===1,after=i>=2,settled=i>=10;
    const drop=settled?10:i===5||i===6?7:0;
    c.save();c.translate(0,drop);
    const shell=grad(620,416,906,583,'#475965','#2b4955','#16343e','#293545');
    path('M602 417L778 476L929 420L944 548L797 602L635 539Z',shell,'#151e2c',4);
    path('M608 421L621 404Q698 410 777 468Q827 421 918 411L929 426L929 455L781 517L622 456Z',grad(702,410,780,488,'#ffddaf','#f6c17d','#d18f5d','#ffdda2'),'#dba477',2);
    path('M613 408Q714 422 778 471L784 506L622 452Z',grad(622,432,768,490,'#f6dfbb','#f7c589','#ba8059'));
    path('M778 471Q853 427 921 412L927 458L784 506Z',grad(778,474,911,439,'#a96b51','#ffe2a4','#ffd590'));
    for(let j=0;j<7;j++){
      line(`M${613+j} ${409+j*2} Q697 ${425+j*3} ${777+j*.6} ${474+j*3}Q856 ${436+j*3} ${919+j} ${413+j*2}`,'#804b3e74',1.12);
    }
    if(after)path('M873 426L872 403L888 399L890 420Z','#ffaa54','#ffc786',1.2);
    if(lift){
      path('M641 412C704 331 768 344 785 412L783 484Q752 420 641 412Z',grad(666,357,789,437,'#fff7d1','#f4c487','#a36655'),'#fbdfa3',2.2);
      line('M653 404Q698 355 755 368M664 400Q729 371 771 398','#b1765a77',1.7);
    }
    path('M601 418L778 486L934 424L946 552L798 610L634 549Z',shell,'#1c2638',3);
    line('M607 422L779 489L929 429M632 542L793 601L940 546','#e9bd7dae',2);
    line('M616 435L768 493L783 588L643 538ZM792 496L923 444L933 539L806 588Z','#debd8597',1.35);
    path('M773 484L785 483L803 605L795 609Z','#161f2a');
    line(curve(784,488,16,111),'#a67e5d',1.5);
    star(861,508,12,'#e6bf87');line('M838 518l-10 4M883 497l12 -5','#ffddb9',1.1);
    path('M787 598Q780 607 760 608L769 611L773 614Q792 612 799 602Z','#cc4559','#ee7d77',1.2);
    const hand=grad(662,408,661,543,'#ffdcad','#f4b896','#cb7d70','#864750');
    if(lift){
      path('M660 530 Q625 504 628 472 L618 428 Q618 410 628 401 L656 379 Q668 376 666 385 L654 402 L681 396 Q692 400 682 407 L651 420 L660 437 Q678 458 665 486 L704 519 Z',hand,skinLine,1.6);
      line('M629 420 L654 402 M634 441 Q646 439 651 420 M653 396 L661 388','#914e52',1.3);
    }else{
      path('M667 533 Q635 526 629 500 L616 475 Q609 461 608 438 Q609 430 615 434 L627 459 L636 475 Q659 476 674 487 L695 487 Q707 493 692 499 L677 501 Q693 512 703 527 L692 545 Z',hand,skinLine,1.25);
      line('M628 478 Q643 482 660 492 M636 488 L659 502 M641 499 L662 512 M677 502 L668 498','#995450',1.2);
      oval(695,493,4,2.5,'#ffd6c0');
    }
    path('M652 519 Q676 506 689 482 L757 532 Q764 584 742 600 Q679 594 652 519Z',grad(677,502,689,588,'#ffdbaf','#e2ac8e','#8b5660'),'#8b5354',1.4);
    for(let j=0;j<8;j++)line(curve(662+j*4,522-4*j,13,19),'#8c5d5969',1.6);
    const thumb=after?(i===11?864:888):906;
    path(`M950 488 Q919 461 908 436 Q902 429 ${thumb} 426 q-8 -2 -4 -8 Q${thumb+9} 409 913 419 Q943 425 955 471 Z`,grad(932,419,911,478,'#ffe4ad','#cb8670','#975257'),skinLine,1.4);
    c.save();c.translate(i===11?-6:0,settled?4:0);
    path('M991 555 Q964 543 960 512 L958 476 Q955 462 944 456 L915 448 Q902 450 906 457 L939 474 L912 468 L886 464 Q873 468 882 475 L927 492 L891 484 Q881 485 884 494 L924 510 L901 506 Q893 507 895 514 L937 536 Q947 551 979 562 Z',grad(936,456,913,540,'#ffdcac','#ffc7a1','#eaa183','#ac5960'),skinLine,1.25);
    line('M939 474 L944 480 M927 492 L942 499 M924 510 L938 516 M914 453 L918 456 M900 469 L907 473 M897 490 L905 493','#ac615f',1.2);
    for(const [x,y] of [[912,453],[889,470],[891,490],[902,510]])oval(x,y,5,2.2,'#ffddbd',.35);
    c.restore();
    path('M947 555 Q969 545 973 503 Q1010 506 1037 536 Q1034 591 1000 602 Q973 589 947 555Z',grad(966,513,995,584,'#ffdaa2','#c99173','#ab7065'),'#a76858',1.6);
    for(let j=0;j<13;j++)line(curve(978+j*4,512+j*1.6,-17,47+j*.4),'#85494876',1.6);
    c.restore();
  }
  function top(icon,alone){
    c.save();c.shadowColor='#1a1026';c.shadowBlur=9;
    c.drawImage(icon,18,15,46,46);txt('远 黛',75,29,20,'#fff7ee',true,600);
    txt(alone?'记忆':'客厅　·　在读书',75,55,12,'#fff5f3');
    for(const [j,s] of ['—','□','×'].entries())txt(s,1169+j*43,28,17,'#f9eef3',false,400,'center');c.restore();
  }
  function rail(panel,right){
    const color='#ffeaf0';
    const symbols=['M4 5H20V17H11L5 21V17H4Z M7 10H15','','M4 5H20V21H4ZM9 2V7 M15 2V7 M9 13l3 3 5 -6','M12 7a5 5 0 1 0 .1 0 M3 19Q6 22 16 12T20 5Q16 2 7 12T3 19','M12 4a8 8 0 1 0 .01 0 M12 9a3 3 0 1 0 .01 0 M12 2V4M12 20V22M2 12H4M20 12H22','M5 5V19 M9 12H21 M16 7L21 12L16 17'];
    c.save();c.shadowColor='#211227';c.shadowBlur=6;
    for(let j=0;j<6;j++){
      c.save();c.translate(right?1235:45,254+51*j+(j===5?14:0));
      if(j===1)star(0,0,11,color);else{c.scale(.85,.85);c.translate(-12,-12);line(symbols[j],j===0&&panel?'#ffb6cf':color,1.55);}c.restore();
    }c.restore();
  }
  function glass(x,y,w,h,rad){
    c.save();c.shadowColor='#160e2496';c.shadowBlur=28;c.shadowOffsetY=11;
    rect(x-1,y-1,w+2,h+2,'#ffd9e73d',rad+1);c.restore();
    rect(x,y,w,h,grad(x,y,x+w*.48,y+h,'#4a2d43f8','#362236f8','#241929fa'),rad);
    line(`M${x+rad} ${y+.5} h${w-2*rad}`,'#ffdbdf44',1);
  }
  function input(x,y,w,words){
    rect(x,y,w,51,'#ffdaef16',24);rect(x+1,y+1,w-2,49,'#342739',24);
    line(`M${x+29} ${y+21} l-9 9 q-6 4 -7 -2 l12 -14 q7 -4 8 3 l-13 14`,'#f4d5e1',1.35);
    txt(words||'和她说点什么',x+51,y+26,15,words?'#fff3ef':'#c5aebe');
    if(words)rect(x+54+words.length*15,y+16,1,20,'#ffafd4');
    c.save();c.translate(x+w-62,y+26);line('M-4 0v-6a4 4 0 0 1 8 0v6a4 4 0 0 1-8 0M-7 1a7 7 0 0 0 14 0M0 8v3','#ebd1e1',1.4);c.restore();
    if(words)oval(x+w-24,y+25.5,18,18,'#ffb7d0');star(x+w-24,y+25.5,8,words?'#492436':'#ffb7d0');
  }
  c=context;
  function pose(i){seed=4421;figure(i);book(i);}
  return {pose,path,line,rect,oval,grad,glow,halo,clip,txt,star,top,rail,glass,input};
}
