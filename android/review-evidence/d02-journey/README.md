# Debug-Only D02 Withdrawal Journey — Verification Evidence (`PR #16`)

## Provenance & Toolchain

- **Source & harness commit:** `1522f3f4383a9c83262db1f6f29592e85a3e391` (`debug/d02-journey`, stacked on accepted `D02-pending` master `aac6b9cba35f69b6b1d65df8a8856e9e11066538` from `main` `91450e631b5dc8f7f3c89f20294bdc84e58dc5e2`).
- **Evidence commit:** separate documentation/evidence commit adding `android/review-evidence/d02-journey/**` and `TASK_SPEC.md` updates without modifying debug Kotlin sources.
- **Pre-fix screenshot disposition:** All screenshots captured prior to `1522f3f4383a9c83262db1f6f2e9592e85a3e391` (from reviewed head `c512c221271e9dfe189a63c6d5bd49618d77c311` and earlier scratch runs) are treated as **pre-fix** artifacts and excluded from this repository evidence directory. Only fresh post-fix captures from `1522f3f4383a9c83262db1f6f2e9592e85a3e391` are stored here.
- **Debug APK artifact (local build, not committed):**
  - Path: `android/app/build/outputs/apk/debug/app-debug.apk`
  - Size: `11,608,931` bytes
  - SHA-256: `f7a2abd9b7a830c778792fc2ea3024ba1cae56649e8992d755d752ce2732334a`
- **Build & lint environment:** Eclipse Temurin JDK `17.0.15+6` (JVM target `17`; Cloud already verified pinned `17.0.21.1+2`), Gradle `8.13`, `compileSdk 36`, `targetSdk 36`, `minSdk 26`, Build Tools `35.0.0`.
- **Emulator environment:** `emulator-5554` (`Pixel_6a`, Android `13` / API `33`, `1080x2400`, `420 dpi`, `48 dp = 126 px`); font scales `1.0` (`100%`) and `2.0` (`200%`), restored to `1.0` cleanly on exit.

## Executed Commands & Results

- `.\gradlew.bat :app:assembleDebug :app:lintDebug :app:testDebugUnitTest --console=plain`: exited `0` (`BUILD SUCCESSFUL in 1m 15s`; `50` tasks executed/up-to-date; `:app:lintDebug` reported `0` errors and `3` pre-existing scaffold warnings: `GradleDependency`, `DataExtractionRules`, `MissingApplicationIcon`; `:app:testDebugUnitTest` reported `NO-SOURCE`).
- `python tests/run_d02_journey.py` (with `--skip-install` after source verification run): exited `0` (`ALL_R1_TO_R5_EMULATOR_CHECKS_PASSED`; see [verification_report.json](verification_report.json)).

## Focused Post-Fix Synthetic Screenshots

| File | Scale & Mode | Verified Condition |
| --- | --- | --- |
| [01_clean_discovery.png](01_clean_discovery.png) | `100%`, Clean preview | Consistent synthetic IST fixtures (`The Glass Comet`, `Silent Atlas`, `Paper Harbour`); zero debug controls. |
| [02_clean_profile.png](02_clean_profile.png) | `100%`, Clean preview | Public attributes only (`Aarav Mehta, 28`); zero reviewer counters on Profile (`D-003`). |
| [03_clean_no_request.png](03_clean_no_request.png) | `100%`, Clean preview | D02 with no request using `"Express interest"`. |
| [04_clean_pending_master.png](04_clean_pending_master.png) | `100%`, Clean preview | Normal pending screen matching accepted `D02-pending` master (`aac6b9c`) layout & `"Awaiting organizer approval. No place is reserved."`. |
| [05_reviewer_panel.png](05_reviewer_panel.png) | `100%`, Reviewer panel | Separate accessible reviewer modal showing `Sent withdrawals: 0` and `Pre-confirm dismissals: 3` after `Back`, `Keep request`, and scrim dismissals, plus simulation/palette disclosures. |
| [06_unresolved_pending_guard.png](06_unresolved_pending_guard.png) | `100%`, Reviewer mode | `Unknown -> Check latest status -> Still pending`: `Pending (withdrawal unresolved)` keeps unresolved guard active and offers `"Check latest status"` without enabling `"Withdraw request"`. |
| [07_clean_confirmed_withdrawn.png](07_clean_confirmed_withdrawn.png) | `100%`, Clean preview | Terminal `Withdrawn` within retained session with permanent non-resubmit copy and zero resubmit/withdraw actions. |
| [08_clean_confirm_dialog_200pct.png](08_clean_confirm_dialog_200pct.png) | `200%`, Clean preview | Final confirmation dialog (`"Withdraw your request?"`, `"You cannot submit another request for this meetup, even if places become available."`, `"Withdraw request"`, `"Keep request"`), unclipped and non-overlapping. |
| [09_clean_unknown_200pct.png](09_clean_unknown_200pct.png) | `200%`, Clean preview | Unknown/status-check state (`"We could not confirm the result. Check the latest status."`), with `"Check latest status"` reachable cleanly inside screen bounds. |
| [10_talkback_dialog_focus.png](10_talkback_dialog_focus.png) | `100%`, Live TalkBack | Live `TalkBackService` bound with modal dialog focus containment and clean return on `Back`. |

## Accessibility & Simulation Limitations (Separate from Visual Inspection)

- **Accessibility verified:** UIAutomator geometry & semantics across clean-preview and `200%` screens show zero interactive targets `< 48 dp` (`126 px`), zero unlabeled clickable nodes, zero offscreen controls, top-to-bottom reading order, `heading()` semantics on titles, `Role.Tab` + `selected` on navigation tabs, `contentDescription = "Back"` on TopBar Back button, modal dialog focus containment, clean `Back` focus return, and `LiveRegionMode.Polite` declared on status rows in source.
- **Accessibility unverified:** Headless emulator checks did not capture or audit TalkBack synthesized speech audio or earcon output.
- **Simulation boundaries:** All transitions operate strictly on in-memory Compose state (`no backend, authentication, persistence, background workers, or network calls`). Activity recreation / process death (`am force-stop`) resets fixtures back to defaults as verified in Phase 2f of `run_d02_journey.py`. Confirmed-withdrawn terminality applies only within the retained fixture session.
- **Unresolved palette discrepancy:** Master colors (`#FFFFFF`, `#13171C`, `#49454F`, `#B3261E`, `#1B4EB4`, `#E6E6E6`) differ from `MainActivity`'s default Material 3 `lightColorScheme`/`darkColorScheme` baseline and stay unchanged awaiting a formal token specification.
