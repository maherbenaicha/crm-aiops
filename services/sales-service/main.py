import asyncio
import random
import threading
import time
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.routing import Match
from pydantic import BaseModel, Field

SERVICE_NAME = "sales-service"
app = FastAPI(title="Sales Service")


# ---------------------------------------------------------------------------
# Chaos : simulation de pannes pour la démo (latence, erreurs, CPU)
# ---------------------------------------------------------------------------
chaos = {"latency": 0.0, "error_rate": 0.0}
CHAOS_EXEMPT = ("/chaos", "/metrics", "/docs", "/openapi.json")


@app.middleware("http")
async def chaos_middleware(request: Request, call_next):
    if request.url.path.startswith(CHAOS_EXEMPT):
        return await call_next(request)
    if chaos["latency"] > 0:
        await asyncio.sleep(chaos["latency"])
    if random.random() < chaos["error_rate"]:
        return JSONResponse(status_code=500, content={"detail": "Erreur simulée (chaos)"})
    return await call_next(request)


def _burn_cpu(seconds: float):
    end = time.time() + seconds
    while time.time() < end:
        pass


@app.post("/chaos/latency")
def chaos_latency(seconds: float = Query(ge=0, le=30)):
    chaos["latency"] = seconds
    return {"service": SERVICE_NAME, "chaos": chaos}


@app.post("/chaos/errors")
def chaos_errors(rate: float = Query(ge=0, le=1)):
    chaos["error_rate"] = rate
    return {"service": SERVICE_NAME, "chaos": chaos}


@app.post("/chaos/cpu")
def chaos_cpu(seconds: float = Query(gt=0, le=600)):
    threading.Thread(target=_burn_cpu, args=(seconds,), daemon=True).start()
    return {"service": SERVICE_NAME, "cpu_burn_seconds": seconds}


@app.post("/chaos/reset")
def chaos_reset():
    chaos.update(latency=0.0, error_rate=0.0)
    return {"service": SERVICE_NAME, "chaos": chaos}


# ---------------------------------------------------------------------------
# Métriques Prometheus (exposées sur /metrics)
# Déclaré APRÈS le chaos : ce middleware enveloppe donc le chaos et mesure
# aussi la latence et les erreurs simulées.
# ---------------------------------------------------------------------------
REQUESTS = Counter(
    "http_requests_total", "Nombre de requêtes HTTP",
    ["service", "method", "path", "status"],
)
LATENCY = Histogram(
    "http_request_duration_seconds", "Durée des requêtes HTTP (secondes)",
    ["service", "method", "path"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 10),
)


def _route_template(request: Request) -> str:
    # "/customers/{customer_id}" plutôt que "/customers/42" : évite une série par id
    for route in app.routes:
        match, _ = route.matches(request.scope)
        if match == Match.FULL:
            return route.path
    return "unknown"


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    if request.url.path == "/metrics":
        return await call_next(request)
    path = _route_template(request)
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        LATENCY.labels(SERVICE_NAME, request.method, path).observe(time.perf_counter() - start)
        REQUESTS.labels(SERVICE_NAME, request.method, path, str(status)).inc()


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ---------------------------------------------------------------------------
# Métier : opportunités de vente
# ---------------------------------------------------------------------------
class Opportunity(BaseModel):
    customer_id: int
    title: str = Field(min_length=1)
    amount: float = Field(gt=0)
    status: Literal["open", "won", "lost"] = "open"


opportunities: dict[int, dict] = {}
next_id = 1


@app.get("/health")
def health():
    return {"status": "UP", "service": SERVICE_NAME}


@app.post("/opportunities", status_code=201)
def create_opportunity(o: Opportunity):
    global next_id
    opportunity = {"id": next_id, **o.model_dump()}
    opportunities[next_id] = opportunity
    next_id += 1
    return opportunity


@app.get("/opportunities")
def list_opportunities():
    return list(opportunities.values())


@app.get("/opportunities/{opportunity_id}")
def get_opportunity(opportunity_id: int):
    if opportunity_id not in opportunities:
        raise HTTPException(status_code=404, detail="Opportunité introuvable")
    return opportunities[opportunity_id]
