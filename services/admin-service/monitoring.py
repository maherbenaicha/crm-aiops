"""Lecture des métriques dans Prometheus, calcul de l'état et de la sévérité."""
import os

import httpx

from models import ServiceStatus, Severity

PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090")

# Seuils de dégradation : les mêmes que les seuils rouges du dashboard Grafana
ERROR_RATE_THRESHOLD = 0.10  # 10 % d'erreurs 5xx
LATENCY_P95_THRESHOLD = 2.0  # 2 secondes

# Une requête PromQL par KPI. Le service est identifié soit par le label
# "service" (métriques HTTP), soit par "instance" = "customer-service:8001".
QUERIES = {
    "up": 'min by (service) (up{job="crm"})',
    "error_rate": (
        'sum by (service) (rate(http_requests_total{status=~"5.."}[1m]))'
        " / sum by (service) (rate(http_requests_total[1m]))"
    ),
    "latency_p95": (
        "histogram_quantile(0.95, sum by (le, service)"
        " (rate(http_request_duration_seconds_bucket[1m])))"
    ),
    "cpu_percent": 'avg by (service) (rate(process_cpu_seconds_total{job="crm"}[1m])) * 100',
    "memory_mb": 'avg by (service) (process_resident_memory_bytes{job="crm"}) / 1024 / 1024',
}


def _service_name(labels: dict) -> str | None:
    if "service" in labels:
        return labels["service"]
    if "instance" in labels:
        return labels["instance"].split(":")[0]
    return None


def query(promql: str, client: httpx.Client | None = None) -> dict[str, float]:
    """Exécute une requête PromQL et renvoie {nom_du_service: valeur}."""
    own_client = client is None
    client = client or httpx.Client(base_url=PROMETHEUS_URL, timeout=5)
    try:
        response = client.get("/api/v1/query", params={"query": promql})
        response.raise_for_status()
        values = {}
        for result in response.json()["data"]["result"]:
            name = _service_name(result["metric"])
            value = float(result["value"][1])
            if name is not None and value == value:  # value != value : NaN (aucun trafic)
                values[name] = round(value, 4)
        return values
    finally:
        if own_client:
            client.close()


def fetch_metrics() -> dict[str, dict[str, float]]:
    """Renvoie {"customer-service": {"up": 1.0, "error_rate": 0.0, ...}, ...}"""
    metrics: dict[str, dict[str, float]] = {}
    with httpx.Client(base_url=PROMETHEUS_URL, timeout=5) as client:
        for kpi, promql in QUERIES.items():
            for name, value in query(promql, client).items():
                metrics.setdefault(name, {})[kpi] = value
    # Aucune erreur 5xx => PromQL ne renvoie rien (pas 0) : on complète par 0
    for m in metrics.values():
        if "up" in m:
            m.setdefault("error_rate", 0.0)
    return metrics


def compute_status(m: dict[str, float] | None) -> ServiceStatus:
    if not m or "up" not in m:
        return ServiceStatus.UNKNOWN
    if m["up"] == 0:
        return ServiceStatus.DOWN
    if m.get("error_rate", 0) > ERROR_RATE_THRESHOLD:
        return ServiceStatus.DEGRADED
    if m.get("latency_p95", 0) > LATENCY_P95_THRESHOLD:
        return ServiceStatus.DEGRADED
    return ServiceStatus.UP


def compute_severity(m: dict[str, float]) -> Severity:
    """Classification d'un incident : service injoignable > erreurs > simple lenteur."""
    if m.get("up") == 0:
        return Severity.CRITICAL
    if m.get("error_rate", 0) > ERROR_RATE_THRESHOLD:
        return Severity.MAJOR
    return Severity.MINOR


def describe(service_name: str, status: ServiceStatus, m: dict[str, float]) -> str:
    """Phrase lisible pour la description d'un incident."""
    if status == ServiceStatus.DOWN:
        return f"{service_name} est DOWN : Prometheus ne parvient plus à le joindre."
    facts = []
    if m.get("error_rate", 0) > ERROR_RATE_THRESHOLD:
        facts.append(f"erreurs HTTP {m['error_rate']:.0%}")
    if m.get("latency_p95", 0) > LATENCY_P95_THRESHOLD:
        facts.append(f"latence p95 {m['latency_p95']:.1f} s")
    if m.get("cpu_percent", 0) >= 80:
        facts.append(f"CPU {m['cpu_percent']:.0f} %")
    return f"{service_name} est DEGRADED : " + ", ".join(facts) + "."
