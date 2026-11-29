# Commerce and Industry API

Part of the CSC411 Process 5 system (Immigration and Labour Laws Compliance).
Holds company registrations, licences and employees, and checks with the **Home Affairs API**
whether each employee is legally allowed to work for that company.

## Run (Windows PowerShell, from this folder)
```powershell
python -m pip install -r requirements.txt
python -m uvicorn main:app --port 8002 --reload     # Swagger UI: http://localhost:8002/docs
python -m pytest -q                                 # 23 tests (Home Affairs is faked, no server needed)
```
Start the Home Affairs API first (port 8001) for the compliance check and for adding employees.
To use a different address: `$env:HOME_AFFAIRS_URL = "http://localhost:8001"` before starting.

Data is saved in `commerce.db` (SQLite) next to the code. Delete the file while the server is stopped to reset to the sample data.

## Endpoints
| Method | Path | Purpose | Codes |
|---|---|---|---|
| GET | `/health` | Liveness check | 200 |
| GET | `/companies?name=&status=` | Search companies | 200 |
| POST | `/companies` | Register a company | 201, 409, 422 |
| GET | `/companies/{regNo}` | Company details | 200, 404, 422 |
| PATCH | `/companies/{regNo}` | Edit details or change status | 200, 404, 422 |
| GET | `/companies/{regNo}/licence` | Licence currently in force | 200, 404 |
| GET | `/companies/{regNo}/licences` | Licence history | 200, 404 |
| POST | `/companies/{regNo}/licences` | Issue a licence | 201, 404, 422 |
| PATCH | `/licences/{licenceId}/status` | Suspend or revoke (reason required) or reactivate | 200, 404, 422 |
| GET | `/companies/{regNo}/employees?current=` | Employees (`current=true` hides ended jobs) | 200, 404 |
| POST | `/companies/{regNo}/employees` | Add an employee (checked against Home Affairs) | 201, 404, 409, 422, 503 |
| PATCH | `/companies/{regNo}/employees/{employeeId}/terminate` | End an employment | 200, 404, 422 |
| GET | `/companies/{regNo}/status` | **Gateway summary:** compliant or not, and why | 200, 404 |

## Business rules
- A company is COMPLIANT only if its registration is ACTIVE, it holds an ACTIVE (not expired, suspended or revoked) licence, and **every current employee is authorised**.
- An employee is authorised if they are a citizen, or Home Affairs reports an active work permit **for this company's registration number**. A permit for a different employer does not count.
- Adding an employee requires the person to exist in Home Affairs, but does **not** require a work permit. Unauthorised employment is what the compliance check is meant to find.
- If Home Affairs cannot be reached, employees are UNVERIFIED and the company is INCOMPLETE, never a false COMPLIANT.
- A licence's EXPIRED state is derived from its expiry date, never stored.

## Sample data (matches the Home Affairs sample data)
| Company | Licence | Employees | Result |
|---|---|---|---|
| ESW-2015-0042 Ngwane Logistics | Active | Thabo (valid permit), Carlos (expired permit), Sipho (citizen) | NON_COMPLIANT |
| ESW-2018-0107 Lubombo Foods | Active | Palesa (valid permit), Nomsa (citizen) | COMPLIANT |
| ESW-2020-0311 Hhohho Construction | Expired | Tendai (revoked permit) | NON_COMPLIANT |
| ESW-2012-0009 Shiselweni Traders | Suspended | none | NON_COMPLIANT |

## Example
`GET /companies/ESW-2015-0042/status`
```json
{
  "reg_no": "ESW-2015-0042",
  "company_name": "Ngwane Logistics (Pty) Ltd",
  "overall": "NON_COMPLIANT",
  "licence_status": "ACTIVE",
  "employees_checked": 3,
  "employees_unauthorised": 1,
  "issues": ["Employee MZ5550001 (Carlos Machava) is not authorised to work: No active work permit"]
}
```

## Structure
`models.py` schemas and validation, `repository.py` SQLite store and seed data (Repository pattern),
`home_affairs_client.py` calls to the other organisation, `main.py` routes, `test_api.py` tests.
