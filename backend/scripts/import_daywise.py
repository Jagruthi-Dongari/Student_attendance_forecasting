import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text


BACKEND_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_ROOT.parent
load_dotenv(PROJECT_ROOT / ".env")

DB_URL = os.getenv("DATABASE_URL", "mysql+pymysql://root:password@localhost/attendance_forecasting")
if DB_URL.startswith("mysql://"):
    DB_URL = DB_URL.replace("mysql://", "mysql+pymysql://", 1)
DATA_PATH = os.getenv(
    "DAYWISE_DATA_PATH",
    str(BACKEND_ROOT / "data" / "student_attendance_daywise_500_students_135_days.xlsx"),
)


def main():
    frame = pd.read_excel(DATA_PATH)
    frame.columns = [str(column).strip().lower() for column in frame.columns]
    required = ["student_id", *[f"day{day}" for day in range(1, 136)]]
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    engine = create_engine(DB_URL, pool_pre_ping=True)
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS attendance_daily (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,
                student_id VARCHAR(20) NOT NULL,
                day_no INT NOT NULL,
                attended TINYINT(1) NOT NULL,
                UNIQUE KEY uq_student_day (student_id, day_no),
                INDEX idx_daily_student_day (student_id, day_no),
                CONSTRAINT chk_daily_attended CHECK (attended IN (0, 1)),
                FOREIGN KEY (student_id) REFERENCES students(student_id)
            )
        """))
        known_students = {
            str(value) for value in conn.execute(text("SELECT student_id FROM students")).scalars()
        }
        rows = []
        skipped_students = set()
        for _, source in frame.iterrows():
            student_id = str(source["student_id"]).strip()
            if student_id not in known_students:
                skipped_students.add(student_id)
                continue
            for day in range(1, 136):
                value = source[f"day{day}"]
                if pd.isna(value):
                    continue
                attended = int(value)
                if attended not in (0, 1) or float(value) != attended:
                    raise ValueError(f"{student_id} day{day} must be 0 or 1, got {value!r}")
                rows.append({"student_id": student_id, "day_no": day, "attended": attended})

        conn.execute(text("""
            INSERT INTO attendance_daily(student_id, day_no, attended)
            VALUES(:student_id, :day_no, :attended)
            ON DUPLICATE KEY UPDATE attended=VALUES(attended)
        """), rows)

    print(f"Imported or updated {len(rows)} daily attendance records.")
    if skipped_students:
        print(f"Skipped {len(skipped_students)} students not present in the students table.")


if __name__ == "__main__":
    main()
