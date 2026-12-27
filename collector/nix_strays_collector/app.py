"""HTTP API and page. No login: who gets here is the reverse proxy's job."""

from __future__ import annotations

from typing import Annotated

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .store import Store, Unknown

Name = Annotated[str, Field(min_length=1, max_length=200)]
Count = Annotated[int, Field(ge=0, le=10**9)]


class Usage(BaseModel):
    day: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    kind: Name
    package: Name
    actor: Name
    requests: Count
    uses: Count


class Push(BaseModel):
    host: Name
    configured: Annotated[list[Name], Field(max_length=20_000)]
    names: dict[Name, list[Name]]
    usage: Annotated[list[Usage], Field(max_length=200_000)]


class Decision(BaseModel):
    place: Name | None  # null: never add it


def create_app(store: Store, static_dir: str | None = None) -> FastAPI:
    app = FastAPI(title="nix-strays")

    @app.middleware("http")
    async def always_revalidate(request, call_next):
        # Files from the Nix store carry a 1970 date, which browsers take as
        # leave to cache them for years.
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    @app.exception_handler(Unknown)
    async def unknown(_, exc: Unknown):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.get("/api/packages")
    def packages() -> dict:
        return store.view()

    @app.post("/api/push")
    def push(body: Push) -> dict:
        store.push(body.host, body.configured, body.names, [u.model_dump() for u in body.usage])
        return {"rows": len(body.usage)}

    @app.put("/api/decisions/{package}")
    def decide(package: str, body: Decision) -> dict:
        store.decide(package, body.place)
        return {"package": package, "place": body.place}

    @app.delete("/api/decisions/{package}")
    def undecide(package: str) -> dict:
        store.undecide(package)
        return {"package": package}

    if static_dir:
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    return app
