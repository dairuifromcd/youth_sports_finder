# Training coverage integration

2026-12-07 · Owner-approved delta from baseline `9d90ca81badb167ccb2f0cbc5b081de5fbe13e39`

The combined snapshot has **5 Associations, 51 searchable Clubs, 49 confirmed relations, 41 confirmed venues and 41 markers**. **27 Clubs (52.9%)** have a mapped venue. All ten Owner-reviewed new relationships were retained. Seven updated Club directory records now show investigated status with matching junior eligibility. Sixteen prior review records are marked resolved. Unresolved venue-specific claims, including Mount Crosby at JBS Arena, retain their status.

Everton Timberwolves uses the Owner-supplied point at −27.35504, 153.03373. The public OSM API returned way 1418902853 version 2, tagged as the Northside Indoor Sports Centre. A point-in-polygon check confirmed the point lies inside the facility footprint. The official Association source supports 20 Cambewarra Street. The map labels the point at property precision. [Association venue directory](https://northsidewizards.com/about-us/venues/) · [OSM feature](https://www.openstreetmap.org/way/1418902853)

The integrated coordinates retain source, precision and licence per feature. The five selective OSM points are an attributed, one-off small extract. The application already displays combined coordinate attribution. The input uses points only. It carries the ODbL links and includes neither OSM geometry nor tiles. PLS and Moreton Bay markers retain CC BY 4.0 provenance. The Wikipedia and Wikidata points carry their respective CC BY-SA and CC0 source metadata. The nearby Logan Bayliss Park parcel is excluded in favour of the named, mapped indoor sports property. [OSM attribution](https://osmfoundation.org/wiki/Licence/Attribution_Guidelines) · [OSM substantial-extraction guidance](https://osmfoundation.org/wiki/Licence/Community_Guidelines/Substantial_-_Guideline) · [Moreton Bay copyright](https://www.moretonbay.qld.gov.au/Council/Governance/Copyright) · [Queensland PLS](https://www.data.qld.gov.au/dataset/property-location-service)

Version 4 pins new per-Association projections for the four changed inputs. The original inputs and their provenance are retained. Rebuild the previous combined state with the archived version 3 manifest and an isolated output. [Data Operations](../data/v2/README.md)

## DeepSeek recovery

| Check | Result |
|---|---|
| Keychain and Semantic API | **Pass** with approved execution. The restricted Keychain lookup returned code 44. The same account/service under approved execution returned a credential. The existing Semantic API returned HTTP 200 on one synthetic case, with 1,605 input and 73 output tokens. Estimated peak-rate cost USD 0.0005691. |
| Worker worktree and Runner | **Pass**. The two untracked files are the Phase 1 source-classifier experiment and its tests, both expressly protected by the existing Runner. Offline preflight passed with those files present. All 28 offline Runner tests passed. |
| Worker real probe | **Pass**. One read-only synthetic Runner invocation returned the expected probe content, confirmed clean exit and recorded zero file changes. Usage was 28,508 input tokens, of which 22,400 were cached, and 400 output tokens. Estimated peak-rate cost USD 0.0024468. |
| Total spend | Estimated USD 0.0030159 at documented peak rates. Provider invoice **Not Verified**. The two probes sent synthetic input. |
| External processing of real webpage passages | **Not Verified**. Source-by-source transfer approvals remain outstanding for the passages used in the coverage round. The source policy now covers facts-only use, licensed or otherwise approved excerpts, sensitive material and provider terms. |

[Source processing policy](V2-SEMANTIC-SHADOW.md#source-processing-for-external-models) · [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/)

## Formal validation

**Pass** for 187 Python V2 tests and nine application data tests. Two offline rebuilds matched the committed projection files byte for byte. Rebuilding approval version 3 also matched the previous formal exports byte for byte. The delta comparisons verified all earlier relationships, evidence and marker geometries, seven synchronized directory rows and all original review IDs. G-NAF remains **Not Verified**.
