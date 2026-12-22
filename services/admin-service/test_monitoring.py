"""Tests unitaires : calcul de l'état et de la sévérité à partir des métriques."""
from models import ServiceStatus, Severity
from monitoring import compute_severity, compute_status


def test_no_metrics_is_unknown():
    assert compute_status({}) == ServiceStatus.UNKNOWN


def test_unreachable_is_down_and_critical():
    m = {"up": 0}
    assert compute_status(m) == ServiceStatus.DOWN
    assert compute_severity(m) == Severity.CRITICAL


def test_errors_make_service_degraded_major():
    m = {"up": 1, "error_rate": 0.18, "latency_p95": 0.1}
    assert compute_status(m) == ServiceStatus.DEGRADED
    assert compute_severity(m) == Severity.MAJOR


def test_slowness_alone_is_minor():
    m = {"up": 1, "error_rate": 0.0, "latency_p95": 2.8}
    assert compute_status(m) == ServiceStatus.DEGRADED
    assert compute_severity(m) == Severity.MINOR


def test_healthy_service_is_up():
    assert compute_status({"up": 1, "error_rate": 0.01, "latency_p95": 0.05}) == ServiceStatus.UP
