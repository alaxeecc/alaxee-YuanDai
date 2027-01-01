// node tests/e2e/voice_preview.mjs。离线复测试听入口，不启动远黛、不连接网络、不使用浏览器或扬声器。
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { Script } from "node:vm";

const js = readFileSync(new URL("../../yuandai/webui/app.js", import.meta.url), "utf8");
const section = (startText, endText) => {
  const start = js.indexOf(startText), end = js.indexOf(endText, start);
  assert.ok(start >= 0 && end > start, `缺少正式脚本段 ${startText}`);
  return js.slice(start, end);
};
const pickCode = section("const PICK_TTS =", "let localTtsNode =");
const previewCode = section('$("#v-preview").addEventListener("click"', "let voiceInstalling =");
const noteCode = section('$("#v-note-test").addEventListener("click"', '$("#v-chat-voice").addEventListener');

class Element {
  constructor(id) {
    this.id = id;
    this.textContent = "";
    this.className = "test-result";
    this.disabled = false;
    this.dataset = {};
    this.handlers = {};
  }

  addEventListener(name, fn) {
    this.handlers[name] = fn;
  }

  click() {
    return this.handlers.click();
  }
}

function fixture({ rejectPlay = null, playPromise = null, noPlayPromise = false, fetchImpl, apiImpl = async () => ({}) } = {}) {
  const elements = new Map();
  const audios = [];
  const revoked = [];
  const toasts = [];
  let objectUrl = 0;
  class Audio {
    constructor(src) {
      this.src = src;
      this.playCalls = 0;
      this.pauseCalls = 0;
      this.onended = null;
      audios.push(this);
    }

    play() {
      this.playCalls += 1;
      if (noPlayPromise) return undefined;
      if (playPromise) return playPromise;
      return rejectPlay ? Promise.reject(rejectPlay) : Promise.resolve();
    }

    pause() {
      this.pauseCalls += 1;
    }
  }
  const $ = id => {
    const key = id.startsWith("#") ? id.slice(1) : id;
    if (!elements.has(key)) elements.set(key, new Element(key));
    return elements.get(key);
  };
  const context = {
    $, Audio,
    URL: {
      createObjectURL() { objectUrl += 1; return `blob:offline-${objectUrl}`; },
      revokeObjectURL(url) { revoked.push(url); },
    },
    fetch: fetchImpl || (async () => ({ ok: true, status: 200, blob: async () => new Blob(["audio"]) })),
    api: apiImpl,
    saveVoice: async () => ({}),
    hasVoiceDraft: () => false,
    VOICE_TTS_FIELDS: [],
    setVoiceResult(text, cls, id = "v-result") { $(id).textContent = text; $(id).className = `test-result ${cls}`; },
    toast(text, isError) { toasts.push({ text, isError }); },
    console,
    encodeURIComponent,
    Blob,
    Promise,
    Error,
  };
  const source = `${pickCode}\n${previewCode}\n${noteCode}\n({playVoice, playReferenceAudio, playPreviewAudio, pickIds: PICK_TTS})`;
  const exports = new Script(source, { filename: "app.js (voice preview)" }).runInNewContext(context);
  return { ...exports, elements, audios, revoked, toasts, fetchImpl, apiImpl };
}

const okResponse = () => ({ ok: true, status: 200, blob: async () => new Blob(["audio"]) });

test("voice selection keeps the three providers and reports successful playback", async () => {
  const calls = [];
  const rig = fixture({ fetchImpl: async (path, options) => {
    calls.push([path, options.body]);
    return okResponse();
  } });
  assert.deepEqual(Array.from(rig.pickIds), ["local", "siliconflow", "edge"]);
  const btn = new Element("voice-play"); btn.textContent = "▶";
  const result = new Element("v-result");
  await rig.playVoice("local", "voice-recovered", btn, result);
  assert.deepEqual(calls, [["/api/voice/preview", JSON.stringify({ tts: "local", voice: "voice-recovered" })]]);
  assert.equal(rig.audios[0].playCalls, 1);
  assert.equal(result.textContent, "");
  assert.equal(result.className, "test-result");
  assert.equal(btn.disabled, false);
  assert.equal(btn.textContent, "▶");
});

test("voice selection marks a rejected play as failed", async () => {
  const rig = fixture({ rejectPlay: new Error("浏览器拒绝播放") });
  const btn = new Element("voice-play"); btn.textContent = "▶";
  const result = new Element("v-result");
  await rig.playVoice("edge", "voice-recovered", btn, result);
  assert.match(result.textContent, /试听失败：浏览器拒绝播放/);
  assert.match(result.className, /neg/);
  assert.equal(btn.disabled, false);
});

test("reference recording reports success and rejected playback", async () => {
  const successCalls = [];
  const success = fixture({ fetchImpl: async path => {
    successCalls.push(path);
    return okResponse();
  } });
  await success.playReferenceAudio("sample-1");
  assert.deepEqual(successCalls, ["/api/voice/design/ref/sample-1"]);
  assert.equal(success.audios[0].playCalls, 1);
  assert.equal(success.elements.get("v-result")?.textContent || "", "");

  const failed = fixture({ rejectPlay: new Error("参考录音不可播放") });
  await failed.playReferenceAudio("sample-1");
  assert.match(failed.elements.get("v-result").textContent, /参考录音播放失败：参考录音不可播放/);
  assert.match(failed.elements.get("v-result").className, /neg/);
});

test("main preview reports active only after play succeeds", async () => {
  const rig = fixture({ fetchImpl: async path => {
    assert.equal(path, "/api/voice/preview");
    return okResponse();
  } });
  await rig.elements.get("v-preview").click();
  assert.equal(rig.elements.get("v-result").textContent, "正在播放试听（设置已保存）。");
  assert.match(rig.elements.get("v-result").className, /ok/);
  assert.equal(rig.audios[0].playCalls, 1);
});

test("main preview reports rejected playback as failed and request failure as unknown", async () => {
  const rejected = fixture({ rejectPlay: new Error("浏览器拒绝播放") });
  await rejected.elements.get("v-preview").click();
  assert.match(rejected.elements.get("v-result").textContent, /试听失败：浏览器拒绝播放/);
  assert.match(rejected.elements.get("v-result").className, /neg/);
  assert.equal(rejected.toasts.at(-1).isError, true);

  const unknownError = new Error("模拟断线"); unknownError.unknown = true;
  const unknown = fixture({ fetchImpl: async () => { throw unknownError; } });
  await unknown.elements.get("v-preview").click();
  assert.match(unknown.elements.get("v-result").textContent, /未确认：模拟断线/);
  assert.doesNotMatch(unknown.elements.get("v-result").className, /neg/);
  assert.equal(unknown.toasts.at(-1).isError, true);
});

test("main preview marks a play result without a promise as unknown", async () => {
  const rig = fixture({ noPlayPromise: true });
  await rig.elements.get("v-preview").click();
  assert.match(rig.elements.get("v-result").textContent, /未确认：播放结果未确认/);
  assert.doesNotMatch(rig.elements.get("v-result").className, /neg/);
  assert.equal(rig.audios[0].playCalls, 1);
});

test("generated voice preview waits for playback before showing success", async () => {
  let resolvePlay;
  const playPromise = new Promise(resolve => { resolvePlay = resolve; });
  const rig = fixture({ playPromise, apiImpl: async path => {
    assert.equal(path, "/api/voice/note-test");
    return { ok: true, seconds: 1, file: "offline.wav" };
  } });
  const run = rig.elements.get("v-note-test").click();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(rig.elements.get("v-note-result").textContent, "正在生成试听语音…");
  resolvePlay();
  await run;
  assert.equal(rig.elements.get("v-note-result").textContent, "已生成试听语音（1 秒）");
  assert.match(rig.elements.get("v-note-result").className, /ok/);
});

test("generated voice preview reports playback rejection", async () => {
  const rig = fixture({ rejectPlay: new Error("浏览器拒绝播放"), apiImpl: async path => {
    assert.equal(path, "/api/voice/note-test");
    return { ok: true, seconds: 1, file: "offline.wav" };
  } });
  await rig.elements.get("v-note-test").click();
  assert.match(rig.elements.get("v-note-result").textContent, /已生成试听语音，但播放失败：浏览器拒绝播放/);
  assert.match(rig.elements.get("v-note-result").className, /neg/);
});
