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
