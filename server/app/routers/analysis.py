import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from shapely.geometry import shape

from app.config import settings
from app.db import get_db
from app.models.analysis import AnalysisRun, RunStatus, SourceProgress, SourceStatus
from app.routers.auth import get_current_user_id
from app.services.farm_access import get_accessible_farm, get_owned_farm
from app.services.demo_data import demo_indicators
from app.services.nasa.appeears import AppEEARSClient, AppEEARSError
from app.services.nasa.power import fetch_power_climatology
from app.services.nasa.terrain import terrain_summary
from app.services.nasa.vegetation import fetch_ndvi

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/farms", tags=["analysis"])

# Sources shown on the dashboard. NASA POWER and SRTM are wired below; the rest
# stay as honest data gaps until they are connected.
TRACKED_SOURCES: dict[str, SourceStatus] = {
    "NASA POWER": SourceStatus.pending,
    "GPM/IMERG": SourceStatus.pending,
    "Landsat": SourceStatus.pending,
    "MODIS/VIIRS": SourceStatus.pending,
    "ECOSTRESS": SourceStatus.episodic,   # overpass-dependent
    "SRTM": SourceStatus.available,       # static terrain
    "SMAP": SourceStatus.episodic,        # updates periodically
    "GRACE-FO": SourceStatus.available,   # regional trend
}

# Sources that a run actually pulls. Each one reports live progress.
# Add a source here when you wire it (Landsat, SMAP, ...).
PULL_PLAN: list[str] = ["NASA POWER", "SRTM", "MODIS/VIIRS"]

UNWIRED_GAP = "Landsat/HLS, VIIRS, ECOSTRESS, SMAP and GRACE-FO are not connected yet"
VEGETATION_CACHE = timedelta(days=7)  # reuse a recent NDVI pull for the same farm centre
STALE_RUN_AFTER = timedelta(minutes=10)  # a RUNNING run older than this is treated as dead


def _run_inline() -> bool:
    """
    Serverless hosts (AWS Lambda, Vercel) freeze or kill BackgroundTasks once the
    response is sent, which leaves runs stuck on RUNNING. On those hosts (or when
    RUN_INLINE=true) the pull is awaited inside the request instead.
    """
    on_serverless = bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME") or os.getenv("VERCEL"))
    return settings.RUN_INLINE or on_serverless


def run_doc_to_model(doc: dict) -> AnalysisRun:
    return AnalysisRun(
        id=str(doc["_id"]),
        farm_id=doc["farm_id"],
        status=doc.get("status", RunStatus.queued),
        window=doc.get("window", "Jan-Dec history"),
        requested_at=doc.get("requested_at", datetime.now(timezone.utc)),
        completed_at=doc.get("completed_at"),
        error=doc.get("error"),
        indicators=doc.get("indicators"),
        sources=doc.get("sources", {}),
        progress=doc.get("progress", {}),
    )


async def _save(run_oid, **fields) -> None:
    await get_db().analysis_runs.update_one({"_id": run_oid}, {"$set": fields})


async def _cached_vegetation(farm_id: str, lat: float, lng: float) -> dict | None:
    """A recent REAL NDVI result for the same farm centre, so repeat runs are instant."""
    run = await get_db().analysis_runs.find_one(
        {
            "farm_id": farm_id,
            "status": RunStatus.complete.value,
            "completed_at": {"$gte": datetime.now(timezone.utc) - VEGETATION_CACHE},
            "indicators.vegetation": {"$exists": True},
        },
        sort=[("completed_at", -1)],
        projection={"indicators.vegetation": 1},
    )
    veg = ((run or {}).get("indicators") or {}).get("vegetation")
    # Never reuse demo data as if it were a real NASA measurement
    if (
        veg
        and not veg.get("demo")
        and veg.get("point") == {"lat": round(lat, 5), "lng": round(lng, 5)}
    ):
        return {**veg, "from_cache": True}
    return None


def _gap_text(label: str, exc: Exception) -> str:
    # AppEEARSError messages are written to be safe and readable; others just show the type
    detail = str(exc) if isinstance(exc, AppEEARSError) else type(exc).__name__
    return f"{label} unavailable ({detail})"


async def execute_nasa_pull(run_oid, farm_id: str, boundary: dict) -> None:
    """
    Collect the farm's indicators and save per-source progress.

    settings.DATA_MODE decides where the data comes from:
      demo  - sample data, no network, every figure labelled DEMO (safe for pitches)
      mixed - real NASA POWER + SRTM, demo vegetation
      live  - everything real
    A real source that fails becomes a named data gap instead of being guessed.
    If nothing at all can be retrieved the run is FAILED. The whole pull is capped
    by settings.RUN_TIMEOUT_SECONDS so a run can never hang on RUNNING.
    """
    mode = settings.DATA_MODE
    as_of = datetime.now(timezone.utc).date().isoformat()
    sources = {k: v.value for k, v in TRACKED_SOURCES.items()}
    progress = {name: SourceProgress.queued.value for name in PULL_PLAN}
    indicators: dict = {"as_of": as_of, "data_mode": mode}
    gaps: list[str] = []
    demo_sources: list[str] = []

    async def set_state(name: str, state: SourceProgress) -> None:
        progress[name] = state.value
        await _save(run_oid, progress=dict(progress))

    try:
        point = shape(boundary["geometry"]).centroid
        lat, lng = point.y, point.x
        demo = demo_indicators(lat, lng) if mode != "live" else {}

        async def use_demo(name: str, keys: tuple, pause: float) -> None:
            """Fill a source with labelled demo data (never counted as a real NASA source)."""
            await set_state(name, SourceProgress.running)
            await asyncio.sleep(settings.DEMO_STEP_SECONDS * pause)
            for key in keys:
                indicators[key] = demo[key]
            sources[name] = SourceStatus.pending.value
            demo_sources.append(name)
            await set_state(name, SourceProgress.done)

        async def pull_power() -> None:
            if mode == "demo":
                return await use_demo("NASA POWER", ("rainfall", "temperature"), 1.0)
            await set_state("NASA POWER", SourceProgress.running)
            try:
                power = await fetch_power_climatology(lat, lng)
                if any(v < 0 for v in power["rainfall"]["monthly_mm"]):
                    raise ValueError("POWER returned fill values for this location")
                for block in power.values():
                    block["as_of"] = as_of
                indicators.update(power)
                sources["NASA POWER"] = SourceStatus.available.value
                await set_state("NASA POWER", SourceProgress.done)
            except Exception as exc:
                logger.warning("NASA POWER pull failed: %r", exc)
                sources["NASA POWER"] = SourceStatus.pending.value
                gaps.append(f"NASA POWER rainfall and temperature unavailable ({type(exc).__name__})")
                await set_state("NASA POWER", SourceProgress.failed)

        async def pull_terrain() -> None:
            if mode == "demo":
                return await use_demo("SRTM", ("terrain",), 1.6)
            await set_state("SRTM", SourceProgress.running)
            try:
                terrain = await asyncio.to_thread(terrain_summary, boundary)  # blocking code
                terrain["as_of"] = as_of
                indicators["terrain"] = terrain
                sources["SRTM"] = SourceStatus.available.value
                await set_state("SRTM", SourceProgress.done)
            except Exception as exc:
                logger.warning("SRTM terrain pull failed: %r", exc)
                sources["SRTM"] = SourceStatus.pending.value
                gaps.append(f"SRTM terrain unavailable ({type(exc).__name__})")
                await set_state("SRTM", SourceProgress.failed)

        async def pull_vegetation() -> None:
            if mode in ("demo", "mixed"):
                return await use_demo("MODIS/VIIRS", ("vegetation",), 2.4)
            await set_state("MODIS/VIIRS", SourceProgress.running)
            try:
                if not (settings.EARTHDATA_USERNAME and settings.EARTHDATA_PASSWORD):
                    raise AppEEARSError(
                        "Earthdata login is not set: add EARTHDATA_USERNAME and EARTHDATA_PASSWORD to .env"
                    )
                vegetation = await _cached_vegetation(farm_id, lat, lng)
                if vegetation is None:
                    client = AppEEARSClient(
                        settings.EARTHDATA_USERNAME,
                        settings.EARTHDATA_PASSWORD,
                        max_wait_seconds=settings.APPEEARS_MAX_WAIT_SECONDS,
                    )
                    vegetation = await fetch_ndvi(client, lat, lng)
                indicators["vegetation"] = vegetation
                sources["MODIS/VIIRS"] = SourceStatus.available.value
                await set_state("MODIS/VIIRS", SourceProgress.done)
            except Exception as exc:
                logger.warning("MODIS vegetation pull failed: %r", exc)
                sources["MODIS/VIIRS"] = SourceStatus.pending.value
                gaps.append(_gap_text("MODIS vegetation (NDVI)", exc))
                await set_state("MODIS/VIIRS", SourceProgress.failed)

        # Hard cap so a run can never hang forever on RUNNING
        await asyncio.wait_for(
            asyncio.gather(pull_power(), pull_terrain(), pull_vegetation()),
            timeout=settings.RUN_TIMEOUT_SECONDS,
        )

        if demo_sources:
            labels = {"NASA POWER": "rainfall and temperature", "SRTM": "terrain", "MODIS/VIIRS": "vegetation (NDVI)"}
            what = ", ".join(labels[s] for s in PULL_PLAN if s in demo_sources)
            gaps.insert(0, f"DEMO DATA: {what} are sample values for demonstration, not NASA measurements")
        indicators["demo_sources"] = demo_sources

        got_data = any(k in indicators for k in ("rainfall", "terrain", "vegetation"))
        indicators["data_gaps"] = gaps + [UNWIRED_GAP]
        update: dict = {
            "status": RunStatus.complete.value if got_data else RunStatus.failed.value,
            "completed_at": datetime.now(timezone.utc),
            "sources": sources,
            "progress": dict(progress),
            "indicators": indicators if got_data else None,
            "error": None if got_data else "; ".join(gaps) or "No NASA data could be retrieved",
        }
    except asyncio.TimeoutError:
        logger.error("Analysis run %s timed out after %ss", run_oid, settings.RUN_TIMEOUT_SECONDS)
        update = {
            "status": RunStatus.failed.value,
            "completed_at": datetime.now(timezone.utc),
            "progress": {
                k: (v if v == SourceProgress.done.value else SourceProgress.failed.value)
                for k, v in progress.items()
            },
            "error": f"Analysis timed out after {settings.RUN_TIMEOUT_SECONDS} seconds",
        }
    except Exception as exc:  # never leave a run stuck on RUNNING
        logger.exception("Analysis run %s crashed", run_oid)
        update = {
            "status": RunStatus.failed.value,
            "completed_at": datetime.now(timezone.utc),
            "progress": {
                k: (v if v == SourceProgress.done.value else SourceProgress.failed.value)
                for k, v in progress.items()
            },
            "error": f"{type(exc).__name__}: {exc}",
        }

    await _save(run_oid, **update)


@router.post("/{farm_id}/run-analysis", status_code=202)
async def run_analysis(
    farm_id: str,
    background_tasks: BackgroundTasks,
    user_id: str = Depends(get_current_user_id),
):
    """
    Start an analysis run. On a normal server it returns 202 + RUNNING straight
    away and the pull continues in a background task; poll /analysis-status until
    COMPLETE. On serverless hosts the pull runs inside the request, so the run is
    already finished when this returns. Owner only.
    """
    farm = await get_owned_farm(farm_id, user_id)
    if not farm.get("boundary"):
        raise HTTPException(status_code=422, detail="Save a farm boundary before running analysis")

    db = get_db()
    fid = str(farm["_id"])
    now = datetime.now(timezone.utc)

    # 1. Close any run stuck on RUNNING past the cutoff (done in the database,
    #    so there is no datetime subtraction that could crash on naive values)
    await db.analysis_runs.update_many(
        {
            "farm_id": fid,
            "status": RunStatus.running.value,
            "requested_at": {"$lt": now - STALE_RUN_AFTER},
        },
        {
            "$set": {
                "status": RunStatus.failed.value,
                "error": "Run timed out and was closed automatically",
                "completed_at": now,
            }
        },
    )

    # 2. Anything still RUNNING is genuinely recent
    active = await db.analysis_runs.find_one({"farm_id": fid, "status": RunStatus.running.value})
    if active:
        raise HTTPException(status_code=409, detail="An analysis is already running for this farm")

    doc = {
        "farm_id": fid,
        "status": RunStatus.running.value,
        "window": "Jan-Dec history",
        "requested_at": now,
        "completed_at": None,
        "error": None,
        "indicators": None,
        "sources": {k: v.value for k, v in TRACKED_SOURCES.items()},
        "progress": {name: SourceProgress.queued.value for name in PULL_PLAN},
    }
    inserted = await db.analysis_runs.insert_one(doc)

    # 3. Serverless: finish the work before responding so the run cannot be frozen mid-way
    if _run_inline():
        await execute_nasa_pull(inserted.inserted_id, fid, farm["boundary"])
        final = await db.analysis_runs.find_one({"_id": inserted.inserted_id})
        return {"run_id": str(inserted.inserted_id), "status": (final or {}).get("status", RunStatus.failed.value)}

    background_tasks.add_task(execute_nasa_pull, inserted.inserted_id, fid, farm["boundary"])
    return {"run_id": str(inserted.inserted_id), "status": RunStatus.running.value}


@router.get("/{farm_id}/analysis-status")
async def analysis_status(farm_id: str, user_id: str = Depends(get_current_user_id)):
    """
    Latest run + per-source data status (dashboard table) + live per-source
    progress (progress screen). Poll this every 1-2 s while status is RUNNING.
    """
    farm = await get_accessible_farm(farm_id, user_id)
    doc = await get_db().analysis_runs.find_one(
        {"farm_id": str(farm["_id"])}, sort=[("requested_at", -1)]
    )
    latest = run_doc_to_model(doc) if doc else None

    progress = latest.progress if latest else {}
    total = len(progress)
    done = sum(1 for v in progress.values() if v == SourceProgress.done)
    failed = sum(1 for v in progress.values() if v == SourceProgress.failed)
    return {
        "farm_id": farm_id,
        "latest_run": latest,
        "sources": latest.sources if latest else {},
        "progress": progress,
        "progress_summary": {
            "total": total,
            "done": done,
            "failed": failed,
            "percent_finished": round(100 * (done + failed) / total) if total else 0,
        },
    }


@router.get("/{farm_id}/evidence")
async def get_evidence(farm_id: str, user_id: str = Depends(get_current_user_id)):
    """NASA evidence for the farm map page: farm + boundary + latest completed run."""
    farm = await get_accessible_farm(farm_id, user_id)
    doc = await get_db().analysis_runs.find_one(
        {"farm_id": str(farm["_id"]), "status": RunStatus.complete.value},
        sort=[("completed_at", -1)],
    )
    return {
        "farm": {
            "id": str(farm["_id"]),
            "name": farm["name"],
            "area_ha": farm["area_ha"],
            "boundary": farm["boundary"],
        },
        "run": run_doc_to_model(doc) if doc else None,
    }
