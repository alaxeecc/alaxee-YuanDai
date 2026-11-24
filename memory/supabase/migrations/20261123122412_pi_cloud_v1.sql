-- PI 云端 v1（2026-11-23，用户授权在 Supabase 项目 alaxee-intelligence 上建立；已作为迁移 20261123122412_pi_cloud_v1 应用）
--
-- 长期记忆与任务经历的权威保存方。远黛（或以后的其他入口）只能通过下面 public.pi_* 函数访问，
-- 表在 pi schema 里，anon / authenticated 都没有直接读写权限。
--
-- 规则（来自 PI 已定下的设计，见 memory/docs 与 docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md）：
-- - 只有一个主人：第一个调用 pi_claim() 的登录账号；其他账号什么都读写不了。
-- - 什么都不删：记忆、记忆的经过、任务、任务事件都不能删除、清空；记忆内容和任务事件写入后不能改。
--   记忆只能被否定（negated，原文和经过保留）或撤回否定；纠正 = 否定旧的 + 新增一条 replaces=旧 key。
-- - “你说的”（user_stated）和“她猜的”（agent_inferred）分开；你否定过的猜测，她不能原样再猜一遍。
-- - 每个写操作带 op_id：重发同一个操作得到原来的回执，不会多出记录（至少一次投递 + 服务端幂等）。
-- - 任务事件按 (task_id, seq) 保存，event_id 幂等；同一 event_id 内容不同 → 冲突，不覆盖；
--   时间线如实报告缺了哪些序号，不把缺失伪装成完整。
-- - 只在事务提交后返回回执。

CREATE SCHEMA IF NOT EXISTS pi;
REVOKE ALL ON SCHEMA pi FROM PUBLIC;
REVOKE ALL ON SCHEMA pi FROM anon, authenticated, service_role;

-- ---------------------------------------------------------------- 表

CREATE TABLE pi.owners (
  user_id uuid PRIMARY KEY REFERENCES auth.users(id),
  claimed_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX owners_only_one ON pi.owners ((true));

CREATE TABLE pi.memories (
  owner uuid NOT NULL REFERENCES pi.owners(user_id),
  key text NOT NULL CHECK (key ~ '^[A-Za-z0-9._:-]{1,80}$'),
  content text NOT NULL CHECK (length(content) BETWEEN 1 AND 4000),
  norm text NOT NULL CHECK (length(norm) BETWEEN 1 AND 4000),
  kind text NOT NULL DEFAULT '' CHECK (kind IN ('', 'preference', 'fact', 'event', 'plan', 'other', 'lesson')),
  source text NOT NULL CHECK (source IN ('user_stated', 'agent_inferred', 'system')),
  via text NOT NULL DEFAULT 'manual' CHECK (via IN ('manual', 'agent', 'auto')),
  evidence text NOT NULL DEFAULT '' CHECK (length(evidence) <= 4000),
  tags text[] NOT NULL DEFAULT '{}' CHECK (cardinality(tags) <= 20),
  replaces text NOT NULL DEFAULT '' CHECK (length(replaces) <= 80),
  said_at timestamptz NOT NULL,
  stored_at timestamptz NOT NULL DEFAULT now(),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'negated')),
  version integer NOT NULL DEFAULT 1,
  PRIMARY KEY (owner, key)
);
CREATE INDEX memories_norm ON pi.memories (owner, norm);

CREATE TABLE pi.memory_events (
  seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  owner uuid NOT NULL,
  key text NOT NULL,
  action text NOT NULL CHECK (action IN ('created', 'negated', 'restored')),
  reason text NOT NULL DEFAULT '' CHECK (length(reason) <= 1000),
  at timestamptz NOT NULL,
  stored_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (owner, key) REFERENCES pi.memories(owner, key)
);
CREATE INDEX memory_events_key ON pi.memory_events (owner, key, seq);

CREATE TABLE pi.ops (
  owner uuid NOT NULL REFERENCES pi.owners(user_id),
  op_id text NOT NULL CHECK (op_id ~ '^[A-Za-z0-9._:-]{1,120}$'),
  digest text NOT NULL,
  receipt jsonb NOT NULL,
  stored_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner, op_id)
);

CREATE TABLE pi.tasks (
  owner uuid NOT NULL REFERENCES pi.owners(user_id),
  task_id text NOT NULL CHECK (task_id ~ '^[A-Za-z0-9-]{1,80}$'),
  goal text NOT NULL DEFAULT '' CHECK (length(goal) <= 20000),
  status text NOT NULL DEFAULT '' CHECK (length(status) <= 40),
  meta jsonb NOT NULL DEFAULT '{}' CHECK (octet_length(meta::text) <= 65536),
  started_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner, task_id)
);
CREATE INDEX tasks_recent ON pi.tasks (owner, started_at DESC);

CREATE TABLE pi.task_events (
  owner uuid NOT NULL,
  task_id text NOT NULL,
  seq integer NOT NULL CHECK (seq BETWEEN 1 AND 1000000),
  event_id text NOT NULL CHECK (length(event_id) BETWEEN 1 AND 160),
  type text NOT NULL CHECK (length(type) BETWEEN 1 AND 80),
  actor text NOT NULL DEFAULT '' CHECK (length(actor) <= 40),
  schema_version text NOT NULL DEFAULT '' CHECK (length(schema_version) <= 80),
  ts timestamptz NOT NULL,
  data jsonb NOT NULL DEFAULT '{}' CHECK (octet_length(data::text) <= 65536),
  digest text NOT NULL,
  stored_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner, task_id, seq),
  UNIQUE (owner, event_id),
  FOREIGN KEY (owner, task_id) REFERENCES pi.tasks(owner, task_id)
);

REVOKE ALL ON ALL TABLES IN SCHEMA pi FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA pi FROM anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA pi FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA pi FROM anon, authenticated;
ALTER TABLE pi.owners ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi.memories ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi.memory_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi.ops ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi.tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi.task_events ENABLE ROW LEVEL SECURITY;
-- 没有任何 policy：即使以后误加了表权限，经 Data API 也读写不到；只有下面的函数（属主执行）能访问。

-- ---------------------------------------------------------------- 守护：什么都不删，写下的不改

CREATE FUNCTION pi.refuse_delete() RETURNS trigger LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  RAISE EXCEPTION 'pi_keep: 记忆和经历不能删除' USING ERRCODE = 'P0001';
END $$;

CREATE FUNCTION pi.refuse_change() RETURNS trigger LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  RAISE EXCEPTION 'pi_keep: 写下的内容不能改写' USING ERRCODE = 'P0001';
END $$;

CREATE FUNCTION pi.memory_guard() RETURNS trigger LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF (NEW.owner, NEW.key, NEW.content, NEW.norm, NEW.kind, NEW.source, NEW.via, NEW.evidence, NEW.tags,
      NEW.replaces, NEW.said_at, NEW.stored_at)
     IS DISTINCT FROM
     (OLD.owner, OLD.key, OLD.content, OLD.norm, OLD.kind, OLD.source, OLD.via, OLD.evidence, OLD.tags,
      OLD.replaces, OLD.said_at, OLD.stored_at) THEN
    RAISE EXCEPTION 'pi_keep: 记忆的原文不能改写，只能否定或纠正' USING ERRCODE = 'P0001';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER keep_owners BEFORE DELETE ON pi.owners FOR EACH ROW EXECUTE FUNCTION pi.refuse_delete();
CREATE TRIGGER keep_owners_t BEFORE TRUNCATE ON pi.owners FOR EACH STATEMENT EXECUTE FUNCTION pi.refuse_delete();
CREATE TRIGGER keep_memories BEFORE DELETE ON pi.memories FOR EACH ROW EXECUTE FUNCTION pi.refuse_delete();
CREATE TRIGGER keep_memories_t BEFORE TRUNCATE ON pi.memories FOR EACH STATEMENT EXECUTE FUNCTION pi.refuse_delete();
CREATE TRIGGER guard_memories BEFORE UPDATE ON pi.memories FOR EACH ROW EXECUTE FUNCTION pi.memory_guard();
CREATE TRIGGER keep_memory_events BEFORE DELETE OR UPDATE ON pi.memory_events FOR EACH ROW EXECUTE FUNCTION pi.refuse_change();
CREATE TRIGGER keep_memory_events_t BEFORE TRUNCATE ON pi.memory_events FOR EACH STATEMENT EXECUTE FUNCTION pi.refuse_delete();
CREATE TRIGGER keep_ops BEFORE DELETE OR UPDATE ON pi.ops FOR EACH ROW EXECUTE FUNCTION pi.refuse_change();
CREATE TRIGGER keep_ops_t BEFORE TRUNCATE ON pi.ops FOR EACH STATEMENT EXECUTE FUNCTION pi.refuse_delete();
CREATE TRIGGER keep_tasks BEFORE DELETE ON pi.tasks FOR EACH ROW EXECUTE FUNCTION pi.refuse_delete();
CREATE TRIGGER keep_tasks_t BEFORE TRUNCATE ON pi.tasks FOR EACH STATEMENT EXECUTE FUNCTION pi.refuse_delete();
CREATE TRIGGER keep_task_events BEFORE DELETE OR UPDATE ON pi.task_events FOR EACH ROW EXECUTE FUNCTION pi.refuse_change();
CREATE TRIGGER keep_task_events_t BEFORE TRUNCATE ON pi.task_events FOR EACH STATEMENT EXECUTE FUNCTION pi.refuse_delete();

-- ---------------------------------------------------------------- 内部工具

-- 当前登录的主人；不是主人就报错（pi_not_owner / pi_not_signed_in）
CREATE FUNCTION pi.require_owner() RETURNS uuid LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  uid uuid := auth.uid();
BEGIN
  IF uid IS NULL THEN
    RAISE EXCEPTION 'pi_not_signed_in: 没有登录' USING ERRCODE = 'P0001';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pi.owners o WHERE o.user_id = uid) THEN
    RAISE EXCEPTION 'pi_not_owner: 这个账号不是这份记忆的主人' USING ERRCODE = 'P0001';
  END IF;
  RETURN uid;
END $$;

CREATE FUNCTION pi.ts(v jsonb) RETURNS timestamptz LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  -- 远黛发来的时间是 Unix 秒（浮点）
  SELECT CASE WHEN jsonb_typeof(v) = 'number' AND (v::text)::numeric BETWEEN 0 AND 32503680000
              THEN to_timestamp((v::text)::double precision) END
$$;

CREATE FUNCTION pi.epoch(t timestamptz) RETURNS double precision LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  SELECT extract(epoch FROM t)::double precision
$$;

CREATE FUNCTION pi.memory_json(m pi.memories) RETURNS jsonb LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT jsonb_build_object(
    'key', m.key, 'content', m.content, 'kind', m.kind, 'source', m.source, 'via', m.via,
    'evidence', m.evidence, 'tags', to_jsonb(m.tags), 'replaces', m.replaces,
    'said_at', pi.epoch(m.said_at), 'stored_at', pi.epoch(m.stored_at), 'status', m.status, 'version', m.version,
    'events', COALESCE((SELECT jsonb_agg(jsonb_build_object('action', e.action, 'reason', e.reason, 'at', pi.epoch(e.at))
                                         ORDER BY e.seq)
                        FROM pi.memory_events e
                        WHERE e.owner = m.owner AND e.key = m.key AND e.action <> 'created'), '[]'::jsonb))
$$;

-- 一个记忆操作（已经确认是主人、op_id 没处理过）；返回回执
CREATE FUNCTION pi.apply_memory_op(uid uuid, op jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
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
  END IF;
  RETURN jsonb_build_object('status', 'rejected', 'error', 'unknown_type');
END $$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi FROM anon, authenticated;

-- ---------------------------------------------------------------- 对外接口（经 Data API：/rest/v1/rpc/pi_*）

-- 我是谁：是否登录、这份记忆有没有主人、我是不是主人
CREATE FUNCTION public.pi_whoami() RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  uid uuid := auth.uid();
BEGIN
  RETURN jsonb_build_object(
    'signed_in', uid IS NOT NULL,
    'claimed', EXISTS (SELECT 1 FROM pi.owners),
    'owner', uid IS NOT NULL AND EXISTS (SELECT 1 FROM pi.owners o WHERE o.user_id = uid),
    'version', 'pi-cloud/1');
END $$;

-- 第一个登录的账号成为这份记忆的主人（只能有一个）
CREATE FUNCTION public.pi_claim() RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  uid uuid := auth.uid();
BEGIN
  IF uid IS NULL THEN
    RAISE EXCEPTION 'pi_not_signed_in: 没有登录' USING ERRCODE = 'P0001';
  END IF;
  LOCK TABLE pi.owners IN EXCLUSIVE MODE;
  IF EXISTS (SELECT 1 FROM pi.owners o WHERE o.user_id = uid) THEN
    RETURN jsonb_build_object('owner', true, 'claimed_now', false);
  END IF;
  IF EXISTS (SELECT 1 FROM pi.owners) THEN
    RAISE EXCEPTION 'pi_not_owner: 这份记忆已经属于另一个账号' USING ERRCODE = 'P0001';
  END IF;
  INSERT INTO pi.owners (user_id) VALUES (uid);
  RETURN jsonb_build_object('owner', true, 'claimed_now', true);
END $$;

-- 一批记忆操作（最多 200 个），按顺序执行；每个返回回执。重发同一个 op_id：内容相同返回原回执，不同返回 conflict
CREATE FUNCTION public.pi_apply(ops jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  uid uuid := pi.require_owner();
  op jsonb;
  oid text;
  d text;
  prev pi.ops;
  r jsonb;
  out jsonb := '[]'::jsonb;
BEGIN
  IF jsonb_typeof(ops) IS DISTINCT FROM 'array' OR jsonb_array_length(ops) > 200 THEN
    RAISE EXCEPTION 'pi_bad_request: ops 必须是最多 200 个操作的数组' USING ERRCODE = 'P0001';
  END IF;
  FOR op IN SELECT value FROM jsonb_array_elements(ops) LOOP
    oid := op->>'op_id';
    IF jsonb_typeof(op) IS DISTINCT FROM 'object' OR oid IS NULL OR oid !~ '^[A-Za-z0-9._:-]{1,120}$'
       OR octet_length(op::text) > 16384 THEN
      out := out || jsonb_build_array(jsonb_build_object('op_id', oid, 'status', 'rejected', 'error', 'bad_op'));
      CONTINUE;
    END IF;
    d := encode(sha256(convert_to((op - 'op_id')::text, 'UTF8')), 'hex');
    SELECT * INTO prev FROM pi.ops WHERE owner = uid AND op_id = oid;
    IF FOUND THEN
      IF prev.digest = d THEN
        out := out || jsonb_build_array(prev.receipt || jsonb_build_object('replayed', true));
      ELSE
        out := out || jsonb_build_array(jsonb_build_object('op_id', oid, 'status', 'conflict', 'error', 'op_id_reused'));
      END IF;
      CONTINUE;
    END IF;
    r := pi.apply_memory_op(uid, op) || jsonb_build_object('op_id', oid);
    INSERT INTO pi.ops (owner, op_id, digest, receipt) VALUES (uid, oid, d, r);
    out := out || jsonb_build_array(r);
  END LOOP;
  RETURN jsonb_build_object('receipts', out);
END $$;

-- 全部记忆（含已否定的和经过），供远黛按相关程度挑选
CREATE FUNCTION public.pi_memory_list() RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  uid uuid := pi.require_owner();
BEGIN
  RETURN jsonb_build_object('memories', COALESCE(
    (SELECT jsonb_agg(pi.memory_json(m) ORDER BY m.said_at, m.key) FROM pi.memories m WHERE m.owner = uid),
    '[]'::jsonb));
END $$;

-- 追加一个任务的事件（最多 100 条）并更新任务概况；每条事件按 event_id 幂等
CREATE FUNCTION public.pi_task_append(task_id text, meta jsonb, events jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
#variable_conflict use_column
DECLARE
  uid uuid := pi.require_owner();
  ev jsonb;
  d text;
  prev pi.task_events;
  s integer;
  stored integer := 0;
  dup integer := 0;
  bad jsonb := '[]'::jsonb;
  tid text := task_id;
BEGIN
  IF tid IS NULL OR tid !~ '^[A-Za-z0-9-]{1,80}$' THEN
    RAISE EXCEPTION 'pi_bad_request: 任务编号不对' USING ERRCODE = 'P0001';
  END IF;
  IF jsonb_typeof(events) IS DISTINCT FROM 'array' OR jsonb_array_length(events) > 100 THEN
    RAISE EXCEPTION 'pi_bad_request: events 必须是最多 100 条的数组' USING ERRCODE = 'P0001';
  END IF;
  IF meta IS NOT NULL AND jsonb_typeof(meta) = 'object' THEN
    IF octet_length(meta::text) > 65536 THEN
      RAISE EXCEPTION 'pi_bad_request: 任务概况太大' USING ERRCODE = 'P0001';
    END IF;
    INSERT INTO pi.tasks AS t (owner, task_id, goal, status, meta, started_at, updated_at)
    VALUES (uid, tid, left(COALESCE(meta->>'goal', ''), 20000), left(COALESCE(meta->>'status', ''), 40), meta,
            pi.ts(meta->'created'), now())
    ON CONFLICT ON CONSTRAINT tasks_pkey DO UPDATE
      SET goal = EXCLUDED.goal, status = EXCLUDED.status, meta = EXCLUDED.meta,
          started_at = COALESCE(t.started_at, EXCLUDED.started_at), updated_at = now();
  ELSIF NOT EXISTS (SELECT 1 FROM pi.tasks t WHERE t.owner = uid AND t.task_id = tid) THEN
    RAISE EXCEPTION 'pi_unknown_task: 第一次发送这个任务时要带上任务概况' USING ERRCODE = 'P0001';
  END IF;
  FOR ev IN SELECT value FROM jsonb_array_elements(events) LOOP
    IF jsonb_typeof(ev) IS DISTINCT FROM 'object' OR jsonb_typeof(ev->'seq') IS DISTINCT FROM 'number' OR (ev->>'seq') !~ '^[1-9][0-9]{0,5}$' OR ev->>'task_id' IS DISTINCT FROM tid
       OR COALESCE(ev->>'event_id', '') = '' OR COALESCE(ev->>'type', '') = '' OR pi.ts(ev->'ts') IS NULL
       OR octet_length(ev::text) > 65536 THEN
      bad := bad || jsonb_build_array(jsonb_build_object('event_id', ev->>'event_id', 'error', 'bad_event'));
      CONTINUE;
    END IF;
    s := (ev->>'seq')::integer;
    d := encode(sha256(convert_to(ev::text, 'UTF8')), 'hex');
    SELECT * INTO prev FROM pi.task_events e WHERE e.owner = uid AND (e.event_id = ev->>'event_id'
                                                                      OR (e.task_id = tid AND e.seq = s)) LIMIT 1;
    IF FOUND THEN
      IF prev.digest = d THEN
        dup := dup + 1;
      ELSE
        bad := bad || jsonb_build_array(jsonb_build_object('event_id', ev->>'event_id', 'error', 'conflict'));
      END IF;
      CONTINUE;
    END IF;
    INSERT INTO pi.task_events (owner, task_id, seq, event_id, type, actor, schema_version, ts, data, digest)
    VALUES (uid, tid, s, ev->>'event_id', left(ev->>'type', 80), left(COALESCE(ev->>'actor', ''), 40),
            left(COALESCE(ev->>'schema', ''), 80), pi.ts(ev->'ts'), COALESCE(ev->'data', '{}'::jsonb), d);
    stored := stored + 1;
  END LOOP;
  RETURN jsonb_build_object(
    'stored', stored, 'duplicate', dup, 'problems', bad,
    'last_seq', (SELECT COALESCE(max(e.seq), 0) FROM pi.task_events e WHERE e.owner = uid AND e.task_id = tid),
    'count', (SELECT count(*) FROM pi.task_events e WHERE e.owner = uid AND e.task_id = tid));
END $$;

-- 最近的任务（概况）
CREATE FUNCTION public.pi_task_list(lim integer, q text) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = '' AS $$
DECLARE
  uid uuid := pi.require_owner();
BEGIN
  RETURN jsonb_build_object('tasks', COALESCE((
    SELECT jsonb_agg(x.j ORDER BY x.started_at DESC NULLS LAST)
      FROM (SELECT t.started_at,
                   jsonb_build_object('task_id', t.task_id, 'goal', left(t.goal, 300), 'status', t.status,
                                      'started_at', pi.epoch(t.started_at), 'updated_at', pi.epoch(t.updated_at),
                                      'events', (SELECT count(*) FROM pi.task_events e
                                                  WHERE e.owner = uid AND e.task_id = t.task_id)) AS j
              FROM pi.tasks t
             WHERE t.owner = uid
               AND (COALESCE(q, '') = '' OR t.goal ILIKE '%' || q || '%'
                    OR COALESCE(t.meta->>'answer', '') ILIKE '%' || q || '%')
             ORDER BY t.started_at DESC NULLS LAST
             LIMIT LEAST(GREATEST(COALESCE(lim, 50), 1), 200)) x), '[]'::jsonb));
END $$;

-- 一个任务的完整时间线；如实列出缺了哪些序号
CREATE FUNCTION public.pi_task_timeline(task_id text) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = '' AS $$
#variable_conflict use_column
DECLARE
  uid uuid := pi.require_owner();
  tid text := task_id;
  t pi.tasks;
BEGIN
  SELECT * INTO t FROM pi.tasks x WHERE x.owner = uid AND x.task_id = tid;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'pi_unknown_task: 没有这个任务' USING ERRCODE = 'P0001';
  END IF;
  RETURN jsonb_build_object(
    'task', t.meta,
    'events', COALESCE((SELECT jsonb_agg(jsonb_build_object('seq', e.seq, 'event_id', e.event_id, 'type', e.type,
                                                            'actor', e.actor, 'ts', pi.epoch(e.ts), 'data', e.data,
                                                            'schema', e.schema_version)
                                         ORDER BY e.seq)
                        FROM pi.task_events e WHERE e.owner = uid AND e.task_id = tid), '[]'::jsonb),
    'missing', COALESCE((SELECT jsonb_agg(g ORDER BY g)
                         FROM generate_series(1, (SELECT COALESCE(max(e.seq), 0) FROM pi.task_events e
                                                   WHERE e.owner = uid AND e.task_id = tid)) g
                         WHERE NOT EXISTS (SELECT 1 FROM pi.task_events e
                                            WHERE e.owner = uid AND e.task_id = tid AND e.seq = g)), '[]'::jsonb));
END $$;

-- 数量（设置页显示用）
CREATE FUNCTION public.pi_stats() RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  uid uuid := pi.require_owner();
BEGIN
  RETURN jsonb_build_object(
    'memories', (SELECT count(*) FROM pi.memories WHERE owner = uid),
    'active', (SELECT count(*) FROM pi.memories WHERE owner = uid AND status = 'active'),
    'tasks', (SELECT count(*) FROM pi.tasks WHERE owner = uid),
    'events', (SELECT count(*) FROM pi.task_events WHERE owner = uid));
END $$;

-- 只有登录用户能调用；匿名（anon）和 PUBLIC 都不行
REVOKE ALL ON FUNCTION public.pi_whoami() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.pi_claim() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.pi_apply(jsonb) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.pi_memory_list() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.pi_task_append(text, jsonb, jsonb) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.pi_task_list(integer, text) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.pi_task_timeline(text) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.pi_stats() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.pi_whoami() TO authenticated;
GRANT EXECUTE ON FUNCTION public.pi_claim() TO authenticated;
GRANT EXECUTE ON FUNCTION public.pi_apply(jsonb) TO authenticated;
GRANT EXECUTE ON FUNCTION public.pi_memory_list() TO authenticated;
GRANT EXECUTE ON FUNCTION public.pi_task_append(text, jsonb, jsonb) TO authenticated;
GRANT EXECUTE ON FUNCTION public.pi_task_list(integer, text) TO authenticated;
GRANT EXECUTE ON FUNCTION public.pi_task_timeline(text) TO authenticated;
GRANT EXECUTE ON FUNCTION public.pi_stats() TO authenticated;
