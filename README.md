# CRM AIOps — Plateforme d'administration et de maintenance intelligente d'un CRM Cloud Native

Le CRM (3 microservices FastAPI) est le « patient ». Le projet, c'est la plateforme qui le
**surveille** (Prometheus/Grafana), **détecte** les incidents et les anomalies (règles + Isolation Forest),
**diagnostique** les causes (RAG Qdrant + LLM Claude), **propose** une action, la fait **valider par un humain**,
l'**exécute** sur Kubernetes (restart / scale / rollback) et **rédige le rapport**.

Le dossier de soutenance complet se trouve dans [docs/RAPPORT-SOUTENANCE.md](docs/RAPPORT-SOUTENANCE.md).

> Projet réalisé à l'ENIT (module Services et administration des réseaux, décembre 2026), développé avec Claude Code.

## En résumé (English summary below)

```mermaid
flowchart LR
  CRM[3 microservices CRM] --> P[Prometheus / Grafana]
  P --> A[Anomaly Agent<br/>Isolation Forest]
  P --> AD[Admin Service<br/>règles, incidents]
  A -- Kafka --> O[Orchestrateur]
  AD -- Kafka --> O
  O --> D[Diagnosis Agent<br/>RAG Qdrant + Claude]
  D --> H{Validation humaine}
  H -- approuvée --> M[Maintenance Agent<br/>restart / scale / rollback]
  M --> V[Vérification du rétablissement<br/>et rapport]
```

- **Rien ne s'exécute sans accord humain.** L'orchestrateur propose, une personne valide, un autre agent exécute.
- **Le résultat est vérifié** à partir des métriques, 90 secondes après l'action. Sans effet, un nouveau diagnostic est lancé.
- **Deux modes de diagnostic.** Avec une clé API, Claude renvoie un diagnostic structuré. Sans clé, un moteur de règles
  utilise les mêmes métriques et le même RAG. Les rapports du dossier `reports/` ont été produits en mode règles.

**English:** a CRM made of three microservices is monitored by a chain of agents connected through Kafka. They detect
anomalies, diagnose the cause with RAG and Claude (or rules when no API key is set), propose an action, wait for human
approval, execute it, then check that the service has recovered.

## Démarrage rapide (mode Docker Compose)

```powershell
copy .env.example .env      # facultatif : ANTHROPIC_API_KEY=... pour le diagnostic par LLM
docker compose up -d --build
```

| URL | Rôle |
|---|---|
| http://localhost:8010/ui | Console AIOps : validation humaine des actions proposées par l'IA |
| http://localhost:8010/docs | API de l'Admin Service (incidents, tickets, KPI, rapports) |
| http://localhost:3000 | Grafana (admin / admin), dashboard « CRM » |
| http://localhost:9090 | Prometheus |
| http://localhost:8020/anomalies | Verdicts de l'Anomaly Agent |
| http://localhost:8030/docs | Diagnosis Agent (RAG + LLM) |
| http://localhost:6333/dashboard | Qdrant (base vectorielle) |
| http://localhost:8001/docs ... 8003 | Microservices du CRM (+ endpoints de chaos) |

## Mode Kubernetes (cluster kind)

```powershell
powershell -ExecutionPolicy Bypass -File k8s\setup.ps1      # crée le cluster, déploie le CRM, bascule la plateforme
powershell -ExecutionPolicy Bypass -File k8s\teardown.ps1   # retour au mode Compose
```

## Scénario de démonstration

```powershell
powershell -ExecutionPolicy Bypass -File scripts\demo.ps1
```
puis suivre l'orchestrateur : `docker compose logs -f orchestrator maintenance-agent`.

## Structure

```
services/
  customer-service, sales-service, order-service   CRM (FastAPI + /metrics + chaos)
  admin-service       registre, état, incidents, tickets, KPI, rapports, validation humaine, console /ui
  anomaly-agent       Isolation Forest + prédiction de panne (scikit-learn)
  diagnosis-agent     RAG (fastembed + Qdrant) + LLM (Claude) ; runbooks dans knowledge/
  maintenance-agent   exécute restart / scale / rollback (API Kubernetes ou Docker)
  orchestrator        enchaîne les agents à partir des événements Kafka
  loadgen             trafic utilisateur simulé
monitoring/           configuration Prometheus + dashboard Grafana provisionné
k8s/                  cluster kind + manifests du CRM + scripts de bascule
reports/              rapports d'incident générés automatiquement
```

## Tests

```bash
pip install pytest -r services/anomaly-agent/requirements.txt
cd services/anomaly-agent && pytest -q
```

Les tests unitaires couvrent la détection d'anomalies et les règles de surveillance. GitHub Actions les lance à chaque
push, puis construit les images Docker.

## Limites

- Projet de cours, testé avec un trafic simulé et des pannes injectées, pas en production.
- Les mots de passe `admin` du fichier Compose servent uniquement à la démonstration locale.
- Les diagnostics n'ont pas encore été évalués sur un jeu d'incidents annotés.
