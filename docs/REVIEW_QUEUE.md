# 待复验清单（三家共用）

规则见 `AGENTS.md` 的“三家协作”：先合后验。每合一份在“待复验”加一行；任何一家开工先挑别家的一两条验掉，
在那个 PR 下按 `docs/TRIPARTITE_REVIEW.md` 的模板留言，没问题挪到“已验”，有问题开修复 PR。

## 待复验

| PR | 谁做的 | 改了什么 | 重点看 |
|---|---|---|---|
| #320 | ARENA | TOP_AGENT〇-3 工具瘦身：`yuandai/toolbox.py` 常驻 20 个，其余内置工具收进 13 组（每组写“什么时候用”）+“拿哪个工具”；`yuandai/tools.py` `lazy_groups` / `open_mentioned` / 直接调用顺手打开；`yuandai/agent.py` 打开的组同一段对话里一直开着、问模型前打开程序点名的组 | 云端 `docs/cloud_checks.sql` 第 21 条：“未知工具”和 `open_tools` 报错有没有变多，search_chats / start_command / list_ventures 的任务数有没有掉（掉了说明她不知道去打开） |
| #319 | ARENA | TOP_AGENT〇-2 话要有凭证：`yuandai/honesty.py` 的 `unbacked` 把“记下了 / 测试过了 / 改好了 / 做完了”各对一类凭证（记录 / 跑过 / 改过 / 用过工具），对不上回答前提醒一次并附这一轮实际做过的；`yuandai/agent.py` `_turn_log`；计划没做完时让计划那条先问；`tests/test_honesty.py` 用云端真句子 | 云端 `answer.evidence_check` 每天几次、抓错的多不多（`docs/cloud_checks.sql` 第 20 条看 found 原话）；“写好了”等不查的说法有没有漏掉真问题 |
| #318 | ARENA | #317 的发布前 Windows 测试挂了：`packaging/should_build.sh` 只认 `packaging/exam_gate.py` 退出码 3 才不出包，`EXAM_GATE=off` 测试不连网；`tests/test_packaging.py` 验 0/1/3/127 | 公开仓库这次 Windows 全量是不是全过、0.17.0 出没出 |
| #317 | ARENA | TOP_AGENT〇-1 场景考试进发布关卡（高风险：发布流程 + 云端，他看过顺序后说“继续”）。`yuandai/exam_auto.py` 新版本装上后空闲时只用免费云端模型考记忆考试，`exam.memory` 事件传云端；`packaging/exam_gate.py` 由 `packaging/should_build.sh` 调，经匿名可调、只给分数的 `pi_exam_scores`（`memory/supabase/migrations/20261206100000_pi_exam_scores.sql`，已上线）比前 3 版，掉 15 分以上不出包 | 公开仓库 check 日志里是不是打出“记忆考试”提示（说明匿名调用通了）；他电脑上第一次自己考有没有用到付费 / 本机模型；免费额度会不会被考试耗掉影响她白天 |
| #316 | ARENA | 他 12-06：模型根本跑不起来，每件事都“超过上下文 16384”。`yuandai/local_brain.py` 开引擎前建好聊天存档文件夹（`--slot-save-path` 要求已存在，以前没建导致一路设置全起不来、退到上下文写死 16K 的基本参数）；基本参数也按 `ctx_floor` 开上下文；`LAUNCH_V` 让旧记下的基本参数再试一次完整设置；`yuandai/models.py` 本机“放不下”的报错改成说清上下文开短了 | 他电脑上更新后引擎命令是不是带 `--fit-ctx 65536`（或基本参数也是 `-c 65536`），游戏任务能不能跑完；Q4_K_M 33.6 GB 在 32 GB 内存上开 64K 上下文会不会挤 |
| #315 | ARENA | 他 12-06：Q4_K_M 和 IQ3_S 她说“能力差不多”挑了快的；量化在模型页看不到。`yuandai/local_brain.py` 量化按位数连续打折（`quant_keep`），能力优先时够快的里面不分档直接比能力，`worth_going_back` 能力优先时换回更强的，`PICK_V`=6；`quant_label` 按文件名写量化；`yuandai/webui/app.js` 模型页顶上加量化胶囊 | 他电脑上重挑后是不是 Qwen4-35B Abliterated Q4_K_M（15 tok/s）；别的电脑上会不会为了能力高一点点换到明显慢但仍 ≥10 tok/s 的模型（按他的规则这是对的，留意他的反馈） |
| #314 | ARENA | 他 12-06：每句第一次都从头读、慢。查到几乎都是引擎刚重开后的第一句（`start`）。`yuandai/brain_slot.py` 关引擎前先存聊天那段（`before_stop`），存档按模型 + 缓存设置分开、最多留 2 份；`yuandai/local_brain.py` `stop` 里调用 | 他电脑上远黛更新 / 试设置后第一句是不是几秒读回（设置页 `slot.restores` 涨）；存档在 `data/brain/slots/` 最多两份、占多大 |
| #313 | ARENA | 他 12-06：“我没要求过一句 150s，不都是看 tok/s 吗”。去掉 `ABILITY_WAIT`，能力优先按 `USABLE`=10 tok/s 挑模型、判断太慢（`yuandai/local_brain.py` `rule` / `slow`），试新模型不再因为快 20% 换成弱的；`PICK_V`=5 重挑一次；理由文字不再出现“比你能等的久” | 他电脑上重挑后还是不是 Qwen4-35B（16 tok/s）；没实测的估计速度偏高时会不会先挑一个其实不到 10 的强模型（测完会按实测换） |
| #312 | ARENA | 本地模型页第 3 批：每句聊天记进当天的账（`yuandai/local_brain.py` `_note_day` / `speed_days`，只留 7 天），页面画最近 7 天写 tok/s 曲线（10 tok/s 虚线、换模型那天竖线）；换了模型答的那句回答下面写明原因（`yuandai/agent.py` `_swap` → `stats.swap`） | 本机日期跨天时是否记对；`switched` 判断（一天用了两个模型也算）是否合理；swap 只取答话那一步的换模型、不含检查那一步 |
| #311 | ARENA | 他 12-06：本地模型页“更多细节”去掉和上面重复的，分四组（要注意的 / 为什么这样跑 / 读过的能不能接着用 / 她自己做的）；体检“你可以做的”不再叫他关程序（`yuandai/local_brain.py`）；顶上换模型面板高度跟着窗口、模型列表自己滚（`yuandai/webui/app.js` `fitSwitcher`）；③④ 影响能力不做（`docs/PLAN_BRAIN_PAGE.md`） | 分组标题是否好懂；有没有该留却被去掉的条目；矮窗口（≤700px）下面板能不能滚到底 |
| #310 | ARENA | 他 12-06 第四问回“做”①②：本机大脑只开一路时，聊天那段被检查 / 后台的事挤掉前存到硬盘、下一句读回来（`yuandai/brain_slot.py`，模型放不下显卡时 `--cache-ram 0`）；记这次聊天、整理记忆、过日子、从弯路里学、自己出题等他停下 3 分钟再发（`yuandai/models.py`）；重读原因多了 evicted | 真机上 llama.cpp 存 / 读混合结构模型（带 checkpoints）是否都成功、一次几秒；`--cache-ram 0` 后内存是否真的空出来；DEFERRABLE 里有没有漏掉 / 不该等的 |
| #309 | ARENA | 他 12-06：回答下面按他说的顺序 `共 N token · 用时 · tok/s · 模型`，ⓘ 里去掉上面已有的（速度、token 解释），小面板三格同一个顺序；内存 / 显存不够时只说发生了什么，去掉所有“关掉程序”的话（`yuandai/local_brain.py`、`yuandai/models.py`、小面板、本地模型页） | 还有没有别处在叫他关程序；ⓘ 里剩下的几行是不是都有用 |
| #308 | ARENA | 他 12-06 看了 v0.13.0：回答下面改成 `tok/s · 共 N token · 用时 · 模型`（去掉“等了 / 共”和第一个字的颜色档）；顶栏小面板重排（三格 速度 / 上一句 / 上下文，程序列表进鼠标提示）；本地模型页挪到“模型”下；上网卡片重画时留着点开的；摄像头组件在装好的程序里装到 `%LOCALAPPDATA%\YuanDai\components`（`yuandai/paths.py` 的 `extras_dir`，更新时安装包会删 `app\python`） | Windows 装好的程序里点一次“安装摄像头组件”后更新一版，还认不认得；`--target` 装的 opencv 用自带 numpy 能不能 import；总 token 在多步工具的一句里是否合理 |
| #307 | ARENA | 他 12-06：选了本地却用了云端。原因①话里有“项目”判成复杂换云端、没说；②点继续时程序写的进度说明被当成他的话判（已修，按任务开头那句判）。换了在那句下面写明；顶栏小面板加“复杂的事换更强的模型”开关（`auto_stronger`，同步）；内存不够时按她模型的工作集写“约 X GB 不在内存里、从硬盘读回”；温度说明改大白话；`workbench.finish()` 不合并 `_patch*` / `tmp_*` / `*.log`；工具参数别名 `ARG_ALIASES`；按他的“你做吧”加回“说做了的事要对得上工具记录”（`yuandai/honesty.py`） | 开关关了以后要紧的事（发邮件、删东西）也真的不换；工作集在 Windows 上和任务管理器对得上；加回的检查会不会把真做了的事误问 |
| #306 | ARENA | 本地模型页第二批：顶栏小面板（写 tok/s、等多久、上下文 + 显卡 / 内存分开各写用了多少，分 模型 · 别的程序 · 空）、本地模型页重排（三个大数、显卡内存、试过的设置、最近发生的，长说明收进“更多细节”）；`LocalBrain.machine()` + `GET /api/brain/machine`（`yuandai/api/brain.py`） | 显卡“用了”优先用 Windows 的显存数据、没有时按开模型时空着多少估，对不对；小面板 / 页面关了以后轮询是不是真的停 |
| #305 | ARENA | 清理仓库（他 12-06 说可以删）：删掉没有引用的废案和旧截图 163 个、约 55 MB（房子旧渲染、改版前后截图、没选上的原型和图标方向、旧星图截图），四份远黛写的文档挪进 `docs/archive/her-notes/` | 有没有误删程序、安装包、文档还在用的文件（安装包读 `design/alaxee-kit/brand`、UE 技能读 `bedroom_scene_info.json`，都留着） |
| #304 | ARENA | 本地模型页第一批（`docs/PLAN_BRAIN_PAGE.md` 第六节）：每条回复下面“写字速度 · 等了多久 · 共用时 · 模型 ⓘ”（`yuandai/models.py` 的 `stats_brief`，本地用 llama.cpp `timings`、云端用 usage 估并标“约”），顶栏胶囊带速度、写的时候实时跳；读进度条写“还要约 N 秒”；界面外观加开关（默认开，随账号同步）。测试 `tests/test_run_stats.py` | 多次问模型时速度按写的 token 加总 ÷ 写的时间加总对不对；对话记录多了 `stats` 有没有漏进发给模型的上下文（`plain_context` 只取 role/content） |
| #303 | ARENA | 只改文档：`docs/PLAN_BRAIN_PAGE.md` 第六节加“速度的颜色”（写 tok/s：<10 红、10–25 橙、25–50 绿、≥50 蓝；第一个字：≤3 秒蓝、3–10 绿、10–30 橙、>30 红），草图 `design/ui/brain-plan/plan-v3-chat.jpg`、`design/ui/brain-plan/plan-v3-settings.jpg` | 分档理由（中文看字约每秒 6~8 token、云端常见 50+ tok/s）说得通不通 |
| #302 | ARENA | 只改文档：`docs/PLAN_BRAIN_PAGE.md` 第六节换成第三版（按用户最关心的排：写 tok/s 第一；对话页回答下面一行、等的时候直接写还要多久、顶栏按钮 tok/s + 小面板显卡内存分开；“时间花在哪”收起来），草图 `design/ui/brain-plan/plan-v2-chat.jpg`、`design/ui/brain-plan/plan-v2-settings.jpg` | 草图里的数字和第六节说的数据来源对得上：`yuandai/models.py` 的 `prompt_progress`、`yuandai/agent.py` 的 `on_progress` |
| #301 | ARENA | 只改文档：`docs/PLAN_BRAIN_PAGE.md` 加第六节“运行数据放在哪”（顶栏胶囊 + 小面板、每条回答下面、本地模型页三层）和第七节“怎么挑模型”（先看能力，写 ≥ 约 10 tok/s 算能用）；草图 `design/ui/brain-plan/plan-1-everywhere.jpg`、`design/ui/brain-plan/plan-2-settings.jpg` | 第六节说的“数字已经在记”是否属实：`yuandai/models.py` 的 `ttft_ms` 和 timings、`yuandai/local_brain.py` 的 `note_turn` |
| #300 | ARENA | 只改文档：最强 agent 剩下的顺序记进 `docs/TOP_AGENT.md` 第〇节（他：“先记下来，防止后面遗忘”）；本地模型页改版 + 提速方案 `docs/PLAN_BRAIN_PAGE.md`，草图 `design/ui/brain-plan/brain-mock-1.jpg` | 方案里引用的云端数字（每句约 2.7 万词、新读约 1.8 万）对不对：`pi.task_events` 里 `machine.brain` 的 `live` |
| #299 | ARENA | 星海动起来（他：“对就是这个效果，后面装饰的星海也动起来，现在的动态不够，速度也慢”）：星海 6 分钟一圈（原 33 分钟）、点开后 5 分钟绕一圈；背景几层远星近快远慢地转、转轴错开，闪得明显；星尘绕原位飘；星呼吸更明显；隔 3~9 秒上半边天划过一颗流星（放在星云后面）；减少动态效果时都停。截图 `design/ui/fix-1205b/sea-meteor.jpg` | 他电脑上看动得够不够、会不会晕；点星时星在转，镜头还跟得住 |
| #298 | ARENA | 0.10.1 第一次发布 Windows 测试红了一个：`test_memory_exam_runs_from_the_same_page` 只等 5 / 10 秒，发布机慢、大考没跑完就去读报告，读到上一份（KeyError: 'crowd'）。改成等到跑完、最多 2 分钟。只改测试 | 下一次发布前测试这条不再红 |
| #297 | ARENA | 星海重新做好看（他：v0.9.1 不好看、没感觉）。根子是伪随机两个方向几乎成正比，星排成斜线和怪形状，`hash` 加 fmix32 打散（3D、2D 两份）；星按屏幕像素定大小、有亮有暗，光晕星尘淡下来；平时只显短线，点开只留它的线；回到星海卡片不再自己弹出；两片转到一起名字不再叠成乱码。截图 `design/ui/fix-1205b` | 他电脑上看整片是不是一颗颗清楚的星、有星海的感觉；转一圈名字不叠；`tests/test_starmap_webgl.py::test_stars_scatter_not_line_up_and_labels_dont_pile` |
| #296 | ARENA | 远黛自己的模型路由第一步（`docs/PLAN_ROUTER.md` 第 0、9 条）：magpie 头里的真实模型、账号、首字时间记进 `model.responded` 和 她的接口记录；能力分（`yuandai/router/rank.py`，名字 + 实测 + 检查员对错）；后备里弱的排最后；判档（`yuandai/router/grade.py`）要紧 / 复杂的问第一句前换更强的，没设复杂任务模型时从“最近用过”挑免费、稳、分高的（`yuandai/router/pick.py`），收费的不自动用 | `tests/test_router.py` 的判档例子有没有误判（加你见过的话）；`pick.stronger` 条件是不是太松 / 太紧；他电脑上 `model.responded` 有没有 served |
| #295 | ARENA | 星海重做（他：框挡住后面、要上一颗 / 下一颗、没有星海的感觉、没有核心宗旨）。宗旨：一片星海，“关于你”在正中，四片星云围着、高低远近错开；颜色 = 哪类，离中心远近 = 多久以前，亮度 = 多新多重要；去掉几何形状和骨架线；星云按体积长、光晕按密度淡，不成一团光。卡片靠右、可收成一行，带上一颗 / 下一颗，镜头 setViewOffset 让星落在空地正中。另带 `docs/PLAN_ROUTER.md` | 他电脑上 300 多颗时远看是不是一团光；点星后星是不是在卡片左边的正中；上一颗 / 下一颗到头变灰 |
| #294 | ARENA | 记忆补一句“什么时候该想起它”（`memory_cues.py`，他定的回填：后台免费模型、不设预算、存本机不改原文和云端）。挑进提示、`search_memory`、动手前对规矩的关键词都在这句里也找；索引跟着记忆服务走，练习用的临时记忆不会盖掉他的。#293 那个 Windows 偶发：测试没过时把看到的情况写进报错 | 补的句子像不像人话、会不会把不相干的记忆拉进来（他电脑上数据文件夹 memory 里的 cues.json 抽几条看）；`test_her_prompt_finds_the_memory_through_the_cue_when_words_do_not_match` |
| #293 | ARENA | 0.9.0 那次 Windows 发布前测试红了一个：`test_she_practices_learns_a_lesson_and_it_can_be_undone` 抢跑（`evolve.studied` 在 study 返回后才写，测试马上读差一步）。改成等它写进去，最多 5 秒。只改测试 | 下一次发布前测试全过、标题是“远黛 0.9.0” |
| #292 | ARENA | 审查之后：① 动手前对规矩补缺口——命令、代码、文件类工具（PowerShell、run_command、cloudflare 执行、网页里跑代码、SQL）看这一次在做什么，在改东西的才对规矩（`precheck.change_in`，规则拿云端 7 天真实调用核过）；同一工具不同动手各对一次。② `packaging/VERSION` = 0.9.0（他同意；过渡版他已装上 .1013）。③ 合并前关卡 `pre-merge-gate.yml` 接替 #275（ubuntu、锁定版本、只读、同 PR 只跑最新）。④ #281 的进化路线原文搬到 `docs/EVOLVE_ROADMAP.md` | `tests/test_obstacles.py` 里 `CHANGE_CASES` 有没有误判（加你见过的命令）；下一版标题是不是“远黛 0.9.0”、他电脑上能不能自动更新上去；这个 PR 上 pre-merge-gate 跑没跑、绿没绿 |
| #288 | ARENA | 他反馈房间页下面超出屏幕却滚不动：原来只有记忆 / 设置 / 任务三页点名能滚，改成除了对话每一页都能滚（`tests/test_webui_feel.py` 守住）。顺带修了截图里看到的：她自己上网没去成以后每分钟重试、房间页一条条排满——现在等半小时再试，同样原因合成一条“试了 N 次”，出错原文只留前面那句人话（`outing.py` `FAIL_GAP`） | 他电脑上房间页往下滚到“让她现在上网”；断网一会儿，房间页只多一条“没去成” |
| #290 | ARENA | 他说 3D 星海不如原来 2D 好看、没有星海的感觉、转的方向怪：底色换成 2D 那套紫色渐变（跟着时段），星照 2D 画（同色光晕 + 光 + 白芯 + 细光芒），每片底下一团同色星云、顺着形状撒星尘，整片底下一层银河盘；五片铺成一个盘、镜头斜着往下看，从上往下看逆时针转、旋臂顺着逆时针往后拖；星域名字写回天上（“关于你 · 31”，点名字飞过去），左下角那一列去掉。推近时星尘和星云自动淡掉（`tests/test_starmap_webgl.py` 守住方向和画法） | 他电脑上打开记忆星海：紫色底、彩色星云和星尘；盯一会儿看是不是逆时针；点一颗星飞进去能看清 |
| #291 | ARENA | 纠正 #290：他要的是 3D 星海、只是星星观感像 2D，#290 把五片铺成一个盘从头顶往下看，看着就是一张 2D 图。改回立体：五片散在空间里高低远近都错开，旋涡盘、光环各自斜着、看得出前后，晶簇是两层球壳，聊过的事是前面蜿蜒的河，整片裹在立体星雾里；镜头只微微从上看。星星画法、星云星尘、紫色底、逆时针转都保留；叠在一起的光调淡，不糊成白团（`test_sea_looks_like_the_2d_map_and_turns_counter_clockwise` 守住“是立体的”） | 他电脑上打开星海：正面看有远近、拖着转一圈每片从侧面看是立体的；星星还是彩色光晕 + 白芯 |
| #286 | ARENA | 他问“重装后会不会退化”：复查同步，补上网站经验、“一直记着”的那份（含他提醒过一次的）、技能来源；防漏测试改成绕路的路径也认（马上又抓到 skills-history）；改掉两条不属实的“云端另有一份”。`memory_core.CoreIndex` 文件被同步换了会重读。星海去掉“跟随”按钮和卡片上的 ×（回去只留“← 回到星海”），提示改短 | 两台电脑：A 上她记一条网站经验、被提醒一次，B 同步后有没有；星海上点开 / 拖动 / 再点同一颗，跟随对不对 |
| #285 | ARENA | 主人 #284 之后定的两件：① 同步要全——技能（整个文件夹）、做事方法、提醒跟着账号走，`data` 里每一样都在 `cloud_settings.SYNCED` / `NOT_SYNCED` 里写清（测试扫全部代码，漏一样就红）；`reminders.py` 文件被同步改了会重读。② 记忆星海就是记忆星图：去掉开关，有 WebGL 就用星海、没有退回 2D；three 第一次打开记忆页才加载；照豆包原型补“← 回到星海”、五片星域和颗数（点一片飞过去）、右键拖动转向、提示文字；摘掉换回 2D 后残留的监听。高风险（技能 / Key 同步）：他原话“做” | 两台电脑各装一个技能后同步，两个都在（不是一个盖掉另一个）；他电脑上右键拖动是不是“站在原地转头”；没有显卡加速的电脑是不是还是 2D 星图 |
| #284 | ARENA | 主人 12-05 定的几件：设置同步冲突要本机确认（`yuandai/cloud_settings.py` `ASK_ON_CONFLICT`：Key、MCP、平台两边都改过时等他点“用这台 / 用云端”，右上角“要你做的事”）；本机删掉的记忆留 30 天可找回、过期彻底删（`yuandai/memory.py` `PURGED_DAYS`，记忆页“最近删除”）；练习 / 考试不能上网（`yuandai/evals.py` `needs_web`）；2D 星图关系线改直线；`docs/TOP_AGENT.md` 收了另一家进化方案里核对属实的部分。高风险（删除、同步 Key / MCP）：他原话“这个可以有”“这个做”，按 `AGENTS.md` 已授权 | 两台电脑同时改 MCP 后看是不是只问不盖；删一条记忆后“最近删除”里能找回；过 30 天的会不会真没了（`tests/test_memory_purge.py`） |
| #283 | ARENA | 顶级 Agent 第一批：`obstacles.py`（同一类坎第 3 次叫停，第一次撞查记忆）、`precheck.py`（收不回来的工具先对他立过的规矩，一个任务一个工具最多拦一次）、`tests/test_guards.py`（迁移授权、规则引用、提示字数）；进度 `docs/TOP_AGENT.md` | 坎的分类会不会误认（`test_classify` 里加你见过的原话）；拦一次会不会挡住正常干活（看云端 `cloud_checks.sql` 0e 的 precheck.held）；高影响名单漏没漏 |
| #282 | ARENA（接豆包 #280） | 记忆星海（真三维）接进仓库，默认关，记忆页“星海/星图”按钮切换。复查修了 9 处：点星镜头最多转 179°（绕到背面）、每颗星都长十字光芒、换回 2D 时整片黑、显存泄漏、改过的记忆点开还是旧的、← → 没关系线就不动、减少动态效果时还在呼吸、按钮压在关闭按钮上、看不见的球挡点击 | 他电脑上打开星海：点不同星域的星，镜头不转、停在正中；`tests/test_starmap_webgl.py` 12 条 |
| #278 | ARENA | 每日体检 + 运行账本（`checkup.py`）；版本号规则（过渡版，`packaging/version.py`）。出包流程的改动有他“版本号用这套规则”的授权 | 体检门槛对不对（`cloud_checks.sql` 0b 对照）；`ci.ps1` 定版本号那段在 Windows 上真跑通（看这次发布的标题）；`version_key` 新旧号比较 |
| #277 | ARENA | 星海复位 / 再打开时不再飞速旋转（转角只走近路）；方案 `docs/PLAN_AGENT_CORE.md` | `starmap.js` tick 里两行转角处理；`test_reset_after_long_follow_does_not_spin` |
| #276 | ARENA | 界面文字两批复查补漏；Key 提示改成实话；记忆星图镜头不再“往前推又往后跳” | `starmap.js` 的 `glide`：滚轮、点星、飞到一半换一颗；`tests/test_starmap.py::test_camera_does_not_push_then_jump_back` |
| #274 | ARENA | 本机朗读装好了就认出来 | 他电脑上装好 VoxCPM2 后设置页是否显示“已经准备好” |
## 等主人家改完再验

| PR | 谁做的 | 卡在哪 |
|---|---|---|
| #272 | 远黛 | Draft；建议补：旧 Draft 留下的三个缺口（.gitignore、A33 测试、最小权限）列进待验项 |

## 已验

| PR | 谁做的 | 谁验的 | 结论 |
|---|---|---|---|
| #271 #273 | ARENA | Cline | 已验：本地离线跑 `tests/test_memory_newest.py`（以新的为准、只留最新、旧标“被更新的改动替代：”不删、restore 找回）、`tests/test_memory_core.py`（常记着/填表资料 `is_profile`）、`tests/test_memory_purge.py`（30 天可找回），27 passed、2 skipped；Python 逻辑与 `memory/supabase/migrations/20261205140000_pi_memory_newest.sql` 标记一致（`test_sql_marks_match_python`）。云端迁移已上线，Supabase 只读查询需凭证，本地无法查云端，其余逻辑已闭环。 |
| #268 | 豆包 | ARENA | 可合，已合（`/openapi.json` 修好，166 条 path） |
| #266 | 豆包 | ARENA | 可合，已合（记忆接口拆出，架构守门测试） |
