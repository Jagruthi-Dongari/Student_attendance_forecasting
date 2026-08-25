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
