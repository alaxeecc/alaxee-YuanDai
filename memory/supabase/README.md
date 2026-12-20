# PI 云端 v1（Supabase）

长期记忆与任务经历的保存方。记忆**以新的为准**（用户 2026-12-05 定）：哪台设备的改动新（按发生的时间）就以哪个为准，规则由这里的函数执行；远黛本机的 `data/pi/cache.jsonl` 是缓存。远黛只通过 `public.pi_*` 函数（Data API：`POST /rest/v1/rpc/pi_*`）访问，
用 **publishable key + 用户登录后的 JWT**；secret / service_role key 永远不进远黛。

- 项目：`alaxee-momory`（原名 alaxee-intelligence，2026-11-23 用户改名；`tctpvythljtfetyeyelc`），免费版。另一个项目 `Alaxee-start` 与此无关，不要动。
- 迁移：`migrations/20261123122412_pi_cloud_v1.sql`（2026-11-23 经用户授权应用；云端迁移记录版本号相同）。
- 迁移 2：`migrations/20261203113706_pi_logins.sql`（2026-12-03 他说“就放在数据库里吧，反正是我自己的无所谓”；她的账号密码本，同样只追加、只能经函数读写）。
- 迁移 3：`migrations/20261204170000_pi_settings.sql`（2026-12-04 他要“账本、API 配置、我设置过的所有设置都同步到我账号，登录就能恢复”；
  已在云端应用，表、三个函数、RLS、anon 不能调用都查过，主人身份事务回滚调 `pi_settings_list` 通过）。允许经函数覆盖
  （存的是“现在的样子”；12-04 他说明“不删的只是记忆，而不是其他设置”），每样留上一份。远黛这边见 `yuandai/cloud_settings.py`。
- 迁移 4：`migrations/20261205090000_pi_memory_purge.sql`（12-05 他说“做”）：清掉记忆里的垃圾。新改动 `memory.purge`，理由必须 junk 开头；
  原文和经过一起删，`pi.memory_purges` 留编号、理由、时间（不含原文）。已在云端应用：应用前核对过线上 `apply_memory_op` 和 v1 一字不差；
  主人身份事务回滚冒烟（加一条→清掉→列表里没了；拿真记忆、理由不对→`bad_reason`），回滚后 718 条记忆、0 条清理记录。
- 迁移 5：`migrations/20261205140000_pi_memory_newest.sql`（12-05 他定“以新的为准”、看过方案说“继续”）：上面“以新的为准”一行和“你说的 / 她猜的”一行的规则；只改两个函数、加几个内部函数，表和已有数据不动。
  12-05 已在云端应用：应用前核对线上 `apply_memory_op` 和迁移 4 一字不差（md5 相同）、只读查过他的记忆里没有“同一条旧记忆有两个在用的说法”、经过没有时间倒序的；应用后三个函数 md5 和本文件一致、内部函数外部调不了；主人身份事务回滚冒烟（猜→否定→再猜可以→他说明→再猜 `overrides_user`→旧的否定后到 `stale`、照样在用），回滚后一条没留。
- 本地测试（Linux x64 非 root 用全新临时 PostgreSQL 17；其他平台/root 用内存 PGlite 跑同一套迁移 SQL + 模拟的 Supabase auth/角色，不连云端）：

  ```bash
  cd memory/supabase && npm ci --ignore-scripts && node test.mjs
  ```
Node 22+ 才可跑；node_modules/ 不入库。PR 门禁和 Windows 打包前检查都会执行 npm ci --ignore-scripts ...，
测试环境设 PI_REQUIRE_SHIM=1，缺依赖直接失败，不把离线同步测试静默跳过。


- 给远黛测试用的假 Supabase：`node shim.mjs`（真实迁移 SQL + 模仿 Auth / Data API，只监听 127.0.0.1），
  `tests/test_pi_cloud.py` 和网页自检会自动启动它。
- 2026-11-23 在云端以临时用户（事务回滚）冒烟测试全部接口 9 项通过；Auth 的 Site URL 改为
  `http://127.0.0.1:8765/pi/confirmed`、Redirect URLs 加了 `http://127.0.0.1:8765/**` 和 `http://localhost:8765/**`（确认邮件跳回远黛）。
- 2026-11-23 用户实测：起初 Data API 没打开（PGRST002 schema cache，暴露 schema 为空），用户在网页打开后 REST 健康、暴露 `public`；远黛登录后自动同步，9 条记忆、11 个任务（51 条事件，无缺口）已在云端。

## 规则（数据库里强制，不靠调用方自觉）

| 规则 | 怎么保证 |
|---|---|
| 只有一个主人 | 第一个调用 `pi_claim()` 的登录账号；`pi.owners` 唯一索引；其他账号所有函数都报 `pi_not_owner` |
| 真的记忆不删 | 所有表 DELETE / TRUNCATE 触发器拒绝；记忆原文、记忆经过、操作回执、任务事件 UPDATE 也拒绝（数据库管理员也一样）。12-04 他说明：不删的只是**真的记忆**；设置可以覆盖（`pi.settings`），记忆里的垃圾（语音转错、误输入、不是记忆的）可以清掉：只能经 `memory.purge`（迁移 4），理由必须 junk 开头，触发器只放行函数正在清的那一条 |
| 只能否定或纠正 | 记忆只允许改 `status` 和 `version`；纠正 = 否定旧的 + 新增 `replaces=旧 key` |
| 你说的 / 她猜的分开 | `source`：`user_stated` / `agent_inferred` / `system`。她猜的和否定过的一样（同一 `norm`）：他只否定、没说正确的 → 可以再猜；他说明过正确的（顺着更正 / 合并 / 更新的说法找到一条在用的、他亲口说的）→ `overrides_user`；她猜一条去替代他亲口说的 → `overrides_user`；学到的做事方法、她自己的事（`lesson`、`kind:episode/self/knowledge` 标签）否定过的 → `denied_guess`（她自己收起来的“她自己”除外）。你自己说的都可以记 |
| 以新的为准 | 否定 / 撤回按改动发生的时间 `at`：比这条最后一次改动早 5 分钟以上的只记进经过（回执 `stale`，那时已是这个状态则 `unchanged`）；`at` 比云端快 5 分钟以上按云端时间。经过按时间排。同一个 `replaces` 有几个在用的说法：只留最新的（说的时间或被找回的时间），旧的否定、理由“被更新的改动替代：<key>”（新加的本身较旧时回执带 `superseded_by`）；找回一个旧说法，别的说法让给它 |
| 不重复、不丢 | 每个写操作带 `op_id`；重发同一操作返回原回执（`replayed:true`），同 `op_id` 换内容返回 `conflict` |
| 任务过程完整、有序 | 事件按 `(task_id, seq)` 存，`event_id` 幂等；同一事件内容不同 → `conflict`，不覆盖；时间线如实返回 `missing` |
| 表不对外 | `pi` schema 对 anon / authenticated / service_role 都无权限，开 RLS 且无 policy；函数只授权给 `authenticated` |

## 接口

时间一律 Unix 秒。

| 函数 | 作用 |
|---|---|
| `pi_whoami()` | 是否登录、是否已有主人、我是不是主人 |
| `pi_claim()` | 第一次登录的账号成为主人（重复调用无害） |
| `pi_apply(ops)` | 最多 200 个 `memory.add` / `memory.negate` / `memory.restore`，逐个返回回执 |
| `pi_memory_list()` | 全部记忆（含已否定的和经过） |
| `pi_task_append(task_id, meta, events)` | 追加最多 100 条任务事件并更新任务概况；第一次必须带 `meta` |
| `pi_task_list(lim, q)` | 最近的任务，可按目标/回答查找 |
| `pi_task_timeline(task_id)` | 一个任务的完整时间线 + 缺失序号 |
| `pi_stats()` | 数量 |
| `pi_login_save(op_id, site, username, secret, note, removed)` | 存一个网站账号（同网站+账号再存 = 改密码；`removed` = 不用了） |
| `pi_login_list()` | 现在有效的账号（每个网站+账号最新的一条） |

回执状态：`applied` / `exists` / `unchanged` / `rejected`（`bad_op` `bad_key` `bad_content` `bad_fields`
`key_conflict` `denied_guess` `unknown_memory` `unknown_type`）/ `conflict`。

## 还没有的（明确不做或以后做）

- 向量检索还在远黛本地（bge-m3）做：`pi_memory_list` 返回全部，远黛排序。记忆量大了再加 pgvector + 服务端检索。
- PI 的细粒度能力（玩笑、“别再提了”、偏好清单、同意撤回……）以后逐个加。
- 免费项目 7 天没人用会暂停，需要在 Supabase 网页上点恢复。
