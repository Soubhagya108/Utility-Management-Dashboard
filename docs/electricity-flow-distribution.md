# Electricity Flow Distribution (Sankey) — Data Structure, Assumptions & Integration Guide

**Project:** Industrial Utility Management IoT Dashboard  
**Status:** Frontend Feature Implemented with `DEMO / SYNTHETIC` Data (Backend API Proposed, Not Yet Implemented)  
**Frontend Modules:**
- Data & hierarchy config: `frontend/src/data/mock/electricityFlowData.js`
- Flow calculation & reconciliation engine: `frontend/src/utils/electricityFlow.js`
- UI components: `frontend/src/components/flows/ElectricityFlowDistribution.jsx`, `ElectricitySankeyChart.jsx`, `ElectricityFlowSummary.jsx`, `ElectricityFlowFilters.jsx`, `ElectricityFlowPreview.jsx`

---

## 1. Configurable Hierarchy Data Structure

The flow calculation engine (`buildElectricityFlowModel`) accepts a configurable node tree/DAG rather than hardcoding plant names or meter IDs:

```json
{
  "plant_id": "EXAMPLE-PLANT",
  "hierarchy": [
    {
      "id": "src-grid",
      "name": "Utility Grid 33kV (Demo)",
      "level": "source",
      "parentId": null,
      "meterId": "EXAMPLE-MTR-GRID",
      "category": "source_grid"
    },
    {
      "id": "inc-tr1",
      "name": "Transformer TR-1",
      "level": "incomer",
      "parentId": "src-grid",
      "meterId": "EXAMPLE-MTR-INC-TR1",
      "category": "incomer"
    }
  ],
  "readings": [
    {
      "nodeId": "src-grid",
      "meterId": "EXAMPLE-MTR-GRID",
      "unit": "kWh",
      "value": 10800,
      "qualityStatus": "valid",
      "timestamp": "2026-12-16T05:30:00.000Z"
    }
  ]
}
```

Supported hierarchy tiers (`FLOW_LEVEL_ORDER`):
1. `source` — Incoming Power Sources (e.g., Utility Grid, Captive Solar, DG Bus)
2. `incomer` — Transformers / Main Incomers
3. `feeder` — Main Feeders / Substations
4. `department` — Departments / Production Areas
5. `equipment` — Production Lines / Individual Equipment
6. `unallocated` — Computed residual (`Unmetered / Unallocated (<Parent>)` or `Unaccounted / Offline Share (<Parent>)`)

---

## 2. Calculation & Data Integrity Rules Implemented

1. **No Parent-Child Double-Counting:** `totalIncoming` sums only root incoming sources (`source`), and `totalAllocated` sums only the canonical allocation tier (`department` nodes at plant view, or direct children when drilled down). Intermediate `incomer` and `feeder` meters are never added on top of their children.
2. **Explicit Unmetered / Unallocated Flows:** At every parent node with direct children, `residual = parentValue - sum(validDirectChildren)`. Positive residuals above `reconciliationTolerance` generate an explicit `Unmetered / Unallocated` ribbon so losses/unmetered circuits are visible rather than hidden.
3. **Negative Reconciliation Flagging:** If downstream metered children exceed their parent (`residual < -reconciliationTolerance`), the model flags `reconciliation.hasNegativeBalance = true` (`status: "negative_imbalance"`) with exact negative variance rather than silently clamping to `0`.
4. **Data Quality & Nullable Preservation:** `missing`, `invalid`, and `offline` readings remain `null` and are counted separately; `stale` readings remain tagged `stale` and excluded from valid-only allocated sums; unavailable meters never become `0`.
5. **Strict `kWh` vs. `kW` Separation:**
   - **Energy Mode (`kWh`):** Aggregates period consumption over the selected window (`Today`, `Yesterday`, `This Week`, `This Month`, `Custom Date Range`).
   - **Power Mode (`kW`):** Enforces synchronized timestamps across valid active meters (`checkPowerTimestampAlignment`). Unsynchronized timestamps or unit mismatches return `status: "unavailable"` instead of silent estimation.

---

## 3. Proposed Future Backend API Contract (Not Yet Implemented)

When Phase 2A.4 Meter Registry (`electricity_meters` with `parent_meter_id`, `meter_role`, `include_in_plant_total`, `energy_reading_mode`) and Energy Normalization services are implemented, the frontend can consume a single backend endpoint without changing the Sankey UI components:

### `GET /api/v1/electricity/flow`
- **Query Parameters:**
  - `plant_id` (required)
  - `mode`: `"kWh"` or `"kW"` (required)
  - `start_time` (tz-aware ISO 8601, required)
  - `end_time` (tz-aware ISO 8601, required)
  - `as_of` (optional tz-aware timestamp for `kW` snapshot)
  - `focus_node_id` (optional subtree root)
- **Proposed Response Shape (`ILLUSTRATIVE SYNTHETIC DATA ONLY`):**
```json
{
  "_notice": "ILLUSTRATIVE SYNTHETIC DATA ONLY — NOT ACTUAL PLANT DATA",
  "plant_id": "EXAMPLE-PLANT",
  "mode": "kWh",
  "unit": "kWh",
  "window": {
    "start_time": "2026-12-15T18:30:00Z",
    "end_time": "2026-12-16T05:30:00Z",
    "timezone": "Asia/Kolkata"
  },
  "reconciliation_tolerance": 0.5,
  "hierarchy": [],
  "readings": []
}
```
*(Alternatively, the backend can return the normalized `hierarchy` + `readings` pair directly into `buildElectricityFlowModel()` so client-side drill-down, highlighting, and unit checks require zero duplicate requests.)*

---

## 4. Current Assumptions & Remaining Dependencies for Live Plant Integration

- **Assumptions made for the demo implementation:**
  - Multi-source transformers (`Utility Grid + Captive Solar -> Transformer TR-2`) allocate single-destination sources (`Solar`) first and draw the remaining share from shared grid supply.
  - Default reconciliation tolerances are illustrative (`0.5 kWh`, `0.25 kW`) and configurable per plant.
  - `stale` readings are excluded from valid-only allocated sums while surfaced in data completeness breakdowns.
- **Remaining dependencies to connect actual plant data:**
  1. Stakeholder sign-off on [phase-2a-4-electricity-confirmation-checklist.md](phase-2a-4-electricity-confirmation-checklist.md) and populated `electricity-meter-master-template.csv`.
  2. Persistent `electricity_meters` registry with verified `parent_meter_id` hierarchy, `meter_role`, `energy_reading_mode`, and `department` mapping.
  3. Backend energy normalization & time-aligned power snapshot endpoints (`GET /api/v1/electricity/flow` or equivalent).
  4. Approved plant reconciliation tolerance (`%` / `kWh` / `kW`) accounting for CT/PT metering tolerances and transformer losses.
