ALTER TABLE attendance_weekly
    DROP INDEX uq_student_week,
    ADD UNIQUE KEY uq_student_class_week (student_id, class_id, week_no);
