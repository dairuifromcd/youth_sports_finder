# SWM pilot inputs and exports

`private/cache/` contains bounded raw HTTP responses and failed-source metadata,
keyed by URL SHA-256. It is ignored by Git and is not a frontend asset. Successful
and failed requests expire after seven days; `--refresh` bypasses that cache.
`--offline` reuses original collection times and performs no HTTP requests.
Explicit activity dates and current term/season govern confirmation; publication age over 30 days alone does not make a current schedule historical. Refresh before relying on changed arrangements.

The frontend reads only `public/data/v2/pilot.json`; `venues.geojson`,
`review.json`, and `summary.json` are derived alongside it. No raw pages, team
lists, children’s names, or source datasets are exported. Static exports are for
local review; this task does not authorize publication.

The adapter parses the Association’s actual affiliated-club section. The eight
expected names are only a coverage comparison. Reviewed discovery URLs and
school-name aliases are adapter configuration, not manufactured club records.
Unrecognised clubs remain visible and enter review. Competition-only lists,
undated auxiliary sources, mixed training/game venues, and historical terms do
not become confirmed weekly training.

G-NAF is an optional, offline exact-address input. Use an appropriately licensed
project-local CSV with columns:

```text
address,suburb,state,postcode,longitude,latitude,gnaf_pid,source_url,release
```

`address` is the street portion; the matcher joins it with suburb, state and
postcode. `--gnaf-csv data/v2/private/your-extract.csv --gnaf-index
data/v2/private/gnaf.sqlite` builds a local SQLite index. Supply only the index
on later runs. Conflicting point candidates remain ambiguous; school aliases
require physical-address corroboration before either G-NAF or campus fallback.
No dataset is downloaded by the adapter. Unit-test coordinates are synthetic
and never establish real G-NAF verification.

Government campus fallback uses Queensland Department of Education school
locations, with explicit centre-code/name binding and official school physical
address checks. Attribution and CC BY 4.0 information are retained in the
export. These locations are campus points, not hall entrances; the publisher
has not independently verified their positional accuracy.

## Verified multi-source geocoding

`scripts/v2/geocoding.py` resolves only confirmed regular-training venues, using
`evidence/geocoding-verifications.json`. These records contain reviewed identity,
address corrections, source URLs/hashes, centre codes and feature selectors; they
contain no coordinate literals. Raw names/addresses and each transformation remain
in the private run export. Training discovery and its attestations are unchanged.

Priority is verified physical address → exact offline G-NAF → official school
campus point or official sports point → verified open geospatial property fallback.
An ambiguous G-NAF result blocks fallback. An official unnumbered school street
address skips G-NAF (`incomplete_address`) and can only use campus fallback.
Unknown raw addresses, unexpected house numbers, changed address/supporting-source
hashes, wrong school centre/name, ambiguous features or unavailable sources degrade
to review; old coordinates are never copied forward.

School records explicitly choose the primary or secondary government layer.
Stretton uses primary layer 4 / centre 5554 / Gowan P–6, rather than the separate
Illaweena secondary location. Address correction exceptions are exact reviewed
values, not general permission to override club addresses.

Hibiscus uses Recreation areas — Queensland PFI `111008000014840`, the full
Sporting Complex polygon, not the separate pool feature. The reusable polygon
adapter requires one exact-identity WGS84 simple closed exterior ring, rejects
holes/self-intersections/degenerate geometry and requires its area centroid to
lie inside the ring. This is a derived **property** point, not a surveyed stadium,
court or entrance. `featureId` and `coordinateMethod` preserve that distinction.
The government dataset's CC BY 4.0 licence, requested attribution, revision and
geometry dates are retained. No Google map coordinates or OSM data are used.

Eagles and Nissan currently have verified official addresses but no accepted
coordinate source. They remain in the club list and private review queue; having
an address does not produce a marker.

```sh
npm run pipeline:swm
npm run pipeline:swm -- --offline
npm run pipeline:swm -- --refresh
npm run test:v2
```

The normal command reuses the seven-day bounded source cache; offline rebuilds
use original source collection times and make no requests. `--refresh` re-fetches
sources and can invalidate reviewed address hashes (even a changed page layout
requires re-review). Inspect changed official identity/address evidence before
updating a verification record; never auto-approve a changed hash. A fresh checkout
needs online source acquisition before it can rebuild offline. No G-NAF data is
bundled or automatically downloaded. Real G-NAF remains Not Verified.

## Public repository export review

The commit/push review introduced an allowlisted public projection. Full evidence,
raw address transformations, source attempts, contacts, error details and input
hash manifests are saved only in ignored `private/runs/output-*/pilot.json`.
Public evidence contains source/date/status metadata; public review reasons are
short neutral categories. Public summaries omit operational manifests/errors.
Standalone GeoJSON also retains the government attribution and precision notice.
Source club/association pages do not grant a blanket open-content licence: only
independently expressed organization/venue facts and source links are exported,
not HTML, prose, photographs, logos, schedules or team/player lists. Government
school point data is reused under its stated CC BY 4.0 licence with attribution.

Source discovery uses `scripts/v2/discovery.py`, depth 2 and at most 18 registry entries per club. All seed sources are reserved before child links; relevant HTML/PDF and Facebook precede posters, with at most 5 images per club and 3 per page. Registry includes unreadable sources and their precise failure statuses. `private/visual-reviews.json` binds actual visual inspection to source URL and raw SHA-256; changed bytes invalidate that approval. Generic PDF/OCR venue extraction remains candidate-only; source identity and row-specific visual evidence are required for new media confirmations. Full media and OCR stay private.

Private repository policy: minimal internal attestations are versioned under evidence/. The pipeline defaults to those records, not private/visual-reviews.json. Source URL, SHA-256, trusted parent, club identity, version and verification status must agree. Private Git metadata is not website data: public/data/v2 retains its existing minimization, and raw images/PDFs/caches/indices remain ignored.
