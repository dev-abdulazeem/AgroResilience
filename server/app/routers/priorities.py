from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends

from app.db import get_db
from app.models.analysis import Constraints, PriorityWeights
from app.routers.auth import get_current_user_id
from app.services.farm_access import get_accessible_farm, get_owned_farm

router = APIRouter(prefix="/farms", tags=["priorities"])

# Kept so any older import (`from app.routers.priorities import _get_owned_farm`) still works.
_get_owned_farm = get_owned_farm


@router.put("/{farm_id}/priorities")
async def set_priorities(
    farm_id: str,
    weights: PriorityWeights,
    user_id: str = Depends(get_current_user_id),
):
    """Step 3 of the journey: farmer sets priorities, weighted their way. Owner only."""
    await get_owned_farm(farm_id, user_id)
    await get_db().farms.update_one(
        {"_id": ObjectId(farm_id)},
        {"$set": {"priorities": weights.model_dump(), "updated_at": datetime.now(timezone.utc)}},
    )
    return {"farm_id": farm_id, "priorities": weights}


@router.get("/{farm_id}/priorities")
async def get_priorities(farm_id: str, user_id: str = Depends(get_current_user_id)):
    farm = await get_accessible_farm(farm_id, user_id)
    return {
        "farm_id": farm_id,
        "priorities": farm.get("priorities"),
        "constraints": farm.get("constraints"),
    }


@router.put("/{farm_id}/constraints")
async def set_constraints(
    farm_id: str,
    constraints: Constraints,
    user_id: str = Depends(get_current_user_id),
):
    await get_owned_farm(farm_id, user_id)
    await get_db().farms.update_one(
        {"_id": ObjectId(farm_id)},
        {"$set": {"constraints": constraints.model_dump(), "updated_at": datetime.now(timezone.utc)}},
    )
    return {"farm_id": farm_id, "constraints": constraints}
