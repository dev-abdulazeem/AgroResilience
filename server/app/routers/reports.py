from fastapi import APIRouter, Depends, Response

from app.db import get_db
from app.models.analysis import RunStatus
from app.routers.auth import get_current_user_id
from app.services.farm_access import get_accessible_farm
from app.services.report import render_report
from app.services.rules import build_comparison

router = APIRouter(prefix="/farms", tags=["reports"])


async def _latest_complete_run(db, farm_id: str) -> dict | None:
    return await db.analysis_runs.find_one(
        {"farm_id": farm_id, "status": RunStatus.complete.value},
        sort=[("completed_at", -1)],
    )


@router.get("/{farm_id}/report")
async def export_report(
    farm_id: str,
    download: bool = False,
    user_id: str = Depends(get_current_user_id),
):
    """Full analysis report as a self-contained HTML page (print-to-PDF ready)."""
    farm = await get_accessible_farm(farm_id, user_id)
    run = await _latest_complete_run(get_db(), str(farm["_id"]))
    comparison = build_comparison(farm, run["indicators"]) if run and run.get("indicators") else None
    html_out = render_report(farm, run, comparison)

    headers = {"Content-Type": "text/html; charset=utf-8"}
    if download:
        safe_name = farm["name"].replace(" ", "_")
        headers["Content-Disposition"] = f'attachment; filename="AgroResilience_{safe_name}_report.html"'
    return Response(content=html_out, media_type="text/html", headers=headers)


@router.get("/{farm_id}/scenarios")
async def list_scenarios(farm_id: str, user_id: str = Depends(get_current_user_id)):
    """Saved rotation-plan scenarios, newest first."""
    farm = await get_accessible_farm(farm_id, user_id)
    cursor = get_db().scenarios.find({"farm_id": str(farm["_id"])}).sort("created_at", -1)
    return [
        {
            "id": str(doc["_id"]),
            "farm_id": doc["farm_id"],
            "name": doc.get("name"),
            "comparison": doc.get("comparison"),
            "created_at": doc.get("created_at"),
        }
        async for doc in cursor
    ]
