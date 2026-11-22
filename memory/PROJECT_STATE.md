# PROJECT_STATE — ALAXEE Personal Intelligence

> **最新检查点：仓库合并（2026-11-22，用户决定）。** PR #7 已合并进 main（`64c861424f7a024fcfb7d6105cbb0fb0005617b8`）。随后 PI 作为长期记忆模块并入远黛仓库，整体移到 `memory/`，全部提交历史保留；外层是远黛（Python），状态见上一级 [../PROJECT_STATE.md](../PROJECT_STATE.md)。PI 的代码、SQL 和测试**未改动**，只调整了一处指向根目录工作流的链接、删除了 `memory/` 下与根目录完全相同的那份契约副本；本文件及各文档、验证报告里的“仓库根”均指 `memory/`。远黛 × PI 契约现只有一份，在 [../docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md](../docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md)。下方 correction-local.3 等检查点的分支/PR 描述是合并前的状态。
>
> **此前：按用户选择“说过‘不是’的，别换个说法再来”，纠正升为 correction-local.3：你说过“不是”（或拒绝过）的猜测，它换个说法、换一条新记录再猜一遍，也算同一件事——一字不差的自动认出，换了说法的由伙伴标一句“是一回事”（`correction.same`，只会让它更谨慎，永不删除）；新猜测标 `negated`、照样列出、不能再添依据；只有你撤回“不是”或之后自己确认才放开。每条经过多一个 `same_as`。**
>
> **此前：按用户选择“聊天里说‘不是’也算数”，纠正升为 correction-local.2：还没确认的猜测，你在聊天里的话也能否定它（标 `negated`、不再当依据、照样列出，不是拒绝、什么都不删）；它换个说法也躲不掉；不能再给它添依据；只有你后来的话撤回或你之后自己确认才放开。每条纠正多一个 `about_guess`。**
>
> **此前：按用户选择“猜的事情，用得小心点”，它猜的（“你好像不爱早起”）你确认过也还是猜的：按意思找、主动想起、问一句、记事四处都标明 `source`（meaning-local.3／timely-local.3／tension-local.4／moment-local.3），只当参考、不当成你说过的话；你一句“不是”就标为 `negated`、不再当依据（照样列出）；没确认或拒绝过的猜测哪里都拿不出来。0.1 recall 不变。**
>
> **此前：按用户选择“喜好变了，自然地问一句”，“你说过的喜好”清单升为 prefer-local.1：就一条喜好问的问题还在等你回答时，这条标为 `asking`、不悄悄照旧做；你的回答跟着它（`answered`）；问和答都不把旧喜好标成否定。**
>
> **此前：按用户选择“‘别再提了’说一次就记住”，原有的 `timely.quiet`（“别再提复查了”）现在处处管用：不拿它开玩笑（banter-local.1，`why_not: quiet`）、不再就它提新问题（问题表上的插入前检查）；只有你之后的话能放开。**
>
> **此前：按用户选择“接得住你的玩笑”，新增本地 feedback-local.0：一份只读清单，列出你对它做的事回过的每句话，写明算不算要它改的意见（你说是玩笑／它觉得可能是玩笑／你否定过的都不算，“我是认真的”就算，“没回”不列）；怎么接玩笑留给将来的模型。**
>
> **此前：按用户选择“从抱怨里听出不喜欢”，新增本地 dislike-local.0：你的抱怨是原话，它的“你可能不喜欢”是猜测（走原有接口存成待确认的推测，永远不算你说的）；本单元记下猜测从哪句原话听来，并标出是否还站得住（玩笑／可能是玩笑／否定过的话不算，你否认即否定）；怎么用、要不要问留给将来的模型。**
>
> **此前：按用户选择“你明确说的喜好悄悄记牢”，新增本地 prefer-local.0：一份只读的“你说过的喜好”清单，只有你亲口说的（猜测不在其中），每条写明可以直接照做（不再问、不反复提）还是为什么不行（否定过／是玩笑／可能是玩笑）；怎么用、要不要提留给将来的模型。**
>
> **此前：按用户选择“能拿共同经历开个小玩笑”，新增本地 banter-local.0：开口前问 `banter.may`，只守住挽回不了的线（只拿你说过的事、你说认真的不开、“别拿这个开玩笑”／“先别跟我开玩笑”只有你的话能放开）；时机和措辞留给将来的模型。**
>
> **此前：按用户选择“各处都带上‘是玩笑’”，五处本地接口给出的每条记忆都带 `tone`（recall-local.2／meaning-local.2／timely-local.2／tension-local.3／moment-local.2），和 `standing` 并排；不需要 `tone` 授权；0.1 recall 不变。**
>
> **此前：按用户选择“玩笑记成玩笑”，新增本地 tone-local.0：你的话说明“那句是玩笑／是认真的”，伙伴只能记“可能是玩笑”；记忆本身不改，玩笑不是否定。**
>
> **此前：按用户选择“‘想起你说过的话’也带标记”，新增本地版本 recall-local.1：和 0.1 recall 同样的记忆，每条带 `standing`（basis／negated）；0.1 recall 不变。各处给出的记忆现在都能带上“你否定过”。**
>
> **此前：用户说“继续”后接着做“各处都带上‘你否定过’”：问一句（tension-local.2）和你的反应（moment-local.1）给出的每条记忆也带 `standing`（basis／negated），只读；现在只有 recall 还不带。**
>
> **此前：按用户选择“各处都带上‘你否定过’”，按意思找（meaning-local.1）和合适时想起（timely-local.1）的每条结果带上 `standing`（basis／negated）：被否定的照样出现、不隐藏，只标明不再作为依据；recall 沿用 API 0.1 格式，尚未带。**
>
> **此前：用户决定连“彻底抹掉”也不要（“什么都不删”），新增本地守护 keep-local.0：任何角色（包括数据库管理员的日常操作）都删不掉、墓碑化不了、改写不了一条记忆或一起经历过的事，整表清空也被拒绝；新记忆、修改（新旧版本并存）、审阅、纠正照常。**
>
> **此前：按用户方向“记忆不能删除，只能被纠正”，新增本地 correction-local.0：你的话否定某条记忆后，它不再作为判断依据，但记忆本身、否定的话和全部经过都保留，不隐藏、不是禁忌；你后来改主意可以撤回，撤回也被记下。此前文档中“忘记就真的忘记”的说法已改正（墓碑化只是尚未开放、尚未决定的“彻底抹掉”）。** 全新临时 PostgreSQL＋合成数据；无云端、真实账号／数据、费用或部署。

## 当前唯一工作单元：说过“不是”的，别换个说法再来（correction-local.3，API 0.1 之外）

- **委托／基线：** ae4808e 交付后用户选择 `no_repeat_denied_guess`。父提交 `ae4808e`（[评论7073341236](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7073341236)已闭环，不重推／重发）。
- **实现：** 见 [RPC_LOCAL_CORRECTION.md](services/memory-api/RPC_LOCAL_CORRECTION.md) 顶部。[correction-fixture.sql](services/memory-api/sql/correction-fixture.sql) 新增 `guess_links`（只能查和新增，加入 [keep 守护](services/memory-api/sql/keep-fixture.sql)）、只读的 `guess_no_at`（你亲口的“不是”／拒绝何时起算）、`link_holds`、`repeats`（一字不差的重提）、`said_no_before`、`same_as_document`、`readable`；共用的 `standing` 和每条经过都把“和你说过不是的是一回事”算作 `negated`；新操作 `correction.same`。[correction-request.mjs](services/memory-api/correction-request.mjs) 严格解码新请求、逐条核对 `same_as` 与 `standing`、新标注的每个字段。
- **准确验证：** CR01–CR16 **16/0／24485.481905ms**、DL01–DL08 **8/0／17035.545353ms**、KP01–KP05 **5/0／2901.328625ms**；同样加载纠正叠加层的其他套件全过：TO 10/0、BA 8/0、HU 5/0、PR 8/0、FB 5/0、GS 4/0（均 exit 0、清理确认、网络拒绝 0）。变异 40/42：剩下 2 个是等价变异（去掉“确认页面拒绝”里对“拒绝”的筛选——被拒绝的猜测当前版本上的审阅记录本来就只能是那次拒绝；设备把 `same_as` 改成可选字段——紧接着的取值检查照样拒收缺失的）。 RC／TN／MO／MN／TM 五个套件不加载纠正叠加层（这几处“你否定过”在加载纠正层时由 CR11、CR13、CR14 覆盖），本单元和上一单元的改动都碰不到它们，按约定未重跑——上一单元说明里漏讲了这一点，这里补上。
- **如实说明：** 判断两条猜测是不是一回事要靠将来的模型，未接入（只有一字不差的机械认出）；标注只会让猜测更谨慎，标错了你一句确认就放开；设备拦不住自洽的伪造；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：ae4808e 聊天里说“不是”也算数（correction-local.2，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** ba6cd99 交付后用户选择 `guess_from_chat`。父提交 `ba6cd99`（[评论7073150308](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7073150308)已闭环，不重推／重发）。
- **实现：** 见 [RPC_LOCAL_CORRECTION.md](services/memory-api/RPC_LOCAL_CORRECTION.md) 顶部。[correction-fixture.sql](services/memory-api/sql/correction-fixture.sql) 新增 `pending_guess`（还在等确认的 AI 猜测，只读）；`correction.record`／`correctable` 接受它；`correction_applies` 让对猜测的否定在它仍待确认时跨改写生效（你之后自己确认则放开）；纠正文档加 `about_guess`、版本升 .2；[correction-request.mjs](services/memory-api/correction-request.mjs) 相应核对；[dislike-fixture.sql](services/memory-api/sql/dislike-fixture.sql) 被否定的猜测不再添依据。测试：CR02／CR06 改写、CR09 加伪造与旧版本、新增 CR15、DL07。
- **准确验证：** CR01–CR15 **15/0／16476.189372ms**、DL01–DL07 **7/0／12563.623037ms**；同样加载纠正叠加层的套件全过：KP 5/0、TO 10/0、BA 8/0、HU 5/0、PR 8/0、FB 5/0、GS 4/0（均 exit 0、清理确认、网络拒绝 0）。变异 20/21：剩下 1 个是等价变异（去掉 `pending_guess` 的执行授权，但它归纠正角色所有，所有者本来就能执行；与同文件 `may_correct` 等的写法一致）。
- **如实说明：** 从聊天里听出“不是”指哪个猜测要靠将来的模型，未接入；同样内容的猜测被重新提出时是一条新的猜测，原有“拒绝后不再自动提出”的保护只认审阅拒绝（0.1 写入路径，未改）；设备拦不住自洽的伪造；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：ba6cd99 猜的事情，用得小心点（四处带上“是谁的”，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** b2668e6 交付后用户选择 `soft_use_of_guess`。父提交 `b2668e6`（[评论7072965096](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7072965096)已闭环，不重推／重发）。
- **实现：** 见 [RPC_LOCAL_GUESS.md](services/memory-api/RPC_LOCAL_GUESS.md)。[recall-fixture.sql](services/memory-api/sql/recall-fixture.sql) 新增只读 `source_now`（当前版本的 `assertion_basis`，非 SECURITY DEFINER，撤销 PUBLIC）；meaning／timely／tension／moment 的 SQL、校验和后端加上 `source` 并升版本；MO01 字段清单加 `source`；新增 [guess-rpc-sql.test.mjs](services/memory-api/guess-rpc-sql.test.mjs)（GS01–GS04）并加入 verify-sql 白名单。
- **准确验证：** GS 4/0（5905.647568ms，exit 0、清理确认、网络拒绝 0）；RC 12/0、TN 12/0、MO 11/0（首轮 MO01 字段清单 10/1，已修）、MN 10/0、TM 10/0、CO 14/0、KP 5/0、TO 10/0、BA 8/0、HU 5/0、PR 8/0、DL 6/0、FB 5/0；变异 26/32，6 个等价（可选化被紧接的取值检查覆盖；空 id 本来就得 `null`）。
- **如实说明：** 设备拦不住把 `inferred` 一致地改成 `user_stated` 的伪造，只能靠数据库；从对话里听出“不是”、留余地的措辞要靠将来的模型，未接入；没确认的猜测说“不是”走原有审阅“拒绝”；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：b2668e6 喜好变了，自然地问一句（prefer-local.1，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** 754efd1 交付后用户选择 `preference_conflict`。父提交 `754efd1`（[评论7072422881](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7072422881)已闭环，不重推／重发）。
- **实现：** 见 [RPC_LOCAL_PREFER.md](services/memory-api/RPC_LOCAL_PREFER.md) 顶部。[prefer-fixture.sql](services/memory-api/sql/prefer-fixture.sql) 新增 `prefer_asking`／`prefer_answered`（只读，提问角色所有，阅读角色仍看不到问题表），`prefer_why_not` 多一档 `asking`（在 `maybe_joke` 之后）；[prefer-request.mjs](services/memory-api/prefer-request.mjs) 设备端逐项核对；测试新增 PR06–PR08，PR05 加权限检查。tension 代码未改。
- **准确验证：** PR 8/0（9908.120203ms），变异 37/37；其他套件不加载本层，未重跑。
- **如实说明：** 看出“喜好变了”要靠将来的模型，未接入；设备端拦不住“同时藏起问题又说可以照做”的自洽伪造，只能靠数据库；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：754efd1 “别再提了”说一次就记住（banter-local.1＋timely 叠加层，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** df77db6 交付后用户选择 `do_not_mention`。父提交 `df77db6`（[评论7072233064](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7072233064)已闭环，不重推／重发）。
- **实现：** 见 [RPC_LOCAL_HUSH.md](services/memory-api/RPC_LOCAL_HUSH.md)。[timely-fixture.sql](services/memory-api/sql/timely-fixture.sql) 新增 `hush_of`／`hush_document`（只读，timely 角色所有）和问题表插入前检查 `pi1_hush_question`；[banter](services/memory-api/RPC_LOCAL_BANTER.md) 升为 banter-local.1（`why_not: quiet`＋每条 `quiet`，设备端核对，日期检查收紧）；新测试 [hush-rpc-sql.test.mjs](services/memory-api/hush-rpc-sql.test.mjs)，verify-sql 白名单加入；BA 测试只按新格式改两处。tension 代码未改。
- **准确验证：** HU 5/0／6239.894294ms；变异 34/34（首轮 32/34，2 个测试缺口补上后检出）；加载 timely 的套件复跑：BA 8/0、TM 10/0、CO 14/0、KP 5/0、TO 10/0、PR 5/0、DL 6/0、FB 5/0（均 exit 0、清理确认、网络拒绝 0）。
- **如实说明：** 数据库管不到说话那一刻（开玩笑前须先问 `banter.may`）；认出“别再提了”要靠将来的模型，未接入；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：df77db6 接得住你的玩笑（feedback-local.0，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** e6f046f 交付后用户选择 `take_your_joke`。父提交 `e6f046f`（[评论7071902679](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7071902679)已闭环，不重推／重发）。
- **实现：** 新增 [feedback-local.0 叠加层](services/memory-api/RPC_LOCAL_FEEDBACK.md)（[feedback-fixture.sql](services/memory-api/sql/feedback-fixture.sql)、[feedback-request.mjs](services/memory-api/feedback-request.mjs)、[feedback-rpc-backend.mjs](services/memory-api/feedback-rpc-backend.mjs)、[feedback-sql-fixtures.mjs](services/memory-api/feedback-sql-fixtures.mjs)、[feedback-rpc-sql.test.mjs](services/memory-api/feedback-rpc-sql.test.mjs)），在语气叠加层之后加载。`feedback.list { kind, limit, after }` 列出你对它做的事（moment）回过的话（反应类型 words、现在能想起且依据是 `user_stated`、新授权动作 `feedback`、moment 本身可见），最近回的在前，每条带 standing／tone／counts／why_not（negated → joke → maybe_joke）。只读角色（只有 SELECT＋principals 共享行锁），没有自己的表；verify-sql 白名单加入本测试。其他叠加层未改。
- **准确验证：** FB 5/0／7480.580857ms（exit 0、清理确认、网络拒绝 0）；变异 64/64（首轮 60/64，4 个测试缺口补上后检出）。其他套件代码未改、不加载本叠加层，未重跑。
- **如实说明：** 听出玩笑、怎么接玩笑都要靠将来的模型，未接入；没有专门的并发测试；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：e6f046f 从抱怨里听出不喜欢（dislike-local.0，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** 3a148b6 交付后用户选择 `complaint_to_dislike`。父提交 `3a148b6`（[评论7071594874](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7071594874)已闭环，不重推／重发）。
- **实现：** 新增 [dislike-local.0 叠加层](services/memory-api/RPC_LOCAL_DISLIKE.md)（[dislike-fixture.sql](services/memory-api/sql/dislike-fixture.sql)、[dislike-request.mjs](services/memory-api/dislike-request.mjs)、[dislike-rpc-backend.mjs](services/memory-api/dislike-rpc-backend.mjs)、[dislike-sql-fixtures.mjs](services/memory-api/dislike-sql-fixtures.mjs)、[dislike-rpc-sql.test.mjs](services/memory-api/dislike-rpc-sql.test.mjs)），在语气叠加层之后加载。猜测本身仍由原有写入接口提出（kind `preference`、`inferred`，待确认）。`dislike.note` 记下猜测（当前版本）从你哪句原话听来（必须是你现在能想起的 `user_stated` 原话＋新授权动作 `dislike`；被否认的猜测不能再加；同一句只记一次）；`dislike.list` 列出记过依据的猜测，带 review、standing、每句依据的 standing／tone／holds 和 why_not（negated／no_footing）；依据随猜测内容走（确认／否认不丢，改写才丢）。只能插入的角色；verify-sql 白名单加入本测试。其他叠加层未改。
- **准确验证：** DL 6/0／9767.701455ms（exit 0、清理确认、网络拒绝 0）；变异 82/82（首轮 80/82，2 个测试缺口补上后检出）。其他套件代码未改、不加载本叠加层，未重跑。
- **如实说明：** 从抱怨里听出不喜欢、待确认的猜测怎么用、要不要问，都要靠将来的模型，未接入；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：3a148b6 你明确说的喜好悄悄记牢（prefer-local.0，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** 6a69d42 交付后用户选择 `quiet_preference`。父提交 `6a69d42`（[评论7071361924](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7071361924)已闭环，不重推／重发）。
- **实现：** 新增 [prefer-local.0 叠加层](services/memory-api/RPC_LOCAL_PREFER.md)（[prefer-fixture.sql](services/memory-api/sql/prefer-fixture.sql)、[prefer-request.mjs](services/memory-api/prefer-request.mjs)、[prefer-rpc-backend.mjs](services/memory-api/prefer-rpc-backend.mjs)、[prefer-sql-fixtures.mjs](services/memory-api/prefer-sql-fixtures.mjs)、[prefer-rpc-sql.test.mjs](services/memory-api/prefer-rpc-sql.test.mjs)），在语气叠加层之后加载。`prefer.list { limit, after }` 列出你说过的喜好（kind `preference`、现在能想起且依据是 `user_stated`、新授权动作 `prefer`，默认无人拥有），最新的在前、可翻页，每条 `{ record_id, version, said_at, updated_at, standing, tone, settled, why_not }`，why_not 依次为 negated／joke／maybe_joke；设备端重新推导并检查顺序、条数、游标。只读角色、不拥有任何表；verify-sql 白名单加入本测试。其他叠加层未改。
- **准确验证：** PR 5/0／4753.837111ms（exit 0、清理确认、网络拒绝 0）；变异 50/51（首轮 46/51，4 个测试缺口补上后检出，剩 1 个等价变异）。其他套件代码未改、不加载本叠加层，未重跑。
- **如实说明：** 数据库管不到“照做”那一刻；从对话里听出喜好、从抱怨推断不喜欢都未接入模型；两条喜好矛盾时不替你裁决；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：6a69d42 能拿共同经历开个小玩笑（banter-local.0，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** 177539d 交付后用户选择 `shared_joke_back`。父提交 `177539d7f8d62285b8a123e1518ad07bc5261a0a`（[评论7070933498](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7070933498)已闭环，不重推／重发）。
- **实现：** 新增 [banter-local.0 叠加层](services/memory-api/RPC_LOCAL_BANTER.md)（[banter-fixture.sql](services/memory-api/sql/banter-fixture.sql)、[banter-request.mjs](services/memory-api/banter-request.mjs)、[banter-rpc-backend.mjs](services/memory-api/banter-rpc-backend.mjs)、[banter-sql-fixtures.mjs](services/memory-api/banter-sql-fixtures.mjs)、[banter-rpc-sql.test.mjs](services/memory-api/banter-rpc-sql.test.mjs)）。`banter.say` 记下你的话（关于一条记忆，或关于开玩笑本身；hold／allow；必须是你本人现在能想起的话＋新授权动作 `banter`）；`banter.may` 回答每条现在能不能拿来开玩笑及原因（not_yours／all_held／held／earnest），附带 standing、tone 和你说过的每句话，设备端逐条核对。只能插入的角色，对语气表只读；verify-sql 白名单加入本测试。其他叠加层未改。
- **准确验证：** BA 8/0／9593.291733ms（exit 0、清理确认、网络拒绝 0）；变异 72/72（首轮 71/72，漏网的“未按主人过滤”补测试后检出）。其他套件代码未改、不加载本叠加层，未重跑。
- **如实说明：** 数据库拦不住嘴：`banter.may` 是开口前必须问的答案，但说什么由将来的模型决定；什么时候气氛合适、从对话里听出“别开了”都未接入模型；“先别开玩笑”不会自己过期；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：177539d 各处都带上“是玩笑”（tone 随记忆给出，API 0.1 之外；0.1 recall 不变）（下方仅述原时点）

- **委托／基线：** ec9385f 交付后用户选择 `tone_everywhere`。父提交 `ec9385f7a6e4b24de891a496ab943d73b0711337`（[评论7064784590](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7064784590)已闭环，不重推／重发）。
- **实现：** recall 叠加层新增共用替身 `tone_now`（一律 `plain`），[语气叠加层](services/memory-api/RPC_LOCAL_TONE.md)原地替换为真实答案（SECURITY DEFINER，属主为语气角色，执行权保留）。recall-local.2 每条 `{ memory, standing, tone }`（`apply_recall` 同锁读出、按位置配对）；tension-local.3 `record_tone`／`answer_tone`；moment-local.2 `about_tone`／反应 `tone`（“没回”为 null）；meaning-local.2、timely-local.2 每条 `tone`。各自客户端校验要求 `tone` 为四种取值之一；旧版本号被拒绝；接口配置 id 不变（沿用此前做法）。
- **准确验证：** TO 10/0／8962.451713ms（新增 TO10 跨五处）、RC 12/0／5636.527594ms、TN 12/0／7287.846945ms、MO 11/0／5972.590317ms、MN 10/0／5845.130908ms、TM 10/0／6703.397212ms、CR 14/0／11230.343746ms、KP 5/0／1940.091747ms；变异 35/38。不加载这些叠加层的 sql／rpc-http-sql／write／review 未重跑。
- **环境：** 沙箱恢复后本地分支指针落在基线 d9e8679、文件与远端 ec9385f 完全一致（临时索引逐字节比对），故只移动指针（`git reset` 混合模式，不动任何文件）；被清掉的锁定依赖按原锁文件 `npm ci --ignore-scripts` 恢复（contracts/postgres、contracts/memory-api、contracts/identity、services/memory-api、已披露的 meaning-embedder），模型用仓库自带的 get-model.mjs 按哈希取回（git 忽略）。此前存放在 node_modules 下的本地交付凭据和变异脚本随之丢失，未重建。
- **如实说明：** API 0.1 recall 仍不带语气；判断是不是玩笑仍未接入模型；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：ec9385f 玩笑记成玩笑（tone-local.0，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** 0cd999e 交付后用户选择 `joke_memory`。父提交 `0cd999e42fa376e73080a2161eb0e7ffebc33c9b`（[评论7064247239](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7064247239)已闭环，不重推／重发）。
- **实现：** 新增 [tone-local.0 叠加层](services/memory-api/RPC_LOCAL_TONE.md)（[tone-fixture.sql](services/memory-api/sql/tone-fixture.sql)、[tone-request.mjs](services/memory-api/tone-request.mjs)、[tone-rpc-backend.mjs](services/memory-api/tone-rpc-backend.mjs)、[tone-sql-fixtures.mjs](services/memory-api/tone-sql-fixtures.mjs)、[tone-rpc-sql.test.mjs](services/memory-api/tone-rpc-sql.test.mjs)），在纠正叠加层之后加载。`tone.mark` 记一笔：`joke`／`earnest` 必须依据你自己的话（同一句或这一版之后说的，`user_stated`，需新授权动作 `tone`），`maybe_joke` 是伙伴的感觉、不带依据；`tone.of` 返回现在的语气（你最新的仍生效的话决定，否则伙伴的“可能”，否则 `plain`）、`standing` 和全部记录。只能新增：没有修改／删除权限、没有级联、没有触发器；绑定版本；依据的话被拒绝即不生效。verify-sql 白名单新增 `tone-rpc-sql.test.mjs`。
- **准确验证：** TO01–TO09 **9/0／7619.926227ms**，exit 0、清理确认、网络拒绝 0；变异 60/60。其他套件不加载本叠加层、代码未改，未重跑。
- **如实说明：** 语气还没有随 recall／按意思找／合适时想起／问一句／你的反应的记忆一起给出，需先查 `tone.of`；判断是不是玩笑是将来模型的工作，尚未接入；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：0cd999e “想起你说过的话”也带上“你否定过”（recall-local.1，API 0.1 之外；0.1 recall 不变）（下方仅述原时点）

- **委托／基线：** 6b020fc 交付后用户选择 `recall_mark`。父提交 `6b020fc4719bf5be21bfe7132bafaed515470ba7`（[评论7063452641](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7063452641)已闭环，不重推／重发）。
- **实现：** recall 叠加层把原 `run_recall` 的内容移入共用的 `recall_core(…, p_marked)`：`run_recall`／`recall_dispatch`（0.1）调用 `p_marked=false`，输出不变；新增 `run_recall_marked`／`recall_marked_dispatch`（recall-local.1）先严格检查本地请求格式，再以 `p_marked=true` 调用，每条记忆写成 `{ memory, standing }`。`apply_recall` 在同一把 Owner 锁下随记忆读出标记；游标按入口分开绑定。共用的 `standing` 替身改由 recall 叠加层定义（tension 只授权并检查存在）。新增 [recall-marked-request.mjs](services/memory-api/recall-marked-request.mjs)（还原成 0.1 后用未改动的 0.1 校验器核对，再查标记）和 [recall-marked-rpc-backend.mjs](services/memory-api/recall-marked-rpc-backend.mjs)（由 0.1 recall 后端派生）。不需要 `correct` 授权，网关不能调用 `standing`。
- **准确验证：** RC01–RC12 **12/0／5876.379501ms**（新增 RC11、RC12）；CR01–CR14 **14/0／14101.696883ms**（新增 CR14：真实否定后标成 negated、记录与 0.1 recall 完全相同、撤销 `correct` 授权照样标、撤回或依据被拒后回到 basis）；TN01–TN12 **12/0／7967.945557ms**；MO01–MO11 **11/0／6937.272906ms**；MN01–MN10 **10/0／7138.789422ms**；TM01–TM10 **10/0／8008.169302ms**；KP01–KP05 **5/0／2237.524511ms**。均 exit 0、清理确认、网络拒绝 0。变异 RC 37/38（1 个与此前相同的等价变异：客户端开头的复查）、TN 42/42、MO 32/32、MN 35/36（1 个与此前相同的等价变异）、TM 52/53（1 个与此前相同的等价变异）、KP 27/28（1 个与此前相同的等价变异）、CR 78/78。
- **如实说明：** API 0.1 的 recall 本身仍不带标记（严格格式不变）；只用 0.1 的调用方要先查 `correction.of` 或改用 recall-local.1。recall-local.1 是本地接口，正式客户端和 0.1 宿主不支持；要成为正式接口需要单独的契约版本。标记只说明能不能当依据，要不要提、怎么提仍是将来接入的模型的判断；模型尚未接入；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：6b020fc “问一句”和“你的反应”也带上“你否定过”（tension-local.2／moment-local.1，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** 43aaa12 交付后 ask_user 被跳过；用户问了标记的意思，随后说“继续”，按 `continue_auto` 由 agent 选下一个普通单元（recall 需要新的契约版本，不在此列）。父提交 `43aaa12246580024b958d6513c12867ba78f9489`（[评论7062680990](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7062680990)已闭环，不重推／重发）。
- **实现：** `tension.*` 回复的每个问题加 `record_standing`（两边各一个）和 `answer_standing`（没回答为 null）；`moment.*` 回复的每件事加 `about_standing`，每条话语反应加 `standing`（没回为 null）。都由共用的 `standing(o,rid)` 算出：替身改由 tension 叠加层定义（最先给出记忆 id），meaning 叠加层只检查它存在，纠正叠加层照旧原地替换为真实判断；asker／momenter 角色获得执行权，网关没有。客户端严格校验字段、数量和取值。只读：不改问题、经历或记忆，不需要 `correct` 授权。
- **准确验证：** TN01–TN12 **12/0／7815.799213ms**；MO01–MO11 **11/0／6372.091084ms**；MN01–MN10 **10/0／6492.066042ms**；TM01–TM10 **10/0／7248.420663ms**；CR01–CR13 **13/0／11279.878464ms**（新增 CR13：问题一边、你的回答、你回应的话被否定后标成 negated，撤销 `correct` 授权后照样标，撤回否定后回到 basis）；KP01–KP05 **5/0／2148.934111ms**。均 exit 0、清理确认、网络拒绝 0。变异 TN 44/44（新增 11 个；TN12 另查网关不能调用 `standing`）、MO 32/32（新增 10 个）、MN 35/36（1 个与此前相同的等价变异）、CR 76/76（新增 5 个：把真实否定改回“可以当依据”或标错对象，均被 CR13 检出；另 1 个“替身不收回公共执行权”在纠正套件里被纠正叠加层自己的收回掩盖，已移到 TN 套件由 TN12 检出）。
- **如实说明：** recall（API 0.1）仍不带标记，需先查 `correction.of`；标记只说明能不能当依据，要不要提、怎么提仍是将来接入的模型的判断；模型尚未接入；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：43aaa12 被拒绝的推测也能读到（correction-local.0 → correction-local.1，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** f8bcfe7 交付后用户选择 `rejected_readable`（被拒绝的推测也能读到）。父提交 `f8bcfe7f3166c86cdc42b5bcee24c067f1d98b54`（[评论7062312439](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7062312439)已闭环，不重推／重发）。
- **实现：** [纠正叠加层](services/memory-api/RPC_LOCAL_CORRECTION.md)升级为 correction-local.1，只新增 `correction.rejected { record_id|null, limit≤20 }`。返回 `{ rejected:[{ record_id, version, standing:'negated', rejected_at, memory }] }`，其中 `memory` 由未改动的 `pi16_private.document` 组装（与 recall 同格式，`lifecycle_state:'rejected'`），最近拒绝的在前。授权与 `correction.of` 相同（`correctable`：`correct` 加 `read`）。角色新增 scopes 只读（RLS 限本人）和 document 执行权，没有新的写权限。被拒绝的记忆缺少修订、scope、元数据或拒绝记录时报 INTEGRITY_ERROR。客户端把每条记录包成 knowledge.get 回复，交给未改动的 0.1 校验器检查，并核对标记、状态、id、版本、顺序和“只问一条”。
- **准确验证：** CR01–CR12 **12/0／11003.548472ms**（新增 CR12，CR09／CR10 加入新请求的拒绝和边界检查）；KP01–KP05 **5/0／2298.403947ms**。均 exit 0、清理确认、网络拒绝 0。变异 CR **71/71**（新增 18 个），KP 27/28（与此前相同的等价变异）。只有这两个套件加载纠正叠加层，其他套件未重跑。
- **如实说明：** recall、按意思找、合适时想起仍然不返回被拒绝的推测，要专门调用；本人的审阅 Client 仍可刻意重新保存同样内容（原有规则未改）；单次回复上限 1 MiB，超出时返回 UNAVAILABLE；模型尚未接入；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：f8bcfe7 清理旧的“一并清除”（五个叠加层，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** cee47b1 交付后用户选择 `cleanup_old_erase`（清理旧的“一并清除”）。父提交 `cee47b1d1aafab946ad5433314437c2633501f46`（[评论7061842297](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7061842297)已闭环，不重推／重发）。
- **实现：** tension／moment／meaning／timely／correction 五个叠加层去掉墓碑化时的清除函数和触发器（`forget_tensions`、`forget_moments`（含删除前触发器）、`forget_meaning`、`forget_timely`、`erase_corrections`）、`ON DELETE CASCADE`／`SET NULL` 外键（改为普通外键：被引用的记忆删不掉）、各角色对这些表的 DELETE 权限，以及纠正的独立清除角色 `pi1_memory_rpc_correction_eraser_v1`。接口、回复格式、版本号不变（这些路径在接口上本来就走不到）。
- **旧测试改为“什么都不删”：** TN09／MO08／MN07／TM08／CR08 在管理员事务里逐条墓碑化相关记忆（问题两边与回答、经历与回应、有数字的记忆、日期与静默的依据、被否定的／否定的／撤回的话），表内容逐行不变；删除被引用的记忆被外键拒绝；角色无 DELETE／TRUNCATE，清除函数与触发器不存在；随后回滚。边界测试去掉已不存在的函数。
- **准确验证：** TN01–TN12 **12/0／8829.131411ms**；MO01–MO11 **11/0／6037.437151ms**；MN01–MN10 **10/0／6539.142852ms**；TM01–TM10 **10/0／7151.397369ms**；CR01–CR11 **11/0／8040.427269ms**；KP01–KP05 **5/0／2264.67215ms**。均 exit 0、清理确认、网络拒绝 0。变异 TN 33/33、MO 22/22、MN 37/38、TM 52/53、CR 53/53、KP 27/28，未检出的都是此前记录的等价变异。旧的“清除没生效”变异换成“清除回来了”变异：注入清除触发器、去掉链接、恢复级联／置空、角色恢复删除权限、恢复清除角色，全部检出。第一轮 TM 的“日期恢复级联”未检出（那条记忆同时有静默，静默的外键先拒绝了删除），已在 TM08 加一条只有日期的记忆，复跑全套后检出。只有这六个套件加载这些叠加层；其他套件未受影响，未重跑。
- **如实说明：** 底层核心的墓碑化机制本身还在（未开放，装上守护后被拒绝）；管理员维护时仍能清掉可重建的数字和日期（守护 KP03 本就不守护它们）；超级用户仍能改表结构；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：cee47b1 各处都带上“你否定过”（meaning-local.1／timely-local.1，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** a7d592f 交付后用户选择 `mark_everywhere`。父提交 `a7d592f24d8e9a9443159210ca4461673facc2c7`（[评论7061416307](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7061416307)已闭环，不重推／重发）。
- **实现：** 共用 SQL 函数 `standing(o,rid)`：meaning 叠加层定义替身（一律 basis，此时不可能有否定），纠正叠加层原地替换为真实判断（有仍生效的否定即 negated），保留 meaning／timely 角色的执行权；meaning.search 每条结果、timely.candidates 每个候选带 `standing`；两边回复校验只接受 basis／negated。标记不需要 `correct` 授权（藏起来会让被否定的记忆被当作依据）。
- **准确验证：** CR01–CR11 **11/0／8923.159773ms**，变异 51/51；MN01–MN10 **10/0／7046.227187ms**，变异 37/38（1 个与此前相同的等价变异）；TM01–TM10 **10/0／8094.887322ms**，变异 49/50（1 个与此前相同的等价变异）；KP01–KP05 **5/0／2387.923495ms**（守护加载全部叠加层）。均 exit 0、清理确认、网络拒绝 0。TC／E／其他套件未受影响，未重跑。
- **如实说明：** recall（API 0.1）尚不带标记，需调用方查 `correction.of`；“问一句”和“你的反应”不返回记忆列表，未改；模型尚未接入；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：a7d592f 本地“什么都不删”守护（keep-local.0，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** a2bcb64 交付后问到是否另设“彻底抹掉”（误存密码等），用户选择“不要，什么都不删”。父提交 `a2bcb64272bb92d7aa4af30698d2e5cdf0f057c6`（[评论7061181005](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7061181005)已闭环，不重推／重发）。
- **实现：** [keep-local.0 守护](services/memory-api/RPC_LOCAL_KEEP.md)（[keep-fixture.sql](services/memory-api/sql/keep-fixture.sql)、[keep-sql-fixtures.mjs](services/memory-api/keep-sql-fixtures.mjs)、[keep-sql.test.mjs](services/memory-api/keep-sql.test.mjs)）：11 张表上的只拒绝触发器（记忆、逐版原话、来源／时间信息、审阅决定、修改原因、问题、经历与反应、“别提了”、纠正）；可重建的数字／日期／回执不守护。各叠加层的“一并清除”触发器保留但走不到。verify-sql 白名单加一项；Companion §4.5 第 9 条与相关文档改为“已决定不提供”。
- **准确验证：** KP01–KP05 **5/0／2480.163812ms**，exit 0，清理确认，网络拒绝 0；变异 28 个检出 27 个（1 个等价：墓碑化拦截从修改前改到修改后，同样回滚）。其他套件不加载守护，未重跑。
- **如实说明：** 误存的密码也会一直保留（可否定，不再作依据）；超级用户仍能拆掉触发器（托管时是平台运营者，靠备份与审计）；“删不掉”不等于“有备份”；公开给他人使用前需另行决定各地法律规定的删除权；合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：a2bcb64 本地“你纠正过它”（correction-local.0，API 0.1 之外）（下方仅述原时点）

- **委托／基线：** 用户在 2896e4e 检查点之后明确方向：“忘了”本身也是记忆；记忆不能删除，只能被后来的记忆纠正，纠正过程也是记忆；被否定的部分只是不再作为判断依据，且不是禁忌（可主动提起、被问可说）。父提交 `2896e4eaa4e0cb5d9cc56170fcac74e04fe4b3ac`（[评论7060831423](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7060831423)已闭环，不重推／重发）。是否另设“彻底抹掉”用户尚未回答，本单元不实现。
- **实现：** 新增 [correction-local.0 叠加层](services/memory-api/RPC_LOCAL_CORRECTION.md)（[correction-fixture.sql](services/memory-api/sql/correction-fixture.sql)、[correction-request.mjs](services/memory-api/correction-request.mjs)、[correction-rpc-backend.mjs](services/memory-api/correction-rpc-backend.mjs)、[correction-rpc-sql.test.mjs](services/memory-api/correction-rpc-sql.test.mjs)）；verify-sql 白名单加一项；[Companion §4.5](docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#memory-is-experience) 第 7 条改正、新增第 9 条，§4.6 第 1 条改正；meaning／moment／tension／timely／recall 文档中“忘记”改称“彻底抹掉”。
- **底线：** 否定不改记忆、不删不藏，角色对纠正表无删除权；只有你在被否定版本之后说的 `user_stated` 原话能否定，需授权 `correct`（话与记忆两侧都要）；否定绑定版本；只有你更晚的话能撤回；依据的话被你拒绝则否定不再生效；被拒绝的 AI 推测也作为经过显示；`correction.of` 给出能否作依据与全部经过。
- **准确验证：** Node v22.22.3；CR01–CR10 **10/0／7576.880314ms**，exit 0，清理确认，网络拒绝 0。43 个变异检出 43 个。其他套件不加载本叠加层，未重跑。
- **如实说明：** recall／意思／合适时想起返回的记忆本身不带否定标记，需由调用方先查 `correction.of`；识别“忘了”指哪条记忆是模型的工作，未接入；被拒绝推测的内容仍不能经 recall 读出；旧测试标题仍写 “forget truly forgets”（实为彻底抹掉，未改未重跑）；授权为合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：2896e4e 本地“合适的时候主动想起”（timely-local.0，API 0.1 之外）（下方“当前／下一步”仅述原时点）

- **委托／基线：** 用户在 8ffc768 检查点 `after_semantic_recall` 选择“合适的时候主动想起”（未选真正忘记／保存时自动记下意思／先聊聊）。父提交 `8ffc768b4a357724819703c4e6efac1f90d7ef73`（[评论7060255122](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7060255122)已闭环，不重推／重发）。
- **实现：** 新增 [timely-local.0 叠加层](services/memory-api/RPC_LOCAL_TIMELY.md)（[timely-cues.mjs](services/memory-api/timely-cues.mjs) 设备端读日期／列节日、[timely-fixture.sql](services/memory-api/sql/timely-fixture.sql)、[timely-request.mjs](services/memory-api/timely-request.mjs)、[timely-rpc-backend.mjs](services/memory-api/timely-rpc-backend.mjs)、[timely-rpc-sql.test.mjs](services/memory-api/timely-rpc-sql.test.mjs)）；verify-sql 白名单加一项。
- **底线：** 只对能想起且授权 `timely`（默认无人拥有）的记忆；日期必须是当前文字里你说过的字、绑定版本、不悄悄替换；“别提了”只认你的原话，静默中不给候选，只有你在之后说的话能解除，改授权不会让静默失效；回复只给事实（线索、最近 3 次经历），不许带“该不该说”；忘记时日期和相关静默一并清除，静默依据的话被忘记时静默照旧。没有频率上限、提前天数、相关度阈值。
- **准确验证：** Node v22.22.3；TM01–TM10 **10/0／7776.558825ms**，exit 0，清理确认，网络拒绝 0；TC01–TC04 **4/0／78.506432ms**。47 个变异检出 46 个（剩下的 `eligible_ignores_recallable` 在现有写入路径下为等价变异，见文档）。其他套件不加载本叠加层，未重跑。
- **如实说明：** 没有接入模型、没有定时调用，不会自己开口；农历节日只到 2030 年；读日期只认列出的说法；小模型会漏（“春节快到了”没找到对的）；TM08 忘记为回滚替身；授权为合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：8ffc768 本地“按意思找经历”（meaning-local.0，API 0.1 之外）（下方“当前／下一步”仅述原时点）

- **委托／基线：** 用户在 c3fd9ed 检查点 `after_relax_rules` 选择“按意思找经历”（未选合适时主动想起／真正忘记／先聊聊），随后在成本说明 `semantic_cost` 中选择本机模型 `local_model`（未选先打通管道／托管接口／先聊聊）。父提交 `c3fd9eda00da52e2c2976b14cbc0031dc855138b`（[评论7059742086](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7059742086)已闭环，不重推／重发）。
- **实现：** 新增 [services/meaning-embedder](services/meaning-embedder/README.md)（`bge-small-zh-v1.5` int8 ONNX，24 MB 不进 git；`onnxruntime-node` 1.31.1，固定哈希下载与校验）与 [meaning-local.0 叠加层](services/memory-api/RPC_LOCAL_MEANING.md)（[meaning-fixture.sql](services/memory-api/sql/meaning-fixture.sql)、[meaning-request.mjs](services/memory-api/meaning-request.mjs)、[meaning-rpc-backend.mjs](services/memory-api/meaning-rpc-backend.mjs)、[meaning-rpc-sql.test.mjs](services/memory-api/meaning-rpc-sql.test.mjs)）；verify-sql 白名单加一项。
- **底线：** 请求只有数字、表里没有文字列；只对你能想起的记忆、并需新授权动作 `meaning`（默认无人拥有）；被拒绝即找不到；数字绑定当前版本、不同模型不混比；数据库自己检查个数／单位长度／格式；墓碑或删除时同一事务清除数字；回复里不许带数字、必须有序。只给分数，不判断相关。
- **准确验证：** Node v22.22.3；MN01–MN10 **10/0／6619.36714ms**，exit 0，清理确认，网络拒绝 0；E01–E06 **6/0／591.325683ms**，网络尝试 0。33 个变异检出 32 个（剩下的 `search_ignores_owner` 为等价变异，见文档）。其他套件不加载本叠加层，未重跑。
- **开发中发现：** `onnxruntime-node` 默认写入设备 ID 并约一分钟后尝试连接 `mobile.events.data.microsoft.com`（实测，无记忆文字）；现由 [no-telemetry.mjs](services/meaning-embedder/no-telemetry.mjs) 强制关闭，E06 防回归。512 个数字的数组超过共用 JSON 解码器的 128 项上限，改为固定 6 位小数的文本。
- **如实说明：** 新依赖 `onnxruntime-node`（约 307 MB）超出“九个锁定包”约定；模型取自第三方 npm 重新打包（固定哈希，未与官方文件比对）；小模型会漏（“身体”没找到医院复查）；逐条比较，按一个人的量设计（本地无 pgvector）；MN07 忘记为回滚替身；授权为合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：c3fd9ed 放宽“问一句”的分寸规则（tension-local.0 → tension-local.1，API 0.1 之外）（下方“当前／下一步”仅述原时点）

- **委托／基线：** 用户在 d36e548 检查点 `after_reaction_memory` 选择“放宽‘问一句’的规矩”（未选按意思找经历／合适时主动想起／先聊聊）。方向见 [Companion §4.6](docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#character-and-judgment)。父提交 `d36e54807f898ca23b947a815506e72deb308e9e`（[评论7059600098](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7059600098)已闭环，不重推／重发）。
- **实现：** 修改 [tension-fixture.sql](services/memory-api/sql/tension-fixture.sql)、[tension-request.mjs](services/memory-api/tension-request.mjs)（新增只供参考的 `TENSION_SUGGESTED_DEFAULTS`，`enforced:false`）、[tension-rpc-backend.mjs](services/memory-api/tension-rpc-backend.mjs)（仅版本号／profile id）、[tension-rpc-sql.test.mjs](services/memory-api/tension-rpc-sql.test.mjs)、[RPC_LOCAL_TENSION.md](services/memory-api/RPC_LOCAL_TENSION.md)。请求／回复形状变化，故升版本为 tension-local.1。
- **放宽：** 回答过或没回之后可以再问；可同时有几个问题（不再 BUSY）；没有期限、没有 expired；“没回”作为事实由对话层记录，晚到的回答照样记下。
- **保留的底线：** 只问能想起的话并需 `ask` 授权；“别问了”永久、随时有效（已回答也可，回答保留），之后该对记忆的新问题一律 FORBIDDEN；回答必须是被问之后的 `user_stated`，只记一次；回过话后不能记成“没回”；调用方自带 `tension_id`，重发即原问题、同 id 改内容 VERSION_CONFLICT；同一对不会同时挂两个待答问题（按人串行＋部分唯一索引）；记忆本身不动；被拒绝不再显示；忘记时同事务清除。
- **准确验证：** Node v22.22.3；TN01–TN12 **12/0／7705.905856ms**，exit 0，清理确认，网络拒绝 0。31 个变异全部检出（`exchange_allows_busy` 为补测后检出）。moment 叠加层装在其上，MO 复跑 **11/0／6384.679555ms**。RC／WS／WR／D／RS 不加载，未重跑。5a4b987 的旧结果只对旧规则有效。
- **如实说明：** 放宽不等于有了判断：该不该再问由将来的模型决定，尚未接入；“别问了”按一对记忆生效，不自动扩展到同类话题；TN09 “忘记”仍是回滚替身；授权为合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：d36e548 本地“你的反应也是经历”（moment-local.0，API 0.1 之外）（下方“当前／下一步”仅述原时点）

- **委托／基线：** 用户在 b15ae36 检查点 `after_character` 选择“你的反应也是经历”（未选放宽分寸规则／按意思找经历／先聊聊）。方向见 [Companion §4.6](docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#character-and-judgment)。父提交 `b15ae368d2a3004d04f245cb548b9d2efe366c6a`（[评论7059463416](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7059463416)已闭环，不重推／重发）。
- **实现：** 新增 [moment-fixture.sql](services/memory-api/sql/moment-fixture.sql)、[moment-request.mjs](services/memory-api/moment-request.mjs)、[moment-rpc-backend.mjs](services/memory-api/moment-rpc-backend.mjs)（派生自 tension 后端，传输防护相同）、[moment-rpc-sql.test.mjs](services/memory-api/moment-rpc-sql.test.mjs)、[moment-sql-fixtures.mjs](services/memory-api/moment-sql-fixtures.mjs)、[RPC_LOCAL_MOMENT.md](services/memory-api/RPC_LOCAL_MOMENT.md)；verify-sql 白名单加一项。契约及所有已有叠加层／后端均未改动。
- **底线（仅此，无分寸规则）：** 反应只能是你在这件事之后说的 `user_stated` 原话（AI 推测、旧话不算）；伙伴原话永不进入 recall；已回过话就不能记成“没回”，两者并发由数据库串行；同 id 不同内容 VERSION_CONFLICT；只关于能想起的记忆并需 `moment` 授权（默认无人拥有）；被拒绝就不再显示；墓碑化或删除时经历连同原话在同一事务中清除。没有情绪／评价／分数字段。
- **准确验证：** Node v22.22.3；MO01–MO11 **11/0／6297.381043ms**，exit 0，清理确认，网络拒绝 0。21 个变异全部检出。白名单变更后 TN 复跑 **12/0**。WS／WR／D／RS／RC 不加载本叠加层，未重跑。
- **如实说明：** 这是 API 0.1 之外的本地接口，宿主／官方客户端不支持；理解经历、决定时机和措辞是模型的工作，未接入任何模型；“没回”由对话层记录；MO08 的“忘记”是管理员事务中执行后回滚的替身；授权是合成数据。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：b15ae36 性格与判断文档（Companion §4.6，底线写死、分寸靠相处）——仅文档，见 [评论7059463416](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7059463416)

## 已交付历史：5a4b987 本地“发现矛盾时问一句”（tension-local.0，API 0.1 之外）（下方“当前／下一步”仅述原时点）

- **委托／基线：** 用户在 687143d 检查点 `after_said_recall` 选择“发现矛盾时问一句”（未选真正忘记／先聊聊／暂停）。父提交 `687143d5f512f7068de96babe5f6b240ef30f3c7`（[评论7059045982](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7059045982)已闭环，不重推／重发）。
- **实现：** 新增 [tension-fixture.sql](services/memory-api/sql/tension-fixture.sql)、[tension-request.mjs](services/memory-api/tension-request.mjs)、[tension-rpc-backend.mjs](services/memory-api/tension-rpc-backend.mjs)（派生自 recall 后端，传输防护相同）、[tension-rpc-sql.test.mjs](services/memory-api/tension-rpc-sql.test.mjs)、[tension-sql-fixtures.mjs](services/memory-api/tension-sql-fixtures.mjs)、[RPC_LOCAL_TENSION.md](services/memory-api/RPC_LOCAL_TENSION.md)；verify-sql 白名单加一项。契约及所有已有叠加层／后端均未改动。
- **规则：** 只问能想起的话（不问 AI 推测、被拒绝的话、别人的记忆）；需要 `ask` 授权（默认无人拥有）；同一对只问一次；一次一个，没回应的 24 小时后悄悄关闭；可以“别问了”；回答必须是被问后记下的 `user_stated`，只记一次；记忆本身不动；被拒绝就不再显示；墓碑化或删除时，问题连同原文在同一事务中清除。判断“对不上”是模型的工作，不在此实现。
- **准确验证：** Node v22.22.3；TN01–TN12 **12/0／7235.913478ms**，exit 0，清理确认，网络拒绝 0。21 个变异全部检出（“默认关闭”一项为补测后检出）。白名单变更后 RC 复跑 **10/0／4732.913541ms**。WS／WR／D／RS 不加载本叠加层，未重跑。
- **如实说明：** 这是 API 0.1 之外的本地接口，宿主／官方客户端不支持；TN09 的“忘记”是在管理员事务中执行后回滚的替身（真正的忘记操作尚未开放）；授权是合成数据；24 小时窗口和“一次一个”尚不可由用户设置。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：687143d 本地“想起你说过的话”（recall 叠加层，API 0.1 之外）（下方“当前／下一步”仅述原时点）

- **委托／基线：** 用户在 911b2ee 检查点 `after_memory_principles` 选择“先打地基”（未选矛盾演示／继续聊／暂停）。方向见 [Companion §4.5](docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#memory-is-experience)。父提交 `911b2eec6f352bca41ae1de5e0713a40d36ee648`（[评论7058900989](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7058900989)已闭环，不重推／重发）。
- **实现：** 新增 [recall-fixture.sql](services/memory-api/sql/recall-fixture.sql)（只读角色、`recall` Grant 动作、`recall_dispatch`）、[recall-rpc-backend.mjs](services/memory-api/recall-rpc-backend.mjs)（派生自读取后端，传输防护相同）、[recall-rpc-sql.test.mjs](services/memory-api/recall-rpc-sql.test.mjs)、[recall-sql-fixtures.mjs](services/memory-api/recall-sql-fixtures.mjs)、[RPC_LOCAL_RECALL.md](services/memory-api/RPC_LOCAL_RECALL.md)；verify-sql 白名单加一项。契约 v0.1、读取 overlay、读取后端、`run_read`、identity SQL、写入／审阅 overlay、`fingerprint.mjs` 均未改动。
- **规则：** 可见 = active，或者 candidate 且依据为 `user_stated` 并有 `recall` 授权（默认无人拥有）。AI 推测、来源不明、观察所得的候选，以及被拒绝的内容都看不到；要求其他状态会返回 FORBIDDEN；默认只看 active。不改标、不激活。矛盾的说法并存，各自保留日期与情境。
- **准确验证：** Node v22.22.3；RC01–RC10 **10/0／6039.444208ms**，exit 0，清理确认，网络拒绝 0。16 个变异检出 14 个，另 2 个为等价变异（`client_valid` 已由 bind_caller 和结尾复查覆盖；游标绑定结构本来就与读取不同）。写入／审阅 overlay 未改动，WS／WR／D／RS 未重跑。
- **如实说明：** 这是 API 0.1 之外的测试叠加层，不是契约变更；recall 授权与 Client 都是合成管理员数据；匹配是标题子串匹配，不是语义检索；“发现矛盾时问一句”“合适时机主动想起”“真正忘记”尚未实现。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：08faa7c 本地确认生效（knowledge.review：confirm / reject）（下方“当前／下一步”仅述原时点）

- **委托／基线：** 用户在 d4305f3 检查点 `after_local_write` 选择 `local_review`（未选云端准备／体验原型／暂停）；父 `d4305f332f3695534cabb11f980d212a06c52c7a`（[评论7058397057](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7058397057)闭环，不重推／重发）。
- **实现：** 扩展 [write-fixture.sql](services/memory-api/sql/write-fixture.sql)：独立审阅角色（唯一能把 candidate 变为 active／rejected）、显式 `review` Grant 动作、`review_clients` 用户审阅界面登记、服务端 `review_records` 审阅记录（兼作拒绝标记）与 `apply_review`；[write-rpc-backend.mjs](services/memory-api/write-rpc-backend.mjs) 允许 `knowledge.review` 并核对 receipt；新增 [review-rpc-sql.test.mjs](services/memory-api/review-rpc-sql.test.mjs)、[RPC_LOCAL_REVIEW.md](services/memory-api/RPC_LOCAL_REVIEW.md)；verify-sql 白名单加一项。读取 overlay／读取后端／run_read／fingerprint.mjs 未改。
- **保证：** 确认后 get/search 可见（WR01/05/06）；模型／代理 Client 不能自我确认（WR03/07）；只确认用户所见版本（WR05/06/09）；重发回放原 receipt、无 unchanged、未知即 UNAVAILABLE（WR04/10/11）；拒绝内容不被自动重提（WR02）。
- **准确验证：** Node v22.22.3；各一轮 exit0、stderr 空、清理确认：WR01–WR12 **12/0／6199.645292ms**、WS01–WS15 **15/0／4196.605221ms**（因写入 overlay／后端变更重跑）。D／RS 不加载写入部分，未重跑。审阅变异 15 个检出 14 个（未检出者为后端 receipt 二次核对，与共享契约校验器完全重叠，等价变异）；写入原 12 个变异重跑全部检出。
- **如实说明：** 确认后依据仍显示原声明值（如 user_stated），未改标 `user_confirmed`——契约要求其附 Evidence，而切片无 Evidence 表、读取拒绝非空 evidence_refs；确认事实只记在服务端未公开的 review_records。拒绝标记仅精确内容匹配。审阅 Client 登记与 review 授权为合成管理员数据，真实认定／登记／撤销流程是上线门槛。
- **保全与未做：** 不读／哈希 data/，无真实账号／密钥／数据库，无资源／费用／部署；其余六个写操作未开放；Evidence／Source 存储与读取未实现。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。

## 已交付历史：d4305f3 本地保存／纠正记忆（knowledge.propose / knowledge.revise）（下方“当前／下一步”仅述原时点）

- **委托／基线：** 用户在 69a3bc9 检查点 `next_product_direction` 选择 `local_write`（未选云端准备／体验原型／暂停）；父 `69a3bc9ce880e3ce40216ac6d73e3a4db8b41d8d`（[评论7058040788](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7058040788)闭环，不重推／重发）。
- **实现：** 新数据库 overlay [write-fixture.sql](services/memory-api/sql/write-fixture.sql)（叠加在未改动的读取 overlay 上，独立最小权限写入角色、Owner 锁、已用键＋最小 receipt、版本核对）；宿主侧 [write-rpc-backend.mjs](services/memory-api/write-rpc-backend.mjs)（默认关闭、单次发送不重试、严格回复校验、发送后未知即 UNAVAILABLE）；测试 [write-rpc-sql.test.mjs](services/memory-api/write-rpc-sql.test.mjs)。读取路径、PI-1.13、宿主、调用器、schema、依赖均未改。详见[写入说明](services/memory-api/RPC_LOCAL_WRITE.md)。
- **三项保证：** 网络问题不重复保存（WS03/05/11）；不误报“已记住”（WS05/06/15）；同时修改不悄悄覆盖（WS09/10）。
- **准确验证：** Node v22.22.3；各一轮 exit0、stderr 空、清理确认：WS01–WS15 **15/0／5135.208111ms**、D01–D20 **20/0**、RS01–RS09 **9/0**（因 verify-sql 白名单变更重跑）。12 个临时变异全部检出。其余套件未受影响，未重跑。
- **如实说明：** 保存的是候选，现有读取只显示 active，故暂不可见；纠正已生效记忆会使其回到候选（契约 revised⇒candidate），生效需尚未开放的 review。来源引用授权未实现（非空即拒绝）。桥接是测试序列化，不是 PostgREST／网络；本地事务原子性不等于可靠托管写入。
- **保全与未做：** 不读／哈希 data/，无真实账号／密钥／数据库，无资源／费用／部署；其余七个写操作未开放。
- **交付：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。
- **交付后（d4305f3 已交付，[评论7058397057](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7058397057)）：** 用户在 `after_local_write` 选择 `local_review`，见上方当前单元。

## 已交付历史：cc749d7 有界本地停机＋69a3bc9 文档检查点（下方“当前／下一步”仅述原时点）

> **原检查点：按用户"继续，你来决定下一步"，受限 HTTP 宿主的有界本地停机（drain）已实现并验证。** 纯本地逻辑；无监听、网络、账号、费用或部署。

### 原工作单元：受限 HTTP 宿主有界本地停机

- **委托／基线：** 用户在 `after_c57f33d` 选择 `continue_auto`；父 `c57f33d5c1e10bb6c3a45342031cfdab7b0debc2`（全链＋去重已交付，[评论7057852333](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7057852333)闭环，不重推／重发）。选题依据：宿主说明 §6 原列"没有优雅停机"，为任何真实宿主进程的本地前置。
- **实现：** 共享核心 [restricted-http-host.mjs](contracts/identity/restricted-http-host.mjs) 新增 `shutdownRestrictedHttpServer(server, graceMs)`；[rpc-http-host.mjs](services/memory-api/rpc-http-host.mjs) 再导出为 `shutdownReadRpcHttpServer`；新增 [rpc-http-shutdown.test.mjs](services/memory-api/rpc-http-shutdown.test.mjs)。停机后新连接／头阶段断开，未分发请求得固定可重试 503 且从不 finish，已分发工作保留原期限，grace 到期断开并报告 `unsettled_work`（不证明远端取消）。核心仍不 listen。详见[宿主说明 §5C](services/memory-api/RPC_HTTP_HOST.md)。
- **准确验证：** Node v22.22.3；各一轮 exit0、stderr 空：SD01–SD08 **8/0／613.874179ms**、RH **15/0／1109.816083ms**、RE **8/0／874.665607ms**、RS **9/0／6636.104594ms**（真实临时 PG，cleanup_confirmed）、PI-1.12 H01–H40 **40/40**（16 项控制与基线一致）。7 个临时变异全部检出。D／R／RB／C 未受影响，未重跑。
- **保全与未做：** 不读／哈希 data/，无真实账号／密钥／数据库，无资源／费用／部署；无信号处理／进程管理／多进程协调，调用方自行 listen 时须自行关闭监听器。后端仍默认关闭且仅 get/search。
- **交付与继续方式：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。后续普通开发继续自主推进。
- **交付后检查点（cc749d7 已交付，[评论7057985185](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7057985185)）：** 本地只读链路（调用器→宿主→后端→真实临时 PG、去重、停机）已覆盖宿主说明 §6 中可纯本地完成的项；宿主说明 RH04 头情形计数复核为 31 项并修正措辞。按 Master Plan §15"不用无限追加组件测试替代"，下一步分叉均需用户决定：①云端测试环境（账号／付款信息／预算，属 §12）；②开放另外九操作中的保存／纠正写入链路（§15"不自动开放"）；③可看的体验原型方向。已以选项询问，未擅自开始任一项。

## 已交付历史：c57f33d 全链读取到真实临时 PG＋合并重复请求检查（下方“当前／下一步”仅述原时点）

> **最新检查点：按用户选择 `restore_local_pg`，全链读取到真实临时 PostgreSQL 已验证，两份重复的严格 HTTP 请求检查代码已合并，旧测试重跑通过。** SQL 桥接为测试专用，不是 PostgREST；无云端、真实账号、费用或部署。

- **委托／基线：** 用户在 `next_direction` 选择 `restore_local_pg`；父 `1e850968675874602814d6d5383d9bc919d97be6`（E2E 组合已交付，[评论7057587652](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7057587652)闭环，不重推／重发），固定分支与原 PR7 Draft 不变。
- **依赖：** 仅在 contracts/postgres 按原 lock `npm ci --include=dev --ignore-scripts --no-audit --no-fund`（@embedded-postgres/linux-x64 17.11.0-beta.19、pg 8.23.1 及其锁定传递依赖），exit0，manifest／lock 指纹不变；未执行厂商安装脚本，node_modules 不进 Git。
- **实现：** 新增 [rpc-http-sql.test.mjs](services/memory-api/rpc-http-sql.test.mjs)（RS01–RS09）、共享核心 [restricted-http-host.mjs](contracts/identity/restricted-http-host.mjs)、测试桥接 [http-client-bridge-fixture.mjs](services/memory-api/http-client-bridge-fixture.mjs)；rpc-http-host.mjs 与旧 http-read-server.mjs 改为薄 wrapper（各自 policy／默认值／绑定不变），RE 测试改引共享桥接，verify-sql.mjs 加固定白名单参数，verify_pi112.mjs 输入 26→27 且变异锚点改指核心（未覆盖历史报告）。详见[宿主说明 §5B](services/memory-api/RPC_HTTP_HOST.md)。
- **准确验证：** Node v22.22.3、PG 170011（TCP 空、fsync／sync on）；各一轮 exit0、stderr 空：RS01–RS09 **9/0／6721.295542ms**、D01–D20 **20/0／14236.638012ms**（均 cleanup_confirmed）、RH01–RH15 **15/0／1090.256468ms**、RE01–RE08 **8/0／921.571347ms**、PI-1.12 H01–H40 **40/40**＋16 项控制全检出（与改动前基线逐项一致）。临时变异：首字节分发、去 in-flight 计数、去 Host 绑定均被检出（后者促成新增 RS09）。后端／调用器源码未改，未重跑 R／RB／C。
- **保全与未做：** 不读／哈希 data/，无真实 Supabase／Cloudflare 账号、Auth/JWT/密钥或业务数据库，无资源／费用／部署；SQL fixture 不进 Supabase／迁移。不证明 PostgREST／gateway JWT、真实 fetch 线上字节、TLS、托管身份／当前授权／恢复；后端仍默认关闭且仅 get/search。
- **交付与继续方式：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。后续普通开发继续自主推进。

## 已交付历史：1e85096 读取链路本地端到端组合（下方“当前／下一步”仅述原时点）

> **最新检查点：按用户持续委托自主推进普通开发，调用器→受限 HTTP 宿主→RPC 后端的本地端到端组合已验证。** 新增一个组合测试，三段既有源码均未修改；桥接为测试专用内存序列化，不是真实网络、TLS 或部署。

- **委托／基线：** 依用户持续委托自主推进普通开发；父 `dc6780446a8e6ea615475f38b4e65f632d2a10d8`（受限宿主已交付，[评论7057537686](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7057537686)闭环，不重推／重发），固定分支与原 PR7 Draft 不变。
- **实现：** 仅新增 [rpc-http-e2e.test.mjs](services/memory-api/rpc-http-e2e.test.mjs)，并更新[宿主说明 §5A](services/memory-api/RPC_HTTP_HOST.md)／模块 README／本检查点，共四路径。官方 `createMemoryApiClient` 的 fetchImpl 换为测试专用桥接（标准 Request 规范化→HTTP/1.1 字节→内存 Duplex→宿主→字节解析回 Response）；附加 fetch 元数据只是模拟，不是 undici 实际输出抓取。
- **准确验证：** Node v22.22.3，`node --check` exit0；正式一轮 RE01–RE08 **8/0／874.514638ms**，exit0、cancelled／skipped／todo 0、stderr 空，网络 tripwire 断言 0。覆盖 get/search 全链成功、调用器头集合通过严格宿主、坏签名／九操作／disabled 的已关联错误、宿主 BUSY／工作期限的未关联错误不重试、调用器期限断开→后端本地 abort→`unconfirmed`、authority 不一致固定 400、>1,000,000-byte 响应、无效输入不出调用器。开发首跑即 8/8；4 个 /tmp 临时变异均使套件失败（非正式）。client／host／backend 指纹未变，未重跑其各自套件。
- **保全与未做：** 无安装／lock 变化、data/ 读取、真实账号／数据库／密钥、资源或部署；不证明真实 fetch 线上字节、TLS、代理、托管身份／当前授权／恢复。后端仍默认关闭且仅 get/search。
- **交付与继续方式：** 固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论；不 Ready／merge／部署。后续普通开发继续自主推进，敏感数据／凭据、费用／资源或上线才集中说明。

## 已交付历史：dc67804 RPC 读取后端受限 HTTP/1.1 宿主（下方“当前／下一步”仅述原时点）

> **最新检查点：按用户持续委托自主推进普通开发，既有 RPC 后端的受限 HTTP/1.1 宿主 factory 已实现／针对性验证完成。** 新增不自动监听的 `createReadRpcHttpServer`，把上一单元留给宿主的原始 framing／真实 EOF／接收期限／连接与 in-flight 准入落到真实 Node HTTP parser 上；后端源码不改，未部署、未接真实账号或数据库。

- **委托／基线：** 用户明确持续委托普通开发、技术判断、针对性验证与同分支 Draft 交付，不再逐步索取批准；不放弃隐私／敏感操作保护或生产发布门禁。父 `f7b5859d181051d7eac3dc6e4dff6b46e64453ac`（分块请求接入已交付，[评论7057199751](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7057199751)闭环，不重推／重发），固定 `arena/07d7ea5f-alaxee-personal-intelligence`，原 PR7 OPEN／Draft／base main。
- **实现：** 新增 [rpc-http-host.mjs](services/memory-api/rpc-http-host.mjs)／[rpc-http-host.test.mjs](services/memory-api/rpc-http-host.test.mjs)／[聚焦说明](services/memory-api/RPC_HTTP_HOST.md)，更新模块 README／本检查点，共五路径。按旧 PI-1.12 同一严格 profile 独立实现（旧 factory 绑定 raw-read／PG 且其测试需临时 PG，故不改、不重跑）：HTTP/1.1 精确路径、唯一 Host／媒体／Content-Length、任意重复头与编码／Expect／Upgrade／Cookie 等拒绝、一连接一请求、真实 end／complete／长度相等／无 trailer 才 finish；绝对 header／接收／工作／发送期限与单调时间门，连接准入含未发 header 客户端，宿主 in-flight 满为 BUSY。
- **与后端组合：** Authorization 头只在连接内存中保存到真实 EOF，接收期间不验签／取凭据／SDK；finish 带每请求 AbortSignal，工作超时／断开即本地 abort（非远端 rollback），宿主额度保持到 finish 实际结算，后端 active 额度另行保持到本地执行结算。backend 仅做冻结＋双函数形状检查，不是来源证明。
- **准确验证：** Node v22.22.3，两个新 MJS 语法 exit0；正式一轮 RH01–RH15 **15/0／1131.249024ms**，exit0、cancelled／skipped／todo 0、stderr 空。内存 Duplex 连接交给从未 listen 的 http.Server，真实 Node parser／RPC 后端／SDK／validator／ES256，仅 fetch 与宿主凭据合成；网络 tripwire after 断言尝试 0，无任何 socket／监听（tripwire 非 OS 沙箱）。开发中 14 项首轮 11/3 及后续一次失败均为测试写法问题，产品源码未因此修改；9 个临时 /tmp 变异全部被断言检出，不属正式结果。rpc-backend.mjs 指纹未变，故未重跑 R01–R21／RB01–RB14。
- **保全与未做：** 无安装／升级／manifest-lock 变化，不读／哈希 data/，不跑旧 PI-1.12 PG／client／raw／response／Miniflare／RCD／CI；无真实 Cloudflare／Supabase 账号、Auth/session／JWT/JWKS/key/Secrets、记忆或数据库访问，无资源／费用／部署。没有 listen、TLS、代理、HTTP/2、浏览器／CORS、多进程限流或优雅停机；托管身份／当前授权／恢复与生产发布仍未建立，后端仍默认关闭且仅 get/search。
- **交付与继续方式：** 当前固定分支独立 commit／普通 push、原 Draft PR7 单条新单元评论与精确 ID GET；不改 PR 正文／旧评论，不 main／force-push／Ready／merge／部署。后续有明确依赖的普通开发继续自主推进，只有真实私人数据／凭据、费用／资源、线上高风险或实质产品取舍才集中说明。

## 已交付历史：f7b5859 RPC 后端分块请求接入（下方“当前／下一步”仅述原时点）

> **最新检查点：按用户持续委托自主推进普通开发，既有 RPC 后端分块请求接入已实现／针对性验证完成。** 新增无监听的 createBody／write／finish／abort，复用原固定256KiB严格请求 collector，仅完整 finish 后进入同一个身份／凭据／一次SDK执行路径，响应仍1MiB。普通设计、修改、既有锁定依赖可用性检查、测试、复审与同分支Draft交付由Agent负责，不再逐项要求用户批准或选择安全技术细节；已消费的安装例外不延长。

- **委托／基线：** 用户最新明确持续委托普通开发需要的常规操作，不再每次索取授权；这是同一云端主线的普通仓库开发持续委托，而非放弃隐私／敏感操作保护或生产发布门禁。父 `0135ccf25d0f5eb0b2eb0d382ff2bd5a3ae07d39`，固定 `arena/07d7ea5f-alaxee-personal-intelligence`；原PR7 OPEN／Draft／base main，0135的[响应兼容交付7056948192](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7056948192)已闭环，不重推／重发。Agent已依据实际diff／结果自行复核，无需用户逐普通单元再发批准口令。
- **有界方案与实际实现：** 只改rpc-backend.mjs，新增rpc-request-stream.test.mjs／[聚焦说明](services/memory-api/RPC_REQUEST_STREAM.md)，同步模块README／本检查点，共五路径。原完整dispatch保留，提取一个私有dispatchDecoded，与createBody同步消费原decoder.finish后共用；原解码后执行体静态逐字比对仅移动／缩进，无parsed旁路／新认证回调／新操作／新调用器／新listener／宿主平台或部署。原request／decoder／validator／身份／SQL／registry／RCD／依赖／lock与原RPC测试文件不改。
- **接收与执行边界：** write立即累计限额／复制，精确256KiB可用、多1byte或坏byte即终止，finish／abort单次，坏前缀无关联也不分发；UTF8／重复键／数值词法／冻结等继承原核心。接收时不缓存Bearer／验签／取凭据，finish才接收authorization与可选signal。完整dispatch／多个finish共用同一个active计数、身份／deadline／abort／单SDK发送不重试与1MiB严格响应；超时未结算仍占容量，迟到不发布，不宣称remote rollback。collector本身不证明HTTP framing／真实EOF、不设接收timer或全进程collector额度；可信宿主须先管连接／绝对接收期限／原始头与framing，不能将手动finish当网络证明。
- **准确验证：** Node v22.22.3；两个改动MJS语法各exit0。只跑直接受执行路径提取影响的R01–R21 **21/0／1124.000125ms** 与新增RB01–RB14 **14/0／631.859369ms**，各一轮／exit0／cancelled-skipped-todo-stderr全0／signal-error=null，ID及数量核对，测试输入与六manifest前后指纹不变。实际SDK／jose／validator不替换，网络tripwire／after各断言尝试0（非OS沙箱）。覆盖跨UTF8／转义／单字节／块复用、完整JSON无finish零外发、abort／overflow／重复finish、九操作禁用／身份到期、共享容量／超时迟到／AbortSignal／交错请求凭据与真实大DTO／坏数值响应；精确命令和范围见新说明。不把0135旧成绩当本次结果，也不叠加历史套件分数。
- **保全与未做：** 本单元无安装／升级／manifest-lock变化，不读／哈希data/，不重建或上传历史证据，不跑未变化client／raw／response套件、旧runner、PG／Miniflare／RCD／CI。没有真实Cloudflare／Supabase业务账号、Auth/session／JWT/JWKS/key/Secrets／记忆或目标数据库访问，没有资源／付费／生产配置／部署。此前RCD范围事件与所有历史正文保留；原pending／sealed-unreleased、B／native／strict／允许在途窗口及生产flags false不变。
- **交付与继续方式：** 按持续委托完成当前固定分支独立commit／普通push、原Draft PR7单条新单元评论与精确ID独立GET，实际SHA以Git／新记录为准；原PR正文与旧评论不改，不main／force-push／Ready／merge／部署。后续有明确依赖的普通开发／验证／复审继续自主推进，不把每次进展变成授权问题；只有真实私人数据／凭据、费用／资源、线上高风险或实质产品取舍才集中停点说明。完整宿主framing／准入、真实身份／当前权威／连续性／恢复仍未建立；本单元非云端接通或整个PI-1／PI-2／伙伴体验验收。

## 已交付历史：0135ccf 固定 1 MiB 严格响应兼容（下方“当前／下一步”仅述原时点）

> **最新检查点：完整 1 MiB 严格响应兼容，仓库实现／直接相关合成验证完成；原固定分支 Draft 交付。** 既有 Node Memory API 调用器与 RPC 后端的响应现为 **1,048,576 bytes**，请求仍 **262,144 bytes**。共享严格核心、完整 EOF／长度、词法／结构与不重试边界保留；这是传输兼容，不是托管连通、业务当前授权或部署准入。

## 当前唯一工作单元：固定请求 256 KiB／响应 1 MiB（实现及针对性验证完成）

- **批准／基线：** `memory_api_full_response_scope → continue_recommended` 明确授权最小共享 parser 重构、两个既有响应路径、必要文档／直接相关合成测试、独立提交及同分支 Draft；父 `563cb4dc6a5b9413b5e886a623f2b116b6ca2e09`，固定 `arena/07d7ea5f-alaxee-personal-intelligence`，原 PR7 OPEN／Draft／base main。此前索引／ref 对账和 563／RCD 交付均已闭环；[原评论7055709337](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7055709337)不重发，RCD 不重跑。
- **依赖停点及有界恢复：** 初检四个必要 import 均 MODULE_NOT_FOUND，三处 node_modules 缺失，未用 stub／跳过校验或拿历史成绩替代。`memory_api_response_dependency_restore → restore_locked_dependencies` 随后仅允许三模块原 lock 的必要九包；在自有临时副本以空 npm config／隔离 HOME-cache／白名单环境执行 `npm ci --include=dev --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org --fetch-retries=0 --userconfig=… --globalconfig=… --cache=…` 三次，各 exit0。只搬入核对后的包、不覆盖证据，自有安装目录已清理；无升级、六 manifest／lock 变化、PG／Miniflare 或无关安装。确切版本／参数见[共享说明](contracts/memory-api/raw-json/README.md#5-复现与实际证据)。
- **实际改动：** 原 decode.mjs 内私有固定 profile factory 共用同一严格算法；原 `LIMITS`／`decodeRawJson`／`createRawJsonDecoder` 名称签名与 256 KiB 行为保留，新增固定 `RESPONSE_LIMITS`／`decodeResponseJson`／`createResponseJsonDecoder`，无任意调用方限额。只切换原 Node client／RPC backend 的响应 collector／cap，并修正两处 Content-Length 为无前导零的有界 1–7 位正整数，仍需 ≤cap／实际累计／完整 EOF／声明匹配。没有新增调用器、网络入口、API operation 或 HTTP 服务。
- **严格性／业务不变：** intrinsic byte profile／快照、fatal UTF-8／BOM、解码后重复键、十进制数值精度、深冻结、20000 nodes／深度32／每容器128／字符串16384 code points、终止状态／collector 清理全部保留；静态逐字比较确认原算法仅被固定 profile 包裹。两路径原 Schema／exchange、deadline／abort／一次发送不重试保持，超时不证明远端 rollback。RPC 默认关闭、active get/search 与另外九操作禁用不变；原 request adapter／validator／Schema／SQL／身份／权限／registry／RCD 源与历史报告不改。
- **实际验证：** Node v22.22.3；六个本次可执行模块 `node --check` 均 exit0。四份直接相关测试各只一轮：J01–J48 **48/0／807.511688ms**，新增 FJ01–FJ12 **12/0／654.637962ms**，C01–C18 **18/0／780.106475ms**，R01–R21 **21/0／1076.815235ms**；各 exit0／cancelled-skipped-todo-stderr 全0／signal-error=null，ID与数量精确核对，测试公开输入及六 manifest 前后指纹不变。真实 JSON／get-search DTO >1,000,000 bytes 跨旧 cap 分块通过，七位声明／无声明、精确1MiB／额外1byte、长度不符、旧cap后重复键／失真数字／坏UTF-8／尾随文档、结构预算／冻结／无EOF／取消／请求仍256KiB均覆盖。实际官方SDK／jose／validator未替换；网络tripwire预载，新response及RPC after各断言尝试0，不是OS沙箱。不与旧成绩相加。
- **未做／权限保持：** 不重跑历史完整 runner／无关绿套件、PG／Miniflare／RCD／CI，不读或哈希 data/，不重建／上传旧 ignored 证据；本单元没有真实 Cloudflare／Supabase 账号、Auth/session/JWT/JWKS/key/Secrets／业务记忆或目标数据库访问，没有资源／付款／升级／部署。新证据限本单元 ignored 前缀，依赖／原始日志不进 Git。下方历史越界读七文件的事实保留，不据本单元零 data 读取抹除。公开问询仍 MANUAL_HANDOFF_PAUSED_UNCONFIRMED，不查／补发／换渠道或派用户查帖。
- **交付／下一停点：** 本单元按原批准在当前固定分支独立 commit／普通 push，以原 Draft PR7 的一次新评论及独立精确 GET 记录实际 SHA／结果；原 PR 正文／历史评论保持，非新堆叠 PR、不 main／force-push／Ready／合并／部署。完成后等待本次 diff／证据复审，不自动扩到真实接通。真实 Access／双禁缓存 Hyperdrive／完整 ACL-RLS／旧入口排除、当前权威／连续性／恢复／长期费用仍未建立；已连接 app 不授账号权限，付款信息是停点。原 pending／sealed-unreleased、用户权限／B／native／strict／允许在途窗口与生产flags false不变；整个 PI-1／PI-2／完整十一操作／单一伙伴产品体验仍未验收。

## 已交付历史：563cb4d 本地数据库切片（以下“当前／下一步”仅述各原时点）

> 最新检查点：[标准驱动的本地数据库切片](services/memory-api/REGISTRY_CONTROL_DATABASE_LOCAL.md)首轮 RCD01–09 **9pass／0fail／0cancelled／0skipped／exit0／17039.920263ms，cleanup=true**。实际隔离 Worker／私有 DO／原日志与 SQLite，经标准 pg／pg-cloudflare／CloudflareSocket、两个原生本地 Hyperdrive binding 模型和 raw-byte loopback→Unix relay 到全新 PG17.11；不是旧 Node SQL MOCK 桥。**`LOCAL_PG_BINDING_MODEL_VERIFIED / SYNTHETIC_ACCESS / HOSTED_ADMISSION_NOT_ESTABLISHED`**：托管禁缓存／TLS／池／无隐式重放、真实人类来源与生产准入仍未建立。
>
> 保全 wrapper 曾越出模块白名单，前后各一次读取7份既有数据文件字节计算摘要；未解析／显示／修改、未把内容用于测试库或上传，但仍是超范围读取。已报告并暂停，用户选择 `registry_control_database_scope_containment → continue_recommended` 后，**仅按模块白名单静态复核／如实文档／当前分支 Draft 交付收尾，不再读 data/、不重跑绿轮，也不扩大数据权限**。详见新说明，不能称本轮完全未接触既有数据。

## 当前唯一工作单元：标准驱动／双本地 binding 到真实临时 PG（本地实现与针对性验证完成；白名单收尾／同分支 Draft 交付）

- **批准／基线：** 只读可行性复核已完成；用户明确 `registry_control_database_local_slice → continue_recommended`，仅新合成临时 PG／两个固定私有本地 binding／窄 stop-observe／真实事务 ACK 与未知不重发。父 `be5bfffb85091661a88fbfb86e4d7dec35e30019`，固定 `arena/07d7ea5f-alaxee-personal-intelligence`；be5评论7054956833已一次POST／精确GET闭环，不重复交付或重跑其RCJ。不是实际账号／资源／部署／恢复许可。
- **实际实现：** 五份独立新MJS＋新说明，并只前向补本状态／模块README／journal-entry-admission说明；原entry／Access verifier／intent／settlement／observer／SQL／Unix-only cluster helper／旧测试／十二manifest-lock／workflow不改。官方workerd包条件、原pg stream选择和实际CloudflareSocket，不复用历史强制Node-TLS probe；relay仅转发本次PG字节／受控ACK故障，不模拟SQL或充当托管Hyperdrive。仅DO有双binding，入口仍固定四个零参数能力，无prepare／reset／清槽／替代op／业务新入口。
- **事务／未知不放行：** 原pending／真实SQLite sync在一次send前；writer函数返回后还须实际COMMIT tag／关闭，transport完整也只DISPATCH_UNCONFIRMED、原行不变。原observer在Worker标准驱动上完成自己的READ COMMITTED READ ONLY／原共享锁／精确结果／COMMIT／关闭后，原settlement才另表recorded。writer实际COMMIT后合成wire ACK丢失不重发；observer自己ACK丢失留observing、跨真实runtime重建不重观。历史MATCH后实际推进行再DIFF各自保留，不合并为当前权限。超时是停止等待／best-effort退役，不是取消／回滚；原已调用dispatch后迟到一次send的语义保持。
- **准确验证：** Node22.22.3／pg8.23.1／pg-cloudflare1.4.1／PG17.11／Miniflare4.20260730.0／workerd1.20260730.1／esbuild0.28.2／jose6.2.17；五新MJS语法通过，两启动负控各expected exit1／stdout0／suite未启。只有一轮新RCD **9／0／17039.920263ms**，wrapper17155.036733ms／stdout24189bytes／SHA`28d962b480e0399c917d72155832559b1dc137797b77df65520198b603b47892`，stderr0、signal／外层error=null、cleanup=true／timeout和overflow=false。13次runtime含重建、8个新临时PG、14次原生socket连接、11个后端COMMIT tag（含2个未转发给Worker），不是可靠停用次数；open runtime／database／relay及网络拒绝／意外出站0，PG TCP空／fsync与sync on。五新执行源从绿轮不变，旧suite／CI不跑，不混加旧结果。
- **范围纠正／保全：** one-off wrapper初次误哈希全部363个tracked，其中7份资料／事实／模型登记文件被读字节两次，摘要仅存ignored本地证据、无内容落入测试或新远端输出；不读取其值来“确认无敏感信息”。发现后停止广泛读取并报告，实际按钮批准仅模块白名单收尾。原实现／SQL／测试／旧证据保持，旧说明正文完整保留；不把保全哈希作为授权，也不再读／哈希data/。无安装／升级／Python或云连接器／真实账号／凭据接口、登录／refresh／目标库请求／资源／付款／部署；公开问询继续MANUAL_HANDOFF_PAUSED_UNCONFIRMED，不查／补发／换渠道。
- **交付／下一停点：** 按已批准委托完成当前固定分支独立commit／普通push、原Draft PR7一次新评论及独立精确GET，SHA／评论以Git／GitHub为准；保留原6977bytes PR正文，不main／force-push／Ready／合并／部署。下一只读按[真实准入清单](services/memory-api/REGISTRY_CONTROL_ADMISSION.md#control-admission-acceptance)区分本地已验与托管未知，先收敛缺口／最小后续决定，不用更多本地分数代替Access全入口／唯一人类、真实双禁缓存／CA-hostname／池与无重放、完整ACL／RLS／旧入口和独立当前性／连续性／恢复／成本。Zero Trust原账号状态未知，Free首次付款信息仍停，不代开／绑卡／升级或宣称总价0。原pending／sealed-unreleased、用户权限／B／native／strict／允许在途窗口及生产flags false保持；首次session／唯一holder／refresh-publication／普通登录兼容仍分开，整个PI-1／PI-2、十一操作与伙伴／壁纸体验未验收。

## 已交付历史：be5bfff 原生日志接线（下方“当前／下一步”仅述原时点）

> 当前检查点：默认关闭控制入口已通过[实际本地隔离 Worker／私有 DO RPC／原 intent 与 settlement／SQLite 集成](services/memory-api/REGISTRY_CONTROL_JOURNAL_LOCAL.md)。最终 RCJ01–13 **13pass／0fail／0cancelled／exit0／11278.54983ms，cleanup=true**；保留先前12项2／10、13项3／10两轮失败。**`LOCAL_JOURNAL_WIRING_VERIFIED / SYNTHETIC_ACCESS_AND_MOCK_DATABASE_TRANSPORT / HOSTED_ADMISSION_NOT_ESTABLISHED`**：私有日志能力不再 MOCK，但 Access 身份／直接 ctx 仍合成，外部数据库传输／观察值仍明确 MOCK；没有 PG／Hyperdrive／真实认证或生产准入证据。
>
> 本地批准 `registry_control_source_candidate → approve_local_control_source_candidate` 及既有有界委托不扩大；原 pending／十一字段原像／同实例 lease／sealed-unreleased，用户权限及 B／native／strict／允许在途窗口保持。整个项目及 main 未部署、初始调试，误合并不回滚或当验收。真实账号／数据／凭据／资源／费用／部署／独立恢复继续未获准。

## 当前唯一工作单元：控制入口到原日志的实际本地接线（实现／针对性验证完成；同分支 Draft 交付）

- **基线／范围：** 父 `481823130af3d2f5be6b40231c0633309f73f1b7`，固定 `arena/07d7ea5f-alaxee-personal-intelligence`；开始时本地／origin／PR7 head一致、工作区clean，PR7 OPEN／Draft／base main、main核值`d9e86795448bd8e58a1a87043acf71703ef8dd9a`。按此前本地批准与“继续”，只新增六MJS／一说明并前向整合四文档，共十一条路径；测试完成后用户通过实际按钮选择“按推荐继续”完成复核／文档／Draft交付，不是新云权限。父481的RC20及交付已闭环，不重跑／重发或改原评论。
- **实际接线与资格保持：** 合成RS256／ctx进入实际隔离control Worker，固定四个零参数闭包经原生私有DO RPC调用未改intent／settlement与真实SQLite。服务端仅固定profile／singleton原生object／target envelope；另有guarded可信setup在全新原实例prepare一次，控制入口无prepare。已有empty／staged／pending的真正runtime重建不恢复分配／dispatch lease，不seed／清槽／换op。真实pending／observing sync之后才模拟外发，实际SQLite另核完整十一字段原像／序号；所有普通HTTP仍404，无生产入口／Wrangler／真实binding或connector。
- **失败／修复不抹除：** 第一轮12项2pass／10fail，诊断确认原status已被调用，返回plain DTO带own `Symbol.dispose` 被原入口精确校验拒绝。仅新可信接线加有界快照／一次dispose，保留全部业务字符串键、拒其他symbol／getter／function，不改原校验或把符号当来源证明。第二轮13项仍3／10，缓存stub的跨请求接线未推进；改为每次从固定namespace／同singleton取stub后有界诊断确认1次模拟stop，最终13／0。未记录原始RPC异常，不臆断内核根因。原RCJ01–12前17949bytes／SHA`0d51e407088fd90bbc869c8727eb9933ba83b6a6e5454b16406348257af9f6b3`始终不变；RCJ13单列快照／合成disposer反例。诊断3运行结果未持久记下、仍UNKNOWN，其owned缓存目录已退出进程后逐项核所有权清理，不计suite或偷偷重跑。
- **准确验证：** Node22.22.3及既存固定Miniflare4.20260730.0／workerd1.20260730.1／esbuild0.28.2／jose6.2.17；六新源及变化后语法检查exit0，两启动负控expected exit1／stdout0／suite未开始。完整三轮2／10／6055.37511ms、3／10／6970.305653ms、最终**13／0／11278.54983ms**；各cancelled／skipped／todo／stderr0、signal／外层error=null、cleanup=true／timeout和overflow=false，源码前后hash相同。最终wrapper11368.235785ms／stdout6547bytes／SHA`8ed6d5178ce06418e182a5cdbaf08629677d945d35ef1db5b95737c08e07df64`。26次runtime含重建，8次stop／8次observe全为模拟数据库桥接，非SQL／COMMIT／可靠停用数；open runtime／网络拒绝／意外出站及完整身份读取0。ACK故障是真实sync之后的合成外壳，tripwire非OS沙箱；不混加旧RC20／RGS等结果。
- **保全／权限：** 142个既有tracked保全项实现后全部匹配，文档阶段除三份模块文档外139个保持，原状态正文保留；原入口／身份verifier／日志／observer／SQL／bootstrap／custody／业务契约／旧测试／依赖与lock／workflow／冻结报告不改不重跑。无安装／Python／CI、云连接器或真实Cloudflare／Supabase账号／项目／配置／session／记忆／JWT／JWKS／key／Secret／日志／账单读取，无真实登录／refresh／数据库／目标请求、资源／CA／binding／Hook／ACL／付款／套餐／部署动作。app开启不扩权，已消费许可不续用；公开问询继续`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`，不查／补发／换渠道或派用户查帖。
- **Draft交付：** 固定分支独立commit／普通push，原PR7一次本单元评论并精确回读，6977bytes原正文保持；实际SHA／评论以Git／GitHub为准。不main／force-push、Ready／合并／部署。父481及更早已闭环交付不重做；测试后只做复核／文档／静态验证，不重跑未变的绿轮。
- **下一本地依赖／真实停点：** 先有界只读收敛原observer在Worker内的窄数据库传输／两能力隔离与可验证失败停点，不把模拟桥改名Hyperdrive当接通。真实全路由Access／唯一人类发起、最小caller／NOLOGIN-definer ACL／RLS／旧入口、双配置禁缓存／CA和hostname／实际事务锁／COMMIT／未知ACK／无隐式重放、独立当前头／连续性／排旧／恢复和运营成本仍须[原准入清单](services/memory-api/REGISTRY_CONTROL_ADMISSION.md#control-admission-acceptance)的具体批准／证据。Zero Trust原账号状态未知，Free首次onboarding要付款信息仍停，不代开／绑卡／升级／换平台／宣称总价0；不索token或让用户猜安全参数。初始session／唯一holder／registry refresh与publication、Hook／普通登录及完整用户授权接线分开；sealed-unreleased不发布，生产认证／停用／授权／发布／独立当前性继续false，整个PI-1／PI-2、十一操作与同一伙伴／壁纸体验未验收。

## 已交付历史：4818231入口边界及更早检查点（下方“当前／下一步”仅述原时点）

> 当前检查点：用户已明确选择 `registry_control_source_candidate → approve_local_control_source_candidate`，接受 Access＋隔离控制 Worker＋双禁缓存 Hyperdrive 作为**不同的默认关闭仓库内候选**，允许 stop／status／原 op observe 实现与针对性验证。首个有界[控制入口单元](services/memory-api/REGISTRY_CONTROL_ENTRY_LOCAL.md)已实现，RC01–20 首轮 **20pass／0fail／0cancelled／exit0／750.778993ms**、cleanup=true。**`LOCAL_ENTRY_IMPLEMENTED / SYNTHETIC_SIGNATURE_AND_MOCK_CAPABILITY_ONLY / HOSTED_ADMISSION_NOT_ESTABLISHED`**：仅合成 RS256／ctx、Request／Response 与明确 MOCK 私有能力；实际 Access／Worker／DO／PG／Hyperdrive 接线、真实人类来源与生产准入未建立，不把 e0 的旧“待决定”继续当当前状态。
>
> 本地批准不含实际账号／数据／凭据／资源／费用／部署／独立恢复许可。原 pending／完整十一字段原像／sealed-unreleased 及所有生产认证／停用／授权／发布／独立当前性 false 保持；整个项目／main 仍未部署、初始调试，误合并基线不回滚、不当验收。原用户权限／B／native／strict／允许在途窗口、单一伙伴／壁纸目标不变。

## 当前唯一工作单元：默认关闭的本地控制入口边界（实现／针对性验证完成；同分支 Draft 交付）

- **批准与有界 Plan：** 父 `e0e2b84db77d27d58ee0e671bc3f1cfcd070c38d`，固定 `arena/07d7ea5f-alaxee-personal-intelligence`；开始时本地／origin／PR7 head 一致且 clean，PR7 OPEN／Draft／base main，main 核值 `d9e86795448bd8e58a1a87043acf71703ef8dd9a`。在用户明确本地批准后核实际方法／解码器／依赖／runner，宣布只做签名＋直接上下文／同源一次性确认／固定私有接口，不制造 Hyperdrive ready 假适配器。四份新 MJS／一说明及三份文档前向整合共八路径，不扩大为真实入口或新业务服务。
- **身份事实而非来源证据：** 新 RS256 静态小型公钥集／严格 header、issuer／单 AUD／固定 UUID sub／app／时间与 service 标记负例；只产出不可变 issuedAt／expiresAt。账号／issuer／应用／人类映射是可信配置，`accountId` 非签名账号证明；额外 email／owner／role／account／groups 不赋权。请求还需直接 ctx.access.aud 与方法形状，**不调用 getIdentity() 读取完整档案**。合成 ctx／本地 key／相同描述符不能认证恶意宿主或证明真实 Access／人类发起／全路由保护；这些仍是实际准入停点。
- **实际入口与未知：** 固定 origin 下仅四 POST／同源 CSRF／512bytes 完整严格 JSON，调用者不能选择 SQL／目标／profile／op／像／principal／session／transport。只接提前同步快照的固定 profile-object-target、intent.status／dispatch 与 settlement.status／observe 窄零参数函数；不暴露 prepare／activate／enrol／login／reset／release／恢复。确认绑定同一原 staged op／验签 token 指纹／短期单调及墙钟期限，匹配即在私有 await 前消耗；并发／抛错／伪成功不重发，普通返回只 `DISPATCH_UNCONFIRMED`／原 pending。超时／abort 在私有工作后 seal 本实例、迟到不接纳；不是取消／回滚／固定结束保证，持久 pending／跨运行时防重放仍由未改原日志负责。观察只投影旧 COMMIT／当时匹配与本次观察写 ACK，status 不补认，生产 flags 恒 false。
- **准确验证：** Node22.22.3 白名单环境四份新 MJS 语法 exit0；额外参数／缺标记两启动负控各 expected exit1／stdout0／suite 未启动。唯一新完整轮 **20／0／0cancelled／0skipped／0todo／750.778993ms**、wrapper840.991773ms，stdout7194bytes／SHA `99b1f44a79056502552f795f9b19caa965c188ce7df149d926cb2c61905a7c41`，stderr0、signal／外层 error=null、cleanup=true／timeout及overflow=false，四源码前后不变。69次私有调用全为 MOCK，不是数据库或停用次数；网络／完整身份读取0，Auth／listener／DO／PG／Hyperdrive／cloud／hosted／当前性事实全 false。源码复核未改新源码，结果直接复用，不重跑旧 RGS／RGI／RS／RB／RP／RG／V 或 B／native／strict／P01–P12／恢复／CI。此前错误猜测根 verify-registry-policy 路径已定位到 custody 子目录，仅只读，没有运行失败或旧 suite。
- **保全与权限：** 137个既有模块／契约／workflow 指纹中，前向更新的两份模块文档外135个保持；两旧文档和本状态原正文保留，旧 SQL／日志／observer／custody／业务契约／测试／依赖锁／工作流／冻结报告不改。本轮无安装／Python、云连接器／真实 Cloudflare或Supabase 账号／项目／配置／session／业务记忆／JWT／JWKS／key／Secret／日志／账单读取，无真实登录／refresh／数据库／目标请求、资源／CA／binding／Hook／ACL／付款／套餐／部署或 CI 动作。app 开启不扩权，旧一次性许可不续用；公开问询继续 `MANUAL_HANDOFF_PAUSED_UNCONFIRMED`，不查／不补发／换渠道／派用户查帖。
- **交付：** 固定分支独立 commit／普通 push，原 Draft PR7 一次本单元评论并精确回读，原6977bytes正文保持；实际 SHA／评论以 Git／GitHub 为准。e0／f68／c78及更早单元已闭环，不重发／改原评论，不 main／force-push／Ready／合并／部署。
- **下一依赖与真实停点：** 本地窄能力尚未真实组装／集成原 intent／settlement，无 Worker 默认导出／Wrangler／UI／DO binding／Hyperdrive或PG connector；不把显式 MOCK 当接线。真实全路由 Access／固定账号人类映射与明确确认、窄 ACL／RLS／全部旧入口、双配置禁缓存／CA与hostname／实际事务锁／COMMIT与未知ACK／无隐式重放、独立当前头／连续性／排旧及可运营性仍须[原准入清单](services/memory-api/REGISTRY_CONTROL_ADMISSION.md#control-admission-acceptance)的另行具体范围和明确批准。Zero Trust 原账号状态未知、Free 首次 onboarding 仍要付款信息；不代开／绑卡／升级／换平台或宣称总价0。不索 token，不让用户猜安全参数。初始session来源／唯一holder／publication／新profile refresh、Hook／普通登录和完整用户授权仍分开；sealed-unreleased不发布，ban／logout／JWT≤300秒或Access期限不证明全系统固定停止上界。整个PI-1／PI-2、十一操作与伙伴／壁纸体验未验收。

## 已交付历史：e0e2b84 控制来源文档快照（以下待决定措辞仅述原时点）

> 当前检查点：已把受保护控制入口收敛为[具体来源候选、最小权限／资源清单及真实准入停点](services/memory-api/REGISTRY_CONTROL_ADMISSION.md)。**`CONTROL_SOURCE_DECISION_PENDING / DOCUMENTATION_ONLY / HOSTED_ADMISSION_NOT_ESTABLISHED`**：仅文档，不采用／实现新认证或代理，不创建真实入口。候选为现有Cloudflare账号登录→单Worker级Access→隔离控制Worker／私有意图日志→双禁缓存Hyperdrive→同一PG窄函数；Access是新的控制认证来源，Hyperdrive是新的凭据保管／上游TLS／连接池信任边界，不能以“继续”自动批准。
>
> 新核官方onboarding明确：Zero Trust **Free首次启用也要求填写付款信息**；当前原账号是否已经启用未知，不查询／代开／绑卡／升级，不宣称现可零费部署。原f68本地结算交付完整保留；原pending／十一字段原像不改，sealed-unreleased不发布，所有生产停用／授权／发布／独立当前性仍未建立。整个项目／main未部署、初始调试及原用户权限／B／native／strict／允许在途窗口、同一伙伴／壁纸目标不变。

## 当前唯一工作单元：受保护控制来源候选与真实准入清单（文档完成；来源／传输决定待明确；同分支Draft交付）

- **基线与有界范围：** 父`f68e1085b18a590ccab86e4c8a7b7370ba16ecbb`，固定`arena/07d7ea5f-alaxee-personal-intelligence`；开始时本地／origin／PR7 head一致、工作区clean，PR7 OPEN／Draft／base main，main核值`d9e86795448bd8e58a1a87043acf71703ef8dd9a`。先只读治理／产品／当前调用点与固定公开资料，在既有低风险文档维护委托内，只新增准入说明并前向整合本状态／模块README三Markdown，不编写实现／脚本／迁移或部署配置。上一只读Plan已完成，本单元不把记录候选当已采纳架构。
- **来源候选与公开依据：** 固定Cloudflare官方ref`70104effd4fc45829b2dbabf929eae4f9d44ea9b`支持单Worker全部入口保护、现有Cloudflare账号成员登录及直接`ctx.access`。成员策略不等唯一拥有者，仍需固定应用／账号与人类UUID的受保护映射；上下文不传播到binding／DO，dev身份不认证，删后重加不能按同邮箱自动接纳。新Hyperdrive资料明确显式事务连接／SET-RESET、两key事务级共享／排他锁、预期CA＋verify-full及禁缓存路径；不据公开资料证明实际session_user／COMMIT／无隐式重放／独立当前主库。只在已有两平台内给一个待决候选，不新开第三家或另造主库，原HTTPS业务主线不变。
- **资源／费用实质门槛：** 未来候选涉及1个控制Worker、1个Access应用、1个私有SQLite DO namespace、2个各限stop／observe且禁缓存的Hyperdrive配置及窄PG身份／函数／必要CA；均未创建／批准。Zero Trust若未初始化，Free也要付款信息，保持停点。Hyperdrive公开Free为100000 statements／日，非100000次完整事务；每配置最低5连接、max_size软限制须合并容量评估，不声称实际已开10连接或总价0。Workers／DO／PG／出站／运维与完整恢复成本仍未知；不绑卡、付费、改套餐或自动换平台。
- **准入和失败关闭：** 第一个未来单元仅stop／status／原op只读observe，不激活／登录／reset／release／恢复；数据面／holder无控制capability，caller只EXECUTE对应窄函数，definer最小列权限／RLS。真实身份来源、全部入口与ACL、无缓存／TLS／连接池／真实COMMIT及无重放、原pending单次派发／未知保持、独立当前头／连续性／排旧及可运营性逐项有依据才可准入；普通200／函数返回／同库UUID／池重启均不补证。新认证／TLS委托候选本身先取得明确决定，真实账号／ACL／Secret／binding／部署和元信息读取再按具体范围集中批准；不让用户猜SQL／参数或提供token。
- **验证与保留：** 仅三Markdown的结构／链接／历史保留／隐私与Git diff核对，实际结果见Git／本单元PR7评论。没有新运行通过数，不重跑／混加原RGS20／RGI17／RS17／RB15／RP16／RG12／V17或B／native／strict／P01–P12／恢复／CI；原代码／SQL／测试／依赖lock／工作流／冻结报告全部保留。官方wrapper实际追到Render partial后才引用费用／onboarding事实，不把壳页当完整依据；公开tree仅定位路径、truncated=false，非账号库存。
- **交付／权限：** 固定分支独立提交／普通push、原Draft PR7一次本单元评论并回读，6977bytes原正文保留；实际SHA／评论以Git／GitHub为准。f68／c78及更早交付已完成，不重发／改原评论。不main／force-push／Ready／合并／部署；无云连接器或Cloudflare／Supabase真实账号／项目／配置／身份session／业务记忆／JWT／JWKS／key／Secrets／日志／账单访问，无真实登录／refresh／数据库／目标请求、资源／CA／binding／Hook／ACL／付款信息／费用动作，无安装／Python／CI。公开问询继续暂停且不查询／补发／换渠道或派用户查帖，所有消费完许可不续用。
- **下一明确决定：** 是否接受Access控制认证＋Hyperdrive凭据／TLS／池委托作为**不同的仓库内受限候选**；本地实现尚未批准、未开始。若不接受／未决定就停在现有已交付链路，不继续重复同目的模拟／云目录读取，不自动切换替代平台。即使同意本地候选，也不包含真实账号／数据／凭据／资源／付款／部署、旧入口退役或独立恢复授权；未建立的初始session来源／唯一holder／发布接线和整个PI-1／PI-2仍不放行。

## 已交付历史：f68e108原操作私有结算及更早检查点（以下不扩大当前范围）

> 当前检查点：已接通[原持久pending→原op精确只读观察→私有结算事实另表保存](services/memory-api/REGISTRY_STOP_SETTLEMENT_LOCAL.md)。最终RGS01–20 **20pass／0fail／0cancelled／exit0／41509.008913ms、cleanup_confirmed=true**；保留RGS14唯一19／1、一次未成功修复仍19／1、仅修新原语后20／0的同五份见证。原意图／完整十一字段前后像与pending不改、不清槽／重发／发布；历史COMMIT、当时行匹配、独立当前性明确分开。**只是本地私有观察日志，不是生产控制认证／可靠停用或恢复服务**，生产停用／授权／发布／当前性flags恒false，`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。
>
> 用户明确整个项目／main未部署、处初始调试；保留误合并基线继续开发，不回滚、不当阶段验收。原用户鉴权／撤权、B／native／strict、允许在途窗口、同一伙伴／壁纸目标及真实数据／资源／费用边界保持。

## 当前唯一工作单元：原停用操作只读观察与私有结算事实持久化（本地实现／回归完成；同分支Draft交付）

- **基线与有界Plan：** 固定`arena/07d7ea5f-alaxee-personal-intelligence`，父`c78c580e4e4e54a228bdb97238b075b48b09d626`；本地／origin／PR7 head一致、OPEN／Draft／base main已核，main仍`d9e86795448bd8e58a1a87043acf71703ef8dd9a`。c78意图单元已完整交付，不补发／改其评论。只读核治理／产品边界／现状／原意图与observer／SQL／接线后，按registry本地目标和低风险持续委托说明“只取原pending、只读原op、另表保留事实，未知不清槽／重发或放行”的验收方向再实施；新增六MJS、一说明并前向整合本状态／模块README／候选／HANDOFF，共十一文件，不接真实控制身份。
- **实际日志与绑定：** 新默认关闭内部`registry-stop-settlement.mjs`只暴露零参数status／observe，无任意settle／reset／clear／release。只读原pending／revision2／固定profile-object-target／原UUID／完整十一字段before-after；新`registry_stop_observation_v1`保留连续观察序号（最多64）、完整原意图、observing／recorded、outcome及当时匹配。真实SQLite事务中核原行及全部历史、先INSERT observing／真实sync，再gate外一次观察；返回必须闭合绑定原profile／object／target／op／全像／本次序号及一致observer事实。再事务核完整旧历史／原行、仅本次转recorded／真实sync后，本调用才`observationWriteAcknowledged=true`。无原意图DML、sender或替代op／session／generation、凭据表／发布通路。
- **未知／历史不当当前性：** 无回执、别的op／相同revoked／高epoch、timeout／observer自己COMMIT未知或ROLLBACK tag均不证明原COMMIT／回滚；失败halt，本次observing跨实际重建仍不重观／覆盖。已recorded后只允许新的显式只读序号，不自动调用PG或重试stop。status／重建读取的writeAcknowledged恒false，不补认旧ACK；`currentRowMatchedWhenObserved`只属旧快照、未知为null，`everHistoricalCommitObserved`只述旧精确历史，后来缺receipt不能抹旧事实。生产停用／授权／发布／hosted admission／当前匹配保证／独立当前性恒false，原pending逐字段保留、bootstrap仍sealed-unreleased。
- **真实本地接线与信任限制：** 新自有PG17.11／Unix socket安装原样fixtures且安装不登记；可信合成harness显式target／登记和临时caller。实际workerd／SQLite经固定Miniflare私有桥接调用未改observer；实际READ COMMITTED READ ONLY、原精确参数／`transaction_read_only=on`、SELECT之后自己的真实COMMIT与连接关闭，才可保存本地事实。普通HTTP404，无生产writer／控制认证。ctx／host／配置／connector／echo seam仍TCB，完整恶意seam可伪造一致响应；严格形状与同库UUID／xid／receipt／SQLite不是来源认证或独立当前头，不防整库回退／删表／新目录，不是恢复。
- **缺陷与修复证据：** RGS14在真实sync后合成延迟ACK600ms、期限250ms，观察RPC卡住，未见清pending／重发或发布。前两轮另有RGS05后续revoke夹具漏推进epoch及RGS14 timeout／连带hooks：12pass／7fail／1cancelled、13／6／1；纠正可信夹具、把原RPC也纳入独立3秒反例guard后，第三轮唯一 **19／1／0／40920.016722ms**，`RGS_LATE_SYNC_INPUT_GATE_NOT_RELEASED`。仅修原语移走总race但全程timer仍在，第四轮 **19／1／40517.858789ms**，明确未修好。最终只修新原语为gate内sync直接await且无竞争／abort timer、sync后核原deadline；timer仅gate外一次observer等待、进入最后gate前撤销，五份test／fixture／launcher第三至五轮逐字不变得最终20／0。[完整五轮／指纹](services/memory-api/REGISTRY_STOP_SETTLEMENT_LOCAL.md#registry-stop-settlement-regression)保留，不猜workerd内核原因；不合作storage不能被JS强制结算，无任意seam固定完成上界。
- **实际验证／不混计：** 六新MJS语法通过，变化源单独重查；两入口负控各expected exit1／stdout0／suite未开始。新套件五独立轮，最终 **20pass／0fail／0cancelled／0skipped／0todo／exit0／41509.008913ms**，stderr0、signal／外层error=null、cleanup=true／timeout及overflow=false，源前后hash稳定；前三／四轮红与前两轮cancelled不抹除，不累计100项。最终stdout9009bytes／SHA`369f4e4e9f1d0c06600949d8d70bd3a5ee9644c5440b443cba31b5aac7b29c85`。60次合成派发／20次真实stop SQL／19次writer COMMIT／1次ROLLBACK、120次观察桥接／115条观察连接／112次实际read-only COMMIT，各自不同边界，含故障／迟到／别op反例，不称60次可靠停用或112次私有确认。97次runtime启动含重建，不是97项测试；open runtime／caller connection／网络拒绝／意外出站最终0。
- **保留与权限：** 220个保全文件和十二manifest／lock的mode／bytes／SHA不变，旧SQL／observer／intent／RS／RGI、bootstrap／RB、policy／RP、custody／V、RG／原用户业务／B／native／strict及exit2／冻结报告／工作流不改不重跑。本轮npm安装／升级0、未调用／探测／安装Python。ACK丢失／迟到在真实成功sync／COMMIT后合成，不是物理磁盘／云复制实证；tripwire非OS硬边界。原可靠停用仍须可信登记撤销真实COMMIT及精确结算，ban／logout与JWT≤300秒不证明全系统固定停用上界。
- **Draft交付边界：** 当前固定分支独立提交／普通push，原[Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)一次本单元评论交付并精确回读，6977bytes原正文保留；实际SHA／评论以Git／GitHub为准。不main／force-push、不Ready／合并／部署；无云连接器或真实项目、配置／session／记忆／业务／JWT／JWKS／key／Secret／日志／账单访问，无真实Auth／Hook／ACL／Secret／binding／资源费用／部署或CI动作，app开启不扩权。公开问询仍`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`，不改题文／复制稿、不搜索／轮询／补发／换渠道或派用户查帖，已消费许可不续用。
- **下一真实依赖停点：** 本地原意图→单次派发→只读精确观察→私有事实保存已具本轮证据；下一先只读收敛受保护控制入口的可信来源／最小权限、当前登记与凭据发布接线缺口及具体准入方案，不以更多本地通过数当上线依据。真实控制身份、初始session来源／安全交接／唯一holder、全旧入口／用户业务／发布前门、Secret生命周期、独立当前头／连续性／排除旧执行者／恢复继续开放。涉及真实账号／Hook／ACL／Secrets／部署、新数据资源费用或实质保证取舍，先给具体影响／推荐／验证／失败停点，再集中取得明确决定，不让用户猜SQL参数或找token。整个PI-1／PI-2、十一操作及伙伴／壁纸体验均未验收。

## 已交付历史：c78c580停用控制意图及更早检查点（以下不扩大当前范围）

> 当前检查点：新增[停用控制意图先落盘／单次派发／未知跨实际重建保持](services/memory-api/REGISTRY_STOP_INTENT_LOCAL.md)。实际SQLite完整原op／目标／十一字段前后像→pending／sync确认→单次合成桥接调用原停用SQL；任何未知／成功transport均不清pending、不重发／发布。最终RGI01–17 **17pass／0fail／exit0／25483.517142ms、cleanup_confirmed=true**；保留RGI05的15／1→仅修原语16／0，以及追加RGI17的16／1→仅修原语17／0。**只是本地日志与桥接，不是生产管理认证／可靠停用／可信当前主库或恢复设施**；所有生产停用／授权／发布flags恒false，`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。
>
> 用户明确整个项目／main未部署、处初始调试；保留误合并基线继续开发，不回滚、不当阶段验收。原用户鉴权／撤权、B／native／strict、允许在途窗口、同一伙伴／壁纸目标及真实数据／资源／费用边界保持。

## 当前唯一工作单元：停用控制意图先行持久化／单次派发／未知跨workerd重建保持（本地实现／回归完成；同分支Draft交付）

- **基线与有界Plan：** 固定`arena/07d7ea5f-alaxee-personal-intelligence`，父`219a8be7eb13266043cddfa54dde9423f4f3117d`，本地／origin／PR7 head一致、OPEN／Draft／base main已核，main仍`d9e86795448bd8e58a1a87043acf71703ef8dd9a`；219停用单元已经交付，本轮不补发。治理／现状／相关协议及bootstrap真实sync／重建接线只读核对后，按既定registry本地目标与低风险持续委托说明“意图／pending先落盘才单次外发，结果未知不重试，真正重建不续发”的验收方向再实施；新增六MJS、一说明并前向整合本状态／模块README／候选／HANDOFF，共十一文件，不接真实控制身份或扩大管理许可。
- **实际日志：** 新默认关闭内部`registry-stop-intent.mjs`只接显式可信ctx／配置／objectId／sender，非生产DO／HTTP／管理API。非秘密表绑定固定profile／object／target、原随机op、完整十一字段前后像与phase／revision；同步无getter快照，真实`transactionSync`中核前行、条件UPDATE及实际完整后行，真实`storage.sync`／期限确认才取得本实例单次lease。dispatch先消费lease，再持久完整原pending／sync，才在短gate外调用sender一次。status／readOriginal不认证、不补认未知ACK；成功transport／伪造success flags也仍是原pending，全false，不清槽／重发／换session／generation、激活／reset／发布。
- **跨重建与两条回归：** RGI05实际prepare事务ABORT后初稿只内存halt，行仍empty；首轮唯一红15／1／21524.247178ms，`RGI_FAILED_PREPARE_LEFT_REUSABLE_EMPTY_SLOT`。只修原语：原行仍empty时另记携带同一原op／完整原像的不可派发isolated，非空未知行不覆盖，五份test／fixture／launcher逐字不变得16／0／24061.923968ms。复查再追加RGI17：连失败标记也拒写，移除本地故障后真正重建竟可prepare新op（未出站），16／1／25324.894503ms／`RGI_EMPTY_RECREATION_ALLOCATED_REPLACEMENT_OP`。只修原语为prepare资格默认消耗、仅本构造新建表后可用；任何已有表包括empty都不恢复分配／派发资格，五份见证不变得最终17／0。原16项前26079bytes／SHA`4b3498b803074aca409b4bdd6cfcdd3891cbe8fae5380b0f7d7e584abfcfdc87`保留，[红绿与指纹详见](services/memory-api/REGISTRY_STOP_INTENT_LOCAL.md#registry-stop-intent-regressions)。没有声称写不进去的原op已持久；该分支从未外发且重建不分配替代op。
- **实际本地集成：** 新自有PG17.11／Unix socket安装未改fixtures，安装不登记；合成harness显式target／登记及临时caller，无真实认证。实际workerd／SQLite经固定`.synthetic.invalid`的Miniflare私有桥接，核完整pending／真实sync trace后调用原stop SQL／COMMIT或ROLLBACK；不是生产HTTP／PG writer。原op只读observer另行报告历史精确COMMIT与当前行差异，均不修改本日志。实际stop未COMMIT时dispose终止workerd、同SQLite新Miniflare重建保留pending；旧桥接随后COMMIT／迟到响应仍不重发或发布。不是只重新new内存对象，也不是跨库原子性／独立当前性或恢复。
- **实际验证／不混计：** 六MJS语法通过，修原语／追加test只查改变源；两入口负控各expected exit1／stdout空／suite未开始。完整新套件四独立轮为15／1、16／0、16／1、最终**17／0／25483.517142ms**，不是累计66项。各轮suites／cancelled／skipped／todo0、stderr空、signal／外层error=null、cleanup=true／timeout及overflow=false、PG170011／TCP空／fsync及sync on；各轮源前后hash不变。最终stdout8330bytes／SHA`cc282f3fa2ec2aebf928690db6c51361f68891bf90f25780dffd3c83a5074fac`。12次合成桥接出站／7次stop SQL／5次已观察COMMIT／2次ROLLBACK／1次成功COMMIT后合成丢ACK，各自不同边界；72次新runtime含故障／重建，不是72项通过。open runtime／caller connection／网络拒绝／意外出站均0。
- **保留与局限：** 十二tracked manifest／lock及旧SQL／observer／RS、bootstrap／RB、policy／RP、custody／V、RG、adapter／用户业务／RPC、B／native／strict witness和exit2、冻结报告／工作流均不改不重跑，依赖已存在，本轮安装／升级0、未调用／探测／安装Python。ACK丢失／迟到是实际成功sync／COMMIT之后合成外壳故障，SQL故障是真实本地事务，不是磁盘／断电／复制或公网证明。特权宿主删表／整库回退／旧源与恶意connector仍不防，trusted seam／Node tripwire不是OS硬边界。可靠停用仍须可信登记撤销实际COMMIT及精确结算，ban／logout不等撤销，JWT≤300秒不证明全系统固定停止界限。
- **权限与Draft交付：** 当前固定分支独立提交／push、原[Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)一次本单元评论交付并精确回读，6977bytes原正文保留；实际SHA／评论以Git／GitHub回读为准。不main／force-push、不Ready／合并／部署；无云连接器或真实项目、配置／session／记忆／业务／JWT／JWKS／key／Secrets／日志／账单访问，无真实Auth／Hook／ACL／Secret／binding／资源费用／部署或CI动作；app开启不扩权。原公开问询`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`、题文／复制稿不动，不搜索／轮询／补发／换渠道或派用户查帖，已消费一次性许可不续用。
- **下一本地优先与真实停点：** 先有界收敛“读取原持久意图→原op只读精确观察→仅私有原操作结算事实持久化”的接线及验收，不据缺回执清槽、不重发stop、不把历史COMMIT当当前性／恢复或授权，不开放凭据。真实控制认证／最小ACL、初始session来源／安全交接／唯一holder、全部旧入口／原用户业务／当前登记与发布接线、Secret生命周期、独立当前头／连续性／旧执行者排除／恢复仍开放；sealed-unreleased继续不发布。凡真实账号／Hook／ACL／Secrets／部署、新数据资源费用或实质保证取舍，先给具体影响／推荐／验证／失败停点，再集中取得明确决定。整个PI-1／PI-2、十一操作与伙伴／壁纸体验未因此验收。

## 已交付历史：219a8be停用回执及更早检查点（以下不扩大当前范围）

> 当前检查点：新增[登记停用精确回执／未知COMMIT本地观察](services/memory-api/REGISTRY_STOP_LOCAL.md)：原op＋完整十一字段前后像／xid与停用同事务；只读原操作、真正观察COMMIT后才给本地事实，不重放写入。最终RS01–17 **17pass／0fail／exit0／4136.117551ms、cleanup_confirmed=true**；保留RS16延迟提交改行的16／1→仅修SQL／测试不变17／0，再加强晚序反例。**没有生产控制认证／持久控制意图／可信当前主库或可靠停用服务**，`registryStopConfirmed/credentialsPublished/authorizationGranted/hostedAdmission`恒false；`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。
>
> 用户已明确整个项目／main未部署、处初始调试；误点合并不回滚、不当验收。原用户鉴权／撤权、B／native／strict、允许在途窗口及数据／资源／费用边界保持。

## 当前唯一工作单元：登记停用同事务精确回执／未知COMMIT有界只读观察（本地实现／回归完成；同分支Draft交付）

- **基线与有界方向：** 固定`arena/07d7ea5f-alaxee-personal-intelligence`，父`983434c609e8dc73802ff067c5b59a6be1eeee07`；本轮只读核本地／origin／PR7 head一致、OPEN／Draft／base main，main仍`d9e86795448bd8e58a1a87043acf71703ef8dd9a`。按既定registry本地目标／低风险持续委托说明“精确回执与stop同事务、未知只读原op不重试写，验证回滚／并发／丢ACK／后续变化”后实施；新增一SQL、四MJS、一说明及HANDOFF／候选／模块README／本状态，共十路径，不扩大真实管理许可。
- **SQL实际闭环：** 仅新自有PG17.11／Unix socket、原registry fixture的本地扩展；安装不登记、不启用，临时caller LOGIN由合成harness显式建立，非生产认证。stop／observe caller无原表权限或definer membership，新两表FORCE RLS／不可改历史／PUBLIC撤权，writer仅登记三列UPDATE＋回执INSERT、reader只SELECT。stop先取原`(1446972231,2)`排他事务锁再比完整十一字段前像，固定disabled／revoked／epoch+1；核真实行／回执及最终登记、双表deferred约束按原xid核COMMIT最终后像，函数返回只`STOP_APPLIED_IN_CALLER_TX`，不是COMMIT。已存在op／陈旧期望不重放写、不换generation／回绕／删历史；原Owner／Actor／Client-session／Grant／scope／purpose／destination、RLS／final check不变。
- **未知与当前差异：** 新默认关闭observer只接显式可信connect与原op／前后像；同步无getter快照、每实例单flight，一次新READ COMMITTED READ ONLY事务、原共享锁后SELECT、500ms锁／1000ms语句／50–3000ms本地deadline、≤16384bytes严格投影与原像核验，自己实际COMMIT／关闭后才给本地事实。缺回执即UNRESOLVED，即使当前行恰为revoked也不称回滚／成功；原回执存在但当前行已变，单列original commit observed／current differs，不称当前停用。故障／未知观察COMMIT／ROLLBACK tag均UNAVAILABLE并halt本实例，BUSY无新连接；迟到结果不能COMMIT／发布，不清理原未知writer、不自动重试／重开。没有持久控制意图／生产writer、独立当前头／跨进程halted；in-DB target UUID不是当前主库证明，可信connector／宿主仍TCB，不是OS硬边界。
- **缺陷→回归→修复：** 新草稿只做函数返回前整行核验；真实deferred trigger在COMMIT期间改TTL／epoch，留下从未单独持久结算的中间态精确回执。修正接线后RS16唯一红 **16／1／4353.411297ms**，`RGC_INTERMEDIATE_STOP_IMAGE_COMMITTED_WITH_EXACT_RECEIPT`。只改新SQL加原xid索引与gateway／receipt双侧提交期整行检查，四MJS逐字不变得 **17／0／4019.273071ms**；随后保留aa原反例并增加zz晚序反例，实现不变得最终17／0。SQL真正COMMIT抛40001／整事务回滚，无原回执；这是本地可信故障harness，不是普通caller攻击或已部署事故，详情与源指纹见[回归证据](services/memory-api/REGISTRY_STOP_LOCAL.md#registry-stop-commit-regression)。
- **全部实际验证：** 四MJS语法通过，两次变化test后只检查其语法；launcher多参数／缺专用标记两入口负控各expected exit1／stdout空／suite未启动，单列。完整新suite五独立轮：1／16／2783.627595ms（本地caller漏数据库CONNECT）；15／2／3958.823921ms（RS16＋RS04误把FK先拒绝TRUNCATE当trigger错误；改为精确FK及联合trigger双核，不移除约束）；16／1红；17／0首绿；最终 **17／0／4136.117551ms／exit0**。不是累计85项。每轮17发现／cancelled／skipped／todo0、stderr空、signal／外层error=null、cleanup=true／timeout／overflow=false、网络拒绝0；PG170011／TCP空／fsync及sync on。最终37条本地观察连接、open0，40次gateway UPDATE／15次receipt INSERT为包含激活／回滚的非事务尝试数，不是成功操作数。最终stdout7110bytes／SHA`22f5c933286cf5fa348a4d390bdfea84e8e50471363096aae7fd715ead26c358`；五源前后hash不变。
- **限制／不混计：** 原writer ACK丢失发生在实际成功COMMIT之后，是合成外壳故障；deferred／AFTER／div0为真实PG事务故障，非物理磁盘／复制／公网证明。RS09仅新stop与原gate锁排序／用户读取的集成；不是重跑旧RG12。十二tracked manifest／lock原字节保留，本轮无安装／升级／vendor lifecycle／Python；原SQL源／业务／RPC／policy／custody／bootstrap／RP／RB／RG／V、B／native／strict witness与exit2／冻结报告／工作流均不改不重跑。锁／xid／回执不能抵御整库旧快照或恶意特权管理员，不证明未来仍停用／全入口排除；无固定COMMIT或全系统停止上界，ban／logout仍不等登记撤销。
- **权限与Draft交付：** 当前固定分支独立提交／push，原[Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)一次评论交付并回读，6977bytes原正文保留，实际SHA／评论以GitHub为准；不Ready／合并／部署、不main／force-push。无云连接器／真实项目、配置／用户session／记忆／业务／JWT／JWKS／key／Secret／日志／账单访问，无真实Auth、Hook／ACL／Secret／binding、资源费用／部署或CI；app开启不扩权。原公开问询仍`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`，PUBLIC／复制稿不改，不搜索／轮询／补发／换渠道／派用户查帖，旧一次性许可不续用。
- **下一本地优先与真实停点：** 控制操作先行持久意图／单次派发／未知跨实际重建保持；原op／目标／前后像不丢，意图写入未知不派发，不靠只读observer代替日志。真实控制身份／最小ACL、初始session来源／安全交接／唯一holder、全旧入口／当前登记／原用户业务／发布接线、独立当前头／连续性／旧执行者排除／恢复仍开放；sealed-unreleased不直接发布。涉及真实账号／Hook／ACL／Secrets／部署、新数据资源费用或实质保证取舍，先形成具体影响／推荐／验证／失败停点再集中取得决定。整个PI-1／PI-2、十一操作及同一伙伴／壁纸世界未因此验收。

## 已交付历史：983434c首次材料日志及更早检查点（以下不扩大当前范围）

> 当前检查点：新增[首次交接材料本地日志](services/memory-api/REGISTRY_BOOTSTRAP_LOCAL.md)：加密stage→**先durable pending／真实sync，再单次合成exchange**→完整新集sealed-unreleased；未知与原op／完整初始密文跨真正workerd终止／重建保持，不用host seed。最终RB01–15 **15pass／0fail／exit0／23773.698074ms、cleanup_confirmed=true**，并保留RB15隔离ACK缺陷14／1红轮→仅修确认分支→15／0。**没有真实初始session来源认证、登录／登记控制事务、生产交接或凭据发布**，不是可用保管服务／恢复设施；`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。
>
> 用户已明确整个项目／main尚未部署、处初始调试；保留误点合并后的现状继续开发，不回滚，不以合并／本地通过数代替验收。原用户鉴权／撤权、B允许在途窗口、P01差异及数据／资源／费用边界不变。

## 当前唯一工作单元：首次registry交接材料durable-pending日志与未知保持（本地实现／回归完成；同分支Draft交付）

- **基线／有界方向：** 固定`arena/07d7ea5f-alaxee-personal-intelligence`，父`c652f8b24986ead834262e33f2fae30f46404476`；本轮核本地／远端与PR7 head一致、OPEN／Draft／base main，main仍`d9e86795448bd8e58a1a87043acf71703ef8dd9a`。沿前置只读与已说明的“初始材料加密暂存→pending先落盘→单次合成refresh，验证写失败／并发／中断／未知不盲重试”方向，继续核治理／架构／旧fixture、driver及测试接线；最初草稿不作已验证结果。持续低风险委托及registry本地许可内限定六新MJS、新说明及HANDOFF／候选／custody README／本状态，共十一文件，不扩大真实权限。
- **实际实现／信任前提：** 新`registry-bootstrap.mjs`是内部SQLite／短gate原语，不是生产DO／HTTP／RPC。`stage(refreshToken)`仅信任将来受保护内部来源输入，**不验证普通access、不登录、不证明refresh属于指定session／非OAuth或唯一holder**；测试合成普通token仍被新profile拒绝。新表`registry_bootstrap_v1`仅全新表初始化empty；加密初始refresh及随机op后事务内实际十一字段核对／sync，才stage成功。同一实例的一次易失lease在fallible work前消耗，pending完整保留初始cipher并先确认sync，才调用一次complete-bytes exchange；原语无fetch，完整EOF依赖可信seam，实际HTTP限制只在本地fixture验证。
- **未知／成功均不开放：** 结果严格JSON／新profile ES256／精确元组proof／≤300秒及signed exp剩余>30秒，整套新access＋rotated refresh条件写入并核整行／sync／最终状态后只到`sealed_unreleased`，返回值凭据发布／授权／登记COMMIT flags恒false。超时／无效结果／在途终止不清pending、不重试／换session／回退普通access；显式本地隔离保留op／cipher，迟到结果不能覆盖。每次重建都不恢复dispatch lease，连staged也不自动继续；disabled不改原staged，恢复配置仍不续发。已有表缺行不seed，损坏／绑定不符拒绝或隔离；本地快照回退／独立当前头与恢复仍不提供。
- **本轮缺陷→回归→修复：** 初版RB01–14全绿后的有界复查，发现新primitive对已isolated行直接return，前次sync ACK未知时第二次显式本地隔离仅内存读就正常返回，不能作新的持久确认；无凭据发布／重开，非已部署事故或旧custody缺陷。只追加RB15，原前24088bytes／SHA`619e1341abb84fbe9a7b694f1298d4b472121a59cbbbdbee675ff7f0b1dd65a0`保留；实际红14／1精确`ISOLATION_UNKNOWN_ACK_REPORTED_SETTLED_WITHOUT_RECONFIRMING_SYNC`。只补已isolated分支重新await sync／核同一完整行，**不UPDATE／新op／revision、不清halted、不重开或重试Auth／登记**，测试／fixture／launcher红绿逐字不变。修复与RB15同一独立提交交付，实际SHA见Git／PR7评论，[详细证据与指纹](services/memory-api/REGISTRY_BOOTSTRAP_LOCAL.md#bootstrap-isolation-ack-regression)可追溯。
- **真实验证／不混计：** 六新MJS语法通过，新增RB15／发现数后重查test／launcher，修后只重查改变的实现。入口多参数／缺runner标记两负控均expected exit1／stdout空，suite未开始，单列不计通过。新suite三轮各完整一次：初版14／0／24265.052837ms／exit0；RB15未修14／1／23741.742436ms／exit1；最终**15／0／cancelled／skipped／todo，23773.698074ms／exit0**。三轮各cleanup=true、timed_out／output_overflow=false、stderr空、network_denials／unexpected_outbound／open_runtimes均0，各22次仅合成refresh。最终TAP6720bytes／SHA`a22b63c546e279b759beab22500d3abff6b969170e9fc472f394279f297a0af5`；六执行源hash保存于新说明，运行前后不变。旧RP16／RG12／V17／B／native／strict及exit2／G／H／D／R／N／P01–P12／恢复／CI不重跑、不累计。
- **证据的限制：** 实际本地workerd／SQLite、12种三阶段SQL ABORT／AFTER FAIL／nonce与envelope改写，pending前sync／12并发拒绝／完整新集重建、超时／迟到／实际进程终止及已有表缺行均已验证；不是托管权威。RB12／15的sync故障是**真实sync成功之后测试外壳丢ACK**，不是真实磁盘／云复制失败；Node网络tripwire非OS沙箱，AEAD／本地计数不防恶意宿主／旧库回退。receipt不是当前登记／native或可靠停用确认，可靠停用仍须可信登记真正COMMIT且精确结算可确认，无固定全系统停止或提交耗时上界。
- **依赖与保留：** 本轮准备阶段按原custody lock `npm ci --include=dev --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org --fetch-retries=0`恢复34包／3秒／exit0；空私有npm配置／白名单环境／cache清理确认，四pins及八份manifest／lock不变，原9份自有生成证据逐字保全恢复，不是升级／供应商审计。旧policy／storage／custody／fixtures／driver／launcher／V01–17、registry-policy／RP及runner、SQL／Hook／RPC／adapter／strict witness与exit2／B／native／冻结报告／工作流不改；只新增独立本地外壳，不添加部署配置或旧runtime引用，不调用／安装Python。
- **权限／Draft交付：** 同一固定分支独立提交／push，原[Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)追加一次交付评论并回读、6977bytes原正文保留；实际SHA／评论以GitHub回读为准，不Ready／合并／部署、不直接main／force-push。无新公共源码／Supabase连接器或真实项目、配置／用户session／记忆／业务／JWT／JWKS／key／Secrets／日志／账单读取，无真实Auth登录／刷新、账号／Hook／ACL／Secret／资源／binding／费用／部署或CI动作；app开启不扩大授权。公开问询仍`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`，原PUBLIC／复制稿不改，不搜索／轮询／补发／换渠道、不派用户查帖，旧目录／Auth-health／两次CI／单次问询许可不续用。
- **下一步／真实停点：** 下一本地优先收敛可信登记操作**同事务精确回执／COMMIT未知结算有界对账**，保持只在精确COMMIT可确认才可靠停用。真实控制认证／最小ACL、初始session来源与安全交接／唯一holder排除、Secret生命周期、所有旧入口／当前登记与原用户业务／发布接线、独立当前头／连续性／旧执行者排除／恢复仍未完成；sealed-unreleased不准直接发布或恢复。凡涉及真实账号／Hook／ACL／Secrets／部署、新数据资源费用或实质保证取舍，形成具体影响／验证／失败停点再集中取得决定，无须用户现在猜SQL／安全参数或找token。整个PI-1／PI-2、十一操作、单一伙伴／壁纸世界未因此验收。

## 前置协议与密码学primitive检查点（c652f8b；以下历史及有效边界保留）

> 当前检查点：已收敛[可信登记停用／初次交接协议及失败停点](services/memory-api/REGISTRY_GATEWAY_HANDOFF.md)，并新增新profile的独立本地密码学primitive与RP01–16，**16pass／0fail／exit0／292.443393ms、cleanup_confirmed=true**。只是纯内存合成签名／AEAD，**没有实现管理／交接／恢复API、新DO或真实接线**。旧实现与RG／V回归逐字保留，`LOCAL_SYNTHETIC_ONLY`／`REGISTRY_AUTHORITY_LOCAL_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。
>
> **用户最新纠正：整个项目（包括main）尚未部署、仍初始调试；保留现状继续正常开发，不整批回滚。** PR6系误点合并，不是技术验收／发布许可；下方历史对合并授权／阶段的表述不能覆盖本纠正。后续按具体缺陷→回归→修复提交追溯，不保证没有未知bug，不把合并或更多局部通过数当整体可靠。

## 当前唯一工作单元：可信停用／初次交接协议与新profile密码学primitive（本地限定完成；原Draft PR7独立交付）

- **有界范围／基线：** 当前固定分支`arena/07d7ea5f-alaxee-personal-intelligence`，父SHA`1069dd7e344cf267c28cab9c5c84484c7e726faf`、PR7 OPEN／Draft／base main；main最后核`d9e86795448bd8e58a1a87043acf71703ef8dd9a`。持续低风险委托及既定registry-authority本地许可内，先复核治理／现状／架构及registry SQL／RG06–12／旧custody和V13–17／adapter，限定协议、新primitive／测试／launcher及候选说明／custody README／本状态共七路径。初稿不冒称已验证；不实施生产控制／enrol／reset／恢复API或新存储schema。
- **协议实际收敛：** 只有可信登记事务真正COMMIT且精确结果可确认才可报可靠停用；读先持共享锁则writer等待其结算，无固定停止时限。未知COMMIT保留op与预期前后像，不自动重试／重开／换元组或清pending；同事务操作回执／权威对账通道当前没有。初次普通session不能当新网关token，旧DO只会从已active合法旧集refresh，新空存储isolated/version0；首次提升前专用受保护交接及durable pending、结果未知跨进程保持与旧持有者排除尚未实现，不能用host seed／先refresh再seed绕过。实际激活／停用／Secret权限仍需具体方案与相应明确批准。
- **本轮真实代码／不变项：** 新`credential-custody/registry-policy.mjs`固定registry profile／project_registry及独立binding，显式参数、静态公钥ES256／严格JSON及精确proof／任何client_id或旧proof拒绝、≤300秒，先验签再AES-GCM整套密封、AAD version／exp／绑定，输入在await前快照。只返回密码学事实或私人历史解封结果，没有授权／持久化／发布／网络／环境发现；RP16明确观察合法旧版本可重放，不冒称独立当前头／恢复。旧policy工具复用但源不改，旧DO／schema／storage／fixture／adapter／SQL／Hook／RPC、B／native／strict witness和exit2／所有旧测试／工作流／冻结报告不改，新模块未被旧runtime引用。新profile存储／sync／30秒余量／原业务与登记接线仍未做。
- **实际验证／失败与依赖：** Node22.22.3已核，三新MJS语法检查通过；新受限`verify-registry-policy.mjs`完整仅一次RP01–16，**16pass／0fail／cancelled／skipped／todo、exit0／292.443393ms**，stderr空、network_attempts=0，cleanup_confirmed=true／timed_out与output_overflow=false。首次全绿是新primitive测试，不是本轮产品缺陷红绿或bootstrap修复。两项入口控制均预期exit1／stdout空／suite未开始，单列不计通过数。只按原custody lock `npm ci --omit=dev --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org --fetch-retries=0`恢复jose6.2.17一包，dev依赖未装，空私有npm配置／白名单环境／临时cache清理确认，四包八manifest／lock逐字不变。只读错误路径`services/memory-api/identity/package.json`后按tracked核实际`contracts/identity`；交付guard误把gh放入测试env-i而CLI本地exit4、未取PR结果，改普通gh环境／仅解析器受限后PR7／6977bytes正文hash及workflow disabled_manually／runs2核对通过，原连接未改、无凭据显式读取／输出或账号动作；两者非产品红轮。未变RG12／10205.620053ms和V17／29406.91114ms等只复用原证据，G／V／RG／H／D／R／N／P01–P12／B／strict／恢复／CI均未重跑，不累计不同suite。
- **缺陷与开发可追溯：** [有界索引](services/memory-api/REGISTRY_GATEWAY_HANDOFF.md#registry-defect-lineage)对应V13→9b6aff8（main d9及分支均含），V14／15→522e862、V16／17→a762307（分支含，main d9未含），以及1069独立SQL候选和仍开放bootstrap／控制回执／独立恢复依赖。原V01–V13前19714bytes／SHA-256`e87e9c68153e06aa0fb5741e5c70a6118554c29c52aa193784cc5aa14a42d353`在现测试中完整保留，V14–17不改；未整批回滚、改写历史或重复完成旧修复。
- **交付／权限：** 同一固定分支独立提交／推送，原[Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)评论交付且6977bytes原正文保留，实际SHA／评论以GitHub回读为准；不Ready／合并／部署、不直接main／force-push。无新增公开源／vendor讨论／连接器或真实项目、配置／session／记忆／业务／JWT／JWKS／key／Secrets／日志／账单读取，无真实Auth／PostgREST／HTTP／DO runtime／SQLite运行、账号／binding／Hook／ACL／资源／费用或CI动作。公开问询`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`和原PUBLIC／复制稿不动，不搜索／轮询／补发／换渠道、不派用户继续核对；已消费目录／Auth-health／两次CI／单次发帖许可不续用。
- **下一步／真实停点：** 在同一目标内优先收口首次普通服务session→新proof的专用本地durable-pending交接与未知保持，不把新primitive当可用保管服务；真实控制认证／最小ACL／回执对账、Secret生命周期、全部旧入口／并行持有者排除、独立当前头与恢复仍未建立。任何真实账号／Hook／ACL／Secret／部署／新数据资源费用或实质保证取舍，集中给具体影响／验证／失败停点再取决定，当前无需用户猜参数／找token。原用户授权、B在途窗口、共享根≠独立根P01保持；整个PI-1／PI-2、十一操作与伙伴世界未因此验收。

## 前置registry-authority SQL候选检查点（1069dd7；历史与有效证据保留）

> 当前检查点：用户明确同意**不同于原B**的[可信登记网关独立本地候选](services/memory-api/REGISTRY_GATEWAY_CANDIDATE.md#registry-authority-decision)。新profile以本项目登记决定仅服务端持有的网关bearer访问／可靠停用，不再承诺平台服务账号封禁／登出同步撤销；用户原鉴权／撤权不放宽。独立SQL／Hook／前后gate已在新临时PG17.11验证，最终RG01–RG12 **12pass／0fail，exit0，10205.620053ms**；原B／native／strict witness／custody／旧断言逐字不动。**`LOCAL_SYNTHETIC_ONLY`／`REGISTRY_AUTHORITY_LOCAL_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`**，默认关闭、未接真实服务、未部署；公开问询的`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`继续有效。

## 当前唯一工作单元：可信登记决定网关权限的独立本地候选（本地实现／验证完成；当前分支独立Draft交付）

- **明确决定／有界Plan：** 用户在获知“只在平台封禁／登出服务账号不等于本项目停用”、可信管理入口未上线、无全系统固定停止上界及其余签发／交接／恢复门槛后，选择`gateway_registry_authority_local_candidate=approve_registry_authority_local_candidate`，skipped=false／customResponse=null。仅本地设计、实现与必要验证，保留用户原身份／权限／撤销、原B和旧断言，无真实接入／数据／凭据访问、部署、新云资源或付费。重读治理／现状／架构和相关SQL／harness／证据；核当前固定分支`arena/07d7ea5f-alaxee-personal-intelligence`、clean父SHA`e34f7804a70be897ae0da8fc82c0d8f7f7ff3365`、远端PR7 OPEN／Draft／base main，先形成五路径有界Plan再Act，不借单句“继续”放宽其他权限。
- **实际实现／分离：** 新`sql/registry-gateway-fixture.sql`、`registry-gateway.test.mjs`、`verify-registry-gateway.mjs`及`REGISTRY_GATEWAY_CANDIDATE.md`，只另补本状态。新`supabase-auth-registry-read.v1-local-candidate`／`pi1_rgw_*_v1`、闭合`pi1_registry_gateway` proof和字面量project_registry；不安装原managed／native／B fixture，无auth或native投影schema。空登记／列默认disabled／isolated，受限Hook／executor只读、runtime无控制表读取／DML或旧ungated入口权限；没有生产登记／管理／reset／恢复API。复用原受限网关role只为调用未改的业务get/search，不是独立签发根或两候选可直接共存证明；旧adapter与custody未接新profile，不能把新proof当旧能力。
- **可靠停用与不变项：** 新登记独立锁`(1446972231,2)`，共享取锁后读当前登记并持到COMMIT，写入排他取锁并强制epoch推进、禁止本地退回／DELETE／TRUNCATE。撤销先COMMIT则等待RPC拒绝／Hook不提升；读取先持锁则撤销必须等其真正结算，只有撤销实际COMMIT后才能说登记停用生效，无固定等待上界。JWT仍≤300秒／TTL60–300默认300、任何顶层client_id不提升／gate拒绝；入口及业务后重新核期限。未知登记COMMIT不能报告停用成功或自动恢复，具体可信交接／对账尚未实现。原用户Owner／Actor／Client／session／Grant／scope／purpose／destination／RLS与末尾复核保留；新语义不允许用网关主体冒充用户。
- **实际验证／保留失败：** 原lock恢复生成依赖：PG15包、identity1包、adapter2包；直接测试入口控制最初因缺ajv而未到预期guard，组合命令在suite前停止，未产生产品红轮。只按原contract-validator lock补6包后原guard通过，未删DTO／Schema校验；八份manifest／lock逐字不改，禁lifecycle／audit／fund、空私有npm配置／白名单环境／cache清理确认，无升级。语法检查通过；初版完整12／0／exit0／10398.08391ms，审查后仅加强RG06的匹配新epoch、独立state／有效窗口反例，再完整一次**最终12pass／0fail／cancelled／skipped／todo，exit0／10205.620053ms**，不相加为24。两轮PG170011／TCP空／fsync与sync on，hook_connections／network_denials=0，cleanup_confirmed=true／timed_out与output_overflow=false。额外参数／缺runner标记两项入口控制均预期exit1、stdout空、PG未启动，不计安全通过数。
- **证据的准确范围：** RG07／08实际观察两种登记锁排序、事务COMMIT／ROLLBACK与游标跨连接可见性；RG09业务锁等待中的用户session／Client／Grant撤销仍按原码拒绝；RG10末尾到期拒绝回滚；RG11明确观察最后检查后到期仍可COMMIT的允许窗口，不是严格直到COMMIT当前性或完成时限证明。完整三表binding基线[4,0,0]保留、authenticator行数为0。Hook事件及SET LOCAL claims均合成，无JWT签发／验签、真实Auth／PostgREST／HTTP／云端权威证据；本地tripwire不是OS沙箱，登记／AEAD／version不是物理复制、全损坏／恶意宿主或独立当前性／恢复证明。
- **交付／权限：** 同一固定分支独立提交／推送，以原[Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)评论交付，保留6977bytes原正文；精确新SHA／评论以GitHub回读为准。原B／native模型、strict witness及exit2、custody／policy／测试、旧SQL／Hook／RPC／adapter、PI-1.4–1.6／依赖lock／工作流／冻结报告均不改，旧G／V／H／D／R／N／P01–P12／恢复／CI不跑。只读确认原workflow仍disabled_manually，无第三次CI。无新增公共源／vendor讨论／账号／连接器／真实项目或配置／session／业务记忆／凭据／JWT／JWKS／Secrets／日志／账单访问，真实签发刷新／Hook启用／资源／费用／部署／CI触发0；不Ready／合并。原PUBLIC题文／复制稿与暂停记录不动，不查询／补发／换渠道，不要求用户继续核对。
- **下一步／真实停点：** 在此新保证下先只读收敛可信登记停用／初次交接的最小协议与验收，不把本地SQL当已上线管理入口，不让用户猜SQL或安全参数。仍缺真实签发与普通登录兼容性／最小ACL／新profile严格验签和保管接线／Secret生命周期／真实PostgREST事务，以及独立当前头／旧执行者排除／恢复等；共享根仍不等于原P01。涉及真实账号／Hook／ACL／Secret／部署、新数据资源费用或进一步保证取舍，集中形成具体方案再取相应明确许可。原B的完整native／有效策略／最后检查来源仍未获得，不靠本新候选通过数追认；整个PI-1／PI-2、十一操作与伙伴世界均未因此验收。

## 前置公开问询暂停检查点（e34f780；历史记录，暂停仍有效）

> 当前检查点：用户反馈 **“无法确认”** 是否已有原讨论，已按约定[暂停手动发布](services/memory-api/MANAGED_GATEWAY_CAPABILITY_QUESTION.md#manual-capability-question-paused)，当前状态 **`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`**。无需用户继续核对／补发／处理账号权限；原题文与公开复制稿保留但不构成当前发布许可。尚无用户讨论URL／发布回读／平台答复，原`BLOCKED_BY_GITHUB_INTEGRATION`／`CREATION_NOT_VERIFIED`保持，不推定原帖不存在／未发布。Agent不搜索／轮询／补发或换渠道，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。**

## 当前唯一工作单元：原通用能力问题的手动交接收口（用户无法确认原帖，手动发布已暂停）

- **最新反馈／有界收口：** 用户仅回复“无法确认”，按前置“无法确认就先不发”的停点暂停这次公开询问路线，不再要求用户承担查帖／支持／控制台事项；不能据此推断其已经／尚未发布，也不扩大Agent查询或重发权限。本轮父提交`7873eadaa42954f5d18665d45e9883d09e3702fe`，Git clean、PR7 OPEN／Draft／base main已核；持续低风险委托仅覆盖更新本状态及原问询记录两Markdown、有限静态核对和同分支Draft交付。公开复制稿／原PUBLIC题文／实现／测试／依赖／工作流不改，无运行测试、新数据／账号／项目或vendor讨论API访问、创建／重试／轮询、费用／资源／部署／CI。下方手动选择和准备结果保留为前置记录，不是当前继续发布许可。

- **明确选择／边界：** 用户在知悉账号身份公开、自动代发受拒、不保证得到答复后，选择`native_capability_manual_handoff=manual_check_and_publish_once`，skipped=false／customResponse=null。只由用户在自己的浏览器核对原题名：已有则交回链接，不新建；确认没有才在原supabase/supabase Discussions→Questions手动发一次；不确定就先不发。不是Agent再次创建／搜索／查询账号／换渠道或轮询的许可，不向用户转交SQL／安全参数，不附项目资料、配置、日志、截图或凭据。
- **真实Git基线／有界Plan：** 同一固定分支`arena/07d7ea5f-alaxee-personal-intelligence`，远端与PR7仍为`a7623076dcac705b7fa5875a8cf3dd4d0948607e`／OPEN／Draft／base main。本地恢复现场最初为d9e8679指针＋五份已交付文件修改，缺当前分支remote-tracking；首个只读show-ref因该ref不存在exit128，随后仅fetch当前分支三提交历史。五文件逐字／摘要、整个暂存tree与原a762307完全相符后，安全快进本地指针并只跟踪同名远端；五文件不变、worktree恢复clean，无重复修复提交／推送。本单元从a762307形成三Markdown有界Plan后Act，不改变产品／阶段／架构或旧安全保证。
- **实际复制交付：** 新`MANAGED_GATEWAY_CAPABILITY_QUESTION_PUBLIC.md`只提供通用官方仓库讨论入口和分开的标题／正文代码块；本记录追加用户选择／未确认状态，原问题PUBLIC标记仍唯一题文依据，PROJECT_STATE只前向补检查点。标题85bytes，正文3597bytes／SHA-256 `a4a0cf31e4ff1faa060917614944f08b47f3c639e99d7524d2fd407970d092c6`，title+NUL+body SHA-256 `6d341f3995eea647e9640e2a2ed6786e655eba4e841589936f8c23a3abb5ea0b`与原批准稿完全相同；复制稿3963bytes／SHA-256 `8da2d0a9b4802e4a1fb1c9da4545d5a101750ee31145dec2d194531394ab7373`，没有内部记录或仓库／PR链接进入复制块。
- **实际核对／失败保留：** Node22.22.3只用于本地字节／Git检查，无安装／升级。首次提取多带标记分隔LF，86／3598bytes断言exit1；原问题9778bytes／SHA-256 `49d22518049826fe38940fcbca6f597c6e619e12e677aa852afeb6bc385ba273`未变，修正提取边界后原85／3597bytes及原两个SHA精确前置核对通过，未放宽断言或改题文。运行测试0、不重跑／累计V17／G／H／D／R／N／P01–P12／strict witness及exit2／B研究／恢复或CI；交付仅做三Markdown有限结构／链接／历史保留／UTF-8／LF／0644／增量隐私／Git核验，不用更多局部分数补权威来源。
- **不变项／Draft交付：** 原custody／policy／SQL／Hook／RPC／适配器／native模型／PI-1.4–1.6／依赖lock／工作流／冻结报告均不改。没有本单元新增公开源码、vendor讨论API／账号／连接器或真实项目、配置／用户session／业务或记忆／JWT／JWKS／key／Secrets／日志／账单访问，无真实Auth／业务HTTP／端点探测／资源／binding／Hook启用／费用／部署／CI／自动发帖／重试／跟帖／轮询；已消费目录／Auth-health／CI／原自动发帖许可不续用。当前分支独立提交／推送，以原Draft PR7评论交付并保留6977bytes原正文，精确新SHA／评论以GitHub回读为准，不新建分支、不Ready／合并／部署。
- **下一步／真正停点：** 当前不再等待或要求用户完成查帖／发布，也不自动查询／补发／换渠道；保留未知记录、原稿和已交付代码。只有具体可核验的能力依据或另行明确范围的新方案出现后，才可按相应边界提出后续动作；不把暂停当已获平台答复／能力否定，不靠更多同类模拟替代来源。原B允许窗口、登记generation／epoch锁、原业务、≤300秒／30秒、custody pending未知不回退／不重试、独立根P01差异及独立当前头／旧执行者排除／恢复门槛保持；真实接入、十一操作／整个PI-1／PI-2及伙伴世界均未因此验收。仅本次公开询问路线暂停，不删除记忆／封账号或取消既有低风险仓库委托。

## 前置pending写入检查点（a762307，Draft PR7；已交付，原正文完整保留）

> 当前检查点：前置完成写入保护已由`522e8628d94e40c3733817268d47da16c6e180e4`交付至[Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)，OPEN／Draft／base main／同一固定分支。本轮继续修复[刷新发出前pending写入未核保留密文](services/memory-api/credential-custody/README.md#pending-stored-set-check)：V16／V17先实际15pass／2fail，补同步事务内完整基行核对后17／0，新两项刷新发出均0、原加密集完整隔离并跨重建保留。不是native来源或托管准入；**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变**，不重试前次公开问询。

## 当前唯一工作单元：刷新发出前pending转换的整行／旧完整加密集后置条件（本地修复完成；原Draft PR7追加独立提交）

- **基线／计划／授权：** 当前固定分支`arena/07d7ea5f-alaxee-personal-intelligence`，父提交`522e8628d94e40c3733817268d47da16c6e180e4`，工作区原clean、远端HEAD一致、PR7 OPEN／Draft／base main；PR6 MERGED／main基线`d9e86795448bd8e58a1a87043acf71703ef8dd9a`保持。重读治理／架构／阶段／custody及真实Git／PR，依旧在低风险持续委托内先形成五路径有界Plan，再Act；不延长目录／Auth-health／两次CI／一次公开问询的已消费许可，不向用户转交安全参数判断。
- **实际反例与区别：** 原pending UPDATE只核RETURNING version／op、sync后只比元数据，未核旧nonce／envelope。仅追加52行V16／V17，原V01–V15前23150bytes／SHA-256 `c7977c823d4e51a5de47083e23fa7c2d8b39dae50d1d43e3ad152ff11c2d0c3a`逐字保留；本地可信宿主装成功AFTER UPDATE故障，分别改一个nonce／envelope字符。旧代码确实向合成transport发出旧refresh，当时读得的完整pending行已损坏；合成503后同一损坏行／op／基础版本跨真正runtime重建保持、没有重试，两个诊断分支最后显式fail。这里没有JWT发布／服务实际轮换证据，更不是发现真实项目损坏或普通用户可装触发器；与前置完成写入反例分开。
- **实际修复与拒绝语义：** 原短gate内以storage.transactionSync包原pending条件UPDATE／完整RETURNING消费及version／op断言，随后另SELECT实际唯一基行，slot／schema_version／state／version／binding／expires_at／nonce／envelope／op_id／reason必须逐项等于预期pending及保留的旧整套密文。同步不符就回滚该转换与触发器副作用，原错误处理再将原active完整集锁存isolated／credential_rejected；不发新／旧凭据，refresh发出0、重试0，后续取得和实际runtime终止／重建均拒绝。原sync仍在事务之后、dispatch之前，callback无新await／Auth I/O；真实不确定外部结果的既有pending保持不清、不回退，此次不是自助恢复。完成事务与整行保护逐字不动，300秒／30秒／client_id／AEAD／AAD／版本上限与登记epoch／B窗口不变。
- **实际验证：** 新测试及实现node --check通过，未改的原受限launcher红绿各完整一次：先**V01–V17：15pass／2fail／exit1／27627.317315ms**，精确失败`CUSTODY_REFRESH_DISPATCHED_WITH_MISMATCHED_PERSISTED_NONCE`／`CUSTODY_REFRESH_DISPATCHED_WITH_MISMATCHED_PERSISTED_ENVELOPE`；只补pending同步事务／完整后置条件后**17pass／0fail／cancelled／skipped／todo，exit0／29406.91114ms**。两轮各自cleanup_confirmed=true、timed_out=false、network_denials／unexpected_outbound／open_runtimes=0；红轮31次、绿轮29次合成refresh，新两项从各1降到各0，不合计轮次／其他suite或称真实Auth次数。复用已装jose6.2.17／Miniflare4.20260730.0／workerd1.20260730.1／esbuild0.28.2和Node22.22.3，无安装／升级／lifecycle／audit／lock变更；文档交付不再跑runtime。
- **范围／交付：** 仅custody.mjs、追加custody.test.mjs、README、候选§6.16与本状态五路径；policy／schema／fixture／driver／launcher、SQL／Hook／RPC／适配器、strict witness与exit2、B／native模型、PI-1.4–1.6／其他suite、依赖lock／工作流／冻结报告不改，G／H／D／R／N／P01–P12／恢复／CI不跑。原工作流fresh读为disabled_manually，未启用／dispatch。当前分支独立提交／推送，以原Draft PR7新评论交付并保留正文（6977bytes／SHA-256 `b23512a95489472ee36a51bcc29b87656d71f118a5acd94b80cd54c7606e0698`）；实际SHA／评论以GitHub回读为准，不新建／切换分支、不Ready／合并／部署。
- **边界／下一停点：** 无新公开抓取、真实项目或连接器操作、真实配置／用户session／记忆／业务／凭据／JWT／JWKS／key／Secrets／日志／账单读取、Auth／PostgREST／业务HTTP／端点探测、云资源／binding／Hook启用／费用／CI或公开问询重试。这里只证明指定本地故障下事务内逻辑回滚／刷新前门槛，不证明物理磁盘／复制、全损坏或恶意宿主防护、独立当前性／反回滚／恢复；旧sync及真实准入停点保持。仍缺完整native资格／有效策略／真实最后检查权威来源、可信初次交接／最小ACL／Secret生命周期及独立当前头／旧执行者排除／恢复；不靠更多同类通过数替代这些证据，不要求用户现在猜配置／开Hook／找token，真实接入关闭、十一操作／整个PI-1／PI-2与伙伴世界均未因此验收。

## 前置完成写入检查点（522e862，Draft PR7；已交付，完整完成事务保护保持）

> 当前检查点：原[PR6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)已按用户明确要求合并至main，合并提交`d9e86795448bd8e58a1a87043acf71703ef8dd9a`；用户通过Continue进入新固定分支`arena/07d7ea5f-alaxee-personal-intelligence`。本轮已修复[凭据完成写入只核元数据、漏核实际整套密文](services/memory-api/credential-custody/README.md#completion-stored-set-check)：V14／V15先实际13pass／2fail，补事务内整行后置条件后15／0。仅本地候选边界，不是修复native来源或托管准入；公开问询未证实发布成功且不重试，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变**。

## 当前唯一工作单元：刷新完成事务的实际基行／整套密文后置条件（本地修复完成；当前分支独立Draft交付）

- **基线／授权：** 当前固定分支`arena/07d7ea5f-alaxee-personal-intelligence`从main合并提交`d9e86795448bd8e58a1a87043acf71703ef8dd9a`开始，preflight clean／当前分支无PR，远端PR6已MERGED，不沿用旧分支／OPEN-Draft状态。用户持续委托覆盖公开／本地低风险开发与必要回归；不续用已消费的目录／Auth-health／两次CI或一次问询许可。先只读治理／现状／custody代码与旧结果，发现transactionSync仅核完成UPDATE的RETURNING version、后续只比元数据，未核实际nonce／envelope；自主形成五路径限定Plan后实施，不让用户判断SQL细节。
- **实际反例：** 只追加V14（nonce）／V15（envelope），原custody.test.mjs前19714bytes／V01–V13逐字保留，SHA-256 `e87e9c68153e06aa0fb5741e5c70a6118554c29c52aa193784cc5aa14a42d353`。可信本地测试宿主安装AFTER UPDATE故障，语句成功且state/version/binding/exp等元数据不变，却改写新密文的一个字符。旧实现实际返回新JWT，持久新集不能解封，真正终止／重建runtime后才隔离；两个诊断分支均显式fail，不是跨重启继续发布的V13反例，也非发现真实项目损坏／外部用户可安装触发器。
- **实际修复：** 仅在原storage.transactionSync callback内、UPDATE／完整RETURNING消费之后另SELECT实际基行，唯一行的slot／schema_version／state／version／binding／expires_at／nonce／envelope／op_id／reason逐项等于本次新集预期才可退出事务。不符同步抛错回滚完成更新及触发器副作用，原pending／op／基础version（本反例为1）／binding／旧完整加密集精确保持；不发新JWT、不回退旧access、不重复refresh。原activated→sync→发布前检查顺序、短gate内无Auth I/O／新await、300秒／client_id／加密／AAD／schema／版本上限等不动；读回不冒称物理复制／全损坏防护／恶意宿主安全或native权威来源。
- **实际验证：** 新测试及实现node --check通过。先仅追加测试、未改实现，原launcher完整一次为**13pass／2fail／exit1／25174.178965ms**，精确失败`CUSTODY_COMPLETION_PUBLISHED_WITH_MISMATCHED_PERSISTED_NONCE`／`CUSTODY_COMPLETION_PUBLISHED_WITH_MISMATCHED_PERSISTED_ENVELOPE`；只补事务内整行核后完整一次为**V01–V15：15pass／0fail／cancelled／skipped／todo，exit0／25779.60188ms**。两轮均cleanup_confirmed=true／timed_out=false／network_denials=0／unexpected_outbound=0／open_runtimes=0，各29次合成refresh，不累计轮次／其他套件，不是29项安全通过或真实Auth。新checkout依赖缺失，仅原lock npm ci禁scripts／audit／fund恢复34包，空私有npm配置／cache清理确认、原manifest／lock逐字不变，无升级；误读不存在的custody/.gitignore后改读父／根规则、未重试错误路径。
- **范围／交付：** 只改custody.mjs、追加custody.test.mjs、其README、候选§6.15与本状态五路径；policy／storage／fixture／driver／launcher、旧SQL／Hook／RPC／适配器／strict witness与exit2／B／native模型／PI-1.4–1.6／其他套件／依赖lock／工作流／冻结报告不改；G／H／D／R／N／P01–P12／恢复／CI不跑，未因文档再跑已通过V。无真实Auth／JWT／PostgREST／业务HTTP／项目或连接器操作、真实配置／用户session／记忆／业务／凭据／Secrets／日志／账单读取、云资源／binding／Hook／费用／部署／问询重试／Ready／合并。当前分支独立提交／推送并新建Draft PR→main，基线为已合并PR6而非未合并父PR；实际SHA／PR以GitHub回读为准，不改旧PR6正文或评论充作新交付。
- **下一停点：** 此局部修复不能补完整native资格／有效策略／实际最后检查来源、真实初次交接／最小ACL／Secret生命周期、独立当前头／旧执行者排除／恢复等未建立证据。原B仅本地不同保证、登记锁／generation／epoch与原业务、300秒、custody pending不等于全局撤销、共享根不等于独立根P01等边界保持。无须用户现在猜配置／开Hook或找token；保持真实接入关闭，十一操作／整个PI-1／PI-2与伙伴世界均未因此验收。

## 前置单次公开问询尝试检查点（21df39c，PR6合并前历史；权限拒绝／未证实成功保持）

> 当前检查点：用户已明确批准[一次原题文公开能力询问](services/memory-api/MANAGED_GATEWAY_CAPABILITY_QUESTION.md#capability-question-dispatch-record)，但唯一一次创建调用被GitHub拒绝：**`Resource not accessible by integration`／exit1，未返回讨论ID／URL，`BLOCKED_BY_GITHUB_INTEGRATION`／`CREATION_NOT_VERIFIED`**。没有可验证的发帖成功，不能说已发出／等待平台答复；未重试、换渠道、自动轮询或扩大项目权限。当前阻塞是Arena GitHub集成的对方仓库发布权限，不是用户需猜技术参数，亦非平台native能力答案；要恢复代发须先处理GitHub连接／授权并确认原帖，重连不保证第三方仓库权限。真实接入仍关闭，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变**。

## 当前唯一工作单元：已批准的单次公开能力询问发布尝试（已记录权限拒绝；未证实发布成功）

- **批准／范围：** `native_capability_public_question_once=approve_public_question_once`，skipped=false／customResponse=null；原批准基线d05d05d，题文仅PUBLIC区间：标题85bytes、正文3597bytes，正文SHA-256 `a4a0cf31e4ff1faa060917614944f08b47f3c639e99d7524d2fd407970d092c6`，title+NUL+body SHA-256 `6d341f3995eea647e9640e2a2ed6786e655eba4e841589936f8c23a3abb5ea0b`。不附本仓库／项目／用户session／配置实值／凭据／数据；单次讨论与创建回读，不含自动跟帖／编辑／关闭／换渠道／工单／费用。没有再次向用户索要相同技术内容批准。
- **实际执行／保留失败：** 先持久记单次发送意图并fsync，再仅一次gh api graphql createDiscussion至已核supabase/supabase Questions；gh exit1、原错`Resource not accessible by integration`，未取得讨论ID／URL，未有成功题文回读。随后仅一次有界只读确认最近最多10条公开讨论元信息，实际10条无完全同标题；不证明未创建／不存在，不取其他正文或账号私人资料。创建尝试1／自动重试0／换渠道0／确认读1；本次尝试已结束，不自动重发。该拒绝不证明用户GitHub账号无资格，不是目标项目403／Auth失败／平台不支持的答案，也不承诺重连解决第三方仓库权限。
- **本地交付／验证：** 只改询问记录、本状态、native说明§8.4与候选§6.14尾注四Markdown；原PUBLIC题文逐字保留／指纹核、错误与未知状态可见，做限定结构／链接／历史保持／凭据形状／diff／Git交付核验。运行测试0／新公开源码0／连接器或项目调用0／目标请求0／新CI0，不重跑／累计原native14组／B六时序／strict witness与exit2／其他旧套件；原代码／SQL／Hook／RPC／custody／适配器／依赖lock／工作流／冻结报告全部不改，无安装。
- **下一真实边界／权限：** 当前无法以该集成完成代发；若要继续须先在Arena处理GitHub连接／授权（可重新连接，但不保证获得对方仓库权限），之后先确认未知原帖与动作范围，不自动再发或改用新账号／token／渠道。不索取密码／PAT／OAuth／2FA，不要求用户改数据库／安全参数或另找管理员；草稿保留，不把可选手动发布当成已派用户任务。没有已核平台答复／完整native来源／有效策略／实际最后检查证明；无真实配置／用户session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单、登录／刷新／端点探测、资源／binding／Hook／费用／部署／CI／Ready／合并。原B／登记／业务／≤300秒／custody／P01／恢复门槛和消费完的旧许可不变；固定Arena分支以`d05d05d57ff2a57baa990470814801bfa8a9d47f`为父独立提交／推送、原Draft PR6评论交付／正文保留，最终SHA以Git与交付评论为准，真实服务／PI-1／PI-2仍未验收。

## 前置窄化来源与未发送草稿检查点（d05d05d，历史；其后一次批准／发帖权限拒绝见上）

> 当前检查点：[公开Settings／工具目录安全来源收口](services/memory-api/MANAGED_GATEWAY_NATIVE_EVIDENCE.md#native-capability-gap)已完成；仍没有已证明可用的完整native／有效策略与最后检查窄通道，不再用同类模拟／重复核对冒充接入进展。已准备[一次不含项目资料的公开能力询问](services/memory-api/MANAGED_GATEWAY_CAPABILITY_QUESTION.md)，**DRAFT_NOT_SENT、尚未对外发布**。通过用户GitHub账号发帖会公开账号身份，须单独决定；不要求用户猜安全参数，真实项目／Hook仍关闭，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变**。

## 当前唯一工作单元：当前窄化来源收口与一次公开能力询问草稿（文档完成；新公开沟通待明确同意）

- **范围／新证据：** 以f7ce994为父沿持续委托只读核现状／公开Settings处理器／工具目录；Act仅新MANAGED_GATEWAY_CAPABILITY_QUESTION.md并前向补native说明§8、候选§6.14／本状态四Markdown。新固定Auth settings.go一文件3593bytes，size／Git blob SHA-1／SHA-256内存核，响应不含完整Timebox／Inactivity／AllowLowAAL／SinglePerUser／Tags或有效策略版本／native回执；旧公开model／token-service／配置／Hook／PG／PostgREST／getUser不重抓。一次list_connector_tools(supabase)仅schema发现、enabled，get_auth_config无fields／select，**项目工具调用0**；不把目录发现说成真实项目读取或续用旧许可。
- **技术结论／下一必须决定：** 已核getUser、Settings与工具schema仍不足以提出已证完整最后检查接入，不证明所有托管能力不可能；B只放宽检查后在途窗口，不产生权威来源。Agent不写假就绪适配器、不取全量配置／token、不提权／开Hook碰运气或继续堆同类通过数。已只读核官方主仓库Discussions／Questions可用，准备一次通用能力／安全字段投影询问，不含本仓库、项目ref／host／组织／用户session／配置实值／凭据或数据，不是漏洞声称。**发布尚未授权**：会以已连接GitHub账号公开发帖，账号可见；交付后只集中问这一项新对外沟通许可（至多一帖及回读），不自动跟帖／回复／改渠道／开支持工单。不批准／跳过就留草稿；任何答复仍只是后续核验线索、不自动准入或授权项目操作。
- **验证／失败可见性：** 四文档做结构／链接／单源指纹／草稿标题正文区间与无项目资料／历史完整保持／凭据形状／diff与Git交付核验，运行测试0；原native14组／B六时序／strict witness及exit2／G／V／H／D／R／P01–P12／恢复／CI不跑不累计。公开查重首个search缺issue/PR限定HTTP422，显式分开后只得非本问题schema-drift issue／PR0，不作完整性证明；旧固定issue-template目录HTTP404未重试，改读公开元信息／分类，错误保留非运行安全失败／通过。未发布新问询／issue／discussion；原代码／SQL／Hook／RPC／custody／适配器／依赖lock／工作流／冻结报告不改，无安装／PG／Auth／JWT／PostgREST／HTTP。
- **权限／交付：** 仅一次连接器工具目录发现，无项目工具／目标配置／用户session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单访问，无登录／刷新／端点探测、支持联系／工单、云资源／binding／Hook／账号／费用／部署／CI／Ready／合并。六显示声明与Hook「未配置」不动，目录／Auth-health／两次CI许可仍消费完；原登记／业务／≤300秒／custody隔离／P01／独立恢复边界保留。父提交`f7ce9949211b8b41f4aadcab6894b8200bcbf469`，同一固定Arena分支独立提交／推送、原Draft PR6评论交付／正文109547bytes保留，最终SHA以Git与交付评论为准；真实服务、整个PI-1／PI-2均未验收。

## 前置getUser充分性审查检查点（f7ce994，历史；不采用RPC前后再查捷径的结论保留）

> 当前检查点：[官方getUser来源审查](services/memory-api/MANAGED_GATEWAY_NATIVE_EVIDENCE.md#native-source-review)已收口：参考GET确有服务端验签／用户与session读取／封禁检查，但**不等于完整native资格，也不能在RPC前后再查就替代末尾gate**。不采用该捷径、不增加管理权限；真实窄化权威来源及有效策略关联仍缺。用户无需现在取token／找参数／操作控制台，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变**。

## 当前唯一工作单元：官方用户读取路径作为native依据的充分性审查（已完成；文档限定、真实接入仍关闭）

- **计划／新证据：** edbfe75交付后沿持续低风险委托继续，只读固定Auth路由／认证／UserGet／管理middleware，按11项已知义务与原PostgREST时序判断现成窄来源，不重复下载既有model／token-service／配置／Hook／PG／PostgREST源。4个不同公开文件53295bytes，固定树／decoded size／Git blob SHA-1／SHA-256内存核验，仅定向读、不保存／执行供应商源码。首选三文件未找到认证定义，恢复提取selected>0断言exit1；查树定位auth.go补该一文件及middleware管理端片段，失败保留，不把空提取当不存在／通过，重复提取不计新源。
- **结论／技术决定：** 参考GET /user显式走requireAuthenticationAllowOAuthClient；authenticateBearerToken确有JWT解析验签、查sub用户／可选session_id行、IsBanned，UserGet核audience后返回user；这不是零校验，但不能证明非OAuth、完整CheckValidity／MFA／single-session／有效策略及本候选最终检查回执。middleware中的CheckValidity属于管理端，不据此增加admin／service_role。RPC前getUser早于业务等待，RPC后getUser不能倒退已可能COMMIT的游标；不实现这条捷径、不声称真实GET绕过，不拿较早快照改B保证。完整窄化权威通道、真实最后观察与判定关系仍未建立，缺依据保持关闭；现在不要求用户提供token、补参数、运行SQL／开Hook／联系支持。
- **验证／保留：** 仅本状态、候选§6.13、native依据说明追加§7三Markdown，做结构／链接／4源指纹合计／完整历史保持／凭据形状／diff与Git交付核验；本单元**运行测试0**，前置14组合成模型与六时序不重跑不累计。原SQL／Hook／RPC／custody／strict witness与exit2／B时序／native模型／适配器／PI-1.4–1.6／旧契约／依赖lock／工作流／冻结报告均不改不跑，零安装／PG／Auth／JWT／PostgREST／HTTP／恢复／CI；源码顺序不冒充部署构建／目标配置／运行结果或完整审计。
- **权限／下一边界：** 无连接器／真实项目／配置值／用户session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单访问、真实登录／刷新／端点探测、支持工单／云资源／binding／Hook／账号／费用／部署／CI／Ready／合并；六显示声明与Hook「未配置」不动，目录／Auth-health／两次CI许可仍已消费。现有架构／B局部保证与登记锁／epoch、原业务／TTL／custody／P01／恢复边界全部保留。下一只能在具体窄来源及有效策略关联方案明确后提出有界接入，不能拿getUser、管理权限、更多同类合成测试或全量配置读取补缺。父提交`edbfe75b18a478f04a2a843bfb930bbc28270b3d`，同一固定分支独立提交／推送、原Draft PR6评论交付、正文109547bytes保留；SHA／远端以Git和交付评论为准，真实服务与整个PI-1／PI-2均未验收。

## 前置native必要依据与合成清单检查点（edbfe75，历史；原14组结果及非授权局限保留）

> 当前检查点：[B的native必要依据矩阵与默认拒绝约束](services/memory-api/MANAGED_GATEWAY_NATIVE_EVIDENCE.md)已形成：无效拒绝，缺失／不能确认也不放行；不再让用户逐项决定技术参数。新纯合成清单检查N01–N14为14/0，**即使清单全满足，真实权威／授权／native资格／托管准入仍恒false**。原B允许在途窗口、原严格witness／exit2与登记／业务／TTL／custody边界不变，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变**。

## 当前唯一工作单元：B的native必要依据与非授权合成清单（已完成；不接线真实服务）

- **范围／计划：** 用户明确B本地研究后又要求无必须决策事项不要停止，Agent负责技术判断。在dbb7eb2上只读核治理／Git与原Draft／既有源码结论／原gate；Act仅新增managed-native-evidence-study.mjs、其test及MANAGED_GATEWAY_NATIVE_EVIDENCE.md，前向补候选§6.12／本状态五路径。零新公开抓取，不复核同源凑数、不复制Auth算法；列11项已知必要义务与六类最少来源，不宣称全程序／最小／穷尽native覆盖。
- **实际交付／验证：** 研究标签managed-native-evidence.v1-local-study从属既有B语义。纯bytes／复用未改raw-JSON decoder，闭合结构、完整义务／依赖集、元组／请求／入口与末尾阶段／业务barrier／观察快照／有效策略revision逐源绑定；无效、缺失、unknown、不当NA与错来源阻断，只有显式策略依据能裁去条件依赖。两项node --check通过；新纯Node套件完整一次，**N01–N14：14 pass／0 fail／cancelled／skipped／todo，exit0／218.121864ms，Node22.22.3，无stderr**。不累计旧PG／G／V／H／D／R数。所有结果source_authority_established／reference_coverage_complete／authorization_granted／real_native_eligibility／hosted_admission／operational_profile_added／strict_currentness_through_commit／duration_bound_proven恒false；matching labels不证明真实性／新鲜性，N12明确同标签可重放局限，不是runtime授权器。
- **保留／下一边界：** 原native投影不是auth.sessions，claims无client_id不等于native非OAuth；refresh家族／session／access资格不等价，未知刷新仍隔离不回退。原SQL／Hook／RPC／custody／原strict witness与exit2／B时序研究／适配器／PI-1.4–1.6／旧契约／依赖lock／工作流／冻结报告不改不跑，零PG／Auth／JWT／PostgREST／HTTP／恢复／CI／安装。真实最后观察与判定对应关系、数据／进程有效策略关联／ACL、可信交接与Secret生命周期、独立当前性／恢复仍未建立，共享根≠独立根P01；不以较早快照放宽B，不靠更多合成清单替代权威来源。下一先审现有官方组件的窄化来源与关联可能性，仅公开／本地设计；新访问／资源／保证取舍集中决策。
- **权限／交付：** 无连接器／真实项目／配置值／用户session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单读取，无登录／刷新／支持工单／云资源／binding／账号／Hook创建／费用／部署／CI／Ready／合并。六显示声明与Hook「未配置」保留；目录／Auth-health／两次CI许可仍已消费，连接器启用不续权，workflow424704588仍停用。父提交`dbb7eb2045d270720ddd4d2578bbf35a4c5445f9`，固定`arena/ea1d33df-alaxee-personal-intelligence`独立提交／推送及原Draft PR6评论交付，原正文109547bytes不动，实际SHA／远端以Git与交付评论为准；十一操作、E01/E03/E04/E07、整个PI-1／PI-2和真实服务均未因此验收。

## 前置B六时序研究检查点（dbb7eb2，历史；允许窗口与原反例均保留）

> 当前检查点：用户已明确选择 **`gateway_commit_guarantee_decision=approve_checkpoint_local_design`（B）**，并完成[单独命名的本地最终检查语义研究](services/memory-api/MANAGED_GATEWAY_CHECKPOINT_STUDY.md)。CP1–CP6区分检查前必须拒绝、检查后允许在途提交和仍保留的登记提交排序；**exit0只表示研究预期被观察，不是原严格候选修复或托管准入**。原严格witness及exit2保持逐字不变，真实项目／Hook仍不动，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变**。

## 当前唯一工作单元：B最终检查语义与六时序本地研究（已完成；只准本地、不是真实接入）

- **明确决定与范围：** 用户在§6.10后通过问题gateway_commit_guarantee_decision选择approve_checkpoint_local_design，明确批准B的不同保证之本地设计／合成验证；这不是此前默认A的自动放宽，也不授权真实项目。仅网关native／时间资格的检查后在途窗口属于本研究范围，自有登记内容／generation／epoch提交锁与单调性、原业务身份／权限／有效窗口、300秒上限／client_id拒绝、custody未知隔离、原P01等不改。普通登录、生产配置、数据／Secrets／资源／费用／部署许可均未扩大。
- **有界Plan／实现：** 以78672e3为父，先只读复核原SQL gate／G08／独立witness及fresh-PG launcher／cluster／prepare，再仅新增managed-gateway-checkpoint-study.mjs、专用verify launcher、MANAGED_GATEWAY_CHECKPOINT_STUDY.md并前向补候选§6.11／本状态，共五路径。标签managed-native-final-check.v1-local-study只命名研究报告；实际观察对象仍为未修改supabase-auth-managed-read.v1-candidate，operational_profile_added=false，不改原profile／JWT claims含义或接线运行时。每次新subject／session／generation与递增epoch，Owner锁／登记锁观察到指定阻塞者，不凭sleep猜测排序；claims到期用PG时钟等待并重读。
- **实际六条观察：** CP1入口前投影停用COMMIT、CP2业务锁等待中投影失效、CP4业务锁等待中合成claims.exp到期，均要求42501／MGW_GATEWAY_REJECTED和ROLLBACK，无新游标；CP3两个gate返回后投影撤销先COMMIT、CP5两个gate返回后claims先到期，原RPC仍实际COMMIT／游标才可见，明确分类PERMITTED_INFLIGHT_WINDOW_NOT_STRICT_FIX，同claims下次拒绝。CP6原登记writer被RPC共享锁阻塞至RPC COMMIT，writer再持排他锁／COMMIT state=revoked及epoch+1，完整新登记仅这两字段改变，旧claims拒绝。完整绑定基线[4,0,0]逐条保持，最终精确3游标；这不是新增六个准入通过数，也不证明实际JWT或auth.sessions。
- **验证结果：** 两新增MJS的NODE_OPTIONS空／NODE_DISABLE_COMPILE_CACHE=1 node --check通过；同环境node services/memory-api/verify-managed-gateway-checkpoint-study.mjs完整仅一次，MGW_CHECKPOINT_LOCAL_STUDY_COMPLETED，**exit0／9242.92733ms**，PG170011／TCP空／fsync与sync on／network_denials0／无stderr。launcher local_study_completed=true／admission_accepted=false／strict_candidate_repaired=false／cleanup_confirmed=true／timed_out=false；输出strict_native_currentness_through_commit=false／claims_currentness_through_commit=false／duration_bound_proven=false／hosted_admission=false／real_native_eligibility=false。额外参数及缺专用marker两项入口控制各预期／实际exit1、stdout空、未到PG启动路径，不计安全通过。复用固定PG／pg、无安装／vendor wrapper import／依赖改动，90秒外层自有进程组／0700目录／0600随机marker、64KiB结构化stdout与inode／进程／目录清理检查；tripwire非OS沙箱。
- **保留／下一步：** 原native严格负面probe与launcher逐字不改不跑，原exit2与失败保证仍有效；原SQL／Hook／RPC／custody／fixture／适配器／PI-1.4–1.6／原launchers／依赖lock／工作流／冻结报告均不改；本研究确实加载原SQL并调用原RPC，不执行Hook／custody，不改或重跑原G／V／H／D／R／P01–P12套件。B只是本地允许窗口契约与观察，不是新可部署profile，不能由原代码在投影上满足研究预期就声称真实native已成立。下一只在B本地设计范围形成最终检查的最小权威native事实／策略输入、可靠读取语义及缺证据拒绝；实际MFA／用户／其他session／策略版本不能压成active，仍不得开启Hook／真实联调或转移历史数据许可。登记有效窗口与原业务时限无新增直到COMMIT证明，不借B宣称全系统完整安全。
- **权限与交付：** 本研究未新增公开源码抓取、连接器／真实项目／配置值／用户session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单读取，无真实Auth／JWT验签／PostgREST／HTTP／登录／刷新／恢复／CI、支持联系／工单、云资源／binding／账号／Hook创建、费用／部署／Ready／合并。六项显示声明与Hook「未配置」保留；目录／Auth-health／两次CI许可仍消费完，workflow424704588停用／runs2，无第三次CI；Worker20／Vercel12未用不可转移。可信交接／处置／Secret生命周期、有效配置／实际事务／ACL与独立当前性／恢复仍缺，共享根≠独立根P01。父提交`78672e33ace3f797bca56e3b92587aab3f9a93c0`，固定`arena/ea1d33df-alaxee-personal-intelligence`独立提交／推送、原[Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN／Draft／base main评论交付，原正文109547bytes不动；最终SHA／远端以Git和交付评论为准。十一操作、E01/E03/E04/E07、整个PI-1／PI-2、真实服务与单一伙伴／壁纸世界均未因此验收。

## 前置提交期限与A／B选项检查点（78672e3，历史；用户之后已明确选择B本地研究）

> 当前检查点：[持久提交期限与保证范围决定](services/memory-api/MANAGED_GATEWAY_CANDIDATE.md#commit-deadline-decision-boundary)已收口：固定PG17.11先屏蔽中断／关闭transaction_timeout，再记录持久提交；超时、末尾SELECT或延迟触发器不能据此证明令牌／native时限一直覆盖到持久COMMIT。完整native写入排序也仍缺。**默认A：保留原保证、暂停此候选；B的替代语义本地研究尚未获明确决定。** 不再把「继续」当作同意放宽，也不以反复文档或不完整锁补丁代替决策。**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变**。

## 当前唯一工作单元：提交期限审查与托管候选路线决定（公开证据完成；默认保留原保证并暂停）

- **有界计划／范围：** 沿既定低风险准入委托，先重读治理／当前状态／候选及固定Git／Draft，再只读官方固定PG提交实现、超时文档和PostgREST事务／响应边界；检验「短事务／超时／deferred trigger」是否能补时间保证。Act仅更新本状态与候选§6.10，给出具体推荐／影响／验证／停点，不实现native锁或新安全语义、不安装Auth／扩展、不访问真实项目。目标不再是更多参数或通过数，而是收口当前是否有可落实原保证的方案，并在实质取舍处停下。
- **新证据：** PG固定 `083ac033419f690758508e08c1736089384bbee8` 的xact.c／postgres.c／config.sgml与PostgREST固定 `6fafa601d13b15f9875e3a70e733ddd6f38f633e` 的App／MainTx／PreQuery／Query，7个不同公开文件912791bytes；固定树／decoded size／Git blob SHA-1／SHA-256在内存核，仅读相关片段，无保存／编译／执行供应商代码。CommitTransaction先运行延迟触发器，再HOLD_INTERRUPTS／关闭TRANSACTION_TIMEOUT，然后RecordTransactionCommit／WAL刷盘／标记提交；post-commit错误已不能abort。PostgREST的候选SQL与前置查询仍在事务handler内，之后由事务session／池处理并构造响应。非目标构建／配置或运行实测，未审计Hasql全部内部，不声称所有未来托管方案不可能。
- **技术结论：** 数据失效完整排序闭包与时间资格直到持久COMMIT是两个独立门槛，解一个不能放行。行锁不冻结时间；transaction_timeout在所核真正持久提交前已经关闭，statement／lock timeout的范围也不是持久提交硬期限；延迟触发器仍早于该阶段。客户端超时／断连／提交后不回包不等于数据库回滚，不能撤回已提交游标；凭据刷新／发布结果未知时仍按原pending／隔离规则，不重试旧刷新或回退旧access。300秒上限、custody30秒余量、fsync／同步提交原要求不改，没有时间窗口新实验或已证有限提交上界。
- **一次实质决定与默认：** 候选§6.10完整列A／B及验证／故障停点。**A（推荐／默认）**保留原保证并暂停此托管候选的真实接入／不完整补丁，普通登录不动；须有覆盖所有资格来源／策略／提交期限的新权威协调机制才重开实现。**B（未批准）**仅可明确批准另一语义的本地设计／合成验证：网关最后检查通过的在途请求，之后native登出／封禁／过期仍可能提交，不承诺固定30秒等完成上界；自有登记epoch锁至COMMIT、原业务权限／P01、TTL／custody隔离不放宽，新语义单独命名／报告，不改原witness与exit2，不追认托管准入或获准真实项目。B是实质放宽研究许可，不是上线批准，也不解决其他阻塞；未明确选择继续A，不能靠一句「继续」擅自选B，不让用户判断数据库参数／平台术语。
- **验证与保留：** 仅新增文档内容／7文件指纹合计、链接、UTF8／LF／0644／凭据形状、完整候选前缀／原状态后缀、diff与Git交付核验；工具截断的PostgREST片段另行定向读取，不重复计源或通过数。**零新增运行安全通过数**；原负面witness及有意exit2、SQL／Hook／RPC／custody／G／V／H／D／R／P01–P12／适配器／PI-1.4–1.6／fixture／独立launcher／依赖lock／工作流／冻结报告均不改不跑。无安装、真实Auth／JWT／PostgREST／HTTP／托管事务／恢复／CI；不把源码顺序当新的本地或托管运行结果。
- **权限／交付停点：** 无连接器／真实项目／配置值／用户session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单读取，无真实登录／刷新／端点探测、支持联系／工单、云资源／binding／账号／Hook创建、费用／部署／Ready／合并。六项显示声明3600s／on／10s／off／never／never与Hook「未配置」保留，不升级为全实例有效配置。目录／Auth-health／两次CI许可仍消费完，workflow424704588维持disabled_manually／runs2，无第三次CI；Worker20／Vercel12未用不可转移。可信交接／处置／Secret生命周期、独立当前性／恢复、实际事务／ACL、共享根≠独立根P01等阻塞保留。父提交 `e2535075318a81bd9ce4f352a520043c3e8bd221`，固定 `arena/ea1d33df-alaxee-personal-intelligence` 独立提交／推送，原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN／Draft／base main评论交付，原正文109547bytes不动；最终SHA／远端以Git与交付评论为准。交付后只集中询问这一次保证范围决定，不自动继续同类阻塞补丁／重复审查；不跳PI阶段、不换供应商／增加平行服务。十一操作、E01/E03/E04/E07、整个PI-1／PI-2、真实服务与单一伙伴／壁纸世界均未因此验收。

## 前置原生协调源码复核检查点（e253507，历史）

> 当前检查点：[原生失效—RPC 提交协调复核](services/memory-api/MANAGED_GATEWAY_CANDIDATE.md#native-commit-coordination-review)已完成有界公开源码取证：同一行的冲突锁确有局部排序能力，但用户／其他会话／MFA／进程策略与时间边界不能由一条 session 锁自动覆盖，完整托管协调能力尚未建立。**不采用不完整锁补丁、不改保证、不启用 Hook／真实联调；零新增运行安全通过数。** 前置负面 witness 的 exit2 与当前性缺口原样保留，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变**。

## 当前唯一工作单元：原生失效与受控提交协调能力复核（只读证据已收口；设计阻塞未解除）

- **有界计划与范围：** 沿既定低风险托管准入委托，先按治理顺序／模块证据、固定分支与原 Draft PR 真实状态只读核验，再定向审读同名版本官方 Auth 的实际失效写入、Hook 作用域和 PG 锁／隔离语义；Act 仅更新本说明与候选§6.9两个 Markdown。目标是判断有没有不靠投影／猜测、且普通登录影响可说明的原生失效—COMMIT 协调依据；不是补更多参数或将反例改绿。验收为固定源码身份／片段可追溯、局部能力与未证闭包分开、具体影响／推荐／后续证据门槛明确、原运行实现与历史完整保留，并核 Draft 交付；不访问真实平台或增加资源。
- **新公开证据：** Auth 固定 `387e91f37e00b64b9060352988066bbb685f6e45` 的12个不同文件245967bytes，加官方 PG17.11 tag解析提交 `083ac033419f690758508e08c1736089384bbee8` 的mvcc文档82106bytes，合计13文件328073bytes；decoded size／Git blob SHA-1／SHA-256在内存核，仅读相关片段，无保存／执行供应商代码。登出DELETE指定session；所读封禁模型只UPDATE用户banned_until；单会话策略比较其他session；MFA涉及factor／AMR／关联session；有效性同时依赖Go配置与时钟。指纹／逐路径链接与局限见候选§6.9，tag／文档不证明目标构建或有效配置，也不是所有调用链／托管能力的完整审计。
- **具体能力与影响：** PG `FOR SHARE`可阻塞同一返回行的UPDATE／DELETE至事务结束，不需要Auth主动采用自有advisory lock；但本候选未实现native锁，也未证全部资格来源。`FOR KEY SHARE`允许非键UPDATE，不能因名字相近误用于封禁／AAL保护；空集合／新增依赖、实际ACL、全锁序仍缺。Auth session采用FOR UPDATE SKIP LOCKED，刷新遇锁有内部重试，耗尽走Conflict；新锁不能宣称零影响，也不授权custody在未知刷新后客户端重试。签发Hook未提供已证全量撤销fence，Serializable不等于重叠事务按真实COMMIT时刻排序，锁也不冻结过期时刻。刷新家族状态≠已发access bearer自动撤销，不新增秘密读取来猜语义。
- **Agent决定与停点：** 推荐并维持原保证／关闭，不加未经证实的native锁、不装Auth触发器／粗锁全表／扩大权限，不开启Hook／真实联调，不把有效配置／ACL补齐当作本窗口已解决。未来可研究的最小影响路径须先由Agent给出专用身份完整资格依赖／写入闭包、每类失效阻塞或失败规则、锁后重读／新增依赖、进程策略／提交期限、完整锁序与普通登录影响、最小权限／可执行验证／故障停点；缺一不进入真实变更。本轮没有建立可直接执行的托管改动方案，也不证明所有未来方案不可能。改成「最后检查时有效即可」会把3198f60反例变成允许行为，属于实质降级，不推荐／未采纳；只以自有登记撤销代替native当前性也非等价。若确需改保证／架构，另提交具体影响／推荐／验证及对应批准，不让用户猜参数或联系支持。
- **复核与失败可见性：** 只做新增文档内容／指纹合计、链接、UTF8／LF／凭据形状、历史字节保持与diff／Git交付核验，不重跑任何运行套件或反例。只读PG文档提取脚本首次因Row-level／Row-Level标题大小写不匹配exit1，改按已核章节行号读取；文档QA首轮exit1拦下并发编辑遗漏的限定语，已串行补回再做完整复核。两者均不是运行安全测试／新增通过数。前置witness的有意exit2和全部源码保持原样。原SQL／Hook／RPC／custody／G／V／H／D／R／P01–P12／独立probe与launcher／fixture／适配器／PI-1.4–1.6／依赖lock／工作流／冻结报告均不改不跑；没有安装或真实Auth／JWT／PostgREST／HTTP／托管事务／恢复／CI。
- **权限与交付边界：** 无连接器／真实项目／配置值／用户session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单读取，无真实登录／刷新／端点探测、支持联系／工单、云资源／binding／账号／Hook创建、费用／部署／Ready／合并。六项显示声明3600s／on／10s／off／never／never与Hook「未配置」仅保留原申明；目录／Auth-health／两次CI许可仍已消费，workflow424704588维持disabled_manually／runs2，无第三次CI；Worker20／Vercel12未用不可转移。可信交接／处置／Secret生命周期、独立当前性／恢复、实际事务／ACL仍缺，DO pending≠已提交native／登记撤销，epoch≠凭据版本，共享根≠独立根P01。父提交 `3198f60aa0afc7943944fe86d6f85592fdac41c9`，仅固定 `arena/ea1d33df-alaxee-personal-intelligence` 独立提交／推送，原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN／Draft／base main评论交付，原正文109547bytes不动；最终SHA／远端以Git与交付评论为准。十一操作、E01/E03/E04/E07、整个PI-1／PI-2、真实服务及单一伙伴／壁纸世界均未因此验收；仅在实质交付或真实决策／权限边界集中汇报。

## 前置原生提交窗口检查点（3198f60，历史）

> 当前检查点：[原生末尾检查至 COMMIT 的独立负面 witness](services/memory-api/MANAGED_GATEWAY_CANDIDATE.md#native-commit-window-witness)已复现：原 gate 返回后，合成 native 投影撤销先 COMMIT，原 RPC 仍 COMMIT 且游标可见；下一次调用才拒绝。**exit2／admission_accepted=false／cleanup_confirmed=true**，不是新增安全通过数。候选仍仅本地合成，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变**；配置／ACL 即便补齐，也不能单独排除此排序缺口。

## 当前唯一工作单元：原生提交窗口反例与准入阻塞收口（负面取证完成；安全要求未满足）

- **有界计划与范围：** 沿既定低风险托管准入委托先只读复核当前 SQL、G08／登记锁与 native 当前性要求，再只新增独立负面 witness／launcher，给最后一次检查之后至 COMMIT 的窗口可重复证据，不修改候选 gate、真实平台或安全断言。原 G08 只核业务锁等待期间的撤销；本轮不借更多普通通过数掩盖窗口，也不把诊断完成当已修好当前性。
- **实际证据：** 新临时PG、合成登记／SET LOCAL claims／native投影；未改完整候选read_dispatch与原search返回有效两条记录／游标后暂停提交。真实原登记共享advisory lock仍持有，另一事务修改合成投影active=false并先观察COMMIT／重读false，完整登记行不变；原RPC随后仍COMMIT，游标才对其他连接可见。相同claims下一次调用得到42501／MGW_GATEWAY_REJECTED，登记／原四条ADMIN绑定基线不变、无额外游标。没有发JWT或启动Auth／PostgREST，投影不是真实auth.sessions；只证明当前候选未排除这一时序，不证明目标已被利用或所有未来托管方案不可能。
- **实际验证与非零结果：** 两个新增MJS的NODE_OPTIONS空／NODE_DISABLE_COMPILE_CACHE=1 node --check通过；同环境 node services/memory-api/verify-managed-gateway-commit-window.mjs 仅运行一次，**exit2**、NATIVE_POSTCHECK_COMMIT_WINDOW_REPRODUCED、1080.955712ms，strict_native_currentness_through_commit=false／hosted_admission=false。PG170011／TCP空／fsync与sync on／network_denials0；launcher counterexample_reproduced=true／admission_accepted=false／cleanup_confirmed=true／timed_out=false。零新增准入通过数，不改成exit0、不混入TAP；额外参数与缺专用runner标记两项入口拒绝控制各预期exit1、未启动PG，单列而不计安全通过。复用固定PG／pg，无安装／vendor wrapper import／依赖变化；新launcher固定脚本／无外部目标、白名单环境、自有私有目录／进程组、90秒外层期限、inode／marker清理，不是OS沙箱。
- **技术决定与停点：** 维持原要求与末尾gate，不用行存在性、额外SELECT、投影加锁／换名或未经证实的原生行锁冒充解决；原生资格／MFA／用户／策略变更的全覆盖、完整锁序／等待影响仍无证据。有效配置／ACL是必要但非充分条件，不能收集完参数就跳到Hook开启／真实联调。下一先由Agent只读核真实原生失效与受控提交的权威排序／协调能力；若无则维持关闭，实质保证／架构取舍须具体说明影响／推荐／验证及对应批准，不自行降级。候选§6.7仍仅技术参考，不让用户猜参数或现在联系支持；不追加无关组件／重跑旧通过替代这一缺口。
- **保留边界与交付：** 仅两个独立诊断MJS、候选说明与本状态四路径；原SQL／Hook／RPC／custody／G01–G13／V01–V13／适配器／PI-1.4–1.6／P01–P12／fixture／原launcher／依赖lock／工作流／冻结报告及历史不改。G／V／H／D／R、P01–P12、真实Auth／JWT／PostgREST／HTTP／托管事务／恢复／CI未运行；无新增公开源抓取、连接器／真实项目读写、真实配置／用户／session／业务／记忆／凭据／JWT／JWKS／key／Secrets／日志／账单读取，无真实登录／刷新／端点补探、支持联系／工单、云资源／binding／账号／Hook创建、费用／部署／Ready／合并。六项显示声明与Hook「未配置」不动。目录／Auth-health／两次CI许可仍已消费，workflow424704588维持disabled_manually／runs2、无第三次CI；Worker20／Vercel12未用不可转移。可信交接／处置／Secret生命周期、独立当前性／恢复和实际事务／最小权限仍缺，DO pending≠已提交登记／native撤销，epoch≠凭据版本，共享根≠独立根P01。父提交 `9b6aff84ea8dfa6e9e21441b1b35b6f4e505afa0`；仅固定 `arena/ea1d33df-alaxee-personal-intelligence` 独立提交／推送、原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN／Draft／base main／无父PR评论交付，保留原正文，最终SHA／远端核对以Git和交付评论为准。十一操作、E01/E03/E04/E07、整个PI-1／PI-2、真实服务及单一伙伴／壁纸世界均未因此验收；只在实质交付／真实权限或决策边界集中汇报。

## 前置完成写入回滚检查点（9b6aff8，历史）

> 当前检查点：已修复[custody 完成写入抛错却遗留可发布 active 的缺口](services/memory-api/credential-custody/README.md#completion-transaction-rollback)。V13 先在真实本地 workerd／SQLite 复现 AFTER UPDATE FAIL 后新集仍能发布且跨重建保留，再仅将完成 UPDATE／结果消费与断言包进原生同步事务；原 V01–V12 不改。最终 **V01–V13：13 pass／0 fail、exit0、cleanup_confirmed=true**，仅合成 Auth／JWT，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变**。

- **有界计划与发现：** 沿既定低风险托管准入委托复核「外部轮换已返回、完成存储报错」分支，核 SQL 异常是否真能代表未写。旧代码在 UPDATE／RETURNING 全消费后才记 activated；实际 AFTER UPDATE RAISE(FAIL) 能在报错后留下 version2／active，而错误处理只按基础 version1 尝试隔离，后续及 runtime 重建后仍可发布新 JWT。V05 原 BEFORE／ABORT 不覆盖这一反例；仅本地可信宿主故障注入，不声称真实平台有此触发器／已发生或被利用的事故。方案只落实既有失败关闭／整套原子持久化，不变架构或降低保证。
- **实际修复与验收：** 原完成短 input gate 内以 storage.transactionSync() 覆盖条件 UPDATE、RETURNING 全消费及行数／version 断言，同步异常回滚原 pending／op／基础版本和整套旧密文；callback 无 await／外部 I/O。正常返回后才设 activated，原 sync／发布前元组与时限复核／失败隔离保持；pending-before-refresh、唯一 POST、验签／client_id 拒绝、JWT≤300秒、加密／binding／版本上限、schema／初次交接／恢复不改。只追加 V13，原 V01–V12 字节与断言完整保留：出站捕获原 pending，完成 AFTER UPDATE FAIL 后所有元数据／原 nonce 与 envelope／解封整套旧集不变，后续及真正 runtime 重建拒绝且不再 refresh；保留旧不安全分支实际发布新集、重建再发布、随后明确 fail 的诊断。
- **实际验证：** 两个改动 MJS 的 NODE_OPTIONS 空／NODE_DISABLE_COMPILE_CACHE=1 node --check 通过；同环境 node services/memory-api/credential-custody/verify.mjs，先仅加V13未改实现为 **12 pass／1 fail，exit1，27290.245805ms**，精确失败 CUSTODY_COMPLETION_WRITE_FAILED_BUT_NEW_SET_PUBLISHED_AND_SURVIVED_RESTART；加同步事务后 **V01–V13：13 pass／0 fail／cancelled／skipped／todo，exit0，26785.991492ms**。两轮 cleanup_confirmed=true／timed_out=false，network_denials0／unexpected_outbound0／open_runtimes0，各27次合成refresh（不是27项测试或真实请求），不累计历史。固定官方 Miniflare4.20260730.0／workerd1.20260730.1、jose6.2.17／esbuild0.28.2复用，无安装／升级／vendor lifecycle；既有fixture／launcher不改。G／H／D／R、P01–P12、真实Auth／PostgREST／HTTP／托管事务／恢复与CI未运行；此次真实SQL故障不是所有磁盘／sync／复制／同时故障证明。
- **范围与仍缺依据：** 仅custody.mjs、custody.test.mjs、custodyREADME、候选说明与本状态五路径；原SQL／Hook／RPC／适配器／PI-1.4–1.6／P01–P12／storage与policy／测试驱动／依赖lock／工作流／冻结报告及前置历史不改。无新增公开源抓取、连接器／真实目标读写、真实配置／用户／session／业务／记忆／凭据／JWT／JWKS／key／Secrets／日志／账单访问，无登录／刷新／端点补探、支持联系／工单、云资源／binding／账号／Hook创建、费用／部署／Ready／合并。六项显示声明与Hook「未配置」保留不动；原生资格至COMMIT、有效Auth／PostgREST配置／最小权限、首次可信交接／处置／Secret生命周期、独立当前性／恢复仍缺。DO pending≠登记／native已提交撤销，epoch≠凭据版本，可信登记变更须确认COMMIT，native撤销另核；共享根≠独立根P01，跨Auth／DO／PG没有原子提交或exactly-once。
- **交付与下一步：** 父提交 `7d67beb6cea18129a15556b66510209b73b59980`；仅固定 `arena/ea1d33df-alaxee-personal-intelligence` 独立提交／推送，经原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN／Draft／base main／无父PR评论交付，不改原正文；最终SHA与远端核对以实际Git／交付评论为准。目录／Auth-health／两次CI许可仍已消费，workflow424704588维持disabled_manually、无第三次CI，Worker20／Vercel12未用不可转移。十一操作、E01/E03/E04/E07、整个PI-1／PI-2／真实服务及单一伙伴／壁纸世界均未因此验收。继续由Agent核同一准入目标内必要技术依据，不让用户猜内部参数、不为旧通过重复加分；新真实访问／变更须具体目标／动作／普通登录影响／验证／失败停点及对应批准，证据不足不启用Hook／创建主体／接线／部署。只在实质交付或真实权限／决策边界集中汇报。

## 前置网关 TTL 硬上限检查点（7d67beb，历史）

> 当前检查点：已修复[网关登记 TTL 可把默认 300 秒放大到 3600 秒的问题](services/memory-api/MANAGED_GATEWAY_CANDIDATE.md#gateway-ttl-ceiling)。先由 G13 复现旧 Hook 输出 3600 秒合成 claims 且 RPC 完成读取／COMMIT，再仅将登记 CHECK 收紧至 60–300；原 G01–G12 不改。最终 **G01–G13：13 pass／0 fail、exit0、cleanup_confirmed=true**。仅真实本地临时 PG／合成 claims，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变**。

- **发现与有界方案：** 沿既定低风险托管准入委托核对已有 JWT≤300 秒要求，发现旧列 default300 但 CHECK 允许60–3600；Hook／gate 使用该值，因此旧默认配置通过不能证明不可调大的300秒上限。仅收紧候选登记约束到60–300并解释与普通 Auth 期限分离；不改变产品／架构、真实项目设置或降低保证，不依赖 custody 事后拒绝来遮盖数据库长寿命 claims。
- **实际改动与验收：** 候选 SQL 只改一个上界数值并加一行注释，原 Hook／gate 函数、ACL／RLS、锁／epoch、client_id 拒绝及业务 SQL 不动；追加 G13，原 G01–G12 全部源字节／断言保留。3600／301 的登记修改必须以该列 CHECK 的23514拒绝，完整行／epoch不变；60／300×合成原寿命120／3600四组输出取最小值且≤300、合法get可用，超当前TTL一秒的claims被gate拒绝，无绑定／游标变化；未登记普通3600秒claims保持原样。仍信任受保护约束与创建者，不宣称防特权绕约束或整库回退。
- **实际红绿验证：** NODE_OPTIONS 空／NODE_DISABLE_COMPILE_CACHE=1 的 node --check services/memory-api/managed-gateway.test.mjs 通过；node services/memory-api/verify-managed-gateway.mjs 在仅加G13未改SQL时为 **12 pass／1 fail，exit1，8763.794259ms**，精确失败 MGW_UNSUPPORTED_TTL_ACCEPTED_HOOK_3600_SECONDS_RPC_OK；已实际走Hook及本地get／COMMIT，不是仅静态推断。收紧CHECK后为 **G01–G13：13 pass／0 fail／cancelled／skipped／todo，exit0，8967.890576ms**。两轮cleanup_confirmed=true、timed_out=false；最终PG170011／TCP空／fsync和sync on／hook_connections0／network_denials0，复用固定依赖、无安装。只有合成事件与claims，不是JWT签名／Auth发行／托管HTTP；不与历史G／V结果相加。V／H／D／R、P01–P12、真实Auth／PostgREST／HTTP／托管事务／恢复／CI均不运行。
- **范围与停点保持：** 仅本状态、候选说明、候选SQL与G测试四路径；custody全部、原适配器／读取业务SQL／PI-1.4–1.6／P01–P12／原PG与身份fixture／两类launcher／依赖lock／工作流／冻结报告及前置历史不改。没有新增公开源抓取、连接器／真实目标读写、完整配置／用户／session／业务／记忆／真实凭据／JWT／JWKS／key／Secrets／日志／账单访问，没有登录／刷新／端点补探、联系支持／工单、资源／binding／账号／Hook创建、费用／部署／Ready／合并。普通access expiry3600等六项与Hook「未配置」仍仅用户声明，原值保留；本地硬上限不证明真实Hook已接入／缩期。原生资格至COMMIT、实际事务／最小权限、可信交接／处置／Secret生命周期及独立当前性／恢复仍缺，DO pending不等于数据库／全局撤销，可信epoch撤销须确认COMMIT，native撤销另核；共享根≠原独立根P01。
- **交付与下一步：** 父提交 `34eebcafa2ecd47ec972cd0ba6e1078a05ab0908`；仅固定 `arena/ea1d33df-alaxee-personal-intelligence` 独立提交／推送、原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN／Draft／base main／无父PR评论交付，保留原正文，最终SHA／远端／核对以交付评论与Git回读为准。目录、Auth-health与两次CI许可仍已消费；workflow424704588维持disabled_manually，无第三次运行；Worker20／Vercel12不动且不可转移。十一操作、E01/E03/E04/E07、整个PI-1／PI-2／真实服务及伙伴／壁纸世界体验不因此验收。继续由Agent核技术可行性，不让用户猜内部参数；不为旧默认配置重复加分。新真实访问／改动仍须具体目标、普通登录影响、验证／失败停点及对应批准，没有依据就不启用Hook／创建主体／接线／部署；只在实质交付或真实决策／权限边界集中汇报。

## 前置 client-bound 拒绝边界检查点（34eebca，历史）

- **发现与有界计划：** 继续既定低风险托管准入审查，发现已明确「不做 OAuth client 认证」的候选仍会提升／接收顶层 client_id 存在的 claims；不是用户漏配。仅落实既有限制，不新增 OAuth／凭据／生产交接能力；范围为候选 SQL、custody policy、两份测试、两份说明与本状态七路径，保留原安全断言。固定公开 Auth 的 client 匹配／签发 claims 路径定向复核，没有安装／运行 Auth 或把源码当目标构建证明。
- **实际修复：** Hook 取锁前对任何顶层 client_id（包括空串／null／对象）只保留普通 claims、清除保留字段，不提升 role／不改普通 exp；RPC 在解释用户身份前拒绝；custody 的同一验签入口连 historical 已存集也拒绝。active 不支持的集先隔离、无 refresh；刷新回复不支持则完整旧集／version1／pending／原 op 保留，重建仍不重试。原登记锁／epoch、短 gate、durable pending／sync、完整 EOF／验签／身份／时间、整套原子密文＋version+1／sync 后发布与 JWT≤300 秒不改；没有 client secret／新认证字段、清 pending 或旧 token fallback。
- **反例与验证：** 原 G01–G10／V01–V10 全部源字节及断言保持，只追加各两项。三份改动 MJS 的 node --check 通过。SQL 未修时 **G：10 pass／2 fail，exit1，8031.635734ms**（G11 错误提升；G12 Missing expected rejection）；修后 **G01–G12：12 pass／0 fail／cancelled／skipped／todo，exit0，8129.421745ms**。policy 未修时 **V：10 pass／2 fail，exit1，18957.499888ms**（两项 Missing expected rejection）；修后 **V01–V12：12 pass／0 fail／cancelled／skipped／todo，exit0，23730.53498ms**。四轮均 cleanup_confirmed=true、timed_out=false；最终 G 为 PG170011／TCP 空／fsync与sync on／hook_connections0／network_denials0，V 为 network_denials0／unexpected_outbound0／open_runtimes0／26 次合成 refresh（不是 26 项或真实请求）。命令分别为 NODE_OPTIONS 空／NODE_DISABLE_COMPILE_CACHE=1 的 node services/memory-api/verify-managed-gateway.mjs 与 node services/memory-api/credential-custody/verify.mjs，未安装依赖，不累计前置通过数；H／D／R、P01–P12、真实 Auth／HTTP／托管事务／恢复／CI 不运行。
- **证据限制与保留状态：** 无 client_id 只是必要条件，不证明真实 native session 的 oauth_client_id 为空或当前有效，不能删字段放行。畸形字段是合成反例，不宣称真实 Auth 会发出；session_id 的类型可省略观察也不是已证实的真实登录故障。Hook「未配置」及六项设置仍仅用户声明，保留原值、不开启／不 Save／不升级。原生资格至 COMMIT、有效 Auth／PostgREST 配置／最小权限、可信首次交接／处置／Secret 生命周期与独立当前性／恢复仍阻塞；DO pending 不等于数据库／全局撤销，可信登记撤销／epoch 仍须确认 COMMIT，native 撤销另核。共享根不等于原独立根 P01。
- **范围与未访问：** 原适配器／读取业务 SQL／PI-1.4–1.6／P01–P12／custody 状态机与存储／fixture／launcher／依赖与 lock／工作流／冻结报告不改；前置文档及 STATE 历史保留。无连接器／真实目标读写、完整配置／Auth用户／session／业务／记忆／JWT／JWKS／key／Secrets／日志／账单访问，无真实登录／刷新、联系支持／工单、云资源／binding／账号／Hook 创建／部署／费用／Ready／合并；目录、Auth-health 与两次 CI 许可均已消费，workflow424704588 保持 disabled_manually，无第三次运行。Worker20／Vercel12 未用且不转移；十一操作、E01/E03/E04/E07、整个 PI-1／PI-2／真实服务与单一伙伴／壁纸世界体验均未因此验收。
- **交付与下一停点：** 父提交 `011e0f22238e40351100637c34134b202b4216dc`；仅固定 `arena/ea1d33df-alaxee-personal-intelligence` 独立修复提交／推送、原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN／Draft／base main／无父 PR 评论交付，保留近上限正文，最终 SHA／远端／检查以实际回读和交付评论为准。继续由 Agent 核技术可行性，不再逐项派用户找参数或判断安全，也不为堆通过数重跑未改套件。新的真实访问／改动仍须具体目标／普通登录影响／验证／失败停点及对应批准；没有足够依据就不启用 Hook／创建主体／接线或部署。按用户要求只在实质交付／真实权限或决策边界集中汇报。

## 前置 Hook 普通会话锁影响修复检查点（011e0f2，历史）

- **本次实际修复：** 公开 Hook dispatcher 定向审查及本地代码复核发现，旧 Hook 在判断元组是否属于网关前就等共享登记锁，写者持排他锁可连带阻塞普通事件。仅新增 deny-only MVCC subject／session／issuer 预筛，不匹配者清除保留字段后保留普通 claims；无锁读取不提升权限，并发登记可以保守地不提升，不授权盲刷新重试。匹配者原锁后重读／状态／epoch／期限及合成会话判断、RPC 前后 gate 与登记锁至 COMMIT 均保留；不宣称解决 Auth 原生写入至 COMMIT 的竞争。既有 G01–G09 断言逐字保留，新增 G10 三种不匹配元组在写者仍持锁时返回普通 claims、无 advisory lock、无授权／绑定／游标变化。
- **前置 Hook 回传与沟通纠正：** 用户按只读页面指引回答 Custom Access Token Hook「未配置」；仅页面状态声明，不独立证明服务端 enabled、实例一致性或数据库函数不存在。按回传，本候选的可信登记／专用 claims／短期 JWT 签发路径尚未接入，不是用户账号步骤遗漏。保持未配置，不让用户自行创建／开启、粘贴本地 fixture 或发送密钥；错误 Hook 可能影响正常签发／刷新，涉及真实角色／函数／权限／Hook 配置须先有足够技术依据及对应明确批准。用户已说明自己是拥有者，无需另找「管理员」；「白名单」只是限定非秘密字段，不是要建的功能。剩余技术核对由 Agent 负责，不再派用户搜内部参数或作安全判断；本轮不要求联系官方支持。

- **新收声明与兼容性：** 用户按前轮专用记忆项目只读指引回传 access expiry=3600 秒、refresh replay detection 开、reuse interval=10 秒、single session 关、time-box=never、inactivity=never；来源仅用户报告的页面显示，未独立核项目／服务端原字段、生效时间或实例覆盖。沿用已核公开 Studio 表单的标签／单位及缺值回退结论，不重新抓同一公开文件。建议不改这六项、不 Save／升级；3600 秒只有在真实 Hook 将网关 JWT 收紧为 `exp-iat<=300` 等既有条件满足时才能与 custody 并存。10 秒不授予未知刷新重试；关／never 不等于 session 永久有效，原生资格及末尾检查至 COMMIT 的竞争未消失。
- **前置健康许可（已消费）：** 用户此前选择 `managed_gateway_auth_version_read → approve_auth_health_once`，仅对已唯一核实、与 Start 分离的专用记忆目标调用 `get_project_health` 1 次，services 仅 `["auth"]`；一个 auth 项 status=ACTIVE_HEALTHY、healthy=true、error=null、info.name=GoTrue、version=v2.198.0。没有后续列表／详情／SQL／其他服务健康或失败补探；实际历史管理面读取为 1，本次直接目标读取为 0，不声称历史云访问 0，不续用目录／健康／CI 许可，不提交目标 ref／host／组织 ID 或原始响应。
- **前置公开版本与边界：** 官方 v2.198.0 tag 指向 `387e91f37e00b64b9060352988066bbb685f6e45`；7 个固定文件核 decoded size／Git blob／SHA-256，4 个相同、3 个变化文件定向复核。本次不重复此调查。会话期限／空闲／低 AAL、单会话 tag／最近刷新、封禁／MFA、两类 refresh 撤销不能简化成行存在；同名 tag 也不证明目标构建／补丁／所有实例一致，无整版或供应链审计主张。
- **当前性与事务缺口：** 自有登记 advisory lock 不覆盖 Auth 写入，末尾检查至 COMMIT 的原生变化仍未排除；机械换表名或补行锁没有证明完整锁序／策略／等待边界。固定 PostgREST14.18 文档 db-tx-end 的 Reloadable=N 与同版实现存在不一致，两者均不证明托管调整／生效。Prefer:tx=commit／HTTP200／空设置不能证明有效配置；实际 PostgREST 版本／配置仍未知，原 commit／不许请求覆盖／READ COMMITTED 要求不改。
- **安全取证与交接停点：** 六项声明不是白名单有效配置投影。连接器 get_auth_config 无字段投影，完整 Auth／PostgREST 配置类型含敏感字段，均未读取，不先取秘密再过滤。候选 §6.7 的 Auth 其余策略／Hook、PostgREST 事务／ACL、时间／来源／实例覆盖清单仅作 Agent 技术参考，不是用户要逐项完成的工单；不要求重复六项、执行 SQL 或读网络响应。当前无已核实且获准的自动通道，不因用户拥有账户就扩大读取；渠道不可用记 unknown／unavailable，不以付费／升级／资源补齐。新空 DO 仍 isolated/version0，首次可信交接／Secret 生命周期／处置未实现；若需 refresh 仍先 durable pending。DO 停发不等于数据库撤销，可信 epoch 变更须确认 COMMIT；共享根与原独立根 P01 差异及独立恢复义务保持。
- **实际改动与验证范围：** 仅候选 managed-gateway-fixture.sql、managed-gateway.test.mjs、本候选说明与本状态四路径；原读取 SQL／适配器／PI-1.4–1.6／P01–P12／DO／依赖／lock／工作流／冻结报告不动，六项回传及 STATE 历史正文保留。复用既有 PG17.11 本地依赖，无安装；MJS 语法检查通过。先加 G10、未改 SQL：9 pass／1 fail，55P03 锁超时、exit1、8343.999375ms；再只加 deny-only 预筛：**G01–G10 10 pass／0 fail／cancelled／skipped／todo，exit0、7523.619799ms**。两轮均 cleanup_confirmed=true、timed_out=false；最终 PG170011、TCP 空、fsync／sync on、hook_connections=0、network_denials=0。250ms 是新反例的锁等待界限，不是完整调用耗时或真实 Auth 超时证明；原 G07 继续核匹配者锁后见撤销及 RPC 持锁到 COMMIT。另做有界结构／链接与范围保持／暂存字节／Git/PR 核对，具体结果以实际命令及交付评论为准。因候选 SQL 改变才运行相关 G 套件，不累计前置通过数；V／H／D／R、P01–P12／真实 Auth／托管集成／恢复／CI 均不运行。workflow424704588 维持 disabled_manually，两次 CI 许可已消费，无第三次运行。
- **未访问与未放行：** 本次无连接器调用、完整配置／用户／会话／业务／记忆／JWT／JWKS／key／Secrets／日志／账单读取，无登录／刷新／端点补探、管理员联系／工单、云写入、账号／session／Hook／角色／函数／资源／binding 创建、费用／部署／Ready／合并。Worker20／Vercel12 未动且不可转移；十一操作、独立加密备份／E01/E03/E04/E07、整个 PI-1／PI-2 与真实服务仍未验收，单一伙伴／壁纸世界及同一受治理云端记忆目标不变。
- **交付与下一步：** 父提交 `0ced9ec7916c43a1e8f308352961faac48248f40`，仅固定 `arena/ea1d33df-alaxee-personal-intelligence` 独立修复提交／推送，经原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN／Draft／base main／无父 PR 评论交付，保留原正文；最终 SHA／远端／检查以实际回读为准。按用户要求集中在实际检查点／需决定处汇报，不为普通步骤重复索批。此次修复不消除原生当前性、有效事务／权限与安全取证渠道阻塞，不把本地 10 项或 Hook「未配置」当作上线理由；目录／健康及两次 CI 许可仍已消费。技术判断由 Agent 负责；必要依据充分后才提出具体云端目标／改动／验证／失败停点并取得对应批准。未知继续关闭，不追加同目的报告／本地分数，不让用户猜内部参数，不创建主体／启用 Hook／API／部署。

## 前置单 DO 凭据保管检查点（2b1e3ff，历史）

> 以下完整保留原检查点；其“下一步审查／没有真实 Auth 元信息读取”等描述属于当时。当前仅新增上方这一次明确获准的 Auth 健康元信息与文档收口，不追认配置／凭据／会话／云写入准入，不续用目录、健康或 CI 许可。

> 当前检查点：已实现[默认关闭的内部单 DO 凭据保管候选](services/memory-api/credential-custody/README.md)，状态仍为 **`LOCAL_SYNTHETIC_ONLY`**。官方本地 workerd／真实 SQLite 的 **V01–V10：10 passed／0 failed，exit 0，cleanup_confirmed=true**；覆盖全部取得入口 gate、refresh 前 durable pending／sync、整套新密文／递增版本落盘后发布、实际 SQL 写入中止、在途进程终止后同一 pending 阻断重试。无公开 token／管理 RPC、生产交接或云资源／部署，**`HOSTED_ADMISSION_NOT_ESTABLISHED`**、真实服务／恢复／PI-2 关闭状态不变。

## 当前唯一工作单元：内部单 DO 凭据保管（本地实现与定向验证完成；真实启用未准入）

- **明确批准：** `managed_gateway_credential_custody_local_act → approve_local_credential_custody` 覆盖官方本地 runtime、合成凭据、必要实现／验证与原 Draft PR 交付，不需重复批准。本次是前置共享项目签发根候选的内部模块，不是独立根 P01 的等价替换、第二调用／token 服务或新供应商；不存记忆、不改原适配器、PI-1.4–1.6／读取 SQL／P01／冻结报告。
- **实际实现：** 新 `services/memory-api/credential-custody/`，固定 `managed-gateway-credentials.v1` 单对象 ID／binding，缺配置或新空存储均关闭；仅 `credentials()` RPC 返回 access bearer 与 publishable routing key，HTTP 404，没有 enrol／reset／admin／alarm。AES-256-GCM 整套 access＋refresh envelope、版本／期限／精确配置 tuple binding AAD；静态公钥 ES256／严格 JSON 验证指定 issuer／subject／session／generation／epoch，JWT exp 而非 Auth metadata 为准。真实首个 session／可信登记、安全交接和 Secret 生命周期没有实现；host-only seed 仅是本地测试权限，不是生产接口。
- **生命周期与不确定性：** 所有取得入口和完成写入经短 `blockConcurrencyWhile` gate，Auth I/O 不持 gate；条件 SQLite 原子 pending／base version／tuple binding／随机 op 先 sync 才发一次固定 refresh POST，pending 时并发不发旧 JWT。完整 EOF／元组／签名验证后条件保存整套新密文、version+1 并 sync，发布前再查状态／期限。超时／丢响应／中止／重建不清 pending、不盲重试；激活后本地发布失败尝试持久隔离，隔离写失败则停止本对象，不能宣称未知写已持久。DO pending 不是数据库／全局撤销，epoch 与凭据版本不同；无跨 DO／Auth／PG 原子提交／exactly-once／旧快照防回滚保证。
- **实际验证：** 9 个新 MJS 语法检查；`NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node services/memory-api/credential-custody/verify.mjs` 最终 V01–V10 全通过，failed/cancelled/skipped/todo 均 0、TAP 17910.246583 ms、exit 0，cleanup_confirmed=true／timed_out=false。12 个并发取得在 pending 时均拒绝；成功后新 runtime 解封完整 version 2 集；实际 SQLite RAISE(ABORT) 分别阻断 pending／completion，旧密文与元信息未半写；迟到结果不覆盖隔离；定时 abort、真实终止在途 workerd 后同一 pending/op 重建、篡改／换配置／disabled 锁存、流式 EOF／溢出／停滞均覆盖。22 是 synthetic refresh 调用次数，不是测试数或真实 Auth 请求；network_denials／unexpected_outbound／open_runtimes 全 0。开发期装载／RPC 驱动／redirect 兼容错误及 eviction 不能中断的失败如实保留于新说明，未删／放宽断言。旧 G／H／D／R／P／恢复套件与 CI 不重跑、不累计通过数。
- **工具与本地边界：** 子包精确固定 jose6.2.17、Miniflare4.20260730.0／workerd1.20260730.1、esbuild0.28.2；已公开 npm 无脚本／audit／fund 安装 32 packages，原父包与身份依赖／lock 不改。测试清空环境，自有 0700 HOME／临时状态与标记；无路由的本地 driver 在 workerd 内调用真实 DO RPC，不是 public token endpoint。官方 dispose 终止本次自有 workerd 后才重建 SQLite；最终自有进程组／目录清理已确认，不对其他进程或云端全局残留作声明。
- **严格证据与权限停点：** 本地 workerd／SQLite＋合成 JWT／Auth transport 不是托管持久复制／PITR、物理磁盘／复制失败、真实 Auth／Hook／native-session 当前性、PostgREST／业务 HTTPS／事务配置或生产凭据 handoff。没有真实 Auth／用户／会话／业务／记忆／配置／JWT／JWKS／key／Secrets／账单／日志读取、目标探测、云资源／binding／账号／session／Hook 创建、费用／部署／Ready／合并。已消费的目录读取与两次 CI 不续用，workflow `424704588` 回读 disabled_manually／总 runs 2，原 PR 正文 hash 保持；Worker20／Vercel12 未用且不可转移。独立加密备份／E01/E03/E04/E07、旧执行者排除、十一操作与整个 PI-1／PI-2 仍未验收。
- **交付与下一步：** 父提交 `920790364770c3a9a6c95c1cc8959e2561e39f33`，只在固定 `arena/ea1d33df-alaxee-personal-intelligence` 独立提交／推送，经原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN／Draft／base main／无父 PR 评论交付、保留原正文；本次最终 SHA／远端状态以实际 Git／PR 回读为准。下一项集中审查真实签发／native-session 当前性、可安全核对的有效托管事务配置、最小可信初始交接与故障处置准入；不再为数量重跑旧组件，也不自动开启真实访问／资源动作，所需新边界须对应批准。单一伙伴／壁纸式世界与同一受治理云端记忆目标不变。

## 前置托管 Auth 网关 SQL 候选检查点（9207903，历史）

> 以下完整保留前置检查点；其中“Durable Object 仅设计／未运行”等描述当时状态。新的默认关闭本地凭据模块以上方与专项说明为准，不追认云端／真实 Auth／生产交接准入，不续用旧目录或 CI 许可。

> 当前检查点：已完成[托管 Auth 网关本地候选](services/memory-api/MANAGED_GATEWAY_CANDIDATE.md)，状态 **`LOCAL_SYNTHETIC_ONLY`**。受限 Hook、可信服务 subject／指定 session／generation／epoch 登记与原 get/search 同事务前后 gate 已实现；临时 PG17.11 的 G01–G09 **9 passed／0 failed，exit 0，cleanup_confirmed=true，network_denials=0**。共享项目签发根仅作为不同新候选批准，不替换原独立根 P01。真实 Auth／PostgREST／Durable Object 未运行，原 `HOSTED_ADMISSION_NOT_ESTABLISHED` 与真实服务／PI-2 关闭状态不变。

## 当前唯一工作单元：托管 Auth 网关本地候选（实现与合成验证完成；真实接通未准入）

- **批准与范围：** 用户选择 `managed_gateway_candidate_local_act → approve_managed_gateway_local_slice`，允许仓库 Hook／服务 session 和 generation／credential_epoch 登记、当前网关在同一 get/search RPC 内先核验再信任 p_identity、必要真实临时 PG 合成验证及原 Draft PR 交付。共享原生 Auth 签发根作为独立新 profile 接受，不能删改 P01、401→403 或宣称与原双根等价；不引入假 token 服务／第二调用服务。
- **实际实现：** 新 `services/memory-api/sql/managed-gateway-fixture.sql` 仅在原新建 PG17.11 夹具及双 fresh 标记下安装。profile=`supabase-auth-managed-read.v1-candidate`，入口 `pi1_mgw_rpc_v1.read_dispatch`；专用服务登记默认 disabled／isolated，Hook 不从 metadata 授权，新 session 不自动提升。当前 login／role／claims／登记／合成 native-session gate 在原 run_read 前后执行，业务 SQL 原样复用；本地登记共享／排他事务锁序列化到 COMMIT，状态／绑定变化强制递增 epoch，禁止倒退／清表重置，停用重启不复活旧 claims。旧 wrapper EXECUTE 只在该一次性新数据库中撤销，未改旧源／真实项目。
- **实际验证：** 新 `managed-gateway.test.mjs`／`verify-managed-gateway.mjs` 复用既有 start/reset/cluster／get-search 样本，无新依赖／lock／安装。最终实际命令与失败修复历史见候选说明；最终 TAP duration 7454.952767 ms，9 passed、failed/cancelled/skipped/todo 全 0，exit 0，清理确认／未超时。覆盖 Hook／ACL／默认关闭、旧未过期 claims 撤销替换、错误角色／隔离级别／claims／旧入口、等待时登记撤销及持锁到 COMMIT、业务锁等待期间投影撤销／过期后的末尾拒绝与游标／绑定回滚、本地 epoch 防复活。原 seed 四条管理员绑定完整保持，authenticator 绑定为零；不是删断言配通过。原 H／D／R／P suites、CI、恢复实验不重跑，不合并历史通过数。
- **严格证据边界：** Hook 事件和 request.jwt.claims 均为测试注入 JSON，native 表是合成投影而非 auth.sessions；无 JWT 签发／验签、Auth server、PostgREST、HTTP／TLS／云验证。登记锁不代表平台 Auth 写入配合；末尾复核之后到 COMMIT 的真实原生撤销竞态未证明排除。受限角色 ACL／本地 COMMIT 不替代托管有效配置、实际旧入口排除、独立当前头／恢复防复活。原适配器默认关闭且仍绑定原 profile，本候选未接 runtime；十一操作与整个 PI-1／PI-2 未验收。
- **凭据生命周期仅设计：** 一个 Cloudflare 原生稳定 ID Durable Object 持久串行管理网关凭据，不存记忆／不替代权威 PG／不引第三供应商。外部 refresh 前先持久 pending，确定新凭据落盘后才发布；任何丢回复／重启／限额／持久写入未知保持 pending／isolated 并停止，不盲重试旧 refresh 或发放旧 access。DO 状态不是数据库撤销；全局停用仍需可信登记递增 epoch 并确认提交，跨 DO／Auth／PG 无原子事务。未写 DO runtime、创建资源／binding／Secret、读权益或证明 exactly-once／永久免费。公开会话／Cloudflare 状态与定价依据见候选说明。
- **权限、交付与下一步：** 本单元没有真实项目／Auth／用户／会话／业务／记忆／配置／JWT／key／Secrets／账单／日志读取，没有目标端点探测、云写入、账号／session／Hook／资源创建、费用／升级、部署／Ready／合并。一次目录许可和两次 CI 许可继续已消费，工作流维持 disabled_manually，不触发第三次；Worker20／Vercel12 未用且不可转移。父提交 `65364cbc8afe973e55e26c553888b83779bf8003`，固定 `arena/ea1d33df-alaxee-personal-intelligence` 顺序独立提交，沿用原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN/Draft/base main/无父 PR，保留原正文；本单元 SHA／交付评论以实际 Git/PR 回读为准。下一步集中审查真实签发／session 当前性、可安全核对的有效事务配置与最小 Auth／权限／凭据生命周期准入，不继续为数量重复组件测试；任何真实访问／资源动作须对应具体批准，独立加密备份／E01/E03/E04/E07 和真实服务仍关闭。

## 前置托管 HTTPS/RPC 准入复核检查点（65364cb，历史）

> 以下完整保留前置检查点；其中“本轮／下一步／尚未实现”描述当时状态。新的仓库内候选已在上方收口，不追认真实 Hook／服务／云配置准入，也不续用前次目录或 CI 许可。

> 当前检查点：已完成[托管 Supabase HTTPS/RPC 签发与配置准入复核](services/memory-api/POSTGREST_READ_INTEGRATION.md#hosted-admission-review)，状态 **`HOSTED_ADMISSION_NOT_ESTABLISHED`**。用户新批准一次限定只读核对，实际基本列表／唯一专用目标详情／1 条系统目录 SELECT 已完成；专用网关与 executor、三个候选 schema、八个具名函数及五个具名表均不存在，托管实际事务配置仍未知。原生 Auth Hook 有自定义 role 输出的固定公开源码依据，但与本地双签名根夹具不等价，未采用／启用。新只读许可已用完，无 Auth／对象／Data API／Secrets／部署改动，真实服务／PI-2 继续关闭。

## 当前唯一工作单元：托管 HTTPS/RPC 准入差异复核（限定读取完成；云接通仍未准入）

- **批准与实际访问：** 前置仅公开资料／仓库复核，不续用已消费许可；用户选择 `hosted_rpc_admission_metadata_read → approve_hosted_metadata_once` 后，新执行 list_projects、唯一匹配且与 Start 分离的 get_project、execute_query 各 1 次。最后是 1 条只读系统目录 WITH…SELECT，返回 1 行聚合，未追加查询；仅已知候选对象／相关角色与权限、限定默认授权、14 项白名单参数。不是“数据库访问 0”，也不是 Auth／业务／记忆读取、资源或配置写入许可。原一次元信息许可及本次新许可均已用于各自核对；不再库存扫描，不将连接器开启当续期。
- **新的实际事实：** 管理元信息 ACTIVE_HEALTHY／PG17.12，目录 server_version_num=170012；不是 Auth/PostgREST 版本、费用或长期可用性。两候选角色／三个候选 schema／八函数／五表匹配为 0，null/空权限不计通过，不推断整个项目为空。authenticator 可登录、NOINHERIT，无 superuser/BYPASSRLS/建角色/建库/replication；仅观测到对 anon/authenticated/service_role 三条直接 SET 成员边，均无 INHERIT/ADMIN option，不擅自撤销平台角色。service_role 的 BYPASSRLS=true，不能代专用网关。默认授权按创建者不同：postgres 返回的 4 行仅自身，supabase_admin 的 public 三类默认授权仍含内置 API 角色；不是既有对象暴露或全库安全判定，不照抄 GRANT ALL。
- **仍未知的有效配置：** 14 个安全参数在此次连接会话全为 null、限定持久白名单设置 0 行，不能据此推定实际 REST 默认值／可修改性。公开 Management API v1 的 PostgREST GET 响应类型含可选 jwt_secret，故未调用，未先取秘密再过滤输出；连接器无限定配置读取工具，未借完整 Auth 配置或业务端点补探。Data API 开关／暴露面、实际事务结束／偏好覆盖、完整旧入口排除仍未知且未改。公开 PATCH 所列字段不覆盖夹具的全部信任／事务开关；上游 14.18 的 db-tx-end 标记不可重载，默认 commit 不是目标实测。
- **签发差异与工程建议：** 固定官方文档确认托管 signing key 不可任意导出，publishable key 不是专用 role 签发器；不把项目签名私钥放宿主、不导入／轮换 key、不用 service_role 绕过。另核官方 Auth v2.197.0 固定源码：Hook 输出 role 只校验 string，随后由同一项目 JWT 配置签名，要求 session；输入枚举不能用于否定自定义输出。原生 Hook 是值得评估的现有平台内候选，**不是目标已支持／已启用，也不是独立签发根**。原 P01 的用户 signer 拒绝与该共享根路线不同；不改／删测试追认等价。服务主体／可信 allowlist、刷新凭据保管与轮换、在信任 p_identity 前的网关当前登记／epoch 撤销 gate 都尚未实现，未过期 JWT 不因停刷新就证明立即失效。这些实质 Auth／安全变化待集中具体方案与决定，不直接上云或要求注册另一平台。
- **文档／验证范围：** 本轮只更新 integration 报告、模块 README 的前向链接与本检查点，共三份 Markdown；父提交 `c95bc161ed6516adb2f233e5abccdea31d7194fa`。公开源码仅内存读取／核 size、Git blob 与 SHA-256，不安装／执行／提交 vendor 内容。实际 git diff --check 与 `HOSTED_RPC_ADMISSION_DOCS_BOUNDED_QA_PASS` 通过：三路径／三处增量本地链接、UTF-8/LF/0644、隐私形状、完整旧报告与 README／原 STATE 后缀、原 PR 正文及停用／总 run 数 2 回读相符；不新建运行报告／通过数，不重跑 H/D/R 或未执行的 P01–P12，不启动 PG/PostgREST/Auth/TLS。原实现、SQL、fixtures、依赖／lock、工作流与冻结报告不变；两次 CI 的 skip／执行前准入阻止及 workflow disabled_manually 状态不变，无第三次许可或触发。
- **权限／交付／下一步：** 本次未读 Auth schema／用户／会话／业务／记忆、完整 Auth 配置、真实 JWT/JWKS／key／Secrets、日志／账单或 Start 内容；报告不提交实际项目 ref／host／组织 ID／连接器原始输出。无业务端点探测、云写入、资源创建、升级／付款、部署／Ready／合并，Worker20／Vercel12 仍未用且不可转移。下一项集中审查一个网关签发及托管 profile 的具体安全映射／失败关闭方案，不继续同目的组件测试或盲跑 CI；实际 Hook／主体／角色／函数／API／Secrets／部署仍须对应批准。独立加密备份／恢复 E01/E03/E04/E07、十一操作、旧执行者排除和整个 PI-1／PI-2 未验收。固定 `arena/ea1d33df-alaxee-personal-intelligence` 顺序独立提交／推送，沿用原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN/Draft/base main/无父 PR，保留原正文；最终 SHA／评论以实际回读为准。

## 前置 P10 HTTP 夹具修复检查点（c95bc16，历史）

> 以下完整保留前置检查点正文；其中“本轮／下一步／元信息许可已消费”描述当时状态。当前新获批的一次目录读取已完成且用尽，最新准入结论以上方及 integration 报告 §7 为准，不追认云接通或扩大历史授权。

> 当前检查点：按用户“继续”和既有低风险仓库委托，[复现并修复 P10 原始头数组缺 Host 的假阳性](services/memory-api/POSTGREST_READ_INTEGRATION.md#http-wire-host-fix)。提取测试专用 HTTP wire、补 Host 并保留原始重复头；P10 加合法 raw-array 先成功的正向对照。本地无数据库 HTTP 组件 **H01–H04 4 passed / 0 failed，exit 0，cleanup_confirmed=true**；不等于 P01–P12 / TLS / PostgREST 通过。两次 CI 的前次 skip／第二次计费限额准入阻止记录保留，workflow 仍 `disabled_manually`，本轮未触发第三次任务。原 D01–D20 证据和真实服务/PI-2 关闭边界不变。

## 当前唯一工作单元：实际 PostgREST 合成集成（P10 HTTP 夹具缺陷已修复；实际 PostgREST 执行仍阻塞）

- **本轮具体修复：** 原 raw headers 数组无 Host，P10 可能只因 Host 不符返回 400，未验证重复 profile 拒绝。已核固定 Node v22.22.3 源码，并先以原行为实际复现 H01 的 `400 !== 200`（H01/H02 合计 1 pass / 1 fail），再只补缺失 Host、不合并重复头/不改调用方数组。新 `postgrest-http-wire.mjs` 从原 fixture 提取同一 wire，供原 PostgREST fixture 与独立无 DB 测试共用；P10 增合法数组返回 200/真实精确记录的正向控制后，再检查重复 profile 不转发。P10 整条尚未运行；没有删断言或用 probe 文本伪造数据库响应。

- **取消不可行的文件交接：** 用户报告上传 `.tar.xz` 被聊天拒绝，未收到发行包；此前“下载后上传即可”的交接有误，已撤回；不再要求搬文件/改后缀/转码绕过限制。已核官方 v14.18 候选的来源与元信息摘要，但本环境到发行包只观察 HEAD 302，未跟随到允许主机范围外、未获取/校验包字节或执行；同名 npm 包是第三方包装器，未采用。无新增依赖、现有库输入或云端操作。
- **CI 历史批准的准确边界（两次均已用尽）：** 仅必要的 Actions 额度/超额付费开关汇总元信息，不读账单明细或其他项目数据；先确认零新增费用，才可在当前仓库用官方固定组件/新临时合成库运行标准 Linux CI，最多一次/10 分钟、不自动重跑。不给项目 Secrets/真实云数据，不付费/升级/部署/合并，不把一次 CI 改成常驻服务/另一平台、真实数据库接通或旧 Worker/Vercel 预算。
- **权限与费用证据：** 既有列表 GET 200／total_count=0，设置接口 GET/HEAD 403 要求 Administration read。用户后续页面确认仓库允许运行、应用 Actions/workflows 已读写，故不再申请管理权限/换身份或用无效执行请求试探；实际 enable/disable 现已可用。用户明确无付款方式；按固定官方规则，包含用量耗尽即阻止，不把已用金额当余额，也不把 Free 本身当硬停。本次实际收到计费／限额准入拒绝，但具体原因未确诊；没有请求私人账单/其他项目用量，不存金额/付款信息，不更改预算/付款设置，不再盲目触发探测。
- **本次实现：** 新增真实 PostgREST fixture / P01–P12 / 白名单 CI launcher 和一次性 workflow，另有[独立报告](services/memory-api/POSTGREST_READ_INTEGRATION.md)。官方 14.18 发行包须核固定大小/hash/成员；复用不改 PG17.11/PI1.4–1.6/原 SQL/SDK/校验器/锁，实现分别使用用户/网关两套临时 ES256 key。待验路径为固定逻辑 HTTPS origin 经当次 CA/hostname 验证、私有 Unix socket 测试入口转发真实 HTTP 至 PostgREST；本次尚未执行，不是成功响应证据、生产入口或实际 Supabase/Worker 接通。
- **第一次尝试（历史）：** 触发提交 `6e7acdaa2d1bb21cff8ea82dd427eb03e20de778`（父 466082d），push run `44689907917` / attempt=1 / completed+skipped；job/check `136132961953` 的 runner_id/name=null、steps=[]、annotations=[]。原 job if 对完整提交说明做 subject 字符串等值比较，平台追加 Co-authored-by 后不匹配。这是我的触发条件缺陷，不是额度拒绝、用户设置错误或测试通过。停用后以 `8da034e` 修正前缀 + checkout 后精确 subject / before-SHA 绑定；当时未自动续跑。
- **第二次尝试（本次许可已用 1/1）：** 用户再次明确“允许”后，提交 `3d99f22e95486e2b18e8d8a8ebdafcd9dfd3f38c`（父 `8da034eb7255f8609c716ac9d8b131f035ea5936`），4 路径、+24/-14；只更新新 marker `pi1-postgrest-synthetic-02` / before-SHA / launcher sentinel 及两份状态文档。实际 enable 回读 active、一次 push 产生 run `44691676945` / attempt=1 / completed+failure；job/check `136138716961` 的 runner_id=0、runner_name 为空、steps=[]。唯一 failure annotation 说 job 因近期付款失败或支出限制未启动，这是通用计费／限额提示，不是实际付款失败/额度为零的证明；没有 `POSTGREST_SYNTHETIC_RESULT`。本次 runner/步骤/依赖安装/发行包下载校验/PG/PostgREST/TLS/P01–P12 执行均为 0，不是合成测试失败或通过。
- **实际停用：** 观测后对 workflow `424704588` 执行 disable PUT，首个 GET 尚为 active，后续独立 GET 已确认为 `disabled_manually`，不把成功写请求当最终状态。总 run 数 2、两次各有明确许可、实际测试执行均 0；未调用 rerun/dispatch，当前无第三次许可。不清理无关既有资源、不声称全局静止。
- **验证与剩余边界：** 两次 CI 准备/结果/停用回读检查保留。当前四个改动／新增 MJS 语法检查通过；`node --test --test-reporter=tap --test-timeout=5000 services/memory-api/postgrest-http-wire.test.mjs` 最终 H01–H04 4/0/0/0/0、exit 0、138.988049ms。只使用一个自有私有 Unix HTTP socket，核 raw-array Host/重复 profile 到达 handler、原响应完整性/字节预算、非自有 socket 发送前拒绝；修复前后都 cleanup_confirmed=true、connections/network_denials/parser_errors=0。六路径/链接/历史保持、wire 主体提取前后逐字比对、P10 外原字节、原 PR 正文和停用/总 run 数 2 回读通过 `POSTGREST_HTTP_HOST_FIX_BOUNDED_QA_PASS`。无安装、PG/PostgREST/证书/TLS/外部目标；不把组件方法算为 P suite。生产适配器/SQL/SDK/lock/原 PG与身份 fixture/CI/旧报告不变，D01–D20 / R01–R16 不重跑/累计。真实服务/独立当前性/备份恢复/旧云执行者排除/PI-1/PI-2 未验收；Supabase 元信息许可已消费、Data API 未核/未改，Worker20/Vercel12 仍 0，Start/个人站点不变。
- **交付与停点：** 本轮只改 PostgREST fixture/P10，新增共用测试 HTTP wire/定向测试，加本状态和报告，共六路径；父提交 `985a32de739c703d7221c9852a460ecc8db2d8db`。沿用原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) OPEN/Draft/base main/无父PR、原正文不改、固定分支独立提交/推送，不 Ready/合并/部署；最终 SHA 以回读为准。没有第三次 CI 许可，不 re-enable/rerun/dispatch、不改 workflow，不重问 Free/无付款方式、不加付款方式/预算、不换执行平台或接真实 Supabase；实际 PostgREST 验证仍须可用执行条件及对应新许可，不把同单元仓库修复当运行／云数据／资源授权。

## 前置单事务 SQL 检查点（1630121，历史）

> 以下完整保留前置正文；原 20 项 SQL 实库结果仍有效，后续 CI 条件批准和实际 403 停点以上方及说明第 6.1 节为准，不扩张任何历史许可。

> 当前检查点：已完成[get/search 单事务 SQL 合成切片](services/memory-api/SQL_READ_BACKEND.md)：原严格解码/ES256/官方 SDK → 测试专用进程内桥 → 真正以候选身份登录的新临时 PG17.11 → 单函数读取与实际 COMMIT → 原响应校验。**D01–D20：20 passed，failed/cancelled/skipped/todo 全 0、exit 0，cleanup_confirmed=true。** 不再是手写 DB 成功响应；仍未运行 PostgREST/真实 HTTP/TLS/云端，不是生产迁移或正式安全 profile 验收。原适配器默认关闭，真实服务/PI-2 仍关闭。

## 当前唯一工作单元：单事务 SQL 与当前授权合成集成（仓库实现/本地验证完成；实际 PostgREST 与云准入待办）

- **范围与实际实现：** 按既定云端主线/低风险持续委托，仅在 `services/memory-api` 新增 SQL overlay、专用桥/测试/launcher/说明，并补 package script、README 与本检查点，共八路径；原 PG17.11 harness、PI-1.4/1.5/1.6 SQL、API/验签/适配器/客户端及所有旧报告/lock 保留。只自行新建私有 Unix socket 临时库，TCP 监听空、fsync/synchronous_commit on；没有新依赖/下载、现有目标输入或可部署 listener。SQL guard 限本地合成目标，不能粘贴到云端或迁移目录。
- **权限/读取/分页：** 候选 `authenticator` NOINHERIT → 专用 gateway invoker → 受限非登录 executor；新增五表 FORCE RLS，runtime 无表/旧入口/提权权限。一个函数完成当前 Owner/Actor/Client/Session/credential_epoch/Grant、scope/purpose/destination、查询/游标、epoch/墙钟复查与清三类保护绑定。数据库存不含正文的随机游标 hash/绑定/期限/代际；256 KiB 整记录预算、跨实例分页，Owner 级事务签发锁使 256 条容量上限在并发下成立。其余九操作关闭，来源授权/真实恢复未实现。
- **实际修正与事务边界：** 旧清理函数因固定登录名 RLS 删除零行，已由新 executor 按新保护策略清理且逐项 ROW_COUNT=1，不放宽旧规则。单 RPC 的 statement_timestamp 不推进，补 clock_timestamp 转换 gate；实际 Owner 锁等待后的 Grant/Client 撤销、Grant 到期及游标锁等待后的 Session 到期均拒绝。桥只在实际 COMMIT 后交响应；D18 显式回滚、D19 实际 COMMIT 后测试丢回复、D20 真延迟 COMMIT 故障均已覆盖，不自报 committed:true/重试/伪造回滚。函数内 gate 不证明任意提交/回复延迟后仍有效，不追认原发布保证全链路等价。
- **验证与复用：** 三个新 MJS 语法检查和 `node services/memory-api/verify-sql.mjs` 最终 20/0/0/0/0、exit 0、network denials 0、cleanup_confirmed=true/timed_out=false。网关 token 明确为未签 fixture，用户断言真实签名/验签，SQL 实际结果以文本取出防精度丢失；进程 tripwire 不是 OS 隔离。首轮 10/10 及整文件 10 秒时限导致 19/1 cancelled 的开发期失败和仅自有残留清理均如实记录于新说明；现每项 10 秒/文件 60 秒/外层 90 秒。前置 R01–R16/客户端/旧 suites 不重跑、不累计通过数，不写机器报告。
- **权限/停止点：** 无连接器、云 SQL/目标 HTTP、真实 Auth/业务/记忆/Secrets/账号/账单、外部资源/配置/费用/部署/Ready/合并；旧入口排除只发生于这个新本地目标。限定元信息许可已消费，Data API 当前状态仍未知/未改，Worker20/Vercel12 仍 0。`synthetic_only` authority 不具独立当前性/恢复准入，静态验签 flags 仍 false；Start/个人站点与单一伙伴/壁纸世界方向不变。
- **下一步与交付：** 只补实际 PostgREST、受控网关身份及入口的合成集成/准入，不再加调用器或泛化供应商比较；新增依赖/资源、真实目标更广 ACL/配置读取、角色/函数/API/Secrets/部署等实质决定先集中说明并取得对应授权。独立备份/恢复 E01/E03/E04/E07、旧执行者排除和整个 PI-1 仍未通过。父提交 `30ddb9c0c510e2572481b80f8a7776f01b079571`，仅固定 `arena/ea1d33df-alaxee-personal-intelligence` 独立提交/推送及原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)交付，base main/无新父PR；精确 SHA/状态以实际回读为准，原 PR 正文不改，不 Ready/合并/部署。

## 前置官方 SDK 适配器检查点（30ddb9c，历史）

> 以下完整保留此前正文；其中“SQL 未实现/下一单元”等只描述前置时点。当前本地 SQL 结果和仍缺的真实 PostgREST/云准入以上方及新说明为准，不扩大任何历史许可。

> 当前检查点：已交付[默认关闭的 get/search RPC 服务端边界](services/memory-api/README.md)，采用精确固定的 Supabase 官方 `postgrest-js@2.119.0`，复用原严格字节/DTO/ES256 验签，只作一次受限 RPC；不是新增调用器或已部署服务。**R01–R16：16 passed，failed/cancelled/skipped/todo 全 0、exit 0；真实 SDK/解码/验签＋注入 HTTP，未连接 PG/云端。** SQL、实际当前授权/撤销、分页与 COMMIT 仍未实现/验收，新数据库身份只是候选，默认禁用，真实服务/PI-2 关闭。

## 当前唯一工作单元：官方 SDK 读取 RPC 后端边界（仓库实现已完成；数据库切片待接通）

- **范围与实际实现：** 依既定云端方向与低风险持续委托，仅新建 `services/memory-api` 模块/测试/说明/独立 manifest+lock+ignore，并前置本检查点；不重新选供应商、加客户端/第二服务或修改旧契约。完整 bytes 同步快照→原解码/校验→原静态公钥 ES256 身份断言→固定 schema/function 单 POST→有界 EOF/严格响应→原 DTO；凭据独立、每次验签后由可信回调取得，不从请求取 Owner/网关权限或把用户 JWT 写入 DB 参数。其余九操作关闭；非空来源/证据/verification_at 整条失败，不裁剪成成功。
- **组件与限制：** 安装精确 `@supabase/postgrest-js@2.119.0` + 唯一传递依赖 `tslib@2.8.1`，禁 lifecycle/audit/fund，只访问公开 npm；旧 Ajv/jose 已存在未重装。选版按已核 2026-11-17 截点，不宣称之后最新。SDK 原有默认重试、text/JSON.parse 与 404 标准化不直接采信：双重关闭重试、一次发送门、SDK 前严格完整解码；只收相关联 HTTP200 RPC 标量，404/断流/超时不得冒充 NOT_FOUND/空结果。暂复用 256 KiB decoder，不声称服务端 1 MiB 或 Worker bundle 兼容；没有改选 Node 宿主。
- **身份/事务候选与停止点：** `supabase-https-rpc-read.v1-candidate` 明确 PostgREST 登录/事务网关 role/definer 与用户断言分离；本地拒绝通用 service_role/authenticated/anon 网关形状，但这不是网关验签/实际 ACL。未来须在**一个 RPC 事务**完成用户当前登记/Owner/Actor/Client/session/Grant/epoch、查询/游标/复查和绑定清理；不能套旧 session_user、把多 RPC 当事务或让函数自报 committed:true。实际角色、受控凭据签发、SQL/事务结束配置与旧执行者排除未核/未实施，候选不是正式安全保证替换；这些必要决定集中处理后才可云接通。
- **验证与纠正：** 两个新 JS 语法检查及新测试最终 16/0/0/0/0、exit 0，网络 tripwire 0。首轮 11 过/5 失败均为新合成样本前置 schema 断言（user_confirmed/evidence 和 verification_at 依赖）；修正测试构造并保留原 schema/断言后完整通过。覆盖实际 SDK 请求生成、真实验签拒绝/过期、凭据误用、完整 DTO/字节/EOF、固定失败/无重试、迟到响应与未结算本地容量；不把转发的错误当 SQL 越权/撤销/COMMIT 证据。未跑旧 suite/PG harness/runner、改冻结报告或写新机器报告；旧源/SQL/锁/历史状态正文保留。
- **权限与下一步：** 本轮无连接器/目标 HTTP/数据库 SQL、真实 Auth/记忆/Secrets/账号/账单访问，无云资源/配置/费用/迁移/部署。此前限定元信息许可已消费；Data API 状态仍未知/未改，Worker20/Vercel12 仍 0。下一只落实单事务 DB 函数与当前授权合成集成，不再增加调用器或拿注入响应说后端完成；更广 ACL/可达入口、网关签发/新角色/函数、API 设置/Secrets/部署仍须具体权限，独立备份/恢复 E01/E03/E04/E07 与旧入口隔离不省略，Start/个人站点不动。
- **交付：** 仅七路径，父提交 `0e95a912588c03b12c18f62239ff6def33b445ae`，固定 `arena/ea1d33df-alaxee-personal-intelligence` 独立提交/推送，沿用原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)，base main/无新父PR；精确 SHA/状态以实际回读为准，原 PR 正文保留，不 Ready/合并/部署。

## 前置限定元信息检查点（0e95a91，历史）

> 以下完整保留原正文；其中“没有后端代码”描述此前元信息单元。当前仅有上述默认关闭模块，仍没有 SQL/云端接通或新权限。

> 当前检查点：已按 `memory_backend_metadata_read → approve_scoped_metadata` 完成一次[限定云端元信息核对与精简后端范围收敛](docs/architecture/PI_1_CLOUD_LOCAL_ARCHITECTURE_DECISION.md#7-后续核对精简部署但不省略必要保护)。只读取项目列表、唯一名称匹配且与 Start 分离的目标详情，以及该目标 **1 条只读目录 SELECT**；已知旧探针命名空间／两角色不存在，原九个 runtime 函数名匹配数 0，相关权限项 null 不记通过。**这不是全项目空库／API 配置／真实 Auth 或 Memory API 验收。** Data API 当前开关未核实，保持此前不得自行开启的约束；没有后端代码／云配置变更。真实服务／PI-2 继续关闭。

## 当前唯一工作单元：获批限定元信息核对与最小后端范围收敛（已完成；新后端 profile 待具体决定）

- **最新目标与范围：** 用户重申应优先简单稳定、适配和扩展方便、易维护升级，同时明确这是建议而非强制最少组件数；工程判断仍由 Agent 承担。已说明旧约束要求 Data API 保持关闭、旧 SQL 身份不能原样当 PostgREST 身份后，用户通过 `approve_scoped_metadata` 批准一次云端限定只读核对，不是开启 API／修改权限／创建资源／部署许可。常规授权仓库工作自主继续，不反复比较云本或加调用器。
- **实际只读动作与结果：** 先读取 Supabase 工具目录，再调用 list_projects、仅对唯一匹配本项目且与 Start 分离的目标 get_project、execute_query 共三次操作；最后一次为 1 条无副作用的已知隔离 schema／两角色／九函数名／三表权限目录 SELECT。管理元信息报告 ACTIVE_HEALTHY／PG17；已知 namespace、owner/runtime 两角色均不存在，匹配函数 0，权限依赖缺对象故为 null，不当最小权限已通过。未据此推断项目全部对象或实际 API 开关，也未读业务／记忆正文、Auth 配置／目录／用户／会话、密钥／Secrets、日志或账单；未进入 Start／其他项目。授权已消费于该有限核对，不扩为后续库存扫描。
- **真正需要处理的后端差异：** 原 probe guard 固定 session_user，旧只读 SQL 还绑定精确 backend／transaction／gateway；PostgREST 不会因为使用 SDK 就满足这些身份。原 raw HTTP／TLS callback 观察与官方托管边界也不能冒称等价。现有连接器目录没有限定读取 Data API 开关的工具；没有用 Auth 配置、健康接口或目标 HTTP 去补猜。新的具名官方 HTTPS／RPC profile 须先映射实际身份／角色、入口、事务 ACK／未知提交与当前授权／发布／恢复义务；本轮没有正式采用或删旧保证。
- **简化取舍与下一步：** 日常主链路以客户端→一个受控 Memory API 服务→一个权威 PG 为目标，校验／认证适配／业务尽量同服务模块化；受限函数不拆成多跳网络事务。独立备份／恢复治理仍须落实，不以方框数免掉 E01／E03／E04／E07。下一有界单元只落实一个后端合成切片，先 get/search 既有语义，不造并行 API／主库／第三宿主／TLS 桥／通用多供应商框架。真实接通前所需更广暴露面／ACL 元信息、Auth 当前性、新函数／角色、Data API 开关与 Secrets／部署等，先明确准确目标、影响、验证和停止点，集中取得相应决定；当前只读许可及旧 Worker20／Vercel12 不替代这些门禁。
- **实际改动／验证／交付：** 只在原云本决策文档追加结果与后端边界，并前置本状态；原正文、源码／SQL／依赖／客户端／全部历史报告保留。有限范围／链接／历史正文和 diff 检查以实际执行结果为准；没有跑运行测试或重跑 C01–C13／旧 suite，旧源未变不制造新通过数。公开记录只保留聚合结果，不提交实际项目 ref／host／组织 ID／连接器原始输出。仅目录 SELECT 是本次实际 DB 访问，不写成“数据库 0”；无实际目标 HTTP、云写入、安装／迁移／资源／费用／部署／Ready／合并，旧预算仍 0/12、0/20。固定分支 `arena/ea1d33df-alaxee-personal-intelligence`，父提交 `f235ea7ee42c45ea9af923712d42d6732b99a0cb`，两路径独立提交／推送，沿用原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)，base main／无新增父PR；精确交付 SHA 以实际回读为准，原 PR 正文不改。

## 前置 API 调用器检查点（f235ea7，历史）

> 以下完整保留此前正文；当前元信息授权范围、实际数据库只读动作及新后端门禁以上方与决策文档第7节为准，不更改旧证据或追认新服务权限。

> 当前检查点：用户已确认继续云端主记忆／统一 API 方向，并要求减少重复方案与验证。本轮已交付[Memory API 0.1 调用器](clients/memory-api/README.md)：复用原契约／严格解码与 Node 原生 fetch，每次显式授权、一次传输、完整有界响应校验，失败不伪装保存成功。**C01–C13：13 passed／0 failed／0 cancelled／0 skipped／0 todo，exit 0；仅注入传输与合成响应，无实际 HTTP／数据库／云端。** 已实现调用端不等于后端上线；真实服务／PI-2 与云资源门禁保持关闭。

## 当前唯一工作单元：统一记忆 API 调用器（低风险仓库实现，已完成；后端仍待适配）

- **最新决定与执行范围：** 用户接受云端主线和未来通过 API 调用同一套记忆，明确希望继续实施、不把过多时间投入方案／验证。依已有目标与低风险持续委托，本轮直接完成原 API 0.1 的 Node 调用模块、必要定向测试和说明／状态／原Draft交付；不再重选云本或另造新 API。一个稳定入口不等于所有设备共享永久全权密钥；Owner／Actor／Client／session、当前范围／目的地／撤销和单一伙伴身份边界不变。
- **实际实现：** 新 `clients/memory-api/{client.mjs,client.test.mjs,README.md}`。固定可信 HTTPS origin＋原 `POST /memory/v0.1/dispatch`，显式每次 JWT 传输形状、原校验器预校验／异步前快照、一次 fetch 且不重定向／Cookie／自动重试；受限流到 EOF 后严格解码、响应／请求关联与 HTTP 状态／目标／版本核对。原十一操作形状可编码和核对，不开通任何后端操作；原只读入口仍只读。合法服务错误原样返回，本地固定异常另行表达，已发送失败为 unconfirmed，不宣称远端回滚／保存成功，不改键／清 pending／重发。
- **明确限制：** 这是仓库内 Node.js 22+ 调用端，不是浏览器／手机／MCP 客户端或已经可用的 API 地址。复用冻结解码器，首版响应上限 256 KiB，低于原服务契约 1 MiB；超过明确失败，不截断或改旧 Schema。客户端不验签／刷新／登记、不能独立证明权限／持久性，标准化 Headers 不证明原 raw 入口等价。可信配置／fetch／依赖／时钟和同进程代码仍是 TCB；取消不证明 SQL 停止，限制是每调用而非全进程沙箱。
- **实际验证与复用：** 命令存在核对后，执行新源码 `node --check` 和一次 `node --test --test-reporter=tap --test-timeout=10000 clients/memory-api/client.test.mjs`，13/0/0/0/0、exit 0。只注入 fetchImpl／合成 Response／流，复用十一组公开例子，未执行旧测试／runner 或创建新机器报告，不把假传输记作 TLS／原生 HTTP／DB／云端通过。未安装依赖，旧源码／SQL／manifest／锁／历史报告不改；本轮只有三新文件和本检查点，原状态正文完整保留在下方。交付前另做有限范围／链接／diff 检查，以实际命令结果为准。
- **下一步与停止点：** 继续既定 Cloudflare＋Supabase 官方 HTTPS／受限 RPC 后端适配，不再供应商比较或重复增加调用器。真实入口、PG 实际身份／角色、事务 ACK／未知结算、独立治理／备份恢复等仍须给出具体实现依据；不能用本客户端测试替代。遇到现有安全保证取舍或必要 Auth／RLS／Data API／数据库／Secrets／资源变更，集中说明具体影响并取得相应决定；不转用旧 Worker20／Vercel12 许可、不弱化断言或自动付费。整个 PI-1 未验收，不直接进入真实记忆或 PI-2。
- **权限与交付：** 无账号／账单／Secrets／真实 Auth／记忆／用户设备访问，无实际目标 HTTP／数据库、安装／迁移／资源／费用／部署／合并；预算仍 0/12、0/20。Start／个人网站不变。固定分支 `arena/ea1d33df-alaxee-personal-intelligence`，父提交 `5a63258b6c9c58d97f22dce2c0606aae90d0c9d7`，仅四路径独立提交／推送及原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)交付，base main／无新增父PR；精确交付 SHA 以实际回读为准，不替换近上限原 PR 正文，不 Ready／合并／部署。

## 前置云端／本地推荐检查点（5a63258，历史；云端方向现已获用户确认）

> 以下完整保留原正文；当前具体实现及限制以上方与新调用器 README 为准，不追认旧报告具备新的云端／权限／阶段许可。

> 当前检查点：已完成[云端／本地架构推荐收口](docs/architecture/PI_1_CLOUD_LOCAL_ARCHITECTURE_DECISION.md)。**首选云端唯一主记忆库＋受控云端服务＋独立加密备份；SQLite 本地／云存档为退路，不并行开发双主库。** 这是既有云端优先产品目标的书面推荐，不是官方 HTTPS／RPC 已适配通过、全栈免费／可靠性已证明或新的安全模型已采用。零新增费用边界不变；若云端实际需要不接受的费用／暂停／新权限，集中给出具体决定，不无限试错。真实服务和 PI-2 继续禁用。

## 当前唯一工作单元：云端／本地选型推荐收口（仅文档，已完成；具体实现待限定 Plan）

- **最新目标与本轮范围：** 用户希望可靠、尽量免费、跨设备方便的云端环境，也接受本地游戏式存档作为替代；要求不被旧实现／迁移成本绑住，比较维护、长期成本和故障点后明确一个主线，加速实施但不省必要工作。本轮在既有低风险文档／原Draft交付委托内，只新增一份架构推荐和本检查点；不改变 Master Plan 全局阶段、精确契约或安全保证，不把推荐直接变成云端／数据操作许可。用户确认新系统没有待迁移数据，不授权读取或删除仓库历史数据。
- **推荐与差异：** 对单机 SQLite 更轻；对本项目的跨设备连续使用，云端能减少活动存档交接、设备应用／格式同步和离线分叉负担，因此保留云端主线。具体优先候选为既有 Cloudflare＋Supabase 官方 HTTPS 客户端／受限 RPC；Edge Functions 是有官方依据的替代，Hyperdrive 仅在必要时比较。不引入第三家平台、不恢复 Vercel pilot、不自行补旧 TLS 兼容层或并行建第二主库。之前对本地 PostgreSQL／SQLite 的聊天推荐是条件性讨论，不是已经修改或验收的产品架构。
- **完整限制：** 官方集成不证明精确入口／关键头覆盖、实际 PG 身份／角色／池化、事务／提交确认或独立恢复已成立。新路径须先映射原保证；缺等价依据继续拒绝，不能删检查。备份执行者、受限一致性导出、密钥／离站存放、当前删除／撤权和未决隔离／旧执行者排除仍未落实；E01／E03／E04／E07 等停点保留，完整月费上界未知，Free 暂停／额度不能靠保活或自动付费消除。
- **下一步与提速：** 下个单元只将官方 HTTPS／RPC 收敛成目标、真实身份／事务 ACK、入口、必要包／配置、有限合成验证和失败关闭方式明确的实施 Plan；不再一般供应商榜单或相同目的局部测试循环。具体新权限／安全／资源／费用集中决定后才执行相应 Act，旧 PG20／Vercel12 不迁作新方案许可。后续以一个受限合成端到端切片、再按既有契约形成记忆闭环为目标；不靠玩具 API 跳过权限／来源／删除或 PI-1／PI-2 门禁。
- **实际验证与交付边界：** 只做两路径的有限静态文档核对；原五份运行报告／旧源／SQL／锁文件不改、不重跑、不合并计数，不新建 runner 或运行报告。原 PROJECT_STATE 正文完整保留在下方。无数据库／目标 HTTP／账号／账单／Secrets／真实 Auth／记忆／用户设备访问，无安装／迁移／资源／费用／部署／合并；预算仍 0/12、0/20。固定分支 `arena/ea1d33df-alaxee-personal-intelligence`，父提交 `f61fe7a7701c9cfbd00f88f36e403b5af0823c7a`，仅两路径独立提交／推送与原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)交付；新 SHA／远端状态以实际回读为准，不替换原近上限 PR 正文。

## 前置本地 Node 服务器边界补强检查点（f61fe7a，历史）

> 以下从原当前检查点开始的历史正文完整保留；本轮只读结论与文档实施边界以上方及新决策文档为准，不追认新云端、权限或阶段许可。

> 当前检查点：经 `node_ingress_local_act → approve_local_boundary_act` 明确批准，已完成[本地Node HTTPS服务器边界补强](experiments/session-runtime-probe/node/SERVER_BOUNDARY.md)。正式复现1306头／5479 bytes只交付1000头；新增不自行监听的服务器工厂完整收集有限预算内的头，再交未改动的原入口。**B01–B11 11/0/0＋1个临时副本破坏对照，实际数据库／SQL／外部目标0。** 这不是新工厂到真实PG的集成、宿主选定或云端验收；原报告／协议／TLS／SQL冻结，长期完整成本、实际云入口与恢复仍阻塞。云端0/12、原Worker0/20，真实服务和PI-2禁用。

## 当前唯一工作单元：已批本地Node服务器边界补强（合成／无数据库；云端暂停）

- **用户目标与具体批准：** 用户重申整个项目长期稳定、尽可能免费、核心尽量云端、随时跨授权设备调用、不绑定某台设备；关键模块／阶段先说明推荐／替代／成本／稳定性／迁出与未知，开发后核对实际方案和偏差。依该方式先汇报本单元，再由选择项 `approve_local_boundary_act` 明确解除该单元只读限制，允许本地代码／专项验证／必要文档及当前分支原Draft交付。不是新平台、实际账号／数据／凭据、数据库、资源／费用、部署或阶段放行许可；技术核验不交给用户猜，普通有界动作不逐项重复申请。
- **具体缺口与修补：** 前置静态审查定位Node v22.22.3源码 `fdfa0ff0dbaf0fbf4d7d6d89a2ab807f3177fa5c` 的头收集容量分支，本轮再核4文件元信息。先在自有TLS collector实际复现，正式B01为5479 bytes／1306头、只交付1000、后置重复MAC／Forwarded不可见；不是生产认证绕过。新增 `node/server.mjs` 仅导入标准HTTPS、不listen／读env／导入应用／连接目标；可信宿主显式提供原listener。公开maxHeadersCount=0只取消静默收集裁剪，仍有8192-byte、头2秒／请求接收3秒／TLS握手2秒及原正文32-byte／1秒边界；显式封闭Expect／CONNECT／Upgrade／解析错误、每socket一请求与处理器抛错，未发Cookie清除。未改原path／Host／头拒绝、CA／身份callback／通道绑定或任何PG／提交协议，不把断开／超时当SQL结算。
- **实际验证：** 新增 `node/server-boundary-test.mjs`、`node/verify-server-boundary.mjs` 与独立 `verification/node-server-boundary-validation.json`。sanitized专用runner最终exit0，3新源码语法检查，B01–B11 **11 passed／0 failed／0 not run**。正向38次自有回环连接（含未完成TLS，非38个成功HTTPS）、5服务器／27处理器启动与结算；8个正向控制到达原入口／Worker后在pg connect／end处测试拦截，SQL0、实际数据库0、外部目标0。12后置关键／禁用头及数量／分段、特殊入口、字节／停滞、流水线、错误输出和显式禁用方向均完成；不将测试拦截记为PG握手、后端关闭、未知COMMIT或恢复。
- **敏感性／清理与开发期修正：** 仅在自有私有副本恢复默认头收集上限，子进程exit1、B02／B03／B04／B06实际失败，证明能检出退化；该1对照与正向11方法／请求分开。正向及对照各自server／handler／client和server socket归零、测试拦截器恢复、两个0700 HOME与0600 TLS材料移除；无原始错误／私钥／MAC入报告或Git，不声称其他进程／云端全局静止。首次runner额外要求既有非秘密.local父目录0700，因实际0755在子测试前停止；未改父目录，修正为owner／不可被组或他人写，敏感新HOME仍700、文件仍600。自审增加1个有界副本对照后重新完成最终结果，各轮不累计、不降低原入口／PG断言。
- **原证据与实际改动：** 新增3个JS、1个独立JSON、1份方案／结果说明；只增补Node README／HOSTING_PLAN与本检查点，共8路径。原4报告固定SHA、77原绑定／32唯一输入有效（连报告共33保留路径前后相同）；原listener／test／runner、应用／SQL／manifest／lock、观察器和所有旧证据不改、不重跑。旧Node14/14与Worker失败保留，不能与本次独立无数据库测试拼接成新全链路集成。文档有限检查／最终文件SHA以提交前QA与Git／PR回读为准；没有安装依赖、启动PG或执行根／旧runner。
- **架构／运营停止点：** 本单元只补未来云端候选的一个本地安全前提，不要求用户电脑安装／常开，不选定Node宿主或宣称免费／长期最优。DNS-only／Hyperdrive未采用，Vercel原§6批准保留暂停，不新增平台／域名／Access／WAF／备份／独立治理资源，不用更多相同局部分数或先注册代替云端方案。实际入口／全部调用等价保证、完整PG路径、长期暂停／额度／维护和总成本、独立治理E01／E03／E04／E07及恢复仍缺；未知COMMIT／pending不重试／清除，旧执行者排除与真实恢复／切换分别守门禁。
- **权限与交付：** 无账号／账单／Secrets／真实Auth／记忆／用户设备访问，无数据库连接／SQL／目标HTTP、资源创建／DNS修改／费用或部署；只公开GitHub源元信息与当前repo／Draft读写，原预算0/12／0/20。固定 `arena/ea1d33df-alaxee-personal-intelligence`，父提交 `181830520314f18fb399f02dbaaa6ab74e5e306c`，仅当前分支独立提交／推送和原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)评论，保留近上限原正文；精确新SHA以Git／远端回读为准。不main／Ready／合并／部署，整个PI-1/G03/G07/P-03/R未验收，同一伙伴／壁纸世界优先目标不变。

## 前置入口等价保证／恢复成本检查点（1818305，历史）

> 以下完整保留此前检查点正文；本轮本地实施范围、批准与结果以上方及SERVER_BOUNDARY为准，不追改旧报告，不扩大历史许可。

> 当前检查点：已完成[入口受支持等价路径／恢复成本的公开收口](experiments/session-runtime-probe/node/OPERATING_BASELINE.md#7-续作收口入口的受支持等价路径与恢复成本)。新增10份固定官方文件／185,343bytes，另核原备份文件／关联片段，共11份194,371bytes。**原入口的精确path／重复关键头拒绝仍缺生产等价保证；PITR约100美元／月是Pro之外的附加项，条件单Micro／730小时示例数据库相关125.01美元，不是项目总价／最低价或购买建议。** 当前不新增平台、不恢复Vercel注册／连接或pilot；标准Node仅保留本地实现正证据，无已证明长期最优／可部署赢家。云端0/12、原Worker0/20，无账号／目标数据库／Secrets／资源／部署／费用动作，真实服务和PI-2禁用。

## 当前唯一工作单元：入口等价保证与数据库恢复成本公开收口（仅文档／算术；云端阻塞）

- **范围与新增证据：** 用户再次“继续”后，依既有低风险持续委托只核当前两项阻塞，不扩供应商清单或权限。相同2026-11-17截点的Cloudflare docs `70104effd4fc45829b2dbabf929eae4f9d44ea9b`／Supabase `d7ead91b9fb4de21a077cc31323fe6e7f34caceb`：Headers／Request、normalization／Rules字段、workers.dev与PITR计价／Compute／partial共10新文件，另核原备份同一摘要及80–148行。全部核size／Git blob并计算SHA-256，仅读关联片段、不执行或保存供应商源码。公开路径发现一次404和一次本地筛选断言失败后按真实目录定位字段YAML，不把它们当能力否定／认证故障；没有运行时失败或新通过分数。
- **入口／运行的具体阻塞：** [基线§7.1–7.2](experiments/session-runtime-probe/node/OPERATING_BASELINE.md#71-先核仓库真正要求什么不额外发明所有http字节都不能变)对照原listener／PG适配器：需要能执行精确path与关键头次数拒绝的证据或等价上游强制，不额外发明所有HTTP字节不得变。Workers `getAll`只支持响应侧Set-Cookie，多值合并不能还原次数；关闭URL normalization／raw字段仍不承诺消除基础处理。Rules层确有重复头数组及截断位，但未证明现有origin具备完整不可绕过的前置拒绝；不据此推断所有Cloudflare路径不可能。原CA／真实主机callback／channel-binding完整PG路径仍未通过，不删断言／伪造证书或标记。Node14/14仍只本地、Vercel生产bridge旧缺口未解；12样本不能补契约，所以不恢复pilot。
- **数据库条件费用已具体化：** [基线§7.3](experiments/session-runtime-probe/node/OPERATING_BASELINE.md#73-数据库恢复费用补齐不暂停备份频率独立治理是三件事)区分Free导出设计、Pro日备与PITR。最低所列7天窗口PITR0.137美元／启用小时、约100美元／月，另加订阅／Compute净额，不受Spend Cap覆盖。仅一个Micro、组织10美元Compute credits未被别的项目使用、无其他费用且全程720／730／744小时，公式分别123.64／125.01／126.928美元（末项展示126.93）；官方Small近似示例130不是最低规格要求。实际账单／组织项目／权益未核；执行宿主、出站超额、独立治理／导出、模型／语音和税仍不在该示例内，不能称全项目最低成本或必须购买。
- **恢复与产品边界：** PITR启用后不再做原Daily Backups，不能重复计作独立冗余；厂商两分钟WAL归档RPO不是项目成绩，RTO未测。7天是平台可回溯窗口，不是记忆正文保留许可；先前1小时／4小时等建议未获批准，不反向制造付费要求。更便宜的合法导出／异地恢复设计仍未证明，不用定时伪请求保活、不依赖用户每天进控制台，付费不代替独立当前头／删除撤权与旧执行者排除。没有读／导出／备份／恢复真实数据。
- **实际验证与历史冻结：** 内存标准库 `ENTRY_RECOVERY_COST_ARITHMETIC_PASS_NOT_A_RUNTIME_TEST`通过三组条件公式、Small近似示例及10新／11含复用文件bytes求和；不是负载、CPU、账单或恢复实测。`git diff --check`与 `ENTRY_RECOVERY_DOCS_FINITE_PASS`只核基线／HOSTING_PLAN／本状态3个Markdown的UTF-8／LF／0644、本地链接／片段、结构、增量隐私形状、3冻结摘要、4原运行报告及77条绑定／保留指纹。原STATE225542bytes历史正文、34684bytes承载计划前缀及25815bytes首轮基线（移除新顶层提示后）保留；应用／TLS／SQL／manifest／lock／观察器／旧报告不改、不重跑／累计旧suite、不生成新运行报告。最终暂存／提交／远端按3路径字节核对，不称完整供应商／合同／供应链或长期可用性认证。
- **批准／当前用户任务：** 原HOSTING_PLAN§6的单一有条件免费专用项目／受保护无数据库部署、最多12次串行发送及限定撤回清理批准保留，不重复申请、不迁到其他平台／PG20槽；账号成功也不自动恢复。没有新域名、Access／WAF规则、PITR／升级／导出等操作许可或动作。当前用户无需注册／连接／凭据／隐私设置／SQL／ACL／控制台操作，不索号码或验证码、不诊断未核短信原因；未查询工具目录、账号／项目／账单／私有资源或真实Auth／记忆／Secrets，无目标HTTP／SQL、创建／上传／部署／费用动作。原预算0/12与0/20保持，无本单元新增云资源待清理，不对用户已有账号／供应商日志作全局无残留声明。
- **交付与停止点：** 固定 `arena/ea1d33df-alaxee-personal-intelligence`，父提交 `1ffb407bab556aa2aadfbf91a05b4a84df922974`；只当前分支独立提交／推送及原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)评论，OPEN／Draft／base main，保留近上限原正文、无父PR变更；精确SHA以含本检查点的Git／PR回读为准。不推main／Ready／合并／部署。[HOSTING_PLAN最新停点](experiments/session-runtime-probe/node/HOSTING_PLAN.md#entry-recovery-evidence-closure)明确本轮公开核对到此收口，后续云端受实际入口／部署等价保证、完整PG受支持路径及具体恢复能力／必要设施方案阻塞；不再用同目的公开表或离线分数循环推进。必须改变安全语义／资源或可靠性费用取舍时先给一份具体方案与影响，不从“继续”代为决定、不把技术证明交给用户猜。整个PI-1/G03/G07/P-03/R仍未验收，同一伙伴与优先壁纸式世界目标不变，当前没有可用产品或长期运行验收结论。

## 前置首轮运行／完整成本基线检查点（1ffb407，历史）

> 下方完整保留1ffb407及更早检查点，包括当时“下一只收口”等用语；本轮新增公开依据、费用公式与停止点以上方及基线第7节为准，不改旧报告、不扩张历史批准。

> 当前检查点：已按用户“继续”完成[首轮长期运行／完整成本公开证据基线](experiments/session-runtime-probe/node/OPERATING_BASELINE.md)，不是再次只写选型原则。9份固定官方文件／98,459bytes及三个合成用量场景算术已核。**新结论：现有数据库Free的低活动暂停与备份／恢复缺口不会因换Node宿主消失；仍没有满足全部硬门槛的长期供应商赢家，不新增平台、不恢复Vercel注册／连接或pilot。** 标准Node仅保留为本地正证据实现方向。原条件批准保留、云端0/12／原Worker0/20；无账号／数据库／Secrets／真实数据／资源／费用／部署动作，真实服务与PI-2禁用。

## 当前唯一工作单元：长期承载首轮公开运行证据与完整成本（本次仅文档／算术；云端暂停）

- **续作范围：** 根据既有低风险持续委托完成固定第一方公开资料与仓库证据核对、Node标准库内存算术、5个Markdown的必要集成／有限检查及同分支Draft交付；不是新执行层实现、负载／CPU实测、托管验证或全市场排名。原 `b315867` 的“未重抓”指下方前置纠正时点，本次新增公开来源详见[承载计划§9.6](experiments/session-runtime-probe/node/HOSTING_PLAN.md#96-续作固定官方运行费用证据与三个负载场景)。不查询已启用app、账号／资源／账单或其他项目，不用此前一次性目录／记忆许可。
- **已核的运营／费用事实：** 截点2026-11-17的Supabase `d7ead91b9fb4de21a077cc31323fe6e7f34caceb` 与Cloudflare docs `70104effd4fc45829b2dbabf929eae4f9d44ea9b` 共9具名文件，核size／Git blob并计算SHA-256。Free PG在7天窗口活动不足时可能暂停，即使有使用；付费移除低活动暂停不是全故障保证。Free需另行安排可用备份链，日备不含Storage对象正文／自定义角色密码、恢复有停机；平台1年恢复窗口／7天备份权益不是数据保留批准。公开Pro起价25美元／月含首Micro项目、按组织订阅及Compute credits条件已核；Spend Cap不是Compute／PITR等全部账单封顶，不操作组织或升级。Workers Free为100,000请求／日且10ms CPU／调用，Paid最低5美元不修原TLS接口；5＋25＝30只是基础订阅算术，不是推荐总价／最低稳定成本或费用许可。
- **限定比较与推荐：** 新基线分离所有复用原PG路线的共用风险，再复用原Worker当前W07失败／Edge所核兼容层限制、Node本地14/14及既有Vercel／Render对照；这些不是新托管实证，也未证明所有原生路线永不可行。服务端执行职责必要，但第三家供应商必要性／最好仍未证。保持标准Node实现方向、Vercel及原12次pilot暂停、不默认换Render，不按未知硬门槛打分选赢家，不靠伪保活／关闭校验保免费。维护／迁出说明明确原入口退役、更新回归、秘密／Auth／Storage与独立治理不能被一个PG dump代替；迁移与恢复未实施。
- **实际算术及未批准目标：** `OPERATING_BASELINE_ARITHMETIC_PASS_NOT_A_RUNTIME_TEST`通过：假设30天×100轮／日×4 API＝12,000请求，6M输入／1.5M输出tokens；额外20世界事件／日为600请求，语音10分钟／日各300分钟。模型／语音单价未知不填0；20ms假设虽月CPU低也超过Free逐调用10ms，不冒充CPU实测。错误逐帧架构为155,520,000请求，不实施。99.9%时间口径43.2分钟、p95≤2秒／冷首≤5秒、灾难RPO≤1小时／RTO≤4小时仅用于比较的有界建议，不是用户批准SLA／可容忍损失／合同或已测成绩，原持久化／恢复安全门槛不改。
- **文档验证／历史冻结：** `git diff --check` 与 `OPERATING_BASELINE_DOCS_FINITE_PASS`按新基线、承载计划、Node说明、自审和本检查点5个精确Markdown核UTF-8／LF／普通0644、本地链接／片段、结构／增量隐私形状、3冻结摘要、4个原运行报告及77条绑定／保留指纹。原STATE218932bytes历史正文后缀、承载计划原第1–8节记录、原Node说明／自审前缀保持；应用／TLS／SQL／依赖／锁／观察器／历史报告不变。组合公开引用核对输出一次被工具截断后，已缩小为精确billing片段并核同一摘要；不据截断输出宣称全文审计。没有生成新运行时报告／重跑旧suite／安装或启动服务，旧本地计数只复用不累加。最终暂存／远端按5路径字节回读，具体结果以本单元Git／PR为准，不扩大成供应链、合同、托管可用性或长期最优认证。
- **批准／用户动作：** HOSTING_PLAN§6已批单个有条件免费专用项目／受保护无数据库部署、最多12次串行发送及限定撤回清理保留，不重复申请、不迁到其他平台／PG20槽；账号成功也不自动恢复。当前用户没有注册／连接／隐私设置／Secret／SQL／ACL／部署任务，不索手机号／验证码／凭据、不诊断未核短信原因。Agent本轮仅公开GitHub读取与仓库／Git交付，无项目／账号／账单／工具目录查询、SQL／Secrets／目标HTTP、资源／上传／部署／备份／恢复／费用动作；云端0/12、原Worker0/20。没有本单元新增云资源待清理，不对用户已有账号／供应商日志作全局无残留声明。
- **交付与继续点：** 固定 `arena/ea1d33df-alaxee-personal-intelligence`，父提交 `b315867cae8069a0d74d6a2136a67b238f9cade1`；仅当前分支独立提交／推送与原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)评论，OPEN／Draft／base main，无父PR变更、保留近上限原正文，精确SHA以包含本检查点的Git／PR回读为准。不推main／Ready／合并／部署。下一只收口受支持入口／运行等价证明与原PG不暂停／完整备份独立恢复成本两项实际阻塞；有价值小实验须说明其必要性并落实原前置，不冒称实验前已证长期最优，缺支持路径就报告具体阻塞而非无限候选／更多局部分数。整个PI-1/G03/G07/P-03/R仍未验收；同一位伙伴与优先壁纸式世界目标不变，文档／基础设施通过数不是已可用产品。

## 前置长期承载必要性纠正检查点（b315867，历史）

> 下方完整保留b315867及更早检查点，包括当时“未重抓／本轮／下一步”等用语；只描述历史时点。本轮首个公开证据刷新／算术和继续停点以上方及新增基线为准，不改变旧报告或扩大任何历史批准。

> 当前检查点：用户报告此前平台注册短信未收到，强调**项目必须长期稳定、尽可能免费，新增平台须先解释作用／必要性并以证据论证最优**。当前暂停Vercel账号准备与云端pilot，退回未证明候选，不要求继续收短信／注册／连接，也不自动换另一家。[长期承载必要性与比较](experiments/session-runtime-probe/node/HOSTING_PLAN.md#long-term-hosting-decision)已明确：Node本地可行不证明Vercel必要／长期最好，所检查路线目前没有满足全部门槛的长期承载方案，不能给未知打通过分。原12次有条件批准保留，但不自动恢复；创建／上传／部署／SQL／Secrets／目标探测仍0、云端0/12／原Worker0/20。真实Auth／业务／记忆／恢复及PI-2禁用。

## 当前唯一工作单元：无数据库入口验证的长期承载必要性重审（云端暂停；本次仅文档）

- **最新要求与范围：** 依据用户直接强调及既有低风险持续委托，校正现有承载方案与账号交接，不再要求用户先注册平台来证明选型。将长期稳定、尽可能免费与新增平台作用／必要性／有边界最优性论证纳入[Agent规则](AGENTS.md)及[Master原则](docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md#2-产品边界与设计原则)，同步原身份／README／自审／状态；不是下一阶段、另一离线模型、新平台实测或费用许可。用户注册完成状态及短信原因未核，不索要号码／验证码／账号信息，不推断运营商／地区封禁或平台运行时不稳定。
- **角色与必要性结论：** 原PG／受支持Auth仍是目标存储／身份基础，原Worker拟负责服务端入口和执行；Vercel只是一种替代执行宿主候选，不是记忆／模型推理／壁纸世界必需平台。先前公开候选加Node本地14/14只证明值得评估，不能证明新供应商必要或长期最好。标准Node路径可保留，第三家供应商不是既定架构；如将来采用，应说明替代职责和旧入口安全退役，不默认两套计算入口长期常驻，也不在本轮改／删任何已有资源。
- **有限比较与举证责任：** [HOSTING_PLAN §9](experiments/session-runtime-probe/node/HOSTING_PLAN.md#long-term-hosting-decision)对照现有Worker＋PG、同平台Edge、标准Node候选及既有Render公开对照。原Worker当前适配器W07失败、已有截至11月17源码未证明升级可修；Edge所读Node polyfill不满足当前断言，但都不是平台所有路径永久不可行。Vercel生产入口等价／来源／生命周期／实际权益和可运营性未证，Render也不因注册受阻自动成为替代。比较非全市场排名，不重抓网页或冒称新实测。引入前由Agent给角色／现有平台不能等价满足的证据、安全硬门槛、可用性／恢复／账号运维依据、分负载全链路总成本、可迁移性与最佳可行替代；缺证就不宣称最优，不把证明责任交给用户。
- **长期稳定与免费边界：** 免费额度／一次通过／安全封闭不等于长期持续可服务或恢复可用；付费也不自动保证可靠。后续须给有负载依据的延迟／可用性与RPO／RTO建议，未确认数字不擅设SLA。成本需分别覆盖验证、个人日用和后续世界／语音的计算／PG／存储备份／流量／模型／语音等；未知不报伪精确月费，不靠试用、虚假保活或不断搬家。若零预算与要求不兼得，先说明已核最低成本／限制再由用户决定；“尽可能免费”没有授权扣费，也不许可删除证书／主机／channel-binding／原始输入断言。
- **本轮验证与冻结：** `git diff --check`及 `LONG_TERM_HOSTING_DOCS_FINITE_PASS`通过：9个精确Markdown、UTF-8／LF／0644、24新增本地链接／14片段、7类增量隐私形状、3冻结摘要、4个原运行报告与77条绑定／保留指纹；原STATE212444bytes历史后缀、承载计划21854bytes的原第1–8节记录、旧核心规格证据和README原协议保留。原主20/1/6、原生TLS／函数、本地Node14/14及观察器10/10只复用不累计；不运行／重写suite或生成新运行报告。原应用／TLS／SQL／manifest／lock、三个观察器源码与全部历史运行证据保持原样。最终暂存／远端按9路径回读，不扩大成全仓／供应链／托管最优性或可用性认证；不安装、启动服务、查账号／工具目录／账单／凭据或进行目标HTTP／SQL／Secrets／部署。本轮无新平台公开请求；Git／原PR正常交付不等于运行时平台访问。
- **批准、用户动作与继续点：** 先前HOSTING_PLAN§6有条件单个免费新项目／受保护测试部署、无数据库／应用秘密、最多12次串行外部发送及限定撤回清理的批准仍保留，不重复申请，也不迁给别的平台或未来PG20槽；当前暂停，账号连接成功也不自动恢复。现在用户没有平台注册／连接／隐私设置／Secret／SQL／ACL／部署任务。下一仅围绕必要性／可靠性／成本未决项补有边界比较，明确能否推荐及限制后再交接必要动作；不不断让用户换号／换平台注册。Agent未创建任何本单元云项目或部署，无此类新增资源待清理，不对用户注册账号／供应商日志作全局无残留声明。
- **分支与交付：** 固定 `arena/ea1d33df-alaxee-personal-intelligence`，父提交 `ff222dd05558407b6fab64a6cf0dd1ab124aa937`；前置观察器单元11远端blob／399328bytes及原PR交付评论已核。本轮只当前分支独立提交／推送与原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)评论，OPEN／Draft／base main，保留近上限原正文；精确SHA／远端以包含本检查点的Git／PR回读为准。不推main／Ready／合并／部署。整个PI-1/G03/G07/P-03/R未验收；产品仍是同一位兼具陪伴助手能力的伙伴与优先壁纸式世界，不拿更多基础设施文档或通过数冒充产品已可用。

## 前置无数据库观察器本地准备检查点（ff222dd，历史）

> 以下完整保留ff222dd及更早检查点，含当时“下一步连接／账号准备”等用语；仅为历史。用户新增稳定性／费用／平台必要性要求后，当前已暂停这些行动清单，以上方与HOSTING_PLAN第9节为准，不扩大任何历史批准。

> 当前检查点：用户已明确批准 [HOSTING_PLAN §6](experiments/session-runtime-probe/node/HOSTING_PLAN.md#ingress-pilot-approved) 的有条件单个免费专用项目／受保护部署、无数据库／应用秘密、最多12次串行外部发送及限定撤回清理。**无需再次批准这一范围，但云端前置条件未满足。** [独立观察器的本地准备](experiments/session-runtime-probe/ingress-pilot/README.md)已完成：L01–L10 10/10、34个真实回环HTTP请求／34个handler结算、4个server关闭／socket0，PG与外部请求0。Vercel连接器实际返回disconnected，实际Hobby用途／免费余量／上传前训练共享退出未核；无生产可信引导、上传包或云执行器。创建／上传／部署／SQL／Secrets／云探测仍0，预算0/12、原Worker0/20。原始输入／来源证明不降低，原应用／历史报告不改，真实Auth／业务／记忆／恢复及PI-2继续禁用。

## 当前唯一工作单元：已批无数据库入口验证（本地准备已完成；账号／隐私／免费与保护通道阻塞）

- **批准与边界：** 用户在固定 `cd6dd1b422d662992d6f8318d4d045e5d9bc104e` 的具体有界方案后回复“批准”，覆盖HOSTING_PLAN第6节的一次有条件Vercel Hobby专用新项目／一个受保护测试部署、无数据库／应用秘密、最多12次我方串行发送（包括初始关闭与最终关闭，无自动重试／redirect-follow／续跑）及仅本次无关用途／依赖／数据均排除后的撤回清理。平台托管TLS可进入待验证TCB，但没有放宽raw-path／重复关键头或部署来源要求。12不是互联网总到达上限；未知到达也消费发送名额。不是PG／专用Secrets／原Worker20槽／真实上线或PI-2许可，不代注册／接受条款／加卡／试用／付费。
- **本地实际改动：** 新 [ingress-pilot](experiments/session-runtime-probe/ingress-pilot/README.md)仅观察器／专用测试／runner／说明及独立报告；观察器仅导入Node内置HTTP／TLS类型，真实IncomingMessage／ServerResponse，可信显式origin／开关快照，默认禁用、不自行listen／读环境／发现目标／连接PG或导入原应用。只检查平台实际交付rawHeaders／url及有界原bytes，32bytes／1秒正文、≤2048bytes响应和有界写入；固定诊断／503／不缓存／无请求值与原始错误反射，不用诊断码冒充应用准入。任何结果都固定来源／raw-wire／验收／当前性／授权／服务false。当前还没有生产平台bootstrap、最小上传产物／配置或云执行器，不直接部署本地库，不用合成origin／context补证。
- **新本地证据：** [ingress-observer-validation.json](experiments/session-runtime-probe/verification/ingress-observer-validation.json)为 `LOCAL_NO_DATABASE_OBSERVER_PASS_CLOUD_NOT_RUN`，L01–L10 **10 passed／0 failed／0 not run，exit0**。实际4个自有回环Node HTTP server、34个HTTP／TCP请求、34个handler启动与结算、峰值1，server关闭／handler及socket残留0；PG连接／外部目标请求0。覆盖配置不可变激活／换origin、精确路径／Host／Origin、真实重复关键头、伪造转发声明不成为TLS或权威、fatal UTF-8／BOM／重复JSON字段、chunked超限／停滞期限／受控中断及无反射。只计最终一轮；首次新套件通过后自审补禁用快照与期限测量再验证，不相加两轮，不重跑原suite／PG。真实回环HTTP不是Vercel仿真／TLS终止器或自然托管故障；Node finish／本地清理不证明客户端收到、SQL取消或托管全局静止。
- **冻结与验证：** 3个新源码 `node --check` 通过；sanitized `node ingress-pilot/verify.mjs` 通过，子进程15秒／256KiB输出上界只约束本地测试，不冒称平台maxDuration已部署。报告绑定3个新源码／18个保留文件，原主／原生／Node报告19／9／15输入有效而不重写或重跑；本地14/14、原20/1/6／W07失败及原生证据保持限定复用，不累计。原direct-TLS listener／处理器／TLS与channel-binding／SQL／manifest／lock／Worker不变，无安装／fresh audit。有限检查 `INGRESS_LOCAL_FINITE_CHECK_PASS`：11个精确路径（5新）UTF-8／LF／0644、21新增本地链接／7片段、7类增量隐私形状、3冻结摘要、21新与保留指纹／56复用报告指纹，原STATE205443bytes历史后缀、身份／自审／20150bytes承载计划前缀及README原协议证据保留。首轮临时静态检查器选错Node README末段而报错，修正为精确旧末段比较后通过，没有修改旧段凑通过；不重跑运行suite。最终暂存／远端继续按11路径核同一性，不扩大成全仓／供应链／托管认证。
- **账号通道与集中用户事项：** 实际 `list_connector_tools("vercel")` 返回 **disconnected**，未查询项目／账号／计划／账单、未检查本机CLI凭据或环境秘密，也未借Supabase／其他app／旧资源／Start／管理员绕过。下一仅需用户在Vercel自行处理账号条款、确认本次个人非商业Hobby与免费余量、上传前Team Settings → Data Preferences退出可选训练／第三方训练共享，并在Arena连接／启用Vercel；先不创建项目／导入Git仓库／手工部署。详见 [一次性集中清单](experiments/session-runtime-probe/ingress-pilot/README.md#4-当前需要的一组用户侧准备)，无需Token／密码／Cookie／账单截图／Secret／SQL／ACL或重复批准。连接后Agent仍须按实际工具验证最小受控上传与初始保护、安全发送／停止／撤回及精确origin／部署对应；不符合免费／隐私／保护或原始输入等价要求就停，不自动换Render／付费。
- **交付与后续：** 当前固定 `arena/ea1d33df-alaxee-personal-intelligence`，父提交 `cd6dd1b422d662992d6f8318d4d045e5d9bc104e`，仅同分支独立提交／推送与原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)评论交付，OPEN／Draft／base main，原正文完整保留不截断；精确SHA／远端以包含本检查点的Git／PR回读为准。不main／Ready／合并，无资源创建／上传／部署／目标HTTP／Secrets／SQL／真实数据访问和本轮云残留。下一是完成必需用户侧准备后，在已批范围内落实平台适配／可信证据与有界无数据库验证，不再堆同目的离线模型或将本地10/10当托管成功；PG20槽／专用Secrets仍另批。整个PI-1/G03/G07/P-03/R未验收，一位兼具陪伴助手能力的伙伴与优先壁纸式世界目标不变，基础设施证据不是产品完成。

## 前置免费承载公开收口检查点（cd6dd1b，历史）

> 以下完整保留cd6dd1b及更早检查点，含当时“待批／未批准／下一步”等用语；只描述历史状态，最新明确批准、实际本地准备与通道停点以上方为准，不扩大任何数据或云端许可。

> 当前检查点：已批准范围内的 Node 免费承载公开评估已收口为[集中评估与待批入口验证](experiments/session-runtime-probe/node/HOSTING_PLAN.md)。Vercel Hobby 仅作唯一优先评估候选、Render 备用；尚未创建资源／选择正式供应商。raw body 不等于 raw path／重复头，平台 TLS 与生命周期仍须等价证明；上传前须核用途／实际免费计划及退出模型训练共享。下一建议仅是**一个免费新项目、无数据库／无应用秘密、最多12次我方请求**的受保护入口验证，牵涉新平台TCB／资源／部署，**尚未批准／实施**。原本地14/14只复用，原Worker失败保留、云预算0/20，真实Auth／业务／记忆／恢复及PI-2禁用。

## 当前唯一工作单元：Node 免费承载与入口信任边界公开收口（仅文档完成；下一云端入口验证待批）

- **范围与真实状态：** 依已批 `approve_local_node` 的免费托管公开评估及既有低风险持续委托续作，仅新评估文档与必要入口／身份／自审／状态链接；没有平台适配实现、依赖安装、旧suite重跑或项目／Secrets／配置／真实数据访问。当前父提交 `ed733841165682e90e2d1a54899c1b3278ecc809`，固定 `arena/ea1d33df-alaxee-personal-intelligence` 与原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)，OPEN／Draft／base main；精确交付SHA以包含本检查点的Git／PR回读为准。保持同一PI-1合成依赖目标，不新增同目的模型或阶段。
- **承载收敛：** Vercel Hobby 仅优先评估，不是正式选型或零费用承诺；个人／非商业用途、账号实际计划／余量与受控通道仍未确认。官方条款／更新说明Hobby可选训练及第三方训练共享默认参与，新增**上传任何代码／产物前确认退出**门禁，不能追回先前共享或以合成数据豁免；不使用v0／AI工具。Render免费计算有休眠／重启和流量／构建超额计费条件，同样终止TLS后转HTTP，只对照、不并行建服务／迁库／加卡／升级。
- **源码与信任结论：** 2026-11-17截点 Vercel `155eacfa16840e68ae54bc50ee72fc8e16733857` 的9公开文件／46490bytes均核size及Git blob，另按registry SRI核node-utils2.3.0 tarball／仅读转换片段，未安装／执行／落盘。所核dev入口转换origin／URL／headers，生产build委托NodejsLambda，不能外推生产TLS／原始输入；raw body／Request.url不补回wire path与重复头出现次数。waitUntil共享timeout、取消opt-in／500ms SIGTERM也不是PG清理／全局静止保证；不删direct-TLS检查或凭代理头试通。
- **下一具体待批边界：** 仅建议一个专用免费新项目／一个受保护测试部署，**无数据库／无应用秘密、最多12次我方外部发送、串行且无重试／redirect-follow**，包括初始未启用与最后关闭核对。先核用途／隐私／实际零费用／安全部署保护通道，任何一项缺失就不创建；原始path／重复关键头无法等价保留就失败，不能用模拟context或规范化比较降低断言。方案含仅本单元新无状态资源的撤回／具条件清理，尚未获准／实施；不是PG20槽、原Worker20次或真实上线许可。技术证明由Agent负责，用户只决定新资源／平台TCB边界；现在无需Secret／SQL／ACL／部署动作。
- **证据与冻结：** 本地 Node `LOCAL_NODE_HTTPS_PASS_CLOUD_NOT_RUN`／H01–H14 14/14、原主报告20/1/6与原生TLS／函数证据只复用不重跑／累计。listener／测试／runner、应用／SQL／锁文件／Worker与全部历史报告保持原样；没有新运行时通过报告。原Worker W07失败／W08–13未运行不变。当前云端创建／SQL／Secrets／部署／HTTP均0、原Worker0/20；没有本轮云残留或需要用户立即处理的秘密动作。
- **静态验证／交付：** `git diff --check`与内存Node标准库有限检查通过：精确5个Markdown（1新）、UTF-8／LF／0644、7个新增本地链接／1锚点、7类增量隐私形状、3冻结摘要；原主／原生／Node报告19／9／15输入及13保留指纹有效。原身份61906bytes与自审15588bytes前缀、STATE200235bytes历史后缀及Node README证据前缀完整保留；运行suite／目标调用0。首轮编码检查捕获本轮新文档并发编辑产生的重复尾段，单文件串行修复后有限检查通过，不改旧材料；最终暂存／远端按精确5路径回读。不作全仓／供应链／托管安全认证。原PR正文已接近字符上限，本轮保留完整正文，使用原Draft下独立交付评论，不截断历史。不推main／Ready／合并／部署，不借Start／旧目标／管理员或新增费用。整个PI-1/G03/G07/P-03/R未验收；产品仍为单一伙伴与壁纸式世界方向，不把基础设施当已可用产品。

## 前置已批准本地 Node 入口检查点（ed73384，历史）

> 以下完整保留ed73384及更早检查点，包括其“当前／本次／下一步”用语；本次最新状态以上方公开评估收口为准，不延长任何历史云端／数据许可。

> 当前检查点：用户在 `runtime_adjustment_plan → approve_local_node` 明确批准**仅本地 Node 请求入口适配与免费托管公开评估**。新入口实际回环 HTTPS→原处理器→TLS PG，**H01–H14 14/14、exit 0**；21 次连接均 end，19 次完整 SCRAM-SHA-256-PLUS，CA／主机两反例 SQL 前拒绝。原 Worker W07 仍失败，旧报告不改／不重跑。Node 本地变体通过不等于云端可用或上线批准；未创建资源／部署／读取秘密或真实数据，原 Worker 预算 **0/20**，真实 Auth／业务／记忆／恢复及 PI-2 继续禁用。

## 当前唯一工作单元：已批仅本地 Node HTTPS 入口与承载评估（本地完成；云端方案／资源未批准）

- **明确批准与范围：** 原 Worker 运行方案受阻且局部 TLS／函数测试不能补齐完整路径，Agent 提出执行层调整的有界 Plan；用户选择 `approve_local_node`，允许在仓库内实现标准 Node 请求入口、针对性本地集成与免费承载公开评估。保留 PG、存储协议和全部安全要求，不创建账号／云资源、不部署、不访问秘密或真实数据。这不是 §8.10 原批准的重复申请，也不扩大其 Worker 云端 20 次到新 Node 承载；仍为 PI-1 同一合成依赖目标，不新增离线模型／PI-1.24 或进入 PI-2。
- **实际实现：** 新 [Node listener／测试／runner 与说明](experiments/session-runtime-probe/node/README.md)只做请求入口，完整复用原合成 Fetch 处理器、TLS PG、加密、协议和四个 SQL。库无自行监听／读取环境／目标发现；可信显式 origin／配置快照，真实 Node 直接 TLS 1.2／1.3、精确原始 path／Host、拒绝重复关键头及所有代理转发头，raw body 整体 1 秒／32 bytes，响应有界／不缓存，无原始错误日志。不把代理头当 TLS，**不直接部署该 direct-TLS 库到代理型宿主或删除检查试通**；尚缺平台 Web Request／origin／raw-body／关闭语义。
- **新本地验证：** [node-entry-validation.json](experiments/session-runtime-probe/verification/node-entry-validation.json)为 `LOCAL_NODE_HTTPS_PASS_CLOUD_NOT_RUN`，H01–H14 **14 passed／0 failed／0 not run，exit 0**。实际 49 个回环 HTTPS＋2 明文反例：20 配方、1 独立坏 PG CA、30 边界请求；边界合计零 PG，独立明文／伪造转发头及配置快照不可激活分别验证。21 次 runtime 连接尝试／21 end 请求及事件，19 次实际 TLS＋SCRAM-SHA-256-PLUS、真实 peer raw 只观察存在而不报告；坏 CA identity callback 0，错主机走原 callback 恰好 1 次且两反例 SQL 前拒绝。连接峰值 2／provider fetch 0；所有输出否认当前性／授权／服务，acceptance／deployment false。
- **协议与生命周期：** Cookie 属性／回读、并发一方发布、旧句柄退休、后继封存再独立发布、各 ACK／应用响应抑制注入与最后 4 pending 均经新 HTTPS 入口验证；仍是受控注入，不声称自然断网。相同 Node 进程每 handler 新 Client，不冒称新跨实例／新进程或真实浏览器登录。客户端断开不取消／重发 SQL 或补开连接；所有 handler／server 关闭、runtime backend 0 才精确清理自有夹具，PG／HTTP socket／owned HOME 清理确认，不外推托管排空／恢复。
- **证据复用与冻结：** 新报告绑定 15 输入、13 前置保留路径及 4 已安装驱动大小／SHA-256。原应用／SQL、manifest／lock／build／Worker 配置／旧测试／原生补充／历史报告未改；原主报告 19／原生 9 指纹有效，复用 **20 passed／1 failed／6 not run** 及 TLS3／函数4，不重跑、不重写或累计。3 个新源码 `node --check` 通过；没有安装、升级或 fresh audit，既有 lock-bound 0 漏洞快照只作原 gate。有限收口检查通过：精确 9 路径（5 新）、15 新输入／13 保留路径、原 19／9 输入、5 个不同驱动文件、3 冻结摘要、22 个新增本地链接／3 片段及 7 类增量隐私形状；原身份整份 58718 字节、五条已批 Worker Plan 和 193507 字节状态历史后缀完整保留，owned Node HOME 残留 0。暂存／远端继续按精确路径回读，不扩大为全仓审计。
- **有界公开评估：** 新 Node 说明记录固定 Supabase Edge Runtime `ccb19667180acc15f4aab69980822cf077ab4422` 的 5 文件大小／Git blob 核对：所读 Node polyfill 的 getPeerCertificate 占位与空 checkServerIdentity 不能满足当前 pg 断言；未安装／运行或推断实际托管版本，也不判定所有 Edge TLS 不可行。Vercel 官方 Node／版本／Hobby／fair-use 文档仅支持标准 Node／22.x／免费候选方向，不是已选择供应商、账号适用资格／余量、零费用、精确托管版本、原始 Request／平台 TLS／实例生命周期或目标池／CPU 实证。没有为补池样本安装额外运行时、实现认证代理、切换服务端机制或伪造证书。
- **原 Worker 停点保留：** W07 的 `checkServerIdentity`／`ERR_OPTION_NOT_IMPLEMENTED`／identity0 和 W08–W13 未运行不被 Node 成功覆盖；原生 TLS3／实际 pg 选择函数4仍只是前置限定证据，普通-only 池仍为条件候选。无受支持等价 Worker 适配器／托管机制／池／CPU／通道／免费预算依据，不再重复相同局部实验。Cloudflare 原入口未探测或替换；本轮只看 Supabase 工具目录，无项目查询、SQL、秘密／配置／私有日志访问。
- **交付与下一停点：** 固定 `arena/ea1d33df-alaxee-personal-intelligence`，本次父提交 `817fc00969eb4196b7cb7e95cc599f7029185b0d`；仅当前分支独立提交／推送并更新原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)，base main／无父 PR 变更，精确 SHA 以包含本检查点的 Git／PR 回读为准。当前本地批准已完成；下一是适用免费承载／托管信任边界、受控 Secrets／部署与有界运行／失败停用／静止证据的具体方案及相应资源决定，未批准就不创建或部署。**现在不需要用户 Secret／SQL／改权限／部署动作**，不重新批准已完成本地范围，不推 main／Ready／合并、不借 Start／旧目标／管理员或引入费用。目标 SQL／Secrets／部署／HTTP 均 0、原 Worker 0/20；整个 PI-1/G03/G07/P-03/R 未验收。

## 前置 Worker／原生机制检查点（817fc00，历史）

> 下文完整保留原检查点及其“当前／本次／下一步”用语，仅描述 817fc00 与更早证据；不覆盖上方本次明确批准的 Node 本地变体，也不将任何历史许可延长到新承载资源或部署。

> 当前检查点：用户已明确“允许在现有 Worker＋专用 PG 上做一次仅合成数据的验证”，[身份规格 §8.10](docs/architecture/PI_1_3_IDENTITY_CONTROL.md#synthetic-session-runtime-plan)已批准。本次续作纠正 `enableChannelBinding=true` 是 opportunistic、不是强制 PLUS；原生 TLS **3/3**，另列实际驱动函数控制 **4/4**，均非完整认证／应用适配器通过。公开池的普通-only 分支只是条件兼容候选，目标未观察；PLUS 仍缺真实证书接口时拒绝。前次主配方 **20 passed／1 failed／6 not run** 的 19 输入未变，复用不重跑，W07 仍受阻，**当前不可部署，云端未执行**。不是新增离线模型、真实认证、PI-1.24 或 PI-2；目标 **0/20**，真实登录、业务与恢复继续禁用。

## 当前唯一工作单元：现有 Worker＋PG 的合成存储／运行依赖验证（已批准；本地受阻，云端未执行）

- **批准边界不变：** 仅现有专用 Worker／PG，应用自有隔离 Schema、这些新对象的 RLS／授权及受限角色、专用秘密和受保护有界验证部署；不动托管 Auth／既有 RLS／Data API／回调，不访问真实账号／session 行或数量、JWT/JWKS 或记忆，不借 Start／旧目标，不新增服务、升级或费用。既有只读目录 Act 已消费，不再重复／扩张。
- **本地实现与审查：** 新增 [session-runtime-probe](experiments/session-runtime-probe/README.md) 与[自审记录](experiments/session-runtime-probe/REVIEW.md)：仅新工程固定 pg 8.23.1、Miniflare 4.20260730.0／workerd 1.20260730.1、临时 PG 17.11 和必要构建依赖。三张新 logged 表／FORCE RLS、非 owner 无成员／DDL 的 runtime、固定入口／参数；事务先持久退休旧查找并占用，才解密／单次合成交换，后继 sealed 再独立提交发布。事务内强制同步提交；未知不重发／超时清除／恢复旧句柄；ACK／响应丢失为明确注入，不冒充自然网络故障。PUBLIC TEMP／Schema CREATE 仍赋 DDL 能力就拒绝，不修目标既有 ACL 或先试宽权角色。精确停用／RESTRICT 清理保留未决，确认标志不是静止证明。
- **主配方前次结果复用：** [绑定 19 输入的报告](experiments/session-runtime-probe/verification/local-validation.json)为 `LOCAL_BLOCKED_WORKER_TLS_CLOUD_NOT_RUN`；`f843f34` 交付前 `npm test` 退出 **1**，20 passed／1 failed／6 not run，acceptance=false、deployment=false。本次 19 指纹均未变，不重跑／重写或将旧结果说成新增通过。N01–N14 14/14 通过，固定 20 槽每 handler 一个新 Node 进程／一条连接／零提供商请求，并发峰值 2；另列 N14 本地 admission COMMIT ACK 隐藏后 open call 保留／无交换／精确删除拒绝。W01–W06 为准备／权限／公共拒绝混合检查（部分在 Node 宿主），W07 第 1 槽真实 workerd TLS 失败，W08–W13 未运行。3 个自有临时 PG、全部 workerd 与 20 个 Node handler 均停止，私有临时材料已移除；不把本地清理当成云端排空证明。
- **TLS 硬停点：** `ERR_OPTION_NOT_IMPLEMENTED`／`checkServerIdentity`，实际身份 callback 0 次；没有成功 workerd PG 配方、槽 19 主机反例或共享事务池证据。[固定公开源码记录](experiments/session-runtime-probe/verification/runtime-tls-blocker.json)解释此候选阻塞；不删回调／静默忽略／降级 runtime 或兼容日期来变绿，不推断所有厂商原生路径均不安全。当前 bundle 209077 bytes／SHA-256 `4c61dcadf6df291bbc07eef65bf2a1cfb50506d71a47667eb93915162015845a` 只标识失败候选，不提交生成 bundle 或授权部署。
- **原生 TLS 续作：** [独立报告](experiments/session-runtime-probe/verification/native-tls-validation.json)为 `LOCAL_NATIVE_TLS_ONLY_PASS_APPLICATION_BLOCKED_CLOUD_NOT_RUN`，TLS 3 passed／0 failed／0 not run／exit 0；9 输入指纹，8 个 reason 控制另记。T01 改读完整 ≤4096 bytes／整体 3 秒的加密 AuthenticationSASL 帧，实际提供 PLUS＋普通 SCRAM；用真实驱动选择函数检查这份列表，得到 peer_certificate_required，未生成／发送认证响应。T02／T03 依据各 case 独占本地原生校验器的明确证书原因确认拒绝，无挑战／机制列表；JS 错误仍 unclassified。`opened` 全部兑现仍不作证据。仅固定合成 StartupMessage，无密码／认证响应／SQL；stderr 仅 8192 字符内存环。最终补充 PG／3 个 workerd／HOME 停止或移除已确认，不外推云端排空；前次精确清理的 3 个启动失败保留 HOME 不再操作，也不追写旧 cleanup=false。
- **机制协商纠偏：** `enableChannelBinding=true` 非 require-PLUS。D01–D04 在 Node 内存调用已核 SHA-256 的实际 pg `startSession`，truthy opaque stand-in 不是 TLS socket／Client：普通-only 用 GS2 y，普通＋PLUS 仍优先 PLUS 并缺证书即拒绝、PLUS-only 拒绝、未知机制拒绝，**4/4**；不输出或发送生成 nonce／初始响应，不算完整 SCRAM／产品认证或新状态模型。[审查记录](experiments/session-runtime-probe/verification/native-tls-source-review.json)另核公开 Supavisor v2.10.1／`83ca93e1f463f37ff7882aaa87f810a0de5ef9cc` 的 5 个文件大小／Git blob：SCRAM 分支普通-only、接受 y，但 TLS 认证方法还受 feature flag 影响。未安装／启动池、未读目标配置或观察机制；不能推出托管版本／行为。应用、选项、兼容日期均未改，不过滤 PLUS／伪造证书；缺 peer API 只条件阻塞 PLUS，不一律排除共享池。源级候选不替代 CA／主机校验、完整 workerd PG／目标池／预算／CPU 证据，真实目标机制必须纳入原 20 次受保护预算，不另加握手或重复已消费 Auth 目录 Act。Nov17 源码截点及较新 tag metadata-only 边界不变。
- **依赖与冻结：** 新工程初次 registry 扫描 3 个 high 包条目，以 Miniflare 下 undici 7.30.1／sharp 0.35.5 定向 overrides 修复；[最终 lock-bound 快照](experiments/session-runtime-probe/verification/dependency-audit.json)退出 0、各级及总数均 0，不是本次 fresh audit 或供应链审计。续作没有安装／升级／audit fix／改 lock 或应用／SQL／构建配置，旧 suite 不重跑、不累计旧计数。本次有限收口检查通过：9 个精确修改路径（无新文件）、3 个变更源码语法、2 个 JSON、3 项冻结摘要、主报告 19／补充 9 项输入指纹、3 个驱动指纹、20 个应用／SQL／lock／夹具／主报告路径不变、238 本地链接／16 片段及 7 类增量隐私形状；47168 字节原身份第 1–8.9 节、3154 字节已批 Plan 和 184933 字节状态历史后缀不变。本工程精确 workerd／PG 二进制存活与原生 HOME 残留均 0，未读其他进程命令行／环境。暂存／远端按精确清单回读，不扩大为完整审计。
- **云端与用户动作：** 仅查看连接器工具目录，Cloudflare 为 unsupported；无获准代办部署／Secrets 通道及实际免费权益／预算依据。目标 SQL／Secrets／部署／HTTP 调用均 **0**，现有入口未探测／替换，无本轮云端残留。现在不要求用户填秘密、执行 SQL、改权限或部署；先由 Agent 落实可验证的受支持运行路径，再将非秘密资源／预算确认、受控 Secrets／部署、一次有界运行／CPU／停用证据按 [README §7](experiments/session-runtime-probe/README.md#7-复现与用户侧动作)整组交接，不再次申请已批范围或借其他通道。
- **交付及下一步：** 固定 `arena/ea1d33df-alaxee-personal-intelligence`，本次父提交 `f843f34db6ff5830e12598ebc2bd0ed188e8b336`；仅当前分支独立提交／推送，更新原 [PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)为 OPEN／Draft／base main，无父 PR 变更，精确 SHA 以包含本检查点的 Git／PR 回读为准。下一技术停点是按实际机制条件落实受支持 PG 适配的 CA／主机校验及完整 workerd 配方，不把 opportunistic 误当 require-PLUS，也不关选项／过滤 PLUS／伪造证书／暗换 transport 或删除 W07。局部／函数通过均不触发云端；现在无需用户 Secret／SQL／权限／部署或重复批准。不推 main、不 Ready／合并；托管 TLS／池／CPU／免费预算、完整 Auth 链／当前性未验证，整个 PI-1/G03/G07/P-03/R 未验收，真实认证／业务／恢复禁用，仍为同一已批单元。

## 前置受支持 API 可行性收口检查点（e1ba67a，历史）

> 以下保留前置单元的范围、待批措辞与结果，只描述 e1ba67a 时点；本轮明确批准以上方新单元为准，不扩大为其他数据／部署或真实登录许可。

> 当前检查点：依明确持续委托继续受支持 Auth API 与现有资源候选的公开可行性审查，收口到现有身份规格，不新增离线模型。发现关闭 SDK 后台刷新不等于关闭手动刷新重试；文档支持原生 PG 路径，但不证明完整链满足 Workers Free 运行预算。下一步需实际新增应用自有权限对象并替换现有空 Worker，已形成一次有界、仅合成数据的待批实测 Plan，尚未执行；真实登录、业务与恢复保持禁用，仍为 PI-1。

## 当前唯一工作单元：受支持 Auth API／现有资源候选可行性收口（公开审查与文档）

- **持续委托与本轮范围：** 前置 `0746960f604b603f39bf7a15abd8b8a7b50928cd` 已将用户“不再逐次批准普通操作”的要求落实到 [AGENTS](AGENTS.md)、[Master Plan](docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md)与[客户端规则](CLAUDE.md)，本轮不重写这些规则。自主核对固定公开资料，仅更新[现有身份规格可行性结论](docs/architecture/PI_1_3_IDENTITY_CONTROL.md#auth-api-feasibility)及待批实测 Plan 与本检查点，不改冻结实现/SQL/manifest/锁文件/历史报告，不重跑旧 suite、不新增 PI-1.24 或同目的模型。高风险、新权限/数据/凭据、资源/费用、部署和阶段验收仍须相应明确决定。
- **前置事实不重做：** 用户已报告专用非生产空入口 HTTPS 正常并显示未启用文本；Agent 未探测，HTTP 状态码/响应头/配置和免费权益未独立核验，不再询问入口是否存在。两次只读目录 Act 均已结束：在既定无其他角色成员关系、非 Auth owner、无 BYPASSRLS 边界下，隔离 SQL 核验角色路线被 Schema USAGE/授予权及 RLS 的所见 PUBLIC 策略条件阻塞。不重查、不建角色试通、不改托管 Auth 权限或借管理员；不扩大成所有策略为空或所有受支持 API 不可能。原始资源标识/回执不入 Git/PR，Start/旧目标与私人运行资产仍隔离。
- **API 当前性结论：** 固定 Auth `387e91f37e00b64b9060352988066bbb685f6e45` 的刷新服务、用户/会话模型与 local/global logout 相关片段已核。标准刷新会检查配置驱动的会话规则并写入/处理刷新材料及活动状态，保留为后续身份实测候选；不是只读内省，也不是发送时原子快照。新 JWT/返回用户须匹配原 issuer/subject/session 绑定，`/user` 只补其实际覆盖的状态，旧响应、HTTP 200 或新 iat 不替代完整权威核验。公开源码、旧健康版本与文档均不证明托管实现/配置、全部账号状态或并发语义；没有真实 Auth 请求。
- **新查明的 SDK 边界：** Supabase JS release `v2.119.1` 的 annotated tag 解析至 `93ef33bbe0bb8c184da1c99a4e22fce622d3b2ad`；所核 GoTrueClient 手动 refreshSession 仍进入有退避重试的网络函数，关闭 autoRefreshToken 不足以满足未知交换不重发。实例内 deferred/storage 检查也不是跨 Worker 原子保存。没有安装/执行/选定该 SDK；后续只评估可证明单次网络发送的受支持适配，不自改 PKCE/认证协议、不用旧 token 兜底。这不是认定 SDK 存在漏洞。
- **存储与运行候选：** 仅保留现有专用 PG 的应用隔离存储＋既有 Worker Secrets 和原生 pg/现有共享事务池候选，不增服务。须实证跨实例持久占用、原版本竞争、未知保存时旧句柄不可继续服务及下一代材料/句柄发布顺序；仅 catch 拒绝、CAS、进程内锁或到时抢占不算解决。应用绝对/idle 期限与最终状态独立核验，不被刷新/后台轮询续活；参数仍未批准。公开文档列 provider session 限制为 Pro 及以上、Workers Free 10 ms CPU/50 子请求/6 同时外连、Token 按 IP 限流；均不是项目权益/配置或容量实测。每 handler 一条 SQL 连接、校验证书/主机、事务内顺序参数化、不跨 handler 共享 socket；实际完整链预算未知，超限只停，不购买升级或加 DO/KV/R2/Hyperdrive/第二网关。
- **下一唯一实质停点：** [身份规格第 8.10 节](docs/architecture/PI_1_3_IDENTITY_CONTROL.md#synthetic-session-runtime-plan)给出一次待批“现有 Worker＋PG 的合成存储/运行依赖实测”Plan。仅新增应用自有隔离对象/RLS/受限角色、合成材料、秘密托管和替换空入口的受保护有界探测，最多 20 次（含双请求并发 2 次）；不触及托管 Auth 权限，不创建用户/真实登录、不读 Auth 行/数量、JWT/JWKS 或记忆，不改回调/Data API，不进入 PI-2。该 Plan 牵涉新的数据库权限对象、运行凭据与部署，不按普通只读直接执行；必须先获明确批准，并落实用户控制的秘密/部署通道。没有通道只交付本地材料；失败先禁用，不换管理员/付费，不盲重发或按超时清未决，清理仅限可证明安全的本单元新合成对象。
- **验证与证据边界：** 固定公开文件通过 GitHub 只读获取并重算大小/Git blob，阅读相关片段；不是完整源码、供应链或托管部署审计。已执行 `git diff --check` 及禁用 Node 选项/编译缓存的内存标准库检查：仅 2 个 Markdown、0644/UTF-8/LF，191 处本地链接/8 处片段/147 个不同目标有效；34911 字节旧身份正文（含原第 1–7 节、8 条未运行反例及 D01–D10）与 178232 字节状态历史后缀完整保留，9 类增量隐私形状与冻结 SQL/ES256 报告/资源评估 3 项摘要检查通过。最终暂存/远端按交付回读；上述仅有限文档检查，不生成运行报告，不重跑旧 suite 或累加旧计数。旧 SQL 输入摘要差异未核销，E01/E03/E04/E07、整个 PI-1/G03/G07/P-03/R 仍未验收，M01–M10/W01–W08 未运行。
- **分支与未做：** 固定 `arena/ea1d33df-alaxee-personal-intelligence`，本轮父提交 `0746960f604b603f39bf7a15abd8b8a7b50928cd`；仅当前分支独立提交/推送与原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)更新，精确 SHA 以包含本检查点的 Git/原 PR 为准。不推 main、不 Ready/合并/部署。本轮无云端项目/数据库/真实 Auth 或凭据/混合配置/私有日志/真实记忆读取，无安装、实现工程、服务启动、Schema/授权/角色/RLS/Secrets/DNS/配置写入、新资源/费用、同步或恢复。

## 前置身份接入设计收口检查点（90cccb9，历史）

> 下列完整保留前置检查点及其“当前/本次/下一步”用语，只描述当时的文档单元；不覆盖上方本次持续委托与新增的限定事实，也不把旧的一次性许可延续到本轮。

> 当前检查点：用户明确批准“仅身份接入设计收口 Act”，仅在现有身份规格中细化第一方 HTTPS Console/BFF、服务端 PKCE/凭据保管、JWT/JWKS 与权威账号/会话核验、受限 PostgreSQL、独立 Owner/Actor/Grant 及最终 gate；本文件同步检查点。只有两份文档，不实现登录/控制 API/SQL 或创建会话存储/角色/资源，不新增 PI-1.24，不进入 PI-2。真实入口/运行时/受保护存储/权威核验路径和零新增费用依据仍未落实；整个 PI-1/G03/G07/P-03/R 未验收，真实恢复继续不可服务。
> 代码以当前 Git/工作区为准，证据按单元区分；本次设计决定不是运行时能力，旧测试未重跑，远端快照不是 CI、合并或部署证明。

## 当前唯一工作单元：身份接入设计收口（仅文档）

- **明确批准与范围：** 用户审查只读 Plan 后回复“批准仅身份接入设计收口 Act”。仅改 [身份控制规格](docs/architecture/PI_1_3_IDENTITY_CONTROL.md#trusted-auth-entry)与本文件，必要文档静态检查、当前固定分支独立提交/推送及原 Draft PR #6 更新。不是实现、读取真实身份/秘密、资源/配置/数据库/费用/部署或后续 Act 许可；同一位伙伴的陪伴/助手及云端权威方向不变。
- **本次交付内容：** 身份规格版本 0.2，第 1–7 节正文和原 8 条未运行设计反例保留，第 8 节收口同源 Console/BFF 与准确回调、标准 PKCE 的服务端交换/流程绑定、仅不透明 Secure/HttpOnly 浏览器会话、提供商刷新材料加密保管、刷新/注销范围和未知封闭。未选/装 Auth SDK、未新建页面/存储/模型，不把默认 SSR 共享 token 模式当作 HttpOnly BFF。
- **核验与权限决定：** 签名/时间、公钥信任当前性、Auth 账号/session、Console 会话期限分层，不预设 getClaims/getUser 或 auth.sessions 行存在已证明全部撤销/有效期。用户态 Auth API 语义不足时，仅在新具体审批中考虑最窄 Auth 核验入口；做不到就阻塞。Data API 保持关闭，普通请求只走服务端受限 SQL，不用 postgres/service_role 或连接器管理通道兜底。Owner 映射、Actor、完整 Grant/epoch/治理及最终 gate 仍独立，登录不发默认业务权。
- **资源与实际状态：** Workers 静态资源＋BFF 和同项目 Edge 后端只是候选，未选型/创建或验证。准确 HTTPS origin/回调、运行时/依赖与部署通道、受保护会话/秘密存储、受限角色/权威读取路径及免费适用能力/限额均缺实际依据。不会把默认 Functions 域认定为 Console、verify_jwt 当用户认证，或据 Free/匿名连通样本承诺零费用和真实登录可达性。
- **公开依据与实际静态检查：** GitHub 只读获取并核对 10 份固定公开资料的大小与 Git blob SHA-1，阅读相关片段，不是完整文档/SDK/厂商审计或项目回读。实际执行 `git diff --check` 与禁用 Node 选项/编译缓存的标准库临时静态核对：两路径白名单、普通文件/UTF-8、187 处本地链接/7 处锚点引用/147 个目标有效，原身份第 1–7 节 12660 字节及原状态除顶层标题外 172006 历史字节完整保留；D01–D10 连续、原 8 条未运行反例不变，9 类增量隐私形状筛查、冻结 SQL/ES256 报告摘要均通过。计数只指两文档的静态检查，不是认证测试、全历史秘密或独立安全审计；交付前另核暂存/提交及远端对象字节，不生成运行时 JSON 报告。
- **前置证据保持：** 本地 ES256 单元 `0d91a2f4b99952d98ffd9629152cb5c88bcc464b` 的[验证说明](docs/verification/PI_1_SUPABASE_ES256_VALIDATION.md)/[原报告](docs/verification/pi1-supabase-es256-validation.json)保留 S01–S36 36/36 与 3 项单列对照，本轮不重跑或累加。其 currentness_proven/authorization_granted/service_allowed 仍固定 false，没有接真实会话或旧 API；用户报告 Current 为 ECC P-256、Data API 关闭仍仅作方案输入，未独立查配置/JWT/JWKS。历史 SQL 摘要差异及 E01/E03/E04/E07 仍缺，不将设计或登录前置清单当独立治理/恢复证明。
- **分支与发布边界：** 固定 `arena/ea1d33df-alaxee-personal-intelligence`；父提交 `0d91a2f4b99952d98ffd9629152cb5c88bcc464b`。只在原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)按独立提交交付，base main；精确 SHA/远端状态以包含本检查点的 Git/原 PR Commits 和本轮回读为准。不推 main、不 Ready/合并/部署或主动触发 Actions。
- **下一依赖与停点：** 复审本次实际 diff 后，只针对第 8.7 节缺失的非秘密环境事实提出一次有目标/范围的只读资源确认 Plan；未获许可不查询资源。不自动追加模型/文档、开发服务、读取真实身份或推进 PI-2；所需入口/权威核验/受保护存储不可落实就明确阻塞。真实身份接入、个人知识持久化、整个 PI-1/R 与发布仍分别审批，M01–M10/W01–W08 未运行。
- **本轮未做：** 无项目资源/数据库调用、真实 Auth 用户/Token/JWKS/API key/秘密/混合配置/函数体/私有日志读取；无安装、实现脚本/迁移、数据库/HTTP 启动、公共端口、Schema/Auth/角色/RLS/密钥/DNS/配置变更或新资源/费用。Start/旧目标和私有运行资产不访问、不借用；旧代码/契约/SQL/报告/锁文件、Master/架构/Companion/README/EI/资源评估保持不变，无同步、真实数据或恢复操作。

## 前置本地 ES256 身份断言验证检查点（0d91a2f，历史）

> 下列完整保留前置检查点正文及其“当前/本次/下一步”用语，仅指 0d91a2f 及更早单元；不覆盖上方本次两文档设计收口，也不延续旧许可。精确提交/推送与原 Draft 交付已完成，原运行证据未重跑。

> 当前检查点：用户明确批准“仅本地身份适配验证 Act”后，新增独立 Supabase ES256 身份断言验证；最终 S01–S36 36/36 与 3 项单列负向对照通过，仅新模块/测试/runner/说明、专用报告及本文件。用户报告 Current 为 ECC P-256、Data API 关闭，仅作方案输入，未回读配置或真实 JWT/JWKS。成功也固定 currentness_proven/authorization_granted/service_allowed=false；没有真实会话/Owner/Actor/Grant 接入或云端/数据库操作。历史 SQL 摘要差异仍未知、原单元未完全通过；E01/E03/E04/E07 等仍缺，真实恢复不可服务。
> 代码以当前 Git/工作区为准，运行证据按单元与输入指纹区分；远端快照不是 CI、合并或部署证明。

## 当前唯一工作单元

- **全局阶段：** PI-1 — 架构与数据契约设计。本次仅独立本地身份适配证据，不自动编号 PI-1.24，不进入 PI-2/业务或真实恢复；整个 PI-1/G03/G07/P-03/R 未验收，M01–M10/W01–W08 未运行。
- **明确批准：** 用户审查“独立身份适配验证”Plan 后明确批准“仅本地身份适配验证 Act”。范围为独立子目录、专用测试/报告、必要状态更新及当前固定分支原 Draft 交付；不是登录/资源/数据库/配置/费用/部署或后续所有 Act 许可。
- **当前实现：** [独立 ES256 profile](contracts/identity/supabase-es256/README.md) 仅接收可信 issuer/有界 PUBLIC JWKS/显式寿命设置；实际 JOSE 验签，精确 authenticated 单一 audience、用户 role/anonymous/aal、UUID 与时间检查。nbf 缺省合法、存在严格校验，不伪造它或修改旧 profile。输出最小冻结身份断言，不从附加 claims 得 Owner/Actor/Grant，不提供当前状态“默认通过”替身，不接旧 API。
- **用户提供的配置事实：** Current 为 ECC P-256（ES256）、Data API 关闭；均为用户查看控制台后的报告，不是本轮独立运行核验。保持设置不变，不再索取密钥/Token 或完整配置，不推断 REST/Auth/Storage 或整个项目安全。
- **实际验证：** [专用说明](docs/verification/PI_1_SUPABASE_ES256_VALIDATION.md)及[JSON 报告](docs/verification/pi1-supabase-es256-validation.json)：Node v22.22.3/Linux x64，四模块语法检查与最终36/36通过，无fail/cancel/skip/todo；3项临时副本削弱分别令S04/S10/S18指定断言失败，不与方法或历史计数相加。首轮通过后修正runner失败阶段标签，并将userinfo假URL反例改为内存构造；分别重检改动模块并重跑专用验收，最终指纹匹配，verifier与断言不变。复用已安装jose@6.2.17；两原manifest/lock及四程序和47个JOSE公开运行文件前后不变，非独立供应链审计。
- **隔离与边界：** 假issuer/身份与不可导出内存私钥；子进程不继承父环境，常用网络入口tripwire计数0，但不是OS网络沙箱。只复制三新模块与公开依赖；原始TAP/材料不落盘/报告，自有测试scratch已核对清理。成功/失败都固定currentness_proven=false、authorization_granted=false、service_allowed=false；不把解码/验签、aal2或静态key集合当真实当前会话/撤销/最近MFA/权限证明。
- **当前分支与交付锚点：** `arena/ea1d33df-alaxee-personal-intelligence`；父提交 `b0bf0925893412ad532c9171e5482ff704d7d753`（执行输入证据收尾已交付）。本单元只在该分支独立提交并更新原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)，base main；精确交付SHA/远端状态以包含本检查点的Git与原PR Commits为准。无main推送、Ready、合并或部署。
- **保持不变：** 原identity/read/raw/HTTP实现、SQL/fixture、所有历史报告、manifest/lock、Master/架构/Companion/README/EI与资源评估不改；前置b0bf092及更早证据保留，历史SQL输入差异不解释为已证明平台改写或自动通过，不重写/重跑。
- **下一依赖与停点：** 先复审本单元实际diff/证据。真实接入仍须具体Plan：可信第一方Console/准确回调和受保护凭据、真实登录/PKCE与JWT格式、受控JWKS当前性、账号/会话权威查验、稳定Owner映射与独立Actor/Grant及最终gate、受限云SQL角色/凭据托管/运行时均未落实。同项目Edge只是候选、Data API保持关闭，不以管理员连接或verify_jwt开关代替这些边界。独立治理/当前头/持久隔离/旧执行者覆盖仍缺，不自动追加下一模型、服务或云实验。
- **本轮不做：** 不调用项目资源/真实Auth用户、JWT/JWKS/API key/秘密/混合配置/函数体/私有日志，不连接/启动数据库或HTTP/公共端口，不改Data API/Auth/Schema/角色/RLS/密钥，不新增项目/服务/依赖安装/费用，不访问Start/旧目标/私有运行资产，不自动同步、迁移/恢复或部署。普通工作只在上述批准范围内自主完成。

## 前置执行输入证据收尾检查点（b0bf092，历史）

> 下列保留原收尾检查点及其“本次/当前”用语，仅指 b0bf092 和前置时点；不覆盖上方本地身份单元或将旧许可延续到本轮。原证据正文保持，未重跑。

> 当前检查点：前置postgres ACL加固 `6f4692e` 和单次回滚实测 `a7650d1` 已交付；后者仍有输入摘要差异，不能记为完全通过。本次只续查执行输入证据：原SQL与已提交版本一致，固定PG资料说明current_query是数据库客户端查询文本，当前连接器目录未承诺与工具query参数逐字一致，也未列按原请求取回执行输入的接口。这不证明发生过平台改写，差异原因仍未知；没有新增项目详情/SQL或配置/日志读取。前次逻辑无残留及所选目录不变结论仅按原时点保留，Data API/Auth/独立治理及E01/E03/E04/E07仍缺，真实恢复不可服务。
> 代码以当前 Git/工作区为准，运行证据按单元与输入指纹区分；远端快照不是 CI、合并或部署证明。

- **全局阶段：** PI-1 — 架构与数据契约设计；PI-1.1–1.23限定证据保留。本次只是原有界ACL/自动RLS实测的执行输入证据收尾，不新增云端验证、模型/组件或PI-1.24，不进入业务Schema/应用实施、PI-2或真实恢复；整个PI-1/G03/G07/P-03/R未验收，M01–M10/W01–W08未运行。
- **当前单元：** 原批准实测单元的证据续查与两文档收尾：只读已知Git/PR、3份固定PG公开文件相关片段及1次连接器工具目录，原SQL冻结。本次只修订本文件与[资源评估](docs/architecture/PI_1_RECOVERY_RESOURCE_ASSESSMENT.md)，必要有限静态检查及固定分支原Draft交付；不新增目标元信息/数据库调用，不读取查询日志/用户SQL片段/混合秘密配置，不为对齐摘要追加校准或重跑。
- **前置交付：** PI-0及PI-1.1–1.23各自限定证据均在原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) 按独立提交区分。PI-1.23 `92c26febeae221665a25eaf8b6722d88cbc019ea` 的28/28＋22/120只离线内存模型；122的36/36＋30只原本地会话/xid/Owner存活窗口。资源评估 `83bd4d804dd84b072a95c182d34ff25860a0bcf9` 的2远端blobs/168818字节、Start边界 `e4aaf38c42f3c4af79af39b087e332effe291460` 的2远端blobs/176371字节及完整消息已核；旧证据正文保留，不重跑或改写。
- **当前状态：** 输入同一性仍未核销，既不是已证明平台改写，也不是已证明ACL/RLS行为失败。PG current_query只说明数据库客户端提交的查询文本（可能多语句）；工具query参数到该文本的映射未获原请求关联证据，当前目录也未承诺这个逐字契约。前次工具自报守卫路径完成及独立回读的测试表不存在/五类目录不变照原限制保留；公开源码和一次新的校准调用都不能追溯补证那次输入，不据此将本单元改为完全通过。
- **当前分支：** `arena/ea1d33df-alaxee-personal-intelligence`；原始 main 基线 `1ca9286275e1cb671a9501f305a8f87608c5fad9`。Arena 分支固定，顺序单元用独立提交区分，不创建/切换分支。
- **Git 发布锚点：** PI-0.2 原实现 `b34a638d836212ab50cf8f226a1a3a7a05dce896`，只读补充 `497e1dd3413f6a827c7450d38eb9b5a1411c88f8`、收尾 `a4e1fbca3871994f5c11c343b7c4937502557b55`；PI-1.1 `b7c3f20235fd988bca1e288205b25f0a299e614a`，PI-1.2 `5b337a9237b4f0c9e611e84926f349ee188266b4`，PI-1.3 `445efd83d81dcdefdf2dd98bda04e8a5eac047b1`，PI-1.4 `1f90c72db804c06279928a0ba758ced77ebf230b`，PI-1.5 `93d73fb6acc658a334fe3e74180da2d1a73dfaa4`，PI-1.6 `2e20d3b2da23fcb36e5540eecae831a4008309d4` 均已推送。PI-1.7 首版 `da37874e7f8dcd4261a054e5167287d93a4f6239`、单一伙伴复审 `aa06de773bc5362fe940a4f194133c8c2686eda6` 已推送；PI-1.8 `a3dff709ddd6f8be97776f9ead19dd7d6761c868` 已推送；PI-1.9 `179a9a698c198465cacfaf56742a16938602f2b4` 已推送；PI-1.10 `699528819aedaa1722c1f1a41b53c62a0f5203c8` 已推送；PI-1.11 `0370493457a276a3a9d2ed4a1523c59a51f770bc` 已推送；PI-1.12 `2909ea86cd6aa2f4e3351924afcb5ec82481a6ef` 已推送；PI-1.13 `16c888a207e1c35901f7e75b2878641fa2b7b683` 已推送；PI-1.14 `25eb295dcc16336ec2364514d5ee6e1d7f8451fa` 已推送；PI-1.15 `b3f98033a5e94a709ad488c0fc53a1778cef7973` 已推送；PI-1.16 `2649f67e367e332042c630907d0e854fe0c7926c` 已推送；PI-1.17 `3a5b6d4699dae9ab2e1f5f18a4956b0f5923f0ab` 已推送；PI-1.18 `753b6d3244f69910e4c69a3afe2a82f84287a041` 已推送；PI-1.19 `114070c5122e006d82e83414d1bb5510ca77c1a2` 已推送；PI-1.20 `1faa9bdd0f95f8763041a13e2962cb4c2d564a3e` 已推送、14远端blobs已核；PI-1.21 `ec1856caafdf1f461ba22a08e0ea394444498767` 已推送、16远端blobs已核；PI-1.22 `054549991359d530e50f804e20e259d057e37eb7` 已推送、17远端blobs已核；世界/生活线/贴屏五文档 `5d730caf2dd088599f5208ed5214aba8aee2876c` 已推送、5远端blobs/315980字节已核；壁纸优先级校正 `9807ab06592e50473f80a60faa37b5cc3ce202b3` 已推送、5远端blobs/322767字节已核；PI-1.23 `92c26febeae221665a25eaf8b6722d88cbc019ea` 已推送、12远端blobs/438254字节及完整提交消息已核；资源/恢复权限评估 `83bd4d804dd84b072a95c182d34ff25860a0bcf9` 已推送；Start边界 `e4aaf38c42f3c4af79af39b087e332effe291460` 已推送；前置普通目标元信息接收 `a67cd2c25d4d167bc47e607e2bd912592f31f99b` 已交付。替换目标接管/只读基线 `d841605e7644e972b5efde3243ce81ee87224cd1` 已交付。应用创建身份ACL加固 `6f4692e909f23c31150daded07f1184a676d8653` 已交付。有界回滚实测/证据停点 `a7650d117bb67a5c3eb0239836fa80f24af94e4e` 已交付，3远端文件/213003字节及原Draft追加已核。本次以a7650d1为父提交，仅两文档执行输入证据续查收尾；精确SHA/发布状态以包含本检查点的Git/PR Commits为准。
- **既有授权与决定：** 用户持续要求无真实决策不必停止；在可靠写入 Plan 中明确选择 `deleted_memory_replay_marker_policy=allow_minimal_protected_markers`：删除正文后可保留受保护、无正文/聊天/凭据的最小防重复/防复活标记，仅用于去重、防受控旧请求复活及恢复对账；不能用于记忆召回/画像/模型上下文。必要 ID/版本/摘要仍是个人元数据，可能比正文留得更久；相应身份永久退役、受控旧副本/队列与治理安全对账等条件满足后清理。这只确认 C-02 的该子规则，**不是**真实数据持久化、保留天数、receipt 窗口、全部 C-02/独立设施或部署许可。PI-1.13/14/15 当时分别限离线指纹/本地 ledger/控制存储；PI-1.16 仅协调无正文效果/绑定结果/控制确认与配对 gate，PI-1.17 仅本地事务许可/锁屏障；PI-1.18 另经有界 Plan→Act，仅复用既有 pins/新自有临时合成 PG 补控制侧许可/条件维护与已提交原 pending 私有对账，不执行/新预留、不清缺证明/回滚/未知 pending，内部过期 marker 不重发 receipt/引用。前置 PI-1.19 仅离线终态模型（30/25、9,216 限定调度），无 SQL/取消 API。前置 PI-1.20 经有界 Plan→Act，仅在一个新临时合成 PG 实现原 issue/已提交注册、连续本地 journal 与严格关闭（39/32）；自身无控制确认。前置 PI-1.21 在120交付后完成只读依赖 Plan，用户通过 `pi121_plan_review=approve_act` 明确批准 Act：只复用既有 pins/新自有临时合成双PG，新增独立版本控制终态历史，先预留实际COMMIT再合成桥接注册、本地终态实际COMMIT后重新取Owner证明并持至控制实际结算。配对不执行效果/新预留/补注册/关闭，不删除pending；未知控制结算保留连接/锁并封闭实例。旧源/SQL/generation/历史/报告/pins不改，无安装/真实数据/云/费用/业务/HTTP/完整取消或恢复许可，宿主/桥接/管理员仍为TCB。前置PI-1.22在121交付后先只读核依赖/真实Git/原Draft，用户通过 `pi122_plan_review=approve_act` 明确批准仅存活窗口内原事务再观测/安全退役；使用新自有临时合成双PG/既有pins，原本地会话/事务/Owner必须存活，不接管旧实例或扩大到进程丢失恢复。再观测不执行效果/确认/新预留/补注册/关闭/fence、不删pending，无法证明仍隔离，无跨实例持久隔离/启动门禁或独立当前头/不同恢复域。旧源/SQL/历史/报告/pins冻结，无安装/真实数据/资源/云/费用/业务/HTTP许可。不把marker产品选择或旧实验批准追溯扩大到全部未来Act、真实持久化、其他期限/来源/资源/部署。
- **前置PI-1.23明确批准：** `pi123_plan_review=approve_act` 只准恢复准入证据契约、有界离线参考模型/夹具/测试、专用runner/新报告、三蓝图及README/PROJECT_STATE/EI状态更新与当前分支Draft交付。独立当前性/历史连续性与持久隔离设施未提供就记为阻塞，不伪造恢复；合成authority只是测试前提，不能称跨进程持久隔离、真实当前性或业务授权。不新增数据库实验/依赖安装/真实数据/云/资源/费用/应用开发，不把本批准或此前“继续”扩成所有未来Act。
- **前置资源评估明确批准（83bd4d8）：** 用户在只读核查/两路径Plan审查后选择 `recovery_resource_plan_review=approve_docs_act`，仅准新增资源与恢复权限评估、更新本文件、必要静态核查及当前分支原Draft交付。该批准本身没有资源创建/借用、付费/升级、真实数据/秘密/组织或项目查询、数据库操作、安装、下一模型/组件/应用实现或后续Act许可；之后的必要组织/项目元信息准备另按既有许可记账，不追溯扩大此批准。
- **前置Start澄清（e4aaf38）：** 用户说明Start是独立浏览器标签页项目，可有自身功能、未来可能接入Agent接口，但不是Intelligence重心；确认独立项目/可选授权API、不借资源后明确“没错，可以继续”。当次仅原两文档边界/状态校正和Draft交付，没有新增组织/项目/数据库查询或API/应用实施；Start不直连核心数据库、不获特权密钥/默认全库访问，不复制记忆核心或另拆伙伴。这些边界继续有效。
- **前置目标创建与接手（a67cd2c，历史）：** 用户随后明确回答已有Cloudflare账号但无专用环境、Workers Free、Supabase控制台明确显示可另建免费项目；按“一个免费专用空项目”准备方案在供应商控制台创建，密码设置/保管由用户负责；报告“已经创建”，要求能代劳的普通工作由Agent自行做。Agent本轮只做必要列表发现及新目标元信息核对、原评估/状态两路径更新、必要静态复核和固定分支原Draft交付；不要求用户复制编号/密码或判断技术安全。委托不扩成读取真实业务/秘密、新SQL/迁移、Auth/RLS/密钥变更、更多资源/费用或部署许可；高风险/新权限边界仍需具体有界方案，不反复确认普通工作。
- **前置文档批准：** 用户明确希望一位有形象、屏幕世界、不同场景/持续日常，能聊天也能办事的伙伴；审查五文档Plan后补充“靠近屏幕来靠近我，把脸贴在屏幕上，注视着我说话……不只是转头，批准”。本次批准只覆盖这五份文档的编辑、必要静态复核、当前固定分支独立提交/推送及原Draft #6更新；不新增应用/模拟器、Schema/API/SQL/报告、角色资产、安装、供应商/付费选择、真实数据或设备/摄像头/麦克风/读屏/位置追踪/云/资源/费用许可，也不批准所有未来Act。
- **前置壁纸澄清与当次继续范围：** 用户指出桌宠、壁纸、独立窗口只是提出过的实现备选，倾向“类似壁纸的场景，就好像屏幕里是另一个世界一样”，桌宠/独立窗口可能后续再考虑，并明确可以继续工作。本次按这项对已批准蓝图的直接纠正继续普通文档校正、必要静态复核及当前分支独立提交/原Draft交付，不反复索取普通编辑许可；不把“继续”扩成下一技术Act、应用/引擎/资产/安装、真实数据/感知/设备/云/资源/费用或Ready/合并/部署许可。
- **云端停点：** 原SQL不改写/重跑，不新增SELECT校准、目标详情或数据库读取。上次逻辑回滚只读确认不是本次重新认证；固定PG资料与工具目录不足以解释输入摘要差异，保持未完全通过，不以措辞修正或新样本降低验收。继续沿用原新普通目标，不借旧目标/Start，不改supabase_admin；零新增费用、不增建资源、不查账单/额度，Data API/Auth/可信入口、独立治理/恢复权限仍待落实。
- **历史单独数据授权（已执行，不延续到本轮）：** 用户选择“允许，仅只读检查”，限定当次 PI-0 收尾读取 **Arena 中本项目现有的 `data/memory`**，核对格式、版本冲突和历史结构。不输出正文或事实 ID、不修改记忆/删锁/上传/同步；汇总仅保存在 Git 忽略的 `backups/` 私有检查点，不提交到代码仓库。不包括用户电脑、其他存储根、模型/Machine ID、内容导出或任何写入；不能解释为长期、自动、重复或跨目标的采集许可。私有检查点不随 Git 克隆分发，其他环境不得假定它存在。
- **本轮仍不做：** 本次续查没有项目详情/SQL、配置/密钥/日志/业务或私有数据读取及任何数据库写入，不索取凭据或导出完整工具/会话历史。原批准的一次合成回滚事务不重发，原SQL保留以便审查，不改写成新“通过”脚本；不创建表/策略/函数/角色/成员或手动执行辅助逻辑，不改Auth/Data API/托管管理员。无备份/迁移/恢复、旧目标/Start访问、资源/费用/安装/应用/同步/主动Actions、Ready/合并/main推送或部署；原批准不延续为后续数据库Act。

## 执行输入证据续查（原单元收尾，不重跑）

- **文件层：** [原SQL](contracts/postgres/cloud-baseline/acl_rls_probe.sql)仍为14557字节，SHA-256 `2ed04f8c6373baacd23e794ea9a9516259e1ca5dab5aa221d0a83942613e407f`，与a7650d1逐字一致；本次不改它，也不重复其数据库动作。这个本地不变性不是工具提交参数或服务端接收文本的证据。
- **三层不可合并：** 本地文件、连接器execute_query的query参数、PostgreSQL数据库客户端查询文本分别看待。[固定PG语义与代码依据](docs/architecture/PI_1_RECOVERY_RESOURCE_ASSESSMENT.md#query-input-evidence-boundary)支持current_query返回最后一层，可能包含多条语句；没有把调用者的文件摘要定义为它的契约，也没有依据把差异归因于PG自动去空白或平台包装。
- **当前可得契约：** 连接器目录只列SQL字符串输入及执行说明，未承诺逐字传递/协议/分句或全批次错误传播细节，也未列按原请求检索执行输入的接口；这不是断言供应商所有审计能力均不存在。未读云函数体、query日志/pg_stat_activity、账号SQL片段、Auth/密钥或混合秘密配置去寻找解释。
- **证据仍缺：** 本轮未取得能把原工具输入与数据库客户端文本逐字对应的原请求关联材料。源码解释函数覆盖范围，不证明该次执行路径；服务端摘要与本地不匹配仍未知，原回执标签/独立回滚回读不升级，**本单元不记为完全通过**。
- **停止无效追加：** 不用新的常量SELECT校准冒充历史映射，不重发原事务、换目标/角色或修改脚本凑摘要。若以后取得获准且不含秘密的该单请求输入/发送语义材料，再限定只读比对；缺证就保留历史未闭合，不要求用户判断技术安全，也不借此进入业务/身份/治理实现或真实恢复。

## 现有目标 ACL／自动 RLS 有界实测（当前，证据未闭合）

- **明确批准与动作：** `singapore_acl_rls_behavior_probe_act=approve_bounded_probe_act`；元信息与只读预检通过后，仅一次显式BEGIN/ROLLBACK批次，局部锁/语句/空闲事务时限。仅一个新普通表及两个整数；不复用或覆盖同名表，不创建函数/序列/索引/策略，不改supabase_admin或重发前置5条ACL维护。
- **提交输入与结果分层：** [SQL输入](contracts/postgres/cloud-baseline/acl_rls_probe.sql)为14557字节，SHA-256 `2ed04f8c6373baacd23e794ea9a9516259e1ca5dab5aa221d0a83942613e407f`；手动审批目标后经连接器提交，不是自动migration或新增服务。回执称全部守卫路径完成，独立回读确认测试表不存在和五类目录指纹一致；**服务端current_query摘要不匹配本地完整脚本，不能核销完整输入同一性，本单元不记为完全通过**。未确定是否连接器包装/语句表示差异，不能把猜测写成解释；原始摘要/资源元信息只留受控工具证据，不入Git/PR。
- **守卫范围与诚实计量：** 提交代码要求建表后已自动ENABLE RLS、无策略/自定义行触发器及初始API表/列授权；三角色无SELECT时只接受查询的42501，随后仅测试表授SELECT，普通角色RLS active且count0，service_role绕过且count2，表拥有者前后count2。回执3/2/1/2是这些预定路径标签，不与旧方法/对照数或M/W相加；不是实际登录、产品Owner间隔离、JWT验证、增删改行为或并发/恢复证据。
- **回滚与不变：** 回读时应用关系/枚举/域/策略0、辅助例程1；其PUBLIC/API EXECUTE仍false、拥有者true。五类目录只比较所选权限/属性列，不读正文、函数体、策略表达式或混合秘密配置；事务内还比较原有列ACL/API角色标志。不是所有数据/配置逐字未变或持续并发fence证明，日志/WAL/OID空洞不在逻辑回滚保证内；前置Auth/Storage零数未重认证。
- **交付与检查：** 仅新SQL＋现有两文档，保留前置ACL加固与更早历史、8E矩阵、原8来源和3个ACL来源；本次另列2个固定PG资料。必要静态/最终暂存/远端回读结果据实交付，不重跑旧suite、不创建仓库runner/报告；SQL完成回执不能替代未通过的摘要核销。
- **下一停点：** 不再操作数据库或自动清理云对象，不以新增写入解释摘要。先以不含秘密的执行契约证据定位输入表示差异；缺证就保留本限制，不替用户降低验收标准。受控入口/身份、Data API/Auth安全核验、独立治理/恢复权限仍缺；后续业务/接口/资源/部署须具体Plan，不自动进入PI-2或真实恢复。

<a id="应用创建身份-acl-加固当前"></a>

## 应用创建身份 ACL 加固（6f4692e，历史）

> 以下仅归前置ACL维护时点，含当时未运行RLS行为测试的说明；不把本轮带输入同一性限制的回滚回执追溯成旧验收或完整新通过。

- **批准与目标边界：** `singapore_postgres_acl_hardening_act=approve_bounded_acl_act` 仅当前新普通目标、postgres创建路径及经核实的既有RLS辅助函数；一次元信息核对不扩大到项目库存/旧目标/Start。原始项目显示名/标识/主机/地区代码/版本/服务状态/时间、对象OID和ACL数组不入文件/Git/PR；只记录去标识的动作与结论。
- **实际维护：** 一个显式BEGIN/COMMIT事务、局部锁/语句时限，先校验身份、目录、ACL原像与函数/触发器属性，再执行5条限定RESTRICT维护：public未来表/序列/函数撤销PUBLIC和三API角色默认权限；postgres未来函数全局撤销PUBLIC EXECUTE；既有无参RLS辅助函数撤销PUBLIC和三API角色EXECUTE。没有GRANT、CASCADE、SET ROLE、成员关系修改或临时/业务对象创建；辅助函数源码未读/改写/执行。
- **回读结果：** 将全局默认（缺项用PG内建默认补足）与public增量一并展开后，postgres的未来表/序列/函数对PUBLIC/API默认授权项分别均0；不是把“pg_default_acl没有行”误当函数默认不可执行。既有辅助函数的PUBLIC/anon/authenticated/service_role EXECUTE均false、postgres仍true；原schema授权和关联事件触发器身份/拥有者/启用模式/标签保持，应用关系/枚举/域仍0、辅助例程仍1。
- **非目标不变与残余边界：** 提交前断言本事务可见的其他默认ACL（含supabase_admin）、非目标例程权限/拥有者及现有关系权限/RLS元信息、全部事件触发器未变；独立回读也见托管管理员相关默认ACL不变。它仍有宽默认授权且本次不调整，不代表已从实际创建路径中禁用；不能把本结果推广到其创建对象、其他未来创建身份或持续无并发变更。全局函数默认调整影响postgres以后在本数据库所有schema创建的函数，未来RLS辅助函数等需显式授权；其他schema已有函数未作追溯收权。
- **失败与未测试：** 任一提交前断言失败的设计是原事务报错回滚；本次没有触发失败、故障注入或回滚演练，未将这些记成通过。结果不明先只读对账、不盲重发；提交后不自动放宽旧授权。未建表或执行辅助函数，不是RLS实际行为、REST/Auth/浏览器直连、全部权限矩阵或安全/恢复验收；前置Auth/Storage零汇总不作本次重新认证。
- **文档验证与发布：** 一次性Node内置检查器及 `git diff --check` 工作区静态复核通过：仅两路径UTF-8/LF/尾换行/无尾空白/100644，172本地链接（3片段）/143不同目标、50旧锚点、144128字节前置接管及更早正文、8E矩阵/原8来源/候选定义保留；新增3固定公开来源与10类有限新增文本形状通过。其他tracked路径及旧源/SQL/契约/报告/pins/三蓝图/README/EI未变，旧suite未重跑。最终暂存一致性及提交/远端/PR回读以原Draft实际交付为准，临时检查器清理不入仓库，精确SHA以Git/原Draft #6为准。
- **下一依赖：** 先确定受控云端入口/身份与应用创建身份的实际使用方式、Data API安全核验渠道和首个有限合成验证方案；独立治理/当前头/持久隔离/旧执行者覆盖及恢复权限仍缺。后续建表/接口/新资源或部署须具体Plan，不以本次ACL收口自动解锁业务或真实恢复，也不再反复建库选区。

<a id="替换目标接管与最小安全基线当前"></a>

## 替换目标接管与最小安全基线（d841605，历史）

> 以下是前置只读单元；其中默认授权/函数EXECUTE及“尚未修复”等只指d841605时点，后续变更以上方当前ACL维护为准；数量与旧证据不重新认证。

- **批准与接管：** 用户指定替换后的专用普通目标、旧目标不再使用；Plan只做一次列表定位/一次新目标元信息核对，未为旧目标再取详情或执行暂停/恢复。随后明确批准 `singapore_target_handover_baseline_act=approve_bounded_act`，仅两条新目标只读查询、原两文档编辑/静态验证和固定分支原Draft交付。原始项目显示名、标识、主机、地区代码、版本、服务状态、时间及账号库存不入文件/Git/PR；本节只记去标识结论。
- **目录与数量：** 过滤PG系统schema，平台管理schema只作对象数量分类，不据此认证未被定制；应用分类中只有public，表/视图/物化视图/序列/外部表/枚举及域均0，一个非扩展附属辅助例程。Auth用户、Storage桶及对象均0；目录输出未截去对象。未查询业务表内容、账号字段、文件/对象内容或Vault秘密，不能概括整个项目全部数据为空。
- **权限发现（未修复）：** 已核指定API角色对public有USAGE、无CREATE；anon/authenticated目录标志无superuser或BYPASSRLS，service_role有BYPASSRLS，凭据不得用于浏览器或借给Start。postgres与supabase_admin在public创建的新关系默认向anon/authenticated/service_role授予广泛权限，含TRUNCATE；新序列与例程也有默认授权。结论限这些创建角色/schema及所查目录时点，非所有创建路径或完整成员/权限矩阵。空表目录无从证明实际行隔离，RLS也不能代替ACL（如TRUNCATE不受行策略保护）。
- **RLS辅助对象（非行为验收）：** 一个返回event_trigger的SECURITY DEFINER辅助例程，PUBLIC/API角色有EXECUTE，关联事件触发器正常模式启用并列有建表命令标签。没有读函数体、执行该例程或创建测试表；返回类型并非普通RPC签名，不能只凭EXECUTE判定API可调用/可利用，也不能宣称自动RLS有效或它已补偿默认授权风险。
- **待核验与阻塞：** Data API真实开关/暴露配置、Auth配置、Edge Functions/外部接入/仓库集成、账单和密钥保管未查；不通过读取混合秘密配置来补证，也未重做浏览器直连测试。E01–E08矩阵与8个既有来源不改，E01/E03/E04/E07实际依据仍缺，真实恢复不可服务。
- **文档验证与发布：** 一次性Node内置检查器与 `git diff --check` 工作区检查通过：仅两批准路径，UTF-8/LF/尾换行/空白/0644、172本地链接（3片段）/143目标、48旧锚点、8E矩阵/8来源、历史证据/候选定义及10类新增文本形状；其他tracked路径未变，14外链未重新联网。最终暂存态一致性及Git/原Draft #6回读按实际交付记录；不重跑旧suite或生成仓库runner/报告，精确SHA以Git为准，不预写自身提交或宣称部署。
- **下一单元：** 针对当前新普通目标提出最小权限加固Plan，明确创建角色/schema、默认表/序列/函数授权及辅助例程边界、Data API核验方式、有限合成验证、失败停点和回退；获具体批准后才写入。不先建业务表、不借旧普通目标当治理库、不增建组件，独立治理/可信入口与恢复权限另需落实，不能靠换目标解锁应用或真实恢复。

<a id="独立治理资源与恢复权限评估当前仅文档"></a>

## 前置普通开发目标元信息接收及资源评估（a67cd2c，历史）

> 以下保留前置交付的依据与范围；其中“本轮/本次”“未执行SQL”等仅指前置a67cd2c，不再指定当前开发目标，也不能将其元信息/未核验结论套到替换目标。

- **交付范围：** [资源评估](docs/architecture/PI_1_RECOVERY_RESOURCE_ASSESSMENT.md)＋本文件，共两路径，以 `e4aaf38` 为父提交。记录用户创建后的普通开发目标接收、证据层级与下一依赖；不新增阶段/接口/模型/runner/报告，不改旧源/SQL/契约/报告/pins或三蓝图/README/EI。
- **已确认项目边界（不变）：** Start独立负责标签页/自身功能，不迁入或主导Intelligence；未来如另批，只经受控API作为获准入口，不直连核心数据库、不共享特权凭据、不复制记忆核心或另拆伙伴。它的现有资源不是Intelligence测试/治理目标；本轮列表仅为发现新目标，不读Start详情/配置/数据库，不借用/改造/迁移。
- **接收事实与依据：** 用户确认Cloudflare账号/Workers Free但无专用环境、Supabase控制台可另建免费项目，并报告按方案完成创建；Agent用一次 `list_projects` 定位、一次仅新目标的 `get_project` 核基本元信息。只确认普通开发目标接收进展，未查表/行/角色、Data API/自动授权/自动RLS/仓库集成或账单，不把创建前建议或元信息当空库/安全/套餐实测。密码由用户在供应商处保管，Agent未索取/读取。
- **分段记账与公开边界：** 初评 `83bd4d8` 当时只读工具目录；其后必要组织/项目准备与 `e4aaf38` 的Start边界交付均保留为历史，本轮新目标接收另记。原始返回及显示名/标识/主机/区域代码/版本/服务状态/时间/账号库存不入文件/Git/PR；只发布用户确认的用途与限定核查结论。8份原固定官方资料保留，本次未重取，不认证账号或配置能力。
- **候选与剩余缺口：** A仍为Supabase数据＋独立专用Supabase PG控制项目，B为Supabase数据＋独立Durable Objects控制目标；普通目标已接收，不等于控制设施已落实或治理路线已选定。Cloudflare账号Free来自用户回答，无专用目标且连接器目录不支持该服务，不改称账号不可用，也不索取令牌/安装CLI绕过。优先核B权限可行性的建议不变；DO的PITR/namespace删除、共同特权及跨PG/发布无原子性限制保留。E01/E03/E04/E07实际依据仍缺，全部E01–E08未验收。
- **费用与进入条件：** 零新增费用不变；普通目标的创建进展不再记作未知，但实际套餐/未来配额未独立核，不据可见数量称名额耗尽。不再创建探测、改成员/组织、升级或腾挪Start等旧资源。下一需面向新目标的具体安全核查计划，明确只读元信息/数据库目录与业务数据的界限及可调用工具；进入SQL、配置/密钥变更、治理设施创建或部署前仍须相应具体有界方案。治理恢复还缺实际权威/先行持久隔离/旧执行者覆盖/恢复权限与密钥矩阵，不加镜像或无限局部测试替代。
- **前置83bd4d8静态复核（历史结果，非本次重跑）：** 当次自有临时目录的一次性Node内置模块检查器与 `git diff --check`、最终暂存态均通过；172本地链接（3含片段）/143不同目标，42份公开Markdown入站扫描，8来源/8E行/两候选、131936字节旧证据正文保留及其他tracked路径不变已核。原始摘要/精确命令已记原Draft，一次性检查器/汇总已清理；不将这些计数充作本次新执行，也不重新认证供应商能力。
- **前置e4aaf38静态复核（历史结果，非本次重跑）：** 当次两路径UTF-8/LF/空白/100644、172本地链接（3含片段）/143目标、旧锚点/14外链范围、评估2–6节及8来源表/132020字节历史正文保留、有限新增文本形状及worktree/staged一致性均通过。实际命令/结果已在原Draft，临时检查器/汇总已清理，不冒充本次执行。
- **本次增量静态复核：** 自有临时目录的一次性Node内置模块检查器及 `git diff --check` 已通过工作区复核：两路径UTF-8/LF/尾换行/无尾空白/100644，172本地链接（3含片段）/143不同目标、旧锚点有效；14外链未重新联网认证。评估2–3/5–6节（含E01–E08矩阵）、8来源原表及本文件132020字节历史正文逐字保留，候选前3列定义/风险不变、仅更新现状；其他tracked路径未变，10类新增凭据/环境形状检查通过。发布以前述内容的最终暂存态一致性复核及原Draft实际命令/结果为准；临时检查器/汇总收口清理，不重跑旧suite或生成仓库runner/报告，不是独立安全审计或实际恢复证据。
- **发布与未做：** 当前固定分支独立提交/推送、原Draft #6保持Open/Draft，精确SHA以Git/PR为准。用户控制台创建不冒充Agent创建；Agent本轮未改远端资源/账号/套餐/配置，未读秘密/业务数据/私有checkpoint/用户设备/模型，未执行SQL/备份/恢复/安装/数据库启动或Start适配/接口/新模型/应用/壁纸/资产，未Ready/合并/main推送/部署/同步/主动Actions。E01–E08实际设施及整个PI-1/G03/G07/P-03/R未验收，M01–M10/W01–W08未运行，既有marker子规则/其他未批C项不变。

## PI-1.23 恢复准入证据契约 / 有界离线 gate（前置，限定交付）

| 产物 | 实际能力与边界 |
|---|---|
| [最低证据契约/边界](contracts/governance/recovery-admission/README.md) | E01–E08：独立权威当前头、连续历史、执行前持久隔离、排除旧执行者、原请求对账、最终受保护使用点、独立恢复权限与另核当前授权；这些是真实适配器要求，非本次设施 |
| [model](contracts/governance/recovery-admission/model.mjs) / [fixtures](contracts/governance/recovery-admission/fixtures.mjs) / [test](contracts/governance/recovery-admission/test.mjs) | 仅同步内存合成参考模型，复用冻结PI119结构审计；A01–A28，120条明确调度；不执行效果、清pending、回收key、关闭/取消或恢复 |
| [runner](scripts/verify_pi123.mjs) / [报告](docs/verification/pi123-validation.json) | 正式28/28＋22单列对照，6模块语法/14输入与副本/Node executable前后匹配，0700自有临时目录清理完成；实际PG方法0，无安装/外部依赖 |

- **为什么不是恢复：** PI122 S12表明原本地backend消失会释放锁并允许维护推进，监督器正确拒绝再观测，但不提供跨实例不可服务。PI121 Q39整体重置可同键再执行、Q40特权caller可伪造hash合法peer，结构/旧签名/新stamp不证明没有更新的删除/撤权/执行。三者旧源码/SQL/报告保留，不复跑旧数据库suite。
- **模型精确前提：** authority初始UNVERIFIED/revision0，只有显式特权 `establishSyntheticPremise()` 引入假定连续性并CLEAN/revision1；reader/ticket仅进程内WeakMap。完整checkpoint配置固定、epoch不后退、原终态/已用key和本地intent精确前缀，最多8attempt/revision16、越界不环绕。IN_FLIGHT/QUARANTINED/LOST没有清除/恢复接口，缺前提/不可用/旧头/分叉/未决拒绝；旧执行者不可排除由非CLEAN抽象状态表达，不是已实现远程fence。
- **最终检查与不足证据：** prepare/finish为两次模型检查；有效最终使用先消费单实例票据，再核availability/phase/revision/完整最终候选。可用性丢失后返回、重建gate、timeout/lock-free/absence/旧签名/新stamp/他称回滚都不能复活旧票或清隔离。没有finish之后的原子性/锁或实际发布保证，所有正常输出model_only=true、currentness_proven/authorization_granted/service_allowed=false。
- **不能消除的反例：** A28故意让特权测试控制器针对旧根谎称合成前提成立，该假authority下可抽象MET，仍不授予任何真实能力。这是缺独立可信权威的证据边界，不是安全恢复/抗特权伪造通过；重建对象只复用保留内存，非Node/OS进程重启或持久quarantine。
- **实际限定调度：** 24种prepare/change/finish/restart排列×checkpoint/inflight/quarantine/unavailable/lost五变化＝120；prepare60/60、finish15模型MET/105BLOCKED，120次内存gate重建。包含finish早于prepare等普通拒绝顺序，不称120次真实恢复/105个攻击，不与28方法/22对照/119的9216调度或M/W相加，不是完备模型检查/形式证明。
- **正式命令：** `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi123.mjs --report docs/verification/pi123-validation.json` exit0；报告沙箱时钟观测UTC **2026-11-18T23:43:31.567Z–23:43:35.750Z**，非root Linux x64/Nodev22.22.3。22＝5实际Node空发现/错误计数/失败/skip/拒绝报告路径不写入＋1重复literal inventory＋16临时新model JS破坏；每个完整发现28、exit1且指定A实际ERR_ASSERTION，bootstrap/其他错误不冒充内容断言，联合冗余破坏明确命名，失败方法明细在报告。
- **开发失败与修正：** 首次方法27/28，A19真正低epoch旧历史先被更早epoch guard拒绝，修正夹具保留当前epoch标签以实际测前缀；随后28/28。首次runner正向28/28，但移除可用性revision增长后，按revision等待的边界测试不终止、被15秒超时拒绝；改为固定次数并逐次断言增长，保留该破坏并完整runner通过。复审另修正拒绝报告路径先赋值仍可能在finally写入的问题，改为校验后赋值并新增真实子进程sentinel不变对照，最终重新完整正式28/28＋22通过。无删测、skip、降断言或把超时计成内容对照通过。
- **证据范围：** 14输入＝4新Node模块＋2冻结PI119复用模块＋8只哈希/复制、从未执行的公开规格/SQL/源码背景；README/集成文档不在这些hash中。0700副本/白名单环境/15秒/约2×1024²字符/进程组与hash是有限测试保护，非hermetic/OS沙箱/硬CPU内存/供应链或独立安全审计。既有报告不重写，全部真实数据/私有checkpoint/模型/设备/云读取权限不扩张。
- **增量静态复核：** 12明确文本路径（6新增/6集成文档），UTF-8/LF/尾换行/无尾空白/常规0644及有限凭据形状；7 Markdown共354本地链接（19含片段）/6显式蓝图锚点/143不同目标有效，并核18入站片段。169受选旧公开contract/脚本/规范/报告/pins与Agent规则同父9807ab0字节/模式；16份仍适用旧报告共339输入hash（含122的32输入）、新123的14输入仍匹配。Master完整阶段、架构8个PI/10个M/8个W原行及未涉及6个G行、2个迁入来源段、本文件122及更早证据正文保留。发布前同内容再核暂存态；一次性检查器/汇总仅自有临时目录，不入仓库，不重跑旧suite或重认证已被后继变更取代的PI0输入。
- **仍阻塞与未做：** 未提供独立可信当前头、真实持久隔离/启动门禁、原执行者排除/认证、不同故障/恢复/权限域或真实恢复，不靠同宿主第二库制造当前性。无数据库实验/SQL执行/安装、真实数据/服务/云/资源/费用、业务/HTTP/MCP/伙伴应用/壁纸或角色资产、Ready/合并/main推送/部署/同步/主动Actions；M01–M10/W01–W08未运行，整个PI-1/G03/G07/P-03/R未验收。后续只读核实现有且获准的独立能力，缺失就继续真实恢复不可服务，不自动进入下个Act。

## 壁纸式世界场景优先 / 其他形式后续可选（9807ab0，前置文档交付）

- **主次关系：** 首要体验像屏幕里存在另一个世界，她生活在其中并可走近/贴屏注视交流；桌宠/独立窗口后续再评估，不是三个并列目标，不作为首版必需外壳或跨壳切换验收。未来若增加呈现仍须复用同一身份、获准记忆与连续生活线。
- **体验与技术分开：** 壁纸式描述世界感，不在本次选定操作系统原生壁纸接口、桌面层窗口或其他承载；临时验证载体也不能自动成为最终产品窗口/桌宠决定或壁纸集成通过。基础记忆管理/文字入口建议不变，不反向把最终伙伴规定为独立聊天窗。
- **精确范围：** 仍只有下方既有五路径；修正当前目标、依赖与未来W01，保留W02–W08、M01–M10原行、贴屏动作及数据/时间/感知治理要求，不增全局阶段。前置5d730ca和122及更早证据不重写、不重跑未变套件；下方旧“三种形式”记录仅为历史备选，不覆盖本次主次澄清。
- **本轮验证：** 自有临时目录的一次性Node内置模块文档检查器与 `git diff --check` 已通过；仅5个既有Markdown路径、UTF-8/LF/尾换行/无尾空白/常规0644，289本地链接（19含片段）/6显式锚点/137不同目标有效，并核18个指向本五文档的片段引用。170受选公开源/脚本/规范/报告/pins（含Agent规则与EI子路线）同父5d730ca字节/模式，PI-1.22报告32输入SHA-256仍匹配；Master完整阶段章节、架构8个PI行/10个M行/W02–W08原行/G01–G07、2个迁入来源段、Companion空间/时间/数据边界和本文件前置蓝图及122更早证据正文保留。W01仅按用户优先级修正，无新增通过体验数。最终暂存复核、实际命令与发布回读见原Draft说明，临时检查器/汇总不入仓库并于收口清理；不是应用/数据库套件、性能或独立安全审计。
- **发布与未做：** 固定分支独立提交/推送、原Draft #6保持Open/Draft；精确SHA以包含本检查点的Git/PR为准。不改代码/API/SQL/契约/报告/pins，不开发应用/mock/世界模拟/角色资产或桌面集成，不选服务/引擎、不安装、不读取真实数据/私有检查点/用户设备或调用感知/模型/语音/云，不创建资源/费用，不转Ready/合并/推main/部署/同步或主动触发Actions；M01–M10、W01–W08均未运行。

## 屏幕小世界 / 连续生活线 / 贴屏互动蓝图补充（5d730ca，前置文档交付）

| 本次允许改动的文档 | 补充职责 |
|---|---|
| [Master Plan](docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md) | 同一伙伴的世界/生活与贴屏目标、渐进依赖；PI-0→PI-7与权限门禁不变 |
| [统一系统架构](docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md#companion-world-architecture) | 世界状态/活动事件/Runtime/表现分工，虚构/现实、时间/感知边界和W01–W08未来未运行情景；不是新表/API |
| [Companion专项](docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#screen-world-experience) | 桌宠/壁纸式场景/独立窗口、走近/贴脸/注视、日常→互动→获准协助→恢复活动闭环与用户控制 |
| [README](README.md) | 对外目标、尚未实现项与世界验收入口，不以底层方法数冒充体验 |
| [PROJECT_STATE](PROJECT_STATE.md) | 本单元批准/验证/发布边界；前置122证据及剩余技术依赖保留 |

- **结果边界：** 目标不是聊天框加立绘或只转头；她可从场景中走近屏幕边界，把脸贴在虚拟屏幕平面上，注视着用户说话。日常由有因果的状态/事件支撑而非随聊随编，普通活动不要求常驻LLM；多场景是长远目标，先小场景/少量活动完整闭环。真实用户事实/交流、虚拟事件和实际任务结果分开，离线推演不冒充当时真实后台执行，世界日志不绕开个人数据治理。
- **本轮验证：** 一次性Node内置模块文档检查与 `git diff --check` 通过；最终暂存态复核同样内容，不新增仓库脚本/测试报告。严格仅5个已批准Markdown路径，UTF-8/LF/尾换行/无尾空白/常规0644；289个本地链接（19个含片段）、6个显式锚点/137个不同目标有效。170个受选公开源/脚本/规范/报告/pins（含Agent规则）与父0545499字节/模式一致，PI-1.22报告32输入SHA-256匹配。Master完整PI阶段章节/架构8个全局阶段行、10个M原行、G01–G07原行、2个迁入来源段及PROJECT_STATE旧122和更早证据正文保留；新增8个W仅未来未运行。初检将Master离线时段推演补为显式“离线推演”标签后通过；不是运行套件、性能、供应链或独立安全审计，旧suite均未重跑。实际一次性检查命令与发布回读保存在Draft说明，临时交付文件随后清理。
- **未运行/未实现：** M01–M10和新增W01–W08均为未来体验验收，全部未运行，不计入现有方法/对照。本次不改API/SQL/旧报告/pins，不实现应用/世界调度/渲染/桌面或壁纸集成，不制作角色资产、选择引擎/供应商、安装软件或新增测试报告；不读取真实数据/私有检查点/用户设备，不调用摄像头/麦克风/模型/语音/云，不创建资源/费用或部署。主动分享、安静时段、靠近距离、暂停/隐藏/停止都是待实现的用户控制要求。
- **发布边界：** 仅在固定分支独立提交/推送并更新原Draft #6，不转Ready/合并/推main，不改PR #4/#5、不主动触发Actions或部署。本文件不预写自己的提交SHA；精确提交及远端状态以Git/PR回读为准，前置发布锚点0545499保留。
- **之后的依赖：** 文档补充不启动伙伴开发，也不执行下一技术Plan；后续仍先有界只读Plan原本地会话/进程丢失后的跨实例不可服务门禁、原目标权威当前头/连续性，任何新Act另行批准。云端/数据/阶段门禁不变。

## PI-1.22 存活窗口内未知结算再观测 / 隔离资源安全退役交付（0545499，前置）

| 产物 | 实际能力与边界 |
|---|---|
| [契约/边界](contracts/postgres/settlement-observation/README.md) / [identity](contracts/postgres/settlement-observation/identity.sql) / [local](contracts/postgres/settlement-observation/local.sql) / [control](contracts/postgres/settlement-observation/control.sql) | 新目标live session stamp、同一本地proof/Owner与精确原xid状态/保护admission/当前头的私有只读观察；不增加历史或持久隔离表 |
| [监督器](contracts/postgres/settlement-observation/supervisor.mjs) / [fixture](contracts/postgres/settlement-observation/fixtures.mjs) / [测试](contracts/postgres/settlement-observation/test.mjs) | 自有新PI121实例、单in-flight、最多原两连接＋一观测；观测实际结算后再核原本地事务，有序退役但不复活；S01–S36新临时双PG |
| [runner](scripts/verify_pi122.mjs) / [报告](docs/verification/pi122-validation.json) | 首次正式36/36＋30单列对照；16语法模块/32输入及副本/21manifest/266依赖JS与JSON/3native与Node executable前后匹配，清理完成 |

- **原捕获与实际证据：** 普通pairing复用冻结121；原本地已提交完整22字段终态/17字段原绑定、双侧system_identifier/server_started/database_oid/backend_pid/xid8/login在确切事务内捕获。新观察只来自该实例自己的未知结算，reobserve不收参数、不导入JSON/旧句柄，不从live fence升级许可；缺原完整捕获不能退役。新观察既验自己的当前admission/授权，也精确核原保护backend+xid+login+Owner/Actor、原预留/连续历史/当前头与SQL/Node证明。
- **不能混淆的结算：** S07原控制真持锁则新观察实际等；S08真实savepoint回退释放Owner、原顶层xid仍in progress，空闲锁不够。S03实际COMMIT后丢ACK仍是提交；S04真实aborted COMMIT与本地提交效果/控制pending分开，S05重复确认事务回滚不抹原终态；S33显式harness提交未发确认的空事务只报告COMMITTED事务＋PENDING预留。原pending/key/seq/epoch不改，不清行腾槽或重执行。
- **退役与未知：** S09观测函数返回后双侧维护仍等真正观测COMMIT；S10观测COMMIT/ROLLBACK未知也保留且不多分配，后续先结算那条观测再重读，不沿用旧快照。S11真实aborted观测COMMIT返回ROLLBACK不报退役。观测结算后再次比同一原本地proof/stamp，实际本地ROLLBACK与连接关闭都可观察后才retired；关闭/本地ACK未知不虚报完成，原执行实例始终封闭。
- **窗口丢失不是恢复：** S12实际结束本地backend后维护确实能继续，监督器拒绝再观察/重连；S13同PID新绑定xid也拒绝，S25观测后本地stamp变更不退役。S30只在本地仍存活窗口内以PG精确状态识别原控制backend终止的真实回滚，不是进程崩溃恢复。没有持久隔离/跨实例Owner不可服务门禁/启动监督，不能声称会话丢失后旧锁仍在。
- **最小权限与尝试计数：** observer/reader非登录/非Owner/无superuser或BYPASSRLS，无效果/确认/新预留/关闭/fence权限；新pairer单独继承旧私有pairing，API无新schema/入口/角色。固定search_path/撤PUBLIC EXECUTE，原表FORCE RLS不改。请求前安装fixture-only非事务sequences，观察路径零效果INSERT/零journal及控制历史DML尝试；S35另以真实回滚确认仍增长/guard报ERR_ASSERTION证明计数器没有被回滚抹去，不把自检当生产观察确认。
- **正式命令：** `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi122.mjs --report docs/verification/pi122-validation.json` exit0；报告观测UTC **2026-11-18T22:08:56.097Z–22:14:26.827Z**，非root Linux x64/Nodev22.22.3/双方PG17.11(170011)、system identifier不同、TCP空、fsync/synchronous_commit on。30＝4实际Node发现/错误计数/失败/skip＋1重复literal＋25临时新源码破坏（13SQL/12JS）；每个完整发现36、exit1、指定S实际ERR_ASSERTION。依报告失败数12/1/1/1/1/1/1/2/1/1/1/1/1/2/1/3/1/19/1/1/2/1/1/1/1，联合冗余破坏明确命名，不用bootstrap/其他错误充数，不与方法内情况/旧套件/M计量相加。
- **开发失败如实保留：** 3/3→20/34→定向5/6→33/34→定向3/3→首次正式36/36。per-call DROP TRIGGER被保留读事务relation锁阻塞/57014并留下同名计数器导致42P07，改为请求前安装/相对计数/随集群清理；多命令带参/无context的假重置夹具改为正确单命令/显式特权corruption；superuser session_login可SET ROLE的错误测试改验实际membership/权限/API拒绝，未扩大grants。新Guard跨冻结121被映射UNAVAILABLE，wrapper在旧真实finally后保留自身固定诊断，不改旧类或SQL，无删测/降断言。
- **权威前提与排除：** 固定connector/合成issuer/桥接/管理员/函数Owner仍为TCB；live server stamp/精确xid状态不提供独立当前头/防整体回退或不同恢复权限域，不修复冻结Q39/Q40。无真实Auth/业务/完整no-op/来源/用户控制/密钥连续性、generation/取消/恢复/备份迁移/HTTP或伙伴实现。内部retired仅资源/观测摘要，authorization_granted=false，无原key/ID/digest/xid/receipt/效果引用或异常文本；不是发布/客户端收到/当前头永不变化保证。
- 32输入不覆盖全部文档/仓库；0700副本/环境白名单/90秒/4×1024²字符/进程组及哈希是有限测试保护，非hermetic/OS沙箱/生产硬资源或供应链/安全审计。driver投影/ACK丢弃/command-before为受控故障，无自然网络/状态截断/重启/WAL/备份恢复或性能证据；旧suite未重跑。无真实记忆/私有检查点/聊天/设备/模型/云/公共端口/资源/费用/Actions/Ready/合并/部署/同步，整个PI-1/G03/G07/P-03/R未验收、M01–M10未运行。
- 增量静态复核17明确文本路径（9新增/8集成文档）、UTF-8/LF/尾换行/无尾空白/0644及有限凭据形状；9 Markdown的367本地链接/5锚点/145目标有效。97冻结contract文件、23旧脚本、29旧验证文件、7冻结规格同父ec1856c字节/模式；122/121/120/119/118/117/116/115/114/113/112/111/110/19/18/16各32/28/24/10/31/27/25/22/20/13/26/25/10/14/11/21输入哈希匹配，21manifest/266依赖/3native/Node新鲜重核一致。2设计来源前缀/10未运行M原行/其余6个G行保留；未发现本轮临时目录/PG进程或PG socket残留，既有服务未触碰。不是秘密/供应链/安全审计，未读取真实数据/私有检查点或重跑旧suite。
- **下一依赖：** 先有界只读Plan原本地会话/进程丢失后的跨实例不可服务门禁、原目标权威当前头/连续性的最小依赖；独立依据缺失就停止/隔离，不凭新stamp或旧快照恢复。再补缺注册/证明分支、完整代次/取消/恢复/不同恢复权限域及真实身份/业务/来源/密钥/用户控制；任何新Act仍须批准。

## PI-1.21 新控制终态历史 / 原终态精确配对确认交付（ec1856c，前置）

| 产物 | 实际能力与边界 |
|---|---|
| [契约/边界](contracts/postgres/terminal-confirmation/README.md) / [控制SQL](contracts/postgres/terminal-confirmation/control.sql) / [本地只读overlay](contracts/postgres/terminal-confirmation/local.sql) | 新独立profile/原预留/连续终态/heads与双侧当前许可；复用冻结120本地proof，加当前头/无后继pending核对，不改旧控制镜像 |
| [私有配对](contracts/postgres/terminal-confirmation/reconciler.mjs) / [fixture](contracts/postgres/terminal-confirmation/fixtures.mjs) / [测试](contracts/postgres/terminal-confirmation/test.mjs) | Q01–Q42，两个新自有PG/Unix socket；完整原绑定/独立Node digest、local Owner→control Owner并持至真实结算，无效果执行/新预留/关闭路径 |
| [runner](scripts/verify_pi121.mjs) / [报告](docs/verification/pi121-validation.json) | 正式42/42＋37单列对照；15语法模块、28输入/副本、21manifest、266依赖JS/JSON、3native与Node executable前后相同，自有资源清理完成 |

- **关键行为：** 原控制reserve、本地issue/注册及本地terminal各自先COMMIT，桥接实际从另一控制事务读原已提交预留；终态后另起私有proof事务重取Owner，不能假设旧行锁跨COMMIT存活。完整原tuple/key/generation/seq/reservation/原execution_epoch/previous digest始终精确；3连续终态为commit→严格fenced abort→commit、只有2效果，不删除pending行、不把原提交改称aborted、不复用原key/seq，8次全aborted仍耗尽尝试上界。
- **实际等待：** Q07–10 proof等本地执行/关闭真正COMMIT/ROLLBACK；Q11函数返回不等于控制COMMIT；Q12双侧维护、Q13合作撤权等控制实际结算期间本地Owner持续持有。Q14是实际COMMIT后显式丢ACK，不是自然断网或崩溃恢复；同原续核不重执行，后发ROLLBACK不撤销已提交控制结果。Q15/16/17分别COMMIT前driver故障、真实immediate/deferred SQL故障及真实aborted COMMIT返回ROLLBACK，均不报成功。
- **未知不假清理：** Q18真实控制事务未结算且driver COMMIT/ROLLBACK都不可观测时，保留两连接/本地Owner并封闭该实例；维护仍被真实阻塞，后续调用不再连接。harness清理必须先实际控制ROLLBACK，再实际本地ROLLBACK；这不是恢复API，不提供进程/会话丢失后的锁保证、生产监督/全局硬资源或可用性承诺。缺原注册/完整证明或权威当前头不明继续隔离，不凭timeout/absence/他称回滚腾槽。
- 控制五表ENABLE/FORCE RLS，双方新角色NOLOGIN/非表Owner/无superuser或BYPASSRLS，固定search_path/PUBLIC EXECUTE撤销。许可精确backend+xid+login+Owner+Actor，Owner-first等待后才读live epoch，当前Actor/credential/Grant/原scope均重查，独立epoch不自动升级原执行epoch。API无私有确认/证明/维护/旧效果入口；配对无效果DML/execute、补注册/关闭/新预留权限。reserve仅原17字段＋state，无效果/terminal digest/receipt/xid；内部成功authorization_granted=false，不发receipt/效果引用、不改API0.1/只读/HTTP/另外九操作。
- **正式命令：** `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi121.mjs --report docs/verification/pi121-validation.json` exit0；报告观测UTC **2026-11-18T21:09:31.882Z–21:19:18.629Z**，非root Linux x64/Nodev22.22.3/双方PG17.11(170011)、实际system identifier不同、TCP空、fsync/synchronous_commit on。开发2/2→25/28→39/40→40/40，再加强Q38/新增Q41–42定向3/3；夹具scope/角色/锁设置错误按实际修正，无扩大SQL权限、删测或降断言。
- 37＝4实际Node空发现/错误计数/失败断言/skip＋1重复literal库存＋32临时源码破坏（23SQL/9JS）；每个破坏完整发现42、exit1且指定Q实际ERR_ASSERTION，syntax/bootstrap/其他失败不能替代指定内容断言。失败方法数依报告为 **3/3/1/2/1/1/2/1/1/1/1/1/1/1/1/1/1/25/1/1/1/1/21/19/1/3/1/1/3/1/6/3**。首次正式正向42通过但第9项仅开放EXECUTE、schema仍阻断，runner在13已计对照后停止；改为明确schema＋EXECUTE联合破坏、24项定向指定断言通过后重新完整正式42＋37，不沿用失败轮通过标记。
- Q20用更宽合成当前Grant覆盖两个不同scope后仍要求精确原scope，Q28同时探测私有confirm/API reserve精确admission；Q31修复假hash/head仍比原绑定，Q38逐一比实际SQL/独立Node的21字段framing及单调fence，Q41真实deferred head COMMIT失败，Q42无效/不完整proof在DML前拒绝。非事务sequence证明回滚也不抹除的效果/journal/control尝试；方法内情况、32破坏/37对照、旧计数与M情景不相加。
- **局限反例：** Q39显式管理员重置全部假fixture后同key/seq仍能新预留/新效果，是缺外部当前性而非备份恢复通过；Q40特权私有caller可伪造hash合法peer结果被控制SQL接受，配对自身缺本地proof就不连接控制。控制SQL无法独立验另一PG COMMIT，合成桥接/许可/固定connector/函数Owner/合作策略写者仍为TCB；两个system identifier/target UUID/hash chain不是独立高水位、不同恢复权限域、生产Auth或远程证书。
- 仅新目标请求前安装，非现有库online cutover。0700副本/环境白名单/90秒与4×1024²字符/进程组及hash是有限测试保护，不是hermetic/OS沙箱/严格字节内存或供应链/安全审计；新文档不在28输入范围，不重跑未变旧suites。无真实记忆/私有检查点/对话/设备/模型/云/公共端口/费用/资源/HTTP/业务写入/Actions/Ready/合并/部署/同步，整个PI-1/G03/G07/P-03/R未验收、M01–M10未运行。
- 增量静态复核16明确文本路径（8新增/8集成文档）、UTF-8/LF/尾换行/无尾空白/0644及有限凭据形状；9 Markdown的347本地链接/5锚点/136目标有效。91冻结contract文件、22旧脚本、28旧验证文件、7冻结规格同父1faa9bd字节/模式；121/120/119/118/117/116/115/114/113/112/111/110/19/18/16各28/24/10/31/27/25/22/20/13/26/25/10/14/11/21输入哈希匹配，21manifest/266依赖/3native/Node新鲜重核一致。2设计来源前缀/10未运行M原行/其余6个G行保留；未发现本轮临时目录/PG进程或PG socket残留，既有服务未触碰。不是秘密/供应链/安全审计，未读取真实数据/私有检查点或重跑旧suite。
- **当时下一依赖：** 存活窗口内未知结算再观测/资源退役已由上方PI-1.22限定补充，不接管该旧实例或改其源码/报告。原本地会话/进程丢失、跨实例持久隔离、权威当前头/不同恢复域及缺原注册/证明仍未解决；不因后续组件通过追认完整恢复/业务许可。

## PI-1.20 本地 terminal journal / 原 intent 注册与严格关闭交付（1faa9bd，前置）

| 产物 | 实际能力与边界 |
|---|---|
| [契约/边界](contracts/postgres/outcome-journal/README.md) / [SQL](contracts/postgres/outcome-journal/journal.sql) | 新本地有界 profile/原保护 issue/已提交注册、Owner-first live fence、效果/键/提交终态原子、私有严格关闭/结算后证明；无控制确认或跨库清 pending |
| [fixture](contracts/postgres/outcome-journal/fixtures.mjs) / [测试](contracts/postgres/outcome-journal/test.mjs) | J01–J39，一个新自有 PG/Unix socket；无真实数据/生产 Auth/远程发行，最多8尝试仅实验边界 |
| [runner](scripts/verify_pi120.mjs) / [报告](docs/verification/pi120-validation.json) | 首轮正式39/39＋32单列对照；13语法模块、24输入/副本、21manifest、266依赖JS/JSON、3native与Node executable前后相同，清理完成 |

- **关键行为：** 原 issue 与注册必须各自先 COMMIT；同事务/缺注册、后继 fence 下补造旧注册均拒绝。新 live permit 不升级原 execution_epoch；原 intent 的原 tuple/key/seq/预留/目标/原 epoch 不变，关闭只增加 ABORTED_FENCED/closed_epoch/digest。seq 1提交/2关闭/3提交只有两效果；终止 key 不复用。
- 执行/注册先持 Owner 时维护等真实 COMMIT/ROLLBACK，原提交绝不改成 aborted；fence 自己回滚不生效。私有关闭须既存已提交原注册、完整原 issue/历史/效果键镜像和严格后继 live fence；timeout/absence/他称回滚/未知不够。关闭后另起私有 proof 事务重新取 Owner，等原终态真正结算，持锁至自身结算；不假设 SQL 行锁跨 COMMIT 保留。
- API 无表/issuer/binder/私有管理/角色或旧已安装效果入口；六表ENABLE/FORCE RLS，四非登录角色无 superuser/BYPASSRLS/表Owner，固定 search_path。维护无效果执行/DML 或新 issue/journal INSERT；当前 Actor/credential/Grant/原 scope 仍检查。私有函数Owner/管理员/合成发行与合作策略写者仍是TCB，不防任意恶意特权。注册/终态xid只是本地MVCC保护，不是远程证明；issues不是第二库。
- **正式命令：** `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi120.mjs --report docs/verification/pi120-validation.json` exit0，报告观测UTC **2026-11-18T19:47:56.052Z–19:52:30.065Z**；非root Linux x64/Node v22.22.3/PG17.11（170011）、TCP空、fsync/synchronous_commit on。开发2/2→36/36，定向J01/J37–J39 4/4，再首轮正式39/39；正式前加强J27/J29，无删测/降断言或虚构失败修复。
- 32＝4实际Node空发现/错误计数/失败断言/skip＋1重复literal库存＋27临时源码破坏。各完整发现39方法、exit1且指定J实际ERR_ASSERTION；失败方法数按报告为 **3/4/1/2/1/1/1/5/2/1/1/1/1/2/1/1/1/1/1/1/7/1/1/1/3/3/2**。需要同时去gate＋约束的对照明确具名；不是syntax/bootstrap失败充数，其他失败不替代指定断言。非事务sequence观察回滚也不抹去的效果/journal DML尝试；不与方法内子情况/旧计数/M情景相加。
- J28修复假hash/head/key后仍须匹配原issue；J36独立Node逐一比实际SQL的21字段framing；J37只持Owner尚未读fence也使维护等待，另一Owner独立。J35管理员显式重置全部假历史后仍可重执行同key，是缺外部当前性反例，不是备份/崩溃恢复通过。固定generation=1/最多8尝试不是完整代次或生产配额，apply/close摘要authorization_granted=false，不重发receipt/效果引用。
- 仅新目标请求前安装/撤权，不是现有库online cutover。保护规格/119模型只哈希复制，旧suites未重跑；0700/环境白名单/90秒/4×1024²字符/进程组及依赖指纹不是hermetic/OS沙箱、严格内存或供应链/安全审计。无真实记忆/私有检查点/对话/设备/模型/云/公共端口/费用/资源/HTTP/业务写入/Actions/Ready/合并/部署/同步；整个PI-1/G03/G07/P-03/R未验收，M01–M10未运行。
- 增量静态复核14文本路径（6新增/8集成文档）、UTF-8/LF/尾换行/无尾空白/0644及有限凭据形状；9 Markdown的328本地链接/5锚点/128目标有效。89旧代码/契约、27旧验证文件、7冻结规格同父114070c字节；120/119/118/117/116/115/114/113/112/111/110/19/18/16各24/10/31/27/25/22/20/13/26/25/10/14/11/21输入哈希仍匹配，Node hash相同；2设计来源前缀/10未运行M原行/其余6个G行保留。不是秘密/供应链/安全审计，未读取真实数据或重跑旧suite。
- **下一依赖：** 新控制侧terminal history/原终态精确确认与本地proof跨库配对，重取本地Owner并持至控制实际COMMIT/ROLLBACK；先有界只读Plan，不改旧镜像/删pending腾槽。完整代次/取消/恢复、独立当前性/不同恢复权限域、生产身份/业务/来源/用户控制/密钥连续性仍缺。

## PI-1.19 独立终态历史契约 / 离线模型交付（114070c）

| 产物 | 实际能力与边界 |
|---|---|
| [契约/边界](contracts/governance/outcome-history/README.md) / [模型](contracts/governance/outcome-history/model.mjs) | 新内部版本，连续 attempt_seq 独立于 effect_count；每实例最多 8 尝试、固定目标/历史/generation，无实际 SQL/取消 API |
| [fixture](contracts/governance/outcome-history/fixtures.mjs) / [测试](contracts/governance/outcome-history/test.mjs) | O01–O30 均离线；seq 1 提交/2 封闭终止/3 提交只有两效果，终态保留原 key，未知/缺证明不放行 |
| [runner](scripts/verify_pi119.mjs) / [报告](docs/verification/pi119-validation.json) | 首轮正式 30/30 + 25 单列对照，4 新模块语法/10 具名输入副本和 Node executable 前后指纹匹配；自有副本清理完成 |

- **关键行为：** 原控制预留绑定原执行 epoch 与完整 fingerprint/tuple/目标/连续前缀，原 intent 必须在执行前以原许可注册；后继 fence 不能补造缺失旧 intent。模型 execution 持 Owner 时维护 WAIT，COMMIT 后只能确认原提交，ROLLBACK 本身不发终止证明；严格后继 fence/原 intent/完整原前缀与排他结算满足时才抽象生成 ABORTED_FENCED。已有终态不重新执行，原 key/seq 不复用，另一 key 仅在原控制已结算后能继续。
- 本地终态 COMMIT 与控制确认是分开模型动作；关闭后重取本地 Owner 读原终态、持至控制 COMMIT/ROLLBACK，不能假设行锁跨越本地 COMMIT。控制返回句柄不等于 COMMIT；ROLLBACK/未知仍 pending，忽略已 COMMIT 返回值不撤销它；旧终态不能越过后来 pending。timeout/absence/他称回滚/未知 delivery 均 NO_SETTLEMENT_EVIDENCE，不改历史。
- **模型前提不是实现证据：** 原子动作/合作 Owner 锁/权威当前原目标与连续历史、当前 Auth/Grant/受保护 intent/epoch 发行及关闭证明均未由模型在现实实现。admission 只是可构造字段，WeakMap 仅本实例句柄身份，fixture 摘要是合成标签、非 HMAC；固定 ASCII 链不是 request JCS/签名/独立当前头。O22 两份旧 genesis/旧前缀、O24 双侧重贴 history_id 仍可结构/hash 一致，但 currentness_proven=false/authorization_granted=false。没有接现有发布 gate/取消 SQL 或真实证书，实际 PG 方法 0，双方整体回退缺口仍在。
- 正式命令 `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi119.mjs --report docs/verification/pi119-validation.json` exit 0；报告观测 UTC **2026-11-18T18:56:09.341Z–18:59:45.860Z**，非 root Linux x64/Node v22.22.3，fail/cancel/skip/todo 全 0。开发 30/30 后加强 O07“不可替换活动 execution”，再首轮正式通过；无删测/降断言或虚构失败修复。
- O29 只穷尽 `(24 排列×2 execution 决定×2 control 决定)²=9,216` 明定笛卡尔调度，最多两尝试/local epoch 1..3；不穷尽所有协议/线程/故障。跨调度注册 11,616 次，第二尝试阻断 6,816；25,410 接受步骤含 3,872 抽象 WAIT，21,054 拒绝均不改历史/计数；最终 625 ALIGNED/8,591 PENDING 均不授权，非唯一状态数/真实写入/成功率或伙伴体验。
- 25 = 4 实际 Node 空发现/错误计数/失败断言/skip + 1 重复 literal 库存 + 20 临时模型源码破坏。指定 O 实际 ERR_ASSERTION，各失败 **15/3/2/2/3/1/4/1/6/1/5/1/22/2/1/1/1/1/2/18** 方法，具体名称/要求见 README/报告；不与正式方法、9,216、旧实际 PG 计数或 M 情景相加。O29 在破坏下可遇首反例即停，after 不用额外 hook 失败掩盖它。
- 只复用 Node built-ins，无外部包/安装/lifecycle/数据库操作；6 规范/SQL 只哈希复制、不执行。0700 自有副本/环境白名单、90 秒/4×1024² 字符/进程组与前后指纹不是 hermetic/OS 沙箱、严格字节/内存或供应链/安全审计。新文档不在报告输入哈希范围，不重跑未变旧 suites。无真实数据/私有检查点/用户设备/模型/云/公共端口/费用/资源/HTTP/业务写入/部署；整个 PI-1/G03/G07/P-03/R 未验收、M01–M10 未运行，marker 子规则不扩成其他保留或真实持久化许可。
- 增量静态复核 14 文本路径（6 新增/8 集成文档）、UTF-8/LF/尾换行/无尾空白/0644；9 Markdown 的 313 本地链接/5 锚点/122 目标有效。85 旧代码/契约、26 旧验证文件与 7 冻结规格同父 753b6d3 字节；119/118/117/116/115/114/113/112/111/110/19/18/16 各 10/31/27/25/22/20/13/26/25/10/14/11/21 输入哈希匹配，2 设计来源前缀/10 未运行 M 原行/其他 G 行不变。有限凭据形状扫描不代替隐私/安全审计，真实数据/私有检查点未读取。
- **下一依赖：** 新临时合成目标中的新 terminal journal / 原 intent 注册与严格关闭实际存储前提，先验证真实权限/Owner 锁/旧入口撤权/COMMIT/ROLLBACK/不可复用原 key；不在线修改旧镜像，不以模型代替跨库取消/恢复。独立当前性/不同故障恢复权限域、真实身份/业务/来源/用户控制/密钥连续性仍缺。

## PI-1.18 控制侧屏障 / 已提交 pending 证明式对账交付（753b6d3）

| 产物 | 实际能力与边界 |
|---|---|
| [行为/限制说明](contracts/postgres/reconciliation/README.md) / [控制 SQL](contracts/postgres/reconciliation/control.sql) / [本地 SQL](contracts/postgres/reconciliation/local.sql) | 控制 Owner-first admission/fence / 私有已有提交证明；新临时目标、原 generation/历史不改，不清缺证明/回滚/未知 pending |
| [reconciler](contracts/postgres/reconciliation/reconciler.mjs) / [fixture](contracts/postgres/reconciliation/fixtures.mjs) / [测试](contracts/postgres/reconciliation/test.mjs) | R01–R39 真正双 PG/锁/结算，只读原证明与独立 digest 后精确确认原 reservation，本地 Owner 持至控制 COMMIT；无效果或新预留路径 |
| [runner](scripts/verify_pi118.mjs) / [报告](docs/verification/pi118-validation.json) | 正式 39/39、35 单列对照；17 语法模块、31 输入/副本、21 manifest、266 依赖 JS/JSON、3 native 前后相同，自有集群/socket/副本清理完成 |

- **具体行为：** 控制侧维护先 COMMIT，旧许可 reserve/confirm/live-head 均拒绝，非事务 sequence 检查零控制 DML 尝试；旧控制事务先持 Owner 则维护必须等实际 COMMIT/ROLLBACK，保留其已提交 pending/确认。锁前缓存 fence、漏入口 gate/旧 EXECUTE、自动升级旧宿主均由实际反例捕获；R39 单独观察只持 Owner/尚未读 fence 的维护等待，不用另一把 fence 锁冒充 Owner 顺序。
- 已提交分支：私有 proof reader 在本地 Owner 下核对当前独立 context/admission/Actor/credential/Grant/key、原完整 fingerprint/scope/generation/seq/reservation、effects/used-key/绑定/头与 SQL digest；Node 独立重算后才连接控制。控制侧同样当前验权与精确检查原 attempt/当前头，再 confirm/实际 COMMIT；本地 Owner 一直保留，R22/R23 观察维护/合作撤权被阻塞。角色无任何效果 entry EXECUTE 或 effects/keys/bindings DML，reconciler 无 reserve/effect 调用；缺证明连准备回滚的效果 INSERT 也不尝试。
- 原本地函数返回但未 COMMIT 时私有读取仍等待；原 COMMIT 后核对同一效果，实际 ROLLBACK 后 INTEGRITY_ERROR、原 pending 保留/另一 key BUSY。confirmed-but-missing-local、错原 reservation/完整摘要/当前头、缺当前 fence、控制假历史丢失都隔离，不补造原预留/效果/正文；没有 cancellation/TTL 清理。过期 marker 可作现行私有授权下治理确认，但成功只含 reconciled/contract/outcome/authorization_granted=false，不重新发效果引用/receipt/权限；普通协调同键仍 EXPIRED，原期限不改。
- 两侧 epoch 各自维护/显式捕获，不是原子 cutover、原 deployment generation 或独立当前性；固定 generation=1/全历史镜像不改。仅新目标请求前安装 overlay/撤销 API 三个旧控制入口，不能追溯保护任意 unfenced binary 或旧库 online 切换。控制 SQL 仍接受可信宿主 digest，不能独立核实另一 PG；新路径有可审查的只读证明/独立 digest，但宿主/connector/合成管理员/维护函数 Owner/发行仍为 TCB，非生产 Auth/session/远程提交签名或恶意特权隔离。
- 正式命令 `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi118.mjs --report docs/verification/pi118-validation.json` 退出 0；UTC **2026-11-18T17:55:35.184Z–18:03:27.588Z**，Arena 非 root Linux x64/Node v22.22.3，两侧 PG17.11/170011、TCP 空、fsync/synchronous_commit on。R01–R39 39/39，fail/cancel/skip/todo 均 0。开发先 4/4、19/19、38/38，通过后补 R39/加强 R34/R36，再首轮正式 39/39 + 35；没有失败修复、删测或放宽断言的虚构记录。
- 35 单列对照 = 4 实际 Node 空发现/错误计数/失败断言/skip + 1 重复 literal 库存 + 30 disposable 新源码破坏（23 SQL/7 JS），各起两个 PG/完整 39 方法，指定 R 实际 ERR_ASSERTION。控制 epoch/缺许可/backend/xid/login/OwnerActor/旧入口/gate锁/锁前缓存/维护锁/expected/RLS/单调、私有本地 epoch/缺许可/锁/used-key/效果存在/SQL digest、原 inspection 绑定、漏 confirm/控制 COMMIT/忽略 aborted command/独立 Node digest/提前释放本地锁/两个宿主自动升级/漏 confirm/live-head/inspection gate，依次失败 **7/3/1/2/1/1/1/1/2/1/2/2/1/1/1/3/1/1/1/1/11/10/1/1/4/2/3/1/1/2** 方法。不与正式方法、旧套件或 M 情景相加。
- R29 的 10 driver before/after 故障与 R30 的 6 行投影是受控边界，不是自然断网；commit_after 确实已提交，随后 ROLLBACK 不撤销它。R31 是实际 deferred control COMMIT fault；R32 故意 22012 后真实返回 ROLLBACK。R25/R33/R38 是管理员假元数据 TRUNCATE，R26 明示管理员 session_replication_role 绕约束制造破损证明，不是普通客户端能力/备份恢复/线上命令许可。未知结果固定失败、同原请求/预留续核。
- 两个新进程仍同主机，非独立权限/故障/恢复域；原双方假历史一起回退的外部锚点缺口不解决。31 具名输入哈希不覆盖全部文档/整个仓库，266 文件含未执行测试/配置；0700 副本/环境白名单/90 秒/4 MiB/进程组不是 hermetic/OS 沙箱、生产硬资源或供应链/独立安全审计。复用两套 package/lock/原 21 包，零安装/lifecycle/旧源/SQL/报告/pins 改动，不重跑未变旧 suites。
- 增量静态核对 16 文本路径（8 新增/8 必要文档）、UTF-8/LF/尾换行/无行尾空白/0644；9 Markdown 的 298 本地链接/5 锚点/116 不同目标有效。79 旧 contracts/scripts .mjs/.sql/.json/.jsonl、25 旧验证文件和 7 冻结规格同父 3a5b6d4 字节；PI-1.18/1.17/1.16/1.15/1.14/1.13/1.12/1.11/1.10/1.9/1.8/1.6 的 31/27/25/22/20/13/26/25/10/14/11/21 输入哈希匹配，2 原文来源/10 未运行 M 原行/G01–G08 保留。一次性链接检查初版只识别显式 id、误报既有合法 GFM 标题锚点；按原标题 slug 核对后通过，不改目标或删引用，正式 runner 不受影响。有限凭据形状检查不是秘密或安全审计。
- **仍缺与下一步：** 先只读收敛缺证明/已回滚/未知 pending 的安全结算与连续历史模型，不凭 timeout/旧快照 absence 腾槽或改冻结历史；再补完整 generation/取消/恢复、不同恢复/权限/故障域及独立当前头防回退，衔接真实身份/生产 issuer/业务 expected_version/完整 no-op/Source/Evidence/删除与用户控制/密钥连续性。无真实记忆/私有检查点/用户设备/模型/云/HTTP/知识写入/公共端口/费用/资源/部署；整个 PI-1/G03/G07/P-03/R 未通过，M01–M10 未运行，最小 marker 子规则不批准其他期限/真实存储。

## PI-1.17 本地执行许可 epoch/fence 前置交付（3a5b6d4）

| 产物 | 实际能力与边界 |
|---|---|
| [行为/限制说明](contracts/postgres/fencing/README.md) / [新 SQL](contracts/postgres/fencing/fence.sql) | protected admission / Owner-first live fence / 条件单调递增；只限新临时目标，不改旧 deployment generation/镜像，不清 pending |
| [显式 adapter/fixture](contracts/postgres/fencing/fixtures.mjs) / [测试](contracts/postgres/fencing/test.mjs) | E01–E34 真正多连接锁、双方结算/定点 backend 终止、非事务效果尝试计数；合成管理员不是 Auth/生产发行者 |
| [runner](scripts/verify_pi117.mjs) / [报告](docs/verification/pi117-validation.json) | 正式 34/34、20 单列对照；15 语法模块、27 输入/副本、21 manifest、266 依赖 JS/JSON、3 native 指纹相同，自有集群/副本已清理 |

- **具体行为：** 维护先 COMMIT 则旧许可拿 Owner 锁后读到新 fence，在效果 INSERT 尝试前固定拒绝；测试专用非事务 sequence 不因 ROLLBACK 抹掉尝试，反例证明“先写再查、最后回滚”不合格。E13 还让旧语句开始时 fence 仍为 1/等待 Owner，维护随后提交 2，证明不能在锁前缓存旧值；不是单纯比较编号。
- 旧事务先获锁，函数返回后维护仍须等真正 COMMIT/ROLLBACK；已提交效果/已用键/原 reservation 绑定保留，不能谎称被取消。维护自身回滚/实际 deferred COMMIT 失败则 fence 不推进；定点 backend 终止先实际回滚才释放维护。原 pending 全程不清，新许可仅同键继续原对账，不自行换键或重执行已提交结果；确认后旧许可仍需最终新 gate，正在持锁的最终配对检查会阻塞维护。
- admission 绑定 backend PID+xid8+session login+Owner/Actor；API 无表/管理/绑定/角色/旧入口权限，GUC/JSON 不发行或升级许可。许可由可信宿主构造时显式捕获，不能自动读 live fence 升级旧宿主；当前 Grant/credential/scope/过期/confirmed-but-missing-local 零 INSERT 尝试仍保留。普通调用实际用 API 登录；错误字段移植是管理员受控反例，不代表普通客户端能改许可。
- 新 overlay 在任何请求前安装/撤销 API 原 unfenced 入口 EXECUTE，adapter 显式路由；不是任意历史 unfenced binary/正在运行旧库的 online cutover。两表 ENABLE/FORCE RLS；gate/maintenance 非登录、非表 Owner、无 superuser/BYPASSRLS，固定 search_path，API 不获 maintenance membership。私有 maintenance 函数 Owner 自身 DML / 合成 binder / 管理员仍在 TCB，无生产 enrollment、维护身份或授权实现。
- 正常维护仅同 Owner/expected 精确匹配后 +1，拒绝重置/同值/跳值/换 Owner/DELETE/溢出；两个条件调用只能一个转移成功。另一个 Owner 不被全局串行化。SQL 仅 READ COMMITTED/非 read-only；锁覆盖调用事务真实结算，不覆盖最终网络送达/撤权，无法撤回已发字节。admission epoch 不等于 deployment generation / policy_epoch / 业务版本，PI-1.15/16 固定 generation 与连续历史不动。
- 正式命令 `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi117.mjs --report docs/verification/pi117-validation.json` 退出 0；runner UTC **2026-11-18T16:51:35.919Z–16:53:47.700Z**。Arena 非 root Linux x64 / Node v22.22.3，两侧实际 PG 17.11/170011、TCP 空、fsync/synchronous_commit on；34/34、fail/cancel/skip/todo 全 0。同主机不是独立恢复/权限/故障域。
- **真实失败记录：** 首轮 4/4，扩展 16/16、34/34；正式前加强旧入口/backend/单调反例。第一次 runner 正式 34/34，但第二破坏中的 E06 清理先 DROP 触发器、尚未结算事务的 relation 锁导致实际 `57014` 超时，runner 拒绝把非断言错误计通过；临时副本定向 E04/E06 复现为 ERR_ASSERTION/57014。修正 E06 断言失败也先 ROLLBACK 再清理，补 runner 最小定位；随后完整正式 34/34 + 20 通过，没有降低断言/删测/拿 bootstrap 或清理失败充数。新 gate SQL 初次及最终均通过，不把测试清理故障包装成 SQL 安全漏洞红→绿。
- 20 单列对照 = 4 实际 Node 发现/计数/断言失败/skip + 1 重复 literal 库存 + 15 disposable 新源码破坏各起两 PG/完整 34 方法。忽略 epoch/缺许可、去 backend/xid/login/Owner+Actor 绑定、保留旧入口/去 gate Owner 锁、锁前缓存/效果后查、去维护 Owner 锁/expected、关 RLS/去单调、自动升级宿主，分别失败 **10/5/1/1/1/1/1/1/2/8/1/2/3/1/7** 方法；指定 E 方法实际 ERR_ASSERTION。对照/方法内子情况不与正式方法或 M 情景相加。
- E28/E32 是管理员显式制造缺 fence/本地证明逻辑损失，E30 是新假边界初始化，不是备份恢复或上线重置命令；有界 fixture 仍可 TRUNCATE/重建全部假历史，本地 fence 不提供外部防回退锚点。复用两套 package/lock/原 21 包，无安装/lifecycle/原代码/SQL/旧报告/pins 修改，不重跑未变旧 suites。白名单副本/环境、0700 自有目录/socket、90 秒/4 MiB 子进程/进程组不是 hermetic/OS 沙箱；依赖指纹不是覆盖率/native/供应链或独立安全审计。
- 增量静态核对 14 文本路径（6 新增/8 必要文档）、UTF-8/LF/尾换行/无行尾空白/0644 通过；9 Markdown 的 280 本地链接/5 锚点/108 不同目标有效。24 旧验证文件、原 contracts/scripts 的 75 个 .mjs/.sql/.json/.jsonl 与 7 冻结规格同父 2649f67 字节；PI-1.17/1.16/1.15/1.14/1.13/1.12/1.11/1.10/1.9/1.8/1.6 的 27/25/22/20/13/26/25/10/14/11/21 项输入哈希匹配。2 原文来源/10 未运行 M 原行/G01–G08 保留；有限公开内容/凭据形状审阅不是秘密或安全审计。
- **仍缺：** 受控 pending 结算/完整代次与取消/恢复、控制侧旧执行者屏障、真正不同恢复/权限/故障域及外部当前头锚点，真实身份/session/生产 admission 发行、业务 expected_version/完整 no-op/来源/Evidence/删除屏障/用户控制、密钥连续性/加密/备份。没有真实记忆/私有检查点/用户设备/云/模型/HTTP/知识写入/公共端口/费用/资源/部署；整个 PI-1/G03/P-03/R 不通过，M01–M10 未运行，最小 marker 子规则不批准其他期限或真实存储。

## PI-1.16 两存储无正文效果协调前置交付（2649f67）

| 产物 | 实际能力与边界 |
|---|---|
| [行为/限制说明](contracts/postgres/coordination/README.md) / [协调器](contracts/postgres/coordination/coordinator.mjs) | 严格 raw 指纹→控制预留 COMMIT→本地绑定效果 COMMIT→确认 COMMIT→确认后本地重核/Owner 锁内 live-head gate；仅原型最小 metadata、authorization_granted=false |
| [本地 SQL](contracts/postgres/coordination/local.sql) / [fixture](contracts/postgres/coordination/fixtures.mjs) / [测试](contracts/postgres/coordination/test.mjs) | 两个新临时 PG/Unix socket，同主机非独立恢复域；T01–T34 实际锁/事务/故障与受控 driver 反例分开，固定目标/代次/密钥、无知识写入 |
| [runner](scripts/verify_pi116.mjs) / [报告](docs/verification/pi116-validation.json) | 正式 34/34、17 单列对照；14 语法模块、25 输入/副本、21 manifest、266 依赖分发文件、3 native 指纹相同，临时两集群/副本已清理 |

- **具体行为：** 同键/同完整 raw 摘要关联原 reservation/seq/效果，换 request_id/对象顺序不重执行，异摘要 CONFLICT 且零本地租约，未决时另 key BUSY；无身份/原始错误/该内部探针不支持的其余九标签不租数据库（不是 HTTP 开放集合变化）。新本地 effects/used-key/预留/最小结果 digest/头同事务，独立 Node/SQL 摘要比较实际结果后才确认。旧 receipt 在最新头已推进后仍按当前头 gate，不把旧 confirmed 记录当发布许可；到期 EXPIRED/无引用，不忘已用键。
- 已确认而本地证明丢失必须 require_existing，**连准备回滚的新效果 INSERT 都不尝试**；T23/T34 用测试专用非事务回退 sequence 检查零尝试，不只比较最终行数。已有 key 无绑定或新 reservation 不同也隔离；不自行修复/补写丢失正文。不确定 COMMIT 结果返回固定失败、仅同键续查，不能把随后 ROLLBACK 当已经撤销已提交效果。
- 确认后重核数据侧当前假身份/Grant/原 scope/结果，持本地 Owner 锁做控制侧当前 Grant/live-head gate；T33 实际观察合作本地策略写者被锁阻塞。局部逻辑顺序点不是最终网络接收/撤权原子性，已发字节不能召回、无 acknowledgment；任意管理员/旁路写者、真实跨侧权限同步/身份仍在 TCB/缺口内。
- 数据侧 binding/头 ENABLE/FORCE RLS，非登录/非 Owner/no bypass executor 按 Owner+Actor 读，私有 checker 仅读本 Owner 无正文元数据做连续 seq/代次/绑定/独立结果 digest/最新头镜像；API 无直表/DDL/TRUNCATE/角色/旧无绑定入口。版本化 ASCII 行分隔最小结果 SHA 不等于 RFC 8785 请求摘要、加密、签名或对恶意宿主的证明；可信新 connector 必须已 BEGIN/独立绑定事务，真实 Auth/session/请求→scope resolver 尚无实现。
- **真实修复：** 首个 2 方法在 bootstrap 因新 SQL IF/CASE 缺括号实际 42601/0 通过（正文未执行），定向诊断修复后 2/2；扩展 32/32。复审加强 T21 实际定向 0/1：确认后本地 Grant 撤销却 coordinated:true，预期 FORBIDDEN；补确认后数据重核/锁内配对 gate 后定向 1/1，新增 T33/T34 后 34/34。T14/T27 随后补驱动/镜像反例子情况，正式 runner 覆盖；未删测、接受成功或虚构红→绿。
- 正式命令 `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi116.mjs --report docs/verification/pi116-validation.json` 退出 0；runner UTC **2026-11-18T06:22:04.025Z–06:24:46.534Z**。Arena 非 root Linux x64 / Node v22.22.3；两侧实际 PG 17.11/170011，system identifier 不同、TCP 空、fsync/synchronous_commit on，T01–T34 34/34、fail/cancel/skip/todo 全 0。两进程不是独立物理/权限/恢复域。
- 17 对照单列：4 个实际 Node 空发现/错误计数/断言失败/skip 探针，1 重复 literal 库存，12 disposable 新 JS/SQL 破坏各起两 PG/完整 34 方法。漏确认/最终 gate/退回控制单侧 gate/不 COMMIT/提前确认/已确认重试允许新执行/最终允许新执行/漏独立 digest/RLS/绑定 digest 镜像/头镜像/忽略 live false，分别失败 **27/5/3/30/7/1/2/1/1/1/1/1** 方法；指定 T 方法实际 ERR_ASSERTION，不拿 bootstrap 错误充数。
- T10–T15 的 13 驱动边界异常/5 行投影只是方法内子情况，不加到 34/17。before 点明确未发目标 SQL/COMMIT，after 点为实际 PG 结果后抛异常（commit_after 真已提交）；不是自然断网/丢包。另有真实 deferred COMMIT 错误、backend 定点终止/锁等待。控制端不可达/新 pending 不可用缓存成功，错误无私有异常片段/正文/key/correlation，知识/epoch 不改。
- **边界实证：** 只失本地证明而控制 confirmed 仍在时隔离且零尝试；只失控制假历史而本地绑定仍在时拒绝重绑；T26 两边假历史都由测试管理员重置到旧 genesis 后同 raw key 又能产生新效果，明确缺少外部恢复锚点/防整体回退依据，不是备份恢复测试或安全恢复通过。固定代次不解决旧执行者/failover，不能据此开放真实写入。
- 复用原两套 PG/pg/Ajv/formats package/lock/21 开发包，无安装/lifecycle/旧源/SQL/报告/lock 变化，不重跑未变旧 suites。266 分发文件含未执行测试/配置，哈希不是覆盖率/native/依赖安全审计；自有 0700 目录/socket、白名单副本/环境、90 秒/4 MiB 子进程/进程组不是 hermetic/OS 沙箱或生产硬资源治理。Owner 全历史镜像扫描未作性能/压缩/保留承诺。
- 增量静态核对 15 文本路径（7 新增/8 必要文档），UTF-8/LF/尾换行/无行尾空白/0644 通过；9 Markdown 的 265 本地链接/5 锚点/102 不同目标有效。23 旧验证文件、原 contracts/scripts 的 70 个 .mjs/.sql/.json/.jsonl 与 7 冻结规格均与父 b3f9803 字节相同；PI-1.16/1.15/1.14/1.13/1.12/1.11/1.10/1.9/1.8/1.6 的 25/22/20/13/26/25/10/14/11/21 项输入哈希匹配。2 原文来源、10 未运行 M 情景原行及 G01–G08 保留；有限公开内容/凭据形状审阅不是秘密或安全审计。
- **仍缺：** 受控切代/旧执行者 fencing/pending 取消/解决与恢复、真正不同恢复/权限/故障域和当前头防回退依据，密钥材料/跨版本连续性、真实身份/session/scope 解析/来源/Evidence/删除屏障/敏感过滤/业务 expected_version/完整 no-op/用户控制/加密/备份/HTTP/客户端。没有公共/TCP 端口、云/模型/真实记忆/私有检查点/用户设备访问、新费用/资源/部署；整个 PI-1/P-03/G03/R 未通过，M01–M10 未运行，marker 子规则不扩成其他期限/数据许可。

## PI-1.15 持久 pending/控制头存储前置交付（b3f9803）

| 产物 | 实际能力与边界 |
|---|---|
| [行为/限制说明](contracts/postgres/governance/README.md) / [SQL](contracts/postgres/governance/control.sql) | 单 Owner durable pending、control_seq、原预留绑定/精确确认与 live-head 无未决检查；无正文元数据/独立 executor 与 checker/RLS/延迟镜像约束，不是第二份记忆库或完整 P-03 |
| [fixture](contracts/postgres/governance/fixtures.mjs) / [测试](contracts/postgres/governance/test.mjs) | C01–C42；真实 API 登录/多连接锁、rollback/语句/COMMIT 故障与定点 backend 终止，明确假身份/固定代次/任意确认摘要/整份状态丢失缺口 |
| [runner](scripts/verify_pi115.mjs) / [报告](docs/verification/pi115-validation.json) | 正式 42/42、17 单列对照；12 语法模块、22 输入/副本、21 manifest、266 依赖分发文件、3 native 指纹相同，临时集群/副本已清理 |

- **行为：** 已 COMMIT pending 跨连接保留，同键同完整摘要关联原 reservation/seq，异摘要只 CONFLICT/无引用；同 Owner 另 key/Actor/operation 在 pending 时 BUSY/无引用，其他 Owner 独立 slot。精确确认同步推进 attempt/头，重复相同确认不递增，不同确认摘要 INTEGRITY_ERROR。control_seq 不是 API policy_version/知识版本，不改知识/epoch。
- `matches_head` 必须固定代次/seq/digest 与当前此 PG 头相同且 last_seq=confirmed_seq，未知/未决/旧头不匹配。旧 confirmed 记录在另一个 pending 时仍可作为受保护历史最小元数据查询，但不能通过 live-head 检查；不是发放长期发布许可。SQL 返回依然在调用方事务内，须 COMMIT；没有跨最终发送/撤权原子性或独立恢复域当前性证明。
- 每 Owner 真实 partial UNIQUE 限一个 pending，Owner/seq 与 reservation 唯一；完整 key tuple、Actor/scope FK、状态/摘要 CHECK。两张表 ENABLE/FORCE RLS，API 无直表/DDL/TRUNCATE、私有函数/角色/旧效果入口；nonlogin 非 Owner executor 按 Owner+Actor 读 attempts，私有 checker 仅为 Owner-wide 无正文镜像检查读本 Owner 全部控制元数据，无知识读取/客户端接口。deferred trigger 在 COMMIT 检验连续 seq/计数、末尾 pending/固定代次和最新确认摘要；不能只改头跳序号或让两侧分叉。
- 当前 fixture Owner/Actor/epoch/完整 Grant/原 scope/用途/目的地在结果之前核对；READ COMMITTED/非 read-only，Owner→head→attempt 锁，C42 实际观察合作策略写者先锁后撤权提交，等待预留拒绝。不是 Auth/session、任意管理员/不合作写者隔离或业务删除屏障。无自动 pending TTL、取消/切代/恢复/清理 API；真实短等待不腾槽，无法确认继续保留未决，不以 timeout 或旧库“无行”自解锁。
- **缺口实证：** C40 任意合法 hex caller commit_digest 可确认，知识/PI-1.14 效果仍为零，证明没有本地提交核实或两存储协调。C41 仅在 owned 假库由测试管理员清空两张新控制表/重建旧 genesis，旧 seq 不匹配但旧 genesis 又 true、同键又可预留，证明没有外部恢复锚点/整库防回退能力；不是备份还原实现或安全恢复通过，严禁生产照做。固定 generation 只匹配标签，不是切代/旧执行者 fencing。必须补实际协调/可信本地结果绑定/代次与真正独立恢复/当前性后才能研究对外写入。
- 正式命令 `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi115.mjs --report docs/verification/pi115-validation.json` 退出 0；runner UTC **2026-11-18T05:48:36.863Z–05:49:44.899Z**。Arena 非 root Linux x64 / Node v22.22.3 / PG 17.11/170011、TCP 空、fsync/synchronous_commit on；C01–C42 42/42、fail/cancel/skip/todo 全 0。初次 40/40，增加 C41/C42 后正式 runner 42/42；过广的假管理员 UPDATE 在首次运行前已复审限 Owner，没有虚构先失败/删测。
- 17 对照单列：4 个实际 Node 发现/失败/skip 探针、1 重复 literal 库存、12 disposable SQL 破坏各自新 PG/完整 42 方法。忽略 live pending/头 digest/代次/预留请求冲突、pending 错标 confirmed、漏确认绑定/已确认摘要冲突/序号镜像/摘要镜像/RLS/现行 Grant/Owner-first 锁，分别失败 **9/1/1/1/5/2/2/1/1/2/3/1** 方法；指定 C 方法实际 ERR_ASSERTION，不拿 bootstrap 错误充数，不与正式方法或 M 情景相加。
- 复用原两套 PG/pg/Ajv/formats package/lock/21 开发包，无安装/lifecycle/旧源/SQL/报告/lock 改动，不重跑未变旧 suites。266 文件含未执行测试/配置，哈希不是覆盖率/native/依赖安全审计；0700 自有目录/socket、白名单副本/环境、90 秒/4 MiB 子进程与进程组保护不是 hermetic/OS 沙箱。全部假历史镜像检查按 Owner 扫描，未做大历史性能/压缩或保留策略；未批准其他窗口/真实数据/独立设施/资源。raw PG 错误可带 ID/digest，未实现客户端 wire formatter。
- 增量静态核对 14 文本路径（6 新增/8 必要文档），UTF-8/LF/尾换行/无行尾空白/0644 通过；9 Markdown 的 248 本地链接/5 锚点/95 不同目标有效。22 旧验证文件、原 contracts/scripts 的 66 个 .mjs/.sql/.json/.jsonl 与 7 冻结规格均与父 25eb295 字节相同；PI-1.15/1.14/1.13/1.12/1.11/1.10/1.9/1.8/1.6 的 22/20/13/26/25/10/14/11/21 项输入哈希匹配。2 原文来源、10 未运行 M 情景原行及 G01–G08 保留；有限公开内容/凭据形状审阅不是秘密或安全审计。
- **仍缺：** 预留→本地效果→可信独立确认→发布的实际跨存储协议、代次切换/迟到执行者 fencing/pending 解决与恢复、独立恢复/权限域和当前头防回退依据，真实身份/session/来源/Evidence/删除屏障/业务 expected_version/完整 no-op/用户控制/密钥连续性/加密/备份。没有 HTTP/业务写入集成、公共/TCP 端口、云/模型/真实记忆/私有检查点/用户设备访问、新费用/资源/部署；整个 PI-1/P-03/G03/R 未通过，M01–M10 未运行。

## PI-1.14 本地已用键/最小回执事务前置交付（25eb295）

| 产物 | 实际能力与边界 |
|---|---|
| [行为/限制说明](contracts/postgres/idempotency/README.md) / [SQL](contracts/postgres/idempotency/ledger.sql) | 仅新临时合成 PG 的无正文效果/已用键/最小引用；完整唯一 tuple/复合 FK、Owner→key 锁与受限 executor/RLS，无知识业务写入 |
| [fixture](contracts/postgres/idempotency/fixtures.mjs) / [测试](contracts/postgres/idempotency/test.mjs) | L01–L44；真实 API 登录/多连接/阻塞/回滚/COMMIT 故障、当前假 Grant 与时间边界；admin-bound context 不是 Auth/session |
| [runner](scripts/verify_pi114.mjs) / [报告](docs/verification/pi114-validation.json) | 正式 44/44、16 单列对照；11 语法模块、20 输入/副本、21 manifest、266 依赖分发文件、3 native 指纹相同，临时集群/副本已清理 |

- **具体行为：** 同 Owner/Actor/operation/HMAC(key) + 同 digest 只取得原探针引用；不同 digest 冲突且不带引用；到期同请求只 EXPIRED、不因新 deadline 再执行；到期异摘要仍 CONFLICT。相同 raw key 在不同 Owner/Actor/operation 下各有独立命名空间，不能用单一 hash 全局去重。重试不改原期限，不写新知识/epoch。
- **实际竞争与故障：** 两连接观察 pg_blocking_pids，首个 COMMIT 后等待者复读原结果/冲突，首个 rollback、连接在提交前关闭或定点 pg_terminate_backend 后等待者才新建自己的效果。不同键同 Owner 仍串行，不同 Owner 可独立提交；真实 INSERT trigger 与 deferred COMMIT trigger 失败都不留效果/键。NEW_LOCAL/SAME_LOCAL 只是调用方事务内结果，同事务未提交也能 SAME_LOCAL；不等于 COMMIT、独立治理确认、客户端收到或可对外发布成功。
- 当前 Owner/Actor/epoch/Grant/scope/用途/目的地/注册在 key 结果之前重新核对，原 scope 不能用新许可替代；不是删除屏障或真实 session。仅 READ COMMITTED/非 read-only，合作策略写者须同 Owner 锁。锁后 clock_timestamp 补 Grant 时间，L35/L36 确认真实阻塞、query_start 早于生效/到期边界、精确 PG 时间跨界；不承诺 COMMIT/最终发送时再验权、持续租约或任意管理员/不合作写者隔离。
- 正式命令 `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi114.mjs --report docs/verification/pi114-validation.json` 退出 0；runner UTC **2026-11-18T05:30:11.002Z–05:31:23.460Z**。Arena 非 root Linux x64 / Node v22.22.3 / PG 17.11/170011、TCP 空、fsync/synchronous_commit on；L01–L44 44/44、fail/cancel/skip/todo 全 0。直接初跑 44/44；复审只补时间测试的先于边界/精确文本断言后，正式 runner 覆盖；没有虚构先失败、删测或挪用前置计数。
- 16 对照单列：4 个实际 Node 发现/失败/skip 探针，1 重复 literal 库存，11 临时 SQL 破坏均实际启动新 PG/完整发现 44 方法。忽略冲突/过期、去 Owner 锁/现行 Grant/独立绑定/RLS/原 scope/已知 key_version/operation/锁后时钟/used-key 登记，分别失败 **3/1/6/6/1/2/1/1/1/2/29** 方法，指定 L 方法实际 ERR_ASSERTION 而非 bootstrap 错误。去绑定时 RLS 仍阻旁路、去 version gate 时 FK 仍阻新未知版；错误差异的断言不冒充安全轮换或完整鉴权。
- **密钥/可信宿主缺口有实证：** SQL 不验 raw/HMAC。单一显式 key_version、未知版失败关闭，仍不能检测同标签悄换 secret；L43 同 raw key 得到不同 HMAC 后实际出现第二效果，**不是安全轮换**。L44 任意合法 hex digest/不存在 revise 目标能建探针而知识不变，证明不具 Auth、业务 expected_version 或完整 no-op。真实密钥保管/绑定与跨版本连续性须先完成，不能接真实写入。
- 删除后受保护最小 marker 决定与限制见上节/说明：仅去重/防复活/恢复对账，不用于召回/画像/模型；ID/digest 仍属个人元数据。到期仅抑制引用输出、不清 marker/引用，不实现 receipt 擦除或身份退役/队列恢复对账；测试明确的 2999/2000 年与 500ms 输入不是保留政策/默认 24 小时，也无真实持久化/其他期限批准。
- 复用原 PG/pg/Ajv/formats 两套 package/lock 与 21 固定开发包，无安装/旧源/SQL/报告/lock 改动，不重跑未变旧 suites。266 文件含未执行测试/配置；白名单副本/环境、0700 自有目录/Unix socket、90 秒/4 MiB 子进程与进程组检查不等于 hermetic/OS 隔离、覆盖率、完整 native/供应链或独立安全审计。raw PG 错误可含 ID/digest，未实现对外错误格式化，不能原样送客户端。
- 增量静态核对 14 文本路径（6 新增/8 必要文档），UTF-8/LF/尾换行/无行尾空白/0644 通过；9 Markdown 的 234 本地链接/6 锚点/89 不同目标有效。21 旧验证文件、原 contracts/scripts 的 62 个 .mjs/.sql/.json/.jsonl 与 7 冻结规格均与父 16c888a 字节相同；PI-1.14/1.13/1.12/1.11/1.10/1.9/1.8/1.6 的 20/13/26/25/10/14/11/21 项输入哈希匹配。2 原文来源、10 未运行 M 情景原行及 G01–G08 保留；有限公开内容/凭据形状审阅不是秘密或安全审计。
- **仍缺：** 可信 raw/身份/session 到业务事务的实际绑定、真实来源/Evidence/披露/删除屏障、完整 no-op/版本/审核/历史、独立 pending/代次/当前头/序号/远端确认与恢复、跨 key 版本/材料连续性、真实期限/用户控制/加密/副本/备份。没有 HTTP/写入集成、公共/TCP 端口、云/模型/真实记忆/私有检查点/用户设备访问或新增费用/资源/部署；整个 PI-1/G03/R 门禁未通过，M01–M10 未运行。

## PI-1.13 幂等请求指纹前置交付（16c888a）

| 产物 | 实际能力与边界 |
|---|---|
| [行为/限制说明](contracts/memory-api/idempotency/README.md) / [fingerprint.mjs](contracts/memory-api/idempotency/fingerprint.mjs) | 严格完整 raw→原 API 0.1 校验→七 mutation 的规范 SHA-256 与版本化 HMAC；独立可信宿主提供 Owner/Actor，结果永不授予权限，无业务入口或 ledger |
| [测试](contracts/memory-api/idempotency/test.mjs) / [公共向量](contracts/memory-api/idempotency/jcs-vectors.json) / [许可](contracts/memory-api/idempotency/JCS-LICENSE.txt) | K01–K30；literal 预期、对象/数字名/UTF-16/escape、数组/类型/时间、完整 context/body/身份/key 版本与原始边界反例；五对公开 JCS 一致、一对按原严格数值规则拒绝 |
| [runner](scripts/verify_pi113.mjs) / [报告](docs/verification/pi113-validation.json) | 正式 30/30、17 单列对照；7 模块语法，13 输入/副本、6 manifest、198 依赖分发文件前后指纹相同，临时副本已清理 |

- **具体行为：**只重排对象键、改变 JSON 空白/转义别名或换 request_id 不改变相应摘要；body/context/expected_version/目的地/scope/字符串/数组/来源版本差异被保留。request_id 与原 key 不进 request_digest，key 只经配置的 32 字节 secret KeyObject 做 HMAC；Owner/Actor/operation 和 key_version 必须作为完整受保护查找 tuple 保留，不能仅拿 digest 全局去重。
- **明确不能做：**同键异正文仍能各算出有效指纹，不在此返回 IDEMPOTENCY_CONFLICT；重复计算不消耗 key、不证明已执行或返回 receipt。形状正确的假身份也可能被计算，authorization_granted 始终 false；当前登记/session/Grant/删除屏障均必须由后续可信入口重新核实。现有 HTTP/九个未开放操作不改。
- 正式命令 `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi113.mjs --report docs/verification/pi113-validation.json` 退出 0；UTC **2026-11-18T05:05:26.382Z–05:05:32.719Z**，Arena Linux x64 / Node v22.22.3，fail/cancel/skip/todo 全 0。28 方法初跑、加入向量后的 30 方法和最终完整 runner 均通过；正式前复审补数组 literal 预期，未虚构先失败或删测。
- 17 对照为 4 项实际 Node 发现/失败/skip 探针、1 项重复 literal 库存、10 项临时源码破坏、2 项异常注入。去排序/正文/context/错误绑定 request_id/取消 HMAC/忽略 Actor/忽略 key_version/逆序数组/普通 JSON.parse 替代/允许 decimal 舍入分别失败 10/15/10/10/2/3/1/2/6/2 方法，指定 K 测试实际 ERR_ASSERTION；异常与坏摘要仅固定 UNAVAILABLE/INTEGRITY_ERROR。对照不与正式测试或 M01–M10 相加。
- 固定公开 JCS 参考 `cyberphone/json-canonicalization@32a48195b9b20fe67b1795e39e4509f14d860b45` 六对 input/output，Git blob/长度和 SHA-256 核对，保留 Apache-2.0 版权 notice/完整许可；未执行上游实现/numgen/大型 corpus。values 的词法舍入/不安全整数继续拒绝，不放宽 decoder/API；不是完整 JCS 或任意精度证明。
- 删除后受保护最小标记的用户决定见上节：仅去重/防复活/恢复对账，不用于召回/画像/模型；SHA 摘要不隐藏低熵正文的可猜测性，ID/digest 仍是个人元数据。本模块只计算，不提供加密/ACL 存储、跨版本查找/真实密钥保管、retention 定时器或安全退役实现，其他窗口未获准。
- 复用原 Ajv 8.20.0/formats 3.0.1 等六开发包，无安装/package/lock 变化。白名单副本/环境、0700 owned 目录、30 秒/4 MiB 子进程与进程组检查不是 hermetic/OS 沙箱；198 文件含未执行测试/配置，指纹不是覆盖率或依赖/独立安全审计。
- 增量静态核对 14 文本路径（7 新增/7 必要文档），UTF-8/LF/尾换行/无行尾空白/0644 通过；8 Markdown 的 211 本地链接/6 锚点/83 不同目标有效。20 份旧验证文件、原 contracts/scripts 58 个 .mjs/.sql/.json/.jsonl 与 7 冻结规格均与父 2909ea8 字节相同；PI-1.13/1.12/1.11/1.10/1.9/1.8/1.6 的 13/26/25/10/14/11/21 项输入哈希匹配。2 原文来源、10 个未运行 M 情景原行及 G01–G08 保留；有限公开内容/凭据形状审阅不是秘密或安全审计。
- **仍缺：**实际唯一键/锁/事务、同键竞争/失败回滚/重放与最小 receipt、完整 no-op/版本/当前权限、跨 HMAC 版本连续性、独立 pending/代次/高水位当前性/提交/恢复，以及真实来源/用户控制/保留删除/备份。没有 DB/端口/云/模型/真实记忆/私有检查点/用户设备读取或新资源/数据/部署；整个 PI-1/G03/R 门禁未通过。

## PI-1.12 受限 HTTP 接收与故障边界交付（2909ea8）

| 产物 | 实际能力与边界 |
|---|---|
| [行为/限制说明](contracts/identity/HTTP_READ_API.md) / [HTTP factory](contracts/identity/http-read-server.mjs) | 未自动 listen 的 Node HTTP/1.1 adapter；严格单请求/定长 JSON/Bearer，实际 framed EOF、单调期限、连接/未结算工作准入、定长完整输出和固定失败 |
| [测试](contracts/identity/http-read-test.mjs) / [runner](scripts/verify_pi112.mjs) / [报告](docs/verification/pi112-validation.json) | H01–H40 正式 40/40；16 对照单列，14 模块语法、26 输入/副本、22 manifest、313 依赖分发文件和 3 native 文件前后匹配，临时集群/Unix socket/副本已清理 |

- **具体行为：**实际 HTTP/1.1 字节经过既有 raw→ES256→当前登记/session/Grant→限权 PG/RLS，授权可读回完整假 Record；无身份/坏签名不能租连接，未到期但已撤销的 session 不能 get/search/续页，独立 Owner/Actor/session 不借分页权限。正文、重复头或转发身份不能自授权；其余 9 操作拒绝、0 租约、逻辑数据不变。
- 必须收到真实 IncomingMessage end、完整 framing/精确长度、无 aborted/trailers 且未超接收期限，才 raw finish；合法 JSON 前缀不是 HTTP EOF。慢字节不续期，headerless 连接也受准入，超时/断开只抑制迟到输出，不取消 SQL，未结算工作继续占额度；永久挂起可能持续 BUSY。部分响应发送失败只关闭，不追加第二份 JSON。
- 正式命令 `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi112.mjs --report docs/verification/pi112-validation.json` 退出 0；运行器 UTC **2026-11-18T04:36:55.124Z–04:38:16.898Z**。Arena Linux x64 / 非 root / Node v22.22.3；PG 17.11/170011、TCP 空、fsync/synchronous_commit on；40 方法 fail/cancel/skip/todo 全 0。控制台可筛选 JSON 汇总且保留 pipefail，不改变保存报告。
- **真实失败与修复：**首次 38 方法为 37 通过/H32 失败，暂停 peer 不保证内核背压；最终用明确的测试专用 Writable callback 停滞，检查销毁前 pending、无 finish 及实际不完整单一响应，不冒充自然网络或客户端收货。runner 一次因重复头破坏锚点注释漂移失败，已修复；38/14 通过后复审新增 H39/H40，定向实际出现 200 而非预期 503/400，证实 timer 迟到漏洞。补单调 header/receive/data/end/编码前后 gate，最终 40/16 完整运行覆盖修复；没有删测、接受 skip 或改写旧报告。
- 16 对照为 4 项实际 Node 发现/失败/skip 探针、1 项重复 literal 库存、8 项临时源码破坏、3 项异常注入。首块提前分发/重复头/编码/Host/提前释放工作额度/去接收期限/去单调工作门/去单调接收门分别失败 6/1/1/1/2/3/1/1 方法，指定 H16/H20/H21/H22/H29+H30/H27/H39/H40 实际 ERR_ASSERTION。三项 Unix HTTP 异常为固定 UNAVAILABLE/0 租约、INTEGRITY_ERROR/0 租约及发头后关闭无追加/1 租约。
- 复用原三对 package/lock 和 22 个固定开发包，无安装/锁变更/vendor lifecycle。白名单子进程环境、90 秒/4 MiB 边界、owned 临时目录/进程组检查均不是 OS/hermetic 沙箱；313 文件含未执行测试/配置，指纹不是覆盖率或独立供应链/安全审计。H32 `_write/_writev` 和 H39/H40 的 300 ms 阻塞仅为当前 Node 下的受控故障，不是自然背压/负载或性能实证。
- **不能外推：**普通 http.Server 可由可信宿主另行 listen，但本轮仅自有 0700 目录/0600 Unix socket，没有 TCP/公网。期限无法抢占阻塞 JS/SQL/OS 写入，最终 SQL/COMMIT 与发送/撤权仍不原子化，finish/writableFinished 不证明客户端收到，已发字节不可召回。非空 Source/Evidence/verification_at 仍整条 UNAVAILABLE，独立 View 不摘成旧 Record。
- 增量静态核对 11 文本路径（5 新增/6 必要检查点）的 UTF-8/LF/尾换行/行尾空白/0644 通过；7 Markdown 的 176 本地链接/5 锚点/68 不同目标有效。19 旧验证文件、67 个原 contracts/scripts 文件及 7 冻结规格与父 0370493 字节相同，PI-1.12/1.11/1.10/1.9/1.8/1.6 的 26/25/10/14/11/21 输入哈希匹配；2 原文来源、未来 M01–M10 原行和 G01–G08 标识保留。有限公开内容/凭据形状审阅不是秘密或安全审计。
- **尚无能力：**真实登录/聊天保存/跨设备伙伴/模型、TLS/代理/浏览器/HTTP2/MCP、写入/幂等 receipt/独立治理、真实来源/用户控制、保留删除/备份恢复/迁移及全进程硬资源治理。未访问真实记忆/私有检查点或用户设备，没有新数据/资源/费用/Ready/合并/部署许可；M01–M10 未运行。下一依 G03 收口可靠写入/幂等与独立治理的最小依赖。

## PI-1.11 前置原始请求到认证受控只读组合交付（0370493）

| 产物 | 实际能力与边界 |
|---|---|
| [行为/实现说明](contracts/identity/RAW_READ_API.md) / [raw-read-api.mjs](contracts/identity/raw-read-api.mjs) | 最小 raw/分块适配，复用原 decoder、validator 和签名只读链路；独立凭据、当前身份/Grant、完整输出校验，无监听端口 |
| [测试](contracts/identity/raw-read-api-test.mjs) / [runner](scripts/verify_pi111.mjs) / [报告](docs/verification/pi111-validation.json) | Q01–Q36 正式 36/36；13 对照单列，13 模块语法、25 输入/副本、22 manifest、313 依赖分发文件、3 native 文件前后指纹匹配，临时集群与副本已清理 |

- **行为实证而非产品分数：**授权请求读回真实保存的完整假 Record；无独立身份不能读，JWT 未到期但 session 已撤销仍拒绝；另一个独立 Owner/Actor/session 不能借用分页句柄，正文权限 claim 不改变服务端登记。各场景对应实际代码与假数据库，不用 mock 成功响应；不认证两台真实设备、模型或同一伙伴连续交流体验。
- 分块 write 只收集，不认证/租连接；凭据到 finish 时独立传入并重新检查当前登记/Grant。finish 先同步终止后异步分发，双 finish 只一次，缺身份也消耗 body；abort/超限后不读前缀。finish 开始后的 abort 不取消已开始读取，不能召回返回对象/网络字节；没有网络/流式取消保证。
- 正式命令 `NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi111.mjs --report docs/verification/pi111-validation.json` 退出 0；运行器 UTC 2026-11-18T03:56:30.275Z–03:57:17.532Z；Arena Linux x64 / 非 root / Node v22.22.3，PG 17.11/170011、无 TCP。36 方法 fail/cancel/skip/todo 全 0，首次完整运行通过，无虚构失败或删除测试，不与前置各组相加。
- 13 对照为 4 项实际 Node 发现/失败/skip 探针、1 项重复 literal 库存、6 项临时源码破坏、2 项异常注入。重复键/验签/会话撤销/cursor 绑定/双只读操作门/累计字节门破坏分别使 1/1/2/4/2/1 方法失败，指定 Q18/Q05/Q07+Q30/Q09+Q10+Q11+Q13/Q21/Q26 实际 ERR_ASSERTION。异常在 raw/分块入口均得到无任意文本的固定 UNAVAILABLE 或 INTEGRITY_ERROR。
- 构造宿主/gateway/凭据/驱动/时钟仍是 TCB；DB binder 不验 JWT，独立 session 拒绝不代表 Bearer 防盗/设备硬件绑定。返回对象前的 SQL/COMMIT 不等于最终网络发送与撤销原子化。PI-1.6 非空 Source/Evidence/verification_at 仍整条 UNAVAILABLE，不把独立 View 摘成 Record 偷渡旧 API。
- 只复用原 22 个固定开发包，无安装/锁变更/vendor lifecycle；白名单子进程环境、新临时合成库/自有 0700 Unix socket。313 文件含未运行测试/配置，指纹不是覆盖率、hermetic、OS 沙箱或独立安全审计；旧源码/契约/SQL/报告不改，不重跑旧套件。
- 用户已同意具体预期/禁止行为核对与早期体验复审；Agent 负责技术正确性，不能把“一致实现了错误理解”的测试当意图证明。只在有实质产品/数据/资源/费用决定时中断，mock/原型、实际实现路径和未运行 M01–M10 分开报告。
- 增量静态核对 11 文本路径（5 新增/6 必要检查点）、UTF-8/LF/尾换行/行尾空白/0644 通过；7 Markdown 的 168 本地链接/5 锚点/63 不同目标有效。18 旧验证文件、7 冻结规格及原 contracts/scripts 的 52 个 .mjs/.sql/.json/.jsonl 与父提交 6995288 相同；PI-1.11/1.10/1.9/1.8/1.6 的 25/10/14/11/21 输入哈希匹配。原文来源 2 项、未来 M01–M10 原行/G01–G08 标识保留；有限公开内容/凭据形状审阅不是秘密或安全审计。
- **该前置单元本身尚无：**真实登录/聊天保存/跨设备记忆/伙伴交流、HTTP/MCP wire/真实 EOF/framing/解压/全局资源治理、写入/幂等/独立治理、来源/用户控制、保留删除/备份恢复/迁移。没有公共端口、云/模型调用、真实记忆/检查点再读或用户设备操作；其后 PI-1.12 仅补上述受限 HTTP 子集，不改变本段历史证据或 C/R 与 Ready/合并/部署门禁。

## PI-1.10 前置原始 JSON 严格有界解码与请求预校验交付（6995288）

| 产物 | 实际能力与边界 |
|---|---|
| [开发说明](contracts/memory-api/raw-json/README.md) / [decode.mjs](contracts/memory-api/raw-json/decode.mjs) | 先限实际字节的快照、fatal UTF-8、完整单文档、逐对象解码键去重与十进制往返精度；不是无损 AST 或 HTTP parser |
| [request.mjs](contracts/memory-api/raw-json/request.mjs) | 复用冻结 API 0.1 请求校验；有界 write/finish/abort，深冻结请求及无正文/关联 ID 的固定失败；所有结果 authorization_granted=false，无 dispatch/认证钩子 |
| [测试](contracts/memory-api/raw-json/test.mjs) / [runner](scripts/verify_pi110.mjs) / [报告](docs/verification/pi110-validation.json) | J01–J48 正式 48/48，13 对照单列；6 模块语法、10 公开输入/副本与 6 manifest 前后匹配，临时副本删除 |

- 固定 262144 原始字节/20000 值节点/根深度 0..32/每容器 128/每字符串及键名 16384 code points，完整 envelope 计入；原 Schema 更小字段预算继续有效。块数不扩张列表，首非空块才分配 256 KiB backing；真实 EOF 才 finish，超限/abort/终止后不返回前缀或重放已接受请求。
- 重复键按解码名字（包括 Unicode escape）拒绝；精度比较是原十进制与 Number 最短 JSON 表示的数学等价，不要求 0.1 二进制精确，也不是任意精度或 canonical digest。大精度领域值仍为声明类型字符串，正负零语义明确；不执行 payload/原型键或把请求 context 当 Grant。
- 正式命令 node scripts/verify_pi110.mjs --report docs/verification/pi110-validation.json 退出 0，UTC 2026-11-18T03:32:47.081Z–03:32:53.702Z；Arena Linux x64 / Node v22.22.3。48 方法 fail/cancel/skip/todo 全 0，不与 PI-1.9/1.8 或旧数据库/身份套件相加。
- 13 对照含 5 项发现/汇总检查（重复 literal ID 仅库存）、6 项实际源码破坏、2 项异常注入。去重复键/十进制精度/原始字节/UTF-8/请求校验/累计收集门分别使 5/5/4/3/7/2 方法失败，指定方法实际 ERR_ASSERTION；异常分别得到固定 503 UNAVAILABLE，无任意异常文本，不以启动错误充数。
- 首轮 48 方法通过后复审去掉可能反复回溯的尾零正则，补最大字节长系数；未虚构先失败。J42 新增改原型伪装输入反例后定向实际失败，补内建 TypedArray/ArrayBuffer brand 门，正式完整运行覆盖修复；没有删测试或接受 skip。
- 仅复用原 Ajv 8.20.0/formats 3.0.1 及四个锁定传递包，不安装/改 package 或 lock。runner 白名单公开副本、显式复用原 node_modules/白名单子进程环境；manifest 指纹不是依赖源码审计、hermetic 或 OS 沙箱。
- 静态核对 13 路径（7 新文本/6 必要状态入口）的 UTF-8/LF/尾换行/行尾空白/0644 通过；7 Markdown 的 163 本地链接、5 锚点、59 不同目标有效。17 份旧报告、7 冻结规格及原 contracts/scripts 的 57 文件与父提交 179a9a6 相同，PI-1.10/1.9/1.8/1.6 的 10/14/11/21 输入哈希匹配；原来源 2 项、未来 M01–M10 原行与 G01–G08 标识保留。有限公开内容/凭据形状审阅不是秘密或安全审计。
- **未做：** HTTP/framing/headers/解压/TLS/实际状态发送、慢客户端/并发/全进程资源限制、认证/授权/敏感过滤、原 parsed 入口集成、业务写入/幂等/独立治理、来源/View 连接、最终网络发布/撤权原子性、存储/删除/备份恢复。无 DB/端口/云/模型/安装/真实记忆或检查点再读/用户设备操作，不改旧实现/契约/报告。
- **下一依赖：** G03 组合此边界与受信任认证/受控只读分发，再补完整传输、写入/幂等/独立治理。解码成功不授予权限，PI-1.6 非空 Source/Evidence/verification_at 仍 UNAVAILABLE；不能摘新 View 的 Record 绕旧 API。整个 PI-1/G03/R 门禁未通过，真实来源/保留/资源/费用/Ready/合并/部署继续另批。

## PI-1.9 前置来源状态 View 与引用披露交付（179a9a6）

| 产物 | 实际能力与边界 |
|---|---|
| [Knowledge View](contracts/memory-api/knowledge-view/README.md) / [schema](contracts/memory-api/knowledge-view/schema.json) | 独立 URN/view_contract，不是 API 0.2/0.1 响应；完整 Record 与同级来源状态/当前支撑路径，不隐去出处 |
| [project.mjs](contracts/memory-api/knowledge-view/project.mjs) | 精确 Owner/版本/Revision/时间与完整引用决定集绑定，必要元数据任一无权/未知就整体阻断；重算 PI-1.8 再构造/校验 View，所有结果 authorization_granted=false |
| [测试](contracts/memory-api/knowledge-view/test.mjs) / [runner](scripts/verify_pi19.mjs) / [报告](docs/verification/pi19-validation.json) | V01–V32 正式 32/32、8 对照单列；8 模块语法、14 公开输入/6 manifest 前后匹配，临时副本已删除 |

- 知识可有独立当前确认，但原来源仍标 not_recheckable；source_refs/evidence_refs、断言依据、时间与原载荷全部保留。来源失效后无独立依据、任一必要引用元数据不准展示或快照损坏时，不返回 View/正文/ID，不以成功空引用或旧 verified 背书降级。
- release 是未来可信同请求策略层提供的元数据披露决定，不是客户端自授权、JWT/Grant/receipt；本模块不验证其真实性、当前性、Actor/session/context 或时钟。View 结构合法也不是访问票据，实际认证/外发/当前治理与最终发布仍在外部。
- 正式命令 node scripts/verify_pi19.mjs --report docs/verification/pi19-validation.json 退出 0，UTC 2026-11-18T03:10:31.519Z–03:10:36.024Z；Arena Linux x64 / Node v22.22.3；fail/cancel/skip/todo 全 0，不与 PI-1.8 或历史套件相加。
- 8 对照含 5 项发现/汇总拒绝（重复 ID 仅库存检查）和 3 项实际源码破坏：引用披露门/记录绑定/伪造约束结果分别失败 2/1/9 方法，指定 V10/V11、V09、V06/V17 实际 ERR_ASSERTION；不能以启动错误充数。32 方法初次定向即通过，未虚构修复或删除反例。
- 静态核对 14 路径/UTF-8/LF/尾换行/行尾空白通过；7 份 Markdown 的 149 个本地链接（5 锚点）、53 个不同目标有效。16 份旧报告/7 份冻结规格、PI-1.8 六模块文件及 runner 与父提交字节相同；PI-1.9/1.8/1.6 的 14/11/21 项输入哈希各自匹配，原来源 2 项与未来 M01–M10/G01–G08 保留。有限公开内容/凭据形状审阅不是秘密或安全审计。
- 8 个新文本路径、6 个必要状态/产品入口；父提交 a3dff70，仍只推当前分支/原 Draft。不改旧 API/PI-1.8/SQL/身份/读实现、依赖锁或历史报告，不重跑未变套件；无 DB/端口/云/模型/安装/真实记忆与检查点再读/用户设备操作，无持久数据可回滚。
- G02 仍缺真实来源/Evidence、可信当前披露授权及持久治理/存储/删除传播，完整 Episode/Profile 与应用未做；PI-1.6 非空 Source/Evidence 仍整体 UNAVAILABLE，不能将新 View 摘成 Record 偷渡旧响应。该前置单元排定的原始 JSON 预校验现由 PI-1.10 交付；尚无 HTTP/认证组合或受控入口集成。

## PI-1.8 前置来源与长期记忆治理约束交付（a3dff70）

| 产物 | 实际能力与边界 |
|---|---|
| [内部契约](contracts/memory-api/provenance/README.md) / [Schema](contracts/memory-api/provenance/schema.json) | 版本化 Source/Window/Memory/独立确认/派生输入；复用 API 0.1 定义，不是 API 0.2 或新传输 DTO |
| [约束计算](contracts/memory-api/provenance/evaluate.mjs) | 当前元数据上的版本、Owner、scope AND、生命周期/窗口、来源与独立确认检查；无状态、无存储，所有结果 authorization_granted=false |
| [测试](contracts/memory-api/provenance/test.mjs) / [runner](scripts/verify_pi18.mjs) | 固定 P01–P40、白名单副本、严格计数/skip 检错、四项实际源码破坏对照；只处理虚构数据 |
| [验证说明](docs/verification/PI_1_8_PROVENANCE_VALIDATION.md) / [机器报告](docs/verification/pi18-validation.json) | 正式 40/40、9 项对照单列、6 模块语法、11 输入 SHA-256/6 现有开发包 manifest；失败修复与未验证项明确 |

- 临时记忆必须显式有限 retention；选定长期不套用未经批准的 7/30 天。保留、use 与业务有效期分离，unknown/revoked/到期均不能自动变永久。
- 来源集合绑定精确版本，缺失/跨 Owner/错配不删引用凑成功。当前来源失效后只允许绑定现 Record 版本/Revision、独立保留/use 的可信用户确认元数据路径；仍标来源不可复验，不能重建原文或提升断言依据。
- 派生物固定 knowledge/source 输入、生成器与生成时间；旧输入/范围变宽/任一必要依赖失效即拒绝。仅一层完整清单，不伪称已具备自动依赖发现或持久传播。
- 最终命令 `node scripts/verify_pi18.mjs --report docs/verification/pi18-validation.json` 退出 0，UTC 2026-11-18T03:01:19.170Z–03:01:23.082Z。40 方法 fail/cancel/skip/todo 全 0；9 对照不相加为产品分数；原输入/临时副本/6 manifest 前后匹配并清理副本。
- 初次 P13/P36 失败已修复：安全复制与 Ajv uniqueItems 的普通对象兼容、派生生成时间不得早于输入 Revision。最终复审 P27 新增自定义/空原型数组反例实际失败后补精确 Array.prototype 门槛，未放宽原预期；最后完整运行覆盖所有可执行编辑。
- **可信边界：** 输入必须由未来可信层核实当前决定、独立 Evidence、时钟和完整依赖；一致的伪造 JSON 也可能结构通过。本模块永不授予权限，不核实真实同意，不接入 PI-1.6，来源不可用的新内部表示不能塞进旧 DTO；真实读取/写入仍禁用。
- **环境/未做：** Arena Linux x64 / Node v22.22.3；复用既有 Ajv 8.20.0/ajv-formats 3.0.1 与固定传递包，不安装/改 package 或 lock，不启动数据库/端口，不调用云/模型、不读运行数据/私有检查点/用户设备，不做物理删除/恢复或电脑控制。原 API/SQL/九工具/旧报告不改。
- **静态核对：** 15 路径范围及 UTF-8/LF/尾换行/行尾空白通过；8 份 Markdown 的 145 个本地链接（5 个锚点）、48 个不同本地目标有效。14 份旧报告/7 份冻结规格与 aa06de7 字节相同；PI-1.8 的 11 项及 PI-1.6 的 21 项输入 SHA-256 全匹配；2 份原文来源、10 个未来 M 情景/8 个 G 缺口保留。有限凭据形状/公开内容审阅未发现应排除内容，非秘密或安全审计。
- **交付：** 9 个新文本路径与 6 个产品/状态 Markdown，父提交 aa06de7；本分支独立提交、原 Draft 更新，精确 SHA/暂存检查与发布结果见 Git/PR。无线上 schema downgrade 或真实数据回滚，整个 PI-1/R 门禁未通过。

## PI-1.7 前置文档整合交付与边界

| 入口 | 本次内容 |
|---|---|
| [Master Plan V1.4](docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md) | 将长期记忆、未来 Companion 和云端多设备明确为整体主线；PI-0..7 唯一顺序不变，不用旧 PR 的 PI-0 状态覆盖当前证据 |
| [统一系统架构 V1.2](docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md) | 迁入固定原文后校对公共依据/生命周期、API 0.1 边界；补云端/轻客户端、账号归属、联网一致性、第 16 节产品检查点和第 17 节覆盖缺口 |
| [个人身份与 Companion V1.2](docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md) | 保留 Profile、长期经历、Card、Runtime、文字/语音/形象既有方向；区分长期选定经历与临时任务、人设与事实、原始来源与派生物 |
| [README](README.md)、[AGENTS](AGENTS.md)、[CLAUDE](CLAUDE.md)、[EI 路线](docs/architecture/engineering-intelligence-roadmap.md)与本文件 | 统一可见入口、Agent 必读、阶段映射和当前状态，避免只按工程子路线理解产品；共八份 Markdown，不改运行文件 |

- **来源：** [PR #5](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/5)固定提交 `7f07f0aa394461e34882e4b7dc3dd09ab97df693` 的两份公开文档；通过 Contents API 读取，重算 Git blob 核对 API 标识并记录原字节 SHA-256 后迁入。各原文指纹保留在新文档第 0 节，仅证明来源，不覆盖整合后的字节或构成安全审计。原 PR #5 保持不动；文档迁入不是 PR 合并。
- **必要校正：** 不把 tombstoned 说成所有备份已擦除，不把低风险输入直接自动确认，不把 Card/Behavior Profile 变权限或任意系统指令；精确语义依 API 0.1/PI-1.1。没有给旧契约增加字段、操作或域。
- **长期保留仍待决定：** 原长期来源目标与 7 天来源摘录/30 天临时 episode 等未批准建议，按来源、候选、临时任务、长期选定知识和派生物区分；不机械清除长期经历，也不批准永久全量会话归档。C-01..05 未批准，C-06 零新增费用/无硬地域只部分澄清。
- **产品验收设计：** 统一架构 M01–M10 涵盖联网换设备、提交不确定、版本/幂等、跨会话召回、长期/临时隔离、纠正/拒绝、来源删除传播、场景隔离、模型切换、角色/形象解耦；全部是未来合成验收情景，**未运行，不计入测试通过数**。
- **前版静态核对（da37874）：** `git diff --check` 与 Node 内联只读检查通过：八路径范围、UTF-8/LF/结尾换行及全文件行尾空白合格；112 个本地链接（含 4 个锚点链接）、39 个不同本地目标均有效。两份 PR #5 固定来源记录、PI-0..7/EI-0..6 顺序、M01–M10 十条未来情景和 G01–G08 八条缺口均核对。14 份历史报告（7 JSON / 7 Markdown）和 PI-1.3 三规格与前置 2e20d3b 逐字节相同，PI-1.6 的 21 项输入 SHA-256 全匹配；Git diff 亦无范围外改动。
- **验证边界：** 仅对八份公开文档审阅及有限凭据形状筛查，未发现需排除的内容，不称为秘密/安全审计；未读运行数据或私有检查点。已审阅唯一非 sample commit-msg hook（仅附 coauthor），hooksPath/fsmonitor 未配置。不执行历史同步/源码改写脚本，不运行仓库套件、数据库或云端验证，不生成新的运行时 JSON 报告。
- **未做与回滚：** 现有九工具、全部 API/身份/SQL/runner、包和锁文件、PI-1.3 三规格与旧报告不改；不读运行数据/私有检查点、不安装包、不调用云、不部署/同步。回退限本次文档的审查提交，无数据库 downgrade 或真实数据恢复。整个 PI-1/R 门禁不因本次完成。

### PI-1.7 复审修订：单一伙伴与可信能力扩展（前置）

- 用户明确并确认：陪伴与助手属于同一角色，不要求两个智能体；技术能力模块/可选外部入口不等于另一个伙伴。统一体验不合并认证主体或取消任务/项目权限。
- Master Plan V1.4、系统架构/Companion V1.2 与其余五入口统一身份和相关记忆连续性；M08 改为同一伙伴的任务授权，M10 覆盖日常交流↔任务协助的连续性，仍是十条未来设计情景而非新运行结果。
- 架构第 16.2 节说明“更懂用户/正确复用经验/减少重复错误”需要来源、检索、反馈、验证与合适模型；不承诺资料越多自动变强、自动训练或永不犯错。
- 电脑操作仅作为可靠性达标后、另行授予范围可控且可撤销的能力方向；没有对用户电脑读取文件、读屏、执行命令、安装连接器或后台监控的许可，不增加模型信任/记忆条数自动授权路径。
- **本次静态核对：** git diff --check 与 Node 内联只读检查通过：八路径、UTF-8/LF/结尾换行/行尾空白合格，113 个本地链接（含 5 个锚点链接）和 39 个不同目标有效；两份原文来源、PI-0..7/EI-0..6、M01–M10/G01–G08 均核对。14 份历史报告及 PI-1.3 三规格与 da37874 逐字节相同，PI-1.6 的 21 项输入 SHA-256 全匹配。
- **边界与交付：** 有限公开文档内容/凭据形状审阅未发现应排除内容，非秘密/安全审计；只在本八路径提交并更新原 Draft，精确状态以 Git/PR 为准。不改变阶段或 G02 下一 Plan，不改代码/API/SQL/依赖/历史报告，不运行数据库、不接触用户设备或再次访问真实记忆。

## PI-1.6 前置受控只读链路交付（2e20d3b）

| 产物 | 内容与边界 |
|---|---|
| [实现说明](contracts/identity/READ_API.md) / [受控入口](contracts/identity/read-api.mjs) | 复用原 API 0.1 validator 与 jose pin；独立认证传输参数，完整 Record/exchange 校验，不是 HTTP/MCP 或真实 Auth |
| [新 SQL overlay](contracts/identity/sql/read_api_fixture.sql) | 仅新假集群的显式修订元数据/FK/RLS、Owner SHARE gate/相关变更 epoch、get/search；没有业务写 API |
| [验证说明](docs/verification/PI_1_6_READ_API_VALIDATION.md) / [机器报告](docs/verification/pi16-validation.json) | 48 个正式方法、10 项单列对照、9 模块语法、21 输入指纹、实际失败修复与未验证项 |

- 最终 `node scripts/verify_pi16.mjs --report docs/verification/pi16-validation.json` 退出 0；UTC `2026-11-18T01:20:00.248Z` – `01:21:15.306Z`。Arena Linux x64 / 非 root / Node v22.22.3，实际 PostgreSQL 17.11 / 170011；TCP 禁用。R01–R48 正式 48/48、fail/cancel/skip/todo 0，不与旧契约/SQL/身份套件、内部变体或查询数相加。
- 完整 Record 来源于实际修订/scope/显式元数据，不补现在/来源/背书；缺失为 INTEGRITY_ERROR，尚无授权实现的非空 Source/Evidence 引用整体 UNAVAILABLE。JSON null/未知观察时间保留，PG JSONB 比较检出驱动小数精度损失；管理状态和其余 9 个契约操作未开放。
- 32 随机字节内存句柄绑定 Owner/Actor/session/credential、完整 context/query/filter/limit、policy/data epoch、最后实际返回 ID/合成到期时间；相关变更、Owner 隔离再激活及没有 epoch 写入的预定 Grant/validity 边界均失效旧页。跨 Owner/Actor/session 冒用与参数改变实际拒绝。字节预算只裁整项页，不截正文，不把 lookahead 当续页起点。
- 实际一连接 pool 复用/并发、独立 SHARE 锁等待、已提交撤销、CHECK/回滚/溢出与选中后单个 gateway backend 终止均验证。开发中真实 socket 终止暴露 checked-out 连接未处理 error，已在新入口修复 listener/坏连接生命周期；正式 runner 不接受额外文件失败或 skip。详见失败记录，不倒填 PI-1.5 旧探针能力。
- 10 项对照含 5 项实际破坏副本路径并观察指定 ERR_ASSERTION；22 个原开发包 manifest、313 个分发代码/JSON 文件和 3 个 native 文件前后指纹一致，不作执行覆盖/供应链审计。未安装依赖，不改 API 0.1、PI-1.3 三设计、PI-1.4/1.5 可执行源或旧报告；不重跑未变化的历史套件。
- **TCB / 停点：** gateway/凭据/驱动/时钟仍受信任，DB binder 不验 JWT。无 HTTP/raw JSON、最终网络发送原子性、生产池/持久分布式游标、真实登录/配对/刷新、Source/Evidence 授权、写入/幂等/独立治理、保留删除/备份恢复/迁移；无本单元公共端口/云调用/真实记忆或私有检查点再读，整个 PI-1/R 门禁未通过。

## PI-1.5 前置请求身份隔离交付（93d73fb）

| 产物 | 内容与边界 |
|---|---|
| [身份实验包](contracts/identity/README.md) | 只新增 jose 6.2.17 private 开发 pin/lock；临时不可导出私钥、固定公钥配置，进程内 read/search，不是真实 Auth |
| [受控桥接](contracts/identity/boundary.mjs) / [SQL overlay](contracts/identity/sql/identity_fixture.sql) | 验签后完整 issuer/subject/session → 服务端 Owner/Actor/epoch/目的地；gateway 无表 DML/DDL，当前 backend/xid8/login 绑定与可撤销 session gate |
| [验证说明](docs/verification/PI_1_5_IDENTITY_VALIDATION.md) / [机器报告](docs/verification/pi15-validation.json) | 44 个身份方法、8 项单列 runner 对照、7 模块语法、14 个源/副本指纹和明确未验证项；crypto 拒绝不冒充 SQL 方法 |

- 最终 `node scripts/verify_pi15.mjs --report docs/verification/pi15-validation.json` 退出 0；运行器 UTC `2026-11-18T00:47:19.320Z` – `00:47:32.300Z`。Arena Linux x64 / UID 1001 / Node v22.22.3，实际 PostgreSQL 17.11 / 170011；TCP 禁用、fsync/synchronous_commit on。I01–I44 正式 44/44，fail/cancel/skip/todo 0，不与前置 D01–D44 或内部 claim 变体/查询数相加。
- 真实篡改/错误 key、issuer/audience/time/类型拒绝；请求自报身份和签名附加权限 claim 不能改服务端登记；未过期 JWT 遇 session 撤销、Actor/epoch/Owner 状态变化仍拒绝；跨用户 ID 与缺失同为 NOT_FOUND，合法空搜索与请求失败分开。
- 实际一连接 pool 复用/并发 A/B、忘记 clear 的 COMMIT 新事务、ROLLBACK、拒绝后复用和 bind 后另一连接撤销均测试；绑定写入实际 CHECK 故障原子回滚；BEGIN/ROLLBACK 传输故障需丢弃连接后新 backend 才能继续。初始 I39 失败已修复，未删测或接受 skip。
- 三项破坏对照只改临时副本：绕过验签使 I07/I08、关闭撤销使 I18/I34、放宽 gateway xid8 使 I30 实际断言失败；要求 engine 正常且精确 inventory，无启动错误充数。所有副本已还原清理，源码和历史 SQL 不变。
- **TCB：** gateway 进程/数据库凭据受信任，DB binder 本身不验 JWT；不能给模型/客户端此登录或任意 SQL。SQL 前后检查不证明最后 SQL 与网络发送间的撤销原子性，也不证明生产 pool/proxy 或真实客户端凭据保管。
- 未实现 Supabase 登录/PKCE/配对/刷新/注销、远程 JWKS/轮换、HTTP/MCP/full API/控制台、幂等/独立治理/保留删除/备份恢复/迁移。不接真实服务、不重复读取真实记忆/私有检查点；既有九工具、Memory API 0.1、PI-1.3 三设计、PI-1.4 源包及旧报告不变。整个 PI-1/R 门禁不因本实验通过。

## PI-1.4 前置隔离 PostgreSQL 交付（1f90c72）

| 产物 | 内容与边界 |
|---|---|
| [开发验证包](contracts/postgres/README.md) | 精确 pin native 17.11.0-beta.19 / pg 8.23.1、15 包开发 lock、脚本禁用安装、14 个包内链接校验；只启动新假集群，不接受现有数据库配置 |
| [最小 SQL](contracts/postgres/sql/baseline.sql) / [测试上下文](contracts/postgres/sql/context_fixture.sql) | Owner 复合 FK、当前指针/父版/镜像与 scope 约束；非 owner/无 bypass 的受限 definer/RLS，实际 API 无表 DML/DDL；管理员注入的假上下文不是 Auth |
| [验证说明](docs/verification/PI_1_4_POSTGRES_VALIDATION.md) / [机器报告](docs/verification/pi14-validation.json) | 44 个实际数据库方法、独立连接锁竞争与回滚、6 项单列 runner 对照、输入指纹及明确未验证项 |

- 最终 `node scripts/verify_pi14.mjs --report docs/verification/pi14-validation.json` 退出 0；窗口 `2026-11-17T23:35:12.810Z` – `23:35:18.989Z`，Arena Linux x64 / Node v22.22.3 / npm 10.9.8，实际 PostgreSQL 17.11 / server_version_num 170011。正式 44/44、fail/cancel/skip/todo 0；5 模块语法及九个源/SQL/package 输入前后/副本哈希一致。
- 实测跨 Owner/Actor/项目、六维 scope AND、purpose/destination/Grant/deny/状态约束；复合关系与 JSON null/SQL NULL；候选/修订/no-op/过期基版、实际 ROLLBACK/epoch 溢出原子性；backend 复用无身份继承；两写者和数据库 SHARE gate 的真实锁等待。故意禁用内容 RLS 的新集群退出 1，包括内容断言失败；不把对照/重复 corpus 算新产品分数。
- 已修正本实验的 CHECK NULL 分支、项目 Grant 对更宽 user scope 的覆盖漏洞及约束测试 schema 限定；没有修改生产库或声称原有云服务存在。实测只有 Unix socket、无 TCP、SCRAM 假口令/0700；临时服务/目录已清理。二进制、node_modules 不入 Git，完整性检查不是独立供应链审计。
- 不实现完整 API/HTTP/Auth/可信 context、来源/Evidence/依赖、幂等/receipt/独立治理、删除/保留/备份/恢复/迁移或网络外发；其交付时 C-01..06 待确认；现 C-06 部分答复见本检查点，R-01..08 不因局部证据整体通过。既有九工具、PI-1.2 契约/lock/fixtures、PI-1.3 三份设计和旧运行报告保持不变；无关套件不重跑，真实记忆/私有汇总不重读。

## PI-1.3 前置设计收口交付（445efd8）

| 规格 | 内容与限制 |
|---|---|
| [可信身份与最小用户控制](docs/architecture/PI_1_3_IDENTITY_CONTROL.md) | 人与 Client 分离、登录/配对/刷新/撤销、完整 Grant 条款与管理入口；未实现 Auth/页面/适配器 |
| [数据保护与治理恢复](docs/architecture/PI_1_3_DATA_PROTECTION.md) | 最小来源、分层保留/删除窗口建议、非零知识加密边界、密钥轮换、独立治理/已用键与 pending fence、隔离恢复；没有实际 key/备份/删除 |
| [准入与迁移验收](docs/architecture/PI_1_3_RELEASE_GATES.md) | 6 项产品/资源决定、8 层门禁、12 类后续验证族和迁移/回滚标准；不把 checklist 当已通过 |

- PI-1.3 当时只涉及三份新设计与本状态/EI 路线图，API 0.1、九工具、代码、fixture、锁文件及已有运行报告不变；当时未安装依赖、未重跑未变化套件、未再次读取真实记忆/私有汇总。该历史边界不覆盖后来单独获批的 PI-1.4 新开发包。
- 三组共 24 条固定设计反例（身份 I 8 / 数据 P 8 / 门禁 G 8），仅用于 Agent 静态一致性复核，不计认证/备份/恢复测试通过数；静态检查与前置输入指纹核对结果见准入文档交付记录。
- 关键精化：普通同库事务/异步治理副本不能证明恢复时最新；独立记录须覆盖已用幂等键，未知 pending/代次/高水位阻止发布/恢复。HMAC 轮换不遗忘旧键，数据 RPO 不许可同键重执行。额外设施的可用性/成本和协议实测仍是阻断项，不是已实现保证。
- 建议参数与待决定项已分离：来源/候选等保留、在线清除与备份残留窗口、会话期限及 RPO/RTO；不代表用户已经批准具体真实数据保留或实际资源费用。当前仅形成规格，整个 PI-1 未验收、未进入 PI-2。

## PI-1.2 前置契约与验证交付（5b337a9）

| 产物 | 内容与边界 |
|---|---|
| [Memory API 0.1](contracts/memory-api/README.md) | 11 种最小操作的机器请求/响应、错误与 HTTP 映射；版本/幂等/分页规则。只是未来云端 API 契约，不是现有九工具改名或云服务 |
| [最小存储/安全设计](docs/architecture/PI_1_2_STORAGE_SECURITY.md) | PostgreSQL 字段/复合 FK/索引、事务与 Owner epoch gate、受限函数/RLS/服务端职责；无 SQL/迁移/资源操作 |
| [验证说明](docs/verification/PI_1_2_CONTRACT_VALIDATION.md) / [机器报告](docs/verification/pi12-validation.json) | 固定合成用例、不可变/JSON/预算/绑定检查、空集/重复 ID/故意错误/skip 对照；不证明实际权限或数据库行为 |

- 实际命令 `node scripts/verify_pi12.mjs --report docs/verification/pi12-validation.json` 退出 0；窗口 `2026-11-17T22:10:43.012Z` – `22:10:45.991Z`，Arena Linux x64 / Node v22.22.3。159 条固定契约用例（76 应接受、83 应拒绝；request 61/response 58/exchange 40），21 个 Node 方法，正式 skip/fail 0；8 项 runner 对照单列，不混成产品总分。
- 五模块语法与十个公开输入的执行前后/副本 SHA-256 一致；作者源与三个机器产物有 drift 检查。Node 方法包含同一 corpus 的检查，不能再加成另一套 159 条覆盖。
- 增量静态检查：17 个允许路径、51 处本地链接/锚点，10 个 PI-1.2 输入指纹及 28 次前置公开报告输入比较匹配；增量凭据形状筛查通过（不是秘密审计）。暂存前审查范围，node_modules/.scratch 保持忽略；不读取真实数据/私有汇总。
- 独立 private 开发包精确 pin Ajv 8.20.0 / ajv-formats 3.0.1，锁文件固定六个开发包；`npm ci --ignore-scripts --no-audit --no-fund` 成功，未执行依赖生命周期脚本或独立安全审计。node_modules/.scratch 不入 Git；现有工具无新增生产依赖。
- 云端优先目标不变：未来不同客户端通过受控 MCP/API 访问同一授权知识；模型不直连数据库，不保证未适配软件自动共享会话。本轮离线测试不是本地记忆产品扩展。
- 该前置单元未运行 HTTP/raw JSON parser、Auth/RLS/实际授权、PostgreSQL/事务/并发、删除/撤权/恢复、Windows/Cline、云端同步或真实数据操作；PI-0 结果复用不重跑。当时待补的控制/保护/迁移运维规格由本轮 PI-1.3 形成建议，但实际产品/资源决定与实现验证仍是门槛；未进入 PI-2。

## PI-1.1 前置设计交付（b7c3f20）

| 文档 | PI-1.1 内容 |
|---|---|
| [统一知识基础契约](docs/architecture/PI_1_FOUNDATION_CONTRACTS.md) | 逻辑实体、公共知识外壳、依据/生命周期/有效性分离、条件写入/幂等、Profile/Card/上下文边界 |
| [访问、外发与生命周期](docs/architecture/PI_1_ACCESS_LIFECYCLE.md) | 服务端动作/范围/用途/目的地判定；采集/内部使用/外发分离；派生约束与删除、纠正、拒绝、撤权屏障 |
| [Legacy 与恢复](docs/architecture/PI_1_LEGACY_AND_RECOVERY.md) | 保留身份与未知语义、不按跨文件时间选权威；候选迁移门禁、恢复治理对账、离线导出/重导入边界 |

- 28 条固定合成情景（基础 8、权限 10、legacy/恢复 10）用于 Agent 静态设计一致性复核，**不是 28 个自动测试通过**，也不是外部独立审计。不把方案文本当实现证据。
- PI-1.1 当时仅 7 个文档路径；`git diff --check` 与 Node 内联检查通过：41 处本地链接/锚点、28 个场景编号唯一且分组为 8/10/10，阶段/归档说明、增量隐私/凭据形状和发布范围一致；暂存区检查通过。该次没有代码/fixture/报告/依赖变化，不把历史静态检查数当作 PI-1.2 新测试。
- 技术复核收口：合法空搜索与请求级失败区分；未知字段保留不得绕过敏感过滤；缺失 history 不自动判损坏；来源身份映射可追溯，已擦除内容不承诺恢复。
- API/Schema/分页与最小物理/安全设计已在 PI-1.2 精化；PI-1.3 补充可信控制、数据保护和准入/迁移规格。实际 Auth/RLS/发布一致性、密钥/备份/保留删除及迁移/回滚验证仍未执行，不以设计代替实现；整个 PI-1 尚未验收。

## PI-0 已交付的工程结果与收尾依据

1. 同文件同 ID 取最后物理版本，不按时钟/文件名猜新旧；get/search/status 返回当前视图，搜索排除 history 中旧值，事实数按递归全库唯一有效 ID 计数。
2. 汇总已有累计 history，避免累计前缀膨胀，同时保留单个数组中重复事件的次数；不虚构事件、不修复 legacy 错误内容。JSON 相同且无状态变化返回 `unchanged`，数据文件字节/inode/版本数不变。
3. 同 ID 多文件冲突读取报 `MEMORY_CONFLICT`；各文件当前记录一致可读，但**多文件更新全部拒绝**，不任意挑选一个文件写入。
4. 两语言共用 `.pi-write.lock`；实际写入保留原字节，通过同目录临时文件、短写重试、fsync、原字节复查与原子替换提交。替换前已测试的可捕获失败保留原文件。提交后清锁失败返回成功及明确 warning。扫描只排除保留的内部锁/临时路径，正常隐藏目录仍扫描；已先复现再修复内部清理与读取的竞态。
5. 保留可信初始化和九个工具名/CLI，完整扫描的致命错误不被先前命中遮蔽；不把读得出的 legacy 格式一律视为可安全追加。本次补充未再改动两语言读写实现。
6. 有界、隔离的中文假数据演示：记录 → 修改 → 立即读回 → 历史 → 同内容保存不重复 → 重置。调用生产工具，无自由文本、任意工具或真实存储路径入口；用户已确认上一版限定体验无功能问题。
7. PI-0.2 补充了只读汇总检查：只复用 Node 生产读取/当前视图，检查可读性、冲突、历史字段、旧格式与保留路径；报告不含正文/ID/文件名/路径/异常消息。区分提示、阻断、未完成，未知总数不冒充零；不加写锁、不修复、不删锁或转换格式。页面提供当前会话及五种固定样本，旧结果随数据/对象变化失效。不是第十个工具或 Python 检查器，工具交付本身不授予真实数据读取权。

具体行为、兼容性变化和限制见 [PI-0.2 验证说明](docs/verification/PI_0_2_UPDATE_INTEGRITY.md)、[只读检查契约](docs/verification/PI_0_2_UPDATE_INTEGRITY.md#41-只读检查的契约与边界) 与 [9 工具参考](mcp/TOOLS.md)。[PI-0.1 验证说明](docs/verification/PI_0_1_STABILIZATION.md) 及 JSON 保留历史快照，**其旧哈希不证明当前源码**；原 PI-0.2 的 19:20 报告保留于 b34a638 的 Git 历史。

## PI-0 运行验证检查点（本轮未重跑）

下列为前置文件工具的实际运行证据，不是 PI-1 权限、数据库或恢复能力的验证。环境：**Arena Linux x64 / Node v22.22.3 / Python 3.11.2**，不是用户 Windows 工作站。

```sh
node scripts/verify_pi02.mjs --python /usr/bin/python3 --report docs/verification/pi02-validation.json
```

窗口：`2026-11-17T19:55:49.091Z` – `2026-11-17T19:55:56.505Z`，退出码 0。

| 验证组 | 实际结果 | 正式跳过 |
|---|---|---|
| Node reader | 86 / 86 共享 fixture 条目 | 0 |
| Node V2 | 97 / 97 断言 | 0 |
| Node 安全 | 29 / 29 测试 | 0 |
| Node 更新/写入 | 36 / 36 测试 | 0 |
| Node 只读检查 | 30 / 30 测试 | 0 |
| Node 演示 HTTP | 12 / 12 测试 | 0 |
| Python 自动发现 | 109 / 109 方法：reader 1 + V2 57 + 安全 30 + 更新 17 + 跨运行时 4 | 0 |

- Python reader 的 1 个方法含 86 个 subTest；18 个共享更新用例在 Python 的 1 个方法中，Node 为单独测试。16 个共享请求用例包含在安全回归。不同单位不合并成一个总分。
- 11 类故意失败和 2 项模拟 skip 的 runner 对照达到预期；对照不算产品测试。AST 唯一性/实际发现数、前后输入指纹核对通过。
- Node-only 在 `19:56:09.483Z` – `19:56:13.901Z` 实际通过相同六个 Node 组与 7 项对照，明确没有启动 Python。
- 4 个跨运行时方法实际启动独立进程：交替读写、共用锁、12 个写入者成功结果全保留/竞争可返回 `WRITE_BUSY`、替换前退出保护；不是自动崩溃恢复或全平台并发证明。
- 新检查器 30 项覆盖历史/冲突/schema、UTF-8/数值、隐藏目录/失败、legacy、保留路径、预算/变化检测、符号/硬链接、报告裁剪与 CLI；合成树的字节/inode/mtime/目录结构不变断言通过。HTTP 新增样本/会话不变和参数边界测试。
- 可选 `HeadlessChrome/153.0.8010.0` **15 项实际页面流程检查通过**，窗口 `19:56:23.859Z` – `19:56:28.432Z`，含只读样本、未知数量、旧结果失效、390px 控件/长提示及刷新/重置；无观察到的未捕获页面错误/外部请求。已查看截图，临时 npm 工具/字体/截图及 scratch 报告均已清理，未入 Git/项目依赖。
- 输入指纹/计数见 [完整报告](docs/verification/pi02-validation.json)、[浏览器报告](docs/verification/pi02-browser-validation.json)。只复制 21 个明确白名单输入，不复制仓库 `data/`；主报告连 runner 共 22 个指纹，浏览器为 6 个。以上合成验证没有读取真实运行时数据；当前全部输入仍匹配，收尾没有重跑未变化的测试。后续单次真实目标的读取权限与保密边界另见上文，不将其私有汇总追加到这些报告中。

## 用户现在能看到什么

- 产品入口为 [README](README.md)、[Master Plan](docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md)、[统一架构](docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md)与[长期记忆/Companion](docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md)。前置5d730ca补入世界/生活线/贴屏目标，本次进一步明确壁纸式世界场景优先、桌宠/独立窗口后续可选及未来W01的相应范围；方向/缺口可直接对照，不要求用户重新定义同一目标，文档不是新的交互演示。
- 原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)：前置 PI-0–PI-1.22、5d730ca世界蓝图与当前优先级校正按提交区分；[存活窗口再观测/资源退役](contracts/postgres/settlement-observation/README.md)有实际双PG36方法/30单列对照，但只在原本地同一会话/xid/Owner仍存活时可用，不是跨实例持久隔离/启动或进程丢失恢复；[本地 terminal journal](contracts/postgres/outcome-journal/README.md)本身无控制确认/跨库取消，[新控制配对](contracts/postgres/terminal-confirmation/README.md)只精确确认原终态；[终态历史模型](contracts/governance/outcome-history/README.md)仅离线，[已提交/缺证明行为对照](contracts/postgres/reconciliation/README.md)、[本地许可/锁顺序](contracts/postgres/fencing/README.md)、[普通协调](contracts/postgres/coordination/README.md)、[控制存储](contracts/postgres/governance/README.md)、[本地效果探针](contracts/postgres/idempotency/README.md)与前置 [HTTP 说明](contracts/identity/HTTP_READ_API.md)区分实际路径、受控故障和禁止行为。真实登录、聊天保存、跨设备交流和模型伙伴仍不可用，没有新增交互页面；模型/合成证据不是产品验收或记忆同步。
- PI-0 前置提供的 Arena 临时 LIVE PREVIEW「记忆基础 · 假数据体验」，`0.0.0.0:3000`；本轮未重启或重新验证其在线状态，刷新会重新建立假数据会话。本地复现为 `node demo/server.mjs`，无需 npm install；不在用户电脑后台自动运行，也不是正式部署。
- 三个内置修改选项，及“04 只读检查”的当前会话/五种固定样本，无个人信息输入。默认最多 32 个临时会话、每会话 40 次实际更新、约 30 分钟不活跃回收；样本检查不消耗更新额度，重置只影响对应假数据。
- 安全 CLI 示例 `node scripts/check_memory.mjs --example healthy`；无参数退出 2，不默认扫描真实根目录。上述页面与示例始终只用假数据，单独获授权的真实目标检查不是网页能力，私有结果不会发布到页面或 Git。

## 明确尚未解决/未验证

- 无目录 fsync、掉电/内核崩溃持久化证明；没有自动恢复崩溃遗留锁/临时文件，不自动删锁。只试验替换前退出后旧文件完整及后续拒写。
- 只协调遵循锁协议的写入者；检测外部变化不等于任意恶意并发写入的原子防御。没有跨文件事务/一致性快照，文件路径检查不是完整沙箱。
- 只读检查是 best-effort 结构观察，不验证内容真假、可写性、所有 schema 或全部冲突。默认 1000 文件/16 MiB 不是硬资源安全界限，目录枚举/生产复读不受完整资源沙箱保护；`write_certified` 始终为 false。
- 原子替换改变 inode；未保证 ACL/owner/扩展属性保留，未验证大规模/长期性能。
- 未在 Windows PowerShell 5.1、Windows ACL/junction、Python 3.14 或 LocModel/VSCode/Cline 实际环境运行，不能据 Arena 结果宣称工作站可用。
- 无完整 MCP 传输、云端部署/数据库服务、跨设备同步、真实迁移/删除或全量真实数据基线验收。PI-1.4/1.5/1.6 仅新增已清理的临时假数据库/签名身份/两个已解析只读操作实验，不改变这些限制；`memory_sync` 仍是惰性占位，不执行历史脚本。
- 历史 A1–A44 和旧 PR 测试计数不作为本轮未追溯规范的完整验收证明。

## 已核对的远端和依赖

PI-1.23 Act开始时新鲜只读核对固定分支HEAD `9807ab06592e50473f80a60faa37b5cc3ce202b3`、干净worktree/index；原PR #6 open/draft/base main/head同SHA，完整正文25770字符/40449字节与SHA-256 `ce20aa70889ad8b728318fafee67de84394c64115bf81e1c454f6a58715d7b8d`相符并保留快照。main、PR #4/#5下列精确版本/正文指纹及workflows=0作为发布前后守卫；前置9807ab0的5远端blobs/322767字节、122的17blobs证据保留。本次仅固定分支PI123独立提交/原Draft标题与正文更新，保留完整历史正文；实际提交SHA、远端blobs与Open/Draft状态以Git/PR发布回读为准：

| 对象 | 状态与精确版本 |
|---|---|
| main | `1ca9286275e1cb671a9501f305a8f87608c5fad9`，未更改 |
| PI-0.GOV / PR #3 | 已合并；治理基线生效，PR #2 路线图亦已合并 |
| [PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) | open/draft；base main；本 Arena 分支；PI-0 497e1dd / a4e1fbc、PI-1.1 b7c3f20、PI-1.2 5b337a9、PI-1.3 445efd8、PI-1.4 1f90c72、PI-1.5 93d73fb、PI-1.6 2e20d3b、PI-1.7 首版 da37874 / 复审 aa06de7 均已推送；PI-1.8 a3dff70 已推送；PI-1.9 179a9a6、PI-1.10 6995288 已推送；PI-1.11 0370493、PI-1.12 2909ea8、PI-1.13 16c888a、PI-1.14 25eb295、PI-1.15 b3f9803、PI-1.16 2649f67、PI-1.17 3a5b6d4、PI-1.18 753b6d3 已推送；PI-1.19 114070c、PI-1.20 1faa9bd、PI-1.21 ec1856c 已推送；PI-1.22 0545499 已推送；世界蓝图5d730ca/壁纸优先级9807ab0已推送；当前PI123独立提交，精确最新HEAD/发布以Commits为准 |
| [PR #4](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/4) | open/draft；HEAD `61d8fee5030213592504b1ea0fac28b40652bdfb`；未更改 |
| [PR #5](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/5) | open/draft；HEAD `7f07f0aa394461e34882e4b7dc3dd09ab97df693`；未更改 |

本分支独立基于 main，不依赖先合并 PR #4；PI-0.1 仅迁入审查过的五个测试/fixture 后定向修复。前置 PI-1.1–1.6 只将 PR #5 固定概念作参考；前置 PI-1.7 另获明确文档 Act 批准，才迁入校对两份设计并在当时八份文档整合。前置两次世界/壁纸蓝图只改五文档；本次PI123只在批准12路径内实施，同样不修改/合并原 PR #5、其分支或 PR #4。旧规格/报告内的历史范围不倒改。本次发布前只读核对远端 workflows 为 0，未新增 `.github` 工作流或主动运行 Actions；精确远端状态以发布回读为准。

## 阶段与产品决策

| 顺序 | 工作单元 | 状态 |
|---|---|---|
| 1 | PI-0.GOV | 已完成，PR #3 已合并 |
| 2 | PI-0.1 | 已交付 Draft PR #6，限定工程证据已复核，未合并 |
| 3 | PI-0.2 | 已交付同一 Draft PR #6，限定工程复核收口；原体验获用户正向反馈，新入口有 Arena 合成证据，不作全平台验收 |
| 4 | PI-0 收尾 | 限定工程资料已归档 a4e1fbc；不追认全阶段/平台验收，未验证项保留，真实汇总私有、不入 Git |
| 5 | PI-1.1 基础契约设计 | 已交付 b7c3f20，三份规范与 28 条非运行场景；无云端实现 |
| 6 | PI-1.2 可执行 API / 最小存储安全设计 | 已交付 5b337a9；159 条契约用例/21 个方法/8 项对照单列；不是云服务 |
| 7 | PI-1.3 安全与运维设计收口 | 已交付 445efd8；三份规格、24 条静态反例；无运行实现 |
| 8 | PI-1.4 隔离 PostgreSQL 设计验证 | 已交付 1f90c72；44 个实际数据库方法/6 项对照单列；不是 Auth 或云端实施 |
| 9 | PI-1.5 请求身份与数据库上下文隔离验证 | 已交付 93d73fb；44 个身份边界方法/8 项对照单列；不是 Supabase 登录/配对/刷新或云端实施 |
| 10 | PI-1.6 受控 Memory API 只读链路隔离验证 | 已交付 2e20d3b；48 方法/10 单列对照，完整 Record/安全分页不代表 HTTP、完整 API 或云端实施 |
| 11 | PI-1.7 长期记忆/Companion 与云端多设备基线整合 | 已交付 da37874 / 复审 aa06de7；单一伙伴、成长和未来权限边界统一，不新增运行能力 |
| 12 | PI-1.8 来源与长期记忆内部约束 | 已交付 a3dff70；40 方法/9 单列对照，无真实授权/存储/云服务 |
| 13 | PI-1.9 独立 Knowledge View/引用披露投影 | 已交付 179a9a6；32 方法/8 单列对照，不改变旧 API，不放开真实来源 |
| 14 | PI-1.10 严格原始 JSON/请求预校验 | 已交付 6995288；48 方法/13 单列对照，不是 HTTP/Auth/分发 |
| 15 | PI-1.11 原始请求→认证受控只读组合 | 已交付 0370493；36 方法/13 单列对照，实际合成身份/数据库链路；非真实账号或伙伴体验 |
| 16 | PI-1.12 受限 HTTP 接收与故障边界 | 已交付 2909ea8；40 方法/16 单列对照，仅自有临时 Unix HTTP/合成库；无 TCP/公网或写入 |
| 17 | PI-1.13 幂等请求指纹前置 | 已交付 16c888a；30 方法/17 单列对照，规范 SHA-256/版本化 HMAC/身份 tuple，无权限或去重执行 |
| 18 | PI-1.14 本地已用键/最小回执事务前置 | 已交付 25eb295；44 方法/16 单列对照，仅无正文效果探针的实际唯一键/锁/重试/竞争/故障，无 HTTP/业务写入或独立治理 |
| 19 | PI-1.15 持久 pending/控制头存储前置 | 已交付 b3f9803；42 方法/17 对照，仅本地存储/锁/故障/镜像，非独立恢复域 |
| 20 | PI-1.16 两存储无正文效果协调前置 | 已交付 2649f67；34 方法/17 对照，实际预留/绑定效果/确认 COMMIT 与配对 gate；非独立恢复域/业务写入 |
| 21 | PI-1.17 本地执行许可 epoch/fence 前置 | 已交付 3a5b6d4；34 方法/20 对照，Owner-first 本地许可锁屏障，维护等真结算/保留已提交效果，不改旧 generation/历史或清 pending，非完整切代/取消/恢复 |
| 22 | PI-1.18 控制侧屏障 / 已提交 pending 证明式对账 | 已交付 753b6d3；39 方法/35 对照，控制旧许可失效/只读原提交证明后精确确认，本地 Owner 持至控制 COMMIT；不执行/新预留，缺证明/回滚/未知仍隔离，非完整取消/切代/恢复 |
| 23 | PI-1.19 独立终态历史契约 / 有界离线模型 | 已交付114070c；30离线方法/25对照、9,216限定调度；实际PG方法0，模型前提不等于SQL/真实取消/当前性/授权 |
| 24 | PI-1.20 本地 terminal journal / 原注册与严格关闭 | 已交付1faa9bd；39实际PG方法/32对照，一个新临时合成PG；该组件本身无控制确认/跨库清pending/客户端取消或恢复 |
| 25 | PI-1.21 新控制终态历史 / 原终态精确配对 | 已交付ec1856c；42实际双PG方法/37对照；只确认原终态，本地Owner持至控制真实结算，未知保留连接封闭实例，无自动释放/会话丢失恢复 |
| 26 | PI-1.22 存活窗口内未知结算再观测 / 隔离资源安全退役 | 已交付0545499；36实际双PG方法/30对照；同一原本地会话/xid/Owner存活，新会话验原精确xid/当前原预留后有序退役，不清pending/确认/执行效果；非跨实例持久隔离/启动或崩溃恢复 |
| 27 | 屏幕小世界 / 连续生活线 / 贴屏互动蓝图补充（仅文档） | 已交付5d730ca；五文档及静态复核通过，无应用实现；当时列出的呈现备选优先级以下方当前单元为准，历史结果保留 |
| 28 | 壁纸式世界场景优先 / 其他形式后续可选（仅文档） | 已交付9807ab0，5远端文档/322767字节已核；未来W01不要求首版三外壳，无应用实现 |
| 29 | **PI-1.23 恢复准入证据契约 / 有界离线 gate** | **限定实现/验证完成，28/28离线方法＋120限定调度＋22单列对照；真实PG方法0、实际当前性/授权/服务false，独立设施未提供仍阻断。固定分支独立提交/原Draft发布以Git/PR为准，非真实恢复或阶段验收** |
| 30 | PI-1 剩余契约 / 联合复审 / PI-2 门禁 | 先只读核实独立权威当前头/隔离连续性/旧执行者排除的真实且获准能力，缺失继续不服务；缺注册/证明、完整恢复等后续单元及真实来源/保留/资源/整个阶段另行审批 |

- 用户决定方向/体验；Agent 自主负责技术实现、测试、隐私文件筛选和正确性判断，不向非技术用户分派这些工作。
- **沟通约定（用户最新明确反馈）：** 已授权范围内持续自主开发，无需停下来逐步汇报；只在确实需要用户决策时中断，不反复询问普通编辑/测试/修复/授权内发布。证据持续维护在仓库与 Draft PR，区分新实现/既有复用/未验证项。新单元、产品/资源/数据/费用/合并/部署边界继续按实际依赖审批；响应结束不代表后台开发仍在继续。
- 目标仍是跨会话/Agent/设备复用受控个人记忆。GitHub 只存代码/文档/测试，不作运行时记忆权威源；Supabase PostgreSQL 为规划方向。已获必要组织/项目元信息准备许可，但不是资源实施或业务/用户/秘密读取授权。
- 仅确认上述 Arena 运行时。历史 Windows 无 Python 与后续 PR 3.14 叙述均不是当前工作站事实；须按 `AGENTS.md` 先确认运行时，不试探 Store 别名/自行安装。
- EI 子路线服从 [全局 Master Plan](docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md)，详见 [EI 路线图](docs/architecture/engineering-intelligence-roadmap.md)；不按旧文档摘要跳阶段。

## 下一步

本轮收口用户创建后的专用普通开发目标元信息接收、原两路径状态校正/必要静态复核与原Draft交付；不启动SQL/迁移、接口/Start适配、新模型、数据库实验或治理设施创建/部署。Start仍独立且排除借用，本轮列表只用于定位新目标，不读取其详情/配置/数据库。

下一项应针对新普通目标提出最小只读安全核查Plan：明确Data API/自动授权/自动RLS/仓库集成的必要事实、可用非秘密接口及哪些检查需要另批数据库目录读取；不能把创建指导、项目元信息或新建状态当成检查已通过。不索取密码/令牌，不把技术检查交回用户，不因委托普通工作就修改Auth/RLS/密钥或读取真实业务。

[评估方案](docs/architecture/PI_1_RECOVERY_RESOURCE_ASSESSMENT.md) 的普通目标接收进展已落实，但治理路线A/B、可信入口/密钥职责仍未落实；用户已确认Cloudflare账号/Workers Free但无专用环境，连接器目录不支持该服务，不能偷换成账号不可用或经其他渠道创建/部署已获准。E01/E03/E04/E07实际权威/先行持久隔离/旧执行者覆盖与权限证据继续缺失，真实恢复不可服务，不是R-02或恢复验收通过。不追加镜像/局部通过数替代，不让用户判断安全；新SQL、配置、资源/费用与部署仍需具体有界方案，本次结束不代表后台继续开发。

现有1.8–1.23各自限定证据保留，123的28/28＋22/120不在本次重跑。合成CLEAN不是外部权威，A28旧根假前提反例保留，全部实际currentness/authorization/service标志false；不能删除pending、遗忘已用key或重执行。后续须先明确普通数据/治理/可信入口/密钥职责落点和恢复/部署/删除权限，再就具名目标、动作、数据、成本上界、失败/回退与责任边界另立有界Plan/审批；不在聊天索取凭据，不通过创建尝试探测名额，不把跨提供方或DO持久存储属性当不可回退证明。

缺注册/证明分支、完整代次/取消/恢复/不同权限域、真实身份/业务/完整no-op/来源/密钥连续性仍是后续依赖；任何真实数据、设施/资源/费用/部署均非本次许可。不自动开放另外九操作，不摘新View绕旧API，不用新ID/新stamp/旧签名/timeout/absence拼出恢复成功。壁纸/贴屏目标保持安全记忆/身份/文字链路→另批语音与壁纸式小世界/少量活动闭环→更多场景，桌宠/独立窗口后续可选、承载技术未选；M01–M10/W01–W08仍未运行。

C-01/03/04/05未批准；C-02仅删除后受保护最小防重放标记子规则已确认，其他期限/退出实现未获准；C-06零新增费用/无硬地域仍仅部分澄清。用户完成限定普通目标创建，不是其他资源/未来名额、独立账单或完整恢复权限已验收；不据项目可见数量称耗尽，不借Start、不升级/删除/暂停/转移旧资源腾名额。普通核查/编辑/测试/修复/批准内发布由Agent代劳，不反复确认；只有新的产品/数据/费用/权限、高风险资源或Ready/合并/部署边界才中断，不能将本轮普通委托扩大到这些动作。
