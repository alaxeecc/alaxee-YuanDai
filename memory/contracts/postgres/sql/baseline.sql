-- PI-1.4 executable design slice. Requires context_fixture.sql in a fresh fake cluster.
-- NOT a Supabase migration, deployed schema, full Memory API, or real-data ingestion path.
CREATE SCHEMA pi14_core AUTHORIZATION pi14_owner;
CREATE SCHEMA pi14_private AUTHORIZATION pi14_owner;
CREATE SCHEMA pi14_entry AUTHORIZATION pi14_owner;
GRANT USAGE ON SCHEMA pi14_core,pi14_private TO pi14_policy,pi14_integrity,pi14_reader,pi14_writer;
GRANT USAGE ON SCHEMA pi14_entry TO pi14_api;

CREATE TABLE pi14_core.principals (
  owner_id uuid PRIMARY KEY,
  state text NOT NULL CHECK (state IN ('active','isolated','retired')),
  policy_epoch bigint NOT NULL CHECK (policy_epoch BETWEEN 1 AND 9007199254740991),
  data_epoch bigint NOT NULL CHECK (data_epoch BETWEEN 1 AND 9007199254740991)
);
CREATE TABLE pi14_core.actors (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals,
  actor_id uuid NOT NULL,
  state text NOT NULL CHECK (state IN ('active','retired')),
  credential_epoch bigint NOT NULL CHECK (credential_epoch BETWEEN 1 AND 9007199254740991),
  PRIMARY KEY (owner_id,actor_id)
);
CREATE TABLE pi14_core.contexts (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals,
  context_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('project','device','task','agent','model','tool','destination')),
  state text NOT NULL CHECK (state IN ('active','retired')),
  PRIMARY KEY (owner_id,context_id)
);
CREATE TABLE pi14_core.scopes (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals,
  scope_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('user','restricted')),
  project_id uuid, device_id uuid, task_id uuid, agent_id uuid, model_id uuid, tool_id uuid,
  PRIMARY KEY (owner_id,scope_id),
  UNIQUE NULLS NOT DISTINCT (owner_id,kind,project_id,device_id,task_id,agent_id,model_id,tool_id),
  CHECK ((kind='user' AND num_nonnulls(project_id,device_id,task_id,agent_id,model_id,tool_id)=0)
      OR (kind='restricted' AND num_nonnulls(project_id,device_id,task_id,agent_id,model_id,tool_id)>0)),
  FOREIGN KEY (owner_id,project_id) REFERENCES pi14_core.contexts(owner_id,context_id),
  FOREIGN KEY (owner_id,device_id) REFERENCES pi14_core.contexts(owner_id,context_id),
  FOREIGN KEY (owner_id,task_id) REFERENCES pi14_core.contexts(owner_id,context_id),
  FOREIGN KEY (owner_id,agent_id) REFERENCES pi14_core.contexts(owner_id,context_id),
  FOREIGN KEY (owner_id,model_id) REFERENCES pi14_core.contexts(owner_id,context_id),
  FOREIGN KEY (owner_id,tool_id) REFERENCES pi14_core.contexts(owner_id,context_id)
);
CREATE TABLE pi14_core.grants (
  owner_id uuid NOT NULL,
  grant_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  scope_id uuid NOT NULL,
  effect text NOT NULL CHECK (effect IN ('allow','deny')),
  state text NOT NULL CHECK (state IN ('active','revoked')),
  actions text[] NOT NULL CHECK (cardinality(actions)>0 AND actions <@ ARRAY['read','search','propose','revise']::text[]),
  domains text[] NOT NULL CHECK (cardinality(domains)>0),
  kinds text[] NOT NULL CHECK (cardinality(kinds)>0),
  sensitivities text[] NOT NULL CHECK (cardinality(sensitivities)>0 AND sensitivities <@ ARRAY['standard','sensitive','restricted']::text[]),
  purpose text NOT NULL CHECK (purpose IN ('development','research','personal','maintenance')),
  destination_id uuid NOT NULL,
  valid_from timestamptz NOT NULL,
  valid_until timestamptz,
  PRIMARY KEY (owner_id,grant_id),
  CHECK (valid_until IS NULL OR valid_from<valid_until),
  FOREIGN KEY (owner_id,actor_id) REFERENCES pi14_core.actors(owner_id,actor_id),
  FOREIGN KEY (owner_id,scope_id) REFERENCES pi14_core.scopes(owner_id,scope_id),
  FOREIGN KEY (owner_id,destination_id) REFERENCES pi14_core.contexts(owner_id,context_id)
);
CREATE TABLE pi14_core.items (
  owner_id uuid NOT NULL,
  record_id uuid NOT NULL,
  current_version bigint NOT NULL CHECK (current_version BETWEEN 1 AND 9007199254740991),
  current_revision_id uuid NOT NULL,
  scope_id uuid NOT NULL,
  domain text NOT NULL CHECK (domain IN ('personal','project','agent_model','device','engineering','tool','task','relation')),
  kind text NOT NULL CHECK (kind IN ('fact','preference','episode','decision','experience','task_state','relation')),
  sensitivity text NOT NULL CHECK (sensitivity IN ('standard','sensitive','restricted')),
  lifecycle_state text NOT NULL CHECK (lifecycle_state IN ('candidate','active','deprecated','rejected','superseded','tombstoned')),
  PRIMARY KEY (owner_id,record_id),
  FOREIGN KEY (owner_id,scope_id) REFERENCES pi14_core.scopes(owner_id,scope_id)
);
CREATE TABLE pi14_core.revisions (
  owner_id uuid NOT NULL,
  record_id uuid NOT NULL,
  version bigint NOT NULL CHECK (version BETWEEN 1 AND 9007199254740991),
  revision_id uuid NOT NULL,
  parent_version bigint,
  actor_id uuid NOT NULL,
  scope_id uuid NOT NULL,
  domain text NOT NULL CHECK (domain IN ('personal','project','agent_model','device','engineering','tool','task','relation')),
  kind text NOT NULL CHECK (kind IN ('fact','preference','episode','decision','experience','task_state','relation')),
  sensitivity text NOT NULL CHECK (sensitivity IN ('standard','sensitive','restricted')),
  lifecycle_state text NOT NULL CHECK (lifecycle_state IN ('candidate','active','deprecated','rejected','superseded','tombstoned')),
  -- Evidence/Source tables are outside this slice: no user_confirmed/verified write path exists here.
  assertion_basis text NOT NULL CHECK (assertion_basis IN ('unknown','inferred','user_stated','observed')),
  title text,
  payload jsonb,
  body_erased_at timestamptz,
  PRIMARY KEY (owner_id,record_id,version),
  UNIQUE (owner_id,record_id,version,revision_id),
  UNIQUE (owner_id,revision_id),
  CHECK ((version=1 AND parent_version IS NULL) OR (version>1 AND parent_version IS NOT NULL AND parent_version=version-1)),
  CHECK ((body_erased_at IS NULL AND title IS NOT NULL AND length(title) BETWEEN 1 AND 200 AND payload IS NOT NULL)
      OR (body_erased_at IS NOT NULL AND title IS NULL AND payload IS NULL)),
  CHECK (lifecycle_state<>'tombstoned' OR body_erased_at IS NOT NULL),
  FOREIGN KEY (owner_id,record_id) REFERENCES pi14_core.items(owner_id,record_id) DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY (owner_id,record_id,parent_version) REFERENCES pi14_core.revisions(owner_id,record_id,version) DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY (owner_id,actor_id) REFERENCES pi14_core.actors(owner_id,actor_id),
  FOREIGN KEY (owner_id,scope_id) REFERENCES pi14_core.scopes(owner_id,scope_id)
);
ALTER TABLE pi14_core.items ADD CONSTRAINT current_revision_same_identity
FOREIGN KEY (owner_id,record_id,current_version,current_revision_id)
REFERENCES pi14_core.revisions(owner_id,record_id,version,revision_id) DEFERRABLE INITIALLY DEFERRED;

DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['principals','actors','contexts','scopes','grants','items','revisions'] LOOP
    EXECUTE format('ALTER TABLE pi14_core.%I OWNER TO pi14_owner',n);
    EXECUTE format('ALTER TABLE pi14_core.%I ENABLE ROW LEVEL SECURITY',n);
    EXECUTE format('ALTER TABLE pi14_core.%I FORCE ROW LEVEL SECURITY',n);
  END LOOP;
  FOREACH n IN ARRAY ARRAY['principals','actors','contexts','scopes','grants'] LOOP
    EXECUTE format('CREATE POLICY owner_context ON pi14_core.%I FOR SELECT TO pi14_policy,pi14_integrity,pi14_reader,pi14_writer USING (owner_id=(pi14_fixture.current_context()).owner_id)',n);
  END LOOP;
END $$;
GRANT SELECT ON pi14_core.principals,pi14_core.actors,pi14_core.contexts,pi14_core.scopes,pi14_core.grants TO pi14_policy,pi14_integrity,pi14_reader,pi14_writer;
GRANT SELECT ON pi14_core.items,pi14_core.revisions TO pi14_integrity,pi14_reader,pi14_writer;
GRANT INSERT ON pi14_core.items,pi14_core.revisions TO pi14_writer;
GRANT UPDATE (current_version,current_revision_id,scope_id,domain,kind,sensitivity,lifecycle_state) ON pi14_core.items TO pi14_writer;
-- PostgreSQL row-locking SELECT needs an UPDATE privilege. No API login receives it.
GRANT UPDATE (data_epoch) ON pi14_core.principals TO pi14_reader;
GRANT UPDATE (data_epoch,policy_epoch) ON pi14_core.principals TO pi14_writer;
CREATE POLICY writer_owner_lock ON pi14_core.principals FOR UPDATE TO pi14_writer
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY reader_owner_lock ON pi14_core.principals FOR UPDATE TO pi14_reader
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY integrity_items ON pi14_core.items FOR SELECT TO pi14_integrity USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY integrity_revisions ON pi14_core.revisions FOR SELECT TO pi14_integrity USING (owner_id=(pi14_fixture.current_context()).owner_id);

CREATE FUNCTION pi14_private.scope_matches(s pi14_core.scopes,c pi14_fixture.bindings) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((s.project_id IS NULL OR s.project_id=c.project_id)
    AND (s.device_id IS NULL OR s.device_id=c.device_id) AND (s.task_id IS NULL OR s.task_id=c.task_id)
    AND (s.agent_id IS NULL OR s.agent_id=c.agent_id) AND (s.model_id IS NULL OR s.model_id=c.model_id)
    AND (s.tool_id IS NULL OR s.tool_id=c.tool_id),false)
$$;
-- A restricted Grant cannot create/move/read a broader user-wide record merely because
-- both happen to match this request. The record must be contained by one complete allow.
CREATE FUNCTION pi14_private.scope_covers(g pi14_core.scopes,r pi14_core.scopes) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((g.project_id IS NULL OR g.project_id=r.project_id)
    AND (g.device_id IS NULL OR g.device_id=r.device_id) AND (g.task_id IS NULL OR g.task_id=r.task_id)
    AND (g.agent_id IS NULL OR g.agent_id=r.agent_id) AND (g.model_id IS NULL OR g.model_id=r.model_id)
    AND (g.tool_id IS NULL OR g.tool_id=r.tool_id),false)
$$;
CREATE FUNCTION pi14_private.allowed(o uuid,sid uuid,act text,dom text,k text,sens text) RETURNS boolean
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; rs pi14_core.scopes; field text; selector uuid;
BEGIN
  c:=pi14_fixture.current_context();
  IF c.owner_id IS NULL OR c.owner_id<>o OR NOT EXISTS (
    SELECT 1 FROM pi14_core.principals p JOIN pi14_core.actors a ON a.owner_id=p.owner_id
    WHERE p.owner_id=o AND p.state='active' AND a.actor_id=c.actor_id AND a.state='active' AND a.credential_epoch=c.credential_epoch
  ) THEN RETURN false; END IF;
  IF NOT EXISTS (SELECT 1 FROM pi14_core.contexts x WHERE x.owner_id=o AND x.context_id=c.destination_id AND x.kind='destination' AND x.state='active') THEN RETURN false; END IF;
  FOREACH field IN ARRAY ARRAY['project','device','task','agent','model','tool'] LOOP
    selector:=(to_jsonb(c)->>(field||'_id'))::uuid;
    IF selector IS NOT NULL AND NOT EXISTS (SELECT 1 FROM pi14_core.contexts x WHERE x.owner_id=o AND x.context_id=selector AND x.kind=field AND x.state='active') THEN RETURN false; END IF;
  END LOOP;
  SELECT * INTO rs FROM pi14_core.scopes WHERE owner_id=o AND scope_id=sid;
  IF NOT FOUND OR NOT pi14_private.scope_matches(rs,c) THEN RETURN false; END IF;
  RETURN EXISTS (
    SELECT 1 FROM pi14_core.grants g JOIN pi14_core.scopes gs ON (gs.owner_id,gs.scope_id)=(g.owner_id,g.scope_id)
    WHERE g.owner_id=o AND g.actor_id=c.actor_id AND g.state='active' AND g.effect='allow'
      AND act=ANY(g.actions) AND dom=ANY(g.domains) AND k=ANY(g.kinds) AND sens=ANY(g.sensitivities)
      AND g.purpose=c.purpose AND g.destination_id=c.destination_id AND pi14_private.scope_matches(gs,c)
      AND pi14_private.scope_covers(gs,rs)
      AND g.valid_from<=statement_timestamp() AND (g.valid_until IS NULL OR statement_timestamp()<g.valid_until)
  ) AND NOT EXISTS (
    SELECT 1 FROM pi14_core.grants g JOIN pi14_core.scopes gs ON (gs.owner_id,gs.scope_id)=(g.owner_id,g.scope_id)
    WHERE g.owner_id=o AND g.actor_id=c.actor_id AND g.state='active' AND g.effect='deny'
      AND act=ANY(g.actions) AND dom=ANY(g.domains) AND k=ANY(g.kinds) AND sens=ANY(g.sensitivities)
      AND g.purpose=c.purpose AND g.destination_id=c.destination_id AND pi14_private.scope_matches(gs,c)
      AND g.valid_from<=statement_timestamp() AND (g.valid_until IS NULL OR statement_timestamp()<g.valid_until)
  );
END $$;
ALTER FUNCTION pi14_private.allowed(uuid,uuid,text,text,text,text) OWNER TO pi14_policy;
CREATE POLICY read_items ON pi14_core.items FOR SELECT TO pi14_reader USING (
  lifecycle_state='active' AND pi14_private.allowed(owner_id,scope_id,'read',domain,kind,sensitivity));
CREATE POLICY read_revisions ON pi14_core.revisions FOR SELECT TO pi14_reader USING (
  body_erased_at IS NULL AND EXISTS (SELECT 1 FROM pi14_core.items i
    WHERE (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(revisions.owner_id,revisions.record_id,revisions.version,revisions.revision_id)));
CREATE POLICY write_select_items ON pi14_core.items FOR SELECT TO pi14_writer USING (
  pi14_private.allowed(owner_id,scope_id,'propose',domain,kind,sensitivity) OR pi14_private.allowed(owner_id,scope_id,'revise',domain,kind,sensitivity));
CREATE POLICY write_select_revisions ON pi14_core.revisions FOR SELECT TO pi14_writer USING (
  pi14_private.allowed(owner_id,scope_id,'propose',domain,kind,sensitivity) OR pi14_private.allowed(owner_id,scope_id,'revise',domain,kind,sensitivity));
CREATE POLICY insert_items ON pi14_core.items FOR INSERT TO pi14_writer WITH CHECK (
  current_version=1 AND lifecycle_state='candidate' AND pi14_private.allowed(owner_id,scope_id,'propose',domain,kind,sensitivity));
CREATE POLICY update_items ON pi14_core.items FOR UPDATE TO pi14_writer USING (
  pi14_private.allowed(owner_id,scope_id,'revise',domain,kind,sensitivity)) WITH CHECK (
  lifecycle_state='candidate' AND pi14_private.allowed(owner_id,scope_id,'revise',domain,kind,sensitivity));
CREATE POLICY insert_revisions ON pi14_core.revisions FOR INSERT TO pi14_writer WITH CHECK (
  actor_id=(pi14_fixture.current_context()).actor_id AND lifecycle_state='candidate' AND assertion_basis='unknown' AND body_erased_at IS NULL
  AND pi14_private.allowed(owner_id,scope_id,CASE WHEN version=1 THEN 'propose' ELSE 'revise' END,domain,kind,sensitivity));

CREATE FUNCTION pi14_private.check_scope_kinds() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE field text; selector uuid;
BEGIN
  FOREACH field IN ARRAY ARRAY['project','device','task','agent','model','tool'] LOOP
    selector:=(to_jsonb(NEW)->>(field||'_id'))::uuid;
    IF selector IS NOT NULL AND NOT EXISTS (SELECT 1 FROM pi14_core.contexts x WHERE x.owner_id=NEW.owner_id AND x.context_id=selector AND x.kind=field) THEN
      RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI14_CONTEXT_KIND_MISMATCH';
    END IF;
  END LOOP;
  RETURN NULL;
END $$;
ALTER FUNCTION pi14_private.check_scope_kinds() OWNER TO pi14_integrity;
CREATE CONSTRAINT TRIGGER scope_context_kinds AFTER INSERT OR UPDATE ON pi14_core.scopes
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi14_private.check_scope_kinds();
CREATE FUNCTION pi14_private.check_current_mirror() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE i pi14_core.items; r pi14_core.revisions;
BEGIN
  SELECT * INTO i FROM pi14_core.items WHERE owner_id=NEW.owner_id AND record_id=NEW.record_id;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI14_CURRENT_ITEM_MISSING'; END IF;
  SELECT * INTO r FROM pi14_core.revisions WHERE (owner_id,record_id,version,revision_id)=(i.owner_id,i.record_id,i.current_version,i.current_revision_id);
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI14_CURRENT_REVISION_MISSING'; END IF;
  IF (i.scope_id,i.domain,i.kind,i.sensitivity,i.lifecycle_state) IS DISTINCT FROM (r.scope_id,r.domain,r.kind,r.sensitivity,r.lifecycle_state) THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI14_CURRENT_MIRROR_MISMATCH';
  END IF;
  RETURN NULL;
END $$;
ALTER FUNCTION pi14_private.check_current_mirror() OWNER TO pi14_integrity;
CREATE CONSTRAINT TRIGGER item_current_mirror AFTER INSERT OR UPDATE ON pi14_core.items
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi14_private.check_current_mirror();
CREATE CONSTRAINT TRIGGER revision_current_mirror AFTER INSERT OR UPDATE ON pi14_core.revisions
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi14_private.check_current_mirror();

CREATE FUNCTION pi14_private.require_actor() RETURNS uuid
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings;
BEGIN
  c:=pi14_fixture.current_context();
  IF c.owner_id IS NULL OR NOT EXISTS (SELECT 1 FROM pi14_core.principals p JOIN pi14_core.actors a ON p.owner_id=a.owner_id
    WHERE p.owner_id=c.owner_id AND p.state='active' AND a.actor_id=c.actor_id AND a.state='active' AND a.credential_epoch=c.credential_epoch)
  THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI14_UNAVAILABLE'; END IF;
  RETURN c.owner_id;
END $$;
CREATE FUNCTION pi14_entry.read_current(rid uuid) RETURNS TABLE(record_id uuid,version bigint,title text,payload jsonb,scope_id uuid)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE o uuid;
BEGIN
  o:=(pi14_fixture.current_context()).owner_id;
  PERFORM 1 FROM pi14_core.principals WHERE owner_id=o FOR SHARE;
  o:=pi14_private.require_actor();
  RETURN QUERY SELECT i.record_id,r.version,r.title,r.payload,i.scope_id FROM pi14_core.items i JOIN pi14_core.revisions r
    ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
    WHERE i.owner_id=o AND i.record_id=rid;
END $$;
ALTER FUNCTION pi14_entry.read_current(uuid) OWNER TO pi14_reader;
CREATE FUNCTION pi14_entry.search_current(q text) RETURNS TABLE(record_id uuid,title text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE o uuid;
BEGIN
  IF q IS NULL OR length(q)>512 THEN RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI14_INVALID_QUERY'; END IF;
  o:=(pi14_fixture.current_context()).owner_id;
  PERFORM 1 FROM pi14_core.principals WHERE owner_id=o FOR SHARE;
  o:=pi14_private.require_actor();
  RETURN QUERY SELECT i.record_id,r.title FROM pi14_core.items i JOIN pi14_core.revisions r
    ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
    WHERE i.owner_id=o AND position(q in r.title)>0 AND pi14_private.allowed(i.owner_id,i.scope_id,'search',i.domain,i.kind,i.sensitivity)
    ORDER BY i.record_id;
END $$;
ALTER FUNCTION pi14_entry.search_current(text) OWNER TO pi14_reader;
CREATE FUNCTION pi14_entry.propose(dom text,k text,t text,p jsonb,sid uuid) RETURNS TABLE(record_id uuid,version bigint,changed boolean)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE o uuid; a uuid; rid uuid:=gen_random_uuid(); rev uuid:=gen_random_uuid();
BEGIN
  o:=(pi14_fixture.current_context()).owner_id;
  PERFORM 1 FROM pi14_core.principals WHERE owner_id=o FOR UPDATE;
  o:=pi14_private.require_actor();a:=(pi14_fixture.current_context()).actor_id;
  IF NOT pi14_private.allowed(o,sid,'propose',dom,k,'standard') THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI14_FORBIDDEN'; END IF;
  INSERT INTO pi14_core.items VALUES (o,rid,1,rev,sid,dom,k,'standard','candidate');
  INSERT INTO pi14_core.revisions VALUES (o,rid,1,rev,NULL,a,sid,dom,k,'standard','candidate','unknown',t,p,NULL);
  UPDATE pi14_core.principals SET data_epoch=data_epoch+1 WHERE owner_id=o;
  RETURN QUERY SELECT rid,1::bigint,true;
END $$;
ALTER FUNCTION pi14_entry.propose(text,text,text,jsonb,uuid) OWNER TO pi14_writer;
CREATE FUNCTION pi14_entry.revise(rid uuid,expected bigint,dom text,k text,t text,p jsonb,sid uuid) RETURNS TABLE(record_id uuid,version bigint,changed boolean)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE o uuid; a uuid; i pi14_core.items; old pi14_core.revisions; next_rev uuid:=gen_random_uuid();
BEGIN
  IF expected IS NULL OR expected NOT BETWEEN 1 AND 9007199254740990 THEN RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI14_INVALID_EXPECTED_VERSION'; END IF;
  o:=(pi14_fixture.current_context()).owner_id;
  PERFORM 1 FROM pi14_core.principals WHERE owner_id=o FOR UPDATE;
  o:=pi14_private.require_actor();a:=(pi14_fixture.current_context()).actor_id;
  SELECT * INTO i FROM pi14_core.items x WHERE x.owner_id=o AND x.record_id=rid FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI14_NOT_FOUND'; END IF;
  IF NOT pi14_private.allowed(o,i.scope_id,'revise',i.domain,i.kind,i.sensitivity)
    OR NOT pi14_private.allowed(o,sid,'revise',dom,k,'standard') THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI14_FORBIDDEN'; END IF;
  IF i.current_version<>expected THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI14_VERSION_CONFLICT'; END IF;
  IF i.lifecycle_state NOT IN ('candidate','active','deprecated') THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI14_NOT_FOUND'; END IF;
  SELECT * INTO STRICT old FROM pi14_core.revisions x WHERE (x.owner_id,x.record_id,x.version)=(o,rid,i.current_version);
  IF old.body_erased_at IS NOT NULL THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI14_NOT_FOUND'; END IF;
  IF (old.domain,old.kind,old.title,old.payload,old.scope_id,old.sensitivity,old.lifecycle_state,old.assertion_basis)
    IS NOT DISTINCT FROM (dom,k,t,p,sid,'standard'::text,'candidate'::text,'unknown'::text) THEN
    RETURN QUERY SELECT rid,i.current_version,false;RETURN;
  END IF;
  INSERT INTO pi14_core.revisions VALUES (o,rid,i.current_version+1,next_rev,i.current_version,a,sid,dom,k,'standard','candidate','unknown',t,p,NULL);
  UPDATE pi14_core.items x SET current_version=i.current_version+1,current_revision_id=next_rev,scope_id=sid,domain=dom,kind=k,sensitivity='standard',lifecycle_state='candidate'
    WHERE x.owner_id=o AND x.record_id=rid;
  UPDATE pi14_core.principals SET data_epoch=data_epoch+1,policy_epoch=policy_epoch+1 WHERE owner_id=o;
  RETURN QUERY SELECT rid,i.current_version+1,true;
END $$;
ALTER FUNCTION pi14_entry.revise(uuid,bigint,text,text,text,jsonb,uuid) OWNER TO pi14_writer;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi14_private,pi14_entry FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi14_private.scope_matches(pi14_core.scopes,pi14_fixture.bindings) TO pi14_policy;
GRANT EXECUTE ON FUNCTION pi14_private.scope_covers(pi14_core.scopes,pi14_core.scopes) TO pi14_policy;
GRANT EXECUTE ON FUNCTION pi14_private.allowed(uuid,uuid,text,text,text,text) TO pi14_reader,pi14_writer;
GRANT EXECUTE ON FUNCTION pi14_private.require_actor() TO pi14_reader,pi14_writer;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA pi14_entry TO pi14_api;
-- No membership in any executor role; no table/DDL grants to pi14_api.
-- No Auth, source/evidence workflow, receipt ledger, deletion, independent governance or backup service is implemented.
