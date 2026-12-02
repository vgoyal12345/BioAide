from contextlib import asynccontextmanager
from datetime import date

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .db import Base, SessionLocal, engine, get_db
from .models import Lead, Patient, PatientDevice, User
from .routers import auth, leads, patients
from .security import current_user, hash_password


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
    Base.metadata.create_all(engine)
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
        out["patients"] = db.scalar(select(func.count()).select_from(Patient))
        out["services_due"] = db.scalar(
            select(func.count()).select_from(PatientDevice).where(PatientDevice.next_service_on <= today)
        )
    return out
