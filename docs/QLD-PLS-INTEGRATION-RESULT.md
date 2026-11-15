# Queensland PLS Integration — Implementation Result

2026-11-15 (Australia/Brisbane). **Pass** for this approved local integration task. Baseline branch `basketball-v2`, HEAD `4ee323466b2ce130e6d3c22eb79c4bad0c28f0db`; clean at start. Implementation remains uncommitted. No V1 changes, accounts, paid services, large G-NAF downloads, push or deployment.

## Implementation

`scripts/v2/pls.py` is a reusable anonymous POST adapter using the exact allowlisted official ParseAddress endpoint:

`https://information.qld.gov.au/service/land/property/ValidationService/PLSplusPublic/rest/ParseAddress`

Content-Type application/json; body `{"ParseAddress":{"AddressString":"<verified full address>"}}` (commas removed). Requests use 18-second timeout, maximum three attempts for transient network/429/selected 5xx errors, exponential delay, minimum one second between request starts, 2 MB response cap; redirects rejected. No new dependencies.

Cache key binds exact endpoint, canonical request body and adapter version. Successful response envelopes include HTTP status, checked time and SHA-256; seven-day cache, offline rebuild, explicit refresh supported. Failed requests are recorded separately and never classified as address no-match. Existing good cache is not overwritten by failed refresh. Cache corruption/missing offline sources fail closed.

PLS runs only after existing G-NAF paths, for configured verified full addresses without an existing official coordinate URL. Original school/government coordinate paths remain unchanged. New reviewed configuration binds each address to its verified Lot/Plan; no venue-specific coordinates or names in adapter logic. Failures enter the existing per-venue Review Queue without blocking other records.

Acceptance requires separate number/name/type/suffix/locality/state/postcode agreement (normalised abbreviations), one complete candidate, physical Y, confidence 100, PC only, finite QLD point and expected Lot/Plan. QSCF independently confirms same complete address, PC, lotplan and address PID; a validated simple parcel ring must contain the point. Unknown CRS/type, ambiguity, subaddresses/ranges, conflicting identities or unsupported geometry stay unresolved.

## CRS and public provenance

No global datum is assumed for PLS. For each record, raw PLS coordinates must agree with the same address's QSCF point explicitly requested in EPSG:7844 within 1.1e-8 degrees. Containment is checked using the corresponding parcel in EPSG:7844. Map coordinates are then taken from the same QSCF address PID explicitly requested in EPSG:4326, not from an unlabelled PLS point or a client-side relabelling.

Public JSON/GeoJSON retain sourceType `queensland_pls`, source `Queensland PLS`, property precision, matched address, lotPlan, geocodeType, confidence, verification status, original collection time, licence/attribution, coordinate method and CRS provenance (original coordinates, compared datum, output datum, QSCF identity/query sources). Raw envelopes/pages and operational hashes remain in ignored private cache. Attribution credits State of Queensland / Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development, PLS/QSCF, CC BY 4.0 and adaptation for web display.

Official source/licence: https://www.data.qld.gov.au/dataset/property-location-service and https://creativecommons.org/licenses/by/4.0/ .

## Actual API results

This implementation made two PLS POST requests and six QSCF GET requests successfully (HTTP 200). Cache collection times: Eagles 2026-11-15T12:29:55Z onward; Nissan 12:29:59Z onward. Both PLS results were exact after abbreviation normalisation, ResultCount 1, PhysicalAddressIndicator Y, Confidence 100, TypeCode PC. Same-datum property containment verified, and independently recomputed by QA using winding angles.

Coordinates below are [longitude, latitude]. Map output is the explicit EPSG:4326 QSCF point; small numerical differences from raw PLS values are retained honestly.

| Venue | Lot/Plan | Raw PLS | Exported map coordinate |
| --- | --- | --- | --- |
| Eagles Sports Complex | 70SP250398 | [153.11431712, -27.54451534] | [153.1143171151774, -27.544515343748888] |
| Nissan Arena | 4SP272422 | [153.06178651, -27.55820328] | [153.06178650909837, -27.558203278570577] |

Eagles: 109 Weedon Street West, Mansfield QLD 4122; QSCF address PID 3080005. Nissan: 590 Mains Road, Nathan QLD 4111; PID 2632034. Both property identities were tied to the previously verified official venue/operator physical address. These are property points, not hall centres, entrances or surveyed courts. Nissan's approximately 24.61 ha parcel is especially broad.

## Coverage and preservation

| Metric | Final |
| --- | ---: |
| Affiliated clubs | 8 |
| Clubs with confirmed regular training | 4 |
| Confirmed training venues | 10 |
| Confirmed club–venue relationships | 12 |
| Mapped confirmed venues | **10/10** |
| Official school campus points | 7 |
| Government sports-property fallback | 1 |
| Queensland PLS property points | 2 |
| Real G-NAF matches | 0 — Not Verified |

All original eight coordinate/provenance objects, all venue IDs (15 total records including unconfirmed venues), clubs/eligibility, associations, training relationships and public training evidence preserved. Only two confirmed unmapped venues gained coordinates/provenance. Review Queue reduced from 62 to 59 by resolving coordinate review items; other discovery outcomes unchanged.

## Actual verification

- Live API + full SWM Pipeline: Pass, 10 mapped; initial sandbox DNS failures recorded separately and resolved by approved network execution. Existing discovery webpages reused valid cache; this is not a claim of full website refresh.
- Cached and offline full rebuilds: Pass, 10 mapped. GeoJSON byte-identical between final cached/offline runs; entity data stable. Pilot/summary operation fields (runAt, offline) naturally differ. Final public export is the successful offline rebuild.
- Refresh/cache identity/integrity, bounded retries, HTTP access failure separation and failure isolation: unit tested. Whole-source live `--refresh` was not run; no claim of that verification.
- `npm run test:v2`: Pass, 75 Python + 6 pilot Node tests. `node --experimental-strip-types --test tests/providerPopup.test.mjs`: Pass, 6 tests. Synthetic transport/error tests are not described as real API outcomes.
- `npm run check`, `npm run lint`, `npm run build`, `git diff --check`: Pass. Build retains existing >500 kB chunk warning.
- Independent QA (loaded qa role): Pass, 51 independent baseline/public/cache checks and independent spatial calculations; isolated offline Pipeline and 75 Python/12 frontend tests. Initial address-component boundary weakness was corrected and independently rechecked. See `output/pls-integration/qa/report.md` and hashes.
- Main browser smoke: Pass, actual Chromium at http://127.0.0.1:4173, 1440×1000 and 390×844. Twenty venue/viewport checks cover all ten list locate actions, marker clicks, correct source/property/campus labels, shared clubs, map focus, bounded Popup, Escape/focus return, search/clear, no horizontal overflow. Nissan explicitly says not a hall entrance. 0 console/page errors; three nonblocking OpenFreeMap style-filter warning types retained.
- Main inspected desktop Eagles and mobile Nissan screenshots, plus final fully loaded desktop capture. Screenshots: `output/playwright/pls-integration/1440-Eagles-final.png`, `390-Nissan.png` (and two other initial captures).
- Lifecycle: confirmed `Browser 'pls-integration' closed`; Main Vite session stopped with SIGINT exit 130. Initial sandbox GUI failure and later session rediscovery retained in tool history. No claim that all browser/system caches were erased.

## Limits and risks

PLS still does not declare CRS; future datum shifts/identity disagreement fail closed. QSCF availability is an additional dependency. Only reviewed simple full-numbered QLD addresses and expected property bindings are enabled; complex addresses, multi-address parcels or multiple rings require review rather than guessing. Confidence 100 is address agreement, not metre-level accuracy. No nationwide coverage, G-NAF accuracy, stress testing, or deployment was verified. Existing eight source timestamps/points intentionally retained.

## Changed files / evidence

New: `scripts/v2/pls.py`, `tests/v2/test_pls.py`, this report. Modified: `scripts/v2/geocoding.py`, `scripts/v2/run_pipeline.py`, `tests/v2/test_geocoding.py`, `data/v2/evidence/geocoding-verifications.json`, and four `public/data/v2/` exports (pilot.json, venues.geojson, summary.json, review.json). No frontend source or dependency changes.

Ignored evidence: `output/pls-integration/` holds baseline snapshots, live/cache/offline/final summaries, test/build logs, UAT/capture/close results and independent QA; raw API responses are under `data/v2/private/cache/pls/`. Final tested hashes are in `output/pls-integration/final-tested-hashes.json`. Git remains on expected HEAD with these local modifications/new files; no commit/push/deploy. Stop pending Owner acceptance.
