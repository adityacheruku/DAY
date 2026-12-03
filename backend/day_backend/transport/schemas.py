"""Pydantic transport schemas matching the B01 connected-slice OpenAPI contract."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt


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
    display_name: str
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
    is_organizer: bool = False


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
