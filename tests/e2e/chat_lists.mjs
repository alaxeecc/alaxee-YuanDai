// node tests/e2e/chat_lists.mjs — 与网页共用 markdown.js，无需浏览器或服务。
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { cleanDraft, renderMarkdown } from '../../yuandai/webui/markdown.js';

// d8c197b 的五个原输入。star_empty 实为星号正文，不能当空项扔掉。
for (const [name, input, html] of [
  ['dash_space', '- \n   \n正文', '<ul><li></li></ul><p>正文</p>'],
  ['star_empty', '- *\n  \n正文', '<ul><li>*</li></ul><p>正文</p>'],
  ['ordered', '1. \n  \n正文', '<ol><li></li></ol><p>正文</p>'],
  ['after_item', '- a\n- \n  \n正文', '<ul><li>a</li><li></li></ul><p>正文</p>'],
  ['indented_only', '- \n   ', '<ul><li></li></ul>'],
  ['普通列表', '- 一\n- 二', '<ul><li>一</li><li>二</li></ul>'],
  ['嵌套与同级', '- a\n  - b\n- c', '<ul><li>a<ul><li>b</li></ul></li><li>c</li></ul>'],
  ['起始编号和复选框', '3. [X] 核对\n4. [ ] 继续', '<ol start="3"><li class="task"><input type="checkbox" disabled checked> 核对</li><li class="task"><input type="checkbox" disabled> 继续</li></ol>'],
]) {
  test(name, () => assert.equal(renderMarkdown(input), html));
}

test('逐字草稿经过空项，补齐后仍是嵌套列表，下一条从普通段落起', () => {
  let draft = '';
  for (const ch of '- 甲\n  - 乙\n- 丙') {
    draft += ch;
    const html = renderMarkdown(cleanDraft(draft));
    if (draft === '- 甲\n  - ') assert.equal(html, '<ul><li>甲<ul><li></li></ul></li></ul>');
  }
  assert.equal(renderMarkdown(draft), '<ul><li>甲<ul><li>乙</li></ul></li><li>丙</li></ul>');
  assert.equal(renderMarkdown('下一条'), '<p>下一条</p>');
});

test('连续消息：空项、普通段落、嵌套列表轮流渲染互不影响', () => {
  const messages = [
    '- \n   \n正文',
    '下一条',
    '再来一条',
    '- 甲\n  - 乙\n- 丙',
    '1. \n  \n结尾',
    '收尾',
  ];
  const expected = [
    '<ul><li></li></ul><p>正文</p>',
    '<p>下一条</p>',
    '<p>再来一条</p>',
    '<ul><li>甲<ul><li>乙</li></ul></li><li>丙</li></ul>',
    '<ol><li></li></ol><p>结尾</p>',
    '<p>收尾</p>',
  ];
  assert.deepEqual(messages.map(renderMarkdown), expected);
  assert.deepEqual(messages.map(renderMarkdown), expected);   // 重渲染同一批消息结果不变
});
