# Administration et maintenance intelligente d'un CRM Cloud Native

**Dossier de soutenance** — Module *Services et administration des réseaux*
Auteur : Maher Ben Aicha — Décembre 2026

---

## 1. Problématique et objectif

Une application Cloud Native est découpée en dizaines de microservices. Quand l'un d'eux ralentit,
l'administrateur doit, dans l'urgence : **voir** le problème, **comprendre** sa cause, **choisir** la bonne
correction, l'**appliquer** sans casser autre chose, puis **documenter** l'intervention. C'est lent,
répétitif et dépendant de l'expérience de la personne d'astreinte.

L'objectif du projet est de construire une **plateforme d'administration et de maintenance** qui fait passer
l'exploitation d'un mode **réactif** (on subit la panne) à un mode **intelligent, prédictif et
progressivement autonome** (AIOps) :

> observer → détecter → prédire → diagnostiquer → proposer → **faire valider par un humain** → exécuter → vérifier → documenter.

Le CRM n'est pas l'objet du projet : c'est le **« patient »** que la plateforme surveille et soigne.

---

## 2. Architecture générale

```mermaid
flowchart LR
  subgraph CRM["CRM (le patient) — Kubernetes"]
    C[customer-service]
    S[sales-service]
    O[order-service]
  end
  L[loadgen<br/>trafic simulé] --> CRM
  P[(Prometheus)] -- scrape /metrics --> CRM
  G[Grafana] --> P

  A[Admin Service<br/>FastAPI + PostgreSQL] -- PromQL --> P
  AN[Anomaly Agent<br/>Isolation Forest] -- PromQL --> P
  K{{Kafka}}

  A -- incidents, statuts --> K
  AN -- anomalies, pannes prédites --> K
  K --> OR[AI Orchestrator]
  OR -- /diagnose --> D[Diagnosis Agent<br/>RAG + LLM]
  D --> Q[(Qdrant)]
  D -- Claude API --> LLM((LLM))
  OR -- proposition --> A
  H[/Administrateur<br/>console /ui/] -- valide --> A
  A -- action.approved --> K
  K --> M[Maintenance Agent]
  M -- restart / scale / rollback --> KAPI[API Kubernetes]
  KAPI --> CRM
  OR -- rapport + apprentissage --> D
```

### 2.1 Les composants

| Composant | Technologie | Rôle |
|---|---|---|
| CRM : customer, sales, order | FastAPI, Pydantic | Microservices métier ; exposent `/metrics` et des endpoints de **chaos** pour simuler des pannes |
| Supervision | Prometheus, Grafana | Collecte des métriques toutes les 5 s ; dashboard provisionné « as code » |
| **Admin Service** | FastAPI, SQLAlchemy 2, PostgreSQL 16 | Registre des services, état UP/DEGRADED/DOWN, incidents, tickets, affectation, KPI, rapports, **validation humaine**, console web |
| Bus d'événements | Kafka 3.8 (mode KRaft) | Découple les agents : chacun publie / s'abonne sans connaître les autres |
| **Anomaly Agent** | scikit-learn (Isolation Forest), NumPy | Détection d'anomalies multivariée + **prédiction de panne** par tendance |
| **Diagnosis Agent** | Qdrant, fastembed, Claude (API Anthropic) | **RAG** : retrouve runbooks et incidents passés, puis le LLM produit un diagnostic structuré |
| **Maintenance Agent** | Client Python Kubernetes | Exécute **uniquement** les actions validées : restart, scale, rollback |
| **AI Orchestrator** | Python, Kafka consumer | Enchaîne les agents à partir des événements (workflow d'agents) |
| Exécution | Kubernetes (cluster kind) | Héberge le CRM ; Deployments versionnés, probes, rolling update |
| Génération de trafic | Python, httpx | ≈ 6 requêtes/s pour que les métriques aient un sens |

Au total, 9 services applicatifs et environ 2 700 lignes de Python, conteneurisés et lancés avec une seule
commande (`docker compose up -d`).

### 2.2 Principes de conception

1. **Séparation des responsabilités** : l'orchestrateur *propose*, l'humain *décide*, le Maintenance Agent
   *exécute*. Aucun composant d'IA n'a directement les droits sur l'infrastructure.
2. **Événementiel** : tout passe par Kafka. On ajoute un nouvel agent sans modifier les autres : il
   s'abonne simplement aux topics qui l'intéressent.
3. **Dégradation gracieuse** : sans clé LLM, le diagnostic passe en mode « règles ». Sans Kafka,
   l'Admin Service continue de fonctionner. Si Prometheus est injoignable, la boucle de surveillance
   réessaie au tour suivant.
4. **Tout est code** : dashboards Grafana, topics Kafka, manifests Kubernetes, runbooks, CI.

---

## 3. Le CRM « patient »

Trois microservices FastAPI (ports 8001 à 8003) avec validation Pydantic (`EmailStr`, montants > 0,
statuts contraints par `Literal`). Chacun contient deux middlewares :

- **Métriques** : `http_requests_total{service,method,path,status}` (compteur) et
  `http_request_duration_seconds` (histogramme). Le label `path` est le *modèle* de route (`/customers/{id}`)
  et non l'URL réelle, pour éviter l'explosion du nombre de séries.
- **Chaos** : `POST /chaos/latency?seconds=`, `/chaos/errors?rate=`, `/chaos/cpu?seconds=` et `/chaos/reset`.
  Ces endpoints rendent les pannes **reproductibles** pendant la démonstration. `/metrics` et `/docs` en sont
  exemptés, pour que la supervision continue de voir le service malade.

---

## 4. Supervision : Prometheus et Grafana

Prometheus fonctionne en mode **pull** : toutes les 5 s, il interroge `/metrics` sur chaque cible. Chaque cible
porte un label `service`, y compris pour la métrique `up` (0 = injoignable).

| KPI | Requête PromQL |
|---|---|
| Disponibilité | `up{job="crm"}` ; sur une période : `avg_over_time(up{job="crm"}[24h])` |
| Latence p95 | `histogram_quantile(0.95, sum by (le, service) (rate(http_request_duration_seconds_bucket[1m])))` |
| Taux d'erreur | `sum by (service)(rate(http_requests_total{status=~"5.."}[1m])) / sum by (service)(rate(http_requests_total[1m]))` |
| CPU | `rate(process_cpu_seconds_total[1m]) * 100` |
| Mémoire | `process_resident_memory_bytes / 1024 / 1024` |

Le dashboard Grafana `crm-health` est **provisionné** (fichier JSON versionné). Il affiche la disponibilité,
le CPU, la mémoire, la latence p95, les erreurs et les requêtes par seconde, ainsi que deux panneaux IA :
le **score d'anomalie** et le **délai avant la panne prédite**.

---

## 5. Admin Service : les 8 fonctionnalités du cahier des charges

| # | Fonctionnalité demandée | Réalisation |
|---|---|---|
| 1 | Enregistrer les microservices | `POST/GET/DELETE /services`. La suppression est refusée (409) si des incidents sont liés |
| 2 | Afficher leur état | `GET /status` ; état recalculé toutes les 15 s par une tâche de fond : UP, DEGRADED, DOWN ou UNKNOWN |
| 3 | Collecter les métriques | `monitoring.py` interroge l'API HTTP de Prometheus (5 KPI par service) |
| 4 | Détecter les incidents | `watcher.py` ouvre l'incident, l'**escalade** si la sévérité monte et le **résout** au retour à UP |
| 5 | Créer des tickets | `POST /incidents/{id}/tickets` ; l'incident passe automatiquement en INVESTIGATING |
| 6 | Affecter aux admins | `POST /tickets/{id}/assign` : sans `admin_id`, affectation à l'**admin le moins chargé** |
| 7 | Opérations contrôlées | Propositions IA → validation humaine → exécution Kubernetes (section 8) |
| 8 | Rapports d'intervention | `GET /incidents/{id}/report?format=markdown`, plus archivage automatique dans `reports/` |

### 5.1 Règles de détection et classification

| Condition (Prometheus) | État | Sévérité de l'incident |
|---|---|---|
| `up == 0` | DOWN | **CRITICAL** |
| erreurs 5xx > 10 % | DEGRADED | **MAJOR** |
| latence p95 > 2 s | DEGRADED | **MINOR** |
| sinon | UP | — |

Chaque incident garde une **photo des métriques** (`metrics_snapshot`, JSON) au moment de la détection.
Le rapport et le diagnostic IA s'en servent.

### 5.2 Machines à états

Les transitions sont contrôlées par l'API. Une transition interdite renvoie **409 Conflict**.

```
Incident : OPEN ──► INVESTIGATING ──► RESOLVED        (RESOLVED est définitif)
Ticket   : OPEN ──► ASSIGNED ──► IN_PROGRESS ──► DONE (success = vrai/faux + compte rendu)
Action IA: PENDING ──► APPROVED ──► EXECUTED | FAILED
                  └──► REJECTED
```

### 5.3 Modèle de données (PostgreSQL)

`services` 1—n `incidents` 1—n `tickets` n—1 `admins` ; `incidents` 1—n `action_proposals`
(avec le diagnostic IA complet en JSON, la décision, l'admin qui a décidé, le ticket créé et le résultat
d'exécution).

### 5.4 KPI (`GET /kpis?hours=24`)

| KPI | Calcul |
|---|---|
| Availability | moyenne de `up` sur la période (Prometheus) |
| MTTR | moyenne de (`resolved_at` − `detected_at`) des incidents résolus |
| MTTF | (temps observé − temps en panne) / nombre d'incidents |
| Response Time | latence p95 actuelle |
| Error Rate, CPU, Memory | valeurs actuelles (Prometheus) |
| Change Failure Rate | interventions en échec / interventions terminées |

Chaque action exécutée par l'IA crée un **ticket** clôturé avec `success` vrai ou faux. Les actions
automatiques comptent donc dans le Change Failure Rate, comme les interventions humaines.

---

## 6. Bus d'événements : Kafka

Kafka tourne en mode **KRaft** (sans ZooKeeper) sur un seul nœud, avec deux listeners : `kafka:9092` pour
les conteneurs et `localhost:9094` pour le poste hôte. Les topics sont créés explicitement par un conteneur
`kafka-init`, car l'auto-création est désactivée : une faute de frappe ne crée pas de topic fantôme.

| Topic (3 partitions) | Producteur | Événements |
|---|---|---|
| `aiops.service-status` | Admin Service | `status.changed` |
| `aiops.incidents` | Admin Service | `incident.opened`, `incident.escalated`, `incident.investigating`, `incident.resolved` |
| `aiops.anomalies` | Anomaly Agent | `anomaly.detected`, `failure.predicted` |
| `aiops.actions` | Admin Service | `action.proposed`, `action.approved`, `action.rejected`, `action.executed` |

**Choix importants :**

- La **clé** de chaque message est le nom du service. Tous les événements d'un service vont donc dans la même
  partition, et Kafka garantit leur **ordre** (« ouvert » est toujours lu avant « résolu »).
- Les événements sont publiés **après** le `commit` en base : Kafka n'annonce jamais un incident qui
  n'existe pas.
- Le producer est configuré avec `acks=all` et `enable.idempotence=true` : pas de perte et pas de doublon
  en cas de nouvel essai.
- Le Maintenance Agent valide son offset **après** l'exécution (`enable.auto.commit=false`) et démarre en
  `latest` : il ne rejoue jamais une vieille action au redémarrage.

---

## 7. La partie IA

### 7.1 Anomaly Agent : détection (Isolation Forest) et prédiction

Toutes les 15 s, pour chaque service, l'agent récupère dans Prometheus (`query_range`) l'**heure écoulée**
de 5 variables : latence p95, taux d'erreur, requêtes/s, CPU et mémoire.

**Isolation Forest** (Liu et al., 2008) est un algorithme **non supervisé** : il n'a pas besoin
d'exemples de pannes étiquetées, que l'on n'a pas. Il construit des arbres qui coupent les données au
hasard. Un point **anormal** est isolé en **peu de coupures**, alors qu'un point normal, noyé dans la masse,
en demande beaucoup. Le score obtenu vaut environ 0,5 pour un point normal et se rapproche de 1 pour une
anomalie.

- Le modèle est **réentraîné à chaque cycle** sur l'historique récent, sans la dernière minute. Il s'adapte
  donc au rythme normal de chaque service (fenêtre glissante).
- Il est **multivarié** : il détecte des combinaisons inhabituelles même si aucun seuil n'est dépassé.
- **Explicabilité** : l'agent indique les métriques les plus déviantes (z-score par rapport à la moyenne
  habituelle).

**Prédiction de panne** : une droite de régression sur les 2 dernières minutes est prolongée de 5 minutes.
Si elle franchit un seuil critique (latence 2 s, erreurs 10 %, CPU 90 %), l'agent publie
`failure.predicted` avec le délai estimé. Exemple réel : *« latence 1,6 s, tendance +0,74 s/min, seuil de
2 s franchi dans environ 32 s »*.

Tests unitaires (`test_detector.py`) : comportement normal = NORMAL ; scénario du sujet (CPU 92 %,
latence 2,8 s, erreurs 18 %) = ANOMALY, avec latence et erreurs comme causes ; latence en hausse
= panne prédite avant le seuil.

### 7.2 Diagnosis Agent : RAG + LLM

Le **RAG** (Retrieval-Augmented Generation) donne au LLM la **mémoire de l'équipe** au lieu de le laisser
deviner.

1. **Base de connaissances** (`knowledge/*.md`) : 6 runbooks rédigés comme le ferait une équipe SRE
   (latence, saturation CPU, erreurs 5xx après déploiement, service DOWN, fuite mémoire, dépendance lente).
   Chacun contient les symptômes, la cause, la méthode de diagnostic et l'action recommandée.
2. **Embeddings** : chaque texte devient un vecteur de 384 dimensions, calculé par le modèle multilingue
   `paraphrase-multilingual-MiniLM-L12-v2`, exécuté localement en ONNX (fastembed, sans GPU). Le modèle est
   téléchargé **pendant le build** de l'image.
3. **Qdrant** stocke les vecteurs dans deux collections : `runbooks` et `incidents` (les incidents passés
   résolus, avec les actions qui ont **réussi ou échoué**).
4. **Recherche sémantique** : la requête « *beaucoup d'erreurs 500 depuis la mise en production* » retrouve le
   runbook « *Pic d'erreurs HTTP 5xx après un déploiement* » (similarité 0,49), alors qu'ils n'ont presque
   aucun mot en commun.
5. **Génération** : le LLM (Claude, `claude-opus-5-5`) reçoit l'incident, ses métriques, l'avis de
   l'Anomaly Agent et les documents retrouvés. Il répond dans un **format JSON imposé** (*structured output*
   validé par un modèle Pydantic) : `probable_cause`, `explanation`, `confidence`,
   `recommended_action ∈ {restart, scale, rollback, none}`, `replicas`, `justification` et `sources`.
   L'orchestrateur exploite donc la réponse **sans analyser de texte libre**.
6. **Apprentissage continu** : à chaque incident résolu, l'orchestrateur appelle `/learn`. L'incident et le
   résultat des actions rejoignent la collection `incidents`. Une action qui a échoué sur un incident
   similaire n'est plus recommandée.
7. **Mode dégradé** : sans clé API, ou si le LLM est indisponible ou refuse, un moteur de règles s'appuie
   sur les mêmes signaux et le même RAG. La réponse indique le mode utilisé (`llm` ou `rules`).

### 7.3 Maintenance Agent : exécution contrôlée

L'agent n'écoute **que** `action.approved`. Une action non validée ne peut donc pas être exécutée.

| Action | Implémentation Kubernetes | Équivalent kubectl |
|---|---|---|
| restart | modification de l'annotation `restartedAt` du modèle de pod, ce qui provoque un rolling update sans coupure | `kubectl rollout restart` |
| scale | `patch_namespaced_deployment_scale` (1 → 3 réplicas) | `kubectl scale` |
| rollback | recherche du ReplicaSet de la révision précédente, puis remplacement du modèle de pod (JSON Patch) | `kubectl rollout undo` |

Après chaque action, l'agent **attend la fin du rollout** (pods prêts) et renvoie le résultat à l'Admin
Service, qui clôture le ticket. En mode Docker Compose, seul `restart` est possible ; `scale` et `rollback`
échouent proprement, avec un message explicite.

### 7.4 AI Orchestrator : le workflow d'agents

| Événement reçu | Réaction |
|---|---|
| `failure.predicted` | ouvre un incident **prédictif** (`POST /incidents`) alors que le service est encore UP |
| `incident.opened` / `escalated` | appelle le Diagnosis Agent, puis crée une **proposition d'action** en attente de validation |
| `action.approved` / `rejected` | journalise la décision humaine |
| `action.executed` | **vérifie le rétablissement 90 s plus tard** à partir des métriques réelles. Si l'action est sans effet, le ticket passe en échec (Change Failure Rate) et un **nouveau diagnostic** est lancé, sans l'action déjà tentée |
| `incident.resolved` | **apprentissage** (RAG), puis **rapport automatique** dans `reports/incident-XXXX.md` |

**Boucle fermée.** Le succès technique d'une action (« 3/3 pods prêts ») ne prouve pas que le problème est
réglé. L'orchestrateur juge donc le résultat sur les **métriques réelles** : sans rétablissement, l'action est
comptée en échec et l'IA cherche une autre hypothèse. Deux autres règles complètent ce mécanisme : un
nouveau diagnostic **remplace** une proposition encore en attente (la situation a évolué), et une proposition
devient **obsolète** si le service se rétablit avant la décision humaine.

### 7.5 Validation humaine (human-in-the-loop)

La console `http://localhost:8010/ui` affiche les services, les incidents récents et surtout les
**actions proposées par l'IA**, avec la cause, la confiance, le raisonnement et les sources. L'administrateur
**approuve** ou **rejette**, avec un commentaire facultatif. Sa décision est tracée : qui a décidé, quand,
et pourquoi.

> **Pourquoi ne pas tout automatiser ?** Un LLM peut se tromper ou halluciner. Une action de production
> (rollback, redémarrage) a un impact métier. La validation humaine garde la **responsabilité** chez
> l'administrateur. Les décisions et les résultats tracés permettront plus tard d'autonomiser
> **progressivement** les actions dont le taux de réussite est prouvé (par exemple, un restart validé
> 20 fois sans échec).

---

## 8. Kubernetes

Le cluster est créé avec **kind** (Kubernetes in Docker : chaque nœud est un conteneur). Le script
`k8s/setup.ps1` effectue toute la bascule :

1. Construction des images et création du cluster `aiops` (`k8s/kind-config.yaml`). Les NodePorts
   30001 à 30003 sont publiés sur les ports 8001 à 8003 : les commandes de démonstration ne changent pas.
2. `kind load docker-image` : les images sont injectées dans le nœud, sans registre.
3. `kubectl apply -f k8s/crm.yaml` : namespace `crm`, un **Deployment** et un **Service NodePort** par
   microservice.
4. La plateforme est relancée avec `docker-compose.k8s.yml` : Prometheus, le générateur de trafic et le
   Maintenance Agent rejoignent le réseau Docker `kind`, et le Maintenance Agent utilise le kubeconfig
   interne (`EXECUTOR=kubernetes`).

Points clés des manifests :

- `revisionHistoryLimit: 5` : les anciennes versions sont conservées, ce qui rend le **rollback** possible.
- `RollingUpdate` avec `maxUnavailable: 0` : les mises à jour et les redémarrages se font **sans coupure**.
- **readinessProbe** et **livenessProbe** en **TCP**. Kubernetes gère seul les pannes franches (processus
  mort), et la plateforme AIOps gère les pannes subtiles (lenteur, erreurs). Des sondes HTTP auraient
  faussé les métriques : leurs appels réussis diluaient le taux d'erreur (6,9 % mesuré au lieu de 18 %).
- `resources.requests/limits` (CPU et mémoire) : indispensables pour l'ordonnancement et pour éviter qu'un
  pod emballé n'affame les autres.

---

## 9. Scénario de démonstration : « panne imminente du Customer Service »

Commande : `scripts\demo.ps1`. Suivi en direct : `docker compose logs -f orchestrator maintenance-agent`,
le dashboard Grafana et la console `/ui`.

| Étape du sujet | Ce qui se passe dans la plateforme |
|---|---|
| 0. (préparation) | Déploiement de la version **1.1** du customer-service (révision 2 du Deployment) |
| 1. Prometheus collecte | Scrape toutes les 5 s ; le trafic simulé alimente les métriques |
| 2. Un modèle ML détecte | CPU saturé, latence qui grimpe de 0,4 à 1,6 s : l'Isolation Forest signale l'anomalie et la **tendance prédit le franchissement de 2 s** |
| 3. Kafka publie | `failure.predicted` sur `aiops.anomalies` |
| 4. L'orchestrateur déclenche | Incident **prédictif** ouvert, puis appel du Diagnosis Agent |
| 5. LLM + RAG | Runbooks et incidents passés retrouvés dans Qdrant, diagnostic structuré |
| 6. Proposition | Une action (par exemple **rollback** vers la 1.0) est proposée, en attente de validation |
| 7. L'admin valide | Clic sur « Approuver » dans `/ui` : un ticket est créé au nom de l'admin |
| 8. Kubernetes corrige | Le Maintenance Agent effectue le rollback de la révision 2 vers la 1 et attend les pods prêts |
| 9. Vérification | 90 s après chaque action, l'orchestrateur vérifie le rétablissement sur les métriques. Une action sans effet entraîne un nouveau diagnostic. L'Admin Service repasse le service UP et résout l'incident |
| 10. Rapport | `reports/incident-XXXX.md` est généré, et l'incident est mémorisé dans Qdrant |

### Résultats obtenus lors des tests

**Test final sur Kubernetes (incident #11, rapport `reports/incident-0011.md`).** Journal réel de
l'orchestrateur, résumé :

```
15:57  déploiement de la version 1.1 du customer-service (révision 3)
15:58  CPU 45 % en hausse de 18 %/min
       🔮 panne IMMINENTE prédite : seuil CPU de 90 % franchi dans ~216 s
       → incident prédictif #11 ouvert (MINOR), alors que le service est encore UP
       🧠 diagnostic (RAG) : « Latence élevée sur un microservice » → SCALE proposé
16:00  la panne s'installe : latence p95 2,9 s, CPU 100 %, erreurs 14 % → incident escaladé en MAJOR
       🧠 nouveau diagnostic → la proposition en attente est remplacée
16:04  👍 SCALE approuvé par Maher → ✅ « 1 -> 3 réplicas, 3/3 pods prêts » (Kubernetes)
16:06  🔎 vérification à +90 s : service toujours DEGRADED → action SANS EFFET (ticket en échec)
       🧠 nouveau diagnostic sans le scale : « Pic d'erreurs 5xx après un déploiement » → ROLLBACK
16:07  👍 ROLLBACK approuvé par Sarra → ✅ « révision 3 -> 2 (version 1.0), 3/3 pods prêts »
16:08  service UP → incident résolu → 📄 rapport généré + incident mémorisé dans Qdrant
16:09  ✅ rétablissement vérifié après le rollback
```

Ce test montre la valeur de la **vérification en boucle fermée**. Le scale était une bonne hypothèse
(saturation CPU), mais ajouter des pods ne répare pas un pod malade, et la version 1.1 était en cause.
La plateforme l'a constaté seule et a proposé l'action suivante. Le temps total (10 min 20 s) inclut les
délais de décision humaine et les fenêtres de mesure de Prometheus (1 min).

Autre test : 18 % d'erreurs injectées sur le customer-service (incident #12). Un rollback est proposé
directement. La panne cesse avant la décision humaine, donc l'incident est résolu automatiquement et la
proposition marquée « obsolète ».

Tests unitaires : **9 sur 9** réussis (5 sur le calcul de l'état et de la sévérité, 4 sur l'Anomaly Agent).

Test en mode Docker Compose (incident #6, 50 % d'erreurs injectées sur order-service) :
incident MAJOR détecté, diagnostic « *Pic d'erreurs HTTP 5xx après un déploiement* » (RAG, mode règles),
ROLLBACK proposé puis approuvé, échec propre (« non supporté en mode Docker »), ticket clôturé en échec
(Change Failure Rate), puis résolution après réparation manuelle et rapport généré.
**Temps de réparation : 1 min 45 s.**

---

## 10. Correspondance avec le cahier des charges

| Exigence | Statut | Où |
|---|---|---|
| 8 fonctionnalités d'administration | ✅ | Admin Service |
| 8 KPI (Availability, MTTR, MTTF, Response Time, Error Rate, CPU, Memory, CFR) | ✅ | `GET /kpis`, Grafana |
| FastAPI (AI Administration API) | ✅ | tous les services |
| Moteur IA Python / ML | ✅ | Anomaly Agent (scikit-learn) |
| LLM | ✅ | Diagnosis Agent (Claude, sortie structurée) |
| Base vectorielle Qdrant | ✅ | runbooks + incidents passés |
| Kafka | ✅ | 4 topics, 11 types d'événements |
| Orchestrateur d'agents | ✅ | AI Orchestrator |
| Exécution via l'API Kubernetes | ✅ | Maintenance Agent (restart / scale / rollback) |
| Validation humaine + rapport automatique | ✅ | console `/ui`, `reports/` |
| Agents Monitoring / Diagnosis / Maintenance | ✅ | Admin Service + Anomaly Agent / Diagnosis / Maintenance |
| Agent Optimization (pods / charge) | 🟡 partiel | action `scale` recommandée par le diagnostic |
| Agents Security, Data Quality | ❌ | perspectives (section 11) |
| Dapr (service invocation) | ❌ | remplacé par HTTP direct + Kafka (choix justifié ci-dessous) |
| CI/CD | ✅ (CI) | `.github/workflows/ci.yml` : lint, tests unitaires, build des 9 images |

**Pourquoi pas Dapr ?** Dapr ajoute un *sidecar* par service (invocation, pub/sub, retries). Sur un poste
étudiant qui fait déjà tourner une vingtaine de conteneurs, ce coût n'apportait pas de fonctionnalité
nouvelle à la démonstration : Kafka assure le pub/sub, et le DNS de Docker et de Kubernetes assure
l'invocation. Le code est structuré pour qu'un passage à Dapr ne touche que les adresses des appels.

---

## 11. Difficultés rencontrées et solutions

| Problème | Cause | Solution |
|---|---|---|
| Le cluster kind ne démarre pas (`kubeadm init` échoue) | Docker Desktop (WSL2) de ce poste utilise les **cgroups v1**, que les kubelet récents refusent par défaut | Patch kubeadm `failCgroupV1: false` dans `k8s/kind-config.yaml` |
| Les NodePorts ne répondent pas (« empty reply ») | `sessionAffinity: ClientIP` exige le module noyau `xt_recent`, absent du noyau WSL2 : kube-proxy échoue alors pour **tous** les services | Suppression de l'affinité de session |
| Taux d'erreur mesuré à 6,9 % au lieu de 18 % | Les sondes HTTP de Kubernetes (`/docs`, toutes les 5 s) comptaient comme du trafic réussi | Sondes TCP |
| Après la bascule vers Kubernetes, l'Anomaly Agent n'apprenait plus | Le label `instance` change : deux séries par service, la plus ancienne était parfois retenue | Agrégation `avg by (service)` dans toutes les requêtes PromQL |
| Une simple anomalie bloquait l'alerte de prédiction | Délai anti-spam commun à tous les types d'alerte | Un délai par type d'événement ; la prédiction est prioritaire |
| Le scale « réussi » ne réparait rien | Succès technique ≠ rétablissement | Vérification en boucle fermée et nouveau diagnostic (section 7.4) |
| Le JSON passé à `kubectl patch` était refusé | PowerShell 5.1 abîme les guillemets dans les arguments des programmes externes | `--patch-file k8s/patch-v1.1.json` |

## 12. Limites et perspectives

| Limite actuelle | Amélioration envisagée |
|---|---|
| Le Maintenance Agent utilise le kubeconfig administrateur du cluster | Créer un **ServiceAccount + Role RBAC** limité au namespace `crm` et aux verbes `patch`/`get` sur les Deployments (moindre privilège) |
| Isolation Forest réentraîné sur 1 h | Historique plus long (Prometheus remote storage) ; saisonnalité jour/semaine (Prophet, LSTM) |
| Données du CRM en mémoire | Base PostgreSQL par microservice |
| Prometheus collecte via le NodePort, donc un pod différent à chaque fois quand il y a plusieurs réplicas | Prometheus dans le cluster avec découverte de service (`kubernetes_sd_configs`) pour collecter **chaque pod** |
| Pas de logs ni de traces dans le diagnostic | Loki (logs) et OpenTelemetry/Jaeger (traces distribuées) fournis au LLM |
| Agents Security et Data Quality absents | Security : détection d'activité anormale par compte (Isolation Forest sur les accès) ; Data Quality : doublons clients par similarité d'embeddings dans Qdrant |
| Autonomie nulle (tout est validé) | Politique d'**autonomie progressive** : exécution automatique des actions à faible risque dont le taux de succès est prouvé |
| Pas d'Alembic | Migrations de schéma versionnées |

---

## 13. Questions probables du jury

**Pourquoi Isolation Forest plutôt qu'un seuil ?**
Un seuil ne voit qu'une métrique à la fois et doit être réglé à la main. Isolation Forest est
**non supervisé** (pas besoin de pannes étiquetées), **multivarié** (« CPU normal mais latence haute avec un
trafic bas » est anormal) et rapide. Les seuils restent utilisés pour l'état officiel UP/DEGRADED/DOWN :
les deux approches se complètent.

**Comment évitez-vous qu'un LLM qui hallucine casse la production ?**
Trois garde-fous : (1) sa sortie est **contrainte** à un schéma JSON, avec une action prise dans une liste
fermée de 4 valeurs ; (2) un **humain valide** chaque action ; (3) le Maintenance Agent n'accepte que les
événements `action.approved` émis par l'Admin Service après la validation.

**Pourquoi Kafka et pas des appels HTTP entre agents ?**
Le découplage : l'Admin Service ne connaît ni l'orchestrateur ni les agents. Kafka **conserve** les
événements : un agent redémarré reprend à son offset. Les partitions et les clés garantissent l'ordre par
service.

**Qu'apporte le RAG par rapport au LLM seul ?**
Le LLM ne connaît ni nos procédures ni notre historique. Le RAG lui fournit les runbooks de l'équipe et
les incidents passés, avec ce qui a marché et ce qui a échoué. Le diagnostic est plus pertinent,
**traçable** (champ `sources`) et s'améliore à chaque incident résolu.

**Comment mesurez-vous l'efficacité de la plateforme ?**
Avec les KPI : le **MTTR** baisse grâce au diagnostic immédiat ; la **prédiction** permet d'ouvrir l'incident
avant la panne ; le **Change Failure Rate** mesure la qualité des actions proposées par l'IA, puisque chaque
action donne un ticket clôturé en succès ou en échec.

**Et si l'action proposée par l'IA ne marche pas ?**
C'est arrivé pendant le test final : le scale n'a rien réparé. La vérification sur métriques l'a détecté, le
ticket est passé en échec (ce qui pèse sur le Change Failure Rate), et le diagnostic suivant a exclu le scale
et proposé le rollback, qui a fonctionné. L'échec est aussi mémorisé dans Qdrant pour les incidents
similaires.

**Que se passe-t-il si l'IA tombe en panne ?**
La plateforme reste utilisable. La détection par seuils, les incidents, les tickets, les KPI et les rapports
ne dépendent pas de l'IA. Sans LLM, le diagnostic passe en mode règles.

---

## Annexes

### A. Lancer le projet

```powershell
docker compose up -d --build                                  # mode Docker Compose
powershell -ExecutionPolicy Bypass -File k8s\setup.ps1        # mode Kubernetes
powershell -ExecutionPolicy Bypass -File scripts\demo.ps1     # scénario de démonstration
```

Diagnostic par LLM : créer un fichier `.env` avec `ANTHROPIC_API_KEY=...`, puis exécuter
`docker compose up -d diagnosis-agent`.

### B. Ports

| Port | Service | Port | Service |
|---|---|---|---|
| 8001–8003 | CRM | 8010 | Admin Service (`/docs`, `/ui`) |
| 8020 | Anomaly Agent | 8030 | Diagnosis Agent |
| 9090 | Prometheus | 3000 | Grafana |
| 9094 | Kafka (hôte) | 6333 | Qdrant |
| 5435 | PostgreSQL | | |
