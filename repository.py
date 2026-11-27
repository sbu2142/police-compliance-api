"""SQLite-backed repository (Repository pattern) with seed data.

Data is saved to a database file, so it survives server restarts.
The public methods are identical to the old in-memory version, so main.py
does not need to change.

Database file: ./home_affairs.db (next to this file).
Override with the HOME_AFFAIRS_DB environment variable.
"""
import os
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Optional

from models import (
    Permit, PermitCreate, PermitStatus, PermitType, Person, PersonType,
    PersonUpdate, Residency, ResidencyCreate, Visa, VisaCreate, VisaType,
)

DEFAULT_DB = str(Path(__file__).resolve().parent / "home_affairs.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS persons (
    id_number     TEXT PRIMARY KEY,
    first_name    TEXT NOT NULL,
    last_name     TEXT NOT NULL,
    date_of_birth TEXT NOT NULL,
    nationality   TEXT NOT NULL,
    person_type   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS permits (
    seq               INTEGER PRIMARY KEY AUTOINCREMENT,
    permit_id         TEXT UNIQUE,
    person_id         TEXT NOT NULL REFERENCES persons(id_number),
    permit_type       TEXT NOT NULL,
    issue_date        TEXT NOT NULL,
    expiry_date       TEXT NOT NULL,
    employer_reg_no   TEXT,
    status            TEXT NOT NULL,
    revocation_reason TEXT
);
CREATE TABLE IF NOT EXISTS visas (
    visa_id     TEXT PRIMARY KEY,
    person_id   TEXT NOT NULL REFERENCES persons(id_number),
    visa_type   TEXT NOT NULL,
    entry_date  TEXT NOT NULL,
    valid_until TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS residency (
    person_id TEXT PRIMARY KEY REFERENCES persons(id_number),
    address   TEXT NOT NULL,
    district  TEXT NOT NULL,
    since     TEXT NOT NULL,
    verified  INTEGER NOT NULL
);
"""


class HomeAffairsRepository:
    def __init__(self, db_path: Optional[str] = None) -> None:
        self.db_path = db_path or os.environ.get("HOME_AFFAIRS_DB", DEFAULT_DB)
        with self._conn() as c:
            c.executescript(SCHEMA)
            empty = c.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 0
        if empty:  # seed only the first time, never overwrite saved data
            self._seed()

    # ------------------------------------------------------------ plumbing
    @contextmanager
    def _conn(self):
        """One short-lived connection per operation (safe across FastAPI threads).
        Commits on success, rolls back on error."""
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _person(row: sqlite3.Row) -> Person:
        return Person(**dict(row))

    @staticmethod
    def _permit(row: sqlite3.Row) -> Permit:
        d = dict(row)
        d.pop("seq")
        return Permit(**d)

    # ------------------------------------------------------------ persons
    def get_person(self, person_id: str) -> Optional[Person]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM persons WHERE id_number = ?", (person_id,)).fetchone()
        return self._person(row) if row else None

    def search_persons(self, name: Optional[str]) -> list[Person]:
        sql, args = "SELECT * FROM persons", ()
        if name:
            sql += " WHERE lower(first_name || ' ' || last_name) LIKE ?"
            args = (f"%{name.lower()}%",)
        with self._conn() as c:
            rows = c.execute(sql + " ORDER BY rowid", args).fetchall()
        return [self._person(r) for r in rows]

    def add_person(self, person: Person) -> Person:
        with self._conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO persons VALUES (?,?,?,?,?,?)",
                (person.id_number, person.first_name, person.last_name,
                 person.date_of_birth.isoformat(), person.nationality, person.person_type.value),
            )
        return person

    def update_person(self, person_id: str, changes: PersonUpdate) -> Optional[Person]:
        current = self.get_person(person_id)
        if not current:
            return None
        updated = current.model_copy(update=changes.model_dump(exclude_none=True))
        return self.add_person(updated)

    # ------------------------------------------------------------ permits
    @staticmethod
    def effective_status(permit: Permit, today: Optional[date] = None) -> PermitStatus:
        today = today or date.today()
        if permit.status in (PermitStatus.REVOKED, PermitStatus.PENDING):
            return permit.status
        return PermitStatus.EXPIRED if permit.expiry_date < today else PermitStatus.ACTIVE

    def _view(self, permit: Permit) -> Permit:
        return permit.model_copy(update={"status": self.effective_status(permit)})

    def get_permit(self, permit_id: str) -> Optional[Permit]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM permits WHERE permit_id = ?", (permit_id,)).fetchone()
        return self._view(self._permit(row)) if row else None

    def list_permits(self, person_id: Optional[str] = None, status: Optional[PermitStatus] = None) -> list[Permit]:
        sql, args = "SELECT * FROM permits", ()
        if person_id:
            sql, args = sql + " WHERE person_id = ?", (person_id,)
        with self._conn() as c:
            rows = c.execute(sql + " ORDER BY seq", args).fetchall()
        result = [self._view(self._permit(r)) for r in rows]
        if status:
            result = [p for p in result if p.status == status]
        return result

    def permits_for(self, person_id: str, status: Optional[PermitStatus] = None) -> list[Permit]:
        return self.list_permits(person_id=person_id, status=status)

    def add_permit(self, data: PermitCreate, status: PermitStatus = PermitStatus.ACTIVE) -> Permit:
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO permits (person_id, permit_type, issue_date, expiry_date, "
                "employer_reg_no, status) VALUES (?,?,?,?,?,?)",
                (data.person_id, data.permit_type.value, data.issue_date.isoformat(),
                 data.expiry_date.isoformat(), data.employer_reg_no, status.value),
            )
            permit_id = f"PRM-{date.today().year}-{cur.lastrowid:04d}"
            c.execute("UPDATE permits SET permit_id = ? WHERE seq = ?", (permit_id, cur.lastrowid))
            row = c.execute("SELECT * FROM permits WHERE seq = ?", (cur.lastrowid,)).fetchone()
        return self._view(self._permit(row))

    def update_permit_status(self, permit_id: str, status: PermitStatus, reason: Optional[str]) -> Optional[Permit]:
        with self._conn() as c:
            cur = c.execute(
                "UPDATE permits SET status = ?, revocation_reason = ? WHERE permit_id = ?",
                (status.value, reason if status == PermitStatus.REVOKED else None, permit_id),
            )
            if cur.rowcount == 0:
                return None
            row = c.execute("SELECT * FROM permits WHERE permit_id = ?", (permit_id,)).fetchone()
        return self._view(self._permit(row))

    # -------------------------------------------------------- visas / residency
    def issue_visa(self, data: VisaCreate) -> Visa:
        with self._conn() as c:
            last = c.execute("SELECT MAX(CAST(SUBSTR(visa_id, 5) AS INTEGER)) FROM visas").fetchone()[0] or 0
        visa = Visa(visa_id=f"VSA-{last + 1:04d}", **data.model_dump())
        self.add_visa(visa)
        return visa.model_copy(update={"valid": visa.valid_until >= date.today()})

    def add_visa(self, visa: Visa) -> Visa:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO visas VALUES (?,?,?,?,?)",
                      (visa.visa_id, visa.person_id, visa.visa_type.value,
                       visa.entry_date.isoformat(), visa.valid_until.isoformat()))
        return visa

    def visas_for(self, person_id: str) -> list[Visa]:
        today = date.today()
        with self._conn() as c:
            rows = c.execute("SELECT * FROM visas WHERE person_id = ?", (person_id,)).fetchall()
        visas = [Visa(**dict(r)) for r in rows]
        return [v.model_copy(update={"valid": v.valid_until >= today}) for v in visas]

    def save_residency(self, person_id: str, data: ResidencyCreate) -> Residency:
        return self.add_residency(Residency(person_id=person_id, **data.model_dump()))

    def add_residency(self, r: Residency) -> Residency:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO residency VALUES (?,?,?,?,?)",
                      (r.person_id, r.address, r.district, r.since.isoformat(), int(r.verified)))
        return r

    def residency_for(self, person_id: str) -> Optional[Residency]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM residency WHERE person_id = ?", (person_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["verified"] = bool(d["verified"])
        return Residency(**d)

    # ------------------------------------------------------------ seed data
    def _seed(self) -> None:
        people = [
            ("8801015800081", "Sipho", "Dlamini", date(1988, 1, 1), "Eswatini", PersonType.CITIZEN),
            ("9205125800082", "Nomsa", "Simelane", date(1992, 5, 12), "Eswatini", PersonType.CITIZEN),
            ("AB1234567", "Thabo", "Mokoena", date(1985, 3, 20), "South Africa", PersonType.RESIDENT),
            ("LS7654321", "Palesa", "Letsie", date(1990, 9, 9), "Lesotho", PersonType.RESIDENT),
            ("MZ5550001", "Carlos", "Machava", date(1983, 7, 30), "Mozambique", PersonType.RESIDENT),
            ("ZW9990002", "Tendai", "Moyo", date(1995, 11, 2), "Zimbabwe", PersonType.RESIDENT),
            ("CN3330003", "Li", "Wei", date(1979, 2, 14), "China", PersonType.VISITOR),
        ]
        for pid, fn, ln, dob, nat, pt in people:
            self.add_person(Person(id_number=pid, first_name=fn, last_name=ln,
                                   date_of_birth=dob, nationality=nat, person_type=pt))

        def permit(pid, ptype, issued, expiry, employer=None, status=PermitStatus.ACTIVE, reason=None):
            p = self.add_permit(PermitCreate(person_id=pid, permit_type=ptype, issue_date=issued,
                                             expiry_date=expiry, employer_reg_no=employer), status)
            if reason:
                self.update_permit_status(p.permit_id, PermitStatus.REVOKED, reason)

        permit("AB1234567", PermitType.WORK, date(2025, 6, 1), date(2027, 6, 1), "ESW-2015-0042")
        permit("LS7654321", PermitType.WORK, date(2026, 1, 15), date(2028, 1, 15), "ESW-2018-0107")
        permit("MZ5550001", PermitType.WORK, date(2023, 2, 1), date(2025, 2, 1), "ESW-2015-0042")
        permit("ZW9990002", PermitType.WORK, date(2025, 3, 1), date(2027, 3, 1), "ESW-2020-0311",
               reason="Employer licence cancelled")
        permit("LS7654321", PermitType.STUDY, date(2024, 1, 10), date(2027, 12, 31))

        self.add_visa(Visa(visa_id="VSA-0001", person_id="CN3330003", visa_type=VisaType.BUSINESS,
                           entry_date=date(2026, 9, 1), valid_until=date(2026, 11, 30)))
        self.add_visa(Visa(visa_id="VSA-0002", person_id="ZW9990002", visa_type=VisaType.EXEMPT,
                           entry_date=date(2025, 3, 1), valid_until=date(2025, 6, 1)))

        self.add_residency(Residency(person_id="8801015800081", address="Plot 12, Kwaluseni",
                                     district="Manzini", since=date(2010, 4, 1), verified=True))
        self.add_residency(Residency(person_id="AB1234567", address="45 Ngwane Street, Mbabane",
                                     district="Hhohho", since=date(2025, 6, 10), verified=True))
