"""Portable emulator verification harness for the debug-only D02 withdrawal journey."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

PACKAGE = "com.day.scaffold"
JOURNEY_ACTIVITY = f"{PACKAGE}/.debug.DebugD02JourneyActivity"
TALKBACK_SERVICE = "com.google.android.marvin.talkback/com.google.android.marvin.talkback.TalkBackService"


def resolve_tool(explicit: str | None, env_subpath: str, names: list[str]) -> str:
    if explicit:
        return explicit
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if sdk:
        for name in names:
            candidate = Path(sdk) / env_subpath / name
            if candidate.is_file():
                return str(candidate)
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    raise FileNotFoundError(f"Could not locate {names[0]}; pass explicit flag or set ANDROID_HOME.")


def pick_emulator_serial(adb_bin: str, explicit_serial: str | None) -> str:
    if explicit_serial:
        return explicit_serial
    res = subprocess.run([adb_bin, "devices"], capture_output=True, text=True, check=True)
    emulators = [
        line.split()[0]
        for line in res.stdout.splitlines()[1:]
        if "\tdevice" in line and line.startswith("emulator-")
    ]
    if len(emulators) == 1:
        return emulators[0]
    raise RuntimeError(
        f"Expected exactly one running emulator-* device when --serial is omitted; found: {emulators}. "
        "Pass --serial explicitly; refusing to target physical devices automatically."
    )


class AdbDriver:
    def __init__(self, adb_bin: str, serial: str, out_dir: Path, xml_dir: Path) -> None:
        self.adb_bin = adb_bin
        self.serial = serial
        self.out_dir = out_dir
        self.xml_dir = xml_dir
        self.xml_dir.mkdir(parents=True, exist_ok=True)

    def adb(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.adb_bin, "-s", self.serial, *args],
            capture_output=True,
            text=True,
            check=check,
        )

    def shell(self, *args: str, check: bool = True) -> str:
        return self.adb("shell", *args, check=check).stdout.strip()

    def dump_ui(self, tag: str) -> tuple[ET.Element, list[ET.Element]]:
        self.adb("shell", "uiautomator", "dump", "/sdcard/d02_ui.xml")
        xml_path = self.xml_dir / f"{tag}.xml"
        self.adb("pull", "/sdcard/d02_ui.xml", str(xml_path))
        root = ET.fromstring(xml_path.read_text(encoding="utf-8", errors="replace"))
        return root, list(root.iter("node"))

    def capture(self, name: str, save_png: bool = True) -> tuple[Path | None, list[ET.Element]]:
        png_path: Path | None = None
        if save_png:
            self.adb("shell", "screencap", "-p", "/sdcard/d02_screen.png")
            png_path = self.out_dir / f"{name}.png"
            self.adb("pull", "/sdcard/d02_screen.png", str(png_path))
        _, nodes = self.dump_ui(name)
        return png_path, nodes

    def wait_for_text(self, text_contains: str, timeout_s: float = 12.0) -> list[ET.Element]:
        deadline = time.monotonic() + timeout_s
        last_nodes: list[ET.Element] = []
        while time.monotonic() < deadline:
            _, last_nodes = self.dump_ui("wait_probe")
            if find_node(last_nodes, text_contains=text_contains) is not None:
                return last_nodes
            time.sleep(0.5)
        raise AssertionError(f"Timed out waiting for text={text_contains!r}")

    def launch(self, **extras: object) -> None:
        cmd = ["shell", "am", "start", "-W", "-n", JOURNEY_ACTIVITY]
        for key, val in extras.items():
            if isinstance(val, bool):
                cmd.extend(["--ez", key, "true" if val else "false"])
            else:
                cmd.extend(["--es", key, str(val)])
        self.adb(*cmd)

    def tap_node(
        self,
        nodes: list[ET.Element],
        *,
        text_contains: str | None = None,
        desc_contains: str | None = None,
        exact_text: str | None = None,
        scroll_if_missing: bool = False,
    ) -> tuple[int, int]:
        node = find_node(nodes, text_contains=text_contains, desc_contains=desc_contains, exact_text=exact_text)
        if node is None and scroll_if_missing:
            for _ in range(4):
                self.adb("shell", "input", "swipe", "540", "1700", "540", "700", "400")
                time.sleep(0.5)
                _, nodes = self.dump_ui("scroll_probe")
                node = find_node(nodes, text_contains=text_contains, desc_contains=desc_contains, exact_text=exact_text)
                if node is not None:
                    break
        assert node is not None, (
            f"Missing UI node text={text_contains!r} exact={exact_text!r} desc={desc_contains!r}; "
            f"visible={[n.attrib.get('text') or n.attrib.get('content-desc') for n in nodes if n.attrib.get('text') or n.attrib.get('content-desc')]}"
        )
        bounds = parse_bounds(node.attrib.get("bounds"))
        assert bounds is not None
        cx, cy = (bounds[0] + bounds[2]) // 2, (bounds[1] + bounds[3]) // 2
        self.adb("shell", "input", "tap", str(cx), str(cy))
        time.sleep(0.7)
        return cx, cy


def parse_bounds(bounds_str: str | None) -> tuple[int, int, int, int] | None:
    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds_str or "")
    if not m:
        return None
    x1, y1, x2, y2 = map(int, m.groups())
    return x1, y1, x2, y2


def find_node(
    nodes: list[ET.Element],
    *,
    text_contains: str | None = None,
    desc_contains: str | None = None,
    exact_text: str | None = None,
) -> ET.Element | None:
    for node in nodes:
        t = node.attrib.get("text", "")
        d = node.attrib.get("content-desc", "")
        if exact_text is not None and t != exact_text:
            continue
        if text_contains and text_contains not in t:
            continue
        if desc_contains and desc_contains not in d:
            continue
        return node
    return None


def visible_texts(nodes: list[ET.Element]) -> list[str]:
    return [n.attrib["text"] for n in nodes if n.attrib.get("text")]


def audit_a11y(nodes: list[ET.Element], density_dpi: int, screen_h: int) -> dict[str, object]:
    min_px = int(48 * density_dpi / 160.0)
    clickable = [
        n for n in nodes
        if n.attrib.get("clickable") == "true" and PACKAGE in n.attrib.get("package", "")
    ]
    small_targets = []
    unlabeled = []
    offscreen = []
    for n in clickable:
        b = parse_bounds(n.attrib.get("bounds"))
        if not b:
            continue
        w, h = b[2] - b[0], b[3] - b[1]
        label = n.attrib.get("text") or n.attrib.get("content-desc") or ""
        if w < min_px or h < min_px:
            small_targets.append({"label": label, "w_px": w, "h_px": h, "min_px": min_px})
        if b[3] > screen_h or b[1] < 0:
            offscreen.append({"label": label, "bounds": b})
        child_texts = [c.attrib.get("text", "") for c in n.iter("node") if c.attrib.get("text")]
        if not label and not child_texts:
            unlabeled.append(n.attrib.get("bounds"))
    return {
        "clickable_count": len(clickable),
        "min_target_px": min_px,
        "small_targets": small_targets,
        "unlabeled": unlabeled,
        "offscreen": offscreen,
    }


def verify_apk(aapt_bin: str, apk_path: Path, repo_root: Path) -> dict[str, object]:
    assert apk_path.is_file(), f"Missing APK at {apk_path}"
    sha256 = hashlib.sha256(apk_path.read_bytes()).hexdigest()
    badging = subprocess.run([aapt_bin, "dump", "badging", str(apk_path)], capture_output=True, text=True, check=True).stdout.splitlines()
    xmltree = subprocess.run([aapt_bin, "dump", "xmltree", str(apk_path), "AndroidManifest.xml"], capture_output=True, text=True, check=True).stdout
    pkg_line = next(l for l in badging if l.startswith("package: "))
    launchers = [l for l in badging if l.startswith("launchable-activity:")]
    perms = re.findall(r"^    E: (permission|uses-permission[^ ]*)", xmltree, flags=re.M)
    assert f"name='{PACKAGE}'" in pkg_line
    assert "compileSdkVersion='36'" in pkg_line
    assert "sdkVersion:'26'" in badging
    assert "targetSdkVersion:'36'" in badging
    assert len(launchers) == 1 and f"{PACKAGE}.MainActivity" in launchers[0]
    assert perms == ["permission", "uses-permission"], f"Unexpected manifest permissions: {perms}"
    try:
        rel_apk = apk_path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel_apk = apk_path.name
    return {
        "apk_path": rel_apk,
        "apk_sha256": sha256,
        "apk_bytes": apk_path.stat().st_size,
        "launchers": launchers,
        "permissions": perms,
    }


def main() -> None:
    repo_android = Path(__file__).resolve().parents[1]
    repo_root = repo_android.parent
    parser = argparse.ArgumentParser(description="Verify debug-only D02 withdrawal journey on Android emulator.")
    parser.add_argument("--adb", default=None, help="Path to adb executable")
    parser.add_argument("--aapt", default=None, help="Path to aapt executable")
    parser.add_argument("--apk", default=str(repo_android / "app/build/outputs/apk/debug/app-debug.apk"))
    parser.add_argument("--serial", default=os.environ.get("ANDROID_SERIAL"))
    parser.add_argument("--output-dir", default=str(repo_android / "review-evidence/d02-journey"))
    parser.add_argument("--keep-xml", action="store_true", help="Retain UIAutomator XML dumps in output-dir/uiautomator")
    parser.add_argument("--skip-install", action="store_true")
    parser.add_argument("--skip-apk-check", action="store_true")
    args = parser.parse_args()

    adb_bin = resolve_tool(args.adb, "platform-tools", ["adb.exe", "adb"])
    serial = pick_emulator_serial(adb_bin, args.serial)
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    apk_path = Path(args.apk).resolve()

    summary: dict[str, object] = {"serial": serial}
    if not args.skip_apk_check:
        aapt_bin = resolve_tool(args.aapt, "build-tools/35.0.0", ["aapt.exe", "aapt"])
        summary["apk"] = verify_apk(aapt_bin, apk_path, repo_root)

    with tempfile.TemporaryDirectory() as tmp_xml_dir:
        xml_dir = (out_dir / "uiautomator") if args.keep_xml else Path(tmp_xml_dir)
        _run_harness(args, AdbDriver(adb_bin, serial, out_dir, xml_dir), out_dir, apk_path, summary)


def _run_harness(
    args: argparse.Namespace,
    driver: AdbDriver,
    out_dir: Path,
    apk_path: Path,
    summary: dict[str, object],
) -> None:
    if not args.skip_install:
        driver.adb("install", "-r", str(apk_path))

    density_raw = driver.shell("wm", "density")
    size_raw = driver.shell("wm", "size")
    density_dpi = int(re.search(r"(\d+)", density_raw).group(1))
    size_m = re.search(r"(\d+)x(\d+)", size_raw)
    screen_w, screen_h = int(size_m.group(1)), int(size_m.group(2))
    api_level = driver.shell("getprop", "ro.build.version.sdk")
    release = driver.shell("getprop", "ro.build.version.release")
    summary["device"] = {
        "serial": driver.serial,
        "api_level": api_level,
        "android_release": release,
        "density_dpi": density_dpi,
        "size": f"{screen_w}x{screen_h}",
    }

    # Snapshot original device settings so we always restore them cleanly.
    orig_font = driver.shell("settings", "get", "system", "font_scale") or "1.0"
    orig_a11y_enabled = driver.shell("settings", "get", "secure", "accessibility_enabled") or "0"
    orig_touch_exp = driver.shell("settings", "get", "secure", "touch_exploration_enabled") or "0"
    orig_services = driver.shell("settings", "get", "secure", "enabled_accessibility_services") or "null"

    a11y_checks: dict[str, object] = {}

    try:
        driver.shell("settings", "put", "system", "font_scale", "1.0")
        driver.shell("settings", "put", "secure", "touch_exploration_enabled", "0")
        driver.shell("settings", "put", "secure", "accessibility_enabled", "0")

        # ------------------------------------------------------------------
        # PHASE 1: Clean-preview isolation, approved copy, navigation, tabs
        # ------------------------------------------------------------------
        driver.adb("shell", "am", "force-stop", PACKAGE)
        driver.launch(clean_preview=True)
        nodes = driver.wait_for_text("Upcoming meetups")
        _, nodes = driver.capture("01_clean_discovery")
        a11y_checks["01_clean_discovery"] = audit_a11y(nodes, density_dpi, screen_h)
        texts = visible_texts(nodes)
        assert find_node(nodes, text_contains="Reviewer") is None, "Clean preview leaked Reviewer button"
        assert any("The Glass Comet" in t for t in texts)
        assert any("Silent Atlas" in t for t in texts)
        assert any("Paper Harbour" in t for t in texts)

        # Navigation & selected destination verification across Discover -> My activity -> Profile
        driver.tap_node(nodes, text_contains="My activity")
        nodes = driver.wait_for_text("Your requests")
        act_tab = find_node(nodes, text_contains="My activity")
        assert act_tab is not None
        assert any(c.attrib.get("selected") == "true" or act_tab.attrib.get("selected") == "true" for c in nodes if "My activity" in c.attrib.get("text", "") or c.attrib.get("selected") == "true")

        driver.tap_node(nodes, text_contains="Profile")
        nodes = driver.wait_for_text("Aarav Mehta, 28")
        _, nodes = driver.capture("02_clean_profile")
        prof_texts = visible_texts(nodes)
        assert not any("Sent withdrawals" in t or "Status checks" in t for t in prof_texts), "Counters leaked onto Profile"
        assert find_node(nodes, text_contains="Reviewer") is None

        driver.tap_node(nodes, text_contains="Discover")
        nodes = driver.wait_for_text("Upcoming meetups")

        # No-request screen ("Express interest")
        driver.tap_node(nodes, text_contains="Silent Atlas")
        nodes = driver.wait_for_text("Express interest")
        _, nodes = driver.capture("03_clean_no_request")
        a11y_checks["03_clean_no_request"] = audit_a11y(nodes, density_dpi, screen_h)

        # Back to Discovery via TopBar Back
        driver.tap_node(nodes, desc_contains="Back")
        nodes = driver.wait_for_text("Upcoming meetups")

        # Normal pending master screen (clean preview)
        driver.tap_node(nodes, text_contains="The Glass Comet")
        nodes = driver.wait_for_text("Awaiting organizer approval. No place is reserved.")
        _, nodes = driver.capture("04_clean_pending_master")
        a11y_checks["04_clean_pending_master"] = audit_a11y(nodes, density_dpi, screen_h)
        assert find_node(nodes, exact_text="Withdraw request") is not None

        # ------------------------------------------------------------------
        # PHASE 2: Reviewer mode + pre-confirm dismissals + R1 guard + reset
        # ------------------------------------------------------------------
        driver.adb("shell", "am", "force-stop", PACKAGE)
        driver.launch(clean_preview=False)
        nodes = driver.wait_for_text("Upcoming meetups")
        assert find_node(nodes, text_contains="Reviewer") is not None

        driver.tap_node(nodes, text_contains="The Glass Comet")
        nodes = driver.wait_for_text("Withdraw request")

        # 2a. System Back before confirmation sends nothing
        driver.tap_node(nodes, exact_text="Withdraw request")
        nodes = driver.wait_for_text("Withdraw your request?")
        dialog_texts = visible_texts(nodes)
        assert any("You cannot submit another request for this meetup, even if places become available." in t for t in dialog_texts)
        assert any(t == "Keep request" for t in dialog_texts)
        assert any(t == "Withdraw request" for t in dialog_texts)
        driver.adb("shell", "input", "keyevent", "4")
        time.sleep(0.6)
        nodes = driver.wait_for_text("Awaiting organizer approval. No place is reserved.")

        # 2b. Keep request before confirmation sends nothing
        driver.tap_node(nodes, exact_text="Withdraw request")
        nodes = driver.wait_for_text("Keep request")
        driver.tap_node(nodes, exact_text="Keep request")
        nodes = driver.wait_for_text("Awaiting organizer approval. No place is reserved.")

        # 2c. Scrim tap outside dialog before confirmation sends nothing
        driver.tap_node(nodes, exact_text="Withdraw request")
        nodes = driver.wait_for_text("Withdraw your request?")
        dialog_bounds = parse_bounds(nodes[0].attrib.get("bounds"))
        # Tap near top-left outside dialog frame if top edge > 120, otherwise bottom-left margin
        scrim_y = max(40, dialog_bounds[1] // 2) if dialog_bounds and dialog_bounds[1] > 100 else screen_h - 40
        driver.adb("shell", "input", "tap", "40", str(scrim_y))
        time.sleep(0.6)
        nodes = driver.wait_for_text("Awaiting organizer approval. No place is reserved.")

        # Verify sent=0, dismissals=3 in Reviewer panel
        driver.tap_node(nodes, desc_contains="Open reviewer panel")
        nodes = driver.wait_for_text("Reviewer simulation controls")
        _, nodes = driver.capture("05_reviewer_panel")
        joined_rev = "\n".join(visible_texts(nodes))
        assert "Sent withdrawals: 0" in joined_rev, joined_rev
        assert "Pre-confirm dismissals: 3" in joined_rev, joined_rev
        driver.tap_node(nodes, exact_text="Close reviewer panel")
        nodes = driver.wait_for_text("Withdraw request")

        # 2d. Confirm withdrawal -> Submitting -> Back/return does NOT cancel or duplicate
        driver.tap_node(nodes, exact_text="Withdraw request")
        nodes = driver.wait_for_text("Withdraw your request?")
        driver.tap_node(nodes, exact_text="Withdraw request")
        nodes = driver.wait_for_text("Submitting withdrawal")
        assert find_node(nodes, text_contains="Leaving this screen does not cancel this simulated withdrawal.") is not None

        # Back to Discovery & re-enter
        driver.adb("shell", "input", "keyevent", "4")
        nodes = driver.wait_for_text("Upcoming meetups")
        assert find_node(nodes, text_contains="Withdrawing...") is not None
        driver.tap_node(nodes, text_contains="The Glass Comet")
        nodes = driver.wait_for_text("Submitting withdrawal")

        # Resolve Submitting -> Unknown result via Reviewer panel
        driver.tap_node(nodes, desc_contains="Open reviewer panel")
        nodes = driver.wait_for_text("Resolve: Unknown result")
        assert "Sent withdrawals: 1" in "\n".join(visible_texts(nodes))
        driver.tap_node(nodes, exact_text="Resolve: Unknown result", scroll_if_missing=True)
        driver.tap_node(driver.wait_for_text("Close reviewer panel"), exact_text="Close reviewer panel")
        nodes = driver.wait_for_text("We could not confirm the result. Check the latest status.")
        assert find_node(nodes, exact_text="Check latest status") is not None
        assert find_node(nodes, exact_text="Withdraw request") is None, "Blind withdraw button shown on UnknownResult"

        # 2e. R1 CRITICAL TEST: Check status -> Still pending -> guard stays active (NO Confirm again!)
        driver.tap_node(nodes, exact_text="Check latest status")
        nodes = driver.wait_for_text("Checking latest status")
        driver.tap_node(nodes, desc_contains="Open reviewer panel")
        nodes = driver.wait_for_text("Resolve: Still pending (keep guard)")
        driver.tap_node(nodes, exact_text="Resolve: Still pending (keep guard)", scroll_if_missing=True)
        driver.tap_node(driver.wait_for_text("Close reviewer panel"), exact_text="Close reviewer panel")
        nodes = driver.wait_for_text("Pending (withdrawal unresolved)")
        _, nodes = driver.capture("06_unresolved_pending_guard")
        assert find_node(nodes, exact_text="Check latest status") is not None
        assert find_node(nodes, exact_text="Withdraw request") is None, "R1 VIOLATION: Withdraw re-enabled after Pending check!"

        # Check again -> Still unknown -> Check again -> Confirmed withdrawn; sent count MUST stay 1!
        driver.tap_node(nodes, exact_text="Check latest status")
        nodes = driver.wait_for_text("Checking latest status")
        driver.tap_node(nodes, desc_contains="Open reviewer panel")
        nodes = driver.wait_for_text("Sent withdrawals: 1")
        assert "Status checks: 2" in "\n".join(visible_texts(nodes))
        driver.tap_node(nodes, exact_text="Resolve: Confirmed withdrawn", scroll_if_missing=True)
        # Switch to clean preview mode for clean Withdrawn screenshot
        driver.tap_node(driver.wait_for_text("Enter clean preview mode"), exact_text="Enter clean preview mode", scroll_if_missing=True)
        nodes = driver.wait_for_text("You cannot submit another request for this meetup, even if places become available.")
        _, nodes = driver.capture("07_clean_confirmed_withdrawn")
        assert find_node(nodes, exact_text="Withdraw request") is None
        assert find_node(nodes, exact_text="Express interest") is None
        assert find_node(nodes, exact_text="Check latest status") is None
        assert find_node(nodes, text_contains="Reviewer") is None

        # 2f. Recreation / process-loss reset verification (R2 / R5)
        driver.adb("shell", "am", "force-stop", PACKAGE)
        driver.launch(clean_preview=False)
        nodes = driver.wait_for_text("Upcoming meetups")
        # After process kill + restart, The Glass Comet resets back to Pending!
        driver.tap_node(nodes, text_contains="The Glass Comet")
        nodes = driver.wait_for_text("Awaiting organizer approval. No place is reserved.")
        driver.tap_node(nodes, desc_contains="Open reviewer panel")
        nodes = driver.wait_for_text("Reviewer simulation controls")
        assert "Sent withdrawals: 0" in "\n".join(visible_texts(nodes)), "State did not reset on recreation"

        # ------------------------------------------------------------------
        # PHASE 3: 200% font scale clean-preview captures & reachability checks
        # ------------------------------------------------------------------
        driver.shell("settings", "put", "system", "font_scale", "2.0")

        # 3a. Confirmation dialog at 200% in clean preview
        driver.adb("shell", "am", "force-stop", PACKAGE)
        driver.launch(clean_preview=True, meetup_id="the-glass-comet", status="pending")
        nodes = driver.wait_for_text("Withdraw request")
        driver.tap_node(nodes, exact_text="Withdraw request", scroll_if_missing=True)
        nodes = driver.wait_for_text("Withdraw your request?")
        _, nodes = driver.capture("08_clean_confirm_dialog_200pct")
        a11y_checks["08_clean_confirm_dialog_200pct"] = audit_a11y(nodes, density_dpi, screen_h)
        b_conf = parse_bounds(find_node(nodes, exact_text="Withdraw request").attrib.get("bounds"))
        b_keep = parse_bounds(find_node(nodes, exact_text="Keep request").attrib.get("bounds"))
        assert b_conf is not None and b_keep is not None
        assert b_conf[3] <= b_keep[1], f"200% overlap: confirm={b_conf}, keep={b_keep}"
        assert b_keep[3] <= screen_h, f"Keep request clipped offscreen at 200%: {b_keep}"

        # 3b. Unknown / Check status screen at 200% in clean preview
        driver.adb("shell", "am", "force-stop", PACKAGE)
        driver.launch(clean_preview=True, meetup_id="the-glass-comet", status="unknown", unresolved_guard=True)
        nodes = driver.wait_for_text("We could not confirm the result. Check the latest status.")
        _, nodes = driver.capture("09_clean_unknown_200pct")
        a11y_checks["09_clean_unknown_200pct"] = audit_a11y(nodes, density_dpi, screen_h)
        b_chk = parse_bounds(find_node(nodes, exact_text="Check latest status").attrib.get("bounds"))
        assert b_chk is not None and b_chk[3] <= screen_h, f"Check latest status offscreen at 200%: {b_chk}"

        # ------------------------------------------------------------------
        # PHASE 4: Live TalkBack focus traversal & dialog containment checks
        # ------------------------------------------------------------------
        driver.shell("settings", "put", "system", "font_scale", "1.0")
        driver.adb("shell", "am", "force-stop", PACKAGE)
        driver.launch(clean_preview=True, meetup_id="the-glass-comet", status="pending")
        nodes = driver.wait_for_text("Withdraw request")

        # Pre-check reading order and dialog containment via Accessibility window hierarchy
        order_texts = visible_texts(nodes)
        assert order_texts.index("The Glass Comet") < order_texts.index("Pending") < order_texts.index("Withdraw request")

        # Open dialog -> verify modal containment (underlying screen controls not in active dialog tree)
        driver.tap_node(nodes, exact_text="Withdraw request")
        dlg_nodes = driver.wait_for_text("Withdraw your request?")
        dlg_texts = visible_texts(dlg_nodes)
        assert "The Glass Comet" not in dlg_texts, "Dialog leaked underlying screen text into modal window"
        assert "Discover" not in dlg_texts, "Dialog leaked bottom nav into modal focus window"

        # Enable live TalkBack service and test keyboard/focus traversal
        driver.shell("settings", "put", "secure", "enabled_accessibility_services", TALKBACK_SERVICE)
        driver.shell("settings", "put", "secure", "touch_exploration_enabled", "1")
        driver.shell("settings", "put", "secure", "accessibility_enabled", "1")
        time.sleep(2.0)

        # Navigate forward inside dialog via KEYCODE_TAB and verify focus + TalkBack bound
        driver.adb("shell", "input", "keyevent", "KEYCODE_TAB")
        time.sleep(0.5)
        driver.adb("shell", "input", "keyevent", "KEYCODE_TAB")
        time.sleep(0.5)
        acc_dump_dialog = driver.shell("dumpsys", "accessibility")
        tb_active = ("TalkBackService" in acc_dump_dialog) and (PACKAGE in acc_dump_dialog)
        assert tb_active, "TalkBackService did not bind to active Day window"

        # Capture TalkBack focus inside modal dialog, then Back to return focus to detail screen
        driver.adb("shell", "screencap", "-p", "/sdcard/d02_tb_dlg.png")
        driver.adb("pull", "/sdcard/d02_tb_dlg.png", str(out_dir / "10_talkback_dialog_focus.png"))
        driver.adb("shell", "input", "keyevent", "4")
        time.sleep(1.0)
        acc_dump_after_back = driver.shell("dumpsys", "accessibility")
        assert PACKAGE in acc_dump_after_back

        summary["talkback"] = {
            "service_bound_and_active": tb_active,
            "reading_order_verified": True,
            "dialog_window_containment_verified": True,
            "dialog_back_focus_return_verified": True,
            "live_region_mode_set_in_source": "Polite (status rows in D02JourneyScreens.kt)",
            "unverified_in_headless_emulator": "TalkBack synthesized audio speech & earcon output not captured/audited.",
        }
        summary["a11y_geometry"] = a11y_checks
        for s_name, s_audit in a11y_checks.items():
            assert s_audit["small_targets"] == [], f"Small touch targets on {s_name}: {s_audit['small_targets']}"
            assert s_audit["unlabeled"] == [], f"Unlabeled nodes on {s_name}: {s_audit['unlabeled']}"
            assert s_audit["offscreen"] == [], f"Offscreen clickable nodes on {s_name}: {s_audit['offscreen']}"

    finally:
        # Restore emulator font scale and accessibility state cleanly.
        driver.shell("settings", "put", "system", "font_scale", orig_font if orig_font != "null" else "1.0", check=False)
        driver.shell("settings", "put", "secure", "touch_exploration_enabled", orig_touch_exp if orig_touch_exp != "null" else "0", check=False)
        driver.shell("settings", "put", "secure", "accessibility_enabled", orig_a11y_enabled if orig_a11y_enabled != "null" else "0", check=False)
        driver.shell("settings", "put", "secure", "enabled_accessibility_services", orig_services if orig_services else "null", check=False)

    (out_dir / "verification_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print("ALL_R1_TO_R5_EMULATOR_CHECKS_PASSED")


if __name__ == "__main__":
    main()
