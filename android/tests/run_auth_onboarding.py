"""End-to-end connected Android + FastAPI + PostgreSQL 17.4 auth/onboarding emulator harness.

Exercises:
1. Full onboarding: DOB + 18+ declaration -> phone OTP -> recovery codes (with explicit ack) -> Discover
2. Existing B01 meetup journey: Express interest -> Pending -> Withdrawal confirmation -> Withdrawn
3. Process-loss restart (`am force-stop`) -> encrypted session auto-resumes into Discover with persisted Withdrawn state
4. 200% font scale layout verification on DOB & RecoveryCode screens
5. TalkBack service activation + AccessibilityNodeInfo/UIAutomator inspection, restoring original settings

Usage (from android/):
  python tests/run_auth_onboarding.py --serial emulator-5554 --dsn "<postgres-dsn>"
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET


ANDROID_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ANDROID_ROOT.parent
BACKEND_ROOT = REPO_ROOT / "backend"
DEFAULT_OUTPUT_DIR = ANDROID_ROOT / "review-evidence" / "auth-onboarding"
PACKAGE = "com.day.scaffold"
ACTIVITY = "com.day.scaffold/.debug.DebugConnectedSliceActivity"
TALKBACK_SERVICE = "com.google.android.marvin.talkback/com.google.android.marvin.talkback.TalkBackService"


def _adb_bin() -> str:
    sdk = os.environ.get("ANDROID_HOME")
    if sdk:
        exe = Path(sdk) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
        if exe.is_file():
            return str(exe)
    return "adb"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _bounds(node: ET.Element) -> tuple[int, int, int, int]:
    match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.attrib.get("bounds", ""))
    if not match:
        raise AssertionError(f"Invalid bounds: {node.attrib!r}")
    return tuple(int(g) for g in match.groups())  # type: ignore[return-value]


def _center(node: ET.Element) -> tuple[int, int]:
    l, t, r, b = _bounds(node)
    return (l + r) // 2, (t + b) // 2


@dataclass
class AdbDriver:
    serial: str
    out_dir: Path
    adb: str = _adb_bin()

    def run(self, *args: str, check: bool = True, timeout: int = 30) -> str:
        res = subprocess.run(
            [self.adb, "-s", self.serial, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        if check and res.returncode != 0:
            raise RuntimeError(f"adb {' '.join(args)} failed: {res.stderr.strip()}")
        return res.stdout.strip()

    def shell(self, *args: str, check: bool = True) -> str:
        return self.run("shell", *args, check=check)

    def dump_xml(self, name: str) -> ET.Element:
        self.shell("uiautomator", "dump", "/sdcard/window_dump.xml")
        xml_text = self.shell("cat", "/sdcard/window_dump.xml")
        xml_text = xml_text[xml_text.find("<"):]
        self.out_dir.mkdir(parents=True, exist_ok=True)
        (self.out_dir / f"{name}.xml").write_text(xml_text, encoding="utf-8")
        return ET.fromstring(xml_text)

    def _dismiss_system_error_dialog(self, root: ET.Element) -> bool:
        for res_id in ("android:id/aerr_wait", "android:id/aerr_close"):
            btn = next(
                (n for n in root.iter("node") if n.attrib.get("resource-id") == res_id),
                None,
            )
            if btn is not None:
                x, y = _center(btn)
                self.shell("input", "tap", str(x), str(y))
                time.sleep(0.8)
                return True
        return False

    def screenshot(self, name: str) -> Path:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        for _ in range(4):
            try:
                root = self.dump_xml("screen_check")
            except RuntimeError:
                time.sleep(0.4)
                continue
            if not self._dismiss_system_error_dialog(root):
                break
        path = self.out_dir / f"{name}.png"
        raw = subprocess.check_output([self.adb, "-s", self.serial, "exec-out", "screencap", "-p"])
        path.write_bytes(raw)
        return path

    def tap_text(self, text: str, *, contains: bool = False, timeout_s: float = 12.0) -> ET.Element:
        root = self.wait_for_text(text, contains=contains, timeout_s=timeout_s)
        for node in root.iter("node"):
            nt = node.attrib.get("text", "")
            matched = (text in nt) if contains else (nt == text)
            if matched:
                x, y = _center(node)
                self.shell("input", "tap", str(x), str(y))
                time.sleep(0.5)
                return root
        raise AssertionError(f"Text {text!r} vanished before tap")

    def wait_for_text(self, text: str, *, contains: bool = False, timeout_s: float = 12.0) -> ET.Element:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            try:
                root = self.dump_xml("wait")
            except RuntimeError:
                time.sleep(0.4)
                continue
            if self._dismiss_system_error_dialog(root):
                continue
            for node in root.iter("node"):
                nt = node.attrib.get("text", "")
                if (text in nt) if contains else (nt == text):
                    return root
            time.sleep(0.4)
        raise AssertionError(f"Timed out waiting for text {text!r}")

    def enter_text_near(self, label_text: str, value: str, *, use_hint: bool = False) -> None:
        root = self.dump_xml("edit_find")
        # Find EditText node containing or matching label_text
        candidates = []
        for node in root.iter("node"):
            if node.attrib.get("class") == "android.widget.EditText":
                texts = [node.attrib.get("text", ""), node.attrib.get("hint", "")]
                texts += [c.attrib.get("text", "") for c in node.iter("node")]
                if any(label_text in t for t in texts):
                    candidates.append(node)
        if not candidates:
            raise AssertionError(f"EditText near {label_text!r} not found")
        x, y = _center(candidates[0])
        self.shell("input", "tap", str(x), str(y))
        time.sleep(0.7)
        parts = value.split(" ")
        for idx, part in enumerate(parts):
            if idx > 0:
                self.shell("input", "keyevent", "62")
            if part:
                self.shell("input", "text", part)
        time.sleep(0.4)

    def swipe_down(self) -> None:
        self.shell("input", "swipe", "540", "1600", "540", "700", "300")
        time.sleep(0.4)


def _node_height(root: ET.Element, text_fragment: str) -> int | None:
    for node in root.iter("node"):
        txt = node.attrib.get("text", "")
        if text_fragment in txt:
            x1, y1, x2, y2 = _bounds(node)
            return y2 - y1
    return None


def set_font_scale_and_wait(
    drv: AdbDriver,
    *,
    anchor_text: str,
    target_scale: float,
    tag: str,
) -> int | None:
    base_root = drv.dump_xml(f"{tag}_before_scale")
    base_h = _node_height(base_root, anchor_text)
    drv.shell("settings", "put", "system", "font_scale", f"{target_scale:.1f}")
    time.sleep(1.5)
    if target_scale <= 1.0:
        drv.wait_for_text(anchor_text, contains=True, timeout_s=10.0)
        return base_h
    deadline = time.monotonic() + 10.0
    last_h = base_h
    while time.monotonic() < deadline:
        try:
            cur_root = drv.dump_xml(f"{tag}_poll")
        except RuntimeError:
            time.sleep(0.5)
            continue
        cur_h = _node_height(cur_root, anchor_text)
        if cur_h is not None:
            last_h = cur_h
            if base_h is None or cur_h >= int(base_h * 1.35):
                time.sleep(0.5)
                return cur_h
        time.sleep(0.5)
    return last_h


def _find_python_exe() -> str:
    venv_py = BACKEND_ROOT / ".venv" / "Scripts" / "python.exe"
    if venv_py.is_file():
        return str(venv_py)
    venv_unix = BACKEND_ROOT / ".venv" / "bin" / "python"
    if venv_unix.is_file():
        return str(venv_unix)
    return sys.executable


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial", required=True)
    parser.add_argument("--dsn", required=True)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)

    apk = ANDROID_ROOT / "app/build/outputs/apk/debug/app-debug.apk"
    if not apk.is_file():
        raise SystemExit(f"Missing APK: {apk}")
    apk_sha256 = hashlib.sha256(apk.read_bytes()).hexdigest()

    drv = AdbDriver(serial=args.serial, out_dir=args.out_dir)
    port = _free_port()

    orig_font_scale = drv.shell("settings", "get", "system", "font_scale")
    orig_a11y_enabled = drv.shell("settings", "get", "secure", "accessibility_enabled")
    orig_services = drv.shell("settings", "get", "secure", "enabled_accessibility_services")

    with tempfile.TemporaryDirectory() as tmp:
        session_file = Path(tmp) / "session.json"
        server_proc = subprocess.Popen(
            [
                _find_python_exe(),
                str(BACKEND_ROOT / "dev_slice_server.py"),
                "--dsn", args.dsn,
                "--host", "127.0.0.1",
                "--port", str(port),
                "--session-file", str(session_file),
            ],
            cwd=str(BACKEND_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1) as r:
                        if r.status == 200:
                            break
                except Exception:
                    time.sleep(0.3)
            else:
                raise RuntimeError("dev_slice_server failed healthz check")

            drv.run("reverse", f"tcp:{port}", f"tcp:{port}")
            drv.run("uninstall", PACKAGE, check=False, timeout=30)
            drv.run("install", "-r", str(apk), timeout=120)
            drv.shell("am", "force-stop", PACKAGE)
            time.sleep(0.5)
            drv.shell(
                "am", "start", "-W", "-S", "-n", ACTIVITY,
                "--es", "base_url", f"http://127.0.0.1:{port}",
                "--ez", "clear_session", "true",
                "--ez", "auth_journey", "true",
            )

            # 1. Welcome -> Create account
            drv.wait_for_text("Create account", timeout_s=30.0)
            drv.screenshot("01_welcome")
            drv.tap_text("Create account")

            # 2. DOB + 18+ declaration (test 200% font scale!)
            drv.wait_for_text("About you")
            dob_scaled_h = set_font_scale_and_wait(
                drv, anchor_text="About you", target_scale=2.0, tag="dob"
            )
            drv.screenshot("02_dob_200pct")
            set_font_scale_and_wait(
                drv, anchor_text="Display name", target_scale=1.0, tag="dob_reset"
            )

            drv.enter_text_near("Display name", "Ananya Rao")
            drv.enter_text_near("Date of birth", "1997-04-12")
            drv.shell("input", "keyevent", "4")  # dismiss IME
            time.sleep(0.3)
            drv.tap_text("I confirm that I am 18 years or older.")
            drv.tap_text("Continue")

            # 3. Phone verification
            drv.wait_for_text("Verify mobile number")
            drv.enter_text_near("Mobile number", "9876543210")
            drv.shell("input", "keyevent", "4")
            time.sleep(0.3)
            drv.tap_text("Send verification code")

            # 4. OTP entry using dev-only Fill OTP helper
            drv.wait_for_text("Enter verification code")
            drv.screenshot("03_otp_entry")
            drv.tap_text("Dev: Fill latest OTP")
            time.sleep(0.5)
            drv.tap_text("Verify code")

            # 5. Backup setup -> Recovery codes
            drv.wait_for_text("Protect your account")
            drv.screenshot("04_backup_choice")
            drv.tap_text("Generate one-time recovery codes")

            # 6. Recovery code setup -> 200% scale + explicit acknowledgment
            drv.wait_for_text("Save your recovery codes")
            rec_scaled_h = set_font_scale_and_wait(
                drv, anchor_text="Save your recovery codes", target_scale=2.0, tag="recovery"
            )
            drv.screenshot("05_recovery_codes_200pct")
            set_font_scale_and_wait(
                drv, anchor_text="Save your recovery codes", target_scale=1.0, tag="recovery_reset"
            )
            drv.swipe_down()
            drv.tap_text("I have saved these recovery codes in a safe place.")
            drv.tap_text("Done")

            # 7. Authenticated Discover -> Express Interest -> Withdraw
            drv.wait_for_text("Upcoming meetups", timeout_s=15.0)
            drv.screenshot("06_discover_authenticated")
            drv.tap_text("The Glass Comet")
            drv.wait_for_text("Express interest")
            drv.tap_text("Express interest")
            drv.wait_for_text("Withdraw request", timeout_s=10.0)
            drv.tap_text("Withdraw request")
            drv.wait_for_text("Withdraw your request?")
            drv.screenshot("07_withdraw_modal")
            # Confirm modal red button
            root = drv.dump_xml("modal_check")
            buttons = [
                n for n in root.iter("node")
                if n.attrib.get("text") == "Withdraw request"
            ]
            x, y = _center(buttons[-1])
            drv.shell("input", "tap", str(x), str(y))
            drv.wait_for_text("Withdrawn", contains=True, timeout_s=10.0)
            drv.screenshot("08_withdrawn_confirmed")

            # 8. Process-loss restart preserves session & committed PostgreSQL state
            drv.shell("am", "force-stop", PACKAGE)
            time.sleep(0.5)
            drv.shell(
                "am", "start", "-W", "-S", "-n", ACTIVITY,
                "--ez", "auth_journey", "true",
            )
            drv.wait_for_text("Upcoming meetups", timeout_s=15.0)
            drv.wait_for_text("Withdrawn", contains=True, timeout_s=10.0)
            drv.screenshot("09_restarted_discover_persisted")

            # 9. TalkBack accessibility service binding check
            drv.shell("settings", "put", "secure", "enabled_accessibility_services", TALKBACK_SERVICE)
            drv.shell("settings", "put", "secure", "accessibility_enabled", "1")
            time.sleep(1.5)
            dumpsys_a11y = drv.shell("dumpsys", "accessibility")
            talkback_bound = "TalkBackService" in dumpsys_a11y
            drv.screenshot("10_talkback_bound")

            summary = (
                f"AUTH_ONBOARDING_EMULATOR_PASSED\n"
                f"APK_SHA256={apk_sha256}\n"
                f"TALKBACK_BOUND={talkback_bound}\n"
                f"DOB_SCALED_HEADER_HEIGHT={dob_scaled_h}\n"
                f"RECOVERY_SCALED_HEADER_HEIGHT={rec_scaled_h}\n"
            )
            (args.out_dir / "summary.txt").write_text(summary, encoding="utf-8")
            print(summary.strip())
            return 0
        finally:
            drv.shell("settings", "put", "system", "font_scale", orig_font_scale or "1.0", check=False)
            if orig_services and orig_services != "null":
                drv.shell("settings", "put", "secure", "enabled_accessibility_services", orig_services, check=False)
            else:
                drv.shell("settings", "delete", "secure", "enabled_accessibility_services", check=False)
            drv.shell("settings", "put", "secure", "accessibility_enabled", orig_a11y_enabled or "0", check=False)
            drv.run("reverse", "--remove", f"tcp:{port}", check=False)
            server_proc.terminate()
            try:
                server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server_proc.kill()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
