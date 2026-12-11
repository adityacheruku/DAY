# Deferred and rejected review findings

One place for review findings that were not fixed in their PR, so none are lost. Add a row when you defer or reject a finding; close it by linking the fixing PR. Decisions still belong in the [decision register](../governance/decision-register.md); this file only tracks findings.

States: `open` (deferred, must be done before the stated trigger), `rejected` (reason recorded), `closed` (fixed, link the PR).

| ID | Source | Finding | State | Do before | Where tracked |
| --- | --- | --- | --- | --- | --- |
| F-001 | PR #62 R3.1 | `dataclasses.replace()` keeps the settings validation marker | rejected | n/a | Marker guards against accidental hand-built settings, not hostile in-process code. |
| F-002 | PR #62 R5.1 | A 2xx WhatsApp reply without `messages[0].id` is recorded as sent | open | Turning WhatsApp on | #64 |
| F-003 | PR #62 R6 | With phone verification off, the OTP request path still writes a challenge and counts budgets before refusing | open | Turning WhatsApp on, or #61 | #64, #61 |
| F-004 | PR #62 R8 | Nothing proves a catalog was reviewed; only the fixture catalog is blocked | open | Pilot data collection | #64 |
| F-005 | PR #62 R3 | Entry point must build the database connection from the validated `DAY_DATABASE_URL`, with a test | closed | n/a | Entry point PR (`day_backend/server.py`, test `test_database_connection_uses_the_validated_url`) |
| F-006 | PR #62 | No real WhatsApp message sent; Meta pricing unchecked against "no paid services" | open | Turning WhatsApp on | #64 |
