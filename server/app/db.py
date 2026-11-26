from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.config import settings

_client: AsyncIOMotorClient | None = None


async def connect_db() -> None:
    """Create the Motor client and ensure indexes. Called from app lifespan."""
    global _client
    # tz_aware=True: every datetime read back from Mongo is timezone-aware UTC,
    # so the API always serialises times the same way (trailing "Z").
    _client = AsyncIOMotorClient(settings.MONGO_URL, tz_aware=True)
    db = _client[settings.DB_NAME]

    # 2dsphere index on farm boundary for location queries (PRD requirement)
    await db.farms.create_index([("boundary.geometry", "2dsphere")])
    # Helpful secondary indexes
    await db.farms.create_index("owner_id")
    await db.analysis_runs.create_index([("farm_id", 1), ("requested_at", -1)])
    await db.sensor_readings.create_index([("farm_id", 1), ("recorded_at", -1)])
    await db.scenarios.create_index([("farm_id", 1), ("created_at", -1)])
    # Sharing: one share per (farm, agronomist); fast "shared with me" lookups
    await db.farm_shares.create_index([("farm_id", 1), ("agronomist_id", 1)], unique=True)
    await db.farm_shares.create_index("agronomist_id")


async def close_db() -> None:
    global _client
    if _client:
        _client.close()
        _client = None


def get_db() -> AsyncIOMotorDatabase:
    if _client is None:
        raise RuntimeError("Database not connected. Did the app lifespan run?")
    return _client[settings.DB_NAME]
