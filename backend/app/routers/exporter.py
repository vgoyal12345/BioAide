"""Export everything in the system. Main administrator only.

Two downloads: an Excel workbook with one sheet per kind of record, and a ZIP of the uploaded
report files. Deleted patients are left out, as they are everywhere else. Passwords are never
exported.
"""
import os
import re
import tempfile
import zipfile
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from starlette.background import BackgroundTask

from .. import storage
from ..db import get_db
from ..models import CatalogItem, ChangeLog, Lead, Patient, Report, User
from ..security import require_main_admin

router = APIRouter(prefix="/api/export", tags=["export"])
INDIA = ZoneInfo("Asia/Kolkata")


def words(value: str) -> str:
    """Stored codes such as hearing_aid or walk_in, as staff read them."""
    if value == "ci_accessories":
        return "CI accessories"
    if value == "pro_accessory":
        return "ProAccessory"
    if value == "charger_accessory":
        return "Charger/Accessory"
    return (value or "").replace("_", " ").capitalize()


def when(value: datetime | None) -> datetime | None:
    """A timestamp in India time, without a time zone (Excel cannot store one)."""
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(INDIA)
    return value.replace(tzinfo=None, microsecond=0)


def add_sheet(book, title: str, headings: list[str], rows: list[list]):
    from openpyxl.styles import Font

    sheet = book.create_sheet(title)
    sheet.append(headings)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for values in rows:
        sheet.append([None] * len(headings))
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=sheet.max_row, column=column)
            if isinstance(value, bool):
                value = "Yes" if value else "No"
            cell.value = value
            if isinstance(value, str):
                cell.data_type = "s"  # always text, so nothing typed by staff can run as a formula
            elif isinstance(value, datetime):
                cell.number_format = "DD/MM/YYYY HH:MM"
            elif isinstance(value, date):
                cell.number_format = "DD/MM/YYYY"
    for column in sheet.columns:
        sheet.column_dimensions[column[0].column_letter].width = 22
    sheet.freeze_panes = "A2"


def build_workbook(db: Session):
    from openpyxl import Workbook

    patients = db.scalars(
        select(Patient)
        .where(Patient.deleted_at.is_(None))
        .options(
            selectinload(Patient.devices), selectinload(Patient.trials), selectinload(Patient.visits), selectinload(Patient.reports),
            selectinload(Patient.counsellings),
        )
        .order_by(Patient.id)
    ).all()
    code = {p.id: p.patient_code for p in patients}
    name = {p.id: p.name for p in patients}

    book = Workbook()
    book.remove(book.active)

    # The first sheet uses the same headings as the import template, so it can be imported into
    # another BioAide system as it is. Its device columns hold each patient's first hearing aid.
    rows = []
    for p in patients:
        hearing_aids = sorted((d for d in p.devices if d.device_type == "hearing_aid"), key=lambda d: d.id)
        first = hearing_aids[0] if hearing_aids else None
        rows.append([
            p.name, p.father_name, p.age, p.date_of_birth, words(p.sex), p.phone, p.whatsapp, p.email, p.address, p.city,
            p.pin_code, p.country, p.current_device, words(p.source), p.referred_by, p.notes,
            {"hearing_aid": "Hearing aid", "cochlear_implant": "Cochlear implant", "other": "Other"}.get(p.patient_type, ""), p.treatment_details,
            words(first.device_type) if first else "", first.model if first else "", first.product_code if first else "",
            first.serial_number if first else "", words(first.ear) if first else "", first.fitted_on if first else None,
            first.warranty_until if first else None, first.next_service_on if first else None,
            p.patient_code, when(p.created_at), p.ci_hospital, words(p.ci_hospital_type), p.ci_city, p.ci_surgery_date,
        ])
    add_sheet(book, "Patients", [
        "Name", "Father's name", "Age", "Date of birth", "Sex", "Phone", "WhatsApp number", "Email", "Address", "City",
        "PIN code", "Country", "Device used before", "How they came to us", "Referred by", "Notes", "Patient type", "Treatment details",
        "Device type", "Device model", "Product code", "Device serial number", "Ear", "Date fitted", "Warranty until", "Next service date",
        "Patient ID", "Registered on", "Implant hospital", "Implant hospital type", "Implant city", "Implant surgery date",
    ], rows)

    add_sheet(book, "Devices", [  # hearing aids, implants, processors and chargers/accessories
        "Patient ID", "Patient name", "Device type", "Model", "Product code", "Box bar code", "Device serial number", "Ear",
        "Date fitted", "Warranty until", "Next service date", "Notes",
    ], [
        [p.patient_code, p.name, words(d.device_type), d.model, d.product_code, d.bar_code, d.serial_number, words(d.ear),
         d.fitted_on, d.warranty_until, d.next_service_on, d.notes]
        for p in patients for d in sorted(p.devices, key=lambda d: d.id)
    ])

    add_sheet(book, "ProAccessories", ["Patient ID", "Patient name", "Processor", "Processor serial number", "ProAccessory", "Quantity", "Date given", "Notes"], [
        [p.patient_code, p.name, d.model, d.serial_number, a.name, a.quantity, a.given_on, a.notes]
        for p in patients for d in sorted(p.devices, key=lambda d: d.id) for a in d.pro_accessories
    ])

    counsellings = [(p, c) for p in patients for c in sorted(p.counsellings, key=lambda c: c.id)]
    add_sheet(book, "Counselling", ["Counselling number", "Patient ID", "Patient name", "Start date", "Finish date", "Outcome", "Notes", "Sessions"], [
        [c.id, p.patient_code, p.name, c.start_date, c.end_date, words(c.outcome) or "Undecided", c.notes, len(c.sessions)] for p, c in counsellings
    ])
    add_sheet(book, "Counselling sessions", ["Counselling number", "Patient ID", "Patient name", "Date", "Comment", "Recorded by"], [
        [c.id, p.patient_code, p.name, s.session_date, s.comment, s.done_by] for p, c in counsellings for s in c.sessions
    ])

    trials = [(p, t) for p in patients for t in sorted(p.trials, key=lambda t: t.id)]
    add_sheet(book, "Trials", [
        "Trial number", "Patient ID", "Patient name", "Device type", "Model", "Product code", "Box bar code", "Device serial number", "Ear",
        "Description", "Trial start date", "Trial finish date", "Result", "Notes", "Fine-tuning sessions",
    ], [
        [t.id, p.patient_code, p.name, words(t.device_type), t.model, t.product_code, t.bar_code, t.serial_number, words(t.ear),
         t.device, t.start_date, t.end_date, words(t.result) or "Still on trial", t.notes, len(t.fine_tunings)]
        for p, t in trials
    ])
    add_sheet(book, "Fine tuning", ["Trial number", "Patient ID", "Patient name", "Date", "Comment", "Recorded by"], [
        [t.id, p.patient_code, p.name, f.session_date, f.comment, f.done_by] for p, t in trials for f in t.fine_tunings
    ])

    add_sheet(book, "Visits", ["Patient ID", "Patient name", "Visit date", "Purpose", "What was done", "Seen by"], [
        [p.patient_code, p.name, v.visit_date, v.purpose, v.notes, v.seen_by]
        for p in patients for v in sorted(p.visits, key=lambda v: (v.visit_date, v.id))
    ])
    add_sheet(book, "Reports", ["Patient ID", "Patient name", "Title", "Report date", "File name", "Uploaded by", "Uploaded on"], [
        [p.patient_code, p.name, r.title, r.report_date, r.filename, r.uploaded_by, when(r.uploaded_at)]
        for p in patients for r in sorted(p.reports, key=lambda r: r.id)
    ])

    # Leads that belong to a deleted patient are left out, as on the screens.
    leads = [
        lead for lead in db.scalars(select(Lead).options(selectinload(Lead.follow_ups)).order_by(Lead.id))
        if lead.patient_id is None or lead.patient_id in code
    ]
    add_sheet(book, "Leads", [
        "Lead number", "Name", "Phone", "WhatsApp number", "Email", "Age", "Sex", "City", "PIN code", "Country", "Interested in",
        "Source", "Referred by", "Status", "Next follow-up", "Notes", "Became patient", "Created on",
    ], [
        [lead.id, lead.name, lead.phone, lead.whatsapp, lead.email, lead.age, words(lead.sex), lead.city, lead.pin_code, lead.country,
         words(lead.interest), words(lead.source), lead.referred_by, words(lead.status), lead.next_follow_up, lead.notes,
         code.get(lead.patient_id, ""), when(lead.created_at)]
        for lead in leads
    ])
    add_sheet(book, "Lead follow-ups", ["Lead number", "Lead name", "Date", "How", "Note", "Done by"], [
        [lead.id, lead.name, when(f.done_at), words(f.method), f.note, f.done_by]
        for lead in leads for f in sorted(lead.follow_ups, key=lambda f: f.id)
    ])

    changes = db.scalars(select(ChangeLog).where(ChangeLog.patient_id.in_(code.keys())).order_by(ChangeLog.id)).all()
    add_sheet(book, "Change history", ["Date and time", "Patient ID", "Patient name", "By", "Action", "Section", "Item", "Field", "Before", "After"], [
        [when(c.at), code[c.patient_id], name[c.patient_id], c.user_name, words(c.action), c.section, c.item,
         ch.get("field", ""), ch.get("old", ""), ch.get("new", "")]
        for c in changes for ch in (c.changes or [{}])
    ])

    items = db.scalars(select(CatalogItem).options(selectinload(CatalogItem.fits)).order_by(CatalogItem.kind, CatalogItem.manufacturer, CatalogItem.model)).all()
    add_sheet(book, "Admin lists", ["List", "Manufacturer", "Model", "Product code", "Fits processor models", "Notes", "In use"], [
        [words(i.kind), i.manufacturer, i.model, i.product_code, ", ".join(f.model for f in i.fits), i.notes, i.active] for i in items
    ])

    add_sheet(book, "Users", ["Name", "Email", "Job title", "Main administrator", "Modules", "Active"], [
        [u.name, u.email, u.job_title, u.is_main_admin, "All" if u.is_main_admin else ", ".join(words(m) for m in u.modules or []), u.active]
        for u in db.scalars(select(User).order_by(User.id))
    ])
    return book


def _send(path: str, filename: str, media_type: str) -> FileResponse:
    return FileResponse(path, filename=filename, media_type=media_type, background=BackgroundTask(os.unlink, path))


@router.get("/data")
def export_data(_: User = Depends(require_main_admin), db: Session = Depends(get_db)):
    """Every record in the system as one Excel workbook."""
    fd, path = tempfile.mkstemp(suffix=".xlsx")
    os.close(fd)
    build_workbook(db).save(path)
    stamp = datetime.now(INDIA).strftime("%Y-%m-%d-%H%M")
    return _send(path, f"bioaide-data-{stamp}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/reports")
def export_reports(_: User = Depends(require_main_admin), db: Session = Depends(get_db)):
    """Every uploaded report file as one ZIP, in a folder per patient."""
    rows = db.execute(
        select(Report, Patient.patient_code, Patient.name)
        .join(Patient, Patient.id == Report.patient_id)
        .where(Patient.deleted_at.is_(None))
        .order_by(Patient.id, Report.id)
    ).all()
    fd, path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    missing = []
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for report, patient_code, patient_name in rows:
            safe = lambda text: re.sub(r"[^A-Za-z0-9 ._-]", "_", text).strip() or "file"  # noqa: E731
            entry = f"{patient_code} {safe(patient_name)}/{report.id} {safe(report.filename)}"
            try:
                archive.writestr(entry, storage.load(report.storage_key))
            except Exception:
                missing.append(entry)
        if missing:
            archive.writestr("FILES-NOT-FOUND.txt", "These reports are listed in the system but their files could not be read:\n" + "\n".join(missing))
        if not rows:
            archive.writestr("NO-REPORTS.txt", "No report files have been uploaded.")
    stamp = datetime.now(INDIA).strftime("%Y-%m-%d-%H%M")
    return _send(path, f"bioaide-report-files-{stamp}.zip", "application/zip")
