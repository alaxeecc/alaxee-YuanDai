/** 诊断 readJsonl 对 {"a": NaN} 的行为 */
import { readJsonl } from '../mcp/server.mjs';
import { writeFileSync, unlinkSync } from 'fs';
import { tmpdir } from 'os';

const tmpFile = tmpdir() + '/diag.jsonl';
const input = '{"a": NaN}';
writeFileSync(tmpFile, input, 'utf-8');

try {
  const result = readJsonl(tmpFile);
  console.log('readJsonl 成功返回');
  console.log('结果类型:', typeof result);
  console.log('是否是数组:', Array.isArray(result));
  console.log('结果长度:', result?.length);
  console.log('result[0]:', result?.[0]);
  console.log('result[0].a:', result?.[0]?.a);
  console.log('Number.isNaN(result[0].a):', typeof result?.[0]?.a === 'number' && isNaN(result?.[0]?.a));
  // 用更精确的方式序列化
  console.log('自定义序列化:', JSON.stringify(result, (k, v) => typeof v === 'number' && isNaN(v) ? '[NaN]' : v, 2));
} catch (e) {
  console.log('readJsonl 抛出异常');
  console.log('异常类型:', e.constructor.name);
  console.log('异常 code:', e.code);
  console.log('异常 message:', e.message);
}

unlinkSync(tmpFile);
