from fastapi import APIRouter, Depends, HTTPException

from app.db import get_db
from app.models.analysis import RunStatus
from app.routers.auth import get_current_user_id
from app.services import ai
from app.services.farm_access import get_accessible_farm
from app.services.rules import build_comparison

router = APIRouter(prefix="/ai", tags=["ai"])


async def _farm_context(farm_id: str, user_id: str) -> tuple[dict, dict]:
    """Returns (farm document, context dict for the AI). Owner or shared agronomist."""
    farm = await get_accessible_farm(farm_id, user_id)
    run = await get_db().analysis_runs.find_one(
        {"farm_id": str(farm["_id"]), "status": RunStatus.complete.value},
        sort=[("completed_at", -1)],
    )
    indicators = (run or {}).get("indicators")
    context = {
        "farm": {"name": farm["name"], "state": farm["state"], "area_ha": farm["area_ha"]},
        "priorities": farm.get("priorities"),
        "constraints": farm.get("constraints"),
        "nasa_indicators": indicators,
        "data_gaps": (indicators or {}).get("data_gaps", []),
    }
    return farm, context


@router.post("/explain-option")
async def explain_option(payload: dict, user_id: str = Depends(get_current_user_id)):
    """
    Body: {"farm_id": "...", "option_index": 0|1|2}
    Returns the LLM's benefits/trade-offs/gap note for that column of the table.
    """
    farm_id = payload.get("farm_id", "")
    try:
        option_index = int(payload.get("option_index", 0))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="option_index must be a number (0, 1 or 2)")

    farm, context = await _farm_context(farm_id, user_id)
    if not context["nasa_indicators"]:
        raise HTTPException(status_code=409, detail="Run the NASA analysis first")

    # Rebuild the deterministic comparison server-side so the LLM can only
    # explain the exact scores shown in the UI, never invent its own.
    comparison = build_comparison(farm, context["nasa_indicators"])
    if not 0 <= option_index < len(comparison["options"]):
        raise HTTPException(status_code=400, detail="Invalid option_index")

    try:
        explanation = await ai.explain_option(comparison["options"][option_index], comparison)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    return {
        "farm_id": farm_id,
        "option": comparison["options"][option_index]["label"],
        "draft_rules_pending_expert_review": True,
        **explanation,
    }


@router.post("/chat")
async def chat(payload: dict, user_id: str = Depends(get_current_user_id)):
    """Body: {"farm_id": "...", "messages": [{"role": "user", "content": "..."}]}."""
    farm_id = payload.get("farm_id", "")
    messages = payload.get("messages") or []
    if not messages:
        raise HTTPException(status_code=422, detail="messages is required")
    _farm, context = await _farm_context(farm_id, user_id)
    try:
        answer = await ai.chat(messages, context)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    return {"answer": answer, "grounded_in_farm_data": context["nasa_indicators"] is not None}
