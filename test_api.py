import os
import tempfile

# The app builds a repository when imported: point it at a throw-away database
os.environ["COMMERCE_DB"] = os.path.join(tempfile.mkdtemp(), "import.db")

import pytest
from fastapi.testclient import TestClient

import main
from home_affairs_client import HomeAffairsUnavailable
from repository import CommerceRepository

# ---- fake Home Affairs (same answers as the real Home Affairs seed data) ----
PEOPLE = {
    "8801015800081": ("Sipho", "Dlamini", "CITIZEN"),
    "9205125800082": ("Nomsa", "Simelane", "CITIZEN"),
    "AB1234567": ("Thabo", "Mokoena", "RESIDENT"),
    "LS7654321": ("Palesa", "Letsie", "RESIDENT"),
    "MZ5550001": ("Carlos", "Machava", "RESIDENT"),
    "ZW9990002": ("Tendai", "Moyo", "RESIDENT"),
    "BB9999999": ("Bheki", "Nxumalo", "RESIDENT"),   # has a permit, but for a different employer
}
EMPLOYERS = {"AB1234567": ["ESW-2015-0042"], "LS7654321": ["ESW-2018-0107"], "BB9999999": ["ESW-2018-0107"]}
HA_DOWN = {"on": False}


def fake_person(pid):
    if HA_DOWN["on"]:
        raise HomeAffairsUnavailable("Could not reach Home Affairs")
    if pid not in PEOPLE:
        return None
    fn, ln, _ = PEOPLE[pid]
    return {"id_number": pid, "first_name": fn, "last_name": ln}


def fake_status(pid):
    if HA_DOWN["on"]:
        raise HomeAffairsUnavailable("Could not reach Home Affairs")
    if pid not in PEOPLE:
        return None
    fn, ln, ptype = PEOPLE[pid]
    employers = EMPLOYERS.get(pid, [])
    return {"person_id": pid, "full_name": f"{fn} {ln}", "person_type": ptype,
            "immigration_status": "LAWFUL" if ptype == "CITIZEN" or employers else "UNLAWFUL",
            "can_work_legally": ptype == "CITIZEN" or bool(employers),
            "active_work_permit_employers": employers,
            "reasons": [] if employers or ptype == "CITIZEN" else ["No active permit (expired, revoked or none issued)"]}


@pytest.fixture
def client(tmp_path, monkeypatch):
    HA_DOWN["on"] = False
    monkeypatch.setattr(main, "repo", CommerceRepository(str(tmp_path / "test.db")))
    monkeypatch.setattr(main.ha, "fetch_person", fake_person)
    monkeypatch.setattr(main.ha, "fetch_status", fake_status)
    return TestClient(main.app)


NEW_COMPANY = {"reg_no": "ESW-2024-0500", "name": "Siteki Crafts", "sector": "Manufacturing",
               "address": "Plot 3, Siteki", "district": "Lubombo", "registration_date": "2024-02-02"}


# ------------------------------------------------------------------ companies
def test_health(client):
    assert client.get("/health").json()["service"] == "commerce-industry"


def test_get_company_404_and_bad_format(client):
    assert client.get("/companies/ESW-2015-0042").json()["name"].startswith("Ngwane")
    assert client.get("/companies/ESW-9999-9999").status_code == 404
    assert client.get("/companies/ab").status_code == 422


def test_lowercase_reg_no_accepted(client):
    assert client.get("/companies/esw-2015-0042").status_code == 200


def test_search_companies(client):
    assert [c["reg_no"] for c in client.get("/companies", params={"name": "foods"}).json()] == ["ESW-2018-0107"]
    assert len(client.get("/companies", params={"status": "ACTIVE"}).json()) == 4


def test_register_company_conflict_and_validation(client):
    assert client.post("/companies", json=NEW_COMPANY).status_code == 201
    assert client.post("/companies", json=NEW_COMPANY).status_code == 409
    assert client.post("/companies", json={**NEW_COMPANY, "reg_no": "ESW-2024-0501", "registration_date": "2999-01-01"}).status_code == 422
    assert client.post("/companies", json={**NEW_COMPANY, "reg_no": "x"}).status_code == 422
    assert client.post("/companies", json={**NEW_COMPANY, "reg_no": "ESW-2024-0502", "district": "Narnia"}).status_code == 422


def test_update_company(client):
    r = client.patch("/companies/ESW-2012-0009", json={"status": "SUSPENDED", "name": "Shiselweni Traders (Pty)"})
    assert r.status_code == 200 and r.json()["status"] == "SUSPENDED"
    assert client.get("/companies/ESW-2012-0009").json()["name"] == "Shiselweni Traders (Pty)"
    assert client.patch("/companies/ESW-2012-0009", json={}).status_code == 422
    assert client.patch("/companies/ESW-9999-9999", json={"name": "Nope"}).status_code == 404


# ------------------------------------------------------------------ licences
def test_current_licence_states(client):
    assert client.get("/companies/ESW-2015-0042/licence").json()["status"] == "ACTIVE"
    assert client.get("/companies/ESW-2020-0311/licence").json()["status"] == "EXPIRED"
    suspended = client.get("/companies/ESW-2012-0009/licence").json()
    assert suspended["status"] == "SUSPENDED" and "fees" in suspended["suspension_reason"]


def test_no_licence_is_404(client):
    client.post("/companies", json=NEW_COMPANY)
    assert client.get("/companies/ESW-2024-0500/licence").status_code == 404


def test_issue_licence_becomes_current(client):
    body = {"licence_type": "TRADING", "issue_date": "2026-11-01", "expiry_date": "2029-11-01"}
    r = client.post("/companies/ESW-2020-0311/licences", json=body)
    assert r.status_code == 201 and r.json()["licence_id"].startswith("LIC-")
    assert client.get("/companies/ESW-2020-0311/licence").json()["status"] == "ACTIVE"
    assert len(client.get("/companies/ESW-2020-0311/licences").json()) == 2
    assert client.post("/companies/ESW-2020-0311/licences", json={**body, "expiry_date": "2026-01-01"}).status_code == 422


def test_deregistered_company_cannot_get_licence(client):
    client.patch("/companies/ESW-2012-0009", json={"status": "DEREGISTERED"})
    body = {"licence_type": "TRADING", "issue_date": "2026-11-01", "expiry_date": "2029-11-01"}
    assert client.post("/companies/ESW-2012-0009/licences", json=body).status_code == 422


def test_licence_status_rules(client):
    lic = client.get("/companies/ESW-2015-0042/licence").json()["licence_id"]
    assert client.patch(f"/licences/{lic}/status", json={"status": "SUSPENDED"}).status_code == 422   # reason needed
    assert client.patch(f"/licences/{lic}/status", json={"status": "EXPIRED"}).status_code == 422     # derived
    r = client.patch(f"/licences/{lic}/status", json={"status": "REVOKED", "reason": "Fraud"})
    assert r.json()["status"] == "REVOKED" and r.json()["suspension_reason"] == "Fraud"
    assert client.patch(f"/licences/{lic}/status", json={"status": "ACTIVE"}).json()["status"] == "ACTIVE"
    assert client.patch("/licences/LIC-2026-9999/status", json={"status": "ACTIVE"}).status_code == 404


# ------------------------------------------------------------------ employees
def test_list_and_add_employee(client):
    assert len(client.get("/companies/ESW-2015-0042/employees").json()) == 3
    r = client.post("/companies/ESW-2018-0107/employees",
                    json={"person_id": "BB9999999", "job_title": "Packer", "start_date": "2026-10-01"})
    assert r.status_code == 201 and r.json()["full_name"] == "Bheki Nxumalo" and r.json()["employee_id"].startswith("EMP-")


def test_add_employee_rules(client):
    body = {"person_id": "ZZ0000000", "job_title": "Cleaner", "start_date": "2026-10-01"}
    assert client.post("/companies/ESW-2018-0107/employees", json=body).status_code == 422          # not in Home Affairs
    dup = {"person_id": "LS7654321", "job_title": "Inspector", "start_date": "2026-10-01"}
    assert client.post("/companies/ESW-2018-0107/employees", json=dup).status_code == 409           # already employed
    HA_DOWN["on"] = True
    ok = {"person_id": "BB9999999", "job_title": "Packer", "start_date": "2026-10-01"}
    assert client.post("/companies/ESW-2018-0107/employees", json=ok).status_code == 503            # Home Affairs down
    assert client.post("/companies/ESW-9999-9999/employees", json=ok).status_code == 404


def test_terminate_employee(client):
    emps = client.get("/companies/ESW-2015-0042/employees").json()
    carlos = next(e for e in emps if e["person_id"] == "MZ5550001")
    r = client.patch(f"/companies/ESW-2015-0042/employees/{carlos['employee_id']}/terminate", json={"end_date": "2026-10-01"})
    assert r.status_code == 200 and r.json()["end_date"] == "2026-10-01"
    assert len(client.get("/companies/ESW-2015-0042/employees", params={"current": True}).json()) == 2
    assert len(client.get("/companies/ESW-2015-0042/employees").json()) == 3
    early = client.patch(f"/companies/ESW-2015-0042/employees/{carlos['employee_id']}/terminate", json={"end_date": "2000-01-01"})
    assert early.status_code == 422
    assert client.patch("/companies/ESW-2015-0042/employees/EMP-9999/terminate").status_code == 404


# ------------------------------------------------------------------ compliance
def test_status_non_compliant_because_of_expired_permit_employee(client):
    r = client.get("/companies/ESW-2015-0042/status").json()
    assert r["overall"] == "NON_COMPLIANT" and r["employees_checked"] == 3 and r["employees_unauthorised"] == 1
    results = {c["person_id"]: c["result"] for c in r["employee_checks"]}
    assert results == {"AB1234567": "AUTHORISED", "MZ5550001": "UNAUTHORISED", "8801015800081": "AUTHORISED"}
    assert any("MZ5550001" in issue for issue in r["issues"])


def test_status_compliant_company(client):
    r = client.get("/companies/ESW-2018-0107/status").json()
    assert r["overall"] == "COMPLIANT" and r["issues"] == [] and r["licence_status"] == "ACTIVE"


def test_status_expired_licence_and_revoked_employee(client):
    r = client.get("/companies/ESW-2020-0311/status").json()
    assert r["overall"] == "NON_COMPLIANT" and r["licence_status"] == "EXPIRED"
    assert any("Licence" in i for i in r["issues"]) and any("ZW9990002" in i for i in r["issues"])


def test_status_suspended_licence(client):
    r = client.get("/companies/ESW-2012-0009/status").json()
    assert r["overall"] == "NON_COMPLIANT" and any("Unpaid annual licence fees" in i for i in r["issues"])


def test_firing_the_unauthorised_employee_fixes_compliance(client):
    carlos = next(e for e in client.get("/companies/ESW-2015-0042/employees").json() if e["person_id"] == "MZ5550001")
    client.patch(f"/companies/ESW-2015-0042/employees/{carlos['employee_id']}/terminate", json={"end_date": "2026-10-01"})
    assert client.get("/companies/ESW-2015-0042/status").json()["overall"] == "COMPLIANT"


def test_permit_for_another_employer_is_unauthorised(client):
    client.post("/companies/ESW-2015-0042/employees", json={"person_id": "BB9999999", "job_title": "Driver", "start_date": "2026-10-01"})
    bheki = next(c for c in client.get("/companies/ESW-2015-0042/status").json()["employee_checks"] if c["person_id"] == "BB9999999")
    assert bheki["result"] == "UNAUTHORISED" and "not for ESW-2015-0042" in bheki["reasons"][0]


def test_home_affairs_down_gives_incomplete_not_a_false_pass(client):
    HA_DOWN["on"] = True
    r = client.get("/companies/ESW-2018-0107/status").json()
    assert r["overall"] == "INCOMPLETE" and r["employees_unverified"] == 2


def test_status_unknown_company(client):
    assert client.get("/companies/ESW-9999-9999/status").status_code == 404


def test_data_survives_restart(tmp_path):
    path = str(tmp_path / "persist.db")
    first = CommerceRepository(path)
    first.add_company(main.CompanyCreate(**NEW_COMPANY))
    second = CommerceRepository(path)       # simulates restarting the server
    assert second.get_company("ESW-2024-0500").name == "Siteki Crafts"
    assert len(second.search_companies()) == 5   # seed not duplicated or wiped
