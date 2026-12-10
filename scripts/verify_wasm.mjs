#!/usr/bin/env node
// Verify the live WASM demo headlessly: seed the exported graph into
// @relate/relate-wasm, run the real gate/waiver Cypher, compare rows to
// the Python-generated snapshot, and prove rehearsal rollback.
// Usage: node scripts/verify_wasm.mjs [docs/demo]
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const demo = resolve(process.argv[2] || join(root, "docs/demo"));
const payload = JSON.parse(readFileSync(join(demo, "snapshot.json"), "utf8"));
const vendor = join(demo, "vendor/relate-wasm");
const { default: init, RelateDb } =
  await import(pathToFileURL(join(vendor, "relate.js")).href);
await init({ module_or_path: readFileSync(join(vendor, "relate_bg.wasm")) });

const db = new RelateDb();
for (const raw of db.executeScript(payload.seed, null)) {
  const env = JSON.parse(raw);
  if (env.error) throw new Error("seed failed: " + env.error);
}
const exec = (cypher, params) => {
  const env = JSON.parse(db.execute(cypher, JSON.stringify(params)));
  if (env.error) throw new Error(env.error);
  return env;
};
const rel = payload.release;
const params = { release: rel.id, now_unix: rel.now_unix,
                 build_sha: rel.build_sha, warn_window: 7200, journey_ids: null };
const counts = () => exec("MATCH (n) RETURN count(n) AS c", {}).rows[0].c;
console.log("seeded nodes:", counts());

const gate = exec(payload.cypher.gate_journeys, params);
const expected = payload.contexts[`0|${rel.build_sha}`].rows;
const key = r => [r.journey_id, r.category, r.raw_status, r.reason_code,
                  r.effective_status, [...r.uncovered_cps].sort().join(","),
                  [...r.waiver_ids].sort().join(",")].join("|");
const got = gate.rows.map(key).sort(), want = expected.map(key).sort();
if (JSON.stringify(got) !== JSON.stringify(want)) {
  console.error("WASM gate != Python gate");
  got.forEach((g, i) => { if (g !== want[i]) console.error(" got ", g, "\n want", want[i]); });
  process.exit(1);
}
console.log(`gate rows match Python: ${got.length}/29, ${gate.elapsed_ms.toFixed(1)} ms`);

const waivers = exec(payload.cypher.waiver_audit,
                     { ...params, now_unix: rel.now_unix + 3600 }).rows;
const mr = waivers.find(w => w.waiver_id === "W-mr-cart");
if (mr.waiver_state !== "EXPIRED") throw new Error("waiver expiry wrong: " + mr.waiver_state);
console.log("waiver at T0+3600: W-mr-cart EXPIRED ✓");

for (const [name, cypher] of Object.entries(payload.presets)) {
  const env = exec(cypher, params);
  console.log(`preset "${name}": ${env.rows.length} rows`);
}

// Impact queries: WASM rows must match the Python-generated snapshot.
const flatSorted = lists => [...new Set(lists.flat())].sort((a, b) =>
  typeof a === "number" ? a - b : String(a).localeCompare(String(b)));
const canon = v => Array.isArray(v) ? v.map(canon).sort((a, b) =>
    JSON.stringify(a).localeCompare(JSON.stringify(b)))
  : v && typeof v === "object" ? Object.fromEntries(
      Object.keys(v).sort().map(k => [k, canon(v[k])])) : v;
function normalizeImpact(kind, rows) {
  return rows.map(r => {
    const out = { ...r };
    if (kind === "font_blast_radius") {
      out.sole_covered_cps = flatSorted(out.sole_cp_lists || [out.sole_covered_cps]);
      delete out.sole_cp_lists; delete out.depends_count; delete out.breaks_count;
    }
    if (kind === "shared_roots") {
      out.uncovered_hex = flatSorted(out.uncovered_hex_lists || [out.uncovered_hex]);
      delete out.uncovered_hex_lists; delete out.journey_count;
    }
    return out;
  });
}
const snapImpact = payload.contexts[`0|${rel.build_sha}`].impact;
for (const kind of ["font_blast_radius", "shared_roots", "waiver_flips"]) {
  const got = normalizeImpact(kind, exec(payload.cypher.impact[kind], params).rows);
  const want = normalizeImpact(kind, snapImpact[kind]);
  if (JSON.stringify(canon(got)) !== JSON.stringify(canon(want))) {
    console.error(`WASM impact ${kind} != Python impact`);
    console.error(" got ", JSON.stringify(canon(got)));
    console.error(" want", JSON.stringify(canon(want)));
    process.exit(1);
  }
  console.log(`impact ${kind}: WASM rows match Python (${got.length} rows) ✓`);
}

const fix = payload.fixes.find(f => f.fix_id === "FIX-add-mr-other");
const n0 = counts();
db.begin();
exec(fix.mutation, fix.params);
const inside = exec(payload.cypher.gate_journeys, params).rows;
db.rollback();
const after = exec(payload.cypher.gate_journeys, params).rows;
const restored = inside.filter(r => r.journey_id === "j-mr-2-android")[0];
if (restored.effective_status !== "PASS") throw new Error("rehearsal did not restore");
if (counts() !== n0) throw new Error("rollback left nodes behind");
if (JSON.stringify(after.map(key).sort()) !== JSON.stringify(want))
  throw new Error("gate after rollback != before");
console.log(`rehearsal FIX-add-mr-other: PASS in tx, rollback clean (${n0} nodes) ✓`);
console.log("WASM DEMO VERIFIED");
