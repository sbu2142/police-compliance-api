"""Home Affairs REST service (Eswatini) - part of the CSC411 compliance system.

Run:  uvicorn app.main:app --port 8001 --reload
Docs: http://localhost:8001/docs
"""
from datetime import date
from typing import Optional

from fastapi.middleware.cors import CORSMiddleware

from fastapi import FastAPI, HTTPException, Path, Query, status

from models import (
    ImmigrationStatus, Permit, PermitCreate, PermitStatus, PermitStatusUpdate,
    PermitType, Person, PersonCreate, PersonType, PersonUpdate, Residency,
    ResidencyCreate, StatusSummary, Visa, VisaCreate,
)
from repository import HomeAffairsRepository

app = FastAPI(
    title="Home Affairs API",
    version="1.0.0",
    description="Citizens, residents, permits, visas and immigration status.",
)
repo = HomeAffairsRepository()

from pathlib import Path as FilePath
from fastapi.responses import FileResponse

DASHBOARD = FilePath(__file__).resolve().parent / "eswatini_home_affairs_dashboard.html"


@app.get("/", include_in_schema=False)
@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(DASHBOARD)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PersonId = Path(pattern=r"^[A-Za-z0-9]{6,13}$", description="National ID or passport number")
PermitId = Path(pattern=r"^PRM-\d{4}-\d{4}$", examples=["PRM-2026-0001"])



def _person_or_404(person_id: str) -> Person:
    person = repo.get_person(person_id.upper())
    if not person:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Person {person_id.upper()} not found")
    return person


# ------------------------------------------------------------------ health
@app.get("/health", tags=["meta"])
def health():
    return {"service": "home-affairs", "status": "up", "date": date.today()}


# ------------------------------------------------------------------ persons
@app.get("/persons", response_model=list[Person], tags=["persons"])
def search_persons(name: Optional[str] = Query(default=None, min_length=2, max_length=60)):
    """List persons, optionally filtered by (partial) name."""
    return repo.search_persons(name)


@app.post("/persons", response_model=Person, status_code=status.HTTP_201_CREATED, tags=["persons"])
def register_person(body: PersonCreate):
    if repo.get_person(body.id_number):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Person {body.id_number} already registered")
    return repo.add_person(Person(**body.model_dump()))


@app.get("/persons/{person_id}", response_model=Person, tags=["persons"])
def get_person(person_id: str = PersonId):
    return _person_or_404(person_id)


@app.patch("/persons/{person_id}", response_model=Person, tags=["persons"])
def update_person(body: PersonUpdate, person_id: str = PersonId):
    """Correct a person's details (name, date of birth, nationality, type)."""
    person = _person_or_404(person_id)
    return repo.update_person(person.id_number, body)


@app.get("/persons/{person_id}/permits", response_model=list[Permit], tags=["persons"])
def person_permits(person_id: str = PersonId, permit_status: Optional[PermitStatus] = Query(default=None, alias="status")):
    person = _person_or_404(person_id)
    return repo.permits_for(person.id_number, permit_status)


@app.get("/persons/{person_id}/visas", response_model=list[Visa], tags=["persons"])
def person_visas(person_id: str = PersonId):
    person = _person_or_404(person_id)
    return repo.visas_for(person.id_number)


@app.get("/persons/{person_id}/residency", response_model=Residency, tags=["persons"])
def person_residency(person_id: str = PersonId):
    person = _person_or_404(person_id)
    record = repo.residency_for(person.id_number)
    if not record:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No residency record for {person.id_number}")
    return record


@app.put("/persons/{person_id}/residency", response_model=Residency, tags=["persons"])
def save_residency(body: ResidencyCreate, person_id: str = PersonId):
    """Create or replace the residency record of a person."""
    person = _person_or_404(person_id)
    return repo.save_residency(person.id_number, body)


@app.get("/persons/{person_id}/status", response_model=StatusSummary, tags=["compliance"])
def immigration_status(person_id: str = PersonId):
    """Summary used by the Compliance Gateway: is this person lawfully in the
    country, and are they allowed to work?"""
    person = _person_or_404(person_id)
    today = date.today()
    reasons: list[str] = []
    permits = repo.permits_for(person.id_number)
    active = [p for p in permits if p.status == PermitStatus.ACTIVE]
    work_permits = [p for p in active if p.permit_type == PermitType.WORK]
    permanent = any(p.permit_type == PermitType.PERMANENT_RESIDENCE for p in active)

    if person.person_type == PersonType.CITIZEN:
        lawful, can_work = True, True
        reasons.append("Citizen")
    elif person.person_type == PersonType.RESIDENT:
        lawful = bool(active)
        can_work = bool(work_permits) or permanent
        if not active:
            reasons.append("No active permit (expired, revoked or none issued)")
        if lawful and not can_work:
            reasons.append("Lawfully resident but no active work permit")
        for p in permits:
            if p.status in (PermitStatus.EXPIRED, PermitStatus.REVOKED):
                why = f": {p.revocation_reason}" if p.revocation_reason else ""
                reasons.append(f"{p.permit_type.value} permit {p.permit_id} is {p.status.value}{why}")
    else:  # VISITOR
        valid_visa = any(v.valid for v in repo.visas_for(person.id_number))
        lawful, can_work = valid_visa, False
        reasons.append("Valid visa on record" if valid_visa else "No valid visa on record")

    return StatusSummary(
        person_id=person.id_number,
        full_name=f"{person.first_name} {person.last_name}",
        person_type=person.person_type,
        immigration_status=ImmigrationStatus.LAWFUL if lawful else ImmigrationStatus.UNLAWFUL,
        can_work_legally=can_work,
        active_work_permit_employers=sorted({p.employer_reg_no for p in work_permits if p.employer_reg_no}),
        reasons=reasons,
        checked_on=today,
    )


# ------------------------------------------------------------------ visas
@app.post("/visas", response_model=Visa, status_code=status.HTTP_201_CREATED, tags=["visas"])
def issue_visa(body: VisaCreate):
    person = _person_or_404(body.person_id)
    if person.person_type == PersonType.CITIZEN:
        raise HTTPException(422, "Citizens cannot be issued visas")
    return repo.issue_visa(body.model_copy(update={"person_id": person.id_number}))


# ------------------------------------------------------------------ permits
@app.get("/permits", response_model=list[Permit], tags=["permits"])
def list_permits(permit_status: Optional[PermitStatus] = Query(default=None, alias="status")):
    """All permits in the system, optionally filtered by effective status."""
    return repo.list_permits(status=permit_status)


@app.post("/permits", response_model=Permit, status_code=status.HTTP_201_CREATED, tags=["permits"])
def issue_permit(body: PermitCreate):
    person = _person_or_404(body.person_id)
    if person.person_type == PersonType.CITIZEN:
        raise HTTPException(422, "Citizens cannot be issued permits")
    return repo.add_permit(body.model_copy(update={"person_id": person.id_number}))


@app.get("/permits/{permit_id}", response_model=Permit, tags=["permits"])
def get_permit(permit_id: str = PermitId):
    permit = repo.get_permit(permit_id)
    if not permit:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Permit {permit_id} not found")
    return permit


@app.patch("/permits/{permit_id}/status", response_model=Permit, tags=["permits"])
def update_permit_status(body: PermitStatusUpdate, permit_id: str = PermitId):
    """Revoke a permit (reason required) or activate a pending one."""
    permit = repo.update_permit_status(permit_id, body.status, body.reason)
    if not permit:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Permit {permit_id} not found")
    return permit
