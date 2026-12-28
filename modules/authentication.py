"""Authentication service. Run expensive operations on the UI's single worker."""
from datetime import datetime, timedelta, timezone
import secrets

import config
from database.database import DB, connection, transaction
from database.operations import create_user
from modules.authorization import require
from modules.password_manager import (Denied, hash_password, matches, new_code,
                                      recovery_digest, validate)
from modules.session_manager import Session, utc

LOGIN_ERROR = "Sign-in failed. Check your details or try again in five minutes."
RECOVERY_ERROR = "Recovery failed. Check your details or try again in five minutes."
LOOKUP = """SELECT u.*, s.student_id FROM users u LEFT JOIN students s USING(user_id) """


def lookup(db, identifier):
    key = identifier.strip()
    rows = db.execute(LOOKUP + "WHERE u.username=? OR s.registration_number=?",
                      (key, key)).fetchall()
    return rows[0] if len(rows) == 1 else None


def future(value, now):
    if not value:
        return False
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:  # Stage 2 stored UTC without an offset.
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp > now


def check_attempt(db, row, value, now, recovery=False):
    """Return failure instead of raising so the transaction commits the counter."""
    prefix = "recovery_" if recovery else ""
    lock = row[prefix + "locked_until"] if row else None
    if not row or not row["is_active"] or future(lock, now):
        if not recovery:
            hash_password(secrets.token_urlsafe(24))
        return False
    if recovery:
        valid = secrets.compare_digest(recovery_digest(value), row["recovery_code_hash"] or b"")
    else:
        valid = matches(value, row["password_hash"])
    attempts = 0 if valid else (0 if lock else row[prefix + "failed_attempts"]) + 1
    until = (now + timedelta(minutes=5)).isoformat() if attempts >= 5 else None
    db.execute(f"""UPDATE users SET {prefix}failed_attempts=?, {prefix}locked_until=?,
                   updated_at=CURRENT_TIMESTAMP WHERE user_id=?""",
               (attempts, until, row["user_id"]))
    return valid


def temporary_password(now):
    return secrets.token_urlsafe(18), (now + timedelta(minutes=config.TEMPORARY_MINUTES)).isoformat()


def replace_password(db, uid, password, expiry=None):
    db.execute("""UPDATE users SET password_hash=?,password_changed_at=CURRENT_TIMESTAMP,
                  updated_at=CURRENT_TIMESTAMP,must_change_password=?,temporary_password_expires_at=?,
                  failed_attempts=0,locked_until=NULL WHERE user_id=?""",
               (hash_password(password), int(expiry is not None), expiry, uid))


class Auth:
    def __init__(self, path=DB, clock=utc):
        self.path = path
        self.clock = clock
        self.session = None

    @property
    def authenticated(self):
        return self.session is not None and self.remaining() > 0

    def needs_setup(self):
        with connection(self.path, "ro") as db:
            return db.execute("SELECT 1 FROM users WHERE role='admin'").fetchone() is None

    def setup(self, username, name, password, confirmation):
        username, name = username.strip(), name.strip()
        if not username or len(username) > 64 or not name or len(name) > 120:
            raise Denied("Enter a username (1–64 characters) and full name (1–120).")
        validate(password, confirmation)
        with transaction(self.path) as db:
            if db.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
                raise Denied("Administrator setup is already complete.")
            if db.execute(LOOKUP + "WHERE username=? OR registration_number=?",
                          (username, username)).fetchone():
                raise Denied("Choose a different username.")
            code, digest = new_code()
            uid = create_user(db, username, hash_password(password), "admin")
            db.execute("""UPDATE users SET full_name=?,recovery_code_hash=?,
                          password_changed_at=CURRENT_TIMESTAMP WHERE user_id=?""",
                       (name, digest, uid))
        return code

    def login(self, identifier, password):
        self.logout()
        if not identifier.strip() or not password:
            raise Denied("Enter both your login ID and password.")
        if len(password.encode()) > 72:
            raise Denied(LOGIN_ERROR)
        with transaction(self.path) as db:
            row = lookup(db, identifier)
            now = self.clock()
            valid = check_attempt(db, row, password, now)
            if valid and row["role"] == "student":
                valid = row["student_id"] is not None
            if valid and row["must_change_password"]:
                valid = future(row["temporary_password_expires_at"], now)
            if valid and row["role"] in ("admin", "student"):
                db.execute("UPDATE users SET last_login=? WHERE user_id=?",
                           (now.isoformat(), row["user_id"]))
            else:
                valid = False
        if not valid:
            raise Denied(LOGIN_ERROR)
        self.session = Session(row["user_id"], row["username"], row["role"], row["student_id"],
                               row["session_version"], now, now, bool(row["must_change_password"]))
        return "Change password" if self.session.must_change else row["role"].title() + " dashboard"

    def remaining(self):
        return self.session.remaining(self.clock()) if self.session else 0

    def touch(self):
        if self.authenticated:
            self.session.last_activity = self.clock()

    def logout(self):
        self.session = None

    def _check(self, db, action, student_id=None):
        session = self.session
        if not self.authenticated:
            self.logout()
            raise Denied("Session expired. Please sign in again.")
        row = db.execute(LOOKUP + "WHERE u.user_id=?", (session.user_id,)).fetchone()
        if (not row or not row["is_active"] or row["session_version"] != session.version
                or row["role"] != session.role or row["student_id"] != session.student_id
                or bool(row["must_change_password"]) != session.must_change
                or session.must_change and not future(row["temporary_password_expires_at"], self.clock())):
            self.logout()
            raise Denied("Session ended. Please sign in again.")
        require(session, action, student_id)
        return row

    def authorize(self, action, student_id=None):
        with connection(self.path, "ro") as db:
            self._check(db, action, student_id)

    def change(self, current, password, confirmation):
        with transaction(self.path) as db:
            row = self._check(db, "Change password")
            validate(password, confirmation)
            if password == current:
                raise Denied("Choose a different new password.")
            valid = check_attempt(db, row, current, self.clock())
            if valid:
                replace_password(db, row["user_id"], password)
        if not valid:
            raise Denied(LOGIN_ERROR)
        self.logout()

    def locate(self, identifier):
        with connection(self.path, "ro") as db:
            self._check(db, "Reset student password")
            row = lookup(db, identifier)
            if not row or not row["is_active"] or row["student_id"] is None:
                raise Denied("No active student matches that ID.")
            profile = db.execute("SELECT full_name,registration_number FROM students WHERE user_id=?",
                                 (row["user_id"],)).fetchone()
            return row["user_id"], profile["full_name"], profile["registration_number"]

    def reset_student(self, identifier, expected_uid, current):
        with transaction(self.path) as db:
            admin = self._check(db, "Reset student password")
            student = lookup(db, identifier)
            if (not student or student["user_id"] != expected_uid or not student["is_active"]
                    or student["role"] != "student" or student["student_id"] is None):
                raise Denied("Locate the student again.")
            now = self.clock()
            valid = check_attempt(db, admin, current, now)
            if valid:
                temporary, expiry = temporary_password(now)
                replace_password(db, expected_uid, temporary, expiry)
        if not valid:
            raise Denied(LOGIN_ERROR)
        return temporary

    def recover(self, username, code, password, confirmation):
        validate(password, confirmation)
        with transaction(self.path) as db:
            row = lookup(db, username)
            valid = (row and row["role"] == "admin" and
                     check_attempt(db, row, code, self.clock(), recovery=True))
            if valid:
                if matches(password, row["password_hash"]):
                    raise Denied("Choose a different new password.")
                replacement, digest = new_code()
                replace_password(db, row["user_id"], password)
                db.execute("UPDATE users SET recovery_code_hash=? WHERE user_id=?",
                           (digest, row["user_id"]))
        if not valid:
            raise Denied(RECOVERY_ERROR)
        self.logout()
        return replacement
