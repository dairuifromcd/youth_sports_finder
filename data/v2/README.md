# V2 Data Operations

Product and evidence policy live in [V2 Scope](../../docs/V2-SCOPE.md). The app reads the committed [combined projection](../../public/data/v2/combined/pilot.json). Current counts and coverage limits are in the [combined summary](../../public/data/v2/combined/summary.json).

## Rebuild the approved snapshot

From the project root, use Python 3 and its standard library. Rebuild to a separate project-local output for comparison.

```sh
python3 scripts/v2/combine.py --output output/combined-check
```

`npm run data:combined` writes the formal combined directory. The [current manifest](inputs/associations-v2.json) pins approved per-Association projections and provenance. Rebuilding needs neither source acquisition nor private caches. The combiner validates input checksums, IDs, evidence classifications, references and attribution. It stages and validates the output before replacement. If a crash leaves `combined.previous`, inspect and recover the reviewed prior directory before retrying. Use `--config data/v2/inputs/associations-v4.json --output output/combined-v4` to rebuild the pre-Brisbane-coverage snapshot. The [version 3 manifest](inputs/associations-v3.json) retains the first five-Association snapshot. The [legacy manifest](inputs/associations.json) retains the earlier three-Association snapshot.

Counts distinguish source venue records, retained entities, accepted training venue identities, mapped venues and coordinate-grouped markers. Equal names or approximate coordinates alone cannot establish a shared physical venue. Approved identity matches require agreeing physical identity and address, independent address sources and matching coordinate provenance. Unresolved cases go to review.

## Collection and checks

For authorized acquisition or pipeline tests, use Python 3.10+ and project-local dependencies.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r scripts/v2/requirements.txt
npm run pipeline:swm -- --offline
npm run test:v2
```

`--offline` needs the original local cache and preserves capture dates. The normal online command reuses bounded seven-day cache entries. `--refresh` refetches and may invalidate hash-bound reviews. For a scoped acquisition use the options in [run_pipeline.py](../../scripts/v2/run_pipeline.py). Keep new captures and projections separate from approved snapshots. A systematic discovery failure must preserve usable outputs. Record source versions, reviewed transformations and unresolved reasons.

Raw bodies, source attempts, detailed evidence, private contact data and address indexes stay in ignored private directories. Public exports contain minimized organization and venue facts, source links and dates, precision and applicable attribution. Reviewed internal attestations under `evidence/` bind source URL/hash, Club and official parent. OCR or PDF extraction supplies candidates; review mixed media in its original context. Re-review changed evidence before updating bindings.

## Geocoding

Verify a physical address separately from the training relationship. Exact offline G-NAF takes priority where available. Official school, sports or open property sources can support labelled fallback points. Keep ambiguities in review. Approximate campus/property points must carry their actual source, precision and attribution.

**G-NAF remains Not Verified** for real matching. An approved local CSV can use `address,suburb,state,postcode,longitude,latitude,gnaf_pid,source_url,release`, with `--gnaf-csv` and `--gnaf-index` for a reusable local index. Keep both private and obtain separate authorization for any download. Synthetic tests do not establish real matching. Verified open-address handling and observed results are documented in the [QLD PLS integration result](../../docs/QLD-PLS-INTEGRATION-RESULT.md) and [SWM geocoding result](../../docs/SWM-GEOCODING-COVERAGE-RESULT.md).

## Shadow review and history

Run `python3 -B scripts/v2/claim_gate.py --claims PATH --evidence PATH --evaluation-date YYYY-MM-DD` for offline candidate review using an independently curated manifest and exact source versions. Its private decisions do not update formal data. See [Semantic Shadow](../../docs/V2-SEMANTIC-SHADOW.md) for model candidates and replay.

Historical SWM, Northside and Ipswich procedures and results in the previous version of this guide remain available at Git baseline `3d384e2b25e8ea0b296041ca292d15f5b05f9063:data/v2/README.md`. Refer to the [SWM MVP result](../../docs/SWM-PIRATES-MVP-RESULT.md) and [discovery coverage result](../../docs/TRAINING-DISCOVERY-COVERAGE-RESULT.md) when investigating those runs.

## Local Admin

Real Data keeps the authoritative manual changes and local approvals in `data/v2/admin-store/real/state.json`, independent of runtime output cleanup. First startup imports a verified legacy snapshot from `output/admin-real/` when one exists. Keep the legacy copy until the new snapshot has been checked. Test Data uses `output/admin-test*`. Live Validation requires a unique slot and uses `output/admin-live-<slot>`. It reads the public seed and writes only within that disposable slot. The state file bundles the automation baseline, manual history, Review Queue, run history, approved projections, and a SHA-256 manifest. Each approved revision preserves the preceding state in `approved-previous.json`. If recovery is needed, stop the Admin server for that environment and run `npm run admin -- --recover-previous`. Recovery validates the previous manifest and preserves the current file as `recovery-backup.json` before restoring. Keep that backup before attempting a second recovery.

Use Map Preview or the local `/api/export/pilot.json`, `/api/export/summary.json`, `/api/export/review.json` and `/api/export/venues.geojson` endpoints to inspect the approved projections. The published website stays on the committed Combined data. Together these outputs and their local manifest form the boundary for M4 publication work.

### Reviewed automation intake

Real Data Automation accepts an independently reviewed, locally prepared Semantic Shadow packet. The input is `data/v2/admin-store/real/private/automation-intake/<key>/packet.json`, where `<key>` is SHA-256 of the UTF-8 Association ID for an established Association, the normalized official URL for URL discovery, or the lowercase name with punctuation replaced by spaces for name discovery. The runner matches the submitted Association and rejects older material for established Associations.

The JSON object contains `schemaVersion: 1`, a public-schema `association` record, the Semantic Shadow `batch` and independent `reviews` map. Optional `evidence` holds the Claim Gate manifest with raw bodies under sibling `evidence/`. Optional `locations` uses existing geocoding verification records with `addressSha256` and `coordinateSha256`. Put their captured responses in sibling `location-cache/<sha256 of exact source URL>.json` as `{url, checkedAt, sha256, html}`. The runner checks ordinary training evidence separately from address, coordinate identity and attribution. Keep all packet material outside public export directories. See [Semantic Shadow](../../docs/V2-SEMANTIC-SHADOW.md) for case and hash-bound review fields.

Leave paid analysis unselected to process structured evidence and cached analysis. With paid analysis selected, an exact-context `transfer` review in the packet must also authorize the excerpt. The runner uses DeepSeek Flash Thinking High, 8,192 output tokens, a 90-second socket timeout and up to 100 attempts per Association including retries. The editable USD 1 default is an estimated reservation budget. Association caches and per-job usage ledgers are under Admin-private `semantic-api/`. Cancelling stops new model attempts. An in-flight request can finish and incur usage. Usage shown in Admin is an estimate.

### Live investigation and review

Enable public collection in Automation and enter an Association name or official URL. Enter an optional Club name to focus on one directory entry. Otherwise later runs prioritize Clubs the Admin has yet to examine. The bounded Collector checks Basketball Queensland's registry and follows approved Association directory, sitemap and Club links under robots and public-network restrictions. Review Queue shows minimized captures and exact source and candidate bindings. Verified results save automatically. Confirm an unsettled fact to save eligible changes directly, or reject it to keep it out of the data. An independently confirmed end to regular training can save a historical status change. A failed or incomplete lookup never authorizes deletion.

Paid live investigation uses the run opt-in and budget. The live path transmits only independently structured organization facts with source and context proof retained under Advanced Details. Original text stays local unless separately authorized under the source-processing policy. Simple requests disable thinking. Complex authorized requests can retry one truncation with thinking disabled, within the existing ledger. Advanced Details retains eligible retry controls for previously authorized exact inputs. Training confirmation still requires independent affiliation, junior eligibility and ordinary training evidence through Claim Gate. Verified training can be saved with location pending. Location uses the existing approved point when the training relation binds to an existing venue. For new venues with a bound physical address, the Admin can reuse a unique approved point or query the official Queensland school and QSCF services. The school adapter covers reviewed campus identifiers. Reviewed local packets can also supply independently verified coordinates.

Start a disposable live session with `python3 -B scripts/admin/server.py live --test-slot Review1` and open http://127.0.0.1:8767. Use a fresh slot, authorize only the intended sources and leave paid analysis unchecked unless the excerpt is cleared.

With Real Admin stopped, `npm run admin -- --backup` saves a checksum-verified local checkpoint as `backup.json` beside the authoritative state. `npm run admin -- --restore` restores it while preserving replaced bytes as `recovery-backup.json`. Keep private backups separate from the repo and securely copy the durable directory before system maintenance if evidence bodies for pending reviews need to be retained. The JSON backup preserves the state and approved projections, including manual history. Captured files referenced by pending training reviews remain in the durable private directory.
