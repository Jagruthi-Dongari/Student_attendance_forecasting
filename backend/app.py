import os
import math
import re
import secrets
import hashlib
from pathlib import Path

from functools import lru_cache
from datetime import datetime, timedelta
from flask import Flask, request, redirect, url_for, session, flash, jsonify, get_flashed_messages, render_template
from sqlalchemy import create_engine, text
from werkzeug.security import generate_password_hash, check_password_hash
import pandas as pd
import numpy as np
from dotenv import load_dotenv
from backend.forecasting import FORECAST_DAYS, forecast_from_daily, forecast_percentage


PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_ROOT = PROJECT_ROOT / "frontend"
load_dotenv(PROJECT_ROOT / ".env")

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL")
ADMIN_PASSWORD_HASH = os.getenv("ADMIN_PASSWORD_HASH", "")


app = Flask(
    __name__,
    template_folder=str(FRONTEND_ROOT),
    static_folder=str(FRONTEND_ROOT / "static"),
    static_url_path="/static",
)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-change-me")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
app.config["SESSION_COOKIE_SAMESITE"] = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")
app.config["SESSION_COOKIE_SECURE"] = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
DB_URL = os.getenv("DATABASE_URL", "mysql+pymysql://root:password@localhost/attendance_forecasting")
if DB_URL.startswith("mysql://"):
    DB_URL = DB_URL.replace("mysql://", "mysql+pymysql://", 1)
engine = create_engine(DB_URL, pool_pre_ping=True)

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PASSWORD_RE = re.compile(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,}$")
PAGE_SIZES = {25, 50, 100}

def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]

def json_safe(value):
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.isoformat()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if pd.isna(value):
        return None
    return value

def api_page(page_name, **context):
    """Return JSON to programmatic clients or the vanilla-JS application shell."""
    packet = {
        "page": page_name,
        "data": json_safe(context),
        "auth": {
            "authenticated": bool(session.get("user_id")),
            "user_id": session.get("user_id"),
            "role": session.get("role"),
            "name": session.get("name"),
        },
        "csrf_token": csrf_token(),
        "messages": [
            {"category": category, "message": message}
            for category, message in get_flashed_messages(with_categories=True)
        ],
    }
    wants_json = request.args.get("format") == "json" or request.accept_mimetypes.best == "application/json"
    if wants_json:
        return jsonify(packet)
    return render_template("index.html", initial_packet=packet)

@app.before_request
def protect_csrf():
    if request.method == "POST":
        submitted = request.form.get("csrf_token", "") or request.headers.get("X-CSRF-Token", "")
        expected = session.get("csrf_token", "")
        if not expected or not secrets.compare_digest(submitted, expected):
            return "Invalid or missing CSRF token.", 400

@app.get("/healthz")
def healthz():
    return jsonify({"status": "ok"})


def query(sql, params=None):
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})

def exec_sql(sql, params=None):
    with engine.begin() as conn:
        conn.execute(text(sql), params or {})

def valid_email(value):
    return bool(EMAIL_RE.fullmatch(str(value).strip()))

def valid_password(value):
    return bool(PASSWORD_RE.fullmatch(str(value)))

def parse_positive_int(value, default=1):
    try:
        parsed = int(value)
        return parsed if parsed > 0 else default
    except (TypeError, ValueError):
        return default

def admin_options():
    def values(sql, column):
        frame = query(sql)
        return sorted(frame[column].dropna().astype(str).unique().tolist()) if not frame.empty else []
    return {
        "departments": values("SELECT department FROM students UNION SELECT department FROM faculty UNION SELECT department FROM classes", "department"),
        "sections": values("SELECT DISTINCT section FROM students", "section"),
        "courses": values("SELECT course FROM faculty WHERE course IS NOT NULL AND course<>'' UNION SELECT course_name course FROM classes", "course"),
        "designations": values("SELECT DISTINCT designation FROM faculty WHERE designation IS NOT NULL AND designation<>''", "designation"),
        "years": list(range(1, 7))
    }

def pagination_state(endpoint, total, page, per_page, args):
    pages = max(1, math.ceil(total / per_page))
    page = min(page, pages)
    def link(number):
        params = dict(args)
        params["page"] = number
        params["per_page"] = per_page
        return url_for(endpoint, **params)
    start, end = max(1, page - 2), min(pages, page + 2)
    return {"page": page, "pages": pages, "total": total,
            "prev": link(page - 1) if page > 1 else None,
            "next": link(page + 1) if page < pages else None,
            "numbers": [(number, link(number)) for number in range(start, end + 1)]}

def safe_return_url(value, fallback):
    value = str(value or "")
    return value if value.startswith("/admin/") and not value.startswith("//") else url_for(fallback)

def generate_temporary_password(kind, record_id):
    suffix = "STU" if kind == "student" else "FAC"
    return f"{record_id}@{suffix}"

def profile_picture_filename(role, user_id):
    """Return the current profile picture's static filename, if one exists."""
    key = hashlib.sha256(f"{role}:{user_id}".encode()).hexdigest()[:24]
    folder = os.path.join(app.static_folder, "uploads", "profiles")
    for extension in ("png", "jpg", "webp"):
        filename = f"{role}_{key}.{extension}"
        if os.path.isfile(os.path.join(folder, filename)):
            return f"uploads/profiles/{filename}"
    return None

def uploaded_image_extension(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None

def status_from_pct(p):
    return "Safe" if p >= 75 else ("At Risk" if p >= 60 else "Critical")

def calculate_minimum_target(current_attendance):
    return math.floor(current_attendance) + 1

def validate_target(raw_target, minimum_target=1, maximum_target=99):
    if minimum_target > maximum_target:
        return maximum_target
    value = str(raw_target).strip()
    if not value.isdigit():
        return minimum_target
    target = int(value)
    return max(minimum_target, min(maximum_target, target))


def calculate_required_days(days_attended, total_working_days, target_percent):
    if total_working_days <= 0:
        return None
    if target_percent <= 0 or target_percent >= 100:
        return None
    target_ratio = target_percent / 100
    current_ratio = days_attended / total_working_days
    if current_ratio >= target_ratio:
        return 0
    required_days = math.ceil(
        (target_ratio * total_working_days - days_attended) / (1 - target_ratio)
    )
    return max(0, int(required_days))

def validate_attended_classes(raw_value, total_classes):
    value = str(raw_value).strip()
    if not value.isdigit():
        return None
    attended = int(value)
    return attended if 0 <= attended <= total_classes else None

def get_student_daily(student_id):
    return query("""
        SELECT day_no, attended
        FROM attendance_daily
        WHERE student_id=:sid ORDER BY day_no
    """, {"sid": student_id})

def get_student_summary(student_id):
    """Return seven-day summaries, preferring the day-wise source."""
    daily = get_student_daily(student_id)
    if not daily.empty:
        daily = daily.copy()
        daily["week_no"] = ((daily["day_no"].astype(int) - 1) // 7) + 1
        weekly = daily.groupby("week_no", as_index=False).agg(
            total_classes=("attended", "size"),
            attended_classes=("attended", "sum")
        )
        weekly["pct"] = (100 * weekly["attended_classes"] / weekly["total_classes"]).round(2)
        return weekly
    return query("""
        SELECT aw.week_no, SUM(aw.total_classes) total_classes,
               SUM(aw.attended_classes) attended_classes,
               ROUND(100.0 * SUM(aw.attended_classes) / NULLIF(SUM(aw.total_classes),0), 2) pct
        FROM attendance_weekly aw
        WHERE aw.student_id=:sid GROUP BY aw.week_no ORDER BY aw.week_no
    """, {"sid": student_id})

def get_faculty_classes(faculty_id):
    return query("SELECT * FROM classes WHERE faculty_id=:fid ORDER BY course_name, class_id", {"fid": faculty_id})

def get_faculty_memberships(faculty_id):
    return query("""
        SELECT DISTINCT s.student_id, s.student_name, s.department, s.year, s.section,
               c.class_id, c.course_name
        FROM classes c
        JOIN students s ON s.department=c.department AND s.year=c.year AND s.section=c.section
        WHERE c.faculty_id=:fid
        ORDER BY s.student_name, c.course_name
    """, {"fid": faculty_id})

def get_faculty_analytics(faculty_id, include_forecast=False):
    memberships = get_faculty_memberships(faculty_id)
    if memberships.empty:
        return []
    attendance = query("SELECT student_id, day_no, attended FROM attendance_daily ORDER BY student_id, day_no")
    rows = []
    for student_id, member_rows in memberships.groupby("student_id", sort=False):
        student_marks = attendance[attendance["student_id"].astype(str) == str(student_id)] if not attendance.empty else attendance
        weekly = []
        if not student_marks.empty:
            student_marks = student_marks.copy()
            student_marks["week_no"] = ((student_marks["day_no"].astype(int) - 1) // 7) + 1
            grouped = student_marks.groupby("week_no", as_index=False).agg(
                attended_classes=("attended", "sum"), total_classes=("attended", "size"))
            grouped["pct"] = grouped["attended_classes"] / grouped["total_classes"] * 100
            weekly = grouped.dropna(subset=["pct"]).sort_values("week_no").to_dict("records")
        attended = int(student_marks["attended"].sum()) if not student_marks.empty else 0
        total = int(len(student_marks)) if not student_marks.empty else 0
        overall = round(attended / total * 100, 2) if total else None
        daily_values = student_marks["attended"].astype(float).to_numpy() if not student_marks.empty else np.array([])
        latest = round(float(np.mean(daily_values[-7:]) * 100), 2) if len(daily_values) else None
        previous = round(float(np.mean(daily_values[-14:-7]) * 100), 2) if len(daily_values) >= 14 else None
        trend = "Stable"
        if previous is not None and latest > previous:
            trend = "Improving"
        elif previous is not None and latest < previous:
            trend = "Declining"
        first = member_rows.iloc[0]
        row = {
            "student_id": str(student_id), "student_name": first["student_name"],
            "department": first["department"], "year": int(first["year"]), "section": first["section"],
            "classes": member_rows[["class_id", "course_name"]].drop_duplicates().to_dict("records"),
            "class_names": ", ".join(member_rows["course_name"].drop_duplicates().astype(str)),
            "attended": attended, "total": total, "overall": overall,
            "latest": latest, "previous": previous, "trend": trend,
            "weekly": weekly, "risk": status_from_pct(overall) if overall is not None else "No Data"
        }
        if include_forecast and weekly:
            predictions = forecast_student(str(student_id))
            predicted = forecast_percentage(predictions, latest)
            row.update(predicted=round(float(predicted), 2),
                       predicted_change=round(float(predicted) - latest, 2),
                       forecast_model=bool(predictions and predictions[0]["used_model"]))
            change = row["predicted_change"]
            row["forecast_trend"] = "Improving" if change > 0 else "Declining" if change < 0 else "Stable"
            row["forecast_risk"] = status_from_pct(row["predicted"])
        else:
            row.update(predicted=None, predicted_change=None, forecast_model=False,
                       forecast_trend="Stable", forecast_risk=row["risk"])
        rows.append(row)
    risk_order = {"Critical": 0, "At Risk": 1, "Safe": 2, "No Data": 3}
    return sorted(rows, key=lambda row: (risk_order.get(row.get("forecast_risk", row["risk"]), 3),
                                         row["predicted"] if row["predicted"] is not None else 101,
                                         row["student_name"]))

@lru_cache(maxsize=2048)
def forecast_student(student_id, horizon=FORECAST_DAYS):
    df = get_student_daily(student_id)
    if df.empty:
        return []
    history = df["attended"].astype(float).to_numpy()
    return forecast_from_daily(history, df["day_no"].max(), horizon)

def require_login(role=None):
    if "user_id" not in session:
        return redirect(url_for("login"))
    if role and session.get("role") != role:
        return redirect(url_for("login"))
    if session.get("role") in ("student", "faculty"):
        table = "students" if session["role"] == "student" else "faculty"
        id_column = "student_id" if session["role"] == "student" else "faculty_id"
        state = query(f"SELECT active FROM {table} WHERE {id_column}=:id", {"id":session["user_id"]})
        if state.empty or not bool(state.iloc[0]["active"]):
            session.clear()
            return redirect(url_for("login"))
    return None

@app.route("/")
def home():
    return redirect(url_for("login"))

@app.get("/api/session")
def api_session():
    role = session.get("role")
    return jsonify({
        "authenticated": bool(session.get("user_id")),
        "user_id": session.get("user_id"),
        "role": role,
        "name": session.get("name"),
        "home": "/student" if role == "student" else "/faculty" if role == "faculty" else "/admin" if role == "admin" else "/login",
        "csrf_token": csrf_token(),
    })

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        role = request.form.get("role")
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if role == "student":
            df = query("SELECT * FROM students WHERE email=:email", {"email": email})
            if not df.empty and bool(df.iloc[0].get("active", 1)) and check_password_hash(str(df.iloc[0].get("password_hash", "")), password):
                user = df.iloc[0]
                session.update(user_id=str(user["student_id"]), role="student", name=str(user["student_name"]))
                return redirect(url_for("student_dashboard"))
        elif role == "faculty":
            df = query("SELECT * FROM faculty WHERE email=:email", {"email": email})
            if not df.empty and bool(df.iloc[0].get("active", 1)) and check_password_hash(str(df.iloc[0].get("password_hash", "")), password):
                user = df.iloc[0]
                session.update(user_id=str(user["faculty_id"]), role="faculty", name=str(user["faculty_name"]))
                return redirect(url_for("faculty_dashboard"))
        elif role == "admin" and email == ADMIN_EMAIL and ADMIN_PASSWORD_HASH and check_password_hash(ADMIN_PASSWORD_HASH, password):
            session.update(user_id="ADMIN", role="admin", name="Administrator")
            return redirect(url_for("admin_dashboard"))
        flash("Invalid login details.", "error")
    return api_page("login")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/change-password", methods=["GET", "POST"])
def change_password():
    if session.get("role") not in ("student", "faculty"):
        return redirect(url_for("login"))
    table = "students" if session["role"] == "student" else "faculty"
    id_column = "student_id" if session["role"] == "student" else "faculty_id"
    dashboard_endpoint = "student_dashboard" if session["role"] == "student" else "faculty_dashboard"
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        user = query(f"SELECT password_hash,active FROM {table} WHERE {id_column}=:id", {"id": session["user_id"]})
        if user.empty or not bool(user.iloc[0]["active"]):
            session.clear()
            return redirect(url_for("login"))
        if not check_password_hash(str(user.iloc[0]["password_hash"]), current):
            flash("Current password is incorrect.", "error")
        elif new != confirm:
            flash("New passwords do not match.", "error")
        elif len(new) < 8:
            flash("New password must contain at least 8 characters.", "error")
        elif check_password_hash(str(user.iloc[0]["password_hash"]), new):
            flash("The new password must be different from the temporary password.", "error")
        else:
            exec_sql(f"UPDATE {table} SET password_hash=:hash, must_change_password=0 WHERE {id_column}=:id",
                     {"hash": generate_password_hash(new), "id": session["user_id"]})
            flash("Password changed successfully.", "success")
            return redirect(url_for(dashboard_endpoint))
        return redirect(url_for(dashboard_endpoint, password=1))
    return redirect(url_for(dashboard_endpoint, password=1))

@app.route("/student")
def student_dashboard():
    guard = require_login("student")
    if guard: return guard
    sid = session["user_id"]
    student = query("SELECT * FROM students WHERE student_id=:sid", {"sid": sid}).iloc[0].to_dict()
    weekly = get_student_summary(sid)
    daily = get_student_daily(sid)
    daily_history = []
    if not daily.empty:
        dashboard_daily = daily.copy().sort_values("day_no")
        dashboard_daily["cum_pct"] = (
            dashboard_daily["attended"].cumsum()
            / np.arange(1, len(dashboard_daily) + 1) * 100
        ).round(2)
        daily_history = dashboard_daily[["day_no", "cum_pct"]].to_dict("records")
    current = float(daily["attended"].tail(7).mean() * 100) if not daily.empty else 0
    overall = float(weekly["attended_classes"].sum() / max(1, weekly["total_classes"].sum()) * 100)
    preds = forecast_student(sid)
    predicted = forecast_percentage(preds, current)
    return api_page("student_dashboard", student=student, weekly=weekly.to_dict("records"),
                           current=round(current,2), overall=round(overall,2), predicted=round(predicted,2),
                           risk=status_from_pct(predicted), forecast=preds,
                           profile_picture=profile_picture_filename("student", sid),
                           daily_history=daily_history)

@app.route("/student/alerts")
def student_alerts():
    guard = require_login("student")
    if guard: return guard
    sid = session["user_id"]
    student = query("SELECT * FROM students WHERE student_id=:sid", {"sid": sid}).iloc[0].to_dict()
    weekly = get_student_summary(sid)
    daily = get_student_daily(sid)
    current = float(daily["attended"].tail(7).mean() * 100) if not daily.empty else 0
    preds = forecast_student(sid)
    predicted = forecast_percentage(preds, current)
    risk = status_from_pct(predicted)
    alerts = []
    if risk == "Critical":
        alerts.append({"type":"critical", "title":"Critical attendance risk", "message":"Your predicted attendance is below 60%. Regular attendance is strongly recommended."})
    elif risk == "At Risk":
        alerts.append({"type":"risk", "title":"Attendance needs attention", "message":"Your predicted attendance is below 75%. Try to improve your attendance."})
    else:
        alerts.append({"type":"safe", "title":"Attendance is in the safe range", "message":"Your predicted attendance is currently at or above 75%. Keep it up!"})
    if not daily.empty and current < 75:
        alerts.append({"type":"risk" if current >= 60 else "critical", "title":"Latest 7 days are below 75%", "message":f"Your attendance across the latest 7 recorded days is {current:.2f}%."})
    threshold_gap = round(abs(75 - current), 2)
    return api_page("student_alerts", student=student, alerts=alerts,
                           current=round(current,2), predicted=round(predicted,2), risk=risk,
                           threshold_gap=threshold_gap, threshold_reached=current >= 75)

@app.route("/student/attendance")
def student_attendance():
    guard = require_login("student")
    if guard: return guard
    daily = get_student_daily(session["user_id"])
    records = [
        {"day_no": int(row["day_no"]), "attended": int(row["attended"])}
        for _, row in daily.iterrows()
    ]
    total = len(records)
    present = sum(record["attended"] for record in records)
    absent = total - present
    percentage = round(present / total * 100, 2) if total else 0
    return api_page("student_attendance", records=records, total=total,
                    present=present, absent=absent, percentage=percentage)

@app.route("/student/target-planner")
def student_target_planner():
    guard = require_login("student")
    if guard: return guard
    sid = session["user_id"]

    totals = query("""
        SELECT COALESCE(SUM(attended), 0) attended,
               COUNT(*) total
        FROM attendance_daily
        WHERE student_id=:sid
    """, {"sid": sid}).iloc[0]
    attended = int(totals["attended"])
    total = int(totals["total"])
    current = round(attended / total * 100, 2) if total > 0 else 0
    future_days = FORECAST_DAYS
    minimum_target, maximum_target = 1, 99
    target = validate_target(request.args.get("target", 75), minimum_target, maximum_target)
    future_total = total + future_days
    maximum_possible = round(
        (attended + future_days) / future_total * 100, 2
    ) if total > 0 else 0

    if total <= 0:
        required_days = None
        projected = 0
        achievable = False
        plan_message = "Add day-wise attendance records before calculating a target."
    elif current >= target:
        required_days = 0
        projected = current
        achievable = True
        plan_message = f"Your current attendance already meets the {target}% target."
    else:
        required_days = calculate_required_days(attended, total, target)
        achievable = required_days is not None and required_days <= future_days
        if achievable:
            projected = round(
                (attended + required_days) / (total + required_days) * 100, 2
            )
            plan_message = f"Attend the next {required_days} consecutive working days to reach {target}% attendance."
        else:
            projected = maximum_possible
            plan_message = (
                f"This target is not possible within the next {future_days} attendance days. "
                f"Even with perfect attendance, the highest possible result is {maximum_possible}%."
            )

    return api_page("student_target_planner", current=current,
                           attended=attended, total=total, target=target,
                           minimum_target=minimum_target, maximum_target=maximum_target,
                           required_days=required_days, plan_message=plan_message,
                           future_days=future_days, future_total=future_total,
                           maximum_possible=maximum_possible, projected=projected,
                           achievable=achievable)

@app.route("/student/forecast")
def student_forecast():
    guard = require_login("student")
    if guard: return guard
    sid = session["user_id"]
    student = query("SELECT * FROM students WHERE student_id=:sid", {"sid": sid}).iloc[0].to_dict()
    horizon = parse_positive_int(request.args.get("horizon"), 27)
    if horizon not in {1, 3, 7, 14, 27}:
        horizon = 27
    daily_frame = get_student_daily(sid)
    daily = []
    if not daily_frame.empty:
        daily_frame = daily_frame.copy().sort_values("day_no")
        daily_frame["cum_pct"] = (
            daily_frame["attended"].cumsum()
            / np.arange(1, len(daily_frame) + 1) * 100
        ).round(2)
        daily = daily_frame[["day_no", "cum_pct"]].to_dict("records")
    raw_predictions = forecast_student(sid, horizon)
    forecast = []
    attended = int(daily_frame["attended"].sum()) if not daily_frame.empty else 0
    total = int(len(daily_frame)) if not daily_frame.empty else 0
    expected_attended = float(attended)
    today = datetime.now().date()
    for index, item in enumerate(raw_predictions, start=1):
        expected_attended += item["prediction"] / 100
        projected = expected_attended / (total + index) * 100 if total else item["prediction"]
        forecast.append({
            "day": item["day"],
            "date": (today + timedelta(days=index)).strftime("%d %b %Y"),
            "prediction": round(float(projected), 2),
            "daily_probability": item["prediction"],
            "used_model": item["used_model"]
        })
    return api_page("student_forecast", student=student, daily=daily,
                           forecast=forecast, horizon=horizon,
                           used_model=bool(raw_predictions and raw_predictions[0]["used_model"]))

@app.route("/faculty")
def faculty_dashboard():
    guard = require_login("faculty")
    if guard: return guard
    fid = session["user_id"]
    faculty = query("SELECT * FROM faculty WHERE faculty_id=:fid", {"fid": fid}).iloc[0].to_dict()
    students = get_faculty_analytics(fid)
    recorded = [row for row in students if row["overall"] is not None]
    distribution = {
        "safe": sum(row["risk"] == "Safe" for row in recorded),
        "risk": sum(row["risk"] == "At Risk" for row in recorded),
        "critical": sum(row["risk"] == "Critical" for row in recorded)
    }
    stats = {
        "students": len(students),
        "avg": round(sum(row["overall"] for row in recorded) / len(recorded), 2) if recorded else 0,
        "below": sum(row["overall"] < 75 for row in recorded),
        "critical": distribution["critical"],
        "improved": sum(row["previous"] is not None and row["trend"] == "Improving" for row in recorded),
        "declined": sum(row["previous"] is not None and row["trend"] == "Declining" for row in recorded)
    }
    return api_page("faculty_dashboard", faculty=faculty, stats=stats, distribution=distribution,
                           has_attendance=bool(recorded),
                           profile_picture=profile_picture_filename("faculty", fid))

@app.route("/faculty/daily-attendance")
def faculty_daily_attendance():
    guard = require_login("faculty")
    if guard: return guard
    fid = session["user_id"]
    memberships = get_faculty_memberships(fid)
    students = memberships[["student_id", "student_name", "department", "year", "section"]].drop_duplicates() if not memberships.empty else memberships
    latest = query("SELECT COALESCE(MAX(day_no), 0) latest FROM attendance_daily").iloc[0]["latest"]
    default_day = int(latest) + 1
    day = parse_positive_int(request.args.get("day"), default_day)
    day = min(day, 3650)
    existing = query("SELECT student_id, attended FROM attendance_daily WHERE day_no=:day", {"day": day})
    existing_marks = {str(row["student_id"]): int(row["attended"]) for _, row in existing.iterrows()}
    rows = students.to_dict("records") if not students.empty else []
    for row in rows:
        row["attended"] = existing_marks.get(str(row["student_id"]))
    return api_page("faculty_daily_attendance", students=rows, day=day,
                           default_day=default_day,
                           has_existing=any(row["attended"] is not None for row in rows))

@app.post("/faculty/daily-attendance")
def save_faculty_daily_attendance():
    guard = require_login("faculty")
    if guard: return guard
    fid = session["user_id"]
    day = parse_positive_int(request.form.get("day"), 0)
    if day <= 0 or day > 3650:
        flash("Enter a valid attendance day.", "error")
        return redirect(url_for("faculty_daily_attendance"))
    memberships = get_faculty_memberships(fid)
    allowed_ids = set(memberships["student_id"].astype(str)) if not memberships.empty else set()
    submitted_ids = request.form.getlist("student_id")
    if not submitted_ids or set(submitted_ids) != allowed_ids or len(submitted_ids) != len(allowed_ids):
        flash("The submitted student list is invalid.", "error")
        return redirect(url_for("faculty_daily_attendance", day=day))
    records = []
    for student_id in submitted_ids:
        status = request.form.get(f"status_{student_id}")
        if status not in ("0", "1"):
            flash("Mark every student as present or absent.", "error")
            return redirect(url_for("faculty_daily_attendance", day=day))
        records.append({"student_id": student_id, "day": day, "attended": int(status)})
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO attendance_daily(student_id,day_no,attended)
            VALUES(:student_id,:day,:attended)
            ON DUPLICATE KEY UPDATE attended=VALUES(attended)
        """), records)
        conn.execute(text("""
            INSERT INTO attendance_submissions(class_id,faculty_id,day_no,attendance_date)
            SELECT class_id,faculty_id,:day,CURRENT_DATE
            FROM classes WHERE faculty_id=:faculty_id
            ON DUPLICATE KEY UPDATE day_no=VALUES(day_no),submitted_at=CURRENT_TIMESTAMP
        """), {"day": day, "faculty_id": fid})
    forecast_student.cache_clear()
    flash(f"Day {day} attendance saved for {len(records)} students.", "success")
    return redirect(url_for("faculty_daily_attendance", day=day))

@app.post("/profile/photo")
def update_profile_photo():
    role = session.get("role")
    if role not in ("student", "faculty"):
        return redirect(url_for("login"))
    guard = require_login(role)
    if guard: return guard
    upload = request.files.get("profile_picture")
    data = upload.read() if upload and upload.filename else b""
    extension = uploaded_image_extension(data)
    dashboard = "student_dashboard" if role == "student" else "faculty_dashboard"
    if not extension:
        flash("Choose a valid PNG, JPG, or WebP profile picture.", "error")
        return redirect(url_for(dashboard))
    key = hashlib.sha256(f"{role}:{session['user_id']}".encode()).hexdigest()[:24]
    folder = os.path.join(app.static_folder, "uploads", "profiles")
    os.makedirs(folder, exist_ok=True)
    for old_extension in ("png", "jpg", "webp"):
        old_path = os.path.join(folder, f"{role}_{key}.{old_extension}")
        if os.path.isfile(old_path):
            os.remove(old_path)
    destination = os.path.join(folder, f"{role}_{key}.{extension}")
    with open(destination, "wb") as profile_file:
        profile_file.write(data)
    flash("Profile picture updated successfully.", "success")
    return redirect(url_for(dashboard))

@app.route("/faculty/classes")
def faculty_classes():
    guard = require_login("faculty")
    if guard: return guard
    fid = session["user_id"]
    classes = get_faculty_classes(fid)
    memberships = get_faculty_memberships(fid)
    attendance = query("""
        SELECT aw.class_id, aw.student_id, aw.week_no, aw.attended_classes, aw.total_classes
        FROM attendance_weekly aw JOIN classes c ON c.class_id=aw.class_id
        WHERE c.faculty_id=:fid
    """, {"fid": fid})
    class_rows = []
    for _, class_row in classes.iterrows():
        cid = str(class_row["class_id"])
        members = memberships[memberships["class_id"].astype(str) == cid] if not memberships.empty else memberships
        marks = attendance[attendance["class_id"].astype(str) == cid] if not attendance.empty else attendance
        totals = marks.groupby("student_id")[["attended_classes", "total_classes"]].sum() if not marks.empty else pd.DataFrame()
        percentages = totals["attended_classes"] / totals["total_classes"].replace(0, np.nan) * 100 if not totals.empty else pd.Series(dtype=float)
        item = class_row.to_dict()
        item.update(student_count=int(members["student_id"].nunique()) if not members.empty else 0,
                    average=round(float(percentages.dropna().mean()), 2) if not percentages.dropna().empty else None,
                    below=int((percentages < 75).sum()) if not percentages.empty else 0,
                    latest_week=int(marks["week_no"].max()) if not marks.empty else None,
                    last_update=None)
        class_rows.append(item)
    filters = {
        "departments": sorted({str(row["department"]) for row in class_rows}),
        "years": sorted({int(row["year"]) for row in class_rows}),
        "sections": sorted({str(row["section"]) for row in class_rows})
    }
    return api_page("faculty_classes", classes=class_rows, filters=filters)

@app.route("/faculty/class/<class_id>")
def class_attendance(class_id):
    guard = require_login("faculty")
    if guard: return guard
    fid = session["user_id"]
    c = query("SELECT * FROM classes WHERE class_id=:cid AND faculty_id=:fid", {"cid": class_id, "fid": fid})
    if c.empty: return redirect(url_for("faculty_classes"))
    class_row = c.iloc[0].to_dict()
    try:
        week = int(request.args.get("week", 1))
    except (TypeError, ValueError):
        week = 1
    week = min(20, max(1, week))
    students = query("""
        SELECT s.student_id, s.student_name, s.department, s.year, s.section,
               COALESCE(aw.total_classes,0) total_classes, COALESCE(aw.attended_classes,0) attended_classes
        FROM students s LEFT JOIN attendance_weekly aw
          ON aw.student_id=s.student_id AND aw.week_no=:week AND aw.class_id=:cid
        WHERE s.department=:dept AND s.year=:year AND s.section=:section ORDER BY s.student_id
    """, {"week":week,"cid":class_id,"dept":class_row["department"],"year":int(class_row["year"]),"section":class_row["section"]})
    return api_page("class_attendance", class_row=class_row, week=week, students=students.to_dict("records"))

@app.post("/faculty/class/<class_id>/save")
def save_attendance(class_id):
    guard = require_login("faculty")
    if guard: return guard
    fid = session["user_id"]
    owned = query("SELECT * FROM classes WHERE class_id=:cid AND faculty_id=:fid", {"cid": class_id, "fid": fid})
    if owned.empty:
        flash("You do not have access to that class.", "error")
        return redirect(url_for("faculty_classes"))
    class_row = owned.iloc[0]
    try:
        week = int(request.form.get("week", 1))
        total = int(request.form.get("total_classes", 0))
    except (TypeError, ValueError):
        flash("Week and total working days must be whole numbers.", "error")
        return redirect(url_for("class_attendance", class_id=class_id))
    if not 1 <= week <= 20 or total < 1:
        flash("Week must be 1–20 and total working days must be a positive whole number.", "error")
        return redirect(url_for("class_attendance", class_id=class_id, week=min(20, max(1, week))))
    allowed = query("""
        SELECT student_id FROM students
        WHERE department=:dept AND year=:year AND section=:section
    """, {"dept": class_row["department"], "year": int(class_row["year"]), "section": class_row["section"]})
    allowed_ids = set(allowed["student_id"].astype(str))
    submitted_ids = request.form.getlist("student_id")
    submitted_set = {str(sid) for sid in submitted_ids}
    if not submitted_ids or len(submitted_ids) != len(submitted_set) or submitted_set != allowed_ids:
        flash("The submitted student list is invalid for this class.", "error")
        return redirect(url_for("class_attendance", class_id=class_id, week=week))
    values = []
    for sid in submitted_ids:
        attended = validate_attended_classes(request.form.get(f"attended_{sid}", ""), total)
        if attended is None:
            flash("Days attended must be a whole number between 0 and total working days.", "error")
            return redirect(url_for("class_attendance", class_id=class_id, week=week))
        values.append((str(sid), attended))
    for sid, attended in values:
        exec_sql("""
            INSERT INTO attendance_weekly(student_id,class_id,week_no,total_classes,attended_classes)
            VALUES(:sid,:cid,:week,:total,:attended)
            ON DUPLICATE KEY UPDATE total_classes=:total2, attended_classes=:attended2
        """, {"sid":sid,"cid":class_id,"week":week,"total":total,"attended":attended,"total2":total,"attended2":attended})
    flash("Attendance saved successfully.", "success")
    return redirect(url_for("class_attendance", class_id=class_id, week=week))

@app.route("/faculty/forecast")
def faculty_forecast():
    guard = require_login("faculty")
    if guard: return guard
    fid = session["user_id"]
    rows = get_faculty_analytics(fid, include_forecast=True)
    return api_page("faculty_forecast", rows=rows,
                           generated_at=datetime.now().strftime("%d %b %Y, %I:%M %p"))

@app.route("/faculty/student/<student_id>")
def faculty_student_detail(student_id):
    guard = require_login("faculty")
    if guard: return guard
    students = get_faculty_analytics(session["user_id"], include_forecast=True)
    student = next((row for row in students if row["student_id"] == str(student_id)), None)
    if student is None:
        flash("You do not have access to that student.", "error")
        return redirect(url_for("faculty_dashboard"))
    daily = get_student_daily(student_id)
    daily_history = []
    if not daily.empty:
        dashboard_daily = daily.copy().sort_values("day_no")
        dashboard_daily["cum_pct"] = (
            dashboard_daily["attended"].cumsum()
            / np.arange(1, len(dashboard_daily) + 1) * 100
        ).round(2)
        daily_history = dashboard_daily[["day_no", "cum_pct"]].to_dict("records")
    forecasts = forecast_student(student_id) if daily_history else []
    return api_page("faculty_student_detail", student=student, forecasts=forecasts,
                           daily_history=daily_history)

@app.route("/faculty/alerts")
def faculty_alerts():
    guard = require_login("faculty")
    if guard: return guard
    students = get_faculty_analytics(session["user_id"], include_forecast=True)
    alerts = []
    for row in students:
        if row["predicted"] is not None and row["predicted"] < 60:
            alerts.append({**row, "category": "Critical",
                           "explanation": "Predicted attendance is below 60%."})
        elif row["predicted"] is not None and row["predicted"] < 75:
            alerts.append({**row, "category": "At Risk",
                           "explanation": "Predicted attendance is below 75%."})
    order = {"Critical": 0, "At Risk": 1}
    alerts.sort(key=lambda item: (order[item["category"]], item["predicted"]))
    return api_page("faculty_alerts", alerts=alerts, classes=get_faculty_classes(session["user_id"]).to_dict("records"))

@app.route("/api/student/<student_id>/chart")
def student_chart(student_id):
    role = session.get("role")
    if role not in ("student","faculty","admin"):
        return jsonify({"error":"Unauthorized"}), 401
    if role == "student" and str(session.get("user_id")) != str(student_id):
        return jsonify({"error":"Forbidden"}), 403
    if role == "faculty":
        memberships = get_faculty_memberships(session["user_id"])
        allowed_ids = set(memberships["student_id"].astype(str)) if not memberships.empty else set()
        if str(student_id) not in allowed_ids:
            return jsonify({"error":"Forbidden"}), 403
    weekly = get_student_summary(student_id); preds = forecast_student(student_id)
    return jsonify({"weeks":[int(x) for x in weekly["week_no"]],"actual":[float(x) for x in weekly["pct"]],"forecast_days":[x["day"] for x in preds],"forecast":[x["prediction"] for x in preds]})

@app.route("/admin")
def admin_dashboard():
    guard = require_login("admin")
    if guard: return guard
    students = int(query("SELECT COUNT(*) n FROM students").iloc[0]["n"])
    faculty = int(query("SELECT COUNT(*) n FROM faculty").iloc[0]["n"])
    classes = int(query("SELECT COUNT(*) n FROM classes").iloc[0]["n"])
    at_risk = int(query("""
        SELECT COUNT(*) n FROM (
            SELECT s.student_id
            FROM students s JOIN attendance_daily a ON a.student_id=s.student_id
            WHERE s.active=1
            GROUP BY s.student_id
            HAVING AVG(a.attended) < 0.75
        ) students_below_target
    """).iloc[0]["n"])
    pending_today = int(query("""
        SELECT COUNT(*) n
        FROM classes c JOIN faculty f ON f.faculty_id=c.faculty_id AND f.active=1
        WHERE NOT EXISTS (
            SELECT 1 FROM attendance_submissions submission
            WHERE submission.class_id=c.class_id
              AND submission.attendance_date=CURRENT_DATE
        )
    """).iloc[0]["n"])
    return api_page("admin_dashboard", stats={"students":students,"faculty":faculty,"classes":classes,
                           "at_risk":at_risk,"pending_today":pending_today})

@app.route("/admin/attendance-pending")
def admin_attendance_pending():
    guard = require_login("admin")
    if guard: return guard
    pending = query("""
        SELECT c.class_id,c.course_id,c.course_name,c.department,c.year,c.section,
               f.faculty_id,f.faculty_name,f.email
        FROM classes c JOIN faculty f ON f.faculty_id=c.faculty_id AND f.active=1
        WHERE NOT EXISTS (
            SELECT 1 FROM attendance_submissions submission
            WHERE submission.class_id=c.class_id
              AND submission.attendance_date=CURRENT_DATE
        )
        ORDER BY c.department,c.year,c.section,c.course_name,f.faculty_name
    """).to_dict("records")
    today = query("SELECT CURRENT_DATE today").iloc[0]["today"]
    return api_page("admin_attendance_pending", pending=pending, today=today)

@app.route("/admin/students")
def admin_students():
    guard = require_login("admin")
    if guard: return guard
    options = admin_options()
    search = request.args.get("search", "").strip()
    department, year, section = (request.args.get(key, "").strip() for key in ("department", "year", "section"))
    if department not in options["departments"]: department = ""
    if section not in options["sections"]: section = ""
    sort_key = request.args.get("sort", "id")
    direction = "desc" if request.args.get("direction") == "desc" else "asc"
    sort_columns = {"id": "student_id", "name": "student_name", "department": "department"}
    sort_column = sort_columns.get(sort_key, "student_id")
    page = parse_positive_int(request.args.get("page"), 1)
    per_page = parse_positive_int(request.args.get("per_page"), 25)
    if per_page not in PAGE_SIZES: per_page = 25
    clauses, params = [], {}
    if search:
        clauses.append("(student_id LIKE :search OR student_name LIKE :search OR email LIKE :search)")
        params["search"] = f"%{search}%"
    if department: clauses.append("department=:department"); params["department"] = department
    if year.isdigit() and int(year) in options["years"]: clauses.append("year=:year"); params["year"] = int(year)
    elif year: year = ""
    if section: clauses.append("section=:section"); params["section"] = section
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    total = int(query("SELECT COUNT(*) total FROM students" + where, params).iloc[0]["total"])
    pages = max(1, math.ceil(total / per_page)); page = min(page, pages)
    list_params = {**params, "limit": per_page, "offset": (page - 1) * per_page}
    students = query(f"SELECT student_id,student_name,email,department,year,section,active FROM students{where} ORDER BY {sort_column} {direction.upper()} LIMIT :limit OFFSET :offset", list_params)
    args = {"search": search, "department": department, "year": year, "section": section,
            "sort": sort_key if sort_key in sort_columns else "id", "direction": direction, "per_page": per_page}
    return api_page("admin_students", students=students.to_dict("records"), options=options,
                           filters=args, pagination=pagination_state("admin_students", total, page, per_page, args))

@app.post("/admin/students/add")
def admin_add_student():
    guard = require_login("admin")
    if guard: return guard
    values = {key: request.form.get(key, "").strip() for key in ("student_id", "student_name", "email", "department", "section")}
    password = request.form.get("temporary_password", "")
    try: year = int(request.form.get("year", ""))
    except ValueError: year = 0
    options = admin_options()
    if not all(values.values()) or not valid_email(values["email"]) or year not in options["years"] or values["department"] not in options["departments"] or values["section"] not in options["sections"]:
        flash("Enter valid required student details.", "error")
    elif not password:
        flash("Enter a temporary password.", "error")
    elif not query("SELECT student_id FROM students WHERE student_id=:id OR email=:email", {"id": values["student_id"], "email": values["email"]}).empty:
        flash("Student ID or email already exists.", "error")
    else:
        exec_sql("""INSERT INTO students(student_id,student_name,department,year,section,email,password_hash,active,must_change_password)
                    VALUES(:student_id,:student_name,:department,:year,:section,:email,:password_hash,1,1)""",
                 {**values, "year": year, "password_hash": generate_password_hash(password)})
        flash("Student added with a temporary password.", "success")
    return redirect(url_for("admin_students"))

@app.route("/admin/students/<student_id>/edit", methods=["GET", "POST"])
def admin_edit_student(student_id):
    guard = require_login("admin")
    if guard: return guard
    record = query("SELECT student_id,student_name,email,department,year,section,active FROM students WHERE student_id=:id", {"id": student_id})
    if record.empty:
        flash("Student not found.", "error"); return redirect(url_for("admin_students"))
    return_to = safe_return_url(request.values.get("return_to"), "admin_students")
    options = admin_options()
    if request.method == "POST":
        name, email = request.form.get("student_name", "").strip(), request.form.get("email", "").strip()
        department, section = request.form.get("department", "").strip(), request.form.get("section", "").strip()
        try: year = int(request.form.get("year", ""))
        except ValueError: year = 0
        duplicate = query("SELECT student_id FROM students WHERE email=:email AND student_id<>:id", {"email": email, "id": student_id})
        if not name or not valid_email(email) or department not in options["departments"] or year not in options["years"] or section not in options["sections"]:
            flash("Enter valid required student details.", "error")
        elif not duplicate.empty:
            flash("Another student already uses that email.", "error")
        else:
            exec_sql("UPDATE students SET student_name=:name,email=:email,department=:department,year=:year,section=:section,active=:active WHERE student_id=:id",
                     {"name": name, "email": email, "department": department, "year": year, "section": section,
                      "active": 1 if request.form.get("active") == "1" else 0, "id": student_id})
            flash("Student updated successfully.", "success"); return redirect(return_to)
    return api_page("admin_edit_student", student=record.iloc[0].to_dict(), options=options, return_to=return_to)

@app.post("/admin/students/<student_id>/delete")
def admin_delete_student(student_id):
    guard = require_login("admin")
    if guard: return guard
    record = query("SELECT student_name FROM students WHERE student_id=:id", {"id": student_id})
    if record.empty:
        flash("Student not found.", "error")
    else:
        with engine.begin() as conn:
            params = {"id": student_id}
            conn.execute(text("DELETE FROM attendance_daily WHERE student_id=:id"), params)
            conn.execute(text("DELETE FROM attendance_monthly WHERE student_id=:id"), params)
            conn.execute(text("DELETE FROM attendance_weekly WHERE student_id=:id"), params)
            conn.execute(text("DELETE FROM students WHERE student_id=:id"), params)
        forecast_student.cache_clear()
        flash(f"Student {record.iloc[0]['student_name']} deleted successfully.", "success")
    return redirect(safe_return_url(request.form.get("return_to"), "admin_students"))

@app.post("/admin/students/<student_id>/reset-password")
def admin_reset_student_password(student_id):
    return admin_reset_password("student", student_id)

@app.route("/admin/faculty")
def admin_faculty():
    guard = require_login("admin")
    if guard: return guard
    options = admin_options()
    search = request.args.get("search", "").strip()
    department, course, designation = (request.args.get(key, "").strip() for key in ("department", "course", "designation"))
    if department not in options["departments"]: department = ""
    if course not in options["courses"]: course = ""
    if designation not in options["designations"]: designation = ""
    sort_key = request.args.get("sort", "id"); direction = "desc" if request.args.get("direction") == "desc" else "asc"
    sort_columns = {"id": "faculty_id", "name": "faculty_name", "department": "department"}; sort_column = sort_columns.get(sort_key, "faculty_id")
    page = parse_positive_int(request.args.get("page"), 1); per_page = parse_positive_int(request.args.get("per_page"), 25)
    if per_page not in PAGE_SIZES: per_page = 25
    clauses, params = [], {}
    if search: clauses.append("(faculty_id LIKE :search OR faculty_name LIKE :search OR email LIKE :search)"); params["search"] = f"%{search}%"
    for key, value in (("department", department), ("course", course), ("designation", designation)):
        if value: clauses.append(f"{key}=:{key}"); params[key] = value
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    total = int(query("SELECT COUNT(*) total FROM faculty" + where, params).iloc[0]["total"]); pages = max(1, math.ceil(total / per_page)); page = min(page, pages)
    faculty = query(f"SELECT faculty_id,faculty_name,email,department,course,designation,active FROM faculty{where} ORDER BY {sort_column} {direction.upper()} LIMIT :limit OFFSET :offset", {**params, "limit": per_page, "offset": (page-1)*per_page})
    args = {"search":search,"department":department,"course":course,"designation":designation,"sort":sort_key if sort_key in sort_columns else "id","direction":direction,"per_page":per_page}
    return api_page("admin_faculty", faculty=faculty.to_dict("records"), options=options, filters=args,
                           pagination=pagination_state("admin_faculty", total, page, per_page, args))

@app.post("/admin/faculty/add")
def admin_add_faculty():
    guard = require_login("admin")
    if guard: return guard
    values = {key: request.form.get(key, "").strip() for key in ("faculty_id","faculty_name","email","department","course","designation")}
    password = request.form.get("temporary_password", ""); options = admin_options()
    if not all(values.values()) or not valid_email(values["email"]) or values["department"] not in options["departments"] or values["course"] not in options["courses"] or values["designation"] not in options["designations"]:
        flash("Enter valid required faculty details.", "error")
    elif not password:
        flash("Enter a temporary password.", "error")
    elif not query("SELECT faculty_id FROM faculty WHERE faculty_id=:id OR email=:email", {"id":values["faculty_id"],"email":values["email"]}).empty:
        flash("Faculty ID or email already exists.", "error")
    else:
        exec_sql("""INSERT INTO faculty(faculty_id,faculty_name,email,department,course,designation,password_hash,active,must_change_password)
                    VALUES(:faculty_id,:faculty_name,:email,:department,:course,:designation,:password_hash,1,1)""", {**values,"password_hash":generate_password_hash(password)})
        flash("Faculty added with a temporary password.", "success")
    return redirect(url_for("admin_faculty"))

@app.route("/admin/faculty/<faculty_id>/edit", methods=["GET", "POST"])
def admin_edit_faculty(faculty_id):
    guard = require_login("admin")
    if guard: return guard
    record = query("SELECT faculty_id,faculty_name,email,department,course,designation,active FROM faculty WHERE faculty_id=:id", {"id": faculty_id})
    if record.empty: flash("Faculty record not found.", "error"); return redirect(url_for("admin_faculty"))
    return_to = safe_return_url(request.values.get("return_to"), "admin_faculty"); options = admin_options()
    if request.method == "POST":
        values = {key:request.form.get(key,"").strip() for key in ("faculty_name","email","department","course","designation")}
        duplicate = query("SELECT faculty_id FROM faculty WHERE email=:email AND faculty_id<>:id", {"email":values["email"],"id":faculty_id})
        if not all(values.values()) or not valid_email(values["email"]) or values["department"] not in options["departments"] or values["course"] not in options["courses"] or values["designation"] not in options["designations"]:
            flash("Enter valid required faculty details.", "error")
        elif not duplicate.empty: flash("Another faculty record already uses that email.", "error")
        else:
            exec_sql("UPDATE faculty SET faculty_name=:faculty_name,email=:email,department=:department,course=:course,designation=:designation,active=:active WHERE faculty_id=:id",
                     {**values,"active":1 if request.form.get("active")=="1" else 0,"id":faculty_id})
            flash("Faculty updated successfully.", "success"); return redirect(return_to)
    return api_page("admin_edit_faculty", faculty=record.iloc[0].to_dict(), options=options, return_to=return_to)

@app.post("/admin/faculty/<faculty_id>/delete")
def admin_delete_faculty(faculty_id):
    guard = require_login("admin")
    if guard: return guard
    record = query("SELECT faculty_name FROM faculty WHERE faculty_id=:id", {"id": faculty_id})
    if record.empty:
        flash("Faculty record not found.", "error")
    else:
        with engine.begin() as conn:
            params = {"id": faculty_id}
            conn.execute(text("""
                DELETE aw FROM attendance_weekly aw
                JOIN classes c ON c.class_id=aw.class_id
                WHERE c.faculty_id=:id
            """), params)
            conn.execute(text("DELETE FROM classes WHERE faculty_id=:id"), params)
            conn.execute(text("DELETE FROM faculty WHERE faculty_id=:id"), params)
        flash(f"Faculty {record.iloc[0]['faculty_name']} deleted successfully.", "success")
    return redirect(safe_return_url(request.form.get("return_to"), "admin_faculty"))

@app.post("/admin/faculty/<faculty_id>/reset-password")
def admin_reset_faculty_password(faculty_id):
    return admin_reset_password("faculty", faculty_id)

def admin_reset_password(kind, record_id):
    guard = require_login("admin")
    if guard: return guard
    table, id_column, name_column = (("students","student_id","student_name") if kind=="student" else ("faculty","faculty_id","faculty_name"))
    record = query(f"SELECT {name_column} name FROM {table} WHERE {id_column}=:id", {"id":record_id})
    if record.empty: flash("Account not found.", "error"); return redirect(url_for("admin_students" if kind=="student" else "admin_faculty"))
    custom_password = request.form.get("temporary_password", "")
    password = custom_password or generate_temporary_password(kind, record_id)
    exec_sql(f"UPDATE {table} SET password_hash=:hash,must_change_password=1 WHERE {id_column}=:id", {"hash":generate_password_hash(password),"id":record_id})
    return api_page("admin_password_reset_result", account_name=record.iloc[0]["name"], account_id=record_id, temporary_password=password,
                           return_to=safe_return_url(request.form.get("return_to"), "admin_students" if kind=="student" else "admin_faculty"))

if __name__ == "__main__":
    app.run(
        host=os.getenv("FLASK_HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "0") == "1",
    )
