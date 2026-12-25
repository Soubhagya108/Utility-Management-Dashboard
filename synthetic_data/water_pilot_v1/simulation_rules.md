# Synthetic Water Pilot Simulation Rules (`water_pilot_v1`)

**Notice:** All rules and constants below are **synthetic simulation assumptions** generated from seed `20261125`.

## 1. Time Grid & Quantization
- Window: `2026-11-24T18:30:00Z` (inclusive) to `2026-12-24T18:30:00Z` (exclusive) — `30` full `Asia/Kolkata` days.
- Cadence: `900s` (`15` minutes, `delta_t = 0.25 hr`), `2,880` timestamps (`2,879` intervals).
- Precision: `3` decimal places (`ROUND_HALF_UP`) for both `WaterFlowRate` (`KL/hr`) and `TotalVolume` (`KL`).

## 2. Equations & Balance Closure
- Consumers (`SIM-WTR-M03`, `SIM-WTR-M04`, `SIM-WTR-M05`) and reuse sub-stream (`SIM-WTR-M06 <= 0.80 * SIM-WTR-M04`) are generated first across IST active shifts (`06:00-22:00`), night baseline (`22:00-06:00`), and Sunday turndown.
- Unmetered distribution loss `Q_loss` (~2.1%–2.9% of fresh consumer load; `0.000` during shutdown) is added before splitting exact fresh demand across `SIM-WTR-M01` and `SIM-WTR-M02`:
  `Q_M01 + Q_M02 = Q_M03 + (Q_M04 - Q_M06) + Q_M05 + Q_loss` (exact to `0.000 KL/hr`).
- Cumulative totalizers are integrated strictly per meter using trapezoidal integration without silent balance adjustment:
  `delta_V(k) = round_3(((Q(k-1) + Q(k)) / 2) * 0.25)`, `V(k) = V(k-1) + delta_V(k)`.

## 3. Planned Shutdown Boundary Model
- Shutdown zero-flow readings (`Q = 0.000 KL/hr` on all 6 meters): `2026-12-13T00:30:00Z` through `2026-12-13T08:30:00Z` inclusive (`33` timestamps).
- `00:15:00Z -> 00:30:00Z`: transition into shutdown (`delta_V > 0`).
- `00:30:00Z -> 00:45:00Z` .. `08:15:00Z -> 08:30:00Z` (`32` intervals): fully zero-flow (`delta_V = 0.000 KL`, flat totalizer).
- `08:30:00Z -> 08:45:00Z`: transition out of shutdown (`delta_V > 0`).

## 4. Isolated Data-Quality Scenarios (`water_telemetry_anomalies.csv`)
All 6 scenarios (`comm_outage`, `missing_value`, `invalid_flow`, `duplicate_record`, `totalizer_reset`, `abnormal_flow_spike`) are stored exclusively in `water_telemetry_anomalies.csv`, never inside `water_telemetry.csv`.
