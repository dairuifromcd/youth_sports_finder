# V2 Semantic Shadow Pipeline

Python prepares inputs and validates exact source bytes, provenance, schema, duplicates and conflicts. DeepSeek Flash Thinking High proposes semantic candidates. Independently reviewed structure supports directory and official link decisions. The offline Claim Gate evaluates training evidence under [V2 Scope](V2-SCOPE.md). Address matching, coordinates and formal exports follow [Data Operations](../data/v2/README.md).

## Offline run

Use Python 3.11+ and the standard library from the repository root.

```sh
python3 -B -m scripts.v2.semantic_shadow \
  --input output/p2b/private/input.json \
  --evaluation-date YYYY-MM-DD
```

Optionally pass `--reviews` and `--evidence`. Use one case per Club and group related sources for conflict review. Cache misses still allow independently supported structured decisions. Use `analyze: false` for a structured-only case. Keep captures, cache and stdout private in ignored directories. `--write-ledger` persists actual P1 decisions separately. Keep the exact source bytes and manifest for replay.

## API defaults and P3 configuration

| Configuration | Model and effort | Max output tokens | Socket timeout | Retries |
| --- | --- | ---: | ---: | ---: |
| Current Semantic CLI defaults | DeepSeek Flash Thinking High | 4,096 | 35 seconds | 1 |
| P3 validated settings | DeepSeek Flash Thinking High | 8,192 | 90 seconds | 1 |

The [CLI](../scripts/v2/semantic_shadow.py) uses the default `p2b` profile and exposes no `--profile` flag. Its token cap is 8,192 and its timeout cap is 60 seconds. A 90-second CLI timeout fails validation. The [Python Settings interface](../scripts/v2/semantic_api.py) accepts `profile="p3"` to permit up to 90 seconds and select the separate P3 budget and ledger. Set `max_tokens=8192` and `timeout=90` explicitly to match the validated settings. The profile alone leaves parameter defaults in place.

Live excerpt use requires execution authorization and an independently approved minimized context. Local Admin runs can send allowlisted independently worded organizational facts under the run authorization and documented processing basis. They record the exact input, source versions and Context Hash. Record approval per case with its exact `contextHash`, handling basis and review. Only then use `--live --transfer PATH` and existing credential handling. Keep full captures, personal data and credentials out of model input. The local attempt/reservation ledger includes retries. It does not establish provider charges.

## Review and replay

- Allocate stable Club IDs from reviewed official directories. Bind each source to its URL, capture date, access state and exact bytes/hash. Bind an official entry to its Club section and exact destination. A nearby anchor alone does not establish ownership.
- Verify junior eligibility and regular-team training against the original context. Keep unknown or conflicting claims in review. P1 training review needs independently curated affiliation, eligibility and training evidence on the same source version. Keep source meaning and transfer approvals under operator control.
- Replay with the same source, schema, prompt, model settings, cache and evaluation date. If the provider fingerprint is known, use `--provider-revision`. Historical non-thinking captures retain their original mode and versions. P3 history uses the original prompt, schema and inputs; a newer schema probe may miss cache.
- For approved Logan captures, `python3 -B -m scripts.v2.pilot_onboard prepare-review` creates a private candidate packet under `output/p3b/`. Review exact Club and link ownership, eligibility and activity before using `scripts.v2.pilot_evidence` to check training through P1.

The previous field-by-field guide and P2/P3 replay notes remain available at Git baseline `3d384e2b25e8ea0b296041ca292d15f5b05f9063:docs/V2-SEMANTIC-SHADOW.md`. Candidate fields are defined by the [versioned contract](../scripts/v2/semantic_contract.json) and the CLI's input validation.

## Source processing for external models

- Public organization facts such as Club and venue names, affiliation, a public venue address and official links may be supplied as minimal, independently worded facts when project authorization, source-access rules and provider terms allow. Keep the source link and retrieval date with the local evidence. A facts-only request can support organization matching. Treat its output as a candidate and record the request as facts-only.
- Original wording, tables, images and PDFs require a documented basis for the specific transfer. Use an applicable licence, rightsholder permission or a clearly applicable exception reviewed for that use. A copyright notice alone does not determine permission, and public access alone does not grant permission. Check access and site terms separately. A short excerpt can still be substantial. For an approved passage, send only the words needed for the decision and record the licence or other basis, conditions, source URL, evidence span, exact context hash and approval. [Australian Attorney-General’s Department guidance](https://www.ag.gov.au/rights-and-protections/copyright/copyright-basics)
- Exclude children’s personal information, personal contact details, credentials and restricted material. Keep uncertain or mixed sources in local review. A platform-hosted form or social post can establish a lead, subject to attribution and access checks. Use an independently worded fact or seek permission if an original passage cannot be cleared.
- Review the provider’s terms for the actual API account and endpoint, including the rights required to submit input and applicable retention, processing location and training use. Record any account-specific agreement relied on. Keep approvals bound to the exact input and use Claim Gate with independent source evidence. [DeepSeek Open Platform terms](https://cdn.deepseek.com/policies/en-US/deepseek-open-platform-terms-of-service.html) · [DeepSeek privacy policy](https://cdn.deepseek.com/policies/en-US/deepseek-privacy-policy.html)

Model claims can bind to an exact source ID or to an exact URL that identifies one source in that case. Whitespace-only normalization can recover a unique quote inside the approved excerpt. Citation offsets and source hashes refer to the original evidence bytes. Independent reviews and their evidence checks retain their exact binding rules.
