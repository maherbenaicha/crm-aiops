"""Le raisonnement du Diagnosis Agent : Claude (LLM) ou, à défaut, des règles.

Le LLM reçoit : l'incident, ses métriques, l'avis de l'Anomaly Agent, et les
documents retrouvés par le RAG. Il doit répondre dans un format JSON imposé
(structured output) : l'orchestrateur peut donc exploiter la réponse sans
analyser de texte libre.
"""
import json
import logging
import os
from typing import Literal

import anthropic
from pydantic import BaseModel, Field

log = logging.getLogger("uvicorn.error")
MODEL = os.getenv("LLM_MODEL", "claude-opus-5-5")

Action = Literal["restart", "scale", "rollback", "none"]


class Diagnosis(BaseModel):
    probable_cause: str = Field(description="Cause probable, en une phrase")
    explanation: str = Field(description="Raisonnement : quels signaux mènent à cette cause")
    confidence: float = Field(description="Confiance entre 0 et 1")
    recommended_action: Action
    replicas: int | None = Field(default=None, description="Nombre de réplicas cible si action = scale")
    justification: str = Field(description="Pourquoi cette action plutôt qu'une autre")
    sources: list[str] = Field(description="Identifiants des runbooks / incidents utilisés")


SYSTEM = """Tu es le Diagnosis Agent d'une plateforme AIOps qui supervise un CRM en microservices \
(customer-service, sales-service, order-service) déployé sur Kubernetes.
On te donne un incident, ses métriques au moment de la détection, l'avis d'un détecteur \
d'anomalies (Isolation Forest) et des extraits de runbooks et d'incidents passés retrouvés \
par recherche sémantique.
Détermine la cause la plus probable et UNE action de maintenance parmi :
- restart : redémarrer le service (processus bloqué, crash, fuite mémoire)
- scale : ajouter des réplicas (saturation liée à la charge)
- rollback : revenir à la version précédente (régression après déploiement, erreurs 5xx brutales)
- none : aucune action sur ce service n'aiderait (dépendance externe, faux positif)
Une action listée dans "actions_already_tried_without_success_on_this_incident" a déjà été \
exécutée sur cet incident sans le résoudre : propose autre chose. Appuie-toi aussi sur les incidents passés similaires : si une action y a échoué, ne la \
recommande pas à nouveau sans raison. Un humain validera ton action avant exécution. \
Réponds en français. Cite dans "sources" les identifiants des documents utilisés."""


def _context(incident: dict, anomaly: dict | None, runbooks: list[dict], similar: list[dict],
             tried: list[str]) -> str:
    return json.dumps({
        "actions_already_tried_without_success_on_this_incident": tried,
        "incident": {k: incident.get(k) for k in ("id", "severity", "status", "description", "metrics_snapshot")}
                    | {"service": incident["service"]["name"]},
        "anomaly_agent": anomaly,
        "runbooks": [{"id": r["id"], "title": r["title"], "action": r["action"], "text": r["text"],
                      "similarity": r["score"]} for r in runbooks],
        "similar_past_incidents": [{k: s.get(k) for k in ("incident_id", "text", "actions", "similarity")}
                                   | {"similarity": s["score"]} for s in similar],
    }, ensure_ascii=False, indent=1)


def llm_available() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))


def diagnose_with_llm(incident, anomaly, runbooks, similar, tried=()) -> Diagnosis | None:
    """Renvoie None si le LLM est indisponible : on bascule alors sur les règles."""
    if not llm_available():
        return None
    try:
        client = anthropic.Anthropic()
        response = client.beta.messages.parse(
            model=MODEL,
            max_tokens=16000,
            output_config={"effort": "medium"},
            # Si le modèle refuse (filtre de sécurité), l'API réessaie sur un autre modèle
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SYSTEM,
            messages=[{"role": "user", "content": _context(incident, anomaly, runbooks, similar, list(tried))}],
            output_format=Diagnosis,
        )
        if response.stop_reason == "refusal" or response.parsed_output is None:
            log.warning("[diagnosis] réponse LLM inexploitable (%s)", response.stop_reason)
            return None
        return response.parsed_output
    except anthropic.APIConnectionError as exc:
        log.warning("[diagnosis] LLM injoignable : %s", exc)
    except anthropic.APIStatusError as exc:
        log.warning("[diagnosis] erreur API LLM %s : %s", exc.status_code, exc.message)
    return None


def diagnose_with_rules(incident: dict, anomaly: dict | None, runbooks: list[dict], similar: list[dict],
                        tried=()) -> Diagnosis:
    """Mode dégradé sans LLM : signaux métriques + runbook le plus proche.
    On classe les hypothèses de la plus probable à la moins probable, puis on écarte
    les actions déjà tentées sur cet incident ou en échec sur un incident très similaire."""
    m = incident.get("metrics_snapshot") or {}
    if anomaly and anomaly.get("current"):  # métriques actuelles plus fraîches que la photo initiale
        m = {**m, **anomaly["current"]}
    cpu, err, lat = m.get("cpu_percent", 0), m.get("error_rate", 0), m.get("latency_p95", 0)
    candidates: list[tuple[str, str]] = []
    if m.get("up") == 0:
        candidates.append(("04-service-down", "restart"))
    if err > 0.10:
        candidates.append(("03-pic-erreurs-5xx", "rollback"))
    if cpu >= 80 and lat > 1:
        candidates.append(("01-latence-elevee", "scale"))
    if cpu >= 80:
        candidates.append(("02-saturation-cpu", "restart"))
    candidates += [(r["id"], r["action"]) for r in runbooks]
    candidates += [("03-pic-erreurs-5xx", "rollback"), ("02-saturation-cpu", "restart")]  # derniers recours

    failed_before = {a["action"] for s in similar if s["score"] > 0.8 for a in s.get("actions", []) if not a["success"]}
    excluded = set(tried) | failed_before
    rb_id, action = next(((r, a) for r, a in candidates if a not in excluded), ("", "none"))
    rb = next((r for r in runbooks if r["id"] == rb_id), None)
    title = rb["title"] if rb else rb_id.split("-", 1)[-1].replace("-", " ").capitalize() or "Cause indéterminée"
    note = f" Actions écartées (déjà tentées ou en échec sur un cas similaire) : {', '.join(sorted(excluded))}." if excluded else ""
    return Diagnosis(
        probable_cause=title,
        explanation=f"Règles : CPU {cpu:.0f} %, erreurs {err:.0%}, latence p95 {lat:.2f} s.{note}",
        confidence=0.6 if not excluded else 0.45,
        recommended_action=action,
        replicas=3 if action == "scale" else None,
        justification=(rb["text"].split("Action recommandée :")[-1].strip() if rb
                       else "Hypothèse suivante après échec des actions précédentes."),
        sources=[rb_id] if rb_id else [],
    )
