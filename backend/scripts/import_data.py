import os
from pathlib import Path
import pandas as pd
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

BACKEND_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_ROOT.parent
load_dotenv(PROJECT_ROOT / ".env")

DB_URL = os.getenv("DATABASE_URL", "mysql+pymysql://root:password@localhost/attendance_forecasting")
if DB_URL.startswith("mysql://"):
    DB_URL = DB_URL.replace("mysql://", "mysql+pymysql://", 1)
DATA_DIR = BACKEND_ROOT / "data"

engine = create_engine(DB_URL, pool_pre_ping=True)

def find_file(candidates):
    for name in candidates:
        path = DATA_DIR / name
        if path.exists():
            return path
    raise FileNotFoundError(f"Put one of {candidates} in {DATA_DIR}/")

def main():
    students = pd.read_excel(find_file(["student_database.xlsx", "students.xlsx"]))
    faculty = pd.read_excel(find_file(["faculty_database.xlsx", "faculty.xlsx"]))
    classes = pd.read_excel(find_file(["class_database.xlsx", "classes.xlsx"]))
    attendance = pd.read_excel(find_file(["attendance.xlsx", "student_attendance.xlsx"]))
    daywise = pd.read_excel(find_file([
        "student_attendance_daywise_500_students_135_days.xlsx",
        "attendance_daywise.xlsx"
    ]))

    students.columns = [c.strip().lower() for c in students.columns]
    faculty.columns = [c.strip().lower() for c in faculty.columns]
    classes.columns = [c.strip().lower() for c in classes.columns]
    attendance.columns = [c.strip().lower() for c in attendance.columns]
    daywise.columns = [c.strip().lower() for c in daywise.columns]

    students["password_hash"] = students["student_id"].astype(str).map(generate_password_hash)
    students["active"] = True
    students["must_change_password"] = True
    faculty["password_hash"] = faculty["password"].astype(str).map(generate_password_hash)
    faculty["active"] = True
    faculty["must_change_password"] = True
    faculty = faculty.drop(columns=["password"])

    with engine.connect() as conn:
        populated = [table for table in ("faculty", "students", "classes", "attendance_weekly", "attendance_monthly", "attendance_daily")
                     if conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()]
    if populated:
        raise RuntimeError(
            "Initial import stopped because existing records were found in: " + ", ".join(populated) +
            ". Back up or clear the existing database before running the initial importer."
        )

    faculty.to_sql("faculty", engine, if_exists="append", index=False)
    students.to_sql("students", engine, if_exists="append", index=False)
    classes.to_sql("classes", engine, if_exists="append", index=False)

    rows = []
    monthly_rows = []
    for _, r in attendance.iterrows():
        sid = str(r["student_id"])
        class_id = str(r.get("class_id", "")) if "class_id" in attendance.columns else None
        if not class_id:
            match = classes[
                (classes["department"].astype(str) == str(r["department"])) &
                (classes["year"].astype(int) == int(r["year"])) &
                (classes["section"].astype(str) == str(r["section"]))
            ]
            class_id = str(match.iloc[0]["class_id"]) if len(match) else str(classes.iloc[0]["class_id"])

        for w in range(1, 21):
            total_col = f"week{w}_total"
            attended_col = f"week{w}_attended"
            if total_col in attendance.columns and attended_col in attendance.columns:
                rows.append({
                    "student_id": sid, "class_id": class_id, "week_no": w,
                    "total_classes": int(r[total_col]),
                    "attended_classes": int(r[attended_col])
                })

        for m in range(1, 6):
            col = f"month{m}_percentage"
            if col in attendance.columns:
                monthly_rows.append({
                    "student_id": sid, "month_no": m,
                    "percentage": float(r[col])
                })

    pd.DataFrame(rows).to_sql("attendance_weekly", engine, if_exists="append", index=False)
    pd.DataFrame(monthly_rows).to_sql("attendance_monthly", engine, if_exists="append", index=False)
    valid_students = set(students["student_id"].astype(str))
    daily_rows = []
    for _, r in daywise.iterrows():
        sid = str(r["student_id"])
        if sid not in valid_students:
            continue
        for day in range(1, 136):
            value = r.get(f"day{day}")
            if pd.isna(value):
                continue
            attended = int(value)
            if attended not in (0, 1):
                raise ValueError(f"Invalid attendance value for {sid}, day{day}: {value}")
            daily_rows.append({"student_id": sid, "day_no": day, "attended": attended})
    pd.DataFrame(daily_rows).to_sql("attendance_daily", engine, if_exists="append", index=False)
    print("Import completed successfully.")

if __name__ == "__main__":
    main()
