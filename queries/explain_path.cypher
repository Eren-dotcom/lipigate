// Q2 path receipt for one journey ($journey_id). Mirrors store.explain().
MATCH p=(j:Journey {id: $journey_id})-[:ON_SCREEN]->(s:Screen)
MATCH (j)-[:USES_KEY]->(k:MessageKey)
MATCH (j)-[:FOR_LOCALE]->(l:Locale)
MATCH (j)-[:NEEDS_CATEGORY]->(pc:PluralCategory)
MATCH (j)-[:ON_TARGET]->(t:RuntimeTarget)
OPTIONAL MATCH pv=(k)-[:HAS_VARIANT]->(v:MessageVariant {category: pc.name})-[:FOR_LOCALE]->(l)
OPTIONAL MATCH (s)-[:PRIMARY_FONT]->(f0:Font)
OPTIONAL MATCH (find:Finding)-[:ABOUT_JOURNEY]->(j)
OPTIONAL MATCH (find)-[:UNCOVERED_CP]->(ucp:Codepoint)
OPTIONAL MATCH (w:Waiver)-[:WAIVES]->(find)
RETURN p, pv, j.sample_lexeme AS sample, k.id AS key, s.id AS screen,
       pc.name AS category, t.id AS target, t.profiled AS target_profiled,
       v.text AS variant_text, f0.id AS primary_font,
       collect(DISTINCT ucp.hex) AS uncovered_hex,
       collect(DISTINCT {finding: find.id, status: find.status, waiver: w.id,
                         build: w.build_sha, expires: w.expires_at_unix,
                         revoked: w.revoked}) AS finding_receipts
