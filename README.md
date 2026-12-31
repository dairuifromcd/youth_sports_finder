# Youth Sports Finder — Basketball V2

A map-driven directory of affiliated community basketball clubs and regular team training venues for Greater Brisbane families. The formal V2 dataset covers SWM Pirates, Northside Wizards, Ipswich Basketball, Logan Basketball and Brisbane Basketball Inc.

For active development and conversation handoff, start with [Project Status](PROJECT-STATUS.md).

The combined snapshot checked on **2026-12-07** contains **51 clubs**, **28 clubs with confirmed and mapped training (54.9%)**, **51 confirmed Club–Venue relationships**, **43 training venue identities** and **43 map markers**. Use the [combined summary](public/data/v2/combined/summary.json) for current counts and limitations.

Search by club, venue or suburb. Club selection highlights mapped training locations, and shared locations group their linked clubs. Club details provide scoped official website, Facebook or Association profile links. Families can use those links to confirm arrangements for their team or age group. Training times and standalone registration links are outside the product scope. See [V2 Scope](docs/V2-SCOPE.md).

G-NAF is **Not Verified** because the snapshot has no usable real G-NAF match. Verified Queensland and other open location data support mapped property, campus and sports-complex points with source attribution and precision labels. See [Geocoding operations](data/v2/README.md#geocoding).

## Run locally

Use Node.js 22.12+ and the locked dependencies. The app reads the committed combined snapshot. Map background tiles require internet access.

```sh
npm ci
npm run dev -- --host 127.0.0.1
```

For data rebuilds and V2 Python test setup, see [Data Operations](data/v2/README.md). Select relevant checks from `npm run test:v2`, `npm run check`, `npm run lint` and `npm run build`. See [Workflow](.codex/WORKFLOW.md).

## Local Admin

Use Python 3.11+ and the existing npm scripts. The Admin server listens on IPv4 loopback.

| Command | Opens | Data |
| --- | --- | --- |
| `npm run admin:test` | http://127.0.0.1:8766 | Empty synthetic workspace, with built-in investigation fixtures |
| `npm run admin` | http://127.0.0.1:8765 | Local approval workspace seeded from the committed Combined snapshot |
| `npm run test:admin` | — | Offline checks including a temporary loopback HTTP server |

In Test Data, start a full investigation with an Association name, inspect the saved changes and any outstanding findings. Open **Map Preview** to check the resulting training markers. In either environment, use the record pages to save Owner Verified changes, including official links. **Manual Overrides** shows the private verification basis, protected fields, conflicts, and recoverable deletions. **Review Queue** shows unresolved evidence and validation issues.

Local Admin is a desktop tool. Test Data has its own reset and optional isolated slot, for example `npm run admin:test -- --test-slot Uat1`. For Real Data automation intake, snapshot recovery and the export boundary, see [Data Operations](data/v2/README.md#local-admin). For M2 verification and known gaps, see [M2 result](docs/M2-LOCAL-ADMIN-RESULT.md).

## History

The [SWM MVP result](docs/SWM-PIRATES-MVP-RESULT.md) documents the original pilot. The [QLD PLS integration result](docs/QLD-PLS-INTEGRATION-RESULT.md) records the open-address validation. These reports describe their tested versions. Historical V1 tasks are under [docs/tasks](docs/tasks/).
