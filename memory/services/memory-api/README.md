# Memory API：受限读取 RPC 后端边界

> **最新开发（用户选择“说过‘不是’的，别换个说法再来”）：** 见 [correction-local.3](RPC_LOCAL_CORRECTION.md)。你对“你不爱早起”说过“不是”，它又冒出一条新的猜测“你早上起不来”：一字不差的重提自动认出，换了说法的由伙伴标一句“是一回事”（`correction.same`，只会让它更谨慎、永不删除，守护也管它）；新猜测标 `negated`、照样列出、不能再添依据；只有你撤回“不是”或之后自己确认才放开。每条经过多一个 `same_as`。“是不是一回事”的判断要靠将来的模型。CR 16/0、DL 8/0、KP 5/0，其余加载纠正层的 6 个套件全过，变异 40/42（2 个等价）。
>
> **此前（用户选择“聊天里说‘不是’也算数”）：** 见 [correction-local.2](RPC_LOCAL_CORRECTION.md)。它猜“你好像不爱早起”还没等你确认，你在聊天里说“不是，我其实挺喜欢早起的”，这句话就能否定它：不是拒绝（仍待确认，什么都不删），而是标 `negated`、不再当依据、照样列出；它换个说法也躲不掉；不能再给它添依据（[dislike](RPC_LOCAL_DISLIKE.md)）；只有你后来的话撤回，或你之后自己在确认页面点“对”，才放开。每条纠正多一个 `about_guess`。CR 15/0、DL 7/0，其余加载纠正层的 7 个套件全过，变异 20/21（1 个等价）。
>
> **此前（用户选择“猜的事情，用得小心点”）：** 见 [猜的事情，用得小心点](RPC_LOCAL_GUESS.md)。它猜的（“你好像不爱早起”），你确认过也还是猜的：按意思找（meaning-local.3）、主动想起（timely-local.3）、问一句（tension-local.4）、记事（moment-local.3）处处标明 `source`（`inferred`），只当参考，不当成你说过的话；你一句“不是”（纠正）就标为 `negated`、不再当依据，照样列出不隐藏；没确认或拒绝过的猜测哪里都拿不出来。0.1 recall 不变（记录本来就带 `assertion_basis`）。GS 4/0（5905.647568ms），受影响的 13 个套件全过，变异 26/32（6 个等价）。
>
> **此前（用户选择“喜好变了，自然地问一句”）：** 见 [prefer-local.1](RPC_LOCAL_PREFER.md)。你以前说“我爱吃辣”，最近老说“太辣了”：它不认定你说错了，轻轻问一句（[问一句](RPC_LOCAL_TENSION.md)），你的回答就是新记忆。等你回答期间，这条喜好标为 `asking`，不悄悄照旧做；你的解释跟着它（`answered`）；问和答都不把旧喜好标成否定。PR 8/0（9908.120203ms），变异 37/37；其他套件不加载本层，未重跑。
>
> **此前（用户选择“‘别再提了’说一次就记住”）：** 见[说明](RPC_LOCAL_HUSH.md)。你说“别再提复查了”，原来只是不再主动提醒；现在说一次就处处管用：不拿它开玩笑（[banter-local.1](RPC_LOCAL_BANTER.md)，`why_not: quiet`），也不再就它提新问题（[问一句](RPC_LOCAL_TENSION.md)）。只有你之后说的话能放开；你否认说过的那句不再算数；“这几天别提了”到期就放开（宁可多安静一天）。不另存一份，什么都不删。HU 5/0，变异 34/34；受影响的 8 组套件复跑全部通过。
>
> **此前（用户选择“接得住你的玩笑”）：** 新增[本地“接得住你的玩笑”](RPC_LOCAL_FEEDBACK.md)（feedback-local.0）：你半开玩笑说“我又胖了，都怪你提醒我吃饭”，它不当真道歉，也不悄悄不再提醒。在改变做法之前，模型可以拿到一份可信清单：你对它做的事回过的每句话，最近的在前，写明算不算要它改的意见——你说是玩笑的、它觉得可能是玩笑的、你否定过的都不算（照样列出）；你说“我是认真的”就算；“没回”不是你的话，不列。怎么接玩笑留给将来的模型。只读，什么都不存、不改、不藏。FB 5/0，变异 64/64。
>
> **此前（用户选择“从抱怨里听出不喜欢”）：** 新增[本地“从抱怨里听出不喜欢”](RPC_LOCAL_DISLIKE.md)（dislike-local.0）：你说“这家外卖味道一般”，这是你的原话；它的理解“你可能不喜欢这家外卖”是它的**猜测**，走原有接口存成待确认的推测，永远不当成你说过的话。本单元只记“这个猜测是从你哪句话听出来的”，并如实标出它还站不站得住：依据是玩笑、可能是玩笑或你否定过的话就不算；你否认了就标“否定”、不再加依据；它改写猜测就得重新找依据。要不要按“可能不喜欢”去做、要不要轻轻问一句，留给将来的模型。只增不改，什么都不删。DL 6/0，变异 82/82。
>
> **此前（用户选择“你明确说的喜好悄悄记牢”）：** 新增[本地“你说过的喜好”清单](RPC_LOCAL_PREFER.md)（prefer-local.0）：你说一次“我喝咖啡不加糖”，以后就照着做，不再问，也不每次提起“我记得你不加糖哦”——要不要提、什么时候用由将来的模型判断。这里只给它一份可信的清单：只有你亲口说过的喜好（AI 的猜测永远不在里面），最新的在前，每条写明可以直接照做，还是为什么不行（你否定过、是玩笑、可能是玩笑）；“下周开始不喝咖啡”下周才算；改主意就排到最前。只读，什么都不存、不改、不藏，没有“确认”“提醒”字段。PR 5/0，变异 50/51（剩下 1 个等价）。
>
> **此前（用户选择“能拿共同经历开个小玩笑”）：** 新增[本地“拿共同经历开个小玩笑”](RPC_LOCAL_BANTER.md)（banter-local.0）：你又说“今晚一定早睡”，它可以接一句“上次你也这么说的哦”——什么时候开、怎么开由将来的模型判断（参考它开过的玩笑和你的反应，moment 已记下）。这里只守住开错了挽回不了的线：只拿你说过的事；你说过“我是认真的”就不拿它开玩笑，除非之后你说可以；“别拿这个开玩笑”管这一条，“先别跟我开玩笑”管所有，都只有你自己的话能放开；否定过的不是禁区。没有频率、冷却、心情字段，什么都不删。BA 8/0，变异 72/72。
>
> **此前（用户选择“各处都带上‘是玩笑’”）：** 想起你说过的话（recall-local.2）、按意思找（meaning-local.2）、合适时想起（timely-local.2）、问一句（tension-local.3）、你的反应（moment-local.2）给出的每条记忆现在都带 `tone`（`plain`／`joke`／`earnest`／`maybe_joke`），和“你否定过”并排，不用再单独查。例如“明天我就把老板炒了”到了明天被想起时标着 `joke`，应该说成“那次你开玩笑说……”。不需要 `tone` 授权（藏起来会让玩笑被当真）；玩笑照样能当依据（说明你那天很烦）。0.1 recall 不变。TO 10/0（新增 TO10）、RC／TN／MO／MN／TM／CR／KP 全部重跑通过；变异 35/38。
>
> **此前（用户选择“玩笑记成玩笑”）：** 新增[本地“你说话的语气”](RPC_LOCAL_TONE.md)（tone-local.0）：你说“我要把老板炒了”又说“哈哈开玩笑的”，就记下“那句是玩笑”，以后说成“那次你开玩笑说……”，不当字面事实；伙伴拿不准时只能记“可能是玩笑”，你自己的话（“我是认真的”）永远优先；记忆本身一个字不改，每一笔都留着。玩笑不是否定，仍可作为依据（比如说明那天你很烦）。语气暂时要用 `tone.of` 查，还没随各处的记忆一起给出。TO 9/0。
>
> **此前（用户选择“‘想起你说过的话’也带标记”）：** [想起你说过的话](RPC_LOCAL_RECALL.md)新增本地版本 recall-local.1：想起的记忆和 0.1 recall 完全一样，每条多一个 `standing`（`basis` 可以当依据／`negated` 你否定过）；被否定的照样想得起、原文完整，只是不再被当作理由。0.1 recall 一个字节都没变，正式客户端照常用。现在各处给出的记忆都能带上“你否定过”，只有 API 0.1 格式本身不带。RC 12/0（新增 RC11–RC12）、CR 14/0（新增 CR14）。
>
> **此前（用户说“继续”，接着“各处都带上‘你否定过’”做）：** [问一句](RPC_LOCAL_TENSION.md)（tension-local.2）和[你的反应](RPC_LOCAL_MOMENT.md)（moment-local.1）也带上 `standing`：问题两边的记忆和你的回答、一件事关于的记忆和你回应的话，各自标明 `basis`（可以当依据）或 `negated`（你否定过）。被否定的照样能看到，只是不再被当作理由；只读，不需要 `correct` 授权。当时只有 recall 还不带（现已由 recall-local.1 补上）。TN 12/0、MO 11/0、CR 13/0（新增 CR13）。
>
> **此前（用户选择“被拒绝的推测也能读到”）：** [本地“你纠正过它”](RPC_LOCAL_CORRECTION.md)升级为 correction-local.1，新增 `correction.rejected`：审阅中被你拒绝的推测可以完整讲出来，包括原文（和 recall 同样格式的完整记录，状态 `rejected`）和拒绝时间，标成 `negated`；仍然不作依据、不会被当作记忆想起、不能当作你的话。需要 `correct` 和 `read` 授权。CR 12/0、KP 5/0，变异 71/71。
>
> **此前（用户选择“清理旧的‘一并清除’”）：** 问一句、你的反应、按意思找、合适时想起、纠正五个叠加层里守护下走不到的“被抹掉时一并清除”已拿掉（清除触发器、级联／置空外键、各角色的删除权限、纠正的清除角色）；旧测试改为“什么都不删”版本：就算墓碑化也一条不少，被引用的记忆删不掉。接口与版本号不变。TN 12/0、MO 11/0、MN 10/0、TM 10/0、CR 11/0、KP 5/0。
>
> **此前（用户选择“各处都带上‘你否定过’”）：** [按意思找](RPC_LOCAL_MEANING.md)（meaning-local.1）和[合适时想起](RPC_LOCAL_TIMELY.md)（timely-local.1）的每条结果带 `standing`（basis／negated）：被否定的照样出现，只标明不再作为依据；recall 沿用 API 0.1 格式，尚未带，需先查 `correction.of`。CR 11/0、MN 10/0、TM 10/0、KP 5/0。
>
> **此前（用户决定“什么都不删”，连彻底抹掉也不要）：** [本地“什么都不删”守护](RPC_LOCAL_KEEP.md)（keep-local.0）：任何角色都删不掉、墓碑化不了、改写不了记忆和一起经历过的事，整表清空也被拒绝；新记忆、修改、审阅、纠正照常。KP 5/0，变异 27/28（1 个等价）。
>
> **此前（用户方向“记忆不能删除，只能被纠正”）：** [本地“你纠正过它”](RPC_LOCAL_CORRECTION.md)（本地接口 correction-local.0，API 0.1 之外）：你的原话否定某条记忆后，它不再作为判断依据，但记忆、否定的话和全部经过都保留，照样能被想起和提起；只有你后来的话能撤回，撤回也被记下。此前各文档的“忘记就真的忘记”实为尚未开放的“彻底抹掉”，已改正措辞。CR 10/0，变异 43/43。
>
> **此前（用户选择“合适的时候主动想起”）：** [本地“合适的时候主动想起”](RPC_LOCAL_TIMELY.md)（本地接口 timely-local.0，API 0.1 之外）：你说过的时间在设备上读成日期，节日只给名字、按意思找相关记忆；数据库只给候选、理由和以前提起时你的反应，不决定说不说、没有频率规则；“别提了”只认你的原话，只有你后来的话能解除；“忘记”时一并清除。TM 10/0，TC 4/0，变异 46/47（1 个等价）。
>
> **此前（用户选择“按意思找经历”，本机模型）：** [本地“按意思找经历”](RPC_LOCAL_MEANING.md)（本地接口 meaning-local.0，API 0.1 之外）：本机小模型（[meaning-embedder](../meaning-embedder/README.md)，CPU、离线）把记忆和查询变成数字，“外卖”能找到“点的那家饭”；数据库只收数字、只回分数，不判断相关；只找你能想起且授权 `meaning` 的记忆，“忘记”时一并清除。模型运行库自带的遥测已强制关闭。MN 10/0，E 6/0，变异 32/33（1 个等价）。
>
> **此前（用户选择“放宽规矩”）：** [本地“问一句”升级为 tension-local.1](RPC_LOCAL_TENSION.md)：“只问一次／一次一件／24 小时自动关闭”不再强制，降为可参考的默认值（`TENSION_SUGGESTED_DEFAULTS`）；可以过些时候再问、可同时有几个问题、“没回”作为事实记下、晚到的回答照样算。底线照旧：只问能想起的话、“别问了”永久且随时有效、回答必须是本人的话、不悄悄覆盖、“忘记”时一并清除。TN01–TN12 12/0；31 个变异全部检出；MO 复跑 11/0。
>
> **此前（用户选择“你的反应也是经历”）：** [本地“反应也是经历”](RPC_LOCAL_MOMENT.md)（本地接口 moment-local.0，API 0.1 之外）：伙伴做过的事和你实际的回应（你自己的话，或没回）记成经历；只存经历不存结论，不加分寸规则，只写死信任底线；“忘记”时一并清除。理解与时机由模型负责，不在此实现。MO01–MO11 11/0；21 个变异全部检出。
>
> **此前（用户选择“发现矛盾时问一句”）：** [本地“问一句”](RPC_LOCAL_TENSION.md)（本地接口 tension-local.0，API 0.1 之外）：你说过的两件事对不上时，只问一次、一次只问一件、可以说“别问了”、没回应的 24 小时后悄悄关闭；你的解释成为新记忆，原话不被覆盖；“忘记”时问题一并清除。判断矛盾由模型负责，不在此实现。TN01–TN12 12/0；21 个变异全部检出。

> **此前开发（用户选择“先打地基”）：** [本地“想起你说过的话”](RPC_LOCAL_RECALL.md)：独立的只读 recall 叠加层（API 0.1 之外，普通读取路径不变）。你亲口说过的内容（candidate＋`user_stated`）不需确认，就能带着日期与情境被想起；AI 推测、被拒绝的内容不会出现，不改标“已确认”。RC01–RC10 10/0；16 个变异检出 14 个（2 个为等价变异）。

> **此前开发（用户选择 local_review）：** [本地“确认生效”链路](RPC_LOCAL_REVIEW.md)：开放 `knowledge.review`（confirm／reject），全新临时 PG＋合成数据，打通“保存 → 确认 → 读取”。只有登记为用户本人审阅界面的 Client 能确认（模型／代理 Client 不能自我确认）；只确认当前候选且核对 `expected_version`；重发回放原 receipt、无 unchanged 路径；拒绝后同一内容不被自动重提。如实说明：确认后依据仍显示原声明值，未改标 `user_confirmed`（Evidence 读取尚未实现）。WR01–WR12 12/0，WS01–WS15 15/0；15 个变异检出 14 个（1 个为等价变异）。

> **最新开发（用户选择 local_write）：** [本地“保存／纠正记忆”写入链路](RPC_LOCAL_WRITE.md)：仅 `knowledge.propose`／`knowledge.revise`，全新临时 PG＋合成数据。幂等重发回放原 receipt（不重复保存）、发送后结果未知一律 `UNAVAILABLE`（不误报“已记住”、不自动重试）、`expected_version` 不符得 `VERSION_CONFLICT`（不悄悄覆盖）。新增 WS01–WS15 **15/0**，D 20/0、RS 9/0 重跑，12 个变异全部检出。保存结果是候选、读取暂不可见；写入后端默认关闭；无云端／账号／部署。

> **最新常规开发：** [有界本地停机](RPC_HTTP_HOST.md#5c-后续单元有界本地停机drain)：共享核心新增 `shutdownRestrictedHttpServer`（RPC 宿主再导出为 `shutdownReadRpcHttpServer`），停机后不接纳新请求，未分发的请求得到可重试 503，已分发的在 grace 内正常完成，到期断开并如实报告未结算工作数（不当作远端已取消）。新增 SD01–SD08 **8/0**；RH 15/0、RE 8/0、RS 9/0（真实临时 PG）、PI-1.12 40/40 重跑通过。无监听／网络／账号／部署。

> **最新常规开发：** [全链读取到真实临时 PostgreSQL](RPC_HTTP_HOST.md#5b-后续单元全链读取到真实临时-postgresql并合并重复的请求检查代码)：官方调用器→受限宿主→RPC 后端／实际 SDK→测试专用 SQL 桥接→全新 PG 17.11（仅 Unix socket，运行后删除），新增 RS01–RS09 **9/0**、cleanup 确认；两份重复的严格 HTTP 请求检查代码合并为共享核心 [restricted-http-host.mjs](../../contracts/identity/restricted-http-host.mjs)，旧测试 D01–D20 20/0、RH 15/0、RE 8/0、PI-1.12 H01–H40 40/40 均重跑通过。SQL 桥接不是 PostgREST，无云端／真实账号／部署。

> **最新常规开发：** 已用[本地端到端组合测试](RPC_HTTP_HOST.md#5a-后续单元调用器宿主后端的本地端到端组合)把既有官方调用器→受限 HTTP 宿主→RPC 后端串起来：RE01–RE08 **8/0／874.514638ms**，覆盖成功、头集合兼容、已关联与未关联错误、调用器期限断开传递 abort、authority 不一致与 1 MiB 响应。调用器、宿主、后端源码均未改；桥接是测试专用内存序列化，不是真实 fetch 线上字节、TLS 或网络。

> **最新常规开发：** 已新增[既有 RPC 后端的受限 HTTP/1.1 宿主 factory](RPC_HTTP_HOST.md)：`createReadRpcHttpServer(backend, policy)` 返回从不自动监听的 Node `http.Server`，按旧 PI-1.12 同一严格 profile 检查完整原始头／Content-Length／真实 EOF，并提供绝对 header／接收／工作／发送期限、连接准入与宿主 in-flight；真实 EOF 后才 `finish(authorization, { signal })`，超时／断开向后端传递本地 abort，额度保持到实际结算。新增 RH01–RH15 **15/0／1131.249024ms**（内存连接＋真实 Node parser，无 socket／监听），后端源码未改；未部署、未接真实账号或数据库。上一单元[分块请求接入](RPC_REQUEST_STREAM.md)及以下各段保留原时点。

> **最新常规开发：** 已补上[既有 RPC 后端的固定容量分块请求入口](RPC_REQUEST_STREAM.md)。新增 `createBody()` 复用原严格请求 decoder，完整 EOF 后才验签／取得凭据／调用 SDK，与原 dispatch 共用执行与额度；请求仍256KiB、响应仍1MiB。用户已明确持续委托普通开发，不再逐步骤索取批准。本轮 R01–R21 **21/0／1124.000125ms**、新增 RB01–RB14 **14/0／631.859369ms**，未运行真实网络／数据库或部署。以下各前置单元段落保留各原时点；当前进度以本段、新说明与 PROJECT_STATE 为准。

> **最新本地数据库切片：** [标准pg／pg-cloudflare＋原生本地双binding＋全新PG17.11](REGISTRY_CONTROL_DATABASE_LOCAL.md)首轮RCD01–09 **9pass／0fail／0cancelled／0skipped／exit0／17039.920263ms，cleanup=true**。实际CloudflareSocket／原日志／SQLite，原Unix-only helper未改，新增relay只转发PG字节／合成ACK故障、不模拟SQL；writer／observer各自实际COMMIT与关闭后才接纳相应结果。writer丢ACK仍原pending／不重发，observer丢ACK留observing／不重观，实际重建不恢复派发资格。**这是本地Hyperdrive binding模型，不是托管Hyperdrive／禁缓存／TLS／池／无隐式重放或真实Access准入**；生产认证／停用／授权／发布／当前性仍false。
>
> 保全wrapper曾错误全tracked哈希，前后各一次读7份既有数据文件字节计算摘要；未解析／显示／修改或把内容用于测试库／上传，但仍超范围。已报告并取得仅模块白名单收尾决定，不再读data/、不重跑绿轮；详见新说明。以下be5／481等段落保留原时点，旧MOCK结果不被追认；原pending／sealed-unreleased／所有真实资源与费用停点保持，整个项目仍未部署。

> **最新本地控制接线：** [控制入口→实际隔离Worker／私有DO RPC→原intent／settlement／SQLite](REGISTRY_CONTROL_JOURNAL_LOCAL.md)最终RCJ01–13 **13pass／0fail／0cancelled／exit0／11278.54983ms**，cleanup=true；先前12项2／10、13项3／10两红轮完整保留。新可信RPC快照仅处理根`Symbol.dispose`生命周期元数据，仍保留业务字段并交原入口严格核验；每次调用从固定namespace／同singleton取得stub，不跨请求缓存。原入口／日志／SQL不改，已有empty／staged／pending重建不恢复分配或派发lease，未知／迟到不清pending／重放。**身份／直接ctx仍合成，数据库传输／观察值仍MOCK**：26次runtime含重建、8次模拟stop／8次模拟observe不是PG／COMMIT或可靠停用次数；没有PG／Hyperdrive／真实认证／部署。生产认证／停用／授权／发布／独立当前性仍false，原pending／sealed-unreleased和所有真实资源／费用停点保持。
>
> 以下481／e0等段落保留各原时点；当前本地批准／实际接线范围以上方、新说明及PROJECT_STATE为准，不把原RC20的MOCK能力说成当时已集成，也不把本轮原生日志通过说成真实数据库或托管准入。下一先只读收敛Worker内窄数据库传输的可行接线与失败停点，不访问真实账号或部署。

> **当前本地控制候选：** 用户已明确接受 Access＋隔离控制 Worker＋双禁缓存 Hyperdrive 这个不同的、默认关闭的仓库内候选；[首个有界入口单元](REGISTRY_CONTROL_ENTRY_LOCAL.md)已实现静态 RS256／固定 tuple／直接 ctx 约束、同源一次性确认、固定零参数 stop／status／原 op observe。RC01–20 首轮 **20pass／0fail／0cancelled／exit0／750.778993ms**，cleanup=true；只是合成签名／ctx、Request／Response 和明确 MOCK 私有能力，网络／完整身份读取0，无实际 Access／DO／PG／Hyperdrive，不是可信来源或真实接线通过。旧 SQL／日志／测试／依赖锁不改不重跑，原 pending／sealed-unreleased、生产认证／停用／授权／发布／当前性 false 保持。真实账号／数据／凭据／资源／付款／部署／恢复均未授权；Free 首次 onboarding 的付款信息停点保留。
>
> 以下 e0 及更早段落是原时点快照，其中“待决定／下一步／当前”不覆盖此后明确的本地批准与上方实际结果；完整当前边界见新说明及 PROJECT_STATE，不把局部通过数补成托管准入。

> **当前控制来源准入：** [具体候选、权限／资源清单及失败停点](REGISTRY_CONTROL_ADMISSION.md)已形成，**`CONTROL_SOURCE_DECISION_PENDING / DOCUMENTATION_ONLY / HOSTED_ADMISSION_NOT_ESTABLISHED`**。现有Cloudflare账号登录＋单Worker级Access／隔离控制执行者＋双禁缓存Hyperdrive仅为待决不同候选；Access控制认证与Hyperdrive凭据／上游TLS／池委托未获采纳或实现，真实资源／ACL／Secret／部署均不动。官方Zero Trust Free首次onboarding也要求付款信息；原账号是否已有未知，不代开／绑卡，不声称零费可部署。原pending／sealed-unreleased／生产flags保持。下方本地进展和“下一步”保留各原时点，当前下一停点是新信任边界的明确决定，不以更多局部通过数补准入。
>
> **最新本地registry进展：** [原持久pending→原op只读精确观察→私有结算事实另表保存](REGISTRY_STOP_SETTLEMENT_LOCAL.md)最终RGS01–20 **20／0／0cancelled／exit0／41509.008913ms**，cleanup已确认。观察前先记本次序号／真实sync；未改observer自己的真实read-only COMMIT／关闭后，严格绑定原profile／object／target／op／完整十一字段前后像及序号再持久化。原意图行不改／不清槽／不重发，status／重建不补认旧ACK；旧历史COMMIT、当时匹配与独立当前性分开，生产停用／授权／发布flags恒false。保留[RGS14卡住RPC的19／1→未成功修复仍19／1→只修原语20／0](REGISTRY_STOP_SETTLEMENT_LOCAL.md#registry-stop-settlement-regression)，五份见证不变；无生产控制认证／可信当前主库或恢复服务。下一先只读收敛可信控制入口／最小权限及当前登记／发布准入方案，不接真实账号／Secrets或部署。
>
> **前置c78本地registry进展：** [停用控制意图先落盘／单次派发／未知跨真实重建保持](REGISTRY_STOP_INTENT_LOCAL.md)最终RGI01–17 **17／0／exit0／25483.517142ms**。实际SQLite先记完整原op／目标／十一字段前后像，pending／真实sync确认后才一次合成桥接调用原stop SQL；未知、完整transport成功及另行精确观察都不清pending／重发／发布。保留RGI05的15／1→仅修原语16／0和RGI17的16／1→仅修原语17／0，失败标记也不可写时重建旧empty仍不分配新op。只是默认关闭的本地日志／fixture，**没有生产控制认证／可信当前主库或可靠停用服务**，生产停用／授权／发布flags仍false，原用户业务与旧实现不改。下一先有界收敛原持久意图与只读原op观察的私有结算接线，不开启真实服务。
>
> **前置219本地registry进展：** [登记停用同事务精确回执／未知COMMIT只读观察](REGISTRY_STOP_LOCAL.md)已在新自有PG实现并验证RS01–17，最终**17／0／exit0／4136.117551ms**；保留[RS16提交期中间态缺陷的红绿与修复](REGISTRY_STOP_LOCAL.md#registry-stop-commit-regression)。原op／完整前后像同事务，缺回执仍未知，不重放写；原提交与当前登记不同分开报告。只是默认关闭、无路由的本地primitive／SQL fixture，**没有生产控制认证、持久控制意图或可信当前主库证明，所有生产停用／授权／发布flags仍false**。前置[bootstrap](REGISTRY_BOOTSTRAP_LOCAL.md)只到sealed-unreleased；原adapter／业务授权／旧实现与历史测试不改、不重新混计。下文保留各前置单元的原范围。

> 后续已实现[单事务 SQL 合成切片](SQL_READ_BACKEND.md)：真实临时 PG、D01–D20 全通过，仍无 PostgREST/云端/部署。本文件以下“本轮没有 SQL／下一单元”等描述保留前置 `30ddb9c` 适配器单元的历史范围；当前实际结果及未完成项以新说明和 PROJECT_STATE 为准，默认关闭/生产准入边界不变。
>
> 最新[托管准入复核](POSTGREST_READ_INTEGRATION.md#hosted-admission-review)：一次新获批目录读取已完成／许可已用完，候选角色与对象尚不存在，实际托管事务配置仍未知。Auth Hook 有原生自定义 role 的公开源码依据，但共享项目签发根、服务身份及刷新／撤销边界不等于原双 key 夹具；未启用／采用、未接通服务，不把本地集成配置直接当云迁移。
>
> 新增[托管 Auth 网关本地候选](MANAGED_GATEWAY_CANDIDATE.md)：共享签发根已获批为**不同的新本地 profile**，已实现受限 Hook、指定服务 session／generation／epoch 登记和原 get/search 同事务前后 gate，G01–G09 临时 PG **9 passed**。原适配器／P01／SQL 不改，仍未上云采用。后续另获 `approve_local_credential_custody` 批准，已实现[默认关闭的内部单 DO 凭据保管候选](credential-custody/README.md)：加密整套凭据、所有取得入口短 gate、refresh 前 durable pending／sync、完成后版本 fencing／sync 才发布；官方本地 workerd／SQLite 的 V01–V10 **10 passed**。无公开 token 入口／管理 RPC，未创建云对象或实现生产可信交接；两组本地结果都不补足托管准入或真实 Auth／PostgREST 证据。

> **前置 0135ccf 传输兼容更新：** 原 Node 调用器与本 RPC 后端已统一使用严格固定 **1,048,576-byte 响应 profile**，请求仍为 262,144 bytes；同时修正两处 Content-Length 六位数限制。真实有效大 DTO／精确边界／旧上限后的恶意 JSON 通过针对性合成验证，不代表托管连通或准入。第 4 节先列本次结果，其后保留初版 R01–R16 的历史范围；上方 RCD／RCJ 交付不重开、不重跑。

**已实现的是默认关闭的服务端模块，不是已经可用的云端 Memory API。**

它位于受控 Memory API 服务内部：完整请求字节 → 原严格解码/契约 → 原 ES256 身份断言 → **一次官方 SDK RPC** → 完整有界响应 → 原 DTO。不是新增客户端、第二主库或另一台常驻服务。只支持 `knowledge.get` / `knowledge.search` 的现有 active 只读 profile；其余九操作在凭据/HTTP 前拒绝。

本轮没有 SQL 函数、数据库安装、HTTP listener、Worker 入口或部署产物。测试中的 HTTP 与数据库响应明确为注入值；**当前会话/Grant/撤销、跨 Owner 隔离、真实分页和 COMMIT 均未因此通过。** 新数据库身份方案仍是具名候选，不替代冻结的直连 PG 安全 profile，也不授权开启 Data API。

## 1. 官方组件与实际改动

- [rpc-backend.mjs](rpc-backend.mjs)：`createReadRpcBackend`、冻结 `RPC_READ_PROFILE` / `RPC_READ_LIMITS`。无环境变量读取、目标发现、凭据持久化、日志、自动监听或安装 SQL。
- [package.json](package.json) / [package-lock.json](package-lock.json)：精确固定 **`@supabase/postgrest-js@2.119.0`**（MIT，Node ≥22），唯一新增传递依赖 **`tslib@2.8.1`**（0BSD）。这是 Supabase 官方数据库 HTTP 组件，复用成熟 RPC 请求构造，不引入不使用的 Auth/Storage/Realtime 客户端。选版按已核公开 npm 元信息的 **2026-11-17 截点**，不是对运行环境日期或此后最新版本的断言。
- 复用[严格字节解码](../../contracts/memory-api/raw-json/README.md)的固定响应 profile；原请求导出／256 KiB 行为、[API 0.1 校验](../../contracts/memory-api/README.md)和[静态公钥 ES256 验签](../../contracts/identity/supabase-es256/README.md)不变。身份断言的 `currentness_proven` / `authorization_granted` / `service_allowed` 仍为 false；不把它们改成授权结果。
- 源码核对发现 SDK 重试默认开启、响应经 `text()` / `JSON.parse()`，部分 404 会标准化。本模块显式两处 `retry:false`，并在 SDK 读取前收完/严格解析有界原响应，SDK 只读取重新编码后的有限 JSON；非 200 在 SDK 标准化前就失败。没有改 vendor 源码，也不声称完成全依赖安全审计。

公开包：[固定版本元信息](https://registry.npmjs.org/@supabase%2fpostgrest-js/2.119.0)。已检查安装包的 `src/PostgrestClient.ts`、`PostgrestBuilder.ts`、`fetchWithRetry.ts` 相关实现；lock 保留 npm integrity。只下载公开包，不查询项目/Auth/Secrets。

## 2. 私有调用接口与失败关闭

`await createReadRpcBackend(configuration)` 返回冻结 `{ dispatch(bytes, authorization, options?), createBody() }`。原 dispatch 行为不变；createBody 只返回冻结的 write／finish／abort collector，不接收 parsed 请求或认证回调。构造不调用凭据回调或 fetch。配置只接受以下数据属性，不能从请求/模型输出构造：

| 可信宿主配置 | 行为 |
|---|---|
| `origin` | 固定、规范化 HTTPS origin，无路径/端口/账号/query/hash；只到它的 `/rest/v1/rpc/read_dispatch`。不重定向、换源或发现备用地址 |
| `identity` | 原 ES256 factory 的 issuer/publicJWKS/maxTokenLifetimeSeconds/可选 clock；issuer 必须恰为 `origin + '/auth/v1'`。公钥在首个 await 前快照，不自动发现/刷新 |
| `credentials` | 每次验签后才调用的可信宿主函数，返回且仅返回 `{apiKey, gatewayToken}`；未实现真实 Secret 绑定，不读普通文件或环境。不向此接口传项目签名私钥 |
| `enabled` | **默认 false**，此时合法 get/search 返回 UNAVAILABLE、凭据/HTTP 0。代码内设 true 不是云端/配置/部署批准 |
| `fetchImpl` | 默认原生 fetch；测试注入。宿主/运行时/依赖属于 TCB，不是任意插件或恶意同进程代码的沙箱 |
| `timeoutMs` / `maxInFlight` | 默认 10,000 ms / 4；可分别配 1..60,000 / 1..16。只约束这个实例的本地工作，不是云端总配额 |

`dispatch` 的正文必须是宿主确认 **完整 EOF** 的 Uint8Array/Buffer；同步复制并复用原解码器，失败不借未接纳的 ID。独立 `authorization` 是调用用户的 Bearer，不能放在 JSON；可选 `{signal}` 仅供可信宿主取消本地等待。本模块不接收/证明 HTTP framing、原始 path/重复头、TLS 或上游代理来源，不能直接拿标准化 Request/Headers 补旧 ingress 证据。

`createBody()` 的分块接口、单次终止、凭据只在 finish 提供、共享工作额度及[宿主 framing／接收期限责任](RPC_REQUEST_STREAM.md#3-执行与容量不是两套后端)见独立说明；无 finish 的完整 JSON 仍不分发。collector 不自行证明 HTTP EOF，也不为接收阶段提供连接／超时／全进程限流，不借旧 HTTP suite 证明新链路已接上网络。

验签之后，只把 `{issuer, subject, session_id, issued_at, expires_at}` 交给 DB。**不把用户 JWT、JWKS、Owner/Actor 自报值、权限布尔值或网关凭据塞进记忆请求。** 验签不代替数据库当前性。搜索仅接受默认/唯一 active 状态；游标原样交 DB，不在这个实例里建立不可靠的进程内权威。

请求和响应都保留完整 DTO，不截记录、删引用或补造来源。非空 Source/Evidence/verification_at 与旧只读实现一样整条 UNAVAILABLE；candidate 等非 active 成功输出为 INTEGRITY_ERROR。这个受限 profile 不是完整来源授权实现。

### 出站与返回边界

- 固定 `POST`、固定 schema/function，参数仅为 `p_profile` / `p_identity` / `p_request`。schema/URL/方法/序列化正文/认证头/信号与预期不符则不发送；额外单次调用门防止意外 SDK 重试。无任意表查询、SQL、函数名、认证刷新、fallback 或自动重发接口。
- 用 publishable routing key + **独立的受限网关 JWT**；本地只检查 token 的有界/规范传输形状和 payload 中的精确候选 role，拒绝 `service_role` / `authenticated` / `anon` 等。**本地 role 解码不是验签或权限证明**；真正验证网关凭据及角色权限须由 PostgREST/PG 执行。它和用户 JWT 是不同凭据。
- 原生 fetch 设置 `redirect:error`、`credentials:omit`、`cache:no-store`、`referrerPolicy:no-referrer`、`Accept-Encoding:identity`。响应必须来自精确 URL、未重定向、HTTP **200**、JSON、no-store、无 content coding / Cookie / Preference-Applied，完整收到 EOF 后再发布。
- 请求原字节仍 ≤262,144；RPC 包装后仍 ≤266,240；**响应现为固定 1,048,576 bytes（1 MiB）**，复用原文件内私有共享 parser，不放宽请求或网关 JWT 的解码 profile。声明长度只接受无前导零的 1–7 位十进制正整数且 ≤1 MiB，有声明则 EOF 后核对实际长度，无声明仍逐块累计。超限／不匹配整条 INTEGRITY_ERROR；不截断。UTF-8、重复键、数值失真、尾随内容、结构预算、完整 schema、关联/目标/排序/查询/条数都保留；仅传输兼容，不是线上可用证明。
- RPC 正常执行可以在 HTTP 200 的 JSON 标量中返回相关联的原 API 成功/业务失败 DTO；这是私有 DB wire，不是公共 API 的 HTTP 状态规则。未来 HTTP 外壳仍须按冻结 manifest 发状态。网关 401/403/404、503/520、空/数组结果、异常/断流不能冒充业务 NOT_FOUND 或空搜索。
- 本地异常只变成固定 DTO：身份失败 UNAUTHENTICATED、管理搜索 FORBIDDEN、坏响应 INTEGRITY_ERROR、禁用/容量/超时/传输/凭据异常 UNAVAILABLE；不反射原始异常、上游错误正文、URL、token 或 SQL。完整相关联业务错误不改成成功。契约 `retryable` 字段不是本模块自动重试、清 pending 或改键的许可。
- 绝对单调期限覆盖验签、凭据回调、HTTP、EOF/解码和发布；回调迟到也检查。取消/超时不证明 SQL 回滚。本地执行 Promise 未结算时不提前释放实例容量，迟到结果不发布并尝试取消其 body；不能强杀 JS、保证任意自定义流配合、证明远端 drain 或全局静止，也没有网络发送/撤权原子性。

## 3. 具名候选 DB profile：尚未部署/验收

固定标识为 `supabase-https-rpc-read.v1-candidate`，不是“官方 SDK 等价于旧直连 PG”的声明。以下是未来实现/准入必须满足的边界，**不是实际云端角色/ACL 观察**：

| 身份/入口 | 候选映射与必须验证的保证 |
|---|---|
| PostgREST 登录 | 预期 `session_user=authenticator`，与旧 `pi15_gateway` / `pi1_probe_runtime_v1` 不同；目标实际值/成员关系未核，不能先改旧检查放行 |
| 事务调用角色 | 专用 `pi1_memory_rpc_gateway_v1`，不是用户 token 的 authenticated、anon 或管理员。网关 JWT 受控签发/轮换与 Supabase 实际兼容尚未实施；服务宿主不应持项目签名私钥 |
| 暴露入口 | 仅 `pi1_memory_rpc_v1.read_dispatch(p_profile text,p_identity jsonb,p_request jsonb)` 返回一个 JSON 对象；无表接口、旧 binder 或通用 set-context RPC。固定 profile/参数仍须 SQL 端验证 |
| Invoker/definer | 推荐外层 invoker 核精确事务角色/登录；内部必要的 definer 仅非登录、非 superuser/BYPASSRLS 的受限 owner，固定 search_path/全限定对象。不把 definer 的 current_user 混同事务角色 |
| 最小权限 | runtime 无表 DML/DDL/继承提权/任意角色切换；撤销 PUBLIC 默认 EXECUTE、核旧 schema 与所有可达入口，基表 RLS/所有权与 helper 授权共同核验。`Content-Profile` 不是权限边界 |
| 用户/当前授权 | 根据服务验签的 issuer+subject+session 元组查**当前**登记，派生 Owner/Actor/Client/destination/credential_epoch，核 scope/purpose/Grant/到期/撤销。网关 `auth.uid()` 不能冒充调用用户；请求/上下文/UUID 都不是 Grant |

**一次 RPC 必须完成整个数据库读取事务：** 验调用身份 → 绑定当前 backend PID/xid/login 与已核用户上下文 → 当前身份/Grant/Owner 状态 → get 或受限 search/游标核验 → 完整 DTO/来源支持检查 → 当前状态/epoch/时间边界复查 → 清理绑定 → 由 PostgREST 结束事务。不能把原 binder、查询、复查拆成多个 HTTP RPC，也不能依赖跨请求连接状态。不可见与损坏、NOT_FOUND 与缺函数、游标过期与撤权须保持原区别。分页还须绑定查询/过滤/limit、scope/purpose/destination、用户元组、凭据/policy/data epoch、时间转换与恢复代际；测试只检查转发，未实现这些 DB 检查。

**事务确认不伪造：** SQL 函数在 COMMIT 前返回，不能自己签一个 `committed:true` 充当提交确认。将来必须核 PostgREST 实际事务结束配置/版本及异常响应，排除强制 rollback/客户端偏好覆盖，再以该 profile 的完整 HTTPS 响应作为有明确前提的服务确认；它不是原生 PG `COMMIT` command tag。丢响应/超时没有未提交证明。当前仅只读适配，写入/幂等 receipt/未知提交结算未实现，九操作继续关闭。

**旧入口排除仍是停点：** 本模块不导入旧 executor/SQL/部署，也不创建第二个可服务入口；但这不证明现有云端执行者已撤销。正式准入前必须审核并排除旧凭据/入口的可达权限，完成未决工作隔离与所需独立当前头/恢复证据。此前仅查已知探针对象不存在，不等于全库/入口为空。没有执行撤权、drop、清 pending 或迁移。

## 4. 已执行验证与准确范围

最新请求分块单元的精确命令／21+14 方法与未运行边界见 [RPC_REQUEST_STREAM.md](RPC_REQUEST_STREAM.md#4-本次实际验证)；下方保留前置响应兼容与初版成绩，不混作本单元新结果。

### 本次固定 1 MiB 响应兼容

经有界依赖恢复批准，只从三份既有 lock 恢复九个必要包，禁 lifecycle／audit／fund，未升级或改六份 manifest／lock；没有安装 PG／Miniflare 或复原旧 RCD 证据。精确安装参数、白名单环境、四份直接相关 suite 与全部六项语法检查见[共享验证记录](../../contracts/memory-api/raw-json/README.md#5-复现与实际证据)。

Node v22.22.3，实际测试参数如下（仓库根；由无业务／凭据环境的白名单子进程运行）：

```sh
node --import ./contracts/identity/supabase-es256/network-guard.mjs \
  --test --test-concurrency=1 --test-reporter=tap --test-timeout=10000 services/memory-api/rpc-backend.test.mjs
```

**R01–R21：21 passed／0 failed／0 cancelled／0 skipped／0 todo，exit 0，1076.815235 ms**；stderr 0，signal/error=null，after hook 网络尝试 0。实际官方 SDK／原 jose／validator 未替换：R17 的 get/search DTO 各 >1,000,000 bytes，在跨旧上限的多块流中用七位声明长度和无声明两种路径保持完整；R18 的重复转义键／失真数字／坏尾部放在旧上限之后；R19 大 JSON 无 EOF 仍超时、取消且仅发一次；R20 保持请求字节上限／传输前拒绝；R21 保持长度规范、匹配与上限。原 R10 精确容量和额外一 byte 反例随固定响应 cap 到 1 MiB，原其余方法不删不降。

共享请求／响应方法与 Node 调用器结果另列，不把历史绿轮叠成新证据；未跑 PG／Miniflare／RCD、未受影响旧 suite、CI、真实网络／账号／数据库或部署。默认关闭、active get/search 与其余九操作禁用、全部身份／授权／registry／SQL 语义不变；不把超时说成远端 rollback，也不据此越过托管准入停点。

### 初版 R01–R16（历史，非本次重跑报告）

以下安装／开发失败／最后通过描述前置适配器原时点，保留历史而非本次依赖恢复或 21 方法的成绩。

新增 [rpc-backend.test.mjs](rpc-backend.test.mjs)，真实使用本次固定官方 SDK、原 decoder/validator 和原 jose 验签；测试临时生成不可导出的 ES256 私钥/合成用户 token，所有 `.invalid` HTTP 响应注入。网关凭据仅是故意未签名的测试形状，不是实际签发/验证。复用既有测试进程网络 tripwire，计数 0；不是 OS 隔离或平台级证据。

```sh
# 本轮新增包安装；仅公开 registry，禁 lifecycle/audit/fund，未重装原 Ajv/jose。
cd services/memory-api
npm install --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check rpc-backend.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check rpc-backend.test.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --test --test-reporter=tap --test-timeout=10000 rpc-backend.test.mjs
```

最终 **R01–R16：16 passed，failed/cancelled/skipped/todo 全 0，exit 0**。覆盖默认关闭/固定配置、一次 SDK get/search、严格输入/九操作关闭、真实验签拒绝、广权凭据误用、业务错误转发、404 标准化/重试阻断、严格完整响应、EOF/字节/断流、超时/未结算本地容量/迟到响应、取消/调度迟到、快照/凭据更新、来源失败关闭及发布前身份过期。

首轮实际 11 passed / 5 failed，失败均在新测试样本的 schema 前置断言：将 user_confirmed 的 evidence 留空、或给非 verified 样本单加 verification_at 都违反旧契约。修正**测试构造**为显式 observed/active 合成记录，并为验证日期反例配齐 tool_verified/evidence 后，保留原 schema/断言，完整 16 项通过；未降低公共契约。没有运行/改写旧 suite、PG harness、冻结报告或生成新机器报告。

独立复现还需要按原各自 lock 安装 `contracts/memory-api` 的 Ajv 和 `contracts/identity` 的 jose；本轮它们已存在。本模块跨目录复用 Node 的 fs/Buffer 校验路径，**不是可直接上传 Worker 的 bundle**；尚未决定另一家 Node 宿主，Cloudflare 主线不因此更换。

## 5. 下一步与云端停止点

> 本节“下一单元”保留初版适配器原时点的依赖叙述，不重新开启已交付的 SQL／registry／RCD 单元。本次响应兼容完成后先复审新 diff；真实托管准入与账号／权限／费用停点仍未通过，以 PROJECT_STATE 和上方后续说明为准。

下一单元应实现/验证上面的**单事务 DB 函数及身份/当前授权**，不是继续添加调用器或把注入响应算成后端完成。只有实际 DB/RPC 合成集成，才能证明权限/撤销/分页/事务语义；本轮尚无这项证据。

真实接通前集中明确目标、影响、验证和失败关闭方案，取得必要的更广 ACL/入口核对、受控网关凭据/签发、新角色/函数、Data API 开关/暴露面、Secrets 和部署决定；此前一次元信息许可已消费，不因连接器可用而续期。Data API 当前状态仍未知且未改，旧 Worker20 / Vercel12 不转作本路径许可。本轮只有公开包安装和仓库开发，无云端请求/SQL/Auth/账号/账单/秘密访问或资源/费用/部署，Start/个人站点不变。

[云本决策与权限边界](../../docs/architecture/PI_1_CLOUD_LOCAL_ARCHITECTURE_DECISION.md#7-后续核对精简部署但不省略必要保护)、[当前状态](../../PROJECT_STATE.md)仍有效。独立加密备份、E01/E03/E04/E07、删除/撤权防复活、旧执行者排除与完整运营成本没有被 SDK 取代；真实服务、恢复和 PI-2 继续关闭。
