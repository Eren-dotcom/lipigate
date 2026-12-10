// Q3 waiver lifecycle. Expiry is strict: expires_at_unix == now is EXPIRED.
MATCH (w:Waiver)-[:WAIVES]->(f:Finding)
RETURN w.id AS waiver_id, f.id AS finding_id, w.build_sha AS build_sha,
       w.revoked AS revoked, w.expires_at_unix AS expires_at_unix,
       CASE WHEN w.revoked THEN 'REVOKED'
            WHEN w.build_sha <> $build_sha THEN 'WRONG_BUILD'
            WHEN w.expires_at_unix <= $now_unix THEN 'EXPIRED'
            WHEN w.expires_at_unix <= $now_unix + $warn_window THEN 'EXPIRING_SOON'
            ELSE 'ACTIVE' END AS waiver_state
ORDER BY waiver_id
