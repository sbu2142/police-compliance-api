"""SQLite-backed repository (Repository pattern) with seed data.

Data is saved to a database file so it survives restarts.
Database file: ./commerce.db next to this file. Override with COMMERCE_DB.
"""
import os
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Optional

from models import (
    Company, CompanyCreate, CompanyStatus, CompanyUpdate, District, Employee,
    EmployeeCreate, Licence, LicenceCreate, LicenceStatus, LicenceType,
)

DEFAULT_DB = str(Path(__file__).resolve().parent / "commerce.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    reg_no            TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    sector            TEXT NOT NULL,
    address           TEXT NOT NULL,
    district          TEXT NOT NULL,
    registration_date TEXT NOT NULL,
    status            TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS licences (
    seq               INTEGER PRIMARY KEY AUTOINCREMENT,
    licence_id        TEXT UNIQUE,
    reg_no            TEXT NOT NULL REFERENCES companies(reg_no),
    licence_type      TEXT NOT NULL,
    issue_date        TEXT NOT NULL,
    expiry_date       TEXT NOT NULL,
    status            TEXT NOT NULL,
    suspension_reason TEXT
);
CREATE TABLE IF NOT EXISTS employees (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id TEXT UNIQUE,
    reg_no      TEXT NOT NULL REFERENCES companies(reg_no),
    person_id   TEXT NOT NULL,
    full_name   TEXT,
    job_title   TEXT NOT NULL,
    start_date  TEXT NOT NULL,
    end_date    TEXT
);
"""


class CommerceRepository:
    def __init__(self, db_path: Optional[str] = None) -> None:
        self.db_path = db_path or os.environ.get("COMMERCE_DB", DEFAULT_DB)
        with self._conn() as c:
            c.executescript(SCHEMA)
            empty = c.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 0
        if empty:  # seed only the first time, never overwrite saved data
            self._seed()

    # ------------------------------------------------------------ plumbing
    @contextmanager
    def _conn(self):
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

    # ------------------------------------------------------------ companies
    def get_company(self, reg_no: str) -> Optional[Company]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM companies WHERE reg_no = ?", (reg_no,)).fetchone()
        return Company(**dict(row)) if row else None

    def search_companies(self, name: Optional[str] = None, status: Optional[CompanyStatus] = None) -> list[Company]:
        sql, where, args = "SELECT * FROM companies", [], []
        if name:
            where.append("lower(name) LIKE ?")
            args.append(f"%{name.lower()}%")
        if status:
            where.append("status = ?")
            args.append(status.value)
        if where:
            sql += " WHERE " + " AND ".join(where)
        with self._conn() as c:
            rows = c.execute(sql + " ORDER BY rowid", args).fetchall()
        return [Company(**dict(r)) for r in rows]

    def add_company(self, data: CompanyCreate, status: CompanyStatus = CompanyStatus.ACTIVE) -> Company:
        company = Company(**data.model_dump(), status=status)
        with self._conn() as c:
            c.execute(
                "INSERT INTO companies VALUES (?,?,?,?,?,?,?)",
                (company.reg_no, company.name, company.sector, company.address,
                 company.district.value, company.registration_date.isoformat(), company.status.value),
            )
        return company

    def update_company(self, reg_no: str, changes: CompanyUpdate) -> Optional[Company]:
        current = self.get_company(reg_no)
        if not current:
            return None
        updated = current.model_copy(update=changes.model_dump(exclude_none=True))
        with self._conn() as c:
            c.execute(
                "UPDATE companies SET name=?, sector=?, address=?, district=?, status=? WHERE reg_no=?",
                (updated.name, updated.sector, updated.address, updated.district.value,
                 updated.status.value, reg_no),
            )
        return updated

    # ------------------------------------------------------------ licences
    @staticmethod
    def effective_status(licence: Licence, today: Optional[date] = None) -> LicenceStatus:
        today = today or date.today()
        if licence.status in (LicenceStatus.SUSPENDED, LicenceStatus.REVOKED):
            return licence.status
        return LicenceStatus.EXPIRED if licence.expiry_date < today else LicenceStatus.ACTIVE

    def _licence(self, row: sqlite3.Row) -> Licence:
        d = dict(row)
        d.pop("seq")
        licence = Licence(**d)
        return licence.model_copy(update={"status": self.effective_status(licence)})

    def licences_for(self, reg_no: str) -> list[Licence]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM licences WHERE reg_no = ? ORDER BY seq", (reg_no,)).fetchall()
        return [self._licence(r) for r in rows]

    def current_licence(self, reg_no: str) -> Optional[Licence]:
        """The licence in force: an ACTIVE one if any, otherwise the most recently expiring."""
        licences = self.licences_for(reg_no)
        if not licences:
            return None
        active = [l for l in licences if l.status == LicenceStatus.ACTIVE]
        pool = active or licences
        return max(pool, key=lambda l: l.expiry_date)

    def get_licence(self, licence_id: str) -> Optional[Licence]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM licences WHERE licence_id = ?", (licence_id,)).fetchone()
        return self._licence(row) if row else None

    def add_licence(self, reg_no: str, data: LicenceCreate, status: LicenceStatus = LicenceStatus.ACTIVE) -> Licence:
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO licences (reg_no, licence_type, issue_date, expiry_date, status) VALUES (?,?,?,?,?)",
                (reg_no, data.licence_type.value, data.issue_date.isoformat(),
                 data.expiry_date.isoformat(), status.value),
            )
            licence_id = f"LIC-{date.today().year}-{cur.lastrowid:04d}"
            c.execute("UPDATE licences SET licence_id = ? WHERE seq = ?", (licence_id, cur.lastrowid))
            row = c.execute("SELECT * FROM licences WHERE seq = ?", (cur.lastrowid,)).fetchone()
        return self._licence(row)

    def update_licence_status(self, licence_id: str, status: LicenceStatus, reason: Optional[str]) -> Optional[Licence]:
        with self._conn() as c:
            cur = c.execute(
                "UPDATE licences SET status = ?, suspension_reason = ? WHERE licence_id = ?",
                (status.value, reason if status in (LicenceStatus.SUSPENDED, LicenceStatus.REVOKED) else None, licence_id),
            )
            if cur.rowcount == 0:
                return None
            row = c.execute("SELECT * FROM licences WHERE licence_id = ?", (licence_id,)).fetchone()
        return self._licence(row)

    # ------------------------------------------------------------ employees
    @staticmethod
    def _employee(row: sqlite3.Row) -> Employee:
        d = dict(row)
        d.pop("seq")
        return Employee(**d)

    def employees_for(self, reg_no: str, current_only: bool = False) -> list[Employee]:
        sql, args = "SELECT * FROM employees WHERE reg_no = ?", [reg_no]
        if current_only:
            sql += " AND (end_date IS NULL OR end_date >= ?)"
            args.append(date.today().isoformat())
        with self._conn() as c:
            rows = c.execute(sql + " ORDER BY seq", args).fetchall()
        return [self._employee(r) for r in rows]

    def get_employee(self, reg_no: str, employee_id: str) -> Optional[Employee]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM employees WHERE reg_no = ? AND employee_id = ?",
                            (reg_no, employee_id)).fetchone()
        return self._employee(row) if row else None

    def add_employee(self, reg_no: str, data: EmployeeCreate, full_name: Optional[str]) -> Employee:
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO employees (reg_no, person_id, full_name, job_title, start_date) VALUES (?,?,?,?,?)",
                (reg_no, data.person_id, full_name, data.job_title, data.start_date.isoformat()),
            )
            employee_id = f"EMP-{cur.lastrowid:04d}"
            c.execute("UPDATE employees SET employee_id = ? WHERE seq = ?", (employee_id, cur.lastrowid))
            row = c.execute("SELECT * FROM employees WHERE seq = ?", (cur.lastrowid,)).fetchone()
        return self._employee(row)

    def end_employment(self, reg_no: str, employee_id: str, end_date: date) -> Optional[Employee]:
        with self._conn() as c:
            cur = c.execute("UPDATE employees SET end_date = ? WHERE reg_no = ? AND employee_id = ?",
                            (end_date.isoformat(), reg_no, employee_id))
            if cur.rowcount == 0:
                return None
        return self.get_employee(reg_no, employee_id)

    # ------------------------------------------------------------ seed data
    def _seed(self) -> None:
        def company(reg, name, sector, address, district, since, status=CompanyStatus.ACTIVE):
            self.add_company(CompanyCreate(reg_no=reg, name=name, sector=sector, address=address,
                                           district=district, registration_date=since), status)

        # The first three registration numbers match the employer_reg_no values in the
        # Home Affairs seed data, so work permits and employers line up across the two systems.
        company("ESW-2015-0042", "Ngwane Logistics (Pty) Ltd", "Transport", "Plot 8, Matsapha Industrial Site",
                District.MANZINI, date(2015, 3, 12))
        company("ESW-2018-0107", "Lubombo Foods Ltd", "Food processing", "12 Sugar Mill Road, Simunye",
                District.LUBOMBO, date(2018, 7, 2))
        company("ESW-2020-0311", "Hhohho Construction Co.", "Construction", "30 Allister Miller Street, Mbabane",
                District.HHOHHO, date(2020, 11, 20))
        company("ESW-2012-0009", "Shiselweni Traders", "Retail", "Market Square, Nhlangano",
                District.SHISELWENI, date(2012, 5, 5))

        def licence(reg, ltype, issued, expiry, status=LicenceStatus.ACTIVE, reason=None):
            lic = self.add_licence(reg, LicenceCreate(licence_type=ltype, issue_date=issued, expiry_date=expiry), status)
            if reason:
                self.update_licence_status(lic.licence_id, status, reason)

        licence("ESW-2015-0042", LicenceType.TRADING, date(2025, 1, 1), date(2028, 1, 1))              # valid
        licence("ESW-2018-0107", LicenceType.INDUSTRIAL, date(2025, 2, 1), date(2028, 2, 1))           # valid
        licence("ESW-2020-0311", LicenceType.TRADING, date(2024, 6, 30), date(2025, 6, 30))            # expired
        licence("ESW-2012-0009", LicenceType.TRADING, date(2025, 4, 1), date(2028, 4, 1),
                LicenceStatus.SUSPENDED, "Unpaid annual licence fees")                                 # suspended

        def employee(reg, pid, name, title, start):
            self.add_employee(reg, EmployeeCreate(person_id=pid, job_title=title, start_date=start), name)

        employee("ESW-2015-0042", "AB1234567", "Thabo Mokoena", "Fleet manager", date(2025, 6, 10))     # valid work permit
        employee("ESW-2015-0042", "MZ5550001", "Carlos Machava", "Truck driver", date(2023, 3, 1))     # permit expired
        employee("ESW-2015-0042", "8801015800081", "Sipho Dlamini", "Dispatcher", date(2019, 1, 7))    # citizen
        employee("ESW-2018-0107", "LS7654321", "Palesa Letsie", "Quality inspector", date(2026, 2, 1))  # valid work permit
        employee("ESW-2018-0107", "9205125800082", "Nomsa Simelane", "Packer", date(2021, 9, 1))        # citizen
        employee("ESW-2020-0311", "ZW9990002", "Tendai Moyo", "Site foreman", date(2025, 3, 15))       # permit revoked
