# 本机“意思”模型（meaning-embedder）

把一段文字变成 512 个数字（向量），意思相近的文字数字也相近。供 [“按意思找经历”](../memory-api/RPC_LOCAL_MEANING.md) 使用。
**在你自己的设备上运行**：CPU、离线、不调用任何接口、不花钱；文字不离开这台机器。

## 用法

```sh
cd services/meaning-embedder
npm ci --ignore-scripts          # 运行库 onnxruntime-node 1.31.1（锁定 17 个包，不运行安装脚本）
node get-model.mjs               # 下载并校验模型（约 24 MB，放到 model/，不进 git）
node --test --test-reporter=tap --test-timeout=60000 embedder.test.mjs
```

```js
import { createEmbedder, textOfMemory, similarity } from './embedder.mjs';
const e = await createEmbedder();          // 加载前逐字节校验模型与词表
const v = await e.embed('点的那家饭');       // 冻结的 512 个数字，单位长度，6 位小数
await e.close();
```

- `get-model.mjs`：只从 npm 官方仓库取固定版本的包，核对 sha512，再从中只取两个数据文件并核对 sha256；先放在临时目录，全部通过才改名为 `model/`。也可以 `node get-model.mjs --from <目录>` 使用你自己下载的同一份文件（哈希必须完全一致）。
- 错误码：`MODEL_MISSING`、`MODEL_INTEGRITY`、`TEXT_INVALID`、`EMBEDDER_CLOSED`、`EMBEDDING_FAILED`。

## 模型

| 项 | 值 |
|---|---|
| 模型 | `BAAI/bge-small-zh-v1.5`（MIT）的 int8 ONNX 导出；4 层，512 维，词表 21128 |
| 模型 id | `bge-small-zh-v1.5-int8@15b717c3` |
| 文件 | `model_quantized.onnx` 24,010,842 字节，sha256 `15b717c3…cd19bcc`；`vocab.txt` 109,540 字节，sha256 `45bbac6b…27b291c`（全文见 [model-manifest.json](model-manifest.json)）|
| 来源 | npm 第三方 MIT 包 `dsh-code-search@0.1.0`（唯一版本，维护者 zhujunjie12，2026-08-14 创建）里打包的文件。只当数据取出，**从不安装或运行它的代码**。**未与 Hugging Face 官方文件逐字节比对**（构建环境无法访问）|
| 计算 | BERT 分词（中文按字切分、标点切开、**不转小写**，与官方配置一致）→ 取 [CLS] 输出 → L2 归一化 |

**效果（余弦相似度，供参考）：** “外卖”→ 这家外卖 .639、那家饭 .415；“点的那家饭”→ 那家饭 .717、外卖 .553；“电脑配件”→ 鼠标 .387；“旅行”→ 海边 .500。**会漏：**“身体”→ 海边 .382 排在医院复查 .366 前面。这是小模型的局限；判断“算不算相关”留给调用方。

## 遥测

`onnxruntime-node` 1.31.1 的 Linux 二进制里带有 Microsoft 的 1DS 遥测和自己的 HTTP 客户端（`telemetry_1ds.cc`，上报地址 `https://mobile.events.data.microsoft.com/OneCollector/1.0`）。我们在全新空主目录下、用一个记录并拦截原生网络调用的 `LD_PRELOAD` 小程序实测：

| 情况 | 写入主目录 | 网络 |
|---|---|---|
| 默认 | 第一次加载模型时写入 `~/.cache/Microsoft/DeveloperTools/.onnxruntime/deviceid`、`onnxruntime.db`（待上报队列）和 `~/.ses`；队列里是一条 “ProcessInfo”：设备 ID、系统、CPU 型号、程序路径、是否虚拟机。**不含任何记忆文字** | 约一分钟后尝试连接 `mobile.events.data.microsoft.com`（4 次，全部被拦截）|
| `ORT_DISABLE_TELEMETRY=1` | 什么都不写 | 70 秒内 0 次 |

因此 [no-telemetry.mjs](no-telemetry.mjs) 在加载运行库**之前**强制设置 `ORT_DISABLE_TELEMETRY=1`，不管调用方环境怎么设（`embedder.mjs` 第一个导入它）。E06 用全新空主目录、并故意设置 `ORT_DISABLE_TELEMETRY=0` 运行一次，要求主目录仍然为空；去掉这行导入后 E06 会失败（已验证）。
注意：如果同一进程里别的代码**先于** `embedder.mjs` 加载了 `onnxruntime-node`，这个开关可能来不及生效。

## 如实说明

- 新依赖 `onnxruntime-node@1.31.1`（MIT，Microsoft，安装约 307 MB，含 `onnxruntime-common`、`global-agent`、`adm-zip` 等 17 个锁定包），`--ignore-scripts` 安装，不运行其安装脚本。
- 模型（24 MB）和 `node_modules/` 都不进 git（见 [.gitignore](.gitignore)）。
- 测试只在 Linux x64、Node v22.22.3 上运行过。
