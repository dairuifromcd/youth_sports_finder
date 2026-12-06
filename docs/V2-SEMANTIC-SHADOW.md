# V2 Semantic Shadow Pipeline

This sidecar consumes approved offline captures or the minimized inputs prepared
by an Association adapter. The approved combiner, public projections and map
read their existing snapshots. The Semantic Shadow Pipeline emits private
decisions and keeps address verification, G-NAF matching and publishing in their
existing workflows.

| Stage | Responsibility |
| --- | --- |
| Acquisition and context | Existing Python adapters collect authorised sources. Use a stable Club and Association ID, source URL, original capture/check date, actual access state and independently scoped fragments. The sidecar validates SHA-256, exact UTF-8 quotes and literal HTML hrefs against the supplied source bytes. |
| Semantic analysis | DeepSeek Flash thinking proposes Club/alias/affiliation, official entry type and attribution, junior conditions, and training/contradiction claims. Use one request per unresolved Club context by default. |
| Evidence and policy | Python validates the versioned JSON contract per claim and resolves exact source citations, source and context hashes, link references, date and age consistency, dependent conflicts and duplicate destinations/relations. |
| Review and decision | Independently verified structure supports directory entries and attributable official URLs. The operator reviews uncertain ownership and candidate meaning against source context. The existing P1 Claim Gate assesses new training cases against a separately curated manifest. |
| Output | Stdout is private Shadow Mode output. Cache, API reservations and any explicitly written P1 decision ledger remain under ignored `output/p2b/private/`. |

## Run

Use Python 3.11+ from the repository root. The standard library is sufficient.

```sh
python3 -B -m scripts.v2.semantic_shadow \
  --input output/p2b/private/input.json \
  --reviews output/p2b/private/reviews.json \
  --evidence output/p2b/private/evidence/evidence.json \
  --evaluation-date YYYY-MM-DD
```

The two review/evidence options are optional. On a cache miss, the run still
evaluates independently structured directory/official entries, and reports the
missing semantic response. Set `analyze: false` for a fully structured case.
Use one case per Club per batch and assemble its relevant sources together so
related contradictions can be evaluated together. Inputs may be placed under
`output/` or `data/v2/private/`. Prefer mode-0700 directories for records that
include approved original capture bytes. Redirect stdout to an ignored private
path if retaining it. The default creates no ledger. `--write-ledger` records
only actual P1 decisions in the separate private ledger and reuses the existing
decision keys. Retain separately curated manifests and original source versions
as needed for evidence history.

## Input and evidence

- Input is an object with `schemaVersion: 1` and a `cases` array. A case has an
  `id`, `club: {id, name, associationId}`, boolean `analyze`, and `sources`
  and `links` arrays. Resolve Club/Association identities using the adapter or
  reviewed official directory first. Model-supplied names never allocate IDs.
- A source has `id`, `url`, UTF-8 `body`, its `sha256`, `checkedAt`,
  `access` and boolean `bodyRead`. Use `accessible`, `blocked`,
  `unavailable` or `not_checked`. For unread pages use an empty body and its
  SHA-256. Only an optional, unique, exact `excerpt` is eligible for model
  context. Keep full captures and directory fragments local unless there is
  independently approved handling for a minimal excerpt.
- A link has `id`, `source`, exact source `quote`, actual `url`, `label`,
  `scope`, `method`, `access`, `bodyRead` and `checkedAt`. `href` binds a
  literal anchor in the quoted fragment, with relative URLs resolved against
  the source. `captured_page` binds a reviewed organizational title on a
  capture of the same URL. `targetCheckedAt` is optional and records an actual
  target access check separately from the source capture. An unread Facebook
  destination may retain reviewed ownership. One nearby anchor alone cannot
  determine ownership. For a shared URL, explicitly confirm each Club's scope
  and mark that approved review `shared: true`.
- The independently controlled reviews object is keyed by case ID. A
  `directory` review records `source`, `sourceSha256`, unique exact
  `quote`, `clubId`, `clubName`, `associationId` and optional `aliases`.
  Only populate it after checking the official Association and the Club's
  section. The reviewed directory record survives an unknown junior result.
- `entries` reviews are keyed by link ID. Capture the printed
  `observationHash`, choose `finding: supported` or `reject` and an
  `entryType` for supported entries, and record `basis: official_structure`
  or `independent_review` with a concise `note`. Verify the source,
  section, target ownership and purpose independently. Model-only support
  remains in review. Observations with conflicting attribution or type are
  held together at the Club/destination level.
- Junior eligibility is `eligible`, `ineligible` or `unknown`, with
  separately nullable age limits, student restriction, quoted condition,
  and scope in the versioned candidate contract. Check a proposed Club-level
  status against its original context before listing its `candidateHash`
  under `confirmedEligibility`. Eligibility that is unknown, tied only to a
  program or contradicted remains unknown for the directory. An explicit
  minimum age of 18 cannot support eligibility.
- For training, independently assess the role, Club ownership, activity
  type and exact evidence span. Where appropriate, supply a `training`
  review row with `candidateHash`, `venueId`, `affiliationEvidenceId`,
  `eligibilityEvidenceId` and `trainingEvidenceId` from the separately
  controlled P1 manifest. Python verifies that the candidate citation is
  within the reviewed training span of the same source bytes and URL.
  Evidence and policy decisions come from P1. Venue names and optional address
  text must be verbatim in the quotation. Address text remains unverified
  and carries no coordinate or marker authority.
- A hash verifies correspondence between data versions. The review files are
  operator-controlled trust inputs. Their acceptance does not independently
  prove the meaning of the source text or authenticate the operator. Never
  derive reviews, transfer approvals or the P1 manifest directly from model
  output. Preserve source access and evidence provenance.

## Live use and replay

First review the exact minimized request context and record an independent
transfer approval keyed by case ID with its `contextHash`, a handling `basis`
(`synthetic`, `organizational_facts`, or `approved_excerpt`) and a nonempty
`review` explaining the basis. Add `--live --transfer PATH` only with actual
authorization for the execution and source content. The client has no browsing,
tool calling or file interfaces exposed to the model. URL and
credential-looking/personal-contact data checks supplement the source review.
The transfer approval still needs to account for data that those checks cannot
identify. Provide credentials through the existing environment or Keychain
mechanism.

The default model is `deepseek-flash` with thinking and high effort. Its
default output reservation is 4,096 tokens, with a configurable cap up to 8,192
and a 35-second request timeout. Use `--non-thinking` to disable reasoning.
Use `--max-tokens` only when the approved run calls for a different output
reservation. The client has one bounded retry for transient errors and blank
JSON. A truncated answer is reported explicitly. The fixed experiment ledger
counts all attempted requests including failures/retries, with up to 60
attempts and USD 0.50 conservatively reserved at verified peak rates. These
limits are local, not a provider billing guarantee. Review the official pricing
before subsequent live work. The request timeout applies to socket operations;
there is no background job.

The cache key includes source hashes, wire payload and context, local scope and
source binding, prompt/schema versions and contents, model, documented model
version and the effective mode/parameters. The provider fingerprint and response
model are retained when supplied. If the expected provider fingerprint is
known, pin it with `--provider-revision`. The unpinned alias cannot establish
that the provider has not changed its serving revision since capture. Replay
with the same fixed cache and evaluation date is deterministic. Replay the
historical P2A/P2A.2 non-thinking responses as explicitly historical observations
under their original labels and versions. Their results do not populate the
current thinking cache.

Official [model/pricing](https://api-docs.deepseek.com/quick_start/pricing/),
[thinking](https://api-docs.deepseek.com/guides/thinking_mode/) and
[JSON output](https://api-docs.deepseek.com/guides/json_mode/) documentation.

## Next Association

Prepare the authorized source inventory, scoped directory adapter, privacy
review of model-bound excerpts, and independently reviewed high-risk records.
This implementation has no universal DOM-to-Club mapper. Existing deterministic
HTML extraction and approved source adapters still matter. P3 can exercise a new
Association without changing the semantic contract, but real webpage
processing rights, adapter coverage, independent review effort and coordinate
accuracy require separate verification.
