'use strict';
// 先启动 design/home/web/serve.py，并生成 design/home/export/yuandai_home_web.glb。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const puppeteer = require('puppeteer-core');
const chromiumModule = require('@sparticuz/chromium');
const chromium = chromiumModule.default || chromiumModule;
const model = path.resolve(__dirname, '../../design/home/export/yuandai_home_web.glb');
const base = process.env.HOME_VIEWER_URL || 'http://127.0.0.1:8794/';
const hash = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const waitReady = page => page.waitForFunction(() => !document.querySelector('#caption').hidden, {timeout: 120000});

(async () => {
  assert.ok(fs.existsSync(model), '请先生成网页用 GLB');
  // 只检查顶点色是否存在，不把文件结构检查当成视觉验收。
  const data = fs.readFileSync(model);
  const gltf = JSON.parse(data.subarray(20, 20 + data.readUInt32LE(12)).toString('utf8'));
  const colors = new Set();
  for (const mesh of gltf.meshes) for (const primitive of mesh.primitives) {
    const material = gltf.materials[primitive.material];
    if (material && /^(兔子绒毛|小熊绒毛)/.test(material.name)) {
      assert.ok(Number.isInteger(primitive.attributes.COLOR_0), `${mesh.name} 丢失了玩偶色块`);
      colors.add(material.name);
    }
  }
  assert.equal(colors.size, 3, '玩偶颜色品种不完整');
  // 检查实际导出顶点色，而不只是 COLOR_0 属性存在：两只小熊脚底应有粉色肉垫。
  const bearNode = gltf.nodes.find(node => node.name === '小熊身体');
  assert.ok(bearNode && Number.isInteger(bearNode.mesh), '小熊身体缺失');
  const bearPrimitive = gltf.meshes[bearNode.mesh].primitives[0];
  const vec3 = (attribute, index) => {
    const accessor = gltf.accessors[attribute], view = gltf.bufferViews[accessor.bufferView];
    assert.equal(accessor.componentType, 5126);
    assert.equal(accessor.type, 'VEC3');
    const offset = 28 + data.readUInt32LE(12) + (view.byteOffset || 0) + (accessor.byteOffset || 0) + index * (view.byteStride || 12);
    return [0, 4, 8].map(byte => data.readFloatLE(offset + byte));
  };
  const pads = [0, 0];
  for (let i = 0; i < gltf.accessors[bearPrimitive.attributes.POSITION].count; i++) {
    const [x, y, z] = vec3(bearPrimitive.attributes.POSITION, i);
    if (Math.abs(x) < .14 || Math.abs(x) > .34 || y < .06 || y > .30 || z < .38) continue;
    const [, green, blue] = vec3(bearPrimitive.attributes.COLOR_0, i);
    if (blue > green * .75) pads[x < 0 ? 0 : 1]++;
  }
  assert.ok(pads.every(count => count >= 20), '小熊脚底的粉色肉垫丢失');
  const meshNames = gltf.meshes.map(mesh => mesh.name.replace(/\.\d+$/, ''));
  assert.equal(meshNames.filter(name => name === '木衣架').length, 2, '衣架未按柜格合并');
  assert.ok(meshNames.filter(name => name === '衣服').length >= 10, '衣柜内衣物缺失');
  assert.ok(meshNames.filter(name => name === '鞋面').length >= 10, '衣柜内鞋面缺失');
  assert.ok(meshNames.includes('水槽内壁'), '厨房水槽内壁缺失');
  assert.ok(gltf.nodes.some(node => node.name === '鹅颈龙头'), '厨房龙头缺失');
  const hob = gltf.materials.find(material => material.name === '电磁炉面板（黑玻璃）');
  assert.ok(hob && (hob.alphaMode || 'OPAQUE') === 'OPAQUE', '电磁炉黑玻璃不应被当成透明窗玻璃');
  assert.ok(hob.pbrMetallicRoughness.baseColorFactor.slice(0, 3).every(channel => channel < .1), '电磁炉面板应保留深色');
  for (const name of ['窗玻璃', '淋浴玻璃']) {
    assert.equal(gltf.materials.find(material => material.name === name)?.alphaMode, 'BLEND', `${name} 应保留透明`);
  }
  for (const name of ['浴室墙砖（樱花粉）', '浴室地砖（暖白）']) {
    const material = gltf.materials.find(entry => entry.name === name);
    const index = material?.pbrMetallicRoughness?.baseColorTexture?.index;
    assert.ok(Number.isInteger(index), `${name} 缺少纹理`);
    const image = gltf.images[gltf.textures[index].source];
    assert.ok(Number.isInteger(image?.bufferView), `${name} 纹理未嵌入 GLB`);
    const primitives = gltf.meshes.flatMap(mesh => mesh.primitives).filter(p => gltf.materials[p.material]?.name === name);
    assert.ok(primitives.length && primitives.every(p => Number.isInteger(p.attributes.TEXCOORD_0)), `${name} 缺少 UV`);
  }
  assert.ok(meshNames.includes('台盆排水口'), '浴室台盆排水口缺失');
  const bounds = name => {
    const node = gltf.nodes.find(entry => entry.name === name);
    assert.ok(node && !node.translation && !node.rotation && !node.scale, `${name} 几何坐标发生变化`);
    return gltf.accessors[gltf.meshes[node.mesh].primitives[0].attributes.POSITION];
  };
  const archFrame = bounds('全身镜拱框'), mirrorBody = bounds('全身镜面');
  assert.ok(archFrame.min[1] >= mirrorBody.max[1] - .025, '全身镜拱框不应横穿镜面');
  const browser = await puppeteer.launch({executablePath: await chromium.executablePath(),
    args: [...chromium.args, '--enable-unsafe-swiftshader'], headless: true});
  try {
    const page = await browser.newPage();
    // 仅测试中注入探针，不向正式网页暴露内部场景或调试接口。
    await page.setRequestInterception(true);
    page.on('request', request => {
      if (new URL(request.url()).pathname === '/viewer.js') {
        const source = fs.readFileSync(path.resolve(__dirname, '../../design/home/web/viewer.js'), 'utf8');
        return request.respond({contentType: 'text/javascript', body: source + `\nwindow.__mirrorTest = {
          state: () => ({exists: !!roomMirror, visible: !!roomMirror?.visible, size: roomMirror?.getRenderTarget().width}),
          toggle: visible => { roomMirror.visible = visible; draw(); },
          shadow: () => daylight.castShadow,
          install: () => { const original = renderer.render.bind(renderer); window.__mirrorRenders = 0;
            renderer.render = (...args) => { window.__mirrorRenders++; return original(...args); }; },
          watchDisposal: () => { window.__mirrorDisposed = false;
            roomMirror.getRenderTarget().addEventListener('dispose', () => { window.__mirrorDisposed = true; }); }
        };`});
      }
      return request.continue();
    });
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.setViewport({width: 1440, height: 1050, deviceScaleFactor: 1});
    await page.goto(base, {waitUntil: 'networkidle0', timeout: 90000});
    await waitReady(page);
    const canvas = await page.$('#scene');
    const sceneHash = async () => {
      await page.mouse.move(2, 2);
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      return hash(await canvas.screenshot());
    };
    const bedroom = await sceneHash();
    assert.deepEqual(await page.evaluate(() => window.__mirrorTest.state()), {exists: true, visible: true, size: 512});
    await page.evaluate(() => window.__mirrorTest.watchDisposal());
    await page.evaluate(() => window.__mirrorTest.install());
    await page.click('[data-room=bath]');
    await page.evaluate(() => document.querySelectorAll('.view-button')[3].click());
    const reflected = await sceneHash();
    assert.equal(await page.evaluate(() => window.__mirrorTest.state().visible), true, '浴室镜面没有启用');
    await page.evaluate(() => window.__mirrorTest.toggle(false));
    assert.notEqual(await sceneHash(), reflected, '镜面反射没有改变画面');
    await page.evaluate(() => window.__mirrorTest.toggle(true));
    await sceneHash();
    await page.evaluate(() => { window.__mirrorRenders = 0; document.querySelector('#reset').click(); });
    await sceneHash();
    assert.ok(await page.evaluate(() => window.__mirrorRenders) >= 2, '浴室镜面没有渲染反射');
    for (const room of ['bedroom', 'hall', 'closet']) {
      await page.click(`[data-room=${room}]`);
      await page.evaluate(() => document.querySelector('.view-button:last-child').click());
      const withMirror = await sceneHash();
      assert.deepEqual(await page.evaluate(() => window.__mirrorTest.state()), {exists: true, visible: true, size: 512}, `${room} 镜面没有启用`);
      await page.evaluate(() => window.__mirrorTest.toggle(false));
      assert.notEqual(await sceneHash(), withMirror, `${room} 反射没有改变画面`);
      await page.evaluate(() => window.__mirrorTest.toggle(true));
      await sceneHash();
      await page.evaluate(() => { window.__mirrorRenders = 0; document.querySelector('#reset').click(); });
      await sceneHash();
      assert.equal(await page.evaluate(() => window.__mirrorRenders), 2, `${room} 应恰好额外渲染一次反射`);
    }
    await page.click('[data-room=living]');
    await sceneHash();
    assert.equal(await page.evaluate(() => window.__mirrorTest.state().exists), false, '没有镜子的房间不应保留镜面资源');
    assert.equal(await page.evaluate(() => window.__mirrorDisposed), true, '切换房间未释放镜面资源');
    await page.evaluate(() => { window.__mirrorRenders = 0; document.querySelector('#reset').click(); });
    await sceneHash();
    assert.equal(await page.evaluate(() => window.__mirrorRenders), 1, '其他房间不应额外渲染镜面');
    await page.click('[data-room=bedroom]');
    await page.click('[data-room=living]');
    await page.waitForFunction(() => document.querySelector('[data-room=living]').getAttribute('aria-pressed') === 'true');
    const living = await sceneHash();
    assert.notEqual(living, bedroom, '切换房间后场景未变化');
    const rect = await canvas.boundingBox();
    await page.mouse.move(rect.x + rect.width / 2, rect.y + rect.height / 2);
    await page.mouse.down();
    await page.mouse.move(rect.x + rect.width / 2 + 120, rect.y + rect.height / 2, {steps: 4});
    await page.mouse.up();
    assert.notEqual(await sceneHash(), living, '拖动没有改变视角');
    await page.click('#reset');
    assert.equal(await sceneHash(), living, '还原视角没有回到原图');
    await canvas.focus();
    await page.keyboard.press('ArrowLeft');
    await page.evaluate(() => document.activeElement.blur());
    assert.notEqual(await sceneHash(), living, '方向键没有改变视角');
    await canvas.focus();
    await page.keyboard.press('r');
    await page.evaluate(() => document.activeElement.blur());
    assert.equal(await sceneHash(), living, '键盘还原没有回到原图');
    await canvas.focus();
    await page.keyboard.press('+');
    await page.evaluate(() => document.activeElement.blur());
    assert.notEqual(await sceneHash(), living, '键盘缩放没有改变画面');
    await page.click('#reset');
    assert.equal(await sceneHash(), living, '还原视角没有重置缩放');
    const expectedViews = {bedroom: 4, living: 2, kitchen: 3, bath: 4, hall: 3, closet: 3};
    for (const [room, count] of Object.entries(expectedViews)) {
      await page.click(`[data-room=${room}]`);
      assert.equal(await page.$eval(`[data-room=${room}]`, el => el.getAttribute('aria-pressed')), 'true');
      assert.equal(await page.$$eval('.view-button', els => els.length), count);
      const images = new Set();
      for (let i = 0; i < count; i++) {
        await page.evaluate(index => document.querySelectorAll('.view-button')[index].click(), i);
        assert.equal(await page.$$eval('.view-button', (els, index) => els[index].getAttribute('aria-pressed'), i), 'true');
        images.add(await sceneHash());
      }
      assert.equal(images.size, count, `${room} 有视角没有变化`);
    }
    await page.click('[data-room=bedroom]');
    const timeImages = new Set();
    let dayImage;
    for (const time of ['day', 'dusk', 'night']) {
      await page.click(`[data-time=${time}]`);
      await page.waitForFunction(id => document.querySelector(`[data-time=${id}]`).getAttribute('aria-pressed') === 'true',
        {timeout: 60000}, time);
      assert.equal(await page.evaluate(() => window.__mirrorTest.shadow()), time !== 'night', `${time} 日照阴影状态不正确`);
      const image = await sceneHash();
      if (time === 'day') dayImage = image;
      timeImages.add(image);
    }
    assert.equal(timeImages.size, 3, '昼夜切换的画面没有变化');
    await page.click('[data-time=day]');
    await page.waitForFunction(() => document.querySelector('[data-time=day]').getAttribute('aria-pressed') === 'true');
    assert.equal(await page.evaluate(() => window.__mirrorTest.shadow()), true, '返回白天后日照阴影未恢复');
    assert.equal(await sceneHash(), dayImage, '夜晚切回白天后画面未恢复');
    await page.setViewport({width: 390, height: 844, deviceScaleFactor: 1});
    const mobile = await page.evaluate(() => ({width: innerWidth, scroll: document.documentElement.scrollWidth}));
    assert.equal(mobile.width, mobile.scroll, '移动端出现横向溢出');
    const beforePinch = await sceneHash();
    const box = await canvas.boundingBox();
    const client = await page.createCDPSession();
    await client.send('Emulation.setTouchEmulationEnabled', {enabled: true, maxTouchPoints: 2});
    const y = Math.round(box.y + box.height / 2), x = Math.round(box.x + box.width / 2);
    await client.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [{x: x - 35, y, id: 1}, {x: x + 35, y, id: 2}]});
    await client.send('Input.dispatchTouchEvent', {type: 'touchMove', touchPoints: [{x: x - 70, y, id: 1}, {x: x + 70, y, id: 2}]});
    await client.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
    assert.notEqual(await sceneHash(), beforePinch, '双指缩放没有改变画面');
    await page.click('#reset');
    assert.equal(await sceneHash(), beforePinch, '移动端还原视角没有重置缩放');
    await client.detach();
    for (const width of [320, 768, 1024]) {
      await page.setViewport({width, height: 844, deviceScaleFactor: 1});
      const dimensions = await page.evaluate(() => ({width: innerWidth, scroll: document.documentElement.scrollWidth}));
      assert.equal(dimensions.width, dimensions.scroll, `${width}px 出现横向溢出`);
    }
    await page.click('[data-room=bath]');
    await page.evaluate(() => window.__mirrorTest.watchDisposal());
    await (await page.$('#asset-file')).uploadFile(model);
    await page.waitForFunction(() => window.__mirrorDisposed && window.__mirrorTest.state().exists, {timeout: 120000});
    assert.equal(await page.evaluate(() => window.__mirrorTest.state().visible), true, '重载后浴室镜面应恢复');
    assert.deepEqual(errors, []);
    await page.close();

    const missing = await browser.newPage();
    await missing.setRequestInterception(true);
    missing.on('request', request => /\/assets\/(home\.glb|view_day\.jpg)/.test(request.url()) ? request.respond({status: 404, body: ''}) : request.continue());
    await missing.goto(base, {waitUntil: 'networkidle0', timeout: 90000});
    await missing.waitForFunction(() => !document.querySelector('#asset-panel').hidden);
    const input = await missing.$('#asset-file');
    await input.uploadFile(model);
    await waitReady(missing);
    assert.equal(await missing.$eval('#asset-panel', el => el.hidden), true, '选择文件后没有恢复');
    await missing.click('[data-time=day]');
    await missing.waitForFunction(() => document.querySelector('#status').textContent.includes('加载失败'));
    assert.equal(await missing.$eval('[data-time=dusk]', el => el.getAttribute('aria-pressed')), 'true', '景图加载失败后不应改变当前时间');
    assert.match(await missing.$eval('#time-caption', el => el.textContent), /傍晚/);
    await missing.close();
    console.log('家居三维网页：六房十九视角、四房镜面、昼夜切换、拖动、还原、移动端、缺失模型恢复及景图失败回退通过');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
