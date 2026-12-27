-- Informational coverage; hard-fail policy is in Python and blocks the pipeline.
SELECT run_id,service,metric,split,count(*) AS expected,
       count(value) AS observed,count(*)-count(value) AS gaps,
       count(value)::DOUBLE/count(*) AS coverage
FROM timeline GROUP BY ALL ORDER BY run_id,service,metric,split;
