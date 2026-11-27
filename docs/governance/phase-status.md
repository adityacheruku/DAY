# Current phase status

**AP-020: B02 eligibility (18+) and public-age proposal prepared for Codex Cloud independent review and human decisions. B01 pure-domain work (S1–S4/I1) is accepted and merged on `main` (`91450e6`; checkpoint `08a7561`).**

[TASK_SPEC](../../TASK_SPEC.md) is the active execution/recovery contract; it carries the B01-S4/I1 acceptance checkpoint (`08a756100fca97fe5ac38ee0404460b3c04cdd0b` on `checkpoint/b01-s4-i1-accepted`) and active B02 proposal scope (`AP-020`).

## Active work

- **B03 Auth, Phone Linking & Recovery Proposal (`AP-022`):** [b03-auth-phone-linking-proposal.md](../product/decisions/b03-auth-phone-linking-proposal.md) specifies Google + mandatory mobile OTP onboarding, no-auto-merge linking (`L1`), challenge-bound step-up freshness, lost-SIM `PHONE_REVERIFY_REQUIRED`, Stage-1/Stage-2 disclosure rules, unresolved automated recycled-number reassignment boundaries (with disclosed phone-only OTP risk), India TCCCPR 2018 + 2025/2026 (incl. Third Amendment Regs. `2(h)`/`2(l)`) prerequisites, NIST SP 800-63B-4 OTP budgets, and an evaluated optional Standard Play Integrity pre-gate while modeling B02 eligibility as an unresolved dependency. `D-022` remains **Blocked** and `D-023` **Deferred**; revised PR #15 head (`B03-C1`–`B03-C5`) awaits Codex Cloud independent re-review.
- **B02 Eligibility & Public-Age Proposal (`AP-020`, `AP-021`):** [b02-eligibility-public-age-proposal.md](../product/decisions/b02-eligibility-public-age-proposal.md) records the human confirmation of **India** as initial MVP launch region (`AP-021`, `D-015` region scope only) and resolves Codex Cloud findings `B02-R1`–`B02-R8` and `B02-N1`–`B02-N6`. It recommends **deferring `D-020` method selection/activation** pending bounded India research (`1A`/`1B`) and `G-04` standard decisions, and withdraws `C2` as default public-age missed-confirmation policy pending `D-021`/`G-06`. `D-020` and `D-021` remain **Blocked**; Codex Cloud independent re-review is pending.
- **B01 Domain Core (Completed baseline):** S1–S4 and I1 pure-domain evaluators/tests are accepted and merged at `91450e631b5dc8f7f3c89f20294bdc84e58dc5e2`. Pure sequential tests do not establish durable uniqueness, database concurrency, or atomicity.

- Completed baseline: B06–B12 and B01-S1 accepted. B01-1 through B01-7 policy approved under AP-014.
- Documentation [PR #9](https://github.com/adityacheruku/DAY/pull/9) conditionally merged under AP-017 at `4d8e8439e1842669b88e4344f500a002d8874ea8` after verifying exact head `3369d05fa708df390c4cebe8ca5ff120e288294c`, base main `b296199c9cf7a235f77f261547991f7923278022`, open/mergeable/clean state. Fetched remote main contains reviewed head and identical tree.
- Current preparation: Manager owns one plan/shared governance/report; Backend, Data and Quality supply scoped read-only recommendations in detached worktrees at merged baseline; Backend/Data specialist+architecture/Quality and distinct independent review completed with no actionable findings. Consolidated contract is ready for human batch approval.
- [Decision register](decision-register.md) is the decision log; [milestone completion report](../development/reviews/b01-domain-core.md) records concise evidence/findings. [Backlog](../development/task-backlog.md) tracks state.
- Frozen OpenAPI SHA-256: `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`; unchanged on reviewed/merged tree. No executable changes or new runtime tests during preparation.

## Blockers and next action

[Reviewed preparation PR #10](https://github.com/adityacheruku/DAY/pull/10) merged at c72e5e7. Separate approval is still required for S3/S4/I1. Authentication, UI, persistence, migrations, API endpoints and frozen OpenAPI remain excluded. D-020–D-023 eligibility/identity/phone blockers are unchanged; these pure evaluators do not resolve them. Database concurrency/uniqueness/atomicity requires separate persistence authorization and evidence. CI activation/spending/deployment remain gated.

At session start read AGENTS, this file, decision register, active plan and relevant domain specifications only; read historical evidence only when needed. Previous detailed phase snapshots remain in Git history and linked [S1 evidence](../development/reviews/b01-s1.md)/[S2 proposal evidence](../development/reviews/b01-s2-proposal.md). Preserve history; do not re-request existing approvals or infer new ones from reviewer acceptance.
