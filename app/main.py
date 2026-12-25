from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import router
from app.db import database_ok
from app.auth import ensure_demo_users
from app.store import create_tables

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_tables()
    ensure_demo_users()
    yield


app = FastAPI(
    title="AI Store Analyst",
    description="Ask questions in plain English about a made-up online store's data.",
    version="0.1.0",
    lifespan=lifespan,
)
app.include_router(router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/admin", include_in_schema=False)
def admin_page() -> FileResponse:
    return FileResponse(STATIC / "admin.html")


@app.get("/health", tags=["health"])
def health() -> dict:
    db = database_ok()
    return {"status": "ok" if db else "degraded", "database": db}
