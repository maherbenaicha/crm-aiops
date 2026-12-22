"""Validation humaine des actions proposées par l'IA (phase 9).

Cycle : l'orchestrateur PROPOSE (après diagnostic) -> un admin APPROUVE ou REJETTE
-> si approuvée : un ticket est créé et l'action part sur Kafka (aiops.actions)
-> le Maintenance Agent l'exécute et renvoie le RÉSULTAT -> le ticket est clôturé.
Ainsi chaque action automatique compte dans les KPI (Change Failure Rate).
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

import events
from db import get_db
from models import ActionProposal, Admin, IncidentStatus, ProposalStatus, Ticket, TicketStatus
from routers.incidents import get_incident_or_404
from schemas import ProposalCreate, ProposalDecision, ProposalOut, ProposalResult, ProposalVerification

router = APIRouter(tags=["Validation humaine (IA)"])

ACTION_LABELS = {
    "restart": "Redémarrer le service",
    "scale": "Augmenter le nombre de réplicas",
    "rollback": "Revenir à la version précédente",
    "none": "Aucune action automatique (traitement manuel)",
}


def get_proposal_or_404(db: Session, proposal_id: int) -> ActionProposal:
    proposal = db.get(ActionProposal, proposal_id)
    if proposal is None:
        raise HTTPException(404, "Proposition introuvable")
    return proposal


def _admin_or_404(db: Session, admin_id: int) -> Admin:
    admin = db.get(Admin, admin_id)
    if admin is None:
        raise HTTPException(404, "Administrateur introuvable")
    return admin


@router.post("/incidents/{incident_id}/proposals", response_model=ProposalOut, status_code=201)
def create_proposal(incident_id: int, data: ProposalCreate, db: Session = Depends(get_db)):
    incident = get_incident_or_404(db, incident_id)
    if incident.status == IncidentStatus.RESOLVED:
        raise HTTPException(409, "Incident déjà résolu")
    if any(p.status == ProposalStatus.APPROVED for p in incident.proposals):
        raise HTTPException(409, "Une action est déjà en cours d'exécution pour cet incident")
    for old in incident.proposals:  # la situation a évolué : le diagnostic le plus récent l'emporte
        if old.status == ProposalStatus.PENDING:
            old.status = ProposalStatus.REJECTED
            old.comment = "Remplacée par un diagnostic plus récent"
    proposal = ActionProposal(incident=incident, **data.model_dump())
    db.add(proposal)
    db.commit()
    db.refresh(proposal)
    events.publish(events.TOPIC_ACTIONS, incident.service.name, "action.proposed",
                   proposal_id=proposal.id, incident_id=incident.id, action=proposal.action)
    return proposal


@router.get("/proposals", response_model=list[ProposalOut])
def list_proposals(status: ProposalStatus | None = None, db: Session = Depends(get_db)):
    stmt = select(ActionProposal).order_by(ActionProposal.id.desc())
    if status:
        stmt = stmt.where(ActionProposal.status == status)
    return db.scalars(stmt).all()


@router.get("/proposals/{proposal_id}", response_model=ProposalOut)
def get_proposal(proposal_id: int, db: Session = Depends(get_db)):
    return get_proposal_or_404(db, proposal_id)


@router.post("/proposals/{proposal_id}/approve", response_model=ProposalOut)
def approve(proposal_id: int, data: ProposalDecision, db: Session = Depends(get_db)):
    proposal = get_proposal_or_404(db, proposal_id)
    if proposal.status != ProposalStatus.PENDING:
        raise HTTPException(409, f"Proposition {proposal.status.value} : décision déjà prise")
    admin = _admin_or_404(db, data.admin_id)
    now = datetime.now(timezone.utc)
    incident = proposal.incident
    # Un ticket trace l'intervention, au nom de l'admin qui a validé
    label = ACTION_LABELS[proposal.action]
    if proposal.action == "scale":
        label += f" ({proposal.replicas or 3} réplicas)"
    ticket = Ticket(incident=incident, admin=admin, action=f"[IA] {proposal.action} : {label}",
                    status=TicketStatus.IN_PROGRESS if proposal.action != "none" else TicketStatus.ASSIGNED,
                    assigned_at=now)
    db.add(ticket)
    db.flush()
    proposal.status, proposal.decided_by, proposal.decided_at = ProposalStatus.APPROVED, admin, now
    proposal.comment, proposal.ticket_id = data.comment, ticket.id
    if incident.status == IncidentStatus.OPEN:
        incident.status = IncidentStatus.INVESTIGATING
    db.commit()
    db.refresh(proposal)
    if proposal.action != "none":  # "none" = l'admin traite à la main via le ticket
        events.publish(events.TOPIC_ACTIONS, incident.service.name, "action.approved",
                       proposal_id=proposal.id, incident_id=incident.id, ticket_id=ticket.id,
                       action=proposal.action, replicas=proposal.replicas, approved_by=admin.name)
    return proposal


@router.post("/proposals/{proposal_id}/reject", response_model=ProposalOut)
def reject(proposal_id: int, data: ProposalDecision, db: Session = Depends(get_db)):
    proposal = get_proposal_or_404(db, proposal_id)
    if proposal.status != ProposalStatus.PENDING:
        raise HTTPException(409, f"Proposition {proposal.status.value} : décision déjà prise")
    proposal.status = ProposalStatus.REJECTED
    proposal.decided_by = _admin_or_404(db, data.admin_id)
    proposal.decided_at = datetime.now(timezone.utc)
    proposal.comment = data.comment
    db.commit()
    db.refresh(proposal)
    events.publish(events.TOPIC_ACTIONS, proposal.incident.service.name, "action.rejected",
                   proposal_id=proposal.id, incident_id=proposal.incident_id)
    return proposal


@router.post("/proposals/{proposal_id}/result", response_model=ProposalOut)
def record_result(proposal_id: int, data: ProposalResult, db: Session = Depends(get_db)):
    """Appelé par le Maintenance Agent après exécution."""
    proposal = get_proposal_or_404(db, proposal_id)
    if proposal.status != ProposalStatus.APPROVED:
        raise HTTPException(409, f"Proposition {proposal.status.value} : pas en cours d'exécution")
    now = datetime.now(timezone.utc)
    proposal.status = ProposalStatus.EXECUTED if data.success else ProposalStatus.FAILED
    proposal.result, proposal.executed_at = data.output, now
    if proposal.ticket and proposal.ticket.status != TicketStatus.DONE:
        proposal.ticket.status, proposal.ticket.closed_at = TicketStatus.DONE, now
        proposal.ticket.success, proposal.ticket.result = data.success, data.output
    db.commit()
    db.refresh(proposal)
    events.publish(events.TOPIC_ACTIONS, proposal.incident.service.name, "action.executed",
                   proposal_id=proposal.id, incident_id=proposal.incident_id, action=proposal.action,
                   success=data.success, output=data.output)
    return proposal


@router.post("/proposals/{proposal_id}/verification", response_model=ProposalOut)
def record_verification(proposal_id: int, data: ProposalVerification, db: Session = Depends(get_db)):
    """Appelé par l'orchestrateur après observation des métriques. Une action exécutée
    sans erreur mais SANS EFFET compte comme un échec dans le Change Failure Rate."""
    proposal = get_proposal_or_404(db, proposal_id)
    if proposal.status != ProposalStatus.EXECUTED:
        raise HTTPException(409, f"Proposition {proposal.status.value} : rien à vérifier")
    proposal.result = f"{proposal.result} — Vérification : {data.note}"
    if proposal.ticket is not None:
        proposal.ticket.success = data.effective
        proposal.ticket.result = proposal.result
    db.commit()
    db.refresh(proposal)
    return proposal
