import * as THREE from 'three';
import { GLTFLoader } from './vendor/GLTFLoader.js';
import { RoomEnvironment } from './vendor/RoomEnvironment.js';
import { Reflector } from './vendor/Reflector.js';

const canvas = document.querySelector('#scene');
const viewport = document.querySelector('#viewport');
const loading = document.querySelector('#loading');
const loadingText = document.querySelector('#loading-text');
const status = document.querySelector('#status');
const panel = document.querySelector('#asset-panel');
const caption = document.querySelector('#caption');
const tools = document.querySelector('#scene-tools');
const buttons = [...document.querySelectorAll('.room-button')];
const rooms = {
  bedroom: {camera: 'bedroom_main', name: '卧室', description: '推开门，江景就在窗前。', views: [
    {name: '全景'}, {name: '床边', loc: [4.55, 4.2, 1.3], look: [6.0, 6.0, 0.65], lens: 32},
    {name: '窗前', loc: [4.4, 3.9, 1.35], look: [7.6, 4.6, 1.35], lens: 22},
    {name: '梳妆台', loc: [6.1, 4.2, 1.45], look: [6.1, 2.68, 1.2], lens: 24}]},
  living: {camera: 'living_main', name: '客厅', description: '坐下来，看看窗外的江。', views: [
    {name: '全景'}, {name: '沙发', loc: [6.85, 7.45, 1.5], look: [4.6, 10.6, 0.8], lens: 24}]},
  kitchen: {camera: 'kitchen_main', name: '厨房', description: '开放式厨房，日常的烟火气。', views: [
    {name: '全景'}, {name: '吧台', loc: [3.0, 6.7, 1.45], look: [1.4, 9.2, 1.0], lens: 24},
    {name: '水槽', loc: [2.4, 9.8, 1.45], look: [1.3, 10.65, .92], lens: 28}]},
  bath: {camera: 'bath_main', name: '景观浴室', description: '临窗的浴缸，留给慢下来的时光。', views: [
    {name: '全景'}, {name: '浴缸', loc: [4.55, 1.35, 1.55], look: [7.6, 1.25, 0.65], lens: 22},
    {name: '洗漱区', loc: [6.55, 2.2, 1.5], look: [3.4, 0.6, 1.0], lens: 22},
    {name: '洗手台', loc: [6.3, 1.85, 1.45], look: [5.35, .3, 1.35], lens: 24}]},
  hall: {camera: 'hall_entry', name: '玄关', description: '从这里回家，走向客厅。', views: [
    {name: '入户'}, {name: '回望', loc: [2.4, 5.4, 1.45], look: [0.2, 4.3, 1.05], lens: 22},
    {name: '玄关镜', loc: [1.45, 3.5, 1.5], look: [.06, 3.25, 1.45], lens: 24}]},
  closet: {camera: 'closet_main', name: '衣帽间', description: '把喜欢的衣服好好收起来。', views: [
    {name: '全景'}, {name: '衣柜', loc: [1.6, 2.5, 1.5], look: [1.35, 0.35, 1.22], lens: 22},
    {name: '穿衣镜', loc: [1.25, 1.3, 1.35], look: [3.1, 1.2, .95], lens: 20}]},
};
let renderer, scene, model, camera, baseRotation, baseFov = 45, current = 'bedroom';
let roomMirror;
let hemi, daylight, fill, environmentTexture, warmLights = [], lampMaterials = new Set(), reflectiveMaterials = new Set(), skyMaterial, skyReference;
let currentTime = 'dusk', timeSerial = 0, skyTextures = {};
let yaw = 0, pitch = 0, zoom = 1, pointer = null, pinch = null, queued = false, loadSerial = 0;
const activePointers = new Map();
const times = {
  day: {label: '白天', hemi: 0.95, sun: 1.05, fill: 0.32, warm: 0.08, lamp: 0.1, env: 0.32, sky: 1.6},
  dusk: {label: '傍晚', hemi: 0.7, sun: 0.9, fill: 0.28, warm: 0.18, lamp: 2, env: 0.22, sky: 1.6},
  night: {label: '夜晚', hemi: 0.35, sun: 0.25, fill: 0.18, warm: 0.9, lamp: 4, env: 0.1, sky: 1.1},
};

function makeWood() {
  // Blender 程序木纹不能直接进 glTF；用很轻的网页纹理补回地板方向和接缝。
  const tile = document.createElement('canvas'); tile.width = 1024; tile.height = 384;
  const c = tile.getContext('2d');
  const colors = ['#dec0a3', '#e5c9ad', '#dbbb9d', '#e2c5a8', '#dcbda0', '#e6cbb1'];
  for (let row = 0; row < 6; row++) {
    const y = row * 64;
    c.fillStyle = colors[row]; c.fillRect(0, y, 1024, 64);
    c.strokeStyle = 'rgba(117,75,52,.12)'; c.lineWidth = 1;
    c.beginPath(); c.moveTo(0, y + 0.5); c.lineTo(1024, y + 0.5); c.stroke();
    const joint = (row * 237 + 100) % 1024;
    c.beginPath(); c.moveTo(joint, y); c.lineTo(joint, y + 64); c.stroke();
    c.strokeStyle = 'rgba(122,84,59,.035)';
    for (let n = 1; n < 12; n++) {
      const yy = y + n * 5 + (row * 3 + n * 7) % 4;
      c.beginPath(); c.moveTo(0, yy); c.bezierCurveTo(280, yy + 2, 680, yy - 2, 1024, yy + 1); c.stroke();
    }
  }
  const texture = new THREE.CanvasTexture(tile);
  texture.encoding = THREE.sRGBEncoding;
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.anisotropy = 4;
  return texture;
}
function makeFabricBump() {
  // glTF 无法携带 Blender 的程序织物；细微凹凸替代，不改变原有布料颜色。
  const tile = document.createElement('canvas'); tile.width = tile.height = 256;
  const ctx = tile.getContext('2d');
  ctx.fillStyle = '#808080'; ctx.fillRect(0, 0, 256, 256);
  for (let i = 0; i < 256; i += 4) {
    ctx.fillStyle = 'rgba(255,255,255,.12)'; ctx.fillRect(i, 0, 1, 256);
    ctx.fillStyle = 'rgba(0,0,0,.10)'; ctx.fillRect(0, i + 2, 256, 1);
  }
  const texture = new THREE.CanvasTexture(tile);
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.anisotropy = 4;
  return texture;
}
function makePlushBump() {
  const tile = document.createElement('canvas'); tile.width = tile.height = 256;
  const ctx = tile.getContext('2d'), image = ctx.createImageData(256, 256);
  let seed = 731;
  for (let i = 0; i < image.data.length; i += 4) {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    const shade = 100 + (seed >>> 27);
    image.data[i] = image.data[i + 1] = image.data[i + 2] = shade;
    image.data[i + 3] = 255;
  }
  ctx.putImageData(image, 0, 0);
  const texture = new THREE.CanvasTexture(tile);
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.anisotropy = 4;
  return texture;
}
function addFabricUV(mesh) {
  const geometry = mesh.geometry.clone();
  const positions = geometry.getAttribute('position');
  const normals = geometry.getAttribute('normal');
  if (!positions || !normals) { geometry.dispose(); return; }
  const uv = new Float32Array(positions.count * 2);
  for (let i = 0; i < positions.count; i++) {
    const x = positions.getX(i), y = positions.getY(i), z = positions.getZ(i);
    const nx = Math.abs(normals.getX(i)), ny = Math.abs(normals.getY(i)), nz = Math.abs(normals.getZ(i));
    // 按法线选投影面，避免家具侧面的织纹拉成一条线。
    if (nx >= ny && nx >= nz) { uv[2 * i] = z / .28; uv[2 * i + 1] = y / .28; }
    else if (ny >= nz) { uv[2 * i] = x / .28; uv[2 * i + 1] = z / .28; }
    else { uv[2 * i] = x / .28; uv[2 * i + 1] = y / .28; }
  }
  geometry.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  mesh.geometry = geometry;
}
function applyFloorUV(mesh, mat, texture) {
  const positions = mesh.geometry.getAttribute('position');
  if (!positions) return;
  const uv = new Float32Array(positions.count * 2);
  for (let i = 0; i < positions.count; i++) { uv[i * 2] = positions.getX(i) / 2.4; uv[i * 2 + 1] = -positions.getZ(i) / 0.9; }
  mesh.geometry.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  mat.map = texture; mat.color.set('#ffffff'); mat.roughness = 0.72; mat.needsUpdate = true;
}

function message(text, error = false) {
  loading.hidden = false;
  loading.classList.toggle('error', error);
  loadingText.textContent = text;
  panel.hidden = !error;
  caption.hidden = tools.hidden = true;
  status.textContent = error ? '场景尚未打开' : '正在准备三维场景';
}
function draw() {
  if (queued || !renderer || !camera || !model) return;
  queued = true;
  requestAnimationFrame(() => { queued = false; renderer.render(scene, camera); });
}
function resize() {
  if (!renderer || !camera) return;
  const width = viewport.clientWidth, height = viewport.clientHeight;
  if (!width || !height) return;
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.fov = Math.min(72, THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(baseFov) / 2) * Math.max(1, (16 / 9) / camera.aspect))));
  camera.updateProjectionMatrix();
  draw();
}
function orient() {
  camera.quaternion.copy(baseRotation);
  camera.rotateY(yaw);
  camera.rotateX(pitch);
  draw();
}
function chooseRoom(id) {
  if (!rooms[id]) return;
  current = id;
  clearRoomMirror();
  if (model) createRoomMirror(model, id);
  const info = rooms[id];
  document.querySelector('#room-name').textContent = info.name;
  document.querySelector('#room-description').textContent = info.description;
  buttons.forEach(b => { const active = b.dataset.room === id; b.classList.toggle('active', active); b.setAttribute('aria-pressed', String(active)); });
  const nav = document.querySelector('#view-nav');
  nav.replaceChildren();
  info.views.forEach((view, index) => {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'view-button';
    button.textContent = view.name;
    button.addEventListener('click', () => chooseView(index));
    nav.append(button);
  });
  chooseView(0);
}
function chooseView(index) {
  const info = rooms[current], view = info.views[index];
  if (!view) return;
  document.querySelectorAll('.view-button').forEach((button, i) => {
    const active = i === index;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', String(active));
  });
  if (!model) return;
  if (view.loc) {
    // 户型 / Blender 的 (x, y, z) 米 → glTF 的 (x, z, -y) 米。
    camera = new THREE.PerspectiveCamera();
    camera.position.set(view.loc[0], view.loc[2], -view.loc[1]);
    camera.lookAt(view.look[0], view.look[2], -view.look[1]);
    baseFov = THREE.MathUtils.radToDeg(2 * Math.atan(36 / (2 * view.lens * (16 / 9))));
  } else {
    const source = model.getObjectByName(info.camera);
    if (!source || !source.isPerspectiveCamera) { message(`模型中没有找到镜头 ${info.camera}。`, true); return; }
    source.updateWorldMatrix(true, false);
    camera = source.clone();
    source.getWorldPosition(camera.position);
    source.getWorldQuaternion(camera.quaternion);
    camera.scale.set(1, 1, 1);
    baseFov = source.fov;
  }
  baseRotation = camera.quaternion.clone();
  yaw = pitch = 0;
  zoom = 1;
  camera.zoom = zoom;
  loading.hidden = true;
  panel.hidden = true;
  caption.hidden = tools.hidden = false;
  status.textContent = '三维场景已载入 · 室内光照为网页近似';
  resize();
}
function setTime(id) {
  const info = times[id];
  if (!info || !skyMaterial || !skyReference) return;
  const serial = ++timeSerial;
  const apply = texture => {
    if (serial !== timeSerial) return;
    currentTime = id;
    skyMaterial.emissiveMap = texture;
    skyMaterial.emissiveIntensity = info.sky;
    skyMaterial.needsUpdate = true;
    // 夜景保留少量方向填光，但不让白天的日照产生夜间硬影。
    daylight.castShadow = id !== 'night';
    hemi.intensity = info.hemi; daylight.intensity = info.sun; fill.intensity = info.fill;
    warmLights.forEach(light => { light.intensity = info.warm; });
    lampMaterials.forEach(material => { material.emissiveIntensity = info.lamp; });
    reflectiveMaterials.forEach(material => { material.envMapIntensity = info.env; });
    document.querySelector('#time-caption').textContent = `${info.label} · 远黛的家`;
    document.querySelectorAll('[data-time]').forEach(button => {
      const active = button.dataset.time === id;
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    status.textContent = '三维场景已载入 · 室内光照为网页近似';
    draw();
  };
  if (skyTextures[id]) { apply(skyTextures[id]); return; }
  status.textContent = `正在切换${info.label}景色…`;
  const reference = skyReference;
  new THREE.TextureLoader().load(`/assets/view_${id}.jpg`, texture => {
    if (serial !== timeSerial) { texture.dispose(); return; }
    texture.encoding = reference.encoding;
    texture.flipY = reference.flipY;
    texture.wrapS = reference.wrapS; texture.wrapT = reference.wrapT;
    texture.offset.copy(reference.offset); texture.repeat.copy(reference.repeat);
    texture.center.copy(reference.center); texture.rotation = reference.rotation;
    skyTextures[id] = texture;
    apply(texture);
  }, undefined, () => {
    if (serial === timeSerial) status.textContent = `${info.label}景色加载失败，仍显示原来的时间`;
  });
}
function clearRoomMirror() {
  if (!roomMirror) return;
  scene.remove(roomMirror);
  roomMirror.geometry.dispose();
  roomMirror.dispose();
  roomMirror = null;
}
function createRoomMirror(root, room) {
  const specs = {
    bedroom: {name: '圆镜', facing: 'north'},
    bath: {name: '浴室圆镜', facing: 'north'},
    hall: {name: '玄关圆镜', facing: 'east'},
    closet: {name: '全身镜面', facing: 'west', arch: true},
  };
  const spec = specs[room], surface = spec && root.getObjectByName(spec.name);
  if (!surface || !surface.isMesh) return;
  root.updateMatrixWorld(true);
  const bounds = new THREE.Box3().setFromObject(surface), size = bounds.getSize(new THREE.Vector3());
  const sideways = spec.facing !== 'north', width = sideways ? size.z : size.x;
  const depth = sideways ? size.x : size.z;
  // 自选模型如名称相同但形状不符，保留其原材质。
  if (width < .3 || width > 1.2 || depth > .08 ||
      (!spec.arch && Math.abs(width - size.y) > .04)) return;
  let geometry;
  if (spec.arch) {
    const top = root.getObjectByName('全身镜拱顶');
    if (!top || !top.isMesh || size.y < width || size.y > 2.5) return;
    const arch = new THREE.Box3().setFromObject(top), archSize = arch.getSize(new THREE.Vector3());
    if (Math.abs(archSize.z - width) > .04 || Math.abs(archSize.y - width) > .04 ||
        Math.abs((arch.min.y + arch.max.y) / 2 - bounds.max.y) > .04) return;
    const shape = new THREE.Shape();
    shape.moveTo(-width / 2, -size.y / 2);
    shape.lineTo(width / 2, -size.y / 2);
    shape.lineTo(width / 2, size.y / 2);
    shape.absarc(0, size.y / 2, width / 2, 0, Math.PI, false);
    shape.lineTo(-width / 2, -size.y / 2);
    geometry = new THREE.ShapeGeometry(shape, 48);
  } else geometry = new THREE.CircleGeometry(width / 2, 64);
  const center = bounds.getCenter(new THREE.Vector3());
  roomMirror = new Reflector(geometry, {
    textureWidth: 512, textureHeight: 512, multisample: 0, color: 0xaaaaaa,
  });
  if (spec.facing === 'north') {
    roomMirror.position.set(center.x, center.y, bounds.min.z - .002);
    roomMirror.rotation.y = Math.PI;
  } else {
    const east = spec.facing === 'east';
    roomMirror.position.set(east ? bounds.max.x + .002 : bounds.min.x - .002, center.y, center.z);
    roomMirror.rotation.y = east ? Math.PI / 2 : -Math.PI / 2;
  }
  scene.add(roomMirror);
}
function disposeModel(root) {
  root.traverse(obj => {
    if (obj.geometry) obj.geometry.dispose();
    for (const mat of (Array.isArray(obj.material) ? obj.material : [obj.material])) {
      if (!mat) continue;
      for (const value of Object.values(mat)) if (value && value.isTexture && value !== environmentTexture) value.dispose();
      mat.dispose();
    }
  });
}
function load(url, revoke = false) {
  const serial = ++loadSerial;
  // 取消上一个场景尚未完成的景图切换，避免它在新模型加载期间改写状态。
  timeSerial++;
  document.querySelectorAll('[data-time]').forEach(button => { button.disabled = true; });
  message('正在打开房间…');
  const manager = new THREE.LoadingManager();
  // 只接受单个 GLB 内嵌资源；不让所选文件悄悄请求任意外部网址。
  manager.setURLModifier(resource => {
    if (resource.startsWith('blob:') || resource.startsWith('data:')) return resource;
    const parsed = new URL(resource, location.href);
    if (parsed.origin === location.origin && parsed.pathname === '/assets/home.glb') return resource;
    throw new Error('模型引用了不受支持的外部资源');
  });
  new GLTFLoader(manager).load(url, gltf => {
    if (revoke) URL.revokeObjectURL(url);
    if (serial !== loadSerial) { disposeModel(gltf.scene); return; }
    timeSerial++;
    for (const texture of Object.values(skyTextures)) if (texture !== skyReference) texture.dispose();
    clearRoomMirror();
    if (model) { scene.remove(model); disposeModel(model); }
    skyMaterial = skyReference = null; skyTextures = {}; lampMaterials.clear(); reflectiveMaterials.clear();
    model = gltf.scene;
    // Blender 的点光源强度与网页光照单位不一致，直接叠加会导致整屋过曝。
    // 面光源并未导出；先用上面的网页近似光照，灯具的自发光材质保留。
    const wood = makeWood(), fabric = makeFabricBump(), plush = makePlushBump();
    const originalFabricGeometries = new Set();
    let hasWood = false, hasFabric = false, hasPlush = false;
    const fabricNames = /^(沙发（羊羔绒奶粉）|丝绒（玫瑰粉）|丝绒（樱花粉）|针织盖毯（奶油白）|床单（奶白）|床品（浅粉）|床裙（浅粉）|枕头（奶白）|毛巾（白）|毛巾（粉）)$/;
    model.traverse(object => {
      if (object.isLight) object.visible = false;
      if (!object.isMesh) return;
      // 天花板与外围墙不参与投影，让近似天光进入封闭的室内；这不是物理日照模拟。
      object.castShadow = !/天花板|^墙|^窗|窗外江景|淋浴玻璃/.test(object.name);
      object.receiveShadow = object.name !== '窗外江景';
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      // 只对单材质且没有贴图的织物重新投影，避免破坏模型中已有的贴图坐标。
      const cloth = materials.length === 1 && materials[0] && fabricNames.test(materials[0].name);
      const fur = materials.length === 1 && materials[0] && /^(兔子绒毛|小熊绒毛)/.test(materials[0].name);
      if ((cloth || fur) && !materials[0].map) {
        originalFabricGeometries.add(object.geometry);
        addFabricUV(object);
        if (fur) hasPlush = true; else hasFabric = true;
        materials[0].bumpMap = fur ? plush : fabric;
        materials[0].bumpScale = fur ? 0.0015 : 0.002;
        materials[0].roughness = 0.95;
        materials[0].needsUpdate = true;
      }
      for (const mat of materials) {
        if (!mat) continue;
        if (mat.name === '窗外江景' && mat.emissiveMap) {
          skyMaterial = mat; skyReference = mat.emissiveMap; skyTextures.dusk = skyReference;
        }
        if (mat.name === '串灯' || mat.name === '暖光灯泡') lampMaterials.add(mat);
        if (mat.isMeshStandardMaterial && /^(金色|金色把手|窗框（香槟色）|不锈钢)$/.test(mat.name)) {
          mat.envMap = environmentTexture;
          mat.envMapIntensity = times[currentTime].env;
          mat.needsUpdate = true;
          reflectiveMaterials.add(mat);
        }
        // 复杂布料与镜面节点未被 glTF 带出；没有环境贴图时纯金属会发黑。
        if (mat.name === '木地板') {
          hasWood = true;
          applyFloorUV(object, mat, wood);
        } else if (mat.name === '白纱帘' || mat.name === '粉色纱帐' || mat.name === '灯罩') {
          mat.color.set(mat.name === '粉色纱帐' ? '#efc8d0' : '#f6e9e3');
          mat.metalness = 0; mat.roughness = 0.95; mat.side = THREE.DoubleSide;
        } else if (mat.name === '镜子') {
          mat.color.set('#c8c3c0'); mat.metalness = 0.12; mat.roughness = 0.32;
        } else if (mat.name === '金色' || mat.name === '不锈钢') {
          mat.metalness = 0.25; mat.roughness = 0.35;
        }
      }
    });
    const retainedGeometries = new Set();
    model.traverse(object => { if (object.geometry) retainedGeometries.add(object.geometry); });
    for (const geometry of originalFabricGeometries) if (!retainedGeometries.has(geometry)) geometry.dispose();
    if (!hasWood) wood.dispose();
    if (!hasFabric) fabric.dispose();
    if (!hasPlush) plush.dispose();
    scene.add(model);
    document.querySelectorAll('[data-time]').forEach(button => { button.disabled = !skyMaterial; });
    chooseRoom(current);
    if (skyMaterial) setTime(currentTime);
    else status.textContent = '三维场景已载入 · 模型没有可切换的江景';
  }, event => {
    if (serial !== loadSerial || !event.total) return;
    loadingText.textContent = `正在打开房间… ${Math.min(100, Math.round(event.loaded / event.total * 100))}%`;
  }, () => {
    if (revoke) URL.revokeObjectURL(url);
    if (serial !== loadSerial) return;
    message('没有找到可用的家居模型', true);
    document.querySelector('#asset-message').textContent = '默认模型未找到或无法读取。请生成家居 GLB，或选择已有的本地文件。';
  });
}
try {
  renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: false, powerPreference: 'high-performance'});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.outputEncoding = THREE.sRGBEncoding;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.95;
  scene = new THREE.Scene();
  scene.background = new THREE.Color('#e5d9d3');
  // 柔和的中性环境反射，补足 glTF 没带出的镜面高光；并非房间的实时反射。
  const environmentScene = new RoomEnvironment();
  const pmrem = new THREE.PMREMGenerator(renderer);
  const environment = pmrem.fromScene(environmentScene, 0.04);
  environmentTexture = environment.texture;
  environmentScene.dispose();
  pmrem.dispose();
  hemi = new THREE.HemisphereLight(0xffeee6, 0x9b7770, 0.9);
  scene.add(hemi);
  daylight = new THREE.DirectionalLight(0xffe5d3, 1.35);
  daylight.position.set(12, 12, -3);
  daylight.target.position.set(4, 0, -6);
  daylight.castShadow = true;
  daylight.shadow.mapSize.set(2048, 2048);
  Object.assign(daylight.shadow.camera, {left: -9, right: 9, top: 9, bottom: -9, near: 0.1, far: 35});
  daylight.shadow.bias = -0.0001;
  daylight.shadow.normalBias = 0.02;
  scene.add(daylight, daylight.target);
  fill = new THREE.DirectionalLight(0xffffff, 0.45);
  fill.position.set(-6, 5, 8); scene.add(fill);
  for (const position of [[5.2, 2.4, -4.8], [5.3, 2.4, -9.0], [4.9, 2.4, -1.2], [1.6, 2.4, -5.5]]) {
    const light = new THREE.PointLight(0xffcfad, 0.18, 6, 2);
    light.position.set(...position); warmLights.push(light); scene.add(light);
  }
  buttons.forEach(button => button.addEventListener('click', () => chooseRoom(button.dataset.room)));
  document.querySelectorAll('[data-time]').forEach(button => button.addEventListener('click', () => setTime(button.dataset.time)));
  const reset = () => {
    if (!camera) return;
    yaw = pitch = 0; zoom = camera.zoom = 1;
    camera.updateProjectionMatrix(); orient();
  };
  const setZoom = value => {
    zoom = THREE.MathUtils.clamp(value, 1, 2.2);
    camera.zoom = zoom;
    camera.updateProjectionMatrix(); draw();
  };
  document.querySelector('#reset').addEventListener('click', reset);
  canvas.addEventListener('wheel', event => {
    if (!camera || !model) return;
    event.preventDefault();
    setZoom(zoom * Math.exp(-event.deltaY * 0.001));
  }, {passive: false});
  canvas.addEventListener('keydown', event => {
    if (!camera || !model) return;
    switch (event.key) {
      case 'ArrowLeft': yaw = THREE.MathUtils.clamp(yaw + 0.08, -0.55, 0.55); break;
      case 'ArrowRight': yaw = THREE.MathUtils.clamp(yaw - 0.08, -0.55, 0.55); break;
      case 'ArrowUp': pitch = THREE.MathUtils.clamp(pitch + 0.06, -0.3, 0.3); break;
      case 'ArrowDown': pitch = THREE.MathUtils.clamp(pitch - 0.06, -0.3, 0.3); break;
      case '+': case '=': setZoom(zoom * 1.15); break;
      case '-': case '_': setZoom(zoom / 1.15); break;
      case 'r': case 'R': reset(); break;
      default: return;
    }
    event.preventDefault(); orient();
  });
  document.querySelector('#asset-file').addEventListener('change', event => {
    const file = event.target.files[0];
    if (file) load(URL.createObjectURL(file), true);
    event.target.value = '';
  });
  const pointerDistance = () => {
    const [a, b] = [...activePointers.values()];
    return Math.hypot(a.x - b.x, a.y - b.y);
  };
  const startGesture = () => {
    if (activePointers.size >= 2) {
      pinch = {distance: Math.max(1, pointerDistance()), zoom};
      pointer = null;
    } else if (activePointers.size === 1) {
      const [id, point] = activePointers.entries().next().value;
      pointer = {id, x: point.x, y: point.y, yaw, pitch};
      pinch = null;
    } else { pointer = pinch = null; }
  };
  canvas.addEventListener('pointerdown', event => {
    if (!camera || !model) return;
    activePointers.set(event.pointerId, {x: event.clientX, y: event.clientY});
    startGesture();
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove', event => {
    if (!activePointers.has(event.pointerId)) return;
    activePointers.set(event.pointerId, {x: event.clientX, y: event.clientY});
    if (pinch && activePointers.size >= 2) {
      setZoom(pinch.zoom * pointerDistance() / pinch.distance);
    } else if (pointer && pointer.id === event.pointerId) {
      yaw = THREE.MathUtils.clamp(pointer.yaw - (event.clientX - pointer.x) * 0.0025, -0.55, 0.55);
      pitch = THREE.MathUtils.clamp(pointer.pitch - (event.clientY - pointer.y) * 0.0025, -0.3, 0.3);
      orient();
    }
  });
  for (const name of ['pointerup', 'pointercancel', 'lostpointercapture']) canvas.addEventListener(name, event => {
    if (activePointers.delete(event.pointerId)) startGesture();
  });
  canvas.addEventListener('webglcontextlost', event => { event.preventDefault(); message('图形上下文已中断，请刷新页面重试。', true); });
  new ResizeObserver(resize).observe(viewport);
  load('/assets/home.glb');
} catch (error) {
  console.error(error);
  message('浏览器无法启动三维渲染', true);
  document.querySelector('#asset-message').textContent = '请使用支持 WebGL 的浏览器，并检查图形加速是否可用。';
}
