// Read-only store inspection (run with no writer handle open).
MATCH (n) RETURN labels(n) AS labels, count(*) AS nodes ORDER BY nodes DESC;
MATCH ()-[e]->() RETURN type(e) AS relationship, count(*) AS edges ORDER BY edges DESC;
MATCH (f:Finding) RETURN f.status AS status, f.reason_code AS reason, count(*) AS findings
ORDER BY status, reason;
MATCH (r:Release)-[:INCLUDES]->(j:Journey) RETURN r.id AS release, r.build_sha AS build_sha,
count(j) AS journeys;
