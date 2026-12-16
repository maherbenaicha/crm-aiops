import asyncio
import random
import threading
import time

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field

SERVICE_NAME = "customer-service"
app = FastAPI(title="Customer Service")


# ---------------------------------------------------------------------------
# Chaos : simulation de pannes pour la démo (latence, erreurs, CPU)
# ---------------------------------------------------------------------------
chaos = {"latency": 0.0, "error_rate": 0.0}
CHAOS_EXEMPT = ("/chaos", "/docs", "/openapi.json")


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
# Métier : clients
# ---------------------------------------------------------------------------
class Customer(BaseModel):
    name: str = Field(min_length=1)
    email: EmailStr
    phone: str | None = None


customers: dict[int, dict] = {}
next_id = 1


@app.get("/health")
def health():
    return {"status": "UP", "service": SERVICE_NAME}


@app.post("/customers", status_code=201)
def create_customer(c: Customer):
    global next_id
    customer = {"id": next_id, **c.model_dump()}
    customers[next_id] = customer
    next_id += 1
    return customer


@app.get("/customers")
def list_customers():
    return list(customers.values())


@app.get("/customers/{customer_id}")
def get_customer(customer_id: int):
    if customer_id not in customers:
        raise HTTPException(status_code=404, detail="Client introuvable")
    return customers[customer_id]
