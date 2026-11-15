# SWM Training Venue Discovery Coverage Improvement

Implemented on `basketball-v2`, baseline `de00418cf30cc8b6a28d5c3e4753c5c018c10806`. No commit, push or deploy. Discovery improvement is verified; the overall MVP remains Partial Pass because real G-NAF remains Not Verified.

## Implemented

Reusable bounded Collector/Source Registry discovers relevant HTML, PDFs, posters and attributable Facebook links. Depth 2 / 18 sources per club; seeds have priority, images capped at 5 per club / 3 per page. URL schemes, domains, redirects, cache identity, size/page limits and robots rules are checked. No login, private browser, cookies or access-control bypass. Failed Facebook sources do not block other sources. Numeric profile links need identity verification before they can support confirmed training.

Project-local PyMuPDF extracts text PDFs; optional macOS Vision OCR extracts image text. Generic document locations stay candidates: mixed skills/team/game content cannot confirm every venue. Actual visual inspection can confirm individual rows through private URL+raw-SHA256-bound reviews. Explicit activity dates precede current-term/season checks; the old 30-day publication cutoff is removed. Existing HTML training schedules are parsed from source text rather than the previous fixed six-venue result list.

Run after project-local dependency setup documented in README:

```sh
npm run pipeline:swm
npm run pipeline:swm -- --offline
npm run test:v2
```

## Actual source coverage

Registry counts include configured entry points plus automatically discovered links; they do not imply all requests succeeded. New means links not in the former SOURCES entries. H=HTML, F=Facebook, P=PDF, I=image.

| Club | Registry H/F/P/I | New links | Training result |
| --- | --- | ---: | --- |
| Algester Hawks | 7/1/0/0 | 7 | Auxiliary Yugumbir/Calamvale candidates; Facebook robots restriction prevents new verification |
| Cannons Southside | 2/0/0/0 | 1 | Undated Calamvale candidate; no attributable Facebook URL found in this crawl |
| River City Hornets | 4/0/6/0 | 8 | 3 confirmed: Hibiscus, Eagles, newly confirmed Nissan Arena |
| Rochedale Wildcats | 1/1/1/0 | 1 | No confirmed regular club venue; Facebook robots restriction and prospectus review remain |
| Runcorn Rockets | 9/1/0/1 | 9 | Original 6 regular training venues retained; Runcorn SHS marker unchanged |
| Sunnybank Hills Hurricanes | 5/1/0/0 | 5 | Sunnybank Hills SS retained and mapped |
| St. Philomena Seawolves | 1/1/10/2 | 13 | No confirmed club training; school-only eligibility retained; school Facebook is not a separate verified club page |
| Dunk Star | 15/1/0/2 | 16 | 2 newly confirmed: Wishart SS and Rochedale SHS, separated from skills sessions |

72 registry entries / 60 additional links. Successful unique source processing: **23 HTML, 14 text PDFs, 4 OCR images, 0 Facebook pages**. These include supporting and candidate sources, not 41 confirmed training sources. Two sources received actual row-level visual confirmation: one PDF and one poster. Unreadable/scanned documents retain source/status/review records.

Facebook: 6 discovered URLs, all `robots_disallowed`. Robots preflight was attempted; no Facebook page body was successfully retrieved. There is **no actual Login Wall evidence** in this run. Cannons and Hornets had no attributable Facebook link discovered; V1 links were not silently imported. Exact URLs/statuses remain in the private Source Registry.

## Regression evidence and comparison

- Hornets' currently linked training PDF is **2026-11-08**, newer than the requested 2026-11-01 example. Its Nissan Arena Tuesday Court 5 U16 Girls column was text-extracted and visually verified. The Nov 1 version was not separately fetched/verified. Source: https://www.rivercityhornets.com.au/upload_files/rivercityhornets_files_CONTENT_5_4_C942411_2026-11-08_3a7754.pdf
- Dunk Star official Term 4 page automatically led to its poster. Actual inspection confirmed row 601 Wishart Team Training / Club Teams and row 602 Rochedale Team Training / Club Teams; Athletic, Junior, Senior, Advanced and Personal sessions were not accepted as team training. Poster date range 7 October–7 December 2026 and school/address legend were checked. Source page: https://dunkstar.com.au/pages/2026-term4-training
- Algester's publicly known Yugumbir/Calamvale leads remain candidates. Its association-linked Facebook group was rediscovered but not read because of robots restrictions. No claim that Facebook lacks training information.
- Against baseline V2: confirmed clubs **3→4**, unique confirmed venues **8→10**, confirmed club–venue relationships **9→12**, mapped venues **2→2**. New relationships are Hornets–Nissan, Dunk Star–Wishart SS, Dunk Star–Rochedale SHS. Nissan already existed for Rockets, so it does not add a duplicate physical venue.
- V1 comparison is limited to available public/Owner-provided leads, not its private research corpus. Nissan and Dunk Star's two requested school leads were re-established from current sources; Algester's current relationships and remaining list-only clubs remain unresolved. The complete V1 venue universe cannot be independently reconciled from missing private inputs; no V1 backup was accessed.

## Verification and limits

Main: **28 Python + 6 Node tests Pass**, TypeScript / Lint / Build Pass, actual collection and offline rebuild Pass. Tests cover URL/redirect/cache guards, FB status and identity, explicit dates, mixed PDF activity, evidence preservation, hash-bound visual review, media processing, source budget starvation and public minimization.

Independent QA: **43/43** final real integrity/hash/evidence/privacy/coordinate/repeat checks Pass; two separate offline rebuilds preserve full entities/IDs and byte-identical GeoJSON/review. Both original marker IDs/coordinates remain unchanged. See `output/discovery/qa/final-report.md`. QA ran 26 Python tests; Main subsequently added and passed two further negative regression tests without further product changes.

Final review queue: 69 items. G-NAF: 0 real matches / Not Verified; 2 verified-source campus fallback points remain. No geocoding scope expansion. No new browser UAT was run for this data-only change; frontend data consistency, TypeScript and build were checked. Three known missing-private-input V1 test failures remain historical failures, not reported as a full-suite Pass.

Private visual reviews and raw media contain material unsuitable for publication (including poster photos/contact/payment details); they stay Git-ignored. Public exports contain only minimized product facts, source links/statuses and government campus attribution. Human visual reviews are required to reproduce the three new media-backed relationships; a fresh checkout without them keeps document extraction as candidates. Coverage limits, blocked sources, unmatched coordinates and generic extraction candidates remain explicit review items.

## 2026-11-15 Private repository finalisation

GitHub connector confirmed repository visibility Private; remote basketball-v2 baseline de00418 matched. Two minimal version-1 attestations covering three relationships are now versioned in data/v2/evidence/training-attestations.json. No original media, credentials or personal records are included. Full source bodies/cache remain ignored; public website exports are not expanded.

Actual fresh isolated-cache validation re-fetched SWM directory, official parents and both media sources, verified official linking/club identity and matched both raw SHA-256 values. All three relationships verified without local private visual files. An isolated data directory was used, not a separately checked-out Git tree. Offline pipeline also succeeded using the versioned default. Unknown/missing attestation versions, changed hashes, wrong parent/club, untrusted identity and candidate status reject confirmation; unavailable/mismatched source metadata enters Candidate review. Prior raw bytes are still necessary for a fully offline run, and changed online documents require new review.

Regression: 29 Python and 6 frontend tests pass; TypeScript/Lint/Build pass. The three known V1 private-input failures are not claimed fixed; real G-NAF remains Not Verified. Final totals: 8 discovered Clubs, 4 with confirmed training, 10 unique confirmed venues, 12 confirmed Club–Venue relationships, 2 unchanged campus markers. Source acquisition and manual visual review are distinct: versioning the attestation reproduces the prior inspection, not a claim of new automatic visual approval.
