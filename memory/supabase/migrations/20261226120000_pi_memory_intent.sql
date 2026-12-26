-- 2026-12-26：区分用户选择、用户撤回、更正替换与系统整理；状态只是当前投影。
-- 旧事件 intent=''，继续按既有 reason 和 replaces 规则兼容读取。

ALTER TABLE pi.memory_events ADD COLUMN IF NOT EXISTS intent text NOT NULL DEFAULT ''
  CHECK (intent IN ('', 'withdraw', 'replace', 'merge', 'superseded', 'restore', 'retire', 'stale'));

CREATE OR REPLACE FUNCTION pi.memory_json(m pi.memories) RETURNS jsonb LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT jsonb_build_object(
    'key', m.key, 'content', m.content, 'kind', m.kind, 'source', m.source, 'via', m.via,
    'evidence', m.evidence, 'tags', to_jsonb(m.tags), 'replaces', m.replaces,
    'said_at', pi.epoch(m.said_at), 'stored_at', pi.epoch(m.stored_at), 'status', m.status, 'version', m.version,
    'events', COALESCE((SELECT jsonb_agg(jsonb_build_object('action', e.action, 'reason', e.reason, 'at', pi.epoch(e.at)) || CASE WHEN e.intent <> '' THEN jsonb_build_object('intent', e.intent) ELSE '{}'::jsonb END
                                         ORDER BY e.at, e.seq)
                        FROM pi.memory_events e
                        WHERE e.owner = m.owner AND e.key = m.key AND e.action <> 'created'), '[]'::jsonb))
$$;

-- 委托旧函数处理新增时，它也会比较兄弟版本，不能把迟到的恢复当成选择。
CREATE OR REPLACE FUNCTION pi.version_time(uid uuid, k text) RETURNS timestamptz LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT GREATEST(m.said_at, (SELECT max(e.at) FROM pi.memory_events e
                              WHERE e.owner = uid AND e.key = k AND e.action = 'restored' AND e.intent <> 'stale'))
    FROM pi.memories m WHERE m.owner = uid AND m.key = k
$$;

CREATE OR REPLACE FUNCTION pi.settle_memory_chain(uid uuid, start text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  latest record;
  winner text;
  latest_at timestamptz;
  want text;
  comp_keys text[];
  rec record;
BEGIN
  WITH RECURSIVE edges(a, b) AS (
      SELECT key, replaces FROM pi.memories WHERE owner = uid AND replaces <> ''
      UNION
      SELECT replaces, key FROM pi.memories WHERE owner = uid AND replaces <> ''
    ), comp(key) AS (
      SELECT start
      UNION
      SELECT e.b FROM edges e JOIN comp c ON e.a = c.key
    )
  SELECT array_agg(m.key) INTO comp_keys FROM pi.memories m JOIN comp c ON c.key = m.key WHERE m.owner = uid;
  -- 单条记忆没有链可裁：按到达先后的规则已经写进状态，不再用时间重排
  IF comp_keys IS NULL OR cardinality(comp_keys) < 2 THEN RETURN; END IF;
  WITH RECURSIVE edges(a, b) AS (
      SELECT key, replaces FROM pi.memories WHERE owner = uid AND replaces <> ''
      UNION
      SELECT replaces, key FROM pi.memories WHERE owner = uid AND replaces <> ''
    ), comp(key) AS (
      SELECT start
      UNION
      SELECT e.b FROM edges e JOIN comp c ON e.a = c.key
    ), cand(at, prio, kind, key) AS (
      SELECT m.said_at, 1, 'create', m.key FROM pi.memories m JOIN comp c ON c.key = m.key
       WHERE m.owner = uid AND m.status = 'active'
      UNION ALL
      SELECT e.at, 2, 'restore', e.key FROM pi.memory_events e JOIN comp c ON c.key = e.key
       WHERE e.owner = uid AND (e.intent = 'restore' OR (e.intent = '' AND e.action = 'restored'))
      UNION ALL
      SELECT e.at, 1, 'withdraw', e.key FROM pi.memory_events e JOIN comp c ON c.key = e.key
       WHERE e.owner = uid AND e.action = 'negated' AND e.intent = 'withdraw'
      UNION ALL
      SELECT e.at, 1, 'retire', e.key FROM pi.memory_events e JOIN comp c ON c.key = e.key
       WHERE e.owner = uid AND e.action = 'negated' AND (
          e.intent = 'retire' OR (e.intent = '' AND (
            e.reason LIKE '做到了或不用了：%' OR e.reason LIKE '她后来说：%'
            OR e.reason LIKE '她自己换掉的：%' OR e.reason LIKE '她自己在实践中发现这条没帮上：%'
            OR e.reason LIKE '她自己在实践中验证过了，换成了转正的那一条%'
            OR e.reason LIKE '她自己在实践中发现这条不对：%')))
      UNION ALL
      SELECT e.at, 1, 'withdraw', e.key FROM pi.memory_events e JOIN comp c ON c.key = e.key
       WHERE e.owner = uid AND e.action = 'negated' AND e.intent = ''
         AND e.reason NOT LIKE '被更新的改动替代：%'
            AND e.reason NOT LIKE '合并成了 %' AND e.reason NOT LIKE '做到了或不用了：%'
            AND e.reason NOT LIKE '她后来说：%' AND e.reason NOT LIKE '她自己换掉的：%'
          AND e.reason NOT LIKE '她自己在实践中发现这条没帮上：%'
          AND e.reason NOT LIKE '她自己在实践中验证过了，换成了转正的那一条%'
          AND e.reason NOT LIKE '她自己在实践中发现这条不对：%'
          AND (NOT EXISTS (SELECT 1 FROM pi.memories ch WHERE ch.owner = uid AND ch.replaces = e.key)
               OR EXISTS (SELECT 1 FROM pi.memory_events r WHERE r.owner = uid AND r.key = e.key
                          AND (r.intent = 'restore' OR (r.intent = '' AND r.action = 'restored')) AND r.at <= e.at))
    )
  SELECT key, kind, at INTO latest FROM cand ORDER BY at DESC, prio DESC, key DESC LIMIT 1;
  IF NOT FOUND THEN RETURN; END IF;
  winner := CASE WHEN latest.kind IN ('withdraw', 'retire') THEN NULL ELSE latest.key END;
  latest_at := latest.at;
  FOR rec IN SELECT m.key, m.status FROM pi.memories m
               WHERE m.owner = uid AND m.key = ANY(comp_keys) LOOP
    want := CASE WHEN rec.key = winner THEN 'active' ELSE 'negated' END;
    IF rec.status <> want THEN
      UPDATE pi.memories SET status = want,
             version = version + 1 WHERE owner = uid AND key = rec.key;
      IF winner IS NOT NULL AND rec.status = 'active' THEN
        INSERT INTO pi.memory_events (owner, key, action, reason, at, intent)
        VALUES (uid, rec.key, 'negated', '被更新的改动替代：' || winner, latest_at, 'superseded');
      END IF;
    END IF;
  END LOOP;
END $$;

-- 旧的 apply_memory_op（新增、清垃圾）原样保留，改个名字给新函数委托；不删任何数据、不改任何函数权限
DO $do$
BEGIN
  IF to_regprocedure('pi.apply_memory_op_legacy(uuid,jsonb)') IS NULL THEN
    ALTER FUNCTION pi.apply_memory_op(uuid, jsonb) RENAME TO apply_memory_op_legacy;
  END IF;
END $do$;

-- 新入口：否定 / 恢复按 intent 记事件并裁整条更正链；新增和清垃圾仍走旧函数
CREATE OR REPLACE FUNCTION pi.apply_memory_op(uid uuid, op jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  t text := op->>'type';
  k text := op->>'key';
  op_intent text := COALESCE(op->>'intent', '');
  res jsonb;
  m pi.memories;
  at_time timestamptz := pi.clamp_time(pi.ts(op->'at'));
  target text;
  last_at timestamptz;
  before_state text;
BEGIN
  IF op_intent NOT IN ('', 'withdraw', 'replace', 'merge', 'superseded', 'restore', 'retire', 'stale')
     OR (t = 'memory.restore' AND op_intent NOT IN ('', 'restore', 'stale'))
     OR (t = 'memory.negate' AND op_intent = 'restore') THEN
    RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_fields');
  END IF;
  IF t IN ('memory.negate', 'memory.restore') THEN
    IF k IS NULL OR k !~ '^[A-Za-z0-9._:-]{1,80}$' THEN
      RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_key');
    END IF;
    SELECT * INTO m FROM pi.memories WHERE owner = uid AND key = k FOR UPDATE;
    IF NOT FOUND THEN
      RETURN jsonb_build_object('status', 'rejected', 'error', 'unknown_memory', 'key', k);
    END IF;
    target := CASE WHEN t = 'memory.negate' THEN 'negated' ELSE 'active' END;
    SELECT max(e.at) INTO last_at FROM pi.memory_events e
     WHERE e.owner = uid AND e.key = k AND e.action <> 'created' AND e.intent <> 'stale';
    last_at := GREATEST(m.said_at, COALESCE(last_at, m.said_at));
    IF op_intent = 'stale' OR at_time < last_at - interval '5 minutes' THEN
      -- 比现在的状态旧（没联网时改的，后来才发上来）：按时间记进经过，不改现在的状态；
      -- intent 记为 stale，这条经过不参与整条更正链的裁决
      SELECT CASE WHEN e.action = 'negated' THEN 'negated' ELSE 'active' END INTO before_state
        FROM pi.memory_events e WHERE e.owner = uid AND e.key = k AND e.at <= at_time
       ORDER BY e.at DESC, e.seq DESC LIMIT 1;
      IF op_intent <> 'stale' AND COALESCE(before_state, 'active') = target THEN
        RETURN jsonb_build_object('status', 'unchanged', 'key', k);
      END IF;
      INSERT INTO pi.memory_events (owner, key, action, reason, at, intent)
      VALUES (uid, k, CASE WHEN t = 'memory.negate' THEN 'negated' ELSE 'restored' END,
              left(COALESCE(op->>'reason', ''), 1000), at_time, 'stale');
      RETURN jsonb_build_object('status', 'stale', 'key', k);
    END IF;
    -- 明确撤回 / 明确恢复：即使状态看起来一样也记下来（撤回整条链、恢复旧说法都要靠它）
    IF m.status = target AND NOT (t = 'memory.restore' AND op_intent = 'restore')
       AND NOT (t = 'memory.negate' AND op_intent = 'withdraw') THEN
      RETURN jsonb_build_object('status', 'unchanged', 'key', k);
    END IF;
    IF m.status <> target THEN
      UPDATE pi.memories SET status = target, version = version + 1 WHERE owner = uid AND key = k;
    END IF;
    INSERT INTO pi.memory_events (owner, key, action, reason, at, intent)
    VALUES (uid, k, CASE WHEN t = 'memory.negate' THEN 'negated' ELSE 'restored' END,
            left(COALESCE(op->>'reason', ''), 1000), at_time, op_intent);
    PERFORM pi.settle_memory_chain(uid, k);
    RETURN jsonb_build_object('status', 'applied', 'key', k);
  END IF;
  res := pi.apply_memory_op_legacy(uid, op);
  IF t = 'memory.add' AND COALESCE(res->>'status', '') IN ('applied', 'exists')
     AND COALESCE(res->>'key', '') ~ '^[A-Za-z0-9._:-]{1,80}$' THEN
    PERFORM pi.settle_memory_chain(uid, res->>'key');
  END IF;
  RETURN res;
END $$;


REVOKE ALL ON FUNCTION pi.apply_memory_op(uuid, jsonb) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION pi.apply_memory_op_legacy(uuid, jsonb) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION pi.settle_memory_chain(uuid, text) FROM PUBLIC, anon, authenticated;
