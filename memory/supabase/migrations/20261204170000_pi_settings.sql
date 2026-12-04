-- 他的设置跟着账号走（2026-12-04，用户要求：“账本、API 配置、我设置过的所有设置都同步到我账号，登录账号就能恢复我上次使用的状态，理所当然”）
--
-- 存的是远黛本机几个设置文件的原文：网页里存的设置（settings.local.yaml）、API Key（.env）、外部服务（mcp.json）、
-- 接的平台、Skills 开关、怎么叫他、朗读服务器、赚钱项目和账本（ventures/*.json）……每样一行，名字见 yuandai/cloud_settings.py。
--
-- 和记忆、任务那些表不一样：这里是“现在的样子”，不是经过记录。每样只留最新一份 + 上一份（覆盖错了能找回），
-- 所以允许经函数改写（账本一天改很多次，只追加的话免费版的空间几周就满）。删除照样拒绝。
-- 密钥按他 12-03 说的（“就放在数据库里吧，反正是我自己的无所谓”）原样存：和账号密码本一样，表对外没有任何权限，只有主人经函数读写。
--
-- 两台电脑同时改同一样：带上次看到的 rev（版本号）来写，对不上就返回 conflict 和云端现在的版本，由远黛按时间新旧决定（见 cloud_settings.py）。

CREATE TABLE pi.settings (
  owner uuid NOT NULL REFERENCES pi.owners(user_id),
  name text NOT NULL CHECK (name ~ '^[a-z0-9_.:-]{1,80}$'),
  body text NOT NULL CHECK (length(body) <= 8000000),
  sha text NOT NULL,
  rev bigint NOT NULL DEFAULT 1,
  device text NOT NULL DEFAULT '' CHECK (length(device) <= 200),
  saved_at timestamptz NOT NULL DEFAULT now(),
  prev_body text,
  prev_sha text,
  prev_device text,
  prev_saved_at timestamptz,
  PRIMARY KEY (owner, name)
);

REVOKE ALL ON pi.settings FROM PUBLIC;
REVOKE ALL ON pi.settings FROM anon, authenticated;
ALTER TABLE pi.settings ENABLE ROW LEVEL SECURITY;

CREATE TRIGGER keep_settings BEFORE DELETE ON pi.settings FOR EACH ROW EXECUTE FUNCTION pi.refuse_delete();
CREATE TRIGGER keep_settings_t BEFORE TRUNCATE ON pi.settings FOR EACH STATEMENT EXECUTE FUNCTION pi.refuse_delete();

-- 存一样设置。base_rev = 本机上次和云端对上时的版本号（第一次存 = 0）；force = 不管 rev，直接盖（远黛判断本机更新时用）
CREATE FUNCTION public.pi_settings_put(name text, body text, base_rev bigint, device text, force boolean)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
#variable_conflict use_variable
DECLARE
  uid uuid := pi.require_owner();
  cur pi.settings;
  h text;
BEGIN
  IF COALESCE(name, '') !~ '^[a-z0-9_.:-]{1,80}$' THEN
    RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_name');
  END IF;
  IF body IS NULL OR length(body) > 8000000 OR length(COALESCE(device, '')) > 200 THEN
    RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_fields');
  END IF;
  h := encode(sha256(convert_to(body, 'UTF8')), 'hex');
  SELECT * INTO cur FROM pi.settings s WHERE s.owner = uid AND s.name = name FOR UPDATE;
  IF NOT FOUND THEN
    INSERT INTO pi.settings (owner, name, body, sha, rev, device)
    VALUES (uid, name, body, h, 1, COALESCE(device, ''))
    RETURNING * INTO cur;
    RETURN jsonb_build_object('status', 'applied', 'rev', cur.rev, 'sha', cur.sha, 'saved_at', pi.epoch(cur.saved_at));
  END IF;
  IF cur.sha = h THEN
    RETURN jsonb_build_object('status', 'same', 'rev', cur.rev, 'sha', cur.sha, 'saved_at', pi.epoch(cur.saved_at));
  END IF;
  IF NOT COALESCE(force, false) AND COALESCE(base_rev, 0) <> cur.rev THEN
    RETURN jsonb_build_object('status', 'conflict', 'rev', cur.rev, 'sha', cur.sha, 'device', cur.device,
                              'saved_at', pi.epoch(cur.saved_at));
  END IF;
  UPDATE pi.settings s SET prev_body = s.body, prev_sha = s.sha, prev_device = s.device, prev_saved_at = s.saved_at,
         body = body, sha = h, rev = s.rev + 1, device = COALESCE(device, ''), saved_at = now()
   WHERE s.owner = uid AND s.name = name
  RETURNING * INTO cur;
  RETURN jsonb_build_object('status', 'applied', 'rev', cur.rev, 'sha', cur.sha, 'saved_at', pi.epoch(cur.saved_at));
END $$;

-- 有哪些、各是第几版（不带内容：远黛每分钟看一次，便宜）
CREATE FUNCTION public.pi_settings_list() RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = '' AS $$
DECLARE
  uid uuid := pi.require_owner();
BEGIN
  RETURN jsonb_build_object('settings', COALESCE((
    SELECT jsonb_agg(jsonb_build_object('name', s.name, 'sha', s.sha, 'rev', s.rev, 'device', s.device,
                                        'saved_at', pi.epoch(s.saved_at), 'size', length(s.body)) ORDER BY s.name)
      FROM pi.settings s WHERE s.owner = uid), '[]'::jsonb));
END $$;

-- 取内容（只取要的那几样）；prev = true 取上一份（覆盖错了找回）
CREATE FUNCTION public.pi_settings_get(names text[], prev boolean)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
#variable_conflict use_variable
DECLARE
  uid uuid := pi.require_owner();
BEGIN
  RETURN jsonb_build_object('settings', COALESCE((
    SELECT jsonb_agg(CASE WHEN COALESCE(prev, false)
             THEN jsonb_build_object('name', s.name, 'body', s.prev_body, 'sha', s.prev_sha, 'rev', s.rev,
                                     'device', s.prev_device, 'saved_at', pi.epoch(s.prev_saved_at))
             ELSE jsonb_build_object('name', s.name, 'body', s.body, 'sha', s.sha, 'rev', s.rev,
                                     'device', s.device, 'saved_at', pi.epoch(s.saved_at)) END ORDER BY s.name)
      FROM pi.settings s WHERE s.owner = uid AND s.name = ANY (COALESCE(names, ARRAY[]::text[]))
       AND (NOT COALESCE(prev, false) OR s.prev_body IS NOT NULL)), '[]'::jsonb));
END $$;

REVOKE ALL ON FUNCTION public.pi_settings_put(text, text, bigint, text, boolean) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.pi_settings_list() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.pi_settings_get(text[], boolean) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.pi_settings_put(text, text, bigint, text, boolean) TO authenticated;
GRANT EXECUTE ON FUNCTION public.pi_settings_list() TO authenticated;
GRANT EXECUTE ON FUNCTION public.pi_settings_get(text[], boolean) TO authenticated;
