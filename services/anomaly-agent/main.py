"""Anomaly Agent (phase 6) : analyse les métriques toutes les 15 s et publie
les anomalies et les pannes prédites dans Kafka (topic aiops.anomalies)."""
import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from dataclasses import asdict

from confluent_kafka import Producer
from fastapi import FastAPI, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest

from detector import analyse, fetch_history

log = logging.getLogger("uvicorn.error")
INTERVAL = 15
COOLDOWN = 120  # pas plus d'une alerte du même type par service toutes les 2 minutes
TOPIC = "aiops.anomalies"
KAFKA = os.getenv("KAFKA_BOOTSTRAP_SERVERS")

producer = Producer({"bootstrap.servers": KAFKA, "client.id": "anomaly-agent"}) if KAFKA else None
latest: dict[str, dict] = {}
last_alert: dict[tuple[str, str], float] = {}

# Exposées à Prometheus => visibles dans Grafana
SCORE = Gauge("aiops_anomaly_score", "Score d'anomalie Isolation Forest (0.5 normal, 1 anormal)", ["service"])
IMMINENT = Gauge("aiops_failure_eta_seconds", "Délai estimé avant franchissement d'un seuil (-1 = aucun)", ["service"])


def publish(kind: str, verdict: dict) -> None:
    if producer is None:
        return
    event = {"type": kind, "source": "anomaly-agent", **verdict}
    producer.produce(TOPIC, key=verdict["service"].encode(), value=json.dumps(event).encode())
    producer.poll(0)
    log.warning("[anomaly] %s sur %s (score %.2f)", kind, verdict["service"], verdict["anomaly_score"])


def tick() -> None:
    for service, data in fetch_history().items():
        v = asdict(analyse(service, data))
        latest[service] = v
        SCORE.labels(service).set(v["anomaly_score"])
        IMMINENT.labels(service).set(v["prediction"]["eta_seconds"] if v["prediction"] else -1)
        # Une prédiction de panne prime sur une simple anomalie
        # Isolation Forest signale par construction ~5 % des points normaux (contamination) :
        # on n'alerte que si au moins une métrique s'écarte fortement (|z| >= 3) de l'habitude.
        anomaly = v["status"] == "ANOMALY" and bool(v["contributors"])
        kind = "failure.predicted" if v["prediction"] else "anomaly.detected" if anomaly else None
        if kind and time.time() - last_alert.get((service, kind), 0) > COOLDOWN:
            last_alert[(service, kind)] = time.time()
            publish(kind, v)


async def loop():
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception as exc:
            log.warning("[anomaly] analyse impossible : %s", exc)
        await asyncio.sleep(INTERVAL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(loop())
    yield
    task.cancel()
    if producer:
        producer.flush(5)


app = FastAPI(title="Anomaly Agent", description="Isolation Forest + prédiction de panne", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "UP", "service": "anomaly-agent"}


@app.get("/anomalies")
def all_verdicts():
    return list(latest.values())


@app.get("/anomalies/{service}")
def verdict(service: str):
    if service not in latest:
        raise HTTPException(404, "Service inconnu ou pas encore analysé")
    return latest[service]


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
