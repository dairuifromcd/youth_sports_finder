# V2 Second Association Selection & Validation Plan

**Status: Owner approved bounded Stages 0–4 implementation on 2026-11-16; execution result recorded below.**
Research date: 2026-11-15, Australia/Brisbane. Recommendation: **Northside Basketball Inc. (Northside Wizards)**. This document is a plan, not evidence that the second pipeline has run.

**Policy revision — 2026-11-16:** the permanent Owner-approved [V2 Scope](../V2-SCOPE.md) governs this plan. The product locates community clubs and regular training venues; it does not provide training schedules. This revision removes the earlier mandatory current-season corroboration gate for clear official recurring-training listings. Research observations below remain dated 2026-11-15; no sources were re-fetched, records reclassified in datasets, or implementation/tests run for this revision.

## 1. Authority, baseline and inspection

Initial checks: branch `basketball-v2`; HEAD `046e1b78518c18b54ba8eff101794d2c638c41dc`; `git status --short` empty. These match the supplied baseline. No checkout/reset, application/script/test/data edits, pipeline execution, commit, push or deployment is part of this research. V1 frozen reference is Owner-supplied `f69babbd`; no V1 worktree or tag was changed. Repository privacy is Owner-supplied and recorded in prior reports, not independently rechecked remotely in this task.

Reviewed: `docs/V2-SCOPE.md`, `docs/SWM-PIRATES-MVP-RESULT.md`, `docs/TRAINING-DISCOVERY-COVERAGE-RESULT.md`, `docs/QLD-PLS-INTEGRATION-RESULT.md`, `data/v2/README.md`, all four requested Python modules, versioned training/address evidence, `tests/v2/`, `tests/pilot.test.mjs`, `src/pilot.ts`, application/configuration references and the four committed public exports. Latest code/data take precedence over historical report wording.

| Current committed SWM metric | Value |
| --- | ---: |
| Associations / affiliated clubs | 1 / 8 |
| Clubs with confirmed regular training | 4 |
| Unique confirmed venues / confirmed relationships | 10 / 12 |
| Mapped confirmed venues | 10 |
| School campus / government sports-property / PLS property points | 7 / 1 / 2 |
| Real G-NAF matches | 0 — Not Verified |
| All venue / relationship records, including unconfirmed | 15 / 27 |
| Review items / GeoJSON features | 59 / 10 |

These counts were read/recomputed from `public/data/v2/{pilot.json,summary.json,venues.geojson,review.json}`. `openGeospatialCoordinates=1` is the Hibiscus government polygon-derived property point; `officialSportsCoordinates=0` is not a contradiction. Earlier MVP/scope historical figures of 2 mapped points and README wording that Eagles/Nissan lack coordinates are stale. No result report was rewritten.

### Reusable parts and actual portability limits

| Component | Reuse | Limitation to test or isolate |
| --- | --- | --- |
| `discovery.py` Collector | URL/domain/redirect guards, robots preflight, bounded requests, seven-day cache, offline/refresh, PDF text and optional OCR, failure statuses | Domain trust is insufficient when several clubs share one host. `crawl()` has a literal Pirates-domain child-traversal exception. Navigation can consume the 18-source budget and leak another club's evidence. |
| Discovery helpers | Link registry, activity/period classification, media review metadata | `association_links()` assigns Facebook links by nearby text positions. `venue_candidates()` misses names such as Nudgee College and UniSC Petrie. Whole-page activity/date parsing includes navigation/footer noise; `Winter 2026` alone is not understood by `period_status()`. Calendar quarters approximate terms; UTC dates are used. |
| `run_pipeline.py` | Stable hashing, relationships/evidence/review structures, fail-closed source handling, validation, minimized projection and static exports | Only `--association swm-pirates` exists. Directory parser uses AFFILIATED CLUBS/President/Convenor/FEES and SWM name patterns. Constants, seeds, aliases, junior evidence prose, several training branches and summary/association strings are SWM-specific. This is not a generic multi-association engine yet. |
| Identity/output handling | Existing IDs and relationship keys can be retained | Club IDs derive from names without association namespace. Venue IDs derive from canonical name/suburb; prior identity lookup reads the fixed SWM public file and indexes by name. Neither proves safe cross-association deduplication. Sequential per-file replacement protects pre-write failures, but is not a transactional four-file publication. |
| `geocoding.py` | Reviewed address/source/hash binding; exact G-NAF before eligible official points/property fallback; ambiguous G-NAF blocks fallback | Every new venue needs its own reviewed record. Name/code/layer/feature selectors and exact correction exceptions must be verified, not copied from SWM. |
| `pls.py` | Bounded anonymous official requests, exact components, physical Y/confidence 100/PC, reviewed Lot/Plan, QSCF identity/parcel checks, datum provenance and attribution | Requires verified full numbered QLD address and expected property binding. Complex campuses, ranges, units and unsupported geometries remain unresolved. No new PLS calls were made here. |
| `src/pilot.ts`, current tests | Entity model, confirmed-only filtering, list/search, coordinate grouping, precision/provenance, negative cases | Club has one `associationId`; marker grouping uses coordinate equality, not physical identity. UI copy/error strings/badge and map bounds are SWM-specific; a real-data test expects one association. Combined UI/export is a separate approval decision. |

No dependency, backend, database or architecture replacement is proposed. Validate portability through a small adapter and narrowly scoped common fixes, not a second copy of the entire pipeline.

## 2. Evidence register and candidate comparison

Access observations below are actual public web search/open results on the research date. “Readable” means the tool returned page text, sometimes from its indexed representation; it is **not** proof of a fresh origin HTTP 200, robots permission or compatibility with our Python Collector. Search-only snippets are explicitly separated. No authenticated session, Facebook body retrieval, image/PDF download or full club crawl was performed.

| ID | Official URL | Observed result / relevance |
| --- | --- | --- |
| Q1 | https://www.queensland.basketball/competitions/state-championships | Readable official BQ page lists Brisbane, Ipswich and Northside among associations. Establishes state-level identities, not ordinary club training. |
| N1 | https://northsidewizards.com/players/junior-club/junior-club-contacts/ | Readable. Eight boys club entries plus NGBL under Girls; club detail links and alternate names. Treat nine entries as a directory observation, not nine ordinary clubs. |
| N2 | https://northsidewizards.com/players/junior-club/2026-2027-summer/ | Readable, current-season-labelled junior competition information. Does not validate every linked club training page's season. |
| N3 | https://northsidewizards.com/players/junior-club/aspley-devils/ | Readable body identifies U10–U18 boys and weekly training at Aspley State High School and Boondall State School. No explicit training season observed. |
| N4 | https://northsidewizards.com/players/junior-club/chermside-redbacks/faq/ | Readable body gives once-weekly team training across Craigslea State School, Wavell State High School and Nudgee College; separately describes games and school-holiday exclusions. No explicit activity period observed; the later approved Scope permits this clear official recurring-training listing without mandatory season corroboration, subject to known reliable conflicts/discontinuation. |
| N5 | https://northsidewizards.com/players/junior-club/petrie-pythons/training/ | Readable weekday/age-group schedule at UniSC Petrie, explicitly Winter 2026. Historical at research date; location description is insufficient for verified full address. |
| N6 | https://northsidewizards.com/players/junior-club/northside-girls-basketball-league/ | Readable body describes NGBL as a junior girls competition. Do not silently convert league/teams into an affiliated ordinary club. |
| N7 | https://northsidewizards.com/players/junior-club/junior-club-competition-information/ | Readable junior competition explanation; body still mentions 2023 seasons while navigation contains 2026/27. Useful negative case for whole-page freshness. |
| B1 | https://www.brisbanebasketball.com.au/clubs-and-teams | Readable card directory with separate school section/restrictions; headline says 13 clubs while visible community cards count 12. Do not use marketing count as expected truth. |
| B2 | https://www.brisbanebasketball.com.au/junior-club | Readable official junior competition overview. Competition sites are not automatically training sites. |
| B3 | https://langparkbasketball.com.au/faq | Official club search result supplies once-weekly training and several facilities; search evidence only in this research, not a successful direct-open/collector check. |
| B4 | https://langparkbasketball.com.au/venue-maps | Official club search result distinguishes training/competition lists; differs from FAQ in facility list. Freshness/reconciliation required; search-only lead. |
| I1 | https://ipswichbasketball.com.au/our-clubs | Readable. Repeated tile labels and body headings disagree (Easts versus Tigers); Brothers has a Bremer training-base lead and Brumbies a Woodcrest lead. Affiliation discovery is feasible but roster reconciliation needed. |
| I2 | https://www.springfieldbrumbies.com.au/about/faqs | Search surfaced weekly Woodcrest training and two halls; direct open returned **403 Forbidden**. Search snippet is not direct source verification. No bypass attempted. |
| I3 | https://ripleyvalleybc.com.au/ | Readable contact-location body names Ripley Valley State Secondary College. Contact location alone does not prove team training. |
| I4 | https://ripleyvalleybc.com.au/register-to-play | Search-only junior weekday-training lead. Joining a schedule and contact location is an unverified inference. |

Robots probes: `https://northsidewizards.com/robots.txt`, `https://www.brisbanebasketball.com.au/robots.txt`, `https://ipswichbasketball.com.au/robots.txt` each returned tool-level “not accessible via this tool”; **no robots policy or origin status was established**. Automated access feasibility remains Not Verified. Next task must use Collector's robots checks before crawling; an unavailable/disallowed policy must remain a blocker, not be bypassed with a different client.

| Criterion | Northside Wizards | Brisbane Basketball Inc. | Ipswich Basketball Association |
| --- | --- | --- | --- |
| Official club discovery | Strong body contact list plus detail links; NGBL type exception | Strong card directory; school/community scope and count mismatch | Official list available; repeated labels and Easts/Tigers conflict |
| Junior and regular-training evidence | N2/N3 junior evidence; multiple HTML training leads; explicit historical negative | B2 junior evidence; Lang Park multi-source leads need direct checks | I1 junior/training leads; independent FAQ access blocked |
| Difference from SWM | Shared-host club subtrees, repeated global menus, mixed entity types and seasons | Cards, school list, external club sites | Tiles and narrative profiles; inconsistent roster headings |
| Access/automation | Several readable HTML bodies; raw Collector/robots gate outstanding | Readable association body; external-host checks outstanding | Association readable; actual 403 on sampled club FAQ |
| Expected geocoding (inference) | School campus cases plus private college/university ambiguity; medium | Schools/PCYC and possible shared sites; medium | Schools/two halls and contact ambiguity; medium |
| Reuse and effort (estimate) | High Collector/geocoder reuse; focused body/club-boundary changes; medium review | High reuse; more roster/eligibility reconciliation; medium–high review | High reuse; identity/content reconciliation and blocked-source review; medium–high review |
| Bounded pilot | Directory-wide accounting; three clubs deeply sampled | Would need a subset of larger mixed directory | Manageable apparent size, unresolved club identity first |

**Select Northside.** It offers a controlled, observable test of source attribution within one host, page-body historical-evidence isolation, non-club exclusion and varied venue naming. These are reusable architectural challenges, while keeping the pilot bounded. Ipswich is a useful later identity-reconciliation case; Brisbane is a useful later mixed-directory case. This is a reasoned choice from the sampled sources, not a claim that other associations lack training evidence.

## 3. Bounded investigation specification

### A. Association and club discovery

Use Q1 → Northside official identity → N1 body entries → club-specific official pages. Persist association and club affiliation separately from junior eligibility. The N1 research comparison contains Aspley Devils, Brendale Bobcats, Chermside Redbacks, North Lakes Hawks, Everton Timberwolves, Petrie Pythons, Panthers/Bracken Ridge and Tigers/Clontarf; it is a completeness comparison, never record seeds in place of parsing. Re-read before implementation.

Account for every observed directory entry: discovered ordinary club, excluded non-club, or identity review. Reconcile body links against detail-page titles and junior context; exclude duplicated desktop/mobile navigation. Preserve directory display name and reviewed aliases; merge Panthers naming variants only with official page identity. NGBL stays an explicitly excluded competition entry, with rationale, unless evidence establishes a distinct eligible club. Do not expand into its individual teams to meet a club target. School-only or gender/age restrictions remain visible without collecting player data. Same-name clubs in different associations must not be automatically merged.

Deep training investigation is limited to **Aspley Devils, Chermside Redbacks and Petrie Pythons**. Other directory clubs remain visible as not investigated in this pilot, rather than “no training exists.” No additional association ingestion.

### B. Training discovery and evidence validity

Start with N3–N5, their trusted club parents and relevant links within each club subtree. Proposed cap: existing depth 2 / 18 sources per sampled club, 54 registry entries total plus directory/season/identity pages; preserve existing image/page/size caps and robots delays. Stop fanout at the bound and report unvisited leads. Reserve explicit training seeds before children. Do not traverse all global navigation links as though they belonged to each club.

Extract the club's main content and local training section before dates, activities and venues are classified. Associate any external official site, media or social link through a named club-specific parent/context; host equality or a nearby global menu item is insufficient. This rule must also cover cache hits and trusted-media attestations.

Proposed classifications:

- **Source-backed regular / proposed `confirmed_regular`:** one credible official Association or Club source (including accessible, attributable official Club social media) explicitly identifies the Club, venue and ordinary recurring team training, with no known reliable contradiction or discontinuation. An undated listing qualifies; independent Club confirmation, a second source and current-season proof are not mandatory. This status must not imply independent current-season confirmation. Address/coordinate success is a separate gate; existing code has not yet been aligned.
- **Historical/discontinued:** explicit expired activity period, including N5 Winter 2026, or reliable evidence the relationship ceased. Keep the source and negative outcome; do not present it as current regular training or promote using a current global menu/footer.
- **Candidate:** ordinary training relationship, venue or Club attribution remains unclear, for example ambiguous mixed activities or generic PDF/OCR extraction. Missing date/season alone does not make clear official evidence Candidate; the earlier proposed N3/N4 default is superseded.
- **Unresolved:** inaccessible/changed source, uncertain identity or conflicting facts. Record what is missing and why.

An undated official FAQ explicitly identifying ordinary recurring Club training can support a source-backed venue listing without a second source or season confirmation, unless reliable contradictory/discontinued evidence is known. The same applies to clear official Association evidence: no independent Club reconfirmation is required. N3/N4 therefore warrant direct evidence assessment under this policy, not an automatic date-based rejection; no pipeline promotion was performed in this documentation task. An Association-wide venue list alone still cannot establish a specific Club relationship. Neither an unrelated current menu nor a recent fetch independently confirms a current season. Retain activity periods internally only when needed to distinguish historical evidence, using a recorded Australia/Brisbane evaluation date. No automatic 30-day publication cutoff. Changed bytes invalidate relevant hash-bound approvals; re-review the affected facts only, without adding unnecessary verification stages.

Keep multiple venues per club and multiple clubs per physical venue as relationships. Do not display training weekdays/times, team or age-group timetables, calendars, bookings or live schedule tracking. Timetable details may be used internally only as needed to interpret venue evidence; pairing a weekday and venue by position is not proof of a relationship. Competition sites, representative training, camps, skills coaching, trials and past activities cannot become ordinary club training. PDFs/posters need page/row/activity context and real visual review when extraction is ambiguous; preserve versioned URL/hash/parent/club-bound attestations. Do not claim new automatic visual approval. Public Facebook references may be registered; respect robots/login restrictions and record precise actual failures. Never copy cookies or infer a login wall without a response.

Research leads are five school/college venues across N3/N4 plus historical UniSC Petrie; **none was geocoded or promoted to confirmed current records here**. No actual shared venue between the three clubs was established. Exercise real sharing only if found; otherwise report real-sharing Not Verified and test mechanics with clearly labelled fixtures. Do not invent a second club relationship.

### C. Address and geocoding

Reuse `geocoding.resolve()` and `PLS` unchanged unless a specific failing portable case justifies a small tested fix. First verify each venue/campus's official physical address independently; do not extract coordinates from Google map links, contact footers or search snippets. Preserve raw name/address, exact accepted aliases, supporting hashes and correction reasons privately.

Prefer exact existing licensed offline G-NAF input if available; none is verified in the current baseline. Then use eligible centre-code/name/layer-bound official school campus points or verified sports sources. Nudgee College needs correct non-state identity/layer evidence; UniSC is not a state-school point and its building-level description must not be silently replaced by any university centroid. Where eligible, use reviewed numbered-address/Lot-Plan PLS/QSCF property matching with existing strict component, parcel, CRS and provenance checks. Unnumbered official school addresses may use the existing conservative campus rule, not manufactured house numbers.

Retain ambiguity/conflicts in Review Queue without coordinates. Keep property/campus precision and CC BY 4.0 attribution/adaptation notices; government sports polygon centroid remains property precision. No entrance/hall precision claims. No new geocoder, paid API, G-NAF download or broad spatial dataset download. Do not query PLS for historical-only training to inflate mapped coverage.

### D. Automation, identity and public data

| Mode | Work |
| --- | --- |
| Automatic | Official directory parsing; club-scoped bounded collection/cache; text extraction; source/failure registry; validated evidence application; geocoding checks; relationship/export integrity; summaries and review generation |
| Assisted review | Club aliases/type decisions; known historical/discontinued/conflicting evidence where relevant; mixed-activity rows; official address/campus/Lot-Plan bindings; media source/hash attestations |
| Manual | Actual ambiguous-media inspection; resolving contradictory official sources; deciding whether evidence is still unavailable. No contacting organisations or logging in is authorized by this plan. |

Use one small Northside adapter/configuration for directory/body selectors, club page roots, identity and seed links. Replace literal Pirates traversal handling with an explicit club-path/context boundary where necessary. Keep common transport, cache, geocoding and export policy shared. Avoid separate handlers for every team or hardcoded confirmed venue results. Record which decisions required human review and why; budget at most six distinct venue-address reviews and two media reviews before reporting further work as deferred. These are scope caps, not expected confirmed counts.

Preserve SWM IDs. Use association-qualified identity for new clubs; review whether a multi-affiliation model is needed before ever merging a club across associations (not required for this bounded sample). Physical venue deduplication must use reviewed identity/address/campus, not equal coordinates or name alone. Different halls at one campus may share a campus point without asserting they are one hall. Demonstrate fresh-input determinism without hidden dependence on the existing SWM public file.

Run Northside into an isolated project-local pilot output/cache/evidence location; keep the default SWM public exports untouched. A combined export/association chooser is not required for this first portability test. Use existing frontend data functions against the isolated pilot to verify export compatibility. If real UI review is separately approved, use a project-local isolated build/preview with truthful association copy and suitable map extent, never overwrite SWM exports to switch pilots.

Keep raw HTML/PDF/images/OCR, request envelopes, full provenance and operational manifests private/ignored. Version only minimal reviewed facts needed to reproduce decisions under the private repository policy. Public projections contain essential organisation/venue facts, source/status/date, uncertainty and required coordinate attribution; include official Club website/contact links for enquiries, while excluding personal contact details, children/team lists, copied prose, images and training weekdays/times or timetables. Retain periods internally only as needed for historical assessment. Advise users that actual arrangements may vary by team or age group and should be checked through official links. Private repository status is not permission to publish source media. No publication is authorized.

## 4. Proposed stages and acceptance gates

These are future execution instructions after Owner approval, not work performed in this task.

| Stage | Bounded execution | Gate / stop condition |
| --- | --- | --- |
| 0 — Access and baseline | Recheck branch/HEAD/status; snapshot SWM export hashes/entities; inspect robots with existing Collector; confirm N1/N2 availability and club-body boundaries | If core official directory/robots is unavailable, stop automated ingestion and report Blocked/Not Verified. Do not change candidate automatically or bypass access. |
| 1 — Minimal discovery adapter | Parse N1 from actual response, reconcile all entries, preserve affiliations/junior/type evidence; three-club sampling | All observed directory entries accounted for; no records manufactured from research list, no league/team mistaken for club. |
| 2 — Training evidence | Collect within cap; classify body/period/activity; review only bounded missing evidence/media | Every promotion traceable; zero cross-club/global-menu leakage. All unavailable/stale/candidate records remain visible. If no source-backed regular relationships qualify under the approved Scope, report incomplete end-to-end validation. Do not require season corroboration solely because an official listing is undated. |
| 3 — Location and static export | Review up to six addresses; reuse eligible official points/PLS; export isolated minimized JSON/GeoJSON | All markers pass training + verified-address + coordinate/precision/provenance gates. Unresolved location never creates marker. |
| 4 — Repeatability and regression | Two offline runs from same captured inputs/evidence/evaluation date; cold source acquisition attempt; relevant checks and independent evidence review | Stable entities/IDs/statuses; GeoJSON/review byte-identical after controlling documented operational fields; no SWM/frozen-V1 impact. Report source acquisition separately from offline reproducibility. |
| 5 — Owner handoff | Summarise adapter/config/common code changes, actual coverage denominators, review effort, failed/blocked sources and remaining limitations | Stop after approved pilot delivery; no next association, commit/push/deploy or publication. |

### Measurable acceptance criteria

1. **Real discovery:** one BQ-supported association; all live N1 body entries parsed or explicitly excluded/reviewed, with zero unaccounted entries. Eight ordinary clubs is the research expectation, not a forced result. All three sampled clubs receive an outcome, even if inaccessible. Every accepted club has affiliation and junior evidence URLs/check dates and eligibility notes where needed.
2. **End-to-end portability:** at least two distinct real, source-backed regular-training relationships across at least two sampled clubs, and at least one correctly geocoded physical venue. These small thresholds establish reuse beyond one special-case source; they do not require 100% discovery or mapping. If not reached, discovery/safety components can pass while overall end-to-end architectural validation is Partial/Not Verified. Do not add clubs or weaken evidence criteria simply to meet thresholds.
3. **Evidence correctness:** 100% of accepted relationships trace to one credible official Association/Club source explicitly attributing ordinary recurring training to the Club and venue, with no known reliable contrary/discontinued evidence. A second source, independent Club confirmation and current-season proof are not automatic requirements. Privately retain URL, hash, parent/context, original collection time, method and decision; source/activity dates or periods only where present and needed for historical assessment. Undated listings may pass without a claim of independent current-season confirmation. No historical/game/camp/coaching/unknown relationship becomes a confirmed training marker.
4. **Identity/deduplication:** zero duplicate entity/relationship IDs and broken references; zero invented shared relationships. Reviewed aliases for one physical venue resolve to one identity. Distinct physical sites remain distinct even with equal campus coordinates. Real one-to-many is a target when supported; real shared-venue coverage may be Not Verified with fixture coverage explicitly labelled.
5. **Geocoding:** 100% of mapped records have verified physical-address evidence, finite QLD-range coordinates, correct precision/source/licence/CRS provenance and reproducible selectors. Unknown address/campus, altered supporting hash, ambiguous G-NAF/PLS or wrong property fails closed; no fabricated G-NAF success. Mapping ratio reported separately from training coverage.
6. **Failure isolation:** one club/source/coordinate failure produces a classified review item without erasing other valid results; systemic directory/source failure leaves previous accepted outputs intact. Inject changed page/hash, missing cache, 403/robots restriction, wrong club path, ambiguous identity/address and unsupported geometry. Verify snapshot consistency across all four output files; either demonstrate controlled publication or explicitly retain the existing non-transactional limitation.
7. **Repeatability:** two isolated offline rebuilds from identical captured sources, versioned review facts and evaluation date preserve entities/IDs/evidence decisions; GeoJSON/review identical, with only documented run metadata permitted to differ elsewhere. Fresh-cache acquisition must establish actual official links/source hashes independently; blocked acquisition is Not Verified, not a failed offline result disguised as success. Report cache reuses and reviewed/automatic decision counts.
8. **Reuse:** transport/cache, PLS and geocoding policy remain shared; one Northside adapter/config plus explained narrowly scoped common fixes. Deliver a file/change summary showing no cloned pipeline, hardcoded confirmed result list, dependency/backend change or unrelated refactor. An unexpectedly extensive rewrite triggers scope review.
9. **Regression/privacy:** SWM committed exports byte-unchanged in working tree; isolated same-input SWM rebuild preserves 8 clubs, 4 confirmed clubs, 10 confirmed venues, 12 relationships, 10 map points and all IDs/provenance. Future live refresh changes are separately explained, not judged against immutable real-world facts. No V1 tracked changes or ref movement; no secrets/raw media/player data or personal contact details in public output; official Club website/contact links remain required. No user-facing training weekdays/times or timetables.

### Verification plan for the implementation task

- Add meaningful tests for duplicate navigation removal, wrong-club subtree/parent/media rejection, old body/current-menu isolation, acceptance of clear undated official recurring-training evidence and a single official Association source without Club reconfirmation, rejection of reliable discontinued relationships, NGBL exclusion, ambiguous aliases, missing College/UniSC name patterns and deterministic fresh identities. Use bounded sanitised fixtures without personal data; distinguish synthetic tests from real-source results.
- Run `npm run test:v2`, `npm run check`, `npm run lint`, `npm run build`, `git diff --check`. Save exit codes and relevant logs project-locally. Prior result reports state 75 Python + 6 pilot tests passed; **not rerun for this documentation-only task**. Known inherited full-suite V1 private-input failures must be reported separately, not hidden or “fixed” by changing V1.
- Run actual selected-association sources through the approved Collector, then two isolated offline rebuilds; retain manifests, hashes, evaluation date, configuration/attestation versions and summaries. Do not run the existing SWM command against default outputs as a shortcut for testing Northside.
- Because common identity/club-attribution rules are high-risk data changes, use Developer implementation followed by the loaded independent QA role for those changes and all promoted sample relationships/coordinates. Main self-checks do not substitute for required independent judgment. UI changes, if approved later, need appropriate real-browser checks and workflow-compliant session closure evidence. No browser UAT is needed for this planning document.
- Maximum three automatic repair rounds; unresolved access/quality blockers are reported with Fail/Not Verified and bounded next actions, not expanded scope.

## 5. Risks, blockers and implementation handoff

**First blocker:** robots/actual Collector access has not been verified. **Main architectural risks:** host-level trust can misattribute another club's data; global season/navigation text can falsely make historical training current or imply independent current-season confirmation for undated evidence; name-only club/venue identity and a hardwired prior SWM export can conceal collisions or nondeterminism. Venue regex and SWM-specific training branches mean new venue evidence will not simply work by changing the directory URL. PLS is reusable but does not solve unverified training, campus ambiguity or incomplete addresses.

Manual-review priority: NGBL type exclusion and Panthers aliases; N3/N4 clear official attribution/activity evidence and any known reliable conflict, without mandatory season corroboration; N5 historical classification; official physical addresses and non-state/university identities; any source hash changes. Public accessibility does not establish an open licence. No new coordinates, verified addresses, shared-venue claims or current training confirmations were created during research.

Suggested next task title: **“Implement bounded Northside Wizards portability pilot under the approved second-association plan.”** The Owner must approve this plan and that implementation task before code changes begin. Next Codex task should:

1. Read the authoritative `docs/V2-SCOPE.md`, this document and current AGENTS/workflow; recheck Git baseline and unrelated work. Apply approval only to the bounded Northside pilot and required common fixes/tests/evidence, with isolated outputs. Any additional UI/combined-data/publication work needs its own explicit scope.
2. Perform Stage 0 before implementing adapters. If blocked, preserve exact actual access outcomes; do not claim Python accessibility from this research's web results.
3. Deliver Stages 1–4 using the existing schema/modules; preserve default SWM behavior/IDs/exports. Confirm the output/evidence selection mechanism avoids hardcoded SWM baseline lookup and training-attestation defaults leaking into Northside.
4. Obtain independent QA where required, then report architectural gate results separately from discovery/mapping coverage, deferred clubs, review queue and actual manual workload. No artificial 100% target.
5. Record Implementation Result in this task document only after actual approved execution. Stop for Owner acceptance without commit, push, deployment, paid service or further association expansion.

## 6. Result of this research task

**Completed:** repository/baseline inspection, three-association official-source comparison, recommendation and executable bounded validation/handoff plan. **Not Verified at the original research date:** raw Collector/robots feasibility, independent current-season validity of the undated training leads, new address/coordinate matches, cold-cache portability, second-association execution and implementation tests. Independent current-season validity is not a required listing gate under the later approved policy. The original research created only this document; no implementation began.

**2026-11-16 documentation result:** updated this plan, `AGENTS.md` and `docs/V2-SCOPE.md` to persist the approved permanent product decision. Existing untracked plan content/research was preserved except for the authorized policy alignment. No application/test/dataset changes or Northside implementation. Follow-up: revise the existing `current_summer_source()` and media current-period promotion gates, separate `period_status()` unknown-date results from relationship eligibility, and add positive single-Association/undated-source tests alongside historical/discontinued rejection tests. Inspect UI/export wording and official contact links against the Scope. These are identified future changes, not implemented or tested results.

## 7. Implementation Result — 2026-11-16

Owner authorization: bounded Northside Wizards Stages 0–4, no publication. Evaluation date: **2026-11-16 Australia/Brisbane**. The original research sections above are retained as dated history; their “awaiting approval” and future-tense instructions are superseded by this authorization/result. The latest V2 Scope permits a single explicit official Association source and undated recurring-training listings; the pilot implements that policy without claiming current-season confirmation or exporting timetables.

### Baseline and access (Stage 0)

Verified `basketball-v2`, HEAD `967269168592da1c0d13a2b6d84f8fbc3abc05e2`, initially clean working tree. No checkout/reset or destructive operation. Baseline counts: 1 Association, 8 Clubs, 12 confirmed relationships across 4 Clubs, 10 confirmed/mapped venues; full payload contains 15 venue records, 27 relationships and 59 review items.

| SWM public file | Baseline SHA-256 |
| --- | --- |
| `public/data/v2/pilot.json` | `9f168c3ed65620e756cc13cb5705c85b6571245c38560750c8f8345e158f6c44` |
| `public/data/v2/review.json` | `7bab5e4c2f18d4dbabde83b23fcb1c7a867176d959cc5537c6920325ef0b0e68` |
| `public/data/v2/summary.json` | `cd0427a1a4d297a80005d2f1fceca09959db305aedbbe5be91db01093232ccdd` |
| `public/data/v2/venues.geojson` | `8d710f4230eddd7130c3bd0293cd9deb8f78d0529bc85ee8dc182fc462118847` |

Existing Collector cold-cache acquisition of the [directory](https://northsidewizards.com/players/junior-club/junior-club-contacts/), [Aspley](https://northsidewizards.com/players/junior-club/aspley-devils/), [Chermside FAQ](https://northsidewizards.com/players/junior-club/chermside-redbacks/faq/) and [Petrie training](https://northsidewizards.com/players/junior-club/petrie-pythons/training/) succeeded fresh at 04:34:52–04:34:59 UTC on 2026-11-16. Restricted-sandbox `robots_unavailable` attempts were followed by approved network retries with the same Collector. No alternate client, credentials or bypass. Successful reads establish Collector robots preflight completed; an independent raw robots response snapshot was not retained. See ignored `output/northside-pilot/{baseline,access,sandbox-access-attempt}.json`; raw HTML remains under ignored `data/v2/private/northside-pilot/cache/`.

### Actual discovery and training results (Stages 1–2)

All nine actual body entries accounted for, separate from repeated global navigation:

| Entry | Pilot outcome |
| --- | --- |
| Aspley Devils Basketball Club | Investigated; 2 source-backed regular-training relationships |
| Brendale Bobcats Basketball Club | Affiliated junior Club; not investigated in this pilot |
| Chermside Redbacks Basketball Club | Investigated; 3 source-backed regular-training relationships |
| North Lakes Hawks Basketball Club | Affiliated junior Club; not investigated in this pilot |
| Everton Timberwolves | Affiliated junior Club; not investigated in this pilot |
| Petrie Pythons Basketball Club | Investigated; 1 historical relationship |
| Panthers Basketball Club (Bracken Ridge) | Directory identity preserved via its official linked subtree; not investigated |
| Tigers Basketball Club (Clontarf) | Directory identity preserved via its official linked subtree; not investigated |
| Northside Girls Basketball League (NGBL) | Competition/league excluded from ordinary Clubs; review record retained |

No other Club received a training investigation. Club IDs include Association and official subtree identity, so the same Club name in another Association cannot silently collide. Directory links, junior context and original collection metadata are retained. Official Club pages are enquiry links; personal contact details are excluded from public projections.

| Club | Venue | Relationship | Location outcome |
| --- | --- | --- | --- |
| Aspley Devils | Aspley State High School | Accepted, undated explicit recurring listing | Verified campus point |
| Aspley Devils | Boondall State School | Accepted, undated explicit recurring listing | Verified campus point |
| Chermside Redbacks | Craigslea State School | Accepted, undated explicit recurring listing | Verified campus point |
| Chermside Redbacks | Wavell State High School | Accepted, undated explicit recurring listing | Verified campus point |
| Chermside Redbacks | Nudgee College | Accepted, undated explicit recurring listing | Address/coordinates unresolved |
| Petrie Pythons | UniSC Petrie | Historical Winter 2026; not current training | No Marker; no historical-only geocoding investigation |

Training totals: **5 accepted relationships across 2 Clubs, 1 historical, 0 candidate, 0 unresolved training relationships**. Location uncertainty is separate: Nudgee remains one unresolved location. No shared venue was manufactured; real shared-venue coverage is Not Verified. Review queue has 8 items: 5 not investigated, 1 excluded league, 1 historical, 1 unresolved location. Actual sources were read; these counts are not synthetic fixture results.

### Address, coordinates and isolated export (Stage 3)

| Venue | Independently corroborated official address | Government centre / layer | Precision |
| --- | --- | --- | --- |
| Aspley State High School | 651 Zillmere Road, Aspley QLD 4034 | 2076 / 5 | `school_campus` |
| Boondall State School | 2210 Sandgate Road, Boondall QLD 4034 | 1603 / 4 | `school_campus` |
| Craigslea State School | 685 Hamilton Road, Chermside West QLD 4032 | 0060 / 4 | `school_campus` |
| Wavell State High School | 70 Telopia Avenue, Wavell Heights QLD 4012 | 2048 / 5 | `school_campus` |

Official school contact pages and Queensland Department of Education ArcGIS WGS84 point responses were freshly collected at 05:11:34–05:11:51 UTC. Source hashes, exact centre/name selectors, address components and licence/attribution reside in `data/v2/evidence/northside-geocoding-verifications.json`; this file contains **no coordinate literals**. Shared `geocoding.resolve()` revalidates these facts at rebuild. Points represent school campuses, not halls/entrances. No invented street numbers, third-party geocoder or G-NAF download. Real G-NAF matching remains **Not Verified**. No new PLS or sports-property match was necessary.

`https://www.nudgee.com/contact` returned actual HTTP 404; no substitute address or coordinate was promoted. See ignored `output/northside-pilot/location-access.json`. The five accepted venues yield four mapped points (4/5); incomplete coverage does not invalidate the fifth training relationship.

Isolated minimized exports: `output/northside-pilot/run1/{pilot.json,summary.json,review.json,venues.geojson}`. Full private run provenance is written by the existing `private_output_path()` mechanism. These files are local review artifacts, not publication. Public projection excludes raw source HTML/media, raw source hashes/full manifests, personal contacts, children and schedule details. Training evidence URLs and official Club pages remain available. All four Northside public artifacts are deterministic for a fixed input/evaluation date; raw source bodies are deliberately not versioned.

### Changes, portability and limitations

- Shared: three additive helpers in `discovery.py` for unique main-body extraction, Club subtree boundaries and Scope-compliant regular-training classification. Existing SWM crawler/default evidence behavior is preserved. `run_pipeline.py` adds Northside dispatch and an explicit Brisbane evaluation date; shared transport/cache, hashing, validation, public projection, offline G-NAF and government geocoding are reused.
- Northside-specific: `northside.py` parses actual directory paragraphs and selected Club body evidence, namespaced Club identities, reviewed physical venue identities, classified review items and isolated exports; four reviewed address/campus-selector records. No cloned SWM pipeline, new dependency, backend, combined UI or architecture redesign.
- Offline reproduction uses captured source cache plus versioned reviewed facts. A fresh checkout without private captured responses cannot reproduce acquisition offline; rerun approved acquisition first. Source hash changes fail closed and require evidence review.
- Each output file is replaced via a temporary file, but the four-file snapshot is **not transactionally atomic**. Controlled publication is Not Verified and not authorized. The adapter rejects the default SWM output directory; all execution here used separate Northside directories.
- Existing SWM season-specific branches and historical “current” wording were not globally migrated: changing their accepted results would conflict with this pilot's explicit unchanged-SWM regression boundary. This limitation is documented rather than claiming a complete policy migration of legacy SWM behavior.

Rebuild command (project root):

```sh
.venv/bin/python scripts/v2/run_pipeline.py --association northside-wizards \
  --offline --evaluation-date 2026-11-16 \
  --cache data/v2/private/northside-pilot/cache \
  --output output/northside-pilot/run1
```

### Stage 4 verification and acceptance assessment

**Overall implementation: Pass for the bounded Stages 0–4 pilot. Architectural portability: Pass. Real-data validation threshold: Pass** (5 real accepted relationships across 2 sampled Clubs; 4 correctly geocoded venues). This is not a claim of complete Association coverage, G-NAF verification or production publication. Source/address gaps remain explicitly classified.

Loaded Developer implemented; loaded independent QA verified source correctness and final behavior. QA permissions inherit the parent session; the non-editing constraint is procedural, not technical read-only isolation. QA final **Pass** is in ignored `output/northside-pilot/qa/{REPORT.md,result.json}`. One bounded repair round corrected four synthetic safety cases: another Club explicitly named inside a Club body, negated training, representative-team training, and nested navigation contamination. Independent rechecks pass; no acceptance criterion was lowered.

| Verification | Actual result / evidence |
| --- | --- |
| Real source attribution and physical locations | Pass: 9 directory entries, 5 accepted + 1 historical relationship, 4 campus identities/addresses independently checked; `qa/source-review.json` and QA report |
| Synthetic adapter behavior | Pass: 14 new unit tests; duplicate navigation, league exclusion, Club boundaries/redirects, body identity, undated single official source, historical/discontinued/competition/representative/negation rejection, identity/site distinction and output protection |
| Fault isolation | Pass: independent directory missing/403 retains existing four outputs; individual Club missing or cross-Club redirect preserves other valid Clubs; changed address/coordinate hash drops affected Marker while retaining relationships; `qa/fault-results.json` |
| Offline reproduction | Pass: two independent isolated QA rebuilds at fixed 2026-11-16 date, all four files byte-identical with no ignored operational fields; `qa/offline-comparison.json`; Developer independently repeated in `developer-repeatability.json` |
| Existing frontend data model | Pass: real Northside `parsePilot`, `trainingLocations`, `searchPilot` consume 8 Clubs / 4 Markers; historical UniSC not searchable as confirmed venue or mapped; `qa/frontend-model.json`. No UI change/browser session was needed |
| `npm run test:v2` | Pass: 89 Python tests and 6 Node pilot tests |
| `npm run check`, `npm run lint`, `npm run build` | Pass, all exit 0 |
| `git diff --check` | Pass, exit 0 |
| SWM final same-input offline regression | Pass: all Association/Club/Venue/relationship/evidence/review groups exactly identical to committed baseline; counts remain 8 Clubs / 4 confirmed Clubs / 10 confirmed venues / 12 confirmed relationships / 10 Markers; `swm-final-comparison.json` |
| SWM public / V1 preservation | Pass: four baseline public hashes, HEAD and all Git refs unchanged; no V1 tracked changes; `preservation.json` |

Commands and exit codes: `output/northside-pilot/final-checks.json`; logs `final-{test-v2,check,lint,build,diff-check,swm-final}.log`. Independent QA tested pipeline implementation fingerprint `c2ae5c7e52d6eeda7b5cd549ef806e01983b626ad2154469ff76b9bfaebea38a`, recorded in the private run envelope. Source acquisition evidence is separate from synthetic tests and offline success. No full V1 private-input suite was claimed or required; required V2 suite passed without suppressing inherited failures.

### Remaining issues, changed files and handoff

Remaining **Not Verified**: Nudgee physical address/coordinate, real G-NAF matching, real shared-venue coverage, production publication and transactional four-file snapshot. Five non-sampled Clubs deliberately remain not investigated. Recommendation: Owner accept this bounded pilot; a separately approved follow-up may resolve Nudgee, migrate remaining SWM Scope wording/gates or expand coverage. No next task has started.

Final Git state: branch and HEAD unchanged; **4 modified tracked files + 3 new untracked files**, no commit/push/merge/deployment:

- Modified: `scripts/v2/discovery.py`, `scripts/v2/run_pipeline.py`, `data/v2/README.md`, this task document.
- New: `scripts/v2/northside.py`, `tests/v2/test_northside.py`, `data/v2/evidence/northside-geocoding-verifications.json`.
- Ignored local execution evidence/cache/output remains under the paths above. No raw captured source media or private inputs were added to tracked public files.

Stages 0–4 are complete. Stop for Owner acceptance.
