# PI-0.2 更新、历史与写入完整性

> 检查日期：2026-11-17（UTC）。结果：本文限定范围的 Arena Linux 验证通过，待复审；不是整个 PI-0、Windows 或云端产品验收。
> 当前 Git 交付状态见 [PROJECT_STATE](../../PROJECT_STATE.md)；现有 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) 不转 Ready、不合并。
> 本轮独立证据：[完整回归报告](pi02-validation.json)、[浏览器流程报告](pi02-browser-validation.json)。[PI-0.1 报告](PI_0_1_STABILIZATION.md) 保持历史快照，不拿旧指纹证明新代码。

## 1. 目标、依赖和边界

用户已批准继续修稳记忆基础，并授权发布审查后的代码、合成测试与文档。本单元基于同一 Arena 分支中已发布的 PI-0.1 提交 `35a4a7a74b9c28571dc8513d63173b12e265fd33` 顺序实施；PI-0.1 已交付草稿供审查，**不等于已合并或整体验收**。

- 当前分支：`arena/ea1d33df-alaxee-personal-intelligence`，原始 main 基线 `1ca9286275e1cb671a9501f305a8f87608c5fad9`。Arena 分支固定，顺序工作单元用独立提交区分，不另建/切换分支。
- 只改现有本地文件存储的版本选择、累计历史、重复更新和写入保护；保留九个工具名与可信初始化边界，不引入数据库或新持久化 schema。
- 新增的网页只是**固定假数据的可操作验证入口**，不是正式记忆管理界面或可接入真实用户数据的 Memory API。
- 未读取/复制真实记忆来构造测试，未迁移、覆盖、删除或同步真实运行时数据。未运行历史同步/源码重写脚本，未创建云端资源、调用模型、部署、触发 Actions 或变更 main / PR #4 / PR #5。
- 源码在 Arena 工作区，不会自动同步到用户电脑。推送 Git 分支只发布代码；不代表个人记忆已上传云端。

## 2. 当前版本与历史契约

### 版本选择

1. 对同一 `fact_id`，**同一文件中的最后一条可读取记录**是当前版本。依据物理记录顺序，不按 `last_verified` 等墙上时钟或文件名猜新旧。
2. `memory_get` 返回当前内容；`memory_search` 对去重后的当前内容搜索，不用 `history` 中的旧值命中；返回记录仍携带可用累计历史。`memory_status.facts_count` 是递归扫描后具有非空字符串 ID 的唯一事实数，而非物理版本数。
3. 同一 ID 出现在多个文件：各文件最后记录规范化后完全一致时允许读取；不一致时返回 `MEMORY_CONFLICT`。**多文件情况下更新一律拒绝**，即使当前副本一致或请求看似 no-op，也不选择某个路径覆盖。
4. get/history 也完成全库扫描，不用较早的命中隐藏后续 UTF-8、数值或读取错误。schema 校验按目标 ID 进行；search/status 检查所有具有有效 ID 的记录历史。完整扫描不是跨文件一致性快照事务。

### 历史与相同内容更新

- `memory_history` 汇总该 ID 各版本已有的 `history`。采用按首次遇见顺序的**有序多重集合并集**：累计前缀不重复膨胀；单个历史数组内已有两条完全相同事件，仍保留两条。
- JSON 对象键顺序不构成差异，布尔值与数字不同，`null` 与缺失 `value` 不同；数值继续遵守 PI-0.1 的有限 binary64/安全整数契约。
- 缺失 `history` 视为空数组；目标版本中的 `history:null` 或非数组是 `RECORD_SCHEMA`。保留 legacy 数组条目原内容，包括非对象条目；不虚构缺失事件、修复不准确的旧 `old_value` 或按时间重新排序。
- 一次实际更新只追加一个完整版本和一个事件：`old_value` / `new_value` / UTC `timestamp` / `source:"memory_update"`。旧记录缺少值时，新增事件以 `null` 表示旧值未知，不改写原记录。
- JSON 内容相同且未要求状态变化时返回 `{status:"unchanged", fact_id}`。数据文件字节和 inode 不变，不增加版本/历史；仍会扫描并短暂获取写锁，**不是零 IO**。
- 非空 `new_status` 的变化属于实际更新，沿用 legacy 的状态和 `last_verified` 字段；本单元不把这些字段重新解释成有证据的事实验证。

此处的“去重”是读视图和重复更新控制，**没有删除任何已有物理版本**。每次真实更新保留旧文件字节并追加一个新完整版本，历史规模仍会增长；不是历史压缩或常量空间存储。

## 3. 写入保护及其限制

两个运行时采用相同的独占目录锁 `memory/.pi-write.lock`。普通 record/update 在锁内完成扫描和写入；锁已存在就返回 `WRITE_BUSY`，不等待、不抢占、不凭时间猜测死锁。读取不要求锁。

记忆扫描将根目录 `.pi-write.lock` 和各层 `.pi-write-*.tmp` 作为内部保留路径，枚举后不再遍历/检查它们；避免写入者正常清理时让读操作误报文件消失。其他隐藏子目录仍扫描，普通持久化输入错误仍为致命错误；没有泛化成“遇到 ENOENT 就忽略”。通用 scanner 在未传入可信 writer root 时保留原行为。

一次实际写入：

1. 参数/JSON 值检查、完整扫描、目标选择与序列化预检。
2. 保留原文件全部字节，仅在必要时补换行，再加一条紧凑的单行 JSON 版本。
3. 验证拼接后的生产 reader 结果恰好等于“原可读记录 + 新记录”。顶层数组、未闭合外层对象等无法安全扩展的 legacy 格式返回 `RECORD_SCHEMA`，**不自动格式转换**。
4. 在同目录排他创建 `.pi-write-*.tmp`，循环完成短写，`fsync` 临时文件并关闭；替换前再次检查目标存在性、普通文件/单硬链接条件及原字节。
5. 检测到目标变化返回 `MEMORY_CONFLICT`；正常路径以 rename / `os.replace` 替换。可捕获的替换前失败会清理临时文件并释放锁，原文件保持不变。
6. 写入已提交但锁清理失败时，返回成功及 `warning:"WRITE_LOCK_CLEANUP_REQUIRED"`，不伪报“写入失败”引导调用者重复提交；剩余锁仍需检查。

针对性测试覆盖：短写后继续完成、部分写入后失败、零长度写入、fsync/replace 失败、首次创建失败、检测到的外部修改、锁冲突、Python 可捕获中断和提交后清理警告。

**不能外推的保证：**

- 真正进程退出的试验只覆盖“临时文件 fsync 后、替换前退出”：旧文件未变，锁/临时文件可能遗留；后续写入安全拒绝。**没有自动崩溃恢复**，不提供可直接用于真实记忆的自动删锁/删临时文件命令。
- 没有目录 fsync 或掉电/内核崩溃演练，不声称断电后持久化。替换提交点之后的读取/进程错误也不是旧文件回滚承诺。
- 只协调遵守该锁协议的 Node/Python 写入者；外部写入检查不是对任意恶意进程的原子 compare-and-swap，路径检查不是完整文件系统沙箱。
- 读取无锁且没有跨文件事务；并发读可能看到一次写入前或后的完整版本，不承诺整个目录的同时刻快照。
- 原子替换会改变文件 inode；未承诺保留 owner、ACL、扩展属性或所有平台元数据。没有 Windows ACL/junction/文件占用行为验证，不得直接把 Arena Linux 结论套用到用户工作站。
- 全文件复制、全库扫描和累计历史仅适合当前小型文件基础；未做大数据/长期性能验收。

## 4. 能亲手操作的假数据演示

```sh
# 先确认 Node 可执行文件存在；生产工具与演示均不需要 npm install
node demo/server.mjs
```

默认 `0.0.0.0:3000`，可由 `PORT` 选端口。Arena 内作为临时 LIVE PREVIEW 启动，**不是部署到用户电脑或正式云端服务**。浏览器只调用相对 `/api/...` URL，不依赖浏览器的 localhost。

体验顺序：

1. 页面建立独立临时存储，使用生产 `memory_record` 记录“请优先用中文回答。”。
2. 选择“中文，回答简洁一些”，保存后通过生产 `memory_update` / `memory_get` 立即读回。
3. 点“重新读取”，仍得到新值；历史展示修改前后内容。
4. 再保存相同选项：内容未变化，版本数/历史数不增加，当前事实数始终为 1。
5. 切换另一个内置选项，历史累计；“重新开始示例”只重置该示例会话。

隔离和边界：

- 只接受三个预置选项 ID，无自由文本输入；拒绝任意文本、工具名、请求路径覆盖和未知字段。无真实存储根目录配置/API，无模型或同步调用。
- 临时目录由演示服务自行创建；默认最多 32 个会话，每会话最多 40 次实际更新，约 30 分钟不活跃后清理；容量满时淘汰最早建立的会话。页面刷新可恢复本页会话，服务重启不恢复它们。
- 随机会话标识留在当前页的 sessionStorage；无账户、真实数据权限、生产身份认证或跨设备持续记忆承诺。配额/失效后可以重新开始。
- HTTP 只返回裁剪的示例状态，不返回真实路径/堆栈。限制 JSON 请求体为 2 KiB，检查准确的 Host/转发 Host 对应 Origin；不放行任意其他 e2b.app 沙盒。不设置阻止 Arena iframe 的响应头。
- 这是有界的假数据验证服务，不是多租户生产安全方案；不要加入真实数据或扩展成任意远程工具执行器。

## 5. 支持的回归入口与实际结果

仅需 Node 的入口（不探测、不启动 Python）：

```sh
node scripts/verify_pi02.mjs
```

本轮在已确认可用的 Arena Linux 运行时执行：

```sh
node scripts/verify_pi02.mjs --python /usr/bin/python3 --report docs/verification/pi02-validation.json
```

环境：**Linux x64，Node v22.22.3，Python 3.11.2**。窗口：`2026-11-17T19:20:42.308Z` – `2026-11-17T19:20:49.245Z`，退出码 0。

| 验证组 | 实际结果及单位 | 失败 | 正式跳过 |
|---|---|---|---|
| Node reader | 86 / 86 共享 fixture 条目 | 0 | 0 |
| Node V2 | 97 / 97 断言 | 0 | 0 |
| Node 存储安全 | 29 / 29 `node:test` 测试 | 0 | 0 |
| Node 更新/写入 | 36 / 36 `node:test` 测试 | 0 | 0 |
| Node 演示 HTTP | 9 / 9 `node:test` 测试 | 0 | 0 |
| Python 自动发现 | 109 / 109 unittest 方法 | 0 | 0 |
| Python 模块明细 | reader 1 + V2 57 + 安全 30 + 更新 17 + 跨进程 4 | 0 | 0 |

- reader 的 Python 1 个方法内执行同一份 86 个 subTest；18 个共享更新 fixture 在 Python 的 1 个更新方法内作为 subTest，在 Node 作为单独测试。16 个共享请求用例包含在安全回归内。**不同单位不合并成一个夸大的“测试总数”。**
- 入口先把明确列出的 17 个源码/测试/fixture 复制到临时副本，再构造空的合成存储；不读取/复制仓库 `data/`。报告记录这 17 项和 runner 自身共 18 个 SHA-256，运行前后核对。
- Python 用 AST 检查类/方法遮蔽，逐模块比对实际发现数；所有报告组非空、通过与 skip 分开。
- 10 类故意错误对照均被检测并退出 1；Node/Python 两项模拟符号链接权限不足均只计 skip，不计通过。这 12 项 runner 对照不属于正式产品测试得分。
- Node-only 分支也实际执行成功：相同五个 Node 组、6 项 runner 对照，明确输出 Python 未运行。未给工作站安装或试探 Python。
- 4 个跨运行时方法实际启动独立 Node/Python 进程，验证交替写读、共同锁、12 个写入进程的所有成功更新均保留（竞争者可返回 `WRITE_BUSY`），以及替换前进程退出后的保守拒写。不是 `Promise.all` 的伪并发，也不是崩溃恢复完成。
- 初次 PI-0.2 安全回归有两项旧断言失败：期待最早值/任意跨文件追加。已改为验证**新值 + 累计历史 + 唯一计数**及**冲突报错 + 全目录字节不变**，没有删测试或把失败改成 skip；最终完整结果如上。
- 归档前新增的确定性竞态回归先在两语言实际失败：目录列举后，写入者清理内部锁/临时文件，reader 误报 `FILE_READ_ERROR`。仅对保留的内部路径修复扫描，保留其他隐藏目录与持久化错误检查；上述最终完整回归和浏览器报告均在修复后重新运行。

## 6. 可选的真实浏览器检查

浏览器工具只是本轮临时验证依赖，未加入项目依赖或 Git。主回归与运行演示均不需要它们。已执行的过程：

```sh
npm install --prefix .cache/pi02-browser --no-save --package-lock=false --ignore-scripts --no-audit --no-fund @sparticuz/chromium@153.0.0 puppeteer-core@25.18.1 @fontsource-variable/noto-sans-sc@5.3.1

# 仅解压 npm 包自带浏览器及库，不下载其他主机，也不运行安装生命周期脚本
node --input-type=module - <<'JS'
import chromium, { inflate } from './.cache/pi02-browser/node_modules/@sparticuz/chromium/build/index.js';
console.log(await chromium.executablePath());
console.log(await inflate('.cache/pi02-browser/node_modules/@sparticuz/chromium/bin/al2023.tar.br'));
JS

# 执行前已确认 /tmp/chromium 存在且可执行。以下绝对路径属于 Arena Linux，不是 Windows 命令。
LD_LIBRARY_PATH=/tmp/al2023/lib node scripts/verify_demo_browser.mjs \
  --chromium /tmp/chromium \
  --puppeteer /home/user/Alaxee-Personal-Intelligence/.cache/pi02-browser/node_modules/puppeteer-core/lib/puppeteer/puppeteer-core.js \
  --font-dir /home/user/Alaxee-Personal-Intelligence/.cache/pi02-browser/node_modules/@fontsource-variable/noto-sans-sc \
  --report docs/verification/pi02-browser-validation.json
```

实际成功窗口：`2026-11-17T19:20:42.402Z` – `2026-11-17T19:20:46.810Z`，`HeadlessChrome/153.0.8010.0`，**8 个流程检查通过**：初始读回、实际点击更新/旧值展示、重新读取与 no-op、第二次累计历史、390px 宽度无横向溢出且可点击、刷新保留本页会话、重置、无观察到的未捕获页面错误或外部页面请求。

第一次浏览器启动曾因缺少 `libnspr4.so` 退出 127；解压同一浏览器包自带的 Linux 库并设置仅该测试使用的 `LD_LIBRARY_PATH` 后成功。没有改动应用来绕过失败；浏览器未关闭 Web Security。无系统中文字体，故仅在测试页面内加载本地临时字体用于检查截图；正式页面无字体包/外链依赖。

浏览器检查访问的是**独立临时端口**，不干扰用户已打开的演示。它不证明外部 Arena 代理链、用户浏览器或 Windows 已验收；当前 LIVE PREVIEW 另通过 `0.0.0.0:3000` 启动，启动工具未报告预览阻断警告。

## 7. 交付判断与下一步

可供复审：更新后立即读到新值、可用历史累计、重复保存不增版本、有界跨进程协作写入和已测试的替换前失败保护；同时有用户可点击的假数据入口。

仍未完成：Windows/真实 Agent 集成、完整 MCP 传输、自动崩溃恢复、掉电持久化、全量真实数据基线验收、云端/跨设备记忆。保持 **PI-0.1/PI-0.2 草稿复审 → PI-0 收尾 → PI-1** 顺序，不自行迁移真实数据或启动下一阶段资源。任何真实数据上传/迁移/删除、合并或部署仍需另外授权。
