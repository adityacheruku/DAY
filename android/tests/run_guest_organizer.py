"""Real two-account journey against an owned, disposable PostgreSQL cluster.

Run with backend/.venv Python (postgres group installed), --postgres-bin DIR.
Add --serial emulator-5554 for real Android sign-in/request/accept/readback.
OTP delivery is the existing dev-only provider, never live SMS/WhatsApp.
Creates no existing-database connections; credentials stay in temporary memory/files.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
import psycopg
from fastapi.testclient import TestClient
import uvicorn
from dev_slice_server import _build_dev_app
from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.adapters.postgres.repository import provision_fixture_plan


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def pg_command(binary, *args):
    # Windows postgres children inherit pipe handles; DEVNULL prevents pg_ctl's
    # completed child from leaving communicate() waiting on a long-lived server.
    result = subprocess.run([str(binary), *map(str, args)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0, timeout=60)
    if result.returncode:
        # Do not echo connection strings, passwords or server logs.
        raise RuntimeError(f"{binary.name} failed (exit {result.returncode})")


@contextmanager
def disposable_postgres(bin_dir):
    with tempfile.TemporaryDirectory(prefix="day-guest-host-") as temp:
        folder = Path(temp)
        password = secrets.token_hex(24)
        pwfile = folder / "password"
        pwfile.write_text(password, encoding="ascii")
        suffix = ".exe" if os.name == "nt" else ""
        binary = lambda name: bin_dir / (name + suffix)
        data = folder / "pgdata"
        port = free_port()
        pg_command(binary("initdb"), "-D", data, "-U", "day_flow", "-A", "scram-sha-256",
            "--pwfile", pwfile, "--encoding=UTF8", "--no-locale")
        try:
            pg_command(binary("pg_ctl"), "-D", data, "-l", folder / "postgres.log",
                "-o", f"-h 127.0.0.1 -p {port}", "-w", "start")
            yield dict(host="127.0.0.1", port=port, dbname="postgres", user="day_flow",
                password=password, connect_timeout=3, options="-c statement_timeout=3000")
        finally:
            if (data / "postmaster.pid").exists():
                pg_command(binary("pg_ctl"), "-D", data, "-m", "fast", "-w", "stop")


def onboard(client, name, phone):
    response = client.post("/auth/v1/onboarding/start", json={"display_name": name,
        "declared_dob": "1996-08-12", "adult_declaration_accepted": True})
    assert response.status_code == 201
    account = response.json()
    headers = {"Authorization": "Bearer " + account["session_token"]}
    assert client.get("/slice/v1/meetups", headers=headers).status_code == 403
    assert client.post("/auth/v1/onboarding/phone/request-otp", headers=headers,
        json={"phone_e164": phone}).status_code == 200
    otp = client.get("/dev-only/auth/latest-otp", params={"phone_e164": phone}).json()["otp_code"]
    assert client.post("/auth/v1/onboarding/phone/verify-otp", headers=headers,
        json={"phone_e164": phone, "otp_code": otp}).status_code == 200
    codes = client.post("/auth/v1/onboarding/backup/recovery-codes/generate", headers=headers).json()
    assert client.post("/auth/v1/onboarding/backup/recovery-codes/acknowledge", headers=headers,
        json={"set_id": codes["set_id"]}).status_code == 200
    return account, headers, codes["recovery_codes"]


def signed_in(client, phone, recovery_code):
    assert client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone}).status_code == 200
    otp = client.get("/dev-only/auth/latest-otp", params={"phone_e164": phone}).json()["otp_code"]
    result = client.post("/auth/v1/signin/verify-otp", json={"phone_e164": phone, "otp_code": otp})
    assert result.status_code == 200
    headers = {"Authorization": "Bearer " + result.json()["session_token"]}
    assert client.post("/auth/v1/signin/new-device/verify-backup", headers=headers,
        json={"recovery_code": recovery_code}).status_code == 200
    return headers


def run_device(serial, app, guest_codes, host_codes, output, manual=False):
    # Reuse actions, but never retain hierarchy dumps containing sign-in secrets.
    from run_auth_onboarding import AdbDriver, ACTIVITY, PACKAGE

    class PrivateDriver(AdbDriver):
        def dump_xml(self, name):
            self.shell("uiautomator", "dump", "/sdcard/day_flow_window.xml")
            raw = self.shell("cat", "/sdcard/day_flow_window.xml")
            self.shell("rm", "/sdcard/day_flow_window.xml")
            return ET.fromstring(raw[raw.find("<"):])

    drv = PrivateDriver(serial=serial, out_dir=output)
    apk = ROOT / "android/app/build/outputs/apk/debug/app-debug.apk"
    assert apk.is_file(), "Build the debug APK first"
    drv.run("install", "-r", str(apk), timeout=120)
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    original_scale = drv.shell("settings", "get", "system", "font_scale")
    try:
        deadline = time.monotonic() + 15
        while not server.started:
            assert time.monotonic() < deadline, "Local server startup timed out"
            time.sleep(.1)
        drv.run("reverse", f"tcp:{port}", f"tcp:{port}")
        drv.shell("settings", "put", "system", "font_scale", "1.0")

        def login(phone, code):
            drv.shell("am", "force-stop", PACKAGE)
            drv.shell("am", "start", "-W", "-n", ACTIVITY,
                "--es", "base_url", f"http://127.0.0.1:{port}",
                "--ez", "auth_journey", "true", "--ez", "clear_session", "true")
            drv.tap_text("Sign in", timeout_s=30)
            drv.enter_text_near("Mobile number", phone.removeprefix("+91"))
            drv.shell("input", "keyevent", "4")
            drv.tap_text("Continue")
            drv.wait_for_text("Enter verification code")
            drv.tap_text("Dev: Fill latest OTP")
            drv.tap_text("Verify code")
            drv.wait_for_text("Confirm backup method")
            drv.enter_text_near("One-time recovery code", code)
            drv.shell("input", "keyevent", "4")
            drv.tap_text("Verify recovery code")
            drv.wait_for_text("Upcoming meetups", timeout_s=20)

        login("+919000001001", guest_codes[0])
        if manual:
            input("Guest is signed in. Open The Glass Comet, tap Express interest, then press Enter here. ")
        else:
            drv.tap_text("The Glass Comet")
            drv.tap_text("Express interest")
        drv.wait_for_text("Awaiting organizer approval. No place is reserved.")
        drv.screenshot("01_guest_pending")
        login("+919000001002", host_codes[0])
        if manual:
            input("Host is signed in. Open My activity > The Glass Comet > Review requests, then press Enter. ")
        else:
            drv.tap_text("My activity")
            drv.wait_for_text("Meetups you organize")
            drv.tap_text("The Glass Comet")
            drv.tap_text("Review requests")
        drv.wait_for_text("Guest One", contains=True)
        drv.screenshot("02_host_pending_inbox")
        if manual:
            input("Check the pending Guest One request. Tap Accept request, then press Enter. ")
        else:
            drv.tap_text("Accept request")
        drv.wait_for_text("Seat confirmed")
        drv.screenshot("03_host_seat_confirmed")
        login("+919000001001", guest_codes[1])
        drv.tap_text("The Glass Comet")
        drv.wait_for_text("Your guest place is confirmed.")
        drv.screenshot("04_guest_seat_confirmed")
        if manual:
            input("Guest is signed in again and the confirmed place is visible. Inspect it, then press Enter. ")
        drv.shell("settings", "put", "system", "font_scale", "2.0")
        time.sleep(2)
        drv.wait_for_text("Your guest place is confirmed.")
        drv.screenshot("05_guest_confirmed_200pct")
        drv.shell("am", "force-stop", PACKAGE)
        drv.shell("am", "start", "-W", "-n", ACTIVITY, "--ez", "auth_journey", "true")
        drv.wait_for_text("Upcoming meetups", timeout_s=20)
        drv.tap_text("The Glass Comet")
        drv.wait_for_text("Your guest place is confirmed.")
        return {"device_journey": "passed", "apk_sha256": hashlib.sha256(apk.read_bytes()).hexdigest(),
            "login": "Android OTP plus recovery code; dev-only OTP delivery",
            "process_restart_readback": "passed", "talkback": "not tested"}
    finally:
        drv.shell("settings", "put", "system", "font_scale", original_scale or "1.0", check=False)
        drv.shell("am", "force-stop", PACKAGE, check=False)
        drv.run("reverse", "--remove", f"tcp:{port}", check=False)
        server.should_exit = True
        thread.join(timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres-bin", type=Path, required=True)
    parser.add_argument("--serial", help="An explicitly selected disposable emulator")
    parser.add_argument("--manual", action="store_true", help="Pause for human request/accept actions; requires --serial")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "android/review-evidence/guest-organizer")
    args = parser.parse_args()
    if args.manual and not args.serial:
        parser.error("--manual requires --serial")
    with disposable_postgres(args.postgres_bin) as connection:
        dsn = psycopg.conninfo.make_conninfo(**connection)
        with psycopg.connect(**connection) as conn:
            version = conn.execute("SHOW server_version").fetchone()[0]
            conn.commit()
            apply_migrations(conn)
            provision_fixture_plan(conn, plan_id="guest-host-flow", organizer_id="fixture-host",
                movie_id="movie-glass-comet", theatre_id="theatre-lantern-hall",
                theatre_timezone="Asia/Kolkata", starts_at=datetime.now(timezone.utc) + timedelta(days=2), capacity=1)
        app = _build_dev_app(dsn=dsn, in_memory=False, session_file=None)
        with TestClient(app) as client:
            host, host_headers, host_codes = onboard(client, "Host One", "+919000001002")
            guest, guest_headers, guest_codes = onboard(client, "Guest One", "+919000001001")
            with psycopg.connect(**connection) as conn:
                conn.execute("UPDATE plans SET organizer_id=%s WHERE id='guest-host-flow'", (host["account_id"],))
            path = "/slice/v1/meetups/guest-host-flow"
            inbox = "/slice/v1/organizer/meetups/guest-host-flow/requests"
            assert client.get(path).status_code == 401
            assert client.get(inbox, headers=guest_headers).status_code == 404
            assert client.get(path, headers=host_headers).json()["meetup"]["is_organizer"] is True
            assert client.get(path, headers=guest_headers).json()["meetup"]["is_organizer"] is False
            if args.serial:
                report = run_device(args.serial, app, guest_codes, host_codes, args.out_dir, args.manual)
            else:
                guest_login = signed_in(client, "+919000001001", guest_codes[0])
                host_login = signed_in(client, "+919000001002", host_codes[0])
                created = client.post(path + "/interest", headers=guest_login)
                assert created.status_code == 201 and created.json()["approved_count"] == 0
                request_id = created.json()["request"]["request_id"]
                assert client.get(inbox, headers=host_login).json()["requests"][0]["status"] == "pending"
                assert client.post(inbox + f"/{request_id}/approve", headers=guest_login).status_code == 404
                assert client.post(inbox + f"/{request_id}/approve", headers=host_login).status_code == 200
                report = {"api_journey": "passed", "device_journey": "not run"}
            requests = client.get(inbox, headers=host_headers).json()
            assert len(requests["requests"]) == 1
            assert requests["requests"][0]["status"] == "approved"
            assert requests["approved_count"] == 1 and requests["available_seats"] == 0
            request_id = requests["requests"][0]["request_id"]
            replay = client.post(inbox + f"/{request_id}/approve", headers=host_headers)
            assert replay.status_code == 200 and replay.json()["outcome"] == "unchanged"
            assert replay.json()["plan_version"] == requests["version"]
            assert client.post(path + "/interest", headers=guest_headers).status_code == 409
            fresh = _build_dev_app(dsn=dsn, in_memory=False, session_file=None)
            with TestClient(fresh) as restarted:
                meetup = restarted.get(path, headers=guest_headers).json()["meetup"]
                assert meetup["my_request"]["status"] == "approved"
                assert meetup["approved_count"] == 1 and meetup["available_seats"] == 0
                assert "requests" not in meetup
            report.update({"postgres_version": version, "backend_restart_readback": "passed",
                "duplicate_accept_unchanged": "passed", "seat_counts": "1 confirmed / 0 available",
                "production_readiness": False, "otp_delivery": "dev-only fake provider"})
            report["source_sha256"] = {
                path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
                for path in (
                    "backend/day_backend/transport/app.py",
                    "backend/day_backend/transport/schemas.py",
                    "android/app/src/main/kotlin/com/day/scaffold/meetup/domain/MeetupDomain.kt",
                    "android/app/src/main/kotlin/com/day/scaffold/meetup/data/HttpMeetupRepository.kt",
                    "android/app/src/main/kotlin/com/day/scaffold/meetup/ui/MeetupController.kt",
                    "android/app/src/main/kotlin/com/day/scaffold/meetup/ui/MeetupScreens.kt",
                    "android/tests/run_guest_organizer.py",
                )
            }
            args.out_dir.mkdir(parents=True, exist_ok=True)
            (args.out_dir / "verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
