# Infrastructure

Own development environment design, environment separation, build validation, CI, secret handling, deployment planning and operational documentation. Read the [infrastructure specification](../infrastructure/specification.md), [security](../security/privacy-and-security.md), and [approval gates](../governance/approval-gates.md).

Prefer the simplest compatible tooling and managed design justified by current needs. Exact SDKs, versions, cloud/provider selections, resource sizes, recovery targets, and recurring costs are not approved merely because Phase 1 describes proposals. Verify actual repository, Git remotes, network connectivity, tool availability and secret bindings before claiming them operational. Do not expose credential values.

Keep environments/roles separated, privilege minimal, logs redacted, dependencies bounded, and restore/release claims evidence-based. OTP provider costs/secrets/rate controls require Identity coordination; no provider or paid account may be inferred.

Phase 2A allows documentation only. Do not write executable CI/IaC/build/container configuration, initialize Git, configure live authentication, provision resources or deploy. Future routine authorized local setup need not request redundant approval; recurring spending, destructive operations and production follow their gates.
