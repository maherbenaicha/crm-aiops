"""Surveillance automatique : état des services + création / résolution des incidents."""
import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

import events
from db import SessionLocal
from models import Incident, IncidentStatus, ProposalStatus, Service, ServiceStatus, Severity
from monitoring import compute_severity, compute_status, describe, fetch_metrics

log = logging.getLogger("uvicorn.error")
REFRESH_INTERVAL = 15  # secondes entre deux vérifications automatiques

SEVERITY_RANK = {Severity.MINOR: 1, Severity.MAJOR: 2, Severity.CRITICAL: 3}
FAILING = (ServiceStatus.DOWN, ServiceStatus.DEGRADED)

# Événements à publier APRÈS le commit : (topic, service, type, données)
Pending = list[tuple[str, str, str, dict]]


def open_incident(db: Session, service: Service) -> Incident | None:
    return db.scalar(
        select(Incident)
        .where(Incident.service_id == service.id, Incident.status != IncidentStatus.RESOLVED)
        .order_by(Incident.detected_at.desc())
    )


def _on_failure(db: Session, service: Service, status: ServiceStatus, m: dict, pending: Pending) -> None:
    severity = compute_severity(m)
    text = describe(service.name, status, m)
    incident = open_incident(db, service)
    if incident is None:
        incident = Incident(service=service, severity=severity, description=text, metrics_snapshot=m)
        db.add(incident)
        db.flush()  # envoie l'INSERT pour obtenir l'id, sans valider la transaction
        log.warning("[admin] INCIDENT %s ouvert sur %s : %s", severity.value, service.name, text)
        pending.append((events.TOPIC_INCIDENTS, service.name, "incident.opened", {
            "incident_id": incident.id, "severity": severity.value,
            "service_status": status.value, "description": text, "metrics": m,
        }))
    elif SEVERITY_RANK[severity] > SEVERITY_RANK[incident.severity]:
        # La situation empire (ex. DEGRADED -> DOWN) : on escalade l'incident existant
        old = incident.severity
        incident.severity = severity
        incident.description += f"\nAggravation : {text}"
        log.warning("[admin] INCIDENT #%s escaladé en %s", incident.id, severity.value)
        pending.append((events.TOPIC_INCIDENTS, service.name, "incident.escalated", {
            "incident_id": incident.id, "old_severity": old.value, "severity": severity.value,
            "service_status": status.value, "description": text, "metrics": m,
        }))


def _on_recovery(db: Session, service: Service, pending: Pending) -> None:
    incident = open_incident(db, service)
    if incident is not None:
        incident.status = IncidentStatus.RESOLVED
        incident.resolved_at = datetime.now(timezone.utc)
        expire_pending_proposals(incident)
        log.info("[admin] INCIDENT #%s résolu (%s de nouveau UP)", incident.id, service.name)
        pending.append((events.TOPIC_INCIDENTS, service.name, "incident.resolved",
                        incident_resolved_payload(incident, resolved_by="auto")))


def expire_pending_proposals(incident: Incident) -> None:
    """Le service s'est rétabli avant la décision humaine : les propositions en attente sont caduques."""
    for p in incident.proposals:
        if p.status == ProposalStatus.PENDING:
            p.status = ProposalStatus.REJECTED
            p.comment = "Obsolète : incident résolu avant validation"


def _repaired(db: Session, service: Service) -> bool:
    """Incident ouvert sur un service UP (ex. panne prédite) dont l'action IA a été exécutée."""
    incident = open_incident(db, service)
    return incident is not None and any(p.status == ProposalStatus.EXECUTED for p in incident.proposals)


def incident_resolved_payload(incident: Incident, resolved_by: str) -> dict:
    detected = incident.detected_at
    if detected.tzinfo is None:
        detected = detected.replace(tzinfo=timezone.utc)
    return {
        "incident_id": incident.id,
        "severity": incident.severity.value,
        "resolved_by": resolved_by,
        "time_to_repair_seconds": round((incident.resolved_at - detected).total_seconds(), 1),
    }


def refresh_statuses() -> dict[str, dict[str, float]]:
    """Interroge Prometheus, met à jour les statuts et gère les incidents."""
    metrics = fetch_metrics()
    pending: Pending = []
    with SessionLocal() as db:
        for service in db.scalars(select(Service)):
            m = metrics.get(service.name, {})
            new_status = compute_status(m)
            old_status = service.status
            if new_status in FAILING:
                _on_failure(db, service, new_status, m, pending)
            elif new_status == ServiceStatus.UP and (old_status in FAILING or _repaired(db, service)):
                _on_recovery(db, service, pending)
            if new_status != old_status:
                log.info("[admin] %s : %s -> %s", service.name, old_status.value, new_status.value)
                service.status = new_status
                pending.append((events.TOPIC_STATUS, service.name, "status.changed", {
                    "old_status": old_status.value, "new_status": new_status.value, "metrics": m,
                }))
        db.commit()
    # On publie seulement une fois la base à jour : Kafka n'annonce jamais
    # un incident qui n'existe pas en base.
    for topic, name, event_type, payload in pending:
        events.publish(topic, name, event_type, **payload)
    return metrics


async def watch_loop():
    """Boucle de fond : vérifie l'état des services toutes les REFRESH_INTERVAL secondes."""
    while True:
        try:
            await asyncio.to_thread(refresh_statuses)
        except Exception as exc:  # Prometheus injoignable, etc. : on réessaie au tour suivant
            log.warning("[admin] vérification impossible : %s", exc)
        await asyncio.sleep(REFRESH_INTERVAL)
