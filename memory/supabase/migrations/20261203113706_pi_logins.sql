-- 她的账号密码本（2026-12-03，用户要求：“就放在数据库里吧，反正是我自己的无所谓”；不要本机加密那种）
--
-- 他在聊天里告诉她的网站账号和密码，她存在这里，以后登录时自己取，不用再问他。
-- 和别的表一样：只有主人能通过下面的函数读写；表本身对 anon / authenticated 没有权限、开 RLS 无 policy。
-- 什么都不删、写下的不改：改密码 = 再存一条（同一网站 + 账号以最新的为准）；不用了 = 存一条 removed。
-- 每次保存带 op_id：重发同一次保存不会多出一条。

CREATE TABLE pi.logins (
  seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  owner uuid NOT NULL REFERENCES pi.owners(user_id),
  op_id text NOT NULL CHECK (op_id ~ '^[A-Za-z0-9._:-]{1,80}$'),
  site text NOT NULL CHECK (length(site) BETWEEN 1 AND 300),
  username text NOT NULL DEFAULT '' CHECK (length(username) <= 300),
  secret text NOT NULL DEFAULT '' CHECK (length(secret) <= 1000),
  note text NOT NULL DEFAULT '' CHECK (length(note) <= 1000),
  removed boolean NOT NULL DEFAULT false,
  saved_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner, op_id)
);
CREATE INDEX logins_site ON pi.logins (owner, lower(site), lower(username), seq DESC);

REVOKE ALL ON pi.logins FROM PUBLIC;
REVOKE ALL ON pi.logins FROM anon, authenticated;
ALTER TABLE pi.logins ENABLE ROW LEVEL SECURITY;

CREATE TRIGGER keep_logins BEFORE DELETE OR UPDATE ON pi.logins FOR EACH ROW EXECUTE FUNCTION pi.refuse_change();
CREATE TRIGGER keep_logins_t BEFORE TRUNCATE ON pi.logins FOR EACH STATEMENT EXECUTE FUNCTION pi.refuse_delete();

-- 存一个账号（同一网站 + 账号再存一次就是改密码；removed = true 是不用了）
CREATE FUNCTION public.pi_login_save(op_id text, site text, username text, secret text, note text, removed boolean)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
#variable_conflict use_variable
DECLARE
  uid uuid := pi.require_owner();
  prev pi.logins;
BEGIN
  IF COALESCE(op_id, '') !~ '^[A-Za-z0-9._:-]{1,80}$' THEN
    RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_op');
  END IF;
  IF length(btrim(COALESCE(site, ''))) = 0 OR length(site) > 300 OR length(COALESCE(username, '')) > 300
     OR length(COALESCE(secret, '')) > 1000 OR length(COALESCE(note, '')) > 1000 THEN
    RETURN jsonb_build_object('status', 'rejected', 'error', 'bad_fields');
  END IF;
  SELECT * INTO prev FROM pi.logins l WHERE l.owner = uid AND l.op_id = op_id;
  IF FOUND THEN
    RETURN jsonb_build_object('status', 'exists', 'replayed', true, 'seq', prev.seq);
  END IF;
  INSERT INTO pi.logins (owner, op_id, site, username, secret, note, removed)
  VALUES (uid, op_id, btrim(site), btrim(COALESCE(username, '')), COALESCE(secret, ''), COALESCE(note, ''),
          COALESCE(removed, false))
  RETURNING * INTO prev;
  RETURN jsonb_build_object('status', 'applied', 'seq', prev.seq);
END $$;

-- 现在有效的账号：每个网站 + 账号取最新的一条，不用了的不列
CREATE FUNCTION public.pi_login_list() RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = '' AS $$
DECLARE
  uid uuid := pi.require_owner();
BEGIN
  RETURN jsonb_build_object('logins', COALESCE((
    SELECT jsonb_agg(jsonb_build_object('site', x.site, 'username', x.username, 'secret', x.secret, 'note', x.note,
                                        'saved_at', pi.epoch(x.saved_at)) ORDER BY lower(x.site), lower(x.username))
      FROM (SELECT DISTINCT ON (lower(l.site), lower(l.username)) l.*
              FROM pi.logins l WHERE l.owner = uid
             ORDER BY lower(l.site), lower(l.username), l.seq DESC) x
     WHERE NOT x.removed), '[]'::jsonb));
END $$;

REVOKE ALL ON FUNCTION public.pi_login_save(text, text, text, text, text, boolean) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.pi_login_list() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.pi_login_save(text, text, text, text, text, boolean) TO authenticated;
GRANT EXECUTE ON FUNCTION public.pi_login_list() TO authenticated;
