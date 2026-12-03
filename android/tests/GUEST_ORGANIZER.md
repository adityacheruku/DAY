# Guest request → organizer acceptance → confirmed seat

This batch adds the organizer inbox to the existing connected app. It uses existing
authentication, request creation and atomic approval services. Only the organizer
can list requests or accept them. Pending requests reserve no seats; acceptance
confirms one guest place. Guests see approval after refreshing or signing in again.

## Manual check

Use a **disposable Android emulator** selected explicitly by its ADB serial.
The runner installs the debug APK and resets this app's debug session between the
two fictional accounts. It creates and removes its own PostgreSQL cluster; it does
not connect to an existing database. Requires native PostgreSQL binaries, the
backend virtual environment with the locked `postgres` group, and Android SDK.

From the repository root in PowerShell (adjust SDK, PostgreSQL and serial paths):

```powershell
$env:ANDROID_HOME = 'C:\Users\saiad\AppData\Local\Android\Sdk'
rtk proxy .\backend\.venv\Scripts\python.exe android/tests/run_guest_organizer.py --postgres-bin 'C:\Program Files\PostgreSQL\17\bin' --serial emulator-5554 --manual
```

The runner prepares two accounts with the existing onboarding and backup-code
requirements, signs them in through Android using development OTP plus recovery
codes, then pauses for these actions:

1. Guest: open **The Glass Comet → Express interest**. Expect **Pending** and
   “Awaiting organizer approval. No place is reserved.”
2. Host: open **My activity → The Glass Comet → Review requests**.
   Expect Guest One's pending request, showing name and age only.
3. Host: tap **Accept request**. Expect **Seat confirmed**, one confirmed place
   and zero available places. No second acceptance action is offered.
4. Guest: sign-in/readback shows **Approved** and “Your guest place is confirmed.”

The runner also checks duplicate acceptance and fresh backend readback. It records
only result metadata and meetup screenshots under `android/review-evidence/guest-organizer/`;
sign-in hierarchy dumps, OTPs, recovery codes and tokens are not retained.
Omit `--manual` for automated UI actions, or omit both `--serial` and `--manual`
for API-only verification.

The APK alone does not start a backend. The ordinary launcher remains fail-closed
when production authentication/server configuration is absent. This runner uses
the explicit debug activity and a loopback server through ADB reverse.

## Verification boundary

The executed API report is [verification.json](../review-evidence/guest-organizer-api/verification.json).
Exact checks, build provenance and independent-review closure are recorded once
in [TASK_SPEC.md](../../TASK_SPEC.md).

Device/manual mode is supplied for the owner to run; it has not been executed in
this batch because the local emulator reports insufficient disk space. No device
journey, 200% layout, TalkBack, real SMS/WhatsApp or production-readiness pass is
claimed. The existing authentication/recovery launch blockers remain outside scope.
