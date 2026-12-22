---
title: Pic d'erreurs HTTP 5xx après un déploiement
action: rollback
---
Symptômes : taux d'erreur 5xx supérieur à 10 %, apparu brutalement, latence souvent normale, CPU normal.
Cause probable : une nouvelle version déployée contient un bug (régression), une configuration invalide ou une dépendance incompatible.
Diagnostic : vérifier si un déploiement a eu lieu récemment. Une hausse brutale des erreurs sans hausse du trafic pointe vers une régression applicative.
Action recommandée : ROLLBACK vers la version précédente (kubectl rollout undo). C'est l'action la plus sûre : elle restaure un état connu et fonctionnel.
