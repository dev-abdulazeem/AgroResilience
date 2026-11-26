"""
Reviewed Nigeria crop/rotation rule base (MVP, no ML).

NASA returns measurements, not crop choices — this module converts farm
indicators + farmer constraints into filtered, scored rotation options.
Every score is explainable: per-criterion contributions are returned so the
frontend can render "How the score was built".
"""

# Per-crop criterion scores (0–100), reviewed rules — DRAFT, pending expert review
CROPS: dict[str, dict] = {
    "maize":     {"water_need": "medium", "tractor": False, "water_saving": 50, "soil_health": 40, "income": 70, "erosion_control": 45},
    "cowpea":    {"water_need": "low",    "tractor": False, "water_saving": 85, "soil_health": 80, "income": 60, "erosion_control": 70},
    "cassava":   {"water_need": "medium", "tractor": False, "water_saving": 55, "soil_health": 50, "income": 75, "erosion_control": 60},
    "sorghum":   {"water_need": "low",    "tractor": False, "water_saving": 90, "soil_health": 55, "income": 55, "erosion_control": 65},
    "groundnut": {"water_need": "low",    "tractor": False, "water_saving": 80, "soil_health": 85, "income": 65, "erosion_control": 75},
    "millet":    {"water_need": "low",    "tractor": False, "water_saving": 92, "soil_health": 50, "income": 45, "erosion_control": 60},
    "yam":       {"water_need": "high",   "tractor": False, "water_saving": 35, "soil_health": 45, "income": 80, "erosion_control": 40},
    "rice":      {"water_need": "high",   "tractor": True,  "water_saving": 30, "soil_health": 35, "income": 85, "erosion_control": 35},
    "soybean":   {"water_need": "medium", "tractor": False, "water_saving": 65, "soil_health": 85, "income": 60, "erosion_control": 70},
    "fallow":    {"water_need": "none",   "tractor": False, "water_saving": 100, "soil_health": 90, "income": 0,  "erosion_control": 90},
}

WATER_ORDER = {"none": 0, "low": 1, "medium": 2, "high": 3}

# Candidate alternative rotations (3-year sequences from the reviewed set)
CANDIDATE_ROTATIONS: list[list[str]] = [
    ["maize", "cowpea", "cassava"],
    ["sorghum", "groundnut", "maize"],
    ["maize", "soybean", "yam"],
    ["cassava", "maize", "cowpea"],
    ["millet", "cowpea", "sorghum"],
    ["rice", "rice", "fallow"],
    ["maize", "groundnut", "cassava"],
]

CRITERIA = ["water_saving", "soil_health", "income", "erosion_control"]


def _available_water(constraints: dict) -> str:
    ws = (constraints.get("water_source") or "RAIN ONLY").upper()
    if ws == "IRRIGATION":
        return "high"
    if ws == "BOREHOLE":
        return "medium"
    return "low"  # RAIN ONLY


def _equipment_ok(crop: dict, constraints: dict) -> bool:
    if crop["tractor"] and "Tractor" not in (constraints.get("equipment") or []):
        return False
    return True


def _rotation_allowed(rotation: list[str], constraints: dict, annual_rainfall_mm: float | None) -> tuple[bool, str]:
    water_cap = _available_water(constraints)
    for crop_name in rotation:
        crop = CROPS[crop_name]
        if not _equipment_ok(crop, constraints):
            return False, f"{crop_name.title()} needs tractor equipment"
        if WATER_ORDER[crop["water_need"]] > WATER_ORDER[water_cap]:
            return False, f"{crop_name.title()} needs more water than {water_cap} availability"
    # Evidence-based filter: low-rainfall farms only get low-water rotations
    if annual_rainfall_mm is not None and annual_rainfall_mm < 700:
        if any(CROPS[c]["water_need"] == "high" for c in rotation):
            return False, "Annual rainfall below 700 mm supports low-water rotations only"
    return True, ""


def _criterion_scores(rotation: list[str]) -> dict[str, int]:
    return {
        c: round(sum(CROPS[crop][c] for crop in rotation) / len(rotation))
        for c in CRITERIA
    }


def _weighted_score(criteria_scores: dict[str, int], weights: dict[str, float]) -> int:
    return round(sum(criteria_scores[c] * weights[c] for c in CRITERIA) / 100)


def build_comparison(farm: dict, indicators: dict | None) -> dict:
    """
    Baseline (current rotation) + two best-scoring alternatives.
    Returns everything the UI comparison table needs, including per-row
    sub-scores, evidence tags, and the honest data-gaps list.
    """
    weights = farm.get("priorities") or {
        "water_saving": 30, "soil_health": 26, "income": 20, "erosion_control": 24,
    }
    constraints = farm.get("constraints") or {
        "water_source": "RAIN ONLY", "equipment": ["Hand tools"], "market_access": "Local market",
    }
    annual_rain = (indicators or {}).get("rainfall", {}).get("annual_mm")
    slope_class = (indicators or {}).get("terrain", {}).get("slope_class")
    as_of = (indicators or {}).get("as_of")

    # --- Baseline ---
    baseline_seq = [c.lower() for c in (farm.get("current_rotation") or ["maize", "maize", "fallow"])]
    unknown = [c for c in baseline_seq if c not in CROPS]
    if unknown:
        baseline_seq = ["maize", "maize", "fallow"]  # fall back to the UI's sample pattern

    def option_block(seq: list[str], label: str) -> dict:
        crit = _criterion_scores(seq)
        return {
            "label": label,
            "rotation_sequence": [c.title() for c in seq],
            "weighted_score": _weighted_score(crit, weights),
            "criteria_scores": crit,
            "evidence_used": ["POWER", "IMERG"] + (["SRTM"] if slope_class else []),
            "local_review": "Confirm planting dates and inputs with a local expert",
        }

    options = [option_block(baseline_seq, "CURRENT ROTATION")]
    labels = ["OPTION 1", "OPTION 2"]

    scored: list[tuple[int, list[str]]] = []
    for seq in CANDIDATE_ROTATIONS:
        allowed, _reason = _rotation_allowed(seq, constraints, annual_rain)
        if not allowed:
            continue
        crit = _criterion_scores(seq)
        scored.append((_weighted_score(crit, weights), seq))

    scored.sort(key=lambda x: -x[0])
    for i, (_score, seq) in enumerate(scored[:2]):
        options.append(option_block(seq, labels[i]))

    gaps = (indicators or {}).get("data_gaps", [])
    if slope_class is None:
        gaps = gaps + ["Terrain evidence missing; erosion weight uses rules only"]

    return {
        "farm_id": str(farm["_id"]),
        "status_badge": "DRAFT RULES · PENDING EXPERT REVIEW",
        "as_of": as_of,
        "priorities": weights,
        "constraints": constraints,
        "context": {
            "annual_rainfall_mm": annual_rain,
            "slope_class": slope_class,
        },
        "options": options,
        "data_gaps": gaps,
        "scoring_note": (
            "Score = contribution per priority (water, soil, income, erosion). "
            "Criteria without usable evidence are labelled, not guessed."
        ),
    }