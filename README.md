# CareBridge Hospital Management System

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![SQLite](https://img.shields.io/badge/Database-SQLite3-003B57?logo=sqlite&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)

A full-stack Hospital Management System built with **Python 3** and **SQLite (SQL)** featuring **Role-Based Access Control (Admin & Patient portals)**, a normalized relational schema with foreign-key constraints, persistent SQLite-backed sessions, and live **SQL `INNER JOIN` / `LEFT JOIN` analytics**.

> **Zero external dependencies:** Runs using Python's built-in `http.server`, `sqlite3`, and `hashlib` modules.

## Live Demo

- **Live URL:** `<add-your-render-or-railway-url-here>`
- **Demo Admin:** `admin@hospital.com` / `admin123`
- **Demo Patient:** `priya.sharma@example.com` / `patient123`

## Key Features

- **Role-Based Access Control (RBAC):** Separate **Admin Management Console** (`/admin/*`) and **Patient Self-Service Portal** (`/portal/*`) with salted `PBKDF2-HMAC-SHA256` password hashing and persistent SQLite sessions.
- **Multi-Table SQL Joins:**
  - `appointments INNER JOIN patients INNER JOIN doctors` for the master schedule and patient appointment history.
  - `doctors LEFT JOIN appointments` (`GROUP BY`) for per-doctor workload, upcoming visits, and completed consultation fees.
  - `patients LEFT JOIN users LEFT JOIN appointments` (`GROUP BY`) for portal vs. walk-in status and visit history.
- **Double-Booking Prevention:** Enforced at the database layer via a partial `UNIQUE INDEX` on `(doctor_id, appointment_date, appointment_time) WHERE status != 'Cancelled'`.
- **Automated Testing & CI:** End-to-end HTTP, RBAC, and SQL JOIN test suite (`tests/test_hms.py`) wired to GitHub Actions.

## Database Schema (ER Diagram)

```mermaid
erDiagram
    USERS ||--o| PATIENTS : "links portal account"
    USERS ||--o{ SESSIONS : "authenticates"
    PATIENTS ||--o{ APPOINTMENTS : "books"
    DOCTORS ||--o{ APPOINTMENTS : "consults"

    USERS {
        int id PK
        text full_name
        text email UK
        text password_hash
        text role "admin | user"
    }
    DOCTORS {
        int id PK
        text name
        text specialization
        real consultation_fee
        text available_days
        text status "Available | On Leave"
    }
    PATIENTS {
        int id PK
        int user_id FK
        text name
        int age
        text gender
        text blood_group
        text phone
    }
    APPOINTMENTS {
        int id PK
        int patient_id FK
        int doctor_id FK
        text appointment_date
        text appointment_time
        text reason
        text status "Scheduled | Completed | Cancelled"
    }
```

## Quick Start (Local)

```bash
git clone https://github.com/<your-username>/<your-repo>.git
cd <your-repo>
python3 app.py
```

*(On Windows, use `python app.py`.)*

Open **http://127.0.0.1:8000** in your browser. `hospital.db` is created and seeded automatically on first run.

## Run Tests

```bash
python3 tests/test_hms.py
```

## Deploy

- **Docker:**
  ```bash
  docker build -t carebridge-hms .
  docker run -p 8000:8000 -v $(pwd)/data:/var/data -e DB_PATH=/var/data/hospital.db carebridge-hms
  ```
- **Render (One-Click Blueprint):** Push to GitHub and select **New + -> Blueprint** in Render (`render.yaml` is included). Set `ADMIN_PASSWORD` in Render environment variables and attach a Persistent Disk at `/var/data` with `DB_PATH=/var/data/hospital.db` for permanent storage.

## Environment Variables

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `HOST` | `127.0.0.1` (`0.0.0.0` when `PORT` is set) | Bind address |
| `PORT` | `8000` | Listening port |
| `DB_PATH` | `./hospital.db` | SQLite database file path |
| `ADMIN_EMAIL` | `admin@hospital.com` | Initial seeded admin email |
| `ADMIN_PASSWORD` | `admin123` | Initial seeded admin password |

## Project Structure

```text
├── .github/workflows/test.yml  # GitHub Actions CI test runner
├── static/style.css            # Responsive UI stylesheet
├── tests/test_hms.py           # End-to-end HTTP, RBAC, and SQL JOIN tests
├── app.py                      # HTTP server, routing, and HTML views
├── database.py                 # SQLite CRUD, auth, sessions, and JOIN queries
├── schema.sql                  # Relational DDL, indexes, and reference JOINs
├── Dockerfile                  # Container build configuration
├── render.yaml                 # Render Blueprint deployment config
├── .gitignore
└── LICENSE
```
