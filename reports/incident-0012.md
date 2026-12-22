# Rapport d'intervention — Incident #12

- **Service** : customer-service
- **Sévérité** : MAJOR
- **Statut** : RESOLVED
- **Détecté le** : 2026-12-18T15:12:19.279512+00:00
- **Résolu le** : 2026-12-18T15:14:04.592611+00:00
- **Temps de réparation** : 1 min 45 s

## Constat

customer-service est DEGRADED : erreurs HTTP 14%.

## Métriques au moment de la détection

| KPI | Valeur |
|---|---|
| Joignable (up) | oui |
| Taux d'erreur | 14.3% |
| Latence p95 | 0.05 s |
| CPU | 5.4 % |
| Mémoire | 50 Mo |

## Diagnostic et actions proposées par l'IA

### Proposition #9 — rollback (REJECTED)

- **Cause probable** : Pic d'erreurs HTTP 5xx après un déploiement (confiance 45%, mode rules)
- **Raisonnement** : Règles : CPU 5 %, erreurs 13%, latence p95 0.05 s. Actions écartées (déjà tentées ou en échec sur un cas similaire) : [IA] rollback : Revenir à la version précédente.
- **Sources (RAG)** : 03-pic-erreurs-5xx
- **Décision humaine** : écartée automatiquement — « Obsolète : incident résolu avant validation »
- **Résultat d'exécution** : —

## Interventions

Aucune intervention enregistrée.
_Rapport généré automatiquement le 2026-12-18T15:14:04.714737+00:00_