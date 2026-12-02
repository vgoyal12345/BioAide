import os
import tempfile

tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/test.db"
os.environ["UPLOAD_DIR"] = f"{tmp}/uploads"
os.environ["ADMIN_EMAIL"] = "owner@clinic.example.com"
os.environ["ADMIN_PASSWORD"] = "owner-pass-1"
os.environ["S3_BUCKET"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def admin(client):
    return login(client, "owner@clinic.example.com", "owner-pass-1")


def test_login_rejects_wrong_password(client):
    r = client.post("/api/auth/login", json={"email": "owner@clinic.example.com", "password": "nope"})
    assert r.status_code == 401


def test_requires_login(client):
    assert client.get("/api/leads").status_code == 401
    assert client.get("/api/patients").status_code == 401


def test_module_access_is_enforced(client, admin):
    r = client.post(
        "/api/users",
        headers=admin,
        json={"name": "Stock Clerk", "email": "stock@clinic.example.com", "password": "stock-pass-1", "modules": ["inventory"]},
    )
    assert r.status_code == 201, r.text
    clerk = login(client, "stock@clinic.example.com", "stock-pass-1")
    assert client.get("/api/leads", headers=clerk).status_code == 403
    assert client.get("/api/patients", headers=clerk).status_code == 403
    assert client.get("/api/users", headers=clerk).status_code == 403  # main admin only
    assert client.get("/api/dashboard", headers=clerk).json() == {}

    # Main admin grants the module; access opens.
    uid = r.json()["id"]
    r = client.put(
        f"/api/users/{uid}",
        headers=admin,
        json={"name": "Stock Clerk", "modules": ["inventory", "leads_patients"], "active": True},
    )
    assert r.status_code == 200
    assert client.get("/api/leads", headers=clerk).status_code == 200

    # Deactivated users are locked out even with a valid token.
    client.put(f"/api/users/{uid}", headers=admin, json={"name": "Stock Clerk", "modules": [], "active": False})
    assert client.get("/api/leads", headers=clerk).status_code == 401


def test_unknown_module_rejected(client, admin):
    r = client.post(
        "/api/users",
        headers=admin,
        json={"name": "X", "email": "x@clinic.example.com", "password": "password-1", "modules": ["payroll"]},
    )
    assert r.status_code == 422


def test_lead_to_patient_flow(client, admin):
    r = client.post(
        "/api/leads",
        headers=admin,
        json={
            "name": "Ravi Kumar",
            "phone": "9800000001",
            "source": "referral",
            "interest": "cochlear_implant",
            "referred_by": "Dr Mehta",
            "city": "Patna",
        },
    )
    assert r.status_code == 201, r.text
    lead = r.json()
    assert lead["status"] == "new"

    r = client.post(
        f"/api/leads/{lead['id']}/follow-ups",
        headers=admin,
        json={"method": "call", "note": "Explained options", "next_follow_up": "2020-01-01"},
    )
    assert r.status_code == 201
    assert r.json()["status"] == "in_follow_up"
    assert len(r.json()["follow_ups"]) == 1

    due = client.get("/api/leads?due=true", headers=admin).json()
    assert due["total"] == 1

    # Marking converted by hand is refused; conversion creates the patient ID.
    bad = client.put(f"/api/leads/{lead['id']}", headers=admin, json={**lead, "status": "converted"})
    assert bad.status_code == 400

    r = client.post(f"/api/leads/{lead['id']}/convert", headers=admin)
    assert r.status_code == 201, r.text
    patient = r.json()
    assert patient["patient_code"].startswith("BA-")
    assert patient["name"] == "Ravi Kumar" and patient["referred_by"] == "Dr Mehta"

    assert client.post(f"/api/leads/{lead['id']}/convert", headers=admin).status_code == 409
    lead = client.get(f"/api/leads/{lead['id']}", headers=admin).json()
    assert lead["status"] == "converted" and lead["patient_id"] == patient["id"]
    assert client.get("/api/leads?due=true", headers=admin).json()["total"] == 0


def test_patient_history_and_reports(client, admin):
    r = client.post(
        "/api/patients",
        headers=admin,
        json={"name": "Asha Singh", "age": 62, "sex": "female", "father_name": "R Singh", "whatsapp": "9800000002"},
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    code = r.json()["patient_code"]

    r = client.post(
        f"/api/patients/{pid}/devices",
        headers=admin,
        json={
            "device_type": "hearing_aid",
            "model": "Model X",
            "bar_code": "BOX-111",
            "serial_number": "SN-XYZ-9",
            "fitted_on": "2026-11-01",
            "warranty_until": "2028-11-01",
            "next_service_on": "2027-02-01",
        },
    )
    assert r.status_code == 201, r.text
    r = client.post(
        f"/api/patients/{pid}/visits", headers=admin, json={"visit_date": "2026-11-01", "purpose": "Fitting"}
    )
    assert r.status_code == 201

    # Report upload: wrong type refused, PDF accepted and downloadable.
    bad = client.post(
        f"/api/patients/{pid}/reports",
        headers=admin,
        data={"title": "Script"},
        files={"file": ("x.html", b"<script>", "text/html")},
    )
    assert bad.status_code == 400
    r = client.post(
        f"/api/patients/{pid}/reports",
        headers=admin,
        data={"title": "Audiogram", "report_date": "2026-11-01"},
        files={"file": ("audiogram.pdf", b"%PDF-1.4 test", "application/pdf")},
    )
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    f = client.get(f"/api/patients/{pid}/reports/{rid}/file", headers=admin)
    assert f.status_code == 200 and f.content == b"%PDF-1.4 test"
    assert client.get(f"/api/patients/{pid}/reports/{rid}/file").status_code == 401
    # A report cannot be fetched through another patient's address.
    assert client.get(f"/api/patients/{pid + 999}/reports/{rid}/file", headers=admin).status_code == 404

    detail = client.get(f"/api/patients/{pid}", headers=admin).json()
    assert len(detail["devices"]) == 1 and len(detail["visits"]) == 1 and len(detail["reports"]) == 1

    # Search by patient ID and by device serial number.
    assert client.get(f"/api/patients?q={code}", headers=admin).json()["total"] == 1
    assert client.get("/api/patients?q=SN-XYZ", headers=admin).json()["total"] == 1
    assert client.get("/api/patients?q=nobody-here", headers=admin).json()["total"] == 0

    assert client.delete(f"/api/patients/{pid}/reports/{rid}", headers=admin).status_code == 204
    assert client.get(f"/api/patients/{pid}/reports/{rid}/file", headers=admin).status_code == 404


def test_main_admin_cannot_be_deactivated(client, admin):
    me = client.get("/api/auth/me", headers=admin).json()
    r = client.put(
        f"/api/users/{me['id']}", headers=admin, json={"name": me["name"], "modules": [], "active": False}
    )
    assert r.status_code == 400
