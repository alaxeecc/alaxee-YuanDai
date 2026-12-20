# 她会做文档（D5 设计记录）

文档这件事分成两半：**生成**（`yuandai/doc_writer.py`）只做 Word（`.docx`）和 Excel（`.xlsx`），**读取**（`yuandai/documents.py`）管 PDF / Word / Excel / PPT。两边都用 Python 自带的 `zipfile` + XML 拼 OOXML，不装东西就能写出能被 Office 打开的表格和文档；只有读 PDF 要 `pypdf`。这是按 2026-11-28 前后落地的代码（`6f030ee`）逐行盘的记录，碰到没验证的、可疑的地方直接写在下面，不改代码。

## 0. 一句话定位

- 生成：她说「写份 Word 报告」「整理成 Excel」，模型给 `make_document` 传 Markdown 正文，工具落盘后立刻读回开头给她核对（`yuandai/doc_writer.py:481-494`）。
- 读取：`read_file` / `search_files` / 他发来的附件都走 `documents.extract`，把文档转成带行号的文字（`yuandai/documents.py:1-10`）。
- 老格式 `.doc/.xls/.ppt` 明确劝另存为新格式；加密 PDF、扫描版 PDF 如实说明读不了（`yuandai/documents.py:24`, `yuandai/documents.py:377-383`, `yuandai/documents.py:402-403`）。

## 1. 生成什么（`yuandai/doc_writer.py`）

- 入口 `make(path, content)`（`doc_writer.py:481-494`）按后缀分派：`write_docx(path, markdown)`（`doc_writer.py:277-300`）/ `write_xlsx(path, content)`（`doc_writer.py:447-477`）；别的一律 `ValueError`；FORMATS 只有 `.docx`、`.xlsx`（`doc_writer.py:25`），MAX_CONTENT 200 万字符（`doc_writer.py:26`）。
- **Word**：`docx_body`（`doc_writer.py:158-212`）把 Markdown 转成段落 XML。认的是 `#`–`######` 标题（第一段 1 级当 Title，其余 Heading1–6，`doc_writer.py:183-188`）、`-/*/+` 圆点列表（`doc_writer.py:192-196`）、`1. /2) /3、` 编号列表（每个新列表一个 numId、从 1 编，`doc_writer.py:100`, `doc_writer.py:197-201`, `doc_writer.py:259-274`）、Markdown 表格（`doc_writer.py:53-91`, `doc_writer.py:139-155`）、`> 引用`（`doc_writer.py:202-204`）、``` 围栏代码块（`doc_writer.py:168-174`）、去掉空格后 `---`/`***`/`___` 分隔线（`doc_writer.py:189-191`）、行内 `**粗**`/`*斜*`/`` `代码` ``/`[文字](https://…)`（`doc_writer.py:101-127`）。链接落地为「文字（url）」纯文本，不是可点击超链接（`doc_writer.py:122`）。样式写在 `STYLES`（`doc_writer.py:229-256`）：A4、四边 1440 twips 页边距（`doc_writer.py:279-281`）；中文微软雅黑、等宽 Consolas（`doc_writer.py:97-98`）；表头底色 `F8E1EC`、加粗、`tblHeader` 跨页重复（`doc_writer.py:139-155`）。
- **Excel**：`xlsx_sheets`（`doc_writer.py:374-400`）先看 Markdown 表格，表格前一行标题（`#`–`######`）取作 sheet 名并从正文里删掉；没有表格就按 CSV 读，首行含 Tab 时用 `excel-tab` dialect（`doc_writer.py:380-396`）。`cell_value`（`doc_writer.py:334-358`）做类型推断：数字（千分位/小数按样式 5/6/7）、`12%` 百分比、`2026-11-28` / `2026年1月5日` 日期（1899-12-30 序列号）、`=SUM(...)` 公式；0 开头编号和 >15 位长数字当文字，防 Excel 改形（`doc_writer.py:333-358`）。多行表格第一行强制表头样式（`doc_writer.py:416-427`）；按内容算列宽（东亚字符算两格，`doc_writer.py:49-50`, `doc_writer.py:419-424`），冻结首行（`doc_writer.py:440-444`）；`_sheet_names`（`doc_writer.py:403-413`）清洗非法字符、截 31 字符、重名加 ` (2)`。`write_xlsx` 生成多个工作表并设 `fullCalcOnLoad="1"`（`doc_writer.py:447-477`）。空内容直接 `ValueError` 让模型补表格（`doc_writer.py:452-454`）。
- 两个写入都用 `_pkg`（`doc_writer.py:38-46`）写同目录 `.tmp` 再 `replace` 原子替换，异常时清 `.tmp`，免得留下打不开的半成品。

## 2. 读什么（`yuandai/documents.py`）

- `extract(path)`（`documents.py:72-106`）按后缀分派：`_docx`（`documents.py:183-220`）/ `_xlsx`（`documents.py:256-333`）/ `_pptx`（`documents.py:346-365`）/ `_pdf`（`documents.py:369-404`）；`.docm/.xlsm/.pptm` 也读（`documents.py:22-23`）。返回 `Extracted(kind, text, units, unit, note)`，`summary()` 给「Word 文档，3 段，约 600 字」这类短串（`documents.py:43-56`）。
- Word：只遍历 body 顶层 `w:p`/`w:tbl`，标题还原为 `#`，编号列表按出现顺序重新从 1 编（不看 `w:start`/`startOverride` 的值），表格成 `| a | b |`，顺序保留（`documents.py:152-220`）。
- Excel：按 workbook 顺序逐 sheet 出 `## 工作表：名字（N 行有内容）`，每行带 Excel 行号、格子用 `|` 隔开；认 sharedStrings/inlineStr/布尔/公式（无缓存值读成 `=公式`）、日期数字格式、百分比格式（`documents.py:224-333`）。到 `MAX_CELLS` 截断并记 note（`documents.py:327-330`）。
- PPT：按 presentation 的 `sldIdLst` 放映顺序出 `--- 第 n 张幻灯片 ---`，附 `notesSlide` 备注并过滤纯数字页脚（`documents.py:346-365`）。
- PDF：`pypdf` 抽文字，加密空密码解不开就报「有密码」；每页坏了解读为「这页没有文字，可能是图片」；扫描版给截图建议（`documents.py:369-404`）。
- 结果按 `(resolve 路径, size, mtime_ns)` 缓存 24 份（`documents.py:68-69`, `documents.py:84-88`, `documents.py:102-105`），分段读、反复搜不重复转。

## 3. 公开入口与调用链

- 工具注册：`make_document`（`yuandai/tools.py:455-474`，`requires_root=True`）和 `read_file` / `write_file` / `search_files`。`_make_document`（`tools.py:1077-1094`）先 `_resolve(path, write=True)` 校验路径，再查后缀、空串、长度、同名（默认不覆盖，要先问过用户才给 `overwrite=true`），最后 `make()`；`ValueError` 转成错误文案，`PermissionError` 提示文件可能正被 Office 打开。`_read_file`（`tools.py:1039-1064`）调 `extract` 后按行分段（默认 400 行、上限 2000）；`_write_file`（`tools.py:1066-1075`）拒绝 `.docx/.pdf` 等，指路 `make_document`；`_search_files`（`tools.py:1193-1244`）搜文档文字，文档最多 60 个、结果最多 80 条。
- 路径与权限：`_resolve`（`tools.py:973-993`）处理 root 内外与程序自身文件保护（`PROGRAM_PARTS` 含 `yuandai/tests/.git/.github` 等，`tools.py:46-50`），`_received`（`tools.py:895-903`）允许读他发来的 `data/files`、`data/mcp-files`；`_own_part`（`tools.py:905-925`）拒绝写程序自身文件。
- 服务端：`/api/chat`（`yuandai/server.py:3873-3891`）用 `find_saved` 找回附件后交给 agent；`/api/files` 上传（`server.py:3905-3916`）按 `UPLOAD_MAX_BYTES` 限 50 MB 并 `save_file`；`/api/files/{rel:path}` 下载（`server.py:3917-3924`）同样 `find_saved` 校验。
- Agent：`chat`（`yuandai/agent.py:1185-1253`）开头 `read_files`（`agent.py:1443-1459`）把最多 `MAX_FILES=6` 个附件转成文字，`attach_block`（`documents.py:442-467`）把 ≤8000 字放全文、长的只给 3000 字开头并提示用 `read_file`/`search_files`（`documents.py:408-411`）；历史里带 `files`，但下一轮 `plain_context`（`agent.py:2775-2797`）只列元信息不塞全文；`attach_block` 兼容历史里存成路径字符串的旧数据（`documents.py:448-450`）。生成成功时 `MADE_FILE_TOOLS`（`agent.py:1714-1727`）把完整路径记进文件卡片。
- 评测与验收：`evals.run_task`（`yuandai/evals.py:390-399`）支持 `{"word": Markdown}` 题目文件，现场 `write_docx` 生成再用 `_read` 读回做比对基准；`verify.objective_checks` 1c（`yuandai/verify.py:133-149`）在最后一次 `make_document` 后若无后续写操作，就 `extract` 校验产物打得开、读得出文字。周边接线还有 `toolbox.py:31`（收进“做文档”组，按需展开）、`toolbox.py:82`（程序提及时自动打开）、`progress.py:20`（进度文案「生成文档 …」）、`honesty.py:153`（算写操作凭证）。

## 4. 依赖与降级

- 生成 Word/Excel、读 Word/Excel/PPT：纯标准库 `zipfile`、`xml.etree.ElementTree`、`csv`、`datetime`、`re`、`unicodedata`（`doc_writer.py:16-23`, `documents.py:13-20`）。
- 读 PDF：`pypdf` 是唯一运行期可选依赖，`requirements.txt:14-15` 有 `pypdf>=5` 并注明 Office 三件套不用另装；缺库时 `documents._pdf` 抛 `DocError("还没装读 PDF 的组件（pypdf）：重新双击“启动远黛”会自动装上")`（`documents.py:369-374`），不会整段对话崩掉。
- `python-docx` / `openpyxl` **不在** requirements，只在 `tests/test_doc_writer.py:145-154` 用 `pytest.importorskip` 做「真 Office 库能打开」的可选验证；本机没装，这次 skip。

## 5. 格式矩阵与边界（以代码为准）

| 场景 | 支持 / 行为 | 边界 |
| --- | --- | --- |
| 写 `.docx` / `.xlsx` | 见第 1 节；只认这两个后缀（`doc_writer.py:25`） | `.pptx` 等报「只做 .docx 和 .xlsx」（`tools.py:1080-1081`） |
| 读 `.pdf/.docx/.docm/.xlsx/.xlsm/.pptx/.pptm` | 转文字（第 2 节） | 老格式 `.doc/.xls/.ppt` 提示另存（`documents.py:24`, `documents.py:76-78`） |
| 大小 | 文档 >60 MB 不转（`documents.py:28`, `documents.py:81-83`）；zip 单 part 解压 >200 MB 不读（`documents.py:25`, `documents.py:109-113`） | 只校验 zip 声明的 `file_size`，未校验压缩比（`documents.py:109-113`） |
| 页数 / 格数 | PDF 前 300 页（`documents.py:26`, `documents.py:386`）；Excel 前 20 万格（`documents.py:27`, `documents.py:327-330`）；附件一次最多 6 个（`documents.py:408`） | 扫描版 PDF 读不出文字；Excel 到上限后当前 sheet break，后续 sheet 不再读（`documents.py:327-330`） |
| 内容长度 | `make_document` 正文 ≤2,000,000 字符（`doc_writer.py:26`, `tools.py:1084-1085`） | 附件 ≤8000 字全文、否则只给 3000 字开头（`documents.py:410-411`, `documents.py:459-464`）；上传 ≤50 MB（`documents.py:409`） |
| 编码 / 转义 | `_x` 去 XML 非法控制字符并转义（`doc_writer.py:32-35`）；普通文本 UTF-8→BOM→GB18030→替换降级（`tools.py:197-209`） | 链接是纯文本、非真超链接（`doc_writer.py:122`）；未闭合 ``` 代码块吃到文末（`doc_writer.py:168-174`） |
| Office 特性 | 基本段落/表格/样式 | 不支持图片、图表、宏、批注、复杂页眉页脚、单元格合并、真超链接、条件格式等（生成端压根没写这些 part，`doc_writer.py:282-300`, `doc_writer.py:447-477`；读端只遍历有限 OOXML 元素，`documents.py:183-365`） |

## 6. 健壮性与安全注意点

- 原子替换：`.tmp` + `replace` + finally 清理（`doc_writer.py:38-46`）；已有同名默认不覆盖（`tools.py:1086-1087`），`overwrite=true` 前应先问过用户（工具描述 `tools.py:462` 明确写了）。
- 写文件保护：`_resolve(write=True)` 拦程序自身文件（`tools.py:905-925`, `tools.py:973-993`），`write_file` 直接拒文档后缀（`tools.py:1068-1071`）。
- 附件保存：`safe_name` 去路径和 Windows 非法字符、stem 截 110/ext 截 10（`documents.py:471-482`）；`save_file` 放 `box/YYYY-MM-DD/`，重名 ` (2)`（`documents.py:485-500`）；`find_saved` 用严格正则 `\d{4}-\d{2}-\d{2}/[^/]+` 加 resolve 归属检查，`../` 逃逸返回 None（`documents.py:503-510`）。
- 异常收敛：`BadZipFile`/`KeyError`/`ET.ParseError` 转中文 `DocError`（`documents.py:96-101`），PDF 单页异常跳过（`documents.py:387-394`），agent 附件读取异常兜底成 error 仍未读（`agent.py:1443-1459`）。
- 缓存键包含 size + mtime_ns（`documents.py:84`），改动后不会读旧内容；但 `MAX_PART` 只看解压声明大小，压缩炸弹告警仍要看 `MAX_DOC_BYTES` 兜底（`documents.py:25-28`）。

## 7. 测试现状（2026-12 实测）

命令（工作区根目录）：

```
python -B -m pytest -q -p no:cacheprovider tests/test_doc_writer.py tests/test_documents.py tests/test_chat_files.py
```

（用工作区自己的 Python / 虚拟环境运行即可。）

实测 `13 passed, 1 skipped in 3.44s`（附 `-rs` 复跑确认 skip 原因：`tests/test_doc_writer.py:147: could not import 'docx': No module named 'docx'`）。另有 pytest-asyncio 的 `asyncio_default_fixture_loop_scope` 配置告警，与本板块无关。

- `tests/test_doc_writer.py`：Word Markdown→docx 再读回核对标题/内联/列表/表格/引用/代码/编号重启（`test_word_from_markdown_reads_back`）；Excel 类型推断、多工作表、冻结、公式、CSV/TSV、空内容（`test_excel_values_and_sheets`）；`make_document` 工具全流程与 `objective_checks`（`test_make_document_tool`）；真 Office 库验证 `test_real_office_libraries_can_open_them` 因缺 `docx` skip，openpyxl 也没装。
- `tests/test_documents.py`：自建最小 OOXML/PDF 样本，验四类转文字、老格式/坏文件/扫描版提示、工具读写搜、`data/files` 路径安全、附件全文/预览与网页上传→聊天→下载闭环。
- `tests/test_chat_files.py`：附件块兼容历史里存成路径字符串的旧数据、`plain_context` 与失败上报；不直接测文档，但在本次测试集内。

## 8. 未验项与已知限制

- **没验证真 Office 兼容性**：本机无 python-docx/openpyxl，也没开真的 Word/Excel；只验了 zip/XML 合法、自产自读、`extract` 读回。Office 对样式和 OOXML 细节的宽容度尚未实证。
- **UI 无独立入口**：`yuandai/webui/app.js:1725` 只有工具中文标签 `make_document: "生成文档"`，`webui/style.css:1509` 只有注释；网页侧只走对话里发文件/文件卡片，没有单独的文档创作页或按钮。
- 几个代码实际行为（未改代码，供后续判断）：`documents._pdf` 扫描版 note 会覆盖「只读前 300 页」note（`documents.py:400-403`）；`write_xlsx` 多行表格第一行强制文字表头，单行表格仍参与类型推断（`doc_writer.py:426-427`）；`_part` 未校验 zip 压缩比（`documents.py:109-113`）；未闭合 ``` 代码块吞到文末（`doc_writer.py:168-174`）；链接非真超链接（`doc_writer.py:122`）。
- 可选后续（不在本次范围）：补真 Office 库验证环境；把宏格式只读行为与老格式提示收进用户文档；网页若要独立文档入口需另立节点；如需防 zip 炸弹再校验压缩比/条目数。
