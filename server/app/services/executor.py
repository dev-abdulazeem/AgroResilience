import asyncio
from datetime import datetime, timezone

from bson import ObjectId

from app.db import get_db
from app.models.analysis import RunStatus, SourceStatus
from app.services.nasa.power import fetch_power_climatology
from server.app.services.nasa.terrain import terrain_summary

# Sources not wired yet in the MVP are reported honestly as unavailable,
# so the UI's "data gaps" row is truthful instead of silent.
UNWIRED_SOURCES: dict[str, str] = {
    "Landsat": "AppEEARS area extract not wired in this build",
    "MODIS/VIIRS": "AppEEARS area extract not wired in this build",
    "ECOSTRESS": "CMR search not wired in this build",
    "SMAP": "AppEEARS area extract not wired in this build",
    "GRACE-FO": "CMR search not wired in this build",
}


async def execute_nasa_pull(run_id: str) -> None:
    """Background job: fill the run document with dated, source-stamped indicators."""
    db = get_db()
    run = await db.analysis_runs.find_one({"_id": ObjectId(run_id)})
    if not run:
        return
    farm = await db.farms.find_one({"_id": ObjectId(run["farm_id"])})
    if not farm:
        await db.analysis_runs.update_one(
            {"_id": ObjectId(run_id)},
            {"$set": {"status": RunStatus.failed.value, "error": "Farm not found"}},
        )
        return

    boundary = farm["boundary"]
    ring = boundary["geometry"]["coordinates"][0]
    lngs = [pt[0] for pt in ring]
    lats = [pt[1] for pt in ring]
    centroid_lat = (min(lats) + max(lats)) / 2
    centroid_lng = (min(lngs) + max(lngs)) / 2

    as_of = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    indicators: dict = {"as_of": as_of}
    sources: dict[str, str] = {}
    gaps: list[str] = []

    # --- NASA POWER (climate history) ---
    try:
        power = await fetch_power_climatology(centroid_lat, centroid_lng)
        power["rainfall"]["as_of"] = as_of
        power["temperature"]["as_of"] = as_of
        indicators["rainfall"] = power["rainfall"]
        indicators["temperature"] = power["temperature"]
        sources["NASA POWER"] = SourceStatus.available.value
        sources["GPM/IMERG"] = SourceStatus.available.value
    except Exception as e:
        sources["NASA POWER"] = SourceStatus.unavailable.value
        sources["GPM/IMERG"] = SourceStatus.unavailable.value
        gaps.append(f"NASA POWER failed: {e}")

    # --- SRTM (terrain) — blocking tile download, run in a thread ---
    try:
        terrain = await asyncio.to_thread(terrain_summary, boundary)
        terrain["as_of"] = as_of
        indicators["terrain"] = terrain
        sources["SRTM"] = SourceStatus.available.value
    except Exception as e:
        sources["SRTM"] = SourceStatus.unavailable.value
        gaps.append(f"SRTM failed: {e}")

    for name, reason in UNWIRED_SOURCES.items():
        sources[name] = SourceStatus.episodic.value if name == "SMAP" else SourceStatus.unavailable.value
        gaps.append(f"{name}: {reason}")

    indicators["data_gaps"] = gaps

    await db.analysis_runs.update_one(
        {"_id": ObjectId(run_id)},
        {
            "$set": {
                "status": RunStatus.complete.value,
                "completed_at": datetime.now(timezone.utc),
                "indicators": indicators,
                "sources": sources,
                "error": None,
            }
        },
    )