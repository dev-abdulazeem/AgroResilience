from fastapi import APIRouter

from app.config import settings
from app.models.farm import Equipment, FarmState, MarketAccess, WaterSource
from app.services.rules import CRITERIA, CROPS

router = APIRouter(prefix="/meta", tags=["meta"])


@router.get("/options")
async def options():
    """
    Public (no token). Limits and dropdown values, so the frontend never hardcodes them.
    """
    return {
        "farm_area_ha": {"min": settings.MIN_FARM_AREA_HA, "max": settings.MAX_FARM_AREA_HA},
        "states": [s.value for s in FarmState],
        "water_sources": [w.value for w in WaterSource],
        "equipment": [e.value for e in Equipment],
        "market_access": [m.value for m in MarketAccess],
        "crops": sorted(c.title() for c in CROPS),
        "priority_criteria": list(CRITERIA),
    }
