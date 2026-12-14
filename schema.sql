-- Hospital Management System — Relational SQL Schema (SQLite)
-- Enables foreign key integrity for all relational joins.
PRAGMA foreign_keys = ON;

-- 1. Users table (Authentication & Role-Based Access Control)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 2. Persistent Sessions table (Survives server restarts)
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER,
    flash_kind TEXT,
    flash_message TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- 3. Doctors table
CREATE TABLE IF NOT EXISTS doctors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    specialization TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    consultation_fee REAL NOT NULL DEFAULT 500.0,
    available_days TEXT NOT NULL DEFAULT 'Mon - Fri',
    status TEXT NOT NULL DEFAULT 'Available' CHECK (status IN ('Available', 'On Leave')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 4. Patients table (optionally linked to a user account for self-service portal)
CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER UNIQUE,
    name TEXT NOT NULL,
    age INTEGER NOT NULL CHECK (age >= 0 AND age <= 130),
    gender TEXT NOT NULL CHECK (gender IN ('Male', 'Female', 'Other')),
    blood_group TEXT NOT NULL DEFAULT 'O+',
    phone TEXT NOT NULL,
    email TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);

-- 5. Appointments table (Junction table joining Patients and Doctors)
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL,
    doctor_id INTEGER NOT NULL,
    appointment_date TEXT NOT NULL,
    appointment_time TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Scheduled' CHECK (status IN ('Scheduled', 'Completed', 'Cancelled')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
    FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE
);

-- Prevent double-booking the same doctor at the same date & time for active appointments
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_slot
ON appointments(doctor_id, appointment_date, appointment_time)
WHERE status != 'Cancelled';

CREATE INDEX IF NOT EXISTS idx_appointments_patient ON appointments(patient_id);
CREATE INDEX IF NOT EXISTS idx_appointments_doctor ON appointments(doctor_id);
CREATE INDEX IF NOT EXISTS idx_appointments_date ON appointments(appointment_date);

-- ============================================================================
-- Example SQL JOIN Queries Used by the Application
-- ============================================================================

-- A. 3-Table INNER JOIN: Complete appointment schedule with patient & doctor details
-- SELECT
--     a.id AS appointment_id,
--     a.appointment_date,
--     a.appointment_time,
--     a.reason,
--     a.status,
--     a.notes,
--     p.id AS patient_id,
--     p.name AS patient_name,
--     p.phone AS patient_phone,
--     p.blood_group,
--     d.id AS doctor_id,
--     d.name AS doctor_name,
--     d.specialization,
--     d.consultation_fee
-- FROM appointments a
-- INNER JOIN patients p ON a.patient_id = p.id
-- INNER JOIN doctors d ON a.doctor_id = d.id
-- ORDER BY a.appointment_date DESC, a.appointment_time ASC;

-- B. LEFT JOIN + Aggregation: Doctor workload & completed consultation fee
-- SELECT
--     d.id,
--     d.name,
--     d.specialization,
--     d.consultation_fee,
--     d.status,
--     COUNT(a.id) AS total_appointments,
--     SUM(CASE WHEN a.status = 'Scheduled' THEN 1 ELSE 0 END) AS scheduled_count,
--     SUM(CASE WHEN a.status = 'Completed' THEN 1 ELSE 0 END) AS completed_count,
--     COALESCE(SUM(CASE WHEN a.status = 'Completed' THEN d.consultation_fee ELSE 0 END), 0) AS completed_consultation_fee
-- FROM doctors d
-- LEFT JOIN appointments a ON d.id = a.doctor_id
-- GROUP BY d.id
-- ORDER BY total_appointments DESC, d.name ASC;

-- C. LEFT JOIN across 3 tables: Patient directory with portal account status & visit stats
-- SELECT
--     p.id,
--     p.name,
--     p.age,
--     p.gender,
--     p.blood_group,
--     p.phone,
--     p.email,
--     u.role AS account_role,
--     COUNT(a.id) AS total_visits,
--     MAX(a.appointment_date) AS last_appointment_date
-- FROM patients p
-- LEFT JOIN users u ON p.user_id = u.id
-- LEFT JOIN appointments a ON p.id = a.patient_id
-- GROUP BY p.id
-- ORDER BY p.created_at DESC;
