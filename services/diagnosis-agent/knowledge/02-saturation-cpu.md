---
title: Saturation CPU / boucle de calcul
action: restart
---
Symptômes : CPU supérieur à 90 % alors que le trafic est normal ou stable, latence qui augmente, parfois des timeouts.
Cause probable : un traitement bloqué ou une boucle infinie dans le processus (thread qui ne se termine pas, tâche de fond emballée), pas une hausse de charge.
Diagnostic : comparer CPU et requests_per_s. CPU élevé SANS hausse du trafic = problème interne au processus.
Action recommandée : RESTART du pod/conteneur pour tuer le traitement bloqué. Si le problème revient après redémarrage, ouvrir un ticket de correction de code.
