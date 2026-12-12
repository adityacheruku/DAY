"""Pydantic transport schemas matching the B01 connected-slice OpenAPI contract."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, field_validator

from day_backend.application.models import MAX_IDENTIFIER_LENGTH, require_identifier


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]


class ErrorEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    retry_supported: bool = False
    appeal_supported: bool = False


class AccessStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_eligible: bool
    mobile_verified: bool
    adult_declaration_accepted: bool
    verification_state: str
    correction_retry_supported: bool
    appeal_supported: bool
    display_name: str | None
    declared_age: int | None


class RequestRecordPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    plan_id: str
    status: Literal["pending", "approved", "declined", "withdrawn"]
    decided_at: datetime | None
    withdrawn_at: datetime | None
    created_at: datetime
    updated_at: datetime


class OrganizerRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    plan_id: str
    requester_id: str
    requester_name: str
    requester_age: int | None
    status: Literal["pending", "approved", "declined", "withdrawn"]
    decided_at: datetime | None
    withdrawn_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MeetupSummaryPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    title: str
    venue: str
    starts_at: datetime
    theatre_timezone: str
    capacity: int
    approved_count: int
    available_seats: int
    derived_status: Literal["upcoming", "past", "cancelled"]
    organizer_name: str
    organizer_age: int | None
    version: int
    my_request: RequestRecordPayload | None = None


class MeetupListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    meetups: list[MeetupSummaryPayload]


class MeetupDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    meetup: MeetupSummaryPayload


class MyRequestStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    capacity: int
    approved_count: int
    available_seats: int
    derived_status: Literal["upcoming", "past", "cancelled"]
    version: int
    request: RequestRecordPayload | None


class RequestMutationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["applied", "unchanged"]
    request: RequestRecordPayload
    plan_version: int
    approved_count: int
    available_seats: int


class OrganizerRequestsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    capacity: int
    approved_count: int
    available_seats: int
    derived_status: Literal["upcoming", "past", "cancelled"]
    version: int
    requests: list[OrganizerRequestPayload]


class ResizeCapacityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capacity: StrictInt = Field(ge=1, le=10)


class ResizeCapacityResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["applied", "unchanged"]
    capacity: int
    plan_version: int
    approved_count: int
    available_seats: int
    updated_at: datetime


class CancelPlanResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["applied"]
    cancelled: bool
    cancelled_at: datetime
    plan_version: int
    updated_at: datetime


class SimilarMeetupErrorEnvelope(ErrorEnvelope):
    """409 similar_meetup_exists: names the organizer's own existing meetup."""

    plan_id: str


class CreateMeetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: StrictStr = Field(json_schema_extra={"format": "uuid"})
    movie_id: StrictStr = Field(min_length=1, max_length=MAX_IDENTIFIER_LENGTH)
    theatre_id: StrictStr = Field(min_length=1, max_length=MAX_IDENTIFIER_LENGTH)
    starts_at: StrictStr
    # Any, so every bad value reaches the service and returns invalid_capacity.
    capacity: Any = Field(json_schema_extra={"type": "integer", "minimum": 1, "maximum": 10})
    confirm_similar: StrictBool = False

    @field_validator("plan_id")
    @classmethod
    def _canonical_uuid(cls, value: str) -> str:
        if str(uuid.UUID(value)) != value:
            raise ValueError("plan_id must be a canonical UUID")
        return value

    @field_validator("movie_id", "theatre_id")
    @classmethod
    def _storable_identifier(cls, value: str) -> str:
        value.encode("utf-8")  # lone surrogates cannot be stored
        if "\x00" in value:
            raise ValueError("NUL is not allowed")
        return require_identifier(value)


class CatalogMovie(BaseModel):
    model_config = ConfigDict(extra="forbid")

    movie_id: str
    title: str


class CatalogTheatre(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theatre_id: str
    name: str
    timezone: str


class CatalogResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    movies: list[CatalogMovie]
    theatres: list[CatalogTheatre]
