# Delegation protocol

## Assign

1. Manager inspects requirements, current phase, [decisions](../governance/decision-register.md), backlog and [approvals](../governance/approval-gates.md).
2. Decompose each approved milestone into 3–5 bounded tasks. Persist concise [task contracts](task-template.md) as sections of one milestone plan: one responsibility, exact files, dependencies, risk, output, acceptance and checks. S3/S4 require reviewed contracts before implementation.
3. Verify prerequisites/approvals, choose a domain worker and [capability tier](model-routing.md), record actual execution identity, and reserve review.
4. Allocate exclusive file ownership. Prefer isolated worktrees/branches when actually available. Without Git use content manifests, disjoint files and serialized shared edits. Do not claim unavailable isolation.

Default one worker, at most two simultaneous implementation workers. A reader/reviewer may inspect integrated files, but no two workers write the same file concurrently. Explicitly hand off ownership before corrections/integration. Manager alone edits shared phase/register/backlog; each worker may edit its assigned report artifact.

## Execute and report

Worker reads only active/relevant inputs, implements authorized scope in its isolated worktree, performs focused task checks and returns a concise message (commit, paths, checks/results, findings/blockers). Manager records material evidence once in the milestone completion report; do not generate repeated worker report documents. Stop the dependent action if authority or a required decision is missing; report it instead of inventing policy. Raise necessary contract changes before implementation. Credentials/personal content must not enter reports.

If tools or mode prevent a worker write, it supplies read-only recommendations. Manager can integrate authorized documentation while recording the fallback and actual author. Do not claim the worker implemented or that a policy changed its instruction hierarchy.

## Review and correct

| Risk | Required evidence |
| --- | --- |
| Low | Relevant local checks/static formatting verification and Manager review |
| Medium | Checks, distinct independent reviewer and integration verification |
| High | Checks, specialist/domain and architecture review, plus human approvals where a gate applies |

Use [review template](review-template.md). Reviewer cannot silently approve its own implementation. If separate execution is unavailable, label the separate review pass and its limited independence. Findings have stable IDs/severity, evidence, correction owner and disposition. Worker corrects only its scope; reviewer verifies actionable closure.

## Milestone approval boundary

AP-017 adopts this workflow; it does not authorize an unreviewed implementation batch. Obtain human approval of the first consolidated contract. Once a batch is approved, execute all reviewed tasks within its boundary without intermediate human approval, including routine corrections. Always stop affected work for new sensitive product decisions, privacy/public contract changes, destructive migrations, spending or production deployment; continue unaffected authorized work.

## Integrate and persist

Manager verifies allowed files, evidence, correction closure and integration. Run integration tests after combining changes, close blocking findings through independent risk-based review, and submit one reviewed integration PR per milestone for human acceptance. Maintain one concise plan, existing decision register and one completion report. Only then mark the task done and update [backlog](../development/task-backlog.md), [phase status](../governance/phase-status.md), blockers and approval references. Partial work remains blocked/in review with a next action. At session end save/read back the actual records and distinguish local files from commits, remote persistence and runtime verification.

Phase 2A stops at human review; Phase 2B is not authorized by a completed task or reviewer acceptance.
