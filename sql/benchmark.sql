-- Same eligible labelled service windows across every method.
-- An alarm is strict > 1 after effective calibration threshold normalization.
SELECT method,
       count(*) FILTER (WHERE label=1 AND score>1) AS tp,
       count(*) FILTER (WHERE label=0 AND score>1) AS fp,
       count(*) FILTER (WHERE label=1 AND score<=1) AS fn,
       count(*) FILTER (WHERE label=0 AND score<=1) AS tn
FROM scores WHERE split='test' AND label IS NOT NULL AND score IS NOT NULL
GROUP BY method ORDER BY method;
