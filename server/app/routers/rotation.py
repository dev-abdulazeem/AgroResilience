from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.db import get_db
from app.models.analysis import RunStatus
from app.routers.auth import get_current_user_id
from app.services.farm_access import get_accessible_farm, get_owned_farm
from app.services.rules import build_comparison

router = APIRouter(prefix="/farms", tags=["rotation"])


async def _latest_complete_run(db, farm_id: str) -> dict | None:
    return await db.analysis_runs.find_one(
        {"farm_id": farm_id, "status": RunStatus.complete.value},
        sort=[("completed_at", -1)],
    )


@router.get("/{farm_id}/rotation-options")
async def rotation_options(farm_id: str, user_id: str = Depends(get_current_user_id)):
    """Baseline + two alternatives, with per-criterion scores and evidence tags."""
    farm = await get_accessible_farm(farm_id, user_id)
    run = await _latest_complete_run(get_db(), str(farm["_id"]))
    if not run:
        raise HTTPException(status_code=409, detail="Run the NASA analysis before comparing options")
    if not run.get("indicators"):
        raise HTTPException(status_code=409, detail="The latest analysis run has no NASA indicators stored yet")
    return build_comparison(farm, run["indicators"])


@router.post("/{farm_id}/scenarios", status_code=201)
async def save_scenario(farm_id: str, payload: dict, user_id: str = Depends(get_current_user_id)):
    """Save a comparison the farmer wants to keep (UI 'Save scenario'). Owner only."""
    farm = await get_owned_farm(farm_id, user_id)
    doc = {
        "farm_id": str(farm["_id"]),
        "owner_id": user_id,
        "name": payload.get("name", "Saved scenario"),
        "comparison": payload.get("comparison"),
        "created_at": datetime.now(timezone.utc),
    }
    inserted = await get_db().scenarios.insert_one(doc)
    doc.pop("_id", None)  # insert_one adds an ObjectId that can't be sent as JSON
    return {"id": str(inserted.inserted_id), **doc}
