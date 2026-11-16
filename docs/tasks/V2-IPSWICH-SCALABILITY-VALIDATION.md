# Youth Sports Finder V2 — Ipswich Third Association Scalability Validation

## Authorisation and baseline

Owner authorised bounded third-Association implementation and validation, not publication, on 2026-11-16 (Australia/Brisbane). Current V2 Scope is authoritative. No training timetable, fourth Association, React change, commit, push, merge or deployment is authorised.

Before implementation Main verified clean `basketball-v2` at expected HEAD `87c8ca2c830a6e0d6809079de1bf8a10c8c801d5`. Baseline recorded in ignored `output/ipswich-scalability/baseline.json`: 2 Associations, 16 Clubs, 17 accepted regular-training relationships, 15 accepted Venue identities and 14 mapped entities. Hashes include all original SWM public exports, Northside snapshot/provenance, input configuration and four combined files; Git refs were recorded.

Read current AGENTS, V2 Scope, workflow, data README, previous Northside and integration reports; inspected Collector, geocoding, PLS, adapter, dispatch, combiner, frontend model and tests. Historical Northside-only approval statements are superseded only for this explicitly authorised Ipswich task; historical evidence is not silently promoted.

## Actual source access

Initial sandboxed existing Collector request returned `robots_unavailable` (exit 2). The same existing Collector was retried with runtime approval and `refresh=True`, including its robots/domain/rate guards. Actual directory response succeeded: HTML `read`, unchanged final URL `https://ipswichbasketball.com.au/our-clubs`, checked `2026-11-16T06:41:26+00:00`, raw SHA-256 `4eee42a7c91d3b61455daa1fbe06a279a86070204e1d239e7de5925231d84278`. Metadata: ignored `output/ipswich-scalability/source-access.json`; source body: ignored project-local Collector cache. No search snippets supplied ingestion facts.

Government GIS acquisition returned one exact centre-code feature each for Bremer (2050, secondary layer 5, Bremer SHS) and Woodcrest (0456, secondary layer 5, Woodcrest State College), requested in EPSG:4326; data currency is 22/07/2026. Coordinate literals are obtained from those features, not supplied by the adapter. The publisher warns that positional accuracy has not been independently verified.

Both supplied school-directory URLs were rejected by the existing redirect-domain guard after redirecting to `https://prod-wcislegacy-app.azurewebsites.net/Error/NotFound`. We did not follow or whitelist that error target. The official Bremer contact page instead explicitly supplies physical address 133–153 Warwick Road, Ipswich QLD 4305. Woodcrest's `/our-school/contact-us` returned actual 404; its homepage links `/our-college/contact-us`, which successfully supplies Woodcrest State College, 38 Nev Smith Drive, Springfield QLD 4300. These are separate address-source checks, not proof of training or precise hall locations. Exact hashes and collection dates remain in private manifests and reviewed evidence records. Physical sites reviewed: two; no G-NAF download, paid API or PLS query was needed.

Independent QA reconstructed the original two-Association outputs from original HEAD inputs before integration; all four hashes match baseline (`output/ipswich-scalability/qa/preservation.json`). This establishes a preservation comparator separate from new data correctness.

## Implementation Result

**Overall: Partial — implementation, data QA, offline integration and the Owner-requested browser retry pass; marginal-cost scalability remains Partial Pass.** This is a completed bounded implementation with explicit verification limits, ready for Owner review, not an Overall Pass claim. The following coverage is measured from the actual generated snapshot, not a planned target.

## Directory identity and training ledger

Eight visible directory cards and eight detailed Club sections were accounted for; sixteen hidden layout labels were excluded. Card targets and decorative image links are demonstrably miswired. Club body identity is reconciled by explicit names/content rather than card order or first link. Easts→Tigers is a reviewed official page mismatch, not a claim that two legal entities were independently proven identical. Ripley Valley/Thunder is the same attributable page entity. Brumbies and IGS wrong anchors are recorded as review cases. Uncertain contact links fall back to the official Association directory.

| Directory entity | Eligibility | Training decision from the same official directory |
| --- | --- | --- |
| Brothers Basketball Club | Explicit junior evidence | Bremer State High School accepted; mapped campus |
| Swifts Comets Basketball Club | Explicit junior evidence | JBS Arena (IBA) accepted from actual TRAINING VENUE card; address/coordinates unresolved |
| Springfield Brumbies Basketball Club | Explicit junior evidence | Woodcrest State College accepted; mapped campus; Booval games excluded from this Club's training |
| Ripley Valley Thunder Basketball Club | Junior eligibility unresolved | Ripley Valley State Secondary College candidate only |
| Easts Basketball | Explicit junior evidence; Tigers-heading mismatch retained | Bundamba State Secondary College accepted from directory field; location unresolved; no additional deep investigation |
| Mount Crosby Basketball Club | Junior eligibility unresolved | Mt Crosby State School and JBS Arena candidates only |
| Ipswich Grammar School | Junior pathway; IGS students only | No training venue promoted; not investigated beyond directory |
| Central Bulldogs | Junior eligibility unresolved | Springfield Central YMCA candidate only |

Eight searchable records are not eight independently verified junior community Clubs: five have explicit junior evidence, including one restricted school participant; three retain eligibility uncertainty. There are no non-Club exclusions in this actual page, and no unresolved extra Club identity was invented from duplicate labels. Five Clubs received no investigation beyond the already processed directory. Training fields for those Clubs do not imply a deep investigation was performed.

### Coverage denominators

| Measure | Actual |
| --- | ---: |
| Visible directory entries accounted for | 8/8 |
| Explicit junior eligible entities | 5/8, including 1 school-only |
| Eligibility unresolved | 3/8 |
| Selected Club bodies reviewed for detailed training | 3/3 |
| Selected Clubs with accepted training | 3/3 |
| All directory entities with accepted training | 4/8 |
| Accepted Club–Venue relationships | 4 |
| Distinct accepted Venue identities | 4 |
| Mapped accepted Venues | 2/4 |
| Candidate relationships | 4 |
| Historical relationships found in Ipswich | 0 |
| Accepted relationships with unresolved location | 2/4 |
| Review Queue items | 17 |

The source has no independently confirmed activity season. An undated explicit Association training-venue field qualifies under current Scope; collection time does not assert current-season confirmation. Existing historical/candidate classifications remain distinct. JBS can be a training venue for Swifts while being a competition venue for Brumbies; venue activity is Club-specific.

## Combined integration and reproducibility

| Metric | Original two | Three Associations |
| --- | ---: | ---: |
| Associations | 2 | 3 |
| Searchable Club records | 16 | 24 |
| Accepted regular-training relationships | 17 | 21 |
| Accepted Venue identities | 15 | 19 |
| Mapped Venue entities / marker groups | 14 / 14 | 16 / 16 |
| All relationship records | 33 | 41 |
| All Venue records/entities | 21 | 28 |
| Review Queue items | 67 | 84 |

Ipswich uses a minimized versioned snapshot and provenance checksum, appended to the existing Association input configuration. The combiner and React source remain unchanged. Similar names/coordinates never trigger automatic cross-Association merges. Northside and SWM original inputs and evidence are preserved. Ordinary combined generation uses versioned inputs only; acquisition remains a separate operation requiring private captured sources or approved live access.


## Verification and independent review

Main executed `npm run data:combined`, `npm run test:v2`, `npm run check`, `npm run lint`, `npm run build`, and `git diff --check`; all exit 0 at the integration gate. Logs and actual command timings are under `output/ipswich-scalability/final-*` and `final-checks.json`. Final targeted rechecks after the last parser repair are recorded separately. Existing combined tests retain an explicit original-two-input regression, with an additional three-input assertion rather than replacing all historical expectations.

Loaded Independent QA **YSF-QA-1** independently checked actual directory structure, source-to-Club attribution, eligibility, two physical addresses, two unique government school features, privacy and previous-data preservation. It also ran independent faults and versioned-input-only generation. Two clean staged builds contain only `combine.py`, approved snapshot/config/provenance files and the original SWM public input: both runs exit 0, all four output hashes agree with each other and the current integrated output (`qa/clean-rebuild.json`). No private source cache is present. The current snapshot independently replays from captured acquisition inputs byte-identically.

Three bounded repair rounds: (1) classify actual card/body context instead of synthetic weekly text, pass an actual evaluation date and isolate Collector failures per venue; (2) preserve historical statuses and truthful candidate-review reasons; (3) remove nested navigation/footer/aside/script/style content from attributable Club text, with regression tests. No acceptance standard was lowered. Final QA verdict and browser result are recorded below only after completion.

## Automation and marginal cost

| Step | Actual mode and interventions |
| --- | --- |
| Collector, cache, domain/robots and rate guards | Automatic existing infrastructure; assisted review of blocked redirects/404 and official replacement contact path |
| Directory extraction/identity | Automatic adapter extraction; 8 agent-assisted entity identity reviews, including 3 explicit heading/anchor mismatch cases |
| Eligibility/training | Automatic field/body classification; 8 agent-assisted source-labelled Club–Venue assertion reviews; unresolved junior evidence remains candidate |
| Physical address | 2 agent-assisted reviews; school physical addresses distinguished from PO Boxes |
| Campus coordinates | 2 agent-assisted feature/name/code/source reviews; existing resolver automatically enforces hash and identity bindings |
| Media | 0 ambiguous visual inspections |
| Static projection/combination/search/map | Automatic shared infrastructure; independent automated integrity/rebuild tests and targeted browser interaction |

These are agent-assisted review counts, not measured human labour. No Owner manual content-review session or human-review minutes were measured; automatic validation is not counted as manual review. Only two physical site cases were reviewed (cap six), zero media cases (cap two); five other directory-derived physical venue identities remain deferred. No additional full investigation of the five non-selected Clubs was performed. There was no child crawl or 18-entry budget exhaustion.

Swifts external Club-specific collection is **Not Verified**: the initial batch approval remained pending around 556 seconds and was interrupted when Main requested progress; no source response is claimed. The official directory's explicit Swifts training field and its junior Club body independently support the accepted relation. No unsupported Facebook/login/robots result is invented. The selected three directory bodies were reviewed, which differs from three successful external Club crawls.

Source acquisition, parsing and integration are distinct: ordinary offline integration needs no ignored acquisition caches; re-acquisition/revalidation still needs approved live access or captured private source responses. Real G-NAF matching remains Not Verified. No source HTML, imagery, player details, personal contacts, training weekdays/times, private manifests or source hashes were added to public projections.

### Hypotheses and recommendation

| Hypothesis | Assessment | Evidence / limit |
| --- | --- | --- |
| H1 — Reuse | Pass | Existing Collector/cache, regular-training classifier, stable IDs, reviewed address resolver, government campus matcher, public projection and combiner reused; only one adapter and small dispatch change required |
| H2 — Correctness | Pass | Four accepted relations come from attributable official directory training fields; no second source or current-season gate; addresses checked separately; Brumbies games not promoted |
| H3 — Integration | Pass | Third checksum/provenance input consumed by unchanged combiner and React source; data-generated Association options |
| H4 — Repeatability | Pass | Independent isolated versioned-input-only builds twice byte-identical; no private collection cache/network |
| H5 — Marginal cost | Partial Pass | Implementation and review case counts bounded and separately measured; active human labour/throughput unmeasured, external Swifts investigation incomplete, and site-specific reconciliation still required |

Technical integration succeeds. Scalability receives **Partial Pass**, because a small incremental implementation and bounded reviews are demonstrated, while low-cost expansion throughput across further sites is not established by one third-Association sample. Recommend **2: Ready with a small targeted improvement first**—make the source/identity-review ledger and approval/access-state reporting easier to repeat for future adapters, then separately approve the next expansion. This recommendation is not implemented or used to start a fourth Association.

## Reproduction commands

```sh
npm run data:combined
npm run test:v2
npm run check
npm run lint
npm run build
git diff --check
```

Optional acquisition replay, requiring the existing private captured responses (ordinary combined generation above does not):

```sh
.venv/bin/python scripts/v2/run_pipeline.py --association ipswich-basketball \
  --offline --evaluation-date 2026-11-16 \
  --cache data/v2/private/ipswich-scalability/cache \
  --output output/ipswich-scalability/replay
```

No Commit, Push, Merge, Deploy or public publication is performed. Stop for Owner review after final evidence is recorded.

## Final validation gate and browser outcome

| Dimension | Result |
| --- | --- |
| Functional Pipeline | Pass |
| Data Correctness | Pass |
| Three-Association Integration | Pass |
| Repeatability | Pass |
| Scalability | Partial Pass |
| Independent QA | Pass — YSF-QA-1 |
| Browser Smoke Test | Pass — Owner-requested retry, Main verified |

Final Main recheck after third repair: **110 Python tests + 8 Node tests pass**; `data:combined`, type check, lint, build and `git diff --check` all exit 0. Final code fingerprint for `scripts/v2/ipswich.py`: `df245f623bf7bca3549e016e2f48c590864538db249b27e9907ebc1201cfd7fb`; Ipswich snapshot SHA-256: `05e47280f2afe06e9fd4728d7d7f64f8e71845bedae4ee2feb2e815e339fe4c9`. Current provenance hashes were independently validated.

Independent QA final **Pass**: 29 integrity checks, 7 direct probes, 7 integrated faults, 10 nested semantic-isolation cases, invalid combined-input protection of all four existing outputs, and 9 adapter tests. Sources/coordinates, preservation, privacy and repeatability passed. Evidence: `output/ipswich-scalability/qa/{REPORT.md,result.json,final-fingerprint.json,clean-rebuild.json,preservation.json}`. Procedural non-editing QA inherits parent runtime permissions; it is not a technically read-only sandbox.

Initial attempt history (superseded by the successful retry below): loaded **YSF-UAT-1** prepared a targeted desktop 1440×1000/mobile 390×844 script and attempted only the authorised `http://127.0.0.1:5173/` using a new `ipswich-scalability-uat` Playwright CLI session. Sandboxed Chrome open failed (exit 1, 1.14 seconds): Crashpad bootstrap permission denied and `~/Library/Application Support/Google/Chrome/Crashpad/settings.dat` operation not permitted. The same-command runtime escalation remained pending, then was interrupted by Main to obtain status; its tool returned `aborted by user after 241.6s`. This is recorded as an interrupted approval wait, not an Owner rejection or a successful launch. No browser session successfully opened, no business interactions ran and no screenshots were produced/viewed. Thus desktop/mobile smoke and browser closure/cleanup are **Not Verified**; there was no established session to close. No alternative tool or permission bypass was attempted. Prepared checks and actual launch/lifecycle evidence are under `output/ipswich-scalability/uat/`.

Main stopped its owned Vite session 58251 via Ctrl-C, actual exit 130; `output/ipswich-scalability/server-close.json` records target/session ownership. No unrelated browser/process was closed. No claim is made that all Chrome diagnostic files or temporary files were removed.

### Measured implementation cost

| Category | Measurement |
| --- | ---: |
| Association-specific production files | 1 (`scripts/v2/ipswich.py`) |
| New adapter physical lines | 177 physical lines (including comments and blank lines) |
| Shared production modules changed | 1 (`run_pipeline.py`) |
| Shared production diff | +5 / −2 physical lines |
| Collector / geocoder / PLS / combiner changes | 0 |
| Frontend source files changed | 0 |
| Dependencies added | 0 |
| Automatic repair rounds | 3/3 |
| New test file | 93 lines; 9 test methods, including 10 navigation subcases |
| Existing test changes | `test_combined.py` +13/−2; `pilot.test.mjs` +6/−6 |
| New reviewed geocoding facts | 81 JSON lines; no coordinate literals |
| New snapshot / provenance | 758 / 18 JSON lines; data, not production complexity |
| Input configuration change | +10 JSON lines; data, not production complexity |

Generated combined JSON, reviewed facts, tests and documentation are excluded from production-code line counts. Counts use actual filesystem lines and Git `--numstat`, not estimated effort. Source structure required a new adapter, Club name/alias/body matching and explicit training-field interpretation; the collection/cache, shared classifier, stable hashing, address/coordinate resolver, projection, combiner and existing search/map model were reused unchanged. New Club IDs are Association-qualified; reviewed physical Venue IDs derive from identity/address, not coordinate equality.

At the 2026-11-16T07:23:36Z measurement gate, actual baseline-to-gate elapsed wall time was **2555.55 seconds (42.59 minutes)**, recorded in `output/ipswich-scalability/metrics.json`. It includes concurrent agent work, approval waits and a usage-limit interruption awaiting Owner's “请继续”; it is not active development labour or human review time. The earlier acquisition approval wait was approximately 556 seconds; browser approval wait was 241.6 seconds. No human hours or repeatable Associations-per-hour throughput is claimed.

### Changed files and final handoff

Nine modified tracked files: `data/v2/README.md`, `data/v2/inputs/associations.json`, the four `public/data/v2/combined/` outputs, `scripts/v2/run_pipeline.py`, `tests/pilot.test.mjs`, `tests/v2/test_combined.py`.

Six new files: `scripts/v2/ipswich.py`, `tests/v2/test_ipswich.py`, `data/v2/evidence/ipswich-geocoding-verifications.json`, `data/v2/inputs/ipswich-basketball.json`, `data/v2/inputs/ipswich-provenance.json`, this report. Exact status and line counts are recorded in `output/ipswich-scalability/metrics.json`.

Branch/HEAD remain `basketball-v2` / `87c8ca2c830a6e0d6809079de1bf8a10c8c801d5`. Original SWM four public exports, Northside snapshot/provenance and original approved evidence remain byte-identical. Previous two-Association output reconstruction matches all four baseline hashes. No V1 tracked implementation/data or product/frozen refs changed; app-managed turn-diff refs are excluded from product-ref comparison. No commit/push/merge/deployment/publication occurred.

Remaining limits after successful browser retry: Swifts external discovery Not Verified; 3 eligibility uncertainties; 2/4 accepted Venue identities lack verified locations; 4 candidate relationships remain excluded from active map; real G-NAF Not Verified. The script remains a bounded adapter for this actual site's structure, not a universal parser. The same per-file acquisition export write behavior is reused (not a transactional multi-file acquisition snapshot); the unchanged combiner stages and validates its four-file replacement. Recommendation above is not started. Stop for Owner review.


## Owner-requested Browser Smoke retry — 2026-11-16

**Browser Smoke Test: Pass.** Owner explicitly requested another attempt and promptly approved the same Playwright CLI lifecycle with required runtime escalation. Main executed the previously prepared script, with only screenshot output paths changed; no product code, data, dependency or acceptance change. This is Main's real-browser verification, not a new independent YSF-UAT-1 verdict.

Target `http://127.0.0.1:5173/`, isolated session `ipswich-scalability-uat`. Actual open → snapshot → tests → close all exit 0; total lifecycle **11.04 seconds**. **58/58 checks pass** across desktop **1440×1000** and mobile **390×844**. Verified all three Association options; combined24Club/16Marker; Ipswich8/2, SWM8/10, Northside8/4; Club/venue/suburb search; list-to-marker and marker-to-Club interactions; marker position against verified coordinate; eligibility and unresolved labels; information/contact, training and coordinate-source links; no timetable and no horizontal overflow. No runtime or console errors. Three inherited basemap road-shield null-filter warnings are retained in evidence.

Four screenshots were generated and opened for visual review: `output/playwright/ipswich-scalability/retry/{1440,390}-{ipswich,popup}.png`. Desktop and mobile layouts, map and popup show no obvious regression. Actual `close.log` returns `Browser 'ipswich-scalability-uat' closed`; Main independently checked the target/session and close return. Main then stopped its own Vite session97770 via Ctrl-C, actual exit130. No unrelated session was closed and no claim is made that all Chrome diagnostics/cache files were removed.

Evidence: `output/ipswich-scalability/uat/retry/{REPORT.md,result.json,lifecycle.json,open.log,snapshot.log,tests.log,close.log}`; `result.json` includes actual check details, warnings, screenshot list, tested product hashes and server shutdown. Original blocked-attempt evidence is preserved. Overall Scalability remains Partial Pass for the previously documented marginal-cost/coverage limits; this successful browser retry removes only the browser verification gap. No Commit, Push, Merge, Deploy or publication. Stop for Owner review.
