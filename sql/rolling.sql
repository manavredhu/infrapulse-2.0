-- Exclude the current timestamp. Missing samples occupy grid slots but not aggregates.
SELECT run_id,service,metric,timestamp,value,split,label,
       count(value) OVER prior AS n,
       avg(value) OVER prior AS mean,
       stddev_pop(value) OVER prior AS std
FROM timeline
WINDOW prior AS (PARTITION BY run_id,service,metric ORDER BY timestamp
                 ROWS BETWEEN 30 PRECEDING AND 1 PRECEDING)
ORDER BY run_id,service,metric,timestamp;
