/** Shared strict JSON implementation. Only two fixed profiles; no I/O, HTTP or authorization. */
const typed = Object.getPrototypeOf(Uint8Array.prototype);
const lengthOf = Object.getOwnPropertyDescriptor(typed, 'byteLength').get;
const bufferOf = Object.getOwnPropertyDescriptor(typed, 'buffer').get;
const kindOf = Object.getOwnPropertyDescriptor(typed, Symbol.toStringTag).get;
const bufferLengthOf = Object.getOwnPropertyDescriptor(ArrayBuffer.prototype, 'byteLength').get;
const setBytes = Uint8Array.prototype.set;
const fillBytes = Uint8Array.prototype.fill;

// Private factory: callers cannot supply an arbitrary byte/structure budget.
function fixedProfile(raw_bytes) {
  const LIMITS = Object.freeze({ raw_bytes, nodes: 20000, depth: 32, entries: 128, string_code_points: 16384 });
  const codes = new Set(['RAW_INPUT_INVALID', 'RAW_BYTES_EXCEEDED', 'UTF8_INVALID', 'JSON_SYNTAX_INVALID',
    'DUPLICATE_KEY', 'NUMBER_INVALID', 'STRING_INVALID', 'LIMIT_EXCEEDED', 'BODY_STATE_INVALID', 'BODY_ABORTED']);
  const failure = code => Object.freeze({ valid: false, code, authorization_granted: false });
  const stop = code => { throw code; };
  const caught = error => failure(codes.has(error) ? error : 'DECODE_UNAVAILABLE');
  const receiving = Object.freeze({ valid: true, state: 'receiving', authorization_granted: false });

  // Intrinsic typed-array operations do not read user .length/.buffer/iterator getters.
  // Exact local Uint8Array/Buffer profiles only; shared storage is not a stable snapshot.
  function byteLength(input) {
    if (!ArrayBuffer.isView(input) || ![Uint8Array.prototype, Buffer.prototype].includes(Object.getPrototypeOf(input))
      || kindOf.call(input) !== 'Uint8Array') stop('RAW_INPUT_INVALID');
    const buffer = bufferOf.call(input);
    if (Object.getPrototypeOf(buffer) !== ArrayBuffer.prototype) stop('RAW_INPUT_INVALID');
    try { bufferLengthOf.call(buffer); new Uint8Array(buffer, 0, 0); } catch { stop('RAW_INPUT_INVALID'); }
    return lengthOf.call(input);
  }
  function snapshot(input) {
    const length = byteLength(input);
    if (length > LIMITS.raw_bytes) stop('RAW_BYTES_EXCEEDED');
    const copy = new Uint8Array(length);
    setBytes.call(copy, input);
    return copy;
  }

  // Decimal equality to the shortest JSON spelling of the resulting Number.
  // This accepts normal JSON fractions (0.1), not exact binary-rational arithmetic.
  // It rejects extra precision, nonzero underflow, overflow and unsafe integers.
  // No huge BigInt/powers: the raw byte limit bounds coefficient work; nonzero
  // finite results cannot need an exponent beyond that limit plus binary64 range.
  function decimal(text) {
    const negative = text[0] === '-';
    const [coefficient, exponent = '0'] = (negative ? text.slice(1) : text).toLowerCase().split('e');
    const point = coefficient.indexOf('.');
    const fraction = point < 0 ? 0 : coefficient.length - point - 1;
    const digits = coefficient.replace('.', '');
    let first = 0, end = digits.length;
    while (first < end && digits[first] === '0') first++;
    if (first === end) return '0';
    while (digits[end - 1] === '0') end--;
    const significant = digits.slice(first, end), e = Number(exponent);
    if (!Number.isSafeInteger(e) || Math.abs(e) > LIMITS.raw_bytes + 400) stop('NUMBER_INVALID');
    return `${negative ? '-' : ''}${significant}e${e - fraction + digits.length - end}`;
  }

  function parse(source) {
    let at = 0, nodes = 0;
    const digit = c => c >= '0' && c <= '9';
    function whitespace() { while (' \t\r\n'.includes(source[at]) && at < source.length) at++; }
    function string() {
      if (source[at++] !== '"') stop('JSON_SYNTAX_INVALID');
      const parts = [];
      let start = at;
      while (at < source.length) {
        const c = source.charCodeAt(at++);
        if (c < 32) stop('JSON_SYNTAX_INVALID');
        if (c === 34) {
          parts.push(source.slice(start, at - 1));
          const value = parts.join('');
          if (value.includes('\u0000') || !value.isWellFormed()) stop('STRING_INVALID');
          let points = 0;
          for (const unused of value) { if (++points > LIMITS.string_code_points) stop('LIMIT_EXCEEDED'); }
          return value;
        }
        if (c !== 92) continue;
        parts.push(source.slice(start, at - 1));
        const escape = source[at++];
        if (escape === 'u') {
          const hex = source.slice(at, at + 4);
          if (!/^[0-9a-fA-F]{4}$/.test(hex)) stop('JSON_SYNTAX_INVALID');
          parts.push(String.fromCharCode(parseInt(hex, 16))); at += 4;
        } else {
          const escapes = { '"': '"', '\\': '\\', '/': '/', b: '\b', f: '\f', n: '\n', r: '\r', t: '\t' };
          if (!Object.hasOwn(escapes, escape)) stop('JSON_SYNTAX_INVALID');
          parts.push(escapes[escape]);
        }
        start = at;
      }
      stop('JSON_SYNTAX_INVALID');
    }
    function number() {
      const start = at;
      if (source[at] === '-') at++;
      if (source[at] === '0') at++;
      else {
        if (!(source[at] >= '1' && source[at] <= '9')) stop('JSON_SYNTAX_INVALID');
        while (digit(source[at])) at++;
      }
      if (source[at] === '.') {
        at++;
        if (!digit(source[at])) stop('JSON_SYNTAX_INVALID');
        while (digit(source[at])) at++;
      }
      if (source[at] === 'e' || source[at] === 'E') {
        at++;
        if (source[at] === '+' || source[at] === '-') at++;
        if (!digit(source[at])) stop('JSON_SYNTAX_INVALID');
        while (digit(source[at])) at++;
      }
      const lexeme = source.slice(start, at), value = Number(lexeme);
      if (!Number.isFinite(value) || (Number.isInteger(value) && !Number.isSafeInteger(value))) stop('NUMBER_INVALID');
      if (decimal(lexeme) !== decimal(JSON.stringify(value))) stop('NUMBER_INVALID');
      return value;
    }
    function value(depth) {
      if (++nodes > LIMITS.nodes || depth > LIMITS.depth) stop('LIMIT_EXCEEDED');
      whitespace();
      const c = source[at];
      if (c === '"') return string();
      if (c === '-' || digit(c)) return number();
      if (c === '{') {
        at++; whitespace();
        const object = {}, keys = new Set();
        if (source[at] === '}') { at++; return Object.freeze(object); }
        while (true) {
          const key = string();
          if (keys.has(key)) stop('DUPLICATE_KEY');
          if (keys.size >= LIMITS.entries) stop('LIMIT_EXCEEDED');
          keys.add(key); whitespace();
          if (source[at++] !== ':') stop('JSON_SYNTAX_INVALID');
          // __proto__/constructor/toJSON are inert own JSON data, never setters.
          Object.defineProperty(object, key, { value: value(depth + 1), enumerable: true, writable: true, configurable: true });
          whitespace();
          const delimiter = source[at++];
          if (delimiter === '}') return Object.freeze(object);
          if (delimiter !== ',') stop('JSON_SYNTAX_INVALID');
          whitespace();
        }
      }
      if (c === '[') {
        at++; whitespace();
        const array = [];
        if (source[at] === ']') { at++; return Object.freeze(array); }
        while (true) {
          if (array.length >= LIMITS.entries) stop('LIMIT_EXCEEDED');
          array.push(value(depth + 1)); whitespace();
          const delimiter = source[at++];
          if (delimiter === ']') return Object.freeze(array);
          if (delimiter !== ',') stop('JSON_SYNTAX_INVALID');
        }
      }
      for (const [literal, decoded] of [['true', true], ['false', false], ['null', null]]) {
        if (source.startsWith(literal, at)) { at += literal.length; return decoded; }
      }
      stop('JSON_SYNTAX_INVALID');
    }
    const result = value(0);
    whitespace();
    if (at !== source.length) stop('JSON_SYNTAX_INVALID');
    return result;
  }

  function decodeRawJson(input) {
    try {
      const bytes = snapshot(input); // limit before copying, UTF-8 or JSON parsing
      let text;
      try { text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes); }
      catch { return failure('UTF8_INVALID'); }
      return Object.freeze({ valid: true, value: parse(text), authorization_granted: false });
    } catch (error) { return caught(error); }
  }

  // Synchronous collection only: no HTTP framing/headers, decompression, network,
  // timers or async iterator callbacks. Host must call finish only on verified EOF.
  function createRawJsonDecoder() {
    let state = 'receiving', storage = null, used = 0;
    function clear() { if (storage) fillBytes.call(storage, 0); storage = null; used = 0; }
    return Object.freeze({
      write(input) {
        if (state !== 'receiving') return failure('BODY_STATE_INVALID');
        try {
          const length = byteLength(input);
          if (length > LIMITS.raw_bytes - used) stop('RAW_BYTES_EXCEEDED');
          if (length) {
            storage ??= new Uint8Array(LIMITS.raw_bytes);
            setBytes.call(storage, input, used); used += length;
          }
          return receiving;
        } catch (error) { state = 'failed'; clear(); return caught(error); }
      },
      finish() {
        if (state !== 'receiving') return failure('BODY_STATE_INVALID');
        state = 'finished';
        try { return decodeRawJson(storage ? new Uint8Array(storage.buffer, 0, used) : new Uint8Array()); }
        finally { clear(); }
      },
      abort() {
        if (state !== 'receiving') return failure('BODY_STATE_INVALID');
        state = 'aborted'; clear(); return failure('BODY_ABORTED');
      },
    });
  }
  return Object.freeze({ limits: LIMITS, decode: decodeRawJson, createDecoder: createRawJsonDecoder });
}

const requestProfile = fixedProfile(262144);
const responseProfile = fixedProfile(1048576);

// Original public request entry points: callers cannot choose or enlarge limits.
export const LIMITS = requestProfile.limits;
export function decodeRawJson(input) {
  return requestProfile.decode(input);
}
export function createRawJsonDecoder() {
  return requestProfile.createDecoder();
}

// Additional fixed response entry points; same strict implementation, not a request option.
export const RESPONSE_LIMITS = responseProfile.limits;
export function decodeResponseJson(input) {
  return responseProfile.decode(input);
}
export function createResponseJsonDecoder() {
  return responseProfile.createDecoder();
}
