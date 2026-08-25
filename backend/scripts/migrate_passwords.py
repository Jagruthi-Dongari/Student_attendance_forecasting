import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from werkzeug.security import generate_password_hash


PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


DB_URL = os.getenv(
    "DATABASE_URL",
    "mysql+pymysql://root:password@localhost/attendance_forecasting"
)

if DB_URL.startswith("mysql://"):
    DB_URL = DB_URL.replace("mysql://", "mysql+pymysql://", 1)

engine = create_engine(DB_URL, pool_pre_ping=True)


def is_password_hash(value):
    return str(value or "").startswith(("scrypt:", "pbkdf2:"))


def add_columns(conn, table):
    columns = {
        column["name"]
        for column in inspect(conn).get_columns(table)
    }

    if "password_hash" not in columns:
        conn.execute(
            text(
                f"ALTER TABLE {table} "
                "ADD COLUMN password_hash VARCHAR(255) NULL"
            )
        )

    if "active" not in columns:
        conn.execute(
            text(
                f"ALTER TABLE {table} "
                "ADD COLUMN active BOOLEAN NOT NULL DEFAULT TRUE"
            )
        )

    if "must_change_password" not in columns:
        conn.execute(
            text(
                f"ALTER TABLE {table} "
                "ADD COLUMN must_change_password BOOLEAN NOT NULL DEFAULT TRUE"
            )
        )


def main():
    with engine.begin() as conn:

        # Make sure required columns exist
        add_columns(conn, "students")
        add_columns(conn, "faculty")

        # ---------------------------------
        # STUDENT PASSWORD MIGRATION
        # ---------------------------------

        students = conn.execute(
            text(
                "SELECT student_id, password_hash "
                "FROM students"
            )
        ).mappings()

        for student in students:
            student_id = student["student_id"]
            current_password = student["password_hash"]

            # Already hashed -> leave it unchanged
            if is_password_hash(current_password):
                continue

            # Existing plain password -> convert to hash
            if current_password:
                password_hash = generate_password_hash(
                    str(current_password)
                )

            # No password -> use Student ID as temporary password
            else:
                password_hash = generate_password_hash(
                    str(student_id)
                )

            conn.execute(
                text(
                    "UPDATE students "
                    "SET password_hash=:hash, "
                    "must_change_password=1 "
                    "WHERE student_id=:id"
                ),
                {
                    "hash": password_hash,
                    "id": student_id
                }
            )

        # ---------------------------------
        # FACULTY PASSWORD MIGRATION
        # ---------------------------------

        faculty = conn.execute(
            text(
                "SELECT faculty_id, password_hash "
                "FROM faculty"
            )
        ).mappings()

        for member in faculty:
            faculty_id = member["faculty_id"]
            current_password = member["password_hash"]

            # Already hashed -> leave it unchanged
            if is_password_hash(current_password):
                continue

            # Existing plain password -> convert it to a hash
            if current_password:
                password_hash = generate_password_hash(
                    str(current_password)
                )

            # If no password exists, create the default
            # password based on the faculty ID.
            else:
                password = f"Fac@{str(faculty_id)[1:]}2026"

                password_hash = generate_password_hash(
                    password
                )

            conn.execute(
                text(
                    "UPDATE faculty "
                    "SET password_hash=:hash, "
                    "must_change_password=1 "
                    "WHERE faculty_id=:id"
                ),
                {
                    "hash": password_hash,
                    "id": faculty_id
                }
            )

        # ---------------------------------
        # VERIFY MIGRATION
        # ---------------------------------

        missing_students = conn.execute(
            text(
                "SELECT COUNT(*) "
                "FROM students "
                "WHERE password_hash IS NULL "
                "OR password_hash=''"
            )
        ).scalar_one()

        missing_faculty = conn.execute(
            text(
                "SELECT COUNT(*) "
                "FROM faculty "
                "WHERE password_hash IS NULL "
                "OR password_hash=''"
            )
        ).scalar_one()

        if missing_students or missing_faculty:
            raise RuntimeError(
                "Password migration verification failed"
            )

        # Make password_hash mandatory
        conn.execute(
            text(
                "ALTER TABLE students "
                "MODIFY COLUMN password_hash VARCHAR(255) NOT NULL"
            )
        )

        conn.execute(
            text(
                "ALTER TABLE faculty "
                "MODIFY COLUMN password_hash VARCHAR(255) NOT NULL"
            )
        )

    print("Password migration completed and verified.")


if __name__ == "__main__":
    main()