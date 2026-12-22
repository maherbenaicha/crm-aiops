---
title: Latence élevée sur un microservice
action: scale
---
Symptômes : latence p95 supérieure à 2 s, taux d'erreur faible ou modéré, CPU élevé (> 70 %), nombre de requêtes par seconde en hausse.
Cause probable : le service est saturé, une seule instance ne suffit plus à absorber la charge (pic de trafic, campagne commerciale, batch).
Diagnostic : vérifier si la hausse de latence suit la hausse du trafic (requests_per_s) et du CPU. Si oui, c'est un problème de capacité.
Action recommandée : SCALE, augmenter le nombre de réplicas (par exemple de 1 à 3) pour répartir la charge. Surveiller la latence p95 pendant 5 minutes.
