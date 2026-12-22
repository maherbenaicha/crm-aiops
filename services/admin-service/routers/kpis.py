"""KPI de la section 6 du sujet : Availability, MTTR, MTTF, Response Time,
Error Rate, CPU, Memory, Change Failure Rate."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from db import get_db
from models import Incident, Service, Ticket, TicketStatus
from monitoring import fetch_metrics, query

router = APIRouter(tags=["KPI"])


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def _change_failure_rate(tickets: list[Ticket]) -> float | None:
    done = [t for t in tickets if t.status == TicketStatus.DONE and t.success is not None]
    if not done:
        return None
    return round(sum(1 for t in done if not t.success) / len(done), 4)


def service_kpis(service: Service, db: Session, start: datetime, now: datetime,
                 availability: dict, current: dict) -> dict:
    # Incidents qui touchent la fenêtre : détectés dedans, ou encore ouverts / résolus dedans
    incidents = db.scalars(
        select(Incident)
        .where(
            Incident.service_id == service.id,
            or_(Incident.detected_at >= start, Incident.resolved_at.is_(None), Incident.resolved_at >= start),
        )
        .order_by(Incident.detected_at)
    ).all()

    # MTTR : durée moyenne entre détection et résolution
    repair_times = [
        (i.resolved_at - i.detected_at).total_seconds() for i in incidents if i.resolved_at
    ]

    # MTTF : temps de bon fonctionnement / nombre de pannes, sur la fenêtre observée
    period_start = max(start, service.registered_at)
    observed = (now - period_start).total_seconds()
    downtime = sum(
        ((i.resolved_at or now) - max(i.detected_at, period_start)).total_seconds()
        for i in incidents
    )
    mttf = round((observed - downtime) / len(incidents), 1) if incidents else None

    tickets = [t for i in incidents for t in i.tickets]
    m = current.get(service.name, {})
    return {
        "service": service.name,
        "status": service.status.value,
        "availability": availability.get(service.name),
        "mttr_seconds": _mean(repair_times),
        "mttf_seconds": mttf,
        "incidents": len(incidents),
        "open_incidents": sum(1 for i in incidents if i.resolved_at is None),
        "response_time_p95_seconds": m.get("latency_p95"),
        "error_rate": m.get("error_rate"),
        "cpu_percent": m.get("cpu_percent"),
        "memory_mb": m.get("memory_mb"),
        "change_failure_rate": _change_failure_rate(tickets),
        "interventions": len(tickets),
    }


@router.get("/kpis")
def kpis(
    hours: int = Query(default=24, ge=1, le=720, description="Fenêtre d'analyse en heures"),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=hours)
    try:
        # Availability = part du temps où Prometheus a réussi à joindre le service
        availability = query(f'avg by (service) (avg_over_time(up{{job="crm"}}[{hours}h]))')
        current = fetch_metrics()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Prometheus injoignable : {exc}")

    per_service = [
        service_kpis(s, db, start, now, availability, current)
        for s in db.scalars(select(Service).order_by(Service.id))
    ]
    all_tickets = db.scalars(select(Ticket).where(Ticket.created_at >= start)).all()
    return {
        "window_hours": hours,
        "generated_at": now.isoformat(),
        "global": {
            "change_failure_rate": _change_failure_rate(all_tickets),
            "open_incidents": sum(s["open_incidents"] for s in per_service),
            "mttr_seconds": _mean([s["mttr_seconds"] for s in per_service if s["mttr_seconds"]]),
        },
        "services": per_service,
    }
