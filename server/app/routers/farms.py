from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pymongo import ReturnDocument

from app.db import get_db
from app.models.farm import Farm, FarmCreate, FarmUpdate, GeoJSONFeature, SharedFarm
from app.routers.auth import get_current_user_id
from app.services.farm_access import (
    access_role,
    get_accessible_farm,
    get_owned_farm,
    latest_runs_by_farm,
    parse_farm_id,
)
from app.services.geo_validation import validate_boundary
from app.services.rules import CROPS

router = APIRouter(prefix="/farms", tags=["farms"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def farm_doc_to_model(doc: dict, latest_run: dict | None = None,
                      access: str = "owner", cls=Farm, **extra):
    data = dict(doc)
    data["id"] = str(data.pop("_id"))
    data["latest_analysis"] = (
        {
            "run_id": str(latest_run["_id"]),
            "status": getattr(latest_run.get("status"), "value", latest_run.get("status")),
            "requested_at": latest_run.get("requested_at"),
            "completed_at": latest_run.get("completed_at"),
        }
        if latest_run else None
    )
    data["access"] = access
    data.update(extra)
    return cls(**data)


def clean_rotation(rotation: list[str] | None) -> list[str] | None:
    """Only known crops are accepted (they feed the scoring rules). Stored as 'Maize', 'Cowpea'..."""
    if not rotation:
        return None
    cleaned, unknown = [], []
    for crop in rotation:
        key = crop.strip().lower()
        if key in CROPS:
            cleaned.append(key.title())
        else:
            unknown.append(crop)
    if unknown:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Unknown crop(s) in current_rotation",
                "unknown": unknown,
                "valid_crops": sorted(c.title() for c in CROPS),
            },
        )
    return cleaned


# ---------------------------------------------------------------------------
# List / create
# ---------------------------------------------------------------------------

@router.get("")
async def list_farms(user_id: str = Depends(get_current_user_id)):
    """Dashboard farm list (your own farms, newest first) with each farm's last analysis."""
    db = get_db()
    docs = [d async for d in db.farms.find({"owner_id": user_id}).sort("created_at", -1)]
    latest = await latest_runs_by_farm([str(d["_id"]) for d in docs])
    return [farm_doc_to_model(d, latest.get(str(d["_id"]))) for d in docs]


@router.post("", status_code=201)
async def create_farm(payload: FarmCreate, user_id: str = Depends(get_current_user_id)):
    db = get_db()
    result = validate_boundary(payload.boundary)
    if not result["valid"]:
        raise HTTPException(status_code=422, detail=result)

    now = datetime.now(timezone.utc)
    doc = {
        "owner_id": user_id,
        "name": payload.name.strip(),
        "state": payload.state.value,
        "boundary": payload.boundary.model_dump(),
        "area_ha": result["area_ha"],
        "current_rotation": clean_rotation(payload.current_rotation),
        "created_at": now,
        "updated_at": now,
    }
    inserted = await db.farms.insert_one(doc)
    doc["_id"] = inserted.inserted_id
    return farm_doc_to_model(doc)


# NOTE: fixed paths (validate-boundary, shared-with-me) are declared BEFORE "/{farm_id}"
# so they are never mistaken for a farm id.

@router.post("/validate-boundary")
async def validate_new_boundary(
    boundary: GeoJSONFeature,
    user_id: str = Depends(get_current_user_id),
):
    """Validate a boundary for a farm that does not exist yet (live, while drawing). Saves nothing."""
    return validate_boundary(boundary)


@router.get("/shared-with-me")
async def shared_with_me(user_id: str = Depends(get_current_user_id)):
    """Farms that other users have shared with this (agronomist) account. Read-only access."""
    db = get_db()
    shares = [s async for s in db.farm_shares.find({"agronomist_id": user_id}).sort("created_at", -1)]
    farm_oids = [ObjectId(s["farm_id"]) for s in shares if ObjectId.is_valid(s["farm_id"])]
    farms = {str(d["_id"]): d async for d in db.farms.find({"_id": {"$in": farm_oids}})}

    owner_oids = [ObjectId(f["owner_id"]) for f in farms.values() if ObjectId.is_valid(f["owner_id"])]
    owners = {
        str(u["_id"]): u.get("full_name")
        async for u in db.users.find({"_id": {"$in": owner_oids}}, {"full_name": 1})
    }
    latest = await latest_runs_by_farm(list(farms))

    result = []
    for share in shares:
        farm = farms.get(share["farm_id"])
        if not farm:  # farm was deleted after sharing
            continue
        result.append(
            farm_doc_to_model(
                farm, latest.get(share["farm_id"]), "agronomist", SharedFarm,
                owner_name=owners.get(farm["owner_id"]), shared_at=share["created_at"],
            )
        )
    return result


# ---------------------------------------------------------------------------
# One farm
# ---------------------------------------------------------------------------

@router.get("/{farm_id}")
async def get_farm(farm_id: str, user_id: str = Depends(get_current_user_id)):
    """Farm detail. Works for the owner and for agronomists the farm was shared with."""
    farm = await get_accessible_farm(farm_id, user_id)
    latest = await latest_runs_by_farm([str(farm["_id"])])
    return farm_doc_to_model(farm, latest.get(str(farm["_id"])), access_role(farm, user_id))


@router.put("/{farm_id}")
async def update_farm(
    farm_id: str,
    payload: FarmUpdate,
    user_id: str = Depends(get_current_user_id),
):
    """Edit name, state and/or current rotation (and optionally the boundary). Owner only."""
    farm = await get_owned_farm(farm_id, user_id)
    sent = payload.model_fields_set
    updates: dict = {}

    if "name" in sent and payload.name is not None:
        name = payload.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="Farm name cannot be empty")
        updates["name"] = name
    if "state" in sent and payload.state is not None:
        updates["state"] = payload.state.value
    if "current_rotation" in sent:  # null / [] clears it
        updates["current_rotation"] = clean_rotation(payload.current_rotation)
    if "boundary" in sent and payload.boundary is not None:
        result = validate_boundary(payload.boundary)
        if not result["valid"]:
            raise HTTPException(status_code=422, detail=result)
        updates["boundary"] = payload.boundary.model_dump()
        updates["area_ha"] = result["area_ha"]

    if not updates:
        raise HTTPException(status_code=422, detail="Nothing to update")
    updates["updated_at"] = datetime.now(timezone.utc)

    updated = await get_db().farms.find_one_and_update(
        {"_id": farm["_id"]}, {"$set": updates}, return_document=ReturnDocument.AFTER
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Farm not found")
    latest = await latest_runs_by_farm([farm_id])
    return farm_doc_to_model(updated, latest.get(str(farm["_id"])))


@router.delete("/{farm_id}")
async def delete_farm(farm_id: str, user_id: str = Depends(get_current_user_id)):
    """Delete a farm and everything attached to it (runs, readings, scenarios, shares). Owner only."""
    farm = await get_owned_farm(farm_id, user_id)
    db = get_db()
    fid = str(farm["_id"])
    await db.analysis_runs.delete_many({"farm_id": fid})
    await db.sensor_readings.delete_many({"farm_id": fid})
    await db.scenarios.delete_many({"farm_id": fid})
    await db.farm_shares.delete_many({"farm_id": fid})
    await db.farms.delete_one({"_id": farm["_id"]})
    return {"deleted": True, "farm_id": fid}


@router.put("/{farm_id}/boundary")
async def update_boundary(
    farm_id: str,
    boundary: GeoJSONFeature,
    user_id: str = Depends(get_current_user_id),
):
    """Draw / edit points, then save. Re-validates before saving. Owner only."""
    farm = await get_owned_farm(farm_id, user_id)

    result = validate_boundary(boundary)
    if not result["valid"]:
        raise HTTPException(status_code=422, detail=result)

    updated = await get_db().farms.find_one_and_update(
        {"_id": farm["_id"]},
        {
            "$set": {
                "boundary": boundary.model_dump(),
                "area_ha": result["area_ha"],
                "updated_at": datetime.now(timezone.utc),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Farm not found")
    return farm_doc_to_model(updated)


@router.post("/{farm_id}/validate-boundary")
async def validate_only(
    farm_id: str,
    boundary: GeoJSONFeature,
    user_id: str = Depends(get_current_user_id),
):
    """Validate a boundary without saving (kept for compatibility; see POST /farms/validate-boundary)."""
    parse_farm_id(farm_id)
    return validate_boundary(boundary)


@router.get("/{farm_id}/boundary/export")
async def export_boundary(farm_id: str, user_id: str = Depends(get_current_user_id)):
    """Export the saved boundary as a GeoJSON FeatureCollection."""
    doc = await get_accessible_farm(farm_id, user_id)
    return {"type": "FeatureCollection", "features": [doc["boundary"]]}
