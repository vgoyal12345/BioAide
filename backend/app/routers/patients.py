import re
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import audit, schemas, storage
from ..config import settings
from ..db import get_db
from ..models import CATALOG_KIND_FOR_DEVICE, CatalogItem, ChangeLog, Counselling, CounsellingSession, FineTuning, Lead, Patient, now, PatientDevice, ProAccessory, Report, Trial, User, Visit
from ..security import require_main_admin, require_module

router = APIRouter(prefix="/api/patients", tags=["patients"])
access = require_module("leads_patients")

ALLOWED_REPORT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def next_patient_code(db: Session) -> str:
    """Patient IDs look like BA-000123 and follow the highest one issued."""
    last = db.scalar(select(func.max(Patient.id))) or 0
    return f"BA-{last + 1:06d}"


def get_patient(patient_id: int, db: Session) -> Patient:
    patient = db.get(Patient, patient_id)
    if patient is None or patient.deleted_at is not None:
        raise HTTPException(404, "Patient not found")
    return patient


def get_child(model, child_id: int, patient_id: int, db: Session):
    get_patient(patient_id, db)  # a deleted patient's devices, trials, visits and reports are out of reach too
    row = db.get(model, child_id)
    if row is None or row.patient_id != patient_id:
        raise HTTPException(404, "Record not found")
    return row


@router.get("")
def list_patients(
    q: str = "",
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    _: User = Depends(access),
    db: Session = Depends(get_db),
):
    stmt = select(Patient).where(Patient.deleted_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        by_serial = select(PatientDevice.patient_id).where(PatientDevice.serial_number.ilike(like))
        stmt = stmt.where(
            or_(
                Patient.name.ilike(like),
                Patient.phone.ilike(like),
                Patient.patient_code.ilike(like),
                Patient.email.ilike(like),
                Patient.id.in_(by_serial),
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Patient.id.desc()).offset(skip).limit(limit)).all()
    return {"total": total, "items": [schemas.PatientOut.model_validate(r) for r in rows]}


def _digits(number: str) -> str:
    """Last 10 digits, so +91 98100 12345 and 9810012345 compare equal."""
    return re.sub(r"\D", "", number or "")[-10:]


@router.get("/lookup", response_model=list[schemas.ExistingRecord])
def lookup(
    phone: str = "",
    whatsapp: str = "",
    email: str = "",
    _: User = Depends(access),
    db: Session = Depends(get_db),
):
    """Patients and open leads that already have this phone number or email.
    Used by New registration, both for the search boxes and as a check before saving."""
    # Phone numbers are compared on their 10-digit form only; shorter numbers are not compared.
    numbers = {n for n in (_digits(phone), _digits(whatsapp)) if len(n) == 10}
    email = email.strip().lower()
    if not numbers and not email:
        return []

    def reason(row) -> str:
        if numbers & {_digits(row.phone), _digits(row.whatsapp)}:
            return "Same phone number"
        if email and email == (row.email or "").strip().lower():
            return "Same email"
        return ""

    found: list[schemas.ExistingRecord] = []
    for p in db.execute(
        select(Patient.id, Patient.patient_code, Patient.name, Patient.phone, Patient.whatsapp, Patient.email, Patient.city)
        .where(Patient.deleted_at.is_(None))
    ):
        if why := reason(p):
            found.append(schemas.ExistingRecord(kind="patient", id=p.id, code=p.patient_code, name=p.name, phone=p.phone, email=p.email, city=p.city, status="", reason=why))
    # Converted leads are already patients, so only leads still open or closed are listed.
    for l in db.execute(
        select(Lead.id, Lead.name, Lead.phone, Lead.whatsapp, Lead.email, Lead.city, Lead.status)
        .where(Lead.status != "converted", Lead.patient_id.is_(None))
    ):
        if why := reason(l):
            found.append(schemas.ExistingRecord(kind="lead", id=l.id, code="", name=l.name, phone=l.phone, email=l.email, city=l.city, status=l.status, reason=why))
    return found[:20]


def _device_name(d) -> str:
    kind = "Charger/Accessory" if d.device_type == "charger_accessory" else d.device_type.replace("_", " ").capitalize()
    return " ".join(x for x in [kind, d.model, d.serial_number] if x)


def _device_values(body: schemas.DeviceIn, db: Session, existing=None) -> dict:
    """Each kind of device is picked from its own admin list."""
    return _from_catalog(body.model_dump(), CATALOG_KIND_FOR_DEVICE[body.device_type], db, existing)


@router.post("", response_model=schemas.PatientDetail, status_code=201)
def create_patient(body: schemas.PatientIn, user: User = Depends(access), db: Session = Depends(get_db)):
    data = body.model_dump()
    if not data["whatsapp"]:
        data["whatsapp"] = data["phone"]  # WhatsApp is the phone number unless told otherwise
    patient = Patient(patient_code=next_patient_code(db), ci_case=data["patient_type"] == "cochlear_implant", **data)
    db.add(patient)
    db.flush()
    audit.record(db, patient.id, user, "added", "Patient", "Registered as a new patient", audit.filled(data))
    db.commit()
    return patient


@router.get("/{patient_id}", response_model=schemas.PatientDetail)
def read_patient(patient_id: int, _: User = Depends(access), db: Session = Depends(get_db)):
    return get_patient(patient_id, db)


@router.put("/{patient_id}", response_model=schemas.PatientDetail)
def update_patient(
    patient_id: int, body: schemas.PatientIn, user: User = Depends(access), db: Session = Depends(get_db)
):
    patient = get_patient(patient_id, db)
    data = body.model_dump()
    data.pop("patient_type")  # set at registration; changed only by the main administrator, on its own route
    # Personal details, surgery details and treatment details are edited on separate forms; log them separately.
    implant = {k: v for k, v in data.items() if k.startswith("ci_")}
    treatment = {"treatment_details": data["treatment_details"]}
    personal = {k: v for k, v in data.items() if not k.startswith("ci_") and k != "treatment_details"}
    if changes := audit.differences(patient, personal):
        audit.record(db, patient.id, user, "changed", "Patient details", "", changes)
    if changes := audit.differences(patient, treatment):
        audit.record(db, patient.id, user, "changed", "Treatment details", "", changes)
    if changes := audit.differences(patient, implant):
        audit.record(db, patient.id, user, "changed", "Surgery details", "", changes)
    for key, value in data.items():
        setattr(patient, key, value)
    db.commit()
    return patient


@router.delete("/{patient_id}", status_code=204)
def delete_patient(patient_id: int, user: User = Depends(require_main_admin), db: Session = Depends(get_db)):
    """Mark the patient as deleted. Nothing is removed from the database. Main administrator only."""
    patient = get_patient(patient_id, db)
    patient.deleted_at = now()
    patient.deleted_by = user.name
    audit.record(db, patient.id, user, "deleted", "Patient", f"{patient.name} ({patient.patient_code})")
    db.commit()


@router.get("/{patient_id}/leads", response_model=list[schemas.LeadDetail])
def patient_leads(patient_id: int, _: User = Depends(access), db: Session = Depends(get_db)):
    """The enquiries this patient came from, with their follow-up history (read-only)."""
    get_patient(patient_id, db)
    return db.scalars(select(Lead).where(Lead.patient_id == patient_id).order_by(Lead.id.desc())).all()


@router.get("/{patient_id}/history", response_model=list[schemas.ChangeLogOut])
def patient_history(patient_id: int, _: User = Depends(access), db: Session = Depends(get_db)):
    """Everything added to or changed on this patient record, oldest first. Read-only."""
    get_patient(patient_id, db)
    return db.scalars(select(ChangeLog).where(ChangeLog.patient_id == patient_id).order_by(ChangeLog.id)).all()


# ---- devices: hearing aids, implants and processors ----
DEVICE_SECTION = {"hearing_aid": "Device", "cochlear_implant": "Implant", "processor": "Processor", "charger_accessory": "Charger/Accessory"}
TYPE_NAME = {"": "Not chosen", "hearing_aid": "Hearing aid patient", "cochlear_implant": "Cochlear implant patient", "other": "Other patient"}


def _set_type(patient: Patient, new: str, user: User, db: Session) -> None:
    """A patient is a hearing aid patient, a cochlear implant patient or an "other" patient. The
    type is chosen at registration; after that only the main administrator can change it. (Staff
    can still make the first choice on a patient from before this rule, who has no type.)"""
    if patient.patient_type == new:
        return
    if patient.patient_type and not user.is_main_admin:
        raise HTTPException(403, f"This is a {TYPE_NAME[patient.patient_type].lower()}. Only the main administrator can change that.")
    change = [{"field": "Patient type", "old": TYPE_NAME[patient.patient_type], "new": TYPE_NAME[new]}]
    audit.record(db, patient.id, user, "changed" if patient.patient_type else "added", "Patient type", TYPE_NAME[new], change)
    patient.patient_type = new
    patient.ci_case = new == "cochlear_implant"


def _hearing_aid_patient(patient: Patient, user: User, db: Session) -> None:
    """Hearing aids and trials are only added to hearing aid patients. Adding the first one to a
    patient whose type is not chosen yet makes them a hearing aid patient."""
    if patient.patient_type in ("cochlear_implant", "other"):
        raise HTTPException(400, f"This is a {TYPE_NAME[patient.patient_type].lower()}. Hearing aids and trials cannot be added.")
    if patient.patient_type == "":
        _set_type(patient, "hearing_aid", user, db)


@router.post("/{patient_id}/type", response_model=schemas.PatientDetail)
def choose_type(patient_id: int, body: schemas.PatientTypeIn, user: User = Depends(access), db: Session = Depends(get_db)):
    patient = get_patient(patient_id, db)
    _set_type(patient, body.patient_type, user, db)
    db.commit()
    return patient


LIST_NAME = {"hearing_aid": "Devices", "implant": "Implants", "processor": "Processors", "charger_accessory": "Chargers/Accessories"}


def _from_catalog(values: dict, kind: str, db: Session, existing=None) -> dict:
    """Every device and trial must be picked from its admin list; its model and product code are
    the list's, not typed. The one exception is a record typed by hand before this rule, which can
    still be edited as it is (`existing` is the record being edited)."""
    item_id = values.get("catalog_item_id")
    if item_id is None:
        if existing is not None and existing.catalog_item_id is None:
            return values
        raise HTTPException(400, f"Pick the model from the {LIST_NAME[kind]} list. If it is not there, ask the main administrator to add it under Admin lists.")
    item = db.get(CatalogItem, item_id)
    if item is None or item.kind != kind:
        raise HTTPException(400, f"Pick the model from the {LIST_NAME[kind]} list")
    if not item.active and (existing is None or existing.catalog_item_id != item.id):
        raise HTTPException(400, "This model is retired and can no longer be chosen")
    values["model"] = " ".join(x for x in [item.manufacturer, item.model] if x)
    values["product_code"] = item.product_code
    return values


@router.post("/{patient_id}/devices", response_model=schemas.DeviceOut, status_code=201)
def add_device(
    patient_id: int, body: schemas.DeviceIn, user: User = Depends(access), db: Session = Depends(get_db)
):
    patient = get_patient(patient_id, db)
    if body.device_type == "hearing_aid":
        _hearing_aid_patient(patient, user, db)
    elif body.device_type != "charger_accessory" and not patient.ci_case:  # chargers/accessories: any patient
        raise HTTPException(400, "Add the cochlear implant case to this patient first")
    values = _device_values(body, db)
    device = PatientDevice(patient_id=patient_id, **values)
    db.add(device)
    shown = {k: v for k, v in values.items() if k != "catalog_item_id"}
    audit.record(db, patient_id, user, "added", DEVICE_SECTION[body.device_type], _device_name(device), audit.filled(shown))
    db.commit()
    return device


@router.put("/{patient_id}/devices/{device_id}", response_model=schemas.DeviceOut)
def update_device(
    patient_id: int,
    device_id: int,
    body: schemas.DeviceIn,
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    device = get_child(PatientDevice, device_id, patient_id, db)
    if device.device_type != body.device_type:
        raise HTTPException(400, "The kind of device cannot be changed; add a new one instead")
    values = _device_values(body, db, device)
    changes = audit.differences(device, {k: v for k, v in values.items() if k != "catalog_item_id"})
    for key, value in values.items():
        setattr(device, key, value)
    if changes:
        audit.record(db, patient_id, user, "changed", DEVICE_SECTION[device.device_type], _device_name(device), changes)
    db.commit()
    return device


# ---- ProAccessories: accessories of a processor ----
def _pro_accessory_values(device: PatientDevice, body: schemas.ProAccessoryIn, db: Session) -> dict:
    if device.device_type != "processor":
        raise HTTPException(400, "Only a processor can have ProAccessories")
    values = body.model_dump()
    item = db.get(CatalogItem, body.catalog_item_id) if body.catalog_item_id is not None else None
    if item is None or item.kind != "pro_accessory":
        raise HTTPException(400, "Pick the ProAccessory from the ProAccessories list")
    # A ProAccessory is strictly tied to processor product codes: it can only go on a processor
    # whose product code is one it is linked to in the admin list.
    code = device.product_code.strip().lower()
    if not code:
        raise HTTPException(400, "Enter this processor's product code first; ProAccessories are matched to it")
    if code not in [f.product_code.strip().lower() for f in item.fits]:
        raise HTTPException(400, f"This ProAccessory is not linked to processor product code {device.product_code}")
    values["name"] = " ".join(x for x in [item.manufacturer, item.model] if x)
    return values


@router.post("/{patient_id}/devices/{device_id}/pro-accessories", response_model=schemas.DeviceOut, status_code=201)
def add_pro_accessory(
    patient_id: int,
    device_id: int,
    body: schemas.ProAccessoryIn,
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    device = get_child(PatientDevice, device_id, patient_id, db)
    values = _pro_accessory_values(device, body, db)
    device.pro_accessories.append(ProAccessory(**values))
    shown = {k: v for k, v in values.items() if k != "catalog_item_id"}
    audit.record(db, patient_id, user, "added", "ProAccessory", f"{values['name']} for {_device_name(device)}", audit.filled(shown))
    db.commit()
    db.refresh(device)
    return device


@router.put("/{patient_id}/devices/{device_id}/pro-accessories/{pro_accessory_id}", response_model=schemas.DeviceOut)
def update_pro_accessory(
    patient_id: int,
    device_id: int,
    pro_accessory_id: int,
    body: schemas.ProAccessoryIn,
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    device = get_child(PatientDevice, device_id, patient_id, db)
    accessory = db.get(ProAccessory, pro_accessory_id)
    if accessory is None or accessory.device_id != device.id:
        raise HTTPException(404, "Record not found")
    values = _pro_accessory_values(device, body, db)
    changes = audit.differences(accessory, {k: v for k, v in values.items() if k != "catalog_item_id"})
    for key, value in values.items():
        setattr(accessory, key, value)
    if changes:
        audit.record(db, patient_id, user, "changed", "ProAccessory", f"{accessory.name} for {_device_name(device)}", changes)
    db.commit()
    db.refresh(device)
    return device


# ---- cochlear implant case and counselling ----
@router.post("/{patient_id}/implant-case", response_model=schemas.PatientDetail)
def add_implant_case(patient_id: int, user: User = Depends(access), db: Session = Depends(get_db)):
    """Turn the patient into a cochlear implant case. Nothing is asked; the four sections
    (counselling, surgery, implants, processors) simply become available."""
    patient = get_patient(patient_id, db)
    _set_type(patient, "cochlear_implant", user, db)
    db.commit()
    return patient


def _implant_patient(patient_id: int, db: Session) -> Patient:
    patient = get_patient(patient_id, db)
    if not patient.ci_case:
        raise HTTPException(400, "Add the cochlear implant case to this patient first")
    return patient


def _counselling_name(c: Counselling) -> str:
    return f"started {audit.show(c.start_date)}"


@router.post("/{patient_id}/counsellings", response_model=schemas.CounsellingOut, status_code=201)
def add_counselling(
    patient_id: int, body: schemas.CounsellingIn, user: User = Depends(access), db: Session = Depends(get_db)
):
    _implant_patient(patient_id, db)
    data = body.model_dump()
    if data["outcome"] and data["end_date"] is None:
        data["end_date"] = max(date.today(), data["start_date"])
    counselling = Counselling(patient_id=patient_id, **data)
    db.add(counselling)
    audit.record(db, patient_id, user, "added", "Counselling", _counselling_name(counselling), audit.filled(data))
    db.commit()
    return counselling


@router.put("/{patient_id}/counsellings/{counselling_id}", response_model=schemas.CounsellingOut)
def update_counselling(
    patient_id: int,
    counselling_id: int,
    body: schemas.CounsellingIn,
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    counselling = get_child(Counselling, counselling_id, patient_id, db)
    data = body.model_dump()
    if data["outcome"] and data["end_date"] is None:
        data["end_date"] = max(date.today(), data["start_date"])
    changes = audit.differences(counselling, data)
    for key, value in data.items():
        setattr(counselling, key, value)
    if changes:
        audit.record(db, patient_id, user, "changed", "Counselling", _counselling_name(counselling), changes)
    db.commit()
    return counselling


@router.post("/{patient_id}/counsellings/{counselling_id}/sessions", response_model=schemas.CounsellingOut, status_code=201)
def add_counselling_session(
    patient_id: int,
    counselling_id: int,
    body: schemas.CounsellingSessionIn,
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    counselling = get_child(Counselling, counselling_id, patient_id, db)
    counselling.sessions.append(CounsellingSession(done_by=user.name, **body.model_dump()))
    audit.record(db, patient_id, user, "added", "Counselling session", _counselling_name(counselling), audit.filled(body.model_dump()))
    db.commit()
    db.refresh(counselling)
    return counselling


@router.put("/{patient_id}/counsellings/{counselling_id}/sessions/{session_id}", response_model=schemas.CounsellingOut)
def update_counselling_session(
    patient_id: int,
    counselling_id: int,
    session_id: int,
    body: schemas.CounsellingSessionIn,
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    counselling = get_child(Counselling, counselling_id, patient_id, db)
    session = db.get(CounsellingSession, session_id)
    if session is None or session.counselling_id != counselling.id:
        raise HTTPException(404, "Record not found")
    changes = audit.differences(session, body.model_dump())
    for key, value in body.model_dump().items():
        setattr(session, key, value)
    if changes:
        audit.record(db, patient_id, user, "changed", "Counselling session", _counselling_name(counselling), changes)
    db.commit()
    db.refresh(counselling)
    return counselling


# ---- trials ----
def _trial_values(body: schemas.TrialIn, db: Session, existing=None) -> dict:
    data = _from_catalog(body.model_dump(), "hearing_aid", db, existing)
    # A trial with a result has ended; record today if no finish date was given.
    if data["result"] and data["end_date"] is None:
        data["end_date"] = max(date.today(), data["start_date"])
    return data


@router.post("/{patient_id}/trials", response_model=schemas.TrialOut, status_code=201)
def add_trial(
    patient_id: int, body: schemas.TrialIn, user: User = Depends(access), db: Session = Depends(get_db)
):
    _hearing_aid_patient(get_patient(patient_id, db), user, db)
    data = _trial_values(body, db)
    trial = Trial(patient_id=patient_id, **data)
    db.add(trial)
    audit.record(db, patient_id, user, "added", "Trial", _device_name(trial), audit.filled({k: v for k, v in data.items() if k != "catalog_item_id"}))
    db.commit()
    return trial


@router.put("/{patient_id}/trials/{trial_id}", response_model=schemas.TrialOut)
def update_trial(
    patient_id: int,
    trial_id: int,
    body: schemas.TrialIn,
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    trial = get_child(Trial, trial_id, patient_id, db)
    data = _trial_values(body, db, trial)
    changes = audit.differences(trial, {k: v for k, v in data.items() if k != "catalog_item_id"})
    for key, value in data.items():
        setattr(trial, key, value)
    if changes:
        audit.record(db, patient_id, user, "changed", "Trial", _device_name(trial), changes)
    db.commit()
    return trial


# ---- fine-tuning sessions within a trial ----
@router.post("/{patient_id}/trials/{trial_id}/fine-tunings", response_model=schemas.TrialOut, status_code=201)
def add_fine_tuning(
    patient_id: int,
    trial_id: int,
    body: schemas.FineTuningIn,
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    trial = get_child(Trial, trial_id, patient_id, db)
    trial.fine_tunings.append(FineTuning(done_by=user.name, **body.model_dump()))
    audit.record(db, patient_id, user, "added", "Fine tuning", _device_name(trial), audit.filled(body.model_dump()))
    db.commit()
    db.refresh(trial)
    return trial


@router.put("/{patient_id}/trials/{trial_id}/fine-tunings/{session_id}", response_model=schemas.TrialOut)
def update_fine_tuning(
    patient_id: int,
    trial_id: int,
    session_id: int,
    body: schemas.FineTuningIn,
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    trial = get_child(Trial, trial_id, patient_id, db)
    session = db.get(FineTuning, session_id)
    if session is None or session.trial_id != trial.id:
        raise HTTPException(404, "Record not found")
    changes = audit.differences(session, body.model_dump())
    for key, value in body.model_dump().items():
        setattr(session, key, value)
    if changes:
        audit.record(db, patient_id, user, "changed", "Fine tuning", _device_name(trial), changes)
    db.commit()
    db.refresh(trial)
    return trial


# ---- visits ----
@router.post("/{patient_id}/visits", response_model=schemas.VisitOut, status_code=201)
def add_visit(
    patient_id: int, body: schemas.VisitIn, user: User = Depends(access), db: Session = Depends(get_db)
):
    get_patient(patient_id, db)
    visit = Visit(patient_id=patient_id, seen_by=user.name, **body.model_dump())
    db.add(visit)
    audit.record(db, patient_id, user, "added", "Visit", audit.show(visit.visit_date), audit.filled(body.model_dump()))
    db.commit()
    return visit


@router.put("/{patient_id}/visits/{visit_id}", response_model=schemas.VisitOut)
def update_visit(
    patient_id: int,
    visit_id: int,
    body: schemas.VisitIn,
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    visit = get_child(Visit, visit_id, patient_id, db)
    changes = audit.differences(visit, body.model_dump())
    for key, value in body.model_dump().items():
        setattr(visit, key, value)
    if changes:
        audit.record(db, patient_id, user, "changed", "Visit", audit.show(visit.visit_date), changes)
    db.commit()
    return visit


# ---- report files ----
@router.post("/{patient_id}/reports", response_model=schemas.ReportOut, status_code=201)
async def upload_report(
    patient_id: int,
    title: str = Form(..., min_length=1, max_length=160),
    report_date: date | None = Form(None),
    file: UploadFile = File(...),
    user: User = Depends(access),
    db: Session = Depends(get_db),
):
    get_patient(patient_id, db)
    if file.content_type not in ALLOWED_REPORT_TYPES:
        raise HTTPException(400, "Only PDF, image or Word files can be uploaded")
    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(400, f"File is larger than {settings.max_upload_mb} MB")
    if not data:
        raise HTTPException(400, "File is empty")
    key = storage.save(patient_id, file.filename or "report", data, file.content_type)
    report = Report(
        patient_id=patient_id,
        title=title,
        report_date=report_date,
        filename=file.filename or "report",
        content_type=file.content_type,
        storage_key=key,
        uploaded_by=user.name,
    )
    db.add(report)
    audit.record(db, patient_id, user, "added", "Report", title, [{"field": "File", "old": "", "new": report.filename}])
    db.commit()
    return report


@router.get("/{patient_id}/reports/{report_id}/file")
def download_report(
    patient_id: int, report_id: int, _: User = Depends(access), db: Session = Depends(get_db)
):
    report = get_child(Report, report_id, patient_id, db)
    safe_name = report.filename.replace('"', "").replace("\r", "").replace("\n", "")
    return Response(
        storage.load(report.storage_key),
        media_type=report.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{patient_id}/reports/{report_id}", status_code=204)
def delete_report(
    patient_id: int, report_id: int, user: User = Depends(access), db: Session = Depends(get_db)
):
    report = get_child(Report, report_id, patient_id, db)
    audit.record(db, patient_id, user, "deleted", "Report", report.title, [{"field": "File", "old": report.filename, "new": ""}])
    storage.delete(report.storage_key)
    db.delete(report)
    db.commit()
