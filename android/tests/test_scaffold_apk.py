"""Host-side checks of the assembled Android debug APK."""

import os
import re
import subprocess
from pathlib import Path

import pytest


PACKAGE = "com.day.scaffold"
RECEIVER_PERMISSION = f"{PACKAGE}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"
ANDROID_PROJECT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def apk_tools() -> tuple[Path, Path]:
    sdk = os.environ.get("ANDROID_HOME")
    if not sdk:
        pytest.fail("Set ANDROID_HOME to the Android SDK containing Build Tools 35.0.0.")

    executable = "aapt.exe" if os.name == "nt" else "aapt"
    aapt = Path(sdk).resolve() / "build-tools" / "35.0.0" / executable
    if not aapt.is_file():
        pytest.fail(f"Install Android SDK Build Tools 35.0.0. Missing {aapt}")

    apk = ANDROID_PROJECT / "app/build/outputs/apk/debug/app-debug.apk"
    if not apk.is_file():
        pytest.fail(f"Run the Android wrapper with :app:assembleDebug. Missing {apk}")
    return aapt, apk


def _dump(tools: tuple[Path, Path], kind: str, *arguments: str) -> str:
    aapt, apk = tools
    result = subprocess.run(
        [str(aapt), "dump", kind, str(apk), *arguments],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, f"aapt dump {kind} failed: {result.stderr}"
    return result.stdout


@pytest.fixture(scope="module")
def badging(apk_tools: tuple[Path, Path]) -> list[str]:
    return _dump(apk_tools, "badging").splitlines()


def test_debug_apk_uses_the_scaffold_package_and_sdk_levels(badging: list[str]) -> None:
    package = next(line for line in badging if line.startswith("package: "))
    assert package.startswith(f"package: name='{PACKAGE}' ")
    assert "compileSdkVersion='36'" in package
    assert "sdkVersion:'26'" in badging
    assert "targetSdkVersion:'36'" in badging


def test_debug_apk_declares_the_day_launcher(badging: list[str]) -> None:
    assert "application-label:'Day'" in badging
    launchers = [line for line in badging if line.startswith("launchable-activity:")]
    assert len(launchers) == 1
    assert launchers[0].startswith(f"launchable-activity: name='{PACKAGE}.MainActivity'")


def test_debug_apk_requests_only_least_privilege_transport_and_receiver_permissions(
    apk_tools: tuple[Path, Path],
) -> None:
    manifest = _dump(apk_tools, "xmltree", "AndroidManifest.xml")
    # aapt indents direct manifest children four spaces and their attributes six.
    # Include SDK-gated forms such as uses-permission-sdk-23 in the request list.
    permissions = re.findall(
        r"^    E: (permission|uses-permission[^ ]*) \([^\n]*\)\n((?:^      A:[^\n]*\n)+)",
        manifest,
        re.MULTILINE,
    )
    declared = [attrs for tag, attrs in permissions if tag == "permission"]
    requested = [attrs for tag, attrs in permissions if tag.startswith("uses-permission")]
    assert len(declared) == 1
    receiver_name = rf'^      A: android:name\(0x[\da-f]+\)="{re.escape(RECEIVER_PERMISSION)}"'
    assert re.search(receiver_name, declared[0], re.MULTILINE)
    # The compiled protection level for Android's pure "signature" is 0x2.
    assert re.search(
        r"^      A: android:protectionLevel\(0x[\da-f]+\)=\(type 0x11\)0x2$",
        declared[0],
        re.MULTILINE,
    )

    requested_names: set[str] = set()
    for attrs in requested:
        match = re.search(r'^      A: android:name\(0x[\da-f]+\)="([^"]+)"', attrs, re.MULTILINE)
        assert match is not None
        requested_names.add(match.group(1))
    assert requested_names == {RECEIVER_PERMISSION, "android.permission.INTERNET"}
