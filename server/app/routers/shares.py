from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pymongo.errors import DuplicateKeyError

from app.db import get_db
from app.models.farm import FarmShare, ShareCreate
from app.routers.auth import get_current_user_id
from app.services.farm_access import get_owned_farm

router = APIRouter(prefix="/farms", tags=["sharing"])


def share_to_model(doc: dict) -> FarmShare:
    return FarmShare(
        id=str(doc["_id"]),
        farm_id=doc["farm_id"],
        agronomist_id=doc["agronomist_id"],
        agronomist_name=doc.get("agronomist_name"),
        agronomist_email=doc.get("agronomist_email"),
        agronomist_phone=doc.get("agronomist_phone"),
        created_at=doc["created_at"],
    )


@router.post("/{farm_id}/shares", status_code=201)
async def share_farm(
    farm_id: str,
    payload: ShareCreate,
    user_id: str = Depends(get_current_user_id),
):
    """'Share with agronomist': give an agronomist read-only access, by their email or phone."""
    farm = await get_owned_farm(farm_id, user_id)
    db = get_db()
    identifier = payload.identifier.strip()

    target = await db.users.find_one({"$or": [{"email": identifier.lower()}, {"phone": identifier}]})
    if not target:
        raise HTTPException(status_code=404, detail="No account found with that email or phone")
    target_id = str(target["_id"])
    if target_id == user_id:
        raise HTTPException(status_code=422, detail="You already own this farm")
    if str(getattr(target.get("role"), "value", target.get("role", ""))).lower() != "agronomist":
        raise HTTPException(status_code=422, detail="That account is not registered as an agronomist")

    fid = str(farm["_id"])
    if await db.farm_shares.find_one({"farm_id": fid, "agronomist_id": target_id}):
        raise HTTPException(status_code=409, detail="Already shared with this agronomist")

    doc = {
        "farm_id": fid,
        "owner_id": user_id,
        "agronomist_id": target_id,
        "agronomist_name": target.get("full_name"),
        "agronomist_email": target.get("email"),
        "agronomist_phone": target.get("phone"),
        "created_at": datetime.now(timezone.utc),
    }
    try:
        inserted = await db.farm_shares.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Already shared with this agronomist")
    doc["_id"] = inserted.inserted_id
    return share_to_model(doc)


@router.get("/{farm_id}/shares")
async def list_shares(farm_id: str, user_id: str = Depends(get_current_user_id)):
    """Who currently has access to this farm. Owner only."""
    farm = await get_owned_farm(farm_id, user_id)
    cursor = get_db().farm_shares.find({"farm_id": str(farm["_id"])}).sort("created_at", -1)
    return [share_to_model(d) async for d in cursor]


@router.delete("/{farm_id}/shares/{share_id}")
async def revoke_share(farm_id: str, share_id: str, user_id: str = Depends(get_current_user_id)):
    """Remove an agronomist's access. Owner only."""
    farm = await get_owned_farm(farm_id, user_id)
    if not ObjectId.is_valid(share_id):
        raise HTTPException(status_code=400, detail="Invalid share id")
    result = await get_db().farm_shares.delete_one(
        {"_id": ObjectId(share_id), "farm_id": str(farm["_id"])}
    )
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Share not found")
    return {"revoked": True, "share_id": share_id}
