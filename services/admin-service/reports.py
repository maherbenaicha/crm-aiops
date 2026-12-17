"""Construction des rapports d'intervention (fonctionnalité 8)."""
from datetime import datetime, timezone

from models import Incident

KPI_LABELS = {
    "up": ("Joignable (up)", lambda v: "oui" if v == 1 else "NON"),
    "error_rate": ("Taux d'erreur", lambda v: f"{v:.1%}"),
    "latency_p95": ("Latence p95", lambda v: f"{v:.2f} s"),
    "cpu_percent": ("CPU", lambda v: f"{v:.1f} %"),
    "memory_mb": ("Mémoire", lambda v: f"{v:.0f} Mo"),
}


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h} h {m:02d} min {s:02d} s" if h else f"{m} min {s:02d} s"


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def build_report(incident: Incident) -> dict:
    end = incident.resolved_at or datetime.now(timezone.utc)
    duration = (end - incident.detected_at).total_seconds()
    return {
        "incident_id": incident.id,
        "service": incident.service.name,
        "severity": incident.severity.value,
        "status": incident.status.value,
        "description": incident.description,
        "detected_at": _iso(incident.detected_at),
        "resolved_at": _iso(incident.resolved_at),
        "time_to_repair_seconds": round(duration) if incident.resolved_at else None,
        "ongoing_for_seconds": None if incident.resolved_at else round(duration),
        "metrics_at_detection": incident.metrics_snapshot or {},
        "interventions": [
            {
                "ticket_id": t.id,
                "action": t.action,
                "admin": t.admin.name if t.admin else None,
                "status": t.status.value,
                "success": t.success,
                "result": t.result,
                "created_at": _iso(t.created_at),
                "assigned_at": _iso(t.assigned_at),
                "closed_at": _iso(t.closed_at),
            }
            for t in sorted(incident.tickets, key=lambda t: t.id)
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def report_to_markdown(r: dict) -> str:
    lines = [
        f"# Rapport d'intervention — Incident #{r['incident_id']}",
        "",
        f"- **Service** : {r['service']}",
        f"- **Sévérité** : {r['severity']}",
        f"- **Statut** : {r['status']}",
        f"- **Détecté le** : {r['detected_at']}",
        f"- **Résolu le** : {r['resolved_at'] or 'non résolu'}",
    ]
    if r["time_to_repair_seconds"] is not None:
        lines.append(f"- **Temps de réparation** : {format_duration(r['time_to_repair_seconds'])}")
    else:
        lines.append(f"- **En cours depuis** : {format_duration(r['ongoing_for_seconds'])}")

    lines += ["", "## Constat", "", r["description"], ""]

    if r["metrics_at_detection"]:
        lines += ["## Métriques au moment de la détection", "", "| KPI | Valeur |", "|---|---|"]
        for key, (label, fmt) in KPI_LABELS.items():
            if key in r["metrics_at_detection"]:
                lines.append(f"| {label} | {fmt(r['metrics_at_detection'][key])} |")
        lines.append("")

    lines += ["## Interventions", ""]
    if not r["interventions"]:
        lines.append("Aucune intervention enregistrée.")
    for t in r["interventions"]:
        verdict = {True: "✅ succès", False: "❌ échec", None: "en cours"}[t["success"]]
        lines += [
            f"### Ticket #{t['ticket_id']} — {t['status']} ({verdict})",
            "",
            f"- **Action** : {t['action']}",
            f"- **Administrateur** : {t['admin'] or 'non affecté'}",
            f"- **Créé** : {t['created_at']} · **Affecté** : {t['assigned_at'] or '—'}"
            f" · **Clôturé** : {t['closed_at'] or '—'}",
            f"- **Résultat** : {t['result'] or '—'}",
            "",
        ]
    lines.append(f"_Rapport généré automatiquement le {r['generated_at']}_")
    return "\n".join(lines)
