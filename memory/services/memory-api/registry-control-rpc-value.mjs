/** LOCAL fixed-private-binding DTO adapter ONLY. Symbol.dispose is runtime lifetime metadata, NEVER source/identity/authorization evidence. */
const bad = () => { throw new Error('REGISTRY_CONTROL_UNAVAILABLE'); };
const need = value => { if (!value) bad(); };
const encoder = new TextEncoder();
export function snapshotLocalRegistryControlRpcValue(raw) {
  let dispose;
  try {
    need(arguments.length === 1 && raw && typeof raw === 'object' && typeof Symbol.dispose === 'symbol');
    const d = Object.getOwnPropertyDescriptor(raw, Symbol.dispose);
    need(d && Object.hasOwn(d, 'value') && typeof d.value === 'function'); dispose = d.value;
    let nodes = 0, bytes = 0;
    const charge = text => { need(text.length <= 32768 - bytes); bytes += encoder.encode(text).length; need(bytes <= 32768); };
    function copy(value, depth = 0) {
      need(++nodes <= 4096 && depth <= 8);
      if (value === null || typeof value === 'boolean') return value;
      if (typeof value === 'number') { need(Number.isSafeInteger(value)); return value; }
      if (typeof value === 'string') { need(value.length <= 32768 && value.isWellFormed()); charge(value); return value; }
      need(value && typeof value === 'object');
      if (Array.isArray(value)) {
        need(depth > 0 && Object.getPrototypeOf(value) === Array.prototype);
        const length = Object.getOwnPropertyDescriptor(value, 'length').value, out = [];
        need(length <= 64 && Reflect.ownKeys(value).length === length + 1);
        for (let i = 0; i < length; i++) { const p = Object.getOwnPropertyDescriptor(value, String(i));
          need(p && Object.hasOwn(p, 'value') && p.enumerable); out.push(copy(p.value, depth + 1)); }
        return Object.freeze(out);
      }
      need([Object.prototype, null].includes(Object.getPrototypeOf(value)));
      const keys = Reflect.ownKeys(value); need(keys.length <= 33); const out = Object.create(null);
      for (const k of keys) {
        if (depth === 0 && k === Symbol.dispose) continue; // ONLY this one already-checked root metadata key, not arbitrary symbols or toJSON.
        need(typeof k === 'string' && k.length <= 64 && k.isWellFormed()); charge(k);
        const p = Object.getOwnPropertyDescriptor(value, k); need(p && Object.hasOwn(p, 'value') && p.enumerable);
        Object.defineProperty(out, k, { value: copy(p.value, depth + 1), enumerable: true });
      }
      return Object.freeze(out); // Preserve ALL business string keys: entry's exact DTO checks still reject unexpected members/true flags.
    }
    try {
      need(!Array.isArray(raw) && [Object.prototype, null].includes(Object.getPrototypeOf(raw)));
      return copy(raw);
    } finally { dispose.call(raw); } // Release known RPC result once after snapshot, including rejected business values.
  } catch { bad(); }
  // The runtime/host/disposer are TCB. Do NOT call this on user inputs or a generic plugin callback and call the symbol "provenance".
}
