"""Shared helpers: who may see / change a farm, and latest-run lookups."""
from bson import ObjectId
from fastapi import HTTPException

from app.db import get_db


def parse_farm_id(farm_id: str) -> ObjectId:
    if not ObjectId.is_valid(farm_id):
        raise HTTPException(status_code=400, detail="Invalid farm id")
    return ObjectId(farm_id)


async def get_owned_farm(farm_id: str, user_id: str) -> dict:
    """Owner only (edit / delete / run analysis / share). 404 hides other people's farms."""
    oid = parse_farm_id(farm_id)
    doc = await get_db().farms.find_one({"_id": oid, "owner_id": user_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Farm not found")
    return doc


async def get_accessible_farm(farm_id: str, user_id: str) -> dict:
    """Owner OR an agronomist the farm was shared with (read-only endpoints)."""
    oid = parse_farm_id(farm_id)
    db = get_db()
    doc = await db.farms.find_one({"_id": oid})
    if not doc:
        raise HTTPException(status_code=404, detail="Farm not found")
    if doc.get("owner_id") == user_id:
        return doc
    share = await db.farm_shares.find_one({"farm_id": str(oid), "agronomist_id": user_id})
    if not share:
        raise HTTPException(status_code=404, detail="Farm not found")
    return doc


def access_role(farm_doc: dict, user_id: str) -> str:
    return "owner" if farm_doc.get("owner_id") == user_id else "agronomist"


def _plain(value):
    return getattr(value, "value", value)


def summarize_run(run: dict) -> dict:
    return {
        "run_id": str(run["_id"]),
        "status": _plain(run.get("status")),
        "requested_at": run.get("requested_at"),
        "completed_at": run.get("completed_at"),
    }


async def latest_runs_by_farm(farm_ids: list[str]) -> dict[str, dict]:
    """Newest analysis run per farm, in one query (indicators left out: they are big)."""
    if not farm_ids:
        return {}
    pipeline = [
        {"$match": {"farm_id": {"$in": farm_ids}}},
        {"$sort": {"requested_at": -1}},
        {"$group": {"_id": "$farm_id", "run": {"$first": "$$ROOT"}}},
    ]
    out: dict[str, dict] = {}
    async for row in get_db().analysis_runs.aggregate(pipeline):
        run = row["run"]
        run.pop("indicators", None)
        out[row["_id"]] = run
    return out
