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


LIST_FOR = {"hearing_aid": "hearing_aid", "cochlear_implant": "implant", "processor": "processor", "charger_accessory": "charger_accessory"}


def _pick_from_lists(c):
    """Devices and trials must be picked from an admin list. Most tests are about something else
    and just name a model, so for those the model is first put in the right list and then picked.
    A test that passes "catalog_item_id" itself (even as None) is left exactly as written."""
    import re

    real_post, real_put, made = c.post, c.put, {}

    def picked(url, kw):
        body = kw.get("json")
        kind = LIST_FOR.get(body.get("device_type", "hearing_aid")) if isinstance(body, dict) else None
        if not (kind and "catalog_item_id" not in body and re.search(r"/(devices|trials)(/\d+)?$", url) and kw.get("headers")):
            return kw
        owner = login(c, "owner@clinic.example.com", "owner-pass-1")
        key = (kind, body.get("model", ""))
        code = body.get("product_code") or ""
        if key not in made:
            n = len(made) + 1
            entry = {"kind": kind, "model": body.get("model") or f"Unnamed {n}", "product_code": code or (f"AUTO-{n}" if kind == "processor" else "")}
            r = real_post("/api/catalog", headers=owner, json=entry)
            assert r.status_code == 201, r.text
            made[key] = r.json()
        elif code and made[key]["product_code"] != code:  # the same model named again with another product code
            r = real_put(f"/api/catalog/{made[key]['id']}", headers=owner, json={**made[key], "product_code": code})
            assert r.status_code == 200, r.text
            made[key] = r.json()
        return {**kw, "json": {**body, "catalog_item_id": made[key]["id"]}}

    c.post = lambda url, **kw: real_post(url, **picked(url, kw))
    c.put = lambda url, **kw: real_put(url, **picked(url, kw))
    return c


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield _pick_from_lists(c)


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
    # The follow-up history is shown on the patient, and the converted lead can no longer be changed.
    history = client.get(f"/api/patients/{patient['id']}/leads", headers=admin).json()
    assert len(history) == 1 and history[0]["follow_ups"][0]["note"] == "Explained options"
    assert client.put(f"/api/leads/{lead['id']}", headers=admin, json={**lead, "notes": "changed"}).status_code == 400
    r = client.post(f"/api/leads/{lead['id']}/follow-ups", headers=admin, json={"method": "call", "note": "late"})
    assert r.status_code == 400
    # A converted lead leaves the leads list but can still be found under "Converted".
    assert lead["id"] not in [l["id"] for l in client.get("/api/leads", headers=admin).json()["items"]]
    assert lead["id"] in [l["id"] for l in client.get("/api/leads?status=converted", headers=admin).json()["items"]]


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


def test_new_lead_fields_and_whatsapp_default(client, admin):
    r = client.post(
        "/api/leads",
        headers=admin,
        json={"name": "Meena Rao", "phone": "9811122233", "interest": "ci_accessories", "age": 41, "sex": "female", "pin_code": "110017"},
    )
    assert r.status_code == 201, r.text
    lead = r.json()
    assert lead["whatsapp"] == "9811122233"  # copied from phone when left blank
    assert lead["country"] == "India" and lead["pin_code"] == "110017" and lead["age"] == 41
    # Converting carries the new fields to the patient.
    p = client.post(f"/api/leads/{lead['id']}/convert", headers=admin).json()
    detail = client.get(f"/api/patients/{p['id']}", headers=admin).json()
    assert detail["age"] == 41 and detail["sex"] == "female" and detail["pin_code"] == "110017" and detail["country"] == "India"


def test_match_and_link_to_existing_patient(client, admin):
    p = client.post(
        "/api/patients", headers=admin, json={"name": "Suresh Chand Gupta", "phone": "+91 98100 55555", "email": "scg@example.com"}
    ).json()

    def match(**q):
        return client.get("/api/leads/match-patients", headers=admin, params=q).json()

    assert match(name="Someone Else", phone="9810055555")[0]["reason"] == "Same phone number"
    assert match(name="Someone Else", email="SCG@example.com")[0]["reason"] == "Same email"
    assert match(name="suresh  chand gupta")[0]["reason"] == "Same name"
    assert match(name="Suresh Chand Gupt")[0]["reason"] == "Similar name"
    assert match(name="Completely Different", phone="9000000000") == []
    assert match(name="Suresh Chand Gupta", phone="9810055555")[0]["id"] == p["id"]

    # A lead can no longer be attached to an existing patient: the field is ignored.
    r = client.post(
        "/api/leads", headers=admin, json={"name": "Suresh Chand Gupta", "phone": "9810055555", "patient_id": p["id"]}
    )
    assert r.status_code == 201 and r.json()["patient_id"] is None


def test_registration_lookup_finds_patients_and_leads(client, admin):
    pat = client.post(
        "/api/patients", headers=admin, json={"name": "Kavita Nair", "phone": "98765 43210", "email": "kavita@example.com", "source": "walk_in"}
    ).json()
    assert pat["whatsapp"] == "98765 43210" and pat["source"] == "walk_in"
    lead = client.post("/api/leads", headers=admin, json={"name": "Arjun Bose", "phone": "9123456780", "email": "arjun@example.com"}).json()

    def lookup(**q):
        return client.get("/api/patients/lookup", headers=admin, params=q).json()

    found = lookup(phone="+91-9876543210")
    assert [(f["kind"], f["id"], f["reason"]) for f in found] == [("patient", pat["id"], "Same phone number")]
    assert found[0]["code"] == pat["patient_code"]
    found = lookup(email="ARJUN@example.com")
    assert [(f["kind"], f["id"], f["reason"]) for f in found] == [("lead", lead["id"], "Same email")]
    # Either field may match; both kinds are returned together.
    assert {f["kind"] for f in lookup(phone="9876543210", email="arjun@example.com")} == {"patient", "lead"}
    assert lookup(phone="9000000001", email="nobody@example.com") == []
    assert lookup() == []
    # Any ONE of phone, WhatsApp or email matching is enough, even when the others differ.
    assert [f["kind"] for f in lookup(phone="9000000001", email="kavita@example.com")] == ["patient"]
    assert [f["kind"] for f in lookup(phone="9876543210", email="someone-else@example.com")] == ["patient"]
    # A number typed as WhatsApp matches a number stored as phone, and the other way round.
    assert [f["kind"] for f in lookup(whatsapp="9876543210")] == ["patient"]
    # Only the 10-digit number is compared: prefixes are ignored, shorter numbers never match.
    assert [f["kind"] for f in lookup(phone="09876543210")] == ["patient"]
    assert [f["kind"] for f in lookup(phone="0091 98765 43210")] == ["patient"]
    client.post("/api/patients", headers=admin, json={"name": "Landline Person", "phone": "26543210"})
    assert lookup(phone="26543210") == []
    assert lookup(phone="6543210") == []
    # Once a lead is converted it shows up as the patient, not as a lead.
    client.post(f"/api/leads/{lead['id']}/convert", headers=admin)
    assert [f["kind"] for f in lookup(phone="9123456780")] == ["patient"]
    assert client.get("/api/patients/lookup?phone=9876543210").status_code == 401


def test_convert_with_completed_details(client, admin):
    lead = client.post("/api/leads", headers=admin, json={"name": "Dev Malhotra", "phone": "9555500001", "source": "referral", "referred_by": "Dr Rao"}).json()
    client.post(f"/api/leads/{lead['id']}/follow-ups", headers=admin, json={"method": "call", "note": "Wants a hearing aid trial"})
    r = client.post(
        f"/api/leads/{lead['id']}/convert",
        headers=admin,
        json={"name": "Dev Malhotra", "father_name": "S Malhotra", "age": 67, "sex": "male", "phone": "9555500001",
              "address": "12 Park Road", "city": "New Delhi", "pin_code": "110001", "source": "referral", "referred_by": "Dr Rao"},
    )
    assert r.status_code == 201, r.text
    p = client.get(f"/api/patients/{r.json()['id']}", headers=admin).json()
    assert p["father_name"] == "S Malhotra" and p["address"] == "12 Park Road" and p["age"] == 67 and p["whatsapp"] == "9555500001"
    history = client.get(f"/api/patients/{p['id']}/leads", headers=admin).json()
    assert history[0]["status"] == "converted" and history[0]["follow_ups"][0]["note"] == "Wants a hearing aid trial"
    # A name is still required.
    other = client.post("/api/leads", headers=admin, json={"name": "Temp"}).json()
    assert client.post(f"/api/leads/{other['id']}/convert", headers=admin, json={"name": ""}).status_code == 422


def test_device_trials(client, admin):
    pid = client.post("/api/patients", headers=admin, json={"name": "Trial Patient", "phone": "9333300001"}).json()["id"]
    base = f"/api/patients/{pid}/trials"

    def listed(status):
        return [t["id"] for t in client.get(f"/api/trials?status={status}", headers=admin).json() if t["patient_id"] == pid]

    r = client.post(base, headers=admin, json={
        "device": "Hearing aid model X", "model": "Model X", "product_code": "PX-100", "bar_code": "BOX-777",
        "serial_number": "SN-TRIAL-1", "ear": "right", "start_date": "2026-12-01", "end_date": "2026-12-15", "notes": "Right ear"})
    assert r.status_code == 201, r.text
    t1 = r.json()
    assert t1["result"] == "" and t1["device_type"] == "hearing_aid" and t1["serial_number"] == "SN-TRIAL-1" and t1["ear"] == "right"
    # Only hearing aids can be put on trial.
    assert client.post(base, headers=admin, json={"device_type": "cochlear_implant", "start_date": "2026-12-01"}).status_code == 422
    t2 = client.post(base, headers=admin, json={"device": "Model Y", "start_date": "2026-11-01"}).json()
    assert sorted(listed("active")) == sorted([t1["id"], t2["id"]]) and listed("abandoned") == []
    row = [t for t in client.get("/api/trials?status=active", headers=admin).json() if t["id"] == t1["id"]][0]
    assert row["patient_name"] == "Trial Patient" and row["patient_code"].startswith("BA-")
    assert row["bar_code"] == "BOX-777" and row["product_code"] == "PX-100"

    # Recording a result ends the trial and moves it between the lists.
    r = client.put(f"{base}/{t2['id']}", headers=admin, json={"device": "Model Y", "start_date": "2026-11-01", "result": "abandoned", "notes": "Too loud"})
    assert r.status_code == 200 and r.json()["end_date"] is not None  # finish date filled in
    client.put(f"{base}/{t1['id']}", headers=admin, json={"device": "Hearing aid model X", "start_date": "2026-12-01", "end_date": "2026-12-15", "result": "bought"})
    assert listed("active") == [] and listed("abandoned") == [t2["id"]] and listed("bought") == [t1["id"]]

    detail = client.get(f"/api/patients/{pid}", headers=admin).json()
    assert len(detail["trials"]) == 2
    bad = client.post(base, headers=admin, json={"start_date": "2026-12-10", "end_date": "2026-12-01"})
    assert bad.status_code == 422
    assert client.get("/api/trials?status=active").status_code == 401
    assert "active_trials" in client.get("/api/dashboard", headers=admin).json()


def test_change_history(client, admin):
    pid = client.post("/api/patients", headers=admin, json={"name": "History Patient", "phone": "9444400001", "city": "Delhi"}).json()["id"]
    base = f"/api/patients/{pid}"
    full = client.get(base, headers=admin).json()
    editable = {k: full[k] for k in full if k not in ("id", "patient_code", "created_at", "devices", "trials", "visits", "reports")}

    client.put(base, headers=admin, json=editable)  # saving with nothing changed logs nothing
    client.put(base, headers=admin, json={**editable, "city": "Noida", "age": 40})
    client.put(base, headers=admin, json={**editable, "city": "Noida", "age": 40, "ci_hospital": "AIIMS", "ci_counselling_done": True})
    d = client.post(f"{base}/devices", headers=admin, json={"device_type": "hearing_aid", "model": "Model X", "serial_number": "SN-1"}).json()
    client.put(f"{base}/devices/{d['id']}", headers=admin, json={"device_type": "hearing_aid", "model": "Model X", "serial_number": "SN-1", "next_service_on": "2027-01-15"})
    t = client.post(f"{base}/trials", headers=admin, json={"model": "Trial Y", "start_date": "2026-12-01"}).json()
    client.put(f"{base}/trials/{t['id']}", headers=admin, json={"model": "Trial Y", "start_date": "2026-12-01", "result": "abandoned"})
    client.post(f"{base}/visits", headers=admin, json={"visit_date": "2026-12-02", "purpose": "Fitting"})
    r = client.post(f"{base}/reports", headers=admin, data={"title": "Audiogram"}, files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}).json()
    client.delete(f"{base}/reports/{r['id']}", headers=admin)

    h = client.get(f"{base}/history", headers=admin).json()
    assert [(e["action"], e["section"]) for e in h] == [
        ("added", "Patient"), ("changed", "Patient details"), ("changed", "Surgery details"),
        ("added", "Patient type"), ("added", "Device"), ("changed", "Device"), ("added", "Trial"), ("changed", "Trial"),
        ("added", "Visit"), ("added", "Report"), ("deleted", "Report"),
    ]
    assert all(e["user_name"] == "Main Administrator" for e in h)
    assert {"field": "City", "old": "Delhi", "new": "Noida"} in h[1]["changes"]
    assert {"field": "Age", "old": "", "new": "40"} in h[1]["changes"] and len(h[1]["changes"]) == 2
    assert {"field": "Counselling done", "old": "No", "new": "Yes"} in h[2]["changes"]
    assert h[5]["changes"] == [{"field": "Next service date", "old": "", "new": "15 Jan 2027"}]
    assert {"field": "Result", "old": "", "new": "abandoned"} in h[7]["changes"]
    # The history is read-only: there is no way to change or remove an entry.
    assert client.put(f"{base}/history", headers=admin, json={}).status_code == 405
    assert client.delete(f"{base}/history", headers=admin).status_code == 405
    assert client.get(f"{base}/history").status_code == 401
    # A patient created from a lead starts its history too.
    lead = client.post("/api/leads", headers=admin, json={"name": "Lead Person", "phone": "9444400002"}).json()
    p2 = client.post(f"/api/leads/{lead['id']}/convert", headers=admin).json()
    h2 = client.get(f"/api/patients/{p2['id']}/history", headers=admin).json()
    assert h2[0]["item"] == "Created from a lead"


def test_deleted_patient_stays_in_database_but_is_hidden_everywhere(client, admin):
    import sqlalchemy as sa

    from app.db import engine

    lead = client.post("/api/leads", headers=admin, json={"name": "Gone Person", "phone": "9666600001", "email": "gone@example.com"}).json()
    pid = client.post(f"/api/leads/{lead['id']}/convert", headers=admin).json()["id"]
    base = f"/api/patients/{pid}"
    client.post(f"{base}/devices", headers=admin, json={"device_type": "hearing_aid", "serial_number": "SN-GONE", "next_service_on": "2020-01-01"})
    client.post(f"{base}/trials", headers=admin, json={"model": "Gone trial", "start_date": "2026-12-01"})
    rep = client.post(f"{base}/reports", headers=admin, data={"title": "R"}, files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}).json()
    before = client.get("/api/dashboard", headers=admin).json()

    # Only the main administrator may delete a patient, even from staff with full module access.
    client.post("/api/users", headers=admin, json={"name": "Front Desk", "email": "desk@clinic.example.com", "password": "desk-pass-1",
                                                   "modules": ["leads_patients", "billing", "inventory", "reminders", "online_orders", "reports"]})
    desk = login(client, "desk@clinic.example.com", "desk-pass-1")
    assert client.delete(base, headers=desk).status_code == 403
    assert client.get(base, headers=desk).status_code == 200
    assert client.delete(base).status_code == 401

    assert client.delete(base, headers=admin).status_code == 204

    # Gone from every screen, list, search, count and duplicate check.
    assert client.get(base, headers=admin).status_code == 404
    assert client.get(f"{base}/history", headers=admin).status_code == 404
    assert client.get(f"{base}/reports/{rep['id']}/file", headers=admin).status_code == 404
    assert client.put(base, headers=admin, json={"name": "Back"}).status_code == 404
    assert client.post(f"{base}/visits", headers=admin, json={"visit_date": "2026-12-02"}).status_code == 404
    assert client.get("/api/patients?q=Gone Person", headers=admin).json()["total"] == 0
    assert client.get("/api/patients?q=SN-GONE", headers=admin).json()["total"] == 0
    assert client.get("/api/patients/lookup", headers=admin, params={"phone": "9666600001", "email": "gone@example.com"}).json() == []
    assert client.get("/api/leads/match-patients", headers=admin, params={"name": "Gone Person", "phone": "9666600001"}).json() == []
    assert all(t["patient_id"] != pid for t in client.get("/api/trials?status=active", headers=admin).json())
    assert lead["id"] not in [l["id"] for l in client.get("/api/leads?status=converted", headers=admin).json()["items"]]
    after = client.get("/api/dashboard", headers=admin).json()
    assert after["patients"] == before["patients"] - 1
    assert after["active_trials"] == before["active_trials"] - 1
    assert after["services_due"] == before["services_due"] - 1
    assert client.delete(base, headers=admin).status_code == 404  # already deleted

    # Still in the database, with everything attached, marked as deleted.
    with engine.begin() as conn:
        row = conn.execute(sa.text("SELECT name, deleted_at, deleted_by FROM patients WHERE id = :i"), {"i": pid}).one()
        assert row.name == "Gone Person" and row.deleted_at is not None and row.deleted_by == "Main Administrator"
        for table in ("patient_devices", "trials", "reports"):
            assert conn.execute(sa.text(f"SELECT COUNT(*) FROM {table} WHERE patient_id = :i"), {"i": pid}).scalar() == 1
        assert conn.execute(sa.text("SELECT COUNT(*) FROM change_log WHERE patient_id = :i AND action = 'deleted'"), {"i": pid}).scalar() == 1

    # The same phone number can be registered again, and patient IDs are never reused.
    fresh = client.post("/api/patients", headers=admin, json={"name": "New Person", "phone": "9666600001"}).json()
    assert fresh["id"] > pid


def test_fine_tuning_sessions_belong_to_a_trial(client, admin):
    pid = client.post("/api/patients", headers=admin, json={"name": "Tuning Patient", "phone": "9777700001"}).json()["id"]
    other = client.post("/api/patients", headers=admin, json={"name": "Other Patient", "phone": "9777700002"}).json()["id"]
    base = f"/api/patients/{pid}/trials"
    t1 = client.post(base, headers=admin, json={"model": "Model A", "start_date": "2026-12-01"}).json()
    t2 = client.post(base, headers=admin, json={"model": "Model B", "start_date": "2026-12-05"}).json()
    assert t1["fine_tunings"] == []

    # Sessions are listed in date order, whatever order they are entered in.
    client.post(f"{base}/{t1['id']}/fine-tunings", headers=admin, json={"session_date": "2026-12-10", "comment": "Reduced high-frequency gain"})
    r = client.post(f"{base}/{t1['id']}/fine-tunings", headers=admin, json={"session_date": "2026-12-04", "comment": "First adjustment"})
    assert r.status_code == 201, r.text
    sessions = r.json()["fine_tunings"]
    assert [s["session_date"] for s in sessions] == ["2026-12-04", "2026-12-10"]
    assert sessions[0]["done_by"] == "Main Administrator"
    client.post(f"{base}/{t1['id']}/fine-tunings", headers=admin, json={"session_date": "2026-12-15"})  # comment is optional

    # They belong to that trial only.
    detail = client.get(f"/api/patients/{pid}", headers=admin).json()
    by_id = {t["id"]: t for t in detail["trials"]}
    assert len(by_id[t1["id"]]["fine_tunings"]) == 3 and by_id[t2["id"]]["fine_tunings"] == []
    row = [t for t in client.get("/api/trials?status=active", headers=admin).json() if t["id"] == t1["id"]][0]
    assert len(row["fine_tunings"]) == 3

    # Editing, and refusing a session reached through the wrong trial or patient.
    sid = sessions[0]["id"]
    r = client.put(f"{base}/{t1['id']}/fine-tunings/{sid}", headers=admin, json={"session_date": "2026-12-04", "comment": "First adjustment, both programs"})
    assert r.status_code == 200 and r.json()["fine_tunings"][0]["comment"] == "First adjustment, both programs"
    assert client.put(f"{base}/{t2['id']}/fine-tunings/{sid}", headers=admin, json={"session_date": "2026-12-04"}).status_code == 404
    assert client.post(f"/api/patients/{other}/trials/{t1['id']}/fine-tunings", headers=admin, json={"session_date": "2026-12-04"}).status_code == 404
    assert client.post(f"{base}/{t1['id']}/fine-tunings", headers=admin, json={"comment": "no date"}).status_code == 422

    # Each session shows in the patient's change history.
    h = [e for e in client.get(f"/api/patients/{pid}/history", headers=admin).json() if e["section"] == "Fine tuning"]
    assert [e["action"] for e in h] == ["added", "added", "added", "changed"]
    assert {"field": "Comment", "old": "First adjustment", "new": "First adjustment, both programs"} in h[-1]["changes"]


def test_import_patients_from_excel_and_csv(client, admin):
    import io

    from openpyxl import Workbook, load_workbook

    # The template opens and carries the headings the importer reads.
    t = client.get("/api/patients/import/template", headers=admin)
    assert t.status_code == 200
    headings = [c.value for c in load_workbook(io.BytesIO(t.content)).active[1]]
    assert headings[0] == "Name" and "Device serial number" in headings and "Phone" in headings

    client.post("/api/patients", headers=admin, json={"name": "Already Here", "phone": "9123456001", "email": "here@example.com"})

    book = Workbook()
    sheet = book.active
    sheet.append(["Name", "Mobile No", "Gender", "Age", "DOB", "Email", "City", "Device type", "Device model", "Device serial number", "Ear", "Date fitted", "Next service date", "Unknown column"])
    from datetime import datetime as dt
    sheet.append(["Import One", 9123456010.0, "F", 61, dt(1965, 3, 15), "one@example.com", "Delhi", "Hearing aid", "Model X", "IMP-SN-1", "R", "10/06/2025", "10-12-2026", "ignored"])
    sheet.append(["Import Two", "98888 00011", "male", "", "", "", "Noida", "", "", "", "", "", "", ""])
    sheet.append([None] * 14)  # blank rows are skipped
    sheet.append(["Dup Of Existing", "+91 9123456001", "", "", "", "", "", "", "", "", "", "", "", ""])
    sheet.append(["Dup By Email", "9123456012", "", "", "", "HERE@example.com", "", "", "", "", "", "", "", ""])
    sheet.append(["Dup In File", "9123456010", "", "", "", "", "", "", "", "", "", "", "", ""])
    sheet.append(["", "9123456013", "", "", "", "", "", "", "", "", "", "", "", ""])
    sheet.append(["Bad Values", "9123456014", "X", "abc", "31/02/2020", "not-an-email", "", "", "", "", "", "", "", ""])
    sheet.append(["Device Without Type", "9123456015", "", "", "", "", "", "", "Model Z", "SN-Z", "", "", "", ""])
    out = io.BytesIO()
    book.save(out)
    upload = lambda: {"file": ("patients.xlsx", out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}  # noqa: E731

    before = client.get("/api/patients", headers=admin).json()["total"]
    check = client.post("/api/patients/import", headers=admin, files=upload()).json()
    assert (check["saved"], check["total"], check["ready"], check["duplicates"], check["errors"]) == (False, 8, 2, 3, 3)
    assert client.get("/api/patients", headers=admin).json()["total"] == before  # checking saves nothing
    by_name = {r["name"]: r for r in check["rows"]}
    assert "patient BA-" in by_name["Dup Of Existing"]["detail"] and "patient BA-" in by_name["Dup By Email"]["detail"]
    assert "row 2 of this file" in by_name["Dup In File"]["detail"]
    assert by_name[""]["detail"] == "Name is missing" and by_name[""]["row"] == 8
    for expected in ("Sex", "Age", "Date of birth", "Email"):
        assert expected in by_name["Bad Values"]["detail"]
    assert "Device type" in by_name["Device Without Type"]["detail"]

    done = client.post("/api/patients/import?save=true", headers=admin, files=upload()).json()
    assert (done["saved"], done["imported"], done["duplicates"], done["errors"]) == (True, 2, 3, 3)
    assert client.get("/api/patients", headers=admin).json()["total"] == before + 2
    one = client.get("/api/patients?q=IMP-SN-1", headers=admin).json()["items"][0]
    detail = client.get(f"/api/patients/{one['id']}", headers=admin).json()
    assert (detail["name"], detail["phone"], detail["whatsapp"], detail["sex"], detail["age"]) == ("Import One", "9123456010", "9123456010", "female", 61)
    assert detail["date_of_birth"] == "1965-03-15" and detail["country"] == "India" and detail["patient_code"].startswith("BA-")
    device = detail["devices"][0]
    assert (device["device_type"], device["ear"], device["fitted_on"], device["next_service_on"]) == ("hearing_aid", "right", "2025-06-10", "2026-12-10")
    history = client.get(f"/api/patients/{one['id']}/history", headers=admin).json()
    assert [h["item"] for h in history] == ["Imported from a file", "Imported from a file"]

    # Importing the same file again adds nobody: everyone is now a duplicate.
    again = client.post("/api/patients/import?save=true", headers=admin, files=upload()).json()
    assert again["imported"] == 0 and again["duplicates"] == 5

    # CSV works too; other file types and files without a Name column are refused.
    csv_file = {"file": ("p.csv", "Name,Phone,City\nCsv Person,9123456020,Pune\n".encode(), "text/csv")}
    assert client.post("/api/patients/import?save=true", headers=admin, files=csv_file).json()["imported"] == 1
    assert client.post("/api/patients/import", headers=admin, files={"file": ("p.pdf", b"%PDF", "application/pdf")}).status_code == 400
    assert client.post("/api/patients/import", headers=admin, files={"file": ("p.csv", b"Phone,City\n1,2\n", "text/csv")}).status_code == 400
    assert client.post("/api/patients/import", headers=admin, files={"file": ("p.xlsx", b"not a workbook", "application/octet-stream")}).status_code == 400

    # Main administrator only.
    client.post("/api/users", headers=admin, json={"name": "Importer Staff", "email": "imp@clinic.example.com", "password": "imp-pass-12", "modules": ["leads_patients"]})
    staff = login(client, "imp@clinic.example.com", "imp-pass-12")
    assert client.post("/api/patients/import", headers=staff, files=upload()).status_code == 403
    assert client.get("/api/patients/import/template", headers=staff).status_code == 403


def test_export_everything(client, admin):
    import io
    import zipfile

    from openpyxl import load_workbook

    # A patient with one of everything, a formula-looking note, and a deleted patient.
    lead = client.post("/api/leads", headers=admin, json={"name": "Export Lead", "phone": "9222200001", "interest": "ci_accessories"}).json()
    client.post(f"/api/leads/{lead['id']}/follow-ups", headers=admin, json={"method": "call", "note": "Export follow-up"})
    pid = client.post(f"/api/leads/{lead['id']}/convert", headers=admin).json()["id"]
    base = f"/api/patients/{pid}"
    full = client.get(base, headers=admin).json()
    editable = {k: full[k] for k in full if k not in ("id", "patient_code", "created_at", "devices", "trials", "visits", "reports")}
    client.put(base, headers=admin, json={**editable, "notes": "=HYPERLINK(\"http://x\",\"click\")", "date_of_birth": "1970-05-06", "address": "1 Export Road"})
    client.post(f"{base}/devices", headers=admin, json={"device_type": "hearing_aid", "model": "Exp Model", "serial_number": "EXP-SN-1", "ear": "left", "fitted_on": "2026-01-02"})
    t = client.post(f"{base}/trials", headers=admin, json={"model": "Exp Trial", "start_date": "2026-12-01", "bar_code": "EXP-BAR"}).json()
    client.post(f"{base}/trials/{t['id']}/fine-tunings", headers=admin, json={"session_date": "2026-12-05", "comment": "Export tuning"})
    client.post(f"{base}/visits", headers=admin, json={"visit_date": "2026-12-06", "purpose": "Export visit"})
    client.post(f"{base}/reports", headers=admin, data={"title": "Export report"}, files={"file": ("exp report.pdf", b"%PDF-1.4 export", "application/pdf")})
    gone = client.post("/api/patients", headers=admin, json={"name": "Export Deleted Person", "phone": "9222200002"}).json()["id"]
    client.delete(f"/api/patients/{gone}", headers=admin)

    r = client.get("/api/export/data", headers=admin)
    assert r.status_code == 200 and "bioaide-data-" in r.headers["content-disposition"]
    book = load_workbook(io.BytesIO(r.content))
    assert book.sheetnames == ["Patients", "Devices", "ProAccessories", "Counselling", "Counselling sessions", "Trials", "Fine tuning", "Visits", "Reports", "Leads", "Lead follow-ups", "Change history", "Admin lists", "Users"]

    def rows(sheet):
        data = list(book[sheet].iter_rows(values_only=True))
        return [dict(zip(data[0], line)) for line in data[1:]]

    patients = rows("Patients")
    assert len(patients) == client.get("/api/patients", headers=admin).json()["total"]
    mine = [p for p in patients if p["Patient ID"] == full["patient_code"]][0]
    assert mine["Name"] == "Export Lead" and mine["Address"] == "1 Export Road" and mine["Device serial number"] == "EXP-SN-1"
    assert mine["Date of birth"].date().isoformat() == "1970-05-06" and mine["Ear"] == "Left"
    # A note that looks like a formula is exported as plain text, not as a formula.
    cell = [c for c in book["Patients"]["P"] if c.value and "HYPERLINK" in str(c.value)][0]
    assert cell.data_type == "s"
    assert not any("Export Deleted Person" in str(v) for sheet in book.sheetnames for line in book[sheet].iter_rows(values_only=True) for v in line)

    assert [d for d in rows("Devices") if d["Device serial number"] == "EXP-SN-1"][0]["Patient ID"] == full["patient_code"]
    trial = [x for x in rows("Trials") if x["Model"] == "Exp Trial"][0]
    assert trial["Result"] == "Still on trial" and trial["Fine-tuning sessions"] == 1 and trial["Box bar code"] == "EXP-BAR"
    assert [f for f in rows("Fine tuning") if f["Comment"] == "Export tuning"][0]["Trial number"] == trial["Trial number"]
    assert any(v["Purpose"] == "Export visit" for v in rows("Visits"))
    assert any(x["File name"] == "exp report.pdf" for x in rows("Reports"))
    exported_lead = [x for x in rows("Leads") if x["Name"] == "Export Lead"][0]
    assert exported_lead["Status"] == "Converted" and exported_lead["Became patient"] == full["patient_code"] and exported_lead["Interested in"] == "CI accessories"
    assert any(f["Note"] == "Export follow-up" for f in rows("Lead follow-ups"))
    assert any(c["Field"] == "Address" and c["After"] == "1 Export Road" for c in rows("Change history"))
    users = rows("Users")
    assert any(u["Main administrator"] == "Yes" for u in users)
    assert not any("password" in str(k).lower() for k in users[0]) and b"$2b$" not in r.content

    # The Patients sheet can be fed straight back into the import: here everyone is already on record.
    check = client.post("/api/patients/import", headers=admin, files={"file": ("export.xlsx", r.content, "application/octet-stream")}).json()
    assert check["errors"] == 0 and check["total"] == len(patients)

    z = client.get("/api/export/reports", headers=admin)
    assert z.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(z.content))
    entry = [n for n in archive.namelist() if n.endswith("exp report.pdf")][0]
    assert entry.startswith(full["patient_code"] + " Export Lead/") and archive.read(entry) == b"%PDF-1.4 export"

    # Main administrator only.
    client.post("/api/users", headers=admin, json={"name": "Export Staff", "email": "exp@clinic.example.com", "password": "exp-pass-12", "modules": ["leads_patients", "reports"]})
    staff = login(client, "exp@clinic.example.com", "exp-pass-12")
    assert client.get("/api/export/data", headers=staff).status_code == 403
    assert client.get("/api/export/reports", headers=staff).status_code == 403
    assert client.get("/api/export/data").status_code == 401


def test_admin_lists(client, admin):
    def add(**body):
        return client.post("/api/catalog", headers=admin, json=body)

    ha = add(kind="hearing_aid", manufacturer="Phonak", model="Audeo L90", product_code="PH-L90").json()
    imp = add(kind="implant", manufacturer="Cochlear", model="CI632", product_code="CI632").json()
    p1 = add(kind="processor", manufacturer="Cochlear", model="Nucleus 8", product_code="CP1110").json()
    p2 = add(kind="processor", manufacturer="Cochlear", model="Kanso 2", product_code="CP1150").json()
    acc = add(kind="pro_accessory", manufacturer="Cochlear", model="Slimline coil", product_code="P1630", fits=[p1["id"]])
    assert acc.status_code == 201, acc.text
    acc = acc.json()
    assert acc["fits"] == [p1["id"]]

    # The same model cannot be entered twice in a list; an accessory only links to processors.
    assert add(kind="processor", manufacturer="cochlear", model="nucleus  8").status_code == 409
    assert add(kind="pro_accessory", model="Bad link", fits=[imp["id"]]).status_code == 400
    # Accessories hang off a processor's product code: a processor must have its own, and an accessory at least one link.
    assert add(kind="processor", manufacturer="Cochlear", model="No code").status_code == 400
    assert add(kind="processor", manufacturer="Cochlear", model="Same code", product_code="cp1110").status_code == 409
    assert add(kind="pro_accessory", model="Linked to nothing").status_code == 400
    assert add(kind="implant", model="Has fits", fits=[p1["id"]]).status_code == 400
    assert add(kind="spare", model="X").status_code == 422

    # Editing: link the accessory to a second processor, then retire it.
    r = client.put(f"/api/catalog/{acc['id']}", headers=admin, json={**acc, "fits": [p1["id"], p2["id"]]})
    assert r.status_code == 200 and sorted(r.json()["fits"]) == sorted([p1["id"], p2["id"]])
    assert client.put(f"/api/catalog/{acc['id']}", headers=admin, json={**acc, "kind": "implant", "fits": []}).status_code == 400
    retired = add(kind="hearing_aid", model="Old Model").json()
    client.put(f"/api/catalog/{retired['id']}", headers=admin, json={**retired, "active": False})
    listed = [i["model"] for i in client.get("/api/catalog?kind=hearing_aid", headers=admin).json()]
    assert "Audeo L90" in listed and "Old Model" not in listed
    assert "Old Model" in [i["model"] for i in client.get("/api/catalog?kind=hearing_aid&include_retired=true", headers=admin).json()]

    # Staff can read the lists to pick from them, but only the main administrator can change them.
    client.post("/api/users", headers=admin, json={"name": "List Staff", "email": "lists@clinic.example.com", "password": "list-pass-12", "modules": ["leads_patients"]})
    staff = login(client, "lists@clinic.example.com", "list-pass-12")
    assert client.get("/api/catalog?kind=processor", headers=staff).status_code == 200
    assert client.post("/api/catalog", headers=staff, json={"kind": "implant", "model": "Nope"}).status_code == 403
    assert client.put(f"/api/catalog/{ha['id']}", headers=staff, json=ha).status_code == 403


def test_cochlear_implant_case(client, admin):
    items = {i["model"]: i for i in client.get("/api/catalog", headers=admin).json()}
    ha, imp, p1, p2, acc = items["Audeo L90"], items["CI632"], items["Nucleus 8"], items["Kanso 2"], items["Slimline coil"]
    only_p1 = client.post("/api/catalog", headers=admin, json={"kind": "pro_accessory", "model": "N8 battery", "fits": [p1["id"]]}).json()

    pid = client.post("/api/patients", headers=admin, json={"name": "Implant Patient", "phone": "9555511111"}).json()["id"]
    base = f"/api/patients/{pid}"
    assert client.get(base, headers=admin).json()["ci_case"] is False
    # Implant sections are closed until the case is added.
    assert client.post(f"{base}/counsellings", headers=admin, json={"start_date": "2026-12-01"}).status_code == 400
    assert client.post(f"{base}/devices", headers=admin, json={"device_type": "processor", "catalog_item_id": p1["id"]}).status_code == 400

    # "Add" asks nothing and just opens the case.
    r = client.post(f"{base}/implant-case", headers=admin)
    assert r.status_code == 200 and r.json()["ci_case"] is True and r.json()["counsellings"] == []
    client.post(f"{base}/implant-case", headers=admin)  # pressing it again changes nothing

    # 1. Counselling, shaped like a trial with sessions.
    c = client.post(f"{base}/counsellings", headers=admin, json={"start_date": "2026-12-01", "notes": "Family meeting"}).json()
    assert c["outcome"] == "" and c["sessions"] == []
    client.post(f"{base}/counsellings/{c['id']}/sessions", headers=admin, json={"session_date": "2026-12-08", "comment": "Explained surgery"})
    r = client.post(f"{base}/counsellings/{c['id']}/sessions", headers=admin, json={"session_date": "2026-12-03", "comment": "First talk"}).json()
    assert [s["session_date"] for s in r["sessions"]] == ["2026-12-03", "2026-12-08"]
    r = client.put(f"{base}/counsellings/{c['id']}", headers=admin, json={"start_date": "2026-12-01", "outcome": "going_ahead", "notes": "Family meeting"}).json()
    assert r["outcome"] == "going_ahead" and r["end_date"] is not None
    assert client.post(f"{base}/counsellings", headers=admin, json={"start_date": "2026-12-10", "end_date": "2026-12-01"}).status_code == 422

    # 2. Surgery details use the existing fields.
    full = client.get(base, headers=admin).json()
    editable = {k: full[k] for k in full if k not in ("id", "patient_code", "created_at", "devices", "trials", "visits", "reports", "counsellings")}
    client.put(base, headers=admin, json={**editable, "ci_hospital": "AIIMS", "ci_hospital_type": "government", "ci_city": "New Delhi", "ci_surgery_date": "2027-01-15"})

    # 3. Implant, picked from the Implants list: model and product code fill in.
    i = client.post(f"{base}/devices", headers=admin, json={"device_type": "cochlear_implant", "catalog_item_id": imp["id"], "serial_number": "IMP-1", "ear": "right", "fitted_on": "2027-01-15"})
    assert i.status_code == 201, i.text
    assert (i.json()["model"], i.json()["product_code"]) == ("Cochlear CI632", "CI632")
    # A model from the wrong list is refused.
    assert client.post(f"{base}/devices", headers=admin, json={"device_type": "cochlear_implant", "catalog_item_id": p1["id"]}).status_code == 400
    assert client.post(f"{base}/devices", headers=admin, json={"device_type": "hearing_aid", "catalog_item_id": imp["id"]}).status_code == 400

    # 4. Processor with accessories; only accessories listed for that processor model are accepted.
    proc = client.post(f"{base}/devices", headers=admin, json={"device_type": "processor", "catalog_item_id": p2["id"], "serial_number": "PROC-1", "ear": "right"}).json()
    r = client.post(f"{base}/devices/{proc['id']}/pro-accessories", headers=admin, json={"catalog_item_id": acc["id"], "given_on": "2027-02-01", "quantity": 2})
    assert r.status_code == 201, r.text
    a = r.json()["pro_accessories"][0]
    assert (a["name"], a["quantity"]) == ("Cochlear Slimline coil", 2)
    assert client.post(f"{base}/devices/{proc['id']}/pro-accessories", headers=admin, json={"catalog_item_id": only_p1["id"]}).status_code == 400
    assert client.post(f"{base}/devices/{proc['id']}/pro-accessories", headers=admin, json={"catalog_item_id": ha["id"]}).status_code == 400
    assert client.post(f"{base}/devices/{proc['id']}/pro-accessories", headers=admin, json={}).status_code == 400
    assert client.post(f"{base}/devices/{proc['id']}/pro-accessories", headers=admin, json={"name": "Typed by hand"}).status_code == 400
    r = client.put(f"{base}/devices/{proc['id']}/pro-accessories/{a['id']}", headers=admin, json={"catalog_item_id": acc["id"], "given_on": "2027-02-01", "quantity": 3})
    assert r.json()["pro_accessories"][0]["quantity"] == 3
    # Implants and hearing aids do not take accessories.
    assert client.post(f"{base}/devices/{i.json()['id']}/pro-accessories", headers=admin, json={"name": "X"}).status_code == 400
    assert client.put(f"{base}/devices/{proc['id']}", headers=admin, json={"device_type": "hearing_aid"}).status_code == 400

    # An implant patient cannot also be given hearing aids or trials.
    assert client.post(f"{base}/devices", headers=admin, json={"device_type": "hearing_aid", "catalog_item_id": ha["id"]}).status_code == 400
    assert client.post(f"{base}/trials", headers=admin, json={"catalog_item_id": ha["id"], "start_date": "2026-12-01"}).status_code == 400

    detail = client.get(base, headers=admin).json()
    kinds = sorted(x["device_type"] for x in detail["devices"])
    assert detail["patient_type"] == "cochlear_implant"
    assert kinds == ["cochlear_implant", "processor"] and detail["ci_surgery_date"] == "2027-01-15"
    assert len(detail["counsellings"]) == 1 and len(detail["counsellings"][0]["sessions"]) == 2
    sections = [(h["action"], h["section"]) for h in client.get(f"{base}/history", headers=admin).json()]
    for expected in [("added", "Patient type"), ("added", "Counselling"), ("added", "Counselling session"), ("changed", "Counselling"),
                     ("changed", "Surgery details"), ("added", "Implant"), ("added", "Processor"), ("added", "ProAccessory"), ("changed", "ProAccessory")]:
        assert expected in sections, expected
    assert sections.count(("added", "Patient type")) == 1


def test_patient_is_hearing_aid_or_implant(client, admin):
    items = {i["model"]: i for i in client.get("/api/catalog", headers=admin).json()}
    client.post("/api/users", headers=admin, json={"name": "Type Staff", "email": "type@clinic.example.com", "password": "type-pass-12", "modules": ["leads_patients"]})
    staff = login(client, "type@clinic.example.com", "type-pass-12")

    pid = client.post("/api/patients", headers=admin, json={"name": "Type Patient", "phone": "9666611111"}).json()["id"]
    base = f"/api/patients/{pid}"
    assert client.get(base, headers=staff).json()["patient_type"] == ""
    assert client.post(f"{base}/type", headers=staff, json={"patient_type": "both"}).status_code == 422

    # Staff make the first choice. After that the implant side is closed to them.
    r = client.post(f"{base}/type", headers=staff, json={"patient_type": "hearing_aid"})
    assert r.status_code == 200 and r.json()["patient_type"] == "hearing_aid" and r.json()["ci_case"] is False
    assert client.post(f"{base}/type", headers=staff, json={"patient_type": "hearing_aid"}).status_code == 200  # same choice again: nothing happens
    assert client.post(f"{base}/type", headers=staff, json={"patient_type": "cochlear_implant"}).status_code == 403
    assert client.post(f"{base}/implant-case", headers=staff).status_code == 403
    assert client.post(f"{base}/counsellings", headers=staff, json={"start_date": "2026-12-01"}).status_code == 400
    assert client.post(f"{base}/devices", headers=staff, json={"device_type": "processor", "catalog_item_id": items["Nucleus 8"]["id"]}).status_code == 400
    assert client.post(f"{base}/devices", headers=staff, json={"device_type": "hearing_aid", "model": "Aid 1"}).status_code == 201
    assert client.post(f"{base}/trials", headers=staff, json={"model": "Aid 2", "start_date": "2026-12-01"}).status_code == 201
    # Editing the patient's details does not touch the type.
    full = client.get(base, headers=staff).json()
    client.put(base, headers=staff, json={**full, "patient_type": "cochlear_implant", "city": "Delhi"})
    assert client.get(base, headers=staff).json()["patient_type"] == "hearing_aid"

    # Only the main administrator can change the choice. Earlier records stay on the patient.
    r = client.post(f"{base}/type", headers=admin, json={"patient_type": "cochlear_implant"})
    assert r.status_code == 200 and r.json()["patient_type"] == "cochlear_implant" and r.json()["ci_case"] is True and len(r.json()["devices"]) == 1
    assert client.post(f"{base}/devices", headers=staff, json={"device_type": "hearing_aid", "model": "Aid 3"}).status_code == 400
    assert client.post(f"{base}/counsellings", headers=staff, json={"start_date": "2026-12-01"}).status_code == 201
    history = [(h["action"], h["section"], h["item"]) for h in client.get(f"{base}/history", headers=admin).json()]
    assert ("added", "Patient type", "Hearing aid patient") in history and ("changed", "Patient type", "Cochlear implant patient") in history

    # Adding a first hearing aid or trial to a patient with no type yet makes them a hearing aid patient.
    other = client.post("/api/patients", headers=admin, json={"name": "Untyped Patient", "phone": "9666622222"}).json()["id"]
    client.post(f"/api/patients/{other}/trials", headers=staff, json={"model": "Aid 4", "start_date": "2026-12-01"})
    assert client.get(f"/api/patients/{other}", headers=staff).json()["patient_type"] == "hearing_aid"


def test_type_is_chosen_at_registration(client, admin):
    client.post("/api/users", headers=admin, json={"name": "Reg Staff", "email": "reg@clinic.example.com", "password": "reg-pass-123", "modules": ["leads_patients"]})
    staff = login(client, "reg@clinic.example.com", "reg-pass-123")

    def register(name, phone, kind):
        r = client.post("/api/patients", headers=staff, json={"name": name, "phone": phone, "patient_type": kind})
        assert r.status_code == 201, r.text
        return f"/api/patients/{r.json()['id']}", client.get(f"/api/patients/{r.json()['id']}", headers=staff).json()

    # Cochlear implant: the implant sections are open straight away, with no Add button to press.
    ci, d = register("Reg Implant", "9777711111", "cochlear_implant")
    assert d["patient_type"] == "cochlear_implant" and d["ci_case"] is True
    assert client.post(f"{ci}/counsellings", headers=staff, json={"start_date": "2027-01-02"}).status_code == 201
    assert client.post(f"{ci}/trials", headers=staff, json={"model": "X", "start_date": "2027-01-02"}).status_code == 400

    # Hearing aid.
    ha, d = register("Reg Aid", "9777722222", "hearing_aid")
    assert d["patient_type"] == "hearing_aid" and d["ci_case"] is False
    assert client.post(f"{ha}/trials", headers=staff, json={"model": "X", "start_date": "2027-01-02"}).status_code == 201

    # Other: only a treatment details text. No hearing aid, trial or implant records.
    other, d = register("Other Patient", "9777733333", "other")
    assert d["patient_type"] == "other" and d["ci_case"] is False and d["treatment_details"] == ""
    assert client.post(f"{other}/devices", headers=staff, json={"device_type": "hearing_aid", "model": "X"}).status_code == 400
    assert client.post(f"{other}/trials", headers=staff, json={"model": "X", "start_date": "2027-01-02"}).status_code == 400
    assert client.post(f"{other}/counsellings", headers=staff, json={"start_date": "2027-01-02"}).status_code == 400
    r = client.put(other, headers=staff, json={**d, "treatment_details": "Speech therapy, twice a week", "patient_type": "hearing_aid"})
    assert r.status_code == 200 and r.json()["treatment_details"] == "Speech therapy, twice a week"
    assert r.json()["patient_type"] == "other"  # editing details never changes the type
    history = [(h["action"], h["section"]) for h in client.get(f"{other}/history", headers=admin).json()]
    assert ("changed", "Treatment details") in history
    assert client.post("/api/patients", headers=staff, json={"name": "Bad", "patient_type": "dental"}).status_code == 422

    # After registration only the main administrator can change the type.
    assert client.post(f"{other}/type", headers=staff, json={"patient_type": "hearing_aid"}).status_code == 403
    r = client.post(f"{other}/type", headers=admin, json={"patient_type": "hearing_aid"})
    assert r.status_code == 200 and r.json()["patient_type"] == "hearing_aid" and r.json()["treatment_details"] == "Speech therapy, twice a week"
    assert client.post(f"{other}/type", headers=admin, json={"patient_type": "other"}).json()["patient_type"] == "other"

    # Converting a lead carries the type chosen on the registration screen.
    lead = client.post("/api/leads", headers=staff, json={"name": "Lead For Implant", "phone": "9777744444", "interested_in": "cochlear_implant"}).json()
    p = client.post(f"/api/leads/{lead['id']}/convert", headers=staff, json={"name": "Lead For Implant", "phone": "9777744444", "patient_type": "cochlear_implant"}).json()
    assert p["patient_type"] == "cochlear_implant" and p["ci_case"] is True


def test_import_reads_patient_type(client, admin):
    import io

    rows = (
        "Name,Phone,Patient type,Treatment details,Device type,Device model\n"
        "Import Other,9345678123,Others,Tinnitus counselling,,\n"
        "Import Implant,9123456002,CI,,,\n"
        "Import Aid,9123456003,,,Hearing aid,Model Z\n"
        "Import Blank,9123456004,,,,\n"
        "Import Clash,9123456005,Cochlear implant,,Hearing aid,Model Z\n"
        "Import Wrong,9123456006,Dental,,,\n"
    )
    r = client.post("/api/patients/import?save=true", headers=admin, files={"file": ("p.csv", io.BytesIO(rows.encode()), "text/csv")})
    assert r.status_code == 200, r.text
    assert (r.json()["imported"], r.json()["errors"]) == (4, 2), [(x["name"], x["status"], x["detail"]) for x in r.json()["rows"]]
    wanted = ["Import Other", "Import Implant", "Import Aid", "Import Blank"]
    found = {p["name"]: p for p in client.get("/api/patients?q=Import", headers=admin).json()["items"] if p["name"] in wanted}
    types = {n: client.get(f"/api/patients/{p['id']}", headers=admin).json() for n, p in found.items()}
    assert {n: t["patient_type"] for n, t in types.items()} == {
        "Import Other": "other", "Import Implant": "cochlear_implant", "Import Aid": "hearing_aid", "Import Blank": "",
    }
    assert types["Import Other"]["treatment_details"] == "Tinnitus counselling" and types["Import Implant"]["ci_case"] is True


def test_chargers_and_accessories_list(client, admin):
    import io

    from openpyxl import load_workbook

    item = {"device_type": "charger_accessory", "model": "Charger Case Go", "product_code": "CC-1", "bar_code": "890123", "serial_number": "CHG-77",
            "ear": "", "fitted_on": "2027-01-02", "warranty_until": "2028-01-02", "next_service_on": "2027-07-02", "notes": "Given with the aid"}
    # Open to every type of patient, including one whose type is not chosen; it does not set or change the type.
    for kind in ["hearing_aid", "cochlear_implant", "other", ""]:
        pid = client.post("/api/patients", headers=admin, json={"name": f"Charger Patient {kind or 'none'}", "patient_type": kind}).json()["id"]
        r = client.post(f"/api/patients/{pid}/devices", headers=admin, json=item)
        assert r.status_code == 201, r.text
        assert {k: r.json()[k] for k in item} == item
        d = client.get(f"/api/patients/{pid}", headers=admin).json()
        assert d["patient_type"] == kind and [x["device_type"] for x in d["devices"]] == ["charger_accessory"]
    base = f"/api/patients/{pid}"
    did = r.json()["id"]
    r = client.put(f"{base}/devices/{did}", headers=admin, json={**item, "serial_number": "CHG-78"})
    assert r.status_code == 200 and r.json()["serial_number"] == "CHG-78"
    # It keeps its kind, takes no processor accessories, and is picked only from its own admin list.
    assert client.put(f"{base}/devices/{did}", headers=admin, json={**item, "device_type": "hearing_aid"}).status_code == 400
    assert client.post(f"{base}/devices/{did}/pro-accessories", headers=admin, json={"name": "X"}).status_code == 400
    ha = [i for i in client.get("/api/catalog", headers=admin).json() if i["kind"] == "hearing_aid"][0]
    assert client.post(f"{base}/devices", headers=admin, json={**item, "catalog_item_id": ha["id"]}).status_code == 400
    listed = client.post("/api/catalog", headers=admin, json={"kind": "charger_accessory", "manufacturer": "Phonak", "model": "Charger Case Combi", "product_code": "CCC-2"})
    assert listed.status_code == 201, listed.text
    assert client.post("/api/catalog", headers=admin, json={"kind": "charger_accessory", "model": "Has fits", "fits": [1]}).status_code == 400
    r = client.post(f"{base}/devices", headers=admin, json={"device_type": "charger_accessory", "catalog_item_id": listed.json()["id"], "serial_number": "CHG-90"})
    assert r.status_code == 201 and (r.json()["model"], r.json()["product_code"]) == ("Phonak Charger Case Combi", "CCC-2")
    # A charger/accessory from this list is not a processor accessory, and the other lists do not accept it.
    assert client.post(f"{base}/devices", headers=admin, json={"device_type": "hearing_aid", "catalog_item_id": listed.json()["id"]}).status_code == 400
    history = [(h["action"], h["section"]) for h in client.get(f"{base}/history", headers=admin).json()]
    assert ("added", "Charger/Accessory") in history and ("changed", "Charger/Accessory") in history
    # Found by serial number in the patient search, and listed in the export.
    assert [p["id"] for p in client.get("/api/patients?q=CHG-78", headers=admin).json()["items"]] == [pid]
    book = load_workbook(io.BytesIO(client.get("/api/export/data", headers=admin).content))
    data = list(book["Devices"].iter_rows(values_only=True))
    rows = [dict(zip(data[0], line)) for line in data[1:]]
    assert any(x["Device type"] == "Charger/Accessory" and x["Device serial number"] == "CHG-78" for x in rows)


def test_models_must_be_picked_from_the_admin_lists(client, admin):
    from app.db import SessionLocal
    from app.models import PatientDevice, Trial

    def add(kind, **body):
        r = client.post("/api/catalog", headers=admin, json={"kind": kind, **body})
        assert r.status_code == 201, r.text
        return r.json()

    aid = add("hearing_aid", manufacturer="Signia", model="Pure 7", product_code="SG-P7")
    aid2 = add("hearing_aid", manufacturer="Signia", model="Styletto", product_code="SG-ST")
    imp = add("implant", manufacturer="MED-EL", model="Synchrony 2", product_code="ME-S2")
    proc = add("processor", manufacturer="MED-EL", model="Sonnet 3", product_code="ME-SN3")
    chg = add("charger_accessory", manufacturer="Signia", model="Dry and Clean", product_code="SG-DC")

    ha = f"/api/patients/{client.post('/api/patients', headers=admin, json={'name': 'List Aid Patient', 'patient_type': 'hearing_aid'}).json()['id']}"
    ci = f"/api/patients/{client.post('/api/patients', headers=admin, json={'name': 'List Implant Patient', 'patient_type': 'cochlear_implant'}).json()['id']}"

    # Typing a model by hand is refused everywhere: hearing aid, trial, implant, processor, charger/accessory.
    typed = {"catalog_item_id": None, "model": "Typed by hand", "product_code": "X-1"}
    for base, path, extra in [(ha, "devices", {"device_type": "hearing_aid"}), (ha, "trials", {"start_date": "2027-01-02"}),
                              (ci, "devices", {"device_type": "cochlear_implant"}), (ci, "devices", {"device_type": "processor"}),
                              (ha, "devices", {"device_type": "charger_accessory"})]:
        r = client.post(f"{base}/{path}", headers=admin, json={**typed, **extra})
        assert r.status_code == 400 and "Admin lists" in r.json()["detail"], r.text

    # Picked from the list: the model and product code are the list's, whatever else is sent.
    d = client.post(f"{ha}/devices", headers=admin, json={"device_type": "hearing_aid", "catalog_item_id": aid["id"], "model": "Something else", "product_code": "WRONG", "serial_number": "S-1"}).json()
    assert (d["model"], d["product_code"], d["serial_number"]) == ("Signia Pure 7", "SG-P7", "S-1")
    t = client.post(f"{ha}/trials", headers=admin, json={"catalog_item_id": aid["id"], "model": "Something else", "start_date": "2027-01-02"}).json()
    assert (t["model"], t["product_code"]) == ("Signia Pure 7", "SG-P7")
    for kind, item in [("cochlear_implant", imp), ("processor", proc)]:
        r = client.post(f"{ci}/devices", headers=admin, json={"device_type": kind, "catalog_item_id": item["id"]})
        assert r.status_code == 201 and r.json()["product_code"] == item["product_code"]
    assert client.post(f"{ci}/devices", headers=admin, json={"device_type": "charger_accessory", "catalog_item_id": chg["id"]}).json()["model"] == "Signia Dry and Clean"

    # Editing: choosing another model changes the model; removing the choice is refused.
    r = client.put(f"{ha}/devices/{d['id']}", headers=admin, json={"device_type": "hearing_aid", "catalog_item_id": aid2["id"], "serial_number": "S-1"})
    assert r.status_code == 200 and r.json()["model"] == "Signia Styletto"
    assert client.put(f"{ha}/devices/{d['id']}", headers=admin, json={"device_type": "hearing_aid", "catalog_item_id": None, "model": "Typed"}).status_code == 400
    assert client.put(f"{ha}/trials/{t['id']}", headers=admin, json={"catalog_item_id": None, "model": "Typed", "start_date": "2027-01-02"}).status_code == 400

    # A retired model cannot be chosen for a new record, but a record that already has it can still be edited.
    client.put(f"/api/catalog/{aid2['id']}", headers=admin, json={**aid2, "active": False})
    assert client.post(f"{ha}/devices", headers=admin, json={"device_type": "hearing_aid", "catalog_item_id": aid2["id"]}).status_code == 400
    assert client.put(f"{ha}/devices/{d['id']}", headers=admin, json={"device_type": "hearing_aid", "catalog_item_id": aid2["id"], "serial_number": "S-2"}).status_code == 200

    # Records typed by hand before this rule can still be edited as they are, and can be moved onto the list.
    with SessionLocal() as db:
        pid = int(ha.rsplit("/", 1)[1])
        old_d = PatientDevice(patient_id=pid, device_type="hearing_aid", model="Old typed aid", product_code="OLD-1")
        old_t = Trial(patient_id=pid, model="Old typed trial", start_date=__import__("datetime").date(2026, 11, 1))
        db.add_all([old_d, old_t])
        db.commit()
        old_d, old_t = old_d.id, old_t.id
    r = client.put(f"{ha}/devices/{old_d}", headers=admin, json={"device_type": "hearing_aid", "catalog_item_id": None, "model": "Old typed aid", "product_code": "OLD-1", "notes": "Serviced"})
    assert r.status_code == 200 and (r.json()["model"], r.json()["notes"]) == ("Old typed aid", "Serviced")
    r = client.put(f"{ha}/trials/{old_t}", headers=admin, json={"catalog_item_id": None, "model": "Old typed trial", "start_date": "2026-11-01", "result": "abandoned"})
    assert r.status_code == 200 and r.json()["model"] == "Old typed trial"
    r = client.put(f"{ha}/devices/{old_d}", headers=admin, json={"device_type": "hearing_aid", "catalog_item_id": aid["id"]})
    assert r.status_code == 200 and r.json()["model"] == "Signia Pure 7"
    assert client.put(f"{ha}/devices/{old_d}", headers=admin, json={"device_type": "hearing_aid", "catalog_item_id": None, "model": "Back to typed"}).status_code == 400


def test_export_includes_implant_data(client, admin):
    import io

    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(client.get("/api/export/data", headers=admin).content))

    def rows(sheet):
        data = list(book[sheet].iter_rows(values_only=True))
        return [dict(zip(data[0], line)) for line in data[1:]]

    assert any(a["ProAccessory"] == "Cochlear Slimline coil" and a["Quantity"] == 3 for a in rows("ProAccessories"))
    assert any(c["Outcome"] == "Going ahead" and c["Sessions"] == 2 for c in rows("Counselling"))
    assert any(s["Comment"] == "First talk" for s in rows("Counselling sessions"))
    assert any(i["Model"] == "Slimline coil" and "Nucleus 8" in i["Fits processor models"] for i in rows("Admin lists"))
    assert {d["Device type"] for d in rows("Devices")} >= {"Hearing aid", "Cochlear implant", "Processor"}
    implant_patient = [p for p in rows("Patients") if p["Name"] == "Implant Patient"][0]
    assert implant_patient["Patient type"] == "Cochlear implant" and not implant_patient["Device serial number"]
    assert {p["Patient type"] for p in rows("Patients")} >= {"Cochlear implant", "Hearing aid", "Other", None}
    assert "Speech therapy, twice a week" in [p["Treatment details"] for p in rows("Patients")]


def test_older_implant_patients_become_implant_cases():
    from app import main as app_main
    from app.db import SessionLocal
    from datetime import date

    from app.models import Patient, Trial

    with SessionLocal() as db:
        db.add_all([
            Patient(patient_code="BA-OLDCI", name="Old Implant Patient", ci_hospital="Apollo", ci_case=False),
            Patient(patient_code="BA-OLDHA", name="Old Hearing Aid Patient", ci_case=False, trials=[Trial(model="Old trial", start_date=date(2026, 1, 1))]),
            Patient(patient_code="BA-OLDNO", name="Old Undecided Patient", ci_case=False),
        ])
        db.commit()
    app_main.mark_existing_implant_cases()
    with SessionLocal() as db:
        codes = ["BA-OLDCI", "BA-OLDHA", "BA-OLDNO"]
        old = db.query(Patient).filter(Patient.patient_code.in_(codes)).all()
        assert {p.patient_code: (p.ci_case, p.patient_type) for p in old} == {
            "BA-OLDCI": (True, "cochlear_implant"), "BA-OLDHA": (False, "hearing_aid"), "BA-OLDNO": (False, ""),
        }
        for p in old:
            db.delete(p)
        db.commit()


def test_missing_columns_are_added_to_an_existing_database():
    import sqlalchemy as sa

    from app import main as app_main
    from app.db import engine

    with engine.begin() as conn:
        conn.execute(sa.text("ALTER TABLE leads DROP COLUMN pin_code"))
        conn.execute(sa.text("ALTER TABLE leads DROP COLUMN country"))
        conn.execute(sa.text("ALTER TABLE leads DROP COLUMN age"))
    assert "country" not in {c["name"] for c in sa.inspect(engine).get_columns("leads")}
    app_main.add_missing_columns()
    cols = {c["name"] for c in sa.inspect(engine).get_columns("leads")}
    assert {"pin_code", "country", "age"} <= cols
    with engine.begin() as conn:
        # Existing rows get the default, not NULL.
        assert conn.execute(sa.text("SELECT COUNT(*) FROM leads WHERE country <> 'India'")).scalar() == 0
        assert conn.execute(sa.text("SELECT COUNT(*) FROM leads")).scalar() > 0
