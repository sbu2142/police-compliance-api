import os
import tempfile

# Use a throw-away database so tests never touch the real home_affairs.db
os.environ["HOME_AFFAIRS_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json()["status"] == "up"


def test_get_person_and_404():
    assert client.get("/persons/8801015800081").json()["first_name"] == "Sipho"
    assert client.get("/persons/ZZ0000000").status_code == 404


def test_invalid_id_format_rejected():
    assert client.get("/persons/12").status_code == 422


def test_lowercase_id_accepted():
    assert client.get("/persons/ab1234567").status_code == 200


def test_search_by_name():
    names = [p["last_name"] for p in client.get("/persons", params={"name": "dlam"}).json()]
    assert names == ["Dlamini"]


def test_permits_and_status_filter():
    all_ = client.get("/persons/MZ5550001/permits").json()
    assert all_[0]["status"] == "EXPIRED"
    assert client.get("/persons/MZ5550001/permits", params={"status": "ACTIVE"}).json() == []


def test_status_citizen_lawful():
    r = client.get("/persons/8801015800081/status").json()
    assert r["immigration_status"] == "LAWFUL" and r["can_work_legally"]


def test_status_valid_work_permit():
    r = client.get("/persons/AB1234567/status").json()
    assert r["immigration_status"] == "LAWFUL"
    assert r["can_work_legally"] and r["active_work_permit_employers"] == ["ESW-2015-0042"]


def test_status_resident_with_study_and_work_permits():
    r = client.get("/persons/LS7654321/status").json()
    assert r["can_work_legally"] is True  # has active WORK permit too
    assert "ESW-2018-0107" in r["active_work_permit_employers"]


def test_status_expired_and_revoked_unlawful():
    for pid in ("MZ5550001", "ZW9990002"):
        r = client.get(f"/persons/{pid}/status").json()
        assert r["immigration_status"] == "UNLAWFUL" and not r["can_work_legally"]
        assert r["reasons"]


def test_visitor_with_visa_cannot_work():
    r = client.get("/persons/CN3330003/status").json()
    assert r["immigration_status"] == "LAWFUL" and not r["can_work_legally"]


def test_register_person_and_conflict():
    body = {"id_number": "KE1112223", "first_name": "Amina", "last_name": "Otieno",
            "date_of_birth": "1991-04-04", "nationality": "Kenya", "person_type": "RESIDENT"}
    assert client.post("/persons", json=body).status_code == 201
    assert client.post("/persons", json=body).status_code == 409


def test_future_dob_rejected():
    body = {"id_number": "KE9998887", "first_name": "A", "last_name": "B",
            "date_of_birth": "2999-01-01", "nationality": "Kenya", "person_type": "RESIDENT"}
    assert client.post("/persons", json=body).status_code == 422


def test_issue_work_permit_flow_and_revoke():
    body = {"person_id": "ZW9990002", "permit_type": "WORK", "issue_date": "2026-10-01",
            "expiry_date": "2028-10-01", "employer_reg_no": "ESW-2020-0311"}
    r = client.post("/permits", json=body)
    assert r.status_code == 201
    pid = r.json()["permit_id"]
    assert client.get("/persons/ZW9990002/status").json()["can_work_legally"] is True
    assert client.patch(f"/permits/{pid}/status", json={"status": "REVOKED"}).status_code == 422
    r = client.patch(f"/permits/{pid}/status", json={"status": "REVOKED", "reason": "Fraud"})
    assert r.json()["status"] == "REVOKED"
    assert client.get("/persons/ZW9990002/status").json()["can_work_legally"] is False


def test_permit_validation():
    base = {"person_id": "AB1234567", "permit_type": "WORK", "issue_date": "2026-10-01",
            "expiry_date": "2027-10-01"}
    assert client.post("/permits", json=base).status_code == 422  # missing employer
    bad = {**base, "employer_reg_no": "ESW-2015-0042", "expiry_date": "2026-01-01"}
    assert client.post("/permits", json=bad).status_code == 422  # expiry before issue
    unknown = {**base, "person_id": "ZZ0000000", "employer_reg_no": "ESW-2015-0042"}
    assert client.post("/permits", json=unknown).status_code == 404
    citizen = {**base, "person_id": "8801015800081", "employer_reg_no": "ESW-2015-0042"}
    assert client.post("/permits", json=citizen).status_code == 422


def test_get_permit_404():
    assert client.get("/permits/PRM-2026-9999").status_code == 404


def test_data_survives_restart():
    """New data must still be there after the repository is re-created (a restart)."""
    from repository import HomeAffairsRepository
    body = {"id_number": "NG4445556", "first_name": "Ada", "last_name": "Obi",
            "date_of_birth": "1990-02-02", "nationality": "Nigeria", "person_type": "RESIDENT"}
    assert client.post("/persons", json=body).status_code == 201
    permit = {"person_id": "NG4445556", "permit_type": "WORK", "issue_date": "2026-10-01",
              "expiry_date": "2028-10-01", "employer_reg_no": "ESW-2015-0042"}
    pid = client.post("/permits", json=permit).json()["permit_id"]
    fresh = HomeAffairsRepository()  # simulates restarting the server
    assert fresh.get_person("NG4445556").first_name == "Ada"
    assert fresh.get_permit(pid).employer_reg_no == "ESW-2015-0042"
    assert len(fresh.search_persons(None)) >= 8  # seed was not duplicated or wiped


def test_list_all_permits_with_filter():
    everything = client.get("/permits").json()
    assert len(everything) >= 5
    revoked = client.get("/permits", params={"status": "REVOKED"}).json()
    assert revoked and all(p["status"] == "REVOKED" for p in revoked)


def test_update_person():
    r = client.patch("/persons/CN3330003", json={"nationality": "Taiwan", "first_name": "Lee"})
    assert r.status_code == 200 and r.json()["nationality"] == "Taiwan"
    assert client.get("/persons/CN3330003").json()["first_name"] == "Lee"
    assert client.patch("/persons/CN3330003", json={}).status_code == 422
    assert client.patch("/persons/ZZ0000000", json={"nationality": "X1"}).status_code == 404


def test_changing_person_type_changes_status():
    client.post("/persons", json={"id_number": "TZ1010101", "first_name": "Juma", "last_name": "Said",
                                  "date_of_birth": "1990-01-01", "nationality": "Tanzania",
                                  "person_type": "VISITOR"})
    assert client.get("/persons/TZ1010101/status").json()["immigration_status"] == "UNLAWFUL"
    client.patch("/persons/TZ1010101", json={"person_type": "RESIDENT"})
    assert client.get("/persons/TZ1010101/status").json()["person_type"] == "RESIDENT"


def test_issue_visa_makes_visitor_lawful():
    client.post("/persons", json={"id_number": "UG2020202", "first_name": "Ben", "last_name": "Ssali",
                                  "date_of_birth": "1988-08-08", "nationality": "Uganda",
                                  "person_type": "VISITOR"})
    assert client.get("/persons/UG2020202/status").json()["immigration_status"] == "UNLAWFUL"
    body = {"person_id": "UG2020202", "visa_type": "TOURIST", "entry_date": "2026-11-01",
            "valid_until": "2027-02-01"}
    r = client.post("/visas", json=body)
    assert r.status_code == 201 and r.json()["visa_id"].startswith("VSA-") and r.json()["valid"]
    assert client.get("/persons/UG2020202/status").json()["immigration_status"] == "LAWFUL"
    assert len(client.get("/persons/UG2020202/visas").json()) == 1


def test_visa_validation():
    base = {"person_id": "CN3330003", "visa_type": "BUSINESS", "entry_date": "2026-11-01",
            "valid_until": "2026-10-01"}
    assert client.post("/visas", json=base).status_code == 422  # ends before it starts
    citizen = {**base, "person_id": "8801015800081", "valid_until": "2027-01-01"}
    assert client.post("/visas", json=citizen).status_code == 422
    unknown = {**base, "person_id": "ZZ0000000", "valid_until": "2027-01-01"}
    assert client.post("/visas", json=unknown).status_code == 404


def test_save_residency_create_and_replace():
    body = {"address": "7 Allister Miller St, Mbabane", "district": "Hhohho",
            "since": "2024-05-01", "verified": False}
    assert client.put("/persons/MZ5550001/residency", json=body).status_code == 200
    assert client.get("/persons/MZ5550001/residency").json()["verified"] is False
    client.put("/persons/MZ5550001/residency", json={**body, "verified": True})
    assert client.get("/persons/MZ5550001/residency").json()["verified"] is True
    assert client.put("/persons/ZZ0000000/residency", json=body).status_code == 404
    assert client.put("/persons/MZ5550001/residency", json={**body, "since": "2999-01-01"}).status_code == 422
