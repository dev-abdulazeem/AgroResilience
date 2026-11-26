from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------- GeoJSON ----------

class GeoJSONPolygon(BaseModel):
    """A GeoJSON Polygon: [[[lng, lat], ... , [lng, lat]]] — ring must be closed."""

    type: str = "Polygon"
    coordinates: list[list[list[float]]]

    @field_validator("coordinates")
    @classmethod
    def must_be_single_closed_ring(cls, v: list[list[list[float]]]) -> list[list[list[float]]]:
        if len(v) != 1:
            raise ValueError("Only single-ring polygons are supported in the MVP")
        ring = v[0]
        if len(ring) < 4:
            raise ValueError("A polygon needs at least 4 points (3 unique + closing point)")
        if ring[0] != ring[-1]:
            raise ValueError("Polygon ring is not closed: first and last points must match")
        for pt in ring:
            if len(pt) != 2:
                raise ValueError("Each coordinate must be [lng, lat]")
            lng, lat = pt
            if not (-180 <= lng <= 180 and -90 <= lat <= 90):
                raise ValueError("Coordinate out of valid lng/lat range")
        return v


class GeoJSONFeature(BaseModel):
    type: str = "Feature"
    geometry: GeoJSONPolygon
    properties: dict[str, Any] = Field(default_factory=dict)


# ---------- Enums ----------

class FarmState(str, Enum):
    abia = "Abia"
    adamawa = "Adamawa"
    akwa_ibom = "Akwa Ibom"
    anambra = "Anambra"
    bauchi = "Bauchi"
    bayelsa = "Bayelsa"
    benue = "Benue"
    borno = "Borno"
    cross_river = "Cross River"
    delta = "Delta"
    ebonyi = "Ebonyi"
    edo = "Edo"
    ekiti = "Ekiti"
    enugu = "Enugu"
    fct = "FCT"
    gombe = "Gombe"
    imo = "Imo"
    jigawa = "Jigawa"
    kaduna = "Kaduna"
    kano = "Kano"
    katsina = "Katsina"
    kebbi = "Kebbi"
    kogi = "Kogi"
    kwara = "Kwara"
    lagos = "Lagos"
    nasarawa = "Nasarawa"
    niger = "Niger"
    ogun = "Ogun"
    ondo = "Ondo"
    osun = "Osun"
    oyo = "Oyo"
    plateau = "Plateau"
    rivers = "Rivers"
    sokoto = "Sokoto"
    taraba = "Taraba"
    yobe = "Yobe"
    zamfara = "Zamfara"


class WaterSource(str, Enum):
    rain_only = "RAIN ONLY"
    borehole = "BOREHOLE"
    irrigation = "IRRIGATION"


class Equipment(str, Enum):
    hand_tools = "Hand tools"
    tractor = "Tractor"


class MarketAccess(str, Enum):
    local_market = "Local market"
    regional_market = "Regional market"


# ---------- Farm documents ----------

class FarmCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    state: FarmState
    boundary: GeoJSONFeature
    current_rotation: list[str] | None = Field(default=None, max_length=6)


class FarmUpdate(BaseModel):
    """PUT /farms/{id}: send only the fields you want to change."""
    name: str | None = Field(default=None, min_length=1, max_length=120)
    state: FarmState | None = None
    boundary: GeoJSONFeature | None = None
    current_rotation: list[str] | None = Field(default=None, max_length=6)


class LatestAnalysis(BaseModel):
    """Most recent analysis run for a farm (shown on the dashboard farm list)."""
    run_id: str
    status: str
    requested_at: datetime
    completed_at: datetime | None = None


class Farm(BaseModel):
    id: str
    owner_id: str
    name: str
    state: FarmState
    boundary: GeoJSONFeature
    area_ha: float
    current_rotation: list[str] | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    latest_analysis: LatestAnalysis | None = None
    access: str = "owner"  # "owner" or "agronomist" (shared with you, read-only)


class SharedFarm(Farm):
    """A farm shared with the logged-in agronomist."""
    owner_name: str | None = None
    shared_at: datetime | None = None


# ---------- Sharing ----------

class ShareCreate(BaseModel):
    identifier: str = Field(min_length=3, max_length=254)  # agronomist's email or phone


class FarmShare(BaseModel):
    id: str
    farm_id: str
    agronomist_id: str
    agronomist_name: str | None = None
    agronomist_email: str | None = None
    agronomist_phone: str | None = None
    created_at: datetime
