/**
 * BERT WordPiece tokenizer, matching the model's own tokenizer.json:
 * BertNormalizer{clean_text, handle_chinese_chars, strip_accents:null, lowercase:false} + BertPreTokenizer + WordPiece("##", 100).
 * Pure data processing; no I/O.
 */
const CJK = [[0x4E00, 0x9FFF], [0x3400, 0x4DBF], [0x20000, 0x2A6DF], [0x2A700, 0x2B73F], [0x2B740, 0x2B81F],
  [0x2B820, 0x2CEAF], [0xF900, 0xFAFF], [0x2F800, 0x2FA1F]];
const isCjk = cp => CJK.some(([a, b]) => cp >= a && cp <= b);
const isWhitespace = c => c === ' ' || c === '\t' || c === '\n' || c === '\r' || /\p{Zs}/u.test(c);
const isControl = c => !(c === '\t' || c === '\n' || c === '\r') && /\p{C}/u.test(c);
// BERT's notion of punctuation: every non-alphanumeric ASCII printable character, plus Unicode category P*.
const isPunct = c => { const cp = c.codePointAt(0); return (cp >= 33 && cp <= 47) || (cp >= 58 && cp <= 64) || (cp >= 91 && cp <= 96) || (cp >= 123 && cp <= 126) || /\p{P}/u.test(c); };

export function createBertTokenizer(vocabText, { maxTokens = 512, maxCharsPerWord = 100 } = {}) {
  const vocab = new Map();
  vocabText.split('\n').forEach((line, i) => { const t = line.replace(/\r$/, ''); if (t !== '' && !vocab.has(t)) vocab.set(t, i); });
  for (const t of ['[CLS]', '[SEP]', '[UNK]']) if (!vocab.has(t)) throw new Error('VOCAB_INVALID');
  const CLS = vocab.get('[CLS]'), SEP = vocab.get('[SEP]'), UNK = vocab.get('[UNK]');

  function words(text) {
    const out = []; let cur = '';
    const flush = () => { if (cur) out.push(cur); cur = ''; };
    for (const c of text) {
      const cp = c.codePointAt(0);
      if (cp === 0 || cp === 0xFFFD || isControl(c)) continue; // clean_text
      if (isWhitespace(c)) { flush(); continue; }
      if (isCjk(cp) || isPunct(c)) { flush(); out.push(c); continue; } // handle_chinese_chars + punctuation split
      cur += c;
    }
    flush();
    return out;
  }
  function wordpiece(word) {
    const chars = [...word];
    if (chars.length > maxCharsPerWord) return [UNK];
    const out = [];
    for (let start = 0; start < chars.length;) {
      let end = chars.length, id;
      for (; start < end; end--) {
        const piece = (start > 0 ? '##' : '') + chars.slice(start, end).join('');
        if (vocab.has(piece)) { id = vocab.get(piece); break; }
      }
      if (id === undefined) return [UNK];
      out.push(id); start = end;
    }
    return out;
  }
  /** [CLS] tokens... [SEP], truncated to maxTokens in total. */
  function encode(text) {
    if (typeof text !== 'string') throw new TypeError('TEXT_REQUIRED');
    const ids = [];
    for (const w of words(text)) { for (const id of wordpiece(w)) { if (ids.length >= maxTokens - 2) break; ids.push(id); } if (ids.length >= maxTokens - 2) break; }
    return [CLS, ...ids, SEP];
  }
  return Object.freeze({ encode, words, size: vocab.size, id: t => vocab.get(t) });
}
