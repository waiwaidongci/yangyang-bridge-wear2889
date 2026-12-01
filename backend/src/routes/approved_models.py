from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.cache import write_allowed
from src.enums import Role
from src.errors import Problem
from src.principal import current_user, require
from src.schemas.closure import ApprovedModelItem
from src.domain.closure_contract import ModelActivationInput
from src.services import model_registry


router = APIRouter(prefix="/approved-models", tags=["已获批模型"])


@router.get("", response_model=list[ApprovedModelItem])
def list_models(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return model_registry.list_models(limit, offset)


@router.post("/activations", response_model=ApprovedModelItem, status_code=201)
def activate(
    data: ModelActivationInput,
    user=Depends(require(Role.REVIEWER)),
):
    if not write_allowed(f"model:{user['id']}", 20):
        raise Problem(429, "model_limited", "Activation quota reached.")
    return model_registry.activate(data.run_id, user["id"], data.note)
