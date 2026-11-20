/** One encrypted credential set. No memory content, Auth-user row, plaintext token, or history table. */
export const INITIALIZE = `CREATE TABLE IF NOT EXISTS gateway_credentials_v1 (
  slot INTEGER PRIMARY KEY CHECK(slot=1), schema_version INTEGER NOT NULL CHECK(schema_version=1),
  state TEXT NOT NULL CHECK(state IN ('isolated','active','refresh_pending')),
  version INTEGER NOT NULL CHECK(version BETWEEN 0 AND 9007199254740990),
  binding TEXT NOT NULL, expires_at INTEGER NOT NULL,
  nonce TEXT, envelope TEXT, op_id TEXT, reason TEXT NOT NULL,
  CHECK((version=0 AND state='isolated' AND nonce IS NULL AND envelope IS NULL)
    OR (version>0 AND nonce IS NOT NULL AND envelope IS NOT NULL)),
  CHECK((state='refresh_pending' AND op_id IS NOT NULL) OR (state<>'refresh_pending' AND op_id IS NULL))
) STRICT;
INSERT OR IGNORE INTO gateway_credentials_v1 VALUES (1,1,'isolated',0,'',0,NULL,NULL,NULL,'unprovisioned');`;
export const METADATA = 'SELECT schema_version,state,version,binding,expires_at,op_id,reason FROM gateway_credentials_v1 WHERE slot=1';
