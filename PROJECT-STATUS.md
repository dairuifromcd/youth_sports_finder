# Youth Sports Finder — Current Status

Updated: 2026-12-31

## Start here

- Read AGENTS.md and this file, check the actual Git branch, HEAD and working tree.
- Use [V2 Scope](docs/V2-SCOPE.md) for product/data policy. Read other documents only as needed.
- Discuss, implement and verify one milestone in the same project conversation. Update this file before handoff.
- Codex implements directly by default (Sol Medium for routine work, Low for simple tasks, High as needed). Delegate to DeepSeek Coding Worker only where the expected total effort is lower and authorization exists. This routing supersedes the older Effort/delegation sentence in .codex/WORKFLOW.md; its risk-based verification and safety rules remain in effect.

## Current milestone — M3 Parent Search Experience (ready for discussion)

- Branch: `feature/m2-local-admin`. M2 closeout was tested against working-tree base `df8a835`. Owner authorized committing and pushing the M2 fixes, tests and handoff documents to the current branch before starting M3. Verify actual HEAD and remote branch; preserve pre-existing untracked Worker experiments. No merge or deployment authorized.
- Formal data snapshot (2026-12-07): 5 Associations, 51 Clubs, 51 confirmed training relationships, 43 markers, 28 mapped Clubs.
- M1: Greater Brisbane basketball directory and map implemented.
- M2 closed 2026-12-31: **Owner accepted Partial Pass** with the known directory-layout limitation. Automatic local saving, actionable review, manual protection, recovery, real Association/Club/existing training saves and real QSCF controls passed. 64 Admin, 196 V2 Python and 9 frontend checks, lint and build passed in the tested working tree. No paid calls during closeout; formal data unchanged.
- Deferred M2 limitation: Red City Roar's generic Contact club anchor could not be bound to Bayside Basketball. Independent Bay View State School training evidence and real QSCF location passed; automated new venue discovery to saved new marker and actual Map Preview remain Not Verified. Keep the original results; improve layout handling during Greater Brisbane coverage work when justified. Do not reopen M2 or extend Admin as a prerequisite to M3.
- Network: Work Mode permits managed proxy HTTP but restricts direct DNS/socket access; the existing Collector requires pinned public-IP TLS. The separate local CLI session (Sol Low) verified real connectivity. Use App + Sol Medium for routine M3 development and offline tests. For actual direct-network acquisition only, use an authorized local CLI session. Preserve the Collector's security checks.
- Evidence and exact slot IDs: [M2 result](docs/M2-LOCAL-ADMIN-RESULT.md); operations: [Data guide](data/v2/README.md).
- M3 next: discuss and agree the user experience and acceptance criteria before implementation. Current search is substring-based across Club names and confirmed venue fields; `4115` and `Parkinson` returned no matches in the formal snapshot. A suburb/postcode-centered proximity search, distance presentation, mobile map/list usability and official Club links are proposed priorities. Keep static architecture and basketball-only Scope. Decide coordinate source/licence, search radius, ambiguity/fallback and location permission before implementation.

## Proposed next milestones (discuss before implementation)

1. M4 — Greater Brisbane MVP: prioritize useful coverage, local-to-formal export, release checks and Owner-authorized publication.
2. M5 — Validate with real parents, then decide on Queensland expansion and business model.

## Workflow trial

For the next three actual development tasks, record elapsed time, observable Codex allowance changes (if available), Owner interventions and accepted outcomes. No new tracking tool. Do not invent usage metrics.

Trial task 1 (2026-12-31): workflow handoff and M2 closeout implemented directly, no Coding Worker calls or paid requests during closeout. Local regression acceptance passed. Owner ran two separate CLI acceptance rounds with Sol Low because Work Mode could not support direct networking; shared documents successfully transferred context and results. Owner accepted closure as Partial Pass. Codex allowance and total elapsed time not measured. The managed workspace refused edits under .codex, so AGENTS.md and this file explicitly supersede the old Effort/delegation sentence while retaining all risk-based verification rules.

No commits, merges, pushes, deployments or paid calls without explicit authorization. Retain existing scope and risk-based verification.
