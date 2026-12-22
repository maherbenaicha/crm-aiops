"""Maintenance Agent (phase 8) : exécute les actions VALIDÉES par un humain.

Il n'écoute que "action.approved" sur le topic aiops.actions : une action
proposée par l'IA mais pas encore approuvée ne peut donc jamais être exécutée.
Après exécution, il renvoie le résultat à l'Admin Service (qui clôture le ticket).
"""
import json
import os
import signal

import httpx
from confluent_kafka import Consumer

from executors import ExecutionError, build_executor

BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
ADMIN_URL = os.getenv("ADMIN_SERVICE_URL", "http://admin-service:8010")
running = True


def stop(*_):
    global running
    running = False


def execute(executor, event: dict) -> None:
    action, target = event["action"], event["service"]
    print(f"🔧 [{target}] exécution de {action} (proposition #{event['proposal_id']}, "
          f"validée par {event.get('approved_by')})", flush=True)
    try:
        handler = getattr(executor, action)
        output = handler(target, replicas=event.get("replicas"))
        success = True
    except ExecutionError as exc:
        output, success = f"échec : {exc}", False
    except Exception as exc:  # erreur API Kubernetes/Docker
        output, success = f"échec : {type(exc).__name__} : {exc}", False
    print(f"   {'✅' if success else '❌'} {output}", flush=True)
    httpx.post(f"{ADMIN_URL}/proposals/{event['proposal_id']}/result",
               json={"success": success, "output": output}, timeout=10)


def main() -> None:
    signal.signal(signal.SIGTERM, stop)
    executor = build_executor()
    consumer = Consumer({
        "bootstrap.servers": BOOTSTRAP,
        "group.id": "maintenance-agent",
        "auto.offset.reset": "latest",       # jamais rejouer de vieilles actions au démarrage
        "enable.auto.commit": False,          # on valide l'offset APRÈS l'exécution
    })
    consumer.subscribe(["aiops.actions"])
    print(f"[maintenance] prêt (exécuteur : {executor.name})", flush=True)
    try:
        while running:
            msg = consumer.poll(1.0)
            if msg is None or msg.error():
                continue
            event = json.loads(msg.value())
            if event.get("type") == "action.approved":
                execute(executor, event)
            consumer.commit(msg)
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
