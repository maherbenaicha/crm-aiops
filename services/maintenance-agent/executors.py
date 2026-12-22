"""Exécution des actions de maintenance.

Deux "exécuteurs" interchangeables (même interface) :
- KubernetesExecutor : la cible de production. restart / scale / rollback sur
  les Deployments du namespace "crm", via l'API Kubernetes.
- DockerExecutor : mode Docker Compose. Seul restart est possible (Compose ne
  gère ni versions ni réplicas dynamiques) ; les autres actions échouent
  proprement avec un message explicite.
"""
import os
import time
from datetime import datetime, timezone


class ExecutionError(Exception):
    pass


class KubernetesExecutor:
    name = "kubernetes"

    def __init__(self, namespace: str = "crm"):
        from kubernetes import client, config
        config.load_kube_config(os.getenv("KUBECONFIG", "/kube/config"))
        self.api = client.ApiClient()
        self.apps = client.AppsV1Api(self.api)
        self.ns = namespace

    def _wait_rollout(self, deployment: str, timeout: int = 180) -> str:
        """Attend que tous les pods de la nouvelle version soient prêts."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            d = self.apps.read_namespaced_deployment(deployment, self.ns)
            s, want = d.status, d.spec.replicas
            if (d.metadata.generation <= (s.observed_generation or 0)
                    and (s.updated_replicas or 0) == want and (s.available_replicas or 0) == want
                    and (s.replicas or 0) == want):
                return f"{want}/{want} pod(s) prêts"
            time.sleep(3)
        raise ExecutionError(f"rollout de {deployment} non terminé après {timeout} s")

    def restart(self, deployment: str, **_) -> str:
        # Équivalent de "kubectl rollout restart" : changer une annotation du modèle
        # de pod force Kubernetes à recréer les pods un par un (sans coupure).
        now = datetime.now(timezone.utc).isoformat()
        patch = {"spec": {"template": {"metadata": {"annotations": {"kubectl.kubernetes.io/restartedAt": now}}}}}
        self.apps.patch_namespaced_deployment(deployment, self.ns, patch)
        return f"rollout restart de {deployment} : {self._wait_rollout(deployment)}"

    def scale(self, deployment: str, replicas: int | None = None, **_) -> str:
        replicas = replicas or 3
        before = self.apps.read_namespaced_deployment_scale(deployment, self.ns).spec.replicas
        self.apps.patch_namespaced_deployment_scale(deployment, self.ns, {"spec": {"replicas": replicas}})
        return f"scale de {deployment} : {before} -> {replicas} réplicas, {self._wait_rollout(deployment)}"

    def rollback(self, deployment: str, **_) -> str:
        # Équivalent de "kubectl rollout undo" : chaque version déployée laisse un
        # ReplicaSet numéroté (revision). On recopie le modèle de pod de l'avant-dernier.
        d = self.apps.read_namespaced_deployment(deployment, self.ns)
        selector = ",".join(f"{k}={v}" for k, v in d.spec.selector.match_labels.items())
        rs_list = self.apps.list_namespaced_replica_set(self.ns, label_selector=selector).items
        revisions = sorted(
            ((int(rs.metadata.annotations.get("deployment.kubernetes.io/revision", 0)), rs) for rs in rs_list),
            key=lambda x: x[0],
        )
        if len(revisions) < 2:
            raise ExecutionError(f"{deployment} n'a pas de version précédente (1 seule révision)")
        (prev_rev, prev), (cur_rev, _) = revisions[-2], revisions[-1]
        template = prev.spec.template
        template.metadata.labels.pop("pod-template-hash", None)
        # JSON Patch "replace" (comme kubectl) : le modèle de pod redevient EXACTEMENT l'ancien
        body = [{"op": "replace", "path": "/spec/template", "value": self.api.sanitize_for_serialization(template)}]
        self.apps.patch_namespaced_deployment(deployment, self.ns, body)
        image = template.spec.containers[0].image
        version = (template.metadata.annotations or {}).get("crm/version", image)
        return (f"rollback de {deployment} : révision {cur_rev} -> {prev_rev} (version {version}), "
                f"{self._wait_rollout(deployment)}")


class DockerExecutor:
    name = "docker"

    def __init__(self):
        import docker
        self.docker = docker.from_env()

    def restart(self, deployment: str, **_) -> str:
        containers = self.docker.containers.list(all=True, filters={"label": f"com.docker.compose.service={deployment}"})
        if not containers:
            raise ExecutionError(f"aucun conteneur pour {deployment}")
        for c in containers:
            c.restart(timeout=10)
        return f"docker restart de {deployment} ({len(containers)} conteneur(s))"

    def scale(self, deployment: str, **_) -> str:
        raise ExecutionError("scale non supporté en mode Docker Compose : utiliser le mode Kubernetes")

    def rollback(self, deployment: str, **_) -> str:
        raise ExecutionError("rollback non supporté en mode Docker Compose : utiliser le mode Kubernetes")


def build_executor():
    mode = os.getenv("EXECUTOR", "docker")
    return KubernetesExecutor() if mode == "kubernetes" else DockerExecutor()
