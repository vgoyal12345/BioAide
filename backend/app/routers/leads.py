import re
from datetime import date
from difflib import SequenceMatcher

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import audit, schemas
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
    # Leads that belong to a deleted patient are left out everywhere.
    deleted_patients = select(Patient.id).where(Patient.deleted_at.is_not(None))
    stmt = select(Lead).where(or_(Lead.patient_id.is_(None), Lead.patient_id.not_in(deleted_patients)))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Lead.name.ilike(like), Lead.phone.ilike(like), Lead.email.ilike(like)))
    if status:
        stmt = stmt.where(Lead.status == status)
    else:
        # Converted leads have become patients, so they leave the leads list.
        # They are kept in the database for reports and can be listed with status=converted.
        stmt = stmt.where(Lead.status != "converted")
    if source:
        stmt = stmt.where(Lead.source == source)
    if interest:
        stmt = stmt.where(Lead.interest == interest)
    if due:  # follow-up due today or overdue, still open
        stmt = stmt.where(Lead.next_follow_up <= date.today(), Lead.status.in_(["new", "in_follow_up"]))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Lead.id.desc()).offset(skip).limit(limit)).all()
    return {"total": total, "items": [schemas.LeadOut.model_validate(r) for r in rows]}


def _digits(number: str) -> str:
    """Last 10 digits, so +91 98100 12345 and 9810012345 compare equal."""
    return re.sub(r"\D", "", number or "")[-10:]


def _name(name: str) -> str:
    return " ".join((name or "").lower().split())


@router.get("/match-patients", response_model=list[schemas.PatientMatch])
def match_patients(
    name: str = "",
    phone: str = "",
    whatsapp: str = "",
    email: str = "",
    _: User = Depends(access),
    db: Session = Depends(get_db),
):
    """Existing patients that look like the lead being entered: same phone, same email,
    or a very similar name. Used to offer linking before a new lead is saved."""
    # Phone numbers are compared on their 10-digit form only; shorter numbers are not compared.
    numbers = {n for n in (_digits(phone), _digits(whatsapp)) if len(n) == 10}
    email = email.strip().lower()
    wanted = _name(name)
    found: list[tuple[int, schemas.PatientMatch]] = []
    rows = db.execute(
        select(Patient.id, Patient.patient_code, Patient.name, Patient.phone, Patient.whatsapp, Patient.email, Patient.city)
        .where(Patient.deleted_at.is_(None))
    )
    for p in rows:
        reason, rank = "", 9
        if numbers & {_digits(p.phone), _digits(p.whatsapp)}:
            reason, rank = "Same phone number", 0
        elif email and email == (p.email or "").strip().lower():
            reason, rank = "Same email", 1
        elif wanted and len(wanted) >= 4:
            other = _name(p.name)
            if other == wanted:
                reason, rank = "Same name", 2
            elif SequenceMatcher(None, wanted, other).ratio() >= 0.88:
                reason, rank = "Similar name", 3
        if reason:
            found.append(
                (rank, schemas.PatientMatch(id=p.id, patient_code=p.patient_code, name=p.name, phone=p.phone, city=p.city, reason=reason))
            )
    found.sort(key=lambda f: f[0])
    return [m for _, m in found[:5]]


@router.post("", response_model=schemas.LeadDetail, status_code=201)
def create_lead(body: schemas.LeadIn, _: User = Depends(access), db: Session = Depends(get_db)):
    # A lead is always a new person. Existing patients are handled from their patient record.
    data = body.model_dump()
    if not data["whatsapp"]:
        data["whatsapp"] = data["phone"]  # WhatsApp is the phone number unless told otherwise
    lead = Lead(**data)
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
    if lead.status == "converted":
        raise HTTPException(400, "A converted lead is kept as history and cannot be changed; edit the patient instead")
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
    if lead.status == "converted":
        raise HTTPException(400, "A converted lead is kept as history and cannot be changed")
    lead.follow_ups.append(FollowUp(method=body.method, note=body.note, done_by=user.name))
    lead.next_follow_up = body.next_follow_up
    if lead.status == "new":
        lead.status = "in_follow_up"
    db.commit()
    db.refresh(lead)
    return lead


@router.post("/{lead_id}/convert", response_model=schemas.PatientOut, status_code=201)
def convert_lead(
    lead_id: int,
    body: schemas.PatientIn | None = None,
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    """Create a patient from the lead. The patient ID is generated here.

    Staff normally complete the missing details first and send them as the body; without a body
    the patient is created from what the lead already holds.
    """
    lead = get_lead(lead_id, db)
    if lead.patient_id is not None:
        raise HTTPException(409, "This lead is already a patient")
    if body is not None:
        data = body.model_dump()
        if not data["whatsapp"]:
            data["whatsapp"] = data["phone"]
    else:
        data = dict(
            name=lead.name, phone=lead.phone, whatsapp=lead.whatsapp, email=lead.email, city=lead.city,
            age=lead.age, sex=lead.sex, pin_code=lead.pin_code, country=lead.country,
            source=lead.source, referred_by=lead.referred_by, notes=lead.notes,
        )
    patient = Patient(patient_code=next_patient_code(db), ci_case=data.get("patient_type") == "cochlear_implant", **data)
    db.add(patient)
    db.flush()
    audit.record(db, patient.id, user, "added", "Patient", "Created from a lead", audit.filled(data))
    lead.patient_id = patient.id
    lead.status = "converted"
    lead.next_follow_up = None
    db.commit()
    return patient
