// 在源码目录旁生成可直接双击的 HTML；不需要资源服务器或 npm 安装。
import {readFile, writeFile} from 'node:fs/promises';
const file = name => new URL(name, import.meta.url);
const text = name => readFile(file(name), 'utf8');
export async function standalone() {
  let html = await text('index.html');
  for (const path of ['flow.css','reader.css','flow-core.js','reader.js']) {
    const css = path.endsWith('.css');
    const ref = css ? `<link rel="stylesheet" href="${path}">` : `<script src="${path}"></script>`;
    if (!html.includes(ref)) throw new Error(`模板缺少 ${path}`);
    const tag = css ? 'style' : 'script', body = await text(path);
    if (body.toLowerCase().includes(`</${tag}`)) throw new Error(`${path} 不能直接内联`);
    html = html.replace(ref, () => `<${tag}>\n${body}</${tag}>`);
  }
  const image = await readFile(file('ferry.webp'));
  return html.replace('src="ferry.webp"', `src="data:image/webp;base64,${image.toString('base64')}"`);
}
if (import.meta.main) {
  const html = await standalone();
  await writeFile(file('flow-portable.html'), html);
  console.log(`flow-portable.html · ${Buffer.byteLength(html)} bytes`);
}
