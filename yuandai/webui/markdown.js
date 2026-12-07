// ---------- Markdown 排版（先转义再排版，不执行任何 HTML） ----------
// 12-07 他：远黛回答的格式还是不太好。以前那个只认最简单的几种写法，云端模型常写的分隔线 ---、*斜体*、
// 缩进的子列表、~~删除线~~、##### 小标题、几行连着的引用、任务清单都原样露出符号。这里补全常见的写法；
// 回答边写边显示时（草稿）也用它：代码块还没写完（只有开头的 ```）也照样排成代码块。
// 只用浏览器自带的东西；node 里也能 require（tests/test_markdown.py 用）。

function escapeHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

// 行内：`代码`、**粗**、*斜*、~~删~~、[链接](http…)、裸链接。输入已经转义过
function inlineMd(s) {
  const keep = [];
  const hold = (html) => { keep.push(html); return `\u0000${keep.length - 1}\u0000`; };
  s = s.replace(/(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)/g, (_, _t, c) => hold(`<code>${c.trim() || c}</code>`));
  s = s.replace(/\\([\\`*_~\[\]()#+\-.!|>])/g, (_, c) => hold(c));                 // \* 这种：就是那个符号
  s = s.replace(/!\[([^\]]*)\]\((https?:\/\/[^\s)]+)\)/g, (_, alt, url) =>
    hold(`<a href="${url}" target="_blank" rel="noopener noreferrer">${alt || "图片"}</a>`));
  s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, t, url) =>
    hold(`<a href="${url}" target="_blank" rel="noopener noreferrer">${t}</a>`));
  s = s.replace(/(^|[\s（(：:，,])(https?:\/\/[^\s<）)，。、；]+)/g, (_, pre, url) =>
    pre + hold(`<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`));
  s = s.replace(/\*\*\*(?=\S)([\s\S]*?\S)\*\*\*/g, "<strong><em>$1</em></strong>");
  s = s.replace(/\*\*(?=\S)([\s\S]*?\S)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/(^|[^\w])__(?=\S)([\s\S]*?\S)__(?!\w)/g, "$1<strong>$2</strong>");
  s = s.replace(/(^|[^*\w])\*([^\s*]|[^\s*][^*\n]*?[^\s*])\*(?!\*)/g, "$1<em>$2</em>");
  s = s.replace(/(^|[\s(（])_(?=[^\s_])([^_\n]*?[^\s_])_(?=$|[\s).,，。!?！？、；;:：)）])/g, "$1<em>$2</em>");
  s = s.replace(/~~(?=\S)([\s\S]*?\S)~~/g, "<del>$1</del>");
  for (let i = 0; i < 3 && /\u0000\d+\u0000/.test(s); i++) s = s.replace(/\u0000(\d+)\u0000/g, (_, i2) => keep[+i2]);
  return s;
}

const MD_FENCE = /^\s{0,3}(`{3,}|~{3,})\s*([\w+#.-]*)[^`]*$/;
const MD_HR = /^\s{0,3}([-*_])(?:\s*\1){2,}\s*$/;
const MD_HEAD = /^\s{0,3}(#{1,6})\s+(.*?)(?:\s+#+\s*)?$/;
const MD_ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const MD_EMPTY_ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s*$/;
const MD_QUOTE = /^\s{0,3}&gt;\s?(.*)$/;
const MD_TROW = /^\s*\|.*\|\s*$/;
const MD_TSEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

function mdIndent(line) {
  let n = 0;
  for (const c of line) { if (c === " ") n++; else if (c === "\t") n += 4; else break; }
  return n;
}
function mdDedent(line, n) {
  let i = 0, w = 0;
  while (i < line.length && w < n && (line[i] === " " || line[i] === "\t")) { w += line[i] === "\t" ? 4 : 1; i++; }
  return line.slice(i);
}
function mdStartsBlock(line) {
  return MD_FENCE.test(line) || MD_HR.test(line) || MD_HEAD.test(line) || MD_ITEM.test(line) || MD_QUOTE.test(line);
}

function mdTable(lines, i) {
  const cells = (l) => {
    const row = l.trim().replace(/^\|/, "").replace(/\|$/, "");
    return row.split(/(?<!\\)\|/).map((c) => inlineMd(c.trim()));
  };
  const aligns = lines[i + 1].trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => {
    c = c.trim();
    return c.startsWith(":") && c.endsWith(":") ? "center" : c.endsWith(":") ? "right" : "";
  });
  const at = (k) => (aligns[k] ? ` style="text-align:${aligns[k]}"` : "");
  const head = cells(lines[i]);
  let t = `<div class="table-wrap"><table><thead><tr>${head.map((c, k) => `<th${at(k)}>${c}</th>`).join("")}</tr></thead><tbody>`;
  i += 2;
  while (i < lines.length && MD_TROW.test(lines[i])) {
    const row = cells(lines[i]);
    t += `<tr>${head.map((_, k) => `<td${at(k)}>${row[k] ?? ""}</td>`).join("")}</tr>`;
    i++;
  }
  return [t + "</tbody></table></div>", i];
}

// 一个列表（同一层的几项）：返回 [html, 下一行]
function mdList(lines, i) {
  const first = lines[i].match(MD_ITEM) || lines[i].match(MD_EMPTY_ITEM);
  const base = mdIndent(lines[i]);
  const ordered = /\d/.test(first[2]);
  const start = ordered ? parseInt(first[2], 10) : 1;
  let html = ordered ? (start !== 1 ? `<ol start="${start}">` : "<ol>") : "<ul>";
  let loose = false;
  const items = [];
  while (i < lines.length) {
    const m = lines[i].match(MD_ITEM) || lines[i].match(MD_EMPTY_ITEM);
    if (!m || mdIndent(lines[i]) !== base || /\d/.test(m[2]) !== ordered) break;
    const text = m[3] || "";
    const contentAt = base + m[2].length + 1;
    const body = [text];
    i++;
    let blank = false;
    while (i < lines.length) {
      const l = lines[i];
      if (!l.trim()) { blank = true; body.push(""); i++; continue; }
      const ind = mdIndent(l);
      if (ind > base) { body.push(mdDedent(l, Math.min(ind, contentAt))); blank = false; i++; continue; }
      if (!blank && !mdStartsBlock(l) && !MD_TROW.test(l)) { body.push(l.trim()); i++; continue; }   // 接着上一行写的（没缩进）
      break;
    }
    while (body.length && !body[body.length - 1].trim()) { body.pop(); }
    if (blank && i < lines.length) {
      const nm = lines[i].match(MD_ITEM);
      if (nm && mdIndent(lines[i]) === base && /\d/.test(nm[2]) === ordered) loose = true;   // 项和项之间空了一行
    }
    items.push(body);
  }
  for (const body of items) {
    let check = "";
    const t = body[0].match(/^\[( |x|X)\]\s+(.*)$/);
    if (t) {
      check = `<input type="checkbox" disabled${t[1] !== " " ? " checked" : ""}> `;
      body[0] = t[2];
    }
    let inner = mdBlocks(body);
    const single = inner.match(/^<p>([\s\S]*?)<\/p>([\s\S]*)$/);
    if (!loose && single && !/<p>/.test(single[2])) inner = single[1] + single[2];
    html += `<li${check ? ' class="task"' : ""}>${check}${inner}</li>`;
  }
  return [html + (ordered ? "</ol>" : "</ul>"), i];
}

// 一串行 → HTML（引用、列表里面的内容也走这里）
function mdBlocks(lines) {
  let html = "";
  let para = [];
  const flush = () => { if (para.length) { html += `<p>${para.map(inlineMd).join("<br>")}</p>`; para = []; } };
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    let m;
    if (!line.trim()) { flush(); i++; continue; }
    if ((m = line.match(MD_FENCE))) {
      flush();
      const mark = m[1];
      const lang = m[2];
      const code = [];
      i++;
      while (i < lines.length && !new RegExp(`^\\s{0,3}${mark[0] === "`" ? "`" : "~"}{${mark.length},}\\s*$`).test(lines[i])) {
        code.push(lines[i]); i++;
      }
      i++;                                  // 结尾的 ```（还没写到也没关系）
      html += `<pre${lang ? ` data-lang="${lang}"` : ""}><code>${code.join("\n")}</code></pre>`;
      continue;
    }
    if (MD_TROW.test(line) && i + 1 < lines.length && MD_TSEP.test(lines[i + 1])) {
      flush();
      const [t, next] = mdTable(lines, i);
      html += t; i = next; continue;
    }
    if (MD_HR.test(line)) {
      // “文字\n---” 按规范是上一行当标题；聊天里几乎都是当分隔线用的，就当分隔线
      flush(); html += "<hr>"; i++; continue;
    }
    if ((m = line.match(MD_HEAD))) {
      flush();
      const n = m[1].length;
      html += `<h${n}>${inlineMd(m[2])}</h${n}>`; i++; continue;
    }
    if (/^\s{0,3}=+\s*$/.test(line) && para.length === 1) {
      html += `<h1>${inlineMd(para[0])}</h1>`; para = []; i++; continue;
    }
    if (MD_QUOTE.test(line)) {
      flush();
      const inner = [];
      while (i < lines.length) {
        const q = lines[i].match(MD_QUOTE);
        if (q) { inner.push(q[1]); i++; continue; }
        if (lines[i].trim() && inner.length && inner[inner.length - 1].trim() && !mdStartsBlock(lines[i])) { inner.push(lines[i]); i++; continue; }
        break;
      }
      html += `<blockquote>${mdBlocks(inner)}</blockquote>`;
      continue;
    }
    if (MD_ITEM.test(line)) {
      flush();
      const [l, next] = mdList(lines, i);
      html += l; i = next; continue;
    }
    para.push(line.replace(/^\s+/, "").replace(/\s{2,}$/, ""));
    i++;
  }
  flush();
  return html;
}

function renderMarkdown(src) {
  const text = escapeHtml(String(src || "").replace(/\r\n?/g, "\n").replace(/\u0000/g, ""));
  return mdBlocks(text.split("\n"));
}

// 边写边显示的草稿：把她回答里的【语音】【表情包：…】【图片：…】【动作：…】这些标记拿掉（正式回答里程序会拿掉），
// 末尾写了一半的标记（“【表情”）也先不显示
function cleanDraft(text) {
  let s = String(text || "");
  s = s.replace(/^\s*<think>[\s\S]*?(<\/think>|$)/, "");
  s = s.replace(/【(?:语音|表情包[：:][^】\n]*|图片[：:][^】\n]*|动作[：:][^】\n]*)】[ \t]*\n?/g, "");
  s = s.replace(/〔程序记录[^〕]*〕?/g, "");
  s = s.replace(/【[^】\n]{0,20}$/, "");
  return s.replace(/^\s+/, "");
}

if (typeof module !== "undefined" && module.exports) module.exports = { escapeHtml, inlineMd, renderMarkdown, cleanDraft };
