# Rapport d'intervention — Incident #6

- **Service** : order-service
- **Sévérité** : MAJOR
- **Statut** : RESOLVED
- **Détecté le** : 2026-12-18T14:18:23.134487+00:00
- **Résolu le** : 2026-12-18T14:20:08.598065+00:00
- **Temps de réparation** : 1 min 45 s

## Constat

order-service est DEGRADED : erreurs HTTP 16%.

## Métriques au moment de la détection

| KPI | Valeur |
|---|---|
| Joignable (up) | oui |
| Taux d'erreur | 15.6% |
| Latence p95 | 0.05 s |
| CPU | 1.0 % |
| Mémoire | 47 Mo |

## Diagnostic et actions proposées par l'IA

### Proposition #1 — rollback (FAILED)

- **Cause probable** : Pic d'erreurs HTTP 5xx après un déploiement (confiance 60%, mode rules)
- **Raisonnement** : Règles : CPU 1 %, erreurs 16%, latence p95 0.05 s.
- **Sources (RAG)** : 03-pic-erreurs-5xx
- **Décision humaine** : FAILED par Maher — « test pipeline »
- **Résultat d'exécution** : échec : rollback non supporté en mode Docker Compose : utiliser le mode Kubernetes

## Interventions

### Ticket #3 — DONE (❌ échec)

- **Action** : [IA] rollback : Revenir à la version précédente
- **Administrateur** : Maher
- **Créé** : 2026-12-18T14:19:06.380166+00:00 · **Affecté** : 2026-12-18T14:19:06.390443+00:00 · **Clôturé** : 2026-12-18T14:19:06.681224+00:00
- **Résultat** : échec : rollback non supporté en mode Docker Compose : utiliser le mode Kubernetes

_Rapport généré automatiquement le 2026-12-18T14:20:08.922725+00:00_