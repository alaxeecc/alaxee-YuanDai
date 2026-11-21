/** TEST-ONLY "nothing is ever erased" guard helper for the fresh synthetic PG started by sql-fixtures.mjs. No cloud, no real data. */
import fs from 'node:fs';

// Applied LAST, after the read, write, recall, question, moment, meaning, timely and correction overlays (admin session).
export async function installKeep(db) {
  await db.cluster.admin.query(fs.readFileSync(new URL('./sql/keep-fixture.sql', import.meta.url), 'utf8'));
}
