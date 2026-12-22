"""Détection d'anomalies (Isolation Forest) et prédiction de panne (tendance linéaire).

Deux approches complémentaires :
1. ISOLATION FOREST (non supervisé) : apprend à quoi ressemble le comportement
   "normal" d'un service sur l'heure écoulée, puis dit si le point actuel est
   anormal. Pas besoin d'exemples de pannes étiquetées.
2. TENDANCE : une droite de régression sur les 2 dernières minutes, prolongée
   de 5 minutes. Si elle franchit un seuil critique, on prédit une
   "panne imminente" AVANT qu'elle arrive.
"""
import os
import time
from dataclasses import dataclass, field

import httpx
import numpy as np
from sklearn.ensemble import IsolationForest

PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://prometheus:9090")
HISTORY_MINUTES = int(os.getenv("HISTORY_MINUTES", "60"))
STEP_SECONDS = 15
MIN_TRAINING_POINTS = 20          # ~5 minutes d'historique avant d'émettre un avis
RECENT_POINTS = 4                 # la dernière minute n'est pas utilisée pour l'apprentissage
TREND_POINTS = 8                  # 2 minutes pour estimer la tendance
HORIZON_SECONDS = 300             # on prédit à 5 minutes

# Mêmes seuils que l'Admin Service (+ CPU)
THRESHOLDS = {"latency_p95": 2.0, "error_rate": 0.10, "cpu_percent": 90.0}

FEATURES = {
    "latency_p95": "histogram_quantile(0.95, sum by (le, service) (rate(http_request_duration_seconds_bucket[1m])))",
    "error_rate": ('sum by (service) (rate(http_requests_total{status=~"5.."}[1m]))'
                   " / sum by (service) (rate(http_requests_total[1m]))"),
    "requests_per_s": "sum by (service) (rate(http_requests_total[1m]))",
    "cpu_percent": 'avg by (service) (rate(process_cpu_seconds_total{job="crm"}[1m])) * 100',
    "memory_mb": 'avg by (service) (process_resident_memory_bytes{job="crm"}) / 1024 / 1024',
}
FEATURE_NAMES = list(FEATURES)


@dataclass
class Verdict:
    service: str
    status: str                           # LEARNING | NORMAL | ANOMALY
    anomaly_score: float = 0.0            # ~0.5 = normal ... proche de 1 = très anormal
    current: dict = field(default_factory=dict)
    contributors: list = field(default_factory=list)   # métriques les plus déviantes
    prediction: dict | None = None        # panne imminente prédite
    training_points: int = 0
    timestamp: float = field(default_factory=time.time)


def fetch_history() -> dict[str, np.ndarray]:
    """Renvoie {service: matrice (n_points, n_features)} sur HISTORY_MINUTES."""
    end = time.time()
    start = end - HISTORY_MINUTES * 60
    grid = np.arange(start - start % STEP_SECONDS, end, STEP_SECONDS)
    series: dict[str, dict[str, dict[float, float]]] = {}
    with httpx.Client(base_url=PROMETHEUS_URL, timeout=10) as client:
        for feature, promql in FEATURES.items():
            r = client.get("/api/v1/query_range", params={
                "query": promql, "start": grid[0], "end": grid[-1], "step": STEP_SECONDS})
            r.raise_for_status()
            for result in r.json()["data"]["result"]:
                service = result["metric"].get("service")
                if service is None:
                    continue
                values = {float(t): float(v) for t, v in result["values"]}
                series.setdefault(service, {})[feature] = values

    matrices = {}
    for service, feats in series.items():
        rows = []
        for t in grid:
            row = [feats.get(f, {}).get(float(t), np.nan) for f in FEATURE_NAMES]
            rows.append(row)
        m = np.array(rows, dtype=float)
        # Pas d'erreur 5xx => PromQL ne renvoie rien : c'est 0 %, pas "inconnu"
        m[:, FEATURE_NAMES.index("error_rate")] = np.nan_to_num(m[:, FEATURE_NAMES.index("error_rate")])
        m = m[~np.isnan(m).any(axis=1)]   # on garde les instants où tout est mesuré
        if len(m):
            matrices[service] = m
    return matrices


def _predict_failure(recent: np.ndarray) -> dict | None:
    """Prolonge la tendance des 2 dernières minutes : un seuil sera-t-il franchi ?"""
    if len(recent) < 4:
        return None
    x = np.arange(len(recent)) * STEP_SECONDS
    best = None
    for feature, threshold in THRESHOLDS.items():
        y = recent[:, FEATURE_NAMES.index(feature)]
        slope, intercept = np.polyfit(x, y, 1)
        now_value = slope * x[-1] + intercept
        if slope <= 0 or y[-1] >= threshold:
            continue  # stable / en baisse, ou déjà au-dessus (l'Admin Service s'en occupe)
        eta = (threshold - now_value) / slope
        if 0 < eta <= HORIZON_SECONDS and (best is None or eta < best["eta_seconds"]):
            best = {"metric": feature, "threshold": threshold, "current": round(float(y[-1]), 3),
                    "trend_per_minute": round(float(slope * 60), 4), "eta_seconds": round(float(eta))}
    return best


def analyse(service: str, data: np.ndarray) -> Verdict:
    current = dict(zip(FEATURE_NAMES, np.round(data[-1], 4).tolist()))
    train = data[:-RECENT_POINTS]
    if len(train) < MIN_TRAINING_POINTS:
        return Verdict(service, "LEARNING", current=current, training_points=len(train))

    model = IsolationForest(n_estimators=100, contamination=0.05, random_state=42)
    model.fit(train)
    # Score de l'article original (Liu et al., 2008) : ~0.5 = normal, proche de 1 = anomalie.
    # Plus un point est isolé vite (peu de coupures d'arbre), plus il est anormal.
    score = float(-model.score_samples(data[-1:])[0])
    is_anomaly = bool(model.predict(data[-1:])[0] == -1)

    # Explication : quelles métriques s'écartent le plus de leur moyenne habituelle (z-score)
    # (écart-type plancher à 0.01 : une métrique toujours à 0 ne doit pas donner un z infini)
    mean, std = train.mean(axis=0), np.maximum(train.std(axis=0), 0.01)
    z = np.clip((data[-1] - mean) / std, -99, 99)
    contributors = [
        {"metric": FEATURE_NAMES[i], "value": round(float(data[-1][i]), 4),
         "usual": round(float(mean[i]), 4), "z_score": round(float(z[i]), 1)}
        for i in np.argsort(-np.abs(z))[:3] if abs(z[i]) >= 3
    ]
    return Verdict(
        service, "ANOMALY" if is_anomaly else "NORMAL", round(score, 3), current, contributors,
        _predict_failure(data[-TREND_POINTS:]), len(train),
    )
