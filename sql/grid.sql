-- Expected grid: cross only the declared signals with each run's half-open interval.
-- A non-target during a fault is unknown, not automatically a true negative.
CREATE TABLE timeline AS
WITH expected AS (
    SELECT e.*, r.service, r.metric, unnest(range(start_ts,end_ts,step_s)) AS timestamp
    FROM experiments e CROSS JOIN registry r
)
SELECT x.run_id, x.timestamp, x.service, x.metric, o.value,
    CASE WHEN x.timestamp < x.train_end THEN 'train'
         WHEN x.timestamp < x.test_start THEN 'calibration' ELSE 'test' END AS split,
    CASE WHEN x.timestamp >= x.test_start AND x.timestamp < x.onset THEN 0
         WHEN x.timestamp >= x.onset AND x.timestamp < x.fault_end AND x.service=x.target THEN 1
         WHEN x.timestamp >= x.recovery_end THEN 0
         ELSE NULL END AS label
FROM expected x LEFT JOIN observations o USING(run_id,timestamp,service,metric);
