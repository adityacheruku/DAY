"""FastAPI transport factory for the B01 connected vertical slice.

Exposes only the explicit connected-slice routes over ``MeetupParticipationService``
and a fail-closed ``AccessBoundary``. Preserves ``day_backend.main:app`` (/healthz)
and frozen ``docs/api/openapi.yaml`` untouched.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Path, Response, Security, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from day_backend.adapters.auth_providers import TrustedProxyConfig
from day_backend.application.auth_services import AuthService
from day_backend.application.creation import (
    CreateMeetupOutcome,
    CreateMeetupReason,
    CreateMeetupResult,
    MeetupCreationService,
)
from day_backend.application.models import (
    MeetupSummaryView,
    MutationOutcome,
    MutationReason,
    ReadOutcome,
    RequestView,
)
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.auth import (
    AccessBoundary,
    AccessEligibilityError,
    AuthenticatedActor,
    AuthenticationRequiredError,
    AuthenticationUnavailableError,
    FailClosedAccessBoundary,
    SessionAccessBoundary,
    VerificationState,
    require_browse_actor,
    require_eligible_actor,
)
from day_backend.transport.auth_app import create_auth_router
from day_backend.transport.fixtures import DEFAULT_FIXTURE_CATALOG, FixtureActorDisplay, FixtureCatalog
from day_backend.transport.schemas import (
    AccessStatusResponse,
    CancelPlanResponse,
    CatalogMovie,
    CatalogResponse,
    CatalogTheatre,
    CreateMeetupRequest,
    ErrorEnvelope,
    HealthResponse,
    MeetupDetailResponse,
    MeetupListResponse,
    MeetupSummaryPayload,
    MyRequestStatusResponse,
    OrganizerRequestPayload,
    OrganizerRequestsResponse,
    RequestMutationResponse,
    RequestRecordPayload,
    ResizeCapacityRequest,
    ResizeCapacityResponse,
    SimilarMeetupErrorEnvelope,
)


def _error_response(
    status_code: int,
    *,
    code: str,
    message: str,
    retry_supported: bool = False,
    appeal_supported: bool = False,
) -> JSONResponse:
    body = ErrorEnvelope(
        code=code,
        message=message,
        retry_supported=retry_supported,
        appeal_supported=appeal_supported,
    )
    return JSONResponse(status_code=status_code, content=body.model_dump())


def _to_request_payload(req: RequestView) -> RequestRecordPayload:
    return RequestRecordPayload(
        request_id=req.request_id,
        plan_id=req.plan_id,
        status=req.status.value,  # type: ignore[arg-type]
        decided_at=req.decided_at,
        withdrawn_at=req.withdrawn_at,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


def _resolve_actor_public(
    actor_id: str,
    catalog: FixtureCatalog,
    auth_service: AuthService | None,
) -> FixtureActorDisplay:
    if auth_service is not None:
        profile = auth_service.resolve_public_profile(actor_id)
        if profile is not None:
            return FixtureActorDisplay(display_name=profile.display_name, age=profile.age)
        if actor_id not in catalog.actors_by_id:
            return FixtureActorDisplay(display_name="Unavailable", age=None)
    return catalog.resolve_actor(actor_id)


def _to_meetup_payload(
    summary: MeetupSummaryView,
    catalog: FixtureCatalog,
    auth_service: AuthService | None = None,
) -> MeetupSummaryPayload:
    display = catalog.resolve_meetup(summary.movie_id, summary.theatre_id)
    organizer = _resolve_actor_public(summary.organizer_id, catalog, auth_service)
    return MeetupSummaryPayload(
        plan_id=summary.plan.plan_id,
        title=display.title,
        venue=display.venue,
        starts_at=summary.plan.starts_at,
        theatre_timezone=summary.theatre_timezone,
        capacity=summary.plan.capacity,
        approved_count=summary.plan.approved_count,
        available_seats=summary.plan.available_seats,
        derived_status=summary.plan.derived_status.value,  # type: ignore[arg-type]
        organizer_name=organizer.display_name,
        organizer_age=organizer.age,
        version=summary.plan.version,
        my_request=(
            _to_request_payload(summary.my_request)
            if summary.my_request is not None
            else None
        ),
    )


_MAX_PLAN_VERSION_DIGITS = 19
_MAX_PLAN_VERSION_BIGINT = 9_223_372_036_854_775_807


def _parse_if_plan_version(raw: str | None) -> int:
    if raw is None or not raw.strip():
        raise HTTPException(
            status_code=status.HTTP_428_PRECONDITION_REQUIRED,
            detail=ErrorEnvelope(
                code="plan_version_required",
                message="If-Plan-Version header is required.",
            ).model_dump(),
        )
    text = raw.strip()
    if (
        not text.isascii()
        or not text.isdigit()
        or len(text) > _MAX_PLAN_VERSION_DIGITS
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=ErrorEnvelope(
                code="invalid_plan_version",
                message="If-Plan-Version must be a positive integer.",
            ).model_dump(),
        )
    value = int(text)
    if value < 1 or value > _MAX_PLAN_VERSION_BIGINT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=ErrorEnvelope(
                code="invalid_plan_version",
                message="If-Plan-Version must be a positive integer.",
            ).model_dump(),
        )
    return value


def _raise_for_mutation_failure(
    outcome: MutationOutcome,
    reason: MutationReason | None,
    *,
    private_resource: bool,
) -> HTTPException:
    if outcome is MutationOutcome.UNKNOWN:
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=ErrorEnvelope(
                code="commit_uncertain",
                message=(
                    "We could not confirm the result. Check the latest status "
                    "before taking another action."
                ),
            ).model_dump(),
        )
    if outcome is MutationOutcome.CONTENTION:
        code = reason.value if reason is not None else "persistence_unavailable"
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=ErrorEnvelope(
                code=code,
                message="The service is temporarily busy. Please try again shortly.",
            ).model_dump(),
        )

    assert reason is not None
    if reason is MutationReason.NOT_FOUND:
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=ErrorEnvelope(
                code="not_found",
                message="Meetup or request was not found.",
            ).model_dump(),
        )
    if reason is MutationReason.INACCESSIBLE:
        if private_resource:
            return HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=ErrorEnvelope(
                    code="not_found",
                    message="Meetup or request was not found.",
                ).model_dump(),
            )
        return HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=ErrorEnvelope(
                code="inaccessible",
                message="You are not permitted to perform this operation.",
            ).model_dump(),
        )
    if reason is MutationReason.STALE:
        return HTTPException(
            status_code=status.HTTP_412_PRECONDITION_FAILED,
            detail=ErrorEnvelope(
                code="stale_plan_version",
                message="The meetup changed since it was loaded. Refresh and retry.",
            ).model_dump(),
        )
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=ErrorEnvelope(
            code=reason.value,
            message=f"Request could not be completed ({reason.value}).",
        ).model_dump(),
    )


_CREATE_CONFLICTS = {
    CreateMeetupReason.PLAN_ID_CONFLICT: "This plan_id was already used for a different meetup.",
    CreateMeetupReason.ORGANIZER_LIMIT_REACHED: "You already have the maximum number of upcoming meetups.",
    CreateMeetupReason.SIMILAR_MEETUP_EXISTS: "You already have a similar meetup.",
}
_CREATE_INVALID = {
    CreateMeetupReason.INVALID_CAPACITY: "Capacity must be a whole number from 1 to 10.",
    CreateMeetupReason.INVALID_STARTS_AT: "starts_at must be a real date and time with an offset.",
    CreateMeetupReason.UNKNOWN_CATALOG_ENTRY: "Choose a movie and theatre from the catalog.",
    CreateMeetupReason.STARTS_AT_OFFSET_MISMATCH: "starts_at must use the theatre's own time offset.",
    CreateMeetupReason.STARTS_TOO_SOON: "The start time is too soon.",
    CreateMeetupReason.STARTS_TOO_FAR: "The start time is too far ahead.",
}


def _service_unavailable() -> HTTPException:
    """Safe to retry: create-meetup is keyed by plan_id."""
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=ErrorEnvelope(
            code="service_unavailable",
            message="We could not confirm the result. Please try again shortly.",
            retry_supported=True,
        ).model_dump(),
    )


def _create_failure(result: CreateMeetupResult) -> HTTPException:
    reason = result.reason
    if result.outcome is not CreateMeetupOutcome.REJECTED:
        return _service_unavailable()
    assert reason is not None
    if reason is CreateMeetupReason.INACCESSIBLE:
        return _raise_for_mutation_failure(
            MutationOutcome.REJECTED, MutationReason.INACCESSIBLE, private_resource=False
        )
    if reason in _CREATE_INVALID:
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=ErrorEnvelope(code=reason.value, message=_CREATE_INVALID[reason]).model_dump(),
        )
    body = ErrorEnvelope(code=reason.value, message=_CREATE_CONFLICTS[reason])
    if reason is CreateMeetupReason.SIMILAR_MEETUP_EXISTS:
        assert result.plan is not None
        body = SimilarMeetupErrorEnvelope(**body.model_dump(), plan_id=result.plan.plan_id)
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=body.model_dump())


def create_slice_app(
    *,
    service: MeetupParticipationService | None = None,
    creation_service: MeetupCreationService | None = None,
    access_boundary: AccessBoundary | None = None,
    catalog: FixtureCatalog | None = None,
    dev_fixture_router: APIRouter | None = None,
    auth_service: AuthService | None = None,
    include_auth_routes: bool = False,
    trusted_proxy_config: TrustedProxyConfig | None = None,
) -> FastAPI:
    """Create the FastAPI application for the B01 connected vertical slice."""
    app = FastAPI(
        title="Day Connected Slice API",
        version="0.1.0",
        description=(
            "Explicit connected vertical slice contract over accepted B01 meetup "
            "persistence and application services. Separate from frozen historical "
            "docs/api/openapi.yaml."
        ),
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    boundary: AccessBoundary = (
        access_boundary
        if access_boundary is not None
        else (
            SessionAccessBoundary(auth_service)
            if auth_service is not None
            else FailClosedAccessBoundary()
        )
    )
    resolved_catalog = catalog or DEFAULT_FIXTURE_CATALOG

    @app.exception_handler(HTTPException)
    async def _http_exception_handler(_request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            return JSONResponse(status_code=exc.status_code, content=exc.detail)
        return _error_response(
            exc.status_code,
            code="request_error",
            message=str(exc.detail or "Request failed."),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_exception_handler(_request, _exc: RequestValidationError) -> JSONResponse:
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="validation_error",
            message="Submitted payload failed validation.",
        )

    _bearer_scheme = HTTPBearer(
        auto_error=False,
        scheme_name="BearerAuth",
        description="Opaque Bearer token verified by the configured access boundary.",
    )

    def _authenticate_actor(
        _credentials: Annotated[HTTPAuthorizationCredentials | None, Security(_bearer_scheme)] = None,
        authorization: Annotated[str | None, Header(alias="Authorization", include_in_schema=False)] = None,
    ) -> AuthenticatedActor:
        try:
            return boundary.authenticate(authorization)
        except AuthenticationUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=ErrorEnvelope(
                    code="authentication_unavailable",
                    message=str(exc),
                ).model_dump(),
            ) from None
        except AuthenticationRequiredError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=ErrorEnvelope(
                    code="authentication_required",
                    message=str(exc),
                ).model_dump(),
            ) from None

    def _require_eligible(
        actor: Annotated[AuthenticatedActor, Depends(_authenticate_actor)],
    ) -> AuthenticatedActor:
        try:
            return require_eligible_actor(actor)
        except AccessEligibilityError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=ErrorEnvelope(
                    code=exc.code,
                    message=exc.message,
                    retry_supported=exc.retry_supported,
                    appeal_supported=exc.appeal_supported,
                ).model_dump(),
            ) from None

    def _require_browse(
        actor: Annotated[AuthenticatedActor, Depends(_authenticate_actor)],
    ) -> AuthenticatedActor:
        try:
            return require_browse_actor(actor)
        except AccessEligibilityError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=ErrorEnvelope(
                    code=exc.code,
                    message=exc.message,
                    retry_supported=exc.retry_supported,
                    appeal_supported=exc.appeal_supported,
                ).model_dump(),
            ) from None

    def _require_service() -> MeetupParticipationService:
        if service is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=ErrorEnvelope(
                    code="service_unavailable",
                    message="Meetup persistence service is not configured.",
                ).model_dump(),
            )
        return service

    def _require_creation() -> MeetupCreationService:
        if creation_service is None:
            raise _service_unavailable()
        return creation_service

    @app.get("/healthz", response_model=HealthResponse)
    def healthz() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get(
        "/slice/v1/me/access",
        response_model=AccessStatusResponse,
        responses={401: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def get_my_access_status(
        actor: Annotated[AuthenticatedActor, Depends(_authenticate_actor)],
    ) -> AccessStatusResponse:
        eligible = (
            (actor.mobile_verified or not actor.phone_verification_required)
            and actor.adult_declaration_accepted
            and actor.backup_established
            and actor.backup_verified
            and actor.session_scope == "full"
            and actor.verification_state is VerificationState.ELIGIBLE
            and actor.declared_age is not None
            and actor.declared_age >= 18
        )
        uncertain = actor.verification_state is VerificationState.UNCERTAIN_PENDING_APPEAL
        return AccessStatusResponse(
            access_eligible=eligible,
            mobile_verified=actor.mobile_verified,
            adult_declaration_accepted=actor.adult_declaration_accepted,
            verification_state=actor.verification_state.value,
            correction_retry_supported=not eligible,
            appeal_supported=uncertain,
            display_name=actor.display_name,
            declared_age=actor.declared_age,
        )

    @app.get(
        "/slice/v1/meetups",
        response_model=MeetupListResponse,
        responses={
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def list_fixture_meetups(
        actor: Annotated[AuthenticatedActor, Depends(_require_browse)],
        svc: Annotated[MeetupParticipationService, Depends(_require_service)],
    ) -> MeetupListResponse:
        res = svc.list_meetups_for_actor(actor_id=actor.actor_id)
        if res.outcome is ReadOutcome.CONTENTION:
            raise _raise_for_mutation_failure(
                MutationOutcome.CONTENTION, res.reason, private_resource=False
            )
        return MeetupListResponse(
            meetups=[_to_meetup_payload(m, resolved_catalog, auth_service) for m in res.meetups]
        )

    @app.get(
        "/slice/v1/meetups/{plan_id}",
        response_model=MeetupDetailResponse,
        responses={
            400: {"model": ErrorEnvelope},
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            404: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def get_fixture_meetup_detail(
        plan_id: str,
        actor: Annotated[AuthenticatedActor, Depends(_require_browse)],
        svc: Annotated[MeetupParticipationService, Depends(_require_service)],
    ) -> MeetupDetailResponse:
        try:
            res = svc.get_meetup_detail_for_actor(plan_id=plan_id, actor_id=actor.actor_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ErrorEnvelope(code="invalid_identifier", message="Invalid identifier.").model_dump(),
            ) from None
        if res.outcome is ReadOutcome.NOT_FOUND:
            raise _raise_for_mutation_failure(
                MutationOutcome.REJECTED, MutationReason.NOT_FOUND, private_resource=False
            )
        if res.outcome is ReadOutcome.CONTENTION:
            raise _raise_for_mutation_failure(
                MutationOutcome.CONTENTION, res.reason, private_resource=False
            )
        assert res.meetup is not None
        return MeetupDetailResponse(meetup=_to_meetup_payload(res.meetup, resolved_catalog, auth_service))

    @app.get(
        "/slice/v1/meetups/{plan_id}/my-request",
        response_model=MyRequestStatusResponse,
        responses={
            400: {"model": ErrorEnvelope},
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            404: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def get_my_request_status(
        plan_id: str,
        actor: Annotated[AuthenticatedActor, Depends(_require_eligible)],
        svc: Annotated[MeetupParticipationService, Depends(_require_service)],
    ) -> MyRequestStatusResponse:
        try:
            res = svc.get_requester_request_status(plan_id=plan_id, actor_id=actor.actor_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ErrorEnvelope(code="invalid_identifier", message="Invalid identifier.").model_dump(),
            ) from None
        if res.outcome is ReadOutcome.INACCESSIBLE:
            raise _raise_for_mutation_failure(
                MutationOutcome.REJECTED, MutationReason.INACCESSIBLE, private_resource=True
            )
        if res.outcome is ReadOutcome.CONTENTION:
            raise _raise_for_mutation_failure(
                MutationOutcome.CONTENTION, res.reason, private_resource=True
            )
        assert res.plan is not None
        return MyRequestStatusResponse(
            plan_id=res.plan.plan_id,
            capacity=res.plan.capacity,
            approved_count=res.plan.approved_count,
            available_seats=res.plan.available_seats,
            derived_status=res.plan.derived_status.value,  # type: ignore[arg-type]
            version=res.plan.version,
            request=_to_request_payload(res.request) if res.request is not None else None,
        )

    @app.post(
        "/slice/v1/meetups/{plan_id}/interest",
        status_code=status.HTTP_201_CREATED,
        response_model=RequestMutationResponse,
        responses={
            400: {"model": ErrorEnvelope},
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            404: {"model": ErrorEnvelope},
            409: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def express_interest(
        plan_id: str,
        actor: Annotated[AuthenticatedActor, Depends(_require_eligible)],
        svc: Annotated[MeetupParticipationService, Depends(_require_service)],
    ) -> RequestMutationResponse:
        try:
            res = svc.create_interest(
                plan_id=plan_id,
                actor_id=actor.actor_id,
                require_active_account=actor.account_backed,
            )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ErrorEnvelope(code="invalid_identifier", message="Invalid identifier.").model_dump(),
            ) from None
        if res.outcome is not MutationOutcome.APPLIED:
            raise _raise_for_mutation_failure(
                res.outcome, res.reason, private_resource=False
            )
        assert res.request is not None and res.plan_version is not None
        assert res.approved_count is not None and res.available_seats is not None
        return RequestMutationResponse(
            outcome="applied",
            request=_to_request_payload(res.request),
            plan_version=res.plan_version,
            approved_count=res.approved_count,
            available_seats=res.available_seats,
        )

    @app.post(
        "/slice/v1/meetups/{plan_id}/requests/{request_id}/withdraw",
        response_model=RequestMutationResponse,
        responses={
            400: {"model": ErrorEnvelope},
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            404: {"model": ErrorEnvelope},
            409: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def withdraw_own_request(
        plan_id: str,
        request_id: str,
        actor: Annotated[AuthenticatedActor, Depends(_require_eligible)],
        svc: Annotated[MeetupParticipationService, Depends(_require_service)],
    ) -> RequestMutationResponse:
        try:
            res = svc.withdraw_request(
                plan_id=plan_id, request_id=request_id, actor_id=actor.actor_id
            )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ErrorEnvelope(code="invalid_identifier", message="Invalid identifier.").model_dump(),
            ) from None
        if res.outcome not in (MutationOutcome.APPLIED, MutationOutcome.UNCHANGED):
            raise _raise_for_mutation_failure(
                res.outcome, res.reason, private_resource=True
            )
        assert res.request is not None and res.plan_version is not None
        assert res.approved_count is not None and res.available_seats is not None
        return RequestMutationResponse(
            outcome=res.outcome.value,  # type: ignore[arg-type]
            request=_to_request_payload(res.request),
            plan_version=res.plan_version,
            approved_count=res.approved_count,
            available_seats=res.available_seats,
        )

    @app.get(
        "/slice/v1/organizer/meetups/{plan_id}/requests",
        response_model=OrganizerRequestsResponse,
        responses={
            400: {"model": ErrorEnvelope},
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            404: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def list_organizer_requests(
        plan_id: str,
        actor: Annotated[AuthenticatedActor, Depends(_require_eligible)],
        svc: Annotated[MeetupParticipationService, Depends(_require_service)],
    ) -> OrganizerRequestsResponse:
        try:
            res = svc.list_organizer_requests(plan_id=plan_id, actor_id=actor.actor_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ErrorEnvelope(code="invalid_identifier", message="Invalid identifier.").model_dump(),
            ) from None
        if res.outcome is ReadOutcome.INACCESSIBLE:
            raise _raise_for_mutation_failure(
                MutationOutcome.REJECTED, MutationReason.INACCESSIBLE, private_resource=True
            )
        if res.outcome is ReadOutcome.CONTENTION:
            raise _raise_for_mutation_failure(
                MutationOutcome.CONTENTION, res.reason, private_resource=True
            )
        assert res.plan is not None
        payloads = []
        for req in res.requests:
            actor_info = _resolve_actor_public(req.requester_id, resolved_catalog, auth_service)
            payloads.append(
                OrganizerRequestPayload(
                    request_id=req.request_id,
                    plan_id=req.plan_id,
                    requester_id=req.requester_id,
                    requester_name=actor_info.display_name,
                    requester_age=actor_info.age,
                    status=req.status.value,  # type: ignore[arg-type]
                    decided_at=req.decided_at,
                    withdrawn_at=req.withdrawn_at,
                    created_at=req.created_at,
                    updated_at=req.updated_at,
                )
            )
        return OrganizerRequestsResponse(
            plan_id=res.plan.plan_id,
            capacity=res.plan.capacity,
            approved_count=res.plan.approved_count,
            available_seats=res.plan.available_seats,
            derived_status=res.plan.derived_status.value,  # type: ignore[arg-type]
            version=res.plan.version,
            requests=payloads,
        )

    @app.post(
        "/slice/v1/organizer/meetups/{plan_id}/requests/{request_id}/approve",
        response_model=RequestMutationResponse,
        responses={
            400: {"model": ErrorEnvelope},
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            404: {"model": ErrorEnvelope},
            409: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def approve_request(
        plan_id: str,
        request_id: str,
        actor: Annotated[AuthenticatedActor, Depends(_require_eligible)],
        svc: Annotated[MeetupParticipationService, Depends(_require_service)],
    ) -> RequestMutationResponse:
        try:
            res = svc.approve_request(
                plan_id=plan_id, request_id=request_id, actor_id=actor.actor_id
            )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ErrorEnvelope(code="invalid_identifier", message="Invalid identifier.").model_dump(),
            ) from None
        if res.outcome not in (MutationOutcome.APPLIED, MutationOutcome.UNCHANGED):
            raise _raise_for_mutation_failure(
                res.outcome, res.reason, private_resource=True
            )
        assert res.request is not None and res.plan_version is not None
        assert res.approved_count is not None and res.available_seats is not None
        return RequestMutationResponse(
            outcome=res.outcome.value,  # type: ignore[arg-type]
            request=_to_request_payload(res.request),
            plan_version=res.plan_version,
            approved_count=res.approved_count,
            available_seats=res.available_seats,
        )

    @app.post(
        "/slice/v1/organizer/meetups/{plan_id}/requests/{request_id}/decline",
        response_model=RequestMutationResponse,
        responses={
            400: {"model": ErrorEnvelope},
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            404: {"model": ErrorEnvelope},
            409: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def decline_request(
        plan_id: str,
        request_id: str,
        actor: Annotated[AuthenticatedActor, Depends(_require_eligible)],
        svc: Annotated[MeetupParticipationService, Depends(_require_service)],
    ) -> RequestMutationResponse:
        try:
            res = svc.decline_request(
                plan_id=plan_id, request_id=request_id, actor_id=actor.actor_id
            )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ErrorEnvelope(code="invalid_identifier", message="Invalid identifier.").model_dump(),
            ) from None
        if res.outcome not in (MutationOutcome.APPLIED, MutationOutcome.UNCHANGED):
            raise _raise_for_mutation_failure(
                res.outcome, res.reason, private_resource=True
            )
        assert res.request is not None and res.plan_version is not None
        assert res.approved_count is not None and res.available_seats is not None
        return RequestMutationResponse(
            outcome=res.outcome.value,  # type: ignore[arg-type]
            request=_to_request_payload(res.request),
            plan_version=res.plan_version,
            approved_count=res.approved_count,
            available_seats=res.available_seats,
        )

    @app.patch(
        "/slice/v1/organizer/meetups/{plan_id}/capacity",
        response_model=ResizeCapacityResponse,
        responses={
            400: {"model": ErrorEnvelope},
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            404: {"model": ErrorEnvelope},
            409: {"model": ErrorEnvelope},
            412: {"model": ErrorEnvelope},
            422: {"model": ErrorEnvelope},
            428: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def resize_meetup_capacity(
        plan_id: Annotated[str, Path(description="Meetup plan identifier.")],
        payload: ResizeCapacityRequest,
        actor: Annotated[AuthenticatedActor, Depends(_require_eligible)],
        svc: Annotated[MeetupParticipationService, Depends(_require_service)],
        if_plan_version: Annotated[
            str | None,
            Header(
                alias="If-Plan-Version",
                description="Expected current meetup plan version (positive integer).",
            ),
        ] = None,
    ) -> ResizeCapacityResponse:
        expected_version = _parse_if_plan_version(if_plan_version)
        try:
            res = svc.resize_capacity(
                plan_id=plan_id,
                actor_id=actor.actor_id,
                expected_version=expected_version,
                new_capacity=payload.capacity,
            )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ErrorEnvelope(code="invalid_input", message="Invalid request input.").model_dump(),
            ) from None
        if res.outcome not in (MutationOutcome.APPLIED, MutationOutcome.UNCHANGED):
            raise _raise_for_mutation_failure(
                res.outcome, res.reason, private_resource=False
            )
        assert (
            res.capacity is not None
            and res.plan_version is not None
            and res.approved_count is not None
            and res.available_seats is not None
            and res.updated_at is not None
        )
        return ResizeCapacityResponse(
            outcome=res.outcome.value,  # type: ignore[arg-type]
            capacity=res.capacity,
            plan_version=res.plan_version,
            approved_count=res.approved_count,
            available_seats=res.available_seats,
            updated_at=res.updated_at,
        )

    @app.post(
        "/slice/v1/organizer/meetups/{plan_id}/cancel",
        response_model=CancelPlanResponse,
        responses={
            400: {"model": ErrorEnvelope},
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            404: {"model": ErrorEnvelope},
            409: {"model": ErrorEnvelope},
            412: {"model": ErrorEnvelope},
            428: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def cancel_meetup(
        plan_id: Annotated[str, Path(description="Meetup plan identifier.")],
        actor: Annotated[AuthenticatedActor, Depends(_require_eligible)],
        svc: Annotated[MeetupParticipationService, Depends(_require_service)],
        if_plan_version: Annotated[
            str | None,
            Header(
                alias="If-Plan-Version",
                description="Expected current meetup plan version (positive integer).",
            ),
        ] = None,
    ) -> CancelPlanResponse:
        expected_version = _parse_if_plan_version(if_plan_version)
        try:
            res = svc.cancel_plan(
                plan_id=plan_id,
                actor_id=actor.actor_id,
                expected_version=expected_version,
            )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ErrorEnvelope(code="invalid_input", message="Invalid request input.").model_dump(),
            ) from None
        if res.outcome is not MutationOutcome.APPLIED:
            raise _raise_for_mutation_failure(
                res.outcome, res.reason, private_resource=False
            )
        assert (
            res.cancelled is not None
            and res.cancelled_at is not None
            and res.plan_version is not None
            and res.updated_at is not None
        )
        return CancelPlanResponse(
            outcome="applied",
            cancelled=res.cancelled,
            cancelled_at=res.cancelled_at,
            plan_version=res.plan_version,
            updated_at=res.updated_at,
        )

    @app.post(
        "/slice/v1/organizer/meetups",
        status_code=status.HTTP_201_CREATED,
        response_model=MeetupSummaryPayload,
        responses={
            200: {"model": MeetupSummaryPayload, "description": "Retry of a saved meetup"},
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            409: {"model": ErrorEnvelope | SimilarMeetupErrorEnvelope},
            422: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def create_meetup(
        payload: CreateMeetupRequest,
        response: Response,
        actor: Annotated[AuthenticatedActor, Depends(_require_eligible)],
        creation: Annotated[MeetupCreationService, Depends(_require_creation)],
        svc: Annotated[MeetupParticipationService, Depends(_require_service)],
    ) -> MeetupSummaryPayload:
        result = creation.create_meetup(
            actor_id=actor.actor_id,
            require_active_account=actor.account_backed,
            **payload.model_dump(),
        )
        if result.outcome not in (CreateMeetupOutcome.CREATED, CreateMeetupOutcome.REPLAYED):
            raise _create_failure(result)
        # Read back after commit, so a retry shows the meetup as it is now.
        read = svc.get_meetup_detail_for_actor(plan_id=payload.plan_id, actor_id=actor.actor_id)
        if read.meetup is None:
            raise _service_unavailable()
        if result.outcome is CreateMeetupOutcome.REPLAYED:
            response.status_code = status.HTTP_200_OK
        return _to_meetup_payload(read.meetup, resolved_catalog, auth_service)

    @app.get(
        "/slice/v1/catalog",
        response_model=CatalogResponse,
        responses={
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def list_catalog(
        _actor: Annotated[AuthenticatedActor, Depends(_require_eligible)],
        creation: Annotated[MeetupCreationService, Depends(_require_creation)],
    ) -> CatalogResponse:
        rows = creation.read_catalog()
        if rows is None:
            raise _service_unavailable()
        movies, theatres = rows
        return CatalogResponse(
            movies=[CatalogMovie(movie_id=i, title=t) for i, t in movies],
            theatres=[CatalogTheatre(theatre_id=i, name=n, timezone=z) for i, n, z in theatres],
        )

    if include_auth_routes or auth_service is not None:
        app.include_router(
            create_auth_router(
                auth_service=auth_service,
                access_boundary=boundary,
                trusted_proxy_config=trusted_proxy_config,
            )
        )

    if dev_fixture_router is not None:
        app.include_router(dev_fixture_router)

    default_openapi = app.openapi

    def _slice_openapi() -> dict[str, object]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = default_openapi()
        schemas = schema.get("components", {}).get("schemas", {})
        for ops in schema.get("paths", {}).values():
            if not isinstance(ops, dict):
                continue
            for op in ops.values():
                if not isinstance(op, dict):
                    continue
                resps = op.get("responses", {})
                if isinstance(resps, dict) and "422" in resps:
                    resps["422"] = {
                        "description": "Validation Error",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ErrorEnvelope"}
                            }
                        },
                    }
        if isinstance(schemas, dict):
            schemas.pop("HTTPValidationError", None)
            schemas.pop("ValidationError", None)
        app.openapi_schema = schema
        return schema

    app.openapi = _slice_openapi  # type: ignore[method-assign]

    return app
