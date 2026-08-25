CREATE DATABASE IF NOT EXISTS attendance_forecasting;
USE attendance_forecasting;

CREATE TABLE IF NOT EXISTS faculty (
    faculty_id VARCHAR(20) PRIMARY KEY,
    faculty_name VARCHAR(100) NOT NULL,
    email VARCHAR(150) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    must_change_password BOOLEAN NOT NULL DEFAULT TRUE,
    department VARCHAR(20) NOT NULL,
    course VARCHAR(150),
    designation VARCHAR(100)
);

CREATE TABLE IF NOT EXISTS students (
    student_id VARCHAR(20) PRIMARY KEY,
    student_name VARCHAR(100) NOT NULL,
    department VARCHAR(20) NOT NULL,
    year INT NOT NULL,
    section VARCHAR(10) NOT NULL,
    email VARCHAR(150) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    must_change_password BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS classes (
    class_id VARCHAR(20) PRIMARY KEY,
    course_id VARCHAR(20) NOT NULL,
    course_name VARCHAR(150) NOT NULL,
    faculty_id VARCHAR(20) NOT NULL,
    department VARCHAR(20) NOT NULL,
    year INT NOT NULL,
    section VARCHAR(10) NOT NULL,
    FOREIGN KEY (faculty_id) REFERENCES faculty(faculty_id)
);

CREATE TABLE IF NOT EXISTS attendance_weekly (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    student_id VARCHAR(20) NOT NULL,
    class_id VARCHAR(20) NOT NULL,
    week_no INT NOT NULL,
    total_classes INT NOT NULL,
    attended_classes INT NOT NULL,
    UNIQUE KEY uq_student_class_week (student_id, class_id, week_no),
    FOREIGN KEY (student_id) REFERENCES students(student_id),
    FOREIGN KEY (class_id) REFERENCES classes(class_id)
);

CREATE TABLE IF NOT EXISTS attendance_monthly (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    student_id VARCHAR(20) NOT NULL,
    month_no INT NOT NULL,
    percentage DECIMAL(5,2) NOT NULL,
    UNIQUE KEY uq_student_month (student_id, month_no),
    FOREIGN KEY (student_id) REFERENCES students(student_id)
);

CREATE TABLE IF NOT EXISTS attendance_daily (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    student_id VARCHAR(20) NOT NULL,
    day_no INT NOT NULL,
    attended TINYINT(1) NOT NULL,
    UNIQUE KEY uq_student_day (student_id, day_no),
    INDEX idx_daily_student_day (student_id, day_no),
    CONSTRAINT chk_daily_attended CHECK (attended IN (0, 1)),
    FOREIGN KEY (student_id) REFERENCES students(student_id)
);

CREATE TABLE IF NOT EXISTS attendance_submissions (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    class_id VARCHAR(20) NOT NULL,
    faculty_id VARCHAR(20) NOT NULL,
    day_no INT NOT NULL,
    attendance_date DATE NOT NULL,
    submitted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_class_attendance_date (class_id, attendance_date),
    INDEX idx_submission_date (attendance_date),
    FOREIGN KEY (class_id) REFERENCES classes(class_id),
    FOREIGN KEY (faculty_id) REFERENCES faculty(faculty_id)
);

CREATE INDEX idx_att_student ON attendance_weekly(student_id);
CREATE INDEX idx_att_class_week ON attendance_weekly(class_id, week_no);
