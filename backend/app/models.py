from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

# The six office modules the main administrator can grant.
MODULES = ["leads_patients", "billing", "inventory", "reminders", "online_orders", "reports"]

LEAD_SOURCES = ["social_media", "phone", "walk_in", "referral", "email", "website", "other"]
LEAD_INTERESTS = ["cochlear_implant", "ci_accessories", "hearing_test", "hearing_aid", "other"]
LEAD_STATUSES = ["new", "in_follow_up", "converted", "closed"]
FOLLOW_UP_METHODS = ["whatsapp", "email", "call", "visit"]
DEVICE_TYPES = ["hearing_aid", "cochlear_implant"]


def now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    job_title: Mapped[str] = mapped_column(String(80), default="")
    is_main_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    modules: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    def can(self, module: str) -> bool:
        return self.is_main_admin or module in (self.modules or [])


class Lead(Base):
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    phone: Mapped[str] = mapped_column(String(30), default="", index=True)
    whatsapp: Mapped[str] = mapped_column(String(30), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    city: Mapped[str] = mapped_column(String(80), default="")
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sex: Mapped[str] = mapped_column(String(10), default="")
    pin_code: Mapped[str] = mapped_column(String(12), default="")
    country: Mapped[str] = mapped_column(String(60), default="India")
    source: Mapped[str] = mapped_column(String(30), default="other")
    interest: Mapped[str] = mapped_column(String(30), default="other")
    referred_by: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    next_follow_up: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    patient_id: Mapped[int | None] = mapped_column(ForeignKey("patients.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    follow_ups: Mapped[list["FollowUp"]] = relationship(
        back_populates="lead", cascade="all, delete-orphan", order_by="FollowUp.id.desc()"
    )


class FollowUp(Base):
    __tablename__ = "follow_ups"
    id: Mapped[int] = mapped_column(primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id"), index=True)
    method: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(Text, default="")
    done_by: Mapped[str] = mapped_column(String(120), default="")
    done_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    lead: Mapped[Lead] = relationship(back_populates="follow_ups")


class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sex: Mapped[str] = mapped_column(String(10), default="")
    father_name: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(30), default="", index=True)
    whatsapp: Mapped[str] = mapped_column(String(30), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    city: Mapped[str] = mapped_column(String(80), default="")
    pin_code: Mapped[str] = mapped_column(String(12), default="")
    country: Mapped[str] = mapped_column(String(60), default="India")
    current_device: Mapped[str] = mapped_column(String(200), default="")
    source: Mapped[str] = mapped_column(String(30), default="other")  # how they came to the clinic
    referred_by: Mapped[str] = mapped_column(String(120), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    # Cochlear implant case details (blank for other patients).
    ci_counselling_done: Mapped[bool] = mapped_column(Boolean, default=False)
    ci_hospital: Mapped[str] = mapped_column(String(160), default="")
    ci_hospital_type: Mapped[str] = mapped_column(String(20), default="")  # private / government
    ci_city: Mapped[str] = mapped_column(String(80), default="")
    ci_surgery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # A deleted patient is never removed from the database. It is only marked here and then
    # left out of every screen, list, search, count and duplicate check.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deleted_by: Mapped[str] = mapped_column(String(120), default="")
    devices: Mapped[list["PatientDevice"]] = relationship(
        back_populates="patient", cascade="all, delete-orphan", order_by="PatientDevice.id.desc()"
    )
    visits: Mapped[list["Visit"]] = relationship(
        back_populates="patient", cascade="all, delete-orphan", order_by="Visit.visit_date.desc(), Visit.id.desc()"
    )
    trials: Mapped[list["Trial"]] = relationship(
        back_populates="patient", cascade="all, delete-orphan", order_by="Trial.start_date.desc(), Trial.id.desc()"
    )
    reports: Mapped[list["Report"]] = relationship(
        back_populates="patient", cascade="all, delete-orphan", order_by="Report.id.desc()"
    )


class PatientDevice(Base):
    __tablename__ = "patient_devices"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    device_type: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(160), default="")
    product_code: Mapped[str] = mapped_column(String(80), default="")
    bar_code: Mapped[str] = mapped_column(String(120), default="")
    serial_number: Mapped[str] = mapped_column(String(120), default="", index=True)
    ear: Mapped[str] = mapped_column(String(10), default="")  # left / right / both
    fitted_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    warranty_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    next_service_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    patient: Mapped[Patient] = relationship(back_populates="devices")


class Trial(Base):
    """A device a patient tries before deciding. Active until a result is recorded."""

    __tablename__ = "trials"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    device: Mapped[str] = mapped_column(String(200), default="")  # free-text description of what is being tried
    device_type: Mapped[str] = mapped_column(String(30), default="hearing_aid")
    model: Mapped[str] = mapped_column(String(160), default="")
    product_code: Mapped[str] = mapped_column(String(80), default="")
    bar_code: Mapped[str] = mapped_column(String(120), default="")
    serial_number: Mapped[str] = mapped_column(String(120), default="")
    ear: Mapped[str] = mapped_column(String(10), default="")  # left / right / both
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    result: Mapped[str] = mapped_column(String(20), default="", index=True)  # "" = active, bought, abandoned
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    patient: Mapped["Patient"] = relationship(back_populates="trials")
    fine_tunings: Mapped[list["FineTuning"]] = relationship(
        back_populates="trial", cascade="all, delete-orphan", order_by="FineTuning.session_date, FineTuning.id"
    )


class FineTuning(Base):
    """One fine-tuning session during a trial. A trial usually has three or four."""

    __tablename__ = "fine_tunings"
    id: Mapped[int] = mapped_column(primary_key=True)
    trial_id: Mapped[int] = mapped_column(ForeignKey("trials.id"), index=True)
    session_date: Mapped[date] = mapped_column(Date)
    comment: Mapped[str] = mapped_column(Text, default="")
    done_by: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    trial: Mapped["Trial"] = relationship(back_populates="fine_tunings")


class ChangeLog(Base):
    """One entry in a patient's change history. Added by the system, never edited."""

    __tablename__ = "change_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    user_name: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(20))  # added / changed / deleted
    section: Mapped[str] = mapped_column(String(40))  # Patient details, Device, Trial, Visit, Report...
    item: Mapped[str] = mapped_column(String(200), default="")  # which device, trial, visit or report
    changes: Mapped[list] = mapped_column(JSON, default=list)  # [{field, old, new}]


class Visit(Base):
    __tablename__ = "visits"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    visit_date: Mapped[date] = mapped_column(Date)
    purpose: Mapped[str] = mapped_column(String(160), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    seen_by: Mapped[str] = mapped_column(String(120), default="")
    patient: Mapped[Patient] = relationship(back_populates="visits")


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    report_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    storage_key: Mapped[str] = mapped_column(String(300))
    uploaded_by: Mapped[str] = mapped_column(String(120), default="")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    patient: Mapped[Patient] = relationship(back_populates="reports")
