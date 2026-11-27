# Debug-Only D02 Withdrawal Journey — Verification Evidence (`PR #16`)

## Provenance & Toolchain

- **Prior reviewed commits:** `aac6b9cba35f69b6b1d65df8a8856e9e11066538` (master), `c512c221271e9dfe189a63c6d5bd49618d77c311` (initial journey), `1522f3f4383a9c83262db1f6f2e9592e85a3e391` (`R1`–`R5` code/harness), `510596eb68297e75d0580bd84d13e1d5865c9b9f` (prior evidence head).
- **Current source & harness commit:** `10e5abf61a908a067fe7957100e3c995b9b41b7d` (`debug/d02-journey` stacked from `main` `91450e631b5dc8f7f3c89f20294bdc84e58dc5e2`; fixes `PR16-C1`–`C4`).
- **Harness script SHA-256 (`android/tests/run_d02_journey.py` at `10e5abf`):** `e0dacac2f7b834aa31c5c4fb841c0b26d10b7dbcfb50b28fdcf5ec920be905ce`
- **Evidence commit:** separate documentation/evidence commit adding refreshed `android/review-evidence/d02-journey/**` and `TASK_SPEC.md` updates without modifying code or harness.
- **Debug APK artifact (local build at `10e5abf`, freshly installed for evidence run, not committed):**
  - Path: `android/app/build/outputs/apk/debug/app-debug.apk`
  - Size: `11,608,970` bytes
  - SHA-256: `f44926b10bfb15bf914e490dda7e980d425a85b8a69e388b33db7fc089968c53`
  - Installed binary provenance: `verified_fresh_install_of_recorded_apk` (omitted `--skip-install`; `--skip-install` explicitly labels provenance `unverified`).
- **Build & lint environment:** Eclipse Temurin JDK `17.0.15+6` (JVM target `17`; Cloud already verified pinned `17.0.21.1+2`), Gradle `8.13`, `compileSdk 36`, `targetSdk 36`, `minSdk 26`, Build Tools `35.0.0`.
- **Emulator environment:** `emulator-5554` (`Pixel_6a`, Android `13` / API `33`, `1080x2400`, `420 dpi`, `48 dp = 126 px`); font scales `1.0` (`100%`) and `2.0` (`200%`), restored cleanly on exit.

## Executed Commands & Results (`10e5abf`)

- `python -m py_compile android/tests/run_d02_journey.py`: **passed** (exit `0`).
- `python tests/run_d02_journey.py --help` and `python tests/run_d02_journey.py --self-test-only`: **passed** (exit `0`; negative tab regression confirmed `assert_selected_tab(nodes, "My activity")` raises `AssertionError` when `Discover` is `selected="true"`).
- `.\gradlew.bat :app:assembleDebug :app:lintDebug :app:testDebugUnitTest --console=plain`: **passed** (exit `0`; `:app:lintDebug` reported `0` errors and `4` warnings: `GradleDependency`, `ModifierParameter`, `DataExtractionRules`, `MissingApplicationIcon`; `:app:testDebugUnitTest` reported `NO-SOURCE`).
- `python android/tests/run_d02_journey.py` (fresh install on `emulator-5554`): **passed** (exit `0`, `ALL_HARNESS_CHECKS_PASSED`; exercised `Confirm -> Unknown -> Check #1 -> Still pending -> Check #2 -> Still unknown -> Check #3 -> Still pending -> Check #4 -> Confirmed withdrawn` with `sentWithdrawalCount == 1`, verified terminality across navigation away/back, verified process-loss reset via `am force-stop`, verified `Back`/`Keep request`/scrim dismissals, and captured [verification_report.json](verification_report.json)).

## Focused Post-Fix Synthetic Screenshots (`10e5abf`)

| File | Scale & Mode | Verified Condition |
| --- | --- | --- |
| [01_clean_discovery.png](01_clean_discovery.png) | `100%`, Clean preview | Consistent synthetic IST fixtures (`The Glass Comet`, `Silent Atlas`, `Paper Harbour`); zero debug controls; `Discover` tab bound `selected="true"`. |
| [02_clean_profile.png](02_clean_profile.png) | `100%`, Clean preview | Public attributes only (`Aarav Mehta, 28`); zero reviewer counters on Profile (`D-003`); `Profile` tab bound `selected="true"`. |
| [03_clean_no_request.png](03_clean_no_request.png) | `100%`, Clean preview | D02 with no request using `"Express interest"`. |
| [04_clean_pending_master.png](04_clean_pending_master.png) | `100%`, Clean preview | Normal pending screen matching accepted `D02-pending` master (`aac6b9c`) layout & `"Awaiting organizer approval. No place is reserved."`. |
| [05_reviewer_panel.png](05_reviewer_panel.png) | `100%`, Reviewer panel | Separate accessible reviewer modal showing `Sent withdrawals: 0`, `Pre-confirm dismissals: 3` (`Back`, `Keep request`, scrim), simulation limits, and accepted-master vs earlier approved palette discrepancy (`#1F4E79`, `#F6F7F9`, `#1B1F23`, `#6B7280`). |
| [06_unresolved_pending_guard.png](06_unresolved_pending_guard.png) | `100%`, Reviewer mode | `Pending (withdrawal unresolved)` keeps guard active after inconclusive `Still pending` check and exposes `"Check latest status"` without enabling `"Withdraw request"`. |
| [07_clean_confirmed_withdrawn.png](07_clean_confirmed_withdrawn.png) | `100%`, Clean preview | Terminal `Withdrawn` within retained session with permanent non-resubmit copy and zero resubmit/withdraw actions (persisting across Discover/My activity navigation). |
| [08_clean_confirm_dialog_200pct.png](08_clean_confirm_dialog_200pct.png) | `200%`, Clean preview | Final confirmation dialog (`"Withdraw your request?"`, `"You cannot submit another request for this meetup, even if places become available."`, `"Withdraw request"`, `"Keep request"`), unclipped and non-overlapping. |
| [09_clean_unknown_200pct.png](09_clean_unknown_200pct.png) | `200%`, Clean preview | Unknown/status-check state (`"We could not confirm the result. Check the latest status."`), with `"Check latest status"` reachable inside screen bounds. |
| [10_talkback_dialog_focus.png](10_talkback_dialog_focus.png) | `100%`, TalkBack bound + Keyboard TAB | Modal dialog with `TalkBackService` bound and keyboard TAB highlight on `"Keep request"`; modal hierarchy excludes background controls, while TalkBack swipe traversal, focus return to `"Withdraw request"`, and speech remain **unverified**. |

## Accessibility & Simulation Limitations (Honest Classification)

- **Verified (geometry, labels, hierarchy, service binding, keyboard):** `TalkBackService` bound with `com.day.scaffold`, zero interactive targets `< 48 dp` (`126 px`), zero unlabeled clickable nodes, zero offscreen controls, explicit `contentDescription = "Back"` and `"Open reviewer panel"`, per-tab `Role.Tab` `selected` states, UIAutomator hierarchy ordering, modal dialog hierarchy exclusion of underlying controls, and keyboard `TAB` / `Back` dismissal returning to the app window.
- **Declared in source only:** `LiveRegionMode.Polite` on status rows (`D02JourneyScreens.kt`) and `heading()` semantics on titles.
- **Unverified:**
  - TalkBack linear swipe reading order (not exercised via TalkBack swipe gestures).
  - TalkBack swipe traversal containment inside the confirmation modal (only UIAutomator modal hierarchy exclusion was checked).
  - TalkBack accessibility-focus return to the initiating `"Withdraw request"` control after `Back` dismissal.
  - TalkBack synthesized audio speech, earcons, and runtime live-region announcements.
- **Simulation boundaries:** All transitions operate strictly on in-memory Compose state (`no backend, authentication, persistence, background workers, or network calls`). Process death / recreation (`am force-stop`) resets fixtures back to defaults as verified in Phase 2f. Terminality exists only within the retained fixture session.
- **Unresolved palette discrepancy (`C4`):** Accepted-master colors (`#FFFFFF`, `#13171C`, `#49454F`, `#B3261E`, `#1B4EB4`, `#E6E6E6`) differ from earlier approved visual tokens (`primary #1F4E79`, `background #F6F7F9`, `text #1B1F23`, `outline #6B7280`); reconciliation stays unresolved without recoloring.
