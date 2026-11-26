from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.db import get_db
from app.models.analysis import SensorReading, SensorReadingCreate
from app.routers.auth import get_current_user_id
from app.services.farm_access import get_accessible_farm, get_owned_farm

router = APIRouter(prefix="/farms", tags=["sensor-readings"])


def _to_model(doc: dict) -> SensorReading:
    return SensorReading(
        id=str(doc["_id"]),
        farm_id=doc["farm_id"],
        moisture_pct=doc["moisture_pct"],
        recorded_at=doc["recorded_at"],
        device_name=doc["device_name"],
        created_at=doc.get("created_at") or doc["recorded_at"],
    )


@router.post("/{farm_id}/sensor-readings", status_code=201)
async def add_reading(
    farm_id: str,
    payload: SensorReadingCreate,
    user_id: str = Depends(get_current_user_id),
):
    """Manual on-farm moisture reading (SMAP lags; UI says 'use your sensor for now'). Owner only."""
    await get_owned_farm(farm_id, user_id)
    doc = {
        "farm_id": farm_id,
        "moisture_pct": payload.moisture_pct,
        "recorded_at": payload.recorded_at,
        "device_name": payload.device_name,
        "created_at": datetime.now(timezone.utc),
    }
    inserted = await get_db().sensor_readings.insert_one(doc)
    doc["_id"] = inserted.inserted_id
    return _to_model(doc)


@router.get("/{farm_id}/sensor-readings")
async def list_readings(
    farm_id: str,
    limit: int = 30,
    user_id: str = Depends(get_current_user_id),
):
    await get_accessible_farm(farm_id, user_id)
    cursor = (
        get_db().sensor_readings.find({"farm_id": farm_id})
        .sort("recorded_at", -1)
        .limit(max(1, min(limit, 200)))
    )
    return [_to_model(d) async for d in cursor]
