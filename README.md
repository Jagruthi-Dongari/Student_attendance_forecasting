# Student Attendance Forecasting System

Technology:
- Frontend: HTML, CSS, vanilla JavaScript, Chart.js
- Backend: Flask
- Forecasting: Pandas, NumPy, statsmodels ARIMA, Matplotlib
- Database: MySQL

## Project structure

```text
frontend/
  index.html       Flask-served HTML application shell
  static/css/      Application styles
  static/js/       Vanilla JavaScript pages, API client, and interactions
  static/images/   Frontend images and profile uploads
backend/
  app.py           Flask routes, authentication, database access, and forecasting
  data/            Initial Excel datasets
  database/        Base schema and incremental migrations
  scripts/         Data import and password utilities
  requirements.txt Python dependencies
```

## 1. Create MySQL database
Run `backend/database/schema.sql` in MySQL.

## 2. Install Python packages
`pip install -r backend/requirements.txt`

## 3. Configure database
Copy `.env.example` to `.env` and update DATABASE_URL.

## 4. Import the supplied Excel datasets
Put the supplied Excel files inside `backend/data/` with these names:
- student_database.xlsx
- faculty_database.xlsx
- class_database.xlsx
- attendance.xlsx
- student_attendance_daywise_500_students_135_days.xlsx

Then run:
`python backend/scripts/import_data.py`

The importer reads the 20-week attendance columns and creates:
- students
- faculty
- classes
- attendance_weekly
- attendance_monthly
- attendance_daily

For an existing database, run the idempotent account migration instead:

`python backend/scripts/migrate_passwords.py`

To add the day-wise dataset to an existing database, run
`backend/database/migrations/003_daywise_attendance.sql`, then:

`python backend/scripts/import_daywise.py`

This hashes student and faculty credentials without changing attendance records.

## 5. Start the backend
`python -m backend.app`

The API runs at `http://127.0.0.1:5000`.

## 6. Open the application

Open `http://127.0.0.1:5000`. Flask serves the HTML, CSS, JavaScript, and API from one application. Node.js, npm, React, and Vite are not required.

## Deployment on Railway

This repository includes a root `Dockerfile` and `railway.json`. Flask serves both the frontend and backend, so Railway needs only one application service.

### 1. Create the database

1. Create a new Railway project.
2. Add a **MySQL** database service.
3. Open the MySQL service's **Connect** or **Variables** view and keep its connection variables available for the application service.

### 2. Create the application service

1. Choose **Deploy from GitHub repo** and select this repository.
2. Railway will detect the root `Dockerfile` and build it automatically.
3. In the application service's **Variables** tab, add:

```env
DATABASE_URL=${{MySQL.MYSQL_URL}}
SECRET_KEY=<long-random-production-secret>
ADMIN_EMAIL=<admin-email>
ADMIN_PASSWORD_HASH=<Werkzeug-generated-admin-hash>
SESSION_COOKIE_SECURE=1
```

Replace `MySQL` with the exact Railway MySQL service name. Do not copy the local `.env` file into Railway or commit it. Railway supplies `PORT`; the Docker command binds to it automatically.

### 3. Initialize the Railway database

Run the contents of `backend/database/schema.sql` once against the Railway MySQL connection. You can use Railway's MySQL query console, MySQL Workbench, or a local MySQL client using the connection details from the MySQL service.

For an existing database, apply any required files in `backend/database/migrations/` in numeric order. A fresh database already receives the tables represented by the current schema.

### 4. Import application data

The Excel files are intentionally excluded from Git and the Docker image. Run the import scripts from a machine that has the Excel files and the Railway `DATABASE_URL` configured:

```bash
python backend/scripts/import_data.py
python backend/scripts/import_daywise.py
```

For an existing database, use `python backend/scripts/migrate_passwords.py` instead of recreating account data. Generate the admin hash with `python backend/scripts/hash_admin_password.py` before setting `ADMIN_PASSWORD_HASH`.

### 5. Persist profile uploads

Add a Railway volume to the application service and mount it at:

```text
/app/frontend/static/uploads/profiles
```

Without this volume, uploaded profile pictures disappear whenever Railway redeploys or replaces the container. Database records remain safe in MySQL.

### 6. Verify the deployment

After deployment, open the generated Railway domain and confirm:

- `https://<your-domain>/healthz` returns `{"status":"ok"}`.
- The login page loads.
- Student and faculty accounts can log in.
- Forecast and attendance pages can read the imported data.

The `railway.json` health check makes Railway restart an unhealthy application automatically.

## Demo login
Student:
- Email: any student email from the database
- Password: student ID for imported demo accounts (verified example: `s002@college.edu` / `S002`)

Faculty:
- Email/password: values from the Faculty Excel file

Admin:
- Set `ADMIN_EMAIL` in `.env`.
- Run `python backend/scripts/hash_admin_password.py` and set its output as `ADMIN_PASSWORD_HASH`.

The admin role is included as a management convenience; the primary flow is Student + Faculty.

## Forecasting
The Forecast page fits ARIMA(2,0,2) to each student's day-wise 0/1 attendance history. It forecasts the next 27 daily attendance probabilities and uses their mean as the predicted attendance percentage. Seven-day summaries are derived for historical charts. Forecasts are classified as:
- Safe: >= 75%
- At Risk: 60% to <75%
- Critical: <60%

If fewer than 108 daily records are available, or ARIMA cannot be fitted, the recent 27-day attendance average is used as a fallback. Passwords are stored with Werkzeug hashes.
