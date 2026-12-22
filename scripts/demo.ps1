# Scénario de soutenance : « panne imminente du Customer Service ».
# La panne s'installe PROGRESSIVEMENT (comme en production) : la latence grimpe,
# le CPU sature, puis les erreurs apparaissent. La plateforme doit la voir venir.
# Usage : powershell -ExecutionPolicy Bypass -File scripts\demo.ps1
$svc = "http://localhost:8001"
function Step($text) { Write-Host "`n[$(Get-Date -Format HH:mm:ss)] $text" -ForegroundColor Cyan }

# En mode Kubernetes : on simule d'abord le déploiement d'une nouvelle version (1.1)
# du Customer Service. C'est elle qui sera "coupable" et qu'on pourra annuler (rollback).
$k8s = (kubectl config get-contexts -o name 2>$null) -contains "kind-aiops"
if ($k8s) {
    Step "Déploiement de la version 1.1 du customer-service (Kubernetes)"
    # (patch lu depuis un fichier : PowerShell 5.1 abîme les guillemets JSON passés en argument)
    kubectl --context kind-aiops -n crm patch deployment customer-service --type merge --patch-file k8s/patch-v1.1.json
    kubectl --context kind-aiops -n crm rollout status deployment/customer-service --timeout=120s
    Start-Sleep 20
}

Invoke-RestMethod -Method Post "$svc/chaos/reset" | Out-Null
Step "Phase 1 : saturation CPU qui s'installe"
Invoke-RestMethod -Method Post "$svc/chaos/cpu?seconds=600" | Out-Null

foreach ($latency in 0.4, 0.8, 1.2, 1.6) {
    Step "La latence monte : $latency s  (l'Anomaly Agent analyse la tendance...)"
    Invoke-RestMethod -Method Post "$svc/chaos/latency?seconds=$latency" | Out-Null
    Start-Sleep 30
}

Step "Phase 2 : la panne est là (latence 2,8 s, erreurs 18 %)"
Invoke-RestMethod -Method Post "$svc/chaos/latency?seconds=2.8" | Out-Null
Invoke-RestMethod -Method Post "$svc/chaos/errors?rate=0.18" | Out-Null

Step "À vous : ouvrez http://localhost:8010/ui et validez (ou rejetez) l'action proposée par l'IA."
Write-Host "Suivi en direct : docker compose logs -f orchestrator maintenance-agent" -ForegroundColor Yellow
Write-Host "Pour arrêter la panne sans l'IA : Invoke-RestMethod -Method Post $svc/chaos/reset" -ForegroundColor DarkGray
