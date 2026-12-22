---
title: Lenteur d'une dépendance (base de données, API externe)
action: none
---
Symptômes : latence élevée sur plusieurs services en même temps, CPU faible (le service attend), pas d'erreurs ou des timeouts.
Cause probable : une dépendance commune (base de données, réseau, API tierce) est lente ; le service lui-même n'est pas en cause.
Diagnostic : CPU bas + latence haute = le service attend. Si plusieurs services sont touchés en même temps, chercher la dépendance commune.
Action recommandée : NONE côté service (ni restart ni scale n'aideraient). Escalader vers l'équipe de la dépendance et surveiller.
