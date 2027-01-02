"""Import existing patients from an Excel (.xlsx) or CSV file. Main administrator only.

The file is checked first and nothing is saved; the same file is then sent again to import.
Rows whose phone number or email already belongs to a patient are skipped, never merged.
"""
import csv
import io
import re
from datetime import date, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..db import get_db
from ..models import LEAD_SOURCES, Patient, PatientDevice, User
from ..security import require_main_admin
from .patients import _digits, next_patient_code

router = APIRouter(prefix="/api/patients/import", tags=["import"])

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000

# Column heading in the template -> (field, where it goes)
COLUMNS = [
    ("Name", "name", "patient"),
    ("Father's name", "father_name", "patient"),
    ("Age", "age", "patient"),
    ("Date of birth", "date_of_birth", "patient"),
    ("Sex", "sex", "patient"),
    ("Phone", "phone", "patient"),
    ("WhatsApp number", "whatsapp", "patient"),
    ("Email", "email", "patient"),
    ("Address", "address", "patient"),
    ("City", "city", "patient"),
    ("PIN code", "pin_code", "patient"),
    ("Country", "country", "patient"),
    ("Device used before", "current_device", "patient"),
    ("How they came to us", "source", "patient"),
    ("Referred by", "referred_by", "patient"),
    ("Notes", "notes", "patient"),
    ("Patient type", "patient_type", "patient"),
    ("Treatment details", "treatment_details", "patient"),
    ("Device type", "device_type", "device"),
    ("Device model", "model", "device"),
    ("Product code", "product_code", "device"),
    ("Device serial number", "serial_number", "device"),
    ("Ear", "ear", "device"),
    ("Date fitted", "fitted_on", "device"),
    ("Warranty until", "warranty_until", "device"),
    ("Next service date", "next_service_on", "device"),
]
# Other headings people commonly use for the same thing.
ALIASES = {
    "patientname": "name", "fullname": "name", "fathername": "father_name", "fathersname": "father_name",
    "dob": "date_of_birth", "birthdate": "date_of_birth", "gender": "sex", "mobile": "phone", "mobileno": "phone",
    "mobilenumber": "phone", "phoneno": "phone", "phonenumber": "phone", "contact": "phone", "contactno": "phone",
    "whatsapp": "whatsapp", "whatsappno": "whatsapp", "emailid": "email", "emailaddress": "email",
    "pin": "pin_code", "pincode": "pin_code", "zip": "pin_code", "source": "source", "referredby": "referred_by",
    "type": "patient_type", "typeofpatient": "patient_type", "treatment": "treatment_details",
    "remarks": "notes", "comments": "notes", "model": "model", "serialnumber": "serial_number", "serialno": "serial_number",
    "fittedon": "fitted_on", "fittingdate": "fitted_on", "warranty": "warranty_until", "nextservice": "next_service_on",
}


# What people may type in the "Patient type" column. Blank leaves the type to be chosen later.
PATIENT_TYPE = {
    "": "", "notchosen": "", "hearingaid": "hearing_aid", "ha": "hearing_aid", "hearingaidpatient": "hearing_aid",
    "cochlearimplant": "cochlear_implant", "ci": "cochlear_implant", "implant": "cochlear_implant",
    "cochlearimplantpatient": "cochlear_implant", "other": "other", "others": "other", "otherpatient": "other",
}


def _key(heading) -> str:
    return re.sub(r"[^a-z0-9]", "", str(heading or "").lower())


HEADINGS = {_key(h): f for h, f, _ in COLUMNS} | ALIASES
WHERE = {f: w for _, f, w in COLUMNS}
DATE_FIELDS = {"date_of_birth", "fitted_on", "warranty_until", "next_service_on"}
DATE_FORMATS = ["%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d/%m/%y", "%d-%m-%y"]
SEX = {"m": "male", "male": "male", "f": "female", "female": "female", "other": "other", "o": "other"}
EAR = {"l": "left", "left": "left", "r": "right", "right": "right", "both": "both", "b": "both", "bilateral": "both"}
DEVICE_TYPE = {
    "hearingaid": "hearing_aid", "ha": "hearing_aid", "aid": "hearing_aid",
    "cochlearimplant": "cochlear_implant", "ci": "cochlear_implant", "implant": "cochlear_implant",
}


def _text(value) -> str:
    """A cell as text. Excel stores phone numbers as numbers, so 9876543210.0 becomes 9876543210."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, (datetime, date)):
        return value.strftime("%d/%m/%Y")
    return str(value).strip()


def _date(value, label: str, problems: list[str]) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    problems.append(f"{label}: '{text}' is not a date (use DD/MM/YYYY)")
    return None


def read_rows(filename: str, data: bytes) -> list[dict]:
    """Rows of the first sheet as {field: raw value}, with the sheet's row number under '_row'."""
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook

        try:
            sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        except Exception:
            raise HTTPException(400, "This file could not be opened as an Excel workbook")
        table = sheet.iter_rows(values_only=True)
    elif name.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        table = csv.reader(io.StringIO(text))
    else:
        raise HTTPException(400, "Upload an Excel file (.xlsx) or a CSV file (.csv)")

    header = None
    rows: list[dict] = []
    for number, cells in enumerate(table, start=1):
        cells = list(cells)
        if all(_text(c) == "" for c in cells):
            continue
        if header is None:
            header = [HEADINGS.get(_key(c)) for c in cells]
            if "name" not in header:
                raise HTTPException(400, "The first row must hold the column headings, including 'Name'. Download the template to see them.")
            continue
        row = {"_row": number}
        for field, cell in zip(header, cells):
            if field and field not in row:
                row[field] = cell
        rows.append(row)
        if len(rows) > MAX_ROWS:
            raise HTTPException(400, f"The file has more than {MAX_ROWS} rows. Split it into smaller files.")
    if header is None:
        raise HTTPException(400, "The file is empty")
    return rows


def clean(row: dict) -> tuple[dict, dict | None, list[str]]:
    """Turn one sheet row into patient values, optional device values, and a list of problems."""
    problems: list[str] = []
    p = {f: _text(row.get(f)) for f, w in WHERE.items() if w == "patient" and f not in DATE_FIELDS}
    d = {f: _text(row.get(f)) for f, w in WHERE.items() if w == "device" and f not in DATE_FIELDS}

    if not p["name"]:
        problems.append("Name is missing")
    if p["age"]:
        try:
            p["age"] = int(float(p["age"]))
            if not 0 <= p["age"] <= 130:
                raise ValueError
        except ValueError:
            problems.append(f"Age: '{row.get('age')}' is not a valid age")
            p["age"] = None
    else:
        p["age"] = None
    if p["sex"]:
        sex = SEX.get(p["sex"].lower())
        if sex is None:
            problems.append(f"Sex: '{p['sex']}' is not Male, Female or Other")
        p["sex"] = sex or ""
    p["date_of_birth"] = _date(row.get("date_of_birth"), "Date of birth", problems)
    p["whatsapp"] = p["whatsapp"] or p["phone"]
    p["country"] = p["country"] or "India"
    kind = _key(p["patient_type"])
    if kind not in PATIENT_TYPE:
        problems.append(f"Patient type: '{p['patient_type']}' is not Hearing aid, Cochlear implant or Other")
    p["patient_type"] = PATIENT_TYPE.get(kind, "")
    source = _key(p["source"])
    p["source"] = next((s for s in LEAD_SOURCES if _key(s) == source), "other")
    if p["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", p["email"]):
        problems.append(f"Email: '{p['email']}' is not an email address")
    for field, limit in (("name", 120), ("father_name", 120), ("phone", 30), ("whatsapp", 30), ("email", 200), ("city", 80), ("pin_code", 12), ("country", 60), ("current_device", 200), ("referred_by", 120)):
        if len(p[field]) > limit:
            problems.append(f"{audit.label(field)} is longer than {limit} characters")

    dates = {f: _date(row.get(f), audit.label(f), problems) for f in ("fitted_on", "warranty_until", "next_service_on")}
    device = None
    if any(d.values()) or any(dates.values()):
        kind = DEVICE_TYPE.get(_key(d["device_type"]))
        if kind is None:
            problems.append("Device type must be 'Hearing aid' or 'Cochlear implant' when device details are given")
        ear = EAR.get(d["ear"].lower(), "") if d["ear"] else ""
        if d["ear"] and not ear:
            problems.append(f"Ear: '{d['ear']}' is not Left, Right or Both")
        device = {**d, **dates, "device_type": kind or "hearing_aid", "ear": ear}
        # The device says what type of patient this is. A row cannot say one type and carry the other's device.
        if p["patient_type"] not in ("", device["device_type"]):
            problems.append("Patient type does not match the device type on this row")
        p["patient_type"] = device["device_type"]
    return p, device, problems


@router.get("/template")
def template(_: User = Depends(require_main_admin)):
    """An empty Excel sheet with the right column headings and one example row."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    book = Workbook()
    sheet = book.active
    sheet.title = "Patients"
    sheet.append([h for h, _, _ in COLUMNS])
    sheet.append([
        "Example Patient (delete this row)", "Father Name", 54, "15/03/1972", "Female", "9876543210", "", "name@example.com",
        "12 Park Road", "New Delhi", "110017", "India", "", "Referral", "Dr Example", "",
        "Hearing aid", "Model X", "PX-100", "SN-12345", "Right", "10/06/2025", "10/06/2027", "10/12/2026",
    ])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for column in sheet.columns:
        sheet.column_dimensions[column[0].column_letter].width = 20
    sheet.freeze_panes = "A2"
    out = io.BytesIO()
    book.save(out)
    return Response(
        out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="bioaide-patient-import-template.xlsx"'},
    )


@router.post("")
async def import_patients(
    file: UploadFile = File(...),
    save: bool = Query(False, description="false checks the file only; true imports the rows that are ready"),
    user: User = Depends(require_main_admin),
    db: Session = Depends(get_db),
):
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(400, "The file is larger than 5 MB")
    rows = read_rows(file.filename or "", data)

    # Phone numbers and emails already on record, to catch people who are already patients.
    numbers: dict[str, str] = {}
    emails: dict[str, str] = {}
    for p in db.execute(select(Patient.patient_code, Patient.phone, Patient.whatsapp, Patient.email).where(Patient.deleted_at.is_(None))):
        for n in (_digits(p.phone), _digits(p.whatsapp)):
            if len(n) == 10:
                numbers[n] = f"patient {p.patient_code}"
        if p.email:
            emails[p.email.strip().lower()] = f"patient {p.patient_code}"

    results = []
    imported = 0
    for row in rows:
        values, device, problems = clean(row)
        entry = {"row": row["_row"], "name": values["name"], "phone": values["phone"], "status": "ready", "detail": ""}
        mine = {n for n in (_digits(values["phone"]), _digits(values["whatsapp"])) if len(n) == 10}
        email = values["email"].strip().lower()
        clash = next((numbers[n] for n in mine if n in numbers), None) or (emails.get(email) if email else None)
        if problems:
            entry.update(status="error", detail="; ".join(problems))
        elif clash:
            entry.update(status="duplicate", detail=f"Same phone number or email as {clash}")
        else:
            # Later rows in the same file with this phone or email count as duplicates of this one.
            for n in mine:
                numbers[n] = f"row {row['_row']} of this file"
            if email:
                emails[email] = f"row {row['_row']} of this file"
            if save:
                patient = Patient(patient_code=next_patient_code(db), ci_case=values["patient_type"] == "cochlear_implant", **values)
                db.add(patient)
                db.flush()
                audit.record(db, patient.id, user, "added", "Patient", "Imported from a file", audit.filled(values))
                if device:
                    db.add(PatientDevice(patient_id=patient.id, **device))
                    audit.record(db, patient.id, user, "added", "Device", "Imported from a file", audit.filled(device))
                entry.update(status="imported", detail=patient.patient_code)
                imported += 1
        results.append(entry)
    if save:
        db.commit()

    count = lambda status: sum(1 for r in results if r["status"] == status)  # noqa: E731
    return {
        "saved": save,
        "total": len(results),
        "ready": count("ready"),
        "imported": imported,
        "duplicates": count("duplicate"),
        "errors": count("error"),
        # Every row that needs attention, and a sample of the rest.
        "rows": [r for r in results if r["status"] in ("error", "duplicate")][:500] + [r for r in results if r["status"] in ("ready", "imported")][:20],
    }
