-- 开发者每次动手前先跑这几条（Supabase 项目 tctpvythljtfetyeyelc，只读）。
-- 2026-12-04 他说：“有很多 bug 不能光靠我反馈，工作量太大了，我还得一项一项去验证。”
-- 所以：毛病先从云端记录里自己找，修完再从云端记录里确认没再出现；不让他一条一条报、一项一项验。
-- 结果太长会被截断：用 left()、count、distinct on。

-- 0. 每日体检（12-05，yuandai/checkup.py；三家开工第一件事）。
-- 0a. 她自己算的那份（新版每天发一条 checkup.daily）：overall 不是 ok 的先看 items。
--     最近一条超过 26 小时 = 她没开、没登录，或者同步坏了（再看第 1 条）。
select ts, data->>'version' version, data->>'overall' overall, left(data->>'summary', 300) summary
from pi.task_events where type = 'checkup.daily' order by ts desc limit 5;
-- 0b. 云端自己算（不依赖她装没装新版）：按天看那几项比率，门槛和 checkup.py 一样。
--     failed ≥5% 注意、≥15% 出问题；abandoned ≥15%/25%；fallback ≥20%/40%；verified <70%/50%；mem_used <95%/80%。
with t as (
  select task_id, min(ts)::date d,
    bool_or(type = 'task.started') st,
    bool_or(type = 'task.started' and jsonb_array_length(coalesce(data->'memories', '[]'::jsonb)) > 0) mem,
    bool_or(type = 'task.completed') done, bool_or(type = 'task.failed') failed,
    bool_or(type = 'model.abandoned') aband, bool_or(type = 'model.fallback') fb,
    bool_or(type = 'tool.called') tools, bool_or(type = 'verification.finished') ver,
    count(*) filter (where type = 'tool.called' and data->>'name' = 'remember') rem,
    bool_or(type like 'cap.%' and data->>'outcome' = 'failed') cap_failed
  from pi.task_events where ts > now() - interval '7 days' group by task_id)
select d, count(*) filter (where st) tasks,
  round(100.0 * count(*) filter (where st and mem) / nullif(count(*) filter (where st), 0)) mem_used_pct,
  round(100.0 * count(*) filter (where st and failed) / nullif(count(*) filter (where st), 0)) failed_pct,
  round(100.0 * count(*) filter (where st and aband) / nullif(count(*) filter (where st), 0)) abandoned_pct,
  round(100.0 * count(*) filter (where st and fb) / nullif(count(*) filter (where st), 0)) fallback_pct,
  round(100.0 * count(*) filter (where tools and done and ver) / nullif(count(*) filter (where tools and done), 0)) verified_pct,
  sum(rem) remembered, count(*) filter (where cap_failed) cap_failed
from t group by d order by d desc;
-- 0c. 运行账本里的失败（cap.*，12-05 起）：哪个本事、什么原因。原来这些都是悄悄退回、谁也看不到的。
select type, left(data->>'why', 160) why, data->>'version' version, count(*) n, max(ts) last
from pi.task_events where type like 'cap.%' and data->>'outcome' = 'failed' and ts > now() - interval '7 days'
group by 1, 2, 3 order by n desc limit 20;
-- 0d. 过渡版装上没有（版本号改成 0.9.0 之前要先确认，packaging/version.py）：他正在用的版本里有没有 2026.1205 以后的。
select data->>'version' version, max(ts) last from pi.task_events
where type = 'task.started' and ts > now() - interval '3 days' group by 1 order by last desc limit 3;

-- 0e. 撞坎和动手前对规矩（12-05，obstacles.py / precheck.py）：每天每类坎撞了几次、几次撞到第 3 次被叫停、
--     几次动手前被拦下对规矩。stop 多的那类坎 = 该写进技能或问他要个办法的地方。
select ts::date day, type, coalesce(data->>'kind', data->>'name') what, count(*) n
from pi.task_events where type in ('obstacle.hit', 'obstacle.stop', 'precheck.held') and ts > now() - interval '14 days'
group by 1, 2, 3 order by 1 desc, 4 desc;

-- 1. 他跑的是哪一版、最近一次有记录是什么时候（太久没记录 = 没在用，或者同步坏了）
select data->>'version' version, min(ts) first, max(ts) last, count(*) tasks
from pi.task_events where type = 'task.started' and ts > now() - interval '14 days'
group by 1 order by last desc limit 5;

-- 2. 程序自己出的错（diagnostics.py；meta.source = 'program'，一天一条）：每种错出了几次、哪一版
select t.task_id, e.data->>'where' "where", left(e.data->>'message', 160) message,
       e.data->>'version' version, (t.meta->'counts'->>(e.data->>'sig'))::int times, e.ts
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'program.error'
order by e.ts desc limit 50;

-- 3. 工具出错排行（最近 3 天）：按工具和错误开头归类；网站本身的（403、点不到）不算程序毛病
select data->>'name' tool, left(regexp_replace(data->>'result_preview', '\s+', ' ', 'g'), 140) err,
       count(*) n, max(ts)::date last
from pi.task_events
where type = 'tool.finished' and (data->>'ok') = 'false' and ts > now() - interval '3 days'
group by 1, 2 order by n desc limit 40;

-- 4. 一调用就崩的（参数不对、未知工具、TypeError/KeyError…）：多半是代码写错了
select data->>'name' tool, left(data->>'result_preview', 200) err, count(*) n, max(ts) last
from pi.task_events
where type = 'tool.finished' and (data->>'ok') = 'false'
  and (data->>'result_preview' ~ '参数不对|执行失败|未知工具|Error:|Traceback')
  and ts > now() - interval '7 days'
group by 1, 2 order by n desc limit 30;

-- 5. 模型和任务失败
select type, left(coalesce(data->>'error', data->>'reason', data::text), 160) why, count(*) n, max(ts) last
from pi.task_events
where type in ('model.failed', 'task.failed', 'task.timed_out', 'stepback.failed') and ts > now() - interval '7 days'
group by 1, 2 order by n desc limit 20;

-- 6. 赚钱项目：每个项目做了几次、多少步、最后一次是什么时候
select meta->>'source' project, count(*) sessions, sum((meta->>'tool_calls')::int) tool_calls, max(updated_at) last
from pi.tasks where meta->>'source' like 'venture:%' group by 1 order by last desc;

-- 7. 语音杂音被当成一句话（“.”“Mm.”“Hm.”）：2026-12-05 起应该一条都没有
select goal, count(*) n, max(started_at) last
from pi.tasks
where task_id like 't2%' and started_at > now() - interval '7 days'
  and (goal ~ '^[[:punct:][:space:]…。，、！？]*$' or goal ~* '^(m+|h+m+|u+h+|u+m+|e+r+|a+h+)[.。!?]*$')
group by 1 order by n desc;

-- 8. 喊名字叫醒：每天叫醒了几次、叫的哪个名字（diagnostics 里 kind = wake 的记录，次数在 meta.counts）
--    叫醒以后半分钟内没有任何语音任务的，多半是误叫（误叫多了调 wake.py 的门槛）
select t.task_id day, e.data->>'message' what, (t.meta->'counts'->>(e.data->>'sig'))::int times, e.ts first_at
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'program.error' and e.data->>'kind' = 'wake'
order by e.ts desc limit 30;

-- 本机大脑现在怎么样（2026-12-02 起，machine.brain：放在哪、多快、谁占着显存内存、找到的模型、朗读占不占显卡）。
-- 他要把语音腾出来试本机模型能不能日常用：挑模型、调设置照这个看，不用他截设置页。
select e.ts, e.data->>'version' v, e.data->>'status' status, e.data->'model'->>'path' model, e.data->>'profile' profile,
       e.data->'placement' placement, e.data->'speed' speed, e.data->'chat_turns' chat, e.data->'gpu' gpu,
       e.data->>'ram_free' ram_free, e.data->'voice' voice, e.data->'checkup' checkup
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain'
order by e.ts desc limit 10;

-- 9. 远黛本身第三项“听懂再做、做完直说”（docs/PLAN_YUANDAI_SELF.md）怎么算成：
--    新版装上以后，他不再问“为什么明天…”、不再说“别往本地写 / 我不看本地”；
--    她用 promise_later 往后推的，每件都带着说得通的 why_later（tool.called 里的 arguments；工具不收的看 tool.finished 的 ok）
--    基线（改之前）：12-01 13:20、12-01 14:45 两次“为什么是明天…”，12-03 11:16 一次“不要老往本地写”
select to_char(started_at, 'MM-DD HH24:MI') t, left(goal, 120) what_he_said
from pi.tasks
where task_id like 't2%' and started_at > now() - interval '7 days'
  and goal not like '（这条不是他发的%'
  and goal ~ '(为什么(又|要|是)?(明天|晚点|回头|过两天)|拖一拖|别往本地|不要.{0,6}本地.{0,6}写|本地的东西.{0,10}看的比较少|找.{0,4}路径)'
order by started_at desc;

select to_char(e.ts, 'MM-DD HH24:MI') t, e.data->'arguments'->>'what' what, e.data->'arguments'->>'why_later' why_later,
       coalesce(e.data->'arguments'->>'at', e.data->'arguments'->>'in_minutes', e.data->'arguments'->>'after_job') due
from pi.task_events e join pi.tasks t using (owner, task_id)
where e.type = 'tool.called' and e.data->>'name' = 'promise_later' and e.ts > now() - interval '7 days'
  and coalesce(t.meta->>'source', '') not like 'venture:%'
order by e.ts desc limit 30;

-- 10. 远黛本身第一项“像真人”里的称呼（address.py）：每条回答叫他几次。
--     基线：12-01 64 条回答里 34 条叫了两次以上（最多 5 次），27 条一次没叫；12-03 56 条里 22 条一次没叫（他 02:11 问“怎么不叫我了”）。
--     怎么算成：大多数回答叫一次；两次以上的很少；一次没叫的明显变少；他不再为称呼提意见（再看 goal 里有没有“称呼 / 叫我”）。
with a as (
  select to_char(e.ts, 'MM-DD') d,
         (length(e.data->>'answer') - length(replace(e.data->>'answer', '主人', ''))) / 2 n
  from pi.task_events e join pi.tasks t using (owner, task_id)
  where e.type = 'task.completed' and t.task_id like 't2%' and coalesce(t.meta->>'source', '') not like 'venture:%'
    and t.goal not like '（这条不是他发的%' and e.ts > now() - interval '7 days')
select d, count(*) answers, sum((n = 0)::int) none, sum((n = 1)::int) once, sum((n >= 2)::int) twice_plus, max(n) most
from a group by d order by d;

-- 11. 远黛本身第二项“主动、自己变强”第一步：她 fix_myself 记下的程序毛病（安装版她自己改不了，开发者照这个修）。
--     每次开发前先看一遍：有新的就当成她提的需求，修好在 PR 里写“修了 fixNNN”。
select to_char(e.ts, 'MM-DD HH24:MI') t, e.data->'arguments'->>'problem' problem, left(e.data->'arguments'->>'evidence', 200) evidence,
       e.data->'arguments'->>'from_him' from_him
from pi.task_events e
where e.type = 'tool.called' and e.data->>'name' = 'fix_myself' and e.ts > now() - interval '14 days'
order by e.ts desc;

--     怎么算成（看新版装上以后）：
--     a) 改别的项目、从项目文件夹拷文件不再被当成“改远黛程序自己的东西”拦下。基线：12-01～12-02 9 次全是拦错（fix002）。
select to_char(c.ts, 'MM-DD HH24:MI') t, left(c.data->'arguments'->>'command', 200) cmd
from pi.task_events f join pi.task_events c
  on c.owner = f.owner and c.task_id = f.task_id and c.type = 'tool.called' and c.data->>'call_id' = f.data->>'call_id'
where f.type = 'tool.finished' and f.ts > now() - interval '7 days' and f.data->>'result_preview' like '%会改远黛程序自己的东西%'
order by c.ts desc;
--     b) 她在后台接着做答应他的事时，不再做到一半被标成“被中断”（其实还在做）。基线：12-03 三件全被标过（开始后 2～3 分钟）。
select t.task_id, to_char(t.started_at, 'MM-DD HH24:MI') s, t.status,
       (select count(*) from pi.task_events e where e.task_id = t.task_id and e.type = 'task.interrupted') interrupted
from pi.tasks t
where t.goal like '（这条不是他发的%' and t.started_at > now() - interval '7 days'
order by t.started_at desc limit 20;
--     c) 每天的自查：第一次把情况告诉他一次；以后没新情况回【不说】时，后面跟着一句看到了什么（留给第二天对比）。
--        基线：12-03 01:31 第一次自查做了 23 步，只回了“【不说】”。
select to_char(t.started_at, 'MM-DD HH24:MI') s, t.status,
       (select left(e.data->>'answer', 200) from pi.task_events e
        where e.task_id = t.task_id and e.type in ('task.completed', 'task.partial') order by e.ts desc limit 1) answer
from pi.tasks t
where t.goal like '%定下的、%去做的事（这是第%' and t.started_at > now() - interval '7 days'
order by t.started_at desc;

-- 12. 远黛本身第二项第二步：装好的远黛自己修程序（不再只记下来等开发者）、电话里的回答也是语音条、自己进化留底。
--     a) 装好的程序第一次修时把程序文件夹变成仓库（selfrepair.adopted），以后修好、他点同意（selfrepair.applied），
--        更新以后她改过的再改上（selfrepair.reapplied）/ 开发者已经合进新版（selfrepair.merged）/ 改不上重新排队（selfrepair.requeued）。
--        基线：12-03 以前安装版只有 selfrepair.reported（“下个新版里修”），一件都没自己修成。
--        怎么算成：新版装上后出现 adopted，之后至少一件走到 proposed / applied（fix001 会重新排上）。
select to_char(e.ts, 'MM-DD HH24:MI') t, e.type, left(e.data::text, 300) data
from pi.task_events e
where e.type like 'selfrepair.%' and e.ts > now() - interval '14 days'
order by e.ts desc limit 50;
--     b) 每句都用声音时，回答发没发语音条（task.completed 的 media / call）、电话里存了几条（call.voice_note）。
--        基线：12-03 21:35～22:02 他用“云宝”叫她打了电话，聊天里全是文字，他说“消息还是不会发语音条”。
--        怎么算成：电话里的回答几乎每句都有 call.voice_note；打字的短回答（≤300 字、没有网址代码）media 里有 voice。
select to_char(e.ts, 'MM-DD') d, coalesce(e.data->>'call', 'false') call,
       count(*) answers, sum((e.data->'media' ? 'voice')::int) voice_bars
from pi.task_events e
where e.type = 'task.completed' and e.ts > now() - interval '7 days'
group by 1, 2 order by 1, 2;
select to_char(ts, 'MM-DD') d, count(*) call_voice_notes from pi.task_events
where type = 'call.voice_note' and ts > now() - interval '7 days' group by 1 order by 1;
--     c) 她自己练习、复盘做了什么（evolve.studied / evolve.reviewed）：以前只在她电脑上，云端查不到。
select to_char(ts, 'MM-DD HH24:MI') t, type, left(data::text, 300) data from pi.task_events
where type in ('evolve.studied', 'evolve.reviewed') and ts > now() - interval '14 days' order by ts desc;

-- 13. 远黛本身三·第二步：先定验收条件、做完真去验、交差附验收单（12-03 他说“像 antigravity 那样能自动测试、反复验证”）。
--     基线（11-27～12-03）：用了工具并检查过的 134 件，最后一次检查 fail 19 件（14%）、unsure 20 件（15%）；
--     66 次 fail 里 41 次是“回答里有工具记录支撑不了的说法”。那时还没有 checks.asked / check.recorded。
--     怎么算成：动手改了两次以上的任务七成以上有 check.recorded；最后一次检查 fail 降到 7% 以下；“支撑不了的说法”减半。
--     a) 每天：有多少件让她验了、验了几次、验收单上过了 / 没过 / 验不了 / 没验多少（task.completed 的 checks）。
select to_char(e.ts, 'MM-DD') d, count(*) answers_with_checks,
       sum((e.data->'checks'->>'total')::int) checks, sum((e.data->'checks'->>'passed')::int) passed,
       sum((e.data->'checks'->>'failed')::int) failed, sum((e.data->'checks'->>'cant')::int) cant,
       sum((e.data->'checks'->>'unverified')::int) unverified
from pi.task_events e
where e.type = 'task.completed' and e.data ? 'checks' and e.ts > now() - interval '14 days'
group by 1 order by 1;
--     b) 最后一次检查员结论（和基线比）、其中“支撑不了的说法”有几次。
with v as (select e.task_id, e.ts, e.data->>'verdict' verdict, e.data->>'reason' r,
                  row_number() over (partition by e.task_id order by e.ts desc) rn
           from pi.task_events e where e.type = 'verification.finished' and e.ts > now() - interval '7 days')
select count(*) filter (where rn = 1) tasks,
       count(*) filter (where rn = 1 and verdict = 'fail') final_fail,
       count(*) filter (where rn = 1 and verdict = 'unsure') final_unsure,
       count(*) filter (where verdict = 'fail') all_fails,
       count(*) filter (where verdict = 'fail' and r ~ '(支撑|证据|编造|依据|对不上|矛盾)') unsupported
from v;
--     c) 她记的验收结果（看证据写的是不是看到的原文）。
select to_char(ts, 'MM-DD HH24:MI') t, task_id, data->>'index' i, data->>'result' result, left(data->>'evidence', 160) evidence
from pi.task_events where type = 'check.recorded' and ts > now() - interval '7 days' order by ts desc limit 40;

-- 14. 远黛本身三·第三步：改了代码、页面以后真跑一遍（tryout.py，12-03 他选的第 4 项）。
--     基线（11-20～12-03）：改了代码 / 页面的 36 件，改完件件都跑过命令；最后一次跑退出码不是 0 的 3 件照样交差。
--     怎么算成：九成以上带“真跑一遍”（task.completed 的 checks.tried）；跑挂了还交差、验收单不是 ✗ 的降到 0；
--     程序让她补跑的（tried - tried_by_herself），一半以上最后过了。
--     a) 每天：改了代码的任务里，有“真跑一遍”的几件、过了几条、她自己跑过的几条。
with w as (select distinct task_id from pi.task_events
           where type = 'tool.called' and data->>'name' in ('write_file', 'edit_file')
             and (data->'arguments'->>'path') ~* '\.(py|js|mjs|ts|tsx|jsx|vue|css|html|htm|ps1|bat|sh|go|rs)$'
             and ts > now() - interval '7 days' and task_id like 't2%')
select to_char(e.ts, 'MM-DD') d, count(*) code_tasks, count(*) filter (where e.data->'checks' ? 'tried') with_tryout,
       sum((e.data->'checks'->>'tried')::int) tried, sum((e.data->'checks'->>'tried_passed')::int) tried_passed,
       sum((e.data->'checks'->>'tried_by_herself')::int) by_herself
from pi.task_events e join w using (task_id)
where e.type = 'task.completed' group by 1 order by 1;
--     b) 改完以后最后一次跑的退出码不是 0、还交差了的（看验收单是不是 ✗）。
with w as (select task_id, max(ts) last_write from pi.task_events
           where type = 'tool.called' and data->>'name' in ('write_file', 'edit_file')
             and (data->'arguments'->>'path') ~* '\.(py|js|mjs|ts|tsx|jsx|vue|css|html|htm|ps1|bat|sh|go|rs)$'
             and ts > now() - interval '7 days' and task_id like 't2%' group by task_id),
     l as (select distinct on (w.task_id) w.task_id, substring(e.data->>'result_preview' from '\[exit=(-?\d+)\]') ex
           from w join pi.task_events e on e.task_id = w.task_id and e.type = 'tool.finished'
             and e.data->>'name' = 'run_command' and e.ts > w.last_write order by w.task_id, e.ts desc)
select l.task_id, l.ex last_exit, c.data->'checks' checks
from l left join pi.task_events c on c.task_id = l.task_id and c.type = 'task.completed'
where l.ex is not null and l.ex <> '0' order by l.task_id desc;

-- 15. 远黛本身第四项：记住你的资料、填表直接用（memory_core.is_profile）。
--     基线：12-03 18:08 他给的“名字、邮箱、地址”记成了 m1796292515772-5ca107，之后 48 件事只有 3 件放进了提示。
--     怎么算成：那条（和以后他给的资料）件件都在 task.started 的 memories 里；他给过的资料她不再开口要。
--     a) 他的资料在不在提示里（按天）。
select to_char(e.ts, 'MM-DD') d, count(*) tasks,
       count(*) filter (where e.data->'memories' ? 'm1796292515772-5ca107') profile_in_prompt
from pi.task_events e
where e.type = 'task.started' and e.task_id like 't2%' and e.ts > now() - interval '7 days'
group by 1 order by 1;
--     b) 她又开口要资料的回答（看是不是他给过的）。
select to_char(ts, 'MM-DD HH24:MI') t, task_id, left(regexp_replace(data->>'answer', '\s+', ' ', 'g'), 200) answer
from pi.task_events
where type = 'task.completed' and ts > now() - interval '7 days'
  and (data->>'answer') ~ '(你的|告诉我|发我|给我)[^。？?]{0,12}(邮箱|手机号|电话|地址|姓名|真名|邮编)'
order by ts desc;

-- 16. 远黛本身第六项“亲亲 → 1000 个亲”：话是语音转的字，她要先听懂（hearing.py + VOICE_HINT + 记忆整理）。
--     基线（12-03）：02:13 他在聊天框用输入法语音说“奖励给你一个千亲”（其实是“亲亲”），她照字面答应“一千个亲亲”，
--     一直要账，09:55 他专门解释“翻译错了，你别一直找我要账”。电话里“云宝”被认成“明宝 / 元宝 / 眼袋啊 / 윤宝”。
--     task.started 以前不带 voice（只有 task.completed 的 call），从这一版起带 voice、听懂改过的带 heard（识别原文）。
--     怎么算成：他不再需要解释“听错了 / 翻译错了 / 识别成……”；电话里改过的句子（heard）他没有说“不是这个意思”；
--     她不再把听错的数量、名字记进记忆或拿来要账。
--     a) 每天：电话里说的几句、程序按上下文改过几句（heard），他解释听错 / 翻译错的几句。
select to_char(ts, 'MM-DD') d, count(*) tasks,
       count(*) filter (where data ? 'voice') voice, count(*) filter (where data ? 'heard') understood,
       count(*) filter (where (data->>'goal') ~ '(听错|听岔|听成|识别错|识别成|翻译错|翻译成|认错了|不是这个字)') said_misheard
from pi.task_events
where type = 'task.started' and task_id like 't2%' and ts > now() - interval '7 days'
group by 1 order by 1;
--     b) 改过的句子：原文 → 听懂的，下一句他说了什么（看改得对不对）。
select to_char(s.ts, 'MM-DD HH24:MI') t, s.data->>'heard' raw, s.data->>'goal' understood,
       (select left(n.data->>'goal', 80) from pi.task_events n where n.type = 'task.started' and n.ts > s.ts
        order by n.ts limit 1) next_said
from pi.task_events s
where s.type = 'task.started' and s.data ? 'heard' and s.ts > now() - interval '7 days'
order by s.ts desc;

-- 17. 远黛本身 J“工作副本”（workbench.py，12-03 他说“这个做吧”）：改他的 git 项目先拿副本，在副本里跑命令和检查，
--     过了才合并回去；不是 git 项目的文件改之前留底，他能一键撤回；她用远黛的 Python 装的包进 data/workbench/pylib。
--     基线（11-27～12-03 云端）：7 件事改了他项目里的文件 58 次（55 次是 alaxee-Personal-Site），0 次在副本里；alaxee-Personal-Site 上直接 git add -A / commit / push 5 次以上，
--     还删过远程分支；pip install 装进远黛自己的 Python 十几次（openpyxl ×6、formulas ×5、pyarrow、apify、psd-tools……）。
--     怎么算成（从这一版起）：
--       ① 动了他 git 项目的任务 ≥ 90% 有 workbench.copy（剩下的是拿不了副本：没有 git / 还没提交过）；
--       ② 合并（workbench.merged）里检查没过就合并的 = 0（程序拦着），没有自动检查的（checked=false）单独看；
--       ③ 交差时副本还没合并、她却说“改好了”的 = 0（workbench.unmerged 提醒之后看她怎么答）；
--       ④ pip 装进远黛自己 site-packages 的 = 0（pip 输出里出现程序文件夹的 site-packages）。
--     a) 每天：拿副本、跑检查（过 / 没过）、合并（有检查 / 没检查）、合并没成、提醒没合并、他撤回。
select to_char(ts, 'MM-DD') d,
       count(distinct task_id) filter (where type = 'workbench.copy') copied,
       count(*) filter (where type = 'workbench.check' and (data->>'ok')::boolean) check_ok,
       count(*) filter (where type = 'workbench.check' and not (data->>'ok')::boolean) check_fail,
       count(*) filter (where type = 'workbench.merged' and (data->>'checked')::boolean) merged_checked,
       count(*) filter (where type = 'workbench.merged' and not (data->>'checked')::boolean) merged_unchecked,
       count(*) filter (where type = 'workbench.merge_failed') merge_failed,
       count(*) filter (where type = 'workbench.unmerged') unmerged_nudge,
       count(*) filter (where type = 'workbench.undone') undone
from pi.task_events
where type like 'workbench.%' and ts > now() - interval '7 days'
group by 1 order by 1;
--     b) ① 的分母：写过 git 项目文件的任务（写文件的结果里有“副本”的算进了副本；没有的看路径是不是他的 git 项目）。
select to_char(c.ts, 'MM-DD') d, c.task_id, c.data->'arguments'->>'path' path,
       exists (select 1 from pi.task_events w where w.task_id = c.task_id and w.type = 'workbench.copy') in_copy
from pi.task_events c
where c.type = 'tool.called' and c.data->>'name' in ('write_file', 'edit_file') and c.ts > now() - interval '7 days'
  and (c.data->'arguments'->>'path') ~* '(AData\\Projects|AData/Projects)'
order by c.ts desc;
--     c) ③：提醒过没合并以后，她最后怎么答的。
select to_char(u.ts, 'MM-DD HH24:MI') t, u.task_id,
       left(regexp_replace(f.data->>'answer', '\s+', ' ', 'g'), 200) answer
from pi.task_events u join pi.task_events f on f.task_id = u.task_id and f.type in ('task.completed', 'task.partial')
where u.type = 'workbench.unmerged' and u.ts > now() - interval '7 days'
order by u.ts desc;
--     d) ④：pip 装到哪了（程序看她的命令记 workbench.pip：workbench = data\workbench\pylib，program = 远黛自己的 Python
--        ——钩子没装上时才会有，other = 她写了路径的别的 Python，比如 ComfyUI 的）。以前的 pip 多带 -q，输出里看不出装到哪。
select to_char(ts, 'MM-DD') d, data->>'into' into_, count(*) n, max(left(data->>'command', 100)) example
from pi.task_events
where type = 'workbench.pip' and ts > now() - interval '7 days'
group by 1, 2 order by 1, 2;

-- 18. 原文不丢、检查员不冤枉人（recall.py / context.py / verify.py，12-04 他说“原文明明存着她却读不到，千万要杜绝”）。
--     基线：12-04 t20261204-201226-4df4ad，读 5 个 README，压缩发生在最终回答之前；检查员两次 fail，第二次 6 处里 5 处原文其实有。
--     怎么算成：
--       ① 读资料的任务里，最后一轮工具结果在回答前被收掉的 = 0（程序保证；看 context.compacted 之后有没有她又去重新上网读同一个地址）；
--       ② 检查员 fail 的问题里“看不到依据”而原文其实有的 = 0：rechecked 出现时看重判结果，抽查 rechecked.first = fail 且最后 pass 的是不是真有原文；
--       ③ 修正后的回答提“上一版”的 = 0（answer.meta_check 之后的最终回答）；
--       ④ model.responded 都带 model。
--     a) 每天：压缩次数、她翻原文（task_recall）次数、检查员重判次数（重判后通过 / 仍不过）、提“上一版”被拦次数。
select to_char(ts, 'MM-DD') d,
       count(*) filter (where type = 'context.compacted') compacted,
       count(*) filter (where type = 'tool.called' and data->>'name' = 'task_recall') recalled,
       count(*) filter (where type = 'verification.finished' and data ? 'rechecked') rechecked,
       count(*) filter (where type = 'verification.finished' and data ? 'rechecked' and data->>'verdict' = 'pass') rechecked_pass,
       count(*) filter (where type = 'answer.meta_check') meta_check,
       count(*) filter (where type = 'model.responded' and coalesce(data->>'model', '') = '') no_model
from pi.task_events
where ts > now() - interval '7 days'
group by 1 order by 1;
--     b) 检查员还在说“看不到依据”的（重判之后仍然 fail 的）：人工看是不是真没有。
select to_char(ts, 'MM-DD HH24:MI') t, task_id, left(data->>'problems', 300) problems
from pi.task_events
where type = 'verification.finished' and data->>'verdict' = 'fail'
  and data->>'problems' ~ '(看不到|找不到|无法核实|没有.{0,6}(支撑|依据))' and ts > now() - interval '7 days'
order by ts desc;
--     c) 压缩之后她又去重新读同一个地址 / 文件（说明摘要里的步号没被用上）：
select c.task_id, to_char(c.ts, 'MM-DD HH24:MI') t, r.data->>'name' name, left(r.data->>'arguments', 120) args
from pi.task_events c join pi.task_events r on r.task_id = c.task_id and r.seq > c.seq and r.type = 'tool.called'
where c.type = 'context.compacted' and c.ts > now() - interval '7 days'
  and exists (select 1 from pi.task_events o where o.task_id = c.task_id and o.seq < c.seq and o.type = 'tool.called'
              and o.data->'arguments' = r.data->'arguments' and o.data->>'name' = r.data->>'name')
order by c.ts desc;

-- 19. 在跑还是卡住了（12-04 晚，PR 本次）：命令不再闷头等。成功标准（先写好）：
--     ① 一分钟以上的工具调用里，run_command 的“转到后台”和 check_command 的“没等满就回来”有出现，且之后她有 check / stop / 换办法；
--     ② 单次 run_command 超过 3 分钟的，只剩在一直出输出或 CPU 在忙的（真在干活）；
--     ③ 他点“停止这一步”后（tool.abandoned why=skipped），这件事接着做完了，不是整件事停下。
--     a) 每天：超过 60 秒的工具调用、转后台、没等满就回来、他停掉的一步。
select to_char(ts, 'MM-DD') d,
       count(*) filter (where type = 'tool.finished' and (data->>'ms')::int > 60000) over_60s,
       count(*) filter (where type = 'tool.finished' and data->>'name' = 'run_command' and data->>'result_preview' like '命令跑了%转到后台接着跑%') handed_off,
       count(*) filter (where type = 'tool.finished' and data->>'name' = 'check_command' and data->>'result_preview' like '没等满%') came_back_early,
       count(*) filter (where type = 'tool.abandoned' and data->>'why' = 'skipped') he_skipped
from pi.task_events
where ts > now() - interval '7 days'
group by 1 order by 1;
--     b) 他停掉一步之后，那件事最后怎么样了：
select a.task_id, to_char(a.ts, 'MM-DD HH24:MI') t, a.data->>'name' tool,
       (select status from pi.tasks k where k.task_id = a.task_id and k.owner = a.owner) final_status
from pi.task_events a
where a.type = 'tool.abandoned' and a.data->>'why' = 'skipped' and a.ts > now() - interval '7 days'
order by a.ts desc;

-- 20. 话要有凭证（12-06，honesty.unbacked，顶级 Agent 第 2 条）。成功标准（先写好）：
--     ① answer.evidence_check 每天有、但不多（每天几次以内；多了说明抓错的多，翻 found 看是不是“没说完 / 假设”的话）；
--     ② 问过以后还对不上的（answer.evidence_left）占问过的一成以下；
--     ③ 完成的回答里“记下了 / 记住了”这一轮没成功写过记录的，从 12-06 前 14 天的 6/20 降下来。
select to_char(ts, 'MM-DD') d,
       count(*) filter (where type = 'answer.evidence_check') asked,
       count(*) filter (where type = 'answer.evidence_left') still_unbacked
from pi.task_events
where ts > now() - interval '14 days' and type in ('answer.evidence_check', 'answer.evidence_left')
group by 1 order by 1;
--     抓到的原话和缺的是什么（need：note 没记 / run 没跑 / pass 跑了没过 / write 只看了没改）：
select to_char(ts, 'MM-DD HH24:MI') t, type, f->>'need' need, left(f->>'phrase', 80) phrase
from pi.task_events, jsonb_array_elements(data->'found') f
where type in ('answer.evidence_check', 'answer.evidence_left') and ts > now() - interval '7 days'
order by ts desc limit 50;

-- 21. 工具瘦身（12-06，toolbox.py，顶级 Agent 第 3 条）。成功标准（先写好）：
--     ① “未知工具”（猜了列表里没有的名字）每天不比 12-06 前多（之前 14 天：search 3 次、browser__* 2 次……）；
--     ② open_tools 报错（没有这个组）降到接近 0（之前 cloudflare 9 次）；
--     ③ 收起来的工具照样有人用：search_chats / start_command / list_ventures 每周的任务数不明显少于之前（之前 14 天 10 / 20 / 24 个任务）。
select to_char(ts, 'MM-DD') d,
       count(*) filter (where data->>'result_preview' like '错误：未知工具%') unknown_tool,
       count(*) filter (where data->>'name' = 'open_tools' and data->>'result_preview' like '错误%') open_failed,
       count(*) filter (where data->>'name' = 'open_tools') opened,
       count(distinct task_id) filter (where data->>'name' in ('search_chats', 'task_recall')) recall_tasks,
       count(distinct task_id) filter (where data->>'name' in ('start_command', 'check_command')) bg_tasks,
       count(distinct task_id) filter (where data->>'name' in ('list_ventures', 'start_venture', 'venture_control')) venture_tasks
from pi.task_events
where type = 'tool.finished' and ts > now() - interval '21 days'
group by 1 order by 1;

-- 22. 出了错先查原因（12-06，diagnose.py + LoopWatch 的“同样的错 / 不再原样重跑”）。成功标准（先写好）：
--     ① 一模一样的调用一模一样地失败 3 次以上的，从 12-06 前 14 天的 4 组（3 个是 NEON ASSAULT 的 SyntaxError）降到 0（loop.blocked 接住，第三次不再跑）；
--     ② 浏览器代码语法错每个任务的次数下降（之前 14 天 47 次 / 4 个任务，最多的一个任务 41 次）：有 diagnose.clue(kind=syntax) 以后，同一个任务里一般一两次就改对；
--     ③ diagnose.clue 每天有，各种类的数量和之前同类报错的数量差不多（多了说明认错的多，翻 result_preview 看）。
select to_char(ts, 'MM-DD') d,
       count(*) filter (where type = 'diagnose.clue') clues,
       count(*) filter (where type = 'loop.blocked') blocked,
       count(*) filter (where type = 'stepback.self') self_stepback,
       string_agg(distinct data->>'kind', ',') filter (where type = 'diagnose.clue') kinds
from pi.task_events
where ts > now() - interval '14 days' and type in ('diagnose.clue', 'loop.blocked', 'stepback.self')
group by 1 order by 1;
--     一模一样的失败重复 3 次以上（结果去掉附加的提醒再比）：
with c as (select task_id, data->>'call_id' cid, data->>'name' n, md5((data->'arguments')::text) h
           from pi.task_events where type = 'tool.called' and ts > now() - interval '14 days'),
     f as (select task_id, data->>'call_id' cid, md5(split_part(coalesce(data->>'result_preview', ''), E'\n\n【', 1)) rh
           from pi.task_events where type = 'tool.finished' and (data->>'ok') = 'false' and ts > now() - interval '14 days')
select c.task_id, c.n, count(*) k from c join f on f.task_id = c.task_id and f.cid = c.cid
group by c.task_id, c.n, c.h, f.rh having count(*) >= 3 order by k desc;
--     浏览器代码语法错每个任务几次：
select task_id, count(*) from pi.task_events
where type = 'tool.finished' and (data->>'ok') = 'false' and data->>'name' ~ '(run_code|evaluate)'
  and data->>'result_preview' ~ 'SyntaxError' and ts > now() - interval '14 days'
group by 1 order by 2 desc;

-- 23. 她自己装开源工具（12-06，self_install.py + platforms.py）。成功标准（先写好）：
--     ① install.auto 有、install.ask 也有：低风险的不再等他点，敏感 / 可疑的照旧问（ask 里 reasons 说得出为什么）；
--     ② install.failed 少（多了看 error：多半是 Node / uv 没装好，或不跑安装脚本后用不了的包）；
--     ③ 自己装的工具真有人用：装了以后工具名以“服务名__”开头的调用有记录；14 天一次没用的会被提醒拿掉。
select to_char(ts, 'MM-DD') d, type, data->>'server' server, data->>'what' what,
       left(coalesce(data->>'reasons', data->>'error', ''), 200) why
from pi.task_events
where type like 'install.%' and ts > now() - interval '30 days'
order by ts desc limit 100;
--     装了的工具后来用了几次（换成上面查到的服务名）：
-- select data->>'name', count(*) from pi.task_events
-- where type = 'tool.finished' and data->>'name' like 'weather\_\_%' and ts > now() - interval '30 days' group by 1;

-- 24. 进化飞轮看得见（12-06，pi_cloud.via_to_cloud + evolve.studied 带 results）。成功标准（先写好）：
--     ① 新记下的“她自己学的”在云端是 via='agent' + 标签 via:evolve / via:outing，不再挂在 manual（他亲手写的）名下；
--     ② evolve.studied 每次都带 results：一道道题是 already（本来就会）/ learned / not_learned / stopped（模型没接上、你在说话）；
--        0 条时看 results 和 error 就知道为什么，不用再猜；
--     ③ 一周里 learned 至少有一次；全是 already 说明题太简单，该多攒难题（看 evolve.reviewed 的 cases）。
select to_char(ts, 'MM-DD HH24:MI') t, data->>'count' n, data->>'error' error,
       left((data->'results')::text, 400) results
from pi.task_events where type = 'evolve.studied' and ts > now() - interval '14 days'
order by ts desc limit 30;
select tags[1] via_tag, via, kind, status, count(*) from pi.memories
where 'via:evolve' = any(tags) or 'via:outing' = any(tags) or (via = 'manual' and source = 'agent_inferred')
group by 1, 2, 3, 4 order by 5 desc;

-- 25. 做着做着该想起的记忆（12-06，moments.py：D2 列计划 / D3 第一次去某个网站或服务 / D6 交差前）。成功标准（先写好）：
--     ① 三个点都有 recall.moment，D2 / D3 里 memories 不空的占一部分（全空 = 情境查询太严；几乎全不空 = 太松，看给的是不是乱的）；
--     ② 想起来以后用上了：同一个任务后面的回答或工具参数里出现了那条记忆的关键内容（先人工抽 10 个看）；
--     ③ 他说“我说过 / 跟你讲过”的次数（最后一段查询）不升；每次附的字数 ≤600，任务变慢不明显。
select to_char(ts, 'MM-DD') d, data->>'point' point, count(*) n,
       count(*) filter (where jsonb_array_length(coalesce(data->'memories', '[]')) > 0) recalled
from pi.task_events where type = 'recall.moment' and ts > now() - interval '14 days'
group by 1, 2 order by 1 desc, 2;
--     抽几条看给了什么（换成上面查到的任务）：
-- select e.task_id, e.data->>'point', e.data->>'where', m.key, left(m.content, 80)
-- from pi.task_events e cross join jsonb_array_elements_text(e.data->'memories') k join pi.memories m on m.key = k
-- where e.type = 'recall.moment' and e.ts > now() - interval '3 days' order by e.ts desc limit 40;
--     他说“我说过 / 跟你讲过 / 不是告诉过你”的次数，按天：
select to_char(ts, 'MM-DD') d, count(*) from pi.task_events
where type = 'task.started' and ts > now() - interval '28 days'
  and data->>'goal' ~ '我(不是)?(说过|讲过|告诉过你)|跟你(说|讲)过|和你(说|讲)过'
group by 1 order by 1 desc;

-- 26. 长任务：开工前预检 + 结构化笔记（12-06，preflight.py + context._note_lines）。成功标准（先写好）：
--     ① 在做的项目都有一次 venture_preflight（tool.called），六条都写了证据；有 no 的项目当场停下（tool.finished 里“项目停了”）；
--     ② 没做预检就 venture_ask 被拒（tool.finished 以“错误：这个项目还没做开工前预检”开头）的次数一周后接近 0（她先做预检了）；
--     ③ 30 步以上的任务里用 task_note 带 kind 的比例上升（基线：12-06 前 14 天 133 个里 21 个记过笔记）。
select to_char(ts, 'MM-DD') d, data->>'name' tool, count(*) n,
       count(*) filter (where data->>'result_preview' like '%项目停了%') stopped,
       count(*) filter (where data->>'result_preview' like '错误：这个项目还没做开工前预检%') refused
from pi.task_events where type = 'tool.finished' and data->>'name' in ('venture_preflight', 'venture_ask')
  and ts > now() - interval '14 days' group by 1, 2 order by 1 desc, 2;
with t as (select task_id, count(*) filter (where type = 'tool.called') calls,
                  count(*) filter (where type = 'tool.called' and data->>'name' = 'task_note') notes,
                  count(*) filter (where type = 'tool.called' and data->>'name' = 'task_note' and data->'arguments' ? 'kind') kinded
           from pi.task_events where ts > now() - interval '14 days' group by 1)
select count(*) long_tasks, count(*) filter (where notes > 0) with_notes, count(*) filter (where kinded > 0) with_kinds
from t where calls >= 30;

-- 27. 另一种引擎 Strata（12-06，strata_engine.py）。成功标准（先写好）：
--     ① 他的电脑（RX 9060 XT、Windows）一周内装好 Strata：machine.brain.engines.strata.version 有值、error 空；
--     ② 它认的模型（Qwen3.6-35B-A3B / Qwen4-35B-A3B / Flash-Next）各实测过一轮：engines.trials 里有 Strata 的，done 为真；
--        开不起来的看 engines.strata.last.why（缺内存、引擎包、驱动……）；
--     ③ Strata 比 llama.cpp 快一成以上的模型记进 engines.for（engine 写成 “Strata 0.x”），它的 write / turn 是按聊天长度实测的。
select e.ts, e.data->>'version' v, e.data->'engines'->'strata' strata, e.data->'engines'->'for' engine_for,
       e.data->'engines'->'trials' trials
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '7 days'
order by e.ts desc limit 5;

-- 28. 工作文件夹：能换位置、每件事一个文件夹（12-06，workspace.py）。成功标准（先写好）：
--     ① 他更新以后，写进工作文件夹最外层的新文件（write_file / make_document 的 path 不带文件夹）被拦下来
--        （tool.finished 里“工作文件夹最外层不直接放新文件”），同一个任务里紧接着改成“日期 + 这件事/文件名”写成功；
--     ② 被拦以后还在原地重试、写不出来的任务接近 0（拦的话说清楚了）；
--     ③ 基线：12-06 前 14 天 write_file / make_document 一共 308 次，127 次直接写在最外层（核实.md、make_jxc.py……），0 次放进“日期 + 这件事”。
select to_char(ts, 'MM-DD') d, count(*) writes,
       count(*) filter (where data->>'result_preview' like '%工作文件夹最外层不直接放新文件%') blocked,
       count(*) filter (where data->>'result_preview' like '已写入%' or data->>'result_preview' like '已生成%') ok
from pi.task_events where type = 'tool.finished' and data->>'name' in ('write_file', 'make_document')
  and ts > now() - interval '14 days' group by 1 order by 1 desc;
with c as (select task_id, ts, data->'arguments'->>'path' p from pi.task_events
           where type = 'tool.called' and data->>'name' in ('write_file', 'make_document') and ts > now() - interval '14 days')
select to_char(ts, 'MM-DD') d, count(*) filter (where p !~ '[/\\]') loose, count(*) filter (where p ~ '^\d{4}-\d{2}-\d{2} ') in_thing_folder
from c group by 1 order by 1 desc;

-- 29. 模型强弱按实际考的 + 引擎先快筛（12-06，brain_exam.py、local_brain.engine_screen）。成功标准（先写好）：
--     ① 他更新后两天内，machine.brain.exams 里现在用的模型和至少一个“备选”有成绩（valid 为真，right/n）；
--        valid 为假的（几乎都答不出来）不该是常态——是的话查引擎 / 模板；
--     ② models[].why 里不再出现没有根据的“能力比她用的那个弱一点”：要么写考题成绩，要么写明“估计 / 还没考过”；
--     ③ engines.screen 里一个模型的几个 llama.cpp 引擎各有一次快测，engines.trials 里慢 15% 以上的是 screened_out，
--        细测（done 且有 write/turn）的只剩一两个；基线 12-06：27B 在 4 个引擎上各细测了一轮（每个十几二十分钟）；
--     ④ plan.min（还要试的分钟数）随时间降到 0，不长期挂着。
select e.ts, e.data->>'version' v, e.data->'exams' exams, e.data->'plan' plan, e.data->'engines'->'screen' screen,
       e.data->'engines'->'trials' trials,
       (select jsonb_agg(jsonb_build_object('name', m->>'name', 'why', m->>'why', 'exam', m->'exam', 'skill', m->'skill'))
        from jsonb_array_elements(e.data->'models') m) models
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '7 days'
order by e.ts desc limit 5;

-- 30. Qwen3.8-Flash-Next 12G32G + 去审查补丁（12-06，local_brain._lora_for / trial_target）。成功标准（先写好）：
--     ① 他下好 zephel01 的 12G32G（L448 三卷）和 mrfakename 的 abliteration-lora.gguf 放同一个文件夹以后，
--        models[] 里有它（ability 明显高于 27B），一周内被实际试过（measured 有值）、考过（exams 里有它）；
--     ② 开的时候带上补丁：machine.brain.lora = 'abliteration-lora.gguf'；带不上的话 lora_bad.why 写了引擎的原话；
--     ③ 实测 write ≥ 10（能用）就留着用；不到的话看 placement（显卡 / 内存各放多少）再决定要不要上 Abyss。
select e.ts, e.data->>'version' v, e.data->'model'->>'name' model, e.data->>'lora' lora, e.data->'lora_bad' lora_bad,
       e.data->'speed' speed, e.data->'placement' placement,
       (select jsonb_agg(m) from jsonb_array_elements(e.data->'models') m where m->>'name' ilike '%flash-next%') flash_next
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '7 days'
order by e.ts desc limit 5;

-- 31. 挑设置按“回一句”而不是“写多快”；她在做什么看得见（12-07，local_brain.doing_info / results.turn_work）。成功标准（先写好）：
--     ① machine.brain.results 每条有 turn_work 和 profile；tune 留下的 best 就是 turn_work 最小的那条
--        （12-07 基线：批 512 写 30.3、批 2048 写 24.0，按他一句读约 1.9 万 token 算批 2048 约 65 秒、批 512 约 105 秒）；
--     ② tuning 为真时 doing 有值（what / i / n / step / phase），i 随时间往上走，phase_secs 不会长期大于 15 分钟
--        （大于就是真卡住了：看 phase 写的是哪一步）；tuning 为假时 doing 为空，done_last 有上一件的 secs 和 result；
--     ③ 他不再问“是不是卡住了”。
select e.ts, e.data->>'version' v, e.data->>'tuning' tuning, e.data->'doing' doing, e.data->'done_last' done_last,
       e.data->>'profile' profile_now,
       (select jsonb_agg(jsonb_build_object('w', r->'write', 'r', r->'read', 'tw', r->'turn_work', 'ub', r->'profile'->'ubatch',
                                            'mtp', r->'profile'->'mtp') order by (r->>'turn_work')::float)
        from jsonb_array_elements(e.data->'results') r) by_turn
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '7 days'
order by e.ts desc limit 10;

-- 32. 放不下的大 MoE 先用 Strata 试（12-07，local_brain.strata_first）。他：“Flash-Next 引擎试的都是 llama，没有试过 strata”。
--     基线 12-07：Qwen3.8-Flash-Next-GSQ-RCO-abliterated-IQ3_S（78.1 GB）在 b12927 / b13007 / b13030 / b13032 ROCm 上快筛、细测，
--     只有 b12927 开得起来（快测写 5.3），engines.trials 里没有它 @ Strata，plan 里也没有 Strata。成功标准（先写好）：
--     ① 他更新后第一次离开 5 分钟，engines.trials 里出现 “Flash-Next… @ Strata x.y” ，done 为真；
--     ② 开得起来：engines.for 里 Flash-Next 是 Strata、speed.write 有值（看是不是 ≥ 10）；
--        开不起来：trials 里有 why（Strata 的原话，比如内存不够 / 不认这个文件），away 里也写了；
--     ③ 之后 plan 里不再有“先用 Strata 试”。
select e.ts, e.data->>'version' v, e.data->'model'->>'name' model, e.data->>'engine_dir' edir, e.data->'speed' speed,
       (select jsonb_object_agg(k, val) from jsonb_each(e.data->'engines'->'trials') x(k, val) where k ilike '%flash-next%') flash_trials,
       e.data->'engines'->'for' efor, e.data->'engines'->'strata'->'last' strata_last, e.data->'plan' plan, e.data->'doing' doing
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '7 days'
order by e.ts desc limit 10;

-- 33. 慢得没法用的强模型不再把别的都压成“能力不够”（12-07，local_brain.rank_models / strata_trial_target(stronger=True)）。
--     基线 12-07 22:31：Flash-Next IQ3_S（能力 70.6）实测写 4.5、一句 902.7 秒，标 best“哪个都写不到每秒 10 tok：能力够的里面它最快”；
--     Qwen4-35B-A3B-Abliterated-Q4_K_M（22.5，写 23.4）、Qwen3.8-27B-IQ3_S（23.9，实测 11.9）等全是 weak。成功标准（先写好）：
--     ① 更新后 models[] 里 best 是写得到 10 的里面能力最强的那个（预计 Qwen3.8-27B-IQ3_S 或 Qwen4 Q4_K_M），why 以“能力优先”开头；
--        Flash-Next 是 ok，why 里有“不到 10”；model 换成 best，speed.turn 回到一两分钟；
--     ② 他第一次离开：engines.trials 里出现 Flash-Next @ Strata（不排在新模型的 llama.cpp 版本后面）；
--     ③ Strata 上 Flash-Next 写 ≥ 10 → 它重新变 best 并被换上；不到 → 留在 ok，不再被硬用。
--     ④（0.23.12，他：“能力强弱就是模型能力强弱，跟 token 速度有什么关系”）weak 只剩不到 MIN_ABILITY 的小模型，why 是“能力太弱（约 xB 的小模型）”；
--        没有一条 why 写“能力不够，比……弱太多”；同一个模型各版本的 ability 不随 speed 变。
select e.ts, e.data->>'version' v, e.data->'model'->>'name' model, e.data->'speed' speed,
       (select jsonb_agg(jsonb_build_object('n', m->>'name', 'v', m->>'verdict', 'a', m->'ability', 's', m->'speed', 'why', m->>'why'))
        from jsonb_array_elements(e.data->'models') m where m->>'verdict' in ('best', 'ok', 'weak')) ranked,
       (select jsonb_object_agg(k, val) from jsonb_each(e.data->'engines'->'trials') x(k, val) where k ilike '%flash-next%') flash_trials,
       e.data->'plan' plan
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '7 days'
order by e.ts desc limit 10;

-- 34. 分卷模型找得到、开着时下好的也找得到、models 不再是空的（12-07，local_brain.scan_ggufs / _scan_now / _rescan_maybe）。
--     基线 12-07：他说 zephel01 的 Flash-Next 12G32G“下载了但是检测不到”——第一卷只有文件头（10 MB），按第一卷算小于 300 MB 被跳过；
--     而且 0.23.5 起 machine.brain.models 一直是 []（整盘找 60 秒，开着 78 GB 的模型读硬盘时没找完就超时；只在开远黛时找一次）。成功标准（先写好）：
--     ① 更新后 models[] 不空，里面有 “Qwen3.8-Flash-Next-12G32G-L448-00001-of-00003.gguf”，gb ≈ 62.8（三卷加起来），不是 bad；
--     ② scan 有值：n 和 models 个数对得上；timed_out 为真时 models 也不空（上次找到的留着）；
--     ③ 他不在时 engines.trials / exams 里出现 12G32G（试过、考过）。
select e.ts, e.data->>'version' v, e.data->'scan' scan, jsonb_array_length(coalesce(e.data->'models', '[]'::jsonb)) n,
       (select jsonb_agg(jsonb_build_object('n', m->>'name', 'v', m->>'verdict', 'gb', m->'gb', 'a', m->'ability', 's', m->'speed', 'why', m->>'why'))
        from jsonb_array_elements(e.data->'models') m where m->>'name' ilike '%12G32G%') g12
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '7 days'
order by e.ts desc limit 10;

-- 35. 挑模型按实测过的引擎上的成绩、很稀疏的大 MoE 要实测（12-07，local_brain._measured_engine / assess.sparse / _still_tuning / load_error）。
--     基线 12-07 00:37（0.23.13）：Qwen4-35B-A3B-Abliterated-Q4_K_M 在 b13030 上实测写 22.7，页面却写“估计每秒写 7.8 — 不到 10”（默认引擎换成了没测过的新版）；
--     12G32G 写“现在用不了：估计每秒只能写 2.4 tok”，没有“就用这个”；Flash-Next GSQ 写“引擎不认 qwen4exp-mtp”（它在 b12927 上能跑），
--     tune 里 Flash-Next @ b13030 记着“写 25.2、一句 12.2 秒”（那次没开起来，测的是换上来的模型）；Qwen3-4B-Instruct 列了三遍。成功标准（先写好）：
--     ① models[] 里 Qwen4 Abl Q4_K_M 的 speed ≈ 22（实测），不再写“不到 10”；
--     ② 12G32G 是 ok、unsure 为真，why 以“还没实测”开头；他离开后 engines.trials / tune 里出现 12G32G 的实测；写 ≥ 10 → 变 best 被换上；
--     ③ Flash-Next 的 why 里没有“qwen4exp-mtp”；tune 里不再新出现“开不起来的引擎上的成绩”；④ 同名同大小的模型只列一次。
--     ⑤ 他 12-07：Strata 开 12G32G 报“layer 0's experts are IQ1_S/IQ4_NL”——engines.strata 里 bad_quants 有这两种，12G32G 不再用 Strata 试，改在 llama.cpp 上实测。
select e.ts, e.data->>'version' v, e.data->'model'->>'name' model, e.data->'speed' speed,
       (select jsonb_agg(jsonb_build_object('n', m->>'name', 'v', m->>'verdict', 'a', m->'ability', 's', m->'speed',
                                            'm', m->'measured', 'u', m->'unsure', 'why', m->>'why'))
        from jsonb_array_elements(e.data->'models') m) ranked,
       (select jsonb_object_agg(k, val) from jsonb_each(e.data->'tune') x(k, val) where k ilike '%12G32G%') g12_tune
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '7 days'
order by e.ts desc limit 10;

-- 36. 很稀疏的大 MoE 按“专家放内存”（--n-cpu-moe）实测（12-07，local_brain.cpu_moe_plan / tune_candidates / try_model）。
--     基线 12-07：Strata 开不了 12G32G（专家是 IQ1_S/IQ4_NL）；按 Strata 文档，完整 Flash-Next 在 32 GB 内存上它只能从硬盘读专家（很慢），
--     只有 Coder 版能正常跑。远黛开 llama.cpp 一直只用 --fit，没用发布者的 -ngl 99 --n-cpu-moe。成功标准（先写好）：
--     ① 他离开后 tune 里出现 12G32G，results 里有 profile.cpu_moe > 0 的实测（real = BENCH_V），args 里有 --n-cpu-moe、--fit off；
--     ② 写 ≥ 10 → model 换成 12G32G、它是 best；不到 → 留在 ok，why 写实测速度，away 里有“试了模型 … 换回”；
--     ③ Qwen4-35B 这类放不下显卡的 MoE 也多出 cpu_moe 的设置，best 按一句的时间挑。
select e.ts, e.data->>'version' v, e.data->'model'->>'name' model, e.data->'speed' speed, e.data->>'profile' profile,
       (select jsonb_object_agg(k, val) from jsonb_each(e.data->'tune') x(k, val) where k ilike '%12G32G%') g12_tune
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '7 days'
order by e.ts desc limit 10;

-- 37. Strata 格式的模型包：SC117 的 Qwen4-35B-A3B 去审查版 Balanced（12-07 他同意“试试吧”；local_brain.read_strata / STRATA_PACKS / download_pack）。
--     基线 12-07（0.23.18）：Strata 0.1.75.2 装好了，但他电脑上的 Qwen4 GGUF（Abliterated Q4_K_M、Uncensored-AD IQ3_S）Strata 都说
--     “not a model size Strata knows”（它只认 Unsloth 的三种 UD GGUF 和自己的 .strata）；远黛只认 .gguf。成功标准（先写好）：
--     ① 他不在时 engines.strata.packs 里出现 qwen4-35b-a3b-abliterated-balanced：done 有值（下完）；没下成的 error 写原因（硬盘不够 disk=true）；
--     ② models[] 里有 Qwen4-35B-A3B-Balanced-abliterated.strata，arch=qwen4exp，ability≈21，没有“缺 PLE 表 / 词表”；
--     ③ engines.trials 里出现 “Qwen4-35B-A3B-Balanced-abliterated.strata @ Strata …”：开得起来看 write / turn（同一张卡 Linux 上约 45 tok/s），
--        开不起来 why 写 Strata 原话、models[] 里它是 broken（“上次加载失败：Strata 没开起来…”），model 仍是原来的；
--     ④ exams 里有它的成绩；考分比 Qwen4 Abl Q4_K_M（13/18）高、写 ≥ 10 才换成它（model 换成它），不然 model 不变。
select e.ts, e.data->>'version' v, e.data->'model'->>'name' model, e.data->'speed' speed,
       e.data->'engines'->'strata'->'packs' packs,
       (select jsonb_agg(jsonb_build_object('n', m->>'name', 'v', m->>'verdict', 'a', m->'ability', 's', m->'speed', 'why', m->>'why'))
        from jsonb_array_elements(e.data->'models') m where m->>'name' ilike '%.strata') pack_rows,
       (select jsonb_object_agg(k, val) from jsonb_each(e.data->'engines'->'trials') x(k, val) where k ilike '%.strata%') pack_trials,
       (select jsonb_object_agg(k, val) from jsonb_each(e.data->'exams') x(k, val) where k ilike '%.strata%') pack_exams
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '7 days'
order by e.ts desc limit 10;

-- 38. 第三种引擎 Magnitude（12-07 他同意；magnitude_engine.py / local_brain.install_magnitude / mag_first / mag_trial）。
--     基线 12-07（0.23.19）：Flash-Next GSQ IQ3_S（78 GB）在 llama.cpp 上每秒约 5、Strata 开不了；Magnitude 最新 0.3.19 在 Windows AMD 上
--     开 Flash-Next / Qwen4 报 routed_round（#355），修好的在下一版。成功标准（先写好）：
--     ① 0.3.20 发布前：engines.magnitude.waiting 写“等 0.3.20 以后再装”，没装（version 为空）；away 里只说一次；
--     ② 发布后一天内：engines.magnitude.version = 0.3.20+（装在 ~/.magnitude/cli，没开自动更新），away 有“自己装了 Magnitude”；
--     ③ engines.trials 里出现 “<Flash-Next> @ Magnitude …”：开得起来看 write / turn（≥ 10 才可能换），开不起来 why 写它的原话
--        （Blocked 内存不够 / 评估说放不下 / 不认这种量化），model 仍是原来的；
--     ④ 换成 Magnitude 的：engines.for 里 engine = Magnitude …，top bar 的 model / speed 是它的实测；exams 里有 Flash-Next 在它上面的成绩。
select e.ts, e.data->>'version' v, e.data->'model'->>'name' model, e.data->'speed' speed,
       e.data->'engines'->'magnitude' magnitude,
       (select jsonb_object_agg(k, val) from jsonb_each(e.data->'engines'->'trials') x(k, val) where k ilike '%@ Magnitude%') mag_trials,
       (select jsonb_object_agg(k, val) from jsonb_each(e.data->'engines'->'for') x(k, val) where val->>'engine' ilike 'Magnitude%') mag_for
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '7 days'
order by e.ts desc limit 10;

-- 39. 模型组与悄悄换（12-07 路由第 2–4 次；router/order guard resume groups log）。
--     基线 12-07（0.23.20，7 天）：model.fallback 108 条全在对话里冒提示；model.failed 里写到一半断了约 19 次（WinError 10054、
--     magpie Cline / ChatGPT 中途断）直接报错；model.abandoned 89 次他停下（中位 7 秒）。成功标准（先写好）：
--     ① model.fallback 大多 silent = true；对话里的“⇄”只剩 Key / 权限 / 余额 / 下架；
--     ② model.responded 有 late（首字守护换过）、continued（接着写）、group、tps；continued 的那一步之后同一任务没有 task.failed；
--     ③ 写到一半断了的 model.failed 后面紧跟同一步的 model.responded（continued），中途断报给他的次数比基线少一半以上；
--     ④ 他停下（abandoned why=stopped）在 30 秒内的次数下降。
select e.type, count(*) n,
       count(*) filter (where (e.data->>'silent')::boolean) silent,
       count(*) filter (where (e.data->>'late')::int > 0) late,
       count(*) filter (where (e.data->>'continued')::boolean) continued,
       count(*) filter (where e.data ? 'group') grouped,
       percentile_cont(0.5) within group (order by (e.data->>'tps')::float) filter (where e.data ? 'tps') tps_p50
from pi.task_events e
where e.type in ('model.fallback', 'model.responded', 'model.failed', 'model.abandoned') and e.ts > now() - interval '7 days'
group by e.type order by n desc;

-- 40. 内核六段（12-07，1.0.0；yuandai/core/ stages check exams）+ 记忆考试没考成的原因（exam_auto.skipped）。
--     基线 12-07（0.23.21）：没有分段账；云端 30 天 0 条 exam.*（发版关卡一直空放），没考成的原因查不到。成功标准（先写好）：
--     ① 1.0.0 起他交给她的事每件都有一条 core.stages（条数 ≈ task.started + task.resumed），六段都不是 none（计划、自检可以是 skipped）；
--     ② 取记忆 failed 为 0；执行 failed ≈ model.failed；自检 asks 里各种的数目 ≈ 对应事件（answer.promise_check / plan.unfinished / checks.asked）；
--     ③ checkup.daily 里有 core_stages、core_exam（16/16）、exam 三项；
--     ④ 一天内出现 exam.memory，或者 exam.skipped 说清原因（not_idle 带 max_idle_min / blocked；no_free_model；stopped 带 done/total；model_errors）。
select s.k stage, count(*) n,
       count(*) filter (where e.data->'stages'->s.k->>'outcome' = 'used') used,
       count(*) filter (where e.data->'stages'->s.k->>'outcome' = 'skipped') skipped,
       count(*) filter (where e.data->'stages'->s.k->>'outcome' = 'failed') failed,
       count(*) filter (where e.data->'stages'->s.k->>'outcome' = 'none') none,
       percentile_cont(0.5) within group (order by (e.data->'stages'->s.k->>'ms')::float) ms_p50,
       (select jsonb_object_agg(w, c) from (select e2.data->'stages'->s.k->>'why' w, count(*) c from pi.task_events e2
          where e2.type = 'core.stages' and e2.ts > now() - interval '7 days' and e2.data->'stages'->s.k ? 'why'
          group by 1 order by 2 desc limit 4) x) top_why
from pi.task_events e cross join (values ('understand'), ('recall'), ('plan'), ('act'), ('check'), ('report')) s(k)
where e.type = 'core.stages' and e.ts > now() - interval '7 days'
group by s.k order by s.k;

select e.ts, e.type, e.data->>'release' release, e.data->>'reason' reason,
       left((e.data - 'release' - 'reason' - 'actor')::text, 300) detail
from pi.task_events e
where e.type in ('exam.memory', 'exam.skipped') and e.ts > now() - interval '7 days'
order by e.ts desc limit 20;

select e.ts, e.data->>'version' v, i->>'key' k, i->>'status' st, i->>'value' val, left(i->>'detail', 200) detail
from pi.task_events e, jsonb_array_elements(e.data->'items') i
where e.type = 'checkup.daily' and i->>'key' in ('core_stages', 'core_exam', 'exam') and e.ts > now() - interval '7 days'
order by e.ts desc limit 15;

-- 41. 第 8 项收尾（12-07，1.1.0）：回归不能是 0 道 + 运行账本第二批（cap.cloud_sync / self_repair / voice_prepare / skills；12-09 补齐：cap.voice_read / voice_listen / web）。
--     基线 12-06：14 次 evolve.studied 里 13 次 0 条改动；回归验了几道、来自哪查不到；后台这四样坏了云端看不到。成功标准（先写好）：
--     ① 1.1.0 起每条 evolve.studied 的改动都带 checked ≥ 1 和 checked_from；验不了的那次 results 里写“回归不能是 0 道”，不再悄悄收下；
--     ② checked_from.human 占比逐渐下降（她自己通过的题够用了）；留出题的通过率不明显高于日常题（没被背下来）；
--     ③ 四个新 cap.* 都出现过（至少 voice_prepare 或 cloud_sync 会有；12-09 补的三个：语音通话每次记一笔
--        voice_read / voice_listen（used，带 engine）+ 朗读 / 识别 / 联网出错记 failed；联网每搜一次、每个网页读一次记 cap.web；
--        skills 成功加载技能也记 used），cloud_sync failed 同一种错一小时最多一条。
select e.ts, e.data->>'version' v, c->>'kind' kind, (c->>'checked')::int checked, c->'checked_from' from_,
       left(c->>'content', 120) content
from pi.task_events e, jsonb_array_elements(e.data->'changes') c
where e.type = 'evolve.studied' and e.ts > now() - interval '7 days'
order by e.ts desc limit 30;

select e.ts, left(r::text, 200) result
from pi.task_events e, jsonb_array_elements(e.data->'results') r
where e.type = 'evolve.studied' and e.ts > now() - interval '7 days' and r::text like '%0 道%'
order by e.ts desc limit 10;

select type, data->>'outcome' outcome, coalesce(data->>'which', data->>'result', data->>'name', '') sub, count(*) n,
       (array_agg(left(data->>'why', 160) order by ts desc))[1] last_why
from pi.task_events
where type in ('cap.cloud_sync', 'cap.self_repair', 'cap.voice_prepare', 'cap.skills', 'cap.voice_read', 'cap.voice_listen', 'cap.web') and ts > now() - interval '7 days'
group by 1, 2, 3 order by 1, 4 desc;

-- 42. 引擎选择按证据（12-07，local_brain.engine_path：这一轮快筛完的、别的模型比出来的，都算数）。12-07 他电脑上的实情：
--     27B 快筛出 b13030 最快（每秒写 2.0 vs 最新 b13035 的 1.74）、14B 实测 b13030 最快（22.7 每秒 vs 最新 b13034 的 7.8），
--     可没 engine_for 的模型全默认落到最新版——新的不一定快（同一个 27B 实聊 b12927 每秒 18.6、b13030 11.7）。成功标准（先写好）：
--     ① 他更新后，没实测过的模型开起来用的引擎（data->>'engine'）是有证据的那个：14B / 27B 开 b13030，不是最新的 b13034 / b13035；
--     ② engines.for 里快筛换的带 screen: true、细测赢的带按聊天长度的 write / turn；不再有“默认最新版、可它在别的模型上都输着”；
--     ③ 快筛一轮没筛完时不按半截成绩换引擎（“先换成它”的 away 只在整轮筛完的判定里出现），筛完后 engine_screen_target 归 0。
select e.ts, e.data->>'version' v, e.data->>'model' model, e.data->>'engine' engine,
       e.data->'engines'->'for' engine_for, e.data->'engines'->'screen' screen, e.data->'plan' plan
from pi.task_events e join pi.tasks t using (owner, task_id)
where t.meta->>'source' = 'program' and e.type = 'machine.brain' and e.ts > now() - interval '14 days'
order by e.ts desc limit 20;

-- 43. 进化缺口②的两类新信号（12-07，evolve.observe 排“走了弯路”的题 + memory_keeper 提示词收“他没明说的不满”）。
--     第 1 类：做成了但出错重试才走通的轮次，出“下次一次做对”的题（trace 附原做法，check_case 照旧把关）；
--     第 2 类：feedback 收“你确定吗”式追问、交了结果不接茬直接转话题（原话+高置信）。成功标准（先写好）：
--     ① evolve.reviewed 两周内有 self_made ≥ 1 且 made ≤ 5（出题上限没被带爆；本机 cases.jsonl 里 problem 含
--        “走了弯路”的题出现过、skipped 没有它的“检查没抓住”刷屏——本机对，不上云端）；
--     ② 队列变长是预期（pending/candidates 有数、出题照旧 ≤5/天、同类信号每天最多挑 2 条），不是放水；
--     ③ 第 3 类（没做完/出错）上线前先看本查询 ①：前两类的题在 studied 里有练习、有通过，再做下一类。
select e.ts, e.data->>'version' v, e.data->>'found' found, e.data->>'self_made' self_made, e.data->>'made' made,
       e.data->>'retested' retested, e.data->>'passed' passed, left(e.data->>'regressed', 200) regressed
from pi.task_events e
where e.type = 'evolve.reviewed' and e.ts > now() - interval '14 days'
order by e.ts desc limit 20;

-- 44. 方法挑得准、看得见（12-07，进化缺口③第一批：usage_stats 带 last_used、能力页“多久没用上”、
--     select_lessons 放不下时近期管用的整组优先）。成功标准（先写好）：
--     ① 题库重考成绩不降：evolve.studied 的 results 里 not_learned / 回退不因排序改动变多（挑得准是加权不是换心）；
--     ② 能力页每条方法显示“平时用上 X 次……N 天前用上过 / 还没用上过”（本机看，不上云端）；
--     ③ 提示里“学到的”一节仍 ≤1500 字（LESSON_BUDGET，本来就有上限，本机）；
--     ④ 会退休 / 会合并 / 防打架是③下一批：等 last_used 攒出“谁长期没用上”的数据再定冷宫门槛。
select e.ts, e.data->>'version' v, count(*) studied,
       count(*) filter (where left(r::text, 40) like '%not_learned%') not_learned
from pi.task_events e, jsonb_array_elements(e.data->'results') r
where e.type = 'evolve.studied' and e.ts > now() - interval '14 days'
group by 1, 2 order by 1 desc limit 20;

-- 45. 进化④：按模型的成绩进了每日复盘（12-08，能力页“按模型看成绩”+ 有依据的推荐只提醒不换）。
--     成功标准（先写好）：evolve.reviewed 的 data 里 models 是长度 1–4 的数组、每项有 model / n / rate；
--     同一条复盘里 rate、turns、found 等原有数字不变；推荐文本只在本机能力页展示（不进云端）。
select e.ts, jsonb_array_length(coalesce(e.data->'models', '[]'::jsonb)) models,
       e.data->'models' models_text
from pi.task_events e
where e.type = 'evolve.reviewed' and e.ts > now() - interval '7 days'
order by e.ts desc limit 5;

-- 46. 进化④b：新模型试用（12-08，先过她的旧题、差了直说、不自动换）。
--     成功标准（先写好）：evolve.model_trial 有记录、n ≤5、同一天不超过 2 条；
--     试完配置没被改（events 里不出现改模型 / 换路由类事件——换不换他定）。
select e.ts, e.data->>'model' model, (e.data->>'n')::int n, (e.data->>'passed')::int passed,
       e.data->>'worse' worse
from pi.task_events e
where e.type = 'evolve.model_trial' and e.ts > now() - interval '30 days'
order by e.ts desc limit 20;
