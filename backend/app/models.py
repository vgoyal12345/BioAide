from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

# The six office modules the main administrator can grant.
MODULES = ["leads_patients", "billing", "inventory", "reminders", "online_orders", "reports"]

LEAD_SOURCES = ["social_media", "phone", "walk_in", "referral", "email", "website", "other"]
LEAD_INTERESTS = ["cochlear_implant", "ci_accessories", "hearing_test", "hearing_aid", "other"]
LEAD_STATUSES = ["new", "in_follow_up", "converted", "closed"]
FOLLOW_UP_METHODS = ["whatsapp", "email", "call", "visit"]
PATIENT_TYPES = ["hearing_aid", "cochlear_implant", "other"]
# "charger_accessory" is the Chargers/Accessories list on a patient record: same fields as a
# device, and open to every type of patient.
DEVICE_TYPES = ["hearing_aid", "cochlear_implant", "processor", "charger_accessory"]
# Admin lists. A patient's hearing aid, implant or processor is picked from the list of its kind.
CATALOG_KINDS = ["hearing_aid", "implant", "processor", "pro_accessory", "charger_accessory"]
CATALOG_KIND_FOR_DEVICE = {"hearing_aid": "hearing_aid", "cochlear_implant": "implant", "processor": "processor", "charger_accessory": "charger_accessory"}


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
    # True once "Add" is pressed under Cochlear implant case; opens the four implant sections.
    ci_case: Mapped[bool] = mapped_column(Boolean, default=False)
    # Chosen at registration: "hearing_aid", "cochlear_implant" or "other" ("" only on patients from
    # before this rule). It decides which sections the patient record shows. Only the main
    # administrator can change it afterwards. ci_case follows this field.
    patient_type: Mapped[str] = mapped_column(String(20), default="")
    # Free text, used for patients of type "other".
    treatment_details: Mapped[str] = mapped_column(Text, default="")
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
    counsellings: Mapped[list["Counselling"]] = relationship(
        back_populates="patient", cascade="all, delete-orphan", order_by="Counselling.start_date.desc(), Counselling.id.desc()"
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
    catalog_item_id: Mapped[int | None] = mapped_column(ForeignKey("catalog_items.id"), nullable=True)
    patient: Mapped[Patient] = relationship(back_populates="devices")
    # Only processors have ProAccessories.
    pro_accessories: Mapped[list["ProAccessory"]] = relationship(
        back_populates="device", cascade="all, delete-orphan", order_by="ProAccessory.id"
    )


class ProAccessory(Base):
    """A ProAccessory: an accessory of a cochlear implant processor, given with a patient's
    processor and tied to that processor's product code. Not to be confused with the general
    Chargers/Accessories list, which is a kind of device (device_type "charger_accessory")."""

    __tablename__ = "pro_accessories"
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("patient_devices.id"), index=True)
    catalog_item_id: Mapped[int | None] = mapped_column(ForeignKey("catalog_items.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    given_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    notes: Mapped[str] = mapped_column(Text, default="")
    device: Mapped[PatientDevice] = relationship(back_populates="pro_accessories")


# Which processor models a ProAccessory fits.
pro_accessory_fits = Table(
    "pro_accessory_fits",
    Base.metadata,
    Column("pro_accessory_id", ForeignKey("catalog_items.id"), primary_key=True),
    Column("processor_id", ForeignKey("catalog_items.id"), primary_key=True),
)


class CatalogItem(Base):
    """One entry in an admin list: a hearing aid, implant, processor, ProAccessory or charger/accessory model."""

    __tablename__ = "catalog_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    manufacturer: Mapped[str] = mapped_column(String(120), default="")
    model: Mapped[str] = mapped_column(String(160))
    product_code: Mapped[str] = mapped_column(String(80), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # For a ProAccessory: the processor models it fits.
    fits: Mapped[list["CatalogItem"]] = relationship(
        secondary=pro_accessory_fits,
        primaryjoin=lambda: CatalogItem.id == pro_accessory_fits.c.pro_accessory_id,
        secondaryjoin=lambda: CatalogItem.id == pro_accessory_fits.c.processor_id,
        order_by=lambda: CatalogItem.model,
    )


class Counselling(Base):
    """Cochlear implant counselling: one record with its sessions, shaped like a trial."""

    __tablename__ = "counsellings"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), default="")  # "" = undecided, going_ahead, not_going_ahead
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    patient: Mapped["Patient"] = relationship(back_populates="counsellings")
    sessions: Mapped[list["CounsellingSession"]] = relationship(
        back_populates="counselling", cascade="all, delete-orphan", order_by="CounsellingSession.session_date, CounsellingSession.id"
    )


class CounsellingSession(Base):
    __tablename__ = "counselling_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    counselling_id: Mapped[int] = mapped_column(ForeignKey("counsellings.id"), index=True)
    session_date: Mapped[date] = mapped_column(Date)
    comment: Mapped[str] = mapped_column(Text, default="")
    done_by: Mapped[str] = mapped_column(String(120), default="")
    counselling: Mapped[Counselling] = relationship(back_populates="sessions")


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
    catalog_item_id: Mapped[int | None] = mapped_column(ForeignKey("catalog_items.id"), nullable=True)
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
