"""Restricted reviewer API transport for DOB correction queue, detail, decisions, and audit.

Strictly fails closed (`503 reviewer_unavailable`) when no `DobReviewService` is configured,
and rejects unauthenticated, revoked, or customer tokens with `401`/`403`. Never exposes
reviewer provisioning endpoints over HTTP.
"""

from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Path, Query, Security, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from day_backend.application.auth_services import AuthOutcome, AuthReason
from day_backend.application.review_services import (
    AuthenticatedReviewer,
    DobReviewService,
    ReviewerDobCorrectionDetail,
)
from day_backend.transport.auth import AuthenticationRequiredError, parse_bearer_token
from day_backend.transport.schemas import ErrorEnvelope


class ReviewerDobCorrectionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    account_id: str
    current_dob: date
    requested_dob: date | None
    reason: str
    account_created_at: datetime
    status: Literal["pending", "approved", "rejected"]
    created_at: datetime
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    outcome_reason: str | None = None
    reviewer_note: str | None = None
    account_age_restricted: bool


class ReviewerQueueResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ReviewerDobCorrectionItem]


class ReviewerDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    reviewer_note: StrictStr | None = Field(default=None, max_length=1000)


class ReviewerAuditEventItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    request_id: str | None
    reviewer_id: str
    action: Literal["queue_viewed", "detail_viewed", "approved", "rejected"]
    occurred_at: datetime


class ReviewerAuditListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: list[ReviewerAuditEventItem]


def _to_item(d: ReviewerDobCorrectionDetail) -> ReviewerDobCorrectionItem:
    return ReviewerDobCorrectionItem(
        request_id=d.request_id,
        account_id=d.account_id,
        current_dob=d.current_dob,
        requested_dob=d.requested_dob,
        reason=d.reason,
        account_created_at=d.account_created_at,
        status=d.status,  # type: ignore[arg-type]
        created_at=d.created_at,
        reviewed_by=d.reviewed_by,
        reviewed_at=d.reviewed_at,
        outcome_reason=d.outcome_reason,
        reviewer_note=d.reviewer_note,
        account_age_restricted=d.account_age_restricted,
    )


def _review_error(reason: AuthReason | None) -> HTTPException:
    r = reason or AuthReason.INVALID_INPUT
    if r is AuthReason.REVIEWER_FORBIDDEN:
        return HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=ErrorEnvelope(
                code="reviewer_forbidden",
                message="Reviewer authorization is inactive or denied.",
            ).model_dump(),
        )
    if r in (AuthReason.DOB_CORRECTION_NOT_FOUND, AuthReason.ACCOUNT_NOT_FOUND):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=ErrorEnvelope(
                code=r.value,
                message="DOB correction request or account was not found.",
            ).model_dump(),
        )
    if r in (
        AuthReason.DOB_CORRECTION_ALREADY_DECIDED,
        AuthReason.UPWARD_AGE_CORRECTION_BLOCKED,
    ):
        msg = (
            "Corrections from under-18 to 18+ cannot be approved until an approved verification method exists."
            if r is AuthReason.UPWARD_AGE_CORRECTION_BLOCKED
            else "This DOB correction request has already been decided."
        )
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=ErrorEnvelope(code=r.value, message=msg).model_dump(),
        )
    if r in (AuthReason.PERSISTENCE_UNAVAILABLE, AuthReason.AUTH_POLICY_UNCONFIGURED):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=ErrorEnvelope(
                code="reviewer_unavailable",
                message="Reviewer service is temporarily unavailable.",
            ).model_dump(),
        )
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=ErrorEnvelope(code=r.value, message="Invalid review request.").model_dump(),
    )


def create_review_router(*, review_service: DobReviewService | None = None) -> APIRouter:
    router = APIRouter(prefix="/review/v1", tags=["dob-review"])
    bearer_scheme = HTTPBearer(
        auto_error=False,
        scheme_name="ReviewerBearerAuth",
        description="Provisioned restricted reviewer Bearer token.",
    )

    def _require_review_service() -> DobReviewService:
        if review_service is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=ErrorEnvelope(
                    code="reviewer_unavailable",
                    message="DOB review service is not configured for this environment.",
                ).model_dump(),
            )
        return review_service

    def _authenticate_reviewer(
        svc: Annotated[DobReviewService, Depends(_require_review_service)],
        _credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer_scheme)] = None,
        authorization: Annotated[str | None, Header(alias="Authorization", include_in_schema=False)] = None,
    ) -> AuthenticatedReviewer:
        try:
            token = parse_bearer_token(authorization)
        except AuthenticationRequiredError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=ErrorEnvelope(
                    code="reviewer_authentication_required",
                    message="Authorized reviewer bearer authentication is required.",
                ).model_dump(),
            ) from None
        reviewer = svc.verify_reviewer_token(token)
        if reviewer is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=ErrorEnvelope(
                    code="reviewer_authentication_required",
                    message="Reviewer session is invalid, expired, or revoked.",
                ).model_dump(),
            )
        return reviewer

    @router.get(
        "/dob-corrections",
        response_model=ReviewerQueueResponse,
        responses={401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def list_dob_corrections(
        reviewer: Annotated[AuthenticatedReviewer, Depends(_authenticate_reviewer)],
        svc: Annotated[DobReviewService, Depends(_require_review_service)],
        status_filter: Annotated[
            Literal["pending", "approved", "rejected", "all"],
            Query(alias="status"),
        ] = "pending",
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> ReviewerQueueResponse:
        res = svc.list_queue(
            reviewer_id=reviewer.reviewer_id,
            status_filter=None if status_filter == "all" else status_filter,
            limit=limit,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _review_error(res.reason)
        return ReviewerQueueResponse(items=[_to_item(i) for i in res.items])

    @router.get(
        "/dob-corrections/{request_id}",
        response_model=ReviewerDobCorrectionItem,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 404: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def get_dob_correction_detail(
        request_id: Annotated[str, Path()],
        reviewer: Annotated[AuthenticatedReviewer, Depends(_authenticate_reviewer)],
        svc: Annotated[DobReviewService, Depends(_require_review_service)],
    ) -> ReviewerDobCorrectionItem:
        res = svc.get_detail(reviewer_id=reviewer.reviewer_id, request_id=request_id)
        if res.outcome is not AuthOutcome.APPLIED or res.detail is None:
            raise _review_error(res.reason)
        return _to_item(res.detail)

    @router.post(
        "/dob-corrections/{request_id}/decide",
        response_model=ReviewerDobCorrectionItem,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 404: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def decide_dob_correction(
        request_id: Annotated[str, Path()],
        payload: ReviewerDecisionRequest,
        reviewer: Annotated[AuthenticatedReviewer, Depends(_authenticate_reviewer)],
        svc: Annotated[DobReviewService, Depends(_require_review_service)],
    ) -> ReviewerDobCorrectionItem:
        res = svc.decide_request(
            reviewer_id=reviewer.reviewer_id,
            request_id=request_id,
            decision=payload.decision,
            reviewer_note=payload.reviewer_note,
        )
        if res.outcome is not AuthOutcome.APPLIED or res.detail is None:
            raise _review_error(res.reason)
        return _to_item(res.detail)

    @router.get(
        "/audit-events",
        response_model=ReviewerAuditListResponse,
        responses={401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def list_audit_events(
        reviewer: Annotated[AuthenticatedReviewer, Depends(_authenticate_reviewer)],
        svc: Annotated[DobReviewService, Depends(_require_review_service)],
        request_id: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> ReviewerAuditListResponse:
        res = svc.list_audit_events(
            reviewer_id=reviewer.reviewer_id, request_id=request_id, limit=limit
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _review_error(res.reason)
        return ReviewerAuditListResponse(
            events=[
                ReviewerAuditEventItem(
                    event_id=e.event_id,
                    request_id=e.request_id,
                    reviewer_id=e.reviewer_id,
                    action=e.action,  # type: ignore[arg-type]
                    occurred_at=e.occurred_at,
                )
                for e in res.events
            ]
        )

    return router


def create_review_app(*, review_service: DobReviewService | None = None) -> FastAPI:
    app = FastAPI(
        title="Day Restricted DOB Review API",
        version="0.1.0",
        description="Restricted manual DOB correction queue and access-controlled audit API.",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.exception_handler(HTTPException)
    async def _http_exception_handler(_request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            return JSONResponse(status_code=exc.status_code, content=exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorEnvelope(
                code="request_error", message=str(exc.detail or "Request failed.")
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_exception_handler(_request, _exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=ErrorEnvelope(
                code="validation_error", message="Submitted payload failed validation."
            ).model_dump(),
        )

    app.include_router(create_review_router(review_service=review_service))
    default_openapi = app.openapi

    def _review_openapi() -> dict[str, object]:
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

    app.openapi = _review_openapi  # type: ignore[method-assign]
    return app
