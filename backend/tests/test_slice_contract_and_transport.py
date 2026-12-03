"""Tests for the B01 connected-slice FastAPI transport, fail-closed auth, and contract."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

from fastapi.testclient import TestClient

from day_backend.application.models import StoredPlan, StoredRequest
from day_backend.application.ports import CommitUncertainError, ContentionError
from day_backend.application.services import MeetupParticipationService
from day_backend.domain.request_transitions import RequestStatus
from day_backend.transport.app import create_slice_app
from day_backend.transport.auth import (
    AuthenticatedActor,
    AuthenticationRequiredError,
    VerificationState,
    parse_bearer_token,
)


START = datetime(2030, 6, 15, 18, 30, tzinfo=timezone.utc)
BEFORE = START - timedelta(hours=2)
ROOT = Path(__file__).resolve().parents[2]


class _MemState:
    def __init__(self) -> None:
        self.clock = BEFORE
        self.plans: dict[str, StoredPlan] = {
            "plan-1": StoredPlan(
                plan_id="plan-1",
                organizer_id="org-mira-1",
                movie_id="movie-glass-comet",
                theatre_id="theatre-lantern-hall",
                theatre_timezone="Asia/Kolkata",
                starts_at=START,
                capacity=1,
                cancelled=False,
                cancelled_at=None,
                version=1,
                created_at=BEFORE - timedelta(days=1),
                updated_at=BEFORE - timedelta(days=1),
            ),
        }
        self.requests: dict[str, StoredRequest] = {}
        self.fail_on_commit: Exception | None = None
        self.fail_on_lock: Exception | None = None


class _Tx:
    def __init__(self, st: _MemState) -> None:
        self._st = st
        self._plans = dict(st.plans)
        self._requests = dict(st.requests)
        self._wrote = False

    def lock_active_account(self, account_id: str) -> bool:
        return False

    def lock_plan(self, plan_id: str) -> StoredPlan | None:
        if self._st.fail_on_lock is not None:
            raise self._st.fail_on_lock
        return self._plans.get(plan_id)

    def lock_request_by_id(self, plan_id: str, request_id: str) -> StoredRequest | None:
        req = self._requests.get(request_id)
        return req if req is not None and req.plan_id == plan_id else None

    def lock_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        for req in self._requests.values():
            if req.plan_id == plan_id and req.requester_id == requester_id:
                return req
        return None

    def count_approved_requests(self, plan_id: str) -> int:
        return sum(
            1
            for req in self._requests.values()
            if req.plan_id == plan_id and req.status is RequestStatus.APPROVED
        )

    def read_clock(self) -> datetime:
        return self._st.clock

    def insert_request(self, *, request_id: str, plan_id: str, requester_id: str, status: RequestStatus, created_at: datetime) -> StoredRequest:
        self._wrote = True
        row = StoredRequest(request_id, plan_id, requester_id, status, None, None, created_at, created_at)
        self._requests[request_id] = row
        return row

    def update_request_status(self, *, request_id: str, status: RequestStatus, decided_at: datetime | None, withdrawn_at: datetime | None, updated_at: datetime) -> StoredRequest:
        self._wrote = True
        row = replace(self._requests[request_id], status=status, decided_at=decided_at, withdrawn_at=withdrawn_at, updated_at=updated_at)
        self._requests[request_id] = row
        return row

    def advance_plan(self, *, plan_id: str, updated_at: datetime, new_capacity: int | None = None, cancelled_at: datetime | None = None) -> StoredPlan:
        self._wrote = True
        p = self._plans[plan_id]
        updated = replace(
            p,
            capacity=new_capacity if new_capacity is not None else p.capacity,
            cancelled=True if cancelled_at is not None else p.cancelled,
            cancelled_at=cancelled_at if cancelled_at is not None else p.cancelled_at,
            version=p.version + 1,
            updated_at=updated_at,
        )
        self._plans[plan_id] = updated
        return updated

    def commit(self) -> None:
        self._st.plans = self._plans
        self._st.requests = self._requests
        if self._wrote and self._st.fail_on_commit is not None:
            err = self._st.fail_on_commit
            self._st.fail_on_commit = None
            raise err


class _ReadTx:
    def __init__(self, st: _MemState) -> None:
        self._st = st

    def get_plan(self, plan_id: str) -> StoredPlan | None:
        return self._st.plans.get(plan_id)

    def list_plans(self) -> tuple[StoredPlan, ...]:
        return tuple(sorted(self._st.plans.values(), key=lambda p: (p.starts_at, p.plan_id)))

    def get_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        for req in self._st.requests.values():
            if req.plan_id == plan_id and req.requester_id == requester_id:
                return req
        return None

    def list_requests_for_requester(self, requester_id: str) -> tuple[StoredRequest, ...]:
        return tuple(r for r in self._st.requests.values() if r.requester_id == requester_id)

    def list_requests_for_plan(self, plan_id: str) -> tuple[StoredRequest, ...]:
        return tuple(r for r in self._st.requests.values() if r.plan_id == plan_id)

    def count_approved_requests(self, plan_id: str) -> int:
        return sum(1 for r in self._st.requests.values() if r.plan_id == plan_id and r.status is RequestStatus.APPROVED)

    def list_approved_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for r in self._st.requests.values():
            if r.status is RequestStatus.APPROVED:
                counts[r.plan_id] = counts.get(r.plan_id, 0) + 1
        return counts

    def read_clock(self) -> datetime:
        return self._st.clock


class _UoW:
    def __init__(self, st: _MemState) -> None:
        self._st = st

    @contextmanager
    def write_transaction(self):
        tx = _Tx(self._st)
        yield tx
        tx.commit()

    @contextmanager
    def read_transaction(self):
        yield _ReadTx(self._st)


class _TestAuthBoundary:
    def __init__(self, tokens: dict[str, AuthenticatedActor]) -> None:
        self._tokens = tokens

    def authenticate(self, authorization_header: str | None) -> AuthenticatedActor:
        token = parse_bearer_token(authorization_header)
        actor = self._tokens.get(token)
        if actor is None:
            raise AuthenticationRequiredError("Invalid token")
        return actor


def _actors() -> dict[str, AuthenticatedActor]:
    return {
        "tok-guest-1": AuthenticatedActor("guest-1", "Aarav Mehta", 28, True, True, VerificationState.ELIGIBLE),
        "tok-guest-2": AuthenticatedActor("guest-2", "Nisha Verma", 26, True, True, VerificationState.ELIGIBLE),
        "tok-org": AuthenticatedActor("org-mira-1", "Mira Sol", 31, True, True, VerificationState.ELIGIBLE),
        "tok-unverified-phone": AuthenticatedActor("guest-phone", "Rohan", 24, False, True, VerificationState.PHONE_UNVERIFIED),
        "tok-no-18-decl": AuthenticatedActor("guest-decl", "Rhea", 24, True, False, VerificationState.AGE_DECLARATION_REQUIRED),
        "tok-uncertain": AuthenticatedActor("guest-unc", "Kabir", 24, True, True, VerificationState.UNCERTAIN_PENDING_APPEAL),
    }


def test_guest_request_host_acceptance_confirms_one_place_and_is_private() -> None:
    st = _MemState()
    app = create_slice_app(
        service=MeetupParticipationService(_UoW(st)),
        access_boundary=_TestAuthBoundary(_actors()),
    )
    guest = {"Authorization": "Bearer tok-guest-1"}
    other = {"Authorization": "Bearer tok-guest-2"}
    host = {"Authorization": "Bearer tok-org"}
    with TestClient(app) as client:
        assert client.get("/slice/v1/meetups/plan-1", headers=guest).json()["meetup"]["is_organizer"] is False
        assert client.get("/slice/v1/meetups/plan-1", headers=host).json()["meetup"]["is_organizer"] is True
        request = client.post("/slice/v1/meetups/plan-1/interest", headers=guest)
        assert request.status_code == 201
        rid = request.json()["request"]["request_id"]
        assert request.json()["approved_count"] == 0
        inbox = f"/slice/v1/organizer/meetups/plan-1/requests"
        approve = f"{inbox}/{rid}/approve"
        assert client.get(inbox, headers=other).status_code == 404
        assert client.post(approve, headers=guest).status_code == 404
        requests = client.get(inbox, headers=host).json()["requests"]
        assert [(r["request_id"], r["status"]) for r in requests] == [(rid, "pending")]
        accepted = client.post(approve, headers=host)
        assert accepted.status_code == 200
        assert accepted.json()["approved_count"] == 1
        assert accepted.json()["available_seats"] == 0
        # Matching current-state retry is harmless and allocates no second seat.
        replay = client.post(approve, headers=host)
        assert replay.json()["outcome"] == "unchanged"
        assert replay.json()["plan_version"] == accepted.json()["plan_version"]
        assert client.post("/slice/v1/meetups/plan-1/interest", headers=other).status_code == 409
        reloaded = client.get("/slice/v1/meetups/plan-1", headers=guest).json()["meetup"]
        assert reloaded["my_request"]["status"] == "approved"
        assert reloaded["approved_count"] == 1 and reloaded["available_seats"] == 0
        assert "requests" not in reloaded


def test_default_slice_app_fails_closed_without_auth_or_actor_header_bypass() -> None:
    app = create_slice_app()
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        # Caller-controlled actor header is ignored and production missing auth fails closed (503).
        resp = client.get(
            "/slice/v1/meetups",
            headers={"Authorization": "Bearer any", "X-Actor-Id": "org-mira-1"},
        )
        assert resp.status_code == 503
        assert resp.json()["code"] == "authentication_unavailable"

        # Even if auth boundary is wired, caller-controlled X-Actor-Id without Bearer fails 401.
        auth_only = create_slice_app(access_boundary=_TestAuthBoundary(_actors()))
        with TestClient(auth_only) as auth_client:
            unauth = auth_client.get("/slice/v1/meetups", headers={"X-Actor-Id": "guest-1"})
            assert unauth.status_code == 401
            assert unauth.json()["code"] == "authentication_required"


def test_access_gates_enforce_mobile_declaration_and_non_punitive_uncertainty() -> None:
    st = _MemState()
    svc = MeetupParticipationService(_UoW(st))
    app = create_slice_app(service=svc, access_boundary=_TestAuthBoundary(_actors()))
    with TestClient(app) as client:
        r_phone = client.get("/slice/v1/meetups", headers={"Authorization": "Bearer tok-unverified-phone"})
        assert r_phone.status_code == 403
        assert r_phone.json()["code"] == "mobile_verification_required"

        r_decl = client.get("/slice/v1/meetups", headers={"Authorization": "Bearer tok-no-18-decl"})
        assert r_decl.status_code == 403
        assert r_decl.json()["code"] == "adult_declaration_required"

        # Verification uncertainty exposes retry + appeal path and is never treated as fraud.
        r_unc = client.get("/slice/v1/meetups", headers={"Authorization": "Bearer tok-uncertain"})
        assert r_unc.status_code == 403
        body = r_unc.json()
        assert body["code"] == "verification_uncertain"
        assert body["retry_supported"] is True
        assert body["appeal_supported"] is True

        # Self-only access inspection succeeds for uncertain actor; public meetups keep it private.
        r_me = client.get("/slice/v1/me/access", headers={"Authorization": "Bearer tok-uncertain"})
        assert r_me.status_code == 200
        assert r_me.json()["access_eligible"] is False
        assert r_me.json()["appeal_supported"] is True


def test_connected_transport_end_to_end_and_error_mappings() -> None:
    st = _MemState()
    svc = MeetupParticipationService(_UoW(st), id_generator=iter(["req-1", "req-2"]).__next__)
    app = create_slice_app(service=svc, access_boundary=_TestAuthBoundary(_actors()))

    with TestClient(app) as client:
        # Discovery shows fixture meetup, zero roster leakage, name+age only
        disc = client.get("/slice/v1/meetups", headers={"Authorization": "Bearer tok-guest-1"})
        assert disc.status_code == 200
        meetup = disc.json()["meetups"][0]
        assert meetup["title"] == "The Glass Comet"
        assert meetup["organizer_name"] == "Mira Sol"
        assert meetup["organizer_age"] == 31
        assert meetup["my_request"] is None
        assert "verification_state" not in meetup

        # Guest-1 and Guest-2 express interest
        c1 = client.post("/slice/v1/meetups/plan-1/interest", headers={"Authorization": "Bearer tok-guest-1"})
        assert c1.status_code == 201
        req1_id = c1.json()["request"]["request_id"]
        c2 = client.post("/slice/v1/meetups/plan-1/interest", headers={"Authorization": "Bearer tok-guest-2"})
        assert c2.status_code == 201
        req2_id = c2.json()["request"]["request_id"]

        # Guest-1 cannot view organizer review or approve requests (404 private-safe)
        assert (
            client.get(
                "/slice/v1/organizer/meetups/plan-1/requests",
                headers={"Authorization": "Bearer tok-guest-1"},
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/slice/v1/organizer/meetups/plan-1/requests/{req1_id}/approve",
                headers={"Authorization": "Bearer tok-guest-1"},
            ).status_code
            == 404
        )
        # Guest-2 cannot withdraw Guest-1's request (404 private-safe)
        assert (
            client.post(
                f"/slice/v1/meetups/plan-1/requests/{req1_id}/withdraw",
                headers={"Authorization": "Bearer tok-guest-2"},
            ).status_code
            == 404
        )

        # Organizer approves req1 -> full blocks req2 approval with 409 full
        org_list = client.get(
            "/slice/v1/organizer/meetups/plan-1/requests",
            headers={"Authorization": "Bearer tok-org"},
        )
        assert org_list.status_code == 200
        assert len(org_list.json()["requests"]) == 2
        assert "verification_state" not in org_list.json()["requests"][0]

        app1 = client.post(
            f"/slice/v1/organizer/meetups/plan-1/requests/{req1_id}/approve",
            headers={"Authorization": "Bearer tok-org"},
        )
        assert app1.status_code == 200
        assert app1.json()["request"]["status"] == "approved"
        assert app1.json()["available_seats"] == 0

        app2 = client.post(
            f"/slice/v1/organizer/meetups/plan-1/requests/{req2_id}/approve",
            headers={"Authorization": "Bearer tok-org"},
        )
        assert app2.status_code == 409
        assert app2.json()["code"] == "full"

        # Uncertain withdrawal commit returns 503 commit_uncertain; Check latest status reads authoritative state
        st.fail_on_commit = CommitUncertainError("lost commit ack")
        w1 = client.post(
            f"/slice/v1/meetups/plan-1/requests/{req1_id}/withdraw",
            headers={"Authorization": "Bearer tok-guest-1"},
        )
        assert w1.status_code == 503
        assert w1.json()["code"] == "commit_uncertain"

        chk = client.get(
            "/slice/v1/meetups/plan-1/my-request",
            headers={"Authorization": "Bearer tok-guest-1"},
        )
        assert chk.status_code == 200
        assert chk.json()["request"]["status"] == "withdrawn"

        # Resize requires If-Plan-Version -> 428 missing, 412 stale, 200 applied
        assert (
            client.patch(
                "/slice/v1/organizer/meetups/plan-1/capacity",
                json={"capacity": 4},
                headers={"Authorization": "Bearer tok-org"},
            ).status_code
            == 428
        )
        assert (
            client.patch(
                "/slice/v1/organizer/meetups/plan-1/capacity",
                json={"capacity": 4},
                headers={"Authorization": "Bearer tok-org", "If-Plan-Version": "1"},
            ).status_code
            == 412
        )
        current_ver = chk.json()["version"]
        resized = client.patch(
            "/slice/v1/organizer/meetups/plan-1/capacity",
            json={"capacity": 4},
            headers={"Authorization": "Bearer tok-org", "If-Plan-Version": str(current_ver)},
        )
        assert resized.status_code == 200
        assert resized.json()["capacity"] == 4

        # Cancel meetup -> subsequent decline fails 409 closed
        cancelled = client.post(
            "/slice/v1/organizer/meetups/plan-1/cancel",
            headers={
                "Authorization": "Bearer tok-org",
                "If-Plan-Version": str(resized.json()["plan_version"]),
            },
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["cancelled"] is True
        dec_closed = client.post(
            f"/slice/v1/organizer/meetups/plan-1/requests/{req2_id}/decline",
            headers={"Authorization": "Bearer tok-org"},
        )
        assert dec_closed.status_code == 409
        assert dec_closed.json()["code"] == "closed"

        # Contention maps cleanly to 503
        st.fail_on_lock = ContentionError("lock timeout", is_lock_timeout=True)
        cont = client.post(
            "/slice/v1/meetups/plan-1/interest",
            headers={"Authorization": "Bearer tok-guest-1"},
        )
        assert cont.status_code == 503
        assert cont.json()["code"] == "lock_timeout"


def test_strict_capacity_and_bounded_version_header_reject_without_mutation() -> None:
    st = _MemState()
    st.plans["plan-1"] = replace(st.plans["plan-1"], capacity=2)
    svc = MeetupParticipationService(_UoW(st))
    app = create_slice_app(service=svc, access_boundary=_TestAuthBoundary(_actors()))
    with TestClient(app) as client:
        before = st.plans["plan-1"]
        for bad_payload in (
            {"capacity": True},
            {"capacity": False},
            {"capacity": "4"},
            {"capacity": 4.0},
        ):
            resp = client.patch(
                "/slice/v1/organizer/meetups/plan-1/capacity",
                json=bad_payload,
                headers={"Authorization": "Bearer tok-org", "If-Plan-Version": "1"},
            )
            assert resp.status_code == 422, f"{bad_payload!r} returned {resp.status_code}"
            assert resp.json()["code"] == "validation_error"
            assert st.plans["plan-1"] == before

        for bad_version in ("0", "-1", "+1", "abc", "9" * 4301, "9223372036854775808"):
            resize_resp = client.patch(
                "/slice/v1/organizer/meetups/plan-1/capacity",
                json={"capacity": 4},
                headers={"Authorization": "Bearer tok-org", "If-Plan-Version": bad_version},
            )
            assert resize_resp.status_code == 400
            assert resize_resp.json()["code"] == "invalid_plan_version"
            assert st.plans["plan-1"] == before

            cancel_resp = client.post(
                "/slice/v1/organizer/meetups/plan-1/cancel",
                headers={"Authorization": "Bearer tok-org", "If-Plan-Version": bad_version},
            )
            assert cancel_resp.status_code == 400
            assert cancel_resp.json()["code"] == "invalid_plan_version"
            assert st.plans["plan-1"] == before



def test_matching_bigint_plan_versions_can_resize_and_cancel() -> None:
    st = _MemState()
    large_version = 2_147_483_648
    st.plans["plan-1"] = replace(st.plans["plan-1"], version=large_version)
    app = create_slice_app(
        service=MeetupParticipationService(_UoW(st)),
        access_boundary=_TestAuthBoundary(_actors()),
    )
    with TestClient(app) as client:
        resized = client.patch(
            "/slice/v1/organizer/meetups/plan-1/capacity",
            json={"capacity": 4},
            headers={"Authorization": "Bearer tok-org", "If-Plan-Version": str(large_version)},
        )
        assert resized.status_code == 200
        assert resized.json()["plan_version"] == large_version + 1
        assert st.plans["plan-1"].capacity == 4
        cancelled = client.post(
            "/slice/v1/organizer/meetups/plan-1/cancel",
            headers={"Authorization": "Bearer tok-org", "If-Plan-Version": str(large_version + 1)},
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["plan_version"] == large_version + 2
        assert st.plans["plan-1"].cancelled is True

def _parse_scalar(raw: str) -> object:
    if raw == "{}":
        return {}
    if raw == "[]":
        return []
    if raw == "true":
        return True
    if raw == "false":
        return False
    if raw == "null":
        return None
    if len(raw) >= 2 and raw[0] == "'" and raw[-1] == "'":
        return raw[1:-1].replace("''", "'")
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        return raw[1:-1]
    if re.fullmatch(r"-?[0-9]+", raw):
        return int(raw)
    if re.fullmatch(r"-?[0-9]+\.[0-9]+", raw):
        return float(raw)
    return raw


def _split_yaml_key_val(text: str) -> tuple[str, str | None]:
    in_sq = False
    in_dq = False
    for idx, ch in enumerate(text):
        if ch == "'" and not in_dq:
            in_sq = not in_sq
        elif ch == '"' and not in_sq:
            in_dq = not in_dq
        elif ch == ":" and not in_sq and not in_dq:
            if idx + 1 == len(text):
                return str(_parse_scalar(text[:idx].strip())), None
            if text[idx + 1] == " ":
                return str(_parse_scalar(text[:idx].strip())), text[idx + 2 :].strip()
    raise ValueError(f"Expected YAML key:value pair, got: {text!r}")


def _parse_block_yaml(text: str) -> dict[str, object]:
    lines: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        lines.append((indent, raw_line.strip()))

    def parse_list(idx: int, indent: int) -> tuple[list[object], int]:
        out: list[object] = []
        while idx < len(lines) and lines[idx][0] == indent and lines[idx][1].startswith("-"):
            rest = lines[idx][1][1:].strip()
            if not rest:
                idx += 1
                item, idx = parse_node(idx, lines[idx][0])
                out.append(item)
            else:
                try:
                    k, v = _split_yaml_key_val(rest)
                except ValueError:
                    out.append(_parse_scalar(rest))
                    idx += 1
                else:
                    entry: dict[str, object] = {}
                    item_indent = indent + 2
                    if v is None:
                        idx += 1
                        if idx < len(lines) and lines[idx][0] > item_indent:
                            sub, idx = parse_node(idx, lines[idx][0])
                            entry[k] = sub
                        else:
                            entry[k] = {}
                    else:
                        entry[k] = _parse_scalar(v)
                        idx += 1
                    while idx < len(lines) and lines[idx][0] == item_indent and not lines[idx][1].startswith("-"):
                        nk, nv = _split_yaml_key_val(lines[idx][1])
                        if nv is None:
                            idx += 1
                            if idx < len(lines) and (
                                lines[idx][0] > item_indent
                                or (lines[idx][0] == item_indent and lines[idx][1].startswith("-"))
                            ):
                                sub_val, idx = parse_node(idx, lines[idx][0])
                                entry[nk] = sub_val
                            else:
                                entry[nk] = {}
                        else:
                            entry[nk] = _parse_scalar(nv)
                            idx += 1
                    out.append(entry)
        return out, idx

    def parse_dict(idx: int, indent: int) -> tuple[dict[str, object], int]:
        out: dict[str, object] = {}
        while idx < len(lines) and lines[idx][0] == indent and not lines[idx][1].startswith("-"):
            k, v = _split_yaml_key_val(lines[idx][1])
            if k in out:
                raise ValueError(f"Duplicate mapping key: {k!r}")
            if v is None:
                idx += 1
                if idx < len(lines) and (
                    lines[idx][0] > indent
                    or (lines[idx][0] == indent and lines[idx][1].startswith("-"))
                ):
                    sub_val, idx = parse_node(idx, lines[idx][0])
                    out[k] = sub_val
                else:
                    out[k] = {}
            else:
                out[k] = _parse_scalar(v)
                idx += 1
        return out, idx

    def parse_node(idx: int, indent: int) -> tuple[object, int]:
        if lines[idx][1].startswith("-"):
            return parse_list(idx, indent)
        return parse_dict(idx, indent)

    parsed, final_idx = parse_node(0, lines[0][0])
    assert final_idx == len(lines)
    assert isinstance(parsed, dict)
    return parsed


def _resolve_pointer(doc: dict[str, object], ref: str) -> object:
    assert ref.startswith("#/"), f"Non-local $ref: {ref}"
    cur: object = doc
    for part in ref[2:].split("/"):
        key = part.replace("~1", "/").replace("~0", "~")
        assert isinstance(cur, dict) and key in cur, f"Broken $ref: {ref}"
        cur = cur[key]
    return cur


def test_implemented_routes_match_slice_contract_document() -> None:
    app = create_slice_app()
    expected_openapi = app.openapi()
    spec_text = (ROOT / "docs/api/b01-connected-slice-openapi.yaml").read_text(encoding="utf-8")
    doc = _parse_block_yaml(spec_text)

    assert doc == expected_openapi
    assert doc["openapi"] == "3.1.0"

    components = doc["components"]
    assert isinstance(components, dict)
    security_schemes = components["securitySchemes"]
    assert isinstance(security_schemes, dict) and "BearerAuth" in security_schemes

    paths = doc["paths"]
    assert isinstance(paths, dict)
    param_count = 0
    for path, ops in paths.items():
        assert isinstance(ops, dict)
        for method, op in ops.items():
            assert isinstance(op, dict)
            if path.startswith("/slice/v1/"):
                assert op.get("security") == [{"BearerAuth": []}], (path, method)
            for param in op.get("parameters", []):
                assert isinstance(param, dict)
                param_count += 1
                assert "schema" in param or "content" in param, (path, method, param)
            if path.endswith("/capacity") and method == "patch":
                header_names = {p["name"] for p in op["parameters"] if p["in"] == "header"}
                assert "If-Plan-Version" in header_names
                req_schema = op["requestBody"]["content"]["application/json"]["schema"]
                assert req_schema["$ref"] == "#/components/schemas/ResizeCapacityRequest"
            if path.endswith("/cancel") and method == "post":
                header_names = {p["name"] for p in op["parameters"] if p["in"] == "header"}
                assert "If-Plan-Version" in header_names
            for status_code, resp in op["responses"].items():
                schema_obj = resp["content"]["application/json"]["schema"]
                if "$ref" in schema_obj:
                    _resolve_pointer(doc, schema_obj["$ref"])
    assert param_count == 14
