"""Database layer for the Hospital Management System.

Uses Python's built-in sqlite3 module with foreign-key enforcement,
PBKDF2 password hashing, and explicit SQL JOIN queries across
users, doctors, patients, and appointments.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
from pathlib import Path
from typing import Any
from contextlib import contextmanager   

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("DB_PATH", str(BASE_DIR / "hospital.db")))
SCHEMA_PATH = BASE_DIR / "schema.sql"


def hash_password(password: str, salt: str | None = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random salt."""
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored salt$digest hash."""
    try:
        salt, expected = stored_hash.split("$", 1)
    except ValueError:
        return False
    candidate = hash_password(password, salt).split("$", 1)[1]
    return hmac.compare_digest(candidate, expected)


def get_connection(db_path: Path | str = DB_PATH) -> sqlite3.Connection:
    """Return a SQLite connection with Row factory and foreign keys enabled."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path | str = DB_PATH, seed: bool = True) -> None:
    """Initialize schema from schema.sql and optionally insert demo records."""
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_connection(db_path) as conn:
        conn.executescript(schema_sql)
        if seed:
            _seed_demo_data(conn)


def _seed_demo_data(conn: sqlite3.Connection) -> None:
    """Populate realistic sample users, doctors, patients, and appointments once."""
    user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count > 0:
        return

    # 1. Seed Admin & Patient Users
    users = [
        (os.environ.get("ADMIN_NAME", "Dr. Admin Coordinator"), os.environ.get("ADMIN_EMAIL", "admin@hospital.com"), hash_password(os.environ.get("ADMIN_PASSWORD", "admin123")), "admin"),
        ("Priya Sharma", "priya.sharma@example.com", hash_password("patient123"), "user"),
        ("Rohan Verma", "rohan.verma@example.com", hash_password("patient123"), "user"),
        ("Ananya Gupta", "ananya.gupta@example.com", hash_password("patient123"), "user"),
    ]
    conn.executemany(
        "INSERT INTO users (full_name, email, password_hash, role) VALUES (?, ?, ?, ?)",
        users,
    )

    user_rows = {
        row["email"]: row["id"]
        for row in conn.execute("SELECT id, email FROM users").fetchall()
    }

    # 2. Seed Doctors
    doctors = [
        ("Dr. Aarav Mehta", "Cardiology", "+91-98101-11223", "aarav.mehta@hospital.com", 800.0, "Mon - Fri", "Available"),
        ("Dr. Kavita Nair", "Dermatology", "+91-98101-22334", "kavita.nair@hospital.com", 600.0, "Mon, Wed, Fri", "Available"),
        ("Dr. Siddharth Rao", "Orthopedics", "+91-98101-33445", "siddharth.rao@hospital.com", 750.0, "Tue - Sat", "Available"),
        ("Dr. Meera Iyer", "Pediatrics", "+91-98101-44556", "meera.iyer@hospital.com", 550.0, "Mon - Sat", "Available"),
        ("Dr. Vikram Joshi", "Neurology", "+91-98101-55667", "vikram.joshi@hospital.com", 950.0, "Tue, Thu, Sat", "On Leave"),
    ]
    conn.executemany(
        """
        INSERT INTO doctors (name, specialization, phone, email, consultation_fee, available_days, status)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        doctors,
    )

    # 3. Seed Patients (linked to users + one walk-in patient without portal account)
    patients = [
        (user_rows["priya.sharma@example.com"], "Priya Sharma", 31, "Female", "B+", "+91-98765-43210", "priya.sharma@example.com", "Gomti Nagar, Lucknow"),
        (user_rows["rohan.verma@example.com"], "Rohan Verma", 44, "Male", "O+", "+91-98765-43211", "rohan.verma@example.com", "Hazratganj, Lucknow"),
        (user_rows["ananya.gupta@example.com"], "Ananya Gupta", 27, "Female", "A+", "+91-98765-43212", "ananya.gupta@example.com", "Alambagh, Lucknow"),
        (None, "Suresh Kumar", 58, "Male", "AB+", "+91-98765-43213", "suresh.kumar@example.com", "Indira Nagar, Lucknow"),
    ]
    conn.executemany(
        """
        INSERT INTO patients (user_id, name, age, gender, blood_group, phone, email, address)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        patients,
    )

    # 4. Seed Appointments joining patients & doctors
    appointments = [
        (1, 1, "2026-12-15", "10:00", "Routine cardiac checkup and ECG review", "Scheduled", "Fasting lipid profile advised"),
        (2, 3, "2026-12-14", "11:30", "Persistent knee pain after jogging", "Completed", "Prescribed physiotherapy for 2 weeks"),
        (3, 2, "2026-12-16", "14:00", "Seasonal skin rash consultation", "Scheduled", ""),
        (4, 1, "2026-12-12", "09:30", "Blood pressure follow-up", "Completed", "BP stable at 126/82 mmHg"),
        (1, 4, "2026-12-18", "16:00", "Child vaccination schedule inquiry", "Scheduled", ""),
        (2, 2, "2026-12-11", "15:00", "Follow-up dermatology review", "Cancelled", "Patient rescheduled"),
    ]
    conn.executemany(
        """
        INSERT INTO appointments (patient_id, doctor_id, appointment_date, appointment_time, reason, status, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        appointments,
    )
    conn.commit()


# =============================================================================
# Authentication & User Helpers
# =============================================================================

def authenticate_user(email: str, password: str, db_path: Path | str = DB_PATH) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, full_name, email, password_hash, role FROM users WHERE lower(email) = lower(?)",
            (email.strip(),),
        ).fetchone()
    if row and verify_password(password, row["password_hash"]):
        return {
            "id": row["id"],
            "full_name": row["full_name"],
            "email": row["email"],
            "role": row["role"],
        }
    return None


def get_user_by_id(user_id: int, db_path: Path | str = DB_PATH) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, full_name, email, role FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    return dict(row) if row else None


def register_patient_user(
    full_name: str,
    email: str,
    password: str,
    age: int,
    gender: str,
    blood_group: str,
    phone: str,
    address: str,
    db_path: Path | str = DB_PATH,
) -> tuple[bool, str]:
    """Create a user account (role='user') and a linked patient record atomically."""
    email = email.strip().lower()
    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE lower(email) = ?", (email,)
        ).fetchone()
        if existing:
            return False, "An account with this email already exists."

        cur = conn.execute(
            "INSERT INTO users (full_name, email, password_hash, role) VALUES (?, ?, ?, 'user')",
            (full_name.strip(), email, hash_password(password)),
        )
        user_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO patients (user_id, name, age, gender, blood_group, phone, email, address)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, full_name.strip(), age, gender, blood_group, phone.strip(), email, address.strip()),
        )
        conn.commit()
    return True, "Account created successfully. You can now sign in."


def get_patient_by_user_id(user_id: int, db_path: Path | str = DB_PATH) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM patients WHERE user_id = ?", (user_id,)
        ).fetchone()
    return dict(row) if row else None


# =============================================================================
# SQL JOIN Queries (Core Relational Data Joining)
# =============================================================================

JOIN_APPOINTMENTS_SQL = """
SELECT
    a.id AS appointment_id,
    a.appointment_date,
    a.appointment_time,
    a.reason,
    a.status,
    a.notes,
    p.id AS patient_id,
    p.name AS patient_name,
    p.phone AS patient_phone,
    p.blood_group,
    d.id AS doctor_id,
    d.name AS doctor_name,
    d.specialization,
    d.consultation_fee
FROM appointments a
INNER JOIN patients p ON a.patient_id = p.id
INNER JOIN doctors d ON a.doctor_id = d.id
"""

JOIN_DOCTOR_WORKLOAD_SQL = """
SELECT
    d.id,
    d.name,
    d.specialization,
    d.phone,
    d.email,
    d.consultation_fee,
    d.available_days,
    d.status,
    COUNT(a.id) AS total_appointments,
    COALESCE(SUM(CASE WHEN a.status = 'Scheduled' THEN 1 ELSE 0 END), 0) AS scheduled_count,
    COALESCE(SUM(CASE WHEN a.status = 'Completed' THEN 1 ELSE 0 END), 0) AS completed_count,
    COALESCE(SUM(CASE WHEN a.status = 'Completed' THEN d.consultation_fee ELSE 0 END), 0) AS completed_consultation_fee
FROM doctors d
LEFT JOIN appointments a ON d.id = a.doctor_id
GROUP BY d.id
ORDER BY total_appointments DESC, d.name ASC
"""

JOIN_PATIENT_DIRECTORY_SQL = """
SELECT
    p.id,
    p.user_id,
    p.name,
    p.age,
    p.gender,
    p.blood_group,
    p.phone,
    p.email,
    p.address,
    CASE WHEN u.id IS NOT NULL THEN 'Portal User' ELSE 'Walk-in' END AS account_type,
    COUNT(a.id) AS total_visits,
    MAX(a.appointment_date) AS last_appointment_date
FROM patients p
LEFT JOIN users u ON p.user_id = u.id
LEFT JOIN appointments a ON p.id = a.patient_id
GROUP BY p.id
ORDER BY p.id DESC
"""

JOIN_DEPARTMENT_SUMMARY_SQL = """
SELECT
    d.specialization AS department,
    COUNT(DISTINCT d.id) AS doctor_count,
    COUNT(a.id) AS total_appointments,
    COALESCE(SUM(CASE WHEN a.status = 'Scheduled' THEN 1 ELSE 0 END), 0) AS scheduled_count,
    COALESCE(SUM(CASE WHEN a.status = 'Completed' THEN 1 ELSE 0 END), 0) AS completed_count,
    COALESCE(SUM(CASE WHEN a.status = 'Completed' THEN d.consultation_fee ELSE 0 END), 0) AS total_consultation_fee
FROM doctors d
LEFT JOIN appointments a ON d.id = a.doctor_id
GROUP BY d.specialization
ORDER BY total_appointments DESC, d.specialization ASC
"""


def get_joined_appointments(
    search: str = "",
    status: str = "",
    doctor_id: int | None = None,
    patient_id: int | None = None,
    db_path: Path | str = DB_PATH,
) -> list[dict[str, Any]]:
    """Fetch appointments joined with patients and doctors with optional filters."""
    clauses: list[str] = []
    params: list[Any] = []

    if search:
        like = f"%{search.strip()}%"
        clauses.append(
            "(p.name LIKE ? OR d.name LIKE ? OR d.specialization LIKE ? OR a.reason LIKE ?)"
        )
        params.extend([like, like, like, like])
    if status:
        clauses.append("a.status = ?")
        params.append(status)
    if doctor_id:
        clauses.append("d.id = ?")
        params.append(doctor_id)
    if patient_id:
        clauses.append("p.id = ?")
        params.append(patient_id)

    sql = JOIN_APPOINTMENTS_SQL
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY a.appointment_date DESC, a.appointment_time ASC"

    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def get_doctors_with_stats(search: str = "", specialization: str = "", db_path: Path | str = DB_PATH) -> list[dict[str, Any]]:
    """Fetch doctors LEFT JOINed with appointments for workload counts."""
    clauses: list[str] = []
    params: list[Any] = []
    if search:
        like = f"%{search.strip()}%"
        clauses.append("(d.name LIKE ? OR d.specialization LIKE ? OR d.email LIKE ?)")
        params.extend([like, like, like])
    if specialization:
        clauses.append("d.specialization = ?")
        params.append(specialization)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
    SELECT
        d.id,
        d.name,
        d.specialization,
        d.phone,
        d.email,
        d.consultation_fee,
        d.available_days,
        d.status,
        COUNT(a.id) AS total_appointments,
        COALESCE(SUM(CASE WHEN a.status = 'Scheduled' THEN 1 ELSE 0 END), 0) AS scheduled_count,
        COALESCE(SUM(CASE WHEN a.status = 'Completed' THEN 1 ELSE 0 END), 0) AS completed_count,
        COALESCE(SUM(CASE WHEN a.status = 'Completed' THEN d.consultation_fee ELSE 0 END), 0) AS completed_consultation_fee
    FROM doctors d
    LEFT JOIN appointments a ON d.id = a.doctor_id
    {where_sql}
    GROUP BY d.id
    ORDER BY total_appointments DESC, d.name ASC
    """
    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def get_patients_with_stats(search: str = "", db_path: Path | str = DB_PATH) -> list[dict[str, Any]]:
    """Fetch patients LEFT JOINed with users and appointments."""
    where_sql = ""
    params: list[Any] = []
    if search:
        like = f"%{search.strip()}%"
        where_sql = "WHERE (p.name LIKE ? OR p.email LIKE ? OR p.phone LIKE ? OR p.blood_group LIKE ?)"
        params.extend([like, like, like, like])

    sql = f"""
    SELECT
        p.id,
        p.user_id,
        p.name,
        p.age,
        p.gender,
        p.blood_group,
        p.phone,
        p.email,
        p.address,
        CASE WHEN u.id IS NOT NULL THEN 'Portal User' ELSE 'Walk-in' END AS account_type,
        COUNT(a.id) AS total_visits,
        MAX(a.appointment_date) AS last_appointment_date
    FROM patients p
    LEFT JOIN users u ON p.user_id = u.id
    LEFT JOIN appointments a ON p.id = a.patient_id
    {where_sql}
    GROUP BY p.id
    ORDER BY p.id DESC
    """
    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def get_department_summary(db_path: Path | str = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(JOIN_DEPARTMENT_SUMMARY_SQL).fetchall()
    return [dict(r) for r in rows]


def get_dashboard_metrics(db_path: Path | str = DB_PATH) -> dict[str, Any]:
    with get_connection(db_path) as conn:
        total_doctors = conn.execute("SELECT COUNT(*) FROM doctors").fetchone()[0]
        available_doctors = conn.execute(
            "SELECT COUNT(*) FROM doctors WHERE status = 'Available'"
        ).fetchone()[0]
        total_patients = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
        total_appointments = conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
        scheduled = conn.execute(
            "SELECT COUNT(*) FROM appointments WHERE status = 'Scheduled'"
        ).fetchone()[0]
        completed = conn.execute(
            "SELECT COUNT(*) FROM appointments WHERE status = 'Completed'"
        ).fetchone()[0]
        consultation_fee = conn.execute(
            """
            SELECT COALESCE(SUM(d.consultation_fee), 0)
            FROM appointments a
            INNER JOIN doctors d ON a.doctor_id = d.id
            WHERE a.status = 'Completed'
            """
        ).fetchone()[0]
    return {
        "total_doctors": total_doctors,
        "available_doctors": available_doctors,
        "total_patients": total_patients,
        "total_appointments": total_appointments,
        "scheduled": scheduled,
        "completed": completed,
        "consultation_fee": consultation_fee,
    }


def get_specializations(db_path: Path | str = DB_PATH) -> list[str]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT DISTINCT specialization FROM doctors ORDER BY specialization ASC"
        ).fetchall()
    return [r["specialization"] for r in rows]


# =============================================================================
# CRUD Operations (Doctors, Patients, Appointments)
# =============================================================================

def add_doctor(
    name: str,
    specialization: str,
    phone: str,
    email: str,
    consultation_fee: float,
    available_days: str,
    status: str = "Available",
    db_path: Path | str = DB_PATH,
) -> tuple[bool, str]:
    try:
        with get_connection(db_path) as conn:
            conn.execute(
                """
                INSERT INTO doctors (name, specialization, phone, email, consultation_fee, available_days, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (name.strip(), specialization.strip(), phone.strip(), email.strip().lower(), consultation_fee, available_days.strip(), status),
            )
            conn.commit()
        return True, f"Doctor {name.strip()} added successfully."
    except sqlite3.IntegrityError:
        return False, "A doctor with that email already exists."


def toggle_doctor_status(doctor_id: int, db_path: Path | str = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE doctors
            SET status = CASE WHEN status = 'Available' THEN 'On Leave' ELSE 'Available' END
            WHERE id = ?
            """,
            (doctor_id,),
        )
        conn.commit()


def delete_doctor(doctor_id: int, db_path: Path | str = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM doctors WHERE id = ?", (doctor_id,))
        conn.commit()


def add_patient(
    name: str,
    age: int,
    gender: str,
    blood_group: str,
    phone: str,
    email: str,
    address: str,
    db_path: Path | str = DB_PATH,
) -> tuple[bool, str]:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO patients (name, age, gender, blood_group, phone, email, address)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (name.strip(), age, gender, blood_group, phone.strip(), email.strip().lower(), address.strip()),
        )
        conn.commit()
    return True, f"Patient {name.strip()} registered successfully."


def update_patient_profile(
    patient_id: int,
    name: str,
    age: int,
    gender: str,
    blood_group: str,
    phone: str,
    address: str,
    db_path: Path | str = DB_PATH,
) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE patients
            SET name = ?, age = ?, gender = ?, blood_group = ?, phone = ?, address = ?
            WHERE id = ?
            """,
            (name.strip(), age, gender, blood_group, phone.strip(), address.strip(), patient_id),
        )
        conn.commit()


def delete_patient(patient_id: int, db_path: Path | str = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM patients WHERE id = ?", (patient_id,))
        conn.commit()


def book_appointment(
    patient_id: int,
    doctor_id: int,
    appointment_date: str,
    appointment_time: str,
    reason: str,
    notes: str = "",
    db_path: Path | str = DB_PATH,
) -> tuple[bool, str]:
    try:
        with get_connection(db_path) as conn:
            doc = conn.execute(
                "SELECT name, status FROM doctors WHERE id = ?", (doctor_id,)
            ).fetchone()
            if not doc:
                return False, "Selected doctor does not exist."
            if doc["status"] != "Available":
                return False, f"{doc['name']} is currently on leave."

            conn.execute(
                """
                INSERT INTO appointments (patient_id, doctor_id, appointment_date, appointment_time, reason, status, notes)
                VALUES (?, ?, ?, ?, ?, 'Scheduled', ?)
                """,
                (patient_id, doctor_id, appointment_date.strip(), appointment_time.strip(), reason.strip(), notes.strip()),
            )
            conn.commit()
        return True, "Appointment booked successfully."
    except sqlite3.IntegrityError:
        return False, "That doctor is already booked for the selected date and time."


def update_appointment_status(
    appointment_id: int,
    new_status: str,
    notes: str | None = None,
    patient_id_guard: int | None = None,
    db_path: Path | str = DB_PATH,
) -> tuple[bool, str]:
    if new_status not in ("Scheduled", "Completed", "Cancelled"):
        return False, "Invalid appointment status."
    with get_connection(db_path) as conn:
        if patient_id_guard is not None:
            row = conn.execute(
                "SELECT id FROM appointments WHERE id = ? AND patient_id = ?",
                (appointment_id, patient_id_guard),
            ).fetchone()
            if not row:
                return False, "Appointment not found or not permitted."

        if notes is not None:
            conn.execute(
                "UPDATE appointments SET status = ?, notes = ? WHERE id = ?",
                (new_status, notes.strip(), appointment_id),
            )
        else:
            conn.execute(
                "UPDATE appointments SET status = ? WHERE id = ?",
                (new_status, appointment_id),
            )
        conn.commit()
    return True, f"Appointment #{appointment_id} marked as {new_status}."


def delete_appointment(appointment_id: int, db_path: Path | str = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM appointments WHERE id = ?", (appointment_id,))
        conn.commit()


# =============================================================================
# Persistent SQLite Session Helpers
# =============================================================================

def create_session(
    token: str,
    user_id: int | None = None,
    flash: tuple[str, str] | None = None,
    db_path: Path | str = DB_PATH,
) -> None:
    fk, fm = flash if flash else (None, None)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO sessions (token, user_id, flash_kind, flash_message)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(token) DO UPDATE SET
                user_id = excluded.user_id,
                flash_kind = excluded.flash_kind,
                flash_message = excluded.flash_message
            """,
            (token, user_id, fk, fm),
        )
        conn.commit()


def get_session(token: str, db_path: Path | str = DB_PATH) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT token, user_id, flash_kind, flash_message FROM sessions WHERE token = ?",
            (token,),
        ).fetchone()
    if not row:
        return None
    flash = (row["flash_kind"], row["flash_message"]) if row["flash_kind"] and row["flash_message"] else None
    return {"token": row["token"], "user_id": row["user_id"], "flash": flash}


def set_session_flash(token: str, kind: str, message: str, db_path: Path | str = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE sessions SET flash_kind = ?, flash_message = ? WHERE token = ?",
            (kind, message, token),
        )
        conn.commit()


def pop_session_flash(token: str, db_path: Path | str = DB_PATH) -> tuple[str, str] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT flash_kind, flash_message FROM sessions WHERE token = ?",
            (token,),
        ).fetchone()
        if not row or not row["flash_kind"] or not row["flash_message"]:
            return None
        conn.execute(
            "UPDATE sessions SET flash_kind = NULL, flash_message = NULL WHERE token = ?",
            (token,),
        )
        conn.commit()
    return (row["flash_kind"], row["flash_message"])


def delete_session(token: str, db_path: Path | str = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
@contextmanager
def get_connection(db_path: Path | str = DB_PATH):
    """Yield a SQLite connection with foreign keys enabled and always close it."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()


