from fastapi import FastAPI

from app.db import database_ok

app = FastAPI(
    title="AI Bank Assistant",
    description="Ask questions in plain English about a made-up bank's data.",
    version="0.1.0",
)


@app.get("/health", tags=["health"])
def health() -> dict:
    db = database_ok()
    return {"status": "ok" if db else "degraded", "database": db}
