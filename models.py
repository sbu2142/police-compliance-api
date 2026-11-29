"""Domain models and request/response schemas for the Commerce and Industry service."""
from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, model_validator

ID_PATTERN = r"^[A-Z0-9]{6,13}$"   # employee national ID / passport number (same as Home Affairs)
REG_PATTERN = r"^[A-Z0-9-]{4,20}$"  # company registration number, e.g. ESW-2015-0042


class District(str, Enum):
    HHOHHO = "Hhohho"
    MANZINI = "Manzini"
    LUBOMBO = "Lubombo"
    SHISELWENI = "Shiselweni"


class CompanyStatus(str, Enum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    DEREGISTERED = "DEREGISTERED"


class LicenceType(str, Enum):
    TRADING = "TRADING"
    INDUSTRIAL = "INDUSTRIAL"
    PROFESSIONAL = "PROFESSIONAL"


class LicenceStatus(str, Enum):
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"      # derived from expiry_date, never stored
    SUSPENDED = "SUSPENDED"
    REVOKED = "REVOKED"


class CompanyCompliance(str, Enum):
    COMPLIANT = "COMPLIANT"
    NON_COMPLIANT = "NON_COMPLIANT"
    INCOMPLETE = "INCOMPLETE"  # some employees could not be verified (Home Affairs unreachable)


class EmployeeResult(str, Enum):
    AUTHORISED = "AUTHORISED"
    UNAUTHORISED = "UNAUTHORISED"
    UNVERIFIED = "UNVERIFIED"


# ---------------------------------------------------------------- Company
class CompanyCreate(BaseModel):
    reg_no: str = Field(pattern=REG_PATTERN, examples=["ESW-2015-0042"])
    name: str = Field(min_length=2, max_length=120)
    sector: str = Field(min_length=2, max_length=60)
    address: str = Field(min_length=3, max_length=150)
    district: District
    registration_date: date

    @model_validator(mode="after")
    def not_future(self):
        if self.registration_date > date.today():
            raise ValueError("registration_date cannot be in the future")
        return self


class Company(CompanyCreate):
    status: CompanyStatus = CompanyStatus.ACTIVE


class CompanyUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    sector: Optional[str] = Field(default=None, min_length=2, max_length=60)
    address: Optional[str] = Field(default=None, min_length=3, max_length=150)
    district: Optional[District] = None
    status: Optional[CompanyStatus] = None

    @model_validator(mode="after")
    def at_least_one(self):
        if all(v is None for v in self.model_dump().values()):
            raise ValueError("provide at least one field to update")
        return self


# ---------------------------------------------------------------- Licence
class LicenceCreate(BaseModel):
    licence_type: LicenceType
    issue_date: date
    expiry_date: date

    @model_validator(mode="after")
    def dates(self):
        if self.expiry_date <= self.issue_date:
            raise ValueError("expiry_date must be after issue_date")
        return self


class Licence(LicenceCreate):
    licence_id: str
    reg_no: str
    status: LicenceStatus
    suspension_reason: Optional[str] = None


class LicenceStatusUpdate(BaseModel):
    status: LicenceStatus
    reason: Optional[str] = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def rules(self):
        if self.status == LicenceStatus.EXPIRED:
            raise ValueError("EXPIRED is derived from expiry_date and cannot be set")
        if self.status in (LicenceStatus.SUSPENDED, LicenceStatus.REVOKED) and not self.reason:
            raise ValueError("a reason is required when suspending or revoking a licence")
        return self


# ---------------------------------------------------------------- Employee
class EmployeeCreate(BaseModel):
    person_id: str = Field(pattern=ID_PATTERN, examples=["AB1234567"])
    job_title: str = Field(min_length=2, max_length=80)
    start_date: date


class Employee(EmployeeCreate):
    employee_id: str
    reg_no: str
    full_name: Optional[str] = None  # copied from Home Affairs when the employee is added
    end_date: Optional[date] = None


class EmployeeEnd(BaseModel):
    end_date: Optional[date] = None  # defaults to today


# ---------------------------------------------------------------- Compliance summary
class EmployeeCheck(BaseModel):
    employee_id: str
    person_id: str
    full_name: Optional[str] = None
    job_title: str
    result: EmployeeResult
    reasons: list[str] = []


class ComplianceSummary(BaseModel):
    """Compact result consumed by the Compliance Gateway."""

    reg_no: str
    company_name: str
    company_status: CompanyStatus
    licence_id: Optional[str] = None
    licence_status: Optional[LicenceStatus] = None
    licence_expiry: Optional[date] = None
    overall: CompanyCompliance
    employees_checked: int
    employees_unauthorised: int
    employees_unverified: int
    issues: list[str] = []
    employee_checks: list[EmployeeCheck] = []
    checked_on: date
