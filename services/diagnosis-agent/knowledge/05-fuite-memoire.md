---
title: Fuite mémoire
action: restart
---
Symptômes : mémoire (RSS) en hausse continue depuis des heures, sans redescendre, puis ralentissements ou crash OOM.
Cause probable : des objets ne sont jamais libérés (cache sans limite, liste qui grandit à chaque requête).
Diagnostic : la tendance mémoire est linéaire et croissante, indépendamment du trafic.
Action recommandée : RESTART en mesure immédiate (libère la mémoire), puis corriger le code (limiter le cache).
