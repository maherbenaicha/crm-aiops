"""Administrateurs et tickets de maintenance (fonctionnalités 5 et 6)."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from db import get_db
from models import Admin, IncidentStatus, Ticket, TicketStatus
from routers.incidents import get_incident_or_404
from schemas import AdminCreate, AdminOut, TicketAssign, TicketClose, TicketCreate, TicketOut

router = APIRouter(tags=["Administrateurs & tickets"])

ACTIVE = (TicketStatus.OPEN, TicketStatus.ASSIGNED, TicketStatus.IN_PROGRESS)


# --- Administrateurs --------------------------------------------------------
@router.post("/admins", response_model=AdminOut, status_code=201)
def create_admin(data: AdminCreate, db: Session = Depends(get_db)):
    if db.scalar(select(Admin).where(Admin.email == data.email)):
        raise HTTPException(status_code=409, detail="Email déjà utilisé")
    admin = Admin(**data.model_dump())
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin


@router.get("/admins", response_model=list[AdminOut])
def list_admins(db: Session = Depends(get_db)):
    return db.scalars(select(Admin).order_by(Admin.id)).all()


# --- Tickets ----------------------------------------------------------------
def get_ticket_or_404(db: Session, ticket_id: int) -> Ticket:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket introuvable")
    return ticket


def least_loaded_admin(db: Session) -> Admin | None:
    """L'administrateur qui a le moins de tickets actifs (répartition de la charge)."""
    active_count = (
        select(func.count(Ticket.id))
        .where(Ticket.admin_id == Admin.id, Ticket.status.in_(ACTIVE))
        .scalar_subquery()
    )
    return db.scalar(select(Admin).order_by(active_count, Admin.id).limit(1))


@router.post("/incidents/{incident_id}/tickets", response_model=TicketOut, status_code=201)
def create_ticket(incident_id: int, data: TicketCreate, db: Session = Depends(get_db)):
    incident = get_incident_or_404(db, incident_id)
    if incident.status == IncidentStatus.RESOLVED:
        raise HTTPException(status_code=409, detail="Incident déjà résolu")
    ticket = Ticket(incident=incident, action=data.action)
    if incident.status == IncidentStatus.OPEN:
        incident.status = IncidentStatus.INVESTIGATING  # quelqu'un s'en occupe
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket


@router.get("/tickets", response_model=list[TicketOut])
def list_tickets(
    status: TicketStatus | None = None,
    admin_id: int | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(Ticket).order_by(Ticket.id.desc())
    if status:
        stmt = stmt.where(Ticket.status == status)
    if admin_id:
        stmt = stmt.where(Ticket.admin_id == admin_id)
    return db.scalars(stmt).all()


@router.get("/tickets/{ticket_id}", response_model=TicketOut)
def get_ticket(ticket_id: int, db: Session = Depends(get_db)):
    return get_ticket_or_404(db, ticket_id)


@router.post("/tickets/{ticket_id}/assign", response_model=TicketOut)
def assign_ticket(ticket_id: int, data: TicketAssign, db: Session = Depends(get_db)):
    ticket = get_ticket_or_404(db, ticket_id)
    if ticket.status not in (TicketStatus.OPEN, TicketStatus.ASSIGNED):
        raise HTTPException(status_code=409, detail=f"Ticket {ticket.status.value} : réaffectation impossible")
    if data.admin_id is None:
        admin = least_loaded_admin(db)
        if admin is None:
            raise HTTPException(status_code=409, detail="Aucun administrateur enregistré")
    else:
        admin = db.get(Admin, data.admin_id)
        if admin is None:
            raise HTTPException(status_code=404, detail="Administrateur introuvable")
    ticket.admin = admin
    ticket.status = TicketStatus.ASSIGNED
    ticket.assigned_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(ticket)
    return ticket


@router.post("/tickets/{ticket_id}/start", response_model=TicketOut)
def start_ticket(ticket_id: int, db: Session = Depends(get_db)):
    ticket = get_ticket_or_404(db, ticket_id)
    if ticket.status != TicketStatus.ASSIGNED:
        raise HTTPException(status_code=409, detail="Le ticket doit d'abord être affecté")
    ticket.status = TicketStatus.IN_PROGRESS
    db.commit()
    db.refresh(ticket)
    return ticket


@router.post("/tickets/{ticket_id}/close", response_model=TicketOut)
def close_ticket(ticket_id: int, data: TicketClose, db: Session = Depends(get_db)):
    ticket = get_ticket_or_404(db, ticket_id)
    if ticket.status not in (TicketStatus.ASSIGNED, TicketStatus.IN_PROGRESS):
        raise HTTPException(status_code=409, detail=f"Ticket {ticket.status.value} : clôture impossible")
    ticket.status = TicketStatus.DONE
    ticket.success = data.success
    ticket.result = data.result
    ticket.closed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(ticket)
    return ticket
