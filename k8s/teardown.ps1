# Retour au mode Docker Compose : supprime le cluster kind et relance le CRM dans Compose.
$kind = (Get-Command kind -ErrorAction SilentlyContinue).Source
if (-not $kind) { $kind = "$HOME\bin\kind.exe" }
& $kind delete cluster --name aiops
docker compose up -d --remove-orphans
