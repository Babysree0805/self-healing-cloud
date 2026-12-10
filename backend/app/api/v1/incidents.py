from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.incident import Incident
from app.schemas.schemas import IncidentResponse

router = APIRouter(prefix="/incidents", tags=["Incident Management"])


@router.get("/", response_model=List[IncidentResponse])
def get_incidents(db: Session = Depends(get_db)):
    return db.query(Incident).order_by(Incident.created_at.desc()).limit(50).all()


@router.get("/active", response_model=List[IncidentResponse])
def get_active_incidents(db: Session = Depends(get_db)):
    return db.query(Incident).filter(Incident.status != "RESOLVED").order_by(Incident.created_at.desc()).all()


@router.get("/stats")
def get_incident_stats(db: Session = Depends(get_db)):
    all_inc = db.query(Incident).all()
    resolved = [i for i in all_inc if i.status == "RESOLVED"]
    escalated = [i for i in all_inc if i.status == "ESCALATED"]
    awaiting = [i for i in all_inc if i.status == "AWAITING_APPROVAL"]
    avg_mttr = sum(i.mttr_seconds for i in resolved) / len(resolved) if resolved else 0.0
    recovery_rate = round((len(resolved) / len(all_inc)) * 100.0, 1) if all_inc else 100.0

    return {
        "total_incidents": len(all_inc),
        "resolved_incidents": len(resolved),
        "active_incidents": len(all_inc) - len(resolved),
        "escalated_incidents": len(escalated),
        "awaiting_approval": len(awaiting),
        "avg_mttr_seconds": round(avg_mttr, 2),
        "autonomous_resolution_rate": recovery_rate,
    }


@router.get("/{incident_id}", response_model=IncidentResponse)
def get_incident(incident_id: str, db: Session = Depends(get_db)):
    inc = db.query(Incident).filter(Incident.incident_id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    return inc
