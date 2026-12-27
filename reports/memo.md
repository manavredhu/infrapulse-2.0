# InfraPulse benchmark memo

**Data status: CONTROLLED LAB SIMULATION**

Deterministic offline simulation inspired by documented OTel scenario names. No measured cloud data.

Input observations: 70,365/70,500; gaps: 135. Cross-engine: PASS.

| Detector | F1 | Precision | Recall | FPR | AUROC | AP | Detected | Median detected delay |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Z-score | 0.074 | 0.061 | 0.093 | 0.048 | 0.644 | 0.068 | 5/5 | 0.0 s |
| EWMA | 0.063 | 0.050 | 0.084 | 0.053 | 0.491 | 0.050 | 5/5 | 0.0 s |
| MAD | 0.153 | 0.118 | 0.218 | 0.054 | 0.712 | 0.167 | 5/5 | 0.0 s |
| Isolation Forest | 0.318 | 0.250 | 0.436 | 0.044 | 0.889 | 0.345 | 5/5 | 60.0 s |

## Decision
Compare recall against false alert rate and latency. These scenario results do not establish production performance. Thresholds calibrated on different baseline windows; no test tuning.

## Methodology
Per-service test windows, current sample excluded from prior 30-slot baseline. EWMA updates after scoring; IForest fitted only on train complete rows. Non-target fault/recovery unknown; missing windows abstain. Undetected incidents have null delay.

## Figures
![timeline](timeline.png)
![roc-pr](roc-pr.png)
![heatmap](heatmap.png)
![engine-delta](engine-delta.png)
![pareto](pareto.png)
