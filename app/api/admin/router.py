from fastapi import APIRouter

from app.api.admin import (
    api_keys,
    audit,
    auth,
    flags,
    health,
    models,
    training,
    users,
    vocabulary,
)

admin_router = APIRouter()
admin_router.include_router(auth.router,       prefix="/auth",         tags=["admin:auth"])
admin_router.include_router(health.router,     prefix="/health",       tags=["admin:health"])
admin_router.include_router(api_keys.router,   prefix="/config",       tags=["admin:config"])
admin_router.include_router(vocabulary.router, prefix="/vocabulary",   tags=["admin:vocab"])
admin_router.include_router(models.router,     prefix="/models",       tags=["admin:models"])
admin_router.include_router(training.router,   prefix="/training",     tags=["admin:training"])
admin_router.include_router(users.router,      prefix="/users",        tags=["admin:users"])
admin_router.include_router(audit.router,      prefix="/audit",        tags=["admin:audit"])
admin_router.include_router(flags.router,      prefix="/flags",        tags=["admin:flags"])
