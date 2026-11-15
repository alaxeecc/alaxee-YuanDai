## PI-0.1: 统一 JSONL 读取逻辑，修复 Python/Node.js 行为差异

### 目标

统一 `mcp/server.py`（仓库本地）`_read_jsonl` 与 Node.js `readJsonl` 的行为，建立跨语言数据驱动测试框架，确保两种语言对约定格式的处理一致。

### 主要改动

1. **严格 JSON 解析（拒绝 NaN/Infinity）**
   - `_strict_decode` 使用自定义 `json.JSONDecoder(parse_constant=...)` 在遇到 `NaN`、`Infinity`、`-Infinity` 时抛出 `JSONDecodeError`，与 Node.js `JSON.parse` 一致。
   - `_read_jsonl` 三个解析策略全部使用 `_strict_decode`。

2. **类型标注修正**
   - `_read_jsonl` 返回类型从 `list[dict]` 修正为 `list[Any]`。

3. **测试加载方式重构（importlib）**
   - `test_python_read.py` 改用 `importlib.util.spec_from_file_location` 显式加载仓库本地 `mcp/server.py`，通过 `module.__file__` 校验指向正确文件，不依赖/污染外部 `mcp` 包。
   - 移除 `sys.path.insert` 注入方式。

4. **Node.js 测试异常保护**
   - `test_nodejs_read.mjs` 将 `readJsonl` 调用包裹在 `try/catch` 中。

5. **测试数据扩展**
   - 新增 5 个 NaN/Infinity 回归测试用例，总计 **38 个测试用例**（33 原始 + 5 新增）。

6. **文档修正**
   - `AGENTS.md` 第 77 行修正多余双引号。
   - `PROJECT_STATE.md` 更新 SHA、本单元范围和验证记录。

### 测试统计

- **Python**：1 个 `unittest.TestCase` 方法，内部 `subTest` 执行 38 个子测试，`self.assertEqual` 逐项断言。测试失败返回非零状态。
  - 模块加载：`importlib.util.spec_from_file_location` 显式加载仓库本地 `mcp/server.py`，并校验 `module.__file__`
  - 命令：`& 'C:\Users\Alaxee\AppData\Local\Programs\Python\Python314\python.exe' -m unittest -v test_python_read`
  - 结果：38/38 通过（**本机测试结果，非 CI 通过；本分支未配置 GitHub Actions 工作流，无 CI 运行记录；本次静态审查未在用户电脑独立重跑验证**）
- **Node.js**：数据驱动测试，读取同一份 `test_data.jsonl`，`node:assert` 逐项断言。测试失败返回非零状态。
  - 命令：`node test_nodejs_read.mjs`
  - 结果：38/38 通过（**本机测试结果，非 CI 通过；本分支未配置 GitHub Actions 工作流，无 CI 运行记录；本次静态审查未在用户电脑独立重跑验证**）

### 测试覆盖

- **标准格式**（11）：单对象、JSON 数组、标准 JSONL、array_single_element、空文件、空行、prettified JSON 等
- **内容类型**（8）：Unicode、转义字符、嵌套对象、混合类型数组、深层嵌套等
- **异常处理**（7）：损坏外层对象、非 JSON 文本、非 JSON 尾部、追加模式等
- **顶层标量**（4）：数字、字符串、布尔、null
- **NaN/Infinity**（5）：顶层 NaN、Infinity、-Infinity，对象内 NaN/Infinity 值
- **边界**（3）：空对象 `{}`、malformed JSONL、whitespace only

### 提交记录

| SHA | 说明 |
|---|---|
| `5f99161` | 功能提交：严格 JSON 解析（拒绝 NaN/Infinity），新增 5 个回归测试，修正类型标注和测试异常处理 |
| `b7ddcbe` | 文档修正：PROJECT_STATE SHA/范围修正，test_python_read 添加 repo-local 加载注释 |
| `98e8bd3` | 重构：test_python_read 改用 `importlib.util.spec_from_file_location` 显式加载 + `__file__` 校验 |
| `c3f63b3` | 清理：移除临时文件 pr4_body.md |
| `8098554` | 文档收尾：修正 HEAD SHA，移除空数组 [] 错误声称，添加 CI 免责声明 |
| `e706d72` | 清理：移除临时文件 pr4_body.md |
| `73dde8f` | 文档收尾：重建 PR body 修正 HEAD SHA |
| `9c7fd59` | 文档收尾：更新 PR 描述和 HEAD 为完整 SHA，测试分类标准格式 11（纳入 array_single_element） |

- 分支：`pi-0.1-jsonl-read-compat`
- 当前 HEAD：`9c7fd593c86af7f447695a0da265d1dbb774a10c`（包含全部文档收尾修正）
- 目标：`main`

---

**当前状态：** 等待复审。复审通过后启动 PI-0.2。