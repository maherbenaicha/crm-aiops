import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

import events
from db import Base, engine
from routers import incidents, kpis, proposals, services, tickets
from watcher import watch_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    task = asyncio.create_task(watch_loop())
    yield
    task.cancel()
    events.flush()  # envoie les derniers événements avant l'arrêt


app = FastAPI(
    title="Admin Service",
    description="Plateforme d'administration et de maintenance du CRM",
    lifespan=lifespan,
)

app.include_router(services.router)
app.include_router(incidents.router)
app.include_router(tickets.router)
app.include_router(proposals.router)
app.include_router(kpis.router)


@app.get("/health", tags=["Santé"])
def health():
    return {"status": "UP", "service": "admin-service"}


@app.get("/ui", include_in_schema=False)
def ui():
    """Console web de validation humaine des actions proposées par l'IA."""
    return FileResponse(Path(__file__).parent / "static" / "ui.html")
