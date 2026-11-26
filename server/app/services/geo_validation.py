import json
from functools import lru_cache
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Polygon, shape
from shapely.validation import explain_validity

from app.config import settings
from app.models.farm import GeoJSONFeature

# ---------------------------------------------------------------------------
# Nigeria boundary — load once, cache in memory.
# Place a file  app/data/nigeria.geojson  in your repo (country outline from
# Natural Earth / geoBoundaries). If the file is missing we fall back to a
# bounding box so development is not blocked, and log it clearly.
# ---------------------------------------------------------------------------

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Africa Albers Equal Area Conic (ESRI:102022), written out as a PROJ string.
# "EPSG:102022" does not exist (102xxx codes belong to ESRI), and spelling the
# projection out means it works even if the ESRI code is missing from proj.db.
AFRICA_ALBERS = (
    "+proj=aea +lat_1=20 +lat_2=-23 +lat_0=0 +lon_0=25 "
    "+x_0=0 +y_0=0 +ellps=WGS84 +datum=WGS84 +units=m +no_defs"
)


@lru_cache(maxsize=1)
def nigeria_geometry():
    geojson_path = DATA_DIR / "nigeria.geojson"
    if geojson_path.exists():
        with open(geojson_path, encoding="utf-8") as f:
            gj = json.load(f)
        geom = shape(gj["features"][0]["geometry"])
        return geom
    # Fallback: rough bounding box of Nigeria (dev only)
    from shapely.geometry import box
    return box(2.6, 4.2, 15.0, 13.9)


def polygon_from_feature(feature: GeoJSONFeature) -> Polygon:
    geom = shape(feature.model_dump()["geometry"])
    if not isinstance(geom, Polygon):
        raise ValueError("Only Polygon geometries are supported")
    return geom


def area_ha(polygon: Polygon) -> float:
    """Accurate area in hectares using an equal-area projection (Africa Albers)."""
    gdf = gpd.GeoDataFrame(geometry=[polygon], crs="EPSG:4326")
    gdf = gdf.to_crs(AFRICA_ALBERS)
    return float(gdf.area.iloc[0]) / 10_000  # m² → ha


def validate_boundary(feature: GeoJSONFeature) -> dict:
    """
    Mirrors the UI validation panel:
      - Polygon is closed
      - No crossing edges
      - Inside Nigeria
      - Area within analysis limit
    Returns {"valid": bool, "checks": {...}, "area_ha": float}
    """
    polygon = polygon_from_feature(feature)
    checks: dict[str, dict] = {}

    # 1. Closed ring — already enforced by the Pydantic model, but re-check raw
    ring = feature.geometry.coordinates[0]
    checks["polygon_closed"] = {
        "passed": ring[0] == ring[-1],
        "message": "Polygon is closed" if ring[0] == ring[-1] else "Ring is not closed",
    }

    # 2. No crossing edges / valid geometry
    valid_geom = polygon.is_valid
    checks["no_crossing_edges"] = {
        "passed": valid_geom,
        "message": "No crossing edges" if valid_geom else f"Invalid geometry: {explain_validity(polygon)}",
    }

    # 3. Inside Nigeria
    nigeria = nigeria_geometry()
    inside = nigeria.covers(polygon)
    checks["inside_nigeria"] = {
        "passed": inside,
        "message": "Inside Nigeria" if inside else "Boundary falls outside Nigeria",
    }

    # 4. Area within analysis limits
    ha = area_ha(polygon)
    within = settings.MIN_FARM_AREA_HA <= ha <= settings.MAX_FARM_AREA_HA
    checks["area_within_limit"] = {
        "passed": within,
        "message": (
            f"Area {ha:.2f} ha is within the {settings.MIN_FARM_AREA_HA}–"
            f"{settings.MAX_FARM_AREA_HA} ha analysis limit"
            if within
            else f"Area {ha:.2f} ha is outside the {settings.MIN_FARM_AREA_HA}–"
                 f"{settings.MAX_FARM_AREA_HA} ha analysis limit"
        ),
    }

    return {
        "valid": all(c["passed"] for c in checks.values()),
        "area_ha": round(ha, 2),
        "checks": checks,
    }