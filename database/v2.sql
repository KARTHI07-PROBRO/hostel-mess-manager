-- Additive migration from Stage 2. Keep schema.sql as the immutable v1 baseline.
ALTER TABLE users ADD COLUMN full_name TEXT;
ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0 CHECK(must_change_password IN (0,1));
ALTER TABLE users ADD COLUMN password_changed_at TEXT;
ALTER TABLE users ADD COLUMN last_login TEXT;
ALTER TABLE users ADD COLUMN temporary_password_expires_at TEXT;
ALTER TABLE users ADD COLUMN recovery_code_hash BLOB CHECK(length(recovery_code_hash)=32);
ALTER TABLE users ADD COLUMN recovery_failed_attempts INTEGER NOT NULL DEFAULT 0 CHECK(recovery_failed_attempts>=0);
ALTER TABLE users ADD COLUMN recovery_locked_until TEXT;
ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 0 CHECK(session_version>=0);

CREATE TRIGGER invalidate_sessions AFTER UPDATE OF password_hash,is_active,role ON users
WHEN OLD.password_hash<>NEW.password_hash OR OLD.is_active<>NEW.is_active OR OLD.role<>NEW.role
BEGIN
    UPDATE users SET session_version=OLD.session_version+1 WHERE user_id=NEW.user_id;
END;

CREATE TRIGGER retain_admin BEFORE DELETE ON users WHEN OLD.role='admin'
BEGIN
    SELECT RAISE(ABORT,'Deactivate administrator instead');
END;

CREATE TRIGGER retain_admin_role BEFORE UPDATE OF role ON users
WHEN OLD.role='admin' AND NEW.role!='admin'
BEGIN
    SELECT RAISE(ABORT,'Cannot remove administrator role');
END;

CREATE TRIGGER alias_user_INSERT BEFORE INSERT ON users
WHEN EXISTS(SELECT 1 FROM students WHERE registration_number=NEW.username AND user_id<>NEW.user_id)
BEGIN
    SELECT RAISE(ABORT,'Identifier already assigned');
END;

CREATE TRIGGER alias_student_INSERT BEFORE INSERT ON students
WHEN EXISTS(SELECT 1 FROM users WHERE username=NEW.registration_number AND user_id<>NEW.user_id)
BEGIN
    SELECT RAISE(ABORT,'Identifier already assigned');
END;

CREATE TRIGGER alias_user_UPDATE BEFORE UPDATE OF username ON users
WHEN EXISTS(SELECT 1 FROM students WHERE registration_number=NEW.username AND user_id<>NEW.user_id)
BEGIN
    SELECT RAISE(ABORT,'Identifier already assigned');
END;

CREATE TRIGGER alias_student_UPDATE BEFORE UPDATE OF registration_number,user_id ON students
WHEN EXISTS(SELECT 1 FROM users WHERE username=NEW.registration_number AND user_id<>NEW.user_id)
BEGIN
    SELECT RAISE(ABORT,'Identifier already assigned');
END;
