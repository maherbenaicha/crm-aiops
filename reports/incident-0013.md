# Rapport d'intervention — Incident #13

- **Service** : customer-service
- **Sévérité** : MAJOR
- **Statut** : RESOLVED
- **Détecté le** : 2026-12-29T00:28:16.089155+00:00
- **Résolu le** : 2026-12-29T00:32:08.022831+00:00
- **Temps de réparation** : 3 min 52 s

## Constat

customer-service : panne IMMINENTE prédite par l'Anomaly Agent — cpu_percent actuellement 51.842, seuil 90.0 franchi dans ~155 s (tendance 22.8468/min, score d'anomalie 0.719).
Aggravation : customer-service est DEGRADED : erreurs HTTP 12%, latence p95 2.9 s, CPU 100 %.

## Métriques au moment de la détection

| KPI | Valeur |
|---|---|
| Taux d'erreur | 0.0% |
| Latence p95 | 0.47 s |
| CPU | 51.8 % |
| Mémoire | 50 Mo |

## Diagnostic et actions proposées par l'IA

### Proposition #10 — scale (REJECTED)

- **Cause probable** : Latence élevée sur un microservice (confiance 60%, mode rules)
- **Raisonnement** : Règles : CPU 52 %, erreurs 0%, latence p95 0.47 s.
- **Sources (RAG)** : 01-latence-elevee
- **Décision humaine** : écartée automatiquement — « Remplacée par un diagnostic plus récent »
- **Résultat d'exécution** : —

### Proposition #11 — rollback (EXECUTED)

- **Cause probable** : Pic d'erreurs HTTP 5xx après un déploiement (confiance 60%, mode rules)
- **Raisonnement** : Règles : CPU 100 %, erreurs 13%, latence p95 2.92 s.
- **Sources (RAG)** : 03-pic-erreurs-5xx
- **Décision humaine** : approuvée par Maher — « Validé après lecture du diagnostic »
- **Résultat d'exécution** : rollback de customer-service : révision 6 -> 5 (version 1.0), 1/1 pod(s) prêts

## Interventions

### Ticket #7 — DONE (✅ succès)

- **Action** : [IA] rollback : Revenir à la version précédente
- **Administrateur** : Maher
- **Créé** : 2026-12-29T00:31:06.167709+00:00 · **Affecté** : 2026-12-29T00:31:06.171462+00:00 · **Clôturé** : 2026-12-29T00:31:15.719191+00:00
- **Résultat** : rollback de customer-service : révision 6 -> 5 (version 1.0), 1/1 pod(s) prêts

_Rapport généré automatiquement le 2026-12-29T00:32:08.198609+00:00_