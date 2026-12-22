# Rapport d'intervention — Incident #11

- **Service** : customer-service
- **Sévérité** : MAJOR
- **Statut** : RESOLVED
- **Détecté le** : 2026-12-18T14:58:29.831824+00:00
- **Résolu le** : 2026-12-18T15:08:49.817388+00:00
- **Temps de réparation** : 10 min 20 s

## Constat

customer-service : panne IMMINENTE prédite par l'Anomaly Agent — cpu_percent actuellement 44.966, seuil 90.0 franchi dans ~216 s (tendance 18.014/min, score d'anomalie 0.581).
Aggravation : customer-service est DEGRADED : erreurs HTTP 14%, latence p95 2.9 s, CPU 100 %.

## Métriques au moment de la détection

| KPI | Valeur |
|---|---|
| Taux d'erreur | 0.0% |
| Latence p95 | 0.46 s |
| CPU | 45.0 % |
| Mémoire | 50 Mo |

## Diagnostic et actions proposées par l'IA

### Proposition #6 — scale (REJECTED)

- **Cause probable** : Latence élevée sur un microservice (confiance 60%, mode rules)
- **Raisonnement** : Règles : CPU 45 %, erreurs 0%, latence p95 0.46 s.
- **Sources (RAG)** : 01-latence-elevee
- **Décision humaine** : en attente de validation — « Remplacée par un diagnostic plus récent »
- **Résultat d'exécution** : —

### Proposition #7 — scale (EXECUTED)

- **Cause probable** : Latence élevée sur un microservice (confiance 60%, mode rules)
- **Raisonnement** : Règles : CPU 100 %, erreurs 4%, latence p95 2.92 s.
- **Sources (RAG)** : 01-latence-elevee
- **Décision humaine** : approuvée par Maher — « Absorber la charge en premier »
- **Résultat d'exécution** : scale de customer-service : 1 -> 3 réplicas, 3/3 pod(s) prêts

### Proposition #8 — rollback (EXECUTED)

- **Cause probable** : Pic d'erreurs HTTP 5xx après un déploiement (confiance 45%, mode rules)
- **Raisonnement** : Règles : CPU 100 %, erreurs 10%, latence p95 2.92 s. Actions écartées (déjà tentées ou en échec sur un cas similaire) : scale.
- **Sources (RAG)** : 03-pic-erreurs-5xx
- **Décision humaine** : approuvée par Sarra — « Regression probable de la 1.1 : retour a la 1.0 »
- **Résultat d'exécution** : rollback de customer-service : révision 3 -> 2 (version 1.0), 3/3 pod(s) prêts

## Interventions

### Ticket #5 — DONE (✅ succès)

- **Action** : [IA] scale : Augmenter le nombre de réplicas (3 réplicas)
- **Administrateur** : Maher
- **Créé** : 2026-12-18T15:04:43.747439+00:00 · **Affecté** : 2026-12-18T15:04:43.762398+00:00 · **Clôturé** : 2026-12-18T15:04:47.031365+00:00
- **Résultat** : scale de customer-service : 1 -> 3 réplicas, 3/3 pod(s) prêts

### Ticket #6 — DONE (✅ succès)

- **Action** : [IA] rollback : Revenir à la version précédente
- **Administrateur** : Sarra
- **Créé** : 2026-12-18T15:07:36.086971+00:00 · **Affecté** : 2026-12-18T15:07:36.089766+00:00 · **Clôturé** : 2026-12-18T15:07:57.298767+00:00
- **Résultat** : rollback de customer-service : révision 3 -> 2 (version 1.0), 3/3 pod(s) prêts

_Rapport généré automatiquement le 2026-12-18T15:08:50.011446+00:00_