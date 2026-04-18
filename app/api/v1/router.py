from fastapi import APIRouter

from app.api.v1 import audio, auth, projects, segments

api_v1_router = APIRouter()
api_v1_router.include_router(auth.router,     prefix="/auth",     tags=["auth"])
api_v1_router.include_router(projects.router, prefix="/projects", tags=["projects"])
api_v1_router.include_router(audio.router,    prefix="/audio",    tags=["audio"])
api_v1_router.include_router(segments.router, prefix="/audio",    tags=["segments"])
