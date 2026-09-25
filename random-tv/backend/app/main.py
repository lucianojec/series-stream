from fastapi import FastAPI

from app.api.routes import admin, auth, channel, health

app = FastAPI(
    title="random-tv",
    description="Linear TV channel for a personal local video library.",
    version="0.1.0",
)

app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(channel.router, prefix="/api")
app.include_router(admin.router, prefix="/api")
