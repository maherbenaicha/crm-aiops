"""Publication des événements de la plateforme dans Kafka (phase 5).

Trois topics :
  - aiops.service-status : chaque changement d'état d'un service (UP -> DEGRADED ...)
  - aiops.incidents      : cycle de vie des incidents (opened / escalated / resolved)
  - aiops.actions        : actions de maintenance validées par un humain (phase 9)

La clé de chaque message est le NOM DU SERVICE : tous les événements d'un même
service tombent dans la même partition, donc ils restent dans l'ordre.
Si KAFKA_BOOTSTRAP_SERVERS n'est pas défini, la publication est désactivée
(l'Admin Service fonctionne quand même, par exemple en local sans Kafka).
"""
import json
import logging
import os
from datetime import datetime, timezone

from confluent_kafka import KafkaError, Message, Producer

log = logging.getLogger("uvicorn.error")

KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS")
TOPIC_STATUS = "aiops.service-status"
TOPIC_INCIDENTS = "aiops.incidents"
TOPIC_ACTIONS = "aiops.actions"

_producer: Producer | None = None


def _get_producer() -> Producer | None:
    """Crée le producer au premier usage (connexion paresseuse)."""
    global _producer
    if _producer is None and KAFKA_BOOTSTRAP_SERVERS:
        _producer = Producer({
            "bootstrap.servers": KAFKA_BOOTSTRAP_SERVERS,
            "client.id": "admin-service",
            "acks": "all",                # le broker confirme l'écriture sur disque
            "enable.idempotence": True,   # pas de doublon si le producer réessaie
        })
    return _producer


def _on_delivery(err: KafkaError | None, msg: Message) -> None:
    """Appelé par Kafka quand le message est confirmé (ou définitivement perdu)."""
    if err is not None:
        log.warning("[kafka] échec d'envoi sur %s : %s", msg.topic(), err)
    else:
        log.info("[kafka] %s -> %s [partition %s, offset %s]",
                 msg.key().decode(), msg.topic(), msg.partition(), msg.offset())


def publish(topic: str, service: str, event_type: str, **payload) -> None:
    """Publie un événement JSON. Ne lève jamais d'exception : Kafka ne doit pas
    faire tomber la surveillance."""
    producer = _get_producer()
    if producer is None:
        return
    event = {
        "type": event_type,
        "source": "admin-service",
        "service": service,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **payload,
    }
    try:
        producer.produce(
            topic,
            key=service.encode(),
            value=json.dumps(event, default=str, ensure_ascii=False).encode(),
            on_delivery=_on_delivery,
        )
        producer.poll(0)  # déclenche les callbacks des envois précédents
    except BufferError:
        log.warning("[kafka] file d'envoi pleine, événement %s perdu", event_type)


def flush(timeout: float = 5.0) -> None:
    """Attend que les messages en attente soient envoyés (appelé à l'arrêt)."""
    if _producer is not None:
        _producer.flush(timeout)
