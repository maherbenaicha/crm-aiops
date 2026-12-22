"""Incidents (fonctionnalité 4) et rapports d'intervention (fonctionnalité 8)."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

import events
from db import get_db
from models import Incident, IncidentStatus, Service
from reports import build_report, report_to_markdown
from schemas import IncidentCreate, IncidentOut, IncidentUpdate
from watcher import expire_pending_proposals, incident_resolved_payload, open_incident

router = APIRouter(tags=["Incidents"])

# Transitions autorisées du cycle de vie d'un incident
ALLOWED = {
    IncidentStatus.OPEN: {IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED},
    IncidentStatus.INVESTIGATING: {IncidentStatus.RESOLVED},
    IncidentStatus.RESOLVED: set(),
}


def get_incident_or_404(db: Session, incident_id: int) -> Incident:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident introuvable")
    return incident


@router.get("/incidents", response_model=list[IncidentOut])
def list_incidents(
    status: IncidentStatus | None = None,
    service: str | None = Query(default=None, description="Nom du service"),
    db: Session = Depends(get_db),
):
    stmt = select(Incident).join(Incident.service).order_by(Incident.detected_at.desc())
    if status:
        stmt = stmt.where(Incident.status == status)
    if service:
        stmt = stmt.where(Service.name == service)
    return db.scalars(stmt).all()


@router.post("/incidents", response_model=IncidentOut, status_code=201)
def create_incident(data: IncidentCreate, db: Session = Depends(get_db)):
    """Ouverture par un agent, par exemple une panne PRÉDITE par l'Anomaly Agent
    alors que le service est encore UP (maintenance prédictive)."""
    service = db.scalar(select(Service).where(Service.name == data.service))
    if service is None:
        raise HTTPException(status_code=404, detail="Service inconnu")
    if open_incident(db, service) is not None:
        raise HTTPException(status_code=409, detail="Un incident est déjà ouvert pour ce service")
    incident = Incident(service=service, severity=data.severity, description=data.description,
                        metrics_snapshot=data.metrics_snapshot)
    db.add(incident)
    db.commit()
    db.refresh(incident)
    events.publish(events.TOPIC_INCIDENTS, service.name, "incident.opened", incident_id=incident.id,
                   severity=incident.severity.value, service_status=service.status.value,
                   description=incident.description, metrics=incident.metrics_snapshot or {})
    return incident


@router.get("/incidents/{incident_id}", response_model=IncidentOut)
def get_incident(incident_id: int, db: Session = Depends(get_db)):
    return get_incident_or_404(db, incident_id)


@router.patch("/incidents/{incident_id}", response_model=IncidentOut)
def update_incident(incident_id: int, data: IncidentUpdate, db: Session = Depends(get_db)):
    incident = get_incident_or_404(db, incident_id)
    if data.status not in ALLOWED[incident.status]:
        raise HTTPException(
            status_code=409,
            detail=f"Transition interdite : {incident.status.value} -> {data.status.value}",
        )
    incident.status = data.status
    if data.status == IncidentStatus.RESOLVED:
        incident.resolved_at = datetime.now(timezone.utc)
        expire_pending_proposals(incident)
    db.commit()
    db.refresh(incident)
    if incident.status == IncidentStatus.RESOLVED:
        payload = incident_resolved_payload(incident, resolved_by="manual")
        events.publish(events.TOPIC_INCIDENTS, incident.service.name, "incident.resolved", **payload)
    else:
        events.publish(events.TOPIC_INCIDENTS, incident.service.name, "incident.investigating",
                       incident_id=incident.id, severity=incident.severity.value)
    return incident


@router.get("/incidents/{incident_id}/report")
def incident_report(
    incident_id: int,
    format: Literal["json", "markdown"] = "json",
    db: Session = Depends(get_db),
):
    report = build_report(get_incident_or_404(db, incident_id))
    if format == "markdown":
        return PlainTextResponse(report_to_markdown(report), media_type="text/markdown")
    return report
