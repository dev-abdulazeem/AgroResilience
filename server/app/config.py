from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    APP_NAME: str = "AgroResilience API"
    DEBUG: bool = True

    # MongoDB - REQUIRED, set it in .env (never hardcode credentials here)
    MONGO_URL: str
    DB_NAME: str = "agroresilience"

    # Auth
    JWT_SECRET: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24          # 1 day
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 30    # 30 days ("keep me signed in")

    # Farm limits (per PRD: "Area within analysis limit")
    MAX_FARM_AREA_HA: float = 50.0
    MIN_FARM_AREA_HA: float = 0.01

    # OpenRouter (AI module) - set in .env; empty means the AI endpoints return 503
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_MODEL: str = "openai/gpt-4o-mini"

    # NASA Earthdata (AppEEARS: vegetation, and later Landsat/SMAP/ECOSTRESS) - set in .env
    EARTHDATA_USERNAME: str = ""
    EARTHDATA_PASSWORD: str = ""
    APPEEARS_MAX_WAIT_SECONDS: int = 600   # give up on one AppEEARS request after 10 minutes

    # Where analysis data comes from (set DATA_MODE in .env):
    #   demo  = instant sample data, no NASA calls, every figure labelled DEMO (safe for pitches)
    #   mixed = real NASA POWER rainfall/temperature + SRTM terrain, demo vegetation
    #   live  = everything real (vegetation can take minutes to hours)
    DATA_MODE: Literal["demo", "mixed", "live"] = "demo"
    DEMO_STEP_SECONDS: float = 2.0   # demo mode only: pause so the progress screen is visible (0 = instant)

    # Analysis run execution
    #   RUN_INLINE=true  -> finish the NASA pull inside the request (use on serverless hosts,
    #                       which kill background tasks after the response is sent). AWS Lambda
    #                       and Vercel are also detected automatically.
    #   RUN_TIMEOUT_SECONDS -> hard cap per run; keep it below your host's function time limit
    RUN_INLINE: bool = False
    RUN_TIMEOUT_SECONDS: int = 120


settings = Settings()
