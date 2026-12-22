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
        "ai_proposals": [
            {
                "proposal_id": p.id,
                "action": p.action,
                "replicas": p.replicas,
                "status": p.status.value,
                "probable_cause": (p.diagnosis or {}).get("probable_cause"),
                "explanation": (p.diagnosis or {}).get("explanation"),
                "confidence": (p.diagnosis or {}).get("confidence"),
                "mode": (p.diagnosis or {}).get("mode"),
                "sources": (p.diagnosis or {}).get("sources", []),
                "decided_by": p.decided_by.name if p.decided_by else None,
                "comment": p.comment,
                "result": p.result,
            }
            for p in sorted(incident.proposals, key=lambda p: p.id)
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _decision(p: dict) -> str:
    if p["decided_by"] is None:
        return "écartée automatiquement" if p["status"] == "REJECTED" else "en attente de validation"
    verb = "rejetée" if p["status"] == "REJECTED" else "approuvée"
    return f"{verb} par {p['decided_by']}"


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

    if r.get("ai_proposals"):
        lines += ["## Diagnostic et actions proposées par l'IA", ""]
        for p in r["ai_proposals"]:
            conf = f"{p['confidence']:.0%}" if p["confidence"] is not None else "—"
            lines += [
                f"### Proposition #{p['proposal_id']} — {p['action']} ({p['status']})",
                "",
                f"- **Cause probable** : {p['probable_cause'] or '—'} (confiance {conf}, mode {p['mode'] or '—'})",
                f"- **Raisonnement** : {p['explanation'] or '—'}",
                f"- **Sources (RAG)** : {', '.join(p['sources']) or '—'}",
                f"- **Décision humaine** : {_decision(p)}"
                + (f" — « {p['comment']} »" if p["comment"] else ""),
                f"- **Résultat d'exécution** : {p['result'] or '—'}",
                "",
            ]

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
