# Basketball V2 — Multi-Association Data Integration

## Approved scope and baseline

Owner authorised integration of the completed SWM Pirates and Northside Wizards pilots only, offline static generation and local UI/independent QA/browser UAT. No new Association research, speculative Nudgee geocoding, timetable, commit, push, merge, deployment or external publication.

Baseline verified before edits: clean `basketball-v2`, HEAD `750b96153ca1875122c8efc8db721536070ed4d1`. Existing SWM public-file hashes and Git refs recorded in ignored `output/multi-association/baseline.json`. Current `docs/V2-SCOPE.md` governs evidence policy: an explicit undated official recurring-training source is acceptable; it does not independently verify the current season. Existing SWM acquisition season gates remain a documented inherited limitation; this task consumes its validated static snapshot without changing its evidence or bytes.

## Implementation Result

**Overall: Pass — ready for Owner acceptance.** Implementation, automated checks, independent data/code QA and required desktop/mobile browser UAT pass. The initial browser permission blocker was resolved in an Owner-requested, runtime-approved retry; unsuccessful attempt history is retained. This result does not claim production publication or complete Association coverage.

Frontend consumes `public/data/v2/combined/pilot.json`. Association options come from the data; selection combines with Club/venue/suburb search. Filtering preserves the map viewport; reset fits all mapped locations. Within the selected Association, shared-location popups retain associated Clubs during Club-name searches. Co-located approximate points retain separate venue identities and per-venue relationship ownership. Club cards include Association, official enquiry/affiliation links, training/address/coordinate sources, eligibility restrictions, approximate precision and distinct not-investigated/unresolved states. Nudgee is list-only, and historical training never becomes an active Marker. No schedule feature is introduced.

## Inputs, identity and output architecture

- SWM input is the unchanged committed `public/data/v2/pilot.json`, SHA-256 pinned in `data/v2/inputs/associations.json`.
- Northside input is `data/v2/inputs/northside-wizards.json`, the approved minimized public projection. The Developer and Independent QA each regenerated the real pilot offline using captured source responses at evaluation date 2026-11-16. All four original public artifacts were byte-identical to the Developer rebuild. `northside-provenance.json` records baseline commit, input version, implementation fingerprints and snapshot hash. Private responses are needed only for re-acquisition/revalidation, not ordinary integration or website builds.
- `scripts/v2/combine.py` uses explicit input configuration, checksum/schema/Association/provenance validation and conservative identity handling. Duplicate IDs, broken references, duplicated relationships, invalid coordinate provenance and unexpected public fields fail closed. Similar names/addresses produce a review lead; equal coordinates alone do not merge entities. Reviewed exact physical matches require explicit evidence and retain alias identity/provenance. No real cross-Association matches were made.
- Complete outputs are validated in a staging directory before directory replacement; a failed replacement restores the previous snapshot. Unexpected existing contents and input/output overlap are rejected. A process crash between directory renames may leave a `.previous` recovery directory; subsequent generation fails closed for manual recovery, rather than silently serving a partial or outdated snapshot. This is a small local generator, not a publication transaction service.
- New outputs only: `public/data/v2/combined/{pilot.json,venues.geojson,review.json,summary.json}`. Input facts and official sources remain intact. Third inputs follow the documented snapshot/config convention; the UI enumerates actual Association records.

## Counts and limitations

| Metric | SWM | Northside | Combined |
| --- | ---: | ---: | ---: |
| Associations | 1 | 1 | 2 |
| Clubs | 8 | 8 | 16 |
| Accepted regular-training relationships | 12 | 5 | 17 |
| Accepted training venue identities | 10 | 5 | 15 |
| Mapped accepted venue entities | 10 | 4 | 14 |
| Displayed coordinate-group markers | 10 | 4 | 14 |

Combined inputs also retain candidate/historical records: 21 venue records/entities, 33 total relationship records, 67 review items, 1 historical Northside Petrie relationship. These are record/identity counts, not a claim that approximate coordinates prove every physical hall is distinct. No current real cross-Association identity conflict was detected. Co-located distinct entities can reduce marker count without reducing venue count; synthetic safety tests cover this distinction.

Northside retains 5 not-investigated Clubs and Nudgee's accepted relationship with unresolved address/coordinates. Training relationships are supported by the original official pages and checked dates; none is manufactured to meet counts. No new acquisition or geocoding was required. Real G-NAF matching remains Not Verified. Existing government CC BY 4.0 attribution and campus/property precision remain in static data, the UI and popups.

## Files changed

Data: `scripts/v2/combine.py`, `tests/v2/test_combined.py`, `data/v2/inputs/`, new combined exports and `data/v2/README.md`. UI: `src/App.tsx`, `src/ClubMap.tsx`, `src/pilot.ts`, `src/config.ts`, `src/styles.css`; model tests: `tests/pilot.test.mjs`; command: `package.json`; delivery record: this document. Existing acquisition/discovery/geocoding implementations, SWM public files, V1 data/screens and scope/instruction files are unchanged.

## Commands

```sh
npm run data:combined
npm run test:v2
npm run check
npm run lint
npm run build
git diff --check
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Ordinary frontend builds consume checked-in static data and make no acquisition requests. The deterministic generator uses Python standard library only. See `data/v2/README.md` for approved input provenance, snapshot rebuilding and adding a future validated Association through configuration. A future input still requires separate Owner scope authorisation.

## Validation and handoff

| Verification | Actual result / evidence |
| --- | --- |
| Northside original/rebuild integrity | Pass: all four files byte-identical, `output/multi-association/input-validation.json` |
| Two deterministic generator rebuilds | Pass: four hashes identical, `output/multi-association/generator-verification.json` |
| Versionable-only offline generation | Pass: isolated-input test and independent QA rebuild, no original private cache required |
| `npm run test:v2` | Pass: 100 Python tests (11 new integration tests), 8 Node model tests |
| `npm run check`, `npm run lint`, `npm run build`, `git diff --check` | Pass: all exit 0, logs and tested fingerprints in `output/multi-association/final-checks.json` |
| Independent QA | Pass (loaded YSF-QA-1): own Northside rebuild, two isolated versionable-only builds, 19 fault/identity checks, privacy/source/precision/preservation checks; `output/multi-association/qa/REPORT.md`, `result.json` |
| Desktop/mobile UAT and browser lifecycle | Pass (loaded YSF-UAT-1): 109 actual checks, 8 screenshots generated and viewed, named test-session close exit 0. `output/multi-association/uat/REPORT.md`, `result.json`, `retry2/checks.json`, `retry3/checks.json`, `retry3/close.log` |
| SWM public bytes / Git refs / V1 preservation | Pass: four hashes unchanged, branch/HEAD and product branch/remote/tag refs unchanged, no V1 implementation/data changes; `output/multi-association/preservation.json` |

Public-data minimisation: snapshot and combined projection exclude source bodies, private operational manifests, personal contacts, children/player details and training timetables. Official source URLs, checked dates, coordinate attribution/licences and evidence classifications are retained. Existing directory pages support enquiry fallback where a separate Club website is absent; source links are preserved, not a claim that every external page is currently live. No external link navigation or live source crawl was needed for this task.

Evidence remains ignored/project-local. Full inherited V1 private-input suite was not executed or claimed; real G-NAF matching, Nudgee coordinates and publication remain Not Verified/outside this integration task. No next Association investigation started.

### Browser retry, actual UAT and lifecycle

Initial sandboxed Chrome launch failed on Crashpad permissions; the first escalated attempt awaited approval and was interrupted. The Owner subsequently requested a retry. The runtime-approved standalone open succeeded but its daemon did not persist between tool calls. These unsuccessful attempts are retained in `output/multi-association/uat/initial-REPORT.md`, `initial-result.json` and `retry/initial-handoff.json`.

Using the same tool, isolated `multi-association-uat` session and authorised target `http://127.0.0.1:5173/`, UAT completed open → snapshot → tests → close in a single bounded parent process. No alternative tool, permission bypass or product change was used. One initial actual test stopped when expanded built-in MapLibre attribution overlaid a mobile marker; normal Toggle attribution collapse restored access. This ordinary interaction was included in the successful rerun; no force-click was used.

Independent YSF-UAT-1 reports **Pass**: 73 core checks at desktop 1440×1000 and mobile 390×844, plus 36 supplementary checks. Verified real 16/14 combined directory/map; Northside 8/4 and SWM 8/10; Club/venue/suburb searches and Association composition; camera/reset; both directions of list/map selection; Nudgee unresolved/no marker; not-investigated state; historical Petrie exclusion; source/precision/attribution links; no horizontal overflow; real shared Hibiscus ownership/evidence; all 16 enquiry links; Enter/Space/Escape focus; mobile popup scrolling to final evidence links. No error-level console or page runtime errors occurred. Basemap road-shield null-filter warnings were observed and recorded without being concealed.

Eight final/supplementary screenshots were generated and opened for visual review under `output/playwright/multi-association/`:

- `final-1440-all.png`, `final-390-all.png` — combined desktop/mobile directory.
- `final-{1440,390}-{northside,swm}-popup.png` — both Association popup/precision layouts.
- `supplement-{1440,390}-shared-popup.png` — shared Clubs and scrolled mobile source links.

Actual lifecycle logs: `output/multi-association/uat/retry2/lifecycle.json` (all exit 0, 11.97s) and `retry3/lifecycle.json` (all exit 0, 5.13s). Both close logs return `Browser 'multi-association-uat' closed`; Main independently verified target/session ownership and actual close returns. Named test-session closure is **Pass**; no claim is made that every Chrome diagnostic/cache file was removed. No personal or unrelated session was closed. Main stopped its own retry Vite session 34925 with Ctrl-C, actual exit 130, recorded in `output/multi-association/server-close.json`.

UAT used test-only dev-response instrumentation to inspect the actual map camera without editing repository sources or replacing data. External source hrefs were inspected without remote navigation. Existing evidence, code/data QA and browser outcomes are separate checks; none substitutes for another.

### Final working tree and handoff

Branch/HEAD remain `basketball-v2` / `750b96153ca1875122c8efc8db721536070ed4d1`; 8 modified tracked files and 5 new untracked path groups (3 input files, 4 combined exports, generator, generator test, this document). Exact `git status --short` and unchanged SWM hashes/product refs are recorded in `output/multi-association/preservation.json`. App-managed `refs/codex/turn-diffs` changed between user turns; these were recorded separately and not modified by our commands. Product branch/remote/tag refs are unchanged. Nothing was committed, pushed, merged, deployed or externally published. All required integration acceptance dimensions now pass. Existing Nudgee/G-NAF/coverage limitations remain explicitly preserved. Stop here for Owner acceptance; no new task or publication starts automatically.
