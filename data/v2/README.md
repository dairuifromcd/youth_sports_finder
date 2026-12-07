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
