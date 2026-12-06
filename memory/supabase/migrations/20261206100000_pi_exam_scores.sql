-- 发布关卡看记忆考试的分数（2026-12-06，TOP_AGENT.md〇-1，他 12-05 看过顺序说“先记下来”，12-06 说“继续”）
--
-- 他的远黛空闲时用免费模型自动考记忆考试，分数作为 exam.memory 事件跟着运行记录传到云端（和 machine.brain 一样，
-- 登录的主人经 pi_task_append 写）。出安装包的机器（公开仓库的 GitHub Actions）发布前要看最新分数，掉了不出包；
-- 它手里只有远黛里本来就带着的 Publishable key，没有登录，所以这个函数允许匿名调用。
--
-- 只给分数，不给别的：只看 exam.memory 这一种事件，只挑几个数字和版本号、模型名（不给题目内容、回答、记忆、任务编号）。
-- 只读，不改任何数据、不建表、不删东西。

CREATE FUNCTION public.pi_exam_scores(lim integer DEFAULT 40) RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = '' AS $$
  SELECT COALESCE(jsonb_agg(x.j ORDER BY x.ts DESC), '[]'::jsonb)
  FROM (
    SELECT e.ts, jsonb_build_object(
      'ts', pi.epoch(e.ts),
      'version', left(COALESCE(e.data->>'version', ''), 40),
      'exam_v', left(COALESCE(e.data->>'exam_v', ''), 20),
      'model', left(COALESCE(e.data->>'model', ''), 80),
      'passed', CASE WHEN jsonb_typeof(e.data->'passed') = 'number' THEN e.data->'passed' END,
      'valid', CASE WHEN jsonb_typeof(e.data->'valid') = 'number' THEN e.data->'valid' END,
      'total', CASE WHEN jsonb_typeof(e.data->'total') = 'number' THEN e.data->'total' END,
      'complete', COALESCE(e.data->'complete' = 'true'::jsonb, false)) AS j
    FROM pi.task_events e
    WHERE e.type = 'exam.memory'
      AND e.owner = (SELECT o.user_id FROM pi.owners o LIMIT 1)
    ORDER BY e.ts DESC
    LIMIT GREATEST(1, LEAST(COALESCE(lim, 40), 100))
  ) x
$$;

REVOKE ALL ON FUNCTION public.pi_exam_scores(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.pi_exam_scores(integer) TO anon, authenticated;
