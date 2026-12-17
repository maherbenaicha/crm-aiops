"""Schémas Pydantic : ce qui entre dans l'API et ce qui en sort."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from models import IncidentStatus, ServiceStatus, Severity, TicketStatus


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
