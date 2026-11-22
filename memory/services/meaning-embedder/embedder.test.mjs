import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createEmbedder, textOfMemory, similarity, MODEL_ID, DIMS, DEFAULT_MODEL_DIR, MANIFEST } from './embedder.mjs';
import { createBertTokenizer } from './tokenizer.mjs';
import { tarEntries } from './get-model.mjs';

// Local and offline: any attempt to reach the network fails the suite.
const realFetch = globalThis.fetch; let netAttempts = 0;
globalThis.fetch = async () => { netAttempts++; throw new Error('NETWORK_FORBIDDEN_IN_EMBEDDER_TEST'); };
let e;
before(async () => {
  assert(fs.existsSync(path.join(DEFAULT_MODEL_DIR, 'vocab.txt')), 'MODEL_MISSING: run `node get-model.mjs` in services/meaning-embedder first');
  e = await createEmbedder();
});
after(async () => { await e?.close(); globalThis.fetch = realFetch; assert.equal(netAttempts, 0); console.log('EMBEDDER_NETWORK_ATTEMPTS 0'); });

test('E01 tokenizer follows the model\'s own BERT rules: CJK per character, punctuation split, no lowercasing, controls dropped', () => {
  const t = e.tokenizer;
  assert.deepEqual(t.words('这家外卖味道一般。'), ['这', '家', '外', '卖', '味', '道', '一', '般', '。']);
  assert.deepEqual(t.words('Hello世界，iPhone 15!\u200b\u0007ok $5'), ['Hello', '世', '界', '，', 'iPhone', '15', '!', 'ok', '$', '5']);
  const ids = t.encode('iphone外卖');
  assert.deepEqual(ids, [t.id('[CLS]'), t.id('iphone'), t.id('外'), t.id('卖'), t.id('[SEP]')]);
  assert.equal(t.encode('Hello')[1], t.id('[UNK]')); // lowercase:false, exactly like the model's tokenizer.json.
  assert.deepEqual(t.encode('iphones').slice(1, -1), [t.id('iphone'), t.id('##s')]); // WordPiece continuation.
  assert.equal(t.encode('好'.repeat(2000)).length, 512); // [CLS] + 510 + [SEP].
  assert.deepEqual(t.encode('   '), [t.id('[CLS]'), t.id('[SEP]')]);
  assert.throws(() => createBertTokenizer('a\nb\n'), /VOCAB_INVALID/);
});

test('E02 integrity: a model or vocabulary that is not byte-for-byte the pinned one is refused before use', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'meaning-model-'));
  try {
    fs.mkdirSync(path.join(dir, 'onnx'));
    fs.copyFileSync(path.join(DEFAULT_MODEL_DIR, 'onnx/model_quantized.onnx'), path.join(dir, 'onnx/model_quantized.onnx'));
    await assert.rejects(createEmbedder({ modelDir: dir }), { code: 'MODEL_MISSING' });
    const vocab = fs.readFileSync(path.join(DEFAULT_MODEL_DIR, 'vocab.txt'));
    vocab[vocab.length - 2] ^= 1; fs.writeFileSync(path.join(dir, 'vocab.txt'), vocab);
    await assert.rejects(createEmbedder({ modelDir: dir }), { code: 'MODEL_INTEGRITY' });
    fs.rmSync(path.join(dir, 'vocab.txt')); fs.symlinkSync(path.join(DEFAULT_MODEL_DIR, 'vocab.txt'), path.join(dir, 'vocab.txt'));
    await assert.rejects(createEmbedder({ modelDir: dir }), { code: 'MODEL_INTEGRITY' }); // Not a plain file.
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test('E03 output: 512 numbers of unit length, the same every time, and bad input refused', async () => {
  const a = await e.embed('你说过：这家外卖味道一般'), b = await e.embed('你说过：这家外卖味道一般');
  assert.equal(e.model_id, MODEL_ID); assert.equal(a.length, DIMS); assert(Object.isFrozen(a));
  assert.deepEqual(a, b);
  assert(Math.abs(Math.hypot(...a) - 1) < 1e-4);
  for (const bad of ['', '   ', 42, null, 'x'.repeat(2001)]) await assert.rejects(e.embed(bad), { code: 'TEXT_INVALID' });
  const parallel = await Promise.all(['外卖', '鼠标', '外卖'].map(t => e.embed(t)));
  assert.deepEqual(parallel[0], parallel[2]);
});

test('E04 meaning, not wording: "外卖" finds the meal you complained about; unrelated things stay far', async () => {
  const memories = ['你说过：这家外卖味道一般', '你说过：昨晚点的那家饭不太好吃', '你说过：鼠标不灵敏了', '你说过：下周三要去医院复查', '你说过：周末想去海边走走'];
  const vectors = await Promise.all(memories.map(m => e.embed(m)));
  const rank = async q => { const v = await e.embed(q); return memories.map((m, i) => [similarity(v, vectors[i]), m]).sort((x, y) => y[0] - x[0]).map(x => x[1]); };
  const food = await rank('点的那家饭');
  assert.deepEqual(food.slice(0, 2).sort(), [memories[0], memories[1]].sort()); // No shared words with "这家外卖味道一般", still top two.
  assert.deepEqual((await rank('外卖')).slice(0, 2).sort(), [memories[0], memories[1]].sort());
  assert.equal((await rank('电脑配件'))[0], memories[2]);
  assert.equal((await rank('旅行'))[0], memories[4]);
});

test('E05 setup helpers: memory text is title plus payload words; the tar reader takes only the requested regular files', () => {
  assert.equal(textOfMemory({ title: '你说过：这家外卖味道一般', payload: { words: '这家外卖味道一般', situation: '吃午饭时', n: 3 } }),
    '你说过：这家外卖味道一般；这家外卖味道一般；吃午饭时');
  assert.equal(textOfMemory({ title: '早', payload: { list: ['a', { b: 'c' }] } }), '早；a；c');
  const header = (name, size, type = '0') => { const h = Buffer.alloc(512); h.write(name, 0, 'latin1'); h.write(size.toString(8).padStart(11, '0') + '\0', 124, 'latin1'); h.write(type, 156, 'latin1'); h.write('ustar\0', 257, 'latin1'); return h; };
  const pad = b => Buffer.concat([b, Buffer.alloc((512 - b.length % 512) % 512)]);
  const tar = Buffer.concat([header('package/a', 3), pad(Buffer.from('abc')), header('package/lnk', 0, '2'), header('package/b', 2), pad(Buffer.from('hi')), Buffer.alloc(1024)]);
  const got = tarEntries(tar, new Set(['package/b', 'package/lnk']));
  assert.deepEqual([...got.keys()], ['package/b']); assert.equal(got.get('package/b').toString(), 'hi');
  assert.throws(() => tarEntries(tar.subarray(0, 700), new Set(['package/a', 'package/b'])), /TAR_TRUNCATED/);
  assert.equal(MANIFEST.source.url.startsWith('https://registry.npmjs.org/'), true);
});

test('E06 the runtime\'s own telemetry stays off: no device id or event queue is written, whatever the environment says', async () => {
  const { spawn } = await import('node:child_process');
  // Default onnxruntime-node writes ~/.cache/Microsoft/.../deviceid, onnxruntime.db and ~/.ses at the first session and
  // later tries to upload them; with the switch forced by no-telemetry.mjs nothing is written. A fresh empty HOME must
  // stay empty, even when the caller explicitly tries to turn telemetry back on.
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'embedder-telemetry-'));
  try {
    const script = `import { createEmbedder } from ${JSON.stringify(new URL('./embedder.mjs', import.meta.url).href)};
      const e = await createEmbedder(); await e.embed('这家外卖味道一般'); await e.close();
      console.log(JSON.stringify({ switch: process.env.ORT_DISABLE_TELEMETRY }));`;
    const child = spawn(process.execPath, ['--input-type=module', '-e', script], { stdio: ['ignore', 'pipe', 'pipe'],
      env: { PATH: process.env.PATH, HOME: home, TMPDIR: home, ORT_DISABLE_TELEMETRY: '0' } });
    let out = ''; child.stdout.on('data', d => { out += d; }); child.stderr.on('data', d => { out += d; });
    const code = await new Promise(resolve => child.once('exit', resolve));
    assert.equal(code, 0, out);
    assert.deepEqual(JSON.parse(out.trim().split('\n').at(-1)), { switch: '1' });
    assert.deepEqual(fs.readdirSync(home, { recursive: true }), []);
  } finally { fs.rmSync(home, { recursive: true, force: true }); }
});
