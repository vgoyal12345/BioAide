from contextlib import asynccontextmanager
from datetime import date

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, inspect, or_, select, text, update
from sqlalchemy.orm import Session

from .config import settings
from .db import Base, SessionLocal, engine, get_db
from . import schemas
from .models import Lead, Patient, PatientDevice, Trial, User
from .routers import auth, catalog, exporter, importer, leads, patients
from .security import current_user, hash_password, require_module


def add_missing_columns() -> None:
    """Add columns that exist in the code but not yet in the database.

    New fields are added to tables already in use without touching existing rows. This covers
    simple additions only; renames or type changes need a proper migration.
    """
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue
            existing = {c["name"] for c in inspector.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing:
                    continue
                ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col.type.compile(engine.dialect)}'
                default = col.default.arg if col.default is not None and col.default.is_scalar else None
                if isinstance(default, bool):
                    ddl += f" DEFAULT {'TRUE' if default else 'FALSE'}"
                elif isinstance(default, (int, float)):
                    ddl += f" DEFAULT {default}"
                elif isinstance(default, str):
                    escaped = default.replace("'", "''")
                    ddl += f" DEFAULT '{escaped}'"
                if not col.nullable and default is not None:
                    ddl += " NOT NULL"
                conn.execute(text(ddl))


def rename_to_pro_accessories() -> None:
    """Processor accessories are called ProAccessories everywhere, so that they are never confused
    with the general Chargers/Accessories list. A database from before that name keeps its data:
    its tables, column and stored labels are renamed here. Runs before the tables are created."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for old, new in (("device_accessories", "pro_accessories"), ("catalog_fits", "pro_accessory_fits")):
            if old in tables and new not in tables:
                conn.execute(text(f'ALTER TABLE "{old}" RENAME TO "{new}"'))
                tables = (tables - {old}) | {new}
    inspector = inspect(engine)
    with engine.begin() as conn:
        if "pro_accessory_fits" in tables and "accessory_id" in {c["name"] for c in inspector.get_columns("pro_accessory_fits")}:
            conn.execute(text('ALTER TABLE "pro_accessory_fits" RENAME COLUMN "accessory_id" TO "pro_accessory_id"'))
        if "catalog_items" in tables:
            conn.execute(text("UPDATE catalog_items SET kind = 'pro_accessory' WHERE kind = 'accessory'"))
        if "change_log" in tables:
            conn.execute(text("UPDATE change_log SET section = 'ProAccessory' WHERE section = 'Accessory'"))


def mark_existing_implant_cases() -> None:
    """Patients who had implant details before the implant case flag existed count as implant cases."""
    with SessionLocal() as db:
        with_implant = select(PatientDevice.patient_id).where(PatientDevice.device_type == "cochlear_implant")
        db.execute(
            update(Patient)
            .where(
                Patient.ci_case.is_(False),
                or_(Patient.ci_hospital != "", Patient.ci_surgery_date.is_not(None), Patient.ci_counselling_done.is_(True), Patient.id.in_(with_implant)),
            )
            .values(ci_case=True)
            .execution_options(synchronize_session=False)
        )
        # Patients from before the "one type per patient" rule: implant cases stay implant patients;
        # the rest become hearing aid patients if they already have a hearing aid or a trial.
        db.execute(update(Patient).where(Patient.patient_type == "", Patient.ci_case.is_(True)).values(patient_type="cochlear_implant").execution_options(synchronize_session=False))
        with_aid = select(PatientDevice.patient_id).where(PatientDevice.device_type == "hearing_aid")
        db.execute(
            update(Patient)
            .where(Patient.patient_type == "", or_(Patient.id.in_(with_aid), Patient.id.in_(select(Trial.patient_id))))
            .values(patient_type="hearing_aid")
            .execution_options(synchronize_session=False)
        )
        db.commit()


def create_first_admin() -> None:
    """On an empty database, create the main administrator from the settings."""
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(User)) == 0:
            db.add(
                User(
                    name=settings.admin_name,
                    email=settings.admin_email.lower(),
                    password_hash=hash_password(settings.admin_password),
                    job_title="Owner",
                    is_main_admin=True,
                )
            )
            db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Outside local SQLite use, refuse to start with the built-in placeholder secrets.
    if not settings.database_url.startswith("sqlite"):
        if len(settings.secret_key) < 32 or settings.admin_password == "change-me-now":
            raise RuntimeError("Set SECRET_KEY (32+ characters) and ADMIN_PASSWORD before starting")
    rename_to_pro_accessories()
    Base.metadata.create_all(engine)
    add_missing_columns()
    mark_existing_implant_cases()
    create_first_admin()
    yield


app = FastAPI(title="BioAide clinic system", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(leads.router)
app.include_router(catalog.router)
app.include_router(exporter.router)
app.include_router(importer.router)
app.include_router(patients.router)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/dashboard")
def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Counts for the office home screen. Only modules the user can open are filled."""
    out: dict = {}
    if user.can("leads_patients"):
        today = date.today()
        open_leads = Lead.status.in_(["new", "in_follow_up"])
        out["open_leads"] = db.scalar(select(func.count()).select_from(Lead).where(open_leads))
        out["follow_ups_due"] = db.scalar(
            select(func.count()).select_from(Lead).where(open_leads, Lead.next_follow_up <= today)
        )
        live = Patient.deleted_at.is_(None)  # deleted patients are not counted anywhere
        out["patients"] = db.scalar(select(func.count()).select_from(Patient).where(live))
        out["active_trials"] = db.scalar(
            select(func.count()).select_from(Trial).join(Patient, Patient.id == Trial.patient_id).where(Trial.result == "", live)
        )
        out["services_due"] = db.scalar(
            select(func.count())
            .select_from(PatientDevice)
            .join(Patient, Patient.id == PatientDevice.patient_id)
            .where(PatientDevice.next_service_on <= today, Patient.deleted_at.is_(None))
        )
    return out


@app.get("/api/trials", response_model=list[schemas.TrialRow])
def list_trials(
    status: str = "active",
    _: User = Depends(require_module("leads_patients")),
    db: Session = Depends(get_db),
):
    """Trials across all patients: active (no result yet), abandoned or bought."""
    result = {"active": "", "abandoned": "abandoned", "bought": "bought"}.get(status)
    if result is None:
        return []
    rows = db.execute(
        select(Trial, Patient.name, Patient.patient_code, Patient.phone)
        .join(Patient, Patient.id == Trial.patient_id)
        .where(Trial.result == result, Patient.deleted_at.is_(None))
        .order_by(Trial.start_date.desc(), Trial.id.desc())
        .limit(500)
    )
    return [
        schemas.TrialRow(
            **schemas.TrialOut.model_validate(t).model_dump(),
            patient_name=name, patient_code=code, patient_phone=phone,
        )
        for t, name, code, phone in rows
    ]
