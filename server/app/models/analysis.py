from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field, model_validator


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------- Priorities ----------

class PriorityWeights(BaseModel):
    """Farmer priorities. Weights are normalised to 100% (UI requirement)."""

    water_saving: float = Field(ge=0, le=100)
    soil_health: float = Field(ge=0, le=100)
    income: float = Field(ge=0, le=100)
    erosion_control: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def must_sum_to_100(self):
        total = self.water_saving + self.soil_health + self.income + self.erosion_control
        if abs(total - 100.0) > 0.5:
            raise ValueError(f"Weights must sum to 100%, got {total:.1f}%")
        return self


# ---------- Constraints ----------

class ConstraintWaterSource(str, Enum):
    rain_only = "RAIN ONLY"
    borehole = "BOREHOLE"
    irrigation = "IRRIGATION"


class ConstraintEquipment(str, Enum):
    hand_tools = "Hand tools"
    tractor = "Tractor"


class ConstraintMarketAccess(str, Enum):
    local_market = "Local market"
    regional_market = "Regional market"


class Constraints(BaseModel):
    water_source: ConstraintWaterSource
    equipment: list[ConstraintEquipment] = Field(min_length=1)
    market_access: ConstraintMarketAccess


# ---------- Analysis runs ----------

class RunStatus(str, Enum):
    queued = "QUEUED"        # created, NASA pull not started
    running = "RUNNING"      # NASA pull in progress
    complete = "COMPLETE"
    failed = "FAILED"
    needs_data = "NEEDS DATA"  # e.g. boundary not saved yet


class SourceStatus(str, Enum):
    """Data availability of a source (dashboard 'NASA data status' table)."""
    available = "AVAILABLE"
    episodic = "EPISODIC"    # e.g. SMAP updates periodically
    pending = "PENDING"
    unavailable = "UNAVAILABLE"


class SourceProgress(str, Enum):
    """Live progress of one source WHILE a run is executing (progress screen)."""
    queued = "QUEUED"
    running = "RUNNING"
    done = "DONE"
    failed = "FAILED"


class AnalysisRun(BaseModel):
    id: str
    farm_id: str
    status: RunStatus = RunStatus.queued
    window: str = "Jan-Dec history"
    requested_at: datetime = Field(default_factory=utcnow)
    completed_at: datetime | None = None
    error: str | None = None
    indicators: dict | None = None
    sources: dict[str, SourceStatus] = Field(default_factory=dict)
    # Per-source live progress, only for sources actually being pulled
    progress: dict[str, SourceProgress] = Field(default_factory=dict)


class AnalysisRunCreate(BaseModel):
    farm_id: str


# ---------- On-farm sensor readings (manual entry, UI "MANUAL" badge) ----------

class SensorReadingCreate(BaseModel):
    moisture_pct: float = Field(ge=0, le=100)
    recorded_at: datetime
    device_name: str = Field(min_length=1, max_length=120)


class SensorReading(BaseModel):
    id: str
    farm_id: str
    moisture_pct: float
    recorded_at: datetime
    device_name: str
    created_at: datetime = Field(default_factory=utcnow)
