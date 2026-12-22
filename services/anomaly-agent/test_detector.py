"""Tests unitaires de l'Anomaly Agent (données synthétiques, sans Prometheus)."""
import numpy as np

from detector import analyse


def normal_history(n=60, seed=0):
    rng = np.random.default_rng(seed)
    # latency_p95, error_rate, requests_per_s, cpu_percent, memory_mb
    return np.column_stack([rng.normal(0.05, 0.005, n), np.zeros(n), rng.normal(6, 0.5, n),
                            rng.normal(3, 0.5, n), rng.normal(52, 0.3, n)])


def test_learning_phase_with_little_history():
    assert analyse("svc", normal_history(10)).status == "LEARNING"


def test_normal_behaviour_is_not_an_anomaly():
    v = analyse("svc", normal_history())
    assert v.status == "NORMAL"
    assert v.prediction is None


def test_outage_scenario_is_detected_and_explained():
    data = normal_history()
    data[-1] = [2.8, 0.18, 6, 92, 55]          # scénario de la démo
    v = analyse("svc", data)
    assert v.status == "ANOMALY"
    assert {c["metric"] for c in v.contributors} >= {"latency_p95", "error_rate"}


def test_rising_latency_predicts_failure_before_threshold():
    data = normal_history()
    data[-8:, 0] = np.linspace(0.3, 1.6, 8)    # latence qui grimpe, encore sous 2 s
    v = analyse("svc", data)
    assert v.prediction["metric"] == "latency_p95"
    assert 0 < v.prediction["eta_seconds"] <= 300
