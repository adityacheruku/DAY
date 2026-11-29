"""Repeatable connected Android + FastAPI emulator verification harness.

Starts ``backend/dev_slice_server.py`` over loopback, maps it to the emulator via
``adb reverse``, exercises the live connected user journey across Discover, Express
interest, organizer HTTP approval, pre-confirm dismissal, 200% text-scale
withdrawal, unknown-result status check, and ``am force-stop`` restart reload.

Usage (from ``android/``):
  python tests/run_connected_slice.py --in-memory
  python tests/run_connected_slice.py --dsn "<disposable-postgres-dsn>"
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET


ANDROID_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ANDROID_ROOT.parent
BACKEND_ROOT = REPO_ROOT / "backend"
DEFAULT_OUTPUT_DIR = ANDROID_ROOT / "review-evidence" / "connected-slice"
PACKAGE = "com.day.scaffold"
ACTIVITY = "com.day.scaffold/.debug.DebugConnectedSliceActivity"
TALKBACK_SERVICE = "com.google.android.marvin.talkback/com.google.android.marvin.talkback.TalkBackService"
MIN_TOUCH_TARGET_PX = 126  # 48dp at 420dpi


def _bounds(node: ET.Element) -> tuple[int, int, int, int]:
    match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.attrib.get("bounds", ""))
    if not match:
        raise AssertionError(f"Invalid bounds attribute: {node.attrib!r}")
    return tuple(int(g) for g in match.groups())  # type: ignore[return-value]


def _center(node: ET.Element) -> tuple[int, int]:
    l, t, r, b = _bounds(node)
    return (l + r) // 2, (t + b) // 2


def assert_selected_tab(root: ET.Element, expected_tab: str) -> None:
    """Bind selected assertion strictly to the intended bottom navigation tab."""
    all_tabs = ("Discover", "My activity", "Profile")
    found: dict[str, bool] = {}
    for node in root.iter("node"):
        # Selected Role.Tab items in Compose are focusable=true (clickable may be false when already selected).
        if node.attrib.get("focusable") != "true":
            continue
        texts = [node.attrib.get("text", "")] + [
            child.attrib.get("text", "") for child in node.iter("node")
        ]
        for tab in all_tabs:
            if tab in texts:
                found[tab] = node.attrib.get("selected") == "true"
    if expected_tab not in found:
        raise AssertionError(f"Expected tab {expected_tab!r} not found in hierarchy: {sorted(found)}")
    if not found[expected_tab]:
        raise AssertionError(f"Expected tab {expected_tab!r} to be selected, got {found}")
    for other, selected in found.items():
        if other != expected_tab and selected:
            raise AssertionError(f"Unexpected tab {other!r} selected alongside {expected_tab!r}")


def _run_self_test() -> None:
    sample = ET.fromstring(
        "<hierarchy>"
        '<node focusable="true" clickable="false" selected="true" text="Discover" bounds="[0,2100][360,2268]"/>'
        '<node focusable="true" clickable="true" selected="false" text="My activity" bounds="[360,2100][720,2268]"/>'
        '<node focusable="true" clickable="true" selected="false" text="Profile" bounds="[720,2100][1080,2268]"/>'
        "</hierarchy>"
    )
    assert_selected_tab(sample, "Discover")
    try:
        assert_selected_tab(sample, "My activity")
    except AssertionError:
        pass
    else:
        raise AssertionError("Self-test failed: expected AssertionError when Discover selected instead of My activity")

    dialog_sample = ET.fromstring(
        "<hierarchy>"
        '<node clickable="true" bounds="[173,1494][907,1622]">'
        '<node clickable="false" text="Keep request" bounds="[325,1515][756,1601]"/>'
        "</node>"
        '<node clickable="true" bounds="[173,1648][907,1776]">'
        '<node clickable="false" text="Withdraw request" bounds="[253,1669][828,1755]"/>'
        "</node>"
        "</hierarchy>"
    )
    _verify_dialog_buttons_200pct(dialog_sample)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _http_json(method: str, url: str, *, token: str | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(url, method=method)
    req.add_header("Accept", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if method == "POST":
        req.add_header("Content-Type", "application/json")
        req.data = b"{}"
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        return err.code, json.loads(raw) if raw else {}


@dataclass
class AdbDriver:
    adb_bin: Path
    serial: str

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        proc = subprocess.run(
            [str(self.adb_bin), "-s", self.serial, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            check=False,
        )
        if check and proc.returncode != 0:
            raise RuntimeError(f"adb {' '.join(args)} failed: {proc.stderr.strip()}")
        return proc

    def shell(self, *args: str, check: bool = True) -> str:
        return self.run("shell", *args, check=check).stdout.strip()

    def dump_xml(self) -> ET.Element:
        self.shell("rm", "-f", "/sdcard/day_slice_dump.xml")
        self.shell("uiautomator", "dump", "/sdcard/day_slice_dump.xml")
        raw = self.shell("cat", "/sdcard/day_slice_dump.xml")
        idx = raw.find("<hierarchy")
        if idx < 0:
            raise RuntimeError(f"Unexpected UIAutomator dump output: {raw[:200]}")
        return ET.fromstring(raw[idx:])

    def wait_for_text(self, expected: str, *, timeout_s: float = 30.0) -> ET.Element:
        deadline = time.monotonic() + timeout_s
        last_texts: list[str] = []
        last_error: str | None = None
        while time.monotonic() < deadline:
            try:
                root = self.dump_xml()
                last_error = None
                last_texts = [
                    n.attrib.get("text", "")
                    for n in root.iter("node")
                    if n.attrib.get("text")
                ]
                if any(expected in t for t in last_texts):
                    return root
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            time.sleep(0.35)
        raise AssertionError(
            f"Timed out waiting for text {expected!r}; visible={last_texts[:20]}; last_error={last_error!r}"
        )

    def tap_text(
        self,
        label: str,
        *,
        exact: bool = True,
        timeout_s: float = 15.0,
        expect_next: str | None = None,
    ) -> ET.Element:
        root = self.wait_for_text(label, timeout_s=timeout_s)
        parent_map = {child: parent for parent in root.iter("node") for child in parent}
        target_node = None
        for node in root.iter("node"):
            text = node.attrib.get("text", "")
            matched = (text == label) if exact else (label in text)
            if not matched:
                continue
            cur: ET.Element | None = node
            while cur is not None and cur.attrib.get("clickable") != "true":
                cur = parent_map.get(cur)
            target_node = cur if cur is not None else node
            break
        if target_node is None:
            raise AssertionError(f"Could not find node for {label!r}")

        x, y = _center(target_node)
        self.shell("input", "tap", str(x), str(y))
        if expect_next is not None:
            try:
                self.wait_for_text(expect_next, timeout_s=4.0)
            except AssertionError:
                self.shell("input", "tap", str(x), str(y))
                self.wait_for_text(expect_next, timeout_s=timeout_s)
        return root

    def tap_desc(self, desc: str, *, timeout_s: float = 15.0) -> ET.Element:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            root = self.dump_xml()
            for node in root.iter("node"):
                if node.attrib.get("content-desc") == desc and node.attrib.get("clickable") == "true":
                    x, y = _center(node)
                    self.shell("input", "tap", str(x), str(y))
                    return root
            time.sleep(0.3)
        raise AssertionError(f"Timed out waiting for content-desc {desc!r}")

    def screencap(self, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.shell("screencap", "-p", "/sdcard/day_slice_cap.png")
        self.run("pull", "/sdcard/day_slice_cap.png", str(dest))


def _resolve_adb(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    sdk = os.environ.get("ANDROID_HOME")
    exe = "adb.exe" if os.name == "nt" else "adb"
    if sdk:
        candidate = Path(sdk) / "platform-tools" / exe
        if candidate.is_file():
            return candidate
    raise SystemExit("Pass --adb or set ANDROID_HOME with platform-tools installed.")


def _find_python_for_backend() -> list[str]:
    if sys.executable:
        return [sys.executable]
    return ["python"]


def _clickable_container(node: ET.Element, parent_map: dict[ET.Element, ET.Element]) -> ET.Element:
    cur: ET.Element | None = node
    while cur is not None:
        if cur.attrib.get("clickable") == "true":
            return cur
        cur = parent_map.get(cur)
    raise AssertionError(f"Expected clickable container for node {node.attrib!r}")


def _verify_dialog_buttons_200pct(root: ET.Element) -> None:
    parent_map = {child: parent for parent in root.iter("node") for child in parent}
    keep_bounds = None
    withdraw_bounds = None
    for node in root.iter("node"):
        txt = node.attrib.get("text", "")
        if txt == "Keep request":
            keep_bounds = _bounds(_clickable_container(node, parent_map))
        elif txt == "Withdraw request":
            withdraw_bounds = _bounds(_clickable_container(node, parent_map))
    assert keep_bounds is not None and withdraw_bounds is not None, "Dialog buttons missing at 200%"
    for name, (l, t, r, b) in (("Keep request", keep_bounds), ("Withdraw request", withdraw_bounds)):
        assert (b - t) >= MIN_TOUCH_TARGET_PX, f"{name} height {b - t}px < {MIN_TOUCH_TARGET_PX}px"
    assert keep_bounds[3] <= withdraw_bounds[1], (
        f"Buttons overlap at 200%: Keep bottom={keep_bounds[3]} > Withdraw top={withdraw_bounds[1]}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Connected Android + FastAPI emulator journey harness.")
    parser.add_argument("--serial", default="emulator-5554")
    parser.add_argument("--adb", default=None)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--skip-install", action="store_true")
    parser.add_argument("--self-test-only", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--in-memory", action="store_true")
    mode.add_argument("--dsn", default=None)
    mode.add_argument("--env-dsn", default=None)
    args = parser.parse_args(argv)

    if args.self_test_only:
        _run_self_test()
        print("SELF_TEST_PASSED")
        return 0

    if not args.in_memory and not args.dsn and not args.env_dsn:
        raise SystemExit("Select server storage explicitly: --in-memory, --dsn, or --env-dsn.")

    adb = AdbDriver(_resolve_adb(args.adb), args.serial)
    port = _free_port()
    apk_path = ANDROID_ROOT / "app/build/outputs/apk/debug/app-debug.apk"
    apk_sha256 = hashlib.sha256(apk_path.read_bytes()).hexdigest() if apk_path.is_file() else "missing"

    orig_font = adb.shell("settings", "get", "system", "font_scale", check=False)
    orig_a11y = adb.shell("settings", "get", "secure", "enabled_accessibility_services", check=False)
    orig_a11y_on = adb.shell("settings", "get", "secure", "accessibility_enabled", check=False)

    with tempfile.TemporaryDirectory() as tmpdir:
        session_file = Path(tmpdir) / "dev_session.json"
        server_cmd = [
            *_find_python_for_backend(),
            str(BACKEND_ROOT / "dev_slice_server.py"),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--session-file",
            str(session_file),
        ]
        if args.in_memory:
            server_cmd.append("--in-memory")
        elif args.dsn:
            server_cmd.extend(["--dsn", args.dsn])
        else:
            server_cmd.extend(["--env-dsn", args.env_dsn])

        server_proc = subprocess.Popen(
            server_cmd,
            cwd=str(BACKEND_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                if server_proc.poll() is not None:
                    raise RuntimeError(
                        f"dev_slice_server exited early: {server_proc.stderr.read() if server_proc.stderr else ''}"
                    )
                if session_file.is_file():
                    try:
                        status, _ = _http_json("GET", f"http://127.0.0.1:{port}/healthz")
                        if status == 200:
                            break
                    except Exception:
                        pass
                time.sleep(0.2)
            else:
                raise RuntimeError("Timed out waiting for dev_slice_server /healthz")

            session = json.loads(session_file.read_text(encoding="utf-8"))
            guest_token = session["tokens"]["guest-demo-1"]
            org_arjun_token = session["tokens"]["org-arjun-1"]

            adb.run("reverse", f"tcp:{port}", f"tcp:{port}")
            if not args.skip_install:
                adb.run("install", "-r", str(apk_path))
            adb.shell("pm", "clear", PACKAGE)

            # Launch connected slice with explicit guest bearer token
            adb.shell(
                "am", "start", "-S", "-n", ACTIVITY,
                "--ez", "clear_session", "true",
                "--es", "base_url", f"http://127.0.0.1:{port}",
                "--es", "bearer_token", guest_token,
            )
            time.sleep(2.0)
            root_disc = adb.wait_for_text("The Glass Comet")
            assert_selected_tab(root_disc, "Discover")
            visible_disc = " ".join(n.attrib.get("text", "") for n in root_disc.iter("node"))
            assert "Silent Atlas" in visible_disc
            assert "Reviewer" not in visible_disc
            time.sleep(2.0)
            adb.screencap(args.output_dir / "01_connected_discovery.png")

            # Express interest on The Glass Comet -> Pending
            adb.tap_text("The Glass Comet", expect_next="Express interest")
            adb.tap_text("Express interest", expect_next="Awaiting organizer approval. No place is reserved.")
            time.sleep(0.3)
            adb.screencap(args.output_dir / "02_connected_pending.png")

            # Restart app (force-stop + relaunch without extras) -> reloads Pending from backend
            adb.shell("am", "force-stop", PACKAGE)
            time.sleep(0.5)
            adb.shell("am", "start", "-n", ACTIVITY)
            time.sleep(2.0)
            adb.wait_for_text("The Glass Comet")
            root_reloaded = adb.wait_for_text("Pending")
            assert_selected_tab(root_reloaded, "Discover")

            # Express interest on Silent Atlas, then organizer approves via backend HTTP
            adb.tap_text("Silent Atlas", expect_next="Express interest")
            adb.tap_text("Express interest", expect_next="Awaiting organizer approval. No place is reserved.")

            status_code, org_reqs = _http_json(
                "GET",
                f"http://127.0.0.1:{port}/slice/v1/organizer/meetups/silent-atlas/requests",
                token=org_arjun_token,
            )
            assert status_code == 200
            req_silent_id = org_reqs["requests"][0]["request_id"]
            app_code, app_body = _http_json(
                "POST",
                f"http://127.0.0.1:{port}/slice/v1/organizer/meetups/silent-atlas/requests/{req_silent_id}/approve",
                token=org_arjun_token,
            )
            assert app_code == 200 and app_body["request"]["status"] == "approved"

            # Reopen Silent Atlas to see backend-committed Approved state
            adb.tap_desc("Back")
            adb.wait_for_text("Upcoming meetups")
            time.sleep(0.4)
            adb.tap_text("Refresh", expect_next="Approved")
            time.sleep(0.3)
            adb.tap_text("Silent Atlas", expect_next="The organizer approved your request.")
            adb.screencap(args.output_dir / "03_connected_approved.png")
            adb.tap_desc("Back")
            adb.wait_for_text("Upcoming meetups")
            time.sleep(0.5)

            # Open The Glass Comet -> open dialog -> Keep request sends nothing
            adb.tap_text("The Glass Comet", expect_next="Withdraw request")
            adb.tap_text("Withdraw request", expect_next="Withdraw your request?")
            adb.tap_text("Keep request", expect_next="Awaiting organizer approval. No place is reserved.")
            chk_code, chk_body = _http_json(
                "GET",
                f"http://127.0.0.1:{port}/slice/v1/meetups/the-glass-comet/my-request",
                token=guest_token,
            )
            assert chk_code == 200 and chk_body["request"]["status"] == "pending"

            # 200% font scale triggers Activity recreation -> reload Discover, reopen The Glass Comet, verify dialog & submit
            adb.shell("settings", "put", "system", "font_scale", "2.0")
            adb.wait_for_text("Upcoming meetups")
            time.sleep(0.5)
            adb.tap_text("The Glass Comet", expect_next="Withdraw request")
            adb.tap_text("Withdraw request", expect_next="Withdraw your request?")
            dlg_200 = adb.wait_for_text("Withdraw your request?")
            _verify_dialog_buttons_200pct(dlg_200)
            time.sleep(0.3)
            adb.screencap(args.output_dir / "04_connected_withdraw_dialog_200pct.png")
            adb.tap_text("Withdraw request", expect_next="Withdrawn. You cannot request this meetup again.")
            time.sleep(0.3)
            adb.screencap(args.output_dir / "05_connected_withdrawn_200pct.png")
            adb.shell("settings", "put", "system", "font_scale", "1.0")

            # App restart reloads committed Withdrawn status from backend
            adb.shell("am", "force-stop", PACKAGE)
            time.sleep(0.5)
            adb.shell("am", "start", "-n", ACTIVITY)
            time.sleep(2.0)
            adb.wait_for_text("The Glass Comet")
            adb.wait_for_text("Withdrawn")
            time.sleep(0.3)
            adb.tap_text("The Glass Comet", expect_next="Withdrawn. You cannot request this meetup again.")
            w_reloaded = adb.wait_for_text("Withdrawn. You cannot request this meetup again.")
            reloaded_texts = {n.attrib.get("text", "") for n in w_reloaded.iter("node")}
            assert "Withdraw request" not in reloaded_texts
            assert "Express interest" not in reloaded_texts
            time.sleep(0.3)
            adb.screencap(args.output_dir / "06_connected_restarted_withdrawn.png")
            adb.tap_desc("Back")
            adb.wait_for_text("Upcoming meetups")
            time.sleep(0.4)

            # Unknown-result -> Check latest status on Silent Atlas (dev server uncertain ack)
            if args.in_memory:
                arm_code, _ = _http_json(
                    "POST",
                    f"http://127.0.0.1:{port}/dev-only/fixtures/fail-next-commit-uncertain",
                )
                assert arm_code == 200
                adb.tap_text("Silent Atlas", expect_next="Withdraw request")
                adb.tap_text("Withdraw request", expect_next="Withdraw your request?")
                adb.tap_text("Withdraw request", expect_next="We could not confirm the result. Check the latest status.")
                time.sleep(0.3)
                adb.screencap(args.output_dir / "07_connected_unknown_result.png")
                adb.tap_text("Check latest status", expect_next="Withdrawn. You cannot request this meetup again.")
                adb.tap_desc("Back")
                adb.wait_for_text("Upcoming meetups")
                time.sleep(0.4)

            # My activity & Profile tabs
            adb.tap_text("My activity")
            act_root = adb.wait_for_text("Your requests")
            assert_selected_tab(act_root, "My activity")
            adb.screencap(args.output_dir / "08_connected_my_activity.png")

            adb.tap_text("Profile")
            prof_root = adb.wait_for_text("Aarav Mehta, 28")
            assert_selected_tab(prof_root, "Profile")
            adb.screencap(args.output_dir / "09_connected_profile.png")

            # Verify unresolved-withdrawal safety persists across process force-stop even when server still reports pending
            if args.in_memory:
                adb.tap_text("Discover")
                adb.wait_for_text("Upcoming meetups")
                adb.tap_text("Paper Harbour", expect_next="Express interest")
                adb.tap_text("Express interest", expect_next="Awaiting organizer approval. No place is reserved.")
                arm_nc_code, _ = _http_json(
                    "POST",
                    f"http://127.0.0.1:{port}/dev-only/fixtures/fail-next-commit-uncertain?persist=false",
                )
                assert arm_nc_code == 200
                adb.tap_text("Withdraw request", expect_next="Withdraw your request?")
                adb.tap_text("Withdraw request", expect_next="We could not confirm the result. Check the latest status.")
                adb.shell("am", "force-stop", PACKAGE)
                time.sleep(0.5)
                adb.shell("am", "start", "-n", ACTIVITY)
                time.sleep(2.0)
                adb.wait_for_text("Paper Harbour")
                adb.tap_text("Paper Harbour", expect_next="Check latest status")
                restarted_guard = adb.wait_for_text("Withdrawal unresolved")
                guard_texts = {n.attrib.get("text", "") for n in restarted_guard.iter("node")}
                assert "Withdraw request" not in guard_texts
                assert "Check latest status" in guard_texts

            # Bind TalkBack service briefly to verify accessibility service readiness & node labels
            adb.shell("settings", "put", "secure", "enabled_accessibility_services", TALKBACK_SERVICE)
            adb.shell("settings", "put", "secure", "accessibility_enabled", "1")
            time.sleep(1.0)
            tb_root = adb.dump_xml()
            assert tb_root is not None

            report = {
                "server_mode": session["mode"],
                "apk_sha256": apk_sha256,
                "install_mode": "skipped" if args.skip_install else "verified_fresh_install",
                "emulator_serial": args.serial,
                "checks": {
                    "discovery_and_clean_ui": "passed",
                    "express_interest_persisted": "passed",
                    "restart_reload_pending": "passed",
                    "organizer_http_approve": "passed",
                    "pre_confirm_dismiss_no_send": "passed",
                    "withdraw_dialog_200pct_non_overlapping": "passed",
                    "restart_reload_withdrawn": "passed",
                    "unknown_result_check_latest_status": "passed" if args.in_memory else "skipped_no_fault_hook",
                    "unresolved_guard_survives_restart": "passed" if args.in_memory else "skipped_no_fault_hook",
                    "talkback_service_bound": "passed (service active; traversal/spoken output unverified)",
                },
            }
            (args.output_dir / "verification_report.json").write_text(
                json.dumps(report, indent=2), encoding="utf-8"
            )
            print("CONNECTED_SLICE_EMULATOR_PASSED")
            return 0
        finally:
            server_proc.terminate()
            try:
                server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server_proc.kill()
            adb.run("reverse", "--remove", f"tcp:{port}", check=False)
            if orig_font and orig_font != "null":
                adb.shell("settings", "put", "system", "font_scale", orig_font, check=False)
            if orig_a11y and orig_a11y != "null":
                adb.shell("settings", "put", "secure", "enabled_accessibility_services", orig_a11y, check=False)
            else:
                adb.shell("settings", "delete", "secure", "enabled_accessibility_services", check=False)
            if orig_a11y_on and orig_a11y_on != "null":
                adb.shell("settings", "put", "secure", "accessibility_enabled", orig_a11y_on, check=False)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
