ALTER TABLE menu ADD COLUMN finalized_at TEXT;
ALTER TABLE menu ADD COLUMN finalized_by INTEGER REFERENCES users(user_id);
ALTER TABLE menu ADD COLUMN attendance_version INTEGER NOT NULL DEFAULT 0;

CREATE TABLE attendance_corrections (
    correction_id INTEGER PRIMARY KEY,
    attendance_id INTEGER NOT NULL REFERENCES attendance(attendance_id),
    administrator INTEGER NOT NULL REFERENCES users(user_id),
    previous INTEGER NOT NULL CHECK(previous IN (0,1)),
    replacement INTEGER NOT NULL CHECK(replacement IN (0,1) AND replacement<>previous),
    reason TEXT NOT NULL CHECK(length(trim(reason)) BETWEEN 1 AND 500),
    corrected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE INDEX correction_records ON attendance_corrections(attendance_id);
CREATE TRIGGER lock_booking BEFORE INSERT ON attendance
WHEN (SELECT finalized_at FROM menu WHERE menu_id=NEW.menu_id) IS NOT NULL
BEGIN
    SELECT RAISE(ABORT,'Finalized meal');
END;
CREATE TRIGGER lock_removal BEFORE DELETE ON attendance
WHEN (SELECT finalized_at FROM menu WHERE menu_id=OLD.menu_id) IS NOT NULL
BEGIN
    SELECT RAISE(ABORT,'Finalized meal');
END;
CREATE TRIGGER lock_attendance BEFORE UPDATE ON attendance
WHEN (SELECT finalized_at FROM menu WHERE menu_id=OLD.menu_id) IS NOT NULL
  OR (SELECT finalized_at FROM menu WHERE menu_id=NEW.menu_id) IS NOT NULL
BEGIN
    SELECT RAISE(ABORT,'Finalized attendance')
    WHERE NEW.student_id<>OLD.student_id OR NEW.menu_id<>OLD.menu_id
      OR NEW.attendance_id<>OLD.attendance_id OR NEW.booking_status<>OLD.booking_status
      OR NEW.booked_at<>OLD.booked_at OR NOT EXISTS (
        SELECT 1 FROM attendance_corrections WHERE attendance_id=OLD.attendance_id
          AND previous=OLD.attended AND replacement=NEW.attended
          AND correction_id=(SELECT max(correction_id) FROM attendance_corrections
                             WHERE attendance_id=OLD.attendance_id));
END;
CREATE TRIGGER apply_correction AFTER INSERT ON attendance_corrections
BEGIN
    UPDATE attendance SET attended=NEW.replacement,updated_at=CURRENT_TIMESTAMP
    WHERE attendance_id=NEW.attendance_id AND attended=NEW.previous
      AND menu_id IN (SELECT menu_id FROM menu WHERE finalized_at IS NOT NULL)
      AND EXISTS (SELECT 1 FROM users WHERE user_id=NEW.administrator AND role='admin' AND is_active=1);
    SELECT RAISE(ABORT,'Invalid correction') WHERE changes()<>1;
    UPDATE menu SET attendance_version=attendance_version+1
    WHERE menu_id=(SELECT menu_id FROM attendance WHERE attendance_id=NEW.attendance_id);
END;
CREATE TRIGGER immutable_correction BEFORE UPDATE ON attendance_corrections
BEGIN
    SELECT RAISE(ABORT,'Correction history is permanent');
END;
CREATE TRIGGER retain_correction BEFORE DELETE ON attendance_corrections
BEGIN
    SELECT RAISE(ABORT,'Correction history is permanent');
END;
