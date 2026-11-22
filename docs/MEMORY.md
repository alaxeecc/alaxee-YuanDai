# 远黛的长期记忆（当前实现）与 PI 的对应关系

> 2026-11-22。说明远黛**现在**怎样记住用户的事，以及它和 ALAXEE Personal Intelligence（`memory/`）的规则如何对应、以后如何交给 PI。

## 1. 用户能感受到的

- **说过的事记得住**：换了新对话、关掉远黛再打开，她都还记得。
- **在聊天里就能记、能改**：说“记住……”，远黛调用 `remember` 工具，聊天里能看到“记住”这一步和工具返回的“已记住”，没有调用工具就不说“记住了”。说“那条不对 / 我搬家了 / 忘掉它”，远黛调用 `correct_memory`。
- **没明说也会记**：对话停下 20 秒后，远黛把还没整理过的几轮聊天交给模型看一遍，记下以后用得上的关于用户的事、处理纠正（“记忆”页可以关掉，也可以点“现在整理”）。
- **能看到依据**：“记忆”页每条都写着类别（喜好习惯 / 关于你 / 经历 / 计划）、是“你说的”还是“远黛猜的”、怎么来的（聊天时记下 / 自动整理 / 手动添加），以及用户的原话。

## 2. 实现

| 部分 | 文件 | 说明 |
|---|---|---|
| 存储 | `yuandai/memory.py` | `data/memory/facts.jsonl`，原子替换写入，进程内加锁（网页、语音、自动整理可能同时写）。新增字段 `kind`、`evidence`、`via`、`replaces`，旧文件照常读取 |
| 放进对话 | `memory.select_for_prompt` / `format_memory_prompt` | 放在**系统提示**里（不再拼在用户的话后面）。总字数在 3000 以内时全部放进去，不会因为关键词没对上就“想不起来”；超过时按“和这句话的相关程度 → 喜好习惯/关于你 → 越新越优先”挑。另列最近 8 条“用户否定过的”，提醒别再这样认为、别换个说法再猜 |
| 对话里记 / 改 | `yuandai/memory_tools.py` | `remember(content, kind, said_by_user, evidence)`、`correct_memory(memory_id, reason, new_content?)`。标为“记账类工具”：只用了它们的回答不触发检查员，不多花模型调用 |
| 自动整理 | `yuandai/memory_keeper.py` | 来源是对话日志 `chat_history.jsonl`，整理到哪儿记在 `keeper.json`。一次最多 12 轮合成一次模型调用；远黛忙时等；失败（限流、断网、回复看不懂）不前进，至少隔 2 分钟再试。第一次启用从当时开始，以前的聊天要点“整理以前的聊天”；关闭期间的聊天打开后不补整理 |
| 接口 | `yuandai/server.py` | `GET /api/memories`（多了 `keeper` 状态）、`POST /api/memory/auto`、`POST /api/memories/organize`（`include_old`） |
| 设置 | `data/settings.local.yaml` 的 `memory.auto` | 默认开 |

## 3. 与 PI 规则的对应

| PI 的规则（memory/PROJECT_STATE.md、契约） | 远黛现在的做法 |
|---|---|
| 什么都不删（keep-local.0） | 没有删除操作；否定只改状态，原文和每次否定/撤回的经过都保留 |
| 纠正：被否定的不再作为依据，但照样列出（correction-local.0） | `status=negated`，记忆页可查看、可撤回；系统提示里列在“用户否定过”下面 |
| 猜的事情用得小心点：`source` 区分用户说的和推测的（guess） | `source=user_stated / agent_inferred`；系统提示和记忆页都标明“远黛猜的”，提示模型只当参考。自动整理时，模型说“用户说的”但给出的原话在对话里找不到，就按“远黛猜的”记 |
| 说过“不是”的猜测，别换个说法再来（correction-local.3） | 一字不差（忽略标点空白）的重提由程序拒绝；换了说法的靠模型：否定过的列表同时给对话模型和整理模型，要求不要再提。用户自己说出来则可以记 |
| 来源可追溯、摘要不能替代来源（契约 §2） | `evidence` 存用户原话；原始对话日志保留在 `chat_history.jsonl`；纠正产生新记录（`replaces` 指向旧的），不改写旧记录 |
| 不保存凭据（契约 §2.1） | `remember` 拒绝像密码、各种 Key/Token、私钥的内容 |
| Outbox：没确认就不算送达（契约 §3.2） | 自动整理失败不前进，下次从同一处接着整理 |

## 4. 还没有的（如实说明）

- **没有连接 PI 服务**：PI 目前没有在运行的记忆服务（没有真实登录、云端 Memory API、跨设备访问），它的规则以 PostgreSQL 测试夹具的形式存在。远黛的记忆仍是本机 JSONL 文件，只在这台电脑上。
- **找记忆还是关键词**：记忆不多时全部放进系统提示，不受影响；多到放不下时才靠关键词挑，会漏掉意思相近但用词不同的。可以接 PI 的本机“意思”模型（bge-small-zh，`memory/services/meaning-embedder/`）或模型服务的向量接口。
- **自动整理的质量取决于所用模型**：只用假模型测过流程，没有用真实模型评估过记得准不准、会不会乱记（评估集 v3 新增的 `memory-save` 只测“说记住就真的记”）。
- **没有区分记忆的用途和权限**（PI 的 grant / scope）：所有有效记忆都会给当前所用的模型看。

## 5. 以后交给 PI

`MemoryService` 接口（`search / add / add_checked / get / negate / restore / list_all`）是交接点：PI 有了可用的记忆服务后，写一个实现这套接口的客户端替换 `FileMemoryService`，Agent 代码不用改。`facts.jsonl` 每条都有来源、时间、状态和经过，可以按 PI 的格式一次导入（导入方案需要 PI 那边先定 Schema）。
