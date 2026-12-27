-- First observed detection must occur within the labelled interval; missing is censored.
SELECT s.run_id,s.method,min(s.timestamp) FILTER(WHERE score>1) - e.onset AS delay_seconds,
       count(*) FILTER(WHERE s.score IS NOT NULL) AS eligible_target_windows
FROM scores s JOIN experiments e USING(run_id)
WHERE s.service=e.target AND s.timestamp>=e.onset AND s.timestamp<e.fault_end
GROUP BY s.run_id,s.method,e.onset ORDER BY s.run_id,s.method;
