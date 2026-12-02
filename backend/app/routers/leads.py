from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import schemas
from ..db import get_db
from ..models import FollowUp, Lead, Patient, User
from ..security import require_module
from .patients import next_patient_code

router = APIRouter(prefix="/api/leads", tags=["leads"])
access = require_module("leads_patients")


def get_lead(lead_id: int, db: Session) -> Lead:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(404, "Lead not found")
    return lead


@router.get("")
def list_leads(
    q: str = "",
    status: str = "",
    source: str = "",
    interest: str = "",
    due: bool = False,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    _: User = Depends(access),
    db: Session = Depends(get_db),
):
    stmt = select(Lead)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Lead.name.ilike(like), Lead.phone.ilike(like), Lead.email.ilike(like)))
    if status:
        stmt = stmt.where(Lead.status == status)
    if source:
        stmt = stmt.where(Lead.source == source)
    if interest:
        stmt = stmt.where(Lead.interest == interest)
    if due:  # follow-up due today or overdue, still open
        stmt = stmt.where(Lead.next_follow_up <= date.today(), Lead.status.in_(["new", "in_follow_up"]))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Lead.id.desc()).offset(skip).limit(limit)).all()
    return {"total": total, "items": [schemas.LeadOut.model_validate(r) for r in rows]}


@router.post("", response_model=schemas.LeadDetail, status_code=201)
def create_lead(body: schemas.LeadIn, _: User = Depends(access), db: Session = Depends(get_db)):
    lead = Lead(**body.model_dump())
    db.add(lead)
    db.commit()
    return lead


@router.get("/{lead_id}", response_model=schemas.LeadDetail)
def read_lead(lead_id: int, _: User = Depends(access), db: Session = Depends(get_db)):
    return get_lead(lead_id, db)


@router.put("/{lead_id}", response_model=schemas.LeadDetail)
def update_lead(
    lead_id: int, body: schemas.LeadIn, _: User = Depends(access), db: Session = Depends(get_db)
):
    lead = get_lead(lead_id, db)
    if lead.status == "converted" and body.status != "converted":
        raise HTTPException(400, "A converted lead cannot be reopened; edit the patient instead")
    if body.status == "converted" and lead.patient_id is None:
        raise HTTPException(400, "Use 'Convert to patient' to convert a lead")
    for key, value in body.model_dump().items():
        setattr(lead, key, value)
    db.commit()
    return lead


@router.post("/{lead_id}/follow-ups", response_model=schemas.LeadDetail, status_code=201)
def add_follow_up(
    lead_id: int, body: schemas.FollowUpIn, user: User = Depends(access), db: Session = Depends(get_db)
):
    lead = get_lead(lead_id, db)
    lead.follow_ups.append(FollowUp(method=body.method, note=body.note, done_by=user.name))
    lead.next_follow_up = body.next_follow_up
    if lead.status == "new":
        lead.status = "in_follow_up"
    db.commit()
    db.refresh(lead)
    return lead


@router.post("/{lead_id}/convert", response_model=schemas.PatientOut, status_code=201)
def convert_lead(lead_id: int, _: User = Depends(access), db: Session = Depends(get_db)):
    """Create a patient from the lead. The patient ID is generated here."""
    lead = get_lead(lead_id, db)
    if lead.patient_id is not None:
        raise HTTPException(409, "This lead is already a patient")
    patient = Patient(
        patient_code=next_patient_code(db),
        name=lead.name,
        phone=lead.phone,
        whatsapp=lead.whatsapp,
        email=lead.email,
        city=lead.city,
        referred_by=lead.referred_by,
        notes=lead.notes,
    )
    db.add(patient)
    db.flush()
    lead.patient_id = patient.id
    lead.status = "converted"
    lead.next_follow_up = None
    db.commit()
    return patient
