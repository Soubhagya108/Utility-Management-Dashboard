# Frontend/backend integration readiness

## Status and scope

The current application is a Vite/React frontend backed by static demo datasets.
There is no API client, FastAPI service, database, IoT gateway connection, or
authentication provider in this repository. The endpoints and contracts below
are proposed requirements for a future integration; none are implemented or
assumed to exist.

The frontend currently normalizes equipment and report rows in
`frontend/src/data/managementData.js`. A future API adapter should implement
that boundary and leave page components consuming normalized domain data rather
than embedding HTTP calls in components.

## Common conventions

- Prefix endpoints with `/api/v1`; publish an OpenAPI document and version
  breaking response changes.
- Use stable opaque IDs for plants, areas, lines, meters, sensors, baselines,
  configurations, and alerts. Display names must not be used as identifiers.
- Send timestamps as ISO 8601 with an explicit UTC offset; UTC (`Z`) is
  preferred. Include both measurement time and ingestion/last-communication
  time when they differ.
- Include an engineering unit on every measurement. Never infer or silently
  convert between `kWh`, `kVAh`, `kW`, `kVA`, `KL`, `Nm³`, `SCM`, `kg`, or
  other units.
- Use nullable numeric values for unavailable measurements. A missing,
  invalid, offline, or stale value must not be substituted with zero.
- Define the valid-total policy centrally. The current frontend sums `valid`
  samples only; stale values can be displayed with a quality badge but should
  not enter valid-only totals unless the business explicitly approves a policy.
- Support `from`, `to`, `plantId`, `utility`, `areaId`, `lineId`, `equipmentId`,
  `meterId`, `parameter`, and aggregation/scope filters as applicable.
- Return stable ordering, pagination metadata for list endpoints, and explicit
  empty result sets. Return structured validation and authorization errors;
  do not return success-shaped empty data on failure.
- Include source/provenance and quality metadata so the UI can distinguish
  measured, calculated, estimated, and unavailable values.

## Common response structures

### Reading

Required fields:

| Field | Contract |
| --- | --- |
| `readingId` | Stable reading identifier |
| `plantId` | Owning plant |
| `equipmentId` / `meterId` | Source equipment; nullable only for an explicitly plant-level aggregate |
| `utility` | Canonical utility category |
| `parameter` | Stable parameter key, such as `energyConsumption` or `flowRate` |
| `value` | Finite number or `null` |
| `unit` | Engineering unit for this value |
| `timestamp` | Measurement time, ISO 8601 |
| `qualityStatus` | `valid`, `stale`, `missing`, `invalid`, or `offline` |
| `lastCommunicationAt` | Last source communication time, when known |
| `source` | Meter/gateway/calculation provenance |
| `aggregation` | Raw/sample interval definition for aggregates |

Define aggregation semantics explicitly: interval start/end, timezone, whether
the value is a sum, average, maximum, or instantaneous reading, and treatment of
partial intervals. The frontend must not aggregate incomparable measurements.

### KPI

Use one common shape for KPI display and comparison:

| Field | Contract |
| --- | --- |
| `key`, `label` | Stable metric key and localized display label |
| `value`, `unit` | Numeric value or `null`, plus unit |
| `periodStart`, `periodEnd` | Exact reporting interval |
| `qualityStatus` | Data-quality state/summary |
| `sourceCount`, `validCount` | Counts supporting coverage and quality summaries |
| `calculationMethod` | Raw, aggregate, or formula identifier/version |
| `baseline` | Optional applicable baseline reference, not an unversioned number |

## Plant and equipment hierarchy

Proposed reads:

- `GET /plants`
- `GET /plants/{plantId}/hierarchy`
- `GET /equipment/{equipmentId}`
- `GET /meters/{meterId}`
- `GET /meters/{meterId}/readings?from=...&to=...&parameter=...`

The hierarchy should model `Plant → Area → Line → Utility → Equipment → Meter
/Sensor` with stable IDs, parent IDs, display names, utility associations,
engineering units, active dates, and optional topology metadata. The current
demo mappings do not establish validated plant areas, line IDs, or a live
single-line diagram. The API must distinguish unknown/unmapped hierarchy from
an empty but confirmed area.

Meter/sensor metadata should include meter ID, name, utility, parameter
capabilities, unit, equipment/area/line links, enabled state, commissioning
dates, and gateway/communication metadata where approved. Never provide
unconfirmed equipment ratings or plant topology.

## Utility data requirements

Common read patterns should support:

- `GET /plants/{plantId}/utility-readings`
- `GET /plants/{plantId}/utility-kpis`
- `GET /equipment/{equipmentId}/readings`
- `GET /meters/{meterId}/readings`

All time-series responses need time range, aggregation, units, quality, and
pagination/maximum-range semantics.

| Utility | Data required |
| --- | --- |
| Electricity | Energy (`kWh`/`kVAh` kept distinct), demand (`kW`/`kVA`), demand integration interval, voltage, current, power factor, feeder associations, meter readings, and tariff/budget records only when approved |
| Water | Volume, flow rate, source, reuse where measured, meter/area association, and separate consumption versus instantaneous flow semantics |
| Compressed air | Air volume/flow, pressure, compressor state, compressor energy, runtime/load hours, and unit basis; do not treat air volume as electrical energy |
| Gas | Configured gas type and measurement basis, consumption, flow, pressure, meter mapping, and effective-dated tariff; no implicit SCM/Nm³/mass conversion |
| Diesel / DG | Consumption meter readings, fuel-level readings, refill transactions, DG state, generation, and enough synchronized data to calculate fuel efficiency |

Cost and budget APIs need currency, tariff/budget basis, effective dates,
tax/charge treatment, and an auditable calculation method. If these are absent,
the frontend should continue showing cost as unavailable.

## Baselines, thresholds, and demand

Proposed endpoints:

- `GET /plants/{plantId}/baselines` with utility, KPI, area/equipment, period,
  effective date, and status filters.
- `POST /baselines` to create a draft.
- `PATCH /baselines/{baselineId}` to edit drafts only.
- `POST /baselines/{baselineId}/approve` and
  `POST /baselines/{baselineId}/revisions` as explicit lifecycle commands.
- `GET /plants/{plantId}/demand-configurations` and corresponding
  draft/approve/revision commands for contract demand.

Baseline records need a stable series ID, version, status, unit, reporting
period, methodology, performance direction, effective dates, thresholds,
creator/approver identities, and audit timestamps. Define whether effective
date bounds are inclusive and prohibit ambiguous overlapping approved records.
Validate units and threshold ordering server-side as well as in the UI.
Approval must use authenticated roles and audit history; the current frontend
“Approve demo” action is not authoritative.

Contract demand is a separate `kVA` configuration and must include the
integration interval and effective dates. Demand utilization may only be
calculated when the measured maximum-demand interval is verified to match the
approved configuration. Do not compare demand against `kWh`/`kVAh` baselines.

## Alerts and exceptions

Proposed endpoints:

- `GET /alerts?plantId=...&utility=...&severity=...&status=...&from=...&to=...`
- `POST /alerts/{alertId}/acknowledge`
- `POST /alerts/{alertId}/resolve`

Alert records should include stable ID, event timestamp, plant, utility,
equipment/meter, severity (`critical`, `warning`, `informational`), type
(threshold, abnormal consumption, stale data, communication failure, etc.),
description, source reading/rule reference, acknowledgement user/time, and
resolution user/time/status. Alert creation, deduplication, escalation,
notifications, and resolution history belong to the backend. The current UI
only derives demo exceptions from existing mock data and stores its actions in
page memory.

## Reports and exports

Proposed endpoints:

- `GET /reports/definitions`
- `POST /reports/preview` with a validated report type and filters
- `POST /reports/export` or a streamed `GET` for CSV with matching filters

Report definitions should declare supported filters, units, aggregation,
quality treatment, timezone, and whether the report is available. Cover daily
and monthly utility usage, per-utility readings, production versus consumption,
cost/budget, and data quality. Diesel, sales, cost, and synchronized
production/utility reports must return explicit unavailable reasons until
their source data exists. CSV columns need stable identifiers, timestamps,
units, quality status, and a defined escaping/encoding convention.

## Production and sales

Production and sales are separate source domains and should not share inferred
values. Proposed reads:

- `GET /plants/{plantId}/production?from=...&to=...&shiftId=...`
- `GET /plants/{plantId}/sales?from=...&to=...`

Production requires quantity, product/unit, timestamp or shift interval,
production line, quality status, and source. Sales requires quantity,
product/unit, booking/delivery period, and source. The backend/business owners
must define how production time windows align with utility aggregation windows
before reporting intensity or sales-to-consumption ratios. The current
frontend only has illustrative plant-level snapshots; it has no production
history, shift data, or sales source.

## Integration sequence

1. Confirm plant/equipment IDs, units, aggregation intervals, data-quality
   definitions, and ownership with plant and business stakeholders.
2. Publish the FastAPI OpenAPI schema and representative contract fixtures
   that contain no production secrets or unapproved plant data.
3. Implement an API adapter alongside the current mock adapter, retaining the
   same normalized shapes and explicit loading/error/unavailable states.
4. Add contract tests for null readings, stale/offline quality, unit mismatch,
   effective-date boundaries, pagination, and empty ranges.
5. Connect authenticated baseline approvals, alert actions, and exports only
   after backend authorization and audit semantics are agreed.
