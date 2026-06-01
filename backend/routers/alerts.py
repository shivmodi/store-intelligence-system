"""Alerts endpoints — list active/recent alerts and resolve them."""
import logging
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from database import Alert, get_db
from models import AlertOut

logger = logging.getLogger("backend.alerts")
router = APIRouter(tags=["alerts"])


@router.get("/alerts", response_model=List[AlertOut])
def list_alerts(
    active_only: bool = Query(True, description="Only return unresolved alerts"),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> List[AlertOut]:
    q = db.query(Alert)
    if active_only:
        q = q.filter(Alert.is_active.is_(True))
    alerts = q.order_by(Alert.created_at.desc()).limit(limit).all()
    return [
        AlertOut(
            id=str(a.id), created_at=a.created_at, resolved_at=a.resolved_at,
            alert_type=a.alert_type, zone=a.zone, severity=a.severity,
            description=a.description, is_active=a.is_active,
        )
        for a in alerts
    ]


@router.post("/alerts/{alert_id}/resolve", response_model=AlertOut)
def resolve_alert(alert_id: str, db: Session = Depends(get_db)) -> AlertOut:
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.is_active = False
    alert.resolved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(alert)
    return AlertOut(
        id=str(alert.id), created_at=alert.created_at,
        resolved_at=alert.resolved_at, alert_type=alert.alert_type,
        zone=alert.zone, severity=alert.severity,
        description=alert.description, is_active=alert.is_active,
    )
