from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db import close_db, connect_db
from app.routers import (
    ai,
    analysis,
    api_json,
    auth,
    farms,
    meta,
    priorities,
    reports,
    rotation,
    runs,
    sensors,
    shares,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_db()
    yield
    await close_db()


app = FastAPI(
    title=settings.APP_NAME,
    debug=settings.DEBUG,
    lifespan=lifespan,
)

# React dev server (Vite default :5173) + typical preview ports
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(meta.router)
app.include_router(api_json.router)
app.include_router(auth.router)
app.include_router(farms.router)
app.include_router(shares.router)
app.include_router(priorities.router)
app.include_router(sensors.router)
app.include_router(analysis.router)
app.include_router(runs.router)
app.include_router(rotation.router)
app.include_router(reports.router)
app.include_router(ai.router)


@app.get("/health")
async def health():
    return {"status": "ok", "app": settings.APP_NAME}
