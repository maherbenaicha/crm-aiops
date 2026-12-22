"""Diagnosis Agent (phase 7) : RAG (Qdrant) + LLM (Claude) -> cause + action recommandée."""
import logging
import os
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

import rag
from llm import Diagnosis, diagnose_with_llm, diagnose_with_rules, llm_available

log = logging.getLogger("uvicorn.error")
ADMIN_URL = os.getenv("ADMIN_SERVICE_URL", "http://admin-service:8010")
ANOMALY_URL = os.getenv("ANOMALY_AGENT_URL", "http://anomaly-agent:8020")


@asynccontextmanager
async def lifespan(app: FastAPI):
    for attempt in range(30):  # Qdrant peut démarrer après nous
        try:
            n = rag.index_runbooks()
            log.info("[diagnosis] %s runbooks indexés dans Qdrant", n)
            break
        except Exception as exc:
            log.warning("[diagnosis] Qdrant pas prêt (%s), nouvel essai...", exc)
            time.sleep(2)
    yield


app = FastAPI(title="Diagnosis Agent", description="RAG + LLM : cause probable et action recommandée", lifespan=lifespan)


class DiagnoseRequest(BaseModel):
    incident_id: int


class DiagnosisOut(Diagnosis):
    incident_id: int
    service: str
    mode: str                      # "llm" ou "rules"
    runbooks: list[dict]
    similar_incidents: list[dict]


def _get(url: str) -> dict | None:
    try:
        r = httpx.get(url, timeout=5)
        return r.json() if r.status_code == 200 else None
    except httpx.HTTPError:
        return None


@app.get("/health")
def health():
    return {"status": "UP", "service": "diagnosis-agent", "llm": llm_available()}


@app.post("/diagnose", response_model=DiagnosisOut)
def diagnose(req: DiagnoseRequest):
    incident = _get(f"{ADMIN_URL}/incidents/{req.incident_id}")
    if incident is None:
        raise HTTPException(404, "Incident introuvable dans l'Admin Service")
    service = incident["service"]["name"]
    anomaly = _get(f"{ANOMALY_URL}/anomalies/{service}")
    query = f"{incident['description']} métriques : {incident.get('metrics_snapshot')}"
    # Actions déjà exécutées sur CET incident sans le résoudre : à ne pas reproposer
    tried = sorted({p["action"] for p in (_get(f"{ADMIN_URL}/proposals") or [])
                    if p["incident_id"] == req.incident_id and p["status"] in ("EXECUTED", "FAILED")})

    # 1. RETRIEVAL : les documents les plus proches sémantiquement
    runbooks = rag.search(rag.RUNBOOKS, query, limit=3)
    similar = rag.search(rag.INCIDENTS, query, limit=3, exclude_id=req.incident_id)
    # 2. GENERATION : le LLM raisonne sur ce contexte (ou les règles en secours)
    result = diagnose_with_llm(incident, anomaly, runbooks, similar, tried)
    mode = "llm"
    if result is None:
        result, mode = diagnose_with_rules(incident, anomaly, runbooks, similar, tried), "rules"
    log.info("[diagnosis] incident #%s (%s) -> %s [%s] (déjà tenté : %s)", req.incident_id, service,
             result.recommended_action, mode, tried or "rien")
    return DiagnosisOut(**result.model_dump(), incident_id=req.incident_id, service=service, mode=mode,
                        runbooks=[{k: r[k] for k in ("id", "title", "action", "score")} for r in runbooks],
                        similar_incidents=similar)


@app.post("/learn")
def learn(req: DiagnoseRequest):
    """Mémorise un incident résolu (appelé par l'orchestrateur)."""
    report = _get(f"{ADMIN_URL}/incidents/{req.incident_id}/report")
    if report is None:
        raise HTTPException(404, "Rapport introuvable")
    actions = [{"action": t["action"], "success": t["success"]} for t in report.get("interventions", [])
               if t.get("success") is not None]
    text = (f"{report['description']} métriques : {report.get('metrics_at_detection')} "
            f"actions : {actions}")
    rag.index_incident(req.incident_id, text, {"incident_id": req.incident_id,
                                                "service": report["service"], "actions": actions})
    return {"indexed": req.incident_id, "actions": actions}


@app.get("/knowledge/search")
def search(q: str, collection: str = rag.RUNBOOKS, limit: int = 3):
    return rag.search(collection, q, limit)
