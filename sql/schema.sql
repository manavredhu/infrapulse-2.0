-- Source grain is unique (run_id, timestamp [UTC epoch seconds], service, metric).
CREATE TABLE experiments(
  run_id VARCHAR PRIMARY KEY, scenario VARCHAR, target VARCHAR, signal VARCHAR,
  start_ts BIGINT, train_end BIGINT, test_start BIGINT, onset BIGINT,
  fault_end BIGINT, recovery_end BIGINT, end_ts BIGINT, step_s INTEGER
);
CREATE TABLE registry(service VARCHAR, metric VARCHAR, PRIMARY KEY(service,metric));
