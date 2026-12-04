-- 清掉记忆里的垃圾（2026-12-05，用户：“不删除的只是记忆，而不是其他设置，记忆中如果有些无用的垃圾数据也可以清除，
-- 比如语音输入转错的，一些误输入的，并非是真的记忆，不要死板”；同一条里说“做”）
--
-- 真的记忆照旧只能否定 / 纠正。新加一种改动 memory.purge：理由必须是 junk 开头（junk:asr 语音转错、junk:typo 误输入、
-- junk:not_memory 不是记忆、junk:user 他自己点的删除）。原文和经过一起删掉；留一条清理记录（编号、理由、时间，不含原文）。
-- 删除只有这个函数能做：触发器只在函数内部设了 pi.purge_key = 这一条时放行，别的删除照样拒绝。

CREATE TABLE pi.memory_purges (
  seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  owner uuid NOT NULL REFERENCES pi.owners(user_id),
  key text NOT NULL,
  reason text NOT NULL CHECK (length(reason) <= 80),
  at timestamptz NOT NULL,
  stored_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX memory_purges_key ON pi.memory_purges (owner, key);
REVOKE ALL ON pi.memory_purges FROM PUBLIC;
REVOKE ALL ON pi.memory_purges FROM anon, authenticated;
ALTER TABLE pi.memory_purges ENABLE ROW LEVEL SECURITY;
CREATE TRIGGER keep_memory_purges BEFORE DELETE OR UPDATE ON pi.memory_purges FOR EACH ROW EXECUTE FUNCTION pi.refuse_change();
CREATE TRIGGER keep_memory_purges_t BEFORE TRUNCATE ON pi.memory_purges FOR EACH STATEMENT EXECUTE FUNCTION pi.refuse_delete();

-- 只放行“函数正在清的这一条”
CREATE FUNCTION pi.allow_purge() RETURNS trigger LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF COALESCE(current_setting('pi.purge_key', true), '') = OLD.owner::text || '/' || OLD.key THEN
    RETURN OLD;
  END IF;
  RAISE EXCEPTION 'pi_keep: 记忆和经历不能删除' USING ERRCODE = 'P0001';
END $$;
REVOKE ALL ON FUNCTION pi.allow_purge() FROM PUBLIC, anon, authenticated;

DROP TRIGGER keep_memories ON pi.memories;
CREATE TRIGGER keep_memories BEFORE DELETE ON pi.memories FOR EACH ROW EXECUTE FUNCTION pi.allow_purge();
DROP TRIGGER keep_memory_events ON pi.memory_events;
CREATE TRIGGER keep_memory_events BEFORE UPDATE ON pi.memory_events FOR EACH ROW EXECUTE FUNCTION pi.refuse_change();
CREATE TRIGGER keep_memory_events_d BEFORE DELETE ON pi.memory_events FOR EACH ROW EXECUTE FUNCTION pi.allow_purge();

CREATE OR REPLACE FUNCTION pi.apply_memory_op(uid uuid, op jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  t text := op->>'type';
  k text := op->>'key';
  m pi.memories;
  same pi.memories;
  at_time timestamptz := COALESCE(pi.ts(op->'at'), now());
  tag_list text[];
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
    -- 和一条有效记忆一字不差：不重复记
    SELECT * INTO same FROM pi.memories WHERE owner = uid AND norm = op->>'norm' AND status = 'active' LIMIT 1;
    IF FOUND THEN
      RETURN jsonb_build_object('status', 'exists', 'key', same.key);
    END IF;
    -- 你否定过的猜测，她不能原样再猜一遍（你自己说出来的可以记）
    IF op->>'source' <> 'user_stated'
       AND EXISTS (SELECT 1 FROM pi.memories WHERE owner = uid AND norm = op->>'norm' AND status = 'negated') THEN
      RETURN jsonb_build_object('status', 'rejected', 'error', 'denied_guess');
    END IF;
    SELECT COALESCE(array_agg(left(x, 60)), '{}') INTO tag_list
      FROM jsonb_array_elements_text(COALESCE(op->'tags', '[]'::jsonb)) AS x;
    IF cardinality(tag_list) > 20 THEN
      RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_fields');
    END IF;
    INSERT INTO pi.memories (owner, key, content, norm, kind, source, via, evidence, tags, replaces, said_at)
    VALUES (uid, k, op->>'content', op->>'norm', COALESCE(op->>'kind', ''), op->>'source',
            COALESCE(op->>'via', 'manual'), left(COALESCE(op->>'evidence', ''), 4000), tag_list,
            left(COALESCE(op->>'replaces', ''), 80), pi.ts(op->'said_at'));
    INSERT INTO pi.memory_events (owner, key, action, at) VALUES (uid, k, 'created', pi.ts(op->'said_at'));
    RETURN jsonb_build_object('status', 'applied', 'key', k);
  ELSIF t IN ('memory.negate', 'memory.restore') THEN
    SELECT * INTO m FROM pi.memories WHERE owner = uid AND key = k FOR UPDATE;
    IF NOT FOUND THEN
      RETURN jsonb_build_object('status', 'rejected', 'error', 'unknown_memory', 'key', k);
    END IF;
    IF (t = 'memory.negate' AND m.status = 'negated') OR (t = 'memory.restore' AND m.status = 'active') THEN
      RETURN jsonb_build_object('status', 'unchanged', 'key', k);
    END IF;
    UPDATE pi.memories SET status = CASE WHEN t = 'memory.negate' THEN 'negated' ELSE 'active' END,
                           version = version + 1
     WHERE owner = uid AND key = k;
    INSERT INTO pi.memory_events (owner, key, action, reason, at)
    VALUES (uid, k, CASE WHEN t = 'memory.negate' THEN 'negated' ELSE 'restored' END,
            left(COALESCE(op->>'reason', ''), 1000), at_time);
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
