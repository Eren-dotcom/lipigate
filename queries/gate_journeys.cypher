// Q1 connected gate. The [null] guard keeps missing-variant and empty-text
// journeys in the result: UNWIND [] would silently drop them (false CLEAR).
// Fail closed: parse_status <> 'OK' or NULL codepoints -> UNKNOWN, never PASS.
// __MAX_FALLBACK_HOPS__ is templated from probes.MAX_FALLBACK_HOPS (single cap).
MATCH (r:Release {id: $release})-[:INCLUDES]->(j:Journey)
WHERE $journey_ids IS NULL OR j.id IN $journey_ids
MATCH (j)-[:ON_SCREEN]->(s:Screen)
MATCH (j)-[:USES_KEY]->(k:MessageKey)
MATCH (j)-[:FOR_LOCALE]->(l:Locale)
MATCH (j)-[:NEEDS_CATEGORY]->(pc:PluralCategory)
MATCH (j)-[:ON_TARGET]->(t:RuntimeTarget)
OPTIONAL MATCH (k)-[:HAS_VARIANT]->(v:MessageVariant {category: pc.name})-[:FOR_LOCALE]->(l)
OPTIONAL MATCH (s)-[:PRIMARY_FONT]->(f0:Font)
WITH r, j, s, k, l, pc, t, v, f0,
     (v IS NOT NULL AND v.codepoints IS NULL) AS cps_missing,
     CASE WHEN v IS NULL OR size(coalesce(v.codepoints, [])) = 0
          THEN [null] ELSE v.codepoints END AS scan_cps
UNWIND scan_cps AS cp
OPTIONAL MATCH chain = (f0)-[:FALLBACK_TO*0..__MAX_FALLBACK_HOPS__]->(fc:Font)
WHERE cp IS NOT NULL
  AND all(e IN relationships(chain) WHERE e.target_id = t.id)
  AND cp IN fc.codepoints
WITH r, j, s, k, l, pc, t, v, f0, cps_missing, cp, min(length(chain)) AS cover_hop
WITH r, j, l, pc, t, v, f0, cps_missing,
     [x IN collect(CASE WHEN cp IS NOT NULL AND cover_hop IS NULL THEN cp END)
      WHERE x IS NOT NULL] AS uncovered_cps,
     max(cover_hop) AS cover_hops
WITH r, j, l, pc, t, v, uncovered_cps, cover_hops,
     CASE WHEN v IS NULL THEN 'FAIL'
          WHEN v.parse_status IS NULL OR v.parse_status <> 'OK' THEN 'UNKNOWN'
          WHEN cps_missing THEN 'UNKNOWN'
          WHEN f0 IS NULL THEN 'UNKNOWN'
          WHEN size(uncovered_cps) > 0 AND t.profiled THEN 'FAIL'
          WHEN size(uncovered_cps) > 0 THEN 'UNKNOWN'
          ELSE 'PASS' END AS raw_status,
     CASE WHEN v IS NULL THEN 'PLURAL_VARIANT_MISSING'
          WHEN v.parse_status IS NULL OR v.parse_status <> 'OK' THEN 'ICU_UNSUPPORTED'
          WHEN cps_missing THEN 'CODEPOINTS_MISSING'
          WHEN f0 IS NULL THEN 'FONT_CHAIN_MISSING'
          WHEN size(uncovered_cps) > 0 AND t.profiled THEN 'GLYPH_CHAIN_GAP'
          WHEN size(uncovered_cps) > 0 THEN 'UNPROFILED_FONT'
          WHEN cover_hops IS NULL OR cover_hops = 0 THEN 'NONE_PRIMARY_OR_EMPTY'
          ELSE 'NONE_FALLBACK' END AS reason_code
OPTIONAL MATCH (f:Finding)-[:ABOUT_JOURNEY]->(j)
WHERE f.status = 'OPEN' AND f.reason_code = reason_code
OPTIONAL MATCH (w:Waiver)-[:WAIVES]->(f)
WHERE w.revoked = false AND w.build_sha = $build_sha AND w.expires_at_unix > $now_unix
WITH j, l, pc, t, v, cover_hops, uncovered_cps, raw_status, reason_code,
     collect(DISTINCT w.id) AS waiver_ids
RETURN j.id AS journey_id, l.id AS locale, pc.name AS category, t.id AS target,
       v.id AS variant_id, cover_hops, uncovered_cps, raw_status, reason_code,
       waiver_ids,
       CASE WHEN raw_status = 'FAIL' AND size(waiver_ids) > 0 THEN 'WAIVED'
            ELSE raw_status END AS effective_status
ORDER BY journey_id
