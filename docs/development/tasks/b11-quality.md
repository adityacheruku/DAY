# B11 foundation quality and contract checks

AP-011 authorizes B11 after human acceptance and verified merge of B10. Medium risk, Moderate capability requested with inherited execution. Read AGENTS, phase status, decision register, backlog and B07–B10 evidence.

| Role | Isolated worktree | Write ownership and acceptance |
| --- | --- | --- |
| Quality | /workspace/day-b11-quality | Only backend/foundation_tests/test_contract.py and test_boundaries.py. Safe local YAML structure validation, negative cases, frozen byte hash and checks for module/dependency/source boundaries. |
| Android | /workspace/day-b11-android | Only android/tests/test_scaffold_apk.py. Focused host-side tests of a built debug APK's launcher, SDK levels and permissions using the approved SDK aapt. Run wrapper, assemble, lint and artifact tests locally. |
| Backend | /workspace/day-b11-backend | Read-only tracked files. Verify exact locked default sync, no test-only dependency leakage, existing HTTP suite and real loopback health and rejection behavior. |
| Infrastructure | /workspace/day-b11-infra | Only backend/pyproject.toml, uv.lock and README.md. Opt-in quality group with pinned PyYAML 6.0.3 and commands for both new suites. Preserve prior locks and workflow security. |
| Independent Reviewer | /workspace/day-b11 | Read-only review of integrated candidate, negative cases, scope and actual evidence. |
| Manager | /workspace/day-b11 | Assemble reviewed candidate, record checks and findings, update governance and open unmerged PR. |

No frozen OpenAPI edits or external reference fetches. Target structure checks on malformed YAML, invalid document shape, duplicate operation IDs, invalid path parameters and unresolved local references. The checks do not implement or verify proposed API behavior. Verify repeatable runs in exact B06 tooling, default and optional dependency separation, and non-runtime Android boundary behavior. Existing CI workflows remain untouched. Do not set the enable flag or dispatch hosted jobs.

Workers commit only assigned paths and do not push. No product code, identity, schema migrations, production deployment, B12 or extra spending. B11 ends at a reviewed PR awaiting human merge approval.

## Handoff

The final candidate passed 17 foundation tests twice, three APK metadata checks and the existing ten HTTP tests. Independent review closed B11-R1. See the [execution and review evidence](../reviews/b11-quality.md). The PR awaits human merge approval.
