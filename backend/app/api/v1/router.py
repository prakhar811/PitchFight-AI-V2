"""API v1 router. Assembles the route modules."""

from fastapi import APIRouter

from app.api.v1.routes import auth, health, judge_personas, pitches, scores, simulations

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(pitches.router, prefix="/pitches", tags=["pitches"])
api_router.include_router(simulations.router, prefix="/simulations", tags=["simulations"])
api_router.include_router(scores.router, prefix="/scores", tags=["scores"])
api_router.include_router(
    judge_personas.router, prefix="/judge-personas", tags=["judge-personas"]
)
