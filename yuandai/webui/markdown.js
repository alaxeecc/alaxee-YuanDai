// ---------- Markdown 排版（先转义再排版，不执行任何 HTML） ----------
// 12-07 他：远黛回答的格式还是不太好。以前那个只认最简单的几种写法，云端模型常写的分隔线 ---、*斜体*、
// 缩进的子列表、~~删除线~~、##### 小标题、几行连着的引用、任务清单都原样露出符号。这里补全常见的写法；
// 回答边写边显示时（草稿）也用它：代码块还没写完（只有开头的 ```）也照样排成代码块。
// 只用浏览器自带的东西；node 里也能 require（tests/test_markdown.py 用）。

function escapeHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

// 电脑上的路径（C:\…、D:/…、\\服务器\…）：做成能点的，点一下打开；旁边的小按钮在文件夹里显示（12-07 他：给个路径还得自己复制去找）。
// 输入已经转义过，放进属性里也安全（引号都转义了）
const MD_PATH = /^(?:[A-Za-z]:[\\/]|\\\\[^\\\s]+\\)[^<>"|?*\n]*$/;
function pathLink(p, inner) {
  return `<a class="path-link" href="#" data-path="${p}" title="点一下打开">${inner}</a>` +
    `<button type="button" class="path-reveal" data-path="${p}" title="在文件夹里显示" aria-label="在文件夹里显示"></button>`;
}

// 裁掉路径后面跟着的句子部分（返回值一定是原文的前缀，剩下的留在外面显示）。
// 12-08：带空格的路径以前截断在第一个空格；现在整条算，再把尾巴上的句子裁掉——
// “…b.txt 试试”（中文尾巴）、“…b.txt.”（句号）、“(…b.txt)”（括号配平）、
// “C:\a\b.txt 和 D:\c\d.log”（后面还有另一条路径）都只留前一条；
// 而 `C:\Program Files\app`（空格后还有分隔符）、`C:\Program Files`（句尾）整条保留。
function trimPathLink(p) {
  const rstrip = (s) => s.replace(/[.,:;']+$/, "");
  for (let i = 0; i < 40; i++) {
    const before = p;
    p = rstrip(p);
    if ((p.match(/\)/g) || []).length > (p.match(/\(/g) || []).length) p = rstrip(p.replace(/\)$/, ""));
    const sp = p.lastIndexOf(" ");
    if (sp > 3) {
      const tail = p.slice(sp + 1), head = p.slice(0, sp);
      const noSep = !/[\\/]/.test(tail);
      const newPage = /(?:[A-Za-z]:[\\/]|\\\\)/.test(tail);           // 空格后是另一条路径
      const cjkJunk = noSep && /[\u4e00-\u9fff]/.test(tail) && !/\.[A-Za-z0-9]{1,8}$/.test(tail);
      const afterFile = noSep && /\.[A-Za-z0-9]{1,8}$/.test(head);
      if (newPage || cjkJunk || afterFile) { p = head; continue; }
    }
    const glue = /\.[A-Za-z0-9]{1,8}(?=[\u4e00-\u9fff])/.exec(p);         // b.txt然后：扩展名后贴中文
    if (glue) { p = p.slice(0, glue.index + glue[0].length); continue; }
    if (p === before) break;
  }
  return rstrip(p);
}

// 行内：`代码`、**粗**、*斜*、~~删~~、[链接](http…)、裸链接、电脑上的路径。输入已经转义过
function inlineMd(s) {
  const keep = [];
  const hold = (html) => { keep.push(html); return `\u0000${keep.length - 1}\u0000`; };
  s = s.replace(/(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)/g, (_, _t, c) => {
    const code = c.trim() || c;
    return hold(MD_PATH.test(code.trim()) ? pathLink(code.trim(), `<code>${code}</code>`) : `<code>${code}</code>`);
  });
  s = s.replace(/\\([\\`*_~\[\]()#+\-.!|>])/g, (_, c) => hold(c));                 // \* 这种：就是那个符号
  s = s.replace(/!\[([^\]]*)\]\((https?:\/\/[^\s)]+)\)/g, (_, alt, url) =>
    hold(`<a href="${url}" target="_blank" rel="noopener noreferrer">${alt || "图片"}</a>`));
  s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, t, url) =>
    hold(`<a href="${url}" target="_blank" rel="noopener noreferrer">${t}</a>`));
  s = s.replace(/(^|[\s（(：:，,])(https?:\/\/[^\s<）)，。、；]+)/g, (_, pre, url) =>
    pre + hold(`<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`));
  // 不在 `` 里的路径：整条都链上（含空格），句子尾巴裁掉留在原文。
  // 12-08 他：“她对话里提供的路径打开是错的”——以前到第一个空格就停：
  // `C:\Program Files\app\config.json` 被截成 `C:\Program`，点开就去了别的地方。
  s = s.replace(/(^|[^A-Za-z0-9_\\/])((?:[A-Za-z]:[\\/]|\\\\[^\s]+\\)[^\n<>"|?*，。；、！？：（））】」\u0000]+)/g,
    (_, pre, p) => {
      const cut = trimPathLink(p);
      return pre + (cut.length > 3 ? hold(pathLink(cut, cut)) + p.slice(cut.length) : p);
    });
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
  let t = `<div class="table-frame"><div class="table-wrap" tabindex="0" role="region" aria-label="表格"><table><thead><tr>${head.map((c, k) => `<th${at(k)}>${c}</th>`).join("")}</tr></thead><tbody>`;
  i += 2;
  while (i < lines.length && MD_TROW.test(lines[i])) {
    const row = cells(lines[i]);
    t += `<tr>${head.map((_, k) => `<td${at(k)}>${row[k] ?? ""}</td>`).join("")}</tr>`;
    i++;
  }
  return [t + '</tbody></table></div><small class="table-scroll-hint" hidden>左右滑动查看完整表格</small></div>', i];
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
    const t = body[0] ? body[0].match(/^\[( |x|X)\]\s+(.*)$/) : null;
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
      html += codeBlock(code, lang);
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

// 代码块：上面一条写着什么语言、几行，带“复制”；很长的（整份网页、整个文件）默认折起来，点开再看——
// 12-07 他：她把整个 HTML 铺在聊天框里，翻都要翻好久
const MD_FOLD_LINES = 24;
function codeBlock(lines, lang) {
  const pre = `<pre${lang ? ` data-lang="${lang}"` : ""} tabindex="0" role="region" aria-label="代码"><code>${lines.join("\n")}</code></pre>`;
  const n = lines.length;
  const label = `${lang || "代码"} · ${n} 行`;
  const actions = `<span class="code-actions"><button type="button" class="code-wrap" aria-pressed="false" title="切换代码自动换行">自动换行</button><button type="button" class="code-copy" title="复制这段代码">复制</button></span>`;
  if (n <= MD_FOLD_LINES) return `<div class="code-block"><div class="code-head"><span>${label}</span>${actions}</div>${pre}</div>`;
  return `<details class="code-block code-fold"><summary class="code-head"><span>${label}（点开看）</span>${actions}</summary>${pre}</details>`;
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
