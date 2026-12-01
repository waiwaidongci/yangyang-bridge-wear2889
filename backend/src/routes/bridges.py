from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from src.principal import current_user
from src.schemas.closure import BridgeItem, SlotItem
from src.services import bridge_directory


router = APIRouter(prefix="/bridges", tags=["绕行桥与巡检时段"])


@router.get("", response_model=list[BridgeItem])
def list_bridges(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return bridge_directory.list_bridges(limit, offset)


@router.get("/slots", response_model=list[SlotItem])
def list_slots(
    bridge_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return bridge_directory.list_slots(bridge_id, limit, offset)
