"""FastAPI app entrypoint."""

from __future__ import annotations

from fastapi import FastAPI

from app.routes import router


app = FastAPI(title="ISP Turn-up Wizard")
app.include_router(router)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}
