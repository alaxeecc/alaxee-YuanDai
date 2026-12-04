-- 记忆以新的为准（2026-12-05，用户：“记忆其实应该是以新的为准，本机和云端都不对”；看完方案说“继续”）
--
-- 1. 按改动发生的时间，不按哪边先到云端：没联网时改的，联网后照样按当时的时间排。
--    比现在的状态旧的否定 / 撤回：按时间记进经过，不改现在的状态（回执 stale）。
--    差不到 5 分钟的按到达先后（几台电脑的时钟差几分钟很常见）；时间比云端快 5 分钟以上的按云端收到的时间算。
-- 2. 同一条旧记忆（replaces 一样）有了好几个在用的说法：只留最新的，别的标成“被更新的改动替代：<编号>”，原文和经过都留着。
--    他把旧的一个说法找回来（撤回否定），那就是最新的改动，别的说法让给它。
-- 3. 她猜的和他否定过的一样：
--    · 他只否定、没说正确的 → 可以再猜（新记一条，以这次猜的为准）；
--    · 他已经说明了正确的（顺着更正 / 合并 / 更新的说法找到一条在用的、他亲口说的）→ 拒绝（overrides_user）；
--    · 她猜一条去替代他亲口说的那条 → 拒绝（overrides_user）。
--    学到的做事方法、她自己的事（不是关于他的）照旧：否定过的不原样再记（denied_guess）；她自己收起来的可以再记。
-- 不删任何记忆、不改已有数据；只换函数。

-- 经过按发生的时间排（以前按写进来的先后：旧的改动后到时会排在后面）
CREATE OR REPLACE FUNCTION pi.memory_json(m pi.memories) RETURNS jsonb LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT jsonb_build_object(
    'key', m.key, 'content', m.content, 'kind', m.kind, 'source', m.source, 'via', m.via,
    'evidence', m.evidence, 'tags', to_jsonb(m.tags), 'replaces', m.replaces,
    'said_at', pi.epoch(m.said_at), 'stored_at', pi.epoch(m.stored_at), 'status', m.status, 'version', m.version,
    'events', COALESCE((SELECT jsonb_agg(jsonb_build_object('action', e.action, 'reason', e.reason, 'at', pi.epoch(e.at))
                                         ORDER BY e.at, e.seq)
                        FROM pi.memory_events e
                        WHERE e.owner = m.owner AND e.key = m.key AND e.action <> 'created'), '[]'::jsonb))
$$;

-- 设备给的时间：没有就用现在；比云端快 5 分钟以上（那台电脑时间不对）也用现在
CREATE FUNCTION pi.clamp_time(t timestamptz) RETURNS timestamptz LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT CASE WHEN t IS NULL OR t > now() + interval '5 minutes' THEN now() ELSE t END
$$;

-- 一条记忆最后一次被否定的理由（在用的返回 NULL）
CREATE FUNCTION pi.last_negation(uid uuid, k text) RETURNS text LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT e.reason FROM pi.memory_events e JOIN pi.memories m ON m.owner = e.owner AND m.key = e.key
   WHERE e.owner = uid AND e.key = k AND e.action = 'negated' AND m.status = 'negated'
   ORDER BY e.at DESC, e.seq DESC LIMIT 1
$$;

-- 理由里写着的“谁替代了它”：合并成了 <编号> / 被更新的改动替代：<编号>（和远黛 memory.py 的 MERGE_MARK、NEWER_MARK 一致）
CREATE FUNCTION pi.merged_into(reason text) RETURNS text LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  SELECT substring(reason FROM '^合并成了 ([A-Za-z0-9._-]+)')
$$;
CREATE FUNCTION pi.newer_version(reason text) RETURNS text LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  SELECT substring(reason FROM '^被更新的改动替代[：:]([A-Za-z0-9._-]+)')
$$;

-- 这个说法最后一次被确认的时间：说的时间，或者后来被找回来（撤回否定）的时间
CREATE FUNCTION pi.version_time(uid uuid, k text) RETURNS timestamptz LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT GREATEST(m.said_at, COALESCE((SELECT max(e.at) FROM pi.memory_events e
                                        WHERE e.owner = uid AND e.key = k AND e.action = 'restored'), m.said_at))
    FROM pi.memories m WHERE m.owner = uid AND m.key = k
$$;

-- 这条被否定以后他说过的正确答案：顺着更正（replaces）、合并、更新的说法往下找，第一条在用的、他亲口说的
CREATE FUNCTION pi.stated_answer(uid uuid, start text) RETURNS text LANGUAGE sql STABLE SET search_path = '' AS $$
  WITH RECURSIVE chain(key, depth) AS (
    SELECT start, 0
    UNION
    SELECT nxt.key, c.depth + 1
      FROM chain c
      CROSS JOIN LATERAL (
        SELECT m2.key FROM pi.memories m2 WHERE m2.owner = uid AND m2.replaces = c.key
        UNION
        SELECT x FROM (SELECT pi.merged_into(pi.last_negation(uid, c.key)) AS x
                       UNION SELECT pi.newer_version(pi.last_negation(uid, c.key))) s WHERE x IS NOT NULL
      ) nxt
     WHERE c.depth < 50
  )
  SELECT m.key FROM chain c JOIN pi.memories m ON m.owner = uid AND m.key = c.key
   WHERE c.depth > 0 AND m.status = 'active' AND m.source = 'user_stated'
   ORDER BY c.depth LIMIT 1
$$;

-- 不是关于他的事（学到的做事方法、她自己的事、聊过的事……）：kind=lesson，或者带 kind: 标签（远黛 pi_cloud.kind_to_cloud）
CREATE FUNCTION pi.not_about_him(kind text, tags text[]) RETURNS boolean LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  -- 和 yuandai/memory.py 的 NOT_ABOUT_HIM 一致：lesson，加上按 event + kind: 标签存上来的 episode / self / knowledge
  SELECT kind = 'lesson' OR tags && ARRAY['kind:episode', 'kind:self', 'kind:knowledge']
$$;

REVOKE ALL ON FUNCTION pi.clamp_time(timestamptz), pi.last_negation(uuid, text), pi.merged_into(text),
  pi.newer_version(text), pi.version_time(uuid, text), pi.stated_answer(uuid, text), pi.not_about_him(text, text[])
  FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE FUNCTION pi.apply_memory_op(uid uuid, op jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  t text := op->>'type';
  k text := op->>'key';
  m pi.memories;
  same pi.memories;
  n pi.memories;
  rival pi.memories;
  at_time timestamptz := pi.clamp_time(pi.ts(op->'at'));
  said timestamptz;
  tag_list text[];
  not_his boolean;
  answer text;
  last_at timestamptz;
  before_state text;
  target text;
  newest_key text;
  newest_t timestamptz;
BEGIN
  IF k IS NULL OR k !~ '^[A-Za-z0-9._:-]{1,80}$' THEN
    RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_key');
  END IF;
  IF t = 'memory.add' THEN
    IF jsonb_typeof(op->'content') IS DISTINCT FROM 'string' OR length(op->>'content') NOT BETWEEN 1 AND 4000
       OR jsonb_typeof(op->'norm') IS DISTINCT FROM 'string' OR length(op->>'norm') NOT BETWEEN 1 AND 4000 THEN
      RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_content');
    END IF;
    IF COALESCE(op->>'source', '') NOT IN ('user_stated', 'agent_inferred', 'system')
       OR COALESCE(op->>'kind', '') NOT IN ('', 'preference', 'fact', 'event', 'plan', 'other', 'lesson')
       OR COALESCE(op->>'via', 'manual') NOT IN ('manual', 'agent', 'auto')
       OR pi.ts(op->'said_at') IS NULL
       OR (op ? 'tags' AND jsonb_typeof(op->'tags') IS DISTINCT FROM 'array') THEN
      RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_fields');
    END IF;
    SELECT * INTO m FROM pi.memories WHERE owner = uid AND key = k;
    IF FOUND THEN
      IF m.content = op->>'content' AND m.source = op->>'source' THEN
        RETURN jsonb_build_object('status', 'exists', 'key', k);
      END IF;
      RETURN jsonb_build_object('status', 'rejected', 'error', 'key_conflict', 'key', k);
    END IF;
    SELECT COALESCE(array_agg(left(x, 60)), '{}') INTO tag_list
      FROM jsonb_array_elements_text(COALESCE(op->'tags', '[]'::jsonb)) AS x;
    IF cardinality(tag_list) > 20 THEN
      RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_fields');
    END IF;
    -- 和一条有效记忆一字不差：不重复记
    SELECT * INTO same FROM pi.memories WHERE owner = uid AND norm = op->>'norm' AND status = 'active' LIMIT 1;
    IF FOUND THEN
      RETURN jsonb_build_object('status', 'exists', 'key', same.key);
    END IF;
    -- 被合并进别的记忆的：内容在合并后的那条里，已经记着
    SELECT * INTO same FROM pi.memories mm
     WHERE mm.owner = uid AND mm.norm = op->>'norm' AND mm.status = 'negated'
       AND pi.merged_into(pi.last_negation(uid, mm.key)) IS NOT NULL LIMIT 1;
    IF FOUND THEN
      RETURN jsonb_build_object('status', 'exists', 'key', pi.merged_into(pi.last_negation(uid, same.key)));
    END IF;
    IF op->>'source' <> 'user_stated' THEN
      not_his := pi.not_about_him(COALESCE(op->>'kind', ''), tag_list);
      -- 她猜一条去替代他亲口说的
      IF COALESCE(op->>'replaces', '') <> '' AND NOT not_his THEN
        SELECT * INTO n FROM pi.memories WHERE owner = uid AND key = op->>'replaces';
        IF FOUND AND n.source = 'user_stated' AND NOT pi.not_about_him(n.kind, n.tags) THEN
          RETURN jsonb_build_object('status', 'rejected', 'error', 'overrides_user', 'key', n.key);
        END IF;
      END IF;
      FOR n IN SELECT * FROM pi.memories WHERE owner = uid AND norm = op->>'norm' AND status = 'negated' LOOP
        IF not_his THEN
          IF 'kind:self' = ANY (tag_list) AND COALESCE(pi.last_negation(uid, n.key), '') ~ '^(做到了或不用了：|她后来说：)' THEN
            CONTINUE;      -- 她自己收起来的（答应的事做完了、改过主意）：又说了一样的，可以再记
          END IF;
          RETURN jsonb_build_object('status', 'rejected', 'error', 'denied_guess');
        END IF;
        answer := pi.stated_answer(uid, n.key);
        IF answer IS NOT NULL THEN
          RETURN jsonb_build_object('status', 'rejected', 'error', 'overrides_user', 'key', answer);
        END IF;
        -- 他只否定、没说正确的：可以再猜
      END LOOP;
    END IF;
    said := pi.clamp_time(pi.ts(op->'said_at'));
    INSERT INTO pi.memories (owner, key, content, norm, kind, source, via, evidence, tags, replaces, said_at)
    VALUES (uid, k, op->>'content', op->>'norm', COALESCE(op->>'kind', ''), op->>'source',
            COALESCE(op->>'via', 'manual'), left(COALESCE(op->>'evidence', ''), 4000), tag_list,
            left(COALESCE(op->>'replaces', ''), 80), said);
    INSERT INTO pi.memory_events (owner, key, action, at) VALUES (uid, k, 'created', said);
    -- 同一条旧记忆的几个说法：只留最新的
    IF COALESCE(op->>'replaces', '') <> '' THEN
      SELECT r.key, pi.version_time(uid, r.key) INTO newest_key, newest_t FROM pi.memories r
       WHERE r.owner = uid AND r.replaces = op->>'replaces' AND r.key <> k AND r.status = 'active'
       ORDER BY pi.version_time(uid, r.key) DESC, r.said_at DESC LIMIT 1;
      IF newest_key IS NOT NULL THEN
        IF newest_t > said THEN
          UPDATE pi.memories SET status = 'negated', version = version + 1 WHERE owner = uid AND key = k;
          INSERT INTO pi.memory_events (owner, key, action, reason, at)
          VALUES (uid, k, 'negated', '被更新的改动替代：' || newest_key, newest_t);
          RETURN jsonb_build_object('status', 'applied', 'key', k, 'superseded_by', newest_key);
        END IF;
        FOR rival IN SELECT * FROM pi.memories r
                      WHERE r.owner = uid AND r.replaces = op->>'replaces' AND r.key <> k AND r.status = 'active' FOR UPDATE LOOP
          UPDATE pi.memories SET status = 'negated', version = version + 1 WHERE owner = uid AND key = rival.key;
          INSERT INTO pi.memory_events (owner, key, action, reason, at)
          VALUES (uid, rival.key, 'negated', '被更新的改动替代：' || k, said);
        END LOOP;
      END IF;
    END IF;
    RETURN jsonb_build_object('status', 'applied', 'key', k);
  ELSIF t IN ('memory.negate', 'memory.restore') THEN
    SELECT * INTO m FROM pi.memories WHERE owner = uid AND key = k FOR UPDATE;
    IF NOT FOUND THEN
      RETURN jsonb_build_object('status', 'rejected', 'error', 'unknown_memory', 'key', k);
    END IF;
    target := CASE WHEN t = 'memory.negate' THEN 'negated' ELSE 'active' END;
    SELECT max(e.at) INTO last_at FROM pi.memory_events e WHERE e.owner = uid AND e.key = k AND e.action <> 'created';
    last_at := GREATEST(m.said_at, COALESCE(last_at, m.said_at));
    IF at_time < last_at - interval '5 minutes' THEN
      -- 比现在的状态旧（没联网时改的，后来才发上来）：按时间记进经过，不改现在的状态
      SELECT CASE WHEN e.action = 'negated' THEN 'negated' ELSE 'active' END INTO before_state
        FROM pi.memory_events e WHERE e.owner = uid AND e.key = k AND e.at <= at_time
       ORDER BY e.at DESC, e.seq DESC LIMIT 1;
      IF COALESCE(before_state, 'active') = target THEN
        RETURN jsonb_build_object('status', 'unchanged', 'key', k);
      END IF;
      INSERT INTO pi.memory_events (owner, key, action, reason, at)
      VALUES (uid, k, CASE WHEN t = 'memory.negate' THEN 'negated' ELSE 'restored' END,
              left(COALESCE(op->>'reason', ''), 1000), at_time);
      RETURN jsonb_build_object('status', 'stale', 'key', k);
    END IF;
    IF m.status = target THEN
      RETURN jsonb_build_object('status', 'unchanged', 'key', k);
    END IF;
    UPDATE pi.memories SET status = target, version = version + 1 WHERE owner = uid AND key = k;
    INSERT INTO pi.memory_events (owner, key, action, reason, at)
    VALUES (uid, k, CASE WHEN t = 'memory.negate' THEN 'negated' ELSE 'restored' END,
            left(COALESCE(op->>'reason', ''), 1000), at_time);
    -- 他把旧的一个说法找回来：这是最新的改动，同一条旧记忆的别的说法让给它
    IF t = 'memory.restore' AND m.replaces <> '' THEN
      FOR rival IN SELECT * FROM pi.memories r
                    WHERE r.owner = uid AND r.replaces = m.replaces AND r.key <> k AND r.status = 'active' FOR UPDATE LOOP
        UPDATE pi.memories SET status = 'negated', version = version + 1 WHERE owner = uid AND key = rival.key;
        INSERT INTO pi.memory_events (owner, key, action, reason, at)
        VALUES (uid, rival.key, 'negated', '被更新的改动替代：' || k, at_time);
      END LOOP;
    END IF;
    RETURN jsonb_build_object('status', 'applied', 'key', k);
  ELSIF t = 'memory.purge' THEN
    -- 清掉不是记忆的垃圾（语音转错、误输入）：只认 junk 开头的理由；原文和经过一起删，留一条不含原文的清理记录
    IF COALESCE(op->>'reason', '') !~ '^junk(:[a-z_]{1,40})?$' THEN
      RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_reason', 'key', k);
    END IF;
    SELECT * INTO m FROM pi.memories WHERE owner = uid AND key = k FOR UPDATE;
    IF NOT FOUND THEN
      IF EXISTS (SELECT 1 FROM pi.memory_purges p WHERE p.owner = uid AND p.key = k) THEN
        RETURN jsonb_build_object('status', 'unchanged', 'key', k);
      END IF;
      RETURN jsonb_build_object('status', 'rejected', 'error', 'unknown_memory', 'key', k);
    END IF;
    PERFORM set_config('pi.purge_key', uid::text || '/' || k, true);
    DELETE FROM pi.memory_events WHERE owner = uid AND key = k;
    DELETE FROM pi.memories WHERE owner = uid AND key = k;
    PERFORM set_config('pi.purge_key', '', true);
    INSERT INTO pi.memory_purges (owner, key, reason, at) VALUES (uid, k, op->>'reason', at_time);
    RETURN jsonb_build_object('status', 'applied', 'key', k);
  END IF;
  RETURN jsonb_build_object('status', 'rejected', 'error', 'unknown_type');
END $$;

REVOKE ALL ON FUNCTION pi.apply_memory_op(uuid, jsonb) FROM PUBLIC, anon, authenticated;
