"""Domain models and request/response schemas for the Home Affairs service."""
from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, model_validator

ID_PATTERN = r"^[A-Z0-9]{6,13}$"  # national ID (13 digits) or passport number
REG_PATTERN = r"^[A-Z0-9/-]{4,20}$"  # company registration number


class PersonType(str, Enum):
    CITIZEN = "CITIZEN"
    RESIDENT = "RESIDENT"
    VISITOR = "VISITOR"


class PermitType(str, Enum):
    WORK = "WORK"
    STUDY = "STUDY"
    BUSINESS = "BUSINESS"
    TEMPORARY_RESIDENCE = "TEMPORARY_RESIDENCE"
    PERMANENT_RESIDENCE = "PERMANENT_RESIDENCE"


class PermitStatus(str, Enum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class VisaType(str, Enum):
    TOURIST = "TOURIST"
    BUSINESS = "BUSINESS"
    TRANSIT = "TRANSIT"
    EXEMPT = "EXEMPT"  # visa-exempt nationalities (e.g. SADC)


class ImmigrationStatus(str, Enum):
    LAWFUL = "LAWFUL"
    UNLAWFUL = "UNLAWFUL"


# ---------------------------------------------------------------- Person
class PersonCreate(BaseModel):
    id_number: str = Field(pattern=ID_PATTERN, examples=["8801015800081"])
    first_name: str = Field(min_length=1, max_length=60)
    last_name: str = Field(min_length=1, max_length=60)
    date_of_birth: date
    nationality: str = Field(min_length=2, max_length=60, examples=["Eswatini"])
    person_type: PersonType

    @model_validator(mode="after")
    def dob_in_past(self):
        if self.date_of_birth >= date.today():
            raise ValueError("date_of_birth must be in the past")
        return self


class Person(PersonCreate):
    pass


class PersonUpdate(BaseModel):
    """Fields that can be corrected after registration (the ID cannot change)."""

    first_name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    last_name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    date_of_birth: Optional[date] = None
    nationality: Optional[str] = Field(default=None, min_length=2, max_length=60)
    person_type: Optional[PersonType] = None

    @model_validator(mode="after")
    def check_update(self):
        if all(v is None for v in self.model_dump().values()):
            raise ValueError("provide at least one field to update")
        if self.date_of_birth and self.date_of_birth >= date.today():
            raise ValueError("date_of_birth must be in the past")
        return self


# ---------------------------------------------------------------- Permit
class PermitCreate(BaseModel):
    person_id: str = Field(pattern=ID_PATTERN)
    permit_type: PermitType
    issue_date: date
    expiry_date: date
    employer_reg_no: Optional[str] = Field(
        default=None,
        pattern=REG_PATTERN,
        description="Company registration number (links to Commerce & Industry). "
        "Required for WORK permits.",
    )

    @model_validator(mode="after")
    def check_rules(self):
        if self.expiry_date <= self.issue_date:
            raise ValueError("expiry_date must be after issue_date")
        if self.permit_type == PermitType.WORK and not self.employer_reg_no:
            raise ValueError("employer_reg_no is required for WORK permits")
        return self


class Permit(PermitCreate):
    permit_id: str
    status: PermitStatus
    revocation_reason: Optional[str] = None


class PermitStatusUpdate(BaseModel):
    status: PermitStatus
    reason: Optional[str] = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def reason_for_revocation(self):
        if self.status == PermitStatus.REVOKED and not self.reason:
            raise ValueError("a reason is required when revoking a permit")
        if self.status == PermitStatus.EXPIRED:
            raise ValueError("EXPIRED is derived from expiry_date and cannot be set")
        return self


# ---------------------------------------------------------------- Visa / Residency
class VisaCreate(BaseModel):
    person_id: str = Field(pattern=ID_PATTERN)
    visa_type: VisaType
    entry_date: date
    valid_until: date

    @model_validator(mode="after")
    def check_dates(self):
        if self.valid_until <= self.entry_date:
            raise ValueError("valid_until must be after entry_date")
        return self


class Visa(BaseModel):
    visa_id: str
    person_id: str
    visa_type: VisaType
    entry_date: date
    valid_until: date
    valid: bool = True  # computed on read


class ResidencyCreate(BaseModel):
    address: str = Field(min_length=3, max_length=150)
    district: str = Field(min_length=2, max_length=40)
    since: date
    verified: bool = False

    @model_validator(mode="after")
    def since_not_future(self):
        if self.since > date.today():
            raise ValueError("since cannot be in the future")
        return self


class Residency(BaseModel):
    person_id: str
    address: str
    district: str
    since: date
    verified: bool


# ---------------------------------------------------------------- Status summary
class StatusSummary(BaseModel):
    """Compact result consumed by the Compliance Gateway."""

    person_id: str
    full_name: Optional[str] = None
    person_type: Optional[PersonType] = None
    immigration_status: ImmigrationStatus
    can_work_legally: bool
    active_work_permit_employers: list[str] = []
    reasons: list[str] = []
    checked_on: date
