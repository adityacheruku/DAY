# Review record — <review ID>

| Field | Evidence |
| --- | --- |
| Review ID / date | Stable ID and date |
| Task / output references | Contract, decisions, reports and artifacts |
| Reviewer identity / role | Distinct execution identity; specialist domain if relevant |
| Independence | Separate implementer/reviewer or disclosed limited separate pass |
| Capability tier / dispatch model | Requested tier and known dispatch; actual model only if exposed |
| Risk / approval IDs | Risk classification, current authority, required human gates |
| Reviewed baseline | Commit/diff where valid, otherwise file hashes/manifest and allowlist |
| Checks | Independent commands/methods, results and limitations |

## Review checklist

- Task scope, file ownership, current authorization and proposal/approval distinctions.
- Architecture, reviewed contracts, correctness, concurrency, privacy/security and data minimization.
- Focused test quality, failure modes, dependency/performance risks and simplicity.
- Claims match evidence; unavailable tools, model identity, persistence and independence disclosed.

## Findings

| Finding ID | Severity | Evidence/file | Required action | Owner | Disposition and verification |
| --- | --- | --- | --- | --- | --- |
| <ID> | Blocker / High / Medium / Low | Reproducible evidence | Concrete correction | Assigned role | Open / corrected awaiting verification / verified / deferred with authority |

## Recommendation and closure

- Recommendation: accept / changes requested / blocked; not human approval.
- Blocking findings and open risks:
- Recheck evidence and unresolved limitations:
- Closure owner: Manager; record backlog/phase references after verification.
- Human decisions still required, including next-phase authorization:
