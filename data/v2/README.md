# SWM pilot inputs and exports

`private/cache/` contains bounded raw HTTP responses and failed-source metadata,
keyed by URL SHA-256. It is ignored by Git and is not a frontend asset. Successful
and failed requests expire after seven days; `--refresh` bypasses that cache.
`--offline` reuses original collection times and performs no HTTP requests.
Explicit activity dates and current term/season govern confirmation; publication age over 30 days alone does not make a current schedule historical. Refresh before relying on changed arrangements.

The frontend reads `public/data/v2/combined/pilot.json`. The committed SWM
projection at `public/data/v2/pilot.json` is a pinned input. New acquisition
runs default to `data/v2/private/acquisition/<association>/`, where they write
their local projections. No raw pages, team lists, children's names, or source
datasets are exported. Publication requires separate authorization.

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

## Isolated Northside Wizards portability pilot

The approved pilot parses the official junior directory and investigates only
Aspley Devils, Chermside Redbacks and Petrie Pythons. Northside requires an
explicit isolated output; the default SWM public directory is rejected.

```sh
.venv/bin/python scripts/v2/run_pipeline.py \
  --association northside-wizards --offline --evaluation-date 2026-11-16 \
  --cache data/v2/private/northside-pilot/cache \
  --output output/northside-pilot/rebuild
```

Run without `--offline` to acquire absent sources using the existing Collector;
`--refresh` rechecks captured inputs through the same robots/domain guards.
Network access remains subject to the current task authorization and sandbox
approval. Do not substitute search/indexed results for failed collection.
Raw captured inputs remain ignored/private. Rebuilds need those captured inputs;
versioned `evidence/northside-geocoding-verifications.json` contains reviewed
address/identity facts and hashes, never embedded coordinates. Changed address or
coordinate source hashes fail closed into review. Evaluation dates assess explicit
historical evidence internally; no training timetable is exported.

Shared components: Collector/cache/robots, source/evidence model, ID hashing,
validation, minimized public projection, offline G-NAF and government campus
resolver. The small `northside.py` adapter isolates body content and Club URL
subtrees; it does not traverse global menus. Five non-sampled clubs stay visible
as `not_investigated`. The directory ledger separately preserves excluded league
entries. Club IDs include the Association and official subtree; verified venue
IDs include the reviewed physical address, not coordinates. Unknown locations
retain provisional identities and never create markers. Public Club information
links support enquiries about actual arrangements.

The four output files retain the existing per-file temporary/replace write
approach; a process crash between replacements is not a transactional snapshot.
The private run envelope records source hashes, original collection times,
implementation/input versions, full evidence decisions and failures. Public
projections exclude raw bodies, personal contacts, internal excerpts and times.
The default SWM adapter/exports and its historical season-promotion behavior are
unchanged by this bounded pilot.

## Offline multi-Association integration

The frontend consumes `public/data/v2/combined/pilot.json`. Existing SWM exports
in `public/data/v2/` remain unchanged. Rebuild with:

```sh
python3 scripts/v2/combine.py
npm run data:combined
npm run test:v2
npm run dev -- --host 127.0.0.1
```

`inputs/associations-v2.json` explicitly enumerates the four approved single-Association
public projections, SHA-256 checksums, expected Association IDs, pipeline versions,
checked dates and baseline commits. SWM uses its committed public projection;
`inputs/northside-wizards.json` preserves the approved Northside public projection.
It was regenerated offline using the versioned adapter and reviewed address facts
at evaluation date 2026-11-16, then all four artifacts were byte-compared with the
original validated pilot. `inputs/northside-provenance.json` records snapshot,
implementation and source-input identities; its checksum is also pinned in the
configuration. This provenance ledger is input review metadata, not a website
asset. It contains no raw source bodies, personal contacts or schedules.

The second manifest preserves the original three input rows and adds the
Owner-approved Logan snapshot and checksummed provenance. The legacy
`inputs/associations.json` and its original SHA-256 remain approved for a
reproducible rollback. To reconstruct the earlier version for comparison, use
`python3 scripts/v2/combine.py --config data/v2/inputs/associations.json --output output/legacy-preview`.

Ordinary integration and frontend builds need no private source cache, G-NAF,
network request or collection dependency. Python's standard library is sufficient
for integration. The reviewed manifest's SHA-256 is fixed in the combiner, so
a changed checksum, pipeline version, or `venueMatches` cannot authorize a new
input. For a byte check, rebuild to a project-local isolated directory with
`--output`. The original three approved snapshots retain their evidence formats
and checked dates.

### Offline shadow Claim Gate

Run the gate from the project root:

```sh
python3 -B scripts/v2/claim_gate.py --claims PATH --evidence PATH --evaluation-date YYYY-MM-DD
```

It assesses new ordinary-training candidates against a separately curated
evidence manifest and the referenced local source bytes. Use an explicit
evaluation date when repeating a batch. The default prints the shadow decisions
without writing a ledger. Add `--write-ledger` to reuse and persist decision
records in `data/v2/private/claim-gate/`. All three results are private workflow
states. Even `would_accept` does not update an input snapshot, the combined
exports, or the map.

Keep the evidence manifest under independent operator control. Record affiliation,
junior eligibility and the Club–Venue training relationship separately. A single
official source can support each where the corresponding context does. Source
hashes and spans make the evidence reviewable. They cannot establish the meaning
of any arbitrary excerpt on their own. Unknown junior eligibility stays in review
for a new training claim. Address and coordinate verification stay in their
separate workflow.

Preserve each reviewed Evidence Manifest and the exact source versions it
references in controlled storage. The Decision Ledger records fingerprints such
as `evidenceVersion` and the associated decision. Reconstructing historical
evidence requires the retained manifest and source bytes. P4 will address source
versioning and historical traceability.

The [Semantic Shadow Pipeline](../../docs/V2-SEMANTIC-SHADOW.md) can prepare
source-bound candidates for the Claim Gate using the direct DeepSeek client.

The generator validates input schemas, IDs, references, classification and
coordinate attribution before generating a complete deterministic four-file
snapshot. All files are encoded and reread in a project-local staging directory
before the output directory is replaced. An ordinary replacement error restores
the prior directory. A process/system crash between directory renames can leave
`combined.previous`: integration then stops for review rather than silently
falling back. Recover the reviewed previous directory before retrying. This is a
bounded local generation mechanism, not an external publication service. Output
paths containing unrelated files or symlinks are rejected.

Club identities are never name-merged. Venue names and equal approximate
coordinates never establish shared physical identity. Potential cross-Association
same-name/address identities remain separate with a review item. Explicit
`venueMatches` may name `canonicalVenueId`, `aliasVenueId`, `sourceUrl` and
`checkedAt`; matching requires agreeing physical names/addresses, independently
sourced addresses and identical coordinate provenance. Ambiguous/conflicting
matches and chained aliases fail closed. The summary retains both full original
allowlisted venue records for every approved match so no alias evidence is lost.
No real cross-Association match was required for these two inputs.

Counts distinguish all source venue records (including candidate/historical
records), retained venue entities, accepted regular-training venue identities,
mapped venue entities, and coordinate-grouped map markers. These are record and
identity counts, not a claim that all candidate records are proven physically
distinct. Current totals are 21 venue records/entities, 15 accepted training venue
identities, 14 mapped entities and 14 displayed coordinate groups. Seventeen
accepted relationships remain supported; historical Petrie is excluded from
active mapping, and accepted Nudgee remains list-visible without coordinates.

After separate Owner authorization, a future validated Association can be added
by placing its minimized current-schema projection under `inputs/` and appending
its reviewed identity/provenance/checksum entry to `associations.json`. Preserve
stable entity IDs, source URLs, checked dates, eligibility/investigation status,
and full coordinate attribution. Run generation and QA before accepting it.
No merge-algorithm or React change is needed. This task does not authorize a
third Association's investigation or ingestion, publication or deployment.

## Ipswich third-Association validation

The separately authorised Ipswich adapter reads actual visible directory cards
and detailed Club bodies. Hidden GoDaddy layout labels and arbitrary image links
are excluded. Card anchors are not trusted as Club identity: mismatches are
reviewed against the unique body identity and actual text. Easts/Tigers remains
an official-page naming mismatch, without claiming a legal alias. Ipswich Grammar
School is students-only. Three directory-listed Clubs lack explicit junior
eligibility in the approved body and remain searchable with unresolved eligibility;
their training fields are candidates, never active markers.

An explicit `TRAINING VENUE` field within this ordinary Club directory supports
a single-official-source relationship, subject to historical/discontinued/activity
conflict guards. This does not independently confirm the current season.
Brothers and Brumbies physical identity/address reviews bind their full card
school names to the abbreviated narrative names and official school contact
pages. Government centre-code/name-bound points carry campus precision and
licence attribution. Other supported training relationships remain list-only
until their physical addresses and coordinates are reviewed. No timetable fields
are collected or exported.

```sh
.venv/bin/python scripts/v2/run_pipeline.py --association ipswich-basketball \
  --offline --evaluation-date 2026-11-16 \
  --cache data/v2/private/ipswich-scalability/cache \
  --output output/ipswich-scalability/rebuild
npm run data:combined
npm run test:v2
```

The acquisition rebuild needs private captured responses; the ordinary combined
rebuild needs only versioned approved inputs. Ipswich acquisition rejects public
output paths. `inputs/ipswich-basketball.json` and its checksum-bound provenance
follow the existing Northside snapshot convention. Existing SWM/Northside input
bytes and the shared combiner/UI remain unchanged. This is bounded directory
coverage, not complete junior eligibility or training/geocoding investigation of
all Ipswich Clubs. Club-specific Swifts external discovery remained unverified
when a source batch approval was interrupted; its actual Association training
field is independent evidence. Further expansion/publication requires separate
authorisation. See the Ipswich task report for actual counts and verification.
