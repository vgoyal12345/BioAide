"""Change history for a patient record: who added or changed what, and when.

Entries are only ever added. There is no way to edit or delete them through the system.
"""
from datetime import date, datetime

from sqlalchemy.orm import Session

from .models import ChangeLog, User

LABELS = {
    "name": "Name",
    "father_name": "Father's name",
    "date_of_birth": "Date of birth",
    "whatsapp": "WhatsApp number",
    "pin_code": "PIN code",
    "current_device": "Device used before coming to us",
    "source": "How they came to us",
    "referred_by": "Referred by",
    "ci_counselling_done": "Counselling done",
    "ci_hospital": "Hospital",
    "ci_hospital_type": "Hospital type",
    "ci_city": "City of surgery",
    "ci_surgery_date": "Surgery date",
    "device": "Description",
    "device_type": "Device type",
    "product_code": "Product code",
    "bar_code": "Box bar code",
    "serial_number": "Device serial number",
    "fitted_on": "Date fitted or sold",
    "warranty_until": "Warranty until",
    "next_service_on": "Next service date",
    "start_date": "Trial start date",
    "end_date": "Trial finish date",
    "visit_date": "Visit date",
    "session_date": "Session date",
    "patient_type": "Patient type",
    "treatment_details": "Treatment details",
    "outcome": "Outcome",
    "given_on": "Date given",
    "comment": "Comment",
    "notes": "Notes",
}


def label(field: str) -> str:
    return LABELS.get(field) or field.replace("_", " ").capitalize()


def show(value) -> str:
    """A value as staff would read it."""
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (date, datetime)):
        return value.strftime("%d %b %Y")
    text = str(value)
    return text.replace("_", " ") if text.islower() and "_" in text and " " not in text else text


def filled(values: dict) -> list[dict]:
    """For a new record: every field that was given a value."""
    return [{"field": label(k), "old": "", "new": show(v)} for k, v in values.items() if show(v) not in ("", "No")]


def differences(obj, new_values: dict) -> list[dict]:
    """For an edit: each field whose value is about to change, with before and after."""
    out = []
    for key, new in new_values.items():
        old = getattr(obj, key)
        if show(old) != show(new):
            out.append({"field": label(key), "old": show(old), "new": show(new)})
    return out


def record(db: Session, patient_id: int, user: User | str, action: str, section: str, item: str = "", changes: list[dict] | None = None) -> None:
    db.add(
        ChangeLog(
            patient_id=patient_id,
            user_name=user if isinstance(user, str) else user.name,
            action=action,
            section=section,
            item=item[:200],
            changes=changes or [],
        )
    )
