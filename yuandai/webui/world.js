"use strict";
// 远黛的房间：网页临时窗口（Canvas 2D，不需要显卡加速，哪台电脑都能跑，也能当动态壁纸）。
// 只按后台推来的状态画（协议见 docs/WORLD.md）；以后的 UE5 渲染端接同一个连接。

const $ = (s) => document.querySelector(s);
const cv = $("#stage");              // 房间
const nearCv = $("#near");           // 凑近时的近景（叠在房间上面）
const small = document.createElement("canvas");   // 房间的缩小版：放大回来就是模糊的背景（便宜，没有显卡也流畅）
// 用 CPU 画（willReadFrequently）：这种简单的 2D 画面 CPU 画得很快，而且在没有显卡加速的电脑（虚拟机、远程桌面、
// 驱动被浏览器拉黑）上不会掉进极慢的软件模拟显卡；以后的 UE5 版本才真正用显卡
const roomCtx = cv.getContext("2d", { alpha: false, willReadFrequently: true });
const nearCtx = nearCv.getContext("2d", { willReadFrequently: true });
const FPS = 30;                      // 画面每秒 30 帧就够流畅；当壁纸常开时也不占多少显卡
let nearDirty = false, lastDraw = 0;
let ctx = roomCtx;
let W = 0, H = 0, DPR = 1;
let hello = null;          // 场景定义：地点、活动
let S = null;              // 最新状态
let offset = 0;            // 后台时钟 - 本机时钟（秒）
let ws = null, retry = 0, connected = false;
let settings = null;
const V = { x: 0.5, z: 0.5, facing: 1, zoom: 0, walk: 0, init: false, lastT: performance.now() / 1000, blinkUntil: 0, nextBlink: 2 };
const SKIN = "#f2d9c8", HAIR = "#1c1f2b", DRESS = "#2e4a5e", TRIM = "#e9e3d6", LEGS = "#2b2b35", SHOE = "#3a2a26";

// ---------------------------------------------------------------- 连接
function serverNow() { return Date.now() / 1000 + offset; }

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/api/world/ws`);
  ws.onopen = () => { connected = true; retry = 0; banner(""); sendVisible(); };
  ws.onmessage = (e) => {
    let m;
    try { m = JSON.parse(e.data); } catch { return; }
    if (m.type === "hello") hello = m;
    else if (m.type === "state") {
      offset = m.now - Date.now() / 1000;
      const prevSeq = S && S.seq;
      S = m;
      if (!V.init && hello) { const p = spotPos(S.spot); V.x = p.x; V.z = p.z; V.init = true; }
      if (prevSeq !== m.seq && !$("#panel-today").hidden) loadToday();
      updateHud();
    } else if (m.type === "error") banner(m.message);
  };
  ws.onclose = () => {
    connected = false;
    banner("和远黛的连接断开了，正在重连…（远黛关掉了的话，重新打开她就好）");
    setTimeout(connect, Math.min(10000, 800 * 2 ** retry++));
  };
}

// 告诉后台这个页面在不在前台：她只在你看得到的时候主动找你说话
function sendVisible() {
  if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: "visible", on: document.visibilityState === "visible" }));
}
document.addEventListener("visibilitychange", sendVisible);

function banner(text) { $("#banner").textContent = text; $("#banner").hidden = !text; }
let toastTimer = null;
function toast(text, err = false) {
  const t = $("#toast");
  t.textContent = text; t.className = "toast" + (err ? " err" : ""); t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, err ? 6000 : 3000);
}

// ---------------------------------------------------------------- 房间投影
// 世界坐标：x 0 最左 → 1 最右；z 0 屏幕这一面 → 1 最里面的墙。
const S_BACK = 0.52;
function scaleAt(z) { return 1 - (1 - S_BACK) * z; }
function vy() { return H * 0.42; }
function proj(x, z) {
  const s = scaleAt(z);
  return { x: W / 2 + (x - 0.5) * W * 1.05 * s, y: vy() + (H * 1.02 - vy()) * s, s };
}
function charH(s) { return H * 0.6 * s; }
function spotPos(id) {
  const sp = hello && hello.spots[id];
  return sp ? { x: sp.x, z: sp.z } : { x: 0.5, z: 0.5 };
}

function hourNow() { const d = new Date(serverNow() * 1000); return d.getHours() + d.getMinutes() / 60; }
function darkness(h) {           // 0 白天 → 0.55 深夜
  if (h >= 7.5 && h < 17) return 0;
  if (h >= 17 && h < 19.5) return (h - 17) / 2.5 * 0.45;
  if (h >= 5.5 && h < 7.5) return (7.5 - h) / 2 * 0.45;
  return 0.55;
}

// ---------------------------------------------------------------- 画房间
function drawRoom(t) {
  const h = hourNow();
  const vb = proj(0, 1), vbr = proj(1, 1), fl = proj(0, 0), fr = proj(1, 0);
  const ceilBack = vy() - (vy() + H * 0.25) * S_BACK;
  // 墙
  ctx.fillStyle = "#d9cdb8"; ctx.fillRect(vb.x, ceilBack, vbr.x - vb.x, vb.y - ceilBack);
  ctx.fillStyle = "#cbbda6";   // 左墙
  poly([[0, -H * 0.25], [vb.x, ceilBack], [vb.x, vb.y], [fl.x, fl.y]]);
  ctx.fillStyle = "#c6b79f";   // 右墙
  poly([[W, -H * 0.25], [vbr.x, ceilBack], [vbr.x, vbr.y], [fr.x, fr.y]]);
  ctx.fillStyle = "#e6dcc9";   // 天花板
  poly([[0, -H * 0.25], [W, -H * 0.25], [vbr.x, ceilBack], [vb.x, ceilBack]]);
  // 地板（木纹）
  const g = ctx.createLinearGradient(0, vb.y, 0, H);
  g.addColorStop(0, "#a07b58"); g.addColorStop(1, "#7c5a3d");
  ctx.fillStyle = g;
  poly([[vb.x, vb.y], [vbr.x, vbr.y], [fr.x, fr.y], [fl.x, fl.y]]);
  ctx.strokeStyle = "rgba(60,40,25,.18)"; ctx.lineWidth = 1;
  for (let i = 1; i < 12; i++) {
    const a = proj(i / 12, 1), b = proj(i / 12, 0);
    line(a.x, a.y, b.x, b.y);
  }
  // 踢脚线
  ctx.strokeStyle = "rgba(90,70,50,.5)"; ctx.lineWidth = 2;
  line(vb.x, vb.y, vbr.x, vbr.y); line(vb.x, vb.y, fl.x, fl.y); line(vbr.x, vbr.y, fr.x, fr.y);
  drawWindow(h, t, vb, vbr, ceilBack);
}

function drawWindow(h, t, vb, vbr, ceilBack) {
  const bw = vbr.x - vb.x, wallH = vb.y - ceilBack;
  const x = vb.x + bw * 0.36, w = bw * 0.28, y = ceilBack + wallH * 0.16, wh = wallH * 0.42;
  let top, bottom;
  if (h >= 7 && h < 16.5) { top = "#7fb4e6"; bottom = "#cfe6f5"; }
  else if (h >= 16.5 && h < 19) { top = "#5d6ea8"; bottom = "#f2a46e"; }
  else if (h >= 5 && h < 7) { top = "#6b78b0"; bottom = "#f5c39a"; }
  else { top = "#0e1630"; bottom = "#24345e"; }
  const sky = ctx.createLinearGradient(0, y, 0, y + wh);
  sky.addColorStop(0, top); sky.addColorStop(1, bottom);
  ctx.fillStyle = sky; ctx.fillRect(x, y, w, wh);
  ctx.save(); ctx.beginPath(); ctx.rect(x, y, w, wh); ctx.clip();   // 云、星星、远山只在窗里
  if (h >= 19 || h < 5) {     // 星星和月亮
    ctx.fillStyle = "rgba(255,255,240,.85)";
    for (let i = 0; i < 18; i++) {
      const sx = x + ((i * 97) % 100) / 100 * w, sy = y + ((i * 53) % 100) / 100 * wh * 0.8;
      const tw = 0.6 + 0.4 * Math.sin(t * 1.5 + i);
      ctx.globalAlpha = tw; ctx.fillRect(sx, sy, 1.6, 1.6);
    }
    ctx.globalAlpha = 1;
    ctx.fillStyle = "#f6f0d8"; circle(x + w * 0.74, y + wh * 0.25, w * 0.07);
  } else if (h >= 7 && h < 16.5) {   // 云
    ctx.fillStyle = "rgba(255,255,255,.8)";
    const cx = x + ((t * 4) % (w + 80)) - 40;
    cloud(cx, y + wh * 0.3, w * 0.12); cloud(cx - w * 0.5, y + wh * 0.55, w * 0.08);
  }
  // 远山（远黛）
  ctx.fillStyle = h >= 19 || h < 5 ? "rgba(20,30,55,.9)" : "rgba(80,100,120,.55)";
  ctx.beginPath(); ctx.moveTo(x, y + wh);
  for (let i = 0; i <= 10; i++) ctx.lineTo(x + w * i / 10, y + wh * (0.78 - 0.12 * Math.sin(i * 1.3) - 0.06 * Math.sin(i * 3.1)));
  ctx.lineTo(x + w, y + wh); ctx.closePath(); ctx.fill();
  ctx.restore();
  // 窗框
  ctx.strokeStyle = "#f4efe4"; ctx.lineWidth = Math.max(3, w * 0.03);
  ctx.strokeRect(x, y, w, wh); line(x + w / 2, y, x + w / 2, y + wh); line(x, y + wh / 2, x + w, y + wh / 2);
  ctx.fillStyle = "#efe7d8"; ctx.fillRect(x - w * 0.06, y + wh, w * 1.12, wh * 0.05);   // 窗台
  // 窗帘
  ctx.fillStyle = "rgba(180,90,80,.75)";
  ctx.fillRect(x - w * 0.16, y - wh * 0.05, w * 0.12, wh * 1.15); ctx.fillRect(x + w * 1.04, y - wh * 0.05, w * 0.12, wh * 1.15);
}

function cloud(x, y, r) { circle(x, y, r); circle(x + r * 0.9, y + r * 0.2, r * 0.8); circle(x - r * 0.9, y + r * 0.25, r * 0.7); }

// 家具：按深度排序后和人物一起画
function furniture() {
  const n = (S && S.needs) || { plant_water: 70, plant_growth: 20, desk_tidy: 60 };
  return [
    { z: 0.985, draw: () => drawBookshelf(0.16, 0.985) },
    { z: 0.93, draw: () => drawDesk(0.83, 0.93, n.desk_tidy) },
    { z: 0.645, draw: () => drawPlant(0.235, 0.645, n.plant_water, n.plant_growth) },
    { z: 0.585, draw: () => drawSofa(0.62, 0.58) },   // 比她坐的位置略靠后：她画在沙发前面
    { z: 0.6, draw: () => drawLamp(0.84, 0.6) },
    { z: 0.99, draw: () => drawRug(0.56, 0.42), under: true },
  ];
}

function drawBookshelf(x, z) {
  const p = proj(x, z), u = charH(p.s), w = u * 0.55, h = u * 1.1;
  ctx.fillStyle = "#6e4b33"; ctx.fillRect(p.x - w / 2, p.y - h, w, h);
  ctx.fillStyle = "#57392a";
  const colors = ["#8b3a3a", "#3b5f7a", "#c9a24a", "#5a7a4a", "#7a5a8a", "#d8d0c0", "#2f4a5e"];
  for (let r = 0; r < 4; r++) {
    const sy = p.y - h + h * (0.06 + r * 0.235), sh = h * 0.2;
    ctx.fillStyle = "#4a3022"; ctx.fillRect(p.x - w / 2 + w * 0.05, sy, w * 0.9, sh);
    let bx = p.x - w / 2 + w * 0.07;
    for (let i = 0; bx < p.x + w / 2 - w * 0.1; i++) {
      const bw = w * (0.05 + ((i * 7 + r * 3) % 4) * 0.012), bh = sh * (0.7 + ((i * 5 + r) % 3) * 0.1);
      ctx.fillStyle = colors[(i + r * 2) % colors.length];
      ctx.fillRect(bx, sy + sh - bh, bw, bh);
      bx += bw + w * 0.008;
    }
  }
}

function drawDesk(x, z, tidy) {
  const p = proj(x, z), u = charH(p.s), w = u * 0.62, h = u * 0.42;
  ctx.fillStyle = "#7a5638"; ctx.fillRect(p.x - w / 2, p.y - h, w, u * 0.05);
  ctx.fillStyle = "#654529"; ctx.fillRect(p.x - w / 2 + u * 0.02, p.y - h, u * 0.04, h); ctx.fillRect(p.x + w / 2 - u * 0.06, p.y - h, u * 0.04, h);
  ctx.fillRect(p.x + w * 0.05, p.y - h + u * 0.05, w * 0.4, h * 0.45);   // 抽屉
  // 台灯
  ctx.fillStyle = "#2f3b40"; ctx.fillRect(p.x + w * 0.32, p.y - h - u * 0.2, u * 0.012, u * 0.2);
  ctx.fillStyle = "#e9d8a6"; poly([[p.x + w * 0.27, p.y - h - u * 0.2], [p.x + w * 0.42, p.y - h - u * 0.2], [p.x + w * 0.38, p.y - h - u * 0.27], [p.x + w * 0.31, p.y - h - u * 0.27]]);
  // 纸和书：越乱越多、越歪
  const mess = Math.max(0, 1 - tidy / 100);
  for (let i = 0; i < 2 + Math.round(mess * 5); i++) {
    ctx.save(); ctx.translate(p.x - w * 0.3 + i * w * 0.09, p.y - h - u * 0.008);
    ctx.rotate((((i * 37) % 10) - 5) / 30 * (0.2 + mess * 2));
    ctx.fillStyle = i % 3 ? "#f5f1e8" : "#c9a24a"; ctx.fillRect(-u * 0.05, -u * 0.012, u * 0.1, u * 0.012);
    ctx.restore();
  }
}

function drawPlant(x, z, water, growth) {
  const p = proj(x, z), u = charH(p.s);
  ctx.fillStyle = "#5b4636"; ctx.fillRect(p.x - u * 0.012, p.y - u * 0.32, u * 0.024, u * 0.32);   // 花架
  ctx.fillRect(p.x - u * 0.09, p.y - u * 0.33, u * 0.18, u * 0.02);
  ctx.fillStyle = "#b5653f"; poly([[p.x - u * 0.07, p.y - u * 0.33], [p.x + u * 0.07, p.y - u * 0.33], [p.x + u * 0.05, p.y - u * 0.45], [p.x - u * 0.05, p.y - u * 0.45]].map(([a, b]) => [a, b]).reverse());
  const size = 0.6 + growth / 100 * 0.9, droop = water < 30 ? (30 - water) / 30 : 0;
  const green = water < 30 ? `rgb(${120 + droop * 60},${150 - droop * 30},70)` : "#4f8a4a";
  ctx.fillStyle = green;
  for (let i = 0; i < 7; i++) {
    const a = -Math.PI / 2 + (i - 3) * 0.42 + droop * Math.sign(i - 3) * 0.5;
    ctx.save(); ctx.translate(p.x, p.y - u * 0.45); ctx.rotate(a + Math.PI / 2);
    ctx.beginPath(); ctx.ellipse(0, -u * 0.09 * size, u * 0.025 * size, u * 0.09 * size, 0, 0, Math.PI * 2); ctx.fill();
    ctx.restore();
  }
  if (growth > 40) { ctx.fillStyle = "#e8a0b0"; circle(p.x + u * 0.02, p.y - u * (0.45 + 0.16 * size), u * 0.018 * size); }
}

function drawSofa(x, z) {
  const p = proj(x, z), u = charH(p.s), w = u * 0.95;
  ctx.fillStyle = "#7d8f86"; roundRect(p.x - w / 2, p.y - u * 0.5, w, u * 0.3, u * 0.05); ctx.fill();   // 靠背
  ctx.fillStyle = "#8fa298"; roundRect(p.x - w / 2, p.y - u * 0.26, w, u * 0.14, u * 0.03); ctx.fill();  // 坐垫
  ctx.fillStyle = "#6f8178"; roundRect(p.x - w / 2 - u * 0.05, p.y - u * 0.36, u * 0.09, u * 0.3, u * 0.03); ctx.fill();
  roundRect(p.x + w / 2 - u * 0.04, p.y - u * 0.36, u * 0.09, u * 0.3, u * 0.03); ctx.fill();
  ctx.fillStyle = "#4b3a2e"; ctx.fillRect(p.x - w / 2, p.y - u * 0.12, u * 0.03, u * 0.12); ctx.fillRect(p.x + w / 2 - u * 0.03, p.y - u * 0.12, u * 0.03, u * 0.12);
  ctx.fillStyle = "#d9b77a"; roundRect(p.x - w * 0.42, p.y - u * 0.42, u * 0.16, u * 0.14, u * 0.03); ctx.fill();   // 靠垫
}

function drawLamp(x, z) {
  const p = proj(x, z), u = charH(p.s);
  ctx.fillStyle = "#2f3b40"; ctx.fillRect(p.x - u * 0.008, p.y - u * 0.75, u * 0.016, u * 0.75); ctx.fillRect(p.x - u * 0.06, p.y - u * 0.015, u * 0.12, u * 0.015);
  ctx.fillStyle = "#efe2c0"; poly([[p.x - u * 0.09, p.y - u * 0.72], [p.x + u * 0.09, p.y - u * 0.72], [p.x + u * 0.06, p.y - u * 0.86], [p.x - u * 0.06, p.y - u * 0.86]]);
}

function drawRug(x, z) {
  const p = proj(x, z), u = charH(p.s);
  ctx.fillStyle = "rgba(150,70,60,.35)"; ctx.beginPath(); ctx.ellipse(p.x, p.y - u * 0.05, u * 0.75, u * 0.13, 0, 0, Math.PI * 2); ctx.fill();
}

function lighting(t) {
  const d = darkness(hourNow());
  if (d <= 0) return;
  ctx.fillStyle = `rgba(10,14,30,${d})`; ctx.fillRect(0, 0, W, H);
  ctx.globalCompositeOperation = "lighter";
  for (const [x, z, k] of [[0.84, 0.6, 0.86], [0.92, 0.93, 0.66]]) {
    const p = proj(x, z), u = charH(p.s);
    const g = ctx.createRadialGradient(p.x, p.y - u * k, 0, p.x, p.y - u * k, u * 0.9);
    g.addColorStop(0, `rgba(255,200,120,${d * 0.55})`); g.addColorStop(1, "rgba(255,200,120,0)");
    ctx.fillStyle = g; ctx.fillRect(p.x - u, p.y - u * 2, u * 2, u * 2.2);
  }
  ctx.globalCompositeOperation = "source-over";
}

// ---------------------------------------------------------------- 画她（房间里的全身）
function mouthLevel(t) {
  if (!S || !S.speaking) return 0;
  const v = 0.5 + 0.5 * Math.sin(t * 17) * Math.sin(t * 6.1 + 1);
  return Math.max(0, Math.min(1, v * 1.2));
}
function blinking(t) {
  if (t > V.nextBlink) { V.blinkUntil = t + 0.12; V.nextBlink = t + 2.5 + Math.random() * 3; }
  return t < V.blinkUntil;
}

let girlBox = null;   // 点击她用
function drawGirl(t, pose, prop, turned = false) {
  // turned：原地转过头来和你说话（背对着的活动也转过身来，头微微歪着）
  const p = proj(V.x, V.z), u = charH(p.s);
  ctx.save(); ctx.translate(p.x, p.y); ctx.scale(u, u);
  const back = !turned && (pose === "stand_window" || pose === "sit_write" || (pose === "walk" && V.facing === -1) || pose === "stand_browse" || pose === "stand_tidy" ||
    pose === "sit_pc" || pose === "sit_vanity" || pose === "stand_cook" || pose === "stand_wardrobe" || pose === "stand_wash");   // 背对屏幕做的事
  const squat = pose === "squat_look";
  const sit = pose.startsWith("sit_") || squat;
  const fid = turned ? "" : fidget(t, pose);    // 待机的小动作（只是画面，不是事件）
  const bob = pose === "walk" ? Math.abs(Math.sin(V.walk)) * 0.012 : Math.sin(t * 1.6) * 0.003;
  // 影子
  ctx.fillStyle = "rgba(0,0,0,.18)"; ctx.beginPath(); ctx.ellipse(0, 0, 0.11, 0.022, 0, 0, Math.PI * 2); ctx.fill();
  if (pose.startsWith("lie_")) { drawLying(t, pose, fid); ctx.restore(); girlBox = { x: p.x - u * 0.45, y: p.y - u * 0.42, w: u * 0.9, h: u * 0.3 }; return; }
  const lift = squat ? 0.3 : sit ? 0.2 : 0;        // 坐下/蹲下：上半身降低
  ctx.translate(fid === "shift" ? Math.sin(t * 2) * 0.008 : 0, lift - bob);
  // 腿
  ctx.lineCap = "round"; ctx.strokeStyle = LEGS; ctx.lineWidth = 0.032;
  if (sit) {
    line(-0.035, -0.47, -0.05, -0.43); line(0.035, -0.47, 0.05, -0.43);
    const foot = squat ? -0.3 : -0.2;     // 蹲着：脚踩在地上
    line(-0.05, -0.43, -0.05, foot); line(0.05, -0.43, 0.05, foot);
    ctx.fillStyle = SHOE; ellipse(-0.055, foot, 0.03, 0.013); ellipse(0.055, foot, 0.03, 0.013);
  } else {
    const sw = pose === "walk" ? Math.sin(V.walk) * 0.05 : 0;
    line(-0.035, -0.45, -0.04 + sw, -0.01); line(0.035, -0.45, 0.04 - sw, -0.01);
    ctx.fillStyle = SHOE; ellipse(-0.04 + sw, -0.005, 0.03, 0.013); ellipse(0.04 - sw, -0.005, 0.03, 0.013);
  }
  // 长发（身后）
  if (!back) { ctx.fillStyle = HAIR; poly([[-0.085, -0.92], [0.085, -0.92], [0.1, -0.62], [-0.1, -0.62]]); }
  // 裙子（坐着时只到腰，下面画朝前的膝盖和腿面）
  ctx.fillStyle = DRESS;
  if (sit) {
    poly([[-0.075, -0.8], [0.075, -0.8], [0.1, -0.47], [-0.1, -0.47]]);
    ctx.fillStyle = "#3a5a70"; roundRect(-0.115, -0.5, 0.23, 0.075, 0.03); ctx.fill();   // 腿面（朝着你，透视缩短）
    ctx.fillStyle = DRESS; ellipse(-0.055, -0.43, 0.045, 0.022); ellipse(0.055, -0.43, 0.045, 0.022);   // 膝盖
  } else {
    poly([[-0.075, -0.8], [0.075, -0.8], [0.12, -0.41], [-0.12, -0.41]]);
  }
  ctx.fillStyle = TRIM; if (!back) poly([[-0.04, -0.8], [0.04, -0.8], [0, -0.76]]);
  // 手臂和道具
  const hands = handPose(pose, t);
  if (fid === "chin") hands.r = [0.035, -0.85];                                           // 托一下腮
  if (fid === "stretch") { hands.l = [-0.07, -1.1]; hands.r = [0.07, -1.1]; hands.prop = ""; }   // 伸个懒腰
  if (turned && S && S.gesture === "wave") hands.r = [0.13, -0.98 + Math.sin(t * 9) * 0.03];   // 挥手
  if (turned && S && S.gesture === "shy") { hands.l = [-0.02, -0.66]; hands.r = [0.02, -0.66]; }   // 害羞：手放在身前
  ctx.strokeStyle = SKIN; ctx.lineWidth = 0.026;
  for (const [sx, h] of [[-0.08, hands.l], [0.08, hands.r]]) {
    const ex = (sx + h[0]) / 2 + Math.sign(sx) * 0.03, ey = (-0.77 + h[1]) / 2;
    ctx.strokeStyle = DRESS; line(sx, -0.77, ex, ey);
    ctx.strokeStyle = SKIN; line(ex, ey, h[0], h[1]);
  }
  drawProp(fid === "stretch" ? "" : prop, hands, t);   // 拿什么只听世界状态的 prop（和以后的 UE5 端一致）
  // 头
  ctx.fillStyle = SKIN; ctx.fillRect(-0.018, -0.84, 0.036, 0.05);
  if (turned) {   // 歪头看着你
    ctx.translate(0, -0.84); ctx.rotate(-0.16 + Math.sin(t * 1.3) * 0.04); ctx.translate(0, 0.84);
  } else if (pose === "sit_chin" || fid === "chin") {   // 托着腮：头靠向手
    ctx.translate(0, -0.84); ctx.rotate(0.14); ctx.translate(0, 0.84);
  } else if (fid === "look") {                          // 抬头看看别处
    ctx.translate(0, -0.84); ctx.rotate(-0.12 * Math.sin(t * 0.8 + 1)); ctx.translate(0, 0.84);
  }
  if (back) {
    ctx.fillStyle = HAIR; circle(0, -0.9, 0.08); poly([[-0.085, -0.9], [0.085, -0.9], [0.1, -0.6], [-0.1, -0.6]]);
  } else {
    ctx.fillStyle = SKIN; circle(0, -0.9, 0.072);
    ctx.fillStyle = HAIR; ctx.beginPath(); ctx.arc(0, -0.905, 0.078, Math.PI * 1.05, Math.PI * 1.95); ctx.fill();
    poly([[-0.078, -0.92], [-0.02, -0.955], [-0.03, -0.91]]); poly([[0.078, -0.92], [0.02, -0.955], [0.035, -0.905]]);
    drawFaceSmall(t, pose, turned && S ? S.gesture : "");
    if (turned && S && S.thinking) {      // 想的时候头上冒三个点
      ctx.fillStyle = "rgba(255,255,255,.9)";
      for (let i = 0; i < 3; i++) { ctx.globalAlpha = 0.35 + 0.65 * ((Math.sin(t * 5 - i) + 1) / 2); circle(0.06 + i * 0.035, -1.03 - i * 0.02, 0.012); }
      ctx.globalAlpha = 1;
    }
  }
  ctx.restore();
  girlBox = { x: p.x - u * 0.15, y: p.y - u * (1 - lift + 0.02), w: u * 0.3, h: u * (1 - lift + 0.02) };
}

function handPose(pose, t) {
  switch (pose) {
    case "sit_read": return { l: [-0.04, -0.6], r: [0.04, -0.6], prop: "book" };
    case "sit_write": return { l: [-0.06, -0.62], r: [0.06, -0.64 + Math.sin(t * 8) * 0.005], prop: "" };
    case "stand_water": return { l: [-0.07, -0.5], r: [-0.12, -0.58], prop: "watering_can" };
    case "stand_browse": return { l: [-0.09, -0.52], r: [0.1, -0.92 + Math.sin(t) * 0.03], prop: "" };
    case "stand_tidy": return { l: [-0.12, -0.6 + Math.sin(t * 2) * 0.02], r: [0.12, -0.6 - Math.sin(t * 2) * 0.02], prop: "" };
    case "stand_window": return { l: [-0.07, -0.5], r: [0.07, -0.5], prop: "" };
    case "sit_rest": return { l: [-0.09, -0.48], r: [0.09, -0.48], prop: "" };
    case "sit_chin": return { l: [-0.04, -0.62], r: [0.035, -0.85], prop: "" };
    case "sit_phone": return { l: [-0.025, -0.66], r: [0.025, -0.66 + Math.sin(t * 3) * 0.003], prop: "phone" };
    case "sit_hug": return { l: [-0.06, -0.6], r: [0.06, -0.6], prop: "pillow" };
    case "stand_read": return { l: [-0.04, -0.62], r: [0.04, -0.62], prop: "book" };
    case "stand_stretch": { const k = Math.sin(t * 1.2) * 0.03; return { l: [-0.07, -1.12 + k], r: [0.07, -1.12 + k], prop: "" }; }
    case "squat_look": return { l: [-0.05, -0.5], r: [0.12, -0.62 + Math.sin(t) * 0.01], prop: "" };
    case "walk": { const a = Math.sin(V.walk) * 0.04; return { l: [-0.1 - a, -0.5], r: [0.1 + a, -0.5], prop: "" }; }
    default: return { l: [-0.1, -0.5], r: [0.1, -0.5], prop: "" };
  }
}

function drawProp(prop, hands, t) {
  if (prop === "book") {
    ctx.fillStyle = "#8b3a3a"; ctx.fillRect(-0.065, -0.66, 0.13, 0.085);
    ctx.fillStyle = "#f4efe2"; ctx.fillRect(-0.06, -0.655, 0.055, 0.075); ctx.fillRect(0.005, -0.655, 0.055, 0.075);
  } else if (prop === "watering_can") {
    const [x, y] = hands.r;
    ctx.fillStyle = "#6f8f86"; ctx.fillRect(x - 0.04, y - 0.02, 0.07, 0.06);
    ctx.strokeStyle = "#6f8f86"; ctx.lineWidth = 0.012; line(x - 0.04, y, x - 0.1, y - 0.04);
    ctx.fillStyle = "rgba(140,190,230,.8)";
    for (let i = 0; i < 4; i++) { const k = (t * 1.6 + i / 4) % 1; circle(x - 0.1 - k * 0.04, y - 0.04 + k * 0.12, 0.006); }
  } else if (prop === "phone") {
    const [x, y] = [(hands.l[0] + hands.r[0]) / 2, (hands.l[1] + hands.r[1]) / 2];
    ctx.fillStyle = "#22252c"; ctx.fillRect(x - 0.022, y - 0.045, 0.044, 0.07);
    ctx.fillStyle = `rgba(150,200,255,${0.75 + Math.sin(t * 2) * 0.1})`; ctx.fillRect(x - 0.017, y - 0.04, 0.034, 0.058);
  } else if (prop === "pillow") {
    ctx.fillStyle = "#d9b46a"; roundRect(-0.075, -0.68, 0.15, 0.12, 0.03); ctx.fill();
  } else if (prop === "pen") {
    const [x, y] = hands.r;
    ctx.strokeStyle = "#3b3550"; ctx.lineWidth = 0.008; ctx.lineCap = "round";
    line(x, y, x + 0.025, y - 0.05);
  }
}

function drawFaceSmall(t, pose, g = "") {
  // g：她这句话配的动作（笑、害羞、嘟嘴……）
  const closed = blinking(t) || (pose === "sit_rest" || pose === "stand_stretch") && Math.sin(t * 0.3) > 0.7;
  const down = !g && ["sit_read", "stand_read", "sit_phone", "squat_look", "sit_write"].includes(pose);   // 看着手上的东西
  ctx.fillStyle = "#2a2230"; ctx.strokeStyle = "#2a2230"; ctx.lineWidth = 0.006; ctx.lineCap = "round";
  if (g === "laugh") {           // 笑眯眯
    for (const x of [-0.024, 0.024]) { ctx.beginPath(); ctx.arc(x, -0.89, 0.011, 1.1 * Math.PI, 1.9 * Math.PI); ctx.stroke(); }
  } else if (g === "shy") {      // 害羞：眼睛往下看
    ellipse(-0.024, -0.89, 0.008, 0.007); ellipse(0.024, -0.89, 0.008, 0.007);
  } else if (g === "pout") {     // 嘟嘴：眯着一只眼
    ellipse(-0.024, -0.895, 0.009, 0.012); ctx.fillRect(0.013, -0.895, 0.022, 0.004);
  } else if (down && !closed) {  // 往下看
    ellipse(-0.024, -0.887, 0.008, 0.008); ellipse(0.024, -0.887, 0.008, 0.008);
  } else if (closed) { ctx.fillRect(-0.035, -0.895, 0.022, 0.004); ctx.fillRect(0.013, -0.895, 0.022, 0.004); }
  else { ellipse(-0.024, -0.895, 0.009, 0.012); ellipse(0.024, -0.895, 0.009, 0.012); }
  ctx.fillStyle = g === "shy" ? "rgba(235,110,120,.75)" : "rgba(230,140,140,.45)";
  const blush = g === "shy" ? 0.017 : g === "pout" ? 0.015 : 0.012;
  circle(-0.042, -0.875, blush); circle(0.042, -0.875, blush);
  const m = mouthLevel(t);
  ctx.fillStyle = "#a5525a";
  if (g === "pout" && m <= 0.3) { ellipse(0.004, -0.862, 0.006, 0.006); }
  else if (g === "laugh" && m <= 0.08) { ctx.beginPath(); ctx.arc(0, -0.868, 0.012, 0.1 * Math.PI, 0.9 * Math.PI); ctx.fill(); }
  else if (m > 0.08) ellipse(0, -0.862, 0.011, 0.004 + m * 0.009); else ctx.fillRect(-0.01, -0.863, 0.02, 0.003);
}

function drawLying(t, pose, fid) {
  // 侧躺在沙发坐垫上：头在左扶手边，脚朝右（旋转后身体沿 x 从 -0.9 到 0，平移到沙发中间）
  // lie_sleep 闭着眼、冒 z；lie_rest 醒着躺着；lie_phone 举着手机看
  const asleep = pose === "lie_sleep";
  ctx.save(); ctx.translate(0.42, -0.3); ctx.scale(0.88, 0.88); ctx.rotate(-Math.PI / 2 + 0.04);
  ctx.fillStyle = DRESS; poly([[-0.075, -0.8], [0.075, -0.8], [0.11, -0.4], [-0.11, -0.4]]);
  ctx.strokeStyle = LEGS; ctx.lineWidth = 0.032; ctx.lineCap = "round";
  const kick = pose === "lie_rest" ? Math.max(0, Math.sin(t * 0.7)) * 0.04 : 0;   // 醒着时脚会晃一晃
  line(-0.03, -0.42, -0.03 - kick, -0.05); line(0.03, -0.42, 0.03, -0.05);
  ctx.fillStyle = HAIR; poly([[-0.085, -0.92], [0.085, -0.92], [0.1, -0.7], [-0.1, -0.7]]);
  ctx.fillStyle = SKIN; circle(0, -0.9, 0.072);
  ctx.fillStyle = HAIR; ctx.beginPath(); ctx.arc(0, -0.905, 0.078, Math.PI * 1.05, Math.PI * 1.95); ctx.fill();
  ctx.fillStyle = "#2a2230";
  if (asleep || blinking(t)) { ctx.fillRect(-0.035, -0.895, 0.022, 0.004); ctx.fillRect(0.013, -0.895, 0.022, 0.004); }
  else { ellipse(-0.024, -0.893, 0.009, 0.011); ellipse(0.024, -0.893, 0.009, 0.011); }
  if (pose === "lie_phone") {      // 手举着手机在脸前
    ctx.strokeStyle = SKIN; ctx.lineWidth = 0.026; line(0.07, -0.75, 0.16, -0.86);
    ctx.fillStyle = "#22252c"; ctx.fillRect(0.14, -0.93, 0.05, 0.08);
    ctx.fillStyle = `rgba(150,200,255,${0.75 + Math.sin(t * 2) * 0.1})`; ctx.fillRect(0.146, -0.925, 0.038, 0.068);
  } else if (pose === "lie_rest" && fid !== "look") {   // 手枕在头下
    ctx.strokeStyle = SKIN; ctx.lineWidth = 0.026; line(-0.07, -0.8, -0.1, -0.95);
  }
  ctx.restore();
  if (asleep) {
    ctx.fillStyle = "rgba(240,240,255,.8)"; ctx.font = "bold 0.06px sans-serif";
    for (let i = 0; i < 3; i++) { const k = (t * 0.4 + i / 3) % 1; ctx.globalAlpha = 1 - k; ctx.fillText("z", -0.36 + k * 0.08, -0.45 - k * 0.25); }
    ctx.globalAlpha = 1;
  }
}

// 待机的小动作：做一件事的时候，隔一会儿托一下腮、抬头看看别处、伸个懒腰、挪一挪。
// 只是画面上的小变化（不是她做的事，不记事件、不进时间线）；哪一刻做什么按时间算，同一时刻每次画都一样
function fidget(t, pose) {
  if (!S || S.phase !== "living" || S.move || pose === "walk" || pose === "lie_sleep" || pose === "stand_stretch") return "";
  const slot = Math.floor(t / 30), r = (x) => { const v = Math.sin(x * 12.9898 + 78.233) * 43758.5453; return v - Math.floor(v); };
  if (r(slot) < 0.4) return "";                       // 这半分钟里没有小动作
  const start = slot * 30 + 4 + r(slot + 0.5) * 20, dur = 3 + r(slot + 0.7) * 3;
  if (t < start || t > start + dur) return "";
  const kinds = pose.startsWith("lie_") ? ["look"] : pose.startsWith("sit_") ? ["chin", "look", "stretch", "shift"] : ["look", "stretch", "shift"];
  const k = kinds[Math.floor(r(slot + 0.9) * kinds.length)];
  return k === "chin" && pose === "sit_chin" ? "look" : k;
}

// ---------------------------------------------------------------- 凑到屏幕前（身体前倾靠近你）
function drawLeanIn(t, k) {
  // k: 0→1 靠近的程度。她从屏幕前站着，到上身前倾凑近你：头变大、往前探、歪着头，双手背在身后。
  ctx.fillStyle = `rgba(12,14,18,${0.22 * k})`; ctx.fillRect(0, 0, W, H);
  const R = Math.min(H * 0.15, W * 0.13) * (0.6 + 0.4 * k);
  const sway = Math.sin(t * 0.9) * R * 0.08;                    // 轻轻左右晃
  const bounce = Math.abs(Math.sin(t * 1.8)) * R * 0.03;        // 一点点雀跃
  const cx = W / 2 + sway, cy = H * (0.6 - 0.16 * k) - bounce;   // 越靠近，头越往前上方探
  const tilt = -0.18 * k + Math.sin(t * 0.9 + 0.6) * 0.05;      // 歪头
  ctx.save();
  ctx.globalAlpha = Math.min(1, k * 1.4);
  // 身体：前倾 → 肩宽、往下收窄（透视），裙子一直到画面外
  ctx.save(); ctx.translate(cx, cy + R * 0.8); ctx.rotate(-tilt * 0.3);
  ctx.fillStyle = HAIR; roundRect(-R * 1.0, -R * 1.2, R * 2.0, R * 2.3, R * 0.8); ctx.fill();          // 身后的长发
  ctx.fillStyle = DRESS;
  ctx.beginPath(); ctx.moveTo(-R * 1.25, R * 0.35); ctx.quadraticCurveTo(-R * 1.2, -R * 0.1, -R * 0.55, -R * 0.15);
  ctx.lineTo(R * 0.55, -R * 0.15); ctx.quadraticCurveTo(R * 1.2, -R * 0.1, R * 1.25, R * 0.35);
  ctx.lineTo(R * 0.5, H); ctx.lineTo(-R * 0.5, H); ctx.closePath(); ctx.fill();   // 前倾：肩膀离你近、腰远，往下收得很窄
  ctx.fillStyle = TRIM; poly([[-R * 0.4, -R * 0.15], [R * 0.4, -R * 0.15], [0, R * 0.35]]);
  ctx.fillStyle = SKIN; poly([[-R * 0.2, -R * 0.3], [R * 0.2, -R * 0.3], [R * 0.16, -R * 0.1], [0, R * 0.12], [-R * 0.16, -R * 0.1]]);
  // 双手背在身后：只看得到一点手肘
  ctx.fillStyle = DRESS; ellipse(-R * 1.18, R * 0.6, R * 0.18, R * 0.3); ellipse(R * 1.18, R * 0.6, R * 0.18, R * 0.3);
  // 垂到胸前的两缕头发
  ctx.fillStyle = HAIR;
  poly([[-R * 0.78, -R * 0.4], [-R * 0.5, -R * 0.4], [-R * 0.6, R * 0.9], [-R * 0.85, R * 0.75]]);
  poly([[R * 0.78, -R * 0.4], [R * 0.5, -R * 0.4], [R * 0.6, R * 0.9], [R * 0.85, R * 0.75]]);
  ctx.restore();
  // 头
  ctx.translate(cx, cy); ctx.rotate(tilt);
  ctx.fillStyle = HAIR; ctx.beginPath(); ctx.ellipse(0, -R * 0.05, R * 1.02, R * 1.08, 0, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = SKIN; ctx.beginPath(); ctx.ellipse(0, R * 0.05, R * 0.82, R * 0.9, 0, 0, Math.PI * 2); ctx.fill();
  // 眼睛：看向屏幕外的观察点（不是看见了你）。不说话时偶尔笑眯眯
  const smile = !(S && S.speaking) && !(S && S.thinking) && Math.sin(t * 0.7) > 0.55;
  const closed = blinking(t);
  const look = S && S.thinking ? [R * 0.07, -R * 0.09] : [0, 0];
  for (const sx of [-1, 1]) {
    const ex = sx * R * 0.33, ey = R * 0.05;
    ctx.strokeStyle = "#2a2230"; ctx.lineWidth = R * 0.05; ctx.lineCap = "round";
    if (smile) { ctx.beginPath(); ctx.arc(ex, ey + R * 0.06, R * 0.12, 1.15 * Math.PI, 1.85 * Math.PI); ctx.stroke(); continue; }
    if (closed) { ctx.beginPath(); ctx.arc(ex, ey, R * 0.12, 0.15 * Math.PI, 0.85 * Math.PI); ctx.stroke(); continue; }
    ctx.fillStyle = "#fbfaf7"; ctx.beginPath(); ctx.ellipse(ex, ey, R * 0.15, R * 0.17, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#3a2f45"; ctx.beginPath(); ctx.ellipse(ex + look[0], ey + look[1] + R * 0.02, R * 0.11, R * 0.13, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#151018"; circle(ex + look[0], ey + look[1] + R * 0.03, R * 0.055);
    ctx.fillStyle = "#fff"; circle(ex + look[0] - R * 0.04, ey + look[1] - R * 0.04, R * 0.035); circle(ex + look[0] + R * 0.04, ey + look[1] + R * 0.06, R * 0.015);
    ctx.strokeStyle = "#1c1820"; ctx.lineWidth = R * 0.035; ctx.beginPath(); ctx.ellipse(ex, ey, R * 0.15, R * 0.17, 0, Math.PI * 1.1, Math.PI * 1.9); ctx.stroke();
  }
  // 远山眉
  ctx.strokeStyle = "rgba(40,45,60,.75)"; ctx.lineWidth = R * 0.035;
  for (const sx of [-1, 1]) { ctx.beginPath(); ctx.moveTo(sx * R * 0.18, -R * 0.2); ctx.quadraticCurveTo(sx * R * 0.33, -R * 0.29, sx * R * 0.5, -R * 0.22); ctx.stroke(); }
  // 腮红
  ctx.fillStyle = "rgba(235,140,150,.42)"; ctx.beginPath(); ctx.ellipse(-R * 0.5, R * 0.33, R * 0.15, R * 0.09, 0, 0, Math.PI * 2); ctx.fill();
  ctx.beginPath(); ctx.ellipse(R * 0.5, R * 0.33, R * 0.15, R * 0.09, 0, 0, Math.PI * 2); ctx.fill();
  // 嘴
  const m = mouthLevel(t);
  if (m > 0.08) { ctx.fillStyle = "#a5525a"; ctx.beginPath(); ctx.ellipse(0, R * 0.5, R * 0.08, R * (0.03 + 0.07 * m), 0, 0, Math.PI * 2); ctx.fill(); }
  else { ctx.strokeStyle = "#a5525a"; ctx.lineWidth = R * 0.035; ctx.beginPath(); ctx.arc(0, R * 0.41, R * 0.09, 0.2 * Math.PI, 0.8 * Math.PI); ctx.stroke(); }
  // 刘海和一根翘起来的呆毛
  ctx.fillStyle = HAIR; ctx.beginPath(); ctx.ellipse(0, -R * 0.42, R * 0.92, R * 0.55, 0, Math.PI, Math.PI * 2); ctx.fill();
  for (let i = -3; i <= 3; i++) poly([[i * R * 0.24 - R * 0.14, -R * 0.5], [i * R * 0.24 + R * 0.14, -R * 0.5], [i * R * 0.24 + R * 0.02, -R * (0.18 + (i % 2 ? 0.05 : 0))]]);
  ctx.strokeStyle = HAIR; ctx.lineWidth = R * 0.06; ctx.beginPath(); ctx.moveTo(R * 0.05, -R * 1.05);
  ctx.quadraticCurveTo(R * 0.25 + Math.sin(t * 3) * R * 0.05, -R * 1.45, R * 0.35, -R * 1.25); ctx.stroke();
  ctx.restore();
  if (S && S.thinking) { ctx.fillStyle = "rgba(255,255,255,.85)"; for (let i = 0; i < 3; i++) { ctx.globalAlpha = 0.4 + 0.6 * ((Math.sin(t * 5 - i) + 1) / 2); circle(cx + R * 1.15 + i * R * 0.2, cy - R * 1.1, R * 0.06); } ctx.globalAlpha = 1; }
  girlBox = { x: cx - R * 1.3, y: cy - R * 1.2, w: R * 2.6, h: H - (cy - R * 1.2) };
}

// ---------------------------------------------------------------- 每一帧
function frame(ts) {
  requestAnimationFrame(frame);
  if (ts - lastDraw < 1000 / FPS - 2) return;
  lastDraw = ts;
  const t = performance.now() / 1000, dt = Math.min(0.1, t - V.lastT);
  V.lastT = t;
  ctx = roomCtx;
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  ctx.clearRect(0, 0, W, H);
  if (!S || !hello) { ctx.fillStyle = "#101418"; ctx.fillRect(0, 0, W, H); return; }
  // 她现在该在哪：走路时按后台给的起止时间插值（渲染端只负责“走得像”，到达时刻以后台为准）
  let pose = S.pose, tx, tz;
  const now = serverNow();
  if (S.move && now < S.move.end) {
    const a = spotPos(S.move.from), b = spotPos(S.move.to);
    const k = Math.max(0, Math.min(1, (now - S.move.start) / Math.max(0.1, S.move.end - S.move.start)));
    const e = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2;
    tx = a.x + (b.x - a.x) * e; tz = a.z + (b.z - a.z) * e; pose = "walk";
    V.facing = b.z > a.z + 0.05 ? -1 : 1;
  } else {
    const p = spotPos(S.spot); tx = p.x; tz = p.z;
    if (pose === "walk") pose = "stand";
  }
  if (!V.init) { V.x = tx; V.z = tz; V.init = true; }
  const moved = Math.hypot(tx - V.x, tz - V.z);
  V.x += (tx - V.x) * Math.min(1, dt * 10); V.z += (tz - V.z) * Math.min(1, dt * 10);
  if (pose === "walk" || moved > 0.004) V.walk += dt * 9;
  const zoomTarget = S.phase === "at_screen" && S.pose === "lean_in" ? 1 : 0;
  V.zoom += Math.sign(zoomTarget - V.zoom) * Math.min(Math.abs(zoomTarget - V.zoom), dt * 1.4);
  drawRoom(t);
  const items = furniture();
  for (const f of items.filter((f) => f.under)) f.draw();
  const turned = S.phase === "turned";
  const bodyPose = S.phase === "at_screen" ? "stand" : turned ? (S.base_pose || "stand") : pose;
  const girl = { z: V.z, draw: () => drawGirl(t, bodyPose, S.prop, turned || S.phase === "at_screen") };
  for (const f of [...items.filter((f) => !f.under), girl].sort((a, b) => b.z - a.z)) f.draw();
  lighting(t);
  ctx = nearCtx;
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  if (nearDirty) { ctx.clearRect(0, 0, W, H); nearDirty = false; }   // 没有近景时这层保持空白，不重画
  if (V.zoom > 0.001) nearDirty = true;
  if (V.zoom > 0.01) {          // 她贴近时房间渐渐虚掉
    const sc = small.getContext("2d");
    sc.clearRect(0, 0, small.width, small.height);
    sc.drawImage(cv, 0, 0, small.width, small.height);
    ctx.globalAlpha = Math.min(1, V.zoom * 1.2) * 0.85; ctx.imageSmoothingEnabled = true;
    ctx.drawImage(small, 0, 0, W, H);
    ctx.globalAlpha = 1;
  }
  if (V.zoom > 0.001) drawLeanIn(t, V.zoom < 0.5 ? 2 * V.zoom * V.zoom : 1 - (-2 * V.zoom + 2) ** 2 / 2);
  ctx = roomCtx;
  updateSubtitle(now);
}

function updateSubtitle(now) {
  const box = $("#subtitle");
  const u = S && S.utterance;
  if (!u || S.phase === "returning" || S.phase === "living" || now < u.started) { box.hidden = true; return; }   // 走到了才开口
  let text = u.text;
  if (!u.voice && u.duration > 0) {
    const k = Math.max(0, Math.min(1, (now - u.started) / u.duration));
    text = text.slice(0, Math.max(1, Math.ceil(text.length * k)));
  }
  if (text.length > 160) text = "…" + text.slice(-160);
  if (box.textContent !== text) box.textContent = text;
  box.hidden = false;
}

function updateHud() {
  if (!S) return;
  const act = S.activity || {};
  const what = {
    turned: S.thinking ? "转过头来，在想怎么回答你…" : S.speaking ? "转过头来和你说话" : "转过头来看着你这边",
    approaching: "想凑近了说，走到屏幕前来",
    at_screen: S.thinking ? "在想怎么回答你…" : S.speaking ? (S.pose === "lean_in" ? "凑到屏幕前和你说话" : "在屏幕前和你说话") : "在屏幕前看着你这边",
    returning: "回去继续" + (act.doing || ""),
  }[S.phase] || act.text || "";
  $("#hud-what").textContent = what;
  const mind = S.mind || {};
  $("#hud-note").textContent = !S.life_running ? "日常已暂停（设置里可以打开）"
    : mind.recalling ? "在回想你不在的那段时间…" : mind.thinking && S.phase === "living" ? "在想接下来做什么…" : "";
}

// ---------------------------------------------------------------- 交互
cv.addEventListener("mousemove", (e) => {
  const b = girlBox, over = b && e.clientX >= b.x && e.clientX <= b.x + b.w && e.clientY >= b.y && e.clientY <= b.y + b.h;
  cv.style.cursor = over ? "pointer" : "default";
});
cv.addEventListener("click", (e) => {
  const b = girlBox;
  if (b && e.clientX >= b.x && e.clientX <= b.x + b.w && e.clientY >= b.y && e.clientY <= b.y + b.h && ws && connected) {
    if (settings && !settings.enabled) return toast("屏幕小世界关着（右上角“设置”里可以打开）", true);
    ws.send(JSON.stringify({ type: "call" }));
  }
});

$("#chat").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = $("#chat-input"), text = input.value.trim();
  if (!text) return;
  input.value = ""; $("#chat-send").disabled = true;
  try {
    const r = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message: text }) });
    if (!r.ok) {
      let msg = "发送失败（" + r.status + "）";
      try { msg = (await r.json()).detail || msg; } catch { /* 不是 JSON */ }
      throw new Error(msg);
    }
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
        if (!chunk.startsWith("data: ")) continue;
        const ev = JSON.parse(chunk.slice(6));
        if (ev.type === "done" && !ev.ok && ev.error) toast("没回答成功：" + ev.error, true);
      }
    }
  } catch (err) {
    toast(err.message, true);
  } finally { $("#chat-send").disabled = false; input.focus(); }
});

async function loadToday() {
  try {
    const r = await (await fetch("/api/world")).json();
    const ul = $("#today-list");
    const box = ul.closest(".panel") || ul;
    // 正在往上翻看早的事时，刷新不把人拽回最下面
    const stick = !box.dataset.seen || box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    ul.innerHTML = "";
    // 按时间从上往下：早的在上，最新的在最下面（和聊天一样），打开时直接停在最新那条
    const evs = (r.today || []).slice();
    if (!evs.length) { const li = document.createElement("li"); li.textContent = "今天还没有记录。"; ul.append(li); }
    for (const ev of evs) {
      const li = document.createElement("li");
      const tm = new Date(ev.t * 1000).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false });
      li.textContent = `${tm} ${ev.text}`;
      if (ev.mode === "offline_inferred") { const s = document.createElement("span"); s.className = "tag"; s.textContent = "离线推演"; li.append(s); }
      if (ev.tell) { const s = document.createElement("span"); s.className = "tag"; s.textContent = "想跟你说"; li.append(s); }
      if (ev.kind === "interaction") { const s = document.createElement("span"); s.className = "tag"; s.textContent = "和你"; li.append(s); }
      ul.append(li);
    }
    if (stick) box.scrollTop = box.scrollHeight;
    box.dataset.seen = "1";
  } catch { /* 下次再试 */ }
}

async function loadSettings() {
  try {
    const r = await (await fetch("/api/world")).json();
    settings = r.settings;
    $("#set-enabled").checked = settings.enabled; $("#set-closeup").checked = settings.closeup; $("#set-life").checked = settings.life_running;
    renderShare(r.share, r.state);
    if (r.error) banner(r.error);
  } catch { /* 连接断开时由 WebSocket 那边提示 */ }
}

// ---------------------------------------------------------------- 她心里的事（只显示，不能设置）
function hm(t) { return new Date(t * 1000).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false }); }
function renderShare(sh, state) {
  const st = sh && sh.status, mind = (state && state.mind) || {};
  const parts = [];
  if (mind.recalling) parts.push("她在回想远黛没运行那段时间做了什么…");
  else if (mind.thinking) parts.push("她在想接下来做什么…");
  else if (state && state.activity) parts.push(`她现在：${state.activity.text}，打算做到 ${hm(state.activity.ends)} 左右`);
  if (mind.error) parts.push((mind.error_at ? hm(mind.error_at) + " " : "刚才") + "想下一件事时没接上模型（" + mind.error + "），她先接着做手上的事，过一会儿再想");
  if (st) {
    if (st.urges.length) parts.push("她记着想跟你说：" + st.urges.map((u) => `${u.text}（${hm(u.t)}）`).join("；"));
    parts.push((st.can ? "" : "现在不说：") + st.reason);
    if (st.last) parts.push(`上次主动说是 ${hm(st.last)}：“${st.last_text.slice(0, 40)}”`);
  }
  $("#share-status").textContent = parts.join("。\n") + (parts.length ? "。" : "");
}
for (const [id, key] of [["#set-enabled", "enabled"], ["#set-closeup", "closeup"], ["#set-life", "life_running"]]) {
  $(id).addEventListener("change", async (e) => {
    try {
      const r = await fetch("/api/world/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ [key]: e.target.checked }) });
      if (!r.ok) throw new Error("保存失败（" + r.status + "）");
      settings = (await r.json()).settings;
    } catch (err) { toast(err.message, true); e.target.checked = !e.target.checked; }
  });
}
let shareTimer = null;
function togglePanel(id) {
  for (const p of ["#panel-today", "#panel-settings"]) if (p !== id) $(p).hidden = true;
  $(id).hidden = !$(id).hidden;
  if (!$(id).hidden) delete $(id).dataset.seen;  // 每次打开都从最新那条看起
  $("#tools").classList.toggle("show", !$(id).hidden);
  if (!$(id).hidden) (id === "#panel-today" ? loadToday : loadSettings)();
  clearInterval(shareTimer);
  if (id === "#panel-settings" && !$(id).hidden) shareTimer = setInterval(loadSettings, 15000);   // 状态一行跟着变
}
$("#btn-today").addEventListener("click", () => togglePanel("#panel-today"));
$("#btn-settings").addEventListener("click", () => togglePanel("#panel-settings"));
$("#btn-full").addEventListener("click", () => {
  if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen().catch(() => toast("这个浏览器不让全屏，可以按 F11", true));
});
$("#world-url").textContent = location.origin + "/world";

// ---------------------------------------------------------------- 画图小工具
function poly(pts) { ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]); for (const p of pts.slice(1)) ctx.lineTo(p[0], p[1]); ctx.closePath(); ctx.fill(); }
function line(a, b, c, d) { ctx.beginPath(); ctx.moveTo(a, b); ctx.lineTo(c, d); ctx.stroke(); }
function circle(x, y, r) { ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill(); }
function ellipse(x, y, rx, ry) { ctx.beginPath(); ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2); ctx.fill(); }
function roundRect(x, y, w, h, r) { ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath(); }

function resize() {
  DPR = Math.min(2, window.devicePixelRatio || 1);
  W = window.innerWidth; H = window.innerHeight;
  for (const c of [cv, nearCv]) { c.width = Math.round(W * DPR); c.height = Math.round(H * DPR); }
  small.width = Math.max(1, Math.round(W / 10)); small.height = Math.max(1, Math.round(H / 10));
}
window.addEventListener("resize", resize);
resize();
loadSettings();
connect();
requestAnimationFrame(frame);
