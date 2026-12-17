"""Surveillance automatique : état des services + création / résolution des incidents."""
import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from db import SessionLocal
from models import Incident, IncidentStatus, Service, ServiceStatus, Severity
from monitoring import compute_severity, compute_status, describe, fetch_metrics

log = logging.getLogger("uvicorn.error")
REFRESH_INTERVAL = 15  # secondes entre deux vérifications automatiques

SEVERITY_RANK = {Severity.MINOR: 1, Severity.MAJOR: 2, Severity.CRITICAL: 3}
FAILING = (ServiceStatus.DOWN, ServiceStatus.DEGRADED)


def open_incident(db: Session, service: Service) -> Incident | None:
    return db.scalar(
        select(Incident)
        .where(Incident.service_id == service.id, Incident.status != IncidentStatus.RESOLVED)
        .order_by(Incident.detected_at.desc())
    )


def _on_failure(db: Session, service: Service, status: ServiceStatus, m: dict) -> None:
    severity = compute_severity(m)
    text = describe(service.name, status, m)
    incident = open_incident(db, service)
    if incident is None:
        db.add(Incident(service=service, severity=severity, description=text, metrics_snapshot=m))
        log.warning("[admin] INCIDENT %s ouvert sur %s : %s", severity.value, service.name, text)
    elif SEVERITY_RANK[severity] > SEVERITY_RANK[incident.severity]:
        # La situation empire (ex. DEGRADED -> DOWN) : on escalade l'incident existant
        incident.severity = severity
        incident.description += f"\nAggravation : {text}"
        log.warning("[admin] INCIDENT #%s escaladé en %s", incident.id, severity.value)


def _on_recovery(db: Session, service: Service) -> None:
    incident = open_incident(db, service)
    if incident is not None:
        incident.status = IncidentStatus.RESOLVED
        incident.resolved_at = datetime.now(timezone.utc)
        log.info("[admin] INCIDENT #%s résolu (%s de nouveau UP)", incident.id, service.name)


def refresh_statuses() -> dict[str, dict[str, float]]:
    """Interroge Prometheus, met à jour les statuts et gère les incidents."""
    metrics = fetch_metrics()
    with SessionLocal() as db:
        for service in db.scalars(select(Service)):
            m = metrics.get(service.name, {})
            new_status = compute_status(m)
            old_status = service.status
            if new_status in FAILING:
                _on_failure(db, service, new_status, m)
            elif new_status == ServiceStatus.UP and old_status in FAILING:
                _on_recovery(db, service)
            if new_status != old_status:
                log.info("[admin] %s : %s -> %s", service.name, old_status.value, new_status.value)
                service.status = new_status
        db.commit()
    return metrics


async def watch_loop():
    """Boucle de fond : vérifie l'état des services toutes les REFRESH_INTERVAL secondes."""
    while True:
        try:
            await asyncio.to_thread(refresh_statuses)
        except Exception as exc:  # Prometheus injoignable, etc. : on réessaie au tour suivant
            log.warning("[admin] vérification impossible : %s", exc)
        await asyncio.sleep(REFRESH_INTERVAL)
