"""Hospital Management System — Python + SQLite Web Application.

Runs out-of-the-box with Python 3 standard library (no external pip installs
required). Supports Role-Based Access Control (Admin & Patient User),
doctors/patients/appointments management, and relational SQL JOIN views.

Usage:
    python3 app.py
Then open http://127.0.0.1:8000 in your browser.
"""

from __future__ import annotations

import html
import os
import http.cookies
import secrets
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import database as db

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

# Sessions are persisted in SQLite (sessions table) via database.py


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def badge_class(status: str) -> str:
    slug = status.lower().replace(" ", "-")
    if slug in ("scheduled", "available", "completed", "cancelled", "on-leave"):
        return f"badge badge-{slug}"
    return "badge badge-neutral"


def render_layout(
    title: str,
    body_html: str,
    user: dict[str, Any] | None = None,
    active: str = "",
    flash: tuple[str, str] | None = None,
) -> str:
    nav_html = ""
    user_html = ""
    if user:
        if user["role"] == "admin":
            links = [
                ("/admin", "Dashboard", "dashboard"),
                ("/admin/appointments", "Appointments (Joined)", "appointments"),
                ("/admin/doctors", "Doctors", "doctors"),
                ("/admin/patients", "Patients", "patients"),
                ("/admin/reports", "SQL Joins & Reports", "reports"),
            ]
        else:
            links = [
                ("/portal", "My Appointments", "portal"),
                ("/portal/book", "Book Appointment", "book"),
                ("/portal/doctors", "Doctors", "doctors"),
                ("/portal/profile", "My Profile", "profile"),
            ]
        nav_items = "".join(
            f'<a href="{href}" class="{"active" if active == key else ""}">{esc(label)}</a>'
            for href, label, key in links
        )
        nav_html = f'<nav class="nav-links">{nav_items}</nav>'
        user_html = (
            f'<div class="user-pill">'
            f'<span>{esc(user["full_name"])}</span>'
            f'<span class="role-chip">{esc(user["role"])}</span>'
            f'<a href="/logout" class="btn btn-secondary btn-sm">Logout</a>'
            f"</div>"
        )
    else:
        nav_html = (
            '<nav class="nav-links">'
            f'<a href="/login" class="{"active" if active == "login" else ""}">Sign In</a>'
            f'<a href="/register" class="{"active" if active == "register" else ""}">Patient Register</a>'
            "</nav>"
        )

    flash_html = ""
    if flash:
        kind, message = flash
        css = "alert-success" if kind == "success" else "alert-error"
        flash_html = f'<div class="alert {css}">{esc(message)}</div>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)} — CareBridge HMS</title>
  <link rel="stylesheet" href="/static/style.css">
</head>
<body>
  <header class="topbar">
    <a class="brand" href="/">
      <span class="brand-mark">+</span>
      <span>CareBridge Hospital Management</span>
    </a>
    {nav_html}
    {user_html}
  </header>
  <main class="container">
    {flash_html}
    {body_html}
  </main>
</body>
</html>"""


class HospitalHandler(BaseHTTPRequestHandler):
    db_path = db.DB_PATH

    def log_message(self, format: str, *args: Any) -> None:
        # Clean concise server log
        print(f"[HMS] {self.address_string()} - {format % args}")

    # ------------------------------------------------------------------
    # Session & Request Helpers
    # ------------------------------------------------------------------

    def _get_session_token(self) -> str | None:
        raw = self.headers.get("Cookie", "")
        if not raw:
            return None
        cookie = http.cookies.SimpleCookie()
        cookie.load(raw)
        morsel = cookie.get("hms_session")
        return morsel.value if morsel else None

    def _get_session(self) -> tuple[str | None, dict[str, Any] | None]:
        token = self._get_session_token()
        if token:
            sess = db.get_session(token, db_path=self.db_path)
            if sess:
                return token, sess
        return None, None

    def _current_user(self) -> dict[str, Any] | None:
        _, sess = self._get_session()
        if not sess or not sess.get("user_id"):
            return None
        return db.get_user_by_id(sess["user_id"], db_path=self.db_path)

    def _pop_flash(self) -> tuple[str, str] | None:
        token, sess = self._get_session()
        if token and sess and sess.get("flash"):
            return db.pop_session_flash(token, db_path=self.db_path)
        return None

    def _set_flash(self, kind: str, message: str) -> str | None:
        token, sess = self._get_session()
        if token and sess is not None:
            db.set_session_flash(token, kind, message, db_path=self.db_path)
            return None
        new_token = secrets.token_urlsafe(24)
        db.create_session(new_token, user_id=None, flash=(kind, message), db_path=self.db_path)
        return new_token

    def _parse_post_form(self) -> dict[str, str]:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8", errors="replace")
        parsed = urllib.parse.parse_qs(body, keep_blank_values=True)
        return {k: v[0] if v else "" for k, v in parsed.items()}

    def _send_html(self, html_body: str, status: int = 200, set_cookie_token: str | None = None) -> None:
        data = html_body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        if set_cookie_token:
            self.send_header("Set-Cookie", f"hms_session={set_cookie_token}; Path=/; HttpOnly; SameSite=Lax")
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, location: str, set_cookie_token: str | None = None, clear_cookie: bool = False) -> None:
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", location)
        if clear_cookie:
            self.send_header("Set-Cookie", "hms_session=; Path=/; Max-Age=0; HttpOnly")
        elif set_cookie_token:
            self.send_header("Set-Cookie", f"hms_session={set_cookie_token}; Path=/; HttpOnly; SameSite=Lax")
        self.end_headers()

    def _require_role(self, role: str) -> dict[str, Any] | None:
        user = self._current_user()
        if not user:
            token = self._set_flash("error", "Please sign in to continue.")
            self._redirect("/login", set_cookie_token=token)
            return None
        if user["role"] != role:
            target = "/admin" if user["role"] == "admin" else "/portal"
            self._set_flash("error", "You do not have permission to access that page.")
            self._redirect(target)
            return None
        return user

    # ------------------------------------------------------------------
    # GET Router
    # ------------------------------------------------------------------

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}

        if path == "/static/style.css":
            css = (STATIC_DIR / "style.css").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/css; charset=utf-8")
            self.send_header("Content-Length", str(len(css)))
            self.end_headers()
            self.wfile.write(css)
            return

        if path == "/":
            user = self._current_user()
            if user:
                self._redirect("/admin" if user["role"] == "admin" else "/portal")
            else:
                self._redirect("/login")
            return

        if path == "/login":
            self._render_login()
            return

        if path == "/register":
            self._render_register()
            return

        if path == "/logout":
            token = self._get_session_token()
            if token:
                db.delete_session(token, db_path=self.db_path)
            self._redirect("/login", clear_cookie=True)
            return

        # Admin routes
        if path == "/admin":
            user = self._require_role("admin")
            if user:
                self._render_admin_dashboard(user)
            return
        if path == "/admin/appointments":
            user = self._require_role("admin")
            if user:
                self._render_admin_appointments(user, query)
            return
        if path == "/admin/doctors":
            user = self._require_role("admin")
            if user:
                self._render_admin_doctors(user, query)
            return
        if path == "/admin/patients":
            user = self._require_role("admin")
            if user:
                self._render_admin_patients(user, query)
            return
        if path == "/admin/reports":
            user = self._require_role("admin")
            if user:
                self._render_admin_reports(user)
            return

        # Patient / User routes
        if path == "/portal":
            user = self._require_role("user")
            if user:
                self._render_user_portal(user)
            return
        if path == "/portal/book":
            user = self._require_role("user")
            if user:
                self._render_user_book(user, query)
            return
        if path == "/portal/doctors":
            user = self._require_role("user")
            if user:
                self._render_user_doctors(user, query)
            return
        if path == "/portal/profile":
            user = self._require_role("user")
            if user:
                self._render_user_profile(user)
            return

        self._send_html(
            render_layout("Not Found", '<div class="card"><h1>404 — Page Not Found</h1><p class="muted">The requested page does not exist.</p></div>', self._current_user()),
            status=404,
        )

    # ------------------------------------------------------------------
    # POST Router
    # ------------------------------------------------------------------

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path.rstrip("/") or "/"
        form = self._parse_post_form()

        if path == "/login":
            user = db.authenticate_user(form.get("email", ""), form.get("password", ""), db_path=self.db_path)
            if not user:
                token = self._set_flash("error", "Invalid email or password.")
                self._redirect("/login", set_cookie_token=token)
                return
            token = secrets.token_urlsafe(24)
            db.create_session(
                token,
                user_id=user["id"],
                flash=("success", f"Welcome back, {user['full_name']}."),
                db_path=self.db_path,
            )
            dest = "/admin" if user["role"] == "admin" else "/portal"
            self._redirect(dest, set_cookie_token=token)
            return

        if path == "/register":
            try:
                age = int(form.get("age", "0"))
            except ValueError:
                age = -1
            if not form.get("full_name") or not form.get("email") or len(form.get("password", "")) < 6 or age < 0:
                token = self._set_flash("error", "Please fill all required fields (password min 6 chars, valid age).")
                self._redirect("/register", set_cookie_token=token)
                return
            ok, msg = db.register_patient_user(
                full_name=form["full_name"],
                email=form["email"],
                password=form["password"],
                age=age,
                gender=form.get("gender", "Other"),
                blood_group=form.get("blood_group", "O+"),
                phone=form.get("phone", ""),
                address=form.get("address", ""),
                db_path=self.db_path,
            )
            token = self._set_flash("success" if ok else "error", msg)
            self._redirect("/login" if ok else "/register", set_cookie_token=token)
            return

        # Admin POST actions
        if path == "/admin/doctors/add":
            if not self._require_role("admin"):
                return
            try:
                fee = float(form.get("consultation_fee", "500"))
            except ValueError:
                fee = 500.0
            ok, msg = db.add_doctor(
                name=form.get("name", ""),
                specialization=form.get("specialization", ""),
                phone=form.get("phone", ""),
                email=form.get("email", ""),
                consultation_fee=fee,
                available_days=form.get("available_days", "Mon - Fri"),
                status=form.get("status", "Available"),
                db_path=self.db_path,
            )
            self._set_flash("success" if ok else "error", msg)
            self._redirect("/admin/doctors")
            return

        if path == "/admin/doctors/toggle":
            if not self._require_role("admin"):
                return
            db.toggle_doctor_status(int(form["doctor_id"]), db_path=self.db_path)
            self._set_flash("success", "Doctor availability updated.")
            self._redirect("/admin/doctors")
            return

        if path == "/admin/doctors/delete":
            if not self._require_role("admin"):
                return
            db.delete_doctor(int(form["doctor_id"]), db_path=self.db_path)
            self._set_flash("success", "Doctor removed.")
            self._redirect("/admin/doctors")
            return

        if path == "/admin/patients/add":
            if not self._require_role("admin"):
                return
            ok, msg = db.add_patient(
                name=form.get("name", ""),
                age=int(form.get("age", "0")),
                gender=form.get("gender", "Other"),
                blood_group=form.get("blood_group", "O+"),
                phone=form.get("phone", ""),
                email=form.get("email", ""),
                address=form.get("address", ""),
                db_path=self.db_path,
            )
            self._set_flash("success" if ok else "error", msg)
            self._redirect("/admin/patients")
            return

        if path == "/admin/patients/delete":
            if not self._require_role("admin"):
                return
            db.delete_patient(int(form["patient_id"]), db_path=self.db_path)
            self._set_flash("success", "Patient record deleted.")
            self._redirect("/admin/patients")
            return

        if path == "/admin/appointments/add":
            if not self._require_role("admin"):
                return
            ok, msg = db.book_appointment(
                patient_id=int(form["patient_id"]),
                doctor_id=int(form["doctor_id"]),
                appointment_date=form.get("appointment_date", ""),
                appointment_time=form.get("appointment_time", ""),
                reason=form.get("reason", ""),
                notes=form.get("notes", ""),
                db_path=self.db_path,
            )
            self._set_flash("success" if ok else "error", msg)
            self._redirect("/admin/appointments")
            return

        if path == "/admin/appointments/status":
            if not self._require_role("admin"):
                return
            ok, msg = db.update_appointment_status(
                appointment_id=int(form["appointment_id"]),
                new_status=form.get("status", "Scheduled"),
                notes=form.get("notes") if "notes" in form else None,
                db_path=self.db_path,
            )
            self._set_flash("success" if ok else "error", msg)
            self._redirect("/admin/appointments")
            return

        if path == "/admin/appointments/delete":
            if not self._require_role("admin"):
                return
            db.delete_appointment(int(form["appointment_id"]), db_path=self.db_path)
            self._set_flash("success", "Appointment deleted.")
            self._redirect("/admin/appointments")
            return

        # Patient / User POST actions
        if path == "/portal/book":
            user = self._require_role("user")
            if not user:
                return
            patient = db.get_patient_by_user_id(user["id"], db_path=self.db_path)
            if not patient:
                self._set_flash("error", "Patient profile not found.")
                self._redirect("/portal")
                return
            ok, msg = db.book_appointment(
                patient_id=patient["id"],
                doctor_id=int(form["doctor_id"]),
                appointment_date=form.get("appointment_date", ""),
                appointment_time=form.get("appointment_time", ""),
                reason=form.get("reason", ""),
                db_path=self.db_path,
            )
            self._set_flash("success" if ok else "error", msg)
            self._redirect("/portal" if ok else "/portal/book")
            return

        if path == "/portal/appointments/cancel":
            user = self._require_role("user")
            if not user:
                return
            patient = db.get_patient_by_user_id(user["id"], db_path=self.db_path)
            ok, msg = db.update_appointment_status(
                appointment_id=int(form["appointment_id"]),
                new_status="Cancelled",
                patient_id_guard=patient["id"] if patient else -1,
                db_path=self.db_path,
            )
            self._set_flash("success" if ok else "error", msg)
            self._redirect("/portal")
            return

        if path == "/portal/profile":
            user = self._require_role("user")
            if not user:
                return
            patient = db.get_patient_by_user_id(user["id"], db_path=self.db_path)
            if patient:
                db.update_patient_profile(
                    patient_id=patient["id"],
                    name=form.get("name", patient["name"]),
                    age=int(form.get("age", patient["age"])),
                    gender=form.get("gender", patient["gender"]),
                    blood_group=form.get("blood_group", patient["blood_group"]),
                    phone=form.get("phone", patient["phone"]),
                    address=form.get("address", patient["address"]),
                    db_path=self.db_path,
                )
                self._set_flash("success", "Profile updated successfully.")
            self._redirect("/portal/profile")
            return

        self._redirect("/")

    # ------------------------------------------------------------------
    # View Renderers — Auth
    # ------------------------------------------------------------------

    def _render_login(self) -> None:
        flash = self._pop_flash()
        body = """
        <div class="auth-shell">
          <div class="auth-card">
            <h1>Sign In</h1>
            <p class="sub">Access the Admin Management Console or Patient Self-Service Portal.</p>
            <form method="post" action="/login" class="form-grid">
              <div class="form-group full">
                <label for="email">Email Address</label>
                <input id="email" name="email" type="email" required placeholder="you@example.com">
              </div>
              <div class="form-group full">
                <label for="password">Password</label>
                <input id="password" name="password" type="password" required placeholder="••••••••">
              </div>
              <div class="form-group full">
                <button type="submit" class="btn btn-primary">Sign In</button>
              </div>
            </form>
            <p class="muted" style="margin-top:14px;">New patient? <a href="/register">Create a patient account</a></p>
            <div class="demo-box">
              <strong>Demo Accounts:</strong><br>
              Admin: <code>admin@hospital.com</code> / <code>admin123</code><br>
              Patient: <code>priya.sharma@example.com</code> / <code>patient123</code>
            </div>
          </div>
        </div>
        """
        self._send_html(render_layout("Sign In", body, active="login", flash=flash))

    def _render_register(self) -> None:
        flash = self._pop_flash()
        body = """
        <div class="auth-shell">
          <div class="auth-card" style="max-width:580px;">
            <h1>Patient Registration</h1>
            <p class="sub">Creates your login account and links your patient medical profile automatically.</p>
            <form method="post" action="/register" class="form-grid">
              <div class="form-group">
                <label>Full Name</label>
                <input name="full_name" required placeholder="e.g. Neha Singh">
              </div>
              <div class="form-group">
                <label>Email</label>
                <input name="email" type="email" required placeholder="neha@example.com">
              </div>
              <div class="form-group">
                <label>Password (min 6 chars)</label>
                <input name="password" type="password" minlength="6" required>
              </div>
              <div class="form-group">
                <label>Phone</label>
                <input name="phone" required placeholder="+91-98765-00000">
              </div>
              <div class="form-group">
                <label>Age</label>
                <input name="age" type="number" min="0" max="130" required>
              </div>
              <div class="form-group">
                <label>Gender</label>
                <select name="gender">
                  <option>Female</option>
                  <option>Male</option>
                  <option>Other</option>
                </select>
              </div>
              <div class="form-group">
                <label>Blood Group</label>
                <select name="blood_group">
                  <option>O+</option><option>O-</option><option>A+</option><option>A-</option>
                  <option>B+</option><option>B-</option><option>AB+</option><option>AB-</option>
                </select>
              </div>
              <div class="form-group">
                <label>Address</label>
                <input name="address" placeholder="City, Area">
              </div>
              <div class="form-group full">
                <button type="submit" class="btn btn-primary">Create Patient Account</button>
              </div>
            </form>
            <p class="muted" style="margin-top:14px;">Already registered? <a href="/login">Sign in here</a></p>
          </div>
        </div>
        """
        self._send_html(render_layout("Register", body, active="register", flash=flash))

    # ------------------------------------------------------------------
    # View Renderers — Admin
    # ------------------------------------------------------------------

    def _render_admin_dashboard(self, user: dict[str, Any]) -> None:
        flash = self._pop_flash()
        m = db.get_dashboard_metrics(self.db_path)
        recent = db.get_joined_appointments(db_path=self.db_path)[:6]
        dept = db.get_department_summary(self.db_path)

        appt_rows = "".join(
            f"""<tr>
              <td>#{r['appointment_id']}</td>
              <td><strong>{esc(r['appointment_date'])}</strong><br><span class="muted">{esc(r['appointment_time'])}</span></td>
              <td>{esc(r['patient_name'])}<br><span class="muted">{esc(r['blood_group'])} · {esc(r['patient_phone'])}</span></td>
              <td>{esc(r['doctor_name'])}<br><span class="muted">{esc(r['specialization'])}</span></td>
              <td><span class="{badge_class(r['status'])}">{esc(r['status'])}</span></td>
            </tr>"""
            for r in recent
        )

        dept_rows = "".join(
            f"""<tr>
              <td><strong>{esc(d['department'])}</strong></td>
              <td class="num">{d['doctor_count']}</td>
              <td class="num">{d['total_appointments']}</td>
              <td class="num">₹{d['total_consultation_fee']:,.0f}</td>
            </tr>"""
            for d in dept
        )

        body = f"""
        <div class="page-header">
          <div>
            <h1>Admin Dashboard</h1>
            <p>Live operational overview powered by SQL JOINs across doctors, patients, and appointments.</p>
          </div>
          <div class="actions-inline">
            <a href="/admin/appointments" class="btn btn-primary">Manage Appointments</a>
            <a href="/admin/reports" class="btn btn-secondary">Inspect SQL Joins</a>
          </div>
        </div>

        <div class="stats-grid">
          <div class="stat-card">
            <div class="stat-label">Doctors</div>
            <div class="stat-value">{m['total_doctors']}</div>
            <div class="stat-sub">{m['available_doctors']} available today</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Patients</div>
            <div class="stat-value">{m['total_patients']}</div>
            <div class="stat-sub">Portal &amp; walk-in records</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Appointments</div>
            <div class="stat-value">{m['total_appointments']}</div>
            <div class="stat-sub">{m['scheduled']} scheduled · {m['completed']} completed</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Completed Consultation Fee</div>
            <div class="stat-value">₹{m['consultation_fee']:,.0f}</div>
            <div class="stat-sub">Joined from doctors.consultation_fee</div>
          </div>
        </div>

        <div class="grid-2">
          <div class="card">
            <div class="card-header">
              <h2>Recent Appointments (3-Table INNER JOIN)</h2>
              <a href="/admin/appointments" class="btn btn-secondary btn-sm">View All</a>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>ID</th><th>Date</th><th>Patient</th><th>Doctor</th><th>Status</th></tr></thead>
                <tbody>{appt_rows or '<tr><td colspan="5" class="muted">No appointments yet.</td></tr>'}</tbody>
              </table>
            </div>
          </div>

          <div class="card">
            <div class="card-header">
              <h2>Department Summary (LEFT JOIN + GROUP BY)</h2>
              <a href="/admin/reports" class="btn btn-secondary btn-sm">Full Report</a>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>Department</th><th class="num">Doctors</th><th class="num">Appointments</th><th class="num">Consultation Fee</th></tr></thead>
                <tbody>{dept_rows}</tbody>
              </table>
            </div>
          </div>
        </div>
        """
        self._send_html(render_layout("Admin Dashboard", body, user=user, active="dashboard", flash=flash))

    def _render_admin_appointments(self, user: dict[str, Any], query: dict[str, str]) -> None:
        flash = self._pop_flash()
        search = query.get("q", "")
        status_filter = query.get("status", "")
        doctor_filter = int(query["doctor_id"]) if query.get("doctor_id", "").isdigit() else None

        appointments = db.get_joined_appointments(
            search=search, status=status_filter, doctor_id=doctor_filter, db_path=self.db_path
        )
        doctors = db.get_doctors_with_stats(db_path=self.db_path)
        patients = db.get_patients_with_stats(db_path=self.db_path)

        doc_options = "".join(
            f'<option value="{d["id"]}" {"selected" if doctor_filter == d["id"] else ""}>{esc(d["name"])} ({esc(d["specialization"])})</option>'
            for d in doctors
        )
        avail_doc_options = "".join(
            f'<option value="{d["id"]}">{esc(d["name"])} — {esc(d["specialization"])} (₹{d["consultation_fee"]:.0f})</option>'
            for d in doctors
            if d["status"] == "Available"
        )
        patient_options = "".join(
            f'<option value="{p["id"]}">{esc(p["name"])} ({esc(p["phone"])})</option>'
            for p in patients
        )

        rows_html = "".join(
            f"""<tr>
              <td>#{r['appointment_id']}</td>
              <td><strong>{esc(r['appointment_date'])}</strong><br><span class="muted">{esc(r['appointment_time'])}</span></td>
              <td><strong>{esc(r['patient_name'])}</strong><br><span class="muted">{esc(r['blood_group'])} · {esc(r['patient_phone'])}</span></td>
              <td><strong>{esc(r['doctor_name'])}</strong><br><span class="muted">{esc(r['specialization'])} · ₹{r['consultation_fee']:.0f}</span></td>
              <td>{esc(r['reason'])}{f'<br><span class="muted">Note: {esc(r["notes"])}</span>' if r['notes'] else ''}</td>
              <td><span class="{badge_class(r['status'])}">{esc(r['status'])}</span></td>
              <td>
                <div class="actions-inline">
                  <form method="post" action="/admin/appointments/status">
                    <input type="hidden" name="appointment_id" value="{r['appointment_id']}">
                    <input type="hidden" name="status" value="Completed">
                    <button class="btn btn-primary btn-sm" type="submit">Complete</button>
                  </form>
                  <form method="post" action="/admin/appointments/status">
                    <input type="hidden" name="appointment_id" value="{r['appointment_id']}">
                    <input type="hidden" name="status" value="Cancelled">
                    <button class="btn btn-secondary btn-sm" type="submit">Cancel</button>
                  </form>
                  <form method="post" action="/admin/appointments/delete">
                    <input type="hidden" name="appointment_id" value="{r['appointment_id']}">
                    <button class="btn btn-danger btn-sm" type="submit">Delete</button>
                  </form>
                </div>
              </td>
            </tr>"""
            for r in appointments
        )

        body = f"""
        <div class="page-header">
          <div>
            <h1>Appointments (Joined Schedule)</h1>
            <p>Combines <code>appointments</code>, <code>patients</code>, and <code>doctors</code> via SQL <code>INNER JOIN</code>.</p>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h2>Schedule New Appointment</h2></div>
          <form method="post" action="/admin/appointments/add" class="form-grid">
            <div class="form-group">
              <label>Patient</label>
              <select name="patient_id" required>{patient_options}</select>
            </div>
            <div class="form-group">
              <label>Doctor (Available)</label>
              <select name="doctor_id" required>{avail_doc_options}</select>
            </div>
            <div class="form-group">
              <label>Date</label>
              <input type="date" name="appointment_date" required value="2026-12-20">
            </div>
            <div class="form-group">
              <label>Time</label>
              <input type="time" name="appointment_time" required value="10:30">
            </div>
            <div class="form-group full">
              <label>Reason for Visit</label>
              <input name="reason" required placeholder="e.g. Annual physical checkup">
            </div>
            <div class="form-group full">
              <button type="submit" class="btn btn-primary">Create Appointment</button>
            </div>
          </form>
        </div>

        <div class="card">
          <div class="card-header"><h2>All Joined Appointments ({len(appointments)})</h2></div>
          <form method="get" action="/admin/appointments" class="filter-bar">
            <input name="q" value="{esc(search)}" placeholder="Search patient, doctor, reason...">
            <select name="status">
              <option value="">All Statuses</option>
              <option value="Scheduled" {"selected" if status_filter == "Scheduled" else ""}>Scheduled</option>
              <option value="Completed" {"selected" if status_filter == "Completed" else ""}>Completed</option>
              <option value="Cancelled" {"selected" if status_filter == "Cancelled" else ""}>Cancelled</option>
            </select>
            <select name="doctor_id">
              <option value="">All Doctors</option>
              {doc_options}
            </select>
            <button type="submit" class="btn btn-primary">Filter</button>
            <a href="/admin/appointments" class="btn btn-secondary">Reset</a>
          </form>
          <div class="table-wrap">
            <table>
              <thead><tr><th>ID</th><th>Date &amp; Time</th><th>Patient</th><th>Doctor</th><th>Reason</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>{rows_html or '<tr><td colspan="7" class="muted">No matching appointments found.</td></tr>'}</tbody>
            </table>
          </div>
        </div>
        """
        self._send_html(render_layout("Appointments", body, user=user, active="appointments", flash=flash))

    def _render_admin_doctors(self, user: dict[str, Any], query: dict[str, str]) -> None:
        flash = self._pop_flash()
        search = query.get("q", "")
        doctors = db.get_doctors_with_stats(search=search, db_path=self.db_path)

        rows_html = "".join(
            f"""<tr>
              <td><strong>{esc(d['name'])}</strong><br><span class="muted">{esc(d['email'])}</span></td>
              <td>{esc(d['specialization'])}</td>
              <td>{esc(d['phone'])}<br><span class="muted">{esc(d['available_days'])}</span></td>
              <td class="num">₹{d['consultation_fee']:,.0f}</td>
              <td class="num">{d['total_appointments']} <span class="muted">({d['scheduled_count']} upcoming)</span></td>
              <td class="num">₹{d['completed_consultation_fee']:,.0f}</td>
              <td><span class="{badge_class(d['status'])}">{esc(d['status'])}</span></td>
              <td>
                <div class="actions-inline">
                  <form method="post" action="/admin/doctors/toggle">
                    <input type="hidden" name="doctor_id" value="{d['id']}">
                    <button class="btn btn-secondary btn-sm" type="submit">Toggle Status</button>
                  </form>
                  <form method="post" action="/admin/doctors/delete">
                    <input type="hidden" name="doctor_id" value="{d['id']}">
                    <button class="btn btn-danger btn-sm" type="submit">Delete</button>
                  </form>
                </div>
              </td>
            </tr>"""
            for d in doctors
        )

        body = f"""
        <div class="page-header">
          <div>
            <h1>Doctors Directory</h1>
            <p>Each doctor row is enriched with appointment counts &amp; consultation fees via SQL <code>LEFT JOIN</code>.</p>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h2>Add New Doctor</h2></div>
          <form method="post" action="/admin/doctors/add" class="form-grid">
            <div class="form-group"><label>Doctor Name</label><input name="name" required placeholder="Dr. Ritu Verma"></div>
            <div class="form-group"><label>Specialization</label><input name="specialization" required placeholder="Cardiology"></div>
            <div class="form-group"><label>Phone</label><input name="phone" required placeholder="+91-98101-00000"></div>
            <div class="form-group"><label>Email</label><input type="email" name="email" required placeholder="ritu@hospital.com"></div>
            <div class="form-group"><label>Consultation Fee (₹)</label><input type="number" step="50" name="consultation_fee" required value="700"></div>
            <div class="form-group"><label>Available Days</label><input name="available_days" required value="Mon - Fri"></div>
            <div class="form-group full"><button type="submit" class="btn btn-primary">Add Doctor</button></div>
          </form>
        </div>

        <div class="card">
          <div class="card-header"><h2>All Doctors ({len(doctors)})</h2></div>
          <form method="get" action="/admin/doctors" class="filter-bar">
            <input name="q" value="{esc(search)}" placeholder="Search name or specialization...">
            <button type="submit" class="btn btn-primary">Search</button>
            <a href="/admin/doctors" class="btn btn-secondary">Reset</a>
          </form>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Doctor</th><th>Specialization</th><th>Contact &amp; Days</th><th class="num">Fee</th><th class="num">Appointments</th><th class="num">Consultation Fee</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>{rows_html or '<tr><td colspan="8" class="muted">No doctors found.</td></tr>'}</tbody>
            </table>
          </div>
        </div>
        """
        self._send_html(render_layout("Doctors", body, user=user, active="doctors", flash=flash))

    def _render_admin_patients(self, user: dict[str, Any], query: dict[str, str]) -> None:
        flash = self._pop_flash()
        search = query.get("q", "")
        patients = db.get_patients_with_stats(search=search, db_path=self.db_path)

        rows_html = "".join(
            f"""<tr>
              <td><strong>{esc(p['name'])}</strong><br><span class="muted">{esc(p['email'])}</span></td>
              <td>{p['age']} yrs · {esc(p['gender'])}<br><span class="muted">Blood: {esc(p['blood_group'])}</span></td>
              <td>{esc(p['phone'])}<br><span class="muted">{esc(p['address'])}</span></td>
              <td><span class="badge badge-neutral">{esc(p['account_type'])}</span></td>
              <td class="num">{p['total_visits']}</td>
              <td>{esc(p['last_appointment_date'] or '—')}</td>
              <td>
                <form method="post" action="/admin/patients/delete">
                  <input type="hidden" name="patient_id" value="{p['id']}">
                  <button class="btn btn-danger btn-sm" type="submit">Delete</button>
                </form>
              </td>
            </tr>"""
            for p in patients
        )

        body = f"""
        <div class="page-header">
          <div>
            <h1>Patients Directory</h1>
            <p>Joins <code>patients</code> with <code>users</code> and <code>appointments</code> via SQL <code>LEFT JOIN</code>.</p>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h2>Register Walk-in Patient</h2></div>
          <form method="post" action="/admin/patients/add" class="form-grid">
            <div class="form-group"><label>Patient Name</label><input name="name" required placeholder="Full name"></div>
            <div class="form-group"><label>Age</label><input type="number" name="age" min="0" max="130" required></div>
            <div class="form-group"><label>Gender</label><select name="gender"><option>Female</option><option>Male</option><option>Other</option></select></div>
            <div class="form-group"><label>Blood Group</label><select name="blood_group"><option>O+</option><option>O-</option><option>A+</option><option>A-</option><option>B+</option><option>B-</option><option>AB+</option><option>AB-</option></select></div>
            <div class="form-group"><label>Phone</label><input name="phone" required placeholder="+91-98765-00000"></div>
            <div class="form-group"><label>Email</label><input type="email" name="email" required placeholder="patient@example.com"></div>
            <div class="form-group full"><label>Address</label><input name="address" placeholder="Street, City"></div>
            <div class="form-group full"><button type="submit" class="btn btn-primary">Add Patient</button></div>
          </form>
        </div>

        <div class="card">
          <div class="card-header"><h2>All Patients ({len(patients)})</h2></div>
          <form method="get" action="/admin/patients" class="filter-bar">
            <input name="q" value="{esc(search)}" placeholder="Search name, phone, blood group...">
            <button type="submit" class="btn btn-primary">Search</button>
            <a href="/admin/patients" class="btn btn-secondary">Reset</a>
          </form>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Patient</th><th>Demographics</th><th>Contact &amp; Address</th><th>Account</th><th class="num">Visits</th><th>Last Visit</th><th>Action</th></tr></thead>
              <tbody>{rows_html or '<tr><td colspan="7" class="muted">No patients found.</td></tr>'}</tbody>
            </table>
          </div>
        </div>
        """
        self._send_html(render_layout("Patients", body, user=user, active="patients", flash=flash))

    def _render_admin_reports(self, user: dict[str, Any]) -> None:
        flash = self._pop_flash()
        dept = db.get_department_summary(self.db_path)
        workload = db.get_doctors_with_stats(db_path=self.db_path)

        dept_rows = "".join(
            f"<tr><td><strong>{esc(d['department'])}</strong></td><td class='num'>{d['doctor_count']}</td><td class='num'>{d['total_appointments']}</td><td class='num'>{d['scheduled_count']}</td><td class='num'>{d['completed_count']}</td><td class='num'>₹{d['total_consultation_fee']:,.0f}</td></tr>"
            for d in dept
        )
        doc_rows = "".join(
            f"<tr><td><strong>{esc(d['name'])}</strong></td><td>{esc(d['specialization'])}</td><td class='num'>{d['total_appointments']}</td><td class='num'>{d['scheduled_count']}</td><td class='num'>{d['completed_count']}</td><td class='num'>₹{d['completed_consultation_fee']:,.0f}</td></tr>"
            for d in workload
        )

        body = f"""
        <div class="page-header">
          <div>
            <h1>SQL Joins &amp; Relational Reports</h1>
            <p>Live outputs alongside the exact SQL JOIN queries joining <code>users</code>, <code>doctors</code>, <code>patients</code>, and <code>appointments</code>.</p>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h2>1. Department Utilization &amp; Consultation Fee (LEFT JOIN + GROUP BY)</h2></div>
          <pre class="sql-block">{esc(db.JOIN_DEPARTMENT_SUMMARY_SQL.strip())}</pre>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Department</th><th class="num">Doctors</th><th class="num">Total Appts</th><th class="num">Scheduled</th><th class="num">Completed</th><th class="num">Consultation Fee</th></tr></thead>
              <tbody>{dept_rows}</tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h2>2. Doctor Workload Report (LEFT JOIN)</h2></div>
          <pre class="sql-block">{esc(db.JOIN_DOCTOR_WORKLOAD_SQL.strip())}</pre>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Doctor</th><th>Specialization</th><th class="num">Total Appts</th><th class="num">Scheduled</th><th class="num">Completed</th><th class="num">Completed Consultation Fee</th></tr></thead>
              <tbody>{doc_rows}</tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h2>3. 3-Table Appointment Join Query (INNER JOIN)</h2></div>
          <pre class="sql-block">{esc(db.JOIN_APPOINTMENTS_SQL.strip())}</pre>
        </div>
        """
        self._send_html(render_layout("SQL Joins & Reports", body, user=user, active="reports", flash=flash))

    # ------------------------------------------------------------------
    # View Renderers — Patient / User Portal
    # ------------------------------------------------------------------

    def _render_user_portal(self, user: dict[str, Any]) -> None:
        flash = self._pop_flash()
        patient = db.get_patient_by_user_id(user["id"], db_path=self.db_path)
        appts = (
            db.get_joined_appointments(patient_id=patient["id"], db_path=self.db_path)
            if patient
            else []
        )
        upcoming = sum(1 for a in appts if a["status"] == "Scheduled")
        completed = sum(1 for a in appts if a["status"] == "Completed")

        rows_html = "".join(
            f"""<tr>
              <td>#{a['appointment_id']}</td>
              <td><strong>{esc(a['appointment_date'])}</strong><br><span class="muted">{esc(a['appointment_time'])}</span></td>
              <td><strong>{esc(a['doctor_name'])}</strong><br><span class="muted">{esc(a['specialization'])}</span></td>
              <td class="num">₹{a['consultation_fee']:,.0f}</td>
              <td>{esc(a['reason'])}</td>
              <td><span class="{badge_class(a['status'])}">{esc(a['status'])}</span></td>
              <td>
                {f'''<form method="post" action="/portal/appointments/cancel">
                  <input type="hidden" name="appointment_id" value="{a['appointment_id']}">
                  <button class="btn btn-danger btn-sm" type="submit">Cancel</button>
                </form>''' if a['status'] == 'Scheduled' else '<span class="muted">—</span>'}
              </td>
            </tr>"""
            for a in appts
        )

        body = f"""
        <div class="page-header">
          <div>
            <h1>Welcome, {esc(user['full_name'])}</h1>
            <p>View your appointments joined with doctor details, or book a new consultation.</p>
          </div>
          <a href="/portal/book" class="btn btn-primary">+ Book Appointment</a>
        </div>

        <div class="stats-grid">
          <div class="stat-card"><div class="stat-label">Upcoming</div><div class="stat-value">{upcoming}</div></div>
          <div class="stat-card"><div class="stat-label">Completed Visits</div><div class="stat-value">{completed}</div></div>
          <div class="stat-card"><div class="stat-label">Blood Group</div><div class="stat-value">{esc(patient['blood_group'] if patient else '—')}</div></div>
        </div>

        <div class="card">
          <div class="card-header"><h2>My Appointments</h2></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>ID</th><th>Date &amp; Time</th><th>Doctor</th><th class="num">Fee</th><th>Reason</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>{rows_html or '<tr><td colspan="7" class="muted">You have no appointments yet. <a href="/portal/book">Book one now</a>.</td></tr>'}</tbody>
            </table>
          </div>
        </div>
        """
        self._send_html(render_layout("My Appointments", body, user=user, active="portal", flash=flash))

    def _render_user_book(self, user: dict[str, Any], query: dict[str, str]) -> None:
        flash = self._pop_flash()
        selected_doc = query.get("doctor_id", "")
        doctors = [d for d in db.get_doctors_with_stats(db_path=self.db_path) if d["status"] == "Available"]
        doc_options = "".join(
            f'<option value="{d["id"]}" {"selected" if str(d["id"]) == selected_doc else ""}>{esc(d["name"])} — {esc(d["specialization"])} (₹{d["consultation_fee"]:.0f} · {esc(d["available_days"])})</option>'
            for d in doctors
        )

        body = f"""
        <div class="page-header">
          <div>
            <h1>Book an Appointment</h1>
            <p>Choose an available doctor and preferred slot. Double-bookings are prevented automatically.</p>
          </div>
        </div>

        <div class="card" style="max-width:680px;">
          <form method="post" action="/portal/book" class="form-grid">
            <div class="form-group full">
              <label>Select Doctor</label>
              <select name="doctor_id" required>{doc_options}</select>
            </div>
            <div class="form-group">
              <label>Appointment Date</label>
              <input type="date" name="appointment_date" required value="2026-12-20">
            </div>
            <div class="form-group">
              <label>Preferred Time</label>
              <input type="time" name="appointment_time" required value="10:30">
            </div>
            <div class="form-group full">
              <label>Reason for Visit</label>
              <textarea name="reason" rows="3" required placeholder="Describe symptoms or consultation purpose..."></textarea>
            </div>
            <div class="form-group full">
              <button type="submit" class="btn btn-primary">Confirm Booking</button>
            </div>
          </form>
        </div>
        """
        self._send_html(render_layout("Book Appointment", body, user=user, active="book", flash=flash))

    def _render_user_doctors(self, user: dict[str, Any], query: dict[str, str]) -> None:
        flash = self._pop_flash()
        spec = query.get("specialization", "")
        specs = db.get_specializations(self.db_path)
        doctors = db.get_doctors_with_stats(specialization=spec, db_path=self.db_path)

        spec_options = "".join(
            f'<option value="{esc(s)}" {"selected" if s == spec else ""}>{esc(s)}</option>'
            for s in specs
        )
        rows_html = "".join(
            f"""<tr>
              <td><strong>{esc(d['name'])}</strong></td>
              <td>{esc(d['specialization'])}</td>
              <td>{esc(d['available_days'])}</td>
              <td class="num">₹{d['consultation_fee']:,.0f}</td>
              <td><span class="{badge_class(d['status'])}">{esc(d['status'])}</span></td>
              <td>
                {f'<a href="/portal/book?doctor_id={d["id"]}" class="btn btn-primary btn-sm">Book</a>' if d['status'] == 'Available' else '<span class="muted">Unavailable</span>'}
              </td>
            </tr>"""
            for d in doctors
        )

        body = f"""
        <div class="page-header">
          <div>
            <h1>Find a Doctor</h1>
            <p>Browse specialists, consultation fees, and live availability.</p>
          </div>
        </div>
        <div class="card">
          <form method="get" action="/portal/doctors" class="filter-bar">
            <select name="specialization">
              <option value="">All Specializations</option>
              {spec_options}
            </select>
            <button type="submit" class="btn btn-primary">Filter</button>
            <a href="/portal/doctors" class="btn btn-secondary">Reset</a>
          </form>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Doctor</th><th>Specialization</th><th>Available Days</th><th class="num">Fee</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>{rows_html}</tbody>
            </table>
          </div>
        </div>
        """
        self._send_html(render_layout("Doctors", body, user=user, active="doctors", flash=flash))

    def _render_user_profile(self, user: dict[str, Any]) -> None:
        flash = self._pop_flash()
        p = db.get_patient_by_user_id(user["id"], db_path=self.db_path)
        if not p:
            self._send_html(render_layout("Profile", '<div class="card">Profile not found.</div>', user=user, active="profile"))
            return

        genders = "".join(
            f'<option {"selected" if p["gender"] == g else ""}>{g}</option>'
            for g in ("Female", "Male", "Other")
        )
        bloods = "".join(
            f'<option {"selected" if p["blood_group"] == b else ""}>{b}</option>'
            for b in ("O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-")
        )

        body = f"""
        <div class="page-header">
          <div>
            <h1>My Patient Profile</h1>
            <p>Keep your contact and medical details up to date.</p>
          </div>
        </div>
        <div class="card" style="max-width:680px;">
          <form method="post" action="/portal/profile" class="form-grid">
            <div class="form-group"><label>Full Name</label><input name="name" value="{esc(p['name'])}" required></div>
            <div class="form-group"><label>Age</label><input type="number" name="age" value="{p['age']}" min="0" max="130" required></div>
            <div class="form-group"><label>Gender</label><select name="gender">{genders}</select></div>
            <div class="form-group"><label>Blood Group</label><select name="blood_group">{bloods}</select></div>
            <div class="form-group"><label>Phone</label><input name="phone" value="{esc(p['phone'])}" required></div>
            <div class="form-group"><label>Email (Account)</label><input value="{esc(p['email'])}" disabled></div>
            <div class="form-group full"><label>Address</label><input name="address" value="{esc(p['address'])}"></div>
            <div class="form-group full"><button type="submit" class="btn btn-primary">Save Changes</button></div>
          </form>
        </div>
        """
        self._send_html(render_layout("My Profile", body, user=user, active="profile", flash=flash))


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    db.init_db()
    server = ThreadingHTTPServer((host, port), HospitalHandler)
    print(f"CareBridge Hospital Management System running at http://{host}:{port}")
    print("Demo Admin:   admin@hospital.com / admin123")
    print("Demo Patient: priya.sharma@example.com / patient123")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
        server.server_close()


if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    run_server(host=host, port=port)
