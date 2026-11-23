# Accepted baseline persistence and orchestration verification

Date: 2026-11-23. Authority AP-004/AP-005; Manager `/root`. Phase 2A is human-accepted. This is bounded repository/documentation verification, not Phase 2B.

## Baseline preservation

Before mutation, all 49 accepted files were hashed and archived locally. Initial commit `6f8dc8793b2a063c70ffe449308f5be7cc8726cc` on `main` contains exactly those 49 paths. Each committed blob and original working file matched its pre-mutation SHA-256; `git fsck --full` passed. The original Phase 2A manifests/reviews remain unchanged historical evidence at that commit.

Frozen OpenAPI SHA-256 remains `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`.

## GitHub access observations

- Git and gh are installed. Connector and scoped-network CLI authenticate as `adityacheruku`; no token value was printed or stored.
- Default sandbox CLI could not connect to the proxy. A scoped network-enabled retry successfully queried the authenticated login; this is a client/network check, not repository permission.
- The connector lacks repository creation. Authorized CLI private creation attempt failed with GitHub “Resource not accessible by integration (createRepository)”; no repository was created by the agent.
- User supplied `https://github.com/adityacheruku/DAY.git`. Connector/API and CLI metadata lookup returned 404; authenticated Git ls-remote returned 403, “Write access to repository not granted.” A private repository can be hidden by missing access. Its private visibility, contents and write permission are not verified.
- User action requested: grant the connected ChatGPT/Codex GitHub app DAY access and reconnect if needed; never send tokens in chat. No push, remote commit, private visibility or remote durability is claimed while blocked.

## Orchestration verification

Pending actual isolated worker execution and independent review. Logical role definitions alone are not verification. Final record will identify commit/branch/worktree, changed files, worker/reviewer identities, checks, limitations and integration evidence.
