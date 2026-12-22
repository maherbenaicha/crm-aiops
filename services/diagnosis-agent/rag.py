"""RAG (Retrieval-Augmented Generation) : la "mémoire" du Diagnosis Agent.

- Embeddings : chaque texte est transformé en vecteur de 384 nombres par un
  petit modèle multilingue (fastembed, exécuté localement en ONNX, sans GPU).
  Deux textes de sens proche => deux vecteurs proches (similarité cosinus).
- Qdrant : base de données vectorielle. On y range les vecteurs et on lui
  demande "les k textes les plus proches de ma question".

Deux collections :
  runbooks  : procédures de résolution écrites par l'équipe (dossier knowledge/)
  incidents : incidents passés résolus, avec ce qui a marché ou non (apprentissage)
"""
import os
import re
from pathlib import Path

from fastembed import TextEmbedding
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

QDRANT_URL = os.getenv("QDRANT_URL", "http://qdrant:6333")
MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODEL_CACHE = os.getenv("FASTEMBED_CACHE", "/models")
KNOWLEDGE_DIR = Path(__file__).parent / "knowledge"
RUNBOOKS, INCIDENTS = "runbooks", "incidents"

_model: TextEmbedding | None = None
client = QdrantClient(url=QDRANT_URL)


def embed(texts: list[str]) -> list[list[float]]:
    global _model
    if _model is None:
        _model = TextEmbedding(MODEL_NAME, cache_dir=MODEL_CACHE)
    return [v.tolist() for v in _model.embed(texts)]


def _ensure(collection: str, recreate: bool = False) -> None:
    if recreate and client.collection_exists(collection):
        client.delete_collection(collection)
    if not client.collection_exists(collection):
        client.create_collection(collection, vectors_config=VectorParams(size=384, distance=Distance.COSINE))


def _parse_runbook(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    meta = dict(re.findall(r"^(\w+): (.+)$", text.split("---")[1], re.M))
    body = text.split("---", 2)[2].strip()
    return {"id": path.stem, "title": meta["title"], "action": meta["action"], "text": body}


def index_runbooks() -> int:
    """(Ré)indexe tous les runbooks au démarrage : modifier un .md suffit à mettre à jour la base."""
    _ensure(RUNBOOKS, recreate=True)
    docs = [_parse_runbook(p) for p in sorted(KNOWLEDGE_DIR.glob("*.md"))]
    vectors = embed([f"{d['title']}. {d['text']}" for d in docs])
    client.upsert(RUNBOOKS, [PointStruct(id=i, vector=v, payload=d) for i, (d, v) in enumerate(zip(docs, vectors))])
    _ensure(INCIDENTS)
    return len(docs)


def index_incident(incident_id: int, text: str, payload: dict) -> None:
    """Mémorise un incident résolu : la prochaine panne similaire en profitera."""
    _ensure(INCIDENTS)
    client.upsert(INCIDENTS, [PointStruct(id=incident_id, vector=embed([text])[0], payload={**payload, "text": text})])


def search(collection: str, query: str, limit: int = 3, exclude_id: int | None = None) -> list[dict]:
    hits = client.query_points(collection, query=embed([query])[0], limit=limit + 1, with_payload=True).points
    return [{**h.payload, "score": round(h.score, 3)} for h in hits if h.id != exclude_id][:limit]
