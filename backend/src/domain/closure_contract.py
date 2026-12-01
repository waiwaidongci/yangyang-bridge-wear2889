"""封桥检修安排的输入合同。"""
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AssignmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slot_id: UUID
    added_axles: int = Field(ge=0, le=50000)


class ClosurePlanInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    plan_no: str = Field(min_length=3, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")
    closed_bridge: str = Field(min_length=1, max_length=80)
    assignments: list[AssignmentInput] = Field(min_length=1, max_length=200)


class RescheduleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assignments: list[AssignmentInput] = Field(min_length=1, max_length=200)


class ModelActivationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID
    note: str = Field(default="", max_length=600)


def normalize_assignments(assignments):
    """同一计划内槽位不得重复；零车轴安排不参与叠加但允许登记。"""
    slot_ids = [item.slot_id for item in assignments]
    if len(set(slot_ids)) != len(slot_ids):
        raise ValueError("同一封桥安排中巡检时段不得重复。")
    return {item.slot_id: item.added_axles for item in assignments}
