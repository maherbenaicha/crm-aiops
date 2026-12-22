---
title: Service injoignable (DOWN)
action: restart
---
Symptômes : la cible Prometheus est DOWN (up = 0), aucune métrique, toutes les requêtes échouent.
Cause probable : le processus s'est arrêté (crash, OOMKilled, erreur au démarrage) ou le conteneur/pod a été supprimé.
Diagnostic : consulter les logs du conteneur et le nombre de redémarrages du pod. Un OOMKilled indique un manque de mémoire.
Action recommandée : RESTART du service. Kubernetes le fait automatiquement avec les liveness probes ; sinon redémarrer le pod. Si OOMKilled, augmenter la limite mémoire.
