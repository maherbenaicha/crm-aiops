"""Registre des services (fonctionnalité 1) et état en direct (fonctionnalités 2 et 3)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from db import get_db
from models import Service
from schemas import ServiceCreate, ServiceHealth, ServiceOut
from watcher import refresh_statuses

router = APIRouter(tags=["Services"])


@router.post("/services", response_model=ServiceOut, status_code=201)
def register_service(data: ServiceCreate, db: Session = Depends(get_db)):
    if db.scalar(select(Service).where(Service.name == data.name)):
        raise HTTPException(status_code=409, detail=f"Service '{data.name}' déjà enregistré")
    service = Service(**data.model_dump())
    db.add(service)
    db.commit()
    db.refresh(service)
    return service


@router.get("/services", response_model=list[ServiceOut])
def list_services(db: Session = Depends(get_db)):
    return db.scalars(select(Service).order_by(Service.id)).all()


@router.get("/services/{service_id}", response_model=ServiceOut)
def get_service(service_id: int, db: Session = Depends(get_db)):
    service = db.get(Service, service_id)
    if service is None:
        raise HTTPException(status_code=404, detail="Service introuvable")
    return service


@router.delete("/services/{service_id}", status_code=204)
def delete_service(service_id: int, db: Session = Depends(get_db)):
    service = db.get(Service, service_id)
    if service is None:
        raise HTTPException(status_code=404, detail="Service introuvable")
    if service.incidents:
        raise HTTPException(status_code=409, detail="Service lié à des incidents : suppression refusée")
    db.delete(service)
    db.commit()


@router.get("/status", response_model=list[ServiceHealth])
def status_now(db: Session = Depends(get_db)):
    """Vérifie tout de suite (sans attendre la boucle) et renvoie état + métriques."""
    try:
        metrics = refresh_statuses()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Prometheus injoignable : {exc}")
    db.expire_all()  # relire les statuts que refresh_statuses vient d'écrire
    return [
        ServiceHealth(name=s.name, status=s.status, metrics=metrics.get(s.name, {}))
        for s in db.scalars(select(Service).order_by(Service.id))
    ]
