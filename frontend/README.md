# Utility Management Dashboard

Industrial utility-monitoring frontend built with React and Vite. The current
application is a management/demo prototype backed by illustrative sample data;
it has no connected backend, live meter telemetry, or production authentication.

## Run locally

```sh
npm install
npm run dev
```

From the `frontend` directory, the available checks are:

```sh
npm test
npm run lint
npm run build
```

## Frontend modules

- **Overview:** utility KPIs, baseline summaries, and management/data status.
- **Utilities:** Electricity, Water, Compressed Air, Gas, and a Diesel/DG
  configuration-required state.
- **Operations:** production/sales readiness and demo plant/equipment
  drill-down.
- **Management:** demo data-quality/threshold alerts, report preview and CSV
  export, and in-memory baseline and demand configuration.

All demo readings, equipment labels, and plant mappings must be treated as
illustrative, not as verified plant data. Baseline/demand edits and alert
acknowledgement/resolution are page/session-memory interactions and are not
persistent or authoritative. Unsupported measurements remain unavailable rather
than being inferred or replaced with zero.

## Source layout

- `src/pages/` contains pages and application flows.
- `src/components/` contains shared dashboard, chart, table, and status UI.
- `src/data/mock/` contains illustrative utility datasets.
- `src/data/managementData.js` normalizes existing mock data for management
  pages and drill-down views.
- `src/utils/` contains calculation, formatting, and CSV serialization helpers.

Future FastAPI integration requirements and proposed data contracts are
documented in
[`../docs/frontend-backend-integration-readiness.md`](../docs/frontend-backend-integration-readiness.md).
