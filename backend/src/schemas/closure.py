from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from src.enums import PlanStatus


class BridgeItem(BaseModel):
    id: UUID
    code: str
    name: str
    wear_limit_mm: Decimal
    created_at: datetime


class SlotItem(BaseModel):
    id: UUID
    bridge_id: UUID
    bridge_code: str
    slot_code: str
    starts_at: datetime
    ends_at: datetime
    baseline_axles: int
    travel_mm: Decimal
    wet_hours: Decimal
    age_days: Decimal
    wear_limit_mm: Decimal


class AssignmentItem(BaseModel):
    slot_id: UUID
    added_axles: int


class PlanItem(BaseModel):
    id: UUID
    plan_no: str
    closed_bridge: str
    status: PlanStatus
    created_at: datetime
    signed_at: datetime | None
    attempts: int
    defer_reason: str | None


class PlanDetail(PlanItem):
    model_config = ConfigDict(use_enum_values=True)
    signed_seq: int | None
    rescheduled_at: datetime | None
    assignments: list[AssignmentItem]
    decision: dict[str, Any] | None


class ApprovedModelItem(BaseModel):
    id: UUID
    run_id: UUID
    dataset_id: UUID
    parameters: dict[str, Any]
    dataset_sha256: str
    activated_by: UUID
    active: bool
    created_at: datetime


class HandoffPayload(BaseModel):
    plan_id: UUID
    plan_no: str
    status: PlanStatus
    signed_seq: int
    signed_at: datetime
    frozen_at_issuance: bool
    model: dict[str, Any]
    outcome: str
    all_slots_within_limit: bool
    slots: list[dict[str, Any]]
