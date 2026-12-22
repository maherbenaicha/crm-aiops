# Rapport d'intervention — Incident #10

- **Service** : customer-service
- **Sévérité** : MAJOR
- **Statut** : RESOLVED
- **Détecté le** : 2026-12-18T14:50:25.807124+00:00
- **Résolu le** : 2026-12-18T14:56:18.000080+00:00
- **Temps de réparation** : 5 min 52 s

## Constat

customer-service : panne IMMINENTE prédite par l'Anomaly Agent — cpu_percent actuellement 45.855, seuil 90.0 franchi dans ~201 s (tendance 19.1363/min, score d'anomalie 0.534).
Aggravation : customer-service est DEGRADED : erreurs HTTP 13%, latence p95 2.9 s, CPU 100 %.

## Métriques au moment de la détection

| KPI | Valeur |
|---|---|
| Taux d'erreur | 0.0% |
| Latence p95 | 0.46 s |
| CPU | 45.9 % |
| Mémoire | 50 Mo |

## Diagnostic et actions proposées par l'IA

### Proposition #5 — scale (EXECUTED)

- **Cause probable** : Latence élevée sur un microservice (confiance 60%, mode rules)
- **Raisonnement** : Règles : CPU 46 %, erreurs 0%, latence p95 0.46 s.
- **Sources (RAG)** : 01-latence-elevee
- **Décision humaine** : approuvée par Sarra — « OK pour absorber la charge »
- **Résultat d'exécution** : scale de customer-service : 1 -> 3 réplicas, 3/3 pod(s) prêts

## Interventions

### Ticket #4 — DONE (✅ succès)

- **Action** : [IA] scale : Augmenter le nombre de réplicas (3 réplicas)
- **Administrateur** : Sarra
- **Créé** : 2026-12-18T14:52:25.517113+00:00 · **Affecté** : 2026-12-18T14:52:25.523352+00:00 · **Clôturé** : 2026-12-18T14:52:40.555006+00:00
- **Résultat** : scale de customer-service : 1 -> 3 réplicas, 3/3 pod(s) prêts

_Rapport généré automatiquement le 2026-12-18T14:56:18.708382+00:00_