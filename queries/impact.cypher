// Impact queries: the three questions only the connected graph can answer.
// Parsed by store.impact_queries() on the "-- @query <name>" markers; the
// same text runs in Python (relate-db) and in the browser (Relate WASM).

// @query font_blast_radius
// If a font drops out of every fallback chain, which journeys break?
// "depends" = font is in the journey's target chain; "breaks" = the font
// is the SOLE coverer of at least one required codepoint in that chain,
// so dropping it leaves that codepoint uncovered (cmap scope only).
MATCH (j:Journey)-[:ON_SCREEN]->(s:Screen)-[:PRIMARY_FONT]->(f0:Font)
MATCH (j)-[:USES_KEY]->(k:MessageKey)
MATCH (j)-[:FOR_LOCALE]->(l:Locale)
MATCH (j)-[:NEEDS_CATEGORY]->(pc:PluralCategory)
MATCH (j)-[:ON_TARGET]->(t:RuntimeTarget)
OPTIONAL MATCH (k)-[:HAS_VARIANT]->(v:MessageVariant {category: pc.name})-[:FOR_LOCALE]->(l)
OPTIONAL MATCH chain = (f0)-[:FALLBACK_TO*0..__MAX_FALLBACK_HOPS__]->(fc:Font)
WHERE all(e IN relationships(chain) WHERE e.target_id = t.id)
WITH j, s, l, t, v, collect(DISTINCT fc) AS fonts
UNWIND fonts AS f
WITH j, s, l, t, f,
     [cp IN coalesce(v.codepoints, []) WHERE cp IN f.codepoints
      AND none(o IN fonts WHERE o.id <> f.id AND cp IN o.codepoints)] AS sole_cps
RETURN f.id AS font_id,
       collect(DISTINCT j.id) AS depends_journey_ids,
       collect(DISTINCT CASE WHEN size(sole_cps) > 0 THEN j.id END) AS breaks_journey_ids,
       collect(DISTINCT CASE WHEN size(sole_cps) > 0 THEN s.id END) AS breaks_screens,
       collect(DISTINCT CASE WHEN size(sole_cps) > 0 THEN l.id END) AS breaks_locales,
       collect(DISTINCT CASE WHEN size(sole_cps) > 0 THEN t.id END) AS breaks_targets,
       collect(sole_cps) AS sole_cp_lists
ORDER BY size(breaks_journey_ids) DESC, size(depends_journey_ids) DESC, font_id

// @query shared_roots
// Open failures clustered by their shared root-cause node: one missing
// variant node (key+locale+category) or one font chain (target+primary)
// can block many journeys; fixing the root fixes the cluster.
MATCH (find:Finding {status: 'OPEN'})-[:ABOUT_JOURNEY]->(j:Journey)
MATCH (j)-[:ON_SCREEN]->(s:Screen)
MATCH (j)-[:USES_KEY]->(k:MessageKey)
MATCH (j)-[:FOR_LOCALE]->(l:Locale)
MATCH (j)-[:NEEDS_CATEGORY]->(pc:PluralCategory)
MATCH (j)-[:ON_TARGET]->(t:RuntimeTarget)
OPTIONAL MATCH (s)-[:PRIMARY_FONT]->(f0:Font)
OPTIONAL MATCH (find)-[:UNCOVERED_CP]->(ucp:Codepoint)
WITH find, j, s, k, l, t,
     CASE WHEN find.reason_code = 'PLURAL_VARIANT_MISSING'
          THEN 'missing-variant:' + k.id + ':' + l.id + ':' + pc.name
          WHEN find.reason_code = 'GLYPH_CHAIN_GAP'
          THEN 'font-chain:' + t.id + ':' + coalesce(f0.id, 'none')
          ELSE 'finding:' + find.id END AS root_id,
     CASE WHEN find.reason_code = 'PLURAL_VARIANT_MISSING' THEN 'MissingVariant'
          WHEN find.reason_code = 'GLYPH_CHAIN_GAP' THEN 'FontChain'
          ELSE 'Finding' END AS root_kind,
     collect(DISTINCT ucp.hex) AS uncovered_hex
RETURN root_id, root_kind, find.reason_code AS reason_code,
       collect(DISTINCT j.id) AS journey_ids,
       collect(DISTINCT s.id) AS screens,
       collect(DISTINCT l.id) AS locales,
       collect(DISTINCT t.id) AS targets,
       collect(DISTINCT k.id) AS keys,
       collect(uncovered_hex) AS uncovered_hex_lists
ORDER BY size(journey_ids) DESC, root_id

// @query waiver_flips
// Waiver lineage: which verdicts flip, and when, if a waiver expires or is
// revoked. Expiry is strict (flip_at == expires_at_unix, already EXPIRED
// at that instant), matching gate_journeys.cypher.
MATCH (w:Waiver)-[:WAIVES]->(find:Finding)-[:ABOUT_JOURNEY]->(j:Journey)
WITH w, find, j,
     CASE WHEN w.revoked THEN 'REVOKED'
          WHEN w.build_sha <> $build_sha THEN 'WRONG_BUILD'
          WHEN w.expires_at_unix <= $now_unix THEN 'EXPIRED'
          ELSE 'ACTIVE' END AS waiver_state
RETURN w.id AS waiver_id, j.id AS journey_id,
       find.reason_code AS reason_code, waiver_state,
       CASE WHEN waiver_state = 'ACTIVE' THEN 'WAIVED' ELSE 'FAIL' END AS effective_now,
       'FAIL' AS effective_if_expired_or_revoked,
       waiver_state = 'ACTIVE' AS will_flip,
       w.expires_at_unix AS flip_at_unix,
       w.expires_at_unix - $now_unix AS seconds_until_flip,
       w.build_sha AS build_sha, w.revoked AS revoked, w.reason AS reason
ORDER BY flip_at_unix, waiver_id
