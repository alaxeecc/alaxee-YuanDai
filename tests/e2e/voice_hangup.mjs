// node tests/e2e/voice_hangup.mjs。只运行正式网页的请求封装和语音段，不载入页面或接触设备。
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { Script } from 'node:vm';

const js = readFileSync(new URL('../../yuandai/webui/app.js', import.meta.url), 'utf8');
const toolsEnd = js.indexOf('let problemsSent');
const start = js.indexOf('let voiceInfo = null;'), end = js.indexOf('const HOTKEY =');
assert.ok(toolsEnd > 0 && start > toolsEnd && end > start);
const leave = js.match(/^window\.addEventListener\("pagehide",[\s\S]*?^\}\);/m)?.[0];
assert.ok(leave?.includes('/api/voice/hangup'));
const script = new Script(`${js.slice(0, toolsEnd)}\n${js.slice(start, end)}\n${leave}
  ({ voice, lateVoiceNotes, awayWatch, awayPoll, get starting() { return voiceStarting; } })`, { filename: 'app.js (voice)' });
const tick = () => new Promise(resolve => setImmediate(resolve));

// 每个关口只暂停第一次到达的电话；下一次拨号可以先走完。定时器不走真实时钟。
function gate() {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject, hit: false };
}
function phone(gates = {}) {
  const streams = [], peers = [], offers = [], hangups = [], notices = [], nodes = new Map();
  const requests = [], handlers = {};
  let issued = 0;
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
    if (path !== '/api/voice/timing') {
      const req = { path, method: opts.method || 'GET', headers: { ...opts.headers }, body };
      requests.push(req);
      if (path === '/api/voice') {
        const call_id = !gates.missingTicket && req.headers['X-Voice-Dial'] === '1' ? `ticket-${++issued}` : undefined;
        data = await wait('info', { installed: true, problems: [], call_id });
        req.issued = data.call_id;
      } else if (path === '/api/voice/offer') {
        offers.push(body.sdp);
        data = await wait('answer', { type: 'answer', sdp: `answer-${body.sdp}` });
      } else if (path === '/api/history') data = await wait('history', gates.snapshot);
      else if (path === '/api/state') data = { busy: false };
      else if (path === '/api/voice/hangup') hangups.push(body.by);
      else assert.fail(`意外请求：${path}`);
    }
    return { ok: true, json: async () => data };
  }
  const noop = () => {};
  function node(id) {
    if (!nodes.has(id)) nodes.set(id, {
      addEventListener(name, cb) { this[name] = cb; }, classList: { toggle: noop }, play: async () => {},
    });
    return nodes.get(id);
  }
  const intervals = new Set(), rows = [], reloads = [];
  const notice = msg => notices.push(msg);
  const call = script.runInNewContext({
    window: { RTCPeerConnection: Peer, addEventListener: (k, f) => { handlers[k] = f; } }, Blob,
    navigator: { mediaDevices: { getUserMedia }, sendBeacon(path, body) {
      requests.push({ path, method: 'POST', headers: { 'Content-Type': body.type }, body });
      return true;
    } },
    document: { querySelector: node, body: node('body'), addEventListener: noop },
    fetch, AbortController, performance, setTimeout: noop, clearTimeout: noop,
    setInterval(fn) { intervals.add(fn); return fn; }, clearInterval: fn => intervals.delete(fn),
    requestAnimationFrame: noop, cancelAnimationFrame: noop, toast: notice, hintToast: notice,
    state: { configured: true }, mode: 'chat', setMode: noop, showView: noop, chatViewRevision: 0,
    currentChat: 'chat', running: false, setThinking: noop, setBusyAway: noop, scrollDown: noop, loadPlatforms: noop,
    addAssistant() {
      const row = { notes: [], querySelectorAll() { return [{ replaceWith: n => this.notes.push(n) }]; } };
      rows.push(row);
      return { row };
    },
    handleEvent(turn, ev) { if (ev.type === 'done') turn.row.done = ev; },
    voiceNote: (voice, text) => ({ file: voice.file, text }),
    clearMessages: noop, loadHistory: async snapshot => reloads.push(snapshot),
    chatTransitionPending: false, chatTransitionUncertain: false, voiceOperationUncertain: false, voiceSettingsChecking: false,
  });
  const dial = () => node('#voice-btn').click();
  const hang = () => node('#vl-hang').click();
  return { call, dial, hang, streams, peers, offers, hangups, notices, intervals, node, requests, handlers, rows, reloads };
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
  const ticket = p.requests.filter(r => r.path === '/api/voice').at(-1).issued;
  assert.ok(ticket);
  assert.equal(v.callId, ticket);
  assert.equal(p.requests.filter(r => r.path.endsWith('/offer')).at(-1).body.call_id, ticket);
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

test('拨号没领到通话号，不申请麦克风、不发无号 offer', async () => {
  const p = phone({ missingTicket: true });
  await p.dial();
  assert.equal(p.streams.length, 0);
  assert.deepEqual(p.offers, []);
  assert.equal(p.notices.length, 1);
  assert.equal(p.call.starting || p.call.voice.on, false);
});

function send(dc, event) {
  dc.onmessage({ data: JSON.stringify({ type: 'yuandai', event }) });
}
function answer(dc, task_id) {
  send(dc, { type: 'task', task_id });
  send(dc, { type: 'done', task_id, ok: true, answer: '收到。' });
}
function note(dc, task_id, file) {
  send(dc, { type: 'voice_note', task_id, voice: { file } });
}

test('两通同文：旧通道与错号不能换气泡，挂断后的历史回填仅换原任务', async () => {
  const history = gate();
  const saved = (task_id, file) => ({ role: 'assistant', task_id, content: '收到。', media: { voice: { file } } });
  const p = phone({ history, snapshot: { chat_id: 'chat', messages: [saved('old', 'old.wav'), saved('other', 'other.wav')] } });
  await p.dial();
  const first = p.call.voice.dc;
  answer(first, 'old');
  p.hang();
  const pending = p.call.lateVoiceNotes();
  assert.ok(history.hit);
  await p.dial();
  const second = p.call.voice.dc;
  answer(second, '123');
  note(first, '123', 'stale.wav');
  note(second, 'old', 'wrong-call.wav');
  note(second, undefined, 'missing.wav');
  note(second, 123, 'numeric.wav');
  assert.deepEqual(p.rows.map(row => row.notes), [[], []]);
  history.resolve();
  await pending;
  assert.deepEqual(p.rows.map(row => row.notes), [[{ file: 'old.wav', text: '收到。' }], []]);
  note(second, '123', 'new.wav');
  note(second, '123', 'duplicate.wav');
  assert.deepEqual(p.rows[1].notes, [{ file: 'new.wav', text: '收到。' }]);
  assert.deepEqual(Object.keys(p.call.voice.rows), []);
  p.hang();
});

test('历史切到了别的对话，即使任务号相同也不改原气泡', async () => {
  const snapshot = { chat_id: 'other', messages: [
    { role: 'assistant', task_id: 'old', content: '收到。', media: { voice: { file: 'wrong.wav' } } },
  ] };
  const p = phone({ snapshot });
  await p.dial();
  answer(p.call.voice.dc, 'old');
  p.hang();
  await p.call.lateVoiceNotes();
  assert.deepEqual(p.rows[0].notes, []);
  const turn = { row: {}, taskId: 'old' };
  await p.call.awayWatch(turn);
  await p.call.awayPoll();
  assert.equal(turn.row.done, undefined);
});

test('挂断后按任务号补原回答，没收到编号则重读整段，不能按相同提问选最新回答', async () => {
  const snapshot = { chat_id: 'chat', messages: [
    { role: 'user', content: '说一句' }, { role: 'assistant', task_id: 'old', content: '第一句' },
    { role: 'user', content: '说一句' }, { role: 'assistant', task_id: 'new', content: '第二句' },
  ] };
  const p = phone({ snapshot });
  for (const taskId of ['old', 'absent', undefined]) {
    const turn = { row: {}, goal: '说一句', taskId };
    await p.call.awayWatch(turn);
    await p.call.awayPoll();
    if (taskId === 'old') {
      assert.equal(turn.row.done.task_id, taskId);
      assert.equal(turn.row.done.answer, '第一句');
    } else assert.equal(turn.row.done, undefined);
  }
  assert.deepEqual(p.reloads, [snapshot]);
});

test('两次拨号、按钮挂断与离页信标逐条匹配后端回放样本', async () => {
  const p = phone();
  await p.dial();
  assertConnected(p);
  p.hang();
  await p.dial();
  assertConnected(p);
  p.handlers.pagehide();
  assertIdle(p);
  assert.deepEqual(p.notices, []);
  assert.equal(p.requests.length, 6);
  const beacon = p.requests.at(-1);
  assert.ok(beacon.body instanceof Blob);
  beacon.body = JSON.parse(await beacon.body.text());
  const expected = readFileSync(new URL('../voice_wire.json', import.meta.url), 'utf8');
  assert.equal(JSON.stringify(p.requests, null, 2) + '\n', expected.replaceAll('\r\n', '\n'));
});
