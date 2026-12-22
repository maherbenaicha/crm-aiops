"""Schémas Pydantic : ce qui entre dans l'API et ce qui en sort."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from models import IncidentStatus, ProposalStatus, ServiceStatus, Severity, TicketStatus


class ORM(BaseModel):
    """Base des schémas de sortie : lecture directe des objets SQLAlchemy."""
    model_config = ConfigDict(from_attributes=True)


# --- Services ---------------------------------------------------------------
class ServiceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(pattern=r"^https?://", max_length=255)


class ServiceOut(ORM):
    id: int
    name: str
    url: str
    status: ServiceStatus
    registered_at: datetime


class ServiceBrief(ORM):
    id: int
    name: str


class ServiceHealth(BaseModel):
    name: str
    status: ServiceStatus
    metrics: dict[str, float]


# --- Administrateurs --------------------------------------------------------
class AdminCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr


class AdminOut(ORM):
    id: int
    name: str
    email: str


class AdminBrief(ORM):
    id: int
    name: str


# --- Incidents --------------------------------------------------------------
class IncidentOut(ORM):
    id: int
    service: ServiceBrief
    severity: Severity
    status: IncidentStatus
    description: str
    metrics_snapshot: dict | None
    detected_at: datetime
    resolved_at: datetime | None


class IncidentUpdate(BaseModel):
    status: IncidentStatus


class IncidentCreate(BaseModel):
    """Incident ouvert par un agent (ex. panne PRÉDITE par l'Anomaly Agent)."""
    service: str
    severity: Severity = Severity.MINOR
    description: str = Field(min_length=1)
    metrics_snapshot: dict | None = None


# --- Tickets ----------------------------------------------------------------
class TicketCreate(BaseModel):
    action: str = Field(min_length=1, description="Intervention à réaliser")


class TicketAssign(BaseModel):
    admin_id: int | None = Field(
        default=None, description="Vide = affectation automatique à l'admin le moins chargé"
    )


class TicketClose(BaseModel):
    success: bool
    result: str = Field(min_length=1, description="Compte rendu de l'intervention")


class TicketOut(ORM):
    id: int
    incident_id: int
    admin: AdminBrief | None
    status: TicketStatus
    action: str | None
    result: str | None
    success: bool | None
    created_at: datetime
    assigned_at: datetime | None
    closed_at: datetime | None


# --- Propositions d'actions (validation humaine) ------------------------------
class ProposalCreate(BaseModel):
    action: Literal["restart", "scale", "rollback", "none"]
    replicas: int | None = Field(default=None, ge=1, le=10)
    diagnosis: dict | None = None


class ProposalDecision(BaseModel):
    admin_id: int
    comment: str | None = None


class ProposalResult(BaseModel):
    success: bool
    output: str = Field(min_length=1)


class ProposalVerification(BaseModel):
    effective: bool
    note: str = Field(min_length=1)


class ProposalOut(ORM):
    id: int
    incident_id: int
    action: str
    replicas: int | None
    diagnosis: dict | None
    status: ProposalStatus
    created_at: datetime
    decided_by: AdminBrief | None
    decided_at: datetime | None
    comment: str | None
    ticket_id: int | None
    result: str | None
    executed_at: datetime | None
