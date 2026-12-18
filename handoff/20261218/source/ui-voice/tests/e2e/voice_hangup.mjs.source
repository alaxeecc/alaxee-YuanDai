// node tests/e2e/voice_hangup.mjs。只运行正式网页的请求封装和语音段，不载入页面或接触设备。
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { Script } from 'node:vm';

const js = readFileSync(new URL('../../yuandai/webui/app.js', import.meta.url), 'utf8');
const toolsEnd = js.indexOf('let problemsSent');
const start = js.indexOf('let voiceInfo = null;'), end = js.indexOf('const HOTKEY =');
assert.ok(toolsEnd > 0 && start > toolsEnd && end > start);
const script = new Script(`${js.slice(0, toolsEnd)}\n${js.slice(start, end)}
  ({ voice, get starting() { return voiceStarting; } })`, { filename: 'app.js (voice)' });
const tick = () => new Promise(resolve => setImmediate(resolve));

// 每个关口只暂停第一次到达的电话；下一次拨号可以先走完。定时器不走真实时钟。
function gate() {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject, hit: false };
}
function phone(gates = {}) {
  const streams = [], peers = [], offers = [], hangups = [], notices = [], nodes = new Map();
  function wait(stage, value) {
    const g = gates[stage];
    if (!g || g.hit) return value;
    g.hit = true;
    return g.promise.then(() => value);
  }
  function getUserMedia() {
    const id = `mic-${streams.length + 1}`;
    const tracks = [1, 2].map(() => ({ id, stopped: false, stop() { this.stopped = true; } }));
    const stream = { getTracks: () => tracks, getAudioTracks: () => tracks };
    streams.push(stream);
    return wait('mic', stream);
  }
  class Peer {
    constructor() {
      peers.push(this);
      this.closed = false;
      this.iceGatheringState = gates.ice && !gates.ice.hit ? 'gathering' : 'complete';
    }
    addTransceiver(track) { this.track = track; }
    createDataChannel() { return this.dc = {}; }
    createOffer() { return wait('create', { type: 'offer', sdp: this.track.id }); }
    setLocalDescription(value) { this.localDescription = value; return wait('local'); }
    addEventListener(name, fn) {
      assert.equal(name, 'icegatheringstatechange');
      wait('ice').then(() => { this.iceGatheringState = 'complete'; fn(); });
    }
    setRemoteDescription(value) { this.remoteDescription = value; return wait('remote'); }
    close() { this.closed = true; }
  }
  async function fetch(path, opts) {
    const body = opts.body && JSON.parse(opts.body);
    let data;
    if (path === '/api/voice') data = await wait('info', { installed: true, problems: [] });
    else if (path === '/api/voice/offer') {
      offers.push(body.sdp);
      data = await wait('answer', { type: 'answer', sdp: `answer-${body.sdp}` });
    } else if (path === '/api/voice/hangup') hangups.push(body.by);
    else assert.equal(path, '/api/voice/timing');
    return { ok: true, json: async () => data };
  }
  const noop = () => {};
  function node(id) {
    if (!nodes.has(id)) nodes.set(id, {
      addEventListener(name, cb) { this[name] = cb; }, classList: { toggle: noop }, play: async () => {},
    });
    return nodes.get(id);
  }
  const intervals = new Set();
  const notice = msg => notices.push(msg);
  const call = script.runInNewContext({
    window: { RTCPeerConnection: Peer, addEventListener: noop }, navigator: { mediaDevices: { getUserMedia } },
    document: { querySelector: node, body: node('body'), addEventListener: noop },
    fetch, AbortController, performance, setTimeout: noop, clearTimeout: noop,
    setInterval(fn) { intervals.add(fn); return fn; }, clearInterval: fn => intervals.delete(fn),
    requestAnimationFrame: noop, cancelAnimationFrame: noop, toast: notice, hintToast: notice,
    state: { configured: true }, mode: 'chat', setMode: noop, showView: noop, chatViewRevision: 0,
    chatTransitionPending: false, chatTransitionUncertain: false, voiceOperationUncertain: false, voiceSettingsChecking: false,
  });
  const dial = () => node('#voice-btn').click();
  const hang = () => node('#vl-hang').click();
  return { call, dial, hang, streams, peers, offers, hangups, notices, intervals, node };
}

function assertIdle(p) {
  const v = p.call.voice;
  assert.equal(p.call.starting, false);
  assert.equal(v.on, false);
  assert.equal(p.node('#voice-line').hidden, true);
  assert.equal(p.node('#voice-label').textContent, '语音');
  assert.equal(v.pc, null);
  assert.equal(v.dc, null);
  assert.equal(v.stream, null);
  assert.equal(v.ping, null);
  assert.equal(p.node('#voice-audio').srcObject, null);
  assert.ok(p.peers.every(pc => pc.closed));
}
function assertConnected(p) {
  const v = p.call.voice;
  assert.equal(p.call.starting, false);
  assert.equal(v.on, true);
  assert.equal(p.node('#voice-line').hidden, false);
  assert.equal(v.stream, p.streams.at(-1));
  assert.ok(v.stream.getTracks().every(t => !t.stopped));
  assert.equal(v.pc, p.peers.at(-1));
  assert.equal(v.pc.closed, false);
  assert.ok(p.peers.slice(0, -1).every(pc => pc.closed));
  assert.equal(v.dc, v.pc.dc);
  assert.equal(v.pc.remoteDescription.sdp, `answer-${v.stream.getTracks()[0].id}`);
}

for (const stage of ['mic', 'denied', 'create', 'local', 'ice', 'answer', 'failed']) {
  test(`挂断后才返回：${stage}`, async () => {
    const g = gate(), inFlight = stage === 'answer' || stage === 'failed';
    const p = phone({ [stage === 'denied' ? 'mic' : stage === 'failed' ? 'answer' : stage]: g });
    const first = p.dial();
    await tick();
    assert.ok(g.hit && p.call.voice.on);
    p.hang();
    assert.deepEqual(p.offers, inFlight ? ['mic-1'] : []);
    if (stage === 'denied' || stage === 'failed') g.reject(Error('已取消'));
    else g.resolve();
    await first;
    assert.deepEqual(p.offers, inFlight ? ['mic-1'] : [], '挂断后不能再发送 offer');
    assert.deepEqual(p.hangups, ['button']);
    assert.deepEqual(p.notices, []);
    if (stage === 'mic' || stage === 'denied') assert.equal(p.peers.length, 0);
    if (stage !== 'denied') assert.ok(p.streams[0].getTracks().every(t => t.stopped));
    if (stage === 'create') assert.equal(p.peers[0].localDescription, undefined);
    if (inFlight) assert.equal(p.peers[0].remoteDescription, undefined);
    assertIdle(p);
  });
}

for (const [stage, fail] of [['mic', false], ['mic', true], ['local', true], ['ice', false],
  ['answer', false], ['answer', true], ['remote', true]]) {
  test(`立即重拨，旧 ${stage} 迟到${fail ? '失败' : '成功'}`, async () => {
    const g = gate(), p = phone({ [stage]: g });
    const first = p.dial();
    await tick();
    assert.ok(g.hit);
    p.hang();
    await p.dial();
    assert.equal(p.streams.length, 2, '不应等旧请求结束才能重拨');
    assertConnected(p);
    if (fail) g.reject(Error('上一通失败'));
    else g.resolve();
    await first;
    assert.deepEqual(p.offers, ['answer', 'remote'].includes(stage) ? ['mic-1', 'mic-2'] : ['mic-2']);
    assert.deepEqual(p.hangups, ['button']);
    assert.deepEqual(p.notices, []);
    if (stage !== 'mic' || !fail) assert.ok(p.streams[0].getTracks().every(t => t.stopped));
    if (stage === 'answer') assert.equal(p.peers[0].remoteDescription, undefined);
    assertConnected(p);
  });
}

test('旧授权返回不能解锁新拨号，也不能给旧音轨建连接', async () => {
  const mic = gate(), answer = gate(), p = phone({ mic, answer });
  const first = p.dial();
  await tick();
  p.hang();
  const second = p.dial();
  await tick();
  assert.ok(answer.hit);
  mic.resolve();
  await first;
  assert.equal(p.call.starting, true);
  assert.equal(p.peers.length, 1);
  assert.deepEqual(p.offers, ['mic-2']);
  answer.resolve();
  await second;
  assertConnected(p);
});

test('已关闭连接的事件不能换声音、开计时器或挂断新通话', async () => {
  const p = phone();
  await p.dial();
  const old = p.peers[0];
  p.hang();
  await p.dial();
  const current = p.peers[1], audio = p.node('#voice-audio');
  const message = type => ({ data: JSON.stringify({ type: 'yuandai', event: { type } }) });
  current.ontrack({ streams: ['new'] });
  current.dc.onopen();
  const ping = p.call.voice.ping;
  assert.ok(p.intervals.has(ping));
  old.dc.onopen();
  old.ontrack({ streams: ['old'] });
  old.dc.onmessage(message('voice_hangup_word'));
  assert.equal(audio.srcObject, 'new');
  assert.equal(p.call.voice.ping, ping);
  assert.deepEqual(p.hangups, ['button']);
  assertConnected(p);
  current.dc.onmessage(message('voice_hangup_word'));
  assert.deepEqual(p.hangups, ['button', 'word']);
  assert.ok(!p.intervals.has(ping));
  assertIdle(p);
});

for (const stage of ['info', 'mic', 'answer']) {
  test(`当前 ${stage} 失败仍提示并可重试`, async () => {
    const g = gate(), p = phone({ [stage]: g });
    const first = p.dial();
    await tick();
    assert.ok(g.hit);
    if (stage === 'info') await p.dial(); // 准备中重复点不应启动第二次
    g.reject(Error('当前通话失败'));
    await first;
    assert.equal(p.call.starting || p.call.voice.on, false);
    assert.equal(p.notices.length, 1);
    assert.deepEqual(p.hangups, stage === 'answer' ? ['page'] : []);
    if (stage === 'answer') assert.ok(p.streams[0].getTracks().every(t => t.stopped));
    await p.dial();
    assertConnected(p);
  });
}
