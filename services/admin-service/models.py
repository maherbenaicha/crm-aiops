import enum
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db import Base


class ServiceStatus(str, enum.Enum):
    UP = "UP"
    DEGRADED = "DEGRADED"
    DOWN = "DOWN"
    UNKNOWN = "UNKNOWN"


class Severity(str, enum.Enum):
    CRITICAL = "CRITICAL"
    MAJOR = "MAJOR"
    MINOR = "MINOR"


class IncidentStatus(str, enum.Enum):
    OPEN = "OPEN"
    INVESTIGATING = "INVESTIGATING"
    RESOLVED = "RESOLVED"


class TicketStatus(str, enum.Enum):
    OPEN = "OPEN"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"


class ProposalStatus(str, enum.Enum):
    PENDING = "PENDING"      # proposée par l'IA, en attente d'un humain
    APPROVED = "APPROVED"    # validée : envoyée au Maintenance Agent
    REJECTED = "REJECTED"    # refusée par l'administrateur
    EXECUTED = "EXECUTED"    # exécutée avec succès
    FAILED = "FAILED"        # exécution en échec


class Admin(Base):
    __tablename__ = "admins"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(200), unique=True)

    tickets: Mapped[list["Ticket"]] = relationship(back_populates="admin")


class Service(Base):
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    url: Mapped[str] = mapped_column(String(255))
    status: Mapped[ServiceStatus] = mapped_column(
        Enum(ServiceStatus, native_enum=False), default=ServiceStatus.UNKNOWN
    )
    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    incidents: Mapped[list["Incident"]] = relationship(back_populates="service")


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    severity: Mapped[Severity] = mapped_column(Enum(Severity, native_enum=False))
    status: Mapped[IncidentStatus] = mapped_column(
        Enum(IncidentStatus, native_enum=False), default=IncidentStatus.OPEN
    )
    description: Mapped[str] = mapped_column(Text)
    # Valeurs des KPI au moment de la détection (pour les rapports et le diagnostic IA)
    metrics_snapshot: Mapped[dict | None] = mapped_column(JSON)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    service: Mapped["Service"] = relationship(back_populates="incidents")
    tickets: Mapped[list["Ticket"]] = relationship(back_populates="incident")
    proposals: Mapped[list["ActionProposal"]] = relationship(back_populates="incident")


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"))
    admin_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id"))
    status: Mapped[TicketStatus] = mapped_column(
        Enum(TicketStatus, native_enum=False), default=TicketStatus.OPEN
    )
    action: Mapped[str | None] = mapped_column(Text)
    # Résultat de l'intervention : success=False compte dans le "Change Failure Rate"
    result: Mapped[str | None] = mapped_column(Text)
    success: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    incident: Mapped["Incident"] = relationship(back_populates="tickets")
    admin: Mapped["Admin | None"] = relationship(back_populates="tickets")

class ActionProposal(Base):
    """Action de maintenance proposée par l'IA : rien n'est exécuté sans validation humaine."""
    __tablename__ = "action_proposals"

    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"))
    action: Mapped[str] = mapped_column(String(20))          # restart | scale | rollback | none
    replicas: Mapped[int | None] = mapped_column()
    diagnosis: Mapped[dict | None] = mapped_column(JSON)       # réponse complète du Diagnosis Agent
    status: Mapped[ProposalStatus] = mapped_column(
        Enum(ProposalStatus, native_enum=False), default=ProposalStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comment: Mapped[str | None] = mapped_column(Text)
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id"))
    result: Mapped[str | None] = mapped_column(Text)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    incident: Mapped["Incident"] = relationship(back_populates="proposals")
    decided_by: Mapped["Admin | None"] = relationship()
    ticket: Mapped["Ticket | None"] = relationship()
