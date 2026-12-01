from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import Response

from src.cache import write_allowed
from src.domain.closure_contract import ClosurePlanInput, RescheduleInput
from src.enums import PlanStatus, Role
from src.errors import Problem
from src.principal import current_user, require
from src.schemas.closure import HandoffPayload, PlanDetail, PlanItem
from src.services import closure_plans
from src.domain.closure_export import render_csv


router = APIRouter(prefix="/closure-plans", tags=["封桥检修安排"])


@router.post("", response_model=PlanDetail, status_code=201)
def draft(
    data: ClosurePlanInput,
    key: Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=96)] = None,
    user=Depends(require(Role.ANALYST)),
):
    if not write_allowed(f"closure:{user['id']}", 20):
        raise Problem(429, "closure_limited", "Closure plan quota reached.")
    return closure_plans.create_plan(data, user["id"], key)


@router.get("", response_model=list[PlanItem])
def list_plans(
    status: PlanStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return closure_plans.list_plans(status, limit, offset)


@router.get("/{plan_id}", response_model=PlanDetail)
def detail(plan_id: UUID, _user=Depends(current_user)):
    return closure_plans.detail(plan_id)


@router.post("/{plan_id}/issue", response_model=PlanDetail)
def issue(plan_id: UUID, user=Depends(require(Role.REVIEWER))):
    if not write_allowed(f"issue:{user['id']}", 20):
        raise Problem(429, "issue_limited", "Issuance quota reached.")
    return closure_plans.issue_plan(plan_id, user["id"])


@router.post("/{plan_id}/reschedule", response_model=PlanDetail)
def reschedule(plan_id: UUID, data: RescheduleInput, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"closure:{user['id']}", 20):
        raise Problem(429, "closure_limited", "Closure plan quota reached.")
    return closure_plans.reschedule(plan_id, data, user["id"])


@router.get("/{plan_id}/handoff", response_model=HandoffPayload)
def handoff(plan_id: UUID, _user=Depends(current_user)):
    return closure_plans.handoff(plan_id)


@router.get("/{plan_id}/handoff.csv", response_class=Response)
def handoff_csv(plan_id: UUID, _user=Depends(current_user)):
    handoff = closure_plans.handoff(plan_id)
    return Response(
        render_csv(handoff), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="closure-handoff-{plan_id}.csv"'},
    )
