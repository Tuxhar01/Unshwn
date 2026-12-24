import os
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.contracts import (
    FixPlan,
    PrivateRecomputeInput,
    PublicDemoInput,
    RecomputeResult,
)
from app.inference.service import Scenario
from app.intervention.solver import solve


def health() -> dict[str, str]:
    return {"status": "ok"}


def _configured_origins(explicit: Sequence[str] | None) -> list[str]:
    raw = (
        explicit
        if explicit is not None
        else [o.strip() for o in os.environ.get("UNSHWN_CORS_ORIGINS", "").split(",")]
    )
    origins = [origin for origin in raw if origin]
    if any(origin == "*" for origin in origins):
        raise ValueError("wildcard CORS origins are not permitted")
    return origins


def create_app(
    *,
    private: bool = False,
    as_of: date | None = None,
    cors_origins: Sequence[str] | None = None,
    provider_factory=None,
) -> FastAPI:
    api = FastAPI(title="Unshwn")
    origins = _configured_origins(cors_origins)
    if origins:
        api.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type"],
        )
    api.get("/health")(health)
    if private:
        from app.routes.investigation import build_router as build_investigation_router
        from app.routes.live_analysis import build_router
        from app.routes.redaction import router

        api.include_router(router)
        api.include_router(build_router(as_of=as_of, provider_factory=provider_factory))
        api.include_router(
            build_investigation_router(as_of=as_of, provider_factory=provider_factory)
        )
    input_type = PublicDemoInput | PrivateRecomputeInput if private else PublicDemoInput

    @api.exception_handler(RequestValidationError)
    async def invalid_request(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # FastAPI's default 422 body can echo arbitrary input, including captions.
        return JSONResponse(
            status_code=422, content={"detail": "Invalid evidence or selection"}
        )

    def scenario(payload: input_type) -> Scenario:
        today = as_of or datetime.now(UTC).date()
        try:
            if isinstance(payload, PublicDemoInput):
                return Scenario.demo(payload, as_of=today)
            return Scenario(payload, as_of=today)
        except ValueError:
            raise HTTPException(422, "Invalid evidence or selection") from None

    @api.post("/recompute")
    def recompute(source: Annotated[Scenario, Depends(scenario)]) -> RecomputeResult:
        return source.recompute()

    @api.post("/fix")
    def fix(source: Annotated[Scenario, Depends(scenario)]) -> FixPlan:
        return solve(source)

    return api


app = create_app()
