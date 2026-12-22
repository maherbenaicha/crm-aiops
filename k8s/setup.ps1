# Bascule le CRM de Docker Compose vers Kubernetes (cluster kind "aiops").
# Usage (depuis le dossier crm-aiops) :  powershell -ExecutionPolicy Bypass -File k8s\setup.ps1
$ErrorActionPreference = "Continue"   # les erreurs sont gerees par Assert-Ok
$kind = (Get-Command kind -ErrorAction SilentlyContinue).Source
if (-not $kind) { $kind = "$HOME\bin\kind.exe" }
# Les commandes externes (docker, kind, kubectl) ne declenchent pas $ErrorActionPreference :
# on verifie leur code de retour apres chaque appel.
function Assert-Ok($what) { if ($LASTEXITCODE -ne 0) { Write-Host "ECHEC : $what" -ForegroundColor Red; exit 1 } }

Write-Host "1/6 Construction des images du CRM" -ForegroundColor Cyan
docker compose build customer-service sales-service order-service
Assert-Ok "build des images"

Write-Host "2/6 Arret du CRM Docker Compose (libere les ports 8001-8003)" -ForegroundColor Cyan
docker compose stop customer-service sales-service order-service loadgen

Write-Host "3/6 Creation du cluster kind 'aiops'" -ForegroundColor Cyan
if (-not (& $kind get clusters | Select-String -Quiet "^aiops$")) {
    & $kind create cluster --config k8s/kind-config.yaml
    Assert-Ok "creation du cluster"
}

Write-Host "4/6 Chargement des images dans le cluster (pas de registre necessaire)" -ForegroundColor Cyan
foreach ($svc in "customer-service", "sales-service", "order-service") {
    & $kind load docker-image "crm/${svc}:1.0" --name aiops
    Assert-Ok "chargement de $svc"
}

Write-Host "5/6 Deploiement du CRM" -ForegroundColor Cyan
kubectl --context kind-aiops apply -f k8s/crm.yaml
Assert-Ok "deploiement"
foreach ($svc in "customer-service", "sales-service", "order-service") {
    kubectl --context kind-aiops -n crm rollout status "deployment/$svc" --timeout=180s
    Assert-Ok "rollout de $svc"
}

Write-Host "6/6 Plateforme AIOps en mode Kubernetes" -ForegroundColor Cyan
# kubeconfig "interne" : adresse aiops-control-plane:6443, joignable depuis le reseau Docker kind
& $kind get kubeconfig --internal --name aiops | Out-File -Encoding ascii k8s/kubeconfig-internal
docker compose -f docker-compose.yml -f docker-compose.k8s.yml up -d --remove-orphans
Assert-Ok "demarrage de la plateforme"
kubectl --context kind-aiops -n crm get pods,svc
Write-Host "OK : le CRM tourne sur Kubernetes. Console : http://localhost:8010/ui" -ForegroundColor Green
