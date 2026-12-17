import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from db import Base, engine
from routers import incidents, kpis, services, tickets
from watcher import watch_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    task = asyncio.create_task(watch_loop())
    yield
    task.cancel()


app = FastAPI(
    title="Admin Service",
    description="Plateforme d'administration et de maintenance du CRM",
    lifespan=lifespan,
)

app.include_router(services.router)
app.include_router(incidents.router)
app.include_router(tickets.router)
app.include_router(kpis.router)


@app.get("/health", tags=["Santé"])
def health():
    return {"status": "UP", "service": "admin-service"}
