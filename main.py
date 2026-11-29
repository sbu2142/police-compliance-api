"""Commerce and Industry REST service (Eswatini) - part of the CSC411 compliance system.

Run:  python -m uvicorn main:app --port 8002 --reload
Docs: http://localhost:8002/docs
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Optional

from fastapi import FastAPI, HTTPException, Path, Query, status
from fastapi.middleware.cors import CORSMiddleware

import home_affairs_client as ha
from models import (
    Company, CompanyCompliance, CompanyCreate, CompanyStatus, CompanyUpdate,
    ComplianceSummary, Employee, EmployeeCheck, EmployeeCreate, EmployeeEnd,
    EmployeeResult, Licence, LicenceCreate, LicenceStatus, LicenceStatusUpdate,
)
from repository import CommerceRepository

app = FastAPI(
    title="Commerce and Industry API",
    version="1.0.0",
    description="Company registration, trading licences, employees and employer compliance.",
)
repo = CommerceRepository()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

RegNo = Path(pattern=r"^[A-Za-z0-9-]{4,20}$", description="Company registration number", examples=["ESW-2015-0042"])
LicenceId = Path(pattern=r"^LIC-\d{4}-\d{4}$", examples=["LIC-2026-0001"])
EmployeeId = Path(pattern=r"^EMP-\d{4}$", examples=["EMP-0001"])


def _company_or_404(reg_no: str) -> Company:
    company = repo.get_company(reg_no.upper())
    if not company:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Company {reg_no.upper()} not found")
    return company


# ------------------------------------------------------------------ health
@app.get("/health", tags=["meta"])
def health():
    return {"service": "commerce-industry", "status": "up", "date": date.today()}


# ------------------------------------------------------------------ companies
@app.get("/companies", response_model=list[Company], tags=["companies"])
def search_companies(
    name: Optional[str] = Query(default=None, min_length=2, max_length=60),
    company_status: Optional[CompanyStatus] = Query(default=None, alias="status"),
):
    """List companies, optionally filtered by (partial) name and status."""
    return repo.search_companies(name, company_status)


@app.post("/companies", response_model=Company, status_code=status.HTTP_201_CREATED, tags=["companies"])
def register_company(body: CompanyCreate):
    if repo.get_company(body.reg_no):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Company {body.reg_no} is already registered")
    return repo.add_company(body)


@app.get("/companies/{reg_no}", response_model=Company, tags=["companies"])
def get_company(reg_no: str = RegNo):
    return _company_or_404(reg_no)


@app.patch("/companies/{reg_no}", response_model=Company, tags=["companies"])
def update_company(body: CompanyUpdate, reg_no: str = RegNo):
    """Correct company details or change its status (e.g. suspend or deregister)."""
    company = _company_or_404(reg_no)
    return repo.update_company(company.reg_no, body)


# ------------------------------------------------------------------ licences
@app.get("/companies/{reg_no}/licence", response_model=Licence, tags=["licences"])
def current_licence(reg_no: str = RegNo):
    """The licence currently in force (an active one if there is one)."""
    company = _company_or_404(reg_no)
    licence = repo.current_licence(company.reg_no)
    if not licence:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No licence on record for {company.reg_no}")
    return licence


@app.get("/companies/{reg_no}/licences", response_model=list[Licence], tags=["licences"])
def licence_history(reg_no: str = RegNo):
    company = _company_or_404(reg_no)
    return repo.licences_for(company.reg_no)


@app.post("/companies/{reg_no}/licences", response_model=Licence, status_code=status.HTTP_201_CREATED, tags=["licences"])
def issue_licence(body: LicenceCreate, reg_no: str = RegNo):
    company = _company_or_404(reg_no)
    if company.status == CompanyStatus.DEREGISTERED:
        raise HTTPException(422, "A deregistered company cannot be issued a licence")
    return repo.add_licence(company.reg_no, body)


@app.patch("/licences/{licence_id}/status", response_model=Licence, tags=["licences"])
def update_licence_status(body: LicenceStatusUpdate, licence_id: str = LicenceId):
    """Suspend or revoke a licence (reason required), or reactivate it."""
    licence = repo.update_licence_status(licence_id, body.status, body.reason)
    if not licence:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Licence {licence_id} not found")
    return licence


# ------------------------------------------------------------------ employees
@app.get("/companies/{reg_no}/employees", response_model=list[Employee], tags=["employees"])
def list_employees(reg_no: str = RegNo, current: bool = Query(default=False, description="Only people still employed")):
    company = _company_or_404(reg_no)
    return repo.employees_for(company.reg_no, current_only=current)


@app.post("/companies/{reg_no}/employees", response_model=Employee, status_code=status.HTTP_201_CREATED, tags=["employees"])
def add_employee(body: EmployeeCreate, reg_no: str = RegNo):
    """Record that a person works for the company.

    The person must be registered with Home Affairs. Work authorisation is NOT
    blocked here: unauthorised employment is what the compliance check reports.
    """
    company = _company_or_404(reg_no)
    if company.status == CompanyStatus.DEREGISTERED:
        raise HTTPException(422, "A deregistered company cannot hire employees")
    try:
        person = ha.fetch_person(body.person_id)
    except ha.HomeAffairsUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))
    if person is None:
        raise HTTPException(422, f"Person {body.person_id} is not registered with Home Affairs")
    if any(e.person_id == body.person_id for e in repo.employees_for(company.reg_no, current_only=True)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{body.person_id} is already employed by {company.reg_no}")
    full_name = f"{person['first_name']} {person['last_name']}"
    return repo.add_employee(company.reg_no, body, full_name)


@app.patch("/companies/{reg_no}/employees/{employee_id}/terminate", response_model=Employee, tags=["employees"])
def terminate_employee(body: Optional[EmployeeEnd] = None, reg_no: str = RegNo, employee_id: str = EmployeeId):
    """End an employment (defaults to today)."""
    company = _company_or_404(reg_no)
    employee = repo.get_employee(company.reg_no, employee_id)
    if not employee:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Employee {employee_id} not found at {company.reg_no}")
    end = (body.end_date if body and body.end_date else date.today())
    if end < employee.start_date:
        raise HTTPException(422, "end_date cannot be before start_date")
    return repo.end_employment(company.reg_no, employee_id, end)


# ------------------------------------------------------------------ compliance
def _check_employee(reg_no: str, employee: Employee) -> EmployeeCheck:
    """Ask Home Affairs whether this person may legally work for this company."""
    base = dict(employee_id=employee.employee_id, person_id=employee.person_id,
                full_name=employee.full_name, job_title=employee.job_title)
    try:
        summary = ha.fetch_status(employee.person_id)
    except ha.HomeAffairsUnavailable as exc:
        return EmployeeCheck(**base, result=EmployeeResult.UNVERIFIED, reasons=[str(exc)])

    if summary is None:
        return EmployeeCheck(**base, result=EmployeeResult.UNAUTHORISED,
                             reasons=["Not registered with Home Affairs"])
    if summary.get("person_type") == "CITIZEN":
        return EmployeeCheck(**base, result=EmployeeResult.AUTHORISED, reasons=["Citizen"])

    employers = summary.get("active_work_permit_employers") or []
    if summary.get("can_work_legally") and reg_no in employers:
        return EmployeeCheck(**base, result=EmployeeResult.AUTHORISED,
                             reasons=[f"Active work permit for {reg_no}"])
    if summary.get("can_work_legally"):
        reasons = [f"Has a work permit, but not for {reg_no} (permits are for: {', '.join(employers) or 'none'})"]
    else:
        reasons = ["No active work permit"] + list(summary.get("reasons") or [])
    return EmployeeCheck(**base, result=EmployeeResult.UNAUTHORISED, reasons=reasons)


@app.get("/companies/{reg_no}/status", response_model=ComplianceSummary, tags=["compliance"])
def company_status(reg_no: str = RegNo):
    """Summary used by the Compliance Gateway: is the company registered and
    licensed, and is every current employee allowed to work for it?"""
    company = _company_or_404(reg_no)
    issues: list[str] = []

    if company.status != CompanyStatus.ACTIVE:
        issues.append(f"Company registration status is {company.status.value}")

    licence = repo.current_licence(company.reg_no)
    if licence is None:
        issues.append("No licence on record")
    elif licence.status != LicenceStatus.ACTIVE:
        why = f": {licence.suspension_reason}" if licence.suspension_reason else ""
        issues.append(f"Licence {licence.licence_id} is {licence.status.value}{why}")

    employees = repo.employees_for(company.reg_no, current_only=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        checks = list(pool.map(lambda e: _check_employee(company.reg_no, e), employees))

    unauthorised = [c for c in checks if c.result == EmployeeResult.UNAUTHORISED]
    unverified = [c for c in checks if c.result == EmployeeResult.UNVERIFIED]
    for c in unauthorised:
        issues.append(f"Employee {c.person_id} ({c.full_name or 'unknown'}) is not authorised to work: {c.reasons[0]}")

    if issues:
        overall = CompanyCompliance.NON_COMPLIANT
    elif unverified:
        overall = CompanyCompliance.INCOMPLETE
        issues.append(f"{len(unverified)} employee(s) could not be verified with Home Affairs")
    else:
        overall = CompanyCompliance.COMPLIANT

    return ComplianceSummary(
        reg_no=company.reg_no,
        company_name=company.name,
        company_status=company.status,
        licence_id=licence.licence_id if licence else None,
        licence_status=licence.status if licence else None,
        licence_expiry=licence.expiry_date if licence else None,
        overall=overall,
        employees_checked=len(checks),
        employees_unauthorised=len(unauthorised),
        employees_unverified=len(unverified),
        issues=issues,
        employee_checks=checks,
        checked_on=date.today(),
    )
