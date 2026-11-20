-- PI-1.6 ONLY: overlay for a NEW synthetic PI-1.4 + PI-1.5 cluster, NOT a migration.
-- The trusted gateway verifies JWTs. No enrollment, application write API or production policy.
CREATE ROLE pi16_epoch_writer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi16_core AUTHORIZATION pi14_owner;
CREATE SCHEMA pi16_private AUTHORIZATION pi14_owner;
CREATE SCHEMA pi16_entry AUTHORIZATION pi14_owner;
CREATE TABLE pi16_core.revision_metadata (
  owner_id uuid NOT NULL, record_id uuid NOT NULL, version bigint NOT NULL, revision_id uuid NOT NULL,
  -- Explicit stored values, with NO defaults. Empty references and unknown dates are not invented on read.
  source_refs jsonb NOT NULL CHECK (jsonb_typeof(source_refs)='array'),
  evidence_refs jsonb NOT NULL CHECK (jsonb_typeof(evidence_refs)='array'),
  created_at timestamptz(3) NOT NULL, updated_at timestamptz(3) NOT NULL,
  observed_at timestamptz(3), valid_from timestamptz(3), valid_until timestamptz(3), verification_at timestamptz(3),
  extensions jsonb NOT NULL CHECK (jsonb_typeof(extensions)='object'),
  PRIMARY KEY (owner_id,record_id,version),
  FOREIGN KEY (owner_id,record_id,version,revision_id) REFERENCES pi14_core.revisions(owner_id,record_id,version,revision_id),
  CHECK (created_at<=updated_at),
  CHECK (valid_from IS NULL OR valid_until IS NULL OR valid_from<valid_until),
  CHECK (verification_at IS NULL OR verification_at<=updated_at)
);
ALTER TABLE pi16_core.revision_metadata OWNER TO pi14_owner;
ALTER TABLE pi16_core.revision_metadata ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi16_core.revision_metadata FORCE ROW LEVEL SECURITY;
GRANT USAGE ON SCHEMA pi16_core,pi16_private,pi16_entry TO pi14_reader;
GRANT SELECT ON pi16_core.revision_metadata TO pi14_reader;
CREATE POLICY current_visible_metadata ON pi16_core.revision_metadata FOR SELECT TO pi14_reader USING (
  owner_id=(pi14_fixture.current_context()).owner_id AND EXISTS (
    SELECT 1 FROM pi14_core.items i WHERE (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=
      (revision_metadata.owner_id,revision_metadata.record_id,revision_metadata.version,revision_metadata.revision_id)
  )
);

-- All ordinary related row changes participate in the same Owner lock/epoch authority.
-- Superuser/TRUNCATE/disabled triggers/restoring old epochs remain outside this experiment's TCB.
CREATE FUNCTION pi16_private.owner_state_epoch() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF NEW.state IS DISTINCT FROM OLD.state THEN NEW.policy_epoch:=greatest(OLD.policy_epoch,NEW.policy_epoch)+1; END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION pi16_private.owner_state_epoch() OWNER TO pi14_owner;
CREATE TRIGGER pi16_owner_state_epoch BEFORE UPDATE ON pi14_core.principals
FOR EACH ROW EXECUTE FUNCTION pi16_private.owner_state_epoch();
GRANT USAGE ON SCHEMA pi14_core TO pi16_epoch_writer;
GRANT SELECT ON pi14_core.principals TO pi16_epoch_writer;
GRANT UPDATE (policy_epoch,data_epoch) ON pi14_core.principals TO pi16_epoch_writer;
CREATE POLICY epoch_select ON pi14_core.principals FOR SELECT TO pi16_epoch_writer USING (true);
CREATE POLICY epoch_update ON pi14_core.principals FOR UPDATE TO pi16_epoch_writer USING (true) WITH CHECK (true);
CREATE FUNCTION pi16_private.bump_epoch() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE o uuid; previous uuid;
BEGIN
  o:=CASE WHEN TG_OP='DELETE' THEN OLD.owner_id ELSE NEW.owner_id END;
  IF TG_OP='UPDATE' THEN previous:=OLD.owner_id; END IF;
  IF TG_ARGV[0]='policy' THEN
    UPDATE pi14_core.principals SET policy_epoch=policy_epoch+1 WHERE owner_id=o OR owner_id=previous;
  ELSIF TG_ARGV[0]='data' THEN
    UPDATE pi14_core.principals SET data_epoch=data_epoch+1 WHERE owner_id=o OR owner_id=previous;
  ELSE RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI16_INTEGRITY_ERROR'; END IF;
  RETURN NULL;
END $$;
ALTER FUNCTION pi16_private.bump_epoch() OWNER TO pi16_epoch_writer;
DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['actors','contexts','scopes','grants'] LOOP
    EXECUTE format('CREATE TRIGGER pi16_policy_epoch AFTER INSERT OR UPDATE OR DELETE ON pi14_core.%I FOR EACH ROW EXECUTE FUNCTION pi16_private.bump_epoch(''policy'')',t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['items','revisions'] LOOP
    EXECUTE format('CREATE TRIGGER pi16_data_epoch AFTER INSERT OR UPDATE OR DELETE ON pi14_core.%I FOR EACH ROW EXECUTE FUNCTION pi16_private.bump_epoch(''data'')',t);
  END LOOP;
END $$;
CREATE TRIGGER pi16_metadata_epoch AFTER INSERT OR UPDATE OR DELETE ON pi16_core.revision_metadata
FOR EACH ROW EXECUTE FUNCTION pi16_private.bump_epoch('data');
CREATE TRIGGER pi16_session_epoch AFTER INSERT OR UPDATE OR DELETE ON pi15_control.sessions
FOR EACH ROW EXECUTE FUNCTION pi16_private.bump_epoch('policy');

CREATE FUNCTION pi16_entry.snapshot_state(act text)
RETURNS TABLE(owner_id uuid,actor_id uuid,credential_epoch text,policy_epoch text,data_epoch text,next_transition text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; transition_at timestamptz;
BEGIN
  IF act IS NULL OR act NOT IN ('read','search') THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI16_FORBIDDEN'; END IF;
  c:=pi14_fixture.current_context();
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=c.owner_id FOR SHARE;
  PERFORM pi15_private.require_request('read');
  IF act='search' THEN PERFORM pi15_private.require_request('search'); END IF;
  -- Time alone can change visibility without a row/epoch write (scheduled Grants/validity).
  -- Bind the next relevant boundary as well: once it passes, the next future boundary changes.
  SELECT min(v.at) INTO transition_at FROM (
    SELECT g.valid_from AS at FROM pi14_core.grants g WHERE g.owner_id=c.owner_id AND g.actor_id=c.actor_id AND g.state='active'
    UNION ALL SELECT g.valid_until FROM pi14_core.grants g WHERE g.owner_id=c.owner_id AND g.actor_id=c.actor_id AND g.state='active'
    UNION ALL SELECT m.valid_from FROM pi16_core.revision_metadata m WHERE m.owner_id=c.owner_id
    UNION ALL SELECT m.valid_until FROM pi16_core.revision_metadata m WHERE m.owner_id=c.owner_id
  ) v WHERE v.at>statement_timestamp();
  RETURN QUERY SELECT p.owner_id,c.actor_id,c.credential_epoch::text,p.policy_epoch::text,p.data_epoch::text,
    to_char(transition_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"')
    FROM pi14_core.principals p WHERE p.owner_id=c.owner_id;
END $$;
ALTER FUNCTION pi16_entry.snapshot_state(text) OWNER TO pi14_reader;

CREATE FUNCTION pi16_private.document(i pi14_core.items,r pi14_core.revisions,s pi14_core.scopes,m pi16_core.revision_metadata)
RETURNS jsonb LANGUAGE plpgsql STABLE SET search_path=pg_catalog AS $$
DECLARE sc jsonb; result jsonb;
BEGIN
  IF i.record_id IS NULL OR r.record_id IS NULL OR s.scope_id IS NULL OR m.record_id IS NULL THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI16_INTEGRITY_ERROR';
  END IF;
  -- Source/Evidence authorization is not implemented here. Do NOT drop references or fabricate assurance.
  IF m.source_refs<>'[]'::jsonb OR m.evidence_refs<>'[]'::jsonb OR m.verification_at IS NOT NULL THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI16_UNAVAILABLE';
  END IF;
  sc:=jsonb_strip_nulls(jsonb_build_object('kind',s.kind,'project_id',s.project_id,'device_id',s.device_id,
    'task_id',s.task_id,'agent_id',s.agent_id,'model_id',s.model_id,'tool_id',s.tool_id));
  result:=jsonb_build_object('owner_id',i.owner_id,'record_id',i.record_id,'revision_id',r.revision_id,'version',r.version,
    'domain',i.domain,'kind',i.kind,'title',r.title,'payload',r.payload,'scope',sc,
    'sensitivity',i.sensitivity,'assertion_basis',r.assertion_basis,'lifecycle_state',i.lifecycle_state,
    'source_refs',m.source_refs,'evidence_refs',m.evidence_refs,'extensions',m.extensions,
    'created_at',to_char(m.created_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
    'updated_at',to_char(m.updated_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
    'observed_at',to_char(m.observed_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
    'valid_from',to_char(m.valid_from AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
    'valid_until',to_char(m.valid_until AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
    'verification_at',to_char(m.verification_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
  RETURN result;
END $$;
ALTER FUNCTION pi16_private.document(pi14_core.items,pi14_core.revisions,pi14_core.scopes,pi16_core.revision_metadata) OWNER TO pi14_owner;

CREATE FUNCTION pi16_entry.get_current(rid uuid) RETURNS TABLE(item_text text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE x record;
BEGIN
  PERFORM pi16_entry.snapshot_state('read');
  FOR x IN SELECT i AS ir,r AS rr,s AS sr,m AS mr FROM pi14_core.items i
    LEFT JOIN pi14_core.revisions r ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
    LEFT JOIN pi14_core.scopes s ON (i.owner_id,i.scope_id)=(s.owner_id,s.scope_id)
    LEFT JOIN pi16_core.revision_metadata m ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(m.owner_id,m.record_id,m.version,m.revision_id)
    WHERE i.owner_id=(pi14_fixture.current_context()).owner_id AND i.record_id=rid
  LOOP
    IF (x.rr).record_id IS NULL OR (x.sr).scope_id IS NULL OR (x.mr).record_id IS NULL THEN
      RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI16_INTEGRITY_ERROR';
    END IF;
    IF ((x.mr).valid_from IS NULL OR (x.mr).valid_from<=statement_timestamp())
      AND ((x.mr).valid_until IS NULL OR statement_timestamp()<(x.mr).valid_until) THEN
      item_text:=pi16_private.document(x.ir,x.rr,x.sr,x.mr)::text; RETURN NEXT;
    END IF;
  END LOOP;
  PERFORM pi15_private.require_request('read');
END $$;
ALTER FUNCTION pi16_entry.get_current(uuid) OWNER TO pi14_reader;
CREATE FUNCTION pi16_entry.search_current(q text,doms text[],ks text[],states text[],after_id uuid,row_limit integer)
RETURNS TABLE(item_text text) LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE x record; n integer:=0;
BEGIN
  PERFORM pi16_entry.snapshot_state('search');
  IF q IS NULL OR length(q) NOT BETWEEN 1 AND 512 OR row_limit IS NULL OR row_limit NOT BETWEEN 1 AND 101 THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI16_INVALID_QUERY';
  END IF;
  IF states IS NULL OR cardinality(states)<>1 OR states[1] IS DISTINCT FROM 'active' THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI16_FORBIDDEN';
  END IF;
  FOR x IN SELECT i AS ir,r AS rr,s AS sr,m AS mr FROM pi14_core.items i
    LEFT JOIN pi14_core.revisions r ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
    LEFT JOIN pi14_core.scopes s ON (i.owner_id,i.scope_id)=(s.owner_id,s.scope_id)
    LEFT JOIN pi16_core.revision_metadata m ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(m.owner_id,m.record_id,m.version,m.revision_id)
    WHERE i.owner_id=(pi14_fixture.current_context()).owner_id AND (after_id IS NULL OR i.record_id>after_id)
      AND (doms IS NULL OR i.domain=ANY(doms)) AND (ks IS NULL OR i.kind=ANY(ks))
      AND pi14_private.allowed(i.owner_id,i.scope_id,'search',i.domain,i.kind,i.sensitivity)
    ORDER BY i.record_id
  LOOP
    -- A missing visible revision/metadata is not an authorized empty search.
    IF (x.rr).record_id IS NULL OR (x.sr).scope_id IS NULL OR (x.mr).record_id IS NULL THEN
      RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI16_INTEGRITY_ERROR';
    END IF;
    IF position(q in (x.rr).title)>0 AND ((x.mr).valid_from IS NULL OR (x.mr).valid_from<=statement_timestamp())
      AND ((x.mr).valid_until IS NULL OR statement_timestamp()<(x.mr).valid_until) THEN
      item_text:=pi16_private.document(x.ir,x.rr,x.sr,x.mr)::text; RETURN NEXT;
      n:=n+1; IF n>=row_limit THEN EXIT; END IF;
    END IF;
  END LOOP;
  PERFORM pi15_private.require_request('read'); PERFORM pi15_private.require_request('search');
END $$;
ALTER FUNCTION pi16_entry.search_current(text,text[],text[],text[],uuid,integer) OWNER TO pi14_reader;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi16_private,pi16_entry FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi16_private.document(pi14_core.items,pi14_core.revisions,pi14_core.scopes,pi16_core.revision_metadata) TO pi14_reader;
GRANT USAGE ON SCHEMA pi16_entry TO pi15_gateway;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA pi16_entry TO pi15_gateway;
-- Gateway gets exactly the new entry functions, not tables, executor membership, or epoch writes.
