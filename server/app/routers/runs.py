from bson import ObjectId
from fastapi import APIRouter, Depends, Query

from app.db import get_db
from app.models.analysis import RunStatus
from app.routers.auth import get_current_user_id
from app.services.farm_access import get_accessible_farm

router = APIRouter(tags=["analysis"])


def run_summary(doc: dict, farm_name: str | None = None) -> dict:
    """One row of the dashboard runs table (no heavy indicators)."""
    status = doc.get("status")
    return {
        "id": str(doc["_id"]),
        "farm_id": doc["farm_id"],
        "farm_name": farm_name,
        "status": getattr(status, "value", status),
        "window": doc.get("window"),
        "requested_at": doc.get("requested_at"),
        "completed_at": doc.get("completed_at"),
        "error": doc.get("error"),
        "progress": doc.get("progress", {}),
        "sources": doc.get("sources", {}),
    }


@router.get("/farms/{farm_id}/analysis-runs")
async def farm_runs(
    farm_id: str,
    limit: int = Query(20, ge=1, le=100),
    user_id: str = Depends(get_current_user_id),
):
    """Analysis history for one farm, newest first (owner or shared agronomist)."""
    farm = await get_accessible_farm(farm_id, user_id)
    cursor = (
        get_db().analysis_runs.find({"farm_id": str(farm["_id"])}, {"indicators": 0})
        .sort("requested_at", -1)
        .limit(limit)
    )
    return [run_summary(d, farm["name"]) async for d in cursor]


@router.get("/analysis-runs")
async def all_runs(
    limit: int = Query(50, ge=1, le=200),
    status: RunStatus | None = None,
    user_id: str = Depends(get_current_user_id),
):
    """Analysis runs across ALL the user's farms (their own + shared with them), newest first."""
    db = get_db()
    names: dict[str, str] = {}
    async for f in db.farms.find({"owner_id": user_id}, {"name": 1}):
        names[str(f["_id"])] = f["name"]

    shared_ids = [s["farm_id"] async for s in db.farm_shares.find({"agronomist_id": user_id})]
    oids = [ObjectId(i) for i in shared_ids if ObjectId.is_valid(i)]
    if oids:
        async for f in db.farms.find({"_id": {"$in": oids}}, {"name": 1}):
            names[str(f["_id"])] = f["name"]

    if not names:
        return []
    query: dict = {"farm_id": {"$in": list(names)}}
    if status:
        query["status"] = status.value
    cursor = db.analysis_runs.find(query, {"indicators": 0}).sort("requested_at", -1).limit(limit)
    return [run_summary(d, names.get(d["farm_id"])) async for d in cursor]


    
