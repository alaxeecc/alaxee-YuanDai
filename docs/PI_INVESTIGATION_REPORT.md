# ALAXEE Personal Intelligence（PI）仓库调查报告

> **阅读前请注意（2026-11-22 迁移时补注，仅供参考）：** 本报告写于 PR #7 合并、两个仓库合并之前，原是用户本地远黛仓库中未提交的文件，正文按原样保留。以下内容已过时：
> - PR #7 已于 2026-11-22 合并进 main（合并提交 `64c861424f7a024fcfb7d6105cbb0fb0005617b8`），不再是 Draft。
> - PI 已并入本仓库的 [`memory/`](../memory/README.md) 目录；文中的 PI 路径（如 `docs/architecture/…`、`services/memory-api/…`）现在都在 `memory/` 之下。
> - 远黛 × PI 契约现在只有一份，位于 [`docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md`](architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md)。
> - PR 列表、分支和 SHA 是写作当时的快照，以 GitHub 和 `memory/PROJECT_STATE.md` 为准。
>
> 文中对 PI 实现状态的判断未经本次迁移重新核对；做架构决定时请以当前代码和测试为准。

> **日期：** 2026-11-22
> **调查方式：** 只读深查（clone @ `main` / `d9e8679`，另取 PR #7 分支 `arena/07d7ea5f` @ `5cc5367`、PR #4 元数据）
> **目的：** 为 YuanDai（远黛）与 PI 的双项目架构设计提供事实基线
> **配套文档：** PI 仓库 `docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md`（YD-PI-BOUNDARY v0.1-draft，2026-11-22 提交于 PR #7）

---

## 0. 执行摘要

1. **PI 是一个离线契约驱动、本地合成验证、面向 Supabase 托管的个人记忆系统。** 当前所有"实现"都是：可离线执行的契约代码（`.mjs` + SQL + 固定 fixtures + 合成测试），**尚未有已验收的真实托管服务**（`LOCAL_SYNTHETIC_ONLY / HOSTED_ADMISSION_NOT_ESTABLISHED`）。
2. **PR #6（`feat(memory): PI-0–PI-1.23 与壁纸式世界伙伴蓝图`）已合并进 main（`d9e8679`）**。此前基于 Draft 状态的判断应更新：PI-0 至 PI-1.23 的全部契约（八域模型、治理双子契约、credential-custody V01–V13、managed-gateway 候选研究、MCP A 系列基线）已成为已合并基线。
3. **当前开发前沿是 PR #7（Draft，+29762/−506）**：壁纸式世界伙伴"本地交互面"系列（banter/moment/tension/tone/keep/hush/prefer/timely/feedback/dislike/correction/guess/recall/review/write 等，全部 OUTSIDE Memory API 0.1、candidate 级 DB 契约）+ credential-custody V14/V15 基行后置条件修复 + **YuanDai-PI 跨项目集成契约（今日提交）**。
4. **PR #4（OPEN，+3122/−122）**：MCP A1–A44 完整实现（JSONL 读取兼容、递归查重、参数适配、binary64）。
5. **跨项目边界契约已落地**：YD-PI-BOUNDARY v0.1-draft 在 PI 仓库 `docs/architecture/` 下，定义职责所有权矩阵、Outbox + 幂等事件流、7 个待设计接口能力、10 个验收场景、A–E 五阶段落地路径与 6 项已知缺口。**两份副本须字节级一致（Git Blob SHA 对账）。**
6. **对 YuanDai 最关键的一句话：** 远黛产生任务事件并维护本地 Outbox；PI 是任务经历长期档案、治理、索引与检索的唯一权威；`knowledge.propose` 不能替代任务事件摄取，PI 的 `task_state` 不是远黛运行时权威状态。

---

## 1. 仓库拓扑与 PR 状态

仓库：`github.com/alaxeecc/Alaxee-Personal-Intelligence`，main HEAD = `d9e8679`（2026-11 前，314 文件）。

| PR | 标题 | 状态 | 规模 | 要点 |
|---|---|---|---|---|
| #1 | chore: harden local data and secret ignores | OPEN | 小 | `.gitignore` 加固 |
| #3 | docs: master plan and agent workflow | MERGED | 文档 | 总纲 |
| #4 | feat(mcp): A1–A44 完整实现 | OPEN | +3122/−122 | MCP 层完整化：JSONL 读取兼容、递归查重、参数适配、binary64 |
| #5 | docs: personal identity, portable memory card, ALAXEE Companion | OPEN | 文档 | 个人身份 / 便携记忆卡 / Companion 概念 |
| #6 | feat(memory): PI-0–PI-1.23 与壁纸式世界伙伴蓝图 | **MERGED** | 大 | 当前 main 基线：八域模型、治理、custody、gateway 研究、MCP 基线 |
| #7 | fix(memory): 核对凭据完成写入的实际整套密文 | OPEN (Draft) | +29762/−506 | 世界伙伴交互面系列 + custody V14/V15 + YuanDai-PI 契约 |

分支：`main`、`fix/memory-update-read-layer`（PR #7 早期头）、`arena/07d7ea5f-…`（PR #7 当前头 `5cc5367`）、`docs/*`、`chore/*`、`pi-0.1-jsonl-read-compat`（PR #4）。

PR #7 分支最近 10 个 commit（时间倒序，展示功能演进语义）：

```
5cc5367 Keep a denied guess denied when it comes back reworded (no_repeat_denied_guess)
8cc6027 docs: add Yuandai-PI integration contract
ae4808e Let "不是" said in chat negate a guess still waiting for review (guess_from_chat)
ba6cd99 Tell whose each memory is everywhere: a guess stays a guess (soft_use_of_guess)
b2668e6 Hold a preference while its change question waits; keep the answer with it
754efd1 Make "do not mention it again" hold everywhere after one telling
df77db6 Add local feedback-local.0: taking your joke
e6f046f Add local dislike-local.0: hearing a dislike in a complaint
3a148b6 Add local prefer-local.0: quietly kept stated preferences
6a69d42 Add local banter overlay: a small joke from what we went through (banter-local.0)
```

---

## 2. 记忆模型（八域 / 11 表 / 8 种）

### 2.1 八域结构

PI 的持久化模型按"域"组织（SQL 契约在 `contracts/postgres/` 与 `services/memory-api/` 的 `*-sql*.mjs` 中）：

| 域 | 内容 | 权威语义 |
|---|---|---|
| **source** | 来源注册、授权（consent）、暂停/撤销、范围 | 一切记忆必须绑定来源 |
| **record（knowledge）** | 知识/记忆记录，含 8 个 kind | 版本化生命周期 |
| **consent / grant** | 来源级 + 操作级授权 | 双子契约（两个独立子契约） |
| **event** | 事件记录（含任务事件概念的雏形） | 有序、可溯源 |
| **artifact** | 大型输出/文件的引用、版本、完整性摘要 | 受控引用，非内联 |
| **task / task_state** | 任务历史快照（**不是**远黛运行时状态） | 长期记忆快照 |
| **provenance** | 来源可信度、证据评估 | 模型推测 ≠ 事实 |
| **interaction profile** | 用户偏好、交互适应信息（世界伙伴系列落点） | 偏好 ≠ Agent 身份 |

### 2.2 记录的 8 种 kind

memory record / knowledge / preference / decision / experience / correction / feedback / interaction-moment（世界伙伴系列新增 interaction moment：伴侣做了什么 + 用户如何反应）。

### 2.3 知识生命周期

`candidate → proposed → confirmed → revised（版本追加）→ deprecated / deleted`
- 修订产生**带来源的新版本**，不静默改写已发生历史。
- `knowledge.history` 是知识记录的修订历史，**不是**某任务全部事件的时间线。
- 摘要/索引是派生物，必须引用来源事件或 Artifact，可重新生成。

### 2.4 来源与可信度

- 每条记录绑定 source + provenance；模型输出单独不能证明任务完成（与 YuanDai AGENTS.md 验证原则一致）。
- 未经确认的推测必须标记为推测，不得冒充事实。
- 敏感内容（密钥/token/cookie/私钥/认证头）在持久化前过滤或隔离。

---

## 3. 治理与授权

### 3.1 两个子契约（治理拆分）

1. **Consent/Grant 子契约**：来源级授权（哪些来源可进入、保留期、暂停、撤销）与操作级授权（哪些操作可用、scope、用途）。
2. **生命周期/治理子契约**：版本、审核、弃用、删除/撤回语义。

### 3.2 双路径授权

- **API 路径**：Supabase ES256 JWT（`contracts/identity/supabase-es256/verifier.mjs` + 网络守卫）→ PostgREST 角色（如 `pi1_memory_rpc_gateway_v1`）。
- **数据路径**：Postgres RLS（`contracts/postgres/governance/control.sql`、`acl_rls_probe.sql`）→ 行级隔离。
- **服务端重验证**：不信任客户端自报 Owner/Actor/可信状态/敏感等级。

### 3.3 knowledge-view vs raw-json 分裂

- **knowledge-view**（`contracts/memory-api/knowledge-view/`）：可读投影，schema.json + project.mjs，供人类/客户端消费。
- **raw-json**（`contracts/memory-api/raw-json/`）：完整原始 JSON 契约，**严格解码器 + 1 MiB 固定响应上限**，供服务间精确交换。
- PostgREST 读集成：RPC 函数（`*_dispatch`）+ gateway role，请求字节上限 = 应用上限 + 4096（RPC 封装余量），超时 10 s（max 60 s），max_in_flight 4。

### 3.4 幂等与一致性原语（contracts/postgres/）

| 模块 | 文件 | 作用 |
|---|---|---|
| governance | `governance/control.sql` | 授权/范围治理 |
| idempotency | `idempotency/ledger.sql` | 幂等账本（去重） |
| outcome-journal | `outcome-journal/journal.sql` | 结果日志（可恢复） |
| fencing | `fencing/fence.sql` | 围栏令牌（防脑裂写入） |
| coordination | `coordination/` | 协调器（coordinator.mjs） |
| reconciliation | `reconciliation/` | 对账器（reconciler.mjs） |
| settlement-observation | `settlement-observation/` | 结算观察 + 监督器 |
| terminal-confirmation | `terminal-confirmation/` | 终态确认 + 对账 |

应用侧幂等：`contracts/memory-api/idempotency/` 使用 **JCS（JSON Canonicalization Scheme）规范化 + 指纹**（含 JCS 测试向量），保证"同一事件重复提交不产生重复记录"。


---

## 4. 持久化与凭证托管

### 4.1 持久化原则

- **Postgres（Supabase 托管）是唯一权威持久层**；本地 SQLite 仅用于 credential-custody 的本地合成测试（`driver-fixture.mjs`、`registry-bootstrap-driver-fixture.mjs` 等）。
- 所有 SQL 以"契约"形式提供（`baseline.sql` + 各模块 `local.sql`/`control.sql`），配合 fixtures 与测试；**未执行过真实云部署**。
- 大输出不内联入库，走 Artifact 引用（稳定引用 + 版本 + 完整性摘要）。

### 4.2 credential-custody（凭据托管）

位置：`services/memory-api/credential-custody/`（`custody.mjs`、`policy.mjs`、`storage.mjs`、`worker-buffer.mjs` + 大量 fixture/test）。

- **机制**：凭据以 AEAD 密文 envelope + nonce 存储，绑定 slot / schema_version / state / version / binding / expires_at / op_id；JWT 刷新走 `pending → sync → 发布前检查` 状态机。
- **已合并基线（V01–V13）**：13 组本地合成验证，全部通过本地 SQLite 故障注入（AFTER UPDATE 触发器篡改等）验证。
- **PR #7 新增 V14/V15（基行后置条件）**：
  - **反例**：原完成路径的 `transactionSync` 只核对 UPDATE 的 `RETURNING version`，后续 match 只比状态等元数据，**未核实实际落库的 nonce/envelope**。合成故障让语句成功、元数据正常，但 nonce 或 envelope 被独立改写一个字符——旧实现实际发布了新 JWT，而已保存的新整套密文**无法解密**。
  - **修复**：在原同步完成事务内仅增 9 行——完整消费 RETURNING 后再 SELECT 实际基行，精确核对唯一行的 slot/schema_version/state/version/binding/expires_at/nonce/envelope/op_id/reason；不一致同步抛错，UPDATE 与触发器副作用一并回滚。
  - **纪律**：不清 pending、不发布新 JWT、不回退旧 Access、不重复 refresh；callback 内无新 await/Auth I/O；未改 Schema/AEAD/AAD、版本上限、300 秒 client_id、身份、注册 epoch 或 B 在途窗口。
- **registry 系列（PR #7 新增）**：`registry-bootstrap.mjs`、`registry-policy.mjs` + 各自 test/fixture/verify 脚本——注册引导与策略，均为本地合成验证。
- **状态**：`LOCAL_SYNTHETIC_ONLY / HOSTED_ADMISSION_NOT_ESTABLISHED`——本地通过不等于托管安全准入。

### 4.3 managed-gateway 候选（MANAGED_GATEWAY_CANDIDATE.md，≥470 行）

- 候选评估文档：托管网关的能力问题（CAPABILITY_QUESTION）、检查点研究（CHECKPOINT_STUDY + `managed-gateway-checkpoint-study.mjs`）、原生证据（NATIVE_EVIDENCE + `managed-native-evidence-study.mjs`）、commit-window 工具。
- 配套 `managed-gateway.test.mjs` 与 `managed-native-evidence-study.test.mjs`（本地合成）。
- **结论定位**：候选研究完成，**未成为已验收的生产托管方案**。


---

## 5. 检索

- **双路径**：
  - `knowledge.get`：按 ID 精确读取。
  - `knowledge.search`：关键词 + 结构化过滤检索。
- **无向量库**：当前基线不存储 embedding；`services/meaning-embedder/` 仅是候选（candidate），未进入 0.1 契约。语义重排/候选提取属于"PI 可调用模型完成记忆领域内处理"的规划，不构成第二个通用 Agent。
- **响应纪律**：101-token 预算（响应摘要）、严格 1 MiB raw-json 解码器、10 s 超时、max_in_flight 4——检索结果必须保留记录 ID、来源引用、事件时间、任务 ID、版本状态与必要的可信度信息，不得只返回脱离来源的纯摘要。
- **撤销即时生效**：授权撤销、来源暂停、删除屏障必须即时约束后续检索；历史任务 ID 不是永久访问凭证。

---

## 6. API 层（Memory API 0.1）与 MCP

### 6.1 Memory API 0.1（已合并基线）

- 形态：**严格的离线可执行契约** + 有限原型（`contracts/memory-api/`：`schema.json`、`operations.json`、`cases.jsonl`、`validate.mjs`、`test.mjs`）。
- 已定义操作：`knowledge.get / search / history / propose / revise / review / deprecate / delete`、`consent.revoke`、`source.pause`、`operation.get`。
- `knowledge.propose`：接收结构化 Record 草稿并创建 candidate——**不是**原始对话/执行轨迹的自动提取入口。
- **缺口（契约原文确认）**：Task Intake / Event Append / Task Timeline / Artifact Resolve **尚无明确契约与真实实现**，标记为"待实现"。

### 6.2 MCP 层（PR #4，OPEN，+3122/−122）

A1–A44 完整实现：
- **JSONL 读取兼容**（A 系列早期承诺）；
- **递归查重**（重复记忆/重复事件检测）；
- **参数适配**（请求参数规范化与容错）；
- **binary64**（二进制/64 位处理）。
- 带测试文件（如 `mcp-a23-a28*.test.mjs` 等）。**状态：OPEN，未合并。**

### 6.3 世界伙伴交互面（PR #7 前沿，全部 OUTSIDE Memory API 0.1）

统一实现模式（每个 surface 四件套）：

```
<name>-request.mjs        请求解码 + 交换校验（严格字节/结构上限）
<name>-rpc-backend.mjs    PostgREST RPC 客户端（candidate DB 契约）
<name>-rpc-sql.test.mjs   SQL 契约测试（离线合成）
<name>-sql-fixtures.mjs   固定 fixtures
```

- **candidate DB 契约**：schema `pi1_memory_rpc_v1` + 函数 `*_dispatch`（如 `banter_dispatch`、`moment_dispatch`）+ gateway role `pi1_memory_rpc_gateway_v1`——注释明确"NOT an assertion that these roles/functions exist or have been authorized"。
- **传输守卫**（继承自 tone backend）：单次发送、严格有界响应、未知结果 → UNAVAILABLE。
- **已见 surface（含语义）**：

| Surface | 语义 |
|---|---|
| banter-local | 从共同经历里开一个小小的玩笑 |
| moment-local | 伴侣做了什么 + 用户如何反应（反应的解释不在此处做） |
| tension / tone | 张力 / 语气 |
| keep | 悄悄记住已陈述的偏好 |
| hush | "不要再提了"——一次告知后全局生效 |
| prefer | 偏好持有；变更问题等待期间保持旧值，答案与之绑定 |
| timely | 时机敏感 |
| feedback-local | 接住你的玩笑（被开玩笑后的反馈） |
| dislike-local | 在抱怨中听到不喜欢 |
| correction | 纠正 |
| guess | 猜测 + 聊天中说"不是"可否定待审猜测 + 被否定的猜测换个说法回来仍保持否定 |
| recall / review / write | 回忆 / 复盘 / 书写 |
| meaning | 语义（含 meaning-embedder 候选联动） |

- `services/memory-api/` 下测试文件共 **37 个**（PR #7 分支）。
- **纪律**："何时、是否、如何开玩笑不在此处决定"——交互面只做传输与校验，人格决策归 Persona/行为契约（YuanDai 侧）。


---

## 7. 证据管道（PI_1_3 文档）

`docs/architecture/PI_1_3/` 定义证据与验证的方法论：
- 证据必须可回溯到来源/Artifact；
- 验证分本地合成（fixture + 故障注入）与真实托管两层，当前全部停留在第一层；
- 模型输出需外部证据验证（与 YuanDai 验证原则同源）。

---

## 8. 跨项目契约：YD-PI-BOUNDARY v0.1-draft

**位置**：PI 仓库 `docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md`（PR #7 分支 commit `8cc6027`，2026-11-22）。**两仓库须保持完全相同内容**（YuanDai 侧当前尚无副本——待同步项）。

### 8.1 七条核心原则

1. **远黛是唯一的通用 Agent Runtime**（理解请求、计划、执行工具、观察、验证、恢复）。
2. **PI 是跨任务/跨模型/跨客户端的长期个人记忆权威中枢**（来源、完整任务经历、时间线、证据、知识及关系）。
3. **远黛产生并提交任务经历；PI 接收、持久化、治理、索引、检索**——不是"Agent 只存短期状态、PI 只存最终结论"。
4. **任务结束 ≠ 任务经历过期**；运行状态可关闭，完整历史按授权保留规则长期可查。
5. **只共享稳定契约，不共享内部实现**（远黛不需要 PI 的 DB 结构；PI 不实现 Planner/Executor/Agent Loop）。
6. **摘要和索引不能替代原始经历**；必须能从长期档案回到具体过程、失败、决策和证据。

### 8.2 职责所有权矩阵（要点）

| 能力/数据 | YuanDai | PI |
|---|---|---|
| 请求理解、任务分类、目标建模 | **权威** | 不负责 |
| 当前任务计划、动态重规划、停止条件 | **权威** | 保存计划/决策历史副本 |
| 工具调用、外部动作、实时执行控制 | **权威** | 不执行 |
| 当前运行状态、下一步、恢复控制 | **权威** | 可保存受治理的历史检查点 |
| 任务事件产生、排序、提交 | **权威** | 接收并校验 |
| 完整任务经历的长期权威档案 | 不建立竞争性长期库 | **权威** |
| 来源/证据/授权/范围/敏感/生命周期治理 | 保守并提供元数据 | **权威** |
| 任务经历的长期检索、时间线、关联 | 发起请求并决定如何使用 | **权威** |
| 结构化记忆（事实/偏好/经验/决策） | 可提出候选 | **负责**版本/证据/审核/治理 |
| 可执行 Skill 定义/版本/测试/运行 | **权威** | 可保存经验依据和引用 |
| 通用 Agent Loop / Planner / Executor / Verifier | **权威** | 不重复实现 |
| 记忆专属提取/分类/去重/索引/检索 | 提供任务事件与请求 | **权威** |

### 8.3 四类状态/数据的区分

- **Agent Runtime State**（远黛权威）：运行中否、当前计划节点、下一步、执行锁、重试预算、待审批项、可恢复执行状态。
- **PI Task History**（PI 权威）：该任务已发生过什么的长期权威记录。
- **Agent Outbox**（远黛维护）：尚未被 PI 确认持久化的待发事件队列——可靠传输缓冲，不是第二个长期记忆库。
- **PI Checkpoint Copy**（PI 保存）：检查点副本供历史查询与恢复参考；恢复时由远黛核实验证后才决定继续。
- PI 的 `task_state` 域**不应被解释为**远黛实时调度器的权威状态。

### 8.4 PI 应长期保存的任务经历（11 类）

任务起点 / 需求变化 / 计划历史 / 决策经历 / 执行事件 / 故障与失败 / 排查与恢复 / 验证过程 / 交付物 / 任务结束 / 经验关联。

要点：失败方案也属于经历；重要事件必须保留顺序和因果关系；大输出走 Artifact 引用；用户纠正产生带来源的追加/新版本，不静默改写。


### 8.5 可靠数据流（8 步）

```
远黛接任务并确认采集授权
→ 关键执行节点产生有序事件（task/source/时间/类型/产生者/序号因果/schema 版本）
→ 先写本地持久化 Outbox
→ 调 PI 任务经历摄取接口
→ PI 服务端验证（身份/Actor/授权/作用域/Schema/敏感过滤/幂等），持久化事务成功后才回执
→ 远黛收到可验证的持久化确认后才清 Outbox
→ PI 建时间线/摘要/索引/结构化记忆（派生失败不回滚原始经历）
→ 新任务时远黛按需查 PI 历史
```

**可靠性**：至少一次投递 + 服务端幂等去重（稳定事件 ID）；序号缺口/重复/乱序/不完整批次必须可检测；PI 不可用时保留 Outbox、受限退避重试、如实呈现"事件尚未同步"；批量提交需整批原子性或逐条 receipt。

### 8.6 待设计的 7 个接口能力（契约 4.2 节，占位非最终）

| 能力 | 方向 | 必须支持的语义 |
|---|---|---|
| Task / Episode Intake | YuanDai → PI | 建立/关联任务档案、来源授权、事件批量摄取、持久化 receipt |
| Event Append | YuanDai → PI | 幂等追加、顺序/缺口检测、来源 Artifact 绑定 |
| Task Finalize / Checkpoint | YuanDai → PI | 提交暂停/失败/完成状态和检查点副本，保留完整先前事件 |
| Task Search | YuanDai → PI | 按目标/项目/时间/类型/状态/权限查找历史任务 |
| Task Timeline / Get | YuanDai → PI | 读取任务概览、完整有序事件、失败/决策/验证过程和来源引用 |
| Artifact Resolve | YuanDai → PI | 当前权限下读取任务文件/输出引用或安全元数据 |
| Knowledge Proposal | YuanDai → PI | 从有来源支持的经历提出结构化候选，不替代事件归档 |

接口需定义：认证 Actor、Owner 推导、Consent/Grant 检查、scope、请求/响应字节上限、分页、幂等键、版本冲突、部分批次、错误码、审计、限流、删除/撤回语义。

**架构选择待定**：任务经历用独立 Task/Episode API，还是统一 Source/Event 层 + 任务视图（依据完整性/权限/可检索性/可恢复性/迁移成本/八域兼容性）。

### 8.7 验收场景（10 个）

完整过程归档 / 摘要不替代原文 / 事件幂等 / 投递可靠性 / 序号与缺口 / 失败经历保留 / 历史检索 / 授权隔离 / Artifact 可追溯 / Skill 晋升。

### 8.8 五阶段落地路径（建议顺序）

- **A 双边对齐**：两个 AI 分别审查契约与本仓库实际状态，列现状/冲突/缺口/最小修订。← **当前所处阶段**
- **B 冻结机器可读契约**：PI 主导定义 Task Event / Source / Artifact Schema、摄取与检索 API、授权与幂等语义；双方确认后锁定版本与固定测试样例。
- **C 分头实现**：PI 做受治理的长期摄取/持久化/时间线/查询；远黛做事件生成/Outbox/PI Client/重试/检索编排；用替身与契约样例独立开发。
- **D 端到端集成**：连接真实 PI 服务，验证完整任务生命周期记录与跨任务检索。
- **E 评估与优化**：记忆完整性、检索相关性、恢复成功率、重复/丢失率、上下文成本、错误记忆率。

### 8.9 已知缺口（6 项）

1. PI Memory API 0.1 无完整任务事件流的摄取/持久化确认/时间线/Artifact API（knowledge.propose 不可替代）。
2. PI Runtime 边界：Personal Intelligence Runtime 描述中的任务识别/上下文组装/模型适配与远黛职责重叠，建议收窄为记忆专属 Runtime。
3. PI `task_state` 语义需明确为长期历史快照。
4. YuanDai 事件归档边界：需补"远黛产生与临时控制、PI 完整长期档案"的明确语义。
5. 来源摄取路径：Agent 事件与用户会话如何授权进入、如何保留过程、如何回查。
6. 双边自动化测试：需稳定事件样例与 Schema 版本对账方式；建立前用固定合成样例 + 人工审查。

### 8.10 明确不做（12 条）

不合并仓库/Runtime；PI 不代替远黛思考/规划/执行；远黛不复制 PI 长期记忆；最终摘要 ≠ 完整任务记忆；不默认永久保存所有内容；不保存隐藏 token 思维过程；共享模型/数据库 ≠ 合并逻辑权限与数据所有权；不把建议接口名当成已有实现；契约落库不自动开放真实服务/采集/生产 DB/Auth/RLS/部署。


---

## 9. 能力实现状态分类（逐项）

| 能力 | 状态 | 证据 |
|---|---|---|
| Memory API 0.1 契约 + 离线测试 | ✅ 已实现（已合并） | `contracts/memory-api/`（schema/cases/validate/test），PR #6 已并入 main |
| 八域模型 SQL 契约（11 表 8 种） | ✅ 已实现（离线契约） | `contracts/postgres/` + `services/memory-api/*-sql*.mjs` |
| 治理双子契约 + 双路径授权（含 RLS SQL） | ✅ 已实现（离线契约） | `governance/control.sql`、`acl_rls_probe.sql`、consent/grant fixtures |
| 幂等 JCS + 指纹 | ✅ 已实现（契约 + 测试向量） | `contracts/memory-api/idempotency/` |
| 知识生命周期（propose/revise/review/deprecate） | ✅ 已实现（契约 + cases） | operations.json + cases.jsonl |
| 双路径检索（get/search）+ 101-token 预算 | ✅ 已实现（契约） | knowledge.get / knowledge.search 操作定义 |
| Supabase ES256 身份验证器 + 网络守卫 | ✅ 已实现（契约） | `contracts/identity/supabase-es256/` |
| credential-custody V01–V13（本地合成） | ✅ 已实现（已合并） | `credential-custody/` V01–V13 tests/fixtures |
| credential-custody V14–V15 基行后置条件 | 🔶 Draft（PR #7） | `custody-v14-base-row-postcondition.test.mjs` 等 |
| registry bootstrap / policy | 🔶 Draft（PR #7） | `registry-bootstrap.mjs`、`registry-policy.mjs` + tests |
| managed-gateway 候选研究 | 🔶 候选（未采纳生产） | `MANAGED_GATEWAY_CANDIDATE.md` ≥470 行 + 研究脚本 |
| MCP A1–A44 完整实现 | 🔶 OPEN（PR #4） | +3122/−122，含测试 |
| 世界伙伴交互面系列（banter/moment/…） | 🔶 Draft（PR #7，candidate DB 契约） | `*-request.mjs` + `*-rpc-backend.mjs` + SQL 测试；`pi1_memory_rpc_v1` schema 未确认存在 |
| 语义嵌入（meaning-embedder） | 🔶 候选 | `services/meaning-embedder/`，未入 0.1 契约 |
| **Task Intake / Event Append / Timeline / Artifact API** | ❌ 未实现（契约标记"待实现"） | 契约 §4 缺口确认 |
| 真实 Supabase 托管服务 / 云部署 | ❌ 未建立 | `LOCAL_SYNTHETIC_ONLY / HOSTED_ADMISSION_NOT_ESTABLISHED` |
| 端到端（真实服务 + 真实任务生命周期） | ❌ 未验证 | 契约阶段 D 目标 |

---

## 10. 对 YuanDai 的架构启示

1. **职责划分已定**：远黛 = 唯一通用 Agent Runtime（理解/计划/执行/验证/恢复）；PI = 长期个人记忆权威中枢。不重复实现 Agent Loop 与长期记忆库。
2. **远黛侧待实现清单**（契约阶段 C）：
   - 关键执行节点事件生成器（任务起点/计划/决策/执行/失败/恢复/验证/交付/结束，11 类）；
   - 本地持久化 Outbox（至少一次投递 + 稳定事件 ID + 序号因果 + 缺口检测）；
   - PI Client（幂等提交、持久化 receipt 校验、受限退避重试、"尚未同步"状态呈现）；
   - 历史检索编排（Task Search / Timeline / Artifact Resolve 的消费侧）与冲突检测。
3. **接口冻结前不做硬实现**：阶段 B 由 PI 冻结 Task Event Schema 与 API，远黛以替身（fake）+ 固定样例并行开发。
4. **与 YuanDai AGENTS.md 的一致性**（可直接引用）：
   - 模型输出需外部证据验证 ↔ PI 验证管道；
   - 记忆写入保留来源与可信度 ↔ 八域 provenance 设计；
   - 最小权限 ↔ Consent/Grant 双路径授权；
   - 不修改生产 DB/RLS ↔ 契约"落库不自动开放生产"纪律。
5. **待同步项**：YuanDai 仓库尚无 `YUANDAI_PI_INTEGRATION_CONTRACT.md` 副本；需与 PI 仓库字节级一致（Git Blob SHA 对账）。
6. **风险与开放问题**：
   - PI 真实托管未建立 → 端到端集成（阶段 D）依赖 PI 侧先完成云准入；
   - 世界伙伴交互面是 candidate 级 → 远黛 Persona 层对接时须以"未确认存在"为前提；
   - 任务经历 API 形态（独立 Task/Episode vs 统一 Source/Event 层）未定 → 影响远黛事件生成器的 schema 设计；
   - PR #4 与 PR #7 在 `services/memory-api/` 上的重叠未完全消解，合并顺序需关注。

---

## 11. 验证情况与遗留问题

**本次调查验证**：
- main @ `d9e8679`（314 文件）全量文档/契约/样本已消费；
- PR #7 头 @ `5cc5367` 经 FETCH_HEAD 逐文件验证（YD-PI 契约全文、banter/moment 后端、REGISTRY 系列、37 测试文件计数）；
- PR #4 元数据（+3122/−122，OPEN）已确认；
- YuanDai 仓库状态：工作树干净，`HEAD = origin/main (c902c04)`，无未提交/未推送改动。

**遗留（未完全确认）**：
- `docs/verification/` 完整清单未逐一核对；
- `services/memory-api/` 全量源树仅抽样（37 测试文件计数 + 关键模块头）；
- PR #4 与 PR #7 文件级重叠清单未生成 diff。

**方法学注记**：调查期间 `git show FETCH_HEAD:<path>` 存在间歇性空输出，关键文件均通过"重定向到本地临时文件再读取"二次确认，报告结论不依赖单次工具输出。
