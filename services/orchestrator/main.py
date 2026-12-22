"""AI Orchestrator (phase 9) : le chef d'orchestre des agents, piloté par les événements Kafka.

  failure.predicted (Anomaly Agent)  -> ouvre un incident PRÉDICTIF dans l'Admin Service
  incident.opened / escalated        -> Diagnosis Agent -> proposition d'action (validation humaine)
  action.approved                    -> (exécuté par le Maintenance Agent)
  action.executed                    -> VÉRIFIE le rétablissement 90 s plus tard ; sinon nouveau diagnostic
  incident.resolved                  -> rapport automatique + apprentissage (RAG)

L'orchestrateur ne touche JAMAIS directement à l'infrastructure : il propose,
un humain valide, le Maintenance Agent exécute (séparation des responsabilités).
"""
import json
import os
import signal
import threading
from pathlib import Path

import httpx
from confluent_kafka import Consumer, KafkaError

BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9094")
ADMIN_URL = os.getenv("ADMIN_SERVICE_URL", "http://admin-service:8010")
DIAGNOSIS_URL = os.getenv("DIAGNOSIS_AGENT_URL", "http://diagnosis-agent:8030")
REPORTS_DIR = Path(os.getenv("REPORTS_DIR", "/reports"))
TOPICS = ["aiops.incidents", "aiops.anomalies", "aiops.actions"]
VERIFY_DELAY = int(os.getenv("VERIFY_DELAY", "90"))  # le temps que les métriques (fenêtre 1 min) se stabilisent

running = True
http = httpx.Client(timeout=180)  # un diagnostic LLM peut prendre du temps


def stop(*_):
    global running
    running = False


def say(icon: str, service: str, text: str) -> None:
    print(f"{icon} [{service}] {text}", flush=True)


# --- Réactions aux événements --------------------------------------------------
def on_failure_predicted(e: dict) -> None:
    p = e["prediction"]
    text = (f"{e['service']} : panne IMMINENTE prédite par l'Anomaly Agent — {p['metric']} "
            f"actuellement {p['current']}, seuil {p['threshold']} franchi dans ~{p['eta_seconds']} s "
            f"(tendance {p['trend_per_minute']}/min, score d'anomalie {e['anomaly_score']}).")
    r = http.post(f"{ADMIN_URL}/incidents", json={
        "service": e["service"], "severity": "MINOR", "description": text, "metrics_snapshot": e["current"]})
    if r.status_code == 201:
        say("🔮", e["service"], f"incident prédictif #{r.json()['id']} ouvert")
    else:
        say("🔮", e["service"], f"prédiction ignorée ({r.json().get('detail')})")


def on_incident(e: dict) -> None:
    incident_id = e["incident_id"]
    say("🧠", e["service"], f"incident #{incident_id} : diagnostic en cours...")
    r = http.post(f"{DIAGNOSIS_URL}/diagnose", json={"incident_id": incident_id})
    if r.status_code != 200:
        say("⚠️", e["service"], f"diagnostic impossible ({r.status_code}) : intervention humaine requise")
        return
    d = r.json()
    say("🧠", e["service"], f"cause : {d['probable_cause']} (confiance {d['confidence']:.0%}, mode {d['mode']})")
    r = http.post(f"{ADMIN_URL}/incidents/{incident_id}/proposals", json={
        "action": d["recommended_action"], "replicas": d.get("replicas"), "diagnosis": d})
    if r.status_code == 201:
        say("🙋", e["service"], f"action proposée : {d['recommended_action'].upper()} — "
                                f"EN ATTENTE DE VALIDATION HUMAINE ({ADMIN_URL.replace('admin-service', 'localhost')}/ui)")
    else:
        say("ℹ️", e["service"], f"pas de nouvelle proposition ({r.json().get('detail')})")


def on_action_executed(e: dict) -> None:
    icon = "✅" if e["success"] else "❌"
    say(icon, e["service"], f"{e['action']} exécuté : {e['output']}")
    if not e["success"]:
        say("🙋", e["service"], "échec de l'action automatique : un administrateur doit reprendre la main")
        return
    say("🔎", e["service"], f"vérification du rétablissement dans {VERIFY_DELAY} s...")
    timer = threading.Timer(VERIFY_DELAY, verify_recovery, args=(e,))
    timer.daemon = True  # n'empêche pas l'arrêt du conteneur
    timer.start()


def verify_recovery(e: dict) -> None:
    """Étape 9 du scénario : l'action a-t-elle VRAIMENT réglé le problème ?
    On ne se fie pas au code retour de Kubernetes mais aux métriques réelles."""
    try:
        incident = httpx.get(f"{ADMIN_URL}/incidents/{e['incident_id']}", timeout=10).json()
        services = httpx.get(f"{ADMIN_URL}/services", timeout=10).json()
        status = next((s["status"] for s in services if s["name"] == e["service"]), "UNKNOWN")
        effective = incident["status"] == "RESOLVED" or status == "UP"
        note = (f"service rétabli ({VERIFY_DELAY} s après l'action)" if effective
                else f"sans effet, service toujours {status} après {VERIFY_DELAY} s")
        httpx.post(f"{ADMIN_URL}/proposals/{e['proposal_id']}/verification",
                   json={"effective": effective, "note": note}, timeout=10)
        if effective:
            say("✅", e["service"], f"rétablissement vérifié après {e['action']}")
            return
        say("⚠️", e["service"], f"{e['action']} exécuté mais service toujours {status} : nouveau diagnostic")
        on_incident({"incident_id": e["incident_id"], "service": e["service"]})
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        print(f"[orchestrator] vérification impossible : {exc}", flush=True)


def on_incident_resolved(e: dict) -> None:
    incident_id = e["incident_id"]
    # 1. Apprentissage : l'incident et ce qui a marché rejoignent la mémoire du RAG
    http.post(f"{DIAGNOSIS_URL}/learn", json={"incident_id": incident_id})
    # 2. Rapport automatique, archivé sur disque
    r = http.get(f"{ADMIN_URL}/incidents/{incident_id}/report", params={"format": "markdown"})
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"incident-{incident_id:04d}.md"
    path.write_text(r.text, encoding="utf-8")
    say("📄", e["service"], f"incident #{incident_id} résolu en {e['time_to_repair_seconds']} s — "
                            f"rapport : reports/{path.name}, incident mémorisé pour les prochains diagnostics")


HANDLERS = {
    "failure.predicted": on_failure_predicted,
    "anomaly.detected": lambda e: say("📈", e["service"], f"anomalie (score {e['anomaly_score']}) : "
                                      f"{', '.join(c['metric'] for c in e['contributors']) or 'signaux faibles'}"),
    "incident.opened": on_incident,
    "incident.escalated": on_incident,
    "action.approved": lambda e: say("👍", e["service"], f"{e['action']} approuvé par {e['approved_by']}"),
    "action.rejected": lambda e: say("👎", e["service"], f"proposition #{e['proposal_id']} rejetée"),
    "action.executed": on_action_executed,
    "incident.resolved": on_incident_resolved,
}


def main() -> None:
    signal.signal(signal.SIGTERM, stop)
    consumer = Consumer({
        "bootstrap.servers": BOOTSTRAP,
        "group.id": "ai-orchestrator",
        "auto.offset.reset": "latest",
    })
    consumer.subscribe(TOPICS)
    print(f"[orchestrator] à l'écoute de {TOPICS}", flush=True)
    try:
        while running:
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                if msg.error().code() != KafkaError._PARTITION_EOF:
                    print(f"[orchestrator] erreur Kafka : {msg.error()}", flush=True)
                continue
            try:
                event = json.loads(msg.value())
                handler = HANDLERS.get(event.get("type"))
                if handler:
                    handler(event)
            except (ValueError, KeyError, httpx.HTTPError) as exc:
                print(f"[orchestrator] événement non traité ({type(exc).__name__}: {exc})", flush=True)
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
