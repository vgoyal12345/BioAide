from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .models import MODULES

Source = Literal["social_media", "phone", "walk_in", "referral", "email", "website", "other"]
Interest = Literal["cochlear_implant", "ci_accessories", "hearing_test", "hearing_aid", "other"]
Sex = Literal["", "male", "female", "other"]
LeadStatus = Literal["new", "in_follow_up", "converted", "closed"]
Method = Literal["whatsapp", "email", "call", "visit"]
DeviceType = Literal["hearing_aid", "cochlear_implant", "processor", "charger_accessory"]
CatalogKind = Literal["hearing_aid", "implant", "processor", "pro_accessory", "charger_accessory"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- login and users ----
class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(ORM):
    id: int
    name: str
    email: EmailStr
    job_title: str
    is_main_admin: bool
    modules: list[str]
    active: bool


class TokenOut(BaseModel):
    token: str
    user: UserOut


class UserBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    job_title: str = ""
    modules: list[str] = []
    active: bool = True

    @field_validator("modules")
    @classmethod
    def known_modules(cls, v: list[str]) -> list[str]:
        unknown = [m for m in v if m not in MODULES]
        if unknown:
            raise ValueError(f"Unknown modules: {unknown}")
        return sorted(set(v), key=MODULES.index)


class UserCreate(UserBase):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)


class UserUpdate(UserBase):
    password: str | None = Field(default=None, min_length=8, max_length=72)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=72)


# ---- leads ----
class LeadIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str = ""
    whatsapp: str = ""
    email: str = ""
    city: str = ""
    age: int | None = Field(default=None, ge=0, le=130)
    sex: Sex = ""
    pin_code: str = Field(default="", max_length=12)
    country: str = Field(default="India", max_length=60)
    source: Source = "other"
    interest: Interest = "other"
    referred_by: str = ""
    status: LeadStatus = "new"
    next_follow_up: date | None = None
    notes: str = ""


class PatientMatch(BaseModel):
    id: int
    patient_code: str
    name: str
    phone: str
    city: str
    reason: str


class FollowUpIn(BaseModel):
    method: Method
    note: str = ""
    next_follow_up: date | None = None


class FollowUpOut(ORM):
    id: int
    method: str
    note: str
    done_by: str
    done_at: datetime


class LeadOut(ORM):
    id: int
    name: str
    phone: str
    whatsapp: str
    email: str
    city: str
    age: int | None
    sex: str
    pin_code: str
    country: str
    source: str
    interest: str
    referred_by: str
    status: str
    next_follow_up: date | None
    notes: str
    patient_id: int | None
    created_at: datetime


class LeadDetail(LeadOut):
    follow_ups: list[FollowUpOut]


# ---- patients ----
class PatientIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    date_of_birth: date | None = None
    age: int | None = Field(default=None, ge=0, le=130)
    sex: Literal["", "male", "female", "other"] = ""
    father_name: str = ""
    phone: str = ""
    whatsapp: str = ""
    email: str = ""
    address: str = ""
    city: str = ""
    pin_code: str = Field(default="", max_length=12)
    country: str = Field(default="India", max_length=60)
    current_device: str = ""
    source: Source = "other"
    referred_by: str = ""
    notes: str = ""
    ci_counselling_done: bool = False
    ci_hospital: str = ""
    ci_hospital_type: Literal["", "private", "government"] = ""
    ci_city: str = ""
    ci_surgery_date: date | None = None
    # Read when the patient is registered. Later edits of the details do not change it.
    patient_type: Literal["", "hearing_aid", "cochlear_implant", "other"] = ""
    treatment_details: str = ""


class DeviceIn(BaseModel):
    device_type: DeviceType
    model: str = ""
    product_code: str = ""
    bar_code: str = ""
    serial_number: str = ""
    ear: Literal["", "left", "right", "both"] = ""
    fitted_on: date | None = None
    warranty_until: date | None = None
    next_service_on: date | None = None
    notes: str = ""
    catalog_item_id: int | None = None  # the entry in the admin list this was picked from


class PatientTypeIn(BaseModel):
    patient_type: Literal["hearing_aid", "cochlear_implant", "other"]


class ProAccessoryIn(BaseModel):
    catalog_item_id: int | None = None
    name: str = Field(default="", max_length=200)
    given_on: date | None = None
    quantity: int = Field(default=1, ge=1, le=999)
    notes: str = ""


class ProAccessoryOut(ORM, ProAccessoryIn):
    id: int


class DeviceOut(ORM, DeviceIn):
    id: int
    device_type: str
    ear: str
    pro_accessories: list[ProAccessoryOut] = []


class CatalogIn(BaseModel):
    kind: CatalogKind
    manufacturer: str = Field(default="", max_length=120)
    model: str = Field(min_length=1, max_length=160)
    product_code: str = Field(default="", max_length=80)
    notes: str = ""
    active: bool = True
    fits: list[int] = []  # ProAccessories only: ids of the processor models it fits


class CatalogOut(ORM):
    id: int
    kind: str
    manufacturer: str
    model: str
    product_code: str
    notes: str
    active: bool
    fits: list[int]

    @field_validator("fits", mode="before")
    @classmethod
    def ids_only(cls, v):
        return [getattr(item, "id", item) for item in v or []]


class CounsellingSessionIn(BaseModel):
    session_date: date
    comment: str = ""


class CounsellingSessionOut(ORM, CounsellingSessionIn):
    id: int
    done_by: str


class CounsellingIn(BaseModel):
    start_date: date
    end_date: date | None = None
    outcome: Literal["", "going_ahead", "not_going_ahead"] = ""
    notes: str = ""

    @model_validator(mode="after")
    def dates_in_order(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("The finish date cannot be before the start date")
        return self


class CounsellingOut(ORM, CounsellingIn):
    id: int
    outcome: str
    sessions: list[CounsellingSessionOut] = []


class TrialIn(BaseModel):
    device: str = Field(default="", max_length=200)
    device_type: Literal["hearing_aid"] = "hearing_aid"  # only hearing aids go out on trial
    model: str = Field(default="", max_length=160)
    product_code: str = Field(default="", max_length=80)
    bar_code: str = Field(default="", max_length=120)
    serial_number: str = Field(default="", max_length=120)
    ear: Literal["", "left", "right", "both"] = ""
    catalog_item_id: int | None = None
    start_date: date
    end_date: date | None = None
    result: Literal["", "bought", "abandoned"] = ""
    notes: str = ""

    @model_validator(mode="after")
    def dates_in_order(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("The finish date cannot be before the start date")
        return self


class FineTuningIn(BaseModel):
    session_date: date
    comment: str = ""


class FineTuningOut(ORM, FineTuningIn):
    id: int
    done_by: str


class TrialOut(ORM):
    id: int
    patient_id: int
    device: str
    device_type: str
    model: str
    product_code: str
    bar_code: str
    serial_number: str
    ear: str
    catalog_item_id: int | None = None
    start_date: date
    end_date: date | None
    result: str
    notes: str
    fine_tunings: list[FineTuningOut] = []


class TrialRow(TrialOut):
    """A trial with the patient it belongs to, for the trial lists."""
    patient_name: str
    patient_code: str
    patient_phone: str


class VisitIn(BaseModel):
    visit_date: date
    purpose: str = ""
    notes: str = ""


class VisitOut(ORM, VisitIn):
    id: int
    seen_by: str


class ReportOut(ORM):
    id: int
    title: str
    report_date: date | None
    filename: str
    content_type: str
    uploaded_by: str
    uploaded_at: datetime


class PatientOut(ORM):
    id: int
    patient_code: str
    name: str
    date_of_birth: date | None
    age: int | None
    sex: str
    father_name: str
    phone: str
    whatsapp: str
    email: str
    address: str
    city: str
    pin_code: str
    country: str
    current_device: str
    source: str
    referred_by: str
    notes: str
    ci_counselling_done: bool
    ci_hospital: str
    ci_hospital_type: str
    ci_city: str
    ci_surgery_date: date | None
    ci_case: bool
    patient_type: str
    treatment_details: str
    created_at: datetime


class PatientDetail(PatientOut):
    devices: list[DeviceOut]
    counsellings: list[CounsellingOut]
    trials: list[TrialOut]
    visits: list[VisitOut]
    reports: list[ReportOut]


class FieldChange(BaseModel):
    field: str
    old: str
    new: str


class ChangeLogOut(ORM):
    id: int
    at: datetime
    user_name: str
    action: str
    section: str
    item: str
    changes: list[FieldChange]


class ExistingRecord(BaseModel):
    """A lead or patient that already has the phone number or email being registered."""
    kind: Literal["patient", "lead"]
    id: int
    code: str  # patient ID, empty for leads
    name: str
    phone: str
    email: str
    city: str
    status: str  # lead status, empty for patients
    reason: str


class Page(BaseModel):
    total: int
    items: list
