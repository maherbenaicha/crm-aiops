# Rapport d'intervention — Incident #14

- **Service** : customer-service
- **Sévérité** : MAJOR
- **Statut** : RESOLVED
- **Détecté le** : 2026-12-29T00:52:08.244037+00:00
- **Résolu le** : 2026-12-29T00:56:08.581853+00:00
- **Temps de réparation** : 4 min 00 s

## Constat

customer-service : panne IMMINENTE prédite par l'Anomaly Agent — cpu_percent actuellement 60.641, seuil 90.0 franchi dans ~110 s (tendance 28.3832/min, score d'anomalie 0.627).
Aggravation : customer-service est DEGRADED : erreurs HTTP 19%, latence p95 3.3 s, CPU 99 %.

## Métriques au moment de la détection

| KPI | Valeur |
|---|---|
| Taux d'erreur | 0.0% |
| Latence p95 | 0.44 s |
| CPU | 60.6 % |
| Mémoire | 50 Mo |

## Diagnostic et actions proposées par l'IA

### Proposition #12 — scale (REJECTED)

- **Cause probable** : Latence élevée sur un microservice (confiance 60%, mode rules)
- **Raisonnement** : Règles : CPU 61 %, erreurs 0%, latence p95 0.44 s.
- **Sources (RAG)** : 01-latence-elevee
- **Décision humaine** : écartée automatiquement — « Remplacée par un diagnostic plus récent »
- **Résultat d'exécution** : —

### Proposition #13 — rollback (EXECUTED)

- **Cause probable** : Pic d'erreurs HTTP 5xx après un déploiement (confiance 60%, mode rules)
- **Raisonnement** : Règles : CPU 99 %, erreurs 13%, latence p95 3.20 s.
- **Sources (RAG)** : 03-pic-erreurs-5xx
- **Décision humaine** : approuvée par Maher
- **Résultat d'exécution** : rollback de customer-service : révision 8 -> 7 (version 1.0), 1/1 pod(s) prêts

## Interventions

### Ticket #8 — DONE (✅ succès)

- **Action** : [IA] rollback : Revenir à la version précédente
- **Administrateur** : Maher
- **Créé** : 2026-12-29T00:55:10.921350+00:00 · **Affecté** : 2026-12-29T00:55:10.928068+00:00 · **Clôturé** : 2026-12-29T00:55:20.680283+00:00
- **Résultat** : rollback de customer-service : révision 8 -> 7 (version 1.0), 1/1 pod(s) prêts

_Rapport généré automatiquement le 2026-12-29T00:56:08.882893+00:00_