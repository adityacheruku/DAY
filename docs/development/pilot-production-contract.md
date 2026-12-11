# Pilot production composition task

The 2026-12-11 rollout plan authorizes a bounded offline composition implementation. Use existing auth and PostgreSQL adapters; no activation, secrets, paid services, deployment or migrations.

Backend owns `backend/day_backend/production.py` and `backend/tests/test_production.py` in isolated `/workspace/day-pilot-create`. Manager owns governance and integration. Keep all other paths read-only. Implement an injectable application factory that accepts explicitly supplied production dependencies/configuration, fails closed for missing required components, excludes dev routes and synthetic catalog defaults, and performs no network, DB, migration or provider activity during import/factory construction. Reuse existing auth/meetup routers and authorization. No real provider credentials, transport endpoints or policy defaults. Production catalog and provider activation remain separately gated.

Acceptance: tests demonstrate missing inputs fail, synthetic defaults/dev routes are excluded, explicit dependencies reach existing application wiring, and factory construction has no external effects. Run focused and default backend tests where feasible. A separate independent reviewer reviews actual diff, failure behavior, dependency boundaries and evidence. Do not merge or deploy without required review.
